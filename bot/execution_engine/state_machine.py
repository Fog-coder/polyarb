from enum import Enum
from typing import Optional
import logging

logger = logging.getLogger(__name__)


class OrderStatus(str, Enum):
    DETECTED = "detected"
    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    LEG1_PLACED = "leg1_placed"
    LEG1_FILLED = "leg1_filled"
    LEG1_CANCELLED = "leg1_cancelled"
    LEG2_PLACED = "leg2_placed"
    LEG2_FILLED = "leg2_filled"
    BUNDLE_COMPLETE = "bundle_complete"
    PARTIAL_FILL = "partial_fill"
    ALERT_MANUAL = "alert_manual"
    CANCELLED = "cancelled"
    SKIPPED = "skipped"


def next_state(current: str, event: str) -> Optional[str]:
    transitions = {
        OrderStatus.DETECTED: {"approve": OrderStatus.PENDING_APPROVAL, "reject": OrderStatus.SKIPPED},
        OrderStatus.PENDING_APPROVAL: {"approve": OrderStatus.APPROVED, "reject": OrderStatus.SKIPPED},
        OrderStatus.APPROVED: {"place_leg1": OrderStatus.LEG1_PLACED},
        OrderStatus.LEG1_PLACED: {"fill": OrderStatus.LEG1_FILLED, "timeout": OrderStatus.LEG1_CANCELLED, "cancel": OrderStatus.CANCELLED},
        OrderStatus.LEG1_FILLED: {"place_leg2": OrderStatus.LEG2_PLACED},
        OrderStatus.LEG1_CANCELLED: {"abort": OrderStatus.CANCELLED},
        OrderStatus.LEG2_PLACED: {"fill": OrderStatus.LEG2_FILLED, "timeout": OrderStatus.PARTIAL_FILL, "partial": OrderStatus.PARTIAL_FILL},
        OrderStatus.LEG2_FILLED: {"complete": OrderStatus.BUNDLE_COMPLETE},
        OrderStatus.PARTIAL_FILL: {"alert": OrderStatus.ALERT_MANUAL, "hedge": OrderStatus.LEG2_PLACED},
    }
    state_map = transitions.get(current)
    if not state_map:
        logger.warning("No transitions for state: %s", current)
        return None
    return state_map.get(event)
