from datetime import datetime, date
from typing import Optional
from backend.config import settings

class BotState:
    def __init__(self):
        self.running: bool = False
        self.armed: bool = False
        self.mode: str = settings.bot_mode  # monitor | semi_auto | auto (simulation via settings.simulation)
        self.open_orders: int = 0
        self.capital_locked: float = 0.0
        self.daily_pnl: float = 0.0
        self.last_scan_at: Optional[datetime] = None
        self.scan_count_today: int = 0
        self.wallet_balance: float = 1000.0  # Default starting balance for simulation
        self._today: Optional[date] = None

    def reset_daily_if_needed(self):
        today = datetime.utcnow().date()
        if self._today != today:
            self._today = today
            self.scan_count_today = 0
            self.daily_pnl = 0.0

    def to_dict(self):
        return {
            "running": self.running,
            "armed": self.armed,
            "mode": self.mode,
            "open_orders": self.open_orders,
            "capital_locked": self.capital_locked,
            "daily_pnl": self.daily_pnl,
            "last_scan_at": self.last_scan_at,
            "scan_count_today": self.scan_count_today,
        }


bot_state = BotState()
