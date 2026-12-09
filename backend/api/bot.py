from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from backend.database import get_db
from backend.core.bot_state import bot_state
from bot.scheduler import start_scheduler, stop_scheduler
from backend.repositories.log_repo import create_log

router = APIRouter()


@router.post("/start")
async def start_bot(db: Session = Depends(get_db)):
    bot_state.running = True
    # async endpoint on purpose: AsyncIOScheduler must start inside a running event loop
    if not start_scheduler():
        bot_state.running = False
        return {"status": "error", "detail": "scheduler failed to start, see logs"}
    create_log(db, "INFO", "api", "Bot started via API")
    return {"status": "started"}


@router.post("/stop")
async def stop_bot(db: Session = Depends(get_db)):
    bot_state.running = False
    stop_scheduler()
    create_log(db, "INFO", "api", "Bot stopped via API")
    return {"status": "stopped"}


@router.post("/arm")
def arm_bot():
    bot_state.armed = True
    return {"status": "armed"}


@router.post("/disarm")
def disarm_bot():
    bot_state.armed = False
    return {"status": "disarmed"}
