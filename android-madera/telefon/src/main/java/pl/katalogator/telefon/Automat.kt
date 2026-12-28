package pl.katalogator.telefon

import android.app.*
import android.app.job.*
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import androidx.core.app.NotificationCompat
import kotlinx.coroutines.*
import kotlinx.serialization.json.*
import java.util.concurrent.TimeUnit

private const val KANAL = "wiadomosci"
fun powiadom(c: Context, nr: Int, tytul: String, tekst: String) { val m = c.getSystemService(NotificationManager::class.java)
    m.createNotificationChannel(NotificationChannel(KANAL, "Wiadomości z komputera", NotificationManager.IMPORTANCE_DEFAULT))
    m.notify(nr, NotificationCompat.Builder(c, KANAL).setSmallIcon(R.drawable.ikona_powiadomienia).setContentTitle(tytul).setContentText(tekst).setStyle(NotificationCompat.BigTextStyle().bigText(tekst)).setAutoCancel(true)
        .setContentIntent(PendingIntent.getActivity(c, nr, Intent(c, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE)).build()) }

abstract class PracaWTle : JobService() {
    private var praca: Job? = null; private val zakres = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    abstract suspend fun zrob(a: Aplikacja)
    override fun onStartJob(p: JobParameters): Boolean { praca = zakres.launch { try { runCatching { zrob(application as Aplikacja) } } finally { withContext(NonCancellable + Dispatchers.Main) { if (praca?.isCancelled != true) jobFinished(p, false) } } }; return true }
    override fun onStopJob(p: JobParameters): Boolean { praca?.cancel(); return true }      // system przerywa (koniec Wi-Fi, limit czasu): dokończy przy następnej okazji
    override fun onDestroy() { zakres.cancel(); super.onDestroy() }
}

/** Nowe zdjęcia z aparatu trafiają na komputer same, gdy telefon jest w domu na Wi-Fi. */
class AutoWysylanie : PracaWTle() {
    override suspend fun zrob(a: Aplikacja) {
        if (!a.ust.getBoolean("auto", false) || a.wysylacz.stan.value.trwa || !a.klient.skonfigurowany || !Galeria.zgoda(a)) return
        val l = doWyslania(Galeria.pliki(a), a.ust.getLong("autoOd", 0), a.ust.getBoolean("autoFilmy", false)) { it in a.wyslane }; if (l.isEmpty()) return
        val pilot = a.klient.pobierz("api/pilot")      // przy okazji wybiera działający adres
        if (a.klient.polaczenie() != "sieć domowa" && maDomowy(a.klient.adres, a.klient.zapasowy)) return      // cudze Wi-Fi: poczekaj do powrotu
        if (zajety(pilot)) return
        a.wysylacz.wyslij(l); val s = a.wysylacz.stan.value
        if (s.wyslane > 0) powiadom(a, 21, "Zdjęcia są na komputerze", "Wysłano: ${plikow(s.wyslane)}." + if (s.bledy.isNotEmpty()) " Nie udało się: ${s.bledy.size}. Spróbuję ponownie później." else "")
        if (a.ust.getBoolean("ulubione", false)) runCatching { a.ulubione.odswiez(a.klient) }
    }
    companion object {
        private const val ID = 4401
        fun doWyslania(l: List<Plik>, od: Long, filmy: Boolean, wyslany: (Plik) -> Boolean) = l.filter { it.aparat && it.czas >= od && (filmy || !it.film) && !wyslany(it) }.sortedBy { it.czas }.take(500)
        fun maDomowy(vararg adresy: String) = adresy.any { a -> a.isNotBlank() && !pl.katalogator.madera.Klient.tailscale(a.substringAfter("://").substringBefore('/').substringBefore(':')) }
        fun ustaw(c: Context, wlacz: Boolean) { val j = c.getSystemService(JobScheduler::class.java) ?: return
            if (!wlacz) j.cancel(ID) else if (j.getPendingJob(ID) == null) j.schedule(JobInfo.Builder(ID, ComponentName(c, AutoWysylanie::class.java)).setPeriodic(TimeUnit.HOURS.toMillis(1)).setRequiredNetworkType(JobInfo.NETWORK_TYPE_UNMETERED).setRequiresBatteryNotLow(true).setPersisted(true).build()) }
    }
}

private fun obiekt(t: String) = Json.parseToJsonElement(t).jsonObject
/** Czy komputer coś teraz robi (przenoszenie, skan projektu…) według /api/pilot. */
fun zajety(pilot: String) = obiekt(pilot).let { o -> o["biezace"].let { it != null && it !is JsonNull } }
fun wynikPracy(pilot: String): Pair<String, String>? { val o = obiekt(pilot)["ostatnie"]?.jsonArray?.firstOrNull()?.jsonObject ?: return null; fun t(k: String) = o[k]?.jsonPrimitive?.contentOrNull.orEmpty()
    return if (t("blad").isNotEmpty()) "Komputer przerwał pracę" to t("blad") else "Komputer skończył" to t("komunikat") }

/** „Powiadom mnie, gdy skończy”: zagląda do komputera co kilka minut, aż praca się zakończy. */
class PilnujKomputera : PracaWTle() {
    override suspend fun zrob(a: Aplikacja) {
        val w = runCatching { a.klient.pobierz("api/pilot") }; val pudla = if (w.isSuccess) 0 else a.ust.getInt("pilnujPudla", 0) + 1; a.ust.edit().putInt("pilnujPudla", pudla).apply()
        if (w.isSuccess && !zajety(w.getOrThrow())) { val (t, o) = wynikPracy(w.getOrThrow()) ?: ("Komputer skończył" to "Porządkowanie zakończone."); powiadom(a, 22, t, o.ifEmpty { "Porządkowanie zakończone." }); a.ust.edit().putBoolean("pilnuj", false).apply() }
        else if (pudla >= 36) { powiadom(a, 22, "Brak kontaktu z komputerem", "Nie wiem, czy praca się skończyła. Sprawdź, czy komputer jest włączony."); a.ust.edit().putBoolean("pilnuj", false).apply() }
        else withContext(NonCancellable) { delay(50); zaplanuj(a, 5) }
    }
    companion object {
        /** Naprzemiennie dwa numery: zadanie nie może zaplanować samego siebie pod tym samym numerem, póki trwa. */
        fun zaplanuj(a: Aplikacja, minut: Long = 2) { val j = a.getSystemService(JobScheduler::class.java) ?: return; val nr = if (a.ust.getInt("pilnujNr", 0) == 4402) 4403 else 4402; a.ust.edit().putInt("pilnujNr", nr).putBoolean("pilnuj", true).apply()
            j.schedule(JobInfo.Builder(nr, ComponentName(a, PilnujKomputera::class.java)).setMinimumLatency(TimeUnit.MINUTES.toMillis(minut)).setOverrideDeadline(TimeUnit.MINUTES.toMillis(minut * 3)).setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY).build()) }
        fun odwolaj(a: Aplikacja) { a.getSystemService(JobScheduler::class.java)?.let { it.cancel(4402); it.cancel(4403) }; a.ust.edit().putBoolean("pilnuj", false).apply() }
    }
}
