package pl.katalogator.madera

import org.junit.Assert.*
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config

/** Pełna synchronizacja z działającym Katalogatorem: KATALOGATOR=http://127.0.0.1:8765 KATALOGATOR_PIN=… (bez nich pomijany). */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], application = Aplikacja::class)
class ZKatalogatoremTest {
    @Test fun synchronizacja() {
        val adres = System.getenv("KATALOGATOR"); assumeTrue(adres != null)
        val vm = AppVM(RuntimeEnvironment.getApplication())
        fun czekaj(w: () -> Boolean) { val t = System.currentTimeMillis(); while (!w()) { assertTrue("za długo: ${vm.stan.value.trwa} / ${vm.stan.value.komunikat}", System.currentTimeMillis() - t < 30_000); org.robolectric.shadows.ShadowLooper.idleMainLooper(); Thread.sleep(50) } }
        czekaj { vm.stan.value.gotowe }
        vm.polacz(adres!!, "", System.getenv("KATALOGATOR_PIN")); czekaj { vm.stan.value.synchronizacja.isNotEmpty() && vm.stan.value.trwa == null }
        val s = vm.stan.value
        assertEquals(1, s.wyprawy.wyprawy.size); assertEquals(2, s.zdjecia.size); assertTrue(s.przewodnik.miejsca.size >= 11 && s.przewodnik.miejsca[0].punkt != null)
        czekaj { vm.stan.value.przejscia["pr-8"]?.dowod == Dowod.SLAD }
        val m = vm.klient.http.newCall(okhttp3.Request.Builder().url(vm.klient.miniatura(s.zdjecia[0].id)!!).build()).execute().use { it.body!!.bytes() }
        assertEquals(0xFF.toByte(), m[0])
        assertTrue(vm.klient.http.newCall(okhttp3.Request.Builder().url(vm.klient.strona(s.przewodnik.miejsca[0].strony[0])!!).build()).execute().use { it.body!!.bytes().size } > 10_000)
    }

    /** Oznaczenia i plan w obie strony: KATALOGATOR_WSPOLNE=http://127.0.0.1:8799 (PIN 2468, zgoda na dane Madery). */
    @Test fun wspolne_oznaczenia() {
        val adres = System.getenv("KATALOGATOR_WSPOLNE"); assumeTrue(adres != null); val vm = AppVM(RuntimeEnvironment.getApplication())
        fun czekaj(co: String, w: () -> Boolean) { val t = System.currentTimeMillis(); while (!w()) { assertTrue("$co: ${vm.stan.value.komunikat}", System.currentTimeMillis() - t < 30_000); org.robolectric.shadows.ShadowLooper.idleMainLooper(); Thread.sleep(50) } }
        fun komputer() = JSON.decodeFromString<Wspolne>(vm.klient.pobierz("api/g/madera/stan", "wyspa" to "madera"))
        czekaj("start") { vm.stan.value.gotowe }; vm.polacz(adres!!, "", "2468"); czekaj("synchronizacja") { vm.stan.value.synchronizacja.isNotEmpty() && vm.stan.value.trwa == null }
        czekaj("plan z komputera") { vm.stan.value.plany.any { it.tytul == "Balkony i wschodni przylądek" } }
        vm.oznacz("pr-9", true); czekaj("telefon → komputer") { komputer().oznaczenia["pr-9"]?.v == true }
        vm.klient.wyslij("api/g/madera/stan", "{\"oznaczenia\":{\"pr-9\":{\"v\":false,\"t\":${System.currentTimeMillis() + 1000}},\"pr-11\":{\"v\":true,\"t\":${System.currentTimeMillis()}}}}", "wyspa" to "madera")
        vm.synchronizuj(); czekaj("komputer → telefon") { vm.stan.value.przejscia["pr-11"]?.dowod == Dowod.RECZNIE && vm.stan.value.przejscia["pr-9"]?.dowod == Dowod.BRAK }
    }
}
