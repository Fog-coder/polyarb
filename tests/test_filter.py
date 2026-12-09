import pytest
from bot.opportunity_engine.filter import apply_filters
from datetime import datetime, timedelta, timezone


def make_market(id, volume=10000, active=True, closed=False, end_hours=48):
    end = (datetime.now(timezone.utc) + timedelta(hours=end_hours)).isoformat().replace("+00:00", "Z")
    return {"id": id, "volumeNum": volume, "volume": str(volume), "active": active, "closed": closed,
            "endDate": end, "enableOrderBook": True, "clobTokenIds": '["111", "222"]'}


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


def test_filter_expired_market():
    # Gamma keeps some markets active=True after endDate: they must be skipped.
    markets = [make_market("m1", end_hours=-2), make_market("m2")]
    ids = [m["id"] for m in apply_filters(markets, min_volume=0, blacklist=set())]
    assert ids == ["m2"]


def test_filter_min_hours_to_resolution():
    markets = [make_market("m1", end_hours=2), make_market("m2", end_hours=48)]
    ids = [m["id"] for m in apply_filters(markets, min_volume=0, blacklist=set(), min_hours_to_resolution=24)]
    assert ids == ["m2"]


def test_filter_needs_two_tokens_and_orderbook():
    no_book = make_market("m1")
    no_book["enableOrderBook"] = False
    multi = make_market("m2")
    multi["clobTokenIds"] = '["1", "2", "3"]'
    assert apply_filters([no_book, multi, make_market("m3")], min_volume=0, blacklist=set())[0]["id"] == "m3"
