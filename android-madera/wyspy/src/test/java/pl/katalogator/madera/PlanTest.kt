package pl.katalogator.madera

import okhttp3.OkHttpClient
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.Assert.*
import org.junit.Test
import java.io.File
import java.io.IOException

class PlanTest {
    @org.junit.Before fun wyspa() { WYSPA = MADERA }
    private val dane = JSON.decodeFromString<Szlaki>(File("src/main/assets/madera/szlaki.json").readText())
    private fun pr(r: String) = dane.pr.first { it.ref == r }
    private val miejsca = listOf(Miejsce(1, "Kawiarnia X", kategoria = "kawiarnie", lat = 32.7360, lon = -16.8860, opis = "TAJNY OPIS"), Miejsce(2, "Miradouro Y", kategoria = "miradouro", lat = 32.7400, lon = -16.8900), Miejsce(3, "Bez położenia", kategoria = "kawiarnie"))
    private val st = Stan(pr = dane.pr.map { it.copy(otwarty = it.ref != "PR 9") }, inne = dane.inne, przewodnik = Przewodnik(miejsca = miejsca))
    private val p = Preferencje(data = "2026-12-28")

    @Test fun ceny_z_portarii() {
        assertEquals(10.5, Cennik.cena(pr("PR 1")), 0.0); assertEquals(4.5, Cennik.cena(pr("PR 8")), 0.0); assertEquals(0.0, Cennik.cena(pr("PR 3")), 0.0)
        assertEquals(4.5, Cennik.dzien(listOf(pr("PR 8"))), 0.0); assertEquals(9.0, Cennik.dzien(listOf(pr("PR 8"), pr("PR 11"), pr("PR 18"))), 0.0)
        assertEquals("PR 1.2 w cenie PR 1", 10.5, Cennik.dzien(listOf(pr("PR 1"), pr("PR 1.2"))), 0.0); assertEquals(15.0, Cennik.dzien(listOf(pr("PR 1"), pr("PR 11"))), 0.0)
        assertEquals(4.5, Cennik.dzien(listOf(pr("PR 8"), pr("PR 3"))), 0.0)
    }

    @Test fun kod_plus() { assertEquals("8FVC9G8F+6X", kodPlus(Punkt(47.365590, 8.524997))); assertTrue(kodPlus(Punkt(32.7431, -16.7010)).startsWith("8C")) }

    // --- wycieczki na kilka dni (te same liczby i zasady sprawdza tests/test_wyspa.py na komputerze) ---
    private val hotel = MiejsceWyc("h", "hotel", "Hotel testowy", 32.65, -16.9086)
    private fun wyc() = Wycieczka("", "2027-01-10", "2027-01-14", miejsca = listOf(hotel, MiejsceWyc("m1", nazwa = "Punkt", lat = 32.7, lon = -16.95))).uporzadkowana()

    @Test fun wycieczka_ma_wszystkie_dni() {
        val w = wyc(); assertEquals("Madera 2027", w.nazwa); assertEquals(listOf("lotnisko", "hotel", "inne"), w.miejsca.map { it.typ })
        assertEquals(listOf("lotnisko" to "h", "h" to "h", "h" to "h", "h" to "h", "h" to "lotnisko"), w.dni.map { it.skad to it.dokad })
        val x = w.zDniem("2027-01-11", listOf(PrzystanekDnia("szlak", "pr-8"), PrzystanekDnia("wlasne", "m1"))).zDniem("2027-01-11", listOf(PrzystanekDnia("szlak", "pr-8")))
        assertEquals(2, x.dni[1].przystanki.size); assertEquals("usunięte miejsce znika z dni", listOf("pr-8"), x.copy(miejsca = listOf(hotel), `do` = "2027-01-12").uporzadkowana().dni[1].przystanki.map { it.id })
        assertEquals(31, x.copy(`do` = "2027-12-01").uporzadkowana().dni.size)
    }
    @Test fun dzien_wycieczki_liczy_tak_samo_jak_komputer() {
        val ciekawe = JSON.decodeFromString<List<Ciekawe>>(File("src/main/assets/madera/miejsca.json").readText()); val s = st.copy(ciekawe = ciekawe)
        val w = wyc().zDniem("2027-01-11", listOf(PrzystanekDnia("szlak", "pr-8"), PrzystanekDnia("wlasne", "m1", trwa = 30), PrzystanekDnia("miejsce", "mad-3"), PrzystanekDnia("miejsce", "nie-ma")))
        val pl = Planer(s).dzien(w, w.dni[1])!!
        assertEquals(listOf(listOf(50, 33, 590, 165, 0), listOf(55, 36, 810, 30, 0), listOf(20, 11, 860, 40, 0)), pl.etapy.map { listOf(it.dojazdMin, it.dojazdKm, it.przyjazd, it.trwa, it.powrotNaStart) })
        assertEquals(905, pl.powrot); assertEquals(4.5, pl.kosztOsoba, 0.0); assertEquals("Hotel testowy", pl.dokad!!.nazwa); assertTrue(pl.ostrzezenia.none { "dłużej niż" in it })
        val u = Planer(s).zaproponuj(p.copy(trudnosc = 3), 1, Trasa(hotel.baza, hotel.baza, pomin = setOf("pr-8", "pr-1"))).single(); assertTrue(u.etapy.none { it.id == "pr-8" || it.id == "pr-1" } && u.skad!!.nazwa == "Hotel testowy")
        assertNotNull("same miejsca też są planem", Planer(s).dzien(w, w.dni[2].copy(przystanki = listOf(PrzystanekDnia("miejsce", "mad-3")))))
        val m = Wspolne(wycieczki = mapOf("a" to WpisWyc(w, 5), "b" to WpisWyc(w, 5))).nowsze(Wspolne(wycieczki = mapOf("a" to WpisWyc(null, 6), "b" to WpisWyc(null, 4)))); assertEquals(setOf("a"), m.wycieczki.keys)
        assertEquals(w, JSON.decodeFromString<Wycieczka>(kotlinx.serialization.json.Json.encodeToString(Wycieczka.serializer(), w)))
    }
    @Test fun polozenie_z_map_google() {
        for ((t, a, b) in listOf(Triple("32.65, -16.91", 32.65, -16.91), Triple("https://www.google.com/maps/place/Hotel+Przyk%C5%82ad/@32.64,-16.92,17z/data=!3m1!4b1!3d32.6431!4d-16.9222", 32.6431, -16.9222), Triple("https://maps.google.com/?q=39.5,2.5", 39.5, 2.5),
            Triple("https://www.google.com/maps/search/?api=1&query=32.7%2C-16.9", 32.7, -16.9), Triple("https://consent.google.com/ml?continue=https://www.google.com/maps/place/x/data%3D!3d32.6!4d-16.8", 32.6, -16.8))) assertEquals(t, Punkt(a, b), Polozenie.wspolrzedne(t))
        assertNull(Polozenie.wspolrzedne("Hotel 5 gwiazdek")); assertTrue(Polozenie.mapyGoogle("https://maps.app.goo.gl/abc") && Polozenie.mapyGoogle("https://www.google.com.br/maps"))
        for (z in listOf("http://127.0.0.1/", "https://google.com.zly.pl/", "https://zly.pl/?google.com", "https://goo.gl.zly.pl/")) assertFalse(z, Polozenie.mapyGoogle(z))
    }

    @Test fun parkingi_przy_szlakach() {
        assertTrue(dane.pr.count { it.parkingi.isNotEmpty() } >= 34)
        for (s in dane.pr + dane.inne) for ((lista, punkt) in listOf(s.parkingi to s.punkty.first().first(), s.parkingiMeta to s.punkty.last().last())) for (x in lista) if (s.dojscie.isEmpty()) {
            assertTrue(s.nazwa, odleglosc(x.punkt, punkt) < 720); assertTrue(kotlin.math.abs(odleglosc(x.punkt, punkt) - x.m) < 30) }
        assertTrue(pr("PR 1.1").dojscie.isNotEmpty() && pr("PR 8").parkingi[0].adres.contains("ER214"))
    }

    @Test fun plan_bez_ai_miesci_sie_w_czasie() {
        for (b in Planer.BAZY.keys) for (g in listOf(4, 8, 11)) {
            val q = p.copy(baza = b, godzin = g); val l = Planer(st).zaproponuj(q)
            assertTrue("$b $g h", l.isNotEmpty())
            for (x in l) {
                assertTrue("$b $g: ${x.powrot}", x.powrot <= q.wyjazd + g * 60); assertTrue(x.ostrzezenia.none { "zamknięty" in it || "dłużej" in it })
                assertTrue(x.etapy.filter { it.szlak }.all { e -> st.szlak(e.id)!!.let { it.otwarty && !it.portoSanto && it.trudnosc in 1..2 } })
                var t = q.wyjazd; for (e in x.etapy) { assertEquals(t + e.dojazdMin, e.przyjazd); t = e.przyjazd + e.trwa + e.powrotNaStart }; assertEquals(t + x.powrotDojazd, x.powrot)
            }
            assertEquals("propozycje bez powtórek", l.flatMap { x -> x.etapy.filter { it.szlak }.map { it.id } }.size, l.flatMap { x -> x.etapy.filter { it.szlak }.map { it.id } }.toSet().size)
        }
        val wolne = Planer(st).zaproponuj(p.copy(bezplatne = true)); assertTrue(wolne.isNotEmpty() && wolne.all { it.kosztOsoba == 0.0 })
        val byl = st.copy(przejscia = st.pr.associate { it.id to Przejscie(Dowod.SLAD) }); assertTrue(Planer(byl).zaproponuj(p).isEmpty()); assertTrue(Planer(byl).zaproponuj(p.copy(tylkoNowe = false)).isNotEmpty())
    }

    @Test fun zla_pogoda_zmienia_plan() {
        val bez = Planer(st).zaproponuj(p)[0].etapy.filter { it.szlak }.map { it.id }.toSet()
        val burza = bez.associateWith { Prognoza(95, 5, 9, 100, 25.0, 90, 480, 1080) }
        assertTrue(Planer(st, burza).zaproponuj(p)[0].etapy.none { it.id in bez })
    }

    @Test fun prognoza_kilku_miejsc() {
        fun d(k: Int) = "{\"daily\":{\"weather_code\":[$k],\"temperature_2m_min\":[8.4],\"temperature_2m_max\":[14.6],\"precipitation_probability_max\":[null],\"precipitation_sum\":[0.4],\"wind_gusts_10m_max\":[50.2],\"sunrise\":[\"2026-12-28T08:09\"],\"sunset\":[\"2026-12-28T18:13\"]}}"
        assertEquals(Prognoza(2, 8, 15, 0, 0.4, 50, 489, 1093), Pogoda.odczytaj(d(2)).single()); assertEquals("przejaśnienia, 8–15°C, opady 0%, porywy 50 km/h", Pogoda.odczytaj(d(2))[0].opis())
        val s = MockWebServer(); s.start(); s.enqueue(MockResponse().setBody("[${d(1)},${d(95)}]"))
        val w = Pogoda.pobierz(OkHttpClient(), listOf(pr("PR 6"), pr("PR 8"), pr("PR 6.1")), "2026-12-28", s.url("/f").toString())
        assertEquals(w["pr-6"], w["pr-6.1"]); assertEquals(95, w["pr-8"]!!.kod); assertTrue(s.takeRequest().path!!.contains("latitude=32.7")); s.shutdown()
    }

    private fun odp(t: String) = MockResponse().setBody("{\"candidates\":[{\"content\":{\"parts\":[{\"thought\":true,\"text\":\"myślę\"},{\"text\":${kotlinx.serialization.json.JsonPrimitive(t)}}]}}]}")
    private val modele = "{\"models\":[" + listOf("gemini-2.5-flash", "gemini-3.8-flash", "gemini-3.8-flash-lite", "gemini-3.8-flash-image", "gemini-3.1-pro", "gemma-3").joinToString(",") { "{\"name\":\"models/$it\",\"supportedGenerationMethods\":[\"generateContent\"]}" } + "]}"

    @Test fun ai_wybiera_tylko_z_listy_a_godziny_liczy_aplikacja() {
        val s = MockWebServer(); s.start(); val g = Gemini(OkHttpClient(), "KLUCZ", s.url("/").toString())
        s.enqueue(MockResponse().setBody(modele)); s.enqueue(MockResponse().setResponseCode(429).setBody("{}"))
        s.enqueue(odp("{\"tytul\":\"Balcony\",\"uzasadnienie\":\"Bo ładnie\",\"etapy\":[{\"id\":\"pr-11\",\"uwaga\":\"Rano pusto\"},{\"id\":\"zmyślony\",\"uwaga\":\"\"},{\"id\":\"pr-9\",\"uwaga\":\"zamknięty\"},{\"id\":\"m1\",\"uwaga\":\"Kawa\"},{\"id\":\"m3\",\"uwaga\":\"\"}],\"rady\":[\"Weź kurtkę\"]}"))
        val x = g.plan(Planer(st), st, p.copy(zyczenia = "kawa z widokiem"))
        assertEquals(listOf("pr-11", "1"), x.etapy.map { it.id }); assertEquals("AI (gemini-2.5-flash)", x.zrodlo); assertEquals("Rano pusto", x.etapy[0].uwaga); assertEquals(4.5, x.kosztOsoba, 0.0); assertTrue(x.powrot > p.wyjazd + 120)
        s.takeRequest().let { assertEquals("KLUCZ", it.getHeader("x-goog-api-key")); assertFalse(it.path!!.contains("KLUCZ")) }
        assertTrue(s.takeRequest().path!!.contains("gemini-3.8-flash:generateContent"))
        val t = s.takeRequest().body.readUtf8(); assertTrue("kawa z widokiem" in t && "Kawiarnia X" in t && "pr-11" in t); assertFalse("opisy z przewodnika nie wychodzą", "TAJNY" in t); assertFalse("zamkniętych nie proponujemy", "pr-9 |" in t)
        s.shutdown()
    }

    @Test fun bledy_ai_po_ludzku() {
        val s = MockWebServer(); s.start(); val g = Gemini(OkHttpClient(), "zly", s.url("/").toString())
        fun blad() = assertThrows(IOException::class.java) { g.plan(Planer(st), st, p) }.message!!
        s.enqueue(MockResponse().setResponseCode(400).setBody("{\"error\":{\"details\":[{\"reason\":\"API_KEY_INVALID\"}]}}")); assertTrue("klucza" in blad())
        s.enqueue(MockResponse().setBody(modele)); repeat(3) { s.enqueue(MockResponse().setResponseCode(429)) }; assertTrue("limit" in blad())
        s.enqueue(MockResponse().setBody(modele)); s.enqueue(odp("{\"tytul\":\"x\",\"uzasadnienie\":\"\",\"etapy\":[{\"id\":\"nic\",\"uwaga\":\"\"}],\"rady\":[]}")); assertTrue("nie wybrało" in blad())
        s.enqueue(MockResponse().setBody(modele)); s.enqueue(odp("to nie jest json")); assertTrue("nieczytelny" in blad()); s.shutdown()
    }
}
