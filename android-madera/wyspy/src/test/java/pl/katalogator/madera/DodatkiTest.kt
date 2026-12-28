package pl.katalogator.madera

import kotlinx.serialization.json.*
import okhttp3.OkHttpClient
import okhttp3.mockwebserver.*
import org.junit.After
import org.junit.Assert.*
import org.junit.Test
import java.io.File
import java.nio.file.Files
import java.time.LocalDate

class DodatkiTest {
    private fun szlaki(w: String) = JSON.decodeFromString<Szlaki>(File("src/main/assets/$w/szlaki.json").readText())
    private fun linki(w: String) = JSON.decodeFromString<Linki>(File("src/main/assets/$w/linki.json").readText())
    @After fun wyspa() { WYSPA = MADERA }

    @Test fun prowadzenie_alarmuje_dopiero_po_trzech_odczytach_i_nie_przed_startem() {
        val s = szlaki("madera").pr.first { it.ref == "PR 8" }; val p = s.punkty[0]; val n = Nawigator(s.punkty); fun obok(q: Punkt, m: Double) = Punkt(q.lat + m / 111_195, q.lon)
        assertEquals(s.km * 1000, n.dlugosc.toDouble(), s.km * 120)
        repeat(5) { val t = n.polozenie(Punkt(p[0].lat + .02, p[0].lon)); assertFalse(t.poza); assertFalse(t.rozpoczete) }      // na parkingu daleko od szlaku nie wyje
        val a = n.polozenie(p[0]); assertTrue(a.rozpoczete && !a.poza && a.przeszedl < 50)
        val sr = p[p.size / 2]; repeat(40) { i -> n.polozenie(p[p.size / 2 * i / 40]) }; val b = n.polozenie(sr); assertTrue("$b", b.odchylenie < 15 && b.przeszedl in 500..n.dlugosc - 500 && kotlin.math.abs(b.przeszedl + b.zostalo - n.dlugosc) < 5)
        val daleko = Punkt(sr.lat + .01, sr.lon + .01); assertFalse(n.polozenie(daleko).poza); assertFalse(n.polozenie(daleko).poza); assertTrue(n.polozenie(daleko).poza); assertFalse(n.polozenie(sr).poza)
        assertEquals("Do szlaku masz 1,2 km", UslugaProwadzenia.opis(NaTrasie(1200, 0, 0, false, false))); assertTrue(UslugaProwadzenia.opis(NaTrasie(90, 5, 5, true, true)).startsWith("Poza szlakiem: 90 m"))
    }
    @Test fun skrzyzowanie_nie_przerzuca_na_inny_odcinek() {      // tam i z powrotem po tej samej drodze
        val tam = (0..100).map { Punkt(32.7 + it * .0002, -17.0) }; val n = Nawigator(listOf(tam + tam.reversed().drop(1))); var ost = 0
        for (q in tam + tam.reversed().drop(1)) { val t = n.polozenie(q); assertTrue("${t.przeszedl} po $ost", t.przeszedl >= ost - 260); ost = maxOf(ost, t.przeszedl) }
        assertTrue("$ost z ${n.dlugosc}", ost > n.dlugosc * .9)
    }
    @Test fun odznaki_i_trasy_rowerowe() {
        for (w in listOf("madera", "majorka")) { val s = szlaki(w); val idy = (s.pr + s.inne).map { it.id }.toSet(); val l = linki(w)
            assertTrue(l.kamery.isNotEmpty() && l.autobusy.isNotEmpty() && (l.kamery + l.autobusy).all { it.url.startsWith("https://") }); assertEquals(l.odznaki.size, l.odznaki.map { it.id }.toSet().size)
            for (o in l.odznaki) { assertTrue(o.id, idy.containsAll(o.lista) && o.prog >= 1 && (o.typ != "zbior" || o.lista.size >= o.prog)); assertEquals(0, o.ile(emptyList())); assertTrue("${o.id} da się zdobyć", o.ile(s.pr + s.inne) >= o.prog) } }
        val r = szlaki("majorka").inne.filter { it.rodzaj == "rower" }; assertEquals(10, r.size); assertTrue(r.all { it.czasMin > 0 && it.przewyzszenie > 0 && it.profil.size > 20 && it.opis.isNotEmpty() })
        val t = r.first { it.id == "rower-formentor" }; val sl = t.punkty.maxBy { it.size }.map { listOf(it.lat, it.lon) }; fun dow(typ: String) = Dopasowanie.wszystkie(listOf(t), Wyprawy(aktywnosci = listOf(Aktywnosc("2027-05-01", typ = typ, slad = sl))), emptyList(), emptyMap())[t.id]!!.dowod
        assertEquals(Dowod.SLAD, dow("Ride")); assertEquals(Dowod.BRAK, dow("Hike"))
    }
    @Test fun morze_progi_i_odczyt() {
        fun s(f: Double, p: Int = 10) = DzienMorza("", f, null, 0, p, 0).stan.second
        assertEquals(listOf(0, 0, 1, 2, 1), listOf(s(.2), s(.7), s(1.0), s(1.5), s(.2, 60)))
        val a = Json.parseToJsonElement("""{"daily":{"time":["2027-05-01","2027-05-02"],"wave_height_max":[0.62,null]},"hourly":{"sea_surface_temperature":[${List(48) { "19.${it % 10}" }.joinToString()}]}}""").jsonObject
        val b = Json.parseToJsonElement("""{"daily":{"wind_speed_10m_max":[21.4,1],"wind_gusts_10m_max":[38,1],"uv_index_max":[7.6,1]}}""").jsonObject
        assertEquals(listOf(DzienMorza("2027-05-01", .62, 19, 21, 38, 8)), Morze.odczytaj(a, b)); assertTrue(Morze.odczytaj(buildJsonObject { }, b).isEmpty())
    }
    @Test fun gpx_ma_slad_i_wysokosci() {
        val s = szlaki("madera").pr.first { it.ref == "PR 8" }.copy(nazwa = "A & <B>"); val g = Gpx.plik(s); val d = javax.xml.parsers.DocumentBuilderFactory.newInstance().newDocumentBuilder().parse(g.byteInputStream())
        assertEquals("PR 8 A & <B>", d.getElementsByTagName("name").item(0).textContent); assertEquals(s.punkty.sumOf { it.size }, d.getElementsByTagName("trkpt").length)
        val w = d.getElementsByTagName("ele"); assertTrue((0 until w.length).map { w.item(it).textContent.toInt() }.all { it in s.profil.minOf { p -> p[1] }..s.profil.maxOf { p -> p[1] } })
    }
    @Test fun mapa_pobiera_sie_dalej_po_zerwaniu_i_sprawdza_sume() {
        val dane = ByteArray(300_000) { (it * 7).toByte() }; val sha = java.security.MessageDigest.getInstance("SHA-256").digest(dane).joinToString("") { "%02x".format(it) }; val zakresy = ArrayList<String?>(); var psuj = true
        val srv = MockWebServer().apply { dispatcher = object : Dispatcher() { override fun dispatch(r: RecordedRequest): MockResponse { val z = r.getHeader("Range"); zakresy += z; val od = z?.substringAfter('=')?.substringBefore('-')?.toInt() ?: 0
            return MockResponse().setResponseCode(if (z != null) 206 else 200).setBody(okio.Buffer().write(dane, od, dane.size - od)).apply { if (psuj) { psuj = false; socketPolicy = SocketPolicy.DISCONNECT_DURING_RESPONSE_BODY } } } }; start() }
        val f = Files.createTempDirectory("m").toFile(); val m = MapaZapas(f, MADERA); val z = MapaZapas.Zrodlo("http://127.0.0.1:${srv.port}/x", sha, dane.size.toLong())
        assertTrue(runCatching { m.pobierz(OkHttpClient(), z) { } }.isFailure); assertFalse(m.jest)
        m.pobierz(OkHttpClient(), z) { }; assertTrue(m.jest); assertArrayEquals(dane, m.plik.readBytes()); assertTrue("$zakresy", zakresy.size == 2 && zakresy[1]!!.startsWith("bytes="))
        m.usun(); assertTrue(runCatching { m.pobierz(OkHttpClient(), z.copy(sha256 = "0")) { } }.exceptionOrNull()!!.message!!.contains("błędem")); assertFalse(m.jest); srv.shutdown()
    }
    @Test fun szlaki_z_planu_do_pilnowania() {
        val s = szlaki("madera").pr; val d = LocalDate.of(2027, 1, 10); fun dz(x: String, id: String) = DzienWyc(x, przystanki = listOf(PrzystanekDnia("szlak", id), PrzystanekDnia("miejsce", "m")))
        val w = mapOf("a" to WpisWyc(Wycieczka("A", "2027-01-05", "2027-01-20", dni = listOf(dz("2027-01-09", s[0].id), dz("2027-01-12", s[1].id), dz("2027-01-12", "nie ma"))), 1), "b" to WpisWyc(null, 2), "c" to WpisWyc(Wycieczka("C", "2027-05-01", "2027-05-02", dni = listOf(dz("2027-05-01", s[2].id))), 1))
        assertEquals(listOf("2027-01-12" to s[1].id), PilnujSzlakow.wPlanie(w, s, d).map { it.first to it.second.id })
        val st = Stan(pr = s.map { if (it.id == s[1].id) it.copy(otwarty = false) else it.copy(otwarty = true) }); assertEquals(1, st.zamkniete(w["a"]!!.v!!, "2027-01-10").size); assertEquals(0, st.zamkniete(w["a"]!!.v!!, "2027-01-13").size)
    }
}
