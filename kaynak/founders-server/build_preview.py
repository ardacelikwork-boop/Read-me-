import sys, base64
T, SRC, OUT = sys.argv[1:4]; A = T + '/assets/'
b64 = lambda f: base64.b64encode(open(A + f, 'rb').read()).decode()
fonts = ''.join("@font-face{font-family:'%s';font-style:%s;font-weight:%s;src:url(data:font/woff2;base64,%s) format('woff2')}" % (a, s, w, b64(f)) for a, s, w, f in [
    ('Bodoni Moda', 'normal', 400, 'ardora-bodoni-moda-400.woff2'), ('Bodoni Moda', 'italic', 400, 'ardora-bodoni-moda-400-italic.woff2'),
    ('Manrope', 'normal', 400, 'ardora-manrope-400.woff2'), ('Manrope', 'normal', 600, 'ardora-manrope-600.woff2')])
css = '\n'.join(open(A + f).read() for f in ['ardora-foundation.css', 'ardora-components.css', 'ardora-sections.css', 'ardora-founders-member.css'])
css += '\n.a-fcard__watermark img,.a-fcard__emblem img,.a-fcard__wordmark img{width:100%;height:auto;display:block}'
h = open(SRC).read()
rep = {'/*FONTS*/': fonts, '/*THEMECSS*/': css, '/*QRJS*/': open(A + 'ardora-qr.js').read(), '/*MEMBERJS*/': open(A + 'ardora-founders-member.js').read(),
       '/*LOGO_DETAILED*/': 'data:image/svg+xml;base64,' + b64('ardora-logo-emblem-detailed-gold.svg'),
       '/*LOGO_EMBLEM*/': 'data:image/svg+xml;base64,' + b64('ardora-logo-emblem-gold.svg'),
       '/*LOGO_WORDMARK*/': 'data:image/svg+xml;base64,' + b64('ardora-logo-wordmark-gold.svg')}
for k, v in rep.items():
    if k not in h:
        raise SystemExit("placeholder missing: " + k)
    h = h.replace(k, v)
open(OUT, 'w').write(h); print(len(h))
