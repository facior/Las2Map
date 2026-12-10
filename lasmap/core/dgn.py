"""Zapis mapy do DGN (MicroStation, format V7) przez sterownik DGN biblioteki GDAL.

GDAL przychodzi z pakietem pyogrio; jego interfejs nie pozwala ustawić koloru, grubości
ani tekstów, więc woła się funkcje C biblioteki bezpośrednio (ctypes).

Źródłem jest gotowy plik DXF — DGN ma tę samą treść: bloki są rozbijane na elementy,
łuki i okręgi na krótkie odcinki, warstwy stają się poziomami 1–63 (V7 nie ma nazw
poziomów, więc obok zapisuje się spis poziomów).

Ograniczenia DGN V7: teksty 8-bitowe (polskie litery zamieniane na łacińskie),
kolory z tablicy domyślnej MicroStation, grubości 0–31, rysunek 2D.
"""
import ctypes as C
import glob
import math
import os
import sys
import unicodedata

import ezdxf
from ezdxf import bbox, path as dxfpath
from ezdxf.colors import aci2rgb

# tablica domyślna MicroStation: 0 biały (na białym tle rysowany na czarno), 1 niebieski,
# 2 zielony, 3 czerwony, 4 żółty, 5 fioletowy, 6 pomarańczowy
_MS_COLORS = {1: (0, 0, 255), 2: (0, 255, 0), 3: (255, 0, 0), 4: (255, 255, 0),
              5: (255, 0, 255), 6: (255, 127, 0)}
# grubość linii [1/100 mm] -> waga MicroStation
_WEIGHTS = ((18, 0), (25, 1), (35, 2), (50, 3), (70, 4), (100, 6))

DEFAULT_LEVELS = {
    "OTRN_pikieta": 1, "OTRN_pikieta_opis": 2,
    "OTBU_budynek": 3, "OTBU_budynek_opis": 4, "OTBU_kontur_otwarty": 5,
    "OTZL_drzewo": 6, "SUPP_slup": 7, "OTOO_ogrodzenie": 8, "OTKK_kraweznik": 9,
    "OTRK_skarpa": 10, "OTRK_skarpa_kreski": 11,
    "RAMKA": 20, "RAMKA_siatka": 21, "RAMKA_opis": 22, "LEGENDA": 23,
}

_PL = str.maketrans("ąćęłńóśźżĄĆĘŁŃÓŚŹŻ", "acelnoszzACELNOSZZ")


def ascii_text(s: str) -> str:
    s = s.translate(_PL).replace("—", "-").replace("–", "-")
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()


class _Gdal:
    """Potrzebne funkcje C biblioteki GDAL (ta sama kopia, której używa pyogrio)."""

    def __init__(self):
        import pyogrio  # ładuje GDAL i jego zależności
        base = os.path.dirname(pyogrio.__file__)
        cands = [os.path.join(base, "..", "pyogrio.libs"), base]
        if getattr(sys, "frozen", False):
            mp = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
            cands += [os.path.join(mp, "pyogrio.libs"), mp]
        dlls = [d for c in cands for d in glob.glob(os.path.join(c, "gdal*.dll"))]
        if not dlls:
            dlls = [d for c in cands for d in glob.glob(os.path.join(c, "libgdal*"))]
        if not dlls:
            raise RuntimeError("Nie znaleziono biblioteki GDAL (pakiet pyogrio).")
        g = C.CDLL(dlls[0])
        P = C.c_void_p

        def fn(name, res, *args):
            f = getattr(g, name)
            f.restype, f.argtypes = res, list(args)
            return f

        self.SetConfig = fn("CPLSetConfigOption", None, C.c_char_p, C.c_char_p)
        self.AllRegister = fn("GDALAllRegister", None)
        self.Driver = fn("GDALGetDriverByName", P, C.c_char_p)
        self.Create = fn("GDALCreate", P, P, C.c_char_p, C.c_int, C.c_int, C.c_int, C.c_int, P)
        self.CreateLayer = fn("GDALDatasetCreateLayer", P, P, C.c_char_p, P, C.c_int, P)
        self.Close = fn("GDALClose", C.c_int, P)
        self.LastError = fn("CPLGetLastErrorMsg", C.c_char_p)
        self.Defn = fn("OGR_L_GetLayerDefn", P, P)
        self.FCreate = fn("OGR_F_Create", P, P)
        self.FDestroy = fn("OGR_F_Destroy", None, P)
        self.FromWkt = fn("OGR_G_CreateFromWkt", C.c_int, C.POINTER(C.c_char_p), P, C.POINTER(P))
        self.SetGeom = fn("OGR_F_SetGeometryDirectly", C.c_int, P, P)
        self.SetStyle = fn("OGR_F_SetStyleString", None, P, C.c_char_p)
        self.FieldIdx = fn("OGR_F_GetFieldIndex", C.c_int, P, C.c_char_p)
        self.SetInt = fn("OGR_F_SetFieldInteger", None, P, C.c_int, C.c_int)
        self.CreateFeature = fn("OGR_L_CreateFeature", C.c_int, P, P)
        self.SetList = fn("CSLSetNameValue", P, P, C.c_char_p, C.c_char_p)
        self.SetConfig(b"GDAL_DATA", os.path.join(base, "gdal_data").encode())
        self.AllRegister()


def _color_index(rgb) -> int:
    rgb = tuple(int(v) for v in rgb)
    if max(rgb) < 60:                     # czarny / ciemny -> 0
        return 0
    if rgb[1] > 100 and rgb[0] < 80 and rgb[2] < 80:
        return 2                          # zielony (drzewa 0,128,0)
    return min(_MS_COLORS, key=lambda k: sum((a - b) ** 2 for a, b in zip(_MS_COLORS[k], rgb)))


def _weight(lw: int) -> int:
    if lw is None or lw < 0:
        return 0
    return min(_WEIGHTS, key=lambda t: abs(t[0] - lw))[1]


class _Props:
    def __init__(self, doc):
        self.doc = doc

    def layer(self, name):
        try:
            return self.doc.layers.get(name)
        except Exception:  # noqa: BLE001 — warstwa bez definicji
            return None

    def resolve(self, e, parent=None):
        """(warstwa, rgb, lineweight, kreskowana) z uwzględnieniem BYLAYER/BYBLOCK."""
        lname = e.dxf.layer
        if lname == "0" and parent is not None:
            lname = parent[0]
        lay = self.layer(lname)
        if e.dxf.hasattr("true_color"):
            rgb = ezdxf.colors.int2rgb(e.dxf.true_color)
        elif e.dxf.color == 0 and parent is not None:          # BYBLOCK
            rgb = parent[1]
        elif e.dxf.color not in (0, 256):
            rgb = aci2rgb(e.dxf.color)
        else:
            rgb = lay.rgb if lay is not None and lay.rgb else (0, 0, 0)
        lw = e.dxf.get("lineweight", -1)
        if lw == -2 and parent is not None:
            lw = parent[2]
        elif lw < 0:
            lw = lay.dxf.lineweight if lay is not None else 18
        lt = e.dxf.get("linetype", "BYLAYER")
        if lt.upper() == "BYLAYER":
            lt = lay.dxf.linetype if lay is not None else "Continuous"
        return lname, rgb, lw, lt.upper() not in ("CONTINUOUS", "BYBLOCK")


def _coords(pts):
    return ", ".join(f"{p.x:.4f} {p.y:.4f}" for p in pts)


def dxf_to_dgn(dxf_path: str, dgn_path: str, levels: dict | None = None) -> dict:
    """Zapisuje treść DXF do DGN V7. Zwraca słownik poziom -> nazwa warstwy."""
    doc = ezdxf.readfile(dxf_path)
    msp = doc.modelspace()
    ext = bbox.extents(msp, fast=True)
    if not ext.has_data:
        raise ValueError("Mapa jest pusta — nie ma czego zapisać do DGN.")
    cx, cy = ext.center.x, ext.center.y
    if max(ext.size.x, ext.size.y) > 400_000:
        raise ValueError("Obszar za duży dla DGN V7 (ponad 400 km).")
    lv = dict(DEFAULT_LEVELS)
    lv.update(levels or {})
    used = {}

    def level(name):
        if name not in lv:
            free = [n for n in range(30, 64) if n not in lv.values()]
            lv[name] = free[0] if free else 63
        used[lv[name]] = name
        return lv[name]

    g = _Gdal()
    drv = g.Driver(b"DGN")
    if not drv:
        raise RuntimeError("Biblioteka GDAL nie ma sterownika DGN.")
    opts = None
    # 1 m = 1000 mm = 10 000 jednostek — dokładność 0,1 mm, zasięg ok. ±200 km od środka
    for k, v in {"3D": "NO", "MASTER_UNIT_NAME": "m", "SUB_UNIT_NAME": "mm",
                 "SUB_UNITS_PER_MASTER_UNIT": "1000", "UOR_PER_SUB_UNIT": "10",
                 "ORIGIN": f"{-cx:.3f},{-cy:.3f},0"}.items():   # GDAL: początek ze znakiem minus
        opts = g.SetList(opts, k.encode(), v.encode())
    if os.path.exists(dgn_path):
        os.remove(dgn_path)
    ds = g.Create(drv, dgn_path.encode("utf-8"), 0, 0, 0, 0, opts)
    if not ds:
        raise RuntimeError("Nie udało się utworzyć DGN: " + (g.LastError() or b"").decode(errors="replace"))
    try:
        lyr = g.CreateLayer(ds, b"elements", None, 0, None)
        defn = g.Defn(lyr)
        props = _Props(doc)

        def put(wkt, lname, rgb, lw, dashed, style=None):
            f = g.FCreate(defn)
            geom = C.c_void_p()
            s = C.c_char_p(wkt.encode())
            if g.FromWkt(C.byref(s), None, C.byref(geom)) != 0:
                g.FDestroy(f)
                return
            g.SetGeom(f, geom)
            for fld, val in (("Level", level(lname)), ("ColorIndex", _color_index(rgb)),
                             ("Weight", _weight(lw)), ("Style", 2 if dashed else 0)):
                g.SetInt(f, g.FieldIdx(f, fld.encode()), val)
            if style:
                g.SetStyle(f, style.encode("ascii", "replace"))
            g.CreateFeature(lyr, f)
            g.FDestroy(f)

        def emit(e, parent=None):
            t = e.dxftype()
            if t == "INSERT":
                me = props.resolve(e, parent)
                for v in e.virtual_entities():
                    emit(v, me)
                return
            lname, rgb, lw, dashed = props.resolve(e, parent)
            if t == "TEXT":
                _text(e, lname, rgb, put)
                return
            if t == "POINT":
                return
            if t == "HATCH":
                for p in dxfpath.from_hatch(e):
                    pts = list(p.flattening(0.002))
                    if len(pts) >= 3:
                        put(f"POLYGON (({_coords(pts + [pts[0]])}))", lname, rgb, 0, False,
                            "BRUSH(fc:#%02x%02x%02x)" % tuple(rgb))
                return
            try:
                p = dxfpath.make_path(e)
            except TypeError:
                return
            pts = list(p.flattening(0.005))
            if len(pts) < 2:
                return
            closed = t in ("CIRCLE",) or (t == "LWPOLYLINE" and e.closed)
            if closed and len(pts) >= 3:
                if pts[0] != pts[-1]:
                    pts.append(pts[0])
                put(f"POLYGON (({_coords(pts)}))", lname, rgb, lw, dashed)   # kształt (shape)
            else:
                put(f"LINESTRING ({_coords(pts)})", lname, rgb, lw, dashed)

        for e in msp:
            emit(e)
    finally:
        g.Close(ds)
    return dict(sorted(used.items()))


def _text(e, lname, rgb, put):
    """TEXT -> etykieta DGN zaczepiona w lewym dolnym rogu (DGN nie ma wyrównania)."""
    from ezdxf.enums import TextEntityAlignment as A
    from ezdxf.tools.text_size import text_size
    h = e.dxf.height
    s = ascii_text(e.dxf.text)
    try:
        w = text_size(e).width
    except Exception:  # noqa: BLE001 — brak czcionki: szacunek
        w = 0.6 * h * len(s)
    align, p1, p2 = e.get_placement()
    at = p2 if align not in (A.LEFT, A.ALIGNED, A.FIT) and p2 is not None else p1
    dx = {"CENTER": -w / 2, "RIGHT": -w}
    dy = {"MIDDLE": -h / 2, "TOP": -h}
    name = align.name
    ox = next((v for k, v in dx.items() if k in name), 0.0)
    oy = next((v for k, v in dy.items() if k in name), 0.0)
    rot = e.dxf.get("rotation", 0.0)
    r = math.radians(rot)
    x = at.x + ox * math.cos(r) - oy * math.sin(r)
    y = at.y + ox * math.sin(r) + oy * math.cos(r)
    s = s.replace('"', "'")
    put(f"POINT ({x:.4f} {y:.4f})", lname, rgb, 0, False,
        f'LABEL(t:"{s}",s:{h:.3f}g,a:{rot:.1f})')
