package pl.katalogator.madera

import kotlinx.serialization.json.*
import okhttp3.OkHttpClient
import okhttp3.Request
import java.io.IOException
import java.util.Locale

/** Prognoza na jeden dzień dla początku szlaku (godziny w minutach od północy, czas lokalny). */
data class Prognoza(val kod: Int, val tMin: Int, val tMax: Int, val opadProc: Int, val opadMm: Double, val porywy: Int, val wschod: Int = 0, val zachod: Int = 0) {
    /** 0 = świetnie, 10 = nie wychodź. */
    val ryzyko: Int get() = ((if (kod >= 95) 5 else 0) + (when { opadMm >= 15 -> 6; opadMm >= 6 -> 4; opadMm >= 2 -> 2; opadProc >= 60 -> 1; else -> 0 }) +
        (when { porywy >= 80 -> 5; porywy >= 60 -> 3; porywy >= 45 -> 1; else -> 0 }) + (if (kod in 45..48) 1 else 0)).coerceAtMost(10)
    fun niebo() = when (kod) { 0 -> "słonecznie"; 1, 2 -> "przejaśnienia"; 3 -> "pochmurno"; in 45..48 -> "mgła"; in 51..57 -> "mżawka"; in 61..67 -> "deszcz"; in 71..77 -> "śnieg"
        in 80..82 -> "przelotny deszcz"; in 85..86 -> "przelotny śnieg"; in 95..99 -> "burze"; else -> "zmiennie" }
    fun opis() = "${niebo()}, $tMin–$tMax°C, opady $opadProc%" + if (porywy >= 45) ", porywy $porywy km/h" else ""
}

/** Open-Meteo: darmowe, bez klucza i konta; na serwer trafiają tylko współrzędne początków szlaków. */
object Pogoda {
    private const val ADRES = "https://api.open-meteo.com/v1/forecast"

    fun pobierz(http: OkHttpClient, szlaki: List<Szlak>, data: String, adres: String = ADRES): Map<String, Prognoza> {
        // szlaki o wspólnym początku (ok. 2 km) dostają tę samą prognozę
        val grupy = szlaki.filter { it.punkty.isNotEmpty() }.groupBy { it.punkty[0][0].let { p -> Math.round(p.lat * 50) to Math.round(p.lon * 50) } }.values.toList()
        if (grupy.isEmpty()) return emptyMap()
        fun wsp(f: (Punkt) -> Double) = grupy.joinToString(",") { String.format(Locale.US, "%.3f", f(it[0].punkty[0][0])) }
        val u = "$adres?latitude=${wsp { it.lat }}&longitude=${wsp { it.lon }}&daily=weather_code,temperature_2m_min,temperature_2m_max,precipitation_probability_max,precipitation_sum,wind_gusts_10m_max,sunrise,sunset" +
            "&timezone=${WYSPA.strefa.replace("/", "%2F")}&start_date=$data&end_date=$data"
        return http.newCall(Request.Builder().url(u).build()).execute().use { r ->
            if (!r.isSuccessful) throw IOException("Serwis pogody odpowiedział błędem ${r.code}")
            val p = odczytaj(r.body!!.string()); if (p.size != grupy.size) throw IOException("Niepełna prognoza")
            grupy.flatMapIndexed { i, g -> g.map { it.id to p[i] } }.toMap()
        }
    }

    /** Jedno miejsce = obiekt, kilka = tablica obiektów. */
    fun odczytaj(t: String): List<Prognoza> = Json.parseToJsonElement(t).let { if (it is JsonArray) it.toList() else listOf(it) }.map { e ->
        val d = e.jsonObject["daily"]!!.jsonObject
        fun l(k: String) = (d[k] as? JsonArray)?.firstOrNull()?.jsonPrimitive?.doubleOrNull ?: 0.0
        fun h(k: String) = (d[k] as? JsonArray)?.firstOrNull()?.jsonPrimitive?.contentOrNull?.substringAfter('T', "")?.split(':')?.takeIf { it.size >= 2 }?.let { it[0].toInt() * 60 + it[1].toInt() } ?: 0
        Prognoza(l("weather_code").toInt(), Math.round(l("temperature_2m_min")).toInt(), Math.round(l("temperature_2m_max")).toInt(), l("precipitation_probability_max").toInt(), l("precipitation_sum"),
            Math.round(l("wind_gusts_10m_max")).toInt(), h("sunrise"), h("sunset"))
    }
}
