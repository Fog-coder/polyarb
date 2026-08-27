"""Verify the hot/cold database split.

Covers URL resolution, the per-engine SQLite pragmas (WAL + synchronous=FULL
on cold, durability off on hot), the per-model session bind map, and the
table separation used by init_db().
"""

from backend import database as db_mod
from backend.database import (
    COLD_TABLES,
    HOT_TABLES,
    Base,
    make_cold_engine,
    make_hot_engine,
    resolve_cold_url,
    resolve_hot_url,
)


# --------------------------------------------------------------------------- #
# URL resolution
# --------------------------------------------------------------------------- #
def test_resolve_cold_url_precedence():
    assert resolve_cold_url("sqlite:///cold.db", "sqlite:///legacy.db") == "sqlite:///cold.db"
    # COLD unset -> fall back to the deprecated DATABASE_URL
    assert resolve_cold_url(None, "sqlite:///legacy.db") == "sqlite:///legacy.db"
    # neither set -> project default
    assert resolve_cold_url(None, None) == "sqlite:///./db/app.db"


def test_resolve_hot_url_explicit_wins(tmp_path):
    assert resolve_hot_url("sqlite:///explicit.db", shm_dir=str(tmp_path)) == "sqlite:///explicit.db"


def test_resolve_hot_url_uses_tmpfs_when_present(tmp_path):
    url = resolve_hot_url(None, shm_dir=str(tmp_path))
    assert url == f"sqlite:///{tmp_path}/arb_bot/hot.db"


def test_resolve_hot_url_falls_back_without_tmpfs():
    url = resolve_hot_url(None, shm_dir="/nonexistent/shm/path")
    assert url == "sqlite:///./db/hot.db"


# --------------------------------------------------------------------------- #
# Per-engine pragmas
# --------------------------------------------------------------------------- #
def test_cold_engine_runs_wal_and_full_sync(tmp_path):
    engine = make_cold_engine(f"sqlite:///{tmp_path}/cold.db")
    with engine.connect() as conn:
        assert conn.exec_driver_sql("PRAGMA journal_mode").scalar().lower() == "wal"
        # synchronous: 2 == FULL
        assert conn.exec_driver_sql("PRAGMA synchronous").scalar() == 2


def test_hot_engine_has_no_durable_journal(tmp_path):
    engine = make_hot_engine(f"sqlite:///{tmp_path}/hot.db")
    with engine.connect() as conn:
        assert conn.exec_driver_sql("PRAGMA journal_mode").scalar().lower() != "wal"
        assert conn.exec_driver_sql("PRAGMA synchronous").scalar() == 0  # OFF


# --------------------------------------------------------------------------- #
# Session bind map
# --------------------------------------------------------------------------- #
def test_session_routes_each_model_to_its_engine():
    from backend.models.log import Log
    from backend.models.market import Market
    from backend.models.opportunity import Opportunity
    from backend.models.order import Order
    from backend.models.position import Position
    from backend.models.setting import Setting

    session = db_mod.SessionLocal()
    try:
        for model in (Market, Opportunity, Log):
            assert session.get_bind(model) is db_mod.hot_engine
        for model in (Position, Order, Setting):
            assert session.get_bind(model) is db_mod.cold_engine
    finally:
        session.close()


def test_hot_and_cold_engines_are_distinct():
    assert db_mod.hot_engine is not db_mod.cold_engine
    assert str(db_mod.hot_engine.url) != str(db_mod.cold_engine.url)


# --------------------------------------------------------------------------- #
# Table separation (same split init_db() applies)
# --------------------------------------------------------------------------- #
def test_init_db_creates_disjoint_schemas(tmp_path):
    import backend.models  # noqa: F401  (register mappers)

    hot_engine = make_hot_engine(f"sqlite:///{tmp_path}/hot.db")
    cold_engine = make_cold_engine(f"sqlite:///{tmp_path}/cold.db")

    hot_tables = [t for t in Base.metadata.sorted_tables if t.name in HOT_TABLES]
    cold_tables = [t for t in Base.metadata.sorted_tables if t.name in COLD_TABLES]
    Base.metadata.create_all(bind=hot_engine, tables=hot_tables)
    Base.metadata.create_all(bind=cold_engine, tables=cold_tables)

    # Read table names directly from sqlite_master instead of MetaData.reflect():
    # reflect() tries to resolve every FK it sees (orders.opportunity_id ->
    # opportunities.id), and that FK intentionally crosses the hot/cold split,
    # so a full reflect() on the cold engine alone fails to resolve it even
    # though the actual app never reflects schemas at runtime.
    def _table_names(engine):
        with engine.connect() as conn:
            rows = conn.exec_driver_sql(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        return {r[0] for r in rows}

    assert _table_names(hot_engine) == HOT_TABLES
    assert _table_names(cold_engine) == COLD_TABLES
    assert HOT_TABLES.isdisjoint(COLD_TABLES)
