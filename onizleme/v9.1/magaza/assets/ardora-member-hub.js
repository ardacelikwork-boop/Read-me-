/* Ardora Wellness V8.2: member panel. Countdown to the 1st (store time zone), reward expiry date, mystery box opening,
   milestone unlock animation when the panel scrolls into view. No network calls; all text set with textContent. */
(function () {
  if (customElements.get('ardora-member-hub')) return;

  function partsIn(tz, date) {
    var f = new Intl.DateTimeFormat('en-US', { timeZone: tz, year: 'numeric', month: 'numeric', day: 'numeric', hour: 'numeric', minute: 'numeric', second: 'numeric', hourCycle: 'h23' });
    var o = {};
    f.formatToParts(date).forEach(function (p) { o[p.type] = +p.value; });
    return o;
  }
  /* midnight on the 1st of next month in tz, as a Date (works across DST: offset taken at that instant) */
  function nextMonthStart(tz, now) {
    var p = partsIn(tz, now);
    var y = p.month === 12 ? p.year + 1 : p.year, m = p.month === 12 ? 1 : p.month + 1;
    var guess = Date.UTC(y, m - 1, 1, 0, 0, 0);
    var q = partsIn(tz, new Date(guess));
    var asUtc = Date.UTC(q.year, q.month - 1, q.day, q.hour, q.minute, q.second);
    return new Date(guess - (asUtc - guess));
  }

  class ArdoraMemberHub extends HTMLElement {
    connectedCallback() {
      var tz = this.dataset.tz || 'America/Los_Angeles';
      try { new Intl.DateTimeFormat('en-US', { timeZone: tz }); } catch (e) { tz = 'America/Los_Angeles'; }
      this.tz = tz;
      this.reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      this.countdown();
      this.box();
      this.unlock();
    }
    disconnectedCallback() { clearInterval(this.timer); }

    countdown() {
      var cd = this.querySelector('[data-countdown]');
      if (!cd) return;
      var end = nextMonthStart(this.tz, new Date());
      var last = new Date(end.getTime() - 60000);
      var exp = this.querySelector('[data-expiry-date]');
      if (exp) exp.textContent = new Intl.DateTimeFormat('en-US', { timeZone: this.tz, month: 'long', day: 'numeric', hour: 'numeric', minute: '2-digit', timeZoneName: 'short' }).format(last);
      var d = cd.querySelector('[data-d]'), h = cd.querySelector('[data-h]'), m = cd.querySelector('[data-m]');
      function tick() {
        var s = Math.max(0, Math.floor((end - Date.now()) / 1000));
        d.textContent = String(Math.floor(s / 86400));
        h.textContent = String(Math.floor(s % 86400 / 3600)).padStart(2, '0');
        m.textContent = String(Math.floor(s % 3600 / 60)).padStart(2, '0');
      }
      tick();
      this.timer = setInterval(tick, 30000);
    }

    box() {
      var box = this.querySelector('[data-mbox]');
      if (!box) return;
      var btn = box.querySelector('[data-mbox-open]'), text = box.querySelector('[data-mbox-text]');
      btn.addEventListener('click', function () {
        if (box.classList.contains('is-open')) return;
        box.classList.add('is-open');
        btn.setAttribute('aria-expanded', 'true');
        setTimeout(function () { text.textContent = text.dataset.reveal || ''; }, this.reduce ? 0 : 700);
      }.bind(this));
    }

    unlock() {
      var section = this.closest('.a-hub') || this;
      var steps = Array.prototype.slice.call(this.querySelectorAll('[data-unlocked]'));
      var run = function () {
        section.classList.add('is-in');
        steps.forEach(function (el, i) { setTimeout(function () { el.classList.add('is-unlocked'); }, this.reduce ? 0 : 250 * i); }, this);
      }.bind(this);
      if (this.hasAttribute('data-sample')) steps = Array.prototype.slice.call(this.querySelectorAll('[data-unlock]')).slice(0, 1);
      if (!('IntersectionObserver' in window) || this.reduce) return run();
      var io = new IntersectionObserver(function (es) {
        if (es.some(function (e) { return e.isIntersecting; })) { io.disconnect(); run(); }
      }, { threshold: 0.2 });
      io.observe(this.querySelector('[data-unlock]') || this);
    }
  }
  customElements.define('ardora-member-hub', ArdoraMemberHub);
  window.ArdoraMemberHubTime = { nextMonthStart: nextMonthStart };
})();
