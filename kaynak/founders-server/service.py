"""V9.1 the whole server in one place (development; not deployed anywhere, no real Shopify, Selfnamed or SMS connection).

Services opens the databases of one folder and wires the modules: owner panel + local stock (owner.db), Founders, rewards, gifts,
drops (members.db), points (club.db), webhook queue (inbox.db), privacy log, rate limits, job times.
tick() is the background worker: local sale events -> inbox -> modules -> outbox, then the timed jobs (daily rules, clean-up,
backup every 6 hours, restore test every week). Every step can be repeated safely; a failing job is recorded and tried again.

  python3 service.py --data DIR [--edge-port 8788] [--once]
The public HTTP side (webhooks, app proxy) is edge_server.py. The owner panel stays its own server: admin_server.py --data DIR.
"""
import argparse
import json
import os
import re
import sys
import threading
import time

import adapters as A
import backup_job as BJ
import club as C
import collection as COL
import drops as D
import events as EV
import founders as F
import gift_policy as GP
import inbox as I
import inventory as INV
import localinv as L
import milestones as MS
import opsadmin as O
import outbox as OB
import privacy as PV
import rewards as R
import rules
import security as S
import shopify_sync as SY
import support as SU
import vault as V
from migrations import Migrator, connect

FILES = {"owner": "owner.db", "members": "members.db", "club": "club.db", "inbox": "inbox.db", "privacy": "privacy.db", "limits": "limits.db"}
JOBS_V1 = "CREATE TABLE jobs (name TEXT PRIMARY KEY, last_ok INTEGER, last_try INTEGER, error TEXT, detail TEXT)"
JOBS = Migrator("jobs", [(1, "job times", JOBS_V1)])
EVERY = {"daily": 86400, "backup": 6 * 3600, "restore_test": 7 * 86400}
RETRY = 900                                                  # a failed job is tried again after 15 minutes
MIN_SECRET = 32


class ConfigError(ValueError):
    pass


def check_env(env):
    """Everything production needs, checked before a port opens. Names only; no value is ever printed."""
    F.config_from_env(env, production=True)
    bad = [k for k in ("SHOPIFY_API_SECRET", "PRINT_KEY", "ARDORA_SECRET_KEY", "ARDORA_BACKUP_KEY") if len(env.get(k) or "") < MIN_SECRET]
    if not re.fullmatch(r"https://[a-z0-9.-]+", env.get("ARDORA_EDGE_ORIGIN") or ""):
        bad.append("ARDORA_EDGE_ORIGIN")
    if not env.get("ARDORA_BACKUP_DIR") or not env.get("ARDORA_BACKUP_SECOND_DIR"):
        bad.append("ARDORA_BACKUP_DIR / ARDORA_BACKUP_SECOND_DIR")
    values = [env[k] for k in ("SHOPIFY_API_SECRET", "PHONE_PEPPER", "PRINT_KEY", "ARDORA_SECRET_KEY", "ARDORA_BACKUP_KEY") if env.get(k)]
    if len(set(values)) != len(values):
        bad.append("the same secret is used twice")
    if bad:
        raise ConfigError("missing or weak: " + ", ".join(bad))


class Services:
    def __init__(self, folder, env=None, clock=time.time, adapter=None, founders_config=None):
        e = dict(os.environ if env is None else env)
        self.production = e.get("ARDORA_ENV") == "production"
        if self.production:
            check_env(e)
        cfg = F.config_from_env(e, production=self.production)
        self.shop = cfg["shop_domain"] or "ardora-dev.myshopify.com"
        secret = cfg["api_secret"] or b"development-only-shopify-secret-000"
        mode = "production" if self.production else "development"
        os.makedirs(folder, mode=0o700, exist_ok=True)
        self.folder, self.clock, self.env = folder, clock, e
        self.paths = {k: os.path.join(folder, v) for k, v in FILES.items()}
        key = V.load_key(e["ARDORA_SECRET_KEY"]) if e.get("ARDORA_SECRET_KEY") else None
        self.store = O.OpsStore(self.paths["owner"], self.shop, clock=clock, env=mode, secret_key=key)
        self.local = L.LocalInventory(self.store)
        f_cfg = dict({"shop_domain": self.shop, "min_subtotal": float(rules.APPROVED["founders_min_net_usd"]), "cap": rules.APPROVED["founders_cap"]},
                     **(founders_config or {}))
        self.founders = f = F.Founders(self.paths["members"], pepper=cfg["pepper"], config=f_cfg, clock=clock, production=self.production,
                                       print_key=cfg["print_key"])
        self.inventory = INV.Inventory(f)
        self.rewards, self.milestones = R.Rewards(f), MS.Milestones(f, self.inventory)
        self.collection, self.support = COL.Collection(f, self.inventory), SU.Support(f)
        self.gifts = GP.GiftPolicy(f, self.inventory, self.milestones, self.rewards)
        self.drops = D.Drops(f, self.rewards, self.inventory)
        self.club = C.Club(self.paths["club"], clock=clock, env=mode)
        self.inbox = I.Inbox(self.paths["inbox"], secret, clock=clock, shop_domain=self.shop)
        self.sync = SY.SyncRouter(f, self.rewards, self.milestones, self.gifts, self.collection, self.support)
        self.limiter = S.RateLimiter(self.paths["limits"], clock=clock)
        self.privacy = PV.PrivacyRouter(self.paths["privacy"], self.club, self.inbox, sync=self.sync, founders=f,
                                        ratelimit_path=self.paths["limits"], wipe_paths=(self.paths["members"],), clock=clock, local=self.local)
        self.gateway = S.MemberGateway(f, self.club, secret, self.limiter, drops=self.drops, clock=clock, shop_domain=self.shop, local=self.local)
        self.router = EV.EventRouter(self.inbox, club=self.club, founders=f, sync=self.sync, privacy=self.privacy, local=self.local, drops=self.drops)
        # No real Shopify, SMS or fulfilment client exists. Production keeps the calls in the outbox and says so in health().
        self.adapter = adapter if adapter is not None else None if self.production else A.FakeShopify()
        db = connect(self.paths["privacy"])
        try:
            JOBS.apply(db, clock=clock)
        finally:
            db.close()

    # ------------------------------------------------------------------ worker
    def tick(self, limit=200):
        out = {"local_events": self.local.relay(self.inbox, limit), "inbox": self.inbox.process(self.router.handlers(), limit=limit)}
        if self.adapter is not None:
            out["outbox"] = OB.OutboxWorker(self.founders, self.adapter).run_once(limit)
        out["jobs"] = [n for n in EVERY if self._due(n) and self._job(n)]
        return out

    def _jobs(self):
        db = connect(self.paths["privacy"])
        try:
            return {r[0]: dict(zip(("last_ok", "last_try", "error"), r[1:])) for r in db.execute("SELECT name,last_ok,last_try,error FROM jobs")}
        finally:
            db.close()

    def _due(self, name):
        if name != "daily" and not (self.env.get("ARDORA_BACKUP_KEY") and self.env.get("ARDORA_BACKUP_DIR")):
            return False
        j, now = self._jobs().get(name, {}), int(self.clock())
        if j.get("error") and now - j["last_try"] < RETRY:
            return False
        return now - (j.get("last_ok") or 0) >= EVERY[name]

    def _job(self, name):
        now, error, detail = int(self.clock()), None, None
        try:
            detail = getattr(self, "job_" + name)()
        except Exception as e:       # recorded and tried again; the worker must keep serving orders
            error = f"{type(e).__name__}: {F.redact(str(e))[:200]}"
        db = connect(self.paths["privacy"])
        try:
            db.execute("INSERT INTO jobs(name,last_ok,last_try,error,detail) VALUES (?,?,?,?,?) ON CONFLICT(name) DO UPDATE SET "
                       "last_ok=COALESCE(excluded.last_ok,last_ok), last_try=excluded.last_try, error=excluded.error, detail=excluded.detail",
                       (name, None if error else now, now, error, json.dumps(detail, default=str)))
        finally:
            db.close()
        return error is None

    def job_daily(self):
        self.founders.daily()
        self.club.daily()
        return {"bodies_removed": self.inbox.purge()}

    def _backup_args(self):
        return self.env["ARDORA_BACKUP_DIR"], V.load_key(self.env["ARDORA_BACKUP_KEY"])

    def job_backup(self):
        folder, key = self._backup_args()
        second = self.env.get("ARDORA_BACKUP_SECOND_DIR") or folder + "-second"
        return BJ.run({k: p for k, p in self.paths.items() if k != "limits"}, folder, second, key, clock=self.clock)

    def job_restore_test(self):
        return BJ.restore_test(*self._backup_args())

    def replay_after_restore(self, hours=48):
        """After a restore. The databases are copied one after the other, so an order booked in those seconds can be finished in
        one copy and missing in another. Everything from the last hours is offered to all modules again; each of them already
        ignores an order or refund it knows. Returns how many events were put back in the queue."""
        since = int(self.clock()) - hours * 3600
        self.store._tx(lambda db: db.execute("UPDATE li_events SET delivered_at=NULL WHERE body IS NOT NULL AND created_at>?", (since,)))
        db = connect(self.paths["inbox"])
        try:
            db.execute("BEGIN IMMEDIATE")
            ids = [r[0] for r in db.execute("SELECT webhook_id FROM inbox WHERE status='done' AND body IS NOT NULL AND received_at>? "
                                            "AND topic IN ('orders/paid','orders/cancelled','orders/updated','refunds/create')", (since,))]
            for i in ids:
                db.execute("DELETE FROM inbox_effects WHERE webhook_id=?", (i,))
                db.execute("UPDATE inbox SET status='pending', attempts=0, locked_until=NULL, next_try_at=?, done_at=NULL WHERE webhook_id=?", (int(self.clock()), i))
            db.execute("COMMIT")
        finally:
            db.close()
        return len(ids)

    # ------------------------------------------------------------------ views
    def member_view(self, customer):
        """What staff see about the member of a local sale: rights and things to hand over, no personal data."""
        cid = str(customer)
        b, db = self.club.balances(cid), self.founders._connect()
        try:
            m = db.execute("SELECT seat_no, status, order_id FROM members WHERE customer_id=?", (cid,)).fetchone()
            card = db.execute("SELECT status FROM cards WHERE customer_id=? AND status!='void' ORDER BY rowid DESC LIMIT 1", (cid,)).fetchone()
            phone = db.execute("SELECT 1 FROM phones WHERE customer_id=?", (cid,)).fetchone()
            waiting = db.execute("SELECT COUNT(*) FROM candidates WHERE customer_id=? AND expires_at>?", (cid, int(self.clock()))).fetchone()[0]
        finally:
            db.close()
        return {"points": {"pending": b["pending"], "available": b["available"]},
                "founders": None if not m else {"number": f"{m[0]:03d}/{self.founders.cfg['cap']}", "status": m[1], "local_order": m[2].startswith("LS-"),
                                                "card": card[0] if card else None},
                "founders_waiting_for_phone": bool(waiting), "phone_verified": bool(phone)}

    def health(self):
        """For a monitor: problems only, no personal data."""
        now, jobs, bad = int(self.clock()), self._jobs(), []
        for name, every in EVERY.items():
            j = jobs.get(name)
            if j and j["error"]:
                bad.append(name + "_failed")
            elif not j or now - (j["last_ok"] or 0) > every + 2 * 3600:
                bad.append(name + "_late")
        if any(a["level"] == "critical" for a in self.inbox.alerts()):
            bad.append("webhook_alert")
        if self.local.events_waiting()["oldest_s"] > 900:
            bad.append("local_events_stuck")
        ob = OB.health(self.founders)
        if ob["outbox_dead"]:
            bad.append("outbox_dead")
        if self.adapter is None:
            bad.append("no_shopify_client")
        if not ob["db"]:
            bad.append("database_damaged")
        return {"ok": not bad, "problems": bad, "inbox": self.inbox.status(), "outbox_pending": ob["outbox_pending"]}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True, help="folder for the databases")
    ap.add_argument("--edge-port", type=int, default=8788)
    ap.add_argument("--after-restore", action="store_true", help="first offer the last 48 hours of orders to every module again")
    ap.add_argument("--once", action="store_true", help="one worker round, print the result, stop")
    a = ap.parse_args(argv)
    os.umask(0o077)
    try:
        sv = Services(a.data)
    except (ValueError, RuntimeError, V.VaultError) as e:
        print("Not started:", e, file=sys.stderr)
        return 2
    if a.after_restore:
        print("events offered again:", sv.replay_after_restore(), flush=True)
    if a.once:
        print(json.dumps({"tick": sv.tick(), "health": sv.health()}, indent=1))
        return 0
    import edge_server
    httpd = edge_server.serve(sv, port=a.edge_port)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    print(f"Ardora edge on http://127.0.0.1:{httpd.server_port}/ (behind a TLS proxy only)", flush=True)
    try:
        while True:
            sv.tick()
            time.sleep(1)
    except KeyboardInterrupt:
        httpd.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
