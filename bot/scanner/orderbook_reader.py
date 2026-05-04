import logging
import json
import asyncio
from py_clob_client.client import ClobClient
from py_clob_client.clob_types import BookParams
from typing import Optional, Dict, List

logger = logging.getLogger(__name__)


class OrderBookReader:
    def __init__(self, host: str = "https://clob.polymarket.com"):
        self.client = ClobClient(host=host, chain_id=137)

    async def _get_asks(self, token_id: str):
        try:
            # Wrap blocking call in a thread
            book = await asyncio.to_thread(self.client.get_order_book, token_id=token_id)
            if not book:
                logger.debug("get_order_book(%s): empty response", token_id[:20])
                return []
            # Handle both dict and OrderBookSummary object
            if isinstance(book, dict):
                asks = book.get("asks", [])
            else:
                asks = getattr(book, "asks", []) or []
            return asks
        except Exception as e:
            logger.error("Failed to read order book for %s: %s", token_id, e)
            return []

    async def get_batch_books(self, token_ids: List[str]) -> Dict[str, List]:
        """
        Fetches multiple order books in batches for maximum efficiency.
        Returns a dict mapping token_id to asks list.
        """
        results = {}
        if not token_ids:
            return results

        # Polymarket CLOB supports batching. We'll use chunks of 50 to stay safe.
        chunk_size = 50
        chunks = [token_ids[i:i + chunk_size] for i in range(0, len(token_ids), chunk_size)]

        async def fetch_chunk(chunk_ids):
            try:
                params = [BookParams(token_id=tid) for tid in chunk_ids]
                # get_order_books is SYNC, so wrap in thread
                books = await asyncio.to_thread(self.client.get_order_books, params)
                chunk_results = {}
                for tid, book in zip(chunk_ids, books):
                    if isinstance(book, dict):
                        chunk_results[tid] = book.get("asks", [])
                    else:
                        chunk_results[tid] = getattr(book, "asks", []) or []
                return chunk_results
            except Exception as e:
                logger.error("Failed to fetch batch books: %s", e)
                return {tid: [] for tid in chunk_ids}

        # Fetch all chunks in parallel (usually just 2-4 chunks)
        tasks = [fetch_chunk(c) for c in chunks]
        chunk_outputs = await asyncio.gather(*tasks)
        
        for co in chunk_outputs:
            results.update(co)
        
        return results

    async def get_best_ask(self, token_id: str) -> Optional[float]:
        asks = await self._get_asks(token_id)
        if asks and len(asks) > 0:
            if isinstance(asks[0], dict):
                return float(asks[0].get("price", 0))
            return float(getattr(asks[0], "price", 0))
        return None

    async def get_depth_at_price(self, token_id: str, max_price: float) -> float:
        try:
            asks = await self._get_asks(token_id)
            if not asks: return 0.0
            depth = 0.0
            for ask in asks:
                price = float(ask.get("price", 0)) if isinstance(ask, dict) else float(getattr(ask, "price", 0))
                size = float(ask.get("size", 0)) if isinstance(ask, dict) else float(getattr(ask, "size", 0))
                if price <= max_price:
                    depth += size
                else:
                    break
            return depth
        except Exception:
            return 0.0

    async def get_binary_market_prices(self, market_data: dict) -> Optional[Dict]:
        raw = market_data.get("clobTokenIds")
        if not raw: return None
        try:
            token_ids = json.loads(raw) if isinstance(raw, str) else raw
            if not isinstance(token_ids, list) or len(token_ids) < 2: return None
            
            # Fetch both token asks in parallel
            yes_task = self.get_best_ask(token_ids[0])
            no_task = self.get_best_ask(token_ids[1])
            yes_ask, no_ask = await asyncio.gather(yes_task, no_task)
            
            return {
                "yes_token_id": token_ids[0],
                "no_token_id": token_ids[1],
                "yes_ask": yes_ask,
                "no_ask": no_ask,
            }
        except Exception:
            return None
