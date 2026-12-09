import numpy as np
import laspy
import pytest

# Budynek syntetyczny: 10 x 12 m, wys. 6 m, w środku terenu 60 x 60 m
BLD = (25.0, 24.0, 35.0, 36.0)
BLD_H = 6.0


def terrain_z(x):
    return 0.02 * x


def make_cloud(density=25, building=True, small_obj=False, seed=0):
    rng = np.random.default_rng(seed)
    n = int(60 * 60 * density)
    x = rng.uniform(0, 60, n)
    y = rng.uniform(0, 60, n)
    if building:
        x0, y0, x1, y1 = BLD
        inside = (x > x0) & (x < x1) & (y > y0) & (y < y1)
        x, y = x[~inside], y[~inside]
    z = terrain_z(x) + rng.normal(0, 0.005, x.size)
    parts = [np.c_[x, y, z]]
    if building:
        x0, y0, x1, y1 = BLD
        base = terrain_z((x0 + x1) / 2)
        m = int(2 * (x1 - x0 + y1 - y0) * BLD_H * density)
        t = rng.uniform(0, 2 * (x1 - x0 + y1 - y0), m)
        h = rng.uniform(0, BLD_H, m)
        w, d = x1 - x0, y1 - y0
        wx = np.where(t < w, x0 + t,
             np.where(t < w + d, x1,
             np.where(t < 2 * w + d, x1 - (t - w - d), x0)))
        wy = np.where(t < w, y0,
             np.where(t < w + d, y0 + (t - w),
             np.where(t < 2 * w + d, y1, y1 - (t - 2 * w - d))))
        parts.append(np.c_[wx, wy, base + h])
        k = int(w * d * density)
        parts.append(np.c_[rng.uniform(x0, x1, k), rng.uniform(y0, y1, k),
                           np.full(k, base + BLD_H)])
    if small_obj:
        k = int(4 * 3 * 4 * density)
        sx, sy = rng.uniform(5, 7, k), rng.uniform(5, 7, k)
        parts.append(np.c_[sx, sy, terrain_z(sx) + rng.uniform(0, 3, k)])
    return np.vstack(parts)


def write_las(path, xyz, zero_header=True):
    hdr = laspy.LasHeader(point_format=6, version="1.4")
    hdr.scales = np.array([0.001, 0.001, 0.001])
    hdr.offsets = np.array([0.0, 0.0, 0.0])
    las = laspy.LasData(hdr)
    las.x, las.y, las.z = xyz[:, 0], xyz[:, 1], xyz[:, 2]
    las.write(str(path))
    if zero_header:  # jak w chmura_teren – zasięg w nagłówku wyzerowany
        with open(path, "r+b") as f:
            f.seek(179)
            f.write(b"\0" * 48)
    return path


@pytest.fixture
def synth_xyz():
    return make_cloud()


@pytest.fixture
def synth_las(tmp_path, synth_xyz):
    return write_las(tmp_path / "synth.las", synth_xyz)
