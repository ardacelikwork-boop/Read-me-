// node pixel.test.js : runs the draft pixel against mocked Shopify pixel objects.
const fs = require('fs'), path = require('path'), assert = require('assert');
const src = fs.readFileSync(path.join(__dirname, 'ga4-ozel-olay-pikseli-TASLAK.js'), 'utf8');
function run(id, consent, later, data) {
  const subs = {}, cp = {}, added = []; const window = {}; const document = { createElement: () => ({}), head: { appendChild: (s) => added.push(s.src) } };
  new Function('init', 'api', 'analytics', 'window', 'document', src.replace("MEASUREMENT_ID = ''", `MEASUREMENT_ID = '${id}'`))({ customerPrivacy: { analyticsProcessingAllowed: consent } }, { customerPrivacy: { subscribe: (n, f) => { cp[n] = f; } } }, { subscribe: (n, f) => { subs[n] = f; } }, window, document);
  if (later !== undefined) cp.visitorConsentCollected({ customerPrivacy: { analyticsProcessingAllowed: later } });
  subs['ardora:ritual_added']({ customData: data }); return { names: Object.keys(subs), added, dl: (window.dataLayer || []).map((a) => [...a]) };
}
const ok = { item_count: 3 }; let n = 0; const t = (name, f) => { f(); n++; console.log('PASS ' + name); };
t('empty ID sends nothing', () => assert.equal(run('', true, undefined, ok).added.length, 0));
t('no consent sends nothing', () => assert.equal(run('G-TEST1234', false, undefined, ok).added.length, 0));
t('consent withdrawn sends nothing', () => assert.equal(run('G-TEST1234', true, false, ok).added.length, 0));
t('consent given later sends the event', () => assert.equal(run('G-TEST1234', false, true, ok).dl.filter((x) => x[0] === 'event').length, 1));
t('wrong or manipulated data is refused', () => { for (const d of [undefined, {}, { item_count: 'x' }, { item_count: 999 }, { item_count: 1.5 }]) assert.equal(run('G-TEST1234', true, undefined, d).added.length, 0); });
t('page view is off and only the one Ardora event is subscribed', () => { const r = run('G-TEST1234', true, undefined, ok); assert.deepEqual(r.names, ['ardora:ritual_added']); assert.equal(r.dl.find((x) => x[0] === 'config')[2].send_page_view, false); });
console.log(`${n}/6 passed`);
