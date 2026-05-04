import logging
from backend.config import settings
from backend.core.bot_state import bot_state
from bot.risk.risk_manager import check_daily_loss, check_capital_locked, check_open_orders

logger = logging.getLogger(__name__)


def check_circuit_breaker() -> tuple[bool, str]:
    for check_fn, label in [
        (check_daily_loss, "daily_loss"),
        (check_capital_locked, "capital_locked"),
        (check_open_orders, "open_orders"),
    ]:
        ok, msg = check_fn()
        if not ok:
            logger.warning("Circuit breaker triggered: %s - %s", label, msg)
            bot_state.armed = False
            return False, msg
    return True, "OK"
