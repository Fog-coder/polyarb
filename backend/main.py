import logging
from pathlib import Path
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from backend.api import health, status, opportunities, orders, positions, logs, settings, bot
from backend.database import init_db

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="PolyArb Bot API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Serve frontend static files
FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"
app.mount("/ui", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="ui")

app.include_router(health.router, prefix="/health", tags=["health"])
app.include_router(status.router, prefix="/status", tags=["status"])
app.include_router(opportunities.router, prefix="/opportunities", tags=["opportunities"])
app.include_router(orders.router, prefix="/orders", tags=["orders"])
app.include_router(positions.router, prefix="/positions", tags=["positions"])
app.include_router(logs.router, prefix="/logs", tags=["logs"])
app.include_router(settings.router, prefix="/settings", tags=["settings"])
app.include_router(bot.router, prefix="/bot", tags=["bot"])


@app.on_event("startup")
def startup():
    init_db()
    logger.info("Database initialized")


@app.get("/")
def root():
    return {"service": "PolyArb Bot", "status": "running", "dashboard": "/ui/polyarb-dashboard.html"}
