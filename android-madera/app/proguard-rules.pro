# Kod jest jawny (repozytorium publiczne): tylko usuwamy nieużywane klasy, nazw nie zmieniamy.
-dontobfuscate
# Modele czytane z JSON-a i osmdroid (usługa mapy tworzona po nazwie klasy)
-keep class pl.katalogator.madera.** { *; }
-keep class org.osmdroid.** { *; }
-dontwarn org.osmdroid.**
-dontwarn okhttp3.internal.platform.**
