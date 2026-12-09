import math
import numpy as np
import pytest
from lasmap.core.transform import (ControlPoint, fit_transform, load_control_points,
                                   IDENTITY)

ANG = math.radians(30)
TX, TY, DZ = 6_500_000.0, 5_500_000.0, 120.5   # E, N


def truth(x, y, z):
    e = TX + math.cos(ANG) * x - math.sin(ANG) * y
    n = TY + math.sin(ANG) * x + math.cos(ANG) * y
    return n, e, z + DZ


def cps(local):
    out = []
    for i, (x, y, z) in enumerate(local):
        X, Y, H = truth(x, y, z)
        out.append(ControlPoint(f"P{i}", x, y, z, X, Y, H))
    return out


LOCAL = [(0, 0, 0), (100, 5, 1), (40, 90, -1), (-30, 50, 2)]


def test_fit_recovers_known():
    t, res, m0 = fit_transform(cps(LOCAL))
    assert m0 < 1e-6
    out = t.apply(np.array([[10.0, 20.0, 3.0]]))
    assert np.allclose(out[0], truth(10, 20, 3), atol=1e-6)


def test_reports_outlier():
    pts = cps(LOCAL)
    pts[2].X += 0.2
    t, res, m0 = fit_transform(pts)
    worst = max(res, key=lambda r: r[1])
    assert worst[0] == "P2" and worst[1] > 0.05


def test_too_few_points():
    with pytest.raises(ValueError, match="3"):
        fit_transform(cps(LOCAL[:2]))


def test_identical_points():
    with pytest.raises(ValueError):
        fit_transform(cps([(1, 1, 0)] * 3))


def test_load_polish_decimal(tmp_path):
    p = tmp_path / "pkt.txt"
    p.write_text("# nr x y z X Y H\nA 1,5 2,5 0,1 5500000,12 6500000,34 100,5\n"
                 "B;3;4;0;5500001;6500001;101\n", encoding="utf-8")
    pts = load_control_points(str(p))
    assert len(pts) == 2
    assert pts[0].x_loc == 1.5 and pts[0].X == 5500000.12
    assert pts[1].name == "B" and pts[1].H == 101


def test_identity_swaps_axes():
    out = IDENTITY.apply(np.array([[6_500_000.0, 5_500_000.0, 10.0]]))
    assert np.allclose(out[0], [5_500_000.0, 6_500_000.0, 10.0])


def test_save_load_roundtrip(tmp_path):
    from lasmap.core.transform import save_control_points
    pts = cps(LOCAL)
    f = tmp_path / "punkty.txt"
    save_control_points(str(f), pts)
    back = load_control_points(str(f))
    assert [p.name for p in back] == [p.name for p in pts]
    for a, b in zip(pts, back):
        assert abs(a.X - b.X) < 1e-3 and abs(a.x_loc - b.x_loc) < 1e-3
