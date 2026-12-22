# Synthetic test photographs (labelled) with photo-like grain, so byte weight behaves like real product photos.
import json, os, numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter
os.makedirs('img', exist_ok=True)
rng = np.random.default_rng(7)
F = '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'
def grad(w, h, a, b):
    small = Image.new('RGB', (1, 64))
    for y in range(64):
        t = y / 63; small.putpixel((0, y), tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3)))
    return small.resize((w, h), Image.BICUBIC)
grain = Image.fromarray(np.clip(rng.normal(128, 9, (2500, 2500)), 0, 255).astype('uint8'), 'L')
# product photos: texture that survives downscaling, so a 713 px WebP weighs about 50-60 KB like a real pack shot
coarse = Image.fromarray(np.clip(rng.normal(128, 5.5, (900, 720)), 0, 255).astype('uint8'), 'L').resize((2000, 2500), Image.BICUBIC)
def finish(im, name):
    g = coarse if im.size == (2000, 2500) else grain.crop((0, 0) + im.size)
    g3 = Image.merge('RGB', (g, g, g))
    from PIL import ImageChops
    im = ImageChops.add(im, g3, scale=1, offset=-128)
    d = ImageDraw.Draw(im); d.text((im.width * .04, im.height * .955), 'TEST IMAGE - NOT PRODUCT PHOTOGRAPHY', font=ImageFont.truetype(F, max(14, im.width // 70)), fill=(150, 135, 110))
    im.save('img/' + name, quality=92)
def bottle(im, cx, base, w, h, body, cap):
    q = Image.new('L', (im.width // 4, im.height // 4)); d = ImageDraw.Draw(q)
    d.ellipse([(cx - w * .8) / 4, (base - h * .03) / 4, (cx + w * .8) / 4, (base + h * .06) / 4], fill=120)
    im.paste((20, 16, 12), (0, 0), q.filter(ImageFilter.GaussianBlur(14)).resize(im.size))
    strip = Image.new('RGB', (100, 1))
    def shaded(c):
        for x in range(100):
            t = x / 99; k = .55 + .75 * np.exp(-((t - .28) / .12) ** 2) + .25 * np.exp(-((t - .8) / .1) ** 2)
            strip.putpixel((x, 0), tuple(int(min(255, v * k)) for v in c))
        return strip
    m = Image.new('L', (int(w), int(h * .74)), 0); ImageDraw.Draw(m).rounded_rectangle([0, 0, w - 1, h * .74 - 1], 40, fill=255)
    im.paste(shaded(body).resize(m.size, Image.BICUBIC), (int(cx - w / 2), int(base - h * .74)), m)
    m = Image.new('L', (int(w * .62), int(h * .24)), 0); ImageDraw.Draw(m).rounded_rectangle([0, 0, w * .62 - 1, h * .24 - 1], 18, fill=255)
    im.paste(shaded(cap).resize(m.size, Image.BICUBIC), (int(cx - w * .31), int(base - h * .985)), m)
cat = [p for p in json.load(open('catalog.json')) if p.get('price_usd')]
for i, p in enumerate(cat):
    for n in (1, 2):
        light = n == 1
        im = grad(2000, 2500, (250, 246, 238) if light else (40, 34, 27), (214, 203, 186) if light else (14, 13, 12))
        k = 2 if 'set' in p['tags'] else 1
        for j in range(k):
            bottle(im, 1000 + (j - (k - 1) / 2) * 620, 2050, 470 + 25 * (i % 4), 1250 + 60 * (i % 3), (52, 40, 28) if (i + j) % 2 else (200, 178, 140), (215, 185, 138))
        finish(im, f"{p['handle']}-{n}.jpg")
for name, w, h in (('hero-desktop.jpg', 2400, 1350), ('hero-mobile.jpg', 1200, 1500)):
    im = grad(w, h, (44, 36, 27), (14, 13, 12))
    for j, (c, s) in enumerate((((200, 178, 140), .95), ((52, 40, 28), .8), ((215, 185, 138), .6))):
        bottle(im, int(w * (.55 + .16 * j)), int(h * .8), int(w * .1 * s * (1.5 if w < h else 1)), int(h * .6 * s), c, (215, 185, 138))
    finish(im, name)
