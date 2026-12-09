import logging
import asyncio
import datetime
from telegram import Update, InlineKeyboardMarkup, InlineKeyboardButton
from telegram.ext import ContextTypes
from telegram.constants import ParseMode

from backend.core.bot_state import bot_state
from backend.config import settings
from bot.scheduler import start_scheduler, stop_scheduler
from backend.database import SessionLocal
from backend.repositories.log_repo import create_log
from backend.repositories.opportunity_repo import get_opportunity, update_status
from backend.models.order import Order
from bot.execution_engine.order_manager import OrderManager
from bot.execution_engine.trade_service import execute_opportunity, format_execution_message
from tg_bot.auth import is_authorized
from tg_bot.handlers.keyboards import main_menu_keyboard, mode_menu_keyboard, settings_menu_keyboard
from tg_bot.handlers.alerts import send_alert
from backend.core.settings_manager import update_bot_setting

logger = logging.getLogger(__name__)

user_states = {}  # Store setting modification state: {chat_id: {"key": str, "message_id": int}}

def get_status_text():
    bot_state.reset_daily_if_needed()
    with SessionLocal() as db:
        bot_state.sync_from_db(db)
    status_emoji = "🟢 RUNNING" if bot_state.running else "🔴 STOPPED"
    armed_emoji = "🛡️ ARMED (Execution Enabled)" if bot_state.armed else "👁️ DISARMED (Scan Only)"
    
    text = (
        f"<b>🤖 Arb Bot Dashboard</b>\n\n"
        f"🔌 <b>System:</b> <code>{status_emoji}</code>\n"
        f"⚔️ <b>Mode:</b> <code>{armed_emoji}</code>\n"
        f"📊 <b>Strategy:</b> <code>{bot_state.mode}</code>\n"
        f"📦 <b>Open Positions:</b> <code>{bot_state.open_positions}</code>\n"
        f"🔒 <b>Capital Locked:</b> <code>${bot_state.capital_locked:,.2f}</code>\n"
        f"💰 <b>Daily P&L:</b> <code>{bot_state.daily_pnl:+.2f}</code>\n"
        f"🔁 <b>Trades today:</b> <code>{bot_state.trades_today}</code>\n"
    )
    if bot_state.unhedged_exposure:
        text += "\n🚨 <b>Unhedged position open: manual action needed.</b>\n"
    return text

async def execute_and_report(query, opp_id):
    await query.edit_message_text("⏳ <b>Executing both legs...</b>", parse_mode=ParseMode.HTML)
    result = await execute_opportunity(opp_id, source="telegram")
    if result["status"] == "not_found":
        await query.edit_message_text("❌ Opportunity not found in DB anymore.", parse_mode=ParseMode.HTML)
        return
    await query.edit_message_text(format_execution_message(result), parse_mode=ParseMode.HTML)


def _do_cancel_all() -> tuple[int, int]:
    om = OrderManager.from_settings(settings)
    open_orders = om.get_open_orders()
    cancelled_count = len(open_orders) if open_orders and om.cancel_all() else 0
    with SessionLocal() as db:
        # Fallback to update any remaining hanging orders in DB
        updated = db.query(Order).filter(Order.status.in_(["pending", "placed"])).update(
            {"status": "cancelled"}
        )
        db.commit()
        return cancelled_count, updated

async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_authorized(update.effective_chat.id):
        await update.message.reply_text("🚫 Unauthorized.")
        return
    
    await update.message.reply_text(
        "👋 <b>Welcome to PolyArb Bot!</b>\n\nUse the menu below to control the system.",
        reply_markup=main_menu_keyboard(),
        parse_mode=ParseMode.HTML
    )

async def status_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_authorized(update.effective_chat.id):
        await update.message.reply_text("🚫 Unauthorized.")
        return

    await update.message.reply_text(
        get_status_text(),
        reply_markup=main_menu_keyboard(),
        parse_mode=ParseMode.HTML
    )

async def startbot_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_authorized(update.effective_chat.id):
        await update.message.reply_text("🚫 Unauthorized.")
        return
    
    if start_scheduler():
        bot_state.running = True
        await update.message.reply_text("🚀 <b>Bot started successfully.</b>", parse_mode=ParseMode.HTML)
        with SessionLocal() as db:
            create_log(db, "INFO", "telegram", "Bot started via Telegram")
    else:
        await update.message.reply_text("❌ <b>Failed to start bot.</b>\nCheck console logs for details.", parse_mode=ParseMode.HTML)


async def stopbot_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_authorized(update.effective_chat.id):
        await update.message.reply_text("🚫 Unauthorized.")
        return
    bot_state.running = False
    stop_scheduler()
    await update.message.reply_text("🛑 <b>Bot stopped.</b>", parse_mode=ParseMode.HTML)
    with SessionLocal() as db:
        create_log(db, "INFO", "telegram", "Bot stopped via Telegram")

async def arm_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_authorized(update.effective_chat.id):
        await update.message.reply_text("🚫 Unauthorized.")
        return
    bot_state.armed = True
    await update.message.reply_text("🛡️ <b>Bot ARMED</b> - execution enabled.", parse_mode=ParseMode.HTML)

async def disarm_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_authorized(update.effective_chat.id):
        await update.message.reply_text("🚫 Unauthorized.")
        return
    bot_state.armed = False
    await update.message.reply_text("👁️ <b>Bot DISARMED</b> - scanning only.", parse_mode=ParseMode.HTML)

async def mode_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_authorized(update.effective_chat.id):
        await update.message.reply_text("🚫 Unauthorized.")
        return
    await update.message.reply_text(
        f"⚙️ <b>Select Bot Mode</b>\n\nCurrent mode: <code>{bot_state.mode}</code>",
        reply_markup=mode_menu_keyboard(),
        parse_mode=ParseMode.HTML
    )

async def cancelall_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_authorized(update.effective_chat.id):
        await update.message.reply_text("🚫 Unauthorized.")
        return
        
    await update.message.reply_text("⏳ <b>Cancelling orders...</b>", parse_mode=ParseMode.HTML)
    
    try:
        cancelled_count, updated = await asyncio.to_thread(_do_cancel_all)
        bot_state.open_orders = 0
        await update.message.reply_text(
            f"❌ <b>Cancel Complete.</b>\nAPI Cancelled: {cancelled_count}\nDB Updated: {updated}", 
            parse_mode=ParseMode.HTML
        )
    except Exception as e:
        await update.message.reply_text(f"⚠️ Error cancelling orders: {e}")

async def resolve_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/resolve lists unhedged positions; /resolve <position_id> marks one as handled."""
    if not is_authorized(update.effective_chat.id):
        await update.message.reply_text("🚫 Unauthorized.")
        return
    from backend.models.position import Position

    with SessionLocal() as db:
        if not context.args:
            unhedged = db.query(Position).filter(Position.status == "unhedged").all()
            if not unhedged:
                await update.message.reply_text("✅ No unhedged positions.")
                return
            lines = [f"<code>{p.id}</code> YES {p.size_yes} / NO {p.size_no}" for p in unhedged]
            await update.message.reply_text(
                "🚨 <b>Unhedged positions</b>\n" + "\n".join(lines) +
                "\n\nClose or hedge them on Polymarket, then send <code>/resolve &lt;id&gt;</code>.",
                parse_mode=ParseMode.HTML,
            )
            return
        pos = db.query(Position).filter(Position.id == context.args[0]).first()
        if not pos or pos.status != "unhedged":
            await update.message.reply_text("❌ No unhedged position with that id.")
            return
        pos.status = "closed_manual"
        db.commit()
        create_log(db, "INFO", "telegram", f"Unhedged position {pos.id} marked as handled")
        bot_state.sync_from_db(db)
    await update.message.reply_text(
        f"✅ Position marked as handled. Unhedged exposure left: "
        f"<b>{'yes' if bot_state.unhedged_exposure else 'none'}</b>. Use /arm to resume trading.",
        parse_mode=ParseMode.HTML,
    )


async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    if not is_authorized(update.effective_chat.id):
        await query.edit_message_text("🚫 Unauthorized.")
        return

    data = query.data
    
    if data == 'status':
        await query.edit_message_text(
            get_status_text(),
            reply_markup=main_menu_keyboard(),
            parse_mode=ParseMode.HTML
        )
    elif data == 'start_bot':
        if start_scheduler():
            bot_state.running = True
            await query.edit_message_text(
                "🚀 <b>Bot started successfully.</b>\n\n" + get_status_text(),
                reply_markup=main_menu_keyboard(),
                parse_mode=ParseMode.HTML
            )
            with SessionLocal() as db:
                create_log(db, "INFO", "telegram", "Bot started via Telegram")
        else:
            await query.edit_message_text(
                "❌ <b>Failed to start bot.</b>\n\n" + get_status_text(),
                reply_markup=main_menu_keyboard(),
                parse_mode=ParseMode.HTML
            )
    elif data == 'stop_bot':
        bot_state.running = False
        stop_scheduler()
        await query.edit_message_text(
            "🛑 <b>Bot stopped.</b>\n\n" + get_status_text(),
            reply_markup=main_menu_keyboard(),
            parse_mode=ParseMode.HTML
        )
        with SessionLocal() as db:
            create_log(db, "INFO", "telegram", "Bot stopped via Telegram")
    elif data == 'arm':
        bot_state.armed = True
        await query.edit_message_text(
            "🛡️ <b>Bot ARMED</b>\n\n" + get_status_text(),
            reply_markup=main_menu_keyboard(),
            parse_mode=ParseMode.HTML
        )
    elif data == 'disarm':
        bot_state.armed = False
        await query.edit_message_text(
            "👁️ <b>Bot DISARMED</b>\n\n" + get_status_text(),
            reply_markup=main_menu_keyboard(),
            parse_mode=ParseMode.HTML
        )
    elif data == 'cancel_all':
        await query.edit_message_text("⏳ <b>Cancelling orders...</b>", parse_mode=ParseMode.HTML)
        try:
            cancelled_count, updated = await asyncio.to_thread(_do_cancel_all)
            bot_state.open_orders = 0
            await query.edit_message_text(
                f"❌ <b>Cancel Complete.</b> API Cancelled: {cancelled_count}, DB Updated: {updated}\n\n" + get_status_text(),
                reply_markup=main_menu_keyboard(),
                parse_mode=ParseMode.HTML
            )
        except Exception as e:
            await query.edit_message_text(f"⚠️ Error cancelling orders: {e}")
            
    elif data == 'show_mode_menu':
        await query.edit_message_text(
            f"⚙️ <b>Select Bot Mode</b>\n\nCurrent mode: <code>{bot_state.mode}</code>",
            reply_markup=mode_menu_keyboard(),
            parse_mode=ParseMode.HTML
        )
    elif data == 'show_settings_menu':
        await query.edit_message_text(
            f"🛠️ <b>Settings Dashboard</b>\n\nClick a setting to modify it.",
            reply_markup=settings_menu_keyboard(),
            parse_mode=ParseMode.HTML
        )
    elif data.startswith('edit_setting_'):
        key = data.replace('edit_setting_', '')
        chat_id = update.effective_chat.id
        user_states[chat_id] = {"key": key, "message_id": query.message.message_id}
        await query.edit_message_text(
            f"✍️ <b>Modifying {key}</b>\n\nPlease send the new value in chat as a text message.",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Cancel", callback_data='show_settings_menu')]])
        )

    elif data.startswith('set_mode_'):
        new_mode = data.replace('set_mode_', '')
        bot_state.mode = new_mode
        await query.edit_message_text(
            f"✅ <b>Mode changed to:</b> <code>{bot_state.mode}</code>\n\n" + get_status_text(),
            reply_markup=main_menu_keyboard(),
            parse_mode=ParseMode.HTML
        )
    elif data == 'back_to_main':
        await query.edit_message_text(
            get_status_text(),
            reply_markup=main_menu_keyboard(),
            parse_mode=ParseMode.HTML
        )
            
    elif data.startswith('approve_'):
        opp_id = data.replace('approve_', '')
        
        def _check_opp():
            with SessionLocal() as db:
                opp = get_opportunity(db, opp_id)
                return (opp.status, opp.market_id) if opp else None

        opp_info = await asyncio.to_thread(_check_opp)
        if not opp_info:
            await query.edit_message_text("❌ Opportunity not found.")
            return
            
        status, market_id = opp_info
        if status != "detected":
            await query.edit_message_text(f"⚠️ Opportunity already {status}.")
            return

        if bot_state.armed:
            await execute_and_report(query, opp_id)
        else:
            keyboard = [[InlineKeyboardButton("🛡️ Arm Bot & Execute", callback_data=f"arm_approve_{opp_id}")]]
            reply_markup = InlineKeyboardMarkup(keyboard)
            await query.edit_message_text(
                f"⚠️ <b>Bot Disarmed</b>\n\nL'opportunità per <code>{market_id}</code> è pronta. Vuoi armare il bot ed eseguire?",
                reply_markup=reply_markup,
                parse_mode=ParseMode.HTML
            )

    elif data.startswith('arm_approve_'):
        opp_id = data.replace('arm_approve_', '')
        
        def _check_opp_status():
            with SessionLocal() as db:
                opp = get_opportunity(db, opp_id)
                return opp.status if opp else None
                
        status = await asyncio.to_thread(_check_opp_status)
        if status is None:
            await query.edit_message_text("❌ Opportunity not found.")
            return
            
        if status != "detected":
            await query.edit_message_text(f"⚠️ Opportunity already {status}.")
            return
            
        # Arm the bot
        bot_state.armed = True
        # Execute
        await execute_and_report(query, opp_id)

    elif data.startswith('skip_'):
        opp_id = data.replace('skip_', '')
        def _do_skip():
            with SessionLocal() as db:
                update_status(db, opp_id, "skipped")
                
        await asyncio.to_thread(_do_skip)
        await query.edit_message_text(f"⏩ <b>Opportunity Skipped</b> (ID: <code>{opp_id}</code>)", parse_mode=ParseMode.HTML)


async def handle_text_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    if not is_authorized(chat_id):
        return

    state = user_states.get(chat_id)
    if not state:
        return  # Ignore normal text messages

    key = state["key"]
    value = update.message.text.strip()
    
    # Process the update
    success, result = await asyncio.to_thread(update_bot_setting, key, value)
    
    if success:
        reply_msg = f"✅ <b>Setting {key} updated successfully</b> to <code>{result}</code>."
    else:
        reply_msg = f"❌ <b>Error updating {key}:</b> {result}"
        
    # Send confirmation and show settings menu again
    await update.message.reply_text(
        reply_msg,
        parse_mode=ParseMode.HTML,
        reply_markup=settings_menu_keyboard()
    )
    
    # Clear state
    user_states.pop(chat_id, None)

