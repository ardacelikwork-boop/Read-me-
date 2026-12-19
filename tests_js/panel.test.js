// Owner panel browser tests (V8.7): browser demo (file://) and the real local server (admin_server.py --demo).
// node tests_js/panel.test.js   (needs Playwright + Chrome; axe-core from AXE_PATH, default /tmp/axe/node_modules/axe-core)
const path = require("path"), fs = require("fs"), os = require("os"), { spawn } = require("child_process");
const { chromium } = require(process.env.PW_PATH || "/opt/node22/lib/node_modules/playwright");
const AXE = fs.readFileSync(path.join(process.env.AXE_PATH || "/tmp/axe/node_modules/axe-core", "axe.min.js"), "utf8");
const ROOT = path.join(__dirname, "..");
const PANEL = path.join(ROOT, "dist", "ardora-v8.7-owner-panel.html");
let pass = 0, fail = 0;
const ok = (c, m) => { if (c) pass++; else { fail++; console.log("FAIL", m); } };
const SECTIONS = ["overview", "catalog", "profit", "founders", "club", "rewards", "inventory", "media", "launch", "audit"];

async function axe(page, label) {
  await page.addScriptTag({ content: AXE });
  const r = await page.evaluate(async () => (await axe.run(document, { resultTypes: ["violations"] })).violations
    .filter(v => v.impact === "serious" || v.impact === "critical").map(v => v.id + ":" + v.nodes.length));
  ok(r.length === 0, `axe ${label}: ${r.join(", ")}`);
}
async function toastText(page) { await page.waitForSelector("#status.show"); const t = await page.textContent("#status"); await page.evaluate(() => document.getElementById("status").className = "status"); return t; }
async function nav(page, id) {
  if (!(await page.isVisible(`#nav button[data-go="${id}"]`)) && await page.isVisible("#menuBtn")) await page.click("#menuBtn");
  await page.click(`#nav button[data-go="${id}"]`); await page.waitForFunction(() => !document.querySelector("#view").textContent.startsWith("Loading")); }

async function demo(browser) {
  const ctx = await browser.newContext({ viewport: { width: 1366, height: 900 } });
  const page = await ctx.newPage();
  const errors = [];
  page.on("console", m => { if (m.type() === "error") errors.push(m.text()); });
  page.on("pageerror", e => errors.push(String(e)));
  page.on("dialog", d => { errors.push("dialog: " + d.message()); d.dismiss(); });
  await page.goto("file://" + PANEL);
  await page.waitForSelector("#nav button");
  ok((await page.$$("#nav button")).length === 10, "10 menu items");
  ok((await page.textContent("#modeTag")).includes("Browser demo"), "demo mode tag");
  ok((await page.textContent("#view")).includes("Products (7 singles + 2 sets)"), "overview KPIs");
  for (const s of SECTIONS) { await nav(page, s); await axe(page, "demo " + s); }

  // Catalog: edit + version + history + rollback; source SKU has no input
  await nav(page, "catalog");
  ok(!(await page.$('tr[data-sku="S0102"] input[data-f="source_sku"]')), "source SKU not editable");
  await page.fill('tr[data-sku="S0102"] input[data-f="unit_cost"]', "15.95");
  await page.click('tr[data-sku="S0102"] [data-save]');
  let t = await toastText(page);
  ok(/version 2/.test(t) && /unit_cost 15.70→15.95/.test(t), "save shows diff: " + t);
  await page.waitForSelector('tr[data-sku="S0102"][data-v="2"]');
  await page.fill('tr[data-sku="A5817"] input[data-f="unit_cost"]', "");
  await page.click('tr[data-sku="A5817"] [data-save]');
  t = await toastText(page);
  ok(/cost_status draft→unknown/.test(t), "empty cost -> unknown: " + t);
  await page.waitForSelector('tr[data-sku="A5817"][data-v="2"]');
  await page.selectOption('tr[data-sku="S0102"] select[data-f="cost_status"]', "verified");
  await page.click('tr[data-sku="S0102"] [data-save]');
  t = await toastText(page);
  ok(/source and a date/.test(t), "verified needs source/date: " + t);
  await page.click('tr[data-sku="S0102"] [data-hist]');
  await page.waitForSelector("#histBox [data-rb]");
  await page.click('#histBox [data-rb="1"]');
  t = await toastText(page);
  ok(/rolled back \(new version 3\)/.test(t), "rollback: " + t);
  await page.waitForSelector('tr[data-sku="S0102"][data-v="3"]');
  ok((await page.inputValue('tr[data-sku="S0102"] input[data-f="unit_cost"]')) === "15.70", "rollback restored cost");
  // CSV dry run + apply
  await page.click("#dryBtn");
  await page.waitForSelector("#dryOut h3");
  const dry = await page.textContent("#dryOut");
  ok(/2 valid · 1 invalid/.test(dry) && /unknown SKU/.test(dry), "csv dry run: " + dry.slice(0, 120));
  ok((await page.inputValue('tr[data-sku="S0102"] input[data-f="unit_cost"]')) === "15.70", "dry run changed nothing");
  await page.click("#applyBtn");
  t = await toastText(page);
  ok(/Applied 1 product/.test(t) && /1 invalid/.test(t), "csv apply (A5848 unchanged, ZZZ9 invalid): " + t);

  // Profit Lab
  await nav(page, "profit");
  await page.click('[data-q="S0102,A5848,A5857"]');
  let out = await page.textContent("#plOut");
  ok(/\$102\.00/.test(out) && /39\.45%/.test(out) && /\$40\.24/.test(out), "trio uses imported S0102 cost 15.95: 40.24 / 39.45%");
  await page.click('[data-th="99.99"]');
  out = await page.textContent("#plOut");
  ok(/not met/.test(out) && /\$20\.94/.test(out), "99.99 below founders threshold");
  await page.click('[data-th="100.00"]');
  ok(/threshold: met/.test(await page.textContent("#plOut")), "100.00 meets threshold");
  await page.fill('#plLines input[data-k="unit_cost"]', "");
  out = await page.textContent("#plOut");
  ok(/Missing cost/.test(out) && /never treated as \$0/.test(out), "missing cost refuses contribution");
  await page.fill('#plLines input[data-k="unit_cost"]', "65.70");
  await page.fill("#payment_pct", "101");
  ok(/Input refused: payment_pct/.test(await page.textContent("#plOut")), "invalid fee refused");
  await page.fill("#payment_pct", "2.9");
  ok((await page.$$("#plBook tbody tr")).length >= 20, "scenario book rows");
  ok(/250/.test(await page.textContent("#plMonth")), "monthly table");
  const [dl] = await Promise.all([page.waitForEvent("download"), page.click("#plExport")]);
  const csv = fs.readFileSync(await dl.path(), "utf8");
  ok(/not invoices/.test(csv) && csv.split("\n").length > 20, "scenario CSV export");

  // Founders
  await nav(page, "founders");
  await page.click("#resForm button[type=submit]");
  ok(/verified phone/.test(await toastText(page)), "reserve needs phone");
  await page.check("#resPhone");
  await page.click("#resForm button[type=submit]");
  ok(/001\/100 reserved/.test(await toastText(page)), "card 001 reserved");
  await page.waitForSelector('.pool button[data-n="1"][data-s="reserved"]');
  await page.fill("#resOrder", "ORD-X-2"); await page.check("#resPhone");
  await page.fill("#resCust", "CUST-DEMO-1001");
  await page.click("#resForm button[type=submit]");
  ok(/already holds a card/.test(await toastText(page)), "one card per customer");
  await page.click('.pool button[data-n="1"]');
  await page.click('#cardBox [data-a="release"]');
  ok(/write why/.test(await toastText(page)), "release needs reason");

  // Rewards
  await nav(page, "rewards");
  await page.click("#ruleForm button[type=submit]");
  ok(/Saved draft v1/.test(await toastText(page)), "rule draft saved");
  await page.waitForSelector('tr[data-r="jan-2027-member-gift"] [data-act="submit"]');
  await page.click('tr[data-r="jan-2027-member-gift"] [data-act="submit"]');
  await toastText(page);
  await page.waitForSelector('tr[data-r="jan-2027-member-gift"] [data-act="approve_demo"]');
  await page.click('tr[data-r="jan-2027-member-gift"] [data-act="approve_demo"]');
  ok(/minimum basket/.test(await toastText(page)), "demo approval blocked by pending decisions");
  ok(await page.isDisabled('tr[data-r="jan-2027-member-gift"] [data-act="activate"]'), "activate disabled");

  // Launch + analytics
  await nav(page, "launch");
  ok((await page.$$("#lTable tbody tr")).length === 73, "73 master list IDs");
  await page.selectOption("#fP", "P0");
  ok(/of 73/.test(await page.textContent("#fCount")), "filter works");
  await page.click('[data-ev="purchase"]');
  ok(/blocked no consent/.test(await page.textContent("#aLog")), "analytics blocked without consent");
  await page.check("#aConsent");
  await page.click('[data-ev="purchase"]'); await page.click('[data-ev="purchase"]'); await page.click('[data-ev="refund"]');
  const alog = await page.textContent("#aLog");
  ok(/duplicate ignored/.test(alog) && /queued/.test(alog), "purchase idempotent");

  await nav(page, "audit");
  const audit = await page.textContent("#view");
  ok(/refused/.test(audit) && /product.update/.test(audit), "audit shows allowed and refused");

  // viewer role preview disables edits
  await page.selectOption("#roleSel", "viewer");
  await page.waitForSelector("#who:has-text('viewer')");
  await nav(page, "catalog");
  ok(await page.isDisabled('tr[data-sku="S0102"] [data-save]'), "viewer cannot save (demo)");
  await page.selectOption("#roleSel", "owner");

  // mobile
  await page.setViewportSize({ width: 390, height: 844 });
  await nav(page, "overview");
  ok(await page.isVisible("#menuBtn"), "mobile menu button");
  await page.click("#menuBtn");
  ok(await page.isVisible('#nav button[data-go="profit"]'), "mobile menu opens");
  await page.click('#nav button[data-go="profit"]');
  await page.waitForSelector("#plOut h2");
  const over = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  ok(over <= 1, "no horizontal page overflow on mobile: " + over);
  await axe(page, "demo mobile profit");
  await page.screenshot({ path: path.join(ROOT, "results87", "panel-mobile-profit.png") });
  await page.setViewportSize({ width: 1366, height: 900 });
  await nav(page, "profit");
  await page.screenshot({ path: path.join(ROOT, "results87", "panel-desktop-profit.png"), fullPage: false });
  await nav(page, "founders");
  await page.screenshot({ path: path.join(ROOT, "results87", "panel-desktop-founders.png") });
  ok(errors.length === 0, "no console errors (demo): " + errors.join(" | "));
  await ctx.close();
}

function startServer() {
  return new Promise((resolve, reject) => {
    const tokens = path.join(os.tmpdir(), "ardora-ops-tokens-" + process.pid + ".json");
    const port = 18700 + (process.pid % 500);
    const p = spawn("python3", ["admin_server.py", "--demo", "--port", String(port), "--tokens-file", tokens], { cwd: ROOT });
    let outText = "";
    p.stdout.on("data", d => { outText += d; if (outText.includes("http://")) setTimeout(() => resolve({ p, port, tokens: JSON.parse(fs.readFileSync(tokens, "utf8")), file: tokens }), 100); });
    p.stderr.on("data", d => process.stderr.write(d));
    p.on("exit", c => reject(new Error("server exited " + c)));
  });
}

async function server(browser) {
  const S = await startServer();
  const base = `http://127.0.0.1:${S.port}`;
  try {
    // raw API checks
    const r0 = await fetch(base + "/api/products");
    ok(r0.status === 401, "no token -> 401");
    ok((r0.headers.get("x-robots-tag") || "").includes("noindex"), "noindex header");
    ok((r0.headers.get("content-security-policy") || "").includes("frame-ancestors 'none'"), "CSP header");
    const hdr = (tok, extra) => Object.assign({ Authorization: "Bearer " + tok, "Content-Type": "application/json", "X-Ardora-Ops": "1" }, extra || {});
    let r = await fetch(base + "/api/products/S0102", { method: "POST", headers: hdr(S.tokens.viewer), body: JSON.stringify({ changes: { unit_cost: "1.00" }, expected_version: 1 }) });
    ok(r.status === 403, "viewer write -> 403");
    r = await fetch(base + "/api/products/S0102", { method: "POST", headers: { Authorization: "Bearer " + S.tokens.owner, "Content-Type": "text/plain" }, body: "{}" });
    ok(r.status === 415, "form-style post refused");
    r = await fetch(base + "/api/products/S0102", { method: "POST", headers: hdr(S.tokens.owner, { Origin: "https://evil.example" }), body: JSON.stringify({ changes: { unit_cost: "1.00" }, expected_version: 1 }) });
    ok(r.status === 403, "cross-origin post refused");
    r = await fetch(base + "/api/rules/jan-gift/activate", { method: "POST", headers: hdr(S.tokens.owner), body: "{}" });
    ok(r.status === 423, "activation 423 for owner");
    r = await fetch(base + "/api/products/S0102", { method: "POST", headers: hdr(S.tokens.owner), body: JSON.stringify({ changes: { source_sku: "X" }, expected_version: 1 }) });
    ok(r.status === 403 && (await r.json()).error === "immutable_source_sku", "source sku immutable via API");
    r = await fetch(base + "/api/products/S0102", { method: "POST", headers: hdr(S.tokens.owner), body: "not json" });
    ok(r.status === 400, "bad json 400");
    r = await fetch(base + "/api/nope", { headers: hdr(S.tokens.owner) });
    const nj = await r.json();
    ok(r.status === 404 && !JSON.stringify(nj).includes("Traceback"), "safe 404");
    r = await fetch(base + "/api/products", { method: "PUT", headers: hdr(S.tokens.owner) });
    ok(r.status === 405, "PUT 405");

    // two admins in two browser contexts editing the same product
    const ctxA = await browser.newContext(), ctxB = await browser.newContext();
    const A = await ctxA.newPage(), B = await ctxB.newPage();
    const errors = [];
    for (const pg of [A, B]) { pg.on("console", m => { if (m.type() === "error") errors.push(m.text()); }); pg.on("pageerror", e => errors.push(String(e))); }
    for (const [pg, tok] of [[A, S.tokens.owner], [B, S.tokens.operator]]) {
      await pg.goto(base + "/");
      await pg.fill("#tokenIn", tok);
      await pg.click("#loginForm button");
      await pg.waitForSelector("#nav button");
      await nav(pg, "catalog");
    }
    ok((await A.textContent("#modeTag")).includes("Local server"), "server mode tag");
    await A.fill('tr[data-sku="A5848"] input[data-f="price_draft"]', "35");
    await A.click('tr[data-sku="A5848"] [data-save]');
    ok(/version 2/.test(await toastText(A)), "admin A saved");
    await B.fill('tr[data-sku="A5848"] input[data-f="price_draft"]', "36");
    await B.click('tr[data-sku="A5848"] [data-save]');
    const tb = await toastText(B);
    ok(/version 2, you edited 1/.test(tb) && /reload/.test(tb), "admin B gets conflict: " + tb);
    // operator cannot roll back (button absent) / owner can apply import
    await B.click('tr[data-sku="A5848"] [data-hist]');
    await B.waitForSelector("#histBox table");
    ok(!(await B.$("#histBox [data-rb]")), "operator sees no rollback button");
    await B.click("#dryBtn"); await B.waitForSelector("#dryOut h3");
    ok(await B.isDisabled("#applyBtn"), "operator cannot apply import");
    for (const s of SECTIONS) { await nav(A, s); await axe(A, "server " + s); }
    // founders full flow via server
    await nav(A, "founders");
    await A.check("#resPhone"); await A.click("#resForm button[type=submit]");
    ok(/001\/100 reserved/.test(await toastText(A)), "server reserve");
    await A.waitForSelector('#cardBox [data-a="advance"]');
    await A.click('#cardBox [data-a="advance"]'); await toastText(A);
    await A.waitForSelector('#cardBox [data-a="advance"]');
    await A.click('#cardBox [data-a="advance"]'); await toastText(A);
    await A.waitForSelector('#cardBox [data-a="activate"]');
    await A.fill("#cCode", "DEMO-0000-0000-0000");
    await A.click('#cardBox [data-a="activate"]');
    ok(/refused \(bad_code\)/.test(await toastText(A)), "bad code refused");
    // report + snapshot: no personal refs
    r = await fetch(base + "/api/snapshot", { headers: hdr(S.tokens.owner) });
    const snap = await r.text();
    ok(r.status === 200 && !snap.includes("CUST-DEMO") && !snap.includes("ORD-DEMO"), "snapshot without personal refs");
    r = await fetch(base + "/api/audit", { headers: hdr(S.tokens.owner) });
    const au = await r.json();
    ok(au.some(a => a.action === "product.update" && !a.allowed) && au.some(a => a.action === "rule.activate" && !a.allowed), "server audit has refusals");
    ok(errors.filter(e => !/40[13] |status of 40[1349]|409|423|422/.test(e)).length === 0, "no unexpected console errors (server): " + errors.join(" | "));
    await ctxA.close(); await ctxB.close();
  } finally {
    S.p.kill(); try { fs.unlinkSync(S.file); } catch (e) {}
  }
}

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROME || "/usr/bin/google-chrome", args: ["--no-sandbox"] });
  try { await demo(browser); await server(browser); }
  catch (e) { fail++; console.log("FAIL exception", e && e.stack || e); }
  await browser.close();
  console.log(`panel tests: ${pass} passed, ${fail} failed`);
  process.exit(fail ? 1 : 0);
})();
