"""Transformacja z układu lokalnego skanera do PL-2000 / PL-EVRF2007-NH.

Model: Helmert 2D (obrót, przesunięcie, opcjonalnie skala) + przesunięcie wysokości.
Konwencja lokalna: x -> wschód, y -> północ. Wynik: kolumny (X=północ, Y=wschód, H).
"""
from dataclasses import dataclass
import math
import re
import numpy as np


@dataclass
class ControlPoint:
    name: str
    x_loc: float
    y_loc: float
    z_loc: float
    X: float  # północ
    Y: float  # wschód
    H: float


@dataclass
class Transform:
    a: float = 1.0
    b: float = 0.0
    tx: float = 0.0  # wschód
    ty: float = 0.0  # północ
    dz: float = 0.0

    def apply(self, xyz: np.ndarray) -> np.ndarray:
        x, y, z = xyz[:, 0], xyz[:, 1], xyz[:, 2]
        e = self.tx + self.a * x - self.b * y
        n = self.ty + self.b * x + self.a * y
        return np.column_stack([n, e, z + self.dz])

    @property
    def scale(self) -> float:
        return math.hypot(self.a, self.b)

    @property
    def rotation_deg(self) -> float:
        return math.degrees(math.atan2(self.b, self.a))


IDENTITY = Transform()


def _num(s: str) -> float:
    return float(s.replace(",", "."))


def load_control_points(path: str) -> list[ControlPoint]:
    """Plik tekstowy: nr x_lok y_lok z_lok X_2000 Y_2000 H (spacje, tab. lub ';')."""
    out = []
    with open(path, encoding="utf-8-sig") as f:
        for ln, line in enumerate(f, 1):
            line = line.split("#", 1)[0].strip()
            if not line:
                continue
            parts = [p for p in re.split(r"[;\t ]+", line) if p]
            if len(parts) != 7:
                raise ValueError(f"Linia {ln}: oczekiwano 7 pól "
                                 f"(nr x y z X Y H), jest {len(parts)}")
            try:
                vals = [_num(p) for p in parts[1:]]
            except ValueError:
                raise ValueError(f"Linia {ln}: niepoprawna liczba") from None
            out.append(ControlPoint(parts[0], *vals))
    return out


def fit_transform(pts: list[ControlPoint], fix_scale: bool = True):
    """Zwraca (Transform, odchyłki [(nazwa, dXY, dH, dX, dY)], m0_XY)."""
    if len(pts) < 3:
        raise ValueError("Potrzeba co najmniej 3 punktów dostosowania "
                         f"(podano {len(pts)}).")
    x = np.array([p.x_loc for p in pts]); y = np.array([p.y_loc for p in pts])
    z = np.array([p.z_loc for p in pts])
    E = np.array([p.Y for p in pts]); N = np.array([p.X for p in pts])
    H = np.array([p.H for p in pts])
    if np.ptp(x) < 1e-3 and np.ptp(y) < 1e-3:
        raise ValueError("Punkty dostosowania mają te same współrzędne lokalne.")
    # centrowanie dla stabilności numerycznej
    xc, yc, Ec, Nc = x.mean(), y.mean(), E.mean(), N.mean()
    dx, dy, dE, dN = x - xc, y - yc, E - Ec, N - Nc
    A = np.zeros((2 * len(pts), 2))
    A[0::2, 0], A[0::2, 1] = dx, -dy
    A[1::2, 0], A[1::2, 1] = dy, dx
    L = np.empty(2 * len(pts)); L[0::2], L[1::2] = dE, dN
    (a, b), *_ = np.linalg.lstsq(A, L, rcond=None)
    if fix_scale:
        s = math.hypot(a, b)
        if s < 1e-12:
            raise ValueError("Nie da się wyznaczyć transformacji.")
        a, b = a / s, b / s
    tx = Ec - (a * xc - b * yc)
    ty = Nc - (b * xc + a * yc)
    dz = float(np.mean(H - z))
    t = Transform(float(a), float(b), float(tx), float(ty), dz)
    out = t.apply(np.column_stack([x, y, z]))
    rX, rY, rH = N - out[:, 0], E - out[:, 1], H - out[:, 2]
    res = [(p.name, float(math.hypot(rx, ry)), float(rh), float(rx), float(ry))
           for p, rx, ry, rh in zip(pts, rX, rY, rH)]
    u = 3 if fix_scale else 4
    dof = 2 * len(pts) - u
    m0 = float(math.sqrt((rX @ rX + rY @ rY) / dof)) if dof > 0 else 0.0
    return t, res, m0


def save_control_points(path: str, pts: list[ControlPoint]) -> None:
    """Zapis w formacie czytanym przez load_control_points."""
    with open(path, "w", encoding="utf-8") as f:
        f.write("# nr x_lok y_lok z_lok X_2000 Y_2000 H\n")
        for p in pts:
            f.write(f"{p.name} {p.x_loc:.3f} {p.y_loc:.3f} {p.z_loc:.3f} "
                    f"{p.X:.3f} {p.Y:.3f} {p.H:.3f}\n")
