import logging
from backend.config import settings
from backend.core.bot_state import bot_state

logger = logging.getLogger(__name__)


def check_daily_loss() -> tuple[bool, str]:
    if bot_state.daily_pnl <= -settings.daily_loss_limit_usdc:
        return False, f"Daily loss limit reached: {bot_state.daily_pnl}"
    return True, "OK"


def check_capital_locked() -> tuple[bool, str]:
    if bot_state.capital_locked >= settings.max_capital_locked_usdc:
        return False, f"Max capital locked: {bot_state.capital_locked}"
    return True, "OK"


def check_open_orders() -> tuple[bool, str]:
    if bot_state.open_orders >= settings.max_open_orders:
        return False, f"Max open orders: {bot_state.open_orders}"
    return True, "OK"


def check_trade_count() -> tuple[bool, str]:
    if bot_state.scan_count_today >= settings.max_trades_per_day:
        return False, f"Max trades per day: {bot_state.scan_count_today}"
    return True, "OK"
