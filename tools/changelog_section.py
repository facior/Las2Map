"""Wypisuje sekcję CHANGELOG.md dla danej wersji (opis wydania na GitHubie).

python tools/changelog_section.py 0.6.0 > notes.md
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def section(version: str, text: str) -> str:
    version = version.lstrip("v")
    m = re.search(rf"^## \[{re.escape(version)}\][^\n]*\n(.*?)(?=^## \[|\Z)", text, re.M | re.S)
    if not m:
        raise SystemExit(f"Brak sekcji [{version}] w CHANGELOG.md — dopisz patchnotes przed wydaniem.")
    return m.group(1).strip() + "\n"


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(section(sys.argv[1], (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")), end="")
