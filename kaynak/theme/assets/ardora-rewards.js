/*
  Ardora Wellness V8.1: <ardora-rewards>. GET {endpoint} -> {tier:{tier,spend_30d,to_next,progress,next_tier}, rewards:[{id,kind,title}],
  blocked: null|card_not_activated|membership_not_final|phone_not_verified|claimed_this_month, next_reward_in_s, history:[...]};
  POST {endpoint}/claim {campaign_id} -> {code?|revealed?, status, ships_with_min_order?} or {error, message}.
  The server decides everything (one reward per month, activated card, limits); this file only shows the answer.
  All text is inserted with textContent. In the editor sample mode only the countdown and the box animation run.
*/
(function () {
  if (customElements.get('ardora-rewards')) return;
  var reduce = function () { return window.matchMedia('(prefers-reduced-motion: reduce)').matches; };
  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
  function nextFirst() { var d = new Date(); return new Date(d.getFullYear(), d.getMonth() + 1, 1).getTime(); }

  customElements.define('ardora-rewards', class extends HTMLElement {
    connectedCallback() {
      this.until = nextFirst();
      this.tick();
      var self = this;
      this.timer = setInterval(function () { self.tick(); }, 30000);
      var box = this.querySelector('[data-mbox]');
      if (this.hasAttribute('data-sample')) { if (box) { box.hidden = false; this.bindBox(box, null); } return; }
      this.load();
    }
    disconnectedCallback() { clearInterval(this.timer); }
    tick() {
      var s = Math.max(0, Math.floor((this.until - Date.now()) / 1000));
      var set = function (sel, v) { var n = this.querySelector(sel); if (n) n.textContent = String(v).padStart(2, '0'); }.bind(this);
      set('[data-d]', Math.floor(s / 86400)); set('[data-h]', Math.floor(s % 86400 / 3600)); set('[data-m]', Math.floor(s % 3600 / 60));
    }
    load() {
      var self = this;
      fetch(this.dataset.endpoint, { credentials: 'same-origin', headers: { Accept: 'application/json' } })
        .then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; })
        .then(function (j) { if (j) self.render(j); });
    }
    render(j) {
      var t = j.tier || {};
      var name = (t.tier || 'member'); name = name.charAt(0).toUpperCase() + name.slice(1);
      this.querySelector('[data-tier]').textContent = name;
      var p = Math.max(0, Math.min(1, Number(t.progress) || 0));
      this.querySelector('.a-tier').style.setProperty('--p', String(p));
      this.querySelector('[data-bar]').setAttribute('aria-valuenow', String(Math.round(p * 100)));
      this.querySelector('[data-next]').textContent = t.next_tier ? ('$' + Number(t.to_next || 0).toFixed(2) + ' more in eligible purchases within 30 days to reach ' + t.next_tier.charAt(0).toUpperCase() + t.next_tier.slice(1) + '.') : 'You are in our highest tier.';
      if (j.next_reward_in_s) this.until = Date.now() + j.next_reward_in_s * 1000;
      this.tick();
      var list = this.querySelector('[data-list]'), self = this, mystery = null;
      list.textContent = '';
      (j.rewards || []).forEach(function (r) {
        if (r.kind === 'mystery_gift') { mystery = r; return; }
        var li = el('li', 'a-rewards__item'), info = el('span');
        info.appendChild(el('strong', null, r.title));
        var b = el('button', 'a-btn a-btn--outline', 'Claim'); b.type = 'button';
        b.addEventListener('click', function () { self.claim(r, b, li); });
        li.appendChild(info); li.appendChild(b); list.appendChild(li);
      });
      var empty = this.querySelector('[data-empty]'), why = j.blocked && this.dataset['blocked' + j.blocked.replace(/(^|_)([a-z])/g, function (m, a, c) { return c.toUpperCase(); })];
      if (why) empty.textContent = why;
      empty.hidden = (j.rewards || []).length !== 0;
      var act = this.querySelector('[data-activate-link]');
      if (act) act.hidden = j.blocked !== 'card_not_activated';
      var box = this.querySelector('[data-mbox]');
      if (box && mystery) { box.hidden = false; this.bindBox(box, mystery); }
      var h = this.querySelector('[data-history]'); h.textContent = '';
      (j.history || []).slice(-12).reverse().forEach(function (x) {
        h.appendChild(el('li', 'a-rewards__item', new Date(x.at * 1000).toLocaleDateString() + ' \u00b7 ' + (x.title || x.event)));
      });
    }
    claim(r, btn, li) {
      btn.disabled = true;
      var list = this.querySelector('[data-list]');
      return fetch(this.dataset.endpoint + '/claim', { method: 'POST', credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json', Accept: 'application/json' }, body: JSON.stringify({ campaign_id: r.id }) })
        .then(function (x) { return x.json().catch(function () { return {}; }); }).catch(function () { return {}; })
        .then(function (j) {
          if (!li) return j;
          var note = el('span', 'a-small');
          var ships = 'Ships with your next order' + (j.ships_with_min_order ? ' of $' + Number(j.ships_with_min_order).toFixed(0) + ' or more' : '') + ' this month.';
          note.textContent = j.code ? ('Your code: ' + j.code + ' (one use, this month)') : j.status === 'waiting_for_order' ? ships : (j.message || 'Please try again later.');
          if (j.claim_id) list.querySelectorAll('button').forEach(function (b) { if (b !== btn) b.disabled = true; });
          btn.replaceWith(note);
          return j;
        });
    }
    bindBox(box, reward) {
      var btn = box.querySelector('[data-mbox-open]'), text = box.querySelector('[data-mbox-text]'), self = this;
      btn.addEventListener('click', function () {
        if (box.classList.contains('is-open')) return;
        var open = function (msg) {
          box.classList.add('is-open');
          setTimeout(function () { text.textContent = msg; }, reduce() ? 0 : 900);
        };
        if (!reward) return open('Sample: the gift name appears here after the reveal.');
        btn.disabled = true;
        self.claim(reward, btn, null).then(function (j) {
          open(j && j.revealed ? ('You revealed: ' + j.revealed + '. It ships with your next order this month.') : ((j && j.message) || 'Please try again later.'));
        });
      });
    }
  });
})();
