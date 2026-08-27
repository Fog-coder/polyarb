"""Two-database persistence layer.

The bot runs 24/7 on a Raspberry Pi SD card. To spare the card we split the
schema across two SQLite engines bound to the same declarative ``Base``:

* **cold** engine -- ``Position``, ``Order``, ``Setting``. Lives on the SD
  card, runs in WAL mode with ``synchronous=FULL`` so a committed transaction
  is never lost, even on a blackout.
* **hot** engine -- ``Log``, ``Opportunity``, ``Market``. Lives on tmpfs
  (``/dev/shm``) or, where that is unavailable, on a local throwaway file.
  Durability pragmas are disabled; the data is regenerated on the next scan
  and is expected to vanish on reboot.

A single ``sessionmaker`` with an explicit per-model bind map keeps the rest
of the codebase unchanged: ``db = SessionLocal()`` transparently routes each
model to its engine and one ``db.commit()`` still flushes both.
"""

import os
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import declarative_base, sessionmaker

from backend.config import settings

Base = declarative_base()

# Table names owned by each engine. Kept as plain strings so this module does
# not need to import the model classes at definition time.
HOT_TABLES = {"markets", "opportunities", "logs"}
COLD_TABLES = {"positions", "orders", "settings"}

DEFAULT_COLD_URL = "sqlite:///./db/app.db"


# --------------------------------------------------------------------------- #
# URL resolution
# --------------------------------------------------------------------------- #
def resolve_cold_url(cold_database_url: str | None = ..., database_url: str | None = ...) -> str:
    """Resolve the cold (critical) database URL.

    Precedence: ``COLD_DATABASE_URL`` -> deprecated ``DATABASE_URL`` -> default.
    Passing arguments explicitly is only used by the tests; production reads
    :data:`backend.config.settings`.
    """
    if cold_database_url is ...:
        cold_database_url = settings.cold_database_url
    if database_url is ...:
        database_url = settings.database_url
    return cold_database_url or database_url or DEFAULT_COLD_URL


def resolve_hot_url(hot_database_url: str | None = ..., shm_dir: str = "/dev/shm") -> str:
    """Resolve the hot (disposable) database URL.

    If ``HOT_DATABASE_URL`` is unset, use a file under ``/dev/shm`` (tmpfs) when
    that directory exists, otherwise a local ``./db/hot.db`` fallback so the
    project still runs on macOS and other machines without that mount point.
    """
    if hot_database_url is ...:
        hot_database_url = settings.hot_database_url
    if hot_database_url:
        return hot_database_url
    if os.path.isdir(shm_dir):
        return f"sqlite:///{shm_dir}/arb_bot/hot.db"
    return "sqlite:///./db/hot.db"


def _ensure_parent_dir(url: str) -> None:
    """Create the parent directory of a file-backed SQLite URL if needed."""
    database = make_url(url).database
    if not database or database == ":memory:":
        return
    parent = Path(database).parent
    if str(parent):
        parent.mkdir(parents=True, exist_ok=True)


# --------------------------------------------------------------------------- #
# Engine factories
# --------------------------------------------------------------------------- #
def _apply_pragmas(engine, pragmas: dict[str, str]) -> None:
    @event.listens_for(engine, "connect")
    def _set_pragmas(dbapi_connection, connection_record):  # noqa: ARG001
        cursor = dbapi_connection.cursor()
        try:
            for name, value in pragmas.items():
                cursor.execute(f"PRAGMA {name}={value}")
        finally:
            cursor.close()


def make_cold_engine(url: str):
    """SD-card engine: WAL journal, full fsync durability."""
    _ensure_parent_dir(url)
    engine = create_engine(url, connect_args={"check_same_thread": False})
    _apply_pragmas(engine, {"journal_mode": "WAL", "synchronous": "FULL"})
    return engine


def make_hot_engine(url: str):
    """tmpfs / throwaway engine: no durability pragmas."""
    _ensure_parent_dir(url)
    engine = create_engine(url, connect_args={"check_same_thread": False})
    _apply_pragmas(engine, {"journal_mode": "MEMORY", "synchronous": "OFF"})
    return engine


# --------------------------------------------------------------------------- #
# Module-level engines / session
# --------------------------------------------------------------------------- #
COLD_DATABASE_URL = resolve_cold_url()
HOT_DATABASE_URL = resolve_hot_url()

cold_engine = make_cold_engine(COLD_DATABASE_URL)
hot_engine = make_hot_engine(HOT_DATABASE_URL)


def _model_bind_map() -> dict:
    """Map each mapped class to its engine.

    Imported lazily to avoid a circular import (models import ``Base`` from
    this module).
    """
    from backend.models.log import Log
    from backend.models.market import Market
    from backend.models.opportunity import Opportunity
    from backend.models.order import Order
    from backend.models.position import Position
    from backend.models.setting import Setting

    return {
        Market: hot_engine,
        Opportunity: hot_engine,
        Log: hot_engine,
        Position: cold_engine,
        Order: cold_engine,
        Setting: cold_engine,
    }


# ``bind=cold_engine`` is the fallback for raw statements with no mapped
# entity (e.g. the health check's ``SELECT 1``); ``binds`` routes every ORM
# model explicitly.
SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=cold_engine,
    binds=_model_bind_map(),
)


def init_db():
    from backend import models  # noqa: F401  (registers mappers on Base.metadata)

    hot = [t for t in Base.metadata.sorted_tables if t.name in HOT_TABLES]
    cold = [t for t in Base.metadata.sorted_tables if t.name in COLD_TABLES]

    Base.metadata.create_all(bind=hot_engine, tables=hot)
    Base.metadata.create_all(bind=cold_engine, tables=cold)

    # Seed default settings from config (cold DB).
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
