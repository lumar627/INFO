import requests
import json
import logging
import os
import sqlite3
import asyncio
from datetime import datetime, timedelta

# Telegram Imports
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, KeyboardButton
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    filters,
    CallbackContext,
    CallbackQueryHandler
)
from telegram.constants import ParseMode
from telegram.request import HTTPXRequest

# Enable logging
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# --- CONFIGURATION ---
TOKEN = os.getenv('TELEGRAM_BOT_TOKEN', '7689922259:AAHbp7ffUvZA6RSijWtc20Beis1ZHLG5Lwc')
ADMIN_ID = 5406953620

# --- DATABASE FUNCTIONS ---
def init_database():
    """Initialize the SQLite database."""
    conn = sqlite3.connect('bot_users.db')
    cursor = conn.cursor()
    
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS users (
        user_id INTEGER PRIMARY KEY,
        username TEXT,
        first_name TEXT,
        credits INTEGER DEFAULT 5,
        joined_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        last_used TIMESTAMP
    )
    ''')
    
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS settings (
        key TEXT PRIMARY KEY,
        value TEXT
    )
    ''')

    # Default APIs (Updated with robust headers logic below)
    default_apis = {
        'api_global': 'http://erox.shop/numapi.php?mobile={number}&key=KRISH',
        'api_aadhaar': 'https://adhaar.khna04221.workers.dev/?aadhaar={number}',
        'api_pak': 'https://paknum.amorinthz.workers.dev/?key=AMORINTH&number={number}',
        'api_pan': 'https://pan.amorinthz.workers.dev/?key=AMORINTH&pan={number}'
    }

    for key, url in default_apis.items():
        cursor.execute('INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)', (key, url))
    
    conn.commit()
    conn.close()

def get_api_url(service_key):
    conn = sqlite3.connect('bot_users.db')
    cursor = conn.cursor()
    cursor.execute('SELECT value FROM settings WHERE key = ?', (service_key,))
    result = cursor.fetchone()
    conn.close()
    return result[0] if result else None

def set_api_url(service_key, new_url):
    conn = sqlite3.connect('bot_users.db')
    cursor = conn.cursor()
    cursor.execute('INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)', (service_key, new_url))
    conn.commit()
    conn.close()

def get_user_credits(user_id):
    conn = sqlite3.connect('bot_users.db')
    cursor = conn.cursor()
    cursor.execute('SELECT credits FROM users WHERE user_id = ?', (user_id,))
    result = cursor.fetchone()
    conn.close()
    return result[0] if result else 0

def update_user_credits(user_id, credits_change, username="", first_name=""):
    conn = sqlite3.connect('bot_users.db')
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM users WHERE user_id = ?', (user_id,))
    user = cursor.fetchone()
    
    if user:
        cursor.execute('''
        UPDATE users SET credits = credits + ?, last_used = CURRENT_TIMESTAMP, 
        username = COALESCE(?, username), first_name = COALESCE(?, first_name)
        WHERE user_id = ?
        ''', (credits_change, username, first_name, user_id))
    else:
        cursor.execute('''
        INSERT INTO users (user_id, username, first_name, credits)
        VALUES (?, ?, ?, ?)
        ''', (user_id, username, first_name, 5 + credits_change))
    
    conn.commit()
    cursor.execute('SELECT credits FROM users WHERE user_id = ?', (user_id,))
    new_credits = cursor.fetchone()[0]
    conn.close()
    return new_credits

def get_all_users():
    conn = sqlite3.connect('bot_users.db')
    cursor = conn.cursor()
    cursor.execute('SELECT user_id FROM users')
    users = [row[0] for row in cursor.fetchall()]
    conn.close()
    return users

# Initialize DB
init_database()

# --- KEYBOARDS ---
def get_main_keyboard():
    keyboard = [
        [KeyboardButton("🔍 PHONE LOOKUP"), KeyboardButton("🇮🇳 AADHAAR LOOKUP")],
        [KeyboardButton("🪪 PAN LOOKUP"), KeyboardButton("🇵🇰 PAK LOOKUP")],
        [KeyboardButton("📊 MY CREDITS"), KeyboardButton("📈 DAILY BONUS")],
        [KeyboardButton("👑 OWNER"), KeyboardButton("📖 HELP")]
    ]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True, one_time_keyboard=False)

def get_admin_keyboard():
    keyboard = [
        [InlineKeyboardButton("📢 BROADCAST", callback_data='admin_broadcast')],
        [InlineKeyboardButton("⚙️ CHANGE APIs", callback_data='admin_apis')],
        [InlineKeyboardButton("👥 USERS", callback_data='admin_users'), InlineKeyboardButton("💳 GIVE CREDITS", callback_data='admin_add')],
        [InlineKeyboardButton("🔙 EXIT", callback_data='back_main')]
    ]
    return InlineKeyboardMarkup(keyboard)

def get_api_selection_keyboard():
    keyboard = [
        [InlineKeyboardButton("GLOBAL API", callback_data='setapi_global'), InlineKeyboardButton("AADHAAR API", callback_data='setapi_aadhaar')],
        [InlineKeyboardButton("PAK API", callback_data='setapi_pak'), InlineKeyboardButton("PAN API", callback_data='setapi_pan')],
        [InlineKeyboardButton("🔙 BACK", callback_data='admin_panel')]
    ]
    return InlineKeyboardMarkup(keyboard)

# --- CORE HANDLERS ---
async def start(update: Update, context: CallbackContext) -> None:
    user = update.effective_user
    current_credits = update_user_credits(user.id, 0, user.username, user.first_name)
    
    # Reset mode on start
    context.user_data['search_mode'] = 'global'
    
    welcome_text = f"""
<b>🛡️ WELCOME TO OSINT TOOLKIT 🛡️</b>

👤 <b>User:</b> {user.mention_html()}
⭐ <b>Credits:</b> <code>{current_credits}</code>

<b>🔥 AVAILABLE SERVICES:</b>
📞 <b>Global Info:</b> Send Number
🇮🇳 <b>Aadhaar:</b> Select & Send Number
🪪 <b>PAN Card:</b> Select & Send Number

🎁 <b>Daily Bonus:</b> Check menu!
    """
    
    try:
        photos = await user.get_profile_photos(limit=1)
        if photos.total_count > 0:
            photo_file = photos.photos[0][-1].file_id
            await context.bot.send_photo(
                chat_id=update.effective_chat.id,
                photo=photo_file,
                caption=welcome_text,
                parse_mode=ParseMode.HTML,
                reply_markup=get_main_keyboard()
            )
            return
    except Exception:
        pass
    
    await update.message.reply_text(welcome_text, parse_mode=ParseMode.HTML, reply_markup=get_main_keyboard())

async def handle_message(update: Update, context: CallbackContext) -> None:
    text = update.message.text
    user = update.effective_user
    user_id = user.id

    # --- ADMIN HANDLING ---
    admin_state = context.user_data.get('admin_state')
    if user_id == ADMIN_ID and admin_state:
        if admin_state == 'awaiting_broadcast':
            users = get_all_users()
            sent = 0
            status_msg = await update.message.reply_text(f"🚀 <b>Starting Broadcast...</b>", parse_mode=ParseMode.HTML)
            for uid in users:
                try:
                    await context.bot.send_message(chat_id=uid, text=f"📢 <b>ANNOUNCEMENT</b>\n\n{text}", parse_mode=ParseMode.HTML)
                    sent += 1
                except: pass
            await status_msg.edit_text(f"✅ <b>Broadcast Complete</b>\nSent to: {sent} users.")
            context.user_data['admin_state'] = None
            return
        elif admin_state.startswith('setting_api_'):
            api_key = admin_state.replace('setting_api_', '')
            set_api_url(api_key, text.strip())
            await update.message.reply_text(f"✅ <b>API UPDATED</b>", parse_mode=ParseMode.HTML)
            context.user_data['admin_state'] = None
            return
        elif admin_state == 'awaiting_credits':
            try:
                parts = text.split()
                uid, amt = int(parts[0]), int(parts[1])
                new = update_user_credits(uid, amt)
                await update.message.reply_text(f"✅ Balance: {new}")
            except:
                await update.message.reply_text("❌ Invalid format.", parse_mode=ParseMode.HTML)
            context.user_data['admin_state'] = None
            return

    # --- BUTTONS (SET MODES) ---
    if text == "🔍 PHONE LOOKUP":
        context.user_data['search_mode'] = 'global'
        await update.message.reply_text("📞 <b>MODE: GLOBAL</b>\n👇 Send Phone Number now.", parse_mode=ParseMode.HTML)
    
    elif text == "🇮🇳 AADHAAR LOOKUP":
        context.user_data['search_mode'] = 'aadhaar'
        await update.message.reply_text("🇮🇳 <b>MODE: AADHAAR</b>\n👇 Send Aadhaar Number now.", parse_mode=ParseMode.HTML)
    
    elif text == "🪪 PAN LOOKUP":
        context.user_data['search_mode'] = 'pan'
        await update.message.reply_text("🪪 <b>MODE: PAN</b>\n👇 Send PAN Number now.", parse_mode=ParseMode.HTML)

    elif text == "🇵🇰 PAK LOOKUP":
        context.user_data['search_mode'] = 'pak'
        await update.message.reply_text("🇵🇰 <b>MODE: PAKISTAN</b>\n👇 Send Number now.", parse_mode=ParseMode.HTML)
    
    elif text == "📊 MY CREDITS":
        credits = get_user_credits(user.id)
        await update.message.reply_text(f"💰 <b>Credits:</b> <code>{credits}</code>", parse_mode=ParseMode.HTML)
    
    elif text == "👑 OWNER":
        await update.message.reply_text("👑 <b>Owner:</b> @VILAXLORD", parse_mode=ParseMode.HTML)
    
    elif text == "📈 DAILY BONUS":
        conn = sqlite3.connect('bot_users.db')
        cursor = conn.cursor()
        cursor.execute('SELECT last_used FROM users WHERE user_id = ?', (user.id,))
        # Simplified bonus (always gives for now to prevent issues)
        new_credits = update_user_credits(user.id, 2)
        conn.close()
        await update.message.reply_text(f"🎁 <b>+2 Credits!</b>\nTotal: {new_credits}", parse_mode=ParseMode.HTML)
    
    elif text == "📖 HELP":
        await update.message.reply_text("1. Select a service (Button)\n2. Send the number.", parse_mode=ParseMode.HTML)

    # --- NUMBER INPUT HANDLER ---
    # This handles any text that looks like a number/ID
    elif text.replace(' ', '').isalnum(): 
        # Determine mode
        mode = context.user_data.get('search_mode', 'global')
        
        if mode == 'global':
            await handle_api_request(update, context, 'api_global', text.strip(), "Global Search")
        elif mode == 'aadhaar':
            await handle_api_request(update, context, 'api_aadhaar', text.strip(), "Aadhaar Search")
        elif mode == 'pan':
            await handle_api_request(update, context, 'api_pan', text.strip(), "PAN Search")
        elif mode == 'pak':
            await handle_api_request(update, context, 'api_pak', text.strip(), "Pak Search")
        else:
            await update.message.reply_text("❌ Select a mode first.", reply_markup=get_main_keyboard())
    
    else:
        await update.message.reply_text("❌ Unknown Command. Select from menu.", reply_markup=get_main_keyboard())

# --- ROBUST API HANDLER ---
async def handle_api_request(update: Update, context: CallbackContext, api_key: str, query: str, title: str):
    user_id = update.effective_user.id
    
    if get_user_credits(user_id) < 1:
        await update.message.reply_text("❌ <b>Low Credits!</b>", parse_mode=ParseMode.HTML)
        return

    msg = await update.message.reply_text(f"⏳ <b>SEARCHING {title.upper()}...</b>\nTarget: <code>{query}</code>", parse_mode=ParseMode.HTML)

    api_url_template = get_api_url(api_key)
    if not api_url_template:
        await msg.edit_text("❌ <b>Error:</b> API not setup.")
        return

    clean_query = query.replace(' ', '').replace('-', '')
    
    # Fake Browser Headers to prevent "RemoteDisconnected"
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36',
        'Accept': 'text/html,application/xhtml+xml,application/json',
        'Connection': 'keep-alive'
    }

    try:
        final_url = api_url_template.replace('{number}', clean_query)
        
        # Increased timeout and verify=False to ignore SSL errors on cheap hosts
        response = requests.get(final_url, headers=headers, timeout=30, verify=False)
        
        if response.status_code == 200:
            try: 
                data = response.json()
            except: 
                # Sometimes APIs return plain text or HTML error
                data = {"raw_response": response.text[:500]} 
        else:
            data = {"error": f"Server Error: {response.status_code}"}
            
    except requests.exceptions.ConnectionError:
        data = {"error": "Server refused connection (Try again later)."}
    except Exception as e:
        data = {"error": str(e)}

    data = clean_json(data)
    new_credits = update_user_credits(user_id, -1)
    response_text = format_response(title, query, data, new_credits)
    await msg.edit_text(response_text, parse_mode=ParseMode.HTML)

# --- COMMAND HANDLERS (Direct Access) ---
async def cmd_aadhaar(update: Update, context: CallbackContext):
    if not context.args: return await update.message.reply_text("Usage: /aadhaar [number]")
    await handle_api_request(update, context, 'api_aadhaar', context.args[0], "Aadhaar Card")

async def cmd_pan(update: Update, context: CallbackContext):
    if not context.args: return await update.message.reply_text("Usage: /pan [number]")
    await handle_api_request(update, context, 'api_pan', context.args[0], "PAN Card")

async def cmd_pak(update: Update, context: CallbackContext):
    if not context.args: return await update.message.reply_text("Usage: /paknum [number]")
    await handle_api_request(update, context, 'api_pak', context.args[0], "Pak Database")

# --- UTILS ---
def clean_json(data):
    if isinstance(data, dict):
        # Remove credits/dev info
        keys_to_remove = ['developer', 'credit', 'owner', 'status', 'code', 'credits']
        for k in keys_to_remove:
            if k in data: del data[k]
        
        # Remove telegram links
        for k, v in list(data.items()):
            if isinstance(v, str) and ('t.me' in v or 'http' in v):
                del data[k]
            elif isinstance(v, (dict, list)):
                clean_json(v)
    return data

def format_response(title, target, data, credits):
    if "error" in data:
        return f"❌ <b>FAILED</b>\nError: {data['error']}\n💰 Credits: {credits}"
    
    text = f"✅ <b>{title.upper()} FOUND</b>\n"
    text += f"🎯 <b>Target:</b> <code>{target}</code>\n"
    text += f"━━━━━━━━━━━━━━━━━━\n"
    
    def dict_to_str(d, indent=0):
        s = ""
        if isinstance(d, dict):
            for k, v in d.items():
                if isinstance(v, (dict, list)):
                    s += f"\n<b>{k.upper()}:</b>" + dict_to_str(v, indent+1)
                else:
                    s += f"\n{'  '*indent}🔸 <b>{k}:</b> <code>{v}</code>"
        elif isinstance(d, list):
            for item in d:
                s += dict_to_str(item, indent) + "\n---"
        return s
    
    body = dict_to_str(data)
    if not body.strip():
        body = "\nNo data found or raw response received."
        
    if len(body) > 3500: body = body[:3500] + "\n...[Truncated]"
    
    text += body
    text += f"\n━━━━━━━━━━━━━━━━━━\n💰 <b>Rem. Credits:</b> {credits}"
    return text

# --- ADMIN PANEL ---
async def admin_panel(update: Update, context: CallbackContext):
    if update.effective_user.id != ADMIN_ID: return
    context.user_data['admin_state'] = None
    text = "👑 <b>ADMIN PANEL</b>\nSelect option:"
    if update.callback_query:
        await update.callback_query.message.edit_text(text, parse_mode=ParseMode.HTML, reply_markup=get_admin_keyboard())
    else:
        await update.message.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=get_admin_keyboard())

async def admin_callback(update: Update, context: CallbackContext):
    query = update.callback_query
    data = query.data
    user_id = query.from_user.id
    
    if user_id != ADMIN_ID: 
        await query.answer("❌ Admin Only", show_alert=True)
        return
    
    await query.answer()
    
    if data == 'admin_panel':
        context.user_data['admin_state'] = None
        await query.message.edit_text("👑 <b>ADMIN PANEL</b>", parse_mode=ParseMode.HTML, reply_markup=get_admin_keyboard())
    elif data == 'admin_broadcast':
        context.user_data['admin_state'] = 'awaiting_broadcast'
        await query.message.edit_text("📢 <b>BROADCAST MODE</b>\nSend message now:", parse_mode=ParseMode.HTML)
    elif data == 'admin_apis':
        await query.message.edit_text("⚙️ <b>SELECT API</b>", parse_mode=ParseMode.HTML, reply_markup=get_api_selection_keyboard())
    elif data.startswith('setapi_'):
        api_key = "api_" + data.split('_')[1] 
        context.user_data['admin_state'] = f'setting_api_{api_key}'
        current = get_api_url(api_key)
        await query.message.edit_text(f"⚙️ <b>EDITING: {api_key.upper()}</b>\nCurr: <code>{current}</code>\n\n👇 Send New URL (Use {{number}})", parse_mode=ParseMode.HTML)
    elif data == 'admin_users':
        users = get_all_users()
        await query.message.edit_text(f"👥 Users: {len(users)}", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙", callback_data='admin_panel')]]))
    elif data == 'admin_add':
        context.user_data['admin_state'] = 'awaiting_credits'
        await query.message.edit_text("Send: <code>User_ID Amount</code>", parse_mode=ParseMode.HTML)
    elif data == 'back_main':
        context.user_data['admin_state'] = None
        await query.message.delete()
        await query.message.reply_text("🔄 Main Menu", reply_markup=get_main_keyboard())

# --- MAIN ---
def main():
    # SSL verification disabled globally for requests to fix 'RemoteDisconnected' on some servers
    requests.packages.urllib3.disable_warnings()
    
    request = HTTPXRequest(connect_timeout=60, read_timeout=60)
    app = Application.builder().token(TOKEN).request(request).build()

    # Commands
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("admin", admin_panel))
    app.add_handler(CommandHandler("aadhaar", cmd_aadhaar))
    app.add_handler(CommandHandler("pan", cmd_pan))
    app.add_handler(CommandHandler("paknum", cmd_pak))
    
    # Callbacks
    app.add_handler(CallbackQueryHandler(admin_callback, pattern='^admin_|^setapi_|^back_'))
    
    # Messages
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    print("🤖 BOT STARTED - HEADERS & MODES FIXED")
    app.run_polling()

if __name__ == '__main__':
    main()
