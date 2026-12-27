package pl.katalogator.telefon

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json

val JSON = Json { ignoreUnknownKeys = true; coerceInputValues = true }

/** Podsumowanie po dograniu (/api/przegladarka → po_skanie). */
@Serializable data class PoSkanie(val czas: Double = 0.0, val nowe: Int = 0, val kategorie: Map<String, Int> = emptyMap())

/** Stan Przeglądarki na komputerze: skan w toku, wynik ostatniego. */
@Serializable data class StanKomputera(
    val trwa: Boolean = false, val etap: String? = null, val zrobione: Int = 0, val wszystkie: Int = 0, val komunikat: String? = null, val blad: String? = null, val czeka: String? = null,
    val foldery: List<String> = emptyList(), @SerialName("ostatni_skan") val ostatniSkan: Double? = null, @SerialName("po_skanie") val poSkanie: PoSkanie? = null,
    @SerialName("katalogator_pracuje") val pracuje: Boolean = false, @SerialName("poza_biblioteka") val pozaBiblioteka: Int = 0,
) { val postep: Float? get() = if (wszystkie > 0) (zrobione.toFloat() / wszystkie).coerceIn(0f, 1f) else null }

/** Zdjęcie albo film w telefonie. */
data class Plik(val id: Long, val uri: String, val nazwa: String, val rozmiar: Long, val czas: Long, val film: Boolean, val aparat: Boolean) {
    /** Do pamięci „już wysłane” — numer w telefonie bywa użyty ponownie, więc razem z rozmiarem. */
    val klucz get() = "$id:$rozmiar"
}

data class Postep(
    val trwa: Boolean = false, val numer: Int = 0, val razem: Int = 0, val nazwa: String = "", val bajty: Long = 0, val bajtyRazem: Long = 0,
    val wyslane: Int = 0, val juz: Int = 0, val bledy: List<String> = emptyList(), val zakonczone: Boolean = false, val przerwane: Boolean = false,
) { val ulamek get() = if (bajtyRazem > 0) (bajty.toFloat() / bajtyRazem).coerceIn(0f, 1f) else 0f }

fun liczba(n: Int, jeden: String, kilka: String, wiele: String) = "$n " + when { n == 1 -> jeden; n % 10 in 2..4 && n % 100 !in 12..14 -> kilka; else -> wiele }
fun plikow(n: Int) = liczba(n, "plik", "pliki", "plików")
fun rozmiar(b: Long) = if (b >= 1L shl 30) "%.1f GB".format(b / 1073741824.0).replace('.', ',') else if (b >= 1L shl 20) "${b shr 20} MB" else "${(b shr 10).coerceAtLeast(1)} KB"
