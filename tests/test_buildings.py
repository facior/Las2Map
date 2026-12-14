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


# --- zabudowa w gęstej chmurze ---------------------------------------------------
def _walls(corners, h, seed, skip=(), dens=400):
    """Pionowe ściany wzdłuż boków wielokąta (skip: boki niewidoczne dla skanera)."""
    r = np.random.default_rng(seed)
    out = []
    for i, (a, b) in enumerate(zip(corners, corners[1:] + corners[:1])):
        if i in skip:
            continue
        a, b = np.array(a, float), np.array(b, float)
        n = int(np.hypot(*(b - a)) * h * dens)
        t = r.uniform(0, 1, n)[:, None]
        out.append(np.c_[a + t * (b - a) + r.normal(0, .01, (n, 2)), r.uniform(0.2, h, n)])
    return np.vstack(out)


def _box(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def _roof(x0, y0, x1, y1, h, seed):
    r = np.random.default_rng(seed)
    n = int((x1 - x0) * (y1 - y0) * 400)
    return np.c_[r.uniform(x0, x1, n), r.uniform(y0, y1, n), h + r.normal(0, .01, n)]


def _dense(*objs, holes=()):
    r = np.random.default_rng(0)
    g = np.c_[r.uniform(0, 60, 200000), r.uniform(0, 40, 200000), r.normal(0, .005, 200000)]
    for q in holes:
        x0, y0, x1, y1 = q
        g = g[~((g[:, 0] > x0) & (g[:, 0] < x1) & (g[:, 1] > y0) & (g[:, 1] < y1))]
    xyz = np.vstack([g, *objs])
    isg = np.r_[np.ones(len(g), bool), np.zeros(len(xyz) - len(g), bool)]
    return extract_buildings(xyz, isg, build_dtm(g, 0.25), Params())


def _match(b, box):
    ref = Polygon(_box(*box))
    return max(q.intersection(ref).area / q.union(ref).area for q in b)


def test_houses_joined_by_garage_are_split():
    h1, ga, h2 = (10, 10, 20, 22), (20, 10, 28, 15), (28, 10, 38, 22)
    b = _dense(_walls(_box(*h1), 7, 1), _walls(_box(*h2), 7, 2), _walls(_box(*ga), 2.8, 3),
               _roof(*ga, 2.8, 4), holes=(h1, ga, h2))
    assert len(b) == 3
    assert all(_match(b, q) > 0.85 for q in (h1, ga, h2))


def test_house_touching_trees_keeps_its_outline():
    h = (10, 10, 20, 22)
    r = np.random.default_rng(5)
    n = 150000                                       # szpaler drzew tuż za domem
    trees = np.c_[r.uniform(5, 45, n), r.uniform(22.8, 27, n), r.uniform(0.5, 8, n)]
    b = _dense(_walls(_box(*h), 7, 1), trees, holes=(h,))
    assert len(b) == 1 and _match(b, h) > 0.85


def test_missing_back_wall_is_closed_straight():
    h = (10, 10, 20, 22)
    b = _dense(_walls(_box(*h), 7, 1, skip=(2,)), holes=(h,))
    assert len(b) == 1 and _match(b, h) > 0.85


def test_courtyard_open_to_street_is_not_a_building():
    # trzy skrzydła wokół podwórza z widocznym, ciągłym terenem
    wings = (10, 10, 17, 30), (17, 10, 27, 17), (27, 10, 34, 30)
    b = _dense(*[_walls(_box(*w), 7, i) for i, w in enumerate(wings)],
               *[_roof(*w, 7, 10 + i) for i, w in enumerate(wings)], holes=wings)
    yard = Polygon(_box(18, 18, 26, 29))
    assert b and all(q.intersection(yard).area < 0.1 * yard.area for q in b)


def test_facade_of_skewed_building_is_not_moved():
    c = [(10, 10), (22, 13), (20, 26), (8, 25)]      # brak kątów prostych
    b = _dense(_walls(c, 7, 1), holes=((11, 14, 20, 24),))
    assert len(b) == 1
    assert b[0].hausdorff_distance(Polygon(c)) < 0.8


def test_two_walls_only_stay_open():
    b = _dense(_walls(_box(10, 10, 30, 22), 7, 1, skip=(1, 2)), holes=((10, 10, 30, 22),))
    assert b == []
