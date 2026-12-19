"""
Ardora outbox worker (V8.1, audit P0-3). Standard library only, local adapters only: nothing here talks to Shopify,
an SMS provider or a fulfilment partner. The production worker (PRODUCTION_INFRASTRUCTURE_PLAN.md) runs the same
loop against real adapters once the owner approves each connection.

Every business transaction writes the calls it needs into the `outbox` table in the SAME database transaction as the
state change. This worker then delivers them:
  * at-least-once delivery, made safe by idempotency keys: the key is sent to the provider (Shopify mutations are
    looked up by code / id first; fulfilment and SMS adapters keep a key table), so a retry never applies twice;
  * a lease (status 'sending' + next_try_at) so two workers never send the same row, and a crashed worker's rows
    come back after the lease expires;
  * retry with exponential back-off (30 s, 60 s, ... capped at 1 h) for transient errors (timeouts, 429, 5xx);
  * a dead letter (status 'dead') after max attempts or on a permanent error (4xx validation), with the error kept
    in last_error (redacted) and a critical security event so the owner is alerted;
  * reconciliation: compares what the database says with what the provider says and re-queues the difference.
"""
import json

import founders as F


class TransientError(Exception):
    """Retry later (network error, timeout, HTTP 429 / 5xx)."""


class PermanentError(Exception):
    """Do not retry (validation error, HTTP 4xx other than 429)."""


class OutboxWorker:
    def __init__(self, svc, adapter, max_attempts=None, base_delay=30, max_delay=3600, lease_s=120):
        self.svc, self.adapter = svc, adapter
        self.max_attempts = max_attempts or svc.cfg.get("outbox_max_attempts", 8)
        self.base_delay, self.max_delay, self.lease_s = base_delay, max_delay, lease_s

    def _lease(self, limit):
        def tx(db):
            now = self.svc._now()
            # rows left in 'sending' by a crashed worker come back once their lease has expired
            db.execute("UPDATE outbox SET status='pending' WHERE status='sending' AND next_try_at<=?", (now,))
            rows = db.execute("SELECT id, action, payload, idempotency_key, attempts FROM outbox WHERE status='pending' "
                              "AND IFNULL(next_try_at,0)<=? ORDER BY id LIMIT ?", (now, int(limit))).fetchall()
            got = []
            for r in rows:
                if db.execute("UPDATE outbox SET status='sending', next_try_at=? WHERE id=? AND status='pending'",
                              (now + self.lease_s, r[0])).rowcount == 1:
                    got.append(r)
            return got
        return self.svc._run(tx)

    def run_once(self, limit=50):
        sent = retried = dead = 0
        for oid, action, payload, key, attempts in self._lease(limit):
            try:
                self.adapter.send(action, json.loads(payload), key or "outbox:%d" % oid)
            except TransientError as e:
                attempts += 1
                if attempts >= self.max_attempts:
                    self._dead(oid, attempts, e)
                    dead += 1
                else:
                    delay = min(self.base_delay * 2 ** (attempts - 1), self.max_delay)
                    self.svc._run(lambda db: db.execute(
                        "UPDATE outbox SET status='pending', attempts=?, next_try_at=?, last_error=? WHERE id=?",
                        (attempts, self.svc._now() + delay, F.redact(str(e))[:500], oid)))
                    retried += 1
                continue
            except PermanentError as e:
                self._dead(oid, attempts + 1, e)
                dead += 1
                continue
            self.svc._run(lambda db: db.execute(
                "UPDATE outbox SET status='sent', done=1, attempts=attempts+1, sent_at=?, last_error=NULL WHERE id=?",
                (self.svc._now(), oid)))
            sent += 1
        return {"sent": sent, "retried": retried, "dead": dead}

    def _dead(self, oid, attempts, err):
        def tx(db):
            db.execute("UPDATE outbox SET status='dead', attempts=?, last_error=? WHERE id=?", (attempts, F.redact(str(err))[:500], oid))
            action = db.execute("SELECT action FROM outbox WHERE id=?", (oid,)).fetchone()[0]
            self.svc._sec(db, "outbox_dead_letter", "critical", "outbox:%d" % oid, {"action": action, "attempts": attempts})
        self.svc._run(tx)

    def requeue_dead(self, outbox_id, actor):
        """Owner action after fixing the cause: the same row (same idempotency key) is tried again."""
        def tx(db):
            n = db.execute("UPDATE outbox SET status='pending', attempts=0, next_try_at=? WHERE id=? AND status='dead'",
                           (self.svc._now(), outbox_id)).rowcount
            self.svc._log(db, "outbox_requeued", None, None, {"id": outbox_id, "actor": actor})
            return n
        return self.svc._run(tx)

    def reconcile(self):
        """Database vs provider. A reward code that should be off but is still active at the provider is deactivated
        again (new key per reconciliation run so it is not swallowed by the first key); an issued code missing at the
        provider is created again. Every difference is logged."""
        db = self.svc._connect()
        try:
            rows = db.execute("SELECT code, status, customer_id FROM reward_claims WHERE code IS NOT NULL").fetchall()
        except Exception:
            rows = []
        finally:
            db.close()
        diffs = []
        for code, status, cid in rows:
            remote = self.adapter.lookup_code(code)
            if status in ("expired", "reversed") and remote and remote.get("active"):
                diffs.append({"code": code, "problem": "active_at_provider"})
            elif status == "issued" and not remote:
                diffs.append({"code": code, "problem": "missing_at_provider"})

        def tx(db):
            run = self.svc._now()
            for d in diffs:
                self.svc._sec(db, "reconcile_mismatch", "warning", "code", {"problem": d["problem"]})
                if d["problem"] == "active_at_provider":
                    self.svc._outbox(db, "discount_code_deactivate", {"code": d["code"]}, key="deactivate:%s:r%d" % (d["code"], run))
                else:
                    payload = db.execute("SELECT payload FROM outbox WHERE idempotency_key=?", ("create:" + d["code"],)).fetchone()
                    if payload:
                        db.execute("UPDATE outbox SET status='pending', attempts=0, next_try_at=? WHERE idempotency_key=?",
                                   (run, "create:" + d["code"]))
            return diffs
        return self.svc._run(tx)


def health(svc):
    """Monitoring snapshot for /healthz and the admin dashboard (no personal data)."""
    db = svc._connect()
    try:
        now = svc._now()
        q = lambda s, *a: db.execute(s, a).fetchone()[0]
        oldest = q("SELECT MIN(at) FROM outbox WHERE status IN ('pending','sending')")
        return {"db": q("PRAGMA integrity_check") == "ok", "schema_version": q("PRAGMA user_version"),
                "outbox_pending": q("SELECT COUNT(*) FROM outbox WHERE status IN ('pending','sending')"),
                "outbox_dead": q("SELECT COUNT(*) FROM outbox WHERE status='dead'"),
                "oldest_pending_s": (now - oldest) if oldest else 0,
                "alerts": svc.security_alerts()}
    finally:
        db.close()
