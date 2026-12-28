package pl.katalogator.madera

/**
 * Rozpoznaje przebyte szlaki. Zaliczenie daje tylko ślad GPS, który pokrywa większość trasy (albo Twoje oznaczenie).
 * Oś czasu Google często gubi marsz, więc zdjęcia i marsze są osobnym, słabszym sygnałem „prawdopodobnie”.
 */
object Dopasowanie {
    private const val KROK = 40.0
    private const val TOLERANCJA = 45.0          // m: błąd GPS w wąwozach i pod drzewami
    const val ZALICZONY = 0.70
    const val CZESCIOWO = 0.20

    fun wszystkie(szlaki: List<Szlak>, w: Wyprawy, zdjecia: List<Zdjecie>, reczne: Map<String, Boolean>): Map<String, Przejscie> {
        val (jazdy, slady) = w.aktywnosci.filter { it.punkty.size >= 2 }.partition { it.typ.contains("Ride", true) }.let { (a, b) -> siatki(a) to siatki(b) }
        val zdjeciaDnia = zdjecia.filter { it.data.length >= 10 }.groupBy { it.data.take(10) }.filterValues { it.size >= 4 }
        val marsze = w.wyprawy.flatMap { t -> t.dni.flatMap { d -> d.marsze.map { d.data to it } } }
        return szlaki.associate { s ->
            s.id to if (s.rodzaj == "rower") jeden(s, jazdy, emptyMap(), emptyList(), reczne[s.id])      // trasę rowerową zalicza tylko przejazd rowerem
            else if (s.warianty) s.slad.map { jeden(s.copy(slad = listOf(it)), slady, zdjeciaDnia, marsze, reczne[s.id]) }.maxBy { it.pokrycie + if (it.zaliczony) 1 else 0 }
            else jeden(s, slady, zdjeciaDnia, marsze, reczne[s.id])
        }
    }

    private fun siatki(l: List<Aktywnosc>) = l.map { it.data to Siatka(probkuj(it.punkty, KROK / 2), TOLERANCJA) }

    private fun jeden(
        s: Szlak, slady: List<Pair<String, Siatka>>, zdjecia: Map<String, List<Zdjecie>>,
        marsze: List<Pair<String, Marsz>>, reczne: Boolean?,
    ): Przejscie {
        val probki = s.punkty.flatMap { probkuj(it, KROK) }
        if (probki.isEmpty()) return Przejscie(if (reczne == true) Dowod.RECZNIE else Dowod.BRAK)
        val trafione = BooleanArray(probki.size); val daty = sortedSetOf<String>(reverseOrder())
        for ((data, siatka) in slady) {
            var n = 0
            for (i in probki.indices) if (siatka.blisko(probki[i])) { trafione[i] = true; n++ }
            if (n >= probki.size * 0.10 && n >= 5) daty += data
        }
        val pokrycie = if (daty.isEmpty()) 0.0 else trafione.count { it }.toDouble() / probki.size
        if (reczne == true) return Przejscie(if (pokrycie >= ZALICZONY) Dowod.SLAD else Dowod.RECZNIE, pokrycie, daty.toList())
        if (reczne == false) return Przejscie(Dowod.BRAK, pokrycie, daty.toList())
        if (pokrycie >= ZALICZONY) return Przejscie(Dowod.SLAD, pokrycie, daty.toList())

        // zdjęcia z jednego dnia rozłożone wzdłuż co najmniej 40% trasy (samo zdjęcie z parkingu nie wystarcza)
        val dniZdjec = zdjecia.filter { (_, l) ->
            val siatka = Siatka(l.map { Punkt(it.lat, it.lon) }, 70.0)
            val czesci = (0 until 10).count { c ->
                val a = probki.size * c / 10; val b = maxOf(a + 1, probki.size * (c + 1) / 10)
                (a until minOf(b, probki.size)).any { siatka.blisko(probki[it]) }
            }
            czesci >= 4 && probki.size >= 10
        }.keys.sortedDescending()
        if (dniZdjec.isNotEmpty()) return Przejscie(Dowod.ZDJECIA, pokrycie, dniZdjec)

        val linia = Siatka(probki, 200.0)
        val dniMarszu = marsze.filter { (_, m) ->
            m.km >= maxOf(1.0, s.km * 0.5) && m.km <= s.kmRazem * 1.6 && linia.blisko(Punkt(m.od[0], m.od[1])) && linia.blisko(Punkt(m.`do`[0], m.`do`[1]))
        }.map { it.first }.distinct().sortedDescending()
        if (pokrycie >= CZESCIOWO) return Przejscie(Dowod.CZESCIOWO, pokrycie, daty.toList())
        if (dniMarszu.isNotEmpty()) return Przejscie(Dowod.MARSZ, pokrycie, dniMarszu)
        return Przejscie(Dowod.BRAK, pokrycie, daty.toList())
    }

    /** Zdjęcia do [m] metrów od szlaku. */
    fun przySzlaku(s: Szlak, zdjecia: List<Zdjecie>, m: Double = 60.0): List<Zdjecie> {
        val pkt = s.punkty.flatten(); if (pkt.isEmpty()) return emptyList()
        val a = pkt.minOf { it.lat } - .001; val b = pkt.maxOf { it.lat } + .001; val c = pkt.minOf { it.lon } - .001; val d = pkt.maxOf { it.lon } + .001
        val kand = zdjecia.filter { it.lat in a..b && it.lon in c..d }
        if (kand.isEmpty()) return emptyList()
        val g = Siatka(s.punkty.flatMap { probkuj(it, 25.0) }, m)
        return kand.filter { g.blisko(Punkt(it.lat, it.lon)) }
    }
}
