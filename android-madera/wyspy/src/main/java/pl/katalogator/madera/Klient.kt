package pl.katalogator.madera

import kotlinx.serialization.json.*
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.IOException
import java.util.concurrent.TimeUnit

class BladKatalogatora(val kod: Int, tekst: String) : IOException(tekst)

/** Połączenie z Katalogatorem na komputerze (serwer „Telefon”: adres + PIN). Token trafia tylko pod ten adres. */
class Klient(var adres: String = "", var token: String = "", var pin: String = "", private val nowyToken: (String) -> Unit = {}) {
    /** Drugi adres tego samego komputera (dom ↔ Tailscale). Adresy zapytań i pamięci zdjęć liczą się zawsze od [adres]. */
    @Volatile var zapasowy: String = ""
    @Volatile private var czynny: HttpUrl? = null

    val http: OkHttpClient = OkHttpClient.Builder().connectTimeout(8, TimeUnit.SECONDS).readTimeout(60, TimeUnit.SECONDS)
        .addInterceptor { l ->
            val b = baza(); val z = l.request()
            if (b == null || z.url.host != b.host || z.url.port != b.port) return@addInterceptor l.proceed(z)
            val adresy = kolejnosc(b)
            var blad: IOException? = null
            for ((i, a) in adresy.withIndex()) {
                val u = z.url.newBuilder().scheme(a.scheme).host(a.host).port(a.port).build()
                val n = z.newBuilder().url(u).apply { if (token.isNotEmpty()) header("X-Token", token) }.build()
                try {
                    val r = (if (adresy.size > 1) l.withConnectTimeout(if (i == 0) 3 else 6, TimeUnit.SECONDS) else l).proceed(n)
                    czynny = a; return@addInterceptor r
                } catch (e: IOException) {
                    if (!brakPolaczenia(e)) throw e      // połączenie było, więc drugi adres nic nie zmieni
                    blad?.let(e::addSuppressed); blad = e; if (czynny == a) czynny = null
                }
            }
            throw blad!!
        }.build()

    /** Najpierw adres, który ostatnio działał, potem Tailscale (szyfrowany, zawsze prowadzi do właściwego komputera), potem reszta. */
    private fun kolejnosc(b: HttpUrl): List<HttpUrl> {
        val l = listOfNotNull(b, normalizuj(zapasowy).toHttpUrlOrNull()).distinct().sortedBy { !tailscale(it.host) }
        val c = czynny; return if (c != null && c in l) listOf(c) + (l - c) else l
    }
    fun polaczenie(): String? = czynny?.let { if (tailscale(it.host)) "Tailscale" else "sieć domowa" }
    fun zapomnijPolaczenie() { czynny = null }

    val skonfigurowany get() = baza() != null && (token.isNotEmpty() || pin.isNotEmpty())
    var zakres = "przegladarka"      // ten sam zbiór dla listy zdjęć i miniatur — numery zdjęć są w każdym inne

    /** Adres, pod którym komputer odpowiedział ostatnio (dla stron w zakładkach — one nie przechodzą przez ten klient). */
    fun czynnyAdres(): HttpUrl? = czynny ?: baza()

    fun baza(): HttpUrl? = normalizuj(adres).toHttpUrlOrNull()

    fun url(sciezka: String, vararg q: Pair<String, String>): String? =
        baza()?.newBuilder()?.encodedPath("/$sciezka")?.apply { q.forEach { (a, b) -> addQueryParameter(a, b) } }?.build()?.toString()

    /** Zdjęcie i klatka filmu są pod tym samym adresem. */
    fun miniatura(id: Long) = url("api/g/miniatura", "id" to "$id", "z" to zakres)
    fun podglad(id: Long, film: Boolean = false) = url(if (film) "api/g/miniatura" else "api/g/podglad", "id" to "$id", "z" to zakres)
    fun strona(nr: Int) = url("api/g/madera/strona", "nr" to "$nr", "wyspa" to WYSPA.klucz)

    fun zaloguj() {
        val u = url("api/g/zaloguj") ?: throw IOException("Nieprawidłowy adres Katalogatora.")
        val tresc = buildJsonObject { put("pin", pin) }.toString().toRequestBody("application/json".toMediaType())
        http.newCall(Request.Builder().url(u).post(tresc).build()).execute().use { r ->
            val t = r.body?.string().orEmpty()
            if (!r.isSuccessful) throw BladKatalogatora(r.code, blad(t) ?: if (r.code == 401) "Zły PIN." else "Katalogator odpowiedział błędem ${r.code}.")
            token = Json.parseToJsonElement(t).jsonObject["t"]?.jsonPrimitive?.content ?: throw IOException("To nie jest adres Katalogatora.")
            nowyToken(token)
        }
    }

    fun pobierz(sciezka: String, vararg q: Pair<String, String>) = zapytaj(sciezka, null, *q)
    fun wyslij(sciezka: String, json: String = "{}", vararg q: Pair<String, String>) = zapytaj(sciezka, json.toRequestBody("application/json".toMediaType()), *q)

    fun zapytaj(sciezka: String, tresc: RequestBody?, vararg q: Pair<String, String>, http: OkHttpClient = this.http): String {
        if (token.isEmpty()) zaloguj()
        repeat(2) { proba ->
            http.newCall(Request.Builder().url(url(sciezka, *q) ?: throw IOException("Nieprawidłowy adres Katalogatora.")).apply { if (tresc != null) post(tresc) }.build()).execute().use { r ->
                val t = r.body?.string().orEmpty()
                if (r.isSuccessful) return t
                if (r.code == 401 && proba == 0 && pin.isNotEmpty()) return@repeat zaloguj()     // nowy PIN / restart programu
                throw BladKatalogatora(r.code, blad(t) ?: if (r.code == 404) "Tego nie ma w tej wersji Katalogatora. Zaktualizuj program na komputerze." else "Katalogator odpowiedział błędem ${r.code}.")
            }
        }
        throw BladKatalogatora(401, "Nie udało się zalogować. Sprawdź PIN.")
    }

    private fun blad(t: String) = runCatching { Json.parseToJsonElement(t).jsonObject["blad"]?.jsonPrimitive?.content }.getOrNull()

    companion object {
        /** Adresy Tailscale: 100.64.0.0/10 i nazwy *.ts.net. */
        fun tailscale(h: String) = h.endsWith(".ts.net") || h.split('.').let { it.size == 4 && it[0] == "100" && (it[1].toIntOrNull() ?: 0) in 64..127 }

        private fun brakPolaczenia(e: IOException) = e is java.net.ConnectException || e is java.net.NoRouteToHostException || e is java.net.UnknownHostException ||
            (e is java.net.SocketTimeoutException && e.message.orEmpty().contains("connect", true))

        /** Z adresów podanych przez komputer: ten drugiego rodzaju niż [mam] (dom → Tailscale, Tailscale → dom). */
        fun drugi(mam: String, adresy: List<String>): String {
            val h = normalizuj(mam).toHttpUrlOrNull()?.host ?: return ""
            return adresy.firstOrNull { a -> normalizuj(a).toHttpUrlOrNull()?.host?.let { it != h && tailscale(it) != tailscale(h) } == true } ?: ""
        }

        /** „100.64.1.2” → „http://100.64.1.2:8765/” */
        fun normalizuj(a: String): String {
            var t = a.trim().trimEnd('/'); if (t.isEmpty()) return ""
            if (!t.contains("://")) t = "http://$t"
            val bezPortu = !Regex(":\\d+$").containsMatchIn(t.substringAfter("://").substringBefore('/'))
            t = t.substringBefore("://") + "://" + t.substringAfter("://").substringBefore('/')
            return if (bezPortu && t.startsWith("http://")) "$t:8765/" else "$t/"
        }

        fun zdjecia(json: String): List<Zdjecie> = Json.parseToJsonElement(json).jsonObject["punkty"]!!.jsonArray.map {
            val p = it.jsonArray
            Zdjecie(p[0].jsonPrimitive.long, p[1].jsonPrimitive.double, p[2].jsonPrimitive.double, p[3].jsonPrimitive.int == 1, p.getOrNull(4)?.jsonPrimitive?.content.orEmpty())
        }
    }
}
