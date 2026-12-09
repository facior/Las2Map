import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication
from lasmap.core.params import Params
from lasmap.core.pipeline import run_pipeline


def test_window_defaults_and_preview(tmp_path, synth_las):
    from lasmap.gui.app import MainWindow
    app = QApplication.instance() or QApplication([])
    w = MainWindow("LasMapTest")
    w.settings.clear()
    w2 = MainWindow("LasMapTest")
    p = w2.params()
    d = Params()
    assert (p.voxel, p.spot_grid, p.tin_tol, p.bld_min_h, p.scale) == \
           (d.voxel, d.spot_grid, d.tin_tol, d.bld_min_h, d.scale)
    r = run_pipeline(str(synth_las), str(tmp_path / "g.dxf"), Params())
    w2.show_preview(r.preview)
    assert len(w2.scene.items()) >= 1 + r.n_buildings + r.n_spots
