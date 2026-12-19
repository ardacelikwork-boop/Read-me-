"""V8.6 migration / rollback / restore dry run on synthetic data.
usage: python3 -I migration_dryrun.py <v8.5 server dir> <v8.6 server dir> <work dir>
1) V8.5 code creates club.db + inbox.db with synthetic data;  2) V8.6 code opens them (upgrade), backs up club.db;
3) V8.5 code opens the upgraded files again (rollback without restore);  4) restore the backup with V8.6 code."""
import json, subprocess, sys, os
v85, v86, work = sys.argv[1:4]
os.makedirs(work, exist_ok=True)
def run(code_dir, src):
    out = subprocess.run([sys.executable, "-I", "-c", "import sys; sys.path.insert(0, %r)\n" % code_dir + src], capture_output=True, text=True, cwd=work)
    if out.returncode: raise SystemExit(out.stderr)
    return json.loads(out.stdout.strip().splitlines()[-1])
SEED = """
import json, club as C, inbox as I
c = C.Club('club.db', clock=lambda: 1797624000)
for i in range(1, 21):
    c.order_paid({'id': i, 'customer': {'id': 100 + i % 5}, 'financial_status': 'paid', '_paid_at': 1797624000 - i * 86400 * 3,
                  'line_items': [{'price': '%d.00' % (40 + i), 'quantity': 1}]}, 'e%d' % i)
c.refund_created({'id': 'r1', 'order_id': 3, 'refund_line_items': [{'subtotal': '10.00'}]}, 'r1')
q = I.Inbox('inbox.db', b'local-test-secret-not-real-000000', clock=lambda: 1797624000)
b = json.dumps({'id': 1}).encode(); q.receive(b, {'X-Shopify-Topic': 'orders/paid', 'X-Shopify-Webhook-Id': 'w1', 'X-Shopify-Hmac-Sha256': I.sign(b, b'local-test-secret-not-real-000000')})
print(json.dumps({'liability': c.liability(), 'inbox': q.status()}))
"""
CHECK = """
import json, sqlite3, club as C, inbox as I
c = C.Club('club.db', clock=lambda: 1797624000); q = I.Inbox('inbox.db', b'local-test-secret-not-real-000000', clock=lambda: 1797624000)
db = sqlite3.connect('club.db'); v = dict(db.execute("select module, max(version) from schema_migrations group by module").fetchall()); db.close()
db = sqlite3.connect('inbox.db'); v.update(dict(db.execute("select module, max(version) from schema_migrations group by module").fetchall())); db.close()
print(json.dumps({'liability': c.liability(), 'inbox': q.status(), 'schema': v, 'consistent': all(c.ledger_consistent(100 + k) for k in range(5))}))
"""
r = {"1_v85_seed": run(v85, SEED)}
r["2_v86_upgrade"] = run(v86, CHECK)
r["2b_v86_backup"] = run(v86, "import json, club as C\nprint(json.dumps(C.Club('club.db', clock=lambda: 1797624000).backup('club-backup.db')))")
r["3_v85_rollback_opens_upgraded_db"] = run(v85, CHECK.replace("'consistent'", "'consistent_v85'"))
r["4_v86_restore"] = run(v86, "import json, club as C\nc=C.Club('club.db', clock=lambda: 1797624000); c.restore('club-backup.db'); print(json.dumps(c.liability()))")
r["same_totals_everywhere"] = len({json.dumps(r[k]["liability"] if "liability" in r[k] else r[k], sort_keys=True) for k in ("1_v85_seed", "2_v86_upgrade", "3_v85_rollback_opens_upgraded_db")} | {json.dumps(r["4_v86_restore"], sort_keys=True)}) == 1
print(json.dumps(r, indent=1))
