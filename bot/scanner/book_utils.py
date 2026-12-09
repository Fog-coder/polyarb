"""Helpers to normalise Polymarket CLOB order books.

The CLOB `/book` and `/books` endpoints return price levels as strings and in
an order that is easy to misread: asks come sorted from the *highest* price
down, bids from the *lowest* price up. The best level is therefore the LAST
element of each list, not the first. Everything in the bot goes through these
helpers so that "best ask" always means the cheapest ask.
"""
from typing import Any, Dict, List, Tuple

Level = Tuple[float, float]  # (price, size)


def _level(raw: Any) -> Level:
    if isinstance(raw, dict):
        return float(raw.get("price", 0)), float(raw.get("size", 0))
    return float(getattr(raw, "price", 0)), float(getattr(raw, "size", 0))


def normalize_book(raw_book: Any) -> Dict[str, List[Level]]:
    """Return {"asks": cheapest first, "bids": highest first} as float tuples."""
    if not raw_book:
        return {"asks": [], "bids": []}
    if isinstance(raw_book, dict):
        raw_asks = raw_book.get("asks") or []
        raw_bids = raw_book.get("bids") or []
    else:
        raw_asks = getattr(raw_book, "asks", None) or []
        raw_bids = getattr(raw_book, "bids", None) or []

    asks = sorted((_level(a) for a in raw_asks), key=lambda lv: lv[0])
    bids = sorted((_level(b) for b in raw_bids), key=lambda lv: lv[0], reverse=True)
    asks = [lv for lv in asks if lv[1] > 0]
    bids = [lv for lv in bids if lv[1] > 0]
    return {"asks": asks, "bids": bids}


def best_price(levels: List[Level]) -> float | None:
    return levels[0][0] if levels else None


def depth_at_price(levels: List[Level], limit_price: float, side: str = "BUY") -> float:
    """Shares available at `limit_price` or better.

    For BUY, `levels` are asks (cheapest first) and we sum while price <= limit.
    For SELL, `levels` are bids (highest first) and we sum while price >= limit.
    """
    depth = 0.0
    for price, size in levels:
        if side == "BUY" and price > limit_price + 1e-12:
            break
        if side == "SELL" and price < limit_price - 1e-12:
            break
        depth += size
    return depth
