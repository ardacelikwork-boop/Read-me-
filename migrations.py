"""V8.5 versioned schema migrations (development only, standard library).

Every module that owns tables registers an ordered list of (version, name, step). A step is SQL text or a
function(db). Migrator.apply() runs each missing step inside one write transaction per step and records it in
schema_migrations(module, version, name, checksum, applied_at). Re-running is a no-op. A failing step rolls back
and leaves the database at the previous version. A changed step (checksum differs from the recorded one) is
refused, so a migration that already ran in production is never silently edited.

Production uses the same numbered steps as files run by the deploy job against PostgreSQL (see
docs/17-v8.5/ALTYAPI_VE_GUVENLIK_RAPORU.md); this runner mirrors them for SQLite tests.
"""
import hashlib
import inspect
import sqlite3
import time

META = """CREATE TABLE IF NOT EXISTS schema_migrations (
  module TEXT NOT NULL, version INTEGER NOT NULL, name TEXT NOT NULL, checksum TEXT NOT NULL, applied_at INTEGER NOT NULL,
  PRIMARY KEY (module, version));"""


class MigrationError(Exception):
    pass


def _checksum(step):
    src = step if isinstance(step, str) else inspect.getsource(step)
    return hashlib.sha256(src.encode()).hexdigest()[:16]


class Migrator:
    def __init__(self, module, steps):
        versions = [v for v, _, _ in steps]
        if versions != sorted(versions) or len(set(versions)) != len(versions) or (versions and versions[0] != 1):
            raise MigrationError("steps must be numbered 1..n in order")
        self.module, self.steps = module, steps

    def current(self, db):
        db.execute(META)
        row = db.execute("SELECT MAX(version) FROM schema_migrations WHERE module=?", (self.module,)).fetchone()
        return row[0] or 0

    def applied(self, db):
        db.execute(META)
        return {v: c for v, c in db.execute("SELECT version, checksum FROM schema_migrations WHERE module=?", (self.module,))}

    def apply(self, db, target=None, clock=time.time):
        """Apply missing steps up to target (default: latest). db must be in autocommit mode (isolation_level=None)."""
        done = self.applied(db)
        for version, name, step in self.steps:
            if target is not None and version > target:
                break
            ck = _checksum(step)
            if version in done:
                if done[version] != ck:
                    raise MigrationError("%s migration %d (%s) was changed after it ran" % (self.module, version, name))
                continue
            db.execute("BEGIN IMMEDIATE")
            try:
                if isinstance(step, str):
                    for stmt in [s for s in step.split(";") if s.strip()]:
                        db.execute(stmt)
                else:
                    step(db)
                db.execute("INSERT INTO schema_migrations(module,version,name,checksum,applied_at) VALUES (?,?,?,?,?)",
                           (self.module, version, name, ck, int(clock())))
                db.execute("COMMIT")
            except Exception as exc:
                db.execute("ROLLBACK")
                raise MigrationError("%s migration %d (%s) failed: %s" % (self.module, version, name, exc)) from exc
        return self.current(db)


def connect(path):
    db = sqlite3.connect(path, timeout=60, isolation_level=None)
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA busy_timeout=60000")
    return db
