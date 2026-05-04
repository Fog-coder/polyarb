from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from backend.database import get_db
from backend.repositories.position_repo import get_positions
from backend.schemas.position import PositionResponse

router = APIRouter()


@router.get("/", response_model=list[PositionResponse])
def list_positions(status: str = None, db: Session = Depends(get_db)):
    return get_positions(db, status=status)
