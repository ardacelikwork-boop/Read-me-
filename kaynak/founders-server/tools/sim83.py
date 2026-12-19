"""V8.3 preview data: runs the REAL V8.3 server code on a throwaway database with SAMPLE inputs (no real customers,
no store, fake phone numbers from the test suite). Output: /home/user/out83/preview/sim83.json"""
import json, os, sys
sys.path.insert(0, "/home/user/v83")
os.chdir("/home/user/v83")
import admin as AD
import collection as C
import production as PR
import shopify_sync as SY
import test_v83 as T
from test_v81 import OWNER_ACTOR


class Sim(T.V83):
    def runTest(self):
        pass


s = Sim()
s.setUp()
SAMPLE_SPEC = dict(filament_g=38, filament_price_kg=22.0, print_minutes=95, pieces_per_plate=2, printer_watts=120, electricity_kwh=0.30,
                   labour_minutes=6, labour_rate_hour=20.0, packaging=0.45, wear_per_hour=0.15, failure_rate=0.08)
# draft series (all drafts, nothing activated), then two sample pieces activated with sample gifts so the flows can run
C.seed_drafts(s.col)
for code, sku in (("RC1-BASE", "G-BASE"), ("RC1-SERUM", "G-SERUM"), ("RC1-LIP", "G-LIP"), ("RC1-BRUSH", "G-BRUSH")):
    s.add_gift(sku, on_hand=2 if sku != "G-SERUM" else 0, name=code + " (sample gift)", capacity_per_week=6)
    s.prod.spec_set(sku, OWNER_ACTOR, verified=1, **SAMPLE_SPEC)
    s.prod.apply_cost_to_inventory(sku, OWNER_ACTOR)
    s.inv.gift_activate(sku, OWNER_ACTOR)          # cost changed -> owner approves the gift again
    s.col.piece_upsert("staff:2", code=code, gift_sku=sku, image_url="https://example.test/%s.jpg" % code.lower())
    s.col.piece_activate(code, OWNER_ACTOR)
s.prod.printer_set("P1", "Printer 1 (sample)", 8, days_per_week=5)
cost = PR.unit_cost(SAMPLE_SPEC)
s.full_member(1, 120.0)
s.buy(1, 160.0)
s.col.evaluate(1)
s.col.accept(1, "RC1-BASE")
s.col.accept(1, "RC1-SERUM")          # no stock -> reserved from production
s.col.save_layout(1, [{"code": "RC1-BASE", "x": 0, "y": 3, "rot": 0}])
jobs = s.prod.plan_jobs()
j = s.prod.job_add("G-SERUM", 4, "staff:3", priority=1)   # sample batch
s.prod.job_start(j, "P1", "staff:3")
s.prod.job_printed(j, "staff:3")
s.prod.qc_record(j, 3, 1, "staff:3", defects=["stringing"])
out = {
    "note": "SIMULATION: real V8.3 server code, sample inputs, test customers. Not store data. Costs are sample numbers, not Ardora's.",
    "sample_spec": SAMPLE_SPEC, "unit_cost": cost,
    "capacity": s.prod.capacity(), "queue": s.prod.queue(), "qc": s.prod.qc_summary(),
    "collection_view": s.col.view(1), "drafts": [dict(code=d["code"], name=d["name"], type=d["module_type"], w=d["w"], h=d["h"],
                                                      unlock=d.get("unlock_spend"), box=bool(d.get("in_mystery_box"))) for d in C.DRAFT_SERIES],
    "overview": AD.overview(s.f, s.r), "cost_by_source": AD.cost_by_source(s.f),
    "shipping": SY.simulate_shipping(),
}
os.makedirs("/home/user/out83/preview", exist_ok=True)
json.dump(out, open("/home/user/out83/preview/sim83.json", "w"), indent=1, default=str)
print(json.dumps({"unit_cost": cost["total"], "queue": len(out["queue"]), "qc": out["qc"], "pieces": len(out["collection_view"]["pieces"])}))
s.tearDown() if hasattr(s, "tearDown") else None
