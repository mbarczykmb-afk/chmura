package pl.katalogator.madera

import kotlinx.serialization.Serializable
import kotlin.math.abs
import kotlin.math.floor
import kotlin.math.roundToInt

/**
 * Taksy IFCN 2026 dla osób spoza Madery, bez pośrednika: Portaria n.º 801/2025 zmieniona Portarią n.º 48/2026 i FAQ IFCN.
 * Zero dla osób do 12 lat i mieszkańców Madery (też muszą mieć rezerwację). Płatne są tylko szlaki zarządzane przez IFCN.
 */
object Cennik {
    const val ROK = 2026
    const val STAN = "2026-12-27"
    const val REZERWACJA = "https://simplifica.madeira.gov.pt/services/78-82-259"
    const val JEDEN = 4.5; const val PR1 = 10.5; const val DZIEN = 9.0; const val TRZY_DNI = 22.5; const val TYDZIEN = 52.5
    private val W_CENIE_PR1 = setOf("PR 1", "PR 1.1", "PR 1.2", "PR 1.3")

    fun cena(s: Szlak): Double = when { !WYSPA.ifcn -> 0.0; !s.platny -> 0.0; s.ref == "PR 1" -> PR1; else -> JEDEN }

    /** Koszt dnia na osobę: bilet PR 1 obejmuje PR 1.1–1.3, a dwa lub więcej innych szlaków to taksa dzienna. */
    fun dzien(szlaki: List<Szlak>): Double {
        val p = szlaki.filter { it.platny }.distinctBy { it.ref }
        val zPr1 = p.any { it.ref == "PR 1" }; val reszta = p.filter { !zPr1 || it.ref !in W_CENIE_PR1 }
        return (if (zPr1) PR1 else 0.0) + minOf(reszta.size * JEDEN, DZIEN)
    }
}

/** Kod Plus (Open Location Code) — „adres” miejsca bez ulicy i numeru, rozumiany przez Mapy Google. */
fun kodPlus(p: Punkt): String {
    val z = "23456789CFGHJMPQRVWX"
    var a = floor((p.lat + 90) * 8000 + 1e-6).toLong(); var o = floor((p.lon + 180) * 8000 + 1e-6).toLong(); val w = StringBuilder()
    repeat(5) { w.insert(0, "${z[(a % 20).toInt()]}${z[(o % 20).toInt()]}"); a /= 20; o /= 20 }
    return w.insert(8, '+').toString()
}

@Serializable data class Preferencje(
    val data: String = "", val baza: String = "", val wyjazd: Int = 8 * 60, val godzin: Int = 8, val trudnosc: Int = 2,
    val tylkoNowe: Boolean = true, val bezplatne: Boolean = false, val przystanki: Boolean = true, val osob: Int = 2, val rodzaj: String = "", val zyczenia: String = "",
)
@Serializable data class Etap(
    val rodzaj: String, val id: String, val nazwa: String, val lat: Double, val lon: Double, val dojazdMin: Int = 0, val dojazdKm: Int = 0,
    val przyjazd: Int = 0, val trwa: Int = 0, val uwaga: String = "", val powrotNaStart: Int = 0,
) { val szlak get() = rodzaj == "szlak"; val punkt get() = Punkt(lat, lon) }
@Serializable data class PlanDnia(
    val tytul: String, val opis: String = "", val etapy: List<Etap>, val powrotDojazd: Int = 0, val powrot: Int = 0, val kosztOsoba: Double = 0.0,
    val prefs: Preferencje, val skad: Baza? = null, val dokad: Baza? = null, val rady: List<String> = emptyList(), val ostrzezenia: List<String> = emptyList(), val zrodlo: String = "", val pogoda: String = "",
)

/** Skąd albo dokąd jedziemy: hotel, lotnisko, miejscowość. */
@Serializable data class Baza(val nazwa: String, val lat: Double, val lon: Double) { val punkt get() = Punkt(lat, lon) }

data class Przystanek(val rodzaj: String, val id: String, val uwaga: String = "", val trwa: Int = 0)

/** Dzień wycieczki: własny początek i koniec, własne miejsca oraz to, co jest już w innych dniach. */
data class Trasa(val skad: Baza, val dokad: Baza, val wlasne: List<MiejsceWyc> = emptyList(), val pomin: Set<String> = emptySet())

/** Układa dzień: dobiera szlaki do czasu, kondycji i pogody, a godziny, dojazdy i koszty zawsze liczy sam (także dla planu od AI). */
class Planer(private val st: Stan, private val pogoda: Map<String, Prognoza> = emptyMap()) {
    companion object {
        val BAZY get() = WYSPA.bazy
        /** Szacunek jazdy samochodem: drogi są kręte, więc dłuższe od linii prostej, a średnia prędkość niewielka. */
        fun jazda(a: Punkt, b: Punkt): Pair<Int, Int> {
            val prosta = odleglosc(a, b) / 1000; if (prosta < .25) return 0 to 0
            val km = prosta * 1.5; return ((km / 42 * 60 + 4) / 5).roundToInt().coerceAtLeast(1) * 5 to km.roundToInt().coerceAtLeast(1)
        }
        fun godzina(m: Int) = "%d:%02d".format(m / 60 % 24, m % 60)
        private val CZAS_MIEJSCA = mapOf("historia" to 60, "przyroda" to 45, "ciekawostki" to 40, "widoki" to 25, "miasteczka" to 60, "miradouro" to 25, "kawiarnie" to 40, "restauracje" to 70, "plaze" to 90, "wodospady" to 30, "atrakcje" to 60)
        private const val PRZERWA = 15       // parkowanie, buty, zdjęcia
    }

    fun start(s: Szlak): Punkt? = s.parkingi.firstOrNull()?.punkt ?: s.punkty.firstOrNull()?.firstOrNull()
    private fun koniec(s: Szlak) = s.punkty.lastOrNull()?.lastOrNull()
    fun wJednaStrone(s: Szlak): Boolean { val a = s.punkty.firstOrNull()?.firstOrNull() ?: return false; return !s.tamIzPowrotem && !s.petla && koniec(s)?.let { odleglosc(a, it) > 500 } == true }
    /** Czas na szlaku razem z dotarciem z końca do samochodu (taksówka), gdy szlak prowadzi w jedną stronę. */
    private fun powrotNaStart(s: Szlak) = if (wJednaStrone(s)) jazda(koniec(s)!!, start(s)!!).first + 20 else 0
    fun prognoza(s: Szlak) = pogoda[s.id]

    fun kandydaci(p: Preferencje, pomin: Set<String> = emptySet()): List<Szlak> = st.pr.filter { s ->
        s.id !in pomin && s.otwarty && !s.portoSanto && s.trudnosc in 1..p.trudnosc && s.czasMin > 0 && start(s) != null && s.dojscie.isEmpty() && (p.rodzaj.isEmpty() || s.rodzaj == p.rodzaj) &&
            (!p.tylkoNowe || st.przejscia[s.id]?.zaliczony != true) && (!p.bezplatne || (Cennik.cena(s) == 0.0 && s.oplata.isEmpty())) && s.czasMin + 60 <= p.godzin * 60
    }

    fun rozpisz(tytul: String, przystanki: List<Przystanek>, p: Preferencje, opis: String = "", rady: List<String> = emptyList(), zrodlo: String = "bez AI", trasa: Trasa? = null): PlanDnia? {
        val dom = trasa?.dokad?.punkt ?: BAZY[p.baza] ?: BAZY.values.first(); var tu = trasa?.skad?.punkt ?: dom; var t = p.wyjazd
        val etapy = przystanki.distinctBy { it.rodzaj + it.id }.mapNotNull { x ->
            val nazwa: String; val gdzie: Punkt; var trwa: Int; var naStart = 0; val moje = if (x.rodzaj == "wlasne") trasa?.wlasne?.find { it.id == x.id } ?: return@mapNotNull null else null
            if (x.rodzaj == "szlak") { val s = st.szlak(x.id) ?: return@mapNotNull null; nazwa = s.nazwa; gdzie = start(s) ?: return@mapNotNull null; naStart = powrotNaStart(s); trwa = s.czasMin + PRZERWA }
            else if (moje != null) { nazwa = moje.nazwa; gdzie = moje.punkt; trwa = 45 }
            else { val c = st.ciekawe.find { it.id == x.id }; val m = st.przewodnik.miejsca.find { "${it.id}" == x.id }; nazwa = c?.nazwa ?: m?.nazwa ?: return@mapNotNull null; gdzie = c?.punkt ?: m?.punkt ?: return@mapNotNull null; trwa = CZAS_MIEJSCA[c?.kategoria ?: m?.kategoria] ?: 45 }
            if (x.trwa > 0) trwa = x.trwa
            val (min, km) = jazda(tu, gdzie); t += min; val e = Etap(x.rodzaj, x.id, nazwa, gdzie.lat, gdzie.lon, min, km, t, trwa, x.uwaga, naStart)
            t += trwa + naStart; tu = gdzie; e
        }
        if (etapy.isEmpty() || trasa == null && etapy.none { it.szlak }) return null
        val szl = etapy.filter { it.szlak }.mapNotNull { st.szlak(it.id) }; val wr = jazda(tu, dom).first; t += wr
        val najgorsza = szl.mapNotNull { prognoza(it) }.maxByOrNull { it.ryzyko }
        val ostrz = buildList {
            for (s in szl) if (!s.otwarty) add("${s.ref} ${s.nazwa} jest teraz zamknięty.") else if (s.uwaga.isNotEmpty()) add("${s.ref}: IFCN podaje uwagi – przeczytaj je w opisie szlaku.") else if (s.oplata.isNotEmpty()) add("${s.nazwa}: ${s.oplata}")
            if (t - p.wyjazd > p.godzin * 60 + 20) add("Plan trwa ${(t - p.wyjazd) / 60} h ${(t - p.wyjazd) % 60} min, czyli dłużej niż wybrane ${p.godzin} h.")
            if (trasa != null && t >= 23 * 60) add("Dzień kończy się dopiero o ${godzina(t)}. Usuń coś albo wyjedź wcześniej.")
            if (szl.size > 1 && szl.any { it.rodzaj == "trail" }) add("Bieg i druga trasa jednego dnia to duży wysiłek: razem ${pl.katalogator.madera.ui.km((szl.sumOf { it.kmRazem } * 10).roundToInt() / 10.0)}.")
            val zach = najgorsza?.zachod ?: 0; val ost = etapy.lastOrNull { it.szlak }
            if (zach > 0 && ost != null && ost.przyjazd + ost.trwa > zach - 30) add("Ostatni szlak kończy się blisko zachodu słońca (${godzina(zach)}) – zabierz czołówkę albo wyjedź wcześniej.")
            if (najgorsza != null && najgorsza.ryzyko >= 6) add("Prognoza jest niekorzystna: ${najgorsza.opis()}. Sprawdź ją jeszcze raz rano.")
            for (s in szl) if (wJednaStrone(s)) add("${s.ref} prowadzi w jedną stronę: na powrót do samochodu potrzebna jest taksówka albo drugie auto. Czas powrotu jest doliczony szacunkowo, a koszt taksówki nie jest wliczony.")
        }
        return PlanDnia(tytul, opis, etapy, wr, t, Cennik.dzien(szl), p, trasa?.skad, trasa?.dokad, rady, ostrz, zrodlo, najgorsza?.opis().orEmpty())
    }

    /** Jeden dzień wycieczki: przystanki wybrane przez użytkownika, godziny liczy aplikacja. */
    fun dzien(w: Wycieczka, d: DzienWyc): PlanDnia? {
        val a = w.miejsce(d.skad)?.baza ?: return null; val b = w.miejsce(d.dokad)?.baza ?: return null
        val nazwy = d.przystanki.filter { it.rodzaj == "szlak" }.mapNotNull { st.szlak(it.id)?.nazwa }
        val pl = rozpisz("", d.przystanki.map { Przystanek(it.rodzaj, it.id, it.uwaga, it.trwa) }, Preferencje(data = d.data, baza = a.nazwa, wyjazd = d.wyjazd, godzin = 24, osob = w.osob), zrodlo = "Twój plan", trasa = Trasa(a, b, w.miejsca)) ?: return null
        val n = nazwy.ifEmpty { pl.etapy.map { it.nazwa } }.take(3)
        return pl.copy(tytul = if (n.size == 1) n[0] else lista(n.map(::krotko)), prefs = pl.prefs.copy(godzin = ((pl.powrot - d.wyjazd + 59) / 60).coerceAtLeast(1)))
    }
    private fun lista(n: List<String>) = if (n.size < 2) n.joinToString() else n.dropLast(1).joinToString(", ") + " i " + n.last()
    private fun krotko(n: String) = n.replace(Regex("^(Vereda|Levada|Caminho)( Real)? (do|da|dos|das|de) "), "")

    private fun wartosc(s: Szlak): Double = 12 + s.czasMin / 60.0 * 3 + (if (st.przejscia[s.id]?.zaliczony == true) -6 else 0) - (prognoza(s)?.ryzyko ?: 0) * 2.2 -
        (if (wJednaStrone(s)) 6 else 0) - (if (s.uwaga.isNotEmpty()) 2 else 0) + (if (s.ref in WYSPA.hity) 4 else 0)

    /** Do [ile] różnych propozycji bez internetu i bez AI. */
    fun zaproponuj(p: Preferencje, ile: Int = 3, trasa: Trasa? = null): List<PlanDnia> {
        val k = kandydaci(p, trasa?.pomin.orEmpty()).sortedByDescending { wartosc(it) }.take(24); val zestawy = ArrayList<List<Szlak>>()
        k.forEach { zestawy += listOf(it) }
        // bieg trailowy to cały wysiłek dnia: nie łączymy go z drugą trasą
        val piesze = k.filter { it.rodzaj != "trail" }
        for (a in piesze) for (b in piesze) if (a.id != b.id && a.meta != b.meta) { zestawy += listOf(a, b)
            if (a.czasMin + b.czasMin <= 240) for (c in piesze) if (c.id != a.id && c.id != b.id && c.czasMin <= 90 && c.meta != a.meta && c.meta != b.meta) zestawy += listOf(a, b, c) }
        val zapas = if (p.przystanki) 110 else 45   // czas na widok, posiłek albo ciekawe miejsce
        val oceny = zestawy.mapNotNull { z ->
            val pl = rozpisz("", z.map { Przystanek("szlak", it.id) }, p, trasa = trasa) ?: return@mapNotNull null
            val dl = pl.powrot - p.wyjazd; val zostaje = p.godzin * 60 - dl; if (zostaje < 0) return@mapNotNull null
            val jazda = pl.etapy.sumOf { it.dojazdMin } + pl.powrotDojazd
            Triple(z, pl, z.sumOf { wartosc(it) } - jazda / 7.0 - abs(zostaje - zapas) / 14.0)
        }.sortedByDescending { it.third }
        val uzyte = HashSet<String>(); val wynik = ArrayList<PlanDnia>()
        for ((z, _, _) in oceny) {
            if (z.any { it.id in uzyte }) continue
            uzyte += z.map { it.id }
            val lista = z.map { Przystanek("szlak", it.id) }.toMutableList()
            if (p.przystanki) dodajPrzystanki(z, lista, p, trasa)
            val tyt = if (z.size == 1) z[0].nazwa else lista(z.map { krotko(it.nazwa) })
            rozpisz(tyt, lista, p, opis(z), trasa = trasa)?.let { wynik += it }
            if (wynik.size == ile) break
        }
        return wynik
    }

    private fun opis(z: List<Szlak>) = buildString {
        append("${pl.katalogator.madera.ui.km((z.sumOf { it.kmRazem } * 10).roundToInt() / 10.0)} ${if (z.any { it.rodzaj == "trail" }) "biegu" else "pieszo"}, ")
        append(if (z.maxOf { it.trudnosc } == 1) "łatwo" else if (z.maxOf { it.trudnosc } == 2) "umiarkowanie trudno" else "wymagająco")
        if (z.size > 1 && z.zipWithNext().all { (a, b) -> jazda(start(a)!!, start(b)!!).first <= 15 }) append(". Szlaki leżą blisko siebie, więc mało czasu spędzisz w samochodzie")
        append(".")
    }

    /** Po drodze: punkt widokowy przy szlaku i kawiarnia albo restauracja na koniec — z Twojego przewodnika, o ile starcza czasu. */
    private fun dodajPrzystanki(z: List<Szlak>, l: MutableList<Przystanek>, p: Preferencje, trasa: Trasa?) {
        val pomin = trasa?.pomin.orEmpty()
        for ((kat, naKoniec) in listOf(setOf("restauracje", "kawiarnie") to true, setOf("miradouro") to false)) {
            val przy = start(if (naKoniec) z.last() else z.first()) ?: continue
            val m = st.przewodnik.miejsca.filter { it.kategoria in kat && it.punkt != null && "${it.id}" !in pomin }.minByOrNull { odleglosc(it.punkt!!, przy) - if (it.glowne) 1500 else 0 } ?: continue
            if (odleglosc(m.punkt!!, przy) > 9000) continue
            val nowe = l.toMutableList().apply { val x = Przystanek("miejsce", "${m.id}"); if (naKoniec) add(x) else add(1, x) }
            val pl = rozpisz("", nowe, p, trasa = trasa) ?: continue
            if (pl.powrot - p.wyjazd <= p.godzin * 60) { l.clear(); l += nowe }
        }
        // jedno ciekawe miejsce po drodze powrotnej
        val dom = trasa?.dokad?.punkt ?: BAZY[p.baza] ?: BAZY.values.first(); val kon = start(z.last()) ?: return
        st.ciekawe.filter { it.kategoria != "plaze" && it.id !in pomin && odleglosc(it.punkt, kon) > 300 }.minByOrNull { odleglosc(it.punkt, kon) + odleglosc(it.punkt, dom) * .35 }?.takeIf { odleglosc(it.punkt, kon) < 12_000 }?.let { c ->
            val nowe = l + Przystanek("miejsce", c.id); val pl = rozpisz("", nowe, p, trasa = trasa) ?: return@let
            if (pl.powrot - p.wyjazd <= p.godzin * 60) { l.clear(); l += nowe }
        }
    }

    /** Miejsca z przewodnika w pobliżu szlaków-kandydatów — tylko nazwy idą do AI, nigdy opisy. */
    fun ciekaweDlaAI(k: List<Szlak>): List<Ciekawe> { val s = k.mapNotNull { start(it) }; return st.ciekawe.map { c -> c to (s.minOfOrNull { odleglosc(it, c.punkt) } ?: 1e9) }.filter { it.second < 12_000 }.sortedBy { it.second }.take(30).map { it.first } }

    fun miejscaDlaAI(k: List<Szlak>, ile: Int = 45): List<Miejsce> {
        val s = k.mapNotNull { start(it) }
        return st.przewodnik.miejsca.filter { it.punkt != null && it.kategoria in CZAS_MIEJSCA }.map { m -> m to (s.minOfOrNull { odleglosc(it, m.punkt!!) } ?: 1e9) }
            .filter { it.second < 8000 }.sortedBy { it.second - if (it.first.glowne) 2000 else 0 }.groupBy { it.first.kategoria }.values.flatMap { it.take(ile / 5) }.map { it.first }.take(ile)
    }
}
