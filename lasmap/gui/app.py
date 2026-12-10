"""Okno programu Las2Map (PySide6)."""
import json
import os
import sys
import threading
import traceback

import numpy as np
from scipy import ndimage
from PySide6.QtCore import QObject, QSettings, QThread, Qt, QUrl, Signal
from PySide6.QtGui import (QBrush, QColor, QDesktopServices, QIcon, QImage, QPainterPath, QPen, QPixmap,
                           QPolygonF, QPainter)
from PySide6.QtCore import QPointF, QRectF, QTimer
from PySide6.QtWidgets import (QApplication, QDoubleSpinBox, QFileDialog, QFormLayout,
                               QGraphicsEllipseItem, QGraphicsItem, QGraphicsScene,
                               QGraphicsView, QGroupBox, QHBoxLayout,
                               QLabel, QLineEdit, QMainWindow, QMessageBox,
                               QPlainTextEdit, QProgressBar, QPushButton, QSpinBox,
                               QSplitter, QTabWidget, QVBoxLayout, QWidget, QCheckBox,
                               QGridLayout, QScrollArea, QFrame)

from .. import __version__
from ..core.dwg import find_oda
from ..core.params import Params
from ..core.pipeline import run_pipeline
from ..core.reader import Cancelled
from ..core.export import FORMATS
from ..core.overview import build_overview, sample_points
from ..core.transform import load_control_points, save_control_points
from .control import ControlTable, PickView
from .updater import Updater
from ezdxf.addons.drawing import Frontend, RenderContext
from ezdxf.addons.drawing.config import BackgroundPolicy, Configuration
from ezdxf.addons.drawing.pyqt import PyQtBackend
from ezdxf.addons.drawing.qtviewer import CADGraphicsView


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
            r = run_pipeline(a["las"], a["out"], a["params"], a["control"] or None,
                             a["oda"] or None,
                             progress=lambda f, m: self.progress.emit(f, m),
                             cancel=self.cancel, formats=a["formats"])
            self.finished.emit(r)
        except Cancelled:
            self.failed.emit("Przerwano.")
        except Exception as e:  # pokazujemy użytkownikowi, szczegóły w raporcie
            self.failed.emit(f"{e}\n\n{traceback.format_exc()}")


LEGEND = {"budynek": "#ff4d4d", "ściana budynku": "#ff8a3d", "ogrodzenie": "#40c4ff",
          "krawężnik": "#e040fb", "skarpa": "#3ddc84", "drzewo": "#3ddc84",
          "słup": "#ffffff", "pikieta": "#ffd23f"}


class OverviewWorker(QObject):
    progress = Signal(float, str)
    finished = Signal(str, object)
    failed = Signal(str)

    def __init__(self, path: str):
        super().__init__()
        self.path = path
        self.cancel = threading.Event()

    def run(self):
        try:
            xyz = sample_points(self.path, progress=lambda f, m: self.progress.emit(f, m),
                                cancel=self.cancel)
            if len(xyz) == 0:
                raise ValueError("Plik nie zawiera punktów.")
            self.finished.emit(self.path, build_overview(xyz))
        except Cancelled:
            self.failed.emit("")
        except Exception as e:
            self.failed.emit(f"Podgląd chmury: {e}")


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
    def __init__(self, settings_app: str = "Las2Map"):
        super().__init__()
        self.setWindowTitle(f"Las2Map {__version__} — chmura punktów → szkic mapy zasadniczej")
        self.resize(1200, 780)
        self.settings = QSettings("Las2Map", settings_app)
        if settings_app == "Las2Map" and not self.settings.allKeys():
            # do wersji 0.6.0 program nazywał się LasMap — przenieś ustawienia
            old = QSettings("LasMap", "LasMap")
            for k in old.allKeys():
                self.settings.setValue(k, old.value(k))
        self.thread = None
        self.worker = None
        self.ov = None            # podgląd chmury (układ lokalny)
        self.ov_path = None
        self.ov_thread = None
        self.ov_worker = None

        d = Params()
        self.ed_las = QLineEdit()
        self.ed_out = QLineEdit()
        self.ed_oda = QLineEdit(find_oda() or "")
        self.ed_oda.setPlaceholderText("puste — DWG zapisze wbudowany LibreDWG")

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
        ff.addRow("Plik wynikowy:", _path_row(self.ed_out, self.pick_out))
        ff.addRow("ODA File Converter (opcjonalnie):", _path_row(self.ed_oda, self.pick_oda))

        self.ed_las.editingFinished.connect(self.load_overview)

        # punkty dostosowania: wskazywane na podglądzie, PL-2000 wpisywane
        self.table = ControlTable(d.tf_warn)
        self.table.setMinimumHeight(150)
        self.table.changed.connect(self.on_table_changed)
        self.btn_pick = QPushButton("Wskaż na podglądzie")
        self.btn_pick.setCheckable(True)
        self.btn_pick.toggled.connect(self.on_pick_toggled)
        b_del = QPushButton("Usuń")
        b_del.clicked.connect(self.table.remove_selected)
        b_load = QPushButton("Wczytaj…")
        b_load.clicked.connect(self.pick_ctrl)
        b_save = QPushButton("Zapisz…")
        b_save.clicked.connect(self.save_ctrl)
        self.lbl_tf = QLabel()
        self.lbl_tf.setWordWrap(True)
        ctrl = QGroupBox("Punkty dostosowania (PL-2000) — puste = bez transformacji")
        cv = QVBoxLayout(ctrl)
        cb = QHBoxLayout()
        for b in (self.btn_pick, b_del, b_load, b_save):
            cb.addWidget(b)
        cv.addLayout(cb)
        cv.addWidget(self.table)
        cv.addWidget(self.lbl_tf)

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

        # formaty zapisu: DXF zawsze, reszta do wyboru
        fmt_box = QGroupBox("Zapisz mapę jako")
        fg = QGridLayout(fmt_box)
        self.cb_fmt = {}
        for i, (key, (_, desc)) in enumerate(FORMATS.items()):
            cb = QCheckBox(desc)
            if key == "dxf":
                cb.setChecked(True)
                cb.setEnabled(False)     # z DXF powstają pozostałe
            self.cb_fmt[key] = cb
            fg.addWidget(cb, i // 2, i % 2)

        left_in = QWidget()
        lv = QVBoxLayout(left_in)
        lv.addWidget(files)
        lv.addWidget(fmt_box)
        lv.addWidget(ctrl)
        lv.addWidget(par)
        lv.addLayout(btns)
        lv.addWidget(self.bar)
        lv.addWidget(self.lbl)
        lv.addWidget(QLabel("Raport:"))
        self.report.setMinimumHeight(140)
        lv.addWidget(self.report, 1)
        left = QScrollArea()          # na mniejszych ekranach panel się przewija
        left.setWidget(left_in)
        left.setWidgetResizable(True)
        left.setFrameShape(QFrame.NoFrame)
        left.setMinimumWidth(500)

        self.cscene = QGraphicsScene()
        self.cview = PickView(self.cscene)
        self.cview.picked.connect(self.on_picked)
        self.scene = QGraphicsScene()
        self.view = PickView(self.scene)
        for v in (self.cview, self.view):
            v.setRenderHint(QPainter.Antialiasing)
            v.setBackgroundBrush(QColor("#20242a"))
        self.marks = []
        self.tabs = QTabWidget()
        self.tabs.addTab(self.cview, "Chmura (układ lokalny)")
        res = QWidget()
        rv = QVBoxLayout(res)
        rv.setContentsMargins(0, 0, 0, 0)
        rv.addWidget(self.view, 1)
        leg = QLabel("  ".join(
            f'<span style="color:{c}; font-size:14px">{"●" if k in ("drzewo", "słup", "pikieta") else "▬"}</span> {k}'
            for k, c in LEGEND.items()))
        leg.setContentsMargins(8, 4, 8, 6)
        rv.addWidget(leg)
        self.tabs.addTab(res, "Teren i obiekty")

        # zakładka „Mapa”: zapisany DXF narysowany tak, jak w programie CAD
        self.mview = CADGraphicsView(loading_overlay=False)
        self.mview.setBackgroundBrush(QColor("white"))
        mtab = QWidget()
        mv = QVBoxLayout(mtab)
        mv.setContentsMargins(0, 0, 0, 0)
        mv.addWidget(self.mview, 1)
        mb = QHBoxLayout()
        mb.setContentsMargins(8, 4, 8, 6)
        self.lbl_map = QLabel("Mapa pojawi się tu po kliknięciu „Generuj”. "
                              "Kółko myszy — przybliżenie, przeciąganie — przesuwanie.")
        self.btn_fit = QPushButton("Cała mapa")
        self.btn_fit.clicked.connect(self.mview.fit_to_scene)
        self.btn_files = QPushButton("Pokaż pliki")
        self.btn_files.setEnabled(False)
        self.btn_files.clicked.connect(self.reveal_files)
        self.lbl_map.setWordWrap(True)
        self.lbl_map.setMinimumWidth(100)
        mb.addWidget(self.lbl_map, 1)
        mb.addWidget(self.btn_fit)
        mb.addWidget(self.btn_files)
        mv.addLayout(mb)
        self.tabs.addTab(mtab, "Mapa")
        self.result_files = {}

        split = QSplitter()
        split.addWidget(left)
        split.addWidget(self.tabs)
        split.setSizes([560, 1040])
        self.setCentralWidget(split)
        self._load_settings()
        self.updater = Updater(self)

    def is_busy(self) -> bool:
        """Trwa generowanie mapy (aktualizacja musi poczekać)."""
        return self.btn_stop.isEnabled()
        self.on_table_changed()
        self.load_overview()

    # --- pomocnicze -------------------------------------------------------
    def _dspin(self, val, lo, hi, step, suffix):
        s = QDoubleSpinBox()
        s.setRange(lo, hi)
        s.setSingleStep(step)
        s.setDecimals(2)
        s.setValue(val)
        s.setSuffix(suffix)
        return s

    def params(self) -> Params:
        return Params(voxel=self.sp_voxel.value(), spot_grid=self.sp_grid.value(),
                      tin_tol=self.sp_tin.value(), bld_min_h=self.sp_bldh.value(),
                      scale=self.sp_scale.value())

    def _load_settings(self):
        s = self.settings
        for key, ed in (("las", self.ed_las), ("out", self.ed_out), ("oda", self.ed_oda)):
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
        chosen = (s.value("formaty") or "").split(",")
        for k, cb in self.cb_fmt.items():
            if k != "dxf":
                cb.setChecked(k in chosen)
        self._restore_table()

    def _all_tables(self) -> dict:
        try:
            return json.loads(self.settings.value("punkty") or "{}")
        except ValueError:
            return {}

    def _restore_table(self):
        """Punkty dostosowania pamiętane osobno dla każdego pliku chmury."""
        self.table.set_rows(self._all_tables().get(os.path.normcase(self.ed_las.text()), []))

    def _save_settings(self):
        s = self.settings
        s.setValue("las", self.ed_las.text()); s.setValue("out", self.ed_out.text())
        s.setValue("oda", self.ed_oda.text())
        s.setValue("voxel", self.sp_voxel.value()); s.setValue("grid", self.sp_grid.value())
        s.setValue("tin", self.sp_tin.value()); s.setValue("bldh", self.sp_bldh.value())
        s.setValue("scale", self.sp_scale.value())
        s.setValue("formaty", ",".join(k for k, cb in self.cb_fmt.items() if cb.isChecked()))
        if self.ed_las.text():
            t = self._all_tables()
            t[os.path.normcase(self.ed_las.text())] = self.table.rows()
            s.setValue("punkty", json.dumps(t))

    # --- wybór plików ------------------------------------------------------
    def pick_las(self):
        f, _ = QFileDialog.getOpenFileName(self, "Chmura punktów", self.ed_las.text(),
                                           "Chmury punktów (*.las *.laz)")
        if f:
            self._save_settings()          # punkty poprzedniego pliku
            self.ed_las.setText(f)
            self.ed_out.setText(os.path.splitext(f)[0] + "_mapa.dxf")
            self._restore_table()
            self.load_overview()

    def pick_out(self):
        f, _ = QFileDialog.getSaveFileName(self, "Plik wynikowy", self.ed_out.text(), "DXF (*.dxf)")
        if f:
            self.ed_out.setText(f if f.lower().endswith(".dxf") else f + ".dxf")

    def pick_ctrl(self):
        f, _ = QFileDialog.getOpenFileName(self, "Punkty dostosowania (nr x y z X Y H)",
                                           os.path.dirname(self.ed_las.text()),
                                           "Tekst (*.txt *.csv);;Wszystkie (*)")
        if f:
            try:
                self.table.set_points(load_control_points(f))
            except (OSError, ValueError) as e:
                QMessageBox.warning(self, "Las2Map", str(e))

    def save_ctrl(self):
        pts = self.table.complete()
        if not pts:
            QMessageBox.information(self, "Las2Map", "Brak pełnych punktów do zapisania.")
            return
        base = os.path.splitext(self.ed_las.text())[0] + "_punkty.txt"
        f, _ = QFileDialog.getSaveFileName(self, "Zapisz punkty dostosowania", base,
                                           "Tekst (*.txt)")
        if f:
            save_control_points(f, pts)

    def pick_oda(self):
        f, _ = QFileDialog.getOpenFileName(self, "ODAFileConverter.exe", self.ed_oda.text(),
                                           "Program (*.exe)")
        if f:
            self.ed_oda.setText(f)

    # --- przetwarzanie -----------------------------------------------------
    def start(self):
        las, out = self.ed_las.text().strip(), self.ed_out.text().strip()
        if not os.path.isfile(las):
            QMessageBox.warning(self, "Las2Map", "Wybierz istniejący plik chmury punktów.")
            return
        if not out:
            out = os.path.splitext(las)[0] + "_mapa.dxf"
            self.ed_out.setText(out)
        control = self.table.complete()
        if 0 < len(control) < 3:
            QMessageBox.warning(self, "Las2Map", "Do transformacji potrzeba co najmniej 3 pełnych "
                                "punktów dostosowania (albo żadnego — wtedy bez transformacji).")
            return
        self._save_settings()
        self.btn_pick.setChecked(False)
        if control:  # zapis użytych punktów obok wyniku — do operatu
            os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
            save_control_points(os.path.splitext(out)[0] + "_punkty.txt", control)
        formats = {k for k, cb in self.cb_fmt.items() if cb.isChecked()}
        args = dict(las=las, out=out, control=control, formats=formats,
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
            QMessageBox.critical(self, "Las2Map", msg.split("\n\n")[0])

    def on_done(self, r):
        self._finish()
        self.bar.setValue(1000)
        self.lbl.setText(f"Gotowe: {r.n_spots} pikiet, {r.n_buildings} budynków.")
        self.report.setPlainText(r.report)
        self.show_preview(r.preview)
        self.result_files = dict(r.files)
        self.btn_files.setEnabled(True)
        self.show_map(r.dxf)
        self.tabs.setCurrentIndex(2)

    def show_map(self, dxf_path: str):
        """Rysuje zapisany plik DXF (to samo, co zobaczy geodeta w CAD)."""
        import ezdxf
        try:
            doc = ezdxf.readfile(dxf_path)
        except (OSError, ezdxf.DXFError) as e:
            self.lbl_map.setText(f"Nie udało się wczytać mapy: {e}")
            return
        scene = QGraphicsScene()
        cfg = Configuration(background_policy=BackgroundPolicy.WHITE)
        Frontend(RenderContext(doc), PyQtBackend(scene), config=cfg).draw_layout(
            doc.modelspace(), finalize=True)
        scene.setBackgroundBrush(QColor("white"))
        self.mview.setScene(scene)
        self.mview.buffer_scene_rect()
        self.mview.fit_to_scene()
        names = ", ".join(os.path.basename(f) for f in self.result_files.values())
        self.lbl_map.setText(f"Zapisano: {names}")
        self.lbl_map.setToolTip(os.path.dirname(dxf_path))

    def reveal_files(self):
        """Otwiera Eksplorator z zaznaczonym plikiem mapy."""
        path = self.result_files.get("dxf")
        if not path or not os.path.exists(path):
            return
        if sys.platform == "win32":
            import subprocess
            subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(path)))

    # --- podgląd chmury i wskazywanie punktów ---------------------------------
    def load_overview(self):
        path = self.ed_las.text().strip()
        if not os.path.isfile(path) or path == self.ov_path:
            return
        if self.ov_worker:
            self.ov_worker.cancel.set()
        self.ov_path = path
        self.cscene.clear()
        self.marks = []
        self.ov = None
        self.lbl.setText("Wczytywanie podglądu chmury…")
        th = QThread(self)
        wk = OverviewWorker(path)
        wk.moveToThread(th)
        th.started.connect(wk.run)
        wk.progress.connect(self.on_progress)
        wk.finished.connect(self.on_overview)
        wk.failed.connect(self.on_overview_fail)
        wk.finished.connect(th.quit)
        wk.failed.connect(th.quit)
        self.ov_thread, self.ov_worker = th, wk
        th.start()

    def on_overview_fail(self, msg):
        if msg:
            self.lbl.setText(msg)
            self.ov_path = None

    def on_overview(self, path, ov):
        if path != self.ed_las.text().strip():
            return  # w międzyczasie wybrano inny plik
        self.set_overview(ov)
        self.bar.setValue(0)
        self.lbl.setText("Podgląd gotowy. „Wskaż na podglądzie” i klikaj punkty o znanych "
                         "współrzędnych (np. narożniki budynków).")

    def set_overview(self, ov):
        self.ov = ov
        self.cscene.clear()
        self.marks = []
        h, w, _ = ov.image.shape
        q = QImage(ov.image.data, w, h, 3 * w, QImage.Format_RGB888).copy()
        pm = self.cscene.addPixmap(QPixmap.fromImage(q))
        pm.setScale(ov.cell)
        pm.setPos(ov.x0, -(ov.y0 + h * ov.cell))
        pm.setTransformationMode(Qt.SmoothTransformation)
        self.draw_marks()
        self.cview.fitInView(self.cscene.itemsBoundingRect(), Qt.KeepAspectRatio)
        self.tabs.setCurrentWidget(self.cview)

    def draw_marks(self):
        for it in self.marks:
            self.cscene.removeItem(it)
        self.marks = []
        if self.ov is None:
            return
        pen = QPen(QColor("#ff3030"))
        pen.setCosmetic(True)
        pen.setWidth(2)
        s = max(0.4, self.ov.cell * 8)
        for _, name, x, y in self.table.local_points():
            self.marks.append(self.cscene.addLine(x - s, -y, x + s, -y, pen))
            self.marks.append(self.cscene.addLine(x, -y - s, x, -y + s, pen))
            t = self.cscene.addSimpleText(name)
            t.setBrush(QColor("#ff6060"))
            t.setFlag(t.GraphicsItemFlag.ItemIgnoresTransformations)
            t.setPos(x + s * 0.6, -y - s * 0.6)
            self.marks.append(t)

    def on_pick_toggled(self, on):
        if on and self.ov is None:
            self.lbl.setText("Najpierw wybierz plik chmury i poczekaj na podgląd.")
        if on:
            self.tabs.setCurrentWidget(self.cview)
        self.cview.set_pick_mode(on)

    def on_picked(self, x, y):
        if self.ov is None:
            return
        z = self.ov.pick(x, y)
        if z is None:
            self.lbl.setText("W tym miejscu nie ma punktów chmury.")
            return
        r = self.table.add_point(x, y, z)
        self.table.setCurrentCell(r, 4)
        self.table.editItem(self.table.item(r, 4))
        self.lbl.setText(f"Dodano punkt: x {x:.3f}, y {y:.3f}, z {z:.3f}. "
                         "Wpisz jego X, Y, H w PL-2000.")

    def on_table_changed(self):
        self.lbl_tf.setText(self.table.status)
        self.draw_marks()

    # --- podgląd -----------------------------------------------------------
    def show_preview(self, pv: dict):
        """Wschód w prawo, północ w górę. Dane: kolumny (X=północ, Y=wschód)."""
        self.scene.clear()
        dtm = pv.get("dtm")
        data_rect = None
        if dtm is not None:
            hs = hillshade(dtm.z, dtm.cell).astype(np.float32)     # [wsch, płn]
            # teren zgadywany (daleko od punktów gruntu) przyciemniony
            far = ndimage.distance_transform_edt(~dtm.hits) * dtm.cell > 1.0
            rgba = np.empty(hs.shape + (4,), np.uint8)
            rgba[..., 0] = rgba[..., 1] = rgba[..., 2] = (40 + 0.75 * hs).astype(np.uint8)
            rgba[..., 3] = np.where(far, 0, 255)
            img = np.ascontiguousarray(rgba.transpose(1, 0, 2)[::-1])  # wiersze: północ malejąco
            h, w = img.shape[:2]
            q = QImage(img.data, w, h, 4 * w, QImage.Format_RGBA8888).copy()
            pm = self.scene.addPixmap(QPixmap.fromImage(q))
            pm.setScale(dtm.cell)
            nx = dtm.z.shape[1]
            pm.setPos(dtm.y0, -(dtm.x0 + nx * dtm.cell))
            jy, jx = np.nonzero(~far)
            if len(jx):   # kadr na obszar z danymi (bez pojedynczych dalekich punktów)
                lx, hx = np.percentile(jx, [3, 97])
                ly, hy = np.percentile(jy, [3, 97])
                x0, x1 = dtm.x0 + lx * dtm.cell, dtm.x0 + (hx + 1) * dtm.cell
                y0, y1 = dtm.y0 + ly * dtm.cell, dtm.y0 + (hy + 1) * dtm.cell
                data_rect = QRectF(y0, -x1, y1 - y0, x1 - x0)
        pen_b = QPen(QColor("#ff4d4d"))
        pen_b.setCosmetic(True)
        pen_b.setWidth(2)
        for poly in pv.get("buildings", []):
            pts = [QPointF(y, -x) for x, y in np.asarray(poly.exterior.coords)]
            self.scene.addPolygon(QPolygonF(pts), pen_b, QBrush(QColor(255, 77, 77, 60)))
        f = pv.get("features")
        if f is not None:
            self._draw_features(f)
        spots = pv.get("spots")
        if spots is not None:
            for x, y, _ in spots:
                self._symbol(x, y, 6, QColor("#ffd23f"), filled=True)
        self.view.fitInView(data_rect or self.scene.itemsBoundingRect(), Qt.KeepAspectRatio)

    def _symbol(self, x, y, px, color, filled):
        """Znak o stałym rozmiarze na ekranie (w pikselach), niezależnie od powiększenia."""
        pen = QPen(color)
        pen.setWidth(2)
        it = QGraphicsEllipseItem(-px / 2, -px / 2, px, px)
        it.setPen(Qt.NoPen if filled else pen)
        if filled:
            it.setBrush(QBrush(color))
        it.setFlag(QGraphicsItem.ItemIgnoresTransformations)
        it.setPos(y, -x)
        self.scene.addItem(it)

    def _draw_features(self, f):
        def pen(color, w=2):
            p = QPen(QColor(color))
            p.setCosmetic(True)
            p.setWidth(w)
            return p

        def line(ln, pn):
            pts = [QPointF(y, -x) for x, y in np.asarray(ln.coords)[:, :2]]
            path = QPainterPath(pts[0])
            for q in pts[1:]:
                path.lineTo(q)
            self.scene.addPath(path, pn)
        for s in f.slopes:
            for ln in s["top"]:
                line(ln, pen(LEGEND["skarpa"], 2))
            for ln in s["bottom"]:
                line(ln, pen(LEGEND["skarpa"], 1))
            for ln in s["hachures"]:
                line(ln, pen(LEGEND["skarpa"], 1))
        for ln in f.kerbs:
            line(ln, pen(LEGEND["krawężnik"], 2))
        for ln in f.fences:
            line(ln, pen(LEGEND["ogrodzenie"], 2))
        for ln in f.walls:
            line(ln, pen(LEGEND["ściana budynku"], 2))
        for x, y, _, _r in f.trees:
            self._symbol(x, y, 11, QColor(LEGEND["drzewo"]), filled=False)
        for x, y, _ in f.poles:
            self._symbol(x, y, 7, QColor(LEGEND["słup"]), filled=True)

    def closeEvent(self, ev):
        self._save_settings()
        if self.ov_worker:
            self.ov_worker.cancel.set()
        if self.ov_thread and self.ov_thread.isRunning():
            self.ov_thread.quit()
            self.ov_thread.wait(3000)
        if self.worker:
            self.worker.cancel.set()
        if self.thread and self.thread.isRunning():
            self.thread.quit()
            self.thread.wait(3000)
        super().closeEvent(ev)


ICON = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "lasmap.png")


def log_path() -> str:
    d = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "Las2Map")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, "blad.log")


def _excepthook(kind, value, tb):
    """Nieobsłużony błąd: zapis do pliku i komunikat (w wersji exe nie ma konsoli)."""
    text = "".join(traceback.format_exception(kind, value, tb))
    try:
        with open(log_path(), "a", encoding="utf-8") as f:
            f.write(text + "\n")
    except OSError:
        pass
    if QApplication.instance() is not None:
        QMessageBox.critical(None, "Las2Map", f"Nieoczekiwany błąd:\n{value}\n\n"
                             f"Szczegóły zapisano w:\n{log_path()}")


def main():
    sys.excepthook = _excepthook
    app = QApplication(sys.argv)
    app.setApplicationName("Las2Map")
    if os.path.isfile(ICON):
        app.setWindowIcon(QIcon(ICON))
    w = MainWindow()
    w.show()
    if w.updater.auto_enabled():
        QTimer.singleShot(2000, lambda: w.updater.check(silent=True))
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
