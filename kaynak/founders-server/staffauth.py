"""V9.0 staff sign-in for the owner panel (independent audit F08).

  * access key: random, shown once, stored as a hash, valid KEY_DAYS; it only opens a session, the web server never
    accepts it for anything else. rotate_key() replaces it, deactivate() ends it; both end the person's sessions;
  * second step: owners must confirm a 6-digit code (TOTP, RFC 6238) from an authenticator app. A code works once.
    Eight single-use recovery codes are shown at setup. The TOTP secret is stored encrypted (vault.py);
  * session: random id stored as a hash, ends after IDLE minutes without use, after ABSOLUTE hours at the latest, at
    logout, or when the owner ends it. The role is read from the staff row on every call;
  * failed sign-ins are counted in the database per person + address, per person and per address. Once blocked, further
    tries are refused without checking the key and without writing anything.
V9.1:
  * a stranger who keeps guessing can't lock a real person out: the per-person limit does not count for an address that person
    signed in from during the last 30 days (the limits per address and per person + address still do);
  * in production operators need the second step too;
  * a sign-in from a new address is written to the audit log as auth.new_address;
  * recover_owner() is the emergency way back in after a lost phone and key. It works only on the server itself
    (tools/owner_recovery.py), needs the server's secret key, ends all sessions of that person and is audited."""
import base64
import hashlib
import hmac
import re
import secrets
import struct

import vault as V

KEY_DAYS = 90
IDLE, ABSOLUTE = 30 * 60, 12 * 3600
MFA_ROLES = ("owner",)
MFA_ROLES_LIVE = ("owner", "operator")      # V9.1 production: whoever can change stock, sales or members needs the second step
KNOWN_DAYS = 30                             # V9.1 an address this person signed in from lately
WINDOW = 15 * 60
LIMITS = {"pair": 5, "staff": 20, "ip": 20}
SESSION_PREFIX, KEY_PREFIX = "ses_", "key_"

SCHEMA = """
ALTER TABLE ops_staff ADD COLUMN key_expires_at INTEGER NOT NULL DEFAULT 0;
ALTER TABLE ops_staff ADD COLUMN mfa_secret BLOB;
ALTER TABLE ops_staff ADD COLUMN mfa_confirmed INTEGER NOT NULL DEFAULT 0;
ALTER TABLE ops_staff ADD COLUMN mfa_last_step INTEGER NOT NULL DEFAULT 0;
UPDATE ops_staff SET key_expires_at = created_at + 7776000;
CREATE TABLE ops_sessions (session_hash TEXT PRIMARY KEY, shop TEXT NOT NULL, staff_id TEXT NOT NULL, created_at INTEGER NOT NULL,
  last_seen_at INTEGER NOT NULL, expires_at INTEGER NOT NULL, ended_at INTEGER);
CREATE INDEX ops_sessions_staff ON ops_sessions(shop, staff_id);
CREATE TABLE ops_recovery (shop TEXT NOT NULL, staff_id TEXT NOT NULL, code_hash TEXT NOT NULL, used_at INTEGER,
  PRIMARY KEY (shop, staff_id, code_hash));
CREATE TABLE ops_login_fails (shop TEXT NOT NULL, bucket TEXT NOT NULL, at INTEGER NOT NULL);
CREATE INDEX ops_login_fails_bucket ON ops_login_fails(shop, bucket, at)"""
SCHEMA_V91 = "CREATE TABLE ops_known (shop TEXT NOT NULL, bucket TEXT NOT NULL, at INTEGER NOT NULL, PRIMARY KEY (shop, bucket))"


def digest(kind, value):
    return hashlib.sha256(f"ardora-{kind}:{value}".encode()).hexdigest()


def csrf_for(session):
    """Second value a page must send with every change; a foreign site can neither read nor guess it."""
    return digest("csrf", session)


def totp(secret, step):
    mac = hmac.new(secret, struct.pack(">Q", step), hashlib.sha1).digest()   # RFC 6238 default, what authenticator apps use
    at = mac[-1] & 15
    return f"{(struct.unpack('>I', mac[at:at + 4])[0] & 0x7FFFFFFF) % 1_000_000:06d}"


class StaffAuth:
    def __init__(self, store, secret_key=None):
        self.s, self.key = store, secret_key

    # ------------------------------------------------------------------ helpers
    def _label(self, staff_id):
        return f"totp:{self.s.shop}:{staff_id}"

    def _buckets(self, staff_id, ip):
        who, addr = digest("staff", str(staff_id)[:80])[:24], digest("ip", str(ip or "local"))[:24]
        return {"pair": f"pair:{who}:{addr}", "staff": "staff:" + who, "ip": "ip:" + addr}

    def _blocked(self, db, buckets):
        now = self.s._now()
        known = db.execute("SELECT 1 FROM ops_known WHERE shop=? AND bucket=? AND at>?",
                           (self.s.shop, buckets["pair"], now - KNOWN_DAYS * 86400)).fetchone()
        for kind, b in buckets.items():
            if kind == "staff" and known:
                continue
            rows = [r[0] for r in db.execute("SELECT at FROM ops_login_fails WHERE shop=? AND bucket=? AND at>? ORDER BY at DESC LIMIT ?",
                                             (self.s.shop, b, now - WINDOW, LIMITS[kind]))]
            if len(rows) == LIMITS[kind]:
                return rows[-1] + WINDOW - now
        return 0

    def _code_ok(self, db, sid, secret, confirmed, last, code):
        """Spend an authenticator code or a recovery code. Returns True once per code."""
        code = re.sub(r"\s", "", code) if isinstance(code, str) else ""
        if re.fullmatch(r"[0-9]{6}", code):
            now = self.s._now() // 30
            for step in (now - 1, now, now + 1):
                if step > last and hmac.compare_digest(totp(secret, step), code):
                    db.execute("UPDATE ops_staff SET mfa_last_step=? WHERE shop=? AND staff_id=?", (step, self.s.shop, sid))
                    return True
            return False
        return bool(confirmed and code and db.execute(
            "UPDATE ops_recovery SET used_at=? WHERE shop=? AND staff_id=? AND code_hash=? AND used_at IS NULL",
            (self.s._now(), self.s.shop, sid, digest("recovery", code.lower()))).rowcount)

    def _open(self, db, sid):
        token, now = SESSION_PREFIX + secrets.token_urlsafe(32), self.s._now()
        db.execute("DELETE FROM ops_sessions WHERE shop=? AND expires_at<?", (self.s.shop, now - 30 * 86400))
        db.execute("INSERT INTO ops_sessions(session_hash,shop,staff_id,created_at,last_seen_at,expires_at) VALUES (?,?,?,?,?,?)",
                   (digest("session", token), self.s.shop, sid, now, now, now + ABSOLUTE))
        return token

    def _end(self, db, staff_id):
        return db.execute("UPDATE ops_sessions SET ended_at=? WHERE shop=? AND staff_id=? AND ended_at IS NULL",
                          (self.s._now(), self.s.shop, staff_id)).rowcount

    # ------------------------------------------------------------------ sign-in
    def login(self, staff_id, key, code=None, ip=None):
        """-> {"status": "signed_in", "session", "expires_at"[, "recovery_codes"]} | {"status": "mfa_setup", "secret", "uri"}
        | {"status": "mfa_required"}. A wrong key and an unknown person look the same."""
        from opsadmin import TooMany, Unauthorized
        buckets = self._buckets(staff_id, ip)
        wait = self.s._read(lambda db: self._blocked(db, buckets))
        if wait:
            raise TooMany("too_many_attempts", "too many failed sign-ins; try again later", {"retry_after": wait})

        def fail(db, reason):
            now = self.s._now()
            db.execute("DELETE FROM ops_login_fails WHERE at<?", (now - 86400,))
            db.executemany("INSERT INTO ops_login_fails(shop,bucket,at) VALUES (?,?,?)", [(self.s.shop, b, now) for b in buckets.values()])
            self.s._audit(db, None, "auth.login", None, False, {"reason": reason, "blocked": bool(self._blocked(db, buckets))})
            return None

        def tx(db):
            r = db.execute("SELECT staff_id, role, token_hash, key_expires_at, mfa_secret, mfa_confirmed, mfa_last_step FROM ops_staff "
                           "WHERE shop=? AND staff_id=? AND active=1", (self.s.shop, str(staff_id))).fetchone()
            good = hmac.compare_digest(r[2] if r else "0" * 64, self.s.key_hash(str(key)))
            if self._blocked(db, buckets) or not r or not good:
                return fail(db, "bad_credentials")
            sid, role, _, expires, sealed, confirmed, last = r
            if expires <= self.s._now():
                return fail(db, "key_expired")
            out = {"status": "signed_in"}
            if role in (MFA_ROLES_LIVE if self.s.env == "production" else MFA_ROLES) or confirmed:
                if sealed is None:
                    if self.key is None:
                        raise V.VaultError("ARDORA_SECRET_KEY is needed for the second sign-in step")
                    sealed = V.seal(self.key, secrets.token_bytes(20), self._label(sid))
                    db.execute("UPDATE ops_staff SET mfa_secret=? WHERE shop=? AND staff_id=?", (sealed, self.s.shop, sid))
                secret = V.unseal(self.key, sealed, self._label(sid))
                if not code:
                    if confirmed:
                        return {"status": "mfa_required"}
                    b32 = base64.b32encode(secret).decode()
                    return {"status": "mfa_setup", "secret": b32,
                            "uri": f"otpauth://totp/Ardora:{sid}?secret={b32}&issuer=Ardora&algorithm=SHA1&digits=6&period=30"}
                if not self._code_ok(db, sid, secret, confirmed, last, code):
                    return fail(db, "bad_code")
                if not confirmed:
                    codes = ["-".join(secrets.token_hex(2) for _ in range(3)) for _ in range(8)]
                    db.execute("UPDATE ops_staff SET mfa_confirmed=1 WHERE shop=? AND staff_id=?", (self.s.shop, sid))
                    db.execute("DELETE FROM ops_recovery WHERE shop=? AND staff_id=?", (self.s.shop, sid))
                    db.executemany("INSERT INTO ops_recovery(shop,staff_id,code_hash) VALUES (?,?,?)",
                                   [(self.s.shop, sid, digest("recovery", c)) for c in codes])
                    out["recovery_codes"] = codes
                    self.s._audit(db, (sid, role), "auth.mfa_setup", sid, True)
            db.execute("DELETE FROM ops_login_fails WHERE shop=? AND bucket=?", (self.s.shop, buckets["pair"]))
            if not db.execute("SELECT 1 FROM ops_known WHERE shop=? AND bucket=?", (self.s.shop, buckets["pair"])).fetchone():
                self.s._audit(db, (sid, role), "auth.new_address", sid, True)
            db.execute("DELETE FROM ops_known WHERE at<?", (self.s._now() - KNOWN_DAYS * 86400,))
            db.execute("INSERT OR REPLACE INTO ops_known(shop,bucket,at) VALUES (?,?,?)", (self.s.shop, buckets["pair"], self.s._now()))
            self.s._audit(db, (sid, role), "auth.login", sid, True)
            out.update({"session": self._open(db, sid), "expires_at": self.s._now() + ABSOLUTE})
            return out
        out = self.s._tx(tx)
        if out is None:
            raise Unauthorized("unauthorized", "sign-in failed")
        return out

    def session_owner(self, token):
        """(staff_id, role) of a live session, or None. Use extends the idle time, never the absolute end."""
        now, h = self.s._now(), digest("session", token)

        def look(db):
            r = db.execute("SELECT s.staff_id, p.role, s.last_seen_at FROM ops_sessions s JOIN ops_staff p ON p.shop=s.shop AND "
                           "p.staff_id=s.staff_id WHERE s.session_hash=? AND s.shop=? AND s.ended_at IS NULL AND p.active=1 "
                           "AND s.expires_at>? AND s.last_seen_at>?", (h, self.s.shop, now, now - IDLE)).fetchone()
            if r and now - r[2] >= 60:
                db.execute("UPDATE ops_sessions SET last_seen_at=? WHERE session_hash=? AND ended_at IS NULL", (now, h))
            return r
        r = self.s._read(look)
        return (r[0], r[1]) if r else None

    def logout(self, token):
        who = self.s.authenticate(token)

        def tx(db):
            db.execute("UPDATE ops_sessions SET ended_at=? WHERE session_hash=? AND ended_at IS NULL", (self.s._now(), digest("session", token)))
            self.s._audit(db, who, "auth.logout", who[0], True)
        self.s._tx(tx)
        return {"status": "signed_out"}

    def recover_owner(self, staff_id):
        """Server console only: new key, second step set up again, every session of this owner ended. Returns the key once."""
        from opsadmin import NotFound
        if self.key is None:
            raise V.VaultError("ARDORA_SECRET_KEY is needed")

        def tx(db):
            r = db.execute("SELECT mfa_secret FROM ops_staff WHERE shop=? AND staff_id=? AND role='owner'", (self.s.shop, staff_id)).fetchone()
            if not r:
                raise NotFound("not_found", "no such owner")
            if r[0] is not None:
                V.unseal(self.key, r[0], self._label(staff_id))      # proves this is the server's own key, not any key
            key = KEY_PREFIX + secrets.token_urlsafe(32)
            db.execute("UPDATE ops_staff SET token_hash=?, key_expires_at=?, active=1, mfa_secret=NULL, mfa_confirmed=0 WHERE shop=? AND staff_id=?",
                       (self.s.key_hash(key), self.s._now() + KEY_DAYS * 86400, self.s.shop, staff_id))
            db.execute("DELETE FROM ops_recovery WHERE shop=? AND staff_id=?", (self.s.shop, staff_id))
            db.execute("DELETE FROM ops_known WHERE shop=?", (self.s.shop,))
            db.execute("DELETE FROM ops_login_fails WHERE shop=?", (self.s.shop,))
            ended = self._end(db, staff_id)
            self.s._audit(db, ("server-console", "owner"), "auth.owner_recovered", staff_id, True, {"sessions_ended": ended})
            return key
        return self.s._tx(tx)

    # ------------------------------------------------------------------ staff administration (owner)
    def staff(self, token):
        who = self.s.authenticate(token)
        self.s._require(who, "staff", "staff.list", None)
        now = self.s._now()
        return self.s._read(lambda db: [
            {"staff_id": a, "role": b, "active": bool(c), "key_expires_at": d, "mfa": bool(e), "sessions": f, "you": a == who[0]}
            for a, b, c, d, e, f in db.execute(
                "SELECT p.staff_id, p.role, p.active, p.key_expires_at, p.mfa_confirmed, (SELECT COUNT(*) FROM ops_sessions s WHERE "
                "s.shop=p.shop AND s.staff_id=p.staff_id AND s.ended_at IS NULL AND s.expires_at>? AND s.last_seen_at>?) "
                "FROM ops_staff p WHERE p.shop=? ORDER BY p.created_at, p.staff_id", (now, now - IDLE, self.s.shop))])

    def staff_action(self, token, staff_id, act):
        """rotate_key (returns the new key once), deactivate, reset_mfa, end_sessions. All of them end the person's sessions."""
        from opsadmin import Invalid, NotFound
        who = self.s.authenticate(token)
        self.s._require(who, "staff", "staff." + str(act), staff_id)

        def tx(db):
            r = db.execute("SELECT role, active FROM ops_staff WHERE shop=? AND staff_id=?", (self.s.shop, staff_id)).fetchone()
            if not r or act not in ("rotate_key", "deactivate", "reset_mfa", "end_sessions"):
                raise NotFound("not_found", "unknown staff member or action")
            if not r[1]:
                raise Invalid("invalid_state", "this person is already deactivated")
            out = {"staff_id": staff_id, "action": act}
            if act == "deactivate":
                owners = db.execute("SELECT COUNT(*) FROM ops_staff WHERE shop=? AND role='owner' AND active=1", (self.s.shop,)).fetchone()[0]
                if r[0] == "owner" and owners == 1:
                    raise Invalid("last_owner", "the last owner can't be deactivated")
                db.execute("UPDATE ops_staff SET active=0 WHERE shop=? AND staff_id=?", (self.s.shop, staff_id))
            elif act == "rotate_key":
                out["key"] = KEY_PREFIX + secrets.token_urlsafe(32)
                out["key_expires_at"] = self.s._now() + KEY_DAYS * 86400
                db.execute("UPDATE ops_staff SET token_hash=?, key_expires_at=? WHERE shop=? AND staff_id=?",
                           (self.s.key_hash(out["key"]), out["key_expires_at"], self.s.shop, staff_id))
            elif act == "reset_mfa":
                db.execute("UPDATE ops_staff SET mfa_secret=NULL, mfa_confirmed=0 WHERE shop=? AND staff_id=?", (self.s.shop, staff_id))
                db.execute("DELETE FROM ops_recovery WHERE shop=? AND staff_id=?", (self.s.shop, staff_id))
            out["sessions_ended"] = self._end(db, staff_id)
            self.s._audit(db, who, "staff." + act, staff_id, True, {"sessions_ended": out["sessions_ended"]})
            return out
        return self.s._gtx(who, "staff." + str(act), staff_id, tx)
