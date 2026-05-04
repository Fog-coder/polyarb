import logging
from telegram import Bot
from telegram.constants import ParseMode
from backend.config import settings

logger = logging.getLogger(__name__)

_bot = None

def _get_bot():
    global _bot
    if _bot is None:
        token = settings.telegram_bot_token
        if not token:
            return None
        _bot = Bot(token=token)
    return _bot


async def send_alert(message: str, reply_markup=None):
    bot = _get_bot()
    if not bot:
        logger.warning("Telegram token not configured")
        return
    try:
        chat_id = settings.telegram_admin_chat_id
        if chat_id:
            msg = await bot.send_message(
                chat_id=chat_id,
                text=message,
                parse_mode=ParseMode.HTML,
                reply_markup=reply_markup
            )
            return msg
    except Exception as e:
        logger.error("Failed to send Telegram alert: %s", e)
    return None

async def update_alert(message_id, text, reply_markup=None):
    bot = _get_bot()
    if not bot:
        return
    try:
        chat_id = settings.telegram_admin_chat_id
        if chat_id:
            await bot.edit_message_text(
                chat_id=chat_id,
                message_id=message_id,
                text=text,
                parse_mode=ParseMode.HTML,
                reply_markup=reply_markup
            )
    except Exception as e:
        logger.error("Failed to update Telegram alert: %s", e)
