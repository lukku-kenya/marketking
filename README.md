# Marketking

Website, free business tools and backend for **marketking.co.ke** (Nairobi).

```
.
├── server.py          FastAPI app: routes, rate limits, CORS, admin, static hosting
├── database.py        SQLite: users, credits, unlocks, leads, links, scans, payments, SMS codes, exports
├── mpesa.py           Safaricom Daraja STK Push + secured callback (off until PAID_PLANS=on)
├── sms.py             Africa's Talking SMS (prints to console when not configured)
├── ai_engine.py       Rule-based growth plan, hooks and margin maths (no external AI)
├── requirements.txt
├── .env.example       copy to .env and fill in (never commit .env)
├── site/              the front end (plain HTML/CSS/JS, no build step)
│   ├── index.html, manifest.json, sw.js, intro.mp4, slide-*.jpg
│   ├── assets/        tab images, icons, partners/ (logos)
│   └── tools/         jikuze, poster, academy, qr, lens + shared tools.css / tools.js
└── live-patch/        paste-in blocks to add the new features to the existing live site
```

**GitHub Pages can only host `site/` (static). The backend (`server.py`) needs a machine that runs Python.**
Without the backend the site still works, but account, credits, QR links and the brief form fall back to email.

---

# Marketking backend

## Run it (port 8111)
1. Install Python 3.10+.
2. In this folder:
   python -m venv venv
   venv\Scripts\activate            (Mac/Linux: source venv/bin/activate)
   pip install -r requirements.txt
   copy .env.example .env           (Mac/Linux: cp .env.example .env)   then edit .env
   uvicorn server:app --host 0.0.0.0 --port 8111
3. Site: http://localhost:8111   Admin: http://localhost:8111/admin (ADMIN_TOKEN from .env)

## Files
- server.py    routes, rate limits, static hosting, admin
- database.py  SQLite tables + tier limits. Edit TIERS (prices, quotas) at the top.
- mpesa.py     Daraja STK Push + secured callback
- ai_engine.py rule-based Business Driver, Sheng hooks, margin maths (edit PROFILES to tune)
- site/        index.html, manifest.json, sw.js, assets/, tools/ (driver, academy, qr, lens)

## Turning on M-Pesa
1. Create an app at developer.safaricom.co.ke; put the keys, shortcode and passkey in .env.
2. Daraja must reach your PC, so expose it: `cloudflared tunnel --url http://localhost:8111`
   and set PUBLIC_URL in .env to the https address it prints. Restart the server.
3. Test in MPESA_ENV=sandbox first. Switch to production only after a full sandbox payment upgrades a test account.
Until configured, /api/checkout answers "Payments are not switched on yet".

## Know before going live
- Signup is phone + name with no OTP. Anyone can create an account for any number. Add SMS OTP before charging real money.
- Account keys live in the browser. If a user clears storage they lose the key (no recovery yet).
- QR short links point at PUBLIC_URL. If your PC is off, printed QR codes stop working. Use a stable domain.
- Back up marketking.db. It holds your leads, users and payments.
- The index.html still references your-logo.png and stacks-gameplay.mp4, which were not uploaded.

## Data export and account recovery (SMS)
- Signed-in users: click the account chip, then "Download my data (CSV)" for a ZIP with profile, links, link scans, payments and usage.
- Forgot their key: "Already have an account? Get back in". They enter their phone, get a 6-digit code by SMS, and receive a NEW key (the old one stops working). Or they can ask for a single-use download link by SMS (valid 30 minutes).
- You: /admin -> "Export ALL data (ZIP of CSVs)". API keys and codes are never exported.
- SMS needs an Africa's Talking account (AT_USERNAME, AT_API_KEY in .env). Without it, SMS text is printed in the terminal so you can test.
- Safeguards: generic replies (cannot probe which numbers have accounts), 3 SMS per number per hour, codes last 10 minutes with 5 tries, links are single use. Each SMS costs you money, so keep the limits.

## Credits and AI agents (current model)
- Every new account gets 250 free credits (SIGNUP_CREDITS in database.py).
- Credits unlock agents once: Jikuze Growth Agent 150 + Hook & Status Writer 100 = 250 (AGENTS in database.py). Fair-use cap 40 runs/day.
- There is NO wallet and NO top-up. When a customer buys a service you grant bonus credits yourself:
  POST /api/admin/credits  {"phone":"0712345678","amount":100,"note":"Brand Voice order"}  with header X-Token: <ADMIN_TOKEN>
- Always free, no account: 3D Poster Maker, Chuo cha Bizna, MtaaLens, margin calculator. QR links need a free account.
- Paid plans (Hustler / Growth Pro / Agency) are shown fogged as "Coming soon". Checkout is off until PAID_PLANS=on.
- Partner logos: put stacks.png, tecpac.png, jikuze.png in site/assets/partners/ (jogger.png and voxstudios.png are already there).
