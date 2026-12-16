"""Zapis mapy do DXF wg pliku standardu (JSON) — znaki umowne z załącznika nr 4
do rozporządzenia w sprawie BDOT500 i mapy zasadniczej (Dz.U. 2021 poz. 1385).

Wejście w PL-2000: kolumny (X=północ, Y=wschód, H). W DXF: x = Y, y = X, z = H.
Wymiary znaków w standardzie są w mm na papierze; na rysunku (w metrach) mnoży się je
przez skalę / 1000.
"""
import json
import math
import sys
from datetime import date
from pathlib import Path
import numpy as np
import ezdxf
from ezdxf import bbox
from ezdxf.enums import TextEntityAlignment
from shapely import STRtree
from shapely.geometry import LineString, Polygon, Point, box

from .sheet import sheets_500

DEFAULT_STD = Path(__file__).resolve().parent.parent / "standard_mapa_zasadnicza.json"
# wersja exe: plik standardu obok Las2Map.exe — użytkownik może go edytować, a aktualizacja
# go nie nadpisuje; ustawień, których w nim brak, szuka się w pliku domyślnym z programu
BESIDE_STD = (Path(sys.executable).resolve().parent / "standard_mapa_zasadnicza.json"
              if getattr(sys, "frozen", False) else None)

BYBLOCK = 0
LW_BYBLOCK = -2
_LW_VALID = (0, 5, 9, 13, 15, 18, 20, 25, 30, 35, 40, 50, 53, 60, 70, 80, 90, 100)


def load_standard(path: str | None = None) -> dict:
    """Standard domyślny, nadpisany kluczami z pliku użytkownika (starsze pliki bez
    nowych sekcji dalej działają)."""
    with open(DEFAULT_STD, encoding="utf-8") as f:
        std = json.load(f)
    for p in (BESIDE_STD, path):
        if p and Path(p).is_file() and Path(p).resolve() != DEFAULT_STD:
            with open(p, encoding="utf-8") as f:
                for k, v in json.load(f).items():
                    if isinstance(v, dict) and isinstance(std.get(k), dict):
                        std[k].update(v)
                    else:
                        std[k] = v
    return std


class _Units:
    """Przeliczanie mm z rozporządzenia (skala 1:500) na metry rysunku.
    W innych skalach znaki pomniejsza się o 25%, linie 0,5→0,35 i 0,35→0,25 mm."""

    def __init__(self, scale: int):
        self.scale = scale
        self.k = 1.0 if scale <= 500 else 0.75

    def m(self, v_mm: float) -> float:            # rozmiar znaku -> metry
        return v_mm * self.k * self.scale / 1000.0

    def paper(self, v_mm: float) -> float:        # odległość na papierze bez pomniejszania
        return v_mm * self.scale / 1000.0

    def lw(self, line_mm: float) -> int:          # grubość linii -> lineweight DXF
        if self.k != 1.0:
            line_mm = {0.5: 0.35, 0.35: 0.25}.get(round(line_mm, 2), line_mm)
        v = round(line_mm * 100)
        return min(_LW_VALID, key=lambda a: abs(a - v))


def _layer(doc, name, rgb, lw=None, linetype=None):
    if name in doc.layers:
        return
    black = tuple(rgb) == (0, 0, 0)
    lay = doc.layers.add(name, color=7 if black else 3)
    if not black:
        # czarny zostaje kolorem 7: na ekranie dopasowuje się do tła (na ciemnym tle
        # AutoCAD kolor RGB 0,0,0 byłby niewidoczny), na wydruku jest czarny
        lay.rgb = tuple(rgb)
    if lw is not None:
        lay.dxf.lineweight = lw
    if linetype:
        lay.dxf.linetype = linetype


def _dot(blk, r):
    """Wypełniona kropka o promieniu r (kolor i grubość z wstawienia)."""
    att = {"color": BYBLOCK, "lineweight": LW_BYBLOCK}
    blk.add_circle((0, 0), r, dxfattribs=att)
    h = blk.add_hatch(color=BYBLOCK)
    h.paths.add_edge_path().add_arc((0, 0), r, 0, 360)


def _make_blocks(doc, std, u: _Units):
    att = {"color": BYBLOCK, "lineweight": LW_BYBLOCK}
    sp = std["pikieta"]
    _dot(doc.blocks.new(sp["block"]), u.m(sp["dot_diameter_mm"]) / 2)

    # OTZL drzewo liściaste: pięć „listków” (łuki r=0,8 mm wokół środka, zasięg ok. 1,5 mm)
    # i kropka 0,2 mm w środku
    tr = doc.blocks.new(std["drzewo"]["block"])
    rc, rl = u.m(0.8), u.m(0.7)
    for k in range(5):
        a = 90 + k * 72
        cx, cy = rc * math.cos(math.radians(a)), rc * math.sin(math.radians(a))
        tr.add_arc((cx, cy), rl, a - 80, a + 80, dxfattribs=att)
    _dot(tr, u.m(0.2) / 2)

    # SUPP słup: okrąg średnicy 1,0 mm
    sl = std["slup"]
    doc.blocks.new(sl["block"]).add_circle((0, 0), u.m(sl["diameter_mm"]) / 2, dxfattribs=att)

    # OTOO ogrodzenie: kropka 0,7 mm
    fe = std["ogrodzenie"]
    _dot(doc.blocks.new(fe["block"]), u.m(fe["dot_mm"]) / 2)


def _pts(line):
    """Linia w (c0=X północ, c1=Y wschód) -> lista punktów DXF (x=Y, y=X)."""
    return [(float(y), float(x)) for x, y in np.asarray(line.coords)[:, :2]]


def _line(msp, line, layer):
    pts = _pts(line)
    if len(pts) >= 2:
        msp.add_lwpolyline(pts, dxfattribs={"layer": layer})


def _text(msp, s, pos, h, layer, style, align=TextEntityAlignment.LEFT, **att):
    t = msp.add_text(s, height=h, dxfattribs={"layer": layer, "style": style, **att})
    t.set_placement(pos, align=align)
    return t


def storey_label(n: int | None, std: dict) -> str:
    bd = std["budynek"]
    return f'{bd["function_unknown"]}{n if n else ""}'


def _spot_labels(spots, buildings, features, fmt, th, off, u):
    """Rozmieść opisy wokół nieprzesuwanych pikiet. Geometria w osiach (N, E)."""
    fixed = list(buildings)
    fixed.extend(Point(x, y) for x, y, _ in spots)
    if features is not None:
        fixed.extend(features.walls + features.kerbs + features.fences)
        for slope in features.slopes:
            fixed.extend(slope["top"] + slope["bottom"] + slope["hachures"])
        fixed.extend(Point(x, y).buffer(u.m(1.5)) for x, y, *_ in features.trees)
        fixed.extend(Point(x, y).buffer(u.m(0.5)) for x, y, _ in features.poles)
    index = STRtree(fixed)
    placed = {}
    for X, Y, H in spots:
        label = fmt.format(H)
        width = th * 0.86 * len(label)
        key = (math.floor(X / (16 * th)), math.floor(Y / (16 * th)))
        nearby = [r for i in range(key[0] - 1, key[0] + 2)
                  for j in range(key[1] - 1, key[1] + 2) for r in placed.get((i, j), ())]
        best = math.inf
        for dx, dy in ((off, off), (off, -off - th), (-off - width, off),
                       (-off - width, -off - th), (-width / 2, off), (-width / 2, -off - th)):
            x, y = Y + dx, X + dy
            rect = box(y - 0.2 * th, x - 0.1 * th, y + 1.15 * th, x + width + 0.1 * th)
            score = len(index.query(rect, predicate="intersects"))
            score += 5 * sum(rect.intersects(r) for r in nearby)
            if score < best:
                best, pos, bounds = score, (x, y), rect
            if not best:
                break
        placed.setdefault(key, []).append(bounds)
        yield label, pos


def write_dxf(path: str, spots: np.ndarray, buildings: list[Polygon],
              std: dict, scale: int, features=None, storeys=None, meta=None) -> None:
    """storeys: liczba kondygnacji nadziemnych dla każdego budynku (albo None);
    meta: dict(source=nazwa pliku LAS) do opisów pozaramkowych."""
    u = _Units(scale)
    doc = ezdxf.new(std.get("dxf_version", "R2018"), setup=True)
    doc.units = ezdxf.units.M
    doc.header["$LWDISPLAY"] = 1
    ts = std["text_style"]
    doc.styles.new(ts["name"], dxfattribs={"font": ts["font"]})
    style = ts["name"]
    _make_blocks(doc, std, u)
    msp = doc.modelspace()

    sp, bd = std["pikieta"], std["budynek"]
    _layer(doc, sp["layer"], sp["rgb"], u.lw(0.18))
    _layer(doc, sp["text_layer"], sp["rgb"])
    _layer(doc, bd["layer"], bd["rgb"], u.lw(bd["line_mm"]))
    _layer(doc, bd["text_layer"], bd["rgb"])

    th = u.m(sp["text_height_mm"])
    off = u.m(sp["text_offset_mm"])
    fmt = f"{{:.{sp['decimals']}f}}"
    labels = _spot_labels(spots, buildings, features, fmt, th, off, u)
    for (X, Y, H), (label, pos) in zip(spots, labels):
        msp.add_blockref(sp["block"], (Y, X, H), dxfattribs={"layer": sp["layer"]})
        _text(msp, label, pos, th, sp["text_layer"], style)

    bh = u.m(bd["text_height_mm"])
    for i, poly in enumerate(buildings):
        msp.add_lwpolyline(_pts(poly.exterior)[:-1], close=True,
                           dxfattribs={"layer": bd["layer"]})
        n = storeys[i] if storeys is not None and i < len(storeys) else None
        c = poly.representative_point()
        _text(msp, storey_label(n, std), (c.y, c.x), bh, bd["text_layer"], style,
              align=TextEntityAlignment.MIDDLE_CENTER)

    present = {"pikieta": len(spots) > 0, "budynek": len(buildings) > 0}
    if features is not None:
        present.update(_write_features(doc, msp, features, std, u))
    fr = std.get("ramka", {})
    if fr.get("enabled", True):
        _frame(doc, msp, std, u, present, meta or {})
    doc.saveas(path)


def _dots_along(msp, line, block, layer, step):
    """Kropki ogrodzenia na końcach, załamaniach i co `step` metrów."""
    coords = np.asarray(line.coords)[:, :2]
    pts = [coords[0], coords[-1]]
    if line.length > step:
        pts += [np.array(line.interpolate(d).coords[0])
                for d in np.arange(step, line.length - step * 0.5, step)]
    for x, y in pts:
        msp.add_blockref(block, (float(y), float(x)), dxfattribs={"layer": layer})


def _write_features(doc, msp, f, std: dict, u: _Units) -> dict:
    tr, sl = std["drzewo"], std["slup"]
    fe, kr, sk, sc = std["ogrodzenie"], std["kraweznik"], std["skarpa"], std["sciana"]
    for key in ("sciana", "drzewo", "slup", "ogrodzenie", "kraweznik"):
        s = std[key]
        _layer(doc, s["layer"], s["rgb"], u.lw(s["line_mm"]))
    dash = [u.m(v) for v in sk.get("dash_mm", [2.0, 1.0])]
    doc.linetypes.add("OTRK_KRESKA", pattern=[dash[0] + dash[1], dash[0], -dash[1]],
                      description="skarpa nieumocniona 2,0/1,0 mm")
    _layer(doc, sk["layer"], sk["rgb"], u.lw(sk["line_mm"]), linetype="OTRK_KRESKA")
    _layer(doc, sk["hachure_layer"], sk["rgb"], u.lw(sk["line_mm"]))

    for ln in f.walls:
        _line(msp, ln, sc["layer"])
    for X, Y, H, _r in f.trees:
        msp.add_blockref(tr["block"], (Y, X, H), dxfattribs={"layer": tr["layer"]})
    for X, Y, H in f.poles:
        msp.add_blockref(sl["block"], (Y, X, H), dxfattribs={"layer": sl["layer"]})
    step = u.paper(fe["dot_spacing_mm"])
    for ln in f.fences:
        _line(msp, ln, fe["layer"])
        _dots_along(msp, ln, fe["block"], fe["layer"], step)
    for ln in f.kerbs:
        _line(msp, ln, kr["layer"])
    for s in f.slopes:
        for ln in s["top"] + s["bottom"]:
            _line(msp, ln, sk["layer"])
        for ln in s["hachures"]:
            _line(msp, ln, sk["hachure_layer"])
    return {"drzewo": len(f.trees) > 0, "slup": len(f.poles) > 0,
            "ogrodzenie": len(f.fences) > 0, "kraweznik": len(f.kerbs) > 0,
            "skarpa": len(f.slopes) > 0, "sciana": len(f.walls) > 0}


# --- ramka, siatka krzyży, opisy pozaramkowe, objaśnienia ----------------------------

LEGEND_NAMES = [
    ("pikieta", "pikieta (wysokość terenu)"),
    ("budynek", "budynek: rodzaj i kondygnacje (? — do uzupełnienia)"),
    ("sciana", "kontur budynku niedomknięty"),
    ("drzewo", "drzewo"),
    ("slup", "słup"),
    ("ogrodzenie", "ogrodzenie trwałe"),
    ("kraweznik", "krawężnik"),
    ("skarpa", "skarpa nieumocniona"),
]


def _frame(doc, msp, std, u: _Units, present: dict, meta: dict):
    fr, style = std["ramka"], std["text_style"]["name"]
    ext = bbox.extents(msp, fast=True)
    if not ext.has_data:
        return
    for name in (fr["layer"], fr["grid_layer"], fr["text_layer"], fr["legend_layer"]):
        _layer(doc, name, (0, 0, 0), u.lw(fr["line_mm"] if name == fr["layer"] else 0.18))

    g = u.paper(fr["grid_mm"])                     # oczko siatki w metrach (1:500 -> 50 m)
    pad = u.paper(5)
    x0 = math.floor((ext.extmin.x - pad) / g) * g     # x = Y (wschód)
    y0 = math.floor((ext.extmin.y - pad) / g) * g     # y = X (północ)
    x1 = math.ceil((ext.extmax.x + pad) / g) * g
    y1 = math.ceil((ext.extmax.y + pad) / g) * g
    msp.add_lwpolyline([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], close=True,
                       dxfattribs={"layer": fr["layer"]})

    # krzyże siatki kwadratów co 10 cm na papierze, opisy współrzędnych na ramce
    c = u.paper(fr["cross_mm"]) / 2
    th = u.paper(fr["text_height_mm"])
    for x in np.arange(x0, x1 + g / 2, g):
        for y in np.arange(y0, y1 + g / 2, g):
            if x0 < x < x1 and y0 < y < y1:
                msp.add_line((x - c, y), (x + c, y), dxfattribs={"layer": fr["grid_layer"]})
                msp.add_line((x, y - c), (x, y + c), dxfattribs={"layer": fr["grid_layer"]})
    for x in np.arange(x0, x1 + g / 2, g):        # Y na dolnej krawędzi
        _text(msp, f"{x:.0f}", (x, y0 - th * 0.8), th, fr["text_layer"], style,
              align=TextEntityAlignment.TOP_CENTER)
    for y in np.arange(y0 + g, y1 + g / 2, g):    # X na lewej krawędzi, pionowo (bez rogu)
        _text(msp, f"{y:.0f}", (x0 - th * 0.8, y), th, fr["text_layer"], style,
              align=TextEntityAlignment.BOTTOM_CENTER, rotation=90)

    # opisy pozaramkowe (§ 10 ust. 4: skala i lokalizacja obszaru)
    tt = u.paper(fr["title_height_mm"])
    _text(msp, f"Skala 1:{u.scale}", (x0, y1 + tt * 0.8), tt, fr["text_layer"], style)
    sheets = sheets_500(y0, x0, y1, x1)
    if sheets:
        more = f" (+{len(sheets) - 3})" if len(sheets) > 3 else ""
        loc = "Godło arkusza 1:500: " + ", ".join(sheets[:3]) + more
        zone = int(x0 // 1_000_000)
        crs = f"Układ współrzędnych PL-2000, strefa {zone} (EPSG:{2171 + zone})"
    else:
        loc = "Układ lokalny skanera — bez godła (brak punktów dostosowania)"
        crs = "Współrzędne lokalne chmury punktów"
    _text(msp, loc, (x1, y1 + tt * 0.8), tt, fr["text_layer"], style,
          align=TextEntityAlignment.BOTTOM_RIGHT)
    src = meta.get("source", "")
    foot = [crs,
            f"Opracowano automatycznie z chmury punktów {src} programem Las2Map, "
            f"{date.today():%Y-%m-%d}. Treść wymaga weryfikacji przez geodetę."]
    for i, s in enumerate(foot):
        _text(msp, s, (x0, y0 - th * 3.2 - i * th * 1.7), th, fr["text_layer"], style,
              align=TextEntityAlignment.TOP_LEFT)

    _legend(msp, std, u, present, x1 + u.paper(10), y1, style)


def _legend(msp, std, u: _Units, present: dict, lx, ly, style):
    fr = std["ramka"]
    lay = fr["legend_layer"]
    th = u.paper(fr["text_height_mm"])
    row = u.paper(7)
    _text(msp, "Objaśnienia", (lx, ly), u.paper(fr["title_height_mm"]), lay, style,
          align=TextEntityAlignment.TOP_LEFT)
    y = ly - row * 1.3
    sw = u.paper(10)                             # szerokość próbki znaku
    for key, name in LEGEND_NAMES:
        if not present.get(key):
            continue
        s = std[key]
        att = ({"layer": lay, "color": 7} if tuple(s["rgb"]) == (0, 0, 0) else
               {"layer": lay, "true_color": ezdxf.colors.rgb2int(tuple(s["rgb"]))})
        if "line_mm" in s:
            att["lineweight"] = u.lw(s["line_mm"])
        cy = y - row / 2
        if key in ("pikieta", "drzewo", "slup"):
            msp.add_blockref(s["block"], (lx + sw / 2, cy), dxfattribs=att)
            if key == "pikieta":
                _text(msp, "12.34", (lx + sw / 2 + u.m(s["text_offset_mm"]),
                                     cy + u.m(s["text_offset_mm"])),
                      u.m(s["text_height_mm"]), lay, style)
        elif key in ("budynek", "sciana"):
            h = row * 0.7
            pts = [(lx, cy - h / 2), (lx + sw, cy - h / 2), (lx + sw, cy + h / 2), (lx, cy + h / 2)]
            if key == "budynek":
                msp.add_lwpolyline(pts, close=True, dxfattribs=att)
                _text(msp, storey_label(2, std), (lx + sw / 2, cy), u.m(s["text_height_mm"]),
                      lay, style, align=TextEntityAlignment.MIDDLE_CENTER)
            else:
                msp.add_lwpolyline(pts[:3], dxfattribs=att)
        elif key == "skarpa":
            h = row * 0.7
            msp.add_line((lx, cy + h / 2), (lx + sw, cy + h / 2),
                         dxfattribs={**att, "linetype": "OTRK_KRESKA"})
            for k, t in enumerate(np.linspace(0.1, 0.9, 5)):
                ln = h if k % 2 == 0 else h / 2
                msp.add_line((lx + sw * t, cy + h / 2), (lx + sw * t, cy + h / 2 - ln),
                             dxfattribs=att)
        else:
            msp.add_line((lx, cy), (lx + sw, cy), dxfattribs=att)
            if key == "ogrodzenie":
                for t in (lx, lx + sw):
                    msp.add_blockref(s["block"], (t, cy), dxfattribs=att)
        _text(msp, name, (lx + sw + u.paper(3), cy), th, lay, style,
              align=TextEntityAlignment.MIDDLE_LEFT)
        y -= row
