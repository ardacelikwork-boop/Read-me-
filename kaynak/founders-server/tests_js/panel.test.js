// Owner panel browser tests (V8.7): browser demo (file://) and the real local server (admin_server.py --demo).
// node tests_js/panel.test.js   (needs Playwright + Chrome; axe-core from AXE_PATH, default /tmp/axe/node_modules/axe-core)
// V9.0: axe counts violations of every impact level, not only serious and critical ones.
const path = require("path"), crypto = require("crypto"), fs = require("fs"), os = require("os"), { spawn } = require("child_process");
const { chromium } = require(process.env.PW_PATH || "/opt/node22/lib/node_modules/playwright");
const AXE = fs.readFileSync(path.join(process.env.AXE_PATH || "/tmp/axe/node_modules/axe-core", "axe.min.js"), "utf8");
const ROOT = path.join(__dirname, "..");
const PANEL = path.join(ROOT, "dist", "ardora-v9.1-owner-panel.html");
let pass = 0, fail = 0;
const ok = (c, m) => { if (c) { pass++; if (process.env.VERBOSE) console.log("ok  ", m); } else { fail++; console.log("FAIL", m); } };
const OUT = path.join(ROOT, "results91"); fs.mkdirSync(OUT, { recursive: true });
const SECTIONS = ["overview", "catalog", "profit", "founders", "club", "rewards", "inventory", "local", "media", "launch", "audit"];

async function axe(page, label) {
  await page.evaluate(AXE); // not a script tag: the page policy (CSP) refuses inline scripts
  const r = await page.evaluate(async () => (await axe.run(document, { resultTypes: ["violations"] })).violations
    .map(v => v.id + "(" + v.impact + "):" + v.nodes.length + " " + v.nodes[0].target.join(" ")));
  ok(r.length === 0, `axe ${label}: ${r.join(", ")}`);
}
async function toastText(page) { await page.waitForSelector("#status.show"); const t = await page.textContent("#status"); await page.evaluate(() => document.getElementById("status").className = "status"); return t; }
async function nav(page, id) {
  if (!(await page.isVisible(`#nav button[data-go="${id}"]`)) && await page.isVisible("#menuBtn")) await page.click("#menuBtn");
  await page.click(`#nav button[data-go="${id}"]`); await page.waitForFunction(() => !document.querySelector("#view").textContent.startsWith("Loading")); }


// V9.1: lots with expiry, recall with its sales list, claim code and (demo only) the customer's side
async function lotsAndMembers(page, label) {
  const toastAfter = async fn => { const old = await page.textContent("#status"); await fn(); await page.waitForFunction(o => document.getElementById("status").textContent !== o, old); return page.textContent("#status"); };
  await page.click('#liItems tr[data-sku="L-S0024"] button[data-act="receive"]');
  await page.fill("#aQty", "2"); await page.fill("#aBatch", "early-7"); await page.fill("#aExp", "2027-13");
  let t = await toastAfter(() => page.click('#aForm button[type="submit"]'));
  ok(/YYYY-MM/.test(t), label + " lots: impossible expiry refused " + t);
  await page.fill("#aExp", "2027-10");
  await page.click('#aForm button[type="submit"]'); await page.waitForSelector('#liLots tr[data-lot="EARLY-7"]');
  ok(/2027-10-31/.test(await page.textContent('#liLots tr[data-lot="EARLY-7"]')), label + " lots: month expiry becomes its last day");
  ok((await page.$eval('#liLots tr[data-sku="L-S0024"]', r => r.dataset.lot)) === "EARLY-7", label + " lots: expires first is listed first");
  const last = await page.$eval("#liSales tbody tr", r => r.dataset.id);
  await page.selectOption(".liLs", "L-S0024"); await page.fill("#liPref", "POS-77"); await page.click('#liSale button[type="submit"]');
  await page.waitForFunction(o => { const r = document.querySelector("#liSales tbody tr"); return r && r.dataset.id !== o; }, last);
  const id = await page.$eval("#liSales tbody tr", r => r.dataset.id), row = `#liSales tr[data-id="${id}"]`;
  await page.click(row + ' [data-ma="claim"]'); await page.waitForSelector("#liClaim");
  const code = (/[2-9A-Z]{4}-[2-9A-Z]{4}-[2-9A-Z]{4}/.exec(await page.textContent("#liClaim")) || [""])[0];
  ok(code.length === 14, label + " member: claim code shown once");
  await page.click(row + ' [data-ma="link"]'); await page.fill("#liMc", "2222-2222");
  t = await toastAfter(() => page.click('#liMf button[type="submit"]'));
  ok(/not valid/.test(t), label + " member: wrong member code refused");
  if (label === "demo") {
    await page.fill("#dmClaim", code); await page.click("#dmGo"); await page.waitForSelector(row + ' [data-ma="rights"]');
    ok(/1001/.test(await page.textContent(row + ' [data-ma="rights"]')), "demo member: the customer added the purchase, last 4 digits only");
    await page.click("#dmCode"); await page.waitForSelector("#dmShown");
    const mc = await page.textContent("#dmShown");
    await page.selectOption(".liLs", "L-A5857"); await page.fill(".liLq", "3"); await page.fill("#liMem", mc); await page.click('#liSale button[type="submit"]');
    await page.waitForFunction(o => document.querySelector("#liSales tbody tr").dataset.id !== o, id);
    await page.click('#liSales tbody tr:first-child [data-ma="rights"]'); await page.waitForSelector("#liRights");
    const rt = await page.textContent("#liRights");
    ok(/Ritual Points: 1\d\d waiting/.test(rt) && /001\/100/.test(rt), "demo member: points and Founders number " + rt);
    ok(!(await page.$('#liSales tbody tr:first-child [data-ma="link"]')), "demo member: a linked sale can't be linked again");
  }
  await page.click('#liLots tr[data-lot="EARLY-7"] [data-la="recall"]'); await page.fill("#liLr", "supplier notice");
  await page.click('#liLf button[type="submit"]'); await page.waitForSelector("#liTrace");
  ok((await page.textContent("#liTrace")).includes(id) && (await page.textContent("#liTrace")).includes("POS-77"), label + " recall: lists the sale and its receipt number");
  ok(/recalled/.test(await page.textContent('#liLots tr[data-lot="EARLY-7"]')) && /1 blocked/.test(await page.textContent('#liItems tr[data-sku="L-S0024"]')), label + " recall: lot blocked at once");
  ok(/recalled, can't be sold/.test(await page.textContent("#liLotAlerts")), label + " recall: alert at the top");
  ok((await page.$eval('#liLots [data-la="release"]', b => b.disabled)) === !/Role: owner/.test(await page.textContent("body")), label + " recall: undo follows the role");
}
// V8.9 Local Inventory: same flow in demo mode (browser engine) and server mode (localinv.py)
async function localFlow(page, label) {
  await nav(page, "local");
  await page.waitForSelector("#liItems");
  ok((await page.textContent("#view")).includes("Separation check passed"), label + " local: separation pill");
  ok(/Units on hand\s*25/.test(await page.textContent(".cards")), label + " local: 25 demo units");
  // receive 3 @ 14.50 -> average cost 17.20
  await page.click('#liItems tr[data-sku="L-A5857"] [data-act="receive"]');
  await page.fill("#aQty", "3"); await page.fill("#aCost", "14.50");
  await page.click('#aForm button[type="submit"]');
  let t = await toastText(page);
  ok(t.includes("L-A5857: 12 on hand"), label + " local: receive " + t);
  await page.waitForSelector('#liItems tr[data-sku="L-A5857"]:has-text("$17.20")');
  // hand-delivery card sale of 2 x L-A5857, 8 miles
  await page.selectOption("#liLines .liLs", "L-A5857");
  await page.fill("#liLines .liLq", "2");
  await page.selectOption("#liMethod", "hand");
  await page.fill("#liMiles", "8");
  await page.selectOption("#liPay", "card");
  await page.waitForFunction(() => /\$28\.33/.test(document.querySelector("#liQuote").textContent));
  ok((await page.textContent("#liQuote")).includes("in stock"), label + " local: quote shows stock ok");
  await page.click('#liSale button[type="submit"]');
  t = await toastText(page);
  ok(/LS-000001 saved and taken from stock\. Profit \$28\.33/.test(t), label + " local: sale " + t);
  await page.waitForSelector("#liSales tr[data-id=\"LS-000001\"]");
  ok(/\b10\b/.test(await page.textContent('#liItems tr[data-sku="L-A5857"] td:nth-child(5)')), label + " local: stock fell to 10");
  // take 5 testers out of L-A5861 -> 3 left -> low-stock alert
  await page.click('#liItems tr[data-sku="L-A5861"] [data-act="decrease"]');
  await page.fill("#aQty", "5"); await page.selectOption("#aReason", "tester");
  await page.click('#aForm button[type="submit"]');
  t = await toastText(page);
  ok(t.includes("L-A5861: 3 on hand"), label + " local: decrease " + t);
  await page.waitForSelector("#liLow");
  ok((await page.textContent("#liLow")).includes("L-A5861"), label + " local: low-stock alert");
  // a Selfnamed SKU cannot become local stock
  await page.fill("#liSku", "A5857"); await page.fill("#liName", "should fail"); await page.fill("#liUCost", "10"); await page.fill("#liPrice", "20");
  await page.click('#liNew button[type="submit"]');
  t = await toastText(page);
  ok(/Selfnamed SKU/.test(t), label + " local: Selfnamed SKU refused " + t);
  // report for today
  await page.click("#liRun");
  await page.waitForFunction(() => /Orders\s*1/.test((document.querySelector("#liRep") || {}).textContent || ""));
  ok((await page.textContent("#liRep")).includes("$28.33"), label + " local: day report profit");
  // history
  await page.click('#liItems tr[data-sku="L-A5857"] [data-act="history"]');
  await page.waitForSelector("#liAct table");
  const hist = await page.textContent("#liAct");
  ok(hist.includes("sale") && hist.includes("receive") && hist.includes("LS-000001"), label + " local: movement history");
  // V9.0: a double click sends one request; reservation, payment, handover and a partial refund with a reason
  await page.selectOption("#liLines .liLs", "L-S0024");
  await page.selectOption("#liState", "hold");
  await page.fill("#liTax", "2.64");
  await page.evaluate(() => { const f = document.querySelector("#liSale"); f.requestSubmit(); f.requestSubmit(); });
  t = await toastText(page);
  ok(/LS-000002 saved\. The units are held until/.test(t), label + " local: reserve " + t);
  await page.waitForSelector('#liSales tr[data-id="LS-000002"]');
  ok(!(await page.$('#liSales tr[data-id="LS-000003"]')), label + " local: double click made one sale");
  ok(/1 promised/.test(await page.textContent('#liItems tr[data-sku="L-S0024"]')), label + " local: unit shown as promised");
  await page.click('tr[data-id="LS-000002"] [data-sa="pay"]');
  await page.waitForSelector('tr[data-id="LS-000002"]:has-text("paid, waiting for handover")');
  await page.click('tr[data-id="LS-000002"] [data-sa="complete"]');
  await page.waitForSelector('tr[data-id="LS-000002"]:has-text("completed")');
  await page.click('tr[data-id="LS-000001"] [data-sa="refund"]');
  await page.fill("#liRf .liRq", "1"); await page.check("#liRf .liRs"); await page.fill("#liRr", "sealed, changed mind");
  await axe(page, label + " refund form");
  await page.click('#liRf button[type="submit"]');
  await page.waitForSelector('tr[data-id="LS-000001"]:has-text("partially_refunded")');
  await page.click("#liRun");
  await page.waitForFunction(() => /Refunds \(1\)/.test((document.querySelector("#liRep") || {}).textContent || ""));
  const rep = await page.textContent("#liRep");
  ok(rep.includes("All breakdowns agree") && /Collected2\.64/.test(rep), label + " local: report reconciles and shows tax");
  const [dl] = await Promise.all([page.waitForEvent("download"), page.click("#liCsv")]);
  const csv = fs.readFileSync(await dl.path(), "utf8");
  ok(/tax_net,2\.64/.test(csv) && /all,true/.test(csv) && /LS-000002/.test(csv), label + " local: CSV has tax entries and reconciliation");
  await lotsAndMembers(page, label);
  await axe(page, label + " local after flows");
}

async function demo(browser) {
  const ctx = await browser.newContext({ viewport: { width: 1366, height: 900 } });
  const page = await ctx.newPage();
  const errors = [];
  page.on("console", m => { if (m.type() === "error") errors.push(m.text()); });
  page.on("pageerror", e => errors.push(String(e)));
  page.on("dialog", d => { errors.push("dialog: " + d.message()); d.dismiss(); });
  await page.goto("file://" + PANEL);
  await page.waitForSelector("#nav button");
  ok((await page.$$("#nav button")).length === 11, "11 menu items (Local Inventory added)");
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
  await page.waitForSelector("#who:has-text('owner')");
  await localFlow(page, "demo");
  await page.screenshot({ path: path.join(OUT, "local-desktop.png"), fullPage: true });
  await page.selectOption("#roleSel", "operator");
  await page.waitForSelector("#who:has-text('operator')");
  await nav(page, "local");
  await page.waitForSelector("#liItems");
  ok(await page.isDisabled('#liItems tr[data-sku="L-A5857"] [data-act="correct"]'), "demo operator cannot correct counts");
  ok(!(await page.$('#liSales [data-sa="refund"]')) || await page.isDisabled('#liSales [data-sa="refund"]'), "demo operator cannot refund");
  ok(!(await page.isDisabled('#liItems tr[data-sku="L-A5857"] [data-act="receive"]')), "demo operator can receive");
  await page.selectOption("#roleSel", "viewer");
  await page.waitForSelector("#who:has-text('viewer')");
  await nav(page, "local");
  await page.waitForSelector("#liItems");
  ok(await page.isDisabled('#liItems tr[data-sku="L-A5857"] [data-act="receive"]') && await page.isDisabled('#liSale button[type="submit"]'), "demo viewer is read-only in Local Inventory");
  await page.selectOption("#roleSel", "owner");
  await page.waitForSelector("#who:has-text('owner')");
  await page.setViewportSize({ width: 390, height: 844 });
  await nav(page, "local");
  await page.waitForSelector("#liItems");
  const overL = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  ok(overL <= 1, "no horizontal page overflow on mobile (local): " + overL);
  await axe(page, "demo mobile local");
  await page.screenshot({ path: path.join(OUT, "local-mobile.png"), fullPage: true });
  await page.setViewportSize({ width: 1366, height: 900 });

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
  await page.screenshot({ path: path.join(OUT, "panel-mobile-profit.png") });
  await page.setViewportSize({ width: 1366, height: 900 });
  await nav(page, "profit");
  await page.screenshot({ path: path.join(OUT, "panel-desktop-profit.png"), fullPage: false });
  await nav(page, "founders");
  await page.screenshot({ path: path.join(OUT, "panel-desktop-founders.png") });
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

function totp(secret, step) {
  const bits = [...secret.replace(/=+$/, "")].map(c => "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567".indexOf(c).toString(2).padStart(5, "0")).join("");
  const key = Buffer.from(bits.match(/.{8}/g).map(b => parseInt(b, 2))), msg = Buffer.alloc(8); msg.writeBigUInt64BE(BigInt(step));
  const h = crypto.createHmac("sha1", key).update(msg).digest(), at = h[19] & 15;
  return String((h.readUInt32BE(at) & 0x7fffffff) % 1000000).padStart(6, "0");
}

async function server(browser) {
  const S = await startServer();
  const base = `http://127.0.0.1:${S.port}`;
  try {
    const post = (p, b, h) => fetch(base + p, { method: "POST", headers: Object.assign({ "Content-Type": "application/json", "X-Ardora-Ops": "1" }, h || {}), body: typeof b === "string" ? b : JSON.stringify(b) });
    // sign in over the API: key + (for the owner) authenticator code -> cookie + CSRF value
    let ownerSecret = null;
    const session = async role => {
      const cred = { staff_id: role + "-demo", key: S.tokens[role] };
      let r = await post("/api/session/login", cred), j = await r.json();
      if (j.status === "mfa_setup") { ownerSecret = j.secret; r = await post("/api/session/login", { ...cred, code: totp(j.secret, Math.floor(Date.now() / 30000)) }); j = await r.json(); }
      ok(j.status === "signed_in", role + " signs in over the API");
      const Cookie = r.headers.get("set-cookie").split(";")[0];
      const me = await (await fetch(base + "/api/whoami", { headers: { Cookie } })).json();
      return { Cookie, "Content-Type": "application/json", "X-Ardora-Ops": "1", "X-CSRF-Token": me.csrf };
    };
    const r0 = await fetch(base + "/api/products");
    ok(r0.status === 401, "no session -> 401");
    ok((r0.headers.get("x-robots-tag") || "").includes("noindex"), "noindex header");
    ok((r0.headers.get("content-security-policy") || "").includes("frame-ancestors 'none'"), "CSP header");

    // two people in two browser contexts; the owner enrols the second step in the page
    const ctxA = await browser.newContext(), ctxB = await browser.newContext();
    const A = await ctxA.newPage(), B = await ctxB.newPage();
    const errors = [];
    for (const pg of [A, B]) { pg.on("console", m => { if (m.type() === "error") errors.push(m.text()); }); pg.on("pageerror", e => errors.push(String(e.stack))); }
    for (const [pg, role] of [[A, "owner"], [B, "operator"]]) {
      await pg.goto(base + "/");
      await pg.waitForSelector("#login:not(.hide)");
      await axe(pg, "login " + role);
      await pg.fill("#staffIn", role + "-demo");
      await pg.fill("#tokenIn", role === "owner" ? "wrong-key-wrong-key" : S.tokens[role]);
      await pg.click("#loginForm button");
      if (role === "owner") {
        await pg.waitForFunction(() => /sign-in failed/.test(document.querySelector("#loginErr").textContent));
        await pg.fill("#tokenIn", S.tokens.owner);
        await pg.click("#loginForm button");
        await pg.waitForSelector("#mfaSecret");
        ownerSecret = await pg.textContent("#mfaSecret");
        await axe(pg, "second step setup");
        await pg.fill("#codeIn", totp(ownerSecret, Math.floor(Date.now() / 30000)));
        await pg.click("#loginForm button");
        await pg.waitForSelector("#recOk");
        ok((await pg.textContent("#recBox pre")).trim().split("\n").length === 8, "eight recovery codes shown once");
        await axe(pg, "recovery codes");
        await pg.click("#recOk");
      }
      await pg.waitForSelector("#nav button");
      ok(!(await pg.evaluate(() => document.cookie + JSON.stringify(sessionStorage) + JSON.stringify(localStorage))).includes("ses_"), role + ": page scripts can't read the session");
      await nav(pg, "catalog");
    }
    const hOwner = { Cookie: (await ctxA.cookies()).map(c => c.name + "=" + c.value)[0], "Content-Type": "application/json", "X-Ardora-Ops": "1" };
    hOwner["X-CSRF-Token"] = (await (await fetch(base + "/api/whoami", { headers: hOwner })).json()).csrf;
    const hOp = await session("operator"), hView = await session("viewer");
    const hdr = (who, extra) => Object.assign({}, who, extra || {});
    let r = await fetch(base + "/api/products/S0102", { method: "POST", headers: hdr(hView), body: JSON.stringify({ changes: { unit_cost: "1.00" }, expected_version: 1 }) });
    ok(r.status === 403, "viewer write -> 403");
    r = await fetch(base + "/api/products/S0102", { method: "POST", headers: hdr(hOwner, { "Content-Type": "text/plain" }), body: "{}" });
    ok(r.status === 415, "form-style post refused");
    r = await fetch(base + "/api/products/S0102", { method: "POST", headers: hdr(hOwner, { Origin: "https://evil.example" }), body: JSON.stringify({ changes: { unit_cost: "1.00" }, expected_version: 1 }) });
    ok(r.status === 403, "cross-origin post refused");
    r = await fetch(base + "/api/products/S0102", { method: "POST", headers: hdr(hOwner, { "X-CSRF-Token": "" }), body: "{}" });
    ok(r.status === 403 && (await r.json()).error === "bad_csrf_token", "missing CSRF value refused");
    r = await fetch(base + "/api/rules/jan-gift/activate", { method: "POST", headers: hdr(hOwner), body: "{}" });
    ok(r.status === 423, "activation 423 for owner");
    r = await fetch(base + "/api/products/S0102", { method: "POST", headers: hdr(hOwner), body: JSON.stringify({ changes: { source_sku: "X" }, expected_version: 1 }) });
    ok(r.status === 403 && (await r.json()).error === "immutable_source_sku", "source sku immutable via API");
    r = await fetch(base + "/api/products/S0102", { method: "POST", headers: hdr(hOwner), body: "not json" });
    ok(r.status === 400, "bad json 400");
    r = await fetch(base + "/api/nope", { headers: hdr(hOwner) });
    const nj = await r.json();
    ok(r.status === 404 && !JSON.stringify(nj).includes("Traceback"), "safe 404");
    r = await fetch(base + "/api/products", { method: "PUT", headers: hdr(hOwner) });
    ok(r.status === 405, "PUT 405");

    // both edit the same product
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
    await localFlow(A, "server");
    await nav(B, "local"); await B.waitForSelector("#liItems");
    ok(await B.isDisabled('#liItems tr[data-sku="L-A5857"] [data-act="correct"]'), "server operator cannot correct counts");
    r = await fetch(base + "/api/local/sales/LS-000001/refund", { method: "POST", headers: hdr(hOp), body: JSON.stringify({ expected_version: 1, restock: true, reason: "unopened", request_id: "js-refund-001" }) });
    ok(r.status === 403, "server operator refund -> 403");
    r = await fetch(base + "/api/local/items/L-A5857/adjust", { method: "POST", headers: hdr(hView), body: JSON.stringify({ kind: "receive", qty: 1, expected_version: 1, request_id: "js-receive-001" }) });
    ok(r.status === 403, "server viewer receive -> 403");
    r = await fetch(base + "/api/local/items", { method: "POST", headers: hdr(hOwner), body: JSON.stringify({ sku: "S0102", name: "x", unit_cost: "1", price: "2", request_id: "js-item-00001" }) });
    ok(r.status === 422 && (await r.json()).error === "selfnamed_sku_refused", "server Selfnamed SKU -> 422");
    r = await fetch(base + "/api/local/check", { headers: hdr(hView) });
    ok(r.status === 200 && (await r.json()).separate === true, "server separation check");
    r = await fetch(base + "/api/products", { headers: hdr(hOwner) });
    ok(!(await r.json()).some(p => /^L-/.test(p.sku)), "Selfnamed catalog has no local SKUs");
    // report + snapshot: no personal refs
    r = await fetch(base + "/api/snapshot", { headers: hdr(hOwner) });
    const snap = await r.text();
    ok(r.status === 200 && !snap.includes("CUST-DEMO") && !snap.includes("ORD-DEMO"), "snapshot without personal refs");
    r = await fetch(base + "/api/audit", { headers: hdr(hOwner) });
    const au = await r.json();
    ok(au.some(a => a.action === "product.update" && !a.allowed) && au.some(a => a.action === "rule.activate" && !a.allowed), "server audit has refusals");
    ok(errors.filter(e => !/40[13] |status of 40[1349]|409|423|422/.test(e)).length === 0, "no unexpected console errors (server): " + errors.filter(e => !/status of 4(0[1349]|2[23])/.test(e)).join(" | "));
    // V9.0 staff page: the owner signs the operator out; the open page returns to sign-in
    await nav(A, "security"); await A.waitForSelector("#secTable"); await axe(A, "server security");
    await A.screenshot({ path: path.join(OUT, "security-desktop.png"), fullPage: true });
    await A.click('tr[data-id="operator-demo"] [data-sec="end_sessions"]'); await A.click('tr[data-id="operator-demo"] [data-sec="end_sessions"]');
    await A.waitForFunction(() => /Done for operator-demo/.test(document.querySelector("#status").textContent)).catch(() => 0);
    const t = await toastText(A); ok(/Done for operator-demo/.test(t), "owner ends the operator's sessions: " + t);
    await B.click('#nav button[data-go="local"]');
    await B.waitForSelector("#login:not(.hide)");
    ok(/session ended/.test(await B.textContent("#loginErr")), "operator page asks for sign-in again");
    await A.click("#outBtn"); await A.waitForSelector("#login:not(.hide)");
    await A.reload(); await A.waitForSelector("#login:not(.hide)");
    ok(await A.isHidden("#app"), "signed out stays signed out after reload");
    ok(errors.filter(e => /Content Security Policy|pageerror|TypeError|ReferenceError/.test(e)).length === 0, "no CSP or script errors (server): " + errors.filter(e => /Content Security|TypeError|ReferenceError/.test(e)).join(" ; ").slice(0,600));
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
