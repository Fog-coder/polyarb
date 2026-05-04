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
from backend.models.position import Position
from bot.execution_engine.order_manager import OrderManager
from bot.execution_engine.bundle_executor import BundleExecutor
from tg_bot.auth import is_authorized
from tg_bot.handlers.keyboards import main_menu_keyboard, mode_menu_keyboard, settings_menu_keyboard
from tg_bot.handlers.alerts import send_alert
from backend.core.settings_manager import update_bot_setting

logger = logging.getLogger(__name__)

user_states = {}  # Store setting modification state: {chat_id: {"key": str, "message_id": int}}

def get_status_text():
    bot_state.reset_daily_if_needed()
    status_emoji = "🟢 RUNNING" if bot_state.running else "🔴 STOPPED"
    armed_emoji = "🛡️ ARMED (Execution Enabled)" if bot_state.armed else "👁️ DISARMED (Scan Only)"
    
    text = (
        f"<b>🤖 Arb Bot Dashboard</b>\n\n"
        f"🔌 <b>System:</b> <code>{status_emoji}</code>\n"
        f"⚔️ <b>Mode:</b> <code>{armed_emoji}</code>\n"
        f"📊 <b>Strategy:</b> <code>{bot_state.mode}</code>\n"
        f"📦 <b>Open Orders:</b> <code>{bot_state.open_orders}</code>\n"
        f"🔒 <b>Capital Locked:</b> <code>${bot_state.capital_locked:,.2f}</code>\n"
        f"💰 <b>Daily P&L:</b> <code>{bot_state.daily_pnl:+.2f}</code>\n"
    )
    return text

async def execute_and_report(query, opp_id):
    await query.edit_message_text("⏳ <b>Execution started...</b>", parse_mode=ParseMode.HTML)
    
    def _do_execute():
        try:
            with SessionLocal() as db:
                opp = get_opportunity(db, opp_id)
                if not opp:
                    return None, None

                om = OrderManager.from_settings(settings)
                executor = BundleExecutor(om, leg1_timeout=settings.leg1_timeout_seconds)
                opp_data = {
                    "token_yes_id": opp.token_yes_id,
                    "token_no_id": opp.token_no_id,
                    "yes_ask": opp.best_ask_yes,
                    "no_ask": opp.best_ask_no,
                    "size": settings.trade_size_usdc,
                }
                # This blocking call is now safe because we run _do_execute in a thread
                result = executor.execute_bundle(opp_data)

                # Update DB with orders
                if result.get("leg1"):
                    leg1 = result["leg1"]
                    order1 = Order(
                        id=f"tg_{opp.id}_leg1_{int(datetime.datetime.utcnow().timestamp())}",
                        opportunity_id=opp.id,
                        leg=1,
                        side="BUY_YES",
                        token_id=leg1.get("tokenID"),
                        price=leg1.get("price"),
                        size=leg1.get("size"),
                        status=leg1.get("status", "placed"),
                        order_id=leg1.get("orderID"),
                        placed_at=datetime.datetime.utcnow()
                    )
                    db.add(order1)

                if result.get("leg2"):
                    leg2 = result["leg2"]
                    order2 = Order(
                        id=f"tg_{opp.id}_leg2_{int(datetime.datetime.utcnow().timestamp())}",
                        opportunity_id=opp.id,
                        leg=2,
                        side="BUY_NO",
                        token_id=leg2.get("tokenID"),
                        price=leg2.get("price"),
                        size=leg2.get("size"),
                        status=leg2.get("status", "placed"),
                        order_id=leg2.get("orderID"),
                        placed_at=datetime.datetime.utcnow()
                    )
                    db.add(order2)

                update_status(db, opp.id, "executed")

                # Create a Position record
                pos = Position(
                    id=f"pos_{opp.id}",
                    market_id=opp.market_id,
                    size_yes=float(settings.trade_size_usdc) / opp.best_ask_yes if opp.best_ask_yes else 0,
                    size_no=float(settings.trade_size_usdc) / opp.best_ask_no if opp.best_ask_no else 0,
                    avg_cost=opp.bundle_cost,
                    payout_expected=float(settings.trade_size_usdc) * 2,
                    status="open",
                    created_at=datetime.datetime.utcnow()
                )
                db.add(pos)
                db.commit()

                # Extract basic data to return safely without keeping SQLAlchemy models attached
                return result, {
                    "market_id": opp.market_id,
                    "best_ask_yes": opp.best_ask_yes,
                    "best_ask_no": opp.best_ask_no,
                }
        except Exception as e:
            logger.error("Execution failed for opportunity %s: %s", opp_id, e, exc_info=True)
            # Send alert to admin via Telegram (called from thread, so use run_coroutine_threadsafe)
            import asyncio
            loop = asyncio.get_event_loop()
            asyncio.run_coroutine_threadsafe(
                send_alert(f"❌ Execution failed for opportunity {opp_id}: {str(e)}"),
                loop
            )
            return None, None

    # Run DB + Execution in a background thread to unblock the asyncio event loop
    result_tuple = await asyncio.to_thread(_do_execute)
    if not result_tuple[0]:
        await query.edit_message_text("❌ Opportunity not found in DB anymore.", parse_mode=ParseMode.HTML)
        return

    result, opp_data = result_tuple

    bot_state.open_orders += 2 if result.get("leg2") else 1
    bot_state.capital_locked += float(settings.trade_size_usdc)
    
    leg1 = result.get("leg1", {})
    leg2 = result.get("leg2", {})
    sim_tag = " [SIM]" if settings.simulation else ""

    await query.edit_message_text(
        f"✅ <b>Arbitrage Executed!</b>{sim_tag}\n\n"
        f"📈 <b>Market:</b> <code>{opp_data['market_id']}</code>\n\n"
        f"<b>Leg 1 (YES):</b>\n"
        f"🔹 Price: <code>${float(leg1.get('price', 0) if leg1.get('price') is not None else 0):.3f}</code>\n"
        f"🔹 Size: <code>{leg1.get('size')}</code>\n\n"
        f"<b>Leg 2 (NO):</b>\n"
        f"🔹 Price: <code>${float(leg2.get('price', 0) if leg2.get('price') is not None else 0):.3f}</code>\n"
        f"🔹 Size: <code>{leg2.get('size')}</code>\n\n"
        f"🚀 Status: <b>{result['status']}</b>",
        parse_mode=ParseMode.HTML
    )

def _do_cancel_all() -> tuple[int, int]:
    om = OrderManager.from_settings(settings)
    open_orders = om.get_open_orders()
    cancelled_count = 0
    with SessionLocal() as db:
        for order in open_orders:
            order_id = order.get("orderID") or order.get("id")
            if order_id and om.cancel_order(order_id):
                cancelled_count += 1
                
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

