from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from backend.database import get_db
from backend.repositories.log_repo import get_logs
from backend.schemas.log import LogResponse

router = APIRouter()


@router.get("/", response_model=list[LogResponse])
def list_logs(level: str = None, db: Session = Depends(get_db)):
    return get_logs(db, level=level)
