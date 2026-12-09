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
from bot.execution_engine.trade_service import execute_opportunity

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
async def approve_opportunity(opp_id: str, db: Session = Depends(get_db)):
    opp = get_opportunity(db, opp_id)
    if not opp:
        raise HTTPException(status_code=404, detail="Opportunity not found")
    if opp.status != "detected":
        raise HTTPException(status_code=409, detail=f"Opportunity already {opp.status}")

    update_status(db, opp_id, "approved")
    if not (bot_state.armed or settings.simulation):
        return {"status": "approved", "id": opp_id, "detail": "Bot is disarmed: arm it to execute"}

    result = await execute_opportunity(opp_id, source="api")
    return {"status": result["status"], "id": opp_id, "execution": result}
