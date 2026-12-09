from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from backend.database import get_db
from backend.core.bot_state import bot_state
from backend.config import settings
from backend.schemas.status import BotStatus

router = APIRouter()


@router.get("/", response_model=BotStatus)
def get_status(db: Session = Depends(get_db)):
    bot_state.reset_daily_if_needed()
    
    bot_state.sync_from_db(db)
    cap_locked = bot_state.capital_locked

    # Recalculate wallet balance
    if settings.simulation:
        wallet_bal = 1000.0 - cap_locked
    else:
        try:
            from bot.execution_engine.order_manager import OrderManager
            om = OrderManager.from_settings(settings)
            wallet_bal = om.get_wallet_balance()
        except Exception:
            wallet_bal = 0.0

    return BotStatus(
        running=bot_state.running,
        armed=bot_state.armed,
        mode=bot_state.mode,
        open_orders=bot_state.open_orders,
        open_positions=bot_state.open_positions,
        trades_today=bot_state.trades_today,
        unhedged_exposure=bot_state.unhedged_exposure,
        capital_locked=cap_locked,
        daily_pnl=bot_state.daily_pnl,
        last_scan_at=bot_state.last_scan_at,
        scan_count_today=bot_state.scan_count_today,
        wallet_balance=wallet_bal,
    )
