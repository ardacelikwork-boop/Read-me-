/* Ardora Local Inventory core (V8.9, local simulation).
 *
 * Manages ONLY stock that Ardora bought and physically holds in Orange County. It is kept apart from Selfnamed:
 *   - every local SKU starts with "L-"; a Selfnamed catalog SKU (or any non "L-" SKU) is refused everywhere,
 *   - local items, movements and sales live in their own state (and their own SQLite tables on the server),
 *   - nothing here reads or writes the Selfnamed catalog stock, sends an order, or talks to Shopify.
 *
 * Same rules as localinv.py (server). fixtures/local_vectors.json is run through both and must give equal output.
 * Money: integer cents, rounding half away from zero. Dates: America/Los_Angeles calendar days.
 */
(function (root) {
  "use strict";
  var P = (typeof module !== "undefined" && module.exports) ? require("./profit.js") : root.ArdoraProfit;

  var SKU_RE = /^L-[A-Z0-9][A-Z0-9-]{1,19}$/;
  var REF_RE = /^[A-Z0-9]{3,12}$/;
  var METHODS = ["pickup", "hand", "uber"];
  var PAYMENTS = { cash: [0, 0], card: [2600, 10], link: [2900, 30] };   // milli-percent, fixed cents (Shopify Basic US 2026)
  var MILE_TENTH_MILLICENTS = 725;                                       // IRS 2026: 72.5 cents per mile
  var DECREASE_REASONS = ["damaged", "tester", "lost", "expired", "gift", "other"];
  var MAX_QTY = 10000, MAX_LINES = 20, DEFAULT_LOW = 3, DEFAULT_PACKAGING = "1.50";
  var TZ = "America/Los_Angeles";
  var CAN = { view: ["owner", "operator", "viewer"], local: ["owner", "operator"], local_owner: ["owner"] };

  function E(code, msg, status, fields) { var e = new Error(msg); e.code = code; e.status = status || 422; e.fields = fields || {}; return e; }
  function divRound(n, d) { var s = n < 0 ? -1 : 1, a = Math.abs(n); return s * Math.floor((2 * a + d) / (2 * d)); }
  function ofPct(c, milli) { return divRound(c * milli, 100000); }
  function fmt(c) { return c === null || c === undefined ? null : P.fmt(BigInt(c)); }
  function money(v, f, dflt) {
    if (v === undefined || v === null || v === "") { if (dflt === undefined) throw E("invalid_value", f + ": required", 422, mk(f, "required")); v = dflt; }
    try { return Number(P.money(v, f)); } catch (e) { throw E("invalid_value", e.message, 422, mk(f, e.message)); }
  }
  function mk(k, v) { var o = {}; o[k] = v; return o; }
  function qtyOf(v, f, min) {
    min = min === undefined ? 1 : min;
    if (typeof v === "string" && /^[0-9]+$/.test(v.trim())) v = Number(v.trim());
    if (typeof v !== "number" || !Number.isInteger(v) || v < min || v > MAX_QTY) throw E("invalid_value", f + ": whole number " + min + ".." + MAX_QTY, 422, mk(f, "whole number " + min + ".." + MAX_QTY));
    return v;
  }
  function text(v, f, max, required) {
    if (v === undefined || v === null) v = "";
    if (typeof v !== "string") throw E("invalid_value", f + ": text expected", 422, mk(f, "text expected"));
    v = v.trim();
    if (required && !v) throw E("invalid_value", f + ": required", 422, mk(f, "required"));
    if (v.length > max) throw E("invalid_value", f + ": at most " + max + " characters", 422, mk(f, "too long"));
    return v;
  }
  var EMAIL = /[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/g, PHONE = /\+?\d[\d\s().-]{7,}\d/g;
  function redact(s) { return s.replace(EMAIL, "[email]").replace(PHONE, "[phone]"); }
  function localDate(sec) {
    var p = new Intl.DateTimeFormat("en-CA", { timeZone: TZ, year: "numeric", month: "2-digit", day: "2-digit" }).formatToParts(new Date(sec * 1000));
    var o = {}; p.forEach(function (x) { o[x.type] = x.value; }); return o.year + "-" + o.month + "-" + o.day;
  }
  function bp(n, d) { return d > 0 ? fmt(divRound(n * 10000, d)) : null; }

  function fresh() { return { items: {}, order: [], movements: [], sales: [], seq: 0, mseq: 0 }; }

  /* opts: {now: fn -> unix seconds, actor: [id, role], selfnamed: [sku...], catalog: [[sku, name, kind, cost, price]], audit: fn} */
  function Core(state, opts) {
    var st = state, o = opts || {};
    var now = o.now || function () { return Math.floor(Date.now() / 1000); };
    var who = o.actor || ["owner-demo", "owner"];
    var selfnamed = (o.selfnamed || []).slice();
    var catalog = o.catalog || [];
    var audit = o.audit || function () {};

    function need(perm, action, target) { if (CAN[perm].indexOf(who[1]) < 0) { audit(action, target, false, { reason: "role" }); throw E("forbidden", "role " + who[1] + " can't do " + action, 403); } }
    function guard(action, target, fn) { try { return fn(); } catch (e) { if (e.status !== 403) audit(action, target, false, { reason: e.code, fields: e.fields }); throw e; } }
    function skuCheck(sku, f) {
      if (typeof sku !== "string") throw E("invalid_sku", "SKU required", 422, mk(f, "required"));
      sku = sku.trim().toUpperCase();
      if (selfnamed.indexOf(sku) >= 0) throw E("selfnamed_sku_refused", sku + " is a Selfnamed SKU; local stock uses its own L- SKUs", 422, mk(f, "Selfnamed SKU refused"));
      if (!SKU_RE.test(sku)) throw E("not_local_sku", "local SKUs look like L-A5857 (L- + 2-20 letters/digits)", 422, mk(f, "must start with L-"));
      return sku;
    }
    function item(sku) { var it = st.items[sku]; if (!it) throw E("not_found", "unknown local SKU " + sku, 404); return it; }
    function version(it, ev) { if (ev === undefined || ev === null || Number(ev) !== it.version) throw E("stale", "this item changed; reload", 409); }
    function move(sku, kind, qty, after, extra) {
      st.mseq += 1; var t = now();
      var m = { id: st.mseq, sku: sku, kind: kind, qty: qty, on_hand_after: after, unit_cost: extra.unit_cost === undefined ? null : extra.unit_cost,
        batch: extra.batch || null, reason: extra.reason || null, ref: extra.ref || null, actor: who[0], at: t, local_date: localDate(t) };
      st.movements.push(m); return m;
    }
    function itemView(it) {
      return { sku: it.sku, name: it.name, ref_sku: it.ref_sku, unit_cost: fmt(it.unit_cost), price: fmt(it.price), low_stock: it.low_stock,
        on_hand: it.on_hand, active: it.active, version: it.version, low: it.active && it.on_hand <= it.low_stock,
        stock_value_cost: fmt(it.on_hand * it.unit_cost), stock_value_retail: fmt(it.on_hand * it.price), unit_margin: fmt(it.price - it.unit_cost) };
    }
    function moveView(m) { var v = JSON.parse(JSON.stringify(m)); v.unit_cost = fmt(m.unit_cost); return v; }

    /* ---------------- items */
    function createItem(d) {
      d = d || {};
      return guard("local.item.create", d.sku, function () {
        need("local", "local.item.create", d.sku);
        var sku = skuCheck(d.sku, "sku");
        if (st.items[sku]) throw E("exists", sku + " already exists", 409, { sku: "exists" });
        var ref = d.ref_sku ? String(d.ref_sku).trim().toUpperCase() : null;
        if (ref !== null && (!REF_RE.test(ref) || (catalog.length && !catalog.some(function (r) { return r[0] === ref; })))) throw E("invalid_value", "ref_sku must be a catalog SKU", 422, { ref_sku: "unknown catalog SKU" });
        var it = { sku: sku, name: text(d.name, "name", 80, true), ref_sku: ref, unit_cost: money(d.unit_cost, "unit_cost"),
          price: money(d.price, "price"), low_stock: d.low_stock === undefined || d.low_stock === null || d.low_stock === "" ? DEFAULT_LOW : qtyOf(d.low_stock, "low_stock", 0),
          on_hand: 0, active: true, version: 1, created_at: now(), updated_at: now() };
        if (it.price <= 0) throw E("invalid_value", "price must be above 0", 422, { price: "above 0" });
        var q = d.initial_qty === undefined || d.initial_qty === null || d.initial_qty === "" ? 0 : qtyOf(d.initial_qty, "initial_qty", 0);
        var batch = text(d.batch, "batch", 40, false) || null;
        st.items[sku] = it; st.order.push(sku);
        if (q > 0) { it.on_hand = q; move(sku, "receive", q, q, { unit_cost: it.unit_cost, batch: batch, reason: "opening stock" }); }
        audit("local.item.create", sku, true, { initial_qty: q });
        return itemView(it);
      });
    }
    function updateItem(sku, changes, ev) {
      return guard("local.item.update", sku, function () {
        need("local", "local.item.update", sku);
        changes = changes || {};
        if ("unit_cost" in changes || "active" in changes) need("local_owner", "local.item.update", sku);
        var it = item(skuCheck(sku, "sku")); version(it, ev);
        var allowed = ["name", "price", "low_stock", "unit_cost", "active"], diff = [];
        Object.keys(changes).forEach(function (k) { if (allowed.indexOf(k) < 0) throw E("unknown_field", k, 422, mk(k, "unknown field")); });
        var nx = { name: it.name, price: it.price, low_stock: it.low_stock, unit_cost: it.unit_cost, active: it.active };
        if ("name" in changes) nx.name = text(changes.name, "name", 80, true);
        if ("price" in changes) { nx.price = money(changes.price, "price"); if (nx.price <= 0) throw E("invalid_value", "price must be above 0", 422, { price: "above 0" }); }
        if ("low_stock" in changes) nx.low_stock = qtyOf(changes.low_stock, "low_stock", 0);
        if ("unit_cost" in changes) nx.unit_cost = money(changes.unit_cost, "unit_cost");
        if ("active" in changes) { if (typeof changes.active !== "boolean") throw E("invalid_value", "active: true/false", 422, { active: "true/false" }); nx.active = changes.active; }
        Object.keys(nx).forEach(function (k) { if (nx[k] !== it[k]) diff.push(k); });
        if (!diff.length) throw E("no_change", "nothing changed", 422);
        Object.keys(nx).forEach(function (k) { it[k] = nx[k]; });
        it.version += 1; it.updated_at = now();
        audit("local.item.update", sku, true, { fields: diff });
        return itemView(it);
      });
    }
    function adjust(sku, b) {
      b = b || {};
      var kind = b.kind;
      return guard("local.stock." + kind, sku, function () {
        if (["receive", "decrease", "correct"].indexOf(kind) < 0) throw E("invalid_value", "kind: receive, decrease or correct", 422, { kind: "receive, decrease or correct" });
        need(kind === "correct" ? "local_owner" : "local", "local.stock." + kind, sku);
        var it = item(skuCheck(sku, "sku")); version(it, b.expected_version);
        var batch = text(b.batch, "batch", 40, false) || null, m;
        if (kind === "receive") {
          var q = qtyOf(b.qty, "qty");
          var cost = b.unit_cost === undefined || b.unit_cost === null || b.unit_cost === "" ? null : money(b.unit_cost, "unit_cost");
          if (cost !== null) it.unit_cost = divRound(it.on_hand * it.unit_cost + q * cost, it.on_hand + q);
          it.on_hand += q;
          m = move(it.sku, "receive", q, it.on_hand, { unit_cost: cost, batch: batch, reason: redact(text(b.reason, "reason", 120, false)) || null });
        } else if (kind === "decrease") {
          var q2 = qtyOf(b.qty, "qty");
          if (DECREASE_REASONS.indexOf(b.reason) < 0) throw E("invalid_value", "reason: " + DECREASE_REASONS.join(", "), 422, { reason: DECREASE_REASONS.join(", ") });
          if (q2 > it.on_hand) throw E("insufficient_stock", "only " + it.on_hand + " on hand", 409, { qty: "only " + it.on_hand + " on hand" });
          it.on_hand -= q2;
          var note = redact(text(b.note, "note", 120, false));
          m = move(it.sku, "decrease", -q2, it.on_hand, { batch: batch, reason: b.reason + (note ? ": " + note : "") });
        } else {
          var counted = qtyOf(b.counted, "counted", 0);
          var why = redact(text(b.reason, "reason", 120, true));
          if (counted === it.on_hand) throw E("no_change", "count equals stock", 422);
          var delta = counted - it.on_hand; it.on_hand = counted;
          m = move(it.sku, "correct", delta, counted, { batch: batch, reason: why });
        }
        it.version += 1; it.updated_at = now();
        audit("local.stock." + kind, it.sku, true, { qty: m.qty, on_hand: it.on_hand });
        return { item: itemView(it), movement: moveView(m) };
      });
    }

    /* ---------------- sales */
    function parseSale(b) {
      b = b || {};
      var lines = b.lines;
      if (!Array.isArray(lines) || !lines.length || lines.length > MAX_LINES) throw E("invalid_value", "1.." + MAX_LINES + " lines", 422, { lines: "1.." + MAX_LINES + " lines" });
      var seen = {}, out = [], subtotal = 0;
      lines.forEach(function (ln, i) {
        ln = ln || {};
        var f = "lines." + i, sku = skuCheck(ln.sku, f + ".sku");
        if (seen[sku]) throw E("invalid_value", "duplicate line " + sku, 422, mk(f + ".sku", "duplicate"));
        seen[sku] = 1;
        var it = item(sku);
        if (!it.active) throw E("inactive", sku + " is inactive", 422, mk(f + ".sku", "inactive"));
        var q = qtyOf(ln.qty, f + ".qty");
        var price = ln.unit_price === undefined || ln.unit_price === null || ln.unit_price === "" ? it.price : money(ln.unit_price, f + ".unit_price");
        out.push({ sku: sku, name: it.name, qty: q, unit_price: price, unit_cost: null }); subtotal += q * price;
      });
      var discount = money(b.discount, "discount", "0");
      if (discount > subtotal) throw E("invalid_value", "discount is larger than the items", 422, { discount: "larger than items" });
      var d = b.delivery || {}, method = d.method;
      if (METHODS.indexOf(method) < 0) throw E("invalid_value", "delivery.method: pickup, hand or uber", 422, { "delivery.method": "pickup, hand or uber" });
      var fee = money(d.fee, "delivery.fee", "0"), cost = 0, miles = null;
      if (method === "pickup") {
        if (d.cost !== undefined && d.cost !== null && d.cost !== "" && money(d.cost, "delivery.cost") !== 0) throw E("invalid_value", "pickup has no delivery cost", 422, { "delivery.cost": "pickup has no cost" });
      } else if (method === "hand") {
        if (d.cost !== undefined && d.cost !== null && d.cost !== "") cost = money(d.cost, "delivery.cost");
        else if (d.miles !== undefined && d.miles !== null && d.miles !== "") {
          var mt;
          try { mt = Number(P.pct(d.miles, "delivery.miles", 500)) / 100; } catch (e) { throw E("invalid_value", "delivery.miles: 0-500, one decimal", 422, { "delivery.miles": "0-500" }); }
          if (!Number.isInteger(mt)) throw E("invalid_value", "delivery.miles: one decimal at most", 422, { "delivery.miles": "one decimal" });
          miles = mt; cost = divRound(mt * MILE_TENTH_MILLICENTS, 100);
        } else throw E("invalid_value", "hand delivery needs miles or a cost", 422, { "delivery.miles": "miles or cost required" });
      } else {
        cost = money(d.cost, "delivery.cost");
      }
      var pay = b.payment;
      if (!PAYMENTS[pay]) throw E("invalid_value", "payment: cash, card or link", 422, { payment: "cash, card or link" });
      var ref = b.ref === undefined || b.ref === null || b.ref === "" ? null : text(b.ref, "ref", 40, true);
      if (ref !== null && !/^[A-Za-z0-9._-]{1,40}$/.test(ref)) throw E("invalid_value", "ref: letters, digits, . _ -", 422, { ref: "letters, digits, . _ -" });
      return { ref: ref, lines: out, subtotal: subtotal, discount: discount, items_net: subtotal - discount,
        delivery: { method: method, fee: fee, cost: cost, miles_tenths: miles }, payment: { method: pay, fee: null },
        packaging: money(b.packaging, "packaging", DEFAULT_PACKAGING), tax: money(b.tax, "tax", "0"),
        note: redact(text(b.note, "note", 200, false)) || null };
    }
    function payFee(s) {
      var r = PAYMENTS[s.payment.method], total = s.items_net + s.delivery.fee + s.tax;
      return total > 0 && (r[0] || r[1]) ? ofPct(total, r[0]) + r[1] : 0;
    }
    function profitOf(s) {
      var cogs = s.lines.reduce(function (a, l) { return a + l.qty * l.unit_cost; }, 0);
      return { cogs: cogs, profit: s.items_net + s.delivery.fee - cogs - s.payment.fee - s.packaging - s.delivery.cost };
    }
    function saleView(s) {
      var v = { id: s.id, ref: s.ref, status: s.status, version: s.version, lines: s.lines.map(function (l) {
        return { sku: l.sku, name: l.name, qty: l.qty, unit_price: fmt(l.unit_price), unit_cost: fmt(l.unit_cost), line_total: fmt(l.qty * l.unit_price) }; }),
        subtotal: fmt(s.subtotal), discount: fmt(s.discount), items_net: fmt(s.items_net),
        delivery: { method: s.delivery.method, fee: fmt(s.delivery.fee), cost: fmt(s.delivery.cost), miles: s.delivery.miles_tenths === null ? null : (s.delivery.miles_tenths / 10).toFixed(1) },
        payment: { method: s.payment.method, fee: fmt(s.payment.fee) }, packaging: fmt(s.packaging), tax: fmt(s.tax),
        cogs: null, profit: null, note: s.note, created_at: s.created_at, completed_at: s.completed_at, local_date: s.local_date,
        refunded_at: s.refunded_at, refund_local_date: s.refund_local_date, restocked: s.restocked };
      if (s.status === "completed" || s.status === "refunded") { var p = profitOf(s); v.cogs = fmt(p.cogs); v.profit = fmt(p.profit); }
      return v;
    }
    function sale(id) { var s = st.sales.filter(function (x) { return x.id === id; })[0]; if (!s) throw E("not_found", "unknown sale " + id, 404); return s; }
    function doComplete(s) {
      var short = {};
      s.lines.forEach(function (l, i) { var it = item(l.sku); if (!it.active) short["lines." + i + ".sku"] = "inactive"; else if (it.on_hand < l.qty) short["lines." + i + ".qty"] = "only " + it.on_hand + " of " + l.sku + " on hand"; });
      if (Object.keys(short).length) throw E("insufficient_stock", "not enough stock: " + Object.keys(short).map(function (k) { return short[k]; }).join("; "), 409, short);
      s.lines.forEach(function (l) { var it = item(l.sku); l.unit_cost = it.unit_cost; it.on_hand -= l.qty; it.version += 1; it.updated_at = now(); move(l.sku, "sale", -l.qty, it.on_hand, { ref: s.id }); });
      s.payment.fee = payFee(s); s.status = "completed"; s.completed_at = now(); s.local_date = localDate(s.completed_at);
    }
    function createSale(b) {
      return guard("local.sale.create", null, function () {
        need("local", "local.sale.create", null);
        var s = parseSale(b);
        if (s.ref !== null && st.sales.some(function (x) { return x.ref === s.ref; })) throw E("duplicate_ref", "a sale with this ref exists", 409, { ref: "exists" });
        s.id = "LS-" + ("00000" + (st.seq + 1)).slice(-6); s.status = "open"; s.version = 1; s.created_at = now();
        s.completed_at = null; s.local_date = null; s.refunded_at = null; s.refund_local_date = null; s.restocked = null;
        if (b && b.complete === true) doComplete(s);   // throws before the sale is stored if stock is short
        st.seq += 1; st.sales.push(s);
        audit("local.sale.create", s.id, true, { status: s.status, method: s.delivery.method });
        return saleView(s);
      });
    }
    function saleAction(id, act, b) {
      b = b || {};
      return guard("local.sale." + act, id, function () {
        need(act === "refund" ? "local_owner" : "local", "local.sale." + act, id);
        var s = sale(id);
        if (b.expected_version === undefined || Number(b.expected_version) !== s.version) throw E("stale", "this sale changed; reload", 409);
        if (act === "complete") { if (s.status !== "open") throw E("invalid_state", "sale is " + s.status, 422); doComplete(s); }
        else if (act === "cancel") { if (s.status !== "open") throw E("invalid_state", "only open sales can be cancelled", 422); s.status = "cancelled"; }
        else if (act === "refund") {
          if (s.status !== "completed") throw E("invalid_state", "only completed sales can be refunded", 422);
          if (typeof b.restock !== "boolean") throw E("invalid_value", "restock: true (unopened, back to stock) or false (written off)", 422, { restock: "true/false" });
          text(b.reason, "reason", 120, true);
          if (b.restock) s.lines.forEach(function (l) { var it = item(l.sku); it.on_hand += l.qty; it.version += 1; it.updated_at = now(); move(l.sku, "return", l.qty, it.on_hand, { ref: s.id, reason: "refund, restocked" }); });
          s.status = "refunded"; s.refunded_at = now(); s.refund_local_date = localDate(s.refunded_at); s.restocked = b.restock;
        } else throw E("not_found", "unknown action", 404);
        s.version += 1;
        audit("local.sale." + act, s.id, true, { status: s.status });
        return saleView(s);
      });
    }
    function quote(b) {
      var s = parseSale(b);
      s.lines.forEach(function (l) { l.unit_cost = item(l.sku).unit_cost; });
      s.payment.fee = payFee(s); s.status = "completed"; s.id = null; s.version = 1;
      s.created_at = null; s.completed_at = null; s.local_date = null; s.refunded_at = null; s.refund_local_date = null; s.restocked = null;
      var v = saleView(s); v.status = "quote";
      v.stock_ok = s.lines.every(function (l) { return item(l.sku).on_hand >= l.qty; });
      return v;
    }

    /* ---------------- reports */
    function inPeriod(dateStr, period, key) { return !!dateStr && (period === "day" ? dateStr === key : dateStr.slice(0, 7) === key); }
    function validKey(key) { // real calendar date or month, years 2000-2099 (same rule as localinv.py)
      var y = +key.slice(0, 4), m = +key.slice(5, 7);
      if (!(y >= 2000 && y <= 2099 && m >= 1 && m <= 12)) return false;
      if (key.length === 7) return true;
      var days = [31, y % 4 === 0 ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1], d = +key.slice(8, 10);
      return d >= 1 && d <= days;
    }
    function report(period, key) {
      if (period !== "day" && period !== "month") throw E("invalid_value", "period: day or month", 422, { period: "day or month" });
      if (period === "day" ? !/^\d{4}-\d{2}-\d{2}$/.test(key || "") : !/^\d{4}-\d{2}$/.test(key || "") || !validKey(key)) throw E("invalid_value", "date: YYYY-MM-DD or YYYY-MM", 422, { date: "format" });
      var t = { orders: 0, units: 0, subtotal: 0, discounts: 0, items_net: 0, delivery_fees: 0, cogs: 0, payment_fees: 0, packaging: 0, delivery_costs: 0, profit: 0 };
      var byM = {}, bySku = {}, days = {};
      METHODS.forEach(function (m) { byM[m] = { orders: 0, revenue: 0, delivery_costs: 0, profit: 0 }; });
      st.sales.forEach(function (s) {
        if ((s.status === "completed" || s.status === "refunded") && inPeriod(s.local_date, period, key)) {
          var p = profitOf(s), rev = s.items_net + s.delivery.fee;
          t.orders += 1; t.subtotal += s.subtotal; t.discounts += s.discount; t.items_net += s.items_net; t.delivery_fees += s.delivery.fee;
          t.cogs += p.cogs; t.payment_fees += s.payment.fee; t.packaging += s.packaging; t.delivery_costs += s.delivery.cost; t.profit += p.profit;
          s.lines.forEach(function (l) { t.units += l.qty; var b = bySku[l.sku] || (bySku[l.sku] = { units: 0, revenue: 0 }); b.units += l.qty; b.revenue += l.qty * l.unit_price; });
          var bm = byM[s.delivery.method]; bm.orders += 1; bm.revenue += rev; bm.delivery_costs += s.delivery.cost; bm.profit += p.profit;
          var dd = days[s.local_date] || (days[s.local_date] = { orders: 0, revenue: 0, profit: 0, refunds: 0 }); dd.orders += 1; dd.revenue += rev; dd.profit += p.profit;
        }
      });
      var rf = { count: 0, revenue: 0, cogs_reversed: 0, profit_effect: 0 };
      st.sales.forEach(function (s) {
        if (s.status === "refunded" && inPeriod(s.refund_local_date, period, key)) {
          var p = profitOf(s), rev = s.items_net + s.delivery.fee, back = s.restocked ? p.cogs : 0;
          rf.count += 1; rf.revenue += rev; rf.cogs_reversed += back; rf.profit_effect += back - rev;
          var dd = days[s.refund_local_date] || (days[s.refund_local_date] = { orders: 0, revenue: 0, profit: 0, refunds: 0 }); dd.refunds += 1; dd.profit += back - rev;
        }
      });
      var end = period === "day" ? key : key + "-99", units = {};
      st.movements.forEach(function (m) { if (m.local_date <= end) units[m.sku] = (units[m.sku] || 0) + m.qty; });
      var stock = st.order.map(function (sku) { var it = st.items[sku], u = units[sku] || 0; return { sku: sku, units: u, value_cost: fmt(u * it.unit_cost), value_retail: fmt(u * it.price) }; });
      var vc = st.order.reduce(function (a, sku) { return a + (units[sku] || 0) * st.items[sku].unit_cost; }, 0);
      var vr = st.order.reduce(function (a, sku) { return a + (units[sku] || 0) * st.items[sku].price; }, 0);
      var revenue = t.items_net + t.delivery_fees, net = t.profit + rf.profit_effect;
      var out = { period: period, key: key, timezone: TZ, orders: t.orders, units: t.units };
      ["subtotal", "discounts", "items_net", "delivery_fees", "cogs", "payment_fees", "packaging", "delivery_costs"].forEach(function (k) { out[k] = fmt(t[k]); });
      out.revenue = fmt(revenue); out.gross_profit = fmt(t.profit);
      out.refunds = { count: rf.count, revenue: fmt(rf.revenue), cogs_reversed: fmt(rf.cogs_reversed), profit_effect: fmt(rf.profit_effect) };
      out.net_revenue = fmt(revenue - rf.revenue); out.net_profit = fmt(net); out.margin_pct = bp(net, revenue - rf.revenue);
      out.avg_order = t.orders ? fmt(divRound(revenue, t.orders)) : null;
      out.by_method = METHODS.map(function (m) { var b = byM[m]; return { method: m, orders: b.orders, revenue: fmt(b.revenue), delivery_costs: fmt(b.delivery_costs), profit: fmt(b.profit) }; });
      out.by_sku = Object.keys(bySku).sort().map(function (k) { return { sku: k, units: bySku[k].units, revenue: fmt(bySku[k].revenue) }; });
      out.days = Object.keys(days).sort().map(function (k) { var d = days[k]; return { date: k, orders: d.orders, revenue: fmt(d.revenue), profit: fmt(d.profit), refunds: d.refunds }; });
      out.stock_end = { units: stock.reduce(function (a, x) { return a + x.units; }, 0), value_cost: fmt(vc), value_retail: fmt(vr), items: stock,
        note: "units at the end of the period from the movement history, valued at the current average cost and price" };
      return out;
    }
    function summary() {
      var items = st.order.map(function (s) { return itemView(st.items[s]); });
      var today = localDate(now());
      var d = report("day", today), m = report("month", today.slice(0, 7));
      return { items: items, totals: { skus: items.length, units: items.reduce(function (a, x) { return a + x.on_hand; }, 0),
        value_cost: fmt(st.order.reduce(function (a, s) { return a + st.items[s].on_hand * st.items[s].unit_cost; }, 0)),
        value_retail: fmt(st.order.reduce(function (a, s) { return a + st.items[s].on_hand * st.items[s].price; }, 0)) },
        low_stock: items.filter(function (x) { return x.low; }).map(function (x) { return { sku: x.sku, on_hand: x.on_hand, low_stock: x.low_stock }; }),
        open_sales: st.sales.filter(function (s) { return s.status === "open"; }).length,
        today: { date: today, orders: d.orders, revenue: d.net_revenue, profit: d.net_profit },
        month: { key: today.slice(0, 7), orders: m.orders, revenue: m.net_revenue, profit: m.net_profit } };
    }
    function check() {
      var skus = st.order.slice();
      var bad = skus.filter(function (s) { return !SKU_RE.test(s); });
      var overlap = skus.filter(function (s) { return selfnamed.indexOf(s) >= 0; });
      var lineBad = []; st.sales.forEach(function (s) { s.lines.forEach(function (l) { if (!SKU_RE.test(l.sku) || selfnamed.indexOf(l.sku) >= 0) lineBad.push(s.id + ":" + l.sku); }); });
      return { separate: !bad.length && !overlap.length && !lineBad.length, local_skus: skus.length, non_prefixed: bad, overlap_with_selfnamed: overlap,
        sale_lines_not_local: lineBad, selfnamed_skus_known: selfnamed.length,
        rules: ["Local SKUs start with L-; Selfnamed SKUs are refused.", "Local stock has its own tables; Selfnamed catalog stock is never read or written here.",
          "Nothing here creates a Shopify or Selfnamed order."] };
    }
    function items() { return st.order.map(function (s) { return itemView(st.items[s]); }); }
    function movements(sku, limit) {
      var l = Math.max(1, Math.min(Number(limit) || 200, 1000));
      var rows = st.movements.filter(function (m) { return !sku || m.sku === sku; });
      return rows.slice(-l).reverse().map(moveView);
    }
    function sales(status, limit) {
      var l = Math.max(1, Math.min(Number(limit) || 100, 1000));
      var rows = st.sales.filter(function (s) { return !status || s.status === status; });
      return rows.slice(-l).reverse().map(saleView);
    }
    return { createItem: createItem, updateItem: updateItem, adjust: adjust, createSale: createSale, saleAction: saleAction, quote: quote,
      report: report, summary: summary, check: check, items: items, movements: movements, sales: sales };
  }

  /* Router shared by the browser demo: same paths and bodies as admin_server.py */
  function handle(core, method, path, q, b) {
    var m;
    if (method === "GET") {
      if (path === "/api/local/summary") return core.summary();
      if (path === "/api/local/items") return core.items();
      if (path === "/api/local/movements") return core.movements(q.sku || null, q.limit);
      if (path === "/api/local/sales") return core.sales(q.status || null, q.limit);
      if (path === "/api/local/report") return core.report(q.period, q.date);
      if (path === "/api/local/check") return core.check();
      throw E("not_found", "unknown endpoint", 404);
    }
    if (path === "/api/local/items") return core.createItem(b);
    if (path === "/api/local/quote") return core.quote(b);
    if (path === "/api/local/sales") return core.createSale(b);
    if ((m = /^\/api\/local\/items\/([A-Z0-9-]{3,22})\/adjust$/.exec(path))) return core.adjust(m[1], b);
    if ((m = /^\/api\/local\/items\/([A-Z0-9-]{3,22})$/.exec(path))) return core.updateItem(m[1], b.changes, b.expected_version);
    if ((m = /^\/api\/local\/sales\/(LS-\d{6})\/(complete|cancel|refund)$/.exec(path))) return core.saleAction(m[1], m[2], b);
    throw E("not_found", "unknown endpoint", 404);
  }

  var DEMO_ITEMS = [
    ["L-A5857", "A5857", "Vitamin C Serum (local stock)", "18.10", "36.00", 9],
    ["L-A5861", "A5861", "Double Hydration Boost Gel + HA (local stock)", "15.60", "32.00", 8],
    ["L-S0024", "S0024", "Peptide Ageless AM/PM Cream (local stock)", "16.10", "34.00", 8]
  ];
  function seedDemo(core) {
    return DEMO_ITEMS.map(function (d) { return core.createItem({ sku: d[0], ref_sku: d[1], name: d[2], unit_cost: d[3], price: d[4], low_stock: 3, initial_qty: d[5], batch: "DEMO-BATCH-1" }); });
  }

  var api = { Core: Core, fresh: fresh, seedDemo: seedDemo, DEMO_ITEMS: DEMO_ITEMS, handle: handle, localDate: localDate, SKU_RE: SKU_RE, METHODS: METHODS, PAYMENTS: PAYMENTS,
    DECREASE_REASONS: DECREASE_REASONS, DEFAULT_PACKAGING: DEFAULT_PACKAGING, CAN: CAN };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.ArdoraLocal = api;
})(typeof self !== "undefined" ? self : this);
