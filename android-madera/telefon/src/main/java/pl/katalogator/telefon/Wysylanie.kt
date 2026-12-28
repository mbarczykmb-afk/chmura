package pl.katalogator.telefon

import android.app.*
import pl.katalogator.madera.BladKatalogatora
import pl.katalogator.madera.Klient
import android.content.ContentUris
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.pm.ServiceInfo
import android.net.Uri
import android.os.Build
import android.os.PowerManager
import android.provider.MediaStore
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat
import androidx.core.content.ContextCompat
import kotlinx.coroutines.*
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.serialization.json.*
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.RequestBody
import okio.BufferedSink
import java.io.File
import java.io.IOException
import java.io.InputStream
import java.util.concurrent.TimeUnit

/** Zdjęcia i filmy w telefonie. */
object Galeria {
    fun pliki(ctx: Context): List<Plik> {
        val l = ArrayList<Plik>()
        for ((film, u) in listOf(false to MediaStore.Images.Media.EXTERNAL_CONTENT_URI, true to MediaStore.Video.Media.EXTERNAL_CONTENT_URI)) {
            if (!wolno(ctx, film)) continue
            @Suppress("DEPRECATION") val sciezka = if (Build.VERSION.SDK_INT >= 29) MediaStore.MediaColumns.RELATIVE_PATH else MediaStore.MediaColumns.DATA
            val kol = arrayOf(MediaStore.MediaColumns._ID, MediaStore.MediaColumns.DISPLAY_NAME, MediaStore.MediaColumns.SIZE, "datetaken", MediaStore.MediaColumns.DATE_MODIFIED, sciezka)
            ctx.contentResolver.query(u, kol, null, null, null)?.use { c ->
                while (c.moveToNext()) {
                    val rozm = c.getLong(2); if (rozm <= 0) continue
                    val id = c.getLong(0)
                    l += Plik(id, "${ContentUris.withAppendedId(u, id)}", c.getString(1) ?: "plik", rozm, c.getLong(3).takeIf { it > 0 } ?: (c.getLong(4) * 1000), film, "DCIM" in c.getString(5).orEmpty())
                }
            }
        }
        return l.sortedByDescending { it.czas }
    }

    private fun ma(ctx: Context, p: String) = ContextCompat.checkSelfPermission(ctx, p) == PackageManager.PERMISSION_GRANTED
    private fun wolno(ctx: Context, film: Boolean) = if (Build.VERSION.SDK_INT >= 33) ma(ctx, if (film) android.Manifest.permission.READ_MEDIA_VIDEO else android.Manifest.permission.READ_MEDIA_IMAGES) || czesciowo(ctx) else ma(ctx, android.Manifest.permission.READ_EXTERNAL_STORAGE)
    fun zgoda(ctx: Context) = wolno(ctx, false)
    /** Android 14+: dostęp tylko do wybranych zdjęć. */
    fun czesciowo(ctx: Context) = Build.VERSION.SDK_INT >= 34 && ma(ctx, "android.permission.READ_MEDIA_VISUAL_USER_SELECTED") && !ma(ctx, android.Manifest.permission.READ_MEDIA_IMAGES)
    fun zGps(ctx: Context) = Build.VERSION.SDK_INT < 29 || ma(ctx, android.Manifest.permission.ACCESS_MEDIA_LOCATION)
    val zgody: Array<String> get() = buildList {
        if (Build.VERSION.SDK_INT >= 33) { add(android.Manifest.permission.READ_MEDIA_IMAGES); add(android.Manifest.permission.READ_MEDIA_VIDEO); add(android.Manifest.permission.POST_NOTIFICATIONS) } else add(android.Manifest.permission.READ_EXTERNAL_STORAGE)
        if (Build.VERSION.SDK_INT >= 34) add("android.permission.READ_MEDIA_VISUAL_USER_SELECTED")
        if (Build.VERSION.SDK_INT >= 29) add(android.Manifest.permission.ACCESS_MEDIA_LOCATION)
    }.toTypedArray()

    /** Oryginalny plik, z GPS (bez tego Android usuwa współrzędne z kopii dla aplikacji). */
    fun otworz(ctx: Context, p: Plik): Pair<InputStream, Long> {
        val u = Uri.parse(p.uri); val zGalerii = Build.VERSION.SDK_INT >= 29 && u.authority == MediaStore.AUTHORITY && zGps(ctx)
        val f = (if (zGalerii) runCatching { ctx.contentResolver.openAssetFileDescriptor(MediaStore.setRequireOriginal(u), "r") }.getOrNull() else null) ?: ctx.contentResolver.openAssetFileDescriptor(u, "r") ?: throw IOException("nie da się otworzyć pliku")
        return f.createInputStream() to f.length
    }
}

/** Co już trafiło do biblioteki — żeby nie wysyłać drugi raz (komputer i tak rozpoznaje identyczne pliki). */
class Wyslane(folder: File) {
    private val plik = File(folder, "wyslane.txt")
    private val klucze: MutableSet<String> by lazy { runCatching { plik.readLines().toMutableSet() }.getOrDefault(mutableSetOf()) }
    @Synchronized operator fun contains(p: Plik) = p.klucz in klucze
    @Synchronized fun dodaj(p: Plik) { if (klucze.add(p.klucz)) plik.appendText(p.klucz + "\n") }
}

/** Wysyłanie plik po pliku; działa też po schowaniu aplikacji (UslugaWysylania). */
class Wysylacz(private val klient: Klient, private val wyslane: Wyslane, private val telefon: String = "telefon", private val pauza: Long = 2000, private val otworz: (Plik) -> Pair<InputStream, Long>) {
    val stan = MutableStateFlow(Postep())
    var kolejka: List<Plik> = emptyList(); var album = 0L
    private val http by lazy { klient.http.newBuilder().writeTimeout(5, TimeUnit.MINUTES).readTimeout(15, TimeUnit.MINUTES).build() }     // komputer liczy sumę kontrolną dużych filmów

    private inner class Tresc(val p: Plik, val dlugosc: Long, val od: Long, val raz: Boolean, val sprawdz: () -> Unit, val postep: (Long) -> Unit) : RequestBody() {
        override fun contentType() = "application/octet-stream".toMediaType()
        override fun contentLength() = dlugosc - od
        override fun isOneShot() = raz      // inaczej OkHttp po zerwaniu sam wysłałby całość od nowa, zamiast reszty
        override fun writeTo(sink: BufferedSink) = otworz(p).first.use { i ->
            val b = ByteArray(256 * 1024); var n = 0L
            while (n < od) { val k = i.skip(od - n); if (k > 0) n += k else if (i.read() >= 0) n++ else throw IOException("plik zmienił się w trakcie") }
            while (n < dlugosc) { sprawdz(); val k = i.read(b, 0, minOf(b.size.toLong(), dlugosc - n).toInt()); if (k < 0) throw IOException("plik zmienił się w trakcie"); sink.write(b, 0, k); n += k; postep(n) }
        }
    }

    /** Jeden plik. Duże idą z numerem, po którym komputer pamięta, ile już ma: po zerwaniu połączenia (także jutro) leci tylko reszta. */
    private suspend fun jeden(p: Plik, dl: Long, album: Long, sprawdz: () -> Unit, postep: (Long) -> Unit): JsonObject {
        val klucz = "$telefon:${p.klucz}:${p.czas}"; fun pytaj() = Json.parseToJsonElement(klient.wyslij("api/g/wyslij/stan", buildJsonObject { put("klucz", klucz) }.toString())).jsonObject["mam"]?.jsonPrimitive?.longOrNull ?: -1L
        var od = if (dl < DUZY) -1L else try { pytaj() } catch (e: BladKatalogatora) { if (e.kod == 404) -1L else throw e }      // starszy program: po staremu, w całości
        var proby = 0
        while (true) {
            sprawdz()
            try {
                val q = listOf("nazwa" to p.nazwa, "mtime" to "${p.czas}") + (if (album > 0) listOf("album" to "$album") else emptyList()) + if (od >= 0) listOf("klucz" to klucz, "od" to "$od", "rozmiar" to "$dl") else emptyList()
                val o = Json.parseToJsonElement(klient.zapytaj("api/g/wyslij", Tresc(p, dl, maxOf(od, 0), od >= 0, sprawdz, postep), *q.toTypedArray(), http = http)).jsonObject
                if (o["ok"]?.jsonPrimitive?.booleanOrNull == true || od < 0) return o
                if (++proby > 60) throw IOException("komputer nie przyjął całego pliku"); if ("zajete" in o) delay(pauza); od = o["mam"]?.jsonPrimitive?.longOrNull ?: 0
            } catch (e: IOException) {
                sprawdz(); if (e is BladKatalogatora || od < 0 || ++proby > 5) throw e
                delay(pauza * proby); od = runCatching { pytaj() }.getOrDefault(od)
            }
        }
    }

    suspend fun wyslij(pliki: List<Plik>, album: Long = 0) = withContext(Dispatchers.IO) {
        val razem = pliki.sumOf { it.rozmiar }; var przed = 0L; var polaczenie: IOException? = null
        stan.value = Postep(true, 0, pliki.size, bajtyRazem = razem)
        try {
            for ((i, p) in pliki.withIndex()) {
                ensureActive(); stan.update { it.copy(numer = i + 1, nazwa = p.nazwa, bajty = przed) }
                try {
                    val dl = otworz(p).let { (s, n) -> s.close(); if (n > 0) n else p.rozmiar }
                    val juz = jeden(p, dl, album, { ensureActive() }) { n -> stan.update { it.copy(bajty = przed + n) } }["juz_jest"]?.jsonPrimitive?.booleanOrNull == true
                    wyslane.dodaj(p); stan.update { if (juz) it.copy(juz = it.juz + 1) else it.copy(wyslane = it.wyslane + 1) }
                } catch (e: IOException) {
                    ensureActive()
                    if (e !is BladKatalogatora && brakSieci(e)) { polaczenie = e; break }     // komputer zniknął: reszta też by się nie udała
                    stan.update { it.copy(bledy = it.bledy + "${p.nazwa}: ${opisBledu(e)}") }
                    if (e is BladKatalogatora && e.kod in listOf(401, 403)) break
                } catch (e: SecurityException) { stan.update { it.copy(bledy = it.bledy + "${p.nazwa}: brak zgody na odczyt") } }
                przed += p.rozmiar
            }
            polaczenie?.let { e -> stan.update { it.copy(bledy = it.bledy + opisBledu(e)) } }
            if (stan.value.wyslane > 0) runCatching { klient.wyslij("api/przegladarka/skanuj", "{\"szybko\":true}") }      // od razu widoczne w Przeglądarce
            stan.update { it.copy(trwa = false, zakonczone = true) }
        } catch (e: CancellationException) { stan.update { it.copy(trwa = false, zakonczone = true, przerwane = true) }; throw e }
    }
    companion object { const val DUZY = 8L shl 20 }
    private fun brakSieci(e: IOException) = e is java.net.ConnectException || e is java.net.NoRouteToHostException || e is java.net.UnknownHostException || e is java.net.SocketTimeoutException || e is java.net.SocketException
}

class UslugaWysylania : Service() {
    private val zakres = CoroutineScope(SupervisorJob() + Dispatchers.Default); private var praca: Job? = null
    override fun onBind(i: Intent?) = null

    override fun onStartCommand(i: Intent?, f: Int, nr: Int): Int {
        val w = (application as Aplikacja).wysylacz
        if (i?.action == STOP) { praca?.cancel(); if (praca == null) stopSelf(); return START_NOT_STICKY }
        getSystemService(NotificationManager::class.java).createNotificationChannel(NotificationChannel(KANAL, "Wysyłanie zdjęć", NotificationManager.IMPORTANCE_LOW))
        ServiceCompat.startForeground(this, 1, powiadomienie(w.stan.value), if (Build.VERSION.SDK_INT >= 29) ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC else 0)
        if (praca?.isActive == true) return START_NOT_STICKY
        val nieSpij = getSystemService(PowerManager::class.java).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "katalogator:wysylanie").apply { acquire(6 * 3600_000L) }
        praca = zakres.launch {
            val p = launch { while (true) { delay(1000); getSystemService(NotificationManager::class.java).notify(1, powiadomienie(w.stan.value)) } }
            try { w.wyslij(w.kolejka, w.album) } finally { p.cancel(); if (nieSpij.isHeld) nieSpij.release(); ServiceCompat.stopForeground(this@UslugaWysylania, ServiceCompat.STOP_FOREGROUND_REMOVE); stopSelf() }
        }
        return START_NOT_STICKY
    }
    /** Android 15: system kończy długie przesyłanie w tle po 6 h. */
    override fun onTimeout(startId: Int, fgsType: Int) { praca?.cancel() }
    override fun onDestroy() { zakres.cancel() }

    private fun powiadomienie(p: Postep): Notification = NotificationCompat.Builder(this, KANAL).setSmallIcon(R.drawable.ikona_powiadomienia).setOngoing(true).setOnlyAlertOnce(true)
        .setContentTitle("Wysyłam zdjęcia na komputer").setContentText(if (p.razem > 0) "${p.numer} z ${p.razem} · ${(p.ulamek * 100).toInt()}%" else "Przygotowuję…").setProgress(100, (p.ulamek * 100).toInt(), p.razem == 0)
        .setContentIntent(PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE))
        .addAction(0, "Przerwij", PendingIntent.getService(this, 1, Intent(this, UslugaWysylania::class.java).setAction(STOP), PendingIntent.FLAG_IMMUTABLE)).build()

    companion object { const val STOP = "stop"; private const val KANAL = "wysylanie" }
}
