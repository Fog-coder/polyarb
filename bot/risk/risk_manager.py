import logging
from backend.config import settings
from backend.core.bot_state import bot_state

logger = logging.getLogger(__name__)


def check_daily_loss() -> tuple[bool, str]:
    if bot_state.daily_pnl <= -settings.daily_loss_limit_usdc:
        return False, f"Daily loss limit reached: {bot_state.daily_pnl:.2f}"
    return True, "OK"


def check_capital_locked(extra: float = 0.0) -> tuple[bool, str]:
    """Fail if current locked capital plus `extra` (the next trade) exceeds the limit."""
    if bot_state.capital_locked + extra > settings.max_capital_locked_usdc:
        return False, f"Max capital locked: {bot_state.capital_locked:.2f} + {extra:.2f}"
    return True, "OK"


def check_open_orders() -> tuple[bool, str]:
    if bot_state.open_orders >= settings.max_open_orders:
        return False, f"Max open orders: {bot_state.open_orders}"
    return True, "OK"


def check_open_positions() -> tuple[bool, str]:
    if bot_state.open_positions >= settings.max_open_positions:
        return False, f"Max open positions: {bot_state.open_positions}"
    return True, "OK"


def check_trade_count() -> tuple[bool, str]:
    if bot_state.trades_today >= settings.max_trades_per_day:
        return False, f"Max trades per day: {bot_state.trades_today}"
    return True, "OK"


def check_unhedged() -> tuple[bool, str]:
    if bot_state.unhedged_exposure:
        return False, "Unhedged position open: resolve it manually, then re-arm"
    return True, "OK"


def pre_trade_checks(trade_cost: float) -> tuple[bool, str]:
    """All checks that must pass before a new bundle is sent."""
    for ok, msg in (
        check_unhedged(),
        check_daily_loss(),
        check_capital_locked(trade_cost),
        check_open_positions(),
        check_trade_count(),
    ):
        if not ok:
            return False, msg
    return True, "OK"
