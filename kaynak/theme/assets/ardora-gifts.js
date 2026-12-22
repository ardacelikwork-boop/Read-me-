/* Ardora Wellness: Gift Atelier cart logic.
   Loaded only when Theme settings > Ardora Gift Atelier > "Gift promotion is live" is on.

   How it works
   - Eligible subtotal = cart lines that are not gifts (final_line_price, after discounts).
   - Gift lines carry the hidden line property _ardora_gift = tier number.
   - When a tier is reached, the gift variant is added (quantity 1). When the order drops
     below a tier, the gift is removed. Quantity of a gift line is always kept at 1.
   - A customer who removes a gift has declined it; it is not re-added this session
     (a "Add my gift" link in the progress bar restores it).
   - SAFETY: the price of a gift must be set to zero by an automatic discount in Shopify.
     If a gift line costs anything after being added, the theme removes it and blocks that
     tier for the session, so a gift can never be sold by mistake.
   - Never runs more than one reconcile at a time; changes it makes do not retrigger it. */
(function () {
  'use strict';
  var cfgEl = document.getElementById('ArdoraGiftConfig');
  if (!cfgEl) return;
  var cfg;
  try {
    cfg = JSON.parse(cfgEl.textContent);
  } catch (e) {
    return;
  }
  var tiers = (cfg.tiers || [])
    .filter(function (t) { return t.variantId && t.threshold > 0; })
    .sort(function (a, b) { return a.threshold - b.threshold; });
  if (!tiers.length) return;

  var ROMAN = { 1: 'I', 2: 'II', 3: 'III' };
  var K_DECLINED = 'ardora_gift_declined';
  var K_LAST = 'ardora_gift_last';
  var K_BLOCKED = 'ardora_gift_blocked';
  var root = (window.Shopify && window.Shopify.routes && window.Shopify.routes.root) || '/';
  var busy = false;
  var again = false;

  // sessionStorage with an in-memory fallback (private modes, sandboxed frames),
  // so declined and blocked gifts are still remembered for this page view.
  var memory = {};
  var store = {
    get: function (k) {
      try {
        var v = JSON.parse(sessionStorage.getItem(k));
        if (v) return v;
      } catch (e) {}
      return memory[k] ? memory[k].slice() : [];
    },
    set: function (k, v) {
      memory[k] = v.slice();
      try { sessionStorage.setItem(k, JSON.stringify(v)); } catch (e) {}
    },
  };
  var events = function () {
    return typeof PUB_SUB_EVENTS !== 'undefined' ? PUB_SUB_EVENTS : null;
  };
  function giftTier(item) {
    return item.properties && item.properties._ardora_gift ? parseInt(item.properties._ardora_gift, 10) : 0;
  }
  function eligibleSubtotal(cart) {
    return cart.items.reduce(function (sum, item) {
      return giftTier(item) ? sum : sum + item.final_line_price;
    }, 0);
  }
  function wonTiers(cart) {
    var sub = eligibleSubtotal(cart);
    var blocked = store.get(K_BLOCKED);
    var won = tiers.filter(function (t) {
      return t.available && sub >= t.threshold && blocked.indexOf(t.tier) === -1;
    });
    if (cfg.mode === 'highest' && won.length) won = [won[won.length - 1]];
    return won.map(function (t) { return t.tier; });
  }
  function request(path, body) {
    var opts = body
      ? { method: 'POST', headers: { 'Content-Type': 'application/json', Accept: 'application/json' }, body: JSON.stringify(body) }
      : { headers: { Accept: 'application/json' } };
    return fetch(root + path, opts).then(function (r) {
      if (!r.ok) throw new Error(path + ' ' + r.status);
      return r.json();
    });
  }

  function reconcile() {
    if (busy) {
      again = true;
      return Promise.resolve();
    }
    busy = true;
    var changed = false;
    var added = [];
    var cart;
    return request('cart.js')
      .then(function (c) {
        cart = c;
        if (cart.item_count === 0) {
          store.set(K_DECLINED, []);
          store.set(K_LAST, []);
        }
        var present = cart.items.map(giftTier).filter(Boolean);
        var won = wonTiers(cart);
        var declined = store.get(K_DECLINED);
        if (cfg.allowDecline) {
          // a gift that was in the cart, is still earned, and is now missing was removed by the customer
          store.get(K_LAST).forEach(function (t) {
            if (present.indexOf(t) === -1 && won.indexOf(t) !== -1 && declined.indexOf(t) === -1) declined.push(t);
          });
          store.set(K_DECLINED, declined);
        }
        var wanted = won.filter(function (t) { return declined.indexOf(t) === -1; });
        var updates = {};
        var seen = {};
        cart.items.forEach(function (item) {
          var t = giftTier(item);
          if (!t) return;
          if (wanted.indexOf(t) === -1 || seen[t]) updates[item.key] = 0;
          else if (item.quantity !== 1) updates[item.key] = 1;
          seen[t] = true;
        });
        var step = Object.keys(updates).length
          ? request('cart/update.js', { updates: updates }).then(function (c2) { cart = c2; changed = true; })
          : Promise.resolve();
        return step.then(function () {
          if (!cfg.autoAdd) return;
          var have = cart.items.map(giftTier).filter(Boolean);
          var toAdd = tiers.filter(function (t) { return wanted.indexOf(t.tier) !== -1 && have.indexOf(t.tier) === -1; });
          if (!toAdd.length) return;
          return request('cart/add.js', {
            items: toAdd.map(function (t) {
              return { id: t.variantId, quantity: 1, properties: { _ardora_gift: String(t.tier) } };
            }),
          })
            .then(function () {
              added = toAdd;
              changed = true;
              return request('cart.js');
            })
            .then(function (c3) { cart = c3; });
        });
      })
      .then(function () {
        // Safety net: never sell a gift. Remove any gift line that is not free.
        var charged = cart.items.filter(function (i) { return giftTier(i) && i.final_line_price > 0; });
        if (!charged.length) return;
        var updates = {};
        var blocked = store.get(K_BLOCKED);
        charged.forEach(function (i) {
          updates[i.key] = 0;
          if (blocked.indexOf(giftTier(i)) === -1) blocked.push(giftTier(i));
        });
        store.set(K_BLOCKED, blocked);
        added = added.filter(function (t) { return blocked.indexOf(t.tier) === -1; });
        if (window.console) console.warn('[Ardora gifts] A gift line was not free and has been removed. Check the automatic discount in Shopify Admin.');
        return request('cart/update.js', { updates: updates }).then(function (c4) { cart = c4; changed = true; });
      })
      .then(function () {
        store.set(K_LAST, cart.items.map(giftTier).filter(Boolean));
        if (changed) refresh(cart);
        if (added.length && cfg.notify) toast(added);
        decorate(cart);
      })
      .catch(function (e) {
        if (window.console) console.warn('[Ardora gifts]', e);
      })
      .then(function () {
        busy = false;
        if (again) {
          again = false;
          return reconcile();
        }
      });
  }

  function refresh(cart) {
    var ev = events();
    if (typeof window.publish === 'function' && ev) window.publish(ev.cartUpdate, { source: 'ardora-gifts', cartData: cart });
    request('?sections=cart-icon-bubble')
      .then(function (s) {
        var el = document.getElementById('cart-icon-bubble');
        if (!el || !s['cart-icon-bubble']) return;
        var doc = new DOMParser().parseFromString(s['cart-icon-bubble'], 'text/html');
        var inner = doc.querySelector('.shopify-section');
        el.innerHTML = inner ? inner.innerHTML : doc.body.innerHTML;
      })
      .catch(function () {});
  }

  function toast(list) {
    var el = document.createElement('div');
    el.className = 'a-gift-toast';
    el.setAttribute('role', 'status');
    var t = list[list.length - 1];
    el.innerHTML = '<strong></strong><span></span>';
    el.querySelector('strong').textContent = 'Gift ' + (ROMAN[t.tier] || t.tier) + ' unlocked';
    el.querySelector('span').textContent = t.title + ' has been added to your bag, complimentary.';
    document.body.appendChild(el);
    requestAnimationFrame(function () { el.classList.add('is-shown'); });
    setTimeout(function () {
      el.classList.remove('is-shown');
      setTimeout(function () { el.remove(); }, 700);
    }, 3600);
  }

  // Offer declined gifts back inside every progress bar.
  function decorate(cart) {
    var declined = store.get(K_DECLINED);
    var won = wonTiers(cart);
    var restorable = declined.filter(function (t) { return won.indexOf(t) !== -1; });
    document.querySelectorAll('[data-ardora-giftbar]').forEach(function (bar) {
      var old = bar.querySelector('.a-giftbar__restore');
      if (old) old.remove();
      if (!restorable.length || !cfg.autoAdd) return;
      var b = document.createElement('button');
      b.type = 'button';
      b.className = 'a-giftbar__restore a-btn a-btn--link';
      b.textContent = 'Add my gift';
      b.addEventListener('click', function () {
        store.set(K_DECLINED, store.get(K_DECLINED).filter(function (t) { return restorable.indexOf(t) === -1; }));
        reconcile();
      });
      bar.appendChild(b);
    });
  }

  window.ArdoraGifts = { reconcile: reconcile, _eligibleSubtotal: eligibleSubtotal, _wonTiers: wonTiers };

  function start() {
    var ev = events();
    if (typeof window.subscribe === 'function' && ev) {
      window.subscribe(ev.cartUpdate, function (event) {
        if (!event || event.source !== 'ardora-gifts') reconcile();
      });
    }
    reconcile();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else start();
})();
