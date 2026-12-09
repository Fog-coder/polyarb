from datetime import datetime, date
from typing import Optional
from backend.config import settings


class BotState:
    """In-memory runtime state. Position-derived numbers are rebuilt from the DB by sync_from_db()."""

    def __init__(self):
        self.running: bool = False
        self.armed: bool = False
        self.mode: str = settings.bot_mode  # monitor | semi_auto | auto (simulation via settings.simulation)
        self.open_orders: int = 0          # resting orders on the CLOB (FOK bundles leave none)
        self.open_positions: int = 0       # hedged bundles held, waiting for exit or resolution
        self.capital_locked: float = 0.0   # pUSD spent on open positions
        self.unhedged_exposure: bool = False
        self.daily_pnl: float = 0.0
        self.trades_today: int = 0
        self.last_scan_at: Optional[datetime] = None
        self.scan_count_today: int = 0
        self.wallet_balance: float = 1000.0  # Default starting balance for simulation
        self._today: Optional[date] = None

    def reset_daily_if_needed(self):
        today = datetime.utcnow().date()
        if self._today != today:
            self._today = today
            self.scan_count_today = 0
            self.trades_today = 0
            self.daily_pnl = 0.0

    def sync_from_db(self, db) -> None:
        """Rebuild position-derived counters from the positions table (survives restarts)."""
        from backend.models.position import Position
        open_pos = db.query(Position).filter(Position.status == "open").all()
        self.open_positions = len(open_pos)
        self.capital_locked = round(sum(p.cost_basis or 0.0 for p in open_pos), 4)
        self.unhedged_exposure = db.query(Position).filter(Position.status == "unhedged").count() > 0

    def to_dict(self):
        return {
            "running": self.running,
            "armed": self.armed,
            "mode": self.mode,
            "open_orders": self.open_orders,
            "open_positions": self.open_positions,
            "capital_locked": self.capital_locked,
            "unhedged_exposure": self.unhedged_exposure,
            "daily_pnl": self.daily_pnl,
            "trades_today": self.trades_today,
            "last_scan_at": self.last_scan_at,
            "scan_count_today": self.scan_count_today,
        }


bot_state = BotState()
