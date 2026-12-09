"""Early exit: sell a hedged position back to the book when the bids pay more than we paid.

Holding a YES+NO bundle to resolution pays 1 pUSD per share. If, before that,
best YES bid + best NO bid (minus taker fees) is above what we paid, selling
now locks the profit earlier and frees the capital.
"""
import asyncio
import datetime
import logging

from backend.config import settings
from backend.core.bot_state import bot_state
from backend.database import SessionLocal
from backend.models.position import Position
from backend.repositories.log_repo import create_log
from bot.execution_engine.exit_executor import ExitExecutor
from bot.execution_engine.order_manager import OrderManager
from bot.scanner.book_utils import best_price, depth_at_price
from bot.scanner.edge_calculator import taker_fee_per_share
from bot.scanner.orderbook_reader import OrderBookReader
from tg_bot.handlers.alerts import send_alert

logger = logging.getLogger(__name__)


def evaluate_exit(pos: Position, books: dict, fee_rate: float = 0.0, fee_exponent: float = 1.0) -> dict | None:
    yes_bids = books.get(pos.token_yes_id, {}).get("bids", [])
    no_bids = books.get(pos.token_no_id, {}).get("bids", [])
    yes_bid, no_bid = best_price(yes_bids), best_price(no_bids)
    if not yes_bid or not no_bid:
        return None
    shares = min(pos.size_yes, pos.size_no)
    if depth_at_price(yes_bids, yes_bid, "SELL") < shares or depth_at_price(no_bids, no_bid, "SELL") < shares:
        return None

    fees = taker_fee_per_share(yes_bid, fee_rate, fee_exponent) + taker_fee_per_share(no_bid, fee_rate, fee_exponent)
    proceeds_per_share = yes_bid + no_bid - fees - settings.slippage_buffer
    profit_per_share = proceeds_per_share - pos.avg_cost
    profit_percent = profit_per_share / pos.avg_cost if pos.avg_cost else 0.0
    if profit_percent <= settings.min_early_exit_profit_percent:
        return None
    return {
        "yes_bid": yes_bid,
        "no_bid": no_bid,
        "profit_percent": profit_percent,
        "profit_usd": round(profit_per_share * shares, 4),
    }


async def check_open_positions():
    if not settings.early_exit_enabled:
        return
    if bot_state.mode != "auto" or not bot_state.armed:
        return

    db = SessionLocal()
    try:
        open_positions = db.query(Position).filter(
            Position.status == "open", Position.token_yes_id.isnot(None), Position.token_no_id.isnot(None)
        ).all()
        if not open_positions:
            return

        token_ids = [t for p in open_positions for t in (p.token_yes_id, p.token_no_id)]
        books = await OrderBookReader().get_batch_books(token_ids)

        om = OrderManager.from_settings(settings)
        executor = ExitExecutor(om)
        for pos in open_positions:
            exit_plan = evaluate_exit(pos, books)
            if not exit_plan:
                continue

            result = await asyncio.to_thread(executor.execute_early_exit, {
                "token_yes_id": pos.token_yes_id,
                "token_no_id": pos.token_no_id,
                "size_yes": pos.size_yes,
                "size_no": pos.size_no,
                "tick_size": pos.tick_size or "0.01",
                "neg_risk": bool(pos.neg_risk),
            }, exit_plan["yes_bid"], exit_plan["no_bid"])

            sim = " [SIM]" if settings.simulation else ""
            if result["status"] == "exit_complete":
                pos.status = "closed"
                bot_state.daily_pnl += exit_plan["profit_usd"]
                db.commit()
                create_log(db, "INFO", "execution",
                           f"Early exit complete for {pos.id}, profit: {exit_plan['profit_usd']:.2f}")
                await send_alert(
                    f"🚀 <b>Early exit</b>{sim}\n\n📈 <b>Market:</b> <code>{pos.market_id}</code>\n"
                    f"💰 <b>Profit:</b> <code>+{exit_plan['profit_percent'] * 100:.2f}% "
                    f"(${exit_plan['profit_usd']:.2f})</code>"
                )
            elif result["status"] == "partial_exit":
                pos.status = "unhedged"
                db.commit()
                bot_state.armed = False
                create_log(db, "ERROR", "execution", f"Partial exit for {pos.id}. Bot disarmed.")
                await send_alert(
                    f"🚨 <b>Partial exit</b>{sim}: only one leg sold on <code>{pos.market_id}</code>. "
                    f"Bot disarmed, manual intervention needed."
                )
        bot_state.sync_from_db(db)
    except Exception as e:
        logger.exception("Position monitor error")
        create_log(db, "ERROR", "scanner", f"Position monitor: {e}")
    finally:
        db.close()
