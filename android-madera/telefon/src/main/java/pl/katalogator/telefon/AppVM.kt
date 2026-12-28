package pl.katalogator.telefon

import android.app.Application
import pl.katalogator.madera.BladKatalogatora
import pl.katalogator.madera.Gospodarz
import pl.katalogator.madera.JSON
import pl.katalogator.madera.Klient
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
    val wysylacz by lazy { Wysylacz(klient, wyslane) { Galeria.otworz(this, it) } }
    override val wersja get() = BuildConfig.VERSION_NAME
    override fun ustawieniaPolaczenia(ctx: Context) = ctx.startActivity(Intent(ctx, MainActivity::class.java).putExtra(USTAWIENIA, true).addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP))
    override fun drugiAdres(adres: String) = ust.edit().putString("adres2", adres).apply()
    override fun onCreate() { super.onCreate(); przygotujMapy(this, wersja) }
    // miniatury z komputera zostają w telefonie: wyspy pokazują zdjęcia także w górach bez zasięgu
    override fun newImageLoader() = ImageLoader.Builder(this).okHttpClient { klient.http }.components { add(VideoFrameDecoder.Factory()) }
        .diskCache { DiskCache.Builder().directory(File(filesDir, "obrazy")).maxSizeBytes(600L shl 20).build() }.respectCacheHeaders(false).crossfade(true).build()
}

const val USTAWIENIA = "ustawienia"
const val POTRZEBNA = "1.69"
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
) {
    val staryKomputer get() = wersjaKomputera.isNotEmpty() && Aktualizacje.porownaj(wersjaKomputera, POTRZEBNA) < 0
    /** Kandydaci do wysłania według filtrów (już wysłanych tu nie ma). */
    val lista: List<Plik> by lazy { pliki.orEmpty().filter { (filmy || !it.film) && (!tylkoAparat || it.aparat) && (dni == 0 || it.czas >= teraz - dni * 86_400_000L) } }
    val wybrane: List<Plik> by lazy { lista.filter { it.klucz !in odznaczone } }
}

class AppVM(app: Application) : AndroidViewModel(app) {
    private val a = app as? Aplikacja
    private val ust = app.getSharedPreferences("ust", Context.MODE_PRIVATE)
    val klient = a?.klient ?: Klient()
    private val _stan = MutableStateFlow(Stan(klient.adres, klient.zapasowy, klient.pin, klient.token.isNotEmpty(), dni = ust.getInt("dni", 7), filmy = ust.getBoolean("filmy", false), tylkoAparat = ust.getBoolean("aparat", true)))
    val stan = _stan.asStateFlow()
    private var odpytywanie: Job? = null

    init {
        a?.wysylacz?.let { w -> viewModelScope.launch { var bylo = false; w.stan.collect { p -> _stan.update { it.copy(wysylka = p) }; if (bylo && !p.trwa) { wczytajPliki(); sledz() }; bylo = p.trwa } } }
        poAktualizacji(); sprawdzWersje(cicho = true)
    }

    // --- połączenie ---
    fun polacz(adres: String, adres2: String, pin: String) = viewModelScope.launch(Dispatchers.IO) {
        klient.adres = Klient.normalizuj(adres); klient.zapasowy = Klient.normalizuj(adres2); klient.pin = pin.trim(); klient.token = ""; klient.zapomnijPolaczenie()
        _stan.update { it.copy(adres = klient.adres, adres2 = klient.zapasowy, pin = klient.pin, polaczony = false, trwa = "Łączę się z komputerem…", komunikat = null) }
        val blad = runCatching { klient.zaloguj(); zapamietajWersje(klient.pobierz("api/pilot")) }.exceptionOrNull()
        ust.edit().putString("adres", klient.adres).putString("adres2", klient.zapasowy).putString("pin", klient.pin).putString("token", klient.token).apply()
        _stan.update { it.copy(trwa = null, polaczony = blad == null, droga = klient.polaczenie(), komunikat = blad?.let(::opisBledu)) }
        if (blad == null) sledz()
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
        w.kolejka = _stan.value.wybrane.sortedBy { it.czas }; w.stan.value = Postep(trwa = true)
        androidx.core.content.ContextCompat.startForegroundService(getApplication(), Intent(getApplication(), UslugaWysylania::class.java))
    }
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
    fun przerwijUdostepnianie() { wysylanieDoLudzi?.cancel(); _stan.update { it.copy(przygotowanie = null) } }

    // --- wersje ---
    private fun poAktualizacji() {
        val byla = ust.getString("wersja", null)
        if (byla != null && Aktualizacje.porownaj(BuildConfig.VERSION_NAME, byla) > 0) _stan.update { it.copy(coNowego = Aktualizacje.coNowego(getApplication(), byla)) }
        ust.edit().putString("wersja", BuildConfig.VERSION_NAME).apply()
    }
    fun zamknijCoNowego() = _stan.update { it.copy(coNowego = emptyList()) }
    fun sprawdzWersje(cicho: Boolean = false) = viewModelScope.launch(Dispatchers.IO) {
        val w = runCatching { Aktualizacje.sprawdz(klient.http, BuildConfig.VERSION_NAME) }
        _stan.update { s -> when {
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
