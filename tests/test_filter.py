import pytest
from bot.opportunity_engine.filter import apply_filters
from datetime import datetime, timedelta, timezone


def make_market(id, volume=10000, active=True, closed=False, end_hours=48):
    end = (datetime.now(timezone.utc) + timedelta(hours=end_hours)).isoformat()
    return {"id": id, "volume": volume, "active": active, "closed": closed, "end_date": end}


def test_filter_min_volume():
    markets = [make_market("m1", volume=1000), make_market("m2", volume=10000)]
    result = apply_filters(markets, min_volume=5000, blacklist=set())
    ids = [m["id"] for m in result]
    assert "m1" not in ids
    assert "m2" in ids


def test_filter_blacklist():
    markets = [make_market("m1"), make_market("m2")]
    result = apply_filters(markets, min_volume=0, blacklist={"m1"})
    ids = [m["id"] for m in result]
    assert "m1" not in ids
    assert "m2" in ids


def test_filter_closed():
    markets = [make_market("m1", closed=True)]
    result = apply_filters(markets, min_volume=0, blacklist=set())
    assert len(result) == 0
