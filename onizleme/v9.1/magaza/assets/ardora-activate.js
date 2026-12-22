/*
  Ardora Wellness V8: <ardora-activate>. Talks to the Founders service via the app proxy only:
    POST {endpoint}/start   {number, phone}        -> {sms_sent, phone_last2} | {error, message}
    POST {endpoint}/confirm {number, phone, code}  -> {activated, number}     | {error, message}
  Every error text comes from the server (same text for every mismatch). Inputs are cleared after success.
  Nothing is stored in the browser.
*/
(function () {
  if (customElements.get('ardora-activate')) return;
  var reduce = function () { return window.matchMedia('(prefers-reduced-motion: reduce)').matches; };
  function digits(v) { return (v || '').replace(/\D/g, ''); }
  function group(v) { return digits(v).slice(0, 16).replace(/(\d{4})(?=\d)/g, '$1 '); }

  customElements.define('ardora-activate', class extends HTMLElement {
    connectedCallback() {
      this.f1 = this.querySelector('form[data-step="1"]');
      this.f2 = this.querySelector('form[data-step="2"]');
      this.done = this.querySelector('[data-step="3"]');
      if (!this.f1) return;
      var self = this, num = this.f1.elements.number;
      num.addEventListener('input', function () {
        var pos = num.selectionStart, before = num.value.length;
        num.value = group(num.value);
        try { num.setSelectionRange(pos + (num.value.length - before), pos + (num.value.length - before)); } catch (e) {}
      });
      this.f1.addEventListener('submit', function (e) { e.preventDefault(); self.start(); });
      this.f2.addEventListener('submit', function (e) { e.preventDefault(); self.confirm(); });
      this.f2.querySelector('[data-back]').addEventListener('click', function () { self.step(1); });
    }
    msg(form, text) {
      var m = form.querySelector('[data-msg]');
      m.textContent = text || '';
      m.classList.toggle('is-error', !!text);
    }
    step(n) {
      this.f1.hidden = n !== 1; this.f2.hidden = n !== 2; this.done.hidden = n !== 3;
      this.querySelectorAll('.a-activate__steps li').forEach(function (li, i) {
        li.classList.toggle('is-done', i + 1 < n);
        if (i + 1 === n) li.setAttribute('aria-current', 'step'); else li.removeAttribute('aria-current');
      });
      var target = n === 1 ? this.f1.elements.number : n === 2 ? this.f2.elements.code : this.done;
      if (target) target.focus();
    }
    post(path, body, form) {
      var btn = form.querySelector('button[type="submit"]');
      btn.disabled = true; btn.setAttribute('aria-busy', 'true');
      return fetch(this.dataset.endpoint + path, {
        method: 'POST', credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json', 'Accept': 'application/json' },
        body: JSON.stringify(body)
      }).then(function (r) { return r.json().catch(function () { return { error: 'unavailable' }; }); })
        .catch(function () { return { error: 'unavailable' }; })
        .then(function (j) { btn.disabled = false; btn.removeAttribute('aria-busy'); return j; });
    }
    start() {
      var n = digits(this.f1.elements.number.value), p = this.f1.elements.phone.value.trim(), self = this;
      if (!/^0\d{15}$/.test(n)) return this.msg(this.f1, 'Enter the 16 digits from the back of your card.');
      if (digits(p).length < 10) return this.msg(this.f1, 'Enter your verified US mobile number.');
      this.msg(this.f1, '');
      this.post('/start', { number: n, phone: p }, this.f1).then(function (j) {
        if (!j || !j.sms_sent) return self.msg(self.f1, (j && j.message) || 'Something went wrong. Please try again later.');
        self.f2.querySelector('[data-sent]').textContent = 'We sent a code to your number ending in ' + String(j.phone_last2 || '').replace(/\D/g, '') + '.';
        self.step(2);
      });
    }
    confirm() {
      var c = digits(this.f2.elements.code.value), self = this;
      if (c.length !== 6) return this.msg(this.f2, 'Enter the 6-digit code.');
      this.msg(this.f2, '');
      this.post('/confirm', { number: digits(this.f1.elements.number.value), phone: this.f1.elements.phone.value.trim(), code: c }, this.f2).then(function (j) {
        if (!j || !j.activated) return self.msg(self.f2, (j && j.message) || 'Something went wrong. Please try again later.');
        self.f1.reset(); self.f2.reset();
        self.querySelector('[data-welcome-no]').textContent = String(j.number || '').replace(/[^0-9/]/g, '');
        self.step(3);
        if (!reduce()) self.done.classList.add('is-on');
      });
    }
  });
})();
