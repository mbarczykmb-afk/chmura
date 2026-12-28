package pl.katalogator.telefon

import android.content.Context
import pl.katalogator.madera.JSON
import android.content.Intent
import androidx.core.content.FileProvider
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import okhttp3.OkHttpClient
import okhttp3.Request
import java.io.File
import java.io.IOException

@Serializable data class Zmiany(val wersja: String, val data: String = "", val zmiany: List<String> = emptyList())
data class NowaWersja(val wersja: String, val zmiany: List<String>, val apk: String, val strona: String)

/** Wydania aplikacji leżą w repozytorium Katalogatora pod tagami „telefon-v…” (osobno od wydań programu na Windows). */
object Aktualizacje {
    const val ADRES = "https://api.github.com/repos/mbarczykmb-afk/chmura/releases?per_page=50"
    private const val TAG = "telefon-v"

    @Serializable private data class Plik(val name: String, @SerialName("browser_download_url") val url: String)
    @Serializable private data class Wydanie(@SerialName("tag_name") val tag: String, val draft: Boolean = false, val body: String? = null, @SerialName("html_url") val strona: String = "", val assets: List<Plik> = emptyList())

    fun porownaj(a: String, b: String): Int {
        val x = a.split('.', '-').map { it.toIntOrNull() ?: 0 }; val y = b.split('.', '-').map { it.toIntOrNull() ?: 0 }
        for (i in 0 until maxOf(x.size, y.size)) { val r = (x.getOrElse(i) { 0 }).compareTo(y.getOrElse(i) { 0 }); if (r != 0) return r }
        return 0
    }

    /** Najnowsze wydanie z plikiem APK, nowsze od [obecna]; lista zmian zbiera wszystkie pominięte wersje. */
    fun wybierz(json: String, obecna: String): NowaWersja? {
        val n = JSON.decodeFromString<List<Wydanie>>(json).filter { w -> !w.draft && w.tag.startsWith(TAG) && w.assets.any { it.name.endsWith(".apk") } }
            .filter { porownaj(it.tag.removePrefix(TAG), obecna) > 0 }.sortedWith { a, b -> porownaj(b.tag.removePrefix(TAG), a.tag.removePrefix(TAG)) }
        val naj = n.firstOrNull() ?: return null
        val zm = n.flatMap { w -> w.body.orEmpty().lines().map { it.trim() }.filter { it.startsWith("- ") || it.startsWith("* ") }.map { it.drop(2) } }
        return NowaWersja(naj.tag.removePrefix(TAG), zm, naj.assets.first { it.name.endsWith(".apk") }.url, naj.strona)
    }

    fun sprawdz(http: OkHttpClient, obecna: String): NowaWersja? =
        http.newCall(Request.Builder().url(ADRES).header("Accept", "application/vnd.github+json").build()).execute().use { r ->
            if (!r.isSuccessful) throw IOException("GitHub odpowiedział błędem ${r.code}"); wybierz(r.body!!.string(), obecna)
        }

    /** Pobiera APK i otwiera systemowy instalator; Android sam sprawdza, czy podpis jest ten sam co w zainstalowanej wersji. */
    fun pobierzIZainstaluj(ctx: Context, http: OkHttpClient, w: NowaWersja, postep: (Int) -> Unit) {
        val f = File(ctx.cacheDir, "aktualizacja").apply { deleteRecursively(); mkdirs() }; val cel = File(f, "Katalogator-${w.wersja}.apk")
        http.newCall(Request.Builder().url(w.apk).build()).execute().use { r ->
            if (!r.isSuccessful) throw IOException("Pobieranie nie powiodło się (${r.code})")
            val b = r.body!!; val razem = b.contentLength(); var n = 0L; var ost = -1
            cel.outputStream().use { o -> b.byteStream().use { i ->
                val buf = ByteArray(64 * 1024)
                while (true) { val k = i.read(buf); if (k < 0) break; o.write(buf, 0, k); n += k; if (razem > 0) (n * 100 / razem).toInt().let { if (it != ost) { ost = it; postep(it) } } }
            } }
            if (razem > 0 && n != razem) throw IOException("Plik pobrał się tylko częściowo — spróbuj ponownie.")
        }
        ctx.startActivity(Intent(Intent.ACTION_VIEW).setDataAndType(FileProvider.getUriForFile(ctx, "${ctx.packageName}.pliki", cel), "application/vnd.android.package-archive")
            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK))
    }

    /** Zmiany nowsze od [poprzednia] — do okna „Co nowego” po aktualizacji. */
    fun coNowego(ctx: Context, poprzednia: String): List<Zmiany> =
        JSON.decodeFromString<List<Zmiany>>(ctx.assets.open("zmiany.json").bufferedReader().readText()).filter { porownaj(it.wersja, poprzednia) > 0 && porownaj(it.wersja, BuildConfig.VERSION_NAME) <= 0 }
}
