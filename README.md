# LasMap — chmura punktów (.las) → szkic mapy zasadniczej (DXF/DWG)

Program dla geodetów. Z chmury punktów ze skanera naziemnego lub mobilnego robi
**szkic** mapy zasadniczej:

- przelicza chmurę z układu lokalnego skanera do PL-2000 (na punktach dostosowania),
- wydziela grunt (chmury nie muszą być sklasyfikowane),
- stawia **pikiety wysokościowe** — w siatce i w punktach charakterystycznych terenu,
- rysuje **obrysy budynków** z kątami prostymi (oznaczone „do weryfikacji”),
- zapisuje **DXF** (zawsze) i **DWG** (gdy zainstalowany darmowy ODA File Converter).

To szkic do poprawienia w CAD, a nie gotowa mapa do PODGiK. Uzbrojenia podziemnego,
atrybutów budynków itp. z chmury nie da się odczytać.

## Instalacja

Python 3.12 (Windows):

```powershell
python -m pip install -r requirements.txt
```

Do zapisu DWG: zainstaluj [ODA File Converter](https://www.opendesign.com/guestfiles/oda_file_converter)
(darmowy). Program znajdzie go sam w `C:\Program Files\ODA\…`, albo wskaż ścieżkę w oknie.

## Użycie

**Okno:** dwuklik `run_gui.pyw` (albo `python run_gui.pyw`). Wybierz chmurę, ewentualnie
plik punktów dostosowania, kliknij **Generuj**. Po zakończeniu po prawej pojawi się
podgląd (cieniowany teren, pikiety, budynki), a po lewej raport.

**Linia poleceń:**

```powershell
python -m lasmap "D:\pomiary\chmura.las" -o "D:\pomiary\mapa.dxf" --control punkty.txt --dwg
```

Opcje: `--voxel 0.05` (przerzedzenie), `--spot-grid 10` (oczko pikiet), `--tin-tol 0.10`
(dokładność pikiet charakterystycznych), `--bld-min-h 2` (min. wysokość budynku),
`--scale 500`, `--oda ŚCIEŻKA`, `--standard własny.json`.

Obok DXF zapisuje się raport `*_raport.txt` (liczby obiektów, odchyłki transformacji).

## Punkty dostosowania (transformacja do PL-2000)

Plik tekstowy, jeden punkt w linii — współrzędne lokalne z chmury i te same punkty w PL-2000:

```
# nr   x_lok    y_lok    z_lok    X_2000       Y_2000       H
T1     -12.345  4.210    0.512    5523456.789  6512345.678  101.234
T2     35.010   -8.330   0.488    5523441.002  6512390.115  101.210
T3     10.500   60.020   0.950    5523502.330  6512372.900  101.655
```

Separator: spacja, tabulator albo `;`. Przecinek dziesiętny też jest akceptowany.
Min. 3 punkty. X = północ, Y = wschód (jak w PL-2000). Model: obrót + przesunięcie
(skala = 1) + przesunięcie wysokości. Raport pokazuje odchyłki na każdym punkcie;
przekroczenie 0,05 m jest oznaczone.

Bez pliku punktów współrzędne zostają takie jak w chmurze (raport ostrzega, jeśli
wyglądają na układ lokalny).

## Warstwy i znaki

Nazwy warstw, kolory, rozmiary tekstów i znaków są w
`lasmap/standard_mapa_zasadnicza.json` — można je zmienić bez programowania.
**Domyślne nazwy warstw wymagają sprawdzenia** z załącznikami rozporządzenia w sprawie
BDOT500 i mapy zasadniczej oraz z tym, czego oczekuje Wasz program (C-Geo, EWMAPA…).

| Obiekt | Warstwa | Zawartość |
|---|---|---|
| Pikieta | `PIKIETY` | blok `PIKIETA` z wysokością w Z |
| Opis pikiety | `PIKIETY_OPIS` | tekst, 2 miejsca po przecinku |
| Budynek | `BUBD` | zamknięta polilinia |
| Uwagi | `DO_WERYFIKACJI` | napis „do weryfikacji” w budynku |

## Ograniczenia

- Budynki rozpoznawane są po punktach ≥ 2 m nad terenem. Duże drzewa, wiaty, maszyny
  mogą dać fałszywy budynek — dlatego wszystko jest „do weryfikacji”.
- Gdy chmura obejmuje wnętrze budynku, podłoga wygląda jak grunt — pikiety wewnątrz
  obrysów budynków są usuwane.
- Nagłówkowi pliku LAS program nie ufa (bywa wyzerowany) — zasięg liczy z punktów.

## Testy

```powershell
python -m pytest -q
```
