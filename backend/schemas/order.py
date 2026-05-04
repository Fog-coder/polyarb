from pydantic import BaseModel
from datetime import datetime
from typing import Optional


class OrderBase(BaseModel):
    opportunity_id: str
    leg: int
    side: str
    token_id: str
    price: float
    size: float


class OrderCreate(OrderBase):
    pass


class OrderResponse(OrderBase):
    id: str
    status: str
    order_id: Optional[str] = None
    placed_at: Optional[datetime] = None
    filled_at: Optional[datetime] = None
    fill_price: Optional[float] = None
    fill_size: Optional[float] = None

    class Config:
        from_attributes = True
