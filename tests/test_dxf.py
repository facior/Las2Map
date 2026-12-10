import numpy as np
import ezdxf
from shapely.geometry import Polygon
from lasmap.core.dxf_out import load_standard, write_dxf
from lasmap.core.dwg import dxf_to_dwg

SPOTS = np.array([[5_600_000.0, 6_400_000.0, 101.234],
                  [5_600_010.0, 6_400_005.0, 99.5]])
BLDG = [Polygon([(5_600_020, 6_400_020), (5_600_020, 6_400_030),
                 (5_600_030, 6_400_030), (5_600_030, 6_400_020)])]


def _write(tmp_path):
    p = tmp_path / "mapa ąę.dxf"
    std = load_standard()
    write_dxf(str(p), SPOTS, BLDG, std, 500)
    return p, std


def test_valid_and_layers(tmp_path):
    p, std = _write(tmp_path)
    doc = ezdxf.readfile(str(p))
    assert not doc.audit().has_errors
    for lay in (std["pikieta"]["layer"], std["pikieta"]["text_layer"], std["budynek"]["layer"]):
        assert lay in doc.layers


def test_spots_axes_and_text(tmp_path):
    p, std = _write(tmp_path)
    msp = ezdxf.readfile(str(p)).modelspace()
    ins = msp.query(f'INSERT[layer=="{std["pikieta"]["layer"]}"]')
    assert len(ins) == 2
    first = min(ins, key=lambda e: e.dxf.insert.y)
    assert first.dxf.insert.x == 6_400_000.0 and first.dxf.insert.y == 5_600_000.0
    assert abs(first.dxf.insert.z - 101.234) < 1e-9
    texts = sorted(t.dxf.text for t in msp.query(f'TEXT[layer=="{std["pikieta"]["text_layer"]}"]'))
    assert texts == ["101.23", "99.50"]


def test_building_polyline(tmp_path):
    p, std = _write(tmp_path)
    msp = ezdxf.readfile(str(p)).modelspace()
    pl = msp.query(f'LWPOLYLINE[layer=="{std["budynek"]["layer"]}"]')
    assert len(pl) == 1 and pl[0].closed
    xs = [v[0] for v in pl[0].get_points()]
    assert min(xs) == 6_400_020


def test_no_dwg_converter(tmp_path, monkeypatch):
    import lasmap.core.dwg as dwg
    monkeypatch.setattr(dwg, "find_libredwg", lambda: None)   # ani LibreDWG, ani ODA
    p, _ = _write(tmp_path)
    assert dxf_to_dwg(str(p), None) is None
    assert dwg.dwg_engine(None) is None
