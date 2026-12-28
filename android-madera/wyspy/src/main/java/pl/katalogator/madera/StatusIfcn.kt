package pl.katalogator.madera

import kotlinx.serialization.Serializable

@Serializable data class StatusSzlaku(val otwarty: Boolean, val uwaga: String = "")
@Serializable data class Statusy(val pobrano: String, val szlaki: Map<String, StatusSzlaku>)

/** Tabele z oficjalnej strony IFCN (pierwsza: Madera, druga: Porto Santo). */
object StatusIfcn {
    const val ADRES = "https://ifcn.madeira.gov.pt/pt/atividades-de-natureza/percursos-pedestres-recomendados/percursos-pedestres-recomendados.html"
    private val WIERSZ = Regex("(?s)<tr.*?</tr>"); private val KOMORKA = Regex("(?s)<t[dh].*?</t[dh]>"); private val ZNACZNIK = Regex("(?s)<[^>]+>")
    private val STAN = Regex("^(ABERTO/OPEN|ENCERRADO/CLOSED|ABERTO|ENCERRADO)\\s*", RegexOption.IGNORE_CASE)

    private fun tekst(h: String) = h.replace(ZNACZNIK, " ").replace("&nbsp;", " ").replace("&amp;", "&").replace("&ndash;", "–")
        .replace(Regex("&#(\\d+);")) { it.groupValues[1].toInt().toChar().toString() }.replace(Regex("[\\s\\u00a0]+"), " ").trim()

    fun odczytaj(html: String): Map<String, StatusSzlaku> {
        val w = LinkedHashMap<String, StatusSzlaku>(); var tabela = 0
        for (tr in WIERSZ.findAll(html)) {
            val k = KOMORKA.findAll(tr.value).map { tekst(it.value) }.toList()
            if (k.any { "NOME DO PERCURSO" in it }) { tabela++; continue }
            if (tabela == 0 || k.size < 6 || !k[1].matches(Regex("\\d+(\\.\\d+)?"))) continue
            // nieznany stan (inny niż otwarty / zamknięty) pomijamy — lepiej zostawić poprzedni niż zgadywać
            if (!STAN.containsMatchIn(k[5])) continue
            w[(if (tabela > 1) "PS PR " else "PR ") + k[1]] =
                StatusSzlaku(k[5].uppercase().startsWith("ABERTO"), k[5].replace(STAN, "").removeSuffix("MAPA").trim())
        }
        return w
    }
}
