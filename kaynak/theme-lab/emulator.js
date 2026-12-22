// Ardora local storefront emulator (V9.1).
// Renders the REAL theme files (layout, templates, sections, snippets, config, locales) with liquidjs and
// mocked Shopify objects built from the project's own V5 catalog. It is NOT Shopify: no checkout, no apps,
// no Shopify-injected scripts. It exists to measure and test the theme's own code, before and after a change.
//
// Usage: node emulator.js --theme DIR --port 9101 [--hero 1] [--indexable 1] [--ttfb 200]
'use strict';
const fs = require('fs'), path = require('path'), http2 = require('http2'), zlib = require('zlib'), crypto = require('crypto');
const { Liquid, Tag, Tokenizer, Hash, evalToken, Value } = require('liquidjs');
const sharp = require('sharp');

const arg = (n, d) => { const i = process.argv.indexOf('--' + n); return i > 0 ? process.argv[i + 1] : d; };
const THEME = path.resolve(arg('theme'));
const PORT = Number(arg('port', 9101));
const HERO = arg('hero', '1') === '1';
const INDEXABLE = arg('indexable', '0') === '1';
const TTFB = Number(arg('ttfb', 200));
const LAB = __dirname;
const ORIGIN = `https://localhost:${PORT}`;
const read = (p) => fs.readFileSync(path.join(THEME, p), 'utf8');
const exists = (p) => fs.existsSync(path.join(THEME, p));
const jsonc = (s) => JSON.parse(s.replace(/^\s*\/\*[\s\S]*?\*\//, ''));
const esc = (s) => String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
const handleize = (s) => String(s).toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');

/* ---------- settings ---------- */
const schemaGroups = JSON.parse(read('config/settings_schema.json'));
const settingsData = jsonc(read('config/settings_data.json'));
const current = typeof settingsData.current === 'string' ? settingsData.presets[settingsData.current] : settingsData.current;
const locale = jsonc(read('locales/en.default.json'));

/* ---------- objects ---------- */
function color(hex) {
  if (!hex) return '';
  let h = String(hex).trim(); let a = 1;
  let m = h.match(/^rgba?\(([^)]+)\)$/); let r, g, b;
  if (m) { [r, g, b, a = 1] = m[1].split(',').map(Number); }
  else { h = h.replace('#', ''); if (h.length === 3) h = h.split('').map((c) => c + c).join(''); [r, g, b] = [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16)); }
  return { red: r, green: g, blue: b, alpha: a, rgb: `${r} ${g} ${b}`, rgba: `${r} ${g} ${b} / ${a}`, _hex: String(hex), toString() { return this._hex; } };
}
const FONTS = { poppins_n4: { family: 'Poppins', weight: 400, style: 'normal' }, poppins_n5: { family: 'Poppins', weight: 500, style: 'normal' } };
const font = (id) => Object.assign({ fallback_families: 'sans-serif', 'system?': false, _id: id }, FONTS[id] || { family: 'Poppins', weight: 400, style: 'normal' });
function image(name, w, h, alt) {
  return { src: `/cdn/shop/files/${name}`, _name: name, width: w, height: h, aspect_ratio: w / h, alt, id: name, media_type: 'image', presentation: { focal_point: '50% 50%' }, toString() { return this.src; } };
}
const mf = (value, type) => ({ value, type: type || (Array.isArray(value) ? 'list.single_line_text_field' : 'single_line_text_field') });
const catalog = JSON.parse(fs.readFileSync(path.join(LAB, 'catalog.json'), 'utf8'));
const seoCsv = JSON.parse(fs.existsSync(path.join(LAB, 'seo.json')) ? fs.readFileSync(path.join(LAB, 'seo.json'), 'utf8') : '{}');
const products = [];
catalog.filter((p) => p.price_usd).forEach((p, i) => {
  const media = [1, 2].map((n) => {
    const im = image(`${p.handle}-${n}.jpg`, 2000, 2500, `${p.title}${n === 1 ? '' : ', second view'}`);
    return { id: 7000 + i * 10 + n, media_type: 'image', position: n, alt: im.alt, aspect_ratio: im.aspect_ratio, width: 2000, height: 2500, preview_image: im, src: im.src, _name: im._name };
  });
  const v = { id: 9100 + i, title: 'Default Title', sku: p.selfnamed_sku, barcode: '', price: p.price_usd * 100, compare_at_price: null, available: true, inventory_management: 'shopify', inventory_policy: 'deny', inventory_quantity: 20, options: ['Default Title'], option1: 'Default Title', featured_media: null, featured_image: null, requires_shipping: true, taxable: true, weight: 100, quantity_rule: { min: 1, max: null, increment: 1 }, quantity_price_breaks: [], url: `/products/${p.handle}?variant=${9100 + i}` };
  const seo = seoCsv[`/products/${p.handle}`] || {};
  const pr = {
    id: 100 + i, title: p.title, handle: p.handle, url: `/products/${p.handle}`, type: p.type, vendor: 'Ardora Wellness', tags: p.tags, available: true,
    description: p.body.map((b) => `<p>${esc(b)}</p>`).join(''), price: v.price, price_min: v.price, price_max: v.price, price_varies: false, compare_at_price: null, compare_at_price_max: 0, compare_at_price_min: 0,
    media, images: media.map((m) => m.preview_image), featured_media: media[0], featured_image: media[0].preview_image, variants: [v], variants_count: 1,
    selected_or_first_available_variant: v, first_available_variant: v, selected_variant: null, has_only_default_variant: true, options: ['Title'], options_with_values: [], 'gift_card?': false, 'quantity_price_breaks_configured?': false,
    requires_selling_plan: false, selling_plan_groups: [], template_suffix: '', published_at: '2026-12-01', category: { name: 'Skin Care', gid: 'gid://shopify/TaxonomyCategory/hb-3-2-9' },
    _seo_title: seo.title || `${p.title} | Ardora Wellness`, _seo_desc: seo.description || p.short, _raw: p,
    metafields: { ardora: { subtitle: mf(p.subtitle), category: mf(p.category), short_description: mf(p.short), size: mf(p.size), routine_time: mf(p.routine), skin_types: mf(p.skin), skin_concerns: mf(p.concerns), benefits: mf(p.benefits), key_ingredients: mf(p.key), ingredients_inci: mf(p.inci), how_to_use: mf(p.how_to_use) }, reviews: {} },
  };
  v.product = pr; products.push(pr);
});
const byHandle = Object.fromEntries(products.map((p) => [p.handle, p]));
products.forEach((p) => { p.metafields.ardora.complete_ritual = mf(p._raw.related.map((h) => byHandle[h]).filter(Boolean)); });
const colDefs = JSON.parse(fs.readFileSync(path.join(LAB, 'collections.json'), 'utf8'));
const collections = {};
colDefs.forEach((c, i) => {
  const ps = c.tag === '*' ? products : products.filter((p) => p.tags.includes(c.tag));
  collections[c.handle] = { id: 500 + i, handle: c.handle, title: c.title, url: `/collections/${c.handle}`, description: c.description || '', image: null, featured_image: ps[0] && ps[0].featured_image, products: ps, all_products_count: ps.length, products_count: ps.length, all_tags: [], tags: [], filters: [], sort_by: '', default_sort_by: 'manual', sort_options: [{ value: 'manual', name: 'Featured' }, { value: 'price-ascending', name: 'Price, low to high' }], template_suffix: c.template || '', all_types: [], all_vendors: [], current_type: null, current_vendor: null, _seo_title: c.seo_title || c.title, _seo_desc: c.seo_description || '', metafields: { ardora: {} } };
});
products.forEach((p) => { p.collections = Object.values(collections).filter((c) => c.products.includes(p)); });
const pageDefs = JSON.parse(fs.readFileSync(path.join(LAB, 'pages.json'), 'utf8'));
const pages = Object.fromEntries(pageDefs.map((p, i) => [p.handle, { id: 800 + i, handle: p.handle, title: p.title, url: `/pages/${p.handle}`, content: '', template_suffix: p.template || '', _seo_title: p.seo_title || p.title, _seo_desc: p.seo_description || '', metafields: { ardora: {} } }]));
const menuDefs = JSON.parse(fs.readFileSync(path.join(LAB, 'menus.json'), 'utf8'));
const mkLinks = (ls) => ls.map((l) => ({ title: l[0], url: l[1], handle: handleize(l[0]), active: false, current: false, child_active: false, child_current: false, links: mkLinks(l[2] || []), levels: (l[2] || []).length ? 1 : 0, type: 'http_link' }));
const linklists = Object.fromEntries(Object.entries(menuDefs).map(([h, ls]) => [h, { handle: h, title: h, links: mkLinks(ls), levels: ls.some((l) => l[2]) ? 2 : 1 }]));

function shopifyUrl(v) {
  if (typeof v !== 'string') return v;
  return v.replace(/^shopify:\/\/(collections|products|pages|blogs)\/?/, '/$1/').replace(/^shopify:\/\/collections$/, '/collections');
}
function resolve(def, raw) {
  const v = raw === undefined ? def.default : raw;
  switch (def.type) {
    case 'color': return v ? color(v) : null;
    case 'color_background': return v || '';
    case 'font_picker': return font(v);
    case 'image_picker': return null;
    case 'video': return null;
    case 'product': return v ? byHandle[v] || null : null;
    case 'product_list': { const l = (v || []).map((h) => byHandle[h]).filter(Boolean); l.count = l.length; return l; }
    case 'collection': return v ? collections[v] || null : null;
    case 'collection_list': return (v || []).map((h) => collections[h]).filter(Boolean);
    case 'page': return v ? pages[v] || null : null;
    case 'link_list': return v ? linklists[v] || null : null;
    case 'url': return v ? shopifyUrl(v) : v;
    case 'color_scheme': return v ? { id: v, settings: {}, toString() { return this.id; } } : '';
    case 'checkbox': return !!v;
    case 'number': return v === '' || v == null ? null : Number(v);
    default: return v === undefined ? null : v;
  }
}
const settings = {};
for (const g of schemaGroups) for (const s of g.settings || []) if (s.id) {
  if (s.type === 'color_scheme_group') {
    settings[s.id] = Object.entries(current[s.id]).map(([id, sc]) => ({ id, settings: Object.fromEntries(Object.entries(sc.settings).map(([k, v]) => [k, /gradient/.test(k) ? v : color(v)])) }));
  } else settings[s.id] = resolve(s, current[s.id]);
}
if (INDEXABLE) settings.ardora_draft_noindex = false;
for (let i = 0; i < process.argv.length; i++) if (process.argv[i] === '--set') { const [k, v] = process.argv[i + 1].split('='); settings[k] = JSON.parse(v); }
const REDIRECTS = {}; const rfile = arg('redirects', ''); if (rfile) fs.readFileSync(rfile, 'utf8').trim().split(/\r?\n/).slice(1).forEach((l) => { const [a, b] = l.split(','); REDIRECTS[a] = b; });

const sectionSchemas = {};
function schemaOf(type) {
  if (!(type in sectionSchemas)) {
    const m = exists(`sections/${type}.liquid`) && read(`sections/${type}.liquid`).match(/{%-?\s*schema\s*-?%}([\s\S]*?){%-?\s*endschema\s*-?%}/);
    sectionSchemas[type] = m ? JSON.parse(m[1]) : {};
  }
  return sectionSchemas[type];
}
const skippedApps = new Set();
function buildSection(id, inst, tplPrefix) {
  const sch = schemaOf(inst.type);
  const st = {}; (sch.settings || []).forEach((d) => { if (d.id) st[d.id] = resolve(d, (inst.settings || {})[d.id]); });
  if (HERO && inst.type === 'ardora-hero' && st.image === null) { st.image = image('hero-desktop.jpg', 2400, 1350, 'Ardora Wellness'); st.image_mobile = image('hero-mobile.jpg', 1200, 1500, 'Ardora Wellness'); }
  const order = inst.block_order || Object.keys(inst.blocks || {});
  const blocks = [];
  order.forEach((bid) => {
    const b = inst.blocks[bid]; if (!b || b.disabled) return;
    if (/^shopify:\/\/apps/.test(b.type)) { skippedApps.add(b.type.split('/').slice(3, 6).join('/')); return; }
    const bd = (sch.blocks || []).find((x) => x.type === b.type) || {};
    const bs = {}; (bd.settings || []).forEach((d) => { if (d.id) bs[d.id] = resolve(d, (b.settings || {})[d.id]); });
    blocks.push({ id: bid, type: b.type, settings: bs, shopify_attributes: '' });
  });
  return { id: tplPrefix + id, type: inst.type, settings: st, blocks, _schema: sch, _css: inst.custom_css };
}

/* ---------- liquid engine ---------- */
const L = new Liquid({ root: [path.join(THEME, 'snippets')], extname: '.liquid', cache: true, jsTruthy: false, dynamicPartials: true, strictFilters: true });
const kw = (args) => Object.fromEntries(args.filter((a) => Array.isArray(a) && a.length === 2 && typeof a[0] === 'string'));
const money = (c) => '$' + (Number(c || 0) / 100).toFixed(2).replace(/\B(?=(\d{3})+(?!\d))/g, ',');
const f = (n, fn) => L.registerFilter(n, fn);
f('money', money); f('money_with_currency', (c) => money(c) + ' USD'); f('money_without_currency', (c) => money(c).slice(1)); f('money_without_trailing_zeros', (c) => money(c).replace(/\.00$/, ''));
const assetVer = {};
const assetUrl = (n) => { const file = path.join(THEME, 'assets', n); if (!assetVer[n]) assetVer[n] = fs.existsSync(file) ? crypto.createHash('md5').update(fs.readFileSync(file)).digest('hex').slice(0, 10) : 'missing'; return `//localhost:${PORT}/cdn/shop/t/1/assets/${n}?v=${assetVer[n]}`; };
f('asset_url', assetUrl);
f('stylesheet_tag', (u, ...a) => { const o = kw(a); return `<link href="${u}" rel="stylesheet" type="text/css" media="all"${o.preload ? '' : ''} />`; });
f('script_tag', (u) => `<script src="${u}"></script>`);
f('preload_tag', (u, ...a) => { const o = kw(a); return `<link rel="preload" href="${u}"${Object.entries(o).map(([k, v]) => ` ${k}="${esc(v)}"`).join('')}>`; });
f('inline_asset_content', (n) => exists('assets/' + n) ? read('assets/' + n) : '');
const imgOf = (i) => (i && i.preview_image) || (i && i.featured_image) || i;
const mkUrl = (im, w) => `//localhost:${PORT}${im.src}?v=1${w ? `&width=${w}` : ''}`;
f('image_url', (i, ...a) => { const im = imgOf(i); if (!im || !im.src) return ''; const o = kw(a); const s = new String(mkUrl(im, o.width)); s._img = im; s._w = o.width; return s; });
f('image_tag', (u, ...a) => {
  const o = kw(a); const im = u && u._img; if (!im) return `<img src="${esc(u)}" alt="${esc(o.alt || '')}">`;
  const w = Math.min(u._w || im.width, im.width), h = Math.round(w / im.aspect_ratio);
  const at = { src: String(u), alt: o.alt === undefined || o.alt === null ? im.alt || '' : o.alt };
  if (o.widths) at.srcset = String(o.widths).split(',').map((x) => Number(x)).filter((x) => x <= im.width).map((x) => `${mkUrl(im, x)} ${x}w`).join(', ');
  at.width = o.width || w; at.height = o.height ? Math.round(o.height) : h;
  for (const k of ['loading', 'sizes', 'class', 'fetchpriority', 'id', 'decoding', 'style']) if (o[k] != null && o[k] !== '') at[k] = o[k];
  const pre = o.preload ? `<link rel="preload" as="image" href="${esc(at.src)}"${at.srcset ? ` imagesrcset="${esc(at.srcset)}"` : ''}${at.sizes ? ` imagesizes="${esc(at.sizes)}"` : ''}>` : '';
  return pre + '<img ' + Object.entries(at).map(([k, v]) => `${k}="${esc(String(v))}"`).join(' ') + '>';
});
f('t', (k, ...a) => {
  const o = kw(a); let v = String(k).split('.').reduce((x, y) => (x == null ? x : x[y]), locale);
  if (v && typeof v === 'object') v = o.count === 1 ? v.one || v.other : v.other;
  if (v == null) { missingT.add(String(k)); return `translation missing: ${k}`; }
  return String(v).replace(/{{\s*(\w+)\s*}}/g, (_, n) => (o[n] == null ? '' : /_html$/.test(k) ? o[n] : esc(o[n])));
});
const missingT = new Set();
f('font_url', (x) => `https://localhost:${PORT}/cdn/fonts/poppins/${x._id || 'poppins_n4'}.woff2`);
f('font_face', (x) => x && x.family ? `@font-face { font-family: ${x.family}; font-weight: ${x.weight}; font-style: ${x.style}; font-display: swap; src: url("https://localhost:${PORT}/cdn/fonts/poppins/${x._id}.woff2") format("woff2"); }` : '');
f('font_modify', (x, k, v) => { const y = Object.assign({}, x); if (k === 'weight') y.weight = v === 'bold' ? 700 : v; else y.style = v; y._id = `poppins_${y.style === 'italic' ? 'i' : 'n'}${String(y.weight)[0]}`; return y; });
f('color_extract', (c, p) => { const x = typeof c === 'object' && c ? c : color(c); return x[p]; });
const shade = (c, amt) => { const x = typeof c === 'object' && c ? c : color(c); let [r, g, b] = [x.red, x.green, x.blue].map((v) => v / 255); const mx = Math.max(r, g, b), mn = Math.min(r, g, b); let h = 0, s = 0, l = (mx + mn) / 2; const d = mx - mn; if (d) { s = l > 0.5 ? d / (2 - mx - mn) : d / (mx + mn); h = mx === r ? (g - b) / d + (g < b ? 6 : 0) : mx === g ? (b - r) / d + 2 : (r - g) / d + 4; h *= 60; } l = Math.max(0, Math.min(1, l + amt / 100)); const k = (n) => (n + h / 30) % 12, aa = s * Math.min(l, 1 - l); const q = (n) => Math.round(255 * (l - aa * Math.max(-1, Math.min(k(n) - 3, 9 - k(n), 1)))); return color('#' + [q(0), q(8), q(4)].map((v) => v.toString(16).padStart(2, '0')).join('')); };
f('color_lighten', (c, n) => shade(c, n)); f('color_darken', (c, n) => shade(c, -n));
f('color_brightness', (c) => { const x = typeof c === 'object' && c ? c : color(c); return (x.red * 299 + x.green * 587 + x.blue * 114) / 1000; });
f('metafield_tag', (m) => { if (!m) return ''; const v = m.value; return Array.isArray(v) ? `<ul class="metafield-single_line_text_field-array">${v.map((x) => `<li>${esc(x)}</li>`).join('')}</ul>` : `<span class="metafield-single_line_text_field">${esc(v)}</span>`; });
f('escape', (x) => (/^<img /.test(String(x)) ? String(x) : esc(x)));
f('metafield_text', (m) => m ? [].concat(m.value).join(', ') : '');
f('item_count_for_variant', () => 0); f('line_items_for', () => []); f('payment_terms', () => ''); f('payment_button', () => ''); f('login_button', () => ''); f('avatar', () => '');
f('placeholder_svg_tag', () => '<svg class="placeholder-svg" viewBox="0 0 100 100" aria-hidden="true"></svg>');
f('payment_type_svg_tag', () => ''); f('default_errors', () => ''); f('format_address', () => ''); f('time_tag', (d) => `<time>${esc(d)}</time>`); f('link_to', (t, u) => `<a href="${u}">${t}</a>`);
f('handle', handleize); f('handleize', handleize); f('unit_price_with_measurement', money); f('media_tag', () => ''); f('video_tag', () => ''); f('external_video_url', () => ''); f('external_video_tag', () => '');
f('sum', (a, p) => (a || []).reduce((s, x) => s + Number(p ? x[p] : x || 0), 0)); f('highlight', (x) => x); f('customer_login_link', (x) => x);
f('json', (v) => { const seen = new WeakSet(); return JSON.stringify(v && v._img ? String(v) : v, function (k, x) { if (k.startsWith && k.startsWith('_')) return undefined; if (x && typeof x === 'object') { if (seen.has(x)) return undefined; seen.add(x); if (k === 'product' || k === 'metafields') return undefined; } return x; }) || 'null'; });
f('structured_data', (o) => {
  // Shape of Shopify's documented product | structured_data output, single variant.
  if (!o || !o.variants) return '{}';
  const v = o.variants[0];
  return JSON.stringify({ '@context': 'http://schema.org/', '@id': o.url + '#product', '@type': 'Product', brand: { '@type': 'Brand', name: o.vendor }, category: o.type, description: o.description.replace(/<[^>]+>/g, ' ').trim(), image: `https://localhost:${PORT}${o.featured_image.src}?v=1&width=1920`, name: o.title, offers: { '@id': o.url + '?variant=' + v.id + '#offer', '@type': 'Offer', availability: 'http://schema.org/' + (v.available ? 'InStock' : 'OutOfStock'), price: (v.price / 100).toFixed(2), priceCurrency: 'USD', url: ORIGIN + o.url + '?variant=' + v.id }, sku: v.sku, url: ORIGIN + o.url });
});

class Raw extends Tag { constructor(t, r, l) { super(t, r, l); this.body = ''; const end = 'end' + t.name; for (;;) { const x = r.shift(); if (!x || x.name === end) break; this.body += x.getText(); } } }
let jsBundle = '';
class Schema extends Raw { * render() { return ''; } }
class Js extends Raw { * render(ctx) { ctx.getSync(['_page']).js.add(this.body); return ''; } }
class StyleSheet extends Raw { * render(ctx) { ctx.getSync(['_page']).css.add(this.body); return ''; } }
class Doc extends Raw { * render() { return ''; } }
L.registerTag('schema', Schema); L.registerTag('javascript', Js); L.registerTag('stylesheet', StyleSheet); L.registerTag('doc', Doc);
class Block extends Tag {
  constructor(t, r, l, p) { super(t, r, l); this.tpls = []; this.markup = t.args; const s = l.parser.parseStream(r).on('tag:end' + t.name, () => s.stop()).on('template', (x) => this.tpls.push(x)).on('end', () => { throw new Error('unclosed ' + t.name); }); s.start(); }
}
class Style extends Block { * render(ctx, em) { em.write('<style data-shopify>'); yield this.liquid.renderer.renderTemplates(this.tpls, ctx, em); em.write('</style>'); } }
L.registerTag('style', Style);
class Form extends Block {
  constructor(...a) { super(...a); const tk = new Tokenizer(this.markup); this.pos = []; for (;;) { tk.skipBlank(); if (tk.peek() === ',') { tk.p++; tk.skipBlank(); } const save = tk.p; const h = /^[\w-]+\s*:/.test(tk.input.slice(tk.p, tk.N)); if (h) { tk.p = save; break; } const v = tk.readValue(); if (!v) break; this.pos.push(v); } this.hash = new Hash(tk.input.slice(tk.p, tk.N)); }
  * render(ctx, em) {
    const type = yield evalToken(this.pos[0], ctx); const h = yield this.hash.render(ctx);
    const actions = { product: '/cart/add', localization: '/localization', customer: '/contact#contact_form', contact: '/contact', customer_login: '/account/login', cart: '/cart' };
    em.write(`<form method="post" action="${actions[type] || '/account'}" accept-charset="UTF-8"${Object.entries(h).filter(([k, v]) => v != null && v !== '' && v !== false && k !== 'return_to').map(([k, v]) => ` ${k}="${esc(v)}"`).join('')}><input type="hidden" name="form_type" value="${type}" /><input type="hidden" name="utf8" value="✓" />`);
    ctx.push({ form: { errors: null, 'posted_successfully?': false, id: h.id } }); yield this.liquid.renderer.renderTemplates(this.tpls, ctx, em); ctx.pop(); em.write('</form>');
  }
}
L.registerTag('form', Form);
class Paginate extends Block {
  * render(ctx, em) {
    const m = this.markup.match(/^([\w.]+)\s+by\s+([\w.]+)/); const list = (yield new Value(m[1], this.liquid).value(ctx)) || []; const size = Number(yield new Value(m[2], this.liquid).value(ctx)) || 24;
    const pages_ = Math.max(1, Math.ceil(list.length / size));
    ctx.push({ paginate: { current_offset: 0, current_page: 1, items: list.length, page_size: size, pages: pages_, parts: [], next: null, previous: null } }); yield this.liquid.renderer.renderTemplates(this.tpls, ctx, em); ctx.pop();
  }
}
L.registerTag('paginate', Paginate);
L.registerTag('sections', class extends Tag { constructor(t, r, l) { super(t, r, l); this.name_ = t.args.trim().replace(/['"]/g, ''); } * render(ctx) { return yield renderGroup(this.name_, ctx.getSync(['_page'])); } });
L.registerTag('section', class extends Tag { constructor(t, r, l) { super(t, r, l); this.name_ = t.args.trim().replace(/['"]/g, ''); } * render(ctx) { return yield renderSection(buildSection(this.name_, { type: this.name_, settings: ((current.sections || {})[this.name_] || {}).settings }, ''), ctx.getSync(['_page'])); } });

/* ---------- rendering ---------- */
function cartObject(items) {
  const lines = items.map((x, i) => { const p = products.find((q) => q.variants[0].id === x.id); const v = p.variants[0]; const lp = v.price * x.quantity; return { id: v.id, key: `${v.id}:x`, index: i, quantity: x.quantity, product: p, variant: v, title: p.title, url: v.url, image: p.featured_image, price: v.price, original_price: v.price, final_price: v.price, original_line_price: lp, final_line_price: lp, line_level_discount_allocations: [], discounts: [], properties: [], options_with_values: [], has_components: false, item_components: [], unit_price: null, product_id: p.id, variant_id: v.id, sku: v.sku, vendor: p.vendor, gift_card: false, selling_plan_allocation: null, error_message: null, instructions: { can_remove: true, can_update_quantity: true } }; });
  const total = lines.reduce((s, l) => s + l.final_line_price, 0);
  return { items: lines, item_count: lines.reduce((s, l) => s + l.quantity, 0), total_price: total, items_subtotal_price: total, original_total_price: total, total_discount: 0, cart_level_discount_applications: [], currency: { iso_code: 'USD', symbol: '$' }, note: null, attributes: {}, requires_shipping: true, taxes_included: false, duties_included: false, equals(o) { return o && o.constructor && /Empty|Blank/.test(o.constructor.name) ? lines.length === 0 : o === this; }, gt: () => false, geq: () => false, lt: () => false, leq: () => false };
}
const shop = { name: 'Ardora Wellness', url: ORIGIN, secure_url: ORIGIN, domain: `localhost:${PORT}`, permanent_domain: 'example.myshopify.com', email: 'hello@example.com', description: '', customer_accounts_enabled: true, enabled_payment_types: [], currency: 'USD', money_format: '${{amount}}', products_count: products.length, collections_count: Object.keys(collections).length, metafields: { ardora: {} }, shipping_policy: { body: '' }, refund_policy: null, privacy_policy: null, terms_of_service: null, policies: [], brand: {}, address: {}, features: {}, customer_accounts_optional: true };
const routes = { root_url: '/', cart_url: '/cart', cart_add_url: '/cart/add', cart_change_url: '/cart/change', cart_update_url: '/cart/update', cart_clear_url: '/cart/clear', predictive_search_url: '/search/suggest', search_url: '/search', all_products_collection_url: '/collections/all', collections_url: '/collections', account_url: '/account', account_login_url: '/account/login', account_logout_url: '/account/logout', account_register_url: '/account/register', account_addresses_url: '/account/addresses', account_recover_url: '/account/recover', product_recommendations_url: '/recommendations/products' };
const tplCache = {};
const parse = (rel) => (tplCache[rel] = tplCache[rel] || L.parse(read(rel)));
const dyn = (st, g) => { for (const k of Object.keys(st)) if (typeof st[k] === 'string') st[k] = st[k].replace(/{{\s*(product|collection|page)\.(\w+)\s*}}/g, (_, o, p) => (g[o] ? esc(g[o][p]) : '')); };
async function renderSection(sec, pg) {
  dyn(sec.settings, pg.globals); sec.blocks.forEach((b) => dyn(b.settings, pg.globals));
  const sch = sec._schema; const tag = sch.tag || 'div';
  const html = await L.render(parse(`sections/${sec.type}.liquid`), {}, { globals: Object.assign({}, pg.globals, { section: sec, _page: pg }) });
  const css = sec._css ? `<style data-shopify>${[].concat(sec._css).map((c) => c).join('\n')}</style>` : '';
  return `<${tag} id="shopify-section-${sec.id}" class="shopify-section${pg.groupClass || ''}${sch.class ? ' ' + sch.class : ''}">${css}${html}</${tag}>`;
}
async function renderList(def, prefix, pg) { let out = ''; let ix = 0; const order = def.order || Object.keys(def.sections); for (const k of order) { const s = def.sections[k]; if (s.disabled) continue; if (s.type === 'apps') { Object.values(s.blocks || {}).forEach((b) => skippedApps.add(b.type.split('/').slice(3, 6).join('/'))); continue; } out += await renderSection(Object.assign(buildSection(k, s, prefix), { index: ++ix }), pg); } return out; }
async function renderGroup(name, pg) { const d = jsonc(read(`sections/${name}.json`)); const p2 = Object.assign({}, pg, { groupClass: ` shopify-section-group-${name}` }); return renderList(d, `sections--1__`, p2); }

function globalsFor(type, objs, items, reqPath, suffix) {
  const cart = cartObject(items);
  const g = Object.assign({
    settings, shop, routes, cart, collections: Object.assign(Object.values(collections), collections), product: undefined, collection: undefined, page: undefined, all_products: byHandle, linklists, pages, blogs: {}, articles: {}, images: {}, customer: null, handle: '', canonical_url: ORIGIN + (reqPath === '/' ? '/' : reqPath), page_title: 'Ardora Wellness', page_description: null, page_image: null, current_page: 1, current_tags: null, content_for_header: "<script>window.Shopify=window.Shopify||{};Shopify.routes={root:'/'};Shopify.currency={active:'USD'};Shopify.locale='en';Shopify.country='US';</script>", powered_by_link: '', additional_checkout_buttons: false, scripts: '',
    template: { name: type, suffix, toString() { return suffix ? `${type}.${suffix}` : type; } }, request: { locale: { iso_code: 'en', root_url: '/', name: 'English' }, page_type: type, path: reqPath, origin: ORIGIN, host: `localhost:${PORT}`, design_mode: false, visual_preview_mode: false }, localization: { available_countries: [{ iso_code: 'US' }], available_languages: [{ iso_code: 'en' }], country: { iso_code: 'US', name: 'United States', currency: { iso_code: 'USD', symbol: '$' } }, language: { iso_code: 'en' }, market: {} }, recommendations: { 'performed?': false, products: [], products_count: 0 }, search: { performed: false, results: [], terms: '', types: [], results_count: 0, filters: [], sort_options: [] }, predictive_search: { performed: false }, content_for_index: '', theme: { id: 1, name: 'Ardora', role: 'main' },
  }, objs);
  return g;
}
function route(p) {
  let m;
  if (p === '/') return { type: 'index', objs: {} };
  if ((m = p.match(/^(?:\/collections\/[^/]+)?\/products\/([^/]+)$/)) && byHandle[m[1]]) { const pr = byHandle[m[1]]; return { type: 'product', canon: pr.url, objs: { product: pr, page_title: pr._seo_title, page_description: pr._seo_desc, page_image: pr.featured_image, handle: pr.handle } }; }
  if (p === '/collections') return { type: 'list-collections', objs: { page_title: 'Collections' } };
  if ((m = p.match(/^\/collections\/([^/]+)$/)) && collections[m[1]]) { const c = collections[m[1]]; return { type: 'collection', suffix: c.template_suffix, objs: { collection: c, page_title: c._seo_title, page_description: c._seo_desc || null, page_image: c.featured_image, handle: c.handle } }; }
  if ((m = p.match(/^\/pages\/([^/]+)$/)) && pages[m[1]]) { const g = pages[m[1]]; return { type: 'page', suffix: g.template_suffix, objs: { page: g, page_title: g._seo_title, page_description: g._seo_desc || null, handle: g.handle } }; }
  if (p === '/cart') return { type: 'cart', objs: { page_title: 'Your Shopping Cart' } };
  if (p === '/search') return { type: 'search', objs: { page_title: 'Search' } };
  return null;
}
async function renderPage(reqPath, items, status) {
  let r = status === 404 ? { type: '404', objs: { page_title: '404 Not Found' } } : route(reqPath);
  if (!r) return null;
  const sx = seoCsv[r.canon || reqPath]; if (sx && status !== 404) { r.objs.page_title = sx.title; if (sx.description) r.objs.page_description = sx.description; }
  const pg = { js: new Set(), css: new Set() };
  pg.globals = globalsFor(r.type, r.objs, items, reqPath, r.suffix || null);
  if (r.canon) pg.globals.canonical_url = ORIGIN + r.canon;
  const file = r.suffix && exists(`templates/${r.type}.${r.suffix}.json`) ? `templates/${r.type}.${r.suffix}.json` : `templates/${r.type}.json`;
  const body = await renderList(jsonc(read(file)), 'template--1__', pg);
  let html = await L.render(parse('layout/theme.liquid'), {}, { globals: Object.assign({}, pg.globals, { content_for_layout: body, _page: pg }) });
  const js = [...pg.js].join('\n'); jsBundle = js || jsBundle;
  if (js) html = html.replace('</head>', `<script src="/cdn/shop/t/1/compiled_assets/scripts.js?v=1" defer="defer"></script></head>`);
  const css = [...pg.css].join('\n'); if (css) { cssBundle = css; html = html.replace('</head>', `<link rel="stylesheet" media="all" href="/cdn/shop/t/1/compiled_assets/styles.css?v=${crypto.createHash('md5').update(css).digest('hex').slice(0, 8)}" /></head>`); }
  return html;
}
let cssBundle = '';
async function robots() {
  // Default Shopify groups (shortened) for robots.txt.liquid, or Shopify's default when the theme has no template.
  const rule = (d, v) => ({ directive: d, value: v, toString() { return `${d}: ${v}`; } });
  const group = { user_agent: { value: '*', toString: () => 'User-agent: *' }, rules: [['Disallow', '/admin'], ['Disallow', '/cart'], ['Disallow', '/orders'], ['Disallow', '/checkouts/'], ['Disallow', '/checkout'], ['Disallow', '/account'], ['Disallow', '/collections/*sort_by*'], ['Disallow', '/*/collections/*sort_by*'], ['Disallow', '/collections/*+*'], ['Disallow', '/collections/*filter*&*filter*'], ['Disallow', '/*preview_theme_id*'], ['Disallow', '/recommendations/products']].map((x) => rule(...x)), sitemap: { toString: () => `Sitemap: ${ORIGIN}/sitemap.xml` } };
  const groups = [group];
  if (!exists('templates/robots.txt.liquid')) return [group.user_agent, ...group.rules, group.sitemap].join('\n');
  return L.render(parse('templates/robots.txt.liquid'), {}, { globals: { robots: { default_groups: groups }, shop, request: { origin: ORIGIN, host: `localhost:${PORT}` }, settings } });
}
const sitemap = () => `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${['/', ...products.map((p) => p.url), ...Object.values(collections).map((c) => c.url), ...Object.values(pages).map((p) => p.url)].map((u) => `<url><loc>${ORIGIN}${u}</loc></url>`).join('\n')}\n</urlset>`;

/* ---------- server ---------- */
const mime = { css: 'text/css', js: 'application/javascript', svg: 'image/svg+xml', woff2: 'font/woff2', png: 'image/png', jpg: 'image/jpeg', webp: 'image/webp', gif: 'image/gif' };
const bodyCache = {};
function send(res, req, status, type, buf, headers = {}) {
  buf = Buffer.isBuffer(buf) ? buf : Buffer.from(buf);
  const h = Object.assign({ 'content-type': type, vary: 'Accept-Encoding' }, headers);
  if (/text|javascript|json|svg/.test(type) && buf.length > 500 && /br/.test(req.headers['accept-encoding'] || '')) { const k = crypto.createHash('md5').update(buf).digest('hex'); buf = bodyCache[k] = bodyCache[k] || zlib.brotliCompressSync(buf, { params: { [zlib.constants.BROTLI_PARAM_QUALITY]: 6 } }); h['content-encoding'] = 'br'; }
  h['content-length'] = buf.length; res.writeHead(status, h); res.end(buf);
}
const imgCache = {};
async function serveImage(req, res, name, w) {
  const src = path.join(LAB, 'img', name); if (!fs.existsSync(src)) return send(res, req, 404, 'text/plain', 'no image');
  const webp = /webp/.test(req.headers.accept || ''); const k = `${name}|${w}|${webp}`; const disk = path.join(LAB, '.imgcache', k.replace(/[|/]/g, '_'));
  if (!imgCache[k]) { if (fs.existsSync(disk)) imgCache[k] = fs.readFileSync(disk); else { let s = sharp(src); if (w) s = s.resize({ width: Number(w), withoutEnlargement: true }); imgCache[k] = await (webp ? s.webp({ quality: 80 }) : s.jpeg({ quality: 82 })).toBuffer(); fs.mkdirSync(path.dirname(disk), { recursive: true }); fs.writeFileSync(disk, imgCache[k]); } }
  send(res, req, 200, webp ? 'image/webp' : 'image/jpeg', imgCache[k], { 'cache-control': 'public, max-age=31536000, immutable', vary: 'Accept' });
}
const pageCache = {};
const cookies = (req) => Object.fromEntries((req.headers.cookie || '').split(';').map((x) => x.trim().split('=')).filter((x) => x[1]));
const parseCart = (c) => (c.cart ? c.cart.split('.').map((x) => x.split('_').map(Number)).map(([id, quantity]) => ({ id, quantity })).filter((x) => x.quantity > 0 && products.some((p) => p.variants[0].id === x.id)) : []);
const cookieOf = (items) => ({ 'set-cookie': `cart=${items.map((x) => `${x.id}_${x.quantity}`).join('.')}; Path=/` });
const lineJson = (l) => ({ id: l.id, key: l.key, quantity: l.quantity, title: l.title, price: l.price, line_price: l.final_line_price, url: l.url, product_id: l.product_id, variant_id: l.variant_id, handle: l.product.handle, properties: {} });
async function sectionsFor(ids, items, reqPath) {
  const out = {}; const pg = { js: new Set(), css: new Set(), globals: globalsFor('index', {}, items, reqPath || '/', null) };
  for (const id of ids) { const type = id.replace(/^.*__/, ''); if (exists(`sections/${type}.liquid`)) out[id] = await renderSection(Object.assign(buildSection(type, { type }, ''), { id }), pg);
    else { const tj = Object.assign({}, ...['cart', 'product'].map((t) => jsonc(read(`templates/${t}.json`)).sections)); out[id] = tj[type] ? await renderSection(buildSection(type, tj[type], 'template--1__'), pg) : null; } }
  return out;
}
async function handler(req, res) {
  const u = new URL(req.url, ORIGIN); const p = decodeURIComponent(u.pathname); let m;
  try {
    if ((m = p.match(/^\/cdn\/shop\/t\/1\/assets\/([\w.-]+)$/))) { const fp = path.join(THEME, 'assets', m[1]); if (!fs.existsSync(fp)) return send(res, req, 404, 'text/plain', 'missing asset'); return send(res, req, 200, mime[m[1].split('.').pop()] || 'application/octet-stream', fs.readFileSync(fp), { 'cache-control': 'public, max-age=31536000, immutable', 'access-control-allow-origin': '*' }); }
    if (/compiled_assets\/scripts/.test(p)) return send(res, req, 200, mime.js, jsBundle, { 'cache-control': 'public, max-age=31536000' });
    if (/compiled_assets\/styles/.test(p)) return send(res, req, 200, mime.css, cssBundle, { 'cache-control': 'public, max-age=31536000' });
    if ((m = p.match(/^\/cdn\/fonts\/poppins\/poppins_([ni])(\d)\.woff2$/))) { const fp = path.join(LAB, 'node_modules/@fontsource/poppins/files', `poppins-latin-${m[2]}00-${m[1] === 'i' ? 'italic' : 'normal'}.woff2`); return send(res, req, 200, 'font/woff2', fs.readFileSync(fp), { 'cache-control': 'public, max-age=31536000', 'access-control-allow-origin': '*' }); }
    if ((m = p.match(/^\/cdn\/shop\/files\/([\w.-]+)$/))) return serveImage(req, res, m[1], u.searchParams.get('width'));
    if (REDIRECTS[p]) { res.writeHead(301, { location: REDIRECTS[p] }); return res.end(); }
    if (p === '/robots.txt') return send(res, req, 200, 'text/plain', await robots());
    if (p === '/sitemap.xml') return send(res, req, 200, 'application/xml', sitemap());
    if (p === '/favicon.ico') return send(res, req, 404, 'text/plain', '');
    let items = parseCart(cookies(req));
    if (/^\/cart\/(add|change|update|clear)(\.js)?$/.test(p) && req.method === 'POST') {
      const chunks = []; for await (const c of req) chunks.push(c); const raw = Buffer.concat(chunks).toString(); const ct = req.headers['content-type'] || '';
      let b; if (/json/.test(ct)) b = JSON.parse(raw || '{}'); else if (/multipart/.test(ct)) { b = {}; for (const x of raw.matchAll(/name="([^"]+)"\r\n\r\n([\s\S]*?)\r\n--/g)) b[x[1]] = x[2]; } else b = Object.fromEntries(new URLSearchParams(raw));
      const op = p.match(/add|change|update|clear/)[0]; const added = [];
      if (op === 'add') for (const it of b.items || [{ id: b.id, quantity: b.quantity || 1 }]) { const id = Number(it.id), q = Number(it.quantity || 1); const ex = items.find((x) => x.id === id); if (ex) ex.quantity += q; else items.push({ id, quantity: q }); added.push(id); }
      if (op === 'change') { const i = b.line ? Number(b.line) - 1 : items.findIndex((x) => String(b.id).startsWith(String(x.id))); if (items[i]) items[i].quantity = Number(b.quantity); items = items.filter((x) => x.quantity > 0); }
      if (op === 'clear') items = [];
      const cart = cartObject(items); const secs = b.sections ? await sectionsFor([].concat(b.sections).join(',').split(','), items, b.sections_url) : undefined;
      const lines = cart.items.map(lineJson); const base = op === 'add' ? (b.items ? { items: lines.filter((l) => added.includes(l.id)) } : lines.find((l) => added.includes(l.id))) : { items: lines, item_count: cart.item_count, total_price: cart.total_price, items_removed: [] };
      return send(res, req, 200, 'application/json', JSON.stringify(Object.assign({}, base, { sections: secs })), cookieOf(items));
    }
    if (p === '/cart.js') { const c = cartObject(items); return send(res, req, 200, 'application/json', JSON.stringify({ items: c.items.map(lineJson), item_count: c.item_count, total_price: c.total_price, currency: 'USD' })); }
    if (u.searchParams.get('section_id') || u.searchParams.get('sections')) { const ids = (u.searchParams.get('section_id') || u.searchParams.get('sections')).split(','); const s = await sectionsFor(ids, items, p); return u.searchParams.get('sections') ? send(res, req, 200, 'application/json', JSON.stringify(s)) : send(res, req, 200, 'text/html; charset=utf-8', s[ids[0]] || ''); }
    const key = p + '|' + JSON.stringify(items); let status = 200; let html = pageCache[key];
    if (!html) { html = await renderPage(p, items); if (html == null) { status = 404; html = await renderPage(p, items, 404); } else pageCache[key] = html; }
    await new Promise((r) => setTimeout(r, TTFB));
    send(res, req, status, 'text/html; charset=utf-8', html);
  } catch (e) { console.error(p, e.stack || e); send(res, req, 500, 'text/plain', String(e.stack)); }
}
if (require.main === module) {
  const srv = http2.createSecureServer({ key: fs.readFileSync(path.join(LAB, 'tls/key.pem')), cert: fs.readFileSync(path.join(LAB, 'tls/cert.pem')), allowHTTP1: true }, handler);
  srv.listen(PORT, () => console.log(`emulator ${THEME} ${ORIGIN} hero=${HERO} indexable=${INDEXABLE}`));
}
module.exports = { renderPage, robots, products, collections, pages, skippedApps, missingT };
