import numpy as np
import laspy
import pytest

# Budynek syntetyczny: 10 x 12 m, wys. 6 m, w środku terenu 60 x 60 m
BLD = (25.0, 24.0, 35.0, 36.0)
BLD_H = 6.0


def terrain_z(x):
    return 0.02 * x


def make_cloud(density=25, building=True, small_obj=False, seed=0, tree=False,
               walls=(0, 1, 2, 3)):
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
        side = np.where(t < w, 0, np.where(t < w + d, 1, np.where(t < 2 * w + d, 2, 3)))
        keep = np.isin(side, walls)
        parts.append(np.c_[wx, wy, base + h][keep])
        k = int(w * d * density)
        parts.append(np.c_[rng.uniform(x0, x1, k), rng.uniform(y0, y1, k),
                           np.full(k, base + BLD_H)])
    if small_obj:
        k = int(4 * 3 * 4 * density)
        sx, sy = rng.uniform(5, 7, k), rng.uniform(5, 7, k)
        parts.append(np.c_[sx, sy, terrain_z(sx) + rng.uniform(0, 3, k)])
    if tree:  # pień r=0,2 m do 3 m + kula korony r=3 m na wys. 6 m, w (45, 12)
        tx, ty = 45.0, 12.0
        k = int(2 * np.pi * 0.2 * 3 * density * 4)
        a = rng.uniform(0, 2 * np.pi, k)
        parts.append(np.c_[tx + 0.2 * np.cos(a), ty + 0.2 * np.sin(a),
                           terrain_z(tx) + rng.uniform(0, 3, k)])
        k = int(4 * np.pi * 9 * density)
        v = rng.normal(size=(k, 3)); v /= np.linalg.norm(v, axis=1)[:, None]
        parts.append(np.c_[tx + 3 * v[:, 0], ty + 3 * v[:, 1], terrain_z(tx) + 6 + 3 * v[:, 2]])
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


# --- scena do etapu 2 -------------------------------------------------------------
FENCE = [(5.0, 10.0), (25.0, 10.0), (25.0, 25.0)]
POLE = (45.0, 8.0)
TREE = (45.0, 25.0)
CAR = (8.0, 30.0)
BUSH = (35.0, 15.0)


def scene_z(x, y):
    """Teren płaski + krawężnik 15 cm wzdłuż y=40 + skarpa 2 m między y=50 a y=54."""
    z = np.where((y > 40) & (x > 5) & (x < 55), 0.15, 0.0)
    return z + 2.0 * np.clip((y - 50) / 4, 0, 1)


def make_scene(density=100, seed=1):
    """Zwraca (xyz, is_ground)."""
    rng = np.random.default_rng(seed)
    n = int(60 * 60 * density)
    x, y = rng.uniform(0, 60, n), rng.uniform(0, 60, n)
    g = np.c_[x, y, scene_z(x, y) + rng.normal(0, 0.004, n)]
    objs = []
    # ogrodzenie: cienka pionowa ściana 1,5 m
    for (x0, y0), (x1, y1) in zip(FENCE[:-1], FENCE[1:]):
        L = np.hypot(x1 - x0, y1 - y0)
        k = int(L * 1.5 * density)
        t = rng.uniform(0, 1, k)
        px = x0 + t * (x1 - x0) + rng.normal(0, 0.01, k)
        py = y0 + t * (y1 - y0) + rng.normal(0, 0.01, k)
        objs.append(np.c_[px, py, scene_z(px, py) + rng.uniform(0.05, 1.5, k)])

    def column(cx, cy, r, h0, h1, k):
        a = rng.uniform(0, 2 * np.pi, k)
        return np.c_[cx + r * np.cos(a), cy + r * np.sin(a), rng.uniform(h0, h1, k)]
    objs.append(column(*POLE, 0.08, 0.0, 7.0, 3000))                 # słup
    objs.append(column(*TREE, 0.25, 0.0, 3.5, 4000))                 # pień
    v = rng.normal(size=(6000, 3)); v /= np.linalg.norm(v, axis=1)[:, None]
    objs.append(np.c_[TREE[0] + 3 * v[:, 0], TREE[1] + 3 * v[:, 1], 6 + 3 * v[:, 2]])
    # samochód 4,5 x 1,8 x 1,5: boki + dach
    cx, cy = CAR
    k = 6000
    t = rng.uniform(0, 1, k); s = rng.integers(0, 4, k); hh = rng.uniform(0.3, 1.5, k)
    px = np.where(s == 0, cx + 4.5 * t, np.where(s == 1, cx + 4.5, np.where(s == 2, cx + 4.5 * t, cx)))
    py = np.where(s == 0, cy, np.where(s == 1, cy + 1.8 * t, np.where(s == 2, cy + 1.8, cy + 1.8 * t)))
    objs.append(np.c_[px, py, hh])
    k = int(4.5 * 1.8 * density)
    objs.append(np.c_[cx + rng.uniform(0, 4.5, k), cy + rng.uniform(0, 1.8, k), np.full(k, 1.5)])
    # krzew: kula r=1 m
    v = rng.normal(size=(4000, 3)); v /= np.linalg.norm(v, axis=1)[:, None]
    r = rng.uniform(0.3, 1.0, 4000)[:, None]
    objs.append(np.c_[BUSH[0] + r[:, 0] * v[:, 0], BUSH[1] + r[:, 0] * v[:, 1], 1.0 + r[:, 0] * v[:, 2]])
    o = np.vstack(objs)
    xyz = np.vstack([g, o])
    is_g = np.r_[np.ones(len(g), bool), np.zeros(len(o), bool)]
    return xyz, is_g
