import logging
from typing import Optional, Dict

logger = logging.getLogger(__name__)


def calc_edge(best_ask_yes: float, best_ask_no: float,
              fee_rate: float = 0.002, slippage_buffer: float = 0.003) -> Dict:
    bundle_cost = round(best_ask_yes + best_ask_no, 4)
    edge_gross = round(1.0 - bundle_cost, 4)
    edge_net = round(edge_gross - fee_rate - slippage_buffer, 4)
    return {
        "bundle_cost": bundle_cost,
        "edge_gross": edge_gross,
        "edge_net": edge_net,
        "is_profitable_gross": edge_gross > 0,
        "is_profitable_net": edge_net > 0,
    }


async def check_depth(orderbook_reader, yes_token_id: str, no_token_id: str,
               size: float, yes_ask: float, no_ask: float) -> Dict:
    depth_yes = await orderbook_reader.get_depth_at_price(yes_token_id, yes_ask)
    depth_no = await orderbook_reader.get_depth_at_price(no_token_id, no_ask)
    
    tokens_needed_yes = size / yes_ask if yes_ask > 0 else 0
    tokens_needed_no = size / no_ask if no_ask > 0 else 0
    
    return {
        "depth_yes": depth_yes,
        "depth_no": depth_no,
        "depth_sufficient": depth_yes >= tokens_needed_yes and depth_no >= tokens_needed_no,
    }


def evaluate_opportunity(yes_ask: Optional[float], no_ask: Optional[float],
                        min_edge_gross: float, min_edge_net: float,
                        min_depth: float = 0) -> Optional[Dict]:
    if yes_ask is None or no_ask is None:
        return None
    edge = calc_edge(yes_ask, no_ask)
    if edge["edge_gross"] < min_edge_gross:
        return None
    if edge["edge_net"] < min_edge_net:
        return None
    return edge
