"""Zapis szkicu mapy zasadniczej do DXF wg pliku standardu (JSON).

Wejście w PL-2000: kolumny (X=północ, Y=wschód, H). W DXF: x = Y, y = X, z = H.
"""
import json
import sys
from pathlib import Path
import numpy as np
import ezdxf
from ezdxf.enums import TextEntityAlignment
from shapely.geometry import Polygon

DEFAULT_STD = Path(__file__).resolve().parent.parent / "standard_mapa_zasadnicza.json"
if getattr(sys, "frozen", False):
    # wersja exe: plik standardu obok LasMap.exe, żeby dało się go edytować
    _beside = Path(sys.executable).resolve().parent / "standard_mapa_zasadnicza.json"
    if _beside.is_file():
        DEFAULT_STD = _beside


def load_standard(path: str | None = None) -> dict:
    """Standard domyślny, nadpisany kluczami z pliku użytkownika (starsze pliki bez
    sekcji etapu 2 dalej działają)."""
    with open(DEFAULT_STD, encoding="utf-8") as f:
        std = json.load(f)
    if path:
        with open(path, encoding="utf-8") as f:
            for k, v in json.load(f).items():
                if isinstance(v, dict) and isinstance(std.get(k), dict):
                    std[k].update(v)
                else:
                    std[k] = v
    return std


def _mm(v_mm: float, scale: int) -> float:
    return v_mm * scale / 1000.0


def _dot_block(doc, name: str, diameter: float, filled: bool):
    blk = doc.blocks.new(name)
    r = diameter / 2
    blk.add_circle((0, 0), r)
    if filled:
        h = blk.add_hatch(color=256)
        h.paths.add_edge_path().add_arc((0, 0), r, 0, 360)
    blk.add_point((0, 0))


def _line(msp, line, layer):
    """Linia w (c0=X północ, c1=Y wschód) -> DXF (x=Y, y=X)."""
    pts = [(y, x) for x, y in np.asarray(line.coords)[:, :2]]
    if len(pts) >= 2:
        msp.add_lwpolyline(pts, dxfattribs={"layer": layer})


def write_dxf(path: str, spots: np.ndarray, buildings: list[Polygon],
              std: dict, scale: int, features=None) -> None:
    doc = ezdxf.new(std.get("dxf_version", "R2018"), setup=False)
    doc.units = ezdxf.units.M
    ts = std["text_style"]
    doc.styles.new(ts["name"], dxfattribs={"font": ts["font"]})

    sp, bd = std["pikieta"], std["budynek"]
    doc.layers.add(sp["layer"], color=sp["color"])
    doc.layers.add(sp["text_layer"], color=sp["text_color"])
    doc.layers.add(bd["layer"], color=bd["color"], lineweight=bd["lineweight"])
    doc.layers.add(bd["note_layer"], color=bd["note_color"])

    # blok pikiety: wypełniona kropka
    r = _mm(sp["dot_diameter_mm"], scale) / 2
    blk = doc.blocks.new(sp["block"])
    blk.add_circle((0, 0), r)
    h = blk.add_hatch(color=256)
    h.paths.add_edge_path().add_arc((0, 0), r, 0, 360)
    blk.add_point((0, 0))

    msp = doc.modelspace()
    th = _mm(sp["text_height_mm"], scale)
    off = _mm(sp["text_offset_mm"], scale)
    fmt = f"{{:.{sp['decimals']}f}}"
    for X, Y, H in spots:
        msp.add_blockref(sp["block"], (Y, X, H), dxfattribs={"layer": sp["layer"]})
        t = msp.add_text(fmt.format(H), height=th,
                         dxfattribs={"layer": sp["text_layer"], "style": ts["name"]})
        t.set_placement((Y + off, X + off * 0.3), align=TextEntityAlignment.LEFT)

    nh = _mm(bd["note_height_mm"], scale)
    for poly in buildings:
        pts = [(y, x) for x, y in np.asarray(poly.exterior.coords)[:-1]]
        msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": bd["layer"]})
        c = poly.representative_point()
        n = msp.add_text(bd["note_text"], height=nh,
                         dxfattribs={"layer": bd["note_layer"], "style": ts["name"]})
        n.set_placement((c.y, c.x), align=TextEntityAlignment.MIDDLE_CENTER)

    if features is not None:
        _write_features(doc, msp, features, std, scale)
    doc.saveas(path)


def _write_features(doc, msp, f, std: dict, scale: int) -> None:
    tr, sl = std["drzewo"], std["slup"]
    fe, kr, sk = std["ogrodzenie"], std["kraweznik"], std["skarpa"]
    sc = std["sciana"]
    doc.layers.add(sc["layer"], color=sc["color"])
    for ln in f.walls:
        _line(msp, ln, sc["layer"])
    doc.layers.add(tr["layer"], color=tr["color"])
    doc.layers.add(sl["layer"], color=sl["color"])
    doc.layers.add(fe["layer"], color=fe["color"])
    doc.layers.add(kr["layer"], color=kr["color"])
    doc.layers.add(sk["layer"], color=sk["color"])
    doc.layers.add(sk["hachure_layer"], color=sk["hachure_color"])
    _dot_block(doc, tr["block"], _mm(tr["diameter_mm"], scale), filled=False)
    _dot_block(doc, sl["block"], _mm(sl["diameter_mm"], scale), filled=True)
    for X, Y, H, _r in f.trees:
        msp.add_blockref(tr["block"], (Y, X, H), dxfattribs={"layer": tr["layer"]})
    for X, Y, H in f.poles:
        msp.add_blockref(sl["block"], (Y, X, H), dxfattribs={"layer": sl["layer"]})
    for ln in f.fences:
        _line(msp, ln, fe["layer"])
    for ln in f.kerbs:
        _line(msp, ln, kr["layer"])
    for s in f.slopes:
        for ln in s["top"] + s["bottom"]:
            _line(msp, ln, sk["layer"])
        for ln in s["hachures"]:
            _line(msp, ln, sk["hachure_layer"])
