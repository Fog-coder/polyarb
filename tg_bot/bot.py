import logging
from telegram import BotCommand
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, filters
from tg_bot.handlers.commands import (
    status_cmd, startbot_cmd, stopbot_cmd,
    arm_cmd, disarm_cmd, cancelall_cmd, resolve_cmd,
    start_cmd, handle_callback, mode_cmd,
    handle_text_input
)

logger = logging.getLogger(__name__)


async def post_init(application: Application):
    """Set up bot commands menu."""
    commands = [
        BotCommand("start", "Main Menu"),
        BotCommand("status", "Check bot status"),
        BotCommand("arm", "Enable execution"),
        BotCommand("disarm", "Disable execution (scan only)"),
        BotCommand("startbot", "Start background scheduler"),
        BotCommand("stopbot", "Stop background scheduler"),
        BotCommand("mode", "Change bot mode"),
        BotCommand("cancelall", "Cancel all open orders"),
        BotCommand("resolve", "List or mark unhedged positions as handled"),
    ]
    await application.bot.set_my_commands(commands)


def main():
    from backend.config import settings
    if not settings.telegram_bot_token:
        logger.error("TELEGRAM_BOT_TOKEN not set")
        return

    app = Application.builder().token(settings.telegram_bot_token).post_init(post_init).build()

    app.add_handler(CommandHandler("start", start_cmd))
    app.add_handler(CommandHandler("status", status_cmd))
    app.add_handler(CommandHandler("startbot", startbot_cmd))
    app.add_handler(CommandHandler("stopbot", stopbot_cmd))
    app.add_handler(CommandHandler("arm", arm_cmd))
    app.add_handler(CommandHandler("disarm", disarm_cmd))
    app.add_handler(CommandHandler("mode", mode_cmd))
    app.add_handler(CommandHandler("cancelall", cancelall_cmd))
    app.add_handler(CommandHandler("resolve", resolve_cmd))
    
    # Callback query handler for inline buttons
    app.add_handler(CallbackQueryHandler(handle_callback))
    
    # Message handler for text inputs (used for settings modification)
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text_input))

    logger.info("Telegram bot starting...")
    # Disable stop_signals because it's running in a thread
    app.run_polling(stop_signals=False)


if __name__ == "__main__":
    main()
