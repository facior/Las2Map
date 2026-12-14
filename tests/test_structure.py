"""Ściany kontra zieleń: drzewa, słupy i pikiety przy zabudowie ulicznej."""
import numpy as np
import pytest
from lasmap.core.features import detect_features
from lasmap.core.ground import build_dtm
from lasmap.core.params import Params
from lasmap.core.structure import analyse, outdoor

P = Params()


def ground(x0=0, x1=40, y0=0, y1=30, n=60000, seed=1):
    r = np.random.default_rng(seed)
    return np.c_[r.uniform(x0, x1, n), r.uniform(y0, y1, n), r.normal(0, .005, n)]


def wall(y=20.0, n=60000, noise=0.01, seed=2, h=10.0):
    r = np.random.default_rng(seed)
    return np.c_[r.uniform(0, 40, n), y + r.normal(0, noise, n), r.uniform(0.2, h, n)]


def crown(c, R=3.0, z=6.0, n=15000, seed=3):
    r = np.random.default_rng(seed)
    v = r.normal(size=(n, 3))
    v *= (R * r.uniform(0, 1, n) ** (1 / 3) / np.linalg.norm(v, axis=1))[:, None]
    return v + (c[0], c[1], z)


def shaft(c, h, rad=0.08, n=4000, seed=4, lo=0.2):
    r = np.random.default_rng(seed)
    a = r.uniform(0, 2 * np.pi, n)
    return np.c_[c[0] + rad * np.cos(a), c[1] + rad * np.sin(a), r.uniform(lo, h, n)]


def run(*objs):
    g = ground()
    xyz = np.vstack([g, *objs])
    isg = np.r_[np.ones(len(g), bool), np.zeros(len(xyz) - len(g), bool)]
    dtm = build_dtm(g, 0.25)
    return detect_features(xyz, isg, dtm, [], P), xyz, isg, dtm


def test_wall_and_crown_are_told_apart():
    _, xyz, isg, dtm = run(wall(), crown((12, 10)))
    ng = xyz[~isg]
    st = analyse(ng, ng[:, 2], dtm)
    on_wall = np.c_[np.arange(2, 38, 1.0), np.full(36, 20.0)]
    assert (st.at(st.wall, on_wall) | st.at(st.wall, on_wall - (0, .3))).mean() > 0.9
    assert not st.at(st.veg, on_wall).any()
    assert st.at(st.veg, [(12, 10), (13, 11), (11, 9)]).all()


@pytest.mark.parametrize("noise", [0.01, 0.06])
def test_downpipe_on_facade_is_not_a_tree(noise):
    f, *_ = run(wall(noise=noise), shaft((15, 19.85), 10))
    assert len(f.trees) == 0 and len(f.poles) == 0


def test_tree_with_hidden_trunk_found_by_crown():
    f, *_ = run(crown((12, 10)))
    assert len(f.trees) == 1 and f.trees[0, 3] == 0
    assert np.hypot(*(f.trees[0, :2] - (12, 10))) < 1.0


def test_tree_with_trunk_is_not_doubled_by_crown():
    f, *_ = run(crown((12, 10)), shaft((12, 10), 3.5, rad=0.2))
    assert len(f.trees) == 1 and abs(f.trees[0, 3] - 0.2) < 0.08


def test_lamp_behind_parked_car_is_a_pole():
    r = np.random.default_rng(6)
    n = 20000                                     # pudło auta 4 x 1,8 x 1,5 m tuż przy słupie
    car = np.c_[r.uniform(10.15, 14.15, n), r.uniform(9, 10.8, n), r.uniform(0.3, 1.5, n)]
    arm = np.c_[r.uniform(10, 12, 1500), 10 + r.normal(0, .04, 1500), 8 + r.normal(0, .04, 1500)]
    f, *_ = run(car, shaft((10, 10), 8, n=6000), arm)
    assert len(f.trees) == 0 and len(f.poles) == 1
    assert np.hypot(*(f.poles[0, :2] - (10, 10))) < 0.2


def test_no_wall_lines_in_hedge():
    r = np.random.default_rng(7)
    n = 60000                                     # szpaler 20 x 2 m, wys. 5 m
    hedge = np.c_[r.uniform(5, 25, n), r.uniform(9, 11, n), r.uniform(0.2, 5, n)]
    f, *_ = run(hedge, wall())
    assert all(abs(y - 20) < 0.5 for ln in f.walls for _, y in ln.coords)
    assert sum(ln.length for ln in f.walls) > 30


def test_outdoor_rejects_floor_seen_through_windows():
    g = ground(y1=20)
    r = np.random.default_rng(8)
    floor = np.c_[r.uniform(18, 22, 800), r.uniform(23, 26, 800), np.full(800, 0.5)]
    ng = wall()
    dtm = build_dtm(np.vstack([g, floor]), 0.25)
    st = analyse(ng, ng[:, 2], dtm)
    spots = np.array([(10.0, 10.0), (30.0, 18.5), (20.0, 24.5)])
    assert outdoor(np.vstack([g, floor])[:, :2], spots, st).tolist() == [True, True, False]


def test_outdoor_keeps_everything_without_facades():
    g = ground()
    ng = crown((12, 10))
    st = analyse(ng, ng[:, 2], build_dtm(g, 0.25))
    assert outdoor(g[:, :2], g[:50, :2], st).all()
