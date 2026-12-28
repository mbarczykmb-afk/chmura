package pl.katalogator.madera

import android.app.*
import android.app.job.*
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import androidx.core.app.NotificationCompat
import okhttp3.OkHttpClient
import okhttp3.Request
import java.io.File
import java.time.LocalDate
import java.util.concurrent.TimeUnit

/** Raz dziennie: czy szlak z najbliższych wycieczek nie został zamknięty. Bez zaplanowanej wycieczki nie łączy się z siecią. */
class PilnujSzlakow : JobService() {
    private var watek: Thread? = null
    override fun onStartJob(p: JobParameters): Boolean {
        watek = Thread { runCatching { sprawdz() }; jobFinished(p, false) }.also { it.start() }; return true
    }
    override fun onStopJob(p: JobParameters): Boolean { watek?.interrupt(); return true }

    private fun sprawdz() {
        val dane = File(filesDir, "dane-madera"); val w = JSON.decodeFromString<Map<String, WpisWyc>>(File(dane, "wycieczki.json").readText())
        val szl = JSON.decodeFromString<Szlaki>(assets.open("madera/szlaki.json").bufferedReader().readText()).pr
        if (wPlanie(w, szl, LocalDate.now()).isEmpty()) return
        val http = OkHttpClient.Builder().callTimeout(60, TimeUnit.SECONDS).build()
        val m = http.newCall(Request.Builder().url(StatusIfcn.ADRES).header("User-Agent", "Mozilla/5.0 (Android)").build()).execute().use { StatusIfcn.odczytaj(it.body?.string().orEmpty()) }
        if (m.size < 20) return
        File(dane, "statusy.json").writeText(JSON.encodeToString(Statusy.serializer(), Statusy(java.time.LocalDateTime.now().format(java.time.format.DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm")), m)))
        val zle = wPlanie(w, szl, LocalDate.now()).filter { (_, s) -> m[s.ref]?.otwarty == false }
        val ust = getSharedPreferences("pilnuj", Context.MODE_PRIVATE); val klucz = zle.joinToString("|") { (d, s) -> "$d ${s.id}" }
        if (klucz == ust.getString("bylo", "")) return
        ust.edit().putString("bylo", klucz).apply(); if (zle.isEmpty()) return
        val n = getSystemService(NotificationManager::class.java); n.createNotificationChannel(NotificationChannel("szlaki", "Zamknięte szlaki z planu", NotificationManager.IMPORTANCE_DEFAULT))
        val t = zle.joinToString("\n") { (d, s) -> "${pl.katalogator.madera.ui.data(d)}: ${s.ref} ${s.nazwa}" }
        n.notify(43, NotificationCompat.Builder(this, "szlaki").setSmallIcon(R.drawable.ikona_szlak).setContentTitle("Zamknięty szlak w Twoim planie").setContentText(t.lineSequence().first()).setStyle(NotificationCompat.BigTextStyle().bigText(t)).setAutoCancel(true)
            .setContentIntent(PendingIntent.getActivity(this, 7, Intent(this, WyspaActivity::class.java).putExtra("wyspa", "madera"), PendingIntent.FLAG_IMMUTABLE)).build())
    }

    companion object {
        private const val ID = 4301
        /** Szlaki z dni od dziś przez najbliższe 3 tygodnie. */
        fun wPlanie(w: Map<String, WpisWyc>, szlaki: List<Szlak>, dzis: LocalDate): List<Pair<String, Szlak>> { val idy = szlaki.associateBy { it.id }
            return w.values.mapNotNull { it.v }.flatMap { it.dni }.filter { it.data in "$dzis".."${dzis.plusDays(21)}" }.sortedBy { it.data }.flatMap { d -> d.przystanki.filter { it.rodzaj == "szlak" }.mapNotNull { x -> idy[x.id]?.let { d.data to it } } } }
        fun zaplanuj(c: Context) { val j = c.getSystemService(JobScheduler::class.java) ?: return; if (j.getPendingJob(ID) != null) return
            j.schedule(JobInfo.Builder(ID, ComponentName(c, PilnujSzlakow::class.java)).setPeriodic(TimeUnit.HOURS.toMillis(24)).setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY).build()) }
    }
}
