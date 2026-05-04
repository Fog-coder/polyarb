import logging
import asyncio
from backend.config import settings
from backend.core.bot_state import bot_state
from bot.scanner.orderbook_reader import OrderBookReader
from bot.execution_engine.order_manager import OrderManager
from bot.execution_engine.exit_executor import ExitExecutor
from backend.repositories.log_repo import create_log
from sqlalchemy.orm import Session
from backend.database import SessionLocal
from backend.models.position import Position
from tg_bot.handlers.alerts import send_alert
import datetime

logger = logging.getLogger(__name__)

async def check_open_positions():
    if not getattr(settings, 'early_exit_enabled', True):
        return

    # Check mode: only auto exit if armed and in auto mode
    if bot_state.mode != "auto" or not bot_state.armed:
        return

    db: Session = SessionLocal()
    try:
        open_positions = db.query(Position).filter(Position.status == "open").all()
        if not open_positions:
            return

        reader = OrderBookReader()
        
        # Collect token IDs
        all_token_ids = []
        for p in open_positions:
            if p.token_yes_id and p.token_no_id:
                all_token_ids.extend([p.token_yes_id, p.token_no_id])

        if not all_token_ids:
            return

        # Fetch all books in batch
        all_bids = await reader.get_batch_books(all_token_ids)

        async def evaluate_position(pos):
            try:
                yes_bids = all_bids.get(pos.token_yes_id, [])
                no_bids = all_bids.get(pos.token_no_id, [])

                def get_best_bid(bids):
                    if not bids: return 0.0
                    return float(bids[0].get("price", 0)) if isinstance(bids[0], dict) else float(getattr(bids[0], "price", 0))

                yes_bid = get_best_bid(yes_bids)
                no_bid = get_best_bid(no_bids)

                if yes_bid == 0 or no_bid == 0:
                    return None

                # Calculate current exit edge (same logic as arb but for exit)
                # We use the sum of bids for the exit value
                bundle_bid_sum = yes_bid + no_bid
                edge_gross = bundle_bid_sum - pos.avg_cost
                
                # Net edge: subtract fees and slippage to match arb logic
                # Using same defaults as in edge_calculator.py
                fee_rate = getattr(settings, 'fee_rate', 0.002)
                slippage_buffer = getattr(settings, 'slippage_buffer', 0.003)
                edge_net = edge_gross - fee_rate - slippage_buffer

                min_edge_exit = getattr(settings, 'min_early_exit_profit_percent', 0.02)

                if edge_net > min_edge_exit:
                    return {
                        "position": pos,
                        "yes_bid": yes_bid,
                        "no_bid": no_bid,
                        "profit_percent": edge_net,
                        "profit_usd": edge_net * ((pos.size_yes + pos.size_no) / 2)
                    }
                return None
            except Exception as e:
                logger.error(f"Error evaluating position {pos.id}: {e}")
                return None

        tasks = [evaluate_position(p) for p in open_positions]
        results = await asyncio.gather(*tasks)
        opportunities = [r for r in results if r is not None]

        if opportunities:
            om = OrderManager.from_settings(settings)
            executor = ExitExecutor(om, timeout=settings.leg1_timeout_seconds)

            for opp in opportunities:
                pos = opp["position"]
                pos_dict = {
                    "token_yes_id": pos.token_yes_id,
                    "token_no_id": pos.token_no_id,
                    "size_yes": pos.size_yes,
                    "size_no": pos.size_no
                }
                
                result = executor.execute_early_exit(pos_dict, opp["yes_bid"], opp["no_bid"])
                
                if result["status"] == "exit_complete":
                    pos.status = "closed"
                    # Update bot state (release capital, decrement open orders)
                    bot_state.open_orders -= 2
                    bot_state.capital_locked -= ((pos.size_yes + pos.size_no) / 2 * pos.avg_cost)
                    bot_state.daily_pnl += opp["profit_usd"]
                    
                    db.commit()

                    sim_tag = " [SIM]" if settings.simulation else ""
                    alert_msg = (
                        f"🚀 <b>Early Exit Executed!</b>{sim_tag}\n\n"
                        f"📈 <b>Market:</b> <code>{pos.market_id}</code>\n"
                        f"💰 <b>Net Profit:</b> <code>+{opp['profit_percent']*100:.2f}% (${opp['profit_usd']:.2f})</code>\n"
                        f"🔓 <b>Capital Freed.</b>"
                    )
                    try:
                        await send_alert(alert_msg)
                    except:
                        pass
                    create_log(db, "INFO", "execution", f"Early exit complete for {pos.id}, profit: {opp['profit_usd']:.2f}")

                elif result["status"] == "partial_exit":
                    pos.status = "partial_close"
                    db.commit()
                    create_log(db, "WARNING", "execution", f"Partial exit for {pos.id}")
                    try:
                        await send_alert(f"⚠️ <b>Partial Exit Alert</b>\nMarket: <code>{pos.market_id}</code>\nManual intervention may be required.")
                    except:
                        pass

    except Exception as e:
        logger.error("Position monitor error: %s", e)
        create_log(db, "ERROR", "scanner", f"Position monitor: {str(e)}")
    finally:
        db.close()
