"""Buduje dist/LasMap/ (LasMap.exe + lasmap-cli.exe) i dist/LasMap-<wersja>.zip."""
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from lasmap import __version__  # noqa: E402


def main():
    # opcjonalnie inny folder wyjściowy (gdy stara wersja z dist/ jest uruchomiona)
    dist = ROOT / (sys.argv[1] if len(sys.argv) > 1 else "dist")
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
                    "--distpath", str(dist), "--workpath", str(ROOT / "build"),
                    str(ROOT / "tools" / "lasmap.spec")], check=True)
    out = dist / "LasMap"
    shutil.copy2(ROOT / "lasmap" / "standard_mapa_zasadnicza.json", out)
    shutil.copy2(ROOT / "README.md", out / "README.md")
    shutil.copy2(ROOT / "LICENSE", out / "LICENSE.txt")
    shutil.copy2(ROOT / "CHANGELOG.md", out / "CHANGELOG.md")
    (out / "CZYTAJ.txt").write_text(
        f"LasMap {__version__}\n\n"
        "Uruchomienie: dwuklik LasMap.exe (nie trzeba instalować Pythona).\n"
        "Wiersz poleceń: lasmap-cli.exe chmura.las -o mapa.dxf\n"
        "Nazwy warstw: standard_mapa_zasadnicza.json (edytowalny).\n"
        "Zapis DWG: zainstaluj darmowy ODA File Converter.\n"
        "Licencja: LICENSE.txt. Lista zmian: CHANGELOG.md. Aktualizacje: menu Pomoc.\n"
        "Instrukcja: README.md. Błędy programu zapisują się w %LOCALAPPDATA%\\LasMap\\blad.log\n",
        encoding="utf-8")
    z = shutil.make_archive(str(dist / f"LasMap-{__version__}"), "zip",
                            dist, "LasMap")
    print(z)


if __name__ == "__main__":
    main()
