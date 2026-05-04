import logging
from typing import Dict

logger = logging.getLogger(__name__)


def check_partial_fill(order_data: Dict) -> Dict:
    fill_size = order_data.get("fill_size", 0)
    target_size = order_data.get("size", 0)
    filled = fill_size >= target_size

    if not filled and fill_size > 0:
        logger.warning("Partial fill detected: %s / %s", fill_size, target_size)
        return {
            "is_partial": True,
            "fill_size": fill_size,
            "remaining": target_size - fill_size,
            "action": "alert_manual"
        }
    return {"is_partial": False, "fill_size": fill_size, "action": "none"}
