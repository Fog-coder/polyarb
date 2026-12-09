from sqlalchemy import Column, String, Float, DateTime, Text, Integer, Boolean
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
    avg_cost = Column(Float, nullable=False)  # price paid per YES+NO bundle, fees included
    cost_basis = Column(Float, default=0.0)  # total pUSD spent on this position
    tick_size = Column(String, default="0.01")
    neg_risk = Column(Boolean, default=False)
    payout_expected = Column(Float, nullable=False)
    resolution_date = Column(DATETIME, nullable=True)
    status = Column(String, default="open")  # open, closed, unhedged, resolved, settled
    created_at = Column(DATETIME, nullable=False)
