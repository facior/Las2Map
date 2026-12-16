import ezdxf
import laspy
import numpy as np
import pytest
from scipy.spatial import cKDTree
from shapely.geometry import box

from lasmap.core.buildings import _refine_outline
from lasmap.core.dxf_out import load_standard, write_dxf
from lasmap.core.ground import build_dtm
from lasmap.core.overview import sample_points
from lasmap.core.params import Params
from lasmap.core.reader import read_thinned
from lasmap.core.spots import make_spots, _spot_height


@pytest.mark.parametrize("fmt", [3, 6])
def test_noise_and_withheld_excluded_in_map_and_preview(tmp_path, fmt):
    p = tmp_path / "noise.las"
    las = laspy.LasData(laspy.LasHeader(point_format=fmt, version="1.4"))
    las.x = np.tile([0, 1, 2, 3], 40)
    las.y = np.zeros(160)
    las.z = np.tile([10, -5, 15, 20], 40)
    las.classification = np.tile([2, 7, 18, 1], 40)
    las.withheld = np.tile([0, 0, 0, 1], 40)
    las.write(p)
    stats = {}
    xyz = read_thinned(p, 0.05, chunk=11, stats=stats)
    assert stats == {"total": 160, "skipped": 120}
    assert np.allclose(xyz, [[0, 0, 10]]) and len(xyz) == 1
    for target in (80, 500):
        sample = sample_points(p, target=target, run=8)
        assert len(sample) and np.allclose(sample, [0, 0, 10])


def test_fill_road_between_grid_rows_without_crossing_building():
    x, y = np.mgrid[0:60:.1, 3:7:.1]
    ground = np.c_[x.ravel(), y.ravel(), 100 + x.ravel() * 0.08]
    dtm = build_dtm(ground, 0.25)
    stats = {}
    spots = make_spots(dtm, ground, Params(), allowed=lambda xy: xy[:, 0] > 10, stats=stats)
    assert stats["added"] == len(spots) >= 5
    assert np.all(spots[:, 0] > 10)
    assert np.allclose(spots[:, 2], 100 + spots[:, 0] * 0.08)
    assert cKDTree(spots[:, :2]).query(spots[:, :2], k=2)[0][:, 1].min() >= 5


def test_spot_uses_local_slope_and_rejects_lone_measurement():
    rng = np.random.default_rng(42)
    xy = rng.uniform([-.05, -.15], [.4, .15], (100, 2))
    pts = np.c_[xy, 100 + .35 * xy[:, 0]]
    assert _spot_height(np.zeros(2), pts) == pytest.approx(100)
    assert _spot_height(np.zeros(2), pts[:1]) is None


def test_spot_does_not_mix_kerb_levels():
    x, y = np.mgrid[-.4:.4:.04, -.2:.2:.04]
    pts = np.c_[x.ravel(), y.ravel(), np.where(x.ravel() > 0, .15, 0)]
    assert _spot_height(np.array([.08, 0]), pts) == pytest.approx(.15)
    assert _spot_height(np.array([-.08, 0]), pts) == pytest.approx(0)


def test_wall_alignment_with_overhang_and_missing_back_wall():
    rng = np.random.default_rng(10)
    ref = box(0, 0, 12, 8)
    parts = []
    corners = np.array(ref.exterior.coords)
    for a, b in zip(corners, corners[1:]):
        if a[1] == b[1] == 8:
            continue
        xy = a + rng.uniform(size=(1000, 1)) * (b - a)
        parts.append(np.c_[xy + rng.normal(0, .01, xy.shape), rng.uniform(.5, 2.4, len(xy))])
    poly = box(-.25, -.25, 12.25, 8)
    refined = _refine_outline(poly, np.vstack(parts))
    assert refined.hausdorff_distance(ref) < .03
    assert _refine_outline(poly, np.empty((0, 3))).equals(poly)


def test_height_label_avoids_building_without_moving_spot(tmp_path):
    path = tmp_path / "labels.dxf"
    write_dxf(str(path), np.array([[10., 10., 123.]]), [box(10.1, 10.1, 20, 20)],
              load_standard(), 500)
    msp = ezdxf.readfile(path).modelspace()
    dot = msp.query('INSERT[layer=="OTRN_pikieta"]')[0].dxf.insert
    desc = msp.query('TEXT[layer=="OTRN_pikieta_opis"]')[0].dxf.insert
    assert tuple(dot) == (10, 10, 123)
    assert desc.y < 10 or desc.x < 10


def test_dtm_with_two_cells_does_not_interpolate_nan():
    grid = build_dtm(np.array([[0., 0., 3.], [1., 1., 5.]]), .25)
    assert grid.hits.sum() == 2 and np.isfinite(grid.z).all()
