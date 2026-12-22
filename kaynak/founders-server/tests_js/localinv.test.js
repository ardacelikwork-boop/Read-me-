// Local Inventory core (V9.1): web/localinv.js must give the same results as localinv.py.
// node tests_js/localinv.test.js   (runs python3 tools/local_parity.py; RANDOM=n to change the random scenario count)
const path = require("path"), { execFileSync } = require("child_process");
const ROOT = path.join(__dirname, "..");
const LI = require(path.join(ROOT, "web", "localinv.js"));
const P = require(path.join(ROOT, "web", "profit.js"));
let pass = 0, fail = 0;
const ok = (c, m) => { if (c) pass++; else { fail++; if (fail < 30) console.log("FAIL", m); } };
const canon = v => JSON.stringify(v, (k, x) => (x && typeof x === "object" && !Array.isArray(x)) ? Object.keys(x).sort().reduce((o, kk) => (o[kk] = x[kk], o), {}) : x);

const N = Number(process.env.RANDOM || 300);
const data = JSON.parse(execFileSync("python3", ["-I", path.join(ROOT, "tools", "local_parity.py"), path.join(ROOT, "fixtures", "local_vectors.json"),
  "--random", String(N), "--len", "60"], { maxBuffer: 1 << 30 }).toString());
const SN = P.SAMPLE_CATALOG.map(r => r[0]);

function runJS(ops) {
  const st = LI.fresh(), out = [];
  let clock = 0;
  for (const [n, op] of ops.entries()) {
    clock = op.at;
    const role = op.as || "owner";
    const core = LI.Core(st, { now: () => clock, actor: [role + "-demo", role], selfnamed: SN, catalog: P.SAMPLE_CATALOG });
    const a = JSON.parse(JSON.stringify(op.args || {}));
    const own = LI.Core(st, { now: () => clock, actor: ["owner-demo", "owner"], selfnamed: SN, catalog: P.SAMPLE_CATALOG });
    const cur = () => op.op === "sale_action" ? ((own.sales(null, 1000).find(s => s.id === a.id) || { version: 1 }).version)
      : ((own.items().find(i => i.sku === a.sku) || { version: 1 }).version);
    if (a.expected_version === "@current") a.expected_version = cur();
    if (a.body && a.body.expected_version === "@current") a.body.expected_version = cur();
    if (a.request_id === undefined) a.request_id = "parity-" + String(n).padStart(6, "0");
    if (a.body && a.body.request_id === undefined) a.body.request_id = a.request_id;
    try {
      let r;
      switch (op.op) {
        case "create_item": r = core.createItem(a.body); break;
        case "update_item": r = core.updateItem(a.sku, a.changes, a.expected_version, a.request_id); break;
        case "adjust": r = core.adjust(a.sku, a.body); break;
        case "create_sale": r = core.createSale(a.body); break;
        case "sale_action": r = core.saleAction(a.id, a.act, a.body); break;
        case "quote": if (role === "owner" || role === "operator" || role === "viewer") r = core.quote(a.body); break;
        case "report": r = core.report(a.period, a.date); break;
        case "summary": r = core.summary(); break;
        case "check": r = core.check(); break;
        case "items": r = core.items(); break;
        case "movements": r = core.movements(a.sku || null, a.limit || 200); break;
        case "sales": r = core.sales(a.status || null, a.limit || 100); break;
        case "lots": r = core.lots(); break;
        case "trace": r = core.trace(a.sku, a.lot); break;
        case "recall": r = core.recall(a.sku, a.body); break;
        case "set_budget": r = core.setBudget(a.body); break;
        default: throw new Error("op " + op.op);
      }
      out.push({ ok: JSON.parse(JSON.stringify(r)) });
    } catch (e) { if (!e.code) throw e; out.push({ error: e.code }); }
  }
  return out;
}

let ops = 0, okOps = 0;
for (const sc of data.scenarios) {
  const js = runJS(sc.ops);
  sc.results.forEach((py, i) => {
    ops++; if (py.ok !== undefined) okOps++;
    const same = canon(py) === canon(js[i]);
    ok(same, `${sc.name} op ${i} ${sc.ops[i].op}: py ${canon(py).slice(0, 300)} js ${canon(js[i]).slice(0, 300)}`);
  });
}
// small direct checks
const st = LI.fresh(), c = LI.Core(st, { now: () => 1797696000, selfnamed: SN, catalog: P.SAMPLE_CATALOG });
let e1 = null; try { c.createItem({ sku: "S0102", name: "x", unit_cost: "1", price: "2", request_id: "direct-0001" }); } catch (e) { e1 = e.code; }
ok(e1 === "selfnamed_sku_refused", "Selfnamed SKU refused");
ok(LI.localDate(1797751800) === "2026-12-19", "07:30 UTC Dec 20 is Dec 19 in Los Angeles");
console.log(`localinv parity: ${data.scenarios.length} scenarios, ${ops} operations (${okOps} successful, ${ops - okOps} refused with the same code)`);
console.log(`localinv tests: ${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
