package pl.katalogator.madera

val WYSPA = Wyspa(
    klucz = "madera", aplikacja = "Moja Madera", nazwa = "Madera", dopelniacz = "Madery", naWyspie = "na Maderze", tag = "madera-v", strefa = "Atlantic/Madeira",
    granice = listOf(32.38, 33.15, -17.32, -16.22), obszar = listOf(Punkt(32.62, -17.27), Punkt(32.88, -16.65)),
    bazy = linkedMapOf("Funchal" to Punkt(32.6500, -16.9086), "Caniço" to Punkt(32.6512, -16.8470), "Santa Cruz" to Punkt(32.6880, -16.7920), "Machico" to Punkt(32.7190, -16.7670),
        "Santana" to Punkt(32.8050, -16.8810), "São Vicente" to Punkt(32.8030, -17.0430), "Porto Moniz" to Punkt(32.8670, -17.1700), "Calheta" to Punkt(32.7200, -17.1800), "Ribeira Brava" to Punkt(32.6730, -17.0640)),
    ifcn = true, rodzaje = false, hity = listOf("PR 8", "PR 6", "PR 9", "PR 11", "PR 13", "PR 1"), panorama = listOf("PR 1.3", "PR 1", "PR 12"),
    barwy = Barwy(0xFF0D3324, 0xFF1F6B45, 0xFF3FA06C, 0xFFE08A00, 0xFF1F78B4),
    zrodlo = "Ślady i parkingi: © autorzy OpenStreetMap (ODbL)", przewodnik = "Couple Away",
)
