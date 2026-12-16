"""Pikiety wysokościowe: siatka + punkty charakterystyczne z uproszczenia TIN."""
import numpy as np
from scipy import ndimage
from scipy.spatial import Delaunay, cKDTree

from .ground import Grid
from .params import Params

MAX_TIN = 20_000
SUPPORT_R = 0.5
OBST_LO, OBST_HI = 0.2, 2.0


def obstacles(xyz: np.ndarray, is_ground: np.ndarray, dtm: Grid) -> np.ndarray:
    ng = xyz[~is_ground]
    hag = ng[:, 2] - dtm.sample(ng[:, 0], ng[:, 1])
    return ng[(hag >= OBST_LO) & (hag <= OBST_HI)]


def _tin_points(dtm: Grid, init: np.ndarray, tol: float) -> np.ndarray:
    """Zachłanne (porcjami) wstawianie punktów NMT o największej odchyłce od TIN.

    Wynik posortowany malejąco wg odchyłki w chwili wstawienia — najważniejsze
    punkty (wierzchołki, dna) mają pierwszeństwo przy kontroli min. odstępu."""
    cx, cy = dtm.centers()
    jj, ii = np.nonzero(dtm.hits)
    if len(jj) == 0:
        return np.empty((0, 3))
    P = np.c_[cx[ii], cy[jj], dtm.z[jj, ii]]
    pts = init.copy()
    # Przy milionowych współrzędnych PL-2000 Qhull może scalać bliskie wierzchołki.
    origin = np.array([dtm.x0, dtm.y0])
    P[:, :2] -= origin
    pts[:, :2] -= origin
    added, errs = [], []
    for _ in range(50):
        try:
            tri = Delaunay(pts[:, :2])
        except Exception:
            break
        s = tri.find_simplex(P[:, :2])
        ok = s >= 0
        T = tri.transform[s[ok]]
        b = np.einsum("ijk,ik->ij", T[:, :2], P[ok, :2] - T[:, 2])
        bary = np.c_[b, 1 - b.sum(1)]
        zt = (pts[tri.simplices[s[ok]], 2] * bary).sum(1)
        err = np.abs(P[ok, 2] - zt)
        sel = err > tol
        if not sel.any():
            break
        idx = np.flatnonzero(ok)[sel]
        es, ss = err[sel], s[ok][sel]
        # najgorszy punkt w każdym trójkącie
        order = np.lexsort((-es, ss))
        first = np.ones(len(order), bool)
        first[1:] = ss[order][1:] != ss[order][:-1]
        new = P[idx[order[first]]]
        new_err = es[order[first]]
        room = MAX_TIN - sum(len(a) for a in added)
        if room <= 0:
            break
        new = new[:room]
        added.append(new)
        errs.append(new_err[:room])
        pts = np.vstack([pts, new])
    if not added:
        return np.empty((0, 3))
    pts_out, e = np.vstack(added), np.concatenate(errs)
    pts_out[:, :2] += origin
    return pts_out[np.argsort(-e, kind="stable")]


def _spot_height(c, pts):
    """Wysokość w miejscu pikiety, bez uśredniania obu stron uskoku."""
    if len(pts) < 3:
        return None
    xy = pts[:, :2] - c
    r = np.hypot(*xy.T)
    if r.min() > 0.40:
        return None
    z = pts[:, 2]
    if len(z) >= 8:
        # Dopasowanie płaszczyzny na zboczu, także przy nierównej gęstości skanu.
        A = np.c_[xy, np.ones(len(z))]
        coef, _, rank, _ = np.linalg.lstsq(A, z, rcond=None)
        if rank == 3:
            res = np.abs(z - A @ coef)
            good = res <= max(0.015, 3 * np.median(res))
            if good.sum() >= 0.75 * len(z) and np.median(res) <= 0.015:
                coef, _, rank, _ = np.linalg.lstsq(A[good], z[good], rcond=None)
                if rank == 3 and z.min() - 0.02 <= coef[2] <= z.max() + 0.02:
                    return float(coef[2])
    near = z[np.argsort(r)[:9]]
    return float(np.median(near))


def _fill_candidates(dtm, spacing):
    """Gęsto pomierzone miejsca między oczkami siatki, np. na wąskiej jezdni."""
    window = max(3, round(1.0 / dtm.cell) | 1)
    cover = ndimage.uniform_filter(dtm.hits.astype(float), window, mode="constant")
    j, i = np.nonzero(dtm.hits & (cover >= 0.7))
    if not len(i):
        return np.empty((0, 2))
    # Jeden kandydat na mały kwadrat, najpierw obszary o największym pokryciu.
    step = max(1, int(spacing / (4 * dtm.cell)))
    key = (j // step) * (dtm.shape[1] // step + 1) + i // step
    quality = np.round(cover[j, i], 5)
    order = np.argsort(-quality, kind="stable")
    _, first = np.unique(key[order], return_index=True)
    idx = order[np.sort(first)]
    cx, cy = dtm.centers()
    return np.c_[cx[i[idx]], cy[j[idx]]]


def make_spots(dtm: Grid, ground_xyz: np.ndarray, p: Params,
               obstacles_xyz: np.ndarray | None = None, allowed=None, stats=None) -> np.ndarray:
    """obstacles_xyz: punkty nie-gruntu 0,2–2 m nad NMT (ściany, auta, krzaki) —
    w ich pobliżu (SUPPORT_R) pikiet nie stawiamy."""
    if len(ground_xyz) == 0:
        return np.empty((0, 3))
    ny, nx = dtm.shape
    xmin, ymin = dtm.x0, dtm.y0
    xmax, ymax = xmin + nx * dtm.cell, ymin + ny * dtm.cell
    g = p.spot_grid
    gx = np.arange(np.ceil(xmin / g) * g, xmax + 1e-9, g)
    gy = np.arange(np.ceil(ymin / g) * g, ymax + 1e-9, g)
    GX, GY = np.meshgrid(gx, gy)
    grid = np.c_[GX.ravel(), GY.ravel()]
    corners = np.array([[xmin, ymin], [xmax, ymin], [xmin, ymax], [xmax, ymax]])
    init2 = np.unique(np.vstack([grid, corners]), axis=0)
    init = np.c_[init2, dtm.sample(init2[:, 0], init2[:, 1])]
    init[np.isnan(init[:, 2]), 2] = np.nanmean(dtm.z)
    tin = _tin_points(dtm, init, p.tin_tol)

    extra_dist = max(p.spot_min_dist, 0.72 * g)
    extra = _fill_candidates(dtm, extra_dist)
    cand = np.vstack([tin[:, :2], grid, extra])
    primary = len(tin) + len(grid)
    tree = cKDTree(ground_xyz[:, :2])
    valid = tree.query_ball_point(cand, SUPPORT_R, return_length=True) >= 3
    if obstacles_xyz is not None and len(obstacles_xyz):
        blocked = cKDTree(obstacles_xyz[:, :2]).query(cand, k=1,
                                                      distance_upper_bound=SUPPORT_R)[0]
        valid &= ~np.isfinite(blocked)
    if allowed is not None and valid.any():
        valid[valid] = allowed(cand[valid])
    out = []
    added = 0
    acc = {}  # haszowanie przestrzenne do kontroli min. odstępu
    for i in np.flatnonzero(valid):
        c = cand[i]
        d = p.spot_min_dist if i < primary else extra_dist
        k = (int(np.floor(c[0] / extra_dist)), int(np.floor(c[1] / extra_dist)))
        close = False
        for a in range(k[0] - 1, k[0] + 2):
            for b in range(k[1] - 1, k[1] + 2):
                for q in acc.get((a, b), ()):
                    if (q[0] - c[0]) ** 2 + (q[1] - c[1]) ** 2 < d * d:
                        close = True
                        break
        if close:
            continue
        ids = tree.query_ball_point(c, SUPPORT_R)
        z = _spot_height(c, ground_xyz[ids])
        if z is None:
            continue
        if i >= primary:
            added += 1
        acc.setdefault(k, []).append((c[0], c[1]))
        out.append((c[0], c[1], z))
    if stats is not None:
        stats["added"] = added
    return np.array(out) if out else np.empty((0, 3))
