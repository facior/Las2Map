# Zmiany (patchnotes)

Każda wersja ma tu swoją sekcję `## [x.y.z] - data`. Treść sekcji trafia do opisu wydania
na GitHubie i do okna aktualizacji w programie.

## [0.7.3] - 2026-12-17

### Poprawki
- Znaki drogowe nie są już rysowane jako słupy (na mapie zasadniczej ich nie ma);
  raport podaje, ile pominięto.
- Rynny i ościeża urwane pod balkonem, gzymsem czy okapem nie są już słupami ani
  drzewami.
- Raport ostrzega, gdy skan zrobiono z wnętrza budynku: obrys przebiega wtedy po
  wewnętrznej stronie ścian, a rzeczywisty jest większy o grubość muru.

## [0.7.2] - 2026-12-16

### Jakość szkicu
- Program dopasowuje obrysy do punktów dolnej części elewacji tam, gdzie skan
  pokazuje wystarczająco długi, pionowy fragment ściany.
- Na gęsto pomierzonych pasach terenu między węzłami siatki pojawiają się
  dodatkowe pikiety. Wysokości na zboczach uwzględniają lokalne nachylenie.
- Program sprawdza sześć położeń opisu wysokości, żeby ograniczyć kolizje
  z obrysami, liniami, symbolami i innymi opisami.
- Podgląd i mapa pomijają punkty oznaczone w LAS jako wyłączone lub szum
  (klasy 7 i 18). Raport podaje ich liczbę i ostrzega, gdy nie ma pikiet.

## [0.7.1] - 2026-12-14

### Poprawki
- Budynki nie są już sklejane z drzewami i podwórzem w jeden obrys, a domy połączone
  garażami dostają osobne obrysy (podział po wysokości).
- Budynek, którego jednej ściany skaner nie widział, dostaje zamknięty obrys; brakująca
  ściana jest poprowadzona prosto i wymaga sprawdzenia.
- Budynki o kątach innych niż proste nie są już na siłę prostowane (przesunięcie
  obrysu najwyżej 0,5 m).
- Rynny, pilastry i krawędzie elewacji nie są już rysowane jako drzewa.
- Duże drzewa z zasłoniętym pniem są wykrywane po koronie (położenie przybliżone;
  ich liczba jest w raporcie).
- Latarnie i inne słupy zasłonięte do połowy przez zaparkowane auta są wykrywane,
  a latarnie z wysięgnikiem nie są już mylone z drzewami.
- Gałęzie i żywopłoty nie są rysowane jako ściany budynków.
- Większość pikiet z wnętrz budynków, które skaner złapał przez okna, jest usuwana.

## [0.7.0] - 2026-12-10

### Nowe
- Zapis DWG bez instalowania czegokolwiek: program ma wbudowany konwerter z GNU
  LibreDWG (format DWG 2018, otwierany w AutoCAD, BricsCAD, ZWCAD). ODA File Converter
  jest teraz opcjonalny — jeśli go wskażesz lub jest zainstalowany, program użyje jego.
- W raporcie widać, którym konwerterem powstał DWG.

### Poprawki
- Czarne warstwy (budynki, pikiety, ogrodzenia…) mają kolor 7 zamiast koloru RGB 0,0,0.
  Na ciemnym tle w AutoCAD linie były niewidoczne; teraz na ekranie dopasowują się
  do tła, a na wydruku są czarne.

## [0.6.4] - 2026-12-10

### Poprawki
- Sprawdzanie i pobieranie aktualizacji kończyło się błędem „CERTIFICATE_VERIFY_FAILED”
  na części komputerów. Program sprawdza teraz certyfikaty HTTPS magazynem Windows,
  tak jak przeglądarka (uznaje też certyfikaty antywirusa i sieci firmowej).
- `las2map-cli.exe --sprawdz-aktualizacje` — pokazuje, czy program łączy się z GitHubem
  i jaka jest najnowsza wersja (pomoc przy problemach z siecią).

## [0.6.3] - 2026-12-10

### Poprawki
- Sprawdzanie aktualizacji działa także wtedy, gdy GitHub ogranicza zapytania
  (60 na godzinę z jednego adresu — np. wiele komputerów w jednej sieci) albo sieć
  blokuje jego API: program sprawdza wtedy zwykłą stronę github.com.
- Gdy sprawdzenie się nie uda, komunikat podaje prawdziwą przyczynę i link do ręcznego
  pobrania; przyczyna trafia też do `%LOCALAPPDATA%\Las2Map\aktualizacja.log`.
- Dłuższy czas oczekiwania na odpowiedź GitHuba (wolne łącza).

## [0.6.2] - 2026-12-10

### Poprawki
- Program zainstalowany instalatorem 0.6.1 nie generował mapy (błąd „Errno 2 … 
  _internal\lasmap\standard_mapa_zasadnicza.json”): instalator pomijał domyślny plik
  standardu. Aktualizacja do 0.6.2 go przywraca; Twój plik standardu obok programu
  zostaje bez zmian.
- `las2map-cli.exe` nie przerywa pracy przy wypisywaniu raportu z polskimi znakami,
  gdy konsola ich nie obsługuje (np. angielski Windows z przekierowaniem wyjścia).
- Każde wydanie przed publikacją jest instalowane na próbę i generuje mapę testową.

## [0.6.1] - 2026-12-10

### Nowe
- Program nazywa się teraz **Las2Map** (tak jak repozytorium): `Las2Map.exe`,
  `las2map-cli.exe`, paczki `Las2Map-…`. Ustawienia z wersji LasMap przechodzą same.
- Instalator `Las2Map-0.6.1-setup.exe`: instalacja jednym dwuklikiem w folderze
  użytkownika (bez uprawnień administratora), skrót w menu Start i na pulpicie,
  odinstalowanie w Ustawieniach Windows. Paczka ZIP zostaje jako wersja przenośna.
- Program zainstalowany instalatorem aktualizuje się nowym instalatorem — wersja
  w „Aplikacjach” Windows zgadza się po aktualizacji.

### Poprawki
- Aktualizacja z programu nie startowała (program się zamykał, a nowa wersja nie
  instalowała się). W wersji 0.6.0 pobierz 0.6.1 ręcznie z zakładki Releases — od 0.6.1
  aktualizacje działają same.

## [0.6.0] - 2026-12-10

### Nowe
- Program sam sprawdza przy starcie, czy na GitHubie jest nowsza wersja. Pokazuje listę
  zmian i po kliknięciu „Aktualizuj” pobiera ją, podmienia pliki i uruchamia się ponownie.
  Paczka jest sprawdzana sumą SHA-256. Zmieniony przez Ciebie plik
  `standard_mapa_zasadnicza.json` zostaje, nieruszany dostaje nową wersję.
- Menu „Pomoc”: O programie (wersja, autor, licencja, strona programu, użyte biblioteki),
  Sprawdź aktualizacje, wyłączenie sprawdzania przy starcie, Lista zmian, Licencja.
- Plik licencji `LICENSE.txt` i ta lista zmian w paczce programu.

### Poprawki
- Starszy plik standardu obok programu nie psuje zapisu, gdy nowa wersja dodaje
  w nim ustawienia — brakujące biorą się z domyślnego.

## [0.5.0] - 2026-12-10

### Nowe
- Zapis do **DGN** (MicroStation, format V7). Warstwy są zapisywane jako poziomy 1–63,
  ich spis trafia do pliku `_poziomy_dgn.txt`.

## [0.4.0] - 2026-12-09

### Nowe
- Wygląd mapy według załącznika nr 4 do rozporządzenia w sprawie BDOT500 i mapy
  zasadniczej (Dz.U. 2021 poz. 1385): znaki, kolory i grubości linii dla pikiet,
  budynków, drzew, słupów, ogrodzeń, krawężników i skarp.
- Opis budynku: „?” (rodzaj do uzupełnienia) i szacowana liczba kondygnacji.
- Ramka z krzyżami siatki co 10 cm, opisy współrzędnych, skala, godło arkusza 1:500
  i objaśnienia znaków.

### Zmiany
- Warstwy mają nazwy z kodami obiektów, np. `OTBU_budynek`, `OTZL_drzewo`.
- Z rysunku zniknął roboczy napis „do weryfikacji”.

## [0.3.0] - 2026-12-09

### Nowe
- Wybór formatów zapisu: DWG, PDF w skali mapy, PNG, GeoJSON, TXT pikiet (DXF zawsze).
- Zakładka „Mapa” z podglądem zapisanego rysunku i przycisk „Pokaż pliki”.

## [0.2.0] - 2026-12-09

### Nowe
- Wskazywanie punktów dostosowania myszą na podglądzie chmury.
- Drzewa, słupy, ogrodzenia, ściany budynków, krawężniki i skarpy.
- Wersja exe z ikoną — bez instalowania Pythona.

## [0.1.0] - 2026-12-09

### Nowe
- Pierwsza wersja: chmura LAS/LAZ → pikiety i obrysy budynków w DXF (oraz DWG przez
  ODA File Converter), transformacja do PL-2000 z punktów dostosowania, okno programu
  i wiersz poleceń.
