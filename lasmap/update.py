"""Aktualizacje z wydań (Releases) repozytorium na GitHubie.

Przebieg: zapytanie o najnowsze wydanie -> porównanie wersji -> pobranie paczki
LasMap-x.y.z.zip (sprawdzenie sumy SHA-256 z pliku .sha256 obok) -> rozpakowanie do
folderu tymczasowego -> skrypt PowerShell, który czeka na zamknięcie programu, kopiuje
nowe pliki do folderu programu (bez nadpisywania własnego pliku standardu) i uruchamia
program ponownie.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from dataclasses import dataclass

from . import REPO, __version__

API = "https://api.github.com/repos/{repo}/releases/latest"
UA = "LasMap-updater"
# pliki obok exe, które użytkownik mógł zmienić -> ich domyślna kopia w folderze programu;
# plik zostaje, jeśli różni się od domyślnego (czyli był edytowany)
KEEP = {"standard_mapa_zasadnicza.json":
        os.path.join("_internal", "lasmap", "standard_mapa_zasadnicza.json")}


@dataclass
class Release:
    version: str
    notes: str
    page: str
    zip_url: str | None
    sha_url: str | None


def parse_version(s: str) -> tuple:
    """'v0.10.2' -> (0, 10, 2); nieparsowalne -> ()."""
    m = re.match(r"^\s*v?(\d+(?:\.\d+)*)", s or "")
    return tuple(int(p) for p in m.group(1).split(".")) if m else ()


def is_newer(remote: str, local: str = __version__) -> bool:
    r, l_ = parse_version(remote), parse_version(local)
    return bool(r) and r > l_


def configured(repo: str = REPO) -> bool:
    return "/" in repo and "{" not in repo


def _get(url: str, timeout: float):
    req = urllib.request.Request(url, headers={"User-Agent": UA,
                                               "Accept": "application/vnd.github+json"})
    return urllib.request.urlopen(req, timeout=timeout)


def parse_release(data: dict) -> Release:
    assets = data.get("assets") or []
    zips = [a for a in assets if a.get("name", "").lower().endswith(".zip")]
    z = next((a for a in zips if a["name"].lower().startswith("lasmap")), zips[0] if zips else None)
    sha = None
    if z:
        sha = next((a["browser_download_url"] for a in assets
                    if a.get("name") == z["name"] + ".sha256"), None)
    return Release(version=data.get("tag_name", "").lstrip("v"),
                   notes=data.get("body") or "",
                   page=data.get("html_url") or "",
                   zip_url=z["browser_download_url"] if z else None,
                   sha_url=sha)


def latest_release(repo: str = REPO, timeout: float = 6.0) -> Release | None:
    """Najnowsze wydanie albo None (brak repozytorium, brak sieci, brak wydań)."""
    if not configured(repo):
        return None
    try:
        with _get(API.format(repo=repo), timeout) as r:
            return parse_release(json.load(r))
    except Exception:  # noqa: BLE001 — brak sieci nie może psuć programu
        return None


def download(url: str, dest: str, progress=None, cancel=None, timeout: float = 30.0) -> str:
    with _get(url, timeout) as r, open(dest, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while True:
            if cancel is not None and cancel():
                raise InterruptedError("Przerwano pobieranie.")
            chunk = r.read(1 << 16)
            if not chunk:
                break
            f.write(chunk)
            done += len(chunk)
            if progress and total:
                progress(done / total)
    return dest


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify(zip_path: str, sha_text: str) -> None:
    want = (sha_text.split() or [""])[0].lower()
    if want and sha256(zip_path) != want:
        raise ValueError("Pobrana paczka jest uszkodzona (suma SHA-256 się nie zgadza).")


def app_dir() -> str | None:
    """Folder zainstalowanego programu (tylko wersja exe)."""
    if not getattr(sys, "frozen", False):
        return None
    return os.path.dirname(os.path.abspath(sys.executable))


def writable(folder: str) -> bool:
    try:
        probe = os.path.join(folder, ".lasmap_zapis_test")
        with open(probe, "w") as f:
            f.write("x")
        os.remove(probe)
        return True
    except OSError:
        return False


def extract(zip_path: str, work: str) -> str:
    """Rozpakowuje paczkę; zwraca folder z LasMap.exe."""
    with zipfile.ZipFile(zip_path) as z:
        for n in z.namelist():                 # ochrona przed ścieżkami spoza folderu
            p = os.path.normpath(n)
            if p.startswith("..") or os.path.isabs(p):
                raise ValueError("Nieprawidłowa paczka aktualizacji.")
        z.extractall(work)
    for root, _dirs, files in os.walk(work):
        if "LasMap.exe" in files:
            return root
    raise ValueError("W paczce nie ma LasMap.exe.")


def files_to_keep(dst: str) -> list[str]:
    """Pliki użytkownika obok exe, których aktualizacja nie nadpisuje: istnieją
    i różnią się od domyślnej kopii z obecnej wersji programu."""
    keep = []
    for name, default in KEEP.items():
        mine, dflt = os.path.join(dst, name), os.path.join(dst, default)
        if not os.path.isfile(mine):
            continue
        if os.path.isfile(dflt):
            with open(mine, "rb") as a, open(dflt, "rb") as b:
                if a.read() == b.read():
                    continue                      # nieruszany -> dostanie nową wersję
        keep.append(name)
    return keep


def install_script(src: str, dst: str, pid: int, work: str, keep: list[str],
                   exe: str = "LasMap.exe") -> str:
    """Treść skryptu PowerShell podmieniającego pliki po zamknięciu programu."""
    def q(s):
        return "'" + s.replace("'", "''") + "'"
    keep_ps = ", ".join(q(k) for k in keep)
    return f"""$ErrorActionPreference = 'Stop'
$src = {q(src)}
$dst = {q(dst)}
$log = Join-Path $env:LOCALAPPDATA 'LasMap\\aktualizacja.log'
New-Item -ItemType Directory -Force (Split-Path $log) | Out-Null
try {{
  Wait-Process -Id {pid} -Timeout 120 -ErrorAction SilentlyContinue
  Start-Sleep -Milliseconds 500
  $keep = @({keep_ps})
  Get-ChildItem -LiteralPath $src -Recurse -File | ForEach-Object {{
    $rel = $_.FullName.Substring($src.Length).TrimStart('\\')
    if ($keep -contains $rel) {{ return }}
    $target = Join-Path $dst $rel
    New-Item -ItemType Directory -Force (Split-Path $target) | Out-Null
    Copy-Item -LiteralPath $_.FullName -Destination $target -Force
  }}
  "$(Get-Date -Format s) zaktualizowano z $src" | Add-Content $log
}} catch {{
  "$(Get-Date -Format s) BLAD: $_" | Add-Content $log
}}
Remove-Item -LiteralPath {q(work)} -Recurse -Force -ErrorAction SilentlyContinue
try {{ Start-Process -FilePath (Join-Path $dst {q(exe)}) }}
catch {{ "$(Get-Date -Format s) BLAD uruchomienia: $_" | Add-Content $log }}
"""


def start_install(zip_path: str, target: str) -> None:
    """Rozpakowuje paczkę i uruchamia skrypt podmiany; program musi się zaraz zamknąć."""
    work = tempfile.mkdtemp(prefix="lasmap_upd_")
    src = extract(zip_path, os.path.join(work, "paczka"))
    script = os.path.join(work, "aktualizuj.ps1")
    with open(script, "w", encoding="utf-8-sig") as f:
        f.write(install_script(src, target, os.getpid(), work, files_to_keep(target)))
    flags = 0
    if sys.platform == "win32":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                      "-WindowStyle", "Hidden", "-File", script],
                     creationflags=flags, close_fds=True)


def cleanup_download(path: str) -> None:
    shutil.rmtree(os.path.dirname(path), ignore_errors=True)
