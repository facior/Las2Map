"""Obrysy budynków z punktów nad gruntem.

Skan naziemny widzi głównie ściany, nie dach — dlatego mapa zajętości jest
domykana morfologicznie i wypełniana, a obrys brany z zewnętrznej granicy.
"""
import math
import numpy as np
from scipy import ndimage
from scipy.spatial import cKDTree
from shapely.geometry import MultiPoint, Polygon, box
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


def regularize(poly: Polygon, ortho_deg: float, min_edge: float = 0.5,
               theta: float | None = None) -> Polygon:
    """Przyciąga krawędzie do kierunku dominującego i prostopadłego.

    Krawędzie krótsze niż min_edge (schodki z rastra) są pomijane."""
    c = np.asarray(poly.exterior.coords)[:-1]
    n = len(c)
    if n < 3:
        return poly
    edges = [(c[i], c[(i + 1) % n]) for i in range(n)]
    lens = [np.linalg.norm(b - a) for a, b in edges]
    if theta is None:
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


def _orientation(xy: np.ndarray) -> float:
    """Kierunek budynku: dłuższy bok najmniejszego prostokąta otaczającego."""
    mrr = MultiPoint(xy).convex_hull.minimum_rotated_rectangle
    c = np.asarray(mrr.exterior.coords)
    e1, e2 = c[1] - c[0], c[2] - c[1]
    e = e1 if np.linalg.norm(e1) >= np.linalg.norm(e2) else e2
    return math.atan2(e[1], e[0])


def _rot(xy: np.ndarray, ang: float) -> np.ndarray:
    """Obrót punktów o kąt ang (przeciwnie do wskazówek zegara)."""
    ca, sa = math.cos(ang), math.sin(ang)
    return xy @ np.array([[ca, sa], [-sa, ca]])


def _outline(xy: np.ndarray, p: Params) -> Polygon | None:
    """Obrys z punktów (w układzie obróconym do kierunku budynku)."""
    pad = 5
    o = xy.min(axis=0) - pad * CELL
    ix = ((xy[:, 0] - o[0]) / CELL).astype(int)
    iy = ((xy[:, 1] - o[1]) / CELL).astype(int)
    occ = np.zeros((iy.max() + pad + 1, ix.max() + pad + 1), bool)
    occ[iy, ix] = True
    occ = ndimage.binary_closing(occ, iterations=3)
    occ = ndimage.binary_fill_holes(occ)
    lab, n = ndimage.label(occ)
    if n == 0:
        return None
    sizes = ndimage.sum(occ, lab, range(1, n + 1))
    poly = _cells_to_polygon(lab == int(np.argmax(sizes)) + 1, o[0], o[1], CELL)
    if poly.geom_type != "Polygon":
        poly = max(poly.geoms, key=lambda g: g.area)
    poly = Polygon(poly.exterior).buffer(-CELL / 2, join_style="mitre")
    if poly.is_empty:
        return None
    if poly.geom_type != "Polygon":
        poly = max(poly.geoms, key=lambda g: g.area)
    return poly.simplify(p.bld_dp, preserve_topology=True)


WALL_BAND = 1.5     # [m] pas wysokości nad progiem budynku sprawdzany na obwodzie
WALL_STEP = 0.5     # [m] krok próbkowania obwodu
WALL_RADIUS = 0.5   # [m] promień szukania punktów ściany


def wall_coverage(poly: Polygon, low_xy: np.ndarray) -> float:
    """Jaka część obwodu ma punkty ściany w pasie tuż nad progiem wysokości."""
    if len(low_xy) == 0:
        return 0.0
    ring = poly.exterior
    n = max(8, int(ring.length / WALL_STEP))
    samp = np.array([ring.interpolate(i / n, normalized=True).coords[0] for i in range(n)])
    d, _ = cKDTree(low_xy).query(samp, distance_upper_bound=WALL_RADIUS)
    return float(np.isfinite(d).mean())


def ortho_fraction(poly: Polygon, ortho_deg: float) -> float:
    """Część obwodu (w układzie budynku, oś = x) z krawędzi ~równoległych/prostopadłych."""
    c = np.asarray(poly.exterior.coords)
    e = np.diff(c, axis=0)
    L = np.hypot(e[:, 0], e[:, 1])
    if L.sum() == 0:
        return 0.0
    rel = np.degrees(np.arctan2(e[:, 1], e[:, 0])) % 90
    ok = (rel <= ortho_deg) | (rel >= 90 - ortho_deg)
    return float(L[ok].sum() / L.sum())


def extract_buildings(xyz: np.ndarray, is_ground: np.ndarray, dtm: Grid,
                      p: Params) -> list[Polygon]:
    ng = xyz[~is_ground]
    if len(ng) == 0:
        return []
    hag = ng[:, 2] - dtm.sample(ng[:, 0], ng[:, 1])
    sel = hag >= p.bld_min_h
    hi = ng[sel][:, :2]
    hi_low = hag[sel] <= p.bld_min_h + WALL_BAND  # pas tuż nad progiem: ściany, nie korony
    if len(hi) == 0:
        return []
    # 1) wydzielenie składowych na siatce w osiach układu
    pad = 5  # margines: domykanie morfologiczne zjada brzeg tablicy
    o = hi.min(axis=0) - pad * CELL
    ix = ((hi[:, 0] - o[0]) / CELL).astype(int)
    iy = ((hi[:, 1] - o[1]) / CELL).astype(int)
    occ = np.zeros((iy.max() + pad + 1, ix.max() + pad + 1), bool)
    occ[iy, ix] = True
    occ = ndimage.binary_fill_holes(ndimage.binary_closing(occ, iterations=3))
    lab, n = ndimage.label(occ)
    plab = lab[iy, ix]
    sizes = np.bincount(lab.ravel(), minlength=n + 1) * CELL * CELL
    out = []
    # 2) dla każdej składowej: obrys w układzie obróconym do kierunku budynku
    for k in range(1, n + 1):
        if sizes[k] < p.bld_min_area:
            continue
        m = plab == k
        pts = hi[m]
        if len(pts) < 10:
            continue
        theta = _orientation(pts)
        c = pts.mean(axis=0)
        poly = _outline(_rot(pts - c, -theta), p)
        if poly is None or poly.area < p.bld_min_area:
            continue
        if poly.area / poly.minimum_rotated_rectangle.area < p.bld_rect_min:
            continue
        low = _rot(hi[m & hi_low] - c, -theta)
        if wall_coverage(poly, low) < p.bld_wall_min:
            continue  # brak ścian na obwodzie — najpewniej korona drzewa
        if ortho_fraction(poly, p.bld_ortho_deg) < p.bld_ortho_min:
            continue  # obrys nieregularny — krzewy, kępy, hałdy
        poly = regularize(poly, p.bld_ortho_deg, theta=0.0)
        back = _rot(np.asarray(poly.exterior.coords), theta) + c
        out.append(Polygon(back))
    return out


def building_storeys(xyz: np.ndarray, is_ground: np.ndarray, dtm, buildings,
                     storey_h: float = 3.0) -> list[int]:
    """Szacunkowa liczba kondygnacji nadziemnych: wysokość dachu (90. percentyl punktów
    nad obrysem) ponad teren wokół budynku, podzielona przez wysokość kondygnacji.
    Dach spadzisty podnosi wynik, więc odejmujemy pół kondygnacji przed zaokrągleniem."""
    import shapely
    out = []
    nong = ~is_ground
    for poly in buildings:
        x0, y0, x1, y1 = poly.bounds
        sel = nong & (xyz[:, 0] >= x0) & (xyz[:, 0] <= x1) & (xyz[:, 1] >= y0) & (xyz[:, 1] <= y1)
        pts = xyz[sel]
        inner = poly.buffer(-0.5)
        if len(pts) and not inner.is_empty:
            pts = pts[shapely.contains_xy(inner, pts[:, 0], pts[:, 1])]
        ring = np.asarray(poly.buffer(1.5).exterior.coords)
        gs = dtm.sample(ring[:, 0], ring[:, 1])
        ground = np.nanmedian(gs) if np.isfinite(gs).any() else np.nan
        if not np.isfinite(ground) and len(pts):
            # brak terenu wokół (skan z wnętrza) — poziom posadzki z najniższych punktów
            allb = xyz[(xyz[:, 0] >= x0) & (xyz[:, 0] <= x1) & (xyz[:, 1] >= y0) & (xyz[:, 1] <= y1)]
            ground = np.percentile(allb[:, 2], 2)
        if len(pts) < 20 or not np.isfinite(ground):
            out.append(0)                      # 0 = nie wiadomo
            continue
        h = np.percentile(pts[:, 2], 90) - ground
        out.append(max(1, int(round(h / storey_h - 0.5))) if h > 2.0 else 1)
    return out
