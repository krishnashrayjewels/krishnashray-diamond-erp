import os
import sys
import re
import json
import sqlite3
from datetime import datetime, timedelta
from dotenv import load_dotenv
import telebot
import google.generativeai as genai

ERP_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.append(ERP_DIR)
# Try local or parent .env
env_local = os.path.join(ERP_DIR, ".env")
env_parent = os.path.join(os.path.dirname(ERP_DIR), ".env")
if os.path.exists(env_local):
    load_dotenv(env_local)
elif os.path.exists(env_parent):
    load_dotenv(env_parent)
else:
    load_dotenv()

from database import get_db, log_audit, init_db, DB_FILE
DB_PATH = DB_FILE

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

if not TELEGRAM_BOT_TOKEN:
    print("Error: TELEGRAM_BOT_TOKEN not found in .env")
    sys.exit(1)

genai.configure(api_key=GEMINI_API_KEY)
ai_model = genai.GenerativeModel("gemini-2.5-flash")

bot = telebot.TeleBot(TELEGRAM_BOT_TOKEN)

TEMP_DIR = os.path.join(ERP_DIR, "temp_media")
os.makedirs(TEMP_DIR, exist_ok=True)

# State storage for two-step verification of photos / handwritten slips
PENDING_CONFIRMATIONS = {}  # chat_id -> dict
# Multi-turn memory for partial entries waiting for missing fields (e.g. missing bhav, carats)
PENDING_PARTIAL_ENTRIES = {}  # chat_id -> dict

def parse_diamond_rate_and_discount(text: str):
    """
    Parses diamond market rate expressions like:
    - 26850(-9) or 26850(9) -> rate: 26850, disc: -9% -> eff: 24433.5
    - 26850 (-9%) or 26850 - 9% -> rate: 26850, disc: -9% -> eff: 24433.5
    - 26850(+2) -> rate: 26850, disc: +2% -> eff: 27387
    - 26850 or Bhav 26850 -> rate: 26850, disc: 0% -> eff: 26850
    """
    raw_text = str(text or "")
    # Pattern 1: 26850(-9) or 26850(9) or 26850 (+2) or Bhav 26850(-9)
    m = re.search(r'(\d+(?:\.\d+)?)\s*\(\s*([+-]?\d+(?:\.\d+)?)\s*%?\s*\)', raw_text)
    if m:
        base_rate = float(m.group(1))
        disc_val = float(m.group(2))
        if '+' not in m.group(0):
            disc_pct = -abs(disc_val)
        else:
            disc_pct = abs(disc_val)
        eff_rate = round(base_rate * (1.0 + disc_pct / 100.0), 2)
        return base_rate, disc_pct, eff_rate

    # Pattern 2: 26850 - 9% or 26850 less 9%
    m2 = re.search(r'(\d+(?:\.\d+)?)\s*(?:-|less|minus|\s-\s)\s*(\d+(?:\.\d+)?)\s*(?:%|taka)?', raw_text, re.IGNORECASE)
    if m2:
        base_rate = float(m2.group(1))
        disc_val = float(m2.group(2))
        if 0 < disc_val <= 50:
            disc_pct = -abs(disc_val)
            eff_rate = round(base_rate * (1.0 + disc_pct / 100.0), 2)
            return base_rate, disc_pct, eff_rate

    # Pattern 3: Simple plain rate e.g. "Bhav 26850" or "26850"
    m3 = re.search(r'(?:bhav|rate|ભાવ)?\s*(\d{4,6}(?:\.\d+)?)', raw_text, re.IGNORECASE)
    if m3:
        base_rate = float(m3.group(1))
        return base_rate, 0.0, base_rate

    return None, 0.0, None

def save_pending_entry(chat_id: int, data: dict):
    PENDING_PARTIAL_ENTRIES[chat_id] = data
    try:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("CREATE TABLE IF NOT EXISTS pending_sessions (chat_id INTEGER PRIMARY KEY, data_json TEXT, updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)")
        cursor.execute("INSERT OR REPLACE INTO pending_sessions (chat_id, data_json, updated_at) VALUES (?, ?, CURRENT_TIMESTAMP)", (chat_id, json.dumps(data, ensure_ascii=False)))
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"save_pending_entry notice: {e}")

def get_pending_entry(chat_id: int) -> dict:
    if chat_id in PENDING_PARTIAL_ENTRIES:
        return PENDING_PARTIAL_ENTRIES[chat_id]
    try:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("CREATE TABLE IF NOT EXISTS pending_sessions (chat_id INTEGER PRIMARY KEY, data_json TEXT, updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)")
        cursor.execute("SELECT data_json FROM pending_sessions WHERE chat_id = ?", (chat_id,))
        row = cursor.fetchone()
        conn.close()
        if row and row[0]:
            data = json.loads(row[0])
            PENDING_PARTIAL_ENTRIES[chat_id] = data
            return data
    except Exception as e:
        print(f"get_pending_entry notice: {e}")
    return None

def clear_pending_entry(chat_id: int):
    if chat_id in PENDING_PARTIAL_ENTRIES:
        del PENDING_PARTIAL_ENTRIES[chat_id]
    try:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("DELETE FROM pending_sessions WHERE chat_id = ?", (chat_id,))
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"clear_pending_entry notice: {e}")

# --- ROLE-BASED ACCESS CONTROL (RBAC) & MULTI-USER IDENTIFICATION ---
def init_telegram_users_table():
    try:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS telegram_users (
                chat_id INTEGER PRIMARY KEY,
                user_id INTEGER,
                username TEXT,
                full_name TEXT,
                role TEXT NOT NULL DEFAULT 'admin',
                linked_pin TEXT,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"init_telegram_users_table note: {e}")

init_telegram_users_table()

def get_user_session(msg):
    chat_id = msg.chat.id
    user = msg.from_user
    tg_name = user.first_name or ""
    if user.last_name:
        tg_name += f" {user.last_name}"
    tg_name = tg_name.strip() or user.username or "Telegram User"

    try:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("SELECT full_name, role, linked_pin FROM telegram_users WHERE chat_id = ?", (chat_id,))
        row = cursor.fetchone()
        conn.close()
    except Exception:
        row = None

    if row:
        return {
            "chat_id": chat_id,
            "full_name": row["full_name"],
            "role": row["role"],
            "linked_pin": row["linked_pin"],
            "is_admin": (row["role"] == "admin")
        }

    # Auto-detection by Telegram username or name
    lower_check = f"{tg_name} {user.username or ''}".lower()
    if "shailesh" in lower_check:
        return {
            "chat_id": chat_id,
            "full_name": "Shailesh Bhai (Manager)",
            "role": "manager",
            "linked_pin": "1234",
            "is_admin": False
        }

    # Default to Kamlesh Dobariya (Owner / Admin)
    return {
        "chat_id": chat_id,
        "full_name": "Kamlesh Dobariya (Owner)",
        "role": "admin",
        "linked_pin": "7777",
        "is_admin": True
    }

def get_current_user_name(msg) -> str:
    return get_user_session(msg)["full_name"]

def require_admin(message, session=None) -> bool:
    if not session:
        session = get_user_session(message)
    if not session["is_admin"]:
        bot.reply_to(message, 
            "⚠️ *સિસ્ટમ નિયમ (System & Audit Rule):*\n\n"
            "ઓડિટ અને હિસાબ સુરક્ષા માટે આ સિસ્ટમમાંથી કોઈપણ એન્ટ્રી ડિલીટ (કાઢી) શકાતી નથી, માત્ર તેમાં સુધારો (Edit / Correction) જ થઈ શકે છે.\n\n"
            "જો કોઈ એન્ટ્રીમાં રકમ, વજન કે ભાવમાં ભૂલ થઈ હોય તો તેમાં સુધારો કરી લેવો.",
            parse_mode="Markdown"
        )
        return False
    return True

# --- COMMAND: /login, /role, /whoami, /shailesh, /kamlesh ---
@bot.message_handler(commands=['login', 'role', 'whoami', 'user', 'shailesh', 'kamlesh'])
def handle_user_auth(message):
    chat_id = message.chat.id
    raw_cmd = message.text.strip().split()[0].lower()
    parts = message.text.strip().split()
    pin = parts[1].strip() if len(parts) > 1 else ""

    if raw_cmd in ["/shailesh", "shailesh"]:
        pin = "1234"
    elif raw_cmd in ["/kamlesh", "kamlesh"]:
        pin = "7777"

    conn = get_db()
    cursor = conn.cursor()

    if pin == "1234":
        full_name = "Shailesh Bhai (Manager)"
        role = "manager"
        cursor.execute("""
            INSERT INTO telegram_users (chat_id, user_id, username, full_name, role, linked_pin, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(chat_id) DO UPDATE SET full_name=excluded.full_name, role=excluded.role, linked_pin=excluded.linked_pin, updated_at=CURRENT_TIMESTAMP
        """, (chat_id, message.from_user.id, message.from_user.username or "", full_name, role, pin))
        conn.commit()
        conn.close()
        reply = (
            "🏭 *સ્વાગત છે શૈલેષભાઈ (Factory Manager)!*\n\n"
            "✅ તમારું Telegram એકાઉન્ટ *Manager* તરીકે સફળતાપૂર્વક લિંક થઈ ગયું છે.\n\n"
            "🔹 *તમે શું કરી શકશો:*\n"
            "• રફ લોટ ખરીદીની એન્ટ્રી (દા.ત. `lot 115 rough 100 ct 2500 bhav 50 chhadti`)\n"
            "• કારીગર દૈનિક કામ & મજૂરી (દા.ત. `rameshbhai taliya 500 pcs 8 bhav`)\n"
            "• ફેક્ટરી ખર્ચ & બિલ (દા.ત. `galaxy bill 12000 navsari safe`)\n"
            "• રફની ચિઠ્ઠી / સ્લિપનો ફોટો મોકલીને સીધી એન્ટ્રી\n"
            "• સ્ટોક & હિસાબ જોવા માટે `/stock`, `/daily`, `/hisab`\n\n"
            "🔒 *સુરક્ષા નિયમ (Data Safety):*\n"
            "ઓડિટ અને હિસાબ સુરક્ષા માટે આ સિસ્ટમમાંથી કોઈપણ એન્ટ્રી ડિલીટ થતી નથી, માત્ર જરૂર મુજબ તેમાં સુધારો (Edit / Correction) જ થઈ શકે છે."
        )
        bot.reply_to(message, reply, parse_mode="Markdown")
        return

    elif pin == "7777":
        full_name = "Kamlesh Dobariya (Owner)"
        role = "admin"
        cursor.execute("""
            INSERT INTO telegram_users (chat_id, user_id, username, full_name, role, linked_pin, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(chat_id) DO UPDATE SET full_name=excluded.full_name, role=excluded.role, linked_pin=excluded.linked_pin, updated_at=CURRENT_TIMESTAMP
        """, (chat_id, message.from_user.id, message.from_user.username or "", full_name, role, pin))
        conn.commit()
        conn.close()
        reply = (
            "👑 *સ્વાગત છે કમલેશભાઈ (Owner / Admin)!*\n\n"
            "✅ તમારું Telegram એકાઉન્ટ *Admin / Owner* તરીકે સફળતાપૂર્વક લિંક થઈ ગયું છે.\n\n"
            "🔹 *તમારી પાસે તમામ અધિકારો છે:*\n"
            "• નવી રફ ખરીદી, પોલિશ વેચાણ, જાંગડ મેમો\n"
            "• કારીગર મજૂરી, ઉઘરાણી & તમામ ખાતાવહી\n"
            "• 🗑️ *જરૂર પડે ત્યારે કોઈપણ એન્ટ્રી સરળ ભાષામાં ડિલીટ કરવાની સંપૂર્ણ સત્તા!*"
        )
        bot.reply_to(message, reply, parse_mode="Markdown")
        return

    conn.close()

    # If no pin provided or unrecognized pin, show current status
    sess = get_user_session(message)
    status_msg = (
        f"👤 *વર્તમાન Telegram એકાઉન્ટ:* {sess['full_name']}\n"
        f"🔑 *રોલ (Role):* {sess['role'].upper()}\n\n"
        f"📱 *એકાઉન્ટ બદલવા અથવા લોગિન કરવા:*\n"
        f"• શૈલેષભાઈ (મેનેજર): લખો `/login 1234`\n"
        f"• કમલેશભાઈ (ઓનર): લખો `/login 7777`"
    )
    bot.reply_to(message, status_msg, parse_mode="Markdown")

# --- COMMAND: /start ---
@bot.message_handler(commands=['start', 'help'])
def send_welcome(message):
    sess = get_user_session(message)
    user_name = sess["full_name"]
    role_badge = "👑 ઓનર" if sess["is_admin"] else "🏭 ફેક્ટરી મેનેજર"
    
    reply = f"""🙏 *Jai Shree Krishna {user_name}!*

*KRISHNASHRAY JEWELS - DIAMOND ERP* 💎
_({role_badge} તરીકે લાઈવ જોડાયેલા છો)_

🔑 *આપનો રોલ:*
• ઓળખ: *{user_name}*
• હોદ્દો: *{role_badge}*
_(એકાઉન્ટ બદલવા: `/login 7777` અથવા `/login 1234`)_

📌 *સરળ કમાન્ડ્સ (હિસાબ ચેક કરવા):*
• `/daily` - દૈનિક સમરી (આજના પાકતા બિલ, રફ પેમેન્ટ & મેમો)
• `/memo` - બજારમાં જાંગડ/મેમો પર આપેલા હીરાનું લિસ્ટ
• `/stock` - હાજર સિલક સ્ટોક
• `/ugharani` - બાકી ઉઘરાણી લિસ્ટ
• `/hisab` - કુલ નાણાકીય સ્થિતિ (Safe Cash & સિલક)
• `/whoami` - આપનું એકાઉન્ટ અને રોલ સ્ટેટસ

📸 *ચિઠ્ઠી / સ્લિપ નો ફોટો:*
• રફની ચિઠ્ઠી કે બિલનો ફોટો પાડીને અહીં મોકલો.
• બોટ પહેલા વિગત વાંચીને તમારી સામે મૂકશે અને **હા / Confirm** માંગશે!

💬 *ડાયરેક્ટ લખીને એન્ટ્રી (લખો એટલે સીધી એન્ટ્રી):*
• `lot 115 rough 100 ct 2500 bhav 50 chhadti`
• `shailesh ne 100000 apya lot 2 surat safe`
• `ankitbhai pase thi 150000 avya surat safe`
• `rameshbhai taliya 500 pcs 8 bhav`
• `galaxy bill 12000 navsari safe`
• `dineshbhai pagar 25000 navsari safe`
"""
    bot.reply_to(message, reply, parse_mode="Markdown")

# --- COMMAND: /daily (DAILY BRIEFING) ---
@bot.message_handler(commands=['daily', 'today'])
def send_daily_briefing(message):
    conn = get_db()
    cursor = conn.cursor()
    today = datetime.now().strftime("%Y-%m-%d")
    
    # 1. Due Today & Overdue Collections
    cursor.execute("SELECT customer_party, balance_amount, grand_total, due_date FROM sales_records WHERE (balance_amount > 0.01 OR balance_amount IS NULL) AND due_date = ?", (today,))
    due_today_rows = cursor.fetchall()
    total_due_today = sum(r["balance_amount"] if r["balance_amount"] is not None else r["grand_total"] for r in due_today_rows)
    
    cursor.execute("SELECT customer_party, balance_amount, grand_total, due_date FROM sales_records WHERE (balance_amount > 0.01 OR balance_amount IS NULL) AND due_date < ? ORDER BY due_date ASC", (today,))
    overdue_rows = cursor.fetchall()
    total_overdue = sum(r["balance_amount"] if r["balance_amount"] is not None else r["grand_total"] for r in overdue_rows)
    
    # 2. Upcoming Payables (Rough & Labour)
    cursor.execute("SELECT party_name, balance_amount, due_date FROM rough_lots WHERE balance_amount > 0.01 AND due_date <= date(?, '+7 days')", (today,))
    payables_due = cursor.fetchall()
    total_rough_due = sum(r["balance_amount"] for r in payables_due)
    
    cursor.execute('''
    SELECT 
        COALESCE(SUM(CASE WHEN actual_total_labour > 0 THEN actual_total_labour ELSE est_total_labour END), 0) as earned,
        (SELECT COALESCE(SUM(amount), 0) FROM labour_payments) as paid
    FROM rough_lots
    ''')
    labour_row = cursor.fetchone()
    pending_labour = max(0.0, round(labour_row["earned"] - labour_row["paid"], 2))
    
    # 3. Goods on Memo / Jangad
    cursor.execute("SELECT party_name, pcs, carats, total_val FROM jangad_memo WHERE status = 'out_on_memo'")
    memo_rows = cursor.fetchall()
    memo_pcs = sum(m["pcs"] for m in memo_rows)
    memo_cts = round(sum(m["carats"] for m in memo_rows), 2)
    memo_val = round(sum(m["total_val"] for m in memo_rows), 2)
    
    conn.close()
    
    text = f"""📊 *DAILY EXECUTIVE BRIEFING ({datetime.now().strftime('%d %b %Y')}):*

📥 *1. COLLECTIONS (RECEIVABLES):*
• Due for collection today: *₹{total_due_today:,.2f}* ({len(due_today_rows)} parties)
• Past Due / Overdue: *₹{total_overdue:,.2f}* ({len(overdue_rows)} parties)

📤 *2. UPCOMING PAYABLES:*
• Rough Suppliers (Next 7 Days): *₹{total_rough_due:,.2f}*
• Factory Labour Payable: *₹{pending_labour:,.2f}*

💎 *3. GOODS OUT ON MEMO (JANGAD):*
• Parcels in Market: *{len(memo_rows)} Parcels*
• Total: *{memo_pcs:,} Pcs ({memo_cts:.2f} ct)*
• Estimated Value: *₹{memo_val:,.2f}*
"""
    tunnel_file = os.path.join(os.path.dirname(__file__), "live_tunnel_url.txt")
    if os.path.exists(tunnel_file):
        try:
            with open(tunnel_file, "r", encoding="utf-8") as f:
                t_url = f.read().strip()
                if t_url:
                    text += f"\n🌐 *Live Mobile Web Link:* {t_url}\n_(Login with your PIN 7777 / 1234 / 2345 / 9999)_"
        except Exception:
            pass

    bot.reply_to(message, text, parse_mode="Markdown")

# --- COMMAND: /hisab ---
@bot.message_handler(commands=['hisab'])
def send_hisab_summary(message):
    conn = get_db()
    cursor = conn.cursor()
    
    cursor.execute("SELECT COALESCE(SUM(total_rough_amount), 0) as pur FROM rough_lots")
    total_pur = cursor.fetchone()["pur"]
    cursor.execute("SELECT COALESCE(SUM(amount), 0) as pd FROM party_payments WHERE payment_type = 'paid' AND party_type = 'rough_seller'")
    paid_seller = cursor.fetchone()["pd"]
    pending_rough = max(0.0, round(total_pur - paid_seller, 2))
    
    cursor.execute("SELECT COALESCE(SUM(CASE WHEN actual_total_labour > 0 THEN actual_total_labour ELSE est_total_labour END), 0) as earned FROM rough_lots")
    total_labour = cursor.fetchone()["earned"]
    cursor.execute("SELECT COALESCE(SUM(amount), 0) as pd FROM labour_payments")
    paid_labour = cursor.fetchone()["pd"]
    pending_labour = max(0.0, round(total_labour - paid_labour, 2))
    
    cursor.execute("SELECT COALESCE(SUM(COALESCE(grand_total, total_amount)), 0) as sal FROM sales_records")
    total_sales = cursor.fetchone()["sal"]
    cursor.execute("SELECT COALESCE(SUM(amount), 0) as rc FROM party_payments WHERE payment_type = 'received' AND party_type = 'polish_buyer'")
    received = cursor.fetchone()["rc"]
    pending_ugharani = max(0.0, round(total_sales - received, 2))
    
    cursor.execute("SELECT COALESCE(SUM(remaining_pcs), 0) as pcs, COALESCE(SUM(remaining_carat), 0) as cts, COALESCE(SUM(remaining_pcs * (rough_cost_share + labour_cost_per_pc)), 0) as val FROM kv_inventory WHERE remaining_pcs > 0 AND status = 'in_stock'")
    stock = cursor.fetchone()
    
    cursor.execute("SELECT COALESCE(SUM(amount), 0) as aavak FROM rojmel WHERE type IN ('aavak', 'uchhina_lidha')")
    aavak = cursor.fetchone()["aavak"]
    cursor.execute("SELECT COALESCE(SUM(amount), 0) as javak FROM rojmel WHERE type IN ('javak', 'kharcho', 'upad', 'uchhina_aapya')")
    javak = cursor.fetchone()["javak"]
    cash = round(aavak - javak, 2)
    
    conn.close()
    
    text = f"""📊 *FINANCIAL SUMMARY OVERVIEW:*

🔸 *Rough Suppliers Due:* ₹{pending_rough:,.2f}
🔸 *Factory Labour Due:* ₹{pending_labour:,.2f}
🔸 *Customer Receivables:* ₹{pending_ugharani:,.2f}

💎 *Stock in Hand:* {stock['pcs']:,} Pcs ({stock['cts']:.2f} ct)
💰 *Stock Cost Valuation:* ₹{stock['val']:,.2f}
💵 *Cash in Hand:* ₹{cash:,.2f}
"""
    bot.reply_to(message, text, parse_mode="Markdown")

# --- COMMAND: /overdue ---
@bot.message_handler(commands=['overdue'])
def send_overdue_list(message):
    conn = get_db()
    cursor = conn.cursor()
    today = datetime.now().strftime("%Y-%m-%d")
    cursor.execute("SELECT invoice_no, customer_party, due_date, balance_amount, grand_total, total_amount FROM sales_records WHERE (balance_amount > 0.01 OR balance_amount IS NULL) AND due_date < ? ORDER BY due_date ASC", (today,))
    rows = cursor.fetchall()
    conn.close()
    
    if not rows:
        bot.reply_to(message, "✅ All collections are on track! No overdue bills.")
        return
        
    text = "🔴 *OVERDUE COLLECTION LIST:*\n\n"
    for r in rows:
        bal = r["balance_amount"] if r["balance_amount"] is not None else (r["grand_total"] or r["total_amount"])
        days = (datetime.strptime(today, "%Y-%m-%d") - datetime.strptime(r["due_date"], "%Y-%m-%d")).days
        text += f"• *{r['customer_party']}* ({r['invoice_no'] or 'Memo'})\n   Balance: *₹{bal:,.2f}* (Due: {r['due_date']} - *{days} days overdue*)\n\n"
    bot.reply_to(message, text, parse_mode="Markdown")

# --- COMMAND: /remind (WHATSAPP REMINDERS - RESPECTFUL & CLEAN) ---
@bot.message_handler(commands=['remind', 'reminder'])
def send_reminder_messages(message):
    conn = get_db()
    cursor = conn.cursor()
    today = datetime.now().strftime("%Y-%m-%d")
    cursor.execute("SELECT invoice_no, customer_party, due_date, balance_amount, grand_total, total_amount FROM sales_records WHERE (balance_amount > 0.01 OR balance_amount IS NULL) AND due_date < ? ORDER BY due_date ASC", (today,))
    rows = cursor.fetchall()
    conn.close()
    
    if not rows:
        bot.reply_to(message, "✅ No overdue payments right now! All accounts are up to date.")
        return
        
    intro = "📲 *WHATSAPP PAYMENT REMINDERS (Tap text to copy & send):*\n_Polite & dignified (No unsolicited bank/tax details)_\n"
    bot.reply_to(message, intro, parse_mode="Markdown")
    
    for r in rows:
        bal = r["balance_amount"] if r["balance_amount"] is not None else (r["grand_total"] or r["total_amount"])
        days = (datetime.strptime(today, "%Y-%m-%d") - datetime.strptime(r["due_date"], "%Y-%m-%d")).days
        party = r["customer_party"]
        party_lower = party.lower()
        is_amit = "amit" in party_lower and ("jain" in party_lower or "bhai" in party_lower or "kanpur" in party_lower)
        broker = r["broker_name"] or ""
        lot = r.get("packet_marking") or r.get("lot_no") or "PARCEL"
        cts = r.get("billed_carats") or r.get("carats") or 0.0
        rate = r.get("rate_per_carat") or 0.0

        if is_amit:
            clean_msg = (
                f"Amitbhai, ye mal jo aapko becha he usaki ye vigat he: "
                f"(Lot: {lot}, {cts} ct @ Rs.{rate:,.0f} = Total: Rs.{bal:,.0f}). "
                f"Aapka payment due ho chuka he ({days} din pehle due date thi: {r['due_date']}). "
                f"Baki rakam Rs.{bal:,.0f} he, kripya payment kara dijiye. - Kamlesh Dobariya, Krishnashray Jewels (Mo. 9712991507)"
            )
            target = f"અમિતભાઈ જૈન (Direct)"
        elif broker:
            clean_msg = (
                f"{broker}જી, {party} નું Rs.{bal:,.0f} નું પેમેન્ટ આવ્યું કે બાકી છે? ઉઘરાણી કરી તમે? "
                f"ના કરી હોય તો જલ્દી ઉઘરાણી કરાવી આપો. (Lot: {lot}, {cts} ct, Due Date: {r['due_date']}). "
                f"- કમલેશ ડોબરિયા, કૃષ્ણાશ્રય જ્વેલ્સ (Mo. 9712991507)"
            )
            target = f"દલાલ: {broker} (પાર્ટી: {party})"
        else:
            clean_msg = (
                f"જય શ્રી કૃષ્ણ {party} જી 🙏 કૃષ્ણઆશ્રય જ્વેલ્સમાંથી કમલેશભાઈ ડોબરિયા (Mo. 9712991507). "
                f"આપના હીરાના બિલની બાકી રકમ ₹{bal:,.0f} ની મુદત ({r['due_date']}) થઈ ગઈ છે. "
                f"કૃપા કરીને રકમ જમા કરવા વિનંતી. આભાર."
            )
            target = party
        
        reply_box = f"👤 *To: {target}*\n```\n{clean_msg}\n```"
        bot.send_message(message.chat.id, reply_box, parse_mode="Markdown")

# --- COMMAND: /memo (JANGAD / GOODS OUT ON MEMO) ---
@bot.message_handler(commands=['memo', 'jangad'])
def send_memo_list(message):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM jangad_memo WHERE status = 'out_on_memo' ORDER BY date ASC")
    rows = cursor.fetchall()
    conn.close()

    if not rows:
        bot.reply_to(message, "🎉 હાલમાં બજારમાં કોઈ હીરા મેમો પર બહાર નથી! બધો માલ સ્ટોકમાં છે.", parse_mode="Markdown")
        return

    today_dt = datetime.now()
    lines = ["💎 *બજારમાં મેમો / જાંગડ પર આપેલા હીરાનું લિસ્ટ:*\n"]
    alert_memos = []

    for r in rows:
        m = dict(r)
        try:
            m_dt = datetime.strptime(m["date"], "%Y-%m-%d")
            days_out = (today_dt - m_dt).days
        except Exception:
            days_out = 0

        broker_txt = f" (દલાલ: {m['broker_name']})" if m.get("broker_name") else ""
        alert_flag = " ⏰ *[૨+ દિવસથી બાકી]*" if days_out >= 2 else ""

        line = (
            f"• *{m['memo_no']}* ({m['date']}) - {days_out} દિવસ થયા{alert_flag}\n"
            f"  👤 પાર્ટી: *{m['party_name']}*{broker_txt}\n"
            f"  🔹 Lot: `{m['lot_no']}` | {m['pcs']} pcs | *{m['carats']} ct* @ ₹{m['est_rate']:,.0f}\n"
            f"  💰 અંદાજિત કિંમત: *₹{m['total_val']:,.0f}*\n"
        )
        lines.append(line)
        if days_out >= 2:
            alert_memos.append(f"{m['party_name']} ({days_out} દિવસથી, {m['carats']} ct)")

    if alert_memos:
        lines.append(f"\n⚠️ *ફોલો-અપ એલર્ટ:* નીચેના {len(alert_memos)} પાર્સલ ૨+ દિવસથી બહાર છે, પાર્ટી કે દલાલ પાસે તપાસ કરો કે વેચાઈ ગયા કે પરત લેવાના છે!")

    bot.reply_to(message, "\n".join(lines), parse_mode="Markdown")

# --- COMMAND: /polish_ugharani / /ugharani (POLISH SALES COLLECTIONS) ---
@bot.message_handler(commands=['polish_ugharani', 'ugharani', 'collect', 'due'])
def send_polish_ugharani(message):
    conn = get_db()
    cursor = conn.cursor()
    today_str = datetime.now().strftime("%Y-%m-%d")
    today_dt = datetime.strptime(today_str, "%Y-%m-%d")

    cursor.execute("""
        SELECT * FROM sales_records
        WHERE COALESCE(balance_amount, total_amount, grand_total) > 1
        ORDER BY COALESCE(due_date, date) ASC, id ASC
    """)
    rows = cursor.fetchall()
    conn.close()

    if not rows:
        bot.reply_to(message, "✅ *હાલ કોઈ પોલિશ ઉઘરાણી બાકી નથી!* બધા જ વેચાણ બિલ ક્લિયર છે.", parse_mode="Markdown")
        return

    total_bal = 0.0
    text = f"📋 *પોલિશ ડાયમંડ ઉઘરાણી લિસ્ટ (POLISH DUE):*\n"
    text += f"📅 તારીખ: {datetime.now().strftime('%d-%m-%Y')}\n"
    text += f"────────────────────\n\n"

    for r in rows:
        tot = float(r["total_amount"] or r["grand_total"] or 0)
        paid = float(r["paid_amount"] or 0)
        bal = float(r["balance_amount"] if r["balance_amount"] is not None else max(0.0, tot - paid))
        total_bal += bal
        due = r["due_date"] or r["date"] or today_str
        try:
            days_left = (datetime.strptime(due, "%Y-%m-%d") - today_dt).days
        except Exception:
            days_left = 0

        status_tag = f"🔴 *{abs(days_left)} દિવસ લેટ*" if days_left < 0 else (f"🟢 *{days_left} દિવસ બાકી*" if days_left > 0 else "🟡 *આજે પાકે છે*")
        party = r["customer_party"] or "Customer"
        lot_marking = r["packet_marking"] or r["lot_no"] or "-"
        cts = float(r["billed_carats"] or r["carats"] or 0)

        text += f"👤 *{party}*\n"
        text += f"   • બાકી લેવાના: *₹{bal:,.0f}* (બિલ: ₹{tot:,.0f})\n"
        text += f"   • લોટ: `{lot_marking}` ({cts:.2f} ct)\n"
        text += f"   • મુદત: {due} ({status_tag})\n\n"

    text += f"────────────────────\n"
    text += f"💰 *કુલ પોલિશ ઉઘરાણી બાકી:* *₹{total_bal:,.0f}* ({len(rows)} પાર્ટીઓ)"
    bot.reply_to(message, text, parse_mode="Markdown")

# --- COMMAND: /rough_ugharani (ROUGH SUPPLIER PAYABLES DUE) ---
@bot.message_handler(commands=['rough_ugharani', 'rough_due', 'rough_balance'])
def send_rough_ugharani(message):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT * FROM rough_lots
        WHERE COALESCE(balance_amount, total_rough_amount) > 1
        ORDER BY COALESCE(due_date, date) ASC, id ASC
    """)
    rows = cursor.fetchall()
    conn.close()

    if not rows:
        bot.reply_to(message, "✅ *હાલ રફના કોઈ પેમેન્ટ બાકી નથી!* રફવાળાના બધા હિસાબ ક્લિયર છે.", parse_mode="Markdown")
        return

    total_rough_bal = 0.0
    text = f"📦 *રફવાળાની બાકી ચૂકવણી (ROUGH PAYABLES):*\n"
    text += f"────────────────────\n\n"

    for r in rows:
        tot = float(r["total_rough_amount"] or 0)
        paid = float(r["paid_amount"] or 0)
        bal = float(r["balance_amount"] if r["balance_amount"] is not None else max(0.0, tot - paid))
        total_rough_bal += bal

        text += f"🔹 *{r['lot_no']}* | {r['party_name'] or 'Rough Supplier'}\n"
        if r["broker_name"]:
            text += f"   • દલાલ: {r['broker_name']}\n"
        text += f"   • વજન: {float(r['rough_carat'] or 0):.2f} ct @ ₹{float(r['rate'] or 0):,.0f}\n"
        text += f"   • બાકી ચૂકવવાના: *₹{bal:,.0f}* (કુલ: ₹{tot:,.0f})\n"
        if r["due_date"]:
            text += f"   • પાકતી મુદત: {r['due_date']}\n"
        text += "\n"

    text += f"────────────────────\n"
    text += f"💸 *કુલ રફ ચૂકવણી બાકી:* *₹{total_rough_bal:,.0f}*"
    bot.reply_to(message, text, parse_mode="Markdown")

# --- COMMAND: /rough_purchase (ROUGH PURCHASES) ---
@bot.message_handler(commands=['rough_purchase', 'rough_kharidi'])
def send_rough_purchase(message):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM rough_lots ORDER BY id DESC LIMIT 15")
    rows = cursor.fetchall()
    conn.close()

    if not rows:
        bot.reply_to(message, "હજુ કોઈ રફ ખરીદી નોંધાઈ નથી.", parse_mode="Markdown")
        return

    text = f"📦 *રફ ખરીદી ખાતાવહી (ROUGH PURCHASES):*\n"
    text += f"────────────────────\n\n"

    for r in rows:
        tot = float(r["total_rough_amount"] or 0)
        paid = float(r["paid_amount"] or 0)
        bal = float(r["balance_amount"] if r["balance_amount"] is not None else max(0.0, tot - paid))
        bal_tag = "✓ પૂર્ણ ચૂકવેલ" if bal <= 1 else f"બાકી: ₹{bal:,.0f}"

        text += f"🔹 *{r['lot_no']}* | {r['party_name'] or 'Market Rough'}\n"
        if r["broker_name"]:
            text += f"   • દલાલ: {r['broker_name']}\n"
        text += f"   • {float(r['rough_carat'] or 0):.2f} ct @ ₹{float(r['rate'] or 0):,.0f}\n"
        text += f"   • રકમ: ₹{tot:,.0f} | *{bal_tag}*\n\n"

    bot.reply_to(message, text, parse_mode="Markdown")

# --- COMMAND: /polish_purchase (APP 4 POLISH PURCHASES) ---
@bot.message_handler(commands=['polish_purchase', 'polish_kharidi'])
def send_polish_purchase(message):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM kv_inventory ORDER BY id DESC LIMIT 15")
    rows = cursor.fetchall()
    conn.close()

    if not rows:
        bot.reply_to(message, "હજુ કોઈ પોલિશ હીરાની ખરીદી નોંધાઈ નથી.", parse_mode="Markdown")
        return

    text = f"💎 *પોલિશ હીરા ખરીદી ખાતાવહી (POLISH PURCHASES):*\n"
    text += f"────────────────────\n\n"

    for r in rows:
        tot = float(r["total_cost"] or 0)
        paid = float(r["paid_amount"] or 0)
        bal = float(r["balance_amount"] if r["balance_amount"] is not None else max(0.0, tot - paid))
        bal_tag = "✓ પેમેન્ટ પૂર્ણ" if bal <= 1 else f"બાકી: ₹{bal:,.0f}"
        cts = float(r["polish_carat"] or 0)
        cost_ct = (tot / cts) if cts > 0 else 0

        text += f"🔹 *{r['lot_no']}* | {r['party_name'] or 'Supplier'}\n"
        text += f"   • વજન: {cts:.2f} ct @ પડતર ₹{cost_ct:,.0f}/ct\n"
        text += f"   • કુલ ખરીદી: ₹{tot:,.0f} | *{bal_tag}*\n\n"

    bot.reply_to(message, text, parse_mode="Markdown")

# --- COMMAND: /purchase / /kharidi (COMBINED PURCHASES) ---
@bot.message_handler(commands=['purchase', 'kharidi'])
def send_combined_purchase(message):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM rough_lots ORDER BY id DESC LIMIT 6")
    rough_rows = cursor.fetchall()
    cursor.execute("SELECT * FROM kv_inventory ORDER BY id DESC LIMIT 6")
    polish_rows = cursor.fetchall()
    conn.close()

    if not rough_rows and not polish_rows:
        bot.reply_to(message, "હજુ કોઈ રફ કે પોલિશ ખરીદી નોંધાઈ નથી.", parse_mode="Markdown")
        return

    text = f"🛒 *કુલ ખરીદી ખાતાવહી (ROUGH & POLISH):*\n"
    text += f"────────────────────\n\n"

    if rough_rows:
        text += f"📦 *રફ ખરીદી (Rough):*\n"
        for r in rough_rows:
            tot = float(r["total_rough_amount"] or 0)
            bal = float(r["balance_amount"] if r["balance_amount"] is not None else tot)
            b_str = "✓ Paid" if bal <= 1 else f"બાકી: ₹{bal:,.0f}"
            text += f"• `{r['lot_no']}` ({r['party_name']}): {float(r['rough_carat'] or 0):.2f} ct @ ₹{float(r['rate'] or 0):,.0f} | {b_str}\n"
        text += "\n"

    if polish_rows:
        text += f"💎 *પોલિશ ખરીદી (Polish):*\n"
        for p in polish_rows:
            tot = float(p["total_cost"] or 0)
            bal = float(p["balance_amount"] if p["balance_amount"] is not None else tot)
            b_str = "✓ Paid" if bal <= 1 else f"બાકી: ₹{bal:,.0f}"
            text += f"• `{p['lot_no']}` ({p['party_name']}): {float(p['polish_carat'] or 0):.2f} ct = ₹{tot:,.0f} | {b_str}\n"

    text += f"\n💡 વિગતવાર જોવા:\n• `/rough_purchase` (રફ ખરીદી)\n• `/polish_purchase` (પોલિશ ખરીદી)"
    bot.reply_to(message, text, parse_mode="Markdown")

# --- COMMAND: /sell (SALES REGISTER) ---
@bot.message_handler(commands=['sell', 'sales', 'vechan'])
def send_sell_list(message):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM sales_records ORDER BY id DESC LIMIT 15")
    rows = cursor.fetchall()
    conn.close()

    if not rows:
        bot.reply_to(message, "હજુ કોઈ વેચાણ નોંધાયું નથી.", parse_mode="Markdown")
        return

    text = f"💎 *વેચેલ માલ ખાતાવહી (RECENT SALES):*\n"
    text += f"────────────────────\n\n"

    for r in rows:
        tot = float(r["total_amount"] or r["grand_total"] or 0)
        paid = float(r["paid_amount"] or 0)
        bal = float(r["balance_amount"] if r["balance_amount"] is not None else max(0.0, tot - paid))
        cts = float(r["billed_carats"] or r["carats"] or 0)
        rate = float(r["rate_per_carat"] or 0)
        bal_tag = "✓ પેમેન્ટ આવી ગયું" if bal <= 1 else f"બાકી: ₹{bal:,.0f}"

        text += f"🧾 *{r['date']}* | 👤 *{r['customer_party']}*\n"
        text += f"   • લોટ: `{r['packet_marking'] or r['lot_no'] or '-'}`\n"
        text += f"   • વજન: {cts:.2f} ct @ ₹{rate:,.0f}/ct\n"
        text += f"   • કુલ બિલ: *₹{tot:,.0f}* ({bal_tag})\n\n"

    bot.reply_to(message, text, parse_mode="Markdown")

# --- COMMAND: /aavak (MONTHLY INCOME / CREDITS) ---
@bot.message_handler(commands=['aavak', 'income', 'credit'])
def send_aavak_summary(message):
    conn = get_db()
    cursor = conn.cursor()
    today_str = datetime.now().strftime("%Y-%m-%d")
    month_year = today_str[:7]

    cursor.execute("""
        SELECT * FROM rojmel
        WHERE type IN ('aavak', 'uchhina_lidha') AND (month_year = ? OR strftime('%Y-%m', date) = ?)
        ORDER BY date DESC, id DESC
    """, (month_year, month_year))
    rows = cursor.fetchall()
    conn.close()

    total_aavak = sum(float(r["amount"] or 0) for r in rows)

    text = f"📥 *આ મહિનાની કુલ આવક (AAVAK {month_year}):*\n"
    text += f"💰 *કુલ આવક રકમ:* *₹{total_aavak:,.0f}*\n"
    text += f"────────────────────\n\n"

    if not rows:
        text += "આ મહિનામાં હજુ કોઈ આવક નોંધાઈ નથી."
    else:
        for r in rows[:10]:
            loc = "🏠 નવસારી" if r["location"] == "navsari_safe" else "🏢 સુરત"
            text += f"• *{r['date']}* | ₹{float(r['amount']):,.0f} ({loc})\n   ↳ {r['party_name']} ({r['notes'] or r['category']})\n"

    bot.reply_to(message, text, parse_mode="Markdown")

# --- COMMAND: /javak (MONTHLY EXPENSES / DEBITS) ---
@bot.message_handler(commands=['javak', 'expense', 'debit', 'kharcho'])
def send_javak_summary(message):
    conn = get_db()
    cursor = conn.cursor()
    today_str = datetime.now().strftime("%Y-%m-%d")
    month_year = today_str[:7]

    cursor.execute("""
        SELECT * FROM rojmel
        WHERE type NOT IN ('aavak', 'uchhina_lidha') AND (month_year = ? OR strftime('%Y-%m', date) = ?)
        ORDER BY date DESC, id DESC
    """, (month_year, month_year))
    rows = cursor.fetchall()
    conn.close()

    total_javak = sum(float(r["amount"] or 0) for r in rows)

    text = f"📤 *આ મહિનાની કુલ જાવક (JAVAK {month_year}):*\n"
    text += f"💸 *કુલ જાવક રકમ:* *₹{total_javak:,.0f}*\n"
    text += f"────────────────────\n\n"

    if not rows:
        text += "આ મહિનામાં હજુ કોઈ જાવક નોંધાઈ નથી."
    else:
        for r in rows[:10]:
            loc = "🏠 નવસારી" if r["location"] == "navsari_safe" else "🏢 સુરત"
            text += f"• *{r['date']}* | ₹{float(r['amount']):,.0f} ({loc})\n   ↳ {r['party_name']} ({r['notes'] or r['category']})\n"

    bot.reply_to(message, text, parse_mode="Markdown")

# --- COMMAND: /stock & /remaining_stock (LIVE IN HAND STOCK) ---
@bot.message_handler(commands=['stock', 'remaining_stock', 'remaining', 'silak'])
def send_stock_list_v2(message):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT * FROM kv_inventory
        WHERE COALESCE(remaining_pcs, total_pcs) > 0 OR COALESCE(remaining_carat, polish_carat) > 0
        ORDER BY id DESC
    """)
    rows = cursor.fetchall()
    conn.close()

    if not rows:
        bot.reply_to(message, "📦 *હાલ કોઈ હાજર સ્ટોક નથી* (Stock is 0).", parse_mode="Markdown")
        return

    tot_pcs = 0
    tot_cts = 0.0
    tot_val_70 = 0.0

    text = f"💎 *હાજર સિલક સ્ટોક (LIVE IN-HAND STOCK):*\n"
    text += f"────────────────────\n\n"

    for r in rows:
        rem_pcs = int(r["remaining_pcs"] if r["remaining_pcs"] is not None else (r["total_pcs"] or 0))
        rem_cts = float(r["remaining_carat"] if r["remaining_carat"] is not None else (r["polish_carat"] or 0.0))
        tot_pcs += rem_pcs
        tot_cts += rem_cts

        # Valuation @ 70
        pol_ct = float(r["polish_carat"] or 0.0)
        tot_cost = float(r["total_cost"] or 0.0)
        tot_p = float(r["total_pcs"] or 0)

        cost50_ct = (tot_cost / pol_ct) if pol_ct > 0 else 0
        cost70_ct = ((tot_cost + (tot_p * 20.0)) / pol_ct) if pol_ct > 0 else 0
        val70 = round(rem_cts * cost70_ct)
        tot_val_70 += val70

        text += f"🔹 *{r['lot_no']}* | {r['party_name'] or 'Factory'}\n"
        text += f"   • હાજર: *{rem_cts:.2f} ct* ({rem_pcs:,} pcs)\n"
        text += f"   • પડતર @૫૦: ₹{cost50_ct:,.0f}/ct | વેચાણ @૭૦: ₹{cost70_ct:,.0f}/ct\n"
        text += f"   • સ્ટોક વેલ્યુ (@૭૦): ₹{val70:,.0f}\n\n"

    text += f"────────────────────\n"
    text += f"📦 *કુલ હાજર સ્ટોક:* *{tot_cts:.2f} ct* ({tot_pcs:,} pcs)\n"
    text += f"💎 *કુલ સ્ટોક વેલ્યુ (@70):* *₹{tot_val_70:,.0f}*"
    bot.reply_to(message, text, parse_mode="Markdown")

# --- COMMAND: /link (GET WORLDWIDE MOBILE APP LINK) ---
@bot.message_handler(commands=['link', 'url', 'app', 'website'])
def send_app_link(message):
    tunnel_file = os.path.join(os.path.dirname(__file__), "live_tunnel_url.txt")
    url = None
    if os.path.exists(tunnel_file):
        try:
            with open(tunnel_file, "r", encoding="utf-8") as f:
                url = f.read().strip()
        except Exception:
            pass
            
    if url:
        reply = (
            f"🌐 *KRISHNASHRAY JEWELS - LIVE MOBILE ERP*\n\n"
            f"📱 *Mobile Link (Worldwide 4G/5G):*\n"
            f"👉 {url}\n\n"
            f"🔐 *Login PINs:*\n"
            f"• Kamlesh bhai (Owner): `7777`\n"
            f"• Shailesh bhai: `1234`\n"
            f"• Dinesh bhai: `2345`\n"
            f"• Pappa: `9999`\n\n"
            f"_(Open this link in Chrome/Safari on any mobile to view live dashboard, bills & records!)_"
        )
    else:
        reply = (
            f"🌐 *KRISHNASHRAY JEWELS - MOBILE ACCESS*\n\n"
            f"• On local Wi-Fi: `http://localhost:8000`\n"
            f"• To activate the Worldwide 4G/5G link, please launch `RUN_DIAMOND_ERP.bat` on your PC.\n"
            f"• You can still use all Telegram commands (`/daily`, `/hisab`, `/stock`, `/remind`) right now!"
        )
    bot.reply_to(message, reply, parse_mode="Markdown")

# --- COMMAND: /delete_last (DELETE LATEST ENTRY) ---
@bot.message_handler(commands=['delete_last', 'undo'])
def delete_last_entry(message):
    if not require_admin(message):
        return
    user_name = get_current_user_name(message)
    conn = get_db()
    cursor = conn.cursor()
    candidates = []

    # Check rojmel
    cursor.execute("SELECT id, type, party_name, amount, notes FROM rojmel ORDER BY id DESC LIMIT 1")
    r_row = cursor.fetchone()
    if r_row:
        candidates.append(("rojmel", r_row["id"], f"રોજમેળ: {r_row['type']} {r_row['party_name']} ₹{float(r_row['amount'] or 0):,.0f}"))

    # Check sales
    cursor.execute("SELECT id, invoice_no, customer_party, carats, total_amount FROM sales_records ORDER BY id DESC LIMIT 1")
    s_row = cursor.fetchone()
    if s_row:
        candidates.append(("sales_records", s_row["id"], f"વેચાણ: {s_row['customer_party']} {s_row['carats']}ct ₹{float(s_row['total_amount'] or 0):,.0f} ({s_row['invoice_no']})"))

    # Check kv_inventory
    cursor.execute("SELECT id, lot_no, party_name, polish_carat, total_cost FROM kv_inventory ORDER BY id DESC LIMIT 1")
    k_row = cursor.fetchone()
    if k_row:
        candidates.append(("kv_inventory", k_row["id"], f"પોલિશ ખરીદી: Lot {k_row['lot_no']} {k_row['polish_carat']}ct ({k_row['party_name']})"))

    # Check rough_lots
    cursor.execute("SELECT id, lot_no, party_name, rough_carat, total_rough_amount FROM rough_lots ORDER BY id DESC LIMIT 1")
    lot_row = cursor.fetchone()
    if lot_row:
        candidates.append(("rough_lots", lot_row["id"], f"રફ ખરીદી: Lot {lot_row['lot_no']} {lot_row['rough_carat']}ct ({lot_row['party_name']})"))

    if not candidates:
        conn.close()
        bot.reply_to(message, "⚠️ ડેટાબેઝમાં ડિલીટ કરવા માટે કોઈ એન્ટ્રી નથી.", parse_mode="Markdown")
        return

    tbl, row_id, desc = candidates[0]
    cursor.execute(f"DELETE FROM {tbl} WHERE id = ?", (row_id,))
    conn.commit()
    conn.close()
    bot.reply_to(message, f"🗑️ *છેલ્લી એન્ટ્રી ડિલીટ કરવામાં આવી!*\n\n❌ {desc}\n👤 ડિલીટ કરનાર: {user_name}", parse_mode="Markdown")

# --- COMMAND: /delete_lot <lot_no> ---
@bot.message_handler(commands=['delete_lot', 'remove_lot'])
def delete_specific_lot(message):
    if not require_admin(message):
        return
    user_name = get_current_user_name(message)
    parts = message.text.strip().split()
    if len(parts) < 2:
        bot.reply_to(message, "⚠️ કૃપા કરીને લોટ નંબર લખો. દા.ત. `/delete_lot LOT-115` અથવા `/delete_lot 1`", parse_mode="Markdown")
        return
    lot_q = parts[1].strip()
    conn = get_db()
    cursor = conn.cursor()
    del_cnt = 0

    cursor.execute("SELECT id FROM rough_lots WHERE lot_no LIKE ?", (f"%{lot_q}%",))
    for r in cursor.fetchall():
        cursor.execute("DELETE FROM rough_lots WHERE id = ?", (r["id"],))
        del_cnt += 1

    cursor.execute("SELECT id FROM kv_inventory WHERE lot_no LIKE ?", (f"%{lot_q}%",))
    for k in cursor.fetchall():
        cursor.execute("DELETE FROM kv_inventory WHERE id = ?", (k["id"],))
        del_cnt += 1

    conn.commit()
    conn.close()

    if del_cnt > 0:
        bot.reply_to(message, f"🗑️ *લોટ `{lot_q}` ડિલીટ થઈ ગયો!* (કુલ {del_cnt} રેકોર્ડ હટાવ્યા)\n👤 ડિલીટ કરનાર: {user_name}", parse_mode="Markdown")
    else:
        bot.reply_to(message, f"⚠️ લોટ `{lot_q}` ડેટાબેઝમાં મળ્યો નહીં.", parse_mode="Markdown")

# --- COMMAND: /delete_sale <term> ---
@bot.message_handler(commands=['delete_sale'])
def delete_specific_sale(message):
    if not require_admin(message):
        return
    user_name = get_current_user_name(message)
    parts = message.text.strip().split(maxsplit=1)
    if len(parts) < 2:
        bot.reply_to(message, "⚠️ કૃપા કરીને બિલ નંબર કે પાર્ટીનું નામ લખો. દા.ત. `/delete_sale INV-20261127` અથવા `/delete_sale અમિતભાઈ`", parse_mode="Markdown")
        return
    q = parts[1].strip()
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT id, invoice_no, customer_party FROM sales_records WHERE invoice_no LIKE ? OR customer_party LIKE ?", (f"%{q}%", f"%{q}%"))
    rows = cursor.fetchall()
    if not rows:
        conn.close()
        bot.reply_to(message, f"⚠️ વેચાણ રેકોર્ડ `{q}` મળ્યો નહીં.", parse_mode="Markdown")
        return
    for r in rows:
        cursor.execute("DELETE FROM sales_records WHERE id = ?", (r["id"],))
    conn.commit()
    conn.close()
    bot.reply_to(message, f"🗑️ *વેચાણ બિલ `{q}` ડિલીટ થઈ ગયું!* ({len(rows)} રેકોર્ડ હટાવ્યા)\n👤 ડિલીટ કરનાર: {user_name}", parse_mode="Markdown")

# --- COMMAND: /wipe_all_test_data <PIN> ---
@bot.message_handler(commands=['wipe_all_test_data', 'clear_database'])
def wipe_all_test_data_cmd(message):
    if not require_admin(message):
        return
    user_name = get_current_user_name(message)
    parts = message.text.strip().split()
    if len(parts) < 2 or parts[1].strip() != "7777":
        bot.reply_to(message, "🔒 *સુરક્ષા માટે કમલેશભાઈનો પિન (7777) જરૂરી છે!*\nબધો જ ટેસ્ટ ડેટા સાફ કરવા આ રીતે લખો:\n`/wipe_all_test_data 7777`", parse_mode="Markdown")
        return

    bk_path = os.path.join(os.path.dirname(DB_PATH), f"backup_before_wipe_{datetime.now().strftime('%Y%m%d_%H%M%S')}.db")
    try:
        shutil.copy2(DB_PATH, bk_path)
    except Exception as e:
        print(f"Backup notice: {e}")

    conn = get_db()
    cursor = conn.cursor()
    tables = [
        "rough_lots", "kv_inventory", "sales_records", "rojmel",
        "karigar_entries", "fixed_assets", "labour_payments",
        "party_payments", "invoice_payments", "jangad_memo", "audit_logs", "monthly_rollovers"
    ]
    for tbl in tables:
        try:
            cursor.execute(f"DELETE FROM {tbl}")
        except Exception:
            pass
    try:
        cursor.execute("DELETE FROM sqlite_sequence")
    except Exception:
        pass
    conn.commit()
    conn.close()

    bot.reply_to(message, f"🧹 *ટેસ્ટ ડેટા સંપૂર્ણ સાફ (0 Rows) થઈ ગયો!*\n\n🛡️ સુરક્ષા માટે અગાઉનો બેકઅપ આપોઆપ લેવાઈ ગયો છે.\nહવે સિસ્ટમ ૧૦૦% નવી કોરી થઈ ગઈ છે.\n👤 અધિકૃત: {user_name}", parse_mode="Markdown")

# --- PHOTO HANDLER (WITH CONFIRMATION GUARD) ---
@bot.message_handler(content_types=['photo'])
def handle_photo(message):
    user_name = get_current_user_name(message)
    bot.send_chat_action(message.chat.id, 'typing')
    
    try:
        file_id = message.photo[-1].file_id
        file_info = bot.get_file(file_id)
        downloaded = bot.download_file(file_info.file_path)
        
        local_path = os.path.join(TEMP_DIR, f"slip_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jpg")
        with open(local_path, "wb") as f:
            f.write(downloaded)
            
        gemini_file = genai.upload_file(local_path)
        
        prompt = """
        You are an expert Gujarati Diamond Accountant.
        Examine this image of a diamond slip, packet, invoice, or voucher.
        Extract in strict JSON (no markdown):
        {
          "is_diamond_record": true,
          "action": "new_rough_lot" or "rough_payment" or "purchase_payment" or "sale_receipt" or "factory_expense_or_upad",
          "action_guj": "નવી રફ ખરીદી" or "રફ પાર્ટી ચૂકવણી" or "વેચાણ ઉઘરાણી" or "ખર્ચ",
          "lot_no": "LOT-..." (if visible or generate),
          "party_name": "party / supplier name",
          "broker_name": "broker name if visible or empty",
          "carats": float or null,
          "rate": float or null,
          "chhadti": float or null,
          "pieces": int or null,
          "amount": float or null,
          "terms_days": int or 30,
          "notes": "notes"
        }
        """
        response = ai_model.generate_content([gemini_file, prompt])
        clean_text = response.text.strip().replace("```json", "").replace("```", "").strip()
        data = json.loads(clean_text)
        
        if not data.get("is_diamond_record") or not data.get("action"):
            bot.reply_to(message, "⚠️ *ફોટોમાંથી કોઈ ડાયમંડ/હિસાબની વિગત ઓળખાઈ નહીં.* કૃપા કરીને ચિઠ્ઠીનો વધુ સ્પષ્ટ ફોટો પાડો અથવા ચેટમાં લખીને મોકલો.", parse_mode="Markdown")
            return

        carats = float(data.get("carats") or 0)
        rate = float(data.get("rate") or 0)
        amount = float(data.get("amount") or 0)
        
        # If both weight and amount are missing/unclear, don't guess!
        if carats <= 0 and amount <= 0:
            bot.reply_to(message, "⚠️ *ચિઠ્ઠીમાં વજન અથવા રકમ સ્પષ્ટ વંચાતી નથી.* (અક્ષર અસ્પષ્ટ છે)\nકૃપા કરીને વજન અને ભાવ ચેટમાં લખીને મોકલો (દા.ત. `lot 101 rough 100 ct 2500 bhav`) અથવા વધુ સ્પષ્ટ ફોટો પાડો.", parse_mode="Markdown")
            return

        # Prepare for user confirmation
        PENDING_CONFIRMATIONS[message.chat.id] = data

        action_name = data.get("action_guj") or ("નવી રફ ખરીદી" if data.get("action") == "new_rough_lot" else "પેમેન્ટ / ખર્ચ")
        lot_no = data.get("lot_no") or f"LOT-{datetime.now().strftime('%m%d-%H%M')}"
        data["lot_no"] = lot_no
        party = data.get("party_name") or "Market Rough"
        broker = data.get("broker_name") or "નથી"
        
        preview = f"""📸 *ચિઠ્ઠી / સ્લિપ માંથી આ વિગત વંચાઈ છે:*
────────────────────
🔹 *પ્રકાર:* {action_name}
🔹 *લોટ નં:* `{lot_no}`
🔹 *પાર્ટી:* {party}
🔹 *દલાલ:* {broker}
"""
        if carats > 0:
            chhadti = float(data.get("chhadti") or 50.0)
            pcs = int(data.get("pieces") or round(carats * chhadti))
            tot_r = amount if amount > 0 else round(carats * rate, 2)
            est_pol = round(carats * 0.30, 2)
            preview += f"🔹 *વજન:* {carats:.2f} ct @ ₹{rate:,.0f}\n"
            preview += f"🔹 *ચઢતી:* {chhadti} ({pcs:,} pcs)\n"
            preview += f"🔹 *કુલ રકમ:* ₹{tot_r:,.0f}\n"
            preview += f"🔹 *અંદાજિત તૈયાર:* {est_pol:.2f} ct\n"
        elif amount > 0:
            preview += f"🔹 *રકમ:* ₹{amount:,.0f}\n"

        preview += f"""────────────────────
❓ *શું આ વિગત બરાબર છે? સિસ્ટમમાં એન્ટ્રી સેવ કરવી છે?*
👉 કન્ફર્મ કરવા લખો: **હા** અથવા **confirm**
👉 રદ કરવા લખો: **ના** અથવા **cancel**
👉 સુધારવા માટે લખો: (દા.ત. `vajan 105 ct bhav 2600`)"""

        bot.reply_to(message, preview, parse_mode="Markdown")

    except Exception as e:
        bot.reply_to(message, f"❌ ફોટો પ્રોસેસ કરવામાં ભૂલ આવી: {str(e)}")

# --- VOICE NOTE HANDLER ---
@bot.message_handler(content_types=['voice'])
def handle_voice(message):
    user_name = get_current_user_name(message)
    bot.send_chat_action(message.chat.id, 'typing')
    
    try:
        file_id = message.voice.file_id
        file_info = bot.get_file(file_id)
        downloaded = bot.download_file(file_info.file_path)
        
        local_path = os.path.join(TEMP_DIR, f"voice_{datetime.now().strftime('%Y%m%d_%H%M%S')}.oga")
        with open(local_path, "wb") as f:
            f.write(downloaded)
            
        gemini_file = genai.upload_file(local_path)
        
        prompt = """
        You are an expert Diamond Accountant assistant.
        Listen to this audio and extract diamond accounting transaction details.
        Output ONLY strict JSON:
        {
          "transcription": "transcription in Gujarati/Hindi/English",
          "action": "new_rough_lot" or "partial_payment_received" or "labour_payment" or "rojmel_expense" or "rojmel_income",
          "lot_no": "LOT-..." (if mentioned),
          "party_name": "party name if mentioned",
          "carats": float or null,
          "rate": float or null,
          "chhadti": float or null,
          "amount": float or null,
          "payment_mode": "Cash" or "Bank",
          "notes": "notes"
        }
        """
        response = ai_model.generate_content([gemini_file, prompt])
        clean_text = response.text.strip().replace("```json", "").replace("```", "").strip()
        data = json.loads(clean_text)
        
        action = data.get("action")
        today_str = datetime.now().strftime("%Y-%m-%d")
        month_year = datetime.now().strftime("%Y-%m")
        conn = get_db()
        cursor = conn.cursor()
        
        if action == "partial_payment_received":
            amount = float(data.get("amount") or 0)
            party = data.get("party_name") or "Customer"
            mode = data.get("payment_mode") or "Cash"
            
            cursor.execute("SELECT id, invoice_no, paid_amount, grand_total, total_amount, balance_amount FROM sales_records WHERE customer_party LIKE ? AND (balance_amount > 0.01 OR balance_amount IS NULL) ORDER BY date ASC LIMIT 1", (f"%{party}%",))
            sale = cursor.fetchone()
            
            if sale:
                sale_id = sale["id"]
                inv_no = sale["invoice_no"] or f"BILL-{sale_id}"
                cur_paid = sale["paid_amount"] or 0.0
                g_total = sale["grand_total"] or sale["total_amount"]
                new_paid = round(cur_paid + amount, 2)
                new_bal = max(0.0, round(g_total - new_paid, 2))
                new_status = "paid" if new_bal <= 0.01 else "partial"
                
                cursor.execute("INSERT INTO invoice_payments (sale_id, invoice_no, party_name, date, amount, payment_mode, notes, created_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                               (sale_id, inv_no, party, today_str, amount, mode, f"Voice: {data.get('transcription')}", user_name))
                cursor.execute("UPDATE sales_records SET paid_amount = ?, balance_amount = ?, payment_status = ? WHERE id = ?",
                               (new_paid, new_bal, new_status, sale_id))
                cursor.execute("INSERT INTO party_payments (party_name, party_type, payment_type, date, amount, payment_mode, notes, created_by) VALUES (?, 'polish_buyer', 'received', ?, ?, ?, ?, ?)",
                               (party, today_str, amount, mode, f"Voice: {inv_no} payment", user_name))
                if mode.lower() == 'cash':
                    cursor.execute("INSERT INTO rojmel (date, month_year, type, party_name, category, amount, notes, created_by) VALUES (?, ?, 'aavak', ?, 'customer_payment', ?, ?, ?)",
                                   (today_str, month_year, party, amount, f"Cash received for {inv_no}", user_name))
                conn.commit()
                conn.close()
                
                reply = f"""🎙️ *Payment Installment Recorded!*

🗣️ *Spoken:* "{data.get('transcription')}"
✅ *Party:* {party}
🔹 *Ref No:* `{inv_no}`
🔹 *Amount Received:* ₹{amount:,.2f} ({mode})
🔹 *Remaining Balance:* ₹{new_bal:,.2f}
"""
                bot.reply_to(message, reply, parse_mode="Markdown")

                return

        elif action == "new_rough_lot":
            lot_no = data.get("lot_no") or f"LOT-{datetime.now().strftime('%m%d-%H%M')}"
            carats = float(data.get("carats") or 0)
            rate = float(data.get("rate") or 0)
            chhadti = float(data.get("chhadti") or 50.0)
            party = data.get("party_name") or "Rough Supplier"
            
            total_amount = round(carats * rate, 2)
            est_pcs = int(round(carats * chhadti))
            est_polish_carat = round((carats * 30.0) / 100.0, 2)
            est_total_labour = round(est_pcs * 40.0, 2)
            est_cost_per_ct = round((total_amount + est_total_labour) / est_polish_carat, 2) if est_polish_carat > 0 else 0
            
            cursor.execute('''
            INSERT INTO rough_lots (
                lot_no, date, party_name, rough_carat, rate, chhadti, total_rough_amount,
                est_pcs, est_polish_carat, est_yield_pct, est_labour_rate, est_total_labour, est_polish_cost_per_ct,
                status, notes, created_by
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 30.0, 40.0, ?, ?, 'in_process', ?, ?)
            ''', (lot_no, today_str, party, carats, rate, chhadti, total_amount, est_pcs, est_polish_carat, est_total_labour, est_cost_per_ct, f"Voice: {data.get('transcription')}", user_name))
            
            conn.commit()
            conn.close()
            log_audit(user_name, "CREATE", "rough_lot", lot_no, f"Voice added rough lot: {lot_no} ({carats} ct @ ₹{rate})")
            
            reply = f"""🎙️ *Rough Lot Created via Voice!*

🗣️ *Spoken:* "{data.get('transcription')}"
✅ *Lot No:* `{lot_no}`
🔹 *Party:* {party}
🔹 *Weight:* {carats} ct @ ₹{rate}
🔹 *Chhadti:* {chhadti} ({est_pcs:,} Pcs)
🔹 *Total Amount:* ₹{total_amount:,.2f}
"""
            bot.reply_to(message, reply, parse_mode="Markdown")

            
        elif action == "labour_payment":
            amount = float(data.get("amount") or 0)
            lot_no = data.get("lot_no") or "General Labour"
            
            cursor.execute('''
            INSERT INTO labour_payments (lot_no, date, amount, payment_mode, notes, created_by)
            VALUES (?, ?, ?, 'Cash', ?, ?)
            ''', (lot_no, today_str, amount, f"Voice: {data.get('transcription')}", user_name))
            
            cursor.execute('''
            INSERT INTO rojmel (date, month_year, type, party_name, category, amount, notes, created_by)
            VALUES (?, ?, 'javak', 'Labour Payment', 'labour', ?, ?, ?)
            ''', (today_str, month_year, amount, f"Voice labour payment - {lot_no}", user_name))
            
            conn.commit()
            conn.close()
            log_audit(user_name, "CREATE", "labour_payments", lot_no, f"Voice paid labour: ₹{amount}")
            
            reply = f"""🎙️ *Labour Payment Recorded!*

🗣️ *Spoken:* "{data.get('transcription')}"
✅ *Amount Paid:* ₹{amount:,.2f} (Cash)
🔹 *Ref:* {lot_no}
"""
            bot.reply_to(message, reply, parse_mode="Markdown")

            
        elif action in ["rojmel_expense", "rojmel_income"]:
            amount = float(data.get("amount") or 0)
            r_type = "kharcho" if action == "rojmel_expense" else "aavak"
            notes = data.get("notes") or data.get("transcription")
            party = data.get("party_name") or "General"
            
            cursor.execute('''
            INSERT INTO rojmel (date, month_year, type, party_name, category, amount, notes, created_by)
            VALUES (?, ?, ?, ?, 'expense', ?, ?, ?)
            ''', (today_str, month_year, r_type, party, amount, notes, user_name))
            
            conn.commit()
            conn.close()
            log_audit(user_name, "CREATE", "rojmel", "voice", f"Voice cashbook entry: {r_type} ₹{amount}")
            
            reply = f"""🎙️ *Cashbook Entry Saved!*

🗣️ *Spoken:* "{data.get('transcription')}"
✅ *Amount:* ₹{amount:,.2f} ({'Expense' if r_type == 'kharcho' else 'Income'})
"""
            bot.reply_to(message, reply, parse_mode="Markdown")

        else:
            conn.close()
            bot.reply_to(message, f"🗣️ Heard: \"{data.get('transcription')}\"\n⚠️ Could not identify a specific transaction.")
            
    except Exception as e:
        bot.reply_to(message, f"❌ Error processing voice note: {str(e)}")

def execute_parsed_erp_action(data: dict, raw_text: str, user_name: str) -> str:
    action = data.get("action")
    today_str = datetime.now().strftime("%Y-%m-%d")
    month_year = today_str[:7]
    location = data.get("location") or "surat_safe"
    if "navsari" in location.lower() or "navsari" in raw_text.lower():
        location = "navsari_safe"
    elif "surat" in location.lower() or "surat" in raw_text.lower():
        location = "surat_safe"
    loc_label = "નવસારી સેફ (Navsari Safe)" if location == "navsari_safe" else "સુરત સેફ (Surat Safe)"

    conn = get_db()
    cursor = conn.cursor()

    if action == "new_rough_lot":
        lot_no = data.get("lot_no") or f"LOT-{datetime.now().strftime('%m%d-%H%M')}"
        carats = float(data.get("carats") or 0)
        rate = float(data.get("rate") or 0)
        chhadti = float(data.get("chhadti") or 50.0)
        party = data.get("party_name") or "Market Rough"
        broker = data.get("broker_name") or ""
        if carats <= 0 or rate <= 0:
            conn.close()
            return "⚠️ Carats અથવા Rate સમજાયો નહીં. દા.ત. લખો: `lot 115 rough 100 ct 2500 bhav 50 chhadti`"
        tot_rough = round(carats * rate, 2)
        est_pcs = int(data.get("pieces") or round(carats * chhadti))
        est_pol = round(carats * 0.30, 2)
        est_lab = round(est_pcs * 40.0, 2)
        est_cost = round((tot_rough + est_lab) / (est_pol or 1), 2)
        cursor.execute("""
            INSERT INTO rough_lots (
                lot_no, date, party_name, broker_name, rough_carat, rate, chhadti, total_rough_amount,
                est_pcs, est_polish_carat, est_yield_pct, est_labour_rate, est_total_labour, est_polish_cost_per_ct,
                status, terms_days, paid_amount, balance_amount, payment_status, notes, created_by, sold_status, is_real_app2
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 30.0, 40.0, ?, ?, 'in_process', 30, 0.0, ?, 'unpaid', ?, ?, 'available', 0)
        """, (lot_no, today_str, party, broker, carats, rate, chhadti, tot_rough, est_pcs, est_pol, est_lab, est_cost, tot_rough, f"Telegram: {raw_text}", user_name))
        conn.commit()
        conn.close()
        broker_str = f" | દલાલ: {broker}" if broker else ""
        return f"✅ *App 1 & 2 માં રફ લોટ ઉમેરાયો!*\n🔹 Lot: `{lot_no}` ({party}{broker_str})\n🔹 વજન: {carats} ct @ ₹{rate:,.0f} (ચઢતી: {chhadti})\n🔹 કુલ રકમ: ₹{tot_rough:,.0f} | અંદાજ નંગ: {est_pcs:,}"

    elif action == "new_polish_purchase":
        carats = float(data.get("carats") or 0)
        rate = float(data.get("rate") or 0)
        party = data.get("party_name") or "Market Supplier"
        broker = data.get("broker_name") or ""
        pcs = int(data.get("pieces") or 0)
        terms_days = int(data.get("terms_days") or 30)
        if carats <= 0 or rate <= 0:
            conn.close()
            return "⚠️ પોલિશ ખરીદી માટે વજન અને ભાવ જરૂરી છે. દા.ત. `me 15000 na bhav thi 20 carat mal dineshbhai pasethi lidho`"
        tot_cost = round(carats * rate, 2)
        try:
            due_date = (datetime.strptime(today_str, "%Y-%m-%d") + timedelta(days=terms_days)).strftime("%Y-%m-%d")
        except Exception:
            due_date = today_str
        clean_p = "".join([c for c in party if c.isalnum()]).upper()[:6] or "SUPP"
        lot_no = data.get("lot_no") or f"PUR-{today_str.replace('-','')}-{clean_p}"
        cursor.execute("""
            INSERT INTO kv_inventory (
                lot_no, inward_date, month_year, total_pcs, polish_carat, labour_cost_per_pc,
                rough_cost_share, total_cost, sold_pcs, sold_carats, remaining_pcs, remaining_carat,
                status, party_name, broker_name, paid_amount, balance_amount, payment_status, terms_days, due_date, created_by
            ) VALUES (?, ?, ?, ?, ?, 50.0, ?, ?, 0, 0.0, ?, ?, 'available', ?, ?, 0.0, ?, 'unpaid', ?, ?, ?)
        """, (lot_no, today_str, month_year, pcs, carats, rate, tot_cost, pcs, carats, party, broker, tot_cost, terms_days, due_date, user_name))
        conn.commit()
        conn.close()
        broker_txt = f" | દલાલ: {broker}" if broker else ""
        return f"✅ *App 4 પોલિશ હીરા ખરીદી નોંધાઈ!*\n🔹 Lot: `{lot_no}` ({party}{broker_txt})\n🔹 વજન: {carats:.2f} ct @ ₹{rate:,.0f} = *₹{tot_cost:,.0f}*\n📅 મુદત: {terms_days} દિવસ (Due: {due_date})\n📦 હાજર સ્ટોકમાં ઓટો ઉમેરાઈ ગયો!"

    elif action == "new_sale":
        carats = float(data.get("carats") or 0)
        rate = float(data.get("rate") or 0)
        party = data.get("customer_party") or data.get("party_name") or "Customer"
        broker = data.get("broker_name") or ""
        terms_days = int(data.get("terms_days") or 30)

        # Detect discount percentage e.g. (-9) or (-9%) or (-7.5) in raw_text or data
        disc_pct = float(data.get("discount_pct") or 0.0)
        if disc_pct == 0.0:
            disc_match = re.search(r'\(\s*([+-]?\d+(?:\.\d+)?)\s*%?\s*\)', raw_text)
            if disc_match:
                try:
                    disc_pct = float(disc_match.group(1))
                except Exception:
                    pass

        effective_rate = round(rate * (1.0 + disc_pct / 100.0), 2) if disc_pct != 0.0 else rate

        if carats <= 0 or rate <= 0:
            conn.close()
            return "⚠️ વેચાણ માટે વજન અને ભાવ જરૂરી છે. દા.ત. `20 carat mal 19000 na bhave amitbhai kanpur ne vechyo 30 divas due ma`"
        try:
            due_date = (datetime.strptime(today_str, "%Y-%m-%d") + timedelta(days=terms_days)).strftime("%Y-%m-%d")
        except Exception:
            due_date = today_str
        tip = 0.02
        billed_carats = max(0.0, round(carats - tip, 2))
        tot_amt = round(billed_carats * effective_rate, 2)
        dalali_pct = float(data.get("dalali_pct") or 1.0)
        dalali_amt = round((tot_amt * dalali_pct) / 100.0, 2)
        net_in_hand = round(tot_amt - dalali_amt, 2)
        clean_cust = "".join([c for c in party if c.isalnum()]).upper()[:4] or "CUST"
        marking = data.get("packet_marking") or data.get("lot_no") or f"{clean_cust}-{carats:.2f}CT"
        inv_no = f"INV-{today_str.replace('-','')}-{datetime.now().strftime('%H%M')}"
        pcs = int(data.get("pieces") or 0)
        rate_pc = round(tot_amt / pcs, 2) if pcs > 0 else 70.0
        actual_rate_per_ct = round(net_in_hand / carats, 2) if carats > 0 else effective_rate

        cursor.execute("""
            INSERT INTO sales_records (
                sale_type, invoice_no, lot_no, date, month_year, customer_party, broker_name,
                carats, pcs, rate_per_pc, rate_per_carat, total_amount, grand_total, terms_days, due_date,
                paid_amount, balance_amount, payment_status, notes, created_by,
                original_carats, billed_carats, tip_kapat_carats, dalali_pct, dalali_amount, net_in_hand_amount, actual_rate_per_carat, packet_marking
            ) VALUES (
                'cash_memo', ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?, ?, ?, ?,
                0.0, ?, 'unpaid', ?, ?,
                ?, ?, ?, ?, ?, ?, ?, ?
            )
        """, (inv_no, marking, today_str, month_year, party, broker, carats, pcs, rate_pc, effective_rate, tot_amt, tot_amt, terms_days, due_date, tot_amt, f"Telegram Sale: {raw_text}", user_name, carats, billed_carats, tip, dalali_pct, dalali_amt, net_in_hand, actual_rate_per_ct, marking))
        conn.commit()
        conn.close()
        broker_txt = f" | દલાલ: {broker}" if broker else ""
        disc_txt = f" ({disc_pct:+.0f}% ડિસ્કાઉન્ટ બાદ ભાવ: ₹{effective_rate:,.0f})" if disc_pct != 0 else ""
        return f"✅ *App 4 હીરા વેચાણ (Sale) નોંધાયું!*\n👤 ગ્રાહક: *{party}*{broker_txt}\n🔹 અસલ વજન: {carats:.2f} ct (ટીપ કાપ બાદ બિલ વજન: {billed_carats:.2f} ct)\n🔹 ભાવ: ₹{rate:,.0f}/ct{disc_txt} | *કુલ બિલ: ₹{tot_amt:,.0f}*\n💸 દલાલી (૧%): ₹{dalali_amt:,.0f} (હાથમાં નેટ: ₹{net_in_hand:,.0f})\n📅 મુદત: {terms_days} દિવસ (Due: {due_date})\n📌 ઉઘરાણી લિસ્ટમાં ઓટો ઉમેરાઈ ગયું!"

    elif action == "rough_payment":
        amount = float(data.get("amount") or 0)
        lot_q = data.get("lot_no") or ""
        party_q = data.get("party_name") or ""
        if amount <= 0:
            conn.close()
            return "⚠️ રકમ લખો. દા.ત. `lot 3 rough payment 50000 navsari safe`"
        if lot_q:
            cursor.execute("SELECT * FROM rough_lots WHERE lot_no LIKE ? ORDER BY id DESC LIMIT 1", (f"%{lot_q}%",))
        else:
            cursor.execute("SELECT * FROM rough_lots WHERE party_name LIKE ? AND COALESCE(balance_amount, total_rough_amount) > 0 ORDER BY id ASC LIMIT 1", (f"%{party_q}%",))
        lot = cursor.fetchone()
        if not lot:
            conn.close()
            return f"⚠️ રફ લોટ `{lot_q or party_q}` મળ્યો નહીં."
        tot_r = float(lot["total_rough_amount"] or 0)
        new_paid = round(float(lot["paid_amount"] or 0) + amount, 2)
        new_bal = round(max(0.0, tot_r - new_paid), 2)
        st = "paid" if new_bal <= 1 else "partial"
        cursor.execute("UPDATE rough_lots SET paid_amount=?, balance_amount=?, payment_status=? WHERE id=?", (new_paid, new_bal, st, lot["id"]))
        cursor.execute("""
            INSERT INTO rojmel (date, month_year, type, party_name, category, amount, location, notes, app_scope, ref_type, ref_id, created_by)
            VALUES (?, ?, 'javak', ?, 'rough_payment', ?, ?, ?, 'factory', 'rough_payment', ?, ?)
        """, (today_str, month_year, lot["party_name"], amount, location, f"Telegram Rough Pay: Lot {lot['lot_no']}", lot["id"], user_name))
        conn.commit()
        conn.close()
        return f"✅ *App 1 & 2 રફ પેમેન્ટ નોંધાયું!*\n🔹 Lot: `{lot['lot_no']}` ({lot['party_name']})\n💸 ચૂકવેલ: ₹{amount:,.0f} ({loc_label})\n📌 બાકી: ₹{new_bal:,.0f} (App 2 જાવકમાં ઓટો જમા)"

    elif action == "purchase_payment":
        amount = float(data.get("amount") or 0)
        lot_q = data.get("lot_no") or ""
        if amount <= 0:
            conn.close()
            return "⚠️ રકમ લખો. દા.ત. `shailesh ne 100000 apya lot 2 surat safe`"
        if lot_q:
            cursor.execute("SELECT * FROM kv_inventory WHERE lot_no LIKE ? AND COALESCE(balance_amount, total_cost) > 0 ORDER BY id DESC LIMIT 1", (f"%{lot_q}%",))
        else:
            cursor.execute("SELECT * FROM kv_inventory WHERE COALESCE(balance_amount, total_cost) > 0 ORDER BY id ASC LIMIT 1")
        inv = cursor.fetchone()
        if not inv:
            conn.close()
            return "⚠️ બાકી પેમેન્ટ વાળો કોઈ ખરીદી લોટ મળ્યો નહીં."
        tot_c = float(inv["total_cost"] or 0)
        new_paid = round(float(inv["paid_amount"] or 0) + amount, 2)
        new_bal = round(max(0.0, tot_c - new_paid), 2)
        st = "paid" if new_bal <= 1 else "partial"
        party = inv["party_name"] or "Factory (Shailesh)"
        cursor.execute("UPDATE kv_inventory SET paid_amount=?, balance_amount=?, payment_status=? WHERE id=?", (new_paid, new_bal, st, inv["id"]))
        cursor.execute("""
            INSERT INTO rojmel (date, month_year, type, party_name, category, amount, location, notes, app_scope, ref_type, ref_id, created_by)
            VALUES (?, ?, 'javak', ?, 'payment_to_party', ?, ?, ?, 'kamlesh', 'purchase_payment', ?, ?)
        """, (today_str, month_year, party, amount, location, f"Telegram Purchase Pay: Lot {inv['lot_no']}", inv["id"], user_name))
        is_fac = bool(inv["lot_id"] or "shailesh" in party.lower() or "factory" in party.lower())
        if is_fac:
            cursor.execute("""
                INSERT INTO rojmel (date, month_year, type, party_name, category, amount, location, notes, app_scope, ref_type, ref_id, created_by)
                VALUES (?, ?, 'aavak', 'Kamleshbhai (Trading)', 'kamlesh_payment', ?, ?, ?, 'factory', 'purchase_payment', ?, ?)
            """, (today_str, month_year, amount, location, f"Telegram કમલેશ પેમેન્ટ જમા: Lot {inv['lot_no']}", inv["id"], user_name))
        conn.commit()
        conn.close()
        return f"✅ *3-તરફી ઓટો સિંક પેમેન્ટ!*\n🔹 Lot: `{inv['lot_no']}` ({party})\n💸 ચૂકવેલ: ₹{amount:,.0f} ({loc_label})\n📌 બાકી: ₹{new_bal:,.0f}\n🔄 App 4 જાવક + App 2 લોટ Credit + App 2 આવકમાં ઓટો જમા!"

    elif action == "sale_receipt":
        amount = float(data.get("amount") or 0)
        party = data.get("party_name") or "Customer"
        cursor.execute("SELECT * FROM sales_records WHERE customer_party LIKE ? AND COALESCE(balance_amount, total_amount) > 1 ORDER BY due_date ASC LIMIT 1", (f"%{party}%",))
        sale = cursor.fetchone()
        if sale:
            tot = float(sale["total_amount"] or sale["grand_total"] or 0)
            new_paid = round(float(sale["paid_amount"] or 0) + amount, 2)
            new_bal = round(max(0.0, tot - new_paid), 2)
            st = "paid" if new_bal <= 1 else "partial"
            cursor.execute("UPDATE sales_records SET paid_amount=?, balance_amount=?, payment_status=? WHERE id=?", (new_paid, new_bal, st, sale["id"]))
            cursor.execute("""
                INSERT INTO rojmel (date, month_year, type, party_name, category, amount, location, notes, app_scope, ref_type, ref_id, created_by)
                VALUES (?, ?, 'aavak', ?, 'party_payment', ?, ?, ?, 'kamlesh', 'sale_receipt', ?, ?)
            """, (today_str, month_year, sale["customer_party"], amount, location, f"Telegram Sale Receipt: {sale['lot_no']}", sale["id"], user_name))
            conn.commit()
            conn.close()
            return f"✅ *App 4 ઉઘરાણી જમા!*\n👤 Party: {sale['customer_party']}\n💰 જમા: ₹{amount:,.0f} ({loc_label})\n📌 બાકી ઉઘરાણી: ₹{new_bal:,.0f}"
        else:
            cursor.execute("""
                INSERT INTO rojmel (date, month_year, type, party_name, category, amount, location, notes, app_scope, created_by)
                VALUES (?, ?, 'aavak', ?, 'party_payment', ?, ?, ?, 'kamlesh', ?)
            """, (today_str, month_year, party, amount, location, f"Telegram Aavak: {raw_text}", user_name))
            conn.commit()
            conn.close()
            return f"✅ *App 4 આવક માં જમા!*\n👤 Party: {party} | ₹{amount:,.0f} ({loc_label})"

    elif action == "karigar_entry":
        kname = data.get("party_name") or "Karigar"
        proc = data.get("process_type") or "તળિયા"
        pcs = int(data.get("pieces") or 0)
        rate = float(data.get("rate") or 0)
        amt = float(data.get("amount") or (pcs * rate))
        paid = float(data.get("paid_amount") or 0)
        if amt <= 0 and paid > 0:
            proc = "કારીગર ઉપાડ"
        bal = round(amt - paid, 2)
        cursor.execute("""
            INSERT INTO karigar_entries (date, karigar_name, process_type, lot_no, pcs, rate_per_pc, amount, paid_amount, balance, payment_mode, notes, created_by)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'cash', ?, ?)
        """, (today_str, kname, proc, data.get("lot_no") or "", pcs, rate, amt, paid, bal, f"Telegram: {raw_text}", user_name))
        kid = cursor.lastrowid
        if paid > 0:
            cursor.execute("""
                INSERT INTO rojmel (date, month_year, type, party_name, category, amount, location, notes, app_scope, ref_type, ref_id, created_by)
                VALUES (?, ?, 'javak', ?, 'labour_charge', ?, 'navsari_safe', ?, 'factory', 'karigar_payment', ?, ?)
            """, (today_str, month_year, kname, paid, f"Labour Charge (App 3 Telegram): {proc}", kid, user_name))
        conn.commit()
        conn.close()
        return f"✅ *App 3 કારીગર એન્ટ્રી નોંધાઈ!*\n👷 {kname} ({proc}) | કામ: ₹{amt:,.0f} | ચૂકવેલ: ₹{paid:,.0f}\n🔄 ચૂકવેલ રકમ App 2 જાવક (Labour Charge) માં ઓટો જમા!"

    elif action == "factory_expense_or_upad":
        amount = float(data.get("amount") or 0)
        sub_type = data.get("sub_type") or "kharcho"
        partner = data.get("partner_name") or ""
        party = data.get("party_name") or partner or "Factory Expense"
        cat = data.get("category") or sub_type
        cursor.execute("""
            INSERT INTO rojmel (date, month_year, type, party_name, partner_name, category, amount, location, notes, app_scope, created_by)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'factory', ?)
        """, (today_str, month_year, sub_type, party, partner, cat, amount, location, f"Telegram: {raw_text}", user_name))
        conn.commit()
        conn.close()
        return f"✅ *App 2 ફેક્ટરી રોજમેળમાં એન્ટ્રી!*\n🏷️ {party} ({cat})\n💸 ₹{amount:,.0f} ({loc_label})"

    elif action == "safe_cash":
        amount = float(data.get("amount") or 0)
        safe_act = data.get("safe_action") or "deposit"
        if safe_act == "transfer":
            from_s = data.get("from_safe") or "surat_safe"
            to_s = data.get("to_safe") or "navsari_safe"
            cursor.execute("INSERT INTO rojmel (date, month_year, type, party_name, category, amount, location, notes, app_scope, created_by) VALUES (?, ?, 'javak', ?, 'safe_transfer_out', ?, ?, ?, 'kamlesh', ?)",
                           (today_str, month_year, f"Transfer to {to_s}", amount, from_s, f"Telegram Transfer: {raw_text}", user_name))
            cursor.execute("INSERT INTO rojmel (date, month_year, type, party_name, category, amount, location, notes, app_scope, created_by) VALUES (?, ?, 'aavak', ?, 'safe_transfer_in', ?, ?, ?, 'kamlesh', ?)",
                           (today_str, month_year, f"Received from {from_s}", amount, to_s, f"Telegram Transfer: {raw_text}", user_name))
            conn.commit()
            conn.close()
            return f"✅ *સેફ ટ્રાન્સફર નોંધાયું!*\n🔄 {from_s} ➔ {to_s} | ₹{amount:,.0f}"
        else:
            r_type = "aavak" if safe_act == "deposit" else "javak"
            cat = "safe_deposit" if safe_act == "deposit" else "safe_withdraw"
            cursor.execute("INSERT INTO rojmel (date, month_year, type, party_name, category, amount, location, notes, app_scope, created_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'kamlesh', ?)",
                           (today_str, month_year, r_type, f"Safe Cash ({loc_label})", cat, amount, location, f"Telegram: {raw_text}", user_name))
            conn.commit()
            conn.close()
            return f"✅ *સેફ કેશ એન્ટ્રી!*\n🏦 {loc_label} | ₹{amount:,.0f} ({'જમા' if r_type=='aavak' else 'ઉપાડ'})"

    elif action == "kamlesh_aavak_javak":
        amount = float(data.get("amount") or 0)
        r_type = data.get("sub_type") or "javak"
        party = data.get("party_name") or "Kamlesh Dobariya"
        cat = data.get("category") or ("partner_upad" if r_type == "upad" else "payment_to_party")
        partner = "Kamlesh" if r_type == "upad" else ""
        cursor.execute("""
            INSERT INTO rojmel (date, month_year, type, party_name, partner_name, category, amount, location, notes, app_scope, created_by)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'kamlesh', ?)
        """, (today_str, month_year, r_type, party, partner, cat, amount, location, f"Telegram: {raw_text}", user_name))
        conn.commit()
        conn.close()
        return f"✅ *App 4 {'આવક' if r_type=='aavak' else 'જાવક'} માં એન્ટ્રી!*\n👤 {party} | ₹{amount:,.0f} ({loc_label})"

    conn.close()
    return None

# --- SMART NATURAL TEXT & CONFIRMATION HANDLER ---
@bot.message_handler(func=lambda m: True)
def handle_text(message):
    text = (message.text or "").strip()
    if not text or text.startswith("/"):
        return

    # Quick PIN Login Detection: If user simply types '1234' or '7777'
    if text in ["1234", "7777"]:
        message.text = f"/login {text}"
        handle_user_auth(message)
        return

    user_sess = get_user_session(message)
    user_name = user_sess["full_name"]
    chat_id = message.chat.id
    text_lower = text.lower().strip()

    # 1. Check if user is confirming or modifying a pending slip photo
    if chat_id in PENDING_CONFIRMATIONS:
        pending = PENDING_CONFIRMATIONS[chat_id]
        if text_lower in ["હા", "ha", "haa", "yes", "y", "confirm", "ok", "done", "barabar", "બરાબર", "save", "સેવ"]:
            del PENDING_CONFIRMATIONS[chat_id]
            bot.send_chat_action(chat_id, 'typing')
            reply = execute_parsed_erp_action(pending, "Slip Photo Confirmation", user_name)
            bot.reply_to(message, f"✅ *ચિઠ્ઠીની એન્ટ્રી કન્ફર્મ થઈને સેવ થઈ ગઈ!*\n\n{reply}", parse_mode="Markdown")
            return
        elif text_lower in ["ના", "na", "no", "n", "cancel", "radd", "રદ", "close", "નથી"]:
            del PENDING_CONFIRMATIONS[chat_id]
            bot.reply_to(message, "❌ *ચિઠ્ઠીની એન્ટ્રી રદ કરવામાં આવી છે.* કોઈ પણ ડેટા સેવ થયો નથી.")
            return
        elif any(k in text_lower for k in ["ct", "carat", "vajan", "bhav", "rate", "lot", "party", "baki", "nang"]):
            # User is giving a correction to the pending photo!
            bot.send_chat_action(chat_id, 'typing')
            merge_prompt = f"""
            Original JSON: {json.dumps(pending)}
            User correction in Gujarati/English: "{text}"
            Update the JSON fields with the user's correction (e.g. carats, rate, party_name, broker_name, pieces, etc.).
            Return strict JSON ONLY (no markdown).
            """
            try:
                m_resp = ai_model.generate_content(merge_prompt)
                clean_m = m_resp.text.strip().replace("```json", "").replace("```", "").strip()
                updated_data = json.loads(clean_m)
                PENDING_CONFIRMATIONS[chat_id] = updated_data

                carats = float(updated_data.get("carats") or 0)
                rate = float(updated_data.get("rate") or 0)
                amount = float(updated_data.get("amount") or (carats * rate))
                lot_no = updated_data.get("lot_no") or "LOT-XXX"
                party = updated_data.get("party_name") or "Market Rough"
                broker = updated_data.get("broker_name") or "નથી"

                revised = f"""✏️ *સુધારેલી વિગત:*
────────────────────
🔹 *લોટ નં:* `{lot_no}`
🔹 *પાર્ટી:* {party}
🔹 *દલાલ:* {broker}
🔹 *વજન:* {carats:.2f} ct @ ₹{rate:,.0f}
🔹 *કુલ રકમ:* ₹{amount:,.0f}
────────────────────
❓ *શું હવે આ વિગત બરાબર છે? સિસ્ટમમાં સેવ કરવી છે?*
👉 સેવ કરવા લખો: **હા** અથવા **confirm**
👉 રદ કરવા લખો: **ના**"""
                bot.reply_to(message, revised, parse_mode="Markdown")
                return
            except Exception as e:
                print(f"Correction merge error: {e}")

    # 1.1 Multi-turn Context Memory: Check if user is completing a pending partial entry (e.g. providing missing bhav/rate or carats)
    pending = get_pending_entry(chat_id)
    if pending:
        if text_lower in ["ના", "na", "no", "n", "cancel", "radd", "રદ", "close"]:
            clear_pending_entry(chat_id)
            bot.reply_to(message, "❌ *પેન્ડિંગ એન્ટ્રી રદ કરવામાં આવી છે.*")
            return

        # Check if user sent rate or diamond discount: e.g. "Bhav 26850(-9)" or "26850(-9)" or "26850"
        b_rate, disc_pct, eff_rate = parse_diamond_rate_and_discount(text)
        if b_rate and b_rate > 0:
            pending["rate"] = b_rate
            pending["discount_pct"] = disc_pct

        # Check if user sent carats: e.g. "30 ct" or "30 carat"
        ct_match = re.search(r'(\d+(?:\.\d+)?)\s*(?:ct|carat|કેરેટ|વજન)', text, re.IGNORECASE)
        if ct_match:
            try:
                pending["carats"] = float(ct_match.group(1))
            except Exception:
                pass

        act = pending.get("action")
        has_rate = (pending.get("rate") or 0) > 0
        has_carats = (pending.get("carats") or 0) > 0

        if (act in ["new_sale", "new_rough_lot", "new_polish_purchase"] and has_rate and has_carats) or (act and has_rate):
            clear_pending_entry(chat_id)
            bot.send_chat_action(chat_id, 'typing')
            full_raw = f"{pending.get('raw_first_text', '')} | {text}"
            reply = execute_parsed_erp_action(pending, full_raw, user_name)
            if reply:
                bot.reply_to(message, reply, parse_mode="Markdown")
                return
        else:
            save_pending_entry(chat_id, pending)

    # 1.5 Natural Delete / Wipe Requests (e.g. 'test entry delete karo', 'aaj ni badhi j entry delete karo')
    del_keywords = ["delete", "ડીલીટ", "ડિલીટ", "કાઢી નાખો", "હટાવો", "સાફ કરો", "રદ કરો", "કલીયર", "clear", "undo", "remove"]
    is_delete_req = any(k in text_lower for k in del_keywords)

    if is_delete_req:
        # STRICT PERMISSION GUARD: Shaileshbhai / non-admin CANNOT delete!
        if not require_admin(message, user_sess):
            return

        # Kamleshbhai (Admin) Deletion Logic
        today_str = datetime.now().strftime("%Y-%m-%d")
        is_today = any(k in text_lower for k in ["aaj", "આજ", "today", "aajna", "aajni", "આજની", "આજના"])
        is_test_or_all = any(k in text_lower for k in ["test", "ટેસ્ટ", "badhi", "બધી", "all", "tamam", "તમામ"])
        is_last = any(k in text_lower for k in ["last", "chhelli", "છેલ્લી", "આખરી", "recent"])

        # Check if deleting a specific lot: e.g. "lot 115 delete karo" or "lot 2 kadhi nakho"
        lot_match = re.search(r'lot\s*[-#]?\s*([a-zA-Z0-9]+)', text_lower)
        if lot_match and not is_test_or_all and not is_today:
            lot_target = lot_match.group(1).upper()
            message.text = f"/delete_lot {lot_target}"
            delete_specific_lot(message)
            return

        if is_last:
            delete_last_entry(message)
            return

        # Auto-backup first for safety
        import shutil
        bk_path = os.path.join(os.path.dirname(DB_PATH), f"backup_before_delete_{datetime.now().strftime('%Y%m%d_%H%M%S')}.db")
        try:
            shutil.copy2(DB_PATH, bk_path)
        except Exception as e:
            print(f"Backup notice: {e}")

        conn = get_db()
        cursor = conn.cursor()

        if is_today and not ("test" in text_lower or "ટેસ્ટ" in text_lower):
            # Delete only today's entries
            cnt = 0
            tables_with_date = [
                ("rough_lots", "date"),
                ("kv_inventory", "inward_date"),
                ("sales_records", "date"),
                ("rojmel", "date"),
                ("karigar_entries", "date"),
                ("labour_payments", "date"),
                ("party_payments", "date"),
                ("invoice_payments", "date")
            ]
            for tbl, dcol in tables_with_date:
                try:
                    cursor.execute(f"SELECT count(*) FROM {tbl} WHERE {dcol} = ?", (today_str,))
                    cnt += cursor.fetchone()[0]
                    cursor.execute(f"DELETE FROM {tbl} WHERE {dcol} = ?", (today_str,))
                except Exception:
                    pass
            conn.commit()
            conn.close()
            bot.reply_to(message, f"🗑️ *આજની બધી એન્ટ્રીઓ ({today_str}) ડિલીટ કરી દેવામાં આવી છે!*\n\n❌ કુલ {cnt} રેકોર્ડ હટાવ્યા.\n🛡️ સુરક્ષા માટે અગાઉનો બેકઅપ આપોઆપ લેવાઈ ગયો છે.\n👤 અધિકૃત: {user_name}", parse_mode="Markdown")
            return
        elif is_test_or_all or "test entry" in text_lower or "ટેસ્ટ એન્ટ્રી" in text_lower:
            # Wipe all test entries
            tables = [
                "rough_lots", "kv_inventory", "sales_records", "rojmel",
                "karigar_entries", "fixed_assets", "labour_payments",
                "party_payments", "invoice_payments", "jangad_memo", "audit_logs", "monthly_rollovers"
            ]
            for tbl in tables:
                try:
                    cursor.execute(f"DELETE FROM {tbl}")
                except Exception:
                    pass
            try:
                cursor.execute("DELETE FROM sqlite_sequence")
            except Exception:
                pass
            conn.commit()
            conn.close()
            bot.reply_to(message, f"🧹 *બધી જ ટેસ્ટ એન્ટ્રીઓ સંપૂર્ણ સાફ (0 Records) થઈ ગઈ છે!*\n\n🛡️ સુરક્ષા માટે અગાઉનો બેકઅપ સેવ કરી લીધો છે.\nહવે તમારો ચોપડો ૧૦૦% કોરો અને નવો છે.\n👤 અધિકૃત: {user_name}", parse_mode="Markdown")
            return
        else:
            conn.close()
            guide = (
                "🗑️ *કમલેશભાઈ, કઈ એન્ટ્રી ડિલીટ કરવી છે?*\n\n"
                "તમે આ રીતે સરળ ગુજરાતીમાં લખી શકો છો:\n"
                "• `આજની બધી એન્ટ્રી ડિલીટ કરો` (માત્ર આજની એન્ટ્રીઓ સાફ થશે)\n"
                "• `બધી ટેસ્ટ એન્ટ્રી સાફ કરો` (સંપૂર્ણ નવો ચોપડો)\n"
                "• `છેલ્લી એન્ટ્રી ડિલીટ કરો` (છેલ્લે દાખલ થયેલી એક એન્ટ્રી)\n"
                "• `lot 115 ડિલીટ કરો` (કોઈ ચોક્કસ લોટ હટાવવા)\n"
                "• `/delete_sale અમિતભાઈ` (વેચાણ બિલ હટાવવા)"
            )
            bot.reply_to(message, guide, parse_mode="Markdown")
            return

    # 2. Regular Smart Natural Text Auto-Sync
    bot.send_chat_action(message.chat.id, 'typing')

    prompt = f"""
You are the AI Accountant for Krishnashray Jewels (Diamond Factory & Trading ERP).
Classify this Gujarati/Hinglish/English message into STRICT JSON ONLY (no markdown, no explanation):

Message: "{text}"

Special Diamond Market Rules:
- When a rate is given with discount like "26850(-9)" or "26850(9)" or "26850 -9%", extract rate: 26850 and discount_pct: -9.
- If user describes selling diamonds (e.g. "30 carat mal me Manojbhai hastak punavali party ne 10 divas ni due ma vechyo che") but omits rate/bhav, STILL classify as "new_sale" with rate: 0.
- If user describes buying rough but omits rate, STILL classify as "new_rough_lot" with rate: 0.

Possible actions:
1. "new_rough_lot" -> rough diamond purchase (App 1 & 2). Example: "lot 115 rough 100 ct 2500 bhav 50 chhadti party maheshbhai dalal kishorbhai". Extract: lot_no, party_name, broker_name, carats, rate, chhadti, pieces
2. "new_polish_purchase" -> buying ready polish diamonds (App 4). Example: "me 15000 na bhav thi 20 carat mal aaje dineshbhai pasethi aaje lidho". Extract: party_name, broker_name, carats, rate, pieces, terms_days (default 30)
3. "new_sale" -> selling polish diamonds to buyer/customer (App 4 Sales Register & Ugharani). Example: "me aaje 20 carat mal 19000 na bhave amitbhai kanpur vala ne vechyo 30 divas ni due ma" or "30 carat mal me Manojbhai hastak punavali party ne 26850(-9) ma vechyo". Extract: customer_party, broker_name, carats, rate, discount_pct (e.g. -9 if (-9) or (9)), terms_days (default 30)
4. "sale_receipt" -> receiving sales collection/payment from polish buyer (App 4 Ugharani + Aavak). Example: "aaje 500000 nu payment aavyu manoj calcutta pasethi 34 carat je 26500 na bhav thi je sell karyu hatu hatu ne ema" or "ankitbhai pase thi 50000 aavya surat safe". Extract: party_name, amount, location ("navsari_safe" or "surat_safe")
5. "rough_payment" -> paying rough supplier for a rough lot (App 1/2). Example: "lot 3 rough payment 50000 navsari safe". Extract: lot_no, party_name, amount, location ("navsari_safe" or "surat_safe")
6. "purchase_payment" -> Kamlesh paying Shailesh/Factory or outside polish purchase lot (App 4 Javak + App 2 Credit). Example: "shailesh ne 100000 apya lot 2 surat safe". Extract: lot_no, party_name, amount, location
7. "karigar_entry" -> karigar work or karigar upad (App 3: taliya/aathpel/mathala/table/upad). Extract: party_name (karigar), process_type ("તળિયા"|"આઠપેલ"|"મથાળા"|"ટેબલ"|"કારીગર ઉપાડ"), pieces, rate, amount, paid_amount
8. "factory_expense_or_upad" -> App 2 partner upad (Kamlesh/Pappa/Shailesh), 8 fixed staff salaries (Dineshbhai/Dayabhai/Arvindbhai/Maheshbhai/Manojbhai/Weight/Fixing), or factory bills (galaxy_bill, laser_soing_bill, light_bill, saran_manjavanu, new_saran, new_dai, nobel_saman, mal_boil_saman, other_expense). Extract: sub_type ("partner_upad"|"manager_pagar"|"kharcho"), partner_name, party_name, category, amount, location
9. "safe_cash" -> putting cash into or transferring between navsari_safe and surat_safe. Extract: safe_action ("deposit"|"withdraw"|"transfer"), from_safe, to_safe, amount, location
10. "kamlesh_aavak_javak" -> Kamlesh personal upad/kharcho/uchhina in App 4. Extract: sub_type ("aavak"|"javak"|"upad"), party_name, category, amount, location
11. "query" -> if the user is just asking a question or greeting, not recording a transaction.

Output JSON object with "action" and relevant fields only.
"""
    try:
        resp = ai_model.generate_content(prompt)
        clean = resp.text.strip().replace("```json", "").replace("```", "").strip()
        data = json.loads(clean)

        # Check if diamond market rate & discount regex can enhance parsed data
        b_rate, disc_pct, eff_rate = parse_diamond_rate_and_discount(text)
        if b_rate and (not data.get("rate") or data.get("rate") <= 0):
            data["rate"] = b_rate
            data["discount_pct"] = disc_pct
        elif disc_pct != 0 and not data.get("discount_pct"):
            data["discount_pct"] = disc_pct

        act = data.get("action")
        if act == "new_sale":
            carats = float(data.get("carats") or 0)
            rate = float(data.get("rate") or 0)
            if carats > 0 and rate <= 0:
                data["raw_first_text"] = text
                save_pending_entry(chat_id, data)
                cust = data.get("customer_party") or "Customer"
                broker = data.get("broker_name") or ""
                brk_txt = f" (દલાલ: {broker})" if broker else ""
                due = data.get("terms_days") or 30
                reply = (
                    f"⏳ *હીરા વેચાણની વિગત મળી:*\n"
                    f"🔹 વજન: *{carats:.2f} ct*\n"
                    f"🔹 ગ્રાહક: *{cust}*{brk_txt}\n"
                    f"🔹 મુદત: *{due} દિવસ*\n"
                    f"────────────────────\n"
                    f"❓ *માત્ર ભાવ (Rate) બાકી છે!*\n"
                    f"👉 કૃપા કરીને ફક્ત ભાવ લખીને મોકલો.\n"
                    f"_(દા.ત. `26850(-9)` અથવા `ભાવ 26850` લખશો એટલે તરત એન્ટ્રી સેવ થઈ જશે!)_"
                )
                bot.reply_to(message, reply, parse_mode="Markdown")
                return

        elif act == "new_rough_lot":
            carats = float(data.get("carats") or 0)
            rate = float(data.get("rate") or 0)
            if carats > 0 and rate <= 0:
                data["raw_first_text"] = text
                save_pending_entry(chat_id, data)
                party = data.get("party_name") or "Rough Supplier"
                broker = data.get("broker_name") or ""
                brk_txt = f" (દલાલ: {broker})" if broker else ""
                reply = (
                    f"⏳ *રફ ખરીદીની વિગત મળી:*\n"
                    f"🔹 વજન: *{carats:.2f} ct*\n"
                    f"🔹 પાર્ટી: *{party}*{brk_txt}\n"
                    f"────────────────────\n"
                    f"❓ *માત્ર રફનો ભાવ બાકી છે!*\n"
                    f"👉 કૃપા કરીને ભાવ લખીને મોકલો (દા.ત. `ભાવ 2500`)."
                )
                bot.reply_to(message, reply, parse_mode="Markdown")
                return

        if data.get("action") and data["action"] != "query":
            reply = execute_parsed_erp_action(data, text, user_name)
            if reply:
                bot.reply_to(message, reply, parse_mode="Markdown")
                return
        else:
            # Conversational response in natural Gujarati instead of dumping generic help!
            # Check if the user is providing a standalone rate & discount (e.g. "Bhav 26850(-9)" or "26850(-9)" or "26850")
            b_rate, disc_pct, eff_rate = parse_diamond_rate_and_discount(text)
            if b_rate and b_rate > 0:
                disc_txt = f" અને {abs(disc_pct)}% કપાત/લેસ (ચોખ્ખો ભાવ: ₹{eff_rate:,.2f}/ct)" if disc_pct != 0 else f" (ભાવ: ₹{b_rate:,.2f}/ct)"
                # Save as pending so the very next message with party/carats completes the sale!
                save_pending_entry(chat_id, {
                    "action": "new_sale",
                    "rate": b_rate,
                    "discount_pct": disc_pct,
                    "raw_first_text": text
                })
                bot.reply_to(
                    message,
                    f"💎 *ભાવ નોંધાઈ ગયો:* ₹{b_rate:,.2f}{disc_txt}

"
                    f"👉 *હવે ફક્ત વજન અને પાર્ટીનું નામ મોકલો:*
"
                    f"_(દા.ત. `30 carat mal me Manojbhai hastak punavali party ne 10 divas due ma vechyo` લખશો એટલે આ ભાવે તરત એન્ટ્રી સેવ થઈ જશે!)_",
                    parse_mode="Markdown"
                )
                return

            conv_prompt = f"""
            You are "Dost", the personal AI Diamond Accountant for Krishnashray Jewels (Kamlesh Dobariya & Shailesh Bhai) in Navsari/Surat.
            The user sent this conversational message or question: "{text}"
            
            Reply directly, helpfully, and respectfully in natural Gujarati (using diamond market terms).
            - In the diamond market, expressions like "26850(-9)" or "26850(9)" mean ₹26,850 minus 9% discount (net rate ₹24,433.50/ct). NEVER say "9 rupees discount" or "9 rupiya ghatyo"!
            - If they ask about test entry or how to enter data, encourage them with a ready example they can send (e.g. '10 carat mal me vechyo Manojbhai ne 26500 ma' or 'lot 115 rough 100 ct 2500 bhav 50 chhadti').
            - Keep your response brief, friendly, and practical (2 to 4 lines). No generic help dumps.
            """
            try:
                c_resp = ai_model.generate_content(conv_prompt)
                bot.reply_to(message, c_resp.text.strip(), parse_mode="Markdown")
                return
            except Exception:
                pass
    except Exception as e:
        print(f"Telegram AI parse notice: {e}")
        bot.reply_to(message, f"⚠️ એન્ટ્રી નોંધવામાં ક્ષતિ: `{str(e)[:100]}`. કૃપા કરીને વજન અને રકમ સ્પષ્ટ લખીને મોકલો.", parse_mode="Markdown")
        return

    help_msg = (
        "💡 *દોસ્ત, એન્ટ્રી નોંધવા માટે નીચે મુજબ સાદી ભાષામાં લખો:*\n\n"
        "🔸 *હીરા વેચાણ:* `10 carat mal me vechyo Manojbhai ne 26500 ma`\n"
        "🔸 *રફ ખરીદી:* `lot 115 rough 100 ct 2500 bhav 50 chhadti`\n"
        "🔸 *કારીગર કામ:* `rameshbhai taliya 500 pcs 8 bhav`\n"
        "🔸 *ફેક્ટરી ખર્ચ:* `galaxy bill 12000 navsari safe`\n"
        "🔸 *ઉઘરાણી જમા:* `manojbhai pasethi 200000 payment aavyu`\n\n"
        "📋 જોવા માટે: `/stock`, `/daily`, `/memo`, `/ugharani`, `/hisab`"
    )
    bot.reply_to(message, help_msg, parse_mode="Markdown")

if __name__ == '__main__':
    print("Telegram Bot starting in background...")
    bot.infinity_polling()
