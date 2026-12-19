// Runs the shared hand-calculated vectors against web/profit.js. node tests_js/profit.test.js
const path = require("path");
const P = require(path.join(__dirname, "..", "web", "profit.js"));
const V = require(path.join(__dirname, "..", "fixtures", "profit_vectors.json"));
let pass = 0, fail = 0;
function ok(cond, msg) { if (cond) pass++; else { fail++; console.log("FAIL", msg); } }
function build(c) {
  const lines = c.lines === "trio" ? V.trio : c.lines;
  return Object.assign({}, V.base, c.extra || {}, { lines: JSON.parse(JSON.stringify(lines)) });
}
function pick(r, k) {
  if (k.startsWith("variable_costs.")) return r.usd.variable_costs[k.split(".")[1]];
  if (r.usd && k in r.usd && typeof r.usd[k] !== "object") return r.usd[k];
  return r[k];
}
for (const c of V.normal.concat(V.edge)) {
  if (c.error) {
    try { P.calculate(build(c)); ok(false, c.id + " should fail"); }
    catch (e) { ok(e instanceof P.ProfitError && e.field === c.error, c.id + " field " + e.field); }
    continue;
  }
  let r;
  try { r = P.calculate(build(c)); } catch (e) { ok(false, c.id + " threw " + e.message); continue; }
  for (const [k, want] of Object.entries(c.expect)) {
    const got = pick(r, k);
    ok(JSON.stringify(got) === JSON.stringify(want), `${c.id} ${k}: got ${JSON.stringify(got)} want ${JSON.stringify(want)}`);
  }
}
for (const m of V.monthly) {
  const r = P.monthly(build({ lines: "trio" }), m.orders, m.founders_already, 100, V.tiers);
  for (const [k, want] of Object.entries(m.expect)) ok(r[k] === want, `${m.id} ${k}: ${r[k]} vs ${want}`);
}
// cross-check a random sweep against python output file if present
const fs = require("fs");
const sweep = path.join(__dirname, "..", "results87", "profit-sweep.json");
if (fs.existsSync(sweep)) {
  const S = JSON.parse(fs.readFileSync(sweep, "utf8"));
  for (const s of S) {
    let got;
    try { const r = P.calculate(s.input); got = { c: r.usd.contribution, m: r.margin_pct, f: r.usd.payment_fee, st: r.status }; }
    catch (e) { got = { error: e.field }; }
    ok(JSON.stringify(got) === JSON.stringify(s.out), "sweep " + JSON.stringify(s.input).slice(0, 80) + " " + JSON.stringify(got) + " vs " + JSON.stringify(s.out));
  }
  console.log("sweep cases:", S.length);
}
console.log(`profit.js vectors: ${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
