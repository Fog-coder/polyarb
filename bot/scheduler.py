import logging
import asyncio
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from backend.config import settings
from backend.core.bot_state import bot_state
from bot.scanner.market_fetcher import MarketFetcher
from bot.scanner.orderbook_reader import OrderBookReader
from bot.scanner.edge_calculator import calc_edge, check_depth, evaluate_opportunity
from bot.opportunity_engine.filter import apply_filters
from bot.opportunity_engine.ranker import rank_opportunities
from bot.opportunity_engine.blacklist import BlacklistManager
from backend.repositories.opportunity_repo import create_opportunity, update_status
from backend.repositories.log_repo import create_log
from sqlalchemy.orm import Session
from backend.database import SessionLocal
from bot.execution_engine.order_manager import OrderManager
from bot.execution_engine.bundle_executor import BundleExecutor
from tg_bot.handlers.alerts import send_alert

logger = logging.getLogger(__name__)

scheduler = AsyncIOScheduler(daemon=True)
blacklist_mgr = BlacklistManager()
alert_cache = {}  # {market_id: last_alert_time}

async def scanner_job():
    bot_state.reset_daily_if_needed()
    db: Session = SessionLocal()
    try:
        bot_state.last_scan_at = __import__('datetime').datetime.utcnow()
        bot_state.scan_count_today += 1

        fetcher = MarketFetcher(max_markets=settings.max_markets_per_scan)
        reader = OrderBookReader()

        markets = await fetcher.fetch_active_markets()
        
        # Upsert markets into DB
        for m in markets:
            from backend.models.market import Market
            market = db.query(Market).filter(Market.id == m["id"]).first()
            if not market:
                market = Market(
                    id=m["id"],
                    title=m.get("question", "Unknown Market"),
                    status="active",
                    volume=float(m.get("volume", 0)),
                    created_at=__import__('datetime').datetime.utcnow()
                )
                db.add(market)
            else:
                market.title = m.get("question", market.title)
                market.volume = float(m.get("volume", market.volume))
        db.commit()

        filtered = apply_filters(
            markets, settings.min_market_volume_usd,
            blacklist_mgr.get_all()
        )

        # Parallel analysis of filtered markets
        
        # 1. Collect all token IDs for batch fetching
        all_token_ids = []
        market_tokens = {}  # {market_id: (yes_id, no_id)}
        for m in filtered:
            raw = m.get("clobTokenIds")
            if raw:
                try:
                    tids = json.loads(raw) if isinstance(raw, str) else raw
                    if isinstance(tids, list) and len(tids) >= 2:
                        all_token_ids.extend([tids[0], tids[1]])
                        market_tokens[m["id"]] = (tids[0], tids[1])
                except:
                    continue

        # 2. Fetch all order books in batch (very efficient)
        all_asks = await reader.get_batch_books(all_token_ids)

        # 3. Analyze markets using pre-fetched data
        async def analyze_market(m):
            try:
                tids = market_tokens.get(m["id"])
                if not tids:
                    return None
                
                yes_id, no_id = tids
                yes_asks = all_asks.get(yes_id, [])
                no_asks = all_asks.get(no_id, [])

                def get_best_price(asks):
                    if not asks: return None
                    return float(asks[0].get("price", 0)) if isinstance(asks[0], dict) else float(getattr(asks[0], "price", 0))

                yes_ask = get_best_price(yes_asks)
                no_ask = get_best_price(no_asks)

                if yes_ask is None or no_ask is None:
                    return None
                
                edge = evaluate_opportunity(
                    yes_ask, no_ask,
                    settings.min_edge_gross, settings.min_edge_net
                )
                if not edge:
                    return None
                
                # Check depth using pre-fetched asks
                def calculate_depth(asks, max_price):
                    depth = 0.0
                    for ask in asks:
                        price = float(ask.get("price", 0)) if isinstance(ask, dict) else float(getattr(ask, "price", 0))
                        size = float(ask.get("size", 0)) if isinstance(ask, dict) else float(getattr(ask, "size", 0))
                        if price <= max_price:
                            depth += size
                        else:
                            break
                    return depth

                depth_yes = calculate_depth(yes_asks, yes_ask)
                depth_no = calculate_depth(no_asks, no_ask)
                
                tokens_needed_yes = settings.trade_size_usdc / yes_ask
                tokens_needed_no = settings.trade_size_usdc / no_ask
                
                if depth_yes < tokens_needed_yes or depth_no < tokens_needed_no:
                    return None
                
                return {
                    "market_id": m["id"],
                    "token_yes_id": yes_id,
                    "token_no_id": no_id,
                    "yes_ask": yes_ask,
                    "no_ask": no_ask,
                    "edge_gross": edge["edge_gross"],
                    "edge_net": edge["edge_net"],
                    "bundle_cost": edge["bundle_cost"],
                    "best_ask_yes": yes_ask,
                    "best_ask_no": no_ask,
                    "depth_yes": depth_yes,
                    "depth_no": depth_no,
                }
            except Exception as e:
                logger.error(f"Error analyzing market {m.get('id')}: {e}")
                return None

        tasks = [analyze_market(m) for m in filtered]
        results = await asyncio.gather(*tasks)
        opportunities = [r for r in results if r is not None]

        ranked = rank_opportunities(opportunities)
        for opp_data in ranked[:5]:
            from backend.models.opportunity import Opportunity
            import datetime
            opp = Opportunity(
                id=f"{opp_data['market_id']}_{int(datetime.datetime.utcnow().timestamp())}",
                market_id=opp_data["market_id"],
                edge_gross=opp_data["edge_gross"],
                edge_net=opp_data["edge_net"],
                bundle_cost=opp_data["bundle_cost"],
                best_ask_yes=opp_data["best_ask_yes"],
                best_ask_no=opp_data["best_ask_no"],
                token_yes_id=opp_data.get("token_yes_id"),
                token_no_id=opp_data.get("token_no_id"),
                depth_yes=opp_data["depth_yes"],
                depth_no=opp_data["depth_no"],
                detected_at=datetime.datetime.utcnow(),
                status="detected"
            )
            create_opportunity(db, opp)

            # Alert via Telegram for detection (if not auto-executing and not throttled)
            if bot_state.mode != "auto" and not settings.simulation:
                import time
                now_ts = time.time()
                last_alert = alert_cache.get(opp.market_id, 0)
                
                if now_ts - last_alert > 1800:  # 30 minutes throttle
                    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
                    keyboard = [
                        [
                            InlineKeyboardButton("✅ Approve", callback_data=f"approve_{opp.id}"),
                            InlineKeyboardButton("⏩ Skip", callback_data=f"skip_{opp.id}")
                        ]
                    ]
                    reply_markup = InlineKeyboardMarkup(keyboard)
                    
                    detect_msg = (
                        f"🎯 <b>Opportunità Rilevata!</b>\n\n"
                        f"📈 <b>Market:</b> <code>{opp.market_id}</code>\n"
                        f"💰 <b>Edge Netto:</b> <pre>+{opp.edge_net*100:.2f}%</pre>\n"
                        f"⚖️ <b>Prices (Y/N):</b> <code>${opp.best_ask_yes:.3f} / ${opp.best_ask_no:.3f}</code>\n"
                        f"📦 <b>Bundle Cost:</b> <code>${opp.bundle_cost:.3f}</code>\n"
                        f"🚀 <b>Trade Size:</b> <code>{settings.trade_size_usdc} USDC</code>\n"
                        f"🌊 <b>Depth (Y/N):</b> <code>${opp.depth_yes:.0f} / ${opp.depth_no:.0f}</code>\n\n"
                        f"<i>Clicca su Approve per avviare l'esecuzione dei due leg.</i>"
                    )
                    try:
                        msg = await send_alert(detect_msg, reply_markup=reply_markup)
                        if msg:
                            opp.telegram_message_id = msg.message_id
                            db.commit()
                        alert_cache[opp.market_id] = now_ts
                    except Exception as e:
                        logger.error("Failed to send detection alert: %s", e)

            # Auto-execute in auto mode (only if ARMED)
            if bot_state.mode == "auto" and bot_state.armed:
                from bot.execution_engine.bundle_executor import BundleExecutor
                om = OrderManager.from_settings(settings)
                executor = BundleExecutor(om, leg1_timeout=settings.leg1_timeout_seconds)
                opp_data["size"] = settings.trade_size_usdc
                result = executor.execute_bundle(opp_data)
                
                # Update bot state
                if result['status'] == 'bundle_complete':
                    bot_state.open_orders += 2
                    bot_state.capital_locked += (opp_data["yes_ask"] + opp_data["no_ask"]) * opp_data["size"]
                    
                    # Create a Position record
                    from backend.models.position import Position
                    pos = Position(
                        id=f"pos_{opp.id}",
                        market_id=opp.market_id,
                        size_yes=float(opp_data["size"]) / opp_data["yes_ask"] if opp_data["yes_ask"] else 0,
                        size_no=float(opp_data["size"]) / opp_data["no_ask"] if opp_data["no_ask"] else 0,
                        avg_cost=opp.bundle_cost,
                        payout_expected=float(opp_data["size"]) * 2,
                        status="open",
                        created_at=datetime.datetime.utcnow()
                    )
                    db.add(pos)
                    db.commit()

                    # Notify via Telegram
                    leg1 = result.get("leg1", {})
                    leg2 = result.get("leg2", {})
                    sim_tag = " [SIM]" if settings.simulation else ""
                    
                    alert_msg = (
                        f"✅ <b>Arbitrage Executed!</b>{sim_tag}\n\n"
                        f"📈 <b>Market:</b> <code>{opp.market_id}</code>\n"
                        f"💰 <b>Edge:</b> <code>{opp.edge_net*100:.2f}%</code>\n\n"
                        f"<b>Leg 1 (YES):</b>\n"
                        f"🔹 Price: <code>${float(leg1.get('price', 0)):.3f}</code>\n"
                        f"🔹 Size: <code>{leg1.get('size')}</code>\n\n"
                        f"<b>Leg 2 (NO):</b>\n"
                        f"🔹 Price: <code>${float(leg2.get('price', 0)):.3f}</code>\n"
                        f"🔹 Size: <code>{leg2.get('size')}</code>\n\n"
                        f"🚀 Status: <b>{result['status']}</b>"
                    )
                    try:
                        await send_alert(alert_msg)
                    except Exception as e:
                        logger.error("Failed to send execution alert: %s", e)
                    
                    extra_msg = f"Auto-executed {opp.id}: {result['status']}"
                    create_log(db, "INFO", "execution", extra_msg)
                else:
                    create_log(db, "WARNING", "execution", f"Execution failed for {opp.id}: {result['status']}")
                    try:
                        await send_alert(f"⚠️ <b>Execution Alert</b>\nFailed to execute {opp.id}: <code>{result['status']}</code>")
                    except Exception as e:
                        logger.error("Failed to send failure alert: %s", e)

        # Only persist a scan summary when something actionable happened.
        # A per-cycle "Scanned N markets, found 0" row every few seconds is
        # pure noise and, on the hot DB, still churns tmpfs for nothing.
        if ranked:
            create_log(db, "INFO", "scanner",
                       f"Scanned {len(markets)} markets, found {len(ranked)} opportunities")
            logger.info("Scanner cycle: %d markets, %d opportunities", len(markets), len(ranked))
        else:
            logger.debug("Scanner cycle: %d markets, 0 opportunities", len(markets))

    except Exception as e:
        logger.error("Scanner error: %s", e)
        create_log(db, "ERROR", "scanner", str(e))
    finally:
        db.close()


async def position_monitor_job():
    from bot.scanner.position_monitor import check_open_positions
    await check_open_positions()



def start_scheduler():
    try:
        # Validation
        if settings.scan_interval_seconds < 1:
            logger.error("Invalid scan interval: %s", settings.scan_interval_seconds)
            return False

        # Check if job already exists
        if scheduler.get_job("scanner_job"):
            logger.info("Scheduler already running, job 'scanner_job' exists.")
            return True

        scheduler.add_job(
            scanner_job,
            trigger=IntervalTrigger(seconds=settings.scan_interval_seconds),
            id="scanner_job",
            replace_existing=True
        )

        if not scheduler.get_job("position_monitor_job"):
            scheduler.add_job(
                position_monitor_job,
                trigger=IntervalTrigger(seconds=settings.scan_interval_seconds * 2), # Run half as frequently as scanner
                id="position_monitor_job",
                replace_existing=True
            )
        
        # Start if not already running
        if not scheduler.running:
            scheduler.start()
            logger.info("Scheduler started with interval %ds", settings.scan_interval_seconds)
        else:
            logger.info("Added jobs to already running scheduler")
        
        return True
            
    except Exception as e:
        logger.error("Failed to start scheduler: %s", e)
        return False


def stop_scheduler():
    try:
        if scheduler.get_job("scanner_job"):
            scheduler.remove_job("scanner_job")
            logger.info("Scanner job removed")
        if scheduler.get_job("position_monitor_job"):
            scheduler.remove_job("position_monitor_job")
            logger.info("Position monitor job removed")
        else:
            logger.info("No active scanner job to stop")
            
        # We don't shutdown the scheduler completely so it can be reused
        # but we could pause it if no jobs are left
        if scheduler.running:
            logger.info("Scheduler remains running (idle)")
    except Exception as e:
        logger.error("Error stopping scanner job: %s", e)

def update_job_intervals(new_interval_seconds: int):
    try:
        from apscheduler.triggers.interval import IntervalTrigger
        if scheduler.get_job("scanner_job"):
            scheduler.reschedule_job("scanner_job", trigger=IntervalTrigger(seconds=new_interval_seconds))
        if scheduler.get_job("position_monitor_job"):
            scheduler.reschedule_job("position_monitor_job", trigger=IntervalTrigger(seconds=new_interval_seconds * 2))
        logger.info(f"Scheduler intervals updated to {new_interval_seconds}s")
    except Exception as e:
        logger.error(f"Failed to update scheduler intervals: {e}")

