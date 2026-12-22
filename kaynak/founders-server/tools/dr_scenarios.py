"""V9.1 disaster scenarios with synthetic data in temporary folders. exit 0 = every step passed.

  python3 tools/dr_scenarios.py
1 the server disappears: only the second backup copy is left -> new server, missing webhooks sent again by Shopify
2 the copies of two databases are from different moments -> replay_after_restore() closes the gap, nothing counts twice
3 power cut in the middle of sales (SIGKILL) -> stock, lots and ledger still agree
4 a database file is damaged -> backup refuses it, older backups stay, the restore works
5 a backup file is damaged or cut short -> refused, the one before it opens
Not covered here: a full disk, a hosting region that is down, a stolen key (see raporlar/v9.1)."""
import json
import os
import shutil
import signal
import sqlite3
import subprocess  # nosec B404 - runs this file
import sys
import tempfile
import time

SRV = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SRV)
import backup as B  # noqa: E402
import backup_job as BJ  # noqa: E402
import checkout_sim as CS  # noqa: E402
import inbox as I  # noqa: E402
import localinv as L  # noqa: E402
import opsadmin as O  # noqa: E402
import service as SV  # noqa: E402
import vault as V  # noqa: E402

SHOP, SECRET = "ardora-dev.myshopify.com", b"development-only-shopify-secret-000"
failed = []


def step(name, good, seen=""):
    print(f"{'PASS' if good else 'FAIL'}  {name}{': ' + str(seen) if seen != '' else ''}", flush=True)
    if not good:
        failed.append(name)


class Shop:
    def __init__(self, folder):
        self.dir, self.n = folder, 0
        self.sv = SV.Services(folder, env={})
        self.owner = self.sv.store.bootstrap_owner()
        self.sv.store.seed_catalog(self.owner)
        self.sv.local.seed_demo(self.owner)

    def web(self, oid, cid, sv=None):
        body = json.dumps(CS.order(oid, cid, [CS.li("A5857", 50.0)], _paid_at=int(time.time()) - 60)).encode()
        return (sv or self.sv).inbox.receive(body, {"X-Shopify-Topic": "orders/paid", "X-Shopify-Webhook-Id": f"wh-{oid}", "X-Shopify-Shop-Domain": SHOP,
                                                    "X-Shopify-Hmac-Sha256": I.sign(body, SECRET)})["status"]

    def sell(self, cid):
        self.n += 1
        return self.sv.local.create_sale(self.owner, {"lines": [{"sku": "L-A5857", "qty": 1}], "delivery": {"method": "pickup"}, "payment": "cash",
                                                      "complete": True, "member_code": self.sv.local.member_code(cid)["code"], "request_id": f"dr-sale-{self.n:04d}"})


def points(sv, *cids):
    return [sum(sv.club.balances(c)[k] for k in ("pending", "available")) for c in cids]


def lost_server(t):
    s, key = Shop(os.path.join(t, "live")), V.load_key(V.new_key())
    first, second = os.path.join(t, "b1"), os.path.join(t, "b2")
    s.web(1, 11)
    s.sell(12)
    s.sv.tick()
    BJ.run({k: p for k, p in s.sv.paths.items()}, first, second, key)
    s.web(2, 11)                                   # after the backup: an online and a local sale
    s.sell(12)
    s.sv.tick()
    shutil.rmtree(s.dir)
    shutil.rmtree(first)
    began, new = time.monotonic(), os.path.join(t, "new")
    B.restore(os.path.join(second, B.listing(second)[-1]), new, key)
    sv = SV.Services(new, env={})
    sv.replay_after_restore()
    sv.tick()
    step("1 new server from the second copy only", points(sv, 11, 12) == [50, 36], f"{time.monotonic() - began:.2f} s")
    again = [s.web(1, 11, sv), s.web(2, 11, sv)]
    sv.tick()
    step("1 Shopify sends its orders again: the lost one counts, the known one doesn't", (again, points(sv, 11)) == (["duplicate", "queued"], [100]), again)
    step("1 the local sale after the backup is gone and has to be typed in again (expected loss)", len(sv.local.sales(s.owner)) == 1)


def different_moments(t):
    s = Shop(os.path.join(t, "live"))
    early = os.path.join(t, "early")
    os.makedirs(early)

    def copy(name):
        a, b = sqlite3.connect(s.sv.paths[name]), sqlite3.connect(os.path.join(early, SV.FILES[name]))
        a.backup(b)
        a.close()
        b.close()
    copy("club")                                   # points copied first ...
    s.web(3, 21)
    s.sell(22)
    s.sv.tick()
    for n in ("inbox", "members", "owner", "privacy", "limits"):
        copy(n)                                    # ... the rest after two orders were finished
    sv = SV.Services(early, env={})
    sv.tick()
    step("2 without the replay the two orders have no points", points(sv, 21, 22) == [0, 0])
    n = sv.replay_after_restore()
    sv.tick()
    step("2 after the replay they have them", points(sv, 21, 22) == [50, 36], f"{n} events")
    sv.replay_after_restore()
    sv.tick()
    step("2 a second replay changes nothing", points(sv, 21, 22) == [50, 36] and sv.router.reconcile() == {"founders_only": [], "club_only": []})


def power_cut(t):
    s = Shop(os.path.join(t, "live"))
    s.sv.local.adjust(s.owner, "L-A5857", {"kind": "receive", "qty": 9000, "batch": "BIG", "expiry": "2030-01", "expected_version": 1, "request_id": "dr-receive"})
    cuts, seen = 6, 0
    for i in range(cuts):
        p = subprocess.Popen([sys.executable, os.path.abspath(__file__), "--sell", s.sv.paths["owner"], s.owner, str(i)], stdout=subprocess.PIPE)  # nosec B603
        p.stdout.readline()                        # it is selling now
        time.sleep(0.15 + 0.05 * i)
        p.send_signal(signal.SIGKILL)
        p.wait()
        p.stdout.close()
        c = s.sv.local.check(s.owner)
        sales = len(s.sv.local.sales(s.owner, None, 1000))
        step(f"3 cut {i + 1}: stock, lots and ledger agree", c["ledger_ok"] and c["lots_ok"] and sales > seen, f"{sales} sales kept")
        seen = sales
    r = s.sv.local.report(s.owner, "month", L.local_date(time.time())[:7])
    step("3 report adds up after all cuts", r["reconciliation"]["all"] and 9009 - r["units"] == r["stock_end"]["units"] - 16)


def damaged(t):
    s, key, folder = Shop(os.path.join(t, "live")), V.load_key(V.new_key()), os.path.join(t, "b")
    path = s.sv.paths["owner"]
    B.create({"owner": path}, folder, key, clock=lambda: 1_797_000_000)
    good = B.create({"owner": path}, folder, key, clock=lambda: 1_797_003_600)["path"]
    db = sqlite3.connect(path)
    db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    db.close()
    size = os.path.getsize(path)
    with open(path, "r+b") as f:
        f.seek(size // 2)
        f.write(os.urandom(size // 4))
    try:
        BJ.run({"owner": path}, folder, folder + "2", key)
        ok = False
    except (B.BackupError, sqlite3.DatabaseError):
        ok = True
    step("4 a damaged database never becomes a backup and no older backup is removed", ok and len(B.listing(folder)) == 2)
    B.restore(good, os.path.join(t, "r"), key)
    li = L.LocalInventory(O.OpsStore(os.path.join(t, "r", "owner.db"), SHOP))
    step("4 the restore has the full stock", li.summary(s.owner)["totals"]["units"] == 25)
    data = open(good, "rb").read()
    for name, bad in (("one changed byte", data[:500] + bytes([data[500] ^ 1]) + data[501:]), ("cut short", data[:len(data) // 2])):
        with open(good, "wb") as f:
            f.write(bad)
        try:
            B.verify(good, key)
            ok = False
        except (B.BackupError, V.VaultError):
            ok = True
        step(f"5 backup with {name} is refused", ok)
    step("5 the backup before it still opens", bool(B.verify(os.path.join(folder, B.listing(folder)[0]), key)))


def sell_forever(path, token, run):
    li, n = L.LocalInventory(O.OpsStore(path, SHOP)), 0
    while True:
        li.create_sale(token, {"lines": [{"sku": "L-A5857", "qty": 1}], "delivery": {"method": "pickup"}, "payment": "cash", "complete": True,
                               "request_id": f"cut-{run}-{n:06d}"})
        n += 1
        if n == 1:
            print("selling", flush=True)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--sell"]:
        sell_forever(*sys.argv[2:5])
    for scenario in (lost_server, different_moments, power_cut, damaged):
        with tempfile.TemporaryDirectory() as folder:
            scenario(folder)
    print(f"\n{len(failed)} steps failed")
    sys.exit(1 if failed else 0)
