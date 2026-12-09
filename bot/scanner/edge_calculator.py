"""Edge maths for the YES + NO bundle.

Buying one YES share and one NO share of the same binary market always pays
out exactly 1 pUSD at resolution. If the two best asks plus taker fees cost
less than 1, the difference is locked-in profit per bundle.

Polymarket's CLOB V2 charges takers a per-market fee of
    fee_per_share = rate * (p * (1 - p)) ** exponent
where p is the fill price (see docs.polymarket.com/builders/fees). Makers pay
nothing. `rate` and `exponent` come from each market's `feeSchedule`.
"""
import logging
import math
from typing import Dict, Optional

logger = logging.getLogger(__name__)

DEFAULT_SLIPPAGE_BUFFER = 0.003


def taker_fee_per_share(price: float, fee_rate: float = 0.0, fee_exponent: float = 1.0) -> float:
    if fee_rate <= 0 or price <= 0 or price >= 1:
        return 0.0
    return fee_rate * (price * (1 - price)) ** fee_exponent


def calc_edge(best_ask_yes: float, best_ask_no: float,
              fee_rate: float = 0.0, fee_exponent: float = 1.0,
              slippage_buffer: float = DEFAULT_SLIPPAGE_BUFFER) -> Dict:
    """Edge per bundle (1 YES + 1 NO share), in pUSD per 1 pUSD of payout."""
    bundle_cost = round(best_ask_yes + best_ask_no, 4)
    fees = taker_fee_per_share(best_ask_yes, fee_rate, fee_exponent) + \
        taker_fee_per_share(best_ask_no, fee_rate, fee_exponent)
    edge_gross = round(1.0 - bundle_cost, 4)
    edge_net = round(edge_gross - fees - slippage_buffer, 4)
    return {
        "bundle_cost": bundle_cost,
        "fees_per_bundle": round(fees, 6),
        "edge_gross": edge_gross,
        "edge_net": edge_net,
        "is_profitable_gross": edge_gross > 0,
        "is_profitable_net": edge_net > 0,
    }


def evaluate_opportunity(yes_ask: Optional[float], no_ask: Optional[float],
                         min_edge_gross: float, min_edge_net: float,
                         fee_rate: float = 0.0, fee_exponent: float = 1.0,
                         slippage_buffer: float = DEFAULT_SLIPPAGE_BUFFER) -> Optional[Dict]:
    if yes_ask is None or no_ask is None:
        return None
    edge = calc_edge(yes_ask, no_ask, fee_rate, fee_exponent, slippage_buffer)
    if edge["edge_gross"] < min_edge_gross:
        return None
    if edge["edge_net"] < min_edge_net:
        return None
    return edge


def bundle_shares(trade_size_usdc: float, yes_ask: float, no_ask: float,
                  fees_per_bundle: float = 0.0) -> float:
    """Number of shares to buy on EACH leg so the bundle is fully hedged.

    Both legs get the same share count N, so the payout is N pUSD whatever the
    outcome. N is sized so that N * (yes + no + fees) fits in the trade budget,
    rounded down to 2 decimals (the CLOB's share precision).
    """
    cost_per_bundle = yes_ask + no_ask + fees_per_bundle
    if cost_per_bundle <= 0:
        return 0.0
    return math.floor(trade_size_usdc / cost_per_bundle * 100) / 100
