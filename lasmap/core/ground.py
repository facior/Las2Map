"""Klasyfikacja gruntu (CSF) i numeryczny model terenu (NMT).

Siatki działają na dwóch pierwszych kolumnach tablicy punktów (c0, c1) —
niezależnie od tego, czy to (x, y) lokalne, czy (X, Y) PL-2000.
"""
from dataclasses import dataclass
import numpy as np
from scipy import ndimage
from scipy.interpolate import griddata
import CSF

from .params import Params


@dataclass
class Grid:
    x0: float
    y0: float
    cell: float
    z: np.ndarray      # [ny, nx]
    hits: np.ndarray   # [ny, nx] bool — komórka miała punkty gruntu

    @property
    def shape(self):
        return self.z.shape

    def index(self, x, y):
        return (np.floor((x - self.x0) / self.cell).astype(np.int64),
                np.floor((y - self.y0) / self.cell).astype(np.int64))

    def sample(self, x, y) -> np.ndarray:
        """Interpolacja dwuliniowa między środkami komórek; NaN poza siatką."""
        ny, nx = self.z.shape
        fx = (np.asarray(x, float) - self.x0) / self.cell - 0.5
        fy = (np.asarray(y, float) - self.y0) / self.cell - 0.5
        out = np.full(fx.shape, np.nan)
        ok = (fx >= -0.5) & (fx <= nx - 0.5) & (fy >= -0.5) & (fy <= ny - 0.5)
        fx = np.clip(fx[ok], 0, nx - 1); fy = np.clip(fy[ok], 0, ny - 1)
        i0 = np.minimum(np.floor(fx).astype(int), max(nx - 2, 0))
        j0 = np.minimum(np.floor(fy).astype(int), max(ny - 2, 0))
        i1 = np.minimum(i0 + 1, nx - 1); j1 = np.minimum(j0 + 1, ny - 1)
        tx = fx - i0; ty = fy - j0
        z = self.z
        out[ok] = (z[j0, i0] * (1 - tx) * (1 - ty) + z[j0, i1] * tx * (1 - ty)
                   + z[j1, i0] * (1 - tx) * ty + z[j1, i1] * tx * ty)
        return out

    def centers(self):
        ny, nx = self.z.shape
        return (self.x0 + (np.arange(nx) + 0.5) * self.cell,
                self.y0 + (np.arange(ny) + 0.5) * self.cell)


def _lowest_per_cell(xyz: np.ndarray, cell: float):
    """Indeksy najniższego punktu w każdej komórce 2D."""
    ix = np.floor((xyz[:, 0] - xyz[:, 0].min()) / cell).astype(np.int64)
    iy = np.floor((xyz[:, 1] - xyz[:, 1].min()) / cell).astype(np.int64)
    key = ix * (iy.max() + 1) + iy
    order = np.lexsort((xyz[:, 2], key))
    k = key[order]
    first = np.ones(len(k), bool); first[1:] = k[1:] != k[:-1]
    return order[first]


def _csf(pts: np.ndarray, p: Params) -> np.ndarray:
    """CSF dla jednego kafla; zwraca maskę gruntu."""
    if len(pts) < 10:
        return np.ones(len(pts), bool)
    c = CSF.CSF()
    c.params.bSloopSmooth = True  # zachowuje wierzchołki skarp i kopców
    c.params.cloth_resolution = p.csf_cloth
    c.params.rigidness = p.csf_rigid
    c.params.class_threshold = p.csf_thresh
    o = pts.min(axis=0)
    c.setPointCloud(np.ascontiguousarray(pts - o, dtype=np.float64))
    g, ng = CSF.VecInt(), CSF.VecInt()
    c.do_filtering(g, ng, False)
    m = np.zeros(len(pts), bool)
    m[np.array(list(g), dtype=np.int64)] = True
    return m


def classify_ground(xyz: np.ndarray, p: Params, progress=None,
                    tile: float = 100.0, overlap: float = 10.0) -> np.ndarray:
    """Maska gruntu dla wszystkich punktów.

    CSF liczony jest tylko na najniższych punktach w komórkach 0,1 m (szybko),
    w kafelkach z zakładką; potem z punktów gruntu powstaje tymczasowy NMT,
    a za grunt uznaje się każdy punkt bliżej niż csf_thresh od tego NMT.
    """
    if len(xyz) == 0:
        return np.zeros(0, bool)
    low_idx = _lowest_per_cell(xyz, 0.1)
    low = xyz[low_idx]
    seed = np.zeros(len(low), bool)
    x0, y0 = low[:, 0].min(), low[:, 1].min()
    nx = max(1, int(np.ceil((low[:, 0].max() - x0) / tile)))
    ny = max(1, int(np.ceil((low[:, 1].max() - y0) / tile)))
    ti = np.clip(np.floor((low[:, 0] - x0) / tile).astype(int), 0, nx - 1)
    tj = np.clip(np.floor((low[:, 1] - y0) / tile).astype(int), 0, ny - 1)
    n = 0
    for i in range(nx):
        for j in range(ny):
            ax, ay = x0 + i * tile, y0 + j * tile
            core = (ti == i) & (tj == j)
            if not core.any():
                continue
            ext = ((low[:, 0] >= ax - overlap) & (low[:, 0] < ax + tile + overlap) &
                   (low[:, 1] >= ay - overlap) & (low[:, 1] < ay + tile + overlap)) | core
            eidx = np.flatnonzero(ext)
            m = _csf(low[eidx], p)
            in_core = core[eidx]
            seed[eidx[in_core]] = m[in_core]
            n += 1
            if progress:
                progress(n / (nx * ny), f"Grunt: kafel {n}/{nx * ny}")
    if not seed.any():
        return np.zeros(len(xyz), bool)
    tmp = build_dtm(low[seed], max(p.csf_cloth, 0.25))
    dz = xyz[:, 2] - tmp.sample(xyz[:, 0], xyz[:, 1])
    return np.abs(dz) <= p.csf_thresh


def build_dtm(ground_xyz: np.ndarray, cell: float) -> Grid:
    """NMT: dolny kwartyl Z gruntu w komórce, dziury wypełnione interpolacją."""
    x0 = np.floor(ground_xyz[:, 0].min() / cell) * cell
    y0 = np.floor(ground_xyz[:, 1].min() / cell) * cell
    ix = np.floor((ground_xyz[:, 0] - x0) / cell).astype(np.int64)
    iy = np.floor((ground_xyz[:, 1] - y0) / cell).astype(np.int64)
    nx, ny = int(ix.max()) + 1, int(iy.max()) + 1
    key = iy * nx + ix
    order = np.lexsort((ground_xyz[:, 2], key))
    k = key[order]
    uk, start, cnt = np.unique(k, return_index=True, return_counts=True)
    med = ground_xyz[order[start + cnt // 4], 2]  # dolny kwartyl: mniejszy wpływ podstaw ścian
    z = np.full(ny * nx, np.nan)
    z[uk] = med
    z = z.reshape(ny, nx)
    hits = ~np.isnan(z)
    if (~hits).any() and hits.sum() >= 3:
        jj, ii = np.nonzero(hits)
        hj, hi = np.nonzero(~hits)
        try:
            z[hj, hi] = griddata((ii, jj), z[jj, ii], (hi, hj), method="linear")
        except Exception:
            pass
        still = np.isnan(z)
        if still.any():
            idx = ndimage.distance_transform_edt(still, return_distances=False,
                                                 return_indices=True)
            z = z[idx[0], idx[1]]
    return Grid(float(x0), float(y0), float(cell), z, hits)
