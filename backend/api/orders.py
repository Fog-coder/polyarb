from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from backend.database import get_db
from backend.repositories.order_repo import get_orders_by_opportunity
from backend.schemas.order import OrderResponse

router = APIRouter()


@router.get("/", response_model=list[OrderResponse])
def list_orders(db: Session = Depends(get_db)):
    from backend.models.order import Order
    return db.query(Order).order_by(Order.placed_at.desc()).all()


@router.post("/cancel-all")
def cancel_all_orders(db: Session = Depends(get_db)):
    from backend.models.order import Order
    from backend.core.bot_state import bot_state

    updated = db.query(Order).filter(Order.status.in_(["pending", "placed"])).update(
        {"status": "cancelled"}
    )
    bot_state.open_orders = db.query(Order).filter(Order.status == "placed").count()
    db.commit()
    return {"cancelled": updated}
