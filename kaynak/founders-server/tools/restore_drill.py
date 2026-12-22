"""Backup, disaster and rollback drill with synthetic data, through the same commands an operator types.

  python3 tools/restore_drill.py [--v89 <V8.9 server folder>] [--v90 <V9.0 server folder>]     exit 0 = every step passed

Part 1: owner, member, club and inbox databases -> encrypted backup -> databases deleted -> restore into an empty folder
        -> every table compared -> the panel server started on the restored file.
Part 2: database of an older version -> backup -> V9.1 upgrades it -> rollback = restore the backup -> the older code opens it."""
import argparse
import json
import os
import socket
import sqlite3
import subprocess  # nosec B404 - runs this project's own commands
import sys
import tempfile
import time
import urllib.request

SRV = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SRV)
import club as C  # noqa: E402
import founders as F  # noqa: E402
import inbox as I  # noqa: E402
import localinv as L  # noqa: E402
import opsadmin as O  # noqa: E402
import vault as V  # noqa: E402

SHOP = "ardora-dev.myshopify.com"
OLD_REPORT = """import json, sys
sys.path.insert(0, sys.argv[1])
import localinv as L, opsadmin as O
s = O.OpsStore(sys.argv[2], "ardora-dev.myshopify.com", clock=lambda: 1797955200)
li = L.LocalInventory(s)
r = s._read(lambda d: li._report(d, "month", "2026-12"))
print(json.dumps([r["orders"], r["net_revenue"], r["net_profit"], [[i["sku"], i["units"]] for i in r["stock_end"]["items"]]]))"""
failed = []


def step(name, good, seen=""):
    print(f"{'PASS' if good else 'FAIL'}  {name}{': ' + str(seen) if seen != '' else ''}")
    if not good:
        failed.append(name)


def run(*args, env=None):
    began = time.monotonic()
    r = subprocess.run([sys.executable, *args], capture_output=True, text=True, env=dict(os.environ, **(env or {})))  # nosec B603
    return r, round(time.monotonic() - began, 2)


def dump(path):
    db = sqlite3.connect(path)
    try:
        return list(db.iterdump())
    finally:
        db.close()


def disaster(work):
    backup = os.path.join(SRV, "backup.py")
    r, _ = run(backup, "new-key")
    env = {"ARDORA_BACKUP_KEY": r.stdout.strip()}
    secret = V.new_key()
    paths = {n: os.path.join(work, n + ".db") for n in ("owner", "members", "club", "inbox")}
    store = O.OpsStore(paths["owner"], SHOP, secret_key=V.load_key(secret))
    owner = store.bootstrap_owner()
    store.seed_catalog(owner)
    li = L.LocalInventory(store)
    li.seed_demo(owner)
    for n in range(200):
        sku = ("L-A5857", "L-A5861", "L-S0024")[n % 3]
        v = next(i for i in li.items(owner) if i["sku"] == sku)["version"]
        li.adjust(owner, sku, {"kind": "receive", "qty": 2, "unit_cost": f"{15 + n % 7}.35", "expected_version": v, "request_id": f"drill-in-{n:04d}"})
        s = li.create_sale(owner, {"lines": [{"sku": sku, "qty": 1}], "delivery": {"method": "pickup"}, "payment": "card", "tax": "2.50",
                                   "complete": True, "request_id": f"drill-sale-{n:04d}"})
        if n % 10 == 0:
            li.sale_action(owner, s["id"], "refund", {"expected_version": s["version"], "restock": True, "reason": "unopened", "request_id": f"drill-ref-{n:04d}"})
    F.Founders(paths["members"])
    C.Club(paths["club"])
    I.Inbox(paths["inbox"], b"s" * 32)
    before = {n: dump(p) for n, p in paths.items()}
    report = li.report(owner, "month", time.strftime("%Y-%m"))
    folder = os.path.join(work, "backups")
    r, sec = run(backup, "create", folder, *[f"{n}={p}" for n, p in paths.items()], env=env)
    step("backup of four databases while the owner database is open", r.returncode == 0, f"{sec} s {r.stderr.strip()}")
    made = json.loads(r.stdout)["path"]
    r, _ = run(backup, "status", folder)
    step("backup age check", r.returncode == 0, r.stdout.strip())
    r, _ = run(backup, "verify", made, env=env)
    step("backup verifies", r.returncode == 0)
    r, _ = run(backup, "verify", made, env={"ARDORA_BACKUP_KEY": V.new_key()})
    step("another key can't open it", r.returncode != 0, r.stderr.strip() or r.stdout.strip())
    for p in paths.values():                       # the disaster: only this temporary folder's own files
        for end in ("", "-wal", "-shm"):
            if os.path.exists(p + end):
                os.remove(p + end)
    new = os.path.join(work, "restored")
    began = time.monotonic()
    r, sec = run(backup, "restore", made, new, env=env)
    step("restore into an empty folder", r.returncode == 0, f"{sec} s")
    for n in paths:
        step(f"{n}: every table and row equal", dump(os.path.join(new, n + ".db")) == before[n], f"{len(before[n])} statements")
    with socket.socket() as k:
        k.bind(("127.0.0.1", 0))
        port = k.getsockname()[1]
    p = subprocess.Popen([sys.executable, os.path.join(SRV, "admin_server.py"), "--db", os.path.join(new, "owner.db"), "--port", str(port)],  # nosec B603
                         env=dict(os.environ, SHOP_DOMAIN=SHOP, ARDORA_SECRET_KEY=secret), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        code = None
        for _ in range(100):
            try:
                code = urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=2).status  # nosec B310 - own local server
                break
            except OSError:
                time.sleep(0.1)
        step("panel server answers from the restored database", code == 200, f"{round(time.monotonic() - began, 2)} s from the start of the restore")
    finally:
        p.terminate()
        p.wait(10)
    s2 = O.OpsStore(os.path.join(new, "owner.db"), SHOP, secret_key=V.load_key(secret))
    r2 = L.LocalInventory(s2).report(owner, "month", time.strftime("%Y-%m"))
    step("report after restore equals the report before", r2 == report and r2["reconciliation"]["all"],
         {k: r2[k] for k in ("orders", "net_revenue", "net_profit")} | {"tax": r2["tax"]["net"]})


def rollback(work, old_code, name):
    backup, env = os.path.join(SRV, "backup.py"), {"ARDORA_BACKUP_KEY": V.new_key()}
    path = os.path.join(work, "v89.db")
    db = sqlite3.connect(path)
    with open(os.path.join(SRV, "fixtures", "v89_database.sql"), encoding="utf-8") as f:
        db.executescript(f.read())
    db.close()
    r, _ = run("-c", OLD_REPORT, old_code, path)
    first = r.stdout.strip()
    step(name + " code reads its own database", r.returncode == 0, first)
    r, _ = run(backup, "create", os.path.join(work, "before-upgrade"), "owner=" + path, env=env)
    step("backup before the upgrade", r.returncode == 0, r.stderr.strip())
    made = json.loads(r.stdout)["path"]
    L.LocalInventory(O.OpsStore(path, SHOP))
    db = sqlite3.connect(path)
    lots = db.execute("SELECT SUM(qty) FROM li_lots").fetchone()[0] == db.execute("SELECT SUM(on_hand) FROM li_items").fetchone()[0]
    db.close()
    step(f"V9.1 upgraded the {name} database, every unit is in a lot", lots)
    back = os.path.join(work, "rolled-back")
    r, sec = run(backup, "restore", made, back, env=env)
    step("rollback: restore the backup", r.returncode == 0, f"{sec} s")
    r, _ = run("-c", OLD_REPORT, old_code, os.path.join(back, "owner.db"))
    step(name + " code opens it with the same report", r.stdout.strip() == first and first != "", r.stdout.strip() or r.stderr[-300:])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--v89", help="V8.9 server folder, for the rollback part")
    ap.add_argument("--v90", help="V9.0 server folder, for the rollback part")
    a = ap.parse_args()
    with tempfile.TemporaryDirectory() as t:
        disaster(t)
    for name, folder in (("V8.9", a.v89), ("V9.0", a.v90)):
        if folder:
            with tempfile.TemporaryDirectory() as t:
                rollback(t, os.path.abspath(folder), name)
    print(f"\n{len(failed)} steps failed")
    sys.exit(1 if failed else 0)
