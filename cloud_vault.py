import os
import gzip
import json
import time
import base64
import shutil
import sqlite3
import tempfile
import threading
import requests
from datetime import datetime

try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass

VAULT_LOCK = threading.Lock()
_LAST_DRIVE_SYNC_TS = 0.0
_STATUS = {
    "vault_enabled": False,
    "drive_enabled": False,
    "restored_on_boot": False,
    "vault_file_missing": False,
    "restored_at": None,
    "last_vault_sync_at": None,
    "last_vault_reason": None,
    "last_vault_bytes": 0,
    "last_drive_sync_at": None,
    "last_error": None,
}

DRIVE_ACCOUNT_ID = "ca_AFC5Kktnb_xl"
DRIVE_USER_ID = "pg-test-ad2fd328-6a25-46b5-a7c9-198945321b4c"
DRIVE_FOLDER_NAME = "Krishnashray_Jewels_ERP_Backups"
DRIVE_MASTER_FILE = "Krishnashray_Jewels_Master_ERP_DB.json"
DRIVE_CSV_FILE = "Krishnashray_Jewels_Master_Summary.csv"

def _is_disabled():
    return os.getenv("ERP_VAULT_DISABLE", "").strip() in ("1", "true", "yes")

def _get_vault_cfg():
    tok = (os.getenv("ERP_VAULT_TOKEN") or "").strip()
    repo = (os.getenv("ERP_VAULT_REPO") or "krishnashrayjewels/krishnashray-erp-vault").strip()
    if not tok:
        try:
            import subprocess
            p = subprocess.Popen(['git', 'credential', 'fill'], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
            out, _ = p.communicate('protocol=https\nhost=github.com\nusername=krishnashrayjewels\n')
            for line in out.splitlines():
                if line.startswith('password='):
                    tok = line.split('=', 1)[1].strip()
                    break
        except Exception:
            pass
    return tok, repo

def _gh_headers(tok: str):
    return {
        "Authorization": f"token {tok}",
        "Accept": "application/vnd.github+json",
    }

def _atomic_sqlite_bytes(db_path: str) -> bytes:
    """Takes a crash-safe, WAL-consistent hot backup of SQLite db_path and returns gzip bytes."""
    if not os.path.exists(db_path):
        return b""
    tmp_fd, tmp_file = tempfile.mkstemp(prefix="vault_snap_", suffix=".db")
    os.close(tmp_fd)
    try:
        src = sqlite3.connect(db_path, timeout=30.0)
        dst = sqlite3.connect(tmp_file, timeout=30.0)
        with dst:
            src.backup(dst)
        dst.close()
        src.close()
        with open(tmp_file, "rb") as f:
            raw = f.read()
        return gzip.compress(raw, compresslevel=6)
    finally:
        try:
            os.remove(tmp_file)
        except Exception:
            pass

def restore_db_on_startup(db_path: str) -> bool:
    """Restores latest live database from Private Cloud Vault BEFORE init_db() runs."""
    if _is_disabled():
        return False
    tok, repo = _get_vault_cfg()
    if not tok:
        return False

    _STATUS["vault_enabled"] = True
    url = f"https://api.github.com/repos/{repo}/contents/diamond_hisab.db.gz"
    with VAULT_LOCK:
        try:
            r = requests.get(url, headers=_gh_headers(tok), timeout=20)
            if r.status_code == 404:
                _STATUS["vault_file_missing"] = True
                print("ℹ️ Cloud Vault initialized empty — will create baseline after init_db().")
                return False
            if not r.ok:
                _STATUS["last_error"] = f"Restore HTTP {r.status_code}"
                return False

            data = r.json()
            b64_content = data.get("content", "")
            if not b64_content and data.get("download_url"):
                raw_dl = requests.get(data["download_url"], headers={"Authorization": f"token {tok}"}, timeout=25)
                if raw_dl.ok:
                    gz_bytes = raw_dl.content
                else:
                    return False
            else:
                gz_bytes = base64.b64decode(b64_content)

            raw_db = gzip.decompress(gz_bytes)
            tmp_restore = db_path + ".restore_tmp"
            os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
            with open(tmp_restore, "wb") as f:
                f.write(raw_db)

            # Verify SQLite integrity before replacing DB_FILE
            c = sqlite3.connect(tmp_restore, timeout=15.0)
            chk = c.execute("PRAGMA integrity_check").fetchone()
            c.close()
            if not chk or chk[0] != "ok":
                os.remove(tmp_restore)
                _STATUS["last_error"] = "Integrity check failed on cloud restore"
                return False

            os.replace(tmp_restore, db_path)
            # Clean stale WAL/SHM files if any
            for ext in ("-wal", "-shm"):
                if os.path.exists(db_path + ext):
                    try:
                        os.remove(db_path + ext)
                    except Exception:
                        pass

            _STATUS["restored_on_boot"] = True
            _STATUS["restored_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            _STATUS["last_vault_bytes"] = len(raw_db)
            print(f"✅ [CLOUD VAULT] Restored live DB cleanly ({len(raw_db):,} bytes) from {repo}!")
            return True
        except Exception as e:
            _STATUS["last_error"] = f"Restore err: {str(e)[:120]}"
            print(f"⚠️ [CLOUD VAULT] Restore notice: {e}")
            return False

def _push_to_github_vault(gz_bytes: bytes, reason: str) -> bool:
    tok, repo = _get_vault_cfg()
    if not tok or not gz_bytes:
        return False
    _STATUS["vault_enabled"] = True
    url = f"https://api.github.com/repos/{repo}/contents/diamond_hisab.db.gz"
    b64_str = base64.b64encode(gz_bytes).decode("ascii")

    for attempt in range(2):
        sha = None
        try:
            g = requests.get(url, headers=_gh_headers(tok), timeout=15)
            if g.ok:
                sha = g.json().get("sha")
        except Exception:
            pass

        payload = {
            "message": f"auto-sync: {reason} @ {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            "content": b64_str,
        }
        if sha:
            payload["sha"] = sha

        r = requests.put(url, headers=_gh_headers(tok), json=payload, timeout=25)
        if r.status_code in (200, 201):
            _STATUS["last_vault_sync_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            _STATUS["last_vault_reason"] = reason
            _STATUS["last_vault_bytes"] = len(gz_bytes)
            _STATUS["last_error"] = None
            return True
        elif r.status_code == 409 and attempt == 0:
            time.sleep(0.2)
            continue
        else:
            _STATUS["last_error"] = f"Push HTTP {r.status_code}: {r.text[:100]}"
            return False
    return False

def _composio_exec(slug: str, args: dict):
    ck = (os.getenv("COMPOSIO_API_KEY") or "").strip()
    if not ck:
        return None
    r = requests.post(
        f"https://backend.composio.dev/api/v3/tools/execute/{slug}",
        headers={"x-api-key": ck, "Content-Type": "application/json"},
        json={"connected_account_id": DRIVE_ACCOUNT_ID, "user_id": DRIVE_USER_ID, "arguments": args},
        timeout=25,
    )
    if r.ok:
        return r.json()
    return None

def sync_to_google_drive(db_path: str, force: bool = False) -> bool:
    """Updates ONE single master JSON + CSV file inside Krishnashray Google Drive (no duplicates)."""
    global _LAST_DRIVE_SYNC_TS
    if _is_disabled():
        return False
    ck = (os.getenv("COMPOSIO_API_KEY") or "").strip()
    if not ck or not os.path.exists(db_path):
        return False
    _STATUS["drive_enabled"] = True

    now = time.time()
    if not force and (now - _LAST_DRIVE_SYNC_TS) < 60.0:
        return False
    _LAST_DRIVE_SYNC_TS = now

    try:
        gz_bytes = _atomic_sqlite_bytes(db_path)
        if not gz_bytes:
            return False

        # Find/create dedicated folder
        res_folder = _composio_exec("GOOGLEDRIVE_FIND_FILE", {"q": f"name = '{DRIVE_FOLDER_NAME}' and mimeType = 'application/vnd.google-apps.folder' and trashed = false", "pageSize": 2})
        files = ((res_folder or {}).get("data") or {}).get("files") or []
        if files:
            folder_id = files[0]["id"]
        else:
            cf = _composio_exec("GOOGLEDRIVE_CREATE_FOLDER", {"folder_name": DRIVE_FOLDER_NAME})
            folder_id = ((cf or {}).get("data") or {}).get("id")
        if not folder_id:
            return False

        # Build readable summary + recoverable snapshot JSON
        conn = sqlite3.connect(db_path, timeout=20.0)
        conn.row_factory = sqlite3.Row
        tables = {}
        csv_lines = ["Table,Date,Party,Details,Amount"]
        for tname in ["rough_lots", "kv_inventory", "sales_records", "karigar_entries", "rojmel", "jangad_memo", "fixed_assets", "app5_invoices", "parties"]:
            try:
                rows = [dict(r) for r in conn.execute(f"SELECT * FROM {tname} ORDER BY id DESC").fetchall()]
                tables[tname] = rows
                for r in rows[:200]:
                    dt = r.get("date") or r.get("inward_date") or ""
                    pt = (r.get("customer_party") or r.get("party_name") or r.get("karigar_name") or r.get("asset_name") or "").replace(",", " ")
                    amt = r.get("total_amount") or r.get("total_rough_amount") or r.get("total_cost") or r.get("amount") or 0
                    det = (r.get("lot_no") or r.get("process_type") or r.get("category") or "").replace(",", " ")
                    csv_lines.append(f"{tname},{dt},{pt},{det},{amt}")
            except Exception:
                tables[tname] = []
        conn.close()

        master_payload = json.dumps({
            "company": "KRISHNASHRAY JEWELS",
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "db_gz_b64": base64.b64encode(gz_bytes).decode("ascii"),
            "record_counts": {k: len(v) for k, v in tables.items()},
            "data": tables
        }, ensure_ascii=False, indent=2)

        def _upsert_drive_text(fname: str, content_str: str, mime: str):
            f_res = _composio_exec("GOOGLEDRIVE_FIND_FILE", {"q": f"name = '{fname}' and '{folder_id}' in parents and trashed = false", "pageSize": 2})
            found = ((f_res or {}).get("data") or {}).get("files") or []
            if found:
                _composio_exec("GOOGLEDRIVE_EDIT_FILE", {"file_id": found[0]["id"], "content": content_str, "mime_type": mime})
            else:
                _composio_exec("GOOGLEDRIVE_CREATE_FILE_FROM_TEXT", {"file_name": fname, "parent_id": folder_id, "content": content_str, "mime_type": mime})

        _upsert_drive_text(DRIVE_MASTER_FILE, master_payload, "application/json")
        _upsert_drive_text(DRIVE_CSV_FILE, "\n".join(csv_lines), "text/csv")

        _STATUS["last_drive_sync_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        return True
    except Exception as e:
        print(f"⚠️ Google Drive sync notice: {e}")
        return False

def sync_to_cloud(db_path: str, reason: str = "write", async_drive: bool = True) -> bool:
    """Synchronously persists SQLite to Private GitHub Vault and asynchronously mirrors to Google Drive."""
    if _is_disabled():
        return False
    tok, _ = _get_vault_cfg()
    ck = (os.getenv("COMPOSIO_API_KEY") or "").strip()
    if not tok and not ck:
        return False

    ok = False
    with VAULT_LOCK:
        try:
            gz_bytes = _atomic_sqlite_bytes(db_path)
            if tok and gz_bytes:
                ok = _push_to_github_vault(gz_bytes, reason)
        except Exception as e:
            _STATUS["last_error"] = str(e)[:120]

    if ck:
        _STATUS["drive_enabled"] = True
        if async_drive:
            threading.Thread(target=sync_to_google_drive, args=(db_path, False), daemon=True).start()
        else:
            sync_to_google_drive(db_path, force=True)

    return ok

def get_cloud_status() -> dict:
    tok, _ = _get_vault_cfg()
    ck = (os.getenv("COMPOSIO_API_KEY") or "").strip()
    _STATUS["vault_enabled"] = bool(tok) and not _is_disabled()
    _STATUS["drive_enabled"] = bool(ck) and not _is_disabled()
    return dict(_STATUS)
