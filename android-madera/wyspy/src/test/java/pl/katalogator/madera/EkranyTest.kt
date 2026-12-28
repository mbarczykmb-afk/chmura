package pl.katalogator.madera

import android.app.Application
import androidx.activity.ComponentActivity
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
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

/** Przechodzi przez całą aplikację na przykładowych (zmyślonych) danych; zrzuty w build/ekrany. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [34], qualifiers = "w411dp-h891dp-xxhdpi")
class EkranyTest {
    @get:Rule val r = createAndroidComposeRule<ComponentActivity>()
    @org.junit.Before fun wyspa() { WYSPA = MADERA }
    private fun zrzut(n: String) = r.onRoot().captureRoboImage("build/ekrany/${WYSPA.klucz}-$n.png")

    private fun start(dane: Boolean, ciemny: Boolean = false): AppVM {
        val vm = AppVM(RuntimeEnvironment.getApplication() as Application)
        r.setContent { MotywMadery(ciemny) { Glowny(vm) } }
        r.waitUntil(20_000) { vm.stan.value.gotowe && vm.stan.value.przejscia.isNotEmpty() }
        if (dane) vm.podstaw(przyklad(vm.stan.value))
        r.waitForIdle(); return vm
    }

    private fun przyklad(s: Stan): Stan {
        fun akt(ref: String, d: String) = s.pr.first { it.ref == ref }.let { t -> Aktywnosc(d, "Wędrówka ${t.nazwa}", "Hike", t.km, slad = t.punkty.maxBy { it.size }.map { listOf(it.lat, it.lon) }) }
        val w = Wyprawy(1, listOf(Wyprawa("a", "Madera (sierpień 2024)", "2024-08-04", "2024-08-16"), Wyprawa("b", "Madera (grudzień 2025)", "2025-12-14", "2025-12-20")),
            listOf(akt("PR 8", "2024-08-08"), akt("PR 6.2", "2025-12-17"), akt("PR 13", "2025-12-15")))
        val z = s.pr.filter { it.ref in listOf("PR 8", "PR 9", "PR 1", "PR 11") }.flatMap { t -> probkuj(t.punkty[0], 160.0).mapIndexed { i, p -> Zdjecie(t.osm * 100 + i, p.lat, p.lon, i % 9 == 4, "2024-08-08T12:00") } }
        val m = listOf(Miejsce(1, "Levada Przykładowa", region = "Północny zachód", kategoria = "levady", glowne = true, km = 7.0, czas = "3 godz.", podejscie = 250, lat = 32.8, lon = -17.1, strony = listOf(12), opis = "Zmyślony opis do testu układu. ".repeat(12)),
            Miejsce(2, "Kawiarnia Przykładowa", region = "Funchal", kategoria = "kawiarnie", lat = 32.65, lon = -16.91), Miejsce(3, "Miradouro Przykładowe", region = "Północny wschód", kategoria = "miradouro", lat = 32.75, lon = -16.83),
            Miejsce(4, "Restauracja Przykładowa", region = "Południowy zachód", kategoria = "restauracje", lat = 32.72, lon = -17.2))
        return s.copy(wyprawy = w, zdjecia = z, przewodnik = Przewodnik(1, "", m), polaczony = true, synchronizacja = "2026-12-27 12:00", przejscia = Dopasowanie.wszystkie(s.pr + s.inne, w, z, emptyMap()))
    }

    @Test fun szlaki_i_szczegoly() {
        start(true)
        zrzut("1-szlaki")
        r.onNodeWithContentDescription("Mapa").performClick(); r.waitForIdle(); zrzut("2-szlaki-mapa")
        r.onNodeWithContentDescription("Lista").performClick()
        r.onNodeWithText("Szukaj szlaku lub miejsca").performTextInput("lourenco"); r.waitForIdle()
        r.onNodeWithText("Vereda da Ponta de S. Lourenço").performClick(); r.waitForIdle(); zrzut("3-szlak")
        r.onNodeWithText("Dojazd na parking").performScrollTo(); r.onNodeWithText("Zarezerwuj w SIMplifica").performScrollTo(); r.waitForIdle(); zrzut("3b-parking-oplata"); r.onNodeWithText("Twoje przejścia").performScrollTo(); r.waitForIdle(); zrzut("4-szlak-dol")
        r.onNodeWithText("Przebyty: 8 sie 2024", substring = true).assertExists()
        r.onNodeWithContentDescription("Wróć").performClick(); r.waitForIdle(); r.onNodeWithText("lourenco").assertExists()
    }

    @Test fun przebyte_zdjecia_przewodnik() {
        val vm = start(true)
        r.onNodeWithText("Przebyte").performClick(); r.waitForIdle(); zrzut("5-przebyte")
        r.onNodeWithText("z 39 szlaków PR", substring = true).assertExists()
        r.onNodeWithContentDescription("Mapa").performClick(); r.waitForIdle(); zrzut("6-przebyte-mapa")
        r.onNodeWithText("Zdjęcia").performClick(); r.waitForIdle(); zrzut("7-zdjecia")
        val v = vm.stan.value; org.junit.Assert.assertTrue(v.zdjecia.any { it.film } && v.widoczne.none { it.film })
        r.onNodeWithText("Filmy (", substring = true).performClick(); r.waitForIdle(); org.junit.Assert.assertEquals(v.zdjecia.size, vm.stan.value.widoczne.size); zrzut("7b-filmy")
        r.onNodeWithText("Grudzień 2025").performClick(); r.onNodeWithText("Przebyte").performClick(); r.waitForIdle(); r.onNodeWithText("Zdjęcia").performClick(); r.waitForIdle()
        r.onNodeWithText("Grudzień 2025").assertIsSelected()
        r.onNodeWithText("Odkryj").performClick(); r.waitForIdle(); zrzut("17-odkryj"); r.onNodeWithText("Couple Away").performClick(); r.waitForIdle(); zrzut("8-przewodnik")
        r.onNodeWithText("Levada Przykładowa").performClick(); r.waitForIdle(); zrzut("9-miejsce")
    }

    @Test fun plan_dnia() {
        val vm = start(true); r.onNodeWithText("Plan dnia").performClick(); r.waitForIdle(); zrzut("14-plan-pusty")
        val s = vm.stan.value; val p = Preferencje(data = "2026-12-29", osob = 2)
        val pl = Planer(s, s.pr.associate { it.id to Prognoza(1, 11, 17, 10, 0.0, 30, 489, 1093) })
        val ai = pl.rozpisz("Balkony i wschodni przylądek", listOf(Przystanek("szlak", "pr-11", "Rano jest tu najspokojniej."), Przystanek("miejsce", "3"), Przystanek("szlak", "pr-8", "Odsłonięty teren – weź wiatrówkę.")), p, "Krótki spacer do punktu widokowego, a po południu klify Ponta de São Lourenço.", listOf("Zabierz wodę, na przylądku nie ma cienia."), "AI (przykład)")!!
        vm.podstaw(s.copy(prefs = p, plany = listOf(ai) + pl.zaproponuj(p).take(1), maKluczAI = true)); r.waitForIdle()
        vm.podstaw(vm.stan.value.copy(planTrwa = true)); r.waitForIdle(); vm.podstaw(vm.stan.value.copy(planTrwa = false)); r.waitForIdle()
        zrzut("15-plan"); r.onNodeWithText("Balkony i wschodni przylądek").assertIsDisplayed(); r.onNodeWithText("Zarezerwuj").performScrollTo(); r.waitForIdle(); zrzut("15b-plan-dol")
    }

    @Test fun wycieczka_na_kilka_dni() {
        val vm = start(true); val d = java.time.LocalDate.now().plusDays(40)
        vm.zapiszWycieczke("w1", Wycieczka("Madera wiosną", "$d", "${d.plusDays(4)}", miejsca = listOf(MiejsceWyc("h", "hotel", "Hotel testowy", 32.64, -16.93))), "")
        r.waitUntil(20_000) { vm.stan.value.aktywne.singleOrNull()?.second?.dni?.count { it.plan != null } == 3 }; assertFalseAll(vm); r.waitForIdle(); r.mainClock.advanceTimeBy(12_000)
        r.onNodeWithText("Plan dnia").performClick(); r.waitForIdle(); r.onNodeWithText("Zaplanowane dni: 3 z 5").assertExists(); zrzut("18-wycieczki"); r.onNodeWithText("Madera wiosną").performClick(); r.waitForIdle(); zrzut("19-wycieczka")
        val nazwa = vm.stan.value.aktywne[0].second.dni[1].plan!!.tytul; r.onNode(hasScrollToNodeAction()).performScrollToNode(hasText(nazwa)); r.onNodeWithText(nazwa).performClick(); r.waitForIdle(); zrzut("20-dzien")
        val e = vm.stan.value.aktywne[0].second.dni[1].plan!!.etapy; r.onNode(hasScrollToNodeAction()).performScrollToNode(hasContentDescription("Usuń z dnia: ${e[0].nazwa}")); r.onNodeWithContentDescription("Usuń z dnia: ${e[0].nazwa}").performClick()
        r.waitUntil(10_000) { vm.stan.value.aktywne[0].second.dni[1].plan?.etapy?.none { it.id == e[0].id } != false }
        r.onNodeWithContentDescription("Wróć").performClick(); r.waitForIdle(); r.onNodeWithText("Szlaki PR").performClick(); r.waitForIdle(); r.onNodeWithText("Szukaj szlaku lub miejsca").performTextInput("lourenco"); r.waitForIdle(); r.onNodeWithText("Vereda da Ponta de S. Lourenço").performClick(); r.waitForIdle()
        r.onNodeWithText("Do planu").performScrollTo().performClick(); r.waitForIdle(); r.onNodeWithText("Na który dzień?").assertExists(); r.onAllNodesWithText("wolny dzień").onFirst().performClick()
        r.waitUntil(10_000) { vm.stan.value.aktywne[0].second.dni[0].plan?.etapy?.any { it.id == "pr-8" } == true }
        r.waitUntil(5_000) { runCatching { JSON.decodeFromString<Map<String, WpisWyc>>(java.io.File(RuntimeEnvironment.getApplication().filesDir, "dane-madera/wycieczki.json").readText())["w1"]!!.v!!.dni[0].plan != null }.getOrDefault(false) }      // zapis na dysk jest tuż po zmianie na ekranie
    }
    private fun assertFalseAll(vm: AppVM) = vm.stan.value.aktywne[0].second.dni.let { d -> assertTrue(d[0].przystanki.isEmpty() && d[4].przystanki.isEmpty()); val s = d.flatMap { x -> x.przystanki.map { it.id } }; assertEquals("bez powtórek", s.size, s.toSet().size) }

    @Test fun okno_klucza_ai() {
        val vm = start(true); r.onNodeWithText("Plan dnia").performClick(); r.waitForIdle(); r.onNodeWithText("Włącz darmowe AI").performClick()
        r.waitForIdle(); r.onNodeWithText("Darmowe AI od Google").assertExists(); r.onNodeWithText("Zapisz klucz").assertIsNotEnabled(); r.onNodeWithText("Zapisz klucz").performScrollTo(); zrzut("16-klucz-ai")
        r.onNodeWithText("Klucz API").performTextInput("x".repeat(39)); r.onNodeWithText("Zapisz klucz").performScrollTo().assertIsEnabled().performClick(); r.waitForIdle(); r.onNodeWithText("Klucz AI").assertExists()
    }

    @Test fun pierwsze_uruchomienie_bez_katalogatora() {
        start(false, ciemny = true)
        zrzut("10-szlaki-ciemny")
        for (z in listOf("Przebyte", "Zdjęcia")) { r.onAllNodesWithText(z).onLast().performClick(); r.waitForIdle(); r.onNodeWithText("Połącz z Katalogatorem").assertExists() }
        zrzut("11-przewodnik-pusty")
        r.onNodeWithText("Połącz z Katalogatorem").performClick(); r.waitForIdle(); zrzut("12-polaczenie")
    }
}
