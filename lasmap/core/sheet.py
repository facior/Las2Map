"""Podział na arkusze w układzie PL-2000 i godła arkuszy 1:500.

Rozporządzenie RM z 15.10.2012 (Dz.U. 2012 poz. 1247) § 19:
- arkusz 1:10 000 ma 5 km (X, północ) na 8 km (Y, wschód); godło: strefa.wiersz.kolumna,
  wiersz = int((X_km - 4920) / 5), kolumna = int((Y_km bez cyfry strefy - 332) / 8);
- 1:10 000 dzieli się na 25 arkuszy 1:2000 (5 w rzędzie, 01–25), te na 4 arkusze 1:1000,
  te na 4 arkusze 1:500 (po 2 w rzędzie, 1–4), numeracja od lewego górnego rogu wierszami.
Arkusz 1:500 ma więc 250 m (X) na 400 m (Y).
"""
import math

SHEET_500 = (250.0, 400.0)          # (wysokość wzdłuż X, szerokość wzdłuż Y) [m]


def godlo_500(X: float, Y: float):
    """Godło arkusza 1:500 zawierającego punkt (X północ, Y wschód) albo None,
    gdy współrzędne nie są w PL-2000."""
    zone = int(Y // 1_000_000)
    if not 5 <= zone <= 8 or not 4_900_000 < X < 6_200_000:
        return None
    y = Y - zone * 1_000_000                       # [m] bez cyfry strefy
    row = int(math.floor((X / 1000 - 4920) / 5))
    col = int(math.floor((y / 1000 - 332) / 8))
    top = (4920 + 5 * (row + 1)) * 1000.0           # górna krawędź arkusza 1:10 000
    left = (332 + 8 * col) * 1000.0
    num = []
    for h, w, n_in_row in ((1000.0, 1600.0, 5), (500.0, 800.0, 2), (250.0, 400.0, 2)):
        i = min(int((top - X) // h), n_in_row - 1)
        j = min(int((y - left) // w), n_in_row - 1)
        num.append(i * n_in_row + j + 1)
        top -= i * h
        left += j * w
    return f"{zone}.{row}.{col}.{num[0]:02d}.{num[1]}.{num[2]}"


def sheets_500(x_min: float, y_min: float, x_max: float, y_max: float, limit: int = 60):
    """Godła arkuszy 1:500 przecinających prostokąt (X północ, Y wschód),
    od lewego górnego. Pusta lista poza PL-2000."""
    if godlo_500(x_min, y_min) is None:
        return []
    zone = int(y_min // 1_000_000)
    h, w = SHEET_500
    oy = zone * 1_000_000 + 332_000.0              # siatka arkuszy zaczyna się w Y=332 km
    ox = 4_920_000.0
    i0, i1 = int((x_min - ox) // h), int((x_max - ox) // h)
    j0, j1 = int((y_min - oy) // w), int((y_max - oy) // w)
    out = []
    for i in range(i1, i0 - 1, -1):
        for j in range(j0, j1 + 1):
            out.append(godlo_500(ox + (i + 0.5) * h, oy + (j + 0.5) * w))
            if len(out) >= limit:
                return out
    return out
