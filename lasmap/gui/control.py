"""Tabela punktów dostosowania i widok z wskazywaniem punktów myszą."""
import numpy as np
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QGraphicsView, QHeaderView, QTableWidget, QTableWidgetItem

from ..core.transform import ControlPoint, fit_transform

COLS = ["Nr", "x lok", "y lok", "z lok", "X 2000", "Y 2000", "H", "dXY", "dH"]
C_X = 4          # pierwsza kolumna do wpisania przez użytkownika
C_DXY, C_DH = 7, 8


def _num(s: str):
    s = s.strip().replace(",", ".").replace(" ", "")
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


class PickView(QGraphicsView):
    """Widok z góry. W trybie wskazywania lewy przycisk zgłasza współrzędne lokalne."""
    picked = Signal(float, float)

    def __init__(self, scene):
        super().__init__(scene)
        self.pick_mode = False
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setDragMode(QGraphicsView.ScrollHandDrag)

    def set_pick_mode(self, on: bool):
        self.pick_mode = on
        self.setDragMode(QGraphicsView.NoDrag if on else QGraphicsView.ScrollHandDrag)
        self.viewport().setCursor(Qt.CrossCursor if on else Qt.OpenHandCursor)

    def mousePressEvent(self, ev):
        if self.pick_mode and ev.button() == Qt.LeftButton:
            p = self.mapToScene(ev.position().toPoint())
            self.picked.emit(p.x(), -p.y())   # scena: y w dół, teren: północ w górę
            return
        super().mousePressEvent(ev)

    def wheelEvent(self, ev):
        f = 1.25 if ev.angleDelta().y() > 0 else 0.8
        self.scale(f, f)


class ControlTable(QTableWidget):
    """Punkty dostosowania: współrzędne lokalne (z podglądu) + PL-2000 (wpisane)."""
    changed = Signal()

    def __init__(self, warn: float = 0.05):
        super().__init__(0, len(COLS))
        self.warn = warn
        self.status = ""
        self.setHorizontalHeaderLabels(COLS)
        self.horizontalHeader().setMinimumSectionSize(40)
        self.setTextElideMode(Qt.ElideNone)
        self.verticalHeader().setVisible(False)
        self._busy = False
        self.itemChanged.connect(self._on_item)

    # --- dane --------------------------------------------------------------
    def _set_row(self, r, vals):
        self._busy = True
        for c, v in enumerate(vals):
            it = QTableWidgetItem(v)
            if c >= C_DXY:
                it.setFlags(it.flags() & ~Qt.ItemIsEditable)
            if c > 0:
                it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.setItem(r, c, it)
        self._busy = False

    def _next_name(self):
        names = {self.item(r, 0).text() for r in range(self.rowCount()) if self.item(r, 0)}
        i = 1
        while f"P{i}" in names:
            i += 1
        return f"P{i}"

    def add_point(self, x: float, y: float, z: float) -> int:
        r = self.rowCount()
        self.insertRow(r)
        self._set_row(r, [self._next_name(), f"{x:.3f}", f"{y:.3f}", f"{z:.3f}",
                          "", "", "", "", ""])
        self.refresh()
        return r

    def rows(self) -> list[list[str]]:
        return [[(self.item(r, c).text() if self.item(r, c) else "") for c in range(C_DXY)]
                for r in range(self.rowCount())]

    def set_rows(self, rows: list[list[str]]):
        self.setRowCount(0)
        for vals in rows:
            r = self.rowCount()
            self.insertRow(r)
            self._set_row(r, list(vals[:C_DXY]) + [""] * (len(COLS) - len(vals[:C_DXY])))
        self.refresh()

    def set_points(self, pts: list[ControlPoint]):
        self.set_rows([[p.name, f"{p.x_loc:.3f}", f"{p.y_loc:.3f}", f"{p.z_loc:.3f}",
                        f"{p.X:.3f}", f"{p.Y:.3f}", f"{p.H:.3f}"] for p in pts])

    def local_points(self):
        """[(wiersz, nazwa, x, y)] — do rysowania znaczników."""
        out = []
        for r, v in enumerate(self.rows()):
            x, y = _num(v[1]), _num(v[2])
            if x is not None and y is not None:
                out.append((r, v[0], x, y))
        return out

    def complete(self) -> list[ControlPoint]:
        out = []
        for v in self.rows():
            nums = [_num(s) for s in v[1:7]]
            if all(n is not None for n in nums):
                out.append(ControlPoint(v[0] or "?", *nums))
        return out

    def remove_selected(self):
        for r in sorted({i.row() for i in self.selectedIndexes()}, reverse=True):
            self.removeRow(r)
        self.refresh()

    # --- odchyłki ------------------------------------------------------------
    def _on_item(self, it):
        if not self._busy and it.column() < C_DXY:
            self.refresh()

    def refresh(self):
        pts = self.complete()
        res = {}
        self.status = ""
        if len(pts) >= 3:
            try:
                t, rr, m0 = fit_transform(pts)
                res = {name: (dxy, dh) for name, dxy, dh, _, _ in rr}
                worst = max(max(d, abs(h)) for d, h in res.values())
                self.status = (f"m0 = {m0:.3f} m, obrót {t.rotation_deg:.4f}°, "
                               f"ΔH {t.dz:+.3f} m")
                if worst > self.warn:
                    self.status += f" — odchyłka ponad {self.warn:.2f} m"
            except ValueError as e:
                self.status = str(e)
        else:
            self.status = f"Pełnych punktów: {len(pts)} (potrzeba min. 3)"
        self._busy = True
        for r, v in enumerate(self.rows()):
            d = res.get(v[0])
            for c, val in ((C_DXY, d[0] if d else None), (C_DH, d[1] if d else None)):
                it = self.item(r, c) or QTableWidgetItem()
                it.setText("" if val is None else f"{val:.3f}")
                it.setFlags(it.flags() & ~Qt.ItemIsEditable)
                it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                bad = val is not None and abs(val) > self.warn
                # czerwony tylko przy przekroczeniu; inaczej kolor motywu (jasny/ciemny)
                it.setData(Qt.ForegroundRole, QColor("#ff4040") if bad else None)
                self.setItem(r, c, it)
        self._busy = False
        self.resizeColumnsToContents()   # pełne współrzędne, bez „…”
        for c in range(self.columnCount()):   # styl Windows 11 ma większe marginesy komórek
            self.setColumnWidth(c, self.columnWidth(c) + 16)
        self.changed.emit()
