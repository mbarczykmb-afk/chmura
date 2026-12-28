package pl.katalogator.madera

import android.content.Context
import android.location.Geocoder
import kotlinx.serialization.Serializable
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.OkHttpClient
import okhttp3.Request
import java.io.IOException
import java.net.URLDecoder
import java.time.LocalDate

/** Plan na kilka dni, wspólny z komputerem (katalogator/wycieczki.py: te same pola i wzory — zmieniaj oba naraz). */
@Serializable data class MiejsceWyc(val id: String, val typ: String = "inne", val nazwa: String, val lat: Double, val lon: Double) { val punkt get() = Punkt(lat, lon); val baza get() = Baza(nazwa, lat, lon) }
@Serializable data class PrzystanekDnia(val rodzaj: String, val id: String, val uwaga: String = "", val trwa: Int = 0)
@Serializable data class DzienWyc(val data: String, val skad: String = "", val dokad: String = "", val wyjazd: Int = 540, val przystanki: List<PrzystanekDnia> = emptyList(), val plan: PlanDnia? = null)
@Serializable data class Wycieczka(val nazwa: String = "", val od: String, val `do`: String, val osob: Int = 2, val miejsca: List<MiejsceWyc> = emptyList(), val dni: List<DzienWyc> = emptyList()) {
    fun miejsce(id: String) = miejsca.find { it.id == id }
    /** Po jednym wpisie na dzień, zawsze z lotniskiem; dni zaczynają się i kończą w hotelu, pierwszy i ostatni na lotnisku. */
    fun uporzadkowana(): Wycieczka {
        val a = LocalDate.parse(od); val b = LocalDate.parse(`do`).coerceIn(a, a.plusDays(30))
        val m = if (miejsca.any { it.typ == "lotnisko" }) miejsca else listOf(WYSPA.lotnisko) + miejsca
        val lot = m.first { it.typ == "lotnisko" }.id; val hotel = m.find { it.typ == "hotel" }?.id ?: lot; val idy = m.map { it.id }.toSet(); val stare = dni.associateBy { it.data }
        val nowe = generateSequence(a) { it.plusDays(1) }.takeWhile { it <= b }.mapIndexed { i, d ->
            val s = stare["$d"] ?: DzienWyc("$d")
            s.copy(skad = s.skad.takeIf { it in idy } ?: if (i == 0) lot else hotel, dokad = s.dokad.takeIf { it in idy } ?: if (d == b && i > 0) lot else hotel, przystanki = s.przystanki.filter { it.rodzaj != "wlasne" || it.id in idy })
        }.toList()
        return copy(nazwa = nazwa.trim().ifEmpty { "${WYSPA.nazwa} ${a.year}" }, `do` = "$b", miejsca = m, dni = nowe)
    }
    fun zmien(data: String, f: (DzienWyc) -> DzienWyc) = copy(dni = dni.map { if (it.data == data) f(it) else it })
    fun zDniem(data: String, p: List<PrzystanekDnia>) = zmien(data) { d -> d.copy(przystanki = d.przystanki + p.filter { n -> d.przystanki.none { it.id == n.id } }) }
    /** Dzień przylotu albo odlotu: przy układaniu całej wycieczki zostaje wolny. */
    fun lotniskowy(d: DzienWyc) = miejsce(d.skad)?.typ == "lotnisko" || miejsce(d.dokad)?.typ == "lotnisko"
}
/** [v] = null: wycieczka usunięta. */
@Serializable data class WpisWyc(val v: Wycieczka? = null, val t: Long = 0)

/** Położenie z tekstu: współrzędne, link z Map Google (także krótki) albo nazwa. */
object Polozenie {
    data class Wynik(val nazwa: String, val adres: String, val punkt: Punkt)
    private const val L = "(-?\\d{1,3}\\.\\d+)"
    private val WZORY = listOf("!3d$L!4d$L", "[?&](?:q|query|ll|destination|daddr|center)=(?:loc:)?\\s*$L,\\s*\\+?$L", "/(?:place|search|dir)/$L,\\s*\\+?$L", "@$L,$L", "^\\s*$L\\s*°?\\s*[,; ]\\s*$L\\s*°?\\s*$").map(::Regex)
    private fun dekoduj(t: String) = runCatching { URLDecoder.decode(t.replace("+", "%2B"), "UTF-8") }.getOrDefault(t)

    fun wspolrzedne(tekst: String): Punkt? { val t = dekoduj(dekoduj(tekst))
        return WZORY.firstNotNullOfOrNull { w -> w.find(t)?.let { Punkt(it.groupValues[1].toDouble(), it.groupValues[2].toDouble()) }?.takeIf { it.lat in -90.0..90.0 && it.lon in -180.0..180.0 } } }
    fun mapyGoogle(adres: String) = adres.toHttpUrlOrNull()?.let { it.isHttps && Regex("(maps\\.app\\.)?goo\\.gl|([a-z]+\\.)?google\\.[a-z]{2,3}(\\.[a-z]{2})?").matches(it.host) } == true

    /** Krótki link prowadzi przez przekierowania; odpytujemy wyłącznie Google. */
    private fun rozwin(http: OkHttpClient, link: String): Punkt? {
        val h = http.newBuilder().followRedirects(false).followSslRedirects(false).build(); var a = link
        repeat(5) {
            if (!mapyGoogle(a)) return null
            val cel = h.newCall(Request.Builder().url(a).header("User-Agent", "Mozilla/5.0 (Android)").build()).execute().use { r -> if (r.isRedirect) r.header("Location")?.let { r.request.url.resolve(it)?.toString() } else null } ?: return null
            wspolrzedne(cel)?.let { return it }; a = cel
        }
        return null
    }

    fun szukaj(ctx: Context, http: OkHttpClient, wpis: String): List<Wynik> {
        val t = wpis.trim(); if (t.length < 3) return emptyList()
        val link = Regex("https?://\\S+").find(t)?.value
        val p = wspolrzedne(link ?: t) ?: link?.let { rozwin(http, it.replace("http://", "https://")) }
        if (p != null) {
            val n = if (link == null) "" else Regex("/place/([^/@]+)").find(link)?.groupValues?.get(1)?.let { dekoduj(it.replace("+", " ")) } ?: t.replace(link, "").trim()
            return listOf(Wynik(if (wspolrzedne(n) == null) n.take(80) else "", kodPlus(p), p))
        }
        if (link != null) throw IOException("Z tego linku nie da się odczytać położenia. W Mapach Google przytrzymaj punkt na mapie i skopiuj współrzędne.")
        if (!Geocoder.isPresent()) throw IOException("Ten telefon nie ma wyszukiwarki miejsc. Wklej link albo współrzędne z Map Google.")
        val g = WYSPA.granice
        @Suppress("DEPRECATION")
        return Geocoder(ctx, java.util.Locale("pl")).getFromLocationName(t, 6, g[0], g[2], g[1], g[3]).orEmpty().map { Wynik(t.replaceFirstChar { c -> c.uppercase() }, it.getAddressLine(0).orEmpty(), Punkt(it.latitude, it.longitude)) }
    }
}
