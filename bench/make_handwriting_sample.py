import random
from PIL import Image, ImageDraw, ImageFont, ImageFilter
random.seed(7)
F = "/home/claude/hw/"
pages = [
 ("Caveat.ttf", "Kalam-Regular.ttf", [
  ("h", "Utbud och efterfrågan"),
  ("t", "Efterfrågekurvan visar hur mycket"),
  ("t", "konsumenterna vill köpa till varje pris."),
  ("t", "Utbudskurvan visar hur mycket"),
  ("t", "företagen vill sälja till varje pris."),
  ("h", "Jämvikt"),
  ("t", "I jämvikt är utbud lika med efterfrågan."),
  ("t", "Jämviktspris p* = 40 kr"),
  ("t", "Jämviktskvantitet q* = 1200 st"),
  ("h", "Konsumentöverskott"),
  ("t", "Betalningsvilja minus pris, summerat"),
  ("t", "över alla köpare: KÖ = 0,5 · 1200 · 20"),
  ("t", "KÖ = 12 000 kr"),
  ("t", "Välfärd = KÖ + PÖ, störst i jämvikten."),
 ]),
 ("ShadowsIntoLight.ttf", "IndieFlower-Regular.ttf", [
  ("h", "Skatt på en marknad"),
  ("t", "En punktskatt t lägger en kil mellan"),
  ("t", "konsumentpris och producentpris."),
  ("t", "Konsumentpris = producentpris + t"),
  ("t", "Med t = 6 kr blir kvantiteten lägre."),
  ("h", "Skattebördans fördelning"),
  ("t", "Den sida av marknaden som är minst"),
  ("t", "priskänslig bär störst del av skatten."),
  ("t", "Skatteintäkt = t · q = 6 · 900 = 5 400 kr"),
  ("h", "Allokeringsförlust"),
  ("t", "Byten som inte längre blir av ger en"),
  ("t", "välfärdsförlust, triangeln mellan kurvorna."),
  ("t", "Förlust = 0,5 · 6 · 300 = 900 kr"),
 ]),
]
for n, (hf, bf, lines) in enumerate(pages, 1):
    W, H = 1240, 1754
    im = Image.new("RGB", (W, H), (250, 250, 246))
    d = ImageDraw.Draw(im)
    for x in range(0, W, 31):
        d.line([(x, 0), (x, H)], fill=(205, 215, 230), width=1)
    for y in range(0, H, 31):
        d.line([(0, y), (W, y)], fill=(205, 215, 230), width=1)
    y = 110
    gt = []
    for kind, text in lines:
        font = ImageFont.truetype(F + (hf if kind == "h" else bf), 64 if kind == "h" else 50)
        if kind == "h":
            y += 25
        layer = Image.new("RGBA", (W, 130), (0, 0, 0, 0))
        x = 0.0
        drift = 0.0
        size0 = font.size
        for ch in text:
            sz = int(size0 * random.uniform(0.86, 1.14))
            f2 = ImageFont.truetype(font.path, sz)
            g = Image.new("RGBA", (sz * 2, sz * 2), (0, 0, 0, 0))
            ink = (random.randint(15, 45), random.randint(30, 55), random.randint(120, 160), 255)
            ImageDraw.Draw(g).text((sz // 2, sz // 3), ch, font=f2, fill=ink)
            g = g.rotate(random.uniform(-9, 9), resample=Image.BICUBIC)
            drift += random.uniform(-1.6, 1.6)
            drift = max(-9, min(9, drift))
            layer.paste(g, (int(x) - sz // 2, int(10 + drift + random.uniform(-3, 3))), g)
            x += f2.getlength(ch) * random.uniform(0.82, 1.08) + (random.uniform(4, 12) if ch == " " else 0)
        layer = layer.rotate(random.uniform(-1.8, 1.8), resample=Image.BICUBIC, expand=False)
        im.paste(layer, (95 + random.randint(-10, 15), y), layer)
        if kind == "h":
            w = d.textlength(text, font=font)
            d.line([(100, y + 95), (100 + w, y + 97)], fill=(25, 40, 140), width=3)
        y += 105 if kind == "h" else 88
        gt.append(text)
    im = im.filter(ImageFilter.GaussianBlur(0.9))
    im = im.resize((W * 2 // 3, H * 2 // 3), Image.LANCZOS).resize((W, H), Image.BILINEAR)
    im.save(f"hw{n}.png", optimize=True)
    open(f"hw{n}.txt", "w", encoding="utf-8").write("\n".join(gt) + "\n")
    print(n, y)
