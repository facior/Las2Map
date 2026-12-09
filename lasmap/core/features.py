"""Etap 2: drzewa, słupy, ogrodzenia, krawężniki, skarpy.

Wszystko na dwóch pierwszych kolumnach punktów (c0, c1) — jak w ground.py.
Wysokości liczone względem NMT (wysokość nad gruntem, hag).
"""
from dataclasses import dataclass, field
import math
import numpy as np
from scipy import ndimage
from scipy.spatial import cKDTree
import shapely
from shapely.geometry import LineString, Point
from shapely.ops import linemerge, unary_union

from .ground import Grid
from .params import Params

EIGHT = np.ones((3, 3), bool)


@dataclass
class Features:
    trees: np.ndarray = field(default_factory=lambda: np.empty((0, 4)))  # c0, c1, H, r pnia
    poles: np.ndarray = field(default_factory=lambda: np.empty((0, 3)))  # c0, c1, H
    fences: list = field(default_factory=list)                            # LineString
    kerbs: list = field(default_factory=list)                             # LineString
    walls: list = field(default_factory=list)   # LineString: ściany budynków bez obrysu
    slopes: list = field(default_factory=list)  # dict(top=[LS], bottom=[LS], hachures=[LS])


# --- pomocnicze --------------------------------------------------------------
def _occupancy(xy: np.ndarray, cell: float, pad: int = 2):
    o = xy.min(axis=0) - pad * cell
    ix = ((xy[:, 0] - o[0]) / cell).astype(np.int64)
    iy = ((xy[:, 1] - o[1]) / cell).astype(np.int64)
    shape = (iy.max() + pad + 1, ix.max() + pad + 1)
    return o, ix, iy, shape


def _outside(zone, xy: np.ndarray) -> np.ndarray:
    if zone is None or zone.is_empty or len(xy) == 0:
        return np.ones(len(xy), bool)
    return ~shapely.contains_xy(zone, xy[:, 0], xy[:, 1])


def _circle_fit(xy: np.ndarray):
    """Okrąg metodą Kasy. Zwraca (środek, r, rms) albo None."""
    c = xy.mean(axis=0)
    d = xy - c
    A = np.c_[2 * d[:, 0], 2 * d[:, 1], np.ones(len(d))]
    b = (d ** 2).sum(axis=1)
    try:
        (cx, cy, k), *_ = np.linalg.lstsq(A, b, rcond=None)
    except np.linalg.LinAlgError:
        return None
    r2 = k + cx * cx + cy * cy
    if r2 <= 0:
        return None
    r = math.sqrt(r2)
    rms = float(np.sqrt(np.mean((np.hypot(d[:, 0] - cx, d[:, 1] - cy) - r) ** 2)))
    return c + (cx, cy), r, rms


def extract_segments(xy: np.ndarray, cell: float, max_dist: float, min_len: float,
                     max_gap: float, min_fill: float = 0.5, seed: int = 0) -> list:
    """Odcinki prostych w chmurze środków komórek (sekwencyjny RANSAC w składowych).

    Zwraca listę (p0, p1, idx) — końce odcinka i indeksy punktów, które go tworzą.
    """
    if len(xy) < 3:
        return []
    rng = np.random.default_rng(seed)
    o, ix, iy, shape = _occupancy(xy, cell)
    occ = np.zeros(shape, bool)
    occ[iy, ix] = True
    lab, n = ndimage.label(ndimage.binary_dilation(occ, EIGHT), EIGHT)
    plab = lab[iy, ix]
    order = np.argsort(plab, kind="stable")
    bounds = np.searchsorted(plab[order], np.arange(1, n + 2))
    min_pts = max(3, int(min_len / cell * min_fill))
    segs = []
    for k in range(n):
        idx = order[bounds[k]:bounds[k + 1]]
        if len(idx) < min_pts:
            continue
        ext = np.ptp(xy[idx], axis=0)
        if math.hypot(*ext) < min_len:
            continue
        alive = np.ones(len(idx), bool)
        for _ in range(50):  # kolejne proste w składowej
            live = idx[alive]
            if len(live) < min_pts:
                break
            P = xy[live]
            best, best_in = 0, None
            for _ in range(min(150, 3 * len(P))):
                a, b = rng.integers(0, len(P), 2)
                d = P[b] - P[a]
                L = math.hypot(*d)
                if L < 2 * cell:
                    continue
                nrm = np.array([-d[1], d[0]]) / L
                inl = np.abs((P - P[a]) @ nrm) <= max_dist
                c = int(inl.sum())
                if c > best:
                    best, best_in = c, inl
            if best_in is None or best < min_pts:
                break
            Q = P[best_in]
            m = Q.mean(axis=0)
            _, _, vt = np.linalg.svd(Q - m, full_matrices=False)
            u = vt[0]
            nrm = np.array([-u[1], u[0]])
            inl = np.abs((P - m) @ nrm) <= max_dist   # ponownie, po dopasowaniu PCA
            t = (P[inl] - m) @ u
            sel_idx = np.flatnonzero(inl)
            so = np.argsort(t)
            t, sel_idx = t[so], sel_idx[so]
            cuts = np.flatnonzero(np.diff(t) > max_gap) + 1
            accepted = False
            for run_t, run_i in zip(np.split(t, cuts), np.split(sel_idx, cuts)):
                length = run_t[-1] - run_t[0] if len(run_t) else 0
                if length < min_len or len(run_t) * cell < min_fill * length:
                    continue
                segs.append((m + u * run_t[0], m + u * run_t[-1], live[run_i]))
                accepted = True
            # zdejmij punkty prostej (także te w krótkich kawałkach — to nie ta prosta)
            live_pos = np.flatnonzero(alive)
            alive[live_pos[sel_idx]] = False
            if not accepted and best < 2 * min_pts:
                break
    return segs


def join_segments(segs: list, snap: float = 0.8, min_angle: float = 25.0) -> list:
    """Domyka narożniki (przecięcie prostych) i łączy odcinki w linie łamane."""
    ends = [[np.array(a, float), np.array(b, float)] for a, b, *_ in segs]
    for i in range(len(ends)):
        for j in range(i + 1, len(ends)):
            for ei in (0, 1):
                for ej in (0, 1):
                    pi, pj = ends[i][ei], ends[j][ej]
                    if np.hypot(*(pi - pj)) > snap:
                        continue
                    di = ends[i][1] - ends[i][0]
                    dj = ends[j][1] - ends[j][0]
                    cr = di[0] * dj[1] - di[1] * dj[0]
                    sin = abs(cr) / (np.hypot(*di) * np.hypot(*dj) + 1e-12)
                    if sin < math.sin(math.radians(min_angle)):
                        q = (pi + pj) / 2           # prawie współliniowe: wspólny koniec
                    else:
                        s = ((ends[j][0] - ends[i][0])[0] * dj[1]
                             - (ends[j][0] - ends[i][0])[1] * dj[0]) / cr
                        q = ends[i][0] + s * di
                        if np.hypot(*(q - pi)) > 2 * snap or np.hypot(*(q - pj)) > 2 * snap:
                            continue
                    ends[i][ei] = q.copy()
                    ends[j][ej] = q.copy()
    lines = [LineString([tuple(a), tuple(b)]) for a, b in ends if np.hypot(*(a - b)) > 0.05]
    if not lines:
        return []
    merged = linemerge(lines)
    return list(merged.geoms) if hasattr(merged, "geoms") else [merged]


def _dense(hits: np.ndarray, cell: float, size: float, min_frac: float = 0.6):
    """Komórki, w których otoczeniu (okno `size` m) większość ma własne punkty gruntu.
    Tam, gdzie chmura jest rzadka, model terenu jest interpolowany — nie wykrywamy
    na nim uskoków ani skarp."""
    w = max(3, int(round(size / cell)) | 1)
    return ndimage.uniform_filter(hits.astype(np.float32), w, mode="constant") >= min_frac


# --- drzewa i słupy --------------------------------------------------------------
STEM_CELL = 0.1


def detect_stems(ng: np.ndarray, hag: np.ndarray, zone, dtm: Grid, p: Params):
    """Pnie i słupy: przekrój na wysokości 1,0–1,6 m nad gruntem.

    Drzewo = pionowy pień + korona dookoła. Słup = cienki pionowy trzon bez korony.
    """
    sl = (hag >= p.stem_lo) & (hag <= p.stem_hi)
    xy = ng[sl, :2]
    xy = xy[_outside(zone, xy)]
    if len(xy) < 5:
        return np.empty((0, 4)), np.empty((0, 3))
    o, ix, iy, shape = _occupancy(xy, STEM_CELL)
    occ = np.zeros(shape, bool)
    occ[iy, ix] = True
    lab, n = ndimage.label(occ, EIGHT)
    plab = lab[iy, ix]
    order = np.argsort(plab, kind="stable")
    bounds = np.searchsorted(plab[order], np.arange(1, n + 2))

    col = (hag >= 0.2) & (hag <= 3.0)
    col_xy, col_h = ng[col, :2], hag[col]
    col_tree = cKDTree(col_xy)
    up = hag > 2.5
    up_xy, up_h = ng[up, :2], hag[up]
    keep = _outside(zone, up_xy)          # ściany i dachy budynków to nie korony
    up_xy, up_h = up_xy[keep], up_h[keep]
    up_tree = cKDTree(up_xy) if len(up_xy) else None
    sl_tree = cKDTree(xy)

    trees, poles = [], []
    for k in range(n):
        idx = order[bounds[k]:bounds[k + 1]]
        if len(idx) < 4:
            continue
        P = xy[idx]
        ext = math.hypot(*np.ptp(P, axis=0))
        if ext > 1.6:
            continue
        fit = _circle_fit(P) if ext > 0.12 else None
        if fit is not None and 0.03 <= fit[1] <= 0.8 and fit[2] <= max(0.02, 0.25 * fit[1]) \
                and np.hypot(*(fit[0] - P.mean(axis=0))) <= fit[1] + 0.05:
            c, r = fit[0], fit[1]
        elif ext <= 0.35:
            c, r = P.mean(axis=0), max(ext / 2, 0.03)
        else:
            continue
        # samotny obiekt, nie fragment ściany/ogrodzenia/krzewu
        ring = len(sl_tree.query_ball_point(c, r + 1.0)) - len(sl_tree.query_ball_point(c, r + 0.3))
        if ring > 0.5 * len(idx):
            continue
        # ciągłość w pionie 0,3–2,5 m
        h = col_h[col_tree.query_ball_point(c, r + 0.15)]
        bins = np.unique(np.floor((h[(h >= 0.3) & (h < 2.5)] - 0.3) / 0.25))
        if len(bins) < 7:
            continue
        crown, top = 0, 0.0
        if up_tree is not None:
            near = up_tree.query_ball_point(c, r + 0.3)
            far = up_tree.query_ball_point(c, 4.0)
            crown = len(far) - len(near)
            top = float(up_h[near].max()) if near else 0.0
        H = float(dtm.sample(np.array([c[0]]), np.array([c[1]]))[0])
        if crown >= p.tree_crown_min:
            trees.append((c[0], c[1], H, r))
        elif r <= p.pole_max_r and top >= 3.0:
            poles.append((c[0], c[1], H))
    return np.array(trees).reshape(-1, 4), np.array(poles).reshape(-1, 3)


# --- ogrodzenia ------------------------------------------------------------------
FENCE_CELL = 0.1


def detect_fences(ng: np.ndarray, hag: np.ndarray, zone, stems: np.ndarray, p: Params):
    """Cienkie pionowe ściany 0,2–2,2 m nad gruntem, z wolnym pasem po obu stronach.

    Zwraca (ogrodzenia, ściany). Linia, nad którą ściana ciągnie się wyżej niż 2,5 m,
    to elewacja budynku (widziana z jednej strony, bez zamkniętego obrysu), nie ogrodzenie.
    """
    hi_sel = (hag >= 2.5) & (hag <= 8.0)
    hi_xy = ng[hi_sel, :2]
    hi_xy = hi_xy[_outside(zone, hi_xy)]
    sel = (hag >= 0.2) & (hag <= 2.2)
    xy, h = ng[sel, :2], hag[sel]
    keep = _outside(zone, xy)
    xy, h = xy[keep], h[keep]
    if len(stems):
        d, _ = cKDTree(stems[:, :2]).query(xy, distance_upper_bound=0.6)
        keep = ~np.isfinite(d)
        xy, h = xy[keep], h[keep]
    if len(xy) < 10:
        return [], []
    o, ix, iy, shape = _occupancy(xy, FENCE_CELL, pad=20)
    flat = iy * shape[1] + ix
    hmin = np.full(shape[0] * shape[1], np.inf)
    hmax = np.full(shape[0] * shape[1], -np.inf)
    np.minimum.at(hmin, flat, h)
    np.maximum.at(hmax, flat, h)
    cnt = np.bincount(flat, minlength=hmin.size)
    occ = (cnt > 0).reshape(shape)
    vert = ((hmax - hmin >= p.fence_min_h) & (cnt >= 3)).reshape(shape)
    high = np.zeros(shape, bool)
    jx = ((hi_xy[:, 0] - o[0]) / FENCE_CELL).astype(np.int64)
    jy = ((hi_xy[:, 1] - o[1]) / FENCE_CELL).astype(np.int64)
    ok = (jx >= 0) & (jy >= 0) & (jx < shape[1]) & (jy < shape[0])
    high[jy[ok], jx[ok]] = True

    def frac(grid, pts):
        jx = ((pts[:, 0] - o[0]) / FENCE_CELL).astype(int)
        jy = ((pts[:, 1] - o[1]) / FENCE_CELL).astype(int)
        ok = (jx >= 0) & (jy >= 0) & (jx < shape[1]) & (jy < shape[0])
        v = np.zeros(len(pts), bool)
        v[ok] = grid[jy[ok], jx[ok]]
        return v.mean()

    vy, vx = np.nonzero(vert)
    if len(vx) < 10:
        return [], []
    cxy = np.c_[o[0] + (vx + 0.5) * FENCE_CELL, o[1] + (vy + 0.5) * FENCE_CELL]
    segs = extract_segments(cxy, FENCE_CELL, 0.12, p.fence_min_len, 0.8, 0.5)
    out, walls = [], []
    for a, b, _ in segs:
        u = (b - a) / np.hypot(*(b - a))
        nrm = np.array([-u[1], u[0]])
        L = np.hypot(*(b - a))
        ts = np.arange(0, L, FENCE_CELL * 2)
        on = np.array([a + u * t + nrm * s for t in ts for s in (-0.2, -0.1, 0.0, 0.1, 0.2)])
        # pokrycie wysoką ścianą liczone po długości: komórka w pasie ±0,2 m
        hit = np.zeros(len(ts), bool)
        for k in range(5):
            pts = on.reshape(len(ts), 5, 2)[:, k]
            jx = ((pts[:, 0] - o[0]) / FENCE_CELL).astype(int)
            jy = ((pts[:, 1] - o[1]) / FENCE_CELL).astype(int)
            okk = (jx >= 0) & (jy >= 0) & (jx < shape[1]) & (jy < shape[0])
            hit[okk] |= high[jy[okk], jx[okk]]
        if hit.mean() >= 0.5:
            walls.append((a, b))
            continue
        busy = [frac(occ, np.array([a + u * t + side * nrm * s
                                    for t in ts for s in (0.4, 0.7, 1.0)]))
                for side in (1, -1)]
        if max(busy) > 0.4:
            continue    # zajęty pas obok: bok samochodu, krzew, żywopłot
        out.append((a, b))
    return join_segments(out), join_segments(walls)


# --- krawężniki ------------------------------------------------------------------
def fine_ground(ground_xyz: np.ndarray, cell: float):
    """Gęsty model gruntu (średnia w komórce, bez interpolacji dalekich luk)."""
    o, ix, iy, shape = _occupancy(ground_xyz[:, :2], cell)
    flat = iy * shape[1] + ix
    s = np.bincount(flat, ground_xyz[:, 2], minlength=shape[0] * shape[1])
    c = np.bincount(flat, minlength=shape[0] * shape[1])
    z = np.full(s.size, np.nan)
    z[c > 0] = s[c > 0] / c[c > 0]
    z = z.reshape(shape)
    empty = np.isnan(z)
    dist, (jy, jx) = ndimage.distance_transform_edt(empty, return_indices=True)
    z = z[jy, jx]
    valid = dist <= 3
    return Grid(float(o[0]), float(o[1]), cell, z, valid)


def detect_kerbs(ground_xyz: np.ndarray, zone, p: Params):
    """Uskok 6–30 cm na krótkim odcinku, z płaskim terenem po obu stronach."""
    if len(ground_xyz) < 100:
        return []
    g = fine_ground(ground_xyz, p.kerb_cell)
    cell = g.cell
    zs = ndimage.gaussian_filter(g.z, 1.0)
    gy, gx = np.gradient(ndimage.gaussian_filter(g.z, 2.0), cell)
    mag = np.hypot(gx, gy)
    cand = (mag > 0.12) & _dense(g.hits, cell, 0.5)
    jy, jx = np.nonzero(cand)
    if len(jx) == 0:
        return []
    ux, uy = gx[jy, jx] / mag[jy, jx], gy[jy, jx] / mag[jy, jx]

    def at(a):  # wysokość w odległości a [m] wzdłuż spadku (w komórkach: wiersz, kolumna)
        return ndimage.map_coordinates(zs, [jy + uy * a / cell, jx + ux * a / cell],
                                       order=1, mode="nearest")
    z_m5, z_m3, z_m15 = at(-0.5), at(-0.3), at(-0.15)
    z_p15, z_p3, z_p5 = at(0.15), at(0.3), at(0.5)
    step = z_p15 - z_m15
    flat = (np.abs(z_p5 - z_p3) <= 0.03) & (np.abs(z_m3 - z_m5) <= 0.03)
    sharp = (np.abs(z_p3 - z_p15) <= 0.04) & (np.abs(z_m15 - z_m3) <= 0.04)
    # tylko maksimum spadku w poprzek (cienka linia)
    m_p = ndimage.map_coordinates(mag, [jy + uy, jx + ux], order=1, mode="nearest")
    m_m = ndimage.map_coordinates(mag, [jy - uy, jx - ux], order=1, mode="nearest")
    peak = (mag[jy, jx] >= m_p) & (mag[jy, jx] >= m_m)
    ok = flat & sharp & peak & (step >= p.kerb_min) & (step <= p.kerb_max)
    xy = np.c_[g.x0 + (jx[ok] + 0.5) * cell, g.y0 + (jy[ok] + 0.5) * cell]
    xy = xy[_outside(zone, xy)]
    segs = extract_segments(xy, cell, 0.1, p.kerb_min_len, 0.6, 0.5)
    return join_segments([(a, b) for a, b, _ in segs], snap=0.6)


# --- skarpy ----------------------------------------------------------------------
def detect_slopes(dtm: Grid, zone, p: Params, scale: int):
    """Strome fragmenty terenu: górna i dolna krawędź + kreski skarpy."""
    from .buildings import _cells_to_polygon
    cell = dtm.cell
    zs = ndimage.gaussian_filter(dtm.z, 1.0)
    gy, gx = np.gradient(zs, cell)
    mag = np.hypot(gx, gy)
    mask = (mag >= math.tan(math.radians(p.slope_min_deg))) & _dense(dtm.hits, cell, 1.0)
    if zone is not None and not zone.is_empty:
        cx, cy = dtm.centers()
        XX, YY = np.meshgrid(cx, cy)
        mask &= ~shapely.contains_xy(zone.buffer(0.5), XX, YY)
    mask = ndimage.binary_opening(ndimage.binary_closing(mask, iterations=1), iterations=1)
    lab, n = ndimage.label(mask, EIGHT)
    out = []
    spacing = p.slope_hachure_mm * scale / 1000.0
    for k in range(1, n + 1):
        m = lab == k
        if m.sum() * cell * cell < p.slope_min_area:
            continue
        zc = zs[m]
        if np.percentile(zc, 95) - np.percentile(zc, 5) < p.slope_min_h:
            continue
        poly = _cells_to_polygon(m, dtm.x0, dtm.y0, cell)
        if poly is None:
            continue
        if poly.geom_type != "Polygon":
            poly = max(poly.geoms, key=lambda g_: g_.area)
        poly = shapely.geometry.polygon.orient(poly.simplify(cell * 0.8), 1.0)
        ring = np.asarray(poly.exterior.coords)
        cls = []
        for a, b in zip(ring[:-1], ring[1:]):
            d = b - a
            L = math.hypot(*d)
            if L == 0:
                cls.append(0)
                continue
            out_n = np.array([d[1], -d[0]]) / L          # na zewnątrz (pierścień CCW)
            mid = (a + b) / 2 - out_n * 2 * cell           # trochę do środka skarpy
            fi = (mid[0] - dtm.x0) / cell - 0.5
            fj = (mid[1] - dtm.y0) / cell - 0.5
            gg = np.array([ndimage.map_coordinates(gx, [[fj], [fi]], order=1, mode="nearest")[0],
                           ndimage.map_coordinates(gy, [[fj], [fi]], order=1, mode="nearest")[0]])
            cs = gg @ out_n / (np.hypot(*gg) + 1e-9)
            cls.append(1 if cs > 0.5 else -1 if cs < -0.5 else 0)
        cls = np.array(cls)
        top = _runs(ring, cls, 1)
        bottom = _runs(ring, cls, -1)
        hach = []
        # rozporządzenie: odstęp kresek = połowa średniej szerokości zbocza
        # (szerokość ~ pole / długość górnej krawędzi); slope_hachure_mm to minimum
        top_len = sum(ln.length for ln in top)
        step = max(spacing, poly.area / top_len / 2) if top_len > 0 else spacing
        for i, ln in enumerate(top):
            for j, d in enumerate(np.arange(step / 2, ln.length, step)):
                s = np.array(ln.interpolate(d).coords[0])
                h = _trace_down(s, gx, gy, dtm, poly, cell)
                if h is None:
                    continue
                if j % 2 == 1:  # co druga kreska krótsza
                    h = LineString([h.coords[0], h.interpolate(0.5, normalized=True).coords[0]])
                hach.append(h)
        if top or bottom:
            out.append(dict(top=top, bottom=bottom, hachures=hach))
    return out


def _runs(ring: np.ndarray, cls: np.ndarray, want: int, min_len: float = 1.0) -> list:
    """Ciągi kolejnych krawędzi pierścienia danej klasy jako linie."""
    n = len(cls)
    if n == 0 or not (cls == want).any():
        return []
    if (cls == want).all():
        return [LineString(ring)]
    start = int(np.flatnonzero(cls != want)[0])   # zaczynamy od krawędzi innej klasy
    lines, cur = [], []
    for k in range(1, n + 1):
        i = (start + k) % n
        if cls[i] == want:
            if not cur:
                cur = [tuple(ring[i])]
            cur.append(tuple(ring[i + 1]))
        elif cur:
            lines.append(LineString(cur))
            cur = []
    if cur:
        lines.append(LineString(cur))
    return [ln for ln in lines if ln.length >= min_len]


def _trace_down(s, gx, gy, dtm: Grid, poly, cell, max_len: float = 30.0):
    pts = [s.copy()]
    q = s.copy()
    step = cell * 0.5
    region = poly.buffer(cell)
    for _ in range(int(max_len / step)):
        fi = (q[0] - dtm.x0) / cell - 0.5
        fj = (q[1] - dtm.y0) / cell - 0.5
        g = np.array([ndimage.map_coordinates(gx, [[fj], [fi]], order=1, mode="nearest")[0],
                      ndimage.map_coordinates(gy, [[fj], [fi]], order=1, mode="nearest")[0]])
        L = np.hypot(*g)
        if L < 1e-6:
            break
        q = q - g / L * step
        if not region.contains(Point(q)):
            break
        pts.append(q.copy())
    if len(pts) < 3:
        return None
    return LineString(pts)


def detect_features(xyz: np.ndarray, is_ground: np.ndarray, dtm: Grid, buildings: list,
                    p: Params, progress=None) -> Features:
    zone = unary_union(buildings).buffer(0.5) if buildings else None
    ng = xyz[~is_ground]
    hag = ng[:, 2] - dtm.sample(ng[:, 0], ng[:, 1])
    ok = np.isfinite(hag)
    ng, hag = ng[ok], hag[ok]
    f = Features()
    if progress:
        progress(0.0, "Drzewa i słupy")
    if len(ng):
        f.trees, f.poles = detect_stems(ng, hag, zone, dtm, p)
    if progress:
        progress(0.3, "Ogrodzenia")
    stems = np.vstack([f.trees[:, :2], f.poles[:, :2]])
    if len(ng):
        f.fences, f.walls = detect_fences(ng, hag, zone, stems, p)
    if progress:
        progress(0.55, "Krawężniki")
    f.kerbs = detect_kerbs(xyz[is_ground], zone, p)
    if progress:
        progress(0.8, "Skarpy")
    f.slopes = detect_slopes(dtm, zone, p, p.scale)
    return f
