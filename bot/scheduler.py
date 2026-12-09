import asyncio
import datetime
import logging
import time

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy.orm import Session

from backend.config import settings
from backend.core.bot_state import bot_state
from backend.database import SessionLocal
from backend.models.market import Market
from backend.models.opportunity import Opportunity
from backend.repositories.log_repo import create_log
from backend.repositories.opportunity_repo import create_opportunity
from bot.execution_engine.trade_service import execute_opportunity, format_execution_message
from bot.opportunity_engine.blacklist import BlacklistManager
from bot.opportunity_engine.filter import apply_filters, parse_token_ids
from bot.opportunity_engine.ranker import rank_opportunities
from bot.scanner.book_utils import best_price, depth_at_price
from bot.scanner.edge_calculator import bundle_shares, evaluate_opportunity
from bot.scanner.market_fetcher import MarketFetcher
from bot.scanner.orderbook_reader import OrderBookReader
from tg_bot.handlers.alerts import send_alert

logger = logging.getLogger(__name__)

scheduler = AsyncIOScheduler()
blacklist_mgr = BlacklistManager()
alert_cache = {}  # {market_id: last_alert_time}
ALERT_THROTTLE_SECONDS = 1800


def market_fee_params(market: dict) -> tuple[float, float]:
    """(rate, exponent) of the market's taker fee, from Gamma's feeSchedule."""
    if not market.get("feesEnabled"):
        return 0.0, 1.0
    schedule = market.get("feeSchedule") or {}
    try:
        return float(schedule.get("rate") or 0.0), float(schedule.get("exponent") or 1.0)
    except (TypeError, ValueError):
        return 0.0, 1.0


def _tick_size(market: dict) -> str:
    tick = market.get("orderPriceMinTickSize")
    return format(float(tick), "g") if tick else "0.01"


def analyze_market(market: dict, books: dict) -> dict | None:
    """Return an opportunity dict if YES ask + NO ask + fees < 1 with enough depth, else None."""
    tokens = parse_token_ids(market)
    if not tokens:
        return None
    yes_id, no_id = tokens
    yes_asks = books.get(yes_id, {}).get("asks", [])
    no_asks = books.get(no_id, {}).get("asks", [])
    yes_ask, no_ask = best_price(yes_asks), best_price(no_asks)
    if yes_ask is None or no_ask is None:
        return None

    fee_rate, fee_exponent = market_fee_params(market)
    edge = evaluate_opportunity(
        yes_ask, no_ask, settings.min_edge_gross, settings.min_edge_net,
        fee_rate=fee_rate, fee_exponent=fee_exponent, slippage_buffer=settings.slippage_buffer,
    )
    if not edge:
        return None

    shares = bundle_shares(settings.trade_size_usdc, yes_ask, no_ask, edge["fees_per_bundle"])
    min_size = float(market.get("orderMinSize") or 0)
    if shares <= 0 or shares < min_size:
        return None

    depth_yes = depth_at_price(yes_asks, yes_ask)
    depth_no = depth_at_price(no_asks, no_ask)
    if depth_yes < shares or depth_no < shares:
        return None

    return {
        "market_id": str(market["id"]),
        "token_yes_id": yes_id,
        "token_no_id": no_id,
        "yes_ask": yes_ask,
        "no_ask": no_ask,
        "edge_gross": edge["edge_gross"],
        "edge_net": edge["edge_net"],
        "bundle_cost": edge["bundle_cost"],
        "shares": shares,
        "depth_yes": depth_yes,
        "depth_no": depth_no,
        "fee_rate": fee_rate,
        "fee_exponent": fee_exponent,
        "tick_size": _tick_size(market),
        "neg_risk": bool(market.get("negRisk", False)),
    }


def _upsert_markets(db: Session, markets: list) -> None:
    for m in markets:
        market = db.query(Market).filter(Market.id == str(m["id"])).first()
        volume = float(m.get("volumeNum") or m.get("volume") or 0)
        if not market:
            db.add(Market(
                id=str(m["id"]),
                title=m.get("question", "Unknown Market"),
                status="active",
                volume=volume,
                created_at=datetime.datetime.utcnow(),
            ))
        else:
            market.title = m.get("question", market.title)
            market.volume = volume
    db.commit()


async def _send_detection_alert(db: Session, opp: Opportunity, shares: float) -> None:
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup

    now_ts = time.time()
    if now_ts - alert_cache.get(opp.market_id, 0) < ALERT_THROTTLE_SECONDS:
        return
    keyboard = InlineKeyboardMarkup([[
        InlineKeyboardButton("✅ Approve", callback_data=f"approve_{opp.id}"),
        InlineKeyboardButton("⏩ Skip", callback_data=f"skip_{opp.id}"),
    ]])
    sim = " [SIM]" if settings.simulation else ""
    text = (
        f"🎯 <b>Opportunity detected</b>{sim}\n\n"
        f"📈 <b>Market:</b> <code>{opp.market_id}</code>\n"
        f"💰 <b>Net edge:</b> <code>+{opp.edge_net * 100:.2f}%</code>\n"
        f"⚖️ <b>Asks (Y/N):</b> <code>${opp.best_ask_yes:.3f} / ${opp.best_ask_no:.3f}</code>\n"
        f"📦 <b>Bundle cost:</b> <code>${opp.bundle_cost:.3f}</code>\n"
        f"🚀 <b>Size:</b> <code>{shares} shares per leg</code>\n"
        f"🌊 <b>Depth (Y/N):</b> <code>{opp.depth_yes:.0f} / {opp.depth_no:.0f} shares</code>\n\n"
        f"<i>Approve sends both legs at once.</i>"
    )
    try:
        msg = await send_alert(text, reply_markup=keyboard)
        if msg:
            opp.telegram_message_id = msg.message_id
            db.commit()
        alert_cache[opp.market_id] = now_ts
    except Exception as e:
        logger.error("Failed to send detection alert: %s", e)


async def scanner_job():
    bot_state.reset_daily_if_needed()
    db: Session = SessionLocal()
    try:
        bot_state.last_scan_at = datetime.datetime.utcnow()
        bot_state.scan_count_today += 1
        bot_state.sync_from_db(db)

        markets = await MarketFetcher(max_markets=settings.max_markets_per_scan).fetch_active_markets()
        _upsert_markets(db, markets)

        filtered = apply_filters(
            markets, settings.min_market_volume_usd, blacklist_mgr.get_all(),
            min_hours_to_resolution=settings.min_time_to_resolution_hours,
        )

        token_ids = [tid for m in filtered for tid in parse_token_ids(m)]
        books = await OrderBookReader().get_batch_books(token_ids)

        opportunities = []
        for m in filtered:
            try:
                opp = analyze_market(m, books)
            except Exception as e:
                logger.error("Error analyzing market %s: %s", m.get("id"), e)
                opp = None
            if opp:
                opportunities.append(opp)

        ranked = rank_opportunities(opportunities)
        for opp_data in ranked[:5]:
            now = datetime.datetime.utcnow()
            opp = create_opportunity(db, Opportunity(
                id=f"{opp_data['market_id']}_{int(now.timestamp() * 1000)}",
                market_id=opp_data["market_id"],
                edge_gross=opp_data["edge_gross"],
                edge_net=opp_data["edge_net"],
                bundle_cost=opp_data["bundle_cost"],
                best_ask_yes=opp_data["yes_ask"],
                best_ask_no=opp_data["no_ask"],
                token_yes_id=opp_data["token_yes_id"],
                token_no_id=opp_data["token_no_id"],
                depth_yes=opp_data["depth_yes"],
                depth_no=opp_data["depth_no"],
                fee_rate=opp_data["fee_rate"],
                fee_exponent=opp_data["fee_exponent"],
                tick_size=opp_data["tick_size"],
                neg_risk=opp_data["neg_risk"],
                detected_at=now,
                status="detected",
            ))

            if bot_state.mode == "auto" and bot_state.armed:
                result = await execute_opportunity(opp.id, source="auto")
                if result["status"] in ("bundle_complete", "partial_fill", "no_fill"):
                    try:
                        await send_alert(format_execution_message(result))
                    except Exception as e:
                        logger.error("Failed to send execution alert: %s", e)
                if not bot_state.armed:
                    break  # circuit breaker tripped: stop trading this cycle
            elif bot_state.mode != "monitor":
                await _send_detection_alert(db, opp, opp_data["shares"])

        create_log(db, "INFO", "scanner",
                   f"Scanned {len(markets)} markets ({len(filtered)} eligible), found {len(ranked)} opportunities")
        logger.info("Scanner cycle: %d markets, %d eligible, %d opportunities",
                    len(markets), len(filtered), len(ranked))

    except Exception as e:
        logger.exception("Scanner error")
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

