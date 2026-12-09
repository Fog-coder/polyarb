from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from backend.database import get_db
from backend.repositories.position_repo import get_positions
from backend.schemas.position import PositionResponse

router = APIRouter()


@router.get("/", response_model=list[PositionResponse])
def list_positions(status: str = None, db: Session = Depends(get_db)):
    return get_positions(db, status=status)


@router.post("/{position_id}/resolve")
def resolve_unhedged_position(position_id: str, db: Session = Depends(get_db)):
    """Mark an unhedged position as handled after closing or hedging it by hand.

    Clears the unhedged lock so the bot can be re-armed. It does not re-arm by itself.
    """
    from fastapi import HTTPException
    from backend.core.bot_state import bot_state
    from backend.models.position import Position
    from backend.repositories.log_repo import create_log

    pos = db.query(Position).filter(Position.id == position_id).first()
    if not pos:
        raise HTTPException(status_code=404, detail="Position not found")
    if pos.status != "unhedged":
        raise HTTPException(status_code=409, detail=f"Position is {pos.status}, not unhedged")
    pos.status = "closed_manual"
    db.commit()
    create_log(db, "INFO", "api", f"Unhedged position {position_id} marked as handled")
    bot_state.sync_from_db(db)
    return {"status": pos.status, "id": position_id, "unhedged_exposure": bot_state.unhedged_exposure}
