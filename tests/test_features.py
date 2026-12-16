import numpy as np
import pytest
from shapely.geometry import LineString, Point
from conftest import make_scene, FENCE, POLE, TREE, CAR, BUSH
from lasmap.core.ground import build_dtm
from lasmap.core.params import Params
from lasmap.core.features import detect_features, extract_segments


@pytest.fixture(scope="module")
def scene():
    xyz, g = make_scene()
    dtm = build_dtm(xyz[g], 0.25)
    return xyz, g, dtm, detect_features(xyz, g, dtm, [], Params())


def test_tree_and_pole(scene):
    *_, f = scene
    assert len(f.trees) == 1 and len(f.poles) == 1
    assert np.hypot(*(f.trees[0, :2] - TREE)) < 0.15
    assert abs(f.trees[0, 3] - 0.25) < 0.08
    assert np.hypot(*(f.poles[0, :2] - POLE)) < 0.15


def test_fence_with_corner_and_no_car_or_bush(scene):
    *_, f = scene
    ref = LineString(FENCE)
    total = sum(l.length for l in f.fences)
    assert total >= 30
    for l in f.fences:
        assert ref.buffer(0.25).contains(l)
    # narożnik domknięty
    assert any(Point(25, 10).distance(Point(c)) < 0.3 for l in f.fences for c in l.coords)
    for obj in (Point(CAR).buffer(5), Point(BUSH).buffer(1.5)):
        assert not any(l.intersects(obj) for l in f.fences)


def test_kerb(scene):
    *_, f = scene
    from shapely.geometry import box
    band = box(0, 39.85, 60, 40.15)
    assert sum(l.intersection(band).length for l in f.kerbs) >= 45
    # boki podniesionego obszaru (x=5, x=55) też są krawężnikami, w środku terenu nic
    assert not any(l.intersects(box(10, 0, 50, 39)) for l in f.kerbs)


def test_slope_edges_and_hachures(scene):
    *_, f = scene
    assert len(f.slopes) == 1
    s = f.slopes[0]
    top_y = np.concatenate([np.asarray(l.coords)[:, 1] for l in s["top"]])
    bot_y = np.concatenate([np.asarray(l.coords)[:, 1] for l in s["bottom"]])
    assert abs(np.median(top_y) - 54) < 0.6
    assert abs(np.median(bot_y) - 50) < 0.6
    assert len(s["hachures"]) > 20
    h = s["hachures"][0]
    assert h.coords[0][1] > h.coords[-1][1]    # kreska biegnie w dół skarpy


def test_extract_segments_straight_line():
    t = np.arange(0, 10, 0.1)
    xy = np.c_[t, 0.5 * t]
    segs = extract_segments(xy, 0.1, 0.1, 2.0, 0.5)
    assert len(segs) == 1
    a, b, _ = segs[0]
    assert abs(np.hypot(*(b - a)) - np.hypot(9.9, 4.95)) < 0.2


def test_dxf_layers_for_features(tmp_path, scene):
    import ezdxf
    from lasmap.core.dxf_out import load_standard, write_dxf
    *_, f = scene
    out = tmp_path / "f.dxf"
    write_dxf(str(out), np.empty((0, 3)), [], load_standard(), 500, f)
    doc = ezdxf.readfile(str(out))
    msp = doc.modelspace()
    n = lambda layer: len(msp.query(f'*[layer=="{layer}"]'))
    assert n("OTZL_drzewo") == 1 and n("SUPP_slup") == 1
    assert n("OTOO_ogrodzenie") >= 3 and n("OTKK_kraweznik") >= 1  # linia + kropki
    assert n("OTRK_skarpa") >= 2 and n("OTRK_skarpa_kreski") >= 4
    ins = msp.query('INSERT[layer=="OTZL_drzewo"]')[0]
    # DXF: x = wschód (c1), y = północ (c0)
    assert abs(ins.dxf.insert.x - f.trees[0, 1]) < 1e-6
    assert abs(ins.dxf.insert.y - f.trees[0, 0]) < 1e-6
    assert not doc.audit().has_errors
    # znaki wg rozporządzenia: grubości linii i kolor drzew
    assert doc.layers.get("OTOO_ogrodzenie").dxf.lineweight == 35
    assert doc.layers.get("OTKK_kraweznik").dxf.lineweight == 25
    assert doc.layers.get("OTZL_drzewo").rgb == (0, 128, 0)
    assert len(msp.query('*[layer=="RAMKA"]')) == 1 and len(msp.query('*[layer=="LEGENDA"]')) > 5


def test_old_standard_file_still_works(tmp_path):
    import json
    from lasmap.core.dxf_out import load_standard
    old = {"budynek": {"layer": "MOJE_BUD"}}
    p = tmp_path / "std.json"
    p.write_text(json.dumps(old), encoding="utf-8")
    std = load_standard(str(p))
    assert std["budynek"]["layer"] == "MOJE_BUD"
    assert std["budynek"]["line_mm"] == 0.5       # reszta z domyślnego
    assert std["drzewo"]["layer"] == "OTZL_drzewo"


def test_no_tree_from_building_next_to_post():
    """Słupek przy ścianie budynku: punkty budynku nie mogą udawać korony."""
    from shapely.geometry import box
    xyz, g = make_scene()
    rng = np.random.default_rng(3)
    # budynek 8 x 8 m, wys. 6 m, obok słupek 2,5 m (np. rura spustowa)
    k = 40000
    bx = np.r_[rng.uniform(30, 38, k // 2), np.full(k // 4, 30.0), np.full(k // 4, 38.0)]
    by = np.r_[np.full(k // 2, 30.0), rng.uniform(30, 38, k // 4), rng.uniform(30, 38, k // 4)]
    bld = np.c_[bx, by, rng.uniform(0, 6, k)]
    a = rng.uniform(0, 2 * np.pi, 1500)
    post = np.c_[29.2 + 0.05 * np.cos(a), 29.2 + 0.05 * np.sin(a), rng.uniform(0, 2.5, 1500)]
    xyz = np.vstack([xyz, bld, post])
    g = np.r_[g, np.zeros(len(bld) + len(post), bool)]
    dtm = build_dtm(xyz[g], 0.25)
    f = detect_features(xyz, g, dtm, [box(30, 30, 38, 38)], Params())
    assert not any(np.hypot(x - 29.2, y - 29.2) < 1 for x, y, *_ in f.trees)


def test_facade_is_wall_not_fence():
    """Elewacja 8 m widziana z jednej strony: nie ogrodzenie, tylko ściana budynku."""
    xyz, g = make_scene()
    rng = np.random.default_rng(4)
    k = 30000
    t = rng.uniform(0, 1, k)
    wall = np.c_[10 + 30 * t, 45.0 + rng.normal(0, 0.01, k),
                 0.15 + rng.uniform(0, 8, k)]   # y=45: teren podniesiony o krawężnik
    xyz = np.vstack([xyz, wall])
    g = np.r_[g, np.zeros(k, bool)]
    dtm = build_dtm(xyz[g], 0.25)
    f = detect_features(xyz, g, dtm, [], Params())
    from shapely.geometry import box
    band = box(9, 44.7, 41, 45.3)
    assert not any(l.intersects(band) for l in f.fences)
    assert sum(l.intersection(band).length for l in f.walls) > 25
    assert sum(l.length for l in f.fences) >= 30   # prawdziwe ogrodzenie zostaje


def test_no_slope_or_kerb_in_sparse_area():
    """Rzadkie punkty gruntu z dużymi różnicami wysokości: teren jest tam zgadywany."""
    rng = np.random.default_rng(5)
    n = 400   # ~0,1 pkt/m2 na 60 x 60 m
    x, y = rng.uniform(0, 60, n), rng.uniform(0, 60, n)
    xyz = np.c_[x, y, rng.uniform(0, 3, n)]
    g = np.ones(n, bool)
    dtm = build_dtm(xyz, 0.25)
    f = detect_features(xyz, g, dtm, [], Params())
    assert f.slopes == [] and f.kerbs == []


def _with(objs):
    xyz, g = make_scene()
    xyz = np.vstack([xyz, *objs])
    g = np.r_[g, np.zeros(len(xyz) - len(g), bool)]
    dtm = build_dtm(xyz[g], 0.25)
    return detect_features(xyz, g, dtm, [], Params())


def _post(x, y, top, n=2000, seed=4):
    rng = np.random.default_rng(seed)
    a = rng.uniform(0, 2 * np.pi, n)
    return np.c_[x + 0.04 * np.cos(a), y + 0.04 * np.sin(a), rng.uniform(0, top, n)]


def test_road_sign_is_not_pole():
    """Znaku drogowego nie ma na mapie zasadniczej: tablica przy niskim słupku."""
    rng = np.random.default_rng(5)
    k = 3000                                 # tablica 0,7 x 0,7 m, pionowa
    plate = np.c_[np.full(k, 15.05) + rng.normal(0, .01, k),
                  35 + rng.uniform(-.35, .35, k), rng.uniform(2.7, 3.4, k)]
    f = _with([_post(15.0, 35.0, 3.4), plate])
    assert not any(np.hypot(x - 15, y - 35) < 1 for x, y, _ in f.poles)
    assert f.signs == 1
    assert any(np.hypot(x - POLE[0], y - POLE[1]) < 0.15 for x, y, _ in f.poles)


def test_post_under_balcony_is_not_pole():
    """Trzon urwany pod płytą: rynna albo ościeże pod balkonem, nie słup ani drzewo."""
    rng = np.random.default_rng(6)
    k = 4000                                 # płyta balkonu 1,5 x 1,5 m na 5 m
    slab = np.c_[15 + rng.uniform(-.75, .75, k), 35 + rng.uniform(-.75, .75, k),
                 5 + rng.normal(0, .01, k)]      # spód płyty, widziany z dołu
    f = _with([_post(15.0, 35.0, 3.6), slab])
    for x, y, *_ in np.vstack([f.poles[:, :3], f.trees[:, :3]]):
        assert np.hypot(x - 15, y - 35) > 1
    assert f.signs == 0
