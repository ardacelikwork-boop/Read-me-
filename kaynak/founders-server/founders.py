"""
Ardora Founders 100: reference membership service (prototype, standard library only). Version V8.2.

V8.2 (owner sprint 2026-12-17 evening):
  * activation numbers waiting for the printer are stored ENCRYPTED (seal/unseal, key PRINT_KEY from the server
    environment), never as clear text; the physical card carries no name, the digital card shows the account name.
  * support for lost / stolen / wrongly sent cards and phone changes goes through support.py tickets; the phone
    change itself is phone_change() (new number verified by SMS, one change per year, hashes updated atomically).
  * counter_reconcile() checks the public "places left" counter against the real seat records.
  * Founders membership is a customer programme only: no shares, equity, ownership or partnership (MEMBERSHIP_NOTICE).

V8.1 (ChatGPT V8 independent audit, P0-3 / P0-5 / P0-6):
  * pre-generated, unassigned card stock: collection no. 001..100, each with its own random activation number.
    A card is bound to the account atomically when the order qualifies; only that account + its verified phone
    can activate it. Clear numbers leave the server only in an owner-approved, one-time print export and are
    purged when the printer confirms (card_batch_generate / print_export / print_confirm).      -> card_model="stock"
  * void + reassign for lost, stolen, damaged or wrongly sent cards; unshipped cards go back to stock.
  * name printing is optional (print_name=False by default; pre-printed stock carries no name).
  * outbox rows carry an idempotency key, status, attempts, next_try_at and last_error for the worker
    in outbox.py (retry with back-off, dead letters, reconciliation). Schema migrations: _migrate().
  * reward_gate(): what Monthly Rewards require from the membership (final member, verified phone, activated card).

This is a design reference for the server side of the Founders programme. It is NOT connected to Shopify,
sends no SMS and calls no paid service. Shopify and SMS calls are written to an outbox table instead, so the
rules can be tested locally. In production the same logic runs on a small server (see FOUNDERS_TEKNIK_TASARIM.md
and SHOPIFY_KURULUM_VE_TEST_PLANI.md) with PostgreSQL, the Shopify Admin API and a phone verification provider.

Guarantees enforced by the database, not by the browser or the theme:
  * at most CAP numbers (001..CAP), each held by at most one member      -> seats.seat_no PRIMARY KEY + state
  * one membership per Shopify customer                                  -> members.customer_id UNIQUE
  * one membership per verified phone number                            -> members.phone_hash UNIQUE
  * one verified phone per customer and one customer per phone           -> phones.customer_id PK, phones.phone_hash UNIQUE
  * a webhook delivered twice is processed once (X-Shopify-Webhook-Id)  -> events(topic,event_id) PRIMARY KEY
  * the same order sent again under a new event id is processed once    -> orders.paid_processed            (V7)
  * concurrent orders never share a number                              -> allocation inside one write transaction
  * a cancelled / refunded / voided order never earns a number, whatever
    order the notifications arrive in                                   -> orders state row + _order_ok()   (V7)
  * one physical card per customer and per verified phone, for life     -> card_holders PK + UNIQUE         (V7)
  * every card status change is kept with time, actor, tracking number  -> card_events                      (V7)
  * phone verification is rate limited and US-only                      -> phone_attempts                   (V7)
  * admin calls need a valid Shopify session token from allow-listed
    staff, and every admin call (allowed or refused) is audited          -> AdminAPI + admin_audit          (V7)
"""
import base64
import csv
import hashlib
import hmac
import inspect
import io
import json
import re
import secrets
import sqlite3
import time
from urllib.parse import parse_qsl

CAP = 100
DAY = 86400
DEV_PEPPER = b"dev-only-pepper"  # tests and local simulation only; production=True refuses it
DEV_PRINT_KEY = b"dev-only-print-key-not-for-production"  # V8.2: production needs PRINT_KEY (32+ random bytes)
MEMBERSHIP_NOTICE = ("Founders 100 is a customer membership programme. It does not give shares, equity, ownership, "
                     "profit rights or a partnership in Ardora Wellness, and it has no cash value.")

DEFAULT_CONFIG = {
    "cap": CAP,
    # Owner decisions 2026-12-17: $100 on the product total after discounts (no tax, shipping or gift-card purchases);
    # membership is permanent, but if the FIRST qualifying order is cancelled or refunded below the minimum the
    # membership is removed (no time limit was given); later orders never affect membership.
    "min_subtotal": 100.0,
    "provisional_days": None,     # None = permanent from the start; a number restores the V6/V7 provisional window
    "pending_hours": 72,          # a paid order waits this long for the customer's phone verification
    "count_test_orders": False,   # Shopify test orders never take a number in production
    "discount_percent": 10,       # approved benefit: 10% off the next order
    # V8: QR removed (owner decision 2026-12-17). The physical card carries a 16-digit activation number instead.
    "shop_domain": "ardora-dev.myshopify.com",                  # placeholder until the real store is connected
    "cards_require_final": False, # owner decision 2026-12-17: the card ships with the first qualifying order
    "card_with_first_order": True,# create the card (and lifetime holder record) when the number is assigned
    "card_replacements_max": 1,   # V7: one replacement per holder (lost in transit / damaged), with a reason
    # V7 phone verification limits (defence in depth; the provider has its own limits too)
    "us_only": True,
    "phone_send_cooldown_s": 60,
    "phone_send_per_phone_hour": 3,
    "phone_send_per_customer_day": 5,
    "phone_send_per_ip_day": 20,
    "phone_code_ttl_s": 600,
    "phone_fail_max": 5,          # wrong codes within phone_fail_window_s -> locked for phone_lock_s
    "phone_fail_window_s": 900,
    "phone_lock_s": 3600,
    # V8 card activation limits (the activation number is never stored, only its keyed hash)
    "act_fail_max": 5,            # wrong number/phone combinations per customer within act_fail_window_s -> locked
    "act_fail_window_s": 900,
    "act_lock_s": 3600,
    "act_fail_per_ip_day": 20,
    "act_requires_shipped": True, # the number can only be activated once the card has left (shipped / delivered)
    # V8.1 (audit P0-6): cards are printed in advance as unassigned stock and bound to a member when the order
    # qualifies. "per_member" is the V8 behaviour (a number drawn per member), kept only so the V8 tests still run.
    "card_model": "stock",
    "print_name": False,          # names are not printed on pre-made stock; owner decision if a name plate is wanted
    "outbox_max_attempts": 8,
}

# financial_status values that can never earn a number
BAD_FINANCIAL = {"refunded", "voided", "pending", "authorized", "expired"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS seats (
  seat_no INTEGER PRIMARY KEY CHECK (seat_no BETWEEN 1 AND 1000),
  state TEXT NOT NULL DEFAULT 'free' CHECK (state IN ('free','assigned','retired')),
  member_id INTEGER UNIQUE
);
CREATE TABLE IF NOT EXISTS phones (
  customer_id TEXT PRIMARY KEY,
  phone_hash TEXT NOT NULL UNIQUE,
  phone_last2 TEXT NOT NULL,
  verified_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS members (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  customer_id TEXT NOT NULL UNIQUE,
  phone_hash TEXT NOT NULL UNIQUE,
  seat_no INTEGER NOT NULL UNIQUE REFERENCES seats(seat_no),
  order_id TEXT NOT NULL UNIQUE,
  status TEXT NOT NULL CHECK (status IN ('provisional','active')),
  joined_at INTEGER NOT NULL,
  final_at INTEGER NOT NULL,
  discount_code TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS candidates (
  order_id TEXT PRIMARY KEY,
  customer_id TEXT NOT NULL,
  paid_at INTEGER NOT NULL,
  expires_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS orders (
  order_id TEXT PRIMARY KEY,
  customer_id TEXT,
  total REAL,                                  -- NULL until orders/paid arrives (refund/cancel may come first)
  current_total REAL,
  refunded REAL NOT NULL DEFAULT 0,
  cancelled INTEGER NOT NULL DEFAULT 0,
  financial_status TEXT,
  paid_processed INTEGER NOT NULL DEFAULT 0,
  paid_at INTEGER,
  test INTEGER NOT NULL DEFAULT 0,
  min_applied REAL                             -- the minimum in force when the order was paid
);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at INTEGER, actor TEXT);
CREATE TABLE IF NOT EXISTS cards (
  serial TEXT PRIMARY KEY,
  seat_no INTEGER NOT NULL,
  member_id INTEGER,
  customer_id TEXT,
  status TEXT NOT NULL CHECK (status IN ('stock','preparing','packed','shipped','delivered','void')),
  activation_hash TEXT NOT NULL UNIQUE,        -- V8: HMAC(pepper, number); the number itself is never stored
  activation_last4 TEXT NOT NULL,
  activated_at INTEGER,
  activated_customer TEXT,
  replaces TEXT,
  void_reason TEXT,
  batch_id TEXT,                               -- V8.1: print batch (stock or replacement)
  carrier TEXT,
  tracking_number TEXT,
  updated_at INTEGER NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS cards_live_seat ON cards(seat_no) WHERE status != 'void';
CREATE TABLE IF NOT EXISTS card_holders (          -- lifetime: survives membership removal
  customer_id TEXT PRIMARY KEY,
  phone_hash TEXT NOT NULL UNIQUE,
  first_serial TEXT NOT NULL,
  replacements INTEGER NOT NULL DEFAULT 0,
  created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS card_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  serial TEXT NOT NULL,
  at INTEGER NOT NULL,
  status TEXT NOT NULL,
  actor TEXT NOT NULL,
  carrier TEXT,
  tracking_number TEXT,
  note TEXT
);
CREATE TABLE IF NOT EXISTS discount_uses (
  order_id TEXT PRIMARY KEY,
  code TEXT NOT NULL,
  member_id INTEGER,
  amount REAL,
  used_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS phone_attempts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  at INTEGER NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('send','fail','ok')),
  customer_id TEXT NOT NULL,
  phone_hash TEXT NOT NULL,
  ip_hash TEXT
);
CREATE INDEX IF NOT EXISTS phone_attempts_c ON phone_attempts(customer_id, kind, at);
CREATE INDEX IF NOT EXISTS phone_attempts_p ON phone_attempts(phone_hash, kind, at);
CREATE INDEX IF NOT EXISTS phone_attempts_i ON phone_attempts(ip_hash, kind, at);
CREATE TABLE IF NOT EXISTS admin_audit (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  at INTEGER NOT NULL,
  actor TEXT NOT NULL,
  action TEXT NOT NULL,
  allowed INTEGER NOT NULL,
  detail TEXT
);
CREATE TABLE IF NOT EXISTS print_jobs (          -- V8: the only place the clear activation number exists
  serial TEXT PRIMARY KEY,                       -- V8.1: purged when the printer confirms the batch (or the card is packed)
  activation_number TEXT NOT NULL,
  created_at INTEGER NOT NULL,
  batch_id TEXT
);
CREATE TABLE IF NOT EXISTS print_batches (       -- V8.1: owner-approved, one-time export of clear numbers to the printer
  batch_id TEXT PRIMARY KEY,
  kind TEXT NOT NULL CHECK (kind IN ('stock','replacement','legacy')),
  cards INTEGER NOT NULL,
  created_at INTEGER NOT NULL,
  created_by TEXT NOT NULL,
  exported_at INTEGER,
  exported_by TEXT,
  confirmed_at INTEGER,
  confirmed_by TEXT
);
CREATE TABLE IF NOT EXISTS activation_attempts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  at INTEGER NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('start','fail','ok')),
  customer_id TEXT NOT NULL,
  serial TEXT,
  ip_hash TEXT
);
CREATE INDEX IF NOT EXISTS act_c ON activation_attempts(customer_id, kind, at);
CREATE INDEX IF NOT EXISTS act_i ON activation_attempts(ip_hash, kind, at);
CREATE TABLE IF NOT EXISTS security_events (       -- V8: append-only security log (no personal data, see redact())
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  at INTEGER NOT NULL,
  kind TEXT NOT NULL,
  severity TEXT NOT NULL CHECK (severity IN ('info','warning','critical')),
  subject TEXT,
  detail TEXT
);
CREATE INDEX IF NOT EXISTS sec_k ON security_events(kind, at);
CREATE TABLE IF NOT EXISTS events (topic TEXT NOT NULL, event_id TEXT NOT NULL, received_at INTEGER, PRIMARY KEY (topic, event_id));
CREATE TABLE IF NOT EXISTS history (id INTEGER PRIMARY KEY AUTOINCREMENT, at INTEGER, kind TEXT, customer_id TEXT, seat_no INTEGER, detail TEXT);
CREATE TABLE IF NOT EXISTS outbox (id INTEGER PRIMARY KEY AUTOINCREMENT, at INTEGER, action TEXT, payload TEXT, done INTEGER DEFAULT 0,
  idempotency_key TEXT, status TEXT NOT NULL DEFAULT 'pending', attempts INTEGER NOT NULL DEFAULT 0, next_try_at INTEGER,
  last_error TEXT, sent_at INTEGER);
"""

SCHEMA_VERSION = 3   # 1 = V7, 2 = V8, 3 = V8.1 (outbox worker columns, card stock, print batches)



class Rejected(Exception):
    """A request that the rules refuse (shown to the customer as a polite message)."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


# ------------------------------------------------------------------------------------------- helpers
def normalize_phone(raw, default_country="1"):
    """E.164 normalisation for the US-first launch. Real service: use the provider's lookup instead."""
    digits = re.sub(r"\D", "", raw or "")
    if (raw or "").strip().startswith("+"):
        e164 = "+" + digits
    elif len(digits) == 10:
        e164 = "+" + default_country + digits
    elif len(digits) == 11 and digits.startswith(default_country):
        e164 = "+" + digits
    else:
        raise Rejected("phone_invalid", "Please enter a valid mobile number.")
    if not 8 <= len(e164) - 1 <= 15:
        raise Rejected("phone_invalid", "Please enter a valid mobile number.")
    return e164


def phone_hash(e164, pepper):
    """Keyed hash: the number itself is never stored, but the same number always maps to the same value."""
    return hmac.new(pepper, e164.encode(), hashlib.sha256).hexdigest()


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def new_activation_number():
    """V8 owner rule: 16 digits, starts with 0, the other 15 digits from the OS CSPRNG (secrets).
    The leading 0 keeps it out of every payment-card range (card numbers start with 1-9), and the card says
    'Membership number. Not a payment card.' 10^15 possibilities; guessing is further stopped by the attempt
    limits, the logged-in account and the verified phone."""
    return "0" + "%015d" % secrets.randbelow(10 ** 15)


def normalize_activation(raw):
    digits = re.sub(r"[\s-]", "", raw or "")
    return digits if re.fullmatch(r"0\d{15}", digits) else None


def _kdf(key, label):
    return hmac.new(key, label, hashlib.sha256).digest()


def seal(key, plaintext):
    """V8.2: authenticated encryption for numbers waiting for the printer (prototype, standard library only):
    keystream = HMAC-SHA256(enc_key, nonce || counter), tag = HMAC-SHA256(mac_key, nonce || ciphertext), encrypt-then-MAC.
    Production: AES-256-GCM with the key in a KMS (PRODUCTION_INFRASTRUCTURE_PLAN.md)."""
    data = plaintext.encode()
    nonce = secrets.token_bytes(16)
    enc, mac = _kdf(key, b"ardora-seal-enc"), _kdf(key, b"ardora-seal-mac")
    stream = b"".join(hmac.new(enc, nonce + i.to_bytes(4, "big"), hashlib.sha256).digest() for i in range(len(data) // 32 + 1))
    ct = bytes(a ^ b for a, b in zip(data, stream))
    tag = hmac.new(mac, nonce + ct, hashlib.sha256).digest()
    return "v1:" + base64.b64encode(nonce + ct + tag).decode()


def unseal(key, token):
    if not token.startswith("v1:"):
        raise ValueError("not a sealed value")
    raw = base64.b64decode(token[3:])
    nonce, ct, tag = raw[:16], raw[16:-32], raw[-32:]
    enc, mac = _kdf(key, b"ardora-seal-enc"), _kdf(key, b"ardora-seal-mac")
    if not hmac.compare_digest(tag, hmac.new(mac, nonce + ct, hashlib.sha256).digest()):
        raise ValueError("sealed value was changed or the key is wrong")
    stream = b"".join(hmac.new(enc, nonce + i.to_bytes(4, "big"), hashlib.sha256).digest() for i in range(len(ct) // 32 + 1))
    return bytes(a ^ b for a, b in zip(ct, stream)).decode()


def activation_hash(number, pepper):
    return hmac.new(pepper, ("act:" + number).encode(), hashlib.sha256).hexdigest()


_REDACT = [
    (re.compile(r"(?i)(authorization|x-shopify-hmac-sha256|api[_-]?key|secret|token|password)([\"']?\s*[:=]\s*)[^\s,;\"'}]+"), r"\1\2[secret]"),
    (re.compile(r"(?i)\b(shpat|shpss|shpca|shppa)_[0-9a-f]{16,}"), "[secret]"),
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "[email]"),
    (re.compile(r"\b\d(?:[ -]?\d){12,18}\b"), "[number]"),                       # card / activation numbers
    (re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"), "[ip]"),
    (re.compile(r"(?<![\d.])(?:\+?1[ .-]?)?\(?\d{3}\)?[ .-]?\d{3}[ .-]?\d{4}(?![\d.])"), "[phone]"),
]


def redact(text):
    """V8: remove personal data and secrets from anything written to logs, security events or analytics."""
    if text is None:
        return None
    out = str(text)
    for rx, sub in _REDACT:
        out = rx.sub(sub, out)
    return out


REQUIRED_ENV = ("SHOPIFY_API_KEY", "SHOPIFY_API_SECRET", "SHOP_DOMAIN", "PHONE_PEPPER")


def config_from_env(environ, production=True):
    """V8: secrets come from the server environment only (never the theme, the repo, chat or documents).
    In production a missing or development value stops the server from starting."""
    missing = [k for k in REQUIRED_ENV if not environ.get(k)]
    if production and missing:
        raise RuntimeError("Missing server environment variables: " + ", ".join(missing))
    pepper = (environ.get("PHONE_PEPPER") or "").encode() or DEV_PEPPER
    if production and (pepper == DEV_PEPPER or len(pepper) < 32):
        raise RuntimeError("PHONE_PEPPER must be 32+ random bytes in production.")
    if production and not (environ.get("SHOP_DOMAIN") or "").endswith(".myshopify.com"):
        raise RuntimeError("SHOP_DOMAIN must be the store's .myshopify.com domain.")
    print_key = (environ.get("PRINT_KEY") or "").encode() or None   # V8.2: needed in production for the card stock model
    return {"api_key": environ.get("SHOPIFY_API_KEY"), "api_secret": (environ.get("SHOPIFY_API_SECRET") or "").encode(),
            "shop_domain": environ.get("SHOP_DOMAIN"), "pepper": pepper, "print_key": print_key}


# V8 alert thresholds: (kind, count, window seconds, severity). Checked by security_alerts().
ALERTS = [
    ("webhook_bad_hmac", 5, 3600, "critical"),
    ("webhook_wrong_shop", 1, 3600, "critical"),
    ("admin_denied", 3, 3600, "warning"),
    ("admin_bad_token", 10, 3600, "warning"),
    ("activation_failed", 20, 3600, "warning"),
    ("activation_locked", 3, 3600, "critical"),
    ("sms_requested", 50, 3600, "warning"),
    ("reward_abuse_blocked", 5, 86400, "warning"),
    # V8.1
    ("outbox_dead_letter", 1, 86400, "critical"),
    ("card_stock_missing", 1, 86400, "warning"),
    ("print_export", 1, 86400, "warning"),
    ("print_export_repeat", 1, 86400, "critical"),
    ("reward_budget_overrun", 1, 86400, "warning"),
    ("reconcile_mismatch", 1, 86400, "warning"),
    # V8.2
    ("counter_mismatch", 1, 86400, "warning"),
    ("gift_capacity_exceeded", 1, 86400, "warning"),
    ("support_escalated", 1, 86400, "warning"),
    ("milestone_revoked", 3, 86400, "warning"),
]


def _columns(db, table):
    return {r[1] for r in db.execute("PRAGMA table_info(%s)" % table)}  # nosec B608


def _migrate(db):
    """V8.1: bring a V7/V8 database to SCHEMA_VERSION inside the caller's write transaction. Idempotent.
    Production uses numbered migration files (PRODUCTION_INFRASTRUCTURE_PLAN.md); this mirrors them for SQLite."""
    for col, ddl in (("idempotency_key", "TEXT"), ("status", "TEXT NOT NULL DEFAULT 'pending'"), ("attempts", "INTEGER NOT NULL DEFAULT 0"),
                     ("next_try_at", "INTEGER"), ("last_error", "TEXT"), ("sent_at", "INTEGER")):
        if col not in _columns(db, "outbox"):
            db.execute("ALTER TABLE outbox ADD COLUMN %s %s" % (col, ddl))
    db.execute("UPDATE outbox SET status='sent' WHERE done=1 AND status='pending'")
    if "batch_id" not in _columns(db, "print_jobs"):
        db.execute("ALTER TABLE print_jobs ADD COLUMN batch_id TEXT")
    sql = db.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='cards'").fetchone()[0]
    if "'stock'" not in sql:  # V8 cards table: widen the status CHECK and add batch_id (SQLite needs a table rebuild)
        cols = "serial,seat_no,member_id,customer_id,status,activation_hash,activation_last4,activated_at,activated_customer,replaces,void_reason,carrier,tracking_number,updated_at"
        db.execute("DROP INDEX IF EXISTS cards_live_seat")
        db.execute("ALTER TABLE cards RENAME TO cards_v8")
        start = SCHEMA.index("CREATE TABLE IF NOT EXISTS cards (")
        end = SCHEMA.index("\n);", start) + 3
        db.execute(SCHEMA[start:end])
        db.execute("INSERT INTO cards(%s) SELECT %s FROM cards_v8" % (cols, cols))  # nosec B608
        db.execute("DROP TABLE cards_v8")
    db.execute("CREATE UNIQUE INDEX IF NOT EXISTS cards_live_seat ON cards(seat_no) WHERE status != 'void'")
    db.execute("CREATE UNIQUE INDEX IF NOT EXISTS outbox_key ON outbox(idempotency_key)")
    db.execute("CREATE INDEX IF NOT EXISTS outbox_due ON outbox(status, next_try_at)")
    db.execute("PRAGMA user_version=%d" % SCHEMA_VERSION)


def verify_webhook_hmac(raw_body, header_b64, app_secret):
    """Shopify webhooks: X-Shopify-Hmac-Sha256 = base64(HMAC-SHA256(raw body, app secret))."""
    digest = base64.b64encode(hmac.new(app_secret, raw_body, hashlib.sha256).digest()).decode()
    return hmac.compare_digest(digest, header_b64 or "")


def verify_app_proxy(query_string, app_secret):
    """Shopify app proxy: sorted 'key=value' pairs (repeated keys joined by ','), no separator, hex HMAC in 'signature'."""
    pairs = {}
    signature = ""
    for k, v in parse_qsl(query_string, keep_blank_values=True):
        if k == "signature":
            signature = v
        else:
            pairs.setdefault(k, []).append(v)
    message = "".join("%s=%s" % (k, ",".join(pairs[k])) for k in sorted(pairs))
    digest = hmac.new(app_secret, message.encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(digest, signature), pairs


TOLL_FREE = {"800", "833", "844", "855", "866", "877", "888"}


def require_us_mobile(e164):
    """V7: US-only launch. +1, valid NANP area code and exchange, no toll-free. (Line type is checked by the provider.)"""
    m = re.fullmatch(r"\+1([2-9]\d{2})([2-9]\d{2})(\d{4})", e164)
    if not m or m.group(1) in TOLL_FREE:
        raise Rejected("phone_not_us", "Founders verification is available for US mobile numbers only.")
    return e164


def _b64url_decode(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def verify_session_token(token, api_key, api_secret, shop_domain, now=None, leeway=5):
    """Shopify App Bridge session token (JWT, HS256, signed with the app's client secret).
    Checks: signature, alg, exp, nbf, aud == client id, dest == https://<shop>, iss == dest + '/admin'.
    Returns the claims or raises Rejected('unauthorized')."""
    now = time.time() if now is None else now
    try:
        h64, p64, s64 = token.split(".")
        header = json.loads(_b64url_decode(h64))
        claims = json.loads(_b64url_decode(p64))
        sig = _b64url_decode(s64)
    except Exception:
        raise Rejected("unauthorized", "Invalid session token.")
    if header.get("alg") != "HS256":
        raise Rejected("unauthorized", "Unexpected token algorithm.")
    good = hmac.new(api_secret, (h64 + "." + p64).encode(), hashlib.sha256).digest()
    if not hmac.compare_digest(good, sig):
        raise Rejected("unauthorized", "Bad token signature.")
    dest = "https://" + shop_domain
    if claims.get("aud") != api_key or claims.get("dest") != dest or claims.get("iss") != dest + "/admin":
        raise Rejected("unauthorized", "Token is for another app or shop.")
    if not (claims.get("nbf", 0) - leeway <= now < claims.get("exp", 0) + leeway):
        raise Rejected("unauthorized", "Token expired.")
    return claims


# ------------------------------------------------------------------------------------------- service
class Founders:
    def __init__(self, path, pepper=DEV_PEPPER, config=None, clock=time.time, production=False, print_key=None):
        if production and (pepper == DEV_PEPPER or len(pepper) < 32):
            raise RuntimeError("Production needs PHONE_PEPPER from the server environment (32+ random bytes), not the development value.")
        self.path = path
        self.pepper = pepper
        self.cfg = dict(DEFAULT_CONFIG, **(config or {}))
        if production and self.cfg.get("card_model", "stock") == "stock" and (not print_key or len(print_key) < 32):
            raise RuntimeError("Production needs PRINT_KEY from the server environment (32+ random bytes) to encrypt card numbers.")
        self.print_key = print_key or DEV_PRINT_KEY
        self.clock = clock
        if self.cfg["card_model"] not in ("stock", "per_member"):
            raise ValueError("card_model must be 'stock' or 'per_member'")
        db = self._connect()
        db.executescript(SCHEMA)
        db.execute("BEGIN IMMEDIATE")
        _migrate(db)
        db.executemany("INSERT OR IGNORE INTO seats(seat_no) VALUES (?)", [(n,) for n in range(1, self.cfg["cap"] + 1)])
        db.execute("COMMIT")
        db.close()

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=60, isolation_level=None)
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA busy_timeout=60000")
        db.execute("PRAGMA secure_delete=ON")   # V8.1: deleted rows (purged print numbers) are overwritten, not left in free pages
        return db

    def _tx(self):
        """One write transaction. BEGIN IMMEDIATE takes the write lock first, so two allocations cannot interleave.
        PostgreSQL equivalent: SELECT ... FROM seats WHERE state='free' ORDER BY seat_no LIMIT 1 FOR UPDATE SKIP LOCKED,
        with the order row locked (SELECT ... FROM orders WHERE order_id=$1 FOR UPDATE) before any state change."""
        db = self._connect()
        db.execute("BEGIN IMMEDIATE")
        return db

    def _run(self, fn):
        db = self._tx()
        try:
            out = fn(db)
            db.execute("COMMIT")
            return out
        except Exception:
            db.execute("ROLLBACK")
            raise
        finally:
            db.close()

    def _now(self):
        return int(self.clock())

    def _log(self, db, kind, customer_id=None, seat_no=None, detail=None):
        db.execute("INSERT INTO history(at,kind,customer_id,seat_no,detail) VALUES (?,?,?,?,?)",
                   (self._now(), kind, customer_id, seat_no, json.dumps(detail) if detail is not None else None))

    def _outbox(self, db, action, payload, key=None):
        """Queue a call to Shopify / SMS / fulfilment. With a key the call is queued at most once (idempotent):
        the worker sends the same key to the provider, so a retry can never apply it twice. Returns True if queued.
        V9.1: a card or gift of a local sale (LS-...) has no parcel to go into; it is marked for handover in person."""
        if str(payload.get("order_id")).startswith("LS-"):
            payload = dict({k: v for k, v in payload.items() if k != "ship_with_order"}, channel="local_handover")
        return db.execute("INSERT OR IGNORE INTO outbox(at,action,payload,idempotency_key,next_try_at) VALUES (?,?,?,?,?)",
                          (self._now(), action, json.dumps(payload), key, self._now())).rowcount == 1

    def _claimed(self, db):
        return db.execute("SELECT COUNT(*) FROM seats WHERE state='assigned'").fetchone()[0]

    def _free(self, db):
        return db.execute("SELECT COUNT(*) FROM seats WHERE state='free'").fetchone()[0]

    def _counter(self, db):
        """V7 counter: the theme reads these three shop metafields; it never counts by itself."""
        free = self._free(db)
        self._outbox(db, "shop_metafields_set", {"ardora.founders_claimed": self._claimed(db),
                                                 "ardora.founders_remaining": free, "ardora.founders_open": free > 0})

    def _seen(self, db, event_id, topic):
        if not event_id:
            return False
        try:
            db.execute("INSERT INTO events(topic,event_id,received_at) VALUES (?,?,?)", (topic, str(event_id), self._now()))
            return False
        except sqlite3.IntegrityError:
            return True

    # ---------------------------------------------------------------- order state (V7)
    def _order_row(self, db, oid):
        db.execute("INSERT OR IGNORE INTO orders(order_id) VALUES (?)", (oid,))
        return db.execute("SELECT total, current_total, refunded, cancelled, financial_status FROM orders WHERE order_id=?", (oid,)).fetchone()

    SETTINGS = {"min_subtotal": float}

    def _min(self, db):
        row = db.execute("SELECT value FROM settings WHERE key='min_subtotal'").fetchone()
        return float(row[0]) if row else float(self.cfg["min_subtotal"])

    def set_setting(self, key, value, actor="system"):
        """Admin-editable settings (owner role). A new minimum applies to orders paid after the change only."""
        if key not in self.SETTINGS:
            raise Rejected("bad_setting", "Unknown setting.")
        v = self.SETTINGS[key](value)
        if key == "min_subtotal" and not 0 <= v <= 10000:
            raise Rejected("bad_setting", "Minimum must be between 0 and 10000.")

        def tx(db):
            db.execute("INSERT INTO settings(key,value,updated_at,actor) VALUES (?,?,?,?) ON CONFLICT(key) DO UPDATE SET "
                       "value=excluded.value, updated_at=excluded.updated_at, actor=excluded.actor", (key, str(v), self._now(), actor))
            self._log(db, "setting_changed", None, None, {"key": key, "value": v, "actor": actor})
            return v
        return self._run(tx)

    def get_settings(self):
        db = self._connect()
        try:
            return {"min_subtotal": self._min(db)}
        finally:
            db.close()

    def _order_problem(self, db, oid):
        """Why this order can no longer earn (or keep, while provisional) a number; None if it still qualifies.
        Works whatever order the paid / cancelled / refund notifications arrived in."""
        total, current, refunded, cancelled, fin = self._order_row(db, oid)
        applied = db.execute("SELECT min_applied FROM orders WHERE order_id=?", (oid,)).fetchone()[0]
        minimum = applied if applied is not None else self._min(db)
        if cancelled:
            return "cancelled"
        if fin in BAD_FINANCIAL:
            return "financial_" + fin
        if total is None:
            return "not_paid_yet"
        net = total - refunded
        if current is not None:
            net = min(net, current)
        if net < max(minimum, 0.01):
            return "refunded_below_minimum" if refunded or (current is not None and current < total) else "below_minimum"
        return None

    # ---------------------------------------------------------------- phone verification (V7 limits)
    def _ip_hash(self, ip):
        return hmac.new(self.pepper, ("ip:" + (ip or "")).encode(), hashlib.sha256).hexdigest() if ip else None

    _ATTEMPT_COLS = {"customer_id", "phone_hash", "ip_hash"}  # V8 (Bandit B608): column names come from this fixed set only

    def _count(self, db, col, val, kind, since):
        if col not in self._ATTEMPT_COLS:
            raise ValueError("bad column")
        return db.execute("SELECT COUNT(*) FROM phone_attempts WHERE %s=? AND kind=? AND at>=?" % col,  # nosec B608 - allow-listed column
                          (val, kind, since)).fetchone()[0]

    def _locked(self, db, cid, h):
        now = self._now()
        since = now - self.cfg["phone_lock_s"]
        for col, val in (("customer_id", cid), ("phone_hash", h)):
            rows = [r[0] for r in db.execute("SELECT at FROM phone_attempts WHERE %s=? AND kind='fail' AND at>=? ORDER BY at" % col,  # nosec B608 - fixed tuple
                                                (val, since - self.cfg["phone_fail_window_s"])).fetchall()]
            # locked if phone_fail_max failures happened inside one window that ended less than phone_lock_s ago
            k = self.cfg["phone_fail_max"]
            for i in range(len(rows) - k + 1):
                if rows[i + k - 1] - rows[i] <= self.cfg["phone_fail_window_s"] and rows[i + k - 1] >= since:
                    return True
        return False

    def _checked_phone(self, raw_phone):
        e164 = normalize_phone(raw_phone)
        if self.cfg["us_only"]:
            require_us_mobile(e164)
        return e164

    def phone_start(self, customer_id, raw_phone, ip=None):
        """Customer asks for a code. Checks every limit BEFORE the provider is asked to send an SMS
        (outbox action 'sms_verification_start'; nothing is sent in this prototype)."""
        cid = str(customer_id)
        e164 = self._checked_phone(raw_phone)
        h = phone_hash(e164, self.pepper)
        iph = self._ip_hash(ip)

        def tx(db):
            now = self._now()
            owner = db.execute("SELECT customer_id FROM phones WHERE phone_hash=?", (h,)).fetchone()
            if owner and owner[0] != cid:
                raise Rejected("phone_in_use", "This number is already linked to another account.")
            holder = db.execute("SELECT customer_id FROM card_holders WHERE phone_hash=?", (h,)).fetchone()
            if holder and holder[0] != cid:
                raise Rejected("phone_in_use", "This number is already linked to another account.")
            if self._locked(db, cid, h):
                raise Rejected("too_many_attempts", "Too many attempts. Please try again later.")
            last = db.execute("SELECT MAX(at) FROM phone_attempts WHERE customer_id=? AND kind='send'", (cid,)).fetchone()[0]
            if last is not None and now - last < self.cfg["phone_send_cooldown_s"]:
                raise Rejected("cooldown", "Please wait a minute before requesting a new code.")
            if self._count(db, "phone_hash", h, "send", now - 3600) >= self.cfg["phone_send_per_phone_hour"]:
                raise Rejected("rate_limited", "Too many codes for this number. Please try again later.")
            if self._count(db, "customer_id", cid, "send", now - DAY) >= self.cfg["phone_send_per_customer_day"]:
                raise Rejected("rate_limited", "Too many codes today. Please try again tomorrow.")
            if iph and self._count(db, "ip_hash", iph, "send", now - DAY) >= self.cfg["phone_send_per_ip_day"]:
                raise Rejected("rate_limited", "Too many requests. Please try again later.")
            db.execute("INSERT INTO phone_attempts(at,kind,customer_id,phone_hash,ip_hash) VALUES (?,?,?,?,?)", (now, "send", cid, h, iph))
            self._outbox(db, "sms_verification_start", {"customer_id": cid, "phone_last2": e164[-2:]})
            return {"sent": True, "phone_last2": e164[-2:]}

        return self._run(tx)

    def phone_check(self, customer_id, raw_phone, provider_approved, ip=None):
        """The provider answered the code check (approved True/False). Counts failures, locks after too many,
        and only accepts approval for a code that was requested recently for this customer and number."""
        cid = str(customer_id)
        e164 = self._checked_phone(raw_phone)
        h = phone_hash(e164, self.pepper)
        iph = self._ip_hash(ip)

        def tx(db):
            now = self._now()
            if self._locked(db, cid, h):
                raise Rejected("too_many_attempts", "Too many attempts. Please try again later.")
            sent = db.execute("SELECT MAX(at) FROM phone_attempts WHERE customer_id=? AND phone_hash=? AND kind='send'", (cid, h)).fetchone()[0]
            if sent is None or now - sent > self.cfg["phone_code_ttl_s"]:
                raise Rejected("code_expired", "This code has expired. Please request a new one.")
            if not provider_approved:
                db.execute("INSERT INTO phone_attempts(at,kind,customer_id,phone_hash,ip_hash) VALUES (?,?,?,?,?)", (now, "fail", cid, h, iph))
                return "wrong_code"
            db.execute("INSERT INTO phone_attempts(at,kind,customer_id,phone_hash,ip_hash) VALUES (?,?,?,?,?)", (now, "ok", cid, h, iph))
            return "ok"

        outcome = self._run(tx)
        if outcome == "wrong_code":
            raise Rejected("wrong_code", "That code is not correct.")
        return self.phone_verified(cid, raw_phone)

    def phone_verified(self, customer_id, raw_phone):
        """Internal: link a number that the provider has confirmed. Public traffic goes through phone_start/phone_check."""
        e164 = self._checked_phone(raw_phone)
        h = phone_hash(e164, self.pepper)
        cid = str(customer_id)

        def tx(db):
            owner = db.execute("SELECT customer_id FROM phones WHERE phone_hash=?", (h,)).fetchone()
            if owner and owner[0] != cid:
                raise Rejected("phone_in_use", "This number is already linked to another account.")
            holder = db.execute("SELECT customer_id FROM card_holders WHERE phone_hash=?", (h,)).fetchone()
            if holder and holder[0] != cid:
                raise Rejected("phone_in_use", "This number is already linked to another account.")
            current = db.execute("SELECT phone_hash FROM phones WHERE customer_id=?", (cid,)).fetchone()
            locked = db.execute("SELECT 1 FROM members WHERE customer_id=?", (cid,)).fetchone() or \
                db.execute("SELECT 1 FROM card_holders WHERE customer_id=?", (cid,)).fetchone()
            if locked and current and current[0] != h:
                raise Rejected("member_phone_locked", "Your Founders membership is already linked to a verified number.")
            db.execute("INSERT INTO phones(customer_id,phone_hash,phone_last2,verified_at) VALUES (?,?,?,?) "
                       "ON CONFLICT(customer_id) DO UPDATE SET phone_hash=excluded.phone_hash, phone_last2=excluded.phone_last2, verified_at=excluded.verified_at",
                       (cid, h, e164[-2:], self._now()))
            self._log(db, "phone_verified", cid)
            # V7: every waiting order is re-checked before it can take a number (it may have been cancelled or refunded meanwhile)
            for (oid,) in db.execute("SELECT order_id FROM candidates WHERE customer_id=? AND expires_at>=? ORDER BY paid_at",
                                     (cid, self._now())).fetchall():
                problem = self._order_problem(db, oid)
                if problem:
                    db.execute("DELETE FROM candidates WHERE order_id=?", (oid,))
                    self._log(db, "not_eligible", cid, None, {"order": oid, "reason": problem})
                    continue
                return self._allocate(db, cid, oid)
            return None

        return self._run(tx)

    # ---------------------------------------------------------------- orders
    @staticmethod
    def _line_amount(li):
        """Product amount of one line after its discounts. Gift-card purchases never count (owner decision)."""
        if li.get("gift_card"):
            return 0.0
        gross = float(li.get("price", 0)) * int(li.get("quantity", 0))
        disc = sum(float(d.get("amount", 0)) for d in li.get("discount_allocations", []))
        return max(gross - disc, 0.0)

    @classmethod
    def _amounts(cls, order):
        """Qualifying product total after discounts, without tax, shipping and gift cards.
        With line items (real Shopify payloads) it is summed per line; otherwise the subtotal fields are used.
        Returns (original, current-after-refunds-or-None)."""
        if order.get("line_items"):
            total = round(sum(cls._line_amount(li) for li in order["line_items"]), 2)
            cur = order.get("current_subtotal_price")
            gift = sum(float(li.get("price", 0)) * int(li.get("quantity", 0)) for li in order["line_items"] if li.get("gift_card"))
            current = None if cur is None else max(float(cur) - gift, 0.0)
            return total, current
        cur = order.get("current_subtotal_price")
        orig = order.get("subtotal_price", cur if cur is not None else 0)
        return float(orig), (float(cur) if cur is not None else None)

    def order_paid(self, order, event_id=None):
        """Webhook orders/paid. Returns the membership dict when this order created one, else None."""
        oid = str(order["id"])
        customer = order.get("customer")  # null for guest checkouts and some redacted orders
        cid = customer.get("id") if isinstance(customer, dict) else None
        cid = str(cid) if cid not in (None, "") else None
        total, current = self._amounts(order)
        fin = order.get("financial_status")
        # V9.1: a local sale can be linked days later; its month stays the month it was paid
        paid_at = min(int(order["_paid_at"]), self._now()) if oid.startswith("LS-") and order.get("_paid_at") else self._now()

        def tx(db):
            if self._seen(db, event_id, "orders/paid"):
                return None
            self._order_row(db, oid)
            processed = db.execute("SELECT paid_processed FROM orders WHERE order_id=?", (oid,)).fetchone()[0]
            # keep cancel / refund facts that may have arrived first; never lower them
            db.execute("UPDATE orders SET customer_id=?, total=?, current_total=CASE WHEN ? IS NULL THEN current_total "
                       "WHEN current_total IS NULL THEN ? ELSE MIN(current_total, ?) END, "
                       "cancelled = cancelled OR ?, financial_status=COALESCE(?, financial_status), paid_processed=1, "
                       "paid_at=COALESCE(paid_at, ?), test=?, min_applied=COALESCE(min_applied, ?) WHERE order_id=?",
                       (cid, total, current, current, current, int(bool(order.get("cancelled_at"))), fin, paid_at,
                        int(bool(order.get("test"))), self._min(db), oid))
            if processed:  # same order again under another event id (retry, orders/paid replay, manual resend)
                self._log(db, "duplicate_order", cid, None, {"order": oid})
                return None
            for code in [d.get("code") for d in order.get("discount_codes", [])]:
                m = db.execute("SELECT id FROM members WHERE discount_code=?", (code,)).fetchone()
                if m:
                    db.execute("INSERT OR IGNORE INTO discount_uses(order_id,code,member_id,amount,used_at) VALUES (?,?,?,?,?)",
                               (oid, code, m[0], float(order.get("total_discounts", 0)), self._now()))
            reason = self._ineligible(db, order, oid, cid)
            if reason == "phone_not_verified":
                now = self._now()
                db.execute("INSERT OR IGNORE INTO candidates(order_id,customer_id,paid_at,expires_at) VALUES (?,?,?,?)",
                           (oid, cid, now, now + self.cfg["pending_hours"] * 3600))
                self._log(db, "waiting_for_phone", cid, None, {"order": oid})
                return None
            if reason:
                self._log(db, "not_eligible", cid, None, {"order": oid, "reason": reason})
                return None
            return self._allocate(db, cid, oid)

        return self._run(tx)

    def _ineligible(self, db, order, oid, cid):
        if order.get("test") and not self.cfg["count_test_orders"]:
            return "test_order"
        if not cid:
            return "guest_checkout"
        problem = self._order_problem(db, oid)
        if problem:
            return problem
        if db.execute("SELECT 1 FROM members WHERE customer_id=?", (cid,)).fetchone():
            return "already_member"
        if self._free(db) == 0:
            return "programme_full"
        if not db.execute("SELECT 1 FROM phones WHERE customer_id=?", (cid,)).fetchone():
            return "phone_not_verified"
        return None

    def _allocate(self, db, cid, oid):
        """Caller holds the write transaction."""
        if db.execute("SELECT 1 FROM members WHERE customer_id=?", (cid,)).fetchone():
            return None
        problem = self._order_problem(db, oid)
        if problem:  # last line of defence: never allocate on a cancelled / refunded / unpaid order
            db.execute("DELETE FROM candidates WHERE order_id=?", (oid,))
            self._log(db, "not_eligible", cid, None, {"order": oid, "reason": problem})
            return None
        ph = db.execute("SELECT phone_hash FROM phones WHERE customer_id=?", (cid,)).fetchone()
        if not ph:
            return None
        if db.execute("SELECT 1 FROM members WHERE phone_hash=?", (ph[0],)).fetchone():
            self._log(db, "not_eligible", cid, None, {"order": oid, "reason": "phone_already_member"})
            return None
        row = db.execute("SELECT seat_no FROM seats WHERE state='free' ORDER BY seat_no LIMIT 1").fetchone()
        if not row:
            self._log(db, "not_eligible", cid, None, {"order": oid, "reason": "programme_full"})
            db.execute("DELETE FROM candidates WHERE order_id=?", (oid,))
            return None
        seat = row[0]
        now = self._now()
        window = self.cfg["provisional_days"]
        status = "provisional" if window is not None else "active"
        final_at = now + window * DAY if window is not None else now
        code = "FOUNDER-%03d-%s" % (seat, secrets.token_hex(3).upper())
        cur = db.execute("INSERT INTO members(customer_id,phone_hash,seat_no,order_id,status,joined_at,final_at,discount_code) "
                         "VALUES (?,?,?,?,?,?,?,?)",
                         (cid, ph[0], seat, oid, status, now, final_at, code))
        mid = cur.lastrowid
        changed = db.execute("UPDATE seats SET state='assigned', member_id=? WHERE seat_no=? AND state='free'", (mid, seat)).rowcount
        if changed != 1:  # cannot happen inside the write lock; kept as a hard stop
            raise RuntimeError("seat %d was taken concurrently" % seat)
        db.execute("DELETE FROM candidates WHERE customer_id=?", (cid,))
        self._log(db, "joined", cid, seat, {"order": oid})
        self._outbox(db, "customer_metafields_set", {"customer_id": cid, "ardora.founders_number": seat,
                                                     "ardora.founders_status": status, "ardora.founders_card_activated": False,
                                                     "ardora.founders_discount_code": code})
        self._outbox(db, "discount_code_create", {"code": code, "percent": self.cfg["discount_percent"], "customer_id": cid,
                                                  "usage_limit": 1, "applies_once_per_customer": True})
        self._counter(db)
        card = None
        if self.cfg["card_with_first_order"] and not db.execute(
                "SELECT 1 FROM card_holders WHERE customer_id=? OR phone_hash=?", (cid, ph[0])).fetchone():
            if self.cfg["card_model"] == "stock":
                card = self._bind_stock(db, seat, mid, cid, ph[0], oid, "system")
            else:
                card = self._new_card(db, seat, mid, cid, "system")
                db.execute("INSERT INTO card_holders(customer_id,phone_hash,first_serial,created_at) VALUES (?,?,?,?)",
                           (cid, ph[0], card["serial"], now))
                # the print job itself (with the clear number) lives in print_jobs, not in the outbox
                self._outbox(db, "card_print_queue", {"seat_no": seat, "serial": card["serial"], "order_id": oid,
                                                      "ship_with_order": oid})
        if self._free(db) == 0:
            self._log(db, "programme_closed", None, None, {"claimed": self._claimed(db)})
        return {"customer_id": cid, "seat_no": seat, "number": "%03d/%d" % (seat, self.cfg["cap"]),
                "discount_code": code, "status": status, "card": card}

    def order_cancelled(self, order, event_id=None):
        return self._order_reduced(str(order["id"]), event_id, "orders/cancelled", cancelled=True,
                                   fin=order.get("financial_status"))

    def refund_created(self, refund, event_id=None):
        amount = sum(float(li.get("subtotal", 0)) for li in refund.get("refund_line_items", [])
                     if not (li.get("line_item") or {}).get("gift_card"))
        return self._order_reduced(str(refund["order_id"]), event_id, "refunds/create", refunded=amount)

    def order_updated(self, order, event_id=None):
        """orders/updated: catches state changes whose own notification was lost (cancel, full refund, void)."""
        _, current = self._amounts(order)
        return self._order_reduced(str(order["id"]), event_id, "orders/updated", cancelled=bool(order.get("cancelled_at")),
                                   fin=order.get("financial_status"), current=current)

    def _order_reduced(self, oid, event_id, topic, cancelled=False, refunded=0.0, fin=None, current=None):
        """Rules (await the owner's approval, see FOUNDERS_KURALLAR_ONERISI.md):
        R1 cancelled while provisional -> membership removed, number returns to the pool
        R2 refund leaves the order below the qualifying value while provisional -> same as R1
        R3 the number of a card that was already shipped is retired, never given to someone else
        R4 after the provisional period the membership is final; later refunds are only logged
        V7: the order row is created if the cancel/refund arrives BEFORE orders/paid, so the later paid
        notification (or a waiting phone verification) can never turn a cancelled order into a membership."""
        def tx(db):
            if self._seen(db, event_id, topic):
                return "duplicate"
            self._order_row(db, oid)
            db.execute("UPDATE orders SET cancelled = cancelled OR ?, refunded = refunded + ?, "
                       "financial_status = COALESCE(?, financial_status), "
                       "current_total = CASE WHEN ? IS NULL THEN current_total WHEN current_total IS NULL THEN ? ELSE MIN(current_total, ?) END "
                       "WHERE order_id=?", (int(cancelled), refunded, fin, current, current, current, oid))
            problem = self._order_problem(db, oid)
            if problem and problem != "not_paid_yet":
                gone = db.execute("DELETE FROM candidates WHERE order_id=?", (oid,)).rowcount
                if gone:
                    self._log(db, "candidate_dropped", None, None, {"order": oid, "reason": problem})
            m = db.execute("SELECT id, customer_id, seat_no, status, final_at, discount_code FROM members WHERE order_id=?", (oid,)).fetchone()
            if not m:
                self._log(db, "order_reduced_no_member", None, None, {"order": oid, "topic": topic, "reason": problem})
                return "no_membership"
            mid, cid, seat, status, final_at, code = m
            if not problem:
                self._log(db, "partial_refund_kept", cid, seat, {"order": oid})
                return "kept_partial_refund"
            if self.cfg["provisional_days"] is not None and (status == "active" or self._now() >= final_at):
                self._log(db, "refund_after_final", cid, seat, {"order": oid, "reason": problem})
                return "kept_final"
            card = db.execute("SELECT serial, status FROM cards WHERE seat_no=? AND status!='void'", (seat,)).fetchone()
            shipped = bool(card and card[1] in ("shipped", "delivered"))
            db.execute("DELETE FROM members WHERE id=?", (mid,))
            if shipped:
                db.execute("UPDATE seats SET state='retired', member_id=NULL WHERE seat_no=?", (seat,))
                db.execute("UPDATE cards SET status='void', void_reason='membership_removed', member_id=NULL, updated_at=? WHERE serial=?",
                           (self._now(), card[0]))
                self._card_event(db, card[0], "void", "system", note="membership removed after shipping; number retired")
                outcome = "removed_number_retired"
            else:
                db.execute("UPDATE seats SET state='free', member_id=NULL WHERE seat_no=?", (seat,))
                if card and self.cfg["card_model"] == "stock" and not self.cfg["print_name"]:
                    # V8.1: the card never left and carries no name -> it goes back to unassigned stock (same number)
                    db.execute("UPDATE cards SET status='stock', member_id=NULL, customer_id=NULL, updated_at=? WHERE serial=?",
                               (self._now(), card[0]))
                    self._card_event(db, card[0], "returned_to_stock", "system", note="membership removed before shipping")
                    self._outbox(db, "fulfilment_remove_card", {"order_id": oid, "serial": card[0]})
                elif card:
                    db.execute("UPDATE cards SET status='void', void_reason='membership_removed', member_id=NULL, updated_at=? WHERE serial=?",
                               (self._now(), card[0]))
                    self._card_event(db, card[0], "void", "system", note="membership removed before shipping")
                    # the card never left: the customer does not count as a lifetime card holder
                    db.execute("DELETE FROM card_holders WHERE customer_id=? AND replacements=0 AND first_serial=?", (cid, card[0]))
                outcome = "removed_number_released"
            self._log(db, outcome, cid, seat, {"order": oid, "reason": problem})
            self._outbox(db, "customer_metafields_delete", {"customer_id": cid, "keys": ["ardora.founders_number", "ardora.founders_status",
                                                                                          "ardora.founders_card_activated", "ardora.founders_discount_code"]})
            self._outbox(db, "discount_code_deactivate", {"code": code})
            self._counter(db)
            return outcome

        return self._run(tx)

    # ---------------------------------------------------------------- webhook entry point (V7)
    TOPICS = {"orders/paid": "order_paid", "orders/cancelled": "order_cancelled", "refunds/create": "refund_created",
              "orders/updated": "order_updated"}

    def handle_webhook(self, raw_body, headers, app_secret):
        """What the HTTP handler calls. Returns (http_status, outcome). Shopify retries on non-2xx, and the same
        event can arrive twice, so: verify HMAC on the raw body, check the shop, de-duplicate on X-Shopify-Webhook-Id
        (retries keep it; shopify.dev "Verify webhook deliveries" > Ignoring duplicates). The per-order paid_processed flag
        additionally stops the same order being counted under another delivery/event id. Answer within 5 s: in production
        the handler stores the payload in a queue and returns 200, a worker then runs these methods."""
        h = {k.lower(): v for k, v in headers.items()}
        if not verify_webhook_hmac(raw_body, h.get("x-shopify-hmac-sha256"), app_secret):
            self.security_event("webhook_bad_hmac", "warning", detail={"topic": h.get("x-shopify-topic")})
            return 401, "bad_hmac"
        if h.get("x-shopify-shop-domain") != self.cfg["shop_domain"]:
            self.security_event("webhook_wrong_shop", "critical", detail={"shop": h.get("x-shopify-shop-domain")})
            return 401, "wrong_shop"
        topic = h.get("x-shopify-topic")
        if topic not in self.TOPICS:
            return 200, "ignored_topic"
        event_id = h.get("x-shopify-webhook-id") or h.get("x-shopify-event-id")
        payload = json.loads(raw_body)
        out = getattr(self, self.TOPICS[topic])(payload, event_id=event_id)
        if isinstance(out, dict):
            out = "joined_%03d" % out["seat_no"]
        return 200, out or "no_change"

    # ---------------------------------------------------------------- scheduled job
    def daily(self):
        """Finalise memberships after the provisional period (re-checking the order once more), drop expired candidates."""
        def tx(db):
            now = self._now()
            rows = db.execute("SELECT id, customer_id, seat_no, order_id FROM members WHERE status='provisional' AND final_at<=?", (now,)).fetchall()
            done = 0
            for mid, cid, seat, oid in rows:
                if self._order_problem(db, oid):  # should have been removed already; keep provisional and flag it
                    self._log(db, "finalise_blocked", cid, seat, {"order": oid, "reason": self._order_problem(db, oid)})
                    continue
                db.execute("UPDATE members SET status='active' WHERE id=?", (mid,))
                self._log(db, "finalised", cid, seat)
                self._outbox(db, "customer_metafields_set", {"customer_id": cid, "ardora.founders_status": "active"})
                done += 1
            n = db.execute("DELETE FROM candidates WHERE expires_at<?", (now,)).rowcount
            return {"finalised": done, "expired_candidates": n}

        return self._run(tx)

    # ---------------------------------------------------------------- reward spend (owner decision 2026-12-17)
    def spend_window(self, customer_id, days=30):
        """Qualifying spend of the last `days` days for reward tiers: product total after discounts, without tax,
        shipping and gift cards, minus refunds; cancelled, voided, refunded and test orders count 0.
        Refunds of later orders lower this number but never touch the membership itself."""
        now = self._now()
        db = self._connect()
        try:
            rows = db.execute("SELECT total, current_total, refunded, cancelled, financial_status, test FROM orders "
                              "WHERE customer_id=? AND paid_at IS NOT NULL AND paid_at>=?", (str(customer_id), now - days * DAY)).fetchall()
        finally:
            db.close()
        spend = 0.0
        for total, current, refunded, cancelled, fin, test in rows:
            if cancelled or test or fin in BAD_FINANCIAL or total is None:
                continue
            net = total - refunded
            if current is not None:
                net = min(net, current)
            spend += max(net, 0.0)
        return round(spend, 2)

    # ---------------------------------------------------------------- physical cards (V7)
    CARD_FLOW = ("preparing", "packed", "shipped", "delivered")
    REPLACE_REASONS = ("lost_in_transit", "damaged_in_transit", "printing_error", "stolen", "wrong_card_sent")
    NO_LIMIT_REASONS = ("printing_error", "wrong_card_sent")   # our mistake: does not use the holder's one replacement
    VOID_REASONS = ("lost_in_warehouse", "damaged_in_warehouse", "printing_error", "stolen")

    def _card_event(self, db, serial, status, actor, carrier=None, tracking=None, note=None):
        db.execute("INSERT INTO card_events(serial,at,status,actor,carrier,tracking_number,note) VALUES (?,?,?,?,?,?,?)",
                   (serial, self._now(), status, actor, carrier, tracking, note))

    def _new_card(self, db, seat_no, mid, cid, actor, replaces=None, status="preparing", batch_id=None):
        serial = "AWF-%03d-%s" % (seat_no, secrets.token_hex(3).upper())
        for _ in range(20):  # the UNIQUE index guarantees uniqueness; retry on the (1 in 10^15) collision
            number = new_activation_number()
            ah = activation_hash(number, self.pepper)
            if not db.execute("SELECT 1 FROM cards WHERE activation_hash=?", (ah,)).fetchone():
                break
        else:
            raise RuntimeError("could not draw a unique activation number")
        db.execute("INSERT INTO cards(serial,seat_no,member_id,customer_id,status,activation_hash,activation_last4,replaces,batch_id,updated_at) "
                   "VALUES (?,?,?,?,?,?,?,?,?,?)", (serial, seat_no, mid, cid, status, ah, number[-4:], replaces, batch_id, self._now()))
        db.execute("INSERT INTO print_jobs(serial,activation_number,created_at,batch_id) VALUES (?,?,?,?)",
                   (serial, seal(self.print_key, number), self._now(), batch_id))  # V8.2: encrypted at rest
        self._card_event(db, serial, status, actor, note=("replaces " + replaces) if replaces else None)
        if status != "stock":
            self._log(db, "card_preparing", cid, seat_no, {"serial": serial, "replaces": replaces})
        return {"serial": serial, "activation_last4": number[-4:]}

    def card_create(self, seat_no, actor="system"):
        """One physical card per customer AND per verified phone, for life (card_holders survives membership removal)."""
        def tx(db):
            m = db.execute("SELECT id, customer_id, phone_hash, status FROM members WHERE seat_no=?", (seat_no,)).fetchone()
            if not m:
                raise Rejected("no_member", "Number %03d has no member." % seat_no)
            mid, cid, ph, status = m
            if self.cfg["cards_require_final"] and status != "active":
                raise Rejected("not_final", "Cards are made once the membership is final (after the provisional period).")
            if db.execute("SELECT 1 FROM cards WHERE seat_no=? AND status!='void'", (seat_no,)).fetchone():
                raise Rejected("card_exists", "Number %03d already has a card in progress." % seat_no)
            if db.execute("SELECT 1 FROM card_holders WHERE customer_id=? OR phone_hash=?", (cid, ph)).fetchone():
                raise Rejected("card_already_issued", "This customer or phone number already received a Founders card. Use a replacement with a reason.")
            if self.cfg["card_model"] == "stock":
                card = self._bind_stock(db, seat_no, mid, cid, ph, None, actor)
                if not card:
                    raise Rejected("no_stock_card", "No printed stock card for number %03d. Generate and print the batch first." % seat_no)
                return card
            card = self._new_card(db, seat_no, mid, cid, actor)
            db.execute("INSERT INTO card_holders(customer_id,phone_hash,first_serial,created_at) VALUES (?,?,?,?)",
                       (cid, ph, card["serial"], self._now()))
            return card

        return self._run(tx)

    def card_advance(self, serial, new_status, actor="system", carrier=None, tracking_number=None, note=None):
        def tx(db):
            row = db.execute("SELECT status, seat_no, customer_id, batch_id FROM cards WHERE serial=?", (serial,)).fetchone()
            if not row or row[0] in ("void", "stock"):
                raise Rejected("no_card", "Unknown card, or a stock card that is not bound to a member yet.")
            if new_status == "packed" and row[3] and not db.execute(
                    "SELECT 1 FROM print_batches WHERE batch_id=? AND confirmed_at IS NOT NULL", (row[3],)).fetchone():
                raise Rejected("not_printed", "This card's print batch has not been confirmed as printed yet.")
            flow = self.CARD_FLOW
            if new_status not in flow or flow.index(new_status) != flow.index(row[0]) + 1:
                raise Rejected("bad_step", "A card moves preparing > packed > shipped > delivered, one step at a time.")
            by_hand = carrier == "hand" and db.execute(      # V9.1: only for a member whose Founders order was a local sale
                "SELECT 1 FROM members WHERE seat_no=? AND order_id LIKE 'LS-%'", (row[1],)).fetchone()
            if new_status == "shipped" and not by_hand and not (carrier and carrier != "hand" and tracking_number):
                raise Rejected("tracking_required", "Carrier and tracking number are required to mark a card as shipped.")
            if new_status == "shipped":
                db.execute("UPDATE cards SET carrier=?, tracking_number=? WHERE serial=?", (carrier, tracking_number, serial))
            db.execute("UPDATE cards SET status=?, updated_at=? WHERE serial=?", (new_status, self._now(), serial))
            if new_status == "packed":  # V8: printed and packed -> the clear activation number is destroyed
                db.execute("DELETE FROM print_jobs WHERE serial=?", (serial,))
            self._card_event(db, serial, new_status, actor, carrier, tracking_number, note)
            self._log(db, "card_" + new_status, row[2], row[1], {"serial": serial})

        return self._run(tx)

    def card_replace(self, serial, reason, actor):
        """Replacement for a card that was lost/damaged in transit or misprinted. Old card's activation number stops working,
        the new one gets a new serial; the holder keeps one live card. Limited by card_replacements_max."""
        if reason not in self.REPLACE_REASONS:
            raise Rejected("bad_reason", "Replacement reason must be one of: " + ", ".join(self.REPLACE_REASONS))

        def tx(db):
            row = db.execute("SELECT status, seat_no, member_id, customer_id FROM cards WHERE serial=?", (serial,)).fetchone()
            if not row or row[0] == "void" or not row[2]:
                raise Rejected("no_card", "Unknown card.")
            status, seat, mid, cid = row
            holder = db.execute("SELECT replacements FROM card_holders WHERE customer_id=?", (cid,)).fetchone()
            counts = reason not in self.NO_LIMIT_REASONS
            if counts and holder and holder[0] >= self.cfg["card_replacements_max"]:
                raise Rejected("replacement_limit", "This holder already had a replacement card.")
            if reason == "printing_error" and status not in ("preparing", "packed"):
                raise Rejected("bad_reason", "Printing errors are replaced before shipping.")
            if reason != "printing_error" and status not in ("shipped", "delivered"):
                raise Rejected("bad_reason", "Transit replacements are for shipped cards.")
            db.execute("UPDATE cards SET status='void', void_reason=?, updated_at=? WHERE serial=?", (reason, self._now(), serial))
            db.execute("DELETE FROM print_jobs WHERE serial=?", (serial,))
            self._card_event(db, serial, "void", actor, note=reason)
            self._sec(db, "card_voided", "warning" if reason in ("stolen", "wrong_card_sent") else "info", "card:" + serial, {"reason": reason})
            if counts:
                db.execute("UPDATE card_holders SET replacements=replacements+1 WHERE customer_id=?", (cid,))
            batch = None
            if self.cfg["card_model"] == "stock":  # a replacement is a one-card print batch: same approval + purge rules
                batch = "R-" + secrets.token_hex(4).upper()
                db.execute("INSERT INTO print_batches(batch_id,kind,cards,created_at,created_by) VALUES (?,?,?,?,?)",
                           (batch, "replacement", 1, self._now(), actor))
            return self._new_card(db, seat, mid, cid, actor, replaces=serial, batch_id=batch)

        return self._run(tx)

    def card_history(self, serial):
        db = self._connect()
        try:
            return [dict(zip(("at", "status", "actor", "carrier", "tracking_number", "note"), r)) for r in
                    db.execute("SELECT at,status,actor,carrier,tracking_number,note FROM card_events WHERE serial=? ORDER BY id", (serial,))]
        finally:
            db.close()

    def cards_list(self):
        db = self._connect()
        try:
            rows = db.execute("SELECT printf('%03d',c.seat_no), c.serial, c.status, IFNULL(c.carrier,''), IFNULL(c.tracking_number,''), "
                              "IFNULL(c.replaces,''), IFNULL(c.void_reason,''), datetime(c.updated_at,'unixepoch') FROM cards c ORDER BY c.seat_no, c.updated_at").fetchall()
            keys = ("number", "serial", "status", "carrier", "tracking_number", "replaces", "void_reason", "updated_utc")
            return [dict(zip(keys, r)) for r in rows]
        finally:
            db.close()

    def cards_due(self):
        """Final members without a card yet: the fulfilment to-do list."""
        db = self._connect()
        try:
            return [r[0] for r in db.execute(
                "SELECT m.seat_no FROM members m WHERE m.status='active' AND NOT EXISTS "
                "(SELECT 1 FROM card_holders h WHERE h.customer_id=m.customer_id OR h.phone_hash=m.phone_hash) ORDER BY m.seat_no")]
        finally:
            db.close()

    # ---------------------------------------------------------------- V8 security event log
    def _sec(self, db, kind, severity="info", subject=None, detail=None):
        db.execute("INSERT INTO security_events(at,kind,severity,subject,detail) VALUES (?,?,?,?,?)",
                   (self._now(), kind, severity, redact(subject),
                    redact(json.dumps(detail, sort_keys=True)) if detail is not None else None))

    def security_event(self, kind, severity="info", subject=None, detail=None):
        self._run(lambda db: self._sec(db, kind, severity, subject, detail))

    def security_log(self, limit=200):
        db = self._connect()
        try:
            return [dict(zip(("at", "kind", "severity", "subject", "detail"), r)) for r in db.execute(
                "SELECT at,kind,severity,subject,detail FROM security_events ORDER BY id DESC LIMIT ?", (int(limit),))]
        finally:
            db.close()

    def security_alerts(self):
        """Thresholds from ALERTS. In production a scheduled job calls this every 5 minutes and sends the result to
        the owner's alert channel (email/Slack). This prototype only returns it."""
        now = self._now()
        db = self._connect()
        try:
            out = []
            for kind, count, window, sev in ALERTS:
                n = db.execute("SELECT COUNT(*) FROM security_events WHERE kind=? AND at>=?", (kind, now - window)).fetchone()[0]
                if n >= count:
                    out.append({"kind": kind, "count": n, "window_s": window, "severity": sev})
            return out
        finally:
            db.close()

    # ---------------------------------------------------------------- V8 physical card activation (no QR)
    ACT_ERROR = "We couldn't verify this card. Please check the number and the phone number, then try again."

    def _act_locked(self, db, cid):
        now = self._now()
        k, win = self.cfg["act_fail_max"], self.cfg["act_fail_window_s"]
        since = now - self.cfg["act_lock_s"]
        rows = [r[0] for r in db.execute("SELECT at FROM activation_attempts WHERE customer_id=? AND kind='fail' AND at>=? ORDER BY at",
                                         (cid, since - win)).fetchall()]
        return any(rows[i + k - 1] - rows[i] <= win and rows[i + k - 1] >= since for i in range(len(rows) - k + 1))

    def _act_card(self, db, cid, number, ph):
        """The card is accepted only if ALL hold: the number exists, it belongs to THIS logged-in customer, the card is
        not void, it has left the warehouse, and the phone matches the verified phone of the membership. Every failure
        gives the same answer so the form cannot be used to test numbers."""
        if not number or not ph:
            return None
        card = db.execute("SELECT serial, customer_id, status, activated_at, seat_no, activation_last4 FROM cards WHERE activation_hash=?",
                          (activation_hash(number, self.pepper),)).fetchone()
        if not card or card[1] != cid or card[2] == "void":
            return None
        if self.cfg["act_requires_shipped"] and card[2] not in ("shipped", "delivered"):
            return None
        holder = db.execute("SELECT phone_hash FROM card_holders WHERE customer_id=?", (cid,)).fetchone()
        if not holder or not hmac.compare_digest(holder[0], ph):
            return None
        return card

    def _act_inputs(self, raw_number, raw_phone):
        number = normalize_activation(raw_number)
        try:
            ph = phone_hash(self._checked_phone(raw_phone), self.pepper)
            last2 = normalize_phone(raw_phone)[-2:]
        except Rejected:
            ph, last2 = None, None
        return number, ph, last2

    def _act_fail(self, db, cid, serial, iph, reason):
        db.execute("INSERT INTO activation_attempts(at,kind,customer_id,serial,ip_hash) VALUES (?,?,?,?,?)",
                   (self._now(), "fail", cid, serial, iph))
        self._sec(db, "activation_failed", "warning", "customer:" + cid, {"reason": reason})
        if self._act_locked(db, cid):
            self._sec(db, "activation_locked", "critical", "customer:" + cid)

    def activation_start(self, customer_id, raw_number, raw_phone, ip=None):
        """Step 1 of 'Activate Your Founders Card': the logged-in customer (app proxy logged_in_customer_id) types the
        16-digit number and their phone. If it all matches, a verification SMS is requested (outbox only here)."""
        cid = str(customer_id)
        number, ph, last2 = self._act_inputs(raw_number, raw_phone)
        iph = self._ip_hash(ip)

        def tx(db):
            now = self._now()
            if self._act_locked(db, cid):
                return "locked"
            if iph and db.execute("SELECT COUNT(*) FROM activation_attempts WHERE ip_hash=? AND kind='fail' AND at>=?",
                                  (iph, now - DAY)).fetchone()[0] >= self.cfg["act_fail_per_ip_day"]:
                self._sec(db, "activation_ip_limited", "warning", "ip:" + iph[:12])
                return "ip_limited"
            card = self._act_card(db, cid, number, ph)
            if not card:
                self._act_fail(db, cid, None, iph, "no_match")
                return "fail"
            if card[3]:
                return "already"
            last = db.execute("SELECT MAX(at) FROM phone_attempts WHERE customer_id=? AND kind='send'", (cid,)).fetchone()[0]
            if last is not None and now - last < self.cfg["phone_send_cooldown_s"]:
                return "cooldown"
            if self._count(db, "phone_hash", ph, "send", now - 3600) >= self.cfg["phone_send_per_phone_hour"]:
                return "sms_limited"
            db.execute("INSERT INTO activation_attempts(at,kind,customer_id,serial,ip_hash) VALUES (?,?,?,?,?)", (now, "start", cid, card[0], iph))
            db.execute("INSERT INTO phone_attempts(at,kind,customer_id,phone_hash,ip_hash) VALUES (?,?,?,?,?)", (now, "send", cid, ph, iph))
            self._outbox(db, "sms_verification_start", {"customer_id": cid, "phone_last2": last2, "purpose": "card_activation"})
            self._sec(db, "sms_requested", "info", "customer:" + cid, {"purpose": "card_activation"})
            return {"sms_sent": True, "phone_last2": last2}

        out = self._run(tx)
        errors = {"locked": ("too_many_attempts", "Too many attempts. Please try again in an hour."),
                  "ip_limited": ("rate_limited", "Too many attempts. Please try again later."),
                  "fail": ("card_not_verified", self.ACT_ERROR),
                  "already": ("already_activated", "This card is already activated."),
                  "cooldown": ("cooldown", "Please wait a minute before requesting a new code."),
                  "sms_limited": ("rate_limited", "Too many codes for this number. Please try again later.")}
        if isinstance(out, str):
            raise Rejected(*errors[out])
        return out

    def activation_confirm(self, customer_id, raw_number, raw_phone, provider_approved, ip=None):
        """Step 2: the SMS provider says whether the code was right. Single use: the conditional UPDATE means two
        parallel confirmations can activate a card only once."""
        cid = str(customer_id)
        number, ph, _ = self._act_inputs(raw_number, raw_phone)
        iph = self._ip_hash(ip)

        def tx(db):
            now = self._now()
            if self._act_locked(db, cid):
                return "locked"
            card = self._act_card(db, cid, number, ph)
            if not card:
                self._act_fail(db, cid, None, iph, "no_match_confirm")
                return "fail"
            serial = card[0]
            started = db.execute("SELECT MAX(at) FROM activation_attempts WHERE customer_id=? AND serial=? AND kind='start'",
                                 (cid, serial)).fetchone()[0]
            if started is None or now - started > self.cfg["phone_code_ttl_s"]:
                return "expired"
            if not provider_approved:
                self._act_fail(db, cid, serial, iph, "wrong_code")
                return "wrong_code"
            if db.execute("UPDATE cards SET activated_at=?, activated_customer=? WHERE serial=? AND activated_at IS NULL",
                          (now, cid, serial)).rowcount != 1:
                return "already"
            db.execute("INSERT INTO activation_attempts(at,kind,customer_id,serial,ip_hash) VALUES (?,?,?,?,?)", (now, "ok", cid, serial, iph))
            self._card_event(db, serial, "activated", "customer:" + cid)
            self._log(db, "card_activated", cid, card[4], {"serial": serial})
            self._outbox(db, "customer_metafields_set", {"customer_id": cid, "ardora.founders_card_activated": True,
                                                         "ardora.founders_card_last4": card[5]})
            self._sec(db, "card_activated", "info", "customer:" + cid)
            return {"activated": True, "number": "%03d/%d" % (card[4], self.cfg["cap"]), "last4": card[5]}

        out = self._run(tx)
        errors = {"locked": ("too_many_attempts", "Too many attempts. Please try again in an hour."),
                  "fail": ("card_not_verified", self.ACT_ERROR),
                  "expired": ("code_expired", "This code has expired. Please request a new one."),
                  "wrong_code": ("wrong_code", "That code is not correct."),
                  "already": ("already_activated", "This card is already activated.")}
        if isinstance(out, str):
            raise Rejected(*errors[out])
        return out

    def print_jobs(self):
        """Fulfilment: cards waiting to be printed. V8 (per_member) listed the clear number here; V8.1 (stock) never
        does: clear numbers leave the server only through print_export() with the owner's approval."""
        db = self._connect()
        try:
            if self.cfg["card_model"] == "per_member":
                return [{"serial": r[0], "activation_number": unseal(self.print_key, r[1]), "created_at": r[2]} for r in
                        db.execute("SELECT serial, activation_number, created_at FROM print_jobs ORDER BY created_at")]
            return [dict(zip(("serial", "batch_id", "created_at"), r)) for r in
                    db.execute("SELECT serial, batch_id, created_at FROM print_jobs ORDER BY created_at, serial")]
        finally:
            db.close()

    # ---------------------------------------------------------------- V8.1 pre-generated card stock (audit P0-6)
    def _bind_stock(self, db, seat, mid, cid, ph, oid, actor):
        """Atomically bind the printed stock card of collection no. `seat` to this member (conditional UPDATE inside
        the allocation transaction). No stock card -> the membership still starts, the owner is alerted."""
        row = db.execute("SELECT c.serial, c.activation_last4 FROM cards c JOIN print_batches b ON b.batch_id=c.batch_id "
                         "WHERE c.seat_no=? AND c.status='stock' AND b.confirmed_at IS NOT NULL", (seat,)).fetchone()
        if not row or db.execute("UPDATE cards SET status='preparing', member_id=?, customer_id=?, updated_at=? "
                                 "WHERE serial=? AND status='stock'", (mid, cid, self._now(), row[0])).rowcount != 1:
            self._sec(db, "card_stock_missing", "warning", "number:%03d" % seat)
            self._outbox(db, "owner_alert", {"kind": "card_stock_missing", "seat_no": seat}, key="stock-missing:%d:%s" % (seat, mid))
            return None
        db.execute("INSERT INTO card_holders(customer_id,phone_hash,first_serial,created_at) VALUES (?,?,?,?)", (cid, ph, row[0], self._now()))
        self._card_event(db, row[0], "preparing", actor, note="bound to member")
        self._log(db, "card_bound", cid, seat, {"serial": row[0]})
        self._outbox(db, "card_pack_with_order", {"seat_no": seat, "serial": row[0], "order_id": oid, "ship_with_order": oid,
                                                  "print_name": bool(self.cfg["print_name"])})
        return {"serial": row[0], "activation_last4": row[1]}

    def card_batch_generate(self, actor):
        """Owner: make the unassigned stock, one card per collection number that has no live card (001..CAP; retired
        numbers are skipped). Returns counts only. Clear numbers stay in print_jobs until print_export/print_confirm."""
        def tx(db):
            batch = "S-" + secrets.token_hex(4).upper()
            seats = [r[0] for r in db.execute(
                "SELECT s.seat_no FROM seats s WHERE s.state!='retired' AND NOT EXISTS "
                "(SELECT 1 FROM cards c WHERE c.seat_no=s.seat_no AND c.status!='void') ORDER BY s.seat_no")]
            if not seats:
                raise Rejected("nothing_to_print", "Every collection number already has a card.")
            db.execute("INSERT INTO print_batches(batch_id,kind,cards,created_at,created_by) VALUES (?,?,?,?,?)",
                       (batch, "stock", len(seats), self._now(), actor))
            for seat in seats:
                self._new_card(db, seat, None, None, actor, status="stock", batch_id=batch)
            self._sec(db, "card_batch_generated", "info", "batch:" + batch, {"cards": len(seats), "actor": actor})
            return {"batch_id": batch, "cards": len(seats), "first": "%03d" % seats[0], "last": "%03d" % seats[-1]}
        return self._run(tx)

    PRINT_NOTE = "Membership number. Not a payment card."

    def print_export(self, batch_id, actor, owner_approved=False):
        """One-time export of a batch for the card printer. Needs the owner's explicit approval flag; a second export
        is refused. Production: the file is encrypted to the printer's public key and sent over SFTP, never by email
        or chat (PRODUCTION_INFRASTRUCTURE_PLAN.md). The export itself is logged without any number."""
        if owner_approved is not True:
            raise Rejected("approval_required", "Printing real card numbers needs the owner's approval.")

        def tx(db):
            b = db.execute("SELECT exported_at FROM print_batches WHERE batch_id=?", (batch_id,)).fetchone()
            if not b:
                raise Rejected("no_batch", "Unknown print batch.")
            if b[0]:
                self._sec(db, "print_export_repeat", "critical", "batch:" + batch_id, {"actor": actor})
                return "repeat"
            rows = db.execute("SELECT printf('%03d', c.seat_no), c.serial, p.activation_number FROM print_jobs p JOIN cards c "
                              "ON c.serial=p.serial WHERE p.batch_id=? AND c.status!='void' ORDER BY c.seat_no", (batch_id,)).fetchall()
            db.execute("UPDATE print_batches SET exported_at=?, exported_by=? WHERE batch_id=?", (self._now(), actor, batch_id))
            self._sec(db, "print_export", "warning", "batch:" + batch_id, {"cards": len(rows), "actor": actor})
            out = io.StringIO()
            w = csv.writer(out)
            w.writerow(["collection_no", "serial", "activation_number", "back_text"])
            for seat, serial, sealed in rows:
                number = unseal(self.print_key, sealed)
                w.writerow(["%s/%d" % (seat, self.cfg["cap"]), serial, " ".join(number[i:i + 4] for i in range(0, 16, 4)), self.PRINT_NOTE])
            return {"batch_id": batch_id, "cards": len(rows), "csv": out.getvalue()}
        out = self._run(tx)
        if out == "repeat":
            raise Rejected("already_exported", "This batch was already exported. Void and reprint lost cards instead.")
        return out

    def print_confirm(self, batch_id, actor):
        """The printer confirmed the batch: clear numbers are deleted from the server for good."""
        def tx(db):
            b = db.execute("SELECT exported_at, confirmed_at FROM print_batches WHERE batch_id=?", (batch_id,)).fetchone()
            if not b or not b[0]:
                raise Rejected("not_exported", "Export the batch before confirming it.")
            if b[1]:
                return {"batch_id": batch_id, "purged": 0}
            n = db.execute("DELETE FROM print_jobs WHERE batch_id=?", (batch_id,)).rowcount
            db.execute("UPDATE print_batches SET confirmed_at=?, confirmed_by=? WHERE batch_id=?", (self._now(), actor, batch_id))
            self._sec(db, "print_confirmed", "info", "batch:" + batch_id, {"purged": n, "actor": actor})
            return {"batch_id": batch_id, "purged": n}
        out = self._run(tx)
        db = self._connect()
        try:  # fold the WAL back into the database so no copy of the purged pages stays in the -wal file
            db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        finally:
            db.close()
        return out

    def card_void(self, serial, reason, actor):
        """Unassigned stock card lost, damaged, misprinted or stolen in the warehouse: its number stops working.
        card_batch_generate() then makes a new card for that collection number. Bound cards use card_replace()."""
        if reason not in self.VOID_REASONS:
            raise Rejected("bad_reason", "Void reason must be one of: " + ", ".join(self.VOID_REASONS))

        def tx(db):
            row = db.execute("SELECT status, seat_no FROM cards WHERE serial=?", (serial,)).fetchone()
            if not row or row[0] != "stock":
                raise Rejected("not_stock", "Only unassigned stock cards are voided here; use a replacement for a member's card.")
            db.execute("UPDATE cards SET status='void', void_reason=?, updated_at=? WHERE serial=?", (reason, self._now(), serial))
            db.execute("DELETE FROM print_jobs WHERE serial=?", (serial,))
            self._card_event(db, serial, "void", actor, note=reason)
            self._sec(db, "card_voided", "warning" if reason == "stolen" else "info", "card:" + serial, {"reason": reason})
            return {"serial": serial, "seat_no": row[1], "status": "void"}
        return self._run(tx)

    def card_stock(self):
        db = self._connect()
        try:
            q = lambda s, *a: db.execute(s, a).fetchone()[0]
            return {"stock": q("SELECT COUNT(*) FROM cards WHERE status='stock'"),
                    "bound": q("SELECT COUNT(*) FROM cards WHERE status IN ('preparing','packed','shipped','delivered')"),
                    "void": q("SELECT COUNT(*) FROM cards WHERE status='void'"),
                    "batches": [dict(zip(("batch_id", "kind", "cards", "exported", "confirmed"), r)) for r in db.execute(
                        "SELECT batch_id, kind, cards, exported_at IS NOT NULL, confirmed_at IS NOT NULL FROM print_batches ORDER BY created_at")]}
        finally:
            db.close()

    # ---------------------------------------------------------------- V8.2 counter reconciliation
    def counter_reconcile(self):
        """Places left as shown on the site must equal the seat records. Returns the true numbers and any mismatch
        with the last counter that was queued for Shopify; on a mismatch the correct counter is queued again."""
        def tx(db):
            seats = dict(db.execute("SELECT state, COUNT(*) FROM seats GROUP BY state").fetchall())
            members = db.execute("SELECT COUNT(*) FROM members").fetchone()[0]
            truth = {"cap": self.cfg["cap"], "claimed": seats.get("assigned", 0), "retired": seats.get("retired", 0),
                     "remaining": seats.get("free", 0), "members": members}
            problems = []
            if truth["claimed"] != members:
                problems.append("claimed_seats_vs_members")
            if truth["claimed"] + truth["retired"] + truth["remaining"] != self.cfg["cap"]:
                problems.append("seat_total_vs_cap")
            last = db.execute("SELECT payload FROM outbox WHERE action='shop_metafields_set' ORDER BY id DESC LIMIT 1").fetchone()
            shown = json.loads(last[0]) if last else None
            if shown is None or shown.get("ardora.founders_remaining") != truth["remaining"] or \
                    shown.get("ardora.founders_claimed") != truth["claimed"]:
                problems.append("public_counter_out_of_date")
                self._counter(db)
            if problems:
                self._sec(db, "counter_mismatch", "warning", "founders", {"problems": problems})
            truth["problems"] = problems
            return truth
        return self._run(tx)

    # ---------------------------------------------------------------- V8.2 phone change (through a support ticket)
    def phone_change(self, customer_id, raw_new_phone, provider_approved, actor, ticket=None):
        """Staff-assisted change of the verified phone, after the customer confirmed the NEW number by SMS
        (provider_approved). One change per 365 days. Membership, phone record and lifetime card holder record move to
        the new number in one transaction; the old number is free again only for this customer's history, never reused
        to create a second membership."""
        cid = str(customer_id)
        e164 = self._checked_phone(raw_new_phone)
        new = phone_hash(e164, self.pepper)
        if not provider_approved:
            raise Rejected("wrong_code", "The new number was not verified.")

        def tx(db):
            now = self._now()
            m = db.execute("SELECT phone_hash FROM members WHERE customer_id=?", (cid,)).fetchone()
            if not m:
                raise Rejected("not_member", "No Founders membership for this account.")
            if db.execute("SELECT 1 FROM phones WHERE phone_hash=? AND customer_id!=?", (new, cid)).fetchone() or \
                    db.execute("SELECT 1 FROM card_holders WHERE phone_hash=? AND customer_id!=?", (new, cid)).fetchone():
                self._sec(db, "phone_change_refused", "warning", "customer:" + cid, {"reason": "number_in_use"})
                raise Rejected("phone_in_use", "This number is already used by another account.")
            last = db.execute("SELECT MAX(at) FROM history WHERE kind='phone_changed' AND customer_id=?", (cid,)).fetchone()[0]
            if last is not None and now - last < 365 * DAY:
                raise Rejected("phone_change_limit", "The phone number can be changed once a year. Please contact us.")
            db.execute("UPDATE phones SET phone_hash=?, phone_last2=?, verified_at=? WHERE customer_id=?", (new, e164[-2:], now, cid))
            db.execute("UPDATE members SET phone_hash=? WHERE customer_id=?", (new, cid))
            db.execute("UPDATE card_holders SET phone_hash=? WHERE customer_id=?", (new, cid))
            self._log(db, "phone_changed", cid, None, {"actor": actor, "ticket": ticket})
            self._sec(db, "phone_changed", "info", "customer:" + cid, {"actor": actor, "ticket": ticket})
            return {"customer_id": cid, "phone_last2": e164[-2:]}
        return self._run(tx)

    # ---------------------------------------------------------------- V8.1 what Monthly Rewards require (audit P0-5)
    def reward_gate(self, customer_id, require_activation=True):
        """None when the customer may claim a monthly reward, else the reason. All checks are server-side:
        a Founders membership that is final (not provisional), the verified phone of that membership, and a card
        that THIS account activated (single use) and that is not void for membership removal."""
        cid = str(customer_id)
        db = self._connect()
        try:
            m = db.execute("SELECT status, phone_hash FROM members WHERE customer_id=?", (cid,)).fetchone()
            if not m:
                return "not_member"
            if m[0] != "active":
                return "membership_not_final"
            p = db.execute("SELECT phone_hash FROM phones WHERE customer_id=?", (cid,)).fetchone()
            if not p or not hmac.compare_digest(p[0], m[1]):
                return "phone_not_verified"
            if require_activation and not db.execute(
                    "SELECT 1 FROM cards WHERE customer_id=? AND activated_customer=? AND activated_at IS NOT NULL AND "
                    "(status!='void' OR void_reason IN ('lost_in_transit','damaged_in_transit','stolen'))", (cid, cid)).fetchone():
                return "card_not_activated"
            return None
        finally:
            db.close()

    # ---------------------------------------------------------------- V8 backup and recovery
    def backup(self, dest_path):
        """Online, consistent copy (SQLite backup API) followed by an integrity check of the copy.
        Production: PostgreSQL point-in-time recovery + a nightly encrypted dump kept 30 days (BACKUP_AND_RECOVERY in the report)."""
        src = self._connect()
        dst = sqlite3.connect(dest_path)
        try:
            src.backup(dst)
            ok = dst.execute("PRAGMA integrity_check").fetchone()[0]
            members = dst.execute("SELECT COUNT(*) FROM members").fetchone()[0]
        finally:
            dst.close()
            src.close()
        if ok != "ok":
            raise RuntimeError("backup failed integrity check: " + ok)
        return {"path": dest_path, "integrity": ok, "members": members}

    def restore(self, backup_path):
        """Restore from a verified backup (service stopped). Refuses a copy that fails the integrity check."""
        src = sqlite3.connect(backup_path)
        try:
            ok = src.execute("PRAGMA integrity_check").fetchone()[0]
            if ok != "ok":
                raise RuntimeError("backup is damaged: " + ok)
            dst = sqlite3.connect(self.path)
            try:
                src.backup(dst)
            finally:
                dst.close()
        finally:
            src.close()
        return self.stats()

    # ---------------------------------------------------------------- admin data
    def stats(self):
        db = self._connect()
        try:
            q = lambda s, *a: db.execute(s, a).fetchone()[0]
            free = q("SELECT COUNT(*) FROM seats WHERE state='free'")
            return {
                "cap": self.cfg["cap"],
                "members": q("SELECT COUNT(*) FROM members"),
                "claimed": q("SELECT COUNT(*) FROM seats WHERE state='assigned'"),
                "provisional": q("SELECT COUNT(*) FROM members WHERE status='provisional'"),
                "active": q("SELECT COUNT(*) FROM members WHERE status='active'"),
                "remaining": free,
                "retired_numbers": q("SELECT COUNT(*) FROM seats WHERE state='retired'"),
                "open": free > 0,
                "waiting_for_phone": q("SELECT COUNT(*) FROM candidates"),
                "verified_phones": q("SELECT COUNT(*) FROM phones"),
                "discount_uses": q("SELECT COUNT(*) FROM discount_uses"),
                "cards": dict(db.execute("SELECT status, COUNT(*) FROM cards GROUP BY status").fetchall()),
                "card_holders": q("SELECT COUNT(*) FROM card_holders"),
                "cards_activated": q("SELECT COUNT(*) FROM cards WHERE activated_at IS NOT NULL AND status!='void'"),
                "outbox_pending": q("SELECT COUNT(*) FROM outbox WHERE status='pending'"),
                "outbox_dead": q("SELECT COUNT(*) FROM outbox WHERE status='dead'"),
                "cards_due": q("SELECT COUNT(*) FROM members m WHERE m.status='active' AND NOT EXISTS "
                               "(SELECT 1 FROM card_holders h WHERE h.customer_id=m.customer_id OR h.phone_hash=m.phone_hash)"),
            }
        finally:
            db.close()

    def export_csv(self):
        """Admin export. No phone number (only its last two digits) and no name: names stay in Shopify."""
        db = self._connect()
        try:
            rows = db.execute("""
              SELECT printf('%03d', m.seat_no), m.customer_id, m.order_id, m.status, datetime(m.joined_at,'unixepoch'),
                     datetime(m.final_at,'unixepoch'), '**' || p.phone_last2, IFNULL(c.serial,''), IFNULL(c.status,'not created'),
                     IFNULL(c.carrier,''), IFNULL(c.tracking_number,''), m.discount_code,
                     (SELECT COUNT(*) FROM discount_uses d WHERE d.member_id=m.id)
              FROM members m JOIN phones p ON p.customer_id=m.customer_id LEFT JOIN cards c ON c.member_id=m.id AND c.status!='void'
              ORDER BY m.seat_no""").fetchall()
        finally:
            db.close()
        out = io.StringIO()
        w = csv.writer(out)
        w.writerow(["number", "shopify_customer_id", "order_id", "status", "joined_utc", "final_utc", "phone_verified",
                    "card_serial", "card_status", "carrier", "tracking_number", "discount_code", "discount_uses"])
        for r in rows:  # V7: neutralise spreadsheet formulas in exported cells
            w.writerow(["'" + str(v) if isinstance(v, str) and v[:1] in ("=", "+", "-", "@") else v for v in r])
        return out.getvalue()


# ------------------------------------------------------------------------------------------- admin API (V7)
ROLES = {
    "viewer": {"stats", "cards_list", "cards_due", "card_history"},
    "fulfilment": {"stats", "cards_list", "cards_due", "card_history", "card_create", "card_advance", "print_jobs"},
    "owner": {"stats", "cards_list", "cards_due", "card_history", "card_create", "card_advance", "card_replace",
              "export_csv", "audit_log", "set_setting", "get_settings", "security_log", "security_alerts", "print_jobs",
              # V8.1 card stock: only the owner can create stock, export clear numbers, confirm printing and void cards
              "card_batch_generate", "print_export", "print_confirm", "card_void", "card_stock",
              "counter_reconcile", "phone_change"},
}
# V8.3: module actions ("service.method") of the loyalty, inventory, production, collection and support services.
# Each role lists exactly what it may call; anything else is refused and audited.
MODULE_ROLES = {
    "viewer": {"admin.overview", "inventory.alerts", "inventory.catalogue", "production.queue", "production.capacity",
               "production.qc_summary", "support.queue", "support.stats", "rewards.calendar", "rewards.report", "milestones.undelivered"},
    "fulfilment": {"admin.overview", "inventory.alerts", "inventory.record_stock", "production.queue", "production.capacity",
                   "production.job_start", "production.job_printed", "production.qc_record", "production.plan_jobs", "production.qc_summary",
                   "support.queue", "support.staff_reply", "support.stats", "milestones.undelivered", "milestones.mark_shipped",
                   "collection.mark_shipped", "rewards.gift_shipped"},
}
MODULE_ROLES["owner"] = MODULE_ROLES["fulfilment"] | MODULE_ROLES["viewer"] | {
    "inventory.gift_upsert", "inventory.gift_activate", "inventory.gift_pause", "inventory.suggestions", "inventory.export_csv",
    "inventory.import_csv", "production.spec_set", "production.cost", "production.apply_cost_to_inventory", "production.printer_set",
    "production.sync_capacity_to_inventory", "production.job_add", "rewards.campaign_create", "rewards.campaign_update",
    "rewards.campaign_approve", "rewards.campaign_pause", "rewards.campaign_resume", "rewards.campaign_cancel", "rewards.set_setting",
    "milestones.define", "milestones.activate", "milestones.retire", "milestones.surprise_create", "collection.piece_upsert",
    "collection.piece_activate", "collection.true_cost", "collection.admin_grant", "support.escalate_overdue"}

ACTOR_ACTIONS = ("card_create", "card_advance", "card_replace", "set_setting", "card_batch_generate", "print_export",
                 "print_confirm", "card_void", "phone_change")


class AdminAPI:
    """Embedded admin page backend. Every call carries the Shopify session token from App Bridge.
    Staff are allow-listed by Shopify user id (the token's 'sub'); roles limit what each person can do.
    Every call, allowed or refused, is written to admin_audit (not deletable through this API)."""

    def __init__(self, svc, api_key, api_secret, staff, services=None):
        self.svc, self.api_key, self.api_secret, self.staff = svc, api_key, api_secret, dict(staff)
        self.services = dict(services or {})   # V8.3: {"inventory": Inventory, "production": Production, ...}

    def _audit(self, actor, action, allowed, detail=None):
        db = self.svc._tx()
        try:
            db.execute("INSERT INTO admin_audit(at,actor,action,allowed,detail) VALUES (?,?,?,?,?)",
                       (self.svc._now(), actor, action, int(allowed), json.dumps(detail) if detail else None))
            db.execute("COMMIT")
        finally:
            db.close()

    def call(self, token, action, **kw):
        try:
            claims = verify_session_token(token, self.api_key, self.api_secret, self.svc.cfg["shop_domain"], now=self.svc.clock())
        except Rejected:
            self._audit("anonymous", action, False, {"reason": "bad_token"})
            self.svc.security_event("admin_bad_token", "warning", detail={"action": action})
            raise
        actor = "staff:" + str(claims.get("sub"))
        role = self.staff.get(str(claims.get("sub")))
        allowed = ROLES.get(role, set()) | MODULE_ROLES.get(role, set()) if role else set()
        if not role or action not in allowed or ("." in action and action.split(".", 1)[0] not in self.services):
            self._audit(actor, action, False, {"reason": "not_allowed", "role": role})
            self.svc.security_event("admin_denied", "warning", actor, {"action": action, "role": role})
            raise Rejected("forbidden", "You do not have access to this action.")
        if action == "audit_log":
            result = self.audit_log()
        elif "." in action:   # V8.3 module action: actor (and role) always come from the verified token, never the caller
            name, method = action.split(".", 1)
            target = self.services[name]
            fn = target if callable(target) and method == "overview" else getattr(target, method)
            params = inspect.signature(fn).parameters
            for k in ("actor", "role", "inspector", "staff"):
                kw.pop(k, None)
            if "actor" in params:
                kw["actor"] = actor
            if "role" in params:
                kw["role"] = role
            if "inspector" in params:
                kw["inspector"] = actor
            if "staff" in params:
                kw["staff"] = actor
            try:
                inspect.signature(fn).bind(**kw)
            except TypeError:   # V8.3 review: unknown / missing arguments were a 500 and left no audit row
                self._audit(actor, action, False, {"reason": "bad_arguments"})
                raise Rejected("bad_request", "Invalid arguments for this action.")
            result = fn(**kw)
        else:
            fn = getattr(self.svc, action)
            if action in ACTOR_ACTIONS:
                kw["actor"] = actor
            result = fn(**kw)
        self._audit(actor, action, True, {k: v for k, v in kw.items() if k != "actor"} or None)  # results (e.g. print CSV) are never audited
        return result

    def audit_log(self):
        db = self.svc._connect()
        try:
            return [dict(zip(("at", "actor", "action", "allowed", "detail"), r)) for r in
                    db.execute("SELECT at,actor,action,allowed,detail FROM admin_audit ORDER BY id")]
        finally:
            db.close()
