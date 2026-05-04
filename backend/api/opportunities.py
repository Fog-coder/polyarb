from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import Optional
from pydantic import BaseModel
from backend.database import get_db
from backend.config import settings
from backend.core.bot_state import bot_state
from backend.repositories.opportunity_repo import (
    get_opportunities, update_status, get_opportunity
)
from backend.schemas.opportunity import OpportunityResponse
from bot.execution_engine.order_manager import OrderManager
from bot.execution_engine.bundle_executor import BundleExecutor
from backend.models.order import Order

router = APIRouter()


class OpportunityUpdate(BaseModel):
    status: str


@router.get("/", response_model=list[OpportunityResponse])
def list_opportunities(status: Optional[str] = None, db: Session = Depends(get_db)):
    return get_opportunities(db, status=status)


@router.patch("/{opp_id}")
async def patch_opportunity(opp_id: str, body: OpportunityUpdate, db: Session = Depends(get_db)):
    opp = update_status(db, opp_id, body.status)
    if not opp:
        raise HTTPException(status_code=404, detail="Opportunity not found")
    
    # Sync with Telegram if message_id exists
    if opp.telegram_message_id:
        from tg_bot.handlers.alerts import update_alert
        if body.status == "skipped":
            await update_alert(opp.telegram_message_id, f"⏩ <b>Opportunity Skipped</b> (via Dashboard)\nMarket: <code>{opp.market_id}</code>")
        elif body.status in ["approved", "executed"]:
             await update_alert(opp.telegram_message_id, f"✅ <b>Opportunity {body.status.capitalize()}</b> (via Dashboard)\nMarket: <code>{opp.market_id}</code>")
             
    return {"status": opp.status}


@router.post("/{opp_id}/approve")
def approve_opportunity(opp_id: str, db: Session = Depends(get_db)):
    opp = get_opportunity(db, opp_id)
    if not opp:
        raise HTTPException(status_code=404, detail="Opportunity not found")

    update_status(db, opp_id, "approved")

    # Trigger execution if armed or simulation
    if bot_state.armed or settings.simulation:
        om = OrderManager.from_settings(settings)
        executor = BundleExecutor(om, leg1_timeout=settings.leg1_timeout_seconds)
        opp_data = {
            "token_yes_id": opp.token_yes_id,
            "token_no_id": opp.token_no_id,
            "yes_ask": opp.best_ask_yes,
            "no_ask": opp.best_ask_no,
            "size": settings.trade_size_usdc,
        }
        result = executor.execute_bundle(opp_data)

        # Save orders to DB with unique IDs
        if result.get("leg1"):
            leg1 = result["leg1"]
            order1_id = f"sim_{opp_id}_leg1_{int(__import__('time').time()*1000)}"
            order1 = Order(
                id=order1_id,
                opportunity_id=opp_id,
                leg=1,
                side="BUY_YES",
                token_id=leg1.get("tokenID"),
                price=leg1.get("price"),
                size=leg1.get("size"),
                status=leg1.get("status", "placed"),
                order_id=leg1.get("orderID"),
                placed_at=__import__('datetime').datetime.utcnow()
            )
            db.add(order1)

        if result.get("leg2"):
            leg2 = result["leg2"]
            order2_id = f"sim_{opp_id}_leg2_{int(__import__('time').time()*1000)}"
            order2 = Order(
                id=order2_id,
                opportunity_id=opp_id,
                leg=2,
                side="BUY_NO",
                token_id=leg2.get("tokenID"),
                price=leg2.get("price"),
                size=leg2.get("size"),
                status=leg2.get("status", "placed"),
                order_id=leg2.get("orderID"),
                placed_at=__import__('datetime').datetime.utcnow()
            )
            db.add(order2)

        # Update opportunity status
        update_status(db, opp_id, "executed")
        opp.executed_at = __import__('datetime').datetime.utcnow()

        # Update bot_state
        bot_state.open_orders += 2 if result.get("leg2") else 1
        bot_state.capital_locked += float(settings.trade_size_usdc)

        db.commit()

        return {"status": "executed", "id": opp_id, "execution": result}

    return {"status": "approved", "id": opp_id}
