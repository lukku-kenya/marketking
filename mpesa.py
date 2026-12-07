"""Safaricom Daraja STK Push + callback handler (stdlib only).
Daraja callbacks are NOT signed, so we (1) hide the callback behind a secret URL segment,
(2) only accept callbacks for CheckoutRequestIDs we created, (3) check the paid amount matches."""
import os, base64, json, time, urllib.request, urllib.error
import database as db

def _cfg(k, d=""): return os.getenv(k, d)

def base():
    return "https://api.safaricom.co.ke" if _cfg("MPESA_ENV", "sandbox") == "production" else "https://sandbox.safaricom.co.ke"

def configured():
    return all(_cfg(k) for k in ("MPESA_CONSUMER_KEY", "MPESA_CONSUMER_SECRET", "MPESA_SHORTCODE", "MPESA_PASSKEY", "MPESA_CALLBACK_SECRET"))

def normalize_phone(p):
    p = "".join(ch for ch in p if ch.isdigit())
    if p.startswith("0") and len(p) == 10: p = "254" + p[1:]
    elif p.startswith("7") or p.startswith("1"): p = "254" + p if len(p) == 9 else p
    if not (p.startswith("254") and len(p) == 12): raise ValueError("Use a Kenyan number like 0712345678")
    return p

_tok = {"v": None, "exp": 0}
def _token():
    if _tok["v"] and _tok["exp"] > time.time() + 30: return _tok["v"]
    cred = base64.b64encode(f'{_cfg("MPESA_CONSUMER_KEY")}:{_cfg("MPESA_CONSUMER_SECRET")}'.encode()).decode()
    req = urllib.request.Request(base() + "/oauth/v1/generate?grant_type=client_credentials", headers={"Authorization": "Basic " + cred})
    d = json.load(urllib.request.urlopen(req, timeout=15))
    _tok.update(v=d["access_token"], exp=time.time() + int(d.get("expires_in", 3000)))
    return _tok["v"]

def stk_push(phone, amount, reference, desc):
    ts = time.strftime("%Y%m%d%H%M%S")
    sc = _cfg("MPESA_SHORTCODE")
    pw = base64.b64encode(f'{sc}{_cfg("MPESA_PASSKEY")}{ts}'.encode()).decode()
    cb = f'{_cfg("PUBLIC_URL").rstrip("/")}/api/mpesa/callback/{_cfg("MPESA_CALLBACK_SECRET")}'
    body = {"BusinessShortCode": sc, "Password": pw, "Timestamp": ts,
            "TransactionType": _cfg("MPESA_TXN_TYPE", "CustomerPayBillOnline"), "Amount": int(amount),
            "PartyA": phone, "PartyB": sc, "PhoneNumber": phone, "CallBackURL": cb,
            "AccountReference": reference[:12], "TransactionDesc": desc[:20]}
    req = urllib.request.Request(base() + "/mpesa/stkpush/v1/processrequest", data=json.dumps(body).encode(),
        headers={"Authorization": "Bearer " + _token(), "Content-Type": "application/json"})
    try:
        return json.load(urllib.request.urlopen(req, timeout=20))
    except urllib.error.HTTPError as e:
        raise RuntimeError("M-Pesa rejected the request: " + e.read().decode()[:200])

def handle_callback(payload):
    cb = (payload.get("Body") or {}).get("stkCallback") or {}
    cid = cb.get("CheckoutRequestID")
    tx = db.tx_by_checkout(cid) if cid else None
    if not tx or tx["status"] != "pending": return            # unknown or already processed (idempotent)
    if int(cb.get("ResultCode", 1)) != 0:
        db.update_tx(cid, "failed", desc=str(cb.get("ResultDesc", ""))[:200]); return
    items = {i.get("Name"): i.get("Value") for i in (cb.get("CallbackMetadata") or {}).get("Item", [])}
    if int(float(items.get("Amount", 0))) != tx["amount"]:
        db.update_tx(cid, "amount_mismatch", desc="paid %s expected %s" % (items.get("Amount"), tx["amount"])); return
    db.update_tx(cid, "paid", receipt=str(items.get("MpesaReceiptNumber", "")), desc="ok")
    db.activate_tier(tx["user_id"], tx["tier_id"], tx["billing"])
