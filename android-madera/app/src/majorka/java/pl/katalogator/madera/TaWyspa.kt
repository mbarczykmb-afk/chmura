package pl.katalogator.madera

val WYSPA = Wyspa(
    klucz = "majorka", aplikacja = "Moja Majorka", nazwa = "Majorka", dopelniacz = "Majorki", naWyspie = "na Majorce", tag = "majorka-v", strefa = "Europe/Madrid",
    granice = listOf(39.10, 40.00, 2.28, 3.52), obszar = listOf(Punkt(39.28, 2.34), Punkt(39.95, 3.46)),
    bazy = linkedMapOf("Hotel, Magaluf" to Punkt(39.5112, 2.5374), "Palma" to Punkt(39.5712, 2.6466), "Peguera" to Punkt(39.5380, 2.4500), "Valldemossa" to Punkt(39.7107, 2.6225),
        "Sóller" to Punkt(39.7663, 2.7153), "Pollença" to Punkt(39.8775, 3.0140), "Alcúdia" to Punkt(39.8530, 3.1210), "Cala Rajada" to Punkt(39.7100, 3.4580), "Santanyí" to Punkt(39.3540, 3.1290)),
    hotel = "Hotel, Magaluf", ifcn = false, rodzaje = true, hity = listOf("S 1", "S 2", "S 6", "S 9", "S 15", "T 1", "T 4", "T 7"), panorama = listOf("S 16", "S 13", "T 7"),
    barwy = Barwy(0xFF0B2E45, 0xFF0E6A8A, 0xFF2BA3B8, 0xFFE8743B, 0xFF7A4FB0),
    zrodlo = "Ślady, parkingi i przystanki: © autorzy OpenStreetMap (ODbL), Overture Maps",
    pierwszaWizyta = "To będzie Twoja pierwsza wizyta. Po powrocie z trasy oznacz szlak jako przebyty albo zsynchronizuj Katalogator, a zbierze się tu cała historia.", przewodnik = "Mój przewodnik",
)
