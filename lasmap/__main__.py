"""CLI: python -m lasmap WEJŚCIE.las -o WYJŚCIE.dxf [opcje]"""
import argparse
import sys

from .core.params import Params
from .core.pipeline import run_pipeline
from .core.transform import load_control_points
from .core.dwg import find_oda
from .core.export import FORMATS


def _safe_output():
    """Polskie znaki w raporcie nie mogą wywrócić programu, gdy konsola lub przekierowanie
    używa kodowania bez nich (np. cp1252 w angielskim Windows) — zamiana na „?”."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass


def check_updates() -> int:
    """las2map-cli --sprawdz-aktualizacje: diagnostyka połączenia z GitHubem."""
    from . import __version__, update
    r = update.latest_release()
    if r is None:
        print(f"Las2Map {__version__}: nie udało się sprawdzić aktualizacji — "
              f"{update.last_error or 'nieznana przyczyna'}")
        return 1
    print(f"Las2Map {__version__}; najnowsze wydanie: {r.version} "
          f"({'jest nowsze' if update.is_newer(r.version) else 'masz najnowszą wersję'})")
    return 0


def main(argv=None):
    _safe_output()
    if (argv if argv is not None else sys.argv[1:]) == ["--sprawdz-aktualizacje"]:
        sys.exit(check_updates())
    ap = argparse.ArgumentParser(prog="las2map-cli",
                                 description="Chmura punktów LAS -> szkic mapy zasadniczej (DXF/DWG)")
    ap.add_argument("las")
    ap.add_argument("-o", "--out", required=True, help="plik wyjściowy .dxf")
    ap.add_argument("--control", help="plik punktów dostosowania: nr x y z X Y H")
    ap.add_argument("--dwg", action="store_true", help="dodatkowo DWG (wbudowany LibreDWG albo ODA z --oda)")
    ap.add_argument("--format", default="dxf",
                    help="formaty po przecinku: " + ", ".join(FORMATS) +
                         " (DXF zawsze), np. --format pdf,geojson,txt")
    ap.add_argument("--oda", help="ścieżka do ODAFileConverter.exe (zamiast LibreDWG)")
    ap.add_argument("--standard", help="własny plik standardu JSON")
    d = Params()
    for name in ("voxel", "spot_grid", "bld_min_h", "tin_tol", "dtm_cell"):
        ap.add_argument("--" + name.replace("_", "-"), type=float, default=getattr(d, name))
    ap.add_argument("--scale", type=int, default=d.scale)
    a = ap.parse_args(argv)

    p = Params(voxel=a.voxel, spot_grid=a.spot_grid, bld_min_h=a.bld_min_h,
               tin_tol=a.tin_tol, dtm_cell=a.dtm_cell, scale=a.scale)
    control = load_control_points(a.control) if a.control else None
    formats = {f.strip().lower() for f in a.format.split(",") if f.strip()}
    if a.dwg:
        formats.add("dwg")
    bad = formats - set(FORMATS)
    if bad:
        ap.error("nieznany format: " + ", ".join(sorted(bad)))
    oda = (a.oda or find_oda()) if "dwg" in formats else None

    def prog(f, msg):
        print(f"\r[{f:6.1%}] {msg:<60}", end="", file=sys.stderr, flush=True)

    r = run_pipeline(a.las, a.out, p, control, oda, a.standard, progress=prog, formats=formats)
    print(file=sys.stderr)
    print(r.report)


if __name__ == "__main__":
    main()
