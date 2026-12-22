"""SQLite (as the server uses it) against PostgreSQL 16 on this machine, same small order workload. Test container numbers, not a host.

  python3 tools/db_compare.py --out result.json [--pg "host=/tmp/pgs port=5499 dbname=postgres user=postgres"]

One order = one transaction: read an item, lower its stock if enough is left, write a sale, a ledger row and an outbox row. The
stock is smaller than the demand, so overselling would show. PostgreSQL runs with fsync on and is called through psycopg."""
import argparse
import json
import multiprocessing as mp
import os
import sqlite3
import tempfile
import time

ITEMS, STOCK, ORDERS = 20, 60, 2000        # 2000 orders for 1200 units
SCHEMA = ["CREATE TABLE item (id INTEGER PRIMARY KEY, stock INTEGER NOT NULL CHECK (stock >= 0))",
          "CREATE TABLE sale (id TEXT PRIMARY KEY, item INTEGER, body TEXT)", "CREATE TABLE ledger (sale TEXT, item INTEGER, qty INTEGER)",
          "CREATE TABLE outbox (id TEXT PRIMARY KEY, body TEXT)"]


def order(run, mark, n):
    item, body = n % ITEMS, "x" * 800
    ok = run(f"UPDATE item SET stock=stock-1 WHERE id={mark} AND stock>0", (item,)).rowcount
    if ok:
        run(f"INSERT INTO sale VALUES ({mark},{mark},{mark})", (f"s{n}", item, body))
        run(f"INSERT INTO ledger VALUES ({mark},{mark},-1)", (f"s{n}", item))
        run(f"INSERT INTO outbox VALUES ({mark},{mark})", (f"s{n}", body))
    return ok


def worker(args):
    kind, where, nums = args
    times, sold = [], 0
    if kind == "postgres":
        import psycopg
        db = psycopg.connect(where, autocommit=True)
    for n in nums:
        t = time.perf_counter()
        if kind == "sqlite":
            db = sqlite3.connect(where, timeout=60, isolation_level=None)      # the server opens a connection per call too
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE")
            sold += order(db.execute, "?", n)
            db.execute("COMMIT")
            db.close()
        else:
            with db.transaction():
                sold += order(db.execute, "%s", n)
        times.append(time.perf_counter() - t)
    return times, sold


def measure(kind, where, workers):
    if kind == "sqlite":
        for end in ("", "-wal", "-shm"):
            if os.path.exists(where + end):
                os.remove(where + end)
        db = sqlite3.connect(where, isolation_level=None)
        db.execute("PRAGMA journal_mode=WAL")
    else:
        import psycopg
        db = psycopg.connect(where, autocommit=True)
        db.execute("DROP TABLE IF EXISTS item, sale, ledger, outbox")
    for s in SCHEMA:
        db.execute(s)
    for i in range(ITEMS):
        db.execute(f"INSERT INTO item VALUES ({i},{STOCK})")
    jobs = [(kind, where, range(w, ORDERS, workers)) for w in range(workers)]
    began = time.perf_counter()
    with mp.get_context("spawn").Pool(workers) as p:
        out = p.map(worker, jobs)
    wall = time.perf_counter() - began
    t = sorted(x for o in out for x in o[0])
    left = db.execute("SELECT SUM(stock) FROM item").fetchone()[0]
    rows = db.execute("SELECT COUNT(*) FROM sale").fetchone()[0]
    db.close()
    return {"database": kind, "workers": workers, "orders": ORDERS, "sold": rows, "expected": ITEMS * STOCK, "stock_left": int(left),
            "orders_per_s": round(ORDERS / wall), "p50_ms": round(t[len(t) // 2] * 1000, 2), "p95_ms": round(t[int(len(t) * .95)] * 1000, 2),
            "max_ms": round(t[-1] * 1000, 1)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--pg")
    a = ap.parse_args()
    rows = []
    with tempfile.TemporaryDirectory() as d:
        for w in (1, 4, 16):
            rows.append(measure("sqlite", os.path.join(d, "bench.db"), w))
            print(rows[-1], flush=True)
            if a.pg:
                rows.append(measure("postgres", a.pg, w))
                print(rows[-1], flush=True)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump({"note": "test container, 1 run each; compare the two databases, not a host", "rows": rows}, f, indent=1)
