package pl.katalogator.madera

import android.app.Application
import android.content.Context
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.ensureActive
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

val JSON = Json { ignoreUnknownKeys = true; coerceInputValues = true; encodeDefaults = true }      // komputer dostaje komplet pól

/** Aplikacja, w której mieszkają wyspy: wspólne połączenie z komputerem i ekran jego ustawień. */
interface Gospodarz { val klient: Klient; val wersja: String; fun ustawieniaPolaczenia(ctx: Context); fun drugiAdres(adres: String) {} }

fun przygotujMapy(app: Application, wersja: String) { Configuration.getInstance().apply {
    userAgentValue = "Katalogator/$wersja"
    osmdroidBasePath = File(app.filesDir, "mapy"); osmdroidTileCache = File(app.filesDir, "mapy/kafelki")
    tileFileSystemCacheMaxBytes = 400L shl 20; tileFileSystemCacheTrimBytes = 350L shl 20
    expirationExtendedDuration = 90L * 24 * 3600 * 1000     // obejrzana mapa działa w górach bez zasięgu
} }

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
    val filmy: Boolean = false,
    val okres: String = "",
    val droga: String? = null,
    val polaczony: Boolean = false,
    val synchronizacja: String = "",
    val trwa: String? = null,
    val komunikat: String? = null,
    val gotowe: Boolean = false,
    val prefs: Preferencje = Preferencje(),
    val plany: List<PlanDnia> = emptyList(),
    val wycieczki: Map<String, WpisWyc> = emptyMap(),
    val planTrwa: Boolean = false,
    val planEtap: String? = null,
    val planBlad: String? = null,
    val maKluczAI: Boolean = false,
    val zTapety: Boolean = false,
    val linki: Linki = Linki(),
    val mapaZapas: Boolean = false, val mapaPobiera: Int? = null,
) {
    val przebyte: List<Szlak> by lazy { (pr + inne).filter { przejscia[it.id]?.zaliczony == true } }
    /** Zamknięte szlaki w dniach wycieczki, które dopiero będą. */
    fun zamkniete(w: Wycieczka, dzis: String = "${java.time.LocalDate.now()}") = w.dni.filter { it.data >= dzis }.flatMap { d -> d.przystanki.filter { it.rodzaj == "szlak" }.mapNotNull { x -> szlak(x.id)?.takeIf { !it.otwarty }?.let { d.data to it } } }
    /** Zdjęcia do pokazania: filmy tylko na życzenie. */
    val widoczne: List<Zdjecie> by lazy { if (filmy) zdjecia else zdjecia.filter { !it.film } }
    /** Od najbliższej; usunięte zostają tylko w pliku, żeby komputer też je usunął. */
    val aktywne: List<Pair<String, Wycieczka>> by lazy { wycieczki.mapNotNull { (k, x) -> x.v?.let { k to it } }.sortedByDescending { it.second.od } }
    fun szlak(id: String) = pr.find { it.id == id } ?: inne.find { it.id == id }
}

class AppVM(app: Application) : AndroidViewModel(app) {
    private val wyspa = WYSPA      // zapis na dysk zawsze do danych tej wyspy, z którą ekran wystartował
    private val ust = app.getSharedPreferences("ust-${wyspa.klucz}", Context.MODE_PRIVATE)
    private val dane = File(app.filesDir, "dane-${wyspa.klucz}").apply { mkdirs() }
    val klient = ((app as? Gospodarz)?.klient ?: Klient()).also { it.zakres = ust.getString("zakres", "przegladarka")!! }
    private val _stan = MutableStateFlow(Stan(filmy = ust.getBoolean("filmy", false), okres = ust.getString("okres", "")!!, maKluczAI = ust.getString("klucz_ai", "")!!.isNotEmpty(), zTapety = ust.getBoolean("tapeta", false), synchronizacja = ust.getString("sync", "")!!, polaczony = klient.token.isNotEmpty()))
    val stan = _stan.asStateFlow()
    private var liczenie: Job? = null

    init {
        viewModelScope.launch {
            withContext(Dispatchers.IO) { wczytaj() }
            przelicz(); odswiezStatus(cicho = true)
            if (klient.skonfigurowany && ust.getString("sync", "")!!.isEmpty()) synchronizuj() else uzgodnij()      // pierwszy raz: od razu pobierz dane z komputera
        }
    }

    private inline fun <reified T> plik(n: String): T? = runCatching { JSON.decodeFromString<T>(File(dane, n).readText()) }.getOrNull()
    private fun zapisz(n: String, t: String) { val tmp = File(dane, "$n.tmp"); tmp.writeText(t); tmp.renameTo(File(dane, n)) }

    private fun wczytaj() {
        val s = JSON.decodeFromString<Szlaki>(getApplication<Application>().assets.open("${wyspa.klucz}/szlaki.json").bufferedReader().readText())
        val st = plik<Statusy>("statusy.json")?.takeIf { it.pobrano.take(10) >= s.stan }
        _stan.update {
            it.copy(pr = zeStatusem(s.pr, st), inne = s.inne, ciekawe = JSON.decodeFromString<List<Ciekawe>>(getApplication<Application>().assets.open("${wyspa.klucz}/miejsca.json").bufferedReader().readText()), statusZ = st?.pobrano ?: s.stan, linki = JSON.decodeFromString<Linki>(getApplication<Application>().assets.open("${wyspa.klucz}/linki.json").bufferedReader().readText()), mapaZapas = zapas.jest, wyprawy = naszaWyspa(plik<Wyprawy>("wyprawy.json") ?: Wyprawy()),
                przewodnik = (plik<Przewodnik>("przewodnik.json") ?: Przewodnik()).let { x -> x.copy(miejsca = x.miejsca.filter { it.punkt?.let { q -> wyspa.naWyspie(q.lat, q.lon) } ?: wyspa.ifcn }) },
                prefs = (plik<Preferencje>("prefs.json") ?: Preferencje()).let { p -> if (p.baza in wyspa.bazy) p else p.copy(baza = wyspa.bazy.keys.first()) }.let { p -> if (p.data >= dzis()) p else p.copy(data = jutro()) }, plany = plik("plany.json") ?: emptyList(), wycieczki = plik("wycieczki.json") ?: emptyMap(),
                zdjecia = runCatching { naszaWyspa(Klient.zdjecia(File(dane, "zdjecia.json").readText())) }.getOrDefault(emptyList()), gotowe = true)
        }
    }

    /** Starszy Katalogator nie zna parametru „wyspa” i odpowiada danymi z Madery — tu zostaje tylko to, co leży na naszej wyspie. */
    private fun naszaWyspa(z: List<Zdjecie>) = z.filter { wyspa.naWyspie(it.lat, it.lon) }
    private fun naszaWyspa(w: Wyprawy): Wyprawy {
        val a = w.aktywnosci.filter { x -> x.slad.any { wyspa.naWyspie(it[0], it[1]) } }
        return w.copy(aktywnosci = a, wyprawy = if (wyspa.ifcn) w.wyprawy else w.wyprawy.filter { t -> a.any { it.data in t.od..t.`do` } || t.dni.any { d -> d.marsze.any { wyspa.naWyspie(it.od[0], it.od[1]) } } })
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
        return Wspolne((r.keys + czasy.keys).associateWith { Oznaczenie(r[it], czasy[it] ?: 1) }, WspolnePlany(ust.getLong("planT", if (_stan.value.plany.isEmpty()) 0 else 1), _stan.value.plany), _stan.value.wycieczki)      // sprzed tej wersji: bez czasu
    }

    /** Wysyła swoje zmiany i przyjmuje nowsze z komputera. Bez połączenia nic się nie dzieje, uzgodni się następnym razem. */
    private fun uzgodnij() = viewModelScope.launch(Dispatchers.IO) { if (klient.skonfigurowany && klient.token.isNotEmpty()) runCatching { uzgodnijTeraz() } }

    @Synchronized private fun uzgodnijTeraz() {
        val nasze = wspolne()
        val zKomputera = try { JSON.decodeFromString<Wspolne>(klient.wyslij("api/g/madera/stan", JSON.encodeToString(nasze), "wyspa" to wyspa.klucz)) }
            catch (e: BladKatalogatora) { if (e.kod == 404) return; throw e }      // Katalogator starszy niż 1.68
        val n = wspolne().nowsze(zKomputera)      // w trakcie zapytania można było coś oznaczyć
        if (n.oznaczenia.isNotEmpty()) {
            ust.edit().apply { for ((id, o) in n.oznaczenia) { if (o.v == null) remove("r:$id") else putBoolean("r:$id", o.v); putLong("rt:$id", o.t) } }.apply(); przelicz()
        }
        if (n.wycieczki.isNotEmpty()) { _stan.update { it.copy(wycieczki = it.wycieczki + n.wycieczki) }; zapisz("wycieczki.json", JSON.encodeToString(_stan.value.wycieczki)) }
        if (n.plany.t > 0) { zapisz("plany.json", JSON.encodeToString(n.plany.lista)); ust.edit().putLong("planT", n.plany.t).apply(); _stan.update { it.copy(plany = n.plany.lista) } }
    }

    fun odswiezStatus(cicho: Boolean = false) = viewModelScope.launch(Dispatchers.IO) {
        if (!wyspa.ifcn) return@launch      // Majorka nie ma jednego oficjalnego wykazu zamkniętych szlaków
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

    // --- mapa bez zasięgu ---
    private val zapas = MapaZapas(app.filesDir, wyspa); private var pobieranieMapy: Job? = null
    fun pobierzMape() { if (pobieranieMapy?.isActive == true) return
        pobieranieMapy = viewModelScope.launch(Dispatchers.IO) { _stan.update { it.copy(mapaPobiera = 0) }
            val b = runCatching { zapas.pobierz(klient.http.newBuilder().readTimeout(60, java.util.concurrent.TimeUnit.SECONDS).build(), sprawdz = { ensureActive() }) { p -> _stan.update { it.copy(mapaPobiera = p) } } }.exceptionOrNull()
            _stan.update { it.copy(mapaPobiera = null, mapaZapas = zapas.jest, komunikat = when (b) { null -> "Mapa jest w telefonie. Bez zasięgu włączy się sama."; is kotlinx.coroutines.CancellationException -> it.komunikat; else -> opis(b) }) } } }
    fun przerwijMape() { pobieranieMapy?.cancel() }
    fun usunMape() { zapas.usun(); _stan.update { it.copy(mapaZapas = false) } }
    suspend fun morze(p: Punkt) = withContext(Dispatchers.IO) { runCatching { Morze.pobierz(klient.http, p) } }

    fun kolory(zTapety: Boolean) { ust.edit().putBoolean("tapeta", zTapety).apply(); _stan.update { it.copy(zTapety = zTapety) } }
    fun pokazFilmy(t: Boolean) { ust.edit().putBoolean("filmy", t).apply(); _stan.update { it.copy(filmy = t) } }
    fun wybierzOkres(o: String) { ust.edit().putString("okres", o).apply(); _stan.update { it.copy(okres = o) } }

    /** Po powrocie z ustawień połączenia. */
    fun sprawdzPolaczenie() { val p = klient.token.isNotEmpty(); if (p != _stan.value.polaczony) { _stan.update { it.copy(polaczony = p) }; if (p) synchronizuj() } }

    fun synchronizuj() = viewModelScope.launch(Dispatchers.IO) {
        if (!klient.skonfigurowany || _stan.value.trwa != null) return@launch
        fun etap(t: String) { ensureActive(); _stan.update { it.copy(trwa = t, komunikat = null) } }      // po wyjściu z wyspy nic więcej nie zapisujemy
        val blad = runCatching {
            etap("Pobieram przebyte trasy…")
            val w = klient.pobierz("api/g/madera/wyprawy", "wyspa" to wyspa.klucz); val wyp = naszaWyspa(JSON.decodeFromString<Wyprawy>(w)); zapisz("wyprawy.json", w)
            _stan.update { it.copy(wyprawy = wyp, polaczony = true, droga = klient.polaczenie()) }
            if (klient.zapasowy.isEmpty()) Klient.drugi(klient.adres, wyp.adresy).takeIf { it.isNotEmpty() }?.let { klient.zapasowy = it; (getApplication<Application>() as? Gospodarz)?.drugiAdres(it) }
            etap("Uzgadniam oznaczenia szlaków…"); uzgodnijTeraz()
            etap("Pobieram położenie zdjęć…")
            var zdj = emptyList<Zdjecie>(); var tekst = ""
            for (z in listOf("przegladarka", "biblioteka", "wszystko")) {      // pierwszy zbiór, w którym są zdjęcia z wyspy
                tekst = klient.pobierz("api/g/madera/zdjecia", "z" to z, "wyspa" to wyspa.klucz); zdj = naszaWyspa(Klient.zdjecia(tekst))
                if (zdj.isNotEmpty()) { klient.zakres = z; ust.edit().putString("zakres", z).apply(); break }
            }
            zapisz("zdjecia.json", tekst); _stan.update { it.copy(zdjecia = zdj) }
            etap("Pobieram przewodnik…")
            val p = klient.pobierz("api/g/madera/przewodnik", "wyspa" to wyspa.klucz); val prz = JSON.decodeFromString<Przewodnik>(p).let { x -> x.copy(miejsca = x.miejsca.filter { it.punkt?.let { q -> wyspa.naWyspie(q.lat, q.lon) } ?: wyspa.ifcn }) }; zapisz("przewodnik.json", p)
            val t = teraz(); ust.edit().putString("sync", t).apply()
            _stan.update { it.copy(przewodnik = prz, synchronizacja = t, komunikat = "Pobrano: ${wyp.wyprawy.size} wyjazdów, ${zdj.size} zdjęć, ${prz.miejsca.size} miejsc z przewodnika.") }
        }.exceptionOrNull()
        _stan.update { it.copy(trwa = null, komunikat = if (blad == null) it.komunikat else opis(blad)) }
        przelicz()
    }

    /** Strony przewodnika do pamięci telefonu — do czytania w górach bez zasięgu. */
    fun pobierzStrony() = viewModelScope.launch(Dispatchers.IO) {
        val nr = _stan.value.przewodnik.miejsca.flatMap { it.strony }.distinct().sorted()
        val f = File(getApplication<Application>().filesDir, "strony-${wyspa.klucz}").apply { mkdirs() }; var n = 0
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

    fun strona(nr: Int): Any? = File(getApplication<Application>().filesDir, "strony-${wyspa.klucz}/$nr.jpg").takeIf { it.exists() } ?: klient.strona(nr)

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
    // --- wycieczki na kilka dni ---
    /** Zapisuje wycieczkę ([w] = null: usuwa); przelicza tylko dni, które się zmieniły. [uloz] = dzień do ułożenia, "" = wszystkie wolne. */
    fun zapiszWycieczke(id: String, w: Wycieczka?, uloz: String? = null) {
        val stara = _stan.value.wycieczki[id]?.v; val nowa = w?.uporzadkowana(); val t0 = maxOf(System.currentTimeMillis(), (_stan.value.wycieczki[id]?.t ?: 0) + 2)
        _stan.update { it.copy(wycieczki = it.wycieczki + (id to WpisWyc(nowa, t0)), planTrwa = uloz != null || it.planTrwa) }      // od razu na ekranie, godziny za chwilę
        viewModelScope.launch(Dispatchers.IO) {
            val s = _stan.value; var ile = 0; var x = nowa
            if (x != null) for (nr in x.dni.indices) {
                val w0 = x!!; var d = w0.dni[nr]; val pogoda by lazy { prognozaDnia(s, d.data) }
                val a = w0.miejsce(d.skad)!!; val b = w0.miejsce(d.dokad)!!
                if (uloz == d.data || uloz == "" && d.przystanki.isEmpty() && !w0.lotniskowy(d)) {
                    val p = s.prefs.copy(data = d.data, wyjazd = d.wyjazd, zyczenia = "")
                    val zajete = w0.dni.filter { it.data != d.data }.flatMap { y -> y.przystanki.map { it.id } }.toSet() + if (uloz == d.data) d.przystanki.map { it.id } else emptyList()
                    Planer(s, pogoda).zaproponuj(p, 1, Trasa(a.baza, b.baza, pomin = zajete)).firstOrNull()?.let { pl -> ile++; d = d.copy(przystanki = pl.etapy.map { PrzystanekDnia(it.rodzaj, it.id) }) }
                }
                val byl = stara?.dni?.find { it.data == d.data }
                val bez = byl != null && byl.copy(plan = null) == d.copy(plan = null) && stara.miejsca == w0.miejsca && stara.osob == w0.osob
                d = d.copy(plan = if (bez) byl!!.plan else if (d.przystanki.isEmpty()) null else Planer(s, pogoda).dzien(w0, d))
                x = w0.copy(dni = w0.dni.toMutableList().also { it[nr] = d })
            }
            synchronized(dane) {
                // w trakcie liczenia można było zmienić coś jeszcze: wtedy liczy się tamta, nowsza zmiana
                _stan.update { it.copy(wycieczki = if (it.wycieczki[id]?.t == t0) it.wycieczki + (id to WpisWyc(x, t0 + 1)) else it.wycieczki, planTrwa = if (uloz != null) false else it.planTrwa,
                    komunikat = if (uloz == null) it.komunikat else if (ile == 0) "Nic nie pasuje do ustawień z zakładki „Jeden dzień”. Zwiększ czas albo trudność." else "Ułożono: ${pl.katalogator.madera.ui.liczba(ile, "dzień", "dni", "dni")}.") }
                zapisz("wycieczki.json", JSON.encodeToString(_stan.value.wycieczki))
            }
            uzgodnij()
        }
    }
    private fun prognozaDnia(s: Stan, data: String): Map<String, Prognoza> {
        val d = java.time.LocalDate.parse(data); val dzis = java.time.LocalDate.now(); if (d < dzis || d > dzis.plusDays(15)) return emptyMap()
        return runCatching { Pogoda.pobierz(klient.http, s.pr.filter { !it.portoSanto }, data) }.getOrDefault(emptyMap())
    }
    suspend fun szukajMiejsca(t: String) = withContext(Dispatchers.IO) { runCatching { Polozenie.szukaj(getApplication(), klient.http, t) } }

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
