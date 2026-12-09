"""One place that turns an approved opportunity into a position.

Scheduler (auto mode), Telegram (Approve button) and the REST API all call
`execute_opportunity`, so risk checks, sizing, DB records and bot_state
bookkeeping are identical whatever triggered the trade.
"""
import asyncio
import datetime
import logging
import threading
from typing import Optional

from backend.config import settings
from backend.core.bot_state import bot_state
from backend.database import SessionLocal
from backend.models.opportunity import Opportunity
from backend.models.order import Order
from backend.models.position import Position
from backend.repositories.log_repo import create_log
from bot.execution_engine.bundle_executor import BundleExecutor
from bot.execution_engine.order_manager import OrderManager
from bot.risk.circuit_breaker import check_circuit_breaker, trip
from bot.risk.risk_manager import pre_trade_checks
from bot.scanner.edge_calculator import bundle_shares, taker_fee_per_share

logger = logging.getLogger(__name__)

EXECUTABLE_STATUSES = ("detected", "approved")

# Serialises executions: two bundles must never pass the risk checks at the same time.
# A threading lock (not asyncio) because the API, Telegram and scheduler run on different event loops.
_execution_lock = threading.Lock()


def _now() -> datetime.datetime:
    return datetime.datetime.utcnow()


def plan_bundle(opp: Opportunity, trade_size_usdc: float) -> dict:
    """Shares per leg and total cost for an opportunity, fees included."""
    fee_yes = taker_fee_per_share(opp.best_ask_yes, opp.fee_rate or 0.0, opp.fee_exponent or 1.0)
    fee_no = taker_fee_per_share(opp.best_ask_no, opp.fee_rate or 0.0, opp.fee_exponent or 1.0)
    fees = fee_yes + fee_no
    shares = bundle_shares(trade_size_usdc, opp.best_ask_yes, opp.best_ask_no, fees)
    cost_per_bundle = opp.best_ask_yes + opp.best_ask_no + fees
    return {
        "shares": shares,
        "cost_per_bundle": round(cost_per_bundle, 6),
        "total_cost": round(shares * cost_per_bundle, 4),
        "payout": shares,
        "expected_profit": round(shares * (1 - cost_per_bundle), 4),
    }


def _record_order(db, opp: Opportunity, leg_no: int, side: str, leg: Optional[dict]) -> None:
    if not leg:
        return
    filled = leg.get("status") == "FILLED"
    db.add(Order(
        id=f"{opp.id}_leg{leg_no}_{int(_now().timestamp() * 1000)}",
        opportunity_id=opp.id,
        leg=leg_no,
        side=side,
        token_id=leg.get("tokenID"),
        price=float(leg.get("price") or 0),
        size=float(leg.get("size") or 0),
        status="filled" if filled else ("rejected" if leg.get("status") == "REJECTED" else "unknown"),
        order_id=leg.get("orderID"),
        placed_at=_now(),
        filled_at=_now() if filled else None,
        fill_price=float(leg.get("price") or 0) if filled else None,
        fill_size=float(leg.get("filled_size") or 0),
    ))


def _execute_sync(opp_id: str, source: str) -> dict:
    with _execution_lock, SessionLocal() as db:
        opp = db.query(Opportunity).filter(Opportunity.id == opp_id).first()
        if not opp:
            return {"status": "not_found"}
        if opp.status not in EXECUTABLE_STATUSES:
            return {"status": f"already_{opp.status}"}

        bot_state.reset_daily_if_needed()
        bot_state.sync_from_db(db)

        ok, msg = check_circuit_breaker()
        if not ok:
            return {"status": "circuit_breaker", "reason": msg}

        plan = plan_bundle(opp, settings.trade_size_usdc)
        if plan["shares"] <= 0:
            return {"status": "invalid_size", "reason": "trade size too small for these prices"}

        ok, msg = pre_trade_checks(plan["total_cost"])
        if not ok:
            create_log(db, "WARNING", "risk", f"Trade {opp.id} blocked: {msg}")
            return {"status": "risk_blocked", "reason": msg}

        opp.status = "executing"
        opp.approved_at = opp.approved_at or _now()
        db.commit()

        executor = BundleExecutor(OrderManager.from_settings(settings))
        result = executor.execute_bundle({
            "token_yes_id": opp.token_yes_id,
            "token_no_id": opp.token_no_id,
            "yes_ask": opp.best_ask_yes,
            "no_ask": opp.best_ask_no,
            "shares": plan["shares"],
            "tick_size": opp.tick_size or "0.01",
            "neg_risk": bool(opp.neg_risk),
        })
        result["plan"] = plan
        result["market_id"] = opp.market_id
        result["opportunity_id"] = opp.id

        _record_order(db, opp, 1, "BUY_YES", result.get("leg1"))
        _record_order(db, opp, 2, "BUY_NO", result.get("leg2"))
        opp.executed_at = _now()

        if result["status"] == "bundle_complete":
            opp.status = "executed"
            db.add(Position(
                id=f"pos_{opp.id}",
                market_id=opp.market_id,
                token_yes_id=opp.token_yes_id,
                token_no_id=opp.token_no_id,
                size_yes=plan["shares"],
                size_no=plan["shares"],
                avg_cost=plan["cost_per_bundle"],
                cost_basis=plan["total_cost"],
                payout_expected=plan["payout"],
                tick_size=opp.tick_size or "0.01",
                neg_risk=bool(opp.neg_risk),
                status="open",
                created_at=_now(),
            ))
            bot_state.trades_today += 1
            create_log(db, "INFO", "execution",
                       f"[{source}] Bundle filled {opp.id}: {plan['shares']} shares/leg, "
                       f"cost {plan['total_cost']}, expected profit {plan['expected_profit']}")
        elif result["status"] == "partial_fill":
            opp.status = "partial_fill"
            leg_yes, leg_no = result.get("leg1") or {}, result.get("leg2") or {}
            yes_filled = float(leg_yes.get("filled_size") or 0)
            no_filled = float(leg_no.get("filled_size") or 0)
            db.add(Position(
                id=f"pos_{opp.id}",
                market_id=opp.market_id,
                token_yes_id=opp.token_yes_id,
                token_no_id=opp.token_no_id,
                size_yes=yes_filled,
                size_no=no_filled,
                avg_cost=plan["cost_per_bundle"],
                cost_basis=round(yes_filled * opp.best_ask_yes + no_filled * opp.best_ask_no, 4),
                payout_expected=min(yes_filled, no_filled),
                tick_size=opp.tick_size or "0.01",
                neg_risk=bool(opp.neg_risk),
                status="unhedged",
                created_at=_now(),
            ))
            trip(f"partial fill on {opp.id}")
            note = " Outcome of a leg is UNKNOWN: check the account on Polymarket." if result.get("uncertain") else ""
            create_log(db, "ERROR", "execution",
                       f"[{source}] PARTIAL FILL {opp.id}: YES {yes_filled} / NO {no_filled}. Bot disarmed.{note}")
        else:
            opp.status = "no_fill"
            create_log(db, "WARNING", "execution", f"[{source}] No fill for {opp.id}: {result['status']}")

        db.commit()
        bot_state.sync_from_db(db)
        return result


async def execute_opportunity(opp_id: str, source: str = "manual") -> dict:
    """Run risk checks and execute one opportunity without blocking the event loop."""
    try:
        return await asyncio.to_thread(_execute_sync, opp_id, source)
    except Exception as e:
        logger.exception("Execution crashed for %s", opp_id)
        return {"status": "error", "reason": str(e)}


def format_execution_message(result: dict) -> str:
    """Telegram HTML summary of an execution result."""
    sim = " [SIM]" if settings.simulation else ""
    status = result.get("status")
    if status == "bundle_complete":
        plan = result["plan"]
        return (
            f"✅ <b>Bundle filled</b>{sim}\n\n"
            f"📈 <b>Market:</b> <code>{result['market_id']}</code>\n"
            f"📦 <b>Shares per leg:</b> <code>{plan['shares']}</code>\n"
            f"⚖️ <b>YES / NO:</b> <code>${result['leg1']['price']:.3f} / ${result['leg2']['price']:.3f}</code>\n"
            f"💸 <b>Cost (fees incl.):</b> <code>${plan['total_cost']:.2f}</code>\n"
            f"🎯 <b>Payout at resolution:</b> <code>${plan['payout']:.2f}</code>\n"
            f"💰 <b>Locked profit:</b> <code>${plan['expected_profit']:.2f}</code>"
        )
    if status == "partial_fill":
        hedge = result.get("hedge") or {}
        return (
            f"🚨 <b>PARTIAL FILL: position not hedged</b>{sim}\n\n"
            f"📈 <b>Market:</b> <code>{result['market_id']}</code>\n"
            f"YES leg: <code>{result['leg1'].get('status')}</code> · NO leg: <code>{result['leg2'].get('status')}</code>\n"
            f"Unhedged YES: <code>{hedge.get('unhedged_yes', 0)}</code> · NO: <code>{hedge.get('unhedged_no', 0)}</code>\n"
            + ("⚠️ The outcome of a leg is <b>unknown</b>: check your positions and open orders "
               "on Polymarket before trusting these numbers.\n" if result.get("uncertain") else "")
            + "\n"
            f"The bot has been <b>disarmed</b>. Close or hedge the position manually, "
            f"then mark it closed and re-arm."
        )
    if status == "no_fill":
        return f"⏩ <b>No fill</b>{sim}: the prices moved before both legs could fill. Nothing was bought."
    reason = result.get("reason", "")
    return f"⚠️ <b>Not executed</b>{sim}: <code>{status}</code> {reason}"
