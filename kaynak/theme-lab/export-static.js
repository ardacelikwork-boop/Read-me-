// Exports the running V9.1 emulator as a clickable static site.   node export-static.js https://localhost:9191 OUT_DIR
'use strict';
process.env.NODE_TLS_REJECT_UNAUTHORIZED = '0'; // the local emulator uses its own certificate; nothing else is fetched
const fs = require('fs'), path = require('path'), http2 = require('http2');
const [,, BASE, OUT] = process.argv; const HOST = BASE.replace('https:', '');
if (!/^https:\/\/localhost:\d+$/.test(BASE)) throw new Error('local emulator only');
const s = http2.connect(BASE, { rejectUnauthorized: false });
const get = (p, h) => new Promise((ok, no) => { const r = s.request(Object.assign({ ':path': p }, h)); let st; const c = []; r.on('response', (x) => { st = x; }); r.on('data', (d) => c.push(d)); r.on('end', () => ok({ status: st[':status'], type: st['content-type'], body: Buffer.concat(c) })); r.on('error', no); r.end(); });
const file = (p) => (p === '/' ? 'index.html' : p.replace(/^\//, '').replace(/\//g, '-') + '.html');
const files = new Map();
const local = (raw) => { // asset or picture URL -> local file, two picture sizes are enough here
  const u = new URL(raw.replace(/&amp;/g, '&'), BASE); const n = path.basename(u.pathname); let to, from = u.pathname + u.search;
  if (/\/files\//.test(u.pathname)) { const w = Number(u.searchParams.get('width') || 1500) <= 600 ? 533 : 1100; to = `img/${n.replace(/\.\w+$/, '')}-${w}.webp`; from = `${u.pathname}?v=1&width=${w}`; } else to = 'assets/' + n;
  files.set(to, from); return to; };
const known = new Set(); const js = (o) => `ardoraPreviewBag(${JSON.stringify(o).replace(/(\\n)(\s|\\n)+/g, '\\n').replace(/<\/script/gi, '<\\/script')});\n`;
const rewrite = (h) => h.replace(/(?:https?:)?\/\/localhost:\d+(\/cdn\/shop\/[^"'\s)<>\\,]+)/g, (m, p) => local(p)).replace(/(["'( ])(\/cdn\/shop\/[^"'\s)<>\\,]+)/g, (m, a, p) => a + local(p))
  .replace(/\b(href|action)="(\/[^"]*)"/g, (m, a, p) => { const [q, hash] = p.split('#'); const u = q.split('?')[0]; if (a === 'action') return m; return known.has(u) ? `href="${file(u)}${hash ? '#' + hash : ''}"` : 'href="#" data-preview-closed'; })
  .replace(/https:\/\/localhost:\d+/g, 'https://DOMAIN-NOT-SET').replace(/\/\/localhost:\d+/g, '//DOMAIN-NOT-SET');
(async () => {
  fs.rmSync(OUT, { recursive: true, force: true }); ['assets', 'img', 'bag'].forEach((d) => fs.mkdirSync(path.join(OUT, d), { recursive: true }));
  const sm = (await get('/sitemap.xml')).body.toString(); const pages = [...sm.matchAll(/<loc>([^<]+)</g)].map((m) => new URL(m[1]).pathname);
  [...pages, '/cart', '/pages/saved', '/pages/activate-card', '/pages/founders-card', '/pages/track-order'].forEach((p) => known.add(p));
  for (const p of known) { const r = await get(p, { 'accept-encoding': 'identity' }); if (r.status !== 200) throw new Error(p + ' ' + r.status);
    let h = rewrite(r.body.toString()); h = h.replace(/\n\s+/g, '\n').replace('<head>', '<head><script src="preview.js"></script>').replace('</title>', p === '/' ? '</title><meta name="claude:search" content="Clickable preview of the Ardora Wellness skincare storefront, theme V9.1. Black, champagne gold and ivory pages with a short cinematic logo intro, product and collection pages, and a bag with a free shipping progress line. Bottle pictures are test images and prices are temporary.">' : '</title>').replace(/<\/body>/, '<p class="ardora-preview-note" style="margin:0;padding:12px 16px;background:#0e0d0c;color:#d7b98a;font:14px/1.5 sans-serif;text-align:center">Preview of theme V9.1. Bottle pictures are test images, prices are temporary, the bag holds one kind of product at a time, checkout, search and accounts are closed.</p></body>'); fs.writeFileSync(path.join(OUT, file(p)), h); }
  const variants = []; for (const p of pages.filter((x) => x.startsWith('/products/'))) { const h = (await get(p, { 'accept-encoding': 'identity' })).body.toString(); variants.push(h.match(/name="id"[^>]*value="(\d+)"/)[1]); }
  for (const v of variants) { const all = {}; for (const q of [0, 1, 2, 3, 4]) { if (q === 0 && v !== variants[0]) continue; const c = { cookie: q ? `cart=${v}_${q}` : '', 'accept-encoding': 'identity' };
    const page = rewrite((await get('/cart', c)).body.toString()); const sec = JSON.parse((await get('/?sections=cart-drawer,cart-icon-bubble,cart-live-region-text', c)).body.toString()); const cj = JSON.parse((await get('/cart.js', c)).body.toString()); const cut = (id) => { const i = page.indexOf(`<div id="shopify-section-${id}"`); const j = page.indexOf('<div id="shopify-section-', i + 10); return page.slice(i, j < 0 ? page.indexOf('</main>') : j); };
    const st = { cart: cj, drawer: rewrite(sec['cart-drawer']), bubble: sec['cart-icon-bubble'], live: sec['cart-live-region-text'], items: cut('template--1__cart-items'), footer: cut('template--1__cart-footer') };
if (q) all[q] = st; else fs.writeFileSync(path.join(OUT, 'bag/empty.js'), js({ 0: st })); }
    fs.writeFileSync(path.join(OUT, 'bag', v + '.js'), js(all)); }
  fs.copyFileSync(path.join(__dirname, 'preview.js'), path.join(OUT, 'preview.js'));
  for (let pass = 0; pass < 2; pass++) for (const [to, from] of [...files]) { const f = path.join(OUT, to); if (fs.existsSync(f)) continue; const r = await get(from, { accept: 'image/webp,*/*', 'accept-encoding': 'identity' }); if (r.status !== 200) throw new Error(from + ' ' + r.status); let b = r.body; if (/\.css$/.test(to)) b = Buffer.from(b.toString().replace(/url\((["']?)(?!data:|#)([^)"']+)\1\)/g, (m, a, u) => { const t = local(new URL(u, BASE + from).href); return `url(${a}../${t}${a})`; })); fs.writeFileSync(f, b); }
  fs.mkdirSync(path.join(OUT, 'assets/assets')); fs.copyFileSync(path.join(OUT, 'assets/ardora-intro-layer-wordmark.svg'), path.join(OUT, 'assets/assets/ardora-intro-layer-wordmark.svg')); // the shine mask resolves from the stylesheet folder
  s.close(); let size = 0, n = 0; const walk = (d) => fs.readdirSync(d, { withFileTypes: true }).forEach((e) => { const f = path.join(d, e.name); if (e.isDirectory()) walk(f); else { size += fs.statSync(f).size; n++; } }); walk(OUT); console.log(`${known.size} pages, ${n} files, ${(size / 1048576).toFixed(1)} MB`);
})();
