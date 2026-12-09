"""Pikiety wysokościowe: siatka + punkty charakterystyczne z uproszczenia TIN."""
import numpy as np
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
    return pts_out[np.argsort(-e, kind="stable")]


def make_spots(dtm: Grid, ground_xyz: np.ndarray, p: Params,
               obstacles_xyz: np.ndarray | None = None) -> np.ndarray:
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

    cand = np.vstack([tin[:, :2], grid]) if len(tin) else grid
    tree = cKDTree(ground_xyz[:, :2])
    nb = tree.query_ball_point(cand, SUPPORT_R)
    if obstacles_xyz is not None and len(obstacles_xyz):
        blocked = cKDTree(obstacles_xyz[:, :2]).query(cand, k=1,
                                                      distance_upper_bound=SUPPORT_R)[0]
        nb = [ids if not np.isfinite(b) else [] for ids, b in zip(nb, blocked)]
    out = []
    acc = {}  # haszowanie przestrzenne do kontroli min. odstępu
    d = p.spot_min_dist
    for c, ids in zip(cand, nb):
        if not ids:
            continue
        k = (int(np.floor(c[0] / d)), int(np.floor(c[1] / d)))
        close = False
        for a in range(k[0] - 1, k[0] + 2):
            for b in range(k[1] - 1, k[1] + 2):
                for q in acc.get((a, b), ()):
                    if (q[0] - c[0]) ** 2 + (q[1] - c[1]) ** 2 < d * d:
                        close = True
                        break
        if close:
            continue
        z = float(np.median(ground_xyz[ids, 2]))
        acc.setdefault(k, []).append((c[0], c[1]))
        out.append((c[0], c[1], z))
    return np.array(out) if out else np.empty((0, 3))
