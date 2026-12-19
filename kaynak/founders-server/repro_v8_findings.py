"""Re-run the audit's reproduction scenarios against a server folder (V8 or V8.1) and print what happens.
Usage: python3 repro_v8_findings.py <server_dir>   (local simulation only, no network)"""
import csv, io, json, os, sys, tempfile

sys.path.insert(0, os.path.abspath(sys.argv[1]))
import founders as F  # noqa: E402
import rewards as R   # noqa: E402

V81 = hasattr(F.Founders, "card_batch_generate")
T0 = 1_800_000_000
CFG = {"min_subtotal": 100.0, "provisional_days": None, "cards_require_final": False, "card_with_first_order": True}


class Clock:
    t = T0
    def __call__(self):
        return self.t


def phone(n):
    return "+1415555%04d" % n


def order(oid, cid, amount, **kw):
    o = {"id": oid, "customer": {"id": cid}, "line_items": [{"price": "%.2f" % amount, "quantity": 1}], "financial_status": "paid"}
    o.update(kw)
    return o


def world():
    clock = Clock()
    f = F.Founders(os.path.join(tempfile.mkdtemp(), "r.db"), clock=clock, config=CFG)
    r = R.Rewards(f)
    numbers = {}
    if V81:
        b = f.card_batch_generate("staff:owner")
        out = f.print_export(b["batch_id"], "staff:owner", owner_approved=True)
        numbers = {row["serial"]: row["activation_number"].replace(" ", "") for row in csv.DictReader(io.StringIO(out["csv"]))}
        f.print_confirm(b["batch_id"], "staff:owner")
        r.set_setting("physical_min_order", 25, "staff:owner")
    return clock, f, r, numbers


def member(f, numbers, cid, activate=True, amount=120.0):
    f.phone_verified(cid, phone(cid))
    res = f.order_paid(order(1000 + cid, cid, amount))
    if activate and res and res.get("card"):
        serial = res["card"]["serial"]
        number = numbers.get(serial) or {j["serial"]: j.get("activation_number") for j in f.print_jobs()}[serial]
        f.card_advance(serial, "packed")
        f.card_advance(serial, "shipped", carrier="USPS", tracking_number="T")
        f.activation_start(cid, number, phone(cid))
        f.activation_confirm(cid, number, phone(cid), True)


def campaign(r, clock, tier, kind="percent_off", title=None, **kw):
    month = r.month() if V81 else R.month_of(clock())
    extra = {}
    if V81 and kind == "percent_off":
        extra = {"max_discount_usd": 20.0, "min_cart_usd": 40.0, "budget": 1000.0}
    if V81 and kind in R.PHYSICAL:
        extra = {"budget": 1000.0}
    extra.update(kw)
    if kind == "percent_off":
        extra.setdefault("value", 10)
    if kind in R.PHYSICAL:
        extra.setdefault("items", [{"sku": "GIFT-TRAY", "name": "Tray", "unit_cost": 3.2, "stock": 5}])
    extra.setdefault("stock", 100)
    kid = r.campaign_create(month, tier, kind, title or tier + kind, "staff:2", **extra)
    r.campaign_approve(kid, "staff:owner")
    r.monthly_rollover()
    return kid


def attempt(fn):
    try:
        return fn()
    except F.Rejected as e:
        return "refused:" + e.code


def p01():
    clock, f, r, n = world()
    member(f, n, 1)
    r.claim(1, campaign(r, clock, "elite", "physical_gift"))
    clock.t = (R.next_month_start(clock(), r.tz) if V81 else R.next_month_start(clock())) + 60
    f.order_paid(order(5001, 1, 1.0))
    return {"gift_attached_to_1_dollar_order_next_month": r.on_order_paid(order(5001, 1, 1.0))["attached"]}


def p02():
    clock, f, r, n = world()
    member(f, n, 1)
    clock.t = T0 + 45 * F.DAY          # 2027-03-01: the first order has left the 30-day window
    kids = {t: campaign(r, clock, t, title="M " + t) for t in R.TIERS}
    got = [attempt(lambda: r.claim(1, kids["member"]))]
    f.order_paid(order(5001, 1, 60.0))
    got.append(attempt(lambda: r.claim(1, kids["gold"])))
    f.order_paid(order(5002, 1, 60.0))
    got.append(attempt(lambda: r.claim(1, kids["elite"])))
    return {"rewards_in_one_month": sum(isinstance(g, dict) for g in got), "results": [g if isinstance(g, str) else "claimed" for g in got]}


def p03():
    clock, f, r, n = world()
    member(f, n, 1)
    kid = campaign(r, clock, "elite")
    r.claim(1, kid)
    r.campaign_cancel(kid, "staff:owner")
    db = f._connect()
    k = db.execute("SELECT COUNT(*) FROM outbox WHERE action='discount_code_deactivate'").fetchone()[0]
    db.close()
    return {"codes_deactivated_on_cancel": k}


def p04():
    clock, f, r, n = world()
    member(f, n, 1)
    kid = r.campaign_create(r.month() if V81 else R.month_of(clock()), "elite", "percent_off", "Loose", "staff:2", value=10, budget=0.01)
    a = attempt(lambda: r.campaign_approve(kid, "staff:owner"))
    if a == "approved":
        r.monthly_rollover()
        c = attempt(lambda: r.claim(1, kid))
        return {"approved_with_0.01_budget": True, "claim": "issued" if isinstance(c, dict) else c}
    return {"approved_with_0.01_budget": False, "approval": a}


def p05():
    clock, f, r, n = world()
    member(f, n, 1, activate=False)
    c = attempt(lambda: r.claim(1, campaign(r, clock, "elite")))
    return {"claim_without_activated_card": "issued" if isinstance(c, dict) else c}


def p06():
    clock, f, r, n = world()
    db = f._connect()
    cards = db.execute("SELECT COUNT(*) FROM cards WHERE customer_id IS NULL").fetchone()[0]
    db.close()
    return {"printable_cards_before_any_member": cards}


print(json.dumps({"version": "V8.1" if V81 else "V8", "P0-1": p01(), "P0-2": p02(), "P0-3": p03(), "P0-4": p04(),
                  "P0-5": p05(), "P0-6": p06()}, indent=1))
