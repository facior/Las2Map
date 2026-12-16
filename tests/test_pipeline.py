import ezdxf
from lasmap.core.params import Params
from lasmap.core.pipeline import run_pipeline
from lasmap.core.transform import ControlPoint
from lasmap.__main__ import main
from tests.conftest import write_las


def _ctrl():
    # przesunięcie o (6 500 000 E, 5 500 000 N), bez obrotu
    return [ControlPoint(n, x, y, 0, 5_500_000 + y, 6_500_000 + x, 100.0)
            for n, x, y in (("A", 0, 0), ("B", 60, 0), ("C", 0, 60))]


def test_end_to_end_polish_path(tmp_path, synth_xyz):
    d = tmp_path / "zlecenie ąść ŻÓŁW"
    d.mkdir()
    las = write_las(d / "chmura 1 - Cloud.las", synth_xyz)
    out = d / "wynik" / "mapa.dxf"
    r = run_pipeline(str(las), str(out), Params(), _ctrl())
    from lasmap.core.dwg import find_libredwg
    assert out.exists()
    # DWG domyślnie z wbudowanego LibreDWG (bez niego — brak DWG)
    assert (r.dwg is not None and (d / "wynik" / "mapa.dwg").exists()) == bool(find_libredwg())
    assert r.n_buildings == 1 and r.n_spots >= 30
    assert "m0" in r.report and (d / "wynik" / "mapa_raport.txt").exists()
    msp = ezdxf.readfile(str(out)).modelspace()
    ins = msp.query('INSERT[layer=="OTRN_pikieta"]')
    assert len(ins) >= 30
    assert all(6_500_000 <= e.dxf.insert.x <= 6_500_060 for e in ins)
    assert all(5_500_000 <= e.dxf.insert.y <= 5_500_060 for e in ins)
    assert all(99 < e.dxf.insert.z < 102 for e in ins)
    # opis budynku: ? + szacowana liczba kondygnacji
    labels = [t.dxf.text for t in msp.query('TEXT[layer=="OTBU_budynek_opis"]')]
    assert len(labels) == 1 and labels[0].startswith("?")
    # współrzędne PL-2000 -> godło arkusza w opisie pozaramkowym
    assert any("Godło" in t.dxf.text for t in msp.query('TEXT[layer=="RAMKA_opis"]'))


def test_local_warning_without_control(tmp_path, synth_las):
    r = run_pipeline(str(synth_las), str(tmp_path / "m.dxf"), Params())
    assert "układ lokalny" in r.report.lower() or "układzie lokalnym" in r.report


def test_cli(tmp_path, synth_las, capsys):
    main([str(synth_las), "-o", str(tmp_path / "c.dxf"), "--spot-grid", "20"])
    assert (tmp_path / "c.dxf").exists()
    assert "Pikiety" in capsys.readouterr().out


def test_no_spots_inside_building(tmp_path):
    import numpy as np
    from tests.conftest import make_cloud, BLD, terrain_z
    xyz = make_cloud()
    x0, y0, x1, y1 = BLD
    rng = np.random.default_rng(1)
    k = 3000  # podłoga zeskanowana od środka
    fx, fy = rng.uniform(x0 + 0.3, x1 - 0.3, k), rng.uniform(y0 + 0.3, y1 - 0.3, k)
    xyz = np.vstack([xyz, np.c_[fx, fy, terrain_z(30) + np.zeros(k)]])
    las = write_las(tmp_path / "f.las", xyz)
    r = run_pipeline(str(las), str(tmp_path / "f.dxf"), Params(spot_grid=2.5))
    s = r.preview["spots"]
    inside = (s[:, 1] > x0) & (s[:, 1] < x1) & (s[:, 0] > y0) & (s[:, 0] < y1)
    assert r.n_buildings == 1 and not inside.any()


def test_pipeline_formats(tmp_path, synth_las):
    from lasmap.core.params import Params
    from lasmap.core.pipeline import run_pipeline
    out = tmp_path / "f.dxf"
    r = run_pipeline(str(synth_las), str(out), Params(), formats={"pdf", "png", "geojson", "txt", "dgn"})
    assert set(r.files) == {"dxf", "pdf", "png", "geojson", "txt", "dgn"}
    for f in r.files.values():
        assert (tmp_path / f).exists() or __import__("os").path.exists(f)
    assert "DWG" not in r.report      # nie wybrano DWG -> nie ma o nim mowy


def test_pipeline_unknown_format(tmp_path, synth_las):
    import pytest
    from lasmap.core.params import Params
    from lasmap.core.pipeline import run_pipeline
    with pytest.raises(ValueError, match="Nieznany format"):
        run_pipeline(str(synth_las), str(tmp_path / "x.dxf"), Params(), formats={"shp"})


def test_cli_format(tmp_path, synth_las):
    from lasmap.__main__ import main
    out = tmp_path / "c.dxf"
    main([str(synth_las), "-o", str(out), "--format", "txt,geojson"])
    assert (tmp_path / "c_pikiety.txt").exists() and (tmp_path / "c.geojson").exists()


def test_pipeline_dwg_libredwg(tmp_path, synth_las):
    import pytest
    from lasmap.core.dwg import find_libredwg
    from lasmap.core.params import Params
    from lasmap.core.pipeline import run_pipeline
    if find_libredwg() is None:
        pytest.skip("brak vendor/libredwg")
    r = run_pipeline(str(synth_las), str(tmp_path / "m.dxf"), Params(), formats={"dwg"})
    assert open(r.files["dwg"], "rb").read(6) == b"AC1032"
    assert "(LibreDWG)" in r.report


def test_cli_report_on_console_without_polish_letters(tmp_path, synth_las, monkeypatch):
    """Angielski Windows + przekierowanie wyjścia = cp1252: raport nie może wywrócić CLI."""
    import io
    import sys
    raw = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(raw, encoding="cp1252"))
    main([str(synth_las), "-o", str(tmp_path / "mapa.dxf")])
    sys.stdout.flush()
    assert b"DXF" in raw.getvalue() and (tmp_path / "mapa.dxf").exists()


def test_indoor_scan_warning(tmp_path):
    """Skan z wnętrza: grunt to podłoga, obrys to wewnętrzna strona ścian."""
    import numpy as np
    from tests.conftest import make_cloud, BLD, terrain_z
    xyz = make_cloud()
    x0, y0, x1, y1 = BLD
    rng = np.random.default_rng(1)
    out = ~((xyz[:, 0] > x0 - 1) & (xyz[:, 0] < x1 + 1) & (xyz[:, 1] > y0 - 1) & (xyz[:, 1] < y1 + 1))
    xyz = xyz[~out | (xyz[:, 2] > terrain_z(xyz[:, 0]) + 0.2)]   # bez terenu na zewnątrz
    k = 20000
    xyz = np.vstack([xyz, np.c_[rng.uniform(x0 + .3, x1 - .3, k), rng.uniform(y0 + .3, y1 - .3, k),
                                terrain_z(30) + np.zeros(k)]])
    r = run_pipeline(str(write_las(tmp_path / "w.las", xyz)), str(tmp_path / "w.dxf"), Params())
    assert "skan z wnętrza" in r.report


def test_no_indoor_warning_outdoors(tmp_path, synth_las):
    r = run_pipeline(str(synth_las), str(tmp_path / "m.dxf"), Params())
    assert "skan z wnętrza" not in r.report
