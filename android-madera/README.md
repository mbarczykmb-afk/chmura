# 🌴 Moja Madera

Natywna aplikacja na Androida (Kotlin, Jetpack Compose) do zwiedzania Madery i historii własnych wędrówek. Źródłem prywatnych danych jest Katalogator na komputerze.

| Zakładka | Co pokazuje | Skąd |
|---|---|---|
| Szlaki PR | 42 oficjalne szlaki: ślad, opis, profil, otwarty / zamknięty | w aplikacji; status prosto ze strony IFCN |
| Przebyte | szlaki rozpoznane ze śladów GPS, prawdopodobne i oznaczone ręcznie | Katalogator → Podróże |
| Zdjęcia | mapa zdjęć i filmów z Madery | Katalogator → Przeglądarka |
| Couple Away | levady, veredy, miradouro, kawiarnie, restauracje… | przewodnik PDF użytkownika, czytany przez Katalogator |

**W repozytorium nie ma żadnych danych osobistych ani treści przewodnika.** Ślady szlaków: © autorzy OpenStreetMap (ODbL), przez waymarkedtrails.org. Opisy szlaków są własne.

## Budowanie
`gradle :app:testDebugUnitTest :app:assembleDebug` (JDK 17+, Android SDK 35). Wydanie podpisuje klucz ze zmiennych `MADERA_KLUCZ` i `MADERA_HASLO`; w GitHub Actions z sekretów `MADERA_KLUCZ_B64` i `MADERA_HASLO`.

Nowa wersja: podnieś `versionCode` i `versionName` w `app/build.gradle.kts` i dopisz na początku `app/src/main/assets/zmiany.json`, co się zmieniło. Z tego pliku biorą się opis wydania, powiadomienie w aplikacji i okno „Co nowego”.
