from sqlalchemy.orm import Session
from backend.models.log import Log
from datetime import datetime
from typing import List, Optional


def create_log(db: Session, level: str, source: str, message: str):
    log = Log(level=level, source=source, message=message, created_at=datetime.utcnow())
    db.add(log)
    db.commit()
    return log


def get_logs(db: Session, skip: int = 0, limit: int = 100,
             level: Optional[str] = None) -> List[Log]:
    query = db.query(Log)
    if level:
        query = query.filter(Log.level == level)
    return query.order_by(Log.created_at.desc()).offset(skip).limit(limit).all()
