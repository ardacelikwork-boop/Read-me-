// Lighthouse 13 mobile (default: Moto G Power, slow 4G simulated, 4x CPU). Usage: node lh.js LABEL PORT RUNS OUT [paths...]
const { execFileSync } = require('child_process'); const fs = require('fs');
const [,, label, port, runs, out, ...only] = process.argv;
const pages = { home: '/', product: '/products/vitamin-c-serum', collection: '/collections/all', cart: '/cart' };
const mode = process.env.THROTTLE || 'simulate';
const cookie = 'cart=9102_1.9100_1';
fs.mkdirSync(out, { recursive: true }); const med = (a) => a.slice().sort((x, y) => x - y)[Math.floor(a.length / 2)]; const res = {};
const bin = process.env.CHROME_PATH || '/usr/bin/google-chrome';
for (const [n, p] of Object.entries(pages)) { if (only.length && !only.includes(n)) continue; const rows = [];
  for (let i = 1; i <= +runs; i++) { const f = `${out}/${label}-${n}-${i}.json`;
    const a = ['node_modules/.bin/lighthouse', `https://localhost:${port}${p}`, '--quiet', '--throttling-method=' + mode, '--output=json', `--output-path=${f}`, '--only-categories=performance,seo,accessibility,best-practices', '--chrome-flags=--headless=new --no-sandbox --ignore-certificate-errors'];
    if (n === 'cart') a.push(`--extra-headers={"Cookie":"${cookie}"}`);
    execFileSync('node', a, { env: { ...process.env, CHROME_PATH: bin }, stdio: ['ignore', 'ignore', 'inherit'] });
    const r = JSON.parse(fs.readFileSync(f)); const v = (k) => r.audits[k].numericValue; const s = (k) => Math.round(r.categories[k].score * 100);
    const items = (r.audits['network-requests'].details || { items: [] }).items;
    rows.push({ perf: s('performance'), seo: s('seo'), a11y: s('accessibility'), bp: s('best-practices'), fcp: v('first-contentful-paint'), lcp: v('largest-contentful-paint'), tbt: v('total-blocking-time'), cls: v('cumulative-layout-shift'), si: v('speed-index'), kb: v('total-byte-weight') / 1024, req: items.length });
    delete r.i18n; delete r.fullPageScreenshot; fs.writeFileSync(f, JSON.stringify(r)); }
  res[n] = Object.fromEntries(Object.keys(rows[0]).map((k) => [k, +med(rows.map((x) => x[k])).toFixed(3)])); res[n].runs = rows.map((x) => x.perf); console.log(label, n, JSON.stringify(res[n])); }
fs.writeFileSync(`${out}/${label}-summary${only.length ? '-' + only.join('_') : ''}.json`, JSON.stringify(res, null, 1));
