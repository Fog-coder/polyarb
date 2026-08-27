
import os
import sys
from sqlalchemy import MetaData

# Add project root to sys.path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from backend.database import cold_engine, hot_engine


def _clear(engine):
    print(f"Resetting database: {engine.url}")
    meta = MetaData()
    meta.reflect(bind=engine)

    with engine.connect() as conn:
        trans = conn.begin()
        try:
            for table in reversed(meta.sorted_tables):
                print(f"  Clearing table: {table.name}")
                conn.execute(table.delete())
            trans.commit()
        except Exception as e:
            trans.rollback()
            print(f"  Error resetting database: {e}")


def reset_db():
    # Cold DB first (critical state), then the disposable hot DB.
    _clear(cold_engine)
    _clear(hot_engine)
    print("Database reset complete.")


if __name__ == "__main__":
    reset_db()
