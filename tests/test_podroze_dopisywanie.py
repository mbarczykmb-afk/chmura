"""✈ Podróże: Timeline, ślady i zdjęcia trafiają do wypraw same (zgłoszenia z grudnia 2026)."""
import json
from datetime import date, timedelta
from types import SimpleNamespace

from katalogator import madera, podroze, skaner, slady, wyprawy, zdjecia_wypraw
from test_slady import _czekaj, kat  # noqa: F401

DOM, MADERA = (50.28, 19.56), (32.65, -16.9)


def _wizyta(d, h, p, **k):
    return {"startTime": f"{d}T{h:02}:00:00.000+01:00", "endTime": f"{d}T{h:02}:50:00.000+01:00",
            "visit": {"topCandidate": {"placeLocation": {"latLng": f"{p[0]}°, {p[1]}°"}, **k}}}


def _os(od, dni, powrot=True, lista=False):
    seg = [_wizyta(od - timedelta(days=i), 20, DOM, semanticType="INFERRED_HOME") for i in range(1, 30)]
    seg += [_wizyta(od + timedelta(days=i), h, (MADERA[0] + h * .004, MADERA[1])) for i in range(dni) for h in (9, 12, 15)]
    if powrot:
        seg.append(_wizyta(od + timedelta(days=dni - 1), 23, DOM, semanticType="INFERRED_HOME"))
    return seg if lista else {"semanticSegments": seg}


def _plik(tmp_path, dane, nazwa="Timeline.json"):
    p = tmp_path / nazwa
    p.write_text(json.dumps(dane), encoding="utf-8")
    return str(p)


def _trips(kat_):
    return json.loads((podroze.folder_danych(kat_) / "sample-trips.json").read_text(encoding="utf-8"))["trips"]


def test_wyjazd_zakonczony_dzis_dopisuje_sie_od_razu(tmp_path):
    od = date.today() - timedelta(days=4)
    assert wyprawy.dodaj_samo(tmp_path, [], _plik(tmp_path, _os(od, 5, powrot=False))) == 0      # jeszcze trwa
    assert wyprawy.dodaj_samo(tmp_path, [], _plik(tmp_path, _os(od, 5))) == 1                    # widać powrót do domu
    assert _trips(tmp_path)[0]["title"].startswith("Madera")


def test_dluzsza_wersja_zastepuje_ucieta_i_zachowuje_nazwe(tmp_path):
    od = date.today() - timedelta(days=30)
    assert wyprawy.dodaj_samo(tmp_path, [], _plik(tmp_path, _os(od, 3, powrot=False))) == 1
    wyprawy.nazwij(tmp_path, _trips(tmp_path)[0]["id"], "Święta na wyspie")
    assert wyprawy.dodaj_samo(tmp_path, [], _plik(tmp_path, _os(od, 8))) == 1
    t = _trips(tmp_path)
    assert len(t) == 1 and t[0]["title"] == "Święta na wyspie" and t[0]["durationDays"] == 8 and "zamiast" not in t[0] and "zakonczona" not in t[0]
    assert wyprawy.dodaj_samo(tmp_path, [], _plik(tmp_path, _os(od, 8))) == 0


def test_usunieta_mozna_swiadomie_przywrocic(tmp_path):
    p = _plik(tmp_path, _os(date.today() - timedelta(days=30), 6))
    wyprawy.dodaj_samo(tmp_path, [], p)
    wyprawy.usun(tmp_path, _trips(tmp_path)[0]["id"])
    assert wyprawy.dodaj_samo(tmp_path, [], p) == 0
    w = wyprawy.brakujace(tmp_path, [], p)
    assert w["brakujace"] == [] and len(w["usuniete"]) == 1
    assert wyprawy.dodaj(tmp_path, [w["usuniete"][0]["id"]]) == {"dodano": 1} and wyprawy.brakujace(tmp_path, [], p)["usuniete"] == []


def test_format_iphone_i_same_punkty_trasy(tmp_path):
    od = date.today() - timedelta(days=30)
    assert wyprawy.dodaj_samo(tmp_path / "a", [], _plik(tmp_path, _os(od, 5, lista=True))) == 1
    seg = [s for s in _os(od, 0)["semanticSegments"]]
    seg += [{"startTime": f"{od + timedelta(days=i)}T08:00:00.000Z", "endTime": f"{od + timedelta(days=i)}T10:00:00.000Z",
             "timelinePath": [{"point": f"{32.65 + j * .02}°, -16.9°", "time": f"{od + timedelta(days=i)}T08:{j * 10:02}:00.000Z"} for j in range(4)]} for i in range(4)]
    assert wyprawy.dodaj_samo(tmp_path / "b", [], _plik(tmp_path, {"semanticSegments": seg})) == 1


def test_brak_sladu_z_intervals_nie_jest_ostateczny(kat):  # noqa: F811
    tmp, at = kat
    slady.zapisz_klucze(tmp, {"strava_refresh_token": ""})
    slady.pobierz(tmp)
    _czekaj()
    assert slady.stan(tmp)["ze_sladem"] == 1                       # Intervals nie oddaje aktywności ze Stravy
    slady.zapisz_klucze(tmp, {"strava_refresh_token": "r-stary"})
    slady.pobierz(tmp)
    _czekaj()
    assert slady.stan(tmp)["ze_sladem"] == 2
    n = len(at.zapytania)
    assert slady.pobierz_samo(tmp) is False and len(at.zapytania) == n   # dopiero co pobrane


def test_slad_z_dnia_wspolnego_dwoch_wypraw_i_madera(tmp_path):
    d = podroze.folder_danych(tmp_path)
    d.mkdir(parents=True)
    (d / "sample-trips.json").write_text(json.dumps({"trips": [
        {"id": "a", "title": "Lizbona", "startDate": "2026-12-15", "endDate": "2026-12-19", "days": []},
        {"id": "b", "title": "Madera", "startDate": "2026-12-19", "endDate": "2026-12-27", "days": []}]}), encoding="utf-8")
    slady._zapisz_slad(tmp_path, "strava", "7", [[32.70 + i * .001, -16.95, 100, i * 100, i * 60] for i in range(40)])
    slady._zapisz_json(slady.folder_sladow(tmp_path) / "indeks.json", {"strava:7": {"zrodlo": "strava", "id": "7", "start": "2026-12-19T20:29:07",
                       "nazwa": "Spacer", "typ": "Walk", "km": 1.9, "slad": True, "punkty": 40, "wersja": 2}})
    assert slady.zloz(tmp_path) == 2
    assert [a["nazwa"] for a in madera.wyprawy(tmp_path)["aktywnosci"]] == ["Spacer"]     # wcześniej szukane w złym folderze


def test_przeniesione_zdjecie_odnajduje_sie_po_nazwie(tmp_path):
    f = tmp_path / "Biblioteka" / "2026" / "a.jpg"
    f.parent.mkdir(parents=True)
    f.write_bytes(b"x")
    r = [str(tmp_path / "Biblioteka")]
    for stare in ("D:\\Stare\\a.jpg", str(tmp_path / "Biblioteka" / "a.jpg"), "/gdzie/indziej/a.jpg"):
        assert podroze.rozwiaz_zdjecie(stare, r, tmp_path, lambda n: str(f) if n == "a.jpg" else None) == (f, "ok"), stare
    assert podroze.rozwiaz_zdjecie("/gdzie/indziej/a.jpg", ["/inne"], tmp_path, lambda n: str(f)) == (None, "zabronione")


def test_liczniki_zdjec_wszystkich_wypraw(tmp_path):
    bib = tmp_path / "bib"
    bib.mkdir()
    for n in ("paryz1", "paryz2", "bezgps", "dom"):
        (bib / f"{n}.jpg").write_bytes(b"x")
    d = podroze.folder_danych(tmp_path)
    d.mkdir(parents=True)
    ev = [{"type": "place", "category": "attraction", "lat": 48.85, "lon": 2.35}]
    (d / "sample-trips.json").write_text(json.dumps({"dom": {"lat": 50.28, "lon": 19.56}, "trips": [
        {"id": "fr", "startDate": "2026-10-04", "endDate": "2026-10-08", "days": [{"date": "2026-10-04", "events": ev}]},
        {"id": "nic", "startDate": "2020-01-01", "endDate": "2020-01-02", "days": []}]}), encoding="utf-8")

    def baza(nazwa, wiersze):
        db = skaner.otworz_baze(tmp_path / nazwa)
        for sc, data, la, lo in wiersze:
            db.execute("INSERT INTO pliki (korzen, skan, rozszerzenie, sciezka, wzgledna, rozmiar, mtime, rodzaj, data, lat, lon) VALUES ('b',1,'.jpg',?,?,1,1,'zdjecie',?,?,?)", (sc, sc, data, la, lo))
        db.commit()
        db.close()
        return str(tmp_path / nazwa)
    baza("p.db", [(str(bib / "paryz1.jpg"), "2026-10-05T10:00:00", 48.86, 2.34), (str(bib / "bezgps.jpg"), "2026-10-06T10:00:00", None, None),
                  (str(bib / "dom.jpg"), "2026-10-06T11:00:00", 50.28, 19.56), (str(bib / "Odłożone" / "x.jpg"), "2026-10-06T12:00:00", 48.86, 2.34)])
    baza("projekt.db", [(str(bib / "paryz1.jpg"), "2026-10-05T10:00:00", 48.86, 2.34), (str(bib / "paryz2.jpg"), "2026-10-07T10:00:00", 48.8, 2.1),
                        ("/obce/paryz3.jpg", "2026-10-07T11:00:00", 48.8, 2.1)])
    s = SimpleNamespace(katalog=tmp_path, przegladarka=SimpleNamespace(baza=str(tmp_path / "p.db")), podroze_korzenie=lambda: [str(bib)],
                        projekty=SimpleNamespace(skrot=lambda: [{"id": "p1"}], baza=lambda i: tmp_path / "projekt.db"))
    w = zdjecia_wypraw.liczniki(s)
    assert set(w) == {"fr"} and w["fr"]["n"] == 3                       # bez zdjęcia z domu, kosza, powtórki i obcego folderu
    assert {z["name"] for z in zdjecia_wypraw.lista(s, "2026-10-04", "2026-10-08", "fr")} == {"paryz1.jpg", "bezgps.jpg", "paryz2.jpg"}
    assert any("&b=p1" in z["url"] for z in zdjecia_wypraw.lista(s, "2026-10-04", "2026-10-08", "fr"))
    assert zdjecia_wypraw.liczniki(s, {str(bib / "paryz1.jpg")})["fr"]["n"] == 2
    assert zdjecia_wypraw.wiersz(s, 2, "p1")[0] == str(bib / "paryz2.jpg") and zdjecia_wypraw.wiersz(s, 1, "nie-ma") is None


def test_bledna_nazwa_starego_generatora(tmp_path):
    d = podroze.folder_danych(tmp_path)
    d.mkdir(parents=True)

    def w(id_, tytul, lat, lon, **k):
        return {"id": id_, "title": tytul, "startDate": "2026-09-05", "endDate": "2026-09-06", "days": [{"date": "2026-09-05", "events": [
            {"type": "place", "category": "attraction", "lat": lat, "lon": lon, "startTime": "2026-09-05T10:00:00", "endTime": "2026-09-05T15:00:00"}]}], **k}
    (d / "sample-trips.json").write_text(json.dumps({"trips": [
        w("a", "Czechy i Praga (Wrzesień 2026)", 50.77, 16.28), w("b", "Czechy i Praga (Wrzesień 2026)", 50.08, 14.43),
        w("c", "Czechy moje", 50.77, 16.28, wlasnyTytul="Czechy moje"), w("d", "Tatry i Zakopane (Wrzesień 2026)", 49.29, 19.95)]}), encoding="utf-8")
    assert wyprawy.popraw_tytuly(tmp_path) == 1 and wyprawy.popraw_tytuly(tmp_path) == 0
    t = {x["id"]: x for x in _trips(tmp_path)}
    assert t["a"]["title"] == "Wałbrzych (Wrzesień 2026)" and t["a"]["staryTytul"].startswith("Czechy")
    assert t["b"]["title"].startswith("Czechy i Praga") and t["c"]["title"] == "Czechy moje" and t["d"]["title"].startswith("Tatry")


def test_wyprawa_z_podanych_dat(tmp_path):
    zdj = [(f"2026-12-{d}T1{h}:00:00", 32.65 + h * .02, -16.9) for d in (19, 21) for h in range(4)]
    assert "blad" in wyprawy.recznie(tmp_path, zdj, "", "", "") and "blad" in wyprawy.recznie(tmp_path, zdj, "2026-12-27", "2026-12-19", "")
    w = wyprawy.recznie(tmp_path, zdj, "2026-12-19", "2026-12-22", "Madera na święta")
    t = _trips(tmp_path)[0]
    assert w["dodano"] == 1 and t["title"] == t["wlasnyTytul"] == "Madera na święta" and t["durationDays"] == 4 and len(t["days"]) == 4
    assert t["days"][0]["events"] and not t["days"][1]["events"]
    assert wyprawy.recznie(tmp_path, [], "2020-01-01", "2020-01-02", "")["tytul"] == "Wyprawa (Styczeń 2020)"      # nawet bez danych


def test_granice_panstw_i_brak_id(tmp_path):
    assert wyprawy.kraj_punktu(50.52, 16.51) == "PL" and wyprawy.kraj_punktu(50.08, 14.43) == "CZ"            # Ścinawka Średnia, Praga
    d = podroze.folder_danych(tmp_path)
    d.mkdir(parents=True)
    (d / "sample-trips.json").write_text(json.dumps({"trips": [{"title": "Tatry", "startDate": "2025-08-01", "endDate": "2025-08-02", "days": []}]}), encoding="utf-8")
    wyprawy.popraw_tytuly(tmp_path)
    assert _trips(tmp_path)[0]["id"] == "trip-2025-08-01-s0"


def test_miniatura_importu_dopiero_gdy_nie_ma_oryginalu(tmp_path):
    m = podroze.folder_danych(tmp_path) / "thumbnails" / "a.jpg"
    f = tmp_path / "bib" / "a.jpg"
    for x in (m, f):
        x.parent.mkdir(parents=True)
        x.write_bytes(b"x")
    assert podroze.rozwiaz_zdjecie("a.jpg", [str(f.parent)], tmp_path, lambda n: str(f))[0] == f
    assert podroze.rozwiaz_zdjecie("a.jpg", [str(f.parent)], tmp_path, lambda n: None)[0] == m


def test_mini_i_prostowanie(tmp_path, monkeypatch):
    import sys
    import types
    from PIL import Image
    im = Image.new("RGB", (400, 300), "red")
    f = tmp_path / "x.jpg"
    im.save(f)
    s = SimpleNamespace(katalog=tmp_path)
    a = zdjecia_wypraw.mini_pliku(s, f, True)
    assert a[:2] == b"\xff\xd8" and zdjecia_wypraw.mini_pliku(s, f, True) == a and zdjecia_wypraw.mini_pliku(s, tmp_path / "brak.jpg") is None
    assert zdjecia_wypraw.wyprostuj(im).size == (400, 300)                         # bez twarzy nic nie obracamy

    class Det:                                                                   # twarz widać dopiero po obrocie o 90°
        def setInputSize(self, r):
            self.r = r

        def detect(self, _):
            return 1, [[0] * 14 + [0.95 if self.r[1] > self.r[0] else 0.1]]
    monkeypatch.setitem(sys.modules, "cv2", types.SimpleNamespace(FaceDetectorYN=types.SimpleNamespace(create=lambda *a: Det())))
    assert zdjecia_wypraw.wyprostuj(im).size == (300, 400)


def _w(id_, tytul, miejsca_, **k):
    ev = [{"type": "place", "category": "attraction", "name": n, "lat": la, "lon": lo, "startTime": f"2026-09-05T{8 + i:02}:00:00", "endTime": f"2026-09-05T{8 + i:02}:50:00"}
          for i, (n, la, lo) in enumerate(miejsca_)]
    return {"id": id_, "title": tytul, "startDate": "2026-09-05", "endDate": "2026-09-06", "days": [{"date": "2026-09-05", "events": ev}], **k}


def test_nazwy_z_miejscowosci(tmp_path):
    n = wyprawy.nazwa_z_miejsc
    wal = [("A4, Jankowice Wielkie", 50.8, 17.5), ("Biały Kamień, Wałbrzych", 50.77, 16.26), ('Centrum "Aqua Zdrój" (Wałbrzych)', 50.78, 16.27)]
    assert n(_w("a", "Czechy i Praga (Wrzesień 2026)", wal)) == "Wałbrzych (Wrzesień 2026)"
    assert n(_w("b", "Niemcy (Październik 2026)", [("Beckbuschstraße, Düsseldorf", 51.27, 6.74), ("Messe Düsseldorf (Düsseldorf)", 51.26, 6.74)])).startswith("Düsseldorf")
    assert n(_w("c", "Czechy i Praga", [("Most Karola, Praga", 50.086, 14.411)])) == "" and n(_w("d", "Tatry i Zakopane", wal)) == ""
    assert n(_w("e", "Czechy i Praga", wal, wlasnyTytul="x")) == "" and n(_w("f", "Madera • Wycieczka ITAKA", wal)) == ""


def test_stary_plik_lista_i_polowki_emoji(tmp_path):
    d = podroze.folder_danych(tmp_path)
    d.mkdir(parents=True)
    t = _w("", "Czechy i Praga (Wrzesień 2026)", [("Biały Kamień, Wałbrzych", 50.77, 16.26)], icon="\ud83c")   # sama połówka flagi
    (d / "sample-trips.json").write_text(json.dumps([t]), encoding="utf-8")
    assert wyprawy.popraw_tytuly(tmp_path) == 1
    assert wyprawy.recznie(tmp_path, [], "2026-12-19", "2026-12-26", "Madera")["dodano"] == 1
    assert [x["title"] for x in _trips(tmp_path)] == ["Madera", "Wałbrzych (Wrzesień 2026)"]


def test_zapis_gdy_plik_jest_otwarty(tmp_path, monkeypatch):
    from katalogator import plik_json
    p = tmp_path / "a.json"
    p.write_text("{}", encoding="utf-8")

    def zajety(*a):
        raise PermissionError("plik otwarty")
    monkeypatch.setattr(plik_json.os, "replace", zajety)
    monkeypatch.setattr(plik_json.time, "sleep", lambda s: None)
    plik_json.zapisz(p, {"trips": [1]})
    assert json.loads(p.read_text(encoding="utf-8")) == {"trips": [1]} and not list(tmp_path.glob("*.tmp"))


def test_miniatura_z_importu_jako_zapas(tmp_path):
    from PIL import Image
    m = podroze.folder_danych(tmp_path) / "thumbnails" / "ab12.jpg"
    m.parent.mkdir(parents=True)
    Image.new("RGB", (80, 60)).save(m)
    s = SimpleNamespace(podroze_mini=lambda p, prostuj: zdjecia_wypraw.mini_pliku(SimpleNamespace(katalog=tmp_path), p, prostuj))
    q = {"path": ["D:\\Stare\\foto.jpg"], "mini": ["1"]}
    assert podroze.odpowiedz_get(tmp_path, "api/photo", q, [], None, s) == ("zabronione",)
    assert podroze.odpowiedz_get(tmp_path, "api/photo", {**q, "zapas": ["ab12.jpg"]}, [], None, s)[0] == "bajty"
    assert podroze.odpowiedz_get(tmp_path, "api/photo", {**q, "zapas": ["../../x.jpg"]}, [], None, s) == ("zabronione",)


def test_liczniki_czytaja_bazy_raz(tmp_path, monkeypatch):
    """Zgłoszenie: 5 minut na liczenie zdjęć, bo każda wyprawa od nowa pytała o projekty i ich statystyki."""
    d = podroze.folder_danych(tmp_path)
    d.mkdir(parents=True)
    (d / "sample-trips.json").write_text(json.dumps({"trips": [{"id": str(i), "title": "x", "startDate": "2025-01-01", "endDate": "2025-01-02", "days": []} for i in range(150)]}), encoding="utf-8")
    skaner.otworz_baze(tmp_path / "p.db").close()
    ile = []
    s = SimpleNamespace(katalog=tmp_path, przegladarka=SimpleNamespace(baza=str(tmp_path / "p.db")), podroze_korzenie=list, projekty=SimpleNamespace(skrot=lambda: ile.append(1) or []))
    assert zdjecia_wypraw.liczniki(s) == {} and len(ile) == 1


def test_nazwy_miejsc_zamiast_panstwa(tmp_path):
    from katalogator import nazwy_swiata
    n = nazwy_swiata.nazwa
    assert n(32.7675, -16.828) == ("Porto da Cruz", "Porto da Cruz") and n(32.735, -16.928)[0] == "Pico do Areeiro"
    assert n(32.78, -16.90) == ("PR 9.1 Levada do Caldeirão Verde", "Santana") and n(50.08, 14.42)[1] == "Praga"
    assert n(46.78, 4.85)[0] == "Chalon-sur-Saône" and n(50.77, 16.28)[0] == "Wałbrzych" and n(33.0, -20.0) == ("", "")
    d = podroze.folder_danych(tmp_path)
    d.mkdir(parents=True)
    t = _w("m", "Madera (Grudzień 2026)", [("Portugalia", 32.7675, -16.828), ("Moja kawiarnia", 32.65, -16.9), ("Odwiedzone miejsce", 32.8505, -17.165)])
    (d / "sample-trips.json").write_text(json.dumps({"trips": [t]}), encoding="utf-8")
    wyprawy.popraw_tytuly(tmp_path)
    t = _trips(tmp_path)[0]
    e = [x["name"] for x in t["days"][0]["events"]]
    assert e[:2] == ["Porto da Cruz", "Moja kawiarnia"] and "Portugalia" not in e and "Odwiedzone miejsce" not in e
    assert t["title"] == "Madera (Grudzień 2026)" and "Porto da Cruz" in t["highlights"]


def test_wpisy_bez_pliku_znikaja_a_kopia_pod_nowym_adresem_zostaje(tmp_path, monkeypatch):
    """Zgłoszenie z grudnia 2026: puste kółka na mapie i okładka „Brak pliku”."""
    import time
    from katalogator import aplikacja
    srv, _u, s = aplikacja.uruchom_serwer(tmp_path / "dane")
    try:
        stary, nowy = tmp_path / "stary", tmp_path / "nowy"
        stary.mkdir(), nowy.mkdir()
        (nowy / "a.jpg").write_bytes(b"x"), (stary / "c.jpg").write_bytes(b"x")
        s.przegladarka.ustaw_foldery([str(stary), str(nowy)])
        db = skaner.otworz_baze(s.przegladarka.baza)
        with db:
            for f, n in ((stary, "a.jpg"), (stary, "b.jpg"), (stary, "c.jpg"), (nowy, "a.jpg")):
                db.execute("INSERT INTO pliki (korzen,skan,rozszerzenie,sciezka,wzgledna,rozmiar,mtime,rodzaj,data,lat,lon) VALUES ('b',1,'.jpg',?,?,1,1,'zdjecie',?,48.86,2.34)", (str(f / n), n, f"2026-10-05T1{ord(n[0]) - 97}:00:00"))
        db.close()
        d = podroze.folder_danych(s.katalog)
        d.mkdir(parents=True, exist_ok=True)
        (d / "sample-trips.json").write_text(json.dumps({"trips": [{"id": "fr", "title": "Paryż", "startDate": "2026-10-05", "endDate": "2026-10-06", "days": [
            {"date": "2026-10-05", "events": [{"type": "place", "lat": 48.86, "lon": 2.34}]}],
            "photos": [{"filename": "Z_Importu.jpg", "filePath": str(stary / "z_importu.jpg")}, {"filename": "c.jpg", "filePath": "D:\\Dawne\\c.jpg"}]}]}), encoding="utf-8")
        l = zdjecia_wypraw.lista(s, "2026-10-05", "2026-10-06", "fr")
        assert [z["filePath"] for z in l] == [str(nowy / "a.jpg"), str(stary / "c.jpg")] and not any("odlaczony" in z for z in l)
        assert s.podroze_szukaj("a.jpg") == str(nowy / "a.jpg") and s.podroze_szukaj("b.jpg") is None
        t0 = time.time()
        while "_sprawdzam" in (w := s.podroze_liczniki()) and time.time() - t0 < 10:
            time.sleep(.02)
        assert w["fr"]["n"] == 2 and w["fr"]["bez_pliku"] == {"n": 1, "gdzie": str(stary)} and w["fr"]["brak"] == ["z_importu.jpg"]
        f = s.podroze_info()["zdjecia_wypraw"]
        assert (f["zdjec"], f["bez_pliku"], f["wyprawy_z_brakami"], f["bez_zadnego"]) == (2, 2, 1, 0) and f["najwiecej"][0]["gdzie"] == str(stary)
        assert podroze.odpowiedz_get(s.katalog, "api/photo", {"path": [str(stary / "b.jpg")], "okladka": ["1"]}, s.podroze_korzenie(), s.podroze_szukaj, s) == ("brak",)
        # odłączony dysk: zdjęcia zostają, z informacją którego dysku brakuje
        monkeypatch.setattr(zdjecia_wypraw, "stan_pliku", lambda sc, tylko=False: "odlaczony")
        l = zdjecia_wypraw.lista(s, "2026-10-05", "2026-10-06", "fr")
        assert len(l) == 3 and all(z["odlaczony"] for z in l)
        assert zdjecia_wypraw._dysk("X:\\Photos\\a.jpg") == "X:\\" and zdjecia_wypraw._dysk("\\\\nas\\homes\\a\\b.jpg") == "\\\\nas\\homes"
    finally:
        srv.server_close()


def test_przeniesiona_biblioteka_i_okladki(tmp_path, monkeypatch):
    """Zgłoszenie: mapa zamiast okładki przy 140 zdjęciach, rozmyty obrazek na okładce i zdjęcia leżące pod nowym adresem."""
    import time
    from katalogator import aplikacja
    for x in (zdjecia_wypraw._foldery, zdjecia_wypraw._bez_korzenia, zdjecia_wypraw._nowe_miejsca):
        monkeypatch.setattr(zdjecia_wypraw, next(n for n, v in vars(zdjecia_wypraw).items() if v is x), {})
    srv, _u, s = aplikacja.uruchom_serwer(tmp_path / "dane")
    try:
        stary, nowy = tmp_path / "Z" / "Uporzadkowane", tmp_path / "serwer" / "photo" / "Uporzadkowane"
        (tmp_path / "Z").mkdir()
        for i in range(12):
            (nowy / f"r{i % 3}").mkdir(parents=True, exist_ok=True)
            (nowy / f"r{i % 3}" / f"{i:02}.jpg").write_bytes(b"x")
        inny = tmp_path / "inny" / "Uporzadkowane"
        inny.mkdir(parents=True)
        s.przegladarka.ustaw_foldery([str(inny)])
        s.podroze_akcja({"korzenie": [str(inny), str(nowy)]})
        db = skaner.otworz_baze(s.przegladarka.baza)
        with db:
            for i in range(12):
                db.execute("INSERT INTO pliki (korzen,skan,rozszerzenie,sciezka,wzgledna,rozmiar,mtime,rodzaj,data,lat,lon,aparat) VALUES ('b',1,'.jpg',?,?,?,1,'zdjecie',?,48.86,2.34,?)",
                           (str(stary / f"r{i % 3}" / f"{i:02}.jpg"), str(i), 20_000 if i == 6 else 3_000_000, f"2026-10-05T{i + 8:02}:00:00", "" if i == 5 else "Tel X"))
        db.close()
        d = podroze.folder_danych(s.katalog)
        d.mkdir(parents=True, exist_ok=True)
        (d / "sample-trips.json").write_text(json.dumps({"trips": [{"id": "fr", "title": "Paryż", "startDate": "2026-10-05", "endDate": "2026-10-06", "days": [
            {"date": "2026-10-05", "events": [{"type": "place", "lat": 48.86, "lon": 2.34}]}]}]}), encoding="utf-8")
        t0 = time.time()
        while "_sprawdzam" in (w := s.podroze_liczniki()) and time.time() - t0 < 10:
            time.sleep(.02)
        assert w["fr"]["n"] == 12 and "bez_pliku" not in w["fr"]
        assert zdjecia_wypraw.nowe_korzenie() == [str(nowy)] and str(nowy) in s.podroze_korzenie()
        ids = [int(u.split("id=")[1].split("&")[0]) for u in [w["fr"]["okladka"], *w["fr"]["mini"]]]
        assert len(set(ids)) == 5 and not {6, 7} & set(ids)                    # bez małego obrazka i pliku bez aparatu (numery od 1)
        assert zdjecia_wypraw.wiersz(s, ids[0])["sciezka"].startswith(str(nowy))
        assert all(z["filePath"].startswith(str(nowy)) for z in zdjecia_wypraw.lista(s, "2026-10-05", "2026-10-06", "fr"))
        assert json.loads((d / "przeprowadzki.json").read_text(encoding="utf-8"))      # następny start zna już nowe miejsce
        assert zdjecia_wypraw.stan_pliku(str(stary / "r9" / "x.jpg"), True) == "brak"   # cały stary folder odpada bez pytania dysku
    finally:
        srv.server_close()


def test_okladka_jest_ostra(tmp_path):
    import io
    from types import SimpleNamespace as NS

    from PIL import Image
    p = tmp_path / "duze.jpg"
    Image.new("RGB", (4000, 3000), (90, 120, 60)).save(p, quality=95)
    s = NS(katalog=tmp_path)
    assert max(Image.open(io.BytesIO(zdjecia_wypraw.mini_pliku(s, p, bok=1200))).size) == 1200
    assert max(Image.open(io.BytesIO(zdjecia_wypraw.mini_pliku(s, p))).size) <= 600     # zwykła miniatura ma osobny plik w pamięci


def test_adresy_po_przeprowadzce_na_serwer():
    pary = list(zdjecia_wypraw._mozliwe_adresy("Z:\\Uporządkowane\\Zdjęcia\\2026\\a.jpg", ["U:\\Uporządkowane", "\\\\nas\\homes\\ala\\Photos", "N:\\"]))
    assert ("Z:\\Uporządkowane\\", "\\\\nas\\photo\\Uporządkowane\\") in pary and ("Z:\\Uporządkowane\\", "U:\\Uporządkowane\\") in pary
    assert len(pary) == len(set(pary)) < 12


def test_autorzy_bez_zmian_nie_licza_sie_od_nowa(tmp_path):
    from katalogator import aplikacja, autorzy
    srv, _u, s = aplikacja.uruchom_serwer(tmp_path / "dane")
    try:
        def dodaj(n):
            db = skaner.otworz_baze(s.przegladarka.baza)
            with db:
                db.execute("INSERT INTO pliki (korzen,skan,rozszerzenie,sciezka,wzgledna,rozmiar,mtime,rodzaj,data,aparat) VALUES ('b',1,'.jpg',?,?,7,1,'zdjecie','2026-10-05T10:00:00','Tel X')", (f"/b/{n}", n))
            db.close()
        dodaj("1.jpg")
        autorzy.zapisz(s.katalog, {"osoby": [{"id": "ala", "nazwa": "Ala", "wzorce": ["/b/"], "domyslna": True}]})
        assert not autorzy.bez_zmian(s)
        w = autorzy.przelicz(s)
        autorzy._zapamietaj(s, w)
        assert autorzy.bez_zmian(s) and autorzy._stan["wynik"] == w
        dodaj("2.jpg")
        assert not autorzy.bez_zmian(s)                                      # przybyło zdjęcie
        autorzy._zapamietaj(s, autorzy.przelicz(s))
        assert autorzy.bez_zmian(s)
        autorzy.zapisz(s.katalog, {"osoby": [{"id": "ala", "nazwa": "Ala", "wzorce": ["/c/"], "domyslna": True}]})
        assert not autorzy.bez_zmian(s)                                      # zmienione ustawienia
    finally:
        srv.server_close()


def _zakopane_i_opoczno(koniec=(50.28, 19.57)):
    """Zgłoszenie: „zakopane i opoczno to 2 wyprawy, nie sądzisz?” 17 czerwca powrót do domu, 18 po południu wyjazd gdzie indziej."""
    m = lambda d, a, b, n, la, lo, **k: {"type": "place", "startTime": f"2021-06-{d}T{a}:00+02:00", "endTime": f"2021-06-{d}T{b}:00+02:00", "name": n, "lat": la, "lon": lo, "category": "attraction", **k}  # noqa: E731
    j = lambda d, a, b, p, k, km: {"type": "activity", "activityType": "IN_PASSENGER_VEHICLE", "startTime": f"2021-06-{d}T{a}:00+02:00", "endTime": f"2021-06-{d}T{b}:00+02:00", "distanceMeters": km * 1000, "startCoords": p, "endCoords": k}  # noqa: E731
    zak, buk, opo = (49.29, 19.95), (49.34, 20.11), (51.38, 20.29)
    dni = [("2021-06-13", 0, 150, [j(13, "09:00", "11:30", DOM, zak, 150), m(13, "12:00", "20:00", "Krupówki (Zakopane)", *zak)]),
           ("2021-06-14", 12, 0, [m(14, "09:00", "18:00", "Morskie Oko (Zakopane)", 49.2, 20.07)]),
           ("2021-06-17", 0, 145, [m(17, "13:08", "14:24", "Harnaś*** (Bukowina Tatrzańska)", *buk), j(17, "14:45", "17:20", buk, koniec, 145)]),
           ("2021-06-18", 0, 0, [m(18, "17:52", "23:00", "gmina Opoczno", *opo)]), ("2021-06-19", 0, 18, [j(19, "10:54", "11:08", opo, (51.4, 20.4), 9), m(19, "11:10", "20:00", "gmina Opoczno", *opo)]),
           ("2021-06-20", 0, 160, [j(20, "15:00", "17:30", opo, DOM, 160)])]
    return {"id": "t1", "title": "Tatry i Zakopane (Czerwiec 2021)", "startDate": "2021-06-13", "endDate": "2021-06-20", "durationDays": 8, "stats": {"days": 8},
            "photos": [{"filename": "a.jpg", "timestamp": "2021-06-14T10:00:00"}, {"filename": "b.jpg", "timestamp": "2021-06-19T12:00:00"}],
            "days": [{"date": d, "dayNumber": i + 1, "walkDistanceKm": w, "driveDistanceKm": a, "events": e, "path": [], "mountainTracks": []} for i, (d, w, a, e) in enumerate(dni)]}


def test_noc_w_domu_dzieli_wyprawe(tmp_path):
    d = podroze.folder_danych(tmp_path)
    d.mkdir(parents=True)

    def zapisz(*t):
        (d / "sample-trips.json").write_text(json.dumps({"dom": {"lat": DOM[0], "lon": DOM[1]}, "trips": list(t)}), encoding="utf-8")
    zapisz(_zakopane_i_opoczno(), {**_zakopane_i_opoczno(), "id": "moja", "wlasnyTytul": "Długi weekend"})
    assert len(wyprawy.rozdziel_domem(tmp_path)) == 1
    t = {x["id"]: x for x in _trips(tmp_path)}
    zak, opo = t["t1"], t["t1-2"]
    assert (zak["title"], zak["startDate"], zak["endDate"], zak["durationDays"]) == ("Tatry i Zakopane (Czerwiec 2021)", "2021-06-13", "2021-06-17", 5)
    assert (opo["title"], opo["startDate"], opo["endDate"], opo["durationDays"]) == ("Opoczno (Czerwiec 2021)", "2021-06-18", "2021-06-20", 3)
    assert (zak["totalKmWalk"], zak["totalKmDrive"], opo["totalKmWalk"], opo["totalKmDrive"]) == (12, 295, 0, 178)
    assert [p["filename"] for p in zak["photos"]] == ["a.jpg"] and [p["filename"] for p in opo["photos"]] == ["b.jpg"]
    assert [x["dayNumber"] for x in opo["days"]] == [1, 2, 3] and "stats" not in opo and len(t) == 3      # nazwana przez użytkownika bez zmian
    assert wyprawy.rozdziel_domem(tmp_path) == []                                                       # drugi raz nie ma czego dzielić
    # przejazd kończący się dalej od domu: rozstrzyga zdjęcie zrobione w domu
    zapisz(_zakopane_i_opoczno((50.0, 19.9)))
    assert wyprawy.rozdziel_domem(tmp_path) == [] and len(_trips(tmp_path)) == 1
    assert len(wyprawy.rozdziel_domem(tmp_path, [("2021-06-18T08:00:00", *DOM)])) == 1


def test_nowe_wyprawy_z_osi_czasu_tez_dzieli_noc_w_domu():
    def g(d, h, p):
        return {"type": "place", "startTime": f"2026-05-{d:02}T{h:02}:00:00+02:00", "endTime": f"2026-05-{d:02}T{h:02}:40:00+02:00", "date": f"2026-05-{d:02}", "lat": p[0], "lon": p[1]}
    zak, opo = (49.29, 19.95), (51.38, 20.29)
    a, b = [g(1, h, zak) for h in (9, 12, 15)] + [g(2, h, zak) for h in (9, 12)], [g(3, h, opo) for h in (15, 17, 19)] + [g(4, h, opo) for h in (9, 12)]
    assert [len(x) for x in wyprawy.wyprawy_z_zdarzen([*a, *b], DOM)] == [10]                          # nie wiadomo, gdzie była noc
    assert [len(x) for x in wyprawy.wyprawy_z_zdarzen([*a, g(2, 20, DOM), *b], DOM)] == [5, 5]


def test_podzial_na_danych_z_dawnego_importu(tmp_path):
    """Raport 1.72.3: żadna wyprawa się nie rozdzieliła, bo dawny import nie zapisuje domu i inaczej nazywa pola."""
    d = podroze.folder_danych(tmp_path)
    d.mkdir(parents=True)
    dom_foto = [(f"2021-05-{i:02}T18:00:00", *DOM) for i in range(1, 25)]

    def stary(koniec=DOM):
        t = _zakopane_i_opoczno(koniec)
        for x in t["days"]:
            for e in x["events"]:
                e["start"], e["end"] = e.pop("startTime"), e.pop("endTime")
                if e["type"] == "activity":
                    a, b = e.pop("startCoords"), e.pop("endCoords")
                    e.update(startLat=a[0], startLon=a[1])
                    if koniec:
                        e.update(endLat=b[0], endLon=b[1])
        return t

    def podziel(t, zdj=dom_foto, **k):
        (d / "sample-trips.json").write_text(json.dumps({"trips": [t], **k}), encoding="utf-8")
        wyprawy.rozdziel_domem(tmp_path, zdj)
        return sorted((x["title"], x["startDate"], x["endDate"]) for x in _trips(tmp_path))
    dwie = [("Opoczno (Czerwiec 2021)", "2021-06-18", "2021-06-20"), ("Tatry i Zakopane (Czerwiec 2021)", "2021-06-13", "2021-06-17")]
    assert podziel(stary()) == dwie                       # dom ustalony ze zdjęć
    assert podziel(stary(None)) == dwie                   # przejazd bez celu: 145 km z Tatr zgadza się z drogą do domu
    assert len(podziel(stary(), [])) == 1                 # nie wiadomo, gdzie dom: bez zgadywania


def test_nazwa_bez_slowa_gmina(tmp_path):
    d = podroze.folder_danych(tmp_path)
    d.mkdir(parents=True)
    t = _w("g", "gmina Opoczno (Maj 2024)", [("gmina Opoczno", 51.38, 20.29)])
    (d / "sample-trips.json").write_text(json.dumps({"trips": [t, {**t, "id": "h", "wlasnyTytul": t["title"]}]}), encoding="utf-8")
    wyprawy.popraw_tytuly(tmp_path)
    assert [x["title"] for x in _trips(tmp_path)] == ["Opoczno (Maj 2024)", "gmina Opoczno (Maj 2024)"]


def test_cudze_zdjecie_w_domu_nie_rozcina_wyprawy():
    def m(d, h, p, ile=1):
        return {"type": "place", "startTime": f"2026-05-{d:02}T{h:02}:00:00", "endTime": f"2026-05-{d:02}T{h + ile:02}:00:00", "lat": p[0], "lon": p[1]}
    z, r = (49.29, 19.95), (41.9, 12.5)
    foto = [(wyprawy._czas("2026-05-03T01:00:00"),) * 2]
    for miejsce in (z, r):
        g = [m(d, h, miejsce) for d in (1, 2) for h in (9, 15, 20)] + [m(d, h, miejsce) for d in (3, 4) for h in (9, 15, 20)]
        assert len(wyprawy.podziel_domem(g, DOM, foto)) == 1
    dwa = [m(d, h, z) for d in (1, 2) for h in (9, 14)] + [m(d, h, (51.38, 20.29)) for d in (3, 4) for h in (15, 19)]
    assert len(wyprawy.podziel_domem(dwa, DOM, foto)) == 2


def test_tysiace_brakujacych_folderow_nie_zatrzymuja_programu(tmp_path, monkeypatch):
    """Raport 1.72.3: library-counts 145 s, bo każdy plik był porównywany z każdym brakującym folderem."""
    import time
    monkeypatch.setattr(zdjecia_wypraw, "_foldery", {})
    monkeypatch.setattr(zdjecia_wypraw, "_bez_korzenia", {f"Z:\\U\\{i}": time.time() for i in range(5000)})
    t0 = time.time()
    assert all(zdjecia_wypraw.stan_pliku(f"Z:\\U\\{i % 5000}\\p{i % 7}\\{i}.jpg", True) == "brak" for i in range(60000))
    assert zdjecia_wypraw.stan_pliku("Z:\\U\\50001\\a.jpg", True) == "jest" and time.time() - t0 < 5      # podobna nazwa to inny folder


def test_stare_foldery_z_innego_dysku_nie_zuzywaja_prob(monkeypatch):
    """Raport 1.72.3: 94 wpisy z C: były najstarsze i zużyły wszystkie próby, zanim doszło do biblioteki z Z:."""
    monkeypatch.setattr(zdjecia_wypraw, "_nowe_miejsca", {})
    cel = "\\\\nas\\photo\\Uporządkowane\\Zdjęcia\\Czerwiec\\a.jpg"
    monkeypatch.setattr(zdjecia_wypraw.os.path, "isfile", lambda p: p == cel)
    zdjecia_wypraw._szukaj_biblioteki([f"C:\\Users\\X\\Nowy folder ({i})\\{i}.jpg" for i in range(90)] + ["Z:\\Uporządkowane\\Zdjęcia\\Czerwiec\\a.jpg"],
                                      ["U:\\Uporządkowane", "\\\\nas\\homes\\ala\\Photos"])
    assert zdjecia_wypraw.nowy_adres("Z:\\Uporządkowane\\Zdjęcia\\2021\\b.jpg") == "\\\\nas\\photo\\Uporządkowane\\Zdjęcia\\2021\\b.jpg"


def test_raport_mowi_czy_praca_w_tle_sie_skonczyla(tmp_path):
    from katalogator import aplikacja
    srv, _u, s = aplikacja.uruchom_serwer(tmp_path / "dane")
    try:
        t = s.raport_diagnostyczny()
        assert "Program działa od" in t and "pliki wypraw:" in t
    finally:
        srv.server_close()


def test_zapis_twarzy_nie_buduje_listy_zdjec_od_nowa(tmp_path, monkeypatch):
    """Raport z 1.74.0: przegląd twarzy zapisuje do tej samej bazy po każdym zdjęciu, a Podróże brały to za zmianę zdjęć."""
    import os
    from types import SimpleNamespace

    from katalogator import twarze
    baza = tmp_path / "p.db"
    db = twarze.otworz_baze(baza)
    db.execute("INSERT INTO pliki (korzen, wzgledna, rozmiar, mtime, rozszerzenie, skan, sciezka, rodzaj, data) VALUES ('b', '', 1, 1, '.jpg', 1, ?, 'zdjecie', '2026-10-05 10:00:00')", (str(tmp_path / "a.jpg"),))
    db.commit()
    s = SimpleNamespace(katalog=tmp_path, przegladarka=SimpleNamespace(baza=baza), projekty=SimpleNamespace(skrot=lambda: []), podroze_korzenie=lambda: [str(tmp_path)])
    zdjecia_wypraw._indeks.clear()
    przebiegi = []
    monkeypatch.setattr(zdjecia_wypraw, "_sprawdz_pliki", lambda *a: przebiegi.append(1))
    pierwsza = zdjecia_wypraw.wszystkie(s)
    assert len(pierwsza) == 1
    db.execute("INSERT INTO g_twarze_pliki VALUES ('a', 1, 0)"); db.commit()
    os.utime(baza, (1, 1))
    assert zdjecia_wypraw.wszystkie(s) is pierwsza
    db.execute("INSERT INTO pliki (korzen, wzgledna, rozmiar, mtime, rozszerzenie, skan, sciezka, rodzaj, data) VALUES ('b', '', 1, 1, '.jpg', 1, ?, 'zdjecie', '2026-10-06 10:00:00')", (str(tmp_path / "b.jpg"),)); db.commit()
    os.utime(baza, (2, 2))
    monkeypatch.setattr(twarze, "stan", lambda b: {"trwa": True})
    assert zdjecia_wypraw.wszystkie(s) is pierwsza            # w trakcie przeglądu twarzy bazę czytamy najwyżej co 30 s
    monkeypatch.setattr(twarze, "stan", lambda b: {"trwa": False})
    assert len(zdjecia_wypraw.wszystkie(s)) == 2              # prawdziwa zmiana zdjęć: nowa lista
    db.close()
    zdjecia_wypraw._indeks.clear()
