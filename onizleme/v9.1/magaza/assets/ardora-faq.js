/* Ardora Wellness: FAQ search + category filter (V8). No dependencies; works without JS (all answers stay visible). */
(function () {
  if (customElements.get('ardora-faq')) return;
  customElements.define('ardora-faq', class extends HTMLElement {
    connectedCallback() {
      var root = this.closest('section') || document;
      this.items = Array.prototype.slice.call(root.querySelectorAll('[data-faq-item]'));
      this.input = this.querySelector('[data-faq-search]');
      this.count = this.querySelector('[data-faq-count]');
      this.empty = root.querySelector('[data-faq-empty]');
      this.cat = 'all';
      var self = this, t = 0;
      this.input.addEventListener('input', function () { clearTimeout(t); t = setTimeout(function () { self.apply(); }, 120); });
      this.querySelectorAll('[data-faq-cat]').forEach(function (b) {
        b.addEventListener('click', function () {
          self.cat = b.getAttribute('data-faq-cat');
          self.querySelectorAll('[data-faq-cat]').forEach(function (x) { x.setAttribute('aria-pressed', String(x === b)); });
          self.apply();
        });
      });
      var hash = (location.hash || '').replace('#faq-', '');
      var pre = hash && this.querySelector('[data-faq-cat="' + hash.replace(/[^a-z]/g, '') + '"]');
      if (pre) pre.click(); else this.apply();
    }
    apply() {
      var q = (this.input.value || '').trim().toLowerCase();
      var words = q ? q.split(/\s+/) : [];
      var shown = 0, cat = this.cat;
      this.items.forEach(function (el) {
        var text = el.textContent.toLowerCase();
        var ok = (cat === 'all' || el.getAttribute('data-cat') === cat) && words.every(function (w) { return text.indexOf(w) !== -1; });
        el.hidden = !ok;
        if (ok) shown++;
        if (ok && words.length && !el.open && shown <= 3) el.open = true;
      });
      if (this.empty) this.empty.hidden = shown !== 0;
      if (this.count) this.count.textContent = shown + (shown === 1 ? ' question' : ' questions');
    }
  });
})();
