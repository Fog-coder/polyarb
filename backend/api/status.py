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
    
    # Recalculate capital locked from DB if in-memory is zero (e.g. after restart)
    cap_locked = bot_state.capital_locked
    if cap_locked == 0:
        from backend.models.order import Order
        # Simple heuristic: each unique opportunity_id with filled orders represents locked capital
        # In a real app, this would be more precise based on positions
        count = db.query(Order.opportunity_id).filter(Order.status.in_(["filled", "FILLED", "completed"])).distinct().count()
        cap_locked = count * 100.0 # Assuming 100 USDC per bundle as per user's expectation
        
    # Recalculate wallet balance
    if settings.simulation:
        wallet_bal = 1000.0 - cap_locked
    else:
        try:
            from bot.execution_engine.order_manager import OrderManager
            om = OrderManager.from_settings(settings)
            wallet_bal = om.get_wallet_balance(settings.polymarket_wallet_address)
        except Exception:
            wallet_bal = 0.0

    return BotStatus(
        running=bot_state.running,
        armed=bot_state.armed,
        mode=bot_state.mode,
        open_orders=bot_state.open_orders,
        capital_locked=cap_locked,
        daily_pnl=bot_state.daily_pnl,
        last_scan_at=bot_state.last_scan_at,
        scan_count_today=bot_state.scan_count_today,
        wallet_balance=wallet_bal,
    )
