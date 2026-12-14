"""Podział punktów nad gruntem na ściany i zieleń.

W kostkach 0,5 m sprawdzamy kształt chmury: ściana to cienka pionowa płaszczyzna
o tym samym kierunku co sąsiednie kostki, korona drzewa — punkty rozproszone
albo płaszczyzny ustawione w przypadkowych kierunkach.
"""
from dataclasses import dataclass
import numpy as np
from scipy import ndimage

from .ground import Grid

CELL = 0.5          # [m] bok kostki i oczko siatki
MIN_HAG = 2.0       # [m] niżej stoją auta, ogrodzenia, krzewy
MIN_PTS = 8         # min. punktów w kostce, żeby ocenić kształt
FLAT_STD = 0.045    # [m] grubość płaszczyzny
LOOSE_STD = 0.07    # [m] od tej grubości kostka jest „rozproszona”
EIGHT = np.ones((3, 3), bool)
MIN_WALL = 2.0      # [m] min. długość ściany
TALL_VOXELS = 4     # kostek ściany w pionie: elewacja, nie mur ogrodowy


@dataclass
class Structure:
    x0: float
    y0: float
    cell: float
    wall: np.ndarray     # [ny, nx] bool — pionowa płaszczyzna
    facade: np.ndarray   # [ny, nx] bool — wysoka ściana (elewacja)
    veg: np.ndarray      # [ny, nx] bool — zieleń wysoka
    roof: np.ndarray     # [ny, nx] bool — pozioma płaszczyzna (dach)
    sparse: np.ndarray   # [ny, nx] bool — za mało punktów, żeby ocenić kształt
    top: np.ndarray      # [ny, nx] najwyższy punkt nad gruntem [m], 0 = brak

    def at(self, grid: np.ndarray, xy: np.ndarray) -> np.ndarray:
        """Wartości siatki w punktach; poza siatką False/0."""
        xy = np.asarray(xy, float).reshape(-1, 2)
        i = np.floor((xy[:, 0] - self.x0) / self.cell).astype(np.int64)
        j = np.floor((xy[:, 1] - self.y0) / self.cell).astype(np.int64)
        ok = (i >= 0) & (j >= 0) & (i < grid.shape[1]) & (j < grid.shape[0])
        out = np.zeros(len(xy), grid.dtype)
        out[ok] = grid[j[ok], i[ok]]
        return out


def analyse(ng: np.ndarray, hag: np.ndarray, extent: Grid) -> Structure:
    """ng: punkty nie-gruntu, hag: ich wysokość nad gruntem, extent: NMT (zasięg)."""
    ny = int(np.ceil(extent.shape[0] * extent.cell / CELL)) + 1
    nx = int(np.ceil(extent.shape[1] * extent.cell / CELL)) + 1
    none = np.zeros((ny, nx), bool)
    st = Structure(extent.x0, extent.y0, CELL, none, none.copy(), none.copy(),
                   none.copy(), none.copy(), np.zeros((ny, nx)))
    i = np.floor((ng[:, 0] - st.x0) / CELL)
    j = np.floor((ng[:, 1] - st.y0) / CELL)
    ok = (hag >= MIN_HAG) & (hag < 60) & (i >= 0) & (j >= 0) & (i < nx) & (j < ny)
    if not ok.any():
        return st
    pts, h = ng[ok], hag[ok]
    col = j[ok].astype(np.int64) * nx + i[ok].astype(np.int64)
    np.maximum.at(st.top.reshape(-1), col, h)
    # pion liczony od wspólnego poziomu, nie od NMT: ten pod budynkami jest niepewny
    k = np.floor((pts[:, 2] - pts[:, 2].min()) / CELL).astype(np.int64)
    u, inv, cnt = np.unique(col * (k.max() + 1) + k, return_inverse=True, return_counts=True)
    inv = inv.ravel()
    rel = pts - pts.mean(axis=0)
    mean = np.stack([np.bincount(inv, rel[:, a]) for a in range(3)], 1) / cnt[:, None]
    r = rel - mean[inv]
    cov = np.empty((len(u), 3, 3))
    for a in range(3):
        for b in range(a, 3):
            cov[:, a, b] = cov[:, b, a] = np.bincount(inv, r[:, a] * r[:, b]) / cnt
    w, v = np.linalg.eigh(cov)
    s = np.sqrt(np.maximum(w, 0))
    normal = v[:, :, 0]
    good = cnt >= MIN_PTS
    flat = good & (s[:, 0] < FLAT_STD) & (s[:, 1] > 0.07) & (np.abs(normal[:, 2]) < 0.3)
    roof = good & (s[:, 0] < FLAT_STD) & (s[:, 1] > 0.07) & (np.abs(normal[:, 2]) > 0.8)
    loose = good & (s[:, 0] >= LOOSE_STD)
    cell = u // (k.max() + 1)

    def grid(sel, weights=None):
        return np.bincount(cell[sel], None if weights is None else weights[sel],
                           minlength=ny * nx).reshape(ny, nx).astype(float)

    def near(g):                                    # suma w otoczeniu 2,5 x 2,5 m
        return ndimage.uniform_filter(g, 5, mode="constant") * 25
    # kąt x4: ściany prostopadłe (narożnik) też są zgodne
    ang = 4 * np.arctan2(normal[:, 1], normal[:, 0])
    n_flat, n_loose = grid(flat), grid(loose)
    F, L = near(n_flat), near(n_loose)
    agree = np.hypot(near(grid(flat, np.cos(ang))), near(grid(flat, np.sin(ang))))
    chaos = L + np.maximum(F - agree, 0)
    occupied = st.top > 0
    st.sparse = occupied & (grid(good) < 0.5 * grid(np.ones(len(u), bool)))
    st.roof = grid(roof) > 0
    R = near(grid(roof))                            # płaskie dachy, daszki, balkony
    veg = occupied & (F + L >= 4) & (chaos > 0.5 * (F + L + R)) \
        & (L > 0.2 * (F + L + R))                   # okrągła baszta: kierunki różne, ale gładko
    # wąski pasek to daleka, zaszumiona ściana albo wysięgnik latarni, nie korona
    veg &= ndimage.binary_dilation(ndimage.binary_opening(ndimage.binary_closing(veg),
                                                          EIGHT))
    st.wall = (n_flat >= 2) & (n_flat >= n_loose) & ~veg
    # krótki element to gruby pień, słup ogłoszeniowy albo tablica, nie ściana
    lab, _ = ndimage.label(st.wall, EIGHT)
    for k, box in enumerate(ndimage.find_objects(lab), 1):
        if np.hypot(*(s.stop - s.start - 1 for s in box)) * CELL < MIN_WALL:
            st.wall[lab == k] = False
    st.facade = st.wall & (n_flat >= TALL_VOXELS)
    # rzadsze brzegi korony: zajęte komórki tuż przy zieleni, które nie są ścianą
    st.veg = veg | (occupied & ~st.wall & ndimage.binary_dilation(veg, iterations=2)
                    & ~ndimage.binary_dilation(st.facade))
    return st


def outdoor(ground_xy: np.ndarray, spots_xy: np.ndarray, st: Structure,
            reach: float = 40.0, rays: int = 72, min_share: float = 0.15) -> np.ndarray:
    """Czy punkt terenu leży po tej samej stronie elewacji co skanowany teren.

    Skaner łapie przez okna i bramy podłogi wnętrz. Punkt jest „na zewnątrz”, gdy
    należy do głównego, ciągłego obszaru gruntu albo widać z niego ten obszar.
    Próg jest niski celowo: odrzucamy tylko punkty prawie całkiem zasłonięte.
    """
    n = len(spots_xy)
    if n == 0 or len(ground_xy) == 0 or not st.facade.any():
        return np.ones(n, bool)
    ny, nx = st.wall.shape
    i = np.floor((ground_xy[:, 0] - st.x0) / st.cell).astype(np.int64)
    j = np.floor((ground_xy[:, 1] - st.y0) / st.cell).astype(np.int64)
    ok = (i >= 0) & (j >= 0) & (i < nx) & (j < ny)
    g = np.bincount(j[ok] * nx + i[ok], minlength=ny * nx).reshape(ny, nx) > 0
    barrier = ndimage.binary_closing(np.pad(st.facade, 4), np.ones((3, 3)), iterations=2)[4:-4, 4:-4]
    free_g = ndimage.binary_closing(g, iterations=1) & ~barrier
    # drzwi i okna to szczeliny w elewacji: główny teren musi się łączyć pasem
    # szerszym niż 2 m, dopiero potem wraca do samej ściany
    core = free_g & (ndimage.distance_transform_edt(~barrier) * st.cell > 1.0)
    lab, m = ndimage.label(core)
    if m == 0:
        return np.ones(n, bool)
    main = lab == int(np.argmax(np.bincount(lab.ravel())[1:])) + 1
    main = ndimage.binary_dilation(main, iterations=2, mask=free_g)
    inside = st.at(main, spots_xy)
    step = st.cell / 2
    t = np.arange(step, reach, step)
    a = np.linspace(0, 2 * np.pi, rays, endpoint=False)
    out = inside.copy()
    for q in np.flatnonzero(~inside):
        xy = spots_xy[q] + t[None, :, None] * np.c_[np.cos(a), np.sin(a)][:, None, :]
        hit_w = st.at(barrier, xy).reshape(rays, -1)
        hit_m = st.at(main, xy).reshape(rays, -1)
        far = len(t) + 1
        dw = np.where(hit_w.any(1), hit_w.argmax(1), far)
        dm = np.where(hit_m.any(1), hit_m.argmax(1), far)
        free = (dm < dw).sum()
        # promienie, za którymi jest główny teren, ale zasłania go elewacja
        blocked = ((dw < dm) & (dm < far)).sum()
        out[q] = free + blocked == 0 or free >= min_share * (free + blocked)
    return out
