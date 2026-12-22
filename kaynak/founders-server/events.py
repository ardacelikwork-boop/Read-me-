"""V8.6 single authoritative event flow (development only, standard library).

Before V8.6 two paths existed: the legacy ShopifySync.handle() (Founders + rewards/milestones/collection) and the new
Inbox (Member Club). EventRouter builds the ONE handler table that Inbox.process() runs, so every verified webhook goes:

    HTTPS endpoint -> Inbox.receive (HMAC, shop, size, dedupe by webhook id) -> Inbox.process (lease + fencing token)
       -> EventRouter: for each module, in a fixed order, exactly one idempotent effect per (webhook id, module)

Cross-database atomicity is not possible with separate SQLite files (and stays separate services in production), so
the router uses the transactional-outbox / reconciliation pattern instead:
  * each module commits its own effect in its own transaction, keyed by the webhook id (club_events, founders events);
  * after a module succeeds the router records (webhook id, module) in inbox_effects;
  * if a later module fails, the event is retried; modules already recorded are skipped, and even if the record itself
    was lost the module's own de-duplication turns the second run into a no-op (compensation is never needed for a
    duplicate, only a retry);
  * reconcile() compares Founders orders with Member Club orders and reports differences for the owner (report only).
Order of modules: Founders (membership, discount/eligibility facts) -> legacy rewards/milestones/collection -> Member
Club ledger -> V9.0 Local Inventory (orders with L- lines). Privacy topics go to privacy.PrivacyRouter. Topics without a
module are dead-lettered by the inbox.
V9.1: linked local sales arrive in the same inbox (Inbox.enqueue_local) and run through the same modules, except the last one.
"""
from migrations import connect

def is_local(data):
    """An event of a sale made from our own shelf (localmember.py): its stock and refund are already booked there."""
    return str(data.get("order_id") or data.get("id")).startswith("LS-")


ORDER_TOPICS = ("orders/paid", "orders/cancelled", "refunds/create", "orders/updated")


class EventRouter:
    def __init__(self, inbox, club=None, founders=None, sync=None, privacy=None, local=None, drops=None):
        self.drops = drops
        self.q, self.club, self.f, self.sync, self.privacy, self.local = inbox, club, founders, sync, privacy, local

    def _once(self, name, fn):
        def run(data, wid):
            if wid and self.q.effect_done(wid, name):
                return None
            out = fn(data, wid)
            if wid:
                self.q.mark_effect(wid, name)
            return out
        run.__name__ = name
        return run

    def _drops(self, data):
        oid, db = str(data.get("order_id") or data.get("id")), self.f._connect()
        try:
            r = db.execute("SELECT customer_id FROM orders WHERE order_id=?", (oid,)).fetchone()
        finally:
            db.close()
        return self.drops.evaluate(r[0]) if r and r[0] else None

    def handlers(self):
        h = {t: [] for t in ORDER_TOPICS}
        if self.f is not None:
            h["orders/paid"].append(self._once("founders", lambda d, w: self.f.order_paid(d, w)))
            h["orders/cancelled"].append(self._once("founders", lambda d, w: self.f.order_cancelled(d, w)))
            h["refunds/create"].append(self._once("founders", lambda d, w: self.f.refund_created(d, w)))
            h["orders/updated"].append(self._once("founders", lambda d, w: self.f.order_updated(d, w)))
        if self.sync is not None:
            for t in ORDER_TOPICS:
                h[t].append(self._once("legacy_sync", lambda d, w, _t=t: self.sync._process(_t, d, {})))
        if self.drops is not None:     # V9.1: the month's spend changed; does nothing while the program is off
            for t in ORDER_TOPICS:
                h[t].append(self._once("drops", lambda d, w: self._drops(d)))
        if self.club is not None:
            h["orders/paid"].append(self._once("club", lambda d, w: self.club.order_paid(d, w)))
            h["orders/cancelled"].append(self._once("club", lambda d, w: self.club.order_cancelled(d, w)))
            h["refunds/create"].append(self._once("club", lambda d, w: self.club.refund_created(d, w)))
            h["orders/updated"].append(self._once("club", lambda d, w: self.club.order_updated(d, w)))
        if self.local is not None:     # V9.0 local stock, last: a refusal here never undoes the modules before it
            def online(fn):
                return lambda d, w: None if is_local(d) else fn(d, w)
            h["orders/paid"].append(self._once("local", online(self.local.ingest_shopify_order)))
            h["orders/cancelled"].append(self._once("local", online(self.local.shopify_order_changed)))
            h["refunds/create"].append(self._once("local", online(self.local.shopify_order_changed)))
        if self.privacy is not None:
            for t, fns in self.privacy.handlers().items():
                h[t] = [self._once("privacy", fns[0])]
        return {t: fns for t, fns in h.items() if fns}

    def reconcile(self):
        """Report-only: orders Founders saw as paid that the Member Club does not know, and the reverse."""
        if self.f is None or self.club is None:
            return {"founders_only": [], "club_only": []}
        fdb, cdb = self.f._connect(), connect(self.club.path)
        try:
            fo = {r[0] for r in fdb.execute("SELECT order_id FROM orders WHERE paid_processed=1 AND customer_id IS NOT NULL AND test=0")}
            co = {r[0] for r in cdb.execute("SELECT order_id FROM club_orders")}
        finally:
            fdb.close()
            cdb.close()
        return {"founders_only": sorted(fo - co), "club_only": sorted(co - fo)}
