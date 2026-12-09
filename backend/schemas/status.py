from pydantic import BaseModel
from datetime import datetime
from typing import Optional


class BotStatus(BaseModel):
    running: bool
    armed: bool
    mode: str
    open_orders: int
    open_positions: int = 0
    trades_today: int = 0
    unhedged_exposure: bool = False
    capital_locked: float
    daily_pnl: float
    last_scan_at: Optional[datetime] = None
    scan_count_today: int
    wallet_balance: Optional[float] = None
