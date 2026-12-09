"""Thin wrapper around the Polymarket CLOB V2 client.

Polymarket moved to CLOB V2 on 2026-04-28: orders signed with the old
`py-clob-client` (V1) are rejected in production, so this module uses
`py-clob-client-v2`.

Every order returns a normalised dict:
    {"orderID", "tokenID", "side", "price", "size",
     "status": "FILLED" | "REJECTED" | "LIVE" | "UNKNOWN", "filled_size": float, "error": str | None}

REJECTED means the exchange refused the order, so nothing was bought.
UNKNOWN means the request failed in a way that does not tell us whether the
order reached the exchange (timeout, connection error, 5xx). It must never be
treated as "nothing happened": the caller has to stop and let a human check.

In simulation mode no order is sent: the fill is decided against the live
order book at the moment of execution, so a bundle can fail in simulation
for the same reasons it would fail for real (the price moved, not enough size).
"""
import logging
import time
from typing import Callable, Optional

import httpx

from bot.scanner.book_utils import depth_at_price, normalize_book

logger = logging.getLogger(__name__)

CLOB_HOST = "https://clob.polymarket.com"

# Polygon mainnet contracts used by CLOB V2 (docs.polymarket.com/v2-migration)
CTF_ADDRESS = "0x4D97DCd97eC945f40cF65F87097ACe5EA0476045"
PUSD_ADDRESS = "0xC011a7E12a19f7B1f670d46F03B03f3342E82DFB"
EXCHANGE_V2 = "0xE111180000d2663C0091e4f400237545B87B996B"
NEG_RISK_EXCHANGE_V2 = "0xe2222d279d744050d28e00520010520000310F59"
NEG_RISK_ADAPTER = "0xd91E80cF2E7be2e162c6513ceD06f1dD0dA35296"


def _fetch_book_sync(token_id: str) -> dict:
    resp = httpx.get(f"{CLOB_HOST}/book", params={"token_id": token_id}, timeout=10)
    resp.raise_for_status()
    return resp.json()


class OrderManager:
    def __init__(self, client=None, simulation: bool = False,
                 book_fetcher: Optional[Callable[[str], dict]] = None):
        self.client = client
        self.simulation = simulation
        self._book_fetcher = book_fetcher or _fetch_book_sync

    @staticmethod
    def from_settings(settings) -> "OrderManager":
        if getattr(settings, "simulation", True):
            logger.info("Simulation mode: no real orders will be placed")
            return OrderManager(client=None, simulation=True)

        if not settings.polymarket_private_key:
            raise ValueError("POLYMARKET_PRIVATE_KEY is required for live trading")
        if not (settings.polymarket_api_key and settings.polymarket_api_secret
                and settings.polymarket_api_passphrase):
            raise ValueError("Missing L2 API credentials (key, secret or passphrase); run scripts/setup_auth.py")

        from py_clob_client_v2 import ApiCreds, ClobClient

        client = ClobClient(
            host=CLOB_HOST,
            chain_id=settings.chain_id,
            key=settings.polymarket_private_key,
            creds=ApiCreds(
                api_key=settings.polymarket_api_key,
                api_secret=settings.polymarket_api_secret,
                api_passphrase=settings.polymarket_api_passphrase,
            ),
            signature_type=settings.polymarket_signature_type,
            funder=settings.polymarket_funder_address,
        )
        return OrderManager(client, simulation=False)

    # ------------------------------------------------------------------ orders

    def place_order(self, token_id: str, side: str, price: float, size: float,
                    tick_size: str = "0.01", neg_risk: bool = False,
                    order_type: str = "FOK") -> dict:
        """Place a limit order. FOK (default) fills completely at `price` or better, or not at all."""
        base = {
            "orderID": None, "tokenID": token_id, "side": side,
            "price": float(price), "size": float(size),
            "status": "REJECTED", "filled_size": 0.0, "error": None,
        }
        if self.simulation:
            return self._simulate_fill(base, order_type)

        from py_clob_client_v2 import OrderArgs, OrderType, PartialCreateOrderOptions

        try:
            resp = self.client.create_and_post_order(
                OrderArgs(token_id=token_id, price=float(price), size=float(size), side=side),
                PartialCreateOrderOptions(tick_size=str(tick_size), neg_risk=bool(neg_risk)),
                order_type=getattr(OrderType, order_type),
            )
        except Exception as e:
            base["error"] = str(e)
            # A 4xx answer is the exchange refusing the order (a FOK that cannot fill
            # comes back this way). Anything else, including a timeout after the
            # request was sent, leaves the outcome unknown.
            code = getattr(e, "status_code", None)
            if isinstance(code, int) and 400 <= code < 500:
                logger.warning("Order rejected (%s %s @ %s x %s): %s", side, token_id[:12], price, size, e)
            else:
                base["status"] = "UNKNOWN"
                logger.error("Order outcome UNKNOWN (%s %s @ %s x %s): %s", side, token_id[:12], price, size, e)
            return base

        logger.info("Order response: %s", resp)
        base["orderID"] = resp.get("orderID")
        status = str(resp.get("status", "")).lower()
        if resp.get("success") and status == "matched":
            # BUY: takingAmount = shares received. SELL: makingAmount = shares sent.
            key = "takingAmount" if side == "BUY" else "makingAmount"
            try:
                filled = float(resp.get(key) or size)
            except (TypeError, ValueError):
                filled = float(size)
            base.update(status="FILLED", filled_size=filled)
        elif resp.get("success") and status in ("live", "delayed"):
            base.update(status="LIVE")
        else:
            base["error"] = resp.get("errorMsg") or f"unexpected status {status!r}"
        return base

    def _simulate_fill(self, base: dict, order_type: str) -> dict:
        base["orderID"] = f"sim_{int(time.time() * 1000)}_{base['tokenID'][-6:]}"
        try:
            book = normalize_book(self._book_fetcher(base["tokenID"]))
        except Exception as e:
            base["error"] = f"[SIM] could not read book: {e}"
            return base
        levels = book["asks"] if base["side"] == "BUY" else book["bids"]
        available = depth_at_price(levels, base["price"], base["side"])
        if available + 1e-9 >= base["size"]:
            base.update(status="FILLED", filled_size=base["size"])
        elif order_type == "FAK" and available > 0:
            base.update(status="FILLED", filled_size=round(available, 2))
        else:
            base["error"] = f"[SIM] only {available:.2f} shares available at {base['price']}"
        logger.info("[SIM] %s %s @ %s x %s -> %s", base["side"], base["tokenID"][:12],
                    base["price"], base["size"], base["status"])
        return base

    def cancel_order(self, order_id: str) -> bool:
        if self.simulation:
            return True
        from py_clob_client_v2.clob_types import OrderPayload
        try:
            self.client.cancel_order(OrderPayload(orderID=order_id))
            return True
        except Exception as e:
            logger.error("Failed to cancel order %s: %s", order_id, e)
            return False

    def cancel_all(self) -> bool:
        if self.simulation:
            return True
        try:
            self.client.cancel_all()
            return True
        except Exception as e:
            logger.error("Failed to cancel all orders: %s", e)
            return False

    def get_open_orders(self) -> list:
        if self.simulation:
            return []
        try:
            return self.client.get_open_orders()
        except Exception as e:
            logger.error("Failed to get open orders: %s", e)
            return []

    # ----------------------------------------------------------------- wallet

    def get_wallet_balance(self, address: Optional[str] = None) -> float:
        """Collateral (pUSD) balance as seen by the CLOB, in pUSD."""
        if self.simulation:
            return 1000.0
        from py_clob_client_v2 import AssetType, BalanceAllowanceParams
        try:
            res = self.client.get_balance_allowance(BalanceAllowanceParams(asset_type=AssetType.COLLATERAL))
            return float(res.get("balance", 0)) / 1e6
        except Exception as e:
            logger.error("Failed to fetch collateral balance: %s", e)
            return 0.0

    def approve_ctf_exchange(self) -> bool:
        """Let the V2 exchanges move our outcome tokens (needed to SELL on early exit).

        Only possible from here for plain EOA wallets (signature_type 0). Proxy
        and Safe wallets (types 1 and 2) get their approvals when trading is
        enabled on polymarket.com, so nothing is sent for them.
        """
        if self.simulation:
            return True

        from backend.config import settings
        if settings.polymarket_signature_type != 0:
            return True

        from web3 import Web3
        try:
            w3 = Web3(Web3.HTTPProvider(settings.polygon_rpc_url))
            if not w3.is_connected():
                logger.error("Polygon RPC not reachable for CTF approval")
                return False
            abi = [
                {"constant": True, "inputs": [{"name": "account", "type": "address"}, {"name": "operator", "type": "address"}],
                 "name": "isApprovedForAll", "outputs": [{"name": "", "type": "bool"}], "type": "function"},
                {"constant": False, "inputs": [{"name": "operator", "type": "address"}, {"name": "approved", "type": "bool"}],
                 "name": "setApprovalForAll", "outputs": [], "type": "function"},
            ]
            ctf = w3.eth.contract(address=Web3.to_checksum_address(CTF_ADDRESS), abi=abi)
            wallet = Web3.to_checksum_address(settings.polymarket_wallet_address)
            for operator in (EXCHANGE_V2, NEG_RISK_EXCHANGE_V2, NEG_RISK_ADAPTER):
                op = Web3.to_checksum_address(operator)
                if ctf.functions.isApprovedForAll(wallet, op).call():
                    continue
                tx = ctf.functions.setApprovalForAll(op, True).build_transaction({
                    "chainId": settings.chain_id,
                    "from": wallet,
                    "nonce": w3.eth.get_transaction_count(wallet),
                })
                signed = w3.eth.account.sign_transaction(tx, private_key=settings.polymarket_private_key)
                raw = getattr(signed, "raw_transaction", None) or signed.rawTransaction  # web3 v7 / v6
                tx_hash = w3.eth.send_raw_transaction(raw)
                w3.eth.wait_for_transaction_receipt(tx_hash)
                logger.info("CTF approved for %s (tx %s)", operator, tx_hash.hex())
            return True
        except Exception as e:
            logger.error("Failed to approve CTF exchange: %s", e)
            return False
