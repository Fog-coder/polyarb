from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base
from backend.config import settings

engine = create_engine(
    settings.database_url,
    connect_args={"check_same_thread": False}
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def init_db():
    from backend import models
    Base.metadata.create_all(bind=engine)
    
    # Seed default settings from config
    db = SessionLocal()
    from backend.models.setting import Setting
    defaults = {
        "min_edge_net": str(settings.min_edge_net),
        "trade_size_usdc": str(settings.trade_size_usdc),
        "min_time_to_resolution": str(settings.min_time_to_resolution_hours),  # 0 = disabled, exit engine handles early exit
        "min_market_volume": str(settings.min_market_volume_usd),
        "leg1_timeout": str(settings.leg1_timeout_seconds),
        "max_open_orders": str(settings.max_open_orders),
        "max_capital_locked": str(settings.max_capital_locked_usdc),
        "daily_loss_limit": str(settings.daily_loss_limit_usdc),
    }
    for k, v in defaults.items():
        if not db.query(Setting).filter(Setting.key == k).first():
            db.add(Setting(key=k, value=v))
    db.commit()
    db.close()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
