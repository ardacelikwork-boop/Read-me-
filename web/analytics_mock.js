/* Mock analytics (V8.7). Keeps events in memory only; never sends anything. Rules checked by tests:
   - no consent -> event is held ("blocked_no_consent"), nothing queued;
   - purchase / refund are idempotent per transaction_id (second one -> "duplicate_ignored");
   - refund without a recorded purchase -> "rejected_no_purchase";
   - events need currency USD and a numeric value where GA4 expects one. */
(function (root) {
  "use strict";
  var consent = false, events = [], seen = {};
  var NEEDS_VALUE = {view_item: 1, add_to_cart: 1, begin_checkout: 1, purchase: 1, refund: 1};
  function track(name, params) {
    params = params || {};
    var e = {name: name, params: params, result: "queued"};
    if (!consent) e.result = "blocked_no_consent";
    else if (NEEDS_VALUE[name] && (params.currency !== "USD" || typeof params.value !== "number")) e.result = "rejected_invalid";
    else if (name === "purchase" || name === "refund") {
      var id = params.transaction_id;
      if (!id) e.result = "rejected_invalid";
      else if (seen[name + ":" + id]) e.result = "duplicate_ignored";
      else if (name === "refund" && !seen["purchase:" + id]) e.result = "rejected_no_purchase";
      else seen[name + ":" + id] = 1;
    }
    events.push(e);
    return e.result;
  }
  var api = {
    track: track, setConsent: function (v) { consent = !!v; }, log: function () { return events.slice(); },
    queued: function () { return events.filter(function (e) { return e.result === "queued"; }); },
    reset: function () { consent = false; events = []; seen = {}; }, sends: 0
  };
  if (typeof module !== "undefined" && module.exports) module.exports = api; else root.ArdoraAnalyticsMock = api;
})(typeof self !== "undefined" ? self : this);
