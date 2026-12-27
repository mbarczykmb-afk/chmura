package pl.katalogator.madera

import kotlinx.serialization.json.*
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.IOException
import java.util.concurrent.TimeUnit

class BladKatalogatora(val kod: Int, tekst: String) : IOException(tekst)

/** Połączenie z Katalogatorem na komputerze (serwer „Telefon”: adres + PIN). Token trafia tylko pod ten adres. */
class Klient(var adres: String = "", var token: String = "", var pin: String = "", private val nowyToken: (String) -> Unit = {}) {
    val http: OkHttpClient = OkHttpClient.Builder().connectTimeout(8, TimeUnit.SECONDS).readTimeout(60, TimeUnit.SECONDS)
        .addInterceptor { l ->
            val b = baza(); val z = l.request()
            if (b != null && token.isNotEmpty() && z.url.host == b.host && z.url.port == b.port) l.proceed(z.newBuilder().header("X-Token", token).build())
            else l.proceed(z)
        }.build()

    val skonfigurowany get() = baza() != null && (token.isNotEmpty() || pin.isNotEmpty())
    var zakres = "przegladarka"      // ten sam zbiór dla listy zdjęć i miniatur — numery zdjęć są w każdym inne

    fun baza(): HttpUrl? = normalizuj(adres).toHttpUrlOrNull()

    fun url(sciezka: String, vararg q: Pair<String, String>): String? =
        baza()?.newBuilder()?.encodedPath("/$sciezka")?.apply { q.forEach { (a, b) -> addQueryParameter(a, b) } }?.build()?.toString()

    fun miniatura(id: Long, film: Boolean = false) = url(if (film) "api/g/miniatura-filmu" else "api/g/miniatura", "id" to "$id", "z" to zakres)
    fun podglad(id: Long, film: Boolean = false) = url(if (film) "api/g/miniatura-filmu" else "api/g/podglad", "id" to "$id", "z" to zakres)
    fun strona(nr: Int) = url("api/g/madera/strona", "nr" to "$nr")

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

    fun pobierz(sciezka: String, vararg q: Pair<String, String>): String {
        if (token.isEmpty()) zaloguj()
        repeat(2) { proba ->
            http.newCall(Request.Builder().url(url(sciezka, *q) ?: throw IOException("Nieprawidłowy adres Katalogatora.")).build()).execute().use { r ->
                val t = r.body?.string().orEmpty()
                if (r.isSuccessful) return t
                if (r.code == 401 && proba == 0 && pin.isNotEmpty()) return@repeat zaloguj()     // nowy PIN / restart programu
                if (r.code == 404) throw BladKatalogatora(404, "Katalogator na komputerze jest za stary — zaktualizuj go do wersji 1.65 lub nowszej.")
                throw BladKatalogatora(r.code, blad(t) ?: "Katalogator odpowiedział błędem ${r.code}.")
            }
        }
        throw BladKatalogatora(401, "Nie udało się zalogować — sprawdź PIN.")
    }

    private fun blad(t: String) = runCatching { Json.parseToJsonElement(t).jsonObject["blad"]?.jsonPrimitive?.content }.getOrNull()

    companion object {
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
