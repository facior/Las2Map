"""Pobiera konwerter DXF -> DWG z GNU LibreDWG (GPL-3.0) do vendor/libredwg/.

Bierze tylko potrzebne pliki z oficjalnej paczki Windows i sprawdza jej sumę SHA-256
(przypiętą niżej — nowa wersja LibreDWG = nowa suma). Do paczki programu trafia
też tekst licencji GPL i adres kodu źródłowego, jak wymaga GPL.
Uruchom raz przed testami i budową exe:  python tools/get_libredwg.py
"""
from pathlib import Path
import hashlib
import io
import sys
import urllib.request
import zipfile

VERSION = "0.15"
ZIP_URL = (f"https://github.com/LibreDWG/libredwg/releases/download/{VERSION}/"
           f"libredwg-{VERSION}-win64.zip")
ZIP_SHA256 = "d1470a554df855d6adc6423e6e6dc564ff1ac64506d552c34816ce6b454e23da"
GPL_URL = "https://www.gnu.org/licenses/gpl-3.0.txt"
GPL_SHA256 = "3972dc9744f6499f0f9b2dbf76696f2ae7ad8af9b23dde66d6af86c9dfb36986"
FILES = ["dxf2dwg.exe", "libredwg-0.dll", "libiconv-2.dll", "README.txt"]

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "vendor" / "libredwg"


def _get(url: str, sha: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "Las2Map-build"})
    with urllib.request.urlopen(req, timeout=120) as r:
        data = r.read()
    got = hashlib.sha256(data).hexdigest()
    if got != sha:
        sys.exit(f"Zła suma SHA-256 pliku {url}: {got}")
    return data


def main() -> Path:
    marker = OUT / "WERSJA.txt"
    if marker.is_file() and marker.read_text(encoding="utf-8").strip() == VERSION and all(
            (OUT / f).is_file() for f in FILES):
        print(f"LibreDWG {VERSION} już jest: {OUT}")
        return OUT
    OUT.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(_get(ZIP_URL, ZIP_SHA256))) as z:
        for name in FILES:
            (OUT / name).write_bytes(z.read(name))
    (OUT / "COPYING.txt").write_bytes(_get(GPL_URL, GPL_SHA256))
    (OUT / "ZRODLO.txt").write_text(
        f"GNU LibreDWG {VERSION} — konwerter dxf2dwg używany przez Las2Map do zapisu DWG.\n"
        "Licencja: GNU General Public License v3 lub nowsza (COPYING.txt).\n"
        "Pliki pochodzą bez zmian z oficjalnej paczki Windows:\n"
        f"  {ZIP_URL}\n"
        "Kod źródłowy tej wersji:\n"
        f"  https://github.com/LibreDWG/libredwg/releases/tag/{VERSION}\n"
        "  https://www.gnu.org/software/libredwg/\n"
        "Las2Map uruchamia dxf2dwg.exe jako osobny program; licencja Las2Map go nie obejmuje.\n",
        encoding="utf-8")
    marker.write_text(VERSION, encoding="utf-8")
    print(f"LibreDWG {VERSION} -> {OUT}")
    return OUT


if __name__ == "__main__":
    main()
