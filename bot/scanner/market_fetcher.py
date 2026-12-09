import logging
import httpx
from typing import List, Dict, Optional

logger = logging.getLogger(__name__)


class MarketFetcher:
    def __init__(self, max_markets: int = 100):
        self.max_markets = max_markets
        self.gamma_url = "https://gamma-api.polymarket.com"

    async def fetch_active_markets(self) -> List[Dict]:
        try:
            params = {
                "active": "true",
                "closed": "false",
                "limit": self.max_markets,
                "order": "volumeNum",  # "volume" is a string field and sorts lexicographically
                "ascending": "false"
            }
            async with httpx.AsyncClient() as client:
                resp = await client.get(f"{self.gamma_url}/markets", params=params, timeout=15)
                resp.raise_for_status()
                markets = resp.json()
                logger.info("Fetched %d markets from Gamma API", len(markets))
                return markets
        except Exception as e:
            logger.error("Failed to fetch markets: %s", e)
            return []

    async def fetch_market(self, market_id: str) -> Optional[Dict]:
        try:
            async with httpx.AsyncClient() as client:
                resp = await client.get(f"{self.gamma_url}/markets/{market_id}", timeout=10)
                resp.raise_for_status()
                return resp.json()
        except Exception as e:
            logger.error("Failed to fetch market %s: %s", market_id, e)
            return None
