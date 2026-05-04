from typing import List, Dict


def rank_opportunities(opportunities: List[Dict]) -> List[Dict]:
    return sorted(opportunities, key=lambda x: x.get("edge_net", 0), reverse=True)
