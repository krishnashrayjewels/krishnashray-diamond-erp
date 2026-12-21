#!/usr/bin/env python3
"""
Krishnashray ERP - Data Safety / Restore tooling (Dec 21 2026, Boss approved)

Vault = github repo krishnashrayjewels/krishnashray-erp-vault.
Every write pushes a NEW commit of diamond_hisab.db.gz, so history is permanent.
On every app boot, cloud_vault.restore_db_on_startup() restores the LATEST vault
copy after a SQLite integrity check.

Commands (run from repo root, needs `gh` logged in):
  python3 safety/restore_db.py list
      -> last 20 vault versions (commit, time, reason)
  python3 safety/restore_db.py show <sha|tag>
      -> download that version, integrity-check, save under safety/restore_downloads/,
         print row counts of key tables (safe, no live side effect)
  python3 safety/restore_db.py restore <sha|tag> --confirm "reason"
      -> BOSS-APPROVED ONLY. Pushes that version as the vault's current
         diamond_hisab.db.gz with a RESTORE commit message. Next app restart /
         deploy restores it live. Entries made AFTER that version are lost.
Known-good tags: good-YYYY-MM-DD are pushed after a verified-good deploy+data check.
"""
import base64, gzip, json, os, sqlite3, subprocess, sys, tempfile

REPO = "krishnashrayjewels/krishnashray-erp-vault"
DB_FILE = "diamond_hisab.db.gz"
DL_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "restore_downloads")
KEY_TABLES = ["rough_lots", "kv_inventory", "sales_records", "karigar_entries",
              "rojmel", "jangad_memo", "fixed_assets", "app5_invoices", "parties"]

def _cred_token():
    """Pull the saved GitHub https credential via git credential fill (no secrets stored)."""
    if os.environ.get("GH_TOKEN"):
        return os.environ["GH_TOKEN"]
    try:
        q = subprocess.run(["git", "credential", "fill"], input="protocol=https\nhost=github.com\n\n",
                           capture_output=True, text=True, timeout=30)
        for line in q.stdout.splitlines():
            if line.startswith("password="):
                return line.split("=", 1)[1].strip()
    except Exception:
        pass
    return None

def gh(*args):
    last = None
    for attempt in range(3):
        env = dict(os.environ)
        tok = _cred_token()
        if tok:
            env["GH_TOKEN"] = tok
        r = subprocess.run(["gh", "api", *args], capture_output=True, text=True, timeout=120, env=env)
        if r.returncode == 0 and r.stdout.strip():
            return r
        last = r
        import time as _t; _t.sleep(2 * (attempt + 1))
    r = last
    if r.returncode != 0:
        sys.exit(f"gh api failed: {(r.stderr or '').strip()[:400]}")
    sys.exit(f"gh api returned empty stdout (rc {r.returncode}): {(r.stderr or '').strip()[:400]}")

def resolve(ref):
    r = gh(f"repos/{REPO}/commits/{ref}")
    if r.returncode != 0:
        sys.exit(f"ref not found: {ref}\n{r.stderr}")
    j = json.loads(r.stdout)
    return j["sha"], j["commit"]["committer"]["date"], j["commit"]["message"].split("\n")[0]

def fetch_db(sha):
    r = gh(f"repos/{REPO}/contents/{DB_FILE}?ref={sha}")
    if r.returncode != 0:
        sys.exit(f"download failed: {r.stderr}")
    gz = base64.b64decode(json.loads(r.stdout)["content"])
    raw = gzip.decompress(gz)
    os.makedirs(DL_DIR, exist_ok=True)
    fd, tmp = tempfile.mkstemp(suffix=".db", dir=DL_DIR); os.close(fd)
    with open(tmp, "wb") as f: f.write(raw)
    c = sqlite3.connect(tmp)
    chk = c.execute("PRAGMA integrity_check").fetchone()[0]
    if chk != "ok":
        c.close(); os.remove(tmp); sys.exit(f"INTEGRITY FAIL on {sha}: {chk}")
    counts = {}
    for t in KEY_TABLES:
        try: counts[t] = c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        except Exception: counts[t] = "n/a"
    c.close()
    out = os.path.join(DL_DIR, f"{sha[:10]}.db")
    os.replace(tmp, out)
    return out, counts

def main():
    if len(sys.argv) < 2: sys.exit(__doc__)
    cmd = sys.argv[1]
    if cmd == "list":
        r = gh(f"repos/{REPO}/commits?per_page=20")
        for j in json.loads(r.stdout):
            print(j["sha"][:10], j["commit"]["committer"]["date"], j["commit"]["message"].split("\n")[0])
    elif cmd == "show":
        sha, dt, msg = resolve(sys.argv[2])
        out, counts = fetch_db(sha)
        print(f"version {sha[:10]} ({dt}) {msg}\nsaved: {out}\nrows:", json.dumps(counts))
    elif cmd == "restore":
        if "--confirm" not in sys.argv:
            sys.exit("BOSS approval required: rerun with --confirm \"reason\"")
        ref = sys.argv[2]
        reason = sys.argv[sys.argv.index("--confirm") + 1] if sys.argv.index("--confirm") + 1 < len(sys.argv) else "unspecified"
        sha, dt, msg = resolve(ref)
        out, counts = fetch_db(sha)
        raw = open(out, "rb").read()
        gz = base64.b64encode(gzip.compress(raw, 6)).decode()
        r = gh(f"repos/{REPO}/contents/{DB_FILE}", "-X", "PUT", "-f", "message",
               f"RESTORE from {sha[:10]} ({dt}) reason: {reason}", "-f", "content", gz)
        if r.returncode != 0: sys.exit(f"push failed: {r.stderr}")
        print(f"RESTORED {sha[:10]} as vault head. Rows: {json.dumps(counts)}")
        print("Next app restart/deploy restores this version live. Entries after it are gone - confirm with Boss first.")
    else:
        sys.exit(__doc__)

if __name__ == "__main__":
    main()
