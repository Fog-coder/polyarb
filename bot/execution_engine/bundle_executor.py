import logging
import time
from typing import Optional
from bot.execution_engine.order_manager import OrderManager
from bot.execution_engine.state_machine import OrderStatus, next_state

logger = logging.getLogger(__name__)


class BundleExecutor:
    def __init__(self, order_manager: OrderManager, leg1_timeout: int = 3):
        self.om = order_manager
        self.leg1_timeout = leg1_timeout

    def execute_bundle(self, opp_data: dict) -> dict:
        result = {"leg1": None, "leg2": None, "status": "failed"}

        # Calculate tokens to buy based on USDC size
        token_size_yes = round(opp_data["size"] / opp_data["yes_ask"], 2)
        
        # Place leg 1 (YES token)
        leg1 = self.om.place_limit_order(
            token_id=opp_data["token_yes_id"],
            side="BUY", price=opp_data["yes_ask"], size=token_size_yes
        )
        if not leg1:
            return result

        # Wait for fill (real mode) or skip (simulation)
        if self.om.simulation:
            logger.info("[SIM] Skipping fill wait for leg1")
            filled = True
        else:
            filled = self._wait_for_fill(leg1.get("orderID"), self.leg1_timeout)

        if not filled:
            self.om.cancel_order(leg1.get("orderID"))
            result["status"] = "leg1_timeout"
            return result

        # Calculate tokens for leg 2
        token_size_no = round(opp_data["size"] / opp_data["no_ask"], 2)

        # Place leg 2 (NO token)
        leg2 = self.om.place_limit_order(
            token_id=opp_data["token_no_id"],
            side="BUY", price=opp_data["no_ask"], size=token_size_no
        )
        if not leg2:
            result["leg1"] = leg1
            result["status"] = "leg2_failed"
            return result

        result["leg1"] = leg1
        result["leg2"] = leg2
        result["status"] = "bundle_complete"
        return result

    def _wait_for_fill(self, order_id: str, timeout: int) -> bool:
        deadline = time.time() + timeout
        while time.time() < deadline:
            open_orders = self.om.get_open_orders()
            if not any(o.get("orderID") == order_id for o in open_orders):
                return True
            time.sleep(0.5)
        return False
