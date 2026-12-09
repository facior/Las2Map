import math
import numpy as np
from lasmap.core.buildings import extract_buildings, regularize
from lasmap.core.ground import classify_ground, build_dtm
from lasmap.core.params import Params
from tests.conftest import make_cloud
from shapely.geometry import Polygon


def _run(xyz, p=Params()):
    g = classify_ground(xyz, p)
    dtm = build_dtm(xyz[g], p.dtm_cell)
    return extract_buildings(xyz, g, dtm, p)


def _angles(poly):
    c = np.asarray(poly.exterior.coords)[:-1]
    out = []
    for i in range(len(c)):
        a, b, d = c[i - 1], c[i], c[(i + 1) % len(c)]
        v1, v2 = a - b, d - b
        cosang = v1 @ v2 / np.linalg.norm(v1) / np.linalg.norm(v2)
        out.append(math.degrees(math.acos(np.clip(cosang, -1, 1))))
    return out


def test_one_rect_building(synth_xyz):
    b = _run(synth_xyz)
    assert len(b) == 1
    assert abs(b[0].area - 120) <= 6
    assert all(abs(a - 90) <= 1 for a in _angles(b[0]))
    assert len(b[0].exterior.coords) - 1 == 4


def test_no_building():
    assert _run(make_cloud(building=False)) == []


def test_small_object_rejected():
    b = _run(make_cloud(building=False, small_obj=True))
    assert b == []


def test_regularize_rotated_noisy():
    ang = math.radians(23)
    R = np.array([[math.cos(ang), -math.sin(ang)], [math.sin(ang), math.cos(ang)]])
    pts = np.array([[0, 0], [10, 0.1], [10.1, 8], [5, 8.05], [0.05, 7.9]]) @ R.T
    out = regularize(Polygon(pts), 10.0)
    assert len(out.exterior.coords) - 1 == 4
    assert all(abs(a - 90) <= 0.01 for a in _angles(out))


def test_rotated_building_no_staircase():
    xyz = make_cloud()
    c = np.array([30.0, 30.0])
    ang = math.radians(35)
    R = np.array([[math.cos(ang), -math.sin(ang)], [math.sin(ang), math.cos(ang)]])
    xy = (xyz[:, :2] - c) @ R.T + c
    keep = (xy >= 0).all(1) & (xy <= 60).all(1)
    xyz = np.c_[xy, xyz[:, 2]][keep]
    b = _run(xyz)
    assert len(b) == 1
    assert len(b[0].exterior.coords) - 1 == 4
    assert abs(b[0].area - 120) <= 8


def test_tree_rejected_building_kept():
    b = _run(make_cloud(tree=True))
    assert len(b) == 1
    assert b[0].centroid.distance(Polygon([(25, 24), (35, 24), (35, 36), (25, 36)]).centroid) < 1


def test_building_seen_from_one_side():
    # skaner widzi tylko dwie ściany (jedno stanowisko)
    b = _run(make_cloud(walls=(0, 3)))
    assert len(b) == 1


def test_irregular_bush_rejected():
    # zaokrąglona kępa krzewów 0-3 m (przechodzi filtr prostokątności i ścian)
    rng = np.random.default_rng(5)
    xyz = make_cloud(building=False)
    k = 40000
    a = rng.uniform(0, 2 * np.pi, k)
    r = rng.uniform(0, 1, k) ** 0.5 * (4.0 + 0.3 * np.sin(7 * a))
    bx, by = 30 + r * np.cos(a), 30 + r * np.sin(a)
    bush = np.c_[bx, by, 0.02 * bx + rng.uniform(0, 3, k)]
    assert _run(np.vstack([xyz, bush])) == []
