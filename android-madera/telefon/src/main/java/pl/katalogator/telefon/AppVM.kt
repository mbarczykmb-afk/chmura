package pl.katalogator.telefon

import android.app.Application
import pl.katalogator.madera.BladKatalogatora
import pl.katalogator.madera.Gospodarz
import pl.katalogator.madera.JSON
import pl.katalogator.madera.Klient
import pl.katalogator.madera.PilnujSzlakow
import pl.katalogator.madera.przygotujMapy
import android.content.Context
import android.content.Intent
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import coil.ImageLoader
import coil.ImageLoaderFactory
import coil.decode.VideoFrameDecoder
import coil.disk.DiskCache
import kotlinx.coroutines.*
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import java.io.File

class Aplikacja : Application(), ImageLoaderFactory, Gospodarz {
    val ust by lazy { getSharedPreferences("ust", Context.MODE_PRIVATE) }
    override val klient by lazy { Klient(ust.getString("adres", "")!!, ust.getString("token", "")!!, ust.getString("pin", "")!!) { ust.edit().putString("token", it).apply() }.also { it.zapasowy = ust.getString("adres2", "")!! } }
    val wyslane by lazy { Wyslane(filesDir) }
    val wysylacz by lazy { Wysylacz(klient, wyslane, ust.getString("telefon", null) ?: java.util.UUID.randomUUID().toString().take(8).also { ust.edit().putString("telefon", it).apply() }) { Galeria.otworz(this, it) } }
    val ulubione by lazy { Ulubione(filesDir) }
    val wyprawy by lazy { Wyprawy(filesDir) }
    override val wersja get() = BuildConfig.VERSION_NAME
    override fun ustawieniaPolaczenia(ctx: Context) = ctx.startActivity(Intent(ctx, MainActivity::class.java).putExtra(USTAWIENIA, true).addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP))
    override fun drugiAdres(adres: String) = ust.edit().putString("adres2", adres).apply()
    override fun onCreate() { super.onCreate(); przygotujMapy(this, wersja); runCatching { PilnujSzlakow.zaplanuj(this); AutoWysylanie.ustaw(this, ust.getBoolean("auto", false)) } }
    // miniatury z komputera zostają w telefonie: wyspy pokazują zdjęcia także w górach bez zasięgu
    override fun newImageLoader() = ImageLoader.Builder(this).okHttpClient { klient.http }.components { add(VideoFrameDecoder.Factory()) }
        .diskCache { DiskCache.Builder().directory(File(filesDir, "obrazy")).maxSizeBytes(600L shl 20).build() }.respectCacheHeaders(false).crossfade(true).build()
}

const val USTAWIENIA = "ustawienia"
const val POTRZEBNA = "1.70"
fun wersjaPilota(json: String) = runCatching { kotlinx.serialization.json.Json.parseToJsonElement(json).let { (it as kotlinx.serialization.json.JsonObject)["wersja"] as? kotlinx.serialization.json.JsonPrimitive }?.content }.getOrNull().orEmpty()

fun opisBledu(e: Throwable) = when (e) {
    is BladKatalogatora -> e.message!!
    is java.net.ConnectException, is java.net.SocketTimeoutException, is java.net.NoRouteToHostException, is java.net.SocketException ->
        "Brak połączenia z komputerem. Poza domem włącz Tailscale w telefonie; sprawdź też, czy komputer i Katalogator są włączone."
    is java.net.UnknownHostException -> "Brak internetu albo zły adres."
    else -> e.message ?: e.javaClass.simpleName
}

data class Stan(
    val adres: String = "", val adres2: String = "", val pin: String = "", val polaczony: Boolean = false, val droga: String? = null, val wersjaKomputera: String = "", val trwa: String? = null, val komunikat: String? = null,
    val komputer: StanKomputera? = null, val bladKomputera: String? = null, val zlecono: Boolean = false,
    val pliki: List<Plik>? = null, val zgoda: Boolean = false, val czesciowo: Boolean = false, val dni: Int = 7, val filmy: Boolean = false, val tylkoAparat: Boolean = true, val odznaczone: Set<String> = emptySet(),
    val wysylka: Postep = Postep(), val przygotowanie: Pair<Int, Int>? = null, val nowaWersja: NowaWersja? = null, val coNowego: List<Zmiany> = emptyList(), val teraz: Long = System.currentTimeMillis(),
    val wspomnienia: List<Foto> = emptyList(), val ulubione: List<Foto> = emptyList(), val wyprawy: List<Wyprawa> = emptyList(), val zUdostepnienia: List<Plik> = emptyList(), val albumy: List<Album> = emptyList(), val album: Album? = null,
    val auto: Boolean = false, val autoFilmy: Boolean = false, val pilnuje: Boolean = false, val zwalnianie: Zwalnianie? = null, val sprawdza: Boolean = false,
) {
    val staryKomputer get() = wersjaKomputera.isNotEmpty() && Aktualizacje.porownaj(wersjaKomputera, POTRZEBNA) < 0
    /** Kandydaci do wysłania według filtrów (już wysłanych tu nie ma). */
    val lista: List<Plik> by lazy { pliki.orEmpty().filter { (filmy || !it.film) && (!tylkoAparat || it.aparat) && (dni == 0 || it.czas >= teraz - dni * 86_400_000L) } }
    val wybrane: List<Plik> by lazy { lista.filter { it.klucz !in odznaczone } }
}

@kotlinx.serialization.Serializable data class Album(val id: Long, val nazwa: String = "", val n: Int = 0)
@kotlinx.serialization.Serializable private data class Albumy(val albumy: List<Album> = emptyList())
/** Sprawdzanie, które zdjęcia z telefonu na pewno są na komputerze. */
data class Zwalnianie(val trwa: Boolean = true, val zrobione: Int = 0, val razem: Int = 0, val gotowe: List<Plik> = emptyList(), val blad: String? = null)

class AppVM(app: Application) : AndroidViewModel(app) {
    private val a = app as? Aplikacja
    private val ust = app.getSharedPreferences("ust", Context.MODE_PRIVATE)
    val klient = a?.klient ?: Klient()
    private val _stan = MutableStateFlow(Stan(klient.adres, klient.zapasowy, klient.pin, klient.token.isNotEmpty(), dni = ust.getInt("dni", 7), filmy = ust.getBoolean("filmy", false), tylkoAparat = ust.getBoolean("aparat", true), auto = ust.getBoolean("auto", false), autoFilmy = ust.getBoolean("autoFilmy", false), pilnuje = ust.getBoolean("pilnuj", false)))
    val stan = _stan.asStateFlow()
    private var odpytywanie: Job? = null

    init {
        a?.wysylacz?.let { w -> viewModelScope.launch { var bylo = false; w.stan.collect { p -> _stan.update { it.copy(wysylka = p) }; if (bylo && !p.trwa) { wczytajPliki(); sledz() }; bylo = p.trwa } } }
        poAktualizacji(); sprawdzWersje(cicho = true); podReka()
    }

    // --- połączenie ---
    fun polacz(adres: String, adres2: String, pin: String) = viewModelScope.launch(Dispatchers.IO) {
        klient.adres = Klient.normalizuj(adres); klient.zapasowy = Klient.normalizuj(adres2); klient.pin = pin.trim(); klient.token = ""; klient.zapomnijPolaczenie()
        _stan.update { it.copy(adres = klient.adres, adres2 = klient.zapasowy, pin = klient.pin, polaczony = false, trwa = "Łączę się z komputerem…", komunikat = null) }
        val blad = runCatching { klient.zaloguj(); zapamietajWersje(klient.pobierz("api/pilot")) }.exceptionOrNull()
        ust.edit().putString("adres", klient.adres).putString("adres2", klient.zapasowy).putString("pin", klient.pin).putString("token", klient.token).apply()
        _stan.update { it.copy(trwa = null, polaczony = blad == null, droga = klient.polaczenie(), komunikat = blad?.let(::opisBledu)) }
        if (blad == null) { sledz(); podReka() }
    }

    /** Sprawdza stronę przed otwarciem w zakładce: loguje, wybiera działający adres i oddaje go. */
    suspend fun przygotuj(sprawdz: String): Result<Pair<okhttp3.HttpUrl, String>> = withContext(Dispatchers.IO) {
        runCatching { val o = klient.pobierz(sprawdz); if (sprawdz == PRZEGLADARKA.sprawdz) zapamietajWersje(o); _stan.update { it.copy(droga = klient.polaczenie()) }; klient.czynnyAdres()!! to klient.token }
    }

    private fun zapamietajWersje(pilot: String) { val w = wersjaPilota(pilot); if (w.isNotEmpty()) _stan.update { it.copy(wersjaKomputera = w) } }
    /** Nowa wersja programu albo aplikacji: strony zapamiętane przez telefon są już nieaktualne. */
    fun czyWyczyscicStrony(): Boolean {
        val teraz = "${BuildConfig.VERSION_NAME}/${_stan.value.wersjaKomputera}"; if (ust.getString("strony", "") == teraz) return false
        ust.edit().putString("strony", teraz).apply(); return true
    }

    // --- dograj ---
    /** Stan komputera co sekundę, dopóki trwa skan. */
    fun sledz() {
        if (klient.skonfigurowany.not()) return
        odpytywanie?.cancel()
        odpytywanie = viewModelScope.launch(Dispatchers.IO) {
            var pomylki = 0
            while (isActive) {
                val w = runCatching { JSON.decodeFromString<StanKomputera>(klient.pobierz("api/przegladarka")) }
                w.onSuccess { k -> pomylki = 0; _stan.update { it.copy(komputer = k, bladKomputera = null, zlecono = false, droga = klient.polaczenie()) } }
                    .onFailure { e -> if (e is CancellationException) throw e; _stan.update { it.copy(bladKomputera = opisBledu(e), zlecono = false) } }
                if (w.isFailure && (_stan.value.komputer?.trwa != true || ++pomylki > 5) || w.isSuccess && !w.getOrThrow().trwa && !w.getOrThrow().pracuje) break
                delay(if (_stan.value.komputer?.trwa == true) 1000 else 5000)
            }
        }
    }

    fun dograj() = viewModelScope.launch(Dispatchers.IO) {
        odpytywanie?.cancel(); _stan.update { it.copy(zlecono = true, bladKomputera = null) }
        runCatching { klient.wyslij("api/przegladarka/skanuj", "{\"szybko\":true}") }.onFailure { e -> _stan.update { it.copy(zlecono = false, bladKomputera = opisBledu(e)) } }.onSuccess { sledz() }
    }
    fun przerwijSkan() = viewModelScope.launch(Dispatchers.IO) { runCatching { klient.wyslij("api/przegladarka/przerwij") }.onFailure { e -> _stan.update { it.copy(bladKomputera = opisBledu(e)) } } }

    // --- z telefonu ---
    fun wczytajPliki() = viewModelScope.launch(Dispatchers.IO) {
        val app = getApplication<Application>(); val z = Galeria.zgoda(app)
        val l = if (z) runCatching { Galeria.pliki(app).filter { a == null || it !in a.wyslane } }.getOrDefault(emptyList()) else null
        _stan.update { it.copy(zgoda = z, czesciowo = Galeria.czesciowo(app), pliki = l, teraz = System.currentTimeMillis()) }
    }
    fun filtr(dni: Int = _stan.value.dni, filmy: Boolean = _stan.value.filmy, tylkoAparat: Boolean = _stan.value.tylkoAparat) {
        ust.edit().putInt("dni", dni).putBoolean("filmy", filmy).putBoolean("aparat", tylkoAparat).apply(); _stan.update { it.copy(dni = dni, filmy = filmy, tylkoAparat = tylkoAparat) }
    }
    fun zaznacz(p: Plik) = _stan.update { it.copy(odznaczone = if (p.klucz in it.odznaczone) it.odznaczone - p.klucz else it.odznaczone + p.klucz) }
    fun zaznaczWszystko(tak: Boolean) = _stan.update { it.copy(odznaczone = if (tak) emptySet() else it.lista.map { p -> p.klucz }.toSet()) }
    fun wyslij() {
        val w = a?.wysylacz ?: return; if (w.stan.value.trwa || _stan.value.wybrane.isEmpty()) return
        uruchom(w, _stan.value.wybrane.sortedBy { it.czas })
    }
    private fun uruchom(w: Wysylacz, l: List<Plik>) { w.kolejka = l; w.album = _stan.value.album?.id ?: 0; w.stan.value = Postep(trwa = true)
        val i = Intent(getApplication(), UslugaWysylania::class.java); val obce = l.filter { it.id < 0 }.map { android.net.Uri.parse(it.uri) }
        if (obce.isNotEmpty()) i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION).clipData = android.content.ClipData.newRawUri("", obce[0]).apply { obce.drop(1).forEach { addItem(android.content.ClipData.Item(it)) } }      // zgoda na odczyt przechodzi na usługę
        androidx.core.content.ContextCompat.startForegroundService(getApplication(), i) }

    // --- „Udostępnij” z innych aplikacji ---
    fun przyjmij(l: List<android.net.Uri>) = viewModelScope.launch(Dispatchers.IO) { val p = udostepnione(getApplication(), l); _stan.update { it.copy(zUdostepnienia = p, komunikat = if (p.isEmpty()) "Nie da się odczytać tych plików." else it.komunikat) }; if (p.isNotEmpty()) wczytajAlbumy() }
    fun wyslijUdostepnione(): Boolean { val w = a?.wysylacz ?: return false; if (w.stan.value.trwa) { powiedz("Poczekaj, aż skończy się poprzednie wysyłanie."); return false }; uruchom(w, _stan.value.zUdostepnienia); _stan.update { it.copy(zUdostepnienia = emptyList()) }; return true }
    fun odrzucUdostepnione() = _stan.update { it.copy(zUdostepnienia = emptyList()) }
    /** Timeline.json: komputer dopisuje z niego brakujące wyprawy. */
    fun wyslijTimeline(u: android.net.Uri) = viewModelScope.launch(Dispatchers.IO) { _stan.update { it.copy(trwa = "Wysyłam oś czasu na komputer…") }
        val w = runCatching { val cr = getApplication<Application>().contentResolver; val dl = cr.openAssetFileDescriptor(u, "r")?.use { it.length } ?: -1
            val o = klient.zapytaj("api/os-czasu", object : okhttp3.RequestBody() { override fun contentType(): okhttp3.MediaType? = null; override fun contentLength() = dl; override fun writeTo(sink: okio.BufferedSink) { (cr.openInputStream(u) ?: throw java.io.IOException("nie da się otworzyć pliku")).use { i -> val b = ByteArray(128 * 1024); while (true) { val n = i.read(b); if (n < 0) break; sink.write(b, 0, n) } } } },
                http = klient.http.newBuilder().writeTimeout(5, java.util.concurrent.TimeUnit.MINUTES).readTimeout(10, java.util.concurrent.TimeUnit.MINUTES).build())
            (kotlinx.serialization.json.Json.parseToJsonElement(o) as kotlinx.serialization.json.JsonObject)["dodano"].toString().toIntOrNull() ?: 0 }
        _stan.update { it.copy(trwa = null, komunikat = w.fold({ n -> if (n > 0) "Dopisano wyprawy do Podróży: $n." else "Oś czasu wczytana. Wszystkie wyprawy już są w Podróżach." }, ::opisBledu)) } }

    // --- albumy przy wysyłaniu ---
    fun wczytajAlbumy() = viewModelScope.launch(Dispatchers.IO) { runCatching { JSON.decodeFromString<Albumy>(klient.pobierz("api/g/albumy", "z" to "przegladarka")).albumy }.onSuccess { l -> _stan.update { it.copy(albumy = l) } } }
    fun wybierzAlbum(x: Album?) = _stan.update { it.copy(album = x) }
    fun nowyAlbum(nazwa: String) = viewModelScope.launch(Dispatchers.IO) { runCatching { JSON.decodeFromString<Album>(klient.wyslij("api/g/album/nowy", kotlinx.serialization.json.JsonObject(mapOf("nazwa" to kotlinx.serialization.json.JsonPrimitive(nazwa))).toString(), "z" to "przegladarka")) }
        .onSuccess { x -> _stan.update { it.copy(album = x, albumy = listOf(x) + it.albumy) } }.onFailure { powiedz("Nie udało się założyć albumu: ${opisBledu(it)}") } }

    // --- wspomnienia i ulubione na ekranie startowym ---
    private var ulubioneTrwa: Job? = null
    fun podReka() = viewModelScope.launch(Dispatchers.IO) { val u = a?.ulubione ?: return@launch; _stan.update { it.copy(ulubione = u.lista(), wyprawy = a.wyprawy.lista()) }; if (!klient.skonfigurowany || klient.token.isEmpty()) return@launch
        runCatching { wspomnienia(klient.pobierz("api/g/tego-dnia", "z" to "przegladarka", "dni" to "0")) }.onSuccess { l -> _stan.update { it.copy(wspomnienia = l, droga = klient.polaczenie()) } } }
    fun zapiszUlubione() { val u = a?.ulubione ?: return; if (ulubioneTrwa?.isActive == true) return
        ulubioneTrwa = viewModelScope.launch(Dispatchers.IO) { val w = runCatching { u.odswiez(klient) { i, n -> ensureActive(); _stan.update { it.copy(przygotowanie = i to n) } } }; ust.edit().putBoolean("ulubione", true).apply()
            _stan.update { it.copy(przygotowanie = null, ulubione = u.lista(), komunikat = w.fold({ n -> if (n == 0) "Nie masz jeszcze ulubionych. Oznacz zdjęcia gwiazdką w Przeglądarce." else "W telefonie: ${liczba(n, "ulubione zdjęcie", "ulubione zdjęcia", "ulubionych zdjęć")}. Obejrzysz je bez internetu." }, { e -> if (e is CancellationException) null else opisBledu(e) })) } } }
    fun male(x: Foto) = klient.url("api/g/miniatura", "id" to "${x.id}", "z" to "przegladarka", "srednia" to "1")
    fun duze(x: Foto) = klient.url("api/g/podglad", "id" to "${x.id}", "z" to "przegladarka")
    suspend fun gdzie(id: Long): MiejsceZdjecia? = withContext(Dispatchers.IO) { runCatching { JSON.decodeFromString<MiejsceZdjecia>(klient.pobierz("api/g/plik", "id" to "$id", "z" to "przegladarka")) }.getOrNull() }
    fun zTelefonu(x: Foto) = a?.ulubione?.plik(x)

    // --- wyprawy bez internetu ---
    private var zapisWyprawy: Job? = null
    fun zapiszWyprawe(w: Wyprawa) { val x = a?.wyprawy ?: return; if (zapisWyprawy?.isActive == true) return powiedz("Poczekaj, aż zapisze się poprzednia wyprawa.")
        zapisWyprawy = viewModelScope.launch(Dispatchers.IO) { val r = runCatching { x.zapisz(klient, w) }
            _stan.update { it.copy(wyprawy = x.lista(), komunikat = r.fold({ n -> "„${n.tytul}” jest w telefonie (${rozmiar(n.bajty)}). Otworzysz ją z ekranu Start, także bez internetu." }, ::opisBledu)) } } }
    fun usunWyprawe(w: Wyprawa) { val x = a?.wyprawy ?: return; viewModelScope.launch(Dispatchers.IO) { x.usun(w); _stan.update { it.copy(wyprawy = x.lista(), komunikat = "Usunięto z telefonu: ${w.tytul}.") } } }
    fun plikWyprawy(w: Wyprawa) = a?.wyprawy?.strona(w)
    fun okladkaWyprawy(w: Wyprawa) = a?.wyprawy?.okladka(w)

    // --- samo w domu / pilnowanie komputera ---
    fun ustawAuto(wlacz: Boolean, filmy: Boolean = _stan.value.autoFilmy) { if (wlacz && !_stan.value.auto) ust.edit().putLong("autoOd", System.currentTimeMillis() - 86_400_000L).apply()
        ust.edit().putBoolean("auto", wlacz).putBoolean("autoFilmy", filmy).apply(); _stan.update { it.copy(auto = wlacz, autoFilmy = filmy) }; runCatching { AutoWysylanie.ustaw(getApplication(), wlacz) } }
    fun pilnuj(tak: Boolean) { a?.let { if (tak) { ust.edit().putInt("pilnujPudla", 0).apply(); PilnujKomputera.zaplanuj(it) } else PilnujKomputera.odwolaj(it) }; _stan.update { it.copy(pilnuje = tak) } }

    // --- zwalnianie miejsca ---
    private var zwalnianie: Job? = null
    /** Liczy sumę kontrolną zdjęcia w telefonie i pyta komputer, czy ma na dysku dokładnie taki sam plik. Bez „tak” z komputera zdjęcie nie trafi na listę. */
    fun sprawdzKopie(dni: Int) { if (zwalnianie?.isActive == true) return; val c = getApplication<Application>()
        zwalnianie = viewModelScope.launch(Dispatchers.IO) { _stan.update { it.copy(zwalnianie = Zwalnianie()) }
            val l = runCatching { Galeria.pliki(c).filter { it.aparat && it.czas < System.currentTimeMillis() - dni * 86_400_000L }.sortedByDescending { it.rozmiar }.take(1000) }.getOrDefault(emptyList()); val ok = ArrayList<Plik>(); var blad: String? = null
            for ((i, p) in l.withIndex()) { ensureActive(); _stan.update { it.copy(zwalnianie = Zwalnianie(true, i, l.size, ok.toList())) }
                try { val (n, h) = suma(Galeria.otworz(c, p).first) { ensureActive() }; val o = klient.zapytaj("api/g/jest-kopia", "{\"rozmiar\":\"$n\",\"sha1\":\"$h\"}".toByteArray().let { b -> okhttp3.RequestBody.Companion.run { b.toRequestBody() } }, http = klient.http.newBuilder().readTimeout(10, java.util.concurrent.TimeUnit.MINUTES).build()); if ("\"jest\": true" in o || "\"jest\":true" in o) ok += p }
                catch (e: CancellationException) { throw e } catch (e: BladKatalogatora) { blad = opisBledu(e); break } catch (e: java.net.SocketException) { blad = opisBledu(e); break } catch (e: java.net.SocketTimeoutException) { blad = opisBledu(e); break } catch (_: Exception) { } }
            _stan.update { it.copy(zwalnianie = Zwalnianie(false, l.size, l.size, ok.toList(), blad)) } } }
    fun przerwijZwalnianie() { zwalnianie?.cancel(); _stan.update { it.copy(zwalnianie = null) } }
    fun poZwolnieniu(usunieto: Boolean) { val z = _stan.value.zwalnianie; _stan.update { it.copy(zwalnianie = null, komunikat = if (usunieto && z != null) "W koszu telefonu: ${plikow(z.gotowe.size)}, ${rozmiar(z.gotowe.sumOf { p -> p.rozmiar })}. Miejsce zwolni się po 30 dniach albo po opróżnieniu kosza." else it.komunikat) }; wczytajPliki() }
    fun przerwijWysylanie() { getApplication<Application>().startService(Intent(getApplication(), UslugaWysylania::class.java).setAction(UslugaWysylania.STOP)) }

    // --- wyślij do komunikatora / e-maila ---
    private var wysylanieDoLudzi: Job? = null
    fun udostepnij(ids: List<Long>, zakres: String, oryginaly: Boolean, otworz: (Intent) -> Unit) {
        if (ids.isEmpty() || wysylanieDoLudzi?.isActive == true) return
        wysylanieDoLudzi = viewModelScope.launch {
            val w = runCatching { withContext(Dispatchers.IO) { Udostepnianie(klient, java.io.File(getApplication<Application>().cacheDir, "udostepnij")).pobierz(ids.take(100), zakres, oryginaly) { i, n -> _stan.update { it.copy(przygotowanie = i to n) } } } }
            _stan.update { it.copy(przygotowanie = null) }
            w.onSuccess { l -> runCatching { otworz(Udostepnianie.okno(getApplication(), l)) }.onFailure { powiedz("Nie ma aplikacji, która przyjmie te pliki.") } }
                .onFailure { e -> if (e !is CancellationException) powiedz("Nie udało się przygotować zdjęć: ${opisBledu(e)}") }
        }
    }
    fun udostepnijTrase(id: String, f: String, nazwa: String, doGarmina: Boolean, otworz: (Intent) -> Unit) { if (!Regex("[0-9a-z]{6,20}").matches(id)) return
        viewModelScope.launch {
            val w = runCatching { withContext(Dispatchers.IO) { val c = getApplication<Application>(); val k = java.io.File(c.cacheDir, "gpx").apply { deleteRecursively(); mkdirs() }; val p = java.io.File(k, PlikTrasy.nazwa(nazwa, f))
                klient.http.newCall(okhttp3.Request.Builder().url(klient.url("api/trasy/plik", "id" to id, "f" to f) ?: throw java.io.IOException("Nieprawidłowy adres Katalogatora.")).build()).execute().use { r -> if (!r.isSuccessful) throw BladKatalogatora(r.code, "Katalogator odpowiedział błędem ${r.code}."); p.outputStream().use { s -> r.body!!.byteStream().copyTo(s) } }
                PlikTrasy.okno(c, p, doGarmina) } }
            w.onSuccess { i -> runCatching { otworz(i) }.onFailure { powiedz("Nie ma aplikacji, która przyjmie trasę.") } }.onFailure { e -> if (e !is CancellationException) powiedz("Nie udało się przygotować trasy: ${opisBledu(e)}") } } }
    fun przerwijUdostepnianie() { wysylanieDoLudzi?.cancel(); _stan.update { it.copy(przygotowanie = null) } }

    // --- wersje ---
    private fun poAktualizacji() {
        val byla = ust.getString("wersja", null)
        if (byla != null && Aktualizacje.porownaj(BuildConfig.VERSION_NAME, byla) > 0) _stan.update { it.copy(coNowego = Aktualizacje.coNowego(getApplication(), byla)) }
        ust.edit().putString("wersja", BuildConfig.VERSION_NAME).apply()
    }
    fun zamknijCoNowego() = _stan.update { it.copy(coNowego = emptyList()) }
    fun sprawdzWersje(cicho: Boolean = false) = viewModelScope.launch(Dispatchers.IO) {
        if (!cicho) _stan.update { it.copy(sprawdza = true, komunikat = null) }
        val w = runCatching { Aktualizacje.sprawdz(klient.http, BuildConfig.VERSION_NAME) }
        _stan.update { o -> val s = if (cicho) o else o.copy(sprawdza = false); when {
            w.isFailure -> if (cicho) s else s.copy(komunikat = "Nie udało się sprawdzić wersji: ${opisBledu(w.exceptionOrNull()!!)}")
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
        _stan.update { it.copy(trwa = null, komunikat = blad?.let(::opisBledu)) }
    }
    fun powiedz(t: String) = _stan.update { it.copy(komunikat = t) }
    fun przeczytano() = _stan.update { it.copy(komunikat = null) }
    fun podstaw(s: Stan) { _stan.value = s }      // podgląd ekranów w testach
}

fun suma(s: java.io.InputStream, sprawdz: () -> Unit = {}): Pair<Long, String> { val h = java.security.MessageDigest.getInstance("SHA-1"); var n = 0L; s.use { i -> val b = ByteArray(1 shl 20); while (true) { sprawdz(); val k = i.read(b); if (k < 0) break; h.update(b, 0, k); n += k } }; return n to h.digest().joinToString("") { "%02x".format(it) } }
