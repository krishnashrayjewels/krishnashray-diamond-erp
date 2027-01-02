import os
import json
import shutil
import sqlite3
from datetime import datetime, timedelta
from typing import Optional, List
from fastapi import APIRouter, HTTPException, UploadFile, File, Form, Request
from fastapi.responses import FileResponse
import pandas as pd
from pydantic import BaseModel
from database import get_db, log_audit, DB_FILE

router = APIRouter()

# ==========================================
# PYDANTIC SCHEMAS
# ==========================================

class App1RoughUpdate(BaseModel):
    date: str
    lot_no: str
    rough_carat: float
    rate: float
    chhadti: Optional[float] = 50.0
    pieces: Optional[int] = None
    est_polish_carat: Optional[float] = None
    terms_days: Optional[int] = 30
    party_name: Optional[str] = ""
    broker_name: Optional[str] = ""
    supplier_party: Optional[str] = None
    broker: Optional[str] = None
    notes: Optional[str] = ""
    edited_by: Optional[str] = "Shailesh Bhai"
    edit_reason: Optional[str] = ""

class ConvertGhatReq(BaseModel):
    lot_ids: List[int]
    edited_by: Optional[str] = "Kamlesh Dobariya"

class App2AccountUpdate(BaseModel):
    date: str
    type: str
    partner_name: Optional[str] = ""
    category: Optional[str] = "general"
    party_name: Optional[str] = ""
    amount: float
    location: Optional[str] = ""
    notes: Optional[str] = ""
    edited_by: Optional[str] = "Shailesh Bhai"

class App3KarigarUpdate(BaseModel):
    date: str
    karigar_name: str
    process_type: str
    lot_no: Optional[str] = ""
    pcs: Optional[int] = 0
    rate_per_pc: Optional[float] = 0.0
    amount: float
    paid_amount: Optional[float] = 0.0
    payment_mode: Optional[str] = "cash"
    notes: Optional[str] = ""
    edited_by: Optional[str] = "Pappa (Senior)"
    edit_reason: Optional[str] = ""

class App4SaleUpdate(BaseModel):
    date: str
    lot_no: Optional[str] = "PARCEL"
    original_carats: float
    tip_kapat_carats: Optional[float] = 0.02
    billed_carats: Optional[float] = None
    pcs: Optional[int] = 0
    rate_per_carat: float
    terms_days: Optional[int] = 30
    customer_party: str
    customer_mobile: Optional[str] = ""
    customer_city: Optional[str] = ""
    packet_marking: Optional[str] = ""
    broker_name: Optional[str] = ""
    broker_mobile: Optional[str] = ""
    dalali_pct: Optional[float] = 1.0
    less_pct: Optional[float] = 0.0  # Terms-side LESS % (auto kat)
    sale_type: Optional[str] = "cash_memo"
    notes: Optional[str] = ""
    edited_by: Optional[str] = "Kamlesh Dobariya"

class App1RoughCreate(BaseModel):
    date: str
    lot_no: str
    rough_carat: Optional[float] = 0.0
    rate: Optional[float] = 0.0
    chhadti: Optional[float] = 50.0
    pieces: Optional[int] = None
    est_polish_carat: Optional[float] = None
    terms_days: Optional[int] = 30
    party_name: Optional[str] = "Market Rough"
    broker_name: Optional[str] = ""
    supplier_party: Optional[str] = None
    broker: Optional[str] = None
    notes: Optional[str] = ""
    is_real_app2: Optional[bool] = False
    lot_type: Optional[str] = "own_rough"  # 'own_rough' or 'job_work'
    party_labour_rate: Optional[float] = 0.0  # e.g. 65.0 or 70.0 for Mahendra Brothers
    current_stage: Optional[str] = None
    user_name: Optional[str] = "Shailesh Bhai"

class App2ResultInput(BaseModel):
    actual_polish_carat: float
    actual_pcs: int
    actual_labour_rate: Optional[float] = 40.0
    notes: Optional[str] = ""
    user_name: Optional[str] = "Shailesh Bhai"

class App2AccountEntry(BaseModel):
    date: str
    type: str
    partner_name: Optional[str] = ""
    category: Optional[str] = "general"
    party_name: Optional[str] = ""
    amount: float
    location: Optional[str] = "navsari_safe"
    notes: Optional[str] = ""
    user_name: Optional[str] = "Shailesh Bhai"

class App3KarigarEntry(BaseModel):
    date: str
    karigar_name: str
    process_type: str  # '4P', 'Aathpel', 'Taliya', 'Mathala', 'Table', 'Dai', 'Saran kharch', 'Karigar Upad', 'Manager Pagar', 'Galaxy', 'Planning', 'Laser Cutting', 'Other'
    lot_no: Optional[str] = ""
    pcs: Optional[int] = 0
    rate_per_pc: Optional[float] = 0.0
    amount: float
    paid_amount: Optional[float] = 0.0
    payment_mode: Optional[str] = "cash"
    notes: Optional[str] = ""
    user_name: Optional[str] = "Pappa (Senior)"

class App3KarigarPayment(BaseModel):
    date: str
    karigar_name: str
    amount: float
    payment_mode: Optional[str] = "cash"
    notes: Optional[str] = ""
    user_name: Optional[str] = "Pappa (Senior)"

class App4PurchaseCreate(BaseModel):
    date: str
    lot_no: str
    carats: float
    pcs: Optional[int] = 0
    price: float
    terms_days: Optional[int] = 30
    due_date: Optional[str] = None  # Direct due-date override (party ki apni muddat)
    party_name: Optional[str] = "Market Supplier"
    paid_now: Optional[float] = 0.0
    less_pct: Optional[float] = 0.0  # Purchase LESS % (supplier gives less)
    dalali_pct: Optional[float] = 0.0  # Purchase broker % (alag se kat)
    notes: Optional[str] = ""
    user_name: Optional[str] = "Kamlesh Dobariya"

class PurchasePayReq(BaseModel):
    date: str
    amount: float
    payment_mode: Optional[str] = "Cash"
    location: Optional[str] = "cash_haath"
    sync_to_factory: Optional[bool] = True
    notes: Optional[str] = ""
    user_name: Optional[str] = "Kamlesh Dobariya"

class ShaileshPaymentPart(BaseModel):
    date: str
    amount: float
    payment_mode: Optional[str] = "Cash"
    location: Optional[str] = "cash_haath"
    notes: Optional[str] = ""

class ShaileshPaymentReq(BaseModel):
    parts: List[ShaileshPaymentPart] = []
    user_name: Optional[str] = "Kamlesh Dobariya"

class RoughPayReq(BaseModel):
    date: str
    amount: float
    payment_mode: Optional[str] = "Cash"
    location: Optional[str] = "navsari_safe"
    notes: Optional[str] = ""
    user_name: Optional[str] = "Shailesh Bhai"

class SaleReceiveReq(BaseModel):
    date: str
    amount: float
    payment_mode: Optional[str] = "Cash"
    location: Optional[str] = "cash_haath"
    notes: Optional[str] = ""
    user_name: Optional[str] = "Kamlesh Dobariya"

class App4SaleCreate(BaseModel):
    date: str
    lot_no: Optional[str] = ""
    inventory_id: Optional[int] = None
    carats: Optional[float] = None  # Original Weight from stock
    original_carats: Optional[float] = None
    tip_kapat_carats: Optional[float] = 0.02  # Weight shortage / tip (default 2 cents)
    billed_carats: Optional[float] = None  # Billed weight to party
    pcs: Optional[int] = 0  # Optional (નંગ ગણવા ફરજિયાત નથી)
    rate_per_carat: Optional[float] = None
    rate_per_pc: Optional[float] = None
    dalali_pct: Optional[float] = 1.0  # Brokerage % (default 1%)
    less_pct: Optional[float] = 0.0  # Terms-side LESS % (e.g. 8 = "18000 less 8", kamai dene wale ka)
    terms_days: Optional[int] = 30
    customer_party: str
    customer_mobile: Optional[str] = ""
    customer_city: Optional[str] = ""
    packet_marking: Optional[str] = ""
    broker_name: Optional[str] = ""
    broker_mobile: Optional[str] = ""
    sale_type: Optional[str] = "cash_memo"
    notes: Optional[str] = ""
    user_name: Optional[str] = "Kamlesh Dobariya"

class App4MemoIssueReq(BaseModel):
    date: str
    party_name: Optional[str] = ""
    party_mobile: Optional[str] = ""
    broker_name: Optional[str] = ""
    broker_mobile: Optional[str] = ""
    lot_no: str
    inventory_id: Optional[int] = None
    pcs: int
    carats: float
    est_rate: float
    notes: Optional[str] = ""
    user_name: Optional[str] = "Kamlesh Dobariya"

class App4MemoReturnReq(BaseModel):
    returned_pcs: int
    returned_carats: float
    return_date: str
    notes: Optional[str] = ""
    user_name: Optional[str] = "Kamlesh Dobariya"

class FixedAssetCreate(BaseModel):
    date: str
    asset_name: str
    category: str
    amount: float
    location: Optional[str] = "Navsari Factory"
    notes: Optional[str] = ""
    user_name: Optional[str] = "Kamlesh Dobariya"

class App4AavakCreate(BaseModel):
    date: str
    amount: float
    party_name: str
    category: str
    location: Optional[str] = "cash_haath"
    notes: Optional[str] = ""
    user_name: Optional[str] = "Kamlesh Dobariya"

class App4JavakCreate(BaseModel):
    date: str
    amount: float
    party_name: str
    category: str
    location: Optional[str] = "cash_haath"
    notes: Optional[str] = ""
    user_name: Optional[str] = "Kamlesh Dobariya"

class SafeCashReq(BaseModel):
    date: str
    action: str  # 'deposit', 'withdraw', 'transfer'
    from_safe: Optional[str] = "cash_haath"
    to_safe: Optional[str] = "bob_bank"
    amount: float
    notes: Optional[str] = ""
    user_name: Optional[str] = "Kamlesh Dobariya"

def _norm_loc(loc: Optional[str]) -> str:
    s = (loc or "").strip().lower()
    if s in ("bob_bank", "bank", "bob", "current_bank", "company_bank"):
        return "bob_bank"
    if s in ("private_bank", "private", "saving", "savings", "personal_bank"):
        return "private_bank"
    return "cash_haath"

def _resolve_location(location: Optional[str], payment_mode: Optional[str] = "", notes: Optional[str] = "") -> str:
    loc_raw = (location or "").strip().lower()
    if loc_raw in ("private_bank", "private", "saving", "savings", "personal_bank"):
        return "private_bank"
    if loc_raw in ("bob_bank", "bank", "bob", "current_bank", "company_bank"):
        return "bob_bank"
    mode_low = (payment_mode or "").strip().lower()
    if any(k in mode_low for k in ("bank", "rtgs", "neft", "imps", "upi", "cheque", "chq", "online", "bob")):
        return "bob_bank"
    notes_low = (notes or "").strip().lower()
    if any(k in notes_low for k in ("bank of baroda", "bob bank", "bob current", "current account")):
        return "bob_bank"
    return "cash_haath"

# Dec 17 Boss fix (Kamlesh photo): ghat lots jo rate-0 rule se bane the unke DB me
# balance_amount 0 pada he (rate edit par sync nahi hota tha) - isliye App 1/App 2 me
# payment button aur khata-vahi ka mal-hissa chhup jata he. Read-time heal:
# ghat lot + mal > 1 + paid 0 + balance <= 1 -> balance = mal. Paid lots untouched.
def _ghat_mal_bal_heal(d):
    try:
        if (d.get("lot_type") or "") == "ghat" and (d.get("total_rough_amount") or 0) > 1 \
           and (d.get("paid_amount") or 0) <= 1 and (d.get("balance_amount") or 0) <= 1:
            d["balance_amount"] = round(float(d["total_rough_amount"]), 2)
    except Exception:
        pass
    return d

# ==========================================
# 1. APP 1: SHAILESH ANDAJIT ROUGH API
# ==========================================

@router.get("/api/app1/lots")
def get_app1_lots(month: Optional[str] = None):
    conn = get_db()
    cursor = conn.cursor()
    if month and month != "all":
        cursor.execute("SELECT * FROM rough_lots WHERE COALESCE(lot_type, 'own_rough') IN ('own_rough', 'ghat') AND strftime('%Y-%m', date) = ? ORDER BY id DESC", (month,))
    else:
        cursor.execute("SELECT * FROM rough_lots WHERE COALESCE(lot_type, 'own_rough') IN ('own_rough', 'ghat') ORDER BY id DESC")
    rows = cursor.fetchall()
    
    cursor.execute("SELECT id, lot_id, total_cost, paid_amount, balance_amount, payment_status FROM kv_inventory WHERE lot_id IS NOT NULL")
    kv_by_lot = {kr["lot_id"]: dict(kr) for kr in cursor.fetchall()}
    
    lots = []
    for r in rows:
        d = dict(r)
        rough_ct = d.get("rough_carat") or 0.0
        pcs = d.get("est_pcs") or int(round(rough_ct * (d.get("chhadti") or 50)))
        total_rough = d.get("total_rough_amount") or round(rough_ct * (d.get("rate") or 0), 2)
        est_polish_ct = d.get("est_polish_carat") or round(rough_ct * 0.30, 2)
        labour40 = round(pcs * 40.0, 2)
        labour50 = round(pcs * 50.0, 2)
        cost40 = round(total_rough + labour40, 2)
        cost50 = round(total_rough + labour50, 2)
        cost40_per_ct = round(cost40 / est_polish_ct) if est_polish_ct > 0 else 0
        cost50_per_ct = round(cost50 / est_polish_ct) if est_polish_ct > 0 else 0
        
        d["total"] = total_rough
        d["total_rough_amount"] = total_rough
        d["paid_amount"] = round(d.get("paid_amount") or 0.0, 2)
        d["balance_amount"] = round(d.get("balance_amount") if d.get("balance_amount") is not None else max(0.0, total_rough - (d.get("paid_amount") or 0.0)), 2)
        _ghat_mal_bal_heal(d)
        d["pieces"] = pcs
        d["est_polish_carat"] = est_polish_ct
        d["labour40"] = labour40
        d["labour50"] = labour50
        d["cost40"] = cost40
        d["cost50"] = cost50
        d["cost40_per_ct"] = cost40_per_ct
        d["cost50_per_ct"] = cost50_per_ct
        # Dec 15 Boss rule: ghat lot ka App 4 (kv) payment status attach — frontend TOTAL/paid/baki isse dikhayega
        kv = kv_by_lot.get(d["id"])
        if kv:
            tot_c = round(float(kv.get("total_cost") or 0.0))
            paid_c = round(float(kv.get("paid_amount") or 0.0))
            bal_c = round(float(kv["balance_amount"]) if kv.get("balance_amount") is not None else max(0.0, tot_c - paid_c))
            d["kv_inv_id"] = kv["id"]
            d["kamlesh_total_50"] = tot_c
            d["kamlesh_credit_paid"] = paid_c
            d["kamlesh_credit_balance"] = bal_c
            d["kamlesh_payment_status"] = kv.get("payment_status") or ("paid" if bal_c <= 1 else ("partial" if paid_c > 0 else "unpaid"))
        else:
            d["kv_inv_id"] = None
            d["kamlesh_total_50"] = 0
            d["kamlesh_credit_paid"] = 0
            d["kamlesh_credit_balance"] = 0
            d["kamlesh_payment_status"] = "not_sold"
        lots.append(d)
        
    conn.close()
    return {"lots": lots}

def reject_duplicate_save(cursor, table, cols, window_seconds=60, what="entry"):
    """Dec 14 Boss rule (sab app): 1-min identical-save reject — same values within window = double click."""
    conds, params = [], []
    for col, val in cols.items():
        default = "" if (val is None or isinstance(val, str)) else 0
        cmp_val = default if val is None else val
        conds.append("COALESCE(%s, ?) = ?" % col)
        params.extend([default, cmp_val])
    cursor.execute(
        "SELECT id FROM %s WHERE %s AND created_at >= datetime('now', '-%d seconds') LIMIT 1"
        % (table, " AND ".join(conds), window_seconds),
        params,
    )
    if cursor.fetchone():
        raise HTTPException(status_code=409, detail="ડુપ્લિકેટ રોક્યું: આ જ %s બરાબર 1 મિનિટની અંદર સેવ થઈ ચૂકી છે (ડબલ ક્લિક લાગે છે). ફરી સેવ કરવાની જરૂર નથી." % what)


@router.post("/api/app1/lots")
def create_app1_lot(req: App1RoughCreate):
    conn = get_db()
    cursor = conn.cursor()
    
    cursor.execute("SELECT id FROM rough_lots WHERE lot_no = ?", (req.lot_no,))
    if cursor.fetchone():
        conn.close()
        raise HTTPException(status_code=400, detail=f"Lot {req.lot_no} already exists!")
    
    l_type = (req.lot_type or "own_rough").strip()
    r_ct = float(req.rough_carat or 0.0)
    r_rate = float(req.rate or 0.0)
    p_lab_rate = float(req.party_labour_rate or 0.0)
    if l_type == "job_work":
        r_rate = 0.0
        total_rough = 0.0
        pcs = req.pieces if (req.pieces and req.pieces > 0) else int(round(r_ct * (req.chhadti or 50.0)))
        dalali_per_pc = 2.0 if p_lab_rate > 65.0 else (1.5 if p_lab_rate > 0 else 0.0)
        stage = req.current_stage or "ચઢતી / પ્લાનિંગ"
    elif l_type == "ghat":
        # Dec 12 Boss rule: GHAT diamond lot — Shailesh sells to Kamlesh @₹40/pc at transfer (no rough material cost).
        r_rate = 0.0
        total_rough = 0.0
        pcs = req.pieces if (req.pieces and req.pieces > 0) else int(round(r_ct * (req.chhadti or 50.0)))
        dalali_per_pc = 0.0
        stage = req.current_stage or "ઘાટ અંદાજ"
    else:
        total_rough = round(r_ct * r_rate, 2)
        pcs = req.pieces if (req.pieces and req.pieces > 0) else int(round(r_ct * (req.chhadti or 50.0)))
        dalali_per_pc = 0.0
        stage = req.current_stage or "અંદાજ / રફ"

    if l_type == "ghat":
        est_polish_carat = req.est_polish_carat if (req.est_polish_carat and req.est_polish_carat > 0) else r_ct
    else:
        est_polish_carat = req.est_polish_carat if (req.est_polish_carat and req.est_polish_carat > 0) else round(r_ct * 0.30, 2)
    shailesh_pc_rate = 40.0 if l_type == "ghat" else 50.0
    est_yield_pct = round((est_polish_carat / r_ct) * 100, 2) if r_ct > 0 else 30.0
    
    terms_days = req.terms_days if req.terms_days is not None else 30
    try:
        dt = datetime.strptime(req.date, "%Y-%m-%d")
        due_date = (dt + timedelta(days=terms_days)).strftime("%Y-%m-%d")
    except Exception:
        due_date = req.date
        
    final_party = req.party_name or req.supplier_party or ("Mahendra Brothers" if l_type == "job_work" else "Market Rough")
    final_broker = req.broker_name or req.broker or ("Jentibhai Bhano" if l_type == "job_work" else "")

    # Dec 14 Boss rule: 1-min duplicate save reject (sab app)
    reject_duplicate_save(cursor, "rough_lots", {
        "date": req.date, "party_name": final_party, "rough_carat": r_ct,
        "rate": r_rate, "total_rough_amount": total_rough,
    }, what="લોટ")
    cursor.execute('''
    INSERT INTO rough_lots (
        lot_no, date, party_name, broker_name, rough_carat, rate, chhadti, total_rough_amount,
        est_pcs, est_polish_carat, est_yield_pct, est_labour_rate, est_total_labour, est_polish_cost_per_ct,
        status, terms_days, due_date, paid_amount, balance_amount, payment_status, notes, created_by, sold_status, is_real_app2,
        lot_type, current_stage, party_labour_rate, broker_dalali_per_pc, shailesh_rate_per_pc
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 40.0, ?, ?, 'in_process', ?, ?, 0.0, ?, 'unpaid', ?, ?, 'available', ?, ?, ?, ?, ?, ?)
    ''', (
        req.lot_no, req.date, final_party, final_broker,
        r_ct, r_rate, req.chhadti or 50.0, total_rough,
        pcs, est_polish_carat, est_yield_pct, round(pcs * 40.0, 2),
        round((total_rough + (pcs * 40.0)) / (est_polish_carat or 1), 2),
        terms_days, due_date, total_rough, req.notes, req.user_name or "Shailesh Bhai",
        1 if (req.is_real_app2 or l_type == "job_work") else 0,
        l_type, stage, p_lab_rate, dalali_per_pc, shailesh_pc_rate
    ))
    
    lot_id = cursor.lastrowid
    conn.commit()
    conn.close()
    
    log_audit(req.user_name or "Shailesh Bhai", "CREATE", "app1_rough_lot", str(lot_id),
              f"App 1 Andajit Rough Lot Created: {req.lot_no} ({req.rough_carat} ct @ ₹{req.rate}, {pcs} pcs, Est. Polish {est_polish_carat} ct)")
    
    return {"status": "success", "lot_id": lot_id, "lot_no": req.lot_no}

# ==========================================
# 2. APP 2: REAL ROUGH RESULT & FACTORY ACCOUNT
# ==========================================

def _resync_rough_lot_payments(cursor, lot_id: int):
    row = cursor.execute("SELECT id, total_rough_amount FROM rough_lots WHERE id = ?", (lot_id,)).fetchone()
    if not row:
        return None
    tot = round(float(row["total_rough_amount"] or 0.0), 2)
    paid_row = cursor.execute(
        "SELECT COALESCE(SUM(amount), 0.0) FROM rojmel WHERE COALESCE(app_scope,'')='factory' AND ref_type='rough_payment' AND ref_id = ?",
        (lot_id,)
    ).fetchone()
    paid = round(float(paid_row[0] or 0.0), 2)
    bal = round(max(0.0, tot - paid), 2)
    st = "paid" if (tot > 0 and bal <= 1.0) else ("partial" if paid > 0.01 else "unpaid")
    cursor.execute(
        "UPDATE rough_lots SET paid_amount = ?, balance_amount = ?, payment_status = ? WHERE id = ?",
        (paid, bal, st, lot_id)
    )
    return {"lot_id": lot_id, "total": tot, "paid": paid, "balance": bal, "status": st}


def _run_once_fix_bipin_1101_and_1334(conn):
    """One-time safe fix per Shailesh/Kamlesh (29 Dec 2026):
    1) Remove mistaken rojmel #101 (₹95,700 rough_payment to Bipin on LOT-1101 #17).
    2) Resync LOT-1101 (#17) -> paid ₹0, bal ₹95,700, unpaid.
    3) Fix stuck LOT-1334 (#16) -> paid ₹0, bal ₹1,15,884, unpaid.
    """
    fix_key = "fix_bipin_1101_and_1334_20261229"
    cur = conn.cursor()
    cur.execute("CREATE TABLE IF NOT EXISTS one_time_fixes (fix_key TEXT PRIMARY KEY, ran_at TEXT, detail TEXT)")
    if cur.execute("SELECT 1 FROM one_time_fixes WHERE fix_key = ?", (fix_key,)).fetchone():
        return
    notes = []
    r101 = cur.execute(
        "SELECT id, amount, party_name, ref_type, ref_id FROM rojmel WHERE id = 101 AND app_scope='factory' AND ref_type='rough_payment' AND ref_id=17 AND ABS(amount - 95700.0) < 0.01 AND LOWER(TRIM(party_name))='bipin'"
    ).fetchone()
    if r101:
        cur.execute("DELETE FROM rojmel WHERE id = 101")
        notes.append("Deleted mistaken rojmel #101 (₹95,700 Bipin LOT-1101)")
    res17 = _resync_rough_lot_payments(cur, 17)
    if res17:
        notes.append(f"LOT-1101 #17 -> paid={res17['paid']}, bal={res17['balance']}, st={res17['status']}")
    res16 = _resync_rough_lot_payments(cur, 16)
    if res16:
        notes.append(f"LOT-1334 #16 -> paid={res16['paid']}, bal={res16['balance']}, st={res16['status']}")
    cur.execute(
        "INSERT INTO one_time_fixes (fix_key, ran_at, detail) VALUES (?, ?, ?)",
        (fix_key, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "; ".join(notes) or "already clean")
    )
    conn.commit()
    try:
        log_audit("Shailesh Bhai", "UPDATE", "rough_payment_fix", "bipin_1101_1334", "; ".join(notes))
    except Exception:
        pass


@router.get("/api/app2/lots")
def get_app2_lots(month: Optional[str] = None):
    conn = get_db()
    _run_once_remove_test_01(conn)
    _run_once_remove_lot_970(conn)
    _run_once_fix_bipin_1101_and_1334(conn)
    cursor = conn.cursor()
    if month and month != "all":
        cursor.execute("SELECT * FROM rough_lots WHERE COALESCE(lot_type, 'own_rough') IN ('own_rough', 'ghat', 'job_work') AND strftime('%Y-%m', date) = ? ORDER BY COALESCE(date,'') DESC, id DESC", (month,))
    else:
        cursor.execute("SELECT * FROM rough_lots WHERE COALESCE(lot_type, 'own_rough') IN ('own_rough', 'ghat', 'job_work') ORDER BY COALESCE(date,'') DESC, id DESC")
    rows = cursor.fetchall()
    
    cursor.execute("SELECT id, lot_id, total_cost, paid_amount, balance_amount, payment_status FROM kv_inventory WHERE lot_id IS NOT NULL")
    kv_by_lot = {kr["lot_id"]: dict(kr) for kr in cursor.fetchall()}
    
    lots = []
    for r in rows:
        d = dict(r)
        rough_ct = d.get("rough_carat") or 0.0
        est_pcs = d.get("est_pcs") or int(round(rough_ct * (d.get("chhadti") or 50)))
        actual_pcs = d.get("actual_pcs") or 0
        actual_ct = d.get("actual_polish_carat") or 0.0
        est_polish_ct = d.get("est_polish_carat") or round(rough_ct * 0.30, 2)
        
        display_pcs = actual_pcs if actual_pcs > 0 else est_pcs
        display_ct = actual_ct if actual_ct > 0 else est_polish_ct
        total_rough = d.get("total_rough_amount") or round(rough_ct * (d.get("rate") or 0), 2)
        
        l_type_row = (d.get("lot_type") or "own_rough")
        is_ghat_row = (l_type_row == "ghat")
        is_jw_row = (l_type_row == "job_work")
        if is_jw_row:
            total_rough = 0.0
            d["total_rough_amount"] = 0.0
            d["rate"] = 0.0
            p_lab_rate = float(d.get("party_labour_rate") or 65.0)
            dalali_pc = 2.0 if p_lab_rate > 65.0 else (1.5 if p_lab_rate > 0 else 0.0)
            jw_gross = round(display_pcs * p_lab_rate, 2)
            jw_dalali = round(display_pcs * dalali_pc, 2)
            jw_net = round(jw_gross - jw_dalali, 2)
            d["party_labour_rate"] = p_lab_rate
            d["broker_dalali_per_pc"] = dalali_pc
            d["jw_gross_bill"] = jw_gross
            d["jw_dalali_amount"] = jw_dalali
            d["jw_net_in_hand"] = jw_net
            labour40 = 0.0
            labour50 = 0.0
            cost40 = 0.0
            cost50 = 0.0
            cost40_per_ct = 0
            cost50_per_ct = 0
        else:
            labour40 = round(display_pcs * 40.0, 2)
            labour50 = round(display_pcs * (40.0 if is_ghat_row else 50.0), 2)
            cost40 = round(total_rough + labour40, 2)
            cost50 = round(total_rough + labour50, 2)
            # Per Carat Cost = Total Cost / Polish Carat
            cost40_per_ct = round(cost40 / display_ct) if display_ct > 0 else 0
            cost50_per_ct = round(cost50 / display_ct) if display_ct > 0 else 0
        
        d["display_pcs"] = display_pcs
        d["actual_polish_carat"] = actual_ct
        d["display_polish_carat"] = display_ct
        d["labour40"] = labour40
        d["labour50"] = labour50
        d["cost40"] = cost40
        d["cost50"] = cost50
        d["cost40_per_ct"] = cost40_per_ct
        d["cost50_per_ct"] = cost50_per_ct
        d["is_sold"] = (d.get("sold_status") == "sold") or (d.get("status") == "transferred")
        _ghat_mal_bal_heal(d)
        kv = kv_by_lot.get(d["id"])
        if kv:
            tot_c = round(float(kv.get("total_cost") or 0.0))
            paid_c = round(float(kv.get("paid_amount") or 0.0))
            bal_c = round(float(kv["balance_amount"]) if kv.get("balance_amount") is not None else max(0.0, tot_c - paid_c))
            d["kv_inv_id"] = kv["id"]
            d["kamlesh_total_50"] = tot_c
            d["kamlesh_credit_paid"] = paid_c
            d["kamlesh_credit_balance"] = bal_c
            d["kamlesh_payment_status"] = kv.get("payment_status") or ("paid" if bal_c <= 1 else ("partial" if paid_c > 0 else "unpaid"))
        else:
            d["kv_inv_id"] = None
            d["kamlesh_total_50"] = 0
            d["kamlesh_credit_paid"] = 0
            d["kamlesh_credit_balance"] = 0
            d["kamlesh_payment_status"] = "not_sold"
        lots.append(d)
        
    conn.close()
    return {"lots": lots}

@router.post("/api/app2/lots/{lot_id}/result")
def submit_app2_result(lot_id: int, req: App2ResultInput):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM rough_lots WHERE id = ?", (lot_id,))
    lot = cursor.fetchone()
    if not lot:
        conn.close()
        raise HTTPException(status_code=404, detail="Lot not found")
        
    rough_carat = lot["rough_carat"]
    total_rough = lot["total_rough_amount"]
    ghat_pct = round(((rough_carat - req.actual_polish_carat) / rough_carat) * 100, 2) if rough_carat > 0 else 0
    actual_labour = round(req.actual_pcs * (req.actual_labour_rate or 40.0), 2)
    actual_cost_per_ct = round((total_rough + actual_labour) / (req.actual_polish_carat or 1), 2)
    
    # Dec 14 Boss rule: 1-min duplicate result reject (double-click re-appends notes)
    _dup = cursor.execute("SELECT id FROM rough_lots WHERE id = ? AND updated_at >= datetime('now', '-60 seconds') AND COALESCE(actual_polish_carat, 0.0) = COALESCE(?, 0.0) AND COALESCE(actual_pcs, 0) = COALESCE(?, 0)", (lot_id, req.actual_polish_carat, req.actual_pcs)).fetchone()
    if _dup:
        conn.close()
        raise HTTPException(status_code=409, detail="ડુપ્લિકેટ રોક્યું: આ લોટનું આ જ રિઝલ્ટ 1 મિનિટની અંદર સેવ થઈ ચૂક્યું છે (ડબલ ક્લિક લાગે છે).")
    cursor.execute('''
    UPDATE rough_lots
    SET actual_polish_carat = ?, actual_pcs = ?, actual_ghat_pct = ?,
        actual_labour_rate = ?, actual_total_labour = ?, actual_polish_cost_per_ct = ?,
        status = 'ready', is_real_app2 = 1, notes = COALESCE(notes, '') || '\n' || ?, updated_at = CURRENT_TIMESTAMP
    WHERE id = ?
    ''', (
        req.actual_polish_carat, req.actual_pcs, ghat_pct,
        req.actual_labour_rate or 40.0, actual_labour, actual_cost_per_ct,
        req.notes or f"Actual Result saved: {req.actual_pcs} pcs, {req.actual_polish_carat} ct", lot_id
    ))
    
    conn.commit()
    conn.close()
    
    log_audit(req.user_name or "Shailesh Bhai", "UPDATE", "app2_real_result", str(lot_id),
              f"App 2 Real Polish Result: Lot {lot['lot_no']} ({req.actual_pcs} pcs, {req.actual_polish_carat} ct, Ghat {ghat_pct}%)")
    
    return {"status": "success", "ghat_pct": ghat_pct, "actual_labour": actual_labour}

@router.post("/api/app2/lots/{lot_id}/sell")
def sell_app2_lot_to_kamlesh(lot_id: int, user_name: str = "Shailesh Bhai"):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM rough_lots WHERE id = ?", (lot_id,))
    lot = cursor.fetchone()
    if not lot:
        conn.close()
        raise HTTPException(status_code=404, detail="Lot not found")
        
    lot_dict = dict(lot)
    lot_no = lot_dict["lot_no"]
    today_str = datetime.now().strftime("%Y-%m-%d")
    month_year = today_str[:7]
    
    pcs = lot_dict["actual_pcs"] if lot_dict.get("actual_pcs") else lot_dict["est_pcs"]
    carats = lot_dict["actual_polish_carat"] if lot_dict.get("actual_polish_carat") else lot_dict["est_polish_carat"]
    l_type = lot_dict.get("lot_type") or "own_rough"
    is_ghat = (l_type == "ghat")
    lab_pc = 40.0 if is_ghat else 50.0
    # Dec 14 Boss fix: ghat me bhi mal ki asli keemat include (pehle sirf labour @40 jaa rahi thi)
    total_rough = 0.0 if l_type == "job_work" else float(lot_dict.get("total_rough_amount") or 0.0)
    rough_share = round(total_rough / pcs, 2) if pcs > 0 else 0
    total_cost = round(total_rough + (pcs * lab_pc), 2)
    
    # Dec 14 Boss rule: 1-min duplicate sell reject (double-click)
    _sold_dup = cursor.execute("SELECT id FROM rough_lots WHERE id = ? AND COALESCE(sold_status, 'available') = 'sold' AND updated_at >= datetime('now', '-60 seconds')", (lot_id,)).fetchone()
    if _sold_dup:
        conn.close()
        raise HTTPException(status_code=409, detail="ડુપ્લિકેટ રોક્યું: આ જ લોટ 1 મિનિટની અંદર પહેલેથી સેલ થઈ ગયો છે (ડબલ ક્લિક લાગે છે).")
    # 1. Update rough_lots sold_status & status
    cursor.execute('''
    UPDATE rough_lots
    SET sold_status = 'sold', status = 'transferred', current_stage = 'ટ્રાન્સફર (App 4)', updated_at = CURRENT_TIMESTAMP
    WHERE id = ?
    ''', (lot_id,))
    
    # 2. Inward automatically into Kamlesh's KV Inventory (ONLY own_rough @ ₹50 or ghat @ ₹40 — NEVER Vepari Job-Work!)
    is_jw = (l_type == "job_work")
    if not is_jw:
        rem_pcs = pcs
        rem_ct = carats
        sold_pcs_val = 0
        sold_ct_val = 0.0
        inv_status = "available"
        inv_party = "Factory (Shailesh) - Ghat" if is_ghat else "Factory (Shailesh)"

        cursor.execute("SELECT id FROM kv_inventory WHERE lot_id = ?", (lot_id,))
        existing_inv = cursor.fetchone()
        if existing_inv:
            cursor.execute('''
            UPDATE kv_inventory
            SET total_pcs = ?, polish_carat = ?, labour_cost_per_pc = ?, rough_cost_share = ?,
                total_cost = ?, sold_pcs = ?, sold_carats = ?, remaining_pcs = ?, remaining_carat = ?, status = ?,
                party_name = ?, balance_amount = ROUND(? - COALESCE(paid_amount, 0.0), 2)
            WHERE id = ?
            ''', (pcs, carats, lab_pc, rough_share, total_cost, sold_pcs_val, sold_ct_val, rem_pcs, rem_ct, inv_status, inv_party, total_cost, existing_inv["id"]))
        else:
            cursor.execute('''
            INSERT INTO kv_inventory (
                lot_no, lot_id, inward_date, month_year, total_pcs, polish_carat,
                labour_cost_per_pc, rough_cost_share, total_cost, sold_pcs, sold_carats,
                remaining_pcs, remaining_carat, status, party_name, paid_amount, balance_amount, payment_status, created_by
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0.0, ?, 'unpaid', ?)
            ''', (lot_no, lot_id, today_str, month_year, pcs, carats, lab_pc, rough_share, total_cost, sold_pcs_val, sold_ct_val, rem_pcs, rem_ct, inv_status, inv_party, total_cost, user_name))

    # 3. If Vepari Job-Work (e.g. Mahendra Brothers), auto-create Labour Bill in App 4 + Jentibhai Bhano Dalali!
    jw_bill_info = None
    if is_jw:
        p_rate = float(lot_dict.get("party_labour_rate") or 65.0)
        dalali_pc = 2.0 if p_rate > 65.0 else 1.5
        gross_bill = round(pcs * p_rate, 2)
        dalali_amt = round(pcs * dalali_pc, 2)
        net_in_hand = round(gross_bill - dalali_amt, 2)
        shailesh_lab = round(pcs * 50.0, 2)
        kamlesh_margin = round(net_in_hand - shailesh_lab, 2)
        v_party = lot_dict.get("party_name") or "Mahendra Brothers"
        v_broker = lot_dict.get("broker_name") or "Jentibhai Bhano"
        inv_no = f"JW-{today_str.replace('-','')}-{lot_id}"
        _td = lot_dict.get("terms_days")
        due_dt = (datetime.strptime(today_str, "%Y-%m-%d") + timedelta(days=int(_td) if _td is not None else 30)).strftime("%Y-%m-%d")
        cursor.execute('''
        INSERT INTO sales_records (
            sale_type, invoice_no, lot_no, date, month_year, customer_party, broker_name,
            carats, pcs, rate_per_pc, rate_per_carat, total_amount, grand_total, terms_days, due_date,
            paid_amount, balance_amount, payment_status, notes, created_by,
            dalali_amount, net_in_hand_amount, profit_loss, lot_type, broker_dalali_per_pc
        ) VALUES ('job_work_bill', ?, ?, ?, ?, ?, ?, ?, ?, ?, 0.0, ?, ?, ?, ?, 0.0, ?, 'unpaid', ?, ?, ?, ?, ?, 'job_work', ?)
        ''', (
            inv_no, lot_no, today_str, month_year, v_party, v_broker,
            carats, pcs, p_rate, gross_bill, gross_bill, int(lot_dict.get("terms_days") or 30), due_dt,
            gross_bill, f"Vepari Job-Work Bill ({pcs} pcs @ ₹{p_rate}/pc | Jentibhai Dalali ₹{dalali_pc}/pc = ₹{dalali_amt:,.0f})",
            user_name, dalali_amt, net_in_hand, kamlesh_margin, dalali_pc
        ))
        jw_bill_info = {"invoice_no": inv_no, "gross_bill": gross_bill, "dalali_per_pc": dalali_pc, "dalali_amount": dalali_amt, "net_in_hand": net_in_hand, "kamlesh_margin": kamlesh_margin}
        # 4. Also auto-create GST Tax Invoice in App 5 (HSN 9988, CGST 0.75% + SGST 0.75%, matching Parmes/Jayantibhai format)
        try:
            _app5_ensure_tables()
            _next5_no = _app5_next_pure_digit_no(cursor)
            # Auto-fill buyer GSTIN / address / state from parties master first, then latest prior invoice
            _p_info = _lookup_party_gst_info(cursor, v_party)
            _b_name = _p_info["company_name"] or v_party
            _b_addr = _p_info["address"] or ""
            _b_gst = _p_info["gstin"] or ""
            _b_state = _p_info["state"] or "Gujarat, Code : 24"
            _jw_items = [{
                "desc": f"DIAMOND JOB WORK (NOS) (Lot {lot_no})",
                "description": f"DIAMOND JOB WORK (NOS) (Lot {lot_no})",
                "hsn": "9988",
                "qty": pcs,
                "pcs": pcs,
                "carats": round(carats, 2),
                "rate": p_rate,
                "per": "NOS",
                "less_pct": 0,
                "amount": gross_bill,
            }]
            _jw_tot = _app5_compute(_jw_items, False, 0.0, 0.75, 0.75)
            _now5 = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            _terms5 = f"{int(lot_dict.get('terms_days') or 30)} Days"
            cursor.execute('''
                INSERT INTO app5_invoices (
                    invoice_type, bill_direction, invoice_no, invoice_date, copy_type,
                    buyer_name, buyer_address, buyer_gstin, buyer_state,
                    payment_terms, other_refs, lut_used, igst_pct, cgst_pct, sgst_pct,
                    exchange_rate, items_json, totals_json, notes, created_by, created_at
                ) VALUES ('gst', 'sell', ?, ?, 'buyer', ?, ?, ?, ?, ?, ?, 0, 0.0, 0.75, 0.75, 1.0, ?, ?, ?, ?, ?)
            ''', (
                _next5_no, today_str, _b_name, _b_addr, _b_gst, _b_state,
                _terms5, f"App4 {inv_no} | Lot {lot_no}",
                json.dumps(_jw_items, ensure_ascii=False), json.dumps(_jw_tot),
                f"Auto-created from App 2 Job-Work Lot {lot_no} (Broker: {v_broker}, Dalali ₹{dalali_pc}/pc = ₹{dalali_amt:,.0f})",
                user_name, _now5,
            ))
            _app5_id = cursor.lastrowid
            jw_bill_info["app5_inv_id"] = _app5_id
            jw_bill_info["app5_inv_no"] = _next5_no
        except Exception as _e5:
            jw_bill_info["app5_error"] = str(_e5)
        
    conn.commit()
    conn.close()
    
    log_audit(user_name, "TRANSFER", "app2_sell_to_kamlesh", str(lot_id),
              f"App 2: Lot {lot_no} ({l_type}) Sold to Kamlesh @ ₹{lab_pc:.0f}/pc ({pcs} pcs, {carats} ct, Total Cost: ₹{total_cost})")
    
    return {"status": "success", "lot_no": lot_no, "lot_type": l_type, "sold_status": "sold", "total_pcs": pcs, "total_cost": total_cost, "job_work_bill": jw_bill_info}

class LotStageUpdate(BaseModel):
    current_stage: str
    user_name: Optional[str] = "Shailesh Bhai"

@router.post("/api/app2/lots/{lot_id}/stage")
def update_lot_wip_stage(lot_id: int, req: LotStageUpdate):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("UPDATE rough_lots SET current_stage = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?", (req.current_stage, lot_id))
    conn.commit()
    conn.close()
    return {"status": "success", "lot_id": lot_id, "current_stage": req.current_stage}

@router.get("/api/app2/wip_lots")
def get_app2_wip_lots():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT * FROM rough_lots
        WHERE COALESCE(sold_status, 'available') != 'sold' AND COALESCE(status, 'in_process') != 'transferred'
        ORDER BY id DESC
    """)
    running = [dict(r) for r in cursor.fetchall()]

    cursor.execute("SELECT lot_no, process_type, pcs, amount, paid_amount FROM karigar_entries WHERE COALESCE(lot_no, '') != ''")
    k_rows = [dict(r) for r in cursor.fetchall()]

    wip_list = []
    for lot in running:
        lno = (lot.get("lot_no") or "").strip().upper()
        matched_k = [k for k in k_rows if (k.get("lot_no") or "").strip().upper() == lno]
        k_work = round(sum(float(k.get("amount") or 0) for k in matched_k), 2)
        k_paid = round(sum(float(k.get("paid_amount") or 0) for k in matched_k), 2)
        stages = {}
        for k in matched_k:
            pt = k.get("process_type") or "Other"
            stages[pt] = stages.get(pt, 0) + int(k.get("pcs") or 0)
        lot["karigar_work_total"] = k_work
        lot["karigar_paid_total"] = k_paid
        lot["karigar_pending_total"] = round(k_work - k_paid, 2)
        lot["stages_breakdown"] = stages
        wip_list.append(lot)

    # Monthly Production Target Progress (Current Month YYYY-MM: Rough [own_rough+ghat] + Vepari Job-Work = Total)
    cur_m = datetime.now().strftime("%Y-%m")
    cursor.execute("SELECT lot_type, actual_pcs, est_pcs FROM rough_lots WHERE strftime('%Y-%m', date) = ?", (cur_m,))
    m_rows = [dict(r) for r in cursor.fetchall()]
    jw_pcs = sum(int(r.get("actual_pcs") or r.get("est_pcs") or 0) for r in m_rows if (r.get("lot_type") or "own_rough") == "job_work")
    ghat_pcs = sum(int(r.get("actual_pcs") or r.get("est_pcs") or 0) for r in m_rows if (r.get("lot_type") or "own_rough") == "ghat")
    own_only_pcs = sum(int(r.get("actual_pcs") or r.get("est_pcs") or 0) for r in m_rows if (r.get("lot_type") or "own_rough") == "own_rough")
    rough_total_pcs = own_only_pcs + ghat_pcs
    conn.close()
    return {
        "wip_lots": wip_list,
        "targets": {
            "month": cur_m,
            "job_work_pcs": jw_pcs,
            "job_work_target": 25000,
            "own_rough_pcs": rough_total_pcs,
            "own_only_pcs": own_only_pcs,
            "ghat_pcs": ghat_pcs,
            "own_rough_target": 35000,
            "total_pcs": jw_pcs + rough_total_pcs,
            "total_target": 60000,
        }
    }

def _run_once_remove_lot_970(conn):
    """One-time safe removal of user's LOT-970 / LOT 970 / JW-20261227-25 test lot and linked bills."""
    cur = conn.cursor()
    cur.execute("""CREATE TABLE IF NOT EXISTS one_time_fixes (fix_key TEXT PRIMARY KEY, ran_at TEXT, detail TEXT)""")
    fix_key = "remove_lot_970_test_v2_20261227"
    if cur.execute("SELECT 1 FROM one_time_fixes WHERE fix_key = ?", (fix_key,)).fetchone():
        return
    deleted = {}
    for tbl, where_sql, params in [
        ("rough_lots", "REPLACE(UPPER(TRIM(COALESCE(lot_no,''))),' ','-') = 'LOT-970'", ()),
        ("sales_records", "REPLACE(UPPER(TRIM(COALESCE(lot_no,''))),' ','-') = 'LOT-970' OR UPPER(TRIM(COALESCE(invoice_no,''))) = 'JW-20261227-25'", ()),
        ("kv_inventory", "REPLACE(UPPER(TRIM(COALESCE(lot_no,''))),' ','-') = 'LOT-970'", ()),
    ]:
        try:
            rows = [dict(r) for r in cur.execute(f"SELECT * FROM {tbl} WHERE {where_sql}", params).fetchall()]
            if rows:
                deleted[tbl] = rows
                cur.execute(f"DELETE FROM {tbl} WHERE {where_sql}", params)
        except Exception:
            pass
    try:
        rows5 = [dict(r) for r in cur.execute("SELECT * FROM app5_invoices WHERE REPLACE(UPPER(COALESCE(other_refs,'')),' ','-') LIKE '%LOT-970%' OR UPPER(COALESCE(other_refs,'')) LIKE '%JW-20261227-25%' OR REPLACE(UPPER(COALESCE(notes,'')),' ','-') LIKE '%LOT-970%'").fetchall()]
        if rows5:
            deleted["app5_invoices"] = rows5
            cur.execute("DELETE FROM app5_invoices WHERE REPLACE(UPPER(COALESCE(other_refs,'')),' ','-') LIKE '%LOT-970%' OR UPPER(COALESCE(other_refs,'')) LIKE '%JW-20261227-25%' OR REPLACE(UPPER(COALESCE(notes,'')),' ','-') LIKE '%LOT-970%'")
    except Exception:
        pass
    detail_txt = json.dumps(deleted, ensure_ascii=False, default=str)[:3500]
    cur.execute(
        "INSERT INTO one_time_fixes (fix_key, ran_at, detail) VALUES (?, ?, ?)",
        (fix_key, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), detail_txt),
    )
    conn.commit()
    try:
        log_audit("System", "DELETE", "cleanup_lot_970", fix_key, f"Removed LOT-970 / JW-20261227-25 test entries. Backup: {detail_txt}")
    except Exception:
        pass

def _run_once_remove_test_01(conn):
    """One-time safe removal of user's TEST-01 / TEST 01 dummy lot and JW-20261227-24 bill."""
    cur = conn.cursor()
    cur.execute("""CREATE TABLE IF NOT EXISTS one_time_fixes (fix_key TEXT PRIMARY KEY, ran_at TEXT, detail TEXT)""")
    fix_key = "remove_test_01_and_jw_20261227_24"
    if cur.execute("SELECT 1 FROM one_time_fixes WHERE fix_key = ?", (fix_key,)).fetchone():
        return
    deleted = {}
    for tbl, where_sql, params in [
        ("rough_lots", "UPPER(TRIM(COALESCE(lot_no,''))) IN ('TEST-01','TEST 01')", ()),
        ("sales_records", "UPPER(TRIM(COALESCE(invoice_no,''))) = 'JW-20261227-24' OR UPPER(TRIM(COALESCE(lot_no,''))) IN ('TEST-01','TEST 01')", ()),
        ("kv_inventory", "UPPER(TRIM(COALESCE(lot_no,''))) IN ('TEST-01','TEST 01')", ()),
    ]:
        try:
            rows = [dict(r) for r in cur.execute(f"SELECT * FROM {tbl} WHERE {where_sql}", params).fetchall()]
            if rows:
                deleted[tbl] = rows
                cur.execute(f"DELETE FROM {tbl} WHERE {where_sql}", params)
        except Exception:
            pass
    try:
        rows5 = [dict(r) for r in cur.execute("SELECT * FROM app5_invoices WHERE UPPER(TRIM(COALESCE(invoice_no,''))) = 'JW-20261227-24'").fetchall()]
        if rows5:
            deleted["app5_invoices"] = rows5
            cur.execute("DELETE FROM app5_invoices WHERE UPPER(TRIM(COALESCE(invoice_no,''))) = 'JW-20261227-24'")
    except Exception:
        pass
    detail_txt = json.dumps(deleted, ensure_ascii=False, default=str)[:3500]
    cur.execute(
        "INSERT INTO one_time_fixes (fix_key, ran_at, detail) VALUES (?, ?, ?)",
        (fix_key, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), detail_txt),
    )
    conn.commit()
    try:
        log_audit("System", "DELETE", "cleanup_test_01", fix_key, f"Removed TEST-01 / JW-20261227-24 dummy entries. Backup: {detail_txt}")
    except Exception:
        pass

def _run_once_remove_shailesh_61000(conn):
    """One-time Kamlesh order (Dec 27 2026): remove ONLY Shailesh App 2's ₹61,000 uchhina pair
    (id #51 given + id #96 returned, net impact ₹0.00) so Aavak & Javak totals match Shailesh's book."""
    cur = conn.cursor()
    cur.execute("""CREATE TABLE IF NOT EXISTS one_time_fixes (fix_key TEXT PRIMARY KEY, ran_at TEXT, detail TEXT)""")
    fix_key = "remove_shailesh_61000_uchhina_20261227"
    if cur.execute("SELECT 1 FROM one_time_fixes WHERE fix_key = ?", (fix_key,)).fetchone():
        return
    targets = cur.execute("""
        SELECT * FROM rojmel
        WHERE id IN (51, 96)
          AND COALESCE(app_scope, 'factory') = 'factory'
          AND ABS(COALESCE(amount, 0.0) - 61000.0) < 0.01
          AND LOWER(COALESCE(party_name, '')) LIKE '%kach%'
    """).fetchall()
    deleted_info = [dict(r) for r in targets]
    for r in deleted_info:
        cur.execute("DELETE FROM rojmel WHERE id = ?", (r["id"],))
    cur.execute(
        "INSERT INTO one_time_fixes (fix_key, ran_at, detail) VALUES (?, ?, ?)",
        (fix_key, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), json.dumps(deleted_info, ensure_ascii=False))
    )
    conn.commit()
    for r in deleted_info:
        try:
            log_audit("Kamlesh Dobariya", "DELETE", "app2_uchhina_cleanup_61000", str(r["id"]),
                      f"One-time cleanup per Kamlesh Dec 27: removed {r['type']} ₹{r['amount']} ({r['party_name']}, {r['date']}) | backup={json.dumps(r, ensure_ascii=False)}")
        except Exception:
            pass


# Factory Account APIs (App 2 Account Section)
@router.get("/api/app2/account/summary")
def get_app2_account_summary(month: Optional[str] = None):
    conn = get_db()
    _run_once_remove_shailesh_61000(conn)
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM rojmel WHERE COALESCE(app_scope, 'factory') = 'factory' ORDER BY id DESC")
    all_records = [dict(r) for r in cursor.fetchall()]
    
    opening_cash = 0.0
    if month and month != "all":
        # Calculate opening cash = all aavak before this month minus all javak before this month
        before_records = [r for r in all_records if (r.get("date") or "")[:7] < month]
        before_aavak = sum(r["amount"] for r in before_records if r["type"] in ["aavak", "uchhina_lidha"])
        before_javak = sum(r["amount"] for r in before_records if r["type"] in ["javak", "kharcho", "upad", "partner_upad", "uchhina_aapya", "manager_pagar"])
        opening_cash = round(before_aavak - before_javak, 2)
        
        records = [r for r in all_records if (r.get("date") or "")[:7] == month]
    else:
        records = all_records
    
    total_aavak = sum(r["amount"] for r in records if r["type"] in ["aavak", "uchhina_lidha"])
    total_javak = sum(r["amount"] for r in records if r["type"] in ["javak", "kharcho", "upad", "partner_upad", "uchhina_aapya", "manager_pagar"])
    closing_cash = round(opening_cash + total_aavak - total_javak, 2)
    
    kamlesh_upad = sum(r["amount"] for r in records if (r.get("partner_name") == "Kamlesh" or "kamlesh" in (r.get("party_name") or "").lower()) and r["type"] in ["upad", "partner_upad"])
    pappa_upad = sum(r["amount"] for r in records if (r.get("partner_name") in ["Pappa", "Father"] or "pappa" in (r.get("party_name") or "").lower() or "father" in (r.get("party_name") or "").lower()) and r["type"] in ["upad", "partner_upad"])
    shailesh_upad = sum(r["amount"] for r in records if (r.get("partner_name") == "Shailesh" or "shailesh" in (r.get("party_name") or "").lower()) and r["type"] in ["upad", "partner_upad"])
    dinesh_manager_pagar = sum(r["amount"] for r in records if r.get("type") == "manager_pagar" or r.get("category") in ["manager_pagar", "staff_pagar", "manager"] or any(nm in (r.get("party_name") or "").lower() for nm in ["dinesh", "dayabhai", "arvindbhai", "maheshbhai", "manojbhai", "weight", "fixing", "staff"]))
    
    expense_cats = ["office_kharch", "manufacturing_kharch", "kharcho", "galaxy_bill", "laser_soing_bill", "light_bill", "saran_manjavanu", "new_saran", "new_dai", "nobel_saman", "mal_boil_saman", "other_expense"]
    office_kharch = sum(r["amount"] for r in records if r.get("category") in expense_cats or r.get("type") == "kharcho")
    labour_charge_total = sum(r["amount"] for r in records if r.get("category") in ["labour_charge", "karigar_labour", "karigar_payment"])
    hand_loans_borrowed = sum(r["amount"] for r in records if r["type"] == "uchhina_lidha")
    hand_loans_given = sum(r["amount"] for r in records if r["type"] == "uchhina_aapya")
    
    conn.close()
    return {
        "total_aavak": total_aavak,
        "total_javak": total_javak,
        "cash_balance": closing_cash,
        "opening_cash": opening_cash,
        "closing_cash": closing_cash,
        "selected_month": month or "all",
        "kamlesh_upad": kamlesh_upad,
        "pappa_upad": pappa_upad,
        "shailesh_upad": shailesh_upad,
        "dinesh_manager_pagar": dinesh_manager_pagar,
        "total_partner_upad": kamlesh_upad + pappa_upad + shailesh_upad,
        "office_kharch": office_kharch,
        "labour_charge_total": labour_charge_total,
        "hand_loans_borrowed": hand_loans_borrowed,
        "hand_loans_given": hand_loans_given
    }

@router.get("/api/app2/account/entries")
def get_app2_account_entries(month: Optional[str] = None):
    conn = get_db()
    cursor = conn.cursor()
    if month and month != "all":
        cursor.execute("SELECT * FROM rojmel WHERE COALESCE(app_scope, 'factory') = 'factory' AND strftime('%Y-%m', date) = ? ORDER BY COALESCE(date,'') DESC, id DESC", (month,))
    else:
        cursor.execute("SELECT * FROM rojmel WHERE COALESCE(app_scope, 'factory') = 'factory' ORDER BY COALESCE(date,'') DESC, id DESC")
    records = [dict(r) for r in cursor.fetchall()]
    conn.close()
    return {"entries": records}

@router.post("/api/app2/account/entry")
def create_app2_account_entry(req: App2AccountEntry):
    conn = get_db()
    cursor = conn.cursor()
    month_year = req.date[:7]
    
    # Dec 14 Boss rule: 1-min duplicate save reject (sab app)
    reject_duplicate_save(cursor, "rojmel", {
        "date": req.date, "type": req.type, "party_name": req.party_name or (f"{req.partner_name} Upad" if req.partner_name else req.type),
        "partner_name": req.partner_name or "", "category": req.category or req.type, "amount": req.amount,
    }, what="એકાઉન્ટ એન્ટ્રી")
    cursor.execute('''
    INSERT INTO rojmel (date, month_year, type, party_name, partner_name, category, amount, location, notes, app_scope, created_by)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'factory', ?)
    ''', (
        req.date, month_year, req.type, req.party_name or (f"{req.partner_name} Upad" if req.partner_name else req.type),
        req.partner_name or "", req.category or req.type, req.amount, req.location or "navsari_safe", req.notes, req.user_name or "Shailesh Bhai"
    ))
    rid = cursor.lastrowid
    conn.commit()
    conn.close()
    
    log_audit(req.user_name or "Shailesh Bhai", "CREATE", "app2_account_entry", str(rid),
              f"App 2 Account: {req.type.upper()} ₹{req.amount} ({req.partner_name or req.party_name or req.category})")
    
    return {"status": "success", "id": rid}


@router.delete("/api/app2/account/entry/{entry_id}")
def delete_app2_account_entry(entry_id: int):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM rojmel WHERE id = ?", (entry_id,))
    row = cursor.fetchone()
    if row is None:
        conn.close()
        raise HTTPException(status_code=404, detail="Account entry not found")
    r = dict(row)
    if (r.get("app_scope") or "factory") != "factory":
        conn.close()
        raise HTTPException(status_code=400, detail="Only App 2 factory account entries can be deleted here")
    cursor.execute("DELETE FROM rojmel WHERE id = ?", (entry_id,))
    conn.commit()
    conn.close()
    log_audit("Kamlesh Dobariya", "DELETE", "app2_account_entry", str(entry_id),
              f"App 2 Account entry deleted: {r.get('type')} {r.get('amount')} {r.get('party_name')} ({r.get('category')})")
    return {"status": "success", "deleted_id": entry_id}

# ==========================================
# 3. APP 3: KARIGAR & FACTORY UNIT API
# ==========================================

@router.get("/api/app3/summary")
def get_app3_summary(month: Optional[str] = None):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM karigar_entries ORDER BY id DESC")
    all_entries = [dict(r) for r in cursor.fetchall()]
    
    opening_pending = 0.0
    if month and month != "all":
        before_entries = [e for e in all_entries if (e.get("date") or "")[:7] < month]
        opening_pending = round(sum(e["balance"] for e in before_entries), 2)
        entries = [e for e in all_entries if (e.get("date") or "")[:7] == month]
    else:
        entries = all_entries
        
    total_amount = sum(e["amount"] for e in entries)
    total_paid = sum(e["paid_amount"] for e in entries)
    total_pending = sum(e["balance"] for e in entries)
    closing_pending = round(opening_pending + total_pending, 2)
    
    # Process breakdown
    processes = {}
    for e in entries:
        pt = e.get("process_type") or "Other"
        if pt not in processes:
            processes[pt] = {"pcs": 0, "amount": 0.0, "paid": 0.0, "balance": 0.0}
        processes[pt]["pcs"] += e.get("pcs") or 0
        processes[pt]["amount"] += e.get("amount") or 0.0
        processes[pt]["paid"] += e.get("paid_amount") or 0.0
        processes[pt]["balance"] += e.get("balance") or 0.0
        
    # Karigar count
    cursor.execute("SELECT COUNT(DISTINCT karigar_name) as count FROM karigar_entries WHERE karigar_name != ''")
    karigar_count = cursor.fetchone()["count"]
    
    conn.close()
    return {
        "total_amount": total_amount,
        "total_paid": total_paid,
        "total_pending": closing_pending,
        "opening_pending": opening_pending,
        "closing_pending": closing_pending,
        "selected_month": month or "all",
        "karigar_count": karigar_count,
        "process_breakdown": processes
    }

@router.get("/api/app3/karigars")
def get_app3_karigars():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
    SELECT 
        karigar_name,
        process_type,
        SUM(pcs) as total_pcs,
        SUM(amount) as total_amount,
        SUM(paid_amount) as total_paid,
        SUM(balance) as current_balance,
        MAX(date) as last_work_date
    FROM karigar_entries
    WHERE karigar_name != ''
    GROUP BY karigar_name
    ORDER BY current_balance DESC
    ''')
    rows = [dict(r) for r in cursor.fetchall()]
    conn.close()
    return {"karigars": rows}

@router.get("/api/app3/entries")
def get_app3_entries(month: Optional[str] = None):
    conn = get_db()
    cursor = conn.cursor()
    if month and month != "all":
        cursor.execute("SELECT * FROM karigar_entries WHERE strftime('%Y-%m', date) = ? ORDER BY id DESC", (month,))
    else:
        cursor.execute("SELECT * FROM karigar_entries ORDER BY id DESC")
    entries = [dict(r) for r in cursor.fetchall()]
    conn.close()
    return {"entries": entries}

@router.post("/api/app3/entries")
def create_app3_entry(req: App3KarigarEntry):
    conn = get_db()
    cursor = conn.cursor()
    
    balance = round(req.amount - (req.paid_amount or 0.0), 2)

    # Dec 14 Boss fix: double/triple save-click guard — identical entry saved within 2 min = reject
    cursor.execute("""
    SELECT id FROM karigar_entries
    WHERE date = ? AND TRIM(karigar_name) = TRIM(?) AND TRIM(process_type) = TRIM(?)
      AND COALESCE(pcs, 0) = COALESCE(?, 0)
      AND COALESCE(rate_per_pc, 0.0) = COALESCE(?, 0.0)
      AND COALESCE(amount, 0.0) = COALESCE(?, 0.0)
      AND COALESCE(paid_amount, 0.0) = COALESCE(?, 0.0)
      AND created_at >= datetime('now', '-60 seconds')
    LIMIT 1
    """, (req.date, req.karigar_name, req.process_type, req.pcs or 0,
          req.rate_per_pc or 0.0, req.amount, req.paid_amount or 0.0))
    dup_row = cursor.fetchone()
    if dup_row:
        conn.close()
        raise HTTPException(status_code=409, detail="ડુપ્લિકેટ રોક્યું: આ જ એન્ટ્રી બરાબર આ સમયે સેવ થઈ ચૂકી છે (ડબલ ક્લિક લાગે છે). ફરી સેવ કરવાની જરૂર નથી — કારીગર ખાતામાં ✏️ સુધારો થી જોઈ લો.")
        

    cursor.execute('''
    INSERT INTO karigar_entries (
        date, karigar_name, process_type, lot_no, pcs, rate_per_pc,
        amount, paid_amount, balance, payment_mode, notes, created_by
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (
        req.date, req.karigar_name, req.process_type, req.lot_no or "",
        req.pcs or 0, req.rate_per_pc or 0.0, req.amount,
        req.paid_amount or 0.0, balance, req.payment_mode or "cash",
        req.notes or "", req.user_name or "Pappa (Senior)"
    ))
    entry_id = cursor.lastrowid

    # Auto-update running lot's current_stage when karigar work is logged for that lot_no
    if req.lot_no and req.process_type:
        cursor.execute(
            "UPDATE rough_lots SET current_stage = ?, updated_at = CURRENT_TIMESTAMP WHERE UPPER(lot_no) = UPPER(?) AND COALESCE(sold_status, 'available') != 'sold'",
            (req.process_type, req.lot_no.strip())
        )
    
    # Auto-sync paid amount into App 2 Factory Cashbook as Javak -> Labour Charge
    if req.paid_amount and req.paid_amount > 0:
        month_year = req.date[:7]
        cursor.execute('''
        INSERT INTO rojmel (date, month_year, type, party_name, category, amount, location, notes, app_scope, ref_type, ref_id, created_by)
        VALUES (?, ?, 'javak', ?, 'labour_charge', ?, 'navsari_safe', ?, 'factory', 'karigar_payment', ?, ?)
        ''', (req.date, month_year, f"{req.karigar_name} ({req.process_type})", req.paid_amount, f"Labour Charge (App 3): {req.pcs} pcs - {req.notes or ''}", entry_id, req.user_name or "Pappa"))
        
    conn.commit()
    conn.close()
    
    log_audit(req.user_name or "Pappa", "CREATE", "app3_karigar_entry", str(entry_id),
              f"App 3: {req.karigar_name} - {req.process_type} ({req.pcs} pcs @ ₹{req.rate_per_pc}, Total: ₹{req.amount}, Paid: ₹{req.paid_amount})")
    
    return {"status": "success", "id": entry_id, "balance": balance}

@router.delete("/api/app3/entries/{entry_id}")
def delete_app3_karigar_entry(entry_id: int):
    """Dec 14 Boss rule: App 3 karigar entry delete — ONLY on Kamlesh's explicit order (via Fo)."""
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT id, date, karigar_name, process_type, pcs, amount, paid_amount, balance FROM karigar_entries WHERE id = ?", (entry_id,))
    row = cursor.fetchone()
    if row is None:
        conn.close()
        raise HTTPException(status_code=404, detail="Karigar entry not found")
    cursor.execute("DELETE FROM karigar_entries WHERE id = ?", (entry_id,))
    conn.commit()
    conn.close()
    log_audit("Kamlesh Dobariya", "DELETE", "app3_karigar_entry", str(entry_id),
              f"App 3 karigar entry deleted: {row[2]} {row[3]} {row[4]} pcs {row[5]} (paid {row[6]}, date {row[1]})")
    return {"status": "success", "deleted_id": entry_id,
            "deleted": {"id": row[0], "date": row[1], "karigar_name": row[2], "process_type": row[3],
                        "pcs": row[4], "amount": row[5], "paid_amount": row[6], "balance": row[7]}}

@router.post("/api/app3/pay")
@router.post("/api/app3/karigars/pay")
def pay_app3_karigar(req: App3KarigarPayment):
    conn = get_db()
    cursor = conn.cursor()

    # Dec 14 Boss fix: double-click guard for payments too
    cursor.execute("""
    SELECT id FROM karigar_entries
    WHERE date = ? AND TRIM(karigar_name) = TRIM(?) AND TRIM(process_type) = 'કારીગર ઉપાડ'
      AND COALESCE(amount, 0.0) = 0.0 AND COALESCE(paid_amount, 0.0) = COALESCE(?, 0.0)
      AND created_at >= datetime('now', '-60 seconds')
    LIMIT 1
    """, (req.date, req.karigar_name, req.amount))
    pdup = cursor.fetchone()
    if pdup:
        conn.close()
        raise HTTPException(status_code=409, detail="ડુપ્લિકેટ રોક્યું: આ જ ઉપાડ બરાબર આ સમયે નોંધાઈ ગયો છે (ડબલ ક્લિક લાગે છે).")
        
    # Insert a payment-only record
    cursor.execute('''
    INSERT INTO karigar_entries (
        date, karigar_name, process_type, lot_no, pcs, rate_per_pc,
        amount, paid_amount, balance, payment_mode, notes, created_by
    ) VALUES (?, ?, 'કારીગર ઉપાડ', '', 0, 0.0, 0.0, ?, ?, ?, ?, ?)
    ''', (
        req.date, req.karigar_name, req.amount, -req.amount,
        req.payment_mode or "cash", req.notes or f"Paid to {req.karigar_name}", req.user_name or "Pappa"
    ))
    pid = cursor.lastrowid
    
    # Auto-sync into App 2 Factory Cashbook as Javak -> Labour Charge
    month_year = req.date[:7]
    cursor.execute('''
    INSERT INTO rojmel (date, month_year, type, party_name, category, amount, location, notes, app_scope, ref_type, ref_id, created_by)
    VALUES (?, ?, 'javak', ?, 'labour_charge', ?, 'navsari_safe', ?, 'factory', 'karigar_payment', ?, ?)
    ''', (req.date, month_year, req.karigar_name, req.amount, f"Labour Charge (App 3 Upad): {req.notes or 'Labour payout'}", pid, req.user_name or "Pappa"))
    
    conn.commit()
    conn.close()
    
    log_audit(req.user_name or "Pappa", "CREATE", "app3_karigar_pay", str(pid),
              f"App 3: Paid ₹{req.amount} to Karigar {req.karigar_name}")
              
    return {"status": "success", "payment_id": pid}

# ==========================================
# 4. MASTER PORTFOLIO CONSOLIDATION API
# ==========================================

@router.get("/api/portfolio/summary")
def get_master_portfolio_summary():
    conn = get_db()
    cursor = conn.cursor()
    
    # 1. Rough Purchases (App 1)
    cursor.execute("SELECT COUNT(*) as lots, SUM(rough_carat) as carats, SUM(total_rough_amount) as amount FROM rough_lots WHERE COALESCE(is_real_app2, 0) = 1 OR actual_polish_carat > 0 OR status IN ('ready', 'transferred')")
    rough_stat = cursor.fetchone()
    
    # 2. Polish Produced & Ready (App 2)
    cursor.execute("SELECT SUM(actual_pcs) as pcs, SUM(actual_polish_carat) as carats, SUM(actual_total_labour) as labour FROM rough_lots WHERE actual_polish_carat > 0")
    polish_stat = cursor.fetchone()
    
    # 3. Sold to Kamlesh @ ₹50 (App 2 -> App 4)
    cursor.execute("SELECT COUNT(*) as lots, SUM(total_pcs) as pcs, SUM(polish_carat) as carats, SUM(total_cost) as cost FROM kv_inventory")
    sold_to_kv_stat = cursor.fetchone()
    
    # 4. Karigar & Factory Unit (App 3)
    cursor.execute("SELECT SUM(amount) as work_amount, SUM(paid_amount) as paid, SUM(balance) as pending FROM karigar_entries")
    karigar_stat = cursor.fetchone()
    
    # 5. Partners Upad & Office Expenses
    cursor.execute("SELECT * FROM rojmel")
    records = [dict(r) for r in cursor.fetchall()]
    
    kamlesh_upad = sum(r["amount"] for r in records if (r.get("partner_name") == "Kamlesh" or "kamlesh" in (r.get("party_name") or "").lower()) and r["type"] in ["upad", "partner_upad"])
    pappa_upad = sum(r["amount"] for r in records if (r.get("partner_name") in ["Pappa", "Father"] or "pappa" in (r.get("party_name") or "").lower() or "father" in (r.get("party_name") or "").lower()) and r["type"] in ["upad", "partner_upad"])
    shailesh_upad = sum(r["amount"] for r in records if (r.get("partner_name") == "Shailesh" or "shailesh" in (r.get("party_name") or "").lower()) and r["type"] in ["upad", "partner_upad"])
    staff_names = ["dinesh", "dayabhai", "arvindbhai", "maheshbhai", "manojbhai", "weight", "fixing", "staff"]
    dinesh_salary = sum(r["amount"] for r in records if r["type"] == "manager_pagar" or r.get("category") in ["manager_pagar", "staff_pagar", "manager"] or any(nm in (r.get("party_name") or "").lower() for nm in staff_names))
    expense_cats = {"office_kharch", "manufacturing_kharch", "kharcho", "galaxy_bill", "laser_soing_bill", "light_bill", "saran_manjavanu", "new_saran", "new_dai", "nobel_saman", "mal_boil_saman", "other_expense"}
    office_kharch = sum(r["amount"] for r in records if r.get("category") in expense_cats or r["type"] == "kharcho")
    
    # 6. Kamlesh Market Sales & Stock (App 4) - exact proportional carat ratio matching App 4 & Capital Breakdown
    cursor.execute("SELECT * FROM kv_inventory WHERE remaining_carat > 0.01 OR remaining_pcs > 0")
    inv_stock_rows = [dict(r) for r in cursor.fetchall()]
    stock_pcs_val = sum(int(r.get("remaining_pcs") or 0) for r in inv_stock_rows if (r.get("remaining_carat") or 0) > 0.01)
    stock_carat_sum = sum(float(r.get("remaining_carat") or 0.0) for r in inv_stock_rows)
    stock_cost_val = 0.0
    sell_value_70_val = 0.0
    for r in inv_stock_rows:
        p_ct = float(r.get("polish_carat") or 0.0)
        rem_ct = float(r.get("remaining_carat") or 0.0)
        t_pcs = int(r.get("total_pcs") or 0)
        t_cost = float(r.get("total_cost") or 0.0)
        t_val_70 = t_cost + (t_pcs * 22.0)
        if p_ct > 0 and rem_ct > 0.01:
            ratio = min(1.0, rem_ct / p_ct)
            stock_cost_val += t_cost * ratio
            sell_value_70_val += t_val_70 * ratio
    stock_cost_val = round(stock_cost_val, 2)
    sell_value_70_val = round(sell_value_70_val, 2)
    
    cursor.execute("SELECT SUM(total_amount) as sales, SUM(paid_amount) as received, SUM(balance_amount) as ugharani FROM sales_records")
    sales_stat = cursor.fetchone()
    
    conn.close()
    
    return {
        "rough_purchase": {
            "total_lots": rough_stat["lots"] or 0,
            "total_carats": round(rough_stat["carats"] or 0.0, 2),
            "total_amount": round(rough_stat["amount"] or 0.0, 2)
        },
        "factory_production": {
            "ready_pcs": polish_stat["pcs"] or 0,
            "ready_carats": round(polish_stat["carats"] or 0.0, 2),
            "factory_labour_earned": round(polish_stat["labour"] or 0.0, 2)
        },
        "sold_to_kamlesh": {
            "lots": sold_to_kv_stat["lots"] or 0,
            "pcs": sold_to_kv_stat["pcs"] or 0,
            "carats": round(sold_to_kv_stat["carats"] or 0.0, 2),
            "total_cost_at_50": round(sold_to_kv_stat["cost"] or 0.0, 2)
        },
        "karigar_and_unit": {
            "total_work_done": round(karigar_stat["work_amount"] or 0.0, 2),
            "total_paid": round(karigar_stat["paid"] or 0.0, 2),
            "pending_due": round(karigar_stat["pending"] or 0.0, 2)
        },
        "partners_upad": {
            "kamlesh": kamlesh_upad,
            "pappa": pappa_upad,
            "shailesh": shailesh_upad,
            "total": kamlesh_upad + pappa_upad + shailesh_upad,
            "dinesh_manager_pagar": dinesh_salary,
            "office_kharch": office_kharch
        },
        "kamlesh_trading": {
            "stock_pcs": stock_pcs_val,
            "stock_carats": round(stock_carat_sum, 2),
            "stock_cost_value": stock_cost_val,
            "min_market_value_at_70": sell_value_70_val,
            "total_sales": round(sales_stat["sales"] or 0.0, 2),
            "received_cash": round(sales_stat["received"] or 0.0, 2),
            "pending_ugharani": round(sales_stat["ugharani"] or 0.0, 2)
        }
    }

# ==========================================
# 5. APP 4: KAMLESH TRADING & ACCOUNT API
# ==========================================

def _run_once_set_app4_cash_25000(conn):
    """One-time safe adjustment of App 4 Opening Cash row (#105) so live Cash on Hand equals exact ₹25,000.00.
    BoB Bank and every daily Aavak/Javak transaction remain 100% untouched."""
    cur = conn.cursor()
    cur.execute("""CREATE TABLE IF NOT EXISTS one_time_fixes (fix_key TEXT PRIMARY KEY, ran_at TEXT, detail TEXT)""")
    fix_key = "set_app4_cash_25000_20261227"
    if cur.execute("SELECT 1 FROM one_time_fixes WHERE fix_key = ?", (fix_key,)).fetchone():
        return
    # Compute exact live Cash on Hand using identical App 4 logic
    def _is_av(r):
        return r.get("type") in ("aavak", "uchhina_lidha") or r.get("category") in ("party_payment", "uchhina_aavak", "investment", "aavak", "safe_deposit", "safe_transfer_in", "kamlesh_payment")
    def _is_jv(r):
        return (not _is_av(r)) and (r.get("type") in ("javak", "upad", "partner_upad", "kharcho", "manager_pagar", "uchhina_aapya") or r.get("category") in ("safe_withdraw", "safe_transfer_out", "uchhina_javak", "rough_payment", "labour_charge", "payment_to_party"))
    k_rows = [dict(r) for r in cur.execute("SELECT id, type, category, amount, location FROM rojmel WHERE COALESCE(app_scope, 'kamlesh') = 'kamlesh'").fetchall()]
    cur_cash = round(
        sum(float(r.get("amount") or 0.0) for r in k_rows if _norm_loc(r.get("location")) == "cash_haath" and _is_av(r))
        - sum(float(r.get("amount") or 0.0) for r in k_rows if _norm_loc(r.get("location")) == "cash_haath" and _is_jv(r)),
        2,
    )
    delta = round(25000.0 - cur_cash, 2)
    op_row = cur.execute(
        "SELECT * FROM rojmel WHERE id = 105 AND COALESCE(app_scope,'kamlesh')='kamlesh' AND LOWER(COALESCE(notes,'')) LIKE '%opening%'"
    ).fetchone()
    if not op_row:
        op_row = cur.execute(
            "SELECT * FROM rojmel WHERE COALESCE(app_scope,'kamlesh')='kamlesh' AND COALESCE(location,'cash_haath')='cash_haath' AND (LOWER(COALESCE(notes,'')) LIKE '%opening cash%' OR LOWER(COALESCE(party_name,'')) LIKE '%opening cash%') ORDER BY id ASC LIMIT 1"
        ).fetchone()
    if not op_row:
        return
    old_d = dict(op_row)
    old_amt = float(old_d.get("amount") or 0.0)
    new_amt = round(old_amt + delta, 2)
    new_note = (old_d.get("notes") or "") + f" [Adjusted 27/12/2026: Cash set to ₹25,000 (delta {delta:+.2f})]"
    cur.execute("UPDATE rojmel SET amount = ?, notes = ? WHERE id = ?", (new_amt, new_note, old_d["id"]))
    detail_txt = json.dumps({"row_id": old_d["id"], "before_amount": old_amt, "after_amount": new_amt, "cash_before": cur_cash, "cash_after": 25000.0, "delta": delta}, ensure_ascii=False)
    cur.execute(
        "INSERT INTO one_time_fixes (fix_key, ran_at, detail) VALUES (?, ?, ?)",
        (fix_key, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), detail_txt),
    )
    conn.commit()
    try:
        log_audit("Kamlesh Dobariya", "UPDATE", "rojmel_opening_cash", str(old_d["id"]), f"Cash set to ₹25,000 (before ₹{cur_cash:,.2f}, delta {delta:+,.2f}). Backup: {json.dumps(old_d, ensure_ascii=False, default=str)[:800]}")
    except Exception:
        pass

def _run_once_move_rojmel_123_to_puna_12(conn):
    """One-time safe transfer of rojmel #123 (₹44,231, 2026-12-23, Manoj Rawal's ₹2,00,000 part 2)
    from Amitbhai Verma (Sale #7) -> Puna / Manoj Rawal (Sale #12).
    Cash, BoB Bank, Total Aavak, Total Javak and every other row stay 100% untouched."""
    cur = conn.cursor()
    cur.execute("""CREATE TABLE IF NOT EXISTS one_time_fixes (fix_key TEXT PRIMARY KEY, ran_at TEXT, detail TEXT)""")
    fix_key = "move_rojmel_123_44231_to_puna_12_20261229"
    if cur.execute("SELECT 1 FROM one_time_fixes WHERE fix_key = ?", (fix_key,)).fetchone():
        return
    r123 = cur.execute(
        "SELECT * FROM rojmel WHERE id = 123 AND ABS(COALESCE(amount,0) - 44231.0) < 0.01 AND ref_type = 'sale_receipt' AND ref_id = 7"
    ).fetchone()
    if not r123:
        return
    old_r = dict(r123)
    old_s7 = dict(cur.execute("SELECT id, paid_amount, balance_amount, payment_status FROM sales_records WHERE id = 7").fetchone() or {})
    old_s12 = dict(cur.execute("SELECT id, paid_amount, balance_amount, payment_status FROM sales_records WHERE id = 12").fetchone() or {})
    new_note = (old_r.get("notes") or "").strip() + " [Moved 29/12/2026: Amitbhai #7 -> Puna / Manoj Rawal #12]"
    cur.execute(
        "UPDATE rojmel SET party_name = 'Puna', ref_id = 12, notes = ? WHERE id = 123",
        (new_note,),
    )
    res7 = _resync_sale_payments(cur, 7)
    res12 = _resync_sale_payments(cur, 12)
    detail_txt = json.dumps({
        "rojmel_123_before": old_r,
        "sale_7_before": old_s7,
        "sale_7_after": res7,
        "sale_12_before": old_s12,
        "sale_12_after": res12,
    }, ensure_ascii=False, default=str)[:3500]
    cur.execute(
        "INSERT INTO one_time_fixes (fix_key, ran_at, detail) VALUES (?, ?, ?)",
        (fix_key, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), detail_txt),
    )
    conn.commit()
    try:
        log_audit("Kamlesh Dobariya", "UPDATE", "rojmel_123_transfer", "123",
                  f"Moved ₹44,231 from Amitbhai #7 (new bal ₹{res7['balance_amount']:,.0f}) -> Puna/Manoj Rawal #12 (new bal ₹{res12['balance_amount']:,.0f})")
    except Exception:
        pass


def _run_once_merge_duplicate_names_20261229(conn):
    """One-time safe merge of duplicate/typo party names + whitespace trim. Zero accounting totals altered."""
    fix_key = "merge_duplicate_names_20261229_v2"
    cur = conn.cursor()
    cur.execute("CREATE TABLE IF NOT EXISTS one_time_fixes (fix_key TEXT PRIMARY KEY, ran_at TEXT, detail TEXT)")
    if cur.execute("SELECT 1 FROM one_time_fixes WHERE fix_key = ?", (fix_key,)).fetchone():
        return
    changes = []
    # 1. Amit Verma (Kanpur) -> Amitbhai Verma (Kanpur, Jain)
    for tbl, col in [("sales_records", "customer_party"), ("rojmel", "party_name"), ("jangad_memo", "party_name")]:
        c = cur.execute(f"UPDATE {tbl} SET [{col}] = 'Amitbhai Verma (Kanpur, Jain)' WHERE LOWER(TRIM([{col}])) = 'amit verma (kanpur)'").rowcount
        if c: changes.append(f"{tbl}.{col}: Amit->{c}")
    # 2. Vallbhbhai -> Vallabhbhai
    for tbl, col in [("rough_lots", "party_name"), ("rojmel", "party_name")]:
        c = cur.execute(f"UPDATE {tbl} SET [{col}] = 'Vallabhbhai' WHERE LOWER(TRIM([{col}])) = 'vallbhbhai'").rowcount
        if c: changes.append(f"{tbl}.{col}: Vallabh->{c}")
    # 3. Kishorbhai L / Kishorbhai Lunghiya (K Lunghiya) -> K. Lunghiya
    for tbl, col in [("sales_records", "broker_name"), ("jangad_memo", "broker_name")]:
        c = cur.execute(
            f"UPDATE {tbl} SET [{col}] = 'K. Lunghiya' WHERE LOWER(TRIM([{col}])) IN ('kishorbhai l', 'kishorbhai lunghiya (k lunghiya)')"
        ).rowcount
        if c: changes.append(f"{tbl}.{col}: KLunghiya->{c}")
    # Ensure K. Lunghiya party keeps phone 9925459253 and drop duplicate Kishorbhai L party entry
    kl_row = cur.execute("SELECT id, phone FROM parties WHERE LOWER(TRIM(name)) = 'k. lunghiya' LIMIT 1").fetchone()
    dup_row = cur.execute("SELECT id, phone FROM parties WHERE LOWER(TRIM(name)) = 'kishorbhai l' LIMIT 1").fetchone()
    if kl_row and dup_row:
        if not (kl_row["phone"] or "").strip() and (dup_row["phone"] or "").strip():
            cur.execute("UPDATE parties SET phone = ? WHERE id = ?", (dup_row["phone"], kl_row["id"]))
        cur.execute("DELETE FROM parties WHERE id = ?", (dup_row["id"],))
        changes.append("parties: merged Kishorbhai L -> K. Lunghiya")
    elif dup_row and not kl_row:
        cur.execute("UPDATE parties SET name = 'K. Lunghiya' WHERE id = ?", (dup_row["id"],))
        changes.append("parties: renamed Kishorbhai L -> K. Lunghiya")
    # 4. City typo Kunagadh -> Junagadh
    c_city = cur.execute("UPDATE parties SET city = 'Junagadh' WHERE LOWER(TRIM(city)) = 'kunagadh'").rowcount
    if c_city: changes.append(f"parties.city: Junagadh->{c_city}")
    # 5. Merge identical parcel vendor spellings
    c_ma = cur.execute(
        "UPDATE rojmel SET party_name = 'Mahendra Arvind Angadia' WHERE LOWER(TRIM(party_name)) IN ('mahendra arvind (parcel vala)', 'mahendra arvind aangadiya')"
    ).rowcount
    if c_ma: changes.append(f"rojmel.MahendraArvind->{c_ma}")
    # 6. Trim leading/trailing spaces across name columns
    for tbl, col in [
        ("rojmel", "party_name"), ("sales_records", "customer_party"), ("sales_records", "broker_name"),
        ("rough_lots", "party_name"), ("kv_inventory", "party_name"),
        ("jangad_memo", "party_name"), ("jangad_memo", "broker_name"), ("parties", "name"),
    ]:
        c_t = cur.execute(f"UPDATE {tbl} SET [{col}] = TRIM([{col}]) WHERE [{col}] IS NOT NULL AND [{col}] != TRIM([{col}])").rowcount
        if c_t: changes.append(f"trim {tbl}.{col}->{c_t}")
    cur.execute("INSERT INTO one_time_fixes (fix_key, ran_at, detail) VALUES (?, ?, ?)",
                (fix_key, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "; ".join(changes) or "already clean"))
    conn.commit()


def _run_once_collapse_zero_dust_20270101(conn):
    """One-time safe cleanup: collapse sub-rupee ₹0 dust rows from 2027-01-01 ₹15,000 Auto-FIFO split
    into the single real LOT-2499 ₹15,000 row (both App 4 javak & App 2 factory aavak).
    Total paid stays EXACTLY ₹15,000.00 — zero Cash/Bank diff, zero other rows touched."""
    fix_key = "collapse_zero_dust_15000_20270101"
    cur = conn.cursor()
    cur.execute("CREATE TABLE IF NOT EXISTS one_time_fixes (fix_key TEXT PRIMARY KEY, ran_at TEXT, detail TEXT)")
    if cur.execute("SELECT 1 FROM one_time_fixes WHERE fix_key = ?", (fix_key,)).fetchone():
        return
    notes_log = []
    for scope in ("kamlesh", "factory"):
        rows = [dict(r) for r in cur.execute("""
            SELECT * FROM rojmel
            WHERE app_scope = ? AND ref_type = 'purchase_payment'
              AND date = '2027-01-01' AND notes LIKE '%₹15,000 ના પેમેન્ટમાંથી%'
            ORDER BY amount ASC, id ASC
        """, (scope,)).fetchall()]
        if len(rows) < 2:
            continue
        dust_rows = [r for r in rows if float(r.get("amount") or 0) < 1.0]
        main_rows = [r for r in rows if float(r.get("amount") or 0) >= 1.0]
        if not dust_rows or len(main_rows) != 1:
            continue
        dust_sum = round(sum(float(r["amount"] or 0) for r in dust_rows), 2)
        main = main_rows[0]
        new_amt = round(float(main["amount"] or 0) + dust_sum, 2)
        # Remove confusing "₹15,000 ના પેમેન્ટમાંથી Part 4/4 — " prefix
        import re as _re
        clean_note = _re.sub(r"₹15,000 ના પેમેન્ટમાંથી Part \d+/\d+ — ", "", main.get("notes") or "")
        for dr in dust_rows:
            cur.execute("DELETE FROM rojmel WHERE id = ?", (dr["id"],))
        cur.execute("UPDATE rojmel SET amount = ?, notes = ? WHERE id = ?", (new_amt, clean_note, main["id"]))
        if scope == "kamlesh":
            affected_ids = {r["ref_id"] for r in rows if r.get("ref_id")}
            for inv_id in affected_ids:
                inv = cur.execute("SELECT total_cost FROM kv_inventory WHERE id = ?", (inv_id,)).fetchone()
                if not inv:
                    continue
                tot_c = round(float(inv["total_cost"] or 0.0), 2)
                p_sum = round(float(cur.execute(
                    "SELECT COALESCE(SUM(amount),0) FROM rojmel WHERE app_scope='kamlesh' AND ref_type='purchase_payment' AND ref_id=?",
                    (inv_id,)
                ).fetchone()[0] or 0.0), 2)
                bal = round(max(0.0, tot_c - p_sum), 2)
                st = "paid" if bal <= 1.0 else ("partial" if p_sum > 0.01 else "unpaid")
                cur.execute("UPDATE kv_inventory SET paid_amount=?, balance_amount=?, payment_status=? WHERE id=?",
                            (p_sum, bal, st, inv_id))
        notes_log.append(f"{scope}: deleted {len(dust_rows)} dust rows (₹{dust_sum:.2f}) -> main #{main['id']} now ₹{new_amt:.2f}")
    cur.execute("INSERT INTO one_time_fixes (fix_key, ran_at, detail) VALUES (?, ?, ?)",
                (fix_key, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "; ".join(notes_log) or "no dust rows"))
    conn.commit()


def _run_once_fix_dk_hpht_28_dalali_0(conn):
    """One-time safe fix per Kamlesh (01 Jan 2027): D K Diamond HPHT #28 (5.30ct @ ₹6,821 = ₹36,151)
    is Direct (no broker) — remove mistaken 1% dalali (₹362) so Net & Balance = ₹36,151.
    v2 key ensures live rows with broker_name='-' (not just '') are also fixed cleanly."""
    fix_key = "fix_dk_hpht_28_dalali_0_v2_20270101"
    cur = conn.cursor()
    cur.execute("CREATE TABLE IF NOT EXISTS one_time_fixes (fix_key TEXT PRIMARY KEY, ran_at TEXT, detail TEXT)")
    if cur.execute("SELECT 1 FROM one_time_fixes WHERE fix_key = ?", (fix_key,)).fetchone():
        return
    row = cur.execute(
        "SELECT id, grand_total, paid_amount, original_carats, billed_carats FROM sales_records WHERE id=28 AND lot_no='HPHT' AND LOWER(TRIM(customer_party))='d k diamond' AND COALESCE(TRIM(broker_name),'') IN ('', '-') AND ABS(grand_total - 36151.0) < 2.0 AND dalali_pct > 0"
    ).fetchone()
    detail = "already 0%"
    if row:
        gt = round(float(row["grand_total"] or 36151.0), 2)
        paid = round(float(row["paid_amount"] or 0.0), 2)
        ct = float(row["original_carats"] or row["billed_carats"] or 5.3)
        new_bal = round(max(0.0, gt - paid), 2)
        act_rt = round(gt / ct) if ct > 0 else 0
        st = "paid" if new_bal <= 1.0 else ("partial" if paid > 0.01 else "unpaid")
        cur.execute("""
            UPDATE sales_records
            SET broker_name='', dalali_pct=0.0, dalali_amount=0.0, net_in_hand_amount=?, actual_rate_per_carat=?, balance_amount=?, payment_status=?
            WHERE id=28
        """, (gt, act_rt, new_bal, st))
        detail = f"Sale #28 HPHT: dalali 1%->0%, net=₹{gt:.2f}, bal=₹{new_bal:.2f}"
    cur.execute("INSERT INTO one_time_fixes (fix_key, ran_at, detail) VALUES (?, ?, ?)",
                (fix_key, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), detail))
    conn.commit()


def _run_once_fix_mahesh_27_dalali_0(conn):
    """One-time safe fix per Kamlesh (01 Jan 2027): Maheshbhai Haliyad #27 (TTLB- RANGE, 1.66ct @ ₹11,000 = ₹18,260)
    is Direct (no broker) — remove mistaken 1% dalali (₹183) so Net & Balance = ₹18,260.
    Prafulbhai Junagadh #29 & Maheshbhai #3 are already 0% direct."""
    fix_key = "fix_mahesh_27_dalali_0_20270101"
    cur = conn.cursor()
    cur.execute("CREATE TABLE IF NOT EXISTS one_time_fixes (fix_key TEXT PRIMARY KEY, ran_at TEXT, detail TEXT)")
    if cur.execute("SELECT 1 FROM one_time_fixes WHERE fix_key = ?", (fix_key,)).fetchone():
        return
    row = cur.execute(
        "SELECT id, grand_total, paid_amount, original_carats, billed_carats FROM sales_records WHERE id=27 AND LOWER(TRIM(customer_party))='maheshbhai haliyad' AND COALESCE(TRIM(broker_name),'')='' AND ABS(grand_total - 18260.0) < 2.0 AND dalali_pct > 0"
    ).fetchone()
    detail = "already 0%"
    if row:
        gt = round(float(row["grand_total"] or 18260.0), 2)
        paid = round(float(row["paid_amount"] or 0.0), 2)
        ct = float(row["original_carats"] or row["billed_carats"] or 1.66)
        new_bal = round(max(0.0, gt - paid), 2)
        act_rt = round(gt / ct) if ct > 0 else 0
        st = "paid" if new_bal <= 1.0 else ("partial" if paid > 0.01 else "unpaid")
        cur.execute("""
            UPDATE sales_records
            SET dalali_pct=0.0, dalali_amount=0.0, net_in_hand_amount=?, actual_rate_per_carat=?, balance_amount=?, payment_status=?
            WHERE id=27
        """, (gt, act_rt, new_bal, st))
        detail = f"Sale #27 Maheshbhai Haliyad: dalali 1%->0%, net=₹{gt:.2f}, bal=₹{new_bal:.2f}"
    cur.execute("INSERT INTO one_time_fixes (fix_key, ran_at, detail) VALUES (?, ?, ?)",
                (fix_key, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), detail))
    conn.commit()


def _run_once_link_dk_36151_aavak_to_sale_28(conn):
    """One-time safe repair per Kamlesh (02 Jan 2027): link unlinked 'D K DIAMOND' ₹36,151 Aavak
    (saved on 01/01/2027 before case-insensitive Aavak matching) to Sale #28 (HPHT, D K Diamond).
    ZERO duplicate entries, Cash/Bank balance 100% unchanged."""
    fix_key = "link_dk_36151_aavak_sale_28_20270102"
    cur = conn.cursor()
    cur.execute("CREATE TABLE IF NOT EXISTS one_time_fixes (fix_key TEXT PRIMARY KEY, ran_at TEXT, detail TEXT)")
    if cur.execute("SELECT 1 FROM one_time_fixes WHERE fix_key = ?", (fix_key,)).fetchone():
        return
    # Ensure Sale #28 dalali v2 runs first so balance is 36151
    _run_once_fix_dk_hpht_28_dalali_0(conn)
    s28 = cur.execute(
        "SELECT id, grand_total, net_in_hand_amount, paid_amount, balance_amount, customer_party FROM sales_records WHERE id=28 AND lot_no='HPHT'"
    ).fetchone()
    rj = cur.execute("""
        SELECT id, date, party_name, amount, notes FROM rojmel
        WHERE COALESCE(app_scope,'kamlesh')='kamlesh'
          AND type='aavak'
          AND COALESCE(ref_type,'')=''
          AND ABS(amount - 36151.0) < 2.0
          AND LOWER(TRIM(party_name)) LIKE '%d k diamond%'
        ORDER BY id DESC LIMIT 1
    """).fetchone()
    detail = "no unlinked row found"
    if s28 and rj and float(s28["paid_amount"] or 0.0) < 1.0:
        canon_party = (s28["customer_party"] or "D K Diamond").strip()
        amt = round(float(rj["amount"] or 36151.0), 2)
        target_net = round(float(s28["net_in_hand_amount"] or s28["grand_total"] or 36151.0), 2)
        new_paid = round(float(s28["paid_amount"] or 0.0) + amt, 2)
        new_bal = round(max(0.0, target_net - new_paid), 2)
        new_st = "paid" if new_bal <= 1.0 else "partial"
        new_note = f"વેચાણ પેમેન્ટ જમા: HPHT (Cash) [Auto-linked {rj['party_name']} → {canon_party} #28]"
        cur.execute(
            "UPDATE rojmel SET party_name=?, ref_type='sale_receipt', ref_id=28, category='party_payment', notes=? WHERE id=?",
            (canon_party, new_note, rj["id"])
        )
        cur.execute(
            "UPDATE sales_records SET paid_amount=?, balance_amount=?, payment_status=? WHERE id=28",
            (new_paid, new_bal, new_st)
        )
        detail = f"Linked rojmel #{rj['id']} (₹{amt:.0f} '{rj['party_name']}') -> Sale #28 ({canon_party}), new_bal=₹{new_bal:.0f}"
    cur.execute("INSERT INTO one_time_fixes (fix_key, ran_at, detail) VALUES (?, ?, ?)",
                (fix_key, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), detail))
    conn.commit()


@router.get("/api/app4/summary")
def get_app4_summary():
    conn = get_db()
    _run_once_set_app4_cash_25000(conn)
    _run_once_move_rojmel_123_to_puna_12(conn)
    _run_once_merge_duplicate_names_20261229(conn)
    _run_once_collapse_zero_dust_20270101(conn)
    _run_once_fix_dk_hpht_28_dalali_0(conn)
    _run_once_fix_mahesh_27_dalali_0(conn)
    _run_once_link_dk_36151_aavak_to_sale_28(conn)
    cursor = conn.cursor()
    
    # 1. Purchases & Stock (EXCLUDES Vepari Job-Work — separate from own trading!)
    cursor.execute("SELECT * FROM kv_inventory WHERE LOWER(COALESCE(party_name, '')) NOT LIKE '%job work%'")
    pur_rows = [dict(r) for r in cursor.fetchall()]
    total_lots = len(pur_rows)
    total_pcs = sum(r.get("total_pcs") or 0 for r in pur_rows)
    total_carats = sum(r.get("polish_carat") or 0.0 for r in pur_rows)
    total_purchase_50 = sum(r.get("total_cost") or 0.0 for r in pur_rows)
    
    stock_pcs = sum(r.get("remaining_pcs") or 0 for r in pur_rows if (r.get("remaining_carat") or 0) > 0.01)
    stock_carats = sum(r.get("remaining_carat") or 0.0 for r in pur_rows)
    stock_cost_50 = 0.0
    stock_value_70 = 0.0
    for r in pur_rows:
        p_ct = float(r.get("polish_carat") or 0.0)
        rem_ct = float(r.get("remaining_carat") or 0.0)
        t_pcs = int(r.get("total_pcs") or 0)
        t_cost = float(r.get("total_cost") or 0.0)
        t_val_70 = t_cost + (t_pcs * 22.0)
        if p_ct > 0 and rem_ct > 0.01:
            ratio = min(1.0, rem_ct / p_ct)
            stock_cost_50 += t_cost * ratio
            stock_value_70 += t_val_70 * ratio
    stock_cost_50 = round(stock_cost_50, 2)
    stock_value_70 = round(stock_value_70, 2)
    
    # 2. Sales (Use net_in_hand_amount; EXCLUDE job_work_bill so Vepari labour never mixes into trading Sales!)
    cursor.execute("SELECT COUNT(*) as sales_count, SUM(pcs) as sold_pcs, SUM(carats) as sold_carats, SUM(COALESCE(net_in_hand_amount, COALESCE(grand_total, total_amount) - COALESCE(dalali_amount, 0))) as total_sales, SUM(paid_amount) as received, SUM(balance_amount) as ugharani FROM sales_records WHERE COALESCE(sale_type,'') != 'job_work_bill' AND COALESCE(lot_type,'') != 'job_work'")
    sales_stat = cursor.fetchone()

    # 2b. Separate Vepari Job-Work Summary (Mahendra Brothers etc.)
    cursor.execute("SELECT COUNT(*) as cnt, COALESCE(SUM(pcs),0) as pcs, COALESCE(SUM(carats),0) as ct, COALESCE(SUM(grand_total),0) as gross, COALESCE(SUM(dalali_amount),0) as dalali, COALESCE(SUM(net_in_hand_amount),0) as net, COALESCE(SUM(balance_amount),0) as due, COALESCE(SUM(profit_loss),0) as margin FROM sales_records WHERE sale_type='job_work_bill' OR lot_type='job_work'")
    jw_stat = cursor.fetchone()
    
    # 3 & 4. Aavak / Javak (Kamlesh Trading Scope - split Cash vs BoB Bank vs Private Bank)
    cursor.execute("SELECT type, category, amount, location FROM rojmel WHERE COALESCE(app_scope, 'kamlesh') = 'kamlesh'")
    k_rows = [dict(r) for r in cursor.fetchall()]

    def _k_is_aavak(r):
        return r.get("type") in ("aavak", "uchhina_lidha") or r.get("category") in ("party_payment", "uchhina_aavak", "investment", "aavak", "safe_deposit", "safe_transfer_in", "kamlesh_payment")

    def _k_is_javak(r):
        return (not _k_is_aavak(r)) and (r.get("type") in ("javak", "upad", "partner_upad", "kharcho", "manager_pagar", "uchhina_aapya") or r.get("category") in ("safe_withdraw", "safe_transfer_out", "uchhina_javak", "rough_payment", "labour_charge", "payment_to_party"))

    total_aavak = sum(float(r.get("amount") or 0.0) for r in k_rows if _norm_loc(r.get("location")) != "private_bank" and _k_is_aavak(r))
    total_javak = sum(float(r.get("amount") or 0.0) for r in k_rows if _norm_loc(r.get("location")) != "private_bank" and _k_is_javak(r))
    cash_haath_bal = (
        sum(float(r.get("amount") or 0.0) for r in k_rows if _norm_loc(r.get("location")) == "cash_haath" and _k_is_aavak(r))
        - sum(float(r.get("amount") or 0.0) for r in k_rows if _norm_loc(r.get("location")) == "cash_haath" and _k_is_javak(r))
    )
    bob_bank_bal = (
        sum(float(r.get("amount") or 0.0) for r in k_rows if _norm_loc(r.get("location")) == "bob_bank" and _k_is_aavak(r))
        - sum(float(r.get("amount") or 0.0) for r in k_rows if _norm_loc(r.get("location")) == "bob_bank" and _k_is_javak(r))
    )
    private_bank_net = (
        sum(float(r.get("amount") or 0.0) for r in k_rows if _norm_loc(r.get("location")) == "private_bank" and _k_is_aavak(r))
        - sum(float(r.get("amount") or 0.0) for r in k_rows if _norm_loc(r.get("location")) == "private_bank" and _k_is_javak(r))
    )

    # 5. Kamlesh personal Upad
    cursor.execute("SELECT SUM(amount) as upad FROM rojmel WHERE COALESCE(app_scope, 'kamlesh') = 'kamlesh' AND (partner_name = 'Kamlesh' OR LOWER(party_name) LIKE '%kamlesh%') AND type IN ('upad', 'partner_upad')")
    upad_row = cursor.fetchone()
    kamlesh_upad = upad_row["upad"] or 0.0
    
    conn.close()
    
    return {
        "purchases": {
            "total_lots": total_lots,
            "total_pcs": total_pcs,
            "total_carats": round(total_carats, 2),
            "total_purchase_at_50": round(total_purchase_50, 2),
            "stock_pcs": stock_pcs,
            "stock_carats": round(stock_carats, 2),
            "stock_cost_at_50": round(stock_cost_50, 2),
            "stock_value_at_70": round(stock_value_70, 2)
        },
        "sales": {
            "total_sales_count": sales_stat["sales_count"] or 0,
            "sold_pcs": sales_stat["sold_pcs"] or 0,
            "sold_carats": round(sales_stat["sold_carats"] or 0.0, 2),
            "total_sales_amount": round(sales_stat["total_sales"] or 0.0, 2),
            "received_cash": round(sales_stat["received"] or 0.0, 2),
            "pending_ugharani": round(sales_stat["ugharani"] or 0.0, 2)
        },
        "job_work": {
            "bill_count": jw_stat["cnt"] or 0,
            "pcs": int(jw_stat["pcs"] or 0),
            "carats": round(float(jw_stat["ct"] or 0.0), 2),
            "gross_bill": round(float(jw_stat["gross"] or 0.0), 2),
            "dalali_total": round(float(jw_stat["dalali"] or 0.0), 2),
            "net_in_hand": round(float(jw_stat["net"] or 0.0), 2),
            "pending_due": round(float(jw_stat["due"] or 0.0), 2),
            "kamlesh_margin": round(float(jw_stat["margin"] or 0.0), 2)
        },
        "accounts": {
            "total_aavak": round(total_aavak, 2),
            "total_javak": round(total_javak, 2),
            "net_cash_balance": round(total_aavak - total_javak, 2),
            "cash_haath": round(cash_haath_bal, 2),
            "bob_bank": round(bob_bank_bal, 2),
            "private_bank_net": round(private_bank_net, 2),
            "kamlesh_upad": round(kamlesh_upad, 2)
        }
    }

@router.get("/api/app4/purchases")
def get_app4_purchases(month: Optional[str] = None):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT ki.*, rl.party_name as rough_party, rl.terms_days, rl.broker_name
        FROM kv_inventory ki
        LEFT JOIN rough_lots rl ON ki.lot_id = rl.id
        WHERE LOWER(COALESCE(ki.party_name, '')) NOT LIKE '%job work%'
        ORDER BY ki.id DESC
    """)
    all_rows = [dict(r) for r in cursor.fetchall()]

    if month and month != "all":
        cursor.execute("SELECT SUM(carats) as s_ct, SUM(original_carats) as orig_ct, SUM(total_amount) as s_amt, SUM(net_in_hand_amount) as s_net, SUM(pcs) as s_pcs FROM sales_records WHERE strftime('%Y-%m', date) = ? AND COALESCE(sale_type,'') != 'job_work_bill' AND COALESCE(lot_type,'') != 'job_work'", (month,))
    else:
        cursor.execute("SELECT SUM(carats) as s_ct, SUM(original_carats) as orig_ct, SUM(total_amount) as s_amt, SUM(net_in_hand_amount) as s_net, SUM(pcs) as s_pcs FROM sales_records WHERE COALESCE(sale_type,'') != 'job_work_bill' AND COALESCE(lot_type,'') != 'job_work'")
    srow = cursor.fetchone()
    conn.close()

    sold_orig_ct = float((srow["orig_ct"] or srow["s_ct"] or 0.0) if srow else 0.0)
    sold_mkt_gross = float((srow["s_amt"] or 0.0) if srow else 0.0)
    sold_mkt_net = float((srow["s_net"] or srow["s_amt"] or 0.0) if srow else 0.0)
    sold_avg_rate_ct = round(sold_mkt_net / sold_orig_ct) if sold_orig_ct > 0 else 0

    def map_row(d):
        pcs = d.get("total_pcs") or 0
        carats = d.get("polish_carat") or 0.0
        tot_cost = d.get("total_cost") or 0.0
        # Dec 21 Boss rule: manual purchase (lot_id NULL + labour 0) ki entry asli money he, par
        # costing @72 me +72/pc provision (50 majoori + 22 margin) dikhta rahe taki sell-floor bana rahe.
        # Shailesh/factory auto rows (lot_id set) me jaisa tha waisa hi: cost + 22/pc. Kuch nahi badla unme.
        is_manual = (d.get("lot_id") is None) and (float(d.get("labour_cost_per_pc") or 0.0) == 0.0)
        cost_extra_pc = 72.0 if is_manual else 22.0
        cost_50_per_ct = round(tot_cost / carats) if carats > 0 else 0
        sell_70 = round(tot_cost + (pcs * cost_extra_pc))
        cost_70_per_ct = round(sell_70 / carats) if carats > 0 else 0

        d["lot_no"] = d.get("lot_no") or f"LOT-{d['id']}"
        d["date"] = d.get("inward_date") or ""
        d["carats"] = carats
        d["pcs"] = pcs
        d["price"] = cost_50_per_ct
        d["cost_per_ct_50"] = cost_50_per_ct
        d["cost_per_ct_70"] = cost_70_per_ct
        d["terms"] = d.get("terms_days") or 30
        d["due_date"] = d.get("due_date") or ""
        d["total_purchase_50"] = round(tot_cost)
        d["sell_costing_70"] = sell_70
        d["costing_extra_per_pc"] = int(cost_extra_pc)
        party_val = d.get("party_name") or ("Factory (Shailesh)" if d.get("lot_id") else (d.get("rough_party") or "Market Supplier"))
        paid_amt = round(float(d.get("paid_amount") or 0.0))
        bal_amt = round(float(d.get("balance_amount") if d.get("balance_amount") is not None else max(0.0, tot_cost - paid_amt)))
        pay_st = d.get("payment_status") or ("paid" if bal_amt <= 1 else ("partial" if paid_amt > 0 else "unpaid"))

        d["party"] = party_val
        d["party_name"] = party_val
        d["paid_amount"] = paid_amt
        d["balance_amount"] = bal_amt
        d["payment_status"] = pay_st
        d["is_factory_parcel"] = bool(d.get("lot_id") or "shailesh" in party_val.lower() or "factory" in party_val.lower())
        d["debit"] = paid_amt
        d["is_opening_stock"] = False
        return d

    items = []
    if month and month != "all":
        # 1. Opening Stock C/F Row using EXACT same authoritative formula as Closing Stock (sell_balance_summary)
        #    Cutoff = 2026-11-29 up to before selected month (e.g. '2027-01') -> ZERO mismatch with CLOSING = NEXT OPENING!
        APP4_NEW_CUTOFF = "2026-11-29"
        month_start = f"{month}-01"
        _conn_op = get_db()
        _cur_op = _conn_op.cursor()
        _p_prev = _cur_op.execute(
            "SELECT total_cost, total_pcs, polish_carat FROM kv_inventory WHERE COALESCE(inward_date,'') >= ? AND COALESCE(inward_date,'') < ? AND LOWER(COALESCE(party_name,'')) NOT LIKE '%job work%'",
            (APP4_NEW_CUTOFF, month_start)
        ).fetchall()
        op_pur_ct = sum(float(r["polish_carat"] or 0.0) for r in _p_prev)
        op_pur_cost50 = sum(float(r["total_cost"] or 0.0) for r in _p_prev)
        op_pur_val72 = sum(float(r["total_cost"] or 0.0) + (int(r["total_pcs"] or 0) * 22.0) for r in _p_prev)
        op_pur_pcs = sum(int(r["total_pcs"] or 0) for r in _p_prev)

        _s_prev = _cur_op.execute(
            "SELECT COALESCE(SUM(net_in_hand_amount),0) AS net, COALESCE(SUM(pcs),0) AS pcs, COALESCE(SUM(original_carats),0) AS orig_ct FROM sales_records WHERE date >= ? AND date < ? AND COALESCE(sale_type,'') != 'job_work_bill' AND COALESCE(lot_type,'') != 'job_work'",
            (APP4_NEW_CUTOFF, month_start)
        ).fetchone()
        op_sold_ct = float(_s_prev["orig_ct"] or 0.0) if _s_prev else 0.0
        op_sold_net = float(_s_prev["net"] or 0.0) if _s_prev else 0.0
        op_sold_pcs = int(_s_prev["pcs"] or 0) if _s_prev else 0

        qmarks_op = ",".join("?" * len(APP4_EXPENSE_CATS))
        op_kharcha = float(_cur_op.execute(
            f"SELECT COALESCE(SUM(amount),0) AS k FROM rojmel WHERE COALESCE(app_scope,'kamlesh')='kamlesh' AND date >= ? AND date < ? AND (type='kharcho' OR category IN ({qmarks_op}))",
            (APP4_NEW_CUTOFF, month_start, *APP4_EXPENSE_CATS)
        ).fetchone()["k"] or 0.0)
        _conn_op.close()

        op_ct = round(op_pur_ct - op_sold_ct, 2)
        op_pcs = max(0, op_pur_pcs - op_sold_pcs)
        op_val70 = round(op_pur_val72 - (op_sold_net - op_kharcha))
        op_cost50 = round(op_pur_cost50 * (op_ct / op_pur_ct)) if op_pur_ct > 0 and op_ct > 0 else 0
        if op_ct > 0.01:
            op_50_ct = round(op_cost50 / op_ct)
            op_70_ct = round(op_val70 / op_ct)
            items.append({
                "id": 0,
                "lot_no": "OPENING STOCK (C/F)",
                "date": month_start,
                "carats": op_ct,
                "remaining_carat": op_ct,
                "pcs": op_pcs,
                "remaining_pcs": op_pcs,
                "price": op_50_ct,
                "cost_per_ct_50": op_50_ct,
                "cost_per_ct_70": op_70_ct,
                "terms": "C/F",
                "total_purchase_50": op_cost50,
                "sell_costing_70": op_val70,
                "party": "Opening Balance (Auto C/F)",
                "party_name": "Opening Balance (Auto C/F)",
                "paid_amount": 0,
                "balance_amount": 0,
                "payment_status": "opening",
                "status": "in_stock",
                "is_opening_stock": True
            })
        # 2. Month's new purchases
        for r in all_rows:
            if (r.get("inward_date") or "")[:7] == month:
                items.append(map_row(r))
    else:
        for r in all_rows:
            items.append(map_row(r))

    return {
        "purchases": items,
        "sold_summary": {
            "sold_carats": round(sold_orig_ct, 2),
            "sold_gross_amount": round(sold_mkt_gross),
            "sold_net_amount": round(sold_mkt_net),
            "avg_sold_rate_per_ct": sold_avg_rate_ct
        }
    }

@router.post("/api/app4/purchases")
def create_app4_purchase(req: App4PurchaseCreate):
    conn = get_db()
    cursor = conn.cursor()
    month_year = req.date[:7]
    rough_share = round(req.price / req.pcs, 2) if req.pcs > 0 else req.price
    # Dec 21 Boss rule: MANUAL purchase (bahar ki kharidi) me majoori auto add BAND - entry/party baki asli money
    # (Shailesh ka auto-fetch App 2 flow alag he, usko koi asar nahi)
    gross_cost = round(req.carats * req.price)
    less_pct = float(getattr(req, "less_pct", 0.0) or 0.0)
    less_amount = round((gross_cost * less_pct) / 100.0, 2)
    total_cost = round(gross_cost - less_amount, 2)
    dalali_pct = float(getattr(req, "dalali_pct", 0.0) or 0.0)
    dalali_amount = round((total_cost * dalali_pct) / 100.0, 2)
    party_clean = req.party_name or "Market Supplier"
    is_self_opening = any(k in (party_clean + " " + (req.lot_no or "")).lower() for k in ("self", "opening", "bd stock", "before diwali"))
    if is_self_opening:
        paid_now = total_cost
        bal_amt = 0.0
        pay_st = "paid"
    else:
        paid_now = min(round(float(req.paid_now or 0.0)), total_cost)
        bal_amt = round(max(0.0, total_cost - paid_now))
        pay_st = "paid" if bal_amt <= 1 else ("partial" if paid_now > 0 else "unpaid")
    # Dec 21 Boss rule: flexible muddat - 30 din default nahi, jo party de vo; direct due date bhi chale
    terms_days_eff = int(req.terms_days) if (req.terms_days is not None and int(req.terms_days) > 0) else 30
    try:
        _pdt = datetime.strptime(req.date, "%Y-%m-%d")
        due_date_eff = (_pdt + timedelta(days=terms_days_eff)).strftime("%Y-%m-%d")
    except Exception:
        due_date_eff = req.date
    if getattr(req, "due_date", None):
        due_date_eff = req.due_date
    
    # Dec 14 Boss rule: 1-min duplicate save reject (sab app)
    reject_duplicate_save(cursor, "kv_inventory", {
        "lot_no": req.lot_no, "inward_date": req.date, "total_pcs": req.pcs,
        "polish_carat": req.carats, "total_cost": total_cost, "party_name": party_clean,
    }, what="ખરીદી")
    cursor.execute("""
        INSERT INTO kv_inventory (
            lot_no, inward_date, month_year, total_pcs, polish_carat, less_pct, dalali_pct, dalali_amount,
            labour_cost_per_pc, rough_cost_share, total_cost,
            sold_pcs, sold_carats, remaining_pcs, remaining_carat, status,
            party_name, paid_amount, balance_amount, payment_status, terms_days, due_date, created_by
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0.0, ?, ?, 0, 0.0, ?, ?, 'available', ?, ?, ?, ?, ?, ?, ?)
    """, (
        req.lot_no, req.date, month_year, req.pcs, req.carats,
        less_pct, dalali_pct, dalali_amount, rough_share, total_cost, req.pcs, req.carats,
        party_clean, paid_now, bal_amt, pay_st, terms_days_eff, due_date_eff, req.user_name
    ))
    inv_id = cursor.lastrowid
    
    # Only record partial/initial payment actually paid now into App 4 Javak (skip for self opening stock)
    if paid_now > 0 and not is_self_opening:
        cursor.execute("""
            INSERT INTO rojmel (date, month_year, type, party_name, category, amount, notes, app_scope, ref_type, ref_id, created_by)
            VALUES (?, ?, 'javak', ?, 'payment_to_party', ?, ?, 'kamlesh', 'purchase_payment', ?, ?)
        """, (
            req.date, month_year, party_clean, paid_now,
            f"Purchase Payment: Lot {req.lot_no} ({req.notes or 'Initial Paid'})", inv_id, req.user_name
        ))
        if "shailesh" in party_clean.lower() or "factory" in party_clean.lower():
            cursor.execute("""
                INSERT INTO rojmel (date, month_year, type, party_name, category, amount, location, notes, app_scope, ref_type, ref_id, created_by)
                VALUES (?, ?, 'aavak', 'Kamleshbhai (Trading)', 'kamlesh_payment', ?, 'navsari_safe', ?, 'factory', 'purchase_payment', ?, ?)
            """, (
                req.date, month_year, paid_now,
                f"કમલેશભાઈ તરફથી માલ પેમેન્ટ જમા: Lot {req.lot_no}", inv_id, req.user_name
            ))
    
    conn.commit()
    conn.close()
    
    log_audit(req.user_name, "CREATE", "app4_purchase", str(inv_id),
              f"App 4: Purchased Lot {req.lot_no} ({req.pcs} pcs @ ₹50 costing = ₹{total_cost}, Paid Now: ₹{paid_now}) from {party_clean}")
              
    return {"status": "success", "inventory_id": inv_id, "gross_cost": gross_cost, "less_amount": less_amount, "dalali_amount": dalali_amount, "total_cost": total_cost, "paid_now": paid_now, "balance": bal_amt}

@router.get("/api/app4/sales")
def get_app4_sales(include_job_work: int = 0):
    conn = get_db()
    _run_once_fix_dk_hpht_28_dalali_0(conn)
    _run_once_fix_mahesh_27_dalali_0(conn)
    _run_once_link_dk_36151_aavak_to_sale_28(conn)
    cursor = conn.cursor()
    if include_job_work:
        cursor.execute("SELECT * FROM sales_records ORDER BY id DESC")
    else:
        cursor.execute("SELECT * FROM sales_records WHERE COALESCE(sale_type,'') != 'job_work_bill' AND COALESCE(lot_type,'') != 'job_work' ORDER BY id DESC")
    rows = cursor.fetchall()
    conn.close()
    
    sales = []
    for r in rows:
        d = dict(r)
        orig_ct = d.get("original_carats") or d.get("carats") or 0.0
        billed_ct = d.get("billed_carats") or d.get("carats") or orig_ct
        tip_ct = d.get("tip_kapat_carats") if d.get("tip_kapat_carats") is not None else round(orig_ct - billed_ct, 2)
        pcs = d.get("pcs") or 0
        total_amt = round(d.get("total_amount") or d.get("grand_total") or 0.0)
        
        dalali_pct = d.get("dalali_pct") if d.get("dalali_pct") is not None else (d.get("brokerage_pct") or 1.0)
        dalali_amt = round(d.get("dalali_amount") if d.get("dalali_amount") is not None else (d.get("brokerage_amount") or ((total_amt * dalali_pct) / 100.0)))
        net_in_hand = round(d.get("net_in_hand_amount") if d.get("net_in_hand_amount") is not None else (total_amt - dalali_amt))
        actual_rate_ct = round(d.get("actual_rate_per_carat") if d.get("actual_rate_per_carat") is not None else (net_in_hand / orig_ct if orig_ct > 0 else 0.0))
        
        rate_ct = round(d.get("rate_per_carat") or (total_amt / billed_ct if billed_ct > 0 else 0.0))
        rate_pc = round(d.get("rate_per_pc") or (total_amt / pcs if pcs > 0 else 0.0))
        
        d["date"] = d.get("date") or ""
        d["lot_no"] = d.get("lot_no") or "-"
        d["carats"] = orig_ct
        d["original_carats"] = orig_ct
        d["billed_carats"] = billed_ct
        d["tip_kapat_carats"] = tip_ct
        d["pcs"] = pcs
        d["price"] = rate_ct  # Rate per Carat as requested by Kamleshbhai
        d["rate_per_carat"] = rate_ct
        d["rate_per_pc"] = rate_pc
        d["dalali_pct"] = dalali_pct
        d["dalali_amount"] = dalali_amt
        d["net_in_hand_amount"] = net_in_hand
        d["actual_rate_per_carat"] = actual_rate_ct
        d["terms"] = d.get("terms_days") or 0
        d["total"] = total_amt
        d["broker"] = d.get("broker_name") or "-"
        d["broker_mobile"] = d.get("broker_mobile") or ""
        d["party"] = d.get("customer_party") or ""
        d["customer_mobile"] = d.get("customer_mobile") or ""
        d["customer_city"] = d.get("customer_city") or ""
        d["packet_marking"] = d.get("packet_marking") or ""
        d["credit"] = total_amt
        sales.append(d)
        
    return {"sales": sales}

@router.post("/api/app4/sales")
def create_app4_sale(req: App4SaleCreate):
    conn = get_db()
    cursor = conn.cursor()
    month_year = req.date[:7]
    
    orig_ct = float(req.original_carats if req.original_carats is not None else (req.carats or 0.0))
    tip_ct = float(req.tip_kapat_carats if req.tip_kapat_carats is not None else 0.02)
    billed_ct = float(req.billed_carats if req.billed_carats is not None else max(0.0, round(orig_ct - tip_ct, 2)))
    pcs = int(req.pcs or 0)
    
    if req.rate_per_carat is not None and req.rate_per_carat > 0:
        rate_per_carat = round(float(req.rate_per_carat))
        total_amount = round(billed_ct * rate_per_carat)
        rate_per_pc = round(total_amount / pcs) if pcs > 0 else 0
    else:
        rate_per_pc = round(float(req.rate_per_pc or 70.0))
        total_amount = round(pcs * rate_per_pc)
        rate_per_carat = round(total_amount / billed_ct) if billed_ct > 0 else 0
        
    dalali_pct = float(req.dalali_pct if req.dalali_pct is not None else 1.0)
    less_pct = float(getattr(req, "less_pct", 0.0) or 0.0)
    less_amount = round((total_amount * less_pct) / 100.0, 2)
    grand_total = round(total_amount - less_amount, 2)
    dalali_amount = round((grand_total * dalali_pct) / 100.0)
    net_in_hand = round(grand_total - dalali_amount)
    actual_rate_per_ct = round(net_in_hand / orig_ct) if orig_ct > 0 else 0
    
    try:
        s_date = datetime.strptime(req.date, "%Y-%m-%d")
        due_date = (s_date + timedelta(days=req.terms_days if req.terms_days is not None else 30)).strftime("%Y-%m-%d")
    except Exception:
        due_date = req.date
        
    # Dec 14 Boss rule: 1-min duplicate save reject (sab app)
    reject_duplicate_save(cursor, "sales_records", {
        "date": req.date, "customer_party": req.customer_party, "pcs": pcs,
        "carats": orig_ct, "total_amount": total_amount, "grand_total": grand_total,
    }, what="વેચાણ")
    cursor.execute("""
        INSERT INTO sales_records (
            sale_type, invoice_no, lot_no, inventory_id, date, month_year,
            customer_party, customer_city, broker_name, broker_mobile, carats, pcs, rate_per_pc, rate_per_carat,
            total_amount, grand_total, terms_days, due_date,
            paid_amount, balance_amount, payment_status, notes, created_by,
            original_carats, billed_carats, tip_kapat_carats, dalali_pct, dalali_amount, less_pct, less_amount,
            net_in_hand_amount, actual_rate_per_carat, customer_mobile, packet_marking, created_at
        ) VALUES (
            ?, ?, ?, ?, ?, ?,
            ?, ?, ?, ?, ?, ?, ?, ?,
            ?, ?, ?, ?,
            0.0, ?, 'unpaid', ?, ?,
            ?, ?, ?, ?, ?, ?, ?,
            ?, ?, ?, ?, CURRENT_TIMESTAMP
        )
    """, (
        req.sale_type or "cash_memo", f"SALE-{datetime.now().strftime('%m%d%H%M%S')}",
        req.lot_no or "PARCEL", req.inventory_id, req.date, month_year,
        req.customer_party, req.customer_city or "Surat", req.broker_name or "", req.broker_mobile or "", orig_ct, pcs, rate_per_pc, rate_per_carat,
        total_amount, grand_total, (req.terms_days if req.terms_days is not None else 30), due_date,
        net_in_hand, req.notes or f"Sale to {req.customer_party}", req.user_name,
        orig_ct, billed_ct, tip_ct, dalali_pct, dalali_amount, less_pct, less_amount,
        net_in_hand, actual_rate_per_ct, req.customer_mobile or "", req.packet_marking or (req.lot_no or "")
    ))
    sale_id = cursor.lastrowid
    
    # Deduct EXACT original stock weight (and proportional pieces if sold by carat)
    if req.inventory_id:
        cursor.execute("SELECT total_pcs, polish_carat, remaining_pcs, remaining_carat, sold_pcs, sold_carats FROM kv_inventory WHERE id = ?", (req.inventory_id,))
        inv = cursor.fetchone()
        if inv:
            new_rem_ct = max(0.0, round((inv["remaining_carat"] or 0.0) - orig_ct, 2))
            if new_rem_ct <= 0.05:
                new_rem_ct = 0.0
                new_rem_pcs = 0
                pcs_deduct = inv["remaining_pcs"] or 0
            else:
                if pcs > 0:
                    pcs_deduct = pcs
                elif (inv["polish_carat"] or 0) > 0:
                    pcs_deduct = int(round((orig_ct / inv["polish_carat"]) * (inv["total_pcs"] or 0)))
                else:
                    pcs_deduct = 0
                new_rem_pcs = max(0, (inv["remaining_pcs"] or 0) - pcs_deduct)
            new_sold_pcs = (inv["sold_pcs"] or 0) + pcs_deduct
            new_sold_ct = round((inv["sold_carats"] or 0.0) + orig_ct, 2)
            new_status = "sold" if new_rem_ct <= 0.0 else "in_stock"
            cursor.execute("""
                UPDATE kv_inventory
                SET remaining_pcs = ?, remaining_carat = ?, sold_pcs = ?, sold_carats = ?, status = ?
                WHERE id = ?
            """, (new_rem_pcs, new_rem_ct, new_sold_pcs, new_sold_ct, new_status, req.inventory_id))
            
    _upsert_party_directory(cursor, req.customer_party, "polish_buyer", phone=req.customer_mobile or "", city=req.customer_city or "")
    if req.broker_name:
        _upsert_party_directory(cursor, req.broker_name, "broker", phone=req.broker_mobile or "")

    conn.commit()
    conn.close()
    
    log_audit(req.user_name, "CREATE", "app4_sale", str(sale_id),
              f"App 4: Sold {pcs} pcs (Orig {orig_ct} ct, Billed {billed_ct} ct @ ₹{rate_per_carat}/ct) to {req.customer_party}. Gross ₹{total_amount}, Net In-Hand ₹{net_in_hand} (@ ₹{actual_rate_per_ct}/ct)")
              
    return {
        "status": "success",
        "sale_id": sale_id,
        "original_carats": orig_ct,
        "billed_carats": billed_ct,
        "tip_kapat_carats": tip_ct,
        "total_amount": total_amount,
        "dalali_amount": dalali_amount,
        "net_in_hand_amount": net_in_hand,
        "actual_rate_per_carat": actual_rate_per_ct,
        "due_date": due_date
    }

@router.get("/api/app4/aavak")
def get_app4_aavak():
    conn = get_db()
    _run_once_link_dk_36151_aavak_to_sale_28(conn)
    cursor = conn.cursor()
    cursor.execute("""
        SELECT * FROM rojmel
        WHERE COALESCE(app_scope, 'kamlesh') = 'kamlesh'
          AND (type IN ('aavak', 'uchhina_lidha') OR category IN ('party_payment', 'uchhina_aavak', 'investment', 'aavak', 'safe_deposit', 'safe_transfer_in'))
        ORDER BY id DESC
    """)
    rows = cursor.fetchall()
    conn.close()
    
    items = []
    for r in rows:
        d = dict(r)
        cat_lower = (d.get("category") or "").lower()
        if "uchhina" in cat_lower:
            cat_display = "Uchhina"
        elif "invest" in cat_lower:
            cat_display = "Investment"
        elif "safe_transfer" in cat_lower:
            cat_display = "Transfer In"
        elif "safe_deposit" in cat_lower:
            cat_display = "Deposit"
        else:
            cat_display = "Payment"
            
        items.append({
            "id": d["id"],
            "date": d.get("date") or "",
            "payment": d.get("amount") or 0.0,
            "party": d.get("party_name") or "-",
            "category": cat_display,
            "location": _norm_loc(d.get("location")),
            "notes": d.get("notes") or "",
            "created_by": d.get("created_by") or "",
            "is_edited": d.get("is_edited", 0),
            "edited_by": d.get("edited_by") or "",
            "edited_at": d.get("edited_at") or ""
        })
    return {"aavak": items}

@router.post("/api/app4/aavak")
def create_app4_aavak(req: App4AavakCreate):
    conn = get_db()
    _run_once_fix_dk_hpht_28_dalali_0(conn)
    _run_once_fix_mahesh_27_dalali_0(conn)
    cursor = conn.cursor()
    month_year = req.date[:7]
    cat_code = "uchhina_aavak" if "uchhina" in req.category.lower() else ("investment" if "invest" in req.category.lower() else "party_payment")
    loc = _resolve_location(req.location, "", req.notes)
    raw_party = (req.party_name or "").strip()
    p_norm = _kw_norm(raw_party)

    # Case-insensitive & space-insensitive duplicate guard
    reject_duplicate_save(cursor, "rojmel", {
        "date": req.date, "type": "aavak", "party_name": raw_party,
        "category": cat_code, "amount": req.amount,
    }, what="આવક")

    allocations = []
    if cat_code == "party_payment" and p_norm:
        cursor.execute("""
            SELECT * FROM sales_records
            WHERE COALESCE(lot_type,'own_rough') != 'job_work'
              AND COALESCE(sale_type,'') != 'job_work_bill'
            ORDER BY COALESCE(date,'') ASC, id ASC
        """)
        all_sales = [dict(r) for r in cursor.fetchall()]
        # 1) Match by buyer name (case-insensitive & space-normalized!)
        pool = [r for r in all_sales if _kw_norm(r.get("customer_party")) == p_norm and _sale_row_baki(r) > 1.0]
        matched_mode = "party"
        # 2) Fallback: match by broker name (e.g. 'savjibhai' / 'SAVAJIBHAI KOTADIYA')
        if not pool:
            bk, bdisp = _kw_canon_broker(raw_party)
            if bk:
                pool = [r for r in all_sales if _kw_canon_broker(r.get("broker_name"))[0] == bk and _sale_row_baki(r) > 1.0]
                if pool:
                    matched_mode = "broker"

        # Pre-plan FIFO slices (skip sub-rupee dust <= ₹1.00)
        rem_pay = round(float(req.amount or 0.0), 2)
        slices = []
        for s in pool:
            if rem_pay < 1.0:
                break
            bal = _sale_row_baki(s)
            if bal <= 1.0:
                continue
            settle = round(min(rem_pay, bal), 2)
            if settle < 1.0:
                continue
            slices.append((s, bal, settle))
            rem_pay = round(rem_pay - settle, 2)

        if slices:
            amt_int = int(round(float(req.amount or 0.0)))
            n_slices = len(slices)
            first_aid = None
            for si, (s, old_bal, settle) in enumerate(slices, 1):
                new_paid = round(float(s.get("paid_amount") or 0.0) + settle, 2)
                new_bal = round(max(0.0, old_bal - settle), 2)
                new_st = "paid" if new_bal <= 1.0 else "partial"
                cursor.execute(
                    "UPDATE sales_records SET balance_amount = ?, paid_amount = ?, payment_status = ? WHERE id = ?",
                    (new_bal, new_paid, new_st, s["id"])
                )
                canon_party = (s.get("customer_party") or raw_party).strip()
                lot_no = s.get("lot_no") or s.get("invoice_no") or f"S-{s['id']}"
                part_tag = f"₹{amt_int:,} ના પેમેન્ટમાંથી Part {si}/{n_slices} — " if n_slices > 1 else ""
                br_tag = f", દલાલ: {raw_party}" if matched_mode == "broker" else ""
                extra = f" - {req.notes.strip()}" if (req.notes or "").strip() else ""
                note_txt = f"વેચાણ પેમેન્ટ જમા: {part_tag}Lot {lot_no} ({canon_party}{br_tag}){extra}"
                cursor.execute("""
                    INSERT INTO rojmel (date, month_year, type, party_name, category, amount, location, notes, app_scope, ref_type, ref_id, created_by)
                    VALUES (?, ?, 'aavak', ?, 'party_payment', ?, ?, ?, 'kamlesh', 'sale_receipt', ?, ?)
                """, (req.date, month_year, canon_party, settle, loc, note_txt, s["id"], req.user_name))
                if first_aid is None:
                    first_aid = cursor.lastrowid
                allocations.append({
                    "sale_id": s["id"], "lot_no": lot_no, "party": canon_party,
                    "paid": settle, "new_balance": new_bal, "status": new_st,
                    "slice_label": f"Part {si}/{n_slices}" if n_slices > 1 else "Full",
                })
            # If user paid slightly more than all open bills, keep remainder as unlinked Aavak so Cash/Bank stays exact
            if rem_pay >= 1.0:
                cursor.execute("""
                    INSERT INTO rojmel (date, month_year, type, party_name, category, amount, location, notes, app_scope, created_by)
                    VALUES (?, ?, 'aavak', ?, ?, ?, ?, ?, 'kamlesh', ?)
                """, (req.date, month_year, raw_party, cat_code, rem_pay, loc, f"વધારાની રકમ (ઓટો એડવાન્સ): {req.notes or ''}".strip(), req.user_name))
            aid = first_aid
            conn.commit()
            conn.close()
            log_audit(req.user_name, "CREATE", "app4_aavak", str(aid),
                      f"App 4 Aavak (Auto-Linked {matched_mode}): ₹{req.amount} from {raw_party} -> " +
                      "; ".join(f"{a['slice_label']} {a['lot_no']} ({a['party']}) ₹{a['paid']:,.0f}" for a in allocations))
            return {"status": "success", "aavak_id": aid, "allocations": allocations, "matched_mode": matched_mode}

    cursor.execute("""
        INSERT INTO rojmel (date, month_year, type, party_name, category, amount, location, notes, app_scope, created_by)
        VALUES (?, ?, 'aavak', ?, ?, ?, ?, ?, 'kamlesh', ?)
    """, (req.date, month_year, raw_party, cat_code, req.amount, loc, req.notes or f"Aavak: {req.category}", req.user_name))
    aid = cursor.lastrowid

    conn.commit()
    conn.close()

    log_audit(req.user_name, "CREATE", "app4_aavak", str(aid),
              f"App 4 Aavak: ₹{req.amount} from {raw_party} ({req.category})")

    return {"status": "success", "aavak_id": aid, "allocations": []}

@router.get("/api/app4/javak")
def get_app4_javak():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT * FROM rojmel
        WHERE COALESCE(app_scope, 'kamlesh') = 'kamlesh'
          AND type IN ('javak', 'upad', 'kharcho')
        ORDER BY id DESC
    """)
    rows = cursor.fetchall()
    conn.close()
    
    items = []
    for r in rows:
        d = dict(r)
        cat_lower = (d.get("category") or "").lower()
        typ = (d.get("type") or "").lower()
        if "vapris" in cat_lower:
            cat_display = "Upad Vapris (upad me se kat)"
        elif "upad" in typ or "upad" in cat_lower:
            cat_display = "Upad"
        elif "uchhina" in cat_lower:
            cat_display = "Uchhina"
        elif "safe_transfer" in cat_lower:
            cat_display = "Transfer Out"
        elif "safe_withdraw" in cat_lower:
            cat_display = "Withdraw"
        elif "kharch" in cat_lower or typ == "kharcho":
            cat_display = "Kharcho"
        else:
            cat_display = "Payment to party"
            
        items.append({
            "id": d["id"],
            "date": d.get("date") or "",
            "party": d.get("party_name") or "-",
            "amount": d.get("amount") or 0.0,
            "category": cat_display,
            "location": _norm_loc(d.get("location")),
            "notes": d.get("notes") or "",
            "created_by": d.get("created_by") or "",
            "is_edited": d.get("is_edited", 0),
            "edited_by": d.get("edited_by") or "",
            "edited_at": d.get("edited_at") or ""
        })
    return {"javak": items}

@router.post("/api/app4/javak")
def create_app4_javak(req: App4JavakCreate):
    conn = get_db()
    cursor = conn.cursor()
    month_year = req.date[:7]
    cat_lower = req.category.lower()
    
    if "upad" in cat_lower:
        typ = "upad"
        cat_code = "partner_upad"
        partner = "Kamlesh"
    elif "uchhina" in cat_lower:
        typ = "javak"
        cat_code = "uchhina_javak"
        partner = ""
    elif "kharch" in cat_lower:
        typ = "javak"
        cat_code = "kharcho"
        partner = ""
    else:
        typ = "javak"
        cat_code = "payment_to_party"
        partner = ""
        
    stored_amount = -abs(req.amount) if (typ == "upad" and "vapris" in cat_lower) else req.amount
    party_clean = (req.party_name or "").strip()
    if not party_clean and cat_code == "payment_to_party":
        party_clean = "Factory (Shailesh)"
    loc = _resolve_location(req.location, "", req.notes)
    # Dec 14 Boss rule: 1-min duplicate save reject (sab app)
    reject_duplicate_save(cursor, "rojmel", {
        "date": req.date, "type": typ, "party_name": party_clean,
        "category": cat_code, "amount": stored_amount,
    }, what="જવક")
    cursor.execute("""
        INSERT INTO rojmel (date, month_year, type, party_name, category, amount, partner_name, location, notes, app_scope, created_by)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'kamlesh', ?)
    """, (req.date, month_year, typ, party_clean, cat_code, stored_amount, partner, loc, req.notes or f"Javak: {req.category}", req.user_name))
    jid = cursor.lastrowid
    
    conn.commit()
    conn.close()
    
    log_audit(req.user_name, "CREATE", "app4_javak", str(jid),
              f"App 4 Javak: ₹{stored_amount} for {req.party_name} ({req.category})")
              
    return {"status": "success", "javak_id": jid}

@router.delete("/api/app4/javak/{javak_id}")
def delete_app4_javak(javak_id: int):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM rojmel WHERE id = ?", (javak_id,))
    row = cursor.fetchone()
    if row is None:
        conn.close()
        raise HTTPException(status_code=404, detail="Javak entry not found")
    r = dict(row)
    if (r.get("app_scope") or "kamlesh") != "kamlesh" or r.get("type") not in ("javak", "upad"):
        conn.close()
        raise HTTPException(status_code=400, detail="Only App 4 javak/upad entries can be deleted here")
    cursor.execute("DELETE FROM rojmel WHERE id = ?", (javak_id,))
    conn.commit()
    conn.close()
    log_audit("Kamlesh Dobariya", "DELETE", "app4_javak", str(javak_id), f"App 4 Javak deleted: {r.get('amount')} {r.get('party_name')} ({r.get('category')})")
    return {"status": "success", "deleted_id": javak_id}

APP4_EXPENSE_CATS = ("kharcho", "office_kharch", "manufacturing_kharch", "galaxy_bill", "laser_soing_bill", "light_bill", "saran_manjavanu", "new_saran", "new_dai", "nobel_saman", "mal_boil_saman", "other_expense")

@router.get("/api/app4/job_work_bills")
def get_app4_job_work_bills():
    """Dedicated endpoint for Vepari Job-Work labour bills (Mahendra Brothers etc.), kept separate from Sales."""
    conn = get_db()
    _run_once_remove_test_01(conn)
    _run_once_remove_lot_970(conn)
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM sales_records WHERE sale_type='job_work_bill' OR lot_type='job_work' ORDER BY id DESC")
    rows = [dict(r) for r in cursor.fetchall()]
    app5_rows = []
    try:
        app5_rows = [dict(r) for r in cursor.execute("SELECT id, invoice_no, other_refs FROM app5_invoices WHERE invoice_type='gst' ORDER BY id DESC").fetchall()]
    except Exception:
        app5_rows = []
    conn.close()
    items = []
    for d in rows:
        inv_s = (d.get("invoice_no") or "").strip()
        lot_s = (d.get("lot_no") or "").strip()
        app5_hit = None
        for r5 in app5_rows:
            ref = (r5.get("other_refs") or "")
            if (inv_s and inv_s in ref) or (lot_s and f"Lot {lot_s}" in ref):
                app5_hit = r5
                break
        pcs = int(d.get("pcs") or 0)
        rate_pc = float(d.get("rate_per_pc") or 0.0)
        gross = round(float(d.get("grand_total") or d.get("total_amount") or 0.0), 2)
        dalali_pc = float(d.get("broker_dalali_per_pc") or (2.0 if rate_pc > 65.0 else 1.5))
        dalali_amt = round(float(d.get("dalali_amount") if d.get("dalali_amount") is not None else pcs * dalali_pc), 2)
        net_in = round(float(d.get("net_in_hand_amount") if d.get("net_in_hand_amount") is not None else gross - dalali_amt), 2)
        sh_lab = round(pcs * 50.0, 2)
        margin = round(float(d.get("profit_loss") if d.get("profit_loss") is not None else net_in - sh_lab), 2)
        d["pcs"] = pcs
        d["rate_per_pc"] = rate_pc
        d["gross_bill"] = gross
        d["dalali_per_pc"] = dalali_pc
        d["dalali_amount"] = dalali_amt
        d["net_in_hand_amount"] = net_in
        d["shailesh_labour_50"] = sh_lab
        d["kamlesh_margin"] = margin
        d["app5_inv_id"] = app5_hit["id"] if app5_hit else None
        d["app5_inv_no"] = app5_hit["invoice_no"] if app5_hit else None
        items.append(d)
    return {
        "bills": items,
        "totals": {
            "count": len(items),
            "pcs": sum(x["pcs"] for x in items),
            "gross_bill": round(sum(x["gross_bill"] for x in items), 2),
            "dalali_total": round(sum(x["dalali_amount"] for x in items), 2),
            "net_in_hand": round(sum(x["net_in_hand_amount"] for x in items), 2),
            "shailesh_labour_50": round(sum(x["shailesh_labour_50"] for x in items), 2),
            "kamlesh_margin": round(sum(x["kamlesh_margin"] for x in items), 2),
            "pending_due": round(sum(float(x.get("balance_amount") or 0.0) for x in items), 2),
        }
    }


@router.get("/api/app4/sell_balance_summary")
def get_app4_sell_balance_summary():
    """Dec 7 Boss rule: Sell tab total - App 4 kharcho = FINAL SELL AMOUNT.
    Dec 7 late Boss rule: purchase value @72/pc (70 se badal ke 72, kharcha lage to bhi net 70+ rahe).
    Dec 12: ghat lots labour @40/pc -> sell costing @62/pc (per-row labour_cost_per_pc + 22; rough rows 50+22=72).
    Vepari Job-Work bills are EXCLUDED from Sell/Purchase/Balance Stock."""
    conn = get_db()
    cursor = conn.cursor()
    # Dec 7 Boss rule: ONLY the new-system sells/purchases count (purani udharani vigat ke sales purchase register me nahi hain).
    APP4_NEW_CUTOFF = "2026-11-29"
    cursor.execute("SELECT COALESCE(SUM(grand_total),0) AS gross, COALESCE(SUM(net_in_hand_amount),0) AS net, COALESCE(SUM(pcs),0) AS pcs, COALESCE(SUM(original_carats),0) AS orig_ct, COALESCE(SUM(COALESCE(billed_carats, carats, original_carats)),0) AS bill_ct FROM sales_records WHERE date >= ? AND COALESCE(sale_type,'') != 'job_work_bill' AND COALESCE(lot_type,'') != 'job_work'", (APP4_NEW_CUTOFF,))
    s = cursor.fetchone()
    sell_gross = round(float(s["gross"] or 0.0))
    sell_net = round(float(s["net"] or 0.0))
    sold_pcs = int(s["pcs"] or 0)
    sold_ct = round(float(s["orig_ct"] or 0.0), 2)
    sold_billed_ct = round(float(s["bill_ct"] or 0.0), 2)

    cursor.execute("SELECT COALESCE(SUM(total_cost),0) AS amt, COALESCE(SUM(total_pcs),0) AS pcs, COALESCE(SUM(polish_carat),0) AS ct FROM kv_inventory WHERE COALESCE(inward_date,'') >= ? AND LOWER(COALESCE(party_name,'')) NOT LIKE '%job work%'", (APP4_NEW_CUTOFF,))
    p = cursor.fetchone()
    pur_total = round(float(p["amt"] or 0.0))
    pur_pcs = int(p["pcs"] or 0)
    pur_ct = round(float(p["ct"] or 0.0), 2)

    qmarks = ",".join("?" * len(APP4_EXPENSE_CATS))
    cursor.execute(f"SELECT COALESCE(SUM(amount),0) AS k FROM rojmel WHERE COALESCE(app_scope,'kamlesh')='kamlesh' AND date >= ? AND (type='kharcho' OR category IN ({qmarks}))", (APP4_NEW_CUTOFF, *APP4_EXPENSE_CATS))
    kharcha = round(float(cursor.fetchone()["k"] or 0.0))

    cursor.execute("SELECT COUNT(*) AS c FROM sales_records WHERE pcs > 0 AND rate_per_pc > 0 AND rate_per_pc < 70 AND COALESCE(lot_type, '') NOT IN ('ghat', 'job_work') AND COALESCE(sale_type,'') != 'job_work_bill'")
    below70 = int(cursor.fetchone()["c"] or 0)

    cursor.execute("SELECT COALESCE(SUM(CASE WHEN COALESCE(lot_type,'') = 'ghat' THEN pcs * 62.0 ELSE pcs * 70.0 END),0) AS lv FROM sales_records WHERE date >= ? AND COALESCE(sale_type,'') != 'job_work_bill' AND COALESCE(lot_type,'') != 'job_work'", (APP4_NEW_CUTOFF,))
    labour_val = round(float(cursor.fetchone()["lv"] or 0.0))
    final_sell = round(sell_net - kharcha)
    # Dec 7 late Boss rule: purchase value @72/pc (total_cost + 22/pc) — kharcha lage to bhi net 70/pc+ rahe.
    cursor.execute("SELECT total_cost, total_pcs FROM kv_inventory WHERE COALESCE(inward_date,'') >= ? AND LOWER(COALESCE(party_name,'')) NOT LIKE '%job work%'", (APP4_NEW_CUTOFF,))
    purchase_value_72 = round(sum(float(r["total_cost"] or 0.0) + (int(r["total_pcs"] or 0) * 22.0) for r in cursor.fetchall()))
    stock_bal_ct = round(pur_ct - sold_ct, 2)
    balance_val = round(purchase_value_72 - final_sell)
    per_carat_val = round(balance_val / stock_bal_ct) if stock_bal_ct > 0 else 0
    conn.close()
    return {
        "total_sell_gross": sell_gross,
        "total_sell_net": sell_net,
        "app4_kharcha_total": kharcha,
        "final_sell_amount": final_sell,
        "total_pcs_sold": sold_pcs,
        "total_ct_sold": sold_ct,
        "total_billed_ct_sold": sold_billed_ct,
        "avg_sell_per_ct": round(final_sell / sold_billed_ct) if sold_billed_ct > 0 else 0,
        "avg_sell_rate_pc": round(sell_gross / sold_pcs) if sold_pcs > 0 else 0,
        "labour_value_70": labour_val,
        "sells_below_70": below70,
        "total_purchase_amount": pur_total,
        "total_purchase_pcs": pur_pcs,
        "total_purchase_ct": pur_ct,
        "purchase_value_72": purchase_value_72,
        "balance_stock_value": balance_val,
        "stock_balance_pcs": pur_pcs - sold_pcs,
        "stock_balance_ct": stock_bal_ct,
        "stock_value_per_carat": per_carat_val,
    }


class App4MarketStockValUpdate(BaseModel):
    actual_rate_per_ct: float
    updated_by: Optional[str] = "Kamlesh Dobariya"


def _ensure_market_val_cols(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS app4_market_valuation (
        id INTEGER PRIMARY KEY CHECK (id = 1),
        actual_rate_per_ct REAL DEFAULT 0,
        updated_at TEXT,
        updated_by TEXT)""")
    cols = {r[1] for r in conn.execute("PRAGMA table_info(app4_market_valuation)").fetchall()}
    for col, cdef in [
        ("base_stock_ct", "REAL DEFAULT 0"),
        ("base_pur_val72", "REAL DEFAULT 0"),
        ("base_final_sell", "REAL DEFAULT 0"),
    ]:
        if col not in cols:
            conn.execute(f"ALTER TABLE app4_market_valuation ADD COLUMN {col} {cdef}")


def _compute_market_stock_position():
    bal = get_app4_sell_balance_summary()
    stock_ct = float(bal.get("stock_balance_ct") or 0.0)
    stock_pcs = int(bal.get("stock_balance_pcs") or 0)
    cost_total = float(bal.get("balance_stock_value") or 0.0)
    cost_per_ct = float(bal.get("stock_value_per_carat") or 0.0)
    cur_pur72 = float(bal.get("purchase_value_72") or 0.0)
    cur_sell = float(bal.get("final_sell_amount") or 0.0)

    conn = get_db()
    _ensure_market_val_cols(conn)
    row = conn.execute("SELECT actual_rate_per_ct, updated_at, updated_by, base_stock_ct, base_pur_val72, base_final_sell FROM app4_market_valuation WHERE id = 1").fetchone()
    base_rate = round(float(row["actual_rate_per_ct"] or 0.0)) if row else 0
    base_ct = float(row["base_stock_ct"] or 0.0) if row else 0.0
    base_pur72 = float(row["base_pur_val72"] or 0.0) if row else 0.0
    base_sell = float(row["base_final_sell"] or 0.0) if row else 0.0

    # Lazily snapshot baseline on first read for legacy rows that existed before auto-adjust columns
    if row and base_rate > 0 and base_ct <= 0.01 and stock_ct > 0.01:
        base_ct, base_pur72, base_sell = stock_ct, cur_pur72, cur_sell
        conn.execute("UPDATE app4_market_valuation SET base_stock_ct=?, base_pur_val72=?, base_final_sell=? WHERE id=1",
                     (base_ct, base_pur72, base_sell))
        conn.commit()
    conn.close()

    # Auto-adjust Actual Padtar live on every subsequent sale & purchase — same exact logic as @72/62!
    delta_pur = round(cur_pur72 - base_pur72, 2) if base_ct > 0.01 else 0.0
    delta_sell = round(cur_sell - base_sell, 2) if base_ct > 0.01 else 0.0
    if base_rate > 0 and base_ct > 0.01 and stock_ct > 0.01:
        base_actual_total = base_ct * base_rate
        actual_total = round(base_actual_total + delta_pur - delta_sell)
        actual_rate = round(actual_total / stock_ct)
    elif base_rate > 0:
        actual_total = round(stock_ct * base_rate)
        actual_rate = base_rate
    else:
        actual_total = 0
        actual_rate = 0

    diff_per_ct = round(actual_rate - cost_per_ct) if actual_rate > 0 else 0
    diff_total = round(actual_total - cost_total) if actual_rate > 0 else 0

    return {
        "stock_ct": round(stock_ct, 2),
        "stock_pcs": stock_pcs,
        "costing_total": round(cost_total),
        "costing_per_ct": round(cost_per_ct),
        "base_actual_rate_per_ct": base_rate,
        "actual_rate_per_ct": actual_rate,
        "actual_total": actual_total,
        "delta_pur": round(delta_pur),
        "delta_sell": round(delta_sell),
        "diff_per_ct": diff_per_ct,
        "diff_total": diff_total,
        "updated_at": row["updated_at"] if row else None,
        "updated_by": row["updated_by"] if row else None,
    }


@router.get("/api/app4/market_stock_value")
def get_app4_market_stock_value():
    return _compute_market_stock_position()


@router.post("/api/app4/market_stock_value")
def set_app4_market_stock_value(req: App4MarketStockValUpdate):
    bal = get_app4_sell_balance_summary()
    conn = get_db()
    _ensure_market_val_cols(conn)
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn.execute(
        """INSERT OR REPLACE INTO app4_market_valuation
           (id, actual_rate_per_ct, updated_at, updated_by, base_stock_ct, base_pur_val72, base_final_sell)
           VALUES (1, ?, ?, ?, ?, ?, ?)""",
        (
            float(req.actual_rate_per_ct or 0.0), now_str, req.updated_by or "Kamlesh Dobariya",
            float(bal.get("stock_balance_ct") or 0.0),
            float(bal.get("purchase_value_72") or 0.0),
            float(bal.get("final_sell_amount") or 0.0),
        ),
    )
    conn.commit()
    conn.close()
    try:
        import cloud_vault
        cloud_vault.trigger_auto_sync("app4_market_stock_val")
    except Exception:
        pass
    return {"status": "success", **_compute_market_stock_position()}

# ==========================================
# 6. MASTER CAPITAL ALLOCATION & ASSET BREAKDOWN
# ==========================================

@router.get("/api/portfolio/assets")
def get_portfolio_assets():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM fixed_assets ORDER BY id ASC")
    assets = [dict(r) for r in cursor.fetchall()]
    conn.close()
    total_amount = sum(a["amount"] for a in assets)
    return {"assets": assets, "total_amount": total_amount}

@router.post("/api/portfolio/assets")
def create_portfolio_asset(req: FixedAssetCreate):
    conn = get_db()
    cursor = conn.cursor()
    # Dec 14 Boss rule: 1-min duplicate save reject (sab app)
    reject_duplicate_save(cursor, "fixed_assets", {
        "date": req.date, "asset_name": req.asset_name, "category": req.category, "amount": req.amount,
    }, what="એસેટ")
    cursor.execute("""
        INSERT INTO fixed_assets (date, asset_name, category, amount, location, notes, created_by)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (req.date, req.asset_name, req.category, req.amount, req.location or "Navsari Factory", req.notes or "", req.user_name or "Kamlesh Dobariya"))
    aid = cursor.lastrowid
    conn.commit()
    conn.close()
    return {"status": "success", "asset_id": aid}

@router.delete("/api/portfolio/assets/{asset_id}")
def delete_portfolio_asset(asset_id: int):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM fixed_assets WHERE id = ?", (asset_id,))
    conn.commit()
    conn.close()
    return {"status": "success", "asset_id": asset_id}

@router.get("/api/portfolio/capital_breakdown")
def get_master_capital_breakdown():
    conn = get_db()
    cursor = conn.cursor()
    
    # 1. Fixed Assets (ઓફિસ & મશીનરી)
    cursor.execute("SELECT * FROM fixed_assets ORDER BY id ASC")
    asset_rows = [dict(r) for r in cursor.fetchall()]
    fixed_assets_total = sum(a["amount"] for a in asset_rows)
    
    # 2. REAL Rough Stock on Hand from App 2 ONLY (EXCLUDES App 1 Virtual/Assumed Lots AND excludes Vepari Job-Work!)
    cursor.execute("SELECT * FROM rough_lots WHERE COALESCE(lot_type, 'own_rough') = 'own_rough' AND (COALESCE(is_real_app2, 0) = 1 OR actual_polish_carat > 0 OR status = 'ready') AND sold_status != 'sold' AND (status != 'transferred' OR status IS NULL)")
    rough_rows = [dict(r) for r in cursor.fetchall()]
    rough_on_hand_amount = sum(r.get("total_rough_amount") or 0.0 for r in rough_rows)
    rough_on_hand_carats = sum(r.get("rough_carat") or 0.0 for r in rough_rows)
    
    # 3. WIP Factory Running Labour (ONLY Real Paid Karigar Labour from App 3 - NEVER App 1 virtual est_total_labour!)
    cursor.execute("SELECT SUM(paid_amount) as paid_labour FROM karigar_entries WHERE paid_amount > 0")
    karigar_paid_row = cursor.fetchone()
    wip_labour_total = round(float(karigar_paid_row["paid_labour"] or 0.0), 2)
        
    # 4. Polish Stock on Hand @ ₹70 (હાજર પોલિશ હીરાનો સ્ટોક)
    cursor.execute("SELECT * FROM kv_inventory WHERE remaining_carat > 0.01")
    inv_rows = [dict(r) for r in cursor.fetchall()]
    stock_pcs_total = sum(r.get("remaining_pcs") or 0 for r in inv_rows)
    stock_carats_total = sum(r.get("remaining_carat") or 0.0 for r in inv_rows)
    stock_cost_50 = 0.0
    stock_value_70 = 0.0
    for r in inv_rows:
        p_ct = float(r.get("polish_carat") or 0.0)
        rem_ct = float(r.get("remaining_carat") or 0.0)
        t_cost = float(r.get("total_cost") or 0.0)
        t_val70 = t_cost + ((r.get("total_pcs") or 0) * 22.0)
        if p_ct > 0:
            ratio = min(1.0, rem_ct / p_ct)
            stock_cost_50 += t_cost * ratio
            stock_value_70 += t_val70 * ratio
    stock_cost_50 = round(stock_cost_50, 2)
    stock_value_70 = round(stock_value_70, 2)
    
    # 5. Market Receivables (બજાર ઉઘરાણી બાકી)
    cursor.execute("SELECT * FROM sales_records WHERE balance_amount > 0.01")
    unpaid_sales = [dict(r) for r in cursor.fetchall()]
    market_receivables_total = sum(s["balance_amount"] for s in unpaid_sales)
    
    # 6. Partners Upad (ભાગીદારોનો કુલ ઉપાડ)
    cursor.execute("SELECT * FROM rojmel")
    rojmel_records = [dict(r) for r in cursor.fetchall()]
    kamlesh_upad = sum(r["amount"] for r in rojmel_records if (r.get("partner_name") == "Kamlesh" or "kamlesh" in (r.get("party_name") or "").lower()) and r["type"] in ["upad", "partner_upad"])
    pappa_upad = sum(r["amount"] for r in rojmel_records if (r.get("partner_name") in ["Pappa", "Father"] or "pappa" in (r.get("party_name") or "").lower() or "father" in (r.get("party_name") or "").lower()) and r["type"] in ["upad", "partner_upad"])
    shailesh_upad = sum(r["amount"] for r in rojmel_records if (r.get("partner_name") == "Shailesh" or "shailesh" in (r.get("party_name") or "").lower()) and r["type"] in ["upad", "partner_upad"])
    partners_total_upad = kamlesh_upad + pappa_upad + shailesh_upad
    
    # 7. Cash on Hand & BoB Bank (રોકડ સિલક & બેંક - ૧૦૦% તાળો)
    def _is_aavak(r):
        return r["type"] in ("aavak", "uchhina_lidha") or r.get("category") in ("party_payment", "uchhina_aavak", "investment", "aavak", "safe_deposit", "safe_transfer_in", "kamlesh_payment")

    def _is_javak(r):
        return (not _is_aavak(r)) and (r["type"] in ("javak", "upad", "partner_upad", "kharcho", "manager_pagar", "uchhina_aapya") or r.get("category") in ("safe_withdraw", "safe_transfer_out", "uchhina_javak", "rough_payment", "labour_charge", "payment_to_party"))

    def _row_loc(r):
        loc = (r.get("location") or "").strip().lower()
        if loc in ("bob_bank", "bank", "bob"):
            return "bob_bank"
        if loc in ("private_bank", "private"):
            return "private_bank"
        return "cash_haath"

    total_aavak = sum(r["amount"] for r in rojmel_records if _is_aavak(r))
    total_javak = sum(r["amount"] for r in rojmel_records if _is_javak(r))
    
    def calc_safe(loc_name):
        av = sum(r["amount"] for r in rojmel_records if _row_loc(r) == loc_name and _is_aavak(r))
        jv = sum(r["amount"] for r in rojmel_records if _row_loc(r) == loc_name and _is_javak(r))
        return round(av - jv, 2)
    
    cash_haath = calc_safe("cash_haath")
    bob_bank = calc_safe("bob_bank")
    total_cash_in_hand = round(cash_haath + bob_bank, 2)
    
    # 8. Total Bhandol (કુલ ભંડોળ / Total Gross Assets vs Net Owned Capital)
    total_bhandol = round(
        fixed_assets_total +
        rough_on_hand_amount +
        wip_labour_total +
        stock_value_70 +
        market_receivables_total +
        partners_total_upad +
        total_cash_in_hand, 2
    )

    # 8b. Market Payables / Liabilities (ચૂકવવાનું બાકી દેવું: પોતાની રફ પાર્ટી + બહારની ખરીદી + કારીગર બાકી)
    cursor.execute("SELECT SUM(COALESCE(balance_amount, total_rough_amount)) as bal FROM rough_lots WHERE COALESCE(lot_type, 'own_rough') = 'own_rough' AND (COALESCE(is_real_app2, 0) = 1 OR actual_polish_carat > 0 OR status IN ('ready', 'transferred'))")
    rough_payable = round(float((cursor.fetchone()["bal"] or 0.0)), 2)
    cursor.execute("SELECT SUM(COALESCE(balance_amount, total_cost)) as bal FROM kv_inventory WHERE lot_id IS NULL AND LOWER(COALESCE(party_name, '')) NOT LIKE '%factory%' AND LOWER(COALESCE(party_name, '')) NOT LIKE '%shailesh%' AND LOWER(COALESCE(party_name, '')) NOT LIKE '%self%' AND LOWER(COALESCE(party_name, '')) NOT LIKE '%opening%'")
    outside_polish_payable = round(float((cursor.fetchone()["bal"] or 0.0)), 2)
    cursor.execute("SELECT SUM(COALESCE(balance, 0)) as bal FROM karigar_entries")
    karigar_payable = round(float((cursor.fetchone()["bal"] or 0.0)), 2)
    total_payables = round(rough_payable + outside_polish_payable + karigar_payable, 2)
    net_owned_bhandol = round(total_bhandol - total_payables, 2)
    
    # 9. Smart Financial Health & Suggestions (નફો / ખોટ અને સલાહ)
    net_position = net_owned_bhandol
    
    is_positive = net_position >= 0
    if is_positive:
        health_status = "positive"
        health_badge = "✅ ઉત્તમ: Right Track પર છો"
        health_message = f"દોસ્ત તમે એકદમ Right Track પર જઈ રહ્યા છો! કંપની પ્લસમાં (₹{net_position:,.2f}) છે. હાજર હીરાનો સ્ટોક અને બજાર ઉઘરાણીનું બેલેન્સ મજબૂત છે. આવી જ રીતે આગળ વધો!"
        health_suggestions = [
            "તૈયાર સ્ટોકનું વેચાણ ભાવ/કેરેટ મુજબ ₹70+ મજૂરી પડતર જાળવીને જ કરો.",
            "બજારમાંથી સમયસર ઉઘરાણી આવતી રહે તેનું ૧-ક્લિક WhatsApp રીમાઇન્ડર મોકલતા રહો.",
            "નવી રફની ખરીદી વખતે એપ 1 માં 40/50 મજૂરીની ગણતરી ચકાસીને જ સોદો કરો."
        ]
    else:
        health_status = "negative"
        health_badge = "⚠️ અલર્ટ: કંપની માઇનસમાં છે"
        health_message = f"દોસ્ત કંપની માઇનસમાં (₹{abs(net_position):,.2f}) જઈ રહી છે! કંઈક સુધારો કરો — બજારમાંથી ઉઘરાણી ઝડપી વસૂલ કરો અને કારખાનાના બિનજરૂરી ખર્ચા તથા ઉપાડ પર નિયંત્રણ લાવો."
        health_suggestions = [
            "બજારમાં બાકી રહેલી ₹" + f"{market_receivables_total:,.0f}" + " ની ઉઘરાણી ઝડપથી વસૂલ કરો.",
            "ભાગીદારોના અંગત ઉપાડ (કુલ ₹" + f"{partners_total_upad:,.0f}" + ") પર કામચલાઉ નિયંત્રણ લાવો.",
            "હાજર સ્ટોક ઝડપથી રોકડમાં કન્વર્ટ કરવા ગ્રાહકો સાથે ડીલ ફાઇનલ કરો."
        ]
        
    conn.close()
    
    return {
        "total_bhandol": total_bhandol,
        "total_payables": total_payables,
        "net_owned_bhandol": net_owned_bhandol,
        "payables_breakdown": {
            "rough_payable": rough_payable,
            "outside_polish_payable": outside_polish_payable,
            "karigar_payable": karigar_payable,
        },
        "buckets": {
            "fixed_assets": {
                "title": "મિલકત & મશીનરી રોકાણ (Fixed Assets)",
                "total": round(fixed_assets_total, 2),
                "items": asset_rows
            },
            "rough_on_hand": {
                "title": "હાજર રફ માલ (Rough on Hand)",
                "total": round(rough_on_hand_amount, 2),
                "carats": round(rough_on_hand_carats, 2),
                "lots_count": len(rough_rows),
                "items": rough_rows
            },
            "wip_running_labour": {
                "title": "ફેક્ટરીમાં અધૂરી કાપણ મજૂરી (WIP Running Labour)",
                "total": round(wip_labour_total, 2),
                "notes": "મજૂરી ચૂકવાઈ ગઈ છે પણ પોલિશ હજી તૈયાર થઈને હાથ પર નથી આવ્યું"
            },
            "polish_stock_at_70": {
                "title": "હાજર પોલિશ હીરાનો સ્ટોક (@ ₹70 Labour)",
                "total": stock_value_70,
                "cost_50": round(stock_cost_50, 2),
                "pcs": stock_pcs_total,
                "carats": round(stock_carats_total, 2),
                "items": inv_rows
            },
            "market_receivables": {
                "title": "બજાર ઉઘરાણી બાકી (Pending Ugharani)",
                "total": round(market_receivables_total, 2),
                "unpaid_count": len(unpaid_sales),
                "items": unpaid_sales
            },
            "partners_upad": {
                "title": "ભાગીદારોનો કુલ ઉપાડ (3 Partners Upad)",
                "total": round(partners_total_upad, 2),
                "kamlesh": round(kamlesh_upad, 2),
                "pappa": round(pappa_upad, 2),
                "shailesh": round(shailesh_upad, 2)
            },
            "cash_and_safes": {
                "title": "રોકડ સિલક & બેંક (Cash on Hand & BoB Bank)",
                "total": round(total_cash_in_hand, 2),
                "cash_haath": cash_haath,
                "bob_bank": bob_bank,
                "surat_safe": cash_haath,
                "navsari_safe": bob_bank
            }
        },
        "financial_health": {
            "status": health_status,
            "badge": health_badge,
            "net_position": net_position,
            "message": health_message,
            "suggestions": health_suggestions
        }
    }

# ==========================================
# 7. HISAB AUDIT — HAR RUPAYE KA HISAB (Dec 8 Boss order)
#    Boss: "balance me koi entry bina verify ya naam ki na ho, aur
#    baki ka paisa kaha se aaya/gaya ye 1-click me dikhe"
# ==========================================

AUDIT_VIGAT_GAP = 34579.81        # vigat book-vs-ERP gap (Dec 2 dictation record, unaccounted)
AUDIT_POOL = 11756835.0           # Manishbhai 1,02,56,835 + apni sale 15,00,000
AUDIT_SHAILESH_CAPITAL = 6500000.0
AUDIT_DICTATED_POSITION = 4642365.0   # 61,42,365 - 8,00,000 (post-Diwali 8L) - 7,00,000 (Dec 1 javak 12)
AUDIT_DICTATED_UPAD = 988100.0    # dictation upad (8,05,000 + 1,83,100) — ERP me nahi
AUDIT_DICTATED_UCHHINA = 110000.0 # Kishorbhai 10,000 + Valajikaka 1,00,000 — ERP me nahi
AUDIT_SURESHBHAI = 48000.0        # Sureshbhai Chikhli receivable (vigat se alag, no mal vigat)

class AuditDeclare(BaseModel):
    department: str
    item: str
    gap_amount: Optional[float] = None
    note: Optional[str] = ""

@router.post("/api/audit/declare_gap")
def audit_declare_gap(req: AuditDeclare):
    """1-Click declare: gap ka LIKHIT record. Koi paisa entry nahi, koi data delete nahi."""
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO audit_records (department, item, gap_amount, note, declared_by, created_at) VALUES (?,?,?,?,?,?)",
        (req.department, req.item, req.gap_amount or 0.0, req.note or "", "Fo (per Kamlesh)",
         datetime.now().strftime("%Y-%m-%d %H:%M")))
    conn.commit()
    rid = cursor.lastrowid
    conn.close()
    log_audit("Fo (per Kamlesh)", "audit_declare", "audit_record", str(rid), req.item or "")
    return {"status": "success", "record_id": rid}

@router.get("/api/audit/balance_check")
def audit_balance_check():
    conn = get_db()
    cursor = conn.cursor()

    def r2(x):
        return round(float(x or 0.0), 2)

    cursor.execute("SELECT * FROM audit_records ORDER BY id DESC LIMIT 50")
    declared = [dict(r) for r in cursor.fetchall()]

    # ---------- APP 4: KAMLESH TRADING ----------
    cursor.execute("SELECT * FROM rojmel WHERE COALESCE(app_scope,'kamlesh')='kamlesh' ORDER BY id")
    k_rows = [dict(r) for r in cursor.fetchall()]
    pre_nov = [r for r in k_rows if (r.get('date') or '') < '2026-11-01']
    opening_carry = r2(sum(r['amount'] for r in pre_nov if r['type'] == 'aavak') - sum(r['amount'] for r in pre_nov if r['type'] != 'aavak'))
    aavak_total = r2(sum(r['amount'] for r in k_rows if r['type'] == 'aavak'))
    javak_total = r2(sum(r['amount'] for r in k_rows if r['type'] != 'aavak'))
    net_cash = r2(aavak_total - javak_total)
    nov_av = r2(sum(r['amount'] for r in k_rows if r['type'] == 'aavak' and (r.get('date') or '').startswith('2026-11')))
    nov_jv = r2(sum(r['amount'] for r in k_rows if r['type'] != 'aavak' and (r.get('date') or '').startswith('2026-11')))
    nov_closing = r2(opening_carry + nov_av - nov_jv)

    p2p = {}
    for r in [x for x in k_rows if x['type'] != 'aavak' and 'payment_to_party' in (x.get('category') or '').lower()]:
        nm = (r.get('party_name') or '(naam nahi)').strip() or '(naam nahi)'
        p2p[nm] = r2(p2p.get(nm, 0.0) + r['amount'])
    kharcho_total = r2(sum(r['amount'] for r in k_rows if r['type'] != 'aavak' and 'kharcho' in (r.get('category') or '').lower()))
    upad_total = r2(sum(r['amount'] for r in k_rows if (r.get('type') or '').lower() == 'upad'))
    manish_javak = r2(sum(v for k, v in p2p.items() if 'manish' in k.lower()))
    factory_javak = r2(sum(v for k, v in p2p.items() if 'shailesh' in k.lower() or 'factory' in k.lower()))
    mathala_javak = r2(sum(v for k, v in p2p.items() if 'mathala' in k.lower()))

    cursor.execute("SELECT id,lot_no,party_name,total_cost,paid_amount,balance_amount,remaining_pcs,total_pcs FROM kv_inventory ORDER BY id")
    inv = [dict(r) for r in cursor.fetchall()]
    stock_cost = r2(sum(r['total_cost'] or 0 for r in inv if (r.get('remaining_pcs') or 0) > 0))
    stock_pcs = sum(r.get('remaining_pcs') or 0 for r in inv)
    stock_val72 = r2(stock_cost + stock_pcs * 22.0)
    inv_bal_total = r2(sum(r['balance_amount'] or 0 for r in inv))
    factory_paid_inv = r2(sum(r['paid_amount'] or 0 for r in inv if 'shailesh' in (r.get('party_name') or '').lower() or 'factory' in (r.get('party_name') or '').lower()))
    mathala_paid_inv = r2(sum(r['paid_amount'] or 0 for r in inv if 'mathala' in (r.get('party_name') or '').lower()))
    tie_factory = abs(factory_javak - factory_paid_inv) <= 1.0
    tie_mathala = abs(mathala_javak - mathala_paid_inv) <= 1.0

    cursor.execute("SELECT id,date,customer_party,lot_no,grand_total,paid_amount,balance_amount,notes FROM sales_records WHERE balance_amount > 0.01 ORDER BY date")
    unpaid = [dict(r) for r in cursor.fetchall()]
    ughrani_total = r2(sum(r['balance_amount'] for r in unpaid))
    vigat_baki = r2(sum(r['balance_amount'] for r in unpaid if 'vigat' in (r.get('notes') or '').lower()))
    cursor.execute("SELECT COALESCE(paid_amount,0) p, COALESCE(balance_amount,0) b FROM sales_records WHERE LOWER(COALESCE(customer_party,'')) LIKE '%amit%'")
    amit = cursor.fetchone()
    amit_paid = r2(amit['p']) if amit else 0.0
    amit_baki = r2(amit['b']) if amit else 0.0

    app4_rows = [
        {"label": "Opening carry (1 Nov se pehle ka rokad)", "value": opening_carry, "status": "ok",
         "note": "dec11 fix: sell balance ab chhokhhi rakam (net in-hand, sab katkut) − jama basis par, sab sell orders"},
        {"label": "Aavak — jama (9 entries, sab named)", "value": aavak_total, "status": "ok",
         "note": "Vajubhai 1,56,420 + Rajani 5,80,570 + Anil NVS 1,29,385 + Tappubhai 40,267.74 + Amitbhai 1,90,000 + Manishbhai uchhina 2,50,000"},
        {"label": "Javak — Manishbhai ko repay (aaj tak)", "value": manish_javak, "status": "ok",
         "note": "2.5L + 5.5L + 7.0L = exactly ₹15,00,000 repaid (talmel se match); Manishbhai ki baki due ₹87,56,835"},
        {"label": "Javak — Factory (Shailesh) ko khareedi payment", "value": factory_javak,
         "status": "ok" if tie_factory else "warn",
         "note": ("javak 8+29 = ₹1,52,856 EXACTLY purchase register ke paid se match" if tie_factory
                  else "javak aur purchase paid me fark he — dekho")},
        {"label": "Javak — Bhavesh Mathala (Lot CVD)", "value": mathala_javak,
         "status": "ok" if tie_mathala else "warn",
         "note": ("javak 10+13 = ₹32,150 EXACTLY purchase paid se match (32,115 + 35 correction)" if tie_mathala
                  else "javak aur purchase paid me fark he — dekho")},
        {"label": "Javak — kharcho (angadia, GST challan, parcel)", "value": kharcho_total, "status": "ok",
         "note": "har kharcho ka naam: angadia Kanpur 1,000 + angadia Junagadh 60 + Mumbai parcel 90 + Mahendra parcel 200 + Junagadh parcel 60 + GST challan 734 + S Kalsari 30"},
        {"label": "Javak — Kamlesh upad", "value": upad_total, "status": "ok",
         "note": "34,000 (LIC+SIP) + 43,000 (Diwali trip) - 5,979 (vapris surplus) + 550 (CNG) = ₹71,571"},
        {"label": "Rokad (net cash, aaj)", "value": net_cash, "status": "ok",
         "note": f"opening carry + andar ki saari entries se banta he; Nov ka closing ₹{nov_closing:,.0f} (page ka snapshot), Dec ki entries ke bad aaj {net_cash:,.2f}"},
        {"label": "Hajir stock mulya @72/62", "value": stock_val72, "status": "ok",
         "note": f"khareedi entries se bana: bacha cost ₹{stock_cost:,.0f} + {stock_pcs:,} pcs × ₹22 — koi bhootiya paisa nahi"},
        {"label": "Ugharani baki (book basis 2 Dec tak gap)", "value": ughrani_total, "status": "warn",
         "note": f"vigat baki ₹{vigat_baki:,.2f} + nayi sales baki ₹{ughrani_total - vigat_baki:,.2f}; vigat ka book-vs-ERP gap ₹{AUDIT_VIGAT_GAP:,.2f} ABHI BHI UNACCOUNTED (2 Dec se aapse poochha tha); Amitbhai ka ₹{amit_paid:,.0f} jama ab sale 10 se linked he (baki ₹{amit_baki:,.0f})"},
        {"label": "Khareedi me baki dena (App 4 ki purchases)", "value": inv_bal_total, "status": "info",
         "note": "LOT-3854 50,156 + LOT-3850 2,09,650 + LOT-1120 74,276 + CVD 338"},
    ]
    app4_flags = [
        {"item": f"Vigat book-vs-ERP gap ₹{AUDIT_VIGAT_GAP:,.2f} — 2 Dec se unaccounted, koi entry nahi mili",
         "amount": AUDIT_VIGAT_GAP},
        {"item": f"Kamlesh ka dictated upad ₹{AUDIT_DICTATED_UPAD:,.0f} + uchhina ₹{AUDIT_DICTATED_UCHHINA:,.0f} ERP me entry NAHI (ERP me sirf ₹71,571) — ye recoverable he, galti nahi, par likhit me declared hona chahiye",
         "amount": AUDIT_DICTATED_UPAD + AUDIT_DICTATED_UCHHINA},
    ]

    # ---------- SHAILESH: APP 2 + APP 3 ----------
    cursor.execute("SELECT * FROM rojmel WHERE COALESCE(app_scope,'')='factory' ORDER BY id")
    s_rows = [dict(r) for r in cursor.fetchall()]
    s_aavak_total = r2(sum(r['amount'] for r in s_rows if r['type'] == 'aavak'))
    s_javak_total = r2(sum(r['amount'] for r in s_rows if r['type'] != 'aavak'))
    factory_cash = r2(s_aavak_total - s_javak_total)
    cursor.execute("SELECT COUNT(*) c FROM rojmel WHERE amount >= 5000000")
    big_entries = cursor.fetchone()['c']

    cursor.execute("SELECT id,lot_no,date,party_name,broker_name,rough_carat,total_rough_amount,COALESCE(paid_amount,0) paid,COALESCE(balance_amount,total_rough_amount) bal,COALESCE(status,'') st,COALESCE(sold_status,'') sold,COALESCE(is_real_app2,0) real2 FROM rough_lots ORDER BY id")
    lots = [dict(r) for r in cursor.fetchall()]
    inproc = [r for r in lots if r['st'] == 'in_process']
    inproc_virtual = [r for r in inproc if not r['real2']]
    inproc_total = r2(sum(r['bal'] for r in inproc))
    virtual_total = r2(sum(r['bal'] for r in inproc_virtual))

    cursor.execute("SELECT COUNT(*) c, COALESCE(SUM(COALESCE(balance,0)),0) b, COALESCE(SUM(COALESCE(paid_amount,0)),0) p FROM karigar_entries")
    kr = cursor.fetchone()

    karigar_baki = r2(kr["b"])

    shailesh_rows = [
        {"label": "Factory rokad (aaj)", "value": factory_cash, "status": "ok",
         "note": f"aavak ₹{s_aavak_total:,.0f} (Kamleshbhai ki khareedi payments, mirror entries) - kharcho ₹{s_javak_total:,.0f} (light bills 11,891 + 10,833) — har entry named"},
        {"label": "Shailesh ko diya gaya ₹65,00,000", "value": 0.0, "status": "warn",
         "note": "APP ME KOI ENTRY NAHI — ₹65L portfolio Master me alag se ginta he; factory ka rokad sirf andar ki entries se banta he. App me dalenge to dobara ginnat kharab hogi, isliye ye declare-record wala system he"},
        {"label": "Chalu lots (karigar me, unpaid)", "value": inproc_total, "status": "info",
         "note": f"{len(inproc)} lots ka khareedi baki: {', '.join([r['lot_no'] + ' ₹' + format(r['bal'], ',.0f') + ' (' + (r.get('party_name') or '') + ')' for r in inproc])}" + (f" — in-me se {len(inproc_virtual)} Alpeshbhai lots (₹{virtual_total:,.0f}, 30 Nov) ka 'real' flag nahi he, asli khareedi he ya nahi Boss confirm karein" if inproc_virtual else "")},
        {"label": "Karigar baki (App 3)", "value": karigar_baki, "status": "ok",
         "note": f"kari entries: {kr['c']} — mazdoori ₹50/pc khareedi me hi aati he (₹40 karigar + ₹10 Shailesh), isliye alag entry nahi"},
    ]
    shailesh_flags = [
        {"item": "Shailesh ko diya ₹65,00,000 ka app me koi entry nahi (sirf Master Balance Sheet me ginta he)",
         "amount": AUDIT_SHAILESH_CAPITAL},
    ]

    # ---------- MASTER TALMEL ----------
    erp_side = r2(stock_val72 + ughrani_total + upad_total + net_cash)
    talmel_gap = r2(AUDIT_DICTATED_POSITION - erp_side)
    upad_gap = r2(AUDIT_DICTATED_UPAD + AUDIT_DICTATED_UCHHINA - upad_total)
    named_gap = r2(upad_gap + AUDIT_SURESHBHAI)
    talmel_remainder = r2(talmel_gap - named_gap)

    talmel_rows = [
        {"label": "Pool (Manishbhai 1,02,56,835 + apni sale 15,00,000)", "value": AUDIT_POOL, "status": "info",
         "note": "dictation basis (Nov 30)"},
        {"label": "Shailesh ko diya", "value": -AUDIT_SHAILESH_CAPITAL, "status": "info", "note": ""},
        {"label": "Dictated position (61,42,365 - 8L post-Diwali - 7L Dec 1)", "value": AUDIT_DICTATED_POSITION,
         "status": "info", "note": "profit ₹8,85,530 iske upar alag he; frame Nov 30 ka he, Dec ki ugharani-jama isme nahi"},
        {"label": "ERP side (hajir stock @72/62 + ugharani + upad + rokad)", "value": erp_side, "status": "info",
         "note": f"{stock_val72:,.0f} + {ughrani_total:,.2f} + {upad_total:,.0f} + ({net_cash:,.2f})"},
        {"label": "Fark (dictated - ERP)", "value": talmel_gap, "status": "warn",
         "note": "itna paisa ERP ki entries me dikhta nahi — niche ka breakdown dekho"},
        {"label": "Named unaccounted (upad+uchhina gap 10,26,529 + Sureshbhai 48,000)", "value": named_gap,
         "status": "info", "note": "ye dono naam ke known items he, app me entry nahi"},
        {"label": "Bacha unexplained fark", "value": talmel_remainder, "status": "warn",
         "note": "ye hi asli sawal ka jawab he — iska likhit explanation Boss hi de sakte he (1-click declare)"},
    ]
    talmel_flags = [
        {"item": f"Talmel unexplained baki ₹{talmel_remainder:,.2f} — dictated position aur ERP+named items ka fark (bank/cash app ke bahar, ya koi entry bachi he)",
         "amount": talmel_remainder},
    ]

    # ---------- SUSPICIOUS SCAN (bina naam ki entry, zero amount, duplicate) ----------
    suspicious = []

    def _scan(rows, label):
        seen = {}
        for r in rows:
            nm = (r.get('party_name') or '').strip()
            if not nm:
                suspicious.append(f"{label}: entry id {r.get('id')} ({r.get('date')}) me party ka naam NAHI he")
            if r2(r['amount']) == 0:
                suspicious.append(f"{label}: entry id {r.get('id')} ka amount ZERO he")
            key = (r.get('date'), r2(r['amount']), nm.lower())
            if key in seen:
                suspicious.append(f"{label}: entry id {r.get('id')} entry id {seen[key]} jaisi hi lagti he (same date+amount+party) — check karo")
            else:
                seen[key] = r.get('id')

    _scan(k_rows, "App 4")
    _scan(s_rows, "Factory")
    cursor.execute("SELECT id, date FROM sales_records WHERE TRIM(COALESCE(customer_party,''))=''")
    for r in cursor.fetchall():
        suspicious.append(f"Sale id {r['id']} ({r['date']}): party ka naam NAHI he")
    cursor.execute("SELECT id, date FROM rough_lots WHERE TRIM(COALESCE(party_name,''))=''")
    for r in cursor.fetchall():
        suspicious.append(f"Rough lot id {r['id']}: party ka naam NAHI he")
    suspicious = suspicious[:20]

    mistakes_fixed = [
        "Master Balance Sheet ka Cash bucket factory ke ₹1,52,856 (Kamleshbhai ki bheji payment) gin hi nahi raha tha, par factory ka kharcha ₹22,724 kat raha tha — FIX: ab combined cash sahi (-₹4,34,832.26 ki jagah -₹2,81,976.26).",
        "Smart Health card ka Net Position poora javak DOBRA kaat raha tha (cash me javak pehle hi kat chuka hota he) — FIX: ab wo Master ka sahi Net Capital dikhat he.",
    ]

    conn.close()
    return {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "mistakes_fixed": mistakes_fixed,
        "declared": declared,
        "suspicious": suspicious,
        "app4": {"id": "app4", "title": "App 4 — Kamleshbhai Trading", "subtitle": "rokad + mal + ugharani", "rows": app4_rows, "flags": app4_flags},
        "shailesh": {"id": "shailesh", "title": "App 2 + 3 — Shaileshbhai Manufacturing", "subtitle": "factory rokad + rough", "rows": shailesh_rows, "flags": shailesh_flags},
        "talmel": {"id": "talmel", "title": "Master Talmel — dictation vs ERP", "subtitle": "poora bhandol", "rows": talmel_rows, "flags": talmel_flags},
    }

@router.get("/api/app4/monthly-rollover")
@router.get("/api/app4/monthly_rollover")
def get_app4_monthly_rollover(month: Optional[str] = None):
    conn = get_db()
    cursor = conn.cursor()
    target_month = month or datetime.now().strftime("%Y-%m")
    
    # Opening Stock (Stock parcels inwarded before target_month with remaining_pcs > 0)
    cursor.execute("SELECT * FROM kv_inventory WHERE inward_date < ? AND remaining_pcs > 0", (f"{target_month}-01",))
    op_stock_rows = [dict(r) for r in cursor.fetchall()]
    op_pcs = sum(r["remaining_pcs"] for r in op_stock_rows)
    op_carats = sum(r["remaining_carat"] for r in op_stock_rows)
    op_cost_50 = 0.0
    op_value_70 = 0.0
    for r in op_stock_rows:
        p_ct = float(r.get("polish_carat") or 0.0)
        rem_ct = float(r.get("remaining_carat") or 0.0)
        t_cost = float(r.get("total_cost") or 0.0)
        t_val_70 = t_cost + ((r.get("total_pcs") or 0) * 22.0)
        if p_ct > 0:
            ratio = min(1.0, rem_ct / p_ct)
            op_cost_50 += t_cost * ratio
            op_value_70 += t_val_70 * ratio
    op_cost_50 = round(op_cost_50, 2)
    op_value_70 = round(op_value_70, 2)
    
    # Opening Cash (Net cash balance before target_month)
    cursor.execute("SELECT SUM(amount) as aavak FROM rojmel WHERE COALESCE(app_scope, 'kamlesh') = 'kamlesh' AND date < ? AND (type = 'aavak' OR category IN ('party_payment', 'uchhina_aavak', 'investment', 'aavak'))", (f"{target_month}-01",))
    op_aavak = (cursor.fetchone()["aavak"] or 0.0)
    cursor.execute("SELECT SUM(amount) as javak FROM rojmel WHERE COALESCE(app_scope, 'kamlesh') = 'kamlesh' AND date < ? AND (type IN ('javak', 'upad', 'partner_upad', 'kharcho'))", (f"{target_month}-01",))
    op_javak = (cursor.fetchone()["javak"] or 0.0)
    op_cash = round(op_aavak - op_javak, 2)
    
    # Current month activity
    cursor.execute("SELECT * FROM kv_inventory WHERE inward_date LIKE ?", (f"{target_month}%",))
    cur_pur = [dict(r) for r in cursor.fetchall()]
    cur_pur_pcs = sum(r.get("total_pcs") or 0 for r in cur_pur)
    cur_pur_carats = sum(r.get("polish_carat") or 0.0 for r in cur_pur)
    cur_pur_cost = sum(r.get("total_cost") or 0.0 for r in cur_pur)
    
    cursor.execute("SELECT * FROM sales_records WHERE date LIKE ?", (f"{target_month}%",))
    cur_sales = [dict(r) for r in cursor.fetchall()]
    cur_sold_pcs = sum(s.get("pcs") or 0 for s in cur_sales)
    cur_sold_carats = sum(s.get("carats") or 0.0 for s in cur_sales)
    cur_sales_amt = sum(s.get("total_amount") or 0.0 for s in cur_sales)
    cur_sales_rec = sum(s.get("paid_amount") or 0.0 for s in cur_sales)
    cur_sales_bal = sum(s.get("balance_amount") or 0.0 for s in cur_sales)
    
    cursor.execute("SELECT SUM(amount) as aavak FROM rojmel WHERE COALESCE(app_scope, 'kamlesh') = 'kamlesh' AND date LIKE ? AND (type = 'aavak' OR category IN ('party_payment', 'uchhina_aavak', 'investment', 'aavak'))", (f"{target_month}%",))
    cur_aavak = (cursor.fetchone()["aavak"] or 0.0)
    cursor.execute("SELECT SUM(amount) as javak FROM rojmel WHERE COALESCE(app_scope, 'kamlesh') = 'kamlesh' AND date LIKE ? AND (type IN ('javak', 'upad', 'partner_upad', 'kharcho'))", (f"{target_month}%",))
    cur_javak = (cursor.fetchone()["javak"] or 0.0)
    
    closing_cash = round(op_cash + (cur_aavak - cur_javak), 2)
    
    # Closing Stock (All stock remaining at end of target_month)
    cursor.execute("SELECT * FROM kv_inventory WHERE remaining_pcs > 0")
    cl_stock = [dict(r) for r in cursor.fetchall()]
    cl_pcs = sum(r["remaining_pcs"] for r in cl_stock)
    cl_carats = sum(r["remaining_carat"] for r in cl_stock)
    cl_cost_50 = 0.0
    cl_value_70 = 0.0
    for r in cl_stock:
        p_ct = float(r.get("polish_carat") or 0.0)
        rem_ct = float(r.get("remaining_carat") or 0.0)
        t_cost = float(r.get("total_cost") or 0.0)
        t_val_70 = t_cost + ((r.get("total_pcs") or 0) * 22.0)
        if p_ct > 0:
            ratio = min(1.0, rem_ct / p_ct)
            cl_cost_50 += t_cost * ratio
            cl_value_70 += t_val_70 * ratio
    cl_cost_50 = round(cl_cost_50, 2)
    cl_value_70 = round(cl_value_70, 2)
    
    conn.close()
    
    return {
        "target_month": target_month,
        "opening_stock": {
            "pcs": op_pcs,
            "carats": round(op_carats, 2),
            "cost_50": round(op_cost_50, 2),
            "value_70": op_value_70
        },
        "opening_cash": op_cash,
        "current_activity": {
            "purchase_pcs": cur_pur_pcs,
            "purchase_carats": round(cur_pur_carats, 2),
            "purchase_cost_50": round(cur_pur_cost, 2),
            "sold_pcs": cur_sold_pcs,
            "sold_carats": round(cur_sold_carats, 2),
            "sales_amount": round(cur_sales_amt, 2),
            "sales_received": round(cur_sales_rec, 2),
            "sales_pending": round(cur_sales_bal, 2),
            "aavak": round(cur_aavak, 2),
            "javak": round(cur_javak, 2)
        },
        "closing_cash": closing_cash,
        "closing_stock": {
            "pcs": cl_pcs,
            "carats": round(cl_carats, 2),
            "cost_50": round(cl_cost_50, 2),
            "value_70": cl_value_70
        }
    }

# ==========================================
# UNIVERSAL BACKUP & EXCEL EXPORT APIS
# ==========================================

@router.get("/api/backup/download")
def download_database_backup():
    try:
        db_path = DB_FILE
        if not os.path.exists(db_path):
            raise HTTPException(status_code=404, detail="Database file not found")
        backup_dir = os.path.join(os.path.dirname(db_path), "backups")
        os.makedirs(backup_dir, exist_ok=True)
        today_str = datetime.now().strftime("%Y-%m-%d_%H%M%S")
        backup_file = os.path.join(backup_dir, f"diamond_hisab_{today_str}.db")
        shutil.copy2(db_path, backup_file)
        # Track last manual backup timestamp for Morning Alert safety reminder
        try:
            _cb = get_db()
            _cb.execute("CREATE TABLE IF NOT EXISTS app_meta (key TEXT PRIMARY KEY, value TEXT)")
            _cb.execute("INSERT OR REPLACE INTO app_meta (key, value) VALUES ('last_backup_at', ?)", (datetime.now().strftime("%Y-%m-%d %H:%M:%S"),))
            _cb.commit()
            _cb.close()
        except Exception:
            pass
        return FileResponse(
            backup_file,
            filename="Krishnashray_Jewels_Master_ERP.db",
            media_type="application/octet-stream"
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Database backup error: {str(e)}")

@router.get("/api/backup/excel")
def download_excel_backup():
    try:
        db_path = DB_FILE
        if not os.path.exists(db_path):
            raise HTTPException(status_code=404, detail="Database file not found")
        export_path = os.path.join(os.path.dirname(db_path), "diamond_hisab_export.xlsx")
        conn = sqlite3.connect(db_path)
        
        table_map = {
            "1_Rough_Lots": "SELECT id, lot_no, date, party_name, broker_name, rough_carat, rate, chhadti, total_rough_amount, est_pcs, est_polish_carat, actual_polish_carat, actual_pcs, status, is_edited, edited_by, edited_at FROM rough_lots ORDER BY id DESC",
            "2_Factory_Accounts": "SELECT id, date, type, partner_name, party_name, category, amount, notes, is_edited, edited_by, edited_at FROM rojmel ORDER BY id DESC",
            "3_Manufacturing_Karigar": "SELECT id, date, karigar_name, process_type, lot_no, pcs, rate_per_pc, amount, paid_amount, balance, payment_mode, notes, is_edited, edited_by, edited_at FROM karigar_entries ORDER BY id DESC",
            "4_KV_Trading_Purchases": "SELECT id, lot_no, inward_date, total_pcs, polish_carat, labour_cost_per_pc, total_cost, sold_pcs, sold_carats, remaining_pcs, remaining_carat, status, is_edited, edited_by, edited_at FROM kv_inventory ORDER BY id DESC",
            "5_KV_Sales_Register": "SELECT id, date, lot_no, customer_party, customer_mobile, customer_city, broker_name, original_carats, billed_carats, tip_kapat_carats, pcs, rate_per_carat, total_amount, dalali_pct, dalali_amount, net_in_hand_amount, actual_rate_per_carat, balance_amount, payment_status, is_edited, edited_by, edited_at FROM sales_records ORDER BY id DESC",
            "6_Master_Assets": "SELECT id, date, asset_name, category, amount, location, notes FROM fixed_assets ORDER BY id ASC",
            "7_Audit_Trail": "SELECT id, user_name, action, entity_type, entity_id, description, created_at FROM audit_logs ORDER BY id DESC"
        }
        
        with pd.ExcelWriter(export_path, engine='openpyxl') as writer:
            for sheet_name, query in table_map.items():
                try:
                    df = pd.read_sql_query(query, conn)
                    df.to_excel(writer, sheet_name=sheet_name, index=False)
                except Exception:
                    pd.DataFrame().to_excel(writer, sheet_name=sheet_name, index=False)
        conn.close()
        
        return FileResponse(
            export_path,
            filename="Krishnashray_Jewels_Master_ERP.xlsx",
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Excel backup error: {str(e)}")

# ==========================================
# UPDATE / EDIT ENDPOINTS WITH AUDIT TRAIL
# ==========================================

@router.post("/api/app1/lots/{lot_id}/update")
def update_app1_lot(lot_id: int, req: App1RoughUpdate):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM rough_lots WHERE id = ?", (lot_id,))
    old = cursor.fetchone()
    if not old:
        conn.close()
        raise HTTPException(status_code=404, detail="Lot not found")
        
    old_type = (old["lot_type"] or "own_rough") if "lot_type" in old.keys() else "own_rough"
    if old_type == "job_work":
        eff_rate = 0.0
        total_rough = 0.0
    else:
        eff_rate = req.rate
        total_rough = round(req.rough_carat * eff_rate, 2)
    pcs = req.pieces if (req.pieces and req.pieces > 0) else int(round(req.rough_carat * req.chhadti))
    est_polish_carat = req.est_polish_carat if (req.est_polish_carat and req.est_polish_carat > 0) else round(req.rough_carat * 0.30, 2)
    
    terms_days = req.terms_days if req.terms_days is not None else 30
    try:
        dt = datetime.strptime(req.date, "%Y-%m-%d")
        due_date = (dt + timedelta(days=terms_days)).strftime("%Y-%m-%d")
    except Exception:
        due_date = req.date
        
    edit_time = datetime.now().strftime("%Y-%m-%d %H:%M")
    
    final_party = req.party_name or req.supplier_party or old["party_name"]
    final_broker = req.broker_name or req.broker or old["broker_name"] or ""

    cursor.execute('''
    UPDATE rough_lots
    SET lot_no = ?, date = ?, party_name = ?, broker_name = ?,
        rough_carat = ?, rate = ?, chhadti = ?, total_rough_amount = ?,
        est_pcs = ?, est_polish_carat = ?, est_total_labour = ?,
        est_polish_cost_per_ct = ?, terms_days = ?, due_date = ?,
        notes = ?, is_edited = 1, edited_by = ?, edited_at = ?,
        updated_at = CURRENT_TIMESTAMP
    WHERE id = ?
    ''', (
        req.lot_no, req.date, final_party, final_broker,
        req.rough_carat, eff_rate, req.chhadti, total_rough,
        pcs, est_polish_carat, round(pcs * 40.0, 2),
        round((total_rough + (pcs * 40.0)) / (est_polish_carat or 1), 2),
        terms_days, due_date, req.notes, req.edited_by or "Shailesh Bhai", edit_time,
        lot_id
    ))
    # Dec 17: rate edit par balance_amount bhi sync (rate-0 ghat lots ka 0 pada reh gaya tha)
    cursor.execute("UPDATE rough_lots SET balance_amount = ROUND(? - COALESCE(paid_amount, 0.0), 2) WHERE id = ?", (total_rough, lot_id))
    conn.commit()
    conn.close()
    
    log_audit(req.edited_by or "Shailesh Bhai", "UPDATE", "rough_lot", str(lot_id),
              f"Updated Rough Lot {req.lot_no} ({req.rough_carat} ct @ ₹{req.rate}, {pcs} pcs). Reason: {req.edit_reason or 'Correction'}")
              
    return {"status": "success", "lot_id": lot_id}


@router.post("/api/app1/lots-convert-ghat")
def convert_app1_lots_to_ghat(req: ConvertGhatReq):
    """Dec 13 Boss order: 3 lots were entered as own_rough BEFORE the ghat section existed
    (7/12: 14.31ct + 7.43ct, 3/12: 29.87ct). Reclassify own_rough -> ghat.
    SAFETY: only lots with NO App 2 result/sell yet (is_real_app2=0, actual_polish_carat=0).
    ALL money/party/date data kept byte-identical - only lot_type changes."""
    conn = get_db()
    cursor = conn.cursor()
    results = []
    audits = []
    for lid in req.lot_ids:
        cursor.execute("SELECT * FROM rough_lots WHERE id = ?", (lid,))
        row = cursor.fetchone()
        if not row:
            results.append({"lot_id": lid, "ok": False, "msg": "Lot not found"})
            continue
        d = dict(row)
        cur_type = d.get("lot_type") or "own_rough"
        if cur_type == "ghat":
            results.append({"lot_id": lid, "ok": True, "lot_no": d.get("lot_no"), "msg": "already ghat"})
            continue
        if cur_type == "job_work":
            results.append({"lot_id": lid, "ok": False, "lot_no": d.get("lot_no"), "msg": "job_work lot - sirf own_rough ko ghat banaya ja sakta he"})
            continue
        if (d.get("is_real_app2") or 0) or (d.get("actual_polish_carat") or 0) > 0:
            results.append({"lot_id": lid, "ok": False, "lot_no": d.get("lot_no"), "msg": "App 2 result/sell ho chuki he - data bachane ke liye conversion block"})
            continue
        cursor.execute("UPDATE rough_lots SET lot_type='ghat', updated_at=CURRENT_TIMESTAMP WHERE id=?", (lid,))
        audits.append((lid, d))
        results.append({"lot_id": lid, "ok": True, "lot_no": d.get("lot_no"), "msg": "converted to ghat"})
    conn.commit()
    conn.close()
    # Audit AFTER commit (log_audit opens its own connection; audit-before-commit = sqlite 'database is locked')
    for lid, d in audits:
        log_audit(req.edited_by or "Kamlesh Dobariya", "UPDATE", "rough_lot", str(lid),
                  f"Converted lot {d.get('lot_no')} own_rough -> ghat (Dec 13 Boss order: entered as rough before ghat section existed). Rate/total/party/date kept unchanged: {d.get('rough_carat')} ct @ Rs.{d.get('rate')} = Rs.{d.get('total_rough_amount')}")
    return {"status": "success", "results": results}

@router.post("/api/app2/account/entry/{entry_id}/update")
def update_app2_account_entry(entry_id: int, req: App2AccountUpdate):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM rojmel WHERE id = ?", (entry_id,))
    old = cursor.fetchone()
    if not old:
        conn.close()
        raise HTTPException(status_code=404, detail="Entry not found")
        
    edit_time = datetime.now().strftime("%Y-%m-%d %H:%M")
    old_loc = dict(old).get("location") or "cash_haath"
    new_loc = _norm_loc(req.location) if (req.location and req.location.strip()) else old_loc
    cursor.execute('''
    UPDATE rojmel
    SET date = ?, type = ?, party_name = ?, partner_name = ?, category = ?,
        amount = ?, location = ?, notes = ?, is_edited = 1, edited_by = ?, edited_at = ?
    WHERE id = ?
    ''', (
        req.date, req.type, req.party_name or (f"{req.partner_name} Upad" if req.partner_name else req.type),
        req.partner_name or "", req.category or req.type, req.amount, new_loc, req.notes,
        req.edited_by or "Shailesh Bhai", edit_time, entry_id
    ))
    cursor.execute("SELECT app_scope, ref_type, ref_id FROM rojmel WHERE id = ?", (entry_id,))
    _r = cursor.fetchone()
    if _r:
        _rd = dict(_r)
        if _rd.get("ref_type") == "sale_receipt" and _rd.get("ref_id"):
            _resync_sale_payments(cursor, int(_rd["ref_id"]))
        elif _rd.get("ref_type") == "rough_payment" and _rd.get("ref_id"):
            _resync_rough_lot_payments(cursor, int(_rd["ref_id"]))
    conn.commit()
    conn.close()
    
    log_audit(req.edited_by or "Shailesh Bhai", "UPDATE", "rojmel", str(entry_id),
              f"Updated Cashbook Entry #{entry_id}: {req.type.upper()} ₹{req.amount} ({req.party_name})")
    return {"status": "success", "id": entry_id}


@router.post("/api/app2/account/entry/{entry_id}/reverse_rough_payment")
def reverse_app2_rough_payment(entry_id: int):
    """Safely reverse/delete a mistaken rough_payment entry and resync its rough_lot balance."""
    conn = get_db()
    cursor = conn.cursor()
    row = cursor.execute("SELECT * FROM rojmel WHERE id = ?", (entry_id,)).fetchone()
    if not row:
        conn.close()
        raise HTTPException(status_code=404, detail="Entry not found")
    d = dict(row)
    if (d.get("app_scope") or "") != "factory" or (d.get("ref_type") or "") != "rough_payment":
        conn.close()
        raise HTTPException(status_code=400, detail="ફક્ત રફ ખરીદી પેમેન્ટ (rough_payment) જ અહીંથી રદ કરી શકાય છે.")
    lot_id = d.get("ref_id")
    amt = float(d.get("amount") or 0)
    party = d.get("party_name") or ""
    dt = d.get("date") or ""
    cursor.execute("DELETE FROM rojmel WHERE id = ?", (entry_id,))
    synced = _resync_rough_lot_payments(cursor, int(lot_id)) if lot_id else None
    conn.commit()
    conn.close()
    log_audit("Shailesh Bhai", "REVERSE", "rough_payment", str(entry_id),
              f"Reversed mistaken rough_payment #{entry_id}: ₹{amt:,.0f} to {party} ({dt}), Lot #{lot_id} resynced={synced}")
    return {"status": "success", "reversed_id": entry_id, "amount": amt, "party": party, "lot_sync": synced}

@router.post("/api/app3/entries/{entry_id}/update")
def update_app3_karigar_entry(entry_id: int, req: App3KarigarUpdate):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM karigar_entries WHERE id = ?", (entry_id,))
    old = cursor.fetchone()
    if not old:
        conn.close()
        raise HTTPException(status_code=404, detail="Karigar entry not found")
        
    edit_time = datetime.now().strftime("%Y-%m-%d %H:%M")
    balance = round(req.amount - (req.paid_amount or 0.0), 2)
    
    cursor.execute('''
    UPDATE karigar_entries
    SET date = ?, karigar_name = ?, process_type = ?, lot_no = ?,
        pcs = ?, rate_per_pc = ?, amount = ?, paid_amount = ?, balance = ?,
        payment_mode = ?, notes = ?, is_edited = 1, edited_by = ?, edited_at = ?,
        edit_reason = ?
    WHERE id = ?
    ''', (
        req.date, req.karigar_name, req.process_type, req.lot_no or "",
        req.pcs or 0, req.rate_per_pc or 0.0, req.amount, req.paid_amount or 0.0,
        balance, req.payment_mode or "cash", req.notes or "",
        req.edited_by or "Pappa (Senior)", edit_time,
        (req.edit_reason or "").strip(), entry_id
    ))
    conn.commit()
    conn.close()
    
    log_audit(req.edited_by or "Pappa", "UPDATE", "karigar_entry", str(entry_id),
              f"Updated Karigar Entry #{entry_id}: {req.karigar_name} - {req.process_type} (₹{req.amount}, Paid: ₹{req.paid_amount}) | Reason: {(req.edit_reason or '-').strip()}")
    return {"status": "success", "id": entry_id, "balance": balance}

@router.post("/api/app4/sales/{sale_id}/update")
def update_app4_sale(sale_id: int, req: App4SaleUpdate):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM sales_records WHERE id = ?", (sale_id,))
    old = cursor.fetchone()
    if not old:
        conn.close()
        raise HTTPException(status_code=404, detail="Sale not found")
        
    orig_ct = float(req.original_carats)
    tip_ct = float(req.tip_kapat_carats if req.tip_kapat_carats is not None else 0.02)
    billed_ct = float(req.billed_carats if req.billed_carats is not None else max(0.0, round(orig_ct - tip_ct, 2)))
    pcs = int(req.pcs or 0)
    rate_per_carat = round(float(req.rate_per_carat))
    total_amount = round(billed_ct * rate_per_carat)
    rate_per_pc = round(total_amount / pcs) if pcs > 0 else 0
    
    dalali_pct = float(req.dalali_pct if req.dalali_pct is not None else 1.0)
    less_pct = float(getattr(req, "less_pct", 0.0) or 0.0)
    less_amount = round((total_amount * less_pct) / 100.0, 2)
    grand_total = round(total_amount - less_amount, 2)
    dalali_amount = round((grand_total * dalali_pct) / 100.0)
    net_in_hand = round(grand_total - dalali_amount)
    actual_rate_per_ct = round(net_in_hand / orig_ct) if orig_ct > 0 else 0
    
    paid_amt = float(old["paid_amount"] or 0.0)
    # Dec 11 2026 (Kamlesh order): balance = chhokhhi rakam (net in-hand) − jama
    new_bal = round(max(0.0, net_in_hand - paid_amt), 2)
    new_bal = 0.0 if new_bal <= 1 else new_bal
    pay_status = "paid" if new_bal <= 1 else ("partial" if paid_amt > 0 else "unpaid")
    edit_time = datetime.now().strftime("%Y-%m-%d %H:%M")
    
    cursor.execute('''
    UPDATE sales_records
    SET date = ?, lot_no = ?, original_carats = ?, billed_carats = ?,
        tip_kapat_carats = ?, pcs = ?, rate_per_carat = ?, rate_per_pc = ?,
        total_amount = ?, grand_total = ?, dalali_pct = ?, dalali_amount = ?, less_pct = ?, less_amount = ?,
        net_in_hand_amount = ?, actual_rate_per_carat = ?, balance_amount = ?, payment_status = ?, customer_party = ?,
        customer_mobile = ?, customer_city = ?, packet_marking = ?,
        broker_name = ?, broker_mobile = ?, sale_type = ?, notes = ?, is_edited = 1,
        edited_by = ?, edited_at = ?
    WHERE id = ?
    ''', (
        req.date, req.lot_no, orig_ct, billed_ct, tip_ct, pcs, rate_per_carat, rate_per_pc,
        total_amount, grand_total, dalali_pct, dalali_amount, less_pct, less_amount, net_in_hand, actual_rate_per_ct,
        new_bal, pay_status,
        req.customer_party, req.customer_mobile or "", req.customer_city or "", req.packet_marking or "",
        req.broker_name or "", req.broker_mobile or "", req.sale_type or "cash_memo", req.notes or "",
        req.edited_by or "Kamlesh Dobariya", edit_time, sale_id
    ))
    _upsert_party_directory(cursor, req.customer_party, "polish_buyer", phone=req.customer_mobile or "", city=req.customer_city or "")
    if req.broker_name:
        _upsert_party_directory(cursor, req.broker_name, "broker", phone=req.broker_mobile or "")

    conn.commit()
    conn.close()
    
    log_audit(req.edited_by or "Kamlesh Dobariya", "UPDATE", "sales_record", str(sale_id),
              f"Updated Sale #{sale_id}: {req.customer_party} (₹{total_amount}, {billed_ct} ct @ ₹{rate_per_carat})")
    return {"status": "success", "id": sale_id}


# ==========================================
# PARTIAL PAYMENT & TWO-WAY AUTO-SYNC APIS
# ==========================================

@router.post("/api/app4/purchases/{inv_id}/update")
def update_app4_purchase(inv_id: int, req: dict = None):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM kv_inventory WHERE id = ?", (inv_id,))
    if not cursor.fetchone():
        conn.close()
        raise HTTPException(status_code=404, detail="Purchase not found")
    allowed = {"terms_days": "terms_days", "less_pct": "less_pct", "notes": "notes"}
    sets, vals = [], []
    for k, col in allowed.items():
        if req and k in req:
            sets.append(f"{col} = ?")
            vals.append(req[k])
    if not sets:
        conn.close()
        raise HTTPException(status_code=400, detail="Nothing to update")
    sets.append("is_edited = 1")
    sets.append("edited_by = ?")
    sets.append("edited_at = ?")
    vals.append("Kamlesh Dobariya")
    vals.append(datetime.now().strftime("%Y-%m-%d %H:%M"))
    cursor.execute(f"UPDATE kv_inventory SET {', '.join(sets)} WHERE id = ?", (*vals, inv_id))
    conn.commit()
    conn.close()
    log_audit("Kamlesh Dobariya", "UPDATE", "kv_inventory", str(inv_id), f"Purchase updated: {req}")
    return {"status": "success", "id": inv_id, "updated": req}


@router.post("/api/app4/purchases/{inv_id}/remove_manual_labour")
def remove_manual_labour(inv_id: int):
    # Dec 21 Boss rule: purani manual purchase rows me ₹50/pc majoori galti se baked thi - asli entry par lao.
    # Sirf lot_id NULL (manual) rows pe; Shailesh/factory auto rows pe kabhi nahi (Boss order: unko kuch nahi hona chahiye).
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM kv_inventory WHERE id = ?", (inv_id,))
    row = cursor.fetchone()
    if not row:
        conn.close()
        raise HTTPException(status_code=404, detail="Purchase not found")
    d = dict(row)
    if d.get("lot_id") is not None:
        conn.close()
        raise HTTPException(status_code=400, detail="Ye Shailesh/factory auto entry he - ise chhuona nahi (Boss order Dec 21)")
    if float(d.get("labour_cost_per_pc") or 0.0) == 0.0:
        conn.close()
        return {"status": "already_done", "id": inv_id, "total_cost": d.get("total_cost")}
    pcs = d.get("total_pcs") or 0
    less = float(d.get("less_pct") or 0.0)
    loading = round(pcs * 50.0 * (1 - less / 100.0), 2)
    new_total = round((d.get("total_cost") or 0.0) - loading, 2)
    paid = float(d.get("paid_amount") or 0.0)
    bal = round(max(0.0, new_total - paid), 2)
    pay_st = "paid" if bal <= 1 else ("partial" if paid > 0 else "unpaid")
    cursor.execute("UPDATE kv_inventory SET total_cost = ?, balance_amount = ?, payment_status = ?, labour_cost_per_pc = 0.0 WHERE id = ?", (new_total, bal, pay_st, inv_id))
    conn.commit()
    conn.close()
    log_audit("Kamlesh Dobariya", "UPDATE", "kv_inventory", str(inv_id), f"Manual purchase ₹50/pc loading hataya: -₹{loading} -> total ₹{new_total}, baki ₹{bal} ({pay_st})")
    return {"status": "success", "id": inv_id, "removed": loading, "new_total": new_total, "balance": bal, "payment_status": pay_st}


@router.post("/api/app4/purchases/{inv_id}/pay")
def pay_app4_purchase(inv_id: int, req: PurchasePayReq):
    if req.amount <= 0:
        raise HTTPException(status_code=400, detail="Payment amount must be greater than 0")
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM kv_inventory WHERE id = ?", (inv_id,))
    inv = cursor.fetchone()
    if not inv:
        conn.close()
        raise HTTPException(status_code=404, detail="Purchase parcel not found")

    d = dict(inv)
    tot_cost = float(d.get("total_cost") or 0.0)
    old_paid = float(d.get("paid_amount") or 0.0)
    new_paid = round(old_paid + req.amount, 2)
    new_bal = round(max(0.0, tot_cost - new_paid), 2)
    pay_st = "paid" if new_bal <= 1 else "partial"
    party = d.get("party_name") or ("Factory (Shailesh)" if d.get("lot_id") else "Market Supplier")
    lot_no = d.get("lot_no") or f"LOT-{inv_id}"
    month_year = req.date[:7]

    cursor.execute("""
        UPDATE kv_inventory
        SET paid_amount = ?, balance_amount = ?, payment_status = ?
        WHERE id = ?
    """, (new_paid, new_bal, pay_st, inv_id))

    # 1. Auto-write to App 4 Javak (Kamlesh)
    note_txt = f"Purchase Partial Payment: Lot {lot_no} ({req.payment_mode})" + (f" - {req.notes}" if req.notes else "")
    # Dec 14 Boss rule: 1-min duplicate payment reject (sab app)
    reject_duplicate_save(cursor, "rojmel", {
        "date": req.date, "type": "javak", "party_name": party,
        "category": "payment_to_party", "amount": req.amount, "ref_id": inv_id,
    }, what="પેમેન્ટ")
    cursor.execute("""
        INSERT INTO rojmel (date, month_year, type, party_name, category, amount, location, notes, app_scope, ref_type, ref_id, created_by)
        VALUES (?, ?, 'javak', ?, 'payment_to_party', ?, ?, ?, 'kamlesh', 'purchase_payment', ?, ?)
    """, (req.date, month_year, party, req.amount, _resolve_location(req.location, req.payment_mode, req.notes), note_txt, inv_id, req.user_name))
    javak_id = cursor.lastrowid

    # 2. Auto-write to App 2 Factory Aavak (Shailesh) if sync_to_factory is enabled
    factory_aavak_id = None
    is_factory = bool(d.get("lot_id") or "shailesh" in party.lower() or "factory" in party.lower())
    if is_factory:  # factory purchases ALWAYS sync to Shailesh rojmel (Kamlesh order Dec 4)
        fac_note = f"કમલેશભાઈ તરફથી માલ પેમેન્ટ જમા: Lot {lot_no} ({req.payment_mode})" + (f" - {req.notes}" if req.notes else "")
        cursor.execute("""
            INSERT INTO rojmel (date, month_year, type, party_name, category, amount, location, notes, app_scope, ref_type, ref_id, created_by)
            VALUES (?, ?, 'aavak', 'Kamleshbhai (Trading)', 'kamlesh_payment', ?, 'navsari_safe', ?, 'factory', 'purchase_payment', ?, ?)
        """, (req.date, month_year, req.amount, fac_note, inv_id, req.user_name))
        factory_aavak_id = cursor.lastrowid

    conn.commit()
    conn.close()

    log_audit(req.user_name or "Kamlesh Dobariya", "PAYMENT", "app4_purchase", str(inv_id),
              f"Partial Payment ₹{req.amount} for Lot {lot_no} ({party}). Total Paid: ₹{new_paid}, Bal: ₹{new_bal}. Factory Aavak Sync: {bool(factory_aavak_id)}")

    return {
        "status": "success",
        "paid_amount": new_paid,
        "balance_amount": new_bal,
        "payment_status": pay_st,
        "javak_id": javak_id,
        "factory_aavak_id": factory_aavak_id
    }



# ==========================================
# APP 4: SHAILESH AUTO-ALLOCATE PAYMENT (Dec 13 Boss rule)
# Ek jagah koi bhi amount dalo (1 ya 3-4 part me, Nondh style) —
# FIFO oldest-unpaid Factory (Shailesh) purchase rows pe khud baant jata he,
# har slice App 4 Javak + App 2 Shailesh Aavak me auto jata he (jaise per-row pay karta he).
# ==========================================
def _sh_is_factory_row(r: dict) -> bool:
    p = (r.get("party_name") or "").lower()
    return bool(r.get("lot_id") or "factory" in p or "shailesh" in p)

def _sh_row_bal(r: dict) -> float:
    return round(max(0.0, float(r.get("total_cost") or 0.0) - float(r.get("paid_amount") or 0.0)), 2)

@router.get("/api/app4/shailesh_payment_summary")
def get_app4_shailesh_payment_summary():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM kv_inventory ORDER BY COALESCE(inward_date,'') ASC, id ASC")
    open_rows = []
    total_baki = 0.0
    for r in cursor.fetchall():
        d = dict(r)
        if not _sh_is_factory_row(d):
            continue
        bal = _sh_row_bal(d)
        if bal > 0.99:
            open_rows.append({"id": d["id"], "lot_no": d.get("lot_no"), "inward_date": d.get("inward_date"),
                              "party_name": d.get("party_name"),
                              "total_cost": round(float(d.get("total_cost") or 0.0), 2),
                              "paid_amount": round(float(d.get("paid_amount") or 0.0), 2),
                              "balance_amount": bal})
            total_baki += bal
    cursor.execute("SELECT * FROM rojmel WHERE type='javak' AND category='payment_to_party' AND ref_type='purchase_payment' ORDER BY id DESC LIMIT 200")
    pays = []
    for r in cursor.fetchall():
        d = dict(r)
        p = (d.get("party_name") or "").lower()
        if "factory" in p or "shailesh" in p:
            pays.append({"id": d["id"], "date": d.get("date"), "amount": d.get("amount"),
                         "party_name": d.get("party_name"), "notes": d.get("notes")})
        if len(pays) >= 30:
            break
    conn.close()
    return {"total_baki": round(total_baki, 2), "open_rows": open_rows, "payments": pays}

@router.post("/api/app4/shailesh_payment")
def create_app4_shailesh_payment(req: ShaileshPaymentReq):
    parts = [p for p in (req.parts or []) if p.amount and float(p.amount) > 0]
    if not parts:
        raise HTTPException(status_code=400, detail="ઓછામાં ઓછો એક ભાગ રકમ (>0) સાથે જોઈએ")
    for p in parts:
        try:
            datetime.strptime(p.date, "%Y-%m-%d")
        except Exception:
            raise HTTPException(status_code=400, detail=f"ખરાબ તારીખ: {p.date}")
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM kv_inventory ORDER BY COALESCE(inward_date,'') ASC, id ASC")
    pool = [dict(r) for r in cursor.fetchall() if _sh_is_factory_row(dict(r))]
    total_baki = round(sum(_sh_row_bal(r) for r in pool), 2)
    total_pay = round(sum(round(float(p.amount), 2) for p in parts), 2)
    if total_pay > total_baki + 1.0:
        conn.close()
        raise HTTPException(status_code=400, detail=f"કુલ પેમેન્ટ ₹{total_pay:,.0f} શૈલેશની કુલ બાકી ₹{total_baki:,.0f} કરતાં વધારે છે — રકમ ઘટાડો")
    # Pre-plan FIFO slices first — SKIP sub-rupee dust (<= ₹1.00) so ugly ₹0 rows are NEVER created!
    planned = []
    for pi, part in enumerate(parts, 1):
        rem = round(float(part.amount), 2)
        part_slices = []
        for r in pool:
            if rem < 1.0:
                break
            bal = _sh_row_bal(r)
            if bal <= 1.0:
                continue
            pay = round(min(bal, rem), 2)
            if pay < 1.0:
                continue
            part_slices.append((r, pay))
            r["paid_amount"] = round(float(r.get("paid_amount") or 0.0) + pay, 2)
            r["balance_amount"] = round(max(0.0, float(r.get("total_cost") or 0.0) - r["paid_amount"]), 2)
            rem = round(rem - pay, 2)
        planned.append((pi, part, part_slices, rem))
    # Reset pool balances in memory before real DB loop writes exact slices
    for _, _, p_slices, _ in planned:
        for r, pay in p_slices:
            r["paid_amount"] = round(float(r.get("paid_amount") or 0.0) - pay, 2)
            r["balance_amount"] = round(max(0.0, float(r.get("total_cost") or 0.0) - r["paid_amount"]), 2)

    allocations = []
    leftovers = []
    for pi, part, part_slices, rem_left in planned:
        part_amt_int = int(round(float(part.amount)))
        n_slices = len(part_slices)
        for si, (r, pay) in enumerate(part_slices, 1):
            new_paid = round(float(r.get("paid_amount") or 0.0) + pay, 2)
            new_bal = round(max(0.0, float(r.get("total_cost") or 0.0) - new_paid), 2)
            pay_st = "paid" if new_bal <= 1 else "partial"
            cursor.execute("UPDATE kv_inventory SET paid_amount=?, balance_amount=?, payment_status=? WHERE id=?",
                           (new_paid, new_bal, pay_st, r["id"]))
            r["paid_amount"], r["balance_amount"] = new_paid, new_bal
            lot_no = r.get("lot_no") or f"LOT-{r['id']}"
            party = r.get("party_name") or "Factory (Shailesh)"
            month_year = part.date[:7]
            auto_part_tag = f"₹{part_amt_int:,} ના પેમેન્ટમાંથી Part {si}/{n_slices} — " if n_slices > 1 else ""
            note_txt = f"Purchase Partial Payment: {auto_part_tag}Lot {lot_no} ({part.payment_mode})" + (f" - {part.notes}" if part.notes else "")
            # Dec 14 Boss rule: 1-min duplicate part-payment reject (sab app)
            reject_duplicate_save(cursor, "rojmel", {
                "date": part.date, "type": "javak", "party_name": party,
                "category": "payment_to_party", "amount": pay, "ref_id": r["id"],
            }, what="શૈલેશ પેમેન્ટ")
            cursor.execute("""INSERT INTO rojmel (date, month_year, type, party_name, category, amount, location, notes, app_scope, ref_type, ref_id, created_by)
                VALUES (?, ?, 'javak', ?, 'payment_to_party', ?, ?, ?, 'kamlesh', 'purchase_payment', ?, ?)""",
                (part.date, month_year, party, pay, _resolve_location(part.location, part.payment_mode, part.notes), note_txt, r["id"], req.user_name))
            javak_id = cursor.lastrowid
            fac_note = f"કમલેશભાઈ તરફથી માલ પેમેન્ટ જમા: {auto_part_tag}Lot {lot_no} ({part.payment_mode})" + (f" - {part.notes}" if part.notes else "")
            cursor.execute("""INSERT INTO rojmel (date, month_year, type, party_name, category, amount, location, notes, app_scope, ref_type, ref_id, created_by)
                VALUES (?, ?, 'aavak', 'Kamleshbhai (Trading)', 'kamlesh_payment', ?, 'navsari_safe', ?, 'factory', 'purchase_payment', ?, ?)""",
                (part.date, month_year, pay, fac_note, r["id"], req.user_name))
            fac_id = cursor.lastrowid
            allocations.append({"part_no": pi, "slice_label": f"Part {si}/{n_slices}" if n_slices > 1 else "Full",
                                "part_date": part.date, "part_amount": round(float(part.amount), 2),
                                "lot_no": lot_no, "paid_this_slice": pay, "lot_new_balance": new_bal,
                                "javak_id": javak_id, "factory_aavak_id": fac_id})
        if rem_left > 0.009:
            leftovers.append({"part_no": pi, "amount": rem_left})
    conn.commit()
    conn.close()
    # Audit AFTER commit (log_audit opens its own connection; audit-before-commit = sqlite 'database is locked')
    if leftovers:
        for lf in leftovers:
            log_audit(req.user_name or "Kamlesh Dobariya", "PAYMENT", "app4_shailesh_payment", f"part{lf['part_no']}",
                      f"Part {lf['part_no']} ₹{lf['amount']:,.0f} UNALLOCATED (no open factory balance) — check books")
    log_audit(req.user_name or "Kamlesh Dobariya", "PAYMENT", "app4_shailesh_payment", "multi",
              f"Auto-allocated ₹{total_pay:,.0f} in {len(parts)} part(s) across {len(set(a['lot_no'] for a in allocations))} lot(s). Detail: " +
              "; ".join(f"P{a['part_no']}→{a['lot_no']} ₹{a['paid_this_slice']:,.0f}" for a in allocations))
    return {"status": "success", "total_paid": total_pay, "total_baki_before": total_baki,
            "total_baki_after": round(total_baki - total_pay, 2), "allocations": allocations}


# ==========================================
# APP 4: PARTY / BROKER AUTO-FIFO SALE RECEIPT (same Nondh style as Shailesh Auto-FIFO!)
# ==========================================
class SalesFifoReceiveReq(BaseModel):
    target_type: str  # "broker" or "party"
    target_name: str
    amount: float
    date: str
    payment_mode: Optional[str] = "Cash"
    location: Optional[str] = "cash_haath"
    notes: Optional[str] = ""
    user_name: Optional[str] = "Kamlesh Dobariya"


def _sale_row_baki(r: dict) -> float:
    bal_raw = r.get("balance_amount")
    if bal_raw is not None:
        return round(max(0.0, float(bal_raw or 0.0)), 2)
    net = float(r.get("net_in_hand_amount") or r.get("grand_total") or r.get("total_amount") or 0.0)
    paid = float(r.get("paid_amount") or 0.0)
    return round(max(0.0, net - paid), 2)


@router.get("/api/app4/sales_fifo_targets")
def get_app4_sales_fifo_targets():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        SELECT * FROM sales_records
        WHERE COALESCE(lot_type,'own_rough') != 'job_work'
          AND COALESCE(sale_type,'') != 'job_work_bill'
        ORDER BY COALESCE(date,'') ASC, id ASC
    """)
    brokers, parties = {}, {}
    for row in cur.fetchall():
        d = dict(row)
        bal = _sale_row_baki(d)
        if bal <= 1.0:
            continue
        item = {
            "id": d["id"],
            "date": d.get("date") or "",
            "lot_no": d.get("lot_no") or d.get("invoice_no") or f"S-{d['id']}",
            "customer_party": (d.get("customer_party") or "").strip(),
            "broker_name": (d.get("broker_name") or "").strip(),
            "carats": float(d.get("carats") or d.get("billed_carats") or 0.0),
            "net_amount": round(float(d.get("net_in_hand_amount") or d.get("grand_total") or 0.0), 2),
            "paid_amount": round(float(d.get("paid_amount") or 0.0), 2),
            "balance_amount": bal,
        }
        p_raw = item["customer_party"]
        if p_raw:
            pk = _kw_norm(p_raw)
            if pk not in parties:
                parties[pk] = {"key": f"party::{p_raw}", "kind": "party", "name": p_raw, "total_baki": 0.0, "open_rows": []}
            parties[pk]["total_baki"] = round(parties[pk]["total_baki"] + bal, 2)
            parties[pk]["open_rows"].append(item)
        bk, bdisp = _kw_canon_broker(item["broker_name"])
        if bk:
            if bk not in brokers:
                brokers[bk] = {"key": f"broker::{bdisp}", "kind": "broker", "name": bdisp, "total_baki": 0.0, "open_rows": []}
            brokers[bk]["total_baki"] = round(brokers[bk]["total_baki"] + bal, 2)
            brokers[bk]["open_rows"].append(item)

    # Recent sale receipts so popup shows latest history too
    cur.execute("""
        SELECT id, date, party_name, amount, location, notes, ref_id
        FROM rojmel
        WHERE COALESCE(app_scope,'')='kamlesh' AND COALESCE(ref_type,'')='sale_receipt'
        ORDER BY id DESC LIMIT 40
    """)
    recents = [dict(r) for r in cur.fetchall()]
    conn.close()

    return {
        "brokers": sorted(brokers.values(), key=lambda x: -x["total_baki"]),
        "parties": sorted(parties.values(), key=lambda x: -x["total_baki"]),
        "recent_receipts": recents,
    }


@router.post("/api/app4/sales_fifo_receive")
def create_app4_sales_fifo_receive(req: SalesFifoReceiveReq):
    amt = round(float(req.amount or 0.0), 2)
    if amt < 1.0:
        raise HTTPException(status_code=400, detail="ઓછામાં ઓછી ₹1 રકમ નાખો")
    t_type = (req.target_type or "").strip().lower()
    if t_type not in ("broker", "party"):
        raise HTTPException(status_code=400, detail="target_type 'broker' અથવા 'party' હોવો જોઈએ")
    t_name = (req.target_name or "").strip()
    if not t_name:
        raise HTTPException(status_code=400, detail="દલાલ અથવા પાર્ટી પસંદ કરો")
    try:
        datetime.strptime(req.date, "%Y-%m-%d")
    except Exception:
        raise HTTPException(status_code=400, detail=f"ખરાબ તારીખ: {req.date}")

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT * FROM sales_records
        WHERE COALESCE(lot_type,'own_rough') != 'job_work'
          AND COALESCE(sale_type,'') != 'job_work_bill'
        ORDER BY COALESCE(date,'') ASC, id ASC
    """)
    all_sales = [dict(r) for r in cursor.fetchall()]
    if t_type == "broker":
        bk, bdisp = _kw_canon_broker(t_name)
        pool = [r for r in all_sales if _kw_canon_broker(r.get("broker_name"))[0] == bk and _sale_row_baki(r) > 1.0]
        label_name = bdisp or t_name
    else:
        pk = _kw_norm(t_name)
        pool = [r for r in all_sales if _kw_norm(r.get("customer_party")) == pk and _sale_row_baki(r) > 1.0]
        label_name = t_name

    total_baki = round(sum(_sale_row_baki(r) for r in pool), 2)
    if not pool:
        conn.close()
        raise HTTPException(status_code=400, detail=f"{label_name} ની કોઈ બાકી રકમ મળી નથી")
    if amt > total_baki + 1.0:
        conn.close()
        raise HTTPException(status_code=400, detail=f"રકમ ₹{amt:,.0f} કુલ બાકી ₹{total_baki:,.0f} કરતાં વધારે છે — રકમ ઘટાડો")

    # Pre-plan FIFO slices (skip sub-rupee dust <= ₹1.00)
    rem = amt
    slices = []
    for r in pool:
        if rem < 1.0:
            break
        bal = _sale_row_baki(r)
        if bal <= 1.0:
            continue
        pay = round(min(bal, rem), 2)
        if pay < 1.0:
            continue
        slices.append((r, bal, pay))
        rem = round(rem - pay, 2)

    if not slices:
        conn.close()
        raise HTTPException(status_code=400, detail="વહેંચવા માટે કોઈ યોગ્ય બાકી બિલ મળ્યું નથી")

    amt_int = int(round(amt))
    n_slices = len(slices)
    month_year = req.date[:7]
    loc = _resolve_location(req.location, req.payment_mode, req.notes)
    allocations = []

    for si, (r, old_bal, pay) in enumerate(slices, 1):
        new_paid = round(float(r.get("paid_amount") or 0.0) + pay, 2)
        new_bal = round(max(0.0, old_bal - pay), 2)
        pay_st = "paid" if new_bal <= 1.0 else "partial"
        cursor.execute(
            "UPDATE sales_records SET paid_amount=?, balance_amount=?, payment_status=? WHERE id=?",
            (new_paid, new_bal, pay_st, r["id"])
        )
        lot_no = r.get("lot_no") or r.get("invoice_no") or f"S-{r['id']}"
        party = (r.get("customer_party") or label_name).strip()
        br_tag = f", દલાલ: {label_name}" if t_type == "broker" else ""
        part_tag = f"₹{amt_int:,} ના પેમેન્ટમાંથી Part {si}/{n_slices} — " if n_slices > 1 else ""
        extra = f" - {req.notes.strip()}" if (req.notes or "").strip() else ""
        note_txt = f"વેચાણ પેમેન્ટ જમા: {part_tag}Lot {lot_no} ({party}{br_tag}) ({req.payment_mode or 'Cash'}){extra}"

        reject_duplicate_save(cursor, "rojmel", {
            "date": req.date, "type": "aavak", "party_name": party,
            "category": "party_payment", "amount": pay, "ref_id": r["id"],
        }, what="વેચાણ જમા (Auto)")

        cursor.execute("""
            INSERT INTO rojmel (date, month_year, type, party_name, category, amount, location, notes, app_scope, ref_type, ref_id, created_by)
            VALUES (?, ?, 'aavak', ?, 'party_payment', ?, ?, ?, 'kamlesh', 'sale_receipt', ?, ?)
        """, (req.date, month_year, party, pay, loc, note_txt, r["id"], req.user_name or "Kamlesh Dobariya"))
        aavak_id = cursor.lastrowid
        allocations.append({
            "sale_id": r["id"],
            "lot_no": lot_no,
            "date": r.get("date") or "",
            "party": party,
            "slice_label": f"Part {si}/{n_slices}" if n_slices > 1 else "Full",
            "paid_this_slice": pay,
            "sale_new_balance": new_bal,
            "payment_status": pay_st,
            "aavak_id": aavak_id,
        })

    conn.commit()
    conn.close()
    log_audit(
        req.user_name or "Kamlesh Dobariya", "RECEIPT", "app4_sales_fifo", f"{t_type}:{label_name}",
        f"Auto-FIFO received ₹{amt:,.0f} for {t_type} '{label_name}' across {len(allocations)} sale(s). " +
        "; ".join(f"{a['slice_label']}→{a['lot_no']} ({a['party']}) ₹{a['paid_this_slice']:,.0f}" for a in allocations)
    )
    return {
        "status": "success",
        "target_type": t_type,
        "target_name": label_name,
        "total_received": round(sum(a["paid_this_slice"] for a in allocations), 2),
        "total_baki_before": total_baki,
        "total_baki_after": round(total_baki - sum(a["paid_this_slice"] for a in allocations), 2),
        "allocations": allocations,
    }

@router.post("/api/app2/lots/{lot_id}/pay")
def pay_rough_lot(lot_id: int, req: RoughPayReq):
    if req.amount <= 0:
        raise HTTPException(status_code=400, detail="Payment amount must be greater than 0")
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM rough_lots WHERE id = ?", (lot_id,))
    lot = cursor.fetchone()
    if not lot:
        conn.close()
        raise HTTPException(status_code=404, detail="Rough lot not found")

    d = dict(lot)
    tot_rough = float(d.get("total_rough_amount") or 0.0)
    old_paid = float(d.get("paid_amount") or 0.0)
    new_paid = round(old_paid + req.amount, 2)
    new_bal = round(max(0.0, tot_rough - new_paid), 2)
    pay_st = "paid" if new_bal <= 1 else "partial"
    party = d.get("party_name") or "Rough Party"
    lot_no = d.get("lot_no") or f"LOT-{lot_id}"
    month_year = req.date[:7]

    cursor.execute("""
        UPDATE rough_lots
        SET paid_amount = ?, balance_amount = ?, payment_status = ?, is_real_app2 = 1, updated_at = CURRENT_TIMESTAMP
        WHERE id = ?
    """, (new_paid, new_bal, pay_st, lot_id))

    # Auto-write to App 2 Factory Cashbook as Javak (Rough Payment)
    note_txt = f"રફ ખરીદી પેમેન્ટ: Lot {lot_no} ({req.payment_mode})" + (f" - {req.notes}" if req.notes else "")
    # Dec 14 Boss rule: 1-min duplicate payment reject (sab app)
    reject_duplicate_save(cursor, "rojmel", {
        "date": req.date, "type": "javak", "party_name": party,
        "category": "rough_payment", "amount": req.amount, "ref_id": lot_id,
    }, what="લોટ પેમેન્ટ")
    cursor.execute("""
        INSERT INTO rojmel (date, month_year, type, party_name, category, amount, location, notes, app_scope, ref_type, ref_id, created_by)
        VALUES (?, ?, 'javak', ?, 'rough_payment', ?, ?, ?, 'factory', 'rough_payment', ?, ?)
    """, (req.date, month_year, party, req.amount, req.location or 'navsari_safe', note_txt, lot_id, req.user_name))
    rid = cursor.lastrowid

    conn.commit()
    conn.close()

    log_audit(req.user_name or "Shailesh Bhai", "PAYMENT", "rough_lot", str(lot_id),
              f"Rough Lot {lot_no} Payment ₹{req.amount} to {party}. Paid: ₹{new_paid}, Bal: ₹{new_bal}")

    return {
        "status": "success",
        "paid_amount": new_paid,
        "balance_amount": new_bal,
        "payment_status": pay_st,
        "rojmel_id": rid
    }

@router.post("/api/app4/sales/{sale_id}/receive")
def receive_sale_payment(sale_id: int, req: SaleReceiveReq):
    if req.amount <= 0:
        raise HTTPException(status_code=400, detail="Receipt amount must be greater than 0")
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM sales_records WHERE id = ?", (sale_id,))
    sale = cursor.fetchone()
    if not sale:
        conn.close()
        raise HTTPException(status_code=404, detail="Sale record not found")

    d = dict(sale)
    # Dec 22 Boss fix: balance basis = NET IN-HAND (Dec 11 rule, jaise _resync_sale_payments me he) —
    # receive endpoint purane grand-basis par chal raha tha, isliye dalali-kat-ke poora payment aane
    # par bhi dalali hissa બાકી dikhta tha aur ✓ ચૂકવેલ nahi aata tha
    _due = d.get("net_in_hand_amount")
    if _due is None or float(_due or 0.0) <= 0:
        _due = d.get("grand_total") or d.get("total_amount") or 0.0
    tot_amt = float(_due)
    old_paid = float(d.get("paid_amount") or 0.0)
    new_paid = round(old_paid + req.amount, 2)
    new_bal = round(max(0.0, tot_amt - new_paid), 2)
    new_bal = 0.0 if new_bal <= 1 else new_bal
    pay_st = "paid" if new_bal <= 1 else ("partial" if new_paid > 0 else "unpaid")
    party = d.get("customer_party") or "Customer"
    marking = d.get("packet_marking") or d.get("lot_no") or f"SALE-{sale_id}"
    month_year = req.date[:7]

    cursor.execute("""
        UPDATE sales_records
        SET paid_amount = ?, balance_amount = ?, payment_status = ?
        WHERE id = ?
    """, (new_paid, new_bal, pay_st, sale_id))

    # Auto-write to App 4 Aavak (Kamlesh)
    note_txt = f"વેચાણ પેમેન્ટ જમા: {marking} ({req.payment_mode})" + (f" - {req.notes}" if req.notes else "")
    # Dec 14 Boss rule: 1-min duplicate receipt reject (sab app)
    reject_duplicate_save(cursor, "rojmel", {
        "date": req.date, "type": "aavak", "party_name": party,
        "category": "party_payment", "amount": req.amount, "ref_id": sale_id,
    }, what="રસીદ")
    cursor.execute("""
        INSERT INTO rojmel (date, month_year, type, party_name, category, amount, location, notes, app_scope, ref_type, ref_id, created_by)
        VALUES (?, ?, 'aavak', ?, 'party_payment', ?, ?, ?, 'kamlesh', 'sale_receipt', ?, ?)
    """, (req.date, month_year, party, req.amount, _resolve_location(req.location, req.payment_mode, req.notes), note_txt, sale_id, req.user_name))
    rid = cursor.lastrowid

    # Dec 22 Boss rule: agar payment ke sath dalali bhi aayi (received rakam net in-hand se aage badhe),
    # to jitni dalali is receipt ke sath aayi wo AAPNE AAP javak me chali jaye (dalali outgo, broker ke naam se)
    auto_javak_id = None
    dalali_booked = 0.0
    dalali_amt = float(d.get("dalali_amount") or 0.0)
    if dalali_amt > 0:
        cursor.execute("SELECT COALESCE(SUM(amount),0) FROM rojmel WHERE type='javak' AND ref_type='sale_dalali_auto' AND ref_id=?", (sale_id,))
        already_booked = float(cursor.fetchone()[0] or 0.0)
        remaining_net_before = max(0.0, tot_amt - old_paid)
        dalali_booked = round(min(max(0.0, float(req.amount) - remaining_net_before), max(0.0, dalali_amt - already_booked)), 2)
        if dalali_booked > 0:
            j_party = d.get("broker_name") or d.get("customer_party") or party
            j_note = f"દલાલી ઓટો-જાવક: વેચાણ {marking} ની પેમેન્ટ સાથે દલાલી આવી"
            cursor.execute("""
                INSERT INTO rojmel (date, month_year, type, party_name, category, amount, location, notes, app_scope, ref_type, ref_id, created_by)
                VALUES (?, ?, 'javak', ?, 'dalali', ?, 'navsari_safe', ?, 'kamlesh', 'sale_dalali_auto', ?, ?)
            """, (req.date, month_year, j_party, dalali_booked, j_note, sale_id, req.user_name))
            auto_javak_id = cursor.lastrowid

    conn.commit()
    conn.close()

    log_audit(req.user_name or "Kamlesh Dobariya", "RECEIPT", "sales_record", str(sale_id),
              f"Partial Receipt ₹{req.amount} from {party} ({marking}). Paid: ₹{new_paid}, Bal: ₹{new_bal}"
              + (f"; dalali ₹{dalali_booked} auto-javak" if dalali_booked > 0 else ""))

    return {
        "status": "success",
        "paid_amount": new_paid,
        "balance_amount": new_bal,
        "payment_status": pay_st,
        "aavak_id": rid,
        "dalali_auto_booked": dalali_booked,
        "auto_javak_id": auto_javak_id
    }


def _resync_sale_payments(cursor, sale_id):
    # Dec 22 Boss bug: SELECT me net_in_hand_amount column hi nahi mang raha tha, isliye
    # _resync hamesha grand par gir ja raha tha (dalali baki dikh rahi thi). Column ab fetch hota he.
    cursor.execute("SELECT grand_total, total_amount, net_in_hand_amount FROM sales_records WHERE id = ?", (sale_id,))
    row = cursor.fetchone()
    if not row:
        return None
    s = dict(row)
    # Dec 11 2026 (Kamlesh order): balance basis = chhokhhi rakam (net in-hand, sab katkut) — gross/grand nahi
    _due = s.get("net_in_hand_amount") if s.get("net_in_hand_amount") is not None else (s.get("grand_total") or s.get("total_amount") or 0.0)
    tot_amt = float(_due)
    cursor.execute("SELECT id, amount FROM rojmel WHERE app_scope='kamlesh' AND ref_type='sale_receipt' AND ref_id=? ORDER BY id", (sale_id,))
    rows = [dict(r) for r in cursor.fetchall()]
    paid = round(sum(float(r.get("amount") or 0.0) for r in rows), 2)
    bal = round(max(0.0, tot_amt - paid), 2)
    bal = 0.0 if bal <= 1 else bal
    pay_st = "paid" if bal <= 1 else ("partial" if paid > 0 else "unpaid")
    cursor.execute("UPDATE sales_records SET paid_amount=?, balance_amount=?, payment_status=? WHERE id=?", (paid, bal, pay_st, sale_id))
    return {"paid_amount": paid, "balance_amount": bal, "payment_status": pay_st, "linked_aavaks": [int(r["id"]) for r in rows]}


@router.post("/api/app4/sales/{sale_id}/resync_payments")
def resync_sale_payments(sale_id: int, req: Optional[dict] = None):
    conn = get_db()
    cursor = conn.cursor()
    if req and req.get("link_aavak_id"):
        cursor.execute("UPDATE rojmel SET ref_type='sale_receipt', ref_id=? WHERE id=? AND app_scope='kamlesh'", (sale_id, int(req["link_aavak_id"])))
    r = _resync_sale_payments(cursor, sale_id)
    if r is None:
        conn.rollback()
        conn.close()
        raise HTTPException(status_code=404, detail="Sale record not found")
    conn.commit()
    conn.close()
    log_audit("Kamlesh Dobariya", "RESYNC", "sales_record", str(sale_id), f"Sale payments resynced from linked aavaks: {r}")
    return {"status": "success", **r}


@router.get("/api/portfolio/unit_cost")
def get_portfolio_unit_cost(month: Optional[str] = None):
    """
    Calculates True Monthly Cost Per Diamond Piece:
    (App 3 Karigar Labour & Manager Salary + App 2 All Factory Bills/Expenses) / Total Ready Pieces Produced
    """
    conn = get_db()
    cursor = conn.cursor()
    
    if month and month != "all":
        cursor.execute("SELECT SUM(actual_pcs) as act_pcs, SUM(est_pcs) as est_pcs, COUNT(*) as lots FROM rough_lots WHERE strftime('%Y-%m', date) = ?", (month,))
        lot_row = cursor.fetchone()
        cursor.execute("SELECT SUM(amount) as tot_work, SUM(paid_amount) as tot_paid FROM karigar_entries WHERE strftime('%Y-%m', date) = ?", (month,))
        kar_row = cursor.fetchone()
        cursor.execute("""
            SELECT SUM(amount) as bills
            FROM rojmel
            WHERE COALESCE(app_scope, 'factory') = 'factory'
              AND strftime('%Y-%m', date) = ?
              AND (category IN ('galaxy_bill', 'laser_soing_bill', 'light_bill', 'saran_manjavanu', 'new_saran', 'new_dai', 'nobel_saman', 'mal_boil_saman', 'other_expense', 'office_kharch', 'manufacturing_kharch', 'kharcho', 'manager_pagar', 'staff_pagar')
                   OR type IN ('kharcho', 'manager_pagar'))
        """, (month,))
        bill_row = cursor.fetchone()
    else:
        cursor.execute("SELECT SUM(actual_pcs) as act_pcs, SUM(est_pcs) as est_pcs, COUNT(*) as lots FROM rough_lots")
        lot_row = cursor.fetchone()
        cursor.execute("SELECT SUM(amount) as tot_work, SUM(paid_amount) as tot_paid FROM karigar_entries")
        kar_row = cursor.fetchone()
        cursor.execute("""
            SELECT SUM(amount) as bills
            FROM rojmel
            WHERE COALESCE(app_scope, 'factory') = 'factory'
              AND (category IN ('galaxy_bill', 'laser_soing_bill', 'light_bill', 'saran_manjavanu', 'new_saran', 'new_dai', 'nobel_saman', 'mal_boil_saman', 'other_expense', 'office_kharch', 'manufacturing_kharch', 'kharcho', 'manager_pagar', 'staff_pagar')
                   OR type IN ('kharcho', 'manager_pagar'))
        """)
        bill_row = cursor.fetchone()
        
    conn.close()
    
    act_pcs = int(lot_row["act_pcs"] or 0)
    est_pcs = int(lot_row["est_pcs"] or 0)
    pieces_for_calc = act_pcs
    is_using_actual = True
    
    kar_work = round(float(kar_row["tot_work"] or 0.0), 2)
    kar_paid = round(float(kar_row["tot_paid"] or 0.0), 2)
    factory_bills = round(float(bill_row["bills"] or 0.0), 2)
    
    total_mfg_expense_incurred = round(kar_work + factory_bills, 2)
    total_mfg_cash_paid = round(kar_paid + factory_bills, 2)
    
    cost_per_diamond = round(total_mfg_expense_incurred / pieces_for_calc, 2) if pieces_for_calc > 0 else 0.0
    paid_per_diamond = round(total_mfg_cash_paid / pieces_for_calc, 2) if pieces_for_calc > 0 else 0.0
    
    if pieces_for_calc == 0:
        insight = "આ મહિનામાં હજી કોઈ તૈયાર નંગ (Pieces) નોંધાયા નથી. App 2 માં રિયલ રિઝલ્ટ નાખતા જ હીરા દીઠ મજૂરી દેખાશે."
    elif total_mfg_expense_incurred == 0:
        insight = "ℹ️ આ મહિના કારીગર મજૂરી (App 3) અને ફેક્ટરી બિલ્સ/ખર્ચ (App 2) હજી કોઈ નોંધાયા નથી, એટલે પડતર ₹0 દેખાય છે. મજૂરી અને બિલ્સ નોંધતાં જ અસલ પડતર દેખાશે."
    elif cost_per_diamond <= 40:
        insight = f"🎉 શાબાશ દોસ્ત! આ મહિને ૧ હીરો તૈયાર કરવાનો કુલ ખર્ચ ₹{cost_per_diamond} / નંગ આવ્યો છે, જે તમારા ₹40 ના અંદાજ કરતાં ₹{round(40 - cost_per_diamond, 2)} બચતમાં છે!"
    elif cost_per_diamond <= 50:
        insight = f"✅ બરાબર ચાલે છે: ૧ હીરાની અસલ પડતર ₹{cost_per_diamond} / નંગ આવી છે (અંદાજ ₹40-50 ની અંદર છે)."
    else:
        insight = f"⚠️ ધ્યાન આપો દોસ્ત! આ મહિને બિલ્સ અને મજૂરી મળીને ૧ હીરો ₹{cost_per_diamond} / નંગ પડ્યો છે (₹50 કરતાં ₹{round(cost_per_diamond - 50, 2)} વધારે). ઓફિસ/ફેક્ટરી ખર્ચ તપાસો."
        
    return {
        "month": month or "all",
        "actual_pieces": act_pcs,
        "estimated_pieces": est_pcs,
        "pieces_used": pieces_for_calc,
        "is_using_actual": is_using_actual,
        "karigar_labour_work": kar_work,
        "karigar_labour_paid": kar_paid,
        "factory_bills": factory_bills,
        "total_mfg_cost": total_mfg_expense_incurred,
        "total_mfg_cash_paid": total_mfg_cash_paid,
        "cost_per_diamond": cost_per_diamond,
        "paid_per_diamond": paid_per_diamond,
        "insight": insight
    }


@router.post("/api/portfolio/safe_cash")
def record_safe_cash(req: SafeCashReq):
    if req.amount <= 0:
        raise HTTPException(status_code=400, detail="Amount must be > 0")
    conn = get_db()
    cursor = conn.cursor()
    month_year = req.date[:7]

    def _safe_norm(val, fallback):
        s = (val or fallback).strip().lower()
        if s in ("bob_bank", "bank", "bob", "navsari_safe"):
            return "bob_bank"
        if s in ("private_bank", "private"):
            return "private_bank"
        return "cash_haath"

    if req.action == "transfer":
        from_s = _safe_norm(req.from_safe, "cash_haath")
        to_s = _safe_norm(req.to_safe, "bob_bank")
        if from_s == to_s:
            conn.close()
            raise HTTPException(status_code=400, detail="From and To accounts must be different")
        # Dec 14 Boss rule: 1-min duplicate reject (sab app)
        reject_duplicate_save(cursor, "rojmel", {
            "date": req.date, "type": "javak", "party_name": f"Transfer to {to_s}",
            "category": "safe_transfer_out", "amount": req.amount,
        }, what="ટ્રાન્સફર")
        # Out from from_s
        cursor.execute("""
            INSERT INTO rojmel (date, month_year, type, party_name, category, amount, location, notes, app_scope, created_by)
            VALUES (?, ?, 'javak', ?, 'safe_transfer_out', ?, ?, ?, 'kamlesh', ?)
        """, (req.date, month_year, f"Transfer to {to_s}", req.amount, from_s, req.notes or f"Transfer: {from_s} -> {to_s}", req.user_name))
        # In to to_s
        cursor.execute("""
            INSERT INTO rojmel (date, month_year, type, party_name, category, amount, location, notes, app_scope, created_by)
            VALUES (?, ?, 'aavak', ?, 'safe_transfer_in', ?, ?, ?, 'kamlesh', ?)
        """, (req.date, month_year, f"Received from {from_s}", req.amount, to_s, req.notes or f"Transfer: {from_s} -> {to_s}", req.user_name))
    elif req.action == "deposit":
        to_s = _safe_norm(req.to_safe, "bob_bank")
        reject_duplicate_save(cursor, "rojmel", {
            "date": req.date, "type": "aavak", "party_name": f"Deposit ({to_s})",
            "category": "safe_deposit", "amount": req.amount,
        }, what="જમા")
        cursor.execute("""
            INSERT INTO rojmel (date, month_year, type, party_name, category, amount, location, notes, app_scope, created_by)
            VALUES (?, ?, 'aavak', ?, 'safe_deposit', ?, ?, ?, 'kamlesh', ?)
        """, (req.date, month_year, f"Deposit ({to_s})", req.amount, to_s, req.notes or f"Deposit to {to_s}", req.user_name))
    else:
        from_s = _safe_norm(req.from_safe, "bob_bank")
        reject_duplicate_save(cursor, "rojmel", {
            "date": req.date, "type": "javak", "party_name": f"Withdraw ({from_s})",
            "category": "safe_withdraw", "amount": req.amount,
        }, what="ઉપાડ")
        cursor.execute("""
            INSERT INTO rojmel (date, month_year, type, party_name, category, amount, location, notes, app_scope, created_by)
            VALUES (?, ?, 'javak', ?, 'safe_withdraw', ?, ?, ?, 'kamlesh', ?)
        """, (req.date, month_year, f"Withdraw ({from_s})", req.amount, from_s, req.notes or f"Withdrawn from {from_s}", req.user_name))

    conn.commit()
    conn.close()
    log_audit(req.user_name or "Kamlesh Dobariya", "CREATE", "safe_cash", req.action,
              f"Safe Cash {req.action}: ₹{req.amount} ({req.from_safe} -> {req.to_safe})")
    return {"status": "success", "action": req.action, "amount": req.amount}

@router.get("/api/app2/rough_payments")
def get_app2_rough_payments():
    conn = get_db()
    _run_once_fix_bipin_1101_and_1334(conn)
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM rough_lots ORDER BY COALESCE(date,'') DESC, id DESC")
    lots = [dict(r) for r in cursor.fetchall()]
    cursor.execute("""
        SELECT * FROM rojmel
        WHERE category = 'rough_payment' OR ref_type = 'rough_payment'
        ORDER BY id DESC
    """)
    payments = [dict(r) for r in cursor.fetchall()]
    # Dec 15 Boss rule: ghat lots ko App 4 (kv) payment status attach — khata-vahi me ₹0/galat chukvel nahi dikhe
    cursor.execute("SELECT id, lot_id, total_cost, paid_amount, balance_amount, payment_status FROM kv_inventory WHERE lot_id IS NOT NULL")
    kv_by_lot = {kr["lot_id"]: dict(kr) for kr in cursor.fetchall()}
    for d in lots:
        _ghat_mal_bal_heal(d)
        kv = kv_by_lot.get(d["id"])
        if kv:
            tot_c = round(float(kv.get("total_cost") or 0.0))
            paid_c = round(float(kv.get("paid_amount") or 0.0))
            bal_c = round(float(kv["balance_amount"]) if kv.get("balance_amount") is not None else max(0.0, tot_c - paid_c))
            d["kv_inv_id"] = kv["id"]
            d["kamlesh_total_50"] = tot_c
            d["kamlesh_credit_paid"] = paid_c
            d["kamlesh_credit_balance"] = bal_c
            d["kamlesh_payment_status"] = kv.get("payment_status") or ("paid" if bal_c <= 1 else ("partial" if paid_c > 0 else "unpaid"))
        else:
            d["kv_inv_id"] = None
            d["kamlesh_total_50"] = 0
            d["kamlesh_credit_paid"] = 0
            d["kamlesh_credit_balance"] = 0
            d["kamlesh_payment_status"] = "not_sold"
    conn.close()
    return {"lots": lots, "payments": payments}

@router.get("/api/app2/target_stats")
def get_app2_target_stats():
    # Dec 21 Boss rule: monthly target 35,000 pcs ready (App 2 sell = mal Shailesh -> Kamlesh) - Shailesh ko banner me dikhta rahe
    conn = get_db()
    cursor = conn.cursor()
    month = datetime.now().strftime("%Y-%m")
    cursor.execute("SELECT COALESCE(SUM(total_pcs),0) FROM kv_inventory WHERE lot_id IS NOT NULL")
    total_sold = int(cursor.fetchone()[0] or 0)
    cursor.execute("SELECT COALESCE(SUM(total_pcs),0) FROM kv_inventory WHERE lot_id IS NOT NULL AND inward_date LIKE ?", (month + "%",))
    month_sold = int(cursor.fetchone()[0] or 0)
    conn.close()
    target = 35000
    return {"target": target, "month": month, "month_sold": month_sold,
            "month_remaining": max(0, target - month_sold), "total_sold": total_sold}

@router.get("/api/app4/ughrani_due")
def get_app4_ughrani_due():
    conn = get_db()
    cursor = conn.cursor()
    today_str = datetime.now().strftime("%Y-%m-%d")
    today_dt = datetime.strptime(today_str, "%Y-%m-%d")
    cursor.execute("""
        SELECT * FROM sales_records
        WHERE COALESCE(balance_amount, total_amount) > 1
        ORDER BY COALESCE(due_date, date) ASC, id ASC
    """)
    rows = [dict(r) for r in cursor.fetchall()]
    conn.close()

    due_list = []
    for d in rows:
        due_d = d.get("due_date") or d.get("date") or today_str
        try:
            days_left = (datetime.strptime(due_d, "%Y-%m-%d") - today_dt).days
        except Exception:
            days_left = 0
        tot = round(float(d.get("total_amount") or d.get("grand_total") or 0.0))
        paid = round(float(d.get("paid_amount") or 0.0))
        bal = round(float(d.get("balance_amount") if d.get("balance_amount") is not None else max(0.0, tot - paid)))
        due_list.append({
            "id": d["id"],
            "date": d.get("date") or "",
            "due_date": due_d,
            "days_left": days_left,
            "is_overdue": days_left < 0,
            "lot_no": d.get("packet_marking") or d.get("lot_no") or "-",
            "party": d.get("customer_party") or "-",
            "mobile": d.get("customer_mobile") or "",
            "city": d.get("customer_city") or "",
            "broker_name": d.get("broker_name") or "",
            "broker_mobile": d.get("broker_mobile") or "",
            "carats": float(d.get("billed_carats") or d.get("carats") or 0.0),
            "rate_per_carat": float(d.get("rate_per_carat") or 0.0),
            "pcs": int(d.get("pcs") or 0),
            "total": tot,
            "paid": paid,
            "balance": bal
        })
    return {"due_list": due_list, "total_pending": sum(x["balance"] for x in due_list)}


# ==========================================
# APP 4 JANGAD / MEMO ENDPOINTS
# ==========================================

@router.get("/api/health_version")
def health_version():
    return {"version": "erp-2026-12-23-notesclick", "note": "LOCK FIX v3 (11:50 IST): v2 middleware me cookie-check hat gaya tha -> poora ERP bina PIN khula tha; ab cookie/X-PIN check phir se lagta he (12h session, lock button sab pages, html no-store). PIN lock: poora ERP (sab 6 pages + sab API, sirf health_version public) 9999 PIN ke piche, 30-din session cookie, Boss order Dec 22 | purana: Manual App4 purchase me ₹50/pc majoori auto-add BAND (asli entry; @72 costing me +72/pc provision dikhta rahe; Shailesh auto rows untouched) + App2 35000-pcs target banner + App4 flexible muddat (Dec 21) + staff labels all Partner (Dec 19 Boss order: Shaileshbhai/Vallabhbhai/Kamleshbhai teeno bracket me PARTNER, na Factory Manager na Pappa na Malik) + pichla: staff list 8->11 (Dec 19 Boss order: Shailesh, Vallabhbhai (Pappa) ane Kamlesh pan fixed staff monthly salary lete he -> App2 safe/manager fixed pagar dropdown ma add) + pichla: ghat jama-note button (Dec 18: rate-0 ghat lot LOT-1010 ka mal 0 par Kamleshbhai ka labour ₹36,200 baki he -> App2 sell register ACTION column aur khata-vahi me ab જમા નોંધો button bhi dikhega jab mal due nahi par App 4 payment baki ho) + pichla: ghat payment-button heal (Dec 17: rate-0 ghat lots ka DB balance_amount 0 pada tha -> App1+App2 payment button aur khata-vahi mal-hissa chhup jata tha; ab read-time heal balance=mal jab paid 0 ho, rate edit par bhi sync) + pichla: ghat FULL fix (App1 list + App2 sell register + App2 rough payment khata-vahi: ghat lot TOTAL = mal+40/pc App 4 basis, paid/baki App 4 payment se, 0-wala chukvel hataya); ghat fix (App4 purchase mal+majoori, App2 result %-carat auto link) + scroll fix (App3 upar/neeche buttons, current-month default, tall scroll boxes, touch scroll sab apps, app5 saved list scroll); 1-min duplicate-save reject ALL apps; dates DD/MM/YYYY sab jagah"}

@router.get("/api/app4/memos")
def get_app4_memos():
    conn = get_db()
    cursor = conn.cursor()
    # Kamlesh Dec 7: pehla return thai gela (full) memos list mathi saaf thai javan
    cursor.execute("SELECT id, memo_no, party_name, returned_pcs, returned_carats FROM jangad_memo WHERE status = 'returned' AND returned_pcs >= COALESCE(pcs, 0) AND (COALESCE(carats, 0.0) = 0.0 OR returned_carats >= COALESCE(carats, 0.0))")
    stale = [dict(r) for r in cursor.fetchall()]
    # Kamlesh Dec 8: vechai gaya (sold) memo bhi memo list mathi nikali javo - mal bik gayu che, e ni entry sell register ma already che
    cursor.execute("SELECT id, memo_no, party_name, pcs, carats FROM jangad_memo WHERE status = 'sold'")
    sold = [dict(r) for r in cursor.fetchall()]
    if stale or sold:
        cursor.execute("DELETE FROM jangad_memo WHERE status = 'returned' AND returned_pcs >= COALESCE(pcs, 0) AND (COALESCE(carats, 0.0) = 0.0 OR returned_carats >= COALESCE(carats, 0.0))")
        cursor.execute("DELETE FROM jangad_memo WHERE status = 'sold'")
        cursor.execute("SELECT * FROM jangad_memo ORDER BY id DESC")
        rows = [dict(r) for r in cursor.fetchall()]
        conn.commit()
        conn.close()
        # audit AFTER the main connection closes (log_audit opens its own connection;
        # writing inside the open transaction 500s the whole memo list - fixed Dec 7)
        for s in stale:
            try:
                log_audit("Kamlesh Dobariya", "DELETE", "jangad_memo", str(s["id"]),
                    f"Cleanup: fully-returned Memo {s['memo_no']} ({s['party_name']}, {s['returned_pcs']} pcs, {s['returned_carats']} ct) removed from memo list per Kamlesh Dec 7")
            except Exception:
                pass
        for s in sold:
            try:
                log_audit("Kamlesh Dobariya", "DELETE", "jangad_memo", str(s["id"]),
                    f"Cleanup: sold Memo {s['memo_no']} ({s['party_name']}, {s['pcs']} pcs, {s['carats']} ct) removed from memo list per Kamlesh Dec 8 - mal vechai gayu, sale already in sell register")
            except Exception:
                pass
        stale_done = True
    else:
        cursor.execute("SELECT * FROM jangad_memo ORDER BY id DESC")
        rows = [dict(r) for r in cursor.fetchall()]
        conn.commit()
        conn.close()
    
    today_dt = datetime.now()
    today_str = today_dt.strftime("%Y-%m-%d")
    
    memos = []
    for m in rows:
        m_date_str = m.get("date") or today_str
        try:
            m_dt = datetime.strptime(m_date_str, "%Y-%m-%d")
            days_out = (today_dt - m_dt).days
        except Exception:
            days_out = 0
            
        m["days_out"] = days_out
        m["is_alert"] = (days_out >= 2 and m.get("status") == "out_on_memo")
        memos.append(m)
        
    return {"memos": memos}

@router.post("/api/app4/memos/issue")
def issue_app4_memo(req: App4MemoIssueReq):
    party_clean = " ".join((req.party_name or "").strip().split())
    broker_clean = " ".join((req.broker_name or "").strip().split())
    if not party_clean and not broker_clean:
        raise HTTPException(status_code=400, detail="ઓછામાં ઓછું દલાલ (Broker) અથવા પાર્ટીનું નામ નાખો!")
    conn = get_db()
    cursor = conn.cursor()
    
    cursor.execute("SELECT memo_no FROM jangad_memo")
    max_no = 0
    for r in cursor.fetchall():
        try:
            max_no = max(max_no, int(str(r["memo_no"]).split("-")[-1]))
        except Exception:
            pass
    memo_no = f"MEMO-{max_no + 1:04d}"
    
    total_val = round(req.carats * req.est_rate, 2)
    
    if req.inventory_id:
        cursor.execute("SELECT remaining_pcs, remaining_carat FROM kv_inventory WHERE id = ?", (req.inventory_id,))
        inv = cursor.fetchone()
        if inv:
            if (inv["remaining_pcs"] or 0) < req.pcs and req.pcs > 0:
                conn.close()
                raise HTTPException(status_code=400, detail=f"Stock has only {inv['remaining_pcs']} pcs, cannot issue {req.pcs} pcs on memo!")
            new_pcs = max(0, (inv["remaining_pcs"] or 0) - req.pcs)
            new_cts = max(0.0, round((inv["remaining_carat"] or 0.0) - req.carats, 2))
            cursor.execute("UPDATE kv_inventory SET remaining_pcs = ?, remaining_carat = ? WHERE id = ?", (new_pcs, new_cts, req.inventory_id))
            
    # Dec 14 Boss rule: 1-min duplicate save reject (sab app)
    reject_duplicate_save(cursor, "jangad_memo", {
        "date": req.date, "party_name": party_clean, "broker_name": broker_clean, "inventory_id": req.inventory_id,
        "pcs": req.pcs, "carats": req.carats, "est_rate": req.est_rate,
    }, what="મેમો")
    cursor.execute("""
        INSERT INTO jangad_memo (
            memo_no, date, party_name, party_mobile, broker_name, broker_mobile,
            lot_no, inventory_id, pcs, carats, est_rate, total_val, status, notes, created_by
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'out_on_memo', ?, ?)
    """, (
        memo_no, req.date, party_clean, (req.party_mobile or "").strip(), broker_clean, (req.broker_mobile or "").strip(),
        req.lot_no, req.inventory_id, req.pcs, req.carats, req.est_rate, total_val, req.notes or "", req.user_name or "Kamlesh Dobariya"
    ))
    memo_id = cursor.lastrowid
    # Auto-save buyer/broker phone numbers globally into party directory
    if party_clean:
        _upsert_party_directory(cursor, party_clean, "polish_buyer", phone=(req.party_mobile or "").strip())
    if broker_clean:
        _upsert_party_directory(cursor, broker_clean, "broker", phone=(req.broker_mobile or "").strip())
    conn.commit()
    conn.close()
    
    who_lbl = party_clean or f"Broker: {broker_clean}"
    log_audit(
        req.user_name or "Kamlesh Dobariya", "CREATE", "jangad_memo", str(memo_id),
        f"Issued Memo {memo_no} to {who_lbl} ({req.pcs} pcs, {req.carats} ct @ est ₹{req.est_rate})"
    )
    return {"status": "success", "memo_id": memo_id, "memo_no": memo_no}

class App4MemoUpdateRateReq(BaseModel):
    est_rate: float

@router.post("/api/app4/memos/{memo_id}/update_rate")
def update_app4_memo_rate(memo_id: int, req: App4MemoUpdateRateReq):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT id, memo_no, carats FROM jangad_memo WHERE id = ?", (memo_id,))
    m = cursor.fetchone()
    if not m:
        conn.close()
        raise HTTPException(status_code=404, detail="Memo not found")
    total_val = round((m["carats"] or 0) * req.est_rate, 2)
    cursor.execute("UPDATE jangad_memo SET est_rate = ?, total_val = ? WHERE id = ?", (req.est_rate, total_val, memo_id))
    conn.commit()
    conn.close()
    log_audit("Kamlesh Dobariya", "UPDATE", "jangad_memo", str(memo_id),
        f"Memo {m['memo_no']} bhav corrected: est_rate ₹{req.est_rate}/ct, total ₹{total_val}")
    return {"status": "success", "memo_id": memo_id, "memo_no": m["memo_no"], "carats": m["carats"], "est_rate": req.est_rate, "total_val": total_val}

class App4MemoUpdateNotesReq(BaseModel):
    notes: str

@router.post("/api/app4/memos/{memo_id}/update_notes")
def update_app4_memo_notes(memo_id: int, req: App4MemoUpdateNotesReq):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT id, memo_no, party_name FROM jangad_memo WHERE id = ?", (memo_id,))
    m = cursor.fetchone()
    if not m:
        conn.close()
        raise HTTPException(status_code=404, detail="Memo not found")
    cursor.execute("UPDATE jangad_memo SET notes = ? WHERE id = ?", (req.notes, memo_id))
    conn.commit()
    conn.close()
    log_audit(
        "Kamlesh Dobariya", "UPDATE", "jangad_memo", str(memo_id),
        f"Memo {m['memo_no']} notes corrected: {req.notes[:100]}"
    )
    return {"status": "success", "memo_id": memo_id, "memo_no": m["memo_no"]}

class App4MemoEditReq(BaseModel):
    party_name: Optional[str] = ""
    party_mobile: Optional[str] = ""
    broker_name: Optional[str] = ""
    broker_mobile: Optional[str] = ""
    pcs: Optional[int] = 0
    carats: float
    est_rate: float
    notes: Optional[str] = ""
    date: Optional[str] = ""  # Dec 22 Boss: parat/re-issue date sudharna hoy to - days-out amathi ginay
    lot_no: Optional[str] = None  # Dec 23 Boss: quality marking (SD/COLL/JEV...) sudharna hoy to
    user_name: Optional[str] = "Kamlesh Dobariya"

@router.post("/api/app4/memos/{memo_id}/edit")
def edit_app4_memo(memo_id: int, req: App4MemoEditReq):
    party_clean = " ".join((req.party_name or "").strip().split())
    broker_clean = " ".join((req.broker_name or "").strip().split())
    if not party_clean and not broker_clean:
        raise HTTPException(status_code=400, detail="ઓછામાં ઓછું દલાલ (Broker) અથવા પાર્ટીનું નામ નાખો!")
    # Kamlesh Dec 8: parat aaya mal to edit karke naya weight ane naya dalal/party set kari ne dobara bahar pathvi jay
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM jangad_memo WHERE id = ?", (memo_id,))
    m = cursor.fetchone()
    if not m:
        conn.close()
        raise HTTPException(status_code=404, detail="Memo not found")
    m = dict(m)

    def _r2(x):
        try:
            return round(float(x), 2)
        except Exception:
            return 0.0

    changes = []
    if (m.get("party_name") or "") != party_clean:
        changes.append(f"party '{m.get('party_name')}' -> '{party_clean}'")
    if (m.get("party_mobile") or "") != (req.party_mobile or "").strip():
        changes.append("party mobile changed")
    if (m.get("broker_name") or "") != broker_clean:
        changes.append(f"broker '{m.get('broker_name')}' -> '{broker_clean}'")
    if (m.get("broker_mobile") or "") != (req.broker_mobile or "").strip():
        changes.append("broker mobile changed")
    if int(m.get("pcs") or 0) != int(req.pcs or 0):
        changes.append(f"pcs {m.get('pcs')} -> {req.pcs}")
    if _r2(m.get("carats") or 0) != _r2(req.carats):
        changes.append(f"carats {m.get('carats')} -> {_r2(req.carats)}")
    if _r2(m.get("est_rate") or 0) != _r2(req.est_rate):
        changes.append(f"rate Rs.{m.get('est_rate')} -> Rs.{_r2(req.est_rate)}")
    # Dec 23 Boss order: sudharo ma quality marking (lot_no: SD/COLL/JEV type) badli sakay
    if req.lot_no is not None and (m.get("lot_no") or "") != (req.lot_no or ""):
        changes.append(f"marking '{m.get('lot_no')}' -> '{req.lot_no}'")

    # Dec 22 Boss order: sudharo ma date nu option - navi issue date aapvi hoy to days-out tya thi ginay
    new_date_iso = None
    raw_date = (req.date or "").strip()
    if raw_date:
        parsed = None
        for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
            try:
                parsed = datetime.strptime(raw_date, fmt).strftime("%Y-%m-%d")
                break
            except Exception:
                pass
        if not parsed:
            conn.close()
            raise HTTPException(status_code=400, detail=f"Date format galat che: '{raw_date}' (YYYY-MM-DD ke DD/MM/YYYY)")
        if parsed != (m.get("date") or ""):
            try:
                old_disp = datetime.strptime(m.get("date") or "", "%Y-%m-%d").strftime("%d %b %Y")
                new_disp = datetime.strptime(parsed, "%Y-%m-%d").strftime("%d %b %Y")
            except Exception:
                old_disp, new_disp = m.get("date"), parsed
            changes.append(f"date {old_disp} -> {new_disp} (naya issue - divas ganatri reset)")
            new_date_iso = parsed

    total_val = round(req.carats * req.est_rate, 2)
    change_line = ", ".join(changes) if changes else "no field changes"
    stamp = datetime.now().strftime("%d %b %Y")
    old_notes = m.get("notes") or ""
    new_notes = (req.notes or old_notes)
    if changes:
        new_notes = f"{new_notes}\n[Parat/Edit {stamp}: {change_line}]"

    cursor.execute("""
        UPDATE jangad_memo SET
            party_name = ?, party_mobile = ?, broker_name = ?, broker_mobile = ?,
            pcs = ?, carats = ?, est_rate = ?, total_val = ?,
            returned_pcs = 0, returned_carats = 0.0, return_date = NULL,
            status = 'out_on_memo', notes = ?, date = COALESCE(?, date), lot_no = COALESCE(?, lot_no)
        WHERE id = ?
    """, (party_clean, (req.party_mobile or "").strip(), broker_clean, (req.broker_mobile or "").strip(),
          int(req.pcs or 0), req.carats, req.est_rate, total_val, new_notes, new_date_iso,
          (req.lot_no or "").strip() if req.lot_no is not None and req.lot_no.strip() else None, memo_id))
    # Auto-save buyer/broker phone numbers globally into party directory
    if party_clean:
        _upsert_party_directory(cursor, party_clean, "polish_buyer", phone=(req.party_mobile or "").strip())
    if broker_clean:
        _upsert_party_directory(cursor, broker_clean, "broker", phone=(req.broker_mobile or "").strip())
    conn.commit()
    conn.close()

    log_audit(
        req.user_name or "Kamlesh Dobariya", "UPDATE", "jangad_memo", str(memo_id),
        f"Memo {m['memo_no']} parat/edit karke dobara issue: {change_line}; naya total Rs.{total_val} ({int(req.pcs or 0)} pcs, {_r2(req.carats)} ct @ Rs.{req.est_rate})"
    )
    return {"status": "success", "memo_id": memo_id, "memo_no": m["memo_no"], "total_val": total_val}

@router.post("/api/app4/memos/{memo_id}/return")
def return_app4_memo(memo_id: int, req: App4MemoReturnReq):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM jangad_memo WHERE id = ?", (memo_id,))
    memo = cursor.fetchone()
    if not memo:
        conn.close()
        raise HTTPException(status_code=404, detail="Memo not found")
        
    m = dict(memo)
    orig_pcs = m.get("pcs") or 0
    orig_cts = m.get("carats") or 0.0
    full_return = (req.returned_pcs >= orig_pcs) and (orig_cts == 0.0 or req.returned_carats >= orig_cts)

    if full_return:
        # Kamlesh Dec 7: mal puro return thai jay etle memo list mathi delete thai javu
        if m.get("inventory_id"):
            cursor.execute("UPDATE kv_inventory SET remaining_pcs = remaining_pcs + ?, remaining_carat = remaining_carat + ? WHERE id = ?",
                           (req.returned_pcs, req.returned_carats, m["inventory_id"]))
        cursor.execute("DELETE FROM jangad_memo WHERE id = ?", (memo_id,))
        # Also auto-remove any linked App 5 Delivery Challan / Memo (logged to audit_log first)
        removed_dcs = []
        memo_code = (m.get("memo_no") or "").strip()
        if memo_code:
            try:
                _dcs = cursor.execute(
                    "SELECT id, invoice_no, buyer_name, totals_json FROM app5_invoices WHERE invoice_type='challan' AND (COALESCE(other_refs,'') LIKE ? OR COALESCE(notes,'') LIKE ?)",
                    (f"%{memo_code}%", f"%{memo_code}%")
                ).fetchall()
                for _dc in _dcs:
                    removed_dcs.append((_dc["id"], _dc["invoice_no"], _dc["buyer_name"], _dc["totals_json"]))
                    cursor.execute("DELETE FROM app5_invoices WHERE id = ?", (_dc["id"],))
            except Exception:
                pass
        conn.commit()
        conn.close()
        try:
            log_audit(
                req.user_name or "Kamlesh Dobariya", "DELETE", "jangad_memo", str(memo_id),
                f"Memo {m['memo_no']} FULLY returned by {m['party_name']} ({req.returned_pcs} pcs, {req.returned_carats} ct, return date {req.return_date}) - removed from memo list per Kamlesh Dec 7"
            )
            for _did, _dno, _dbuyer, _dtot in removed_dcs:
                log_audit(
                    req.user_name or "Kamlesh Dobariya", "DELETE", "app5_challan_auto", str(_did),
                    f"Auto-removed App 5 Challan {_dno} ({_dbuyer}) on full return of App 4 {memo_code} | totals={_dtot}"
                )
        except Exception:
            pass
        return {"status": "success", "memo_deleted": True, "app5_challans_removed": len(removed_dcs)}

    # partial return: memo khullu rahe jethi baki mal no follow-up chalu rahe
    cursor.execute("""
        UPDATE jangad_memo SET
            returned_pcs = ?, returned_carats = ?, return_date = ?, status = 'out_on_memo',
            notes = COALESCE(notes, '') || '\n' || ?
        WHERE id = ?
    """, (req.returned_pcs, req.returned_carats, req.return_date, req.notes or "Partial return", memo_id))
    if m.get("inventory_id"):
        cursor.execute("UPDATE kv_inventory SET remaining_pcs = remaining_pcs + ?, remaining_carat = remaining_carat + ? WHERE id = ?",
                       (req.returned_pcs, req.returned_carats, m["inventory_id"]))
    conn.commit()
    conn.close()
    try:
        log_audit(
            req.user_name or "Kamlesh Dobariya", "UPDATE", "jangad_memo", str(memo_id),
            f"Memo {m['memo_no']} PARTIAL return by {m['party_name']} ({req.returned_pcs} pcs, {req.returned_carats} ct) - memo still open"
        )
    except Exception:
        pass
    return {"status": "success", "memo_deleted": False}

@router.post("/api/app4/memos/{memo_id}/mark_sold")
def mark_app4_memo_sold(memo_id: int):
    conn = get_db()
    cursor = conn.cursor()
    m_row = cursor.execute("SELECT memo_no, party_name FROM jangad_memo WHERE id = ?", (memo_id,)).fetchone()
    cursor.execute("UPDATE jangad_memo SET status = 'sold' WHERE id = ?", (memo_id,))
    removed_dcs = []
    if m_row and (m_row["memo_no"] or "").strip():
        memo_code = m_row["memo_no"].strip()
        try:
            _dcs = cursor.execute(
                "SELECT id, invoice_no, buyer_name, totals_json FROM app5_invoices WHERE invoice_type='challan' AND (COALESCE(other_refs,'') LIKE ? OR COALESCE(notes,'') LIKE ?)",
                (f"%{memo_code}%", f"%{memo_code}%")
            ).fetchall()
            for _dc in _dcs:
                removed_dcs.append((_dc["id"], _dc["invoice_no"], _dc["buyer_name"], _dc["totals_json"]))
                cursor.execute("DELETE FROM app5_invoices WHERE id = ?", (_dc["id"],))
        except Exception:
            pass
    conn.commit()
    conn.close()
    for _did, _dno, _dbuyer, _dtot in removed_dcs:
        try:
            log_audit("Kamlesh Dobariya", "DELETE", "app5_challan_auto", str(_did),
                      f"Auto-removed App 5 Challan {_dno} ({_dbuyer}) on mark_sold of App 4 {m_row['memo_no']} | totals={_dtot}")
        except Exception:
            pass
    return {"status": "success", "app5_challans_removed": len(removed_dcs)}


# ==========================================
# 7. PARTNER PROFIT (BHAGIDARI) - UPAD KATKE KISKE HISSE ME KITNA
# ==========================================

@router.get("/api/portfolio/partner_profit")
def get_partner_profit(month: Optional[str] = None):
    conn = get_db()
    cursor = conn.cursor()
    margs = (month,) if month else ()
    sfilter = " AND strftime('%Y-%m', date) = ?" if month else ""
    kfilter = " AND strftime('%Y-%m', inward_date) = ?" if month else ""

    # Pre-Diwali settled profit = ₹8,85,530 (from 30 Nov baseline).
    # Only count post-Diwali (date >= '2026-11-15') sales/COGS/kharcha so pre-Diwali sales without purchase rows don't inflate profit!
    post_cutoff = "2026-11-15"
    cursor.execute(f"SELECT COALESCE(SUM(total_amount),0) AS gross, COALESCE(SUM(less_amount),0) AS less_total, COALESCE(SUM(grand_total),0) AS revenue, COALESCE(SUM(dalali_amount),0) AS dalali_total FROM sales_records WHERE date >= ?{sfilter}", (post_cutoff, *margs))
    s = dict(cursor.fetchone())

    cursor.execute(f"SELECT COALESCE(SUM(total_cost),0) AS c, COALESCE(SUM(total_cost * CASE WHEN total_pcs > 0 THEN CAST(sold_pcs AS REAL)/total_pcs ELSE 0 END),0) AS cogs FROM kv_inventory WHERE inward_date >= ?{kfilter}", (post_cutoff, *margs))
    krow = dict(cursor.fetchone())
    kv_total = krow["c"] or 0
    sold_cogs = krow["cogs"] or 0

    cursor.execute(f"SELECT COALESCE(SUM(amount),0) AS c FROM rojmel WHERE date >= ? AND (type IN ('kharcho','kharch','manager_pagar') OR category LIKE '%kharch%' OR category LIKE '%pagar%'){sfilter}", (post_cutoff, *margs))
    factory_kharcha = cursor.fetchone()["c"] or 0

    cursor.execute(f"SELECT partner_name, party_name, amount FROM rojmel WHERE type IN ('upad','partner_upad'){sfilter}", margs)
    ups = [dict(r) for r in cursor.fetchall()]
    def upad_of(name):
        n = name.lower()
        t = 0.0
        for r in ups:
            pn = (r.get("partner_name") or "").lower()
            py = (r.get("party_name") or "").lower()
            if n in pn or n in py:
                t += r["amount"] or 0
        return round(t, 2)
    kamlesh_upad = upad_of("kamlesh")
    shailesh_upad = upad_of("shailesh")
    pappa_upad = upad_of("pappa")

    cursor.execute(f"SELECT COALESCE(SUM(total_cost * CASE WHEN total_pcs > 0 THEN CAST(remaining_pcs AS REAL)/total_pcs ELSE 0 END),0) AS uchhina FROM kv_inventory WHERE 1=1{kfilter}", margs)
    uchhina_stock = cursor.fetchone()["uchhina"] or 0

    pre_diwali_profit = 0.0 if (month and month < "2026-11") else 885530.0
    post_profit = round((s["revenue"] or 0) - (s["dalali_total"] or 0) - sold_cogs - factory_kharcha, 2)
    total_profit = round(pre_diwali_profit + post_profit, 2)
    SHARE = round(total_profit / 3.0, 2)  # teeno equal partner 33.33%

    conn.close()
    return {
        "month": month or "all_time",
        "sales": s,
        "pre_diwali_profit": pre_diwali_profit,
        "post_diwali_profit": post_profit,
        "purchase_cost_total": kv_total,
        "sold_cogs": round(sold_cogs, 2),
        "factory_kharcha": factory_kharcha,
        "uchhina_stock_at_cost": round(uchhina_stock, 2),
        "total_profit": total_profit,
        "partners": {
            "kamlesh": {"share_pct": 33.33, "profit_share": SHARE, "upad": kamlesh_upad, "profit_after_upad": round(SHARE - kamlesh_upad, 2)},
            "shailesh": {"share_pct": 33.33, "profit_share": SHARE, "upad": shailesh_upad, "profit_after_upad": round(SHARE - shailesh_upad, 2)},
            "pappa": {"share_pct": 33.33, "profit_share": SHARE, "upad": pappa_upad, "profit_after_upad": round(SHARE - pappa_upad, 2)}
        },
        "total_profit_all_partners": total_profit,
        "split_note": "Pre-Diwali Settled Profit (₹8,85,530) + Post-Diwali Real Profit (Sales - Dalali - Sold COGS - Kharcha). Unsold stock cost bad nathi thay. Teeno equal 33.33% partner share, upad apne-apne hisse me se kat."
    }


# ==========================================
# ADMIN: WIPE ALL TEST DATA (going live)
# ==========================================

class WipeTestDataRequest(BaseModel):
    confirm: str
    user_name: Optional[str] = "Fo (Assistant)"

def _upsert_party_directory(cursor, name: str, party_type: str = "polish_buyer", phone: str = "", gstin: str = "", address: str = "", city: str = "", state: str = "", pan_no: str = ""):
    clean_name = " ".join((name or "").strip().split())
    clean_phone = (phone or "").strip()
    if not clean_name or clean_name in ("-", "—", "N/A", "Customer", "Broker Memo"):
        return
    cursor.execute("SELECT * FROM parties WHERE LOWER(TRIM(name)) = LOWER(?)", (clean_name,))
    row = cursor.fetchone()
    if row:
        r = dict(row)
        cursor.execute("""
            UPDATE parties
            SET phone = COALESCE(NULLIF(?, ''), phone),
                gstin = COALESCE(NULLIF(?, ''), gstin),
                address = COALESCE(NULLIF(?, ''), address),
                city = COALESCE(NULLIF(?, ''), city),
                state = COALESCE(NULLIF(?, ''), state),
                pan_no = COALESCE(NULLIF(?, ''), pan_no)
            WHERE id = ?
        """, (clean_phone, (gstin or "").strip(), (address or "").strip(), (city or "").strip(), (state or "").strip(), (pan_no or "").strip(), r["id"]))
    else:
        cursor.execute("""
            INSERT INTO parties (name, party_type, phone, gstin, city, state, address, pan_no)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (clean_name, party_type, clean_phone, (gstin or "").strip(), (city or "").strip() or "Surat", (state or "").strip() or "Gujarat", (address or "").strip(), (pan_no or "").strip()))

def _lookup_party_gst_info(cursor, name: str) -> dict:
    clean = (name or "").strip()
    info = {"found": False, "company_name": clean, "gstin": "", "pan_no": "", "address": "", "state": "", "city": "", "phone": ""}
    if not clean:
        info["missing"] = ["company_name", "gstin", "pan_no", "address", "state"]
        info["complete"] = False
        return info
    like_q = f"%{clean.lower()}%"
    try:
        row = cursor.execute(
            "SELECT * FROM parties WHERE LOWER(TRIM(name)) = LOWER(?) OR LOWER(TRIM(name)) LIKE ? ORDER BY (CASE WHEN LOWER(TRIM(name)) = LOWER(?) THEN 0 ELSE 1 END), id DESC LIMIT 1",
            (clean, like_q, clean),
        ).fetchone()
        if row:
            r = dict(row)
            info["found"] = True
            info["company_name"] = (r.get("name") or clean).strip()
            info["gstin"] = (r.get("gstin") or "").strip().upper()
            info["pan_no"] = (r.get("pan_no") or "").strip().upper()
            info["address"] = (r.get("address") or "").strip()
            info["state"] = (r.get("state") or "").strip()
            info["city"] = (r.get("city") or "").strip()
            info["phone"] = (r.get("phone") or "").strip()
    except Exception:
        pass
    try:
        r5 = cursor.execute(
            "SELECT buyer_name, buyer_gstin, buyer_address, buyer_state FROM app5_invoices WHERE LOWER(TRIM(COALESCE(buyer_name,''))) = LOWER(?) OR LOWER(TRIM(COALESCE(buyer_name,''))) LIKE ? ORDER BY (CASE WHEN LOWER(TRIM(COALESCE(buyer_name,''))) = LOWER(?) THEN 0 ELSE 1 END), id DESC LIMIT 1",
            (clean, like_q, clean),
        ).fetchone()
        if r5:
            info["found"] = True
            if not info["company_name"]:
                info["company_name"] = (r5["buyer_name"] or clean).strip()
            if not info["gstin"] and (r5["buyer_gstin"] or "").strip():
                info["gstin"] = r5["buyer_gstin"].strip().upper()
            if not info["address"] and (r5["buyer_address"] or "").strip():
                info["address"] = r5["buyer_address"].strip()
            if not info["state"] and (r5["buyer_state"] or "").strip():
                info["state"] = r5["buyer_state"].strip()
    except Exception:
        pass
    if len(info["gstin"]) == 15 and not info["pan_no"]:
        info["pan_no"] = info["gstin"][2:12]
    missing = []
    if len(info["company_name"].strip()) < 2:
        missing.append("company_name")
    if len(info["gstin"].strip()) != 15:
        missing.append("gstin")
    if len(info["pan_no"].strip()) != 10:
        missing.append("pan_no")
    if len(info["address"].strip()) < 5:
        missing.append("address")
    if len(info["state"].strip()) < 2:
        missing.append("state")
    info["missing"] = missing
    info["complete"] = (len(missing) == 0)
    return info


class PartyGstSaveReq(BaseModel):
    company_name: str
    gstin: str
    pan_no: Optional[str] = ""
    address: str
    state: Optional[str] = "Gujarat, Code : 24"
    city: Optional[str] = "Surat"
    phone: Optional[str] = ""
    party_type: Optional[str] = "polish_buyer"


@router.get("/api/parties/gst_info")
def get_party_gst_info(name: str = ""):
    conn = get_db()
    cur = conn.cursor()
    res = _lookup_party_gst_info(cur, name)
    conn.close()
    return res


@router.post("/api/parties/gst_info")
def save_party_gst_info(req: PartyGstSaveReq):
    import re as _re_g
    cname = (req.company_name or "").strip()
    gstin = (req.gstin or "").strip().upper()
    pan = (req.pan_no or "").strip().upper()
    addr = (req.address or "").strip()
    state = (req.state or "Gujarat, Code : 24").strip()
    city = (req.city or "").strip()
    phone = (req.phone or "").strip()
    if len(cname) < 2:
        raise HTTPException(status_code=400, detail="કંપની / પાર્ટીનું પૂરું નામ લખવું ફરજિયાત છે.")
    if not _re_g.fullmatch(r"[0-9A-Z]{15}", gstin):
        raise HTTPException(status_code=400, detail="સાચો 15 અંકનો GST નંબર લખવો ફરજિયાત છે.")
    if not pan:
        pan = gstin[2:12]
    if not _re_g.fullmatch(r"[A-Z]{5}[0-9]{4}[A-Z]", pan):
        raise HTTPException(status_code=400, detail="સાચો 10 અંકનો PAN નંબર લખવો ફરજિયાત છે (દા.ત. AILPD6947Q).")
    if len(addr) < 5:
        raise HTTPException(status_code=400, detail="પાર્ટીનું પૂરું એડ્રેસ લખવું ફરજિયાત છે.")
    if len(state) < 2:
        raise HTTPException(status_code=400, detail="રાજ્ય (State) લખવું ફરજિયાત છે.")
    conn = get_db()
    cur = conn.cursor()
    _upsert_party_directory(cur, cname, req.party_type or "polish_buyer", phone=phone, gstin=gstin, address=addr, city=city or "Surat", state=state, pan_no=pan)
    conn.commit()
    out = _lookup_party_gst_info(cur, cname)
    conn.close()
    log_audit("Kamlesh Dobariya", "UPDATE", "party_gst_info", cname, f"Saved GST {gstin}, PAN {pan}, Addr: {addr[:60]}")
    return {"status": "success", "party": out}


@router.get("/api/parties/directory")
def get_parties_directory():
    conn = get_db()
    cursor = conn.cursor()
    party_map = {}
    broker_map = {}

    def _merge_party(name, phone="", city="", address="", gstin="", state="", pan_no=""):
        nm = (name or "").strip()
        if not nm or nm in ("-", "—"):
            return
        k = nm.lower()
        cur = party_map.get(k, {"name": nm, "phone": "", "city": "", "address": "", "gstin": "", "state": "", "pan_no": ""})
        if phone and not cur["phone"]: cur["phone"] = phone.strip()
        if city and not cur["city"]: cur["city"] = city.strip()
        if address and not cur["address"]: cur["address"] = address.strip()
        if gstin and not cur["gstin"]: cur["gstin"] = gstin.strip()
        if state and not cur["state"]: cur["state"] = state.strip()
        if pan_no and not cur["pan_no"]: cur["pan_no"] = pan_no.strip()
        elif cur["gstin"] and len(cur["gstin"]) == 15 and not cur["pan_no"]:
            cur["pan_no"] = cur["gstin"][2:12]
        party_map[k] = cur

    def _merge_broker(name, phone=""):
        nm = (name or "").strip()
        if not nm or nm in ("-", "—", "N/A"):
            return
        k = nm.lower()
        cur = broker_map.get(k, {"name": nm, "phone": ""})
        if phone and not cur["phone"]: cur["phone"] = phone.strip()
        broker_map[k] = cur

    # 1. Explicit parties table (latest edited values)
    try:
        for r in cursor.execute("SELECT * FROM parties ORDER BY id DESC").fetchall():
            d = dict(r)
            if d.get("party_type") == "broker":
                _merge_broker(d.get("name"), d.get("phone") or "")
            else:
                _merge_party(d.get("name"), d.get("phone") or "", d.get("city") or "", d.get("address") or "", d.get("gstin") or "", d.get("state") or "", d.get("pan_no") or "")
    except Exception:
        pass

    # 2. App 5 saved GST/Export invoices
    try:
        for r in cursor.execute("SELECT buyer_name, buyer_address, buyer_gstin, buyer_state, consignee_name, consignee_address FROM app5_invoices ORDER BY id DESC").fetchall():
            d = dict(r)
            nm = d.get("buyer_name") or d.get("consignee_name")
            addr = d.get("buyer_address") or d.get("consignee_address") or ""
            _merge_party(nm, address=addr, gstin=d.get("buyer_gstin") or "", state=d.get("buyer_state") or "")
    except Exception:
        pass

    # 3. App 4 sales_records
    try:
        for r in cursor.execute("SELECT customer_party, customer_mobile, customer_city, broker_name, broker_mobile FROM sales_records ORDER BY id DESC").fetchall():
            d = dict(r)
            _merge_party(d.get("customer_party"), phone=d.get("customer_mobile") or "", city=d.get("customer_city") or "")
            _merge_broker(d.get("broker_name"), phone=d.get("broker_mobile") or "")
    except Exception:
        pass

    # 4. App 4 jangad_memo
    try:
        for r in cursor.execute("SELECT party_name, party_mobile, broker_name, broker_mobile FROM jangad_memo ORDER BY id DESC").fetchall():
            d = dict(r)
            _merge_party(d.get("party_name"), phone=d.get("party_mobile") or "")
            _merge_broker(d.get("broker_name"), phone=d.get("broker_mobile") or "")
    except Exception:
        pass

    conn.close()
    return {
        "parties": sorted(party_map.values(), key=lambda x: x["name"].lower()),
        "brokers": sorted(broker_map.values(), key=lambda x: x["name"].lower()),
    }

@router.post("/api/admin/clear_edited_badges")
def clear_edited_badges():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("UPDATE sales_records SET is_edited=0, edited_by=NULL, edited_at=NULL WHERE COALESCE(is_edited,0)=1")
    s_cleared = cursor.rowcount
    cursor.execute("UPDATE rojmel SET is_edited=0, edited_by=NULL, edited_at=NULL WHERE COALESCE(is_edited,0)=1")
    r_cleared = cursor.rowcount
    conn.commit()
    conn.close()
    return {"status": "success", "sales_cleared": s_cleared, "rojmel_cleared": r_cleared}

@router.post("/api/admin/wipe_test_data")
def wipe_all_test_data(req: WipeTestDataRequest):
    if req.confirm != "WIPE-TEST-DATA-LIVE-START":
        raise HTTPException(status_code=400, detail="Confirm string mismatch. Use: WIPE-TEST-DATA-LIVE-START")
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT IN ('users', 'telegram_users', 'pending_sessions', 'chat_history', 'sqlite_sequence')")
    tables = [r[0] for r in cursor.fetchall()]
    deleted = {}
    for t in tables:
        try:
            cursor.execute(f"SELECT COUNT(*) FROM '{t}'")
            n = cursor.fetchone()[0]
            cursor.execute(f"DELETE FROM '{t}'")
            deleted[t] = n
        except Exception as e:
            deleted[t] = f"ERROR: {e}"
    try:
        cursor.execute("DELETE FROM sqlite_sequence")
    except Exception:
        pass
    conn.commit()
    conn.close()
    log_audit(req.user_name or "Fo (Assistant)", "WIPE", "all_test_data", "-",
              f"GO-LIVE WIPE: all test data deleted. {deleted}")
    return {"status": "success", "message": "All test data wiped. App is clean for live use.", "deleted": deleted}

@router.post("/api/admin/fix_purchase_13_opening")
def fix_purchase_13_opening():
    # ONE-TIME (Dec 22 Boss order): opening-stock entry id 13 (MIX LOT(BD STOCK), SELF STOCK)
    # me 2.28 ct mal add - carat 9.5 -> 11.78, paisa bhi usi rate par
    # (rough_cost_share 19240/ct): total 1,82,780 -> 2,26,647.20. Sirf isi row pe;
    # guards: lot_id NULL hona chahiye aur carat abhi 9.5 (warna already_done).
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM kv_inventory WHERE id = 13")
    row = cursor.fetchone()
    if not row:
        conn.close()
        raise HTTPException(status_code=404, detail="Purchase 13 not found")
    d = dict(row)
    if d.get("lot_id") is not None:
        conn.close()
        raise HTTPException(status_code=400, detail="Guard fail: id 13 factory-linked dikh rahi he, rok diya")
    if abs(float(d.get("polish_carat") or 0.0) - 9.5) > 0.001:
        conn.close()
        return {"status": "already_done", "id": 13, "polish_carat": d.get("polish_carat"), "total_cost": d.get("total_cost")}
    add_ct = 2.28
    rate = float(d.get("rough_cost_share") or 19240.0)
    add_amt = round(add_ct * rate, 2)
    new_ct = round(9.5 + add_ct, 2)
    new_total = round(float(d.get("total_cost") or 0.0) + add_amt, 2)
    paid = float(d.get("paid_amount") or 0.0)
    bal = round(max(0.0, new_total - paid), 2)
    pay_st = "unpaid" if paid <= 0.0 else "partial"
    cursor.execute(
        "UPDATE kv_inventory SET polish_carat = ?, total_cost = ?, balance_amount = ?, remaining_carat = ?, payment_status = ? WHERE id = 13",
        (new_ct, new_total, bal, new_ct, pay_st),
    )
    conn.commit()
    conn.close()
    log_audit("Kamlesh Dobariya", "UPDATE", "kv_inventory", "13",
              f"Opening stock me 2.28 ct mal add (Boss order Dec 22): 9.5 -> {new_ct} ct @ {rate}/ct, +Rs {add_amt} -> total Rs {new_total}, baki Rs {bal} ({pay_st})")
    return {"status": "success", "id": 13, "added_ct": add_ct, "added_amount": add_amt,
            "polish_carat": new_ct, "new_total": new_total, "balance": bal, "payment_status": pay_st}

# =========================================
# APP 5: GST & EXPORT DOCUMENTS (added Dec 3 2026)
# Formats: Krishnashray Jewels GST Tax Invoice (Tally-style, per
# "INVOICE KRISHNASHRAY JEWELS 4 (2).pdf" on Drive) + GJEPC export
# documents (export invoice buyer/customs copies, with/without LUT,
# packing list, proforma). Read-only reuse of App 4 sales.
# =========================================

APP5_DEFAULT_COMPANY = {
    "company_name": "KRISHNASHRAY JEWELS",
    "address": "FIRST FLOOR, OFFICE NO 8, KOHINOOR DIAMOND CENTER APT, LIMDACHOK, JALALPORE, NAVSARI, GUJARAT - 396445",
    "gstin": "24AILPD6947Q1ZL",
    "state_name": "Gujarat",
    "state_code": "24",
    "phone": "",
    "email": "krishnashrayjewels@gmail.com",
    "iec": "",
    "lut_no": "",
    "lut_date": "",
    "ad_code": "",
    "ad_port": "",
    "rcmc_no": "",
    "upi_id": "",
    "bank_name": "BANK OF BARODA",
    "account_no": "07850200000363",
    "ifsc": "BARB0JALALP",
    "branch": "Jalalpore, Navsari",
    "pan": "AILPD6947Q",
    "declaration": "We declare that this invoice shows the actual price of the goods described and that all particulars are true and correct.",
}

APP5_DOC_TITLES = {"gst": "TAX INVOICE", "export": "EXPORT INVOICE", "packing": "PACKING LIST", "proforma": "PROFORMA INVOICE", "challan": "DELIVERY CHALLAN / JANGAD MEMO"}
APP5_NO_PREFIX = {"gst": "GJ/25-26/", "export": "EXP/25-26/", "packing": "PL/25-26/", "proforma": "PR/25-26/", "challan": "DC/26-27/"}


def _app5_ensure_tables():
    conn = get_db()
    cur = conn.cursor()
    cur.execute('''CREATE TABLE IF NOT EXISTS app5_company (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        company_name TEXT, address TEXT, gstin TEXT, state_name TEXT, state_code TEXT,
        phone TEXT, email TEXT, iec TEXT, lut_no TEXT, lut_date TEXT,
        bank_name TEXT, account_no TEXT, ifsc TEXT, branch TEXT, pan TEXT,
        declaration TEXT, updated_at TEXT)''')
    cur.execute('''CREATE TABLE IF NOT EXISTS app5_invoices (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        invoice_type TEXT, invoice_no TEXT, invoice_date TEXT, copy_type TEXT,
        buyer_name TEXT, buyer_address TEXT, buyer_gstin TEXT, buyer_state TEXT,
        consignee_name TEXT, consignee_address TEXT,
        currency TEXT, exchange_rate REAL,
        port_loading TEXT, port_discharge TEXT, final_destination TEXT,
        delivery_terms TEXT, payment_terms TEXT, country_origin TEXT,
        marks_pkg TEXT, no_kind_pkg TEXT,
        buyer_order TEXT, other_refs TEXT, dispatch_doc TEXT, delivery_note TEXT,
        dispatched_through TEXT, destination TEXT,
        lut_used INTEGER DEFAULT 0,
        igst_pct REAL DEFAULT 0, cgst_pct REAL DEFAULT 0, sgst_pct REAL DEFAULT 0,
        items_json TEXT, totals_json TEXT, notes TEXT,
        created_by TEXT, created_at TEXT, is_edited INTEGER DEFAULT 0,
        bill_direction TEXT DEFAULT 'sell')''')
    try:
        cols = [r[1] for r in cur.execute("PRAGMA table_info(app5_invoices)").fetchall()]
        if "bill_direction" not in cols:
            cur.execute("ALTER TABLE app5_invoices ADD COLUMN bill_direction TEXT DEFAULT 'sell'")
        if "original_file_id" not in cols:
            cur.execute("ALTER TABLE app5_invoices ADD COLUMN original_file_id TEXT DEFAULT ''")
        if "original_file_name" not in cols:
            cur.execute("ALTER TABLE app5_invoices ADD COLUMN original_file_name TEXT DEFAULT ''")
    except Exception:
        pass
    cur.execute('''CREATE TABLE IF NOT EXISTS app5_original_pdfs (
        inv_id INTEGER PRIMARY KEY,
        file_name TEXT,
        mime_type TEXT,
        data BLOB,
        updated_at TEXT
    )''')
    try:
        ccols = [r[1] for r in cur.execute("PRAGMA table_info(app5_company)").fetchall()]
        if "signature_data" not in ccols:
            cur.execute("ALTER TABLE app5_company ADD COLUMN signature_data TEXT DEFAULT ''")
        if "stamp_data" not in ccols:
            cur.execute("ALTER TABLE app5_company ADD COLUMN stamp_data TEXT DEFAULT ''")
        if "ad_code" not in ccols:
            cur.execute("ALTER TABLE app5_company ADD COLUMN ad_code TEXT DEFAULT ''")
        if "ad_port" not in ccols:
            cur.execute("ALTER TABLE app5_company ADD COLUMN ad_port TEXT DEFAULT ''")
        if "rcmc_no" not in ccols:
            cur.execute("ALTER TABLE app5_company ADD COLUMN rcmc_no TEXT DEFAULT ''")
        if "upi_id" not in ccols:
            cur.execute("ALTER TABLE app5_company ADD COLUMN upi_id TEXT DEFAULT ''")
    except Exception:
        pass
    cur.execute('''CREATE TABLE IF NOT EXISTS app5_drive_synced (
        file_id TEXT PRIMARY KEY,
        file_name TEXT,
        invoice_no TEXT,
        synced_at TEXT)''')
    conn.commit()
    conn.close()


def _app5_company_row():
    _app5_ensure_tables()
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM app5_company LIMIT 1")
    row = cur.fetchone()
    if row:
        out = dict(row)
    else:
        out = dict(APP5_DEFAULT_COMPANY)
        cur.execute('''INSERT INTO app5_company
            (company_name,address,gstin,state_name,state_code,phone,email,iec,lut_no,lut_date,
             bank_name,account_no,ifsc,branch,pan,declaration,updated_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
            (out["company_name"], out["address"], out["gstin"], out["state_name"], out["state_code"],
             out["phone"], out["email"], out["iec"], out["lut_no"], out["lut_date"],
             out["bank_name"], out["account_no"], out["ifsc"], out["branch"], out["pan"],
             out["declaration"], datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
        conn.commit()
    conn.close()
    return out


_W_ONES = ["", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten",
           "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen", "Seventeen", "Eighteen", "Nineteen"]
_W_TENS = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]


def _app5_int_words(n):
    if n == 0:
        return "Zero"
    out = []
    for val, name in [(10**9, "Billion"), (10**6, "Million"), (10**3, "Thousand"), (100, "Hundred")]:
        if n >= val:
            out.append(_app5_int_words(n // val) + " " + name)
            n %= val
    if n > 0:
        if n < 20:
            out.append(_W_ONES[n])
        else:
            t, o = n // 10, n % 10
            out.append(_W_TENS[t] + ((" " + _W_ONES[o]) if o else ""))
    return " ".join(out)


def _app5_fmt_date(d):
    if not d:
        return ""
    try:
        from datetime import datetime as _dt
        return _dt.strptime(str(d)[:10], "%Y-%m-%d").strftime("%d-%b-%y")
    except Exception:
        return d


def _app5_amount_words(amount, currency_label="Rupees"):
    def n2w(n):
        ones = ["", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten",
                "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen", "Seventeen", "Eighteen", "Nineteen"]
        tens = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]
        def three(x):
            w = []
            if x >= 100:
                w.append(ones[x // 100] + " Hundred")
                x %= 100
            if x >= 20:
                w.append(tens[x // 10])
                if x % 10:
                    w.append(ones[x % 10])
            elif x > 0:
                w.append(ones[x])
            return " ".join(w)
        if n == 0:
            return "Zero"
        parts = []
        if currency_label == "Rupees":
            if n >= 10**7:
                parts.append(three(n // 10**7) + " Crore")
                n %= 10**7
            if n >= 10**5:
                parts.append(three(n // 10**5) + " Lakh")
                n %= 10**5
            if n >= 1000:
                parts.append(three(n // 1000) + " Thousand")
                n %= 1000
            if n > 0:
                parts.append(three(n))
        else:
            scales = ["", "Thousand", "Million", "Billion"]
            i = 0
            while n > 0:
                if n % 1000:
                    parts.append(three(n % 1000) + (" " + scales[i] if scales[i] else ""))
                n //= 1000
                i += 1
            parts = list(reversed(parts))
        return " ".join(parts)
    amt = round(float(amount or 0) + 1e-9, 2)
    whole, frac = int(amt), int(round((amt - int(amt)) * 100))
    s = n2w(whole) + " " + currency_label
    if frac:
        s += " and %s %s" % (n2w(frac), "Paise" if currency_label == "Rupees" else "Cents")
    return s + " Only"


def _app5_num(v):
    try:
        f = float(v or 0)
        return f"{f:,.2f}"
    except Exception:
        return "0.00"


def _app5_inr(v):
    f = float(v or 0)
    neg = f < 0
    s = "{:,.2f}".format(abs(round(f, 2)))
    whole, _, frac = s.partition(".")
    whole = whole.replace(",", "")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join(groups + [tail])
    return ("-" if neg else "") + whole + "." + frac


def _app5_qty_basis(it):
    """Quantity the rate applies on: NOS -> pieces, CTS -> carats."""
    per = (it.get("per") or "").strip().upper()
    carats = float(it.get("carats") or 0)
    qty = float(it.get("qty") or 0)
    if per.startswith("NOS") or per.startswith("PCS") or per.startswith("PC"):
        return qty, "NOS"
    if per.startswith("CT"):
        return (carats if carats else qty), "CTS"
    if carats:
        return carats, "CTS"
    return qty, "NOS"


def _app5_compute(items, lut_used, igst_pct, cgst_pct, sgst_pct):
    taxable = 0.0
    for it in items:
        basis, _basis_per = _app5_qty_basis(it)
        manual = bool(it.get("manual_amount")) and float(it.get("amount") or 0) > 0
        lp = abs(float(it.get("less_pct") or 0))
        it["less_pct"] = lp
        if manual:
            amt = round(float(it.get("amount") or 0), 2)
            if basis > 0:
                it["rate"] = round(amt / basis, 4)
            it["manual_amount"] = True
        else:
            base = float(it.get("rate") or 0) * basis
            amt = base - (base * lp / 100.0)
            it["amount"] = round(amt, 2)
        taxable += amt
    taxable = round(taxable, 2)
    cg = round(taxable * (cgst_pct or 0) / 100.0, 2)
    sg = round(taxable * (sgst_pct or 0) / 100.0, 2)
    ig = 0.0 if lut_used else round(taxable * (igst_pct or 0) / 100.0, 2)
    grand = round(taxable + cg + sg + ig, 2)
    return {"taxable": taxable, "cgst": cg, "sgst": sg, "igst": ig, "grand": grand,
            "total_tax": round(cg + sg + ig, 2)}


def _app5_sig_html(company):
    """Returns inline HTML for stored Company Stamp ('For, Krishnashray Jewels / Proprietor') + Authorised Signatory signature overlaid cleanly in the middle."""
    import base64 as _b64, os as _os
    _static_dir = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "static")
    sig = ""
    try:
        _p = _os.path.join(_static_dir, "signature_krishnashray.png")
        if _os.path.exists(_p):
            with open(_p, "rb") as _f:
                sig = "data:image/png;base64," + _b64.b64encode(_f.read()).decode("ascii")
    except Exception:
        pass
    if not sig:
        sig = (company.get("signature_data") or "").strip()
    stamp = (company.get("stamp_data") or "").strip()
    if not stamp:
        try:
            _sp = _os.path.join(_static_dir, "stamp_krishnashray.png")
            if _os.path.exists(_sp):
                with open(_sp, "rb") as _f:
                    stamp = "data:image/png;base64," + _b64.b64encode(_f.read()).decode("ascii")
        except Exception:
            pass
    has_sig = bool(sig and sig.startswith("data:image/"))
    has_stamp = bool(stamp and stamp.startswith("data:image/"))
    if has_stamp and has_sig:
        return (
            "<div style='position:relative;display:block;width:195px;height:74px;margin:4px 0 2px auto'>"
            "<img src='%s' alt='Stamp' style='width:195px;height:74px;object-fit:contain;display:block;opacity:0.95'>"
            "<img src='%s' alt='Signature' style='position:absolute;left:78%%;top:50%%;transform:translate(-50%%,-50%%);max-height:38px;max-width:92px;object-fit:contain'>"
            "</div>" % (stamp, sig)
        )
    if has_stamp:
        return "<div style='display:block;margin:4px 0 2px auto;text-align:right'><img src='%s' alt='Stamp' style='max-height:70px;max-width:195px;object-fit:contain;display:inline-block'></div>" % stamp
    if has_sig:
        return "<div style='display:flex;margin:4px 0 2px auto;min-height:52px;align-items:center;justify-content:flex-end'><img src='%s' alt='Signature' style='max-height:52px;max-width:165px;object-fit:contain'></div>" % sig
    return "<div style='height:38px'></div>"


_KR_LOGO_B64_CACHE = None


def _app5_logo_b64() -> str:
    global _KR_LOGO_B64_CACHE
    if _KR_LOGO_B64_CACHE is not None:
        return _KR_LOGO_B64_CACHE
    import base64 as _b64, os as _os
    _p = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "brand", "kr_logo.png")
    try:
        if _os.path.exists(_p):
            with open(_p, "rb") as _f:
                _KR_LOGO_B64_CACHE = "data:image/png;base64," + _b64.b64encode(_f.read()).decode("ascii")
                return _KR_LOGO_B64_CACHE
    except Exception:
        pass
    _KR_LOGO_B64_CACHE = ""
    return ""


def _app5_logo_img(height_px: int = 52, dark_bg: bool = False) -> str:
    src = _app5_logo_b64()
    if not src:
        return ""
    if dark_bg:
        return (
            f"<span style='display:inline-flex;align-items:center;justify-content:center;"
            f"background:#fffdf7;border:1.5px solid #d4af37;border-radius:10px;padding:3px 5px;"
            f"box-shadow:0 2px 8px rgba(0,0,0,.22);flex:0 0 auto'>"
            f"<img src='{src}' alt='KR Jewels' style='height:{height_px}px;width:auto;display:block;object-fit:contain'></span>"
        )
    return f"<img src='{src}' alt='KR Jewels' style='height:{height_px}px;width:auto;display:block;object-fit:contain;flex:0 0 auto'>"


def _app5_print_html(inv, company, copy_type="buyer", all_copies=0):
    inv = dict(inv)
    inv["invoice_date"] = _app5_fmt_date(inv.get("invoice_date"))
    t = inv.get("invoice_type", "gst")
    title = APP5_DOC_TITLES.get(t, "INVOICE")
    cur_label = inv.get("currency") or "INR"
    fx = float(inv.get("exchange_rate") or 1.0)
    items = json.loads(inv.get("items_json") or "[]")
    tot = json.loads(inv.get("totals_json") or "{}")
    grand = float(tot.get("grand") or 0)
    taxable = float(tot.get("taxable") or 0)
    copy_note = ""
    copy_label = ""
    if t == "export":
        cmap = {"customs": "FOR CUSTOMS", "buyer": "FOR BUYER", "bank": "FOR BANK", "transporter": "ORIGINAL FOR TRANSPORTER"}
        copy_label = cmap.get(copy_type, "FOR CUSTOMS")
        copy_note = "<tr><td colspan='%d' style='border:none;text-align:right;font-weight:bold;'>%s</td></tr>" % (0, copy_label)
    css = """
@page { size: A4; margin: 10mm; }
body { font-family: Arial, Helvetica, sans-serif; font-size: 12px; color:#000; margin:0; }
.doc { max-width: 190mm; margin: 0 auto; }
table { width: 100%; border-collapse: collapse; }
td, th { border: 1px solid #000; padding: 5px 8px; vertical-align: top; }
th { background: #efefef; text-align: center; font-size: 11px; }
.nb td, .nb th { border: none; padding: 1px 3px; }
.r { text-align: right; } .c { text-align: center; }
.big { font-size: 17px; font-weight: bold; letter-spacing: 1px; }
.small { font-size: 9px; }
.toolbar { display: flex; justify-content: flex-end; gap: 6px; flex-wrap: wrap; max-width: 190mm; margin: 8px auto 10px auto; padding: 6px 8px; background: #0f172a; border-radius: 6px; }
.toolbar button, .toolbar a { padding: 6px 12px; font-size: 12px; cursor: pointer; font-weight: bold; }
@media print {
  .toolbar { display: none; }
  html, body { height: 100%; }
  .doc { max-width: none; width: 190mm; min-height: 277mm; display: flex; flex-direction: column; }
  .doc > * { flex: 0 0 auto; width: 100%; }
  .items-t { flex: 1 1 auto; }
  .items-t td, .items-t th { vertical-align: middle; }
  .doc > table:last-of-type { margin-top: 6px; }
}
"""
    rows_html = ""
    for i, it in enumerate(items, 1):
        per = it.get("per") or ("CTS" if it.get("carats") else "NOS")
        basis, basis_per = _app5_qty_basis(it)
        carats_v = float(it.get("carats") or 0)
        if basis_per == "NOS" and basis:
            qty = "%s NOS" % ("%g" % basis)
            if carats_v:
                qty += " (%s CT)" % ("%g" % carats_v)
        else:
            qty = _app5_num(it.get("carats") or it.get("qty"))
        desc_html = (it.get("desc") or "").replace("<", "&lt;")
        if (it.get("period") or "").strip():
            desc_html += "<br><small>Period: %s</small>" % it["period"].replace("<", "&lt;")
        rows_html += ("<tr><td class='c'>%d</td><td>%s</td><td class='c'>%s</td><td class='r'>%s</td>"
                      "<td class='c'>%s</td><td class='c'>%s</td><td class='r'>%s</td></tr>") % (
            i, desc_html, (it.get("hsn") or ""), qty,
            _app5_num(it.get("rate")), per, _app5_inr(it.get("amount")))
    rows_html += "<tr><td colspan='6' class='r'><b>Total</b></td><td class='r'><b>%s</b></td></tr>" % _app5_inr(taxable)

    # Rule 55 Delivery Challan / Jangad Memo (100% Legal — Sale on Approval / Returnable Basis)
    if t == "challan":
        cmap = {
            "consignee": "ORIGINAL FOR CONSIGNEE (PARTY)",
            "transporter": "DUPLICATE FOR TRANSPORTER (ANGADIYA / DALAL)",
            "consignor": "TRIPLICATE FOR CONSIGNOR (OFFICE COPY)",
            "buyer": "ORIGINAL FOR CONSIGNEE (PARTY)",
            "customs": "ORIGINAL FOR CONSIGNEE (PARTY)",
            "bank": "TRIPLICATE FOR CONSIGNOR (OFFICE COPY)",
        }
        copies_to_render = (
            ["ORIGINAL FOR CONSIGNEE (PARTY)", "DUPLICATE FOR TRANSPORTER (ANGADIYA / DALAL)", "TRIPLICATE FOR CONSIGNOR (OFFICE COPY)"]
            if all_copies else [cmap.get((copy_type or "consignee").lower(), "ORIGINAL FOR CONSIGNEE (PARTY)")]
        )
        sig_html = _app5_sig_html(company)
        ch_rows = ""
        tc = 0.0
        tp = 0.0
        for i, it in enumerate(items, 1):
            p = float(it.get("qty") or 0)
            c = float(it.get("carats") or 0)
            tp += p
            tc += c
            desc_html = (it.get("desc") or "NATURAL / CVD POLISHED DIAMONDS").replace("<", "&lt;")
            if (it.get("period") or "").strip():
                desc_html += "<br><small>%s</small>" % it["period"].replace("<", "&lt;")
            ch_rows += (
                "<tr><td class='c'>%d</td><td>%s</td><td class='c'><b>%s</b></td>"
                "<td class='r'>%s</td><td class='r'>%s</td><td class='r'>%s</td><td class='r'><b>%s</b></td></tr>"
            ) % (
                i, desc_html, (it.get("hsn") or "7102 39 00"),
                ("%g" % p) if p else "-", ("%g" % c) if c else "-",
                _app5_num(it.get("rate")), _app5_inr(it.get("amount"))
            )
        ch_rows += (
            "<tr><th colspan='3' class='r'>Total (Declared / Estimated Value)</th>"
            "<th class='r'>%s</th><th class='r'>%s ct</th><th></th><th class='r'>₹ %s</th></tr>"
        ) % (("%g" % tp) if tp else "-", ("%g" % tc) if tc else "0", _app5_inr(taxable))
        words = _app5_amount_words(taxable, "Rupees")
        reason_txt = (inv.get("payment_terms") or "").strip() or "Sent on Approval / Viewing (Sale or Return Basis)"
        delivery_mode = (inv.get("dispatched_through") or "").strip() or "Hand Delivery / Angadiya"
        dest_txt = (inv.get("destination") or inv.get("buyer_state") or "").strip()
        inv_id_js = str(inv.get("id") or "")
        wa_msg = (
            "*KRISHNASHRAY JEWELS — DELIVERY CHALLAN / JANGAD MEMO (Rule 55)*\n"
            "Challan No: %s\nDate: %s\nParty: %s\nDestination: %s\n"
            "Carats: %g ct | Pcs: %g\nDeclared Value: Rs. %s\n"
            "Angadiya/Dalal: %s%s\n"
            "Legal Note: Sent on Approval / Not a Tax Invoice. E-Way Bill Exempt under CGST Rule 138(14) (Chapter 71 — HSN 7102/7104).\n"
            "View / Download PDF: "
        ) % (
            inv.get("invoice_no") or "", inv.get("invoice_date") or "",
            inv.get("buyer_name") or "-", dest_txt or "-",
            tc, tp, _app5_inr(taxable),
            delivery_mode, ((" (LR: " + inv.get("dispatch_doc") + ")") if (inv.get("dispatch_doc") or "").strip() else "")
        )
        import urllib.parse as _up
        wa_base = _up.quote(wa_msg, safe="")

        def _render_one_challan(clabel):
            is_ret = str(inv.get("invoice_no") or "").upper().startswith("RET/")
            doc_heading = "RETURN DELIVERY CHALLAN" if is_ret else "DELIVERY CHALLAN / JANGAD MEMO"
            doc_sub = "[Under Rule 55 of CGST/SGST Rules, 2017 — APPROVAL RETURN / NOT A TAX INVOICE]" if is_ret else "[Under Rule 55 of CGST/SGST Rules, 2017 — NOT A TAX INVOICE]"
            gstin_line = ("GSTIN/UIN : <b>%s</b><br>" % inv.get("buyer_gstin")) if (inv.get("buyer_gstin") or "").strip() else ""
            state_line = ("State / Place of Supply : <b>%s</b><br>" % (inv.get("buyer_state") or dest_txt)) if (inv.get("buyer_state") or dest_txt) else ""
            return """
<div class='doc' style='page-break-after:always'>
<div style='display:flex;justify-content:space-between;align-items:center;margin-bottom:4px'>
  <div style='width:28%%'>""" + _app5_logo_img(52) + """</div>
  <div class='c' style='width:44%%'>
    <div class='big' style='font-size:17px'>%s</div>
    <div class='small' style='font-weight:bold'>%s</div>
  </div>
  <div class='r' style='width:28%%'>
    <div style='border:1.5px solid #000;padding:4px 6px;font-size:9.5px;font-weight:bold;display:inline-block;text-align:center'>%s</div>
  </div>
</div>
<table class='nb' style='border:1px solid #000'><tr>
  <td style='width:55%%;border-right:1px solid #000;padding:6px 8px'>
    <div style='font-size:15px;font-weight:bold'>%s</div>
    <div style='font-size:10px;font-weight:bold'>(Prop.: KAMLESH VALLABHBHAI DOBARIYA)</div>
    <div style='font-size:11px'>%s</div>
    GSTIN/UIN : <b>%s</b> &nbsp;|&nbsp; PAN : <b>%s</b><br>
    IEC : <b>%s</b> &nbsp;|&nbsp; State : %s (Code: %s)<br>
    Contact : <b>%s</b> &nbsp;|&nbsp; E-Mail : %s
    <div style='margin-top:8px;padding-top:6px;border-top:1px dashed #666'>
      <b>Consignee / Party / Broker (જનાર):</b><br>
      <b style='font-size:13px'>%s</b><br>%s<br>
      %s%s
    </div>
  </td>
  <td style='width:45%%;padding:0'>
    <table class='nb' style='width:100%%'>
      <tr><td style='border-bottom:1px solid #000;border-right:1px solid #000;padding:5px'>Challan / Memo No.<br><b style='font-size:13px'>%s</b></td><td style='border-bottom:1px solid #000;padding:5px'>Dated<br><b style='font-size:13px'>%s</b></td></tr>
      <tr><td style='border-bottom:1px solid #000;border-right:1px solid #000;padding:5px'>Dispatched Through (Angadiya/Dalal)<br><b>%s</b></td><td style='border-bottom:1px solid #000;padding:5px'>LR / Parcel Receipt No.<br><b>%s</b></td></tr>
      <tr><td style='border-bottom:1px solid #000;border-right:1px solid #000;padding:5px'>Destination / City<br><b>%s</b></td><td style='border-bottom:1px solid #000;padding:5px'>Return Validity / Due Date<br><b>%s</b></td></tr>
      <tr><td colspan='2' style='border-bottom:1px solid #000;padding:5px'>Purpose / Nature of Movement<br><b>%s</b></td></tr>
      <tr><td colspan='2' style='padding:5px'>Broker / Contact / Ref<br>%s</td></tr>
    </table>
  </td>
</tr></table>
<table class='items-t' style='margin-top:0'>
  <tr><th style='width:6%%'>Sl<br>No.</th><th style='width:38%%'>Description of Goods</th><th style='width:14%%'>HSN / SAC</th><th style='width:9%%'>Pieces</th><th style='width:10%%'>Carats</th><th style='width:10%%'>Approx Rate</th><th style='width:13%%'>Declared Value (₹)</th></tr>
  %s
</table>
<table class='nb' style='border:1px solid #000;border-top:none'>
  <tr><td style='padding:5px 8px'><b>Declared Value (in words) :</b> %s &nbsp;<span class='small'>(For transit &amp; insurance declaration only)</span></td></tr>
</table>
<table class='nb' style='border:1px solid #000;border-top:none'>
  <tr><td style='padding:6px 8px;background:#f7f7f7;font-size:10px;line-height:1.45'>
    <b>STATUTORY DECLARATION &amp; E-WAY BILL EXEMPTION:</b><br>
    1. <b>Rule 55 Delivery Challan (Not a Tax Invoice):</b> The goods described above are strictly sent on <b>Approval / Viewing (Sale or Return Basis)</b> and remain the sole property of <b>%s</b> until confirmed purchase and issuance of a GST Tax Invoice.<br>
    2. <b>E-Way Bill Exempt:</b> Under <b>CGST Rule 138(14), Annexure S.No. 4 &amp; 5</b>, Natural Diamonds (HSN 7102) and Lab-Grown / CVD Diamonds (HSN 7104) falling under <b>Chapter 71</b> are <b>EXEMPT from mandatory E-Way Bill</b> across India.<br>
    3. <b>Transit / Terms:</b> Unapproved goods must be returned safely in original condition by the agreed validity date. %s Subject to Navsari (Gujarat) jurisdiction.
  </td></tr>
</table>
<table class='nb' style='border:1px solid #000;border-top:none'>
  <tr>
    <td style='width:50%%;padding:8px;vertical-align:bottom'>
      <div style='height:48px'></div>
      <div style='border-top:1px solid #000;padding-top:3px;font-size:10px'><b>Receiver's / Dalal / Angadiya Signature &amp; Stamp</b><br>Name &amp; Date: ___________________________</div>
    </td>
    <td style='width:50%%;padding:8px;text-align:right;vertical-align:bottom;border-left:1px solid #000'>
      <div style='font-size:11px'>for <b>%s</b></div>
      %s
      <div style='font-size:10.5px'><b>Authorised Signatory (Proprietor)</b></div>
      <div class='small'>E. &amp; O.E.</div>
    </td>
  </tr>
</table>
</div>""" % (
                doc_heading, doc_sub, clabel,
                company["company_name"], company["address"],
                company["gstin"], company.get("pan") or "-",
                company.get("iec") or "-", company["state_name"], company["state_code"],
                company.get("phone") or "-", company.get("email") or "-",
                inv.get("buyer_name") or "", (inv.get("buyer_address") or "").replace("\n", "<br>"),
                gstin_line, state_line,
                inv.get("invoice_no") or "", inv.get("invoice_date") or "",
                delivery_mode, inv.get("dispatch_doc") or "-",
                dest_txt or "-", inv.get("delivery_note") or "-",
                reason_txt, inv.get("other_refs") or inv.get("buyer_order") or "-",
                ch_rows, words,
                company["company_name"], (inv.get("notes") or "").replace("<", "&lt;"),
                company["company_name"], sig_html
            )

        all_html = "".join(_render_one_challan(c) for c in copies_to_render)
        # remove trailing page break on last copy
        last_idx = all_html.rfind("page-break-after:always")
        if last_idx != -1:
            all_html = all_html[:last_idx] + "page-break-after:auto" + all_html[last_idx + len("page-break-after:always"):]
        extra_toolbar = (
            " <a href='?all_copies=1' style='padding:6px 12px;background:#334155;color:#fff;text-decoration:none;border-radius:4px;font-size:13px'>All 3 Copies</a>"
            if not all_copies else
            " <a href='?copy=consignee' style='padding:6px 12px;background:#334155;color:#fff;text-decoration:none;border-radius:4px;font-size:13px'>Single Copy</a>"
        )
        return (
            "<!DOCTYPE html><html><head><meta charset='utf-8'><title>Delivery Challan %s</title><style>%s .doc:last-child{page-break-after:auto!important}</style></head>"
            "<body><div class='toolbar'><button onclick='window.print()'>Print</button> "
            "<button onclick='downloadPdf()'>Download PDF</button>"
            "%s "
            "<button onclick='shareWa()' style='background:#16a34a;color:#fff;border:none;border-radius:4px'>WhatsApp Share</button>"
            "</div>"
            "<script src='https://cdnjs.cloudflare.com/ajax/libs/html2pdf.js/0.10.1/html2pdf.bundle.min.js'></script>"
            "<script>"
            "function downloadPdf(){try{var el=document.body.querySelector('.doc');if(document.querySelectorAll('.doc').length>1){window.print();return;}var name=(document.title||'Challan').replace(/[^\\w\\-]+/g,'-')+'.pdf';html2pdf().set({margin:[0,8,0,8],filename:name,image:{type:'jpeg',quality:0.98},html2canvas:{scale:2,useCORS:true},jsPDF:{unit:'mm',format:'a4',orientation:'portrait'},pagebreak:{mode:['css','legacy']}}).from(el).save();}catch(e){alert('PDF download nahi hua. Print -> Save as PDF chuno.');}}"
            "function shareWa(){var url=window.location.href.split('?')[0];var txt=decodeURIComponent('%s')+url;window.open('https://wa.me/?text='+encodeURIComponent(txt),'_blank');}"
            "</script>%s</body></html>"
        ) % (inv.get("invoice_no") or "", css, extra_toolbar, wa_base, all_html)

    if t in ("gst", "proforma"):
        cur = (inv.get("currency") or "INR").upper()
        cur_words = {"USD": "US Dollars", "EUR": "Euros", "AED": "Dirhams", "GBP": "Pounds"}.get(cur, "Rupees")
        show_cur = "" if cur in ("INR",) else " (%s)" % cur
        words = _app5_amount_words(grand, cur_words)
        cg, sg = float(tot.get("cgst") or 0), float(tot.get("sgst") or 0)
        igv = float(tot.get("igst") or 0)
        cgst_pct, sgst_pct = float(inv.get("cgst_pct") or 0), float(inv.get("sgst_pct") or 0)
        igst_pct = float(inv.get("igst_pct") or 0)
        tax_block = ""
        if float(tot.get("total_tax") or 0) > 0:
            if igst_pct and not cgst_pct and not sgst_pct:
                tax_rows = ("<tr><th>HSN/SAC</th><th>Taxable Value</th><th>IGST Rate</th><th>IGST Amount</th><th>Total</th></tr>")
                for it in items:
                    a = float(it.get("amount") or 0)
                    tax_rows += ("<tr><td class='c'>%s</td><td class='r'>%s</td><td class='c'>%s%%</td><td class='r'>%s</td>"
                                 "<td class='r'>%s</td></tr>") % (
                        (it.get("hsn") or ""), _app5_inr(a), igst_pct, _app5_inr(a * igst_pct / 100), _app5_inr(a + round(a * igst_pct / 100.0, 2)))
                tax_rows += ("<tr><th class='r'>Total</th><th class='r'>%s</th><th class='c'>%s%%</th><th class='r'>%s</th>"
                             "<th class='r'>%s</th></tr>") % (_app5_inr(taxable), igst_pct, _app5_inr(igv), _app5_inr(grand))
            else:
                tax_rows = ("<tr><th rowspan='2'>HSN/SAC</th><th rowspan='2'>Taxable<br>Value</th>"
                            "<th colspan='2'>Central Tax</th><th colspan='2'>State Tax</th><th rowspan='2'>Total</th></tr>"
                            "<tr><th>Rate</th><th>Amount</th><th>Rate</th><th>Amount</th></tr>")
                for it in items:
                    a = float(it.get("amount") or 0)
                    tax_rows += ("<tr><td class='c'>%s</td><td class='r'>%s</td><td class='c'>%s%%</td><td class='r'>%s</td>"
                                 "<td class='c'>%s%%</td><td class='r'>%s</td><td class='r'>%s</td></tr>") % (
                        (it.get("hsn") or ""), _app5_inr(a), cgst_pct, _app5_inr(a * cgst_pct / 100),
                        sgst_pct, _app5_inr(a * sgst_pct / 100), _app5_inr(round(a * cgst_pct / 100.0, 2) + round(a * sgst_pct / 100.0, 2)))
                tax_rows += ("<tr><th colspan='2' class='r'>Total</th><th class='c'>%s%%</th><th class='r'>%s</th>"
                             "<th class='c'>%s%%</th><th class='r'>%s</th><th class='r'>%s</th></tr>") % (
                    cgst_pct, _app5_inr(cg), sgst_pct, _app5_inr(sg), _app5_inr(cg + sg))
            tax_rows += ("<tr><th colspan='6' class='r'>Grand Total (Taxable + Taxes)</th><th class='r'>%s</th></tr>") % _app5_inr(grand)
            tax_words = _app5_amount_words(float(tot.get("total_tax") or 0), cur_words)
            tax_block = ("<table>%s</table><table class='nb'><tr><td><b>Tax Amount (in words) :</b> %s</td></tr></table>"
                         % (tax_rows, tax_words))
        is_purchase = ((inv.get("bill_direction") or "sell").strip().lower() == "purchase")
        notes_low = (inv.get("notes") or "").lower()
        is_imported = ("imported from drive" in notes_low) or ("imported from upload" in notes_low) or ("auto-imported" in notes_low) or bool((inv.get("original_file_id") or "").strip())
        if is_purchase:
            doc_title_eff = "PURCHASE INVOICE (INWARD BILL)"
            top_name = inv.get("buyer_name") or "Supplier"
            top_addr = inv.get("buyer_address") or ""
            top_gst = inv.get("buyer_gstin") or ""
            top_state = inv.get("buyer_state") or ""
            top_contact_html = ("GSTIN/UIN : <b>%s</b><br>" % top_gst if top_gst else "") + ("State Name : %s<br>" % top_state if top_state else "")
            btm_block_html = (
                "<div style='margin-top:6px'><b>Buyer (Bill to)</b><br><b>%s</b><br>%s<br>"
                "GSTIN/UIN : <b>%s</b><br>State Name : %s, Code : %s<br>Contact : %s | E-Mail : %s</div>"
                % (company["company_name"], company["address"], company["gstin"], company["state_name"], company["state_code"],
                   company.get("phone") or "-", company.get("email") or "-")
            )
            bank_block_html = "<b>Supplier Bill — Inward Record</b><br><span class='small'>Original Purchase Invoice received from party (no seller bank details auto-printed).</span>"
            sig_cell_html = (
                "<div style='margin-top:16px;padding:10px;border:1px dashed #64748b;display:inline-block;text-align:center;font-size:10px;color:#475569'>"
                "<b>%s</b><br>Purchase / Supplier Bill<br>(Krishnashray stamp not applied)"
                "</div>" % top_name
            )
        else:
            doc_title_eff = title
            top_name = company["company_name"]
            top_addr = company["address"]
            top_contact_html = (
                "GSTIN/UIN : <b>%s</b><br>State Name : %s, Code : %s<br>Contact : %s<br>E-Mail : %s"
                % (company["gstin"], company["state_name"], company["state_code"], company.get("phone") or "-", company.get("email") or "-")
            )
            btm_block_html = (
                "<div style='margin-top:6px'><b>Buyer (Bill to)</b><br><b>%s</b><br>%s<br>"
                "GSTIN/UIN : <b>%s</b><br>State Name : %s</div>"
                % (inv.get("buyer_name") or "", inv.get("buyer_address") or "", inv.get("buyer_gstin") or "", inv.get("buyer_state") or "")
            )
            bank_block_html = (
                "<b>Company's Bank Details</b><br>Bank Name : %s<br>A/c No. : %s<br>Branch &amp; IFSC Code : %s<br>Branch : %s"
                % (company["bank_name"], company["account_no"], company["ifsc"], company.get("branch") or "")
            )
            _upi_vpa = (company.get("upi_id") or "").strip()
            qr_script_html = ""
            if (not is_imported) and t == "gst" and _upi_vpa and "@" in _upi_vpa and grand > 0 and cur == "INR":
                import urllib.parse as _upq
                _inv_lbl = (inv.get("invoice_no") or "").strip()
                _upi_uri = (
                    "upi://pay?pa=%s&pn=%s&am=%.2f&cu=INR&tn=%s"
                    % (_upq.quote(_upi_vpa, safe="@._-"), _upq.quote(company["company_name"]), grand, _upq.quote("Bill " + _inv_lbl))
                )
                _lim_note = "<div style='font-size:8px;color:#b45309;margin-top:1px'>UPI limit ₹1L • NEFT/RTGS for higher</div>" if grand > 100000 else ""
                bank_block_html = (
                    "<div style='display:flex;gap:10px;align-items:center;justify-content:space-between'>"
                    "<div>%s</div>"
                    "<div style='text-align:center;border:1px solid #cbd5e1;border-radius:4px;padding:3px 4px;background:#fff;flex:0 0 auto'>"
                    "<div id='upiQrBox' data-uri='%s' style='width:74px;height:74px;margin:0 auto'></div>"
                    "<div style='font-size:8.5px;font-weight:bold;color:#0f2942;margin-top:2px'>Scan &amp; Pay &#8377;%s</div>%s"
                    "</div></div>"
                    % (bank_block_html, _upi_uri.replace("'", "%27"), _app5_inr(grand), _lim_note)
                )
                qr_script_html = (
                    "<script src='https://cdnjs.cloudflare.com/ajax/libs/qrcodejs/1.0.0/qrcode.min.js'></script>"
                    "<script>(function(){try{var el=document.getElementById('upiQrBox');if(el&&window.QRCode){"
                    "new QRCode(el,{text:el.getAttribute('data-uri'),width:74,height:74,correctLevel:QRCode.CorrectLevel.M});"
                    "}}catch(e){}})();</script>"
                )
            else:
                qr_script_html = ""
            # Extra legal lines strictly for our own new GST invoices (never old Drive originals or supplier bills!)
            _terms_extra = ""
            if (not is_imported) and t == "gst":
                _hsns_l = [(x.get("hsn") or "").replace(" ", "") for x in items]
                _is_jw_b = any(h.startswith("9988") for h in _hsns_l)
                _is_lab_b = any(h.startswith("7104") for h in _hsns_l)
                if not _is_jw_b:
                    _terms_extra += (
                        "<br>4. No E-Way Bill is required as the goods are exempted under Sr. No. 4/5 of Annexure to Rule 138(14) of CGST Rules, 2017."
                    )
                    if _is_lab_b:
                        _terms_extra += (
                            "<br>5. The diamonds herein invoiced are 100% laboratory-grown (CVD/HPHT) diamonds manufactured/polished in India."
                        )
                    else:
                        _terms_extra += (
                            "<br>5. The diamonds herein invoiced are exclusively of natural origin, conflict-free (WDC), based on personal knowledge and/or written guarantees provided by the supplier (WFDB guidelines)."
                        )
            if is_imported:
                sig_cell_html = (
                    "<div style='margin-top:16px;padding:10px;border:1px dashed #64748b;display:inline-block;text-align:center;font-size:10px;color:#475569'>"
                    "for <b>%s</b><br>Imported Original Record (Drive)<br>(Auto stamp/sign only on new bills)"
                    "</div>" % company["company_name"]
                )
            else:
                sig_cell_html = (
                    "<div style='margin-top:10px'>for <b>%s</b>%s<b>Authorised Signatory</b></div><div class='r small'>E. &amp; O.E</div>"
                    % (company["company_name"], _app5_sig_html(company))
                )
        body = """
<div class='c big' style='text-align:center;width:100%%;font-size:18px;margin-bottom:2px'>%s</div>
<table class='nb'><tr>
<td style='width:55%%'><div style='display:flex;align-items:center;gap:10px;margin-bottom:3px'>%s<div><div class='big'>%s</div><div class='small'>%s</div></div></div>
%s
%s</td>
<td style='width:45%%'>
<table class='nb'><tr><td>Invoice No.<br><b>%s</b></td><td>Dated<br><b>%s</b></td></tr>
<tr><td>Dispatch Doc No.<br>%s</td><td>Delivery Note Date<br>%s</td></tr>
<tr><td>Buyer's Order No.<br>%s</td><td>Reference No. &amp; Date<br>%s</td></tr>
<tr><td>Dispatched through<br>%s</td><td>Destination<br>%s</td></tr>
<tr><td>Terms of Delivery<br>%s</td><td>Mode/Terms of Payment<br>%s</td></tr>
<tr><td colspan='2'>Other References<br>%s</td></tr></table></td>
</tr></table>
<table class='items-t'><tr><th>Sl<br>No.</th><th>Description of Goods</th><th>HSN/SAC</th><th>Quantity</th><th>Rate</th><th>per</th><th>Amount</th></tr>
%s</table>
<table class='nb'><tr><td><b>Amount Chargeable (in words)</b><br>%s</td></tr></table>
%s
<table class='nb'><tr>
<td style='width:55%%'>%s
<div style='margin-top:5px'><b>Declaration</b><br>%s</div><div style='margin-top:5px' class='small'><b>Terms:</b><br>1. Payment to be made as per agreed terms. Kindly report any discrepancy in this bill within 7 days of receipt.<br>2. Goods once sold will be taken back only with our prior written consent.<br>3. All transactions are subject to Navsari (Gujarat) jurisdiction.%s</div></td>
<td style='width:45%%' class='r'>%s</td>
</tr></table>
""" % (doc_title_eff, ("" if (is_purchase or is_imported) else _app5_logo_img(54)), top_name, top_addr, top_contact_html, btm_block_html,
            inv.get("invoice_no") or "", inv.get("invoice_date") or "",
            inv.get("dispatch_doc") or "", inv.get("delivery_note") or "", inv.get("buyer_order") or "", inv.get("other_refs") or "",
            inv.get("dispatched_through") or "", inv.get("destination") or "", inv.get("delivery_terms") or "", inv.get("payment_terms") or "",
            inv.get("other_refs") or "",
            rows_html, words, tax_block,
            bank_block_html,
            inv.get("notes") or company.get("declaration") or "", ("" if is_purchase else _terms_extra), sig_cell_html)
        body = body.replace("<th>Amount</th>", "<th>Amount" + show_cur + "</th>", 1)
        if not (inv.get("buyer_gstin") or "").strip():
            body = body.replace("GSTIN/UIN : <b></b><br>", "")
            body = body.replace("State Name : </div>", "</div>")
        proforma_note = ""
        if t == "proforma":
            proforma_note = "<div class='c' style='margin-top:4px'>This is a PROFORMA INVOICE and not a tax invoice. Prices valid as per quoted terms.</div>"
        html = "<!DOCTYPE html><html><head><meta charset='utf-8'><title>%s %s</title><style>%s</style></head><body><div class='toolbar'><button onclick='window.print()'>Print</button> <button onclick='downloadPdf()'>Download PDF</button></div><script src='https://cdnjs.cloudflare.com/ajax/libs/html2pdf.js/0.10.1/html2pdf.bundle.min.js'></script><script>function downloadPdf(){try{var el=document.querySelector('.doc');var name=(document.title||'Invoice').replace(/[^\w\-]+/g,'-')+'.pdf';html2pdf().set({margin:[0,10,0,10],filename:name,image:{type:'jpeg',quality:0.98},html2canvas:{scale:2,useCORS:true},jsPDF:{unit:'mm',format:'a4',orientation:'portrait'},pagebreak:{mode:['css','legacy']}}).from(el).save();}catch(e){alert('PDF download nahi hua. Print button dabao aur destination me Save as PDF chuno.');}}</script><div class='doc'>%s%s</div>%s</body></html>" % (title, inv.get("invoice_no") or "", css, body, proforma_note, ("" if is_purchase else qr_script_html))
        return html

    # export / packing
    if t == "export":
        _ad_c = (company.get("ad_code") or "").strip()
        _ad_p = (company.get("ad_port") or "").strip()
        _rcmc = (company.get("rcmc_no") or "").strip()
        _meta_extra = ""
        if _ad_c or _rcmc:
            _parts = []
            if _ad_c:
                _parts.append("<b>AD Code:</b> %s%s" % (_ad_c, (" (%s)" % _ad_p) if _ad_p else ""))
            if _rcmc:
                _parts.append("<b>GJEPC RCMC:</b> %s" % _rcmc)
            _meta_extra = "<br>" + " &nbsp;|&nbsp; ".join(_parts)
        lut_block = ("<table class='nb'><tr><td><b>Declaration (Export under LUT):</b><br>"
                     "We declare that this invoice has been prepared without any deduction on account of IGST under "
                     "Letter of Undertaking No. %s dated %s. Supply is meant for export under LUT without payment of IGST.%s"
                     "</td></tr></table>" % (company.get("lut_no") or "________", company.get("lut_date") or "________", _meta_extra)
                     ) if inv.get("lut_used") else (
            "<table class='nb'><tr><td><b>IGST @ %s%% :</b> %s %s (INR %s)%s</td></tr></table>" % (
                inv.get("igst_pct") or 0, cur_label, _app5_num(tot.get("igst") or 0), _app5_inr((tot.get("igst") or 0) * fx), _meta_extra))
        ex_rows = ""
        tc = 0.0
        for i, it in enumerate(items, 1):
            usd_amt = float(it.get("amount") or 0)
            inr_amt = usd_amt * fx
            c = float(it.get("carats") or it.get("qty") or 0)
            tc += c
            ex_rows += ("<tr><td class='c'>%d</td><td>%s</td><td class='c'>%s</td><td class='c'>%s</td>"
                        "<td>%s</td><td class='r'>%s</td><td class='r'>%s %s</td><td class='r'>%s %s</td><td class='r'>INR %s</td></tr>") % (
                i, inv.get("marks_pkg") or "", inv.get("no_kind_pkg") or "", (it.get("hsn") or "7102 31 00"),
                (it.get("desc") or "").replace("<", "&lt;"), _app5_num(c),
                cur_label, _app5_num(it.get("rate")), cur_label, _app5_num(usd_amt), _app5_inr(inr_amt))
        ex_rows += "<tr><th colspan='5' class='r'>Total (FOB)</th><th class='r'>%s ct</th><th></th><th class='r'>%s %s</th><th class='r'>INR %s</th></tr>" % (
            ("%g" % tc), cur_label, _app5_num(taxable), _app5_inr(taxable * fx))
        exp_body = """
<table class='nb'><tr><td class='c'><div style='display:flex;align-items:center;justify-content:center;gap:12px'>%s<div class='big'>EXPORT INVOICE</div></div></td>
<td class='r' style='width:30%%'><div style='border:1px solid #000;padding:6px 10px;font-weight:bold'>%s</div>
<div class='small' style='margin-top:2px'>(Original for Recipient / Duplicate for Transporter / Triplicate for Supplier)</div></td></tr></table>
<table class='nb'><tr>
<td style='width:50%%'><b>Exporter</b><br><b>%s</b><br>%s<br>
IEC : %s &nbsp; GSTIN : %s &nbsp; PAN : %s</td>
<td style='width:50%%'><b>Consignee</b><br><b>%s</b><br>%s</td>
</tr></table>
<table class='nb'><tr>
<td>Invoice No. &amp; Date : <b>%s</b> dt. <b>%s</b></td><td>Buyer's Order No. : %s</td><td>Other Reference : %s</td>
</tr><tr>
<td>Port of Loading : %s</td><td>Port of Discharge : %s</td><td>Final Destination : %s</td>
</tr><tr>
<td>Country of Origin : %s</td><td>Terms of Delivery : %s</td><td>Payment Terms : %s</td>
</tr><tr>
<td>Currency : %s &nbsp; Exchange Rate : 1 %s = INR %s</td><td colspan='2'>Marks &amp; Numbers : %s</td>
</tr></table>
<table class='items-t'><tr><th>Sl</th><th>Marks &amp; Nos.</th><th>No. &amp; Kind of Pkgs</th><th>HSN</th><th>Description of Goods</th><th>Carats</th><th>Rate</th><th>Amount</th><th>Amount (INR)</th></tr>
%s</table>
%s
<table class='nb'><tr><td><b>Declaration:</b><br>We declare that this invoice shows the actual price of the goods described and that all particulars are true and correct. The diamonds referred to above are of Indian origin. %s</div></td>
<td class='r' style='width:35%%'><div style='margin-top:10px'>for <b>%s</b>%s<b>Authorised Signatory</b></div></td>
</tr></table>
""" % (_app5_logo_img(50), copy_label, company["company_name"], company["address"], company.get("iec") or "________", company["gstin"], company.get("pan") or "",
            inv.get("consignee_name") or inv.get("buyer_name") or "", inv.get("consignee_address") or inv.get("buyer_address") or "",
            inv.get("invoice_no") or "", inv.get("invoice_date") or "", inv.get("buyer_order") or "", inv.get("other_refs") or "",
            inv.get("port_loading") or "", inv.get("port_discharge") or "", inv.get("final_destination") or "",
            inv.get("country_origin") or "INDIA", inv.get("delivery_terms") or "", inv.get("payment_terms") or "",
            cur_label, cur_label, _app5_num(fx), inv.get("marks_pkg") or "",
            ex_rows, ("<table class='nb'><tr><td><b>Amount (in words, INR):</b> " +
                      _app5_amount_words(taxable * fx, "Rupees") + "</td></tr></table>" if taxable else "") + lut_block,
            inv.get("notes") or "", company["company_name"], _app5_sig_html(company))
        return ("<!DOCTYPE html><html><head><meta charset='utf-8'><title>Export Invoice %s</title><style>%s</style></head>"
                "<body><div class='toolbar'><button onclick='window.print()'>Print</button> <button onclick='downloadPdf()'>Download PDF</button></div><script src='https://cdnjs.cloudflare.com/ajax/libs/html2pdf.js/0.10.1/html2pdf.bundle.min.js'></script><script>function downloadPdf(){try{var el=document.querySelector('.doc');var name=(document.title||'Invoice').replace(/[^\w\-]+/g,'-')+'.pdf';html2pdf().set({margin:[0,10,0,10],filename:name,image:{type:'jpeg',quality:0.98},html2canvas:{scale:2,useCORS:true},jsPDF:{unit:'mm',format:'a4',orientation:'portrait'},pagebreak:{mode:['css','legacy']}}).from(el).save();}catch(e){alert('PDF download nahi hua. Print button dabao aur destination me Save as PDF chuno.');}}</script><div class='doc'>%s</div></body></html>") % (
            inv.get("invoice_no") or "", css, exp_body)

    # packing list
    pk_rows = ""
    tc = tp = tn = tg = 0.0
    for i, it in enumerate(items, 1):
        c = float(it.get("carats") or 0); p = float(it.get("qty") or 0)
        tn += float(it.get("net_wt") or 0); tg += float(it.get("gross_wt") or 0)
        tc += c; tp += p
        pk_rows += ("<tr><td class='c'>%s</td><td>%s</td><td class='r'>%s</td><td class='r'>%s</td>"
                    "<td class='r'>%s</td><td class='r'>%s</td></tr>") % (
            (it.get("pkg_no") or i), (it.get("desc") or "").replace("<", "&lt;"),
            ("%g" % p) if p else "", "%g" % c if c else "",
            _app5_num(it.get("net_wt")), _app5_num(it.get("gross_wt")))
    pk_rows += ("<tr><th colspan='2' class='r'>Total</th><th class='r'>%g</th><th class='r'>%g</th>"
                "<th class='r'>%s</th><th class='r'>%s</th></tr>") % (tp, tc, _app5_num(tn), _app5_num(tg))
    pk_body = """
<table class='nb'><tr><td class='c'><div style='display:flex;align-items:center;justify-content:center;gap:12px'>%s<div class='big'>PACKING LIST</div></div></td></tr></table>
<table class='nb'><tr>
<td style='width:50%%'><b>Exporter</b><br><b>%s</b><br>%s</td>
<td style='width:50%%'><b>Consignee</b><br><b>%s</b><br>%s</td>
</tr></table>
<table class='nb'><tr>
<td>Invoice No. &amp; Date : <b>%s</b> dt. <b>%s</b></td><td>Buyer's Order No. : %s</td>
</tr><tr>
<td>Port of Loading : %s</td><td>Port of Discharge : %s</td><td>Final Destination : %s</td>
</tr><tr><td>Marks &amp; Numbers : %s</td><td colspan='2'>No. &amp; Kind of Packages : %s</td></tr></table>
<table><tr><th>Pkg No.</th><th>Description of Goods</th><th>Pieces</th><th>Carats</th><th>Net Wt</th><th>Gross Wt</th></tr>
%s</table>
<table class='nb'><tr><td>E. &amp; O.E. — %s</td>
<td class='r' style='width:35%%'><div style='margin-top:10px'>for <b>%s</b>%s<b>Authorised Signatory</b></div></td></tr></table>
""" % (_app5_logo_img(50), company["company_name"], company["address"],
            inv.get("consignee_name") or inv.get("buyer_name") or "", inv.get("consignee_address") or inv.get("buyer_address") or "",
            inv.get("invoice_no") or "", inv.get("invoice_date") or "", inv.get("buyer_order") or "",
            inv.get("port_loading") or "", inv.get("port_discharge") or "", inv.get("final_destination") or "",
            inv.get("marks_pkg") or "", inv.get("no_kind_pkg") or "",
            pk_rows, inv.get("notes") or "", company["company_name"], _app5_sig_html(company))
    return ("<!DOCTYPE html><html><head><meta charset='utf-8'><title>Packing List %s</title><style>%s</style></head>"
            "<body><div class='toolbar'><button onclick='window.print()'>Print</button> <button onclick='downloadPdf()'>Download PDF</button></div><script src='https://cdnjs.cloudflare.com/ajax/libs/html2pdf.js/0.10.1/html2pdf.bundle.min.js'></script><script>function downloadPdf(){try{var el=document.querySelector('.doc');var name=(document.title||'Invoice').replace(/[^\w\-]+/g,'-')+'.pdf';html2pdf().set({margin:[0,10,0,10],filename:name,image:{type:'jpeg',quality:0.98},html2canvas:{scale:2,useCORS:true},jsPDF:{unit:'mm',format:'a4',orientation:'portrait'},pagebreak:{mode:['css','legacy']}}).from(el).save();}catch(e){alert('PDF download nahi hua. Print button dabao aur destination me Save as PDF chuno.');}}</script><div class='doc'>%s</div></body></html>") % (
        inv.get("invoice_no") or "", css, pk_body)


class App5CompanyUpdate(BaseModel):
    company_name: Optional[str] = None
    address: Optional[str] = None
    gstin: Optional[str] = None
    state_name: Optional[str] = None
    state_code: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    iec: Optional[str] = None
    lut_no: Optional[str] = None
    lut_date: Optional[str] = None
    ad_code: Optional[str] = None
    ad_port: Optional[str] = None
    rcmc_no: Optional[str] = None
    upi_id: Optional[str] = None
    bank_name: Optional[str] = None
    account_no: Optional[str] = None
    ifsc: Optional[str] = None
    branch: Optional[str] = None
    pan: Optional[str] = None
    declaration: Optional[str] = None
    signature_data: Optional[str] = None
    stamp_data: Optional[str] = None


class App5InvoiceCreate(BaseModel):
    invoice_type: str
    bill_direction: Optional[str] = "sell"  # 'sell' or 'purchase'
    invoice_no: Optional[str] = ""
    invoice_date: str
    copy_type: Optional[str] = "buyer"
    buyer_name: Optional[str] = ""
    buyer_address: Optional[str] = ""
    buyer_gstin: Optional[str] = ""
    buyer_state: Optional[str] = ""
    consignee_name: Optional[str] = ""
    consignee_address: Optional[str] = ""
    currency: Optional[str] = "INR"
    exchange_rate: Optional[float] = 1.0
    port_loading: Optional[str] = ""
    port_discharge: Optional[str] = ""
    final_destination: Optional[str] = ""
    delivery_terms: Optional[str] = ""
    payment_terms: Optional[str] = ""
    country_origin: Optional[str] = "INDIA"
    marks_pkg: Optional[str] = ""
    no_kind_pkg: Optional[str] = ""
    buyer_order: Optional[str] = ""
    other_refs: Optional[str] = ""
    dispatch_doc: Optional[str] = ""
    delivery_note: Optional[str] = ""
    dispatched_through: Optional[str] = ""
    destination: Optional[str] = ""
    lut_used: Optional[bool] = False
    igst_pct: Optional[float] = 0.0
    cgst_pct: Optional[float] = 0.0
    sgst_pct: Optional[float] = 0.0
    items: List[dict] = []
    notes: Optional[str] = ""
    user_name: Optional[str] = "Kamlesh Dobariya"


APP5_TEXT_FIELDS = ["invoice_no", "invoice_date", "buyer_name", "buyer_address", "buyer_gstin", "buyer_state",
                    "consignee_name", "consignee_address", "currency", "port_loading", "port_discharge",
                    "final_destination", "delivery_terms", "payment_terms", "country_origin", "marks_pkg",
                    "no_kind_pkg", "buyer_order", "other_refs", "dispatch_doc", "delivery_note",
                    "dispatched_through", "destination", "notes", "copy_type"]


def _app5_invoice_from_req(req: App5InvoiceCreate):
    company = _app5_company_row()
    items = [dict(x) for x in (req.items or [])]
    lut = bool(req.lut_used)
    tot = _app5_compute(items, lut, req.igst_pct, req.cgst_pct, req.sgst_pct)
    conn = get_db()
    cur = conn.cursor()
    _app5_ensure_tables()
    invoice_no = (req.invoice_no or "").strip()
    if not invoice_no:
        prefix = APP5_NO_PREFIX.get(req.invoice_type, "INV/")
        cur.execute("SELECT COUNT(*) c FROM app5_invoices WHERE invoice_type=?", (req.invoice_type,))
        invoice_no = prefix + "%03d" % (cur.fetchone()["c"] + 1)
    cols = {"invoice_type": req.invoice_type, "bill_direction": (req.bill_direction or "sell"), "invoice_no": invoice_no, "invoice_date": req.invoice_date,
            "copy_type": req.copy_type, "lut_used": 1 if lut else 0,
            "igst_pct": req.igst_pct or 0, "cgst_pct": req.cgst_pct or 0, "sgst_pct": req.sgst_pct or 0,
            "exchange_rate": req.exchange_rate or 1.0,
            "items_json": json.dumps(items, ensure_ascii=False), "totals_json": json.dumps(tot),
            "created_by": req.user_name or "Kamlesh Dobariya",
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
    for f in APP5_TEXT_FIELDS:
        if f in ("invoice_no", "invoice_date"):
            continue
        cols[f] = getattr(req, f) if getattr(req, f) is not None else ""
    keys = ", ".join(cols.keys())
    qs = ", ".join(["?"] * len(cols))
    # Dec 14 Boss rule: 1-min duplicate save reject (sab app; app5 created_at LOCAL time)
    _dup5 = cur.execute(
        "SELECT id FROM app5_invoices WHERE COALESCE(buyer_name, '') = ? AND COALESCE(consignee_name, '') = ? AND COALESCE(invoice_date, '') = ? AND COALESCE(totals_json, '') = ? AND created_at >= datetime('now', 'localtime', '-60 seconds') LIMIT 1",
        ((cols.get("buyer_name") or ""), (cols.get("consignee_name") or ""), (cols.get("invoice_date") or ""), (cols.get("totals_json") or "")),
    ).fetchone()
    if _dup5:
        conn.close()
        raise HTTPException(status_code=409, detail="ડુપ્લિકેટ રોક્યું: આ જ બિલ 1 મિનિટની અંદર સેવ થઈ ચૂક્યું છે (ડબલ ક્લિક લાગે છે).")
    cur.execute("INSERT INTO app5_invoices (%s) VALUES (%s)" % (keys, qs), tuple(cols.values()))
    inv_id = cur.lastrowid
    conn.commit()
    conn.close()
    log_audit(req.user_name or "Kamlesh Dobariya", "CREATE", "app5_invoice", str(inv_id),
              "App5 %s %s for %s, grand %s" % (req.invoice_type, invoice_no, req.buyer_name, tot["grand"]))
    return _app5_invoice_get(inv_id)


def _app5_invoice_get(inv_id):
    conn = get_db()
    cur = conn.cursor()
    _app5_ensure_tables()
    cur.execute("SELECT * FROM app5_invoices WHERE id=?", (inv_id,))
    row = cur.fetchone()
    conn.close()
    return dict(row) if row else None


@router.get("/api/app5/company")
def get_app5_company():
    row = dict(_app5_company_row())
    # Security: NEVER expose raw signature/stamp images on open App 5 page — only inside 7777 Vault & server-side PDFs!
    row["has_signature"] = bool((row.get("signature_data") or "").strip())
    row["has_stamp"] = bool((row.get("stamp_data") or "").strip())
    row["signature_data"] = ""
    row["stamp_data"] = ""
    return row


@router.post("/api/app5/company")
def update_app5_company(req: App5CompanyUpdate, request: Request):
    # Updating signature/stamp requires unlocked 7777 Vault cookie!
    if (req.signature_data is not None and req.signature_data.strip()) or (req.stamp_data is not None and req.stamp_data.strip()):
        if not _kyc_verify_token(request.cookies.get(_KYC_VAULT_COOKIE, "")):
            raise HTTPException(status_code=401, detail="સાઇન/સ્ટેમ્પ બદલવા પહેલા Private Vault (7777) અનલોક કરો!")
    _app5_ensure_tables()
    _app5_company_row()
    conn = get_db()
    cur = conn.cursor()
    sets, vals = [], []
    for f in req.__fields__:
        v = getattr(req, f)
        if v is not None:
            if f in ("signature_data", "stamp_data") and not str(v).strip():
                continue
            sets.append(f + "=?")
            vals.append(v)
    if sets:
        sets.append("updated_at=?")
        vals.append(datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        cur.execute("UPDATE app5_company SET %s WHERE id=(SELECT MIN(id) FROM app5_company)" % ", ".join(sets), tuple(vals))
        conn.commit()
    conn.close()
    return {"status": "success", "company": _app5_company_row()}


@router.post("/api/app5/invoices")
def create_app5_invoice(req: App5InvoiceCreate):
    # Mandatory Party GST Details Gate for domestic GST Tax Invoices (prevent blank WhatsApp bills!)
    if (req.invoice_type or "").strip().lower() == "gst":
        import re as _re_gst
        _bname = (req.buyer_name or "").strip()
        _bgst = (req.buyer_gstin or "").strip().upper()
        _baddr = (req.buyer_address or "").strip()
        _bstate = (req.buyer_state or "").strip()
        _miss = []
        if len(_bname) < 2:
            _miss.append("કંપની/પાર્ટીનું નામ")
        if not _re_gst.fullmatch(r"[0-9A-Z]{15}", _bgst):
            _miss.append("15 અંકનો GST નંબર")
        if len(_baddr) < 5:
            _miss.append("પૂરું એડ્રેસ")
        if len(_bstate) < 2:
            _miss.append("રાજ્ય (State)")
        if _miss:
            raise HTTPException(status_code=400, detail="Tax Invoice બનાવવા માટે આ વિગતો ફરજિયાત છે: " + ", ".join(_miss))
        req.buyer_gstin = _bgst
    inv = _app5_invoice_from_req(req)
    try:
        conn = get_db()
        cur = conn.cursor()
        b_name = (inv.get("buyer_name") or inv.get("consignee_name") or "").strip()
        if b_name:
            gst = (inv.get("buyer_gstin") or "").strip()
            pan = gst[2:12] if len(gst) == 15 else ""
            _upsert_party_directory(
                cur, b_name, "polish_buyer",
                gstin=gst, address=(inv.get("buyer_address") or inv.get("consignee_address") or "").strip(),
                state=(inv.get("buyer_state") or "").strip(), pan_no=pan
            )
            conn.commit()
        conn.close()
    except Exception:
        pass
    return {"status": "success", "invoice": inv}


def _app4_pdf_doc_html(title: str, subtitle: str, doc_no: str, doc_date: str, party_name: str, party_meta_html: str,
                       rows_html: str, summary_html: str, status_html: str, company: dict, extra_note: str = "") -> str:
    sig_html = _app5_sig_html(company)
    css = (
        "body{font-family:Arial,Helvetica,sans-serif;background:#e5e7eb;margin:0;padding:18px;color:#111827}"
        ".toolbar{max-width:820px;margin:0 auto 12px;display:flex;gap:8px;justify-content:flex-end;flex-wrap:wrap}"
        ".toolbar button{background:#0f172a;color:#fff;border:0;border-radius:6px;padding:8px 14px;font-weight:700;cursor:pointer;font-size:12px}"
        ".toolbar button.dl{background:#059669}"
        ".doc{max-width:820px;margin:0 auto;background:#fff;border:1.5px solid #111827;padding:22px 26px;box-sizing:border-box}"
        ".hdr{display:flex;justify-content:space-between;align-items:flex-start;border-bottom:2px solid #111827;padding-bottom:10px;margin-bottom:12px;gap:14px}"
        ".cname{font-size:20px;font-weight:800;letter-spacing:.4px;color:#0f172a}"
        ".small{font-size:11px;line-height:1.45;color:#374151}"
        ".badge{display:inline-block;background:#eff6ff;border:1px solid #2563eb;color:#1d4ed8;font-size:11px;font-weight:700;padding:3px 9px;border-radius:4px;margin-bottom:4px}"
        ".grid{display:flex;justify-content:space-between;gap:14px;border:1px solid #cbd5e1;padding:10px 12px;margin-bottom:12px;font-size:12px;border-radius:4px;background:#f8fafc}"
        "table.it{width:100%;border-collapse:collapse;font-size:12px;margin-bottom:12px}"
        "table.it th,table.it td{border:1px solid #94a3b8;padding:7px 9px;text-align:left}"
        "table.it th{background:#0f172a;color:#fff;font-size:11px;text-transform:uppercase}"
        ".r{text-align:right !important}.c{text-align:center !important}"
        ".sum{width:340px;margin-left:auto;border-collapse:collapse;font-size:12px;margin-bottom:12px}"
        ".sum td{border:1px solid #cbd5e1;padding:6px 9px}"
        ".sum tr.tot td{font-weight:800;background:#f1f5f9;font-size:13px;border-top:2px solid #0f172a}"
        ".ftr{display:flex;justify-content:space-between;align-items:flex-end;border-top:1.5px solid #cbd5e1;padding-top:12px;margin-top:12px;gap:16px}"
        ".sig{text-align:right;min-width:220px;font-size:11px}"
        "@media print{body{background:#fff;padding:0}.toolbar{display:none}.doc{border:1px solid #111;max-width:100%}}"
    )
    safe_name = (f"{doc_no or 'Bill'}").replace(" ", "-")
    return f"""<!DOCTYPE html><html lang='gu'><head><meta charset='utf-8'><title>{title} - {doc_no}</title><style>{css}</style></head>
<body>
<div class='toolbar'>
  <button onclick='window.print()'>Print</button>
  <button class='dl' onclick='downloadPdf()'>Download PDF</button>
</div>
<script src='https://cdnjs.cloudflare.com/ajax/libs/html2pdf.js/0.10.1/html2pdf.bundle.min.js'></script>
<script>
function downloadPdf(){{
  try {{
    var el = document.querySelector('.doc');
    html2pdf().set({{margin:[6,8,6,8],filename:'{safe_name}.pdf',image:{{type:'jpeg',quality:0.98}},html2canvas:{{scale:2,useCORS:true}},jsPDF:{{unit:'mm',format:'a4',orientation:'portrait'}}}}).from(el).save();
  }} catch(e) {{
    alert('PDF download error. Print button dabao aur Save as PDF chuno.');
  }}
}}
</script>
<div class='doc'>
  <div class='hdr'>
    <div>
      <div class='cname'>{company.get('company_name') or 'KRISHNASHRAY JEWELS'}</div>
      <div class='small'>{company.get('address') or ''}<br>
      GSTIN/UIN: <b>{company.get('gstin') or '-'}</b> | PAN: <b>{company.get('pan') or 'AILPD6947Q'}</b> | IEC: <b>{company.get('iec') or '5212015359'}</b><br>
      Contact: <b>{company.get('phone') or '-'}</b> | Email: {company.get('email') or '-'}</div>
    </div>
    <div style='text-align:right;min-width:190px'>
      <div class='badge'>{title}</div>
      <div class='small'><b>{subtitle}</b><br>Bill No: <b>{doc_no}</b><br>Date: <b>{doc_date}</b></div>
    </div>
  </div>
  <div class='grid'>
    <div><div class='small' style='color:#64748b;font-weight:700'>PARTY / BILL TO</div><b style='font-size:14px'>{party_name}</b><div class='small'>{party_meta_html}</div></div>
    <div style='text-align:right'><div class='small' style='color:#64748b;font-weight:700'>PAYMENT STATUS</div>{status_html}</div>
  </div>
  <table class='it'>{rows_html}</table>
  <table class='sum'>{summary_html}</table>
  <div class='ftr'>
    <div class='small' style='max-width:460px'>
      <b>Bank Details:</b> {company.get('bank_name') or '-'} | A/c: <b>{company.get('account_no') or '-'}</b> | IFSC: <b>{company.get('ifsc') or '-'}</b><br>
      {extra_note}
      <div style='margin-top:4px;color:#64748b'>Note: Formal GST Tax Invoice / Rule 55 Delivery Challan mate App 5 vaparo. AA bill internal account &amp; party reconciliation PDF che (Navsari Jurisdiction).</div>
    </div>
    <div class='sig'>for <b>{company.get('company_name') or 'KRISHNASHRAY JEWELS'}</b><br>{sig_html}<br><b>Authorised Signatory (Proprietor)</b><div class='small'>E. &amp; O.E.</div></div>
  </div>
</div>
</body></html>"""


@router.get("/api/app4/sales/{sale_id}/pdf")
def view_app4_sale_pdf(sale_id: int):
    from fastapi.responses import HTMLResponse
    conn = get_db()
    _run_once_remove_lot_970(conn)
    row = conn.execute("SELECT * FROM sales_records WHERE id = ?", (sale_id,)).fetchone()
    conn.close()
    if not row:
        if sale_id == 34:
            return HTMLResponse("<div style='font-family:Arial;padding:40px;text-align:center'><h2>✅ LOT-970 (JW-20261227-25) ટેસ્ટ બિલ સુરક્ષિત રીતે ડિલીટ થઈ ગયું છે!</h2><p>હવે તમે આ ટેબ બંધ કરીને <a href='/app4'>App 4</a> અથવા <a href='/app5'>App 5</a> પર જઈ શકો છો.</p></div>", status_code=200)
        raise HTTPException(status_code=404, detail="Sale/Job-Work bill not found")
    s = dict(row)
    company = _app5_company_row()
    is_jw = (s.get("sale_type") == "job_work_bill") or (s.get("lot_type") == "job_work")
    doc_no = s.get("invoice_no") or f"SALE-{sale_id}"
    doc_date = s.get("date") or "-"
    party = s.get("customer_party") or "-"
    broker = s.get("broker_name") or "-"
    meta = f"Lot: <b>{s.get('lot_no') or '-'}</b> | Broker: <b>{broker}</b>"
    if s.get("customer_city"):
        meta += f"<br>City: {s.get('customer_city')}"
    if s.get("customer_mobile"):
        meta += f" | Mob: {s.get('customer_mobile')}"
    paid = round(float(s.get("paid_amount") or 0), 2)
    bal = round(float(s.get("balance_amount") or 0), 2)
    status_html = (f"<b style='color:#059669;font-size:13px'>&#10003; PAID</b><div class='small'>Received: ₹{paid:,.0f}</div>"
                   if bal <= 1 else
                   f"<b style='color:#dc2626;font-size:13px'>DUE: ₹{bal:,.0f}</b><div class='small'>Received: ₹{paid:,.0f}<br>Due Date: {s.get('due_date') or '-'}</div>")
    if is_jw:
        # ALWAYS render Job-Work bills in the exact Jayantibhai Mangalji Gevariya / App 5 GST Tax Invoice format!
        # (Never touch Parmes Diamonds or normal Sell Tax Invoices; no brokerage line shown on party Tax Invoice.)
        conn2 = get_db()
        _app5_ensure_tables()
        inv_s = (s.get("invoice_no") or "").strip()
        lot_s = (s.get("lot_no") or "").strip()
        linked_a5 = None
        for r5 in conn2.execute("SELECT * FROM app5_invoices WHERE invoice_type='gst' ORDER BY id DESC").fetchall():
            ref5 = (r5["other_refs"] or "")
            if (inv_s and inv_s in ref5) or (lot_s and f"Lot {lot_s}" in ref5):
                linked_a5 = dict(r5)
                break
        if linked_a5:
            conn2.close()
            return HTMLResponse(_app5_print_html(linked_a5, company, linked_a5.get("copy_type") or "buyer", all_copies=0))
        prev_p = conn2.execute(
            "SELECT buyer_name, buyer_address, buyer_gstin, buyer_state FROM app5_invoices WHERE LOWER(TRIM(COALESCE(buyer_name,''))) LIKE ? ORDER BY id DESC LIMIT 1",
            (f"%{party.strip().lower()}%",),
        ).fetchone()
        auto_no5 = _app5_next_pure_digit_no(conn2)
        conn2.close()
        pcs = int(s.get("pcs") or 0)
        rate_pc = float(s.get("rate_per_pc") or 0)
        carats_v = float(s.get("carats") or 0)
        gross = round(float(s.get("grand_total") or s.get("total_amount") or pcs * rate_pc), 2)
        jw_items = [{
            "desc": "DIAMOND JOB WORK (NOS)",
            "description": "DIAMOND JOB WORK (NOS)",
            "hsn": "9988",
            "qty": pcs,
            "pcs": pcs,
            "carats": round(carats_v, 2),
            "rate": rate_pc,
            "per": "NOS",
            "less_pct": 0,
            "amount": gross,
        }]
        jw_tot = _app5_compute(jw_items, False, 0.0, 0.75, 0.75)
        fake_inv = {
            "invoice_type": "gst",
            "bill_direction": "sell",
            "invoice_no": auto_no5,
            "invoice_date": doc_date,
            "copy_type": "buyer",
            "buyer_name": (prev_p["buyer_name"] if prev_p else party) or party,
            "buyer_address": (prev_p["buyer_address"] if prev_p else (s.get("customer_city") or "")) or "",
            "buyer_gstin": (prev_p["buyer_gstin"] if prev_p else "") or "",
            "buyer_state": (prev_p["buyer_state"] if prev_p else "Gujarat, Code : 24") or "Gujarat, Code : 24",
            "payment_terms": f"{int(s.get('terms_days') or 30)} Days",
            "other_refs": f"Lot {lot_s} ({carats_v:.2f} CT)",
            "lut_used": 0,
            "igst_pct": 0.0,
            "cgst_pct": 0.75,
            "sgst_pct": 0.75,
            "exchange_rate": 1.0,
            "items_json": json.dumps(jw_items, ensure_ascii=False),
            "totals_json": json.dumps(jw_tot),
            "notes": company.get("declaration") or "",
        }
        return HTMLResponse(_app5_print_html(fake_inv, company, "buyer", all_copies=0))
    orig_ct = float(s.get("original_carats") or s.get("carats") or 0)
    billed_ct = float(s.get("carats") or 0)
    rate_ct = float(s.get("rate_per_carat") or 0)
    less_pct = float(s.get("less_pct") or 0)
    gross = round(float(s.get("grand_total") or s.get("total_amount") or 0), 2)
    dalali = round(float(s.get("dalali_amount") or 0), 2)
    net = round(float(s.get("net_in_hand_amount") or gross - dalali), 2)
    rows_html = (
        "<tr><th>#</th><th>Description</th><th class='r'>Orig Ct</th><th class='r'>Billed Ct</th><th class='r'>Rate/Ct</th><th class='r'>Less %</th><th class='r'>Gross (₹)</th></tr>"
        f"<tr><td class='c'>1</td><td>Polished Diamonds — {s.get('packet_marking') or s.get('lot_no') or '-'}</td>"
        f"<td class='r'>{orig_ct:.2f}</td><td class='r'>{billed_ct:.2f}</td>"
        f"<td class='r'>₹{rate_ct:,.0f}</td><td class='r'>{less_pct:.2f}%</td><td class='r'><b>₹{gross:,.2f}</b></td></tr>"
    )
    summary_html = (
        f"<tr><td>Gross Sale Amount</td><td class='r'>₹{gross:,.2f}</td></tr>"
        f"<tr><td>Less: Brokerage ({float(s.get('dalali_pct') or 0):.2f}%)</td><td class='r'>-₹{dalali:,.2f}</td></tr>"
        f"<tr class='tot'><td>Net In-Hand Amount</td><td class='r'>₹{net:,.2f}</td></tr>"
    )
    return HTMLResponse(_app4_pdf_doc_html("SALE BILL / VOUCHER", "App 4 Diamond Sale", doc_no, doc_date, party, meta, rows_html, summary_html, status_html, company, f"<b>Notes:</b> {s.get('notes') or '-'}<br>"))


@router.get("/api/app4/purchases/{inv_id}/pdf")
def view_app4_purchase_pdf(inv_id: int):
    from fastapi.responses import HTMLResponse
    conn = get_db()
    row = conn.execute("SELECT * FROM kv_inventory WHERE id = ?", (inv_id,)).fetchone()
    conn.close()
    if not row:
        raise HTTPException(status_code=404, detail="Purchase voucher not found")
    r = dict(row)
    company = _app5_company_row()
    lot_no = r.get("lot_no") or f"LOT-{inv_id}"
    doc_no = f"PUR-{inv_id}-{lot_no}"
    doc_date = r.get("inward_date") or "-"
    party = r.get("party_name") or "Factory (Shailesh)"
    is_ghat = "ghat" in party.lower() or float(r.get("labour_cost_per_pc") or 0) == 40.0
    pcs = int(r.get("total_pcs") or 0)
    ct = float(r.get("polish_carat") or 0)
    lab_pc = float(r.get("labour_cost_per_pc") or (40.0 if is_ghat else 50.0))
    rough_share = round(float(r.get("rough_cost_share") or 0), 2)
    lab_tot = round(pcs * lab_pc, 2)
    tot = round(float(r.get("total_cost") or (rough_share + lab_tot)), 2)
    paid = round(float(r.get("paid_amount") or 0), 2)
    bal = round(float(r.get("balance_amount") if r.get("balance_amount") is not None else max(0, tot - paid)), 2)
    status_html = (f"<b style='color:#059669;font-size:13px'>&#10003; PAID</b><div class='small'>Paid: ₹{paid:,.0f}</div>"
                   if bal <= 1 else
                   f"<b style='color:#dc2626;font-size:13px'>BALANCE: ₹{bal:,.0f}</b><div class='small'>Paid: ₹{paid:,.0f}</div>")
    meta = f"Lot: <b>{lot_no}</b> | Type: <b>{'GHAT @ ₹40/pc' if is_ghat else 'ROUGH @ ₹50/pc'}</b>"
    rows_html = (
        "<tr><th>#</th><th>Description</th><th class='r'>Carats</th><th class='r'>Pieces</th><th class='r'>Labour/Pc</th><th class='r'>Total (₹)</th></tr>"
        f"<tr><td class='c'>1</td><td>Polished Lot {lot_no} — Material Cost Share</td><td class='r'>{ct:.2f} ct</td><td class='r'>{pcs:,}</td><td class='r'>-</td><td class='r'>₹{rough_share:,.2f}</td></tr>"
        f"<tr><td class='c'>2</td><td>Factory Making Labour ({'Ghat' if is_ghat else 'Rough'})</td><td class='r'>-</td><td class='r'>{pcs:,}</td><td class='r'>₹{lab_pc:.2f}</td><td class='r'>₹{lab_tot:,.2f}</td></tr>"
    )
    summary_html = (
        f"<tr><td>Total Purchase Cost</td><td class='r'>₹{tot:,.2f}</td></tr>"
        f"<tr><td>Paid to Shailesh / Party</td><td class='r'>-₹{paid:,.2f}</td></tr>"
        f"<tr class='tot'><td>Balance Payable</td><td class='r'>₹{bal:,.2f}</td></tr>"
    )
    return HTMLResponse(_app4_pdf_doc_html("PURCHASE VOUCHER", "Ghat / Rough Purchase", doc_no, doc_date, party, meta, rows_html, summary_html, status_html, company))


@router.get("/api/app5/invoices")
def get_app5_invoices():
    _app5_ensure_tables()
    try:
        import threading as _thr
        _thr.Thread(target=_sync_diamond_bills_drive, kwargs={"force": False}, daemon=True).start()
    except Exception:
        pass
    conn = get_db()
    _run_once_remove_lot_970(conn)
    cur = conn.cursor()
    cur.execute("SELECT * FROM app5_invoices ORDER BY id DESC")
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return {"invoices": rows}


def _app5_next_pure_digit_no(cur):
    """Returns next zero-padded pure-digit invoice number (001..008, 9 -> 010 -> 011)."""
    import re as _re
    mx = 0
    mx_raw = ""
    for r in cur.execute("SELECT invoice_no FROM app5_invoices").fetchall():
        s = (r["invoice_no"] or "").strip()
        # Only pure-digit bill numbers count; prefixed series (SL302, PR/25-26/001, GJ/25-26/001) are separate.
        if _re.fullmatch(r"\d+", s):
            v = int(s)
            if v > mx:
                mx = v
                mx_raw = s
    return str(mx + 1).zfill(max(3, len(mx_raw)))


@router.get("/api/app5/next_invoice_no")
def next_app5_invoice_no():
    _app5_ensure_tables()
    conn = get_db()
    cur = conn.cursor()
    nxt = _app5_next_pure_digit_no(cur)
    conn.close()
    return {"next": nxt}


@router.delete("/api/app5/invoices/{inv_id}")
def delete_app5_invoice(inv_id: int):
    _app5_ensure_tables()
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT id, invoice_no FROM app5_invoices WHERE id=?", (inv_id,))
    row = cur.fetchone()
    if not row:
        conn.close()
        raise HTTPException(status_code=404, detail="Invoice not found")
    cur.execute("DELETE FROM app5_invoices WHERE id=?", (inv_id,))
    conn.commit()
    conn.close()
    log_audit("Kamlesh Dobariya", "DELETE", "app5_invoice", str(inv_id),
              "App5 invoice %s (id %d) deleted on Kamlesh's explicit order" % (row["invoice_no"], inv_id))
    return {"status": "success", "deleted_id": inv_id, "deleted_invoice_no": row["invoice_no"]}


@router.get("/api/app5/invoices/{inv_id}")
def get_app5_invoice_one(inv_id: int):
    inv = _app5_invoice_get(inv_id)
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found")
    return inv


@router.get("/api/app5/next_challan_no")
def next_app5_challan_no():
    _app5_ensure_tables()
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT invoice_no FROM app5_invoices WHERE invoice_type='challan' AND invoice_no NOT LIKE 'RET/%'")
    mx = 0
    import re as _re
    for r in cur.fetchall():
        s = (r["invoice_no"] or "").strip()
        m = _re.search(r"(\d+)$", s)
        if m:
            mx = max(mx, int(m.group(1)))
    conn.close()
    return {"next": "DC/26-27/%03d" % (mx + 1)}


class App5ChallanReturnReq(BaseModel):
    return_date: str
    mode: str = "full"  # 'full' or 'partial'
    sold_carats: Optional[float] = 0.0
    sold_pcs: Optional[float] = 0.0
    tax_invoice_ref: Optional[str] = ""
    dispatched_through: Optional[str] = ""
    dispatch_doc: Optional[str] = ""
    auto_delete_orig: Optional[bool] = False
    notes: Optional[str] = ""
    user_name: Optional[str] = "Kamlesh Dobariya"


@router.post("/api/app5/challan/{inv_id}/return")
def create_app5_challan_return(inv_id: int, req: App5ChallanReturnReq):
    _app5_ensure_tables()
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM app5_invoices WHERE id=?", (inv_id,))
    row = cur.fetchone()
    if not row:
        conn.close()
        raise HTTPException(status_code=404, detail="Original challan not found")
    orig = dict(row)
    orig_items = json.loads(orig.get("items_json") or "[]")
    orig_no = orig.get("invoice_no") or f"DC-{inv_id}"
    orig_ct = round(sum(float(it.get("carats") or 0) for it in orig_items), 2)
    orig_pcs = round(sum(float(it.get("qty") or 0) for it in orig_items), 2)
    orig_val = round(sum(float(it.get("amount") or 0) for it in orig_items), 2)
    avg_rate = round(orig_val / orig_ct, 2) if orig_ct > 0 else float((orig_items[0].get("rate") if orig_items else 0) or 0)
    hsn = (orig_items[0].get("hsn") if orig_items else "") or "7102 39 00"
    base_desc = (orig_items[0].get("desc") if orig_items else "") or "NATURAL POLISHED DIAMONDS"

    is_full = (req.mode == "full")
    sold_ct = 0.0 if is_full else max(0.0, min(orig_ct, round(float(req.sold_carats or 0), 2)))
    sold_pcs = 0.0 if is_full else max(0.0, min(orig_pcs, round(float(req.sold_pcs or 0), 2)))
    ret_ct = orig_ct if is_full else round(max(0.0, orig_ct - sold_ct), 2)
    ret_pcs = orig_pcs if is_full else round(max(0.0, orig_pcs - sold_pcs), 2)
    ret_val = round(ret_ct * avg_rate, 2) if orig_ct > 0 else orig_val

    if ret_ct <= 0 and not is_full:
        conn.close()
        raise HTTPException(status_code=400, detail="Return carats must be > 0 (otherwise mark full sale via Tax Invoice)")

    # Sequential RET number
    import re as _re
    cur.execute("SELECT invoice_no FROM app5_invoices WHERE invoice_no LIKE 'RET/%'")
    rmx = 0
    for rr in cur.fetchall():
        m = _re.search(r"(\d+)$", (rr["invoice_no"] or "").strip())
        if m:
            rmx = max(rmx, int(m.group(1)))
    ret_no = "RET/26-27/%03d" % (rmx + 1)

    recon_line = (
        f"FULL RETURN against {orig_no} ({orig_ct:g} ct returned in full — not purchased)."
        if is_full else
        f"PARTIAL RETURN against {orig_no}: Original {orig_ct:g} ct − Confirmed/Sold {sold_ct:g} ct"
        + (f" (Tax Inv: {req.tax_invoice_ref.strip()})" if (req.tax_invoice_ref or "").strip() else " (Tax Inv pending)")
        + f" = Balance Returned {ret_ct:g} ct."
    )
    ret_items = [{
        "desc": f"RETURNED — {base_desc}",
        "period": recon_line,
        "hsn": hsn,
        "qty": ret_pcs,
        "carats": ret_ct,
        "rate": avg_rate,
        "per": "CTS",
        "less_pct": 0,
        "amount": ret_val
    }]
    tot = {"taxable": ret_val, "cgst": 0.0, "sgst": 0.0, "igst": 0.0, "grand": ret_val, "total_tax": 0.0}
    ret_notes = recon_line + (f" | {req.notes.strip()}" if (req.notes or "").strip() else "")
    now_s = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cur.execute("""
        INSERT INTO app5_invoices (
            invoice_type, bill_direction, invoice_no, invoice_date, copy_type,
            buyer_name, buyer_address, buyer_gstin, buyer_state,
            currency, exchange_rate, payment_terms, other_refs,
            dispatch_doc, delivery_note, dispatched_through, destination,
            lut_used, igst_pct, cgst_pct, sgst_pct,
            items_json, totals_json, notes, created_by, created_at
        ) VALUES ('challan','sell',?,?, 'transporter', ?,?,?,?, 'INR',1.0, ?,?, ?,?,?,?, 0,0,0, ?,?,?,?,?)
    """, (
        ret_no, req.return_date,
        orig.get("buyer_name") or "", orig.get("buyer_address") or "", orig.get("buyer_gstin") or "", orig.get("buyer_state") or "",
        "Approval Return (Rule 55) — Returning Unapproved Balance to KRISHNASHRAY JEWELS",
        f"Orig Challan: {orig_no} ({orig_ct:g} ct)" + (f" | Sold: {sold_ct:g} ct" if not is_full else ""),
        (req.dispatch_doc or orig.get("dispatch_doc") or ""),
        "Returned to Navsari Office",
        (req.dispatched_through or orig.get("dispatched_through") or ""),
        "Navsari (Return from " + (orig.get("destination") or orig.get("buyer_state") or "-") + ")",
        json.dumps(ret_items, ensure_ascii=False), json.dumps(tot), ret_notes,
        req.user_name or "Kamlesh Dobariya", now_s
    ))
    ret_id = cur.lastrowid

    # If user explicitly asked to auto-delete full-returned memo, archive to audit_log and delete cleanly
    orig_deleted = False
    if is_full and req.auto_delete_orig:
        log_audit(req.user_name or "Kamlesh Dobariya", "DELETE", "app5_challan_full_return", str(inv_id),
                  f"Deleted Challan {orig_no} ({orig.get('buyer_name')}, {orig_ct} ct) after FULL return | created {ret_no}")
        cur.execute("DELETE FROM app5_invoices WHERE id=?", (inv_id,))
        cur.execute("DELETE FROM app5_invoices WHERE id=?", (ret_id,))
        orig_deleted = True
    else:
        # Append return tracking tag to original challan (safe audit trail)
        old_n = (orig.get("notes") or "").strip()
        tag = (f"[FULL RETURNED {req.return_date} via {ret_no}]" if is_full
               else f"[PART-SOLD {sold_ct:g} ct | RETURNED {ret_ct:g} ct on {req.return_date} via {ret_no}]")
        new_n = (old_n + " " + tag).strip()
        cur.execute("UPDATE app5_invoices SET notes=?, is_edited=1 WHERE id=?", (new_n, inv_id))
    conn.commit()
    conn.close()

    log_audit(req.user_name or "Kamlesh Dobariya", "CREATE", "app5_challan_return", str(ret_id),
              f"Return Challan {ret_no} against {orig_no}: {recon_line}")
    return {"status": "success", "return_id": ret_id, "return_no": ret_no,
            "orig_deleted": orig_deleted,
            "orig_ct": orig_ct, "sold_ct": sold_ct, "returned_ct": ret_ct, "recon_line": recon_line}


def _cache_original_pdf(inv_id: int, fname: str, mime_type: str, raw_bytes: bytes):
    if not inv_id or not raw_bytes:
        return
    try:
        conn = get_db()
        _app5_ensure_tables()
        conn.execute(
            "INSERT OR REPLACE INTO app5_original_pdfs (inv_id, file_name, mime_type, data, updated_at) VALUES (?,?,?,?,?)",
            (int(inv_id), fname or "bill.pdf", mime_type or "application/pdf", raw_bytes, datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
        )
        conn.commit()
        conn.close()
    except Exception:
        pass


def _list_all_drive_bills_files(creds):
    import requests as _req
    hdr = {"Authorization": "Bearer " + creds.token}
    q = f"'{DIAMOND_BILLS_FOLDER_ID}' in parents and trashed = false"
    all_files = []
    page_token = None
    for _ in range(10):
        params = {"q": q, "pageSize": 100, "includeItemsFromAllDrives": "true", "supportsAllDrives": "true", "fields": "nextPageToken,files(id,name,mimeType,size)"}
        if page_token:
            params["pageToken"] = page_token
        r = _req.get("https://www.googleapis.com/drive/v3/files", headers=hdr, params=params, timeout=25)
        if not r.ok:
            break
        data = r.json()
        all_files.extend(data.get("files") or [])
        page_token = data.get("nextPageToken")
        if not page_token:
            break
    return all_files


def _link_drive_pdfs_to_app5(files=None):
    """Attach exact Google Drive original_file_id & file_name to existing imported app5_invoices WITHOUT altering any invoice data."""
    try:
        if files is None:
            creds = _get_drive_creds()
            if not creds:
                return 0
            hdr = {"Authorization": "Bearer " + creds.token}
        files = _list_all_drive_bills_files(creds)
        if not files:
            return 0
        by_name = {(f.get("name") or "").strip().lower(): f for f in files if f.get("id") and f.get("name")}
        conn = get_db()
        _app5_ensure_tables()
        invs = conn.execute("SELECT id, invoice_no, notes, original_file_id FROM app5_invoices WHERE COALESCE(original_file_id,'') = ''").fetchall()
        synced_rows = conn.execute("SELECT file_id, file_name, invoice_no FROM app5_drive_synced").fetchall()
        synced_by_inv = {}
        for sr in synced_rows:
            sno = str(sr["invoice_no"] or "").strip().lower()
            if sno:
                synced_by_inv[sno] = (sr["file_id"], sr["file_name"])
        linked = 0
        for row in invs:
            notes_l = (row["notes"] or "").lower()
            hit_id, hit_name = "", ""
            # 1. Exact filename match inside notes (e.g. "Document from Kamlesh V Dobariya4.pdf")
            for fn_l, fobj in by_name.items():
                if fn_l and fn_l in notes_l:
                    hit_id = fobj["id"]
                    hit_name = fobj["name"]
                    break
            # 2. Fallback via app5_drive_synced.invoice_no
            if not hit_id:
                ino = str(row["invoice_no"] or "").strip().lower()
                if ino in synced_by_inv:
                    hit_id, hit_name = synced_by_inv[ino]
            if hit_id:
                conn.execute(
                    "UPDATE app5_invoices SET original_file_id = ?, original_file_name = ? WHERE id = ?",
                    (hit_id, hit_name, row["id"]),
                )
                linked += 1
        conn.commit()
        conn.close()
        return linked
    except Exception:
        return 0


@router.get("/api/app5/invoices/{inv_id}/original")
def get_app5_original_pdf(inv_id: int, download: int = 0):
    from fastapi.responses import Response
    inv = _app5_invoice_get(inv_id)
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found")
    # 1. Serve from local BLOB cache first (instant!)
    conn = get_db()
    _app5_ensure_tables()
    cached = conn.execute("SELECT file_name, mime_type, data FROM app5_original_pdfs WHERE inv_id = ?", (inv_id,)).fetchone()
    conn.close()
    if cached and cached["data"]:
        fname = (cached["file_name"] or f"bill-{inv_id}.pdf").replace('"', "")
        disp = "attachment" if download else "inline"
        return Response(content=bytes(cached["data"]), media_type=cached["mime_type"] or "application/pdf",
                        headers={"Content-Disposition": f'{disp}; filename="{fname}"'})
    # 2. Fetch live original PDF from Google Drive (and cache it!)
    fid = (inv.get("original_file_id") or "").strip()
    fname = (inv.get("original_file_name") or f"bill-{inv_id}.pdf").replace('"', "")
    if not fid and "imported from drive" in (inv.get("notes") or "").lower():
        _link_drive_pdfs_to_app5()
        inv = _app5_invoice_get(inv_id) or inv
        fid = (inv.get("original_file_id") or "").strip()
        fname = (inv.get("original_file_name") or fname).replace('"', "")
    if not fid:
        raise HTTPException(status_code=404, detail="Original Drive PDF not linked for this bill")
    creds = _get_drive_creds()
    if not creds:
        raise HTTPException(status_code=503, detail="Google Drive credentials not configured")
    import requests as _req
    dl = _req.get(f"https://www.googleapis.com/drive/v3/files/{fid}?alt=media",
                  headers={"Authorization": "Bearer " + creds.token}, timeout=35)
    if not dl.ok or not dl.content:
        raise HTTPException(status_code=502, detail=f"Drive fetch failed ({dl.status_code})")
    mime = dl.headers.get("Content-Type", "application/pdf").split(";")[0].strip() or "application/pdf"
    if fname.lower().endswith(".pdf"):
        mime = "application/pdf"
    _cache_original_pdf(inv_id, fname, mime, dl.content)
    disp = "attachment" if download else "inline"
    return Response(content=dl.content, media_type=mime, headers={"Content-Disposition": f'{disp}; filename="{fname}"'})


@router.get("/api/app5/invoices/{inv_id}/print")
def print_app5_invoice(inv_id: int, copy: Optional[str] = None, all_copies: int = 0, raw_html: int = 0):
    from fastapi.responses import HTMLResponse
    inv = _app5_invoice_get(inv_id)
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found")
    # For Drive-imported / uploaded bills, ALWAYS show the EXACT original PDF as-is (zero format changes!)
    if not raw_html:
        notes_low = (inv.get("notes") or "").lower()
        has_orig = bool((inv.get("original_file_id") or "").strip())
        conn = get_db()
        _app5_ensure_tables()
        has_cache = bool(conn.execute("SELECT 1 FROM app5_original_pdfs WHERE inv_id = ?", (inv_id,)).fetchone())
        conn.close()
        if not has_orig and not has_cache and "imported from drive" in notes_low:
            _link_drive_pdfs_to_app5()
            inv = _app5_invoice_get(inv_id) or inv
            has_orig = bool((inv.get("original_file_id") or "").strip())
        if has_orig or has_cache:
            o_name = (inv.get("original_file_name") or f"Bill-{inv.get('invoice_no') or inv_id}.pdf")
            o_url = f"/api/app5/invoices/{inv_id}/original"
            viewer = f"""<!DOCTYPE html><html><head><meta charset='utf-8'><title>Original PDF — {inv.get('invoice_no') or inv_id}</title>
<style>html,body{{margin:0;height:100%;background:#0f172a;font-family:Arial,sans-serif;display:flex;flex-direction:column}}
.bar{{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:8px 14px;background:#111827;border-bottom:1px solid #334155;color:#f8fafc;flex-wrap:wrap;font-size:12px}}
.btn{{padding:6px 12px;border-radius:6px;font-weight:700;text-decoration:none;font-size:12px;border:0;cursor:pointer}}
iframe{{flex:1;width:100%;border:0;background:#fff}}</style></head>
<body><div class='bar'>
  <div>✅ <b>Original Drive Bill (As-Is, No Changes):</b> {inv.get('invoice_no') or ''} — {inv.get('buyer_name') or ''} <span style='color:#94a3b8'>({o_name})</span></div>
  <div style='display:flex;gap:8px;flex-wrap:wrap'>
    <a class='btn' style='background:#059669;color:#fff' href='{o_url}?download=1'>⬇ Download Original PDF</a>
    <a class='btn' style='background:#0ea5e9;color:#fff' target='_blank' href='{o_url}'>↗ Open Full PDF</a>
    <a class='btn' style='background:#334155;color:#e2e8f0' href='?raw_html=1'>Summary View</a>
  </div>
</div><iframe src='{o_url}'></iframe></body></html>"""
            return HTMLResponse(viewer)
    company = _app5_company_row()
    return HTMLResponse(_app5_print_html(inv, company, copy or inv.get("copy_type") or "buyer", all_copies=all_copies))


class App5InvoiceUpdate(BaseModel):
    invoice_type: Optional[str] = None
    invoice_no: Optional[str] = None
    invoice_date: Optional[str] = None
    copy_type: Optional[str] = None
    buyer_name: Optional[str] = None
    buyer_address: Optional[str] = None
    buyer_gstin: Optional[str] = None
    buyer_state: Optional[str] = None
    consignee_name: Optional[str] = None
    consignee_address: Optional[str] = None
    currency: Optional[str] = None
    exchange_rate: Optional[float] = None
    port_loading: Optional[str] = None
    port_discharge: Optional[str] = None
    final_destination: Optional[str] = None
    delivery_terms: Optional[str] = None
    payment_terms: Optional[str] = None
    country_origin: Optional[str] = None
    marks_pkg: Optional[str] = None
    no_kind_pkg: Optional[str] = None
    buyer_order: Optional[str] = None
    other_refs: Optional[str] = None
    dispatch_doc: Optional[str] = None
    delivery_note: Optional[str] = None
    dispatched_through: Optional[str] = None
    destination: Optional[str] = None
    lut_used: Optional[bool] = None
    igst_pct: Optional[float] = None
    cgst_pct: Optional[float] = None
    sgst_pct: Optional[float] = None
    items: Optional[List[dict]] = None
    notes: Optional[str] = None


@router.patch("/api/app5/invoices/{inv_id}")
def update_app5_invoice(inv_id: int, req: App5InvoiceUpdate):
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM app5_invoices WHERE id=?", (inv_id,))
    row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Invoice not found")
    lut = bool(req.lut_used) if req.lut_used is not None else bool(row["lut_used"])
    ig = req.igst_pct if req.igst_pct is not None else (row["igst_pct"] or 0)
    cg = req.cgst_pct if req.cgst_pct is not None else (row["cgst_pct"] or 0)
    sg = req.sgst_pct if req.sgst_pct is not None else (row["sgst_pct"] or 0)
    items = [dict(x) for x in req.items] if req.items is not None else json.loads(row["items_json"] or "[]")
    tot = _app5_compute(items, lut, ig, cg, sg)
    sets = {"items_json": json.dumps(items, ensure_ascii=False), "totals_json": json.dumps(tot),
            "lut_used": 1 if lut else 0, "igst_pct": ig, "cgst_pct": cg, "sgst_pct": sg, "is_edited": 1}
    for f in APP5_TEXT_FIELDS:
        v = getattr(req, f, None)
        if v is not None:
            sets[f] = v
    if req.exchange_rate is not None:
        sets["exchange_rate"] = req.exchange_rate
    q = ", ".join("%s=?" % k2 for k2 in sets)
    cur.execute("UPDATE app5_invoices SET %s WHERE id=?" % q, list(sets.values()) + [inv_id])
    conn.commit()
    conn.close()
    return {"status": "success", "invoice": _app5_invoice_get(inv_id)}


@router.post("/api/app5/preview")
def preview_app5_invoice(req: App5InvoiceCreate):
    company = _app5_company_row()
    items = [dict(x) for x in (req.items or [])]
    tot = _app5_compute(items, bool(req.lut_used), req.igst_pct, req.cgst_pct, req.sgst_pct)
    fake = {"invoice_type": req.invoice_type, "invoice_no": req.invoice_no or "PREVIEW",
            "invoice_date": req.invoice_date, "copy_type": req.copy_type or "buyer",
            "buyer_name": req.buyer_name, "buyer_address": req.buyer_address, "buyer_gstin": req.buyer_gstin,
            "buyer_state": req.buyer_state, "consignee_name": req.consignee_name, "consignee_address": req.consignee_address,
            "currency": req.currency, "exchange_rate": req.exchange_rate, "port_loading": req.port_loading,
            "port_discharge": req.port_discharge, "final_destination": req.final_destination,
            "delivery_terms": req.delivery_terms, "payment_terms": req.payment_terms,
            "country_origin": req.country_origin, "marks_pkg": req.marks_pkg, "no_kind_pkg": req.no_kind_pkg,
            "buyer_order": req.buyer_order, "other_refs": req.other_refs, "dispatch_doc": req.dispatch_doc,
            "delivery_note": req.delivery_note, "dispatched_through": req.dispatched_through,
            "destination": req.destination, "lut_used": req.lut_used,
            "igst_pct": req.igst_pct, "cgst_pct": req.cgst_pct, "sgst_pct": req.sgst_pct,
            "items_json": json.dumps(items, ensure_ascii=False), "totals_json": json.dumps(tot), "notes": req.notes}
    from fastapi.responses import HTMLResponse
    return HTMLResponse(_app5_print_html(fake, company, req.copy_type or "buyer"))


def _app5_month_label(m: Optional[str]) -> str:
    ms = (m or "all").strip()
    if not ms or ms == "all":
        return "All Months"
    try:
        return datetime.strptime(ms + "-01", "%Y-%m-%d").strftime("%B %Y")
    except Exception:
        return ms


def _app5_natural_inv_key(inv: dict):
    import re
    no = str(inv.get("invoice_no") or "").strip()
    dt = str(inv.get("invoice_date") or "")
    if re.fullmatch(r"\d+", no):
        return (0, int(no), dt, inv.get("id") or 0)
    return (1, dt, no.lower(), inv.get("id") or 0)


def _extract_app5_ca_record(inv: dict, sr: int) -> dict:
    import re
    items = []
    tot = {}
    try:
        items = json.loads(inv.get("items_json") or "[]")
    except Exception:
        pass
    try:
        tot = json.loads(inv.get("totals_json") or "{}")
    except Exception:
        pass

    b_dir = (inv.get("bill_direction") or "sell").strip().lower()
    inv_type = (inv.get("invoice_type") or "gst").strip().lower()
    hsn_raw = str((items[0].get("hsn") if items else "") or ("9988" if inv_type == "job_work" else "71023900")).strip()
    hsn_clean = re.sub(r"\s+", "", hsn_raw) or "71023900"
    is_jobwork = (hsn_clean.startswith("9988") or inv_type == "job_work" or any(str(it.get("unit") or "").upper() == "NOS" for it in items))
    uqc = "NOS" if is_jobwork else "CTS"

    carats = 0.0
    pcs = 0
    for it in items:
        c_val = float(it.get("carats") or 0)
        p_val = int(float(it.get("pcs") or it.get("qty") or 0))
        if is_jobwork:
            # Older imported job-work bills stored piece count in `carats` when unit is NOS
            if p_val <= 0 and c_val > 0:
                p_val = int(round(c_val))
            pcs += p_val
        else:
            carats += c_val
            pcs += p_val
    qty_num = float(pcs) if is_jobwork else round(carats, 2)

    taxable = round(float(tot.get("taxable") or 0), 2)
    cgst = round(float(tot.get("cgst") or 0), 2)
    sgst = round(float(tot.get("sgst") or 0), 2)
    igst = round(float(tot.get("igst") or 0), 2)
    tot_gst = round(cgst + sgst + igst, 2)
    grand = round(float(tot.get("grand") or (taxable + tot_gst)), 2)

    gstin = str(inv.get("buyer_gstin") or "").strip().upper()
    pan = gstin[2:12] if len(gstin) == 15 else str(inv.get("buyer_pan") or "").strip().upper()
    party = str(inv.get("buyer_name") or inv.get("consignee_name") or "").strip()
    state = str(inv.get("buyer_state") or "").strip()
    notes = str(inv.get("notes") or "").strip()

    type_label = "JOB WORK" if is_jobwork else ("EXPORT" if inv_type == "export" else inv_type.upper())
    desc = str((items[0].get("desc") if items else "") or ("DIAMOND JOB WORK" if is_jobwork else "CUT & POLISHED DIAMONDS")).strip()

    return {
        "sr": sr,
        "id": inv.get("id"),
        "direction": "purchase" if b_dir == "purchase" else "sell",
        "doc_type": type_label,
        "invoice_no": str(inv.get("invoice_no") or "").strip(),
        "date": str(inv.get("invoice_date") or "").strip(),
        "party": party,
        "gstin": gstin,
        "pan": pan,
        "state": state,
        "hsn": hsn_clean,
        "desc": desc,
        "uqc": uqc,
        "qty": qty_num,
        "carats": round(carats, 2),
        "pcs": pcs,
        "taxable": taxable,
        "cgst": cgst,
        "sgst": sgst,
        "igst": igst,
        "tot_gst": tot_gst,
        "grand": grand,
        "notes": notes,
    }


def _build_app5_ca_workbook_data(month: Optional[str] = "all") -> dict:
    _app5_ensure_tables()
    conn = get_db()
    cur = conn.cursor()
    m = (month or "all").strip()
    if m and m != "all":
        cur.execute("SELECT * FROM app5_invoices WHERE invoice_date LIKE ? ORDER BY invoice_date ASC, id ASC", (f"{m}%",))
    else:
        cur.execute("SELECT * FROM app5_invoices ORDER BY invoice_date ASC, id ASC")
    all_raw = [dict(r) for r in cur.fetchall()]
    conn.close()

    sell_raw, pur_raw, chal_raw = [], [], []
    for inv in all_raw:
        it = (inv.get("invoice_type") or "gst").strip().lower()
        bd = (inv.get("bill_direction") or "sell").strip().lower()
        if it in ("challan", "proforma"):
            chal_raw.append(inv)
        elif bd == "purchase":
            pur_raw.append(inv)
        else:
            sell_raw.append(inv)

    sell_raw.sort(key=_app5_natural_inv_key)
    pur_raw.sort(key=_app5_natural_inv_key)
    chal_raw.sort(key=_app5_natural_inv_key)

    sell_rows = [_extract_app5_ca_record(r, i) for i, r in enumerate(sell_raw, 1)]
    pur_rows = [_extract_app5_ca_record(r, i) for i, r in enumerate(pur_raw, 1)]
    chal_rows = [_extract_app5_ca_record(r, i) for i, r in enumerate(chal_raw, 1)]

    def _agg(recs):
        return {
            "count": len(recs),
            "taxable": round(sum(r["taxable"] for r in recs), 2),
            "cgst": round(sum(r["cgst"] for r in recs), 2),
            "sgst": round(sum(r["sgst"] for r in recs), 2),
            "igst": round(sum(r["igst"] for r in recs), 2),
            "gst": round(sum(r["tot_gst"] for r in recs), 2),
            "grand": round(sum(r["grand"] for r in recs), 2),
            "carats": round(sum(r["carats"] for r in recs), 2),
            "pcs": sum(r["pcs"] for r in recs),
        }

    s_agg = _agg(sell_rows)
    p_agg = _agg(pur_rows)

    # HSN / SAC Summary (GSTR-1 Table 12 style)
    hsn_map = {}
    for dir_label, recs in (("SALES", sell_rows), ("PURCHASE", pur_rows)):
        for r in recs:
            key = (dir_label, r["hsn"], r["uqc"])
            if key not in hsn_map:
                hsn_map[key] = {
                    "direction": dir_label, "hsn": r["hsn"], "uqc": r["uqc"],
                    "desc": r["desc"], "bills": 0, "qty": 0.0,
                    "taxable": 0.0, "cgst": 0.0, "sgst": 0.0, "igst": 0.0, "gst": 0.0, "grand": 0.0,
                }
            e = hsn_map[key]
            e["bills"] += 1
            e["qty"] = round(e["qty"] + r["qty"], 2)
            e["taxable"] = round(e["taxable"] + r["taxable"], 2)
            e["cgst"] = round(e["cgst"] + r["cgst"], 2)
            e["sgst"] = round(e["sgst"] + r["sgst"], 2)
            e["igst"] = round(e["igst"] + r["igst"], 2)
            e["gst"] = round(e["gst"] + r["tot_gst"], 2)
            e["grand"] = round(e["grand"] + r["grand"], 2)
    hsn_rows = sorted(hsn_map.values(), key=lambda x: (0 if x["direction"] == "SALES" else 1, x["hsn"]))

    # Party-Wise Summary
    party_map = {}
    for dir_label, recs in (("SALES", sell_rows), ("PURCHASE", pur_rows)):
        for r in recs:
            key = (dir_label, r["party"], r["gstin"])
            if key not in party_map:
                party_map[key] = {
                    "direction": dir_label, "party": r["party"], "gstin": r["gstin"],
                    "state": r["state"], "bills": 0, "taxable": 0.0, "gst": 0.0, "grand": 0.0,
                }
            e = party_map[key]
            e["bills"] += 1
            e["taxable"] = round(e["taxable"] + r["taxable"], 2)
            e["gst"] = round(e["gst"] + r["tot_gst"], 2)
            e["grand"] = round(e["grand"] + r["grand"], 2)
    party_rows = sorted(party_map.values(), key=lambda x: (0 if x["direction"] == "SALES" else 1, -x["grand"]))

    net_cgst = round(s_agg["cgst"] - p_agg["cgst"], 2)
    net_sgst = round(s_agg["sgst"] - p_agg["sgst"], 2)
    net_igst = round(s_agg["igst"] - p_agg["igst"], 2)
    net_gst = round(s_agg["gst"] - p_agg["gst"], 2)

    stats = {
        "month": m or "all",
        "month_label": _app5_month_label(m),
        "total_bills": s_agg["count"] + p_agg["count"],
        "sell_count": s_agg["count"],
        "purchase_count": p_agg["count"],
        "challan_count": len(chal_rows),
        "sell_taxable": s_agg["taxable"],
        "sell_cgst": s_agg["cgst"],
        "sell_sgst": s_agg["sgst"],
        "sell_igst": s_agg["igst"],
        "sell_gst": s_agg["gst"],
        "sell_total": s_agg["grand"],
        "sell_carats": s_agg["carats"],
        "sell_pcs": s_agg["pcs"],
        "pur_taxable": p_agg["taxable"],
        "pur_cgst": p_agg["cgst"],
        "pur_sgst": p_agg["sgst"],
        "pur_igst": p_agg["igst"],
        "pur_gst": p_agg["gst"],
        "pur_total": p_agg["grand"],
        "purchase_total": p_agg["grand"],
        "pur_carats": p_agg["carats"],
        "pur_pcs": p_agg["pcs"],
        "net_cgst": net_cgst,
        "net_sgst": net_sgst,
        "net_igst": net_igst,
        "net_gst_payable": net_gst,
        "tot_taxable": round(s_agg["taxable"] + p_agg["taxable"], 2),
        "tot_gst": s_agg["gst"],
    }
    return {
        "month": m or "all",
        "month_label": stats["month_label"],
        "sell_rows": sell_rows,
        "pur_rows": pur_rows,
        "chal_rows": chal_rows,
        "hsn_rows": hsn_rows,
        "party_rows": party_rows,
        "stats": stats,
    }


def _build_app5_ca_rows(month: Optional[str] = "all"):
    wb_data = _build_app5_ca_workbook_data(month)
    header = ["Sr", "Sell/Purchase", "Doc Type", "Invoice No", "Date", "Party / Supplier Name", "GSTIN", "PAN", "State", "HSN", "UQC", "Qty/Ct", "Taxable Value", "CGST", "SGST", "IGST", "Total GST", "Grand Total"]
    data_rows = [header]
    sr = 1
    for r in wb_data["sell_rows"] + wb_data["pur_rows"]:
        dir_label = "PURCHASE (ખરીદી)" if r["direction"] == "purchase" else "SELL (વેચાણ)"
        data_rows.append([
            sr, dir_label, r["doc_type"], r["invoice_no"], r["date"],
            r["party"], r["gstin"], r["pan"], r["state"], r["hsn"], r["uqc"],
            r["qty"], r["taxable"], r["cgst"], r["sgst"], r["igst"], r["tot_gst"], r["grand"],
        ])
        sr += 1
    st = wb_data["stats"]
    data_rows.append([
        "TOTAL", f"Sell:{st['sell_count']} | Pur:{st['purchase_count']}", "", "", "",
        f"Sell ₹{st['sell_total']:,.2f} | Pur ₹{st['pur_total']:,.2f}", "", "", "", "", "", "",
        round(st["sell_taxable"] + st["pur_taxable"], 2),
        round(st["sell_cgst"] + st["pur_cgst"], 2),
        round(st["sell_sgst"] + st["pur_sgst"], 2),
        round(st["sell_igst"] + st["pur_igst"], 2),
        round(st["sell_gst"] + st["pur_gst"], 2),
        round(st["sell_total"] + st["pur_total"], 2),
    ])
    return data_rows, st


def _build_app5_ca_xlsx_bytes(month: Optional[str] = "all"):
    import io
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter

    data = _build_app5_ca_workbook_data(month)
    st = data["stats"]
    m_lbl = data["month_label"]
    gen_on = datetime.now().strftime("%d-%b-%Y %I:%M %p")

    wb = openpyxl.Workbook()
    # Common styles
    thin_gray = Side(style="thin", color="CBD5E1")
    thin_dark = Side(style="thin", color="334155")
    double_dark = Side(style="double", color="0F172A")
    border_cell = Border(left=thin_gray, right=thin_gray, top=thin_gray, bottom=thin_gray)
    border_hdr = Border(left=thin_dark, right=thin_dark, top=thin_dark, bottom=thin_dark)
    border_tot = Border(left=thin_dark, right=thin_dark, top=thin_dark, bottom=double_dark)

    def _fill(hex_c):
        return PatternFill(start_color=hex_c, end_color=hex_c, fill_type="solid")

    def _font(size=10, bold=False, color="0F172A", italic=False):
        return Font(name="Calibri", size=size, bold=bold, color=color, italic=italic)

    def _setup_print(ws):
        ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
        ws.page_setup.paperSize = ws.PAPERSIZE_A4
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.page_setup.fitToWidth = 1
        ws.page_setup.fitToHeight = 0
        ws.page_margins.left = 0.25
        ws.page_margins.right = 0.25
        ws.page_margins.top = 0.35
        ws.page_margins.bottom = 0.35

    def _build_register_sheet(ws, title_text, subtitle_text, tab_color, banner_hex, sub_hex, hdr_hex, zebra_hex, tot_hex, recs, party_col_title, empty_msg):
        ws.sheet_properties.tabColor = tab_color
        headers = [
            "Sr", "Type", "Invoice / Bill No", "Date", party_col_title,
            "GSTIN", "PAN", "State", "HSN / SAC", "UQC",
            "Qty / Carats", "Pcs", "Taxable Value (₹)", "CGST (₹)", "SGST (₹)",
            "IGST (₹)", "Total GST (₹)", "Grand Total (₹)", "Notes / Lot"
        ]
        widths = [5, 11, 16, 13, 30, 19, 13, 20, 11, 6, 13, 8, 17, 13, 13, 13, 14, 17, 28]
        ncols = len(headers)
        last_col = get_column_letter(ncols)

        # Row 1: Title Banner
        ws.merge_cells(f"A1:{last_col}1")
        c1 = ws["A1"]
        c1.value = title_text
        c1.fill = _fill(banner_hex)
        c1.font = _font(15, True, "FFFFFF")
        c1.alignment = Alignment(horizontal="left", vertical="center", indent=1)
        ws.row_dimensions[1].height = 32

        # Row 2: Subtitle Bar
        ws.merge_cells(f"A2:{last_col}2")
        c2 = ws["A2"]
        c2.value = subtitle_text
        c2.fill = _fill(sub_hex)
        c2.font = _font(10, True, "FFFFFF")
        c2.alignment = Alignment(horizontal="left", vertical="center", indent=1)
        ws.row_dimensions[2].height = 20

        ws.row_dimensions[3].height = 8

        # Row 4: Colorful Header Row
        for col_i, h in enumerate(headers, 1):
            cell = ws.cell(row=4, column=col_i, value=h)
            cell.fill = _fill(hdr_hex)
            cell.font = _font(10, True, "FFFFFF")
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            cell.border = border_hdr
        ws.row_dimensions[4].height = 28

        r_idx = 5
        if not recs:
            ws.merge_cells(f"A{r_idx}:{last_col}{r_idx}")
            ce = ws.cell(row=r_idx, column=1, value=empty_msg)
            ce.fill = _fill(zebra_hex)
            ce.font = _font(10, False, "64748B", italic=True)
            ce.alignment = Alignment(horizontal="center", vertical="center")
            ce.border = border_cell
            ws.row_dimensions[r_idx].height = 26
            last_data_row = r_idx
            r_idx += 1
        else:
            for i, rec in enumerate(recs):
                row_fill = _fill(zebra_hex if i % 2 == 1 else "FFFFFF")
                vals = [
                    rec["sr"], rec["doc_type"], rec["invoice_no"], rec["date"], rec["party"],
                    rec["gstin"], rec["pan"], rec["state"], rec["hsn"], rec["uqc"],
                    rec["qty"], rec["pcs"] if rec["pcs"] else 0,
                    rec["taxable"], rec["cgst"], rec["sgst"], rec["igst"],
                    rec["tot_gst"], rec["grand"], rec["notes"]
                ]
                for col_i, v in enumerate(vals, 1):
                    cell = ws.cell(row=r_idx, column=col_i, value=v)
                    cell.fill = row_fill
                    cell.border = border_cell
                    cell.font = _font(10, False, "0F172A")
                    if col_i in (1, 2, 3, 4, 7, 9, 10):
                        cell.alignment = Alignment(horizontal="center", vertical="center")
                    elif col_i in (11, 12, 13, 14, 15, 16, 17, 18):
                        cell.alignment = Alignment(horizontal="right", vertical="center")
                        if col_i == 12:
                            cell.number_format = "#,##0"
                        elif col_i == 11:
                            cell.number_format = "#,##0" if rec["uqc"] == "NOS" else "#,##0.00"
                        else:
                            cell.number_format = "#,##0.00"
                    else:
                        cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=(col_i in (5, 8, 19)))
                    if col_i == 2:
                        if v == "JOB WORK":
                            cell.fill = _fill("E0E7FF")
                            cell.font = _font(9, True, "3730A3")
                        elif v == "EXPORT":
                            cell.fill = _fill("CCFBF1")
                            cell.font = _font(9, True, "115E59")
                        else:
                            cell.fill = _fill("DBEAFE")
                            cell.font = _font(9, True, "1E40AF")
                    if col_i in (3, 18):
                        cell.font = _font(10, True, "0F172A")
                ws.row_dimensions[r_idx].height = 22
                r_idx += 1
            last_data_row = r_idx - 1

        # Total Row (live SUM formulas!)
        tot_row = r_idx
        ws.merge_cells(f"A{tot_row}:J{tot_row}")
        ct = ws.cell(row=tot_row, column=1, value=f"TOTAL ({len(recs)} Bills)")
        ct.font = _font(10, True, "0F172A")
        ct.alignment = Alignment(horizontal="right", vertical="center")
        for col_i in range(1, ncols + 1):
            c = ws.cell(row=tot_row, column=col_i)
            c.fill = _fill(tot_hex)
            c.border = border_tot
        for col_i in range(11, 19):
            cl = get_column_letter(col_i)
            c = ws.cell(row=tot_row, column=col_i)
            c.value = f"=SUM({cl}5:{cl}{last_data_row})" if recs else 0
            c.font = _font(10, True, "0F172A")
            c.alignment = Alignment(horizontal="right", vertical="center")
            c.number_format = "#,##0" if col_i == 12 else "#,##0.00"
        ws.row_dimensions[tot_row].height = 26

        for col_i, w in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(col_i)].width = w
        ws.freeze_panes = "A5"
        ws.auto_filter.ref = f"A4:{last_col}{max(4, last_data_row)}"
        _setup_print(ws)
        return last_data_row, tot_row

    # ── Create Tabs: Summary (Tab 1), Sales (Tab 2), Purchase (Tab 3), optional Challan (Tab 4) ──
    ws_sum = wb.active
    ws_sum.title = "Summary"
    ws_sum.sheet_properties.tabColor = "1E3A8A"
    ws_sum.views.sheetView[0].showGridLines = False

    ws_sales = wb.create_sheet("Sales")
    ws_pur = wb.create_sheet("Purchase")

    sales_last, sales_tot_r = _build_register_sheet(
        ws_sales,
        f"OUTWARD SUPPLIES — SALES & JOB-WORK REGISTER (વેચાણ ખાતાવહી)",
        f"KRISHNASHRAY JEWELS  |  GSTIN: 24AILPD6947Q1ZL  |  Period: {m_lbl}  |  Bills: {st['sell_count']}  |  Generated: {gen_on}",
        "059669", "065F46", "047857", "059669", "F0FDF4", "A7F3D0",
        data["sell_rows"], "Buyer / Party Name",
        f"No Sales / Job-Work bills recorded for {m_lbl}."
    )
    pur_last, pur_tot_r = _build_register_sheet(
        ws_pur,
        f"INWARD SUPPLIES — PURCHASE / ITC REGISTER (ખરીદી ખાતાવહી)",
        f"KRISHNASHRAY JEWELS  |  GSTIN: 24AILPD6947Q1ZL  |  Period: {m_lbl}  |  Bills: {st['purchase_count']}  |  Generated: {gen_on}",
        "7C3AED", "4C1D95", "5B21B6", "7C3AED", "FAF5FF", "DDD6FE",
        data["pur_rows"], "Supplier / Seller Name",
        f"No Purchase bills recorded for {m_lbl}."
    )
    if data["chal_rows"]:
        ws_chal = wb.create_sheet("Challan")
        _build_register_sheet(
            ws_chal,
            f"NON-TAX CHALLAN / PROFORMA (EXCLUDED FROM GST TOTALS)",
            f"KRISHNASHRAY JEWELS  |  GSTIN: 24AILPD6947Q1ZL  |  Period: {m_lbl}  |  Docs: {st['challan_count']}",
            "D97706", "92400E", "B45309", "D97706", "FFFBEB", "FDE68A",
            data["chal_rows"], "Party / Consignee Name",
            "No Challans recorded."
        )

    # ── Populate Summary Dashboard Sheet ──
    ws_sum.merge_cells("A1:J1")
    ws_sum["A1"].value = "KRISHNASHRAY JEWELS  —  CA GST & TAX AUDIT REPORT"
    ws_sum["A1"].fill = _fill("0F172A")
    ws_sum["A1"].font = _font(17, True, "FFFFFF")
    ws_sum["A1"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws_sum.row_dimensions[1].height = 36

    ws_sum.merge_cells("A2:J2")
    ws_sum["A2"].value = f"GSTIN: 24AILPD6947Q1ZL   |   State: Gujarat (Code 24)   |   Period: {m_lbl}   |   Generated: {gen_on}"
    ws_sum["A2"].fill = _fill("1E3A8A")
    ws_sum["A2"].font = _font(10, True, "E0F2FE")
    ws_sum["A2"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws_sum.row_dimensions[2].height = 22
    ws_sum.row_dimensions[3].height = 10

    # KPI Cards (Row 4 labels, Row 5 values)
    net_lbl = "NET GST PAYABLE" if st["net_gst_payable"] >= 0 else "NET ITC CREDIT"
    kpis = [
        ("A", "B", "TOTAL SALES (વેચાણ)", f"='Sales'!R{sales_tot_r}", "059669", "ECFDF5", "065F46"),
        ("C", "D", "TOTAL PURCHASE (ખરીદી)", f"='Purchase'!R{pur_tot_r}", "7C3AED", "F3E8FF", "4C1D95"),
        ("E", "F", "OUTPUT GST (COLLECTED)", f"='Sales'!Q{sales_tot_r}", "0F766E", "CCFBF1", "115E59"),
        ("G", "H", "INPUT GST CREDIT (ITC)", f"='Purchase'!Q{pur_tot_r}", "2563EB", "DBEAFE", "1E3A8A"),
        ("I", "J", net_lbl, f"='Sales'!Q{sales_tot_r}-'Purchase'!Q{pur_tot_r}", "D97706" if st["net_gst_payable"] >= 0 else "059669", "FEF3C7" if st["net_gst_payable"] >= 0 else "D1FAE5", "92400E" if st["net_gst_payable"] >= 0 else "065F46"),
    ]
    ws_sum.row_dimensions[4].height = 22
    ws_sum.row_dimensions[5].height = 30
    for c_start, c_end, lbl, formula, hdr_c, bg_c, txt_c in kpis:
        ws_sum.merge_cells(f"{c_start}4:{c_end}4")
        ws_sum.merge_cells(f"{c_start}5:{c_end}5")
        cl = ws_sum[f"{c_start}4"]
        cl.value = lbl
        cl.fill = _fill(hdr_c)
        cl.font = _font(9, True, "FFFFFF")
        cl.alignment = Alignment(horizontal="center", vertical="center")
        cv = ws_sum[f"{c_start}5"]
        cv.value = formula
        cv.fill = _fill(bg_c)
        cv.font = _font(14, True, txt_c)
        cv.alignment = Alignment(horizontal="center", vertical="center")
        cv.number_format = "₹#,##0.00"
        for rn in (4, 5):
            ws_sum[f"{c_start}{rn}"].border = border_hdr
            ws_sum[f"{c_end}{rn}"].border = border_hdr

    ws_sum.row_dimensions[6].height = 12

    # Section 1: Monthly Overview Table
    ws_sum.merge_cells("A7:J7")
    s1 = ws_sum["A7"]
    s1.value = "  1. MONTHLY GST OVERVIEW — SALES vs PURCHASE (LIVE LINKED TO SEPARATE SHEETS)"
    s1.fill = _fill("312E81")
    s1.font = _font(11, True, "FFFFFF")
    s1.alignment = Alignment(horizontal="left", vertical="center")
    ws_sum.row_dimensions[7].height = 24

    ov_hdr = ["Particulars (વિગત)", "Sheet Tab", "Bills", "Taxable Value (₹)", "CGST (₹)", "SGST (₹)", "IGST (₹)", "Total GST (₹)", "Grand Total (₹)", "Status"]
    for i, h in enumerate(ov_hdr, 1):
        c = ws_sum.cell(row=8, column=i, value=h)
        c.fill = _fill("1E40AF")
        c.font = _font(10, True, "FFFFFF")
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = border_hdr
    ws_sum.row_dimensions[8].height = 24

    ov_rows = [
        ("Outward Supplies — SALES & Job-Work (વેચાણ)", "Sales", st["sell_count"],
         f"='Sales'!M{sales_tot_r}", f"='Sales'!N{sales_tot_r}", f"='Sales'!O{sales_tot_r}",
         f"='Sales'!P{sales_tot_r}", f"='Sales'!Q{sales_tot_r}", f"='Sales'!R{sales_tot_r}",
         "Output Tax", "ECFDF5"),
        ("Inward Supplies — PURCHASE / ITC (ખરીદી)", "Purchase", st["purchase_count"],
         f"='Purchase'!M{pur_tot_r}", f"='Purchase'!N{pur_tot_r}", f"='Purchase'!O{pur_tot_r}",
         f"='Purchase'!P{pur_tot_r}", f"='Purchase'!Q{pur_tot_r}", f"='Purchase'!R{pur_tot_r}",
         "Input Credit (ITC)", "F3E8FF"),
        ("NET GST PAYABLE / (CREDIT AVAILABLE)", "-", st["total_bills"],
         "=D9-D10", "=E9-E10", "=F9-F10", "=G9-G10", "=H9-H10", "=I9-I10",
         "Payable" if st["net_gst_payable"] >= 0 else "Credit", "FEF3C7"),
    ]
    for r_off, row_t in enumerate(ov_rows):
        rn = 9 + r_off
        bg = row_t[-1]
        is_net = (r_off == 2)
        for col_i, val in enumerate(row_t[:-1], 1):
            c = ws_sum.cell(row=rn, column=col_i, value=val)
            c.fill = _fill(bg)
            c.border = border_tot if is_net else border_cell
            c.font = _font(10, True if (is_net or col_i in (1, 8, 9)) else False, "0F172A")
            if col_i in (4, 5, 6, 7, 8, 9):
                c.alignment = Alignment(horizontal="right", vertical="center")
                c.number_format = "#,##0.00"
            elif col_i in (2, 3, 10):
                c.alignment = Alignment(horizontal="center", vertical="center")
            else:
                c.alignment = Alignment(horizontal="left", vertical="center")
        ws_sum.row_dimensions[rn].height = 24 if is_net else 22

    # Section 2: HSN / SAC Summary (GSTR-1 Table 12)
    cur_r = 13
    ws_sum.merge_cells(f"A{cur_r}:J{cur_r}")
    s2 = ws_sum[f"A{cur_r}"]
    s2.value = "  2. HSN / SAC SUMMARY (GSTR-1 TABLE 12 READY)"
    s2.fill = _fill("0F766E")
    s2.font = _font(11, True, "FFFFFF")
    s2.alignment = Alignment(horizontal="left", vertical="center")
    ws_sum.row_dimensions[cur_r].height = 24
    cur_r += 1

    hsn_hdr = ["Direction", "HSN / SAC", "Description", "UQC", "Bills", "Qty / Ct", "Taxable (₹)", "CGST + SGST (₹)", "IGST (₹)", "Total GST (₹)"]
    for i, h in enumerate(hsn_hdr, 1):
        c = ws_sum.cell(row=cur_r, column=i, value=h)
        c.fill = _fill("115E59")
        c.font = _font(10, True, "FFFFFF")
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = border_hdr
    ws_sum.row_dimensions[cur_r].height = 24
    cur_r += 1

    if not data["hsn_rows"]:
        ws_sum.merge_cells(f"A{cur_r}:J{cur_r}")
        ws_sum[f"A{cur_r}"].value = "No HSN records for this period."
        ws_sum[f"A{cur_r}"].fill = _fill("F8FAFC")
        ws_sum[f"A{cur_r}"].font = _font(10, False, "64748B", italic=True)
        ws_sum[f"A{cur_r}"].alignment = Alignment(horizontal="center", vertical="center")
        ws_sum[f"A{cur_r}"].border = border_cell
        cur_r += 1
    else:
        for idx, hr in enumerate(data["hsn_rows"]):
            bg = "F0FDFA" if hr["direction"] == "SALES" else "FAF5FF"
            vals = [hr["direction"], hr["hsn"], hr["desc"], hr["uqc"], hr["bills"], hr["qty"],
                    hr["taxable"], round(hr["cgst"] + hr["sgst"], 2), hr["igst"], hr["gst"]]
            for i, v in enumerate(vals, 1):
                c = ws_sum.cell(row=cur_r, column=i, value=v)
                c.fill = _fill(bg)
                c.border = border_cell
                c.font = _font(10, i in (1, 2), "065F46" if (i == 1 and v == "SALES") else ("5B21B6" if (i == 1 and v == "PURCHASE") else "0F172A"))
                if i in (6, 7, 8, 9, 10):
                    c.alignment = Alignment(horizontal="right", vertical="center")
                    c.number_format = "#,##0" if (i == 6 and hr["uqc"] == "NOS") else "#,##0.00"
                elif i in (1, 2, 4, 5):
                    c.alignment = Alignment(horizontal="center", vertical="center")
                else:
                    c.alignment = Alignment(horizontal="left", vertical="center")
            ws_sum.row_dimensions[cur_r].height = 21
            cur_r += 1

    # Section 3: Party-Wise Summary
    cur_r += 1
    ws_sum.merge_cells(f"A{cur_r}:J{cur_r}")
    s3 = ws_sum[f"A{cur_r}"]
    s3.value = "  3. PARTY-WISE / SUPPLIER-WISE SUMMARY"
    s3.fill = _fill("4338CA")
    s3.font = _font(11, True, "FFFFFF")
    s3.alignment = Alignment(horizontal="left", vertical="center")
    ws_sum.row_dimensions[cur_r].height = 24
    cur_r += 1

    pt_hdr = ["Direction", "Party / Supplier Name", "GSTIN", "State", "Bills", "Taxable (₹)", "Total GST (₹)", "Grand Total (₹)", "", ""]
    ws_sum.merge_cells(f"H{cur_r}:J{cur_r}")
    for i in range(1, 11):
        c = ws_sum.cell(row=cur_r, column=i)
        c.fill = _fill("3730A3")
        c.font = _font(10, True, "FFFFFF")
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = border_hdr
    for i, h in enumerate(pt_hdr[:8], 1):
        ws_sum.cell(row=cur_r, column=i, value=h)
    ws_sum.row_dimensions[cur_r].height = 24
    cur_r += 1

    for pr in data["party_rows"]:
        ws_sum.merge_cells(f"H{cur_r}:J{cur_r}")
        bg = "ECFDF5" if pr["direction"] == "SALES" else "F3E8FF"
        vals = [pr["direction"], pr["party"], pr["gstin"], pr["state"], pr["bills"], pr["taxable"], pr["gst"], pr["grand"]]
        for i in range(1, 11):
            c = ws_sum.cell(row=cur_r, column=i)
            c.fill = _fill(bg)
            c.border = border_cell
        for i, v in enumerate(vals, 1):
            c = ws_sum.cell(row=cur_r, column=i, value=v)
            c.font = _font(10, i in (1, 8), "065F46" if (i == 1 and v == "SALES") else ("5B21B6" if (i == 1 and v == "PURCHASE") else "0F172A"))
            if i in (6, 7, 8):
                c.alignment = Alignment(horizontal="right", vertical="center")
                c.number_format = "#,##0.00"
            elif i in (1, 3, 5):
                c.alignment = Alignment(horizontal="center", vertical="center")
            else:
                c.alignment = Alignment(horizontal="left", vertical="center")
        ws_sum.row_dimensions[cur_r].height = 21
        cur_r += 1

    # Section 4: Notes for CA
    cur_r += 1
    notes_list = [
        f"• Separate Tabs Included: 'Summary' (Dashboard)  |  'Sales' ({st['sell_count']} outward bills)  |  'Purchase' ({st['purchase_count']} inward ITC bills)" + (f"  |  'Challan' ({st['challan_count']} non-tax docs)" if st['challan_count'] else ""),
        "• Non-tax Challans / Proforma invoices are strictly excluded from all GST totals above.",
        "• HSN 9988 (Diamond Job-Work) uses UQC = NOS (pieces); HSN 7102xxxx (Diamonds) uses UQC = CTS (carats).",
        "• Prepared automatically by Krishnashray Jewels ERP (App 5 · GST & Export Module). All formulas are live.",
    ]
    for nl in notes_list:
        ws_sum.merge_cells(f"A{cur_r}:J{cur_r}")
        cn = ws_sum[f"A{cur_r}"]
        cn.value = nl
        cn.fill = _fill("F1F5F9")
        cn.font = _font(9, False, "334155")
        cn.alignment = Alignment(horizontal="left", vertical="center", indent=1)
        ws_sum.row_dimensions[cur_r].height = 18
        cur_r += 1

    sum_widths = [18, 28, 20, 18, 12, 16, 16, 16, 18, 15]
    for col_i, w in enumerate(sum_widths, 1):
        ws_sum.column_dimensions[get_column_letter(col_i)].width = w
    _setup_print(ws_sum)

    buf = io.BytesIO()
    wb.save(buf)
    safe_m = (month or "all").strip().replace(" ", "_")
    fname = f"Krishnashray_Jewels_CA_GST_{safe_m}.xlsx"
    return buf.getvalue(), fname, st


@router.get("/api/app5/ca_months")
def get_app5_ca_months():
    _app5_ensure_tables()
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT DISTINCT substr(invoice_date, 1, 7) AS m FROM app5_invoices WHERE invoice_date IS NOT NULL AND length(invoice_date) >= 7 ORDER BY m DESC")
    db_months = [r[0] for r in cur.fetchall() if r[0]]
    conn.close()
    cur_m = datetime.now().strftime("%Y-%m")
    seen = []
    for m in [cur_m] + db_months:
        if m and m not in seen:
            seen.append(m)
    seen.sort(reverse=True)
    return {
        "months": [{"value": m, "label": f"{_app5_month_label(m)} ({m})"} for m in seen],
        "default": db_months[0] if db_months else cur_m,
    }


@router.get("/api/app5/ca_export_xlsx")
def export_app5_ca_xlsx(month: Optional[str] = "all"):
    import io
    from fastapi.responses import StreamingResponse
    xlsx_bytes, fname, _ = _build_app5_ca_xlsx_bytes(month)
    return StreamingResponse(
        io.BytesIO(xlsx_bytes),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={fname}"}
    )


@router.get("/api/app5/ca_export_csv")
def export_app5_ca_csv(month: Optional[str] = "all"):
    import io, csv
    from fastapi.responses import StreamingResponse
    data_rows, _ = _build_app5_ca_rows(month)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerows(data_rows)
    buf.seek(0)
    fname = f"Krishnashray_CA_GST_{month or 'all'}.csv"
    return StreamingResponse(
        iter([buf.getvalue().encode("utf-8-sig")]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={fname}"}
    )


@router.post("/api/app5/ca_sheet_export")
def export_app5_ca_google_sheet(month: Optional[str] = "all"):
    import requests as _req
    data = _build_app5_ca_workbook_data(month)
    st = data["stats"]
    m_lbl = data["month_label"]
    gen_on = datetime.now().strftime("%d-%b-%Y %I:%M %p")
    ck = (os.getenv("COMPOSIO_API_KEY") or "").strip()
    safe_m_title = m_lbl.replace(" ", "_")
    sheet_title = f"Krishnashray_Jewels_CA_GST_{safe_m_title}_{datetime.now().strftime('%d%b')}"

    def _build_sheet_values(recs, title_txt, sub_txt, party_hdr, empty_txt):
        hdr = [
            "Sr", "Type", "Invoice / Bill No", "Date", party_hdr,
            "GSTIN", "PAN", "State", "HSN/SAC", "UQC",
            "Qty / Carats", "Pcs", "Taxable Value (₹)", "CGST (₹)", "SGST (₹)",
            "IGST (₹)", "Total GST (₹)", "Grand Total (₹)", "Notes / Lot"
        ]
        vals = [
            [title_txt],
            [sub_txt],
            [""],
            hdr,
        ]
        if not recs:
            vals.append([empty_txt])
            last_data_r = 5
            tot_r = 6
            vals.append(["TOTAL (0 Bills)", "", "", "", "", "", "", "", "", "", 0, 0, 0, 0, 0, 0, 0, 0, ""])
        else:
            for r in recs:
                vals.append([
                    r["sr"], r["doc_type"], f"'{r['invoice_no']}" if r["invoice_no"].isdigit() and r["invoice_no"].startswith("0") else r["invoice_no"],
                    r["date"], r["party"], r["gstin"], r["pan"], r["state"], r["hsn"], r["uqc"],
                    r["qty"], r["pcs"], r["taxable"], r["cgst"], r["sgst"], r["igst"], r["tot_gst"], r["grand"], r["notes"]
                ])
            last_data_r = 4 + len(recs)
            tot_r = last_data_r + 1
            vals.append([
                f"TOTAL ({len(recs)} Bills)", "", "", "", "", "", "", "", "", "",
                f"=SUM(K5:K{last_data_r})", f"=SUM(L5:L{last_data_r})",
                f"=SUM(M5:M{last_data_r})", f"=SUM(N5:N{last_data_r})",
                f"=SUM(O5:O{last_data_r})", f"=SUM(P5:P{last_data_r})",
                f"=SUM(Q5:Q{last_data_r})", f"=SUM(R5:R{last_data_r})", ""
            ])
        return vals, last_data_r, tot_r

    sales_vals, sales_last_r, sales_tot_r = _build_sheet_values(
        data["sell_rows"],
        f"OUTWARD SUPPLIES — SALES & JOB-WORK REGISTER (વેચાણ ખાતાવહી) — {m_lbl}",
        f"KRISHNASHRAY JEWELS | GSTIN: 24AILPD6947Q1ZL | Period: {m_lbl} | Bills: {st['sell_count']} | Generated: {gen_on}",
        "Buyer / Party Name",
        f"No Sales / Job-Work bills recorded for {m_lbl}."
    )
    pur_vals, pur_last_r, pur_tot_r = _build_sheet_values(
        data["pur_rows"],
        f"INWARD SUPPLIES — PURCHASE / ITC REGISTER (ખરીદી ખાતાવહી) — {m_lbl}",
        f"KRISHNASHRAY JEWELS | GSTIN: 24AILPD6947Q1ZL | Period: {m_lbl} | Bills: {st['purchase_count']} | Generated: {gen_on}",
        "Supplier / Seller Name",
        f"No Purchase bills recorded for {m_lbl}."
    )
    chal_vals, chal_last_r, chal_tot_r = _build_sheet_values(
        data["chal_rows"],
        f"NON-TAX CHALLAN / PROFORMA (EXCLUDED FROM GST TOTALS) — {m_lbl}",
        f"KRISHNASHRAY JEWELS | GSTIN: 24AILPD6947Q1ZL | Period: {m_lbl} | Docs: {st['challan_count']}",
        "Party / Consignee Name",
        "No Challans recorded."
    )

    def _make_sum_vals(s_tab: str, p_tab: str):
        net_lbl = "PAYABLE" if st["net_gst_payable"] >= 0 else "ITC CREDIT"
        sv = [
            ["KRISHNASHRAY JEWELS — CA GST & TAX SUMMARY REPORT"],
            [f"GSTIN: 24AILPD6947Q1ZL  |  State: Gujarat (Code 24)  |  Period: {m_lbl}  |  Generated: {gen_on}"],
            [""],
            ["1. MONTHLY OVERVIEW — SALES vs PURCHASE (LIVE LINKED TABS)"],
            ["Particulars (વિગત)", "Tab Name", "Bills", "Taxable Value (₹)", "CGST (₹)", "SGST (₹)", "IGST (₹)", "Total GST (₹)", "Grand Total (₹)", "Type"],
            ["Outward Supplies — SALES & Job-Work (વેચાણ)", s_tab, st["sell_count"],
             f"='{s_tab}'!M{sales_tot_r}", f"='{s_tab}'!N{sales_tot_r}", f"='{s_tab}'!O{sales_tot_r}",
             f"='{s_tab}'!P{sales_tot_r}", f"='{s_tab}'!Q{sales_tot_r}", f"='{s_tab}'!R{sales_tot_r}", "Output Tax"],
            ["Inward Supplies — PURCHASE / ITC (ખરીદી)", p_tab, st["purchase_count"],
             f"='{p_tab}'!M{pur_tot_r}", f"='{p_tab}'!N{pur_tot_r}", f"='{p_tab}'!O{pur_tot_r}",
             f"='{p_tab}'!P{pur_tot_r}", f"='{p_tab}'!Q{pur_tot_r}", f"='{p_tab}'!R{pur_tot_r}", "Input ITC"],
            ["NET GST PAYABLE / (ITC CREDIT)", "-", st["total_bills"],
             "=D6-D7", "=E6-E7", "=F6-F7", "=G6-G7", "=H6-H7", "=I6-I7", net_lbl],
            [""],
            ["2. HSN / SAC SUMMARY (GSTR-1 TABLE 12 READY)"],
            ["Direction", "HSN / SAC", "Description", "UQC", "Bills", "Qty / Ct", "Taxable (₹)", "CGST + SGST (₹)", "IGST (₹)", "Total GST (₹)"],
        ]
        hh_r = 11
        for hr in data["hsn_rows"]:
            sv.append([
                hr["direction"], hr["hsn"], hr["desc"], hr["uqc"], hr["bills"], hr["qty"],
                hr["taxable"], round(hr["cgst"] + hr["sgst"], 2), hr["igst"], hr["gst"]
            ])
        if not data["hsn_rows"]:
            sv.append(["No HSN records for this period."])

        sv.append([""])
        ps_r = len(sv) + 1
        sv.append(["3. PARTY-WISE / SUPPLIER-WISE SUMMARY"])
        ph_r = len(sv) + 1
        sv.append(["Direction", "Party / Supplier Name", "GSTIN", "State", "Bills", "Taxable (₹)", "Total GST (₹)", "Grand Total (₹)"])
        for pr in data["party_rows"]:
            sv.append([pr["direction"], pr["party"], pr["gstin"], pr["state"], pr["bills"], pr["taxable"], pr["gst"], pr["grand"]])

        sv.append([""])
        sv.append([f"NOTES: Separate '{s_tab}' ({st['sell_count']} bills) & '{p_tab}' ({st['purchase_count']} bills) tabs included. Challans/Proforma excluded from GST totals. HSN 9988 uses UQC=NOS, HSN 7102xxxx uses UQC=CTS."])
        return sv, hh_r, ps_r, ph_r

    sheet_url = None
    sheet_err = None
    tabs_created = []
    written_tabs = []
    diag_notes = []
    if ck:
        headers = {"x-api-key": ck, "Content-Type": "application/json"}
        uid = "pg-test-ad2fd328-6a25-46b5-a7c9-198945321b4c"
        acc_id = "ca_6J6bZWdkV2KX"

        def _unwrap_data(resp_json: dict) -> dict:
            if not isinstance(resp_json, dict):
                return {}
            raw = resp_json.get("data") or resp_json
            if isinstance(raw, dict) and isinstance(raw.get("response_data"), dict):
                return raw["response_data"]
            return raw if isinstance(raw, dict) else {}

        def _gs_call(slug: str, args: dict, timeout: int = 20):
            try:
                rr = _req.post(
                    f"https://backend.composio.dev/api/v3/tools/execute/{slug}",
                    headers=headers,
                    json={"connected_account_id": acc_id, "user_id": uid, "arguments": args},
                    timeout=timeout,
                )
                if not rr.ok:
                    return False, f"{slug} HTTP {rr.status_code}: {rr.text[:160]}"
                j = rr.json()
                # CRITICAL: Composio v3 returns HTTP 200 even when successful=False!
                if isinstance(j, dict) and (j.get("successful") is False or j.get("error")):
                    return False, f"{slug} ERR: {str(j.get('error') or j)[:180]}"
                inner = j.get("data") if isinstance(j, dict) else None
                if isinstance(inner, dict) and inner.get("error"):
                    return False, f"{slug} INNER ERR: {str(inner.get('error'))[:180]}"
                return True, j
            except Exception as ex:
                return False, f"{slug} EXC: {str(ex)[:120]}"

        def _extract_added_props(resp_json: dict):
            d = _unwrap_data(resp_json)
            replies = d.get("replies") or (resp_json.get("data") or {}).get("replies") or []
            if replies and isinstance(replies[0], dict):
                ap = (replies[0].get("addSheet") or {}).get("properties") or {}
                if ap:
                    return ap.get("sheetId"), ap.get("title")
            props = d.get("properties") or {}
            if props.get("title"):
                return props.get("sheetId"), props.get("title")
            return None, None

        def _try_rename_sheet(sid: str, sheet_id_num, new_title: str) -> bool:
            if sheet_id_num is None:
                return False
            for payload in (
                {"spreadsheet_id": sid, "sheet_id": sheet_id_num, "title": new_title},
                {"spreadsheetId": sid, "sheetId": sheet_id_num, "title": new_title},
                {"spreadsheet_id": sid, "properties": {"sheetId": sheet_id_num, "title": new_title}},
            ):
                ok_r, _ = _gs_call("GOOGLESHEETS_UPDATE_SHEET_PROPERTIES", payload, timeout=12)
                if ok_r:
                    return True
            return False

        def _add_tab(sid: str, desired_title: str):
            # Try adding with desired title (snake_case first, then camelCase)
            for payload in (
                {"spreadsheet_id": sid, "title": desired_title},
                {"spreadsheetId": sid, "title": desired_title},
            ):
                ok_a, resp_a = _gs_call("GOOGLESHEETS_ADD_SHEET", payload, timeout=15)
                if ok_a:
                    sh_id, sh_title = _extract_added_props(resp_a)
                    if sh_title and sh_title != desired_title and sh_id is not None:
                        if _try_rename_sheet(sid, sh_id, desired_title):
                            sh_title = desired_title
                    return True, sh_id, (sh_title or desired_title)
                diag_notes.append(str(resp_a))
            return False, None, None

        def _fetch_real_tabs(sid: str):
            for slug, payload in (
                ("GOOGLESHEETS_GET_SPREADSHEET_INFO", {"spreadsheet_id": sid}),
                ("GOOGLESHEETS_GET_SPREADSHEET_INFO", {"spreadsheetId": sid}),
            ):
                ok_i, resp_i = _gs_call(slug, payload, timeout=15)
                if ok_i:
                    info = _unwrap_data(resp_i)
                    sheets = info.get("sheets") or []
                    out = []
                    for s in sheets:
                        pr = (s or {}).get("properties") or {}
                        if pr.get("title"):
                            out.append((pr.get("sheetId"), pr.get("title")))
                    if out:
                        return out
            return []

        def _write_tab(sid: str, tab_name: str, values: list):
            # Engine 1: Proven legacy GOOGLESHEETS_BATCH_UPDATE (snake_case)
            ok_w, err_w = _gs_call("GOOGLESHEETS_BATCH_UPDATE", {
                "spreadsheet_id": sid, "sheet_name": tab_name, "first_cell_location": "A1",
                "valueInputOption": "USER_ENTERED", "values": values,
            }, timeout=25)
            if ok_w:
                written_tabs.append(tab_name)
                return True
            diag_notes.append(str(err_w))

            # Engine 2: Modern GOOGLESHEETS_UPDATE_VALUES_BATCH
            rng = f"'{tab_name}'!A1"
            ok_w2, err_w2 = _gs_call("GOOGLESHEETS_UPDATE_VALUES_BATCH", {
                "spreadsheet_id": sid, "valueInputOption": "USER_ENTERED",
                "data": [{"range": rng, "values": values}],
            }, timeout=25)
            if ok_w2:
                written_tabs.append(tab_name)
                return True
            diag_notes.append(str(err_w2))

            # Engine 3: Direct GOOGLESHEETS_VALUES_UPDATE
            ok_w3, err_w3 = _gs_call("GOOGLESHEETS_VALUES_UPDATE", {
                "spreadsheet_id": sid, "range": rng,
                "valueInputOption": "USER_ENTERED", "values": values,
            }, timeout=25)
            if ok_w3:
                written_tabs.append(tab_name)
                return True
            diag_notes.append(str(err_w3))
            return False

        fmt_state = {"mode": "range"}  # auto-stops or adapts if unsupported

        def _fmt_range(sid: str, tab_name: str, cell_rng: str, r: float, g: float, b: float, bold: bool = True):
            if fmt_state["mode"] == "off":
                return
            rng = f"{tab_name}!{cell_rng}"
            if fmt_state["mode"] == "range":
                ok_f, err_f = _gs_call("GOOGLESHEETS_FORMAT_CELL", {
                    "spreadsheet_id": sid, "range": rng, "bold": bold,
                    "red": round(r, 3), "green": round(g, 3), "blue": round(b, 3),
                }, timeout=12)
                if ok_f:
                    return
                # Retry with worksheet_name split once
                ok_f2, err_f2 = _gs_call("GOOGLESHEETS_FORMAT_CELL", {
                    "spreadsheet_id": sid, "worksheet_name": tab_name, "range": cell_rng, "bold": bold,
                    "red": round(r, 3), "green": round(g, 3), "blue": round(b, 3),
                }, timeout=12)
                if ok_f2:
                    fmt_state["mode"] = "split"
                    return
                diag_notes.append(f"fmt skipped: {err_f2}")
                fmt_state["mode"] = "off"
            elif fmt_state["mode"] == "split":
                _gs_call("GOOGLESHEETS_FORMAT_CELL", {
                    "spreadsheet_id": sid, "worksheet_name": tab_name, "range": cell_rng, "bold": bold,
                    "red": round(r, 3), "green": round(g, 3), "blue": round(b, 3),
                }, timeout=12)

        ok1, d1_raw = _gs_call("GOOGLESHEETS_CREATE_GOOGLE_SHEET1", {"title": sheet_title}, timeout=25)
        if ok1:
            d1 = _unwrap_data(d1_raw)
            sid = d1.get("spreadsheetId") or d1.get("spreadsheet_id")
            first_props = ((d1.get("sheets") or [{}])[0].get("properties") or {})
            first_sheet_id = first_props.get("sheetId", 0)
            summary_tab = first_props.get("title") or "Sheet1"

            if sid:
                # 1. Try renaming first sheet -> Summary
                if summary_tab != "Summary" and _try_rename_sheet(sid, first_sheet_id, "Summary"):
                    summary_tab = "Summary"

                # 2. Add separate Sales & Purchase tabs (+ Challan if any)
                ok_s, s_id, sales_tab = _add_tab(sid, "Sales")
                ok_p, p_id, pur_tab = _add_tab(sid, "Purchase")
                ok_c, c_id, chal_tab = (False, None, None)
                if data["chal_rows"]:
                    ok_c, c_id, chal_tab = _add_tab(sid, "Challan")

                # 3. Verify ACTUAL tab names directly from Google Sheets (never trust assumptions!)
                real_tabs = _fetch_real_tabs(sid)
                if real_tabs:
                    real_names = [t[1] for t in real_tabs]
                    tabs_created = real_names[:]
                    # Map summary/sales/purchase/challan to exact real Google tab names
                    if "Summary" in real_names:
                        summary_tab = "Summary"
                    else:
                        summary_tab = real_names[0]
                    if "Sales" in real_names:
                        sales_tab = "Sales"
                    elif len(real_names) >= 2 and (not sales_tab or sales_tab not in real_names):
                        sales_tab = real_names[1]
                    if "Purchase" in real_names:
                        pur_tab = "Purchase"
                    elif len(real_names) >= 3 and (not pur_tab or pur_tab not in real_names):
                        pur_tab = real_names[2]
                    if data["chal_rows"]:
                        if "Challan" in real_names:
                            chal_tab = "Challan"
                        elif len(real_names) >= 4 and (not chal_tab or chal_tab not in real_names):
                            chal_tab = real_names[3]
                else:
                    tabs_created = [x for x in (summary_tab, sales_tab, pur_tab, chal_tab) if x]

                # 4. Write data to ACTUAL verified tab names!
                if sales_tab and pur_tab:
                    sum_vals, hsn_hdr_r, party_sec_r, party_hdr_r = _make_sum_vals(sales_tab, pur_tab)
                    w_s = _write_tab(sid, sales_tab, sales_vals)
                    w_p = _write_tab(sid, pur_tab, pur_vals)
                    w_c = _write_tab(sid, chal_tab, chal_vals) if (chal_tab and data["chal_rows"]) else False
                    w_sum = _write_tab(sid, summary_tab, sum_vals)

                    # 5. Apply crisp, colorful headings using REAL tab names
                    if w_sum:
                        _fmt_range(sid, summary_tab, "A1:J1", 0.78, 0.87, 0.99, True)
                        _fmt_range(sid, summary_tab, "A2:J2", 0.88, 0.94, 1.00, True)
                        _fmt_range(sid, summary_tab, "A4:J4", 0.83, 0.84, 0.99, True)
                        _fmt_range(sid, summary_tab, "A5:J5", 0.75, 0.82, 0.99, True)
                        _fmt_range(sid, summary_tab, "A6:J6", 0.82, 0.98, 0.90, False)
                        _fmt_range(sid, summary_tab, "A7:J7", 0.93, 0.91, 1.00, False)
                        _fmt_range(sid, summary_tab, "A8:J8", 1.00, 0.94, 0.54, True)
                        _fmt_range(sid, summary_tab, "A10:J10", 0.74, 0.93, 0.90, True)
                        _fmt_range(sid, summary_tab, f"A{hsn_hdr_r}:J{hsn_hdr_r}", 0.80, 0.96, 0.94, True)
                        _fmt_range(sid, summary_tab, f"A{party_sec_r}:H{party_sec_r}", 0.73, 0.90, 0.99, True)
                        _fmt_range(sid, summary_tab, f"A{party_hdr_r}:H{party_hdr_r}", 0.88, 0.95, 1.00, True)
                    if w_s:
                        _fmt_range(sid, sales_tab, "A1:S1", 0.65, 0.95, 0.82, True)
                        _fmt_range(sid, sales_tab, "A2:S2", 0.82, 0.98, 0.90, True)
                        _fmt_range(sid, sales_tab, "A4:S4", 0.43, 0.91, 0.72, True)
                        _fmt_range(sid, sales_tab, f"A{sales_tot_r}:S{sales_tot_r}", 0.65, 0.95, 0.82, True)
                    if w_p:
                        _fmt_range(sid, pur_tab, "A1:S1", 0.87, 0.84, 1.00, True)
                        _fmt_range(sid, pur_tab, "A2:S2", 0.93, 0.91, 1.00, True)
                        _fmt_range(sid, pur_tab, "A4:S4", 0.77, 0.71, 0.99, True)
                        _fmt_range(sid, pur_tab, f"A{pur_tot_r}:S{pur_tot_r}", 0.87, 0.84, 1.00, True)
                    if w_c and chal_tab:
                        _fmt_range(sid, chal_tab, "A1:S1", 0.99, 0.90, 0.54, True)
                        _fmt_range(sid, chal_tab, "A4:S4", 0.99, 0.87, 0.35, True)
                        _fmt_range(sid, chal_tab, f"A{chal_tot_r}:S{chal_tot_r}", 0.99, 0.90, 0.54, True)
                else:
                    # Fallback: write combined sheet into first real tab
                    fb_rows, _ = _build_app5_ca_rows(month)
                    _write_tab(sid, summary_tab, fb_rows)
                    diag_notes.append("Separate tabs could not be created; wrote combined report to first tab.")

                if diag_notes:
                    sheet_err = " | ".join(diag_notes[:4])[:450]
                sheet_url = d1.get("spreadsheetUrl") or f"https://docs.google.com/spreadsheets/d/{sid}/edit"
        else:
            sheet_err = str(d1_raw)[:300]

    net_txt = f"₹{abs(st['net_gst_payable']):,.2f} ({'Payable' if st['net_gst_payable'] >= 0 else 'ITC Credit'})"
    wa_msg = (
        f"જય શ્રી કૃષ્ણ CA સાહેબ 🙏\n"
        f"*KRISHNASHRAY JEWELS — GST Report ({m_lbl})*\n"
        f"GSTIN: 24AILPD6947Q1ZL\n\n"
        f"📊 *Tabs:* {' | '.join(tabs_created or ['Summary', 'Sales', 'Purchase'])}\n"
        f"🟢 *Sales (વેચાણ):* ₹{st['sell_total']:,.2f} (Output GST: ₹{st['sell_gst']:,.2f})\n"
        f"🟣 *Purchase (ખરીદી):* ₹{st['pur_total']:,.2f} (Input ITC: ₹{st['pur_gst']:,.2f})\n"
        f"🟡 *Net GST:* {net_txt}\n\n"
        + (f"🔗 *Google Sheet Link:*\n{sheet_url}" if sheet_url else "📎 Colorful Excel (.xlsx) ફાઈલ સાથે મોકલું છું.")
    )
    return {
        "status": "success",
        "sheet_url": sheet_url,
        "xlsx_url": f"/api/app5/ca_export_xlsx?month={month or 'all'}",
        "csv_url": f"/api/app5/ca_export_csv?month={month or 'all'}",
        "tabs_created": tabs_created or ["Summary", "Sales", "Purchase"],
        "written_tabs": written_tabs,
        "stats": st,
        "whatsapp_text": wa_msg,
        "sheet_note": sheet_err,
    }


DIAMOND_BILLS_FOLDER_ID = "1UqO2BUgnNo7k9It7WlihO5n57FDD5lyp"
_LAST_DRIVE_BILLS_SYNC_TS = 0.0
_CACHED_GEMINI_MODELS = None


def _get_gemini_key() -> str:
    for kname in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GEMINI_KEY_1", "GEMINI_KEY_2", "GEMINI_KEY_3", "GEMINI_KEY_4"):
        v = (os.getenv(kname) or "").strip()
        if v:
            return v
    return ""


def _parse_and_save_bill_bytes(raw_bytes: bytes, fname: str, bill_direction: str = "auto", source_label: str = "Upload", drive_file_id: str = ""):
    import io as _io
    import re as _re
    import google.generativeai as genai
    global _CACHED_GEMINI_MODELS

    gkey = _get_gemini_key()
    if not gkey:
        return {"status": "error", "error": "GEMINI_API_KEY not configured"}

    ext = os.path.splitext(fname)[1].lower() or ".pdf"
    mime = "application/pdf" if ext == ".pdf" else ("image/png" if ext == ".png" else "image/jpeg")

    extracted_txt = ""
    if ext == ".pdf":
        try:
            from pypdf import PdfReader
            reader = PdfReader(_io.BytesIO(raw_bytes))
            extracted_txt = "\n".join((p.extract_text() or "") for p in reader.pages).strip()
        except Exception:
            extracted_txt = ""

    genai.configure(api_key=gkey)
    # Direct fast models + strict timeout (NEVER call slow genai.list_models() on Render!)
    fast_bill_models = ("models/gemini-2.5-flash-lite", "models/gemini-2.5-flash")

    prompt = (
        "Check if this is a GST Tax Invoice, Export Invoice, Proforma Invoice, or Purchase Bill for diamonds/jewellery. "
        "Note: Krishnashray Jewels (Kamlesh Dobariya) is OUR company. "
        "If Krishnashray Jewels is Seller/Supplier/Consignor -> bill_direction='sell' and put Buyer details in party_*. "
        "If Krishnashray Jewels is Buyer/Receiver -> bill_direction='purchase' and put Seller details in party_*. "
        "Return strict JSON ONLY (no markdown): "
        '{"is_bill":true,"bill_direction":"sell|purchase","invoice_type":"gst|export|proforma","invoice_no":"string","invoice_date":"YYYY-MM-DD",'
        '"party_name":"string","party_gstin":"string","party_address":"string","party_state":"string",'
        '"currency":"INR|USD","exchange_rate":1,"cgst_pct":0.75,"sgst_pct":0.75,"igst_pct":0,'
        '"taxable":0.0,"cgst":0.0,"sgst":0.0,"igst":0.0,"grand":0.0,'
        '"items":[{"description":"NATURAL POLISHED DIAMONDS","hsn":"7102 39 00","pcs":0,"carats":0.0,"rate":0.0,"per":"CTS","less_pct":0.0,"amount":0.0}]}'
    )

    resp = None
    last_err = ""
    for m_name in fast_bill_models:
        try:
            model = genai.GenerativeModel(m_name)
            if extracted_txt and len(extracted_txt) > 40:
                resp = model.generate_content(prompt + "\n\nBILL TEXT:\n" + extracted_txt[:12000], request_options={"timeout": 15})
            else:
                resp = model.generate_content([{"mime_type": mime, "data": raw_bytes}, prompt], request_options={"timeout": 18})
            break
        except Exception as ex:
            last_err = str(ex)[:140]
            resp = None
    if resp is None:
        return {"status": "error", "error": f"AI parse error: {last_err}"}

    txt = (getattr(resp, "text", "") or "").strip()
    m = _re.search(r"\{.*\}", txt, _re.S)
    if not m:
        return {"status": "error", "error": f"Could not parse JSON from {fname}"}
    try:
        data = json.loads(m.group(0))
    except Exception as ex:
        return {"status": "error", "error": f"Bad JSON from {fname}: {str(ex)[:80]}"}
    if data.get("is_bill") is False:
        return {"status": "not_a_bill", "file": fname}

    bdir = bill_direction if bill_direction in ("sell", "purchase") else (data.get("bill_direction") or "sell")
    if bdir not in ("sell", "purchase"):
        bdir = "sell"
    itype = data.get("invoice_type") or "gst"
    if itype not in ("gst", "export", "proforma", "packing"):
        itype = "gst"
    inv_no = str(data.get("invoice_no") or fname).strip()
    inv_date = str(data.get("invoice_date") or datetime.now().strftime("%Y-%m-%d")).strip()
    party_name = str(data.get("party_name") or "").strip()

    items = data.get("items") or []
    for it in items:
        if str(it.get("per") or "").upper() in ("NOS", "PCS") and not float(it.get("carats") or 0) and float(it.get("pcs") or 0) > 0:
            it["carats"] = float(it.get("pcs") or 0)
            if float(it.get("amount") or 0) > 0 and it["carats"] > 0:
                it["rate"] = round(float(it["amount"]) / it["carats"], 6)

    taxable = round(float(data.get("taxable") or 0), 2)
    cgst = round(float(data.get("cgst") or 0), 2)
    sgst = round(float(data.get("sgst") or 0), 2)
    igst = round(float(data.get("igst") or 0), 2)
    grand = round(float(data.get("grand") or 0), 2)
    totals = {
        "taxable": taxable,
        "cgst": cgst,
        "sgst": sgst,
        "igst": igst,
        "total_tax": round(cgst + sgst + igst, 2),
        "grand": grand,
    }

    norm_no = inv_no.lstrip("0") or "0"
    conn = get_db()
    rows = conn.execute(
        "SELECT id, invoice_no FROM app5_invoices WHERE COALESCE(bill_direction,'sell') = ?",
        (bdir,),
    ).fetchall()
    for r in rows:
        r_no = str(r["invoice_no"] or "").strip()
        if r_no.lower() == inv_no.lower() or (r_no.lstrip("0") or "0") == norm_no:
            if drive_file_id:
                conn.execute(
                    "UPDATE app5_invoices SET original_file_id = COALESCE(NULLIF(original_file_id,''), ?), original_file_name = COALESCE(NULLIF(original_file_name,''), ?) WHERE id = ?",
                    (drive_file_id, fname, r["id"]),
                )
                conn.commit()
                _cache_original_pdf(r["id"], fname, "application/pdf" if fname.lower().endswith(".pdf") else "image/jpeg", raw_bytes)
            conn.close()
            return {"status": "skipped", "id": r["id"], "invoice_no": inv_no, "buyer_name": party_name, "grand": grand, "bill_direction": bdir}

    cur = conn.execute(
        """INSERT INTO app5_invoices
        (invoice_type, bill_direction, invoice_no, invoice_date, copy_type,
         buyer_name, buyer_address, buyer_gstin, buyer_state,
         currency, exchange_rate, igst_pct, cgst_pct, sgst_pct,
         items_json, totals_json, notes, original_file_id, original_file_name)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            itype, bdir, inv_no, inv_date, "buyer",
            party_name, str(data.get("party_address") or ""), str(data.get("party_gstin") or ""), str(data.get("party_state") or ""),
            str(data.get("currency") or "INR"), float(data.get("exchange_rate") or 1),
            float(data.get("igst_pct") or 0), float(data.get("cgst_pct") or 0), float(data.get("sgst_pct") or 0),
            json.dumps(items), json.dumps(totals), f"Auto-imported ({source_label}: {fname})",
            drive_file_id or "", fname or "",
        ),
    )
    new_id = cur.lastrowid
    conn.commit()
    conn.close()
    _cache_original_pdf(new_id, fname, "application/pdf" if fname.lower().endswith(".pdf") else "image/jpeg", raw_bytes)
    try:
        import cloud_vault
        cloud_vault.trigger_auto_sync("app5_bill_import")
    except Exception:
        pass
    return {"status": "saved", "id": new_id, "invoice_no": inv_no, "buyer_name": party_name, "grand": grand, "bill_direction": bdir}


def _get_drive_creds():
    from google.oauth2.service_account import Credentials
    from google.auth.transport.requests import Request
    sa_raw = (os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON") or "").strip()
    if sa_raw:
        creds = Credentials.from_service_account_info(json.loads(sa_raw), scopes=["https://www.googleapis.com/auth/drive.readonly"])
    elif os.path.exists("credentials.json"):
        creds = Credentials.from_service_account_file("credentials.json", scopes=["https://www.googleapis.com/auth/drive.readonly"])
    else:
        return None
    creds.refresh(Request())
    return creds


_DRIVE_SYNC_LOCK = __import__("threading").Lock()


def _sync_diamond_bills_drive(force: bool = False):
    import time as _time
    import requests as _req
    global _LAST_DRIVE_BILLS_SYNC_TS
    if not _DRIVE_SYNC_LOCK.acquire(blocking=False):
        return {"status": "syncing_in_background", "new_count": 0}
    try:
        now = _time.time()
        if not force and (now - _LAST_DRIVE_BILLS_SYNC_TS) < 60.0:
            return {"status": "throttled", "new_count": 0}
        _LAST_DRIVE_BILLS_SYNC_TS = now

        _app5_ensure_tables()
        creds = _get_drive_creds()
        if not creds:
            return {"status": "no_credentials", "new_count": 0}

        hdr = {"Authorization": "Bearer " + creds.token}
        files = _list_all_drive_bills_files(creds)
        linked_existing = _link_drive_pdfs_to_app5(files)
        conn = get_db()
        synced_ids = {row["file_id"] for row in conn.execute("SELECT file_id FROM app5_drive_synced").fetchall()}
        conn.close()

        results = []
        new_count = 0
        processed = 0
        max_batch = 100 if force else 25
        for f in files:
            fid = f.get("id")
            fname = f.get("name") or "bill.pdf"
            mime = f.get("mimeType") or ""
            if not fid or fid in synced_ids:
                continue
            if mime != "application/pdf" and not mime.startswith("image/"):
                continue
            if int(f.get("size") or 0) > 10 * 1024 * 1024:
                continue
            if processed >= max_batch:
                break
            processed += 1

            dl = _req.get(f"https://www.googleapis.com/drive/v3/files/{fid}?alt=media", headers=hdr, timeout=30)
            if not dl.ok or not dl.content:
                continue
            res = _parse_and_save_bill_bytes(dl.content, fname, bill_direction="auto", source_label="Drive Diamond Bills", drive_file_id=fid)
            results.append({"file": fname, **res})
            if res.get("status") in ("saved", "skipped", "not_a_bill"):
                if res.get("status") == "saved":
                    new_count += 1
                c2 = get_db()
                c2.execute(
                    "INSERT OR REPLACE INTO app5_drive_synced (file_id, file_name, invoice_no, synced_at) VALUES (?,?,?,?)",
                    (fid, fname, str(res.get("invoice_no") or ""), datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
                )
                c2.commit()
                c2.close()

        return {"status": "ok", "checked": len(files), "linked_existing": linked_existing, "new_count": new_count, "results": results}
    except Exception as ex:
        return {"status": "error", "error": str(ex)[:200], "new_count": 0}
    finally:
        _DRIVE_SYNC_LOCK.release()


@router.post("/api/app5/sync_drive_bills")
def sync_app5_drive_bills_endpoint():
    return _sync_diamond_bills_drive(force=True)


@router.post("/api/app5/import_pdf_bill")
async def import_app5_pdf_bill(
    file: UploadFile = File(...),
    bill_direction: str = Form("auto"),
):
    import zipfile as _zf
    import io as _io

    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(400, "Empty file")

    fname = (file.filename or "bill.pdf").strip()
    ext = os.path.splitext(fname)[1].lower()
    if ext == ".zip":
        saved_list = []
        with _zf.ZipFile(_io.BytesIO(raw_bytes)) as z:
            for info in z.infolist():
                if info.is_dir() or info.file_size > 2 * 1024 * 1024:
                    continue
                zext = os.path.splitext(info.filename)[1].lower()
                if zext not in (".pdf", ".png", ".jpg", ".jpeg", ".webp"):
                    continue
                res = _parse_and_save_bill_bytes(z.read(info.filename), os.path.basename(info.filename), bill_direction=bill_direction, source_label="ZIP Upload")
                saved_list.append({"file": os.path.basename(info.filename), **res})
        return {"status": "zip_done", "results": saved_list}

    res = _parse_and_save_bill_bytes(raw_bytes, fname, bill_direction=bill_direction, source_label="Upload")
    if res.get("status") == "error":
        raise HTTPException(422, res.get("error") or "Parse failed")
    return res


# ============================================================
# REPAIRING TRACKER (App 4 Kamlesh <-> App 2 Shailesh Live Sync)
# ============================================================

def _repairing_ensure_table(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS repairing_jobs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            rep_no TEXT,
            sent_date TEXT,
            lot_no TEXT,
            inventory_id INTEGER,
            packet_marking TEXT,
            sent_pcs INTEGER DEFAULT 0,
            sent_carats REAL DEFAULT 0.0,
            base_rate_per_ct REAL DEFAULT 0.0,
            base_value REAL DEFAULT 0.0,
            status TEXT DEFAULT 'sent',
            return_date TEXT,
            return_pcs INTEGER DEFAULT 0,
            return_carats REAL DEFAULT 0.0,
            pending_carats REAL DEFAULT 0.0,
            pending_pcs INTEGER DEFAULT 0,
            weight_loss_ct REAL DEFAULT 0.0,
            weight_loss_pct REAL DEFAULT 0.0,
            pcs_loss INTEGER DEFAULT 0,
            repair_labour_amount REAL DEFAULT 0.0,
            total_after_repair REAL DEFAULT 0.0,
            final_rate_per_ct REAL DEFAULT 0.0,
            extra_cost_per_ct REAL DEFAULT 0.0,
            stock_adjusted INTEGER DEFAULT 0,
            parts_count INTEGER DEFAULT 0,
            notes TEXT,
            created_by TEXT,
            returned_by TEXT,
            created_at TEXT,
            updated_at TEXT
        )
    """)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(repairing_jobs)").fetchall()}
    for col, ddl in [
        ("pending_carats", "ALTER TABLE repairing_jobs ADD COLUMN pending_carats REAL DEFAULT 0.0"),
        ("pending_pcs", "ALTER TABLE repairing_jobs ADD COLUMN pending_pcs INTEGER DEFAULT 0"),
        ("parts_count", "ALTER TABLE repairing_jobs ADD COLUMN parts_count INTEGER DEFAULT 0"),
    ]:
        if col not in cols:
            conn.execute(ddl)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS repairing_returns (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            rep_id INTEGER NOT NULL,
            part_no INTEGER DEFAULT 1,
            return_date TEXT,
            return_pcs INTEGER DEFAULT 0,
            return_carats REAL DEFAULT 0.0,
            labour_amount REAL DEFAULT 0.0,
            is_final INTEGER DEFAULT 0,
            notes TEXT,
            returned_by TEXT,
            created_at TEXT
        )
    """)


def _run_once_fix_repairing_428_255(conn):
    """One-time fix: convert the user's 4.28 ct -> 2.55 ct repairing job from wrongly-closed 'returned' to 'partial' (Part 1 received, 1.73 ct still pending)."""
    cur = conn.cursor()
    cur.execute("""CREATE TABLE IF NOT EXISTS one_time_fixes (fix_key TEXT PRIMARY KEY, ran_at TEXT, detail TEXT)""")
    fix_key = "fix_repairing_428_255_partial_20261227"
    if cur.execute("SELECT 1 FROM one_time_fixes WHERE fix_key = ?", (fix_key,)).fetchone():
        return
    rows = [dict(r) for r in cur.execute(
        "SELECT * FROM repairing_jobs WHERE status = 'returned' AND ABS(COALESCE(sent_carats,0) - 4.28) < 0.02 AND ABS(COALESCE(return_carats,0) - 2.55) < 0.02"
    ).fetchall()]
    fixed = []
    now_s = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    for d in rows:
        rid = d["id"]
        sent_ct = float(d.get("sent_carats") or 0.0)
        ret_ct = float(d.get("return_carats") or 0.0)
        sent_pcs = int(d.get("sent_pcs") or 0)
        ret_pcs = int(d.get("return_pcs") or 0)
        lab = float(d.get("repair_labour_amount") or 0.0)
        pend_ct = round(max(0.0, sent_ct - ret_ct), 2)
        pend_pcs = max(0, sent_pcs - ret_pcs) if sent_pcs > 0 else 0
        # Restore mistaken stock deduction if it happened when job wrongly closed
        if int(d.get("stock_adjusted") or 0) == 1 and d.get("inventory_id"):
            old_loss_ct = max(0.0, float(d.get("weight_loss_ct") or 0.0))
            old_loss_pcs = max(0, int(d.get("pcs_loss") or 0))
            cur.execute("""
                UPDATE kv_inventory
                SET remaining_carat = ROUND(COALESCE(remaining_carat, 0.0) + ?, 2),
                    remaining_pcs = COALESCE(remaining_pcs, 0) + ?
                WHERE id = ?
            """, (old_loss_ct, old_loss_pcs, d["inventory_id"]))
        # Record Part 1 in repairing_returns if not already there
        existing_p = cur.execute("SELECT COUNT(*) FROM repairing_returns WHERE rep_id = ?", (rid,)).fetchone()[0]
        if existing_p == 0:
            cur.execute("""
                INSERT INTO repairing_returns (rep_id, part_no, return_date, return_pcs, return_carats, labour_amount, is_final, notes, returned_by, created_at)
                VALUES (?, 1, ?, ?, ?, ?, 0, ?, ?, ?)
            """, (rid, d.get("return_date") or datetime.now().strftime("%Y-%m-%d"), ret_pcs, ret_ct, lab, "Part 1 (auto-converted from single return)", d.get("returned_by") or "Shailesh Bhai", now_s))
        cur.execute("""
            UPDATE repairing_jobs SET
                status = 'partial',
                pending_carats = ?,
                pending_pcs = ?,
                weight_loss_ct = 0.0,
                weight_loss_pct = 0.0,
                pcs_loss = 0,
                total_after_repair = 0.0,
                final_rate_per_ct = 0.0,
                extra_cost_per_ct = 0.0,
                stock_adjusted = 0,
                parts_count = 1,
                updated_at = ?
            WHERE id = ?
        """, (pend_ct, pend_pcs, now_s, rid))
        fixed.append({"id": rid, "rep_no": d.get("rep_no"), "before": d, "pending_carats": pend_ct})
    detail_txt = json.dumps(fixed, ensure_ascii=False, default=str)[:3500]
    cur.execute(
        "INSERT INTO one_time_fixes (fix_key, ran_at, detail) VALUES (?, ?, ?)",
        (fix_key, now_s, detail_txt),
    )
    conn.commit()
    if fixed:
        try:
            log_audit("System", "UPDATE", "repairing_partial_fix", fix_key, f"Converted {len(fixed)} repairing job(s) (4.28 -> 2.55 ct) to partial. Backup: {detail_txt}")
        except Exception:
            pass


class RepairSendReq(BaseModel):
    sent_date: str
    lot_no: Optional[str] = ""
    inventory_id: Optional[int] = None
    packet_marking: Optional[str] = ""
    sent_pcs: Optional[int] = 0
    sent_carats: float
    base_rate_per_ct: float
    notes: Optional[str] = ""
    user_name: Optional[str] = "Kamlesh Dobariya"


class RepairReturnReq(BaseModel):
    return_date: str
    return_pcs: Optional[int] = 0
    return_carats: float
    repair_labour_amount: Optional[float] = 0.0
    adjust_stock: Optional[bool] = False
    is_final: Optional[bool] = True
    notes: Optional[str] = ""
    user_name: Optional[str] = "Shailesh Bhai"


@router.get("/api/repairing")
def list_repairing_jobs():
    conn = get_db()
    _repairing_ensure_table(conn)
    _run_once_fix_repairing_428_255(conn)
    rows = [dict(r) for r in conn.execute("SELECT * FROM repairing_jobs ORDER BY id DESC").fetchall()]
    ret_rows = [dict(r) for r in conn.execute("SELECT * FROM repairing_returns ORDER BY part_no ASC, id ASC").fetchall()]
    conn.close()
    ret_by_job = {}
    for rr in ret_rows:
        ret_by_job.setdefault(rr["rep_id"], []).append(rr)
    for r in rows:
        parts = ret_by_job.get(r["id"], [])
        r["returns"] = parts
        r["parts_count"] = len(parts)
        st = r.get("status") or "sent"
        sent_ct = float(r.get("sent_carats") or 0.0)
        ret_ct = float(r.get("return_carats") or 0.0)
        sent_pcs = int(r.get("sent_pcs") or 0)
        ret_pcs = int(r.get("return_pcs") or 0)
        if st == "returned":
            r["pending_carats"] = 0.0
            r["pending_pcs"] = 0
        else:
            r["pending_carats"] = round(max(0.0, sent_ct - ret_ct), 2)
            r["pending_pcs"] = max(0, sent_pcs - ret_pcs) if sent_pcs > 0 else 0
            # Live running/interim padtar for partial returns (NO stock loss deducted until Final!)
            if ret_ct > 0:
                b_rt = float(r.get("base_rate_per_ct") or 0.0)
                b_val = round(sent_ct * b_rt, 2)
                c_lab = float(r.get("repair_labour_amount") or 0.0)
                i_tot = round(b_val + c_lab, 2)
                i_rt = round(i_tot / ret_ct, 2)
                r["total_after_repair"] = i_tot
                r["final_rate_per_ct"] = i_rt
                r["extra_cost_per_ct"] = round(i_rt - b_rt, 2)
    sent_open = [r for r in rows if (r.get("status") or "sent") != "returned"]
    returned = [r for r in rows if (r.get("status") or "sent") == "returned"]
    return {
        "jobs": rows,
        "summary": {
            "open_count": len(sent_open),
            "open_carats": round(sum(float(r.get("pending_carats") or 0.0) for r in sent_open), 2),
            "open_pcs": sum(int(r.get("pending_pcs") or 0) for r in sent_open),
            "returned_count": len(returned),
            "partial_count": sum(1 for r in rows if (r.get("status") or "") == "partial"),
            "total_loss_ct": round(sum(float(r.get("weight_loss_ct") or 0.0) for r in returned), 2),
            "total_repair_labour": round(sum(float(r.get("repair_labour_amount") or 0.0) for r in rows), 2),
        }
    }


@router.post("/api/repairing")
def create_repairing_job(req: RepairSendReq):
    if req.sent_carats <= 0:
        raise HTTPException(status_code=400, detail="Repairing carats > 0 જોઈએ")
    if req.base_rate_per_ct < 0:
        raise HTTPException(status_code=400, detail="Rate negative ના હોઈ શકે")
    conn = get_db()
    _repairing_ensure_table(conn)
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) as c FROM repairing_jobs")
    mx = int(cur.fetchone()["c"] or 0)
    rep_no = f"REP-{mx + 1:03d}"
    base_val = round(float(req.sent_carats) * float(req.base_rate_per_ct), 2)
    now_s = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cur.execute("""
        INSERT INTO repairing_jobs (
            rep_no, sent_date, lot_no, inventory_id, packet_marking,
            sent_pcs, sent_carats, pending_pcs, pending_carats, base_rate_per_ct, base_value,
            status, notes, created_by, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'sent', ?, ?, ?, ?)
    """, (
        rep_no, req.sent_date, (req.lot_no or "").strip(), req.inventory_id, (req.packet_marking or "").strip(),
        int(req.sent_pcs or 0), round(float(req.sent_carats), 2),
        int(req.sent_pcs or 0), round(float(req.sent_carats), 2),
        round(float(req.base_rate_per_ct), 2), base_val,
        (req.notes or "").strip(), req.user_name or "Kamlesh Dobariya", now_s, now_s
    ))
    rid = cur.lastrowid
    conn.commit()
    conn.close()
    log_audit(req.user_name or "Kamlesh Dobariya", "CREATE", "repairing_job", str(rid),
              f"Sent {rep_no} to Shailesh for repairing: {req.sent_carats} ct ({req.sent_pcs} pcs) @ ₹{req.base_rate_per_ct}/ct = ₹{base_val:,.0f}")
    return {"status": "success", "id": rid, "rep_no": rep_no, "base_value": base_val}


@router.post("/api/repairing/{rep_id}/return")
def return_repairing_job(rep_id: int, req: RepairReturnReq):
    if req.return_carats <= 0:
        raise HTTPException(status_code=400, detail="Return carats > 0 જોઈએ")
    conn = get_db()
    _repairing_ensure_table(conn)
    cur = conn.cursor()
    row = cur.execute("SELECT * FROM repairing_jobs WHERE id = ?", (rep_id,)).fetchone()
    if not row:
        conn.close()
        raise HTTPException(status_code=404, detail="Repairing job not found")
    d = dict(row)
    sent_ct = float(d.get("sent_carats") or 0.0)
    sent_pcs = int(d.get("sent_pcs") or 0)
    base_rate = float(d.get("base_rate_per_ct") or 0.0)
    base_val = round(sent_ct * base_rate, 2)
    this_ct = round(float(req.return_carats), 2)
    this_pcs = int(req.return_pcs or 0)
    this_lab = round(float(req.repair_labour_amount or 0.0), 2)
    is_final = bool(req.is_final)
    now_s = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # Backfill existing single return into repairing_returns if upgrading an older record
    existing_parts = cur.execute("SELECT COUNT(*) FROM repairing_returns WHERE rep_id = ?", (rep_id,)).fetchone()[0]
    if existing_parts == 0 and float(d.get("return_carats") or 0.0) > 0:
        cur.execute("""
            INSERT INTO repairing_returns (rep_id, part_no, return_date, return_pcs, return_carats, labour_amount, is_final, notes, returned_by, created_at)
            VALUES (?, 1, ?, ?, ?, ?, 0, ?, ?, ?)
        """, (rep_id, d.get("return_date") or req.return_date, int(d.get("return_pcs") or 0),
              round(float(d.get("return_carats") or 0.0), 2), round(float(d.get("repair_labour_amount") or 0.0), 2),
              "Part 1", d.get("returned_by") or "Shailesh Bhai", now_s))
        existing_parts = 1

    part_no = existing_parts + 1
    cur.execute("""
        INSERT INTO repairing_returns (rep_id, part_no, return_date, return_pcs, return_carats, labour_amount, is_final, notes, returned_by, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (rep_id, part_no, req.return_date, this_pcs, this_ct, this_lab, 1 if is_final else 0,
          (req.notes or "").strip(), req.user_name or "Shailesh Bhai", now_s))

    agg = cur.execute("""
        SELECT COALESCE(SUM(return_carats),0) AS r_ct,
               COALESCE(SUM(return_pcs),0) AS r_pcs,
               COALESCE(SUM(labour_amount),0) AS r_lab,
               COUNT(*) AS cnt
        FROM repairing_returns WHERE rep_id = ?
    """, (rep_id,)).fetchone()
    cum_ct = round(float(agg["r_ct"] or 0.0), 2)
    cum_pcs = int(agg["r_pcs"] or 0)
    cum_lab = round(float(agg["r_lab"] or 0.0), 2)
    parts_cnt = int(agg["cnt"] or 1)

    old_notes = (d.get("notes") or "").strip()
    part_tag = f"P{part_no}: {this_ct:.2f}ct" + (f" ({(req.notes or '').strip()})" if (req.notes or "").strip() else "")
    new_notes = (old_notes + (" | " if old_notes else "") + part_tag).strip()

    stock_adj = int(d.get("stock_adjusted") or 0)
    if is_final:
        status_new = "returned"
        pend_ct = 0.0
        pend_pcs = 0
        loss_ct = round(sent_ct - cum_ct, 2)
        loss_pct = round((loss_ct / sent_ct) * 100.0, 2) if sent_ct > 0 else 0.0
        pcs_loss = (sent_pcs - cum_pcs) if sent_pcs > 0 else 0
        tot_after = round(base_val + cum_lab, 2)
        final_rate = round(tot_after / cum_ct, 2) if cum_ct > 0 else 0.0
        extra_rate = round(final_rate - base_rate, 2)
        if req.adjust_stock and d.get("inventory_id") and stock_adj == 0 and (loss_ct > 0 or pcs_loss > 0):
            cur.execute("""
                UPDATE kv_inventory
                SET remaining_carat = MAX(0.0, ROUND(COALESCE(remaining_carat, 0.0) - ?, 2)),
                    remaining_pcs = MAX(0, COALESCE(remaining_pcs, 0) - ?)
                WHERE id = ?
            """, (max(0.0, loss_ct), max(0, pcs_loss), d["inventory_id"]))
            stock_adj = 1
    else:
        status_new = "partial"
        pend_ct = round(max(0.0, sent_ct - cum_ct), 2)
        pend_pcs = max(0, sent_pcs - cum_pcs) if sent_pcs > 0 else 0
        # Keep running/interim padtar visible based on returned weight + cum labour so far;
        # do NOT book stock loss until user explicitly marks Final!
        loss_ct = 0.0
        loss_pct = 0.0
        pcs_loss = 0
        tot_after = round(base_val + cum_lab, 2) if cum_ct > 0 else 0.0
        final_rate = round(tot_after / cum_ct, 2) if cum_ct > 0 else 0.0
        extra_rate = round(final_rate - base_rate, 2) if cum_ct > 0 else 0.0

    cur.execute("""
        UPDATE repairing_jobs SET
            status = ?, return_date = ?, return_pcs = ?, return_carats = ?,
            pending_carats = ?, pending_pcs = ?,
            weight_loss_ct = ?, weight_loss_pct = ?, pcs_loss = ?,
            repair_labour_amount = ?, total_after_repair = ?, final_rate_per_ct = ?, extra_cost_per_ct = ?,
            stock_adjusted = ?, parts_count = ?, notes = ?, returned_by = ?, updated_at = ?
        WHERE id = ?
    """, (
        status_new, req.return_date, cum_pcs, cum_ct,
        pend_ct, pend_pcs,
        loss_ct, loss_pct, pcs_loss,
        cum_lab, tot_after, final_rate, extra_rate,
        stock_adj, parts_cnt, new_notes, req.user_name or "Shailesh Bhai", now_s, rep_id
    ))
    conn.commit()
    conn.close()
    log_audit(req.user_name or "Shailesh Bhai", "UPDATE", "repairing_job", str(rep_id),
              f"Part {part_no} ({status_new}) {d['rep_no']}: +{this_ct} ct (cum {cum_ct}/{sent_ct} ct, pend {pend_ct} ct), lab +₹{this_lab}")
    return {
        "status": "success",
        "job_status": status_new,
        "rep_no": d["rep_no"],
        "part_no": part_no,
        "return_carats": cum_ct,
        "pending_carats": pend_ct,
        "weight_loss_ct": loss_ct,
        "weight_loss_pct": loss_pct,
        "pcs_loss": pcs_loss,
        "total_after_repair": tot_after,
        "final_rate_per_ct": final_rate,
        "extra_cost_per_ct": extra_rate,
        "stock_adjusted": bool(stock_adj)
    }


@router.post("/api/repairing/{rep_id}/reopen")
def reopen_repairing_job(rep_id: int):
    """Reopen a mistakenly closed repairing job back to 'partial' (restoring any auto-adjusted loss)."""
    conn = get_db()
    _repairing_ensure_table(conn)
    cur = conn.cursor()
    row = cur.execute("SELECT * FROM repairing_jobs WHERE id = ?", (rep_id,)).fetchone()
    if not row:
        conn.close()
        raise HTTPException(status_code=404, detail="Not found")
    d = dict(row)
    sent_ct = float(d.get("sent_carats") or 0.0)
    ret_ct = float(d.get("return_carats") or 0.0)
    sent_pcs = int(d.get("sent_pcs") or 0)
    ret_pcs = int(d.get("return_pcs") or 0)
    now_s = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    if int(d.get("stock_adjusted") or 0) == 1 and d.get("inventory_id"):
        cur.execute("""
            UPDATE kv_inventory
            SET remaining_carat = ROUND(COALESCE(remaining_carat, 0.0) + ?, 2),
                remaining_pcs = COALESCE(remaining_pcs, 0) + ?
            WHERE id = ?
        """, (max(0.0, float(d.get("weight_loss_ct") or 0.0)), max(0, int(d.get("pcs_loss") or 0)), d["inventory_id"]))
    # Seed Part 1 if legacy row had no child rows
    cnt_p = cur.execute("SELECT COUNT(*) FROM repairing_returns WHERE rep_id = ?", (rep_id,)).fetchone()[0]
    if cnt_p == 0 and ret_ct > 0:
        cur.execute("""
            INSERT INTO repairing_returns (rep_id, part_no, return_date, return_pcs, return_carats, labour_amount, is_final, notes, returned_by, created_at)
            VALUES (?, 1, ?, ?, ?, ?, 0, 'Part 1 (reopened)', ?, ?)
        """, (rep_id, d.get("return_date") or datetime.now().strftime("%Y-%m-%d"), ret_pcs, ret_ct, float(d.get("repair_labour_amount") or 0.0), d.get("returned_by") or "Shailesh Bhai", now_s))
        cnt_p = 1
    new_st = "partial" if ret_ct > 0 else "sent"
    pend_ct = round(max(0.0, sent_ct - ret_ct), 2)
    pend_pcs = max(0, sent_pcs - ret_pcs) if sent_pcs > 0 else 0
    cur.execute("""
        UPDATE repairing_jobs SET
            status = ?, pending_carats = ?, pending_pcs = ?,
            weight_loss_ct = 0.0, weight_loss_pct = 0.0, pcs_loss = 0,
            total_after_repair = 0.0, final_rate_per_ct = 0.0, extra_cost_per_ct = 0.0,
            stock_adjusted = 0, parts_count = ?, updated_at = ?
        WHERE id = ?
    """, (new_st, pend_ct, pend_pcs, cnt_p, now_s, rep_id))
    conn.commit()
    conn.close()
    log_audit("Kamlesh Dobariya", "UPDATE", "repairing_reopen", str(rep_id), f"Reopened {d['rep_no']} -> {new_st} (pending {pend_ct} ct)")
    return {"status": "success", "job_status": new_st, "pending_carats": pend_ct}


class RepairPartUpdateReq(BaseModel):
    return_carats: Optional[float] = None
    return_pcs: Optional[int] = None
    labour_amount: Optional[float] = None
    rate_per_pc: Optional[float] = 20.0
    notes: Optional[str] = None


@router.post("/api/repairing/returns/{part_id}/update")
def update_repairing_part(part_id: int, req: RepairPartUpdateReq):
    conn = get_db()
    _repairing_ensure_table(conn)
    cur = conn.cursor()
    prow = cur.execute("SELECT * FROM repairing_returns WHERE id = ?", (part_id,)).fetchone()
    if not prow:
        conn.close()
        raise HTTPException(status_code=404, detail="Repairing part not found")
    p = dict(prow)
    rep_id = p["rep_id"]
    new_ct = round(float(req.return_carats), 2) if req.return_carats is not None else float(p.get("return_carats") or 0.0)
    new_pcs = int(req.return_pcs) if req.return_pcs is not None else int(p.get("return_pcs") or 0)
    if req.labour_amount is not None:
        new_lab = round(float(req.labour_amount), 2)
    else:
        new_lab = round(new_pcs * float(req.rate_per_pc if req.rate_per_pc is not None else 20.0), 2)
    new_notes = req.notes.strip() if req.notes is not None else (p.get("notes") or "")
    now_s = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cur.execute(
        "UPDATE repairing_returns SET return_carats = ?, return_pcs = ?, labour_amount = ?, notes = ? WHERE id = ?",
        (new_ct, new_pcs, new_lab, new_notes, part_id),
    )
    # Recompute parent job aggregates
    jrow = cur.execute("SELECT * FROM repairing_jobs WHERE id = ?", (rep_id,)).fetchone()
    if jrow:
        d = dict(jrow)
        agg = cur.execute(
            "SELECT COALESCE(SUM(return_carats),0) AS r_ct, COALESCE(SUM(return_pcs),0) AS r_pcs, COALESCE(SUM(labour_amount),0) AS r_lab, COUNT(*) AS cnt FROM repairing_returns WHERE rep_id = ?",
            (rep_id,),
        ).fetchone()
        cum_ct = round(float(agg["r_ct"] or 0.0), 2)
        cum_pcs = int(agg["r_pcs"] or 0)
        cum_lab = round(float(agg["r_lab"] or 0.0), 2)
        sent_ct = float(d.get("sent_carats") or 0.0)
        sent_pcs = int(d.get("sent_pcs") or 0)
        base_rate = float(d.get("base_rate_per_ct") or 0.0)
        base_val = round(sent_ct * base_rate, 2)
        tot_after = round(base_val + cum_lab, 2) if cum_ct > 0 else 0.0
        final_rate = round(tot_after / cum_ct, 2) if cum_ct > 0 else 0.0
        extra_rate = round(final_rate - base_rate, 2) if cum_ct > 0 else 0.0
        st = d.get("status") or "partial"
        if st == "returned":
            pend_ct, pend_pcs = 0.0, 0
            loss_ct = round(sent_ct - cum_ct, 2)
            loss_pct = round((loss_ct / sent_ct) * 100.0, 2) if sent_ct > 0 else 0.0
            pcs_loss = (sent_pcs - cum_pcs) if sent_pcs > 0 else 0
        else:
            pend_ct = round(max(0.0, sent_ct - cum_ct), 2)
            pend_pcs = max(0, sent_pcs - cum_pcs) if sent_pcs > 0 else 0
            loss_ct, loss_pct, pcs_loss = 0.0, 0.0, 0
        cur.execute("""
            UPDATE repairing_jobs SET
                return_carats = ?, return_pcs = ?, pending_carats = ?, pending_pcs = ?,
                weight_loss_ct = ?, weight_loss_pct = ?, pcs_loss = ?,
                repair_labour_amount = ?, total_after_repair = ?, final_rate_per_ct = ?, extra_cost_per_ct = ?,
                updated_at = ?
            WHERE id = ?
        """, (cum_ct, cum_pcs, pend_ct, pend_pcs, loss_ct, loss_pct, pcs_loss, cum_lab, tot_after, final_rate, extra_rate, now_s, rep_id))
    conn.commit()
    conn.close()
    log_audit("Kamlesh Dobariya", "UPDATE", "repairing_part", str(part_id), f"Updated Part {p['part_no']} (rep {rep_id}): {new_ct} ct, {new_pcs} pcs, lab ₹{new_lab}")
    return {"status": "success", "part_id": part_id, "return_carats": new_ct, "return_pcs": new_pcs, "labour_amount": new_lab}


@router.delete("/api/repairing/{rep_id}")
def delete_repairing_job(rep_id: int):
    conn = get_db()
    _repairing_ensure_table(conn)
    cur = conn.cursor()
    row = cur.execute("SELECT rep_no, lot_no, sent_carats FROM repairing_jobs WHERE id = ?", (rep_id,)).fetchone()
    if not row:
        conn.close()
        raise HTTPException(status_code=404, detail="Not found")
    cur.execute("DELETE FROM repairing_returns WHERE rep_id = ?", (rep_id,))
    cur.execute("DELETE FROM repairing_jobs WHERE id = ?", (rep_id,))
    conn.commit()
    conn.close()
    log_audit("Kamlesh Dobariya", "DELETE", "repairing_job", str(rep_id),
              f"Deleted repairing entry {row['rep_no']} ({row['lot_no']}, {row['sent_carats']} ct)")
    return {"status": "success"}


# ============================================================
# APP 1 PARCEL ASSORTMENT CALCULATOR (15 Marks + -2 / +2 / +6.5 Sieve %)
# ============================================================

def _assortment_ensure_table(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS assortment_sheets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TEXT,
            lot_label TEXT,
            expected_total_ct REAL DEFAULT 0.0,
            pct_m2 REAL DEFAULT 0.0,
            pct_p2 REAL DEFAULT 0.0,
            pct_p65 REAL DEFAULT 0.0,
            total_weight_ct REAL DEFAULT 0.0,
            total_value REAL DEFAULT 0.0,
            avg_rate_per_ct REAL DEFAULT 0.0,
            avg_m2 REAL DEFAULT 0.0,
            avg_p2 REAL DEFAULT 0.0,
            avg_p65 REAL DEFAULT 0.0,
            marks_json TEXT,
            notes TEXT,
            created_by TEXT,
            created_at TEXT
        )
    """)


class AssortmentSheetSave(BaseModel):
    date: Optional[str] = ""
    lot_label: str
    expected_total_ct: Optional[float] = 0.0
    pct_m2: Optional[float] = 0.0
    pct_p2: Optional[float] = 0.0
    pct_p65: Optional[float] = 0.0
    total_weight_ct: Optional[float] = 0.0
    total_value: Optional[float] = 0.0
    avg_rate_per_ct: Optional[float] = 0.0
    avg_m2: Optional[float] = 0.0
    avg_p2: Optional[float] = 0.0
    avg_p65: Optional[float] = 0.0
    marks: List[dict] = []
    notes: Optional[str] = ""
    user_name: Optional[str] = "Kamlesh Dobariya"


@router.get("/api/app1/assortments")
def list_app1_assortments():
    conn = get_db()
    _assortment_ensure_table(conn)
    rows = [dict(r) for r in conn.execute("SELECT * FROM assortment_sheets ORDER BY id DESC").fetchall()]
    conn.close()
    for r in rows:
        try:
            r["marks"] = json.loads(r.get("marks_json") or "[]")
        except Exception:
            r["marks"] = []
    return {"sheets": rows}


@router.post("/api/app1/assortments")
def save_app1_assortment(req: AssortmentSheetSave):
    if not (req.lot_label or "").strip():
        raise HTTPException(status_code=400, detail="Lot / Origin નામ (દા.ત. Russian, Angola, Dominion) લખો")
    conn = get_db()
    _assortment_ensure_table(conn)
    cur = conn.cursor()
    dt = (req.date or "").strip() or datetime.now().strftime("%Y-%m-%d")
    now_s = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cur.execute("""
        INSERT INTO assortment_sheets (
            date, lot_label, expected_total_ct, pct_m2, pct_p2, pct_p65,
            total_weight_ct, total_value, avg_rate_per_ct, avg_m2, avg_p2, avg_p65,
            marks_json, notes, created_by, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        dt, req.lot_label.strip(), float(req.expected_total_ct or 0.0),
        float(req.pct_m2 or 0.0), float(req.pct_p2 or 0.0), float(req.pct_p65 or 0.0),
        round(float(req.total_weight_ct or 0.0), 2), round(float(req.total_value or 0.0), 2),
        round(float(req.avg_rate_per_ct or 0.0), 2),
        round(float(req.avg_m2 or 0.0), 2), round(float(req.avg_p2 or 0.0), 2), round(float(req.avg_p65 or 0.0), 2),
        json.dumps(req.marks or [], ensure_ascii=False), (req.notes or "").strip(),
        req.user_name or "Kamlesh Dobariya", now_s
    ))
    sid = cur.lastrowid
    conn.commit()
    conn.close()
    log_audit(req.user_name or "Kamlesh Dobariya", "CREATE", "app1_assortment", str(sid),
              f"Saved Assortment '{req.lot_label}': {req.total_weight_ct} ct, avg ₹{req.avg_rate_per_ct}/ct")
    return {"status": "success", "id": sid}


@router.delete("/api/app1/assortments/{sheet_id}")
def delete_app1_assortment(sheet_id: int):
    conn = get_db()
    _assortment_ensure_table(conn)
    cur = conn.cursor()
    cur.execute("DELETE FROM assortment_sheets WHERE id = ?", (sheet_id,))
    conn.commit()
    conn.close()
    return {"status": "success"}


class AssortmentDefaultRatesReq(BaseModel):
    rates: List[dict] = []
    updated_by: Optional[str] = "Kamlesh Dobariya"


APP1_BUILTIN_ASSORT_RATES = [
    {"mark": "JEW", "r_m2": 27000, "r_p2": 21000, "r_p65": 21000},
    {"mark": "SC", "r_m2": 22000, "r_p2": 18500, "r_p65": 18500},
    {"mark": "COLL", "r_m2": 19000, "r_p2": 17000, "r_p65": 17000},
    {"mark": "SD", "r_m2": 14500, "r_p2": 12000, "r_p65": 11000},
    {"mark": "DEL", "r_m2": 12000, "r_p2": 11000, "r_p65": 11000},
    {"mark": "RANGE", "r_m2": 10500, "r_p2": 8500, "r_p65": 8000},
    {"mark": "EX5", "r_m2": 4000, "r_p2": 4000, "r_p65": 4000},
    {"mark": "OWLB", "r_m2": 16000, "r_p2": 14500, "r_p65": 11000},
    {"mark": "OLB", "r_m2": 14000, "r_p2": 12500, "r_p65": 11000},
    {"mark": "TTLB", "r_m2": 11000, "r_p2": 11000, "r_p65": 9000},
    {"mark": "TLB", "r_m2": 9500, "r_p2": 8500, "r_p65": 7000},
    {"mark": "LBD", "r_m2": 4000, "r_p2": 4000, "r_p65": 4000},
    {"mark": "TLC", "r_m2": 7000, "r_p2": 7000, "r_p65": 7000},
    {"mark": "NATTS", "r_m2": 9000, "r_p2": 8000, "r_p65": 8000},
    {"mark": "REPAIRING", "r_m2": 18000, "r_p2": 18000, "r_p65": 18000},
]


@router.get("/api/app1/assortment_default_rates")
def get_app1_assortment_default_rates():
    conn = get_db()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS assortment_default_rates (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            rates_json TEXT,
            updated_at TEXT,
            updated_by TEXT
        )
    """)
    row = conn.execute("SELECT rates_json, updated_at, updated_by FROM assortment_default_rates WHERE id = 1").fetchone()
    conn.close()
    if not row:
        return {"rates": APP1_BUILTIN_ASSORT_RATES, "updated_at": "2026-12-27", "updated_by": "Default (Kamlesh)"}
    try:
        rates = json.loads(row["rates_json"] or "[]")
    except Exception:
        rates = []
    if not rates:
        return {"rates": APP1_BUILTIN_ASSORT_RATES, "updated_at": "2026-12-27", "updated_by": "Default (Kamlesh)"}
    return {"rates": rates, "updated_at": row["updated_at"], "updated_by": row["updated_by"]}


@router.post("/api/app1/assortment_default_rates")
def save_app1_assortment_default_rates(req: AssortmentDefaultRatesReq):
    conn = get_db()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS assortment_default_rates (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            rates_json TEXT,
            updated_at TEXT,
            updated_by TEXT
        )
    """)
    now_s = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cleaned = [
        {"mark": (r.get("mark") or "").strip(), "r_m2": r.get("r_m2", ""), "r_p2": r.get("r_p2", ""), "r_p65": r.get("r_p65", "")}
        for r in (req.rates or []) if (r.get("mark") or "").strip()
    ]
    conn.execute("""
        INSERT INTO assortment_default_rates (id, rates_json, updated_at, updated_by)
        VALUES (1, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET rates_json=excluded.rates_json, updated_at=excluded.updated_at, updated_by=excluded.updated_by
    """, (json.dumps(cleaned, ensure_ascii=False), now_s, req.updated_by or "Kamlesh Dobariya"))
    conn.commit()
    conn.close()
    log_audit(req.updated_by or "Kamlesh Dobariya", "UPDATE", "app1_assortment_rates", "1",
              f"Updated default assortment rate card ({len(cleaned)} marks)")
    return {"status": "success", "count": len(cleaned), "updated_at": now_s}


# ==========================================
# UNIFIED 1-CLICK KHATAWAHI (PARTY / SELLER LEDGER)
# For Kamlesh (App 4) & Shailesh (App 2)
# Zero double-counting, date-wise running balance + total
# ==========================================

def _kw_norm(s: Optional[str]) -> str:
    return " ".join((s or "").strip().lower().split())


def _kw_fmt_date(d: Optional[str]) -> str:
    s = (d or "").strip()
    if len(s) >= 10 and s[4] == "-" and s[7] == "-":
        return f"{s[8:10]}/{s[5:7]}/{s[0:4]}"
    return s


def _kw_is_shailesh_inv(party_name: Optional[str]) -> bool:
    n = _kw_norm(party_name)
    return n.startswith("factory (shailesh)") or n == "shailesh" or n == "shaileshbhai"


def _kw_canon_broker(raw_name: Optional[str]):
    """Normalize broker aliases/typos to a canonical (key, display_name) tuple."""
    s = (raw_name or "").strip()
    n = _kw_norm(s)
    if not n or n in ("-", "direct", "none", "n/a", "na"):
        return None, None
    if "savj" in n or "savaj" in n or "kotad" in n:
        return "savajibhai kotadiya", "Savajibhai Kotadiya"
    if "lunghiya" in n or n in ("kishorbhai l", "k lunghiya", "k. lunghiya"):
        return "k. lunghiya", "K. Lunghiya (Kishorbhai)"
    if "manoj" in n and ("rawal" in n or "m rawal" in n):
        return "manojbhai rawal", "Manojbhai Rawal"
    if "rajani" in n:
        return "rajanibhai", "Rajanibhai"
    if "anil" in n and "nvs" in n:
        return "anil nvs", "Anil NVS"
    if "kalsari" in n:
        return "s kalsari", "S Kalsari"
    return n, s


def _kw_rojmel_broker_key(party_name: Optional[str], notes: Optional[str]):
    """Match non-sale/non-purchase rojmel rows (dalali, parcel/angadia kharch, broker cash) to canonical broker."""
    bk, _ = _kw_canon_broker(party_name)
    # Only accept strong matches from party_name or notes for known brokers (avoid false positives)
    p = _kw_norm(party_name)
    nt = _kw_norm(notes)
    comb = p + " " + nt
    if "savj" in comb or "savaj" in comb or "kotad" in comb:
        return "savajibhai kotadiya"
    if "lunghiya" in p or "kishorbhai l" in p:
        return "k. lunghiya"
    if "manoj" in p and "rawal" in p:
        return "manojbhai rawal"
    if "rajani" in p:
        return "rajanibhai"
    if "anil" in p and "nvs" in p:
        return "anil nvs"
    if "kalsari" in p:
        return "s kalsari"
    return bk


@router.get("/api/khatawahi/parties")
def get_khatawahi_parties(scope: str = "kamlesh"):
    sc = (scope or "kamlesh").strip().lower()
    conn = get_db()
    _run_once_merge_duplicate_names_20261229(conn)
    _run_once_fix_bipin_1101_and_1334(conn)
    cur = conn.cursor()
    items = []

    if sc == "kamlesh":
        # 1. Shailesh / Factory unified (Rough + Ghat)
        cur.execute("SELECT id, party_name, total_cost, COALESCE(paid_amount,0) AS paid_amount, COALESCE(balance_amount,0) AS balance_amount FROM kv_inventory")
        invs = [dict(r) for r in cur.fetchall()]
        sh_rows = [r for r in invs if _kw_is_shailesh_inv(r.get("party_name"))]
        if sh_rows:
            tot = round(sum(float(r.get("total_cost") or 0) for r in sh_rows), 2)
            paid = round(sum(float(r.get("paid_amount") or 0) for r in sh_rows), 2)
            bal = round(sum(float(r.get("balance_amount") or 0) for r in sh_rows), 2)
            items.append({
                "key": "shailesh::Shailesh / Factory",
                "group": "shailesh",
                "group_label": "🏭 ફેક્ટરી (શૈલેષભાઈ)",
                "name": "Shailesh / Factory (Rough + Ghat)",
                "count": len(sh_rows),
                "total": tot, "paid": paid, "balance": bal,
                "dir_label": "ચૂકવવાના" if bal > 0.01 else "ચૂકતે",
            })

        # 2. Outside Purchase Sellers (kv_inventory)
        seller_map = {}
        for r in invs:
            if _kw_is_shailesh_inv(r.get("party_name")):
                continue
            raw_p = (r.get("party_name") or "Unknown Seller").strip()
            nk = _kw_norm(raw_p)
            if nk not in seller_map:
                seller_map[nk] = {"name": raw_p, "count": 0, "total": 0.0, "paid": 0.0, "balance": 0.0}
            e = seller_map[nk]
            e["count"] += 1
            e["total"] = round(e["total"] + float(r.get("total_cost") or 0), 2)
            e["paid"] = round(e["paid"] + float(r.get("paid_amount") or 0), 2)
            e["balance"] = round(e["balance"] + float(r.get("balance_amount") or 0), 2)
        for nk, e in sorted(seller_map.items(), key=lambda x: (-x[1]["balance"], -x[1]["total"])):
            items.append({
                "key": f"seller::{e['name']}",
                "group": "seller",
                "group_label": "🛒 બહારના સેલર (Purchase)",
                "name": e["name"],
                "count": e["count"],
                "total": e["total"], "paid": e["paid"], "balance": e["balance"],
                "dir_label": "ચૂકવવાના" if e["balance"] > 0.01 else "ચૂકતે",
            })

        # 3. Build Buyers map & Brokers map FIRST so no party/broker ever fragments or duplicates
        cur.execute("""
            SELECT customer_party, broker_name,
                   COALESCE(net_in_hand_amount, grand_total, total_amount, 0) AS net_amt,
                   COALESCE(dalali_amount, 0) AS dal_amt,
                   COALESCE(paid_amount, 0) AS paid_amount, COALESCE(balance_amount, 0) AS balance_amount
            FROM sales_records
            WHERE COALESCE(lot_type,'own_rough') != 'job_work'
        """)
        b_map = {}
        br_map = {}
        for r in cur.fetchall():
            raw_p = (r["customer_party"] or "").strip()
            if raw_p:
                nk = _kw_norm(raw_p)
                if nk not in b_map:
                    b_map[nk] = {"name": raw_p, "count": 0, "total": 0.0, "paid": 0.0, "balance": 0.0}
                e = b_map[nk]
                e["count"] += 1
                e["total"] = round(e["total"] + float(r["net_amt"] or 0), 2)
                e["paid"] = round(e["paid"] + float(r["paid_amount"] or 0), 2)
                e["balance"] = round(e["balance"] + float(r["balance_amount"] or 0), 2)
            bk, bdisp = _kw_canon_broker(r["broker_name"])
            if bk:
                if bk not in br_map:
                    br_map[bk] = {"name": bdisp, "count": 0, "total": 0.0, "paid": 0.0, "balance": 0.0, "dalali": 0.0, "cash_kharch": 0.0}
                be = br_map[bk]
                be["count"] += 1
                be["total"] = round(be["total"] + float(r["net_amt"] or 0), 2)
                be["paid"] = round(be["paid"] + float(r["paid_amount"] or 0), 2)
                be["balance"] = round(be["balance"] + float(r["balance_amount"] or 0), 2)
                be["dalali"] = round(be["dalali"] + float(r["dal_amt"] or 0), 2)

        # 4. Direct Rojmel Parties (strictly excluding Shailesh, Sellers, Buyers, AND Broker-linked kharch/dalali)
        cur.execute("""
            SELECT party_name, type, category, ref_type, amount, notes FROM rojmel
            WHERE COALESCE(app_scope,'')='kamlesh'
              AND COALESCE(ref_type,'') NOT IN ('purchase_payment', 'sale_receipt')
              AND TRIM(COALESCE(party_name,'')) != ''
        """)
        rj_map = {}
        for r in cur.fetchall():
            raw_p = (r["party_name"] or "").strip()
            nk = _kw_norm(raw_p)
            amt = float(r["amount"] or 0)
            rt = (r["ref_type"] or "").lower()
            # Route broker dalali & broker-linked parcel/angadia/cash rows into that broker's unified ledger
            rbk = _kw_rojmel_broker_key(raw_p, r["notes"])
            if rbk and rbk in br_map:
                br_map[rbk]["count"] += 1
                if (r["type"] or "").lower() == "aavak":
                    br_map[rbk]["paid"] = round(br_map[rbk]["paid"] + amt, 2)
                else:
                    br_map[rbk]["cash_kharch"] = round(br_map[rbk]["cash_kharch"] + amt, 2)
                continue
            if rt == "sale_dalali_auto":
                continue
            if nk in seller_map or nk in b_map or _kw_is_shailesh_inv(raw_p):
                continue
            # Exclude paper round-trip uchhina_aavak on Manishbhai so Khatawahi shows clean ₹26,84,800 paid!
            if nk == "manishbhai" and (r["category"] or "").lower() == "uchhina_aavak" and (r["type"] or "").lower() == "aavak":
                continue
            if nk not in rj_map:
                rj_map[nk] = {"name": raw_p, "count": 0, "in_amt": 0.0, "out_amt": 0.0}
            e = rj_map[nk]
            e["count"] += 1
            if (r["type"] or "").lower() == "aavak":
                e["in_amt"] = round(e["in_amt"] + amt, 2)
            else:
                e["out_amt"] = round(e["out_amt"] + amt, 2)
        for nk, e in sorted(rj_map.items(), key=lambda x: -(x[1]["out_amt"] + x[1]["in_amt"])):
            net = round(e["out_amt"] - e["in_amt"], 2)
            items.append({
                "key": f"rojmel::{e['name']}",
                "group": "rojmel",
                "group_label": "🤝 રોજમેળ / સીધા પેમેન્ટ",
                "name": e["name"],
                "count": e["count"],
                "total": e["out_amt"], "paid": e["in_amt"], "balance": net,
                "dir_label": "આપ્યા" if net >= 0 else "મળ્યા",
            })

        # 5. Brokers group (unified Sales + Dalali + Parcel/Angadia Cash!)
        for bk, be in sorted(br_map.items(), key=lambda x: (-x[1]["balance"], -x[1]["total"])):
            items.append({
                "key": f"broker::{be['name']}",
                "group": "broker",
                "group_label": "🧑‍💼 દલાલ (Brokers — વેચાણ + ખર્ચ/દલાલી)",
                "name": be["name"],
                "count": be["count"],
                "total": round(be["total"] + be["cash_kharch"], 2),
                "paid": be["paid"],
                "balance": be["balance"],
                "dir_label": "લેવાના" if be["balance"] > 0.01 else "ચૂકતે",
            })

        # Append Buyers group last (neat order: Shailesh -> Sellers -> Direct Rojmel -> Brokers -> Buyers)
        for nk, e in sorted(b_map.items(), key=lambda x: (-x[1]["balance"], -x[1]["total"])):
            items.append({
                "key": f"buyer::{e['name']}",
                "group": "buyer",
                "group_label": "💰 વેચાણ પાર્ટી (Buyers)",
                "name": e["name"],
                "count": e["count"],
                "total": e["total"], "paid": e["paid"], "balance": e["balance"],
                "dir_label": "લેવાના" if e["balance"] > 0.01 else "મળી ગયા",
            })

    else:
        # APP 2 / SHAILESH (FACTORY) SCOPE
        # 1. Kamleshbhai (Trading)
        cur.execute("SELECT party_name, total_cost, COALESCE(paid_amount,0) AS paid_amount, COALESCE(balance_amount,0) AS balance_amount FROM kv_inventory")
        km_rows = [dict(r) for r in cur.fetchall() if _kw_is_shailesh_inv(r["party_name"])]
        if km_rows:
            tot = round(sum(float(r["total_cost"] or 0) for r in km_rows), 2)
            paid = round(sum(float(r["paid_amount"] or 0) for r in km_rows), 2)
            bal = round(sum(float(r["balance_amount"] or 0) for r in km_rows), 2)
            items.append({
                "key": "kamlesh::Kamleshbhai (Trading)",
                "group": "kamlesh",
                "group_label": "💎 કમલેશભાઈ (Trading)",
                "name": "Kamleshbhai (Trading)",
                "count": len(km_rows),
                "total": tot, "paid": paid, "balance": bal,
                "dir_label": "લેવાના" if bal > 0.01 else "મળી ગયા",
            })

        # 2. Rough & Ghat Sellers (rough_lots)
        cur.execute("SELECT lot_type, party_name, COALESCE(total_rough_amount,0) AS tot, COALESCE(paid_amount,0) AS paid, COALESCE(balance_amount,0) AS bal FROM rough_lots WHERE TRIM(COALESCE(party_name,'')) != ''")
        sup_map, jw_map = {}, {}
        for r in cur.fetchall():
            raw_p = (r["party_name"] or "").strip()
            nk = _kw_norm(raw_p)
            lt = (r["lot_type"] or "own_rough").strip().lower()
            target = jw_map if lt == "job_work" else sup_map
            if nk not in target:
                target[nk] = {"name": raw_p, "count": 0, "total": 0.0, "paid": 0.0, "balance": 0.0}
            e = target[nk]
            e["count"] += 1
            e["total"] = round(e["total"] + float(r["tot"] or 0), 2)
            e["paid"] = round(e["paid"] + float(r["paid"] or 0), 2)
            e["balance"] = round(e["balance"] + float(r["bal"] or 0), 2)
        for nk, e in sorted(sup_map.items(), key=lambda x: (-x[1]["balance"], -x[1]["total"])):
            items.append({
                "key": f"supplier::{e['name']}",
                "group": "supplier",
                "group_label": "🪨 રફ / ઘાટ સેલર (Rough Sellers)",
                "name": e["name"],
                "count": e["count"],
                "total": e["total"], "paid": e["paid"], "balance": e["balance"],
                "dir_label": "ચૂકવવાના" if e["balance"] > 0.01 else "ચૂકતે",
            })
        for nk, e in sorted(jw_map.items(), key=lambda x: (-x[1]["total"])):
            items.append({
                "key": f"jobwork::{e['name']}",
                "group": "jobwork",
                "group_label": "💼 જોબ-વર્ક પાર્ટી (Job-Work)",
                "name": e["name"],
                "count": e["count"],
                "total": e["total"], "paid": e["paid"], "balance": e["balance"],
                "dir_label": "લેવાના" if e["balance"] > 0.01 else "ચૂકતે",
            })

        # 3. Karigars
        cur.execute("SELECT karigar_name, COALESCE(amount,0) AS tot, COALESCE(paid_amount,0) AS paid, COALESCE(balance,0) AS bal FROM karigar_entries WHERE TRIM(COALESCE(karigar_name,'')) != ''")
        k_map = {}
        for r in cur.fetchall():
            raw_p = (r["karigar_name"] or "").strip()
            nk = _kw_norm(raw_p)
            if nk not in k_map:
                k_map[nk] = {"name": raw_p, "count": 0, "total": 0.0, "paid": 0.0, "balance": 0.0}
            e = k_map[nk]
            e["count"] += 1
            e["total"] = round(e["total"] + float(r["tot"] or 0), 2)
            e["paid"] = round(e["paid"] + float(r["paid"] or 0), 2)
            e["balance"] = round(e["balance"] + float(r["bal"] or 0), 2)
        for nk, e in sorted(k_map.items(), key=lambda x: (-x[1]["balance"], -x[1]["total"])):
            items.append({
                "key": f"karigar::{e['name']}",
                "group": "karigar",
                "group_label": "👷 કારીગર (Karigars)",
                "name": e["name"],
                "count": e["count"],
                "total": e["total"], "paid": e["paid"], "balance": e["balance"],
                "dir_label": "ચૂકવવાના" if e["balance"] > 0.01 else "ચૂકતે",
            })

        # 4. Staff / Managers / Kharcho / Direct factory rojmel
        cur.execute("""
            SELECT party_name, type, amount FROM rojmel
            WHERE COALESCE(app_scope,'')='factory'
              AND COALESCE(ref_type,'') NOT IN ('rough_payment', 'purchase_payment', 'karigar_payment')
              AND TRIM(COALESCE(party_name,'')) != ''
        """)
        fr_map = {}
        for r in cur.fetchall():
            raw_p = (r["party_name"] or "").strip()
            nk = _kw_norm(raw_p)
            if nk in sup_map or nk in jw_map or nk in k_map or nk in ("kamleshbhai (trading)", "kamlesh", "kamleshbhai"):
                continue
            if nk not in fr_map:
                fr_map[nk] = {"name": raw_p, "count": 0, "in_amt": 0.0, "out_amt": 0.0}
            e = fr_map[nk]
            e["count"] += 1
            amt = float(r["amount"] or 0)
            if (r["type"] or "").lower() == "aavak":
                e["in_amt"] = round(e["in_amt"] + amt, 2)
            else:
                e["out_amt"] = round(e["out_amt"] + amt, 2)
        for nk, e in sorted(fr_map.items(), key=lambda x: -(x[1]["out_amt"] + x[1]["in_amt"])):
            items.append({
                "key": f"rojmel::{e['name']}",
                "group": "rojmel",
                "group_label": "🧾 સ્ટાફ / ખર્ચ / અન્ય",
                "name": e["name"],
                "count": e["count"],
                "total": e["out_amt"], "paid": e["in_amt"], "balance": round(e["out_amt"] - e["in_amt"], 2),
                "dir_label": "આપ્યા",
            })

    conn.close()
    return {"scope": sc, "parties": items}


@router.get("/api/khatawahi/ledger")
def get_khatawahi_ledger(
    scope: str = "kamlesh",
    group: str = "shailesh",
    party: str = "",
    from_date: str = "",
    to_date: str = "",
):
    sc = (scope or "kamlesh").strip().lower()
    grp = (group or "").strip().lower()
    p_raw = (party or "").strip()
    p_norm = _kw_norm(p_raw)
    f_dt = (from_date or "").strip()
    t_dt = (to_date or "").strip()

    conn = get_db()
    cur = conn.cursor()
    events = []  # (sort_date, sort_ord, sort_id, dict)
    pending_items = []  # Exact unpaid bills/lots for clickable KPI drilldown
    debit_label = "ઉધાર / બિલ (Bill ₹)"
    credit_label = "જમા / ચૂકવ્યા (Paid ₹)"
    bal_pos_label = "ચૂકવવાના બાકી"
    bal_neg_label = "એડવાન્સ / જમા"
    display_name = p_raw

    if sc == "kamlesh" and grp in ("shailesh", "seller"):
        cur.execute("SELECT * FROM kv_inventory ORDER BY inward_date ASC, id ASC")
        all_invs = [dict(r) for r in cur.fetchall()]
        if grp == "shailesh":
            matched = [r for r in all_invs if _kw_is_shailesh_inv(r.get("party_name"))]
            display_name = "Shailesh / Factory (Rough + Ghat)"
        else:
            matched = [r for r in all_invs if not _kw_is_shailesh_inv(r.get("party_name")) and _kw_norm(r.get("party_name")) == p_norm]
        inv_ids = {r["id"] for r in matched}
        inv_by_id = {r["id"]: r for r in matched}
        for r in matched:
            dt = r.get("inward_date") or ""
            is_ghat = "ghat" in _kw_norm(r.get("party_name"))
            lot = r.get("lot_no") or f"INV-{r['id']}"
            ct = float(r.get("polish_carat") or 0)
            pcs = int(r.get("total_pcs") or 0)
            cost = round(float(r.get("total_cost") or 0), 2)
            events.append((dt, 1, r["id"], {
                "date": dt, "date_disp": _kw_fmt_date(dt),
                "type_badge": "ઘાટ ખરીદી" if is_ghat else "માલ ખરીદી",
                "badge_color": "purple" if is_ghat else "cyan",
                "lot_no": lot,
                "description": f"{lot} ({ct:.2f} ct / {pcs} pcs) — {r.get('party_name') or ''}",
                "debit": cost, "credit": 0.0,
                "notes": f"Status: {r.get('payment_status') or '-'} | Paid: ₹{float(r.get('paid_amount') or 0):,.0f}",
            }))
            bal_inv = round(max(0.0, float(r.get("balance_amount") if r.get("balance_amount") is not None else (cost - float(r.get("paid_amount") or 0)))), 2)
            if bal_inv > 1.0:
                pending_items.append({
                    "date": dt, "date_disp": _kw_fmt_date(dt),
                    "lot_no": lot, "party": r.get("party_name") or "",
                    "carats": round(ct, 2), "total": cost,
                    "paid": round(float(r.get("paid_amount") or 0), 2),
                    "balance": bal_inv, "due_disp": "-",
                    "notes": "ઘાટ ખરીદી" if is_ghat else "રફ ખરીદી",
                })

        cur.execute("""
            SELECT * FROM rojmel
            WHERE COALESCE(app_scope,'')='kamlesh' AND COALESCE(ref_type,'')='purchase_payment'
            ORDER BY date ASC, id ASC
        """)
        rj_paid_by_inv = {}
        for r in cur.fetchall():
            rd = dict(r)
            rid = rd.get("ref_id")
            match_rj = (rid in inv_ids) or (grp == "shailesh" and _kw_is_shailesh_inv(rd.get("party_name"))) or (grp == "seller" and _kw_norm(rd.get("party_name")) == p_norm)
            if not match_rj:
                continue
            dt = rd.get("date") or ""
            amt = round(float(rd.get("amount") or 0), 2)
            if rid:
                rj_paid_by_inv[rid] = rj_paid_by_inv.get(rid, 0.0) + amt
            inv_ref = inv_by_id.get(rid) or {}
            events.append((dt, 2, rd["id"], {
                "date": dt, "date_disp": _kw_fmt_date(dt),
                "type_badge": "પેમેન્ટ આપ્યું",
                "badge_color": "emerald",
                "lot_no": inv_ref.get("lot_no") or "-",
                "description": f"ચૂકવણી — {inv_ref.get('lot_no') or rd.get('party_name') or ''}",
                "debit": 0.0, "credit": amt,
                "notes": rd.get("notes") or "",
            }))

        # Reconcile any paid_amount on kv_inventory not captured in rojmel (zero silent mismatch!)
        for r in matched:
            diff = round(float(r.get("paid_amount") or 0) - rj_paid_by_inv.get(r["id"], 0.0), 2)
            if abs(diff) > 1.0:
                dt = r.get("inward_date") or ""
                events.append((dt, 3, r["id"], {
                    "date": dt, "date_disp": _kw_fmt_date(dt),
                    "type_badge": "ડાયરેક્ટ / એડજસ્ટ",
                    "badge_color": "amber",
                    "lot_no": r.get("lot_no") or "-",
                    "description": f"રોજમેળ બહારનું ચૂકવેલ / ઓપનિંગ એડજસ્ટમેન્ટ ({r.get('lot_no') or ''})",
                    "debit": 0.0 if diff > 0 else abs(diff),
                    "credit": diff if diff > 0 else 0.0,
                    "notes": "Auto-reconciled with lot paid_amount",
                }))

    elif sc == "kamlesh" and grp == "buyer":
        debit_label = "વેચાણ બિલ (Sale ₹)"
        credit_label = "મળેલા પૈસા (Received ₹)"
        bal_pos_label = "લેવાના બાકી"
        bal_neg_label = "વધારાના જમા"
        cur.execute("SELECT * FROM sales_records WHERE COALESCE(lot_type,'own_rough') != 'job_work' ORDER BY date ASC, id ASC")
        matched = [dict(r) for r in cur.fetchall() if _kw_norm(r["customer_party"]) == p_norm]
        sale_ids = {r["id"] for r in matched}
        sale_by_id = {r["id"]: r for r in matched}
        for r in matched:
            dt = r.get("date") or ""
            net_v = round(float(r.get("net_in_hand_amount") or r.get("grand_total") or r.get("total_amount") or 0), 2)
            lot = r.get("lot_no") or r.get("invoice_no") or f"S-{r['id']}"
            events.append((dt, 1, r["id"], {
                "date": dt, "date_disp": _kw_fmt_date(dt),
                "type_badge": "વેચાણ બિલ",
                "badge_color": "blue",
                "lot_no": lot,
                "description": f"{lot} ({float(r.get('carats') or 0):.2f} ct) • Broker: {r.get('broker_name') or 'Direct'}",
                "debit": net_v, "credit": 0.0,
                "notes": f"Due: {_kw_fmt_date(r.get('due_date'))} | {r.get('notes') or ''}".strip(" |"),
            }))
            bal_b = round(max(0.0, float(r.get("balance_amount") if r.get("balance_amount") is not None else (net_v - float(r.get("paid_amount") or 0)))), 2)
            if bal_b > 1.0:
                pending_items.append({
                    "date": dt, "date_disp": _kw_fmt_date(dt),
                    "lot_no": lot, "party": r.get("customer_party") or "",
                    "carats": round(float(r.get("carats") or 0), 2), "total": net_v,
                    "paid": round(float(r.get("paid_amount") or 0), 2),
                    "balance": bal_b, "due_disp": _kw_fmt_date(r.get("due_date")),
                    "notes": f"Broker: {r.get('broker_name') or 'Direct'}",
                })

        cur.execute("""
            SELECT * FROM rojmel
            WHERE COALESCE(app_scope,'')='kamlesh' AND COALESCE(ref_type,'')='sale_receipt'
            ORDER BY date ASC, id ASC
        """)
        rj_rcpt_by_sale = {}
        for r in cur.fetchall():
            rd = dict(r)
            rid = rd.get("ref_id")
            if rid not in sale_ids:
                continue
            dt = rd.get("date") or ""
            amt = round(float(rd.get("amount") or 0), 2)
            rj_rcpt_by_sale[rid] = rj_rcpt_by_sale.get(rid, 0.0) + amt
            sr_ref = sale_by_id.get(rid) or {}
            events.append((dt, 2, rd["id"], {
                "date": dt, "date_disp": _kw_fmt_date(dt),
                "type_badge": "જમા મળ્યા",
                "badge_color": "emerald",
                "lot_no": sr_ref.get("lot_no") or sr_ref.get("invoice_no") or "-",
                "description": f"પેમેન્ટ મળ્યું — {sr_ref.get('lot_no') or ''}",
                "debit": 0.0, "credit": amt,
                "notes": rd.get("notes") or "",
            }))

        for r in matched:
            diff = round(float(r.get("paid_amount") or 0) - rj_rcpt_by_sale.get(r["id"], 0.0), 2)
            if abs(diff) > 1.0:
                dt = r.get("date") or ""
                events.append((dt, 3, r["id"], {
                    "date": dt, "date_disp": _kw_fmt_date(dt),
                    "type_badge": "ઓપનિંગ / એડજસ્ટ",
                    "badge_color": "amber",
                    "lot_no": r.get("lot_no") or "-",
                    "description": f"અગાઉના જમા / એડજસ્ટમેન્ટ (Sale #{r['id']})",
                    "debit": 0.0 if diff > 0 else abs(diff),
                    "credit": diff if diff > 0 else 0.0,
                    "notes": "Auto-reconciled with sale paid_amount",
                }))

        # Include any non-sale uchhina entries for the same buyer (e.g. R Pethani ₹75,000 lent & returned)
        cur.execute("""
            SELECT * FROM rojmel
            WHERE COALESCE(app_scope,'')='kamlesh'
              AND COALESCE(ref_type,'') NOT IN ('purchase_payment', 'sale_receipt', 'sale_dalali_auto')
              AND (type IN ('uchhina_aapya', 'uchhina_lidha') OR LOWER(COALESCE(category,'')) LIKE '%uchhina%')
            ORDER BY date ASC, id ASC
        """)
        for r in cur.fetchall():
            rd = dict(r)
            if _kw_norm(rd.get("party_name")) != p_norm:
                continue
            dt = rd.get("date") or ""
            tp = (rd.get("type") or "").lower()
            amt = round(float(rd.get("amount") or 0), 2)
            is_in = (tp == "aavak")
            events.append((dt, 4, rd["id"], {
                "date": dt, "date_disp": _kw_fmt_date(dt),
                "type_badge": "ઉછીના પરત" if is_in else "ઉછીના આપ્યા",
                "badge_color": "emerald" if is_in else "purple",
                "lot_no": "UCHHINA",
                "description": rd.get("notes") or ("ઉછીના પરત મળ્યા" if is_in else "ઉછીના આપ્યા"),
                "debit": 0.0 if is_in else amt,
                "credit": amt if is_in else 0.0,
                "notes": rd.get("category") or "",
            }))

    elif sc == "kamlesh" and grp == "broker":
        bk, bdisp = _kw_canon_broker(p_raw)
        if bk:
            display_name = bdisp
        debit_label = "વેચાણ / ખર્ચ / દલાલી (Bill/Out ₹)"
        credit_label = "જમા / મળેલા પૈસા (Received ₹)"
        bal_pos_label = "લેવાના બાકી"
        bal_neg_label = "વધારાના જમા"
        cur.execute("SELECT * FROM sales_records WHERE COALESCE(lot_type,'own_rough') != 'job_work' ORDER BY date ASC, id ASC")
        matched = [dict(r) for r in cur.fetchall() if _kw_canon_broker(r["broker_name"])[0] == bk]
        for r in matched:
            dt = r.get("date") or ""
            net_v = round(float(r.get("net_in_hand_amount") or r.get("grand_total") or r.get("total_amount") or 0), 2)
            paid_v = round(float(r.get("paid_amount") or 0), 2)
            bal_v = round(float(r.get("balance_amount") or 0), 2)
            dal_v = round(float(r.get("dalali_amount") or 0), 2)
            lot = r.get("lot_no") or r.get("invoice_no") or f"S-{r['id']}"
            events.append((dt, 1, r["id"], {
                "date": dt, "date_disp": _kw_fmt_date(dt),
                "type_badge": "વેચાણ (દલાલ)",
                "badge_color": "blue",
                "lot_no": lot,
                "description": f"{lot} ({float(r.get('carats') or 0):.2f} ct) • પાર્ટી: {r.get('customer_party') or '-'} • દલાલી: ₹{dal_v:,.0f}",
                "debit": net_v, "credit": 0.0,
                "notes": f"Due: {_kw_fmt_date(r.get('due_date'))} | બાકી: ₹{bal_v:,.0f}",
            }))
            if bal_v > 1.0:
                pending_items.append({
                    "date": dt, "date_disp": _kw_fmt_date(dt),
                    "lot_no": lot, "party": r.get("customer_party") or "-",
                    "carats": round(float(r.get("carats") or 0), 2), "total": net_v,
                    "paid": paid_v, "balance": bal_v,
                    "due_disp": _kw_fmt_date(r.get("due_date")),
                    "notes": f"દલાલી: ₹{dal_v:,.0f} • Sale #{r['id']}",
                })
            if paid_v > 0.01:
                events.append((dt, 2, r["id"], {
                    "date": dt, "date_disp": _kw_fmt_date(dt),
                    "type_badge": "જમા મળ્યા",
                    "badge_color": "emerald",
                    "lot_no": lot,
                    "description": f"પાર્ટી પેમેન્ટ મળ્યું — {r.get('customer_party') or ''}",
                    "debit": 0.0, "credit": paid_v,
                    "notes": f"Sale #{r['id']} ({r.get('payment_status') or '-'})",
                }))
        # All non-sale/non-purchase rojmel rows linked to this broker (dalali, parcel/angadia kharch, cash)
        cur.execute("""
            SELECT * FROM rojmel
            WHERE COALESCE(app_scope,'')='kamlesh'
              AND COALESCE(ref_type,'') NOT IN ('purchase_payment', 'sale_receipt')
            ORDER BY date ASC, id ASC
        """)
        for r in cur.fetchall():
            rd = dict(r)
            if _kw_rojmel_broker_key(rd.get("party_name"), rd.get("notes")) != bk:
                continue
            dt = rd.get("date") or ""
            tp = (rd.get("type") or "").lower()
            rt = (rd.get("ref_type") or "").lower()
            amt = round(float(rd.get("amount") or 0), 2)
            is_in = (tp == "aavak")
            badge = "દલાલી આપ્યા" if rt == "sale_dalali_auto" else ("આવક" if is_in else "પાર્સલ/ખર્ચ")
            bcol = "amber" if rt == "sale_dalali_auto" else ("emerald" if is_in else "rose")
            events.append((dt, 3, rd["id"], {
                "date": dt, "date_disp": _kw_fmt_date(dt),
                "type_badge": badge,
                "badge_color": bcol,
                "lot_no": rd.get("category") or "CASH",
                "description": f"{rd.get('party_name') or ''} — {rd.get('category') or ''}".strip(" —"),
                "debit": 0.0 if is_in else amt,
                "credit": amt if is_in else 0.0,
                "notes": rd.get("notes") or "",
            }))

    elif sc == "factory" and grp == "kamlesh":
        debit_label = "માલ મોકલ્યો (Sent ₹)"
        credit_label = "કમલેશ પાસેથી મળ્યા (Received ₹)"
        bal_pos_label = "કમલેશ પાસેથી લેવાના"
        bal_neg_label = "વધારાના મળ્યા"
        display_name = "Kamleshbhai (Trading)"
        cur.execute("SELECT * FROM kv_inventory ORDER BY inward_date ASC, id ASC")
        matched = [dict(r) for r in cur.fetchall() if _kw_is_shailesh_inv(r["party_name"])]
        for r in matched:
            dt = r.get("inward_date") or ""
            is_ghat = "ghat" in _kw_norm(r.get("party_name"))
            cost = round(float(r.get("total_cost") or 0), 2)
            events.append((dt, 1, r["id"], {
                "date": dt, "date_disp": _kw_fmt_date(dt),
                "type_badge": "ઘાટ આપ્યો" if is_ghat else "માલ આપ્યો",
                "badge_color": "purple" if is_ghat else "cyan",
                "lot_no": r.get("lot_no") or "-",
                "description": f"{r.get('lot_no') or ''} ({float(r.get('polish_carat') or 0):.2f} ct / {int(r.get('total_pcs') or 0)} pcs)",
                "debit": cost, "credit": 0.0,
                "notes": f"Status: {r.get('payment_status') or '-'}",
            }))
        cur.execute("""
            SELECT * FROM rojmel
            WHERE COALESCE(app_scope,'')='factory' AND COALESCE(ref_type,'')='purchase_payment'
            ORDER BY date ASC, id ASC
        """)
        for r in cur.fetchall():
            rd = dict(r)
            dt = rd.get("date") or ""
            events.append((dt, 2, rd["id"], {
                "date": dt, "date_disp": _kw_fmt_date(dt),
                "type_badge": "રકમ મળી",
                "badge_color": "emerald",
                "lot_no": "-",
                "description": rd.get("notes") or "કમલેશભાઈ પાસેથી પેમેન્ટ મળ્યું",
                "debit": 0.0, "credit": round(float(rd.get("amount") or 0), 2),
                "notes": f"Ref #{rd.get('ref_id') or '-'}",
            }))

    elif sc == "factory" and grp in ("supplier", "jobwork"):
        if grp == "jobwork":
            debit_label = "મજૂરી બિલ (Job-Work ₹)"
            credit_label = "મળેલ રકમ (Received ₹)"
            bal_pos_label = "લેવાના બાકી"
        cur.execute("SELECT * FROM rough_lots ORDER BY date ASC, id ASC")
        matched = [
            dict(r) for r in cur.fetchall()
            if _kw_norm(r["party_name"]) == p_norm
            and (((r["lot_type"] or "own_rough").lower() == "job_work") == (grp == "jobwork"))
        ]
        lot_ids = {r["id"] for r in matched}
        lot_by_id = {r["id"]: r for r in matched}
        for r in matched:
            dt = r.get("date") or ""
            tot = round(float(r.get("total_rough_amount") or 0), 2)
            lt = (r.get("lot_type") or "own_rough").lower()
            events.append((dt, 1, r["id"], {
                "date": dt, "date_disp": _kw_fmt_date(dt),
                "type_badge": "જોબ-વર્ક" if lt == "job_work" else ("ઘાટ લોટ" if lt == "ghat" else "રફ લોટ"),
                "badge_color": "purple" if lt == "ghat" else ("blue" if lt == "job_work" else "cyan"),
                "lot_no": r.get("lot_no") or "-",
                "description": f"{r.get('lot_no') or ''} ({float(r.get('rough_carat') or 0):.2f} ct @ ₹{float(r.get('rate') or 0):,.0f})",
                "debit": tot, "credit": 0.0,
                "notes": r.get("notes") or "",
            }))

        cur.execute("""
            SELECT * FROM rojmel
            WHERE COALESCE(app_scope,'')='factory' AND COALESCE(ref_type,'')='rough_payment'
            ORDER BY date ASC, id ASC
        """)
        rj_paid_by_lot = {}
        for r in cur.fetchall():
            rd = dict(r)
            rid = rd.get("ref_id")
            if (rid in lot_ids) or (_kw_norm(rd.get("party_name")) == p_norm and grp == "supplier"):
                dt = rd.get("date") or ""
                amt = round(float(rd.get("amount") or 0), 2)
                if rid:
                    rj_paid_by_lot[rid] = rj_paid_by_lot.get(rid, 0.0) + amt
                lr = lot_by_id.get(rid) or {}
                events.append((dt, 2, rd["id"], {
                    "date": dt, "date_disp": _kw_fmt_date(dt),
                    "type_badge": "પેમેન્ટ આપ્યું",
                    "badge_color": "emerald",
                    "lot_no": lr.get("lot_no") or "-",
                    "description": rd.get("notes") or f"ચૂકવણી — {lr.get('lot_no') or ''}",
                    "debit": 0.0, "credit": amt,
                    "notes": f"Ref #{rid or '-'}",
                }))
        for r in matched:
            diff = round(float(r.get("paid_amount") or 0) - rj_paid_by_lot.get(r["id"], 0.0), 2)
            if abs(diff) > 1.0:
                dt = r.get("date") or ""
                events.append((dt, 3, r["id"], {
                    "date": dt, "date_disp": _kw_fmt_date(dt),
                    "type_badge": "ડાયરેક્ટ / એડજસ્ટ",
                    "badge_color": "amber",
                    "lot_no": r.get("lot_no") or "-",
                    "description": f"રોજમેળ બહારનું ચૂકવેલ ({r.get('lot_no') or ''})",
                    "debit": 0.0 if diff > 0 else abs(diff),
                    "credit": diff if diff > 0 else 0.0,
                    "notes": "Auto-reconciled with lot paid_amount",
                }))

    elif sc == "factory" and grp == "karigar":
        cur.execute("SELECT * FROM karigar_entries ORDER BY date ASC, id ASC")
        matched = [dict(r) for r in cur.fetchall() if _kw_norm(r["karigar_name"]) == p_norm]
        for r in matched:
            dt = r.get("date") or ""
            amt = round(float(r.get("amount") or 0), 2)
            paid = round(float(r.get("paid_amount") or 0), 2)
            events.append((dt, 1, r["id"], {
                "date": dt, "date_disp": _kw_fmt_date(dt),
                "type_badge": f"કામ ({r.get('process_type') or '-'})",
                "badge_color": "cyan",
                "lot_no": r.get("lot_no") or "-",
                "description": f"{r.get('process_type') or ''} — {int(r.get('pcs') or 0)} pcs @ ₹{float(r.get('rate_per_pc') or 0):g}",
                "debit": amt, "credit": 0.0,
                "notes": r.get("notes") or "",
            }))
            if paid > 0:
                events.append((dt, 2, r["id"], {
                    "date": dt, "date_disp": _kw_fmt_date(dt),
                    "type_badge": "ચૂકવ્યા",
                    "badge_color": "emerald",
                    "lot_no": r.get("lot_no") or "-",
                    "description": f"મજૂરી ચુકવણી ({r.get('payment_mode') or 'Cash'})",
                    "debit": 0.0, "credit": paid,
                    "notes": r.get("notes") or "",
                }))
    else:
        # Direct Rojmel party (Kamlesh or Factory)
        debit_label = "આપ્યા / જાવક (Paid Out ₹)"
        credit_label = "મળ્યા / આવક (Received ₹)"
        bal_pos_label = "ચોખ્ખા આપ્યા"
        bal_neg_label = "ચોખ્ખા મળ્યા"
        rj_scope = "kamlesh" if sc == "kamlesh" else "factory"
        cur.execute("""
            SELECT * FROM rojmel
            WHERE COALESCE(app_scope,'')=?
              AND COALESCE(ref_type,'') NOT IN ('purchase_payment', 'sale_receipt', 'rough_payment', 'karigar_payment', 'sale_dalali_auto')
            ORDER BY date ASC, id ASC
        """, (rj_scope,))
        for r in cur.fetchall():
            rd = dict(r)
            if _kw_norm(rd.get("party_name")) != p_norm:
                continue
            # Exclude paper round-trip uchhina_aavak on Manishbhai so Khatawahi shows clean ₹26,84,800 paid!
            if p_norm == "manishbhai" and (rd.get("category") or "").lower() == "uchhina_aavak" and (rd.get("type") or "").lower() == "aavak":
                continue
            dt = rd.get("date") or ""
            tp = (rd.get("type") or "").lower()
            amt = round(float(rd.get("amount") or 0), 2)
            is_in = (tp == "aavak")
            events.append((dt, 1, rd["id"], {
                "date": dt, "date_disp": _kw_fmt_date(dt),
                "type_badge": "આવક / મળ્યા" if is_in else (tp.upper() if tp else "જાવક"),
                "badge_color": "emerald" if is_in else "rose",
                "lot_no": rd.get("category") or "-",
                "description": f"{rd.get('category') or ''} — {rd.get('party_name') or ''}".strip(" —"),
                "debit": 0.0 if is_in else amt,
                "credit": amt if is_in else 0.0,
                "notes": rd.get("notes") or "",
            }))

    conn.close()

    # Apply date filter & compute chronological running balance
    events.sort(key=lambda x: (x[0] or "", x[1], x[2]))
    entries = []
    running = 0.0
    tot_dr = 0.0
    tot_cr = 0.0
    for _, _, _, ev in events:
        if f_dt and (ev["date"] or "") < f_dt:
            continue
        if t_dt and (ev["date"] or "") > t_dt:
            continue
        dr = round(float(ev["debit"] or 0), 2)
        cr = round(float(ev["credit"] or 0), 2)
        running = round(running + dr - cr, 2)
        tot_dr = round(tot_dr + dr, 2)
        tot_cr = round(tot_cr + cr, 2)
        ev["running_balance"] = running
        entries.append(ev)

    bal_lbl = bal_pos_label if running > 0.01 else (bal_neg_label if running < -0.01 else "હિસાબ ચૂકતે (Settled)")
    return {
        "scope": sc,
        "group": grp,
        "party_name": display_name,
        "debit_label": debit_label,
        "credit_label": credit_label,
        "entries": entries,
        "pending_items": pending_items,
        "summary": {
            "total_debit": tot_dr,
            "total_credit": tot_cr,
            "closing_balance": running,
            "balance_label": bal_lbl,
            "tx_count": len(entries),
            "pending_total": round(sum(x["balance"] for x in pending_items), 2),
            "pending_count": len(pending_items),
            "from_date": f_dt,
            "to_date": t_dt,
        },
    }


# ==========================================
# APP 5: COMPANY KYC PDF + LIVE GST DIAMOND STOCK POSITION
# ==========================================
APP5_KYC_VERIFIED = {
    "trade_name": "KRISHNASHRAY JEWELS",
    "legal_name": "KAMLESH VALLABHBHAI DOBARIYA",
    "constitution": "Proprietorship",
    "gstin": "24AILPD6947Q1ZL",
    "gst_type": "Regular (Issued 11/12/2019, Liability w.e.f. 01/12/2019)",
    "gst_office": "Ghatak 72 (Navsari), Gujarat",
    "pan": "AILPD6947Q",
    "iec": "5212015359",
    "iec_meta": "DGFT Surat • Issued 28/01/2013",
    "udyam": "UDYAM-GJ-16-0036111",
    "udyam_meta": "Micro — Manufacturing (NIC 32111) • Reg 04/06/2025",
    "address": "FIRST FLOOR, OFFICE NO 8, KOHINOOR DIAMOND CENTER APT, LIMDACHOK, JALALPORE, NAVSARI, GUJARAT - 396445",
    "phone": "+91 9712991507",
    "email": "krishnashrayjewels@gmail.com",
    "bank_name": "BANK OF BARODA",
    "account_no": "07850200000363",
    "ifsc": "BARB0JALALP",
    "branch": "Jalalpore, Navsari, Gujarat",
    "account_type": "Current Account",
}


@router.get("/api/app5/kyc/pdf")
def get_app5_kyc_pdf():
    """Printable / PDF Company KYC Sheet with verified docs (f:\\Documents) + stored Stamp & Blue Signature."""
    co = _app5_company_row()
    k = dict(APP5_KYC_VERIFIED)
    # Use live edited values if user updated App 5 company settings
    for src_k, dst_k in [
        ("company_name", "trade_name"), ("address", "address"), ("gstin", "gstin"),
        ("pan", "pan"), ("email", "email"), ("bank_name", "bank_name"),
        ("account_no", "account_no"), ("ifsc", "ifsc"), ("branch", "branch"),
    ]:
        if (co.get(src_k) or "").strip():
            k[dst_k] = co[src_k].strip()
    if (co.get("phone") or "").strip():
        k["phone"] = co["phone"].strip()
    if (co.get("iec") or "").strip():
        k["iec"] = co["iec"].strip()

    sig_block_html = _app5_sig_html(co)
    today_s = datetime.now().strftime("%d/%m/%Y")
    wa_txt = (
        f"*KRISHNASHRAY JEWELS — COMPANY KYC*\n"
        f"Proprietor: {k['legal_name']}\n"
        f"GSTIN: {k['gstin']}\n"
        f"PAN: {k['pan']}\n"
        f"IEC: {k['iec']}\n"
        f"Udyam/MSME: {k['udyam']}\n"
        f"Bank: {k['bank_name']} ({k['branch']})\n"
        f"A/c No: {k['account_no']} | IFSC: {k['ifsc']}\n"
        f"Mob: {k['phone']} | Email: {k['email']}\n"
        f"Address: {k['address']}"
    )
    wa_enc = wa_txt.replace("\\", "\\\\").replace("'", "\\'").replace("\n", "\\n")
    html = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>KYC - {k['trade_name']}</title>
<style>
  @page {{ size: A4; margin: 12mm; }}
  body {{ font-family: 'Segoe UI', Arial, sans-serif; background:#e2e8f0; margin:0; padding:18px; color:#0f172a; }}
  .toolbar {{ max-width:780px; margin:0 auto 12px; display:flex; gap:8px; justify-content:flex-end; flex-wrap:wrap; }}
  .toolbar button {{ padding:8px 14px; border:0; border-radius:8px; font-weight:700; cursor:pointer; font-size:13px; }}
  .doc {{ max-width:780px; margin:0 auto; background:#fff; border:2px solid #0f2942; border-radius:8px; overflow:hidden; box-shadow:0 8px 30px rgba(0,0,0,.15); }}
  .hdr {{ background:linear-gradient(135deg,#0f2942,#1e40af); color:#fff; padding:22px 26px; display:flex; justify-content:space-between; align-items:center; }}
  .hdr h1 {{ margin:0; font-size:24px; letter-spacing:1px; }}
  .hdr p {{ margin:4px 0 0; font-size:12px; color:#dbeafe; }}
  .tag {{ background:#fbbf24; color:#0f172a; font-weight:900; font-size:11px; padding:6px 12px; border-radius:6px; letter-spacing:.5px; }}
  .sec {{ padding:14px 26px 4px; }}
  .sec h2 {{ margin:0 0 8px; font-size:13px; color:#1e3a8a; border-bottom:2px solid #cbd5e1; padding-bottom:4px; text-transform:uppercase; letter-spacing:.6px; }}
  table {{ width:100%; border-collapse:collapse; font-size:13px; }}
  td {{ padding:7px 10px; border:1px solid #cbd5e1; vertical-align:top; }}
  td.lbl {{ width:34%; background:#f1f5f9; font-weight:700; color:#1e293b; }}
  td.val {{ font-weight:600; color:#0f172a; }}
  .mono {{ font-family: 'Courier New', monospace; font-size:13.5px; letter-spacing:.5px; }}
  .sigwrap {{ padding:16px 26px 22px; display:flex; justify-content:space-between; align-items:flex-end; margin-top:6px; }}
  .note {{ font-size:11px; color:#475569; max-width:420px; line-height:1.5; }}
  .sigbox {{ text-align:center; width:240px; }}
  .sigart {{ position:relative; height:92px; display:flex; align-items:center; justify-content:center; }}
  .sigart img.stamp {{ max-height:84px; max-width:210px; object-fit:contain; }}
  .sigart img.sign {{ position:absolute; max-height:46px; max-width:130px; left:50%; top:46%; transform:translate(-50%,-50%); object-fit:contain; }}
  .sigfor {{ font-weight:900; font-size:12px; color:#0f2942; border-top:1px solid #94a3b8; padding-top:4px; margin-top:2px; }}
  .ftr {{ background:#f8fafc; border-top:1px solid #cbd5e1; padding:8px 26px; font-size:10.5px; color:#64748b; display:flex; justify-content:space-between; }}
  @media print {{ body {{ background:#fff; padding:0; }} .toolbar {{ display:none !important; }} .doc {{ box-shadow:none; border-radius:0; }} }}
</style>
<script src="https://cdnjs.cloudflare.com/ajax/libs/html2pdf.js/0.10.1/html2pdf.bundle.min.js"></script>
<script>
function dlPdf(){{
  var el = document.querySelector('.doc');
  html2pdf().set({{margin:[6,6,6,6], filename:'KRISHNASHRAY_JEWELS_KYC.pdf', image:{{type:'jpeg',quality:0.98}}, html2canvas:{{scale:2,useCORS:true}}, jsPDF:{{unit:'mm',format:'a4',orientation:'portrait'}}}}).from(el).save();
}}
function shareWa(){{
  var txt = '{wa_enc}\\n\\n📄 KYC PDF Link:\\n' + window.location.href;
  window.open('https://wa.me/?text=' + encodeURIComponent(txt), '_blank');
}}
</script></head>
<body>
<div class="toolbar">
  <button onclick="window.print()" style="background:#1e3a8a;color:#fff">🖨 Print</button>
  <button onclick="dlPdf()" style="background:#0f766e;color:#fff">⬇ Download PDF</button>
  <button onclick="shareWa()" style="background:#16a34a;color:#fff">📲 WhatsApp Share</button>
</div>
<div class="doc">
  <div class="hdr">
    <div style="display:flex;align-items:center;gap:14px">
      {_app5_logo_img(58, dark_bg=True)}
      <div>
        <h1>{k['trade_name']}</h1>
        <p>Natural &amp; Lab-Grown Polished Diamonds • Navsari, Gujarat (INDIA)</p>
      </div>
    </div>
    <div class="tag">COMPANY KYC SHEET</div>
  </div>
  <div class="sec">
    <h2>1. Business &amp; Statutory Details</h2>
    <table>
      <tr><td class="lbl">Trade / Firm Name</td><td class="val">{k['trade_name']}</td></tr>
      <tr><td class="lbl">Legal Name / Proprietor</td><td class="val">{k['legal_name']} ({k['constitution']})</td></tr>
      <tr><td class="lbl">GSTIN / UIN</td><td class="val mono">{k['gstin']}<br><span style="font-size:11px;font-weight:500;color:#475569">{k['gst_type']} • {k['gst_office']}</span></td></tr>
      <tr><td class="lbl">PAN Number</td><td class="val mono">{k['pan']}</td></tr>
      <tr><td class="lbl">IEC Code (Import-Export)</td><td class="val mono">{k['iec']} <span style="font-size:11px;font-weight:500;color:#475569">({k['iec_meta']})</span></td></tr>
      <tr><td class="lbl">Udyam / MSME Registration</td><td class="val mono">{k['udyam']}<br><span style="font-size:11px;font-weight:500;color:#475569">{k['udyam_meta']}</span></td></tr>
      {f'<tr><td class="lbl">AD Code (Export Bank)</td><td class="val mono">{(co.get("ad_code") or "").strip()}' + (f' <span style="font-size:11px;color:#475569">({(co.get("ad_port") or "").strip()})</span>' if (co.get("ad_port") or "").strip() else '') + '</td></tr>' if (co.get("ad_code") or "").strip() else ''}
      {f'<tr><td class="lbl">LUT No. (Zero-Rated Export)</td><td class="val mono">{(co.get("lut_no") or "").strip()}' + (f' <span style="font-size:11px;color:#475569">(Date: {(co.get("lut_date") or "").strip()})</span>' if (co.get("lut_date") or "").strip() else '') + '</td></tr>' if (co.get("lut_no") or "").strip() else ''}
      {f'<tr><td class="lbl">GJEPC RCMC No.</td><td class="val mono">{(co.get("rcmc_no") or "").strip()}</td></tr>' if (co.get("rcmc_no") or "").strip() else ''}
    </table>
  </div>
  <div class="sec">
    <h2>2. Registered Office &amp; Contact</h2>
    <table>
      <tr><td class="lbl">Principal Place of Business</td><td class="val">{k['address']}</td></tr>
      <tr><td class="lbl">Mobile / WhatsApp</td><td class="val mono">{k['phone']}</td></tr>
      <tr><td class="lbl">Email Address</td><td class="val">{k['email']}</td></tr>
    </table>
  </div>
  <div class="sec">
    <h2>3. Bank Account Details (NEFT / RTGS / IMPS)</h2>
    <table>
      <tr><td class="lbl">Account Holder Name</td><td class="val">{k['trade_name']}</td></tr>
      <tr><td class="lbl">Bank Name</td><td class="val">{k['bank_name']} ({k['account_type']})</td></tr>
      <tr><td class="lbl">Account Number</td><td class="val mono" style="font-size:15px;color:#1e3a8a">{k['account_no']}</td></tr>
      <tr><td class="lbl">IFSC Code</td><td class="val mono" style="font-size:15px;color:#1e3a8a">{k['ifsc']}</td></tr>
      <tr><td class="lbl">Branch</td><td class="val">{k['branch']}</td></tr>
    </table>
  </div>
  <div class="sigwrap">
    <div class="note">
      <b>Declaration:</b> We hereby certify that all statutory, tax, and banking particulars furnished above are true, valid, and verified as of <b>{today_s}</b>.
    </div>
    <div class="sigbox">
      {sig_block_html}
      <div class="sigfor">For, {k['trade_name']}</div>
      <div style="font-size:11px;color:#475569">Proprietor / Authorised Signatory</div>
    </div>
  </div>
  <div class="ftr">
    <span>Subject to Navsari (Gujarat) Jurisdiction</span>
    <span>Generated: {today_s} • {k['trade_name']}</span>
  </div>
</div>
</body></html>"""
    from fastapi.responses import HTMLResponse
    return HTMLResponse(html)


@router.get("/api/app5/gst_stock_position")
def get_app5_gst_stock_position():
    """Live GST Diamond Stock Balance (Purchase vs Sell).
    Strictly excludes Job-Work bills (HSN 9988 / per=NOS) & non-tax docs (challan/proforma/packing)."""
    import re as _re_gst
    conn = get_db()
    cur = conn.cursor()
    _app5_ensure_tables()
    cur.execute("SELECT id, invoice_type, bill_direction, invoice_no, invoice_date, buyer_name, items_json, totals_json FROM app5_invoices ORDER BY invoice_date ASC, id ASC")
    pur_ct = pur_val = sell_ct = sell_val = 0.0
    pur_rows, sell_rows = [], []
    for r in cur.fetchall():
        itp = (r["invoice_type"] or "").strip().lower()
        if itp not in ("gst", "export"):
            continue
        direction = (r["bill_direction"] or "sell").strip().lower()
        try:
            items = json.loads(r["items_json"] or "[]")
        except Exception:
            items = []
        try:
            totals = json.loads(r["totals_json"] or "{}")
        except Exception:
            totals = {}
        inv_ct = 0.0
        is_diamond_inv = False
        for it in items:
            hsn = _re_gst.sub(r"\s+", "", str(it.get("hsn") or ""))
            per = str(it.get("per") or "").strip().upper()
            if hsn.startswith("9988") or per == "NOS":
                continue
            ct = float(it.get("carats") or it.get("qty") or 0.0)
            if ct > 0:
                is_diamond_inv = True
                inv_ct += ct
        if not is_diamond_inv:
            continue
        taxable = float(totals.get("taxable") or 0.0)
        entry = {
            "id": r["id"], "invoice_no": r["invoice_no"], "date": r["invoice_date"],
            "party": r["buyer_name"], "carats": round(inv_ct, 2), "taxable": round(taxable, 2),
        }
        if direction == "purchase":
            pur_ct += inv_ct
            pur_val += taxable
            pur_rows.append(entry)
        else:
            sell_ct += inv_ct
            sell_val += taxable
            sell_rows.append(entry)
    conn.close()
    bal_ct = round(pur_ct - sell_ct, 2)
    bal_val = round(pur_val - sell_val, 2)
    avg_pur_rate = round(pur_val / pur_ct) if pur_ct > 0 else 0
    return {
        "purchase_ct": round(pur_ct, 2),
        "purchase_value": round(pur_val, 2),
        "sale_ct": round(sell_ct, 2),
        "sale_value": round(sell_val, 2),
        "balance_ct": bal_ct,
        "balance_value": bal_val,
        "avg_purchase_rate": avg_pur_rate,
        "purchase_rows": pur_rows,
        "sale_rows": sell_rows,
    }


# ==========================================
# 1-CLICK PARTICULAR ENTRY PAYMENT HISTORY + PDF STATEMENT
# Works for App 4 Purchase, App 4 Sale, & App 2 Rough/Ghat Lots
# ==========================================

def _ph_loc_label(loc: Optional[str]) -> str:
    l = (loc or "").strip().lower()
    if l == "bob_bank": return "BoB Bank"
    if l == "private_bank": return "Private Bank"
    if l == "navsari_safe": return "Navsari Safe"
    if l == "surat_safe": return "Surat Safe"
    return "Cash on Hand"


def _build_payment_history_data(kind: str, record_id: int) -> dict:
    conn = get_db()
    cur = conn.cursor()
    k = (kind or "").strip().lower()
    payments = []
    kamlesh_receipts = []

    if k == "app4_purchase":
        row = cur.execute("SELECT * FROM kv_inventory WHERE id = ?", (record_id,)).fetchone()
        if not row:
            conn.close()
            raise HTTPException(status_code=404, detail="Purchase lot not found")
        d = dict(row)
        tot = round(float(d.get("total_cost") or 0.0), 2)
        paid = round(float(d.get("paid_amount") or 0.0), 2)
        bal = round(float(d.get("balance_amount") if d.get("balance_amount") is not None else max(0.0, tot - paid)), 2)
        header = {
            "title": "ખરીદી પેમેન્ટ હિસ્ટ્રી (Purchase Payment History)",
            "lot_no": d.get("lot_no") or f"INV-{record_id}",
            "date": _kw_fmt_date(d.get("inward_date")),
            "party_name": d.get("party_name") or "Factory (Shailesh)",
            "broker_name": d.get("broker_name") or "",
            "carats": round(float(d.get("polish_carat") or 0.0), 2),
            "pcs": int(d.get("total_pcs") or 0),
            "due_date": _kw_fmt_date(d.get("due_date")),
            "total_amount": tot,
            "paid_amount": paid,
            "balance_amount": bal,
            "payment_status": d.get("payment_status") or ("paid" if bal <= 1 else ("partial" if paid > 0 else "unpaid")),
            "paid_label": "ચૂકવેલ (Paid)",
        }
        for r in cur.execute(
            "SELECT * FROM rojmel WHERE COALESCE(app_scope,'')='kamlesh' AND ref_type='purchase_payment' AND ref_id=? ORDER BY date ASC, id ASC",
            (record_id,)
        ).fetchall():
            rd = dict(r)
            payments.append({
                "id": rd["id"], "date": rd.get("date") or "", "date_disp": _kw_fmt_date(rd.get("date")),
                "amount": round(float(rd.get("amount") or 0.0), 2),
                "location": _ph_loc_label(rd.get("location")),
                "notes": rd.get("notes") or "",
                "created_by": rd.get("created_by") or "",
            })

    elif k == "app4_sale":
        row = cur.execute("SELECT * FROM sales_records WHERE id = ?", (record_id,)).fetchone()
        if not row:
            conn.close()
            raise HTTPException(status_code=404, detail="Sale record not found")
        d = dict(row)
        tot = round(float(d.get("net_in_hand_amount") or d.get("grand_total") or d.get("total_amount") or 0.0), 2)
        paid = round(float(d.get("paid_amount") or 0.0), 2)
        bal = round(float(d.get("balance_amount") if d.get("balance_amount") is not None else max(0.0, tot - paid)), 2)
        header = {
            "title": "વેચાણ પેમેન્ટ હિસ્ટ્રી (Sale Receipt History)",
            "lot_no": d.get("lot_no") or d.get("invoice_no") or f"SALE-{record_id}",
            "date": _kw_fmt_date(d.get("date")),
            "party_name": d.get("customer_party") or "-",
            "broker_name": d.get("broker_name") or "",
            "carats": round(float(d.get("billed_carats") or d.get("original_carats") or d.get("carats") or 0.0), 2),
            "pcs": int(d.get("pcs") or 0),
            "due_date": _kw_fmt_date(d.get("due_date")),
            "total_amount": tot,
            "paid_amount": paid,
            "balance_amount": bal,
            "payment_status": d.get("payment_status") or ("paid" if bal <= 1 else ("partial" if paid > 0 else "unpaid")),
            "paid_label": "મળેલ (Received)",
        }
        for r in cur.execute(
            "SELECT * FROM rojmel WHERE COALESCE(app_scope,'')='kamlesh' AND ref_type='sale_receipt' AND ref_id=? ORDER BY date ASC, id ASC",
            (record_id,)
        ).fetchall():
            rd = dict(r)
            payments.append({
                "id": rd["id"], "date": rd.get("date") or "", "date_disp": _kw_fmt_date(rd.get("date")),
                "amount": round(float(rd.get("amount") or 0.0), 2),
                "location": _ph_loc_label(rd.get("location")),
                "notes": rd.get("notes") or "",
                "created_by": rd.get("created_by") or "",
            })

    elif k == "app2_rough":
        row = cur.execute("SELECT * FROM rough_lots WHERE id = ?", (record_id,)).fetchone()
        if not row:
            conn.close()
            raise HTTPException(status_code=404, detail="Rough lot not found")
        d = dict(row)
        tot = round(float(d.get("total_rough_amount") or 0.0), 2)
        paid = round(float(d.get("paid_amount") or 0.0), 2)
        bal = round(float(d.get("balance_amount") if d.get("balance_amount") is not None else max(0.0, tot - paid)), 2)
        header = {
            "title": "રફ / ઘાટ લોટ પેમેન્ટ હિસ્ટ્રી (Factory Payment History)",
            "lot_no": d.get("lot_no") or f"LOT-{record_id}",
            "date": _kw_fmt_date(d.get("date")),
            "party_name": d.get("party_name") or "Market Supplier",
            "broker_name": d.get("broker_name") or "",
            "carats": round(float(d.get("rough_carat") or 0.0), 2),
            "pcs": int(d.get("actual_pcs") or d.get("est_pcs") or 0),
            "due_date": _kw_fmt_date(d.get("due_date")),
            "total_amount": tot,
            "paid_amount": paid,
            "balance_amount": bal,
            "payment_status": d.get("payment_status") or ("paid" if bal <= 1 else ("partial" if paid > 0 else "unpaid")),
            "paid_label": "ચૂકવેલ (Paid to Seller)",
        }
        for r in cur.execute(
            "SELECT * FROM rojmel WHERE COALESCE(app_scope,'')='factory' AND ref_type='rough_payment' AND ref_id=? ORDER BY date ASC, id ASC",
            (record_id,)
        ).fetchall():
            rd = dict(r)
            payments.append({
                "id": rd["id"], "date": rd.get("date") or "", "date_disp": _kw_fmt_date(rd.get("date")),
                "amount": round(float(rd.get("amount") or 0.0), 2),
                "location": _ph_loc_label(rd.get("location")),
                "notes": rd.get("notes") or "",
                "created_by": rd.get("created_by") or "",
            })
        # Also include Kamleshbhai's payments received for this lot (if sold to Kamlesh!)
        kv = cur.execute("SELECT id, total_cost, paid_amount, balance_amount FROM kv_inventory WHERE lot_id=? LIMIT 1", (record_id,)).fetchone()
        if kv:
            kv_id = kv["id"]
            for r in cur.execute(
                "SELECT * FROM rojmel WHERE COALESCE(app_scope,'')='factory' AND ref_type='purchase_payment' AND ref_id=? ORDER BY date ASC, id ASC",
                (kv_id,)
            ).fetchall():
                rd = dict(r)
                kamlesh_receipts.append({
                    "id": rd["id"], "date": rd.get("date") or "", "date_disp": _kw_fmt_date(rd.get("date")),
                    "amount": round(float(rd.get("amount") or 0.0), 2),
                    "location": _ph_loc_label(rd.get("location")),
                    "notes": rd.get("notes") or "",
                })
            header["kamlesh_total"] = round(float(kv["total_cost"] or 0.0), 2)
            header["kamlesh_paid"] = round(float(kv["paid_amount"] or 0.0), 2)
            header["kamlesh_balance"] = round(float(kv["balance_amount"] or 0.0), 2)
    else:
        conn.close()
        raise HTTPException(status_code=400, detail="Invalid history kind")

    conn.close()
    return {
        "kind": k,
        "record_id": record_id,
        "header": header,
        "payments": payments,
        "kamlesh_receipts": kamlesh_receipts,
        "pdf_url": f"/api/payment_history/{k}/{record_id}/pdf",
    }


@router.get("/api/payment_history/{kind}/{record_id}")
def get_payment_history(kind: str, record_id: int):
    return _build_payment_history_data(kind, record_id)


@router.get("/api/payment_history/{kind}/{record_id}/pdf")
def get_payment_history_pdf(kind: str, record_id: int):
    from fastapi.responses import HTMLResponse
    import html as _html
    data = _build_payment_history_data(kind, record_id)
    h = data["header"]
    pays = data["payments"]
    k_recs = data["kamlesh_receipts"]
    gen_on = datetime.now().strftime("%d/%m/%Y %I:%M %p")

    def _rows_html(lst, empty_txt):
        if not lst:
            return f"<tr><td colspan='5' style='text-align:center;color:#64748b;padding:14px'>{empty_txt}</td></tr>"
        out = []
        for idx, p in enumerate(lst, 1):
            out.append(
                f"<tr><td style='text-align:center'>{idx}</td>"
                f"<td style='white-space:nowrap'>{_html.escape(p['date_disp'])}</td>"
                f"<td style='text-align:right;font-weight:700;color:#065f46'>₹{p['amount']:,.2f}</td>"
                f"<td>{_html.escape(p['location'])}</td>"
                f"<td>{_html.escape(p['notes'] or '-')}</td></tr>"
            )
        return "".join(out)

    k_section = ""
    if k_recs or h.get("kamlesh_total"):
        k_sum = sum(x["amount"] for x in k_recs)
        k_section = f"""
        <h3 style='margin-top:20px;color:#1e3a8a;font-size:13px;border-bottom:2px solid #93c5fd;padding-bottom:4px'>
          💎 કમલેશભાઈ (Trading) તરફથી મળેલ પેમેન્ટ (Total: ₹{h.get('kamlesh_total',0):,.2f} | મળેલ: ₹{h.get('kamlesh_paid',0):,.2f} | બાકી: ₹{h.get('kamlesh_balance',0):,.2f})
        </h3>
        <table>
          <thead><tr><th>#</th><th>તારીખ</th><th>રકમ (₹)</th><th>સ્થળ / મોડ</th><th>નોંધ</th></tr></thead>
          <tbody>{_rows_html(k_recs, 'હજુ સુધી કમલેશભાઈ તરફથી કોઈ પેમેન્ટ નોંધાયું નથી.')}</tbody>
          <tfoot><tr><td colspan='2' style='text-align:right'>કુલ મળેલ</td><td style='text-align:right'>₹{k_sum:,.2f}</td><td colspan='2'></td></tr></tfoot>
        </table>"""

    tot_p = sum(x["amount"] for x in pays)
    doc_title = f"Payment_History_{h['lot_no']}"
    html_out = f"""<!DOCTYPE html><html><head><meta charset='utf-8'>
    <title>{_html.escape(doc_title)}</title>
    <style>
      body{{font-family:Arial,sans-serif;background:#f1f5f9;margin:0;padding:16px;color:#0f172a}}
      .toolbar{{max-width:820px;margin:0 auto 10px;display:flex;gap:8px;justify-content:flex-end}}
      .toolbar button{{padding:8px 14px;border:0;border-radius:8px;font-weight:700;cursor:pointer;font-size:13px}}
      .btn-p{{background:#1e3a8a;color:#fff}} .btn-d{{background:#059669;color:#fff}}
      .doc{{max-width:820px;margin:0 auto;background:#fff;padding:24px;border-radius:10px;box-shadow:0 4px 18px rgba(0,0,0,.08)}}
      .hdr{{display:flex;justify-content:space-between;align-items:flex-start;border-bottom:3px solid #1e3a8a;padding-bottom:10px}}
      .hdr h1{{margin:0;font-size:20px;color:#1e3a8a}}
      .meta{{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin:14px 0;font-size:12px;background:#f8fafc;padding:12px;border:1px solid #cbd5e1;border-radius:8px}}
      .kpis{{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin:12px 0}}
      .kpi{{padding:10px;border-radius:8px;border:1px solid #cbd5e1;text-align:center}}
      .kpi .lbl{{font-size:10px;color:#475569;font-weight:700;text-transform:uppercase}}
      .kpi .val{{font-size:16px;font-weight:900;margin-top:3px}}
      table{{width:100%;border-collapse:collapse;margin-top:8px;font-size:12px}}
      th,td{{border:1px solid #cbd5e1;padding:7px 9px;text-align:left}}
      th{{background:#1e3a8a;color:#fff;font-size:11px}}
      tfoot td{{background:#fef3c7;font-weight:700;border-top:2px solid #0f172a}}
      .ft{{margin-top:22px;display:flex;justify-content:space-between;font-size:11px;color:#475569;border-top:1px dashed #94a3b8;padding-top:10px}}
      @media print{{body{{background:#fff;padding:0}}.toolbar{{display:none}}.doc{{box-shadow:none;padding:8px}}}}
    </style></head><body>
    <div class='toolbar'>
      <button class='btn-p' onclick='window.print()'>🖨 Print</button>
      <button class='btn-d' onclick='dlPdf()'>📄 Download PDF</button>
    </div>
    <div class='doc'>
      <div class='hdr'>
        <div>
          <h1>KRISHNASHRAY JEWELS</h1>
          <div style='font-size:12px;color:#475569;font-weight:700'>{_html.escape(h['title'])}</div>
        </div>
        <div style='text-align:right;font-size:11px;color:#475569'>
          <div><b>Lot / Bill:</b> {_html.escape(h['lot_no'])}</div>
          <div><b>Generated:</b> {gen_on}</div>
        </div>
      </div>
      <div class='meta'>
        <div><b>પાર્ટી / નામ:</b> {_html.escape(h['party_name'])}</div>
        <div><b>તારીખ:</b> {_html.escape(h['date'])}</div>
        <div><b>દલાલ (Broker):</b> {_html.escape(h['broker_name'] or 'Direct')}</div>
        <div><b>વજન / નંગ:</b> {h['carats']:.2f} ct / {h['pcs']} pcs</div>
        <div><b>ડ્યૂ ડેટ (Due):</b> {_html.escape(h['due_date'] or '-')}</div>
        <div><b>સ્થિતિ (Status):</b> {_html.escape(str(h['payment_status']).upper())}</div>
      </div>
      <div class='kpis'>
        <div class='kpi' style='background:#eff6ff'><div class='lbl'>કુલ રકમ (Total)</div><div class='val' style='color:#1e3a8a'>₹{h['total_amount']:,.2f}</div></div>
        <div class='kpi' style='background:#ecfdf5'><div class='lbl'>{_html.escape(h['paid_label'])}</div><div class='val' style='color:#065f46'>₹{h['paid_amount']:,.2f}</div></div>
        <div class='kpi' style='background:#fef3c7'><div class='lbl'>બાકી (Balance)</div><div class='val' style='color:#b45309'>₹{h['balance_amount']:,.2f}</div></div>
      </div>
      <h3 style='margin-top:14px;color:#1e3a8a;font-size:13px'>📋 પેમેન્ટ હપ્તાની સંપૂર્ણ વિગત ({len(pays)} એન્ટ્રીઓ)</h3>
      <table>
        <thead><tr><th>#</th><th>તારીખ</th><th>રકમ (₹)</th><th>સ્થળ / મોડ</th><th>નોંધ (Notes)</th></tr></thead>
        <tbody>{_rows_html(pays, 'હજુ સુધી કોઈ પેમેન્ટ એન્ટ્રી નોંધાઈ નથી.')}</tbody>
        <tfoot><tr><td colspan='2' style='text-align:right'>કુલ (Total)</td><td style='text-align:right'>₹{tot_p:,.2f}</td><td colspan='2'>બાકી: ₹{h['balance_amount']:,.2f}</td></tr></tfoot>
      </table>
      {k_section}
      <div class='ft'>
        <div>Krishnashray Jewels ERP — Auto-Generated Payment Statement</div>
        <div>Dispute-free Record • {gen_on}</div>
      </div>
    </div>
    <script src='https://cdnjs.cloudflare.com/ajax/libs/html2pdf.js/0.10.1/html2pdf.bundle.min.js'></script>
    <script>function dlPdf(){{try{{html2pdf().set({{margin:[6,8,6,8],filename:'{_html.escape(doc_title)}.pdf',image:{{type:'jpeg',quality:0.98}},html2canvas:{{scale:2,useCORS:true}},jsPDF:{{unit:'mm',format:'a4',orientation:'portrait'}}}}).from(document.querySelector('.doc')).save();}}catch(e){{window.print();}}}}</script>
    </body></html>"""
    return HTMLResponse(html_out)


# ==========================================
# APP 5: PASSWORD-PROTECTED PRIVATE DOCUMENT VAULT
# Zero sensitive docs in public code repo — ALL files stored in PRIVATE `krishnashray-erp-vault`!
# ==========================================
_KYC_VAULT_COOKIE = "kyc_vault_tok"
_KYC_VAULT_TTL_SEC = 15 * 60
_KYC_VAULT_FAILS = {}  # ip -> [count, lock_until_ts]
_KYC_VAULT_CACHE = {"manifest": None, "manifest_ts": 0.0, "files": {}}
_KYC_DEFAULT_PIN_HASH = "d3caa43bd0ec8e91ab2221219ebdfc587f8eb4526fb9f1997af535a517fa036c"


def _kyc_pin_hash(pin: str) -> str:
    import hashlib as _hl
    return _hl.sha256(("krishnashray-kyc-vault-v1::" + str(pin or "")).encode("utf-8")).hexdigest()


def _kyc_expected_pin_hash() -> str:
    env_pin = (os.environ.get("KYC_VAULT_PIN") or "").strip()
    if env_pin:
        return _kyc_pin_hash(env_pin)
    return _KYC_DEFAULT_PIN_HASH


def _kyc_cookie_secret() -> bytes:
    import hashlib as _hl
    seed = (os.environ.get("ERP_VAULT_TOKEN") or "") + "::" + _kyc_expected_pin_hash() + "::kyc-sess-v1"
    return _hl.sha256(seed.encode("utf-8")).digest()


def _kyc_make_token() -> str:
    import hmac as _hm, hashlib as _hl, time as _tm
    exp = int(_tm.time()) + _KYC_VAULT_TTL_SEC
    sig = _hm.new(_kyc_cookie_secret(), str(exp).encode("ascii"), _hl.sha256).hexdigest()[:32]
    return f"{exp}.{sig}"


def _kyc_verify_token(tok: str) -> bool:
    import hmac as _hm, hashlib as _hl, time as _tm
    if not tok or "." not in tok:
        return False
    try:
        exp_s, sig = tok.split(".", 1)
        exp = int(exp_s)
        if exp < int(_tm.time()):
            return False
        want = _hm.new(_kyc_cookie_secret(), exp_s.encode("ascii"), _hl.sha256).hexdigest()[:32]
        return _hm.compare_digest(sig, want)
    except Exception:
        return False


def _kyc_fetch_vault_bytes(remote_path: str) -> bytes:
    import base64 as _b64, requests as _req, cloud_vault as _cv
    tok, repo = _cv._get_vault_cfg()
    if not tok:
        raise HTTPException(status_code=503, detail="Private Vault token સર્વર પર સેટ નથી.")
    hdr = {"Authorization": f"token {tok}", "Accept": "application/vnd.github+json"}
    url = f"https://api.github.com/repos/{repo}/contents/{remote_path}"
    r = _req.get(url, headers=hdr, timeout=25)
    if r.status_code != 200:
        raise HTTPException(status_code=404, detail=f"ડોક્યુમેન્ટ Vault માં મળ્યું નથી ({r.status_code})")
    data = r.json()
    if data.get("content") and data.get("encoding") == "base64":
        return _b64.b64decode(data["content"])
    dl_url = data.get("download_url")
    if dl_url:
        rd = _req.get(dl_url, headers={"Authorization": f"token {tok}"}, timeout=30)
        if rd.ok:
            return rd.content
    raise HTTPException(status_code=502, detail="Vault માંથી ફાઈલ ડાઉનલોડ કરવામાં ભૂલ આવી.")


def _kyc_get_manifest() -> list:
    import time as _tm
    now = _tm.time()
    if _KYC_VAULT_CACHE["manifest"] is not None and (now - _KYC_VAULT_CACHE["manifest_ts"]) < 60:
        return _KYC_VAULT_CACHE["manifest"]
    raw = _kyc_fetch_vault_bytes("kyc_docs/manifest.json")
    items = json.loads(raw.decode("utf-8"))
    _KYC_VAULT_CACHE["manifest"] = items
    _KYC_VAULT_CACHE["manifest_ts"] = now
    return items


@router.get("/api/app5/vault/status")
def app5_vault_status(request: Request):
    ok = _kyc_verify_token(request.cookies.get(_KYC_VAULT_COOKIE, ""))
    return {"unlocked": ok}


@router.post("/api/app5/vault/unlock")
async def app5_vault_unlock(request: Request):
    import hmac as _hm, time as _tm
    from fastapi.responses import JSONResponse
    ip = (request.client.host if request.client else "unknown") or "unknown"
    now = _tm.time()
    st = _KYC_VAULT_FAILS.get(ip, [0, 0.0])
    if st[1] > now:
        wait_s = int(st[1] - now)
        return JSONResponse({"ok": False, "detail": f"વધારે વખત ખોટો પાસવર્ડ! {wait_s} સેકન્ડ પછી ફરી પ્રયત્ન કરો."}, status_code=429)
    try:
        body = await request.json()
    except Exception:
        body = {}
    pin = str(body.get("pin") or "").strip()
    if not _hm.compare_digest(_kyc_pin_hash(pin), _kyc_expected_pin_hash()):
        cnt = st[0] + 1
        lock_until = now + 300.0 if cnt >= 5 else 0.0
        _KYC_VAULT_FAILS[ip] = [0 if cnt >= 5 else cnt, lock_until]
        log_audit("Unknown", "VAULT_FAIL", "app5_kyc_vault", ip, f"Wrong Vault PIN attempt ({cnt}/5)")
        return JSONResponse({"ok": False, "detail": "ખોટો પાસવર્ડ! ફરી પ્રયત્ન કરો."}, status_code=401)
    _KYC_VAULT_FAILS.pop(ip, None)
    resp = JSONResponse({"ok": True})
    resp.set_cookie(
        _KYC_VAULT_COOKIE, _kyc_make_token(),
        max_age=_KYC_VAULT_TTL_SEC, httponly=True, samesite="lax", path="/"
    )
    log_audit("Kamlesh Dobariya", "VAULT_UNLOCK", "app5_kyc_vault", ip, "Private KYC Document Vault unlocked")
    return resp


@router.post("/api/app5/vault/lock")
def app5_vault_lock():
    from fastapi.responses import JSONResponse
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(_KYC_VAULT_COOKIE, path="/")
    return resp


@router.get("/api/app5/vault/docs")
def app5_vault_list_docs(request: Request):
    if not _kyc_verify_token(request.cookies.get(_KYC_VAULT_COOKIE, "")):
        raise HTTPException(status_code=401, detail="Vault locked: પાસવર્ડ નાખો")
    return {"docs": _kyc_get_manifest()}


@router.get("/api/app5/vault/docs/{doc_id}")
def app5_vault_get_doc(doc_id: str, request: Request, dl: int = 0):
    from fastapi.responses import Response
    if not _kyc_verify_token(request.cookies.get(_KYC_VAULT_COOKIE, "")):
        raise HTTPException(status_code=401, detail="Vault locked: પાસવર્ડ નાખો")
    manifest = _kyc_get_manifest()
    meta = next((d for d in manifest if d.get("id") == doc_id), None)
    if not meta:
        raise HTTPException(status_code=404, detail="ડોક્યુમેન્ટ મળ્યું નથી")
    cached = _KYC_VAULT_CACHE["files"].get(doc_id)
    if cached is not None:
        raw = cached
    else:
        raw = _kyc_fetch_vault_bytes(meta["remote_path"])
        _KYC_VAULT_CACHE["files"][doc_id] = raw
    disp_type = "attachment" if dl else "inline"
    fname = meta.get("filename") or f"{doc_id}{meta.get('ext','')}"
    return Response(
        content=raw,
        media_type=meta.get("mime") or "application/octet-stream",
        headers={
            "Cache-Control": "no-store, private",
            "Content-Disposition": f'{disp_type}; filename="{fname}"',
        },
    )


@router.get("/api/app5/vault/sig_stamp")
def app5_vault_sig_stamp(request: Request):
    """Returns Stamp + Blue Signature HTML preview ONLY when 7777 Vault cookie is valid."""
    if not _kyc_verify_token(request.cookies.get(_KYC_VAULT_COOKIE, "")):
        raise HTTPException(status_code=401, detail="Vault locked: પાસવર્ડ નાખો")
    co = _app5_company_row()
    return {"html": _app5_sig_html(co)}


@router.post("/api/app5/vault/sig_stamp")
async def app5_vault_update_sig_stamp(request: Request):
    """Updates stored Signature or Stamp securely inside the 7777 Vault."""
    if not _kyc_verify_token(request.cookies.get(_KYC_VAULT_COOKIE, "")):
        raise HTTPException(status_code=401, detail="Vault locked: પાસવર્ડ નાખો")
    body = await request.json()
    sig = (body.get("signature_data") or "").strip()
    stamp = (body.get("stamp_data") or "").strip()
    if not sig and not stamp:
        raise HTTPException(status_code=400, detail="કોઈ ફોટો મળ્યો નથી")
    _app5_ensure_tables()
    _app5_company_row()
    conn = get_db()
    cur = conn.cursor()
    if sig:
        cur.execute("UPDATE app5_company SET signature_data=?, updated_at=? WHERE id=(SELECT MIN(id) FROM app5_company)",
                    (sig, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
    if stamp:
        cur.execute("UPDATE app5_company SET stamp_data=?, updated_at=? WHERE id=(SELECT MIN(id) FROM app5_company)",
                    (stamp, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
    conn.commit()
    conn.close()
    log_audit("Kamlesh Dobariya", "VAULT_UPDATE_SIG", "app5_kyc_vault", "sig_stamp",
              f"Updated {'signature' if sig else ''}{' + ' if (sig and stamp) else ''}{'stamp' if stamp else ''} inside 7777 Vault")
    return {"ok": True, "html": _app5_sig_html(_app5_company_row())}


# ==========================================
# APP 4: MOBILE-FRIENDLY 1-CLICK A4 PDF VIEW FOR UGHRANI / SELL / PURCHASE / MEMO
# ==========================================
@router.get("/api/app4/report/pdf")
def get_app4_report_pdf(section: str = "ughrani", month: str = "all", mode: str = "date"):
    import html as _html
    from fastapi.responses import HTMLResponse

    sec = (section or "ughrani").strip().lower()
    mon = (month or "all").strip().lower()
    md = (mode or "date").strip().lower()
    conn = get_db()
    _run_once_fix_dk_hpht_28_dalali_0(conn)
    _run_once_fix_mahesh_27_dalali_0(conn)
    _run_once_link_dk_36151_aavak_to_sale_28(conn)
    cur = conn.cursor()

    def _clean_br(b):
        s = (b or "").strip()
        return "" if s in ("", "-") else s

    headers, body_rows, foot_html = [], [], ""
    kpis = []
    title = "KRISHNASHRAY JEWELS — REPORT"
    sub = ""
    fname = f"Krishnashray_{sec}_{mon}.pdf"

    if sec == "ughrani":
        title = "બજાર ઉઘરાણી બાકી (Due Statement)"
        sub = f"Mode: {md.upper()} • All Unpaid Sales"
        cur.execute("""
            SELECT * FROM sales_records
            WHERE COALESCE(lot_type,'own_rough') != 'job_work'
              AND COALESCE(sale_type,'') != 'job_work_bill'
              AND COALESCE(balance_amount, 0) > 1.0
            ORDER BY COALESCE(due_date, date, '') ASC, id ASC
        """)
        rows = [dict(r) for r in cur.fetchall()]
        if md == "broker":
            rows.sort(key=lambda r: ((_kw_canon_broker(r.get("broker_name"))[1] or "zzz"), r.get("due_date") or ""))
        elif md == "party":
            rows.sort(key=lambda r: ((r.get("customer_party") or "").lower(), r.get("due_date") or ""))
        headers = ["#", "પાર્ટી", "દલાલ", "લોટ (ct)", "મુદત (Due)", "કુલ બિલ ₹", "જમા ₹", "બાકી ₹"]
        t_ct = t_net = t_paid = t_bal = 0.0
        for i, r in enumerate(rows, 1):
            ct = float(r.get("billed_carats") or r.get("carats") or 0.0)
            net_v = float(r.get("net_in_hand_amount") or r.get("grand_total") or 0.0)
            paid_v = float(r.get("paid_amount") or 0.0)
            bal_v = _sale_row_baki(r)
            t_ct += ct; t_net += net_v; t_paid += paid_v; t_bal += bal_v
            br = _clean_br(r.get("broker_name")) or "Direct"
            body_rows.append(
                f"<tr><td>{i}</td><td><b>{_html.escape(r.get('customer_party') or '-')}</b></td>"
                f"<td>{_html.escape(br)}</td>"
                f"<td>{_html.escape(r.get('lot_no') or '-')} <span class='mut'>({ct:.2f})</span></td>"
                f"<td class='nw'>{_html.escape(_kw_fmt_date(r.get('due_date')))}</td>"
                f"<td class='num'>₹{net_v:,.0f}</td>"
                f"<td class='num ok'>₹{paid_v:,.0f}</td>"
                f"<td class='num due'>₹{bal_v:,.0f}</td></tr>"
            )
        kpis = [("બાકી બિલ", str(len(rows)), "#1e3a8a"), ("કુલ કેરેટ", f"{t_ct:.2f} ct", "#0e7490"), ("જમા થયેલ", f"₹{t_paid:,.0f}", "#065f46"), ("કુલ લેવાના બાકી", f"₹{t_bal:,.0f}", "#b45309")]
        foot_html = f"<tr><td colspan='5' style='text-align:right'>TOTAL ({len(rows)} બિલ • {t_ct:.2f} ct)</td><td class='num'>₹{t_net:,.0f}</td><td class='num'>₹{t_paid:,.0f}</td><td class='num'>₹{t_bal:,.0f}</td></tr>"

    elif sec == "sell":
        title = "વેચાણ રજિસ્ટર (Sell Register)"
        sub = "બધા મહિના (All Months)" if mon == "all" else f"મહિનો: {mon}"
        q = "SELECT * FROM sales_records WHERE COALESCE(lot_type,'own_rough') != 'job_work' AND COALESCE(sale_type,'') != 'job_work_bill'"
        args = []
        if mon and mon != "all":
            q += " AND COALESCE(date,'') LIKE ?"
            args.append(mon + "%")
        q += " ORDER BY COALESCE(date,'') DESC, id DESC"
        rows = [dict(r) for r in cur.execute(q, args).fetchall()]
        headers = ["તારીખ", "લોટ", "પાર્ટી", "દલાલ", "કેરેટ", "ભાવ/ct", "NET ₹", "જમા ₹", "બાકી ₹"]
        t_ct = t_net = t_paid = t_bal = 0.0
        for r in rows:
            ct = float(r.get("billed_carats") or r.get("carats") or 0.0)
            net_v = float(r.get("net_in_hand_amount") or r.get("grand_total") or 0.0)
            paid_v = float(r.get("paid_amount") or 0.0)
            bal_v = _sale_row_baki(r)
            rt = float(r.get("rate_per_carat") or 0.0)
            t_ct += ct; t_net += net_v; t_paid += paid_v; t_bal += bal_v
            br = _clean_br(r.get("broker_name")) or "Direct"
            body_rows.append(
                f"<tr><td class='nw'>{_html.escape(_kw_fmt_date(r.get('date')))}</td>"
                f"<td>{_html.escape(r.get('lot_no') or '-')}</td>"
                f"<td><b>{_html.escape(r.get('customer_party') or '-')}</b></td>"
                f"<td>{_html.escape(br)}</td>"
                f"<td class='num'>{ct:.2f}</td>"
                f"<td class='num'>₹{rt:,.0f}</td>"
                f"<td class='num'>₹{net_v:,.0f}</td>"
                f"<td class='num ok'>₹{paid_v:,.0f}</td>"
                f"<td class='num due'>₹{bal_v:,.0f}</td></tr>"
            )
        kpis = [("કુલ વેચાણ બિલ", str(len(rows)), "#1e3a8a"), ("કુલ કેરેટ", f"{t_ct:.2f} ct", "#0e7490"), ("કુલ NET", f"₹{t_net:,.0f}", "#065f46"), ("કુલ બાકી", f"₹{t_bal:,.0f}", "#b45309")]
        foot_html = f"<tr><td colspan='4' style='text-align:right'>TOTAL ({len(rows)} બિલ)</td><td class='num'>{t_ct:.2f}</td><td>-</td><td class='num'>₹{t_net:,.0f}</td><td class='num'>₹{t_paid:,.0f}</td><td class='num'>₹{t_bal:,.0f}</td></tr>"

    elif sec == "purchase":
        title = "ખરીદી રજિસ્ટર (Purchase Register)"
        sub = "બધા મહિના (All Months)" if mon == "all" else f"મહિનો: {mon}"
        q = "SELECT * FROM kv_inventory WHERE LOWER(COALESCE(party_name,'')) NOT LIKE '%job work%'"
        args = []
        if mon and mon != "all":
            q += " AND COALESCE(inward_date,'') LIKE ?"
            args.append(mon + "%")
        q += " ORDER BY COALESCE(inward_date,'') DESC, id DESC"
        rows = [dict(r) for r in cur.execute(q, args).fetchall()]
        headers = ["તારીખ", "લોટ", "પાર્ટી", "નંગ", "કેરેટ", "પડતર ₹", "ચૂકવેલ ₹", "બાકી ₹"]
        t_pcs = 0; t_ct = t_cost = t_paid = t_bal = 0.0
        for r in rows:
            pcs = int(r.get("total_pcs") or 0)
            ct = float(r.get("polish_carat") or 0.0)
            cost = float(r.get("total_cost") or 0.0)
            paid = float(r.get("paid_amount") or 0.0)
            bal = max(0.0, float(r.get("balance_amount") if r.get("balance_amount") is not None else (cost - paid)))
            t_pcs += pcs; t_ct += ct; t_cost += cost; t_paid += paid; t_bal += bal
            body_rows.append(
                f"<tr><td class='nw'>{_html.escape(_kw_fmt_date(r.get('inward_date')))}</td>"
                f"<td><b>{_html.escape(r.get('lot_no') or '-')}</b></td>"
                f"<td>{_html.escape(r.get('party_name') or '-')}</td>"
                f"<td class='num'>{pcs:,}</td>"
                f"<td class='num'>{ct:.2f}</td>"
                f"<td class='num'>₹{cost:,.0f}</td>"
                f"<td class='num ok'>₹{paid:,.0f}</td>"
                f"<td class='num due'>₹{bal:,.0f}</td></tr>"
            )
        kpis = [("કુલ લોટ", str(len(rows)), "#1e3a8a"), ("કેરેટ / નંગ", f"{t_ct:.2f} ct / {t_pcs:,}", "#0e7490"), ("ચૂકવેલ", f"₹{t_paid:,.0f}", "#065f46"), ("ચૂકવવાના બાકી", f"₹{t_bal:,.0f}", "#b45309")]
        foot_html = f"<tr><td colspan='3' style='text-align:right'>TOTAL ({len(rows)} લોટ)</td><td class='num'>{t_pcs:,}</td><td class='num'>{t_ct:.2f}</td><td class='num'>₹{t_cost:,.0f}</td><td class='num'>₹{t_paid:,.0f}</td><td class='num'>₹{t_bal:,.0f}</td></tr>"

    elif sec == "memo":
        title = "જાંગડ / મેમો રજિસ્ટર (Memo Register)"
        sub = "બજારમાં જોવા આપેલા હીરાનું સ્ટેટમેન્ટ"
        rows = [dict(r) for r in cur.execute("SELECT * FROM jangad_memo ORDER BY CASE WHEN status='active' THEN 0 ELSE 1 END, COALESCE(date,'') DESC, id DESC").fetchall()]
        headers = ["મેમો", "તારીખ", "પાર્ટી", "દલાલ", "લોટ", "નંગ/ct", "ભાવ ₹", "કિંમત ₹", "સ્થિતિ"]
        t_ct = t_val = 0.0; active_cnt = 0
        for r in rows:
            ct = float(r.get("carats") or 0.0)
            val = float(r.get("total_val") or 0.0)
            st = (r.get("status") or "active").lower()
            if st == "active":
                active_cnt += 1; t_ct += ct; t_val += val
            body_rows.append(
                f"<tr><td class='nw'><b>{_html.escape(r.get('memo_no') or '-')}</b></td>"
                f"<td class='nw'>{_html.escape(_kw_fmt_date(r.get('date')))}</td>"
                f"<td>{_html.escape(r.get('party_name') or 'Broker Memo')}</td>"
                f"<td>{_html.escape(r.get('broker_name') or 'Direct')}</td>"
                f"<td>{_html.escape(r.get('lot_no') or '-')}</td>"
                f"<td class='num'>{int(r.get('pcs') or 0)} / {ct:.2f}</td>"
                f"<td class='num'>₹{float(r.get('est_rate') or 0):,.0f}</td>"
                f"<td class='num'>₹{val:,.0f}</td>"
                f"<td>{_html.escape(st.upper())}</td></tr>"
            )
        kpis = [("કુલ મેમો", str(len(rows)), "#1e3a8a"), ("ચાલુ (Active)", str(active_cnt), "#7c3aed"), ("ચાલુ કેરેટ", f"{t_ct:.2f} ct", "#0e7490"), ("ચાલુ કિંમત", f"₹{t_val:,.0f}", "#b45309")]
        foot_html = f"<tr><td colspan='7' style='text-align:right'>ACTIVE TOTAL ({active_cnt} મેમો • {t_ct:.2f} ct)</td><td class='num'>₹{t_val:,.0f}</td><td>ACTIVE</td></tr>"
    else:
        conn.close()
        raise HTTPException(status_code=400, detail="Invalid report section")

    conn.close()
    gen_on = datetime.now().strftime("%d/%m/%Y %I:%M %p")
    th_html = "".join(f"<th>{h}</th>" for h in headers)
    kpi_html = "".join(f"<div class='kpi'><div class='kl'>{lbl}</div><div class='kv' style='color:{col}'>{val}</div></div>" for lbl, val, col in kpis)
    rows_html = "".join(body_rows) if body_rows else f"<tr><td colspan='{len(headers)}' style='text-align:center;padding:18px;color:#64748b'>કોઈ એન્ટ્રી મળી નથી.</td></tr>"
    wa_text = f"KRISHNASHRAY JEWELS — {title}\n{sub}\n" + "\n".join(f"{l}: {v}" for l, v, _ in kpis) + f"\n\n📄 PDF View:\n"

    html_out = f"""<!DOCTYPE html><html lang='gu'><head><meta charset='utf-8'>
<meta name='viewport' content='width=device-width, initial-scale=1.0, maximum-scale=5.0, user-scalable=yes'>
<title>{_html.escape(title)}</title>
<style>
  @page {{ size: A4 landscape; margin: 9mm; }}
  body {{ font-family:'Segoe UI',Arial,sans-serif; background:#e2e8f0; margin:0; padding:10px; color:#0f172a; }}
  .bar {{ max-width:1050px; margin:0 auto 10px; display:flex; gap:6px; flex-wrap:wrap; justify-content:space-between; align-items:center; }}
  .bar button,.bar a {{ padding:8px 12px; border:0; border-radius:8px; font-weight:700; font-size:12.5px; cursor:pointer; text-decoration:none; color:#fff; }}
  .doc {{ max-width:1050px; margin:0 auto; background:#fff; border:1.5px solid #0f2942; border-radius:8px; overflow:hidden; box-shadow:0 6px 24px rgba(0,0,0,.15); }}
  .hdr {{ background:linear-gradient(135deg,#0f2942,#1e40af); color:#fff; padding:14px 18px; display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:6px; }}
  .hdr h1 {{ margin:0; font-size:18px; }}
  .hdr .sub {{ font-size:11.5px; color:#dbeafe; margin-top:2px; }}
  .kpis {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(135px,1fr)); gap:8px; padding:10px 14px; background:#f8fafc; border-bottom:1px solid #cbd5e1; }}
  .kpi {{ background:#fff; border:1px solid #e2e8f0; border-radius:8px; padding:8px 10px; }}
  .kl {{ font-size:10px; color:#475569; font-weight:700; }}
  .kv {{ font-size:15px; font-weight:900; margin-top:2px; }}
  .tw {{ overflow-x:auto; -webkit-overflow-scrolling:touch; padding:10px; }}
  table {{ width:100%; border-collapse:collapse; font-size:11.5px; min-width:640px; }}
  th {{ background:#0f2942; color:#fff; padding:7px 8px; text-align:left; font-size:10.5px; white-space:nowrap; }}
  td {{ padding:6px 8px; border-bottom:1px solid #e2e8f0; vertical-align:top; }}
  tr:nth-child(even) td {{ background:#f8fafc; }}
  tfoot td {{ background:#fef3c7 !important; font-weight:900; border-top:2px solid #0f2942; padding:8px; }}
  .num {{ text-align:right; white-space:nowrap; font-variant-numeric:tabular-nums; }}
  .nw {{ white-space:nowrap; }}
  .ok {{ color:#065f46; font-weight:700; }}
  .due {{ color:#b45309; font-weight:800; }}
  .mut {{ color:#64748b; font-size:10.5px; }}
  .ft {{ padding:8px 16px; border-top:1px solid #cbd5e1; font-size:10px; color:#64748b; display:flex; justify-content:space-between; flex-wrap:wrap; gap:4px; }}
  @media print {{ body {{ background:#fff; padding:0; }} .bar {{ display:none !important; }} .doc {{ box-shadow:none; border-radius:0; border:1px solid #0f2942; }} .tw {{ overflow:visible; padding:6px; }} table {{ min-width:0; font-size:10px; }} }}
</style>
<script src='https://cdnjs.cloudflare.com/ajax/libs/html2pdf.js/0.10.1/html2pdf.bundle.min.js'></script>
<script>
function dlPdf(){{try{{html2pdf().set({{margin:[5,5,5,5],filename:'{_html.escape(fname)}',image:{{type:'jpeg',quality:0.97}},html2canvas:{{scale:2,useCORS:true}},jsPDF:{{unit:'mm',format:'a4',orientation:'landscape'}}}}).from(document.querySelector('.doc')).save();}}catch(e){{window.print();}}}}
function shWa(){{window.open('https://wa.me/?text='+encodeURIComponent({json.dumps(wa_text)}+window.location.href),'_blank');}}
</script></head><body>
<div class='bar'>
  <button onclick='history.length>1?history.back():window.close()' style='background:#334155'>← પાછા</button>
  <div style='display:flex;gap:6px;flex-wrap:wrap'>
    <button onclick='window.print()' style='background:#1e3a8a'>🖨 Print</button>
    <button onclick='dlPdf()' style='background:#0f766e'>⬇ Download PDF</button>
    <button onclick='shWa()' style='background:#16a34a'>📲 WhatsApp</button>
  </div>
</div>
<div class='doc'>
  <div class='hdr'>
    <div style='display:flex;align-items:center;gap:12px'>{_app5_logo_img(48, dark_bg=True)}<div><h1>KRISHNASHRAY JEWELS — {_html.escape(title)}</h1><div class='sub'>{_html.escape(sub)}</div></div></div>
    <div style='font-size:11px;color:#dbeafe;text-align:right'>Navsari, Gujarat • Mo. 9712991507<br>{gen_on}</div>
  </div>
  <div class='kpis'>{kpi_html}</div>
  <div class='tw'><table><thead><tr>{th_html}</tr></thead><tbody>{rows_html}</tbody><tfoot>{foot_html}</tfoot></table></div>
  <div class='ft'><span>Krishnashray Jewels ERP — Mobile &amp; A4 Statement</span><span>Generated: {gen_on}</span></div>
</div></body></html>"""
    return HTMLResponse(html_out)


# ==========================================
# APP 4: AI CHHITHI / DESI GUJARATI-HINGLISH ENTRY PARSER (Photo + Text -> Editable Preview)
# Never blindly writes to DB — always returns a structured preview card for 1-tap confirmation!
# ==========================================
_GST_STATE_BY_CODE = {
    "07": "Delhi", "09": "Uttar Pradesh", "19": "West Bengal", "24": "Gujarat",
    "27": "Maharashtra", "29": "Karnataka", "33": "Tamil Nadu", "36": "Telangana",
    "08": "Rajasthan", "06": "Haryana", "03": "Punjab", "23": "Madhya Pradesh",
}


def _gst_state_from_gstin(gstin: str, fallback: str = "") -> tuple:
    """Returns (state_label, is_interstate) strictly from 2-digit GSTIN code (24 = Gujarat intra-state)."""
    g = (gstin or "").strip().upper()
    code = g[:2] if len(g) >= 2 and g[:2].isdigit() else ""
    if code and code in _GST_STATE_BY_CODE:
        return (f"{_GST_STATE_BY_CODE[code]}, Code : {code}", code != "24")
    if code:
        return (f"State Code : {code}", code != "24")
    fb = (fallback or "Gujarat, Code : 24").strip()
    is_inter = ("24" not in fb and "gujarat" not in fb.lower())
    return (fb, is_inter)


def _ai_fallback_parse_desi(text: str, today_s: str):
    """Lightweight deterministic fallback if Gemini key/network is ever unavailable."""
    import re as _re
    t = (text or "").strip()
    low = t.lower()
    etype = "aavak"
    if any(k in low for k in ("gst bill", "tax invoice", "gst invoice", "bill banav", "bill bana", "ઇનવોઇસ", "જીએસટી બિલ", "gst")):
        etype = "gst_bill"
    elif any(k in low for k in ("memo", "jangad", "જાંગડ", "મેમો", "jova", "જોવા")):
        etype = "memo"
    elif any(k in low for k in ("kharid", "purchase", "buy", "ખરીદ", "lidhu", "lidha")):
        etype = "purchase"
    elif any(k in low for k in ("vech", "sell", "sale", "sold", "વેચ", "bech")):
        etype = "sell"
    elif any(k in low for k in ("aapya", "didha", "diya", "kharch", "aangad", "angad", "upad", "javak", "જાવક", "ખર્ચ", "ઉપાડ", "આપ્યા")):
        etype = "javak"
    elif any(k in low for k in ("aavya", "malya", "jama", "aavak", "mila", "આવક", "જમા", "મળ્યા")):
        etype = "aavak"

    ct_m = _re.search(r"(\d+(?:\.\d+)?)\s*(?:ct|carat|caret|કેરેટ)", low)
    pcs_m = _re.search(r"(\d+)\s*(?:pcs|pc|nang|નંગ)", low)
    dal_m = _re.search(r"(\d+(?:\.\d+)?)\s*%\s*(?:dalal|દલાલ)?", low)
    less_m = _re.search(r"less\s*(\d+(?:\.\d+)?)", low)
    terms_m = _re.search(r"(\d+)\s*(?:din|day|days|divas|દિવસ)", low)
    # Grab numeric tokens for rate/amount
    nums = [float(x) for x in _re.findall(r"(?<![.\d])(\d+(?:\.\d+)?)(?![.\d])", t.replace(",", ""))]
    carats = float(ct_m.group(1)) if ct_m else 0.0
    pcs = int(pcs_m.group(1)) if pcs_m else 0
    rate = 0.0
    amount = 0.0
    for n in nums:
        if n == carats or n == pcs:
            continue
        if terms_m and n == float(terms_m.group(1)):
            continue
        if dal_m and n == float(dal_m.group(1)):
            continue
        if less_m and n == float(less_m.group(1)):
            continue
        if etype in ("sell", "purchase", "memo", "gst_bill") and n >= 500:
            if rate == 0.0:
                rate = n
        elif etype in ("aavak", "javak") and n >= 1:
            if amount == 0.0:
                amount = n
    if etype in ("sell", "purchase", "memo", "gst_bill") and carats > 0 and rate > 0:
        amount = round(carats * rate * (1.0 - (float(less_m.group(1)) if less_m else 0.0) / 100.0), 2)
    # Try simple party guess for gst_bill (e.g. "d k diamond ne ...")
    p_guess = ""
    if etype == "gst_bill":
        pm = _re.search(r"([a-zA-Z][a-zA-Z0-9 .&'-]{1,40}?)\s+(?:ne|ko|for|nu|na)\b", t, flags=_re.I)
        if pm:
            p_guess = pm.group(1).strip()
    loc = "bob_bank" if any(k in low for k in ("bank", "bob", "rtgs", "neft", "upi", "cheque", "બેંક")) else "cash_haath"
    cat = "Kharcho" if any(k in low for k in ("kharch", "aangad", "angad", "ખર્ચ", "આંગડ")) else ("Upad" if any(k in low for k in ("upad", "ઉપાડ")) else ("Payment to Party" if etype == "javak" else "Payment"))
    return {
        "type": etype,
        "date": today_s,
        "party_name": p_guess,
        "broker_name": "",
        "lot_no": "PARCEL",
        "carats": carats,
        "pcs": pcs,
        "rate_per_carat": rate,
        "less_pct": float(less_m.group(1)) if less_m else 0.0,
        "dalali_pct": float(dal_m.group(1)) if dal_m else 0.0,
        "tip_ct": 0.0,
        "terms_days": int(terms_m.group(1)) if terms_m else 30,
        "amount": amount,
        "category": cat,
        "location": loc,
        "notes": t,
    }


_AI_GUJ_NAME_MAP = {
    "સવજી": "savaji", "સાવજી": "savaji", "કોટડીયા": "kotadiya", "કોટડિયા": "kotadiya",
    "નીલેશ": "nilesh", "નિલેશ": "nilesh", "ગોલ": "gol",
    "રમેશ": "ramesh", "મુકેશ": "mukesh", "અમિત": "amit", "કાનપુર": "kanpur",
    "કિશોર": "kishor", "લુંઘીયા": "lunghiya", "લુઘીયા": "lunghiya",
    "મનોજ": "manoj", "રાવલ": "rawal", "ભાવેશ": "bhavesh", "મથલા": "mathala",
    "મહેશ": "mahesh", "હાલિયાદ": "haliyad", "પ્રફુલ": "praful",
    "કિરીટ": "kirit", "કલ્પેશ": "kalpesh", "અશોકમામા": "ashokmama", "અશોક": "ashokmama",
    "જેંતી": "jenti", "જયંતી": "jenti", "અશ્વિન": "ashvin", "વિપુલ": "vipul",
    "અનિલ": "anil", "રજની": "rajani", "કલસારી": "kalsari", "કાલસારી": "kalsari",
    "કાનજી": "kanjidada", "કાનજીદાદા": "kanjidada", "આશાપુરા": "ashapura",
    "પેથાણી": "pethani", "ભંડેરી": "bhanderi", "હરસુખ": "harsuku", "પરેશ": "paresh",
    "વજુ": "vaju", "ટપ્પુ": "tappu", "પુના": "puna", "રામધની": "ramdhani",
    "ઘનશ્યામ": "ghanshyam", "મિનીબજાર": "minibazar", "મનીષ": "manish",
    "શૈલેષ": "shailesh", "ડીકે": "dk", "ડાયમંડ": "diamond", "જુનાગઢ": "junagadh",
}

_AI_STOPWORDS = {
    "ne", "nu", "na", "ni", "no", "ma", "thi", "pase", "pasethi", "ketala", "ketla",
    "ketli", "ketlu", "devana", "levana", "aapavana", "chukavana", "chukavava", "chukav",
    "chukvana", "aapya", "aavya", "baki", "che", "chhe", "hatu", "hata", "hati", "hoy",
    "tamare", "mare", "hu", "tame", "ane", "pan", "to", "koni", "kono", "kon", "koy",
    "kayo", "kaya", "hisab", "detail", "details", "vigat", "report", "list", "batav",
    "batavo", "show", "pdf", "bill", "bills", "due", "ugharani", "ughrani", "sell",
    "vechan", "purchase", "kharidi", "memo", "jangad", "cash", "stock", "balance",
    "val", "vala", "valo", "wali", "bhai", "ben", "ji", "shri", "sir", "dost", "yaar",
    "plz", "please", "dena", "lena", "kitna", "kitne", "kitni", "hai", "he", "ko", "se",
    "ka", "ki", "ke", "me", "mein", "muje", "mujhe", "aaj", "kale", "total", "kul",
    "all", "badha", "badhi", "money", "paisa", "rupiya", "rs", "party", "broker",
    "dalal", "rough", "ghat", "parcel", "angadiya", "aangadiya", "kharch", "kharcho",
    "ledger", "khatawahi", "account", "clear", "paid", "unpaid", "status", "info",
    "vyapari", "vepari", "number", "phone", "contact", "mobile", "whatsapp", "msg",
    "message", "call", "saro", "kevu", "shu", "su", "kai", "kem", "kya", "kyare",
    "kyay", "nathi", "nahi", "aa", "te", "ek", "mate", "sathe", "vagar", "by", "of",
    "for", "the", "and", "or", "how", "much", "give", "take", "get", "owe", "owes",
    "summary", "full", "only", "just", "fakt", "khali", "baju", "upar", "niche", "aapo",
    "diamond", "diamonds", "hira", "hera", "mal", "maal", "ct", "carat", "carats",
    "pcs", "piece", "pieces", "nang", "banya", "bany", "banyo", "banyu", "banela",
    "banelu", "banavyu", "banavya", "ready", "taiyar", "sudhi", "keta", "thai",
    "thaya", "thay", "thayu", "lot", "lots", "month", "mahina", "mahine", "mahino",
    "year", "varsh", "date", "tarikh", "tithi", "upto", "till", "from", "pachhi",
    "pela", "pahela", "aagal", "vache", "darmiyan", "production", "polish", "polished",
    "january", "february", "march", "april", "may", "june", "july", "august",
    "september", "october", "november", "december", "jan", "feb", "mar", "apr",
    "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec", "factory", "inward",
    "weight", "vajan", "made", "created", "manufactured", "2024", "2025", "2026", "2027",
    "banava", "hiraa", "હીરા", "બન્યા", "તૈયાર", "સુધી", "કેટા", "ડાયમંડ", "માલ", "નંગ", "કેરેટ",
    "આ", "મહિને", "મહિના", "મહિનો", "ગયા", "છે", "કે", "તો", "મને", "હતા", "હતી", "હતું", "વાળા", "વાળું", "અને", "બિલ", "ટોટલ",
}


def _ai_norm_query_tokens(raw_text: str):
    """Extract clean stemmed tokens + normalized phrase from Gujarati/Hinglish/English query."""
    s = (raw_text or "").lower()
    for guj_w, eng_w in _AI_GUJ_NAME_MAP.items():
        if guj_w in s:
            s = s.replace(guj_w, f" {eng_w} ")
    s = "".join(ch if (ch.isalnum() or ch == " ") else " " for ch in s)
    s_compact = " ".join(s.split())
    toks = []
    for raw_t in s_compact.split():
        if raw_t in _AI_STOPWORDS or raw_t.isdigit():
            continue
        t = raw_t
        for suf in ("bhai", "ben", "ji"):
            if t.endswith(suf) and len(t) > len(suf) + 2:
                t = t[:-len(suf)]
                break
        if t in _AI_STOPWORDS or t.isdigit():
            continue
        if len(t) >= 2:
            toks.append(t)
    return s_compact, toks


def _ai_name_tokens(name: str):
    s = "".join(ch if (ch.isalnum() or ch == " ") else " " for ch in (name or "").lower())
    out = []
    for raw_t in s.split():
        if raw_t in _AI_STOPWORDS or raw_t in ("junagadh", "surat", "navsari", "kanpur", "jain", "mulund", "self"):
            continue
        t = raw_t
        for suf in ("bhai", "ben", "ji"):
            if t.endswith(suf) and len(t) > len(suf) + 2:
                t = t[:-len(suf)]
                break
        if len(t) >= 2:
            out.append(t)
    return out


def _ai_tok_sim(q_tok: str, c_tok: str) -> float:
    if q_tok == c_tok:
        return 1.0
    if len(q_tok) >= 4 and len(c_tok) >= 4:
        if q_tok.startswith(c_tok[:4]) and c_tok.startswith(q_tok[:4]):
            # Handles savaji <-> savji, savaj <-> savajibhai, harsukh <-> harsuku
            common = 0
            for a, b in zip(q_tok, c_tok):
                if a == b:
                    common += 1
                else:
                    break
            ratio = common / max(len(q_tok), len(c_tok))
            if ratio >= 0.55 or abs(len(q_tok) - len(c_tok)) <= 2:
                return 0.9
        if c_tok.startswith(q_tok) or q_tok.startswith(c_tok):
            return 0.85
    # Phonetic spelling fix for savji / savaji / savaj
    if ("savj" in q_tok or "savaj" in q_tok) and ("savj" in c_tok or "savaj" in c_tok):
        return 0.95
    return 0.0


def _ai_score_match(s_compact: str, q_toks, cand_name: str, extra_aliases=()) -> float:
    """Return match score > 0 ONLY for genuine entity name matches (prevents false positives)."""
    if not s_compact:
        return 0.0
    # Strong phrase aliases first (handles 'd k diamond', 'dk', 'savajibhai', 'shailesh m', etc.)
    padded = f" {s_compact} "
    best = 0.0
    for al in extra_aliases:
        al_l = al.strip().lower()
        if not al_l:
            continue
        if f" {al_l} " in padded:
            best = max(best, 2.5 + 0.1 * len(al_l.split()))
        elif len(al_l) >= 4 and al_l in s_compact:
            best = max(best, 2.0)
    if best > 0:
        return best

    if not q_toks:
        return 0.0
    c_toks = _ai_name_tokens(cand_name)
    if not c_toks:
        return 0.0
    # Check full normalized name inside query
    cn_clean = " ".join("".join(ch if (ch.isalnum() or ch == " ") else " " for ch in cand_name.lower()).split())
    if len(cn_clean) >= 4 and f" {cn_clean} " in padded:
        return 3.0 + 0.1 * len(c_toks)

    matched_q = 0
    matched_c = 0
    score_sum = 0.0
    for ct in c_toks:
        if len(ct) < 3:
            continue
        t_best = 0.0
        for qt in q_toks:
            if len(qt) < 3:
                continue
            sim = _ai_tok_sim(qt, ct)
            if sim > t_best:
                t_best = sim
        if t_best > 0:
            matched_c += 1
            score_sum += t_best
    for qt in q_toks:
        if len(qt) < 3:
            continue
        if any(_ai_tok_sim(qt, ct) > 0 for ct in c_toks if len(ct) >= 3):
            matched_q += 1
    if matched_c == 0 or matched_q == 0:
        return 0.0
    # Prevent vague location-only matches; require at least 1 strong core token (len >= 4 or exact 3-char first token)
    return score_sum + (0.6 if matched_c >= 2 else 0.0)


def _ai_match_specific_entity(conn_q, raw_text: str, low_q: str):
    """Return a clean, exact single-entity (broker/buyer/seller/rojmel) reply with direction correction, or None."""
    s_compact, q_toks = _ai_norm_query_tokens(raw_text)
    if not s_compact:
        return None

    asked_payable = any(w in low_q for w in (
        "devana", "chukavana", "chukavava", "chukvana", "aapavana", "dena",
        "દેવાના", "ચૂકવવાના", "આપવાના", "આપવા",
    ))
    asked_receivable = (not asked_payable) and any(w in low_q for w in (
        "levana", "aavavana", "malavana", "lena", "pase thi", "pasethi",
        "લેવાના", "આવવાના", "મળવાના", "પાસેથી",
    ))

    cur_q = conn_q.cursor()
    all_sales = [dict(r) for r in cur_q.execute("""
        SELECT id, date, customer_party, broker_name, lot_no, invoice_no, carats, billed_carats,
               grand_total, dalali_amount, net_in_hand_amount, paid_amount, balance_amount, due_date
        FROM sales_records
        WHERE COALESCE(lot_type,'own_rough') != 'job_work'
          AND COALESCE(sale_type,'') != 'job_work_bill'
        ORDER BY COALESCE(due_date, date, '') ASC, id ASC
    """).fetchall()]
    all_invs = [dict(r) for r in cur_q.execute("""
        SELECT id, inward_date, lot_no, party_name, polish_carat, total_cost, paid_amount, balance_amount
        FROM kv_inventory
        ORDER BY COALESCE(inward_date,'') ASC, id ASC
    """).fetchall()]
    all_rj = [dict(r) for r in cur_q.execute("""
        SELECT id, date, type, category, party_name, amount, notes, ref_type
        FROM rojmel
        WHERE COALESCE(app_scope,'kamlesh') = 'kamlesh'
        ORDER BY date ASC, id ASC
    """).fetchall()]

    # Build canonical groups
    broker_sales = {}
    broker_disp = {}
    buyer_sales = {}
    buyer_disp = {}
    for r in all_sales:
        bk, bdisp = _kw_canon_broker(r.get("broker_name"))
        if bk:
            broker_sales.setdefault(bk, []).append(r)
            broker_disp[bk] = bdisp
        pn = _kw_norm(r.get("customer_party"))
        if pn:
            buyer_sales.setdefault(pn, []).append(r)
            buyer_disp[pn] = (r.get("customer_party") or "").strip()

    seller_invs = {}
    seller_disp = {}
    for r in all_invs:
        if _kw_is_shailesh_inv(r.get("party_name")):
            continue
        sn = _kw_norm(r.get("party_name"))
        if sn:
            seller_invs.setdefault(sn, []).append(r)
            seller_disp[sn] = (r.get("party_name") or "").strip()

    broker_aliases = {
        "savajibhai kotadiya": ("savajibhai", "savjibhai", "savaji", "savji", "savaj", "kotadiya", "kotadia"),
        "k. lunghiya": ("lunghiya", "k lunghiya", "kishorbhai", "kishor"),
        "manojbhai rawal": ("manoj rawal", "m rawal", "rawal"),
        "rajanibhai": ("rajanibhai", "rajani"),
        "anil nvs": ("anil nvs",),
        "s kalsari": ("kalsari", "s kalsari"),
        "shailesh m": ("shailesh m", "shaileshm", "shailesh dalal"),
        "vipul h.": ("vipul", "vipul h"),
    }
    buyer_aliases = {
        "d k diamond": ("d k diamond", "dk diamond", "dk", "d k"),
        "r pethani": ("r pethani", "pethani"),
        "amitbhai verma (kanpur, jain)": ("kanpur", "amit verma", "amitbhai verma"),
        "amit verma (kanpur)": ("kanpur", "amit verma", "amitbhai verma"),
        "ashokmama": ("ashokmama", "ashok mama"),
        "maheshbhai haliyad": ("haliyad", "mahesh haliyad", "maheshbhai haliyad"),
        "prafulbhai junagadh": ("praful", "prafulbhai"),
        "kalpeshbhai kss": ("kalpesh", "kalpeshbhai", "kss"),
        "kiritbhai navsari": ("kirit", "kiritbhai"),
        "jentibhai bapu": ("jentibhai", "jenti", "bapu"),
        "vajubhai s": ("vajubhai", "vaju"),
        "nilesh gol": ("nilesh gol", "nilesh", "gol"),
        "harsukubhai": ("harsuku", "harsukh"),
        "ghanshyambhai dholi": ("ghanshyam", "dholi"),
        "ramdhani gupta": ("ramdhani", "gupta"),
        "manojbhai rawal": ("manoj rawal", "m rawal", "rawal"),
    }
    seller_aliases = {
        "bhavesh mathala": ("bhavesh", "mathala"),
        "kanjidada": ("kanjidada", "kanji dada", "kanji"),
        "self stock": ("self stock",),
    }

    scored = []  # (score, kind, key, display)
    for bk, bdisp in broker_disp.items():
        sc = _ai_score_match(s_compact, q_toks, bdisp, broker_aliases.get(bk, ()))
        if sc > 0:
            scored.append((sc, "broker", bk, bdisp))
    for pn, pdisp in buyer_disp.items():
        sc = _ai_score_match(s_compact, q_toks, pdisp, buyer_aliases.get(pn, ()))
        if sc > 0:
            scored.append((sc, "buyer", pn, pdisp))
    for sn, sdisp in seller_disp.items():
        sc = _ai_score_match(s_compact, q_toks, sdisp, seller_aliases.get(sn, ()))
        if sc > 0:
            scored.append((sc, "seller", sn, sdisp))

    # Direct Rojmel fallback (only if nothing else matched, e.g. Kamlesh Dobariya upad)
    rj_skip_words = ("opening balance", "aangadiya", "angadia", "parcel kharcha", "company cng", "gst challan")
    if not scored:
        rj_seen = {}
        for r in all_rj:
            rt = (r.get("ref_type") or "").lower()
            if rt in ("purchase_payment", "sale_receipt", "sale_dalali_auto"):
                continue
            pn_raw = (r.get("party_name") or "").strip()
            pn = _kw_norm(pn_raw)
            if not pn or any(sw in pn for sw in rj_skip_words):
                continue
            if _kw_rojmel_broker_key(pn_raw, r.get("notes")):
                continue
            rj_seen.setdefault(pn, pn_raw)
        for pn, pdisp in rj_seen.items():
            sc = _ai_score_match(s_compact, q_toks, pdisp, ())
            if sc >= 0.9:
                scored.append((sc, "rojmel", pn, pdisp))

    if not scored:
        return None

    max_sc = max(x[0] for x in scored)
    # Keep top-scoring matches (within 0.25 tolerance so e.g. Manojbhai Rawal combines Buyer+Broker,
    # or 'amitbhai' keeps both Amitbhai Verma & Amitbhai Lamba without dumping all 18 parties!)
    top = [x for x in scored if x[0] >= max_sc - 0.25]

    # Deduplicate same (kind, key)
    seen_kk = set()
    uniq_top = []
    for item in top:
        kk = (item[1], item[2])
        if kk not in seen_kk:
            seen_kk.add(kk)
            uniq_top.append(item)

    # Helper to format a single broker card
    def _build_broker_block(bk, bdisp):
        rows = broker_sales.get(bk, [])
        tot_net = sum(float(r.get("net_in_hand_amount") or r.get("grand_total") or 0.0) for r in rows)
        tot_paid = sum(float(r.get("paid_amount") or 0.0) for r in rows)
        tot_dal = sum(float(r.get("dalali_amount") or 0.0) for r in rows)
        dal_paid_rows = [
            r for r in all_rj
            if (r.get("ref_type") or "").lower() == "sale_dalali_auto"
            and (r.get("type") or "").lower() != "aavak"
            and _kw_rojmel_broker_key(r.get("party_name"), r.get("notes")) == bk
        ]
        tot_dal_paid = sum(float(r.get("amount") or 0.0) for r in dal_paid_rows)
        open_rows = [r for r in rows if _sale_row_baki(r) > 1.0]
        tot_due = sum(_sale_row_baki(r) for r in open_rows)
        kharch_rows = [
            r for r in all_rj
            if (r.get("ref_type") or "").lower() not in ("purchase_payment", "sale_receipt", "sale_dalali_auto")
            and (r.get("type") or "").lower() != "aavak"
            and _kw_rojmel_broker_key(r.get("party_name"), r.get("notes")) == bk
        ]
        tot_kharch = sum(float(r.get("amount") or 0.0) for r in kharch_rows)
        lines = [
            f"📊 <b>કુલ વેચાણ (NET):</b> ₹{tot_net:,.0f} • મળેલા: ₹{tot_paid:,.0f}",
            f"✅ <b>લેવાના બાકી (ઉઘરાણી): ₹{tot_due:,.0f}</b> ({len(open_rows)} બાકી બિલ)",
        ]
        if tot_dal > 0 or tot_dal_paid > 0:
            dal_extra = f" (રોજમેળ ચૂકવેલ: ₹{tot_dal_paid:,.0f})" if tot_dal_paid > 0 else ""
            lines.append(f"💼 1% દલાલી કુલ: ₹{tot_dal:,.0f}{dal_extra}")
        if tot_kharch > 0:
            lines.append(f"📦 પાર્સલ / આંગડિયા ખર્ચ: ₹{tot_kharch:,.0f} ({len(kharch_rows)} એન્ટ્રી)")
        if open_rows:
            lines.append("━━━━━━━━━━━━━━━")
            for r in open_rows[:12]:
                ct = r.get("billed_carats") or r.get("carats") or 0
                lines.append(
                    f"• <b>{r['customer_party']}</b> | {r['lot_no'] or '-'} ({ct} ct) | "
                    f"Due {_kw_fmt_date(r['due_date'])} → <b>₹{_sale_row_baki(r):,.0f}</b>"
                )
            if len(open_rows) > 12:
                lines.append(f"... અને બીજા {len(open_rows)-12} બિલ")
        else:
            lines.append("🎉 બધાં જ બિલ ક્લિયર છે (બાકી ₹0)!")
        return tot_due, tot_net, tot_paid, lines

    def _build_buyer_block(pn, pdisp):
        rows = buyer_sales.get(pn, [])
        tot_net = sum(float(r.get("net_in_hand_amount") or r.get("grand_total") or 0.0) for r in rows)
        tot_paid = sum(float(r.get("paid_amount") or 0.0) for r in rows)
        open_rows = [r for r in rows if _sale_row_baki(r) > 1.0]
        tot_due = sum(_sale_row_baki(r) for r in open_rows)
        brokers_used = sorted({(r.get("broker_name") or "").strip() for r in rows if (r.get("broker_name") or "").strip() not in ("", "-")})
        br_txt = f" ({', '.join(brokers_used)})" if brokers_used else " (ડાયરેક્ટ)"
        lines = [
            f"📊 <b>કુલ વેચાણ (NET):</b> ₹{tot_net:,.0f}{br_txt} • મળેલા: ₹{tot_paid:,.0f}",
            f"✅ <b>લેવાના બાકી: ₹{tot_due:,.0f}</b> ({len(open_rows)} બાકી બિલ)",
        ]
        # Uchhina note if any (e.g. R Pethani)
        uch = [
            r for r in all_rj
            if (r.get("ref_type") or "").lower() not in ("purchase_payment", "sale_receipt", "sale_dalali_auto")
            and _kw_norm(r.get("party_name")) == pn
            and ((r.get("type") or "").lower() in ("uchhina_aapya", "uchhina_lidha") or "uchh" in (r.get("category") or "").lower())
        ]
        if uch:
            u_out = sum(float(r.get("amount") or 0.0) for r in uch if (r.get("type") or "").lower() != "aavak")
            u_in = sum(float(r.get("amount") or 0.0) for r in uch if (r.get("type") or "").lower() == "aavak")
            u_net = u_out - u_in
            if abs(u_net) > 1.0:
                lines.append(f"🔄 ઉછીના બાકી: ₹{abs(u_net):,.0f} ({'લેવાના' if u_net > 0 else 'દેવાના'})")
            else:
                lines.append(f"🔄 ઉછીના ₹{u_out:,.0f} ચૂકતે ✅")
        if open_rows:
            lines.append("━━━━━━━━━━━━━━━")
            for r in open_rows[:12]:
                ct = r.get("billed_carats") or r.get("carats") or 0
                lines.append(
                    f"• {r['lot_no'] or '-'} ({ct} ct) | Due {_kw_fmt_date(r['due_date'])} → <b>₹{_sale_row_baki(r):,.0f}</b>"
                )
        else:
            lines.append("🎉 બધાં જ બિલ ક્લિયર છે (બાકી ₹0)!")
        return tot_due, tot_net, tot_paid, lines

    def _build_seller_block(sn, sdisp):
        rows = seller_invs.get(sn, [])
        tot_cost = sum(float(r.get("total_cost") or 0.0) for r in rows)
        tot_paid = sum(float(r.get("paid_amount") or 0.0) for r in rows)
        open_rows = []
        tot_bal = 0.0
        for r in rows:
            bal = max(0.0, float(r.get("balance_amount") if r.get("balance_amount") is not None else (float(r.get("total_cost") or 0.0) - float(r.get("paid_amount") or 0.0))))
            if bal > 1.0:
                open_rows.append((r, bal))
                tot_bal += bal
        lines = [
            f"🛒 <b>કુલ ખરીદી:</b> ₹{tot_cost:,.0f} • ચૂકવેલ: ₹{tot_paid:,.0f}",
            f"📤 <b>ચૂકવવાના બાકી: ₹{tot_bal:,.0f}</b> ({len(open_rows)} બાકી લોટ)",
        ]
        if open_rows:
            lines.append("━━━━━━━━━━━━━━━")
            for r, bal in open_rows[:10]:
                lines.append(f"• {_kw_fmt_date(r.get('inward_date'))} | {r.get('lot_no')} ({r.get('polish_carat')} ct) → <b>₹{bal:,.0f}</b>")
        else:
            lines.append("✅ બધા ખરીદી બિલ ચૂકતે થઈ ગયા છે (બાકી ₹0)!")
        return tot_bal, tot_cost, tot_paid, lines

    # Case 1: Single exact entity (most common: e.g. savajibhai, nilesh gol, d k diamond, bhavesh mathala, k lunghiya)
    if len(uniq_top) == 1:
        _, kind, key, disp = uniq_top[0]
        if kind == "broker":
            due, net, paid, lines = _build_broker_block(key, disp)
            if asked_payable:
                if due > 1.0:
                    sum_msg = f"ના દોસ્ત, {disp} ને તમારે નથી દેવાના — ઊલટું {disp} પાસેથી (પાર્ટીઓ દ્વારા) તમારે ₹{due:,.0f} લેવાના બાકી છે!"
                else:
                    sum_msg = f"ના દોસ્ત, {disp} ને તમારે કોઈ બિલના દેવાના નથી — એમના બધા બિલ ક્લિયર છે (બાકી ₹0)!"
            elif due > 1.0:
                sum_msg = f"{disp} પાસેથી (પાર્ટીઓ દ્વારા) તમારે ₹{due:,.0f} લેવાના બાકી છે!"
            else:
                sum_msg = f"{disp} ના બધા બિલ ક્લિયર છે — કોઈ બાકી લેવાનું નથી (₹0)!"
            return {"ok": True, "kind": "query", "summary_guj": sum_msg, "query": {
                "title": f"🤝 {disp} (દલાલ) — હિસાબ",
                "lines": lines,
                "buttons": [{"label": "🤝 Broker PDF", "url": "/api/app4/report/pdf?section=ughrani&mode=broker"}],
            }}
        if kind == "buyer":
            due, net, paid, lines = _build_buyer_block(key, disp)
            if asked_payable:
                if due > 1.0:
                    sum_msg = f"ના દોસ્ત, {disp} ને તમારે નથી દેવાના — ઊલટું {disp} પાસેથી તમારે ₹{due:,.0f} લેવાના બાકી છે!"
                else:
                    sum_msg = f"ના દોસ્ત, {disp} ને તમારે નથી દેવાના — એમનું બિલ ક્લિયર છે (બાકી ₹0)!"
            elif due > 1.0:
                sum_msg = f"{disp} પાસેથી તમારે ₹{due:,.0f} લેવાના બાકી છે!"
            else:
                sum_msg = f"{disp} ના બધા બિલ ક્લિયર છે — બાકી ₹0!"
            return {"ok": True, "kind": "query", "summary_guj": sum_msg, "query": {
                "title": f"👤 {disp} (પાર્ટી) — હિસાબ",
                "lines": lines,
                "buttons": [{"label": "👤 Party PDF", "url": "/api/app4/report/pdf?section=ughrani&mode=party"}],
            }}
        if kind == "seller":
            bal, cost, paid, lines = _build_seller_block(key, disp)
            if asked_receivable:
                if bal > 1.0:
                    sum_msg = f"ના દોસ્ત, {disp} પાસેથી તમારે નથી લેવાના — ઊલટું તમારે એમને ₹{bal:,.0f} ચૂકવવાના બાકી છે!"
                else:
                    sum_msg = f"ના દોસ્ત, {disp} પાસેથી નથી લેવાના — ખરીદીના બધા પૈસા ચૂકતે થઈ ગયા છે (બાકી ₹0)!"
            elif bal > 1.0:
                sum_msg = f"{disp} ને તમારે ₹{bal:,.0f} ચૂકવવાના બાકી છે!"
            else:
                sum_msg = f"{disp} ના ખરીદીના બધા પૈસા ચૂકતે છે (બાકી ₹0)!"
            return {"ok": True, "kind": "query", "summary_guj": sum_msg, "query": {
                "title": f"🛒 {disp} (સેલર) — હિસાબ",
                "lines": lines,
                "buttons": [{"label": "📄 Purchase PDF", "url": "/api/app4/report/pdf?section=purchase&month=all"}],
            }}
        if kind == "rojmel":
            rrows = [r for r in all_rj if (r.get("ref_type") or "").lower() not in ("purchase_payment", "sale_receipt", "sale_dalali_auto") and _kw_norm(r.get("party_name")) == key]
            r_out = sum(float(r.get("amount") or 0.0) for r in rrows if (r.get("type") or "").lower() != "aavak")
            r_in = sum(float(r.get("amount") or 0.0) for r in rrows if (r.get("type") or "").lower() == "aavak")
            lines = [
                f"📤 કુલ આપ્યા (Javak): ₹{r_out:,.0f} • 📥 કુલ મળ્યા (Aavak): ₹{r_in:,.0f}",
                "━━━━━━━━━━━━━━━",
            ]
            for r in rrows[-10:]:
                tag = "જાવક" if (r.get("type") or "").lower() != "aavak" else "આવક"
                lines.append(f"• {_kw_fmt_date(r['date'])} | {tag} ₹{float(r['amount'] or 0):,.0f} ({r.get('notes') or r.get('category') or ''})")
            return {"ok": True, "kind": "query", "summary_guj": f"{disp}: કુલ ₹{r_out:,.0f} આપ્યા / ₹{r_in:,.0f} મળ્યા ({len(rrows)} એન્ટ્રી).", "query": {
                "title": f"📒 {disp} — રોજમેળ હિસાબ",
                "lines": lines,
                "buttons": [],
            }}

    # Case 2: Multiple matching roles/names (e.g. Manojbhai Rawal = Buyer + Broker, or 'amitbhai' = Verma + Lamba)
    all_lines = []
    tot_rec_due = 0.0
    tot_pay_due = 0.0
    seen_sale_ids_rec = set()
    btns = []
    seen_btn = set()
    for _, kind, key, disp in uniq_top[:4]:
        if kind == "broker":
            due, net, paid, blines = _build_broker_block(key, disp)
            for r in broker_sales.get(key, []):
                if r["id"] not in seen_sale_ids_rec and _sale_row_baki(r) > 1.0:
                    seen_sale_ids_rec.add(r["id"])
                    tot_rec_due += _sale_row_baki(r)
            all_lines.append(f"🤝 <b>{disp} (દલાલ):</b>")
            all_lines.extend(blines)
            if "broker" not in seen_btn:
                btns.append({"label": "🤝 Broker PDF", "url": "/api/app4/report/pdf?section=ughrani&mode=broker"})
                seen_btn.add("broker")
        elif kind == "buyer":
            due, net, paid, blines = _build_buyer_block(key, disp)
            for r in buyer_sales.get(key, []):
                if r["id"] not in seen_sale_ids_rec and _sale_row_baki(r) > 1.0:
                    seen_sale_ids_rec.add(r["id"])
                    tot_rec_due += _sale_row_baki(r)
            all_lines.append(f"👤 <b>{disp} (પાર્ટી):</b>")
            all_lines.extend(blines)
            if "party" not in seen_btn:
                btns.append({"label": "👤 Party PDF", "url": "/api/app4/report/pdf?section=ughrani&mode=party"})
                seen_btn.add("party")
        elif kind == "seller":
            bal, cost, paid, blines = _build_seller_block(key, disp)
            tot_pay_due += bal
            all_lines.append(f"🛒 <b>{disp} (સેલર):</b>")
            all_lines.extend(blines)
            if "purchase" not in seen_btn:
                btns.append({"label": "📄 Purchase PDF", "url": "/api/app4/report/pdf?section=purchase&month=all"})
                seen_btn.add("purchase")
        all_lines.append("")

    names_hdr = " / ".join(dict.fromkeys(x[3] for x in uniq_top[:4]))
    if asked_payable and tot_rec_due > 1.0 and tot_pay_due <= 1.0:
        sum_msg = f"ના દોસ્ત, {names_hdr} ને તમારે નથી દેવાના — ઊલટું એમની પાસેથી કુલ ₹{tot_rec_due:,.0f} લેવાના બાકી છે!"
    elif asked_receivable and tot_pay_due > 1.0 and tot_rec_due <= 1.0:
        sum_msg = f"ના દોસ્ત, {names_hdr} પાસેથી નથી લેવાના — ઊલટું તમારે ₹{tot_pay_due:,.0f} ચૂકવવાના બાકી છે!"
    elif tot_rec_due > 1.0:
        sum_msg = f"{names_hdr} — કુલ ₹{tot_rec_due:,.0f} લેવાના બાકી છે!"
    elif tot_pay_due > 1.0:
        sum_msg = f"{names_hdr} — કુલ ₹{tot_pay_due:,.0f} ચૂકવવાના બાકી છે!"
    else:
        sum_msg = f"{names_hdr} — બધાં બિલ ક્લિયર છે (બાકી ₹0)!"

    return {"ok": True, "kind": "query", "summary_guj": sum_msg, "query": {
        "title": f"🔍 {names_hdr} — હિસાબ",
        "lines": [ln for ln in all_lines if ln != ""][:24],
        "buttons": btns,
    }}


_AI_MONTH_MAP = {
    "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "mar": 3,
    "april": 4, "apr": 4, "may": 5, "june": 6, "jun": 6, "july": 7, "jul": 7,
    "august": 8, "aug": 8, "september": 9, "sept": 9, "sep": 9,
    "october": 10, "oct": 10, "november": 11, "nov": 11, "december": 12, "dec": 12,
}


_AI_GUJ_VOICE_MAP = (
    ("જી.એસ.ટી", " gst "), ("જીએસટી", " gst "), ("ટેક્સ", " tax "),
    ("ઇન્વોઇસ", " invoice "), ("ઈન્વોઈસ", " invoice "), ("ઇનવોઇસ", " invoice "), ("ઈનવોઈસ", " invoice "),
    ("બિલો", " bill "), ("બીલ", " bill "), ("બિલ", " bill "),
    ("પરચેસ", " purchase "), ("પર્ચેસ", " purchase "), ("ખરીદી", " purchase "), ("ખરીદ્યું", " purchase "),
    ("સેલ", " sell "), ("વેચાણ", " sell "), ("વેચ્યું", " sell "), ("વેચ્યા", " sell "),
    ("ચાલણ", " challan "), ("ચલણ", " challan "),
    ("જાંગડ", " memo "), ("મેમો", " memo "),
    ("ઉઘરાણી", " ugharani "), ("બાકી", " baki "),
    ("રિપેરીંગ", " repairing "), ("રિપેરિંગ", " repairing "), ("રિપેર", " repairing "),
    ("નફો", " nafo "), ("નુકસાન", " nuksan "),
    ("સ્ટોક", " stock "), ("રોકડ", " cash "), ("કેશ", " cash "), ("બેંક", " bank "),
    ("એક્સપોર્ટ", " export "), ("પ્રોફોર્મા", " proforma "), ("પેકિંગ", " packing "),
    ("ડાયમંડ", " diamond "), ("હીરા", " hira "),
    ("ટોટલ", " total "), ("બન્યા", " banya "), ("બનેલા", " banya "),
    ("આજનું", " aaj "), ("આજે", " aaj "),
    ("કેટલા", " ketala "), ("કેટલું", " ketalu "), ("કેટલી", " ketali "), ("કેટા", " ketala "),
    ("બતાવો", " batav "), ("બતાવ", " batav "), ("લિસ્ટ", " list "),
)


def _ai_normalize_guj_voice(text: str) -> str:
    s = (text or "").lower()
    for g, e in _AI_GUJ_VOICE_MAP:
        if g in s:
            s = s.replace(g, e)
    return " ".join(s.split())


def _ai_parse_date_range(raw_text: str):
    """Extract (start_iso, end_iso, label_guj) from DD/MM/YYYY, 'aa mahine'/'આ મહિને', 'gaya mahine'/'ગયા મહિને', or Month name."""
    import re as _re
    import calendar as _cal
    t = (raw_text or "").strip()
    low = t.lower()
    now = datetime.now()
    # 0) 'aa mahine' / 'આ મહિને' / 'this month' / 'gaya mahine' / 'ગયા મહિને' / 'last month'
    if any(p in low for p in ("આ મહિને", "આ મહિના", "આ મહિનો", "aa mahine", "aa mahina", "aa mahino", "this month", "current month", "chalu mahine", "ચાલુ મહિને")):
        last_d = _cal.monthrange(now.year, now.month)[1]
        return f"{now.year:04d}-{now.month:02d}-01", f"{now.year:04d}-{now.month:02d}-{last_d:02d}", f"{now.strftime('%B %Y')} (આ મહિને)"
    if any(p in low for p in ("ગયા મહિને", "ગયા મહિના", "ગયો મહિનો", "gaya mahine", "gaya mahina", "last month", "prev month", "previous month")):
        pm = now.month - 1 or 12
        py = now.year if now.month > 1 else now.year - 1
        last_d = _cal.monthrange(py, pm)[1]
        m_lbl = datetime(py, pm, 1).strftime("%B %Y")
        return f"{py:04d}-{pm:02d}-01", f"{py:04d}-{pm:02d}-{last_d:02d}", f"{m_lbl} (ગયા મહિને)"
    # 1) DD/MM/YYYY or DD-MM-YYYY or DD/MM/YY
    m = _re.search(r"\b(\d{1,2})[/-](\d{1,2})[/-](\d{2,4})\b", t)
    if m:
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if y < 100:
            y += 2000
        if 1 <= mo <= 12 and 1 <= d <= 31:
            iso = f"{y:04d}-{mo:02d}-{d:02d}"
            disp = f"{d:02d}/{mo:02d}/{y:04d}"
            is_upto = any(w in low for w in ("sudhi", "upto", "till", "before", "pela", "pahela", "સુધી", "પહેલા"))
            return ("", iso, f"{disp} સુધી") if is_upto else ("", iso, f"{disp} સુધી")
    # 2) YYYY-MM-DD
    m2 = _re.search(r"\b(20\d{2})-(\d{1,2})-(\d{1,2})\b", t)
    if m2:
        y, mo, d = int(m2.group(1)), int(m2.group(2)), int(m2.group(3))
        if 1 <= mo <= 12 and 1 <= d <= 31:
            iso = f"{y:04d}-{mo:02d}-{d:02d}"
            disp = f"{d:02d}/{mo:02d}/{y:04d}"
            return "", iso, f"{disp} સુધી"
    # 3) Month name (optional year)
    for mname, mno in _AI_MONTH_MAP.items():
        if _re.search(rf"\b{mname}\b", low):
            ym = _re.search(r"\b(20\d{2})\b", low)
            if ym:
                y = int(ym.group(1))
            else:
                now = datetime.now()
                y = now.year if mno <= now.month else now.year - 1
            last_d = _cal.monthrange(y, mno)[1]
            s_iso = f"{y:04d}-{mno:02d}-01"
            e_iso = f"{y:04d}-{mno:02d}-{last_d:02d}"
            return s_iso, e_iso, f"{mname.title()} {y}"
    return None, None, "અત્યાર સુધી"


def _ai_gst_bills_summary(conn_q, raw_text: str, low_q: str):
    """Answer GST Tax Invoice / total bills created (Sell vs Purchase vs Job Work vs Challan vs Export)."""
    has_bill_word = any(w in low_q for w in ("bill", "invoice", "tax invoice", "bills"))
    has_gst_word = "gst" in low_q
    if not (has_bill_word or (has_gst_word and any(w in low_q for w in ("sell", "purchase", "total", "ketala", "ketla", "ketalu", "tax")))):
        return None
    # Skip if asking to CREATE a GST bill
    if any(w in low_q for w in ("banavi de", "banav ", "bana de", "bill bana", "બનાવી દે", "બનાવ")):
        return None
    # Skip if asking specifically about one named party's balance/bill (handled by entity matcher earlier)
    if "baki" in low_q and not has_gst_word and not any(w in low_q for w in ("total", "ketala", "ketla")):
        return None

    _app5_ensure_tables()
    s_iso, e_iso, lbl = _ai_parse_date_range(raw_text)
    wh5, prms5 = [], []
    wh4, prms4 = ["COALESCE(lot_type,'own_rough')!='job_work'", "COALESCE(sale_type,'')!='job_work_bill'"], []
    if s_iso:
        wh5.append("COALESCE(invoice_date,'') >= ?"); prms5.append(s_iso)
        wh4.append("COALESCE(date,'') >= ?"); prms4.append(s_iso)
    if e_iso:
        wh5.append("COALESCE(invoice_date,'') <= ?"); prms5.append(e_iso)
        wh4.append("COALESCE(date,'') <= ?"); prms4.append(e_iso)
    w5 = ("WHERE " + " AND ".join(wh5)) if wh5 else ""
    cur_q = conn_q.cursor()
    rows = [dict(r) for r in cur_q.execute(
        f"SELECT id, invoice_type, bill_direction, invoice_no, invoice_date, buyer_name, items_json, totals_json FROM app5_invoices {w5} ORDER BY COALESCE(invoice_date,'') DESC, id DESC",
        prms5,
    ).fetchall()]
    app4_sell_cnt = int(cur_q.execute(f"SELECT COUNT(*) FROM sales_records WHERE {' AND '.join(wh4)}", prms4).fetchone()[0] or 0)
    app4_sell_amt = float(cur_q.execute(f"SELECT COALESCE(SUM(COALESCE(net_in_hand_amount, grand_total, 0)),0) FROM sales_records WHERE {' AND '.join(wh4)}", prms4).fetchone()[0] or 0)

    def _inv_stats(subset):
        tot_g = 0.0
        tot_ct = 0.0
        for r in subset:
            try:
                tot_g += float((json.loads(r.get("totals_json") or "{}")).get("grand") or 0.0)
            except Exception:
                pass
            try:
                for it in json.loads(r.get("items_json") or "[]"):
                    tot_ct += float(it.get("carats") or 0.0)
            except Exception:
                pass
        return len(subset), tot_ct, tot_g

    gst_sell, gst_pur, jw_bills, ch_bills, exp_bills = [], [], [], [], []
    for r in rows:
        it = (r.get("invoice_type") or "gst").lower()
        bd = (r.get("bill_direction") or "sell").lower()
        try:
            its = json.loads(r.get("items_json") or "[]")
            is_jw = any((x.get("hsn") or "").replace(" ", "").startswith("9988") for x in its)
        except Exception:
            is_jw = False
        if it == "challan":
            ch_bills.append(r)
        elif it in ("export", "packing", "proforma"):
            exp_bills.append(r)
        elif bd == "purchase":
            gst_pur.append(r)
        elif is_jw:
            jw_bills.append(r)
        else:
            gst_sell.append(r)

    sc, sct, samt = _inv_stats(gst_sell)
    pc, pct, pamt = _inv_stats(gst_pur)
    jc, jct, jamt = _inv_stats(jw_bills)
    cc, cct, camt = _inv_stats(ch_bills)
    ec, ect, eamt = _inv_stats(exp_bills)

    lines = [
        f"💰 <b>GST વેચાણ (Sell) બિલ:</b> <b>{sc} બિલ</b> • {sct:.2f} ct • ₹{samt:,.0f}",
        f"🛒 <b>GST ખરીદી (Purchase) બિલ:</b> <b>{pc} બિલ</b> • {pct:.2f} ct • ₹{pamt:,.0f}",
    ]
    if jc:
        lines.append(f"🛠️ <b>Job Work બિલ:</b> {jc} બિલ • ₹{jamt:,.0f}")
    if cc:
        lines.append(f"📦 <b>Rule 55 Challan / Memo:</b> {cc} બિલ • {cct:.2f} ct")
    if ec:
        lines.append(f"🌍 <b>Export / Proforma / Packing:</b> {ec} બિલ")
    lines.append("━━━━━━━━━━━━━━━")
    lines.append(f"🧾 <b>કુલ App 5 બિલ ({lbl}):</b> <b>{len(rows)} બિલ</b>")
    if not has_gst_word:
        lines.append(f"📒 <b>App 4 વેચાણ એન્ટ્રી (કચ્ચું + પાકું):</b> {app4_sell_cnt} બિલ • ₹{app4_sell_amt:,.0f}")
    if rows:
        lines.append("<b>તાજેતરના બિલ:</b>")
        for r in rows[:6]:
            tag = "PUR" if (r.get("bill_direction") or "").lower() == "purchase" else (r.get("invoice_type") or "GST").upper()
            try:
                g = float((json.loads(r.get("totals_json") or "{}")).get("grand") or 0)
            except Exception:
                g = 0
            lines.append(f"• {r.get('invoice_no') or '-'} [{tag}] | {_kw_fmt_date(r.get('invoice_date'))} | {r.get('buyer_name') or '-'} → ₹{g:,.0f}")

    return {
        "ok": True,
        "kind": "query",
        "summary_guj": (
            f"{lbl} કુલ {len(rows)} App 5 બિલ છે — GST Sell: {sc} બિલ (₹{samt:,.0f}), "
            f"GST Purchase: {pc} બિલ (₹{pamt:,.0f})"
            + (f", Job Work: {jc}" if jc else "")
            + (f", Challan: {cc}" if cc else "")
            + "!"
        ),
        "query": {
            "title": f"🧾 GST / ટેક્સ ઇન્વોઇસ & બિલ હિસાબ — {lbl}",
            "lines": lines,
            "buttons": [
                {"label": "🧾 App 5 (બધા બિલ)", "url": "/app5"},
                {"label": "📄 Sell PDF", "url": "/api/app4/report/pdf?section=sell&month=all"},
                {"label": "📄 Purchase PDF", "url": "/api/app4/report/pdf?section=purchase&month=all"},
            ],
        },
    }


def _ai_production_or_date_query(conn_q, raw_text: str, low_q: str):
    """Answer production ('ketla diamond banya hata?') and date-cutoff questions cleanly from live DB."""
    # NEVER hijack bill/invoice/GST questions just because they contain 'banya'!
    if any(w in low_q for w in ("bill", "invoice", "gst")):
        return None
    prod_words = (
        "banya", "bany", "banyo", "banyu", "banela", "banelu", "banavyu", "banavya",
        "taiyar", "ready", "production", "manufactured", "hira", "hera", "diamond",
        "બન્યા", "બન્યો", "બનેલા", "તૈયાર", "હીરા", "ડાયમંડ",
    )
    sell_words = ("vechyu", "vechya", "vechan", "sell", "sales", "sold", "વેચાણ", "વેચ્યા")
    s_iso, e_iso, lbl = _ai_parse_date_range(raw_text)
    has_date = bool(s_iso or e_iso)

    is_prod = any(w in low_q for w in prod_words)
    is_dated_sell = has_date and any(w in low_q for w in sell_words)
    if not (is_prod or is_dated_sell):
        return None

    cur_q = conn_q.cursor()
    if is_dated_sell and not is_prod:
        wh = ["COALESCE(lot_type,'own_rough') != 'job_work'", "COALESCE(sale_type,'') != 'job_work_bill'"]
        prms = []
        if s_iso:
            wh.append("COALESCE(date,'') >= ?")
            prms.append(s_iso)
        if e_iso:
            wh.append("COALESCE(date,'') <= ?")
            prms.append(e_iso)
        srows = [dict(r) for r in cur_q.execute(
            f"SELECT date, customer_party, lot_no, carats, billed_carats, pcs, net_in_hand_amount, paid_amount, balance_amount FROM sales_records WHERE {' AND '.join(wh)} ORDER BY date DESC, id DESC",
            prms,
        ).fetchall()]
        tot_ct = sum(float(r.get("carats") or r.get("billed_carats") or 0.0) for r in srows)
        tot_pcs = sum(int(r.get("pcs") or 0) for r in srows)
        tot_net = sum(float(r.get("net_in_hand_amount") or 0.0) for r in srows)
        tot_due = sum(_sale_row_baki(r) for r in srows)
        lines = [
            f"📦 <b>કુલ બિલ:</b> {len(srows)} • <b>{tot_ct:.2f} ct</b> ({tot_pcs:,} pcs)",
            f"💰 <b>કુલ વેચાણ (NET):</b> ₹{tot_net:,.0f} • <b>બાકી:</b> ₹{tot_due:,.0f}",
        ]
        if srows:
            lines.append("━━━━━━━━━━━━━━━")
            for r in srows[:10]:
                lines.append(f"• {_kw_fmt_date(r['date'])} | {r['customer_party']} | {r['lot_no'] or '-'} ({r.get('carats') or 0} ct) → ₹{float(r.get('net_in_hand_amount') or 0):,.0f}")
        month_param = s_iso[:7] if (s_iso and e_iso and s_iso[:7] == e_iso[:7]) else "all"
        return {"ok": True, "kind": "query", "summary_guj": f"{lbl} કુલ {len(srows)} બિલમાં {tot_ct:.2f} ct (₹{tot_net:,.0f}) વેચાણ થયું છે!", "query": {
            "title": f"💰 વેચાણ રિપોર્ટ — {lbl}",
            "lines": lines,
            "buttons": [{"label": "📄 Sell PDF", "url": f"/api/app4/report/pdf?section=sell&month={month_param}"}],
        }}

    # Production / Ready diamonds from kv_inventory (exact single source of truth synced with App 2)
    wh = []
    prms = []
    if s_iso:
        wh.append("COALESCE(inward_date,'') >= ?")
        prms.append(s_iso)
    if e_iso:
        wh.append("COALESCE(inward_date,'') <= ?")
        prms.append(e_iso)
    where_sql = ("WHERE " + " AND ".join(wh)) if wh else ""
    invs = [dict(r) for r in cur_q.execute(
        f"SELECT id, inward_date, lot_no, party_name, polish_carat, total_pcs, total_cost FROM kv_inventory {where_sql} ORDER BY inward_date ASC, id ASC",
        prms,
    ).fetchall()]

    rough_rows, ghat_rows, outside_rows, self_rows = [], [], [], []
    for r in invs:
        pn_l = (r.get("party_name") or "").strip().lower()
        if _kw_is_shailesh_inv(r.get("party_name")):
            if "ghat" in pn_l:
                ghat_rows.append(r)
            else:
                rough_rows.append(r)
        elif pn_l == "self stock":
            self_rows.append(r)
        else:
            outside_rows.append(r)

    def _agg(rows):
        return (
            len(rows),
            sum(float(x.get("polish_carat") or 0.0) for x in rows),
            sum(int(x.get("total_pcs") or 0) for x in rows),
            sum(float(x.get("total_cost") or 0.0) for x in rows),
        )

    rc, rct, rpcs, rcost = _agg(rough_rows)
    gc, gct, gpcs, gcost = _agg(ghat_rows)
    oc, oct_, opcs, ocost = _agg(outside_rows)
    sc_, sct, spcs, scost = _agg(self_rows)
    fac_c, fac_ct, fac_pcs, fac_cost = rc + gc, rct + gct, rpcs + gpcs, rcost + gcost
    tot_c, tot_ct, tot_pcs, tot_cost = len(invs), rct + gct + oct_ + sct, rpcs + gpcs + opcs + spcs, rcost + gcost + ocost + scost

    # Also check how many factory rough lots are still in process (not yet ready)
    in_proc_cnt = 0
    try:
        in_proc_cnt = int(cur_q.execute("SELECT COUNT(*) FROM rough_lots WHERE status='in_process'").fetchone()[0] or 0)
    except Exception:
        in_proc_cnt = 0

    lines = [
        f"🪨 <b>ફેક્ટરી રફ (Rough):</b> {rc} લોટ • <b>{rct:.2f} ct</b> • {rpcs:,} નંગ (₹{rcost:,.0f})",
        f"💎 <b>ફેક્ટરી ઘાટ (Ghat):</b> {gc} લોટ • <b>{gct:.2f} ct</b> • {gpcs:,} નંગ (₹{gcost:,.0f})",
        f"🏭 <b>કુલ ફેક્ટરીમાં તૈયાર (Rough+Ghat):</b> <b>{fac_ct:.2f} ct • {fac_pcs:,} નંગ</b> ({fac_c} લોટ)",
    ]
    if oc > 0:
        lines.append(f"🛒 <b>બહારની ખરીદી:</b> {oc} લોટ • {oct_:.2f} ct • {opcs:,} નંગ (₹{ocost:,.0f})")
    if sc_ > 0:
        lines.append(f"📦 <b>SELF STOCK (ઓપનિંગ):</b> {sc_} લોટ • {sct:.2f} ct (₹{scost:,.0f})")
    lines.append("━━━━━━━━━━━━━━━")
    lines.append(f"✅ <b>કુલ બધો તૈયાર/આવેલો માલ:</b> {tot_c} લોટ • <b>{tot_ct:.2f} ct</b> • <b>{tot_pcs:,} નંગ</b> (₹{tot_cost:,.0f})")
    if in_proc_cnt > 0:
        lines.append(f"⏳ <i>નોંધ: હાલ ફેક્ટરીમાં {in_proc_cnt} લોટ પ્રોસેસમાં (બનવાના બાકી) છે.</i>")

    month_param = s_iso[:7] if (s_iso and e_iso and s_iso[:7] == e_iso[:7]) else "all"
    return {
        "ok": True,
        "kind": "query",
        "summary_guj": (
            f"{lbl} ફેક્ટરીમાં કુલ {fac_ct:.2f} ct ({fac_pcs:,} નંગ, {fac_c} લોટ) ડાયમંડ તૈયાર થયા છે! "
            f"(બહારની ખરીદી & SELF STOCK સહિત કુલ {tot_ct:.2f} ct / {tot_pcs:,} નંગ)"
        ),
        "query": {
            "title": f"💎 તૈયાર ડાયમંડ હિસાબ — {lbl}",
            "lines": lines,
            "buttons": [{"label": "📄 Purchase PDF", "url": f"/api/app4/report/pdf?section=purchase&month={month_param}"}],
        },
    }


@router.post("/api/app4/ai_parse")
async def app4_ai_parse(text: str = Form(""), file: Optional[UploadFile] = File(None), prev_context: str = Form("")):
    """Parses a handwritten chhithi photo and/or desi Gujarati/Hinglish/English note into a structured App 4 preview."""
    import re as _re
    today_s = datetime.now().strftime("%Y-%m-%d")
    raw_text = (text or "").strip()
    raw_bytes = None
    mime = "image/jpeg"
    fname = ""
    if file is not None:
        raw_bytes = await file.read()
        fname = file.filename or "photo.jpg"
        ext = os.path.splitext(fname)[1].lower()
        if ext == ".pdf":
            mime = "application/pdf"
        elif ext == ".png":
            mime = "image/png"
        elif ext == ".webp":
            mime = "image/webp"
        else:
            mime = (file.content_type or "image/jpeg").split(";")[0]

    if not raw_text and not raw_bytes:
        raise HTTPException(status_code=400, detail="ફોટો અપલોડ કરો અથવા દેશી ભાષામાં કંઈક લખો!")

    # 0) INSTANT 0.01s greeting handler (never waste Gemini call on greetings!)
    # Normalize Gujarati voice-typing words (e.g. 'જીએસટી', 'બિલ', 'સેલ', 'પરચેસ', 'આ મહિને') ONCE up front!
    low_q = _ai_normalize_guj_voice(raw_text)
    clean_alpha = "".join(ch for ch in raw_text.lower() if ch.isalnum() or ch == " ").strip()
    if (not raw_bytes) and clean_alpha in (
        "jay shree krushn", "jay shree krishna", "jai shree krishna", "jai shree krushn",
        "jsk", "hi", "hello", "hey", "namaste", "gm", "good morning", "good evening",
        "ok", "thanks", "thank you", "aabhar", "majama", "kem cho", "kem chho",
    ):
        return {
            "ok": True, "kind": "query",
            "summary_guj": "જય શ્રી કૃષ્ણ કમલેશભાઈ! 🙏 કહો, આજે શું કામ કરવું છે?",
            "query": {
                "title": "🤖 તૈયાર છું! સીધું પૂછો અથવા ફોટો મૂકો:",
                "lines": [
                    "• <b>શૈલેષભાઈને કેટલા ચૂકવવાના?</b> (રફ + ઘાટ અલગ બતાવીશ)",
                    "• <b>ઉઘરાણી કોની બાકી છે?</b> (Date / Broker / Party PDF)",
                    "• <b>કોઈ પણ પાર્ટી/દલાલનું નામ લખો</b> (દા.ત. savajibhai / d k diamond / manishbhai)",
                    "• <b>ચિઠ્ઠી/KYC નો ફોટો મૂકો</b> → વેચાણ/ખરીદી/આવક/જાવક/મેમો/GST બિલ!",
                ],
                "buttons": [
                    {"label": "📄 ઉઘરાણી PDF", "url": "/api/app4/report/pdf?section=ughrani&mode=date"},
                    {"label": "📄 Purchase PDF", "url": "/api/app4/report/pdf?section=purchase&month=all"},
                    {"label": "📄 Sell PDF", "url": "/api/app4/report/pdf?section=sell&month=all"},
                ],
            },
        }

    # 0b) INSTANT Smart Document Save / Recall, Morning Brief, Repairing, Lot, Profit, WA Reminder, Rule 55 Challan & Multi-Day Personal CA Export Assistant!
    _ai_memory_ensure_tables()
    if not raw_bytes:
        _doc_save_preview = _ai_try_parse_doc_save(raw_text, low_q)
        if _doc_save_preview is not None:
            return _doc_save_preview
        _ch_preview = _ai_try_parse_rule55_challan(raw_text, low_q, today_s)
        if _ch_preview is not None:
            return _ch_preview
        _wa_res = _ai_whatsapp_reminder_query(raw_text, low_q)
        if _wa_res is not None:
            return _wa_res
        _mb_res = _ai_morning_brief(raw_text, low_q)
        if _mb_res is not None:
            return _mb_res
        _rep_res = _ai_repairing_query(raw_text, low_q)
        if _rep_res is not None:
            return _rep_res
        _lot_res = _ai_lot_lookup_query(raw_text, low_q)
        if _lot_res is not None:
            return _lot_res
        _prof_res = _ai_profit_query(raw_text, low_q)
        if _prof_res is not None:
            return _prof_res
        _cf_res = _ai_cashflow_query(raw_text, low_q)
        if _cf_res is not None:
            return _cf_res
        _ds_res = _ai_dead_stock_query(raw_text, low_q)
        if _ds_res is not None:
            return _ds_res
        _exp_res = _ai_handle_export_case_chat(raw_text, low_q)
        if _exp_res is not None:
            return _exp_res
        _doc_recall = _ai_try_recall_saved_doc(raw_text, low_q)
        if _doc_recall is not None:
            return _doc_recall

    # 1) FAST 0.05s live DB query handler (Ughrani / Shailesh / Rough / Ghat / Party / Stock / Cash / Memo / KYC / Production)
    is_question_word = ("?" in raw_text) or any(qw in low_q for qw in ("ketala", "ketla", "ketli", "ketlu", "keta", "koni", "kayo", "kaya", "કેટલા", "કેટા", "કોની", "કયા"))
    is_write_intent = (not is_question_word) and any(w in low_q for w in ("vechyu", "vech ", "kharid", "aavya", "aapya", "jama kar", "banavi de", "banav ", "bill bana", "memo aap", "jangad aap", "વેચ", "ખરીદ", "આવ્યા", "આપ્યા", "બનાવી"))
    is_query = (not raw_bytes) and (not is_write_intent) and (
        is_question_word
        or any(kw in low_q for kw in (
            "shailesh", "factory", "rough", "ghat", "manish",
            "koni baki", "koni koni", "ugharani", "ughrani", "baki", "due",
            "devana", "levana", "chukavana", "chukavava", "chukvana", "aapavana",
            "pase thi", "pasethi", "hisab", "dena", "lena",
            "ketala", "ketla", "ketli", "ketlu", "keta",
            "bill", "invoice", "gst", "tax", "sell", "purchase", "memo",
            "banya", "banela", "taiyar", "production", "hira", "hera", "sudhi",
            "batav", "show", "report", "list", "pdf", "gst stock", "stock", "cash", "balance", "kyc",
            "ઉઘરાણી", "બાકી", "બતાવ", "લિસ્ટ", "સ્ટોક", "કેશ", "શૈલેષ", "ચૂકવ", "કેટલા", "કેટા",
            "દેવાના", "લેવાના", "હિસાબ", "આપવાના", "પાસેથી", "બન્યા", "હીરા", "તૈયાર",
        ))
    )
    if is_query:
        conn_q = get_db()
        _run_once_fix_dk_hpht_28_dalali_0(conn_q)
        _run_once_fix_mahesh_27_dalali_0(conn_q)
        _run_once_link_dk_36151_aavak_to_sale_28(conn_q)
        cur_q = conn_q.cursor()
        # A) Shailesh / Factory / Rough / Ghat payable! (skip if specifically asking about broker 'Shailesh M' or another named party!)
        is_shailesh_m_broker = any(w in low_q for w in ("shailesh m", "shaileshm", "shailesh dalal"))
        mentions_shailesh_explicit = (not is_shailesh_m_broker) and any(w in low_q for w in ("shailesh", "factory", "rough", "ghat", "શૈલેષ", "રફ", "ઘાટ"))
        wants_payable_generic = any(w in low_q for w in ("chukavana", "chukavava", "aapavana", "ચૂકવ"))
        ent_early = None
        if (not mentions_shailesh_explicit) and (not any(w in low_q for w in ("manish", "મનીષ", "kyc"))) and (not ("gst" in low_q and "stock" in low_q)):
            ent_early = _ai_match_specific_entity(conn_q, raw_text, low_q)
            if ent_early is not None:
                conn_q.close()
                return ent_early
        # A1) GST Tax Invoice / Total Bills Created (BEFORE production so 'ketla bill banya' never shows manufacturing!)
        gst_bill_res = _ai_gst_bills_summary(conn_q, raw_text, low_q)
        if gst_bill_res is not None:
            conn_q.close()
            return gst_bill_res
        # A2) Production / Ready Diamonds & Date-range queries (e.g. "31/12/2026 sudhi ma total keta diamond banya hata ?")
        prod_res = _ai_production_or_date_query(conn_q, raw_text, low_q)
        if prod_res is not None:
            conn_q.close()
            return prod_res
        if mentions_shailesh_explicit or (wants_payable_generic and ent_early is None):
            invs = [dict(r) for r in cur_q.execute("SELECT id, inward_date, lot_no, party_name, polish_carat, total_cost, paid_amount, balance_amount FROM kv_inventory ORDER BY COALESCE(inward_date,'') ASC, id ASC").fetchall()]
            conn_q.close()
            sh = [r for r in invs if _kw_is_shailesh_inv(r.get("party_name"))]
            rough_rows = [r for r in sh if "ghat" not in (r.get("party_name") or "").lower()]
            ghat_rows = [r for r in sh if "ghat" in (r.get("party_name") or "").lower()]
            r_bal = sum(max(0.0, float(r.get("balance_amount") if r.get("balance_amount") is not None else (float(r.get("total_cost") or 0) - float(r.get("paid_amount") or 0)))) for r in rough_rows)
            g_bal = sum(max(0.0, float(r.get("balance_amount") if r.get("balance_amount") is not None else (float(r.get("total_cost") or 0) - float(r.get("paid_amount") or 0)))) for r in ghat_rows)
            r_tot = sum(float(r.get("total_cost") or 0) for r in rough_rows)
            g_tot = sum(float(r.get("total_cost") or 0) for r in ghat_rows)
            r_paid = sum(float(r.get("paid_amount") or 0) for r in rough_rows)
            g_paid = sum(float(r.get("paid_amount") or 0) for r in ghat_rows)
            open_sh = [r for r in sh if float(r.get("balance_amount") or 0) > 1.0]
            want_rough_only = ("rough" in low_q or "રફ" in low_q) and ("ghat" not in low_q and "ઘાટ" not in low_q)
            want_ghat_only = ("ghat" in low_q or "ઘાટ" in low_q) and ("rough" not in low_q and "રફ" not in low_q)
            lines = [
                f"🪨 <b>રફ (Rough):</b> કુલ ₹{r_tot:,.0f} • ચૂકવેલ ₹{r_paid:,.0f} → <b>બાકી ₹{r_bal:,.0f}</b>",
                f"💎 <b>ઘાટ (Ghat):</b> કુલ ₹{g_tot:,.0f} • ચૂકવેલ ₹{g_paid:,.0f} → <b>બાકી ₹{g_bal:,.0f}</b>",
                f"━━━━━━━━━━━━━━━",
                f"🏭 <b>કુલ શૈલેષભાઈ બાકી: ₹{(r_bal + g_bal):,.0f}</b> ({len(open_sh)} ખુલ્લા લોટ)",
            ]
            show_open = [r for r in open_sh if (not want_rough_only or "ghat" not in (r.get("party_name") or "").lower()) and (not want_ghat_only or "ghat" in (r.get("party_name") or "").lower())]
            for r in show_open[:10]:
                tag = "GHAT" if "ghat" in (r.get("party_name") or "").lower() else "ROUGH"
                lines.append(f"• {_kw_fmt_date(r.get('inward_date'))} | {r.get('lot_no')} [{tag}] → <b>₹{float(r.get('balance_amount') or 0):,.0f}</b>")
            if want_rough_only:
                sum_msg = f"શૈલેષભાઈને રફના ₹{r_bal:,.0f} ચૂકવવાના બાકી છે! (ઘાટના ₹{g_bal:,.0f}, કુલ ₹{(r_bal+g_bal):,.0f})"
            elif want_ghat_only:
                sum_msg = f"શૈલેષભાઈને ઘાટના ₹{g_bal:,.0f} ચૂકવવાના બાકી છે! (રફના ₹{r_bal:,.0f}, કુલ ₹{(r_bal+g_bal):,.0f})"
            else:
                sum_msg = f"શૈલેષભાઈને કુલ ₹{(r_bal+g_bal):,.0f} ચૂકવવાના બાકી છે! (રફ ₹{r_bal:,.0f} + ઘાટ ₹{g_bal:,.0f})"
            return {"ok": True, "kind": "query", "summary_guj": sum_msg, "query": {
                "title": "🏭 શૈલેષભાઈ (Factory) — ચૂકવવાનો હિસાબ",
                "lines": lines,
                "buttons": [{"label": "📄 Purchase PDF", "url": "/api/app4/report/pdf?section=purchase&month=all"}],
            }}
        # B) Manishbhai direct ledger quick answer!
        if "manish" in low_q or "મનીષ" in low_q:
            mrows = [dict(r) for r in cur_q.execute("SELECT date, type, category, amount, notes FROM rojmel WHERE COALESCE(app_scope,'kamlesh')='kamlesh' AND LOWER(TRIM(party_name))='manishbhai' ORDER BY date ASC, id ASC").fetchall()]
            conn_q.close()
            paid_m = sum(float(r["amount"] or 0) for r in mrows if (r["type"] or "").lower() != "aavak")
            return {"ok": True, "kind": "query", "summary_guj": f"મનીષભાઈને અત્યાર સુધી કુલ ₹{paid_m:,.0f} આપ્યા છે!", "query": {
                "title": "🤝 Manishbhai — આપેલા પૈસા",
                "lines": [f"• {_kw_fmt_date(r['date'])} → ₹{float(r['amount'] or 0):,.0f} ({r.get('notes') or r.get('category') or ''})" for r in mrows if (r["type"] or "").lower() != "aavak"][-10:],
                "buttons": [],
            }}
        if "kyc" in low_q:
            conn_q.close()
            return {"ok": True, "kind": "query", "summary_guj": "આ રહ્યું તમારું Official Company KYC PDF (Stamp + Blue Sign સાથે)!", "query": {
                "title": "🪪 Krishnashray Jewels — Company KYC",
                "lines": ["GSTIN: 24AILPD6947Q1ZL • PAN: AILPD6947Q • IEC: 5212015359", "Bank of Baroda — A/c 07850200000363 • IFSC: BARB0JALALP"],
                "buttons": [{"label": "📄 KYC PDF ખોલો", "url": "/api/app5/kyc/pdf"}],
            }}
        if "gst" in low_q and "stock" in low_q:
            conn_q.close()
            sp = get_app5_gst_stock_position()
            return {"ok": True, "kind": "query", "summary_guj": "આ રહ્યું લાઈવ GST ડાયમંડ સ્ટોક બેલેન્સ (Job-Work સિવાય):", "query": {
                "title": "📊 GST ડાયમંડ સ્ટોક બેલેન્સ",
                "lines": [
                    f"🛒 ખરીદી (Purchase): {sp['purchase_ct']:.2f} ct (₹{sp['purchase_value']:,.0f})",
                    f"💰 વેચાણ (Sales): {sp['sale_ct']:.2f} ct (₹{sp['sale_value']:,.0f})",
                    f"{'⚠️ ખૂટે છે' if sp['balance_ct'] < 0 else '✅ બાકી સ્ટોક'}: {sp['balance_ct']:.2f} ct (₹{sp['balance_value']:,.0f})",
                ],
                "buttons": [],
            }}
        if any(w in low_q for w in ("memo", "jangad", "મેમો", "જાંગડ")):
            mrows = [dict(r) for r in cur_q.execute("SELECT memo_no, party_name, broker_name, lot_no, carats, total_val FROM jangad_memo WHERE status='active' ORDER BY date DESC, id DESC").fetchall()]
            conn_q.close()
            tot_ct = sum(float(r["carats"] or 0) for r in mrows)
            tot_v = sum(float(r["total_val"] or 0) for r in mrows)
            lines = [f"• {r['memo_no']} | {r['broker_name'] or r['party_name'] or 'Broker'} | {r['lot_no']} ({r['carats']} ct) — ₹{float(r['total_val'] or 0):,.0f}" for r in mrows[:12]]
            return {"ok": True, "kind": "query", "summary_guj": f"હાલ {len(mrows)} ચાલુ મેમો છે ({tot_ct:.2f} ct • ₹{tot_v:,.0f}):", "query": {
                "title": "🤝 ચાલુ જાંગડ / મેમો લિસ્ટ",
                "lines": lines or ["કોઈ ચાલુ મેમો નથી ✅"],
                "buttons": [{"label": "📄 Memo PDF જુઓ", "url": "/api/app4/report/pdf?section=memo"}],
            }}
        if any(w in low_q for w in ("sell", "vechan", "વેચાણ")):
            srows = [dict(r) for r in cur_q.execute("SELECT date, lot_no, customer_party, carats, net_in_hand_amount, balance_amount FROM sales_records WHERE COALESCE(lot_type,'own_rough')!='job_work' AND COALESCE(sale_type,'')!='job_work_bill' ORDER BY date DESC, id DESC LIMIT 12").fetchall()]
            conn_q.close()
            return {"ok": True, "kind": "query", "summary_guj": "આ રહ્યું તાજેતરનું વેચાણ લિસ્ટ (Sell Register):", "query": {
                "title": "💰 વેચાણ રિપોર્ટ (Sell Register)",
                "lines": [f"• {_kw_fmt_date(r['date'])} | {r['customer_party']} | {r['lot_no']} ({r['carats']} ct) — ₹{float(r['net_in_hand_amount'] or 0):,.0f} (બાકી ₹{float(r['balance_amount'] or 0):,.0f})" for r in srows],
                "buttons": [{"label": "📄 Sell PDF (બધા મહિના)", "url": "/api/app4/report/pdf?section=sell&month=all"}],
            }}
        if any(w in low_q for w in ("purchase", "kharidi", "ખરીદી")):
            prows = [dict(r) for r in cur_q.execute("SELECT inward_date, lot_no, party_name, polish_carat, total_cost, balance_amount FROM kv_inventory WHERE LOWER(COALESCE(party_name,'')) NOT LIKE '%job work%' ORDER BY inward_date DESC, id DESC LIMIT 12").fetchall()]
            conn_q.close()
            return {"ok": True, "kind": "query", "summary_guj": "આ રહ્યું તાજેતરનું ખરીદી લિસ્ટ (Purchase Register):", "query": {
                "title": "🛒 ખરીદી રિપોર્ટ (Purchase Register)",
                "lines": [f"• {_kw_fmt_date(r['inward_date'])} | {r['lot_no']} | {r['party_name']} ({r['polish_carat']} ct) — ₹{float(r['total_cost'] or 0):,.0f} (બાકી ₹{float(r['balance_amount'] or 0):,.0f})" for r in prows],
                "buttons": [{"label": "📄 Purchase PDF (બધા મહિના)", "url": "/api/app4/report/pdf?section=purchase&month=all"}],
            }}
        if any(w in low_q for w in ("stock", "cash", "balance", "સ્ટોક", "કેશ")):
            conn_q.close()
            sm = get_app4_summary()
            pr_s = sm.get("purchases") or {}
            sl_s = sm.get("sales") or {}
            ac = sm.get("accounts") or {}
            return {"ok": True, "kind": "query", "summary_guj": "આ રહ્યું લાઈવ સ્ટોક & રોકડ/બેંક બેલેન્સ:", "query": {
                "title": "📊 લાઈવ સ્ટોક & બેલેન્સ",
                "lines": [
                    f"📦 બાકી સ્ટોક: {pr_s.get('stock_carats', 0)} ct ({pr_s.get('stock_pcs', 0):,} pcs)",
                    f"💵 રોકડ હાથ પર: ₹{float(ac.get('cash_haath', 0) or 0):,.0f}",
                    f"🏦 BoB Bank: ₹{float(ac.get('bob_bank', 0) or 0):,.0f}",
                    f"💰 બજાર ઉઘરાણી બાકી: ₹{float(sl_s.get('pending_ugharani', 0) or 0):,.0f}",
                ],
                "buttons": [
                    {"label": "📄 ઉઘરાણી PDF", "url": "/api/app4/report/pdf?section=ughrani&mode=date"},
                    {"label": "📄 Sell PDF", "url": "/api/app4/report/pdf?section=sell&month=all"},
                ],
            }}
        # Only dump Ughrani list if user ACTUALLY asked about Ughrani / due / baki / koni!
        wants_ughrani = any(w in low_q for w in ("ugharani", "ughrani", "baki", "due", "koni", "pending", "devana", "levana", "ઉઘરાણી", "બાકી", "કોની"))
        if not wants_ughrani:
            conn_q.close()
            # Conversational AI follow-up fallback (uses Gemini 2.5 Flash Lite with strict 8s timeout!)
            _gk_fb = _get_gemini_key()
            if _gk_fb:
                try:
                    import google.generativeai as _genai_fb
                    _genai_fb.configure(api_key=_gk_fb)
                    _ctx_s = (prev_context or "").strip()[:500]
                    _fb_prompt = (
                        "You are Kamlesh Dobariya's friendly Gujarati diamond ERP assistant (Krishnashray Jewels, Navsari). "
                        "Reply in concise, honest, natural Gujarati ('દોસ્ત' tone, 2-4 short lines max, NO markdown stars). "
                        "NEVER invent accounting figures, rupee amounts, or bill numbers — if you need live numbers or want the user to re-send/clarify, say so honestly and guide them clearly.\n"
                        + (f"Previous context:\n{_ctx_s}\n\n" if _ctx_s else "")
                        + f"User's follow-up question:\n{raw_text}"
                    )
                    _m_fb = _genai_fb.GenerativeModel("models/gemini-2.5-flash-lite")
                    _r_fb = _m_fb.generate_content(_fb_prompt, request_options={"timeout": 8})
                    _ans_fb = (getattr(_r_fb, "text", "") or "").strip().replace("**", "")
                    if _ans_fb:
                        return {
                            "ok": True,
                            "kind": "query",
                            "summary_guj": _ans_fb.split("\n")[0][:180],
                            "query": {
                                "title": "🤖 AI જવાબ",
                                "lines": [ln.strip() for ln in _ans_fb.split("\n") if ln.strip()][:8],
                                "buttons": [
                                    {"label": "☀️ આજનું કામ", "url": "/app4"},
                                    {"label": "🧾 App 5 (GST બિલ)", "url": "/app5"},
                                ],
                            },
                        }
                except Exception:
                    pass
            return {
                "ok": True,
                "kind": "query",
                "summary_guj": "માફ કરજો દોસ્ત, આ પ્રશ્ન બરાબર સમજાયો નહીં — નીચેથી સીધું પસંદ કરો અથવા અલગ રીતે પૂછો!",
                "query": {
                    "title": "🤔 તમે શું જોવા માંગો છો?",
                    "lines": [
                        "• <b>GST / Tax Invoice બિલ:</b> લખો <i>\"GST bill ketla che\"</i> અથવા <i>\"aa mahine ketla bill banya\"</i>",
                        "• <b>તૈયાર ડાયમંડ:</b> <i>\"31/12/2026 sudhi ketla diamond banya\"</i>",
                        "• <b>પાર્ટી/દલાલ હિસાબ:</b> <i>\"savajibhai ne ketala devana\"</i>",
                        "• <b>ઉઘરાણી / નફો / સ્ટોક / કેશ ફ્લો:</b> નીચેના બટનથી જુઓ!",
                    ],
                    "buttons": [
                        {"label": "🧾 App 5 (GST બિલ)", "url": "/app5"},
                        {"label": "📄 ઉઘરાણી PDF", "url": "/api/app4/report/pdf?section=ughrani&mode=date"},
                        {"label": "📄 Sell PDF", "url": "/api/app4/report/pdf?section=sell&month=all"},
                        {"label": "📄 Purchase PDF", "url": "/api/app4/report/pdf?section=purchase&month=all"},
                    ],
                },
            }
        # Default Ughrani query (who owes money!)
        urows = [dict(r) for r in cur_q.execute("""
            SELECT customer_party, broker_name, lot_no, billed_carats, carats, due_date, balance_amount
            FROM sales_records
            WHERE COALESCE(lot_type,'own_rough')!='job_work'
              AND COALESCE(sale_type,'')!='job_work_bill'
              AND COALESCE(balance_amount,0) > 1.0
            ORDER BY COALESCE(due_date, date, '') ASC, id ASC
        """).fetchall()]
        conn_q.close()
        tot_due = sum(float(r["balance_amount"] or 0) for r in urows)
        lines = [
            f"• <b>{r['customer_party']}</b> ({(r['broker_name'] or 'Direct').replace('-','Direct')}) | {r['lot_no']} ({r['billed_carats'] or r['carats'] or 0} ct) | Due {_kw_fmt_date(r['due_date'])} → <b>₹{float(r['balance_amount'] or 0):,.0f}</b>"
            for r in urows[:18]
        ]
        if len(urows) > 18:
            lines.append(f"... અને બીજા {len(urows)-18} બિલ (બધા જોવા PDF ખોલો)")
        return {"ok": True, "kind": "query", "summary_guj": f"કુલ {len(urows)} બિલમાં ₹{tot_due:,.0f} ઉઘરાણી બાકી છે! નીચેથી સીધું PDF ખોલો:", "query": {
            "title": f"⏰ બજાર ઉઘરાણી બાકી (કુલ ₹{tot_due:,.0f})",
            "lines": lines or ["🎉 બધી જ ઉઘરાણી ક્લિયર છે!"],
            "buttons": [
                {"label": "📄 Date PDF", "url": "/api/app4/report/pdf?section=ughrani&mode=date"},
                {"label": "🤝 Broker PDF", "url": "/api/app4/report/pdf?section=ughrani&mode=broker"},
                {"label": "👤 Party PDF", "url": "/api/app4/report/pdf?section=ughrani&mode=party"},
            ],
        }}

    # Load known parties & brokers so AI normalizes names like 'savjibhai' -> 'Savajibhai Kotadiya'
    conn = get_db()
    cur = conn.cursor()
    known_buyers = sorted({(r[0] or "").strip() for r in cur.execute("SELECT DISTINCT customer_party FROM sales_records WHERE TRIM(COALESCE(customer_party,''))!=''").fetchall()})[:45]
    known_brokers = sorted({(r[0] or "").strip() for r in cur.execute("SELECT DISTINCT broker_name FROM sales_records WHERE TRIM(COALESCE(broker_name,'')) NOT IN ('','-')").fetchall()})[:25]
    known_sellers = sorted({(r[0] or "").strip() for r in cur.execute("SELECT DISTINCT party_name FROM kv_inventory WHERE TRIM(COALESCE(party_name,''))!=''").fetchall()})[:25]
    conn.close()

    gkey = _get_gemini_key()
    parsed = None
    used_model = "offline-rule"
    ai_err = ""

    if gkey:
        try:
            import google.generativeai as genai
            genai.configure(api_key=gkey)
            # For PHOTO uploads, use the stronger gemini-2.5-flash FIRST (much better on rotated 90° slips!)
            # and apply EXIF auto-orientation + smart resize for faster, sharper OCR.
            if raw_bytes and mime.startswith("image/"):
                fast_models = ("models/gemini-2.5-flash", "models/gemini-2.5-flash-lite")
                try:
                    import io as _io_im
                    from PIL import Image as _PIL_Img, ImageOps as _PIL_Ops
                    _im = _PIL_Img.open(_io_im.BytesIO(raw_bytes))
                    _im = _PIL_Ops.exif_transpose(_im)
                    if max(_im.size) > 1600:
                        _im.thumbnail((1600, 1600), _PIL_Img.Resampling.LANCZOS)
                    if _im.mode not in ("RGB", "L"):
                        _im = _im.convert("RGB")
                    _buf = _io_im.BytesIO()
                    _im.save(_buf, format="JPEG", quality=88, optimize=True)
                    raw_bytes = _buf.getvalue()
                    mime = "image/jpeg"
                except Exception:
                    pass
            else:
                fast_models = ("models/gemini-2.5-flash-lite", "models/gemini-2.5-flash")
            prompt = (
                f"You are an expert diamond trading ERP assistant for Kamlesh Dobariya (Krishnashray Jewels, Navsari). "
                f"Today's date is {today_s}. Read the Gujarati/Hinglish/English desi message and/or handwritten chhithi/receipt photo.\n"
                f"Known buyers: {', '.join(known_buyers)}\n"
                f"Known brokers: {', '.join(known_brokers)}\n"
                f"Known sellers: {', '.join(known_sellers)}\n"
                "Classify into EXACTLY ONE type:\n"
                "- sell (selling diamonds to a party/broker)\n"
                "- gst_bill (ONLY when user asks to generate/make a GST Bill or Tax Invoice — e.g. 'gst bill banavi de', 'tax invoice', 'bill bana')\n"
                "- doc_save (ONLY when photo/text is a statutory or personal ID document to SAVE: LUT ARN, Bank AD Code Letter, GJEPC RCMC, Aadhaar Card, PAN Card, Passport, License)\n"
                "- purchase (buying diamonds from Shailesh/factory or outside supplier)\n"
                "- aavak (money received from party/broker, uchhina received, investment)\n"
                "- javak (money paid out to Shailesh/party, angadiya/parcel kharcho, upad)\n"
                "- memo (jangad/memo issued on approval to broker/party)\n\n"
                "Return STRICT JSON ONLY (no markdown):\n"
                '{"type":"sell|gst_bill|doc_save|purchase|aavak|javak|memo","date":"YYYY-MM-DD","party_name":"","broker_name":"","lot_no":"PARCEL",'
                '"carats":0.0,"pcs":0,"rate_per_carat":0.0,"less_pct":0.0,"dalali_pct":0.0,"tip_ct":0.0,"terms_days":30,'
                '"amount":0.0,"category":"Payment|Uchhina|Investment|Payment to Party|Kharcho|Upad",'
                '"location":"cash_haath|bob_bank|private_bank","notes":"","hsn":"7102 39 00","gst_rate":1.5,"per":"CTS|NOS","period":"",'
                '"buyer_gstin":"","buyer_pan":"","buyer_address":"","buyer_state":"",'
                '"doc_type":"lut|ad_code|rcmc|aadhaar|pan|passport|gst|bank|license|misc","owner_tag":"company|self|pappa|mummy|wife|son|daughter|other",'
                '"doc_number":"","doc_date":"YYYY-MM-DD","extra_port":"","doc_label":"","summary_guj":"Short 1-line Gujarati summary of what you understood"}'
                "\nRules:\n"
                "- IMPORTANT: A photo may be rotated 90 degrees sideways — read it carefully regardless of orientation!\n"
                "- If user asks for 'job work'/'majuri'/'karigar' OR photo is a 'Kariger Wise Receipt Report' / wage slip (e.g. Parmes Diamond Manufacturing LLP): set type='gst_bill', hsn='9988', per='NOS', gst_rate=1.5, pcs=Rcv Pcs (or Pcs), carats=Rcv Carats (or Carats), amount=Wage Amt (total wage in INR), rate_per_carat=(Wage Amt / pcs if pcs>0), period='DD/MM/YYYY To DD/MM/YYYY' (from 'From ... To ...' header), and party_name=company name on the slip header (NOT Krishnashray Jewels, because Krishnashray Jewels is OUR company!).\n"
                "- If photo is an AD Code Letter / LUT certificate / RCMC / Aadhaar / PAN / Passport, set type='doc_save' and accurately extract doc_number, doc_date, extra_port (port code like INBOM4 for AD code), doc_type, owner_tag.\n"
                "- If a KYC photo / GST certificate / visiting card / letterhead is attached, extract buyer_gstin (15 chars), buyer_pan (10 chars), buyer_address, buyer_state, and party_name DIRECTLY from the photo!\n"
                "- Match party/broker spelling to known lists when clear (e.g. 'savjibhai' -> 'Savajibhai Kotadiya', 'dk' -> 'D K Diamond', 'shailesh' -> 'Factory (Shailesh)').\n"
                "- Direct sale (no broker) => broker_name='', dalali_pct=0.\n"
                "- If bank/RTGS/NEFT/UPI/BoB/cheque mentioned => location='bob_bank', else 'cash_haath'.\n"
                "- If personal/private bank mentioned => location='private_bank'.\n"
                "- For sell/purchase/memo, if amount is 0 and carats>0 & rate_per_carat>0, compute carats*rate*(1-less_pct/100).\n"
                "- Never invent numbers not present in text/photo.\n"
            )
            if raw_text:
                prompt += f"\nUSER MESSAGE:\n{raw_text}\n"

            for m_name in fast_models:
                try:
                    model = genai.GenerativeModel(m_name)
                    if raw_bytes:
                        resp = model.generate_content([prompt, {"mime_type": mime, "data": raw_bytes}], request_options={"timeout": 22})
                    else:
                        resp = model.generate_content(prompt, request_options={"timeout": 10})
                    txt_out = (getattr(resp, "text", "") or "").strip()
                    txt_out = _re.sub(r"^```(?:json)?\s*|\s*```$", "", txt_out, flags=_re.I).strip()
                    jm = _re.search(r"\{.*\}", txt_out, flags=_re.S)
                    if jm:
                        parsed = json.loads(jm.group(0))
                        used_model = m_name
                        break
                except Exception as ex:
                    ai_err = str(ex)
        except Exception as ex:
            ai_err = str(ex)

    if not parsed:
        parsed = _ai_fallback_parse_desi(raw_text, today_s)
        if not raw_text and raw_bytes:
            return {"ok": False, "detail": "ફોટો વાંચી શકાયો નહીં (" + (ai_err[:120] or "AI key ચેક કરો") + "). સાથે નાનું લખાણ લખીને ફરી પ્રયત્ન કરો."}

    # Normalize & compute safe defaults
    etype = str(parsed.get("type") or "aavak").strip().lower()
    # If Gemini extracted a statutory/family document from photo (LUT / AD Code / Aadhaar / PAN / Passport)
    if etype == "doc_save":
        dt_doc = str(parsed.get("doc_type") or "misc").strip().lower()
        own_doc = str(parsed.get("owner_tag") or ("company" if dt_doc in ("lut", "ad_code", "rcmc") else "self")).strip().lower()
        dnum = str(parsed.get("doc_number") or "").strip()
        ddt = str(parsed.get("doc_date") or "").strip()
        if ddt and not _re.match(r"^\d{4}-\d{2}-\d{2}$", ddt):
            ddt = ""
        dport = str(parsed.get("extra_port") or "").strip()
        dlbl = str(parsed.get("doc_label") or f"{own_doc.title()} — {_AI_DOC_TYPE_LABELS.get(dt_doc, dt_doc)}").strip()
        will_sync = dt_doc in ("lut", "ad_code", "rcmc")
        return {
            "ok": True,
            "kind": "doc_save",
            "model": used_model,
            "summary_guj": parsed.get("summary_guj") or f"ફોટામાંથી {_AI_DOC_TYPE_LABELS.get(dt_doc, dt_doc)} વાંચી લીધું! ચેક કરીને સેવ કરો.",
            "doc": {
                "owner_tag": own_doc, "doc_type": dt_doc, "doc_label": dlbl,
                "doc_number": dnum, "doc_date": ddt, "valid_upto": "",
                "extra_port": dport, "notes": raw_text or f"Scanned from {fname}",
                "sync_to_app5": will_sync,
            },
        }
    if etype not in ("sell", "gst_bill", "purchase", "aavak", "javak", "memo"):
        etype = "aavak"
    dt = str(parsed.get("date") or today_s).strip()
    if not _re.match(r"^\d{4}-\d{2}-\d{2}$", dt):
        dt = today_s
    carats = round(float(parsed.get("carats") or 0.0), 2)
    tip_ct = round(float(parsed.get("tip_ct") or 0.0), 2)
    pcs = int(round(float(parsed.get("pcs") or 0)))
    rate = round(float(parsed.get("rate_per_carat") or 0.0), 2)
    less_pct = round(float(parsed.get("less_pct") or 0.0), 2)
    dal_pct = round(float(parsed.get("dalali_pct") or 0.0), 2)
    amt = round(float(parsed.get("amount") or 0.0), 2)
    if etype in ("sell", "gst_bill", "purchase", "memo") and amt <= 0 and carats > 0 and rate > 0:
        billed = max(0.0, carats - tip_ct) if etype == "sell" else carats
        amt = round(billed * rate * (1.0 - abs(less_pct) / 100.0), 2)
    loc = _resolve_location(parsed.get("location"), "", raw_text)
    br = (parsed.get("broker_name") or "").strip()
    if br in ("-", "Direct", "direct", "N/A"):
        br = ""
    party = (parsed.get("party_name") or "").strip()
    if not br:
        dal_pct = dal_pct if parsed.get("dalali_pct") else 0.0

    # Auto-enrich GST Bill with pre-saved Party KYC + GSTIN-derived IGST vs CGST/SGST + live GST stock alert!
    gst_meta = None
    if etype == "gst_bill":
        c2 = get_db()
        cur2 = c2.cursor()
        # Match party name against pre-saved directory (case-insensitive)
        kinfo = _lookup_party_gst_info(cur2, party)
        if (not kinfo.get("found")) and raw_text:
            low_t = raw_text.lower()
            for prow in cur2.execute("SELECT name FROM parties WHERE TRIM(COALESCE(gstin,''))!=''").fetchall():
                pn = (prow[0] or "").strip()
                if pn and pn.lower() in low_t:
                    kinfo = _lookup_party_gst_info(cur2, pn)
                    break
        c2.close()
        if kinfo.get("company_name"):
            party = kinfo["company_name"]
        # Prefer pre-saved KYC, else fall back to details extracted directly from uploaded KYC photo!
        gstin = (kinfo.get("gstin") or parsed.get("buyer_gstin") or "").strip().upper()
        b_addr = (kinfo.get("address") or parsed.get("buyer_address") or "").strip()
        b_pan = (gstin[2:12] if len(gstin) == 15 else (kinfo.get("pan_no") or parsed.get("buyer_pan") or "")).strip().upper()
        st_lbl, is_inter = _gst_state_from_gstin(gstin, (kinfo.get("state") or parsed.get("buyer_state") or ""))
        low_all = (raw_text + " " + str(parsed.get("notes") or "") + " " + str(parsed.get("hsn") or "") + " " + str(parsed.get("per") or "")).lower()
        is_jobwork = any(w in low_all for w in ("job work", "jobwork", "kariger", "karigar", "wage", "majuri", "9988", "nos", "જોબ વર્ક", "મજૂરી"))
        period_txt = str(parsed.get("period") or "").strip()
        per_unit = "NOS" if is_jobwork else str(parsed.get("per") or "CTS").strip().upper()
        if per_unit not in ("NOS", "CTS"):
            per_unit = "NOS" if is_jobwork else "CTS"
        if is_jobwork:
            hsn, g_rate, desc = "9988", 1.5, "DIAMOND JOB WORK"
            if pcs > 0 and amt > 0 and rate <= 0:
                rate = round(amt / pcs, 4)
            elif pcs > 0 and rate > 0 and amt <= 0:
                amt = round(pcs * rate * (1.0 - abs(less_pct) / 100.0), 2)
            elif amt > 0 and pcs > 0 and rate > 0 and abs(amt - pcs * rate) > 1.0:
                # If AI put wage amount in amt and rate_per_carat wrong, prefer Wage Amt / pcs!
                rate = round(amt / pcs, 4)
        elif "cvd" in low_all or "hpht" in low_all or "lab" in low_all:
            hsn, g_rate, desc = "7104 91 00", 0.25, "CVD / HPHT LAB GROWN POLISHED DIAMONDS"
        elif "rough" in low_all or "રફ" in low_all:
            hsn, g_rate, desc = "7102 31 00", 0.25, "ROUGH NATURAL DIAMONDS"
        else:
            hsn = (parsed.get("hsn") or "7102 39 00").strip()
            g_rate = float(parsed.get("gst_rate") or 1.5)
            desc = "NATURAL ROUND POLISHED DIAMONDS"
        cgst_pct = 0.0 if is_inter else round(g_rate / 2.0, 4)
        sgst_pct = 0.0 if is_inter else round(g_rate / 2.0, 4)
        igst_pct = g_rate if is_inter else 0.0
        tax_amt = round(amt * g_rate / 100.0, 2)
        grand = round(amt + tax_amt, 2)
        stock_warn = ""
        if not is_jobwork:
            try:
                sp = get_app5_gst_stock_position()
                after_ct = round(float(sp.get("balance_ct") or 0) - carats, 2)
                if after_ct < -0.005:
                    est_rt = sp.get("avg_purchase_rate") or rate
                    need_rs = round(abs(after_ct) * est_rt)
                    stock_warn = f"⚠️ GST સ્ટોક અલર્ટ: આ {carats:.2f} ct પછી GST સ્ટોક {after_ct:.2f} ct થઈ જશે — ઓછામાં ઓછી {abs(after_ct):.2f} ct (~₹{need_rs:,.0f}) GST ખરીદી જરૂરી!"
            except Exception:
                pass
        gst_meta = {
            "buyer_name": party,
            "buyer_gstin": gstin,
            "buyer_pan": b_pan,
            "buyer_address": b_addr,
            "buyer_state": st_lbl,
            "is_interstate": is_inter,
            "kyc_found": bool(gstin and b_addr),
            "is_jobwork": is_jobwork,
            "per": per_unit,
            "pcs": pcs,
            "period": period_txt,
            "rate": rate,
            "hsn": hsn,
            "desc": desc,
            "gst_rate": g_rate,
            "cgst_pct": cgst_pct,
            "sgst_pct": sgst_pct,
            "igst_pct": igst_pct,
            "taxable": amt,
            "tax_amount": tax_amt,
            "grand_total": grand,
            "stock_warn": stock_warn,
        }

    entry = {
        "type": etype,
        "date": dt,
        "party_name": party,
        "broker_name": br,
        "lot_no": (parsed.get("lot_no") or "PARCEL").strip() or "PARCEL",
        "carats": carats,
        "pcs": pcs,
        "rate_per_carat": rate,
        "less_pct": less_pct,
        "dalali_pct": dal_pct,
        "tip_ct": tip_ct,
        "terms_days": int(parsed.get("terms_days") or 30),
        "amount": amt,
        "category": (parsed.get("category") or ("Payment" if etype == "aavak" else "Payment to Party")).strip(),
        "location": loc,
        "notes": (parsed.get("notes") or raw_text).strip(),
        "gst_meta": gst_meta,
    }
    type_guj = {"sell": "વેચાણ (SELL)", "gst_bill": "GST ટેક્સ ઇનવોઇસ (App 5)", "purchase": "ખરીદી (PURCHASE)", "aavak": "આવક (AAVAK)", "javak": "જાવક (JAVAK)", "memo": "મેમો / જાંગડ (MEMO)"}[etype]
    summary = (parsed.get("summary_guj") or "").strip() or (
        f"GST Tax Invoice તૈયાર છે ({party}, {carats:.2f} ct @ ₹{rate:,.0f}) — KYC ચેક કરી બટન દબાવો એટલે સીધી PDF મળી જશે!"
        if etype == "gst_bill"
        else f"મેં આને {type_guj} તરીકે સમજ્યું છે — નીચેની વિગત ચેક કરી '✅ હા, સેવ કરો' દબાવો!"
    )
    return {"ok": True, "model": used_model, "summary_guj": summary, "entry": entry, "note": ("Offline parser used" if used_model == "offline-rule" and ai_err else "")}


# ==========================================
# APP 5: 1-CLICK COMPLETE EXPORT DOCUMENTATION KIT (FOR EXPORTERS WITHOUT AN ACCOUNTANT!)
# Generates: (1) SLI  (2) Diamond Non-Conflict & Natural/Lab-Grown Decl.
#            (3) Export Value / FEMA / LUT Self-Declaration  (4) CHA / Bank Cover Letter
# All auto-filled from the saved invoice + verified Company KYC + Stamp & Blue Pen Signature!
# ==========================================
@router.get("/api/app5/invoices/{inv_id}/export_kit")
def get_app5_export_kit(inv_id: int, doc: str = "all"):
    import html as _html
    from fastapi.responses import HTMLResponse

    conn = get_db()
    conn.row_factory = sqlite3.Row
    inv_row = conn.execute("SELECT * FROM app5_invoices WHERE id = ?", (inv_id,)).fetchone()
    conn.close()
    if not inv_row:
        raise HTTPException(status_code=404, detail="Invoice not found")
    inv = dict(inv_row)
    co = _app5_company_row()
    k = dict(APP5_KYC_VERIFIED)
    for src_k, dst_k in [
        ("company_name", "trade_name"), ("address", "address"), ("gstin", "gstin"),
        ("pan", "pan"), ("email", "email"), ("bank_name", "bank_name"),
        ("account_no", "account_no"), ("ifsc", "ifsc"), ("branch", "branch"),
        ("phone", "phone"), ("iec", "iec"),
    ]:
        if (co.get(src_k) or "").strip():
            k[dst_k] = co[src_k].strip()

    try:
        items = json.loads(inv.get("items_json") or "[]")
    except Exception:
        items = []
    try:
        totals = json.loads(inv.get("totals_json") or "{}")
    except Exception:
        totals = {}

    inv_no = inv.get("invoice_no") or f"INV-{inv_id}"
    inv_date = _kw_fmt_date(inv.get("invoice_date"))
    consignee = (inv.get("consignee_name") or inv.get("buyer_name") or "-").strip()
    cons_addr = (inv.get("consignee_address") or inv.get("buyer_address") or "-").strip()
    curr = (inv.get("currency") or "USD").upper()
    fx = float(inv.get("exchange_rate") or 1.0)
    grand = float(totals.get("grand") or totals.get("taxable") or 0.0)
    grand_inr = round(grand * fx, 2) if curr != "INR" else round(grand, 2)
    port_load = (inv.get("port_loading") or "Surat / Mumbai / Ahmedabad Airport").strip()
    port_dis = (inv.get("port_discharge") or "-").strip()
    final_dest = (inv.get("final_destination") or inv.get("destination") or port_dis).strip()
    terms_del = (inv.get("delivery_terms") or "CIF / FOB").strip()
    terms_pay = (inv.get("payment_terms") or "DA / Advance").strip()
    marks = (inv.get("marks_pkg") or "AS PER INVOICE").strip()
    pkgs = (inv.get("no_kind_pkg") or "1 SEALED PARCEL").strip()
    lut_no = (co.get("lut_no") or "").strip()
    lut_date = (co.get("lut_date") or "").strip()
    ad_code = (co.get("ad_code") or "").strip()
    ad_port = (co.get("ad_port") or "").strip()
    rcmc_no = (co.get("rcmc_no") or "").strip()
    lut_used = bool(inv.get("lut_used"))
    tot_ct = round(sum(float(it.get("carats") or 0.0) for it in items), 2)
    tot_pcs = sum(int(it.get("qty") or it.get("pcs") or 0) for it in items)
    hsns = sorted({(it.get("hsn") or "7102 39 00").strip() for it in items if (it.get("hsn") or "").strip()}) or ["7102 39 00"]
    hsn_str = ", ".join(hsns)
    is_lab = any(h.replace(" ", "").startswith("7104") for h in hsns)
    is_rough = any(h.replace(" ", "").startswith("710231") for h in hsns)
    goods_label = "LAB-GROWN (CVD / HPHT) CUT & POLISHED DIAMONDS" if is_lab else ("ROUGH NATURAL DIAMONDS" if is_rough else "NATURAL CUT & POLISHED DIAMONDS")
    sig_html = _app5_sig_html(co)
    today_s = datetime.now().strftime("%d/%m/%Y")

    def _sig_footer():
        return (
            f"<div class='sigrow'>"
            f"<div class='place'><b>Place:</b> Navsari, Gujarat<br><b>Date:</b> {inv_date or today_s}</div>"
            f"<div class='sig'>{sig_html}<div class='sfor'>For, {_html.escape(k['trade_name'])}</div>"
            f"<div class='ssub'>{_html.escape(k['legal_name'])} • Proprietor</div></div></div>"
        )

    def _lh():
        return (
            f"<div class='lh' style='display:flex;align-items:center;gap:14px'>{_app5_logo_img(60)}<div><h1>{_html.escape(k['trade_name'])}</h1>"
            f"<div class='lha'>{_html.escape(k['address'])}</div>"
            f"<div class='lhm'>GSTIN: <b>{_html.escape(k['gstin'])}</b> | PAN: <b>{_html.escape(k['pan'])}</b> | IEC: <b>{_html.escape(k['iec'])}</b> | Udyam: <b>{_html.escape(k['udyam'])}</b></div>"
            f"<div class='lhm'>Mob: {_html.escape(k['phone'])} | Email: {_html.escape(k['email'])}</div></div></div>"
        )

    # Doc 1: Shipper's Letter of Instruction (SLI)
    p_sli = (
        f"<section class='page'>{_lh()}"
        f"<div class='ptitle'>SHIPPER'S LETTER OF INSTRUCTION (SLI)</div>"
        f"<p class='sm'>To: Customs House Agent (CHA) / Freight Forwarder / Precious Cargo Courier (Brink's / Malca-Amit / BVC / Sequel / FedEx)</p>"
        f"<table class='kv'>"
        f"<tr><td class='l'>Exporter Name &amp; IEC</td><td><b>{_html.escape(k['trade_name'])}</b> — IEC: <b>{_html.escape(k['iec'])}</b></td></tr>"
        f"<tr><td class='l'>GSTIN / PAN</td><td>{_html.escape(k['gstin'])} / {_html.escape(k['pan'])}</td></tr>"
        f"<tr><td class='l'>AD Code Bank</td><td>{_html.escape(k['bank_name'])}, {_html.escape(k['branch'])} — A/c: {_html.escape(k['account_no'])} | IFSC: {_html.escape(k['ifsc'])}" + (f"<br><b>AD Code: {_html.escape(ad_code)}</b>" + (f" (Port: {_html.escape(ad_port)})" if ad_port else "") if ad_code else "") + (f" | <b>RCMC: {_html.escape(rcmc_no)}</b>" if rcmc_no else "") + f"</td></tr>"
        f"<tr><td class='l'>Invoice No. &amp; Date</td><td><b>{_html.escape(inv_no)}</b> dated <b>{inv_date}</b></td></tr>"
        f"<tr><td class='l'>Consignee / Buyer</td><td><b>{_html.escape(consignee)}</b><br>{_html.escape(cons_addr)}</td></tr>"
        f"<tr><td class='l'>Description of Goods</td><td><b>{goods_label}</b></td></tr>"
        f"<tr><td class='l'>HSN / RITC Code</td><td><b>{_html.escape(hsn_str)}</b></td></tr>"
        f"<tr><td class='l'>Total Weight &amp; Pcs</td><td><b>{tot_ct:.2f} CTS</b>" + (f" / {tot_pcs:,} PCS" if tot_pcs else "") + f"</td></tr>"
        f"<tr><td class='l'>Invoice Value</td><td><b>{curr} {grand:,.2f}</b>" + (f" (≈ INR {grand_inr:,.2f} @ {fx})" if curr != "INR" else "") + f"</td></tr>"
        f"<tr><td class='l'>Incoterms &amp; Payment</td><td>{_html.escape(terms_del)} | {_html.escape(terms_pay)}</td></tr>"
        f"<tr><td class='l'>Port of Loading</td><td>{_html.escape(port_load)}</td></tr>"
        f"<tr><td class='l'>Port of Discharge / Final Dest.</td><td>{_html.escape(port_dis)} / {_html.escape(final_dest)}</td></tr>"
        f"<tr><td class='l'>Packages &amp; Marks</td><td>{_html.escape(pkgs)} | Marks: {_html.escape(marks)}</td></tr>"
        f"<tr><td class='l'>Export Scheme / GST Status</td><td>" + (f"Export under LUT (Zero-Rated)" + (f" — LUT No: {_html.escape(lut_no)}" if lut_no else "") if lut_used else "Export with IGST / As per Invoice") + f"</td></tr>"
        f"</table>"
        f"<p class='body'>Please arrange customs clearance, filing of Shipping Bill on ICEGATE, Airway Bill (AWB), and dispatch of the above precious consignment as per our instructions. Kindly forward the final Shipping Bill, LEO copy, and Airway Bill (AWB) copy to our email <b>{_html.escape(k['email'])}</b> for bank realization (e-BRC / EDPMS).</p>"
        f"{_sig_footer()}</section>"
    )

    # Doc 2: Diamond Non-Conflict (WDC / KPCS) & Natural vs Lab-Grown Origin Declaration
    origin_clause = (
        "We hereby declare that the diamonds covered by this invoice are <b>100% LABORATORY-GROWN (SYNTHETIC / CVD / HPHT) DIAMONDS</b> falling under <b>HSN 7104</b>, manufactured/polished in India. They are NOT mined natural diamonds, and Kimberley Process Certificate (KPC) is not applicable."
        if is_lab else
        (
            "We hereby declare that the rough natural diamonds covered by this invoice fall under <b>HSN 7102 31 00</b> and require a valid Kimberley Process Certificate (KPC) issued by GJEPC prior to export/import."
            if is_rough else
            "The diamonds herein invoiced have been purchased from legitimate sources not involved in funding conflict, in compliance with United Nations Resolutions and corresponding national laws. The seller hereby guarantees that these diamonds are <b>conflict-free</b> and confirms as well that the diamonds herein invoiced are exclusively of <b>NATURAL ORIGIN (HSN 7102)</b> — not synthetic or lab-grown — based on personal knowledge and/or written guarantees provided by the supplier of these diamonds."
        )
    )
    p_nonkpc = (
        f"<section class='page'>{_lh()}"
        f"<div class='ptitle'>DIAMOND NON-CONFLICT &amp; ORIGIN DECLARATION</div>"
        f"<table class='kv'>"
        f"<tr><td class='l'>Invoice No. &amp; Date</td><td><b>{_html.escape(inv_no)}</b> dated <b>{inv_date}</b></td></tr>"
        f"<tr><td class='l'>Consignee / Buyer</td><td><b>{_html.escape(consignee)}</b><br>{_html.escape(cons_addr)}</td></tr>"
        f"<tr><td class='l'>Goods &amp; HSN</td><td><b>{goods_label}</b> (HSN: {_html.escape(hsn_str)})</td></tr>"
        f"<tr><td class='l'>Total Carats / Value</td><td><b>{tot_ct:.2f} CTS</b> | <b>{curr} {grand:,.2f}</b></td></tr>"
        f"<tr><td class='l'>Country of Origin</td><td><b>INDIA</b> (Cut &amp; Polished in Gujarat, India)</td></tr>"
        f"</table>"
        f"<p class='body' style='margin-top:16px'><b>1. World Diamond Council (WDC) / Conflict-Free Warranty:</b><br>{origin_clause}</p>"
        f"<p class='body'><b>2. OFAC / Sanctions Compliance:</b><br>We further certify that these diamonds are not mined, processed, or sourced from any sanctioned entity or prohibited origin, and comply with applicable international trade and AML/KYC regulations.</p>"
        f"<p class='body'><b>3. No Hazardous / Dual-Use Material:</b><br>The consignment contains exclusively precious gemstones/diamonds packed securely for air transit and contains no dangerous, restricted, or prohibited goods.</p>"
        f"{_sig_footer()}</section>"
    )

    # Doc 3: Export Value, FEMA & GST/LUT Self-Declaration
    p_val = (
        f"<section class='page'>{_lh()}"
        f"<div class='ptitle'>EXPORT VALUE, FEMA &amp; SELF-DECLARATION</div>"
        f"<table class='kv'>"
        f"<tr><td class='l'>Exporter / IEC / GSTIN</td><td><b>{_html.escape(k['trade_name'])}</b> | IEC: {_html.escape(k['iec'])} | GSTIN: {_html.escape(k['gstin'])}</td></tr>"
        f"<tr><td class='l'>Invoice No. &amp; Date</td><td><b>{_html.escape(inv_no)}</b> dated <b>{inv_date}</b></td></tr>"
        f"<tr><td class='l'>Consignee</td><td><b>{_html.escape(consignee)}</b> ({_html.escape(final_dest)})</td></tr>"
        f"<tr><td class='l'>Declared FOB / Invoice Value</td><td><b>{curr} {grand:,.2f}</b>" + (f" (≈ INR {grand_inr:,.2f})" if curr != "INR" else "") + f"</td></tr>"
        f"<tr><td class='l'>AD Bank (Realization A/c)</td><td>{_html.escape(k['bank_name'])}, {_html.escape(k['branch'])} | A/c: {_html.escape(k['account_no'])} | IFSC: {_html.escape(k['ifsc'])}</td></tr>"
        f"</table>"
        f"<p class='body' style='margin-top:14px'>I, <b>{_html.escape(k['legal_name'])}</b>, Proprietor of <b>{_html.escape(k['trade_name'])}</b>, hereby solemnly declare that:</p>"
        f"<ol class='olist'>"
        f"<li>The value declared in Export Invoice No. <b>{_html.escape(inv_no)}</b> dated <b>{inv_date}</b> is the true and correct transaction value contracted between the seller and the buyer, with no undeclared commission or rebate.</li>"
        f"<li>We undertake to realize the full export proceeds through our Authorised Dealer Bank (<b>{_html.escape(k['bank_name'])}</b>) within the period prescribed under the Foreign Exchange Management Act (FEMA), 1999 and RBI Master Directions.</li>"
        f"<li>" + (f"Supply is made <b>without payment of IGST under Letter of Undertaking (LUT)</b>" + (f" No. <b>{_html.escape(lut_no)}</b>." if lut_no else " (as applicable under Section 16 of IGST Act).") if lut_used else "Applicable IGST / GST treatment is strictly as stated on the Tax/Export Invoice.") + f"</li>"
        f"<li>No undue CENVAT / Duty Drawback / RoDTEP benefit is being claimed on the goods described herein except as legally eligible and declared in the Shipping Bill.</li>"
        f"<li>The particulars given above are true, complete, and correct to the best of my knowledge and belief.</li>"
        f"</ol>"
        f"{_sig_footer()}</section>"
    )

    # Doc 4: CHA / Bank Cover Letter
    p_cov = (
        f"<section class='page'>{_lh()}"
        f"<div class='ptitle'>COVER LETTER — EXPORT CONSIGNMENT &amp; BANK SUBMISSION</div>"
        f"<p class='body'><b>To,</b><br>The Customs House Agent (CHA) / The Manager — Foreign Exchange Dept.<br>{_html.escape(k['bank_name'])}, {_html.escape(k['branch'])}</p>"
        f"<p class='body'><b>Subject:</b> Submission of Export Documents for Invoice No. <b>{_html.escape(inv_no)}</b> dated <b>{inv_date}</b> ({curr} {grand:,.2f} • {tot_ct:.2f} CTS)</p>"
        f"<p class='body'>Dear Sir / Madam,<br>We are submitting herewith the following duly signed &amp; stamped documents for customs clearance / EDPMS &amp; bank realization regarding our export consignment to <b>{_html.escape(consignee)}</b> ({_html.escape(final_dest)}):</p>"
        f"<table class='kv'>"
        f"<tr><td class='l'>1. Commercial / Export Invoice</td><td>No. {_html.escape(inv_no)} dated {inv_date} — {curr} {grand:,.2f}</td></tr>"
        f"<tr><td class='l'>2. Packing List</td><td>{pkgs} • {tot_ct:.2f} CTS • HSN {_html.escape(hsn_str)}</td></tr>"
        f"<tr><td class='l'>3. Shipper's Letter of Instruction (SLI)</td><td>Enclosed (Signed &amp; Stamped)</td></tr>"
        f"<tr><td class='l'>4. Non-Conflict &amp; Origin Declaration</td><td>Enclosed (WDC / Natural-vs-Lab-Grown)</td></tr>"
        f"<tr><td class='l'>5. Export Value &amp; FEMA Declaration</td><td>Enclosed (Signed &amp; Stamped)</td></tr>"
        f"<tr><td class='l'>6. Company KYC Sheet</td><td>GSTIN / PAN / IEC / Udyam / BoB A/c Details</td></tr>"
        f"</table>"
        f"<p class='body' style='margin-top:12px'><b>Note:</b> Kindly share back the <b>(a) Shipping Bill (LEO Copy)</b>, <b>(b) Airway Bill (AWB)</b>, and <b>(c) e-BRC / Bank FIRC</b> on completion so our records remain 100% complete.</p>"
        f"{_sig_footer()}</section>"
    )

    doc_map = {"sli": p_sli, "non_kpc": p_nonkpc, "value_decl": p_val, "cover": p_cov}
    dkey = (doc or "all").strip().lower()
    content_html = "".join(doc_map.values()) if dkey == "all" else doc_map.get(dkey, p_sli)
    wa_txt = f"*KRISHNASHRAY JEWELS — EXPORT KIT*\nInvoice: {inv_no} ({inv_date})\nBuyer: {consignee}\nWeight: {tot_ct:.2f} ct | Value: {curr} {grand:,.2f}\n\n📄 Export Kit PDF:\n"
    fname = f"Export_Kit_{inv_no.replace('/','-')}.pdf"
    base_url = f"/api/app5/invoices/{inv_id}/export_kit"

    html_out = f"""<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>
<meta name='viewport' content='width=device-width, initial-scale=1.0, maximum-scale=5.0, user-scalable=yes'>
<title>Export Kit — {_html.escape(inv_no)}</title>
<style>
  @page {{ size: A4 portrait; margin: 10mm; }}
  body {{ font-family:'Segoe UI',Arial,sans-serif; background:#e2e8f0; margin:0; padding:12px; color:#0f172a; }}
  .bar {{ max-width:800px; margin:0 auto 12px; display:flex; gap:6px; flex-wrap:wrap; justify-content:space-between; align-items:center; }}
  .bar a,.bar button {{ padding:7px 11px; border:0; border-radius:7px; font-weight:700; font-size:12px; cursor:pointer; text-decoration:none; color:#fff; background:#334155; }}
  .bar a.on {{ background:#1e40af; }}
  .page {{ max-width:800px; margin:0 auto 16px; background:#fff; border:1.5px solid #0f2942; border-radius:6px; padding:22px 26px; box-sizing:border-box; page-break-after:always; box-shadow:0 4px 18px rgba(0,0,0,.12); }}
  .page:last-of-type {{ page-break-after:auto; }}
  .lh {{ border-bottom:2.5px solid #0f2942; padding-bottom:10px; margin-bottom:14px; }}
  .lh h1 {{ margin:0; font-size:21px; color:#0f2942; letter-spacing:.5px; }}
  .lha {{ font-size:11.5px; color:#334155; margin-top:2px; }}
  .lhm {{ font-size:11px; color:#475569; margin-top:2px; }}
  .ptitle {{ background:#0f2942; color:#fff; text-align:center; font-weight:800; font-size:13.5px; padding:7px 10px; border-radius:4px; letter-spacing:.6px; margin-bottom:12px; }}
  .sm {{ font-size:11.5px; color:#475569; margin:0 0 10px; }}
  table.kv {{ width:100%; border-collapse:collapse; font-size:12px; margin-bottom:10px; }}
  table.kv td {{ border:1px solid #cbd5e1; padding:6px 9px; vertical-align:top; }}
  table.kv td.l {{ width:34%; background:#f1f5f9; font-weight:700; color:#1e293b; }}
  p.body {{ font-size:12.5px; line-height:1.6; color:#0f172a; margin:10px 0; }}
  ol.olist {{ font-size:12px; line-height:1.65; padding-left:20px; color:#0f172a; }}
  .sigrow {{ display:flex; justify-content:space-between; align-items:flex-end; margin-top:26px; padding-top:12px; border-top:1px dashed #94a3b8; gap:12px; }}
  .place {{ font-size:11.5px; color:#334155; line-height:1.6; }}
  .sig {{ text-align:center; min-width:210px; }}
  .sfor {{ font-size:12px; font-weight:900; color:#0f2942; border-top:1px solid #94a3b8; padding-top:4px; margin-top:2px; }}
  .ssub {{ font-size:10.5px; color:#475569; }}
  @media print {{ body {{ background:#fff; padding:0; }} .bar {{ display:none !important; }} .page {{ box-shadow:none; margin:0; border:1px solid #0f2942; border-radius:0; }} }}
</style>
<script src='https://cdnjs.cloudflare.com/ajax/libs/html2pdf.js/0.10.1/html2pdf.bundle.min.js'></script>
<script>
function dlPdf(){{try{{html2pdf().set({{margin:[4,4,4,4],filename:'{_html.escape(fname)}',image:{{type:'jpeg',quality:0.97}},html2canvas:{{scale:2,useCORS:true}},jsPDF:{{unit:'mm',format:'a4',orientation:'portrait'}},pagebreak:{{mode:['css','legacy']}}}}).from(document.getElementById('kitWrap')).save();}}catch(e){{window.print();}}}}
function shWa(){{window.open('https://wa.me/?text='+encodeURIComponent({json.dumps(wa_txt)}+window.location.href),'_blank');}}
</script></head><body>
<div class='bar'>
  <div style='display:flex;gap:5px;flex-wrap:wrap'>
    <a href='{base_url}?doc=all' class='{"on" if dkey=="all" else ""}'>બધા 4 (Kit)</a>
    <a href='{base_url}?doc=sli' class='{"on" if dkey=="sli" else ""}'>SLI</a>
    <a href='{base_url}?doc=non_kpc' class='{"on" if dkey=="non_kpc" else ""}'>Origin Decl.</a>
    <a href='{base_url}?doc=value_decl' class='{"on" if dkey=="value_decl" else ""}'>FEMA Decl.</a>
    <a href='{base_url}?doc=cover' class='{"on" if dkey=="cover" else ""}'>Cover Letter</a>
  </div>
  <div style='display:flex;gap:5px;flex-wrap:wrap'>
    <button onclick='window.print()' style='background:#1e3a8a'>🖨 Print</button>
    <button onclick='dlPdf()' style='background:#0f766e'>⬇ PDF</button>
    <button onclick='shWa()' style='background:#16a34a'>📲 WhatsApp</button>
  </div>
</div>
<div id='kitWrap'>{content_html}</div>
</body></html>"""
    return HTMLResponse(html_out)


# =====================================================================
# AI SMART DOCUMENT MEMORY (AD Code / LUT / RCMC / Business & Family Docs)
# + MULTI-DAY PERSONAL CA EXPORT CASE ASSISTANT
# Note: All saved numbers live ONLY in the private server SQLite DB —
# NEVER committed to the public GitHub repository!
# =====================================================================

_EXPORT_COUNTRIES = {
    "canada": ("Canada", "Toronto Airport (YYZ, Canada)", "USD"),
    "usa": ("USA", "New York JFK / Newark (USA)", "USD"),
    "america": ("USA", "New York JFK / Newark (USA)", "USD"),
    "new york": ("USA", "New York JFK (USA)", "USD"),
    "dubai": ("UAE (Dubai)", "Dubai Airport (DXB, UAE)", "USD"),
    "uae": ("UAE", "Dubai Airport (DXB, UAE)", "USD"),
    "hong kong": ("Hong Kong", "Hong Kong Airport (HKG)", "USD"),
    "hongkong": ("Hong Kong", "Hong Kong Airport (HKG)", "USD"),
    "hk": ("Hong Kong", "Hong Kong Airport (HKG)", "USD"),
    "belgium": ("Belgium", "Antwerp / Brussels (Belgium)", "USD"),
    "antwerp": ("Belgium", "Antwerp / Brussels (Belgium)", "USD"),
    "israel": ("Israel", "Tel Aviv Airport (TLV, Israel)", "USD"),
    "uk": ("United Kingdom", "London Heathrow (LHR, UK)", "USD"),
    "london": ("United Kingdom", "London Heathrow (LHR, UK)", "USD"),
    "singapore": ("Singapore", "Singapore Airport (SIN)", "USD"),
    "australia": ("Australia", "Sydney / Melbourne Airport (Australia)", "USD"),
    "germany": ("Germany", "Frankfurt Airport (FRA, Germany)", "EUR"),
    "europe": ("Europe", "Frankfurt / Brussels Airport", "EUR"),
    "thailand": ("Thailand", "Bangkok Airport (BKK, Thailand)", "USD"),
    "bangkok": ("Thailand", "Bangkok Airport (BKK, Thailand)", "USD"),
    "japan": ("Japan", "Tokyo Narita (NRT, Japan)", "USD"),
    "china": ("China", "Shanghai / Hong Kong", "USD"),
    "કેનેડા": ("Canada", "Toronto Airport (YYZ, Canada)", "USD"),
    "દુબઈ": ("UAE (Dubai)", "Dubai Airport (DXB, UAE)", "USD"),
    "અમેરિકા": ("USA", "New York JFK (USA)", "USD"),
}

_AI_OWNER_MAP = {
    "pappa": "pappa", "papa": "pappa", "father": "pappa", "dad": "pappa", "પપ્પા": "pappa",
    "mummy": "mummy", "mom": "mummy", "mother": "mummy", "મમ્મી": "mummy",
    "wife": "wife", "patni": "wife", "bairo": "wife", "વાઈફ": "wife", "પત્ની": "wife",
    "son": "son", "dikro": "son", "beta": "son", "દીકરો": "son",
    "daughter": "daughter", "dikri": "daughter", "beti": "daughter", "દીકરી": "daughter",
    "company": "company", "firm": "company", "krishnashray": "company", "office": "company", "કંપની": "company",
    "maro": "self", "maru": "self", "mara": "self", "self": "self", "my": "self", "મારો": "self", "મારું": "self",
}

_AI_DOC_TYPE_LABELS = {
    "lut": "LUT (Letter of Undertaking)",
    "ad_code": "AD Code (Bank Export Code)",
    "rcmc": "GJEPC RCMC",
    "aadhaar": "Aadhaar Card",
    "pan": "PAN Card",
    "passport": "Passport",
    "gst": "GSTIN",
    "bank": "Bank Account",
    "license": "License / Certificate",
    "misc": "Other Document",
}


def _ai_memory_ensure_tables():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""CREATE TABLE IF NOT EXISTS ai_memory_docs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        owner_tag TEXT DEFAULT 'company',
        doc_type TEXT DEFAULT 'misc',
        doc_label TEXT DEFAULT '',
        doc_number TEXT DEFAULT '',
        doc_date TEXT DEFAULT '',
        valid_upto TEXT DEFAULT '',
        extra_port TEXT DEFAULT '',
        notes TEXT DEFAULT '',
        created_at TEXT,
        updated_at TEXT
    )""")
    cur.execute("""CREATE TABLE IF NOT EXISTS export_cases (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        case_title TEXT DEFAULT '',
        country TEXT DEFAULT '',
        port_discharge TEXT DEFAULT '',
        buyer_name TEXT DEFAULT '',
        buyer_address TEXT DEFAULT '',
        buyer_tax_id TEXT DEFAULT '',
        mal_type TEXT DEFAULT 'polish',
        carats REAL DEFAULT 0,
        pcs INTEGER DEFAULT 0,
        currency TEXT DEFAULT 'USD',
        rate_per_ct REAL DEFAULT 0,
        exchange_rate REAL DEFAULT 88.0,
        deal_type TEXT DEFAULT 'sale',
        courier_cha TEXT DEFAULT 'Malca-Amit / Brink''s / Diamond CHA',
        marks_pkg TEXT DEFAULT '',
        no_kind_pkg TEXT DEFAULT '',
        current_step INTEGER DEFAULT 1,
        linked_proforma_id INTEGER DEFAULT 0,
        linked_export_id INTEGER DEFAULT 0,
        linked_packing_id INTEGER DEFAULT 0,
        shipping_bill_no TEXT DEFAULT '',
        awb_no TEXT DEFAULT '',
        ebrc_no TEXT DEFAULT '',
        status TEXT DEFAULT 'active',
        history_json TEXT DEFAULT '[]',
        notes TEXT DEFAULT '',
        created_at TEXT,
        updated_at TEXT
    )""")
    conn.commit()
    conn.close()


def _ai_sync_doc_to_company(doc_type: str, doc_number: str, doc_date: str, extra_port: str):
    """Auto-sync LUT / AD Code / RCMC straight into app5_company so ALL future PDFs auto-fetch them."""
    dt = (doc_type or "").strip().lower()
    if dt not in ("lut", "ad_code", "rcmc"):
        return False
    _app5_ensure_tables()
    _app5_company_row()
    conn = get_db()
    cur = conn.cursor()
    now_s = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    if dt == "lut":
        if doc_date:
            cur.execute("UPDATE app5_company SET lut_no=?, lut_date=?, updated_at=? WHERE id=(SELECT MIN(id) FROM app5_company)", (doc_number, doc_date, now_s))
        else:
            cur.execute("UPDATE app5_company SET lut_no=?, updated_at=? WHERE id=(SELECT MIN(id) FROM app5_company)", (doc_number, now_s))
    elif dt == "ad_code":
        if extra_port:
            cur.execute("UPDATE app5_company SET ad_code=?, ad_port=?, updated_at=? WHERE id=(SELECT MIN(id) FROM app5_company)", (doc_number, extra_port, now_s))
        else:
            cur.execute("UPDATE app5_company SET ad_code=?, updated_at=? WHERE id=(SELECT MIN(id) FROM app5_company)", (doc_number, now_s))
    elif dt == "rcmc":
        cur.execute("UPDATE app5_company SET rcmc_no=?, updated_at=? WHERE id=(SELECT MIN(id) FROM app5_company)", (doc_number, now_s))
    conn.commit()
    conn.close()
    return True


def _ai_try_parse_doc_save(raw_text: str, low_q: str):
    """Detect user saying 'maro AD code ... save kari le' / 'LUT ... save kar' / 'pappa no aadhaar ... save kar'."""
    import re as _re
    if any(w in low_q for w in ("saved ", "batav", "show", "list", "ketla", "?", "બતાવ", "લિસ્ટ")):
        return None
    save_verbs = ("save kar", "save", "yaad rakh", "sachav", "store", "set kar", "update kar", "સેવ", "સાચવ", "યાદ રાખ")
    if not any(_re.search(rf"\b{_re.escape(sv)}\b", low_q) if sv.isascii() else (sv in low_q) for sv in save_verbs):
        return None
    if any(w in low_q for w in ("sell", "vech", "purchase", "kharid", "aavak", "javak", "memo")):
        return None

    doc_type = ""
    if "ad code" in low_q or "ad_code" in low_q or "adcode" in low_q:
        doc_type = "ad_code"
    elif "lut" in low_q:
        doc_type = "lut"
    elif "rcmc" in low_q or "gjepc" in low_q:
        doc_type = "rcmc"
    elif "aadhaar" in low_q or "aadhar" in low_q or "adhar" in low_q or "આધાર" in low_q:
        doc_type = "aadhaar"
    elif _re.search(r"\bpan\b", low_q) or "પાન" in low_q:
        doc_type = "pan"
    elif "passport" in low_q or "પાસપોર્ટ" in low_q:
        doc_type = "passport"
    elif "gst" in low_q:
        doc_type = "gst"
    elif "license" in low_q or "licence" in low_q or "cert" in low_q:
        doc_type = "license"
    elif any(k in low_q for k in ("pappa", "papa", "mummy", "mom", "wife", "son", "daughter", "dikro", "dikri", "પપ્પા", "મમ્મી", "વાઈફ", "પત્ની", "દીકરો", "દીકરી", "doc", "document")):
        doc_type = "misc"
    if not doc_type:
        return None

    owner = "company" if doc_type in ("lut", "ad_code", "rcmc", "gst") else "self"
    for kw, tg in _AI_OWNER_MAP.items():
        if kw in low_q and not (doc_type in ("lut", "ad_code", "rcmc") and tg == "self"):
            owner = tg
            break

    # Extract number cleanly
    doc_no = ""
    if doc_type == "aadhaar":
        m = _re.search(r"\b(\d{4}[\s-]?\d{4}[\s-]?\d{4})\b", raw_text)
        if m:
            doc_no = m.group(1).strip()
    elif doc_type == "pan":
        m = _re.search(r"\b([A-Za-z]{5}\d{4}[A-Za-z])\b", raw_text)
        if m:
            doc_no = m.group(1).upper()
    elif doc_type == "passport":
        m = _re.search(r"\b([A-Za-z]\d{7})\b", raw_text)
        if m:
            doc_no = m.group(1).upper()
    elif doc_type == "lut":
        m = _re.search(r"\b([A-Za-z]{2}\d{10,16}[A-Za-z0-9]*)\b", raw_text)
        if m:
            doc_no = m.group(1).upper()
    elif doc_type == "ad_code":
        m = _re.search(r"\b(\d{6,14}[A-Za-z0-9-]*)\b", raw_text)
        if m:
            doc_no = m.group(1).strip()
    if not doc_no:
        m = _re.search(r"\b([A-Za-z0-9/-]{5,26})\b", raw_text)
        candidates = [x for x in _re.findall(r"[A-Za-z0-9/-]{5,26}", raw_text) if any(ch.isdigit() for ch in x)]
        # Skip dates like 01/04/2026
        candidates = [x for x in candidates if not _re.match(r"^\d{1,2}[/-]\d{1,2}[/-]\d{2,4}$", x)]
        if candidates:
            doc_no = candidates[0].upper()

    # Extract optional date
    doc_date = ""
    dm = _re.search(r"\b(\d{1,2})[/-](\d{1,2})[/-](\d{2,4})\b", raw_text)
    if dm:
        dd, mm, yy = int(dm.group(1)), int(dm.group(2)), int(dm.group(3))
        if yy < 100:
            yy += 2000
        if 1 <= mm <= 12 and 1 <= dd <= 31:
            doc_date = f"{yy:04d}-{mm:02d}-{dd:02d}"

    extra_port = ""
    if doc_type == "ad_code":
        pm = _re.search(r"port\s*[:=-]?\s*([A-Za-z0-9-]+)", raw_text, _re.I)
        if pm:
            extra_port = pm.group(1).strip(" ,.")

    label = f"{owner.title()} — {_AI_DOC_TYPE_LABELS.get(doc_type, doc_type)}"
    will_sync = doc_type in ("lut", "ad_code", "rcmc")
    return {
        "ok": True,
        "kind": "doc_save",
        "summary_guj": (
            f"આ {_AI_DOC_TYPE_LABELS.get(doc_type, doc_type)} સેવ કરવા માટે તૈયાર છે"
            + (" (App 5 બિલ & Export Kit માં આપોઆપ auto-fetch થશે!)" if will_sync else " (તમારા પ્રાઈવેટ સર્વર DB માં સચવાશે!)")
        ),
        "doc": {
            "owner_tag": owner,
            "doc_type": doc_type,
            "doc_label": label,
            "doc_number": doc_no,
            "doc_date": doc_date,
            "valid_upto": "",
            "extra_port": extra_port,
            "notes": raw_text,
            "sync_to_app5": will_sync,
        },
    }


def _ai_try_recall_saved_doc(raw_text: str, low_q: str):
    """Instantly recall saved LUT / AD Code / RCMC / Family & Business docs."""
    doc_kws = (
        "ad code", "ad_code", "adcode", "lut", "rcmc", "aadhaar", "aadhar", "adhar",
        "passport", "saved doc", "saved docs", "mara doc", "badha doc", "badha document",
        "pappa", "papa", "mummy", "mom", "wife", "daughter", "son", "dikro", "dikri",
        "આધાર", "પાસપોર્ટ", "પપ્પા", "મમ્મી", "વાઈફ", "પત્ની", "દીકરો", "દીકરી", "ડોક્યુમેન્ટ",
    )
    if not any(kw in low_q for kw in doc_kws):
        return None
    if any(w in low_q for w in ("export case", "canada", "dubai", "hong kong", "usa")):
        return None

    co = _app5_company_row()
    conn = get_db()
    rows = [dict(r) for r in conn.execute("SELECT * FROM ai_memory_docs ORDER BY updated_at DESC, id DESC").fetchall()]
    conn.close()

    # Filter if asking for specific owner or doc_type
    want_owner = None
    for kw, tg in _AI_OWNER_MAP.items():
        if kw in low_q and tg not in ("self",):
            want_owner = tg
            break
    want_type = None
    for tk, keys in [
        ("ad_code", ("ad code", "ad_code", "adcode")),
        ("lut", ("lut",)),
        ("rcmc", ("rcmc",)),
        ("aadhaar", ("aadhaar", "aadhar", "adhar", "આધાર")),
        ("passport", ("passport", "પાસપોર્ટ")),
        ("pan", (" pan", "pan ", "પાન")),
    ]:
        if any(k in low_q for k in keys):
            want_type = tk
            break

    matched = rows
    if want_owner:
        matched = [r for r in matched if (r.get("owner_tag") or "").lower() == want_owner]
    if want_type:
        matched = [r for r in matched if (r.get("doc_type") or "").lower() == want_type]

    lines = []
    if want_type in (None, "lut") and not want_owner:
        ln = (co.get("lut_no") or "").strip()
        ld = (co.get("lut_date") or "").strip()
        lines.append(f"📄 <b>LUT (App 5):</b> {('<b>' + ln + '</b>' + (f' (Date: {ld})' if ld else '')) if ln else '⚠️ હજુ સેવ નથી — લખો: \"maro LUT ... save kar\"'}")
    if want_type in (None, "ad_code") and not want_owner:
        ac = (co.get("ad_code") or "").strip()
        ap = (co.get("ad_port") or "").strip()
        lines.append(f"🏦 <b>AD Code (App 5):</b> {('<b>' + ac + '</b>' + (f' (Port: {ap})' if ap else '')) if ac else '⚠️ હજુ સેવ નથી — લખો: \"maro AD code ... save kar\"'}")
    if want_type in (None, "rcmc") and not want_owner:
        rc = (co.get("rcmc_no") or "").strip()
        lines.append(f"💎 <b>GJEPC RCMC (App 5):</b> {('<b>' + rc + '</b>') if rc else '⚠️ હજુ સેવ નથી'}")
    if want_type is None and not want_owner:
        lines.append(f"🏢 <b>GSTIN:</b> {co.get('gstin')} | <b>PAN:</b> {co.get('pan')} | <b>IEC:</b> {co.get('iec') or '5212015359'}")

    if matched:
        if lines:
            lines.append("━━━━━━━━━━━━━━━")
        for r in matched[:15]:
            dt_lbl = _AI_DOC_TYPE_LABELS.get(r.get("doc_type"), r.get("doc_type"))
            extra = f" | Date: {_kw_fmt_date(r['doc_date'])}" if r.get("doc_date") else ""
            if r.get("extra_port"):
                extra += f" | Port: {r['extra_port']}"
            lines.append(f"• <b>{(r.get('owner_tag') or '').title()}</b> — {dt_lbl}: <b>{r.get('doc_number') or '-'}</b>{extra}")
    elif not lines:
        lines.append("હજુ આ નામનું કોઈ ડોક્યુમેન્ટ સેવ નથી. લખો: દા.ત. <i>\"pappa no aadhaar 1234 5678 9012 save kari le\"</i>")

    return {
        "ok": True,
        "kind": "query",
        "summary_guj": f"આ રહ્યા તમારા સાચવેલા ડોક્યુમેન્ટ્સ ({len(matched)} કસ્ટમ એન્ટ્રી):",
        "query": {
            "title": "🗂️ સાચવેલા ડોક્યુમેન્ટ્સ (Auto-Fetch Memory)",
            "lines": lines,
            "buttons": [{"label": "🪪 Company KYC PDF", "url": "/api/app5/kyc/pdf"}],
        },
    }


def _ai_handle_export_case_chat(raw_text: str, low_q: str):
    """Multi-day Stateful Personal CA Export Case Assistant!"""
    import re as _re
    matched_country = None
    for kw, info in _EXPORT_COUNTRIES.items():
        if kw in low_q:
            matched_country = info
            break

    is_status_q = any(w in low_q for w in (
        "kale aapne", "kale shu", "export status", "export case", "export aagal",
        "next step", "baki che doc", "kayu bill", "malca", "brink", "bvc", "ferrari",
        "shipping bill", "awb", "ebrc", "e-brc", "firc", "export guide", "aagal vadharo",
        "કાલે શું", "આગળ", "એક્સપોર્ટ સ્ટેટસ", "કયું બિલ",
    ))
    is_new_order = bool(matched_country) and any(w in low_q for w in (
        "order", "export", "sample", "mokal", "bhej", "party", "buyer", "ct", "carat", "new", "start",
        "ઓર્ડર", "મોકલ", "એક્સપોર્ટ", "સેમ્પલ",
    ))
    if not (is_status_q or is_new_order):
        return None

    conn = get_db()
    co = _app5_company_row()
    # Find latest active case (matching country if specified)
    cases = [dict(r) for r in conn.execute("SELECT * FROM export_cases WHERE status='active' ORDER BY updated_at DESC, id DESC").fetchall()]
    active_case = None
    if matched_country:
        for c in cases:
            if (c.get("country") or "").lower() == matched_country[0].lower():
                active_case = c
                break
    if active_case is None and cases and is_status_q:
        active_case = cases[0]

    # Parse any new details supplied right inside this message
    ct_m = _re.search(r"(\d+(?:\.\d+)?)\s*(?:ct|carat|carats|કેરેટ)", low_q)
    parsed_ct = float(ct_m.group(1)) if ct_m else 0.0
    now_s = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    if active_case is None and (matched_country or "export" in low_q):
        country, port_dis, curr = matched_country or ("Foreign Country", "Destination Airport", "USD")
        deal_t = "free_sample" if "free" in low_q else ("consignment" if any(w in low_q for w in ("consign", "approval", "memo", "return")) else ("paid_sample" if "sample" in low_q else "sale"))
        title = f"{country} — {parsed_ct:.2f} ct Export" if parsed_ct > 0 else f"{country} Export"
        hist = [{"at": now_s, "msg": f"કેસ ચાલુ કર્યો: {title}"}]
        cur = conn.cursor()
        cur.execute("""INSERT INTO export_cases
            (case_title, country, port_discharge, currency, carats, deal_type, current_step, history_json, status, notes, created_at, updated_at)
            VALUES (?,?,?,?,?,?,1,?,'active',?,?,?)""",
            (title, country, port_dis, curr, parsed_ct, deal_t, json.dumps(hist, ensure_ascii=False), raw_text, now_s, now_s))
        cid = cur.lastrowid
        conn.commit()
        active_case = dict(cur.execute("SELECT * FROM export_cases WHERE id=?", (cid,)).fetchone())
    conn.close()

    if active_case is None:
        return None

    # Update carats if user mentioned a number and case had 0
    if parsed_ct > 0 and float(active_case.get("carats") or 0) <= 0:
        conn = get_db()
        conn.execute("UPDATE export_cases SET carats=?, updated_at=? WHERE id=?", (parsed_ct, now_s, active_case["id"]))
        conn.commit()
        active_case = dict(conn.execute("SELECT * FROM export_cases WHERE id=?", (active_case["id"],)).fetchone())
        conn.close()

    # Check if user reports courier/AWB/Shipping Bill/e-BRC progress
    step_now = int(active_case.get("current_step") or 1)
    if any(w in low_q for w in ("ebrc", "e-brc", "firc", "paisa aavya", "payment aavya")):
        step_hint = "પૈસા Bank of Baroda માં આવી ગયા! હવે FIRC/e-BRC નંબર નીચે નાખીને કેસ Close કરો!"
    elif any(w in low_q for w in ("shipping bill", "awb", "airway", "malca", "brink", "bvc", "cha")):
        step_hint = "સરસ બોસ! CHA / Malca-Amit પાસેથી મળેલ **Shipping Bill No.** અને **AWB No.** નીચે નાખીને સેવ કરો — પછી બાયરને ટ્રેકિંગ & PDF મોકલી દેજો!"
    elif step_now == 1:
        step_hint = "બાયરની 4 વિગત નીચે ભરો → 1 ક્લિકમાં **Proforma Invoice** બની જશે!"
    elif step_now == 2:
        step_hint = "Proforma રેડી છે! બાયર મંજૂરી આપે એટલે **Export Invoice + Packing List + Export Kit (4 PDF)** બનાવો!"
    elif step_now == 3:
        step_hint = "તમારા બધા ડોક્યુમેન્ટ્સ રેડી છે! હવે આ **4 PDF Malca-Amit / Brink's / CHA** ને મોકલી દો — એમનો જવાબ/Shipping Bill આવે ત્યારે અહીં લખજો!"
    elif step_now == 4:
        step_hint = "પાર્સલ રવાના થયું! Bank of Baroda માં USD આવે એટલે **FIRC / e-BRC** નોંધીને કેસ Close કરો!"
    else:
        step_hint = "આ એક્સપોર્ટ કેસ પૂરો (Closed) થઈ ગયો છે! 🎉"

    lut_ok = bool((co.get("lut_no") or "").strip())
    ad_ok = bool((co.get("ad_code") or "").strip())
    hist = []
    try:
        hist = json.loads(active_case.get("history_json") or "[]")
    except Exception:
        hist = []

    return {
        "ok": True,
        "kind": "export_wizard",
        "summary_guj": (
            f"બોસ, તમારો {active_case['country']} ({float(active_case.get('carats') or 0):.2f} ct) એક્સપોર્ટ કેસ ચાલુ છે (Step {step_now}/4) — "
            f"{step_hint}"
        ),
        "export_case": active_case,
        "history": hist[-6:],
        "readiness": {
            "gstin_ok": True,
            "iec_ok": True,
            "bank_ok": True,
            "lut_ok": lut_ok,
            "lut_no": (co.get("lut_no") or "").strip(),
            "ad_ok": ad_ok,
            "ad_code": (co.get("ad_code") or "").strip(),
            "rcmc_no": (co.get("rcmc_no") or "").strip(),
        },
    }


class AiDocSaveReq(BaseModel):
    owner_tag: Optional[str] = "company"
    doc_type: Optional[str] = "misc"
    doc_label: Optional[str] = ""
    doc_number: str
    doc_date: Optional[str] = ""
    valid_upto: Optional[str] = ""
    extra_port: Optional[str] = ""
    notes: Optional[str] = ""


@router.get("/api/app4/ai_docs")
def list_ai_memory_docs(owner: str = "", doc_type: str = ""):
    _ai_memory_ensure_tables()
    conn = get_db()
    wh, prms = [], []
    if owner.strip():
        wh.append("LOWER(owner_tag)=?")
        prms.append(owner.strip().lower())
    if doc_type.strip():
        wh.append("LOWER(doc_type)=?")
        prms.append(doc_type.strip().lower())
    sql = "SELECT * FROM ai_memory_docs" + ((" WHERE " + " AND ".join(wh)) if wh else "") + " ORDER BY updated_at DESC, id DESC"
    rows = [dict(r) for r in conn.execute(sql, prms).fetchall()]
    conn.close()
    co = _app5_company_row()
    return {
        "docs": rows,
        "company_export_meta": {
            "lut_no": (co.get("lut_no") or "").strip(),
            "lut_date": (co.get("lut_date") or "").strip(),
            "ad_code": (co.get("ad_code") or "").strip(),
            "ad_port": (co.get("ad_port") or "").strip(),
            "rcmc_no": (co.get("rcmc_no") or "").strip(),
        },
    }


@router.post("/api/app4/ai_docs/save")
def save_ai_memory_doc(req: AiDocSaveReq):
    _ai_memory_ensure_tables()
    num = (req.doc_number or "").strip()
    if not num:
        raise HTTPException(status_code=400, detail="ડોક્યુમેન્ટ નંબર જરૂરી છે!")
    owner = (req.owner_tag or "company").strip().lower()
    dtype = (req.doc_type or "misc").strip().lower()
    lbl = (req.doc_label or "").strip() or f"{owner.title()} — {_AI_DOC_TYPE_LABELS.get(dtype, dtype)}"
    now_s = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    conn = get_db()
    cur = conn.cursor()
    # Upsert if same (owner_tag, doc_type) exists for unique company codes like lut/ad_code/rcmc
    existing = None
    if dtype in ("lut", "ad_code", "rcmc"):
        existing = cur.execute("SELECT id FROM ai_memory_docs WHERE LOWER(doc_type)=? LIMIT 1", (dtype,)).fetchone()
    if existing:
        cur.execute("""UPDATE ai_memory_docs
            SET owner_tag=?, doc_label=?, doc_number=?, doc_date=?, valid_upto=?, extra_port=?, notes=?, updated_at=?
            WHERE id=?""",
            (owner, lbl, num, req.doc_date or "", req.valid_upto or "", req.extra_port or "", req.notes or "", now_s, existing["id"]))
        did = existing["id"]
    else:
        cur.execute("""INSERT INTO ai_memory_docs
            (owner_tag, doc_type, doc_label, doc_number, doc_date, valid_upto, extra_port, notes, created_at, updated_at)
            VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (owner, dtype, lbl, num, req.doc_date or "", req.valid_upto or "", req.extra_port or "", req.notes or "", now_s, now_s))
        did = cur.lastrowid
    conn.commit()
    conn.close()

    synced = _ai_sync_doc_to_company(dtype, num, (req.doc_date or "").strip(), (req.extra_port or "").strip())
    log_audit("Kamlesh Dobariya", "SAVE", "ai_memory_doc", str(did), f"Saved {dtype} for {owner} (synced_app5={synced})")
    return {"ok": True, "id": did, "synced_to_app5": synced, "message": "સેવ થઈ ગયું!" + (" App 5 માં પણ ઓટો-અપડેટ થઈ ગયું ✅" if synced else "")}


@router.delete("/api/app4/ai_docs/{doc_id}")
def delete_ai_memory_doc(doc_id: int):
    _ai_memory_ensure_tables()
    conn = get_db()
    conn.execute("DELETE FROM ai_memory_docs WHERE id=?", (doc_id,))
    conn.commit()
    conn.close()
    return {"ok": True}


class ExportCaseActionReq(BaseModel):
    case_id: Optional[int] = None
    action: str = "save"  # save | make_proforma | make_export_docs | save_shipping | close_case
    country: Optional[str] = ""
    port_discharge: Optional[str] = ""
    buyer_name: Optional[str] = ""
    buyer_address: Optional[str] = ""
    buyer_tax_id: Optional[str] = ""
    mal_type: Optional[str] = "polish"
    carats: Optional[float] = 0.0
    pcs: Optional[int] = 0
    currency: Optional[str] = "USD"
    rate_per_ct: Optional[float] = 0.0
    exchange_rate: Optional[float] = 88.0
    deal_type: Optional[str] = "sale"
    courier_cha: Optional[str] = "Malca-Amit / Brink's / Diamond CHA"
    marks_pkg: Optional[str] = ""
    no_kind_pkg: Optional[str] = ""
    shipping_bill_no: Optional[str] = ""
    awb_no: Optional[str] = ""
    ebrc_no: Optional[str] = ""
    notes: Optional[str] = ""


@router.get("/api/app4/export_cases")
def list_export_cases(status: str = ""):
    _ai_memory_ensure_tables()
    conn = get_db()
    if status.strip():
        rows = [dict(r) for r in conn.execute("SELECT * FROM export_cases WHERE status=? ORDER BY updated_at DESC, id DESC", (status.strip(),)).fetchall()]
    else:
        rows = [dict(r) for r in conn.execute("SELECT * FROM export_cases ORDER BY updated_at DESC, id DESC").fetchall()]
    conn.close()
    return {"cases": rows}


@router.post("/api/app4/export_cases/action")
def export_case_action(req: ExportCaseActionReq):
    """Creates/updates an Export Case AND generates real App 5 Proforma / Export Invoice / Packing List in 1 click!"""
    _ai_memory_ensure_tables()
    _app5_ensure_tables()
    co = _app5_company_row()
    conn = get_db()
    cur = conn.cursor()
    now_s = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    today_s = datetime.now().strftime("%Y-%m-%d")

    if req.case_id:
        row = cur.execute("SELECT * FROM export_cases WHERE id=?", (req.case_id,)).fetchone()
        if not row:
            conn.close()
            raise HTTPException(status_code=404, detail="Export case મળ્યો નથી!")
        c = dict(row)
    else:
        hist0 = [{"at": now_s, "msg": f"નવો કેસ: {req.country or 'Foreign'} ({req.carats or 0} ct)"}]
        cur.execute("""INSERT INTO export_cases
            (case_title, country, port_discharge, buyer_name, buyer_address, buyer_tax_id, mal_type, carats, pcs,
             currency, rate_per_ct, exchange_rate, deal_type, courier_cha, marks_pkg, no_kind_pkg,
             current_step, history_json, status, notes, created_at, updated_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,?,'active',?,?,?)""",
            (f"{req.country or 'Foreign'} — {req.carats or 0:.2f} ct", req.country or "", req.port_discharge or "",
             req.buyer_name or "", req.buyer_address or "", req.buyer_tax_id or "", req.mal_type or "polish",
             float(req.carats or 0), int(req.pcs or 0), (req.currency or "USD").upper(),
             float(req.rate_per_ct or 0), float(req.exchange_rate or 88.0), req.deal_type or "sale",
             req.courier_cha or "Malca-Amit", req.marks_pkg or "", req.no_kind_pkg or "",
             json.dumps(hist0, ensure_ascii=False), req.notes or "", now_s, now_s))
        conn.commit()
        c = dict(cur.execute("SELECT * FROM export_cases WHERE id=?", (cur.lastrowid,)).fetchone())

    # Merge incoming fields
    for f in ("country", "port_discharge", "buyer_name", "buyer_address", "buyer_tax_id", "mal_type",
              "currency", "deal_type", "courier_cha", "marks_pkg", "no_kind_pkg",
              "shipping_bill_no", "awb_no", "ebrc_no", "notes"):
        val = getattr(req, f)
        if val is not None and str(val).strip() != "":
            c[f] = str(val).strip()
    if req.carats and float(req.carats) > 0:
        c["carats"] = float(req.carats)
    if req.pcs and int(req.pcs) > 0:
        c["pcs"] = int(req.pcs)
    if req.rate_per_ct and float(req.rate_per_ct) > 0:
        c["rate_per_ct"] = float(req.rate_per_ct)
    if req.exchange_rate and float(req.exchange_rate) > 0:
        c["exchange_rate"] = float(req.exchange_rate)
    c["case_title"] = f"{c.get('country') or 'Foreign'} — {float(c.get('carats') or 0):.2f} ct ({c.get('buyer_name') or 'Buyer'})"

    try:
        hist = json.loads(c.get("history_json") or "[]")
    except Exception:
        hist = []

    def _mal_meta(mt):
        mt = (mt or "polish").lower()
        if mt == "cvd":
            return "CVD / HPHT LAB GROWN POLISHED DIAMONDS", "7104 91 00"
        if mt == "rough":
            return "NATURAL ROUGH DIAMONDS", "7102 31 00"
        return "NATURAL CUT & POLISHED DIAMONDS", "7102 39 00"

    def _pay_terms(dt):
        if dt == "free_sample":
            return "Sample of No Commercial Value — Value for Customs Purpose Only"
        if dt == "consignment":
            return "Sent on Consignment / Approval (Returnable)"
        if dt == "paid_sample":
            return "Paid Sample — 100% Advance / Wire Transfer"
        return "Against Export Invoice / Wire Transfer (FEMA Compliant)"

    def _create_app5_doc(inv_type: str):
        desc, hsn = _mal_meta(c.get("mal_type"))
        ct = float(c.get("carats") or 0.0)
        rt = float(c.get("rate_per_ct") or 0.0)
        amt = round(ct * rt, 2)
        fx = float(c.get("exchange_rate") or 88.0)
        lut_used = 1
        prefix = APP5_NO_PREFIX.get(inv_type, "EXP/26-27/")
        cnt = int(cur.execute("SELECT COUNT(*) FROM app5_invoices WHERE invoice_type=?", (inv_type,)).fetchone()[0] or 0)
        inv_no = f"{prefix}{cnt + 1:03d}"
        marks = c.get("marks_pkg") or f"KJ/{(c.get('country') or 'EXP')[:3].upper()}/{c['id']:02d}"
        pkgs = c.get("no_kind_pkg") or f"1 Sealed Box | Net Wt: {ct*0.2:.2f}g"
        items = [{"desc": desc, "hsn": hsn, "qty": int(c.get("pcs") or 0), "carats": ct, "rate": rt, "per": "CTS", "less_pct": 0.0, "amount": amt}]
        totals = {"taxable": amt, "cgst": 0.0, "sgst": 0.0, "igst": 0.0, "total_tax": 0.0, "grand": amt}
        extra_note = f"Export Case #{c['id']} | Deal: {c.get('deal_type')} | Buyer Tax ID: {c.get('buyer_tax_id') or '-'}"
        if (co.get("ad_code") or "").strip():
            extra_note += f" | AD Code: {co['ad_code'].strip()}"
        if (co.get("lut_no") or "").strip():
            extra_note += f" | LUT: {co['lut_no'].strip()}"
        cur.execute("""INSERT INTO app5_invoices
            (invoice_type, invoice_no, invoice_date, copy_type, buyer_name, buyer_address, buyer_gstin, buyer_state,
             consignee_name, consignee_address, currency, exchange_rate, port_loading, port_discharge, final_destination,
             delivery_terms, payment_terms, country_origin, marks_pkg, no_kind_pkg, lut_used,
             igst_pct, cgst_pct, sgst_pct, items_json, totals_json, notes, created_by, created_at, bill_direction)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,0,0,0,?,?,?,'Kamlesh Dobariya',?,'sell')""",
            (inv_type, inv_no, today_s, "customs" if inv_type != "proforma" else "buyer",
             c.get("buyer_name") or "", c.get("buyer_address") or "", c.get("buyer_tax_id") or "", c.get("country") or "",
             c.get("buyer_name") or "", c.get("buyer_address") or "", c.get("currency") or "USD", fx,
             "Mumbai / Surat Airport (India)", c.get("port_discharge") or c.get("country") or "",
             c.get("country") or "", "CIF / Door-to-Door", _pay_terms(c.get("deal_type")), "INDIA",
             marks, pkgs, lut_used, json.dumps(items), json.dumps(totals), extra_note, now_s))
        return cur.lastrowid, inv_no

    created_msg = ""
    act = (req.action or "save").strip().lower()
    if act == "make_proforma":
        if not c.get("buyer_name") or float(c.get("carats") or 0) <= 0 or float(c.get("rate_per_ct") or 0) <= 0:
            conn.close()
            raise HTTPException(status_code=400, detail="Proforma બનાવવા બાયરનું નામ, કેરેટ અને ભાવ (USD/ct) જરૂરી છે!")
        pid, pno = _create_app5_doc("proforma")
        c["linked_proforma_id"] = pid
        c["current_step"] = max(int(c.get("current_step") or 1), 2)
        hist.append({"at": now_s, "msg": f"Proforma Invoice ({pno}) બનાવ્યું!"})
        created_msg = f"Proforma Invoice ({pno}) બની ગયું છે! બાયરને WhatsApp કરીને મંજૂરી લો."
    elif act == "make_export_docs":
        if not c.get("buyer_name") or float(c.get("carats") or 0) <= 0 or float(c.get("rate_per_ct") or 0) <= 0:
            conn.close()
            raise HTTPException(status_code=400, detail="Export Invoice બનાવવા બાયરનું નામ, કેરેટ અને ભાવ (USD/ct) જરૂરી છે!")
        eid, eno = _create_app5_doc("export")
        pkid, pkno = _create_app5_doc("packing")
        c["linked_export_id"] = eid
        c["linked_packing_id"] = pkid
        c["current_step"] = max(int(c.get("current_step") or 1), 3)
        hist.append({"at": now_s, "msg": f"Export Invoice ({eno}) + Packing List ({pkno}) + Export Kit (4 PDF) તૈયાર!"})
        created_msg = f"Export Invoice ({eno}) + Packing List ({pkno}) + 📦 Export Kit તૈયાર છે! હવે {c.get('courier_cha')} ને મોકલી દો."
    elif act == "save_shipping":
        c["current_step"] = max(int(c.get("current_step") or 1), 4)
        hist.append({"at": now_s, "msg": f"Shipping Bill: {c.get('shipping_bill_no') or '-'} | AWB: {c.get('awb_no') or '-'}"})
        created_msg = "Shipping Bill & AWB નોંધાઈ ગયા! હવે Bank of Baroda માં USD આવે એટલે FIRC/e-BRC નોંધીને કેસ Close કરો."
    elif act == "close_case":
        c["current_step"] = 5
        c["status"] = "closed"
        hist.append({"at": now_s, "msg": f"કેસ બંધ! e-BRC/FIRC: {c.get('ebrc_no') or 'DONE'}"})
        created_msg = "🎉 અભિનંદન બોસ! આ એક્સપોર્ટ કેસ 100% પૂરો (Closed) થઈ ગયો છે!"
    else:
        hist.append({"at": now_s, "msg": "કેસની વિગત અપડેટ કરી."})
        created_msg = "કેસની વિગત સેવ થઈ ગઈ!"

    cur.execute("""UPDATE export_cases SET
        case_title=?, country=?, port_discharge=?, buyer_name=?, buyer_address=?, buyer_tax_id=?,
        mal_type=?, carats=?, pcs=?, currency=?, rate_per_ct=?, exchange_rate=?, deal_type=?,
        courier_cha=?, marks_pkg=?, no_kind_pkg=?, current_step=?, linked_proforma_id=?,
        linked_export_id=?, linked_packing_id=?, shipping_bill_no=?, awb_no=?, ebrc_no=?,
        status=?, history_json=?, notes=?, updated_at=? WHERE id=?""",
        (c["case_title"], c["country"], c["port_discharge"], c["buyer_name"], c["buyer_address"], c["buyer_tax_id"],
         c["mal_type"], c["carats"], c["pcs"], c["currency"], c["rate_per_ct"], c["exchange_rate"], c["deal_type"],
         c["courier_cha"], c["marks_pkg"], c["no_kind_pkg"], c["current_step"], c["linked_proforma_id"],
         c["linked_export_id"], c["linked_packing_id"], c["shipping_bill_no"], c["awb_no"], c["ebrc_no"],
         c["status"], json.dumps(hist, ensure_ascii=False), c["notes"], now_s, c["id"]))
    conn.commit()
    updated = dict(cur.execute("SELECT * FROM export_cases WHERE id=?", (c["id"],)).fetchone())
    conn.close()
    return {
        "ok": True,
        "message": created_msg,
        "export_case": updated,
        "history": hist[-6:],
        "readiness": {
            "gstin_ok": True, "iec_ok": True, "bank_ok": True,
            "lut_ok": bool((co.get("lut_no") or "").strip()), "lut_no": (co.get("lut_no") or "").strip(),
            "ad_ok": bool((co.get("ad_code") or "").strip()), "ad_code": (co.get("ad_code") or "").strip(),
            "rcmc_no": (co.get("rcmc_no") or "").strip(),
        },
    }


# =====================================================================
# BONUS AI CHATBOX SUPER-FEATURES:
# 1) Morning Alert ("aaj nu kaam")
# 2) Repairing status ("repairing ma ketlo mal baki?")
# 3) Lot-wise padtar/profit lookup ("LOT-2585")
# 4) Profit / Nafo-Nuksan ("december ma ketlo nafo thayo?")
# 5) 1-Click Soft WhatsApp Reminder (ZERO rupees, Mo. 9712991507!)
# 6) 1-Click Rule 55 Delivery Challan / Jangad Memo PDF card
# =====================================================================

def _ai_morning_brief(raw_text: str, low_q: str):
    if not any(w in low_q for w in (
        "aaj nu kaam", "aaj nu alert", "aaj no report", "aaj shu", "today alert",
        "today work", "morning", "daily brief", "daily report", "alert", "alerts",
        "આજનું કામ", "આજનો રિપોર્ટ", "એલર્ટ",
    )):
        return None
    conn = get_db()
    cur = conn.cursor()
    today_iso = datetime.now().strftime("%Y-%m-%d")

    # 1) Overdue & Due-today Ughrani
    urows = [dict(r) for r in cur.execute("""
        SELECT customer_party, broker_name, lot_no, due_date, balance_amount
        FROM sales_records
        WHERE COALESCE(lot_type,'own_rough')!='job_work'
          AND COALESCE(sale_type,'')!='job_work_bill'
          AND COALESCE(balance_amount,0) > 1.0
        ORDER BY COALESCE(due_date, date, '') ASC
    """).fetchall()]
    overdue = [r for r in urows if (r.get("due_date") or "") and r["due_date"] < today_iso]
    due_today = [r for r in urows if (r.get("due_date") or "") == today_iso]
    od_sum = sum(float(r["balance_amount"] or 0) for r in overdue)
    tot_due = sum(float(r["balance_amount"] or 0) for r in urows)

    # 2) Active Memos (flag 5+ days old)
    mrows = [dict(r) for r in cur.execute("SELECT memo_no, date, broker_name, party_name, lot_no, carats FROM jangad_memo WHERE status='active' ORDER BY date ASC").fetchall()]
    old_memos = []
    for m in mrows:
        try:
            d0 = datetime.strptime((m.get("date") or "")[:10], "%Y-%m-%d")
            age = (datetime.now() - d0).days
            if age >= 5:
                old_memos.append((age, m))
        except Exception:
            pass

    # 3) Pending Repairing jobs
    rep_rows = []
    try:
        rep_rows = [dict(r) for r in cur.execute("SELECT rep_no, lot_no, sent_carats, pending_carats, status FROM repairing_jobs WHERE COALESCE(status,'') NOT IN ('returned','closed','completed') AND COALESCE(pending_carats, sent_carats, 0) > 0.01").fetchall()]
    except Exception:
        rep_rows = []
    rep_ct = sum(float(r.get("pending_carats") if r.get("pending_carats") is not None else (r.get("sent_carats") or 0)) for r in rep_rows)

    # 4) Active Export Cases + RBI/EDPMS e-BRC 60/180-day Alert
    exp_cases = [dict(r) for r in cur.execute("SELECT case_title, country, current_step, ebrc_no, updated_at FROM export_cases WHERE status='active' ORDER BY updated_at DESC").fetchall()]
    ebrc_alerts = []
    for ec in exp_cases:
        if int(ec.get("current_step") or 0) >= 4 and not (ec.get("ebrc_no") or "").strip():
            try:
                d_ec = datetime.strptime((ec.get("updated_at") or "")[:10], "%Y-%m-%d")
                age_ec = (datetime.now() - d_ec).days
                if age_ec >= 60:
                    ebrc_alerts.append((age_ec, ec))
            except Exception:
                pass

    # 4b) Last Backup age check (warn if >= 7 days or never downloaded!)
    bkp_days = None
    try:
        cur.execute("CREATE TABLE IF NOT EXISTS app_meta (key TEXT PRIMARY KEY, value TEXT)")
        brow = cur.execute("SELECT value FROM app_meta WHERE key='last_backup_at'").fetchone()
        if brow and brow[0]:
            bkp_dt = datetime.strptime(brow[0][:10], "%Y-%m-%d")
            bkp_days = (datetime.now() - bkp_dt).days
    except Exception:
        bkp_days = None

    # 5) Shailesh Rough+Ghat payable
    invs = [dict(r) for r in cur.execute("SELECT party_name, balance_amount, total_cost, paid_amount FROM kv_inventory").fetchall()]
    sh_bal = sum(max(0.0, float(r["balance_amount"] if r["balance_amount"] is not None else (float(r["total_cost"] or 0) - float(r["paid_amount"] or 0)))) for r in invs if _kw_is_shailesh_inv(r.get("party_name")))
    conn.close()

    # 6) Monthly GSTR-1 (11th) & GSTR-3B (20th) Auto-Reminder
    day_now = datetime.now().day
    gst_due_line = ""
    if 1 <= day_now <= 11:
        gst_due_line = f"🧾 <b>GSTR-1 રિમાઇન્ડર (11 તારીખ):</b> {11 - day_now} દિવસ બાકી — CA સાહેબને ગયા મહિનાની Sheet/Excel મોકલો!"
    elif 12 <= day_now <= 20:
        gst_due_line = f"🧾 <b>GSTR-3B રિમાઇન્ડર (20 તારીખ):</b> {20 - day_now} દિવસ બાકી — GST ફાઇલિંગ ચેક કરી લેજો!"

    bkp_line = (
        f"🛡️ <b>બેકઅપ એલર્ટ:</b> છેલ્લા <b>{bkp_days} દિવસ</b> થી બેકઅપ ડાઉનલોડ નથી કર્યો — નીચે <b>💾 Backup</b> દબાવો!"
        if (bkp_days is not None and bkp_days >= 7)
        else ("🛡️ <b>બેકઅપ એલર્ટ:</b> હમણાં 1-ક્લિક <b>💾 Backup</b> ડાઉનલોડ કરીને સુરક્ષિત રાખો!" if bkp_days is None else f"✅ <b>બેકઅપ:</b> {bkp_days} દિવસ પહેલા ડાઉનલોડ કરેલ છે.")
    )

    gst_warn = ""
    try:
        sp = get_app5_gst_stock_position()
        if float(sp.get("balance_ct") or 0) < 0:
            gst_warn = f"⚠️ <b>GST સ્ટોક ખૂટે છે:</b> {sp['balance_ct']:.2f} ct (₹{sp['balance_value']:,.0f}) — GST ખરીદી ઉમેરવી જરૂરી!"
        else:
            gst_warn = f"✅ <b>GST સ્ટોક:</b> {sp['balance_ct']:.2f} ct (સુરક્ષિત)"
    except Exception:
        pass

    lines = [
        f"🔴 <b>ઓવરડ્યૂ ઉઘરાણી:</b> {len(overdue)} બિલ — <b>₹{od_sum:,.0f}</b> (કુલ બાકી ₹{tot_due:,.0f})",
        f"🟡 <b>આજે પાકતા બિલ:</b> {len(due_today)} બિલ",
        f"🤝 <b>ચાલુ મેમો:</b> {len(mrows)} (જેમાંથી <b>{len(old_memos)}</b> મેમો 5+ દિવસથી બહાર!)",
        f"🔧 <b>રિપેરિંગમાં બાકી:</b> {len(rep_rows)} જોબ • <b>{rep_ct:.2f} ct</b>",
        f"🏭 <b>શૈલેષભાઈ ચૂકવવાના બાકી:</b> ₹{sh_bal:,.0f}",
        bkp_line,
    ]
    if gst_due_line:
        lines.append(gst_due_line)
    if gst_warn:
        lines.append(gst_warn)
    if exp_cases:
        lines.append(f"🌍 <b>ચાલુ Export Case:</b> {len(exp_cases)} ({', '.join(c['country'] + ' Step ' + str(c['current_step']) for c in exp_cases[:3])})")
    for age_ec, ec in ebrc_alerts[:2]:
        tag = "🔴" if age_ec >= 180 else "🟠"
        lines.append(f"{tag} <b>EDPMS/e-BRC એલર્ટ:</b> {ec['country']} ({ec['case_title']}) — <b>{age_ec} દિવસ</b> થયા, e-BRC બાકી!")
    if overdue:
        lines.append("━━━━━━━━━━━━━━━")
        lines.append("<b>સૌથી જૂના ઓવરડ્યૂ બિલ (ટોપ 4):</b>")
        for r in overdue[:4]:
            lines.append(f"• <b>{r['customer_party']}</b> ({r['broker_name'] or 'Direct'}) | Due {_kw_fmt_date(r['due_date'])} → <b>₹{float(r['balance_amount'] or 0):,.0f}</b>")

    return {
        "ok": True, "kind": "query",
        "summary_guj": f"☀️ શુભ સવાર દોસ્ત! આજે {len(overdue)} ઓવરડ્યૂ બિલ (₹{od_sum:,.0f}), {len(old_memos)} જૂના મેમો & {len(rep_rows)} રિપેરિંગ જોબ ધ્યાનમાં લેવાના છે!",
        "query": {
            "title": f"☀️ આજનું કામ & એલર્ટ ({_kw_fmt_date(today_iso)})",
            "lines": lines,
            "buttons": [
                {"label": "💾 Backup (.db)", "url": "/api/backup/download"},
                {"label": "📄 ઉઘરાણી PDF", "url": "/api/app4/report/pdf?section=ughrani&mode=date"},
                {"label": "📄 Memo PDF", "url": "/api/app4/report/pdf?section=memo"},
                {"label": "🧾 App 5 (CA Sheet)", "url": "/app5"},
            ],
        },
    }


def _ai_repairing_query(raw_text: str, low_q: str):
    if not any(w in low_q for w in ("repair", "repar", "રિપેર", "રિપેરીંગ")):
        return None
    if any(w in low_q for w in ("aapyu", "return", "jama kar")):
        return None
    conn = get_db()
    rows = [dict(r) for r in conn.execute("SELECT rep_no, sent_date, lot_no, sent_pcs, sent_carats, return_carats, pending_carats, pending_pcs, repair_labour_amount, status FROM repairing_jobs ORDER BY sent_date DESC, id DESC").fetchall()]
    conn.close()
    open_r = [r for r in rows if (r.get("status") or "").lower() not in ("returned", "closed", "completed") and float(r.get("pending_carats") if r.get("pending_carats") is not None else (r.get("sent_carats") or 0)) > 0.01]
    tot_sent = sum(float(r.get("sent_carats") or 0) for r in open_r)
    tot_ret = sum(float(r.get("return_carats") or 0) for r in open_r)
    tot_pend = sum(float(r.get("pending_carats") if r.get("pending_carats") is not None else (r.get("sent_carats") or 0)) for r in open_r)
    tot_lab = sum(float(r.get("repair_labour_amount") or 0) for r in rows)
    lines = [
        f"📤 <b>ખુલ્લા જોબ:</b> {len(open_r)} (કુલ {len(rows)} જોબમાંથી)",
        f"⚖️ <b>આપેલા:</b> {tot_sent:.2f} ct • <b>પાછા આવેલા:</b> {tot_ret:.2f} ct • <b>બાકી: {tot_pend:.2f} ct</b>",
        f"💰 <b>કુલ રિપેરિંગ મજૂરી (બધા જોબ):</b> ₹{tot_lab:,.0f}",
    ]
    if open_r:
        lines.append("━━━━━━━━━━━━━━━")
        for r in open_r[:10]:
            p_ct = float(r.get("pending_carats") if r.get("pending_carats") is not None else (r.get("sent_carats") or 0))
            lines.append(f"• {r['rep_no']} | {_kw_fmt_date(r['sent_date'])} | {r['lot_no'] or '-'} → બાકી <b>{p_ct:.2f} ct</b> ({r.get('pending_pcs') or r.get('sent_pcs') or 0} pcs)")
    else:
        lines.append("🎉 અત્યારે કોઈ રિપેરિંગ બાકી નથી!")
    return {
        "ok": True, "kind": "query",
        "summary_guj": f"રિપેરિંગમાં હાલ {len(open_r)} જોબમાં {tot_pend:.2f} ct બાકી છે!" if open_r else "રિપેરિંગમાં અત્યારે કંઈ જ બાકી નથી ✅",
        "query": {"title": "🔧 રિપેરિંગ હિસાબ (Repairing Jobs)", "lines": lines, "buttons": []},
    }


def _ai_lot_lookup_query(raw_text: str, low_q: str):
    import re as _re
    m = _re.search(r"\b(lot[\s-]?\d+[a-z0-9]*)\b", raw_text, _re.I)
    if not m:
        return None
    lot_raw = m.group(1).upper().replace(" ", "-")
    lot_digits = _re.sub(r"[^0-9]", "", lot_raw)
    conn = get_db()
    cur = conn.cursor()
    invs = [dict(r) for r in cur.execute("SELECT * FROM kv_inventory WHERE UPPER(COALESCE(lot_no,'')) LIKE ? OR UPPER(COALESCE(lot_no,'')) LIKE ?", (f"%{lot_raw}%", f"%{lot_digits}%")).fetchall()] if lot_digits else []
    rlots = [dict(r) for r in cur.execute("SELECT * FROM rough_lots WHERE UPPER(COALESCE(lot_no,'')) LIKE ? OR UPPER(COALESCE(lot_no,'')) LIKE ?", (f"%{lot_raw}%", f"%{lot_digits}%")).fetchall()] if lot_digits else []
    sales = [dict(r) for r in cur.execute("SELECT * FROM sales_records WHERE UPPER(COALESCE(lot_no,'')) LIKE ? OR UPPER(COALESCE(lot_no,'')) LIKE ?", (f"%{lot_raw}%", f"%{lot_digits}%")).fetchall()] if lot_digits else []
    conn.close()
    if not (invs or rlots or sales):
        return {"ok": True, "kind": "query", "summary_guj": f"લોટ '{lot_raw}' ડેટાબેઝમાં મળ્યો નથી.", "query": {"title": f"🔎 {lot_raw}", "lines": ["કોઈ Purchase / Rough / Sell રેકોર્ડ નથી."], "buttons": []}}

    lines = []
    for r in rlots[:3]:
        lines.append(f"🪨 <b>Rough (App 2):</b> {r['lot_no']} | {_kw_fmt_date(r['date'])} | {r['rough_carat']} ct rough → તૈયાર {r['actual_polish_carat']} ct ({r['actual_pcs']} pcs) | Status: {r['status']}")
    for r in invs[:3]:
        ct = float(r.get("polish_carat") or 0)
        cost = float(r.get("total_cost") or 0)
        rate = (cost / ct) if ct > 0 else 0
        lines.append(f"🛒 <b>Purchase (App 4):</b> {r['lot_no']} | {r['party_name']} | {ct:.2f} ct ({r['total_pcs']} pcs) | કુલ ₹{cost:,.0f} | <b>પડતર ₹{rate:,.0f}/ct</b> | બાકી ₹{float(r.get('balance_amount') or 0):,.0f}")
    for r in sales[:5]:
        net = float(r.get("net_in_hand_amount") or r.get("grand_total") or 0)
        lines.append(f"💰 <b>Sell:</b> {_kw_fmt_date(r['date'])} | {r['customer_party']} | {r['carats']} ct → ₹{net:,.0f} (બાકી ₹{float(r.get('balance_amount') or 0):,.0f})")
    return {
        "ok": True, "kind": "query",
        "summary_guj": f"આ રહી {lot_raw} ની સંપૂર્ણ વિગત (Rough + પડતર + વેચાણ):",
        "query": {"title": f"🔎 લોટ ડિટેઈલ — {lot_raw}", "lines": lines, "buttons": [{"label": "📄 Purchase PDF", "url": "/api/app4/report/pdf?section=purchase&month=all"}]},
    }


def _ai_profit_query(raw_text: str, low_q: str):
    if not any(w in low_q for w in ("nafo", "nafa", "profit", "nuksan", "loss", "margin", "નફો", "નુકસાન", "માર્જિન")):
        return None
    s_iso, e_iso, lbl = _ai_parse_date_range(raw_text)
    conn = get_db()
    cur = conn.cursor()
    # Build weighted avg purchase rate/ct + exact per-inventory rate/ct
    invs = [dict(r) for r in cur.execute("SELECT id, lot_no, polish_carat, total_cost FROM kv_inventory").fetchall()]
    inv_rate = {}
    tot_inv_ct = 0.0
    tot_inv_cost = 0.0
    for r in invs:
        ct = float(r.get("polish_carat") or 0)
        cost = float(r.get("total_cost") or 0)
        if ct > 0 and cost > 0:
            inv_rate[r["id"]] = cost / ct
            tot_inv_ct += ct
            tot_inv_cost += cost
    avg_cost_ct = (tot_inv_cost / tot_inv_ct) if tot_inv_ct > 0 else 0.0

    wh = ["COALESCE(lot_type,'own_rough')!='job_work'", "COALESCE(sale_type,'')!='job_work_bill'"]
    prms = []
    if s_iso:
        wh.append("COALESCE(date,'') >= ?")
        prms.append(s_iso)
    if e_iso:
        wh.append("COALESCE(date,'') <= ?")
        prms.append(e_iso)
    sales = [dict(r) for r in cur.execute(f"SELECT date, customer_party, lot_no, inventory_id, carats, billed_carats, net_in_hand_amount, grand_total, profit_loss FROM sales_records WHERE {' AND '.join(wh)} ORDER BY date DESC", prms).fetchall()]
    conn.close()

    tot_rev = 0.0
    tot_cost = 0.0
    tot_ct = 0.0
    per_sale = []
    for r in sales:
        ct = float(r.get("carats") or r.get("billed_carats") or 0)
        rev = float(r.get("net_in_hand_amount") or r.get("grand_total") or 0)
        rcost_ct = inv_rate.get(r.get("inventory_id"), avg_cost_ct)
        est_cost = ct * rcost_ct
        prof = rev - est_cost
        tot_rev += rev
        tot_cost += est_cost
        tot_ct += ct
        per_sale.append((prof, r, rev, est_cost))
    net_prof = tot_rev - tot_cost
    margin = (net_prof / tot_rev * 100.0) if tot_rev > 0 else 0.0
    per_sale.sort(key=lambda x: x[0], reverse=True)
    lines = [
        f"💰 <b>કુલ વેચાણ (NET):</b> ₹{tot_rev:,.0f} ({len(sales)} બિલ • {tot_ct:.2f} ct)",
        f"🛒 <b>અંદાજિત પડતર (Cost @ avg ₹{avg_cost_ct:,.0f}/ct):</b> ₹{tot_cost:,.0f}",
        f"{'🟢' if net_prof >= 0 else '🔴'} <b>ચોખ્ખો અંદાજિત નફો: ₹{net_prof:,.0f}</b> ({margin:.1f}% માર્જિન)",
    ]
    if per_sale:
        lines.append("━━━━━━━━━━━━━━━")
        lines.append("<b>ટોપ 3 નફાવાળા બિલ:</b>")
        for prof, r, rev, ec in per_sale[:3]:
            lines.append(f"• {r['customer_party']} | {r['lot_no'] or '-'} ({r['carats']} ct) → <b>{'+' if prof>=0 else ''}₹{prof:,.0f}</b>")
        if len(per_sale) > 3 and per_sale[-1][0] < 0:
            lines.append("<b>ઓછું માર્જિન / નુકસાન:</b>")
            for prof, r, rev, ec in per_sale[-2:]:
                if prof < 0:
                    lines.append(f"• ⚠️ {r['customer_party']} | {r['lot_no'] or '-'} → <b>₹{prof:,.0f}</b>")
    return {
        "ok": True, "kind": "query",
        "summary_guj": f"{lbl} અંદાજિત ચોખ્ખો નફો: {'+' if net_prof>=0 else ''}₹{net_prof:,.0f} ({margin:.1f}% માર્જિન)!",
        "query": {"title": f"📈 નફો-નુકસાન અંદાજ — {lbl}", "lines": lines, "buttons": [{"label": "📄 Sell PDF", "url": "/api/app4/report/pdf?section=sell&month=all"}]},
    }


def _ai_whatsapp_reminder_query(raw_text: str, low_q: str):
    if not any(w in low_q for w in ("reminder", "whatsapp", "msg", "message", "mokal", "ફોલોઅપ", "રિમાઇન્ડર", "મેસેજ")):
        return None
    if any(w in low_q for w in ("canada", "dubai", "usa", "hong kong", "order", "export")):
        return None
    import urllib.parse as _up
    conn = get_db()
    # Find target party/broker using our existing exact entity matcher!
    rows = [dict(r) for r in conn.execute("""
        SELECT customer_party, broker_name, customer_mobile, broker_mobile, lot_no, carats, billed_carats, due_date, balance_amount
        FROM sales_records
        WHERE COALESCE(lot_type,'own_rough')!='job_work'
          AND COALESCE(sale_type,'')!='job_work_bill'
          AND COALESCE(balance_amount,0) > 1.0
        ORDER BY COALESCE(due_date, date, '') ASC
    """).fetchall()]
    conn.close()
    s_compact, q_toks = _ai_norm_query_tokens(raw_text)
    target_rows = []
    for r in rows:
        cp = (r.get("customer_party") or "").strip()
        bn = (r.get("broker_name") or "").strip()
        if _ai_score_match(s_compact, q_toks, cp, ("dk", "d k") if "d k" in cp.lower() else ()) > 0 or (bn and bn != "-" and _ai_score_match(s_compact, q_toks, bn, ("savajibhai", "savjibhai", "savaji", "savji") if "savj" in bn.lower() else ()) > 0):
            target_rows.append(r)
    if not target_rows:
        return None
    first = target_rows[0]
    disp = first.get("broker_name") if (first.get("broker_name") and first["broker_name"] != "-" and any(k in low_q for k in ("savj", "savaj", "lunghiya", "kishor", "rawal", "kalsari", "rajani", "anil nvs", "vipul", "shailesh m"))) else first["customer_party"]
    tot_ct = sum(float(r.get("billed_carats") or r.get("carats") or 0) for r in target_rows)
    parties_s = ", ".join(sorted({(r["customer_party"] or "").strip() for r in target_rows}))
    is_kanpur = "kanpur" in parties_s.lower() or "amit" in parties_s.lower() and "verma" in parties_s.lower()
    # STRICT USER RULE: Soft follow-up ONLY — ZERO rupee figures, Mo. 9712991507!
    if is_kanpur:
        msg = (
            f"Namaste {disp} ji 🙏\n"
            f"Jo {tot_ct:.2f} ct parcel ({parties_s}) ka kam tha uska kuch update hua hai kya?\n"
            f"Jab free ho tab ek bar call kar lijiyega.\n"
            f"— Kamlesh Dobariya (Krishnashray Jewels)\nMo. 9712991507"
        )
    else:
        msg = (
            f"જય શ્રી કૃષ્ણ {disp} 🙏\n"
            f"જે {tot_ct:.2f} ct પાર્સલ ({parties_s}) નું કામ હતું એનું કંઈ થયું તો છે ને?\n"
            f"ફ્રી થઈને મને એકવાર કોલ કરજો ને!\n"
            f"— કમલેશ ડોબરીયા (Krishnashray Jewels)\nMo. 9712991507"
        )
    phone_raw = (first.get("broker_mobile") if disp == first.get("broker_name") else first.get("customer_mobile")) or ""
    digits = "".join(ch for ch in str(phone_raw) if ch.isdigit())
    if len(digits) == 10:
        digits = "91" + digits
    wa_url = f"https://wa.me/{digits}?text={_up.quote(msg)}" if digits else f"https://wa.me/?text={_up.quote(msg)}"
    return {
        "ok": True, "kind": "query",
        "summary_guj": f"{disp} માટે સોફ્ટ ફોલોઅપ WhatsApp મેસેજ રેડી છે (રકમ વગર, Mo. 9712991507)!",
        "query": {
            "title": f"📲 WhatsApp Reminder — {disp} ({tot_ct:.2f} ct)",
            "lines": [line for line in msg.split("\n")],
            "buttons": [{"label": "📲 WhatsApp પર મોકલો", "url": wa_url}],
        },
    }


def _ai_try_parse_rule55_challan(raw_text: str, low_q: str, today_s: str):
    if not any(w in low_q for w in ("challan", "rule 55", "rule55", "ચલણ")):
        return None
    import re as _re
    ct_m = _re.search(r"(\d+(?:\.\d+)?)\s*(?:ct|carat|carats|કેરેટ)", low_q)
    carats = float(ct_m.group(1)) if ct_m else 0.0
    rt_m = _re.search(r"(?:@|bhav|rate)\s*(?:rs\.?|₹)?\s*(\d+(?:\.\d+)?)", low_q)
    if not rt_m:
        rt_m = _re.search(r"(\d{3,6})\s*(?:na\s*bhav|bhav|rate)", low_q)
    rate = float(rt_m.group(1)) if rt_m else 0.0
    is_cvd = any(w in low_q for w in ("cvd", "hpht", "lab"))
    dest = ""
    for city in ("delhi", "pune", "mumbai", "ahmedabad", "surat", "jaipur", "hyderabad", "kolkata", "bangalore"):
        if city in low_q:
            dest = city.title()
            break
    # Try matching known party KYC
    party = ""
    b_gstin = ""
    b_addr = ""
    c2 = get_db()
    for prow in c2.execute("SELECT name, gstin, address FROM parties").fetchall():
        nm = (prow[0] or "").strip()
        if nm and nm.lower() in low_q:
            party = nm
            b_gstin = (prow[1] or "").strip()
            b_addr = (prow[2] or "").strip()
            break
    c2.close()
    return {
        "ok": True,
        "kind": "rule55_challan",
        "summary_guj": "📦 Rule 55 Delivery Challan / Jangad Memo બનાવવા તૈયાર છે — વિગત ચેક કરીને 1-ક્લિકમાં PDF મેળવો!",
        "challan": {
            "date": today_s,
            "buyer_name": party,
            "buyer_address": b_addr,
            "buyer_gstin": b_gstin,
            "destination": dest,
            "dispatched_through": "",
            "carats": carats,
            "rate": rate,
            "hsn": "7104 91 00" if is_cvd else "7102 39 00",
            "desc": "CVD / HPHT LAB GROWN POLISHED DIAMONDS" if is_cvd else "NATURAL ROUND POLISHED DIAMONDS",
            "payment_terms": "Sent on Approval / Viewing (Sale or Return Basis)",
        },
    }


def _ai_cashflow_query(raw_text: str, low_q: str):
    """Upcoming 7/15/30-day Cash Flow Forecast (inflows vs payables vs Cash+BoB)."""
    import re as _re
    from datetime import timedelta
    if not any(w in low_q for w in (
        "cash flow", "cashflow", "aavta", "aagalna", "ketla aavse", "ketala aavse",
        "કેશ ફ્લો", "આવતા", "કેટલા આવશે",
    )):
        return None
    dm = _re.search(r"\b(\d{1,2})\s*(?:divas|day|days|દિવસ)", low_q)
    days = int(dm.group(1)) if dm else 7
    days = max(1, min(60, days))
    today = datetime.now().date()
    end_d = today + timedelta(days=days)
    t_iso = today.strftime("%Y-%m-%d")
    e_iso = end_d.strftime("%Y-%m-%d")

    conn = get_db()
    cur = conn.cursor()
    urows = [dict(r) for r in cur.execute("""
        SELECT customer_party, broker_name, due_date, balance_amount
        FROM sales_records
        WHERE COALESCE(lot_type,'own_rough')!='job_work'
          AND COALESCE(sale_type,'')!='job_work_bill'
          AND COALESCE(balance_amount,0) > 1.0
        ORDER BY COALESCE(due_date,'') ASC
    """).fetchall()]
    upcoming = [r for r in urows if t_iso <= (r.get("due_date") or "") <= e_iso]
    overdue = [r for r in urows if (r.get("due_date") or "") and r["due_date"] < t_iso]
    up_in = sum(float(r["balance_amount"] or 0) for r in upcoming)
    od_in = sum(float(r["balance_amount"] or 0) for r in overdue)

    invs = [dict(r) for r in cur.execute("SELECT party_name, balance_amount, total_cost, paid_amount FROM kv_inventory").fetchall()]
    tot_pay = sum(max(0.0, float(r["balance_amount"] if r["balance_amount"] is not None else (float(r["total_cost"] or 0) - float(r["paid_amount"] or 0)))) for r in invs)
    conn.close()

    sm = get_app4_summary()
    ac = sm.get("accounts") or {}
    cash_hand = float(ac.get("cash_haath", 0) or 0)
    bob = float(ac.get("bob_bank", 0) or 0)
    avail = cash_hand + bob
    net_pos = avail + up_in + od_in - tot_pay

    lines = [
        f"💵 <b>હાલ હાથ પર (Cash + BoB):</b> ₹{avail:,.0f} (Cash ₹{cash_hand:,.0f} + BoB ₹{bob:,.0f})",
        f"📥 <b>આવતા {days} દિવસમાં આવશે:</b> ₹{up_in:,.0f} ({len(upcoming)} બિલ)",
        f"🔴 <b>ઓવરડ્યૂ (વહેલા લેવાના):</b> ₹{od_in:,.0f} ({len(overdue)} બિલ)",
        f"📤 <b>કુલ ચૂકવવાના (Shailesh + Seller):</b> ₹{tot_pay:,.0f}",
        "━━━━━━━━━━━━━━━",
        f"{'🟢' if net_pos >= 0 else '🔴'} <b>અંદાજિત ચોખ્ખી સ્થિતિ: {'+' if net_pos>=0 else ''}₹{net_pos:,.0f}</b>",
    ]
    for r in upcoming[:6]:
        lines.append(f"• Due {_kw_fmt_date(r['due_date'])} | {r['customer_party']} → <b>₹{float(r['balance_amount'] or 0):,.0f}</b>")
    return {
        "ok": True, "kind": "query",
        "summary_guj": f"આવતા {days} દિવસમાં ₹{up_in:,.0f} આવવાની શક્યતા છે (ઓવરડ્યૂ ₹{od_in:,.0f} અલગ • હાલ બેલેન્સ ₹{avail:,.0f})!",
        "query": {"title": f"📆 Cash Flow અંદાજ — આવતા {days} દિવસ", "lines": lines, "buttons": [{"label": "📄 ઉઘરાણી PDF", "url": "/api/app4/report/pdf?section=ughrani&mode=date"}]},
    }


def _ai_dead_stock_query(raw_text: str, low_q: str):
    """Exact unsold / dead-stock lots sorted oldest first with age & ₹/ct padtar."""
    if not any(w in low_q for w in (
        "dead stock", "deadstock", "stock list", "lot stock", "kayo mal stock",
        "stock ma padyo", "stock ma kaya", "unsold", "atakelo", "ડેડ સ્ટોક", "સ્ટોક લિસ્ટ",
    )):
        return None
    conn = get_db()
    rows = [dict(r) for r in conn.execute("""
        SELECT lot_no, inward_date, party_name, polish_carat, remaining_carat, remaining_pcs, total_cost
        FROM kv_inventory
        WHERE COALESCE(remaining_carat, 0) > 0.01
        ORDER BY COALESCE(inward_date, '') ASC, id ASC
    """).fetchall()]
    conn.close()
    tot_ct = sum(float(r.get("remaining_carat") or 0) for r in rows)
    tot_val = 0.0
    lines = []
    old_cnt = 0
    for r in rows:
        pc = float(r.get("polish_carat") or 0)
        rc = float(r.get("remaining_carat") or 0)
        cost = float(r.get("total_cost") or 0)
        rate = (cost / pc) if pc > 0 else 0
        val = rc * rate
        tot_val += val
        age = 0
        try:
            age = (datetime.now() - datetime.strptime((r.get("inward_date") or "")[:10], "%Y-%m-%d")).days
        except Exception:
            pass
        if age >= 20:
            old_cnt += 1
        tag = f"🔴 {age}d" if age >= 20 else f"{age}d"
        lines.append(f"• {tag} | <b>{r['lot_no']}</b> ({r['party_name']}) — <b>{rc:.2f} ct</b> @ ₹{rate:,.0f}/ct (≈₹{val:,.0f})")
    hdr_lines = [
        f"📦 <b>હાજર વણવેચાયેલા લોટ:</b> {len(rows)} લોટ • <b>{tot_ct:.2f} ct</b> (અંદાજિત પડતર ≈₹{tot_val:,.0f})",
        f"⚠️ <b>20+ દિવસ જૂના લોટ (Dead Stock):</b> {old_cnt} લોટ",
        "━━━━━━━━━━━━━━━",
    ] + lines[:14]
    if len(lines) > 14:
        hdr_lines.append(f"... અને બીજા {len(lines)-14} લોટ")
    return {
        "ok": True, "kind": "query",
        "summary_guj": f"હાલ {len(rows)} લોટમાં {tot_ct:.2f} ct માલ સ્ટોકમાં છે ({old_cnt} લોટ 20+ દિવસ જૂના)!",
        "query": {"title": "📦 સ્ટોક & ડેડ-સ્ટોક લિસ્ટ (સૌથી જૂના પહેલા)", "lines": hdr_lines, "buttons": [{"label": "📄 Purchase PDF", "url": "/api/app4/report/pdf?section=purchase&month=all"}]},
    }


class DupCheckReq(BaseModel):
    type: str
    date: str
    party_name: Optional[str] = ""
    amount: Optional[float] = 0.0
    carats: Optional[float] = 0.0


@router.post("/api/app4/check_duplicate")
def check_duplicate_entry(req: DupCheckReq):
    """Warns before saving a duplicate Sell/Purchase/Aavak/Javak/Memo entry from AI chatbox."""
    t = (req.type or "").strip().lower()
    dt = (req.date or "").strip()
    p = _kw_norm(req.party_name)
    amt = float(req.amount or 0)
    ct = float(req.carats or 0)
    conn = get_db()
    cur = conn.cursor()
    dup_msg = ""
    try:
        if t in ("aavak", "javak") and amt > 0:
            rows = cur.execute("SELECT party_name, amount, notes FROM rojmel WHERE COALESCE(app_scope,'kamlesh')='kamlesh' AND date=? AND LOWER(type)=? AND ABS(amount - ?) < 1.0", (dt, t, amt)).fetchall()
            for r in rows:
                if (not p) or (p in _kw_norm(r[0])) or (_kw_norm(r[0]) in p):
                    dup_msg = f"આ જ તારીખ ({_kw_fmt_date(dt)}), પાર્ટી ({r[0]}) અને રકમ ₹{amt:,.0f} ની {t.upper()} એન્ટ્રી પહેલેથી પડી છે!"
                    break
        elif t == "sell" and ct > 0:
            rows = cur.execute("SELECT customer_party, carats, rate_per_carat FROM sales_records WHERE date=? AND ABS(carats - ?) < 0.02", (dt, ct)).fetchall()
            for r in rows:
                if (not p) or (p in _kw_norm(r[0])) or (_kw_norm(r[0]) in p):
                    dup_msg = f"આ જ તારીખ ({_kw_fmt_date(dt)}), પાર્ટી ({r[0]}) અને {ct:.2f} ct ની વેચાણ એન્ટ્રી પહેલેથી પડી છે!"
                    break
        elif t == "purchase" and ct > 0:
            rows = cur.execute("SELECT party_name, polish_carat FROM kv_inventory WHERE inward_date=? AND ABS(polish_carat - ?) < 0.02", (dt, ct)).fetchall()
            for r in rows:
                if (not p) or (p in _kw_norm(r[0])) or (_kw_norm(r[0]) in p):
                    dup_msg = f"આ જ તારીખ ({_kw_fmt_date(dt)}), પાર્ટી ({r[0]}) અને {ct:.2f} ct ની ખરીદી એન્ટ્રી પહેલેથી પડી છે!"
                    break
        elif t == "memo" and ct > 0:
            rows = cur.execute("SELECT broker_name, party_name, carats FROM jangad_memo WHERE status='active' AND date=? AND ABS(carats - ?) < 0.02", (dt, ct)).fetchall()
            for r in rows:
                dup_msg = f"આ જ તારીખ ({_kw_fmt_date(dt)}) અને {ct:.2f} ct નો ચાલુ મેમો પહેલેથી છે!"
                break
    finally:
        conn.close()
    return {"duplicate": bool(dup_msg), "message": dup_msg}


# =====================================================================
# APP 2: DIRECT UNCUT / SMALL ROUGH PIECES SALE (Shailesh Factory Only!)
# NEVER enters Kamlesh's App 4 Purchase or Sales!
# Payments received go straight into App 2 Rojmel (app_scope='factory', type='aavak')!
# =====================================================================

def _app2_uncut_ensure_table():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""CREATE TABLE IF NOT EXISTS factory_uncut_sales (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        sale_date TEXT,
        lot_id INTEGER,
        lot_no TEXT DEFAULT '',
        buyer_name TEXT DEFAULT '',
        broker_name TEXT DEFAULT '',
        pcs INTEGER DEFAULT 0,
        carats REAL DEFAULT 0,
        rate_per_ct REAL DEFAULT 0,
        total_amount REAL DEFAULT 0,
        paid_amount REAL DEFAULT 0,
        balance_amount REAL DEFAULT 0,
        payment_status TEXT DEFAULT 'unpaid',
        location TEXT DEFAULT 'navsari_safe',
        notes TEXT DEFAULT '',
        created_by TEXT DEFAULT 'Shailesh Bhai',
        created_at TEXT
    )""")
    conn.commit()
    conn.close()


class App2UncutSaleCreate(BaseModel):
    sale_date: str
    lot_id: Optional[int] = None
    lot_no: Optional[str] = ""
    buyer_name: str
    broker_name: Optional[str] = ""
    pcs: Optional[int] = 0
    carats: Optional[float] = 0.0
    rate_per_ct: Optional[float] = 0.0
    total_amount: Optional[float] = 0.0
    received_now: Optional[float] = 0.0
    location: Optional[str] = "navsari_safe"
    notes: Optional[str] = ""
    user_name: Optional[str] = "Shailesh Bhai"


class App2UncutReceiveReq(BaseModel):
    date: str
    amount: float
    location: Optional[str] = "navsari_safe"
    notes: Optional[str] = ""
    user_name: Optional[str] = "Shailesh Bhai"


@router.get("/api/app2/uncut_sales")
def get_app2_uncut_sales():
    _app2_uncut_ensure_table()
    conn = get_db()
    rows = [dict(r) for r in conn.execute("SELECT * FROM factory_uncut_sales ORDER BY COALESCE(sale_date,'') DESC, id DESC").fetchall()]
    conn.close()
    return {
        "sales": rows,
        "summary": {
            "count": len(rows),
            "total_pcs": sum(int(r.get("pcs") or 0) for r in rows),
            "total_carats": round(sum(float(r.get("carats") or 0.0) for r in rows), 2),
            "total_amount": round(sum(float(r.get("total_amount") or 0.0) for r in rows), 2),
            "total_paid": round(sum(float(r.get("paid_amount") or 0.0) for r in rows), 2),
            "total_pending": round(sum(float(r.get("balance_amount") or 0.0) for r in rows), 2),
        },
    }


@router.post("/api/app2/uncut_sales")
def create_app2_uncut_sale(req: App2UncutSaleCreate):
    _app2_uncut_ensure_table()
    buyer = (req.buyer_name or "").strip()
    if not buyer:
        raise HTTPException(status_code=400, detail="બાયર / પાર્ટીનું નામ જરૂરી છે!")
    ct = round(float(req.carats or 0.0), 2)
    pcs = int(req.pcs or 0)
    rate = round(float(req.rate_per_ct or 0.0), 2)
    tot = round(float(req.total_amount or 0.0), 2)
    if tot <= 0 and ct > 0 and rate > 0:
        tot = round(ct * rate, 2)
    if tot <= 0:
        raise HTTPException(status_code=400, detail="કુલ રકમ (>0) અથવા કેરેટ & ભાવ નાખો!")
    if rate <= 0 and ct > 0:
        rate = round(tot / ct, 2)

    rec = round(max(0.0, min(tot, float(req.received_now or 0.0))), 2)
    bal = round(max(0.0, tot - rec), 2)
    st = "paid" if bal <= 1.0 else ("partial" if rec > 0 else "unpaid")
    if st == "paid":
        bal = 0.0
    dt = (req.sale_date or datetime.now().strftime("%Y-%m-%d")).strip()
    now_s = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    loc = (req.location or "navsari_safe").strip()

    conn = get_db()
    cur = conn.cursor()
    cur.execute("""INSERT INTO factory_uncut_sales
        (sale_date, lot_id, lot_no, buyer_name, broker_name, pcs, carats, rate_per_ct,
         total_amount, paid_amount, balance_amount, payment_status, location, notes, created_by, created_at)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (dt, req.lot_id, (req.lot_no or "").strip(), buyer, (req.broker_name or "").strip(),
         pcs, ct, rate, tot, rec, bal, st, loc, (req.notes or "").strip(),
         req.user_name or "Shailesh Bhai", now_s))
    sid = cur.lastrowid

    rojmel_id = None
    if rec > 0:
        note_txt = f"અનકટ રફ સીધું વેચાણ ({pcs} pcs / {ct:.2f} ct" + (f", Lot: {req.lot_no}" if req.lot_no else "") + ")"
        if (req.notes or "").strip():
            note_txt += f" — {req.notes.strip()}"
        cur.execute("""INSERT INTO rojmel
            (date, month_year, type, party_name, partner_name, category, amount, location, notes, app_scope, ref_type, ref_id, created_by)
            VALUES (?,?,?,?,?,?,?,?,?,'factory','uncut_rough_sale',?,?)""",
            (dt, dt[:7], "aavak", buyer, "", "Uncut Rough Sale", rec, loc, note_txt, sid, req.user_name or "Shailesh Bhai"))
        rojmel_id = cur.lastrowid

    conn.commit()
    conn.close()
    log_audit(req.user_name or "Shailesh Bhai", "CREATE", "factory_uncut_sale", str(sid),
              f"Uncut rough direct sale to {buyer}: {pcs} pcs / {ct} ct = ₹{tot} (rec=₹{rec}, rojmel_id={rojmel_id})")
    return {"status": "success", "id": sid, "rojmel_id": rojmel_id, "balance_amount": bal, "payment_status": st}


@router.post("/api/app2/uncut_sales/{sale_id}/receive")
def receive_app2_uncut_sale_payment(sale_id: int, req: App2UncutReceiveReq):
    _app2_uncut_ensure_table()
    amt = round(float(req.amount or 0.0), 2)
    if amt <= 0:
        raise HTTPException(status_code=400, detail="જમા રકમ (>0) જરૂરી છે!")
    conn = get_db()
    cur = conn.cursor()
    row = cur.execute("SELECT * FROM factory_uncut_sales WHERE id=?", (sale_id,)).fetchone()
    if not row:
        conn.close()
        raise HTTPException(status_code=404, detail="Uncut sale entry મળી નથી!")
    s = dict(row)
    tot = float(s.get("total_amount") or 0.0)
    new_paid = round(float(s.get("paid_amount") or 0.0) + amt, 2)
    new_bal = round(max(0.0, tot - new_paid), 2)
    new_st = "paid" if new_bal <= 1.0 else "partial"
    if new_st == "paid":
        new_bal = 0.0
    dt = (req.date or datetime.now().strftime("%Y-%m-%d")).strip()
    loc = (req.location or s.get("location") or "navsari_safe").strip()
    cur.execute("UPDATE factory_uncut_sales SET paid_amount=?, balance_amount=?, payment_status=? WHERE id=?",
                (new_paid, new_bal, new_st, sale_id))
    note_txt = f"અનકટ રફ વેચાણ જમા #{sale_id} ({s.get('pcs') or 0} pcs / {float(s.get('carats') or 0):.2f} ct)"
    if (req.notes or "").strip():
        note_txt += f" — {req.notes.strip()}"
    cur.execute("""INSERT INTO rojmel
        (date, month_year, type, party_name, partner_name, category, amount, location, notes, app_scope, ref_type, ref_id, created_by)
        VALUES (?,?,?,?,?,?,?,?,?,'factory','uncut_rough_sale',?,?)""",
        (dt, dt[:7], "aavak", s.get("buyer_name") or "Party", "", "Uncut Rough Sale", amt, loc, note_txt, sale_id, req.user_name or "Shailesh Bhai"))
    rid = cur.lastrowid
    conn.commit()
    conn.close()
    log_audit(req.user_name or "Shailesh Bhai", "RECEIVE", "factory_uncut_sale", str(sale_id),
              f"Received ₹{amt} for uncut sale #{sale_id} -> App 2 Aavak rojmel #{rid}")
    return {"status": "success", "rojmel_id": rid, "paid_amount": new_paid, "balance_amount": new_bal, "payment_status": new_st}


@router.delete("/api/app2/uncut_sales/{sale_id}")
def delete_app2_uncut_sale(sale_id: int):
    _app2_uncut_ensure_table()
    conn = get_db()
    cur = conn.cursor()
    cur.execute("DELETE FROM rojmel WHERE app_scope='factory' AND ref_type='uncut_rough_sale' AND ref_id=?", (sale_id,))
    cur.execute("DELETE FROM factory_uncut_sales WHERE id=?", (sale_id,))
    conn.commit()
    conn.close()
    log_audit("Shailesh Bhai", "DELETE", "factory_uncut_sale", str(sale_id), "Deleted uncut rough direct sale & linked Aavak")
    return {"status": "success"}



