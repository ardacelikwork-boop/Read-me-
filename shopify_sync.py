"""
Shopify sync layer (V8.3, development infrastructure; no network). Closes the V8.2 integration gaps:

  * one webhook entry point (SyncRouter.handle): HMAC + shop check + de-duplication happen in Founders, then the same
    verified order event is passed to gift-line checks, Monthly Rewards, Milestones and the Ritual Collection, and the
    customer's panel metafields are queued (customer_metafields_set, idempotent by content hash);
  * extra topics: fulfillments/create (shipping email queued), inventory_levels/update (snapshot for reconciliation),
    and Shopify's mandatory privacy webhooks customers/data_request, customers/redact, shop/redact;
  * SKU mapping check: the Selfnamed SKUs in ops.CATALOG must each map to exactly one Shopify variant; the check only
    reports, it never changes a SKU (Selfnamed sync rule);
  * inventory reconciliation: local gift stock vs Shopify inventory levels -> differences only, no automatic change;
  * shipping simulation: single parcel vs alternatives with the owner's cost inputs (sample numbers are labelled).
"""
import hashlib
import json

import founders as F
import ops as O

SCHEMA = """
CREATE TABLE IF NOT EXISTS sync_events (webhook_id TEXT PRIMARY KEY, topic TEXT, at INTEGER);
CREATE TABLE IF NOT EXISTS shopify_inventory (variant_id TEXT PRIMARY KEY, sku TEXT, available INTEGER, at INTEGER);
CREATE TABLE IF NOT EXISTS metafield_hashes (customer_id TEXT PRIMARY KEY, hash TEXT NOT NULL, at INTEGER);
CREATE TABLE IF NOT EXISTS privacy_requests (id INTEGER PRIMARY KEY AUTOINCREMENT, topic TEXT, customer_id TEXT, at INTEGER, done INTEGER DEFAULT 0);
"""
ORDER_PAID = "orders/paid"
REDUCERS = ("orders/cancelled", "refunds/create", "orders/updated")
OWN_TOPICS = ("fulfillments/create", "inventory_levels/update", "customers/data_request", "customers/redact", "shop/redact")


class SyncRouter:
    def __init__(self, founders, rewards=None, milestones=None, gifts=None, collection=None, support=None):
        self.f, self.r, self.ms, self.gp, self.col, self.sup = founders, rewards, milestones, gifts, collection, support
        db = self.f._connect()
        db.executescript(SCHEMA)
        db.close()

    def handle(self, raw_body, headers, app_secret):
        h = {k.lower(): v for k, v in headers.items()}
        status, outcome = self.f.handle_webhook(raw_body, headers, app_secret)   # HMAC, shop, dedupe, membership
        if status != 200:
            return status, {"founders": outcome}
        topic = h.get("x-shopify-topic")
        payload = json.loads(raw_body)
        wid = h.get("x-shopify-webhook-id")
        if wid and topic in OWN_TOPICS + (ORDER_PAID,) + REDUCERS:
            fresh = self.f._run(lambda db: db.execute("INSERT OR IGNORE INTO sync_events(webhook_id,topic,at) VALUES (?,?,?)",
                                                      (wid, topic, self.f._now())).rowcount)
            if not fresh:
                return 200, {"founders": outcome, "sync": "duplicate"}
        try:
            return self._process(topic, payload, outcome)
        except Exception:
            # V8.3 review: a failure after the de-duplication row was written used to swallow Shopify's retry.
            # Forget the delivery and answer 500 so Shopify sends it again (handlers are idempotent).
            if wid:
                self.f._run(lambda db: db.execute("DELETE FROM sync_events WHERE webhook_id=?", (wid,)))
            self.f.security_event("webhook_processing_failed", "warning", detail={"topic": topic})
            return 500, {"error": "retry"}

    def _process(self, topic, payload, outcome):
        out = {"founders": outcome}
        cid = None
        if topic == ORDER_PAID:
            cust = payload.get("customer")
            cid = str(cust["id"]) if isinstance(cust, dict) and cust.get("id") else None
            if self.gp:
                out["gift_lines"] = self.gp.verify_gift_lines(payload)
            if self.r:
                out["rewards"] = self.r.on_order_paid(payload)
            if self.ms:
                out["milestones"] = self.ms.on_order_paid(payload)
            if self.col:
                out["collection"] = self.col.on_order_paid(payload)
        elif topic in REDUCERS:
            oid = payload.get("order_id") or payload.get("id")
            if self.r:
                out["rewards"] = self.r.on_order_reduced(oid)
            if self.ms:
                out["milestones"] = self.ms.on_order_reduced(oid)
            if self.col:
                out["collection"] = self.col.on_order_reduced(oid)
            db = self.f._connect()
            row = db.execute("SELECT customer_id FROM orders WHERE order_id=?", (str(oid),)).fetchone()
            db.close()
            cid = row[0] if row else None
        elif topic == "fulfillments/create":
            oid = str(payload.get("order_id"))
            db = self.f._connect()
            row = db.execute("SELECT customer_id FROM orders WHERE order_id=?", (oid,)).fetchone()
            db.close()
            if row:
                self.f._run(lambda db: self.f._outbox(db, "email_order", {"template": "order_shipped", "customer_id": row[0], "order_id": oid,
                                                                          "tracking_url": payload.get("tracking_url")}, key="order_shipped:" + oid))
            out["sync"] = "shipping_email_queued" if row else "unknown_order"
        elif topic == "inventory_levels/update":
            self.f._run(lambda db: db.execute(
                "INSERT INTO shopify_inventory(variant_id,sku,available,at) VALUES (?,?,?,?) ON CONFLICT(variant_id) DO UPDATE SET "
                "available=excluded.available, at=excluded.at", (str(payload.get("inventory_item_id")), payload.get("sku"),
                                                                 int(payload.get("available") or 0), self.f._now())))
            out["sync"] = "inventory_snapshot"
        elif topic in ("customers/data_request", "customers/redact", "shop/redact"):
            out["privacy"] = self.privacy(topic, payload)
        if cid:
            out["metafields"] = self.metafield_sync(cid)
        return 200, out

    # ------------------------------------------------------------ V8.3: data access request (owner sends it manually)
    EXPORT = (  # (label, table, customer column, columns) - only what this service holds about the customer
        ("membership", "members", "customer_id", "seat_no, status, joined_at, final_at"),
        ("orders_seen", "orders", "customer_id", "order_id, total, refunded, cancelled, financial_status, paid_at"),
        ("monthly_rewards", "reward_claims", "customer_id", "month, tier_at_claim, status, item, claimed_at"),
        ("milestones", "milestone_awards", "customer_id", "milestone_id, status, gift_sku, earned_at"),
        ("collection", "collection_owned", "customer_id", "code, source, status, created_at"),
        ("collection_layout", "collection_layouts", "customer_id", "layout, updated_at"),
        ("support_tickets", "support_tickets", "customer_id", "number, kind, status, order_id, created_at"),
    )

    def customer_export(self, customer_id):
        """Everything this service stores about one customer, for a customers/data_request. Phone numbers and card
        activation numbers are stored only as one-way codes and are described, never exported. Nothing is sent: the
        owner reviews the file and replies to the customer."""
        cid = str(customer_id)
        db = self.f._connect()
        try:
            out = {"customer_id": cid, "generated_at": self.f._now(),
                   "not_stored_in_readable_form": ["verified phone number (one-way code)", "card activation number (one-way code)"]}
            for label, table, col, cols in self.EXPORT:
                if not db.execute("SELECT 1 FROM sqlite_master WHERE name=?", (table,)).fetchone():
                    continue
                cur = db.execute("SELECT %s FROM %s WHERE %s=?" % (cols, table, col), (cid,))  # nosec B608 - fixed identifiers above
                names = [c[0] for c in cur.description]
                out[label] = [dict(zip(names, r)) for r in cur.fetchall()]
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='support_messages'").fetchone():
                out["support_messages"] = [dict(zip(("ticket", "author", "body", "at"), r)) for r in db.execute(
                    "SELECT t.number, m.author, m.body, m.at FROM support_messages m JOIN support_tickets t ON t.id=m.ticket_id "
                    "WHERE t.customer_id=? ORDER BY m.id", (cid,))]
            return out
        finally:
            db.close()

    # ------------------------------------------------------------ privacy (mandatory Shopify webhooks)
    def privacy(self, topic, payload):
        cid = str((payload.get("customer") or {}).get("id") or "")

        def tx(db):
            now = self.f._now()
            db.execute("INSERT INTO privacy_requests(topic,customer_id,at) VALUES (?,?,?)", (topic, cid or None, now))
            if topic == "customers/data_request":
                self.f._outbox(db, "owner_alert", {"kind": "privacy_data_request", "customer_id": cid}, key="privacy-dr:%s:%d" % (cid, now))
                return "export_requested"
            if topic == "customers/redact" and cid:
                # free text and personal layout go; hashed phone and membership history stay for fraud prevention
                # (legal basis to be confirmed by the lawyer, see the decisions list)
                if db.execute("SELECT 1 FROM sqlite_master WHERE name='support_messages'").fetchone():
                    db.execute("UPDATE support_messages SET body='[redacted]', attachment_ref=NULL WHERE ticket_id IN "
                               "(SELECT id FROM support_tickets WHERE customer_id=?)", (cid,))
                if db.execute("SELECT 1 FROM sqlite_master WHERE name='collection_layouts'").fetchone():
                    db.execute("DELETE FROM collection_layouts WHERE customer_id=?", (cid,))
                db.execute("DELETE FROM metafield_hashes WHERE customer_id=?", (cid,))
                self.f._log(db, "privacy_redacted", cid, None, {"topic": topic})
                return "redacted"
            return "noted"
        return self.f._run(tx)

    # ------------------------------------------------------------ panel metafields
    def panel_data(self, cid):
        data = {}
        if self.ms:
            p = self.ms.progress(cid)
            data["ardora.lifetime_spend"] = p["lifetime_spend"]
            data["ardora.milestones"] = {k: p.get(k) for k in ("next_threshold", "next_title", "remaining", "progress")}
            data["ardora.milestones"]["milestones"] = [{"threshold": m["threshold"], "title": m["title"], "reached": m["reached"]}
                                                      for m in p["milestones"] if m["status"] == "active"]
        if self.r:
            db = self.f._connect()
            try:
                month = self.r.month()
                cur = db.execute("SELECT k.title, c.status FROM reward_claims c JOIN reward_campaigns k ON k.id=c.campaign_id "
                                 "WHERE c.customer_id=? AND c.month=?", (cid, month)).fetchone()
                counts = db.execute("SELECT COUNT(*), SUM(status='used') FROM reward_claims WHERE customer_id=?", (cid,)).fetchone()
                recent = db.execute("SELECT k.title, c.status, c.month FROM reward_claims c JOIN reward_campaigns k ON k.id=c.campaign_id "
                                    "WHERE c.customer_id=? ORDER BY c.id DESC LIMIT 6", (cid,)).fetchall()
            finally:
                db.close()
            data["ardora.reward_month"] = {"title": cur[0], "status": cur[1], "expires_at": self.r.next_start()} if cur else None
            data["ardora.rewards_summary"] = {"earned": counts[0], "used": counts[1] or 0,
                                              "recent": [{"title": t, "status": s, "month": m} for t, s, m in recent]}
        if self.col:
            v = self.col.view(cid)
            data["ardora.collection"] = [{"name": p["name"], "code": p["code"], "state": p["state"]} for p in v["pieces"] if p["state"] != "locked"]
        return data

    def metafield_sync(self, cid):
        data = self.panel_data(str(cid))
        digest = hashlib.sha256(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()

        def tx(db):
            old = db.execute("SELECT hash FROM metafield_hashes WHERE customer_id=?", (str(cid),)).fetchone()
            if old and old[0] == digest:
                return "unchanged"
            db.execute("INSERT INTO metafield_hashes(customer_id,hash,at) VALUES (?,?,?) ON CONFLICT(customer_id) DO UPDATE SET "
                       "hash=excluded.hash, at=excluded.at", (str(cid), digest, self.f._now()))
            self.f._outbox(db, "customer_metafields_set", dict(data, customer_id=str(cid)), key="panel:%s:%s" % (cid, digest[:16]))
            return "queued"
        return self.f._run(tx)


# ---------------------------------------------------------------- catalog and stock checks (report only)
def sku_map_check(shopify_variants):
    """shopify_variants: [{"sku", "variant_id", "title"}] as exported from Shopify. Every Selfnamed SKU must appear once."""
    seen = {}
    for v in shopify_variants:
        seen.setdefault(v.get("sku"), []).append(v)
    out = {"ok": [], "missing": [], "duplicates": [], "unknown": [], "changes_made": 0}
    for sku in O.CATALOG:
        n = len(seen.get(sku, []))
        (out["ok"] if n == 1 else out["missing"] if n == 0 else out["duplicates"]).append(sku)
    out["unknown"] = sorted(s for s in seen if s and s not in O.CATALOG and not str(s).startswith(("ARD-", "SIM-", "RC1-")))
    return out


def inventory_reconcile(founders):
    """Local gift stock vs the last Shopify inventory snapshot of the same SKU. Report only."""
    db = founders._connect()
    try:
        rows = db.execute("SELECT g.sku, g.on_hand, g.reserved, s.available FROM reward_gifts g LEFT JOIN shopify_inventory s ON s.sku=g.sku "
                          "WHERE g.status!='retired'").fetchall()
    finally:
        db.close()
    out = []
    for sku, on_hand, reserved, shop in rows:
        if shop is None:
            out.append({"sku": sku, "issue": "not_in_shopify_snapshot"})
        elif shop != on_hand - reserved:
            out.append({"sku": sku, "issue": "mismatch", "local_available": on_hand - reserved, "shopify_available": shop})
    return out


SAMPLE_COSTS = {  # SAMPLE inputs for the simulation only (labelled in every report); replace with real rates
    "payment_pct": 0.029, "payment_fixed": 0.30, "selfnamed_shipping": 6.50, "local_shipping": 5.20, "packaging": 0.80,
    "note_card": 0.40, "metal_card": 6.00, "gift": {"SIM-3D": 2.40},
}


def simulate_shipping(costs=None):
    """Single parcel vs the alternative models for typical carts. Returns the estimate of each model per scenario."""
    costs = dict(SAMPLE_COSTS, **(costs or {}))
    scenarios = {
        "founders_first_order": ([("A5857", 1, 26.0), ("A5848", 1, 24.0), ("S0024", 1, 23.0), ("S0102", 1, 24.0), ("A5817", 1, 21.0)],
                                 ["metal_card", "note_card", ("gift", "SIM-3D")]),
        "member_with_monthly_gift": ([("A5857", 1, 26.0), ("A5861", 1, 22.0)], [("gift", "SIM-3D")]),
        "products_only": ([("S0012", 1, 41.0)], []),
    }
    out = {"sample_inputs": True, "model_final": O.MODEL_FINAL, "scenarios": {}}
    for name, (lines, extras) in scenarios.items():
        row = {}
        for model in O.LOGISTICS_MODELS:
            sep = model in ("B_local_ships_extras", "C_hold_extras_for_next_local_batch") and bool(extras)
            est = O.order_cost(lines, extras=extras, costs=costs, separate_local_shipment=sep,
                               fulfilment="local" if model.startswith("D_") else "selfnamed")
            row[model] = {"contribution": est["contribution_margin"], "margin_pct": est["margin_pct"], "parcels": 2 if sep else 1, "shipping": round(est["costs"].get("selfnamed_shipping", 0) + est["costs"].get("local_shipping", 0), 2), "warnings": est["warnings"],
                          "complete": est["complete"]}
        out["scenarios"][name] = row
    return out
