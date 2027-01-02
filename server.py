import os
import json
import sqlite3
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any
from fastapi import FastAPI, HTTPException, Request, Depends, Query
from fastapi.responses import HTMLResponse, JSONResponse, FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import pandas as pd
import openpyxl

import cloud_vault
from database import get_db, log_audit, init_db, DB_FILE

cloud_vault.restore_db_on_startup(DB_FILE)
init_db()
if cloud_vault.get_cloud_status().get("vault_file_missing"):
    cloud_vault.sync_to_cloud(DB_FILE, reason="initial_baseline", async_drive=False)

app = FastAPI(title="Diamond Manufacturing & Trading ERP", version="2.5.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.middleware("http")
async def cloud_vault_auto_sync_middleware(request: Request, call_next):
    response = await call_next(request)
    if request.method in ("POST", "PUT", "PATCH", "DELETE") and response.status_code < 400:
        if not request.url.path.startswith("/api/backup/cloud_"):
            try:
                cloud_vault.sync_to_cloud(DB_FILE, reason=request.url.path)
            except Exception as e:
                print(f"Cloud sync middleware note: {e}")
    return response

# --- PIN LOCK (Dec 22 2026, Boss order: poora ERP 9999 PIN ke piche) ---
import hashlib as _hashlib
ERP_PIN = os.environ.get("ERP_PIN", "9999")
ERP_PIN_COOKIE = "erp_unlocked"
ERP_PIN_TOKEN = _hashlib.sha256(("krishnashray-erp-pin::" + ERP_PIN).encode()).hexdigest()[:32]

@app.middleware("http")
async def pin_gate_middleware(request: Request, call_next):
    path = request.url.path
    if (
        request.method == "OPTIONS"
        or path in ("/api/health_version", "/api/pin_unlock", "/favicon.ico", "/manifest.json", "/apple-touch-icon.png")
        or path.startswith("/brand/")
    ):
        return await call_next(request)
    if request.headers.get("x-erp-pin") == ERP_PIN or request.cookies.get(ERP_PIN_COOKIE) == ERP_PIN_TOKEN:
        response = await call_next(request)
        ctype = response.headers.get("content-type", "")
        if "text/html" in ctype:
            response.headers["Cache-Control"] = "no-store"
        return response
    if path.startswith("/api/"):
        return JSONResponse({"detail": "locked: PIN chahiye"}, status_code=401)
    resp = HTMLResponse(ERP_LOCK_PAGE_HTML, status_code=200)
    resp.headers["Cache-Control"] = "no-store"
    return resp


# --- Public Brand Assets (Logo / Favicon / Mobile Home Screen PWA Icon — NO secrets!) ---
_BRAND_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "brand")
if os.path.isdir(_BRAND_DIR):
    app.mount("/brand", StaticFiles(directory=_BRAND_DIR), name="brand")

@app.get("/favicon.ico", include_in_schema=False)
def _serve_favicon():
    p = os.path.join(_BRAND_DIR, "favicon.ico")
    if os.path.exists(p):
        return FileResponse(p, media_type="image/x-icon")
    return JSONResponse({}, status_code=404)

@app.get("/apple-touch-icon.png", include_in_schema=False)
def _serve_apple_icon():
    p = os.path.join(_BRAND_DIR, "apple-touch-icon.png")
    if os.path.exists(p):
        return FileResponse(p, media_type="image/png")
    return JSONResponse({}, status_code=404)

@app.get("/manifest.json", include_in_schema=False)
def _serve_manifest():
    p = os.path.join(_BRAND_DIR, "manifest.json")
    if os.path.exists(p):
        return FileResponse(p, media_type="application/manifest+json")
    return JSONResponse({}, status_code=404)

@app.post("/api/pin_lock")
async def pin_lock():
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(ERP_PIN_COOKIE, path="/")
    return resp

@app.post("/api/pin_unlock")
async def pin_unlock(request: Request):
    try:
        body = await request.json()
    except Exception:
        body = {}
    if str(body.get("pin", "")) != ERP_PIN:
        return JSONResponse({"ok": False, "error": "ખોટો PIN"}, status_code=401)
    resp = JSONResponse({"ok": True})
    resp.set_cookie(ERP_PIN_COOKIE, ERP_PIN_TOKEN, max_age=60 * 60 * 12,
                    httponly=True, samesite="lax", path="/")
    return resp


ERP_LOCK_PAGE_HTML = """<!doctype html>
<html lang="gu"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="theme-color" content="#0b1120">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="KR Jewels">
<link rel="icon" type="image/x-icon" href="/favicon.ico">
<link rel="apple-touch-icon" sizes="180x180" href="/apple-touch-icon.png">
<link rel="manifest" href="/manifest.json">
<title>Krishnashray Jewels ERP</title>
<style>
  body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;
       background:radial-gradient(circle at top,#162544,#0b1120 65%);font-family:system-ui,sans-serif;}
  .card{background:#fff;border-radius:20px;padding:30px 28px;width:296px;text-align:center;
        box-shadow:0 22px 60px rgba(0,0,0,.55);border:2px solid rgba(212,175,55,.45);}
  .brandlogo{width:96px;height:96px;object-fit:contain;margin:0 auto 6px;display:block}
  h1{font-size:19px;margin:2px 0 4px;color:#0f2942;letter-spacing:.4px}
  p{margin:0 0 18px;color:#5a6b7b;font-size:13px}
  input{width:100%;box-sizing:border-box;font-size:26px;letter-spacing:12px;text-align:center;
        padding:12px 8px;border:2px solid #c9d4de;border-radius:12px;outline:none;
        -webkit-text-security:disc;}
  input:focus{border-color:#b89427}
  button{width:100%;margin-top:16px;padding:13px;border:0;border-radius:12px;font-size:17px;font-weight:700;
         color:#fff;background:linear-gradient(135deg,#0f2942,#1e40af);cursor:pointer}
  button:active{transform:scale(.98)}
  #err{color:#c0392b;font-size:13px;min-height:18px;margin-top:10px}
</style></head><body>
<div class="card">
  <img src="/brand/kr_logo.png" alt="KR Jewels" class="brandlogo">
  <h1>KRISHNASHRAY JEWELS</h1>
  <p>આગળ વધવા માટે PIN નાખો &#128274;</p>
  <input id="pin" type="number" inputmode="numeric" pattern="[0-9]*" autocomplete="off" placeholder="****">
  <button onclick="go()">ખોલો</button>
  <div id="err"></div>
</div>
<script>
var pinEl=document.getElementById('pin'),errEl=document.getElementById('err');
pinEl.focus();
pinEl.addEventListener('keydown',function(e){if(e.key==='Enter')go();});
function go(){
  var p=pinEl.value.trim();
  if(!p){errEl.textContent='પહેલા PIN નાખો';return;}
  errEl.textContent='';
  fetch('/api/pin_unlock',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({pin:p})})
  .then(function(r){return r.json().then(function(j){return{st:r.status,j:j};});})
  .then(function(x){
    if(x.j&&x.j.ok){location.reload();}
    else{errEl.textContent=(x.j&&x.j.error)||'ખોટો PIN';}
  })
  .catch(function(){errEl.textContent='કનેક્શન પ્રોબ્લેમ';});
}
</script></body></html>"""

from three_apps_api import router as three_apps_router
app.include_router(three_apps_router)

# --- START TELEGRAM BOT ON SERVER STARTUP (FOR RENDER & CLOUD) ---
import threading

# Dec 7 2026: visible bot state for /api/telegram_status - so a silent bot can be
# diagnosed from outside (token missing / crash loop / webhook conflict) instead of
# only via Render logs the ERP service has no dashboard access to.
TELEGRAM_BOT_STATE = {"thread_started_at": None, "restarts": 0, "last_error": "", "last_loop_return": None}

def _run_telegram_bot_daemon():
    # Dec 6 2026: supervisor loop so a crashed/dead polling thread never leaves
    # the bot silent until the next deploy. Retries every 10s; exits cleanly
    # when no token is configured (Online Dost must be accounting-only).
    import time
    from datetime import datetime as _dt
    TELEGRAM_BOT_STATE["thread_started_at"] = _dt.now().isoformat()
    while True:
        try:
            import telegram_bot
            if not getattr(telegram_bot, "TELEGRAM_BOT_TOKEN", None):
                TELEGRAM_BOT_STATE["last_error"] = "token_missing_on_server"
                print("⚠️ [RENDER/CLOUD] TELEGRAM_BOT_TOKEN missing; Telegram bot idle.", flush=True)
                return
            TELEGRAM_BOT_STATE["last_error"] = ""
            print("🤖 [RENDER/CLOUD] Telegram Bot (@PA_Dost_Bot) background thread active...", flush=True)
            telegram_bot.bot.infinity_polling(timeout=60, long_polling_timeout=60)
            TELEGRAM_BOT_STATE["last_loop_return"] = _dt.now().isoformat()
            TELEGRAM_BOT_STATE["restarts"] = TELEGRAM_BOT_STATE.get("restarts", 0) + 1
            print("⚠️ Telegram polling loop returned; restarting in 10s", flush=True)
        except Exception as e:
            TELEGRAM_BOT_STATE["last_error"] = str(e)[:300]
            TELEGRAM_BOT_STATE["restarts"] = TELEGRAM_BOT_STATE.get("restarts", 0) + 1
            print(f"⚠️ Telegram bot background notice: {e}; restarting in 10s", flush=True)
        time.sleep(10)

@app.get("/api/telegram_status")
def telegram_status():
    import threading
    st = dict(TELEGRAM_BOT_STATE)
    st["token_present"] = bool(os.environ.get("TELEGRAM_BOT_TOKEN"))
    st["thread_alive"] = any(getattr(t, "name", "") == "telegram-bot-daemon" for t in threading.enumerate())
    probe = {}
    if not st["token_present"]:
        probe = {"get_me_ok": False, "note": "no token configured on this service"}
    else:
        try:
            import telegram_bot as _tb
            me = _tb.bot.get_me()
            probe = {"get_me_ok": True, "bot_username": getattr(me, "username", "")}
        except Exception as e:
            probe = {"get_me_ok": False, "get_me_error": str(e)[:200]}
        try:
            import telegram_bot as _tb2
            wi = _tb2.bot.get_webhook_info()
            probe["webhook_url"] = getattr(wi, "url", "") or ""
            probe["pending_updates"] = getattr(wi, "pending_update_count", 0)
        except Exception as e:
            probe["webhook_probe_ok"] = False
            probe["webhook_error"] = str(e)[:200]
    st["probe"] = probe
    return st

def _self_ping_keep_alive():
    # Dec 7 Boss order: the @PA_Dost_Bot (Online Dost) Telegram bot lives in THIS process,
    # so the Render free instance must never spin down (it idles after ~15 min without
    # inbound web traffic and the bot goes deaf). Self-ping the public URL every 9 minutes
    # so Render always sees fresh traffic and the bot keeps polling without gaps.
    import time, urllib.request
    url = os.environ.get("SELF_PING_URL", "https://krishnashray-diamond-erp.onrender.com/api/health_version")
    while True:
        try:
            urllib.request.urlopen(url, timeout=30).read(64)
        except Exception:
            pass
        time.sleep(540)

@app.on_event("startup")
def on_app_startup():
    # Check if telegram bot is already running or should run
    if os.environ.get("KEEP_ALIVE_PING", "true").lower() in ["true", "1", "yes"]:
        threading.Thread(target=_self_ping_keep_alive, daemon=True, name="self-ping-keep-alive").start()
    if os.environ.get("RUN_TELEGRAM_BOT", "true").lower() in ["true", "1", "yes"]:
        t = threading.Thread(target=_run_telegram_bot_daemon, daemon=True, name="telegram-bot-daemon")
        t.start()

@app.on_event("shutdown")
def on_app_shutdown():
    try:
        cloud_vault.sync_to_cloud(DB_FILE, reason="server_shutdown", async_drive=False)
    except Exception:
        pass

@app.get("/api/backup/cloud_status")
def api_cloud_status():
    return cloud_vault.get_cloud_status()

@app.post("/api/backup/cloud_sync")
def api_cloud_sync():
    ok_vault = cloud_vault.sync_to_cloud(DB_FILE, reason="manual_sync", async_drive=False)
    return {"status": "success", "vault_synced": ok_vault, "details": cloud_vault.get_cloud_status()}

# --- HELPER: NUMBER TO INDIAN CURRENCY WORDS ---
def num_to_words_inr(number):
    try:
        def two_digits(n):
            ones = ["", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten",
                    "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen", "Seventeen", "Eighteen", "Nineteen"]
            tens = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]
            if n < 20: return ones[n]
            return tens[n // 10] + (" " + ones[n % 10] if n % 10 != 0 else "")

        def three_digits(n):
            if n == 0: return ""
            if n < 100: return two_digits(n)
            return two_digits(n // 100) + " Hundred" + (" and " + two_digits(n % 100) if n % 100 != 0 else "")

        num = int(round(number))
        if num == 0: return "Zero Rupees Only"
        
        crore = num // 10000000
        num %= 10000000
        lakh = num // 100000
        num %= 100000
        thousand = num // 1000
        num %= 1000
        rem = num

        parts = []
        if crore > 0: parts.append(two_digits(crore) + " Crore")
        if lakh > 0: parts.append(two_digits(lakh) + " Lakh")
        if thousand > 0: parts.append(two_digits(thousand) + " Thousand")
        if rem > 0: parts.append(three_digits(rem))

        return " ".join(parts) + " Rupees Only"
    except Exception:
        return f"₹{number:,.2f}"

def get_next_ref_no(cursor, sale_type):
    year = datetime.now().year
    next_year_short = (year + 1) % 100
    if sale_type in ('gst_invoice', 'gst'):
        prefix = f"KJ/{year % 100}-{next_year_short}/"
    else:
        prefix = f"CM/{year % 100}-{next_year_short}/"
        
    cursor.execute("SELECT invoice_no FROM sales_records WHERE invoice_no LIKE ? ORDER BY id DESC LIMIT 1", (f"{prefix}%",))
    row = cursor.fetchone()
    if row and row["invoice_no"]:
        try:
            num = int(row["invoice_no"].split("/")[-1]) + 1
            return f"{prefix}{num:03d}"
        except Exception:
            pass
    return f"{prefix}001"

def get_next_memo_no(cursor):
    cursor.execute("SELECT memo_no FROM jangad_memo ORDER BY id DESC LIMIT 1")
    row = cursor.fetchone()
    if row and row["memo_no"]:
        try:
            num = int(row["memo_no"].replace("MEMO-", "")) + 1
            return f"MEMO-{num:03d}"
        except Exception:
            pass
    return "MEMO-101"

# --- PYDANTIC SCHEMAS ---

class LoginRequest(BaseModel):
    username: str
    pin: str

class RoughLotCreate(BaseModel):
    lot_no: str
    date: str
    party_name: str
    broker_name: Optional[str] = ""
    rough_carat: float
    rate: float
    chhadti: float
    est_yield_pct: float
    est_polish_carat: Optional[float] = None
    est_labour_rate: Optional[float] = 40.0
    terms_days: Optional[int] = 30
    notes: Optional[str] = ""
    user_name: str

class ActualResultInput(BaseModel):
    actual_polish_carat: float
    actual_pcs: int
    actual_labour_rate: Optional[float] = 40.0
    notes: Optional[str] = ""
    user_name: str

class TransferToKVInput(BaseModel):
    labour_cost_per_pc: Optional[float] = 50.0
    user_name: str

class SellParcelInput(BaseModel):
    inventory_id: int
    sale_type: Optional[str] = "regular" # 'regular' (Cash Memo/Non-GST) or 'gst_invoice'
    date: str
    month_year: str
    customer_party: str
    customer_gstin: Optional[str] = ""
    customer_city: Optional[str] = "Surat"
    customer_state: Optional[str] = "Gujarat"
    broker_name: Optional[str] = ""
    brokerage_pct: Optional[float] = 0.0
    pcs: int
    carats: float
    rate_per_pc: float # MUST BE >= 70
    hsn_code: Optional[str] = "71023910"
    gst_rate: Optional[float] = 0.0 # 0 for regular
    is_interstate: Optional[bool] = False
    terms_days: Optional[int] = 30
    notes: Optional[str] = ""
    user_name: str

class MemoIssueInput(BaseModel):
    date: str
    party_name: str
    broker_name: Optional[str] = ""
    lot_no: str
    inventory_id: Optional[int] = None
    pcs: int
    carats: float
    est_rate: float
    notes: Optional[str] = ""
    user_name: str

class MemoReturnInput(BaseModel):
    memo_id: int
    returned_pcs: int
    returned_carats: float
    return_date: str
    notes: Optional[str] = ""
    user_name: str

class InvoicePaymentInput(BaseModel):
    sale_id: int
    date: str
    amount: float
    payment_mode: Optional[str] = "Cash" # 'Cash', 'Angadia', 'Bank', 'Cheque', 'RTGS'
    reference_no: Optional[str] = ""
    notes: Optional[str] = ""
    user_name: str

class LabourPaymentInput(BaseModel):
    lot_no: Optional[str] = ""
    date: str
    amount: float
    payment_mode: Optional[str] = "Cash"
    notes: Optional[str] = ""
    user_name: str

class PartyPaymentInput(BaseModel):
    party_name: str
    party_type: str
    payment_type: str
    date: str
    amount: float
    payment_mode: Optional[str] = "Bank"
    reference_no: Optional[str] = ""
    notes: Optional[str] = ""
    user_name: str

class RojmelInput(BaseModel):
    date: str
    month_year: str
    type: str
    party_name: Optional[str] = ""
    category: Optional[str] = "other"
    amount: float
    notes: Optional[str] = ""
    user_name: str

class RolloverInput(BaseModel):
    from_month: str
    to_month: str
    user_name: str

# --- AUTH API ---

@app.post("/api/login")
def login(req: LoginRequest):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM users WHERE username = ? AND pin = ?", (req.username.lower(), req.pin))
    user = cursor.fetchone()
    conn.close()
    if not user:
        raise HTTPException(status_code=401, detail="Invalid username or PIN")
    
    log_audit(user['username'], "LOGIN", "users", str(user['id']), f"{user['full_name']} logged in")
    return {
        "status": "success",
        "user": {
            "id": user["id"],
            "username": user["username"],
            "full_name": user["full_name"],
            "role": user["role"]
        }
    }

@app.get("/api/users")
def get_users():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT id, username, full_name, role FROM users")
    users = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return {"users": users}

# --- ROUGH & ESTIMATE / MANUFACTURING LOTS ---

@app.get("/api/lots")
def get_lots(status: Optional[str] = None):
    conn = get_db()
    cursor = conn.cursor()
    if status:
        cursor.execute("SELECT * FROM rough_lots WHERE status = ? ORDER BY id DESC", (status,))
    else:
        cursor.execute("SELECT * FROM rough_lots ORDER BY id DESC")
    lots = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return {"lots": lots}

@app.post("/api/lots")
def create_rough_lot(req: RoughLotCreate):
    conn = get_db()
    cursor = conn.cursor()
    
    cursor.execute("SELECT id FROM rough_lots WHERE lot_no = ?", (req.lot_no,))
    if cursor.fetchone():
        conn.close()
        raise HTTPException(status_code=400, detail="Lot number already exists!")
    
    total_rough_amount = round(req.rough_carat * req.rate, 2)
    est_pcs = int(round(req.rough_carat * req.chhadti))
    
    if req.est_polish_carat and req.est_polish_carat > 0:
        est_polish_carat = round(req.est_polish_carat, 2)
        est_yield_pct = round((est_polish_carat / req.rough_carat) * 100, 2)
    else:
        est_yield_pct = round(req.est_yield_pct, 2)
        est_polish_carat = round((req.rough_carat * est_yield_pct) / 100, 2)
    
    labour_rate = req.est_labour_rate or 40.0
    est_total_labour = round(est_pcs * labour_rate, 2)
    est_polish_cost_per_ct = round((total_rough_amount + est_total_labour) / est_polish_carat, 2) if est_polish_carat > 0 else 0
    
    terms_days = req.terms_days or 30
    try:
        lot_dt = datetime.strptime(req.date, "%Y-%m-%d")
        due_date = (lot_dt + timedelta(days=terms_days)).strftime("%Y-%m-%d")
    except Exception:
        due_date = req.date
        
    cursor.execute('''
    INSERT INTO rough_lots (
        lot_no, date, party_name, broker_name, rough_carat, rate, chhadti, total_rough_amount,
        est_pcs, est_polish_carat, est_yield_pct, est_labour_rate, est_total_labour, est_polish_cost_per_ct,
        status, terms_days, due_date, paid_amount, balance_amount, payment_status, notes, created_by
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'in_process', ?, ?, 0.0, ?, 'unpaid', ?, ?)
    ''', (
        req.lot_no, req.date, req.party_name, req.broker_name, req.rough_carat, req.rate, req.chhadti,
        total_rough_amount, est_pcs, est_polish_carat, est_yield_pct, labour_rate, est_total_labour,
        est_polish_cost_per_ct, terms_days, due_date, total_rough_amount, req.notes, req.user_name
    ))
    lot_id = cursor.lastrowid
    
    cursor.execute("SELECT id FROM parties WHERE name = ?", (req.party_name,))
    if not cursor.fetchone():
        cursor.execute("INSERT INTO parties (name, party_type) VALUES (?, 'rough_seller')", (req.party_name,))
    
    if req.broker_name:
        cursor.execute("SELECT id FROM parties WHERE name = ?", (req.broker_name,))
        if not cursor.fetchone():
            cursor.execute("INSERT INTO parties (name, party_type) VALUES (?, 'broker')", (req.broker_name,))
            
    conn.commit()
    conn.close()
    
    log_audit(
        req.user_name, "CREATE", "rough_lot", str(lot_id),
        f"New Rough Lot Added: {req.lot_no} ({req.rough_carat} ct @ ₹{req.rate}, {req.chhadti} Pcs/Ct)",
        req.model_dump()
    )
    return {"status": "success", "lot_id": lot_id, "lot_no": req.lot_no}

@app.delete("/api/lots/{lot_id}")
def delete_rough_lot(lot_id: int, user_name: str = Query(...)):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM rough_lots WHERE id = ?", (lot_id,))
    lot = cursor.fetchone()
    if not lot:
        conn.close()
        raise HTTPException(status_code=404, detail="Lot not found")
    
    lot_data = dict(lot)
    cursor.execute("DELETE FROM rough_lots WHERE id = ?", (lot_id,))
    conn.commit()
    conn.close()
    
    log_audit(user_name, "DELETE", "rough_lot", str(lot_id), f"Deleted Rough Lot: {lot_data['lot_no']}", lot_data)
    return {"status": "success"}

@app.post("/api/lots/{lot_id}/actual")
def save_actual_result(lot_id: int, req: ActualResultInput):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM rough_lots WHERE id = ?", (lot_id,))
    lot = cursor.fetchone()
    if not lot:
        conn.close()
        raise HTTPException(status_code=404, detail="Lot not found")
    
    lot_dict = dict(lot)
    rough_carat = lot_dict["rough_carat"]
    actual_ghat_pct = round(((rough_carat - req.actual_polish_carat) / rough_carat) * 100, 2)
    actual_labour_rate = req.actual_labour_rate or 40.0
    actual_total_labour = round(req.actual_pcs * actual_labour_rate, 2)
    actual_total_cost = lot_dict["total_rough_amount"] + actual_total_labour
    actual_polish_cost_per_ct = round(actual_total_cost / req.actual_polish_carat, 2) if req.actual_polish_carat > 0 else 0.0
    
    cursor.execute('''
    UPDATE rough_lots SET
        actual_polish_carat = ?, actual_pcs = ?, actual_ghat_pct = ?,
        actual_labour_rate = ?, actual_total_labour = ?, actual_polish_cost_per_ct = ?,
        status = 'ready', notes = COALESCE(notes, '') || '\n' || ?,
        updated_by = ?, updated_at = CURRENT_TIMESTAMP
    WHERE id = ?
    ''', (
        req.actual_polish_carat, req.actual_pcs, actual_ghat_pct,
        actual_labour_rate, actual_total_labour, actual_polish_cost_per_ct,
        req.notes or "", req.user_name, lot_id
    ))
    conn.commit()
    conn.close()
    
    log_audit(
        req.user_name, "UPDATE", "rough_lot", str(lot_id),
        f"Entered Actual Result: {lot_dict['lot_no']} ({req.actual_polish_carat} ct, {req.actual_pcs} pcs, Ghat: {actual_ghat_pct}%)",
        req.model_dump()
    )
    return {"status": "success", "ghat_pct": actual_ghat_pct, "total_labour": actual_total_labour}

@app.post("/api/lots/{lot_id}/transfer_to_kv")
def transfer_to_kv(lot_id: int, req: TransferToKVInput):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM rough_lots WHERE id = ?", (lot_id,))
    lot = cursor.fetchone()
    if not lot:
        conn.close()
        raise HTTPException(status_code=404, detail="Lot not found")
    
    lot_dict = dict(lot)
    if lot_dict["status"] == "transferred":
        conn.close()
        raise HTTPException(status_code=400, detail="This lot is already transferred to KV Dobariya!")
    
    pcs = lot_dict["actual_pcs"] if lot_dict["actual_pcs"] > 0 else lot_dict["est_pcs"]
    polish_carat = lot_dict["actual_polish_carat"] if lot_dict["actual_polish_carat"] > 0 else lot_dict["est_polish_carat"]
    
    labour_cost_per_pc = req.labour_cost_per_pc or 50.0
    rough_total = lot_dict["total_rough_amount"]
    rough_cost_share = round(rough_total / pcs, 2) if pcs > 0 else 0
    total_cost = round(rough_total + (pcs * labour_cost_per_pc), 2)
    
    today_str = datetime.now().strftime("%Y-%m-%d")
    month_year = datetime.now().strftime("%Y-%m")
    
    cursor.execute('''
    INSERT INTO kv_inventory (
        lot_no, lot_id, inward_date, month_year, total_pcs, polish_carat,
        labour_cost_per_pc, rough_cost_share, total_cost,
        remaining_pcs, remaining_carat, status, created_by
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'in_stock', ?)
    ''', (
        lot_dict["lot_no"], lot_id, today_str, month_year, pcs, polish_carat,
        labour_cost_per_pc, rough_cost_share, total_cost,
        pcs, polish_carat, req.user_name
    ))
    
    cursor.execute("UPDATE rough_lots SET status = 'transferred', updated_by = ? WHERE id = ?", (req.user_name, lot_id))
    conn.commit()
    conn.close()
    
    log_audit(
        req.user_name, "TRANSFER", "kv_inventory", str(lot_id),
        f"Transferred Lot {lot_dict['lot_no']} to KV Stock ({pcs} pcs, {polish_carat} ct @ ₹{labour_cost_per_pc} labour cost)",
        {"lot_no": lot_dict["lot_no"], "pcs": pcs, "polish_carat": polish_carat, "labour_rate": labour_cost_per_pc}
    )
    return {"status": "success"}

# --- KV DOBARIYA TRADING, SALES & INVOICING ---

@app.get("/api/kv/inventory")
def get_kv_inventory(month_year: Optional[str] = None):
    conn = get_db()
    cursor = conn.cursor()
    if month_year:
        cursor.execute("SELECT * FROM kv_inventory WHERE month_year = ? ORDER BY id DESC", (month_year,))
    else:
        cursor.execute("SELECT * FROM kv_inventory ORDER BY id DESC")
    items = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return {"inventory": items}

@app.get("/api/kv/months")
def get_kv_months():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT DISTINCT month_year FROM kv_inventory UNION SELECT DISTINCT month_year FROM sales_records ORDER BY month_year DESC")
    months = [row["month_year"] for row in cursor.fetchall() if row["month_year"]]
    if not months:
        months = [datetime.now().strftime("%Y-%m")]
    conn.close()
    return {"months": months}

@app.post("/api/kv/sell")
def sell_parcel(req: SellParcelInput):
    # CRITICAL RULE: MINIMUM ₹70 PER PIECE
    if req.rate_per_pc < 70.0:
        raise HTTPException(
            status_code=400,
            detail=f"❌ Policy Violation: Selling price must be at least ₹70/piece! You entered ₹{req.rate_per_pc}."
        )
    
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM kv_inventory WHERE id = ?", (req.inventory_id,))
    inv = cursor.fetchone()
    if not inv:
        conn.close()
        raise HTTPException(status_code=404, detail="Inventory parcel not found")
    
    inv_dict = dict(inv)
    if inv_dict["remaining_pcs"] < req.pcs:
        conn.close()
        raise HTTPException(status_code=400, detail=f"Stock has only {inv_dict['remaining_pcs']} pcs remaining, you are trying to sell {req.pcs} pcs!")
    
    subtotal = round(req.pcs * req.rate_per_pc, 2)
    rate_per_carat = round(subtotal / req.carats, 2) if req.carats > 0 else 0
    brokerage_pct = req.brokerage_pct or 0.0
    brokerage_amount = round(subtotal * (brokerage_pct / 100.0), 2)
    
    cost_per_pc = inv_dict["rough_cost_share"] + inv_dict["labour_cost_per_pc"]
    cost_of_sold = round(req.pcs * cost_per_pc, 2)
    profit_loss = round(subtotal - brokerage_amount - cost_of_sold, 2)
    
    sale_type = "gst_invoice" if req.sale_type in ("gst_invoice", "gst") else "regular"
    gst_rate = req.gst_rate or 0.0 if sale_type == "gst_invoice" else 0.0
    cgst_amount = 0.0
    sgst_amount = 0.0
    igst_amount = 0.0
    
    if gst_rate > 0:
        if req.is_interstate:
            igst_amount = round(subtotal * (gst_rate / 100.0), 2)
        else:
            cgst_amount = round(subtotal * ((gst_rate / 2.0) / 100.0), 2)
            sgst_amount = round(subtotal * ((gst_rate / 2.0) / 100.0), 2)
            
    grand_total = round(subtotal + cgst_amount + sgst_amount + igst_amount, 2)
    
    terms_days = req.terms_days or 30
    try:
        s_date = datetime.strptime(req.date, "%Y-%m-%d")
        due_date = (s_date + timedelta(days=terms_days)).strftime("%Y-%m-%d")
    except Exception:
        due_date = req.date
        
    invoice_no = get_next_ref_no(cursor, sale_type)
    
    cursor.execute('''
    INSERT INTO sales_records (
        sale_type, invoice_no, lot_no, inventory_id, date, month_year, customer_party, customer_gstin,
        customer_city, customer_state, broker_name, brokerage_pct, carats, pcs, rate_per_pc,
        rate_per_carat, total_amount, brokerage_amount, profit_loss, hsn_code, gst_rate,
        cgst_amount, sgst_amount, igst_amount, grand_total, terms_days, due_date,
        paid_amount, balance_amount, payment_status, notes, created_by
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0.0, ?, 'unpaid', ?, ?)
    ''', (
        sale_type, invoice_no, inv_dict["lot_no"], req.inventory_id, req.date, req.month_year,
        req.customer_party, req.customer_gstin or "", req.customer_city or "Surat",
        req.customer_state or "Gujarat", req.broker_name or "", brokerage_pct,
        req.carats, req.pcs, req.rate_per_pc, rate_per_carat, subtotal, brokerage_amount,
        profit_loss, req.hsn_code or "71023910", gst_rate, cgst_amount, sgst_amount,
        igst_amount, grand_total, terms_days, due_date, grand_total, req.notes, req.user_name
    ))
    sale_id = cursor.lastrowid
    
    new_remaining_pcs = inv_dict["remaining_pcs"] - req.pcs
    new_remaining_carats = max(0.0, round(inv_dict["remaining_carat"] - req.carats, 2))
    new_sold_pcs = inv_dict["sold_pcs"] + req.pcs
    new_sold_carats = round(inv_dict["sold_carats"] + req.carats, 2)
    new_status = "sold" if new_remaining_pcs == 0 else "in_stock"
    
    cursor.execute('''
    UPDATE kv_inventory SET
        remaining_pcs = ?, remaining_carat = ?, sold_pcs = ?, sold_carats = ?, status = ?
    WHERE id = ?
    ''', (new_remaining_pcs, new_remaining_carats, new_sold_pcs, new_sold_carats, new_status, req.inventory_id))
    
    cursor.execute("SELECT id FROM parties WHERE name = ?", (req.customer_party,))
    if not cursor.fetchone():
        cursor.execute("INSERT INTO parties (name, party_type, gstin, city, state) VALUES (?, 'polish_buyer', ?, ?, ?)",
                       (req.customer_party, req.customer_gstin or "", req.customer_city or "Surat", req.customer_state or "Gujarat"))
        
    conn.commit()
    conn.close()
    
    type_label = "GST Invoice" if sale_type == "gst_invoice" else "Cash Memo / Regular"
    log_audit(
        req.user_name, "CREATE", "sales_records", str(sale_id),
        f"Sale Record Created ({type_label}): {invoice_no} to {req.customer_party} ({req.pcs} pcs @ ₹{req.rate_per_pc}, Total: ₹{grand_total})",
        req.model_dump()
    )
    return {
        "status": "success",
        "sale_id": sale_id,
        "sale_type": sale_type,
        "invoice_no": invoice_no,
        "profit_loss": profit_loss,
        "grand_total": grand_total,
        "due_date": due_date
    }

@app.get("/api/kv/sales")
def get_sales(month_year: Optional[str] = None):
    conn = get_db()
    cursor = conn.cursor()
    if month_year:
        cursor.execute("SELECT * FROM sales_records WHERE month_year = ? ORDER BY id DESC", (month_year,))
    else:
        cursor.execute("SELECT * FROM sales_records ORDER BY id DESC")
    rows = cursor.fetchall()
    
    today = datetime.now().strftime("%Y-%m-%d")
    sales = []
    for r in rows:
        d = dict(r)
        due = d.get("due_date") or d["date"]
        bal = d.get("balance_amount") if d.get("balance_amount") is not None else (d.get("grand_total") or d["total_amount"])
        d["balance_amount"] = bal
        
        if bal <= 0.01:
            d["overdue_days"] = 0
            d["due_status"] = "paid"
        elif today > due:
            try:
                days = (datetime.strptime(today, "%Y-%m-%d") - datetime.strptime(due, "%Y-%m-%d")).days
                d["overdue_days"] = days
                d["due_status"] = "overdue"
            except Exception:
                d["overdue_days"] = 0
                d["due_status"] = "current"
        elif today == due:
            d["overdue_days"] = 0
            d["due_status"] = "due_today"
        else:
            try:
                days_left = (datetime.strptime(due, "%Y-%m-%d") - datetime.strptime(today, "%Y-%m-%d")).days
                d["overdue_days"] = -days_left
                d["due_status"] = "current"
            except Exception:
                d["overdue_days"] = 0
                d["due_status"] = "current"
                
        sales.append(d)
        
    conn.close()
    return {"sales": sales}

# --- JANGAD / MEMO (CHALLAN) SYSTEM ---

@app.get("/api/memo")
def get_memos(status: Optional[str] = None):
    conn = get_db()
    cursor = conn.cursor()
    if status:
        cursor.execute("SELECT * FROM jangad_memo WHERE status = ? ORDER BY id DESC", (status,))
    else:
        cursor.execute("SELECT * FROM jangad_memo ORDER BY id DESC")
    memos = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return {"memos": memos}

@app.post("/api/memo/issue")
def issue_memo(req: MemoIssueInput):
    conn = get_db()
    cursor = conn.cursor()
    
    memo_no = get_next_memo_no(cursor)
    total_val = round(req.carats * req.est_rate, 2)
    
    # If linked to inventory, deduct remaining pcs/cts
    if req.inventory_id:
        cursor.execute("SELECT remaining_pcs, remaining_carat FROM kv_inventory WHERE id = ?", (req.inventory_id,))
        inv = cursor.fetchone()
        if inv:
            if inv["remaining_pcs"] < req.pcs:
                conn.close()
                raise HTTPException(status_code=400, detail=f"Stock has only {inv['remaining_pcs']} pcs, cannot issue {req.pcs} pcs on memo!")
            new_pcs = inv["remaining_pcs"] - req.pcs
            new_cts = max(0.0, round(inv["remaining_carat"] - req.carats, 2))
            cursor.execute("UPDATE kv_inventory SET remaining_pcs = ?, remaining_carat = ? WHERE id = ?", (new_pcs, new_cts, req.inventory_id))
            
    cursor.execute('''
    INSERT INTO jangad_memo (
        memo_no, date, party_name, broker_name, lot_no, inventory_id, pcs, carats, est_rate, total_val, status, notes, created_by
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'out_on_memo', ?, ?)
    ''', (memo_no, req.date, req.party_name, req.broker_name, req.lot_no, req.inventory_id, req.pcs, req.carats, req.est_rate, total_val, req.notes, req.user_name))
    memo_id = cursor.lastrowid
    
    conn.commit()
    conn.close()
    
    log_audit(
        req.user_name, "CREATE", "jangad_memo", str(memo_id),
        f"Issued Goods on Memo: {memo_no} to {req.party_name} ({req.pcs} pcs, {req.carats} ct @ est ₹{req.est_rate})",
        req.model_dump()
    )
    return {"status": "success", "memo_id": memo_id, "memo_no": memo_no}

@app.post("/api/memo/return")
def return_memo(req: MemoReturnInput):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM jangad_memo WHERE id = ?", (req.memo_id,))
    memo = cursor.fetchone()
    if not memo:
        conn.close()
        raise HTTPException(status_code=404, detail="Memo not found")
        
    m = dict(memo)
    orig_pcs = m.get("pcs") or 0
    orig_cts = m.get("carats") or 0.0
    full_return = (req.returned_pcs >= orig_pcs) and (orig_cts == 0.0 or req.returned_carats >= orig_cts)

    if full_return:
        if m.get("inventory_id"):
            cursor.execute("UPDATE kv_inventory SET remaining_pcs = remaining_pcs + ?, remaining_carat = remaining_carat + ? WHERE id = ?",
                           (req.returned_pcs, req.returned_carats, m["inventory_id"]))
        cursor.execute("DELETE FROM jangad_memo WHERE id = ?", (req.memo_id,))
        conn.commit()
        conn.close()
        log_audit(
            req.user_name, "DELETE", "jangad_memo", str(req.memo_id),
            f"Memo {m['memo_no']} FULLY returned by {m['party_name']} ({req.returned_pcs} pcs, {req.returned_carats} ct) - removed from memo list per Kamlesh Dec 7"
        )
        return {"status": "success", "memo_deleted": True}

    cursor.execute('''
    UPDATE jangad_memo SET
        returned_pcs = ?, returned_carats = ?, return_date = ?, status = 'out_on_memo',
        notes = COALESCE(notes, '') || '\n' || ?
    WHERE id = ?
    ''', (req.returned_pcs, req.returned_carats, req.return_date, req.notes or "Returned", req.memo_id))
    
    # Restore inventory if linked
    if m.get("inventory_id"):
        cursor.execute("UPDATE kv_inventory SET remaining_pcs = remaining_pcs + ?, remaining_carat = remaining_carat + ? WHERE id = ?",
                       (req.returned_pcs, req.returned_carats, m["inventory_id"]))
                       
    conn.commit()
    conn.close()
    
    log_audit(
        req.user_name, "UPDATE", "jangad_memo", str(req.memo_id),
        f"Memo Returned: {m['memo_no']} from {m['party_name']} ({req.returned_pcs} pcs, {req.returned_carats} ct)",
        req.model_dump()
    )
    return {"status": "success"}

# --- INVOICE & CASH MEMO PARTIAL PAYMENTS ---

@app.post("/api/invoices/pay")
def pay_invoice_installment(req: InvoicePaymentInput):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM sales_records WHERE id = ?", (req.sale_id,))
    sale = cursor.fetchone()
    if not sale:
        conn.close()
        raise HTTPException(status_code=404, detail="Invoice record not found")
    
    sale_dict = dict(sale)
    current_paid = sale_dict.get("paid_amount") or 0.0
    grand_total = sale_dict.get("grand_total") or sale_dict["total_amount"]
    
    new_paid = round(current_paid + req.amount, 2)
    new_balance = max(0.0, round(grand_total - new_paid, 2))
    new_status = "paid" if new_balance <= 0.01 else "partial"
    
    cursor.execute('''
    INSERT INTO invoice_payments (sale_id, invoice_no, party_name, date, amount, payment_mode, reference_no, notes, created_by)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (
        req.sale_id, sale_dict.get("invoice_no") or f"BILL-{req.sale_id}", sale_dict["customer_party"],
        req.date, req.amount, req.payment_mode, req.reference_no, req.notes, req.user_name
    ))
    
    cursor.execute('''
    UPDATE sales_records SET
        paid_amount = ?, balance_amount = ?, payment_status = ?
    WHERE id = ?
    ''', (new_paid, new_balance, new_status, req.sale_id))
    
    cursor.execute('''
    INSERT INTO party_payments (party_name, party_type, payment_type, date, amount, payment_mode, reference_no, notes, created_by)
    VALUES (?, 'polish_buyer', 'received', ?, ?, ?, ?, ?, ?)
    ''', (sale_dict["customer_party"], req.date, req.amount, req.payment_mode, req.reference_no, f"Payment against {sale_dict.get('invoice_no')}", req.user_name))
    
    # If cash, record in rojmel
    if req.payment_mode.lower() == 'cash':
        month_year = req.date[:7]
        cursor.execute('''
        INSERT INTO rojmel (date, month_year, type, party_name, category, amount, notes, created_by)
        VALUES (?, ?, 'aavak', ?, 'customer_payment', ?, ?, ?)
        ''', (req.date, month_year, sale_dict["customer_party"], req.amount, f"Cash received for {sale_dict.get('invoice_no')}", req.user_name))
        
    conn.commit()
    conn.close()
    
    log_audit(
        req.user_name, "CREATE", "invoice_payments", str(req.sale_id),
        f"Payment Recorded: {sale_dict.get('invoice_no')} received ₹{req.amount} via {req.payment_mode} (Balance: ₹{new_balance})",
        req.model_dump()
    )
    return {"status": "success", "new_paid": new_paid, "new_balance": new_balance, "payment_status": new_status}

# --- DAILY BRIEFING API ---

@app.get("/api/accounts/daily_briefing")
def get_daily_briefing():
    conn = get_db()
    cursor = conn.cursor()
    today = datetime.now().strftime("%Y-%m-%d")
    
    # 1. Today's Due Collections
    cursor.execute('''
    SELECT invoice_no, customer_party, balance_amount, grand_total, due_date
    FROM sales_records 
    WHERE (balance_amount > 0.01 OR balance_amount IS NULL) AND due_date = ?
    ''', (today,))
    due_today_rows = [dict(r) for r in cursor.fetchall()]
    total_due_today = sum(r["balance_amount"] if r["balance_amount"] is not None else r["grand_total"] for r in due_today_rows)
    
    # 2. Overdue Collections
    cursor.execute('''
    SELECT invoice_no, customer_party, balance_amount, grand_total, due_date
    FROM sales_records 
    WHERE (balance_amount > 0.01 OR balance_amount IS NULL) AND due_date < ?
    ORDER BY due_date ASC
    ''', (today,))
    overdue_rows = []
    total_overdue = 0.0
    for r in cursor.fetchall():
        d = dict(r)
        bal = d["balance_amount"] if d["balance_amount"] is not None else d["grand_total"]
        days = (datetime.strptime(today, "%Y-%m-%d") - datetime.strptime(d["due_date"], "%Y-%m-%d")).days
        d["overdue_days"] = days
        d["balance"] = bal
        total_overdue += bal
        overdue_rows.append(d)
        
    # 3. Payables Due (Rough Suppliers & Labour)
    cursor.execute('''
    SELECT lot_no, party_name, balance_amount, total_rough_amount, due_date
    FROM rough_lots 
    WHERE balance_amount > 0.01 AND due_date <= date(?, '+7 days')
    ORDER BY due_date ASC
    ''', (today,))
    payables_due = [dict(r) for r in cursor.fetchall()]
    total_rough_due = sum(r["balance_amount"] for r in payables_due)
    
    cursor.execute('''
    SELECT 
        COALESCE(SUM(CASE WHEN actual_total_labour > 0 THEN actual_total_labour ELSE est_total_labour END), 0) as earned,
        (SELECT COALESCE(SUM(amount), 0) FROM labour_payments) as paid
    FROM rough_lots
    ''')
    labour_row = cursor.fetchone()
    pending_labour = max(0.0, round(labour_row["earned"] - labour_row["paid"], 2))
    
    # 4. Stock on Memo / Jangad
    cursor.execute("SELECT * FROM jangad_memo WHERE status = 'out_on_memo' ORDER BY id DESC")
    memos_out = [dict(r) for r in cursor.fetchall()]
    total_memo_pcs = sum(m["pcs"] for m in memos_out)
    total_memo_cts = round(sum(m["carats"] for m in memos_out), 2)
    total_memo_val = round(sum(m["total_val"] for m in memos_out), 2)
    
    conn.close()
    
    return {
        "date": today,
        "collections": {
            "due_today_amount": round(total_due_today, 2),
            "due_today_count": len(due_today_rows),
            "due_today_list": due_today_rows,
            "overdue_amount": round(total_overdue, 2),
            "overdue_count": len(overdue_rows),
            "overdue_list": overdue_rows
        },
        "payables": {
            "rough_due_7_days": round(total_rough_due, 2),
            "rough_due_list": payables_due,
            "pending_labour": pending_labour,
            "total_payables": round(total_rough_due + pending_labour, 2)
        },
        "memo_stock": {
            "total_memos_out": len(memos_out),
            "total_pcs": total_memo_pcs,
            "total_carats": total_memo_cts,
            "total_estimated_value": total_memo_val,
            "memos_list": memos_out
        }
    }

# --- AGING ANALYSIS ---

@app.get("/api/accounts/aging")
def get_aging_analysis():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM sales_records WHERE balance_amount > 0.01 OR balance_amount IS NULL ORDER BY date ASC")
    rows = cursor.fetchall()
    conn.close()
    
    today = datetime.now().strftime("%Y-%m-%d")
    
    aging_buckets = {
        "current": 0.0,
        "overdue_1_15": 0.0,
        "overdue_16_30": 0.0,
        "overdue_30_plus": 0.0
    }
    overdue_invoices = []
    
    for r in rows:
        d = dict(r)
        bal = d.get("balance_amount") if d.get("balance_amount") is not None else (d.get("grand_total") or d["total_amount"])
        due = d.get("due_date") or d["date"]
        
        if bal <= 0.01:
            continue
            
        overdue_days = 0
        if today > due:
            try:
                overdue_days = (datetime.strptime(today, "%Y-%m-%d") - datetime.strptime(due, "%Y-%m-%d")).days
            except Exception:
                overdue_days = 0
                
        d["overdue_days"] = overdue_days
        d["balance_amount"] = bal
        
        if overdue_days == 0:
            aging_buckets["current"] += bal
        elif 1 <= overdue_days <= 15:
            aging_buckets["overdue_1_15"] += bal
            overdue_invoices.append(d)
        elif 16 <= overdue_days <= 30:
            aging_buckets["overdue_16_30"] += bal
            overdue_invoices.append(d)
        else:
            aging_buckets["overdue_30_plus"] += bal
            overdue_invoices.append(d)
            
    for k in aging_buckets:
        aging_buckets[k] = round(aging_buckets[k], 2)
        
    return {
        "aging_buckets": aging_buckets,
        "total_overdue": round(aging_buckets["overdue_1_15"] + aging_buckets["overdue_16_30"] + aging_buckets["overdue_30_plus"], 2),
        "overdue_invoices": sorted(overdue_invoices, key=lambda x: x["overdue_days"], reverse=True)
    }

# --- PRINTABLE BILL / INVOICE ---

@app.get("/api/invoices/{sale_id}/print", response_class=HTMLResponse)
def print_invoice(sale_id: int):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM sales_records WHERE id = ?", (sale_id,))
    sale = cursor.fetchone()
    if not sale:
        conn.close()
        raise HTTPException(status_code=404, detail="Record not found")
    
    s = dict(sale)
    cursor.execute("SELECT * FROM parties WHERE name = ?", (s["customer_party"],))
    party = cursor.fetchone()
    p = dict(party) if party else {}
    conn.close()
    
    sale_type = s.get("sale_type") or "regular"
    doc_title = "TAX INVOICE" if sale_type == "gst_invoice" else "CASH MEMO / DELIVERY CHALLAN"
    inv_no = s.get("invoice_no") or f"BILL-{s['id']}"
    inv_date = s["date"]
    due_date = s.get("due_date") or s["date"]
    terms_days = s.get("terms_days") or 30
    
    buyer_name = s["customer_party"]
    buyer_city = s.get("customer_city") or p.get("city") or "Surat"
    buyer_state = s.get("customer_state") or p.get("state") or "Gujarat"
    buyer_gstin = s.get("customer_gstin") or p.get("gstin") or ""
    
    pcs = s["pcs"]
    carats = s["carats"]
    rate_pc = s["rate_per_pc"]
    rate_ct = s["rate_per_carat"]
    subtotal = s["total_amount"]
    
    gst_rate = s.get("gst_rate") or 0.0
    cgst = s.get("cgst_amount") or 0.0
    sgst = s.get("sgst_amount") or 0.0
    igst = s.get("igst_amount") or 0.0
    grand_total = s.get("grand_total") or subtotal
    amount_in_words = num_to_words_inr(grand_total)
    
    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <title>{doc_title} - {inv_no}</title>
  <style>
    @page {{ size: A4; margin: 12mm; }}
    body {{
      font-family: 'Segoe UI', Arial, sans-serif;
      color: #0f172a;
      margin: 0;
      padding: 0;
      background: #f8fafc;
      font-size: 12px;
    }}
    .invoice-box {{
      max-width: 800px;
      margin: 15px auto;
      padding: 24px;
      border: 1.5px solid #1e293b;
      background: #fff;
      box-shadow: 0 4px 12px rgba(0,0,0,0.06);
    }}
    .table {{ width: 100%; border-collapse: collapse; }}
    .text-center {{ text-align: center; }}
    .text-right {{ text-align: right; }}
    .bold {{ font-weight: bold; }}
    .border-b {{ border-bottom: 1.5px solid #1e293b; }}
    .border-all td, .border-all th {{ border: 1px solid #1e293b; padding: 6px; }}
    .items-table th {{ background: #f1f5f9; font-size: 11px; text-transform: uppercase; }}
    .items-table td {{ padding: 8px 6px; }}
    .print-btn {{
      display: block;
      margin: 10px auto;
      padding: 10px 24px;
      background: #0284c7;
      color: #fff;
      border: none;
      border-radius: 6px;
      font-weight: bold;
      cursor: pointer;
      font-size: 14px;
    }}
    @media print {{
      body {{ background: #fff; }}
      .invoice-box {{ box-shadow: none; margin: 0; border: 1px solid #000; }}
      .no-print {{ display: none; }}
    }}
  </style>
</head>
<body>

  <div class="no-print" style="text-align: center; padding: 10px;">
    <button class="print-btn" onclick="window.print()">🖨️ Print / Save Document</button>
  </div>

  <div class="invoice-box">
    <div class="text-center border-b" style="padding-bottom: 8px;">
      <h3 style="margin: 0; font-size: 13px; text-transform: uppercase; letter-spacing: 2px;">{doc_title}</h3>
    </div>

    <table class="table border-b" style="margin-top: 8px; padding-bottom: 8px;">
      <tr>
        <td style="width: 58%; vertical-align: top; padding-right: 12px;">
          <h2 style="margin: 0 0 4px 0; color: #0f172a; font-size: 18px; letter-spacing: 0.5px;">KRISHNASHRAY JEWELS</h2>
          <p style="margin: 2px 0; line-height: 1.4; color: #334155;">
            OFFICE NO 8, KOHINOOR DIAMOND CENTER APT.,<br>
            LIMDACHOK, JALALPORE ROAD, Navsari - 396445, Gujarat<br>
            {f'<b>GSTIN:</b> 24AILPD6947Q1ZL<br>' if sale_type == 'gst_invoice' else ''}
            <b>Phone:</b> +91 9712991507
          </p>
        </td>
        <td style="width: 42%; vertical-align: top; border-left: 1px solid #cbd5e1; padding-left: 12px;">
          <table style="width: 100%;">
            <tr><td class="bold">Doc Ref No.:</td><td class="text-right bold" style="font-size: 14px; color: #0284c7;">{inv_no}</td></tr>
            <tr><td>Dated:</td><td class="text-right">{inv_date}</td></tr>
            <tr><td>Payment Terms:</td><td class="text-right">{terms_days} Days</td></tr>
            <tr><td class="bold" style="color: #dc2626;">Due Date:</td><td class="text-right bold" style="color: #dc2626;">{due_date}</td></tr>
            <tr><td>Lot No:</td><td class="text-right">{s['lot_no']}</td></tr>
          </table>
        </td>
      </tr>
    </table>

    <div style="padding: 8px 0;" class="border-b">
      <span class="bold" style="text-decoration: underline; font-size: 11px; text-transform: uppercase;">Party / Buyer:</span>
      <h3 style="margin: 4px 0 2px 0; font-size: 14px;">{buyer_name}</h3>
      <p style="margin: 2px 0; color: #334155;">
        {buyer_city}, {buyer_state}<br>
        {f'<b>GSTIN:</b> {buyer_gstin}<br>' if buyer_gstin else ''}
      </p>
    </div>

    <table class="table items-table border-all" style="margin-top: 12px;">
      <thead>
        <tr>
          <th style="width: 5%;">#</th>
          <th style="width: 45%;">Description of Goods</th>
          <th style="width: 12%;">HSN/SAC</th>
          <th style="width: 12%;">Quantity</th>
          <th style="width: 12%;">Rate</th>
          <th style="width: 14%;" class="text-right">Amount (₹)</th>
        </tr>
      </thead>
      <tbody>
        <tr style="height: 100px; vertical-align: top;">
          <td class="text-center">1</td>
          <td>
            <b>NATURAL LOOSE ROUND POLISH DIAMONDS</b><br>
            <span style="font-size: 11px; color: #475569;">Lot Ref: {s['lot_no']} | Pcs: {pcs} | Broker: {s['broker_name'] or 'None'}</span>
          </td>
          <td class="text-center">71023910</td>
          <td class="text-center"><b>{carats:.2f} CT</b><br><small style="color: #64748b;">({pcs} Pcs)</small></td>
          <td class="text-center">₹{rate_ct:,.2f} / ct<br><small style="color: #64748b;">(₹{rate_pc}/pc)</small></td>
          <td class="text-right bold">₹{subtotal:,.2f}</td>
        </tr>
        <tr>
          <td colspan="5" class="text-right bold">Sub Total</td>
          <td class="text-right bold">₹{subtotal:,.2f}</td>
        </tr>
        {f'<tr><td colspan="5" class="text-right">CGST @ {gst_rate/2:.2f}%</td><td class="text-right">₹{cgst:,.2f}</td></tr><tr><td colspan="5" class="text-right">SGST @ {gst_rate/2:.2f}%</td><td class="text-right">₹{sgst:,.2f}</td></tr>' if cgst > 0 else ''}
        {f'<tr><td colspan="5" class="text-right">IGST @ {gst_rate:.2f}%</td><td class="text-right">₹{igst:,.2f}</td></tr>' if igst > 0 else ''}
        <tr style="background: #f8fafc; font-size: 13px;">
          <td colspan="5" class="text-right bold">Grand Total</td>
          <td class="text-right bold" style="color: #0284c7; font-size: 15px;">₹{grand_total:,.2f}</td>
        </tr>
      </tbody>
    </table>

    <div style="padding: 8px 0;" class="border-b">
      <b>Amount in words:</b> <span style="font-style: italic;">{amount_in_words}</span>
    </div>

    <table style="width: 100%; margin-top: 20px;">
      <tr>
        <td style="width: 50%; vertical-align: top;">
          <p style="font-size: 11px; color: #475569; margin: 0 0 6px 0;">
            {f'<b>Bank Details for Transfer:</b><br>Bank: BANK OF BARODA | Branch: Jalalpore<br>A/c No: 07850200000363 | IFSC: BARB0JALALP<br>' if sale_type == 'gst_invoice' else ''}
            <b>Terms:</b> Goods once sold will not be taken back.<br>
            Subject to Surat / Navsari Jurisdiction.
          </p>
        </td>
        <td style="width: 50%; text-align: center; vertical-align: bottom;">
          <p style="margin: 0; font-size: 11px;">for <b>KRISHNASHRAY JEWELS</b></p>
          <div style="height: 45px;"></div>
          <p style="margin: 0; border-top: 1px dashed #64748b; padding-top: 4px; font-weight: bold;">
            Authorised Signatory
          </p>
        </td>
      </tr>
    </table>
  </div>
</body>
</html>
"""
    return html

# --- SUMMARY & ROJMEL APIS ---

@app.post("/api/kv/rollover")
def rollover_month(req: RolloverInput):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
    SELECT * FROM kv_inventory 
    WHERE month_year = ? AND remaining_pcs > 0 AND status != 'carried_forward'
    ''', (req.from_month,))
    items = cursor.fetchall()
    
    if not items:
        conn.close()
        raise HTTPException(status_code=400, detail=f"No unsold inventory to carry forward from {req.from_month}!")
    
    total_pcs = 0
    total_carats = 0.0
    total_cost = 0.0
    
    for row in items:
        item = dict(row)
        rem_pcs = item["remaining_pcs"]
        rem_carat = item["remaining_carat"]
        unit_cost = item["rough_cost_share"] + item["labour_cost_per_pc"]
        item_cost = round(rem_pcs * unit_cost, 2)
        
        total_pcs += rem_pcs
        total_carats += rem_carat
        total_cost += item_cost
        
        cursor.execute('''
        INSERT INTO kv_inventory (
            lot_no, lot_id, inward_date, month_year, total_pcs, polish_carat,
            labour_cost_per_pc, rough_cost_share, total_cost,
            remaining_pcs, remaining_carat, status, created_by
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'in_stock', ?)
        ''', (
            f"{item['lot_no']} (C/F)", item["lot_id"], datetime.now().strftime("%Y-%m-%d"),
            req.to_month, rem_pcs, rem_carat, item["labour_cost_per_pc"], item["rough_cost_share"],
            item_cost, rem_pcs, rem_carat, req.user_name
        ))
        cursor.execute("UPDATE kv_inventory SET status = 'carried_forward' WHERE id = ?", (item["id"],))
    
    today_str = datetime.now().strftime("%Y-%m-%d")
    cursor.execute('''
    INSERT INTO monthly_rollovers (from_month, to_month, total_pcs, total_carats, total_cost, rollover_date, created_by)
    VALUES (?, ?, ?, ?, ?, ?, ?)
    ''', (req.from_month, req.to_month, total_pcs, round(total_carats, 2), round(total_cost, 2), today_str, req.user_name))
    
    conn.commit()
    conn.close()
    
    log_audit(
        req.user_name, "ROLLOVER", "monthly_rollovers", f"{req.from_month}->{req.to_month}",
        f"Inventory Rollover: {req.from_month} to {req.to_month} ({total_pcs} pcs, {round(total_carats, 2)} ct, Cost: ₹{total_cost})",
        {"from_month": req.from_month, "to_month": req.to_month, "pcs": total_pcs, "carats": total_carats, "cost": total_cost}
    )
    return {"status": "success", "carried_pcs": total_pcs, "carried_carats": round(total_carats, 2), "total_cost": total_cost}

@app.get("/api/accounts/summary")
def get_accounts_summary():
    conn = get_db()
    cursor = conn.cursor()
    
    cursor.execute("SELECT COALESCE(SUM(total_rough_amount), 0) as total_purchase FROM rough_lots")
    total_rough_purchase = cursor.fetchone()["total_purchase"]
    
    cursor.execute("SELECT COALESCE(SUM(amount), 0) as paid_to_sellers FROM party_payments WHERE payment_type = 'paid' AND party_type = 'rough_seller'")
    total_paid_to_sellers = cursor.fetchone()["paid_to_sellers"]
    pending_rough_payable = max(0.0, round(total_rough_purchase - total_paid_to_sellers, 2))
    
    cursor.execute('''
    SELECT 
        COALESCE(SUM(CASE WHEN actual_total_labour > 0 THEN actual_total_labour ELSE est_total_labour END), 0) as total_labour_earned
    FROM rough_lots
    ''')
    total_labour_earned = cursor.fetchone()["total_labour_earned"]
    
    cursor.execute("SELECT COALESCE(SUM(amount), 0) as total_labour_paid FROM labour_payments")
    total_labour_paid = cursor.fetchone()["total_labour_paid"]
    pending_labour_payable = max(0.0, round(total_labour_earned - total_labour_paid, 2))
    
    cursor.execute("SELECT COALESCE(SUM(COALESCE(grand_total, total_amount)), 0) as total_sales FROM sales_records")
    total_sales = cursor.fetchone()["total_sales"]
    
    cursor.execute("SELECT COALESCE(SUM(amount), 0) as received_from_buyers FROM party_payments WHERE payment_type = 'received' AND party_type = 'polish_buyer'")
    received_from_buyers = cursor.fetchone()["received_from_buyers"]
    pending_ugharani = max(0.0, round(total_sales - received_from_buyers, 2))
    
    cursor.execute("SELECT COALESCE(SUM(brokerage_amount), 0) as total_brokerage FROM sales_records")
    total_brokerage = cursor.fetchone()["total_brokerage"]
    
    cursor.execute("SELECT COALESCE(SUM(amount), 0) as paid_brokerage FROM party_payments WHERE payment_type = 'paid' AND party_type = 'broker'")
    paid_brokerage = cursor.fetchone()["paid_brokerage"]
    pending_brokerage = max(0.0, round(total_brokerage - paid_brokerage, 2))
    
    cursor.execute('''
    SELECT 
        COALESCE(SUM(remaining_pcs), 0) as total_stock_pcs,
        COALESCE(SUM(remaining_carat), 0) as total_stock_carats,
        COALESCE(SUM(remaining_pcs * (rough_cost_share + labour_cost_per_pc)), 0) as total_stock_cost
    FROM kv_inventory WHERE remaining_pcs > 0 AND status = 'in_stock'
    ''')
    stock_row = cursor.fetchone()
    
    cursor.execute("SELECT COALESCE(SUM(amount), 0) as total_aavak FROM rojmel WHERE type IN ('aavak', 'uchhina_lidha')")
    total_aavak = cursor.fetchone()["total_aavak"]
    
    cursor.execute("SELECT COALESCE(SUM(amount), 0) as total_javak FROM rojmel WHERE type IN ('javak', 'kharcho', 'upad', 'uchhina_aapya')")
    total_javak = cursor.fetchone()["total_javak"]
    cash_in_hand = round(total_aavak - total_javak, 2)
    
    today = datetime.now().strftime("%Y-%m-%d")
    cursor.execute("SELECT COUNT(*) as overdue_count FROM sales_records WHERE (balance_amount > 0.01 OR balance_amount IS NULL) AND due_date < ?", (today,))
    overdue_count = cursor.fetchone()["overdue_count"]
    
    cursor.execute("SELECT COALESCE(SUM(pcs), 0) as memo_pcs, COALESCE(SUM(carats), 0) as memo_cts FROM jangad_memo WHERE status = 'out_on_memo'")
    memo_row = cursor.fetchone()
    
    conn.close()
    
    return {
        "pending_rough_payable": pending_rough_payable,
        "total_rough_purchase": total_rough_purchase,
        "total_paid_to_sellers": total_paid_to_sellers,
        
        "pending_labour_payable": pending_labour_payable,
        "total_labour_earned": total_labour_earned,
        "total_labour_paid": total_labour_paid,
        
        "pending_ugharani": pending_ugharani,
        "total_sales": total_sales,
        "received_from_buyers": received_from_buyers,
        "overdue_invoices_count": overdue_count,
        
        "pending_brokerage": pending_brokerage,
        "total_brokerage": total_brokerage,
        
        "stock_pcs": stock_row["total_stock_pcs"],
        "stock_carats": round(stock_row["total_stock_carats"], 2),
        "stock_cost_value": round(stock_row["total_stock_cost"], 2),
        
        "memo_pcs": memo_row["memo_pcs"],
        "memo_cts": round(memo_row["memo_cts"], 2),
        
        "cash_in_hand": cash_in_hand,
        "total_aavak": total_aavak,
        "total_javak": total_javak
    }

@app.get("/api/accounts/parties")
def get_parties(party_type: Optional[str] = None):
    conn = get_db()
    cursor = conn.cursor()
    if party_type:
        cursor.execute("SELECT * FROM parties WHERE party_type = ? ORDER BY name ASC", (party_type,))
    else:
        cursor.execute("SELECT * FROM parties ORDER BY name ASC")
    parties = [dict(row) for row in cursor.fetchall()]
    
    result = []
    for p in parties:
        p_name = p["name"]
        ptype = p["party_type"]
        balance = 0.0
        
        if ptype == "rough_seller":
            cursor.execute("SELECT COALESCE(SUM(total_rough_amount), 0) as pur FROM rough_lots WHERE party_name = ?", (p_name,))
            pur = cursor.fetchone()["pur"]
            cursor.execute("SELECT COALESCE(SUM(amount), 0) as pd FROM party_payments WHERE party_name = ? AND payment_type = 'paid'", (p_name,))
            pd = cursor.fetchone()["pd"]
            balance = round(pur - pd, 2)
        elif ptype == "polish_buyer":
            cursor.execute("SELECT COALESCE(SUM(COALESCE(grand_total, total_amount)), 0) as sal FROM sales_records WHERE customer_party = ?", (p_name,))
            sal = cursor.fetchone()["sal"]
            cursor.execute("SELECT COALESCE(SUM(amount), 0) as rc FROM party_payments WHERE party_name = ? AND payment_type = 'received'", (p_name,))
            rc = cursor.fetchone()["rc"]
            balance = round(sal - rc, 2)
        elif ptype == "broker":
            cursor.execute("SELECT COALESCE(SUM(brokerage_amount), 0) as brk FROM sales_records WHERE broker_name = ?", (p_name,))
            brk = cursor.fetchone()["brk"]
            cursor.execute("SELECT COALESCE(SUM(amount), 0) as pd FROM party_payments WHERE party_name = ? AND payment_type = 'paid'", (p_name,))
            pd = cursor.fetchone()["pd"]
            balance = round(brk - pd, 2)
            
        p_dict = dict(p)
        p_dict["balance"] = balance
        result.append(p_dict)
        
    conn.close()
    return {"parties": result}

@app.post("/api/accounts/party_payment")
def record_party_payment(req: PartyPaymentInput):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
    INSERT INTO party_payments (party_name, party_type, payment_type, date, amount, payment_mode, reference_no, notes, created_by)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (req.party_name, req.party_type, req.payment_type, req.date, req.amount, req.payment_mode, req.reference_no, req.notes, req.user_name))
    pid = cursor.lastrowid
    
    if req.payment_mode.lower() == 'cash':
        roj_type = "javak" if req.payment_type == "paid" else "aavak"
        month_year = req.date[:7]
        cursor.execute('''
        INSERT INTO rojmel (date, month_year, type, party_name, category, amount, notes, created_by)
        VALUES (?, ?, ?, ?, 'party_payment', ?, ?, ?)
        ''', (req.date, month_year, roj_type, req.party_name, req.amount, f"Cash {req.payment_type} ({req.notes or ''})", req.user_name))
        
    conn.commit()
    conn.close()
    
    log_audit(
        req.user_name, "CREATE", "party_payments", str(pid),
        f"Party Payment: {req.party_name} - ₹{req.amount} ({req.payment_type}, {req.payment_mode})",
        req.model_dump()
    )
    return {"status": "success", "payment_id": pid}

@app.get("/api/accounts/labour")
def get_labour_records():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM labour_payments ORDER BY id DESC")
    payments = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return {"labour_payments": payments}

@app.post("/api/accounts/labour_payment")
def add_labour_payment(req: LabourPaymentInput):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
    INSERT INTO labour_payments (lot_no, date, amount, payment_mode, notes, created_by)
    VALUES (?, ?, ?, ?, ?, ?)
    ''', (req.lot_no, req.date, req.amount, req.payment_mode, req.notes, req.user_name))
    pid = cursor.lastrowid
    
    if req.payment_mode.lower() == 'cash':
        month_year = req.date[:7]
        cursor.execute('''
        INSERT INTO rojmel (date, month_year, type, party_name, category, amount, notes, created_by)
        VALUES (?, ?, 'javak', 'Labour Payment', 'labour', ?, ?, ?)
        ''', (req.date, month_year, req.amount, f"Labour paid - Lot {req.lot_no or 'General'}", req.user_name))
        
    conn.commit()
    conn.close()
    
    log_audit(
        req.user_name, "CREATE", "labour_payments", str(pid),
        f"Labour Paid: ₹{req.amount} ({req.payment_mode}, Lot: {req.lot_no or 'General'})",
        req.model_dump()
    )
    return {"status": "success", "id": pid}

@app.get("/api/accounts/rojmel")
def get_rojmel(month_year: Optional[str] = None):
    conn = get_db()
    cursor = conn.cursor()
    if month_year:
        cursor.execute("SELECT * FROM rojmel WHERE month_year = ? ORDER BY date DESC, id DESC", (month_year,))
    else:
        cursor.execute("SELECT * FROM rojmel ORDER BY date DESC, id DESC")
    records = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return {"records": records}

@app.post("/api/accounts/rojmel")
def add_rojmel(req: RojmelInput):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
    INSERT INTO rojmel (date, month_year, type, party_name, category, amount, notes, created_by)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    ''', (req.date, req.month_year, req.type, req.party_name, req.category, req.amount, req.notes, req.user_name))
    rid = cursor.lastrowid
    conn.commit()
    conn.close()
    
    log_audit(
        req.user_name, "CREATE", "rojmel", str(rid),
        f"Cashbook Entry: {req.type.upper()} ₹{req.amount} ({req.party_name or req.category}: {req.notes or ''})",
        req.model_dump()
    )
    return {"status": "success", "id": rid}

@app.delete("/api/accounts/rojmel/{id}")
def delete_rojmel(id: int, user_name: str = Query(...)):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM rojmel WHERE id = ?", (id,))
    row = cursor.fetchone()
    if not row:
        conn.close()
        raise HTTPException(status_code=404, detail="Entry not found")
    row_dict = dict(row)
    cursor.execute("DELETE FROM rojmel WHERE id = ?", (id,))
    conn.commit()
    conn.close()
    
    log_audit(user_name, "DELETE", "rojmel", str(id), f"Deleted Cashbook Entry: {row_dict['type']} ₹{row_dict['amount']}", row_dict)
    return {"status": "success"}

# --- AUDIT LOGS ---

@app.get("/api/audit_logs")
def get_audit_logs(limit: int = 100):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM audit_logs ORDER BY id DESC LIMIT ?", (limit,))
    logs = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return {"logs": logs}

# --- EXCEL WORKBOOK EXPORT ---

@app.get("/api/export/excel")
def export_excel():
    conn = get_db()
    export_path = os.path.join(os.path.dirname(__file__), "diamond_hisab_export.xlsx")
    
    with pd.ExcelWriter(export_path, engine='openpyxl') as writer:
        pd.read_sql("SELECT * FROM rough_lots ORDER BY id DESC", conn).to_excel(writer, sheet_name='Rough & Manufacturing', index=False)
        pd.read_sql("SELECT * FROM kv_inventory ORDER BY id DESC", conn).to_excel(writer, sheet_name='KV Stock Inventory', index=False)
        pd.read_sql("SELECT * FROM sales_records ORDER BY id DESC", conn).to_excel(writer, sheet_name='Sales & Invoices', index=False)
        pd.read_sql("SELECT * FROM jangad_memo ORDER BY id DESC", conn).to_excel(writer, sheet_name='Jangad Memo Stock', index=False)
        pd.read_sql("SELECT * FROM invoice_payments ORDER BY id DESC", conn).to_excel(writer, sheet_name='Invoice Payments', index=False)
        pd.read_sql("SELECT * FROM labour_payments ORDER BY id DESC", conn).to_excel(writer, sheet_name='Labour Account', index=False)
        pd.read_sql("SELECT * FROM party_payments ORDER BY id DESC", conn).to_excel(writer, sheet_name='Party Ledgers', index=False)
        pd.read_sql("SELECT * FROM rojmel ORDER BY id DESC", conn).to_excel(writer, sheet_name='Cashbook & Rojmel', index=False)
        pd.read_sql("SELECT * FROM audit_logs ORDER BY id DESC", conn).to_excel(writer, sheet_name='Audit Trail', index=False)
        
    conn.close()
    return FileResponse(export_path, filename=f"diamond_hisab_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx")

# --- SERVE FRONTEND ---

@app.get("/")
def serve_index():
    return RedirectResponse(url="/portfolio", status_code=302)

@app.get("/app1", response_class=HTMLResponse)
def serve_app1():
    fpath = os.path.join(os.path.dirname(__file__), "templates", "app1_shailesh.html")
    if os.path.exists(fpath):
        with open(fpath, "r", encoding="utf-8") as f:
            return f.read()
    return "<h1>App 1 Loading...</h1>"

@app.get("/app2", response_class=HTMLResponse)
def serve_app2():
    fpath = os.path.join(os.path.dirname(__file__), "templates", "app2_factory.html")
    if os.path.exists(fpath):
        with open(fpath, "r", encoding="utf-8") as f:
            return f.read()
    return "<h1>App 2 Loading...</h1>"

@app.get("/app3", response_class=HTMLResponse)
def serve_app3():
    fpath = os.path.join(os.path.dirname(__file__), "templates", "app3_karigar.html")
    if os.path.exists(fpath):
        with open(fpath, "r", encoding="utf-8") as f:
            return f.read()
    return "<h1>App 3 Loading...</h1>"

@app.get("/app4", response_class=HTMLResponse)
def serve_app4():
    fpath = os.path.join(os.path.dirname(__file__), "templates", "app4_kamlesh.html")
    if os.path.exists(fpath):
        with open(fpath, "r", encoding="utf-8") as f:
            return f.read()
    return "<h1>App 4 Loading...</h1>"

@app.get("/app5", response_class=HTMLResponse)
def serve_app5():
    fpath = os.path.join(os.path.dirname(__file__), "templates", "app5_gst.html")
    if os.path.exists(fpath):
        with open(fpath, "r", encoding="utf-8") as f:
            return f.read()
    return "<h1>App 5 Loading...</h1>"

@app.get("/portfolio", response_class=HTMLResponse)
def serve_portfolio():
    fpath = os.path.join(os.path.dirname(__file__), "templates", "portfolio.html")
    if os.path.exists(fpath):
        with open(fpath, "r", encoding="utf-8") as f:
            return f.read()
    return "<h1>Portfolio Loading...</h1>"

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("server:app", host="0.0.0.0", port=8000, reload=True)
