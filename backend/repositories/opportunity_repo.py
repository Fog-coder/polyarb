from sqlalchemy.orm import Session
from backend.models.opportunity import Opportunity
from backend.models.market import Market
from typing import Optional, List

def create_opportunity(db: Session, opp) -> Opportunity:
    db.add(opp)
    db.commit()
    db.refresh(opp)
    return opp

def get_opportunity(db: Session, opp_id: str) -> Optional[Opportunity]:
    return db.query(Opportunity).filter(Opportunity.id == opp_id).first()

def get_opportunities(db: Session, skip: int = 0, limit: int = 100,
                      status: Optional[str] = None) -> List[Opportunity]:
    query = db.query(Opportunity, Market.title).outerjoin(Market, Opportunity.market_id == Market.id)
    if status:
        query = query.filter(Opportunity.status == status)
    results = query.order_by(Opportunity.detected_at.desc()).offset(skip).limit(limit).all()
    opps = []
    for opp, market_title in results:
        opp.market_title = market_title
        opps.append(opp)
    return opps

def update_status(db: Session, opp_id: str, status: str) -> Optional[Opportunity]:
    opp = get_opportunity(db, opp_id)
    if opp:
        opp.status = status
        db.commit()
        db.refresh(opp)
    return opp
