"""
Ardora 3D production management (V8.3). Standard library only; shares the Founders database.

  * cost calculator per piece: filament (grams x price per kg), print time x printer power x electricity price,
    labour, packaging, machine wear, and failure (scrap) rate. The result is the REAL cost of one good piece;
    every input is the owner's own number (nothing is guessed; missing inputs -> cost None and listed);
  * printers with daily hours: daily and weekly capacity per piece from its print time;
  * job queue: pieces that are reserved for customers but not on hand, plus minimum stock, become print jobs
    (queued -> printing -> qc -> done / failed). Nothing prints by itself: a person starts and finishes jobs;
  * quality control record for every finished job; only pieces that pass QC enter stock (inventory.record_stock);
    failed pieces are logged as scrap with their cost.
"""
import json
import math

import founders as F
import inventory as INV

SCHEMA = """
CREATE TABLE IF NOT EXISTS production_specs (
  sku TEXT PRIMARY KEY,
  filament_g REAL,               -- grams per good piece incl. supports
  filament_price_kg REAL,        -- USD per kg
  print_minutes REAL,            -- minutes per piece (on one plate it is divided by pieces_per_plate)
  pieces_per_plate INTEGER NOT NULL DEFAULT 1,
  printer_watts REAL,            -- average draw while printing
  electricity_kwh REAL,          -- USD per kWh
  labour_minutes REAL,           -- post-processing, assembly, QC, packing
  labour_rate_hour REAL,         -- USD per hour
  packaging REAL,                -- USD per piece
  wear_per_hour REAL NOT NULL DEFAULT 0,  -- nozzle / bed / maintenance USD per print hour (optional)
  failure_rate REAL,             -- share of failed prints, 0..0.9
  verified INTEGER NOT NULL DEFAULT 0,
  updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS printers (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  hours_per_day REAL NOT NULL,   -- planned printing hours per day
  days_per_week INTEGER NOT NULL DEFAULT 6,
  active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS print_jobs_3d (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  sku TEXT NOT NULL,
  qty INTEGER NOT NULL CHECK (qty > 0),
  reason TEXT NOT NULL,          -- reserved_for_customers / min_stock / manual
  status TEXT NOT NULL CHECK (status IN ('queued','printing','qc','done','failed','cancelled')),
  printer_id TEXT,
  priority INTEGER NOT NULL DEFAULT 5,
  created_at INTEGER NOT NULL,
  started_at INTEGER,
  finished_at INTEGER,
  actor TEXT
);
CREATE TABLE IF NOT EXISTS qc_records (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  job_id INTEGER NOT NULL REFERENCES print_jobs_3d(id),
  at INTEGER NOT NULL,
  passed INTEGER NOT NULL,
  failed INTEGER NOT NULL,
  defects TEXT,                  -- JSON list: stringing, warping, layer_shift, color, size, finish, other
  inspector TEXT NOT NULL,
  scrap_cost REAL
);
"""
INPUTS = ("filament_g", "filament_price_kg", "print_minutes", "printer_watts", "electricity_kwh", "labour_minutes",
          "labour_rate_hour", "packaging", "failure_rate")
DEFECTS = ("stringing", "warping", "layer_shift", "color", "size", "finish", "other")


def unit_cost(spec):
    """Real cost of ONE good piece, with its parts. None + missing list when an input is unknown."""
    missing = [k for k in INPUTS if spec.get(k) is None]
    if missing:
        return {"total": None, "missing": missing}
    if not 0 <= spec["failure_rate"] < 0.9:
        raise F.Rejected("bad_spec", "Failure rate must be between 0 and 0.9.")
    per_plate = max(int(spec.get("pieces_per_plate") or 1), 1)
    hours = spec["print_minutes"] / 60.0 / per_plate
    parts = {
        "filament": spec["filament_g"] / 1000.0 * spec["filament_price_kg"],
        "electricity": hours * spec["printer_watts"] / 1000.0 * spec["electricity_kwh"],
        "machine_wear": hours * (spec.get("wear_per_hour") or 0.0),
        "labour": spec["labour_minutes"] / 60.0 * spec["labour_rate_hour"],
    }
    made = sum(parts.values())
    # a failed print wastes the printing (filament, power, wear) but not post-processing labour
    printing = parts["filament"] + parts["electricity"] + parts["machine_wear"]
    parts["failure_allowance"] = printing * spec["failure_rate"] / (1 - spec["failure_rate"])
    parts["packaging"] = spec["packaging"]
    total = made + parts["failure_allowance"] + parts["packaging"]
    return {"total": round(total, 2), "parts": {k: round(v, 3) for k, v in parts.items()}, "missing": [],
            "print_hours_per_piece": round(hours, 3)}


class Production:
    def __init__(self, founders, inventory=None):
        self.f = founders
        self.inv = inventory or INV.Inventory(founders)
        db = self.f._connect()
        db.executescript(SCHEMA)
        db.close()

    # ------------------------------------------------------------ specs and cost
    def spec_set(self, sku, actor, **fields):
        bad = set(fields) - set(INPUTS) - {"pieces_per_plate", "wear_per_hour", "verified"}
        if bad:
            raise F.Rejected("bad_spec", "Unknown fields: " + ", ".join(sorted(bad)))
        for k, v in fields.items():
            if v is not None and float(v) < 0:
                raise F.Rejected("bad_spec", "Values cannot be negative.")

        def tx(db):
            if not INV._row(db, sku):
                raise F.Rejected("unknown_gift", "Add the gift to the inventory first.")
            now = self.f._now()
            db.execute("INSERT OR IGNORE INTO production_specs(sku, updated_at) VALUES (?,?)", (sku, now))
            if fields:
                db.execute("UPDATE production_specs SET %s, updated_at=? WHERE sku=?" % ",".join(k + "=?" for k in fields),  # nosec B608
                           list(fields.values()) + [now, sku])
            self.f._log(db, "production_spec_set", None, None, {"sku": sku, "actor": actor, "fields": sorted(fields)})
            return self._spec(db, sku)
        return self.f._run(tx)

    @staticmethod
    def _spec(db, sku):
        cur = db.execute("SELECT * FROM production_specs WHERE sku=?", (sku,))
        r = cur.fetchone()
        return dict(zip([c[0] for c in cur.description], r)) if r else None

    def cost(self, sku):
        db = self.f._connect()
        try:
            s = self._spec(db, sku)
        finally:
            db.close()
        if not s:
            return {"total": None, "missing": list(INPUTS)}
        out = unit_cost(s)
        out["verified"] = bool(s["verified"])
        return out

    def apply_cost_to_inventory(self, sku, actor):
        """Owner step: copy the calculated cost (without packaging) and packaging into the gift. The gift goes back
        to draft if its cost changed (inventory rule) and is marked verified only when the spec is verified."""
        c = self.cost(sku)
        if c["total"] is None:
            raise F.Rejected("cost_missing", "Missing inputs: " + ", ".join(c["missing"]))
        unit = round(c["total"] - c["parts"]["packaging"], 2)
        self.inv.gift_upsert(actor, sku=sku, unit_cost=unit, packaging_cost=round(c["parts"]["packaging"], 2))
        # V8.3 review: a cost change on an active gift resets it to draft + unverified (inventory rule); the verified
        # flag of the production spec is applied afterwards, the owner still re-activates the gift.
        self.inv.gift_upsert(actor, sku=sku, cost_verified=1 if c["verified"] else 0)
        return {"sku": sku, "unit_cost": unit, "packaging_cost": c["parts"]["packaging"], "verified": c["verified"]}

    # ------------------------------------------------------------ capacity
    def printer_set(self, pid, name, hours_per_day, days_per_week=6, active=True):
        if not 0 < float(hours_per_day) <= 24 or not 1 <= int(days_per_week) <= 7:
            raise F.Rejected("bad_printer", "Hours 1-24 per day, 1-7 days per week.")
        self.f._run(lambda db: db.execute(
            "INSERT INTO printers(id,name,hours_per_day,days_per_week,active) VALUES (?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
            "name=excluded.name, hours_per_day=excluded.hours_per_day, days_per_week=excluded.days_per_week, active=excluded.active",
            (pid, name, float(hours_per_day), int(days_per_week), int(bool(active)))))

    def capacity(self, sku=None):
        """Printer hours per day / week and, per SKU with a spec, good pieces per day / week (after failures)."""
        db = self.f._connect()
        try:
            pr = db.execute("SELECT hours_per_day, days_per_week FROM printers WHERE active=1").fetchall()
            specs = [self._spec(db, s[0]) for s in db.execute("SELECT sku FROM production_specs" + (" WHERE sku=?" if sku else ""),  # nosec B608
                                                             (sku,) if sku else ()).fetchall()]
            booked = db.execute("SELECT IFNULL(SUM(j.qty * s.print_minutes / MAX(s.pieces_per_plate,1)),0) FROM print_jobs_3d j "
                                "JOIN production_specs s ON s.sku=j.sku WHERE j.status IN ('queued','printing')").fetchone()[0]
        finally:
            db.close()
        day_h = sum(p[0] for p in pr)
        week_h = sum(p[0] * p[1] for p in pr)
        out = {"printers": len(pr), "hours_per_day": round(day_h, 1), "hours_per_week": round(week_h, 1),
               "queued_hours": round(booked / 60.0, 1), "pieces": {}}
        for s in specs:
            if not s or not s["print_minutes"]:
                continue
            per_h = 60.0 / (s["print_minutes"] / max(s["pieces_per_plate"], 1))
            ok = 1 - (s["failure_rate"] or 0)
            out["pieces"][s["sku"]] = {"per_day": int(math.floor(day_h * per_h * ok)), "per_week": int(math.floor(week_h * per_h * ok))}
        return out

    def sync_capacity_to_inventory(self, actor):
        """Writes each gift's weekly good-piece capacity into the inventory (used to limit promises)."""
        cap = self.capacity()
        for sku, c in cap["pieces"].items():
            self.inv.gift_upsert(actor, sku=sku, capacity_per_week=c["per_week"])
        return cap["pieces"]

    # ------------------------------------------------------------ job queue
    def plan_jobs(self, actor="system:plan"):
        """Queue what is needed (idempotent): reserved-but-missing pieces first (priority 1), then refill to minimum
        stock (priority 5), minus pieces already queued or printing. Only in-house gifts. Never starts a printer."""
        def tx(db):
            now = self.f._now()
            made = []
            for (sku,) in db.execute("SELECT sku FROM reward_gifts WHERE made_in_house=1 AND status IN ('active','paused')").fetchall():
                g = INV._row(db, sku)
                open_qty = db.execute("SELECT IFNULL(SUM(qty),0) FROM print_jobs_3d WHERE sku=? AND status IN ('queued','printing','qc')",
                                      (sku,)).fetchone()[0]
                short = max(g["reserved"] - g["on_hand"], 0)
                refill = max(g["min_stock"] + g["reserved"] - g["on_hand"], 0) - short
                for qty, reason, prio in ((short, "reserved_for_customers", 1), (refill, "min_stock", 5)):
                    take = min(open_qty, qty)
                    open_qty -= take
                    qty -= take
                    if qty > 0:
                        jid = db.execute("INSERT INTO print_jobs_3d(sku,qty,reason,status,priority,created_at,actor) VALUES (?,?,?,?,?,?,?)",
                                         (sku, qty, reason, "queued", prio, now, actor)).lastrowid
                        made.append({"id": jid, "sku": sku, "qty": qty, "reason": reason})
            return made
        return self.f._run(tx)

    def job_add(self, sku, qty, actor, priority=5):
        try:
            qty, priority = int(qty), int(priority)
        except (TypeError, ValueError):   # V8.3 review: was a 500
            raise F.Rejected("bad_job", "Quantity and priority must be whole numbers.")
        if not 1 <= qty <= 1000 or not 1 <= priority <= 9:
            raise F.Rejected("bad_job", "Quantity 1-1000, priority 1-9.")

        def tx(db):
            g = INV._row(db, sku)
            if not g or not g["made_in_house"]:   # V8.3 review: jobs for unknown or bought-in gifts were accepted
                raise F.Rejected("bad_job", "Only in-house 3D printed gifts can be queued.")
            return db.execute("INSERT INTO print_jobs_3d(sku,qty,reason,status,priority,created_at,actor) VALUES (?,?,?,?,?,?,?)",
                              (sku, qty, "manual", "queued", priority, self.f._now(), actor)).lastrowid
        return self.f._run(tx)

    def job_start(self, job_id, printer_id, actor):
        def tx(db):
            if not db.execute("SELECT 1 FROM printers WHERE id=? AND active=1", (printer_id,)).fetchone():
                raise F.Rejected("bad_printer", "Unknown or inactive printer.")
            if db.execute("SELECT 1 FROM print_jobs_3d WHERE printer_id=? AND status='printing'", (printer_id,)).fetchone():
                raise F.Rejected("printer_busy", "This printer is already printing.")
            n = db.execute("UPDATE print_jobs_3d SET status='printing', printer_id=?, started_at=?, actor=? WHERE id=? AND status='queued'",
                           (printer_id, self.f._now(), actor, job_id)).rowcount
            if not n:
                raise F.Rejected("bad_state", "Only queued jobs can start.")
            return "printing"
        return self.f._run(tx)

    def job_printed(self, job_id, actor):
        n = self.f._run(lambda db: db.execute("UPDATE print_jobs_3d SET status='qc', finished_at=? WHERE id=? AND status='printing'",
                                              (self.f._now(), job_id)).rowcount)
        if not n:
            raise F.Rejected("bad_state", "Only printing jobs can be finished.")
        return "qc"

    def qc_record(self, job_id, passed, failed, inspector, defects=()):
        """Quality control. Passed pieces enter stock (one transaction); failed pieces are scrap with their cost."""
        try:
            passed, failed = int(passed), int(failed)
        except (TypeError, ValueError):
            raise F.Rejected("bad_qc", "Passed and failed must be whole numbers.")
        if isinstance(defects, str):
            defects = [defects]
        bad = [d for d in defects if d not in DEFECTS]
        if bad:
            raise F.Rejected("bad_qc", "Unknown defect: " + ", ".join(bad))

        def tx(db):
            now = self.f._now()
            j = db.execute("SELECT sku, qty, status FROM print_jobs_3d WHERE id=?", (job_id,)).fetchone()
            if not j or j[2] != "qc":
                raise F.Rejected("bad_state", "Only printed jobs waiting for QC can be checked.")
            sku, qty, _ = j
            if int(passed) < 0 or int(failed) < 0 or int(passed) + int(failed) != qty:
                raise F.Rejected("bad_qc", "Passed + failed must equal the job quantity (%d)." % qty)
            spec = self._spec(db, sku)
            c = unit_cost(spec) if spec else {"total": None}
            scrap = None
            if c["total"] is not None and failed:
                printing = c["parts"]["filament"] + c["parts"]["electricity"] + c["parts"]["machine_wear"]
                scrap = round(printing * int(failed), 2)
            db.execute("INSERT INTO qc_records(job_id,at,passed,failed,defects,inspector,scrap_cost) VALUES (?,?,?,?,?,?,?)",
                       (job_id, now, int(passed), int(failed), json.dumps(list(defects)), inspector, scrap))
            db.execute("UPDATE print_jobs_3d SET status=? WHERE id=?", ("done" if int(passed) else "failed", job_id))
            if int(passed):
                db.execute("UPDATE reward_gifts SET on_hand=on_hand+?, updated_at=? WHERE sku=?", (int(passed), now, sku))
                db.execute("INSERT INTO gift_moves(at,sku,kind,qty,ref,actor) VALUES (?,?,?,?,?,?)",
                           (now, sku, "produce", int(passed), "job:%d" % job_id, inspector))
            if failed:
                self.f._sec(db, "production_scrap", "info", "gift:" + sku, {"job": job_id, "failed": int(failed), "scrap_cost": scrap})
            return {"stocked": int(passed), "scrap": int(failed), "scrap_cost": scrap}
        return self.f._run(tx)

    def queue(self):
        db = self.f._connect()
        try:
            rows = db.execute("SELECT id, sku, qty, reason, status, printer_id, priority, created_at FROM print_jobs_3d "
                              "WHERE status IN ('queued','printing','qc') ORDER BY priority, id").fetchall()
        finally:
            db.close()
        return [dict(zip(("id", "sku", "qty", "reason", "status", "printer_id", "priority", "created_at"), r)) for r in rows]

    def qc_summary(self, days=30):
        db = self.f._connect()
        try:
            r = db.execute("SELECT IFNULL(SUM(passed),0), IFNULL(SUM(failed),0), IFNULL(SUM(scrap_cost),0) FROM qc_records WHERE at>=?",
                           (self.f._now() - days * F.DAY,)).fetchone()
            defects = {}
            for (d,) in db.execute("SELECT defects FROM qc_records WHERE at>=?", (self.f._now() - days * F.DAY,)):
                for x in json.loads(d or "[]"):
                    defects[x] = defects.get(x, 0) + 1
        finally:
            db.close()
        total = r[0] + r[1]
        return {"passed": r[0], "failed": r[1], "failure_rate": round(r[1] / total, 3) if total else None,
                "scrap_cost": round(r[2], 2), "defects": defects}
