package pl.katalogator.madera

import android.app.Application
import androidx.activity.ComponentActivity
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.v2.createAndroidComposeRule
import com.github.takahirom.roborazzi.captureRoboImage
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import pl.katalogator.madera.ui.MotywMadery
import java.io.File

class DaneMajorkiTest {
    private val dane = JSON.decodeFromString<Szlaki>(File("src/main/assets/majorka/szlaki.json").readText())
    private val ciekawe = JSON.decodeFromString<List<Ciekawe>>(File("src/main/assets/majorka/miejsca.json").readText())
    @org.junit.Before fun wyspa() { WYSPA = MAJORKA }
    @org.junit.After fun koniec() { WYSPA = MADERA }
    private val st = Stan(pr = dane.pr, inne = dane.inne, ciekawe = ciekawe)

    @Test fun trasy_sa_kompletne() {
        assertEquals(43, dane.pr.size); assertEquals(12, dane.pr.count { it.rodzaj == "trail" }); assertTrue(dane.inne.count { it.nazwa.startsWith("GR 221") } >= 9)
        assertEquals((dane.pr + dane.inne).size, (dane.pr + dane.inne).map { it.id }.distinct().size)
        for (s in dane.pr) {
            assertTrue(s.nazwa, s.opis.length > 60 && s.rady.length > 20 && s.czasMin in 30..330 && s.trudnosc in 1..3 && s.start.isNotEmpty())
            val p = s.punkty.flatten(); assertTrue(s.nazwa, p.size > 8 && p.all { WYSPA.naWyspie(it.lat, it.lon) })
            val dl = s.punkty.sumOf { o -> o.zipWithNext().sumOf { (a, b) -> odleglosc(a, b) } } / 1000; assertTrue("${s.nazwa}: $dl / ${s.km}", dl in s.km * .85..s.km * 1.12)
            if (s.petla) assertTrue(s.nazwa, odleglosc(p.first(), p.last()) < 50)
        }
        for (r in listOf("T 1", "T 2", "T 3")) assertTrue("start przy hotelu", odleglosc(dane.pr.first { it.ref == r }.punkty[0][0], WYSPA.bazy.getValue(WYSPA.hotel!!)) < 100)
        assertTrue(WYSPY.all { w -> w.grzbiety.size == 3 && w.grzbiety.all { it.size > 10 && it.all { v -> v in 0..100 } } } && WYSPA.hity.all { r -> dane.pr.any { it.ref == r } })
    }
    @Test fun ciekawe_miejsca() {
        assertTrue(ciekawe.size >= 45 && ciekawe.map { it.id }.distinct().size == ciekawe.size); assertEquals(Dzial.entries.map { it.klucz }.toSet(), ciekawe.map { it.kategoria }.toSet())
        assertTrue(ciekawe.all { WYSPA.naWyspie(it.lat, it.lon) && it.opis.length > 60 })
    }
    @Test fun plan_pieszy_i_trailowy() {
        for (r in listOf("", "pieszy", "trail")) for (g in listOf(4, 8)) { val p = Preferencje(data = "2027-03-01", baza = WYSPA.hotel!!, godzin = g, trudnosc = 3, rodzaj = r); val l = Planer(st).zaproponuj(p)
            assertTrue("$r $g", l.isNotEmpty()); for (x in l) { val t = x.etapy.filter { it.szlak }.map { st.szlak(it.id)!! }; assertTrue("bieg bez drugiej trasy", t.none { it.rodzaj == "trail" } || t.size == 1); assertTrue(x.powrot <= p.wyjazd + g * 60); assertEquals(0.0, x.kosztOsoba, 0.0); if (r.isNotEmpty()) assertTrue(x.etapy.filter { it.szlak }.all { st.szlak(it.id)!!.rodzaj == r }) } }
        assertTrue("jest ciekawe miejsce po drodze", Planer(st).zaproponuj(Preferencje(data = "2027-03-01", baza = WYSPA.hotel!!, godzin = 9)).any { x -> x.etapy.any { !it.szlak } })
        assertTrue(Gemini(okhttp3.OkHttpClient(), "k").polecenie(Planer(st), st, Preferencje(rodzaj = "trail"), Planer(st).kandydaci(Preferencje(rodzaj = "trail")), emptyList()).let { "trailowo" in it && "na Majorce" in it && "maj-t1" in it && "CIEKAWE" in it })
    }
}

@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [34], qualifiers = "w411dp-h891dp-xxhdpi")
class EkranyMajorkiTest {
    @get:Rule val r = createAndroidComposeRule<ComponentActivity>()
    @org.junit.Before fun wyspa() { WYSPA = MAJORKA }
    @org.junit.After fun koniec() { WYSPA = MADERA }
    private fun zrzut(n: String) = r.onRoot().captureRoboImage("build/ekrany/majorka-$n.png")
    private fun start(ciemny: Boolean = false): AppVM {
        val vm = AppVM(RuntimeEnvironment.getApplication() as Application); r.setContent { MotywMadery(ciemny) { Glowny(vm) } }
        r.waitUntil(20_000) { vm.stan.value.gotowe && vm.stan.value.przejscia.isNotEmpty() }; r.waitForIdle(); return vm
    }
    @Test fun trasy_i_szczegoly() {
        start(); zrzut("1-trasy"); r.onAllNodesWithText("Trail").onFirst().performClick(); r.waitForIdle(); r.onNodeWithText("Magaluf – Portals Vells").performClick(); r.waitForIdle(); zrzut("2-trasa")
        r.onNodeWithText("Dojazd na parking").performScrollTo(); r.onNodeWithText("O szlaku").performScrollTo(); r.waitForIdle(); zrzut("3-parking")
        r.onNodeWithContentDescription("Wróć").performClick(); r.waitForIdle(); r.onNodeWithContentDescription("Mapa").performClick(); r.waitForIdle(); zrzut("4-mapa")
    }
    @Test fun odkryj_i_plan() {
        val vm = start(); r.onNodeWithText("Odkryj").performClick(); r.waitForIdle(); zrzut("5-odkryj")
        r.onAllNodesWithText("Historia").onFirst().performClick(); r.waitForIdle(); r.onNodeWithText("Castell de Bellver").performClick(); r.waitForIdle(); zrzut("6-ciekawe"); r.onNodeWithContentDescription("Wróć").performClick(); r.waitForIdle()
        r.onNodeWithText("Mój przewodnik").performClick(); r.waitForIdle(); r.onNodeWithText("Twój przewodnik PDF").assertExists()
        r.onNodeWithText("Plan dnia").performClick(); r.waitForIdle(); zrzut("7-plan-pusty"); val p = Preferencje(data = "2027-03-01", baza = WYSPA.hotel!!, godzin = 9)
        vm.podstaw(vm.stan.value.copy(prefs = p, plany = Planer(vm.stan.value).zaproponuj(p), planTrwa = true)); r.waitForIdle(); vm.podstaw(vm.stan.value.copy(planTrwa = false)); r.waitForIdle(); zrzut("8-plan")
        r.onNodeWithText("Przebyte").performClick(); r.waitForIdle(); zrzut("9-pierwsza-wizyta")
    }
    @Test fun ciemny_i_ustawienia() { start(true); zrzut("10-ciemny"); r.onNodeWithContentDescription("Połączenie z Katalogatorem i ustawienia").performClick(); r.waitForIdle(); zrzut("11-ustawienia") }
    @Test @Config(sdk = [34], qualifiers = "w900dp-h700dp-land-xhdpi") fun tablet() { start(); zrzut("12-tablet"); r.onNodeWithText("Odkryj").performClick(); r.waitForIdle(); zrzut("13-tablet-odkryj") }
}
