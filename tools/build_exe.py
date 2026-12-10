"""Buduje dist/Las2Map/ (Las2Map.exe + las2map-cli.exe), dist/Las2Map-<wersja>.zip
i instalator dist/Las2Map-<wersja>-setup.exe (gdy jest Inno Setup 6).

Opcje: python tools/build_exe.py [folder_wyjściowy] [--setup | --no-setup]
--setup: brak Inno Setup to błąd (wydanie na GitHubie)."""
from pathlib import Path
import os
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from lasmap import __version__  # noqa: E402


def find_iscc() -> str | None:
    cands = [os.environ.get("ISCC", ""),
             r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
             r"C:\Program Files\Inno Setup 6\ISCC.exe",
             os.path.expandvars(r"%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe")]
    found = next((c for c in cands if c and os.path.isfile(c)), None)
    return found or shutil.which("iscc")


def build_setup(iscc: str, dist: Path, out: Path) -> Path:
    # licencja w instalatorze: tekst UTF-8 z BOM (Inno czyta wtedy polskie znaki)
    lic = dist / "LICENSE-setup.txt"
    lic.write_text((ROOT / "LICENSE").read_text(encoding="utf-8"), encoding="utf-8-sig")
    # ISCC nie obsługuje ścieżek > 260 znaków -> przy długiej ścieżce kopia w krótkim folderze
    tmp = None
    src = out
    if len(str(out)) > 80:
        import tempfile
        tmp = Path(tempfile.mkdtemp(prefix="lm_", dir=os.environ.get("SystemDrive", "C:") + "\\"
                                    if len(tempfile.gettempdir()) > 40 else None))
        src = tmp / "Las2Map"
        shutil.copytree(out, src)
    try:
        subprocess.run([iscc, "/Q", f"/DAppVersion={__version__}", f"/DSrcDir={src}",
                        f"/DOutDir={dist}", f"/DLicenseTxt={lic}",
                        str(ROOT / "tools" / "lasmap.iss")], check=True)
    finally:
        lic.unlink()
        if tmp is not None:
            shutil.rmtree(tmp, ignore_errors=True)
    return dist / f"Las2Map-{__version__}-setup.exe"


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    flags = {a for a in sys.argv[1:] if a.startswith("--")}
    # opcjonalnie inny folder wyjściowy (gdy stara wersja z dist/ jest uruchomiona)
    dist = ROOT / (args[0] if args else "dist")
    subprocess.run([sys.executable, str(ROOT / "tools" / "get_libredwg.py")], check=True)
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
                    "--distpath", str(dist), "--workpath", str(ROOT / "build"),
                    str(ROOT / "tools" / "lasmap.spec")], check=True)
    out = dist / "Las2Map"
    shutil.copy2(ROOT / "lasmap" / "standard_mapa_zasadnicza.json", out)
    shutil.copy2(ROOT / "README.md", out / "README.md")
    shutil.copy2(ROOT / "LICENSE", out / "LICENSE.txt")
    shutil.copy2(ROOT / "CHANGELOG.md", out / "CHANGELOG.md")
    (out / "CZYTAJ.txt").write_text(
        f"Las2Map {__version__}\n\n"
        "Uruchomienie: dwuklik Las2Map.exe (nie trzeba instalować Pythona).\n"
        "Wiersz poleceń: las2map-cli.exe chmura.las -o mapa.dxf\n"
        "Nazwy warstw: standard_mapa_zasadnicza.json (edytowalny).\n"
        "Zapis DWG: zainstaluj darmowy ODA File Converter.\n"
        "Licencja: LICENSE.txt. Lista zmian: CHANGELOG.md. Aktualizacje: menu Pomoc.\n"
        "Instrukcja: README.md. Błędy programu zapisują się w %LOCALAPPDATA%\\Las2Map\\blad.log\n",
        encoding="utf-8")
    z = shutil.make_archive(str(dist / f"Las2Map-{__version__}"), "zip",
                            dist, "Las2Map")
    print(z)
    if "--no-setup" in flags:
        return
    iscc = find_iscc()
    if iscc is None:
        if "--setup" in flags:
            sys.exit("Brak Inno Setup 6 (ISCC.exe) — instalator nie powstał.")
        print("Brak Inno Setup 6 — pomijam instalator.")
        return
    print(build_setup(iscc, dist, out))


if __name__ == "__main__":
    main()
