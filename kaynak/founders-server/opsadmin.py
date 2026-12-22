"""V8.7 owner / operations store (local simulation, development only).

One SQLite store per database file; every row carries the shop domain and every query is bound to the shop the
store was opened for, so two shops never see each other's data (also with a stolen token: tokens are looked up
inside the shop only).

What it does:
  * staff identity: V9.0 sessions, expiring access keys and second step in staffauth.py; roles owner / operator / viewer.
    Customer accounts can never be staff (ids that look like customers are refused).
  * products: draft price, cost, cost status (verified / draft / unknown) with source, date and currency, packaging,
    shipping, stock, image status. The Selfnamed source SKU and the SKU are immutable. A missing cost stays NULL.
  * every change: schema validation -> optimistic version check -> atomic write -> history row -> audit row.
    Rollback is forward-only (a new version that copies an old one), owner only.
  * reward rules: draft -> pending (approval queue) -> approved_demo / rejected. Approved versions are never edited;
    an edit makes a new draft version. activate() is always refused: going live needs the owner's real decision
    and a real integration, neither exists here.
  * gift budget / stock usage reservations are one conditional UPDATE, so two parallel calls can't overspend.
  * CSV cost import: dry run first (valid rows + diff + invalid rows with reasons); apply needs the dry run's id and
    hash and fails if a product changed in between.
  * JSON snapshot (no personal data) and a human-readable HTML report.
  * Founders 100 synthetic card pool: serials 001-100 with synthetic DEMO codes that can't be real activation codes,
    stored as hash + last 4. States: ready, reserved, awaiting_shipment, shipped, activated, lost_cancelled,
    in_review. One card per customer, verified phone (mock flag) needed, release only by the owner, audit for all.
  * audit log is append-only (SQLite triggers abort UPDATE/DELETE) and redacted (emails, phones, codes).
"""
import csv
import hashlib
import hmac
import html
import io
import json
import re
import secrets
import sqlite3
import time
from datetime import date, datetime, timezone

import profit as PF
import staffauth as SA
from migrations import Migrator, connect

ROLES = ("owner", "operator", "viewer")
CAN = {
    "view": {"owner", "operator", "viewer"},
    "edit": {"owner", "operator"},
    "submit": {"owner", "operator"},
    "approve": {"owner"},
    "rollback": {"owner"},
    "import_apply": {"owner"},
    "export": {"owner", "operator"},
    "cards": {"owner", "operator"},
    "cards_owner": {"owner"},
    "staff": {"owner"},
    "local": {"owner", "operator"},        # V8.9 Local Inventory (own stock): items, receive/decrease, sales
    "local_owner": {"owner"},              # V8.9: stock correction, cost/active edits, refunds
}
COST_STATUSES = PF.COST_STATUSES
IMAGE_STATUSES = ("missing", "demo_mockup", "shot_pending", "approved")
CARD_STATES = ("ready", "reserved", "awaiting_shipment", "shipped", "activated", "lost_cancelled", "in_review")
CARD_FLOW = {"reserved": "awaiting_shipment", "awaiting_shipment": "shipped"}
RULE_STATES = ("draft", "pending", "approved_demo", "rejected", "superseded")
REWARD_TYPES = ("physical_gift", "points", "discount_pct", "discount_fixed", "free_product")
AUDIENCES = ("member", "founders", "elite")
COMBINE = ("exclusive", "with_points", "with_discounts")
DEMO_CODE_SEED = b"ardora-v87-demo-codes-not-for-activation"
PRODUCT_FIELDS = {"name_ref", "kind", "price_draft", "unit_cost", "cost_status", "cost_source", "cost_date", "currency",
                  "packaging", "shipping", "stock", "image_status", "note"}
RULE_FIELDS = {"title", "month", "audience", "min_net_spend", "reward_type", "gift_sku", "points", "discount_value",
               "budget", "quantity", "unit_cost", "cost_status", "valid_from", "valid_to", "combine", "note"}

V1 = """
CREATE TABLE ops_staff (shop TEXT NOT NULL, staff_id TEXT NOT NULL, role TEXT NOT NULL CHECK (role IN ('owner','operator','viewer')),
  token_hash TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1, created_at INTEGER NOT NULL, PRIMARY KEY (shop, staff_id));
CREATE TABLE ops_products (shop TEXT NOT NULL, sku TEXT NOT NULL, source_sku TEXT NOT NULL, data TEXT NOT NULL,
  version INTEGER NOT NULL, updated_at INTEGER NOT NULL, updated_by TEXT NOT NULL, PRIMARY KEY (shop, sku));
CREATE TABLE ops_history (id INTEGER PRIMARY KEY AUTOINCREMENT, shop TEXT NOT NULL, entity TEXT NOT NULL, key TEXT NOT NULL,
  version INTEGER NOT NULL, state TEXT, data TEXT NOT NULL, actor TEXT NOT NULL, at INTEGER NOT NULL, reason TEXT,
  UNIQUE (shop, entity, key, version));
CREATE TABLE ops_rules (shop TEXT NOT NULL, rule_id TEXT NOT NULL, version INTEGER NOT NULL, state TEXT NOT NULL,
  data TEXT NOT NULL, updated_at INTEGER NOT NULL, updated_by TEXT NOT NULL, decided_by TEXT, PRIMARY KEY (shop, rule_id));
CREATE TABLE ops_rule_usage (shop TEXT NOT NULL, rule_id TEXT NOT NULL, used_qty INTEGER NOT NULL DEFAULT 0,
  used_cents INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (shop, rule_id));
CREATE TABLE ops_imports (shop TEXT NOT NULL, plan_id TEXT NOT NULL, plan_hash TEXT NOT NULL, body TEXT NOT NULL,
  state TEXT NOT NULL CHECK (state IN ('dry_run','applied','expired')), created_by TEXT NOT NULL, created_at INTEGER NOT NULL,
  PRIMARY KEY (shop, plan_id));
CREATE TABLE ops_cards (shop TEXT NOT NULL, serial INTEGER NOT NULL CHECK (serial BETWEEN 1 AND 100), code_hash TEXT NOT NULL,
  code_last4 TEXT NOT NULL, synthetic INTEGER NOT NULL, state TEXT NOT NULL CHECK (state IN
  ('ready','reserved','awaiting_shipment','shipped','activated','lost_cancelled','in_review')), prev_state TEXT,
  order_ref TEXT, customer_ref TEXT, version INTEGER NOT NULL DEFAULT 1, updated_at INTEGER NOT NULL, PRIMARY KEY (shop, serial));
CREATE UNIQUE INDEX ops_cards_one_per_customer ON ops_cards(shop, customer_ref)
  WHERE customer_ref IS NOT NULL AND state <> 'lost_cancelled';
CREATE UNIQUE INDEX ops_cards_one_per_order ON ops_cards(shop, order_ref) WHERE order_ref IS NOT NULL AND state <> 'lost_cancelled';
CREATE TABLE ops_audit (id INTEGER PRIMARY KEY AUTOINCREMENT, shop TEXT NOT NULL, at INTEGER NOT NULL, actor TEXT NOT NULL,
  role TEXT, action TEXT NOT NULL, target TEXT, allowed INTEGER NOT NULL, detail TEXT);
"""
TRIGGERS = (
    "CREATE TRIGGER ops_audit_no_update BEFORE UPDATE ON ops_audit BEGIN SELECT RAISE(ABORT, 'audit is append-only'); END",
    "CREATE TRIGGER ops_audit_no_delete BEFORE DELETE ON ops_audit BEGIN SELECT RAISE(ABORT, 'audit is append-only'); END",
)


def _v1(db):
    for stmt in [s for s in V1.split(";") if s.strip()]:
        db.execute(stmt)
    for t in TRIGGERS:
        db.execute(t)


MIGRATIONS = Migrator("opsadmin", [(1, "V8.7 owner operations store", _v1), (2, "V9.0 sessions, key expiry, second step", SA.SCHEMA),
                                  (3, "V9.1 known sign-in addresses", SA.SCHEMA_V91)])
AUTH_AUDIT_MAX = 20                          # audit rows for rejected tokens per 15 minutes, so a flood can't fill the disk


class OpsError(Exception):
    status = 400

    def __init__(self, code, message="", fields=None):
        super().__init__(f"{code}: {message}" if message else code)
        self.code, self.message, self.fields = code, message, fields or {}


class Unauthorized(OpsError):
    status = 401


class Forbidden(OpsError):
    status = 403


class NotFound(OpsError):
    status = 404


class Stale(OpsError):
    status = 409


class Invalid(OpsError):
    status = 422


class TooMany(OpsError):
    status = 429


class ActivationDisabled(OpsError):
    status = 423


_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE = re.compile(r"\+?\d[\d\s().-]{7,}\d")
_CODE = re.compile(r"\bDEMO-[A-Z0-9]{4}-[A-Z0-9]{4}-[A-Z0-9]{4}\b")


def redact(value):
    """Mask emails, phone numbers and card codes in anything that goes to the audit log or an error."""
    if isinstance(value, dict):
        return {k: ("[redacted]" if k in ("token", "code", "phone", "email") else redact(v)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(v) for v in value]
    if isinstance(value, str):
        v = _CODE.sub("DEMO-****-****-****", value)
        v = _EMAIL.sub("[email]", v)
        return _PHONE.sub("[phone]", v)
    return value


def _hash(token):
    return hashlib.sha256(("ardora-ops:" + token).encode()).hexdigest()


def synthetic_code(serial):
    """Synthetic, clearly marked demo code (never a real activation code)."""
    h = hmac.new(DEMO_CODE_SEED, str(serial).encode(), hashlib.sha256).hexdigest().upper()
    return f"DEMO-{h[0:4]}-{h[4:8]}-{h[8:12]}"


def mask_code(last4):
    return "DEMO-••••-••••-" + last4


def _money_or_none(v, field):
    if v is None or v == "":
        return None
    try:
        return PF.fmt(PF.money(v, field))
    except PF.ProfitError as e:
        raise Invalid("invalid_value", e.message, {field: e.message})


def _date_or_none(v, field):
    if v in (None, ""):
        return None
    if not isinstance(v, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
        raise Invalid("invalid_value", "date must be YYYY-MM-DD", {field: "YYYY-MM-DD"})
    try:
        date.fromisoformat(v)
    except ValueError:
        raise Invalid("invalid_value", "not a real date", {field: "not a real date"})
    return v


def diff(old, new):
    keys = sorted(set(old) | set(new))
    return [{"field": k, "before": old.get(k), "after": new.get(k)} for k in keys if old.get(k) != new.get(k)]


class OpsStore:
    def __init__(self, path, shop, clock=time.time, env="development", secret_key=None):
        if not isinstance(shop, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]*\.myshopify\.com", shop):
            raise ValueError("shop must be a *.myshopify.com domain")
        self.path, self.shop, self.clock, self.env = path, shop, clock, env
        self.auth = SA.StaffAuth(self, secret_key)
        self._rejects = (0, 0)
        db = connect(path)
        MIGRATIONS.apply(db, clock=clock)
        db.close()

    # ------------------------------------------------------------------ plumbing
    def _now(self):
        return int(self.clock())

    def _db(self):
        return connect(self.path)

    def _tx(self, fn):
        db = self._db()
        try:
            db.execute("BEGIN IMMEDIATE")
            out = fn(db)
            db.execute("COMMIT")
            return out
        except Exception:
            db.execute("ROLLBACK")
            raise
        finally:
            db.close()

    def _gtx(self, who, action, target, fn):
        """Transaction whose refusal is still audited (the refusal row is written after the rollback)."""
        try:
            return self._tx(fn)
        except (Forbidden, Unauthorized):
            raise
        except sqlite3.IntegrityError:
            self._audit_alone(who, action, target, False, {"reason": "conflict"})
            raise Stale("conflict", "conflicting change; reload")
        except OpsError as e:
            self._audit_alone(who, action, target, False, {"reason": e.code, "fields": e.fields})
            raise

    def _read(self, fn):
        db = self._db()
        try:
            return fn(db)
        finally:
            db.close()

    def _audit(self, db, who, action, target, allowed, detail=None):
        actor, role = (who or ("unauthenticated", None))
        db.execute("INSERT INTO ops_audit(shop,at,actor,role,action,target,allowed,detail) VALUES (?,?,?,?,?,?,?,?)",
                   (self.shop, self._now(), actor, role, action, target, 1 if allowed else 0,
                    json.dumps(redact(detail), sort_keys=True) if detail is not None else None))

    def _audit_alone(self, who, action, target, allowed, detail=None):
        db = self._db()
        try:
            self._audit(db, who, action, target, allowed, detail)
        finally:
            db.close()

    # ------------------------------------------------------------------ staff and auth
    def bootstrap_owner(self, staff_id="owner-demo"):
        """First owner of an empty shop (local setup only). Returns the token once; only its hash is stored."""
        def tx(db):
            if db.execute("SELECT 1 FROM ops_staff WHERE shop=?", (self.shop,)).fetchone():
                raise Forbidden("already_bootstrapped", "staff already exists for this shop")
            token = SA.KEY_PREFIX + secrets.token_urlsafe(32)
            db.execute("INSERT INTO ops_staff(shop,staff_id,role,token_hash,created_at,key_expires_at) VALUES (?,?,?,?,?,?)",
                       (self.shop, staff_id, "owner", _hash(token), self._now(), self._now() + SA.KEY_DAYS * 86400))
            self._audit(db, (staff_id, "owner"), "staff.bootstrap", staff_id, True)
            return token
        return self._tx(tx)

    def add_staff(self, token, staff_id, role):
        who = self.authenticate(token)
        if role not in ROLES:
            raise Invalid("invalid_role", "owner, operator or viewer")
        if not re.fullmatch(r"[a-z][a-z0-9-]{2,40}", staff_id or "") or staff_id.startswith(("customer", "gid")):
            raise Invalid("invalid_staff_id", "staff ids are lowercase names; customer accounts can't be staff")
        self._require(who, "staff", "staff.add", staff_id)

        def tx(db):
            token2 = SA.KEY_PREFIX + secrets.token_urlsafe(32)
            try:
                db.execute("INSERT INTO ops_staff(shop,staff_id,role,token_hash,created_at,key_expires_at) VALUES (?,?,?,?,?,?)",
                           (self.shop, staff_id, role, _hash(token2), self._now(), self._now() + SA.KEY_DAYS * 86400))
            except sqlite3.IntegrityError:
                raise Stale("exists", "staff id already exists")
            self._audit(db, who, "staff.add", staff_id, True, {"role": role})
            return token2
        return self._gtx(who, "staff.add", staff_id, tx)

    @staticmethod
    def key_hash(key):
        return _hash(key)

    def _reject(self, reason):
        win = self._now() // 900
        n = self._rejects[1] + 1 if self._rejects[0] == win else 1
        self._rejects = (win, n)
        if n <= AUTH_AUDIT_MAX:
            self._audit_alone(None, "auth", None, False, {"reason": reason, **({"note": "further rejects are not listed"}
                                                                             if n == AUTH_AUDIT_MAX else {})})
        raise Unauthorized("unauthorized", "login required")

    def authenticate(self, token):
        """A session (what the web server uses), or an unexpired access key for local tools. Production takes sessions only."""
        if not isinstance(token, str) or len(token) < 16:
            self._reject("missing_token")
        if token.startswith(SA.SESSION_PREFIX):
            return self.auth.session_owner(token) or self._reject("bad_or_ended_session")
        if self.env == "production":
            self._reject("access_key_outside_login")
        h, now = _hash(token), self._now()
        rows = self._read(lambda db: db.execute(
            "SELECT staff_id, role, token_hash, key_expires_at FROM ops_staff WHERE shop=? AND active=1", (self.shop,)).fetchall())
        for sid, role, th, expires in rows:
            if hmac.compare_digest(th, h) and expires > now:
                return sid, role
        self._reject("bad_or_expired_token")

    def _require(self, who, perm, action, target):
        if who[1] not in CAN[perm]:
            self._audit_alone(who, action, target, False, {"reason": "role"})
            raise Forbidden("forbidden", f"role {who[1]} can't do {action}")

    def whoami(self, token):
        sid, role = self.authenticate(token)
        return {"staff_id": sid, "role": role, "shop": self.shop,
                "can": sorted(p for p, roles in CAN.items() if role in roles)}

    # ------------------------------------------------------------------ products
    def _validate_product(self, data):
        unknown = set(data) - PRODUCT_FIELDS
        if unknown:
            raise Invalid("unknown_field", ", ".join(sorted(unknown)), {k: "unknown field" for k in unknown})
        d = dict(data)
        if d.get("kind") not in ("single", "set"):
            raise Invalid("invalid_value", "kind single or set", {"kind": "single or set"})
        for f in ("price_draft", "unit_cost", "packaging", "shipping"):
            d[f] = _money_or_none(d.get(f), f)
        if d.get("currency", "USD") != "USD":
            raise Invalid("invalid_currency", "costs are kept in USD; convert with a recorded rate first",
                          {"currency": "USD only"})
        d["currency"] = "USD"
        st = d.get("cost_status") or ("unknown" if d["unit_cost"] is None else "draft")
        if st not in COST_STATUSES:
            raise Invalid("invalid_value", "cost status", {"cost_status": "verified, draft or unknown"})
        if d["unit_cost"] is None and st != "unknown":
            raise Invalid("missing_cost", "no cost entered: status must stay unknown", {"cost_status": "unknown"})
        if d["unit_cost"] is not None and st == "unknown":
            st = "draft"
        d["cost_date"] = _date_or_none(d.get("cost_date"), "cost_date")
        d["cost_source"] = (d.get("cost_source") or "").strip()[:200] or None
        if st == "verified":
            if not d["cost_source"] or not d["cost_date"]:
                raise Invalid("verification_incomplete", "verified cost needs a source and a date",
                              {"cost_source": "required", "cost_date": "required"})
            if d["cost_date"] > datetime.fromtimestamp(self._now(), timezone.utc).date().isoformat():
                raise Invalid("invalid_value", "cost date is in the future", {"cost_date": "future"})
        d["cost_status"] = st
        stock = d.get("stock")
        if stock in ("", None):
            d["stock"] = None
        elif isinstance(stock, bool) or not isinstance(stock, int) or not 0 <= stock <= 1_000_000:
            raise Invalid("invalid_value", "stock 0..1000000", {"stock": "whole number"})
        img = d.get("image_status") or "missing"
        if img not in IMAGE_STATUSES:
            raise Invalid("invalid_value", "image status", {"image_status": ", ".join(IMAGE_STATUSES)})
        d["image_status"] = img
        d["name_ref"] = str(d.get("name_ref") or "")[:120]
        d["note"] = str(d.get("note") or "")[:500] or None
        return d

    def seed_catalog(self, token):
        """Load the 9 Selfnamed reference SKUs with the plan's UNAPPROVED scenario costs/prices as drafts."""
        who = self.authenticate(token)
        self._require(who, "edit", "catalog.seed", None)

        def tx(db):
            n = 0
            for sku, name, kind, cost, price in PF.SAMPLE_CATALOG:
                if db.execute("SELECT 1 FROM ops_products WHERE shop=? AND sku=?", (self.shop, sku)).fetchone():
                    continue
                d = self._validate_product({"name_ref": name, "kind": kind, "price_draft": price, "unit_cost": cost,
                                            "cost_status": "draft", "cost_source": "Previous price plan (scenario)",
                                            "currency": "USD", "packaging": None, "shipping": None, "stock": None,
                                            "image_status": "missing"})
                self._write_product(db, who, sku, sku, d, 1, "seed")
                n += 1
            self._audit(db, who, "catalog.seed", None, True, {"added": n})
            return n
        return self._tx(tx)

    def _write_product(self, db, who, sku, source_sku, d, version, reason):
        body = json.dumps(d, sort_keys=True)
        if version == 1:
            db.execute("INSERT INTO ops_products(shop,sku,source_sku,data,version,updated_at,updated_by) VALUES (?,?,?,?,?,?,?)",
                       (self.shop, sku, source_sku, body, 1, self._now(), who[0]))
        else:
            cur = db.execute("UPDATE ops_products SET data=?, version=?, updated_at=?, updated_by=? WHERE shop=? AND sku=? AND version=?",
                             (body, version, self._now(), who[0], self.shop, sku, version - 1))
            if cur.rowcount != 1:
                raise Stale("stale", "product changed meanwhile; reload")
        db.execute("INSERT INTO ops_history(shop,entity,key,version,state,data,actor,at,reason) VALUES (?,?,?,?,?,?,?,?,?)",
                   (self.shop, "product", sku, version, None, body, who[0], self._now(), reason))

    def _product_row(self, db, sku):
        r = db.execute("SELECT sku, source_sku, data, version, updated_at, updated_by FROM ops_products WHERE shop=? AND sku=?",
                       (self.shop, sku)).fetchone()
        if not r:
            raise NotFound("not_found", "unknown SKU")
        return {"sku": r[0], "source_sku": r[1], "version": r[3], "updated_at": r[4], "updated_by": r[5], **json.loads(r[2])}

    def products(self, token):
        who = self.authenticate(token)
        self._require(who, "view", "products.list", None)
        rows = self._read(lambda db: [self._product_row(db, s) for (s,) in db.execute(
            "SELECT sku FROM ops_products WHERE shop=? ORDER BY rowid", (self.shop,)).fetchall()])
        return rows

    def update_product(self, token, sku, changes, expected_version, reason=""):
        who = self.authenticate(token)
        self._require(who, "edit", "product.update", sku)
        if not isinstance(changes, dict) or not changes:
            raise Invalid("invalid_value", "no changes")
        if "source_sku" in changes or "sku" in changes:
            self._audit_alone(who, "product.update", sku, False, {"reason": "immutable_source_sku"})
            raise Forbidden("immutable_source_sku", "the Selfnamed source SKU and the SKU can't be changed")

        def tx(db):
            cur = self._product_row(db, sku)
            if cur["version"] != expected_version:
                self._audit(db, who, "product.update", sku, False, {"reason": "stale", "expected": expected_version,
                                                                   "current": cur["version"]})
                raise Stale("stale", f"product is at version {cur['version']}, you edited {expected_version}")
            old = {k: v for k, v in cur.items() if k in PRODUCT_FIELDS}
            merged = dict(old)
            merged.update(changes)
            if "unit_cost" in changes and changes["unit_cost"] in (None, "") and "cost_status" not in changes:
                merged["cost_status"] = "unknown"
            if ("unit_cost" in changes and "cost_status" not in changes and old.get("cost_status") == "verified"
                    and changes["unit_cost"] not in (None, "")):
                merged["cost_status"] = "draft"   # a new number is not verified until source/date are confirmed
            d = self._validate_product(merged)
            ch = diff(old, d)
            if not ch:
                return {"version": cur["version"], "changes": []}
            self._write_product(db, who, sku, cur["source_sku"], d, cur["version"] + 1, reason or "edit")
            self._audit(db, who, "product.update", sku, True, {"changes": ch, "version": cur["version"] + 1})
            return {"version": cur["version"] + 1, "changes": ch}
        return self._gtx(who, "product.update", sku, tx)

    def history(self, token, entity, key):
        who = self.authenticate(token)
        self._require(who, "view", "history", key)
        rows = self._read(lambda db: db.execute(
            "SELECT version, state, data, actor, at, reason FROM ops_history WHERE shop=? AND entity=? AND key=? ORDER BY version",
            (self.shop, entity, key)).fetchall())
        return [{"version": v, "state": s, "data": json.loads(d), "actor": a, "at": at, "reason": r}
                for v, s, d, a, at, r in rows]

    def rollback_product(self, token, sku, to_version, expected_version):
        who = self.authenticate(token)
        self._require(who, "rollback", "product.rollback", sku)

        def tx(db):
            cur = self._product_row(db, sku)
            if cur["version"] != expected_version:
                raise Stale("stale", "product changed meanwhile; reload")
            r = db.execute("SELECT data FROM ops_history WHERE shop=? AND entity='product' AND key=? AND version=?",
                           (self.shop, sku, to_version)).fetchone()
            if not r or to_version >= cur["version"]:
                raise NotFound("not_found", "no such earlier version")
            d = json.loads(r[0])
            old = {k: v for k, v in cur.items() if k in PRODUCT_FIELDS}
            self._write_product(db, who, sku, cur["source_sku"], d, cur["version"] + 1, f"rollback to v{to_version}")
            self._audit(db, who, "product.rollback", sku, True, {"to": to_version, "changes": diff(old, d)})
            return {"version": cur["version"] + 1, "changes": diff(old, d)}
        return self._gtx(who, "product.rollback", sku, tx)

    # ------------------------------------------------------------------ reward rules
    def _validate_rule(self, data):
        unknown = set(data) - RULE_FIELDS
        if unknown:
            raise Invalid("unknown_field", ", ".join(sorted(unknown)), {k: "unknown field" for k in unknown})
        d = dict(data)
        errs = {}
        if not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", str(d.get("month", ""))):
            errs["month"] = "YYYY-MM"
        aud = d.get("audience") or []
        if not isinstance(aud, list) or not aud or any(a not in AUDIENCES for a in aud):
            errs["audience"] = "member, founders and/or elite"
        if d.get("reward_type") not in REWARD_TYPES:
            errs["reward_type"] = ", ".join(REWARD_TYPES)
        if d.get("combine", "exclusive") not in COMBINE:
            errs["combine"] = ", ".join(COMBINE)
        d["combine"] = d.get("combine", "exclusive")
        for f in ("min_net_spend", "budget", "unit_cost"):
            try:
                d[f] = _money_or_none(d.get(f), f)
            except Invalid as e:
                errs.update(e.fields)
        q = d.get("quantity")
        if q in (None, ""):
            d["quantity"] = None
        elif isinstance(q, bool) or not isinstance(q, int) or not 1 <= q <= 100000:
            errs["quantity"] = "whole number 1..100000"
        rt = d.get("reward_type")
        if rt in ("physical_gift", "free_product") and not d.get("gift_sku"):
            errs["gift_sku"] = "required for a physical gift or free product"
        if rt == "points":
            p = d.get("points")
            if isinstance(p, bool) or not isinstance(p, int) or not 1 <= p <= 100000:
                errs["points"] = "whole number 1..100000"
        if rt in ("discount_pct", "discount_fixed"):
            try:
                if rt == "discount_pct":
                    PF.pct(d.get("discount_value"), "discount_value")
                else:
                    PF.money(d.get("discount_value"), "discount_value")
            except PF.ProfitError as e:
                errs["discount_value"] = e.message
        st = d.get("cost_status") or ("unknown" if d.get("unit_cost") is None else "draft")
        if st not in COST_STATUSES or (d.get("unit_cost") is None and st != "unknown"):
            errs["cost_status"] = "unknown when no cost is entered"
        d["cost_status"] = st
        for f in ("valid_from", "valid_to"):
            try:
                d[f] = _date_or_none(d.get(f), f)
            except Invalid as e:
                errs.update(e.fields)
        if d.get("valid_from") and d.get("valid_to") and d["valid_to"] < d["valid_from"]:
            errs["valid_to"] = "ends before it starts"
        d["title"] = str(d.get("title") or "")[:120]
        d["note"] = str(d.get("note") or "")[:500] or None
        if errs:
            raise Invalid("invalid_rule", "; ".join(f"{k}: {v}" for k, v in sorted(errs.items())), errs)
        return d

    @staticmethod
    def rule_decisions_pending(d):
        """What still needs the owner before this rule could even be approved in the demo."""
        out = []
        if d.get("min_net_spend") is None:
            out.append("minimum basket (E08)")
        if d.get("budget") is None:
            out.append("monthly budget (E08/F10)")
        if d.get("reward_type") in ("physical_gift", "free_product"):
            if d.get("quantity") is None:
                out.append("quantity / stock (F09)")
            if d.get("cost_status") != "verified":
                out.append("verified unit cost (F02)")
        if d.get("reward_type") == "points":
            out.append("point value (E06)")
        return out

    def _rule_row(self, db, rid):
        r = db.execute("SELECT rule_id, version, state, data, updated_at, updated_by, decided_by FROM ops_rules WHERE shop=? AND rule_id=?",
                       (self.shop, rid)).fetchone()
        if not r:
            raise NotFound("not_found", "unknown rule")
        d = json.loads(r[3])
        return {"rule_id": r[0], "version": r[1], "state": r[2], "data": d, "updated_at": r[4], "updated_by": r[5],
                "decided_by": r[6], "decisions_pending": self.rule_decisions_pending(d), "live": False}

    def _rule_history(self, db, who, rid, version, state, d, reason):
        db.execute("INSERT INTO ops_history(shop,entity,key,version,state,data,actor,at,reason) VALUES (?,?,?,?,?,?,?,?,?)",
                   (self.shop, "rule", rid, version, state, json.dumps(d, sort_keys=True), who[0], self._now(), reason))

    def save_rule(self, token, rule_id, data, expected_version=None):
        """Create (expected_version None) or edit a draft. Editing a pending/approved rule makes a new draft version;
        the approved version stays in history unchanged."""
        who = self.authenticate(token)
        self._require(who, "edit", "rule.save", rule_id)
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{2,40}", rule_id or ""):
            raise Invalid("invalid_rule_id", "lowercase letters, digits and dashes")
        try:
            d = self._validate_rule(data)
        except Invalid as e:
            self._audit_alone(who, "rule.save", rule_id, False, {"reason": e.code, "fields": e.fields})
            raise

        def tx(db):
            ex = db.execute("SELECT version, state, data FROM ops_rules WHERE shop=? AND rule_id=?", (self.shop, rule_id)).fetchone()
            if ex is None:
                if expected_version not in (None, 0):
                    raise Stale("stale", "rule does not exist yet")
                db.execute("INSERT INTO ops_rules(shop,rule_id,version,state,data,updated_at,updated_by) VALUES (?,?,?,?,?,?,?)",
                           (self.shop, rule_id, 1, "draft", json.dumps(d, sort_keys=True), self._now(), who[0]))
                db.execute("INSERT INTO ops_rule_usage(shop,rule_id) VALUES (?,?)", (self.shop, rule_id))
                self._rule_history(db, who, rule_id, 1, "draft", d, "create")
                self._audit(db, who, "rule.save", rule_id, True, {"version": 1, "created": True})
                return {"version": 1, "state": "draft", "changes": diff({}, d)}
            ver, state, old = ex[0], ex[1], json.loads(ex[2])
            if expected_version != ver:
                self._audit(db, who, "rule.save", rule_id, False, {"reason": "stale"})
                raise Stale("stale", f"rule is at version {ver}")
            nv = ver + 1
            cur = db.execute("UPDATE ops_rules SET version=?, state='draft', data=?, updated_at=?, updated_by=?, decided_by=NULL "
                             "WHERE shop=? AND rule_id=? AND version=?",
                             (nv, json.dumps(d, sort_keys=True), self._now(), who[0], self.shop, rule_id, ver))
            if cur.rowcount != 1:
                raise Stale("stale", "rule changed meanwhile")
            self._rule_history(db, who, rule_id, nv, "draft", d, "edit" if state == "draft" else f"new draft after {state}")
            self._audit(db, who, "rule.save", rule_id, True, {"version": nv, "from_state": state, "changes": diff(old, d)})
            return {"version": nv, "state": "draft", "changes": diff(old, d)}
        return self._gtx(who, "rule.save", rule_id, tx)

    def _rule_transition(self, token, rule_id, expected_version, perm, action, allowed_from, to_state, check=None):
        who = self.authenticate(token)
        self._require(who, perm, action, rule_id)

        def tx(db):
            r = self._rule_row(db, rule_id)
            if r["version"] != expected_version:
                raise Stale("stale", f"rule is at version {r['version']}")
            if r["state"] not in allowed_from:
                raise Invalid("invalid_state", f"rule is {r['state']}")
            if check:
                check(r, who)
            db.execute("UPDATE ops_rules SET state=?, decided_by=? WHERE shop=? AND rule_id=? AND version=?",
                       (to_state, who[0] if perm == "approve" else None, self.shop, rule_id, expected_version))
            db.execute("UPDATE ops_history SET state=? WHERE shop=? AND entity='rule' AND key=? AND version=?",
                       (to_state, self.shop, rule_id, expected_version))
            self._audit(db, who, action, rule_id, True, {"version": expected_version, "state": to_state})
            return {"version": expected_version, "state": to_state}
        return self._gtx(who, action, rule_id, tx)

    def submit_rule(self, token, rule_id, expected_version):
        return self._rule_transition(token, rule_id, expected_version, "submit", "rule.submit", ("draft",), "pending")

    def approve_rule_demo(self, token, rule_id, expected_version):
        """Owner approval in the demo only. Refused while owner decisions are pending or by the person who drafted it."""
        def check(r, who):
            if r["decisions_pending"]:
                raise Invalid("decisions_pending", "; ".join(r["decisions_pending"]))
            if r["updated_by"] == who[0] and self.env == "production":
                raise Forbidden("four_eyes", "the author can't approve their own rule")
        return self._rule_transition(token, rule_id, expected_version, "approve", "rule.approve_demo", ("pending",),
                                     "approved_demo", check)

    def reject_rule(self, token, rule_id, expected_version):
        return self._rule_transition(token, rule_id, expected_version, "approve", "rule.reject", ("pending",), "rejected")

    def activate_rule(self, token, rule_id):
        who = self.authenticate(token)
        self._audit_alone(who, "rule.activate", rule_id, False, {"reason": "activation_disabled"})
        raise ActivationDisabled("activation_disabled",
                                 "real activation is disabled: owner decisions and a real Shopify integration are required")

    def rollback_rule(self, token, rule_id, to_version, expected_version):
        """Copy an earlier version into a new draft (forward-only)."""
        who = self.authenticate(token)
        self._require(who, "rollback", "rule.rollback", rule_id)
        hist = self._read(lambda db: db.execute(
            "SELECT data FROM ops_history WHERE shop=? AND entity='rule' AND key=? AND version=?",
            (self.shop, rule_id, to_version)).fetchone())
        if not hist:
            raise NotFound("not_found", "no such version")
        return self.save_rule(token, rule_id, json.loads(hist[0]), expected_version)

    def rules(self, token):
        who = self.authenticate(token)
        self._require(who, "view", "rules.list", None)

        def q(db):
            out = []
            for (rid,) in db.execute("SELECT rule_id FROM ops_rules WHERE shop=? ORDER BY rule_id", (self.shop,)).fetchall():
                r = self._rule_row(db, rid)
                u = db.execute("SELECT used_qty, used_cents FROM ops_rule_usage WHERE shop=? AND rule_id=?", (self.shop, rid)).fetchone()
                r["usage"] = {"qty": u[0], "usd": PF.fmt(u[1])}
                out.append(r)
            return out
        return self._read(q)

    def approval_queue(self, token):
        return [r for r in self.rules(token) if r["state"] == "pending"]

    def reserve_reward(self, token, rule_id, qty=1):
        """Simulated use of an approved_demo rule's stock and budget: one conditional UPDATE, no overspend."""
        who = self.authenticate(token)
        self._require(who, "cards", "rule.reserve_sim", rule_id)
        if isinstance(qty, bool) or not isinstance(qty, int) or not 1 <= qty <= 100:
            raise Invalid("invalid_value", "qty 1..100")

        def tx(db):
            r = self._rule_row(db, rule_id)
            if r["state"] != "approved_demo":
                raise Invalid("not_approved", "only approved demo rules can be simulated")
            d = r["data"]
            unit = PF.money(d["unit_cost"]) if d.get("unit_cost") else 0
            limit_q = d.get("quantity") if d.get("quantity") is not None else -1
            budget = PF.money(d["budget"]) if d.get("budget") else -1
            cur = db.execute(
                "UPDATE ops_rule_usage SET used_qty=used_qty+?, used_cents=used_cents+? WHERE shop=? AND rule_id=? "
                "AND (?<0 OR used_qty+?<=?) AND (?<0 OR used_cents+?<=?)",
                (qty, unit * qty, self.shop, rule_id, limit_q, qty, limit_q, budget, unit * qty, budget))
            if cur.rowcount != 1:
                raise Stale("exhausted", "stock or budget would be exceeded")
            self._audit(db, who, "rule.reserve_sim", rule_id, True, {"qty": qty})
            u = db.execute("SELECT used_qty, used_cents FROM ops_rule_usage WHERE shop=? AND rule_id=?", (self.shop, rule_id)).fetchone()
            return {"used_qty": u[0], "used_usd": PF.fmt(u[1])}
        return self._gtx(who, "rule.reserve_sim", rule_id, tx)

    # ------------------------------------------------------------------ CSV import
    CSV_COLUMNS = ("sku", "unit_cost", "currency", "unit", "cost_status", "cost_source", "cost_date", "packaging", "shipping")

    def import_dry_run(self, token, text):
        who = self.authenticate(token)
        self._require(who, "edit", "import.dry_run", None)
        if not isinstance(text, str) or len(text) > 200_000:
            raise Invalid("invalid_csv", "CSV text up to 200 KB")
        reader = csv.DictReader(io.StringIO(text))
        cols = [c.strip() for c in (reader.fieldnames or [])]
        missing = [c for c in ("sku", "unit_cost", "currency", "unit") if c not in cols]
        extra = [c for c in cols if c not in self.CSV_COLUMNS]
        if missing or extra:
            raise Invalid("invalid_csv", f"missing columns {missing}, unknown columns {extra}",
                          {"columns": "sku, unit_cost, currency, unit (+ cost_status, cost_source, cost_date, packaging, shipping)"})
        current = {p["sku"]: p for p in self._read(lambda db: [self._product_row(db, s) for (s,) in db.execute(
            "SELECT sku FROM ops_products WHERE shop=?", (self.shop,)).fetchall()])}
        valid, invalid, seen = [], [], set()
        for n, raw in enumerate(reader, start=2):
            row = {k.strip(): (v or "").strip() for k, v in raw.items() if k}
            errs = []
            sku = row.get("sku", "")
            if sku in seen:
                errs.append("duplicate SKU in file")
            seen.add(sku)
            if sku not in current:
                errs.append("unknown SKU (import never creates products)")
            if row.get("currency") != "USD":
                errs.append("currency must be USD (convert first and note the rate in cost_source)")
            if row.get("unit") not in ("each", "unit"):
                errs.append("unit must be 'each' (per single item)")
            change = {}
            for f in ("unit_cost", "packaging", "shipping"):
                if f in row and row[f] != "":
                    try:
                        change[f] = PF.fmt(PF.money(row[f], f))
                    except PF.ProfitError as e:
                        errs.append(f"{f}: {e.message}")
            if "unit_cost" not in change:
                errs.append("unit_cost is empty (a missing cost is not imported as 0)")
            for f in ("cost_status", "cost_source", "cost_date"):
                if row.get(f):
                    change[f] = row[f]
            if not errs:
                merged = {k: v for k, v in current[sku].items() if k in PRODUCT_FIELDS}
                merged.update(change)
                if "cost_status" not in change and merged.get("cost_status") == "verified":
                    merged["cost_status"] = "draft"
                try:
                    d = self._validate_product(merged)
                    old = {k: v for k, v in current[sku].items() if k in PRODUCT_FIELDS}
                    valid.append({"line": n, "sku": sku, "base_version": current[sku]["version"], "data": d,
                                  "diff": diff(old, d)})
                except Invalid as e:
                    errs.append(e.message)
            if errs:
                invalid.append({"line": n, "sku": sku, "errors": errs})
        body = {"valid": valid, "invalid": invalid}
        plan_hash = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
        plan_id = secrets.token_hex(8)

        def tx(db):
            db.execute("INSERT INTO ops_imports(shop,plan_id,plan_hash,body,state,created_by,created_at) VALUES (?,?,?,?,?,?,?)",
                       (self.shop, plan_id, plan_hash, json.dumps(body, sort_keys=True), "dry_run", who[0], self._now()))
            self._audit(db, who, "import.dry_run", plan_id, True, {"valid": len(valid), "invalid": len(invalid)})
        self._tx(tx)
        return {"plan_id": plan_id, "plan_hash": plan_hash, "valid": valid, "invalid": invalid,
                "applies": sum(1 for v in valid if v["diff"])}

    def import_apply(self, token, plan_id, plan_hash):
        who = self.authenticate(token)
        self._require(who, "import_apply", "import.apply", plan_id)

        def tx(db):
            r = db.execute("SELECT plan_hash, body, state, created_at FROM ops_imports WHERE shop=? AND plan_id=?",
                           (self.shop, plan_id)).fetchone()
            if not r:
                raise NotFound("not_found", "run a dry run first")
            if r[2] != "dry_run":
                raise Stale("already_applied", "this import was already applied")
            if not hmac.compare_digest(r[0], plan_hash or ""):
                raise Stale("plan_changed", "plan hash does not match the dry run you reviewed")
            if self._now() - r[3] > 3600:
                raise Stale("plan_expired", "dry run older than 1 hour; run it again")
            body = json.loads(r[1])
            applied = 0
            for v in body["valid"]:
                if not v["diff"]:
                    continue
                cur = self._product_row(db, v["sku"])
                if cur["version"] != v["base_version"]:
                    raise Stale("stale", f"{v['sku']} changed after the dry run; run it again")
                self._write_product(db, who, v["sku"], cur["source_sku"], v["data"], cur["version"] + 1, f"csv import {plan_id}")
                applied += 1
            db.execute("UPDATE ops_imports SET state='applied' WHERE shop=? AND plan_id=?", (self.shop, plan_id))
            self._audit(db, who, "import.apply", plan_id, True, {"applied": applied, "skipped_invalid": len(body["invalid"])})
            return {"applied": applied, "skipped_invalid": len(body["invalid"])}
        return self._gtx(who, "import.apply", plan_id, tx)

    # ------------------------------------------------------------------ Founders card pool (synthetic)
    def card_pool_create(self, token, size=100):
        who = self.authenticate(token)
        self._require(who, "cards_owner", "cards.pool_create", None)
        if not isinstance(size, int) or not 1 <= size <= 100:
            raise Invalid("invalid_value", "1..100")

        def tx(db):
            if db.execute("SELECT 1 FROM ops_cards WHERE shop=?", (self.shop,)).fetchone():
                raise Stale("exists", "pool already exists")
            for s in range(1, size + 1):
                code = synthetic_code(s)
                db.execute("INSERT INTO ops_cards(shop,serial,code_hash,code_last4,synthetic,state,updated_at) VALUES (?,?,?,?,1,'ready',?)",
                           (self.shop, s, _hash(code), code[-4:], self._now()))
            self._audit(db, who, "cards.pool_create", None, True, {"size": size, "synthetic": True})
            return size
        return self._gtx(who, "cards.pool_create", None, tx)

    def _card(self, db, serial):
        r = db.execute("SELECT serial, code_last4, synthetic, state, prev_state, order_ref, customer_ref, version, updated_at "
                       "FROM ops_cards WHERE shop=? AND serial=?", (self.shop, serial)).fetchone()
        if not r:
            raise NotFound("not_found", "unknown serial")
        return dict(zip(("serial", "code_last4", "synthetic", "state", "prev_state", "order_ref", "customer_ref", "version",
                         "updated_at"), r))

    @staticmethod
    def _card_view(c, reveal_refs=False):
        return {"serial": f"{c['serial']:03d}/100", "n": c["serial"], "code": mask_code(c["code_last4"]),
                "synthetic": bool(c["synthetic"]), "state": c["state"], "version": c["version"],
                "order_ref": c["order_ref"] if reveal_refs else (("…" + c["order_ref"][-4:]) if c["order_ref"] else None),
                "customer_ref": c["customer_ref"] if reveal_refs else (("…" + c["customer_ref"][-4:]) if c["customer_ref"] else None)}

    def cards(self, token):
        who = self.authenticate(token)
        self._require(who, "view", "cards.list", None)
        rows = self._read(lambda db: [self._card(db, s) for (s,) in db.execute(
            "SELECT serial FROM ops_cards WHERE shop=? ORDER BY serial", (self.shop,)).fetchall()])
        counts = {s: 0 for s in CARD_STATES}
        for c in rows:
            counts[c["state"]] += 1
        return {"cards": [self._card_view(c, reveal_refs=who[1] == "owner") for c in rows], "counts": counts,
                "capacity": 100, "synthetic_only": True}

    def card_reserve(self, token, order_ref, customer_ref, phone_verified):
        who = self.authenticate(token)
        self._require(who, "cards", "cards.reserve", order_ref)
        for f, v in (("order_ref", order_ref), ("customer_ref", customer_ref)):
            if not isinstance(v, str) or not re.fullmatch(r"[A-Za-z0-9_-]{3,40}", v):
                raise Invalid("invalid_value", f"{f}: letters, digits, - and _")
        if phone_verified is not True:
            self._audit_alone(who, "cards.reserve", order_ref, False, {"reason": "phone_not_verified"})
            raise Invalid("phone_not_verified", "a verified phone (mock flag here) is required")

        def tx(db):
            if db.execute("SELECT 1 FROM ops_cards WHERE shop=? AND customer_ref=? AND state<>'lost_cancelled'",
                          (self.shop, customer_ref)).fetchone():
                raise Stale("one_card_rule", "this customer already holds a card")
            if db.execute("SELECT 1 FROM ops_cards WHERE shop=? AND order_ref=? AND state<>'lost_cancelled'",
                          (self.shop, order_ref)).fetchone():
                raise Stale("order_has_card", "this order already has a card")
            r = db.execute("SELECT serial, version FROM ops_cards WHERE shop=? AND state='ready' ORDER BY serial LIMIT 1",
                           (self.shop,)).fetchone()
            if not r:
                raise Stale("pool_full", "no ready card left (100 cap)")
            cur = db.execute("UPDATE ops_cards SET state='reserved', order_ref=?, customer_ref=?, version=version+1, updated_at=? "
                             "WHERE shop=? AND serial=? AND state='ready' AND version=?",
                             (order_ref, customer_ref, self._now(), self.shop, r[0], r[1]))
            if cur.rowcount != 1:
                raise Stale("stale", "card taken meanwhile; retry")
            self._audit(db, who, "cards.reserve", f"{r[0]:03d}", True, {"order": order_ref})
            return self._card_view(self._card(db, r[0]))
        return self._gtx(who, "cards.reserve", order_ref, tx)

    def card_assign(self, token, serial, customer_ref):
        """Explicit assignment is only for a READY card. A reserved number is never moved to another customer."""
        who = self.authenticate(token)
        self._require(who, "cards", "cards.assign", str(serial))

        def tx(db):
            c = self._card(db, serial)
            if c["state"] != "ready":
                self._audit(db, who, "cards.assign", f"{serial:03d}", False, {"reason": "not_ready", "state": c["state"]})
                raise Stale("not_ready", f"card is {c['state']}; release it first (owner)")
            return {"ok": True}
        return self._gtx(who, "cards.assign", str(serial), tx)

    def card_advance(self, token, serial, expected_version):
        who = self.authenticate(token)
        self._require(who, "cards", "cards.advance", str(serial))

        def tx(db):
            c = self._card(db, serial)
            if c["version"] != expected_version:
                raise Stale("stale", "card changed meanwhile")
            nxt = CARD_FLOW.get(c["state"])
            if not nxt:
                raise Invalid("invalid_state", f"can't advance from {c['state']}")
            db.execute("UPDATE ops_cards SET state=?, version=version+1, updated_at=? WHERE shop=? AND serial=? AND version=?",
                       (nxt, self._now(), self.shop, serial, expected_version))
            self._audit(db, who, "cards.advance", f"{serial:03d}", True, {"from": c["state"], "to": nxt})
            return self._card_view(self._card(db, serial))
        return self._gtx(who, "cards.advance", str(serial), tx)

    def card_activate(self, token, serial, customer_ref, code):
        """Simulated activation by the customer who holds the card. Synthetic codes are refused in production."""
        who = self.authenticate(token)
        self._require(who, "cards", "cards.activate_sim", str(serial))

        def tx(db):
            c = self._card(db, serial)
            if c["synthetic"] and self.env == "production":
                raise Forbidden("synthetic_code", "demo codes never activate in production")
            if c["state"] != "shipped":
                raise Invalid("invalid_state", f"card is {c['state']}")
            if c["customer_ref"] != customer_ref:
                db.execute("UPDATE ops_cards SET prev_state=state, state='in_review', version=version+1, updated_at=? "
                           "WHERE shop=? AND serial=?", (self._now(), self.shop, serial))
                self._audit(db, who, "cards.activate_sim", f"{serial:03d}", False, {"reason": "wrong_customer"})
                return {"result": "in_review", "reason": "wrong_customer"}
            row = db.execute("SELECT code_hash FROM ops_cards WHERE shop=? AND serial=?", (self.shop, serial)).fetchone()
            if not isinstance(code, str) or not hmac.compare_digest(row[0], _hash(code.strip().upper())):
                self._audit(db, who, "cards.activate_sim", f"{serial:03d}", False, {"reason": "bad_code"})
                return {"result": "refused", "reason": "bad_code"}
            db.execute("UPDATE ops_cards SET state='activated', version=version+1, updated_at=? WHERE shop=? AND serial=?",
                       (self._now(), self.shop, serial))
            self._audit(db, who, "cards.activate_sim", f"{serial:03d}", True)
            return {"result": "activated"}
        return self._gtx(who, "cards.activate_sim", str(serial), tx)

    def card_release(self, token, serial, expected_version, reason):
        """Owner only: reserved / awaiting_shipment -> ready, clears order and customer."""
        who = self.authenticate(token)
        self._require(who, "cards_owner", "cards.release", str(serial))
        if not reason or len(str(reason)) < 5:
            raise Invalid("reason_required", "write why the card is released")

        def tx(db):
            c = self._card(db, serial)
            if c["version"] != expected_version:
                raise Stale("stale", "card changed meanwhile")
            if c["state"] not in ("reserved", "awaiting_shipment"):
                raise Invalid("invalid_state", f"can't release a {c['state']} card")
            db.execute("UPDATE ops_cards SET state='ready', order_ref=NULL, customer_ref=NULL, version=version+1, updated_at=? "
                       "WHERE shop=? AND serial=? AND version=?", (self._now(), self.shop, serial, expected_version))
            self._audit(db, who, "cards.release", f"{serial:03d}", True, {"reason": str(reason)[:200]})
            return self._card_view(self._card(db, serial))
        return self._gtx(who, "cards.release", str(serial), tx)

    def card_flag(self, token, serial, expected_version, to, reason):
        """Owner: mark lost/cancelled or put in review; resolve review back to the previous state.
        Replacement and reactivation rules are NOT approved (D04): no new card is issued automatically."""
        who = self.authenticate(token)
        self._require(who, "cards_owner", "cards.flag", str(serial))
        if to not in ("lost_cancelled", "in_review", "resolve"):
            raise Invalid("invalid_value", "lost_cancelled, in_review or resolve")

        def tx(db):
            c = self._card(db, serial)
            if c["version"] != expected_version:
                raise Stale("stale", "card changed meanwhile")
            if to == "resolve":
                if c["state"] != "in_review" or not c["prev_state"]:
                    raise Invalid("invalid_state", "card is not in review")
                new, prev = c["prev_state"], None
            else:
                if c["state"] in ("lost_cancelled", "ready", "activated") and to == "lost_cancelled":
                    raise Invalid("invalid_state", f"can't cancel a {c['state']} card here")
                if c["state"] == "in_review" and to == "in_review":
                    raise Invalid("invalid_state", "already in review")
                new, prev = to, c["state"]
            db.execute("UPDATE ops_cards SET state=?, prev_state=?, version=version+1, updated_at=? WHERE shop=? AND serial=?",
                       (new, prev, self._now(), self.shop, serial))
            self._audit(db, who, "cards.flag", f"{serial:03d}", True, {"to": new, "reason": str(reason or "")[:200]})
            out = self._card_view(self._card(db, serial))
            if new == "lost_cancelled":
                out["replacement"] = "rule_pending_owner_decision (D04)"
            return out
        return self._gtx(who, "cards.flag", str(serial), tx)

    # ------------------------------------------------------------------ audit, export, report
    def audit_log(self, token, limit=200):
        who = self.authenticate(token)
        self._require(who, "view", "audit.list", None)
        rows = self._read(lambda db: db.execute(
            "SELECT id, at, actor, role, action, target, allowed, detail FROM ops_audit WHERE shop=? ORDER BY id DESC LIMIT ?",
            (self.shop, min(int(limit), 1000))).fetchall())
        return [{"id": i, "at": a, "actor": ac, "role": ro, "action": act, "target": t, "allowed": bool(al),
                 "detail": json.loads(d) if d else None} for i, a, ac, ro, act, t, al, d in rows]

    def snapshot(self, token):
        """JSON settings snapshot without personal data (card customer/order refs are left out)."""
        who = self.authenticate(token)
        self._require(who, "export", "export.snapshot", None)
        prods = self.products(token)
        rules = self.rules(token)
        cards = self.cards(token)
        snap = {"format": "ardora-ops-snapshot/1", "shop": self.shop, "created_at": self._now(), "environment": self.env,
                "products": prods, "rules": rules,
                "cards": [{"serial": c["serial"], "state": c["state"], "synthetic": c["synthetic"]} for c in cards["cards"]],
                "card_counts": cards["counts"], "note": "No personal data. Costs and prices are drafts unless verified."}
        body = json.dumps(snap, sort_keys=True)
        snap["sha256"] = hashlib.sha256(body.encode()).hexdigest()
        self._audit_alone(who, "export.snapshot", None, True, {"sha256": snap["sha256"][:16]})
        return snap

    def report_html(self, token, profit_settings=None):
        who = self.authenticate(token)
        self._require(who, "export", "export.report", None)
        prods, rules, cards = self.products(token), self.rules(token), self.cards(token)
        base = {"payment_pct": "2.9", "payment_fixed": "0.30", "shipping_cost_per_shipment": "10.15"}
        base.update(profit_settings or {})
        e = html.escape
        rows = []
        for p in prods:
            try:
                r = PF.calculate(dict(base, lines=[{"sku": p["sku"], "qty": 1, "price": p["price_draft"] or "0",
                                                    "unit_cost": p["unit_cost"], "cost_status": p["cost_status"]}]))
                c, m = r["usd"].get("contribution") or "N/A", r["margin_pct"] or "N/A"
            except PF.ProfitError as ex:
                c, m = "invalid", e(ex.message)
            rows.append(f"<tr><td>{e(p['sku'])}</td><td>{e(p['name_ref'])}</td><td>{e(p['kind'])}</td>"
                        f"<td>{e(p['unit_cost'] or 'unknown')}</td><td>{e(p['cost_status'])}</td>"
                        f"<td>{e(p['price_draft'] or '-')}</td><td>{e(c)}</td><td>{e(m)}</td><td>{e(p['image_status'])}</td></tr>")
        rrows = "".join(f"<tr><td>{e(r['rule_id'])}</td><td>{e(r['data'].get('month', ''))}</td><td>{e(r['state'])}</td>"
                        f"<td>{e(', '.join(r['decisions_pending']) or '-')}</td></tr>" for r in rules)
        crow = "".join(f"<li>{e(k)}: {v}</li>" for k, v in cards["counts"].items())
        when = datetime.fromtimestamp(self._now(), timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        self._audit_alone(who, "export.report", None, True)
        return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="robots" content="noindex,nofollow">
<title>Ardora operations report</title><style>body{{font:14px/1.5 system-ui,sans-serif;color:#1a1a1a;max-width:1000px;margin:24px auto;padding:0 16px}}
table{{border-collapse:collapse;width:100%;margin:12px 0}}td,th{{border:1px solid #d5ccbf;padding:4px 6px;text-align:left}}th{{background:#f4efe6}}
.warn{{background:#fff6e0;border:1px solid #d7b98a;padding:8px}}</style></head><body>
<h1>Ardora operations report</h1><p>{e(self.shop)} · {when} · local simulation</p>
<p class="warn">Draft numbers. Costs marked draft/unknown are not invoices; prices are not approved; no rule is live.
Per-unit contribution uses example fees (2.9% + $0.30) and $10.15 shipping, single item orders.</p>
<h2>Catalog and unit contribution</h2><table><tr><th>SKU</th><th>Supplier reference</th><th>Kind</th><th>Cost</th><th>Status</th>
<th>Draft price</th><th>Contribution</th><th>Margin %</th><th>Images</th></tr>{''.join(rows)}</table>
<h2>Reward rules</h2><table><tr><th>Rule</th><th>Month</th><th>State</th><th>Owner decisions pending</th></tr>{rrows}</table>
<h2>Founders card pool (synthetic)</h2><ul>{crow}</ul></body></html>"""
