/*
  Ardora Wellness V8: favorites (wishlist), recently viewed, compare. Device-local (localStorage) only:
  no account data, no personal data, nothing leaves the browser. Product details are read from Shopify's own
  storefront endpoints (/products/<handle>.js and the Section Rendering API) so prices are always live.
*/
(function () {
  if (window.ArdoraShopper) return;
  var KEYS = { save: 'ardora:favorites', recent: 'ardora:recent', compare: 'ardora:compare' };
  var MAX = { save: 50, recent: 12, compare: 3 };
  var HANDLE = /^[a-z0-9][a-z0-9-]{0,254}$/;

  function read(kind) {
    try {
      var v = JSON.parse(localStorage.getItem(KEYS[kind]) || '[]');
      return Array.isArray(v) ? v.filter(function (h) { return typeof h === 'string' && HANDLE.test(h); }) : [];
    } catch (e) { return []; }
  }
  function write(kind, list) {
    try { localStorage.setItem(KEYS[kind], JSON.stringify(list.slice(0, MAX[kind]))); } catch (e) { /* private mode */ }
    document.dispatchEvent(new CustomEvent('ardora:shopper', { detail: { kind: kind, list: read(kind) } }));
  }
  function has(kind, h) { return read(kind).indexOf(h) !== -1; }
  function toggle(kind, h) {
    if (!HANDLE.test(h)) return false;
    var l = read(kind), i = l.indexOf(h);
    if (i === -1) {
      if (kind === 'compare' && l.length >= MAX.compare) { announce('You can compare up to ' + MAX.compare + ' products.'); return false; }
      l.unshift(h);
    } else { l.splice(i, 1); }
    write(kind, l);
    return i === -1;
  }
  function seen(h) {
    if (!HANDLE.test(h)) return;
    var l = read('recent').filter(function (x) { return x !== h; });
    l.unshift(h);
    write('recent', l);
  }
  var live;
  function announce(msg) {
    if (!live) {
      live = document.createElement('div');
      live.className = 'visually-hidden';
      live.setAttribute('role', 'status');
      live.setAttribute('aria-live', 'polite');
      document.body.appendChild(live);
    }
    live.textContent = '';
    setTimeout(function () { live.textContent = msg; }, 30);
  }
  function sync(root) {
    (root || document).querySelectorAll('[data-ardora-save],[data-ardora-compare]').forEach(function (b) {
      var kind = b.hasAttribute('data-ardora-save') ? 'save' : 'compare';
      var h = b.getAttribute(kind === 'save' ? 'data-ardora-save' : 'data-ardora-compare');
      var on = has(kind, h);
      b.setAttribute('aria-pressed', String(on));
      var label = b.querySelector('[data-label]');
      if (label) label.textContent = on ? b.getAttribute('data-on') : b.getAttribute('data-off');
    });
    document.querySelectorAll('[data-ardora-count]').forEach(function (el) {
      var n = read(el.getAttribute('data-ardora-count')).length;
      el.textContent = n ? String(n) : '';
      el.hidden = !n;
    });
  }
  document.addEventListener('click', function (e) {
    var b = e.target.closest && e.target.closest('[data-ardora-save],[data-ardora-compare]');
    if (!b) return;
    e.preventDefault();
    var kind = b.hasAttribute('data-ardora-save') ? 'save' : 'compare';
    var h = b.getAttribute(kind === 'save' ? 'data-ardora-save' : 'data-ardora-compare');
    var title = b.getAttribute('data-title') || 'Product';
    var added = toggle(kind, h);
    announce(title + (added ? (kind === 'save' ? ' saved to favorites.' : ' added to compare.') : (kind === 'save' ? ' removed from favorites.' : ' removed from compare.')));
    sync();
  });
  document.addEventListener('ardora:shopper', function () { sync(); });
  window.addEventListener('storage', function () { sync(); });
  document.addEventListener('DOMContentLoaded', function () {
    var cur = document.querySelector('[data-ardora-seen]');
    if (cur) seen(cur.getAttribute('data-ardora-seen'));
    sync();
  });

  function money(cents) {
    var fmt = (window.Shopify && Shopify.currency && Shopify.currency.active) || 'USD';
    try { return new Intl.NumberFormat(document.documentElement.lang || 'en-US', { style: 'currency', currency: fmt }).format(cents / 100); }
    catch (e) { return '$' + (cents / 100).toFixed(2); }
  }
  function fetchProduct(h) {
    var root = (window.Shopify && Shopify.routes && Shopify.routes.root) || '/';
    return fetch(root + 'products/' + encodeURIComponent(h) + '.js', { credentials: 'same-origin' })
      .then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; });
  }
  window.ArdoraShopper = { read: read, toggle: toggle, seen: seen, has: has, sync: sync, money: money, fetchProduct: fetchProduct, MAX: MAX };
})();

/* <ardora-saved-list kind="save|recent"> renders product cards from the local list; textContent only (no HTML injection). */
(function () {
  if (customElements.get('ardora-saved-list')) return;
  customElements.define('ardora-saved-list', class extends HTMLElement {
    connectedCallback() {
      var self = this;
      this.render();
      document.addEventListener('ardora:shopper', function (e) { if (e.detail.kind === self.getAttribute('kind')) self.render(); });
    }
    render() {
      var S = window.ArdoraShopper, self = this, kind = this.getAttribute('kind');
      var list = S.read(kind), grid = this.querySelector('[data-grid]'), empty = this.querySelector('[data-empty]');
      var exclude = this.getAttribute('exclude');
      list = list.filter(function (h) { return h !== exclude; }).slice(0, parseInt(this.getAttribute('limit') || '12', 10));
      grid.innerHTML = '';
      empty.hidden = list.length !== 0;
      this.hidden = !list.length && this.hasAttribute('hide-empty');
      list.forEach(function (h) {
        S.fetchProduct(h).then(function (p) {
          if (!p) return;
          var a = document.createElement('article'); a.className = 'a-card a-saved__card';
          var media = document.createElement('a'); media.className = 'a-card__media a-media a-ratio-portrait'; media.href = p.url;
          if (p.featured_image) {
            var img = document.createElement('img');
            img.src = p.featured_image + (p.featured_image.indexOf('?') === -1 ? '?' : '&') + 'width=600';
            img.alt = p.title; img.loading = 'lazy'; img.width = 600; img.height = 750;
            media.appendChild(img);
          } else { var ph = document.createElement('div'); ph.className = 'a-placeholder'; ph.textContent = 'Photo coming soon'; media.appendChild(ph); }
          var body = document.createElement('div'); body.className = 'a-card__body';
          var t = document.createElement('h3'); t.className = 'a-card__title';
          var l = document.createElement('a'); l.href = p.url; l.textContent = p.title; t.appendChild(l);
          var pr = document.createElement('p'); pr.className = 'a-card__price'; pr.textContent = (p.price_varies ? 'From ' : '') + S.money(p.price);
          body.appendChild(t); body.appendChild(pr);
          a.appendChild(media); a.appendChild(body);
          if (!p.available) { var s = document.createElement('span'); s.className = 'a-card__badge'; s.textContent = 'Sold out'; media.appendChild(s); }
          if (kind === 'save') {
            var rm = document.createElement('button'); rm.type = 'button'; rm.className = 'a-btn a-btn--link a-saved__remove';
            rm.setAttribute('data-ardora-save', h); rm.setAttribute('data-title', p.title); rm.textContent = 'Remove';
            a.appendChild(rm);
          }
          grid.appendChild(a);
        });
      });
    }
  });
})();

/* <ardora-compare> renders up to 3 products side by side with the Section Rendering API (live data, server-rendered, escaped by Liquid). */
(function () {
  if (customElements.get('ardora-compare')) return;
  customElements.define('ardora-compare', class extends HTMLElement {
    connectedCallback() {
      var self = this;
      this.render();
      document.addEventListener('ardora:shopper', function (e) { if (e.detail.kind === 'compare') self.render(); });
    }
    render() {
      var S = window.ArdoraShopper, list = S.read('compare'), grid = this.querySelector('[data-grid]'), empty = this.querySelector('[data-empty]');
      var root = (window.Shopify && Shopify.routes && Shopify.routes.root) || '/';
      grid.innerHTML = '';
      grid.style.setProperty('--a-cols', String(Math.max(list.length, 1)));
      empty.hidden = list.length !== 0;
      list.forEach(function (h) {
        var cell = document.createElement('div'); cell.className = 'a-compare__col'; grid.appendChild(cell);
        fetch(root + 'products/' + encodeURIComponent(h) + '?section_id=ardora-compare-row', { credentials: 'same-origin' })
          .then(function (r) { return r.ok ? r.text() : ''; })
          .then(function (html) {
            var doc = new DOMParser().parseFromString(html, 'text/html');
            var col = doc.querySelector('[data-compare-col]');
            if (col) cell.appendChild(document.importNode(col, true)); else cell.remove();
          });
      });
    }
  });
})();
