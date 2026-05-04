from telegram import InlineKeyboardButton, InlineKeyboardMarkup

def main_menu_keyboard():
    keyboard = [
        [
            InlineKeyboardButton("📊 Status", callback_data='status'),
            InlineKeyboardButton("🔄 Refresh", callback_data='status')
        ],
        [
            InlineKeyboardButton("🚀 Start Bot", callback_data='start_bot'),
            InlineKeyboardButton("🛑 Stop Bot", callback_data='stop_bot')
        ],
        [
            InlineKeyboardButton("⚔️ Arm", callback_data='arm'),
            InlineKeyboardButton("🛡️ Disarm", callback_data='disarm')
        ],
        [
            InlineKeyboardButton("❌ Cancel All Orders", callback_data='cancel_all'),
            InlineKeyboardButton("⚙️ Mode", callback_data='show_mode_menu')
        ],
        [
            InlineKeyboardButton("🛠️ Settings", callback_data='show_settings_menu')
        ]
    ]
    return InlineKeyboardMarkup(keyboard)

def settings_menu_keyboard():
    from backend.config import settings
    keyboard = [
        [
            InlineKeyboardButton(f"⏱️ Scan Interval: {settings.scan_interval_seconds}s", callback_data='edit_setting_scan_interval_seconds')
        ],
        [
            InlineKeyboardButton(f"📊 Min Edge Net: {settings.min_edge_net}", callback_data='edit_setting_min_edge_net')
        ],
        [
            InlineKeyboardButton(f"🌐 Max Markets: {settings.max_markets_per_scan}", callback_data='edit_setting_max_markets_per_scan')
        ],
        [
            InlineKeyboardButton(f"💰 Trade Size: {settings.trade_size_usdc}$", callback_data='edit_setting_trade_size_usdc')
        ],
        [
            InlineKeyboardButton("🔙 Back to Main Menu", callback_data='back_to_main')
        ]
    ]
    return InlineKeyboardMarkup(keyboard)

def mode_menu_keyboard():
    keyboard = [
        [
            InlineKeyboardButton("👀 Monitor", callback_data='set_mode_monitor'),
            InlineKeyboardButton("⚙️ Semi-Auto", callback_data='set_mode_semi_auto'),
            InlineKeyboardButton("🤖 Auto", callback_data='set_mode_auto')
        ],
        [
            InlineKeyboardButton("🔙 Back to Main Menu", callback_data='back_to_main')
        ]
    ]
    return InlineKeyboardMarkup(keyboard)
