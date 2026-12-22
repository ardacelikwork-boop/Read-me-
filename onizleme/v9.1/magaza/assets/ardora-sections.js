/* Ardora Wellness: section components (no dependencies).
   - <ardora-video>           lazy, muted autoplay when visible, desktop/mobile source, play/pause
   - <ardora-tabs>            accessible tabs (both panels visible without JS)
   - <ardora-founders-card>   pointer tilt + light reflection
   - <ardora-founders-box>    box opening toggle
   - <ardora-ritual-builder>  choose N products, add together to the cart
   - <ardora-sticky-atc>      mobile sticky Add to bag (submits the main product form)
   - [data-ardora-quick-add]  card quick add into the cart drawer
   All motion is skipped for prefers-reduced-motion and Animation intensity "Off". */
(function () {
  'use strict';

  var reduceMotion = function () {
    return (
      (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) ||
      document.body.classList.contains('ardora-motion--off')
    );
  };
  // Sense declares PUB_SUB_EVENTS with const (global lexical scope, not a window property).
  var events = function () {
    return typeof PUB_SUB_EVENTS !== 'undefined' ? PUB_SUB_EVENTS : null;
  };
  var root = (window.Shopify && window.Shopify.routes && window.Shopify.routes.root) || '/';

  /* ------------------------------------------------------------------ cart helpers */
  function cartDrawer() {
    return document.querySelector('cart-drawer');
  }
  function addItems(items) {
    var drawer = cartDrawer();
    var body = { items: items };
    if (drawer) {
      body.sections = 'cart-drawer,cart-icon-bubble';
      body.sections_url = window.location.pathname;
    }
    return fetch(root + 'cart/add.js', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
      body: JSON.stringify(body),
    }).then(function (r) {
      return r.json().then(function (data) {
        if (!r.ok || data.status) {
          var err = new Error(data.description || data.message || 'Could not add to bag');
          err.data = data;
          throw err;
        }
        return data;
      });
    });
  }
  function showCart(data) {
    var drawer = cartDrawer();
    if (drawer && data && data.sections && typeof drawer.renderContents === 'function') {
      drawer.renderContents(data);
    } else {
      window.location.href = root + 'cart';
      return;
    }
    if (typeof window.publish === 'function' && events()) {
      window.publish(events().cartUpdate, { source: 'ardora', cartData: data });
    }
  }
  /* Anonymous custom events for Shopify Customer Events (web pixels). No personal data; consent is applied by Shopify. */
  function track(name, data) {
    try {
      if (window.Shopify && window.Shopify.analytics && window.Shopify.analytics.publish) window.Shopify.analytics.publish('ardora:' + name, data || {});
    } catch (e) { /* analytics must never break the store */ }
  }
  window.ArdoraCart = { addItems: addItems, showCart: showCart };

  /* ------------------------------------------------------------------ video */
  if (!customElements.get('ardora-video')) {
    customElements.define(
      'ardora-video',
      class extends HTMLElement {
        connectedCallback() {
          this.video = this.querySelector('video');
          if (!this.video) return;
          this.toggle = this.querySelector('.a-video__toggle');
          this.autoplay = this.dataset.autoplay === 'true' && !reduceMotion();
          this.userPaused = !this.autoplay;
          if (this.toggle) {
            this.toggle.hidden = false;
            this.toggle.addEventListener('click', this.onToggle.bind(this));
          }
          this.sync();
          this.observer = new IntersectionObserver(this.onView.bind(this), { rootMargin: '200px 0px' });
          this.observer.observe(this);
        }
        disconnectedCallback() {
          if (this.observer) this.observer.disconnect();
        }
        load() {
          if (this.video.src) return;
          var mobile = window.matchMedia('(max-width: 749px)').matches;
          this.video.src = (mobile && this.video.dataset.srcMobile) || this.video.dataset.srcDesktop;
          this.video.preload = 'auto';
        }
        play() {
          this.load();
          var self = this;
          var p = this.video.play();
          if (p && p.catch) {
            p.then(function () {
              self.classList.add('is-playing');
              self.sync();
            }).catch(function () {
              self.userPaused = true;
              self.sync();
            });
          } else {
            this.classList.add('is-playing');
          }
          this.sync();
        }
        pause() {
          this.video.pause();
          this.sync();
        }
        onView(entries) {
          var entry = entries[0];
          this.visible = entry.isIntersecting;
          if (this.visible && !this.userPaused) this.play();
          else if (!this.visible && !this.video.paused) this.pause();
        }
        onToggle() {
          if (this.video.paused) {
            this.userPaused = false;
            this.play();
          } else {
            this.userPaused = true;
            this.pause();
          }
        }
        sync() {
          if (!this.toggle) return;
          var playing = !this.video.paused;
          this.toggle.setAttribute('aria-pressed', String(!playing));
          this.toggle.classList.toggle('is-paused', !playing);
          var label = this.toggle.querySelector('.a-video__toggle-label');
          if (label) label.textContent = playing ? 'Pause film' : 'Play film';
        }
      }
    );
  }

  /* ------------------------------------------------------------------ tabs */
  if (!customElements.get('ardora-tabs')) {
    customElements.define(
      'ardora-tabs',
      class extends HTMLElement {
        connectedCallback() {
          this.tabs = Array.prototype.slice.call(this.querySelectorAll('[role="tab"]'));
          if (!this.tabs.length) return;
          this.classList.add('is-ready');
          var self = this;
          this.tabs.forEach(function (tab, i) {
            tab.addEventListener('click', function () {
              self.select(i, false);
            });
            tab.addEventListener('keydown', function (e) {
              var n = self.tabs.length;
              if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
                e.preventDefault();
                self.select((i + (e.key === 'ArrowRight' ? 1 : n - 1)) % n, true);
              } else if (e.key === 'Home') {
                e.preventDefault();
                self.select(0, true);
              } else if (e.key === 'End') {
                e.preventDefault();
                self.select(n - 1, true);
              }
            });
          });
          var current = this.tabs.findIndex(function (t) {
            return t.getAttribute('aria-selected') === 'true';
          });
          this.select(current < 0 ? 0 : current, false);
        }
        select(index, focus) {
          var self = this;
          this.tabs.forEach(function (tab, i) {
            var on = i === index;
            tab.setAttribute('aria-selected', String(on));
            tab.tabIndex = on ? 0 : -1;
            var panel = self.querySelector('#' + tab.getAttribute('aria-controls'));
            if (panel) panel.hidden = !on;
            if (on && focus) tab.focus();
          });
        }
      }
    );
  }

  /* ------------------------------------------------------------------ founders card */
  if (!customElements.get('ardora-founders-card')) {
    customElements.define(
      'ardora-founders-card',
      class extends HTMLElement {
        connectedCallback() {
          this.card = this.querySelector('.a-fcard');
          if (!this.card || this.hasAttribute('data-static') || reduceMotion()) return;
          if (!window.matchMedia('(hover: hover) and (pointer: fine)').matches) {
            this.classList.add('is-touch');
            return;
          }
          this.onMove = this.onMove.bind(this);
          this.onLeave = this.onLeave.bind(this);
          this.addEventListener('pointermove', this.onMove);
          this.addEventListener('pointerleave', this.onLeave);
        }
        onMove(e) {
          var r = this.card.getBoundingClientRect();
          var x = (e.clientX - r.left) / r.width;
          var y = (e.clientY - r.top) / r.height;
          var card = this.card;
          if (this.raf) cancelAnimationFrame(this.raf);
          this.raf = requestAnimationFrame(function () {
            card.style.transform = 'rotateY(' + ((x - 0.5) * 14).toFixed(2) + 'deg) rotateX(' + ((0.5 - y) * 10).toFixed(2) + 'deg)';
            card.style.setProperty('--gx', (x * 100).toFixed(1) + '%');
            card.style.setProperty('--gy', (y * 100).toFixed(1) + '%');
          });
        }
        onLeave() {
          this.card.style.transform = '';
        }
      }
    );
  }

  /* ------------------------------------------------------------------ founders box */
  if (!customElements.get('ardora-founders-box')) {
    customElements.define(
      'ardora-founders-box',
      class extends HTMLElement {
        connectedCallback() {
          this.button = this.querySelector('.a-fbox__toggle');
          if (!this.button) return;
          this.classList.add('is-ready');
          this.button.addEventListener('click', this.toggle.bind(this));
        }
        toggle() {
          var open = !this.classList.contains('is-open');
          this.classList.toggle('is-open', open);
          this.button.setAttribute('aria-pressed', String(open));
          this.button.querySelector('[data-open-label]').hidden = open;
          this.button.querySelector('[data-close-label]').hidden = !open;
        }
      }
    );
  }

  /* ------------------------------------------------------------------ ritual builder */
  if (!customElements.get('ardora-ritual-builder')) {
    customElements.define(
      'ardora-ritual-builder',
      class extends HTMLElement {
        connectedCallback() {
          this.pick = parseInt(this.dataset.pick, 10) || 3;
          this.inputs = Array.prototype.slice.call(this.querySelectorAll('input[type="checkbox"]'));
          this.countEl = this.querySelector('[data-count]');
          this.totalEl = this.querySelector('[data-total]');
          this.pickedEl = this.querySelector('[data-picked]');
          this.addBtn = this.querySelector('[data-add]');
          this.msg = this.querySelector('[data-msg]');
          try {
            this.fmt = new Intl.NumberFormat(this.dataset.locale || undefined, { style: 'currency', currency: this.dataset.currency || 'USD' });
          } catch (e) {
            this.fmt = { format: function (v) { return v.toFixed(2); } };
          }
          this.addEventListener('change', this.update.bind(this));
          // a new pick clears an earlier error message
          this.addEventListener('change', function (ev) {
            if (ev.target && this.msg && this.msg.dataset.kind === 'error') {
              this.msg.dataset.kind = '';
              this.msg.className = 'a-form-msg';
              this.msg.textContent = '';
            }
          }.bind(this), true);
          if (this.addBtn) this.addBtn.addEventListener('click', this.add.bind(this));
          this.update();
        }
        selected() {
          return this.inputs.filter(function (i) { return i.checked && !i.disabled; });
        }
        update(e) {
          // Keep the customer's earlier picks: an extra tick beyond the limit is undone.
          if (e && e.target && e.target.checked && this.selected().length > this.pick) {
            e.target.checked = false;
            if (this.msg) {
              this.msg.dataset.kind = 'limit';
              this.msg.className = 'a-form-msg';
              this.msg.textContent = 'You can choose ' + this.pick + '. Remove one to swap.';
            }
            return;
          }
          var sel = this.selected();
          var full = sel.length >= this.pick;
          this.inputs.forEach(function (i) {
            if (!i.checked) i.closest('label').classList.toggle('is-locked', full);
            i.closest('label').classList.toggle('is-picked', i.checked);
          }, this);
          var total = sel.reduce(function (s, i) { return s + (parseInt(i.dataset.price, 10) || 0); }, 0);
          if (this.countEl) this.countEl.textContent = sel.length;
          if (this.totalEl) this.totalEl.textContent = this.fmt.format(total / 100);
          if (this.pickedEl) {
            this.pickedEl.innerHTML = '';
            var self = this;
            sel.forEach(function (i) {
              var li = document.createElement('li');
              var b = document.createElement('button');
              b.type = 'button';
              b.className = 'a-chip';
              b.textContent = i.dataset.title + ' ×';
              b.setAttribute('aria-label', 'Remove ' + i.dataset.title);
              b.addEventListener('click', function () {
                i.checked = false;
                self.update();
                i.focus();
              });
              li.appendChild(b);
              self.pickedEl.appendChild(li);
            });
          }
          if (sel.length > this.pick) {
            sel[sel.length - 1].checked = false;
            return this.update();
          }
          if (this.addBtn) this.addBtn.disabled = sel.length !== this.pick;
          if (this.msg && this.msg.dataset.kind !== 'error' && !full) {
            this.msg.textContent = '';
            this.msg.dataset.kind = '';
          }
        }
        add() {
          var sel = this.selected();
          if (sel.length !== this.pick || this.busy) return;
          this.busy = true;
          this.addBtn.setAttribute('aria-busy', 'true');
          var label = this.dataset.setLabel || 'Ritual set';
          var setId = 'R' + Date.now().toString(36).toUpperCase();
          var items = sel.map(function (i) {
            var props = {};
            props[label] = setId;
            return { id: parseInt(i.value, 10), quantity: 1, properties: props };
          });
          var self = this;
          addItems(items)
            .then(function (data) {
              self.inputs.forEach(function (i) { i.checked = false; });
              self.update();
              track('ritual_added', { item_count: items.length });
              showCart(data);
            })
            .catch(function (err) {
              self.msg.dataset.kind = 'error';
              self.msg.className = 'a-form-msg a-form-msg--error';
              self.msg.textContent = (err && err.message) || 'Could not add your ritual. Please try again.';
            })
            .then(function () {
              self.busy = false;
              self.addBtn.removeAttribute('aria-busy');
            });
        }
      }
    );
  }

  /* ------------------------------------------------------------------ sticky add to cart */
  if (!customElements.get('ardora-sticky-atc')) {
    customElements.define(
      'ardora-sticky-atc',
      class extends HTMLElement {
        connectedCallback() {
          this.form = document.querySelector('product-info product-form form[action*="/cart/add"]') || document.querySelector('product-form form[action*="/cart/add"]');
          if (!this.form) return;
          this.mainButton = this.form.querySelector('[type="submit"]');
          this.button = this.querySelector('[data-sticky-add]');
          this.priceEl = this.querySelector('[data-price]');
          this.hidden = false;
          var self = this;
          this.observer = new IntersectionObserver(function (entries) {
            var e = entries[0];
            var past = !e.isIntersecting && e.boundingClientRect.top < 0;
            self.classList.toggle('is-visible', past);
          });
          this.observer.observe(this.mainButton || this.form);
          this.button.addEventListener('click', function () {
            if (self.mainButton && !self.mainButton.disabled) {
              self.mainButton.click();
            } else {
              self.form.scrollIntoView({ behavior: reduceMotion() ? 'auto' : 'smooth', block: 'center' });
            }
          });
          if (typeof window.subscribe === 'function' && events()) {
            this.unsub = window.subscribe(events().variantChange, function (event) {
              var v = event && event.data && event.data.variant;
              if (!v) return;
              self.button.disabled = !v.available;
              self.button.querySelector('[data-label-add]').hidden = !v.available;
              self.button.querySelector('[data-label-soldout]').hidden = !!v.available;
              var priceSource = document.querySelector('product-info .price-item--last, product-info .price__regular .price-item');
              if (priceSource && self.priceEl) self.priceEl.textContent = priceSource.textContent.trim();
            });
          }
        }
        disconnectedCallback() {
          if (this.observer) this.observer.disconnect();
          if (this.unsub) this.unsub();
        }
      }
    );
  }

  /* ------------------------------------------------------------------ quick add */
  document.addEventListener('submit', function (e) {
    var form = e.target;
    if (!form.matches || !form.matches('[data-ardora-quick-add]') || !cartDrawer()) return;
    e.preventDefault();
    var btn = form.querySelector('[type="submit"]');
    if (btn.getAttribute('aria-busy') === 'true') return;
    btn.setAttribute('aria-busy', 'true');
    addItems([{ id: parseInt(form.elements.id.value, 10), quantity: 1 }])
      .then(showCart)
      .catch(function (err) {
        btn.textContent = (err && err.message) || 'Unavailable';
        btn.disabled = true;
      })
      .then(function () {
        btn.removeAttribute('aria-busy');
      });
  });
})();
