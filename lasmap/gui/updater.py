"""Menu „Pomoc”: aktualizacje z GitHuba, lista zmian, licencja."""
import os
import sys
import tempfile
import threading
from pathlib import Path

from PySide6.QtCore import QObject, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QDesktopServices
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QApplication, QDialog, QDialogButtonBox, QHBoxLayout, QLabel,
                               QMessageBox, QProgressBar, QPushButton, QTextBrowser, QVBoxLayout)

from .. import AUTHOR, AUTHOR_GITHUB, COPYRIGHT, REPO, __version__
from .. import update as up

K_AUTO = "aktualizacje/przy_starcie"
K_SKIP = "aktualizacje/pomin_wersje"


def doc_path(name: str) -> Path | None:
    """CHANGELOG.md / LICENSE — w paczce exe albo w katalogu repozytorium."""
    cands = []
    if getattr(sys, "frozen", False):
        cands += [Path(getattr(sys, "_MEIPASS", "")) / name, Path(sys.executable).parent / name]
    cands.append(Path(__file__).resolve().parents[2] / name)
    return next((p for p in cands if p.is_file()), None)


class _Check(QObject):
    done = Signal(object)          # Release albo None

    def run(self):
        self.done.emit(up.latest_release())


class _Download(QObject):
    progress = Signal(float)
    finished = Signal(str)
    failed = Signal(str)

    def __init__(self, url, sha_url, name):
        super().__init__()
        self.url, self.sha_url, self.name = url, sha_url, name
        self.stop = threading.Event()

    def run(self):
        try:
            work = tempfile.mkdtemp(prefix="lasmap_dl_")
            z = up.download(self.url, os.path.join(work, self.name),
                            progress=self.progress.emit, cancel=self.stop.is_set)
            if self.sha_url:
                sha = z + ".sha256"
                up.download(self.sha_url, sha)
                with open(sha, encoding="ascii", errors="ignore") as f:
                    up.verify(z, f.read())
            self.finished.emit(z)
        except Exception as e:  # noqa: BLE001 — pokazujemy użytkownikowi
            self.failed.emit(str(e))


class UpdateDialog(QDialog):
    def __init__(self, parent, rel):
        super().__init__(parent)
        self.rel = rel
        self.setWindowTitle("Dostępna aktualizacja")
        self.resize(620, 520)
        v = QVBoxLayout(self)
        v.addWidget(QLabel(f"<b>Nowa wersja Las2Map {rel.version}</b> "
                           f"(masz {__version__}). Co się zmieniło:"))
        notes = QTextBrowser()
        notes.setOpenExternalLinks(True)
        notes.setMarkdown(rel.notes or "_Brak opisu zmian._")
        v.addWidget(notes, 1)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.hide()
        v.addWidget(self.bar)
        self.info = QLabel("")
        self.info.setWordWrap(True)
        v.addWidget(self.info)
        bb = QDialogButtonBox()
        self.btn_go = bb.addButton("Aktualizuj teraz", QDialogButtonBox.AcceptRole)
        self.btn_later = bb.addButton("Później", QDialogButtonBox.RejectRole)
        self.btn_skip = bb.addButton("Pomiń tę wersję", QDialogButtonBox.DestructiveRole)
        v.addWidget(bb)
        self.skipped = False
        self.btn_go.clicked.connect(self.go)
        self.btn_later.clicked.connect(self.reject)
        self.btn_skip.clicked.connect(self._skip)
        self.thread = self.worker = None
        target = up.app_dir()
        self.plan = up.plan(rel, target)
        if self.plan is None:
            # z kodu źródłowego / brak paczki / folder tylko do odczytu: tylko strona
            self.btn_go.setText("Otwórz stronę pobierania")
            why = ("Program uruchomiony z kodu źródłowego." if target is None else
                   "Brak prawa zapisu w folderze programu — pobierz nową wersję ręcznie."
                   if not up.writable(target) else
                   "Wydanie nie ma paczki do automatycznej aktualizacji.")
            self.info.setText(why)
            self.manual = True
        else:
            self.manual = False
            self.info.setText("Program pobierze nową wersję, zamknie się, zainstaluje ją "
                              "i uruchomi ponownie. Własny plik standardu zostaje bez zmian.")

    def _skip(self):
        self.skipped = True
        self.reject()

    def go(self):
        if self.manual:
            QDesktopServices.openUrl(QUrl(self.rel.page))
            self.accept()
            return
        busy = getattr(self.parent(), "is_busy", lambda: False)()
        if busy:
            QMessageBox.information(self, "Las2Map", "Poczekaj, aż skończy się generowanie mapy.")
            return
        self.btn_go.setEnabled(False)
        self.btn_skip.setEnabled(False)
        self.bar.show()
        self.info.setText("Pobieranie…")
        self.thread = QThread()
        kind, url, sha_url = self.plan
        self.worker = _Download(url, sha_url, "Las2Map-setup.exe" if kind == "setup"
                                else "Las2Map.zip")
        self.worker.moveToThread(self.thread)
        self.thread.started.connect(self.worker.run)
        self.worker.progress.connect(lambda f: self.bar.setValue(int(f * 1000)))
        self.worker.finished.connect(self._install)
        self.worker.failed.connect(self._fail)
        self.worker.finished.connect(self.thread.quit)
        self.worker.failed.connect(self.thread.quit)
        self.thread.start()

    def _fail(self, msg):
        self.bar.hide()
        self.btn_go.setEnabled(True)
        self.btn_skip.setEnabled(True)
        self.info.setText(f"Nie udało się pobrać aktualizacji: {msg}")

    def _install(self, zip_path):
        try:
            if self.plan[0] == "setup":
                up.start_setup(zip_path, up.app_dir())
            else:
                up.start_install(zip_path, up.app_dir())
        except Exception as e:  # noqa: BLE001
            self._fail(str(e))
            return
        self.info.setText("Instalowanie — program uruchomi się ponownie…")
        QApplication.processEvents()
        QTimer.singleShot(300, QApplication.quit)

    def reject(self):
        if self.worker is not None:
            self.worker.stop.set()
        super().reject()


class Updater(QObject):
    """Podpina menu „Pomoc” do okna i obsługuje sprawdzanie aktualizacji."""

    def __init__(self, window):
        super().__init__(window)
        self.w = window
        self.s = window.settings
        self._thread = self._check = None
        m = window.menuBar().addMenu("Pomoc")
        about = QAction("O programie Las2Map…", window)
        about.triggered.connect(self.about)
        m.addAction(about)
        m.addSeparator()
        a = QAction("Sprawdź aktualizacje…", window)
        a.triggered.connect(lambda: self.check(silent=False))
        m.addAction(a)
        self.act_auto = QAction("Sprawdzaj aktualizacje przy starcie", window, checkable=True)
        self.act_auto.setChecked(self.auto_enabled())
        self.act_auto.toggled.connect(lambda on: self.s.setValue(K_AUTO, bool(on)))
        m.addAction(self.act_auto)
        m.addSeparator()
        for title, name in (("Lista zmian", "CHANGELOG.md"), ("Licencja", "LICENSE")):
            act = QAction(title, window)
            act.triggered.connect(lambda _=False, t=title, n=name: self.show_doc(t, n))
            m.addAction(act)

    def auto_enabled(self) -> bool:
        v = self.s.value(K_AUTO, True)
        return v in (True, "true", "1", 1)

    def check(self, silent: bool = True):
        if not up.configured():
            if not silent:
                QMessageBox.information(self.w, "Las2Map", "Adres repozytorium nie jest ustawiony.")
            return
        if self._thread is not None:
            return
        self._silent = silent
        self._thread = QThread()
        self._check = _Check()
        self._check.moveToThread(self._thread)
        self._thread.started.connect(self._check.run)
        self._check.done.connect(self._on_result)
        self._check.done.connect(self._thread.quit)
        self._thread.finished.connect(self._clear)
        self._thread.start()

    def _clear(self):
        self._thread = self._check = None

    def _on_result(self, rel):
        silent = self._silent
        if rel is None:
            if not silent:
                QMessageBox.warning(
                    self.w, "Las2Map",
                    "Nie udało się sprawdzić aktualizacji.\n\n"
                    f"Przyczyna: {up.last_error or 'nieznana'}\n\n"
                    "Nową wersję możesz też pobrać ręcznie ze strony:\n"
                    f"https://github.com/{REPO}/releases/latest")
            return
        if not up.is_newer(rel.version):
            if not silent:
                QMessageBox.information(self.w, "Las2Map",
                                        f"Masz najnowszą wersję ({__version__}).")
            return
        if silent and self.s.value(K_SKIP, "") == rel.version:
            return
        dlg = UpdateDialog(self.w, rel)
        dlg.exec()
        if dlg.skipped:
            self.s.setValue(K_SKIP, rel.version)

    def show_doc(self, title, name):
        p = doc_path(name)
        dlg = QDialog(self.w)
        dlg.setWindowTitle(title)
        dlg.resize(680, 560)
        v = QVBoxLayout(dlg)
        tb = QTextBrowser()
        text = p.read_text(encoding="utf-8") if p else f"Nie znaleziono pliku {name}."
        if name.endswith(".md"):
            tb.setMarkdown(text)
        else:
            tb.setPlainText(text)
        v.addWidget(tb)
        btn = QPushButton("Zamknij")
        btn.clicked.connect(dlg.accept)
        v.addWidget(btn)
        dlg.exec()

    def about(self):
        AboutDialog(self.w, self).exec()


LIBS = [("Qt for Python (PySide6)", "LGPL-3.0"), ("GDAL / pyogrio", "MIT"),
        ("ezdxf", "MIT"), ("GNU LibreDWG — zapis DWG (osobny program)", "GPL-3.0"), ("laspy, lazrs", "BSD / MIT"), ("NumPy, SciPy", "BSD"),
        ("Shapely", "BSD"), ("Matplotlib", "PSF / BSD"), ("CSF (cloth simulation)", "Apache-2.0")]


class AboutDialog(QDialog):
    """O programie: wersja, autor, licencja, repozytorium."""

    def __init__(self, parent, updater: "Updater"):
        super().__init__(parent)
        self.setWindowTitle("O programie Las2Map")
        self.resize(560, 520)
        v = QVBoxLayout(self)
        head = QHBoxLayout()
        icon = Path(__file__).resolve().parent / "assets" / "lasmap.png"
        if icon.is_file():
            pic = QLabel()
            pic.setPixmap(QPixmap(str(icon)).scaled(84, 84))
            head.addWidget(pic)
        repo = f"https://github.com/{REPO}"
        title = QLabel(
            f"<h2 style='margin:0'>Las2Map {__version__}</h2>"
            "Chmura punktów (.las) → szkic mapy zasadniczej<br>"
            "DXF, DWG, DGN, PDF, PNG, GeoJSON, TXT")
        head.addWidget(title, 1)
        v.addLayout(head)
        info = QLabel(
            f"<p><b>Autor:</b> {AUTHOR} "
            f"(<a href='https://github.com/{AUTHOR_GITHUB}'>github.com/{AUTHOR_GITHUB}</a>)</p>"
            f"<p><b>Strona programu:</b> <a href='{repo}'>{repo}</a></p>"
            f"<p><b>Licencja:</b> {COPYRIGHT}<br>"
            "Wolno instalować i używać wydanych wersji, także zawodowo. Bez pisemnej zgody "
            "autora nie wolno kopiować, rozpowszechniać, zmieniać ani sprzedawać programu "
            "ani jego kodu. Program tworzy szkic wymagający weryfikacji przez uprawnionego "
            "geodetę i jest dostarczany „tak jak jest”, bez gwarancji.</p>")
        info.setWordWrap(True)
        info.setOpenExternalLinks(True)
        v.addWidget(info)
        v.addWidget(QLabel("<b>Użyte biblioteki</b> (na własnych licencjach):"))
        libs = QTextBrowser()
        libs.setHtml("<br>".join(f"{n} — {lic}" for n, lic in LIBS))
        libs.setMaximumHeight(140)
        v.addWidget(libs)
        bb = QDialogButtonBox()
        b_lic = bb.addButton("Pełna licencja", QDialogButtonBox.ActionRole)
        b_log = bb.addButton("Lista zmian", QDialogButtonBox.ActionRole)
        b_ok = bb.addButton("Zamknij", QDialogButtonBox.AcceptRole)
        b_lic.clicked.connect(lambda: updater.show_doc("Licencja", "LICENSE"))
        b_log.clicked.connect(lambda: updater.show_doc("Lista zmian", "CHANGELOG.md"))
        b_ok.clicked.connect(self.accept)
        v.addWidget(bb)
