# Las2Map — chmura punktów (.las) → szkic mapy zasadniczej

Program dla geodetów. Z chmury punktów ze skanera naziemnego lub mobilnego robi
**szkic** mapy zasadniczej:

- przelicza chmurę z układu lokalnego skanera do PL-2000 (na punktach dostosowania),
- wydziela grunt (chmury nie muszą być sklasyfikowane),
- stawia **pikiety wysokościowe** — w siatce i w punktach charakterystycznych terenu,
- rysuje **obrysy budynków** z kątami prostymi i opisem kondygnacji,
- wykrywa **drzewa i słupy** (pionowy pień; drzewo ma koronę, słup nie),
- rysuje **ogrodzenia** (cienkie pionowe ściany 0,2–2,2 m nad terenem, z narożnikami),
- rysuje **krawężniki** (uskok terenu 6–30 cm, płasko po obu stronach),
- rysuje **skarpy** (nachylenie ≥ 20°, różnica wysokości ≥ 0,5 m): górna i dolna
  krawędź oraz kreski (co druga krótsza),
- rysuje znakami według rozporządzenia o mapie zasadniczej, z ramką, godłem i objaśnieniami,
- zapisuje **DXF** (zawsze) oraz do wyboru **DWG, DGN, PDF, PNG, GeoJSON** i listę pikiet **TXT**.

To szkic do poprawienia w CAD, a nie gotowa mapa do PODGiK. Uzbrojenia podziemnego,
atrybutów budynków itp. z chmury nie da się odczytać.

## Instalacja

Z zakładki **Releases** repozytorium
[Las2Map](https://github.com/facior/Las2Map/releases/latest) pobierz jeden z plików:

- **`Las2Map-<wersja>-setup.exe` (polecane)** — instalator. Dwuklik, akceptacja licencji
  i gotowe: program instaluje się w folderze użytkownika (bez uprawnień administratora),
  dostaje skrót w menu Start i opcjonalnie na pulpicie. Odinstalowanie: *Ustawienia →
  Aplikacje → Las2Map*. Windows może przy pierwszym uruchomieniu pokazać ostrzeżenie
  SmartScreen (instalator nie ma płatnego podpisu cyfrowego) — kliknij *Więcej informacji →
  Uruchom mimo to*.
- **`Las2Map-<wersja>.zip`** — wersja przenośna bez instalacji: rozpakuj w dowolnym
  miejscu (np. w `Dokumenty`, nie w `Program Files` — aktualizacja musi mieć prawo zapisu)
  i uruchom `Las2Map\Las2Map.exe`.

W folderze programu jest też `las2map-cli.exe` (wiersz poleceń, te same opcje co niżej)
i `standard_mapa_zasadnicza.json` — nazwy warstw zmienia się w nim, program używa
pliku leżącego obok exe. Nieoczekiwane błędy zapisują się w
`%LOCALAPPDATA%\Las2Map\blad.log`.

**Aktualizacje.** Przy starcie program sprawdza najnowsze wydanie na GitHubie. Gdy jest
nowsze, pokazuje listę zmian i po kliknięciu **Aktualizuj teraz** pobiera nową wersję (sprawdza
jej sumę SHA-256), zamyka się, instaluje ją i uruchamia ponownie — wersja z instalatora
przez nowy instalator, wersja przenośna przez podmianę plików. Zmieniony przez Ciebie
`standard_mapa_zasadnicza.json` zostaje; nieruszany dostaje nową wersję. Menu **Pomoc**:
Sprawdź aktualizacje, wyłączenie sprawdzania przy starcie, Lista zmian, Licencja,
O programie. Bez internetu program działa normalnie. Dziennik aktualizacji:
`%LOCALAPPDATA%\Las2Map\aktualizacja.log`.

## Użycie

DWG zapisuje wbudowany konwerter z GNU LibreDWG — nie trzeba niczego doinstalowywać.
Jeśli masz [ODA File Converter](https://www.opendesign.com/guestfiles/oda_file_converter),
program znajdzie go sam w `C:\Program Files\ODA\…` (albo wskaż ścieżkę w oknie)
i wtedy użyje jego. Uwaga: darmowy ODA File Converter jest według ODA tylko do użytku
niekomercyjnego.

**Okno:** uruchom `Las2Map.exe`. Wybierz chmurę — po kilku
do kilkudziesięciu sekundach w zakładce **Chmura (układ lokalny)** pojawi się widok z góry
(kolor = wysokość). Ewentualnie wskaż punkty dostosowania (niżej), kliknij **Generuj**.
Po zakończeniu w zakładce **Teren i obiekty** pojawi się podgląd (cieniowany teren, pikiety,
budynki), a po lewej raport.

**Formaty zapisu** (ramka „Zapisz mapę jako”; DXF powstaje zawsze, pozostałe z niego):

| Format | Plik | Do czego |
|---|---|---|
| DXF | `mapa.dxf` | CAD, C-Geo, EWMAPA |
| DWG | `mapa.dwg` | AutoCAD, BricsCAD, ZWCAD — format DWG 2018; zapis wbudowanym LibreDWG (albo ODA File Converter, jeśli wskazany) |
| PDF | `mapa.pdf` | wydruk w skali mapy (min. arkusz A4), ramka i opis: plik, skala, układ, data |
| PNG | `mapa.png` | obraz mapy (jak PDF) |
| DGN | `mapa.dgn` + `mapa_poziomy_dgn.txt` | MicroStation (format V7; otwiera się też w V8i/CONNECT). Warstwy są poziomami 1–63 — spis w pliku `_poziomy_dgn.txt` (V7 nie ma nazw poziomów). Kolory z tablicy domyślnej MicroStation (0 czarny/biały wg tła, 2 zielony), grubości jako wagi 0–3, skarpa stylem 2. Teksty bez polskich liter (V7 zapisuje je 8-bitowo), rysunek 2D — wysokość pikiety jest w opisie. Własne numery poziomów: sekcja `"dgn_levels": {"OTRN_pikieta": 5, …}` w standardzie |
| GeoJSON | `mapa.geojson` | QGIS / GIS; w PL-2000 z kodem EPSG strefy (2176–2179) |
| TXT | `mapa_pikiety.txt` | pikiety `nr X Y H`, do importu w programach geodezyjnych |

Po zakończeniu zakładka **Mapa** pokazuje zapisany plik DXF tak, jak wygląda w programie
CAD (kółko myszy — przybliżenie, przeciąganie — przesuwanie, **Cała mapa** — widok
całości). **Pokaż pliki** otwiera Eksplorator z zaznaczonym plikiem mapy.

**Wskazywanie punktów dostosowania w oknie:**

1. Kliknij **Wskaż na podglądzie** (kursor zmienia się w krzyżyk).
2. Przybliż kółkiem myszy i kliknij punkt o znanych współrzędnych, np. narożnik budynku.
   Program wpisze do tabeli współrzędne lokalne x, y i wysokość z gruntu przy tym miejscu.
3. Wpisz X, Y, H tego punktu w PL-2000 (z pomiaru GNSS / tachimetrem).
4. Powtórz dla co najmniej 3 punktów, najlepiej rozłożonych wokół obiektu.
   Od 3 pełnych punktów tabela na bieżąco pokazuje odchyłki dXY, dH i m0;
   odchyłki powyżej 0,05 m są na czerwono. Złe punkty zaznacz i **Usuń**.

Punkty są pamiętane osobno dla każdego pliku chmury. **Wczytaj…/Zapisz…** czyta i pisze
plik w formacie opisanym niżej; przy **Generuj** użyte punkty zapisują się też obok
wyniku jako `*_punkty.txt`. Dokładność wskazania zależy od przybliżenia i gęstości
podglądu (ok. 5–10 cm) — do szkicu wystarcza; przy dokładnych pracach wpisz współrzędne
lokalne odczytane np. w CloudCompare.

**Linia poleceń:**

```powershell
las2map-cli.exe "D:\pomiary\chmura.las" -o "D:\pomiary\mapa.dxf" --control punkty.txt --dwg
```

Formaty: `--format dgn,pdf,png,geojson,txt` (DXF zawsze; `dwg` albo `--dwg` — DWG).
Opcje: `--voxel 0.05` (przerzedzenie), `--spot-grid 10` (oczko pikiet), `--tin-tol 0.25`
(dokładność pikiet charakterystycznych), `--bld-min-h 2` (min. wysokość budynku),
`--scale 500`, `--oda ŚCIEŻKA` (DWG przez ODA zamiast LibreDWG), `--standard własny.json`.

Obok DXF zapisuje się raport `*_raport.txt` (liczby obiektów, odchyłki transformacji).

### Jak sprawdzić wynik

- **Dane wejściowe.** Podgląd i mapa pomijają klasy szumu 7 i 18 oraz punkty
  z flagą `withheld`. Pozostałe punkty przechodzą klasyfikację gruntu w programie.
  Raport podaje liczbę pominiętych punktów przed przerzedzeniem.
- **Wysokości.** Pikieta potrzebuje co najmniej trzech punktów gruntu w promieniu
  0,5 m, w tym jednego do 0,4 m. Na równym zboczu program dopasowuje lokalną
  płaszczyznę. Przy nierównościach korzysta z mediany najbliższych pomiarów.
  Na dobrze pomierzonym terenie dodatkowe pikiety wypełniają luki między węzłami
  siatki, np. na wąskiej ulicy. W raporcie znajdziesz ich liczbę.
- **Budynki.** Program szuka pionowych fragmentów elewacji na wysokości
  0,45–2,45 m nad terenem. Może skorygować obrys o maksymalnie 0,5 m względem
  wstępnego obrysu po prostowaniu. Ta granica nie określa dokładności mapy.
  Szczególnie sprawdź ściany zasłonięte i wspólne ściany sąsiednich brył.
- **Czytelność.** Położenie tekstu wysokości zależy od sąsiednich obiektów.
  Położenie samej pikiety pozostaje takie samo. W gęstej zabudowie opisy
  mogą wciąż wymagać przesunięcia w CAD.

## Punkty dostosowania (transformacja do PL-2000)

Plik tekstowy (do wiersza poleceń `--control` albo **Wczytaj…** w oknie), jeden punkt w linii — współrzędne lokalne z chmury i te same punkty w PL-2000:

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

Znaki, kolory i grubości linii są wg **załącznika nr 4 do rozporządzenia MRPiT z 23 lipca
2021 r. w sprawie BDOT500 i mapy zasadniczej (Dz.U. 2021 poz. 1385)**, zdefiniowane dla
skali 1:500. W innych skalach znaki są pomniejszane o 25%, a linie 0,5 → 0,35 mm
i 0,35 → 0,25 mm, jak każe rozporządzenie. Wszystko jest w
pliku `standard_mapa_zasadnicza.json` obok `Las2Map.exe` i można to zmienić bez programowania (np. nazwy
warstw pod C-Geo czy EWMAPA).

| Obiekt (kod) | Warstwa | Znak |
|---|---|---|
| Pikieta naturalna (OTRN) | `OTRN_pikieta`, opis `OTRN_pikieta_opis` | kropka 0,18 mm, wysokość w Z; opis 1,5 mm, 2 miejsca po przecinku |
| Budynek (OTBU) | `OTBU_budynek`, opis `OTBU_budynek_opis` | obrys 0,5 mm; opis 2,0 mm: rodzaj budynku + numer najwyższej kondygnacji nadziemnej |
| Kontur budynku bez zamkniętego obrysu | `OTBU_kontur_otwarty` | linia 0,5 mm u podstawy elewacji — do domknięcia |
| Drzewo liściaste (OTZL) | `OTZL_drzewo` | znak „listków” w kolorze RGB 0,128,0, linia 0,18 mm |
| Słup przewodów napowietrznych (SUPP) | `SUPP_slup` | okrąg 1,0 mm, 0,18 mm |
| Ogrodzenie trwałe (OTOO) | `OTOO_ogrodzenie` | linia 0,35 mm, kropki 0,7 mm na końcach i co 15 mm |
| Krawężnik (OTKK) | `OTKK_kraweznik` | linia 0,25 mm |
| Skarpa nieumocniona (OTRK) | `OTRK_skarpa`, kreski `OTRK_skarpa_kreski` | krawędzie kreskowane 2,0/1,0 mm; kreski co połowę średniej szerokości zbocza, na przemian długie i krótkie (do połowy) |

**Ramka i opisy.** Treść jest w ramce z krzyżami siatki kwadratów co 10 cm na papierze
(50 m w 1:500) i opisem współrzędnych na brzegach. Nad ramką: skala i godło arkusza 1:500
(lub kilku arkuszy, które obszar przecina), pod ramką: układ współrzędnych i źródło danych,
z prawej: objaśnienia znaków, które wystąpiły na mapie. Godło liczy się wg § 19
rozporządzenia RM z 15.10.2012 (Dz.U. 2012 poz. 1247): arkusz 1:500 ma 250 m (X) na
400 m (Y), np. `6.199.26.08.1.1`. Bez punktów dostosowania (układ lokalny) godła nie ma.
Rozporządzenie nie określa wyglądu ramki ani krzyży — to przyjęta tu konwencja
(warstwy `RAMKA`, `RAMKA_siatka`, `RAMKA_opis`, `LEGENDA`); wyłącza się ją w standardzie
(`"ramka": {"enabled": false}`).

**Czego nie da się odczytać z chmury** (geodeta uzupełnia w CAD):
- rodzaj budynku (litera w opisie, np. „m” mieszkalny) — w jego miejscu jest „?”;
  liczba kondygnacji to szacunek z wysokości dachu (3 m na kondygnację);
- rodzaj drzewa (liściaste/iglaste) — wszystkie jako liściaste;
- rodzaj słupa (oświetleniowy, energetyczny…) — wszystkie jako słup przewodów;
- pikieta sztuczna/naturalna (nawierzchnia) — wszystkie jako naturalne;
- działki, adresy, uzbrojenie podziemne.

Starsze własne pliki standardu bez nowych sekcji działają — brakujące sekcje biorą się
z pliku domyślnego.

## Ograniczenia

- Budynki rozpoznawane są po punktach ≥ 2 m nad terenem. Wiaty, maszyny i gęsta zieleń
  mogą dać fałszywy budynek — każdy wynik wymaga sprawdzenia.
- Gdy skaner widział trzy ściany, czwarta jest poprowadzona prosto między końcami
  bocznych: prawdziwa może leżeć dalej. Gdy widać mniej niż połowę obwodu, zostają same
  linie ścian. Części niższe niż 4 m (garaże) dostają osobny obrys.
- Gdy chmura obejmuje wnętrze budynku, podłoga wygląda jak grunt — pikiety wewnątrz
  obrysów budynków są usuwane. Skan zrobiony w całości od środka daje obrys po
  wewnętrznej stronie ścian (raport ostrzega): rzeczywisty obrys jest większy o grubość
  muru, a ściany działowe dzielą budynek na kilka obrysów.
- Drzewa i słupy: najpierw obiekty z widocznym pniem na wysokości 1,0–1,6 m nad terenem.
  Drzewo z zasłoniętym pniem program stawia w środku korony (położenie przybliżone),
  a zwarte grupy drzew może pokazać jako jedno lub kilka. Znaki drogowe (słupek niższy
  niż 5 m z płaską tablicą) są pomijane — nie ma ich na mapie zasadniczej; raport podaje
  ich liczbę. Znak na latarni nie jest osobnym obiektem. Trzon urwany pod balkonem,
  gzymsem czy okapem (rynna, ościeże) nie jest słupem.
  Słupy przy samej ścianie budynku (< 0,5 m) są pomijane.
  Typ słupa (oświetleniowy, energetyczny…) i gatunek drzewa trzeba ustalić samemu.
- Ogrodzenia: odrzucane są linie z zajętym pasem obok (boki samochodów, krzewy,
  żywopłoty) — ogrodzenie tuż przy zaparkowanym aucie może zostać pominięte.
  Murki i ściany oporowe do 2,2 m też trafiają na warstwę ogrodzeń. Ściana, która ciągnie
  się wyżej niż 2,5 m, trafia na `OTBU_kontur_otwarty` (elewacja budynku).
- Krawężniki: wykrywane w miejscach z gęstym gruntem w chmurze; schody i progi
  dają podobny uskok — wymagają przejrzenia.
- Skarpy i krawężniki wykrywane są tylko tam, gdzie punkty gruntu leżą gęsto. Daleko od
  stanowisk skanera (pojedyncze punkty) teren jest zgadywany i nic tam nie powstaje.
- Ściany budynków bez zamkniętego obrysu (`OTBU_kontur_otwarty`): budynek widziany tylko
  z jednej strony — trzeba go dorysować z innych źródeł.
- Nagłówkowi pliku LAS program nie ufa (bywa wyzerowany) — zasięg liczy z punktów.

## Autor i licencja

Autor: **Łukasz Kubieniec** ([@facior](https://github.com/facior)).

Wszelkie prawa zastrzeżone — patrz [LICENSE](LICENSE). Kod jest publicznie widoczny,
ale to nie jest licencja open source: wolno instalować i używać wydanych wersji,
nie wolno bez zgody kopiować, zmieniać ani rozpowszechniać.
