package pl.katalogator.madera

import kotlin.math.PI
import kotlin.math.ceil
import kotlin.math.cos
import kotlin.math.floor
import kotlin.math.hypot

private const val M_NA_STOPIEN = 111_195.0

/** Kodowanie „encoded polyline” (5 miejsc po przecinku). */
fun dekoduj(s: String): List<Punkt> {
    val w = ArrayList<Punkt>(); var i = 0; var la = 0; var lo = 0
    fun liczba(): Int {
        var v = 0; var p = 0
        while (true) { val b = s[i++].code - 63; v = v or ((b and 31) shl p); p += 5; if (b < 32) break }
        return if (v and 1 != 0) (v shr 1).inv() else v shr 1
    }
    while (i < s.length) { la += liczba(); lo += liczba(); w += Punkt(la / 1e5, lo / 1e5) }
    return w
}

fun odleglosc(a: Punkt, b: Punkt): Double {
    val k = cos((a.lat + b.lat) / 2 * PI / 180)
    return hypot(a.lat - b.lat, (a.lon - b.lon) * k) * M_NA_STOPIEN
}

/** Punkty rozłożone równo co [krok] metrów wzdłuż linii. */
fun probkuj(linia: List<Punkt>, krok: Double): List<Punkt> {
    if (linia.size < 2) return linia
    val w = arrayListOf(linia[0])
    for ((a, b) in linia.zipWithNext()) {
        val n = ceil(odleglosc(a, b) / krok).toInt()
        for (j in 1..n) w += Punkt(a.lat + (b.lat - a.lat) * j / n, a.lon + (b.lon - a.lon) * j / n)
    }
    return w
}

/** Szybkie „czy w promieniu r jest jakiś punkt” — siatka komórek o boku r. */
class Siatka(punkty: Iterable<Punkt>, private val r: Double) {
    private val dLat = r / M_NA_STOPIEN
    private val dLon = r / (M_NA_STOPIEN * cos(32.75 * PI / 180))
    private val kom = HashMap<Long, MutableList<Punkt>>()
    private fun klucz(x: Long, y: Long) = x * 4_000_003L + y
    init { for (p in punkty) kom.getOrPut(klucz(floor(p.lat / dLat).toLong(), floor(p.lon / dLon).toLong())) { ArrayList(2) } += p }
    fun blisko(p: Punkt): Boolean {
        val x = floor(p.lat / dLat).toLong(); val y = floor(p.lon / dLon).toLong()
        for (i in -1L..1L) for (j in -1L..1L) kom[klucz(x + i, y + j)]?.let { l -> if (l.any { odleglosc(it, p) <= r }) return true }
        return false
    }
}
