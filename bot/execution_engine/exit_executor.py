"""Sells a hedged YES + NO position back to the book before resolution.

Same pattern as BundleExecutor: both legs at once, Fill-Or-Kill, same size.
Synchronous: call it through `asyncio.to_thread` from async code.
"""
import logging
from concurrent.futures import ThreadPoolExecutor

from bot.execution_engine.order_manager import OrderManager

logger = logging.getLogger(__name__)


class ExitExecutor:
    def __init__(self, order_manager: OrderManager, timeout: int = 3):
        self.om = order_manager
        self.timeout = timeout

    def execute_early_exit(self, position: dict, yes_bid: float, no_bid: float) -> dict:
        result = {"leg1": None, "leg2": None, "status": "failed"}

        if not self.om.approve_ctf_exchange():
            result["status"] = "approval_failed"
            return result

        common = {
            "side": "SELL",
            "tick_size": str(position.get("tick_size", "0.01")),
            "neg_risk": bool(position.get("neg_risk", False)),
            "order_type": "FOK",
        }
        with ThreadPoolExecutor(max_workers=2) as pool:
            fut_yes = pool.submit(self.om.place_order, token_id=position["token_yes_id"],
                                  price=yes_bid, size=position["size_yes"], **common)
            fut_no = pool.submit(self.om.place_order, token_id=position["token_no_id"],
                                 price=no_bid, size=position["size_no"], **common)
            leg_yes, leg_no = fut_yes.result(), fut_no.result()

        result["leg1"], result["leg2"] = leg_yes, leg_no
        yes_ok = leg_yes.get("status") == "FILLED"
        no_ok = leg_no.get("status") == "FILLED"
        if yes_ok and no_ok:
            result["status"] = "exit_complete"
        elif yes_ok or no_ok:
            result["status"] = "partial_exit"
        else:
            result["status"] = "no_fill"
        return result
