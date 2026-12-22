/* Ardora Wellness V8.3: Ritual Collection builder.
   Tap a piece, then a square on the 6 x 4 tray; Rotate / Remove / Clear; arrow keys move the selected piece.
   The same layout rules as the Founders service (collection.validate_layout): owned pieces only, each once, inside the
   tray, no overlap, rotation in 90 degree steps. The service checks again when the arrangement is saved.
   Network: only the app proxy (data-endpoint) and only when data-live is set. All text is set with textContent. */
(function () {
  if (customElements.get('ardora-ritual-collection')) return;

  var PLACEABLE = { owned: 1, on_the_way: 1 };
  var HOW = { purchases: 'Unlocks with purchases', mystery_box: 'Found in a monthly mystery box', gift: 'Given as a gift' };

  function validate(layout, sizes, grid) {
    grid = grid || [6, 4];
    var seen = {}, cells = {};
    for (var i = 0; i < layout.length; i++) {
      var it = layout[i];
      if (!it || typeof it !== 'object') return 'bad_item';
      var x = Number(it.x), y = Number(it.y), rot = Number(it.rot || 0);
      if (!Number.isInteger(x) || !Number.isInteger(y) || !Number.isInteger(rot)) return 'bad_item';
      if (rot % 90) return 'bad_rotation';
      if (!Object.prototype.hasOwnProperty.call(sizes, it.code)) return 'unknown_or_not_owned:' + it.code;
      if (seen[it.code]) return 'duplicate:' + it.code;
      seen[it.code] = 1;
      var w = sizes[it.code][0], h = sizes[it.code][1];
      if (((rot % 180) + 180) % 180 === 90) { var t = w; w = h; h = t; }
      if (x < 0 || y < 0 || x + w > grid[0] || y + h > grid[1]) return 'outside_tray:' + it.code;
      for (var cx = x; cx < x + w; cx++) for (var cy = y; cy < y + h; cy++) {
        if (cells[cx + ',' + cy]) return 'overlap:' + it.code;
        cells[cx + ',' + cy] = 1;
      }
    }
    return null;
  }

  var MESSAGES = {
    outside_tray: 'That piece does not fit there; it would go past the edge of the tray.',
    overlap: 'That spot is taken by another piece.',
    duplicate: 'Each piece can be placed once.',
    unknown_or_not_owned: 'Only pieces in your collection can be placed.',
    bad_item: 'That arrangement could not be read.',
    bad_rotation: 'Pieces turn in quarter steps.'
  };
  function explain(problem) { return MESSAGES[String(problem).split(':')[0]] || 'That arrangement does not fit.'; }

  class ArdoraRitualCollection extends HTMLElement {
    connectedCallback() {
      this.grid = this.querySelector('[data-rc-grid]');
      if (!this.grid) return;
      this.status = this.querySelector('[data-rc-status]');
      this.endpoint = (this.dataset.endpoint || '/apps/founders').replace(/\/$/, '');
      this.selected = null;
      this.layout = [];
      this.pieces = [];
      this.dims = [6, 4];
      this.wire();
      if (this.hasAttribute('data-sample')) {
        var el = this.querySelector('[data-rc-sample]');
        try { this.load(JSON.parse(el.textContent)); } catch (e) { this.say('Sample data could not be read.'); }
      } else if (this.hasAttribute('data-live')) {
        this.fetchData();
      }
    }

    say(text) { if (this.status) this.status.textContent = text; }

    request(path, body) {
      var opts = { credentials: 'same-origin', headers: { Accept: 'application/json' } };
      if (body) { opts.method = 'POST'; opts.headers['Content-Type'] = 'application/json'; opts.body = JSON.stringify(body); }
      return fetch(this.endpoint + path, opts).then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (j) { return { ok: r.ok, status: r.status, body: j }; });
      });
    }

    fetchData() {
      this.say('Loading your collection…');
      return this.request('/collection').then(function (res) {
        if (!res.ok) { this.say(res.status === 401 ? 'Please log in to see your collection.' : 'Your collection could not be loaded. Please try again later.'); return; }
        this.load(res.body);
        this.say('');
      }.bind(this)).catch(function () { this.say('Your collection could not be loaded. Please try again later.'); }.bind(this));
    }

    load(data) {
      this.pieces = Array.isArray(data.pieces) ? data.pieces : [];
      this.dims = Array.isArray(data.grid) && data.grid.length === 2 ? data.grid : [6, 4];
      var sizes = this.sizes();
      this.layout = (Array.isArray(data.layout) ? data.layout : []).filter(function (it) { return sizes[it.code]; });
      if (validate(this.layout, sizes, this.dims)) this.layout = [];   // never show a broken saved layout
      this.selected = null;
      this.render();
    }

    sizes() {
      var out = {};
      this.pieces.forEach(function (p) { if (PLACEABLE[p.state]) out[p.code] = [p.w, p.h]; });
      return out;
    }
    piece(code) { return this.pieces.filter(function (p) { return p.code === code; })[0]; }
    placed(code) { return this.layout.filter(function (it) { return it.code === code; })[0]; }

    tryLayout(next, okText) {
      var problem = validate(next, this.sizes(), this.dims);
      if (problem) { this.say(explain(problem)); return false; }
      this.layout = next;
      this.dirty = true;
      this.render();
      this.say(okText || '');
      return true;
    }

    placeAt(x, y) {
      if (!this.selected) { this.say('First choose one of your pieces.'); return; }
      var cur = this.placed(this.selected);
      var next = this.layout.filter(function (it) { return it.code !== this.selected; }, this);
      next.push({ code: this.selected, x: x, y: y, rot: cur ? cur.rot : 0 });
      this.tryLayout(next, this.piece(this.selected).name + ' placed.');
    }
    rotate() {
      var cur = this.placed(this.selected);
      if (!cur) return;
      var next = this.layout.map(function (it) { return it.code === cur.code ? { code: it.code, x: it.x, y: it.y, rot: ((it.rot || 0) + 90) % 360 } : it; });
      this.tryLayout(next, 'Rotated.');
    }
    move(dx, dy) {
      var cur = this.placed(this.selected);
      if (!cur) return;
      var next = this.layout.map(function (it) { return it.code === cur.code ? { code: it.code, x: it.x + dx, y: it.y + dy, rot: it.rot } : it; });
      this.tryLayout(next, '');
    }
    remove() {
      if (!this.placed(this.selected)) return;
      this.tryLayout(this.layout.filter(function (it) { return it.code !== this.selected; }, this), 'Removed from the tray.');
    }

    save() {
      if (this.hasAttribute('data-sample')) { this.say('Saving is off in the theme editor.'); return; }
      var btn = this.querySelector('[data-rc-save]');
      btn.disabled = true;
      this.say('Saving…');
      this.request('/collection/layout', { layout: this.layout }).then(function (res) {
        btn.disabled = false;
        if (res.ok) { this.dirty = false; this.say('Arrangement saved.'); }
        else this.say(res.body && res.body.message ? res.body.message : 'The arrangement could not be saved.');
      }.bind(this)).catch(function () { btn.disabled = false; this.say('The arrangement could not be saved. Please try again.'); }.bind(this));
    }

    answer(code, accept) {
      if (this.hasAttribute('data-sample')) { this.say('Sample only: in the store this asks the service.'); return; }
      this.request(accept ? '/collection/accept' : '/collection/decline', { code: code }).then(function (res) {
        if (!res.ok) { this.say(res.body && res.body.message ? res.body.message : 'Please try again later.'); return; }
        var waiting = res.body && res.body.waiting;
        return this.fetchData().then(function () {
          this.say(accept ? (waiting ? 'Thank you. This piece is being made; we will reserve it as soon as it is ready.' : 'Added. It ships with your next eligible order.') : 'Noted. You can still find it in a future box.');
        }.bind(this));
      }.bind(this)).catch(function () { this.say('Please try again later.'); }.bind(this));
    }

    wire() {
      var q = this.querySelector.bind(this);
      q('[data-rc-rotate]').addEventListener('click', this.rotate.bind(this));
      q('[data-rc-remove]').addEventListener('click', this.remove.bind(this));
      q('[data-rc-clear]').addEventListener('click', function () { this.tryLayout([], 'Tray cleared.'); }.bind(this));
      q('[data-rc-save]').addEventListener('click', this.save.bind(this));
      this.grid.addEventListener('keydown', function (e) {
        var d = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
        if (d && this.selected && this.placed(this.selected) && e.target.closest('[data-rc-piece]')) { e.preventDefault(); this.move(d[0], d[1]); }
        else if ((e.key === 'r' || e.key === 'R') && this.selected) { this.rotate(); }
      }.bind(this));
    }

    select(code) {
      this.selected = this.selected === code ? null : code;
      this.render();
      if (this.selected) this.say(this.piece(code).name + ' selected. ' + (this.placed(code) ? 'Use the arrow keys or tap a square to move it.' : 'Tap a square on the tray.'));
    }

    render() {
      var W = this.dims[0], H = this.dims[1];
      var g = this.grid;
      g.textContent = '';
      g.style.setProperty('--cols', W);
      g.style.setProperty('--rows', H);
      for (var y = 0; y < H; y++) for (var x = 0; x < W; x++) {
        var c = document.createElement('button');
        c.type = 'button';
        c.className = 'a-rc__cell';
        c.style.gridColumn = String(x + 1);
        c.style.gridRow = String(y + 1);
        c.setAttribute('aria-label', 'Square ' + (x + 1) + ', row ' + (y + 1));
        c.addEventListener('click', this.placeAt.bind(this, x, y));
        g.appendChild(c);
      }
      this.layout.forEach(function (it) {
        var p = this.piece(it.code);
        var w = p.w, h = p.h;
        if ((it.rot || 0) % 180 === 90) { var t = w; w = h; h = t; }
        var b = document.createElement('button');
        b.type = 'button';
        b.className = 'a-rc__placed a-rc__type--' + String(p.type || 'base').replace(/[^a-z_]/g, '') + (this.selected === it.code ? ' is-selected' : '') + (p.state === 'on_the_way' ? ' is-coming' : '');
        b.style.gridColumn = (it.x + 1) + ' / span ' + w;
        b.style.gridRow = (it.y + 1) + ' / span ' + h;
        b.dataset.rcPiece = it.code;
        b.setAttribute('aria-pressed', this.selected === it.code ? 'true' : 'false');
        b.textContent = p.name;
        b.addEventListener('click', this.select.bind(this, it.code));
        g.appendChild(b);
      }, this);
      if (this.selected) {
        var sel = g.querySelector('[data-rc-piece="' + CSS.escape(this.selected) + '"]');
        if (sel && document.activeElement && this.contains(document.activeElement)) sel.focus();
      }
      this.renderLists();
      var on = this.selected && this.placed(this.selected);
      this.querySelector('[data-rc-rotate]').disabled = !on;
      this.querySelector('[data-rc-remove]').disabled = !on;
    }

    renderLists() {
      var own = this.querySelector('[data-rc-owned]'), off = this.querySelector('[data-rc-offered]'), lock = this.querySelector('[data-rc-locked]');
      [own, off, lock].forEach(function (l) { l.textContent = ''; });
      var offered = 0;
      this.pieces.forEach(function (p) {
        var li = document.createElement('li');
        li.className = 'a-rc__item a-rc__type--' + String(p.type || 'base').replace(/[^a-z_]/g, '');
        var name = document.createElement('span');
        name.className = 'a-rc__name';
        name.textContent = p.name;
        var meta = document.createElement('small');
        if (PLACEABLE[p.state]) {
          var b = document.createElement('button');
          b.type = 'button';
          b.className = 'a-rc__pick' + (this.selected === p.code ? ' is-selected' : '');
          b.setAttribute('aria-pressed', this.selected === p.code ? 'true' : 'false');
          b.appendChild(name);
          meta.textContent = (p.state === 'on_the_way' ? 'On the way' : 'In your collection') + (this.placed(p.code) ? ' · on the tray' : '');
          b.appendChild(meta);
          b.addEventListener('click', this.select.bind(this, p.code));
          li.appendChild(b);
          own.appendChild(li);
        } else if (p.state === 'offered') {
          offered++;
          li.appendChild(name);
          meta.textContent = HOW[p.how] || '';
          li.appendChild(meta);
          var row = document.createElement('span');
          row.className = 'a-rc__actions';
          var yes = document.createElement('button'), no = document.createElement('button');
          yes.type = no.type = 'button';
          yes.className = 'a-btn a-btn--gold';
          no.className = 'a-btn a-btn--link';
          yes.textContent = 'Add to my collection';
          no.textContent = 'No thanks';
          yes.addEventListener('click', this.answer.bind(this, p.code, true));
          no.addEventListener('click', this.answer.bind(this, p.code, false));
          row.appendChild(yes);
          row.appendChild(no);
          li.appendChild(row);
          off.appendChild(li);
        } else {
          li.appendChild(name);
          meta.textContent = p.remaining != null ? '$' + Number(p.remaining).toFixed(2).replace(/\.00$/, '') + ' more in purchases to unlock' : (HOW[p.how] || 'Locked');
          li.appendChild(meta);
          lock.appendChild(li);
        }
      }, this);
      var h = this.querySelector('[data-rc-offered-h]');
      if (h) h.hidden = offered === 0;
      if (!own.children.length) {
        var e = document.createElement('li');
        e.className = 'a-small';
        e.textContent = 'Your first piece unlocks with your purchases.';
        own.appendChild(e);
      }
    }
  }
  customElements.define('ardora-ritual-collection', ArdoraRitualCollection);
  window.ArdoraRitualCollection = { validate: validate };
})();
