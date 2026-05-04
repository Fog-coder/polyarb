import pytest
from bot.risk.risk_manager import check_daily_loss, check_capital_locked, check_open_orders
from backend.config import Settings
from backend.core.bot_state import bot_state


def test_daily_loss_ok():
    bot_state.daily_pnl = -10.0
    ok, msg = check_daily_loss()
    assert ok is True


def test_daily_loss_exceeded():
    bot_state.daily_pnl = -50.0
    ok, msg = check_daily_loss()
    assert ok is False
    assert "loss" in msg.lower()


def test_capital_locked_ok():
    bot_state.capital_locked = 100.0
    ok, msg = check_capital_locked()
    assert ok is True


def test_capital_locked_exceeded():
    bot_state.capital_locked = 600.0
    ok, msg = check_capital_locked()
    assert ok is False


def test_open_orders_ok():
    bot_state.open_orders = 1
    ok, msg = check_open_orders()
    assert ok is True


def test_open_orders_exceeded():
    bot_state.open_orders = 5
    ok, msg = check_open_orders()
    assert ok is False
