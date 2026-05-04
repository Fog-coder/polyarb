from sqlalchemy import Column, String, Float, DateTime, Text, Integer
from sqlalchemy.dialects.sqlite import DATETIME
from backend.database import Base


class Position(Base):
    __tablename__ = "positions"

    id = Column(String, primary_key=True)
    market_id = Column(String, nullable=False)
    token_yes_id = Column(String, nullable=True)
    token_no_id = Column(String, nullable=True)
    size_yes = Column(Float, default=0.0)
    size_no = Column(Float, default=0.0)
    avg_cost = Column(Float, nullable=False)
    payout_expected = Column(Float, nullable=False)
    resolution_date = Column(DATETIME, nullable=True)
    status = Column(String, default="open")  # open, closed, resolved, settled
    created_at = Column(DATETIME, nullable=False)
