import asyncio
import logging
from typing import Dict, List, Optional

import httpx

from bot.scanner.book_utils import best_price, depth_at_price, normalize_book

logger = logging.getLogger(__name__)

CLOB_HOST = "https://clob.polymarket.com"


class OrderBookReader:
    """Reads public order books from the Polymarket CLOB (no auth needed)."""

    def __init__(self, host: str = CLOB_HOST, chunk_size: int = 50):
        self.host = host.rstrip("/")
        self.chunk_size = chunk_size

    async def get_book(self, token_id: str) -> Dict[str, list]:
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.get(f"{self.host}/book", params={"token_id": token_id})
                resp.raise_for_status()
                return normalize_book(resp.json())
        except Exception as e:
            logger.error("Failed to read order book for %s: %s", token_id[:20], e)
            return {"asks": [], "bids": []}

    async def get_batch_books(self, token_ids: List[str]) -> Dict[str, Dict[str, list]]:
        """Fetch many books with the batch endpoint.

        Returns {token_id: {"asks": [(price, size), ...cheapest first],
                            "bids": [(price, size), ...highest first]}}.
        """
        if not token_ids:
            return {}
        chunks = [token_ids[i:i + self.chunk_size] for i in range(0, len(token_ids), self.chunk_size)]

        async def fetch_chunk(client: httpx.AsyncClient, chunk_ids: List[str]):
            try:
                resp = await client.post(f"{self.host}/books", json=[{"token_id": t} for t in chunk_ids])
                resp.raise_for_status()
                books = resp.json() or []
                # Match by asset_id rather than position, in case the API skips a token.
                by_id = {b.get("asset_id"): normalize_book(b) for b in books if isinstance(b, dict)}
                return {tid: by_id.get(tid, {"asks": [], "bids": []}) for tid in chunk_ids}
            except Exception as e:
                logger.error("Failed to fetch batch books: %s", e)
                return {tid: {"asks": [], "bids": []} for tid in chunk_ids}

        results: Dict[str, Dict[str, list]] = {}
        async with httpx.AsyncClient(timeout=15) as client:
            outputs = await asyncio.gather(*(fetch_chunk(client, c) for c in chunks))
        for out in outputs:
            results.update(out)
        return results

    async def get_best_ask(self, token_id: str) -> Optional[float]:
        return best_price((await self.get_book(token_id))["asks"])

    async def get_best_bid(self, token_id: str) -> Optional[float]:
        return best_price((await self.get_book(token_id))["bids"])

    async def get_depth_at_price(self, token_id: str, max_price: float) -> float:
        return depth_at_price((await self.get_book(token_id))["asks"], max_price, "BUY")
