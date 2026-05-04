
import os
import sys
from sqlalchemy import create_engine, MetaData

# Add project root to sys.path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from backend.config import settings

def reset_db():
    print(f"Resetting database: {settings.database_url}")
    engine = create_engine(settings.database_url)
    meta = MetaData()
    meta.reflect(bind=engine)
    
    with engine.connect() as conn:
        trans = conn.begin()
        try:
            for table in reversed(meta.sorted_tables):
                print(f"Clearing table: {table.name}")
                conn.execute(table.delete())
            trans.commit()
            print("Database reset complete.")
        except Exception as e:
            trans.rollback()
            print(f"Error resetting database: {e}")

if __name__ == "__main__":
    reset_db()
