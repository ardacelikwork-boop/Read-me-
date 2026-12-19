// Mock analytics rules: consent, idempotent purchase/refund, refund needs purchase, never sends.
const A = require("../web/analytics_mock.js");
let pass = 0, fail = 0; const ok = (c, m) => { if (c) pass++; else { fail++; console.log("FAIL", m); } };
const item = { item_id: "S0102", price: 32, quantity: 1 };
ok(A.track("view_item", { currency: "USD", value: 32, items: [item] }) === "blocked_no_consent", "no consent blocks");
ok(A.queued().length === 0, "nothing queued without consent");
A.setConsent(true);
ok(A.track("view_item", { currency: "USD", value: 32, items: [item] }) === "queued", "view_item queued");
ok(A.track("add_to_cart", { currency: "EUR", value: 32 }) === "rejected_invalid", "currency checked");
ok(A.track("refund", { transaction_id: "T-1", currency: "USD", value: 32 }) === "rejected_no_purchase", "refund needs purchase");
ok(A.track("purchase", { transaction_id: "T-1", currency: "USD", value: 32 }) === "queued", "purchase");
ok(A.track("purchase", { transaction_id: "T-1", currency: "USD", value: 32 }) === "duplicate_ignored", "purchase once");
ok(A.track("refund", { transaction_id: "T-1", currency: "USD", value: 32 }) === "queued", "refund");
ok(A.track("refund", { transaction_id: "T-1", currency: "USD", value: 32 }) === "duplicate_ignored", "refund once");
ok(A.track("purchase", { currency: "USD", value: 1 }) === "rejected_invalid", "purchase needs id");
A.setConsent(false);
ok(A.track("begin_checkout", { currency: "USD", value: 32 }) === "blocked_no_consent", "consent withdrawn");
ok(A.sends === 0, "never sends");
console.log(`analytics mock: ${pass} passed, ${fail} failed`); process.exit(fail ? 1 : 0);
