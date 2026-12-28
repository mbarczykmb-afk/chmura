# 📱 Katalogator na telefon

Jedna aplikacja na Androida (`pl.katalogator.telefon`; Kotlin, Jetpack Compose). Ekran startowy prowadzi do Przeglądarki, Podróży, Dograj, Mojej Madery i Mojej Majorki. Do wersji 0.x były to trzy osobne aplikacje.

- `telefon/`: ekran startowy, połączenie z komputerem, strony Katalogatora w zakładkach, Dograj, wysyłanie, aktualizacje.
- `wyspy/`: biblioteka z obiema wyspami. Różnice między nimi (dane, kolory, krój pisma) opisuje `Wyspa.kt`, a dane leżą w `wyspy/src/main/assets/<wyspa>`.

Ikona: `narzedzia/ikona.py` w głównym folderze robi z jednego rysunku ikony programu i aplikacji.

## Moja Madera i Moja Majorka

| Zakładka | Co pokazuje | Skąd |
|---|---|---|
| Szlaki | Madera: 42 oficjalne PR ze statusem IFCN. Majorka: 31 tras pieszych i 12 trailowych | w aplikacji; status prosto ze strony IFCN |
| Przebyte | szlaki rozpoznane ze śladów GPS, prawdopodobne i oznaczone ręcznie | Katalogator → Podróże |
| Zdjęcia | mapa zdjęć i filmów z Madery | Katalogator → Przeglądarka |
| Odkryj: ciekawe miejsca | historia, przyroda, ciekawostki, widoki | w aplikacji, opisy własne |
| Odkryj: przewodnik | levady, veredy, miradouro, kawiarnie, restauracje… | przewodnik PDF użytkownika, czytany przez Katalogator |

**W repozytorium nie ma żadnych danych osobistych ani treści przewodnika.** Ślady szlaków: © autorzy OpenStreetMap (ODbL), przez waymarkedtrails.org i Overture Maps; trasy na Majorce wyznaczyły skrypty z `narzedzia/majorka`. Kroje pisma na licencji OFL (`licencje/`). Opisy szlaków są własne.

## Strony Katalogatora i Dograj (`telefon/`)
**Przeglądarka** i **Podróże** to strony samego Katalogatora, więc mają te same funkcje i dane co na komputerze; **Dograj** jest natywna: szybki skan nowych plików na komputerze i wysyłanie zdjęć z telefonu (oryginały, z GPS). Podróże wymagają Katalogatora 1.66 i zgody: Podróże → Dane i zdjęcia → „Pokazuj Podróże na telefonie”. Test z działającym programem: zmienne `KATALOGATOR_TEST` (adres) i `KATALOGATOR_JPG`.

## Zmiany na telefonie i na komputerze razem
Zakładki Moja Madera i Moja Majorka w Katalogatorze (`katalogator/wyspa.py`, `katalogator/ui/wyspa`) pokazują to samo co aplikacje. Dane szlaków i miejsc są w dwóch miejscach: `wyspy/src/main/assets/<wyspa>` i `katalogator/dane/wyspy` (test pilnuje, że są jednakowe), a `Dopasowanie.kt` ma odpowiednik w `wyspa.py`, a `Planer` i `Wycieczki.kt` w `wycieczki.py`. Zmieniaj oba naraz. Oznaczenia, plan i wycieczki uzgadnia `/api/g/madera/stan`: wygrywa nowsza zmiana.

## Budowanie
`gradle :wyspy:testDebugUnitTest :telefon:testDebugUnitTest assembleDebug` (Gradle 9.9.4, JDK 17+, Android SDK 37.1). Wydanie podpisuje klucz ze zmiennych `MADERA_KLUCZ` i `MADERA_HASLO`; w GitHub Actions z sekretów `MADERA_KLUCZ_B64` i `MADERA_HASLO`.

Nowa wersja: podnieś `versionCode` i `versionName` w `telefon/build.gradle.kts` i dopisz na początku `telefon/src/main/assets/zmiany.json`, co się zmieniło. Z tego pliku biorą się opis wydania, powiadomienie w aplikacji i okno „Co nowego”.
