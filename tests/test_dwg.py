import pytest

from lasmap.core.dwg import dwg_engine, dxf_to_dwg, find_libredwg

needs_libredwg = pytest.mark.skipif(find_libredwg() is None,
                                    reason="brak vendor/libredwg (python tools/get_libredwg.py)")


@needs_libredwg
def test_engine_choice(tmp_path):
    assert dwg_engine(None) == "LibreDWG"
    assert dwg_engine(str(tmp_path / "nie_ma_ODAFileConverter.exe")) == "LibreDWG"
    fake = tmp_path / "ODAFileConverter.exe"
    fake.write_bytes(b"")
    assert dwg_engine(str(fake)) == "ODA"


@needs_libredwg
def test_libredwg_writes_dwg_2018(tmp_path):
    import ezdxf
    doc = ezdxf.new("R2018")
    doc.layers.add("OTBU_budynek", color=7)
    msp = doc.modelspace()
    msp.add_lwpolyline([(0, 0), (10, 0), (10, 8), (0, 8)], close=True,
                       dxfattribs={"layer": "OTBU_budynek"})
    msp.add_text("Treść żółć – mapa", dxfattribs={"layer": "OTBU_budynek"})
    src = tmp_path / "mapa ąę.dxf"                  # spacja i polskie litery w nazwie
    doc.saveas(src)
    dwg = dxf_to_dwg(str(src), None)
    assert dwg == str(tmp_path / "mapa ąę.dwg")
    assert open(dwg, "rb").read(6) == b"AC1032"     # DWG 2018


def test_libredwg_path_outside_ansi_codepage(tmp_path):
    """Znaki spoza strony kodowej Windows (tu: grecka i japońska) w ścieżce."""
    from lasmap.core import dwg
    exe = dwg.find_libredwg()
    if not exe:
        import pytest
        pytest.skip("brak LibreDWG")
    import ezdxf
    d = tmp_path / "Ωμέγα 日本 ąę"
    d.mkdir()
    doc = ezdxf.new("R2018")
    doc.modelspace().add_line((0, 0), (10, 10))
    src = d / "mapa Ω.dxf"
    doc.saveas(src)
    out = dwg.dxf_to_dwg(str(src), None)
    assert out == str(d / "mapa Ω.dwg")
    assert open(out, "rb").read(4).startswith(b"AC10")
