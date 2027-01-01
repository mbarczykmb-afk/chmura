package pl.katalogator.telefon

import android.Manifest
import android.annotation.SuppressLint
import android.content.ClipData
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.location.Location
import android.location.LocationListener
import android.location.LocationManager
import android.os.Build
import android.os.Looper
import androidx.core.content.ContextCompat
import androidx.core.content.FileProvider
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.withTimeoutOrNull
import java.io.File
import java.util.Locale

/** Wycieczki: strona liczy trasy na komputerze, a telefon dokłada do niej GPS i przekazanie trasy do Garmin Connect. */
val WYCIECZKI = AdresStrony("ui/trasy/index.html", "api/trasy")

object Polozenie {
    val zgody = arrayOf(Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION)
    fun zgoda(c: Context) = zgody.any { ContextCompat.checkSelfPermission(c, it) == PackageManager.PERMISSION_GRANTED }

    /** Najlepszy odczyt z kilkunastu sekund; dokładny (do 25 m) kończy czekanie od razu. Strona w http nie dostaje GPS od przeglądarki. */
    @SuppressLint("MissingPermission")
    suspend fun ustal(c: Context, limitMs: Long = 15_000): Location? {
        val l = c.getSystemService(LocationManager::class.java)
        val zr = listOfNotNull(if (Build.VERSION.SDK_INT >= 31) LocationManager.FUSED_PROVIDER else null, LocationManager.GPS_PROVIDER, LocationManager.NETWORK_PROVIDER).filter { runCatching { l.isProviderEnabled(it) }.getOrDefault(false) }
        if (zr.isEmpty()) return null
        val swieze = zr.mapNotNull { runCatching { l.getLastKnownLocation(it) }.getOrNull() }.filter { System.currentTimeMillis() - it.time < 120_000 }
        swieze.filter { it.accuracy <= 25 }.minByOrNull { it.accuracy }?.let { return it }
        var naj: Location? = swieze.minByOrNull { it.accuracy }; val gotowe = CompletableDeferred<Location>()
        val s = LocationListener { p -> if (naj == null || p.accuracy <= naj!!.accuracy) naj = p; if (p.accuracy <= 25) gotowe.complete(p) }
        try { zr.forEach { z -> runCatching { l.requestLocationUpdates(z, 1000L, 0f, s, Looper.getMainLooper()) } }; withTimeoutOrNull(limitMs) { gotowe.await() } } finally { l.removeUpdates(s) }
        return naj
    }
    fun doStrony(p: Location?) = if (p == null) blad("Nie udało się ustalić położenia. Włącz lokalizację w telefonie albo wskaż start na mapie.") else String.format(Locale.US, "window.katGps&&katGps({lat:%.6f,lon:%.6f,dokl:%.0f})", p.latitude, p.longitude, p.accuracy)
    fun blad(t: String) = "window.katGps&&katGps({blad:${org.json.JSONObject.quote(t)}})"
}

/** Plik trasy (GPX albo FIT): prosto do Garmin Connect, a gdy go nie ma, lista aplikacji. */
object PlikTrasy {
    const val GARMIN = "com.garmin.android.apps.connectmobile"
    fun nazwa(n: String, f: String) = n.replace(Regex("[\\\\/:*?\"<>|\\p{Cntrl}]"), "_").trim('.', ' ').take(60).ifEmpty { "trasa" } + if (f == "fit") ".fit" else ".gpx"
    fun okno(c: Context, f: File, doGarmina: Boolean): Intent {
        val u = FileProvider.getUriForFile(c, "${c.packageName}.pliki", f); val typ = if (f.extension == "fit") "application/octet-stream" else "application/gpx+xml"
        val i = Intent(Intent.ACTION_SEND).setType(typ).putExtra(Intent.EXTRA_STREAM, u).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION).apply { clipData = ClipData.newRawUri("", u) }
        if (doGarmina) for (x in listOf(Intent(i), Intent(Intent.ACTION_VIEW).setDataAndType(u, typ).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION))) { x.setPackage(GARMIN); if (x.resolveActivity(c.packageManager) != null) return x }
        return Intent.createChooser(i, "Wyślij trasę").addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
    }
}
