"""Buduje dist/LasMap/ (LasMap.exe + lasmap-cli.exe) i dist/LasMap-<wersja>.zip."""
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from lasmap import __version__  # noqa: E402


def main():
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
                    "--distpath", str(ROOT / "dist"), "--workpath", str(ROOT / "build"),
                    str(ROOT / "tools" / "lasmap.spec")], check=True)
    out = ROOT / "dist" / "LasMap"
    shutil.copy2(ROOT / "lasmap" / "standard_mapa_zasadnicza.json", out)
    shutil.copy2(ROOT / "README.md", out / "README.md")
    (out / "CZYTAJ.txt").write_text(
        f"LasMap {__version__}\n\n"
        "Uruchomienie: dwuklik LasMap.exe (nie trzeba instalować Pythona).\n"
        "Wiersz poleceń: lasmap-cli.exe chmura.las -o mapa.dxf\n"
        "Nazwy warstw: standard_mapa_zasadnicza.json (edytowalny).\n"
        "Zapis DWG: zainstaluj darmowy ODA File Converter.\n"
        "Instrukcja: README.md. Błędy programu zapisują się w %LOCALAPPDATA%\LasMap\blad.log\n",
        encoding="utf-8")
    z = shutil.make_archive(str(ROOT / "dist" / f"LasMap-{__version__}"), "zip",
                            ROOT / "dist", "LasMap")
    print(z)


if __name__ == "__main__":
    main()
