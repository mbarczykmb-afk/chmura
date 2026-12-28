"""✈ Generator wypraw z osi czasu Google — dane wymyślone (żadnych danych osobistych)."""
import json
from datetime import datetime, timedelta, timezone

from katalogator import podroze, wyprawy

DOM = (52.2297, 21.0122)   # Warszawa


def _wizyta(t0, godz, c, typ=None):
    t1 = t0 + timedelta(hours=godz)
    return {"startTime": t0.isoformat(), "endTime": t1.isoformat(),
            "visit": {"topCandidate": {"placeLocation": {"latLng": f"{c[0]}°, {c[1]}°"}, **({"semanticType": typ} if typ else {})}}}


def _ruch(t0, godz, a, b, typ, m):
    return {"startTime": t0.isoformat(), "endTime": (t0 + timedelta(hours=godz)).isoformat(),
            "activity": {"start": {"latLng": f"{a[0]}°, {a[1]}°"}, "end": {"latLng": f"{b[0]}°, {b[1]}°"},
                         "distanceMeters": m, "topCandidate": {"type": typ}},
            "timelinePath": [{"point": f"{a[0]}°, {a[1]}°"}, {"point": f"{b[0]}°, {b[1]}°"}]}


def _os_czasu():
    t = datetime(2025, 8, 1, 8, tzinfo=timezone.utc)
    zak, rzym = (49.2992, 19.9496), (41.9028, 12.4964)
    seg = [_wizyta(t - timedelta(days=d), 10, DOM, "HOME") for d in range(1, 6)]
    seg += [_ruch(t, 4, DOM, zak, "IN_PASSENGER_VEHICLE", 300000)]
    seg += [_wizyta(t + timedelta(hours=5 + 6 * i), 4, (zak[0] + i * 0.01, zak[1]), None) for i in range(6)]
    seg += [_ruch(t + timedelta(days=2), 2, zak, (49.25, 19.98), "WALKING", 8000)]
    t2 = datetime(2025, 10, 10, 6, tzinfo=timezone.utc)
    seg += [_ruch(t2, 2, DOM, rzym, "FLYING", 1300000), _wizyta(t2 + timedelta(hours=3), 8, rzym)]
    seg += [_wizyta(t2 + timedelta(days=1), 8, (rzym[0] + 0.01, rzym[1] + 0.01))]
    seg += [_wizyta(datetime(2025, 6, 1, 8, tzinfo=timezone.utc), 5, (52.4, 16.9))]   # Poznań ~280 km, ale 1 wpis — to nie wyprawa
    return {"semanticSegments": seg}


def test_dom_wyprawy_nazwy_i_dni(tmp_path):
    p = tmp_path / "Timeline.json"
    p.write_text(json.dumps(_os_czasu()), encoding="utf-8")
    zd = wyprawy.zdarzenia(wyprawy.wczytaj(str(p)))
    dom = wyprawy.wykryj_dom(zd)
    assert wyprawy.odl_km(dom, DOM) < 1
    w = wyprawy.zbuduj(wyprawy.wyprawy_z_zdarzen(zd, dom), dom, {})
    assert [x["startDate"] for x in w] == ["2025-10-10", "2025-08-01"]               # najnowsza pierwsza, Poznań pominięty
    rzym, tatry = w
    assert rzym["icon"] == "🇮🇹" and "Włochy" in rzym["destination"] and rzym["title"].endswith("(Październik 2025)")
    assert rzym["totalKmFlight"] == 1300 and rzym["durationDays"] == 2
    assert "Zakopane" in tatry["destination"] and tatry["title"].endswith("(Sierpień 2025)")
    assert tatry["totalKmWalk"] == 8.0 and tatry["totalKmDrive"] == 300.0
    assert tatry["days"][0]["dayNumber"] == 1 and tatry["days"][0]["path"] and tatry["days"][0]["events"]
    assert all(set(d) >= {"date", "events", "path", "mountainTracks"} for d in tatry["days"])


def test_zapis_zachowuje_dopiski_i_robi_kopie(tmp_path):
    p = tmp_path / "Timeline.json"
    p.write_text(json.dumps(_os_czasu()), encoding="utf-8")
    d = podroze.folder_danych(tmp_path / "dane")
    d.mkdir(parents=True)
    (d / "sample-trips.json").write_text(json.dumps({"trips": [{"startDate": "2025-08-01", "photos": [{"id": "x"}],
                                                                "bookings": ["rezerwacja"], "title": "stary"}]}), encoding="utf-8")
    wyn = wyprawy.generuj(tmp_path / "dane", str(p))
    assert wyn["wyprawy"] == 2
    dane = json.loads((d / "sample-trips.json").read_text(encoding="utf-8"))
    tatry = next(t for t in dane["trips"] if t["startDate"] == "2025-08-01")
    assert tatry["photos"] == [{"id": "x"}] and tatry["bookings"] == ["rezerwacja"] and tatry["title"] != "stary"
    assert (d / "sample-trips.json.poprzedni").is_file()


def test_zly_plik_i_formaty_wspolrzednych(tmp_path):
    import pytest
    (tmp_path / "x.json").write_text('{"cos": 1}', encoding="utf-8")
    with pytest.raises(ValueError, match="semanticSegments"):
        wyprawy.wczytaj(str(tmp_path / "x.json"))
    assert wyprawy.wsp("geo:50.5,19.5") == (50.5, 19.5) and wyprawy.wsp({"latitudeE7": 505000000, "longitudeE7": 195000000}) == (50.5, 19.5)
    assert wyprawy.wsp("200°, 10°") is None and wyprawy.wsp(None) is None


def test_opis_osm():
    w = wyprawy.opisz_osm({"type": "hotel", "name": "Hotel Tatry", "address": {"town": "Zakopane", "country": "Polska"}})
    assert w == {"name": "Hotel Tatry (Zakopane)", "city": "Zakopane", "country": "Polska", "category": "lodging", "icon": "🏨"}


def test_generowanie_przez_api(tmp_path):
    import threading
    import time
    import urllib.request
    from katalogator import aktualizacje, aplikacja
    p = tmp_path / "Timeline.json"
    p.write_text(json.dumps(_os_czasu()), encoding="utf-8")
    (tmp_path / "dane").mkdir()
    aktualizacje.zapisz_ustawienia(tmp_path / "dane", powitanie_widziane=True)
    serwer, url, stan = aplikacja.uruchom_serwer(tmp_path / "dane")
    threading.Thread(target=serwer.serve_forever, daemon=True).start()
    try:
        w = stan.podroze_akcja({"akcja": "generuj", "plik": str(tmp_path / "brak.json")})
        assert "Nie ma takiego pliku" in w["blad"]
        assert stan.podroze_akcja({"akcja": "generuj", "plik": str(p)})["ma_dane"] in (True, False)
        for _ in range(100):
            if not stan.podroze_info()["import"]["trwa"]:
                break
            time.sleep(0.05)
        info = stan.podroze_info()
        assert info["ma_dane"] and info["wyprawy"] == 2 and "Gotowe" in info["import"]["komunikat"], info["import"]
    finally:
        serwer.shutdown()


def _zdjecia(d0, dni, c, na_dzien=6):
    return [((d0 + timedelta(days=d, minutes=40 * i)).strftime("%Y-%m-%dT%H:%M:%S"), c[0] + i * 0.02, c[1]) for d in range(dni) for i in range(na_dzien)]


def test_brakujace_wyprawy_ze_zdjec_i_nowszej_osi(tmp_path):
    kat = tmp_path / "dane"
    p = tmp_path / "Timeline.json"
    p.write_text(json.dumps(_os_czasu()), encoding="utf-8")
    wyprawy.generuj(kat, str(p))
    plik = podroze.folder_danych(kat) / "sample-trips.json"
    dane = json.loads(plik.read_text(encoding="utf-8"))
    dane["trips"][0]["bookings"] = ["x"]
    plik.write_text(json.dumps(dane), encoding="utf-8")
    funchal = (32.65, -16.91)
    zdj = [z for d in range(0, 60, 3) for z in _zdjecia(datetime(2025, 11, 1, 12) + timedelta(days=d - 60), 1, DOM, 2)]      # codzienność w domu
    zdj += _zdjecia(datetime(2025, 12, 14, 9), 7, funchal) + _zdjecia(datetime(2025, 10, 10, 9), 2, (41.9, 12.49))             # Madera brakuje, Rzym już jest
    zdj += _zdjecia(datetime(2025, 11, 20, 9), 1, (54.35, 18.65), 3) + [(None, 1.0, 1.0), ("2025-12-24T10:00:00", None, None)]  # trzy zdjęcia z trasy
    w = wyprawy.brakujace(kat, zdj)
    assert [(x["tytul"], x["od"], x["do"], x["zrodlo"], x["zdjec"]) for x in w["brakujace"]] == [("Madera (Grudzień 2025)", "2025-12-14", "2025-12-20", "zdjecia", 42)]
    assert len(json.loads(plik.read_text(encoding="utf-8"))["trips"]) == 2                                   # samo szukanie nic nie zmienia
    assert wyprawy.dodaj(kat, ["zmyślone"]).get("blad")
    assert wyprawy.dodaj(kat, [w["brakujace"][0]["id"]]) == {"dodano": 1}
    trips = json.loads(plik.read_text(encoding="utf-8"))["trips"]
    assert [t["startDate"] for t in trips] == ["2025-12-14", "2025-10-10", "2025-08-01"] and trips[1]["bookings"] == ["x"]
    assert trips[0]["days"][0]["path"] and trips[0]["durationDays"] == 7 and wyprawy.brakujace(kat, zdj)["brakujace"] == []

    # później przychodzi nowszy eksport osi czasu: dokładniejsza wyprawa zastępuje tę ze zdjęć, dopiski zostają
    trips[0]["photos"] = [{"id": "f"}]
    plik.write_text(json.dumps({**dane, "trips": trips}), encoding="utf-8")
    t = datetime(2025, 12, 14, 6, tzinfo=timezone.utc)
    nowsza = _os_czasu()["semanticSegments"] + [_ruch(t, 5, DOM, funchal, "FLYING", 3600000)] + [_wizyta(t + timedelta(days=i, hours=6), 5, funchal) for i in range(7)]
    p.write_text(json.dumps({"semanticSegments": nowsza}), encoding="utf-8")
    w = wyprawy.brakujace(kat, zdj, str(p))
    assert [(x["od"], x["zrodlo"]) for x in w["brakujace"]] == [("2025-12-14", "os-czasu")] and "2025-12-20" in w["uwagi"][0]
    wyprawy.dodaj(kat, [w["brakujace"][0]["id"]])
    trips = json.loads(plik.read_text(encoding="utf-8"))["trips"]
    assert len(trips) == 3 and trips[0]["photos"] == [{"id": "f"}] and trips[0]["totalKmFlight"] == 3600

    # plik obejmujący tylko lato nie kasuje jesieni ani zimy
    p.write_text(json.dumps({"semanticSegments": _os_czasu()["semanticSegments"][:13]}), encoding="utf-8")
    wyprawy.generuj(kat, str(p))
    assert [t["startDate"] for t in json.loads(plik.read_text(encoding="utf-8"))["trips"]] == ["2025-12-14", "2025-10-10", "2025-08-01"]


def test_ta_sama_wyprawa_czy_dwie():
    def w(a, b):
        return {"startDate": a, "endDate": b}
    assert wyprawy._nachodzi(w("2025-12-14", "2025-12-20"), w("2025-12-15", "2025-12-19"))
    assert not wyprawy._nachodzi(w("2025-12-14", "2025-12-20"), w("2025-12-20", "2025-12-27"))      # powrót i wyjazd tego samego dnia
    assert wyprawy._nachodzi(w("2025-12-14", "2025-12-20"), w("2025-12-20", "2025-12-20"))


def test_os_czasu_wyslana_z_telefonu(tmp_path):
    import io
    d = json.dumps(_os_czasu()).encode()
    w = wyprawy.przyjmij_os_czasu(tmp_path, [], io.BytesIO(d), len(d))
    assert w["dodano"] == 2 and any("2025-08" in t for t in w["tytuly"]), w
    assert wyprawy.przyjmij_os_czasu(tmp_path, [], io.BytesIO(d), len(d))["dodano"] == 0   # drugi raz nic nowego
    for zle in (b"{}", b"to nie json", b'{"semanticSegments": []}'):
        assert "blad" in wyprawy.przyjmij_os_czasu(tmp_path, [], io.BytesIO(zle), len(zle)), zle
    assert not list((tmp_path / "podroze").glob("*.part"))
