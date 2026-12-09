"""Szybki podgląd chmury w układzie lokalnym (do wskazywania punktów dostosowania).

Czyta próbkę punktów rozrzuconą po całym pliku (skoki seek), bez czytania całości,
i buduje z niej obraz z góry: cieniowanie numerycznego modelu pokrycia.
"""
from dataclasses import dataclass
import numpy as np
import laspy
from scipy import ndimage
from scipy.spatial import cKDTree

from .reader import Cancelled

PICK_R = 0.3     # promień szukania punktów wokół kliknięcia [m]
MAX_PX = 2500    # najdłuższy bok obrazu [piksele]


def sample_points(path: str, target: int = 3_000_000, run: int = 64,
                  progress=None, cancel=None, seed: int = 0) -> np.ndarray:
    """Zwraca około `target` punktów (N,3) rozrzuconych po całym pliku.

    Skaner zapisuje punkty liniami skanowania, więc bierzemy wiele krótkich
    fragmentów (po `run` punktów) z losowych miejsc pliku. Nieskompresowany LAS
    czytamy przez mapowanie pamięci (tylko potrzebne strony dysku), LAZ w całości.
    """
    rng = np.random.default_rng(seed)
    with laspy.open(path) as f:
        h = f.header
        n = h.point_count
        if n == 0:
            return np.empty((0, 3))
        compressed = h.are_points_compressed
        if n <= target or compressed:
            keep = min(1.0, target / n)
            parts, done = [], 0
            for pts in f.chunk_iterator(1_000_000):
                if cancel is not None and cancel.is_set():
                    raise Cancelled()
                xyz = np.c_[pts.x, pts.y, pts.z]
                if keep < 1:
                    xyz = xyz[rng.random(len(xyz)) < keep]
                parts.append(xyz)
                done += len(pts)
                if progress:
                    progress(done / n, f"Podgląd chmury: {done:,} pkt")
            return np.vstack(parts)
        offset, reclen = h.offset_to_point_data, h.point_format.size
        scales, offs = np.asarray(h.scales), np.asarray(h.offsets)
    mm = np.memmap(path, np.uint8, "r", offset=offset, shape=(n, reclen))
    k = target // run
    starts = np.sort(rng.integers(0, n - run, k))
    out = np.empty((k * run, 3))
    step = 20_000
    for i in range(0, k, step):
        if cancel is not None and cancel.is_set():
            raise Cancelled()
        idx = (starts[i:i + step, None] + np.arange(run)).ravel()
        rec = np.ascontiguousarray(mm[idx, :12])
        out[i * run:i * run + len(idx)] = rec.view("<i4").reshape(-1, 3) * scales + offs
        if progress:
            progress(i / k, f"Podgląd chmury: {i * run:,} pkt")
    del mm
    return out


@dataclass
class Overview:
    xyz: np.ndarray          # próbka punktów (układ lokalny)
    x0: float                # lewy dolny róg rastra
    y0: float
    cell: float
    image: np.ndarray        # uint8 RGB, wiersz 0 = północ (góra)
    tree: cKDTree

    def pick(self, x: float, y: float, r: float = PICK_R):
        """Wysokość w punkcie: niski kwantyl punktów w promieniu r (grunt przy ścianie).
        Zwraca None, gdy w pobliżu nie ma punktów."""
        idx = self.tree.query_ball_point([x, y], r)
        if not idx:
            return None
        return float(np.percentile(self.xyz[idx, 2], 5))


def build_overview(xyz: np.ndarray) -> Overview:
    lo = np.percentile(xyz[:, :2], 0.2, axis=0) - 2.0
    hi = np.percentile(xyz[:, :2], 99.8, axis=0) + 2.0
    inside = np.all((xyz[:, :2] >= lo) & (xyz[:, :2] <= hi), axis=1)
    xyz = xyz[inside]
    span = float((hi - lo).max())
    cell = max(0.05, span / MAX_PX)
    nx = int((hi[0] - lo[0]) / cell) + 1
    ny = int((hi[1] - lo[1]) / cell) + 1
    ix = ((xyz[:, 0] - lo[0]) / cell).astype(np.int64)
    iy = ((xyz[:, 1] - lo[1]) / cell).astype(np.int64)
    flat = iy * nx + ix
    dsm = np.full(nx * ny, -np.inf)
    np.maximum.at(dsm, flat, xyz[:, 2])
    dsm = dsm.reshape(ny, nx)
    empty = ~np.isfinite(dsm)
    if empty.all():
        dsm[:] = 0
    elif empty.any():
        dist, (iy_, ix_) = ndimage.distance_transform_edt(empty, return_indices=True)
        dsm = dsm[iy_, ix_]
        empty = dist > max(2, int(0.3 / cell))   # większe dziury zostają puste
    gy, gx = np.gradient(dsm, cell)
    slope = np.pi / 2 - np.arctan(np.hypot(gx, gy))
    aspect = np.arctan2(-gx, gy)
    az, alt = np.radians(315), np.radians(45)
    hs = np.sin(alt) * np.sin(slope) + np.cos(alt) * np.cos(slope) * np.cos(az - aspect)
    hs = np.clip(hs, 0, 1)
    # kolor wg wysokości (niebieski nisko -> żółty wysoko), przyciemniony cieniowaniem
    zl, zh = np.percentile(dsm[~empty] if (~empty).any() else dsm, [2, 98])
    t = np.clip((dsm - zl) / max(zh - zl, 1e-6), 0, 1)
    rgb = np.stack([60 + 195 * t, 90 + 130 * t, 160 - 110 * t], -1)
    rgb = rgb * (0.35 + 0.65 * hs[..., None])
    rgb[empty] = (32, 36, 42)
    img = np.ascontiguousarray(rgb[::-1].astype(np.uint8))
    return Overview(xyz, float(lo[0]), float(lo[1]), cell, img, cKDTree(xyz[:, :2]))
