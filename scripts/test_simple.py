
import asyncio
import sys
import os
from datetime import datetime

# Add project root to sys.path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from tg_bot.handlers.alerts import send_alert
from backend.config import settings

async def main():
    print(f"Sending to {settings.telegram_admin_chat_id}")
    await send_alert("🔔 TEST: Hai ricevuto questo messaggio?")
    print("Done.")

if __name__ == "__main__":
    asyncio.run(main())
