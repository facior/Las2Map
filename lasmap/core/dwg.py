"""Konwersja DXF -> DWG darmowym ODA File Converter (jeśli zainstalowany)."""
import glob
import os
import shutil
import subprocess
import tempfile

ODA_URL = "https://www.opendesign.com/guestfiles/oda_file_converter"


def find_oda() -> str | None:
    pats = [r"C:\Program Files\ODA\*\ODAFileConverter.exe",
            r"C:\Program Files (x86)\ODA\*\ODAFileConverter.exe"]
    hits = sorted(h for p in pats for h in glob.glob(p))
    return hits[-1] if hits else None


def dxf_to_dwg(dxf_path: str, oda: str | None, version: str = "ACAD2018") -> str | None:
    """Zwraca ścieżkę DWG albo None, gdy brak konwertera lub konwersja się nie udała."""
    if not oda or not os.path.isfile(oda):
        return None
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
