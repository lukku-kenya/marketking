# Putting the new features on marketking.co.ke (without replacing your live site)

Your live site stays on its normal hosting. The backend and tools run on your PC at **https://app.marketking.co.ke**.

## A. Backend on https://app.marketking.co.ke
1. In `.env` set PUBLIC_URL=https://app.marketking.co.ke and CORS_ORIGINS=https://marketking.co.ke,https://www.marketking.co.ke
2. uvicorn server:app --host 127.0.0.1 --port 8111
3. Cloudflare Tunnel:  cloudflared tunnel login / create marketking / route dns marketking app.marketking.co.ke / run --url http://localhost:8111 marketking
   WARNING: your domain's DNS must be on Cloudflare. Before changing nameservers, copy EVERY existing record (especially MX/TXT for your email) or email stops.

## B. Upload partner logos to your host
Create the folder /img/partners/ on marketking.co.ke and upload everything in `site/assets/partners/` (jogger.png, voxstudios.png).
Add your own files named stacks.png, tecpac.png, jikuze.png. Until a file exists, that partner shows as a text name.

## C. Edit the live index.html (back it up first)
1. `1-paste-before-head-close.html` -> just before `</head>`
2. `2a-paste-right-after-hero-section.html` -> right after the first `</section>` (the hero): partner carousel
3. `2b-paste-before-onboard-section.html` -> just before `<section id="onboard"`: free tools and AI agents, plans, voice, pilot, margin calculator
4. `4-REPLACE-old-form-handler.js` -> replaces the old email-only form code
5. `3-paste-before-body-close.html` -> just before `</body>`: live motion, carousel, voice demo, confetti
6. `5-add-voice-service-tab.txt` -> adds the 7th service tab

Assumes your live page uses the same class names as the uploaded file. If a section looks unstyled, send me the live index.html.

## D. Decide
- The "50% OFF BLACK FRIDAY" banner is still live. Remove or change it.
- Update /privacy for phone numbers, SMS codes, credits, and QR scan data.
- Tools only work while your PC and tunnel are up. The main site and email fallback keep working.
