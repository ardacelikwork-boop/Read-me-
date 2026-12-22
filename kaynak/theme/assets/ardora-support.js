/* Ardora Wellness V8.2: support center. Topic tiles preselect the form (also ?kind= in the address). With the support
   service live, the request is posted as JSON to the app proxy and the customer sees a request number; otherwise the
   Shopify contact form is submitted normally. Long digit runs are refused client-side (card numbers never sent). */
(function () {
  if (customElements.get('ardora-support')) return;
  var KINDS = ['where_is_order', 'missing_item', 'missing_gift', 'damaged_item', 'return_request', 'cancel_request', 'lost_card', 'stolen_card', 'wrong_card', 'phone_change', 'other'];
  var DIGITS = /(?:\d[ -]?){12,}/;

  class ArdoraSupport extends HTMLElement {
    connectedCallback() {
      this.form = this.querySelector('[data-support-form]');
      if (!this.form) return;
      this.kind = this.form.querySelector('[data-field-kind]');
      this.msg = this.form.querySelector('[data-msg]');
      var self = this;
      this.querySelectorAll('[data-kind]').forEach(function (t) {
        t.addEventListener('click', function () {
          self.select(t.dataset.kind, t.hasAttribute('data-human'));
          self.querySelectorAll('[data-kind]').forEach(function (x) { x.setAttribute('aria-pressed', String(x === t)); });
          self.form.scrollIntoView({ behavior: 'smooth', block: 'start' });
          self.kind.focus({ preventScroll: true });
        });
      });
      var q = new URLSearchParams(location.search).get('kind');
      if (q && KINDS.indexOf(q) > -1) this.select(q, false);
      this.form.addEventListener('submit', this.submit.bind(this));
      var lookup = this.querySelector('[data-lookup]');
      if (lookup) lookup.addEventListener('submit', this.lookup.bind(this));
    }
    select(kind, human) {
      if (KINDS.indexOf(kind) > -1) this.kind.value = kind;
      if (human) this.form.querySelector('[data-field-human]').checked = true;
    }
    submit(e) {
      var body = this.form.querySelector('[data-field-body]').value;
      if (DIGITS.test(body)) {
        e.preventDefault();
        this.msg.textContent = 'Please remove long numbers such as card or activation numbers from your message.';
        return;
      }
      if (!this.hasAttribute('data-live')) return; /* Shopify contact form */
      e.preventDefault();
      var self = this, data = {
        kind: this.kind.value,
        order: this.form.querySelector('[data-field-order]').value.replace(/[^0-9A-Za-z#-]/g, ''),
        message: body,
        photo_link: this.form.querySelector('[data-field-photo]').value,
        human: this.form.querySelector('[data-field-human]').checked
      };
      this.msg.textContent = 'Sending...';
      fetch(this.dataset.endpoint, { method: 'POST', headers: { 'Content-Type': 'application/json', Accept: 'application/json' }, credentials: 'same-origin', body: JSON.stringify(data) })
        .then(function (r) { return r.json().then(function (j) { return { ok: r.ok, j: j }; }); })
        .then(function (res) {
          self.msg.textContent = '';
          if (!res.ok) { self.msg.textContent = res.j.message || 'We could not send your request. Please try again.'; return; }
          var p = document.createElement('span');
          p.textContent = 'Your request number: ';
          var b = document.createElement('strong');
          b.textContent = res.j.number;
          self.msg.appendChild(p); self.msg.appendChild(b);
          self.form.querySelector('[data-field-body]').value = '';
        })
        .catch(function () { self.msg.textContent = 'We could not send your request. Please try again.'; });
    }
    lookup(e) {
      e.preventDefault();
      var f = e.target, out = f.querySelector('[data-lookup-msg]');
      var n = f.number.value.trim().toUpperCase();
      if (!/^ARD-[A-Z2-9]{6}$/.test(n)) { out.textContent = 'Please enter a request number like ARD-7K2QXM.'; return; }
      fetch(this.dataset.endpoint + '/ticket?number=' + encodeURIComponent(n), { credentials: 'same-origin', headers: { Accept: 'application/json' } })
        .then(function (r) { return r.json(); })
        .then(function (j) { out.textContent = j.status ? 'Status: ' + j.status.replace(/_/g, ' ') : (j.message || 'Request not found.'); })
        .catch(function () { out.textContent = 'Please try again.'; });
    }
  }
  customElements.define('ardora-support', ArdoraSupport);
})();
