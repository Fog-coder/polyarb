from sqlalchemy.orm import Session
from backend.models.position import Position
from typing import List, Optional


def create_position(db: Session, pos) -> Position:
    db.add(pos)
    db.commit()
    db.refresh(pos)
    return pos


def get_positions(db: Session, status: Optional[str] = None) -> List[Position]:
    query = db.query(Position)
    if status:
        query = query.filter(Position.status == status)
    return query.all()
