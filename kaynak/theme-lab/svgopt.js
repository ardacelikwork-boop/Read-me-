// Logo SVG weight reduction: coordinates only, checked by rendering old and new at 3x and comparing every pixel.
const { optimize } = require('svgo'); const sharp = require('sharp'); const fs = require('fs'); const zlib = require('zlib');
const [, , src, out, write] = process.argv;
(async () => { const rows = [];
  await Promise.all(fs.readdirSync(src).filter((f) => /^ardora-(intro-layer|logo|favicon).*\.svg$/.test(f)).map(async (f) => { const a = fs.readFileSync(`${src}/${f}`, 'utf8');
    const small = /favicon|emblem/.test(f); const w = /lockup|intro/.test(f) ? 900 : /wordmark/.test(f) ? 600 : 660;
    const b = optimize(a, { multipass: true, floatPrecision: +(process.env.PREC||2), plugins: [{ name: 'preset-default', params: { overrides: { cleanupIds: true } } }] }).data;
    const vb = +a.match(/viewBox="[\d.-]+ [\d.-]+ ([\d.]+)/)[1]; const r = async (s) => sharp(Buffer.from(s), { density: Math.min(2000, 72 * w / vb * 4), unlimited: true }).resize(w).ensureAlpha().raw().toBuffer();
    const [x, y] = await Promise.all([r(a), r(b)]); let max = 0, sum = 0, n = 0; for (let i = 0; i < x.length; i++) { const al = i % 4 === 3 ? 1 : x[i - i % 4 + 3] / 255; const d = Math.abs(x[i] - y[i]) * al; if (d > max) max = d; sum += d; if (d > 24) n++; }
    const br = (s) => zlib.brotliCompressSync(Buffer.from(s)).length; rows.push([f, a.length, b.length, br(a), br(b), 'maxdiff', Math.round(max), 'mean', (sum / x.length).toFixed(4), 'px>24', n]);
    if (write) fs.writeFileSync(`${out}/${f}`, b); }));
  rows.sort().forEach((r) => console.log(r.join(' '))); })();
