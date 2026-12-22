/* Ardora V9.1 static preview: replaces the Shopify cart with ready-made bag states. Not part of the theme. */
(function () {
  'use strict';
  var KEY = 'ardora-preview-bag';
  var waiting = null;
  window.ardoraPreviewBag = function (all) { if (waiting) waiting(all); waiting = null; };
  function read() { try { return JSON.parse(localStorage.getItem(KEY)) || null; } catch (e) { return null; } }
  function save(b) { try { if (b) localStorage.setItem(KEY, JSON.stringify(b)); else localStorage.removeItem(KEY); } catch (e) { /* private mode */ } }
  function load(bag) {
    return new Promise(function (ok) {
      waiting = function (all) { ok(all[bag ? bag.qty : 0]); };
      var s = document.createElement('script');
      s.src = bag ? 'bag/' + Number(bag.id) + '.js' : 'bag/empty.js';
      document.head.appendChild(s);
    });
  }
  function sections(s) {
    return { 'cart-drawer': s.drawer, 'cart-icon-bubble': s.bubble, 'cart-live-region-text': s.live, 'template--1__cart-items': s.items, 'template--1__cart-footer': s.footer };
  }
  function answer(body, status) { return new Response(JSON.stringify(body), { status: status || 200, headers: { 'Content-Type': 'application/json' } }); }
  var real = window.fetch;
  window.fetch = function (url, opt) {
    var u = String(url && url.url ? url.url : url);
    var m = u.match(/\/?cart(?:\/(add|change|update|clear))?(?:\.js)?(?:\?|$)/);
    if (!m) return /^\/|search\/suggest/.test(u) ? Promise.resolve(new Response('', { status: 404 })) : real.apply(this, arguments);
    var body = (opt && opt.body) || {};
    var data = body instanceof FormData ? Object.fromEntries(body.entries()) : typeof body === 'string' ? (body[0] === '{' ? JSON.parse(body) : Object.fromEntries(new URLSearchParams(body))) : body;
    var bag = read();
    if (m[1] === 'add') {
      if (data.items && data.items.length > 1) return Promise.resolve(answer({ status: 422, message: 'Preview', description: 'This preview bag holds one kind of product at a time.' }, 422));
      var item = data.items ? data.items[0] : data;
      var id = String(item.id);
      var qty = Number(item.quantity || 1) + (bag && bag.id === id ? bag.qty : 0);
      bag = { id: id, qty: Math.min(4, qty) };
    } else if (m[1] === 'change') bag = bag && Number(data.quantity) > 0 ? { id: bag.id, qty: Math.min(4, Number(data.quantity)) } : null;
    else if (m[1] === 'clear') bag = null;
    save(bag);
    return load(bag).then(function (s) {
      var out = Object.assign({}, s.cart, { sections: sections(s) });
      if (m[1] === 'add') Object.assign(out, s.cart.items[0]);
      if (/section_id=cart-drawer/.test(u)) return new Response(s.drawer);
      if (/section_id=main-cart-items/.test(u)) return new Response(s.items);
      return answer(out);
    });
  };
  document.addEventListener('click', function (e) {
    var a = e.target.closest && e.target.closest('[data-preview-closed]');
    if (a) e.preventDefault();
  }, true);
  document.addEventListener('submit', function (e) { if (!e.defaultPrevented) e.preventDefault(); });
  document.addEventListener('DOMContentLoaded', function () {
    if (!read()) return;
    load(read()).then(function (s) {
      var put = function (html, sel) {
        var from = new DOMParser().parseFromString(html, 'text/html').querySelector(sel);
        var to = document.querySelector(sel);
        if (from && to) to.replaceWith(document.importNode(from, true));
      };
      put(s.drawer, 'cart-drawer');
      var b = document.getElementById('cart-icon-bubble');
      if (b) b.innerHTML = new DOMParser().parseFromString(s.bubble, 'text/html').querySelector('.shopify-section').innerHTML;
      if (document.getElementById('main-cart-footer')) { put(s.items, 'cart-items'); put(s.footer, '#main-cart-footer'); }
    });
  });
})();
