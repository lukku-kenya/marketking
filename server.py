"""Marketking backend. Run: uvicorn server:app --host 0.0.0.0 --port 8111"""
import os, io, csv, time, json, secrets, urllib.request
from pathlib import Path
from urllib.parse import urlparse, urlencode, parse_qsl, urlunparse
from fastapi import FastAPI, HTTPException, Request, Header, Query
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, EmailStr, Field
import database as db, mpesa, ai_engine, sms

try:  # optional .env loader (no extra dependency)
    for line in (Path(__file__).parent / ".env").read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1); os.environ.setdefault(k.strip(), v.split("#")[0].strip())
except FileNotFoundError:
    pass
db.DB_PATH = os.getenv("DB_PATH", "marketking.db")

SITE = Path(__file__).parent / "site"
PUBLIC_URL = os.getenv("PUBLIC_URL", "http://localhost:8111").rstrip("/")
ADMIN_TOKEN = os.getenv("ADMIN_TOKEN") or secrets.token_urlsafe(16)
if not os.getenv("ADMIN_TOKEN"): print(f"\n  ADMIN_TOKEN not set. Temporary token: {ADMIN_TOKEN}\n")
db.init()
app = FastAPI(title="Marketking", docs_url=None, redoc_url=None)

app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in os.getenv("CORS_ORIGINS", "https://marketking.co.ke,https://www.marketking.co.ke").split(",") if o.strip()],
                   allow_methods=["GET", "POST"], allow_headers=["Content-Type", "X-Key"], allow_credentials=False)

@app.middleware("http")
async def headers(request: Request, call_next):
    r = await call_next(request)
    r.headers["X-Content-Type-Options"] = "nosniff"; r.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    if request.url.path == "/sw.js": r.headers["Cache-Control"] = "no-cache"
    return r

# ---------- helpers ----------
_hits: dict = {}
def rate_limit(key, n, window):
    now = time.time(); h = [t for t in _hits.get(key, []) if now - t < window]
    if len(h) >= n: raise HTTPException(429, "Too many requests. Try again later.")
    h.append(now); _hits[key] = h

def ip_of(r: Request): return r.client.host if r.client else "?"

def who(request, key):
    user = db.user_by_key(key) if key else None
    return dict(user=user, tier=db.effective_tier(user), ident=f"u{user['id']}" if user else f"ip:{ip_of(request)}")

def need_user(w):
    if not w["user"]: raise HTTPException(401, "Create a free account first.")
    return w["user"]

def admin(token):
    if not token or not secrets.compare_digest(token, ADMIN_TOKEN): raise HTTPException(401, "Bad token")

# ---------- leads & events ----------
class Brief(BaseModel):
    name: str = Field(min_length=1, max_length=120); email: EmailStr
    company: str = Field(min_length=1, max_length=160); service: str = Field(default="", max_length=120)
    scope: str = Field(min_length=3, max_length=4000); website: str = ""   # honeypot

@app.post("/api/brief")
def brief(b: Brief, request: Request):
    if b.website: return {"ok": True}
    rate_limit("brief:" + ip_of(request), 5, 600)
    with db.conn() as c:
        c.execute("INSERT INTO leads(created,name,email,company,service,scope,ip) VALUES(?,?,?,?,?,?,?)",
                  (int(time.time()), b.name, b.email, b.company, b.service, b.scope, ip_of(request)))
    topic = os.getenv("NTFY_TOPIC")
    if topic:
        try: urllib.request.urlopen(urllib.request.Request(f"https://ntfy.sh/{topic}", data=f"{b.name} ({b.company})\n{b.scope[:200]}".encode(), headers={"Title": "New Marketking brief"}), timeout=5)
        except Exception as e: print("ntfy failed:", e)
    return {"ok": True}

class Event(BaseModel):
    kind: str = Field(max_length=40); detail: dict = {}

@app.post("/api/event")
def event(e: Event, request: Request):
    rate_limit("ev:" + ip_of(request), 120, 60)
    with db.conn() as c: c.execute("INSERT INTO events(created,kind,detail) VALUES(?,?,?)", (int(time.time()), e.kind, json.dumps(e.detail)[:1000]))
    return {"ok": True}

# ---------- accounts & tiers ----------
class Signup(BaseModel):
    name: str = Field(min_length=1, max_length=80); phone: str

@app.get("/api/tiers")
def tiers(): return db.tiers()

@app.post("/api/auth/signup")
def signup(s: Signup, request: Request):
    rate_limit("signup:" + ip_of(request), 5, 3600)
    try: phone = mpesa.normalize_phone(s.phone)
    except ValueError as e: raise HTTPException(400, str(e))
    if db.user_by_phone(phone): raise HTTPException(409, "This number already has an account. Use the key you saved, or contact us to recover it.")
    return {"key": db.create_user(phone, s.name.strip())}

@app.get("/api/agents")
def agents(request: Request, x_key: str | None = Header(None)):
    u = who(request, x_key)["user"]; have = db.unlocked(u["id"]) if u else []
    return {"credits": db.credits(u["id"]) if u else 0, "signed_in": bool(u),
            "agents": [{"id": k, "name": v[0], "cost": v[1], "about": v[2], "unlocked": k in have} for k, v in db.AGENTS.items()]}

@app.post("/api/agents/{agent}/unlock")
def agent_unlock(agent: str, request: Request, x_key: str | None = Header(None)):
    u = need_user(who(request, x_key)); ok, msg = db.unlock_agent(u["id"], agent)
    if not ok: raise HTTPException(402, msg)
    return {"ok": True, "message": msg, "credits": db.credits(u["id"])}

class GrantIn(BaseModel): phone: str; amount: int = Field(ge=1, le=100000); note: str = Field(default="service purchase", max_length=120)

@app.post("/api/admin/credits")      # you grant credits when a customer buys a service. No self-serve top-up exists.
def admin_credits(g: GrantIn, x_token: str | None = Header(None)):
    admin(x_token); u = db.user_by_phone(_phone_or_400(g.phone))
    if not u: raise HTTPException(404, "No account with that number")
    db.grant_credits(u["id"], g.amount, g.note); return {"ok": True, "credits": db.credits(u["id"])}

@app.get("/api/me/export.zip")
def my_export(request: Request, x_key: str | None = Header(None)):
    u = need_user(who(request, x_key))
    return Response(db.export_user_zip(u["id"]), media_type="application/zip", headers={"Content-Disposition": "attachment; filename=my-marketking-data.zip"})

class PhoneIn(BaseModel): phone: str
class VerifyIn(BaseModel): phone: str; code: str = Field(min_length=6, max_length=6)
_GENERIC = {"ok": True, "message": "If that number has an account, we have sent an SMS."}   # same answer either way: no account probing

def _phone_or_400(p):
    try: return mpesa.normalize_phone(p)
    except ValueError as e: raise HTTPException(400, str(e))

@app.post("/api/auth/recover")      # forgot key: text a 6-digit code
def recover(b: PhoneIn, request: Request):
    phone = _phone_or_400(b.phone); rate_limit("rec-ip:" + ip_of(request), 8, 3600); rate_limit("rec:" + phone, 3, 3600)
    if db.user_by_phone(phone): sms.send(phone, f"Marketking: your code is {db.otp_create(phone)}. Valid 10 minutes. Never share it.")
    return _GENERIC

@app.post("/api/auth/verify")       # code is right -> issue a NEW key (the old one stops working)
def verify(b: VerifyIn, request: Request):
    phone = _phone_or_400(b.phone); rate_limit("ver-ip:" + ip_of(request), 30, 3600)
    u = db.user_by_phone(phone)
    if not u or not db.otp_check(phone, b.code): raise HTTPException(400, "Wrong or expired code.")
    return {"key": db.rotate_key(u["id"])}

@app.post("/api/export/request")    # forgot key and just want their data: text a single-use download link
def export_request(b: PhoneIn, request: Request):
    phone = _phone_or_400(b.phone); rate_limit("exp-ip:" + ip_of(request), 8, 3600); rate_limit("exp:" + phone, 3, 3600)
    u = db.user_by_phone(phone)
    if u: sms.send(phone, f"Marketking: download your data (CSV, one use, 30 min): {PUBLIC_URL}/api/export/dl/{db.export_token_create(u['id'])}")
    return _GENERIC

@app.get("/api/export/dl/{token}")
def export_dl(token: str):
    uid = db.export_token_use(token)
    if not uid: raise HTTPException(404, "This link has expired or was already used. Request a new one.")
    return Response(db.export_user_zip(uid), media_type="application/zip", headers={"Content-Disposition": "attachment; filename=my-marketking-data.zip", "Cache-Control": "no-store"})

@app.get("/api/me")
def me(request: Request, x_key: str | None = Header(None)):
    w = who(request, x_key); u = w["user"]
    return {"signed_in": bool(u), "name": u["name"] if u else None, "tier": w["tier"]["id"], "tier_name": w["tier"]["name"],
            "expires": u["tier_expires"] if u and w["tier"]["id"] not in ("free", "basic") else None, "trial_days_left": db.trial_days_left(u), "credits": db.credits(u["id"]) if u else 0, "unlocked": db.unlocked(u["id"]) if u else [],
            "ai_left": max(w["tier"]["ai_runs_day"] - db.used_today(w["ident"], "ai"), 0)}

# ---------- AI tools (quota by tier) ----------
AGENT_DAILY = 40   # fair-use cap per unlocked user per day

def agent_gate(w, agent):
    u = w["user"]
    if not u: raise HTTPException(401, "Create a free account to get 250 credits.")
    if agent not in db.unlocked(u["id"]):
        name, cost, _ = db.AGENTS[agent]
        raise HTTPException(403, {"code": "locked", "agent": agent, "message": f"Unlock {name} with {cost} of your free credits first."})
    if not db.use(w["ident"], "ai", AGENT_DAILY): raise HTTPException(429, f"Fair-use limit of {AGENT_DAILY} runs a day reached. Try again tomorrow.")

class DriverIn(BaseModel):
    capital: int = Field(ge=1000, le=100_000_000); business: str = Field(max_length=20); goal: str = Field(default="profit", max_length=10)

@app.post("/api/ai/driver")
def driver(d: DriverIn, request: Request, x_key: str | None = Header(None)):
    w = who(request, x_key); agent_gate(w, "jikuze"); return ai_engine.business_driver(d.capital, d.business, d.goal)

class HooksIn(BaseModel):
    product: str = Field(min_length=1, max_length=80); audience: str = Field(min_length=1, max_length=60)
    lang: str = Field(default="sheng", max_length=6); n: int = Field(default=4, ge=1, le=6)

@app.post("/api/ai/hooks")
def hooks(h: HooksIn, request: Request, x_key: str | None = Header(None)):
    w = who(request, x_key); agent_gate(w, "hooks"); return ai_engine.sheng_hooks(h.product, h.audience, h.lang, h.n)

class MarginIn(BaseModel):
    price: float = Field(gt=0, le=1e8); cost: float = Field(ge=0, le=1e8); delivery: float = Field(default=0, ge=0, le=1e7)
    fee_pct: float = Field(default=0.5, ge=0, le=20); fee_fixed: float = Field(default=0, ge=0, le=1e5)

@app.post("/api/ai/margin")   # free and unlimited: it is a lead magnet
def margin(m: MarginIn): return ai_engine.margin(m.price, m.cost, m.delivery, m.fee_pct, m.fee_fixed)

# ---------- QR / tracked links ----------
class QRIn(BaseModel):
    target: str = Field(max_length=1500); label: str = Field(default="", max_length=80)
    utm_source: str = Field(default="", max_length=60); utm_medium: str = Field(default="", max_length=60); utm_campaign: str = Field(default="", max_length=60)

@app.post("/api/qr")
def qr_create(q: QRIn, request: Request, x_key: str | None = Header(None)):
    w = who(request, x_key); u = need_user(w)
    p = urlparse(q.target.strip())
    if p.scheme not in ("http", "https") or not p.netloc: raise HTTPException(400, "Link must start with http:// or https://")
    with db.conn() as c:
        if c.execute("SELECT COUNT(*) FROM links WHERE user_id=?", (u["id"],)).fetchone()[0] >= w["tier"]["qr_links"]:
            raise HTTPException(402, f"Link limit ({w['tier']['qr_links']}) reached on the {w['tier']['name']} plan. Upgrade for more.")
        params = dict(parse_qsl(p.query))
        for k in ("utm_source", "utm_medium", "utm_campaign"):
            if getattr(q, k): params[k] = getattr(q, k)
        target = urlunparse(p._replace(query=urlencode(params)))
        code = secrets.token_urlsafe(5).replace("_", "x").replace("-", "y")
        c.execute("INSERT INTO links VALUES(?,?,?,?,?)", (code, u["id"], target, q.label, int(time.time())))
    return {"code": code, "short": f"{PUBLIC_URL}/q/{code}", "svg": f"/api/qr/{code}.svg", "target": target}

@app.get("/api/qr")
def qr_list(request: Request, x_key: str | None = Header(None)):
    u = need_user(who(request, x_key))
    with db.conn() as c:
        rows = c.execute("""SELECT l.code,l.label,l.target,l.created,(SELECT COUNT(*) FROM qr_clicks k WHERE k.code=l.code) clicks
                            FROM links l WHERE user_id=? ORDER BY l.created DESC""", (u["id"],)).fetchall()
    return [dict(r, short=f"{PUBLIC_URL}/q/{r['code']}") for r in rows]

@app.get("/api/qr/{code}.svg")
def qr_svg(code: str):
    import segno
    with db.conn() as c:
        if not c.execute("SELECT 1 FROM links WHERE code=?", (code,)).fetchone(): raise HTTPException(404)
    buf = io.BytesIO(); segno.make(f"{PUBLIC_URL}/q/{code}", error="m").save(buf, kind="svg", scale=10, border=2, dark="#0f172a")
    return Response(buf.getvalue(), media_type="image/svg+xml", headers={"Cache-Control": "public, max-age=86400"})

@app.get("/q/{code}")
def qr_go(code: str, request: Request):
    with db.conn() as c:
        r = c.execute("SELECT target FROM links WHERE code=?", (code,)).fetchone()
        if not r: raise HTTPException(404, "Unknown link")
        c.execute("INSERT INTO qr_clicks(code,ts,ua,ref) VALUES(?,?,?,?)", (code, int(time.time()), request.headers.get("user-agent", "")[:200], request.headers.get("referer", "")[:200]))
    return RedirectResponse(r["target"], status_code=302)

# ---------- checkout (M-Pesa STK Push) ----------
class CheckoutIn(BaseModel):
    tier: str; billing: str = "month"; phone: str

@app.post("/api/checkout")
def checkout(b: CheckoutIn, request: Request, x_key: str | None = Header(None)):
    if os.getenv("PAID_PLANS", "off") != "on": raise HTTPException(503, "Paid plans are coming soon. Everything is free for your first month.")
    w = who(request, x_key); u = need_user(w); rate_limit("co:" + str(u["id"]), 5, 600)
    t = db.tier(b.tier)
    if not t or t["id"] == "free" or b.billing not in ("month", "year"): raise HTTPException(400, "Invalid plan")
    amount = t["price_year"] if b.billing == "year" else t["price_month"]
    if not mpesa.configured(): raise HTTPException(503, "Payments are not switched on yet. Please WhatsApp us to upgrade.")
    try:
        phone = mpesa.normalize_phone(b.phone)
        r = mpesa.stk_push(phone, amount, f"MK{u['id']}", f"Marketking {t['name']}"[:20])
    except ValueError as e: raise HTTPException(400, str(e))
    except Exception as e: raise HTTPException(502, str(e))
    if str(r.get("ResponseCode")) != "0": raise HTTPException(502, r.get("errorMessage") or r.get("ResponseDescription", "M-Pesa error"))
    db.add_tx(u["id"], t["id"], b.billing, phone, amount, r["MerchantRequestID"], r["CheckoutRequestID"])
    return {"checkout_id": r["CheckoutRequestID"], "amount": amount, "message": "Check your phone and enter your M-Pesa PIN."}

@app.get("/api/checkout/{cid}")
def checkout_status(cid: str, request: Request, x_key: str | None = Header(None)):
    u = need_user(who(request, x_key)); tx = db.tx_by_checkout(cid)
    if not tx or tx["user_id"] != u["id"]: raise HTTPException(404)
    return {"status": tx["status"], "receipt": tx["receipt"], "detail": tx["result_desc"]}

@app.post("/api/mpesa/callback/{secret}")
async def mpesa_cb(secret: str, request: Request):
    if not secrets.compare_digest(secret, os.getenv("MPESA_CALLBACK_SECRET", "\0")): raise HTTPException(404)
    try: mpesa.handle_callback(await request.json())
    except Exception as e: print("callback error:", e)
    return {"ResultCode": 0, "ResultDesc": "Accepted"}

# ---------- admin ----------
@app.get("/api/admin/leads")
def a_leads(x_token: str | None = Header(None)):
    admin(x_token)
    with db.conn() as c: return [dict(r) for r in c.execute("SELECT * FROM leads ORDER BY id DESC")]

@app.post("/api/admin/leads/{lid}/status")
def a_status(lid: int, status: str, x_token: str | None = Header(None)):
    admin(x_token)
    if status not in ("new", "contacted", "pilot", "won", "lost"): raise HTTPException(400)
    with db.conn() as c: c.execute("UPDATE leads SET status=? WHERE id=?", (status, lid))
    return {"ok": True}

@app.get("/api/admin/stats")
def a_stats(x_token: str | None = Header(None)):
    admin(x_token)
    with db.conn() as c:
        q = lambda s: c.execute(s).fetchone()[0]
        return {"leads": q("SELECT COUNT(*) FROM leads"), "users": q("SELECT COUNT(*) FROM users"),
                "paid_users": q(f"SELECT COUNT(*) FROM users WHERE tier_id!='free' AND tier_expires>{int(time.time())}"),
                "revenue_kes": q("SELECT COALESCE(SUM(amount),0) FROM mpesa_tx WHERE status='paid'"),
                "qr_clicks": q("SELECT COUNT(*) FROM qr_clicks"),
                "events": {r["kind"]: r["n"] for r in c.execute("SELECT kind, COUNT(*) n FROM events GROUP BY kind")}}

@app.get("/api/admin/export.zip")
def a_export(token: str = Query(...)):
    admin(token)
    return Response(db.export_all_zip(), media_type="application/zip", headers={"Content-Disposition": "attachment; filename=marketking-all-data.zip"})

@app.get("/api/admin/leads.csv")
def a_csv(token: str = Query(...)):
    admin(token); out = io.StringIO(); w = csv.writer(out); w.writerow(["id", "date", "name", "email", "company", "service", "scope", "status"])
    with db.conn() as c:
        for r in c.execute("SELECT * FROM leads ORDER BY id DESC"):
            w.writerow([r["id"], time.strftime("%Y-%m-%d %H:%M", time.localtime(r["created"])), r["name"], r["email"], r["company"], r["service"], r["scope"], r["status"]])
    return PlainTextResponse(out.getvalue(), media_type="text/csv")

ADMIN_HTML = """<!doctype html><meta name=viewport content="width=device-width,initial-scale=1"><title>Marketking admin</title>
<style>body{font:14px system-ui;margin:20px;max-width:1000px}table{border-collapse:collapse;width:100%}td,th{border-bottom:1px solid #ddd;padding:8px;text-align:left;vertical-align:top}
.k{display:inline-block;margin:0 14px 10px 0;padding:10px 14px;background:#0f172a;color:#fff;border-radius:10px}.k b{display:block;font-size:20px}</style>
<h2>Marketking admin</h2><input id=t type=password placeholder="Admin token"> <button onclick=load()>Load</button> <a id=csv href=#>Leads CSV</a> | <a id=zip href=#>Export ALL data (ZIP of CSVs)</a>
<div id=st style="margin:14px 0"></div><table id=tb></table>
<script>
const esc=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
async function load(){const t=document.getElementById('t').value,h={'X-Token':t};
const r=await fetch('/api/admin/leads',{headers:h});if(!r.ok){alert('Bad token');return}
const d=await r.json(),s=await (await fetch('/api/admin/stats',{headers:h})).json();
document.getElementById('csv').href='/api/admin/leads.csv?token='+encodeURIComponent(t);document.getElementById('zip').href='/api/admin/export.zip?token='+encodeURIComponent(t);
document.getElementById('st').innerHTML=[['Leads',s.leads],['Users',s.users],['Paid',s.paid_users],['Revenue KES',s.revenue_kes],['QR clicks',s.qr_clicks]].map(x=>`<span class=k>${x[0]}<b>${x[1]}</b></span>`).join('');
document.getElementById('tb').innerHTML='<tr><th>Date<th>Who<th>Service<th>Scope<th>Status</tr>'+d.map(l=>`<tr><td>${new Date(l.created*1000).toLocaleString()}<td><b>${esc(l.name)}</b><br>${esc(l.company)}<br><a href="mailto:${esc(l.email)}">${esc(l.email)}</a><td>${esc(l.service)}<td>${esc(l.scope)}<td><select onchange="st(${l.id},this.value)">${['new','contacted','pilot','won','lost'].map(x=>`<option ${x==l.status?'selected':''}>${x}</option>`).join('')}</select></tr>`).join('')}
async function st(id,s){await fetch('/api/admin/leads/'+id+'/status?status='+s,{method:'POST',headers:{'X-Token':document.getElementById('t').value}})}
</script>"""

@app.get("/admin", response_class=HTMLResponse)
def admin_page(): return ADMIN_HTML

@app.get("/")
def home(): return FileResponse(SITE / "index.html")

app.mount("/", StaticFiles(directory=SITE, html=True), name="site")
