"""Próba instalatora: instaluje po cichu do folderu tymczasowego, sprawdza, czy są
wszystkie pliki z paczki, generuje mapę zainstalowanym programem i odinstalowuje.

python tools/check_setup.py dist/Las2Map-x.y.z-setup.exe dist/Las2Map [formaty]
Kod wyjścia 1 = instalator wadliwy (wydanie nie powinno powstać).
"""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def files(folder: Path) -> set[str]:
    return {str(p.relative_to(folder)).lower() for p in folder.rglob("*") if p.is_file()}


def main(setup: str, src: str, formats: str = "pdf") -> int:
    from tests.conftest import make_cloud, write_las      # chmura testowa z budynkiem
    work = Path(tempfile.mkdtemp(prefix="l2m_"))
    app = work / "app"
    errors = []
    try:
        setup = os.path.abspath(setup)
        r = subprocess.run([setup, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART",
                            "/TASKS=", f"/DIR={app}"], timeout=900)
        if r.returncode != 0:
            return print(f"Instalacja nie powiodła się (kod {r.returncode}).") or 1
        missing = sorted(files(Path(src)) - files(app))
        if missing:
            errors.append(f"Brak {len(missing)} plików po instalacji, np.: {missing[:5]}")
        las = write_las(work / "próba ąę.las", make_cloud())
        out = work / "wynik" / "mapa.dxf"
        r = subprocess.run([str(app / "las2map-cli.exe"), str(las), "-o", str(out),
                            "--format", formats], capture_output=True, timeout=900,
                           text=True, encoding="utf-8", errors="replace")
        if r.returncode != 0 or not out.is_file():
            errors.append(f"Generowanie mapy nie powiodło się (kod {r.returncode}): "
                          f"{(r.stderr or r.stdout)[-600:]}")
        for fmt in formats.split(","):
            if fmt and not list(out.parent.glob(f"mapa*.{fmt}")):
                errors.append(f"Brak pliku {fmt.upper()} po generowaniu.")
        r = subprocess.run([str(app / "las2map-cli.exe"), "--sprawdz-aktualizacje"],
                           capture_output=True, timeout=120, text=True, encoding="utf-8",
                           errors="replace")
        print("Aktualizacje:", (r.stdout or r.stderr).strip()[-300:])
        if r.returncode != 0:
            errors.append("Zainstalowany program nie łączy się z GitHubem (aktualizacje).")
        u = app / "unins000.exe"
        if u.is_file():
            subprocess.run([str(u), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"],
                           timeout=300)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    for e in errors:
        print("BŁĄD:", e)
    if not errors:
        print("Instalator w porządku: wszystkie pliki, mapa wygenerowana, odinstalowano.")
    return 1 if errors else 0


if __name__ == "__main__":
    if os.name == "nt":
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(*sys.argv[1:]))
