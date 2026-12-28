package pl.katalogator.madera

import android.content.ClipData
import android.content.Context
import android.content.Intent
import androidx.core.content.FileProvider
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.*
import okhttp3.OkHttpClient
import okhttp3.Request
import java.io.File
import java.io.IOException
import java.util.Locale
import kotlin.math.floor
import kotlin.math.roundToInt

/** Kamery, rozkłady i odznaki (assets/<wyspa>/linki.json, ten sam plik ma komputer). */
@Serializable data class Odsylacz(val nazwa: String, val opis: String = "", val url: String)
@Serializable data class Odznaka(val id: String, val nazwa: String, val opis: String, val typ: String, val prog: Int = 1, val lista: List<String> = emptyList()) {
    /** Ile już jest z [prog] — liczy tak samo jak odznakaStan() w wyspa.js. */
    fun ile(przebyte: List<Szlak>): Int = when (typ) {
        "szlaki" -> przebyte.size; "km" -> floor(przebyte.sumOf { it.kmRazem }).toInt(); "trudne" -> przebyte.count { it.trudnosc == 3 }; "rower", "trail" -> przebyte.count { it.rodzaj == typ }
        "wysokosc" -> przebyte.maxOfOrNull { s -> s.profil.maxOfOrNull { it[1] } ?: 0 } ?: 0; "zbior" -> przebyte.count { it.id in lista }; else -> 0 }
}
@Serializable data class Linki(val kamery: List<Odsylacz> = emptyList(), val autobusy: List<Odsylacz> = emptyList(), val odznaki: List<Odznaka> = emptyList())

fun autobus(p: Punkt) = "https://www.google.com/maps/dir/?api=1&destination=${p.lat},${p.lon}&travelmode=transit"
fun godzinyICeny(nazwa: String) = "https://www.google.com/maps/search/?api=1&query=" + java.net.URLEncoder.encode("$nazwa, ${if (WYSPA.klucz == "madera") "Madeira" else "Mallorca"}", "UTF-8")

/** Morze przy plaży na jeden dzień. */
data class DzienMorza(val data: String, val fala: Double, val woda: Int?, val wiatr: Int, val porywy: Int, val uv: Int) {
    /** Te same progi co stanMorza() w wyspa.js; drugi element: 0 dobrze, 1 uwaga, 2 źle. */
    val stan: Pair<String, Int> get() = when { fala >= 1.5 -> "Wysokie fale, nie wchodź do wody" to 2; fala >= 1 -> "Wyraźne fale, uważaj z dziećmi" to 1; porywy >= 50 -> "Silny wiatr" to 1; fala >= .5 -> "Lekkie fale" to 0; else -> "Spokojne morze" to 0 }
}
object Morze {
    fun pobierz(http: OkHttpClient, p: Punkt, morze: String = "https://marine-api.open-meteo.com/v1/marine", pogoda: String = "https://api.open-meteo.com/v1/forecast"): List<DzienMorza> {
        val w = String.format(Locale.US, "latitude=%.3f&longitude=%.3f&timezone=auto&forecast_days=5", p.lat, p.lon)
        fun j(u: String): JsonObject = http.newCall(Request.Builder().url(u).build()).execute().use { r -> if (!r.isSuccessful) throw IOException("Serwis pogody odpowiedział błędem ${r.code}"); Json.parseToJsonElement(r.body!!.string()).jsonObject }
        return odczytaj(j("$morze?$w&daily=wave_height_max&hourly=sea_surface_temperature"), j("$pogoda?$w&daily=wind_speed_10m_max,wind_gusts_10m_max,uv_index_max"))
    }
    fun odczytaj(a: JsonObject, b: JsonObject): List<DzienMorza> {
        fun l(o: JsonObject, s: String, k: String): List<JsonElement> = o[s]?.jsonObject?.get(k)?.jsonArray.orEmpty()
        fun List<JsonElement>.d(i: Int) = (getOrNull(i) as? JsonPrimitive)?.doubleOrNull
        return l(a, "daily", "time").mapIndexedNotNull { i, d -> l(a, "daily", "wave_height_max").d(i)?.let { f -> DzienMorza(d.jsonPrimitive.content, f, l(a, "hourly", "sea_surface_temperature").d(i * 24 + 12)?.roundToInt(),
            (l(b, "daily", "wind_speed_10m_max").d(i) ?: 0.0).roundToInt(), (l(b, "daily", "wind_gusts_10m_max").d(i) ?: 0.0).roundToInt(), (l(b, "daily", "uv_index_max").d(i) ?: 0.0).roundToInt()) } }
    }
}

/** Ślad do zegarka: „Kursy” w Garmin Connect przyjmują GPX prosto z okna udostępniania. */
object Gpx {
    private fun x(t: String) = t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\"", "&quot;")
    fun plik(s: Szlak): String { var m = 0.0; var k = 0; var poprz: Punkt? = null; val p = s.profil
        fun wys(d: Double): String { if (p.size < 2) return ""; while (k < p.size - 2 && p[k + 1][0] < d) k++; val a = p[k]; val b = p[k + 1]; val q = ((d - a[0]) / (b[0] - a[0]).coerceAtLeast(1)).coerceIn(0.0, 1.0); return "<ele>${(a[1] + (b[1] - a[1]) * q).roundToInt()}</ele>" }
        return buildString {
            append("<?xml version=\"1.0\" encoding=\"UTF-8\"?><gpx version=\"1.1\" creator=\"Katalogator\" xmlns=\"http://www.topografix.com/GPX/1/1\"><trk><name>${x("${s.ref} ${s.nazwa}".trim())}</name>")
            for (o in if (s.warianty) s.punkty.take(1) else s.punkty) { append("<trkseg>"); for (q in o) { poprz?.let { m += odleglosc(it, q) }; poprz = q; append(String.format(Locale.US, "<trkpt lat=\"%.5f\" lon=\"%.5f\">", q.lat, q.lon)); append(wys(m)); append("</trkpt>") }; append("</trkseg>") }
            append("</trk></gpx>") } }
    fun udostepnij(ctx: Context, s: Szlak) {
        val f = File(ctx.cacheDir, "gpx").apply { deleteRecursively(); mkdirs() }; val g = File(f, "${s.ref} ${s.nazwa}".trim().replace(Regex("[^\\p{L}\\p{N} _-]"), "") + ".gpx"); g.writeText(plik(s))
        val u = FileProvider.getUriForFile(ctx, "${ctx.packageName}.pliki", g)
        val i = Intent(Intent.ACTION_SEND).setType("application/gpx+xml").putExtra(Intent.EXTRA_STREAM, u).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION).apply { clipData = ClipData.newRawUri("", u) }
        ctx.startActivity(Intent.createChooser(i, "Wyślij trasę (np. do Garmin Connect)").addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK))
    }
}

/** Mapa całej wyspy w telefonie: działa bez zasięgu. Pobiera się raz, przerwane pobieranie rusza od miejsca przerwania. */
class MapaZapas(folder: File, private val w: Wyspa) {
    data class Zrodlo(val url: String, val sha256: String, val bajty: Long)
    private val f = File(folder, "zapas").apply { mkdirs() }
    val plik = File(f, "${w.klucz}.mbtiles"); private val czesc = File(f, "${w.klucz}.part")
    val jest get() = plik.isFile
    val zrodlo get() = ZRODLA[w.klucz]
    fun usun() { plik.delete(); czesc.delete() }

    fun pobierz(http: OkHttpClient, z: Zrodlo = zrodlo!!, sprawdz: () -> Unit = {}, postep: (Int) -> Unit) {
        if (czesc.length() > z.bajty) czesc.delete()
        if (czesc.length() < z.bajty) http.newCall(Request.Builder().url(z.url).apply { if (czesc.length() > 0) header("Range", "bytes=${czesc.length()}-") }.build()).execute().use { r ->
            if (!r.isSuccessful) throw IOException("Pobieranie mapy nie powiodło się (${r.code})")
            val dalej = r.code == 206; var n = if (dalej) czesc.length() else 0L; var ost = -1
            java.io.FileOutputStream(czesc, dalej).use { o -> r.body!!.byteStream().use { i -> val b = ByteArray(128 * 1024)
                while (true) { sprawdz(); val k = i.read(b); if (k < 0) break; o.write(b, 0, k); n += k; (n * 100 / z.bajty).toInt().let { if (it != ost) { ost = it; postep(it) } } } } }
        }
        val h = java.security.MessageDigest.getInstance("SHA-256"); czesc.inputStream().use { i -> val b = ByteArray(1 shl 20); while (true) { val k = i.read(b); if (k < 0) break; h.update(b, 0, k) } }
        if (h.digest().joinToString("") { "%02x".format(it) } != z.sha256) { val caly = czesc.length() >= z.bajty; if (caly) czesc.delete(); throw IOException(if (caly) "Mapa pobrała się z błędem. Spróbuj jeszcze raz." else "Połączenie się urwało. Spróbuj jeszcze raz, pobieranie ruszy od tego miejsca.") }
        plik.delete(); if (!czesc.renameTo(plik)) throw IOException("Nie udało się zapisać mapy.")
    }
    companion object {
        private const val ADRES = "https://raw.githubusercontent.com/mbarczykmb-afk/chmura/926743e9a11b705c3332fc3bff65a64df66d8f89/android-madera/mapy"
        val ZRODLA = mapOf("madera" to Zrodlo("$ADRES/madera.mbtiles", "39e103fa244eb8177f808b440f99b8689b75cad3221e6db25d61b5655b6fe85a", 11984896),
            "majorka" to Zrodlo("$ADRES/majorka.mbtiles", "77e7c001d607ed4ba63d8284e4716b4d612ac0a89b4d752df25f3bfab32c8139", 35414016))
    }
}
