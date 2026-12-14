"""Parametry przetwarzania (wartości domyślne wg projektu)."""
from dataclasses import dataclass, fields, asdict


@dataclass
class Params:
    voxel: float = 0.05          # przerzedzanie [m]
    dtm_cell: float = 0.25       # oczko NMT [m]
    spot_grid: float = 10.0      # oczko siatki pikiet [m]
    tin_tol: float = 0.25        # tolerancja uproszczenia TIN [m]
    spot_min_dist: float = 5.0   # min. odstęp pikiet [m]
    bld_min_h: float = 2.0       # min. wysokość nad gruntem dla budynków [m]
    bld_min_area: float = 10.0   # min. pole budynku [m2]
    bld_low_h: float = 4.0       # niższe części budynku (garaże) dostają osobny obrys [m]
    bld_dp: float = 0.15         # tolerancja Douglasa-Peuckera [m]
    bld_ortho_deg: float = 10.0  # próg przyciągania do kątów prostych [deg]
    bld_rect_min: float = 0.6    # min. prostokątność (pole / pole MBR)
    bld_wall_min: float = 0.3    # min. część obwodu ze ścianą (odrzuca korony drzew)
    bld_ortho_min: float = 0.7   # min. część obwodu z krawędzi pod kątem prostym
    stem_lo: float = 1.0         # przekrój pni: od [m nad gruntem]
    stem_hi: float = 1.6         # przekrój pni: do [m]
    tree_crown_min: int = 100    # min. liczba punktów korony (drzewo vs słup)
    crown_min_r: float = 1.5     # drzewo bez widocznego pnia: min. promień korony [m]
    crown_min_h: float = 4.0     # drzewo bez widocznego pnia: min. wysokość [m]
    pole_max_r: float = 0.25     # maks. promień słupa [m]
    fence_min_len: float = 2.0   # min. długość odcinka ogrodzenia [m]
    fence_min_h: float = 0.4     # min. pionowa rozpiętość ogrodzenia w komórce [m]
    kerb_cell: float = 0.1       # oczko gęstego modelu gruntu do krawężników [m]
    kerb_min: float = 0.06       # min. wysokość krawężnika [m]
    kerb_max: float = 0.30       # maks. wysokość krawężnika [m]
    kerb_min_len: float = 3.0    # min. długość krawężnika [m]
    slope_min_deg: float = 20.0  # min. nachylenie skarpy [deg]
    slope_min_h: float = 0.5     # min. różnica wysokości skarpy [m]
    slope_min_area: float = 5.0  # min. pole skarpy [m2]
    slope_hachure_mm: float = 2.0  # odstęp kresek skarpy na rysunku [mm]
    scale: int = 500             # skala rysunku 1:scale
    tf_warn: float = 0.05        # próg ostrzeżenia odchyłki transformacji [m]
    chunk: int = 5_000_000       # punktów na kawałek odczytu
    csf_cloth: float = 0.5       # rozdzielczość tkaniny CSF [m]
    csf_rigid: int = 2           # sztywność CSF (1 strome, 2 średnie, 3 płaskie)
    csf_thresh: float = 0.15     # próg klasyfikacji CSF [m]

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Params":
        names = {f.name: f.type for f in fields(cls)}
        out = cls()
        for k, v in d.items():
            if k in names:
                setattr(out, k, type(getattr(out, k))(v))
        return out
