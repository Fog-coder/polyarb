from sqlalchemy import Column, String, Float, DateTime, Text, Integer, ForeignKey
from sqlalchemy.dialects.sqlite import DATETIME
from backend.database import Base


class Order(Base):
    __tablename__ = "orders"

    id = Column(String, primary_key=True)
    opportunity_id = Column(String, ForeignKey("opportunities.id"), nullable=False)
    leg = Column(Integer, nullable=False)  # 1 or 2
    side = Column(String, nullable=False)  # BUY_YES, BUY_NO
    token_id = Column(String, nullable=False)
    price = Column(Float, nullable=False)
    size = Column(Float, nullable=False)
    status = Column(String, default="pending")  # pending, placed, filled, cancelled, timeout
    order_id = Column(String, nullable=True)  # CLOB order ID
    placed_at = Column(DATETIME, nullable=True)
    filled_at = Column(DATETIME, nullable=True)
    fill_price = Column(Float, nullable=True)
    fill_size = Column(Float, nullable=True)
