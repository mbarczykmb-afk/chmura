package pl.katalogator.madera

import android.Manifest
import android.annotation.SuppressLint
import android.app.*
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.pm.ServiceInfo
import android.location.LocationListener
import android.location.LocationManager
import android.media.RingtoneManager
import android.os.*
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat
import androidx.core.content.ContextCompat
import kotlinx.coroutines.flow.MutableStateFlow

/** Gdzie jesteś względem trasy. [odchylenie] w metrach, [zostalo] do mety w metrach. */
data class NaTrasie(val odchylenie: Int, val przeszedl: Int, val zostalo: Int, val poza: Boolean, val rozpoczete: Boolean)

/** Sama logika, bez Androida. Alarm dopiero po trzech kolejnych odczytach poza trasą, żeby pojedynczy skok GPS nie straszył. */
class Nawigator(odcinki: List<List<Punkt>>) {
    private val p = odcinki.flatMap { probkuj(it, 10.0) }
    private val droga = DoubleArray(p.size).also { d -> for (i in 1 until p.size) d[i] = d[i - 1] + odleglosc(p[i - 1], p[i]) }
    private var gdzie = -1; private var pozaIle = 0; private var naTrasie = false; private var poza = false
    val dlugosc get() = droga.lastOrNull()?.toInt() ?: 0

    fun polozenie(q: Punkt, dokladnosc: Double = 10.0): NaTrasie {
        // szukamy najpierw w pobliżu ostatniego miejsca: na trasie, która się krzyżuje albo wraca tą samą drogą, nie przeskakujemy na inny odcinek
        val calosc = p.indices.minBy { odleglosc(p[it], q) }; var i = calosc
        if (gdzie >= 0) { val okno = (gdzie - 60).coerceAtLeast(0)..(gdzie + 120).coerceAtMost(p.lastIndex); val blisko = okno.minBy { odleglosc(p[it], q) + if (it < gdzie) (gdzie - it) * 1.0 else (it - gdzie) * .1 }; if (odleglosc(p[blisko], q) <= odleglosc(p[calosc], q) + 25) i = blisko }
        val m = odleglosc(p[i], q); val prog = PROG + (dokladnosc - 20).coerceIn(0.0, 40.0)
        if (m <= prog) { naTrasie = true; pozaIle = 0; poza = false; gdzie = i } else if (naTrasie && ++pozaIle >= 3) poza = true
        return NaTrasie(m.toInt(), droga[i].toInt(), (droga.last() - droga[i]).toInt(), poza, naTrasie)
    }
    companion object { const val PROG = 60.0 }
}

/** Prowadzenie po szlaku także przy zgaszonym ekranie; działa bez zasięgu, potrzebny jest tylko GPS. */
class UslugaProwadzenia : Service(), LocationListener {
    data class Stan(val szlak: String = "", val nazwa: String = "", val trasa: NaTrasie? = null)
    private var nav: Nawigator? = null; private var ostatniAlarm = 0L; private var bylPoza = false
    override fun onBind(i: Intent?) = null

    override fun onStartCommand(i: Intent?, f: Int, nr: Int): Int {
        if (i?.action == STOP || i == null) { stopSelf(); return START_NOT_STICKY }
        val m = getSystemService(NotificationManager::class.java)
        m.createNotificationChannel(NotificationChannel(KANAL, "Prowadzenie po szlaku", NotificationManager.IMPORTANCE_LOW))
        m.createNotificationChannel(NotificationChannel(ALARM, "Alarm: zejście ze szlaku", NotificationManager.IMPORTANCE_HIGH).apply { enableVibration(true); vibrationPattern = longArrayOf(0, 500, 200, 500, 200, 800) })
        stan.value = Stan(i.getStringExtra("id").orEmpty(), i.getStringExtra("nazwa").orEmpty()); nav = Nawigator(i.getStringArrayExtra("slad").orEmpty().map(::dekoduj)); bylPoza = false
        try { ServiceCompat.startForeground(this, NR, powiadomienie("Szukam sygnału GPS…"), if (Build.VERSION.SDK_INT >= 29) ServiceInfo.FOREGROUND_SERVICE_TYPE_LOCATION else 0) }
        catch (e: Exception) { stopSelf(); return START_NOT_STICKY }      // brak zgody albo system wznowił usługę w tle
        sluchaj(); return START_REDELIVER_INTENT
    }
    @SuppressLint("MissingPermission") private fun sluchaj() {
        if (!zgoda(this)) { stopSelf(); return }
        val l = getSystemService(LocationManager::class.java); l.removeUpdates(this)
        val zr = listOfNotNull(if (Build.VERSION.SDK_INT >= 31) LocationManager.FUSED_PROVIDER else null, LocationManager.GPS_PROVIDER).filter { it in l.allProviders }
        zr.firstOrNull()?.let { l.requestLocationUpdates(it, 4000L, 5f, this, Looper.getMainLooper()) } ?: stopSelf()
    }

    override fun onLocationChanged(l: android.location.Location) {
        if (l.hasAccuracy() && l.accuracy > 100) return      // zbyt niepewny odczyt
        val t = nav?.polozenie(Punkt(l.latitude, l.longitude), if (l.hasAccuracy()) l.accuracy.toDouble() else 10.0) ?: return
        stan.value = stan.value.copy(trasa = t); val m = getSystemService(NotificationManager::class.java); m.notify(NR, powiadomienie(opis(t)))
        if (t.poza && SystemClock.elapsedRealtime() - ostatniAlarm > 60_000 || t.poza && !bylPoza) { ostatniAlarm = SystemClock.elapsedRealtime()
            m.notify(NR + 1, NotificationCompat.Builder(this, ALARM).setSmallIcon(R.drawable.ikona_szlak).setContentTitle("Zejście ze szlaku").setContentText("Jesteś ${t.odchylenie} m od trasy. Wróć na szlak albo sprawdź mapę.")
                .setPriority(NotificationCompat.PRIORITY_HIGH).setCategory(NotificationCompat.CATEGORY_ALARM).setVibrate(longArrayOf(0, 500, 200, 500, 200, 800)).setSound(RingtoneManager.getDefaultUri(RingtoneManager.TYPE_NOTIFICATION)).setContentIntent(otworz()).setAutoCancel(true).build()) }
        else if (!t.poza && bylPoza) m.cancel(NR + 1)
        bylPoza = t.poza
    }
    @Deprecated("Deprecated in Java") override fun onStatusChanged(p: String?, s: Int, e: Bundle?) {}      // Android 8–9 woła je mimo wszystko
    override fun onProviderEnabled(p: String) {}
    override fun onProviderDisabled(p: String) { getSystemService(NotificationManager::class.java).notify(NR, powiadomienie("Włącz lokalizację w telefonie.")) }
    override fun onDestroy() { getSystemService(LocationManager::class.java).removeUpdates(this); getSystemService(NotificationManager::class.java).cancel(NR + 1); stan.value = Stan() }

    private fun otworz() = PendingIntent.getActivity(this, 5, Intent(this, WyspaActivity::class.java).putExtra("wyspa", WYSPA.klucz).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP), PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
    private fun powiadomienie(t: String): Notification = NotificationCompat.Builder(this, KANAL).setSmallIcon(R.drawable.ikona_szlak).setOngoing(true).setOnlyAlertOnce(true).setContentTitle(stan.value.nazwa).setContentText(t).setContentIntent(otworz())
        .addAction(0, "Zakończ", PendingIntent.getService(this, 6, Intent(this, UslugaProwadzenia::class.java).setAction(STOP), PendingIntent.FLAG_IMMUTABLE)).build()

    companion object {
        private const val STOP = "stop"; private const val KANAL = "prowadzenie"; private const val ALARM = "alarm-szlak"; private const val NR = 41
        val stan = MutableStateFlow(Stan())
        val zgody: Array<String> get() = buildList { add(Manifest.permission.ACCESS_FINE_LOCATION); add(Manifest.permission.ACCESS_COARSE_LOCATION); if (Build.VERSION.SDK_INT >= 33) add(Manifest.permission.POST_NOTIFICATIONS) }.toTypedArray()
        fun zgoda(c: Context) = ContextCompat.checkSelfPermission(c, Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED
        fun start(c: Context, s: Szlak) = ContextCompat.startForegroundService(c, Intent(c, UslugaProwadzenia::class.java).putExtra("id", s.id).putExtra("nazwa", "${s.ref} ${s.nazwa}".trim()).putExtra("slad", (if (s.warianty) s.slad.take(1) else s.slad).toTypedArray()))
        fun stop(c: Context) { c.stopService(Intent(c, UslugaProwadzenia::class.java)) }
        private fun m(v: Int) = if (v >= 1000) "%.1f km".format(java.util.Locale("pl"), v / 1000.0) else "$v m"
        fun opis(t: NaTrasie) = when { !t.rozpoczete -> "Do szlaku masz ${m(t.odchylenie)}"; t.poza -> "Poza szlakiem: ${m(t.odchylenie)} od trasy"; t.zostalo < 40 -> "Jesteś na końcu trasy"; else -> "Na szlaku. Za Tobą ${m(t.przeszedl)}, do końca ${m(t.zostalo)}" }
    }
}
