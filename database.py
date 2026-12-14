import os
import sqlite3
import json
from datetime import datetime
from typing import Optional, List, Dict, Any

ERP_DIR = os.path.dirname(os.path.abspath(__file__))
DB_FILE = os.environ.get("DIAMOND_DB_PATH", os.path.join(ERP_DIR, "diamond_hisab.db"))

def get_db():
    conn = sqlite3.connect(DB_FILE, timeout=30.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA busy_timeout=30000;")
    except Exception:
        pass
    return conn

def init_db():
    conn = get_db()
    cursor = conn.cursor()
    
    # 1. Users Table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        full_name TEXT NOT NULL,
        pin TEXT NOT NULL DEFAULT '1234',
        role TEXT NOT NULL DEFAULT 'manager',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')
    
    # 2. Parties Table (Suppliers, Buyers, Brokers)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS parties (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT UNIQUE NOT NULL,
        party_type TEXT NOT NULL, -- 'rough_seller', 'polish_buyer', 'broker', 'other'
        phone TEXT,
        gstin TEXT,
        city TEXT DEFAULT 'Surat',
        state TEXT DEFAULT 'Gujarat',
        state_code TEXT DEFAULT '24',
        notes TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')
    
    # 3. Rough & Manufacturing Lots Table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS rough_lots (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        lot_no TEXT UNIQUE NOT NULL,
        date TEXT NOT NULL,
        party_name TEXT NOT NULL,
        broker_name TEXT,
        rough_carat REAL NOT NULL,
        rate REAL NOT NULL,
        chhadti REAL NOT NULL, -- pieces per carat
        total_rough_amount REAL NOT NULL,
        
        -- Estimate Section
        est_pcs INTEGER NOT NULL,
        est_polish_carat REAL NOT NULL,
        est_yield_pct REAL NOT NULL,
        est_labour_rate REAL NOT NULL DEFAULT 40.0,
        est_total_labour REAL NOT NULL,
        est_polish_cost_per_ct REAL NOT NULL,
        
        -- Actual Result Section
        status TEXT NOT NULL DEFAULT 'in_process',
        actual_polish_carat REAL DEFAULT 0,
        actual_pcs INTEGER DEFAULT 0,
        actual_ghat_pct REAL DEFAULT 0,
        actual_labour_rate REAL DEFAULT 40.0,
        actual_total_labour REAL DEFAULT 0,
        
        -- Payment & Terms Section
        terms_days INTEGER DEFAULT 30,
        due_date TEXT,
        paid_amount REAL DEFAULT 0.0,
        balance_amount REAL DEFAULT 0.0,
        payment_status TEXT DEFAULT 'unpaid',
        
        notes TEXT,
        created_by TEXT NOT NULL,
        updated_by TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')
    
    # 4. Manufacturing Labour Payments
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS labour_payments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        lot_no TEXT,
        date TEXT NOT NULL,
        amount REAL NOT NULL,
        payment_mode TEXT DEFAULT 'Cash',
        notes TEXT,
        created_by TEXT NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')
    
    # 5. KV Dobariya Trading Inventory
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS kv_inventory (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        lot_no TEXT NOT NULL,
        lot_id INTEGER,
        inward_date TEXT NOT NULL,
        month_year TEXT NOT NULL,
        total_pcs INTEGER NOT NULL,
        polish_carat REAL NOT NULL,
        labour_cost_per_pc REAL NOT NULL DEFAULT 50.0,
        rough_cost_share REAL NOT NULL DEFAULT 0.0,
        total_cost REAL NOT NULL,
        
        sold_pcs INTEGER DEFAULT 0,
        sold_carats REAL DEFAULT 0,
        remaining_pcs INTEGER NOT NULL,
        remaining_carat REAL NOT NULL,
        status TEXT NOT NULL DEFAULT 'in_stock',
        created_by TEXT NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')
    
    # 6. Sales Records (Regular / Cash Memo & GST Invoice)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS sales_records (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        sale_type TEXT DEFAULT 'regular', -- 'regular' (Cash Memo/Non-GST) or 'gst_invoice'
        invoice_no TEXT,
        lot_no TEXT NOT NULL,
        inventory_id INTEGER,
        date TEXT NOT NULL,
        month_year TEXT NOT NULL,
        customer_party TEXT NOT NULL,
        customer_gstin TEXT,
        customer_city TEXT DEFAULT 'Surat',
        customer_state TEXT DEFAULT 'Gujarat',
        broker_name TEXT,
        brokerage_pct REAL DEFAULT 0.0,
        carats REAL NOT NULL,
        pcs INTEGER NOT NULL,
        rate_per_pc REAL NOT NULL, -- >= 70
        rate_per_carat REAL NOT NULL,
        total_amount REAL NOT NULL,
        brokerage_amount REAL DEFAULT 0.0,
        profit_loss REAL DEFAULT 0.0,
        
        -- GST Details (Optional)
        hsn_code TEXT DEFAULT '71023910',
        gst_rate REAL DEFAULT 0.0,
        cgst_amount REAL DEFAULT 0.0,
        sgst_amount REAL DEFAULT 0.0,
        igst_amount REAL DEFAULT 0.0,
        grand_total REAL,
        
        -- Payment & Due Terms Tracking
        terms_days INTEGER DEFAULT 30,
        due_date TEXT,
        paid_amount REAL DEFAULT 0.0,
        balance_amount REAL,
        payment_status TEXT DEFAULT 'unpaid', -- unpaid, partial, paid
        
        notes TEXT,
        created_by TEXT NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')
    
    # 7. Jangad / Memo Table (Diamonds out for inspection / on memo)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS jangad_memo (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        memo_no TEXT UNIQUE NOT NULL,
        date TEXT NOT NULL,
        party_name TEXT NOT NULL,
        broker_name TEXT,
        lot_no TEXT NOT NULL,
        inventory_id INTEGER,
        pcs INTEGER NOT NULL,
        carats REAL NOT NULL,
        est_rate REAL NOT NULL,
        total_val REAL NOT NULL,
        status TEXT DEFAULT 'out_on_memo', -- 'out_on_memo', 'sold', 'returned'
        returned_pcs INTEGER DEFAULT 0,
        returned_carats REAL DEFAULT 0.0,
        return_date TEXT,
        notes TEXT,
        created_by TEXT NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')
    
    # 8. Invoice & Bill Payments (Partial / Full Payments)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS invoice_payments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        sale_id INTEGER NOT NULL,
        invoice_no TEXT,
        party_name TEXT NOT NULL,
        date TEXT NOT NULL,
        amount REAL NOT NULL,
        payment_mode TEXT DEFAULT 'Cash', -- 'Cash', 'Angadia', 'Bank', 'Cheque', 'RTGS'
        reference_no TEXT,
        notes TEXT,
        created_by TEXT NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')
    
    # 9. Party Payments (General Party Ledgers)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS party_payments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        party_name TEXT NOT NULL,
        party_type TEXT NOT NULL,
        payment_type TEXT NOT NULL,
        date TEXT NOT NULL,
        amount REAL NOT NULL,
        payment_mode TEXT DEFAULT 'Bank',
        reference_no TEXT,
        notes TEXT,
        created_by TEXT NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')
    
    # 10. Rojmel (Daily Cash & Bank Register)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS rojmel (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        date TEXT NOT NULL,
        month_year TEXT NOT NULL,
        type TEXT NOT NULL, -- 'aavak', 'javak', 'kharcho', 'uchhina_lidha', 'uchhina_aapya'
        party_name TEXT,
        category TEXT,
        amount REAL NOT NULL,
        notes TEXT,
        created_by TEXT NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')
    
    # 11. Monthly Rollover Table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS monthly_rollovers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        from_month TEXT NOT NULL,
        to_month TEXT NOT NULL,
        total_pcs INTEGER NOT NULL,
        total_carats REAL NOT NULL,
        total_cost REAL NOT NULL,
        rollover_date TEXT NOT NULL,
        created_by TEXT NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')
    
    # 12. Audit Log Table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS audit_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_name TEXT NOT NULL,
        action TEXT NOT NULL,
        entity_type TEXT NOT NULL,
        entity_id TEXT,
        description TEXT NOT NULL,
        details_json TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')

    # 13. Karigar & Factory Process Entries Table (For App 3)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS karigar_entries (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        date TEXT NOT NULL,
        karigar_name TEXT NOT NULL,
        process_type TEXT NOT NULL,
        lot_no TEXT,
        pcs INTEGER DEFAULT 0,
        rate_per_pc REAL DEFAULT 0.0,
        amount REAL NOT NULL,
        paid_amount REAL DEFAULT 0.0,
        balance REAL DEFAULT 0.0,
        payment_mode TEXT DEFAULT 'cash',
        notes TEXT,
        edit_reason TEXT,
        created_by TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')

    # 14. Fixed Assets & Machinery Table (For Master Capital Portfolio)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS fixed_assets (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        date TEXT NOT NULL,
        asset_name TEXT NOT NULL,
        category TEXT NOT NULL,
        amount REAL NOT NULL,
        location TEXT DEFAULT 'Navsari Factory',
        notes TEXT,
        created_by TEXT DEFAULT 'Kamlesh Dobariya',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')
    
    # 15. Hisab Audit Records (Dec 8 Boss order - har gap ka likhit record, koi delete nahi)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS audit_records (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        created_at TEXT,
        department TEXT,
        item TEXT,
        gap_amount REAL,
        note TEXT,
        declared_by TEXT DEFAULT 'Fo (per Kamlesh)'
    )
    ''')
    
    # --- AUTO MIGRATION ---
    def add_col_if_missing(table, col, col_def):
        cursor.execute(f"PRAGMA table_info({table})")
        cols = [r["name"] for r in cursor.fetchall()]
        if col not in cols:
            cursor.execute(f"ALTER TABLE {table} ADD COLUMN {col} {col_def}")
            
    add_col_if_missing("sales_records", "sale_type", "TEXT DEFAULT 'regular'")
    add_col_if_missing("sales_records", "invoice_no", "TEXT")
    add_col_if_missing("sales_records", "customer_gstin", "TEXT")
    add_col_if_missing("sales_records", "customer_city", "TEXT DEFAULT 'Surat'")
    add_col_if_missing("sales_records", "customer_state", "TEXT DEFAULT 'Gujarat'")
    add_col_if_missing("sales_records", "hsn_code", "TEXT DEFAULT '71023910'")
    add_col_if_missing("sales_records", "gst_rate", "REAL DEFAULT 0.0")
    add_col_if_missing("sales_records", "cgst_amount", "REAL DEFAULT 0.0")
    add_col_if_missing("sales_records", "sgst_amount", "REAL DEFAULT 0.0")
    add_col_if_missing("sales_records", "igst_amount", "REAL DEFAULT 0.0")
    add_col_if_missing("sales_records", "grand_total", "REAL")
    add_col_if_missing("sales_records", "terms_days", "INTEGER DEFAULT 30")
    add_col_if_missing("sales_records", "due_date", "TEXT")
    add_col_if_missing("sales_records", "paid_amount", "REAL DEFAULT 0.0")
    add_col_if_missing("sales_records", "balance_amount", "REAL")
    add_col_if_missing("sales_records", "payment_status", "TEXT DEFAULT 'unpaid'")
    add_col_if_missing("sales_records", "original_carats", "REAL DEFAULT 0.0")
    add_col_if_missing("sales_records", "billed_carats", "REAL DEFAULT 0.0")
    add_col_if_missing("sales_records", "tip_kapat_carats", "REAL DEFAULT 0.02")
    add_col_if_missing("sales_records", "dalali_pct", "REAL DEFAULT 1.0")
    add_col_if_missing("sales_records", "dalali_amount", "REAL DEFAULT 0.0")
    add_col_if_missing("sales_records", "net_in_hand_amount", "REAL DEFAULT 0.0")
    add_col_if_missing("sales_records", "actual_rate_per_carat", "REAL DEFAULT 0.0")
    add_col_if_missing("sales_records", "customer_mobile", "TEXT")
    add_col_if_missing("sales_records", "packet_marking", "TEXT")
    add_col_if_missing("rough_lots", "est_polish_carat", "REAL DEFAULT 0.0")
    add_col_if_missing("rough_lots", "est_polish_cost_per_ct_50", "REAL DEFAULT 0.0")
    
    add_col_if_missing("rough_lots", "terms_days", "INTEGER DEFAULT 30")
    add_col_if_missing("rough_lots", "due_date", "TEXT")
    add_col_if_missing("rough_lots", "paid_amount", "REAL DEFAULT 0.0")
    add_col_if_missing("rough_lots", "balance_amount", "REAL DEFAULT 0.0")
    add_col_if_missing("rough_lots", "payment_status", "TEXT DEFAULT 'unpaid'")
    add_col_if_missing("rough_lots", "actual_polish_cost_per_ct", "REAL DEFAULT 0.0")
    
    add_col_if_missing("party_payments", "reference_no", "TEXT")
    add_col_if_missing("parties", "gstin", "TEXT")
    add_col_if_missing("parties", "address", "TEXT")
    add_col_if_missing("parties", "pan_no", "TEXT")
    add_col_if_missing("rough_lots", "sold_status", "TEXT DEFAULT 'available'")
    add_col_if_missing("rough_lots", "is_real_app2", "INTEGER DEFAULT 0")
    add_col_if_missing("rough_lots", "lot_type", "TEXT DEFAULT 'own_rough'")
    add_col_if_missing("rough_lots", "current_stage", "TEXT DEFAULT 'અંદાજ / રફ'")
    add_col_if_missing("rough_lots", "party_labour_rate", "REAL DEFAULT 0.0")
    add_col_if_missing("rough_lots", "broker_dalali_per_pc", "REAL DEFAULT 0.0")
    add_col_if_missing("rough_lots", "shailesh_rate_per_pc", "REAL DEFAULT 50.0")
    add_col_if_missing("sales_records", "lot_type", "TEXT DEFAULT 'own_rough'")
    add_col_if_missing("sales_records", "broker_dalali_per_pc", "REAL DEFAULT 0.0")
    add_col_if_missing("rojmel", "partner_name", "TEXT")
    add_col_if_missing("rojmel", "location", "TEXT DEFAULT 'surat_safe'")
    add_col_if_missing("rojmel", "app_scope", "TEXT DEFAULT 'factory'")
    add_col_if_missing("rojmel", "ref_type", "TEXT")
    add_col_if_missing("rojmel", "ref_id", "INTEGER")
    
    add_col_if_missing("kv_inventory", "party_name", "TEXT DEFAULT 'Factory (Shailesh)'")
    add_col_if_missing("kv_inventory", "broker_name", "TEXT DEFAULT ''")
    add_col_if_missing("kv_inventory", "terms_days", "INTEGER DEFAULT 30")
    add_col_if_missing("kv_inventory", "due_date", "TEXT")
    add_col_if_missing("kv_inventory", "paid_amount", "REAL DEFAULT 0.0")
    add_col_if_missing("kv_inventory", "balance_amount", "REAL DEFAULT 0.0")
    add_col_if_missing("kv_inventory", "payment_status", "TEXT DEFAULT 'unpaid'")
    add_col_if_missing("sales_records", "broker_mobile", "TEXT")
    add_col_if_missing("jangad_memo", "broker_mobile", "TEXT")
    add_col_if_missing("jangad_memo", "party_mobile", "TEXT")
    
    # Edit tracking columns
    for tbl in ["rough_lots", "rojmel", "karigar_entries", "sales_records", "kv_inventory"]:
        add_col_if_missing(tbl, "is_edited", "INTEGER DEFAULT 0")
        add_col_if_missing(tbl, "edited_by", "TEXT")
        add_col_if_missing(tbl, "edited_at", "TEXT")
    
    # No fake demo assets seeded — start clean at ₹0
    
    # Default users
    cursor.execute('SELECT COUNT(*) as count FROM users')
    if cursor.fetchone()['count'] == 0:
        default_users = [
            ('kvdobariya', 'Kamlesh Dobariya (Owner)', '7777', 'admin'),
            ('shailesh', 'Shailesh Bhai', '1234', 'manager'),
            ('dinesh', 'Dinesh Bhai', '1234', 'manager'),
            ('pappa', 'Pappa (Senior)', '1111', 'admin'),
        ]
        cursor.executemany(
            'INSERT INTO users (username, full_name, pin, role) VALUES (?, ?, ?, ?)',
            default_users
        )
    
    
    # Clean only exact legacy demo asset names (never delete real assets by amount!)
    try:
        cursor.execute("DELETE FROM fixed_assets WHERE asset_name IN ('ઓફિસ / ફેક્ટરી મિલકત (Office Property)', 'સરાણ મશીનરી (Sarin / Scaife Machines)', '4P મશીન (4P Machine)', 'લેસર કટિંગ મશીન (Laser Cutting Machine)', 'GALAXY સ્કેનિંગ મશીન (Galaxy Machine)')")
    except Exception:
        pass

    # --- Column migrations (safe: skip if already exists) ---
    for stmt in [
        "ALTER TABLE sales_records ADD COLUMN less_pct REAL DEFAULT 0",
        "ALTER TABLE sales_records ADD COLUMN less_amount REAL DEFAULT 0",
        "ALTER TABLE kv_inventory ADD COLUMN less_pct REAL DEFAULT 0",
        "ALTER TABLE kv_inventory ADD COLUMN dalali_pct REAL DEFAULT 0",
        "ALTER TABLE sales_records ADD COLUMN created_at TIMESTAMP",
                "ALTER TABLE kv_inventory ADD COLUMN dalali_amount REAL DEFAULT 0",
        "ALTER TABLE karigar_entries ADD COLUMN edit_reason TEXT",
    ]:
        try:
            cursor.execute(stmt)
        except Exception:
            pass

    # Dec 11 2026 (Kamlesh order): sell ka બાકી = chhokhhi rakam (net in-hand, sab katkut) − jama.
    # Purane rows gross/grand basis par the; har startup par sab sell orders net basis par set (self-heal).
    try:
        cursor.execute("""
            UPDATE sales_records
            SET balance_amount = CASE
                WHEN COALESCE(net_in_hand_amount, grand_total, total_amount, 0) - COALESCE(paid_amount, 0) <= 1 THEN 0.0
                ELSE ROUND(COALESCE(net_in_hand_amount, grand_total, total_amount, 0) - COALESCE(paid_amount, 0), 2)
            END
        """)
    except Exception:
        pass

    conn.commit()
    conn.close()

def log_audit(user_name: str, action: str, entity_type: str, entity_id: str, description: str, details: dict = None):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        INSERT INTO audit_logs (user_name, action, entity_type, entity_id, description, details_json)
        VALUES (?, ?, ?, ?, ?, ?)
    ''', (user_name, action, entity_type, str(entity_id), description, json.dumps(details or {}, ensure_ascii=False)))
    conn.commit()
    conn.close()

if __name__ == '__main__':
    init_db()
    print("Database & Jangad Memo tables initialized successfully!")
