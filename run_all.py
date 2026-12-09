import threading
import uvicorn
import logging
from backend.main import app
from tg_bot.bot import main as telegram_bot_main
from backend.config import settings

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("PolyArbRunner")

def run_api():
    try:
        logger.info("Starting API on http://%s:%s", settings.api_host, settings.api_port)
        uvicorn.run(app, host=settings.api_host, port=settings.api_port, log_level="info", access_log=False)
    except Exception as e:
        logger.error("API Error: %s", e)

def run_telegram():
    try:
        logger.info("Starting Telegram Bot")
        telegram_bot_main()
    except Exception as e:
        logger.error("Telegram Bot Error: %s", e)
        # For debug: print full traceback
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    # Create threads
    api_thread = threading.Thread(target=run_api, name="APIThread", daemon=True)
    tg_thread = threading.Thread(target=run_telegram, name="TGThread", daemon=True)

    # Start threads
    api_thread.start()
    tg_thread.start()

    logger.info("System is up and running. Press Ctrl+C to stop.")
    
    try:
        # Keep main thread alive
        while True:
            import time
            time.sleep(1)
    except KeyboardInterrupt:
        logger.info("Shutting down...")
