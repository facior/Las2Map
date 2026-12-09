"""Obrysy budynków z punktów nad gruntem.

Skan naziemny widzi głównie ściany, nie dach — dlatego mapa zajętości jest
domykana morfologicznie i wypełniana, a obrys brany z zewnętrznej granicy.
"""
import math
import numpy as np
from scipy import ndimage
from shapely.geometry import Polygon, box
from shapely.ops import unary_union

from .ground import Grid
from .params import Params

CELL = 0.25


def _cells_to_polygon(mask: np.ndarray, x0: float, y0: float, cell: float):
    """Suma prostokątów z odcinków w wierszach (szybciej niż komórka po komórce)."""
    boxes = []
    for j in range(mask.shape[0]):
        row = mask[j]
        if not row.any():
            continue
        d = np.diff(np.r_[0, row.astype(np.int8), 0])
        starts, ends = np.flatnonzero(d == 1), np.flatnonzero(d == -1)
        for s, e in zip(starts, ends):
            boxes.append(box(x0 + s * cell, y0 + j * cell, x0 + e * cell, y0 + (j + 1) * cell))
    return unary_union(boxes)


def _line_intersection(p1, d1, p2, d2):
    den = d1[0] * d2[1] - d1[1] * d2[0]
    if abs(den) < 1e-9:
        return None
    t = ((p2[0] - p1[0]) * d2[1] - (p2[1] - p1[1]) * d2[0]) / den
    return p1 + t * d1


def regularize(poly: Polygon, ortho_deg: float, min_edge: float = 0.5) -> Polygon:
    """Przyciąga krawędzie do kierunku dominującego i prostopadłego.

    Krawędzie krótsze niż min_edge (schodki z rastra) są pomijane."""
    c = np.asarray(poly.exterior.coords)[:-1]
    n = len(c)
    if n < 3:
        return poly
    edges = [(c[i], c[(i + 1) % n]) for i in range(n)]
    lens = [np.linalg.norm(b - a) for a, b in edges]
    a, b = edges[int(np.argmax(lens))]
    theta = math.atan2(b[1] - a[1], b[0] - a[0])
    lines = []  # (punkt, kierunek, długość, przyciągnięta_oś)
    for (a, b), L in zip(edges, lens):
        if L < 1e-9:
            continue
        ang = math.atan2(b[1] - a[1], b[0] - a[0])
        rel = math.degrees((ang - theta) % (math.pi / 2))
        mid = (a + b) / 2
        if rel <= ortho_deg or rel >= 90 - ortho_deg:
            k = round((ang - theta) / (math.pi / 2)) % 2
            phi = theta + k * math.pi / 2
            lines.append([mid, np.array([math.cos(phi), math.sin(phi)]), L, k])
        else:
            lines.append([mid, (b - a) / L, L, None])
    if sum(1 for l in lines if l[2] >= min_edge) >= 3:
        lines = [l for l in lines if l[2] >= min_edge]
    # scal kolejne równoległe (ta sama oś) krawędzie w jedną prostą
    merged = []
    for ln in lines:
        if merged and ln[3] is not None and merged[-1][3] == ln[3]:
            m = merged[-1]
            w = m[2] + ln[2]
            m[0] = (m[0] * m[2] + ln[0] * ln[2]) / w
            m[2] = w
        else:
            merged.append(ln)
    if len(merged) > 1 and merged[0][3] is not None and merged[0][3] == merged[-1][3]:
        m, ln = merged[0], merged.pop()
        w = m[2] + ln[2]
        m[0] = (m[0] * m[2] + ln[0] * ln[2]) / w
        m[2] = w
    if len(merged) < 3:
        return poly
    pts = []
    for i in range(len(merged)):
        p1, d1 = merged[i - 1][0], merged[i - 1][1]
        p2, d2 = merged[i][0], merged[i][1]
        x = _line_intersection(p1, d1, p2, d2)
        if x is not None:
            pts.append(x)
    if len(pts) < 3:
        return poly
    out = Polygon(pts)
    if not out.is_valid or abs(out.area - poly.area) > 0.3 * poly.area:
        return poly
    return out


def extract_buildings(xyz: np.ndarray, is_ground: np.ndarray, dtm: Grid,
                      p: Params) -> list[Polygon]:
    ng = xyz[~is_ground]
    if len(ng) == 0:
        return []
    hag = ng[:, 2] - dtm.sample(ng[:, 0], ng[:, 1])
    hi = ng[hag >= p.bld_min_h]
    if len(hi) == 0:
        return []
    ny = int(math.ceil(dtm.shape[0] * dtm.cell / CELL))
    nx = int(math.ceil(dtm.shape[1] * dtm.cell / CELL))
    ix = np.clip(((hi[:, 0] - dtm.x0) / CELL).astype(int), 0, nx - 1)
    iy = np.clip(((hi[:, 1] - dtm.y0) / CELL).astype(int), 0, ny - 1)
    occ = np.zeros((ny, nx), bool)
    occ[iy, ix] = True
    occ = ndimage.binary_closing(occ, iterations=3)
    occ = ndimage.binary_fill_holes(occ)
    lab, n = ndimage.label(occ)
    out = []
    for k, sl in enumerate(ndimage.find_objects(lab), 1):
        if sl is None:
            continue
        m = lab[sl] == k
        if m.sum() * CELL * CELL < p.bld_min_area:
            continue
        poly = _cells_to_polygon(m, dtm.x0 + sl[1].start * CELL,
                                 dtm.y0 + sl[0].start * CELL, CELL)
        if poly.geom_type != "Polygon":
            poly = max(poly.geoms, key=lambda g: g.area)
        poly = Polygon(poly.exterior)  # bez dziur — obrys zewnętrzny
        poly = poly.buffer(-CELL / 2, join_style="mitre")  # komórki przeszacowują obrys
        if poly.is_empty:
            continue
        if poly.geom_type != "Polygon":
            poly = max(poly.geoms, key=lambda g: g.area)
        poly = poly.simplify(p.bld_dp, preserve_topology=True)
        if poly.area < p.bld_min_area:
            continue
        if poly.area / poly.minimum_rotated_rectangle.area < p.bld_rect_min:
            continue
        out.append(regularize(poly, p.bld_ortho_deg))
    return out
