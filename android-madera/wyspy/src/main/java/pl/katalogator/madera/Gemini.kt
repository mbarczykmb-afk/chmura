package pl.katalogator.madera

import kotlinx.serialization.json.*
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.IOException
import java.util.concurrent.TimeUnit

/**
 * Darmowe Gemini API z własnym kluczem użytkownika (Google AI Studio). AI tylko wybiera i układa punkty z podanej listy:
 * nieznane identyfikatory są odrzucane, a godziny, dojazdy i koszty liczy [Planer]. Klucz idzie w nagłówku wyłącznie do Google.
 */
class Gemini(http: OkHttpClient, private val klucz: String, private val adres: String = "https://generativelanguage.googleapis.com/") {
    private val http = http.newBuilder().readTimeout(90, TimeUnit.SECONDS).build()

    fun plan(planer: Planer, st: Stan, p: Preferencje): PlanDnia {
        val k = planer.kandydaci(p).ifEmpty { throw IOException("Żaden otwarty szlak nie pasuje do tych ustawień.") }
        val m = if (p.przystanki) planer.miejscaDlaAI(k) else emptyList()
        val (model, tekst) = zapytaj(polecenie(planer, st, p, k, m))
        return odczytaj(tekst, planer, p, k, m, model, if (p.przystanki) planer.ciekaweDlaAI(k) else emptyList())
    }

    fun odczytaj(tekst: String, planer: Planer, p: Preferencje, k: List<Szlak>, m: List<Miejsce>, model: String, c: List<Ciekawe> = emptyList()): PlanDnia {
        val o = runCatching { Json.parseToJsonElement(tekst.trim().removePrefix("```json").removeSuffix("```")).jsonObject }.getOrNull() ?: throw IOException("AI odpowiedziało w nieczytelny sposób. Spróbuj ponownie.")
        fun t(j: JsonObject, n: String) = (j[n] as? JsonPrimitive)?.contentOrNull.orEmpty().trim()
        val znane = k.map { it.id }.toSet(); val miejsca = m.map { "${it.id}" }.toSet()
        val przyst = (o["etapy"] as? JsonArray).orEmpty().mapNotNull { e ->
            val j = e as? JsonObject ?: return@mapNotNull null; val id = t(j, "id")
            when { c.any { it.id == id } -> Przystanek("miejsce", id, t(j, "uwaga").take(300)); id in znane -> Przystanek("szlak", id, t(j, "uwaga").take(300)); id.removePrefix("m") in miejsca && id.startsWith("m") -> Przystanek("miejsce", id.removePrefix("m"), t(j, "uwaga").take(300)); else -> null }
        }.take(8)
        val rady = (o["rady"] as? JsonArray).orEmpty().mapNotNull { (it as? JsonPrimitive)?.contentOrNull?.trim()?.take(300) }.filter { it.isNotEmpty() }.take(5)
        return planer.rozpisz(t(o, "tytul").take(80).ifEmpty { "Plan dnia" }, przyst, p, t(o, "uzasadnienie").take(900), rady, "AI ($model)")
            ?: throw IOException("AI nie wybrało żadnego szlaku z listy. Spróbuj ponownie albo użyj planu bez AI.")
    }

    fun polecenie(planer: Planer, st: Stan, p: Preferencje, k: List<Szlak>, m: List<Miejsce>): String = buildString {
        appendLine("Ułóż po polsku plan jednodniowej wycieczki ${if (p.rodzaj == "trail") "samochodem i trailowo (biegi górskie)" else "samochodem i pieszo"} ${WYSPA.naWyspie}. Wybieraj WYŁĄCZNIE punkty z list poniżej i podawaj ich dokładne id.")
        appendLine("Data: ${p.data}. Nocleg i powrót: ${p.baza}. Wyjazd: ${Planer.godzina(p.wyjazd)}. Czas na cały dzień z dojazdami: ${p.godzin} h. Najwyższa trudność: ${p.trudnosc} z 3. Osób: ${p.osob}.")
        if (p.zyczenia.isNotBlank()) appendLine("Życzenia: ${p.zyczenia.take(500)}")
        appendLine("Zasady: zwykle 1–3 szlaki, w kolejności jazdy, blisko siebie; suma marszu i dojazdów ma się zmieścić w czasie. ${if (WYSPA.rodzaje) "Bieg trailowy wybieraj najwyżej jeden i bez drugiej trasy. " else ""}Unikaj szlaków ze złą prognozą. Szlaki w jedną stronę wymagają taksówki na powrót. " +
            "Nie podawaj godzin, cen, numerów telefonów ani informacji, których nie ma na listach – godziny i koszty policzy aplikacja. Uwaga do etapu: jedno krótkie zdanie, dlaczego warto albo o czym pamiętać.")
        appendLine("SZLAKI (id | nazwa | start | km razem | minuty marszu | trudność | jazda z noclegu min | uwagi | prognoza):")
        val dom = Planer.BAZY[p.baza] ?: Planer.BAZY.values.first()
        for (s in k) appendLine(listOf(s.id, "${s.ref} ${s.nazwa}", s.start, s.kmRazem, s.czasMin, s.trudnosc, Planer.jazda(dom, planer.start(s)!!).first,
            listOfNotNull(if (s.rodzaj == "trail") "bieg trailowy" else null, if (planer.wJednaStrone(s)) "w jedną stronę do: ${s.meta}" else null, if (st.przejscia[s.id]?.zaliczony == true) "już przebyty" else null, if (s.uwaga.isNotEmpty()) "są uwagi zarządcy" else null).joinToString("; "),
            planer.prognoza(s)?.opis() ?: "brak").joinToString(" | "))
        if (p.przystanki) { appendLine("CIEKAWE MIEJSCA (id | nazwa | rodzaj):"); appendLine(ciekawe(planer, k)) }
        if (m.isNotEmpty()) { appendLine("MIEJSCA na przystanek (id | nazwa | rodzaj | najbliższy szlak):")
            for (x in m) appendLine("m${x.id} | ${x.nazwa.take(60)} | ${x.kategoria} | ${k.minByOrNull { odleglosc(planer.start(it)!!, x.punkt!!) }!!.id}") }
    }

    private fun ciekawe(planer: Planer, k: List<Szlak>) = planer.ciekaweDlaAI(k).joinToString("\n") { "${it.id} | ${it.nazwa} | ${Dzial.z(it.kategoria).nazwa}" }

    private val SCHEMAT = buildJsonObject {
        fun s(n: String) = buildJsonObject { put("type", n) }
        put("type", "OBJECT"); putJsonArray("required") { add("tytul"); add("uzasadnienie"); add("etapy"); add("rady") }
        putJsonObject("properties") {
            put("tytul", s("STRING")); put("uzasadnienie", s("STRING")); putJsonObject("rady") { put("type", "ARRAY"); put("items", s("STRING")) }
            putJsonObject("etapy") { put("type", "ARRAY"); putJsonObject("items") { put("type", "OBJECT"); putJsonArray("required") { add("id"); add("uwaga") }
                putJsonObject("properties") { put("id", s("STRING")); put("uwaga", s("STRING")) } } }
        }
    }

    /** Kolejne darmowe modele Flash, aż któryś odpowie: limity są osobne dla każdego modelu. → (model, tekst) */
    fun zapytaj(polecenie: String): Pair<String, String> {
        val tresc = buildJsonObject {
            putJsonArray("contents") { addJsonObject { put("role", "user"); putJsonArray("parts") { addJsonObject { put("text", polecenie) } } } }
            putJsonObject("generationConfig") { put("responseMimeType", "application/json"); put("responseSchema", SCHEMAT) }
        }.toString()
        var limit = false; var ostatni = ""
        for (model in modele().take(5)) {
            val (kod, t) = wyslij("v1beta/models/$model:generateContent", tresc)
            if (kod == 200) {
                val tekst = runCatching { Json.parseToJsonElement(t).jsonObject["candidates"]!!.jsonArray[0].jsonObject["content"]!!.jsonObject["parts"]!!.jsonArray.map { it.jsonObject }
                    .filter { (it["thought"] as? JsonPrimitive)?.booleanOrNull != true }.mapNotNull { (it["text"] as? JsonPrimitive)?.contentOrNull }.joinToString("") }.getOrDefault("")
                if (tekst.isNotBlank()) return model to tekst
                ostatni = "AI nie dało odpowiedzi."; continue
            }
            sprawdzKlucz(kod, t); if (kod == 429) limit = true else ostatni = "Serwis AI odpowiedział błędem $kod."
        }
        throw IOException(if (limit) "Darmowy limit AI jest na razie wyczerpany. Spróbuj później albo użyj planu bez AI." else ostatni.ifEmpty { "Brak dostępnego darmowego modelu AI." })
    }

    /** Lista z serwera, bo nazwy modeli zmieniają się co kilka miesięcy. Najpierw najnowszy Flash, potem Flash-Lite. */
    fun modele(): List<String> {
        val (kod, t) = wyslij("v1beta/models?pageSize=1000", null); sprawdzKlucz(kod, t)
        if (kod != 200) throw IOException("Serwis AI odpowiedział błędem $kod.")
        val wz = Regex("gemini-(\\d+(?:\\.\\d+)?)-flash(-lite)?(?:-\\d{3})?")
        val l = Json.parseToJsonElement(t).jsonObject["models"]?.jsonArray.orEmpty().map { it.jsonObject }
            .filter { o -> (o["supportedGenerationMethods"] as? JsonArray).orEmpty().any { it.jsonPrimitive.content == "generateContent" } }
            .mapNotNull { o -> val n = o["name"]!!.jsonPrimitive.content.removePrefix("models/"); wz.matchEntire(n)?.let { Triple(n, it.groupValues[1].toDouble(), it.groupValues[2].isNotEmpty()) } }
        val flash = l.filter { !it.third }.sortedByDescending { it.second }.map { it.first }; val lite = l.filter { it.third }.sortedByDescending { it.second }.map { it.first }
        return (flash.take(2) + lite.take(2) + flash.drop(2)).ifEmpty { listOf("gemini-flash-latest", "gemini-flash-lite-latest") }
    }

    private fun sprawdzKlucz(kod: Int, t: String) {
        if (kod == 401 || (kod == 400 && "API_KEY_INVALID" in t) || (kod == 403 && "PERMISSION_DENIED" in t)) throw IOException("Google nie przyjął klucza AI. Sprawdź, czy jest skopiowany w całości.")
        if (kod == 400 && "FAILED_PRECONDITION" in t) throw IOException("Darmowe Gemini nie działa w kraju, w którym teraz jesteś. Użyj planu bez AI.")
    }

    private fun wyslij(sciezka: String, tresc: String?): Pair<Int, String> {
        val b = Request.Builder().url(adres + sciezka).header("x-goog-api-key", klucz)
        if (tresc != null) b.post(tresc.toRequestBody("application/json".toMediaType()))
        return http.newCall(b.build()).execute().use { it.code to it.body?.string().orEmpty() }
    }
}
