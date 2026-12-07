"""Rule-based engines. No external AI calls: deterministic, free, offline. All outputs are ESTIMATES from
the stated assumptions, not guarantees. Edit the PROFILES numbers to match what you see with real clients."""
import random

PROFILES = {  # share of capital per bucket, plus typical order value, gross margin, cost to win a customer (KES), repeat rate
 "retail":   dict(split={"stock": .50, "marketing": .15, "operations": .12, "delivery_packaging": .08, "emergency": .15}, order=1200, gm=.30, cac=150, repeat=.25),
 "food":     dict(split={"stock": .40, "marketing": .15, "operations": .20, "delivery_packaging": .10, "emergency": .15}, order=600,  gm=.45, cac=100, repeat=.40),
 "services": dict(split={"stock": .05, "marketing": .30, "operations": .30, "delivery_packaging": .05, "emergency": .30}, order=2500, gm=.60, cac=300, repeat=.20),
 "online":   dict(split={"stock": .40, "marketing": .25, "operations": .08, "delivery_packaging": .12, "emergency": .15}, order=1800, gm=.35, cac=200, repeat=.20),
 "agri":     dict(split={"stock": .45, "marketing": .08, "operations": .22, "delivery_packaging": .10, "emergency": .15}, order=3000, gm=.25, cac=250, repeat=.30),
}

def business_driver(capital, business, goal="profit"):
    p = PROFILES.get(business, PROFILES["retail"])
    split = dict(p["split"])
    if goal == "growth":   # shift 10 points from emergency into marketing
        split["emergency"] -= .10; split["marketing"] += .10
    alloc = {k: round(capital * v) for k, v in split.items()}
    mkt_month = alloc["marketing"] / 3
    ops_month = alloc["operations"] / 3
    months, cum, repeat_base = [], -0, 0.0
    for m in range(1, 4):
        new = mkt_month / p["cac"]
        repeat_base += new * p["repeat"] * (m - 1) * .5
        orders = new + repeat_base
        rev = orders * p["order"]; gp = rev * p["gm"]; net = gp - mkt_month - ops_month
        cum += net
        months.append(dict(month=m, orders=round(orders), revenue=round(rev), gross_profit=round(gp),
                           spend=round(mkt_month + ops_month), net=round(net), cumulative=round(cum)))
    return dict(allocation=alloc, shares=split, months=months,
        assumptions=dict(avg_order_kes=p["order"], gross_margin=p["gm"], cost_per_customer_kes=p["cac"], repeat_rate=p["repeat"]),
        note="Estimate from stated assumptions. Real results depend on your product, price, location and execution.",
        next_step="Run a 15-day pilot on one channel before spending the full marketing budget.")

def margin(price, cost, delivery, fee_pct, fee_fixed=0):
    fee = price * fee_pct / 100 + fee_fixed
    profit = price - cost - delivery - fee
    be_roas = round(price / profit, 2) if profit > 0 else None
    return dict(fees=round(fee), profit=round(profit), margin_pct=round(profit / price * 100, 1) if price else 0,
                max_cost_per_sale=max(round(profit), 0), breakeven_roas=be_roas, losing_money=profit <= 0)

HOOKS = {
 "sheng": ["Niaje {a}! {p} imetua. Usiachwe nyuma 🔥", "Stop scrolling, {a}. {p} ndio solution.",
           "Kuna mtu amekuambia {p} ni ghali? Tuongee numbers.", "{a}, {p} iko ground. Tuma 'NIKO' tuanze.",
           "Leo tu: {p} na delivery Nairobi. DM sasa.", "Wenye wanajua value wako na {p}. Wewe je?"],
 "sw":    ["Habari {a}! Tunayo {p} kwa bei nzuri. Wasiliana nasi leo.", "{p}: ubora unaoweza kuuamini, kwa {a} kama wewe.",
           "Je, unatafuta {p}? Tuko tayari kukuhudumia.", "Fanya biashara yako ikue na {p}. Tutumie ujumbe sasa."],
 "en":    ["{a}, meet {p}. Message us to get started.", "Tired of guessing? {p} makes it simple for {a}.",
           "{p} for {a}: fast, reliable, delivered in Nairobi.", "Ready for {p}? Reply YES and we will set you up."],
}
def sheng_hooks(product, audience, lang="sheng", n=4):
    pool = [t.format(p=product, a=audience) for t in HOOKS.get(lang, HOOKS["sheng"])]
    hooks = random.sample(pool, min(n, len(pool)))
    return dict(hooks=hooks,
        status=f"{product} sasa inapatikana 🔥 Tuma ujumbe kuagiza. Delivery Nairobi.",
        dm=f"Hi! Naona unaweza kupenda {product}. Ningependa kukuonyesha jinsi inavyosaidia {audience}. Una dakika mbili?")
