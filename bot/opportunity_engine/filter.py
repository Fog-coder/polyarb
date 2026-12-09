import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)


def _parse_dt(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def parse_token_ids(market: Dict) -> Optional[tuple]:
    """Return (yes_token_id, no_token_id) or None if the market is not a usable binary market."""
    raw = market.get("clobTokenIds")
    if not raw:
        return None
    try:
        tids = json.loads(raw) if isinstance(raw, str) else raw
    except (TypeError, ValueError):
        return None
    if not isinstance(tids, list) or len(tids) != 2:
        return None
    return str(tids[0]), str(tids[1])


def apply_filters(markets: List[Dict], min_volume: float, blacklist: set,
                  min_hours_to_resolution: float = 0) -> List[Dict]:
    result = []
    now = datetime.now(timezone.utc)

    for m in markets:
        if m.get("id") in blacklist:
            continue
        if not m.get("active") or m.get("closed"):
            continue
        if m.get("enableOrderBook") is False:
            continue
        if parse_token_ids(m) is None:
            continue
        try:
            vol = float(m.get("volumeNum", m.get("volume", 0)) or 0)
            if vol < min_volume:
                continue
            # Gamma uses camelCase (endDate); keep end_date for older payloads.
            end_dt = _parse_dt(m.get("endDate") or m.get("end_date"))
            if end_dt and end_dt < now + timedelta(hours=min_hours_to_resolution):
                continue
            result.append(m)
        except Exception as e:
            logger.warning("Filter error on market %s: %s", m.get("id"), e)
    return result
