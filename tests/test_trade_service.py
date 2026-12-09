import asyncio
import datetime

import pytest

from backend.config import settings
from backend.core.bot_state import bot_state
from backend.database import SessionLocal, init_db
from backend.models.market import Market
from backend.models.opportunity import Opportunity
from backend.models.position import Position
from bot.execution_engine import order_manager as om_module
from bot.execution_engine import trade_service


@pytest.fixture(autouse=True)
def fresh_state(monkeypatch):
    init_db()
    with SessionLocal() as db:
        for model in (Position, Opportunity, Market):
            db.query(model).delete()
        db.commit()
    bot_state.__init__()
    bot_state.armed = True
    monkeypatch.setattr(settings, "trade_size_usdc", 50)
    monkeypatch.setattr(settings, "max_capital_locked_usdc", 500)
    yield


def add_opp(opp_id="m1_1", yes=0.45, no=0.50):
    with SessionLocal() as db:
        if not db.get(Market, "m1"):
            db.add(Market(id="m1", title="Test", status="active", volume=1e6, created_at=datetime.datetime.utcnow()))
        db.add(Opportunity(
            id=opp_id, market_id="m1", edge_gross=1 - yes - no, edge_net=0.04, bundle_cost=yes + no,
            best_ask_yes=yes, best_ask_no=no, token_yes_id="Y", token_no_id="N",
            fee_rate=0.0, fee_exponent=1.0, tick_size="0.01", neg_risk=False,
            detected_at=datetime.datetime.utcnow(), status="detected",
        ))
        db.commit()


def use_books(monkeypatch, yes_size, no_size):
    books = {
        "Y": {"asks": [{"price": "0.45", "size": str(yes_size)}], "bids": []},
        "N": {"asks": [{"price": "0.50", "size": str(no_size)}], "bids": []},
    }
    monkeypatch.setattr(om_module, "_fetch_book_sync", lambda token_id: books[token_id])


def test_successful_bundle_creates_hedged_position(monkeypatch):
    use_books(monkeypatch, 1000, 1000)
    add_opp()
    result = asyncio.run(trade_service.execute_opportunity("m1_1"))
    assert result["status"] == "bundle_complete"
    with SessionLocal() as db:
        pos = db.get(Position, "pos_m1_1")
        assert pos.size_yes == pos.size_no == 52.63
        assert pos.payout_expected == 52.63
        assert pos.cost_basis == pytest.approx(52.63 * 0.95, abs=0.01)
        assert db.get(Opportunity, "m1_1").status == "executed"
    assert bot_state.open_positions == 1
    assert bot_state.capital_locked == pytest.approx(50, abs=0.05)


def test_partial_fill_disarms_and_blocks_next_trade(monkeypatch):
    use_books(monkeypatch, 1000, 5)
    add_opp()
    result = asyncio.run(trade_service.execute_opportunity("m1_1"))
    assert result["status"] == "partial_fill"
    assert bot_state.armed is False
    assert bot_state.unhedged_exposure is True

    use_books(monkeypatch, 1000, 1000)
    add_opp("m1_2")
    blocked = asyncio.run(trade_service.execute_opportunity("m1_2"))
    assert blocked["status"] == "circuit_breaker"


def test_capital_limit_blocks_trade(monkeypatch):
    use_books(monkeypatch, 1000, 1000)
    monkeypatch.setattr(settings, "max_capital_locked_usdc", 40)
    add_opp()
    result = asyncio.run(trade_service.execute_opportunity("m1_1"))
    assert result["status"] == "risk_blocked"


def test_opportunity_is_not_executed_twice(monkeypatch):
    use_books(monkeypatch, 1000, 1000)
    add_opp()
    asyncio.run(trade_service.execute_opportunity("m1_1"))
    again = asyncio.run(trade_service.execute_opportunity("m1_1"))
    assert again["status"] == "already_executed"


def test_resolve_endpoint_clears_unhedged_lock(monkeypatch):
    from fastapi.testclient import TestClient
    from backend.main import app

    use_books(monkeypatch, 1000, 5)
    add_opp()
    asyncio.run(trade_service.execute_opportunity("m1_1"))
    assert bot_state.unhedged_exposure is True

    client = TestClient(app)
    assert client.post("/positions/pos_m1_1/resolve").json()["unhedged_exposure"] is False
    assert client.post("/positions/pos_m1_1/resolve").status_code == 409

    bot_state.armed = True
    use_books(monkeypatch, 1000, 1000)
    add_opp("m1_2")
    assert asyncio.run(trade_service.execute_opportunity("m1_2"))["status"] == "bundle_complete"
