"""🌴 Zakładki Moja Madera / Moja Majorka: te same dane co w aplikacjach, rozpoznawanie szlaków, wspólne oznaczenia; 📤 wysyłanie."""
import http.client
import io
import json
import os
import threading
import time
from pathlib import Path

import pytest
from PIL import Image

from katalogator import aplikacja, galeria, madera, pilot, wyspa
from test_madera import stan  # noqa: F401 — biblioteka z jednym zdjęciem z Madery

APKA = Path(__file__).parents[1] / "android-madera" / "wyspy" / "src" / "main" / "assets"


@pytest.mark.parametrize("w", madera.OBSZARY)
def test_te_same_dane_co_w_aplikacji_na_telefonie(w):
    for n in ("szlaki", "miejsca", "linki"):
        assert (wyspa.DANE / f"{w}-{n}.json").read_text(encoding="utf-8") == (APKA / w / f"{n}.json").read_text(encoding="utf-8"), \
            f"Zmiana w {n}.json musi trafić i do aplikacji {w}, i do katalogator/dane/wyspy"
    d = wyspa.szlaki(w)
    assert len(d["pr"]) > 40 and all(madera.na_wyspie(*p, w) for s in d["pr"] for o in s["punkty"] for p in o)


OCZEKIWANE, POWROT = [(50, 33, 590, 165, 0), (55, 36, 810, 30, 0), (20, 11, 860, 40, 0)], 905


def _przejscia(slad, typ="Hike", zdjecia=(), reczne=None):
    pr = wyspa.szlaki("madera")["pr"]
    return wyspa.przejscia(pr, {"wyprawy": [], "aktywnosci": [{"data": "2025-12-15", "typ": typ, "slad": slad}] if slad else []}, list(zdjecia), reczne or {})


def test_rozpoznawanie_przebytych_szlakow():
    s = next(s for s in wyspa.szlaki("madera")["pr"] if s["ref"] == "PR 8")
    pkt = [p for o in s["punkty"] for p in o]
    assert _przejscia(pkt)[s["id"]]["dowod"] == "slad" and _przejscia(pkt)[s["id"]]["daty"] == ["2025-12-15"]
    assert _przejscia(pkt, "Ride")[s["id"]]["dowod"] == "brak"                                   # rowerem / autem się nie liczy
    p = [q for o in s["probki"] for q in o]
    assert _przejscia(p[:len(p) // 3])[s["id"]]["dowod"] == "czesciowo"
    zdj = [[i, *p[i * (len(p) - 1) // 9], 0, "2025-12-16T10:00"] for i in range(10)]
    assert _przejscia([], zdjecia=zdj)[s["id"]]["dowod"] == "zdjecia"
    assert _przejscia([], zdjecia=[[1, *p[0], 0, "2025-12-16T10:00"]] * 20)[s["id"]]["dowod"] == "brak"   # same zdjęcia z parkingu
    assert _przejscia([], reczne={s["id"]: True})[s["id"]]["dowod"] == "recznie"
    assert _przejscia(pkt, reczne={s["id"]: False})[s["id"]]["dowod"] == "brak"


def test_wspolne_oznaczenia_nowsze_wygrywa(tmp_path):
    def ozn(**o):
        return {"oznaczenia": {k: {"v": v, "t": t} for k, (v, t) in o.items()}}
    assert wyspa.scal(tmp_path, "madera", ozn(a=(True, 10), b=(False, 10)))["oznaczenia"]["a"] == {"v": True, "t": 10}
    d = wyspa.scal(tmp_path, "madera", ozn(a=(None, 20), b=(True, 5)))["oznaczenia"]
    assert d == {"a": {"v": None, "t": 20}, "b": {"v": False, "t": 10}}
    assert wyspa.scal(tmp_path, "madera", {"oznaczenia": {"c": {"t": 3}}})["oznaczenia"]["c"] == {"v": None, "t": 3}   # telefon pomija puste „v”
    d = wyspa.scal(tmp_path, "madera", {"oznaczenia": {"../x": {"v": True, "t": 99}, "d": {"v": "tak", "t": 9}, "e": 1, "f": {"v": True, "t": 10 ** 15}}})
    assert set(d["oznaczenia"]) == {"a", "b", "c", "f"} and d["oznaczenia"]["f"]["t"] < (time.time() + 120) * 1000    # zegar z przyszłości
    assert wyspa.wspolny(tmp_path, "majorka") == {"oznaczenia": {}, "plany": {"t": 0, "lista": []}, "wycieczki": {}}
    wyspa.scal(tmp_path, "majorka", {"plany": {"t": 7, "lista": [{"tytul": "x"}]}})
    assert wyspa.scal(tmp_path, "majorka", {"plany": {"t": 6, "lista": []}})["plany"]["lista"] == [{"tytul": "x"}]


@pytest.fixture
def bez_sieci(monkeypatch):
    monkeypatch.setattr(wyspa.wycieczki, "prognozy", lambda *a: {})


def test_wycieczka_na_kilka_dni(stan, bez_sieci):  # noqa: F811
    hotel = {"id": "h", "typ": "hotel", "nazwa": "Hotel testowy", "lat": 32.65, "lon": -16.9086}
    v = {"nazwa": "Madera zimą", "od": "2027-01-10", "do": "2027-01-14", "miejsca": [hotel, {"id": "zle", "lat": "x"}, {"id": "m1", "nazwa": "Punkt", "lat": 32.7, "lon": -16.95}]}
    w = wyspa.zapisz_wycieczke(stan, "madera", "w1", v)["wycieczki"]["w1"]
    assert [m["typ"] for m in w["miejsca"]] == ["lotnisko", "hotel", "inne"] and len(w["dni"]) == 5
    assert [(d["skad"], d["dokad"]) for d in w["dni"]] == [("lotnisko", "h"), ("h", "h"), ("h", "h"), ("h", "h"), ("h", "lotnisko")] and w["dni"][0]["plan"] is None
    w["dni"][1]["przystanki"] = [{"rodzaj": "szlak", "id": "pr-8"}, {"rodzaj": "wlasne", "id": "m1", "trwa": 30}, {"rodzaj": "miejsce", "id": "mad-3"}, {"rodzaj": "miejsce", "id": "nie-ma"}]
    o = wyspa.zapisz_wycieczke(stan, "madera", "w1", w, {"godzin": 8, "trudnosc": 3})
    w = o["wycieczki"]["w1"]
    p = w["dni"][1]["plan"]
    assert o["ulozono"] == 2 and [e["id"] for e in p["etapy"]] == ["pr-8", "m1", "mad-3"] and p["etapy"][1]["trwa"] == 30 and p["kosztOsoba"] == 4.5
    # te same liczby sprawdza PlanTest.kt w aplikacji
    assert [(e["dojazdMin"], e["dojazdKm"], e["przyjazd"], e["trwa"], e["powrotNaStart"]) for e in p["etapy"]] == [tuple(x) for x in OCZEKIWANE] and p["powrot"] == POWROT
    szl = [e["id"] for d in w["dni"][1:4] for e in d["plan"]["etapy"] if e["rodzaj"] == "szlak"]
    assert len(szl) == len(set(szl)) >= 3 and all(d["plan"]["powrot"] <= d["wyjazd"] + 480 for d in w["dni"][2:4])     # bez powtórek i w wybranym czasie
    assert not w["dni"][0]["przystanki"] and not w["dni"][4]["przystanki"]                                          # przylot i odlot zostają wolne
    # krótsza wycieczka zachowuje dni, a usunięta znika tu i na telefonie
    w = wyspa.zapisz_wycieczke(stan, "madera", "w1", {**w, "do": "2027-01-12"})["wycieczki"]["w1"]
    assert len(w["dni"]) == 3 and w["dni"][1]["przystanki"][0]["id"] == "pr-8"
    t = wyspa.wspolny(stan.katalog, "madera")["wycieczki"]["w1"]["t"]
    assert wyspa.scal(stan.katalog, "madera", {"wycieczki": {"w1": {"v": None, "t": t - 1}, "../x": {"v": {}, "t": 5}}})["wycieczki"].keys() == {"w1"}
    assert wyspa.zapisz_wycieczke(stan, "madera", "w1", None)["wycieczki"] == {} and wyspa.wspolny(stan.katalog, "madera")["wycieczki"]["w1"]["v"] is None
    for zle in ({"od": "2027-01-10", "do": "2027-01-01"}, {"od": "", "do": ""}, {"od": "2027-01-01", "do": "2027-06-01"}):
        with pytest.raises(ValueError):
            wyspa.wycieczki.uporzadkuj("madera", zle)


def test_wycieczka_z_telefonu_ma_wszystkie_pola(stan, bez_sieci):  # noqa: F811
    """Aplikacja 1.0.0 pomija w JSON pola z wartością domyślną (puste przystanki, „inne”, wyjazd 9:00) — strona ich potrzebuje."""
    dz = {"data": "2027-01-11", "skad": "lotnisko", "dokad": "lotnisko", "przystanki": [{"rodzaj": "szlak", "id": "pr-8"}],
          "plan": {"tytul": "x", "etapy": [{"rodzaj": "szlak", "id": "pr-8", "nazwa": "PR", "lat": 32.7, "lon": -16.7}], "prefs": {}}}
    v = {"nazwa": "Z telefonu", "od": "2027-01-10", "do": "2027-01-12", "miejsca": [{"id": "lotnisko", "typ": "lotnisko", "nazwa": "L", "lat": 32.69, "lon": -16.77}, {"id": "a", "nazwa": "A", "lat": 32.7, "lon": -16.9}],
         "dni": [{"data": "2027-01-10"}, dz]}
    wyspa.scal(stan.katalog, "madera", {"wycieczki": {"w": {"v": v, "t": 5}, "zepsuta": {"v": {"od": "x"}, "t": 5}}})
    w = wyspa.dane(stan, "madera")["wycieczki"]
    assert list(w) == ["w"] and w["w"]["osob"] == 2 and [m["typ"] for m in w["w"]["miejsca"]] == ["lotnisko", "inne"]
    assert [(d["wyjazd"], len(d["przystanki"])) for d in w["w"]["dni"]] == [(540, 0), (540, 1), (540, 0)] and w["w"]["dni"][0]["plan"] is None
    p = w["w"]["dni"][1]["plan"]
    assert p["ostrzezenia"] == [] and p["kosztOsoba"] == 0 and p["etapy"][0]["dojazdMin"] == 0 and p["skad"]["nazwa"] == "L"


def test_brakujace_wyprawy_z_przegladarki(stan):  # noqa: F811
    w = stan.podroze_akcja({"akcja": "brakujace"})
    assert w["brakujace"] == [] and "blad" in stan.podroze_akcja({"akcja": "dodaj-wyprawy", "id": ["x"]})
    assert "blad" in stan.podroze_akcja({"akcja": "brakujace", "plik": "nie-ma.json"})


def test_ulozone_dni_majorki(stan, bez_sieci):  # noqa: F811
    v = {"od": "2027-03-01", "do": "2027-03-08", "miejsca": [{"id": "h", "typ": "hotel", "nazwa": "Hotel", "lat": 39.5112, "lon": 2.5374}]}
    o = wyspa.zapisz_wycieczke(stan, "majorka", "w", v, {"godzin": 9, "trudnosc": 3})
    assert o["ulozono"] == 6 and all(d["plan"]["kosztOsoba"] == 0 for d in o["wycieczki"]["w"]["dni"][1:7]) and o["wycieczki"]["w"]["miejsca"][0]["nazwa"] == "Lotnisko Palma (PMI)"


def test_polozenie_z_map_google(monkeypatch):
    w = wyspa.wycieczki
    for t, p in (("32.65, -16.91", (32.65, -16.91)), ("https://www.google.com/maps/place/Hotel+Przyk%C5%82ad/@32.64,-16.92,17z/data=!3m1!4b1!4m6!3d32.6431!4d-16.9222", (32.6431, -16.9222)),
                 ("https://maps.google.com/?q=39.5,2.5", (39.5, 2.5)), ("https://www.google.com/maps/search/?api=1&query=32.7%2C-16.9", (32.7, -16.9)),
                 ("https://consent.google.com/ml?continue=https://www.google.com/maps/place/x/data%3D!3d32.6!4d-16.8", (32.6, -16.8))):
        assert w.wspolrzedne(t) == p, t
    assert w.wspolrzedne("Hotel 5 gwiazdek") is None and w.szukaj("madera", "x") == []
    assert w.szukaj("madera", "https://www.google.com/maps/place/Hotel+Przyk%C5%82ad/@32.64,-16.92,17z/data=!3d32.6431!4d-16.9222")[0]["nazwa"] == "Hotel Przykład"
    assert w._mapy_google("https://maps.app.goo.gl/abc") and w._mapy_google("https://www.google.com.br/maps")
    assert not any(map(w._mapy_google, ("http://127.0.0.1/", "https://google.com.zly.pl/", "https://zly.pl/?google.com", "file:///etc/passwd", "https://goo.gl.zly.pl/")))
    monkeypatch.setattr(w, "_rozwin", lambda a: (32.7, -16.8) if a == "https://maps.app.goo.gl/abc" else None)
    assert w.szukaj("madera", "Domek https://maps.app.goo.gl/abc") == [{"nazwa": "Domek", "adres": "32.70000, -16.80000", "lat": 32.7, "lon": -16.8}]


def test_status_ifcn():
    def w(nr, st):
        return f"<tr><td>PR</td><td>{nr}</td><td>x</td><td>1</td><td>2</td><td>{st}</td></tr>"
    s = wyspa.odczytaj_status("<tr><th>NOME DO PERCURSO</th></tr>" + w("1", "ABERTO/OPEN Só até&nbsp;Pedra MAPA") + w("6.1", "ENCERRADO/CLOSED") + w("9", "???")
                              + "<tr><th>NOME DO PERCURSO</th></tr>" + w("1", "ABERTO"))
    assert s == {"PR 1": {"otwarty": True, "uwaga": "Só até Pedra"}, "PR 6.1": {"otwarty": False, "uwaga": ""}, "PS PR 1": {"otwarty": True, "uwaga": ""}}


def test_telefon_i_komputer_widza_to_samo(stan):  # noqa: F811
    s = galeria.SerwerGalerii(stan.galeria("biblioteka"), port=0, pin="1357", host="127.0.0.1", pilot=pilot.Pilot(stan, True), galerie=stan.galeria).start()

    def pyt(sciezka, dane=None, **nagl):
        c = http.client.HTTPConnection("127.0.0.1", s.port, timeout=20)
        try:
            c.request("GET" if dane is None else "POST", sciezka, body=None if dane is None else json.dumps(dane), headers=nagl)
            r = c.getresponse()
            return r.status, json.loads(r.read() or b"null")
        finally:
            c.close()
    try:
        t = {"X-Token": pyt("/api/g/zaloguj", {"pin": "1357"})[1]["t"]}
        adres, zmiana = "/api/g/madera/stan?wyspa=majorka", {"oznaczenia": {"maj-t1": {"v": True, "t": 5}}}
        assert pyt(adres, zmiana)[0] == 401 and pyt(adres, zmiana, **t)[0] == 403 and pyt("/api/wyspa?w=majorka", **t)[0] == 403   # PIN, potem zgoda na komputerze
        stan.podroze_akcja({"madera_telefon": True})
        assert pyt(adres, zmiana, **t)[1]["oznaczenia"]["maj-t1"]["v"] is True
        assert pyt("/api/g/madera/stan?wyspa=kreta", zmiana, **t)[0] == 404 and pyt("/api/wyspa?w=majorka", **t)[0] == 404   # iPad: ta sama zgoda, dane daje dopiero działający program
        d = wyspa.dane(stan, "majorka")
        assert next(x for x in d["pr"] if x["id"] == "maj-t1")["przejscie"]["dowod"] == "recznie"
        wyspa.oznacz(stan, "majorka", "maj-t1", None)                                                       # komputer → telefon
        assert pyt(adres, {}, **t)[1]["oznaczenia"]["maj-t1"]["v"] is None
        assert next(x for x in wyspa.dane(stan, "majorka")["pr"] if x["id"] == "maj-t1")["przejscie"]["dowod"] == "brak"
        m = wyspa.dane(stan, "madera")
        assert len(m["zdjecia"]) == 1 and m["zbior"] == "biblioteka" and [w["id"] for w in m["wyprawy"]] == ["t1"]
        s.klucz_mostu, s.staly_most, s.most_zmiany = "k", "token-mostu", True
        assert pyt(adres, zmiana, **{"X-Token": "token-mostu", "Host": "dom.tail.ts.net"})[0] == 403         # internet: nigdy
    finally:
        s.stop()


def test_zakladka_przez_serwer_programu(tmp_path):
    import urllib.error
    import urllib.request
    serwer, url, _ = aplikacja.uruchom_serwer(tmp_path / "dane")
    threading.Thread(target=serwer.serve_forever, daemon=True).start()
    baza, t = url.split("/?t=")

    def api(sc, dane=None):
        z = urllib.request.Request(baza + sc, data=None if dane is None else json.dumps(dane).encode(), headers={"X-Token": t, "Content-Type": "application/json"})
        return json.loads(urllib.request.urlopen(z, timeout=30).read())
    try:
        assert len(api("/api/wyspa?w=madera")["pr"]) == 42
        assert next(s for s in api("/api/wyspa", {"wyspa": "madera", "id": "pr-8", "v": True})["pr"] if s["id"] == "pr-8")["reczne"] is True
        assert api("/api/wyspa/zdjecia-szlaku?w=madera&id=pr-8")["zdjecia"] == []
        assert b"wyspa.js" in urllib.request.urlopen(baza + "/ui/wyspa/index.html").read()
        with pytest.raises(urllib.error.HTTPError):
            api("/api/wyspa?w=kreta")
    finally:
        serwer.shutdown()


def test_wysylanie_mniejsza_kopia_bez_gps(stan):  # noqa: F811
    galeria._FILTR.okno, galeria._FILTR.rodzaj, galeria._FILTR.aparat, galeria._FILTR.pora = True, "", None, ""
    g = stan.galeria("biblioteka")
    id_ = g.pliki("2024", None)["pliki"][0]["id"]
    mala = galeria.obsluz_api(g, "/api/g/do-wyslania", {"id": [str(id_)]})
    assert mala[1] == "image/jpeg" and 0x8825 not in Image.open(io.BytesIO(mala[0])).getexif()
    assert galeria.obsluz_api(g, "/api/g/do-wyslania", {"id": [str(id_)], "oryg": ["1"]}) == ("film", g.sciezka(id_))
    assert galeria.obsluz_api(g, "/api/g/do-wyslania", {"id": ["999"]})[0] is None
    if os.name != "nt":
        assert "Windows" in g.do_schowka([id_], False)["blad"]


@pytest.mark.skipif(os.name != "nt", reason="schowek Windows")
def test_schowek_windows(stan):  # noqa: F811
    import subprocess
    galeria._FILTR.okno, galeria._FILTR.rodzaj, galeria._FILTR.aparat, galeria._FILTR.pora = True, "", None, ""
    g = stan.galeria("biblioteka")
    ids = [p["id"] for p in g.pliki("2024", None)["pliki"]]
    for oryginaly in (True, False):
        assert g.do_schowka(ids, oryginaly) == {"n": 2, "bledy": []}
        w = subprocess.run(["powershell", "-NoProfile", "-STA", "-Command", "(Get-Clipboard -Format FileDropList).Name"], capture_output=True, text=True, timeout=60)
        assert sorted(w.stdout.split()) == ["madera.jpg", "polska.jpg"], w.stderr


def test_telefon_nie_zapamietuje_stron_programu(stan):  # noqa: F811
    """Po aktualizacji Katalogatora aplikacja ma od razu widzieć nowe przyciski, a nie stronę sprzed godziny."""
    s = galeria.SerwerGalerii(stan.galeria("biblioteka"), port=0, pin="1357", host="127.0.0.1", pilot=pilot.Pilot(stan, True), galerie=stan.galeria).start()
    try:
        for sc, oczekiwane in (("/galeria", "no-cache"), ("/ui/wyslij.js", "no-cache"), ("/ui/szata.css", "no-cache"), ("/ui/ikona.png", "max-age=3600")):
            c = http.client.HTTPConnection("127.0.0.1", s.port, timeout=10)
            c.request("GET", sc)
            r = c.getresponse()
            r.read()
            c.close()
            assert r.getheader("Cache-Control") == oczekiwane, sc
    finally:
        s.stop()
