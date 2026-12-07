"""SQLite layer: users, tiers, leads, links, qr_clicks, mpesa_tx, usage, events."""
import os, io, csv, zipfile, hashlib, sqlite3, time, secrets
from contextlib import contextmanager

DB_PATH = os.getenv("DB_PATH", "marketking.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS tiers(id TEXT PRIMARY KEY, name TEXT, price_month INTEGER, price_year INTEGER,
    ai_runs_day INTEGER, qr_links INTEGER, sort INTEGER);
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, phone TEXT UNIQUE, name TEXT, email TEXT,
    api_key TEXT UNIQUE, tier_id TEXT DEFAULT 'free', tier_expires INTEGER DEFAULT 0, created INTEGER);
CREATE TABLE IF NOT EXISTS leads(id INTEGER PRIMARY KEY, created INTEGER, name TEXT, email TEXT, company TEXT,
    service TEXT, scope TEXT, ip TEXT, status TEXT DEFAULT 'new');
CREATE TABLE IF NOT EXISTS links(code TEXT PRIMARY KEY, user_id INTEGER, target TEXT, label TEXT, created INTEGER);
CREATE TABLE IF NOT EXISTS qr_clicks(id INTEGER PRIMARY KEY, code TEXT, ts INTEGER, ua TEXT, ref TEXT);
CREATE INDEX IF NOT EXISTS idx_clicks_code ON qr_clicks(code);
CREATE TABLE IF NOT EXISTS mpesa_tx(id INTEGER PRIMARY KEY, user_id INTEGER, tier_id TEXT, billing TEXT, phone TEXT,
    amount INTEGER, merchant_req TEXT, checkout_req TEXT UNIQUE, status TEXT DEFAULT 'pending',
    receipt TEXT, result_desc TEXT, created INTEGER, updated INTEGER);
CREATE TABLE IF NOT EXISTS usage(ident TEXT, day TEXT, kind TEXT, n INTEGER DEFAULT 0, PRIMARY KEY(ident, day, kind));
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, created INTEGER, kind TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS unlocks(user_id INTEGER, agent TEXT, created INTEGER, PRIMARY KEY(user_id, agent));
CREATE TABLE IF NOT EXISTS credit_log(id INTEGER PRIMARY KEY, user_id INTEGER, delta INTEGER, note TEXT, created INTEGER);
CREATE TABLE IF NOT EXISTS otp(phone TEXT PRIMARY KEY, code_hash TEXT, expires INTEGER, attempts INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS export_tokens(token_hash TEXT PRIMARY KEY, user_id INTEGER, expires INTEGER, used INTEGER DEFAULT 0);
"""
# EDIT THESE: id, name, KES/month, KES/year, AI runs per day, QR/links allowed
FREE_DAYS = 30   # every new account gets ALL tools free for this long
# id, name, KES/month, KES/year, AI runs per day, links.  "free" = the free month. "basic" = after the free month ends
# (and for visitors with no account); it is hidden from the plans list. Paid plans below are COMING SOON (not sold yet).
TIERS = [("basic", "Free Basic", 0, 0, 3, 3, -1), ("free", "Free Month", 0, 0, 30, 25, 0),
         ("hustler", "Hustler (SME)", 0, 0, 100, 100, 1), ("growth", "Growth Pro", 0, 0, 300, 300, 2), ("agency", "Agency / Enterprise", 0, 0, 1000, 1000, 3)]

@contextmanager
def conn():
    c = sqlite3.connect(DB_PATH, timeout=10); c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    try:
        yield c; c.commit()
    finally:
        c.close()

SIGNUP_CREDITS = 250
# Agents unlocked with free credits. 150 + 100 = 250: exactly the signup gift. There is NO top-up and NO wallet:
# extra credits are only granted by an admin when a customer buys a service (see /api/admin/credits).
AGENTS = {"jikuze": ("Jikuze Growth Agent", 150, "Capital plan and 90-day estimate"),
          "hooks": ("Hook & Status Writer", 100, "Sheng, Swahili and English ad lines")}

def init():
    with conn() as c:
        c.executescript(SCHEMA)
        try: c.execute(f"ALTER TABLE users ADD COLUMN credits INTEGER DEFAULT {SIGNUP_CREDITS}")
        except sqlite3.OperationalError: pass   # column already exists
        for t in TIERS:
            c.execute("INSERT OR REPLACE INTO tiers VALUES(?,?,?,?,?,?,?)", t)   # code is the source of truth

def tiers():
    with conn() as c: return [dict(r) for r in c.execute("SELECT * FROM tiers WHERE id!='basic' ORDER BY sort")]

def tier(tid):
    with conn() as c:
        r = c.execute("SELECT * FROM tiers WHERE id=?", (tid,)).fetchone()
        return dict(r) if r else None

def create_user(phone, name, email=None):
    key = "mk_" + secrets.token_urlsafe(24)
    with conn() as c:
        c.execute("INSERT INTO users(phone,name,email,api_key,created) VALUES(?,?,?,?,?)",
                  (phone, name, email, key, int(time.time())))
    return key

def credits(uid):
    with conn() as c:
        r = c.execute("SELECT credits FROM users WHERE id=?", (uid,)).fetchone()
        return r["credits"] if r else 0

def unlocked(uid):
    with conn() as c: return [r["agent"] for r in c.execute("SELECT agent FROM unlocks WHERE user_id=?", (uid,))]

def unlock_agent(uid, agent):
    """Spend credits once to unlock an agent. Returns (ok, message). Atomic: no double charge, no negative balance."""
    if agent not in AGENTS: return False, "Unknown agent"
    name, cost, _ = AGENTS[agent]
    with conn() as c:
        if c.execute("SELECT 1 FROM unlocks WHERE user_id=? AND agent=?", (uid, agent)).fetchone(): return True, "Already unlocked"
        if c.execute("UPDATE users SET credits=credits-? WHERE id=? AND credits>=?", (cost, uid, cost)).rowcount != 1:
            return False, f"Not enough credits. {name} costs {cost}."
        c.execute("INSERT INTO unlocks VALUES(?,?,?)", (uid, agent, int(time.time())))
        c.execute("INSERT INTO credit_log(user_id,delta,note,created) VALUES(?,?,?,?)", (uid, -cost, "unlock " + agent, int(time.time())))
    return True, "Unlocked"

def grant_credits(uid, amount, note):
    with conn() as c:
        c.execute("UPDATE users SET credits=credits+? WHERE id=?", (amount, uid))
        c.execute("INSERT INTO credit_log(user_id,delta,note,created) VALUES(?,?,?,?)", (uid, amount, note[:120], int(time.time())))

def user_by_key(key):
    with conn() as c:
        r = c.execute("SELECT * FROM users WHERE api_key=?", (key,)).fetchone()
        return dict(r) if r else None

def user_by_phone(phone):
    with conn() as c:
        r = c.execute("SELECT * FROM users WHERE phone=?", (phone,)).fetchone()
        return dict(r) if r else None

def effective_tier(user):
    """Paid tier only while not expired; otherwise Free."""
    if user and user["tier_id"] != "free" and user["tier_expires"] > time.time():
        return tier(user["tier_id"])
    if user and user["created"] + FREE_DAYS * 86400 > time.time():
        return tier("free")                       # inside the free month: everything unlocked
    return tier("basic")

def trial_days_left(user):
    if not user: return 0
    return max(0, -(-(user["created"] + FREE_DAYS * 86400 - int(time.time())) // 86400))

def activate_tier(user_id, tier_id, billing):
    days = 365 if billing == "year" else 30
    with conn() as c:
        u = c.execute("SELECT tier_id, tier_expires FROM users WHERE id=?", (user_id,)).fetchone()
        start = max(int(time.time()), u["tier_expires"] if u and u["tier_id"] == tier_id else 0)  # renewals stack
        c.execute("UPDATE users SET tier_id=?, tier_expires=? WHERE id=?", (tier_id, start + days * 86400, user_id))

def use(ident, kind, limit):
    """Atomically count one use for today. False if the daily limit is reached."""
    day = time.strftime("%Y-%m-%d")
    with conn() as c:
        c.execute("INSERT OR IGNORE INTO usage VALUES(?,?,?,0)", (ident, day, kind))
        cur = c.execute("UPDATE usage SET n=n+1 WHERE ident=? AND day=? AND kind=? AND n<?", (ident, day, kind, limit))
        return cur.rowcount == 1

def used_today(ident, kind):
    with conn() as c:
        r = c.execute("SELECT n FROM usage WHERE ident=? AND day=? AND kind=?", (ident, time.strftime("%Y-%m-%d"), kind)).fetchone()
        return r["n"] if r else 0

def add_tx(user_id, tier_id, billing, phone, amount, merchant_req, checkout_req):
    now = int(time.time())
    with conn() as c:
        c.execute("INSERT INTO mpesa_tx(user_id,tier_id,billing,phone,amount,merchant_req,checkout_req,created,updated) VALUES(?,?,?,?,?,?,?,?,?)",
                  (user_id, tier_id, billing, phone, amount, merchant_req, checkout_req, now, now))

def tx_by_checkout(cid):
    with conn() as c:
        r = c.execute("SELECT * FROM mpesa_tx WHERE checkout_req=?", (cid,)).fetchone()
        return dict(r) if r else None

def update_tx(cid, status, receipt=None, desc=None):
    with conn() as c:
        c.execute("UPDATE mpesa_tx SET status=?, receipt=?, result_desc=?, updated=? WHERE checkout_req=?",
                  (status, receipt, desc, int(time.time()), cid))

# ---------- recovery: one-time codes, key rotation, export links ----------
def _h(s): return hashlib.sha256(s.encode()).hexdigest()

def otp_create(phone):
    code = "%06d" % secrets.randbelow(10**6)
    with conn() as c:
        c.execute("INSERT OR REPLACE INTO otp VALUES(?,?,?,0)", (phone, _h(phone + code), int(time.time()) + 600))
    return code

def otp_check(phone, code):
    """Valid for 10 minutes, max 5 tries, single use."""
    with conn() as c:
        r = c.execute("SELECT * FROM otp WHERE phone=?", (phone,)).fetchone()
        if not r or r["expires"] < time.time() or r["attempts"] >= 5: return False
        c.execute("UPDATE otp SET attempts=attempts+1 WHERE phone=?", (phone,))
        if secrets.compare_digest(r["code_hash"], _h(phone + code.strip())):
            c.execute("DELETE FROM otp WHERE phone=?", (phone,)); return True
        return False

def rotate_key(user_id):
    key = "mk_" + secrets.token_urlsafe(24)
    with conn() as c: c.execute("UPDATE users SET api_key=? WHERE id=?", (key, user_id))
    return key

def export_token_create(user_id):
    t = secrets.token_urlsafe(24)
    with conn() as c: c.execute("INSERT INTO export_tokens VALUES(?,?,?,0)", (_h(t), user_id, int(time.time()) + 1800))
    return t

def export_token_use(t):
    """Single use, 30 minutes. Returns user_id or None."""
    with conn() as c:
        cur = c.execute("UPDATE export_tokens SET used=1 WHERE token_hash=? AND used=0 AND expires>?", (_h(t), int(time.time())))
        if cur.rowcount != 1: return None
        return c.execute("SELECT user_id FROM export_tokens WHERE token_hash=?", (_h(t),)).fetchone()["user_id"]

# ---------- CSV exports (zip of several CSVs; secrets like api_key are never included) ----------
def _zip(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, rows in files.items():
            out = io.StringIO(); w = csv.writer(out)
            if rows:
                cols = list(rows[0].keys()); w.writerow(cols)
                for r in rows: w.writerow([("'" + str(v) if isinstance(v, str) and v[:1] in "=+-@" else v) for v in r.values()])  # block CSV formula injection
            z.writestr(name + ".csv", out.getvalue())
    return buf.getvalue()

def export_user_zip(uid):
    with conn() as c:
        q = lambda sql, *a: [dict(r) for r in c.execute(sql, a)]
        return _zip({
         "profile": q("SELECT id,name,phone,email,tier_id,datetime(NULLIF(tier_expires,0),'unixepoch') plan_expires,datetime(created,'unixepoch') created FROM users WHERE id=?", uid),
         "links": q("SELECT code,label,target,datetime(created,'unixepoch') created FROM links WHERE user_id=?", uid),
         "link_scans": q("SELECT k.code,datetime(k.ts,'unixepoch') time,k.ref FROM qr_clicks k JOIN links l ON l.code=k.code WHERE l.user_id=?", uid),
         "payments": q("SELECT tier_id,billing,amount,status,receipt,datetime(created,'unixepoch') created FROM mpesa_tx WHERE user_id=?", uid),
         "usage": q("SELECT day,kind,n FROM usage WHERE ident=?", f"u{uid}")})

def export_all_zip():
    with conn() as c:
        q = lambda sql: [dict(r) for r in c.execute(sql)]
        return _zip({
         "users": q("SELECT id,name,phone,email,tier_id,datetime(NULLIF(tier_expires,0),'unixepoch') plan_expires,datetime(created,'unixepoch') created FROM users"),
         "leads": q("SELECT id,datetime(created,'unixepoch') created,name,email,company,service,scope,status FROM leads"),
         "links": q("SELECT code,user_id,label,target,datetime(created,'unixepoch') created FROM links"),
         "link_scans": q("SELECT code,datetime(ts,'unixepoch') time,ref FROM qr_clicks"),
         "payments": q("SELECT id,user_id,tier_id,billing,phone,amount,status,receipt,datetime(created,'unixepoch') created FROM mpesa_tx"),
         "events": q("SELECT datetime(created,'unixepoch') created,kind,detail FROM events"),
         "tiers": q("SELECT * FROM tiers")})
