"""Cały potok: LAS -> szkic mapy zasadniczej (DXF/DWG) + raport."""
from dataclasses import dataclass, field
import os
import time
import numpy as np
import shapely
from shapely.ops import unary_union

from .params import Params
from .reader import read_thinned, Cancelled
from .transform import ControlPoint, IDENTITY, fit_transform
from .ground import classify_ground, build_dtm, Grid
from .spots import make_spots, obstacles
from .buildings import building_storeys, extract_buildings
from .features import detect_features
from .structure import analyse, outdoor
from .dxf_out import load_standard, write_dxf
from .dwg import dxf_to_dwg, dwg_engine
from .dgn import dxf_to_dgn
from .export import FORMATS, out_path, render_map, write_geojson, write_points_txt

# udział etapów w pasku postępu
_STAGES = [("Czytanie", 0.36), ("Transformacja", 0.02), ("Grunt", 0.27),
           ("NMT", 0.05), ("Budynki", 0.07), ("Pikiety", 0.08), ("Obiekty", 0.11),
           ("Zapis", 0.04)]


@dataclass
class Result:
    dxf: str
    dwg: str | None
    n_spots: int
    n_buildings: int
    report: str
    preview: dict = field(default_factory=dict)
    files: dict = field(default_factory=dict)   # format -> ścieżka zapisanego pliku


class _Prog:
    def __init__(self, cb):
        self.cb, self.base, self.i = cb, 0.0, -1

    def stage(self, i):
        self.base = sum(w for _, w in _STAGES[:i]); self.i = i
        self.sub(0.0, _STAGES[i][0])

    def sub(self, frac, msg):
        if self.cb:
            self.cb(min(1.0, self.base + _STAGES[self.i][1] * frac), msg)


def run_pipeline(las_path: str, out_dxf: str, p: Params,
                 control: list[ControlPoint] | None = None,
                 oda: str | None = None, std_path: str | None = None,
                 progress=None, cancel=None, formats=None) -> Result:
    """formats: zbiór z export.FORMATS; DXF powstaje zawsze (z niego są PDF/PNG/DWG).
    None = jak dawniej: DXF + próba DWG."""
    formats = {"dxf", "dwg"} if formats is None else set(formats) | {"dxf"}
    unknown = formats - set(FORMATS)
    if unknown:
        raise ValueError("Nieznany format: " + ", ".join(sorted(unknown)))
    t0 = time.time()
    pr = _Prog(progress)
    rep = [f"Plik: {las_path}",
           "Parametry: " + ", ".join(f"{k}={v}" for k, v in p.to_dict().items()), ""]

    def check():
        if cancel is not None and cancel.is_set():
            raise Cancelled()

    pr.stage(0)
    xyz = read_thinned(las_path, p.voxel, p.chunk, progress=pr.sub, cancel=cancel)
    if len(xyz) == 0:
        raise ValueError("Plik nie zawiera punktów.")
    rep.append(f"Punkty po przerzedzeniu ({p.voxel} m): {len(xyz):,}")

    pr.stage(1); check()
    if control:
        t, res, m0 = fit_transform(control)
        rep.append("Transformacja do PL-2000 (Helmert 2D + ΔH):")
        rep.append(f"  obrót {t.rotation_deg:.5f}°, ΔH {t.dz:+.3f} m, m0 = {m0:.3f} m")
        for name, dxy, dh, _, _ in res:
            warn = "  <-- PRZEKROCZONY PRÓG" if dxy > p.tf_warn or abs(dh) > p.tf_warn else ""
            rep.append(f"  {name:>8}: dXY {dxy:.3f} m, dH {dh:+.3f} m{warn}")
    else:
        t = IDENTITY
        rep.append("Brak punktów dostosowania — współrzędne z pliku bez transformacji.")
    xyz = t.apply(xyz)
    if not control and (np.abs(xyz[:, 0]).max() < 1_000_000):
        rep.append("UWAGA: współrzędne nie wyglądają na PL-2000 (układ lokalny skanera). "
                   "Rysunek będzie w układzie lokalnym.")

    pr.stage(2); check()
    g = classify_ground(xyz, p, progress=pr.sub)
    rep.append(f"Punkty gruntu: {g.sum():,} ({g.mean():.0%})")
    if not g.any():
        raise ValueError("Nie znaleziono punktów gruntu.")

    pr.stage(3); check()
    dtm = build_dtm(xyz[g], p.dtm_cell)
    rep.append(f"NMT: {dtm.shape[1]} x {dtm.shape[0]} oczek po {p.dtm_cell} m")

    pr.stage(4); check()
    nong = xyz[~g]
    hag = nong[:, 2] - dtm.sample(nong[:, 0], nong[:, 1])
    ok = np.isfinite(hag)
    st = analyse(nong[ok], hag[ok], dtm)
    blds = extract_buildings(xyz, g, dtm, p, st)
    std = load_standard(std_path)
    storeys = building_storeys(xyz, g, dtm, blds, std["budynek"].get("storey_height_m", 3.0))
    rep.append(f"Budynki (do weryfikacji): {len(blds)}"
               + (f"; kondygnacje (szacunek z wysokości): {storeys}" if blds else ""))

    pr.stage(5); check()
    obs = obstacles(xyz, g, dtm)
    spots = make_spots(dtm, xyz[g], p, obs)
    if len(spots) and blds:
        # bez pikiet wewnątrz budynków (skan może obejmować podłogi)
        zone = unary_union(blds).buffer(0.3)
        keep = ~shapely.contains_xy(zone, spots[:, 0], spots[:, 1])
        spots = spots[keep]
    if len(spots):
        # bez pikiet z wnętrz widzianych przez okna (budynek bez zamkniętego obrysu)
        spots = spots[outdoor(xyz[g][:, :2], spots[:, :2], st)]
    rep.append(f"Pikiety: {len(spots)}")

    pr.stage(6); check()
    feats = detect_features(xyz, g, dtm, blds, p, progress=pr.sub, st=st)
    n_crown = int((feats.trees[:, 3] == 0).sum())
    rep.append(f"Drzewa: {len(feats.trees)}"
               + (f" (w tym {n_crown} po samej koronie — położenie przybliżone)" if n_crown else "")
               + f", słupy: {len(feats.poles)}")
    rep.append(f"Ogrodzenia: {len(feats.fences)} linii, "
               f"{sum(l.length for l in feats.fences):.0f} m")
    rep.append(f"Ściany budynków bez zamkniętego obrysu: {len(feats.walls)} linii, "
               f"{sum(l.length for l in feats.walls):.0f} m")
    rep.append(f"Krawężniki: {len(feats.kerbs)} linii, "
               f"{sum(l.length for l in feats.kerbs):.0f} m")
    rep.append(f"Skarpy: {len(feats.slopes)}")
    rep.append("Wszystkie obiekty wykryte automatycznie — do weryfikacji w terenie/na chmurze.")

    pr.stage(7); check()
    os.makedirs(os.path.dirname(os.path.abspath(out_dxf)), exist_ok=True)
    write_dxf(out_dxf, spots, blds, std, p.scale, feats, storeys=storeys,
              meta={"source": os.path.basename(las_path)})
    files = {"dxf": out_dxf}
    rep.append(f"DXF: {out_dxf}")
    dwg = None
    if "dwg" in formats:
        pr.sub(0.2, "Zapis DWG")
        engine = dwg_engine(oda)
        dwg = dxf_to_dwg(out_dxf, oda)
        if dwg:
            files["dwg"] = dwg
        rep.append(f"DWG: {dwg} ({engine})" if dwg else
                   "DWG: pominięto — brak konwertera DWG" if engine is None else
                   f"DWG: konwersja nie powiodła się ({engine})")
    base = os.path.splitext(out_dxf)[0]
    title = os.path.basename(las_path)
    for fmt, label in (("dgn", "DGN"), ("pdf", "PDF"), ("png", "PNG"), ("geojson", "GeoJSON"),
                       ("txt", "TXT")):
        if fmt not in formats:
            continue
        pr.sub(0.3 + 0.15 * len(files), f"Zapis {label}")
        check()
        path = out_path(base, fmt)
        try:
            if fmt == "dgn":
                levels = dxf_to_dgn(out_dxf, path, std.get("dgn_levels"))
                lv_path = base + "_poziomy_dgn.txt"
                with open(lv_path, "w", encoding="utf-8") as f:
                    f.write("# DGN V7 nie ma nazw poziomów — poziom: warstwa\n")
                    f.writelines(f"{n}\t{name}\n" for n, name in levels.items())
            elif fmt in ("pdf", "png"):
                render_map(out_dxf, path, p.scale, title)
            elif fmt == "geojson":
                write_geojson(path, spots, blds, feats, std)
            else:
                write_points_txt(path, spots)
            files[fmt] = path
            rep.append(f"{label}: {path}")
        except Exception as e:  # jeden format nie psuje pozostałych
            rep.append(f"{label}: nie zapisano — {e}")
    rep.append(f"Czas: {time.time() - t0:.0f} s")
    report = "\n".join(rep)
    with open(os.path.splitext(out_dxf)[0] + "_raport.txt", "w", encoding="utf-8") as f:
        f.write(report + "\n")
    pr.sub(1.0, "Gotowe")
    return Result(out_dxf, dwg, len(spots), len(blds), report,
                  {"dtm": dtm, "spots": spots, "buildings": blds, "features": feats}, files)
