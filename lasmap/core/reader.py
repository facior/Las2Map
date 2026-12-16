"""Strumieniowe czytanie LAS/LAZ z przerzedzaniem wokselami 3D.

Nie ufamy zasięgowi z nagłówka (bywa wyzerowany) — wszystko liczymy z punktów.
W każdym wokselu zostaje jeden punkt: najniższy.
"""
from typing import Callable, Optional
import numpy as np
import laspy

_BITS = 21
_HALF = 1 << (_BITS - 1)
_MASK = (1 << _BITS) - 1

Progress = Optional[Callable[[float, str], None]]


class Cancelled(Exception):
    pass


def usable_points(pts):
    """Odrzuć szum i punkty wyłączone przez autora LAS przed liczeniem zasięgu."""
    cls = np.asarray(pts.classification)
    return (cls != 7) & (cls != 18) & (np.asarray(pts.withheld) == 0)


def _reduce(keys: np.ndarray, xyz: np.ndarray):
    """Zostaw jeden (najniższy) punkt na klucz."""
    order = np.lexsort((xyz[:, 2], keys))
    keys, xyz = keys[order], xyz[order]
    first = np.ones(len(keys), bool)
    first[1:] = keys[1:] != keys[:-1]
    return keys[first], xyz[first]


def read_thinned(path: str, voxel: float, chunk: int = 5_000_000,
                 progress: Progress = None, cancel=None, stats=None) -> np.ndarray:
    """Zwraca tablicę (N,3) float64 przerzedzonych punktów."""
    if not np.isfinite(voxel) or voxel <= 0 or chunk < 1:
        raise ValueError("Rozmiar woksela i liczba punktów w porcji muszą być dodatnie.")
    origin = None
    skipped = 0
    acc_k, acc_p = [], []
    acc_n = 0
    with laspy.open(path) as f:
        total = f.header.point_count or 1
        done = 0
        for pts in f.chunk_iterator(chunk):
            if cancel is not None and cancel.is_set():
                raise Cancelled()
            done += len(pts)
            valid = usable_points(pts)
            if not valid.all():
                skipped += int((~valid).sum())
                pts = pts[valid]
            x = np.asarray(pts.x, dtype=np.float64)
            y = np.asarray(pts.y, dtype=np.float64)
            z = np.asarray(pts.z, dtype=np.float64)
            if len(x) == 0:
                continue
            if origin is None:
                origin = np.floor(np.array([x.min(), y.min(), z.min()]) / voxel) * voxel
            # współrzędne względne trzymane w float32 (oszczędność pamięci)
            rel = np.empty((len(x), 3), np.float32)
            rel[:, 0] = x - origin[0]
            rel[:, 1] = y - origin[1]
            rel[:, 2] = z - origin[2]
            idx = np.floor(np.c_[x - origin[0], y - origin[1], z - origin[2]] / voxel
                           ).astype(np.int64) + _HALF
            if (idx < 0).any() or (idx > _MASK).any():
                raise ValueError("Zasięg chmury zbyt duży dla przerzedzania "
                                 f"wokselem {voxel} m — zwiększ woksel.")
            keys = (idx[:, 0] << (2 * _BITS)) | (idx[:, 1] << _BITS) | idx[:, 2]
            k, p = _reduce(keys, rel)
            acc_k.append(k)
            acc_p.append(p)
            acc_n += len(k)
            # okresowo scal, żeby duplikaty między kawałkami nie rosły
            if acc_n > 4 * chunk and len(acc_k) > 1:
                k, p = _reduce(np.concatenate(acc_k), np.concatenate(acc_p))
                acc_k, acc_p, acc_n = [k], [p], len(k)
            if progress:
                progress(min(done / total, 1.0), f"Czytanie: {done:,} pkt")
    if stats is not None:
        stats.update(total=done, skipped=skipped)
    if origin is None:
        return np.empty((0, 3))
    k, p = _reduce(np.concatenate(acc_k), np.concatenate(acc_p))
    return p.astype(np.float64) + origin
