/*
  Ardora Wellness: <ardora-member-card>
  - opening animation (once per session by default)
  - 3D tilt + holographic foil following the pointer; on touch, a gentle drag tilts the card
  - flip to the card back: masked membership number, 'Not a payment card', activation state (V8: no QR)
  Display only: membership is decided on the server.
*/
(function () {
  if (customElements.get('ardora-member-card')) return;
  var reduce = function () { return window.matchMedia('(prefers-reduced-motion: reduce)').matches; };

  customElements.define('ardora-member-card', class extends HTMLElement {
    connectedCallback() {
      this.inner = this.querySelector('.a-mcard__inner');
      this.front = this.querySelector('.a-mcard__front');
      this.reveal();
      this.bindTilt();
      var btn = this.parentElement && this.parentElement.querySelector('[data-flip]');
      if (btn) btn.addEventListener('click', this.flip.bind(this, btn));
    }

    reveal() {
      var mode = this.dataset.reveal || 'once';
      if (mode === 'off' || reduce()) return;
      var key = 'ardora-member-card-revealed';
      try {
        if (mode === 'once' && sessionStorage.getItem(key)) return;
        sessionStorage.setItem(key, '1');
      } catch (e) { /* storage unavailable: still animate */ }
      this.classList.add('is-revealing');
      var self = this;
      setTimeout(function () { self.classList.remove('is-revealing'); }, 1700);
    }

    bindTilt() {
      if (this.closest('.a-founders--static') || reduce()) return;
      var self = this, raf = 0, startX = 0, startY = 0, touching = false;
      var apply = function (x, y) {
        if (raf) cancelAnimationFrame(raf);
        raf = requestAnimationFrame(function () {
          if (self.classList.contains('is-flipped')) return;
          self.front.style.transform = 'rotateY(' + (x * 16).toFixed(2) + 'deg) rotateX(' + (-y * 11).toFixed(2) + 'deg)';
          self.front.style.setProperty('--hx', x.toFixed(3));
          self.front.style.setProperty('--hy', y.toFixed(3));
          self.front.style.setProperty('--gx', ((x + 0.5) * 100).toFixed(1) + '%');
          self.front.style.setProperty('--gy', ((y + 0.5) * 100).toFixed(1) + '%');
        });
      };
      var reset = function () { self.front.style.transform = ''; self.front.style.setProperty('--hx', 0); self.front.style.setProperty('--hy', 0); };
      this.addEventListener('pointermove', function (e) {
        var r = self.front.getBoundingClientRect();
        if (e.pointerType === 'mouse') {
          apply((e.clientX - r.left) / r.width - 0.5, (e.clientY - r.top) / r.height - 0.5);
        } else if (touching) {
          apply(Math.max(-0.5, Math.min(0.5, (e.clientX - startX) / r.width)), Math.max(-0.5, Math.min(0.5, (e.clientY - startY) / r.height)));
        }
      });
      this.addEventListener('pointerdown', function (e) {
        if (e.pointerType === 'mouse') return;
        touching = true; startX = e.clientX; startY = e.clientY; self.classList.add('is-touching');
      });
      ['pointerup', 'pointercancel', 'pointerleave'].forEach(function (t) {
        self.addEventListener(t, function () { touching = false; self.classList.remove('is-touching'); reset(); });
      });
    }

    flip(btn) {
      this.classList.remove('is-revealing'); // the opening animation must not hold the card on its front
      var on = !this.classList.contains('is-flipped');
      this.front.style.transform = '';
      this.classList.toggle('is-flipped', on);
      this.querySelector('.a-mcard__back').setAttribute('aria-hidden', String(!on));
      this.front.setAttribute('aria-hidden', String(on));
      btn.setAttribute('aria-pressed', String(on));
      btn.textContent = on ? 'Show card front' : 'Show card back';
    }
  });
})();
