"""Okno programu LasMap (PySide6)."""
import os
import sys
import threading
import traceback

import numpy as np
from PySide6.QtCore import QObject, QSettings, QThread, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QImage, QPen, QPixmap, QPolygonF, QPainter
from PySide6.QtCore import QPointF
from PySide6.QtWidgets import (QApplication, QDoubleSpinBox, QFileDialog, QFormLayout,
                               QGraphicsScene, QGraphicsView, QGroupBox, QHBoxLayout,
                               QLabel, QLineEdit, QMainWindow, QMessageBox,
                               QPlainTextEdit, QProgressBar, QPushButton, QSpinBox,
                               QSplitter, QVBoxLayout, QWidget)

from ..core.dwg import find_oda, ODA_URL
from ..core.params import Params
from ..core.pipeline import run_pipeline
from ..core.reader import Cancelled
from ..core.transform import load_control_points


class Worker(QObject):
    progress = Signal(float, str)
    finished = Signal(object)
    failed = Signal(str)

    def __init__(self, args: dict):
        super().__init__()
        self.args = args
        self.cancel = threading.Event()

    def run(self):
        try:
            a = self.args
            control = load_control_points(a["control"]) if a["control"] else None
            r = run_pipeline(a["las"], a["out"], a["params"], control, a["oda"] or None,
                             progress=lambda f, m: self.progress.emit(f, m),
                             cancel=self.cancel)
            self.finished.emit(r)
        except Cancelled:
            self.failed.emit("Przerwano.")
        except Exception as e:  # pokazujemy użytkownikowi, szczegóły w raporcie
            self.failed.emit(f"{e}\n\n{traceback.format_exc()}")


def _path_row(edit: QLineEdit, on_click) -> QWidget:
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    b = QPushButton("…")
    b.setFixedWidth(32)
    b.clicked.connect(on_click)
    h.addWidget(edit)
    h.addWidget(b)
    return w


def hillshade(z: np.ndarray, cell: float) -> np.ndarray:
    gy, gx = np.gradient(z, cell)
    slope = np.pi / 2 - np.arctan(np.hypot(gx, gy))
    aspect = np.arctan2(-gx, gy)
    az, alt = np.radians(315), np.radians(45)
    hs = np.sin(alt) * np.sin(slope) + np.cos(alt) * np.cos(slope) * np.cos(az - aspect)
    return np.clip(hs * 255, 0, 255).astype(np.uint8)


class MainWindow(QMainWindow):
    def __init__(self, settings_app: str = "LasMap"):
        super().__init__()
        self.setWindowTitle("LasMap — chmura punktów → szkic mapy zasadniczej")
        self.resize(1200, 780)
        self.settings = QSettings("LasMap", settings_app)
        self.thread = None
        self.worker = None

        d = Params()
        self.ed_las = QLineEdit()
        self.ed_out = QLineEdit()
        self.ed_ctrl = QLineEdit()
        self.ed_ctrl.setPlaceholderText("puste = chmura już w PL-2000 / bez transformacji")
        self.ed_oda = QLineEdit(find_oda() or "")
        self.ed_oda.setPlaceholderText("brak — zapis tylko do DXF")

        self.sp_voxel = self._dspin(d.voxel, 0.01, 1.0, 0.01, " m")
        self.sp_grid = self._dspin(d.spot_grid, 1, 100, 1, " m")
        self.sp_tin = self._dspin(d.tin_tol, 0.02, 1.0, 0.01, " m")
        self.sp_bldh = self._dspin(d.bld_min_h, 0.5, 20, 0.5, " m")
        self.sp_scale = QSpinBox()
        self.sp_scale.setRange(100, 5000)
        self.sp_scale.setSingleStep(100)
        self.sp_scale.setValue(d.scale)
        self.sp_scale.setPrefix("1:")

        files = QGroupBox("Pliki")
        ff = QFormLayout(files)
        ff.addRow("Chmura LAS/LAZ:", _path_row(self.ed_las, self.pick_las))
        ff.addRow("Wynik DXF:", _path_row(self.ed_out, self.pick_out))
        ff.addRow("Punkty dostosowania:", _path_row(self.ed_ctrl, self.pick_ctrl))
        ff.addRow("ODA File Converter:", _path_row(self.ed_oda, self.pick_oda))

        par = QGroupBox("Parametry")
        pf = QFormLayout(par)
        pf.addRow("Przerzedzenie (woksel):", self.sp_voxel)
        pf.addRow("Oczko siatki pikiet:", self.sp_grid)
        pf.addRow("Tolerancja pikiet charakt.:", self.sp_tin)
        pf.addRow("Min. wysokość budynku:", self.sp_bldh)
        pf.addRow("Skala rysunku:", self.sp_scale)

        self.btn_run = QPushButton("Generuj")
        self.btn_run.setDefault(True)
        self.btn_run.clicked.connect(self.start)
        self.btn_stop = QPushButton("Przerwij")
        self.btn_stop.setEnabled(False)
        self.btn_stop.clicked.connect(self.stop)
        btns = QHBoxLayout()
        btns.addWidget(self.btn_run)
        btns.addWidget(self.btn_stop)

        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.lbl = QLabel("Wybierz plik chmury punktów.")
        self.report = QPlainTextEdit()
        self.report.setReadOnly(True)

        left = QWidget()
        lv = QVBoxLayout(left)
        lv.addWidget(files)
        lv.addWidget(par)
        lv.addLayout(btns)
        lv.addWidget(self.bar)
        lv.addWidget(self.lbl)
        lv.addWidget(QLabel("Raport:"))
        lv.addWidget(self.report, 1)

        self.scene = QGraphicsScene()
        self.view = QGraphicsView(self.scene)
        self.view.setRenderHint(QPainter.Antialiasing)
        self.view.setDragMode(QGraphicsView.ScrollHandDrag)
        self.view.setBackgroundBrush(QColor("#20242a"))
        self.view.wheelEvent = self._wheel

        split = QSplitter()
        split.addWidget(left)
        split.addWidget(self.view)
        split.setSizes([430, 770])
        self.setCentralWidget(split)
        self._load_settings()

    # --- pomocnicze -------------------------------------------------------
    def _dspin(self, val, lo, hi, step, suffix):
        s = QDoubleSpinBox()
        s.setRange(lo, hi)
        s.setSingleStep(step)
        s.setDecimals(2)
        s.setValue(val)
        s.setSuffix(suffix)
        return s

    def _wheel(self, ev):
        f = 1.25 if ev.angleDelta().y() > 0 else 0.8
        self.view.scale(f, f)

    def params(self) -> Params:
        return Params(voxel=self.sp_voxel.value(), spot_grid=self.sp_grid.value(),
                      tin_tol=self.sp_tin.value(), bld_min_h=self.sp_bldh.value(),
                      scale=self.sp_scale.value())

    def _load_settings(self):
        s = self.settings
        for key, ed in (("las", self.ed_las), ("out", self.ed_out),
                        ("ctrl", self.ed_ctrl), ("oda", self.ed_oda)):
            v = s.value(key)
            if v:
                ed.setText(v)
        for key, sp in (("voxel", self.sp_voxel), ("grid", self.sp_grid),
                        ("tin", self.sp_tin), ("bldh", self.sp_bldh)):
            v = s.value(key)
            if v is not None:
                sp.setValue(float(v))
        v = s.value("scale")
        if v is not None:
            self.sp_scale.setValue(int(v))

    def _save_settings(self):
        s = self.settings
        s.setValue("las", self.ed_las.text()); s.setValue("out", self.ed_out.text())
        s.setValue("ctrl", self.ed_ctrl.text()); s.setValue("oda", self.ed_oda.text())
        s.setValue("voxel", self.sp_voxel.value()); s.setValue("grid", self.sp_grid.value())
        s.setValue("tin", self.sp_tin.value()); s.setValue("bldh", self.sp_bldh.value())
        s.setValue("scale", self.sp_scale.value())

    # --- wybór plików ------------------------------------------------------
    def pick_las(self):
        f, _ = QFileDialog.getOpenFileName(self, "Chmura punktów", self.ed_las.text(),
                                           "Chmury punktów (*.las *.laz)")
        if f:
            self.ed_las.setText(f)
            if not self.ed_out.text():
                self.ed_out.setText(os.path.splitext(f)[0] + "_mapa.dxf")

    def pick_out(self):
        f, _ = QFileDialog.getSaveFileName(self, "Plik wynikowy", self.ed_out.text(), "DXF (*.dxf)")
        if f:
            self.ed_out.setText(f if f.lower().endswith(".dxf") else f + ".dxf")

    def pick_ctrl(self):
        f, _ = QFileDialog.getOpenFileName(self, "Punkty dostosowania (nr x y z X Y H)",
                                           self.ed_ctrl.text(), "Tekst (*.txt *.csv);;Wszystkie (*)")
        if f:
            self.ed_ctrl.setText(f)

    def pick_oda(self):
        f, _ = QFileDialog.getOpenFileName(self, "ODAFileConverter.exe", self.ed_oda.text(),
                                           "Program (*.exe)")
        if f:
            self.ed_oda.setText(f)

    # --- przetwarzanie -----------------------------------------------------
    def start(self):
        las, out = self.ed_las.text().strip(), self.ed_out.text().strip()
        if not os.path.isfile(las):
            QMessageBox.warning(self, "LasMap", "Wybierz istniejący plik chmury punktów.")
            return
        if not out:
            out = os.path.splitext(las)[0] + "_mapa.dxf"
            self.ed_out.setText(out)
        self._save_settings()
        args = dict(las=las, out=out, control=self.ed_ctrl.text().strip(),
                    oda=self.ed_oda.text().strip(), params=self.params())
        self.report.clear()
        self.btn_run.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self.thread = QThread()
        self.worker = Worker(args)
        self.worker.moveToThread(self.thread)
        self.thread.started.connect(self.worker.run)
        self.worker.progress.connect(self.on_progress)
        self.worker.finished.connect(self.on_done)
        self.worker.failed.connect(self.on_fail)
        self.worker.finished.connect(self.thread.quit)
        self.worker.failed.connect(self.thread.quit)
        self.thread.start()

    def stop(self):
        if self.worker:
            self.worker.cancel.set()
            self.lbl.setText("Przerywanie…")

    def on_progress(self, f, msg):
        self.bar.setValue(int(f * 1000))
        self.lbl.setText(msg)

    def _finish(self):
        self.btn_run.setEnabled(True)
        self.btn_stop.setEnabled(False)

    def on_fail(self, msg):
        self._finish()
        self.lbl.setText("Błąd" if msg != "Przerwano." else msg)
        self.report.setPlainText(msg)
        if msg != "Przerwano.":
            QMessageBox.critical(self, "LasMap", msg.split("\n\n")[0])

    def on_done(self, r):
        self._finish()
        self.bar.setValue(1000)
        self.lbl.setText(f"Gotowe: {r.n_spots} pikiet, {r.n_buildings} budynków.")
        self.report.setPlainText(r.report)
        if not r.dwg and not self.ed_oda.text().strip():
            self.report.appendPlainText(f"\nAby zapisywać też DWG, zainstaluj ODA File Converter: {ODA_URL}")
        self.show_preview(r.preview)

    # --- podgląd -----------------------------------------------------------
    def show_preview(self, pv: dict):
        """Wschód w prawo, północ w górę. Dane: kolumny (X=północ, Y=wschód)."""
        self.scene.clear()
        dtm = pv.get("dtm")
        if dtm is not None:
            hs = hillshade(dtm.z, dtm.cell)          # [wsch, płn]
            img = np.ascontiguousarray(hs.T[::-1])    # wiersze: północ malejąco
            h, w = img.shape
            q = QImage(img.data, w, h, w, QImage.Format_Grayscale8).copy()
            pm = self.scene.addPixmap(QPixmap.fromImage(q))
            pm.setScale(dtm.cell)
            nx = dtm.z.shape[1]
            pm.setPos(dtm.y0, -(dtm.x0 + nx * dtm.cell))
        pen_b = QPen(QColor("#ff4d4d"))
        pen_b.setWidthF(0)
        pen_b.setCosmetic(True)
        pen_b.setWidth(2)
        for poly in pv.get("buildings", []):
            pts = [QPointF(y, -x) for x, y in np.asarray(poly.exterior.coords)]
            self.scene.addPolygon(QPolygonF(pts), pen_b, QBrush(QColor(255, 77, 77, 50)))
        spots = pv.get("spots")
        if spots is not None and len(spots):
            r = max(0.3, dtm.cell * 2) if dtm is not None else 0.5
            br = QBrush(QColor("#ffd23f"))
            for x, y, _ in spots:
                self.scene.addEllipse(y - r, -x - r, 2 * r, 2 * r, Qt.NoPen, br)
        self.view.fitInView(self.scene.itemsBoundingRect(), Qt.KeepAspectRatio)

    def closeEvent(self, ev):
        self._save_settings()
        if self.worker:
            self.worker.cancel.set()
        if self.thread and self.thread.isRunning():
            self.thread.quit()
            self.thread.wait(3000)
        super().closeEvent(ev)


def main():
    app = QApplication(sys.argv)
    w = MainWindow()
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
