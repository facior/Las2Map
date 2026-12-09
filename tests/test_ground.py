import numpy as np
from lasmap.core.ground import classify_ground, build_dtm
from lasmap.core.params import Params
from tests.conftest import BLD, BLD_H, terrain_z


def _parts(xyz):
    x0, y0, x1, y1 = BLD
    roof = np.isclose(xyz[:, 2], terrain_z((x0 + x1) / 2) + BLD_H)
    terrain = np.abs(xyz[:, 2] - terrain_z(xyz[:, 0])) < 0.03
    inb = (xyz[:, 0] >= x0 - 0.01) & (xyz[:, 0] <= x1 + 0.01) & \
          (xyz[:, 1] >= y0 - 0.01) & (xyz[:, 1] <= y1 + 0.01)
    return terrain & ~inb, roof


def test_classify(synth_xyz):
    g = classify_ground(synth_xyz, Params())
    terrain, roof = _parts(synth_xyz)
    assert g[terrain].mean() >= 0.95
    assert g[roof].mean() <= 0.02


def test_dtm(synth_xyz):
    g = classify_ground(synth_xyz, Params())
    dtm = build_dtm(synth_xyz[g], 0.25)
    assert abs(dtm.sample(np.array([10.0]), np.array([10.0]))[0] - 0.2) < 0.05
    cx, cy = (BLD[0] + BLD[2]) / 2, (BLD[1] + BLD[3]) / 2
    i, j = dtm.index(np.array([cx]), np.array([cy]))
    assert not dtm.hits[j[0], i[0]]
    assert abs(dtm.sample(np.array([cx]), np.array([cy]))[0] - terrain_z(cx)) < 0.3
    assert np.isnan(dtm.sample(np.array([500.0]), np.array([500.0]))[0])
