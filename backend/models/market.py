from sqlalchemy import Column, String, DateTime, Boolean, Text, Float, Integer
from sqlalchemy.dialects.sqlite import DATETIME
from backend.database import Base


class Market(Base):
    __tablename__ = "markets"

    id = Column(String, primary_key=True)
    title = Column(String, nullable=False)
    end_date = Column(DateTime, nullable=True)
    status = Column(String, default="active")
    category = Column(String, nullable=True)
    volume = Column(Float, default=0.0)
    min_outcome_price = Column(Float, nullable=True)
    max_outcome_price = Column(Float, nullable=True)
    created_at = Column(DATETIME, nullable=True)
