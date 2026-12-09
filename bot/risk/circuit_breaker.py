import logging
from backend.core.bot_state import bot_state
from bot.risk.risk_manager import check_daily_loss, check_unhedged

logger = logging.getLogger(__name__)


def check_circuit_breaker() -> tuple[bool, str]:
    """Hard stops: when one trips, the bot is DISARMED until a human re-arms it.

    Soft limits (capital, open positions, trades per day) only skip the trade;
    they live in risk_manager.pre_trade_checks.
    """
    for check_fn, label in ((check_daily_loss, "daily_loss"), (check_unhedged, "unhedged")):
        ok, msg = check_fn()
        if not ok:
            if bot_state.armed:
                logger.warning("Circuit breaker triggered (%s): %s", label, msg)
            bot_state.armed = False
            return False, msg
    return True, "OK"


def trip(reason: str) -> None:
    logger.error("Circuit breaker tripped: %s", reason)
    bot_state.armed = False
