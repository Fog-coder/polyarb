import logging
import time
from typing import Optional
from bot.execution_engine.order_manager import OrderManager

logger = logging.getLogger(__name__)

class ExitExecutor:
    def __init__(self, order_manager: OrderManager, timeout: int = 3):
        self.om = order_manager
        self.timeout = timeout

    def execute_early_exit(self, position: dict, yes_bid: float, no_bid: float) -> dict:
        result = {"leg1": None, "leg2": None, "status": "failed"}

        # Ensure we have approval to spend tokens
        if not self.om.approve_ctf_exchange():
            logger.error("Failed to approve CTF exchange before early exit")
            result["status"] = "approval_failed"
            return result

        # Place sell order for YES tokens
        logger.info(f"Placing SELL order for YES token: {position['token_yes_id']} at {yes_bid}")
        leg1 = self.om.place_limit_order(
            token_id=position["token_yes_id"],
            side="SELL", price=yes_bid, size=position["size_yes"]
        )
        if not leg1:
            result["status"] = "leg1_sell_failed"
            return result

        # Wait for fill (real mode) or skip (simulation)
        if self.om.simulation:
            logger.info("[SIM] Skipping fill wait for leg1 sell")
            filled1 = True
        else:
            filled1 = self._wait_for_fill(leg1.get("orderID"), self.timeout)

        if not filled1:
            self.om.cancel_order(leg1.get("orderID"))
            result["status"] = "leg1_sell_timeout"
            # If leg1 fails, we don't proceed to leg2 to avoid being unhedged.
            return result

        # Place sell order for NO tokens
        logger.info(f"Placing SELL order for NO token: {position['token_no_id']} at {no_bid}")
        leg2 = self.om.place_limit_order(
            token_id=position["token_no_id"],
            side="SELL", price=no_bid, size=position["size_no"]
        )
        if not leg2:
            result["leg1"] = leg1
            result["status"] = "leg2_sell_failed"
            return result

        if self.om.simulation:
            logger.info("[SIM] Skipping fill wait for leg2 sell")
            filled2 = True
        else:
            filled2 = self._wait_for_fill(leg2.get("orderID"), self.timeout)

        if not filled2:
            # We don't cancel leg2 immediately or we handle partial exit
            logger.warning("Leg 2 sell timeout, position partially closed")
            result["leg1"] = leg1
            result["leg2"] = leg2
            result["status"] = "partial_exit"
            return result

        result["leg1"] = leg1
        result["leg2"] = leg2
        result["status"] = "exit_complete"
        return result

    def _wait_for_fill(self, order_id: str, timeout: int) -> bool:
        deadline = time.time() + timeout
        while time.time() < deadline:
            open_orders = self.om.get_open_orders()
            if not any(o.get("orderID") == order_id for o in open_orders):
                return True
            time.sleep(0.5)
        return False
