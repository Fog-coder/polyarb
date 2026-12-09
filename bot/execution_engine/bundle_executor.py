"""Buys YES and NO of the same market as one hedged bundle.

Both legs are sent at the same moment as Fill-Or-Kill orders for the SAME
number of shares. FOK means each leg either fills completely at the quoted
price (or better) or does not fill at all, so the only bad outcome left is
"one leg filled, the other was killed". That case is reported as
`partial_fill` with the unhedged amount, so the caller can stop trading and
alert a human.

A leg whose outcome is not known (the call raised, timed out, or the order is
still live) is also reported as `partial_fill`, with `uncertain: True`. We
cannot prove the bundle is hedged, so it is handled like the bad case.

This class is synchronous (the CLOB client is blocking). Async callers must
run it with `await asyncio.to_thread(executor.execute_bundle, ...)`.
"""
import logging
from concurrent.futures import ThreadPoolExecutor

from bot.execution_engine.order_manager import OrderManager
from bot.execution_engine.partial_fill_guard import check_bundle_hedge

logger = logging.getLogger(__name__)


class BundleExecutor:
    def __init__(self, order_manager: OrderManager):
        self.om = order_manager

    def _leg_result(self, future, token_id: str, price: float, shares: float) -> dict:
        """Result of one leg. A crash in one leg must not hide what the other leg did."""
        try:
            return future.result()
        except Exception as e:
            logger.exception("Leg %s crashed: outcome unknown", str(token_id)[:12])
            return {"orderID": None, "tokenID": token_id, "side": "BUY", "price": float(price),
                    "size": shares, "status": "UNKNOWN", "filled_size": 0.0, "error": str(e)}

    def execute_bundle(self, opp_data: dict) -> dict:
        """
        opp_data keys: token_yes_id, token_no_id, yes_ask, no_ask, shares,
        and optionally tick_size, neg_risk.
        """
        shares = float(opp_data["shares"])
        result = {"leg1": None, "leg2": None, "status": "failed", "shares": shares,
                  "hedge": None, "uncertain": False}
        if shares <= 0:
            result["status"] = "invalid_size"
            return result

        common = {
            "side": "BUY",
            "size": shares,
            "tick_size": str(opp_data.get("tick_size", "0.01")),
            "neg_risk": bool(opp_data.get("neg_risk", False)),
            "order_type": "FOK",
        }
        with ThreadPoolExecutor(max_workers=2) as pool:
            fut_yes = pool.submit(self.om.place_order, token_id=opp_data["token_yes_id"],
                                  price=opp_data["yes_ask"], **common)
            fut_no = pool.submit(self.om.place_order, token_id=opp_data["token_no_id"],
                                 price=opp_data["no_ask"], **common)
            leg_yes = self._leg_result(fut_yes, opp_data["token_yes_id"], opp_data["yes_ask"], shares)
            leg_no = self._leg_result(fut_no, opp_data["token_no_id"], opp_data["no_ask"], shares)

        result["leg1"], result["leg2"] = leg_yes, leg_no
        hedge = check_bundle_hedge(leg_yes, leg_no)
        result["hedge"] = hedge

        yes_ok = leg_yes.get("status") == "FILLED"
        no_ok = leg_no.get("status") == "FILLED"
        result["uncertain"] = any(leg.get("status") not in ("FILLED", "REJECTED") for leg in (leg_yes, leg_no))
        if result["uncertain"]:
            result["status"] = "partial_fill"
        elif yes_ok and no_ok and hedge["is_hedged"]:
            result["status"] = "bundle_complete"
        elif not yes_ok and not no_ok:
            result["status"] = "no_fill"
        else:
            result["status"] = "partial_fill"
        log = logger.error if result["status"] == "partial_fill" else logger.info
        log("Bundle %s: YES=%s NO=%s", result["status"], leg_yes.get("status"), leg_no.get("status"))
        return result
