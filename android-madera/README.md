# 🌴 Moja Madera i Moja Majorka

Dwie osobne aplikacje na Androida (Kotlin, Jetpack Compose) ze wspólnym kodem: szlaki, plan dnia, ciekawe miejsca i historia własnych wędrówek. Różnice między wyspami są w `app/src/madera` i `app/src/majorka` (dane, kolory, ikona, krój pisma, `TaWyspa.kt`). Źródłem prywatnych danych jest Katalogator na komputerze.

| Zakładka | Co pokazuje | Skąd |
|---|---|---|
| Szlaki | Madera: 42 oficjalne PR ze statusem IFCN. Majorka: 31 tras pieszych i 12 trailowych | w aplikacji; status prosto ze strony IFCN |
| Przebyte | szlaki rozpoznane ze śladów GPS, prawdopodobne i oznaczone ręcznie | Katalogator → Podróże |
| Zdjęcia | mapa zdjęć i filmów z Madery | Katalogator → Przeglądarka |
| Odkryj: ciekawe miejsca | historia, przyroda, ciekawostki, widoki | w aplikacji, opisy własne |
| Odkryj: przewodnik | levady, veredy, miradouro, kawiarnie, restauracje… | przewodnik PDF użytkownika, czytany przez Katalogator |

**W repozytorium nie ma żadnych danych osobistych ani treści przewodnika.** Ślady szlaków: © autorzy OpenStreetMap (ODbL), przez waymarkedtrails.org i Overture Maps; trasy na Majorce wyznaczyły skrypty z `narzedzia/majorka`. Kroje pisma na licencji OFL (`licencje/`). Opisy szlaków są własne.

## Budowanie
`gradle :app:testMaderaDebugUnitTest :app:testMajorkaDebugUnitTest :app:assembleDebug` (Gradle 9.9.4, JDK 17+, Android SDK 37.1). Wydanie podpisuje klucz ze zmiennych `MADERA_KLUCZ` i `MADERA_HASLO`; w GitHub Actions z sekretów `MADERA_KLUCZ_B64` i `MADERA_HASLO`.

Nowa wersja: podnieś `versionCode` i `versionName` w `app/build.gradle.kts` i dopisz na początku `app/src/<wyspa>/assets/zmiany.json`, co się zmieniło. Z tego pliku biorą się opis wydania, powiadomienie w aplikacji i okno „Co nowego”.
