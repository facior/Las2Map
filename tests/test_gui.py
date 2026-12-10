import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication
from lasmap.core.params import Params
from lasmap.core.pipeline import run_pipeline


def test_window_defaults_and_preview(tmp_path, synth_las):
    from lasmap.gui.app import MainWindow
    app = QApplication.instance() or QApplication([])
    w = MainWindow("Las2MapTest")
    w.settings.clear()
    w2 = MainWindow("Las2MapTest")
    p = w2.params()
    d = Params()
    assert (p.voxel, p.spot_grid, p.tin_tol, p.bld_min_h, p.scale) == \
           (d.voxel, d.spot_grid, d.tin_tol, d.bld_min_h, d.scale)
    r = run_pipeline(str(synth_las), str(tmp_path / "g.dxf"), Params())
    w2.show_preview(r.preview)
    assert len(w2.scene.items()) >= 1 + r.n_buildings + r.n_spots


def test_pick_control_points_and_run(tmp_path, synth_las, synth_xyz):
    """Wskazanie 3 punktów na podglądzie, wpisanie PL-2000, przebieg z transformacją."""
    import math
    from lasmap.gui.app import MainWindow
    from lasmap.core.overview import build_overview
    from lasmap.core.transform import load_control_points
    from conftest import BLD
    app = QApplication.instance() or QApplication([])
    w = MainWindow("Las2MapTest")
    w.settings.clear()
    w.ed_las.setText(str(synth_las))
    w.set_overview(build_overview(synth_xyz))
    w.btn_pick.setChecked(True)
    assert w.cview.pick_mode

    ang, tx, ty, dz = math.radians(20), 6_500_000.0, 5_900_000.0, 100.0
    corners = [(BLD[0], BLD[1]), (BLD[2], BLD[1]), (BLD[2], BLD[3])]
    for x, y in corners:
        w.cview.picked.emit(x - 0.05, y - 0.05)
    assert w.table.rowCount() == 3
    assert len(w.table.complete()) == 0
    assert "min. 3" in w.lbl_tf.text()
    assert len(w.marks) == 9      # krzyżyk (2 linie) + opis na punkt

    for r, (x, y) in enumerate(corners):
        x, y = x - 0.05, y - 0.05
        z = float(w.table.item(r, 3).text())
        E = tx + math.cos(ang) * x - math.sin(ang) * y
        N = ty + math.sin(ang) * x + math.cos(ang) * y
        for c, v in ((4, N), (5, E), (6, z + dz)):
            w.table.item(r, c).setText(f"{v:.3f}".replace(".", ","))  # przecinek dziesiętny
    assert len(w.table.complete()) == 3
    assert "m0" in w.lbl_tf.text()
    assert float(w.table.item(0, 7).text()) < 0.01

    # zapamiętane dla tego pliku
    w._save_settings()
    w2 = MainWindow("Las2MapTest")
    assert w2.table.rowCount() == 3

    out = tmp_path / "wynik.dxf"
    w.ed_out.setText(str(out))
    w.cb_fmt["txt"].setChecked(True)
    w.cb_fmt["geojson"].setChecked(True)
    import time
    w.start()
    t0 = time.time()
    while not w.btn_run.isEnabled() and time.time() - t0 < 120:
        app.processEvents()
        time.sleep(0.02)
    assert "Transformacja do PL-2000" in w.report.toPlainText()
    # wybrane formaty zapisane, mapa narysowana w zakładce „Mapa”
    assert (tmp_path / "wynik_pikiety.txt").exists() and (tmp_path / "wynik.geojson").exists()
    assert not (tmp_path / "wynik.pdf").exists()
    assert w.tabs.currentIndex() == 2
    assert len(w.mview.scene().items()) > 10
    assert w.btn_files.isEnabled()
    saved = load_control_points(str(tmp_path / "wynik_punkty.txt"))
    assert [p.name for p in saved] == ["P1", "P2", "P3"]
    w.settings.clear()
