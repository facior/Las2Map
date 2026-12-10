"""Konwersja DXF -> DWG.

Domyślnie wbudowany konwerter dxf2dwg z GNU LibreDWG (GPL-3.0, osobny program w folderze
libredwg/, pobierany przez tools/get_libredwg.py). Gdy użytkownik wskaże ODA File
Converter, używany jest ODA.
"""
import glob
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ODA_URL = "https://www.opendesign.com/guestfiles/oda_file_converter"


def find_oda() -> str | None:
    pats = [r"C:\Program Files\ODA\*\ODAFileConverter.exe",
            r"C:\Program Files (x86)\ODA\*\ODAFileConverter.exe"]
    hits = sorted(h for p in pats for h in glob.glob(p))
    return hits[-1] if hits else None


def find_libredwg() -> str | None:
    """dxf2dwg.exe z LibreDWG: w programie exe obok bibliotek, z kodu w vendor/libredwg."""
    roots = []
    if getattr(sys, "frozen", False):
        roots.append(Path(getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))))
    roots.append(Path(__file__).resolve().parents[2] / "vendor")
    for r in roots:
        exe = r / "libredwg" / "dxf2dwg.exe"
        if exe.is_file():
            return str(exe)
    return None


def dwg_engine(oda: str | None) -> str | None:
    """Którym konwerterem powstanie DWG: "ODA", "LibreDWG" albo None (brak)."""
    if oda and os.path.isfile(oda):
        return "ODA"
    return "LibreDWG" if find_libredwg() else None


def _libredwg(dxf_path: str, exe: str, version: str = "r2018") -> str | None:
    # dxf2dwg czyta ścieżki w stronie kodowej Windows (ANSI): polskie znaki w nazwie
    # pliku albo folderu (także w nazwie użytkownika w %TEMP%) mogą się nie dać zapisać.
    # Dlatego konwertuje pliki o nazwach ASCII w folderze tymczasowym, podanym jako
    # bieżący folder (ścieżki względne), a wynik przenosi Python.
    src = os.path.abspath(dxf_path)
    dst = os.path.splitext(src)[0] + ".dwg"
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copy2(src, os.path.join(tmp, "in.dxf"))
        subprocess.run([exe, "-y", "--as", version, "-o", "out.dwg", "in.dxf"], cwd=tmp,
                       check=False, timeout=600, capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        res = os.path.join(tmp, "out.dwg")
        if not os.path.isfile(res) or os.path.getsize(res) < 100:
            return None
        with open(res, "rb") as f:
            if not f.read(4).startswith(b"AC10"):            # nagłówek pliku DWG
                return None
        if os.path.exists(dst):
            os.remove(dst)
        shutil.move(res, dst)
    return dst


def dxf_to_dwg(dxf_path: str, oda: str | None, version: str = "ACAD2018") -> str | None:
    """Zwraca ścieżkę DWG albo None, gdy brak konwertera lub konwersja się nie udała."""
    if not oda or not os.path.isfile(oda):
        exe = find_libredwg()
        return _libredwg(dxf_path, exe) if exe else None
    src = os.path.abspath(dxf_path)
    base = os.path.splitext(os.path.basename(src))[0]
    with tempfile.TemporaryDirectory() as tin, tempfile.TemporaryDirectory() as tout:
        shutil.copy2(src, os.path.join(tin, base + ".dxf"))
        subprocess.run([oda, tin, tout, version, "DWG", "0", "1", "*.DXF"],
                       check=False, timeout=600,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        res = os.path.join(tout, base + ".dwg")
        if not os.path.isfile(res):
            return None
        dst = os.path.splitext(src)[0] + ".dwg"
        shutil.move(res, dst)
        return dst
