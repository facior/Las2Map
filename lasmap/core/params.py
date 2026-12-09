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
    bld_dp: float = 0.15         # tolerancja Douglasa-Peuckera [m]
    bld_ortho_deg: float = 10.0  # próg przyciągania do kątów prostych [deg]
    bld_rect_min: float = 0.6    # min. prostokątność (pole / pole MBR)
    bld_wall_min: float = 0.3    # min. część obwodu ze ścianą (odrzuca korony drzew)
    bld_ortho_min: float = 0.7   # min. część obwodu z krawędzi pod kątem prostym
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
