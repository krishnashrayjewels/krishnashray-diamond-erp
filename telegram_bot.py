import os
import sys
import re
import json
import base64
import sqlite3
import requests
from datetime import datetime, timedelta
from dotenv import load_dotenv
import telebot
import google.generativeai as genai

ERP_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.append(ERP_DIR)
for env_candidate in [
    os.path.join(ERP_DIR, ".env"),
    os.path.join(os.path.dirname(ERP_DIR), ".env"),
    os.path.join(os.getcwd(), ".env"),
]:
    if os.path.exists(env_candidate):
        load_dotenv(env_candidate, override=False)

import cloud_vault
from database import get_db, log_audit, init_db, DB_FILE
DB_PATH = DB_FILE

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
if not TELEGRAM_BOT_TOKEN:
    print("Error: TELEGRAM_BOT_TOKEN not found in .env")
    sys.exit(1)

bot = telebot.TeleBot(TELEGRAM_BOT_TOKEN)

TEMP_DIR = os.path.join(ERP_DIR, "temp_media")
os.makedirs(TEMP_DIR, exist_ok=True)

def _get_gemini_keys():
    keys = []
    for kname in ["GEMINI_API_KEY", "GOOGLE_API_KEY", "GEMINI_KEY_1", "GEMINI_KEY_2", "GEMINI_KEY_3", "GEMINI_KEY_4"]:
        v = (os.getenv(kname) or "").strip()
        if v and v not in keys:
            keys.append(v)
    return keys

def _extract_json_block(raw_text: str):
    txt = (raw_text or "").strip()
    txt = re.sub(r'^```(?:json)?\s*', '', txt, flags=re.IGNORECASE)
    txt = re.sub(r'\s*```$', '', txt).strip()
    try:
        return json.loads(txt)
    except Exception:
        m = re.search(r'(\{[\s\S]*\}|\[[\s\S]*\])', txt)
        if m:
            return json.loads(m.group(1))
        raise

def ai_generate_text(prompt: str, json_mode: bool = False) -> str:
    """Multi-provider fail-safe text generation: Gemini keys -> Groq fallback."""
    last_err = None
    for gkey in _get_gemini_keys():
        try:
            genai.configure(api_key=gkey)
            model = genai.GenerativeModel("gemini-2.5-flash")
            resp = model.generate_content(prompt)
            out = (resp.text or "").strip()
            if out:
                return out
        except Exception as e:
            last_err = e
            continue

    groq_key = (os.getenv("GROQ_API_KEY") or os.getenv("GROQ_API_KEY_1") or "").strip()
    if groq_key:
        for gmodel in ["openai/gpt-oss-120b", "qwen/qwen3.8-27b", "openai/gpt-oss-20b"]:
            try:
                payload = {
                    "model": gmodel,
                    "messages": [{"role": "user", "content": prompt}],
                    "temperature": 0.1 if json_mode else 0.3,
                }
                if json_mode:
                    payload["response_format"] = {"type": "json_object"}
                r = requests.post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    headers={"Authorization": f"Bearer {groq_key}", "Content-Type": "application/json"},
                    json=payload,
                    timeout=35
                )
                if r.ok:
                    out = r.json()["choices"][0]["message"]["content"].strip()
                    if out:
                        return out
            except Exception as e:
                last_err = e
                continue

    raise RuntimeError(f"AI unavailable ({last_err})")

def ai_generate_vision(image_bytes: bytes, mime_type: str, prompt: str) -> str:
    """Vision analysis with inline bytes across available Gemini keys."""
    last_err = None
    for gkey in _get_gemini_keys():
        try:
            genai.configure(api_key=gkey)
            model = genai.GenerativeModel("gemini-2.5-flash")
            resp = model.generate_content([
                {"mime_type": mime_type or "image/jpeg", "data": image_bytes},
                prompt
            ])
            out = (resp.text or "").strip()
            if out:
                return out
        except Exception as e:
            last_err = e
            continue
    raise RuntimeError(f"Vision AI error ({last_err})")

def ai_transcribe_audio(local_path: str) -> str:
    """Transcribe Gujarati/Hindi/English voice note via Groq Whisper or Gemini."""
    groq_key = (os.getenv("GROQ_API_KEY") or os.getenv("GROQ_API_KEY_1") or "").strip()
    if groq_key:
        try:
            with open(local_path, "rb") as af:
                r = requests.post(
                    "https://api.groq.com/openai/v1/audio/transcriptions",
                    headers={"Authorization": f"Bearer {groq_key}"},
                    files={"file": (os.path.basename(local_path), af, "audio/ogg")},
                    data={"model": "whisper-large-v3", "response_format": "json"},
                    timeout=45
                )
            if r.ok:
                txt = (r.json().get("text") or "").strip()
                if txt:
                    return txt
        except Exception:
            pass

    for gkey in _get_gemini_keys():
        try:
            genai.configure(api_key=gkey)
            gfile = genai.upload_file(local_path)
            model = genai.GenerativeModel("gemini-2.5-flash")
            resp = model.generate_content([gfile, "Transcribe this Gujarati/Hindi/English diamond business voice note accurately into plain text only."])
            out = (resp.text or "").strip()
            if out:
                return out
        except Exception:
            continue
    return ""

# Compatibility proxy for any legacy direct ai_model references
class _AiModelProxy:
    def generate_content(self, content):
        class _R:
            def __init__(self, t):
                self.text = t
        if isinstance(content, str):
            return _R(ai_generate_text(content))
        raise RuntimeError("Use ai_generate_vision/ai_generate_text directly")

ai_model = _AiModelProxy()

# State storage for two-step verification of photos / handwritten slips
PENDING_CONFIRMATIONS = {}  # chat_id -> dict (supports single or multi-item list)
# Multi-turn memory for partial/clarifying entries waiting for missing fields or yes/no
PENDING_PARTIAL_ENTRIES = {}  # chat_id -> dict

def init_chat_memory_tables():
    try:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS pending_sessions (
                chat_id INTEGER PRIMARY KEY,
                data_json TEXT,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS chat_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER NOT NULL,
                role TEXT NOT NULL,
                message TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"init_chat_memory_tables note: {e}")

init_chat_memory_tables()

def parse_diamond_rate_and_discount(text: str):
    """
    Parses diamond market rate expressions like:
    - 26850(-9) or 26850(9) -> rate: 26850, disc: -9% -> eff: 24433.5
    - 26850 (-9%) or 26850 - 9% -> rate: 26850, disc: -9% -> eff: 24433.5
    - 26850(+2) -> rate: 26850, disc: +2% -> eff: 27387
    - 26850 or Bhav 26850 -> rate: 26850, disc: 0% -> eff: 26850
    """
    raw_text = str(text or "")
    m = re.search(r'(\d+(?:\.\d+)?)\s*\(\s*([+-]?\d+(?:\.\d+)?)\s*%?\s*\)', raw_text)
    if m:
        base_rate = float(m.group(1))
        disc_val = float(m.group(2))
        disc_pct = -abs(disc_val) if '+' not in m.group(0) else abs(disc_val)
        eff_rate = round(base_rate * (1.0 + disc_pct / 100.0), 2)
        return base_rate, disc_pct, eff_rate

    m2 = re.search(r'(\d+(?:\.\d+)?)\s*(?:-|less|minus|\s-\s)\s*(\d+(?:\.\d+)?)\s*(?:%|taka)?', raw_text, re.IGNORECASE)
    if m2:
        base_rate = float(m2.group(1))
        disc_val = float(m2.group(2))
        if 0 < disc_val <= 50:
            disc_pct = -abs(disc_val)
            eff_rate = round(base_rate * (1.0 + disc_pct / 100.0), 2)
            return base_rate, disc_pct, eff_rate

    m3 = re.search(r'(?:bhav|rate|ભાવ)\s*[:=]?\s*(\d{3,6}(?:\.\d+)?)', raw_text, re.IGNORECASE)
    if m3:
        base_rate = float(m3.group(1))
        return base_rate, 0.0, base_rate

    if re.fullmatch(r'\s*\d{3,6}(?:\.\d+)?\s*', raw_text):
        base_rate = float(raw_text.strip())
        return base_rate, 0.0, base_rate

    return None, 0.0, None

def save_pending_entry(chat_id: int, data: dict):
    PENDING_PARTIAL_ENTRIES[chat_id] = data
    try:
        conn = get_db()
        cursor = conn.cursor()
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

def append_chat_history(chat_id: int, role: str, message_text: str):
    try:
        clean = (message_text or "").strip()
        if not clean:
            return
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("INSERT INTO chat_history (chat_id, role, message) VALUES (?, ?, ?)", (chat_id, role, clean[:1500]))
        # Keep last 30 rows per chat to stay compact
        cursor.execute("""
            DELETE FROM chat_history
            WHERE chat_id = ? AND id NOT IN (
                SELECT id FROM chat_history WHERE chat_id = ? ORDER BY id DESC LIMIT 30
            )
        """, (chat_id, chat_id))
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"append_chat_history note: {e}")

def get_chat_history(chat_id: int, limit: int = 10) -> str:
    try:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("SELECT role, message FROM chat_history WHERE chat_id = ? ORDER BY id DESC LIMIT ?", (chat_id, limit))
        rows = cursor.fetchall()
        conn.close()
        if not rows:
            return "(No prior conversation)"
        lines = []
        for r in reversed(rows):
            who = "User" if r["role"] == "user" else "Dost(Bot)"
            lines.append(f"{who}: {r['message'][:300]}")
        return "\n".join(lines)
    except Exception:
        return "(No prior conversation)"

def get_live_erp_snapshot() -> str:
    """Compact real-time ERP state from SQLite for answering user questions accurately."""
    try:
        conn = get_db()
        cursor = conn.cursor()
        today_str = datetime.now().strftime("%Y-%m-%d")

        cursor.execute("SELECT COUNT(*) as c, COALESCE(SUM(rough_carat),0) as ct, COALESCE(SUM(balance_amount),0) as bal FROM rough_lots WHERE COALESCE(is_real_app2,0)=1 OR actual_polish_carat>0 OR status IN ('ready','transferred')")
        rl = cursor.fetchone()

        cursor.execute("SELECT lot_no, party_name, rough_carat, rate, chhadti, est_yield_pct, est_polish_carat, terms_days FROM rough_lots ORDER BY id DESC LIMIT 5")
        recent_lots = cursor.fetchall()
        lots_txt = "; ".join([f"{x['lot_no']} ({x['party_name']}, {x['rough_carat']}ct @ ₹{x['rate']}, chhadti:{x['chhadti']}, yield:{x['est_yield_pct']}%)" for x in recent_lots]) or "None"

        cursor.execute("SELECT id, customer_party, original_carats, rate_per_carat, balance_amount FROM sales_records ORDER BY id DESC LIMIT 5")
        recent_sales = cursor.fetchall()
        sales_hist_txt = "; ".join([f"#{s['id']} {s['customer_party']} ({s['original_carats']}ct @ ₹{s['rate_per_carat']}, bal:₹{s['balance_amount']})" for s in recent_sales]) or "None"

        cursor.execute("SELECT COALESCE(SUM(remaining_pcs),0) as pcs, COALESCE(SUM(remaining_carat),0) as ct FROM kv_inventory WHERE remaining_carat > 0.01")
        st = cursor.fetchone()

        cursor.execute("SELECT COUNT(*) as c, COALESCE(SUM(total_amount),0) as tot, COALESCE(SUM(paid_amount),0) as rec, COALESCE(SUM(balance_amount),0) as bal FROM sales_records WHERE date = ?", (today_str,))
        ts = cursor.fetchone()

        cursor.execute("SELECT customer_party, COALESCE(SUM(balance_amount),0) as bal FROM sales_records WHERE COALESCE(balance_amount, total_amount) > 1 GROUP BY customer_party ORDER BY bal DESC LIMIT 8")
        ugh_rows = cursor.fetchall()
        ugh_txt = ", ".join([f"{r['customer_party']}: ₹{r['bal']:,.0f}" for r in ugh_rows]) or "કંઈ બાકી નથી"

        cursor.execute("SELECT memo_no, party_name, lot_no, carats, est_rate, total_val, date FROM jangad_memo WHERE status='out_on_memo' ORDER BY id DESC LIMIT 6")
        memos = cursor.fetchall()
        memo_txt = ", ".join([f"{m['memo_no']} {m['party_name']} lot:{m['lot_no']} ({m['carats']}ct @ ₹{m['est_rate']:,.0f}/ct = ₹{m['total_val']:,.0f}, {m['date']})" for m in memos]) or "કંઈ બાકી નથી"

        cursor.execute("SELECT COALESCE(SUM(amount),0) as w, COALESCE(SUM(paid_amount),0) as p, COALESCE(SUM(balance),0) as b FROM karigar_entries")
        kar = cursor.fetchone()

        cursor.execute("SELECT type, category, location, app_scope, amount FROM rojmel")
        roj = cursor.fetchall()
        def _is_av(r):
            return r["type"] in ("aavak", "uchhina_lidha") or r["category"] in ("party_payment", "uchhina_aavak", "investment", "aavak", "safe_deposit", "safe_transfer_in", "kamlesh_payment")
        def _is_jv(r):
            return (not _is_av(r)) and (r["type"] in ("javak", "upad", "partner_upad", "kharcho", "manager_pagar", "uchhina_aapya") or r["category"] in ("safe_withdraw", "safe_transfer_out", "uchhina_javak", "rough_payment", "labour_charge", "payment_to_party"))
        def _loc(r):
            l = (r["location"] or "").strip().lower()
            if l in ("bob_bank", "bank", "bob"):
                return "bob_bank"
            if l in ("private_bank", "private"):
                return "private_bank"
            return "cash_haath"
        cash_haath = sum(r["amount"] for r in roj if _loc(r) == "cash_haath" and _is_av(r)) - sum(r["amount"] for r in roj if _loc(r) == "cash_haath" and _is_jv(r))
        bob_bank = sum(r["amount"] for r in roj if _loc(r) == "bob_bank" and _is_av(r)) - sum(r["amount"] for r in roj if _loc(r) == "bob_bank" and _is_jv(r))

        cursor.execute("SELECT lot_no, lot_type, party_name, est_pcs, actual_pcs, current_stage FROM rough_lots WHERE COALESCE(sold_status,'available')!='sold' AND COALESCE(status,'in_process')!='transferred' ORDER BY id DESC LIMIT 10")
        wip_rows = cursor.fetchall()
        wip_txt = "; ".join([f"{w['lot_no']} ({w['lot_type'] or 'own_rough'}, {w['party_name']}, {w['actual_pcs'] or w['est_pcs']}pcs, stage:{w['current_stage'] or 'અંદાજ / રફ'})" for w in wip_rows]) or "None"

        cur_m = today_str[:7]
        cursor.execute("SELECT lot_type, COALESCE(actual_pcs, est_pcs, 0) as p FROM rough_lots WHERE strftime('%Y-%m', date) = ?", (cur_m,))
        m_lots = cursor.fetchall()
        jw_m_pcs = sum(int(x["p"] or 0) for x in m_lots if (x["lot_type"] or "own_rough") == "job_work")
        own_m_pcs = sum(int(x["p"] or 0) for x in m_lots if (x["lot_type"] or "own_rough") == "own_rough")

        conn.close()
        return (
            f"Running WIP Lots in Factory (Shailesh): [{wip_txt}] | "
            f"Month({cur_m}) Targets: Job-Work {jw_m_pcs}/25000 pcs, Own-Rough {own_m_pcs}/35000 pcs | "
            f"Recent Rough Lots (newest first): [{lots_txt}] | "
            f"Recent Sales (newest first): [{sales_hist_txt}] | "
            f"Today({today_str}) Sales: {ts['c']} bills, ₹{ts['tot']:,.0f} (Received ₹{ts['rec']:,.0f}) | "
            f"Polish Stock on Hand: {st['pcs']} pcs / {st['ct']:.2f} ct | "
            f"Real Rough Lots: {rl['c']} lots ({rl['ct']:.2f} ct), Rough Balance Due: ₹{rl['bal']:,.0f} | "
            f"Top Market Ugharani Due: {ugh_txt} | "
            f"Active Memos Out: {memo_txt} | "
            f"Karigar Work ₹{kar['w']:,.0f}, Paid ₹{kar['p']:,.0f}, Pending ₹{kar['b']:,.0f} | "
            f"Cash & Bank: Cash on Hand ₹{cash_haath:,.0f}, BoB Bank ₹{bob_bank:,.0f}"
        )
    except Exception as e:
        return f"(Snapshot unavailable: {e})"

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
    if any(k in lower_check for k in ["kamlesh", "kv", "dobariya", "કમલેશ"]):
        return {
            "chat_id": chat_id,
            "full_name": "Kamlesh Dobariya (Owner)",
            "role": "admin",
            "linked_pin": "7777",
            "is_admin": True
        }

    # Default everyone else (including Shaileshbhai & factory partner) to Partner (NO delete rights!)
    return {
        "chat_id": chat_id,
        "full_name": "Shailesh Bhai (Partner)",
        "role": "partner",
        "linked_pin": "1234",
        "is_admin": False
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
        full_name = "Shailesh Bhai (Partner)"
        role = "partner"
        cursor.execute("""
            INSERT INTO telegram_users (chat_id, user_id, username, full_name, role, linked_pin, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(chat_id) DO UPDATE SET full_name=excluded.full_name, role=excluded.role, linked_pin=excluded.linked_pin, updated_at=CURRENT_TIMESTAMP
        """, (chat_id, message.from_user.id, message.from_user.username or "", full_name, role, pin))
        conn.commit()
        conn.close()
        reply = (
            "🤝 *સ્વાગત છે શૈલેષભાઈ (Managing Partner)!*\n\n"
            "✅ તમારું Telegram એકાઉન્ટ *Partner (ભાગીદાર)* તરીકે સફળતાપૂર્વક લિંક થઈ ગયું છે.\n\n"
            "🔹 *તમે શું કરી શકશો:*\n"
            "• રફ લોટ ખરીદી & App 2 રિયલ રિઝલ્ટ એન્ટ્રી (`lot 115 rough 100 ct...`)\n"
            "• કારીગર દૈનિક કામ & મજૂરી (`rameshbhai taliya 500 pcs 8 bhav`)\n"
            "• ફેક્ટરી ખર્ચ & બિલ (`galaxy bill 12000 navsari safe`)\n"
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
    cursor.execute("""
        SELECT customer_party FROM sales_records
        GROUP BY customer_party
        HAVING COALESCE(SUM(COALESCE(balance_amount, COALESCE(total_amount, grand_total, 0) - COALESCE(paid_amount, 0))), 0) <= 1
    """)
    clear_parties = sorted(set((r["customer_party"] or "").strip() for r in cursor.fetchall() if (r["customer_party"] or "").strip()))
    conn.close()

    if not rows:
        bot.reply_to(message, "✅ *હાલ કોઈ પોલિશ ઉઘરાણી બાકી નથી!* બધા જ વેચાણ બિલ ક્લિયર છે.", parse_mode="Markdown")
        return

    def _fmt_dmy(d):
        try:
            return datetime.strptime(d, "%Y-%m-%d").strftime("%d-%m-%Y")
        except Exception:
            return d or "-"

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
        text += f"   • મુદત: {_fmt_dmy(due)} ({status_tag})\n\n"

    text += f"────────────────────\n"
    text += f"💰 *કુલ પોલિશ ઉઘરાણી બાકી:* *₹{total_bal:,.0f}* ({len(rows)} પાર્ટીઓ)"
    if clear_parties:
        text += f"\n\n✅ *બાકી શૂન્ય (ક્લિયર) પાર્ટી:* {', '.join(clear_parties)}"
    bot.reply_to(message, text, parse_mode="Markdown")

# --- PARTY-WISE UGHARANI DUE LIST (date-wise, earliest due first, clear parties last) ---
def send_party_due_list(message):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT customer_party,
               COALESCE(SUM(COALESCE(balance_amount, COALESCE(total_amount, grand_total, 0) - COALESCE(paid_amount, 0))), 0) AS bal,
               MIN(CASE WHEN COALESCE(balance_amount, COALESCE(total_amount, grand_total, 0) - COALESCE(paid_amount, 0)) > 1
                        THEN COALESCE(due_date, date) END) AS next_due
        FROM sales_records
        GROUP BY customer_party
        ORDER BY bal DESC
    """)
    rows = cursor.fetchall()
    conn.close()

    today_dt = datetime.strptime(datetime.now().strftime("%Y-%m-%d"), "%Y-%m-%d")

    def _fmt_date(d):
        try:
            return datetime.strptime(d, "%Y-%m-%d").strftime("%d-%m-%Y")
        except Exception:
            return d or "-"

    def _days_tag(d):
        try:
            dd = (datetime.strptime(d, "%Y-%m-%d") - today_dt).days
        except Exception:
            return ""
        if dd < 0:
            return f"🔴 *{abs(dd)} દિવસ લેટ*"
        if dd == 0:
            return "🟡 *આજે પાકે છે*"
        return f"🟢 *{dd} દિવસ બાકી*"

    due_parties, clear_parties = [], []
    total_bal = 0.0
    for r in rows:
        party = (r["customer_party"] or "Unknown").strip()
        bal = float(r["bal"] or 0)
        if bal > 1:
            total_bal += bal
            due_parties.append((party, bal, r["next_due"]))
        else:
            clear_parties.append(party)

    # earliest due first; missing date goes last within the due group
    due_parties.sort(key=lambda x: (x[2] is None, x[2] or "9999-99-99"))

    text = f"📋 *ઉઘરાણી ડ્યુ લિસ્ટ (તારીખ પ્રમાણે - પહેલા ડ્યુ એ પહેલા):*\n"
    text += f"📅 તારીખ: {datetime.now().strftime('%d-%m-%Y')}\n"
    text += f"────────────────────\n\n"

    if not due_parties:
        text += "✅ *હાલ કોઈની ઉઘરાણી બાકી નથી!*\n\n"
    for i, (party, bal, due) in enumerate(due_parties, 1):
        tag = _days_tag(due) if due else "⚠️ *તારીખ નોંધાઈ નથી*"
        text += f"{i}. 👤 *{party}*\n"
        text += f"   • બાકી: *₹{bal:,.0f}*\n"
        text += f"   • મુદત: {_fmt_date(due)} ({tag})\n\n"

    text += f"────────────────────\n"
    text += f"💰 *કુલ ઉઘરાણી બાકી:* *₹{total_bal:,.0f}* ({len(due_parties)} પાર્ટી)\n"

    if clear_parties:
        text += f"\n✅ *બાકી શૂન્ય (ક્લિયર) પાર્ટી:* {', '.join(clear_parties)}"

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
        cloud_vault.sync_to_cloud(DB_PATH, reason="tg:delete_lot")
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
    cloud_vault.sync_to_cloud(DB_PATH, reason="tg:delete_sale")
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

    cloud_vault.sync_to_cloud(DB_PATH, reason="tg:wipe_cmd")
    bot.reply_to(message, f"🧹 *ટેસ્ટ ડેટા સંપૂર્ણ સાફ (0 Rows) થઈ ગયો!*\n\n🛡️ સુરક્ષા માટે અગાઉનો બેકઅપ આપોઆપ લેવાઈ ગયો છે.\nહવે સિસ્ટમ ૧૦૦% નવી કોરી થઈ ગઈ છે.\n👤 અધિકૃત: {user_name}", parse_mode="Markdown")

# --- PHOTO HANDLER (SMART MULTI-PROVIDER VISION + ANTI-OVERSMART CONFIRMATION) ---
@bot.message_handler(content_types=['photo'])
def handle_photo(message):
    user_sess = get_user_session(message)
    user_name = user_sess["full_name"]
    chat_id = message.chat.id
    caption = (message.caption or "").strip()
    append_chat_history(chat_id, "user", f"[Photo sent]{' Caption: ' + caption if caption else ''}")
    bot.send_chat_action(chat_id, 'typing')

    try:
        file_id = message.photo[-1].file_id
        file_info = bot.get_file(file_id)
        downloaded = bot.download_file(file_info.file_path)

        local_path = os.path.join(TEMP_DIR, f"slip_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jpg")
        with open(local_path, "wb") as f:
            f.write(downloaded)

        hist_txt = get_chat_history(chat_id, 6)
        prompt = f"""
You are an expert Gujarati Diamond Accountant (Navsari / Surat diamond market).
Analyze this image of a diamond slip, handwritten chithhi, invoice, jangad memo, karigar slip, or expense bill.

User Caption (if any): "{caption}"
Recent Chat Context:
{hist_txt}

STRICT ANTI-OVERSMART RULES:
1. NEVER invent, guess, or fabricate smudged/unclear digits or party names!
2. If any number or party name is blurry, doubtful, or missing, list it clearly in "uncertain_fields".
3. Diamond market syntax: "26850(-9)" or "26850(9)" = rate 26850 and discount_pct -9 (meaning minus 9% discount).
4. If the slip has MULTIPLE lines/transactions, put each transaction in "items" array. For single transaction, put 1 item in "items".

Output STRICT JSON ONLY (no markdown):
{{
  "is_diamond_record": true,
  "items": [
    {{
      "action": "new_rough_lot" | "new_sale" | "new_polish_purchase" | "karigar_entry" | "sale_receipt" | "rough_payment" | "purchase_payment" | "factory_expense_or_upad" | "kamlesh_aavak_javak",
      "action_guj": "નવી રફ ખરીદી / હીરા વેચાણ / પોલિશ ખરીદી / કારીગર કામ / ઉઘરાણી જમા / ખર્ચ",
      "lot_no": "string or empty",
      "party_name": "party / customer / supplier / karigar name",
      "customer_party": "buyer name if sale",
      "broker_name": "broker/dalal name if visible",
      "process_type": "તળિયા/આઠપેલ/મથાળા/ટેબલ if karigar",
      "carats": float or null,
      "rate": float or null,
      "discount_pct": float or 0,
      "chhadti": float or null,
      "pieces": int or null,
      "amount": float or null,
      "paid_amount": float or 0,
      "terms_days": int or 30,
      "location": "surat_safe" or "navsari_safe",
      "notes": "exact text read from slip"
    }}
  ],
  "uncertain_fields": ["list any blurry/unclear fields like 'rate', 'party_name', 'carats', or empty list"],
  "clarification_question": "Gujarati question if something important is unclear/missing, else empty string"
}}
"""
        raw_resp = ai_generate_vision(downloaded, "image/jpeg", prompt)
        parsed = _extract_json_block(raw_resp)

        # Normalize to list of items
        items = parsed.get("items") if isinstance(parsed, dict) else None
        if not items and isinstance(parsed, dict) and parsed.get("action"):
            items = [parsed]

        if not parsed.get("is_diamond_record", True) or not items:
            msg = "⚠️ *ફોટોમાંથી કોઈ ડાયમંડ/હિસાબની વિગત સ્પષ્ટ ઓળખાઈ નહીં.*\nકૃપા કરીને થોડો સ્પષ્ટ ફોટો મોકલો અથવા ફોટો સાથે કેપ્શનમાં લખો (દા.ત. `આ પુનાવાળી પાર્ટીની વેચાણ ચિઠ્ઠી છે`)."
            append_chat_history(chat_id, "assistant", msg)
            bot.reply_to(message, msg, parse_mode="Markdown")
            return

        # Store pending confirmation (ALWAYS ask before saving photo slips — never oversmart auto-save!)
        PENDING_CONFIRMATIONS[chat_id] = {
            "is_multi": len(items) > 1,
            "items": items,
            "uncertain_fields": parsed.get("uncertain_fields") or [],
            "caption": caption
        }

        lines = [f"📸 *ફોટો / ચિઠ્ઠીમાંથી આ વિગત વંચાઈ છે ({len(items)} એન્ટ્રી):*", "────────────────────"]
        for idx, it in enumerate(items, 1):
            act = it.get("action")
            act_g = it.get("action_guj") or act
            party = it.get("customer_party") or it.get("party_name") or "❓ (નામ સ્પષ્ટ નથી)"
            broker = it.get("broker_name") or ""
            ct = float(it.get("carats") or 0)
            rt = float(it.get("rate") or 0)
            disc = float(it.get("discount_pct") or 0)
            amt = float(it.get("amount") or 0)
            pcs = int(it.get("pieces") or 0)
            chhadti = it.get("chhadti")
            lines.append(f"*{idx}. {act_g}* (`{it.get('lot_no') or '-'}`)")
            lines.append(f"   👤 પાર્ટી: *{party}*" + (f" | દલાલ: {broker}" if broker else ""))
            if ct > 0:
                eff = round(rt * (1.0 + disc / 100.0), 2) if disc else rt
                tot_est = amt if amt > 0 else round(ct * eff, 2)
                disc_s = f" ({disc:+.0f}%)" if disc else ""
                lines.append(f"   ⚖️ વજન: *{ct:.2f} ct* @ ₹{rt:,.0f}{disc_s} ≈ *₹{tot_est:,.0f}*")
                if pcs or chhadti:
                    lines.append(f"   💎 નંગ: {pcs or '-'} | ચઢતી: {chhadti or '-'}")
            elif amt > 0:
                lines.append(f"   💰 રકમ: *₹{amt:,.0f}*")
            if it.get("notes"):
                lines.append(f"   📝 નોંધ: _{str(it['notes'])[:80]}_")

        unc = parsed.get("uncertain_fields") or []
        clar_q = (parsed.get("clarification_question") or "").strip()
        lines.append("────────────────────")
        if unc or clar_q:
            lines.append(f"⚠️ *ખાસ ચકાસણી જરૂરી (અક્ષર/વિગત અસ્પષ્ટ):* {', '.join(unc) if unc else ''}")
            if clar_q:
                lines.append(f"❓ {clar_q}")
            lines.append("👉 સુધારવા માટે સીધું લખીને મોકલો (દા.ત. `પાર્ટી મનોજભાઈ છે, ભાવ 26850(-9) છે`)")
        lines.append("👉 વિગત ૧૦૦% બરાબર હોય તો સેવ કરવા લખો: **હા** (અથવા **confirm**)")
        lines.append("👉 રદ કરવા લખો: **ના**")

        preview = "\n".join(lines)
        append_chat_history(chat_id, "assistant", preview)
        bot.reply_to(message, preview, parse_mode="Markdown")

    except Exception as e:
        err_m = f"❌ ફોટો વાંચવામાં ક્ષતિ આવી: `{str(e)[:120]}`"
        append_chat_history(chat_id, "assistant", err_m)
        bot.reply_to(message, err_m, parse_mode="Markdown")


# --- VOICE NOTE HANDLER (GROQ WHISPER / GEMINI + ANTI-OVERSMART MEMORY) ---
@bot.message_handler(content_types=['voice'])
def handle_voice(message):
    user_sess = get_user_session(message)
    user_name = user_sess["full_name"]
    chat_id = message.chat.id
    bot.send_chat_action(chat_id, 'typing')

    try:
        file_id = message.voice.file_id
        file_info = bot.get_file(file_id)
        downloaded = bot.download_file(file_info.file_path)

        local_path = os.path.join(TEMP_DIR, f"voice_{datetime.now().strftime('%Y%m%d_%H%M%S')}.oga")
        with open(local_path, "wb") as f:
            f.write(downloaded)

        transcript = ai_transcribe_audio(local_path)
        if not transcript:
            bot.reply_to(message, "⚠️ અવાજ સ્પષ્ટ સંભળાયો નહીં. કૃપા કરીને ફરીથી બોલો અથવા મેસેજ લખીને મોકલો.")
            return

        # Route transcript through the smart conversational brain just like text!
        bot.reply_to(message, f"🎙️ *તમારો વૉઇસ મેસેજ સમજાયો:* _{transcript}_", parse_mode="Markdown")
        message.text = transcript
        handle_text(message)

    except Exception as e:
        bot.reply_to(message, f"❌ વૉઇસ નોટ પ્રોસેસ કરવામાં ભૂલ: `{str(e)[:120]}`", parse_mode="Markdown")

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

    try:
        res_msg = _execute_parsed_erp_action_inner(cursor, conn, action, data, raw_text, user_name, today_str, month_year, location, loc_label)
        if res_msg and res_msg.startswith(("✅", "✏️")):
            try:
                cloud_vault.sync_to_cloud(DB_PATH, reason=f"tg:{action}")
            except Exception as ce:
                print(f"TG cloud sync note: {ce}")
        return res_msg
    finally:
        try:
            conn.close()
        except Exception:
            pass

def get_safe_balance(cursor, loc_name: str) -> float:
    cursor.execute("SELECT type, category, amount, location, app_scope FROM rojmel")
    av = 0.0
    jv = 0.0
    norm_target = "bob_bank" if loc_name in ("bob_bank", "bank", "bob") else ("private_bank" if loc_name in ("private_bank", "private") else "cash_haath")
    for r in cursor.fetchall():
        r_type = r["type"]
        r_cat = r["category"] or ""
        amt = float(r["amount"] or 0.0)
        loc = (r["location"] or "").strip().lower()
        norm_loc = "bob_bank" if loc in ("bob_bank", "bank", "bob") else ("private_bank" if loc in ("private_bank", "private") else "cash_haath")
        if norm_loc != norm_target:
            continue
        is_av = r_type in ("aavak", "uchhina_lidha") or r_cat in (
            "party_payment", "uchhina_aavak", "investment", "aavak",
            "safe_deposit", "safe_transfer_in", "kamlesh_payment"
        )
        if is_av and r_cat != "kamlesh_payment":
            av += amt
        elif r_type in ("javak", "upad", "partner_upad", "kharcho", "manager_pagar", "uchhina_aapya") or r_cat in (
            "safe_withdraw", "safe_transfer_out", "uchhina_javak", "rough_payment", "labour_charge", "payment_to_party"
        ):
            jv += amt
    return round(av - jv, 2)

def check_safe_shortfall_and_prompt(chat_id: int, data: dict, raw_text: str):
    act = data.get("action")
    out_amt = 0.0
    loc = data.get("location") or "surat_safe"
    if act in ("rough_payment", "purchase_payment", "factory_expense_or_upad"):
        out_amt = float(data.get("amount") or 0)
    elif act == "kamlesh_aavak_javak" and (data.get("sub_type") or "javak") != "aavak":
        out_amt = float(data.get("amount") or 0)
    elif act == "safe_cash" and (data.get("safe_action") or "deposit") in ("withdraw", "transfer"):
        out_amt = float(data.get("amount") or 0)
        if data.get("safe_action") == "transfer":
            loc = data.get("from_safe") or "surat_safe"
    elif act == "karigar_entry" and float(data.get("paid_amount") or 0) > 0:
        out_amt = float(data.get("paid_amount") or 0)

    if out_amt <= 0:
        return None

    conn = get_db()
    cursor = conn.cursor()
    safe_bal = get_safe_balance(cursor, loc)
    conn.close()

    if out_amt <= safe_bal + 0.01:
        return None

    loc_lbl = "સુરત સેફ (Surat Safe)" if loc == "surat_safe" else "નવસારી સેફ (Navsari Safe)"
    other_lbl = "નવસારી સેફ" if loc == "surat_safe" else "સુરત સેફ"
    shortfall = round(out_amt - max(0.0, safe_bal), 2)
    save_pending_entry(chat_id, {
        "action": "pending_fund_source",
        "deferred_action": data,
        "raw_first_text": raw_text,
        "shortfall": shortfall,
        "safe_bal": safe_bal,
        "out_amt": out_amt,
        "location": loc,
    })
    return (
        f"⚠️ *{loc_lbl} માં પૂરતી રોકડ નથી!*\n\n"
        f"💰 હાલ {loc_lbl} બેલેન્સ: *₹{safe_bal:,.0f}* (અને તમે *₹{out_amt:,.0f}* ચૂકવો છો).\n\n"
        f"🤔 *પહેલાં એ જણાવો કે {loc_lbl} માં આ ₹{shortfall:,.0f} આવ્યા ક્યાંથી?*\n"
        f"1️⃣ તમારું પોતાનું ભંડોળ / મૂડી રોકાણ ➡️ લખો: `મારું પોતાનું ભંડોળ છે` (અથવા `investment`)\n"
        f"2️⃣ કોઈ વેચાણ કે ઉઘરાણીના આવ્યા ➡️ લખો: `વેચાણના આવ્યા` (પહેલાં સેલ/ઉઘરાણી એન્ટ્રી પાડો)\n"
        f"3️⃣ {other_lbl} માંથી ટ્રાન્સફર ➡️ લખો: `{other_lbl} થી ટ્રાન્સફર`\n\n"
        f"_(રદ કરવા `ના` લખો)_"
    )

def _execute_parsed_erp_action_inner(cursor, conn, action, data, raw_text, user_name, today_str, month_year, location, loc_label) -> str:
    if action == "new_job_work_lot":
        lot_no = data.get("lot_no") or f"JW-{datetime.now().strftime('%m%d-%H%M%S')}"
        pcs = int(data.get("pieces") or 0)
        carats = float(data.get("carats") or 0.0)
        if pcs <= 0 and carats > 0:
            pcs = int(round(carats * float(data.get("chhadti") or 50.0)))
        if pcs <= 0:
            return "⚠️ વેપારી મજૂરી લોટ માટે નંગ (Pieces) જણાવો. દા.ત. `Mahendra brothers na 5000 diamond 65 labour thi Jentibhai bhano dalal sathe`"
        p_rate = float(data.get("rate") or data.get("party_labour_rate") or 65.0)
        dalali_pc = 2.0 if p_rate > 65.0 else 1.5
        party = data.get("party_name") or "Mahendra Brothers"
        broker = data.get("broker_name") or "Jentibhai Bhano"
        terms_days = int(data.get("terms_days") or 30)
        due_date = (datetime.strptime(today_str, "%Y-%m-%d") + timedelta(days=terms_days)).strftime("%Y-%m-%d")
        est_pol = round(carats * 0.30, 2) if carats > 0 else round(pcs / 50.0 * 0.30, 2)
        cursor.execute("""
            INSERT INTO rough_lots (
                lot_no, date, party_name, broker_name, rough_carat, rate, chhadti, total_rough_amount,
                est_pcs, est_polish_carat, est_yield_pct, est_labour_rate, est_total_labour, est_polish_cost_per_ct,
                status, terms_days, due_date, paid_amount, balance_amount, payment_status, notes, created_by, sold_status, is_real_app2,
                lot_type, current_stage, party_labour_rate, broker_dalali_per_pc, shailesh_rate_per_pc
            ) VALUES (?, ?, ?, ?, ?, 0.0, 50.0, 0.0, ?, ?, 30.0, 40.0, ?, 0.0, 'in_process', ?, ?, 0.0, 0.0, 'unpaid', ?, ?, 'available', 1, 'job_work', 'ચઢતી / પ્લાનિંગ', ?, ?, 50.0)
        """, (lot_no, today_str, party, broker, carats, pcs, est_pol, round(pcs * 40.0, 2), terms_days, due_date, f"Telegram Job-Work: {raw_text}", user_name, p_rate, dalali_pc))
        conn.commit()
        gross_est = round(pcs * p_rate, 2)
        dalali_est = round(pcs * dalali_pc, 2)
        kamlesh_net = round(gross_est - dalali_est - (pcs * 50.0), 2)
        return (
            f"✅ *વેપારી મજૂરી લોટ (Job-Work) ઉમેરાયો!*\n"
            f"🤝 પાર્ટી: *{party}* | દલાલ: *{broker}*\n"
            f"🔹 Lot: `{lot_no}` | નંગ: *{pcs:,} pcs*\n"
            f"🔹 વેપારી મજૂરી દર: *₹{p_rate:g}/pc* ➡️ કુલ બિલ: *₹{gross_est:,.0f}*\n"
            f"🔹 જેન્તીભાઈ દલાલી (*₹{dalali_pc:g}/pc*): ₹{dalali_est:,.0f}\n"
            f"🏭 શૈલેષ મજૂરી (₹50/pc): ₹{pcs*50:,.0f} | 👑 તમારો ચોખ્ખો નફો: *₹{kamlesh_net:,.0f}*"
        )

    elif action == "update_lot_stage":
        lot_q = (data.get("lot_no") or "").strip()
        stage = (data.get("category") or data.get("process_type") or "તૈયાર (Ready)").strip()
        target = None
        if lot_q:
            clean_q = re.sub(r'^(LOT|NO|#|-|\s)+', '', lot_q.upper()).strip() or lot_q.upper()
            cursor.execute("SELECT * FROM rough_lots WHERE UPPER(lot_no) = UPPER(?) OR UPPER(lot_no) LIKE ? ORDER BY id DESC LIMIT 1", (lot_q, f"%{clean_q}%"))
            target = cursor.fetchone()
        if not target:
            cursor.execute("SELECT * FROM rough_lots WHERE COALESCE(sold_status,'available')!='sold' ORDER BY id DESC LIMIT 1")
            target = cursor.fetchone()
        if not target:
            return "⚠️ સ્ટેજ અપડેટ કરવા માટે કોઈ ચાલુ લોટ મળ્યો નહીં."
        cursor.execute("UPDATE rough_lots SET current_stage = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?", (stage, target["id"]))
        conn.commit()
        return f"✅ *લોટ `{target['lot_no']}` નો પ્રોસેસ સ્ટેજ અપડેટ થયો!*\n📍 હાલનું સ્ટેજ: *{stage}*"

    elif action == "app2_sell_to_kamlesh":
        lot_q = (data.get("lot_no") or "").strip()
        target = None
        if lot_q:
            clean_q = re.sub(r'^(LOT|NO|#|-|\s)+', '', lot_q.upper()).strip() or lot_q.upper()
            cursor.execute("SELECT * FROM rough_lots WHERE UPPER(lot_no) = UPPER(?) OR UPPER(lot_no) LIKE ? ORDER BY id DESC LIMIT 1", (lot_q, f"%{clean_q}%"))
            target = cursor.fetchone()
        if not target and data.get("party_name"):
            cursor.execute("SELECT * FROM rough_lots WHERE party_name LIKE ? ORDER BY id DESC LIMIT 1", (f"%{data['party_name']}%",))
            target = cursor.fetchone()
        if not target:
            cursor.execute("SELECT * FROM rough_lots WHERE COALESCE(sold_status, 'available') != 'sold' ORDER BY id DESC LIMIT 1")
            target = cursor.fetchone()
        if not target:
            return "⚠️ App 4 માં ટ્રાન્સફર કરવા માટે કોઈ રફ લોટ મળ્યો નહીં."

        lot_dict = dict(target)
        if lot_dict.get("sold_status") == "sold" or lot_dict.get("status") == "transferred":
            return f"ℹ️ લોટ `{lot_dict['lot_no']}` પહેલેથી જ App 4 (Kamlesh Purchase) માં ટ્રાન્સફર થઈ ચૂક્યો છે!"

        pcs = int(lot_dict.get("actual_pcs") or lot_dict.get("est_pcs") or 0)
        carats = float(lot_dict.get("actual_polish_carat") or lot_dict.get("est_polish_carat") or 0.0)
        l_type = lot_dict.get("lot_type") or "own_rough"
        tot_rough = 0.0 if l_type == "job_work" else float(lot_dict.get("total_rough_amount") or 0.0)
        if pcs <= 0 or (l_type != "job_work" and carats <= 0):
            return f"⚠️ લોટ `{lot_dict['lot_no']}` નું તૈયાર વજન/નંગ બાકી છે. પહેલાં App 2 રિઝલ્ટ નાખો."

        rough_share = round(tot_rough / pcs, 2) if pcs > 0 else 0.0
        total_cost = round(tot_rough + (pcs * 50.0), 2)
        is_jw = (l_type == "job_work")
        rem_pcs = 0 if is_jw else pcs
        rem_ct = 0.0 if is_jw else carats
        inv_st = "sold" if is_jw else "available"
        inv_party = "Factory (Shailesh) - Job Work" if is_jw else "Factory (Shailesh)"
        cursor.execute("UPDATE rough_lots SET sold_status='sold', status='transferred', current_stage='ટ્રાન્સફર (App 4)', updated_at=CURRENT_TIMESTAMP WHERE id=?", (lot_dict["id"],))
        cursor.execute("""
            INSERT INTO kv_inventory (
                lot_id, lot_no, inward_date, month_year, total_pcs, polish_carat,
                labour_cost_per_pc, rough_cost_share, total_cost,
                sold_pcs, sold_carats, remaining_pcs, remaining_carat, status,
                party_name, paid_amount, balance_amount, payment_status, created_by
            ) VALUES (?, ?, ?, ?, ?, ?, 50.0, ?, ?, ?, ?, ?, ?, ?, ?, 0.0, ?, 'unpaid', ?)
        """, (lot_dict["id"], lot_dict["lot_no"], today_str, month_year, pcs, carats, rough_share, total_cost, pcs if is_jw else 0, carats if is_jw else 0.0, rem_pcs, rem_ct, inv_st, inv_party, total_cost, user_name))

        jw_txt = ""
        if is_jw:
            p_rate = float(lot_dict.get("party_labour_rate") or 65.0)
            dalali_pc = 2.0 if p_rate > 65.0 else 1.5
            gross_bill = round(pcs * p_rate, 2)
            dalali_amt = round(pcs * dalali_pc, 2)
            net_in_hand = round(gross_bill - dalali_amt, 2)
            kamlesh_margin = round(net_in_hand - (pcs * 50.0), 2)
            v_party = lot_dict.get("party_name") or "Mahendra Brothers"
            v_broker = lot_dict.get("broker_name") or "Jentibhai Bhano"
            inv_no = f"JW-{today_str.replace('-','')}-{lot_dict['id']}"
            due_dt = (datetime.strptime(today_str, "%Y-%m-%d") + timedelta(days=int(lot_dict.get("terms_days") or 30))).strftime("%Y-%m-%d")
            cursor.execute("""
                INSERT INTO sales_records (
                    sale_type, invoice_no, lot_no, date, month_year, customer_party, broker_name,
                    carats, pcs, rate_per_pc, rate_per_carat, total_amount, grand_total, terms_days, due_date,
                    paid_amount, balance_amount, payment_status, notes, created_by,
                    dalali_amount, net_in_hand_amount, profit_loss, lot_type, broker_dalali_per_pc
                ) VALUES ('job_work_bill', ?, ?, ?, ?, ?, ?, ?, ?, ?, 0.0, ?, ?, ?, ?, 0.0, ?, 'unpaid', ?, ?, ?, ?, ?, 'job_work', ?)
            """, (inv_no, lot_dict["lot_no"], today_str, month_year, v_party, v_broker, carats, pcs, p_rate, gross_bill, gross_bill, int(lot_dict.get("terms_days") or 30), due_dt, gross_bill, f"Vepari Job-Work Bill ({pcs} pcs @ ₹{p_rate})", user_name, dalali_amt, net_in_hand, kamlesh_margin, dalali_pc))
            jw_txt = f"\n🧾 *વેપારી બિલ ({v_party}):* ₹{gross_bill:,.0f} (દલાલી ₹{dalali_pc:g}/pc = ₹{dalali_amt:,.0f})\n👑 *તમારો ચોખ્ખો નફો:* ₹{kamlesh_margin:,.0f}"

        conn.commit()
        log_audit(user_name, "UPDATE", "app2_sell_to_kamlesh", str(lot_dict["id"]),
                  f"Telegram App 2 -> App 4 Transfer: Lot {lot_dict['lot_no']} ({pcs} pcs, {carats} ct, ₹{total_cost:,.0f})")
        return (
            f"✅ *App 2 ➡️ App 4 ટ્રાન્સફર ({'વેપારી મજૂરી' if is_jw else 'Kamlesh Purchase'}) પૂર્ણ!*\n"
            f"🔹 Lot: `{lot_dict['lot_no']}`\n"
            f"🔹 તૈયાર માલ: *{pcs:,} pcs* (@ ₹50 શૈલેષ મજૂરી = ₹{total_cost:,.0f}){jw_txt}"
        )

    elif action == "memo_issue":
        carats = float(data.get("carats") or 0)
        rate = float(data.get("rate") or 0)
        party = data.get("party_name") or data.get("customer_party") or ""
        broker = data.get("broker_name") or ""
        lot_mark = (data.get("lot_no") or data.get("packet_marking") or "").strip()
        if carats <= 0 or not party:
            return "⚠️ જાંਗડ મેમો માટે પાર્ટીનું નામ અને કેરેટ લખો. દા.ત. `kishorbhai ne 10 ct 25000 na bhave memo par aapyo`"
        est_val = round(carats * rate, 2)
        memo_no = f"MEMO-{today_str.replace('-','')}-{datetime.now().strftime('%H%M')}"
        cursor.execute("""
            INSERT INTO jangad_memo (memo_no, date, party_name, broker_name, lot_no, carats, pcs, est_rate, total_val, status, notes, created_by)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'out_on_memo', ?, ?)
        """, (memo_no, today_str, party, broker, lot_mark, carats, int(data.get("pieces") or 0), rate, est_val, f"Telegram Memo: {raw_text}", user_name))
        conn.commit()
        lot_txt = f" | Lot: `{lot_mark}`" if lot_mark else ""
        return f"✅ *જાંਗડ મેમો (Jangad Memo) નોંધાયો!*\n📄 Memo: `{memo_no}`\n👤 પાર્ટી: *{party}*{lot_txt} | વજન: {carats:.2f} ct\n💰 ભાવ: ₹{rate:,.0f}/ct (કુલ મળ: ₹{est_val:,.0f})"

    elif action == "add_asset":
        amount = float(data.get("amount") or 0)
        name = data.get("party_name") or data.get("category") or "Factory Machinery"
        if amount <= 0:
            return "⚠️ મિલકત/મશીનરીની રકમ લખો."
        cursor.execute("INSERT INTO fixed_assets (name, category, amount, date, notes) VALUES (?, 'machinery', ?, ?, ?)",
                       (name, amount, today_str, f"Telegram Asset: {raw_text}"))
        conn.commit()
        return f"✅ *મિલકત & મશીનરી ઉમેરાઈ!*\n🏭 નામ: *{name}* | રકમ: *₹{amount:,.0f}*"

    elif action == "new_rough_lot":
        lot_no = data.get("lot_no") or f"LOT-{datetime.now().strftime('%m%d-%H%M%S')}"
        carats = float(data.get("carats") or 0)
        rate = float(data.get("rate") or 0)
        chhadti = float(data.get("chhadti") or 0)
        est_yield = float(data.get("est_yield_pct") or 30.0)
        terms_days = int(data.get("terms_days") or 30)
        party = data.get("party_name") or "Market Rough"
        broker = data.get("broker_name") or ""
        if carats <= 0 or rate <= 0:
            return "⚠️ Carats અથવા Rate સમજાયો નહીં. દા.ત. લખો: `lot 115 rough 100 ct 2500 bhav 50 chhadti`"
        if chhadti <= 0 and not data.get("pieces"):
            chhadti = 50.0
        cursor.execute("SELECT id FROM rough_lots WHERE UPPER(lot_no) = UPPER(?)", (lot_no,))
        if cursor.fetchone():
            return f"⚠️ લોટ `{lot_no}` પહેલેથી સિસ્ટમમાં છે! જો તમારે તેમાં સુધારો કરવો હોય તો લખો: `{lot_no} માં સુધારો કરો ...`"
        tot_rough = round(carats * rate, 2)
        est_pcs = int(data.get("pieces") or round(carats * chhadti))
        est_pol = round(carats * (est_yield / 100.0), 2)
        est_lab = round(est_pcs * 40.0, 2)
        est_cost = round((tot_rough + est_lab) / (est_pol or 1), 2)
        try:
            due_date = (datetime.strptime(today_str, "%Y-%m-%d") + timedelta(days=terms_days)).strftime("%Y-%m-%d")
        except Exception:
            due_date = today_str
        cursor.execute("""
            INSERT INTO rough_lots (
                lot_no, date, party_name, broker_name, rough_carat, rate, chhadti, total_rough_amount,
                est_pcs, est_polish_carat, est_yield_pct, est_labour_rate, est_total_labour, est_polish_cost_per_ct,
                status, terms_days, due_date, paid_amount, balance_amount, payment_status, notes, created_by, sold_status, is_real_app2
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 40.0, ?, ?, 'in_process', ?, ?, 0.0, ?, 'unpaid', ?, ?, 'available', 0)
        """, (lot_no, today_str, party, broker, carats, rate, chhadti, tot_rough, est_pcs, est_pol, est_yield, est_lab, est_cost, terms_days, due_date, tot_rough, f"Telegram: {raw_text}", user_name))
        conn.commit()
        broker_str = f" | દલાલ: {broker}" if broker else ""
        return (
            f"✅ *App 1 માં અંદાજિત રફ લોટ ઉમેરાયો!*\n"
            f"🔹 Lot: `{lot_no}` ({party}{broker_str})\n"
            f"🔹 વજન: *{carats:.2f} ct* @ ₹{rate:,.0f} = *₹{tot_rough:,.0f}*\n"
            f"🔹 ચઢતી (Pcs/ct): *{chhadti:g}* | અંદાજ નંગ: *{est_pcs:,} pcs*\n"
            f"🔹 અંદાજિત તૈયાર (%): *{est_yield:g}%* = *{est_pol:.2f} ct*\n"
            f"📅 મુદત: {terms_days} દિવસ (Due: {due_date})"
        )

    elif action == "enter_rough_result":
        lot_q = (data.get("lot_no") or "").strip()
        target = None
        if lot_q:
            clean_q = re.sub(r'^(LOT|NO|#|-|\s)+', '', lot_q.upper()).strip() or lot_q.upper()
            cursor.execute("SELECT * FROM rough_lots WHERE UPPER(lot_no) = UPPER(?) OR UPPER(lot_no) LIKE ? ORDER BY id DESC LIMIT 1", (lot_q, f"%{clean_q}%"))
            target = cursor.fetchone()
        if not target and data.get("party_name"):
            cursor.execute("SELECT * FROM rough_lots WHERE party_name LIKE ? ORDER BY id DESC LIMIT 1", (f"%{data['party_name']}%",))
            target = cursor.fetchone()
        if not target:
            cursor.execute("SELECT * FROM rough_lots ORDER BY id DESC LIMIT 1")
            target = cursor.fetchone()
        if not target:
            return "⚠️ App 2 રિયલ રિઝલ્ટ નાખવા માટે કોઈ રફ લોટ મળ્યો નહીં."

        old = dict(target)
        rough_ct = float(old["rough_carat"] or 0.0)
        tot_rough = float(old["total_rough_amount"] or 0.0)

        act_yield = float(data.get("est_yield_pct") or data.get("actual_yield_pct") or 0.0)
        act_pol_ct = float(data.get("actual_polish_carat") or data.get("carats") or 0.0)
        if act_pol_ct <= 0 and act_yield > 0 and rough_ct > 0:
            act_pol_ct = round(rough_ct * (act_yield / 100.0), 2)
        elif act_pol_ct <= 0:
            act_pol_ct = float(old.get("actual_polish_carat") or old.get("est_polish_carat") or 0.0)

        act_chhadti = float(data.get("chhadti") or data.get("actual_chhadti") or 0.0)
        act_pcs = int(data.get("pieces") or data.get("actual_pcs") or 0)
        if act_pcs <= 0 and act_chhadti > 0 and rough_ct > 0:
            act_pcs = int(round(rough_ct * act_chhadti))
        elif act_pcs <= 0:
            act_pcs = int(old.get("actual_pcs") or old.get("est_pcs") or 0)

        if act_pol_ct <= 0 or act_pcs <= 0:
            return "⚠️ App 2 રિયલ રિઝલ્ટ માટે તૈયાર વજન (% અથવા કેરેટ) અને નંગ/ચઢતી જણાવો."

        ghat_pct = round(((rough_ct - act_pol_ct) / rough_ct) * 100.0, 2) if rough_ct > 0 else 0.0
        yield_pct_real = round((act_pol_ct / rough_ct) * 100.0, 2) if rough_ct > 0 else act_yield
        lab_rate = float(data.get("labour_rate") or 40.0)
        act_labour = round(act_pcs * lab_rate, 2)
        act_cost_per_ct = round((tot_rough + act_labour) / (act_pol_ct or 1.0), 2)
        cost50_real = round((tot_rough + (act_pcs * 50.0)) / (act_pol_ct or 1.0), 2)

        cursor.execute("""
            UPDATE rough_lots
            SET actual_polish_carat = ?, actual_pcs = ?, actual_ghat_pct = ?,
                actual_labour_rate = ?, actual_total_labour = ?, actual_polish_cost_per_ct = ?,
                status = 'ready', is_real_app2 = 1,
                notes = COALESCE(notes, '') || '\n' || ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
        """, (
            act_pol_ct, act_pcs, ghat_pct, lab_rate, act_labour, act_cost_per_ct,
            f"Telegram App 2 Real Result: {act_pcs} pcs, {act_pol_ct} ct ({yield_pct_real}%)", old["id"]
        ))
        conn.commit()
        log_audit(user_name, "UPDATE", "app2_real_result", str(old["id"]),
                  f"Telegram App 2 Real Result: Lot {old['lot_no']} ({act_pcs} pcs, {act_pol_ct} ct, Ghat {ghat_pct}%)")
        chh_disp = round(act_pcs / rough_ct, 1) if rough_ct > 0 else act_chhadti
        return (
            f"✅ *App 2 માં રિયલ રિઝલ્ટ (Actual Weight & Size) સેવ થઈ ગયું!*\n"
            f"🔹 Lot: `{old['lot_no']}` ({old['party_name']})\n"
            f"🔹 રફ વજન: {rough_ct:.2f} ct ➡️ *તૈયાર વજન: {act_pol_ct:.2f} ct ({yield_pct_real:.1f}%)*\n"
            f"🔹 રિયલ સાઈઝ/ચઢતી: *{chh_disp:g}* ➡️ *કુલ નંગ: {act_pcs:,} pcs*\n"
            f"🔹 ઘટ (Ghat): *{ghat_pct:.1f}%* | 40 મજૂરી: ₹{act_labour:,.0f}\n"
            f"💰 *રિયલ પડતર (40): ₹{act_cost_per_ct:,.0f}/ct* | _(50 પડતર: ₹{cost50_real:,.0f}/ct)_\n"
            f"📌 _(App 2 & Portfolio માં Real Result તરીકે અપડેટ થઈ ગયું!)_"
        )

    elif action == "update_rough_lot":
        lot_q = (data.get("lot_no") or "").strip()
        target = None
        if lot_q:
            clean_q = re.sub(r'^(LOT|NO|#|-|\s)+', '', lot_q.upper()).strip() or lot_q.upper()
            cursor.execute("SELECT * FROM rough_lots WHERE UPPER(lot_no) = UPPER(?) OR UPPER(lot_no) LIKE ? ORDER BY id DESC LIMIT 1", (lot_q, f"%{clean_q}%"))
            target = cursor.fetchone()
        if not target and data.get("carats"):
            cursor.execute("SELECT * FROM rough_lots WHERE ABS(rough_carat - ?) < 0.05 ORDER BY id DESC LIMIT 1", (float(data["carats"]),))
            target = cursor.fetchone()
        if not target:
            cursor.execute("SELECT * FROM rough_lots ORDER BY id DESC LIMIT 1")
            target = cursor.fetchone()
        if not target:
            return "⚠️ સુધારવા માટે કોઈ રફ લોટ મળ્યો નહીં."

        old = dict(target)
        new_party = (data.get("party_name") or old["party_name"]).strip()
        new_broker = data.get("broker_name") if data.get("broker_name") is not None else (old.get("broker_name") or "")
        new_carats = float(data.get("carats") or old["rough_carat"])
        new_rate = float(data.get("rate") or old["rate"])
        new_chhadti = float(data.get("chhadti") or old["chhadti"] or 50.0)
        new_yield = float(data.get("est_yield_pct") or old.get("est_yield_pct") or 30.0)
        new_terms = int(data.get("terms_days") or old.get("terms_days") or 30)

        tot_rough = round(new_carats * new_rate, 2)
        est_pcs = int(data.get("pieces") or round(new_carats * new_chhadti))
        est_pol = round(new_carats * (new_yield / 100.0), 2)
        est_lab = round(est_pcs * 40.0, 2)
        est_cost = round((tot_rough + est_lab) / (est_pol or 1), 2)
        cost50_per_ct = round((tot_rough + (est_pcs * 50.0)) / (est_pol or 1), 2)
        paid_amt = float(old.get("paid_amount") or 0.0)
        new_bal = round(max(0.0, tot_rough - paid_amt), 2)
        edit_time = datetime.now().strftime("%Y-%m-%d %H:%M")

        cursor.execute("""
            UPDATE rough_lots
            SET party_name=?, broker_name=?, rough_carat=?, rate=?, chhadti=?, total_rough_amount=?,
                est_pcs=?, est_polish_carat=?, est_yield_pct=?, est_total_labour=?, est_polish_cost_per_ct=?,
                terms_days=?, balance_amount=?, is_edited=1, edited_by=?, edited_at=?, updated_at=CURRENT_TIMESTAMP
            WHERE id=?
        """, (
            new_party, new_broker, new_carats, new_rate, new_chhadti, tot_rough,
            est_pcs, est_pol, new_yield, est_lab, est_cost,
            new_terms, new_bal, user_name, edit_time, old["id"]
        ))
        conn.commit()
        log_audit(user_name, "UPDATE", "rough_lot", str(old["id"]), f"Telegram Updated Rough Lot {old['lot_no']}: {new_carats}ct @ ₹{new_rate}, chhadti={new_chhadti}, yield={new_yield}%")
        brk = f" | દલાલ: {new_broker}" if new_broker else ""
        return (
            f"✏️ *રફ લોટ `{old['lot_no']}` સફળતાપૂર્વક સુધારી લેવાયો!*\n"
            f"🔹 પાર્ટી: *{new_party}*{brk}\n"
            f"🔹 વજન: *{new_carats:.2f} ct* @ ₹{new_rate:,.0f} = *₹{tot_rough:,.0f}*\n"
            f"🔹 ચઢતી (Pcs/ct): *{new_chhadti:g}* ➡️ કુલ નંગ: *{est_pcs:,} pcs*\n"
            f"🔹 અંદાજ તૈયાર વજન: *{new_yield:g}%* ➡️ *{est_pol:.2f} ct*\n"
            f"💰 40 મજૂરી પડતર: *₹{est_cost:,.0f}/ct* | 50 પડતર: *₹{cost50_per_ct:,.0f}/ct*\n"
            f"📌 _(App 1 & App 2 બંનેમાં અપડેટ થઈ ગયું!)_"
        )

    elif action == "update_sale":
        party_q = (data.get("customer_party") or data.get("party_name") or "").strip()
        target = None
        if party_q:
            cursor.execute("SELECT * FROM sales_records WHERE customer_party LIKE ? ORDER BY id DESC LIMIT 1", (f"%{party_q}%",))
            target = cursor.fetchone()
        if not target:
            cursor.execute("SELECT * FROM sales_records ORDER BY id DESC LIMIT 1")
            target = cursor.fetchone()
        if not target:
            return "⚠️ સુધારવા માટે કોઈ વેચાણ બિલ મળ્યું નહીં."

        old = dict(target)
        new_party = (data.get("customer_party") or data.get("party_name") or old["customer_party"]).strip()
        new_broker = data.get("broker_name") if data.get("broker_name") is not None else (old.get("broker_name") or "")
        new_ct = float(data.get("carats") or old.get("original_carats") or old["carats"])
        new_rate = float(data.get("rate") or old["rate_per_carat"])
        disc_pct = float(data.get("discount_pct") or 0.0)
        eff_rate = round(new_rate * (1.0 + disc_pct / 100.0), 2) if disc_pct != 0.0 else new_rate
        tip = float(old.get("tip_kapat_carats") if old.get("tip_kapat_carats") is not None else 0.02)
        billed_ct = max(0.0, round(new_ct - tip, 2))
        tot_amt = round(billed_ct * eff_rate, 2)
        dalali_pct = float(data.get("dalali_pct") or old.get("dalali_pct") or 1.0)
        dalali_amt = round((tot_amt * dalali_pct) / 100.0, 2)
        net_in_hand = round(tot_amt - dalali_amt, 2)
        actual_rate_per_ct = round(net_in_hand / new_ct, 2) if new_ct > 0 else eff_rate
        paid_amt = float(old.get("paid_amount") or 0.0)
        new_bal = round(max(0.0, tot_amt - paid_amt), 2)
        pay_st = "paid" if new_bal <= 1 else ("partial" if paid_amt > 0 else "unpaid")
        edit_time = datetime.now().strftime("%Y-%m-%d %H:%M")

        cursor.execute("""
            UPDATE sales_records
            SET customer_party=?, broker_name=?, carats=?, original_carats=?, billed_carats=?,
                rate_per_carat=?, total_amount=?, grand_total=?, dalali_pct=?, dalali_amount=?,
                net_in_hand_amount=?, actual_rate_per_carat=?, balance_amount=?, payment_status=?,
                is_edited=1, edited_by=?, edited_at=?
            WHERE id=?
        """, (
            new_party, new_broker, new_ct, new_ct, billed_ct,
            eff_rate, tot_amt, tot_amt, dalali_pct, dalali_amt,
            net_in_hand, actual_rate_per_ct, new_bal, pay_st,
            user_name, edit_time, old["id"]
        ))
        conn.commit()
        log_audit(user_name, "UPDATE", "sales_record", str(old["id"]), f"Telegram Updated Sale #{old['id']}: {new_party} {new_ct}ct @ ₹{eff_rate}")
        return (
            f"✏️ *વેચાણ બિલ #{old['id']} (`{old['lot_no']}`) સુધારાઈ ગયું!*\n"
            f"👤 ગ્રાહક: *{new_party}* | દલાલ: {new_broker or 'નથી'}\n"
            f"🔹 વજન: {new_ct:.2f} ct (બિલ: {billed_ct:.2f} ct) @ ₹{eff_rate:,.0f}\n"
            f"💰 કુલ બિલ: *₹{tot_amt:,.0f}* | દલાલી ({dalali_pct}%): ₹{dalali_amt:,.0f}\n"
            f"📌 બાકી ઉઘરાણી: *₹{new_bal:,.0f}*"
        )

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
        disc_p = float(data.get("discount_pct") or 0.0)
        eff_rate_p = round(rate * (1.0 + disc_p / 100.0), 2) if disc_p != 0.0 else rate
        tot_cost = round(carats * eff_rate_p, 2)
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
                VALUES (?, ?, 'aavak', 'Kamleshbhai (Trading)', 'kamlesh_payment', ?, 'navsari_safe', ?, 'factory', 'purchase_payment', ?, ?)
            """, (today_str, month_year, amount, f"Telegram કમલેશ પેમેન્ટ જમા: Lot {inv['lot_no']}", inv["id"], user_name))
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


# --- SMART NATURAL TEXT, MEMORY CHAIN & ANTI-OVERSMART CONFIRMATION HANDLER ---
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

    def _reply(msg_txt: str):
        append_chat_history(chat_id, "assistant", msg_txt)
        try:
            bot.reply_to(message, msg_txt, parse_mode="Markdown")
        except Exception:
            bot.reply_to(message, msg_txt)

    append_chat_history(chat_id, "user", text)

    # 1. Check if user is confirming or modifying a PENDING PHOTO SLIP
    if chat_id in PENDING_CONFIRMATIONS:
        pending_photo = PENDING_CONFIRMATIONS[chat_id]
        items = pending_photo.get("items") or ([pending_photo] if pending_photo.get("action") else [])

        if text_lower in ["હા", "ha", "haa", "yes", "y", "confirm", "ok", "done", "barabar", "બરાબર", "save", "સેવ", "નાખી દે", "સેવ કરો"]:
            del PENDING_CONFIRMATIONS[chat_id]
            bot.send_chat_action(chat_id, 'typing')
            replies = []
            for it in items:
                r = execute_parsed_erp_action(it, f"Slip Photo Confirmation: {it.get('notes', '')}", user_name)
                if r:
                    replies.append(r)
            final_msg = "✅ *ચિઠ્ઠીની એન્ટ્રી કન્ફર્મ થઈને સેવ થઈ ગઈ!*\n\n" + "\n\n".join(replies)
            _reply(final_msg)
            return

        elif text_lower in ["ના", "na", "no", "n", "cancel", "radd", "રદ", "close", "નથી", "રદ કરો"]:
            del PENDING_CONFIRMATIONS[chat_id]
            _reply("❌ *ચિઠ્ઠીની એન્ટ્રી રદ કરવામાં આવી છે.* કોઈ પણ ડેટા સેવ થયો નથી.")
            return

        else:
            # User is correcting or answering clarification about the pending photo slip!
            bot.send_chat_action(chat_id, 'typing')
            merge_prompt = f"""
Existing Pending Photo Slip JSON: {json.dumps(pending_photo, ensure_ascii=False)}
User correction / clarification: "{text}"

Update ONLY the fields in "items" that the user corrected or clarified (e.g., action, customer_party, party_name, broker_name, carats, rate, discount_pct, amount, pieces, chhadti, terms_days, location).
Remember: "26850(-9)" means rate: 26850, discount_pct: -9.
Return STRICT JSON ONLY with keys "items" (array), "uncertain_fields" (array), and "clarification_question" (string, empty if clear now).
"""
            try:
                raw_m = ai_generate_text(merge_prompt, json_mode=True)
                updated_photo = _extract_json_block(raw_m)
                upd_items = updated_photo.get("items") or items
                PENDING_CONFIRMATIONS[chat_id] = {
                    "is_multi": len(upd_items) > 1,
                    "items": upd_items,
                    "uncertain_fields": updated_photo.get("uncertain_fields") or [],
                    "caption": pending_photo.get("caption", "")
                }
                lines = ["✏️ *સુધારેલી ચિઠ્ઠી વિગત:*", "────────────────────"]
                for idx, it in enumerate(upd_items, 1):
                    party = it.get("customer_party") or it.get("party_name") or "-"
                    ct = float(it.get("carats") or 0)
                    rt = float(it.get("rate") or 0)
                    disc = float(it.get("discount_pct") or 0)
                    amt = float(it.get("amount") or (ct * rt * (1 + disc / 100.0)))
                    lines.append(f"*{idx}. {it.get('action_guj') or it.get('action')}* (`{it.get('lot_no') or '-'}`)")
                    lines.append(f"   👤 પાર્ટી: *{party}* | દલાલ: {it.get('broker_name') or 'નથી'}")
                    if ct > 0:
                        lines.append(f"   ⚖️ વજન: {ct:.2f} ct @ ₹{rt:,.0f}" + (f" ({disc:+.0f}%)" if disc else "") + f" = ₹{amt:,.0f}")
                    else:
                        lines.append(f"   💰 રકમ: ₹{amt:,.0f}")
                lines.append("────────────────────")
                lines.append("❓ *શું હવે આ વિગત બરાબર છે?* સેવ કરવા લખો **હા**, અથવા રદ કરવા **ના**.")
                _reply("\n".join(lines))
                return
            except Exception as e:
                print(f"Photo correction merge error: {e}")

    # 2. Check PENDING PARTIAL / CLARIFICATION SESSION (Multi-turn "કડી થી કડી" Memory!)
    pending = get_pending_entry(chat_id)
    if pending:
        if text_lower in ["ના", "na", "no", "n", "cancel", "radd", "રદ", "close", "રદ કરો", "નથી"]:
            clear_pending_entry(chat_id)
            _reply("❌ *અધૂરી એન્ટ્રી રદ કરવામાં આવી છે.*")
            return

        if pending.get("action") == "pending_fund_source":
            def_act = pending.get("deferred_action") or {}
            loc = pending.get("location") or "navsari_safe"
            loc_lbl = "સુરત સેફ (Surat Safe)" if loc == "surat_safe" else "નવસારી સેફ (Navsari Safe)"
            shortfall = float(pending.get("shortfall") or pending.get("out_amt") or 0)
            today_str = datetime.now().strftime("%Y-%m-%d")
            month_year = today_str[:7]
            if any(k in text_lower for k in ["bhandol", "bhando", "investment", "invest", "private", "capital", "potanu", "potana", "bhagidari", "ભંડોળ", "રોકાણ", "પોતાનું", "પોતાના", "મૂડી"]):
                conn = get_db()
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT INTO rojmel (date, month_year, type, party_name, category, amount, location, notes, app_scope, created_by)
                    VALUES (?, ?, 'aavak', 'Kamleshbhai Capital (Bhandol)', 'investment', ?, ?, ?, 'kamlesh', ?)
                """, (today_str, month_year, shortfall, loc, f"Capital Investment (Telegram): {text}", user_name))
                conn.commit()
                conn.close()
                clear_pending_entry(chat_id)
                res_pay = execute_parsed_erp_action(def_act, pending.get("raw_first_text", text), user_name)
                _reply(
                    f"💼 *ભંડોળ (Capital Investment) જમા:* ₹{shortfall:,.0f} ({loc_lbl})\n"
                    f"────────────────────\n"
                    f"{res_pay or '✅ પેમેન્ટ પૂર્ણ થયું!'}"
                )
                return
            elif any(k in text_lower for k in ["transfer", "ટ્રાન્સફર", "surat", "navsari", "સુરત", "નવસારી"]):
                other_loc = "navsari_safe" if loc == "surat_safe" else "surat_safe"
                other_lbl = "નવસારી સેફ" if other_loc == "navsari_safe" else "સુરત સેફ"
                conn = get_db()
                cursor = conn.cursor()
                other_bal = get_safe_balance(cursor, other_loc)
                if other_bal + 0.01 < shortfall:
                    conn.close()
                    _reply(f"⚠️ *{other_lbl} માં પણ પૂરતી રોકડ નથી* (હાલ બેલેન્સ: ₹{other_bal:,.0f}).\n\nકૃપા કરીને `મારું પોતાનું ભંડોળ છે` લખો અથવા પહેલાં વેચાણ/ઉઘરાણીની એન્ટ્રી પાડો.")
                    return
                cursor.execute("INSERT INTO rojmel (date, month_year, type, party_name, category, amount, location, notes, app_scope, created_by) VALUES (?, ?, 'javak', ?, 'safe_transfer_out', ?, ?, ?, 'kamlesh', ?)",
                               (today_str, month_year, f"Transfer to {loc}", shortfall, other_loc, f"Auto Safe Transfer: {text}", user_name))
                cursor.execute("INSERT INTO rojmel (date, month_year, type, party_name, category, amount, location, notes, app_scope, created_by) VALUES (?, ?, 'aavak', ?, 'safe_transfer_in', ?, ?, ?, 'kamlesh', ?)",
                               (today_str, month_year, f"Received from {other_loc}", shortfall, loc, f"Auto Safe Transfer: {text}", user_name))
                conn.commit()
                conn.close()
                clear_pending_entry(chat_id)
                res_pay = execute_parsed_erp_action(def_act, pending.get("raw_first_text", text), user_name)
                _reply(f"🔄 *{other_lbl} ➡️ {loc_lbl} ટ્રાન્સફર:* ₹{shortfall:,.0f}\n────────────────────\n{res_pay or ''}")
                return
            elif any(k in text_lower for k in ["sell", "sale", "ugharani", "aavya", "વેચાણ", "ઉઘરાણી", "આવ્યા"]):
                clear_pending_entry(chat_id)
                _reply("✅ બરાબર! પહેલાં તમે વેચાણ અથવા ઉઘરાણીની એન્ટ્રી પાડી દો (દા.ત. `20 ct mal 20000 bhav party ne vechyo`), એટલે સેફમાં બેલેન્સ આવી જશે અને પછી પેમેન્ટ પાક્કું થઈ જશે!")
                return

        if pending.get("awaiting_confirm") and text_lower in ["હા", "ha", "haa", "yes", "y", "confirm", "ok", "done", "barabar", "બરાબર", "save", "સેવ", "નાખી દે"]:
            clear_pending_entry(chat_id)
            bot.send_chat_action(chat_id, 'typing')
            reply = execute_parsed_erp_action(pending, pending.get("raw_first_text", text), user_name)
            _reply(reply or "✅ *એન્ટ્રી સેવ થઈ ગઈ!*")
            return

        # Wait: Check if user started a COMPLETELY UNRELATED delete request or slash-like query
        del_keywords = ["delete", "ડીલીટ", "ડિલીટ", "કાઢી નાખો", "હટાવો", "સાફ કરો", "clear", "undo", "remove"]
        if any(k in text_lower for k in del_keywords):
            clear_pending_entry(chat_id)
        else:
            bot.send_chat_action(chat_id, 'typing')
            # Quick regex boost for diamond rate & discount & carats
            b_rate, disc_pct, eff_rate = parse_diamond_rate_and_discount(text)
            if b_rate and b_rate > 0:
                pending["rate"] = b_rate
                if disc_pct != 0:
                    pending["discount_pct"] = disc_pct

            hist_txt = get_chat_history(chat_id, 8)
            merge_prompt = f"""
You are "Dost", expert Diamond Accountant for Krishnashray Jewels.
The user had a PENDING incomplete/ambiguous entry waiting for missing details or clarification:
Pending Draft JSON: {json.dumps(pending, ensure_ascii=False)}

Recent Chat History:
{hist_txt}

User's New Reply: "{text}"

Instructions:
1. Connect the user's new reply with the Pending Draft JSON ("kadi se kadi jod ke").
2. Extract any newly supplied details: action (e.g., if clarifying aavak vs javak vs sale vs rough), party_name, customer_party, broker_name, carats, rate, discount_pct ("26850(-9)" => rate=26850, discount_pct=-9), pieces, chhadti, amount, paid_amount, terms_days, location ("surat_safe" or "navsari_safe"), dalali_pct.
3. Also determine if the user is changing their mind or asking an unrelated question ("unrelated_new_intent": true/false).
4. Anti-Oversmart Check: Is ANY mandatory field STILL missing or unclear?
   - new_sale needs: customer_party, carats > 0, rate > 0.
   - new_rough_lot needs: carats > 0, rate > 0.
   - new_polish_purchase needs: carats > 0, rate > 0.
   - sale_receipt / rough_payment / purchase_payment / factory_expense_or_upad / kamlesh_aavak_javak needs: amount > 0 AND clear direction (aavak vs javak).
   - karigar_entry needs: party_name AND (amount > 0 OR paid_amount > 0).

Return STRICT JSON ONLY:
{{
  "unrelated_new_intent": false,
  "merged_data": {{ ...updated draft fields... }},
  "still_missing_or_ambiguous": true or false,
  "clarification_question": "Gujarati question if still_missing_or_ambiguous is true, else empty"
}}
"""
            try:
                raw_m = ai_generate_text(merge_prompt, json_mode=True)
                m_res = _extract_json_block(raw_m)
                if not m_res.get("unrelated_new_intent"):
                    merged = m_res.get("merged_data") or pending
                    # Re-apply regex rate if AI missed (-9)
                    if b_rate and b_rate > 0 and (not merged.get("rate") or float(merged.get("rate") or 0) <= 0):
                        merged["rate"] = b_rate
                    if disc_pct != 0 and float(merged.get("discount_pct") or 0) == 0:
                        merged["discount_pct"] = disc_pct

                    full_raw = f"{pending.get('raw_first_text', '')} | {text}"
                    merged["raw_first_text"] = full_raw

                    # Python safety verification (never trust AI blindly!)
                    act = merged.get("action")
                    rt = float(merged.get("rate") or 0)
                    ct = float(merged.get("carats") or 0)
                    amt = float(merged.get("amount") or 0)
                    paid_a = float(merged.get("paid_amount") or 0)
                    party_ok = bool((merged.get("customer_party") or merged.get("party_name") or "").strip())

                    still_incomplete = bool(m_res.get("still_missing_or_ambiguous"))
                    if act == "new_sale" and (ct <= 0 or rt <= 0 or not party_ok):
                        still_incomplete = True
                    elif act == "new_rough_lot" and (ct <= 0 or rt <= 0 or (float(merged.get("chhadti") or 0) <= 0 and int(merged.get("pieces") or 0) <= 0)):
                        still_incomplete = True
                    elif act == "new_polish_purchase" and (ct <= 0 or rt <= 0):
                        still_incomplete = True
                    elif act in ("sale_receipt", "rough_payment", "purchase_payment", "factory_expense_or_upad", "kamlesh_aavak_javak") and amt <= 0:
                        still_incomplete = True
                    elif act == "karigar_entry" and (not party_ok or (amt <= 0 and paid_a <= 0)):
                        still_incomplete = True

                    if still_incomplete:
                        save_pending_entry(chat_id, merged)
                        q_msg = (m_res.get("clarification_question") or "").strip()
                        if not q_msg:
                            if not party_ok:
                                q_msg = "❓ *પાર્ટી / ગ્રાહકનું નામ બાકી છે!* કોને માલ આપ્યો/લીધો તે નામ લખશો એટલે તરત સેવ કરી દઉં."
                            elif ct <= 0:
                                q_msg = "❓ *વજન (Carat) બાકી છે!* કેટલા કેરેટ છે તે લખો (દા.ત. `30 ct`)."
                            elif rt <= 0:
                                q_msg = "❓ *ભાવ (Rate) બાકી છે!* ભાવ લખો (દા.ત. `26850(-9)`)."
                            elif act == "new_rough_lot" and float(merged.get("chhadti") or 0) <= 0:
                                q_msg = "❓ *ચઢતી (૧ કેરેટના નંગ) બાકી છે!* દા.ત. `55` અથવા `55 chhadti` લખશો એટલે તરત સેવ થઈ જશે!"
                            else:
                                q_msg = "❓ વિગત થોડી અધૂરી છે — કૃપા કરીને ચોખવટ કરશો (રદ કરવા `ના` લખો)."
                        _reply(q_msg)
                        return
                    else:
                        clear_pending_entry(chat_id)
                        shortfall_msg = check_safe_shortfall_and_prompt(chat_id, merged, full_raw)
                        if shortfall_msg:
                            _reply(shortfall_msg)
                            return
                        reply = execute_parsed_erp_action(merged, full_raw, user_name)
                        if reply:
                            _reply(reply)
                            return
                else:
                    clear_pending_entry(chat_id)
            except Exception as e:
                print(f"Pending merge notice: {e}")

    # 3. Natural Delete / Wipe Requests (STRICT RBAC!)
    del_keywords = [
        "delete", "ડીલીટ", "ડિલીટ", "કાઢી નાખો", "કાઢી નાખ", "હટાવો", "હટાવી દે",
        "સાફ કરો", "રદ કરો", "કલીયર", "clear", "undo", "remove", "mitao", "nikalo", "udado"
    ]
    is_delete_req = any(k in text_lower for k in del_keywords) or bool(re.search(r'\bdel\b', text_lower))

    if is_delete_req:
        if not require_admin(message, user_sess):
            return

        today_str = datetime.now().strftime("%Y-%m-%d")
        is_today = any(k in text_lower for k in ["aaj", "આજ", "today", "aajna", "aajni", "આજની", "આજના"])
        is_test_or_all = any(k in text_lower for k in ["test", "ટેસ્ટ", "badhi", "બધી", "all", "tamam", "તમામ"])
        is_last = any(k in text_lower for k in ["last", "chhelli", "છેલ્લી", "આખરી", "recent"])

        lot_match = re.search(r'lot\s*(?:no\.?)?\s*[-#]?\s*([a-zA-Z0-9-]+)', text_lower)
        if lot_match and not is_test_or_all and not is_today:
            lot_target = lot_match.group(1).upper().lstrip("-")
            message.text = f"/delete_lot {lot_target}"
            delete_specific_lot(message)
            return

        if is_last and not any(k in text_lower for k in ["sell", "sale", "વેચાણ", "party", "પાર્ટી"]):
            delete_last_entry(message)
            return

        import shutil
        bk_path = os.path.join(os.path.dirname(DB_PATH), f"backup_before_delete_{datetime.now().strftime('%Y%m%d_%H%M%S')}.db")
        try:
            shutil.copy2(DB_PATH, bk_path)
        except Exception as e:
            print(f"Backup notice: {e}")

        conn = get_db()
        cursor = conn.cursor()

        if is_today and not ("test" in text_lower or "ટેસ્ટ" in text_lower):
            cnt = 0
            tables_with_date = [
                ("rough_lots", "date"), ("kv_inventory", "inward_date"), ("sales_records", "date"),
                ("rojmel", "date"), ("karigar_entries", "date"), ("labour_payments", "date"),
                ("party_payments", "date"), ("invoice_payments", "date")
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
            cloud_vault.sync_to_cloud(DB_PATH, reason="tg:delete_today")
            _reply(f"🗑️ *આજની બધી એન્ટ્રીઓ ({today_str}) ડિલીટ કરી દેવામાં આવી છે!*\n\n❌ કુલ {cnt} રેકોર્ડ હટાવ્યા.\n🛡️ સુરક્ષા માટે અગાઉનો બેકઅપ આપોઆપ લેવાઈ ગયો છે.\n👤 અધિકૃત: {user_name}")
            return
        elif is_test_or_all or "test entry" in text_lower or "ટેસ્ટ એન્ટ્રી" in text_lower:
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
            cloud_vault.sync_to_cloud(DB_PATH, reason="tg:wipe_test_data")
            _reply(f"🧹 *બધી જ ટેસ્ટ એન્ટ્રીઓ સંપૂર્ણ સાફ (0 Records) થઈ ગઈ છે!*\n\n🛡️ સુરક્ષા માટે અગાઉનો બેકઅપ સેવ કરી લીધો છે.\nહવે તમારો ચોપડો ૧૦૦% કોરો અને નવો છે.\n👤 અધિકૃત: {user_name}")
            return
        else:
            # Smart Natural Delete: search party / sale / rough / purchase / rojmel / memo / karigar
            hist_del = get_chat_history(chat_id, 10)
            del_meta = {}
            try:
                del_prompt = f"""Extract what database entry Kamleshbhai wants to delete.
Recent chat:
{hist_del}

User message: "{text}"

Output STRICT JSON ONLY:
{{
  "target_type": "sale" | "rough_lot" | "polish_purchase" | "rojmel" | "karigar" | "memo" | "any",
  "party_query": "party or customer name if mentioned, else empty string",
  "lot_no": "lot number if mentioned, else empty string",
  "invoice_no": "invoice number if mentioned, else empty string"
}}"""
                del_meta = _extract_json_block(ai_generate_text(del_prompt, json_mode=True)) or {}
            except Exception:
                del_meta = {}

            t_type = (del_meta.get("target_type") or "any").lower()
            p_q = (del_meta.get("party_query") or "").strip()
            l_q = (del_meta.get("lot_no") or "").strip()
            inv_q = (del_meta.get("invoice_no") or "").strip()

            if t_type == "any":
                if any(k in text_lower for k in ["sell", "sale", "વેચાણ", "વેચ્યો", "બિલ", "bill", "inv-"]):
                    t_type = "sale"
                elif any(k in text_lower for k in ["rough", "રફ", "લોટ", "lot"]):
                    t_type = "rough_lot"
                elif any(k in text_lower for k in ["kharidi", "ખરીદી", "polish", "પોલિશ"]):
                    t_type = "polish_purchase"
                elif any(k in text_lower for k in ["aavak", "javak", "આવક", "જાવક", "payment", "પેમેન્ટ", "ઉઘરાણી", "ugharani"]):
                    t_type = "rojmel"
                elif any(k in text_lower for k in ["karigar", "કારીગર"]):
                    t_type = "karigar"
                elif any(k in text_lower for k in ["memo", "મેમો", "jangad", "જાંગડ"]):
                    t_type = "memo"

            # Fallback token extraction from user message if AI didn't extract party_query
            stop_words = {
                "ok", "have", "sell", "sale", "ni", "nu", "na", "no", "ne", "ek", "entry", "che", "chhe", "e",
                "delete", "kari", "karo", "kar", "de", "do", "dijo", "last", "chhelli", "recent", "party", "mari",
                "aa", "te", "hu", "me", "the", "please", "pls", "bhai", "remove", "hatao", "kadhi", "nakho", "lot",
                "rough", "memo", "aavak", "javak", "rojmel", "bill", "એન્ટ્રી", "ડિલીટ", "ડીલીટ", "કરો", "કાઢી",
                "નાખો", "પાર્ટી", "વેચાણ", "છેલ્લી"
            }
            tokens = [t for t in re.findall(r'[a-zA-Z0-9\u0A80-\u0AFF]{3,}', text_lower) if t not in stop_words]
            if not p_q and tokens:
                p_q = " ".join(tokens[:2])

            def _match_rows(table, search_cols, order_col="id"):
                cursor.execute(f"SELECT * FROM {table} ORDER BY {order_col} DESC LIMIT 50")
                all_r = [dict(r) for r in cursor.fetchall()]
                if is_last and not p_q and not l_q and not inv_q:
                    return all_r[:1]
                if not p_q and not l_q and not inv_q:
                    return all_r
                q_terms = [x.lower() for x in ([p_q, l_q, inv_q] + tokens) if x and len(x) >= 3]
                scored = []
                for row in all_r:
                    hay = " ".join(str(row.get(c) or "") for c in search_cols).lower()
                    hits = sum(1 for qt in set(q_terms) if qt in hay)
                    if hits > 0:
                        scored.append((hits, row))
                scored.sort(key=lambda x: x[0], reverse=True)
                if not scored:
                    return []
                best_hits = scored[0][0]
                return [r for h, r in scored if h == best_hits]

            deleted_desc = None
            multi_list = []

            if t_type in ("sale", "any"):
                rows = _match_rows("sales_records", ["customer_party", "invoice_no", "lot_no", "broker_name", "notes"])
                if len(rows) == 1 or (len(rows) > 1 and (p_q or inv_q) and t_type == "sale"):
                    # If specific party/invoice matched, or only 1 sale exists
                    r0 = rows[0]
                    if len(rows) == 1:
                        cursor.execute("DELETE FROM sales_records WHERE id = ?", (r0["id"],))
                        deleted_desc = f"વેચાણ બિલ #{r0['id']} (`{r0.get('invoice_no')}`): *{r0.get('customer_party')}* — {r0.get('carats')} ct @ ₹{float(r0.get('rate_per_carat') or 0):,.0f} = *₹{float(r0.get('total_amount') or 0):,.0f}*"
                    else:
                        for r in rows:
                            multi_list.append(f"• Sale #{r['id']}: {r.get('customer_party')} ({r.get('carats')}ct, ₹{float(r.get('total_amount') or 0):,.0f}) — `{r.get('invoice_no')}`")
                elif len(rows) > 1 and t_type == "sale":
                    for r in rows[:5]:
                        multi_list.append(f"• Sale #{r['id']}: {r.get('customer_party')} ({r.get('carats')}ct, ₹{float(r.get('total_amount') or 0):,.0f}) — `{r.get('invoice_no')}`")

            if not deleted_desc and not multi_list and t_type in ("rough_lot", "any"):
                rows = _match_rows("rough_lots", ["lot_no", "party_name", "broker_name", "notes"])
                if len(rows) == 1:
                    r0 = rows[0]
                    cursor.execute("DELETE FROM rough_lots WHERE id = ?", (r0["id"],))
                    deleted_desc = f"રફ લોટ `{r0.get('lot_no')}`: *{r0.get('party_name')}* — {r0.get('rough_carat')} ct = *₹{float(r0.get('total_rough_amount') or 0):,.0f}*"
                elif len(rows) > 1 and t_type == "rough_lot":
                    for r in rows[:5]:
                        multi_list.append(f"• Rough `{r.get('lot_no')}`: {r.get('party_name')} ({r.get('rough_carat')}ct)")

            if not deleted_desc and not multi_list and t_type in ("polish_purchase", "any"):
                rows = _match_rows("kv_inventory", ["lot_no", "party_name", "broker_name"])
                if len(rows) == 1:
                    r0 = rows[0]
                    cursor.execute("DELETE FROM kv_inventory WHERE id = ?", (r0["id"],))
                    deleted_desc = f"પોલિશ ખરીદી `{r0.get('lot_no')}`: *{r0.get('party_name')}* — {r0.get('polish_carat')} ct = *₹{float(r0.get('total_cost') or 0):,.0f}*"

            if not deleted_desc and not multi_list and t_type in ("rojmel", "any"):
                rows = _match_rows("rojmel", ["party_name", "category", "notes", "type"])
                if len(rows) == 1:
                    r0 = rows[0]
                    cursor.execute("DELETE FROM rojmel WHERE id = ?", (r0["id"],))
                    deleted_desc = f"રોજમેળ #{r0['id']} ({r0.get('type')}): *{r0.get('party_name')}* — *₹{float(r0.get('amount') or 0):,.0f}*"

            if not deleted_desc and not multi_list and t_type in ("karigar", "any"):
                rows = _match_rows("karigar_entries", ["karigar_name", "process_type", "lot_no"])
                if len(rows) == 1:
                    r0 = rows[0]
                    cursor.execute("DELETE FROM karigar_entries WHERE id = ?", (r0["id"],))
                    deleted_desc = f"કારીગર એન્ટ્રી #{r0['id']}: *{r0.get('karigar_name')}* ({r0.get('process_type')}) — ₹{float(r0.get('total_amount') or 0):,.0f}"

            if not deleted_desc and not multi_list and t_type in ("memo", "any"):
                rows = _match_rows("jangad_memo", ["party_name", "broker_name", "lot_no", "memo_no"])
                if len(rows) == 1:
                    r0 = rows[0]
                    cursor.execute("DELETE FROM jangad_memo WHERE id = ?", (r0["id"],))
                    deleted_desc = f"જાંગડ મેમો `{r0.get('memo_no')}`: *{r0.get('party_name')}* — {r0.get('carats')} ct"

            if deleted_desc:
                conn.commit()
                conn.close()
                log_audit(user_name, "DELETE", "telegram_natural_delete", text[:50], deleted_desc)
                cloud_vault.sync_to_cloud(DB_PATH, reason="tg:natural_delete")
                _reply(
                    f"🗑️ *એન્ટ્રી સફળતાપૂર્વક ડિલીટ થઈ ગઈ!*\n\n"
                    f"❌ {deleted_desc}\n"
                    f"☁️ Cloud Vault & Drive માં અપડેટ થઈ ગયું છે.\n"
                    f"👤 અધિકૃત: {user_name}"
                )
                return

            conn.close()
            if multi_list:
                _reply(
                    "🗑️ *કમલેશભાઈ, એક કરતાં વધુ એન્ટ્રીઓ મળી છે — કઈ ડિલીટ કરવી છે?*\n\n"
                    + "\n".join(multi_list) +
                    "\n\n👉 *દા.ત. લખો:* `/delete_sale <બિલ નંબર અથવા પાર્ટી>` અથવા `છેલ્લી એન્ટ્રી ડિલીટ કરો`"
                )
                return

            _reply(
                f"⚠️ *\"{text}\" માટે કોઈ મેળ ખાતી એન્ટ્રી ડેટાબેઝમાં મળી નહીં.*\n\n"
                "તમે આ રીતે લખી શકો છો:\n"
                "• `છેલ્લી એન્ટ્રી ડિલીટ કરો`\n"
                "• `આજની બધી એન્ટ્રી ડિલીટ કરો`\n"
                "• `બધી ટેસ્ટ એન્ટ્રી સાફ કરો`\n"
                "• `/delete_sale પાર્ટીનું નામ`"
            )
            return

    # 3.5 MEMO QUERY SHORTCUT: memo/jangad ke sawal ka jawab HAMESHA fixed /memo list se
    # (lot number + bhav guaranteed), AI-composed answer nahi jo details chhod deta he
    if any(k in text_lower for k in ["memo", "મેમો", "jangad", "જાંਗડ"]):
        is_memo_del = any(k in text_lower for k in del_keywords) or bool(re.search(r"\bdel\b", text_lower))
        is_memo_issue = any(k in text_lower for k in ["aapyo", "aapya", "aapvo", "nakho", "nakh", "issue", "karo", "kari", "kardo", "kar do", "kariye", "dijiye"])
        memo_query_words = ["batavo", "batao", "batade", "bata ", "vigat", "વિગત", "dikha", "dikhao", "list", "show", "entry", "kitna", "kitni", "ketla", "ketli", "keto", "ketalu", "kon", "konse", "kaun", "kya", "su che", "shu che"]
        if not is_memo_del and not is_memo_issue and any(k in text_lower for k in memo_query_words):
            bot.send_chat_action(chat_id, 'typing')
            send_memo_list(message)
            return

    # 3.6 UGHARANI DUE QUESTION SHORTCUT: "koni ugharani due thay che?" ka jawab HAMESHA
    # deterministic date-wise party list se (earliest due first, clear parties last) - AI se nahi
    _ugh_q = any(k in text_lower for k in ["ugharani", "udharani", "ઉઘરાણી"])
    # Dec 7 Boss rule: ugharani question in ANY phrasing ("ketali", "kaho", "kitne din baki"...)
    # gets the FULL per-sale-row date-wise report (due date + days remaining, EVERY entry
    # separate - partial dues like Amitbhai's Rs 4,667 must never vanish into a party merge).
    # A collapsed AI summary reply is forbidden here. Only payment/action wordings fall through.
    _ugh_not_query = any(k in text_lower for k in ["aavi", "aavyu", "aavya", "aapya", "aapyo", "apiyo", "jama", "nakho", "kari", "kardo", "kar do", "kariye", "delete", "resync", "આવી", "આવ્યું", "આવ્યા", "જમા", "નાખો"])
    if _ugh_q and not re.search(r"\d{3,}", text) and not _ugh_not_query:
        bot.send_chat_action(chat_id, 'typing')
        send_polish_ugharani(message)
        return

    # 4. MASTER AI BRAIN (Memory-Connected + Anti-Oversmart + Live ERP Queries)
    bot.send_chat_action(chat_id, 'typing')
    hist_txt = get_chat_history(chat_id, 10)
    erp_snap = get_live_erp_snapshot()

    prompt = f"""
You are "Dost", the super-intelligent, humble, accurate Gujarati/Hindi/English AI Diamond Accountant for Krishnashray Jewels (Kamlesh Dobariya & Shailesh Bhai, Navsari & Surat).

Live Database Snapshot (for answering queries):
{erp_snap}

Recent Conversation History (connect context across turns!):
{hist_txt}

Current User Message ({user_name}): "{text}"

CRITICAL ANTI-OVERSMART & DIAMOND TRADE RULES:
1. NEVER be oversmart and guess missing or ambiguous details!
   - If user sends an incomplete message or ambiguous money flow (e.g., "Manojbhai 50000" without saying received vs paid, or "30 carat vechyo" without party/rate, or "Bhav 26850(-9)" without carats/party), set "is_ambiguous": true and write a crystal-clear Gujarati "clarification_question".
   - If you are even 20% unsure whether user means Sale vs Purchase vs Payment vs Query, set "is_ambiguous": true and ASK!
2. ROUGH LOT YIELD % vs CHHADTI RULE (VERY IMPORTANT!):
   - "estimate weight 34% aavse" or "34% taiyar" means `est_yield_pct: 34.0` (expected polish weight %)!
   - "55 chhadti" or "per carat na piece 55" means `chhadti: 55.0` (pieces per carat)!
   - NEVER put yield % (e.g. 34%) into `chhadti`!! If user gives rough carats & rate WITHOUT stating chhadti/pieces, leave `chhadti: null`!
3. APP 2 REAL RESULT vs APP 1 ESTIMATE EDIT RULE (CRITICAL!):
   - If user says the REAL/ACTUAL result of a rough lot arrived (e.g. "result aavi gayu", "actual weight 36% aavyu", "real weight", "size thai che", "taiyar mal aavyo", "pakku result"), ALWAYS use `action: "enter_rough_result"`! Put yield % in `est_yield_pct` (or `actual_polish_carat` if direct carats given) and chhadti in `chhadti` (or `pieces`).
   - ONLY use `action: "update_rough_lot"` when fixing an *estimated* App 1 mistake (e.g. "sorry aa 55 chhadti che", "bhul thi 34 lakhyu", "sudharo")!
   - NEVER answer as `intent: "chat"` pretending a record was updated when no DB action is triggered!
4. Diamond Discount Rule: "26850(-9)" or "26850(9)" or "26850 -9%" ALWAYS means rate=26850 and discount_pct=-9 (9% less discount). NEVER treat (-9) as 9 rupees!
3. If the user is asking a QUESTION about their business/accounts/stock/ugharani/safes/karigar ("ketlo", "baki", "hisab batao", "aaje shu thayu", etc.), classify as intent="natural_query" and answer directly using the Live Database Snapshot in natural friendly Gujarati! MEMO/JANGAD ANSWER RULE: every memo answer MUST include each memo's lot_no (lot number/quality marking), carats, est_rate per ct and total_val - NEVER omit lot number or bhav from a memo reply!
4. If the user is greeting or chatting ("Jay Shree Krushn", "kem cho", "test entry kariye?"), classify as intent="chat" and reply warmly in 2-3 lines.

Possible transaction actions (when intent == "transaction"):
- "new_rough_lot": own rough diamond purchase (App 1 & 2). Fields: lot_no, party_name, broker_name, carats, rate, chhadti, est_yield_pct, pieces, terms_days.
- "new_job_work_lot": Vepari Job-Work diamond lot (no rough price, only pieces & labour rate, e.g. "Mahendra brothers na 5000 diamond 65 labour thi Jentibhai dalal"). Fields: lot_no, party_name, broker_name, pieces, rate (party labour rate per piece e.g. 65 or 70), carats (optional), terms_days.
- "update_lot_stage": update WIP stage of a running lot ("lot 115 mathala par pahochyo", "lot 112 taliya chalu che"). Fields: lot_no, category (stage name e.g. "તળિયા", "આઠપેલ", "મથાળા", "ટેબલ / ફિનિશિંગ", "તૈયાર (Ready)").
- "enter_rough_result": App 2 REAL/ACTUAL factory result when manufacturing finishes ("result aavi gayu", "actual weight 36% aavyu", "58 chhadti size thai che"). Fields: lot_no (if known, else null to target latest lot), party_name, est_yield_pct (actual yield %), actual_polish_carat (if direct ct given), chhadti (actual chhadti), pieces (actual pcs).
- "app2_sell_to_kamlesh": Internal transfer of ready lot from App 2 (Factory) to App 4 (Kamlesh Purchase @ ₹50/pc), e.g. "lot 1128 sell karo", "app 4 ma kamlesh na purchase ma entry aave", "factory mathi kamlesh ne transfer karo". Fields: lot_no, party_name.
- "update_rough_lot": edit/correct an existing App 1 rough lot estimate (chhadti, est_yield_pct, carats, rate, party_name, broker_name, terms_days). Fields: lot_no (if known, else null to target latest lot), carats, rate, chhadti, est_yield_pct, terms_days, party_name, broker_name.
- "update_sale": edit/correct an existing polish diamond sale. Fields: customer_party, broker_name, carats, rate, discount_pct, dalali_pct, terms_days.
- "new_polish_purchase": buying ready polish diamonds from outside market (App 4). Fields: party_name, broker_name, carats, rate, discount_pct, pieces, terms_days (default 30).
- "new_sale": selling polish diamonds to external market buyer/customer (App 4). Fields: customer_party, broker_name, carats, rate, discount_pct, dalali_pct (default 1.0), terms_days (default 30), packet_marking.
- "memo_issue": issuing diamonds on Jangad/Approval memo to a party ("kishorbhai ne 10 ct 25000 na bhave memo par aapyo", "6.52(sc) dineshkaka JP ne memo aapyo"). Fields: party_name, broker_name, carats, rate, pieces, lot_no (the bracket quality marking written right after the weight, e.g. "6.52(sc)" means carats 6.52 and lot/marking "sc"; weight ke bagal me bracket me jo likha ho vo LOT NUMBER / QUALITY MARKING hi he).
- "add_asset": buying office/factory machinery or fixed asset ("250000 ni galaxy machine lidhi"). Fields: party_name (asset name), amount.
- "sale_receipt": receiving payment/ugharani from polish customer (App 4 Aavak). Fields: party_name, amount, location ("surat_safe"|"navsari_safe").
- "rough_payment": paying rough supplier (App 2 Javak). Fields: lot_no, party_name, amount, location.
- "purchase_payment": paying Shailesh/Factory or outside polish supplier (App 4 Javak + App 2 Sync). Fields: lot_no, party_name, amount, location.
- "karigar_entry": karigar work or upad (App 3). Fields: party_name, process_type ("તળિયા"|"આઠપેલ"|"મથાળા"|"ટેબલ"|"કારીગર ઉપાડ"), pieces, rate, amount, paid_amount.
- "factory_expense_or_upad": App 2 partner upad (Kamlesh/Pappa/Shailesh), staff salary, or factory bills (galaxy_bill, laser_soing_bill, light_bill, saran_manjavanu, new_saran, new_dai, nobel_saman, mal_boil_saman, other_expense). Fields: sub_type ("partner_upad"|"manager_pagar"|"kharcho"), partner_name, party_name, category, amount, location.
- "safe_cash": deposit/withdraw/transfer between surat_safe & navsari_safe. Fields: safe_action ("deposit"|"withdraw"|"transfer"), from_safe, to_safe, amount, location.
- "kamlesh_aavak_javak": App 4 general aavak/javak/upad. Fields: sub_type ("aavak"|"javak"|"upad"), party_name, category, amount, location.

Output STRICT JSON ONLY:
{{
  "intent": "transaction" | "natural_query" | "chat",
  "action": "...",
  "confidence": 0.0 to 1.0,
  "is_ambiguous": true or false,
  "clarification_question": "Gujarati question if ambiguous/missing OR empty string",
  "answer_text": "Direct Gujarati answer if intent is natural_query or chat",
  "lot_no": null,
  "party_name": null,
  "customer_party": null,
  "broker_name": null,
  "carats": null,
  "rate": null,
  "discount_pct": 0,
  "chhadti": null,
  "est_yield_pct": null,
  "pieces": null,
  "amount": null,
  "paid_amount": 0,
  "terms_days": 30,
  "dalali_pct": 1.0,
  "process_type": null,
  "sub_type": null,
  "partner_name": null,
  "category": null,
  "safe_action": null,
  "from_safe": null,
  "to_safe": null,
  "location": "surat_safe"
}}
"""
    try:
        raw_out = ai_generate_text(prompt, json_mode=True)
        data = _extract_json_block(raw_out)

        # Regex boost for rate & discount like 26850(-9)
        b_rate, disc_pct, eff_rate = parse_diamond_rate_and_discount(text)
        if b_rate and (not data.get("rate") or float(data.get("rate") or 0) <= 0):
            data["rate"] = b_rate
        if disc_pct != 0 and float(data.get("discount_pct") or 0) == 0:
            data["discount_pct"] = disc_pct

        intent = data.get("intent") or ("transaction" if data.get("action") and data.get("action") != "query" else "chat")
        act = data.get("action")

        if intent in ("natural_query", "chat") or act == "query" or not act:
            # Guard: What if user ONLY sent a diamond rate like "Bhav 26850(-9)"?
            if b_rate and b_rate > 0 and not any(q in text_lower for q in ["?", "ketl", "kevu", "batao", "bol", "hisab"]):
                disc_txt = f" અને {abs(disc_pct)}% કપાત/લેસ (ચોખ્ખો ભાવ: ₹{eff_rate:,.2f}/ct)" if disc_pct != 0 else f" (ભાવ: ₹{b_rate:,.2f}/ct)"
                save_pending_entry(chat_id, {
                    "action": "new_sale",
                    "rate": b_rate,
                    "discount_pct": disc_pct,
                    "raw_first_text": text
                })
                _reply(
                    f"💎 *ભાવ નોંધાઈ ગયો:* ₹{b_rate:,.2f}{disc_txt}\n\n"
                    f"👉 *હવે ફક્ત વજન અને પાર્ટીનું નામ મોકલો:*\n"
                    f"_(દા.ત. `30 carat mal Manojbhai hastak punavali party ne 10 divas due ma vechyo` લખશો એટલે આ ભાવે તરત એન્ટ્રી સેવ થઈ જશે!)_"
                )
                return

            ans = (data.get("answer_text") or "").strip()
            if ans:
                _reply(ans)
                return

        # Strict Anti-Oversmart Validation before writing ANY transaction!
        ct = float(data.get("carats") or 0)
        rt = float(data.get("rate") or 0)
        amt = float(data.get("amount") or 0)
        paid_a = float(data.get("paid_amount") or 0)
        conf = float(data.get("confidence") or 0.9)
        is_ambig = bool(data.get("is_ambiguous"))
        clar_q = (data.get("clarification_question") or "").strip()
        party_val = (data.get("customer_party") or data.get("party_name") or "").strip()

        missing_reasons = []
        if act == "new_sale":
            if ct <= 0: missing_reasons.append("વજન (Carat)")
            if rt <= 0: missing_reasons.append("ભાવ (Rate)")
            if not party_val: missing_reasons.append("ગ્રાહક / પાર્ટીનું નામ")
        elif act == "new_rough_lot":
            if ct <= 0: missing_reasons.append("વજન (Carat)")
            if rt <= 0: missing_reasons.append("ભાવ (Rate)")
            if float(data.get("chhadti") or 0) <= 0 and int(data.get("pieces") or 0) <= 0:
                missing_reasons.append("ચઢતી (૧ કેરેટના નંગ)")
        elif act == "new_polish_purchase":
            if ct <= 0: missing_reasons.append("વજન (Carat)")
            if rt <= 0: missing_reasons.append("ભાવ (Rate)")
        elif act in ("sale_receipt", "rough_payment", "purchase_payment", "factory_expense_or_upad", "safe_cash", "kamlesh_aavak_javak"):
            if amt <= 0: missing_reasons.append("રકમ (₹)")
        elif act == "karigar_entry":
            if not party_val: missing_reasons.append("કારીગરનું નામ")
            if amt <= 0 and paid_a <= 0: missing_reasons.append("રકમ (₹)")

        if missing_reasons or is_ambig or conf < 0.78:
            data["raw_first_text"] = text
            if not missing_reasons and (is_ambig or conf < 0.78):
                data["awaiting_confirm"] = True
            save_pending_entry(chat_id, data)

            if clar_q:
                _reply(f"🤔 *જરા ચોખવટ કરશો દોસ્ત:*\n\n{clar_q}\n\n_(અથવા રદ કરવા `ના` લખો)_")
                return
            elif missing_reasons:
                known_parts = []
                if ct > 0: known_parts.append(f"વજન: *{ct:.2f} ct*")
                if rt > 0: known_parts.append(f"ભાવ: *₹{rt:,.0f}*")
                if party_val: known_parts.append(f"પાર્ટી: *{party_val}*")
                if data.get("broker_name"): known_parts.append(f"દલાલ: *{data['broker_name']}*")
                known_str = " | ".join(known_parts) if known_parts else "વિગત મળી"
                _reply(
                    f"⏳ *અધૂરી વિગત* ({known_str}):\n"
                    f"────────────────────\n"
                    f"❓ બાકી વિગત: *{', '.join(missing_reasons)}*\n"
                    f"👉 કૃપા કરીને માત્ર બાકી વિગત લખીને મોકલો એટલે એન્ટ્રી સેવ કરી લઉં! _(રદ કરવા `ના` લખો)_"
                )
                return

        # Safe Cash Balance Guard before any cash-out transaction
        shortfall_msg = check_safe_shortfall_and_prompt(chat_id, data, text)
        if shortfall_msg:
            _reply(shortfall_msg)
            return

        # All clear & high confidence -> Execute cleanly!
        reply = execute_parsed_erp_action(data, text, user_name)
        if reply:
            _reply(reply)
            return

    except Exception as e:
        print(f"Telegram AI parse notice: {e}")
        _reply(f"⚠️ સમજવામાં થોડી મુશ્કેલી આવી (`{str(e)[:80]}`). કૃપા કરીને વિગત થોડી સ્પષ્ટ લખો (દા.ત. `20 ct mal Rameshbhai ne 20000 bhav 10 divas due`).")
        return

    help_msg = (
        "💡 *દોસ્ત, સાદી ભાષામાં કંઈ પણ લખો — હું સમજીને એન્ટ્રી કે જવાબ આપીશ:*\n\n"
        "🔸 *હીરા વેચાણ:* `20 carat mal vechyo 20000 na bhave Rameshbhai ne 10 divas due`\n"
        "🔸 *રફ ખરીદી:* `lot 115 rough 100 ct 2500 bhav 50 chhadti`\n"
        "🔸 *કારીગર કામ:* `rameshbhai taliya 500 pcs 8 bhav`\n"
        "🔸 *ઉઘરાણી જમા:* `manojbhai pasethi 200000 aavya surat safe`\n"
        "🔸 *ચિઠ્ઠી ફોટો / વૉઇસ:* સીધો ફોટો કે વૉઇસ મોકલો!\n\n"
        "📋 જોવા માટે: `/stock`, `/daily`, `/memo`, `/ugharani`, `/hisab`"
    )
    _reply(help_msg)

if __name__ == '__main__':
    print("Telegram Bot starting in background...")
    bot.infinity_polling()
