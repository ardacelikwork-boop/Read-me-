"""V8.5 member-facing gateway and shared security helpers (development only, standard library).

MemberGateway is the only door from the storefront / customer account to member data:
  * the request must carry a valid Shopify app proxy signature (HMAC over the query, app secret from the environment);
  * the signature timestamp must be fresh (default 5 minutes) so a copied signed URL can't be replayed later;
  * the customer is ONLY logged_in_customer_id from the signed query. Any customer_id, points, amount, level or gift
    sent in the body or query is ignored, so one member can never read or change another member's data;
  * every caller is rate-limited per customer and per IP (fixed window, stored in SQLite so all workers share it);
  * errors are generic for the browser ("not_available"); details go to the Founders security log, redacted;
  * unexpected exceptions return 500 without a stack trace or internal message.
Routes under /apps/club/* serve the Member Club (points, badges, passport, orders, redeem, Ritual Drops). Everything
else is passed to the existing adapters.LocalAppProxy (Founders activation, rewards, support, collection).
"""
import json
import time

import founders as F
from migrations import Migrator, connect

RL_V1 = "CREATE TABLE rate_windows (key TEXT NOT NULL, window INTEGER NOT NULL, count INTEGER NOT NULL, PRIMARY KEY (key, window))"
RL_MIGRATIONS = Migrator("ratelimit", [(1, "rate windows", RL_V1)])

LIMITS = {   # (requests, seconds) per key kind; drafts, tune after real traffic
    "customer": (60, 60),
    "ip": (120, 60),
    "customer_write": (10, 60),
}
MAX_SKEW = 300
WRITE_PATHS = {"/apps/club/redeem", "/apps/club/drop/reveal", "/apps/club/drop/shipping"}


class RateLimiter:
    def __init__(self, path, clock=time.time, limits=None):
        self.path, self.clock, self.limits = path, clock, dict(LIMITS, **(limits or {}))
        db = connect(path)
        RL_MIGRATIONS.apply(db, clock=clock)
        db.close()

    def hit(self, kind, ident):
        """Count one request; True if allowed. Atomic across processes (single UPSERT in a write transaction)."""
        n, secs = self.limits[kind]
        now = int(self.clock())
        win = now - now % secs
        key = "%s:%s" % (kind, ident)
        db = connect(self.path)
        try:
            db.execute("BEGIN IMMEDIATE")
            db.execute("INSERT INTO rate_windows VALUES (?,?,1) ON CONFLICT(key, window) DO UPDATE SET count=count+1", (key, win))
            count = db.execute("SELECT count FROM rate_windows WHERE key=? AND window=?", (key, win)).fetchone()[0]
            db.execute("DELETE FROM rate_windows WHERE window < ?", (now - 3600,))
            db.execute("COMMIT")
            return count <= n
        finally:
            db.close()


def safe_log_detail(detail):
    """Redact anything that looks like a phone, email, activation number or token before it is logged."""
    return json.loads(F.redact(json.dumps(detail))) if detail is not None else None


class MemberGateway:
    def __init__(self, founders, club, app_secret, limiter, legacy=None, drops=None, clock=time.time, max_skew=MAX_SKEW):
        if not app_secret or len(app_secret) < 16:
            raise ValueError("app secret missing or too short (SHOPIFY_API_SECRET)")
        self.f, self.club, self.secret, self.rl = founders, club, app_secret, limiter
        self.legacy, self.drops, self.clock, self.max_skew = legacy, drops, clock, max_skew

    def _deny(self, kind, detail, code=401, error="unauthorized"):
        self.f.security_event(kind, "warning", detail=safe_log_detail(detail))
        return code, {"error": error}

    def handle(self, path, query_string, body=None, ip=None):
        try:
            return self._handle(path, query_string, body, ip)
        except Exception as exc:  # never leak internals to the browser
            try:
                self.f.security_event("gateway_error", "critical", detail={"path": path, "type": type(exc).__name__})
            except Exception:  # nosec B110 - logging must never turn a 500 into a crash
                pass
            return 500, {"error": "temporarily_unavailable"}

    def _handle(self, path, query_string, body, ip):
        ok, params = F.verify_app_proxy(query_string or "", self.secret)
        if not ok:
            return self._deny("app_proxy_bad_signature", {"path": path})
        try:
            ts = int((params.get("timestamp") or ["0"])[0])
        except ValueError:
            ts = 0
        if abs(int(self.clock()) - ts) > self.max_skew:
            return self._deny("app_proxy_stale", {"path": path})
        cid = (params.get("logged_in_customer_id") or [""])[0]
        if not cid:
            return 401, {"error": "login_required"}
        if ip and not self.rl.hit("ip", ip):
            return 429, {"error": "too_many_requests"}
        if not self.rl.hit("customer", cid) or (path in WRITE_PATHS and not self.rl.hit("customer_write", cid)):
            self.f.security_event("rate_limited", "warning", subject=F.token_hash(cid)[:12], detail={"path": path})
            return 429, {"error": "too_many_requests"}
        if not path.startswith("/apps/club/"):
            if self.legacy is None:
                return 404, {"error": "not_found"}
            return self.legacy.handle(path, query_string, body, ip=ip)
        try:
            data = json.loads(body or "{}")
        except ValueError:
            data = None
        if not isinstance(data, dict):
            return 400, {"error": "bad_request"}
        try:
            if path == "/apps/club/summary":
                return 200, self.club.summary(cid)
            if path == "/apps/club/orders":
                return 200, {"orders": self.club.orders_of(cid)}
            if path == "/apps/club/card":
                return 200, self.card_view(cid)
            if path == "/apps/club/redeem":
                key = str(data.get("idempotency_key") or "")
                if not 8 <= len(key) <= 64:
                    return 400, {"error": "bad_request"}
                return 200, self.club.redeem(cid, str(data.get("reward_id") or ""), "%s:%s" % (cid, key))
            if path == "/apps/club/drop" and self.drops:
                return 200, self.drops.panel(cid)
            if path == "/apps/club/drop/reveal" and self.drops:
                return 200, self.drops.reveal(cid)
        except (F.Rejected,) as e:
            return 400, {"error": e.code}
        except Exception as e:
            if hasattr(e, "code") and hasattr(e, "message"):
                return 400, {"error": e.code}
            raise
        return 404, {"error": "not_found"}

    def card_view(self, cid):
        """Digital Founders card for the signed-in customer only: name from the account, collection number, status.
        The activation number is never returned (it exists only as a hash after printing)."""
        db = self.f._connect()
        try:
            row = db.execute("SELECT seat_no, status FROM members WHERE customer_id=? ORDER BY rowid DESC LIMIT 1", (cid,)).fetchone()
            if not row:
                return {"founder": False}
            card = db.execute("SELECT serial, status, activated_at FROM cards WHERE customer_id=? AND status!='void' ORDER BY rowid DESC LIMIT 1", (cid,)).fetchone()
            return {"founder": True, "collection_no": "%03d/100" % row[0], "membership": row[1],
                    "card": None if not card else {"serial": card[0], "status": card[1], "activated": bool(card[2])},
                    "name_source": "customer_account", "qr": None}
        finally:
            db.close()
