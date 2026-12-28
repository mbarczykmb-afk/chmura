package pl.katalogator.madera

import android.app.Application
import android.content.Context
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import coil.ImageLoader
import coil.ImageLoaderFactory
import coil.disk.DiskCache
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import okhttp3.Request
import org.osmdroid.config.Configuration
import java.io.File
import java.io.IOException
import java.time.LocalDateTime
import java.time.format.DateTimeFormatter

val JSON = Json { ignoreUnknownKeys = true; coerceInputValues = true }

class Aplikacja : Application(), ImageLoaderFactory {
    private val ust by lazy { getSharedPreferences("ust", Context.MODE_PRIVATE) }
    val klient by lazy {
        Klient(ust.getString("adres", "")!!, ust.getString("token", "")!!, ust.getString("pin", "")!!) { ust.edit().putString("token", it).apply() }
            .also { it.zakres = ust.getString("zakres", "przegladarka")!!; it.zapasowy = ust.getString("adres2", "")!! }
    }

    override fun onCreate() {
        super.onCreate()
        Configuration.getInstance().apply {
            userAgentValue = "${WYSPA.aplikacja.replace(" ", "")}/${BuildConfig.VERSION_NAME}"
            osmdroidBasePath = File(filesDir, "mapy"); osmdroidTileCache = File(filesDir, "mapy/kafelki")
            tileFileSystemCacheMaxBytes = 400L shl 20; tileFileSystemCacheTrimBytes = 350L shl 20
            expirationExtendedDuration = 90L * 24 * 3600 * 1000     // obejrzana mapa działa w górach bez zasięgu
        }
    }

    override fun newImageLoader() = ImageLoader.Builder(this).okHttpClient { klient.http }
        .diskCache { DiskCache.Builder().directory(File(filesDir, "obrazy")).maxSizeBytes(600L shl 20).build() }
        .respectCacheHeaders(false).crossfade(true).build()
}

data class Stan(
    val pr: List<Szlak> = emptyList(),
    val inne: List<Szlak> = emptyList(),
    val ciekawe: List<Ciekawe> = emptyList(),
    val statusZ: String = "",
    val wyprawy: Wyprawy = Wyprawy(),
    val zdjecia: List<Zdjecie> = emptyList(),
    val przewodnik: Przewodnik = Przewodnik(),
    val przejscia: Map<String, Przejscie> = emptyMap(),
    val okladki: Map<String, Zdjecie> = emptyMap(),
    val adres: String = "",
    val adres2: String = "",
    val pin: String = "",
    val filmy: Boolean = false,
    val okres: String = "",
    val droga: String? = null,
    val polaczony: Boolean = false,
    val synchronizacja: String = "",
    val trwa: String? = null,
    val komunikat: String? = null,
    val gotowe: Boolean = false,
    val nowaWersja: NowaWersja? = null,
    val coNowego: List<Zmiany> = emptyList(),
    val prefs: Preferencje = Preferencje(),
    val plany: List<PlanDnia> = emptyList(),
    val planTrwa: Boolean = false,
    val planEtap: String? = null,
    val planBlad: String? = null,
    val maKluczAI: Boolean = false,
    val zTapety: Boolean = false,
) {
    /** Zdjęcia do pokazania: filmy tylko na życzenie. */
    val widoczne: List<Zdjecie> by lazy { if (filmy) zdjecia else zdjecia.filter { !it.film } }
    fun szlak(id: String) = pr.find { it.id == id } ?: inne.find { it.id == id }
}

class AppVM(app: Application) : AndroidViewModel(app) {
    private val ust = app.getSharedPreferences("ust", Context.MODE_PRIVATE)
    private val dane = File(app.filesDir, "dane").apply { mkdirs() }
    val klient = (app as? Aplikacja)?.klient ?: Klient()
    private val _stan = MutableStateFlow(Stan(adres = klient.adres, adres2 = klient.zapasowy, filmy = ust.getBoolean("filmy", false), okres = ust.getString("okres", "")!!, maKluczAI = ust.getString("klucz_ai", "")!!.isNotEmpty(), zTapety = ust.getBoolean("tapeta", false), pin = klient.pin, synchronizacja = ust.getString("sync", "")!!, polaczony = klient.token.isNotEmpty()))
    val stan = _stan.asStateFlow()
    private var liczenie: Job? = null

    init {
        viewModelScope.launch {
            withContext(Dispatchers.IO) { wczytaj() }
            przelicz(); odswiezStatus(cicho = true); poAktualizacji(); sprawdzWersje(cicho = true); uzgodnij()
        }
    }

    private inline fun <reified T> plik(n: String): T? = runCatching { JSON.decodeFromString<T>(File(dane, n).readText()) }.getOrNull()
    private fun zapisz(n: String, t: String) { val tmp = File(dane, "$n.tmp"); tmp.writeText(t); tmp.renameTo(File(dane, n)) }

    private fun wczytaj() {
        val s = JSON.decodeFromString<Szlaki>(getApplication<Application>().assets.open("szlaki.json").bufferedReader().readText())
        val st = plik<Statusy>("statusy.json")?.takeIf { it.pobrano.take(10) >= s.stan }
        _stan.update {
            it.copy(pr = zeStatusem(s.pr, st), inne = s.inne, ciekawe = JSON.decodeFromString<List<Ciekawe>>(getApplication<Application>().assets.open("miejsca.json").bufferedReader().readText()), statusZ = st?.pobrano ?: s.stan, wyprawy = naszaWyspa(plik<Wyprawy>("wyprawy.json") ?: Wyprawy()),
                przewodnik = (plik<Przewodnik>("przewodnik.json") ?: Przewodnik()).let { x -> x.copy(miejsca = x.miejsca.filter { it.punkt?.let { q -> WYSPA.naWyspie(q.lat, q.lon) } ?: WYSPA.ifcn }) },
                prefs = (plik<Preferencje>("prefs.json") ?: Preferencje()).let { p -> if (p.baza in WYSPA.bazy) p else p.copy(baza = WYSPA.bazy.keys.first()) }.let { p -> if (p.data >= dzis()) p else p.copy(data = jutro()) }, plany = plik("plany.json") ?: emptyList(),
                zdjecia = runCatching { naszaWyspa(Klient.zdjecia(File(dane, "zdjecia.json").readText())) }.getOrDefault(emptyList()), gotowe = true)
        }
    }

    /** Starszy Katalogator nie zna parametru „wyspa” i odpowiada danymi z Madery — tu zostaje tylko to, co leży na naszej wyspie. */
    private fun naszaWyspa(z: List<Zdjecie>) = z.filter { WYSPA.naWyspie(it.lat, it.lon) }
    private fun naszaWyspa(w: Wyprawy): Wyprawy {
        val a = w.aktywnosci.filter { x -> x.slad.any { WYSPA.naWyspie(it[0], it[1]) } }
        return w.copy(aktywnosci = a, wyprawy = if (WYSPA.ifcn) w.wyprawy else w.wyprawy.filter { t -> a.any { it.data in t.od..t.`do` } || t.dni.any { d -> d.marsze.any { WYSPA.naWyspie(it.od[0], it.od[1]) } } })
    }

    private fun zeStatusem(l: List<Szlak>, s: Statusy?) = if (s == null) l else l.map { t -> s.szlaki[t.ref]?.let { t.copy(otwarty = it.otwarty, uwaga = it.uwaga) } ?: t }

    private fun reczne(): Map<String, Boolean> = ust.all.filterKeys { it.startsWith("r:") }.mapNotNull { (k, v) -> (v as? Boolean)?.let { k.drop(2) to it } }.toMap()

    private fun przelicz() {
        liczenie?.cancel()
        liczenie = viewModelScope.launch(Dispatchers.Default) {
            val s = _stan.value
            val p = Dopasowanie.wszystkie(s.pr + s.inne, s.wyprawy, s.zdjecia, reczne())
            val o = HashMap<String, Zdjecie>()
            val zdj = s.zdjecia.filter { !it.film }
            for (t in s.pr + s.inne) Dopasowanie.przySzlaku(t, zdj).let { l -> if (l.isNotEmpty()) o[t.id] = l[l.size / 2] }
            _stan.update { it.copy(przejscia = p, okladki = o) }
        }
    }

    /** null = wróć do automatycznego rozpoznania */
    fun oznacz(id: String, przebyty: Boolean?) {
        ust.edit().apply { if (przebyty == null) remove("r:$id") else putBoolean("r:$id", przebyty); putLong("rt:$id", System.currentTimeMillis()) }.apply(); przelicz(); uzgodnij()
    }

    // --- wspólne z komputerem: oznaczenia i plan dnia ---
    private fun wspolne(): Wspolne {
        val czasy = ust.all.filterKeys { it.startsWith("rt:") }.mapNotNull { (k, v) -> (v as? Long)?.let { k.drop(3) to it } }.toMap(); val r = reczne()
        return Wspolne((r.keys + czasy.keys).associateWith { Oznaczenie(r[it], czasy[it] ?: 1) }, WspolnePlany(ust.getLong("planT", if (_stan.value.plany.isEmpty()) 0 else 1), _stan.value.plany))      // sprzed tej wersji: bez czasu
    }

    /** Wysyła swoje zmiany i przyjmuje nowsze z komputera. Bez połączenia nic się nie dzieje, uzgodni się następnym razem. */
    private fun uzgodnij() = viewModelScope.launch(Dispatchers.IO) { if (klient.skonfigurowany && klient.token.isNotEmpty()) runCatching { uzgodnijTeraz() } }

    @Synchronized private fun uzgodnijTeraz() {
        val nasze = wspolne()
        val zKomputera = try { JSON.decodeFromString<Wspolne>(klient.wyslij("api/g/madera/stan", JSON.encodeToString(nasze), "wyspa" to WYSPA.klucz)) }
            catch (e: BladKatalogatora) { if (e.kod == 404) return; throw e }      // Katalogator starszy niż 1.68
        val n = wspolne().nowsze(zKomputera)      // w trakcie zapytania można było coś oznaczyć
        if (n.oznaczenia.isNotEmpty()) {
            ust.edit().apply { for ((id, o) in n.oznaczenia) { if (o.v == null) remove("r:$id") else putBoolean("r:$id", o.v); putLong("rt:$id", o.t) } }.apply(); przelicz()
        }
        if (n.plany.t > 0) { zapisz("plany.json", JSON.encodeToString(n.plany.lista)); ust.edit().putLong("planT", n.plany.t).apply(); _stan.update { it.copy(plany = n.plany.lista) } }
    }

    fun odswiezStatus(cicho: Boolean = false) = viewModelScope.launch(Dispatchers.IO) {
        if (!WYSPA.ifcn) return@launch      // Majorka nie ma jednego oficjalnego wykazu zamkniętych szlaków
        if (!cicho) _stan.update { it.copy(trwa = "Sprawdzam status szlaków…") }
        val blad = runCatching {
            klient.http.newCall(Request.Builder().url(StatusIfcn.ADRES).header("User-Agent", "Mozilla/5.0 (Android)").build()).execute().use { r ->
                val m = StatusIfcn.odczytaj(r.body?.string().orEmpty())
                if (m.size < 20) throw IOException("strona IFCN ma inny układ niż zwykle")
                val s = Statusy(teraz(), m); zapisz("statusy.json", JSON.encodeToString(s))
                _stan.update { it.copy(pr = zeStatusem(it.pr, s), statusZ = s.pobrano) }
            }
        }.exceptionOrNull()
        _stan.update { it.copy(trwa = if (cicho) it.trwa else null, komunikat = if (cicho) it.komunikat else if (blad == null) "Status szlaków jest aktualny." else "Nie udało się pobrać statusu: ${opis(blad)}") }
    }

    fun kolory(zTapety: Boolean) { ust.edit().putBoolean("tapeta", zTapety).apply(); _stan.update { it.copy(zTapety = zTapety) } }
    fun pokazFilmy(t: Boolean) { ust.edit().putBoolean("filmy", t).apply(); _stan.update { it.copy(filmy = t) } }
    fun wybierzOkres(o: String) { ust.edit().putString("okres", o).apply(); _stan.update { it.copy(okres = o) } }

    fun polacz(adres: String, adres2: String, pin: String) {
        klient.adres = Klient.normalizuj(adres); klient.zapasowy = Klient.normalizuj(adres2); klient.pin = pin.trim(); klient.token = ""; klient.zapomnijPolaczenie()
        ust.edit().putString("adres", klient.adres).putString("adres2", klient.zapasowy).putString("pin", klient.pin).putString("token", "").apply()
        _stan.update { it.copy(adres = klient.adres, adres2 = klient.zapasowy, pin = klient.pin, polaczony = false) }
        synchronizuj()
    }

    fun synchronizuj() = viewModelScope.launch(Dispatchers.IO) {
        if (!klient.skonfigurowany || _stan.value.trwa != null) return@launch
        fun etap(t: String) = _stan.update { it.copy(trwa = t, komunikat = null) }
        val blad = runCatching {
            etap("Pobieram przebyte trasy…")
            val w = klient.pobierz("api/g/madera/wyprawy", "wyspa" to WYSPA.klucz); val wyp = naszaWyspa(JSON.decodeFromString<Wyprawy>(w)); zapisz("wyprawy.json", w)
            if (klient.zapasowy.isEmpty()) Klient.drugi(klient.adres, wyp.adresy).let { if (it.isNotEmpty()) { klient.zapasowy = Klient.normalizuj(it); ust.edit().putString("adres2", klient.zapasowy).apply() } }
            _stan.update { it.copy(wyprawy = wyp, polaczony = true, adres2 = klient.zapasowy, droga = klient.polaczenie()) }
            etap("Uzgadniam oznaczenia szlaków…"); uzgodnijTeraz()
            etap("Pobieram położenie zdjęć…")
            var zdj = emptyList<Zdjecie>(); var tekst = ""
            for (z in listOf("przegladarka", "biblioteka", "wszystko")) {      // pierwszy zbiór, w którym są zdjęcia z wyspy
                tekst = klient.pobierz("api/g/madera/zdjecia", "z" to z, "wyspa" to WYSPA.klucz); zdj = naszaWyspa(Klient.zdjecia(tekst))
                if (zdj.isNotEmpty()) { klient.zakres = z; ust.edit().putString("zakres", z).apply(); break }
            }
            zapisz("zdjecia.json", tekst); _stan.update { it.copy(zdjecia = zdj) }
            etap("Pobieram przewodnik…")
            val p = klient.pobierz("api/g/madera/przewodnik", "wyspa" to WYSPA.klucz); val prz = JSON.decodeFromString<Przewodnik>(p).let { x -> x.copy(miejsca = x.miejsca.filter { it.punkt?.let { q -> WYSPA.naWyspie(q.lat, q.lon) } ?: WYSPA.ifcn }) }; zapisz("przewodnik.json", p)
            val t = teraz(); ust.edit().putString("sync", t).apply()
            _stan.update { it.copy(przewodnik = prz, synchronizacja = t, komunikat = "Pobrano: ${wyp.wyprawy.size} wyjazdów, ${zdj.size} zdjęć, ${prz.miejsca.size} miejsc z przewodnika.") }
        }.exceptionOrNull()
        _stan.update { it.copy(trwa = null, komunikat = if (blad == null) it.komunikat else opis(blad)) }
        przelicz()
    }

    /** Strony przewodnika do pamięci telefonu — do czytania w górach bez zasięgu. */
    fun pobierzStrony() = viewModelScope.launch(Dispatchers.IO) {
        val nr = _stan.value.przewodnik.miejsca.flatMap { it.strony }.distinct().sorted()
        val f = File(getApplication<Application>().filesDir, "strony").apply { mkdirs() }; var n = 0
        val blad = runCatching {
            for (s in nr) {
                _stan.update { it.copy(trwa = "Strony przewodnika: ${++n} z ${nr.size}") }
                val cel = File(f, "$s.jpg"); if (cel.exists()) continue
                klient.http.newCall(Request.Builder().url(klient.strona(s) ?: break).build()).execute().use { r ->
                    if (r.isSuccessful) { val tmp = File(f, "$s.tmp"); tmp.writeBytes(r.body!!.bytes()); tmp.renameTo(cel) } else if (r.code != 404) throw BladKatalogatora(r.code, "Błąd ${r.code}")
                }
            }
        }.exceptionOrNull()
        _stan.update { it.copy(trwa = null, komunikat = if (blad == null) "Przewodnik jest zapisany w telefonie." else opis(blad)) }
    }

    fun strona(nr: Int): Any? = File(getApplication<Application>().filesDir, "strony/$nr.jpg").takeIf { it.exists() } ?: klient.strona(nr)

    /** Pierwsze uruchomienie nowej wersji: raz pokazujemy, co się zmieniło (nie przy pierwszej instalacji). */
    private fun poAktualizacji() {
        val byla = ust.getString("wersja", null)
        if (byla != null && Aktualizacje.porownaj(BuildConfig.VERSION_NAME, byla) > 0) _stan.update { it.copy(coNowego = Aktualizacje.coNowego(getApplication(), byla)) }
        ust.edit().putString("wersja", BuildConfig.VERSION_NAME).apply()
    }
    fun zamknijCoNowego() = _stan.update { it.copy(coNowego = emptyList()) }

    fun sprawdzWersje(cicho: Boolean = false) = viewModelScope.launch(Dispatchers.IO) {
        val w = runCatching { Aktualizacje.sprawdz(klient.http, BuildConfig.VERSION_NAME) }
        _stan.update { s -> when {
            w.isFailure -> if (cicho) s else s.copy(komunikat = "Nie udało się sprawdzić wersji: ${opis(w.exceptionOrNull()!!)}")
            w.getOrNull() == null -> if (cicho) s else s.copy(komunikat = "Masz najnowszą wersję (${BuildConfig.VERSION_NAME}).")
            cicho && ust.getString("pominieta", "") == w.getOrNull()!!.wersja -> s
            else -> s.copy(nowaWersja = w.getOrNull())
        } }
    }
    fun pozniej() { _stan.value.nowaWersja?.let { ust.edit().putString("pominieta", it.wersja).apply() }; _stan.update { it.copy(nowaWersja = null) } }
    fun aktualizuj() = viewModelScope.launch(Dispatchers.IO) {
        val w = _stan.value.nowaWersja ?: return@launch
        _stan.update { it.copy(nowaWersja = null, trwa = "Pobieram wersję ${w.wersja}…") }
        val blad = runCatching { Aktualizacje.pobierzIZainstaluj(getApplication(), klient.http, w) { p -> _stan.update { it.copy(trwa = "Pobieram wersję ${w.wersja}: $p%") } } }.exceptionOrNull()
        _stan.update { it.copy(trwa = null, komunikat = blad?.let(::opis)) }
    }

    // --- plan dnia ---
    fun ustawPlan(p: Preferencje) { _stan.update { it.copy(prefs = p) }; viewModelScope.launch(Dispatchers.IO) { synchronized(dane) { zapisz("prefs.json", JSON.encodeToString(_stan.value.prefs)) } } }
    fun zapiszKluczAI(k: String) { ust.edit().putString("klucz_ai", k).apply(); _stan.update { it.copy(maKluczAI = k.isNotEmpty(), planBlad = null) } }

    fun planuj(ai: Boolean) = viewModelScope.launch(Dispatchers.IO) {
        if (_stan.value.planTrwa) return@launch
        fun etap(t: String) = _stan.update { it.copy(planTrwa = true, planEtap = t, planBlad = null) }
        etap("Sprawdzam pogodę…")
        val s = _stan.value; val p = s.prefs.let { if (it.data >= dzis()) it else it.copy(data = jutro()) }
        val pogoda = runCatching { Pogoda.pobierz(klient.http, Planer(s).kandydaci(p), p.data) }
        val planer = Planer(s, pogoda.getOrDefault(emptyMap()))
        val wynik = runCatching {
            if (ai) { etap("AI układa plan…"); listOf(Gemini(klient.http, ust.getString("klucz_ai", "")!!).plan(planer, s, p)) }
            else { etap("Układam plan…"); planer.zaproponuj(p).ifEmpty { throw IOException("Nic nie pasuje do tych ustawień. Wydłuż czas, zwiększ trudność albo wyłącz „Tylko nieprzebyte”.") } }
        }
        val plany = wynik.getOrNull()?.map { if (pogoda.isFailure) it.copy(ostrzezenia = it.ostrzezenia + "Nie udało się pobrać prognozy – sprawdź pogodę przed wyjazdem.") else it }
        if (plany != null) runCatching { zapisz("plany.json", JSON.encodeToString(plany)); ust.edit().putLong("planT", System.currentTimeMillis()).apply() }
        _stan.update { it.copy(planTrwa = false, planEtap = null, plany = plany ?: it.plany, planBlad = wynik.exceptionOrNull()?.let { e -> if (e is IOException && e !is java.net.UnknownHostException && e.message != null && e.javaClass == IOException::class.java) e.message else "Brak połączenia z internetem. Plan bez AI działa także offline." }) }
        if (plany != null) uzgodnij()
    }
    private fun dzis() = "${java.time.LocalDate.now()}"
    private fun jutro() = "${java.time.LocalDate.now().plusDays(1)}"

    fun przeczytano() = _stan.update { it.copy(komunikat = null) }

    fun podstaw(s: Stan) { _stan.value = s }      // podgląd ekranów w testach

    private fun teraz() = LocalDateTime.now().format(DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm"))
    private fun opis(e: Throwable) = when (e) {
        is BladKatalogatora -> e.message!!
        is java.net.ConnectException, is java.net.SocketTimeoutException, is java.net.NoRouteToHostException ->
            "Brak połączenia z komputerem. Poza domem włącz Tailscale w telefonie; sprawdź też, czy komputer i Katalogator są włączone."
        is java.net.UnknownHostException -> "Brak internetu albo zły adres."
        else -> e.message ?: e.javaClass.simpleName
    }
}
