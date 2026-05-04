from sqlalchemy.orm import Session
from backend.models.order import Order
from typing import List, Optional


def create_order(db: Session, order) -> Order:
    db.add(order)
    db.commit()
    db.refresh(order)
    return order


def get_orders_by_opportunity(db: Session, opportunity_id: str) -> List[Order]:
    return db.query(Order).filter(Order.opportunity_id == opportunity_id).all()


def update_order_status(db: Session, order_id: str, status: str,
                        fill_price: Optional[float] = None,
                        fill_size: Optional[float] = None) -> Optional[Order]:
    order = db.query(Order).filter(Order.id == order_id).first()
    if order:
        order.status = status
        if fill_price is not None:
            order.fill_price = fill_price
        if fill_size is not None:
            order.fill_size = fill_size
        db.commit()
        db.refresh(order)
    return order
