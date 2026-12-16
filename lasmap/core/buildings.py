"""Obrysy budynków z punktów nad gruntem.

Skan naziemny widzi głównie ściany, nie dach — dlatego mapa zajętości jest
domykana morfologicznie i wypełniana, a obrys brany z zewnętrznej granicy.
"""
import math
import numpy as np
from scipy import ndimage
from scipy.spatial import cKDTree
import shapely
from shapely.geometry import Polygon, box
from shapely.ops import unary_union

from .ground import Grid
from .params import Params
from .structure import Structure, analyse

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


def _rot(xy: np.ndarray, ang: float) -> np.ndarray:
    """Obrót punktów o kąt ang (przeciwnie do wskazówek zegara)."""
    ca, sa = math.cos(ang), math.sin(ang)
    return xy @ np.array([[ca, sa], [-sa, ca]])


def _outline(mask: np.ndarray, o: np.ndarray, p: Params) -> Polygon | None:
    """Obrys części bryły (siatka w układzie obróconym do kierunku ścian)."""
    lab, n = ndimage.label(mask)
    if n == 0:
        return None
    sizes = ndimage.sum(mask, lab, range(1, n + 1))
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


EIGHT = np.ones((3, 3), bool)
PAD = 5             # margines siatki: domykanie morfologiczne zjada brzeg tablicy


def _wall_direction(xy: np.ndarray) -> float:
    """Kierunek ścian: kąt, przy którym rzuty punktów na osie są najbardziej skupione."""
    q = np.unique(np.floor(xy / 0.1).astype(np.int64), axis=0) * 0.1
    if len(q) > 6000:
        q = q[np.random.default_rng(0).choice(len(q), 6000, replace=False)]
    q = q - q.mean(axis=0)

    def score(deg):
        r = _rot(q, -math.radians(deg))
        return sum(float((np.bincount(((c - c.min()) / 0.2).astype(int)).astype(float) ** 2).sum())
                   for c in r.T)
    best = max(np.arange(0, 90, 2.0), key=score)
    return math.radians(max(np.arange(best - 2, best + 2.01, 0.25), key=score))


def _close_three_sides(mask: np.ndarray, ground: np.ndarray) -> np.ndarray:
    """Wypełnia bryłę, której jednej ściany skaner nie widział (rzut w kształcie U).

    Wnętrze to komórki zasłonięte przez tę bryłę z co najmniej trzech z czterech stron.
    Podwórza otoczonego budynkiem nie wypełniamy: widać na nim ciągły teren."""
    out = mask.copy()
    lab, n = ndimage.label(mask, EIGHT)
    for k, win in enumerate(ndimage.find_objects(lab), 1):
        m = lab[win] == k
        if min(m.shape) * CELL < 3.0:
            continue
        sides = sum(np.logical_or.accumulate(v, axis=ax)[back].astype(int)
                    for v, ax, back in ((m, 0, np.s_[:]), (m[::-1], 0, np.s_[::-1]),
                                        (m, 1, np.s_[:]), (m[:, ::-1], 1, np.s_[:, ::-1])))
        add = (sides >= 3) & ~m
        lab2, n2 = ndimage.label(add)
        for j in range(1, n2 + 1):
            a = lab2 == j
            if ground[win][a].mean() < 0.5:
                out[win] |= a
    return out


def _parts(mask: np.ndarray, min_area: float) -> list[np.ndarray]:
    lab, n = ndimage.label(mask)
    size = np.bincount(lab.ravel(), minlength=n + 1) * CELL * CELL
    return [lab == k for k in range(1, n + 1) if size[k] >= min_area]


def _split_by_height(comp: np.ndarray, top: np.ndarray, ground: np.ndarray,
                     p: Params) -> list[np.ndarray]:
    """Części bryły: wysokie (domy) i niskie (garaże, dobudówki) osobno."""
    tall = ndimage.binary_closing(comp & (top >= p.bld_low_h), iterations=3)
    # wnętrza domów bez zeskanowanego dachu: zamknięte ścianami, więc wypełniamy
    tall = _close_three_sides(ndimage.binary_fill_holes(tall), ground)
    tall = ndimage.binary_opening(tall, EIGHT, iterations=3)
    low = ndimage.binary_opening(comp & ~tall, EIGHT, iterations=3)   # bez wąskich daszków
    tall_parts, low_parts = _parts(tall, p.bld_min_area), _parts(low, p.bld_min_area)
    return tall_parts + low_parts if tall_parts else [comp]


def _is_built(poly: Polygon, st: Structure) -> bool:
    """Czy obrys potwierdzają ściany na obwodzie albo płaski dach.

    Bryła z widocznymi trzema ścianami ma ich ok. 3/4 obwodu. Gdy widać mniej niż
    połowę, obrys byłby zgadywany — zostają wtedy same linie ścian (kontur otwarty).
    W całej rzadkiej chmurze, której kształtu nie da się ocenić, decyduje wall_coverage."""
    ring = poly.exterior
    rim = np.array([ring.interpolate(d).coords[0] for d in np.arange(0, ring.length, WALL_STEP)])
    wall = st.at(ndimage.binary_dilation(st.wall, EIGHT), rim).mean()
    x0, y0, x1, y1 = poly.bounds
    P = np.array(np.meshgrid(np.arange(x0, x1, st.cell), np.arange(y0, y1, st.cell)))
    P = P.reshape(2, -1).T
    P = P[shapely.contains_xy(poly, P[:, 0], P[:, 1])]
    roof = st.at(st.roof, P).mean() if len(P) else 0.0
    if wall >= 0.5 or roof >= 0.5:
        return True
    veg = st.at(ndimage.binary_dilation(st.veg, EIGHT, iterations=3), rim).any()
    return not veg and st.sparse.sum() > 0.5 * max(1, (st.top > 0).sum())


MAX_SHIFT = 0.5     # [m] o tyle najwyżej prostowanie może przesunąć obrys


def _straighten(poly: Polygon, p: Params) -> Polygon:
    """Prostuje obrys do kątów prostych, o ile budynek naprawdę jest prostokątny."""
    for dp, tol in ((0.0, p.bld_ortho_deg), (0.3, p.bld_ortho_deg / 2), (0.3, 2.0)):
        base = poly.simplify(dp) if dp else poly
        out = regularize(base, tol, theta=0.0)
        if out.is_valid and out.hausdorff_distance(poly) <= MAX_SHIFT:
            return out
    out = poly.simplify(0.3)
    return out if out.is_valid and not out.is_empty else poly


def _facade_fit(a, b, points):
    """Przesunięcie i nachylenie elewacji względem odcinka obrysu.

    Po jednym głosie na pół metra wzdłuż ściany. Pojedyncze gęste skupisko
    (np. słup przy narożniku) nie może przeważyć nad resztą elewacji.
    """
    length = np.linalg.norm(b - a)
    if length < 2:
        return None
    u = (b - a) / length
    v = np.array([-u[1], u[0]])
    rel = points[:, :2] - (a + b) / 2
    t, d = rel @ u, rel @ v
    take = (np.abs(t) < length / 2 - 0.15) & (np.abs(d) <= MAX_SHIFT + 0.1)
    if take.sum() < 30:
        return None
    t, d, z = t[take], d[take], points[take, 2]
    block = np.floor((t + length / 2) / 0.5)
    order = np.argsort(block)
    samples = []
    for ids in np.split(order, np.flatnonzero(np.diff(block[order])) + 1):
        if len(ids) < 6:
            continue
        center = np.median(d[ids])
        near = ids[np.abs(d[ids] - center) <= 0.08]
        if len(near) >= max(5, len(ids) * 0.45) and np.ptp(z[near]) >= 0.65:
            samples.append((np.median(t[near]), np.median(d[near])))
    if len(samples) < max(4, length):
        return None
    x, y = np.array(samples).T
    # Odporny na uskoki estymator nachylenia z par odległych od siebie próbek.
    if len(x) > 100:
        pick = np.linspace(0, len(x) - 1, 100, dtype=int)
        x, y = x[pick], y[pick]
    i, j = np.nonzero(x[:, None] - x[None, :] > 0.25 * length)
    if not len(i):
        return None
    slope = np.median((y[i] - y[j]) / (x[i] - x[j]))
    offset = np.median(y - slope * x)
    good = np.abs(y - slope * x - offset) <= 0.08
    if (good.mean() < 0.7 or np.ptp(x[good]) < 0.5 * length
            or abs(offset) > MAX_SHIFT or abs(slope) > 0.08):
        return None
    return offset, math.atan(slope)


def _refine_outline(poly, points):
    """Skoryguj raster na podstawie dolnej części elewacji. Zachowaj kąty obrysu."""
    c = np.asarray(poly.exterior.coords)
    edges = list(zip(c[:-1], c[1:]))
    fits = [_facade_fit(a, b, points) for a, b in edges]
    votes = sorted((fit[1], np.linalg.norm(b - a))
                   for (a, b), fit in zip(edges, fits) if fit is not None)
    if not votes:
        return poly
    angles, weights = np.array(votes).T
    # Krótki, jedyny pomierzony bok nie uzasadnia obrotu całego budynku.
    turn = (angles[np.searchsorted(np.cumsum(weights), weights.sum() / 2)]
            if len(votes) >= 2 and weights.sum() >= poly.length / 2 else 0.0)
    lines = []
    for (a, b), fit in zip(edges, fits):
        u = (b - a) / np.linalg.norm(b - a)
        mid = (a + b) / 2
        if fit is not None:
            mid = mid + fit[0] * np.array([-u[1], u[0]])
        lines.append((mid, _rot(u, turn)))
    corners = []
    for i, (q, v) in enumerate(lines):
        x = _line_intersection(*lines[i - 1], q, v)
        if x is None or np.linalg.norm(x - c[i]) > 1.5 * MAX_SHIFT:
            return poly
        corners.append(x)
    out = Polygon(corners)
    if (not out.is_valid or abs(out.area - poly.area) > 0.2 * poly.area
            or out.hausdorff_distance(poly) > MAX_SHIFT):
        return poly
    return out


def _refine_buildings(polys, ng, hag, min_area):
    if not polys:
        return []
    points = ng[(hag >= 0.45) & (hag <= 2.45)]
    if not len(points):
        return polys
    tree = cKDTree(points[:, :2])
    out = polys.copy()
    for i, poly in enumerate(polys):
        lo, hi = np.array(poly.bounds).reshape(2, 2)
        ids = tree.query_ball_point((lo + hi) / 2, np.linalg.norm(hi - lo) / 2 + 1)
        refined = _refine_outline(poly, points[ids])
        if refined is poly or refined.area < min_area:
            continue
        # Nie rozsuń wspólnych ścian domu i garażu ani nie nałóż obrysów.
        if any(j != i and (poly.distance(q) < 0.02 or refined.intersects(q))
               for j, q in enumerate(out)):
            continue
        out[i] = refined
    return out


def extract_buildings(xyz: np.ndarray, is_ground: np.ndarray, dtm: Grid,
                      p: Params, st: Structure | None = None) -> list[Polygon]:
    ng = xyz[~is_ground]
    if len(ng) == 0:
        return []
    hag = ng[:, 2] - dtm.sample(ng[:, 0], ng[:, 1])
    if st is None:
        fin = np.isfinite(hag)
        st = analyse(ng[fin], hag[fin], dtm)
    # zieleń przy domach sklejałaby je z drzewami i podwórzem w jedną bryłę
    sel = (hag >= p.bld_min_h) & ~st.at(st.veg, ng[:, :2])
    hi, hh = ng[sel][:, :2], hag[sel]
    if len(hi) == 0:
        return []
    gr = xyz[is_ground][:, :2]
    # 1) wydzielenie brył na siatce w osiach układu
    o = hi.min(axis=0) - PAD * CELL
    ix = ((hi[:, 0] - o[0]) / CELL).astype(int)
    iy = ((hi[:, 1] - o[1]) / CELL).astype(int)
    occ = np.zeros((iy.max() + PAD + 1, ix.max() + PAD + 1), bool)
    occ[iy, ix] = True
    occ = ndimage.binary_fill_holes(ndimage.binary_closing(occ, iterations=3))
    lab, n = ndimage.label(occ)
    sizes = np.bincount(lab.ravel())
    plab = lab[iy, ix]
    order = np.argsort(plab, kind="stable")
    bounds = np.searchsorted(plab[order], np.arange(1, n + 2))
    out = []
    # 2) każda bryła w układzie obróconym do kierunku ścian: podział i obrysy
    for k in range(1, n + 1):
        idx = order[bounds[k - 1]:bounds[k]]
        if len(idx) < 10 or sizes[k] * CELL * CELL < 1.0:
            continue
        pts, h = hi[idx], hh[idx]
        if np.hypot(*np.ptp(pts, axis=0)) < 3.0:
            continue
        theta, c = _wall_direction(pts), pts.mean(axis=0)
        q = _rot(pts - c, -theta)
        ro = q.min(axis=0) - PAD * CELL
        jx = ((q[:, 0] - ro[0]) / CELL).astype(int)
        jy = ((q[:, 1] - ro[1]) / CELL).astype(int)
        shape = (jy.max() + PAD + 1, jx.max() + PAD + 1)
        top = np.zeros(shape)
        np.maximum.at(top, (jy, jx), h)
        near = np.abs(gr - c).max(axis=1) < np.hypot(*np.ptp(pts, axis=0)) + 2
        gq = np.floor((_rot(gr[near] - c, -theta) - ro) / CELL).astype(int)
        gq = gq[((gq >= 0) & (gq < (shape[1], shape[0]))).all(axis=1)]
        ground = np.zeros(shape, bool)
        ground[gq[:, 1], gq[:, 0]] = True
        comp = ndimage.binary_fill_holes(ndimage.binary_closing(top > 0, iterations=3))
        low_band = h <= p.bld_min_h + WALL_BAND    # tuż nad progiem: ściany, nie korony
        for part in _split_by_height(comp, top, ground, p):
            poly = _outline(part, ro, p)
            if poly is None or poly.area < p.bld_min_area:
                continue
            if poly.area / poly.minimum_rotated_rectangle.area < p.bld_rect_min:
                continue
            if wall_coverage(poly, q[low_band]) < p.bld_wall_min:
                continue  # brak ścian na obwodzie — najpewniej korona drzewa
            if ortho_fraction(poly, p.bld_ortho_deg) < p.bld_ortho_min:
                continue  # obrys nieregularny — krzewy, kępy, hałdy
            poly = _straighten(poly, p)
            poly = Polygon(_rot(np.asarray(poly.exterior.coords), theta) + c)
            if _is_built(poly, st):
                out.append(poly)
    return _refine_buildings(out, ng, hag, p.bld_min_area)


def building_storeys(xyz: np.ndarray, is_ground: np.ndarray, dtm, buildings,
                     storey_h: float = 3.0) -> list[int]:
    """Szacunkowa liczba kondygnacji nadziemnych: wysokość dachu (90. percentyl punktów
    nad obrysem) ponad teren wokół budynku, podzielona przez wysokość kondygnacji.
    Dach spadzisty podnosi wynik, więc odejmujemy pół kondygnacji przed zaokrągleniem."""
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
