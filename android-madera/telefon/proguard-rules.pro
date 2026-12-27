# Kod jest jawny (repozytorium publiczne): tylko usuwamy nieużywane klasy, nazw nie zmieniamy.
-dontobfuscate
-keep class pl.katalogator.telefon.** { *; }
-dontwarn okhttp3.internal.platform.**
