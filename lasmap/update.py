"""Aktualizacje z wydań (Releases) repozytorium na GitHubie.

Przebieg: zapytanie o najnowsze wydanie -> porównanie wersji -> pobranie (sprawdzenie
sumy SHA-256 z pliku .sha256 obok) -> skrypt PowerShell, który czeka na zamknięcie
programu, a potem:
- program zainstalowany instalatorem: uruchamia cicho nowy Las2Map-x.y.z-setup.exe
  (aktualizuje też wpis w „Aplikacjach”, sam uruchamia program po instalacji);
- program z paczki ZIP: kopiuje nowe pliki do folderu programu (bez nadpisywania
  własnego pliku standardu) i uruchamia program ponownie.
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
# zapasowo bez API (limit 60 zapytań/h z jednego IP, blokady api.github.com w sieciach firm)
WEB_LATEST = "https://github.com/{repo}/releases/latest"
WEB_ASSET = "https://github.com/{repo}/releases/download/v{v}/{name}"
RAW_CHANGELOG = "https://raw.githubusercontent.com/{repo}/v{v}/CHANGELOG.md"
last_error = ""                 # przyczyna ostatniego nieudanego sprawdzenia (dla okna)
UA = "Las2Map-updater"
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
    setup_url: str | None = None
    setup_sha_url: str | None = None


def parse_version(s: str) -> tuple:
    """'v0.10.2' -> (0, 10, 2); nieparsowalne -> ()."""
    m = re.match(r"^\s*v?(\d+(?:\.\d+)*)", s or "")
    return tuple(int(p) for p in m.group(1).split(".")) if m else ()


def is_newer(remote: str, local: str = __version__) -> bool:
    r, l_ = parse_version(remote), parse_version(local)
    return bool(r) and r > l_


def configured(repo: str = REPO) -> bool:
    return "/" in repo and "{" not in repo


def _ssl_contexts() -> list:
    """Sposoby sprawdzania certyfikatów HTTPS, po kolei:
    1. magazyn certyfikatów Windows (truststore) — jak przeglądarka: Windows sam dociąga
       brakujące certyfikaty główne i uznaje certyfikaty antywirusa/sieci firmowej;
    2. lista certyfikatów z pakietu certifi;
    3. domyślna lista Pythona."""
    import ssl
    ctxs = []
    try:
        import truststore
        ctxs.append(truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT))
    except Exception:  # noqa: BLE001
        pass
    try:
        import certifi
        ctxs.append(ssl.create_default_context(cafile=certifi.where()))
    except Exception:  # noqa: BLE001
        pass
    ctxs.append(ssl.create_default_context())
    return ctxs


def _cert_error(e: Exception) -> bool:
    import ssl
    reason = getattr(e, "reason", e)
    return isinstance(reason, ssl.SSLCertVerificationError) or "CERTIFICATE_VERIFY" in str(e)


def _get(url: str, timeout: float):
    req = urllib.request.Request(url, headers={"User-Agent": UA,
                                               "Accept": "application/vnd.github+json"})
    ctxs = _ssl_contexts()
    for i, ctx in enumerate(ctxs):
        try:
            return urllib.request.urlopen(req, timeout=timeout, context=ctx)
        except Exception as e:  # noqa: BLE001
            if i == len(ctxs) - 1 or not _cert_error(e):
                raise


def parse_release(data: dict) -> Release:
    assets = data.get("assets") or []
    zips = [a for a in assets if a.get("name", "").lower().endswith(".zip")]
    z = next((a for a in zips if a["name"].lower().startswith("las2map")), zips[0] if zips else None)
    s = next((a for a in assets if a.get("name", "").lower().endswith("-setup.exe")), None)

    def sha_of(a):
        if not a:
            return None
        return next((b["browser_download_url"] for b in assets
                     if b.get("name") == a["name"] + ".sha256"), None)
    return Release(version=data.get("tag_name", "").lstrip("v"),
                   notes=data.get("body") or "",
                   page=data.get("html_url") or "",
                   zip_url=z["browser_download_url"] if z else None,
                   sha_url=sha_of(z),
                   setup_url=s["browser_download_url"] if s else None,
                   setup_sha_url=sha_of(s))


def changelog_section(version: str, text: str) -> str:
    m = re.search(rf"^## \[{re.escape(version)}\][^\n]*\n(.*?)(?=^## \[|\Z)", text,
                  re.M | re.S)
    return m.group(1).strip() if m else ""


def release_from_web(repo: str, final_url: str, changelog: str = "") -> Release:
    """Wydanie odczytane bez API: adres strony po przekierowaniu (…/releases/tag/v1.2.3)
    i stałe nazwy plików wydania."""
    m = re.search(r"/releases/tag/v?([0-9][^/?#]*)", final_url)
    if not m:
        raise ValueError(f"Brak wydań na GitHubie ({final_url}).")
    v = m.group(1)

    def a(name):
        return WEB_ASSET.format(repo=repo, v=v, name=name)
    return Release(version=v, notes=changelog_section(v, changelog), page=final_url,
                   zip_url=a(f"Las2Map-{v}.zip"), sha_url=a(f"Las2Map-{v}.zip.sha256"),
                   setup_url=a(f"Las2Map-{v}-setup.exe"),
                   setup_sha_url=a(f"Las2Map-{v}-setup.exe.sha256"))


def _describe(e: Exception) -> str:
    import urllib.error
    if isinstance(e, urllib.error.HTTPError):
        if e.code in (403, 429):
            return f"GitHub chwilowo ogranicza zapytania (HTTP {e.code})"
        return f"GitHub odpowiedział błędem HTTP {e.code}"
    if isinstance(e, urllib.error.URLError):
        return f"brak połączenia z GitHubem ({e.reason})"
    return f"{type(e).__name__}: {e}"


def _log(msg: str) -> None:
    try:
        d = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "Las2Map")
        os.makedirs(d, exist_ok=True)
        import datetime
        with open(os.path.join(d, "aktualizacja.log"), "a", encoding="utf-8") as f:
            f.write(f"{datetime.datetime.now():%Y-%m-%dT%H:%M:%S} {msg}\n")
    except OSError:
        pass


def latest_release(repo: str = REPO, timeout: float = 15.0) -> Release | None:
    """Najnowsze wydanie albo None (brak repozytorium, brak sieci, brak wydań).
    Najpierw API GitHuba, przy błędzie zwykła strona github.com. Przyczynę błędu
    zostawia w update.last_error i w dzienniku aktualizacji."""
    global last_error
    last_error = ""
    if not configured(repo):
        return None
    try:
        with _get(API.format(repo=repo), timeout) as r:
            return parse_release(json.load(r))
    except Exception as e:  # noqa: BLE001 — brak sieci nie może psuć programu
        api_err = _describe(e)
    try:
        with _get(WEB_LATEST.format(repo=repo), timeout) as r:
            final = r.geturl()
        v = re.search(r"/tag/v?([^/?#]+)", final)
        notes = ""
        if v:
            try:
                with _get(RAW_CHANGELOG.format(repo=repo, v=v.group(1)), timeout) as r:
                    notes = r.read().decode("utf-8", "replace")
            except Exception:  # noqa: BLE001 — bez listy zmian też można zaktualizować
                pass
        rel = release_from_web(repo, final, notes)
        _log(f"API: {api_err}; wydanie {rel.version} odczytane ze strony github.com")
        return rel
    except Exception as e:  # noqa: BLE001
        last_error = f"{api_err}; strona github.com: {_describe(e)}"
        _log(f"Nie udało się sprawdzić aktualizacji: {last_error}")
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


def installed(folder: str) -> bool:
    """Program zainstalowany instalatorem (jest deinstalator Inno Setup)."""
    return os.path.isfile(os.path.join(folder, "unins000.exe"))


def plan(rel: Release, folder: str | None) -> tuple[str, str, str | None] | None:
    """Sposób aktualizacji: ("setup" | "zip", adres, adres sumy) albo None (ręcznie)."""
    if folder is None or not writable(folder):
        return None
    if installed(folder) and rel.setup_url:
        return "setup", rel.setup_url, rel.setup_sha_url
    if rel.zip_url:
        return "zip", rel.zip_url, rel.sha_url
    return None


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
    """Rozpakowuje paczkę; zwraca folder z Las2Map.exe."""
    with zipfile.ZipFile(zip_path) as z:
        for n in z.namelist():                 # ochrona przed ścieżkami spoza folderu
            p = os.path.normpath(n)
            if p.startswith("..") or os.path.isabs(p):
                raise ValueError("Nieprawidłowa paczka aktualizacji.")
        z.extractall(work)
    for root, _dirs, files in os.walk(work):
        if "Las2Map.exe" in files:
            return root
    raise ValueError("W paczce nie ma Las2Map.exe.")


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
                   exe: str = "Las2Map.exe") -> str:
    """Treść skryptu PowerShell podmieniającego pliki po zamknięciu programu."""
    def q(s):
        return "'" + s.replace("'", "''") + "'"
    keep_ps = ", ".join(q(k) for k in keep)
    return f"""$ErrorActionPreference = 'Stop'
$src = {q(src)}
$dst = {q(dst)}
$log = Join-Path $env:LOCALAPPDATA 'Las2Map\\aktualizacja.log'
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


def spawn_script(script: str) -> subprocess.Popen:
    """Uruchamia skrypt PowerShell, który przeżyje zamknięcie programu.
    Uwaga: z DETACHED_PROCESS powershell.exe w ogóle nie startuje — stąd CREATE_NO_WINDOW."""
    flags = 0
    if sys.platform == "win32":
        flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
    return subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                             "-WindowStyle", "Hidden", "-File", script],
                            creationflags=flags, close_fds=True,
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)


def start_install(zip_path: str, target: str) -> None:
    """Rozpakowuje paczkę i uruchamia skrypt podmiany; program musi się zaraz zamknąć."""
    work = tempfile.mkdtemp(prefix="lasmap_upd_")
    src = extract(zip_path, os.path.join(work, "paczka"))
    script = os.path.join(work, "aktualizuj.ps1")
    with open(script, "w", encoding="utf-8-sig") as f:
        f.write(install_script(src, target, os.getpid(), work, files_to_keep(target)))
    spawn_script(script)


def setup_script(setup: str, pid: int, work: str, dst: str,
                 exe: str = "Las2Map.exe") -> str:
    """Skrypt PowerShell: czeka na zamknięcie programu, instaluje po cichu do tego samego
    folderu i uruchamia program ponownie."""
    def q(s):
        return "'" + s.replace("'", "''") + "'"
    return f"""$log = Join-Path $env:LOCALAPPDATA 'Las2Map\\aktualizacja.log'
New-Item -ItemType Directory -Force (Split-Path $log) | Out-Null
try {{
  Wait-Process -Id {pid} -Timeout 120 -ErrorAction SilentlyContinue
  Start-Sleep -Milliseconds 500
  $p = Start-Process -FilePath {q(setup)} -ArgumentList '/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/CLOSEAPPLICATIONS',('/DIR="' + {q(dst)} + '"') -Wait -PassThru
  "$(Get-Date -Format s) instalator zakonczyl sie kodem $($p.ExitCode)" | Add-Content $log
}} catch {{
  "$(Get-Date -Format s) BLAD: $_" | Add-Content $log
}}
Remove-Item -LiteralPath {q(work)} -Recurse -Force -ErrorAction SilentlyContinue
try {{ Start-Process -FilePath (Join-Path {q(dst)} {q(exe)}) }}
catch {{ "$(Get-Date -Format s) BLAD uruchomienia: $_" | Add-Content $log }}
"""


def start_setup(setup_path: str, target: str) -> None:
    """Uruchamia instalator po zamknięciu programu; program musi się zaraz zamknąć."""
    work = os.path.dirname(setup_path)
    script = os.path.join(work, "aktualizuj.ps1")
    with open(script, "w", encoding="utf-8-sig") as f:
        f.write(setup_script(setup_path, os.getpid(), work, target))
    spawn_script(script)


def cleanup_download(path: str) -> None:
    shutil.rmtree(os.path.dirname(path), ignore_errors=True)
