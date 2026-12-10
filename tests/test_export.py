import json
import numpy as np
import pytest
from shapely.geometry import box
from lasmap.core.export import pl2000_epsg, write_geojson, write_points_txt, render_map
from lasmap.core.dxf_out import load_standard, write_dxf
from lasmap.core.features import Features

SPOTS = np.array([[5_900_010.0, 6_500_020.0, 101.234], [5_900_030.0, 6_500_045.0, 99.5]])
BLD = [box(5_900_000, 6_500_000, 5_900_008, 6_500_012)]


def test_epsg_from_zone():
    assert pl2000_epsg(np.array([6_500_000.0])) == 2177
    assert pl2000_epsg(np.array([5_400_000.0, 5_400_100.0])) == 2176
    assert pl2000_epsg(np.array([12.0, 40.0])) is None


def test_points_txt(tmp_path):
    f = tmp_path / "p.txt"
    write_points_txt(str(f), SPOTS)
    lines = f.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "1 5900010.00 6500020.00 101.23"
    assert len(lines) == 2


def test_geojson_axes_and_crs(tmp_path):
    f = tmp_path / "m.geojson"
    fe = Features(trees=np.array([[5_900_020.0, 6_500_030.0, 100.0, 0.2]]))
    write_geojson(str(f), SPOTS, BLD, fe, load_standard())
    d = json.loads(f.read_text(encoding="utf-8"))
    assert d["crs"]["properties"]["name"].endswith("EPSG::2177")
    pts = [x for x in d["features"] if x["properties"]["obiekt"] == "pikieta"]
    # GeoJSON: x = wschód (Y), y = północ (X)
    assert pts[0]["geometry"]["coordinates"][:2] == [6_500_020.0, 5_900_010.0]
    assert pts[0]["properties"]["H"] == 101.23
    kinds = {x["properties"]["obiekt"] for x in d["features"]}
    assert kinds == {"pikieta", "budynek", "drzewo"}


@pytest.mark.parametrize("ext", ["pdf", "png"])
def test_render_map(tmp_path, ext):
    dxf = tmp_path / "m.dxf"
    write_dxf(str(dxf), SPOTS, BLD, load_standard(), 500)
    out = tmp_path / f"m.{ext}"
    render_map(str(dxf), str(out), 500, "test")
    data = out.read_bytes()
    assert data[:4] == (b"%PDF" if ext == "pdf" else b"\x89PNG")
    if ext == "pdf":
        # mała mapa -> najmniej A4 poziomo; ramka i objaśnienia mieszczą się na arkuszu
        import re
        mb = [float(v) for v in re.search(rb"/MediaBox \[([^\]]+)\]", data).group(1).split()]
        width_cm = (mb[2] - mb[0]) / 72 * 2.54
        assert 29.6 < width_cm < 50


def test_render_big_map_keeps_scale(tmp_path):
    """Mapa 400 m w skali 1:500 -> arkusz ok. 80 cm (+ marginesy)."""
    import re
    spots = np.array([[5_900_000.0, 6_500_000.0, 100.0], [5_900_100.0, 6_500_400.0, 101.0]])
    dxf = tmp_path / "b.dxf"
    write_dxf(str(dxf), spots, [], load_standard(), 500)
    out = tmp_path / "b.pdf"
    render_map(str(dxf), str(out), 500)
    mb = [float(v) for v in re.search(rb"/MediaBox \[([^\]]+)\]", out.read_bytes()).group(1).split()]
    width_cm = (mb[2] - mb[0]) / 72 * 2.54
    # 400 m danych = 80 cm + ramka zaokrąglona do 10 cm + objaśnienia z prawej
    assert 85 < width_cm < 130


def test_godlo_500():
    from lasmap.core.sheet import godlo_500, sheets_500
    # lewy górny róg arkusza 1:10 000 6.199.0 -> pierwsze arkusze w każdym podziale
    assert godlo_500(5_919_999.0, 6_332_001.0) == "6.199.0.01.1.1"
    # prawy dolny róg -> ostatnie
    assert godlo_500(5_915_001.0, 6_339_999.0) == "6.199.0.25.4.4"
    # arkusz 1:500 = 250 m (X) x 400 m (Y): sąsiad na wschód ma numer 2
    assert godlo_500(5_919_900.0, 6_332_500.0) == "6.199.0.01.1.2"
    assert godlo_500(10.0, 20.0) is None
    assert len(sheets_500(5_919_800, 6_332_100, 5_919_900, 6_332_700)) == 2


def test_dgn_roundtrip(tmp_path):
    """DGN V7: współrzędne PL-2000 wracają bez zmian, warstwy -> poziomy, teksty ASCII."""
    import pyogrio.raw as R
    from shapely import from_wkb
    from lasmap.core.dgn import dxf_to_dgn, DEFAULT_LEVELS
    dxf = tmp_path / "m.dxf"
    fe = Features(trees=np.array([[5_900_020.0, 6_500_030.0, 100.0, 0.2]]))
    write_dxf(str(dxf), SPOTS, BLD, load_standard(), 500, fe, storeys=[2])
    levels = dxf_to_dgn(str(dxf), str(tmp_path / "m.dgn"))
    assert levels[DEFAULT_LEVELS["OTRN_pikieta"]] == "OTRN_pikieta"
    meta, _, geom, fields = R.read(str(tmp_path / "m.dgn"))
    names = list(meta["fields"])
    lvl = fields[names.index("Level")]
    txt = fields[names.index("Text")]
    # opisy pikiet na poziomie 2, dokładnie w miejscu z DXF (x = Y, y = X)
    labels = {t: from_wkb(g) for t, g, l in zip(txt, geom, lvl) if l == 2}
    assert set(labels) == {"101.23", "99.50"}
    p = labels["101.23"]
    assert abs(p.x - (6_500_020.0 + 0.25)) < 0.01 and abs(p.y - (5_900_010.0 + 0.25)) < 0.01
    assert "?2" in set(txt[lvl == DEFAULT_LEVELS["OTBU_budynek_opis"]])
    # drzewo zielone (indeks 2), budynek waga 3 (0,5 mm)
    col = fields[names.index("ColorIndex")]
    wgt = fields[names.index("Weight")]
    assert set(col[lvl == DEFAULT_LEVELS["OTZL_drzewo"]]) == {2}
    assert set(wgt[lvl == DEFAULT_LEVELS["OTBU_budynek"]]) == {3}
    # polskie litery w opisach ramki zamienione na łacińskie
    assert any(t and t.startswith("Objasnienia") for t in txt)
    assert all(t is None or t.isascii() for t in txt)
