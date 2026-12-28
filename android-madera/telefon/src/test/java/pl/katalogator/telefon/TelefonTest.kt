package pl.katalogator.telefon

import android.app.Application
import androidx.activity.ComponentActivity
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.material3.Text
import androidx.compose.ui.Modifier
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.v2.createAndroidComposeRule
import pl.katalogator.madera.JSON
import pl.katalogator.madera.Klient
import com.github.takahirom.roborazzi.captureRoboImage
import kotlinx.coroutines.*
import okhttp3.mockwebserver.Dispatcher
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.RecordedRequest
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File
import java.io.IOException
import java.nio.file.Files

private fun plik(n: Int, film: Boolean = false, dni: Int = 1, aparat: Boolean = true, rozmiar: Long = 5L) = Plik(n.toLong(), "content://x/$n", "IMG_$n.jpg", rozmiar, System.currentTimeMillis() - dni * 86_400_000L, film, aparat)

class WysylanieTest {
    private val zapytania = java.util.Collections.synchronizedList(ArrayList<RecordedRequest>())
    private fun serwer(wyslij: (Int) -> MockResponse) = MockWebServer().apply { var n = 0
        dispatcher = object : Dispatcher() { override fun dispatch(r: RecordedRequest): MockResponse { zapytania += r; return when {
            r.path!!.startsWith("/api/g/zaloguj") -> MockResponse().setBody("{\"t\":\"tok\"}"); r.path!!.startsWith("/api/g/wyslij") -> wyslij(++n); else -> MockResponse().setBody("{}") } } }; start() }
    private val folder = Files.createTempDirectory("w").toFile()
    private fun wysylacz(s: MockWebServer, w: Wyslane) = Wysylacz(Klient("http://127.0.0.1:${s.port}/", "", "1357"), w) { "abcde".byteInputStream() to 5L }

    @Test fun wysyla_kazdy_plik_zapamietuje_i_zleca_dogranie() = runBlocking<Unit> {
        val s = serwer { MockResponse().setBody(if (it == 2) "{\"ok\":true,\"juz_jest\":true}" else "{\"ok\":true,\"id\":7}") }; val w = Wyslane(folder); val x = wysylacz(s, w)
        x.wyslij(listOf(plik(1), plik(2), plik(3)))
        assertEquals(Triple(2, 1, 0), x.stan.value.let { Triple(it.wyslane, it.juz, it.bledy.size) }); assertTrue(x.stan.value.zakonczone && !x.stan.value.trwa && x.stan.value.ulamek == 1f)
        val p = zapytania.filter { "wyslij" in it.path!! }
        assertEquals(3, p.size); assertTrue(p.all { it.getHeader("X-Token") == "tok" && it.getHeader("Content-Length") == "5" && it.body.readUtf8() == "abcde" })
        assertTrue(p[0].path!!.contains("nazwa=IMG_1.jpg") && Regex("mtime=\\d{13}").containsMatchIn(p[0].path!!))
        assertEquals("{\"szybko\":true}", zapytania.last().body.readUtf8()); assertEquals("/api/przegladarka/skanuj", zapytania.last().path)
        assertTrue(plik(1) in Wyslane(folder) && plik(4) !in Wyslane(folder)); s.shutdown()
    }
    @Test fun blad_jednego_pliku_nie_zatrzymuje_reszty_a_brak_zgody_tak() = runBlocking<Unit> {
        val s = serwer { if (it == 1) MockResponse().setResponseCode(400).setBody("{\"blad\":\"To nie zdjęcie\"}") else MockResponse().setBody("{\"ok\":true}") }; val x = wysylacz(s, Wyslane(folder))
        x.wyslij(listOf(plik(1), plik(2))); assertEquals(1, x.stan.value.wyslane); assertEquals(listOf("IMG_1.jpg: To nie zdjęcie"), x.stan.value.bledy); assertTrue(plik(1) !in Wyslane(folder)); s.shutdown()
        val z = serwer { MockResponse().setResponseCode(403).setBody("{\"blad\":\"Sterowanie wyłączone\"}") }; val y = wysylacz(z, Wyslane(folder))
        y.wyslij(listOf(plik(5), plik(6), plik(7))); assertEquals(1, y.stan.value.bledy.size); z.shutdown()
    }
    @Test fun komputer_znika_w_trakcie() = runBlocking<Unit> {
        val s = serwer { MockResponse().setBody("{\"ok\":true}") }; val k = Klient("http://127.0.0.1:${s.port}/", "tok", "1"); s.shutdown()
        val x = Wysylacz(k, Wyslane(folder)) { "abcde".byteInputStream() to 5L }; x.wyslij(listOf(plik(1), plik(2)))
        assertEquals(1, x.stan.value.bledy.size); assertTrue(x.stan.value.bledy[0].startsWith("Brak połączenia")); assertTrue(x.stan.value.zakonczone)
    }
    @Test fun przerwanie_w_trakcie_pliku() = runBlocking<Unit> {
        val s = serwer { MockResponse().setBody("{\"ok\":true}") }
        val x = Wysylacz(Klient("http://127.0.0.1:${s.port}/", "tok", "1"), Wyslane(folder)) { object : java.io.InputStream() { override fun read() = 1; override fun read(b: ByteArray, o: Int, l: Int): Int { Thread.sleep(5); return minOf(l, 1000) } } to 50_000_000L }
        val j = launch(Dispatchers.Default) { x.wyslij(listOf(plik(1, rozmiar = 50_000_000))) }; while (x.stan.value.bajty == 0L) delay(10)
        withTimeout(5000) { j.cancelAndJoin() }; assertTrue(x.stan.value.przerwane && !x.stan.value.trwa && x.stan.value.wyslane == 0 && plik(1) !in Wyslane(folder)); s.shutdown()
    }
    @Test fun udostepnianie_pobiera_kopie_albo_oryginaly() = runBlocking<Unit> {
        val s = MockWebServer().apply { dispatcher = object : Dispatcher() { override fun dispatch(r: RecordedRequest): MockResponse { zapytania += r; val u = r.requestUrl!!; return when (u.encodedPath) {
            "/api/g/plik" -> MockResponse().setBody(if (u.queryParameter("id") == "3") "{\"nazwa\":\"film.mp4\",\"rodzaj\":\"film\"}" else "{\"nazwa\":\"a/b.heic\",\"rodzaj\":\"zdjecie\"}")
            "/api/g/do-wyslania" -> if (u.queryParameter("id") == "9") MockResponse().setResponseCode(404) else MockResponse().setBody("dane${u.queryParameter("id")}"); else -> MockResponse().setResponseCode(500) } } }; start() }
        val f = File(folder, "u"); val x = Udostepnianie(Klient("http://127.0.0.1:${s.port}/", "tok", "1"), f); val p = ArrayList<Int>()
        val l = x.pobierz(listOf(1, 2, 3), "przegladarka", false) { i, _ -> p += i }
        assertEquals(listOf("a_b.jpg", "a_b (2).jpg", "film.mp4"), l.map { it.name }); assertEquals("dane2", l[1].readText()); assertEquals(listOf(1, 2, 3), p); assertEquals("*/*", Udostepnianie.typ(l)); assertEquals("image/jpeg", Udostepnianie.typ(l.take(2)))
        assertTrue(zapytania.all { it.requestUrl!!.queryParameter("z") == "przegladarka" })
        assertEquals("a_b.heic", x.pobierz(listOf(1), "przegladarka", true) { _, _ -> }.single().name); assertEquals(1, f.list()!!.size)
        assertTrue(runCatching { x.pobierz(listOf(9), "", false) { _, _ -> } }.exceptionOrNull()!!.message!!.contains("zaktualizuj")); s.shutdown()
    }
    @Test fun filtry_i_stan_z_komputera() {
        val l = listOf(plik(1), plik(2, film = true), plik(3, dni = 20), plik(4, aparat = false)); fun n(s: Stan) = s.lista.map { it.id }
        assertEquals(listOf(1L), n(Stan(pliki = l))); assertEquals(listOf(1L, 2L), n(Stan(pliki = l, filmy = true))); assertEquals(listOf(1L, 3L), n(Stan(pliki = l, dni = 30))); assertEquals(4, n(Stan(pliki = l, dni = 0, filmy = true, tylkoAparat = false)).size)
        assertTrue(Stan(pliki = l, odznaczone = setOf(l[0].klucz)).wybrane.isEmpty())
        val k = JSON.decodeFromString<StanKomputera>("{\"trwa\":false,\"foldery\":[\"D:\\\\\"],\"ostatni_skan\":1.5,\"po_skanie\":{\"czas\":1.2,\"nowe\":4,\"kategorie\":{\"bez_gps\":2}},\"poza_biblioteka\":null,\"eta\":null,\"katalogator_pracuje\":true}")
        assertTrue(k.pracuje && k.poSkanie!!.nowe == 4 && k.pozaBiblioteka == 0); assertEquals("22 pliki", plikow(22)); assertEquals("12 plików", plikow(12)); assertEquals("1,5 GB", rozmiar(1610612736))
        assertEquals(BuildConfig.VERSION_NAME, JSON.decodeFromString<List<Zmiany>>(File("src/main/assets/zmiany.json").readText()).first().wersja)
        assertNull(Aktualizacje.wybierz("[{\"tag_name\":\"madera-v9.0.0\",\"assets\":[{\"name\":\"a.apk\",\"browser_download_url\":\"x\"}]}]", "0.1.0"))
    }
    @Test fun nowa_wersja_i_zmiany() {
        fun w(t: String, opis: String, plik: String = "a.apk") = "{\"tag_name\":\"$t\",\"html_url\":\"s\",\"body\":\"$opis\",\"assets\":[{\"name\":\"$plik\",\"browser_download_url\":\"https://x/$t\"}]}"
        val j = "[${w("v1.99.0", "- Windows")},${w("telefon-v0.9.0", "- dziewiąta")},${w("telefon-v0.10.0", "Zmiany:\\n- dziesiąta\\n* druga")},${w("telefon-v2.0.0", "- bez pliku", "x.txt")},${w("telefon-v0.1.0", "- stara")}]"
        val n = Aktualizacje.wybierz(j, "0.1.0")!!
        assertEquals("0.10.0", n.wersja); assertEquals(listOf("dziesiąta", "druga", "dziewiąta"), n.zmiany); assertEquals("https://x/telefon-v0.10.0", n.apk)
        assertNull(Aktualizacje.wybierz(j, "0.10.0")); assertNull(Aktualizacje.wybierz("[]", "0.1.0"))
        val z = JSON.decodeFromString<List<Zmiany>>(File("src/main/assets/zmiany.json").readText())
        assertEquals("najnowszy wpis w zmiany.json = wersja aplikacji", BuildConfig.VERSION_NAME, z.first().wersja); assertTrue(z.all { it.zmiany.isNotEmpty() })
    }
    /** Z prawdziwym Katalogatorem: KATALOGATOR_TEST=http://127.0.0.1:8799 (PIN 2468). */
    @Test fun z_prawdziwym_katalogatorem() = runBlocking<Unit> {
        val a = System.getenv("KATALOGATOR_TEST"); org.junit.Assume.assumeTrue(a != null); val k = Klient(a!!, "", "2468")
        val jpg = File(System.getenv("KATALOGATOR_JPG")); val p = Plik(1, "x", "Zażółć ${System.nanoTime()}.jpg", jpg.length(), 1754042400000, false, true)
        val x = Wysylacz(k, Wyslane(folder)) { jpg.inputStream() to jpg.length() }; x.wyslij(listOf(p)); assertEquals("${x.stan.value.bledy}", 1, x.stan.value.wyslane); x.wyslij(listOf(p)); assertEquals(1, x.stan.value.juz)
        withTimeout(20_000) { while (JSON.decodeFromString<StanKomputera>(k.pobierz("api/przegladarka")).trwa) delay(200) }
        val s = JSON.decodeFromString<StanKomputera>(k.pobierz("api/przegladarka")); assertTrue("$s", s.poSkanie!!.nowe >= 1 && s.blad.isNullOrEmpty()); assertTrue(k.pobierz(PODROZE.sprawdz).contains("totalTrips"))
    }
}

@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [34], qualifiers = "w411dp-h891dp-xxhdpi")
class EkranyTelefonuTest {
    @get:Rule val r = createAndroidComposeRule<ComponentActivity>()
    private val app get() = RuntimeEnvironment.getApplication() as Application
    private val gotowy = StanKomputera(foldery = listOf("D:\\Zdjęcia"), ostatniSkan = System.currentTimeMillis() / 1000.0 - 90_000)
    private fun zrzut(n: String) { r.waitForIdle(); r.onRoot().captureRoboImage("build/ekrany/telefon-$n.png") }
    private fun start(ciemny: Boolean = false, s: Stan, prosba: Int = 0): AppVM { val vm = AppVM(app); vm.podstaw(s); r.setContent { Motyw(ciemny) { Glowny(vm, prosba) { a -> Box(Modifier.fillMaxSize()) { Text("strona ${a.strona}") } } } }; r.waitForIdle(); return vm }
    private fun AppVM.pokaz(s: Stan) { podstaw(s); r.waitForIdle() }

    @Test fun pierwsze_uruchomienie() { val vm = start(s = Stan()); zrzut("0-start-bez-komputera"); r.onNodeWithText("Moja Madera").assertExists(); r.onNodeWithText("Podróże").performClick(); r.waitForIdle(); r.onNodeWithText("Połącz").assertIsNotEnabled(); r.onNodeWithText("Adres komputera").performTextInput("192.168.1.10"); r.onNodeWithText("PIN z Katalogatora").performTextInput("1357"); r.onNodeWithText("Połącz").assertIsEnabled(); zrzut("1-polaczenie")
        vm.pokaz(Stan(polaczony = true)); r.onNodeWithText("strona podroze/").assertExists() }      // po połączeniu od razu tam, dokąd się szło
    @Test fun ekran_startowy_i_powrot() {
        start(s = Stan(polaczony = true, droga = "Tailscale")); zrzut("11-start"); r.onNodeWithText("Przeglądarka").performClick(); r.waitForIdle(); r.onNodeWithText("strona galeria", substring = true).assertExists()
        r.onAllNodesWithText("Dograj").onLast().performClick(); r.waitForIdle(); r.activityRule.scenario.onActivity { it.onBackPressedDispatcher.onBackPressed() }; r.waitForIdle(); r.onNodeWithText("Moja Majorka").assertExists()
        r.onNodeWithText("Dograj").performClick(); r.waitForIdle(); r.onNodeWithText("Start").performClick(); r.waitForIdle(); r.onNodeWithText("Moja Majorka").assertExists()
        r.onNodeWithText("Moja Majorka").performClick(); assertEquals("pl.katalogator.madera.WyspaActivity", org.robolectric.Shadows.shadowOf(app).nextStartedActivity.component!!.className)
    }
    @Test fun start_ciemny_i_ustawienia_z_wyspy() { start(true, Stan(polaczony = true)); zrzut("12-start-ciemny") }
    @Test fun ustawienia_na_prosbe_wyspy() { start(s = Stan(polaczony = true), prosba = 1); r.onNodeWithText("Adres komputera").assertExists() }
    @Test @Config(sdk = [34], qualifiers = "w900dp-h700dp-land-xhdpi") fun start_tablet() { start(s = Stan(polaczony = true)); zrzut("13-start-tablet") }
    @Test fun zakladki_i_dograj() {
        val b = Stan(polaczony = true, komputer = gotowy); val vm = start(s = b); r.onNodeWithText("Przeglądarka").performClick(); r.waitForIdle()
        r.onNodeWithText("strona galeria?z=przegladarka&pilot=1").assertExists(); r.onNodeWithText("Podróże").performClick(); r.onNodeWithText("strona podroze/").assertExists()
        r.onAllNodesWithText("Dograj").onLast().performClick(); vm.pokaz(b); r.onNodeWithText("Dograj nowe").assertIsEnabled(); zrzut("2-dograj")
        vm.pokaz(b.copy(komputer = gotowy.copy(trwa = true, etap = "sprawdzanie folderów", zrobione = 420, wszystkie = 1300))); r.onNodeWithText("Sprawdzanie folderów · 420 z 1300").assertExists(); zrzut("3-dogrywa")
        vm.pokaz(b.copy(komputer = gotowy.copy(poSkanie = PoSkanie(1.0, 34, mapOf("nowe" to 34, "bez_gps" to 6, "duplikaty" to 2)), pozaBiblioteka = 34), wysylka = Postep(wyslane = 12, juz = 3, zakonczone = true))); r.onNodeWithText("Dograno 34 nowe pliki").assertExists(); zrzut("4-wynik")
        vm.pokaz(b.copy(komputer = gotowy.copy(pracuje = true))); r.onNodeWithText("Wybierz zdjęcia").assertIsNotEnabled(); r.onNodeWithText("Dograj nowe").assertDoesNotExist(); zrzut("5-zajety")
        vm.pokaz(b.copy(wysylka = Postep(true, 5, 42, "a.jpg", 60_000_000, 310_000_000))); r.onNodeWithText("Wysyłam 5 z 42", substring = true).assertExists(); zrzut("6-wysyla")
    }
    @Test fun wybor_zdjec() {
        val l = (1..23).map { plik(it, film = it == 4, rozmiar = 4_000_000) }; val b = Stan(polaczony = true, komputer = gotowy, pliki = l, zgoda = true, filmy = true)
        val vm = AppVM(app); vm.podstaw(b); r.setContent { Motyw(true) { val s = vm.stan.value; EkranWyboru(s.copy(odznaczone = setOf(l[2].klucz)), vm) {} } }; r.waitForIdle()
        r.onNodeWithText("Wyślij 22 pliki", substring = true).assertExists(); zrzut("7-wybor-ciemny")
    }
    @Test fun bledy_stron() {
        r.setContent { Motyw { BladStrony(PODROZE, 403, "Włącz na komputerze", {}, {}) } }; r.onNodeWithText("Włącz Podróże dla telefonu").assertExists(); zrzut("8-zgoda")
    }
    @Test fun za_stary_komputer() {
        assertEquals("1.66.0", wersjaPilota("{\"wersja\":\"1.66.0\",\"kroki\":[]}")); assertEquals("", wersjaPilota("x")); assertFalse(Stan(wersjaKomputera = "1.69.0").staryKomputer); assertFalse(Stan().staryKomputer)
        val vm = start(s = Stan(polaczony = true, wersjaKomputera = "1.66.0")); r.onNodeWithText("Przeglądarka").performClick(); r.waitForIdle(); r.onNodeWithText("Na komputerze działa Katalogator 1.66.0", substring = true).assertExists(); zrzut("10-stary"); assertTrue(vm.czyWyczyscicStrony()); assertFalse(vm.czyWyczyscicStrony())
        vm.pokaz(Stan(polaczony = true, wersjaKomputera = "1.69.0")); r.onNodeWithText("Na komputerze działa", substring = true).assertDoesNotExist()
    }
    @Test fun starszy_program() { r.setContent { Motyw { BladStrony(PODROZE, 403, "Podróże są dostępne tylko na komputerze.", {}, {}) } }; r.onNodeWithText("Potrzebny nowszy Katalogator").assertExists() }
    @Test @Config(sdk = [34], qualifiers = "w900dp-h700dp-land-xhdpi") fun tablet() { start(s = Stan(polaczony = true, komputer = gotowy)).let { vm -> r.onAllNodesWithText("Dograj").onLast().performClick(); vm.pokaz(Stan(polaczony = true, komputer = gotowy)) }; zrzut("9-tablet") }
}
