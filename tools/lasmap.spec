# Budowa: python tools/build_exe.py   (wywołuje PyInstaller z tym plikiem)
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

ROOT = Path(SPECPATH).parent
ICON = str(ROOT / "lasmap" / "gui" / "assets" / "lasmap.ico")
datas = [
    (str(ROOT / "lasmap" / "standard_mapa_zasadnicza.json"), "lasmap"),
    (str(ROOT / "lasmap" / "gui" / "assets" / "lasmap.png"), "lasmap/gui/assets"),
    (str(ROOT / "CHANGELOG.md"), "."),        # menu Pomoc -> Lista zmian
    (str(ROOT / "LICENSE"), "."),             # menu Pomoc -> Licencja
]
binaries = (collect_dynamic_libs("lazrs") + collect_dynamic_libs("CSF")
            + collect_dynamic_libs("pyogrio"))
datas += collect_data_files("pyogrio", subdir="gdal_data")      # seed_2d.dgn itd. (zapis DGN)
datas += collect_data_files("certifi")      # cacert.pem (zapas dla HTTPS aktualizacji)
# zapis DWG: dxf2dwg z GNU LibreDWG (osobny program, GPL-3.0) — tools/get_libredwg.py
LIBREDWG = ROOT / "vendor" / "libredwg"
if not (LIBREDWG / "dxf2dwg.exe").is_file():
    raise SystemExit("Brak vendor/libredwg — uruchom: python tools/get_libredwg.py")
datas += [(str(f), "libredwg") for f in LIBREDWG.iterdir() if f.is_file()]
hidden = collect_submodules("pyogrio", filter=lambda n: ".tests" not in n) + collect_submodules("truststore") + ["certifi", "lazrs", "CSF", "_CSF", "scipy.spatial._ckdtree", "scipy.ndimage",
          "matplotlib.backends.backend_agg", "matplotlib.backends.backend_pdf"]
excludes = ["pytest", "tkinter", "IPython", "PyInstaller",
            "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtQuick",
            "PySide6.QtQml", "PySide6.Qt3DCore", "PySide6.QtMultimedia", "PySide6.QtCharts",
            "PySide6.QtDataVisualization", "PySide6.QtPdf", "PySide6.QtSql", "PySide6.QtTest"]


def analysis(script):
    return Analysis([str(ROOT / script)], pathex=[str(ROOT)], binaries=binaries, datas=datas,
                    hiddenimports=hidden, excludes=excludes, noarchive=False)


a_gui = analysis("run_gui.pyw")
a_cli = analysis("run_cli.py")

exe_gui = EXE(PYZ(a_gui.pure), a_gui.scripts, [], exclude_binaries=True, name="Las2Map",
              console=False, icon=ICON, upx=False)
exe_cli = EXE(PYZ(a_cli.pure), a_cli.scripts, [], exclude_binaries=True, name="las2map-cli",
              console=True, icon=ICON, upx=False)

coll = COLLECT(exe_gui, a_gui.binaries, a_gui.datas,
               exe_cli, a_cli.binaries, a_cli.datas,
               upx=False, name="Las2Map")
