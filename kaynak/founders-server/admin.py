"""
Ardora admin overview (V8.2, extended in V8.3: 3D production, Ritual Collection, cost per reward source): one read-only summary for the owner's panel. Standard library only.

Every number comes from the database; nothing is estimated silently. Where an input is unknown (product cost of goods,
payment fees, real shipping invoices) the related figure is None and listed under "missing_inputs", so a margin is never
shown as if it were known. Campaign management itself stays in rewards.py / milestones.py / inventory.py (owner role).
"""
import json

import founders as F
import inventory as INV
import milestones as MS


def _q(db, sql, args=()):
    return db.execute(sql, args).fetchone()


def _has(db, table):
    return _q(db, "SELECT 1 FROM sqlite_master WHERE name=?", (table,)) is not None


def overview(founders, rewards=None, costs=None, low_margin_pct=20.0):
    """costs: optional verified inputs {"cogs_ratio": share of product revenue, "payment_fee_pct": .., "payment_fee_fixed": ..}.
    Without them the contribution margin is reported as incomplete (None)."""
    costs = costs or {}
    f = founders
    now = f._now()
    db = f._connect()
    try:
        out = {"generated_at": now, "data": "local database (development); no live store data"}
        cap = f.cfg.get("cap", 100) if hasattr(f, "cfg") else 100
        m = dict(db.execute("SELECT status, COUNT(*) FROM members GROUP BY status").fetchall())
        out["founders"] = {"members_by_status": m, "members": sum(m.values()), "cap": cap}
        out["cards"] = dict(db.execute("SELECT status, COUNT(*) FROM cards GROUP BY status").fetchall()) if _has(db, "cards") else {}
        out["cards"]["activated"] = _q(db, "SELECT COUNT(*) FROM cards WHERE activated_at IS NOT NULL")[0] if _has(db, "cards") else 0

        # customers and spend (qualifying net product revenue, same rule as tiers and milestones)
        cust = [r[0] for r in db.execute("SELECT DISTINCT customer_id FROM orders WHERE customer_id IS NOT NULL AND paid_at IS NOT NULL")]
        life = {c: MS.lifetime_spend(db, c) for c in cust}
        buyers = [c for c in cust if life[c] > 0]
        counts = {}
        active = 0
        for c in buyers:
            rows = db.execute("SELECT paid_at, total, refunded, cancelled, financial_status, test FROM orders WHERE customer_id=? AND paid_at IS NOT NULL",
                              (c,)).fetchall()
            good = [r for r in rows if not (r[3] or r[5] or r[4] in F.BAD_FINANCIAL or r[1] is None) and r[1] - r[2] > 0]
            counts[c] = len(good)
            if any(r[0] >= now - 90 * F.DAY for r in good):
                active += 1
        revenue = round(sum(life.values()), 2)
        out["customers"] = {"buyers": len(buyers), "active_90d": active, "passive": len(buyers) - active,
                            "avg_spend": round(revenue / len(buyers), 2) if buyers else None,
                            "repeat_rate": round(sum(1 for c in buyers if counts[c] >= 2) / len(buyers), 3) if buyers else None,
                            "clv_revenue": round(revenue / len(buyers), 2) if buyers else None,
                            "clv_note": "lifetime net product revenue per buyer; not profit"}
        if rewards:
            tiers = {"member": 0, "gold": 0, "elite": 0}
            for (c,) in db.execute("SELECT customer_id FROM members").fetchall():
                tiers[rewards.tier(c)["tier"]] += 1
            out["tiers"] = tiers

        # rewards
        rw = {"realised_discounts": 0.0, "physical_reward_cost": 0.0, "unused_closed": 0, "open_claims": 0, "uncertain_drafts": 0}
        if _has(db, "reward_claims"):
            r = _q(db, "SELECT IFNULL(SUM(CASE WHEN c.status='used' AND k.kind IN ('percent_off','fixed_amount','free_shipping') THEN c.actual_cost END),0), "
                       "IFNULL(SUM(CASE WHEN c.item IS NOT NULL AND c.status IN ('attached','used') THEN c.cost END),0), "
                       "SUM(c.status IN ('expired','reversed')), SUM(c.status IN ('issued','waiting_for_order')) "
                       "FROM reward_claims c JOIN reward_campaigns k ON k.id=c.campaign_id")
            rw.update(realised_discounts=round(r[0], 2), physical_reward_cost=round(r[1], 2), unused_closed=r[2] or 0, open_claims=r[3] or 0)
            if rewards:
                for row in db.execute("SELECT kind, stock, budget, items, max_discount_usd, min_cart_usd, max_shipping_usd, value, segment "
                                      "FROM reward_campaigns WHERE status='draft'").fetchall():
                    if rewards._approval_problem(db, *row):
                        rw["uncertain_drafts"] += 1
        out["rewards"] = rw

        # gifts, milestones, 3D capacity
        gifts = {"active": 0, "in_house_capacity_week": 0, "to_print": 0, "gift_cost_shipped": 0.0, "gift_cost_reserved": 0.0,
                 "unverified_cost": 0, "low_stock": []}
        # V8.3 review: monthly-reward gifts that ship through rewards.gift_shipped are already in the claim cost
        # (physical_reward_cost); only the other shipments (milestones, surprises, collection unlocks) are added here.
        shipped_other = {}
        if _has(db, "gift_moves"):
            shipped_other = dict(db.execute("SELECT sku, SUM(qty) FROM gift_moves WHERE kind='ship' AND (ref IS NULL OR ref NOT LIKE 'claim:%') "
                                            "GROUP BY sku").fetchall())
        if _has(db, "reward_gifts"):
            for (sku,) in db.execute("SELECT sku FROM reward_gifts WHERE status!='retired'").fetchall():
                g = INV._row(db, sku)
                lc = INV.landed_cost(g)
                gifts["active"] += g["status"] == "active"
                if g["made_in_house"] and g["status"] == "active":
                    gifts["in_house_capacity_week"] += g["capacity_per_week"]
                gifts["to_print"] += max(g["reserved"] - g["on_hand"], 0) if g["made_in_house"] else 0
                if lc is None or not g["cost_verified"]:
                    gifts["unverified_cost"] += 1
                else:
                    gifts["gift_cost_shipped"] += lc * shipped_other.get(sku, 0)
                    gifts["gift_cost_reserved"] += lc * g["reserved"]
                if g["status"] == "active" and g["on_hand"] - g["reserved"] <= g["min_stock"]:   # same rule as inventory.alerts
                    gifts["low_stock"].append(sku)
            gifts["gift_cost_shipped"] = round(gifts["gift_cost_shipped"], 2)
            gifts["gift_cost_reserved"] = round(gifts["gift_cost_reserved"], 2)
        out["gifts"] = gifts
        if _has(db, "milestone_awards"):
            out["milestones"] = {"active": _q(db, "SELECT COUNT(*) FROM milestone_defs WHERE status='active'")[0],
                                 "drafts": _q(db, "SELECT COUNT(*) FROM milestone_defs WHERE status='draft'")[0],
                                 "awards": dict(db.execute("SELECT status, COUNT(*) FROM milestone_awards GROUP BY status").fetchall()),
                                 "surprises_open": _q(db, "SELECT COUNT(*) FROM surprise_gifts WHERE status IN ('earned','attached')")[0]}
        if _has(db, "print_jobs_3d"):
            out["production"] = {
                "queue": dict(db.execute("SELECT status, COUNT(*) FROM print_jobs_3d WHERE status IN ('queued','printing','qc') GROUP BY status").fetchall()),
                "pieces_waiting": _q(db, "SELECT IFNULL(SUM(qty),0) FROM print_jobs_3d WHERE status IN ('queued','printing','qc')")[0],
                "printers": _q(db, "SELECT COUNT(*) FROM printers WHERE active=1")[0],
                "specs_unverified": _q(db, "SELECT COUNT(*) FROM production_specs WHERE verified=0")[0],
                "qc_30d": dict(zip(("passed", "failed", "scrap_cost"), _q(db, "SELECT IFNULL(SUM(passed),0), IFNULL(SUM(failed),0), "
                                   "ROUND(IFNULL(SUM(scrap_cost),0),2) FROM qc_records WHERE at>=?", (now - 30 * F.DAY,))))}
        if _has(db, "collection_pieces"):
            out["collection"] = {
                "pieces": dict(db.execute("SELECT status, COUNT(*) FROM collection_pieces GROUP BY status").fetchall()),
                "owned_by_status": dict(db.execute("SELECT status, COUNT(*) FROM collection_owned GROUP BY status").fetchall()),
                "collectors": _q(db, "SELECT COUNT(DISTINCT customer_id) FROM collection_owned WHERE status IN ('reserved','attached','shipped')")[0]}
        if _has(db, "support_tickets"):
            r = _q(db, "SELECT SUM(status NOT IN ('resolved','closed')), SUM(status='escalated'), SUM(human_requested AND status NOT IN ('resolved','closed')) FROM support_tickets")
            out["support"] = {"open": r[0] or 0, "escalated": r[1] or 0, "waiting_for_person": r[2] or 0}

        # contribution margin: only with verified inputs
        total_reward_cost = round(rw["realised_discounts"] + rw["physical_reward_cost"] + gifts["gift_cost_shipped"], 2)
        missing = [k for k in ("cogs_ratio", "payment_fee_pct", "payment_fee_fixed") if costs.get(k) is None]
        n_orders = sum(counts.values())
        out["profitability"] = {"revenue": revenue, "total_reward_cost": total_reward_cost,
                                "reward_cost_share": round(total_reward_cost / revenue, 3) if revenue else None,
                                "missing_inputs": missing, "contribution_margin": None, "margin_pct": None, "alerts": []}
        if not missing and revenue:
            cm = revenue * (1 - costs["cogs_ratio"]) - revenue * costs["payment_fee_pct"] / 100 - n_orders * costs["payment_fee_fixed"] - total_reward_cost
            out["profitability"].update(contribution_margin=round(cm, 2), margin_pct=round(cm / revenue * 100, 1))
            if cm / revenue * 100 < low_margin_pct:
                out["profitability"]["alerts"].append({"alert": "low_margin", "margin_pct": round(cm / revenue * 100, 1), "threshold": low_margin_pct})
        elif missing:
            out["profitability"]["alerts"].append({"alert": "margin_unknown", "missing": missing})
        if revenue and total_reward_cost / revenue > 0.15:
            out["profitability"]["alerts"].append({"alert": "reward_cost_high", "share": round(total_reward_cost / revenue, 3)})
        return out
    finally:
        db.close()


def cost_by_source(founders):
    """V8.3: what rewards really cost the business, per source. 'verified' only when every gift behind the figure has an
    owner-verified landed cost; discounts are what Shopify reported on paid orders. Unknown costs stay None."""
    db = founders._connect()
    try:
        out = []
        if _has(db, "reward_claims"):
            for kind, n, cost in db.execute("SELECT k.kind, COUNT(*), IFNULL(SUM(c.actual_cost),0) FROM reward_claims c JOIN reward_campaigns k "
                                            "ON k.id=c.campaign_id WHERE c.status='used' GROUP BY k.kind").fetchall():
                out.append({"source": "monthly_reward:" + kind, "count": n, "cost": round(cost, 2)})
            est = _q(db, "SELECT COUNT(*) FROM reward_history WHERE event='shipped' AND detail LIKE '%\"cost_source\": \"estimate\"%'")[0]
            if est:
                out.append({"source": "monthly_reward:estimated_costs", "count": est, "cost": None,
                            "note": "shipped with the campaign estimate because the gift cost is not verified"})
        if _has(db, "gift_moves"):
            for ref_kind, sku, qty in db.execute("SELECT substr(ref,1,instr(ref,':')-1), sku, SUM(qty) FROM gift_moves WHERE kind='ship' "
                                                 "AND ref NOT LIKE 'claim:%' GROUP BY 1,2").fetchall():
                g = INV._row(db, sku)
                lc = INV.landed_cost(g) if g else None
                ok = bool(g and g["cost_verified"] and lc is not None)
                out.append({"source": (ref_kind or "other") + ":" + sku, "count": qty, "cost": round(lc * qty, 2) if ok else None,
                            "verified": ok})
        if _has(db, "qc_records"):
            out.append({"source": "production_scrap", "count": _q(db, "SELECT IFNULL(SUM(failed),0) FROM qc_records")[0],
                        "cost": round(_q(db, "SELECT IFNULL(SUM(scrap_cost),0) FROM qc_records")[0], 2)})
        return out
    finally:
        db.close()


def to_json(x):
    return json.dumps(x, indent=2, sort_keys=True)
