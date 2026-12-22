"""V9.0 encrypted backup and restore of every Ardora database (independent audit F04).

A backup is one file: AES-256-GCM over a ZIP that holds a consistent copy of each SQLite database (backup API, so the
server can keep running) and manifest.json (SHA-256, schema versions, rows per table, stock and sales totals). No
unencrypted copy touches the disk. restore() writes only into a new or empty folder, never over a live database, and
fails unless hashes, integrity, row counts and totals all match the manifest.

  export ARDORA_BACKUP_KEY=$(python3 backup.py new-key)      keep it in the secret manager, never next to the backups
  python3 backup.py create  DIR owner=/data/ops.db members=/data/founders.db club=/data/club.db
  python3 backup.py verify  FILE
  python3 backup.py restore FILE NEW_EMPTY_DIR
  python3 backup.py status  DIR [--max-age-hours 26]         exit 1 when the newest backup is missing or too old
  python3 backup.py prune   DIR --keep 30 --yes              deletes older backup files

Each database is copied at its own moment; between two databases a few seconds can lie, inside one never.
Copying the files to a second place is the job of the host and is not set up (needs a hosting decision)."""
import argparse
import hashlib
import io
import json
import os
import re
import sqlite3
import sys
import time
import zipfile

import vault as V

LABEL = "ardora-backup/1"
NAME = re.compile(r"ardora-(\d{8}T\d{6})Z-[0-9a-f]{12}\.backup")
MAX_TOTAL = 4 * 1024 ** 3


class BackupError(Exception):
    pass


def _q(name):
    return '"' + name.replace('"', '""') + '"'


def facts(db):
    """What must be equal before and after: integrity, schema, rows per table, money and stock totals."""
    ok = db.execute("PRAGMA integrity_check").fetchone()[0]
    if ok != "ok" or db.execute("PRAGMA foreign_key_check").fetchone():
        raise BackupError("database is damaged")
    tables = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    out = {"rows": {t: db.execute("SELECT COUNT(*) FROM " + _q(t)).fetchone()[0] for t in tables},  # nosec B608 - quoted, from sqlite_master
           "schema": sorted([r[0], r[1]] for r in db.execute("SELECT module, MAX(version) FROM schema_migrations GROUP BY module"))
           if "schema_migrations" in tables else [],
           "triggers": [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='trigger' ORDER BY name")]}
    if "li_movements" in tables and "value" in {r[1] for r in db.execute("PRAGMA table_info(li_items)")}:
        units, value = db.execute("SELECT COALESCE(SUM(on_hand),0), COALESCE(SUM(value),0) FROM li_items").fetchone()
        if (units, value) != db.execute("SELECT COALESCE(SUM(qty),0), COALESCE(SUM(value_delta),0) FROM li_movements").fetchone():
            raise BackupError("stock does not match its movement ledger")
        sales = [json.loads(r[0]) for r in db.execute("SELECT data FROM li_sales")]
        out["local"] = {"units": units, "value_cents": value, "sales": len(sales), "items_net_cents": sum(s["items_net"] for s in sales),
                        "tax_cents": sum(s["tax"] for s in sales), "refunds": sum(len(s["refunds"]) for s in sales)}
    return out


def create(databases, out_dir, key, clock=time.time):
    """databases: {name: path}. Returns {"path", "sha256", "manifest"}."""
    now = int(clock())
    manifest = {"format": LABEL, "created_at": now, "key_id": V.key_id(key), "databases": {}}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, path in sorted(databases.items()):
            if not re.fullmatch(r"[a-z][a-z0-9_-]{0,30}", name):
                raise BackupError("database names are short lowercase words")
            if not os.path.isfile(path):
                raise BackupError("no such database: " + name)       # connect() would silently create an empty one
            src, mem = sqlite3.connect(path, timeout=60), sqlite3.connect(":memory:")
            try:
                src.backup(mem)
                info, data = facts(mem), bytearray(mem.serialize())
                data[18:20] = b"\x01\x01"      # header: rollback journal, so the copy opens without a -wal file (the server sets WAL again)
                data = bytes(data)
            finally:
                mem.close()
                src.close()
            manifest["databases"][name] = dict(info, sha256=hashlib.sha256(data).hexdigest(), bytes=len(data))
            z.writestr(name + ".db", data)
        z.writestr("manifest.json", json.dumps(manifest, sort_keys=True))
    blob = V.seal(key, buf.getvalue(), LABEL)
    os.makedirs(out_dir, mode=0o700, exist_ok=True)
    stamp = time.strftime("%Y%m%dT%H%M%S", time.gmtime(now))
    path = os.path.join(out_dir, f"ardora-{stamp}Z-{hashlib.sha256(blob).hexdigest()[:12]}.backup")
    tmp = path + ".part"
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
        f.write(blob)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)                      # a crash leaves a .part file, never a half backup with a good name
    verify(path, key)                          # read back from disk before it counts as a backup
    return {"path": path, "sha256": hashlib.sha256(blob).hexdigest(), "manifest": manifest}


def _open(path, key):
    with open(path, "rb") as f:
        blob = f.read()
    with zipfile.ZipFile(io.BytesIO(V.unseal(key, blob, LABEL))) as z:
        if sum(i.file_size for i in z.infolist()) > MAX_TOTAL:
            raise BackupError("backup is larger than expected")
        manifest = json.loads(z.read("manifest.json"))
        if manifest.get("format") != LABEL:
            raise BackupError("unknown backup format")
        return manifest, {n: z.read(n + ".db") for n in manifest["databases"]}


def _same(db, data, want):
    if hashlib.sha256(data).hexdigest() != want["sha256"]:
        raise BackupError("checksum differs")
    have = json.loads(json.dumps(facts(db)))
    if have != {k: v for k, v in want.items() if k not in ("sha256", "bytes")}:
        raise BackupError("contents differ from the manifest")


def verify(path, key):
    """Decrypt and check everything in memory. Returns the manifest."""
    manifest, files = _open(path, key)
    for name, data in files.items():
        mem = sqlite3.connect(":memory:")
        try:
            mem.deserialize(data)
            _same(mem, data, manifest["databases"][name])
        finally:
            mem.close()
    return manifest


def restore(path, new_dir, key):
    """Write the databases into a new or empty folder and check them there. Returns the manifest and the seconds taken."""
    began = time.monotonic()
    manifest, files = _open(path, key)
    os.makedirs(new_dir, mode=0o700, exist_ok=True)
    if os.listdir(new_dir):
        raise BackupError("the target folder is not empty; a restore never overwrites")
    for name, data in files.items():
        target = os.path.join(new_dir, name + ".db")
        with open(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        db = sqlite3.connect(target)
        try:
            _same(db, data, manifest["databases"][name])
        finally:
            db.close()
    return {"manifest": manifest, "seconds": round(time.monotonic() - began, 3)}


def listing(folder):
    return sorted(n for n in (os.listdir(folder) if os.path.isdir(folder) else []) if NAME.fullmatch(n))


def status(folder, max_age_hours=26, clock=time.time):
    names = listing(folder)
    age = None
    if names:
        import calendar
        made = calendar.timegm(time.strptime(NAME.fullmatch(names[-1]).group(1), "%Y%m%dT%H%M%S"))
        age = round((clock() - made) / 3600, 2)
    return {"ok": age is not None and age <= max_age_hours, "count": len(names), "newest": names[-1] if names else None, "age_hours": age}


def prune(folder, keep):
    """Delete the oldest backup files, always keeping the newest `keep` (at least 7)."""
    if keep < 7:
        raise BackupError("keep at least 7 backups")
    old = listing(folder)[:-keep]
    for n in old:
        os.remove(os.path.join(folder, n))
    return old


def main(argv=None):
    ap = argparse.ArgumentParser(description="Encrypted Ardora backups")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("new-key")
    c = sub.add_parser("create")
    c.add_argument("dir")
    c.add_argument("db", nargs="+", help="name=path")
    v = sub.add_parser("verify")
    v.add_argument("file")
    r = sub.add_parser("restore")
    r.add_argument("file")
    r.add_argument("new_dir")
    st = sub.add_parser("status")
    st.add_argument("dir")
    st.add_argument("--max-age-hours", type=float, default=26)
    p = sub.add_parser("prune")
    p.add_argument("dir")
    p.add_argument("--keep", type=int, default=30)
    p.add_argument("--yes", action="store_true")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "new-key":
            print(V.new_key())
            return 0
        if a.cmd == "status":
            out = status(a.dir, a.max_age_hours)
            print(json.dumps(out))
            return 0 if out["ok"] else 1
        if a.cmd == "prune":
            if not a.yes:
                print("would delete:", listing(a.dir)[:-max(a.keep, 7)])
                return 0
            print("deleted:", prune(a.dir, a.keep))
            return 0
        key = V.load_key(os.environ.get("ARDORA_BACKUP_KEY"))
        if a.cmd == "create":
            out = create(dict(x.split("=", 1) for x in a.db), a.dir, key)
            print(json.dumps({"path": out["path"], "sha256": out["sha256"], "databases": sorted(out["manifest"]["databases"])}))
        elif a.cmd == "verify":
            print(json.dumps(verify(a.file, key), indent=1))
        else:
            print(json.dumps(restore(a.file, a.new_dir, key), indent=1))
        return 0
    except (BackupError, V.VaultError, sqlite3.DatabaseError, OSError, ValueError) as e:
        print("FAILED:", e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
