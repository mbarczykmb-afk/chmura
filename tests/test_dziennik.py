"""📖 Dziennik wyprawy: tekst z danych, poprawki zostają, trafia do filmu i wyprawy bez internetu."""
from test_wspomnienia import stan  # noqa: F401 — ta sama mała wyprawa

from katalogator import dziennik, wspomnienia


def test_uklada_i_zapisuje(stan):  # noqa: F811
    d = dziennik.pobierz(stan, "a")
    assert not d["zapisany"] and d["wstep"].startswith("3 dni, 15 km pieszo") and "15 km pieszo" in d["wstep"] and "Anna i Jan" in d["wstep"]
    assert [x["data"] for x in d["dni"]] == ["2025-06-01", "2025-06-02", "2025-06-03"]
    assert "Anna" not in d["dni"][0]["tekst"] and "Na zdjęciach jest Anna." in d["dni"][1]["tekst"]
    assert "Obcy" not in str(d)
    assert "blad" in dziennik.zapisz(stan.katalog, {"data": "x"})
    assert dziennik.zapisz(stan.katalog, {"data": "2025-06-01", "wstep": "Mój <wstęp>.", "dni": {"2025-06-02": "Padało. Cały dzień.", "2025-06-03": " "}}) == {"ok": True}
    d = dziennik.pobierz(stan, "a")
    assert d["zapisany"] and d["wstep"] == "Mój <wstęp>." and d["dni"][1]["tekst"] == "Padało. Cały dzień." and d["dni"][2]["tekst"] == ""
    assert "15 km" in dziennik.pobierz(stan, "a", nowy=True)["wstep"]
    s = wspomnienia.strona(stan, "a", 6)
    assert "Mój &lt;wstęp&gt;." in s and "Padało. Cały dzień." in s
    assert wspomnienia._zdanie("Padało. Cały dzień.") == "Padało." and len(wspomnienia._zdanie("słowo " * 40)) <= 91
    dziennik.zapisz(stan.katalog, {"data": "2025-06-01", "wstep": "", "dni": {}})
    assert not dziennik.pobierz(stan, "a")["zapisany"] and "error" in dziennik.pobierz(stan, "nie-ma")


def test_dzien_ze_szlakiem_i_lotem():
    d = {"walkDistanceKm": 14, "events": [{"type": "activity", "activityType": "FLYING", "distanceMeters": 2_400_000}, {"type": "place", "name": "Dom"}, {"type": "place", "name": "Latarnia"}],
         "mountainTracks": [{"name": "Grań", "distanceKm": 12.34, "elevationGainM": 812, "durationMin": 245}]}
    t = dziennik.dzien_tekst(d, [], [], True, False, set())
    assert t == "Podróż zaczyna się w powietrzu, 2400 km. Główny punkt dnia: Grań, 12,3 km, 812 m podejścia i 4 h 5 min. Odwiedzone miejsce: Latarnia."
    assert dziennik.dzien_tekst({}, [], [], False, False, set()) == ""
    z = [("2025-06-01T05:42:00", "a", None, None), ("2025-06-01T12:00:00", "b", None, None)]
    assert dziennik.dzien_tekst({}, z, ["Ola"], False, False, set()) == "Na zdjęciach jest Ola. Pierwsze zdjęcie jest już z 5:42."
    assert dziennik.dzien_tekst({}, z[1:] * 2, [], False, False, set()) == ""
