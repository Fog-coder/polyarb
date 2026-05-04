from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from backend.database import get_db
from backend.models.setting import Setting
from backend.core.bot_state import bot_state

router = APIRouter()


@router.get("/")
def get_settings(db: Session = Depends(get_db)):
    rows = db.query(Setting).all()
    return {r.key: r.value for r in rows}


@router.patch("/")
def update_settings(payload: dict, db: Session = Depends(get_db)):
    for key, value in payload.items():
        existing = db.query(Setting).filter(Setting.key == key).first()
        if existing:
            existing.value = str(value)
        else:
            db.add(Setting(key=key, value=str(value)))
        
        # Sync in-memory bot_state
        if key == "bot_mode":
            bot_state.mode = str(value)
            
    db.commit()
    return {"updated": list(payload.keys())}
