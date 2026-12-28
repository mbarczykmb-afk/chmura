package pl.katalogator.madera

import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.Assert.*
import org.junit.Test
import java.io.File

class LogikaTest {
    private val dane = JSON.decodeFromString<Szlaki>(File("src/madera/assets/szlaki.json").readText())
    private fun pr(r: String) = dane.pr.first { it.ref == r }
    private fun akt(p: List<Punkt>, data: String = "2024-08-08") = Aktywnosc(data, "x", "Hike", 1.0, slad = p.map { listOf(it.lat, it.lon) })
    private fun dop(s: Szlak, a: List<Aktywnosc> = emptyList(), z: List<Zdjecie> = emptyList(), w: List<Wyprawa> = emptyList(), r: Map<String, Boolean> = emptyMap()) =
        Dopasowanie.wszystkie(listOf(s), Wyprawy(aktywnosci = a, wyprawy = w), z, r)[s.id]!!

    @Test fun dane_szlakow_sa_kompletne() {
        assertEquals(42, dane.pr.size); assertTrue(dane.inne.size > 60)
        assertEquals((dane.pr + dane.inne).size, (dane.pr + dane.inne).map { it.id }.distinct().size)
        for (s in dane.pr) {
            assertTrue(s.ref, s.opis.length > 60 && s.rady.isNotEmpty() && s.czasMin > 0 && s.km > 0 && s.start.isNotEmpty())
            val p = s.punkty.flatten()
            assertTrue(s.ref, p.size > 10 && p.all { it.lat in 32.6..33.15 && it.lon in -17.3..-16.25 })
            val dl = (if (s.warianty) s.punkty.take(1) else s.punkty).sumOf { o -> o.zipWithNext().sumOf { (a, b) -> odleglosc(a, b) } } / 1000
            assertTrue("${s.ref}: ślad $dl km, oficjalnie ${s.km}", dl in s.km * 0.6..s.km * 1.35)   // ślad pasuje do oficjalnej długości
        }
    }

    @Test fun poczatek_sladu_to_poczatek_szlaku() {
        fun start(r: String, la: Double, lo: Double) = assertTrue(r, odleglosc(pr(r).punkty[0][0], Punkt(la, lo)) < 900)
        start("PR 1", 32.7354, -16.9288); start("PR 1.2", 32.7653, -16.9213); start("PR 8", 32.7431, -16.7010); start("PR 9", 32.7837, -16.9060)
        start("PR 5", 32.7472, -16.8258); start("PR 6", 32.7540, -17.1330); start("PR 13", 32.7671, -17.1077); start("PR 1.3", 32.7603, -16.9416)
    }

    @Test fun przebyty_gdy_slad_pokrywa_trase() {
        val s = pr("PR 8"); val p = s.punkty.maxBy { it.size }
        val drgania = p.mapIndexed { i, q -> Punkt(q.lat + if (i % 2 == 0) .00015 else -.00015, q.lon) }   // ok. 17 m błędu GPS
        dop(s, listOf(akt(drgania))).let { assertEquals(Dowod.SLAD, it.dowod); assertTrue(it.zaliczony); assertEquals(listOf("2024-08-08"), it.daty) }
        val probki = probkuj(p, 20.0)
        assertEquals(Dowod.CZESCIOWO, dop(s, listOf(akt(probki.take(probki.size * 2 / 5)))).dowod)
        // dwie połowy z dwóch dni razem dają całość
        assertEquals(2, dop(s, listOf(akt(probki.take(probki.size / 2)), akt(probki.drop(probki.size / 2), "2025-01-01"))).also { assertTrue(it.zaliczony) }.daty.size)
        assertEquals(Dowod.BRAK, dop(s, listOf(akt(pr("PR 13").punkty[0]))).dowod)
        assertEquals(Dowod.BRAK, dop(s, listOf(akt(p).copy(typ = "Ride"))).dowod)
    }

    @Test fun wystarczy_jeden_wariant() {
        val s = pr("PS PR 2"); assertTrue(s.warianty)
        for (w in s.punkty) assertTrue(dop(s, listOf(akt(w))).zaliczony)
    }

    @Test fun sasiedni_szlak_nie_zalicza_sie_sam() {
        val a = akt(pr("PR 6.2").punkty.flatten())
        assertFalse(dop(pr("PR 6"), listOf(a)).zaliczony); assertFalse(dop(pr("PR 6.1"), listOf(a)).zaliczony); assertTrue(dop(pr("PR 6.2"), listOf(a)).zaliczony)
    }

    @Test fun zdjecia_i_marsz_to_tylko_prawdopodobnie() {
        val s = pr("PR 9"); val p = probkuj(s.punkty[0], 40.0)
        fun zdj(l: List<Punkt>) = l.mapIndexed { i, q -> Zdjecie(i.toLong(), q.lat, q.lon, false, "2023-02-07T12:0${i % 10}") }
        dop(s, z = zdj((0 until 12).map { p[it * (p.size - 1) / 11] })).let { assertEquals(Dowod.ZDJECIA, it.dowod); assertFalse(it.zaliczony); assertTrue(it.prawdopodobny) }
        assertEquals(Dowod.BRAK, dop(s, z = zdj(List(30) { p[0] })).dowod)          // same zdjęcia z parkingu
        val m = Wyprawa("1", od = "2023-02-04", `do` = "2023-02-12", dni = listOf(Dzien("2023-02-07", 9.0, listOf(Marsz(9.0, listOf(p[0].lat, p[0].lon), listOf(p.last().lat, p.last().lon))))))
        assertEquals(Dowod.MARSZ, dop(s, w = listOf(m)).dowod)
    }

    @Test fun reczne_oznaczenie_wygrywa() {
        val s = pr("PR 8")
        assertTrue(dop(s, r = mapOf(s.id to true)).zaliczony)
        assertEquals(Dowod.BRAK, dop(s, listOf(akt(s.punkty.flatten())), r = mapOf(s.id to false)).dowod)
    }

    @Test fun status_z_tabeli_ifcn() {
        fun w(nr: String, st: String) = "<tr><td colspan=\"2\"><img></td><td><strong>$nr</strong></td><td>N</td><td>1 km</td><td>A &ndash; B</td><td><p><span>$st</span></p></td><td>IFCN</td></tr>"
        val n = "<tr><td>PAINEL</td><td>PR</td><td>NOME DO PERCURSO</td></tr>"
        val m = StatusIfcn.odczytaj("<table>$n${w("1", "ABERTO/OPEN</span></p><p>Percurso &#8211; uwaga")}${w("6.1", "ENCERRADO/CLOSED")}${w("7", "???")}</table><table>$n${w("1", "ABERTO")}</table>")
        assertEquals(StatusSzlaku(true, "Percurso – uwaga"), m["PR 1"]); assertFalse(m["PR 6.1"]!!.otwarty); assertNull(m["PR 7"]); assertTrue(m["PS PR 1"]!!.otwarty)
        System.getenv("IFCN_HTML")?.let { f ->      // prawdziwa strona, gdy jest pod ręką
            val p = StatusIfcn.odczytaj(File(f).readText()); assertEquals(dane.pr.map { it.ref }.toSet(), p.keys)
            for (s in dane.pr) assertEquals(s.ref, s.otwarty, p[s.ref]!!.otwarty)
        }
    }

    @Test fun adres_katalogatora() {
        assertEquals("http://100.64.1.2:8765/", Klient.normalizuj(" 100.64.1.2 ")); assertEquals("http://100.64.1.2:8766/", Klient.normalizuj("http://100.64.1.2:8766/galeria"))
        assertEquals("https://dom.ts.net/", Klient.normalizuj("https://dom.ts.net")); assertEquals("", Klient.normalizuj(" "))
    }

    @Test fun logowanie_ponowne_i_token_tylko_dla_katalogatora() {
        val s = MockWebServer(); val obcy = MockWebServer(); s.start(); obcy.start()
        val k = Klient(s.url("/").toString(), "stary", "1234")
        s.enqueue(MockResponse().setResponseCode(401).setBody("{\"blad\":\"Podaj PIN\"}")); s.enqueue(MockResponse().setBody("{\"t\":\"nowy\"}")); s.enqueue(MockResponse().setBody("{\"punkty\":[[5,32.7,-17.0,1,\"2024-01-02T03:04\"]]}"))
        assertEquals(listOf(Zdjecie(5, 32.7, -17.0, true, "2024-01-02T03:04")), Klient.zdjecia(k.pobierz("api/g/madera/zdjecia", "z" to "biblioteka")))
        assertEquals("stary", s.takeRequest().getHeader("X-Token")); assertEquals("{\"pin\":\"1234\"}", s.takeRequest().body.readUtf8())
        s.takeRequest().let { assertEquals("nowy", it.getHeader("X-Token")); assertEquals("/api/g/madera/zdjecia?z=biblioteka", it.path) }
        obcy.enqueue(MockResponse()); k.http.newCall(okhttp3.Request.Builder().url(obcy.url("/")).build()).execute().close()
        assertNull(obcy.takeRequest().getHeader("X-Token"))
        s.enqueue(MockResponse().setResponseCode(403).setBody("{\"blad\":\"Włącz na komputerze\"}"))
        assertEquals("Włącz na komputerze", assertThrows(BladKatalogatora::class.java) { k.pobierz("api/g/madera/wyprawy") }.message)
        s.shutdown(); obcy.shutdown()
    }

    @Test fun przelacza_sie_na_drugi_adres() {
        assertTrue(Klient.tailscale("100.68.1.2")); assertFalse(Klient.tailscale("100.20.1.2")); assertFalse(Klient.tailscale("192.168.1.5"))
        val lista = listOf("http://192.168.1.5:8765/", "http://172.20.0.1:8765/", "http://100.68.1.2:8765/")
        assertEquals("http://100.68.1.2:8765/", Klient.drugi("192.168.1.5", lista)); assertEquals("http://192.168.1.5:8765/", Klient.drugi("100.68.1.2", lista)); assertEquals("", Klient.drugi("192.168.1.5", lista.take(2)))
        val s = MockWebServer(); s.start(); val zamkniety = MockWebServer().apply { start() }; val zly = zamkniety.url("/").toString(); zamkniety.shutdown()
        val k = Klient(zly, "tok", "1").apply { zapasowy = s.url("/").toString() }
        s.enqueue(MockResponse().setBody("a")); s.enqueue(MockResponse().setBody("b"))
        assertEquals("a", k.pobierz("api/g/madera/wyprawy")); assertEquals("tok", s.takeRequest().getHeader("X-Token")); assertEquals("sieć domowa", k.polaczenie())
        assertEquals("b", k.pobierz("api/g/madera/wyprawy")); assertTrue(k.miniatura(1)!!.startsWith(zly))      // adres miniatury stały = pamięć obrazów działa
        s.enqueue(MockResponse().setResponseCode(403).setBody("{\"blad\":\"nie\"}")); assertEquals("nie", assertThrows(BladKatalogatora::class.java) { k.pobierz("x") }.message)
        s.shutdown(); assertThrows(java.io.IOException::class.java) { k.pobierz("x") }
    }

    @Test fun okresy_zdjec_takze_bez_wyprawy() {
        fun z(d: String, n: Int) = List(n) { Zdjecie(it.toLong(), 32.7, -17.0, false, "${d}T12:00") }
        val w = listOf(Wyprawa("a", od = "2025-12-14", `do` = "2025-12-20"))
        val o = pl.katalogator.madera.ui.okresyZdjec(w, z("2025-12-20", 9) + z("2026-12-21", 7) + z("2024-03-03", 2))
        assertEquals(listOf("Grudzień 2026", "Grudzień 2025"), o.map { it.second }); assertTrue("2026-12-31T23:59" in o[0].third && "2025-12-20T12:00" in o[1].third)
    }

    @Test fun wspolne_z_komputerem_nowsze_wygrywa() {
        val telefon = Wspolne(mapOf("a" to Oznaczenie(true, 10), "b" to Oznaczenie(false, 50)), WspolnePlany(5)); val komputer = Wspolne(mapOf("a" to Oznaczenie(null, 20), "b" to Oznaczenie(true, 40), "c" to Oznaczenie(true, 1)), WspolnePlany(5))
        val n = telefon.nowsze(komputer); assertEquals(setOf("a", "c"), n.oznaczenia.keys); assertNull(n.oznaczenia["a"]!!.v); assertEquals(0L, n.plany.t)
        assertEquals(telefon, JSON.decodeFromString<Wspolne>(JSON.encodeToString(telefon)))
        assertEquals(komputer.oznaczenia, JSON.decodeFromString<Wspolne>("{\"oznaczenia\":{\"a\":{\"v\":null,\"t\":20},\"b\":{\"v\":true,\"t\":40},\"c\":{\"v\":true,\"t\":1}},\"plany\":{\"t\":5,\"lista\":[]}}").oznaczenia)
    }
    @Test fun nowa_wersja_i_zmiany() {
        fun w(t: String, opis: String, plik: String = "a.apk") = "{\"tag_name\":\"$t\",\"html_url\":\"s\",\"body\":\"$opis\",\"assets\":[{\"name\":\"$plik\",\"browser_download_url\":\"https://x/$t\"}]}"
        val j = "[${w("v1.99.0", "- Windows")},${w("madera-v0.9.0", "- dziewiąta")},${w("madera-v0.10.0", "Zmiany:\\n- dziesiąta\\n* druga")},${w("madera-v2.0.0", "- bez pliku", "x.txt")},${w("madera-v0.1.0", "- stara")}]"
        val n = Aktualizacje.wybierz(j, "0.1.0")!!
        assertEquals("0.10.0", n.wersja); assertEquals(listOf("dziesiąta", "druga", "dziewiąta"), n.zmiany); assertEquals("https://x/madera-v0.10.0", n.apk)
        assertNull(Aktualizacje.wybierz(j, "0.10.0")); assertNull(Aktualizacje.wybierz("[]", "0.1.0"))
        val z = JSON.decodeFromString<List<Zmiany>>(File("src/madera/assets/zmiany.json").readText())
        assertEquals("najnowszy wpis w zmiany.json = wersja aplikacji", BuildConfig.VERSION_NAME, z.first().wersja); assertTrue(z.all { it.zmiany.isNotEmpty() })
    }

    @Test fun wyszukiwanie_bez_ogonkow() {
        assertTrue(pl.katalogator.madera.ui.pasuje("fajã ro", "Levada Fajã do Rodrigues")); assertTrue(pl.katalogator.madera.ui.pasuje("sao lourenco", "Ponta de São Lourenço"))
        assertFalse(pl.katalogator.madera.ui.pasuje("risco", "Levada do Rei")); assertEquals("22 szlaki", pl.katalogator.madera.ui.liczba(22, "szlak", "szlaki", "szlaków")); assertEquals("12 szlaków", pl.katalogator.madera.ui.liczba(12, "szlak", "szlaki", "szlaków"))
    }
}
