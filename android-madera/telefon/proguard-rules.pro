# Kod jest jawny (repozytorium publiczne): tylko usuwamy nieużywane klasy, nazw nie zmieniamy.
-dontobfuscate
-keep class pl.katalogator.** { *; }
-keep class org.osmdroid.** { *; }
-dontwarn org.osmdroid.**
-dontwarn okhttp3.internal.platform.**
