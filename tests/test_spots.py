import numpy as np
from lasmap.core.ground import classify_ground, build_dtm
from lasmap.core.params import Params
from lasmap.core.spots import make_spots, obstacles
from tests.conftest import BLD, make_cloud, terrain_z


def _run(xyz, p=Params()):
    g = classify_ground(xyz, p)
    dtm = build_dtm(xyz[g], p.dtm_cell)
    return make_spots(dtm, xyz[g], p, obstacles(xyz, g, dtm))


def test_plane_grid_only(synth_xyz):
    s = _run(synth_xyz)
    on_grid = (np.abs(s[:, :2] / 10 - np.round(s[:, :2] / 10)) < 1e-6).all(axis=1)
    assert 40 <= on_grid.sum() <= 49
    # dodatkowe punkty charakterystyczne dopuszczalne tylko przy budynku
    x0, y0, x1, y1 = BLD
    extra = s[~on_grid]
    near = (extra[:, 0] > x0 - 3) & (extra[:, 0] < x1 + 3) &            (extra[:, 1] > y0 - 3) & (extra[:, 1] < y1 + 3)
    assert near.all() and len(extra) <= 8
    assert np.allclose(s[:, 2], terrain_z(s[:, 0]), atol=0.02)


def test_no_spot_in_building(synth_xyz):
    s = _run(synth_xyz)
    x0, y0, x1, y1 = BLD
    inside = (s[:, 0] > x0) & (s[:, 0] < x1) & (s[:, 1] > y0) & (s[:, 1] < y1)
    assert not inside.any()


def test_min_distance(synth_xyz):
    s = _run(synth_xyz)
    d = np.linalg.norm(s[:, None, :2] - s[None, :, :2], axis=2)
    np.fill_diagonal(d, 1e9)
    assert d.min() >= 2.0


def test_bump_adds_characteristic_points():
    xyz = make_cloud(building=False)
    r = np.hypot(xyz[:, 0] - 33, xyz[:, 1] - 33)
    xyz[:, 2] += np.where(r < 4, 1.0 - r / 4, 0)   # kopczyk 1 m
    s = _run(xyz)
    near = np.hypot(s[:, 0] - 33, s[:, 1] - 33) < 4
    assert near.any() and s[near, 2].max() > terrain_z(33) + 0.7


def test_empty_ground():
    dtm = build_dtm(np.array([[0.0, 0.0, 0.0], [1, 1, 0]]), 0.25)
    out = make_spots(dtm, np.empty((0, 3)), Params())
    assert out.shape == (0, 3)
