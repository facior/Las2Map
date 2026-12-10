import io
import json
import os
import zipfile

import pytest

from lasmap import update as up


def test_versions():
    assert up.parse_version("v0.10.2") == (0, 10, 2)
    assert up.is_newer("0.10.0", "0.9.9")
    assert not up.is_newer("v0.6.0", "0.6.0")
    assert not up.is_newer("", "0.6.0")
    assert not up.configured("{{OWNER}}/Las2Map") and up.configured("ktos/Las2Map")


def test_parse_release_picks_zip_and_sha():
    data = {"tag_name": "v0.7.0", "body": "## Nowe\n- coś", "html_url": "https://x/r",
            "assets": [{"name": "Las2Map-0.7.0.zip", "browser_download_url": "https://x/z"},
                       {"name": "Las2Map-0.7.0.zip.sha256", "browser_download_url": "https://x/s"}]}
    r = up.parse_release(data)
    assert (r.version, r.zip_url, r.sha_url) == ("0.7.0", "https://x/z", "https://x/s")
    assert "coś" in r.notes


def test_latest_release_offline_returns_none(monkeypatch):
    def boom(*a, **k):
        raise OSError("brak sieci")
    monkeypatch.setattr(up, "_get", boom)
    assert up.latest_release("ktos/Las2Map") is None


def test_verify_sha(tmp_path):
    f = tmp_path / "a.zip"
    f.write_bytes(b"abc")
    up.verify(str(f), up.sha256(str(f)) + "  a.zip\n")
    with pytest.raises(ValueError):
        up.verify(str(f), "0" * 64)


def test_extract_finds_exe_and_rejects_escape(tmp_path):
    z = tmp_path / "p.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("Las2Map/Las2Map.exe", b"MZ")
        zf.writestr("Las2Map/_internal/x.dll", b"x")
    assert up.extract(str(z), str(tmp_path / "w")).endswith("Las2Map")
    bad = tmp_path / "bad.zip"
    with zipfile.ZipFile(bad, "w") as zf:
        zf.writestr("../zly.exe", b"x")
    with pytest.raises(ValueError):
        up.extract(str(bad), str(tmp_path / "w2"))


@pytest.mark.skipif(os.name != "nt", reason="PowerShell na Windows")
def test_install_script_copies_and_keeps_user_standard(tmp_path):
    """Skrypt podmiany: nowe pliki skopiowane, własny standard użytkownika zostaje."""
    import subprocess
    src = tmp_path / "work" / "paczka" / "Las2Map"
    (src / "_internal").mkdir(parents=True)
    (src / "_internal" / "lib.dll").write_text("nowa")
    (src / "standard_mapa_zasadnicza.json").write_text("domyslny")
    (src / "CHANGELOG.md").write_text("nowe zmiany")
    dst = tmp_path / "program ąę"
    (dst / "_internal").mkdir(parents=True)
    (dst / "_internal" / "lib.dll").write_text("stara")
    (dst / "standard_mapa_zasadnicza.json").write_text("moj")
    keep = up.files_to_keep(str(dst))
    assert keep == ["standard_mapa_zasadnicza.json"]     # brak domyślnej kopii -> zostaje
    script = up.install_script(str(src), str(dst), pid=999999, work=str(tmp_path / "work"),
                               keep=keep, exe="nie_ma.exe")
    ps = tmp_path / "s.ps1"
    ps.write_text(script, encoding="utf-8-sig")
    out = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                          str(ps)], capture_output=True, timeout=120, text=True)
    print(out.stdout, out.stderr)
    assert (dst / "_internal" / "lib.dll").read_text() == "nowa"
    assert (dst / "CHANGELOG.md").read_text() == "nowe zmiany"
    assert (dst / "standard_mapa_zasadnicza.json").read_text() == "moj"
    assert not (tmp_path / "work").exists()


@pytest.mark.skipif(os.name != "nt", reason="PowerShell na Windows")
def test_install_script_replaces_unedited_standard(tmp_path):  # noqa: D103
    """Nieedytowany standard (taki jak domyślny ze starej wersji) dostaje nową treść."""
    import subprocess
    src = tmp_path / "work" / "Las2Map"
    (src / "_internal" / "lasmap").mkdir(parents=True)
    (src / "standard_mapa_zasadnicza.json").write_text("nowy domyslny")
    (src / "_internal" / "lasmap" / "standard_mapa_zasadnicza.json").write_text("nowy domyslny")
    dst = tmp_path / "prog"
    (dst / "_internal" / "lasmap").mkdir(parents=True)
    (dst / "standard_mapa_zasadnicza.json").write_text("stary domyslny")
    (dst / "_internal" / "lasmap" / "standard_mapa_zasadnicza.json").write_text("stary domyslny")
    ps = tmp_path / "s.ps1"
    assert up.files_to_keep(str(dst)) == []              # taki jak domyślny -> podmiana
    (dst / "inny.json").write_text("x")
    ps.write_text(up.install_script(str(src), str(dst), 999999, str(tmp_path / "work"), [],
                                    "x.exe"), encoding="utf-8-sig")
    out = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                          str(ps)], capture_output=True, timeout=120, text=True)
    print(out.stdout, out.stderr)
    assert (dst / "standard_mapa_zasadnicza.json").read_text() == "nowy domyslny"


def test_old_beside_standard_merged_with_default(tmp_path, monkeypatch):
    """Stary plik standardu obok exe (bez nowych sekcji) nie psuje zapisu."""
    from lasmap.core import dxf_out
    old = tmp_path / "standard_mapa_zasadnicza.json"
    old.write_text(json.dumps({"pikieta": {"layer": "MOJE_PIKIETY", "color": 7}}), encoding="utf-8")
    monkeypatch.setattr(dxf_out, "BESIDE_STD", old)
    std = dxf_out.load_standard()
    assert std["pikieta"]["layer"] == "MOJE_PIKIETY"
    assert std["pikieta"]["rgb"] == [0, 0, 0] and "ramka" in std


def test_help_menu_and_dialog():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from lasmap.gui.app import MainWindow
    app = QApplication.instance() or QApplication([])
    w = MainWindow("Las2MapTest")
    titles = [a.text() for a in w.menuBar().actions()]
    assert "Pomoc" in titles
    from lasmap.gui.updater import UpdateDialog, doc_path
    assert doc_path("CHANGELOG.md") is not None and doc_path("LICENSE") is not None
    rel = up.Release("9.9.9", "## Nowe\n- test", "https://x", None, None)
    d = UpdateDialog(w, rel)
    assert d.manual          # z kodu źródłowego: tylko strona pobierania
    d.close()
    # O programie: autor, licencja, adres repozytorium
    from lasmap.gui.updater import AboutDialog
    from lasmap import AUTHOR, REPO
    from PySide6.QtWidgets import QLabel
    a = AboutDialog(w, w.updater)
    text = " ".join(l.text() for l in a.findChildren(QLabel))
    assert AUTHOR in text and REPO in text and "Wszelkie prawa zastrzeżone" in text
    menu = [x.text() for x in w.menuBar().actions()[0].menu().actions()]
    assert menu[0].startswith("O programie")
    a.close()


def test_changelog_has_section_for_current_version():
    """Wydanie na GitHubie wymaga patchnotes dla bieżącej wersji."""
    import sys
    from pathlib import Path
    from lasmap import __version__
    root = Path(__file__).resolve().parent.parent
    sys.path.insert(0, str(root / "tools"))
    from changelog_section import section
    text = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    notes = section("v" + __version__, text)
    assert notes.strip() and "## [" not in notes


def test_parse_release_setup_and_plan(tmp_path):
    data = {"tag_name": "v0.7.0", "body": "", "html_url": "https://x", "assets": [
        {"name": "Las2Map-0.7.0.zip", "browser_download_url": "https://x/z"},
        {"name": "Las2Map-0.7.0.zip.sha256", "browser_download_url": "https://x/zs"},
        {"name": "Las2Map-0.7.0-setup.exe", "browser_download_url": "https://x/e"},
        {"name": "Las2Map-0.7.0-setup.exe.sha256", "browser_download_url": "https://x/es"}]}
    r = up.parse_release(data)
    assert (r.setup_url, r.setup_sha_url) == ("https://x/e", "https://x/es")
    assert up.plan(r, None) is None                                  # z kodu źródłowego
    assert up.plan(r, str(tmp_path)) == ("zip", "https://x/z", "https://x/zs")
    (tmp_path / "unins000.exe").write_bytes(b"")                     # z instalatora
    assert up.plan(r, str(tmp_path)) == ("setup", "https://x/e", "https://x/es")
    r.setup_url = None                                               # stare wydanie bez setup
    assert up.plan(r, str(tmp_path))[0] == "zip"


def test_setup_script_runs_installer_after_exit(tmp_path):
    import subprocess
    marker = tmp_path / "zainstalowano.txt"
    fake = tmp_path / "praca" / "setup.cmd"
    fake.parent.mkdir()
    fake.write_text(f'@echo %* > "{marker}"\n', encoding="ascii")
    ps = tmp_path / "s.ps1"
    app = tmp_path / "program"
    app.mkdir()
    (app / "start.cmd").write_text(f'@echo uruchomiony > "{tmp_path / "start.txt"}"\n',
                                   encoding="ascii")
    ps.write_text(up.setup_script(str(fake), 999999, str(fake.parent), str(app), "start.cmd"),
                  encoding="utf-8-sig")
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps)],
                   capture_output=True, timeout=120)
    import time
    args = marker.read_text()
    assert "/VERYSILENT" in args and str(app) in args              # ten sam folder
    for _ in range(50):                                              # program ponownie
        if (tmp_path / "start.txt").exists():
            break
        time.sleep(0.1)
    assert (tmp_path / "start.txt").exists()
    assert not fake.parent.exists()                                  # sprzątnięte


def test_spawn_script_really_starts_and_outlives_parent(tmp_path):
    """Skrypt aktualizacji uruchomiony tak jak z programu (osobny proces Pythona,
    który od razu się kończy) naprawdę się wykonuje."""
    import subprocess, sys, time
    marker = tmp_path / "ok.txt"
    ps = tmp_path / "s.ps1"
    ps.write_text(f"Start-Sleep 2; 'dziala' | Set-Content '{marker}'", encoding="utf-8-sig")
    subprocess.run([sys.executable, "-c",
                    "import sys; from lasmap import update; update.spawn_script(sys.argv[1])",
                    str(ps)], check=True, timeout=60)
    for _ in range(100):
        if marker.exists():
            break
        time.sleep(0.2)
    assert marker.exists()


class _Resp:
    def __init__(self, url, body=b""):
        self.url, self.body = url, body

    def geturl(self):
        return self.url

    def read(self, *a):
        b, self.body = self.body, b""
        return b

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_latest_release_falls_back_to_web_when_api_limited(monkeypatch):
    import urllib.error
    changelog = "# Zmiany\n\n## [0.6.3] - 2026-12-10\n\n### Poprawki\n- Coś.\n\n## [0.6.2] - x\n- stare\n"

    def fake_get(url, timeout):
        if "api.github.com" in url:
            raise urllib.error.HTTPError(url, 403, "rate limit", {}, None)
        if url.endswith("/releases/latest"):
            return _Resp("https://github.com/facior/Las2Map/releases/tag/v0.6.3")
        if "raw.githubusercontent.com" in url:
            assert "/v0.6.3/" in url
            return _Resp(url, changelog.encode("utf-8"))
        raise AssertionError(url)
    monkeypatch.setattr(up, "_get", fake_get)
    monkeypatch.setattr(up, "_log", lambda m: None)
    r = up.latest_release("facior/Las2Map")
    assert r.version == "0.6.3" and "Coś." in r.notes and "stare" not in r.notes
    assert r.setup_url == ("https://github.com/facior/Las2Map/releases/download/v0.6.3/"
                           "Las2Map-0.6.3-setup.exe")
    assert r.setup_sha_url.endswith("Las2Map-0.6.3-setup.exe.sha256")
    assert r.zip_url.endswith("/v0.6.3/Las2Map-0.6.3.zip") and up.last_error == ""


def test_latest_release_reports_cause_when_offline(monkeypatch):
    import urllib.error

    def fake_get(url, timeout):
        raise urllib.error.URLError("getaddrinfo failed")
    monkeypatch.setattr(up, "_get", fake_get)
    logged = []
    monkeypatch.setattr(up, "_log", logged.append)
    assert up.latest_release("facior/Las2Map") is None
    assert "brak połączenia z GitHubem" in up.last_error and logged


def test_https_uses_windows_certificate_store_first():
    import truststore
    ctxs = up._ssl_contexts()
    assert isinstance(ctxs[0], truststore.SSLContext) and len(ctxs) == 3


def test_get_retries_with_next_context_on_certificate_error(monkeypatch):
    import ssl
    import urllib.error
    calls = []

    def fake_urlopen(req, timeout, context):
        calls.append(context)
        if len(calls) == 1:
            raise urllib.error.URLError(ssl.SSLCertVerificationError(
                1, "[SSL: CERTIFICATE_VERIFY_FAILED] unable to get local issuer certificate"))
        return "ok"
    monkeypatch.setattr(up.urllib.request, "urlopen", fake_urlopen)
    assert up._get("https://x", 5) == "ok" and len(calls) == 2


def test_get_does_not_retry_other_errors(monkeypatch):
    import urllib.error
    calls = []

    def fake_urlopen(req, timeout, context):
        calls.append(context)
        raise urllib.error.URLError("getaddrinfo failed")
    monkeypatch.setattr(up.urllib.request, "urlopen", fake_urlopen)
    import pytest
    with pytest.raises(urllib.error.URLError):
        up._get("https://x", 5)
    assert len(calls) == 1
