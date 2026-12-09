"""Rysuje ikonę programu: chmura punktów (lewy dół) przechodzi w mapę (prawa góra).

Uruchom: python tools/make_icon.py  ->  lasmap/gui/assets/lasmap.png i lasmap.ico
"""
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw

S = 1024
OUT = Path(__file__).resolve().parent.parent / "lasmap" / "gui" / "assets"


def draw() -> Image.Image:
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, S - 1, S - 1], radius=200, fill=255)

    # tło: ciemne, z lekkim gradientem
    yy, xx = np.mgrid[0:S, 0:S] / S
    bg = np.zeros((S, S, 4), np.uint8)
    bg[..., 0] = (22 + 18 * yy).astype(np.uint8)
    bg[..., 1] = (34 + 22 * yy).astype(np.uint8)
    bg[..., 2] = (52 + 30 * yy).astype(np.uint8)
    bg[..., 3] = 255
    base = Image.fromarray(bg, "RGBA")

    # papier mapy: prawa górna część, granica po przekątnej
    paper = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    pd = ImageDraw.Draw(paper)
    pd.polygon([(S * 0.18, 0), (S, 0), (S, S * 0.82)], fill=(244, 240, 228, 255))
    # siatka kartograficzna na papierze
    for k in range(1, 4):
        v = S * k / 4
        pd.line([(v, 0), (v, S)], fill=(214, 208, 192, 255), width=6)
        pd.line([(0, v), (S, v)], fill=(214, 208, 192, 255), width=6)
    tri = Image.new("L", (S, S), 0)
    ImageDraw.Draw(tri).polygon([(S * 0.18, 0), (S, 0), (S, S * 0.82)], fill=255)
    base.paste(paper, (0, 0), tri)

    d = ImageDraw.Draw(base)
    # obrys budynku (kąty proste), czerwony jak warstwa BUBD
    bld = [(500, 120), (890, 120), (890, 520), (720, 520), (720, 340), (500, 340)]
    d.line(bld + [bld[0]], fill=(214, 40, 40, 255), width=64, joint="curve")
    for x, y in bld:   # zaokrąglone narożniki linii
        d.ellipse([x - 32, y - 32, x + 32, y + 32], fill=(214, 40, 40, 255))
    # pikieta
    d.ellipse([560, 420, 620, 480], fill=(30, 30, 30, 255))

    # chmura punktów: lewy dół, kolor wg „wysokości”, gęstnieje ku przekątnej
    rng = np.random.default_rng(7)
    pts = []
    for _ in range(20000):           # ograniczona liczba prób
        if len(pts) >= 40:
            break
        x, y = rng.uniform(40, S - 40, 2)
        t = x / S + (S - y) / S                       # < 1: poniżej przekątnej
        if t < 0.88 and all((x - a) ** 2 + (y - b) ** 2 > 82 ** 2 for a, b in pts):
            pts.append((x, y))
    for x, y in pts:
        h = np.clip((S - y) / S * 1.3 - 0.1, 0, 1)
        col = (int(60 + 195 * h), int(120 + 110 * h), int(200 - 160 * h), 255)
        r = rng.uniform(22, 34)
        d.ellipse([x - r, y - r, x + r, y + r], fill=col)

    out = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    out.paste(base, (0, 0), mask)
    return out


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    img = draw()
    img.resize((256, 256), Image.LANCZOS).save(OUT / "lasmap.png")
    img.save(OUT / "lasmap.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64),
                                       (128, 128), (256, 256)])
    print(OUT)


if __name__ == "__main__":
    main()
