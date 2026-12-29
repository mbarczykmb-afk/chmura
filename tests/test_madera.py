"""🌴 Dane dla aplikacji „Madera”: tylko obszar wyspy, zgoda na komputerze, brak dostępu przez most; odczyt przewodnika PDF."""
import http.client
import json

import pytest

from katalogator import aplikacja, galeria, madera, pilot, podroze, skaner, slady
from test_katalogator import _jpg_z_exif

M = (32.75, -17.13)


@pytest.fixture
def stan(tmp_path, monkeypatch):
    k = tmp_path / "zdjecia"
    k.mkdir()
    _jpg_z_exif(k / "madera.jpg", data="2024:08:08 12:00:00", gps=(32.75, -17.13))
    _jpg_z_exif(k / "polska.jpg", data="2024:09:08 12:00:00", gps=(50.0, 19.9))
    s = aplikacja.Stan(tmp_path / "dane")
    s.ustawienia["cel"] = str(k)
    db = skaner.otworz_baze(s.baza)
    skaner.skanuj(str(k), db, wypisz=lambda *_: None)
    db.close()
    d = podroze.folder_danych(s.katalog)
    d.mkdir(parents=True)
    (d / "sample-trips.json").write_text(json.dumps([
        {"id": "t1", "title": "Madera", "startDate": "2024-08-04", "endDate": "2024-08-16", "days": [{
            "date": "2024-08-08", "walkDistanceKm": 18.3, "events": [
                {"type": "activity", "activityType": "WALKING", "distanceMeters": 1800, "startCoords": [32.75, -17.13], "endCoords": [32.76, -17.12]}],
            "mountainTracks": [{"name": "Levada", "distanceKm": 9.1, "polyline": [{"lat": 32.75, "lon": -17.13}, {"lat": 32.76, "lon": -17.12}]}]}]},
        {"id": "t2", "title": "Tatry", "startDate": "2024-09-01", "endDate": "2024-09-02", "days": [{
            "date": "2024-09-01", "mountainTracks": [{"name": "Rysy", "distanceKm": 20, "polyline": [{"lat": 49.2, "lon": 20.1}, {"lat": 49.21, "lon": 20.1}]}]}]}]),
        encoding="utf-8")
    f = podroze.folder_danych(s.katalog) / "slady"
    f.mkdir(parents=True)
    (f / "t1.json").write_text(json.dumps({"aktywnosci": [
        {"nazwa": "Hike", "typ": "Hike", "km": 4.2, "start": "2024-08-09T10:00:00", "zrodlo": "strava", "pts": [[32.7, -17.0, 100, 0], [32.71, -17.01, 120, 900]]},
        {"nazwa": "Kraków", "typ": "Run", "km": 5, "start": "2024-08-09T10:00:00", "zrodlo": "strava", "pts": [[50.0, 19.9], [50.1, 19.9]]}]}), encoding="utf-8")
    return s


def test_wyprawy_tylko_z_madery(stan):
    w = madera.wyprawy(stan.katalog)
    assert [t["id"] for t in w["wyprawy"]] == ["t1"] and w["wyprawy"][0]["dni"][0]["km"] == 18.3
    assert {a["nazwa"] for a in w["aktywnosci"]} == {"Levada", "Hike"}   # ani Rysów, ani biegu w Krakowie
    assert all(madera.na_wyspie(*p) for a in w["aktywnosci"] for p in a["slad"])
    assert madera.wyprawy(stan.katalog.parent / "nie-ma") == {"wersja": 1, "wyprawy": [], "aktywnosci": []}


def test_http_zgoda_pin_i_most(stan):
    s = galeria.SerwerGalerii(stan.galeria("biblioteka"), port=0, pin="1357", host="127.0.0.1",
                              pilot=pilot.Pilot(stan, True), galerie=stan.galeria).start()
    try:
        def pyt(sciezka, metoda="GET", dane=None, **nagl):
            c = http.client.HTTPConnection("127.0.0.1", s.port, timeout=10)
            c.request(metoda, sciezka, body=json.dumps(dane) if dane else None, headers=nagl)
            r = c.getresponse()
            t = r.read()
            return r.status, json.loads(t) if "json" in (r.getheader("Content-Type") or "") else t
        assert pyt("/api/g/madera/wyprawy")[0] == 401                                   # bez PIN-u
        t = {"X-Token": pyt("/api/g/zaloguj", "POST", {"pin": "1357"})[1]["t"]}
        kod, w = pyt("/api/g/madera/wyprawy", **t)
        assert kod == 403 and "Udostępnij" in w["blad"]                                  # bez zgody na komputerze
        assert stan.podroze_akcja({"madera_telefon": True})["madera"]["telefon"] is True
        w = pyt("/api/g/madera/wyprawy", **t)[1]
        assert w["wyprawy"][0]["tytul"] == "Madera" and all(a.startswith("http://") for a in w["adresy"])
        z = pyt("/api/g/madera/zdjecia?z=biblioteka", **t)[1]["punkty"]
        assert len(z) == 1 and z[0][4].startswith("2024-08-08") and z[0][1:4] == [M[0], M[1], 0]
        assert pyt(f"/api/g/miniatura?z=biblioteka&id={z[0][0]}", **t)[1][:2] == b"\xff\xd8"
        assert pyt("/api/g/madera/przewodnik", **t)[1]["miejsca"] == []
        assert pyt("/api/g/madera/strona?nr=../../x", **t)[0] == 404
        s.klucz_mostu, s.staly_most = "k", "token-mostu"                                  # internet: nigdy
        assert pyt("/api/g/madera/wyprawy", **{"X-Token": "token-mostu", "Host": "dom.tail.ts.net"})[0] == 403
    finally:
        s.stop()


def _pdf(tresc: bytes, linki) -> bytes:
    """Najmniejszy poprawny PDF: jedna strona, Helvetica, adnotacje z linkami."""
    adn = b" ".join(b"<</Type/Annot/Subtype/Link/Rect[%d %d %d %d]/A<</S/URI/URI(%s)>>>>" % (*r, u.encode()) for r, u in linki)
    ob = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
          b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Contents 4 0 R/Resources<</Font<</F 5 0 R/N 6 0 R>>>>/Annots[" + adn + b"]>>",
          b"<</Length %d>>stream\n%s\nendstream" % (len(tresc), tresc), b"<</Type/Font/Subtype/Type1/BaseFont/Times-Roman>>",
          b"<</Type/Font/Subtype/Type1/BaseFont/Courier-Bold>>"]
    w, poz = b"%PDF-1.4\n", []
    for i, o in enumerate(ob, 1):
        poz.append(len(w))
        w += b"%d 0 obj" % i + o + b"endobj\n"
    x = len(w)
    return w + b"xref\n0 7\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % p for p in poz) + b"trailer<</Size 7/Root 1 0 R>>startxref\n%d\n%%%%EOF" % x


def test_przewodnik_strona_tytulowa_i_link_w_tekscie(tmp_path):
    pytest.importorskip("pypdfium2")
    p = tmp_path / "p.pdf"
    p.write_bytes(_pdf(b"BT /F 30 Tf 100 170 Td (Levada Testowa) Tj ET BT /F 11 Tf 300 110 Td (2 godz. 7 km 350 m) Tj ET "
                       b"BT /F 11 Tf 60 700 Td (Po drodze Miradouro Probny i dalej) Tj ET",
                       [((76, 94, 122, 140), "https://maps.app.goo.gl/abc"), ((110, 696, 200, 712), "https://goo.gl/maps/xyz"),
                        ((300, 700, 400, 712), "https://example.com/")]))
    m = {x["url"]: x for x in madera.odczytaj(p, obrazy=tmp_path / "strony")}
    g = m["https://maps.app.goo.gl/abc"]
    assert (g["nazwa"], g["kategoria"], g["km"], g["podejscie"], g["glowne"]) == ("Levada Testowa", "levady", 7.0, 350, True)
    assert m["https://goo.gl/maps/xyz"]["kategoria"] == "miradouro" and len(m) == 2
    assert (tmp_path / "strony" / "1.jpg").read_bytes()[:2] == b"\xff\xd8"


def test_wspolrzedne_z_linkow():
    assert madera.wsp_z_adresu("https://www.google.com/maps/place/X/@32.1,-17.0,227m/data=!3d32.7028613!4d-16.8055854") == (32.702861, -16.805585)
    assert madera.wsp_z_adresu("https://www.google.com/maps/@50.06,19.94,15z") is None          # poza Maderą
    kroki = {"https://goo.gl/maps/a": "https://consent.google.com/m?continue=https%3A%2F%2Fwww.google.com%2Fmaps%3Fq%3D32.75%2C-17.13"}
    assert madera.wspolrzedne("http://goo.gl/maps/a", lambda u: (kroki.get(u, ""), "")) == (32.75, -17.13)
    assert madera._naglowek_przekierowania("https://zly.example.com/x") == ("", "")              # łączymy się tylko z Google
    assert not madera._dozwolony("google.com.zly.pl") and not madera._dozwolony("127.0.0.1")


@pytest.mark.parametrize("nazwa,dzial,kat", [("Levada do Rei", "SZLAKI", "levady"), ("PR 8 • Vereda", "SZLAKI", "veredy"), ("Miradouro da Portela", "SZLAKI", "miradouro"),
                                             ("Casa X", "RESTAURACJE", "restauracje"), ("Y", "KAWIARNIE", "kawiarnie"), ("Z", "SZLAKI", "szlaki"), ("Z", "", "inne")])
def test_kategorie(nazwa, dzial, kat):
    assert madera.kategoria(nazwa, dzial) == kat


def test_nazwa_miejsca_z_mapy_zamiast_zdania(tmp_path, monkeypatch):
    assert madera.nazwa_z_adresu("https://www.google.com/maps/place/Bar+do+Jo%C3%A3o/@32.7,-17.0,17z/data=x") == "Bar do João"
    assert madera.nazwa_z_adresu("https://maps.google.com/?q=Casa+Teste,+Rua+X+1&ftid=1") == "Casa Teste"
    assert madera.nazwa_z_adresu("https://www.google.com/maps/search/?api=1&query=Cala+Przyk%C5%82ad%2C+Mallorca") == "Cala Przykład"
    assert all(madera._PUSTY_LINK.match(x) for x in ("Otwórz w Google Maps ↗", "Pokaż na mapie", "Tutaj", "mapa"))
    assert not any(madera._PUSTY_LINK.match(x) for x in ("Mapa do Rabo", "Sprawdź Cala Varques", "Klikowo"))
    assert madera.nazwa_z_adresu("https://www.google.com/maps?q=32.75,-17.13") == "" == madera.nazwa_z_adresu("https://www.google.com/maps/place/32%C2%B045'00.0%22N+17%C2%B007'48.0%22W/@32.7,-17.1")
    assert madera._zdanie("10 euro. W menu jest całkiem pokaźna liczba dań") and not madera._zdanie("Miradouro da Ponta do Rosto (parking)")
    m = [{"nazwa": n, "url": u, "region": "", "dzial": d, "strony": [1], "opis": "", "glowne": g, "kategoria": "restauracje"}
         for n, u, g, d in (("10 euro. W menu jest dużo dań", "https://goo.gl/maps/a", False, "SZLAKI"), ("Levada Dobra", "https://goo.gl/maps/b", True, "SZLAKI"),
                            ("10 euro. W menu jest całkiem pokaźna liczba", "https://goo.gl/maps/c", True, "SZLAKI"), ("Pyszne ryby i widok", "https://goo.gl/maps/d", True, "RESTAURACJE"))]
    monkeypatch.setattr(madera, "odczytaj", lambda *a: [dict(x) for x in m])
    monkeypatch.setattr(madera, "_naglowek_przekierowania", lambda u: (f"https://www.google.com/maps/place/Taberna+{u[-1].upper()}/@32.75,-17.13,17z", ""))
    monkeypatch.setattr(madera.wspolrzedne, "__defaults__", (madera._naglowek_przekierowania, None))
    p = tmp_path / "p.pdf"
    p.write_bytes(b"x")
    # położenia znane z poprzedniej wersji: nazwa i tak się uzupełni
    madera.folder(tmp_path).mkdir(parents=True)
    (madera.folder(tmp_path) / "wspolrzedne.json").write_text(json.dumps({x["url"]: list(M) for x in m}), encoding="utf-8")
    madera._praca(tmp_path, p)
    assert [x["nazwa"] for x in madera.miejsca(tmp_path)["miejsca"]] == ["Taberna A", "Levada Dobra", "Taberna C", "Taberna D"]


def _t(font, roz, x, y, t):
    return b"BT /%s %d Tf %d %d Td (%s) Tj ET " % (font, roz, x, y, t.encode())


def test_lokale_nazwa_obok_pinezki_opis_pod_nazwa(tmp_path):
    """Układ stron z restauracjami i barami: każdy lokal dostaje własny opis, nie opis sąsiada."""
    pytest.importorskip("pypdfium2")
    tekst = (_t(b"N", 28, 200, 776, "PONTA TESTOWA") + _t(b"N", 18, 92, 729, "Pierwszy Lokal") + _t(b"F", 12, 64, 690, "Opis pierwszego lokalu, ktory ma dwie linie")
             + _t(b"F", 12, 64, 671, "i konczy sie tutaj.") + _t(b"N", 18, 92, 600, "drugi lokal") + _t(b"F", 12, 64, 560, "Opis drugiego lokalu, dziesiec euro.")
             + _t(b"N", 18, 64, 500, "Bez Pinezki") + _t(b"F", 12, 64, 470, "Ten opis nie nalezy do drugiego lokalu.")
             + _t(b"N", 18, 64, 400, "Bar Po Prawej") + _t(b"N", 11, 230, 400, "Funchal") + _t(b"F", 12, 64, 360, "Opis baru z pinezka po prawej stronie.")
             + _t(b"F", 12, 64, 250, "Ramka z ciekawostka, juz nie o barze."))
    p = tmp_path / "p.pdf"
    p.write_bytes(_pdf(tekst, [((44, 575, 81, 612), "https://goo.gl/maps/2"), ((44, 705, 81, 742), "https://goo.gl/maps/1"), ((501, 376, 539, 413), "https://goo.gl/maps/3")]))
    m = {x["url"][-1]: x for x in madera.odczytaj(p)}
    assert {k: x["nazwa"] for k, x in m.items()} == {"1": "Pierwszy Lokal", "2": "Drugi lokal", "3": "Bar Po Prawej"}
    assert m["1"]["opis"] == "Opis pierwszego lokalu, ktory ma dwie linie i konczy sie tutaj."
    assert m["2"]["opis"] == "Opis drugiego lokalu, dziesiec euro." and m["3"]["opis"] == "Opis baru z pinezka po prawej stronie."
    assert (m["1"]["region"], m["2"]["region"], m["3"]["region"]) == ("Ponta Testowa", "Ponta Testowa", "Funchal")
    assert not any(madera._nazwa_z_mapy(x) for x in m.values() if x["_pewna"])


def test_restauracja_w_hotelu():
    assert madera.kategoria("Boutique Hotel", "RESTAURACJE") == "restauracje" and madera.kategoria("Coffee X", "RESTAURACJE") == "kawiarnie"
    assert madera.kategoria("Hotel X", "NOCLEGI") == "noclegi" and madera._nazwa_wlasna("MADALENA DO MAR") == "Madalena do Mar" and madera._nazwa_wlasna("BARY") == ""


def test_majorka_osobno(stan):
    """Każda aplikacja dostaje tylko swoją wyspę i swój przewodnik; stare zapytania bez „wyspa” to Madera."""
    d = podroze.folder_danych(stan.katalog) / "sample-trips.json"
    t = json.loads(d.read_text(encoding="utf-8"))
    t.append({"id": "t3", "title": "Majorka", "startDate": "2027-03-01", "endDate": "2027-03-07", "days": [{"date": "2027-03-02", "events": [], "mountainTracks": [
        {"name": "Sa Trapa", "distanceKm": 8, "polyline": [{"lat": 39.58, "lon": 2.36}, {"lat": 39.59, "lon": 2.37}]}]}]})
    d.write_text(json.dumps(t), encoding="utf-8")

    def odp(co, **q):
        w = madera.odpowiedz(stan.katalog, stan.galeria("biblioteka"), "/api/g/madera/" + co, {k: [v] for k, v in q.items()})
        return w and w[0]
    assert [x["id"] for x in odp("wyprawy", wyspa="majorka")["wyprawy"]] == ["t3"] and [x["id"] for x in odp("wyprawy")["wyprawy"]] == ["t1"]
    assert odp("zdjecia", wyspa="majorka")["punkty"] == [] and len(odp("zdjecia")["punkty"]) == 1
    assert odp("wyprawy", wyspa="../x") is None and "blad" in madera.importuj(stan.katalog, "x.pdf", "kreta")
    f = madera.folder(stan.katalog, "majorka")
    f.mkdir(parents=True)
    (f / "miejsca.json").write_text(json.dumps({"wersja": 1, "czas": "c", "miejsca": [{"id": 1, "nazwa": "Bellver", "lat": 39.5, "lon": 2.6}]}), encoding="utf-8")
    assert len(odp("przewodnik", wyspa="majorka")["miejsca"]) == 1 and odp("przewodnik")["miejsca"] == []
    s = madera.stan(stan.katalog)
    assert s["miejsca"] == 0 and s["wyspy"]["majorka"]["miejsca"] == 1


@pytest.mark.parametrize("n,zdanie", [("Sprawdź trasę!", True), ("W tym miejscu", True), ("Drugie miejsce to parking", True), ("Steak & Sun", False), ("Rei da Poncha", False), ("Miradouro do Guindaste", False)])
def test_urwane_zdania_to_nie_nazwy(n, zdanie):
    assert madera._zdanie(n) is zdanie
