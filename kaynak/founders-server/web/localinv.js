/* Ardora Local Inventory core (V9.1, local simulation).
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
  var DECREASE_REASONS = ["damaged", "tester", "lost", "expired", "recalled", "gift", "other"];
  var CHOSEN_REASONS = ["tester", "gift", "other"];                      // a free choice, so never out of units promised to a customer
  var MAX_QTY = 10000, MAX_LINES = 20, DEFAULT_LOW = 3, DEFAULT_PACKAGING = "1.50", DEFAULT_HOLD = 48, MAX_HOLD = 168;
  var REQUEST_RE = /^[A-Za-z0-9._:-]{8,80}$/;
  var SOLD = ["completed", "partially_refunded", "refunded"];
  var LEDGER = { receive: "received", sale: "sold", "return": "returned", decrease: "written_off", correct: "corrected", revalue: "revalued", price: "revalued" };
  var EXPIRY_WARN_DAYS = 60, STOCK_BUDGET = "500.00", NO_LOT = "", LINK_DAYS = 30;
  var LINKABLE = ["open", "reserved", "completed", "partially_refunded"];
  var PROFIT_NOTE = "Order contribution: sales minus product cost, payment fees, packaging and delivery. Fixed costs, marketing, labour, rewards and stock written off are not in it.";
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
  function validKey(key) { // real calendar date or month, years 2000-2099 (same rule as localinv.py)
    var y = +key.slice(0, 4), m = +key.slice(5, 7);
    if (!(y >= 2000 && y <= 2099 && m >= 1 && m <= 12)) return false;
    if (key.length === 7) return true;
    var d = +key.slice(8, 10);
    return d >= 1 && d <= monthDays(y, m);
  }
  function monthDays(y, m) { return [31, y % 4 === 0 ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1]; }
  /* YYYY-MM-DD, or YYYY-MM as printed on most cosmetics (good until the last day of that month). */
  function parseExpiry(v) {
    if (blank(v)) return null;
    if (typeof v !== "string" || !/^\d{4}-\d{2}(-\d{2})?$/.test(v.trim()) || !validKey(v.trim())) throw E("invalid_value", "expiry: YYYY-MM or YYYY-MM-DD", 422, { expiry: "YYYY-MM or YYYY-MM-DD" });
    v = v.trim();
    return v.length === 7 ? v + "-" + monthDays(+v.slice(0, 4), +v.slice(5, 7)) : v;
  }
  function bp(n, d) { return d > 0 ? fmt(divRound(n * 10000, d)) : null; }

  function fresh() { return { items: {}, order: [], movements: [], sales: [], requests: {}, mseq: 0, lots: [], budget: STOCK_BUDGET }; }

  /* Net revenue per line: the order discount is spread by line value with cumulative rounding, so lines always add up. */
  function shareDiscount(s) {
    var cum = 0, given = 0;
    s.lines.forEach(function (l) { var gross = l.qty * l.unit_price; cum += gross; var upto = s.subtotal ? divRound(s.discount * cum, s.subtotal) : 0; l.net = gross - (upto - given); given = upto; });
  }
  function part(total, done, take, qty) { return divRound(total * (done + take), qty) - divRound(total * done, qty); }
  /* Cost that leaves stock with q units; the last unit takes whatever value is left. */
  function outValue(it, q) { return q === it.on_hand ? it.value : divRound(it.value * q, it.on_hand); }
  function sum(rows, f) { return rows.reduce(function (a, x) { return a + (typeof f === "string" ? x[f] : f(x)); }, 0); }
  function vals(o) { return Object.keys(o).map(function (k) { return o[k]; }); }
  function tally(names) { var o = {}; names.split(" ").forEach(function (n) { o[n] = 0; }); return o; }
  function add(t, kw) { Object.keys(kw).forEach(function (k) { t[k] += kw[k]; }); }
  function view(t, counts, extra) { var o = {}; Object.keys(t).forEach(function (k) { o[k] = counts.indexOf(k) >= 0 ? t[k] : fmt(t[k]); }); Object.keys(extra || {}).forEach(function (k) { o[k] = extra[k]; }); return o; }
  function canon(v) { return JSON.stringify(v, function (k, x) { return x && typeof x === "object" && !Array.isArray(x) ? Object.keys(x).sort().reduce(function (o, kk) { o[kk] = x[kk]; return o; }, {}) : x; }); }
  function blank(v) { return v === undefined || v === null || v === ""; }
  function copy(v) { return JSON.parse(JSON.stringify(v)); }

  /* opts: {now: fn -> unix seconds, actor: [id, role], selfnamed: [sku...], catalog: [[sku, name, kind, cost, price]], audit: fn} */
  function Core(state, opts) {
    var st = state, o = opts || {};
    var now = o.now || function () { return Math.floor(Date.now() / 1000); };
    var who = o.actor || ["owner-demo", "owner"];
    var selfnamed = (o.selfnamed || []).slice();
    var catalog = o.catalog || [];
    var audit = o.audit || function () {};

    function need(perm, action, target) { if (CAN[perm].indexOf(who[1]) < 0) { audit(action, target, false, { reason: "role" }); throw E("forbidden", "role " + who[1] + " can't do " + action, 403); } }
    /* Every write: same request_id + same content returns the stored answer; other content is refused; an error changes nothing. */
    function write(action, target, rid, payload, fn) {
      var before = null;
      try {
        if (typeof rid !== "string" || !REQUEST_RE.test(rid)) throw E("request_id_required", "every change needs a request_id (8-80 letters, digits, . _ : -)", 422, { request_id: "required" });
        var print = canon([action, target === undefined ? null : target, who[0], payload]), old = st.requests[rid];
        if (old) {
          if (old.print !== print) throw E("request_id_reused", "this request_id was already used for a different change", 409, { request_id: "already used" });
          audit(action, target, true, { replayed: true });
          return copy(old.out);
        }
        before = JSON.stringify([st.items, st.order, st.movements, st.sales, st.mseq, st.lots, st.budget]);
        var out = fn();
        st.requests[rid] = { print: print, out: copy(out) };
        return out;
      } catch (e) {
        if (before) { var b = JSON.parse(before); st.items = b[0]; st.order = b[1]; st.movements = b[2]; st.sales = b[3]; st.mseq = b[4]; st.lots = b[5]; st.budget = b[6]; }
        if (e.status !== 403) audit(action, target, false, { reason: e.code, fields: e.fields });
        throw e;
      }
    }
    function split(b) { var x = {}; b = b && typeof b === "object" ? b : {}; Object.keys(b).forEach(function (k) { if (k !== "request_id") x[k] = b[k]; }); return [x, b.request_id]; }
    function skuCheck(sku, f) {
      if (typeof sku !== "string") throw E("invalid_sku", "SKU required", 422, mk(f, "required"));
      sku = sku.trim().toUpperCase();
      if (selfnamed.indexOf(sku) >= 0) throw E("selfnamed_sku_refused", sku + " is a Selfnamed SKU; local stock uses its own L- SKUs", 422, mk(f, "Selfnamed SKU refused"));
      if (!SKU_RE.test(sku)) throw E("not_local_sku", "local SKUs look like L-A5857 (L- + 2-20 letters/digits)", 422, mk(f, "must start with L-"));
      return sku;
    }
    function item(sku) { var it = st.items[sku]; if (!it) throw E("not_found", "unknown local SKU " + sku, 404); return it; }
    function version(it, ev) { if (ev === undefined || ev === null || Number(ev) !== it.version) throw E("stale", "this item changed; reload", 409); }
    function saleVersion(s, ev) { if (blank(ev) || String(ev) !== String(s.version)) throw E("stale", "this sale changed; reload", 409); }
    /* ---------------- lots */
    function today() { return localDate(now()); }
    function lotsOf(sku) { // expires first at the top, unknown expiry last, then in the order they arrived
      return st.lots.map(function (x, i) { return [x, i]; }).filter(function (p) { return p[0].sku === sku; }).sort(function (a, b) {
        var x = a[0].expiry, y = b[0].expiry;
        return x === y ? a[1] - b[1] : x === null ? 1 : y === null ? -1 : x < y ? -1 : 1;
      }).map(function (p) { return p[0]; });
    }
    function sellable(x) { return x.status === "ok" && (x.expiry === null || x.expiry >= today()); }
    function good(sku) { return sum(lotsOf(sku).filter(sellable), "qty"); }
    function findLot(sku, lot) { return st.lots.filter(function (x) { return x.sku === sku && x.lot === lot; })[0]; }
    function put(sku, lot, qty) {
      var x = findLot(sku, lot);
      if (x) x.qty += qty; else st.lots.push({ sku: sku, lot: lot, expiry: null, status: "ok", qty: qty, received_at: now(), recalled_at: null, recall_reason: null });
      return [{ lot: lot, qty: qty }];
    }
    function take(lots, qty) {
      var out = [];
      lots.forEach(function (x) { var n = Math.min(qty, x.qty); if (n) { x.qty -= n; qty -= n; out.push({ lot: x.lot, qty: n }); } });
      if (qty) throw new Error("lots do not cover the stock");
      return out;
    }
    function receiveLot(sku, lot, expiry, qty) {
      if (expiry !== null) {
        if (lot === NO_LOT) throw E("invalid_value", "an expiry date needs its lot number", 422, { batch: "required with an expiry date" });
        if (expiry < today()) throw E("expired_lot", "this lot has already expired", 422, { expiry: "in the past" });
      }
      var old = findLot(sku, lot);
      if (old && old.status === "recalled") throw E("lot_recalled", "this lot is recalled", 409, { batch: "recalled" });
      if (old && expiry !== null && old.expiry !== null && old.expiry !== expiry) throw E("lot_mismatch", "lot " + lot + " is recorded with expiry " + old.expiry, 409, { expiry: "differs" });
      var got = put(sku, lot, qty);
      if (expiry !== null) findLot(sku, lot).expiry = expiry;
      return got;
    }
    function lotView(x) {
      var left = x.expiry === null ? null : Math.round((Date.parse(x.expiry) - Date.parse(today())) / 86400000);
      var state = x.status === "recalled" ? "recalled" : left === null || left > EXPIRY_WARN_DAYS ? "ok" : left < 0 ? "expired" : "expiring";
      return { sku: x.sku, lot: x.lot, expiry: x.expiry, days_left: left, state: state, qty: x.qty, recalled_at: x.recalled_at, recall_reason: x.recall_reason };
    }
    function allLots() { var o = []; st.order.forEach(function (k) { lotsOf(k).forEach(function (x) { o.push(lotView(x)); }); }); return o; }
    function trace(sku, lot) {
      sku = skuCheck(sku, "sku"); lot = String(lot || "").trim().toUpperCase();
      var x = findLot(sku, lot), rows = [], unknown = 0;
      if (!x) throw E("not_found", "unknown lot", 404);
      st.sales.forEach(function (s) { s.lines.forEach(function (l) {
        if (l.sku !== sku || SOLD.indexOf(s.status) < 0) return;
        if (!l.lots.length) unknown += l.qty - l.refunded_qty;
        l.lots.forEach(function (y) { if (y.lot === lot) rows.push({ sale: s.id, date: s.local_date, ref: s.ref, payment_ref: s.payment.ref, qty: y.qty, returned: y.back, with_customer: y.qty - y.back, member: s.customer !== null }); });
      }); });
      return { lot: lotView(x), sales: rows, with_customers: sum(rows, "with_customer"), sold_without_lot_record: unknown };
    }
    function recall(sku, body) {
      var sp = split(body), b = sp[0], on = b.on;
      if (typeof on !== "boolean") throw E("invalid_value", "on: true/false", 422, { on: "true/false" });
      var action = on ? "local.lot.recall" : "local.lot.release";
      need(on ? "local" : "local_owner", action, sku);
      return write(action, sku, sp[1], b, function () {
        var it = item(skuCheck(sku, "sku")), lot = text(b.lot, "lot", 40, false).toUpperCase(), why = redact(text(b.reason, "reason", 120, true)), x = findLot(it.sku, lot);
        if (!x) throw E("not_found", "unknown lot", 404);
        if ((x.status === "recalled") === on) throw E("no_change", "nothing changed", 422);
        x.status = on ? "recalled" : "ok"; x.recalled_at = on ? now() : null; x.recall_reason = on ? why : null; it.version += 1;
        var out = trace(it.sku, lot);
        audit(action, it.sku, true, { lot: lot, reason: why, in_stock: x.qty, with_customers: out.with_customers });
        return out;
      });
    }
    function budgetView() {
      var limit = money(st.budget, "budget"), spent = sum(st.movements.filter(function (m) { return m.kind === "receive"; }), "value_delta");
      return { limit: fmt(limit), received: fmt(spent), left: fmt(limit - spent), over: spent > limit };
    }
    function setBudget(body) {
      var sp = split(body), b = sp[0];
      need("local_owner", "local.budget", null);
      return write("local.budget", null, sp[1], b, function () { st.budget = fmt(money(b.limit, "limit")); audit("local.budget", null, true, { limit: st.budget }); return budgetView(); });
    }

    /* Change stock and its book value together and write the matching ledger row. */
    function move(it, kind, qty, delta, x) {
      x = x || {};
      it.on_hand += qty; it.value += delta;
      if (it.on_hand > 0) it.unit_cost = divRound(it.value, it.on_hand);
      st.mseq += 1; var t = now(); it.updated_at = t;
      var m = { id: st.mseq, sku: it.sku, kind: kind, qty: qty, on_hand_after: it.on_hand, unit_cost: x.unit_cost === undefined ? null : x.unit_cost,
        batch: x.batch || null, reason: x.reason || null, ref: x.ref || null, actor: who[0], at: t, local_date: localDate(t),
        value_delta: delta, value_after: it.value, price: it.price, estimated: false, lots: x.lots || [] };
      st.movements.push(m); return moveView(m);
    }
    function moveView(m) { var v = copy(m); ["unit_cost", "value_delta", "value_after", "price"].forEach(function (k) { v[k] = fmt(m[k]); }); return v; }
    function holds(s, t) { return s.status === "reserved" && (s.reserved_until === null || s.reserved_until > t); }
    function reserved(skip) {
      var r = {}, t = now();
      st.sales.forEach(function (s) { if (s.id !== skip && holds(s, t)) s.lines.forEach(function (l) { r[l.sku] = (r[l.sku] || 0) + l.qty; }); });
      return r;
    }
    function itemView(it, held) {
      var r = held[it.sku] || 0, g = good(it.sku);
      return { sku: it.sku, name: it.name, ref_sku: it.ref_sku, unit_cost: fmt(it.unit_cost), price: fmt(it.price), low_stock: it.low_stock,
        on_hand: it.on_hand, reserved: r, blocked: it.on_hand - g, available: g - r, active: it.active, version: it.version, low: it.active && g <= it.low_stock,
        stock_value_cost: fmt(it.value), stock_value_retail: fmt(it.on_hand * it.price), unit_margin: fmt(it.price - it.unit_cost) };
    }

    /* ---------------- items */
    function createItem(body) {
      var sp = split(body), d = sp[0];
      need("local", "local.item.create", d.sku);
      return write("local.item.create", d.sku, sp[1], d, function () {
        var sku = skuCheck(d.sku, "sku");
        if (st.items[sku]) throw E("exists", sku + " already exists", 409, { sku: "exists" });
        var ref = d.ref_sku ? String(d.ref_sku).trim().toUpperCase() : null;
        if (ref !== null && (!REF_RE.test(ref) || (catalog.length && !catalog.some(function (r) { return r[0] === ref; })))) throw E("invalid_value", "ref_sku must be a catalog SKU", 422, { ref_sku: "unknown catalog SKU" });
        var it = { sku: sku, name: text(d.name, "name", 80, true), ref_sku: ref, unit_cost: money(d.unit_cost, "unit_cost"),
          price: money(d.price, "price"), low_stock: blank(d.low_stock) ? DEFAULT_LOW : qtyOf(d.low_stock, "low_stock", 0),
          on_hand: 0, value: 0, active: true, version: 1, created_at: now(), updated_at: now() };
        if (it.price <= 0) throw E("invalid_value", "price must be above 0", 422, { price: "above 0" });
        var q = blank(d.initial_qty) ? 0 : qtyOf(d.initial_qty, "initial_qty", 0);
        var batch = text(d.batch, "batch", 40, false) || null, expiry = parseExpiry(d.expiry);
        st.items[sku] = it; st.order.push(sku);
        if (q > 0) move(it, "receive", q, q * it.unit_cost, { unit_cost: it.unit_cost, batch: batch, reason: "opening stock", lots: receiveLot(sku, (batch || NO_LOT).toUpperCase(), expiry, q) });
        audit("local.item.create", sku, true, { initial_qty: q });
        return itemView(it, {});
      });
    }
    function updateItem(sku, changes, ev, rid) {
      need("local", "local.item.update", sku);
      changes = changes && typeof changes === "object" ? changes : {};
      if ("unit_cost" in changes || "active" in changes) need("local_owner", "local.item.update", sku);
      return write("local.item.update", sku, rid, { changes: changes, expected_version: ev }, function () {
        var it = item(skuCheck(sku, "sku")); version(it, ev);
        var allowed = ["name", "price", "low_stock", "unit_cost", "active"], fields = [];
        Object.keys(changes).forEach(function (k) { if (allowed.indexOf(k) < 0) throw E("unknown_field", k, 422, mk(k, "unknown field")); });
        var nx = { name: it.name, price: it.price, low_stock: it.low_stock, unit_cost: it.unit_cost, active: it.active };
        if ("name" in changes) nx.name = text(changes.name, "name", 80, true);
        if ("price" in changes) { nx.price = money(changes.price, "price"); if (nx.price <= 0) throw E("invalid_value", "price must be above 0", 422, { price: "above 0" }); }
        if ("low_stock" in changes) nx.low_stock = qtyOf(changes.low_stock, "low_stock", 0);
        if ("unit_cost" in changes) nx.unit_cost = money(changes.unit_cost, "unit_cost");
        if ("active" in changes) { if (typeof changes.active !== "boolean") throw E("invalid_value", "active: true/false", 422, { active: "true/false" }); nx.active = changes.active; }
        Object.keys(nx).forEach(function (k) { if (nx[k] !== it[k]) fields.push(k); });
        if (!fields.length) throw E("no_change", "nothing changed", 422);
        Object.keys(nx).forEach(function (k) { it[k] = nx[k]; });
        if (fields.indexOf("price") >= 0) { move(it, "price", 0, 0, { reason: "price changed" }); it.unit_cost = nx.unit_cost; }
        if (fields.indexOf("unit_cost") >= 0) move(it, "revalue", 0, it.on_hand * nx.unit_cost - it.value, { unit_cost: nx.unit_cost, reason: "cost corrected by owner" });
        it.version += 1; it.updated_at = now();
        audit("local.item.update", sku, true, { fields: fields });
        return itemView(it, reserved());
      });
    }
    function adjust(sku, body) {
      var sp = split(body), b = sp[0], kind = b.kind;
      if (["receive", "decrease", "correct"].indexOf(kind) < 0) throw E("invalid_value", "kind: receive, decrease or correct", 422, { kind: "receive, decrease or correct" });
      need(kind === "correct" ? "local_owner" : "local", "local.stock." + kind, sku);
      return write("local.stock." + kind, sku, sp[1], b, function () {
        var it = item(skuCheck(sku, "sku")); version(it, b.expected_version);
        var batch = text(b.batch, "batch", 40, false) || null, held = reserved(), m;
        var lot = (batch || NO_LOT).toUpperCase(), lots = lotsOf(it.sku), named = lots.filter(function (x) { return batch === null || x.lot === lot; });
        if (kind === "receive") {
          var q = qtyOf(b.qty, "qty"), cost = blank(b.unit_cost) ? null : money(b.unit_cost, "unit_cost");
          var rw = redact(text(b.reason, "reason", 120, false)) || null;
          m = move(it, "receive", q, q * (cost === null ? it.unit_cost : cost), { unit_cost: cost, batch: batch, reason: rw, lots: receiveLot(it.sku, lot, parseExpiry(b.expiry), q) });
        } else if (kind === "decrease") {
          var q2 = qtyOf(b.qty, "qty");
          if (DECREASE_REASONS.indexOf(b.reason) < 0) throw E("invalid_value", "reason: " + DECREASE_REASONS.join(", "), 422, { reason: DECREASE_REASONS.join(", ") });
          var ok = named.filter(sellable), bad = named.filter(function (x) { return !sellable(x); }), free;
          if (CHOSEN_REASONS.indexOf(b.reason) >= 0) { named = ok; free = Math.min(sum(ok, "qty"), good(it.sku) - (held[it.sku] || 0)); }
          else { named = b.reason === "recalled" ? bad.filter(function (x) { return x.status === "recalled"; }) : b.reason === "expired" ? bad.concat(ok) : ok.concat(bad); free = sum(named, "qty"); }
          if (q2 > free) throw E("insufficient_stock", "only " + free + " free", 409, { qty: "only " + free + " free" });
          var note = redact(text(b.note, "note", 120, false));
          m = move(it, "decrease", -q2, -outValue(it, q2), { batch: batch, reason: b.reason + (note ? ": " + note : ""), lots: take(named, q2) });
        } else {
          var counted = qtyOf(b.counted, "counted", 0), why = redact(text(b.reason, "reason", 120, true));
          if (counted === it.on_hand) throw E("no_change", "count equals stock", 422);
          var delta = counted - it.on_hand, moved;
          if (delta > 0) { var stocked = lots.filter(function (x) { return x.qty; }); moved = put(it.sku, batch ? lot : stocked.length === 1 ? stocked[0].lot : NO_LOT, delta); }
          else { var inLot = sum(named, "qty"); if (-delta > inLot) throw E("insufficient_stock", "only " + inLot + " in this lot", 409, { batch: "only " + inLot + " in this lot" }); moved = take(named, -delta); }
          m = move(it, "correct", delta, delta > 0 ? delta * it.unit_cost : -outValue(it, -delta), { batch: batch, reason: why, lots: moved });
        }
        it.version += 1;
        audit("local.stock." + kind, it.sku, true, { qty: m.qty, on_hand: it.on_hand });
        return { item: itemView(it, held), movement: m };
      });
    }

    /* ---------------- sales */
    function parseRef(b, k) {
      var v = blank(b[k]) ? null : text(b[k], k, 40, true);
      if (v !== null && !/^[A-Za-z0-9._-]{1,40}$/.test(v)) throw E("invalid_value", k + ": letters, digits, . _ -", 422, mk(k, "letters, digits, . _ -"));
      return v;
    }
    function parseDelivery(d) {
      d = d && typeof d === "object" ? d : {};
      var method = d.method;
      if (METHODS.indexOf(method) < 0) throw E("invalid_value", "delivery.method: pickup, hand or uber", 422, { "delivery.method": "pickup, hand or uber" });
      var fee = money(d.fee, "delivery.fee", "0"), cost = 0, miles = null;
      if (method === "pickup") {
        if (!blank(d.cost) && money(d.cost, "delivery.cost") !== 0) throw E("invalid_value", "pickup has no delivery cost", 422, { "delivery.cost": "pickup has no cost" });
      } else if (method === "hand") {
        if (!blank(d.cost)) cost = money(d.cost, "delivery.cost");
        else if (!blank(d.miles)) {
          var mt;
          try { mt = Number(P.pct(d.miles, "delivery.miles", 500)) / 100; } catch (e) { throw E("invalid_value", "delivery.miles: 0-500, one decimal", 422, { "delivery.miles": "0-500" }); }
          if (!Number.isInteger(mt)) throw E("invalid_value", "delivery.miles: one decimal at most", 422, { "delivery.miles": "one decimal" });
          miles = mt; cost = divRound(mt * MILE_TENTH_MILLICENTS, 100);
        } else throw E("invalid_value", "hand delivery needs miles or a cost", 422, { "delivery.miles": "miles or cost required" });
      } else cost = money(d.cost, "delivery.cost");
      return { method: method, fee: fee, cost: cost, miles_tenths: miles, ref: null };
    }
    function parseSale(b) {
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
        var q = qtyOf(ln.qty, f + ".qty"), price = blank(ln.unit_price) ? it.price : money(ln.unit_price, f + ".unit_price");
        out.push({ sku: sku, name: it.name, qty: q, unit_price: price, unit_cost: null, cost_total: null, refunded_qty: 0, lots: [] }); subtotal += q * price;
      });
      var discount = money(b.discount, "discount", "0");
      if (discount > subtotal) throw E("invalid_value", "discount is larger than the items", 422, { discount: "larger than items" });
      var delivery = parseDelivery(b.delivery); delivery.ref = parseRef(b, "delivery_ref");
      if (!PAYMENTS[b.payment]) throw E("invalid_value", "payment: cash, card or link", 422, { payment: "cash, card or link" });
      var s = { ref: parseRef(b, "ref"), lines: out, subtotal: subtotal, discount: discount, items_net: subtotal - discount, delivery: delivery,
        payment: { method: b.payment, fee: null, status: "unpaid", paid_at: null, ref: parseRef(b, "payment_ref") },
        packaging: money(b.packaging, "packaging", DEFAULT_PACKAGING), tax: money(b.tax, "tax", "0"), note: redact(text(b.note, "note", 200, false)) || null,
        status: "open", version: 1, completed_at: null, local_date: null, reserved_until: null, cancel: null, shopify_order_id: null, refunds: [],
        customer: null, linked_at: null, linked_by: null };
      shareDiscount(s);
      return s;
    }
    function payFee(s) {
      var r = PAYMENTS[s.payment.method], total = s.items_net + s.delivery.fee + s.tax;
      return total > 0 && (r[0] || r[1]) ? ofPct(total, r[0]) + r[1] : 0;
    }
    function profitOf(s) {
      var cogs = sum(s.lines, "cost_total");
      return { cogs: cogs, profit: s.items_net + s.delivery.fee - cogs - s.payment.fee - s.packaging - s.delivery.cost };
    }
    function effect(r) { return r.cogs_reversed + r.payment_fee_returned + r.delivery_cost_returned - r.items - r.delivery_fee; }
    function saleView(s, t) {
      var v = { id: s.id, ref: s.ref, status: s.status, version: s.version, lines: s.lines.map(function (l) {
        return { sku: l.sku, name: l.name, qty: l.qty, unit_price: fmt(l.unit_price), unit_cost: fmt(l.unit_cost), line_total: fmt(l.qty * l.unit_price),
          net: fmt(l.net), cost_total: fmt(l.cost_total), refunded_qty: l.refunded_qty, lots: l.lots.map(function (y) { return { lot: y.lot, qty: y.qty }; }) }; }),
        subtotal: fmt(s.subtotal), discount: fmt(s.discount), items_net: fmt(s.items_net),
        delivery: { method: s.delivery.method, fee: fmt(s.delivery.fee), cost: fmt(s.delivery.cost), miles: s.delivery.miles_tenths === null ? null : (s.delivery.miles_tenths / 10).toFixed(1), ref: s.delivery.ref },
        payment: { method: s.payment.method, fee: fmt(s.payment.fee), status: s.payment.status, paid_at: s.payment.paid_at, ref: s.payment.ref },
        packaging: fmt(s.packaging), tax: fmt(s.tax), total: fmt(s.items_net + s.delivery.fee + s.tax), cogs: null, profit: null, net_profit: null,
        note: s.note, created_at: s.created_at, completed_at: s.completed_at, local_date: s.local_date, reserved_until: s.reserved_until,
        reservation_active: t !== undefined && holds(s, t), shopify_order_id: s.shopify_order_id, cancel: null, refunds: [],
        member: s.customer === null ? null : { ref: "…" + s.customer.slice(-4), linked_at: s.linked_at, how: s.linked_by } };
      if (s.cancel) { v.cancel = copy(s.cancel); v.cancel.fee_lost = fmt(s.cancel.fee_lost); }
      if (SOLD.indexOf(s.status) >= 0) { var p = profitOf(s); v.cogs = fmt(p.cogs); v.profit = fmt(p.profit); v.net_profit = fmt(p.profit + sum(s.refunds, effect)); }
      s.refunds.forEach(function (r) {
        var x = { id: r.id, at: r.at, local_date: r.local_date, actor: r.actor, reason: r.reason, estimated: r.estimated };
        x.lines = r.lines.map(function (l) { return { sku: l.sku, qty: l.qty, restocked: l.restocked, lots: l.lots, amount: fmt(l.amount), cost: fmt(l.cost) }; });
        ["items", "delivery_fee", "tax", "payment_fee_returned", "delivery_cost_returned", "cogs_reversed"].forEach(function (k) { x[k] = fmt(r[k]); });
        x.total = fmt(r.items + r.delivery_fee + r.tax); x.profit_effect = fmt(effect(r));
        v.refunds.push(x);
      });
      return v;
    }
    function sale(id) { var s = st.sales.filter(function (x) { return x.id === id; })[0]; if (!s) throw E("not_found", "unknown sale " + id, 404); return s; }
    function needStock(s) {
      var held = reserved(s.id), short = {};
      s.lines.forEach(function (l, i) {
        var it = item(l.sku), free = good(l.sku) - (held[l.sku] || 0);
        if (!it.active) short["lines." + i + ".sku"] = "inactive";
        else if (free < l.qty) short["lines." + i + ".qty"] = "only " + Math.max(free, 0) + " of " + l.sku + " free";
      });
      if (Object.keys(short).length) throw E("insufficient_stock", "not enough stock: " + vals(short).join("; "), 409, short);
    }
    function doReserve(s, hours) {
      var h = blank(hours) ? DEFAULT_HOLD : qtyOf(hours, "hold_hours");
      if (h > MAX_HOLD) throw E("invalid_value", "hold_hours: 1.." + MAX_HOLD, 422, { hold_hours: "1.." + MAX_HOLD });
      needStock(s); s.status = "reserved"; s.reserved_until = now() + h * 3600;
    }
    function doPay(s, ref) {
      needStock(s);
      s.payment.fee = payFee(s); s.payment.status = "paid"; s.payment.paid_at = now(); s.payment.ref = ref || s.payment.ref;
      s.status = "reserved"; s.reserved_until = null;
    }
    function doComplete(s) {
      needStock(s);
      if (s.payment.status !== "paid") doPay(s, null);
      s.lines.forEach(function (l) { var it = item(l.sku), cost = outValue(it, l.qty); var took = take(lotsOf(l.sku).filter(sellable), l.qty); move(it, "sale", -l.qty, -cost, { ref: s.id, lots: took }); l.lots = took.map(function (y) { return { lot: y.lot, qty: y.qty, back: 0 }; }); it.version += 1; l.cost_total = cost; l.unit_cost = divRound(cost, l.qty); });
      s.status = "completed"; s.completed_at = now(); s.local_date = localDate(s.completed_at);
    }
    function createSale(body) {
      var sp = split(body), b = sp[0];
      need("local", "local.sale.create", null);
      return write("local.sale.create", null, sp[1], b, function () {
        var s = parseSale(b);
        if (s.ref !== null && st.sales.some(function (x) { return x.ref === s.ref; })) throw E("duplicate_ref", "a sale with this ref exists", 409, { ref: "exists" });
        s.id = "LS-" + ("00000" + (st.sales.length + 1)).slice(-6); s.created_at = now();
        if (!blank(b.member_code)) link(s, useCode(b.member_code), "member_code");
        if (b.complete === true) doComplete(s); else if (b.reserve === true) doReserve(s, b.hold_hours);
        st.sales.push(s);
        audit("local.sale.create", s.id, true, { status: s.status, method: s.delivery.method });
        return saleView(s, now());
      });
    }
    /* Which lots returned units belong to: the one read from the box, otherwise in the order they were sold. */
    function lotsBack(l, qty, lot, f) {
      if (!l.lots.length) return [{ lot: NO_LOT, qty: qty }];
      var out = [], rows = l.lots.filter(function (x) { return blank(lot) || x.lot === String(lot).trim().toUpperCase(); });
      if (qty > sum(rows, function (x) { return x.qty - x.back; })) throw E("invalid_value", f + ".lot: not that many sold from this lot", 422, mk(f + ".lot", "not that many sold from this lot"));
      rows.forEach(function (x) { var n = Math.min(qty, x.qty - x.back); if (n) { x.back += n; qty -= n; out.push({ lot: x.lot, qty: n }); } });
      return out;
    }
    /* ---------------- members: the server verifies one-time codes; here opts.memberCode(code) stands in for that */
    function useCode(code) {
      var c = o.memberCode ? o.memberCode(String(code || "").replace(/[\s-]/g, "").toUpperCase()) : null;
      if (!c) throw E("code_not_valid", "this code is not valid (wrong, used or expired); ask for a new one", 422, { member_code: "not valid" });
      return c;
    }
    function link(s, customer, how) {
      if (s.customer !== null) throw E("already_linked", "this sale already belongs to a member", 409);
      if (LINKABLE.indexOf(s.status) < 0) throw E("invalid_state", "a " + s.status + " sale earns nothing", 422);
      if (s.completed_at !== null && now() > s.completed_at + LINK_DAYS * 86400) throw E("too_late", "a sale can be linked up to " + LINK_DAYS + " days after handover", 422);
      s.customer = customer; s.linked_at = now(); s.linked_by = how;
    }
    function linkSale(id, body) {
      var sp = split(body), b = sp[0];
      need("local", "local.sale.link", id);
      return write("local.sale.link", id, sp[1], b, function () {
        var s = sale(id); saleVersion(s, b.expected_version);
        link(s, useCode(b.member_code), "member_code"); s.version += 1;
        audit("local.sale.link", id, true, { how: "member_code" });
        return saleView(s, now());
      });
    }
    function claim(id, customer) { var s = sale(id); link(s, customer, "claim_code"); s.version += 1; audit("local.sale.claimed", id, true, { how: "claim_code" }); return { status: "linked", sale: id }; }
    function canClaim(id) {
      var s = sale(id);
      need("local", "local.sale.claim_code", id);
      if (s.customer !== null) throw E("already_linked", "this sale already belongs to a member", 409);
      if (LINKABLE.indexOf(s.status) < 0) throw E("invalid_state", "this sale can't be claimed", 422);
      return s;
    }
    function doRefund(s, b) {
      var why = redact(text(b.reason, "reason", 120, true)), whole = b.lines === undefined || b.lines === null, rows = [], seen = {};
      var ask = whole ? s.lines.filter(function (l) { return l.qty > l.refunded_qty; }).map(function (l) { return { sku: l.sku, qty: l.qty - l.refunded_qty }; }) : b.lines;
      if (!Array.isArray(ask) || !ask.length) throw E("invalid_value", "lines: what comes back", 422, { lines: "at least one line" });
      function line(sku) { return s.lines.filter(function (l) { return l.sku === sku; })[0]; }
      ask.forEach(function (a, i) {
        a = a || {}; var f = "lines." + i, l = line(a.sku);
        if (!l || seen[l.sku]) throw E("invalid_value", f + ": not a line of this sale", 422, mk(f + ".sku", "not a line of this sale"));
        seen[l.sku] = 1;
        var q = qtyOf(a.qty, f + ".qty"), back = a.restock === undefined ? b.restock : a.restock;
        if (q > l.qty - l.refunded_qty) throw E("invalid_value", f + ".qty: more than was sold", 422, mk(f + ".qty", "more than was sold"));
        if (typeof back !== "boolean") throw E("invalid_value", "restock: true (unopened, back to stock) or false (written off)", 422, { restock: "true/false" });
        rows.push({ sku: l.sku, qty: q, restocked: back, lots: lotsBack(l, q, a.lot, f), amount: part(l.net, l.refunded_qty, q, l.qty), cost: part(l.cost_total, l.refunded_qty, q, l.qty) });
      });
      var feeBack = b.refund_delivery_fee === undefined ? whole : b.refund_delivery_fee;
      if (typeof feeBack !== "boolean") throw E("invalid_value", "refund_delivery_fee: true/false", 422, { refund_delivery_fee: "true/false" });
      function used(k) { return sum(s.refunds, k); }
      function limited(k, total) { var v = money(b[k], k, "0"); if (v > total - used(k)) throw E("invalid_value", k + ": more than was paid", 422, mk(k, "more than was paid")); return v; }
      var r = { id: s.id + "-R" + (s.refunds.length + 1), at: now(), local_date: localDate(now()), actor: who[0], reason: why, lines: rows, items: sum(rows, "amount"),
        delivery_fee: feeBack ? s.delivery.fee - used("delivery_fee") : 0, payment_fee_returned: limited("payment_fee_returned", s.payment.fee),
        delivery_cost_returned: limited("delivery_cost_returned", s.delivery.cost), cogs_reversed: sum(rows, function (x) { return x.restocked ? x.cost : 0; }), estimated: false };
      rows.forEach(function (x) {
        line(x.sku).refunded_qty += x.qty;
        if (x.restocked) { var it = item(x.sku); x.lots.forEach(function (y) { put(x.sku, y.lot, y.qty); }); move(it, "return", x.qty, x.cost, { unit_cost: divRound(x.cost, x.qty), ref: r.id, reason: why, lots: x.lots }); it.version += 1; }
      });
      var everything = s.lines.every(function (l) { return l.refunded_qty === l.qty; });
      var base = s.items_net + s.delivery.fee, back2 = used("items") + used("delivery_fee") + r.items + r.delivery_fee;
      r.tax = (base ? divRound(s.tax * back2, base) : (everything ? s.tax : 0)) - used("tax");
      s.refunds.push(r); s.status = everything ? "refunded" : "partially_refunded";
    }
    function saleAction(id, act, body) {
      var sp = split(body), b = sp[0], action = "local.sale." + act;
      if (["reserve", "pay", "complete", "cancel", "refund"].indexOf(act) < 0) throw E("not_found", "unknown action", 404);
      need(act === "refund" ? "local_owner" : "local", action, id);
      if (act === "cancel" && st.sales.some(function (x) { return x.id === id && x.status === "reserved" && x.payment.status === "paid"; })) need("local_owner", action, id);
      return write(action, id, sp[1], b, function () {
        var s = sale(id); saleVersion(s, b.expected_version);
        var from = s.status, isPaid = s.payment.status === "paid";
        if (act === "refund") {
          if (from !== "completed" && from !== "partially_refunded") throw E("invalid_state", "only completed sales can be refunded", 422);
          doRefund(s, b);
        } else if (from !== "open" && from !== "reserved") throw E("invalid_state", "sale is " + from, 422);
        else if (act === "reserve") { if (isPaid) throw E("invalid_state", "already paid and held", 422); doReserve(s, b.hold_hours); }
        else if (act === "pay") { if (isPaid) throw E("invalid_state", "already paid", 422); doPay(s, parseRef(b, "payment_ref")); }
        else if (act === "complete") {
          if (b.delivery !== undefined && b.delivery !== null) { var nd = parseDelivery(b.delivery); s.delivery.method = nd.method; s.delivery.cost = nd.cost; s.delivery.miles_tenths = nd.miles_tenths; }
          s.delivery.ref = parseRef(b, "delivery_ref") || s.delivery.ref;
          s.payment.ref = parseRef(b, "payment_ref") || s.payment.ref;
          doComplete(s);
        } else {
          s.cancel = { at: now(), local_date: localDate(now()), actor: who[0], reason: redact(text(b.reason, "reason", 120, isPaid)) || null, fee_lost: isPaid ? s.payment.fee : 0 };
          s.status = "cancelled"; s.reserved_until = null;
          if (isPaid) s.payment.status = "returned";
        }
        s.version += 1;
        var detail = { status: s.status, from: from };
        if (act === "refund") { var last = s.refunds[s.refunds.length - 1]; detail.refund = last.id; detail.reason = last.reason; }
        else if (act === "cancel") detail.reason = s.cancel.reason;
        audit(action, s.id, true, detail);
        return saleView(s, now());
      });
    }
    function quote(body) {
      var s = parseSale(split(body)[0]), held = reserved(), enough = true;
      s.lines.forEach(function (l) {
        var it = item(l.sku);
        l.cost_total = l.qty <= it.on_hand ? outValue(it, l.qty) : l.qty * it.unit_cost; l.unit_cost = divRound(l.cost_total, l.qty);
        enough = enough && good(l.sku) - (held[l.sku] || 0) >= l.qty;
      });
      s.payment.fee = payFee(s); s.status = "completed"; s.id = null; s.created_at = null;
      var v = saleView(s); v.status = "quote"; v.stock_ok = enough;
      return v;
    }

    /* ---------------- reports */
    /* Stock and book value at the end of a period, and how the value moved, from the dated ledger only. */
    function stockAt(start, end) {
      var led = { opening: 0 }, last = {};
      vals(LEDGER).forEach(function (k) { led[k] = 0; });
      st.movements.forEach(function (m) {
        if (m.local_date > end) return;
        led[m.local_date < start ? "opening" : LEDGER[m.kind]] += m.value_delta;
        last[m.sku] = { units: m.on_hand_after, cost: m.value_after, retail: m.on_hand_after * m.price };
      });
      led.closing = sum(vals(last), "cost");
      var rows = st.order.filter(function (k) { return localDate(st.items[k].created_at) <= end; })
        .map(function (k) { var x = last[k] || { units: 0, cost: 0, retail: 0 }; return { sku: k, units: x.units, cost: x.cost, retail: x.retail }; });
      return [rows, led];
    }
    function report(period, key) {
      if (period !== "day" && period !== "month") throw E("invalid_value", "period: day or month", 422, { period: "day or month" });
      if (!(period === "day" ? /^\d{4}-\d{2}-\d{2}$/ : /^\d{4}-\d{2}$/).test(key || "") || !validKey(key)) throw E("invalid_value", "date: YYYY-MM-DD or YYYY-MM", 422, { date: "format" });
      function here(d) { return !!d && (period === "day" ? d === key : d.slice(0, 7) === key); }
      var t = tally("orders units subtotal discounts items_net delivery_fees cogs payment_fees packaging delivery_costs profit tax");
      var rf = tally("count items delivery_fees revenue tax cogs_reversed payment_fees_returned delivery_costs_returned profit_effect");
      var lost = tally("count payment_fees_lost"), byM = {}, byP = {}, bySku = {}, days = {}, taxRows = [];
      METHODS.forEach(function (m) { byM[m] = tally("orders revenue refunds delivery_costs profit"); });
      Object.keys(PAYMENTS).forEach(function (p) { byP[p] = tally("orders collected refunded fees"); });
      function day(d) { return days[d] || (days[d] = tally("orders revenue refunds refund_revenue tax profit")); }
      function prod(k) { return bySku[k] || (bySku[k] = tally("units gross_revenue discount revenue refunded_units refunds cogs")); }
      function taxRow(s, type, d, rid, base, tax) { if (tax) taxRows.push({ date: d, type: type, sale: s.id, id: rid, ref: s.ref, payment_ref: s.payment.ref, payment: s.payment.method, amount: fmt(base), tax: fmt(tax) }); }
      st.sales.forEach(function (s) {
        var m = byM[s.delivery.method], p = byP[s.payment.method];
        if (SOLD.indexOf(s.status) >= 0 && here(s.local_date)) {
          var pr = profitOf(s), rev = s.items_net + s.delivery.fee;
          add(t, { orders: 1, units: sum(s.lines, "qty"), subtotal: s.subtotal, discounts: s.discount, items_net: s.items_net, delivery_fees: s.delivery.fee,
            cogs: pr.cogs, payment_fees: s.payment.fee, packaging: s.packaging, delivery_costs: s.delivery.cost, profit: pr.profit, tax: s.tax });
          s.lines.forEach(function (l) { var g = l.qty * l.unit_price; add(prod(l.sku), { units: l.qty, gross_revenue: g, discount: g - l.net, revenue: l.net, cogs: l.cost_total }); });
          add(m, { orders: 1, revenue: rev, delivery_costs: s.delivery.cost, profit: pr.profit });
          add(p, { orders: 1, collected: rev + s.tax, fees: s.payment.fee });
          add(day(s.local_date), { orders: 1, revenue: rev, tax: s.tax, profit: pr.profit });
          taxRow(s, "sale", s.local_date, s.id, rev, s.tax);
        }
        s.refunds.forEach(function (r) {
          if (!here(r.local_date)) return;
          var rr = r.items + r.delivery_fee, eff = effect(r);
          add(rf, { count: 1, items: r.items, delivery_fees: r.delivery_fee, revenue: rr, tax: r.tax, cogs_reversed: r.cogs_reversed,
            payment_fees_returned: r.payment_fee_returned, delivery_costs_returned: r.delivery_cost_returned, profit_effect: eff });
          r.lines.forEach(function (l) { add(prod(l.sku), { refunded_units: l.qty, refunds: l.amount, cogs: l.restocked ? -l.cost : 0 }); });
          add(m, { refunds: rr, delivery_costs: -r.delivery_cost_returned, profit: eff });
          add(p, { refunded: rr + r.tax, fees: -r.payment_fee_returned });
          add(day(r.local_date), { refunds: 1, refund_revenue: rr, tax: -r.tax, profit: eff });
          taxRow(s, "refund", r.local_date, r.id, -rr, -r.tax);
        });
        if (s.cancel && s.cancel.fee_lost && here(s.cancel.local_date)) {
          var fee = s.cancel.fee_lost;
          add(lost, { count: 1, payment_fees_lost: fee }); add(m, { profit: -fee }); add(p, { fees: fee }); add(day(s.cancel.local_date), { profit: -fee });
        }
      });
      var sa = stockAt(period === "day" ? key : key + "-01", period === "day" ? key : key + "-99"), stock = sa[0], led = sa[1];
      var revenue = t.items_net + t.delivery_fees, netRev = revenue - rf.revenue, netTax = t.tax - rf.tax, net = t.profit + rf.profit_effect - lost.payment_fees_lost;
      var out = { period: period, key: key, timezone: TZ, orders: t.orders, units: t.units };
      ["subtotal", "discounts", "items_net", "delivery_fees", "cogs", "payment_fees", "packaging", "delivery_costs"].forEach(function (k) { out[k] = fmt(t[k]); });
      out.revenue = fmt(revenue); out.gross_profit = fmt(t.profit); out.refunds = view(rf, ["count"]); out.cancelled_after_payment = view(lost, ["count"]);
      out.net_revenue = fmt(netRev); out.net_profit = fmt(net); out.profit_note = PROFIT_NOTE; out.margin_pct = bp(net, netRev);
      out.avg_order = t.orders ? fmt(divRound(revenue, t.orders)) : null;
      out.tax = { collected: fmt(t.tax), refunded: fmt(rf.tax), net: fmt(netTax) };
      out.tax_entries = taxRows.sort(function (a, b) { return a.date < b.date ? -1 : a.date > b.date ? 1 : a.id < b.id ? -1 : a.id > b.id ? 1 : 0; });
      out.by_method = METHODS.map(function (k) { return view(byM[k], ["orders"], { method: k, net_revenue: fmt(byM[k].revenue - byM[k].refunds) }); });
      out.by_payment = Object.keys(PAYMENTS).map(function (k) { return view(byP[k], ["orders"], { payment: k, net_collected: fmt(byP[k].collected - byP[k].refunded) }); });
      out.by_sku = Object.keys(bySku).sort().map(function (k) { return view(bySku[k], ["units", "refunded_units"], { sku: k, net_revenue: fmt(bySku[k].revenue - bySku[k].refunds) }); });
      out.days = Object.keys(days).sort().map(function (k) { return view(days[k], ["orders", "refunds"], { date: k, net_revenue: fmt(days[k].revenue - days[k].refund_revenue) }); });
      out.stock_end = { units: sum(stock, "units"), value_cost: fmt(sum(stock, "cost")), value_retail: fmt(sum(stock, "retail")),
        items: stock.map(function (x) { return { sku: x.sku, units: x.units, value_cost: fmt(x.cost), value_retail: fmt(x.retail) }; }),
        note: "units, cost and price as recorded at the end of the period" };
      out.stock_ledger = view(led, []);
      function tot(o, k) { return sum(vals(o), k); }
      var moved = 0; Object.keys(led).forEach(function (k) { if (k !== "closing") moved += led[k]; });
      var ok = { by_sku: tot(bySku, "revenue") === t.items_net && tot(bySku, "refunds") === rf.items,
        by_method: tot(byM, "revenue") - tot(byM, "refunds") === netRev && tot(byM, "profit") === net,
        by_payment: tot(byP, "collected") - tot(byP, "refunded") === netRev + netTax,
        by_day: tot(days, "revenue") - tot(days, "refund_revenue") === netRev && tot(days, "profit") === net && tot(days, "tax") === netTax,
        product_cost: -led.sold === t.cogs && led.returned === rf.cogs_reversed, stock_value: moved === led.closing && led.closing === sum(stock, "cost") };
      ok.all = vals(ok).every(Boolean); out.reconciliation = ok;
      return out;
    }
    function summary() {
      var raw = st.order.map(function (k) { return st.items[k]; }), held = reserved(), t = now();
      var items = raw.map(function (i) { return itemView(i, held); }), today = localDate(t);
      var d = report("day", today), m = report("month", today.slice(0, 7));
      var res = st.sales.filter(function (s) { return s.status === "reserved"; }), paid = res.filter(function (s) { return s.payment.status === "paid"; });
      return { items: items, totals: { skus: items.length, units: sum(raw, "on_hand"), reserved: sum(items, "reserved"), available: sum(items, "available"),
        value_cost: fmt(sum(raw, "value")), value_retail: fmt(sum(raw, function (i) { return i.on_hand * i.price; })) },
        low_stock: items.filter(function (x) { return x.low; }).map(function (x) { return { sku: x.sku, on_hand: x.on_hand - x.blocked, low_stock: x.low_stock }; }),
        budget: budgetView(), lot_alerts: allLots().filter(function (x) { return x.qty && (x.state !== "ok" || x.lot === NO_LOT); }),
        over_promised: items.filter(function (x) { return x.available < 0; }).map(function (x) { return { sku: x.sku, short: -x.available }; }),
        open_sales: st.sales.filter(function (s) { return s.status === "open"; }).length,
        reserved_sales: res.filter(function (s) { return holds(s, t); }).length, expired_reservations: res.filter(function (s) { return !holds(s, t); }).length,
        paid_not_delivered: { count: paid.length, amount: fmt(sum(paid, function (s) { return s.items_net + s.delivery.fee + s.tax; })) },
        today: { date: today, orders: d.orders, revenue: d.net_revenue, profit: d.net_profit, tax: d.tax.net },
        month: { key: today.slice(0, 7), orders: m.orders, revenue: m.net_revenue, profit: m.net_profit, tax: m.tax.net } };
    }
    function check() {
      var skus = st.order.slice();
      var bad = skus.filter(function (s) { return !SKU_RE.test(s); });
      var overlap = skus.filter(function (s) { return selfnamed.indexOf(s) >= 0; });
      var lineBad = []; st.sales.forEach(function (s) { s.lines.forEach(function (l) { if (!SKU_RE.test(l.sku) || selfnamed.indexOf(l.sku) >= 0) lineBad.push(s.id + ":" + l.sku); }); });
      var off = skus.filter(function (k) { var ms = st.movements.filter(function (m) { return m.sku === k; }); return sum(ms, "qty") !== st.items[k].on_hand || sum(ms, "value_delta") !== st.items[k].value; });
      var lotsOff = skus.filter(function (k) { return sum(lotsOf(k), "qty") !== st.items[k].on_hand; });
      return { separate: !bad.length && !overlap.length && !lineBad.length, local_skus: skus.length, non_prefixed: bad, overlap_with_selfnamed: overlap,
        sale_lines_not_local: lineBad, selfnamed_skus_known: selfnamed.length, ledger_ok: !off.length, ledger_mismatch: off, lots_ok: !lotsOff.length, lots_mismatch: lotsOff,
        rules: ["Local SKUs start with L-; Selfnamed SKUs are refused.", "Local stock has its own tables; Selfnamed catalog stock is never read or written here.",
          "Nothing here creates a Shopify or Selfnamed order."] };
    }
    function items() { var held = reserved(); return st.order.map(function (s) { return itemView(st.items[s], held); }); }
    function movements(sku, limit) {
      var l = Math.max(1, Math.min(Number(limit) || 200, 1000));
      return st.movements.filter(function (m) { return !sku || m.sku === sku; }).slice(-l).reverse().map(moveView);
    }
    function sales(status, limit) {
      var l = Math.max(1, Math.min(Number(limit) || 100, 1000)), t = now();
      return st.sales.filter(function (s) { return !status || s.status === status; }).slice(-l).reverse().map(function (s) { return saleView(s, t); });
    }
    return { createItem: createItem, updateItem: updateItem, adjust: adjust, createSale: createSale, saleAction: saleAction, quote: quote,
      report: report, summary: summary, check: check, items: items, movements: movements, sales: sales,
      lots: allLots, trace: trace, recall: recall, setBudget: setBudget, linkSale: linkSale, claim: claim, canClaim: canClaim };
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
      if (path === "/api/local/lots") return core.lots();
      if (path === "/api/local/trace") return core.trace(q.sku, q.lot);
      throw E("not_found", "unknown endpoint", 404);
    }
    if (path === "/api/local/items") return core.createItem(b);
    if (path === "/api/local/quote") return core.quote(b);
    if (path === "/api/local/sales") return core.createSale(b);
    if (path === "/api/local/budget") return core.setBudget(b);
    if ((m = /^\/api\/local\/items\/([A-Z0-9-]{3,22})\/recall$/.exec(path))) return core.recall(m[1], b);
    if ((m = /^\/api\/local\/sales\/(LS-\d{6})\/link$/.exec(path))) return core.linkSale(m[1], b);
    if ((m = /^\/api\/local\/items\/([A-Z0-9-]{3,22})\/adjust$/.exec(path))) return core.adjust(m[1], b);
    if ((m = /^\/api\/local\/items\/([A-Z0-9-]{3,22})$/.exec(path))) return core.updateItem(m[1], b.changes, b.expected_version, b.request_id);
    if ((m = /^\/api\/local\/sales\/(LS-\d{6})\/(reserve|pay|complete|cancel|refund)$/.exec(path))) return core.saleAction(m[1], m[2], b);
    throw E("not_found", "unknown endpoint", 404);
  }

  var DEMO_ITEMS = [
    ["L-A5857", "A5857", "Vitamin C Serum (local stock)", "18.10", "36.00", 9],
    ["L-A5861", "A5861", "Double Hydration Boost Gel + HA (local stock)", "15.60", "32.00", 8],
    ["L-S0024", "S0024", "Peptide Ageless AM/PM Cream (local stock)", "16.10", "34.00", 8]
  ];
  function seedDemo(core) {
    return DEMO_ITEMS.map(function (d) { return core.createItem({ sku: d[0], ref_sku: d[1], name: d[2], unit_cost: d[3], price: d[4], low_stock: 3, initial_qty: d[5], batch: "DEMO-LOT-1", expiry: "2028-06", request_id: "demo-seed-" + d[0] }); });
  }

  var api = { Core: Core, fresh: fresh, seedDemo: seedDemo, DEMO_ITEMS: DEMO_ITEMS, handle: handle, localDate: localDate, SKU_RE: SKU_RE, METHODS: METHODS, PAYMENTS: PAYMENTS,
    DECREASE_REASONS: DECREASE_REASONS, DEFAULT_PACKAGING: DEFAULT_PACKAGING, CAN: CAN };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.ArdoraLocal = api;
})(typeof self !== "undefined" ? self : this);
