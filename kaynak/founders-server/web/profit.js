/* Profit Lab engine, browser port of profit.py (V8.7). Same formulas, same rounding (half away from zero),
   BigInt cents. Checked against fixtures/profit_vectors.json by tests/profit.test.js. */
(function (root) {
  "use strict";
  var MAX_QTY = 100, MAX_CENTS = 100000000n, NUM = /^-?[0-9]+(\.[0-9]+)?$/;
  var COST_STATUSES = ["verified", "draft", "unknown"];

  function ProfitError(field, message) {
    this.name = "ProfitError"; this.field = field; this.message = field + ": " + message;
  }
  ProfitError.prototype = Object.create(Error.prototype);

  function divRound(n, d) {
    var neg = n < 0n, a = neg ? -n : n;
    var q = (2n * a + d) / (2n * d);
    return neg ? -q : q;
  }
  function scaled(value, field, places) {
    if (value === null || value === undefined || typeof value === "boolean") throw new ProfitError(field, "missing or not a number");
    var s = String(value).trim();
    if (!NUM.test(s)) throw new ProfitError(field, "not a plain decimal number");
    var neg = s[0] === "-"; if (neg) s = s.slice(1);
    var parts = s.split("."), frac = parts[1] || "";
    if (frac.length > places) throw new ProfitError(field, "more than " + places + " decimal places");
    while (frac.length < places) frac += "0";
    var v = BigInt(parts[0] + frac);
    return neg ? -v : v;
  }
  function money(value, field, allowNeg) {
    var c = scaled(value, field || "amount", 2);
    if (c < 0n && !allowNeg) throw new ProfitError(field, "negative amount");
    if ((c < 0n ? -c : c) > MAX_CENTS) throw new ProfitError(field, "amount too large");
    return c;
  }
  function pct(value, field, maximum) {
    var m = BigInt(maximum === undefined ? 100 : maximum) * 1000n;
    var d = scaled(value, field, 3);
    if (d < 0n || d > m) throw new ProfitError(field, "must be between 0 and " + (maximum === undefined ? 100 : maximum));
    return d;
  }
  function micro(value, field) {
    var d = scaled(value, field, 4);
    if (d < 0n) throw new ProfitError(field, "negative amount");
    return d;
  }
  function ofPct(c, milli) { return divRound(c * milli, 100000n); }
  function fmt(c) {
    if (c === null || c === undefined) return null;
    var neg = c < 0n, a = neg ? -c : c, cents = a % 100n;
    return (neg ? "-" : "") + (a / 100n).toString() + "." + (cents < 10n ? "0" : "") + cents.toString();
  }
  var fmtPct = fmt;
  function isInt(x) { return typeof x === "number" && Number.isInteger(x); }

  var DEFAULTS = {
    currency: "USD", shipping_charged: "0", payment_pct: "0", payment_fixed: "0", fee_on_tax: false,
    tax_collected: "0", shipments: 1, shipping_cost_per_shipment: "0", inbound_share: "0", packaging: "0",
    duties: "0", card_cost: "0", points_per_dollar: 0, point_value: "0", return_pct: "0", restock_pct: "0",
    chargeback_pct: "0", chargeback_fee: "0", cac: "0", fixed_monthly: "0", monthly_orders: 0, target_pct: "30",
    founders_threshold: "100.00", discount_mode: "stack", discount_cap_pct: null, order_discount: null, gift: null
  };

  function parseLines(lines) {
    if (!Array.isArray(lines) || !lines.length) throw new ProfitError("lines", "at least one product line is needed");
    return lines.map(function (ln, i) {
      var f = "lines[" + i + "]";
      if (!ln || typeof ln !== "object") throw new ProfitError(f, "not an object");
      if (!isInt(ln.qty) || ln.qty < 1 || ln.qty > MAX_QTY) throw new ProfitError(f + ".qty", "whole number 1.." + MAX_QTY);
      var status = ln.cost_status === undefined ? "draft" : ln.cost_status;
      if (COST_STATUSES.indexOf(status) < 0) throw new ProfitError(f + ".cost_status", "verified, draft or unknown");
      var raw = ln.unit_cost;
      var cost = (raw === null || raw === undefined || raw === "" || status === "unknown") ? null : money(raw, f + ".unit_cost");
      return {
        sku: String(ln.sku === undefined ? "line" + i : ln.sku), qty: BigInt(ln.qty), kind: ln.kind || "single",
        price: money(ln.price, f + ".price"), unit_cost: cost, cost_status: cost === null ? "unknown" : status,
        item_pct: pct(ln.item_discount_pct === undefined ? "0" : ln.item_discount_pct, f + ".item_discount_pct"),
        free: !!ln.free
      };
    });
  }

  function parse(inp) {
    if (!inp || typeof inp !== "object" || Array.isArray(inp)) throw new ProfitError("input", "not an object");
    var unknown = Object.keys(inp).filter(function (k) { return k !== "lines" && !(k in DEFAULTS); }).sort();
    if (unknown.length) throw new ProfitError(unknown[0], "unknown field");
    var o = Object.assign({}, DEFAULTS, inp);
    if (o.currency !== "USD") throw new ProfitError("currency", "only USD is modelled; convert with a recorded rate first");
    var p = { lines: parseLines(o.lines) };
    ["shipping_charged", "payment_fixed", "tax_collected", "shipping_cost_per_shipment", "inbound_share", "packaging",
      "duties", "card_cost", "chargeback_fee", "cac", "fixed_monthly", "founders_threshold"].forEach(function (k) { p[k] = money(o[k], k); });
    ["payment_pct", "return_pct", "restock_pct", "chargeback_pct"].forEach(function (k) { p[k] = pct(o[k], k); });
    p.target_pct = pct(o.target_pct, "target_pct", 99);
    p.fee_on_tax = !!o.fee_on_tax;
    if (!isInt(o.shipments) || o.shipments < 0 || o.shipments > 5) throw new ProfitError("shipments", "whole number 0..5");
    p.shipments = BigInt(o.shipments);
    if (!isInt(o.points_per_dollar) || o.points_per_dollar < 0 || o.points_per_dollar > 10) throw new ProfitError("points_per_dollar", "whole number 0..10");
    p.points_per_dollar = BigInt(o.points_per_dollar);
    p.point_value = micro(o.point_value, "point_value");
    if (!isInt(o.monthly_orders) || o.monthly_orders < 0) throw new ProfitError("monthly_orders", "whole number >= 0");
    if (p.fixed_monthly > 0n && o.monthly_orders === 0) throw new ProfitError("monthly_orders", "needed to spread fixed monthly costs");
    p.monthly_orders = BigInt(o.monthly_orders);
    if (o.discount_mode !== "stack" && o.discount_mode !== "best") throw new ProfitError("discount_mode", "stack or best");
    p.discount_mode = o.discount_mode;
    p.discount_cap = o.discount_cap_pct === null || o.discount_cap_pct === undefined ? null : pct(o.discount_cap_pct, "discount_cap_pct");
    var od = o.order_discount;
    if (od === null || od === undefined) p.order_discount = null;
    else {
      if (typeof od !== "object" || (od.kind !== "pct" && od.kind !== "fixed")) throw new ProfitError("order_discount", "kind must be pct or fixed");
      p.order_discount = [od.kind, od.kind === "pct" ? pct(od.value, "order_discount.value") : money(od.value, "order_discount.value")];
    }
    var g = o.gift;
    if (g === null || g === undefined) p.gift = null;
    else {
      if (typeof g !== "object") throw new ProfitError("gift", "not an object");
      p.gift = {
        material: money(g.material === undefined ? "0" : g.material, "gift.material"),
        labor: money(g.labor === undefined ? "0" : g.labor, "gift.labor"),
        print: money(g.print === undefined ? "0" : g.print, "gift.print"),
        failure: pct(g.failure_pct === undefined ? "0" : g.failure_pct, "gift.failure_pct", 90),
        separate_shipping: money(g.separate_shipping === undefined ? "0" : g.separate_shipping, "gift.separate_shipping")
      };
    }
    return p;
  }

  function sum(arr) { return arr.reduce(function (a, b) { return a + b; }, 0n); }

  function calculate(inp) {
    var p = parse(inp), lines = p.lines, notes = [];
    var paid = lines.filter(function (l) { return !l.free; });
    var gross = sum(paid.map(function (l) { return l.price * l.qty; }));
    var promo = sum(lines.filter(function (l) { return l.free; }).map(function (l) { return l.price * l.qty; }));
    var itemDisc = sum(paid.map(function (l) { return ofPct(l.price * l.qty, l.item_pct); }));
    var od = p.order_discount, orderDisc = 0n, discount;
    function orderOn(base) {
      if (!od) return 0n;
      if (od[0] === "pct") return ofPct(base, od[1]);
      if (od[1] > base) throw new ProfitError("order_discount.value", "fixed discount is larger than the product subtotal");
      return od[1];
    }
    if (p.discount_mode === "stack") { orderDisc = orderOn(gross - itemDisc); discount = itemDisc + orderDisc; }
    else {
      orderDisc = orderOn(gross); discount = itemDisc > orderDisc ? itemDisc : orderDisc;
      if (itemDisc && orderDisc) notes.push("best_discount_only");
    }
    if (p.discount_cap !== null) {
      var cap = ofPct(gross, p.discount_cap);
      if (discount > cap) { discount = cap; notes.push("discount_capped"); }
    }
    var net = gross - discount, shipRev = p.shipping_charged, revenue = net + shipRev;
    var feeBase = revenue + (p.fee_on_tax ? p.tax_collected : 0n);
    var fee = feeBase > 0n ? ofPct(feeBase, p.payment_pct) + p.payment_fixed : 0n;
    var missing = lines.filter(function (l) { return l.unit_cost === null; }).map(function (l) { return l.sku; });
    var unverified = Array.from(new Set(lines.filter(function (l) { return l.cost_status === "draft"; }).map(function (l) { return l.sku; }))).sort();
    var r = {
      currency: "USD", gross_product: gross, discount: discount, item_discount: itemDisc, order_discount: orderDisc,
      net_product_revenue: net, shipping_revenue: shipRev, revenue: revenue, tax_collected_pass_through: p.tax_collected,
      promo_value_free_items: promo, payment_fee: fee, payment_fee_base: feeBase, shipments: Number(p.shipments),
      founders_threshold_met: net >= p.founders_threshold, notes: notes, missing_costs: missing, unverified_costs: unverified,
      target_pct: fmtPct(p.target_pct / 10n)
    };
    if (missing.length) {
      Object.assign(r, { status: "incomplete", contribution: null, margin_pct: null, gross_contribution: null,
        operating_estimate: null, max_gift_budget: null, variable_costs: null });
      return formatted(r);
    }
    var productCost = sum(lines.map(function (l) { return l.unit_cost * l.qty; }));
    var shipCost = p.shipments * p.shipping_cost_per_shipment;
    var giftCost = 0n, g = p.gift;
    if (g) giftCost = divRound((g.material + g.labor + g.print) * 100000n, 100000n - g.failure) + g.separate_shipping;
    var points = (net / 100n) * p.points_per_dollar;
    var reserve = divRound(points * p.point_value, 100n);
    var refund = ofPct(net, p.return_pct);
    var recovered = divRound(productCost * p.return_pct * p.restock_pct, 10000000000n);
    var chargeback = p.chargeback_pct ? ofPct(revenue + p.chargeback_fee, p.chargeback_pct) : 0n;
    var costs = {
      product_cost: productCost, payment_fee: fee, shipping_cost: shipCost, inbound_share: p.inbound_share,
      packaging: p.packaging, duties: p.duties, card_cost: p.card_cost, gift_cost: giftCost, points_reserve: reserve,
      expected_returns: refund - recovered, expected_chargebacks: chargeback, cac: p.cac
    };
    var variable = sum(Object.keys(costs).map(function (k) { return costs[k]; }));
    var contribution = revenue - variable;
    var fixedAlloc = p.monthly_orders > 0n ? divRound(p.fixed_monthly, p.monthly_orders) : 0n;
    var marginBp = revenue > 0n ? divRound(contribution * 10000n, revenue) : null;
    var target = revenue > 0n ? ofPct(revenue, p.target_pct) : null;
    var maxGift = 0n;
    if (revenue > 0n) { maxGift = contribution + giftCost - target; if (maxGift < 0n) maxGift = 0n; }
    var status = revenue <= 0n ? "no_revenue" : contribution < 0n ? "loss" : contribution === 0n ? "breakeven" :
      contribution < target ? "below_target" : "meets_target";
    Object.assign(r, {
      status: status, variable_costs: costs, variable_total: variable, contribution: contribution,
      gross_contribution: net - productCost, margin_pct: marginBp === null ? null : fmtPct(marginBp),
      fixed_allocation: fixedAlloc, operating_estimate: contribution - fixedAlloc, target_contribution: target,
      max_gift_budget: maxGift, points_earned: Number(points), refund_expected: refund, restock_recovered: recovered
    });
    return formatted(r);
  }

  var MONEY_KEYS = ["gross_product", "discount", "item_discount", "order_discount", "net_product_revenue", "shipping_revenue",
    "revenue", "tax_collected_pass_through", "promo_value_free_items", "payment_fee", "payment_fee_base", "contribution",
    "gross_contribution", "variable_total", "fixed_allocation", "operating_estimate", "target_contribution", "max_gift_budget",
    "refund_expected", "restock_recovered"];
  function formatted(r) {
    r.usd = {};
    MONEY_KEYS.forEach(function (k) { if (k in r) r.usd[k] = fmt(r[k]); });
    if (r.variable_costs) {
      r.usd.variable_costs = {};
      Object.keys(r.variable_costs).forEach(function (k) { r.usd.variable_costs[k] = fmt(r.variable_costs[k]); });
    }
    return r;
  }

  function monthly(order, orders, foundersAlready, foundersCap, tiers) {
    foundersAlready = foundersAlready || 0; foundersCap = foundersCap || 100;
    if (!isInt(orders) || orders < 1 || orders > 100000) throw new ProfitError("orders", "whole number 1..100000");
    if (!isInt(foundersAlready) || foundersAlready < 0 || foundersAlready > foundersCap) throw new ProfitError("founders_already", "0.." + foundersCap);
    var one = calculate(order), n = BigInt(orders);
    var out = { orders: orders, per_order: one.usd, status: one.status };
    var founders = one.founders_threshold_met ? Math.min(orders, foundersCap - foundersAlready) : 0;
    out.founders_cards_used = founders; out.founders_left = foundersCap - foundersAlready - founders;
    if (one.contribution === null) { out.contribution_total = null; return out; }
    out.revenue_total = fmt(one.revenue * n);
    out.contribution_total = fmt(one.contribution * n);
    out.operating_total = fmt(one.contribution * n - one.fixed_allocation * n);
    var exposure = 0n;
    out.gift_tiers = (tiers || []).map(function (t) {
      var minNet = money(t.min_net, "gift.min_net"), cost = money(t.cost, "gift.cost");
      var q = one.net_product_revenue >= minNet, gifts = q ? n : 0n;
      if (cost * gifts > exposure) exposure = cost * gifts;
      var after = one.contribution - cost;
      return { name: t.name, qualifies: q, gifts: Number(gifts), gift_total: fmt(cost * gifts),
        margin_after_gift_pct: one.revenue > 0n ? fmtPct(divRound(after * 10000n, one.revenue)) : null, loss_per_order: after < 0n };
    });
    out.max_gift_exposure = fmt(exposure);
    return out;
  }

  var SAMPLE_CATALOG = [
    ["S0102", "Radiant Glow Facial Wash", "single", "15.70", "32"],
    ["A5848", "Peptide Anti-Aging Serum", "single", "15.80", "34"],
    ["A5857", "Vitamin C Serum", "single", "16.60", "36"],
    ["A5861", "Double Hydration Boost Gel + HA", "single", "14.10", "32"],
    ["S0024", "Peptide Ageless AM/PM Cream", "single", "14.60", "34"],
    ["A5817", "Brightening Eye Cream", "single", "13.50", "29"],
    ["A5876", "Pigment Perfecting Serum", "single", "17.40", "39"],
    ["S0143", "Anti-Age Peptide Gift Box", "set", "48.30", "89"],
    ["S0012", "Dark Spot Routine Duo", "set", "27.20", "55"]
  ];

  var api = { calculate: calculate, monthly: monthly, money: money, pct: pct, fmt: fmt, divRound: divRound,
    ProfitError: ProfitError, SAMPLE_CATALOG: SAMPLE_CATALOG };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.ArdoraProfit = api;
})(typeof self !== "undefined" ? self : this);
