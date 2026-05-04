from pydantic import BaseModel
from datetime import datetime
from typing import Optional


class PositionResponse(BaseModel):
    id: str
    market_id: str
    token_yes_id: Optional[str] = None
    token_no_id: Optional[str] = None
    size_yes: float = 0.0
    size_no: float = 0.0
    avg_cost: float
    payout_expected: float
    resolution_date: Optional[datetime] = None
    status: str = "open"
    created_at: datetime

    class Config:
        from_attributes = True
