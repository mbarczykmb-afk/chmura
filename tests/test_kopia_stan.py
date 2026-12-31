"""🛡 Karta bezpieczeństwa zdjęć."""
from katalogator import kopia

T = 1_800_000_000.0
D = 86400


def _i(**z):
    return {"biblioteka": "/b", "folder": "/k", "dostepny": True, "ostatnia": {"czas": T - D, "liczba_bledow": 0},
            "sprawdzanie": {"czas": T - 5 * D}, "problemy": 0, **z}


def test_poziomy():
    b = {"plikow": 1200, "brak": 0, "bajty": 0}
    assert kopia.ocena(_i(), b, T)["poziom"] == "ok"
    assert kopia.ocena(_i(folder="", ostatnia=None), None, T)["poziom"] == "blad"
    assert kopia.ocena(_i(ostatnia=None), None, T)["poziom"] == "blad"
    assert kopia.ocena(_i(ostatnia={"czas": T - 40 * D}), b, T)["poziom"] == "blad"
    assert kopia.ocena(_i(problemy=2), b, T)["poziom"] == "blad"
    assert kopia.ocena(_i(sprawdzanie=None), b, T)["poziom"] == "uwaga"
    w = kopia.ocena(_i(), {"plikow": 1200, "brak": 7, "bajty": 1}, T)
    assert w["poziom"] == "uwaga" and any("7 z 1 200" in p["tekst"] for p in w["punkty"])
    assert kopia.ocena(_i(biblioteka=""), None, T)["poziom"] == "uwaga"


def test_braki_porownuje_nazwy_i_rozmiary(tmp_path):
    z, k = tmp_path / "z", tmp_path / "k"
    for p, t in ((z / "a/1.jpg", "aa"), (z / "a/2.jpg", "bb"), (z / "3.jpg", "c"), (z / "Odłożone/x.jpg", "x"), (k / "a/1.jpg", "aa"), (k / "a/2.jpg", "b"), (k / "stare.jpg", "s")):
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(t)
    w = kopia.braki(str(z), str(k))
    assert (w["plikow"], w["brak"], w["bajty"]) == (3, 2, 3)


def test_podroze_od_razu_pokazuja_ostatni_stan(tmp_path, monkeypatch):
    """Zaraz po starcie ostatni znany wynik, a świeży liczy się w tle i zastępuje stary na dysku."""
    import time

    from katalogator import aplikacja, plik_json, zdjecia_wypraw
    zdjecia_wypraw._indeks.clear()
    s = aplikacja.Stan(tmp_path / "dane")
    nowe = {"a": {"n": 7}}
    monkeypatch.setattr(zdjecia_wypraw, "liczniki", lambda stan, ukryte=(): zdjecia_wypraw._indeks.update(sprawdzone=True) or dict(nowe))
    s._foto_plik(()).parent.mkdir(parents=True, exist_ok=True)
    plik_json.zapisz(s._foto_plik(()), {"a": {"n": 5}})
    w = s.podroze_liczniki()
    assert w["a"]["n"] == 5 and w["_dawne"] and w["_sprawdzam"]
    for _ in range(100):
        if plik_json.czytaj(s._foto_plik(()))["a"]["n"] == 7:
            break
        time.sleep(0.05)
    w = s.podroze_liczniki()
    assert w["a"]["n"] == 7 and "_dawne" not in w
    assert s._foto_plik(()) != s._foto_plik({"x"})      # telefon ma osobny wynik, bez ukrytych albumów
    zdjecia_wypraw._indeks.clear()
