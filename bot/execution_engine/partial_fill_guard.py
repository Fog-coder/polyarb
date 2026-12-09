import logging
from typing import Dict, Optional

logger = logging.getLogger(__name__)


def check_partial_fill(order_data: Dict) -> Dict:
    """Check a single order: did it fill for the full requested size?"""
    fill_size = float(order_data.get("filled_size", order_data.get("fill_size", 0)) or 0)
    target_size = float(order_data.get("size", 0) or 0)

    if 0 < fill_size < target_size:
        logger.warning("Partial fill detected: %s / %s", fill_size, target_size)
        return {
            "is_partial": True,
            "fill_size": fill_size,
            "remaining": target_size - fill_size,
            "action": "alert_manual",
        }
    return {"is_partial": False, "fill_size": fill_size, "action": "none"}


def check_bundle_hedge(leg_yes: Optional[Dict], leg_no: Optional[Dict]) -> Dict:
    """Compare the two legs of a bundle.

    A bundle is only hedged when YES and NO hold the same number of shares.
    Any difference is naked directional exposure that needs a human.
    """
    yes_filled = float((leg_yes or {}).get("filled_size", 0) or 0)
    no_filled = float((leg_no or {}).get("filled_size", 0) or 0)
    hedged = round(min(yes_filled, no_filled), 2)
    unhedged_yes = round(yes_filled - hedged, 2)
    unhedged_no = round(no_filled - hedged, 2)

    if yes_filled == 0 and no_filled == 0:
        action = "none"
    elif unhedged_yes == 0 and unhedged_no == 0:
        action = "none"
    else:
        action = "alert_manual"
        logger.warning("Unhedged bundle: YES %.2f vs NO %.2f shares", yes_filled, no_filled)

    return {
        "hedged_shares": hedged,
        "unhedged_yes": unhedged_yes,
        "unhedged_no": unhedged_no,
        "is_hedged": action == "none",
        "action": action,
    }
