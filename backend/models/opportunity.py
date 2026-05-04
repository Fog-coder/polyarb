from sqlalchemy import Column, String, Float, DateTime, Text, Integer, ForeignKey
from sqlalchemy.dialects.sqlite import DATETIME
from backend.database import Base


class Opportunity(Base):
    __tablename__ = "opportunities"

    id = Column(String, primary_key=True)
    market_id = Column(String, ForeignKey("markets.id"), nullable=False)
    edge_gross = Column(Float, nullable=False)
    edge_net = Column(Float, nullable=False)
    bundle_cost = Column(Float, nullable=False)
    depth_yes = Column(Float, default=0.0)
    depth_no = Column(Float, default=0.0)
    best_ask_yes = Column(Float, nullable=True)
    best_ask_no = Column(Float, nullable=True)
    token_yes_id = Column(String, nullable=True)
    token_no_id = Column(String, nullable=True)
    detected_at = Column(DATETIME, nullable=False)
    status = Column(String, default="detected")  # detected, pending_approval, approved, executing, completed, skipped, cancelled
    approved_at = Column(DATETIME, nullable=True)
    executed_at = Column(DATETIME, nullable=True)
    telegram_message_id = Column(Integer, nullable=True)
