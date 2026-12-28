package pl.katalogator.madera

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue

/** Kolory nieba, gór i akcentów — każda aplikacja ma własny charakter. */
data class Barwy(val ciemna: Long, val glowna: Long, val jasna: Long, val akcent: Long, val morze: Long)

/** Wszystko, czym różnią się Moja Madera i Moja Majorka. Reszta kodu jest wspólna. */
data class Wyspa(
    val klucz: String, val aplikacja: String, val nazwa: String, val dopelniacz: String, val naWyspie: String,
    val strefa: String,
    /** lat od–do, lon od–do: dane z Katalogatora spoza wyspy są pomijane. */
    val granice: List<Double>, val obszar: List<Punkt>,
    val bazy: Map<String, Punkt>, val lotnisko: MiejsceWyc, val hotel: String? = null,
    /** Zdalny status szlaków i taksy IFCN (tylko Madera). */
    val ifcn: Boolean, val rodzaje: Boolean,
    val hity: List<String>,
    /** Trzy prawdziwe profile wysokości szlaków (0–100): grzbiety gór w panoramie. */
    val grzbiety: List<List<Int>>, val barwy: Barwy,
    val krojNaglowkow: Int, val zrodlo: String, val pierwszaWizyta: String = "", val przewodnik: String,
) {
    fun naWyspie(lat: Double, lon: Double) = lat in granice[0]..granice[1] && lon in granice[2]..granice[3]
}

val MADERA = Wyspa(
    klucz = "madera", aplikacja = "Moja Madera", nazwa = "Madera", dopelniacz = "Madery", naWyspie = "na Maderze", strefa = "Atlantic/Madeira",
    granice = listOf(32.38, 33.15, -17.32, -16.22), obszar = listOf(Punkt(32.62, -17.27), Punkt(32.88, -16.65)),
    bazy = linkedMapOf("Funchal" to Punkt(32.6500, -16.9086), "Caniço" to Punkt(32.6512, -16.8470), "Santa Cruz" to Punkt(32.6880, -16.7920), "Machico" to Punkt(32.7190, -16.7670),
        "Santana" to Punkt(32.8050, -16.8810), "São Vicente" to Punkt(32.8030, -17.0430), "Porto Moniz" to Punkt(32.8670, -17.1700), "Calheta" to Punkt(32.7200, -17.1800), "Ribeira Brava" to Punkt(32.6730, -17.0640)),
    lotnisko = MiejsceWyc("lotnisko", "lotnisko", "Lotnisko Madera (FNC)", 32.6935, -16.7755), ifcn = true, rodzaje = false, hity = listOf("PR 8", "PR 6", "PR 9", "PR 11", "PR 13", "PR 1"), 
    grzbiety = listOf(listOf(92, 97, 99, 100, 98, 92, 80, 70, 69, 56, 53, 74, 71, 58, 54, 44, 40, 43, 51, 53, 52, 55, 58, 64, 70, 69, 64, 49, 42, 39, 40, 37, 26, 16, 8, 7, 8, 7, 3, 1), listOf(97, 94, 74, 62, 50, 29, 28, 32, 36, 38, 36, 31, 22, 9, 11, 4, 17, 44, 62, 70, 75, 67, 60, 44, 29, 21, 17, 21, 22, 24, 35, 50, 53, 59, 69, 76, 84, 85, 86, 85), listOf(55, 60, 63, 64, 62, 57, 55, 57, 65, 77, 75, 69, 59, 70, 73, 69, 95, 74, 51, 32, 47, 56, 60, 52, 27, 23, 30, 28, 24, 23, 17, 10, 10, 9, 11, 8, 7, 13, 29, 25)),
    barwy = Barwy(0xFF0D3324, 0xFF1F6B45, 0xFF3FA06C, 0xFFE08A00, 0xFF1F78B4), krojNaglowkow = R.font.fraunces,
    zrodlo = "Ślady i parkingi: © autorzy OpenStreetMap (ODbL)", przewodnik = "Couple Away",
)
val MAJORKA = Wyspa(
    klucz = "majorka", aplikacja = "Moja Majorka", nazwa = "Majorka", dopelniacz = "Majorki", naWyspie = "na Majorce", strefa = "Europe/Madrid",
    granice = listOf(39.10, 40.00, 2.28, 3.52), obszar = listOf(Punkt(39.28, 2.34), Punkt(39.95, 3.46)),
    bazy = linkedMapOf("Hotel, Magaluf" to Punkt(39.5112, 2.5374), "Palma" to Punkt(39.5712, 2.6466), "Peguera" to Punkt(39.5380, 2.4500), "Valldemossa" to Punkt(39.7107, 2.6225),
        "Sóller" to Punkt(39.7663, 2.7153), "Pollença" to Punkt(39.8775, 3.0140), "Alcúdia" to Punkt(39.8530, 3.1210), "Cala Rajada" to Punkt(39.7100, 3.4580), "Santanyí" to Punkt(39.3540, 3.1290)),
    lotnisko = MiejsceWyc("lotnisko", "lotnisko", "Lotnisko Palma (PMI)", 39.54799, 2.73117), hotel = "Hotel, Magaluf", ifcn = false, rodzaje = true, hity = listOf("S 1", "S 2", "S 6", "S 9", "S 15", "T 1", "T 4", "T 7"), 
    grzbiety = listOf(listOf(75, 75, 83, 88, 96, 100, 97, 95, 96, 92, 87, 85, 85, 84, 81, 75, 66, 60, 55, 48, 35, 26, 21, 16, 11, 10, 9, 7, 7, 6, 6, 4, 4, 4, 3, 2, 1, 0, 1, 0), listOf(0, 0, 1, 2, 3, 4, 7, 8, 8, 8, 8, 9, 10, 12, 15, 18, 21, 23, 25, 27, 30, 32, 34, 37, 42, 45, 47, 52, 55, 58, 61, 64, 67, 71, 77, 82, 86, 91, 98, 100), listOf(4, 5, 13, 19, 27, 36, 45, 47, 52, 51, 44, 49, 63, 80, 81, 82, 77, 76, 78, 80, 77, 82, 87, 92, 98, 90, 78, 65, 61, 59, 52, 33, 26, 21, 13, 7, 4, 2, 0, 2)),
    barwy = Barwy(0xFF0B2E45, 0xFF0E6A8A, 0xFF2BA3B8, 0xFFE8743B, 0xFF7A4FB0), krojNaglowkow = R.font.bricolage,
    zrodlo = "Ślady, parkingi i przystanki: © autorzy OpenStreetMap (ODbL), Overture Maps",
    pierwszaWizyta = "To będzie Twoja pierwsza wizyta. Po powrocie z trasy oznacz szlak jako przebyty albo zsynchronizuj Katalogator, a zbierze się tu cała historia.", przewodnik = "Mój przewodnik",
)
val WYSPY = listOf(MADERA, MAJORKA)

/** Otwarta wyspa. Ustawia ją WyspaActivity; naraz otwarta jest tylko jedna. */
var WYSPA by mutableStateOf(MADERA)
