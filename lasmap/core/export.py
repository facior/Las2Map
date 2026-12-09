"""Zapis mapy do dodatkowych formatów: PDF, PNG (z DXF), GeoJSON, TXT pikiet.

Konwencja wejścia jak w dxf_out: kolumny (X=północ, Y=wschód, H).
"""
from datetime import date
import json
import os
import numpy as np

# format -> (rozszerzenie / sufiks pliku, opis dla użytkownika)
FORMATS = {
    "dxf": (".dxf", "DXF (CAD, C-Geo, EWMAPA)"),
    "dwg": (".dwg", "DWG (AutoCAD; wymaga ODA File Converter)"),
    "pdf": (".pdf", "PDF do wydruku w skali mapy"),
    "png": (".png", "PNG — obraz mapy"),
    "geojson": (".geojson", "GeoJSON (QGIS / GIS)"),
    "txt": ("_pikiety.txt", "TXT pikiet: nr X Y H"),
}
MAX_PX = 8000   # największy bok obrazu PNG


def out_path(base: str, fmt: str) -> str:
    return base + FORMATS[fmt][0]


def pl2000_epsg(Y_east: np.ndarray):
    """EPSG strefy PL-2000 z pierwszej cyfry współrzędnej Y (5..8 mln), inaczej None."""
    if len(Y_east) == 0:
        return None
    zone = np.floor(np.median(Y_east) / 1_000_000)
    if 5 <= zone <= 8 and np.all(np.floor(Y_east / 1_000_000) == zone):
        return 2176 + int(zone) - 5
    return None


# --- TXT pikiet -------------------------------------------------------------------
def write_points_txt(path: str, spots: np.ndarray) -> None:
    """Jedna pikieta w linii: nr X Y H (X = północ, jak w PL-2000)."""
    with open(path, "w", encoding="utf-8") as f:
        for i, (X, Y, H) in enumerate(spots, 1):
            f.write(f"{i} {X:.2f} {Y:.2f} {H:.2f}\n")


# --- GeoJSON ----------------------------------------------------------------------
def _ls(line):
    return [[float(y), float(x)] for x, y in np.asarray(line.coords)[:, :2]]


def write_geojson(path: str, spots, buildings, features, std: dict) -> None:
    feats = []

    def add(geom_type, coords, layer, kind, **props):
        feats.append({"type": "Feature",
                      "geometry": {"type": geom_type, "coordinates": coords},
                      "properties": {"warstwa": layer, "obiekt": kind, **props}})
    sp = std["pikieta"]
    for X, Y, H in spots:
        add("Point", [float(Y), float(X), float(H)], sp["layer"], "pikieta", H=round(float(H), 2))
    for poly in buildings:
        ring = [[float(y), float(x)] for x, y in np.asarray(poly.exterior.coords)]
        add("Polygon", [ring], std["budynek"]["layer"], "budynek", uwaga="do weryfikacji")
    ys = [Y for _, Y, _ in spots]
    if features is not None:
        for X, Y, H, r in features.trees:
            add("Point", [float(Y), float(X), float(H)], std["drzewo"]["layer"], "drzewo",
                srednica_pnia=round(2 * float(r), 2))
            ys.append(Y)
        for X, Y, H in features.poles:
            add("Point", [float(Y), float(X), float(H)], std["slup"]["layer"], "słup")
        for kind, key, lines in (("ogrodzenie", "ogrodzenie", features.fences),
                                 ("krawężnik", "kraweznik", features.kerbs),
                                 ("ściana budynku", "sciana", features.walls)):
            for ln in lines:
                add("LineString", _ls(ln), std[key]["layer"], kind)
        sk = std["skarpa"]
        for i, s in enumerate(features.slopes, 1):
            for part, lines, layer in (("górna krawędź", s["top"], sk["layer"]),
                                       ("dolna krawędź", s["bottom"], sk["layer"]),
                                       ("kreska", s["hachures"], sk["hachure_layer"])):
                for ln in lines:
                    add("LineString", _ls(ln), layer, "skarpa", czesc=part, nr=i)
    for poly in buildings:
        ys.extend(np.asarray(poly.exterior.coords)[:, 1])
    doc = {"type": "FeatureCollection", "name": os.path.splitext(os.path.basename(path))[0],
           "features": feats}
    epsg = pl2000_epsg(np.asarray(ys, float))
    if epsg:  # QGIS czyta to pole; bez niego współrzędne lokalne
        doc["crs"] = {"type": "name", "properties": {"name": f"urn:ogc:def:crs:EPSG::{epsg}"}}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False)


# --- PDF / PNG --------------------------------------------------------------------
def render_map(dxf_path: str, path: str, scale: int, title: str = "") -> None:
    """Rysuje DXF na białym tle w skali mapy (PDF: wymiary arkusza wg skali;
    PNG: ta sama kompozycja, rozdzielczość dobrana do rozmiaru)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import ezdxf
    from ezdxf import bbox
    from ezdxf.addons.drawing import Frontend, RenderContext
    from ezdxf.addons.drawing.config import BackgroundPolicy, Configuration
    from ezdxf.addons.drawing.matplotlib import MatplotlibBackend

    doc = ezdxf.readfile(dxf_path)
    msp = doc.modelspace()
    ext = bbox.extents(msp, fast=True)
    if not ext.has_data:
        raise ValueError("Mapa jest pusta — nie ma czego zapisać do " + path)
    (x0, y0, _), (x1, y1, _) = ext.extmin, ext.extmax
    pad = max(x1 - x0, y1 - y0) * 0.02 + 1.0
    x0, y0, x1, y1 = x0 - pad, y0 - pad, x1 + pad, y1 + pad
    w_m, h_m = x1 - x0, y1 - y0
    margin, title_h = 0.015, 0.012            # [m na papierze]
    map_w, map_h = w_m / scale, h_m / scale
    # co najmniej arkusz A4 poziomo — mała mapa leży na środku, nadal w skali
    paper_w = max(map_w + 2 * margin, 0.297)
    paper_h = max(map_h + 2 * margin + title_h, 0.210)
    left = (paper_w - map_w) / 2
    bottom = margin + title_h + (paper_h - map_h - 2 * margin - title_h) / 2
    inch = 0.0254
    fig = plt.figure(figsize=(paper_w / inch, paper_h / inch))
    ax = fig.add_axes([left / paper_w, bottom / paper_h, map_w / paper_w, map_h / paper_h])
    cfg = Configuration(background_policy=BackgroundPolicy.WHITE)
    Frontend(RenderContext(doc), MatplotlibBackend(ax), config=cfg).draw_layout(
        msp, finalize=False)
    ax.set_xlim(x0, x1)
    ax.set_ylim(y0, y1)
    ax.set_aspect("equal")
    ax.set_xticks([])
    ax.set_yticks([])
    from matplotlib.patches import Rectangle
    ax.add_patch(Rectangle((x0, y0), w_m, h_m, fill=False, lw=1.0, color="black"))  # ramka
    epsg = None
    try:
        epsg = pl2000_epsg(np.array([x0, x1]))
    except Exception:  # noqa: BLE001 — sam opis, nie wpływa na rysunek
        pass
    crs = f"PL-2000 (EPSG:{epsg})" if epsg else "układ lokalny skanera"
    fig.text(margin / paper_w, margin * 0.6 / paper_h,
             f"{title}   |   szkic mapy zasadniczej — do weryfikacji   |   skala 1:{scale}"
             f"   |   {crs}   |   {date.today():%Y-%m-%d}   |   LasMap",
             fontsize=7, va="bottom", ha="left")
    if path.lower().endswith(".png"):
        dpi = min(200, MAX_PX / max(fig.get_size_inches()))
        fig.savefig(path, dpi=dpi, facecolor="white")
    else:
        fig.savefig(path, facecolor="white")
    plt.close(fig)
