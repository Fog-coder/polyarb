from pydantic import BaseModel
from datetime import datetime
from typing import Optional


class OpportunityBase(BaseModel):
    market_id: str
    edge_gross: float
    edge_net: float
    bundle_cost: float
    best_ask_yes: Optional[float] = None
    best_ask_no: Optional[float] = None


class OpportunityCreate(OpportunityBase):
    depth_yes: float = 0.0
    depth_no: float = 0.0


class OpportunityResponse(OpportunityBase):
    id: str
    depth_yes: float = 0.0
    depth_no: float = 0.0
    detected_at: datetime
    status: str
    market_title: Optional[str] = None
    approved_at: Optional[datetime] = None
    executed_at: Optional[datetime] = None

    class Config:
        from_attributes = True
