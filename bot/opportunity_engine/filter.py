import logging
from datetime import datetime, timedelta, timezone
from typing import List, Dict

logger = logging.getLogger(__name__)


def apply_filters(markets: List[Dict], min_volume: float,
                 blacklist: set) -> List[Dict]:
    result = []
    now = datetime.now(timezone.utc)

    for m in markets:
        if m.get("id") in blacklist:
            continue
        if not m.get("active") or m.get("closed"):
            continue
        try:
            vol = float(m.get("volume", 0) or 0)
            if vol < min_volume:
                continue
            end = m.get("end_date")
            if end:
                end_dt = datetime.fromisoformat(end.replace("Z", "+00:00")).replace(tzinfo=timezone.utc) if end.endswith("Z") else datetime.fromisoformat(end).replace(tzinfo=timezone.utc)
                if end_dt < now:
                    continue
            result.append(m)
        except Exception as e:
            logger.warning("Filter error on market %s: %s", m.get("id"), e)
    return result
