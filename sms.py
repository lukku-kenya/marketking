"""SMS via Africa's Talking (https://africastalking.com). Without AT_USERNAME/AT_API_KEY set, messages are
PRINTED TO THE SERVER CONSOLE instead, so you can test recovery locally for free (use AT_USERNAME=sandbox for their simulator)."""
import os, json, urllib.parse, urllib.request

def configured(): return bool(os.getenv("AT_USERNAME") and os.getenv("AT_API_KEY"))

def send(phone, text):
    """phone like 254712345678. Returns True if accepted."""
    if not configured():
        print(f"[SMS dev -> +{phone}] {text}"); return True
    user = os.getenv("AT_USERNAME")
    base = "https://api.sandbox.africastalking.com" if user == "sandbox" else "https://api.africastalking.com"
    form = {"username": user, "to": "+" + phone, "message": text}
    if os.getenv("AT_SENDER"): form["from"] = os.getenv("AT_SENDER")
    req = urllib.request.Request(base + "/version1/messaging", data=urllib.parse.urlencode(form).encode(),
        headers={"apiKey": os.getenv("AT_API_KEY"), "Accept": "application/json", "Content-Type": "application/x-www-form-urlencoded"})
    try:
        r = json.load(urllib.request.urlopen(req, timeout=15))
        rec = r["SMSMessageData"]["Recipients"]
        return bool(rec) and rec[0].get("statusCode") in (100, 101, 102)
    except Exception as e:
        print("SMS failed:", e); return False
