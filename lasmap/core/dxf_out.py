"""Zapis szkicu mapy zasadniczej do DXF wg pliku standardu (JSON).

Wejście w PL-2000: kolumny (X=północ, Y=wschód, H). W DXF: x = Y, y = X, z = H.
"""
import json
from pathlib import Path
import numpy as np
import ezdxf
from ezdxf.enums import TextEntityAlignment
from shapely.geometry import Polygon

DEFAULT_STD = Path(__file__).resolve().parent.parent / "standard_mapa_zasadnicza.json"


def load_standard(path: str | None = None) -> dict:
    with open(path or DEFAULT_STD, encoding="utf-8") as f:
        return json.load(f)


def _mm(v_mm: float, scale: int) -> float:
    return v_mm * scale / 1000.0


def write_dxf(path: str, spots: np.ndarray, buildings: list[Polygon],
              std: dict, scale: int) -> None:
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

    doc.saveas(path)
