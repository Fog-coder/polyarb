from typing import Set


class BlacklistManager:
    def __init__(self):
        self.market_blacklist: Set[str] = set()
        self.auto_blacklist: Set[str] = set()

    def add(self, market_id: str, auto: bool = False):
        if auto:
            self.auto_blacklist.add(market_id)
        else:
            self.market_blacklist.add(market_id)

    def remove(self, market_id: str):
        self.market_blacklist.discard(market_id)
        self.auto_blacklist.discard(market_id)

    def get_all(self) -> Set[str]:
        return self.market_blacklist | self.auto_blacklist
