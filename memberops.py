"""V8.7 Member Club + Monthly Ritual Drops operations view on synthetic data (development only).

Builds a throw-away Club database with made-up members and runs real engine calls (club.py) through the cases the
owner asked to see: pending (30 days after payment), available, reversed by refund/cancel, redeemed (spent),
lifetime, and the same event delivered several times. Drops entitlement uses drops.Drops.level_for with the DRAFT
thresholds; the program stays OFF and nothing is promised to a customer before the reward is set.
No real customer, no Shopify call, no stock movement.
"""
import os
import tempfile
from datetime import datetime
from zoneinfo import ZoneInfo

import club as C
import drops as D

LA = ZoneInfo("America/Los_Angeles")


def _ts(y, m, d, h=12):
    return int(datetime(y, m, d, h, tzinfo=LA).timestamp())


def _order(oid, cid, amount, when, **kw):
    o = {"id": oid, "customer": {"id": cid}, "financial_status": "paid", "currency": "USD", "processed_at": when,
         "line_items": [{"price": amount, "quantity": 1, "gift_card": False}], "total_tax": "0.00",
         "total_shipping_price_set": {"shop_money": {"amount": "0.00"}}}
    o.update(kw)
    return o


SCENARIOS = [
    # member, label, tier, steps
    ("M-1001", "Paid $120 on 1 Nov: hold over, points available", "member",
     [("paid", 9001, "120.00", "2026-11-01T10:00:00-07:00")]),
    ("M-1002", "Paid $85.40 on 10 Dec: still in the 30-day hold", "member",
     [("paid", 9002, "85.40", "2026-12-10T10:00:00-08:00")]),
    ("M-1003", "Paid $150, then $50 refunded", "member",
     [("paid", 9003, "150.00", "2026-11-05T10:00:00-08:00"), ("refund", 9003, "50.00", "r-9003")]),
    ("M-1004", "Paid $60, then the order was cancelled", "member",
     [("paid", 9004, "60.00", "2026-12-01T10:00:00-08:00"), ("cancel", 9004)]),
    ("M-1005", "Same $210 webhook delivered 3 times", "elite",
     [("paid", 9005, "210.00", "2026-11-02T10:00:00-08:00", "dup-1")] * 3),
    ("M-1006", "Two December orders, $102 + $205", "elite",
     [("paid", 9006, "102.00", "2026-12-02T10:00:00-08:00"), ("paid", 9007, "205.00", "2026-12-05T10:00:00-08:00")]),
]


def build(now=None, workdir=None):
    now = now or _ts(2026, 12, 18)
    workdir = workdir or tempfile.mkdtemp(prefix="ardora-memberops-")
    club = C.Club(os.path.join(workdir, "club-demo.db"), clock=lambda: now, env="development")
    rows = []
    for cid, label, tier, steps in SCENARIOS:
        for s in steps:
            if s[0] == "paid":
                club.order_paid(_order(s[1], cid, s[2], s[3]), s[4] if len(s) > 4 else None)
            elif s[0] == "refund":
                club.refund_created({"id": s[3], "order_id": s[1],
                                     "refund_line_items": [{"subtotal": s[2], "line_item": {"gift_card": False}}]})
            elif s[0] == "cancel":
                club.order_cancelled({"id": s[1], "customer": {"id": cid}, "cancelled_at": "2026-12-03T10:00:00-08:00"})
        b = club.balances(cid)
        hist = club.history(cid)
        reversed_pts = -sum(h["points"] for h in hist if h["kind"] in ("adjust", "reverse") and h["points"] < 0)
        club.sync_badges(cid)
        dec = sum(o["net_usd"] for o in _orders(club, cid) if o["month"] == "2026-12")
        level = D.Drops.level_for(dec, tier, D.DEFAULTS)
        rows.append({
            "member": cid, "case": label, "tier_example": tier, "pending": b["pending"], "available": b["available"],
            "reversed": reversed_pts, "redeemed": b["redeemed"], "lifetime": b["lifetime"],
            "ledger_consistent": club.ledger_consistent(cid), "badges": sorted(club.badges(cid)),
            "december_net_usd": f"{dec:.2f}", "drop_level_if_program_were_on": level,
        })
    return {
        "as_of": datetime.fromtimestamp(now, LA).strftime("%Y-%m-%d %H:%M %Z"),
        "rules": {
            "points": "1 point per $1 of eligible net product spend (E02); pending for 30 days after payment; tax and "
                      "shipping excluded; refunds and cancellations reverse points; the same event counts once.",
            "redemption": "OFF: the money value of a point is the owner's decision (E06).",
            "drops": "Monthly Ritual Drops: one guaranteed, pre-assigned reward per month, revealed by animation only. "
                     "No paid opening, no re-opening, no rarity colours, no near-miss. Higher eligible spend can reach a "
                     "higher privilege level, only with budget, stock, owner approval and a stable entitlement. "
                     "Program OFF; thresholds $100/$200/$300/$400 are drafts (E07/E08).",
            "stock": "Physical rewards are never deducted from real stock here.",
        },
        "members": rows,
        "program_status": {"drops": "off", "redemption": "off", "gift_promotions": "off"},
    }


def _orders(club, cid):
    out = []
    for oid, paid_at, month, net, ref, state in club._read(lambda db: club._orders(db, cid)):
        out.append({"order": oid, "month": month, "net_usd": max(net - ref, 0) / 100.0, "state": state})
    return out


if __name__ == "__main__":
    import json
    print(json.dumps(build(), indent=2))
