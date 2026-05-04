from sqlalchemy import Column, String, DateTime, Text, Integer
from sqlalchemy.dialects.sqlite import DATETIME
from backend.database import Base


class Log(Base):
    __tablename__ = "logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    level = Column(String, nullable=False)  # INFO, WARNING, ERROR
    source = Column(String, nullable=False)  # scanner, execution, telegram, etc.
    message = Column(Text, nullable=False)
    created_at = Column(DATETIME, nullable=False)
