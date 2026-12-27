package pl.katalogator.madera

/** Kolory nieba, gór i akcentów — każda aplikacja ma własny charakter. */
data class Barwy(val ciemna: Long, val glowna: Long, val jasna: Long, val akcent: Long, val morze: Long)

/** Wszystko, czym różnią się osobne aplikacje Moja Madera i Moja Majorka. Reszta kodu jest wspólna. */
data class Wyspa(
    val klucz: String, val aplikacja: String, val nazwa: String, val dopelniacz: String, val naWyspie: String,
    val tag: String, val strefa: String,
    /** lat od–do, lon od–do: dane z Katalogatora spoza wyspy są pomijane. */
    val granice: List<Double>, val obszar: List<Punkt>,
    val bazy: Map<String, Punkt>, val hotel: String? = null,
    /** Zdalny status szlaków i taksy IFCN (tylko Madera). */
    val ifcn: Boolean, val rodzaje: Boolean,
    val hity: List<String>, val panorama: List<String>, val barwy: Barwy,
    val zrodlo: String, val pierwszaWizyta: String = "", val przewodnik: String,
) {
    fun naWyspie(lat: Double, lon: Double) = lat in granice[0]..granice[1] && lon in granice[2]..granice[3]
}
