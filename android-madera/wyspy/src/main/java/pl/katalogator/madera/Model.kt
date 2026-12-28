package pl.katalogator.madera

import kotlinx.serialization.Serializable

@Serializable
data class Szlak(
    val id: String,
    val ref: String = "",
    val nazwa: String,
    val km: Double,
    val tamIzPowrotem: Boolean = false,
    val czasMin: Int = 0,
    val trudnosc: Int = 0,          // 1 łatwy, 2 średni, 3 trudny, 0 brak oficjalnej oceny
    val start: String = "",
    val meta: String = "",
    val opis: String = "",
    val rady: String = "",
    val otwarty: Boolean = true,
    val uwaga: String = "",
    val platny: Boolean = false,
    val zarzadca: String = "",
    val slad: List<String> = emptyList(),
    val profil: List<List<Int>> = emptyList(),
    val osm: Long = 0,
    val parkingi: List<Parking> = emptyList(),       // przy początku, od najbliższego (OpenStreetMap)
    val parkingiMeta: List<Parking> = emptyList(),
    val dojscie: String = "",
    val rodzaj: String = "",                         // „trail”, „pieszy” albo „rower” (Majorka)
    val petla: Boolean = false,
    val przewyzszenie: Int = 0,
    val oplata: String = "",                         // zasady wstępu i opłaty, gdy nie ma oficjalnego cennika
    val przystanek: Przystan? = null,
    val warianty: Boolean = false,  // odcinki śladu to alternatywne drogi — wystarczy przejść jedną
) {
    val pr get() = ref.isNotEmpty()
    /** Odcinki śladu; pierwszy punkt to początek szlaku (parking). */
    val punkty: List<List<Punkt>> by lazy { slad.map(::dekoduj) }
    val kmRazem get() = if (tamIzPowrotem) km * 2 else km
    val portoSanto get() = ref.startsWith("PS")
}

/** Najbliższy przystanek autobusu. */
@Serializable data class Przystan(val nazwa: String, val lat: Double, val lon: Double, val m: Int)

/** Ciekawe miejsce z zakładki Odkryj. */
@Serializable data class Ciekawe(val id: String, val nazwa: String, val kategoria: String, val lat: Double, val lon: Double, val opis: String) { val punkt get() = Punkt(lat, lon) }

enum class Dzial(val klucz: String, val nazwa: String) { HISTORIA("historia", "Historia"), PRZYRODA("przyroda", "Przyroda"), CIEKAWOSTKI("ciekawostki", "Ciekawostki"), WIDOKI("widoki", "Widoki"), PLAZE("plaze", "Plaże"), MIASTECZKA("miasteczka", "Miasteczka");
    companion object { fun z(k: String) = entries.find { it.klucz == k } ?: CIEKAWOSTKI } }

/** Parking z OpenStreetMap; [m] — odległość w linii prostej od początku (albo końca) szlaku. */
@Serializable data class Parking(val nazwa: String = "Parking", val droga: String = "", val miejscowosc: String = "", val lat: Double, val lon: Double, val m: Int = 0, val platny: Boolean = false, val miejsc: Int = 0) {
    val punkt get() = Punkt(lat, lon)
    val adres get() = listOf(droga, miejscowosc).filter { it.isNotEmpty() }.joinToString(", ")
}

@Serializable data class Szlaki(val stan: String, val pr: List<Szlak>, val inne: List<Szlak>)

data class Punkt(val lat: Double, val lon: Double)

// --- z Katalogatora -----------------------------------------------------------------------------
@Serializable data class Marsz(val km: Double = 0.0, val od: List<Double>, val `do`: List<Double>)
@Serializable data class Dzien(val data: String, val km: Double = 0.0, val marsze: List<Marsz> = emptyList())
@Serializable data class Wyprawa(val id: String, val tytul: String = "", val od: String, val `do`: String, val dni: List<Dzien> = emptyList())
@Serializable data class Aktywnosc(
    val data: String, val nazwa: String = "", val typ: String = "", val km: Double = 0.0, val min: Int = 0,
    val zrodlo: String = "", val slad: List<List<Double>> = emptyList(),
) { val punkty by lazy { slad.map { Punkt(it[0], it[1]) } } }
@Serializable data class Wyprawy(val wersja: Int = 1, val wyprawy: List<Wyprawa> = emptyList(), val aktywnosci: List<Aktywnosc> = emptyList(), val adresy: List<String> = emptyList())

@Serializable data class Miejsce(
    val id: Int = 0, val nazwa: String, val url: String = "", val region: String = "", val dzial: String = "", val kategoria: String = "inne",
    val strony: List<Int> = emptyList(), val opis: String = "", val glowne: Boolean = false, val czas: String = "", val km: Double = 0.0,
    val podejscie: Int = 0, val ceny: Int = 0, val lat: Double? = null, val lon: Double? = null,
) { val punkt get() = if (lat != null && lon != null) Punkt(lat, lon) else null }
@Serializable data class Przewodnik(val wersja: Int = 1, val czas: String = "", val miejsca: List<Miejsce> = emptyList())

/** Oznaczenia szlaków i plan dnia wspólne z zakładką w Katalogatorze na komputerze: każda zmiana ma czas, wygrywa nowsza. */
@Serializable data class Oznaczenie(val v: Boolean? = null, val t: Long = 0)
@Serializable data class WspolnePlany(val t: Long = 0, val lista: List<PlanDnia> = emptyList())
@Serializable data class Wspolne(val oznaczenia: Map<String, Oznaczenie> = emptyMap(), val plany: WspolnePlany = WspolnePlany(), val wycieczki: Map<String, WpisWyc> = emptyMap()) {
    /** Co z [druga] jest nowsze niż u nas. */
    fun nowsze(druga: Wspolne) = Wspolne(druga.oznaczenia.filter { (id, o) -> o.t > (oznaczenia[id]?.t ?: -1) }, if (druga.plany.t > plany.t) druga.plany else WspolnePlany(), druga.wycieczki.filter { (id, w) -> w.t > (wycieczki[id]?.t ?: -1) })
}

data class Zdjecie(val id: Long, val lat: Double, val lon: Double, val film: Boolean, val data: String)

// --- przebyte szlaki ----------------------------------------------------------------------------
enum class Dowod { SLAD, CZESCIOWO, ZDJECIA, MARSZ, RECZNIE, BRAK }

data class Przejscie(val dowod: Dowod, val pokrycie: Double = 0.0, val daty: List<String> = emptyList()) {
    /** Zaliczony: ślad GPS na większości trasy albo Twoje własne oznaczenie. */
    val zaliczony get() = dowod == Dowod.SLAD || dowod == Dowod.RECZNIE
    val prawdopodobny get() = dowod == Dowod.ZDJECIA || dowod == Dowod.MARSZ
}

enum class Kategoria(val klucz: String, val nazwa: String) {
    LEVADY("levady", "Levady"), VEREDY("veredy", "Veredy"), SZLAKI("szlaki", "Inne szlaki"), MIRADOURO("miradouro", "Miradouro"),
    WODOSPADY("wodospady", "Wodospady"), PLAZE("plaze", "Plaże i baseny"), KAWIARNIE("kawiarnie", "Kawiarnie"),
    RESTAURACJE("restauracje", "Restauracje"), ATRAKCJE("atrakcje", "Atrakcje"), NOCLEGI("noclegi", "Noclegi"), INNE("inne", "Pozostałe");
    companion object { fun z(k: String) = entries.find { it.klucz == k } ?: INNE }
}
