"""🥾 Wycieczki: sieć dróg, propozycje, rysowanie, pliki dla zegarka — bez internetu (wymyślona siatka ulic)."""
import json
import math
import os
import struct
import threading
import time
import urllib.error
import urllib.request

import pytest

from katalogator import garmin, trasy

LAT, LON = 50.0, 20.0
KROK = 0.002                 # ok. 222 m na północ, 143 m na wschód


def osm(n=40):
    """Siatka: co 5. ulica asfaltowa, reszta ścieżki; jedna droga prywatna, jeden chodnik bez połączenia z resztą."""
    def w(i, j):
        return (i + 100) * 1000 + j + 100
    wezly = {w(i, j): (LAT + i * KROK, LON + j * KROK) for i in range(-n, n + 1) for j in range(-n, n + 1)}
    drogi = []
    for k in range(-n, n + 1):
        t = {"highway": "residential", "surface": "asphalt"} if k % 5 == 0 else {"highway": "path"}
        drogi.append((1000 + k, [w(k, j) for j in range(-n, n + 1)], t))
        drogi.append((2000 + k, [w(i, k) for i in range(-n, n + 1)], t))
    wezly |= {9_000_001: (LAT + .0005, LON + .0007), 9_000_002: (LAT + .0006, LON + .0009)}
    drogi.append((9000, [9_000_001, 9_000_002], {"highway": "footway"}))
    return drogi, wezly


@pytest.fixture
def siec(monkeypatch, tmp_path):
    drogi, wezly = osm()
    pytania = []

    def overpass(pyt):
        pytania.append(pyt)
        return {"elements": [{"type": "way", "id": i, "nodes": n, "tags": t} for i, n, t in drogi] + [{"type": "count"}]
                + [{"type": "node", "id": i, "lat": p[0], "lon": p[1]} for i, p in wezly.items()]
                + [{"type": "way", "id": 1001}, {"type": "count"}, {"type": "way", "id": 1005}]}
    monkeypatch.setattr(trasy, "_overpass", overpass)
    monkeypatch.setattr(trasy, "_SIECI", {})
    monkeypatch.setattr(trasy, "wysokosc", lambda k, la, lo: 300 + 50 * math.sin((la - LAT) * 400))
    return tmp_path, pytania


def test_petla_ma_zadana_dlugosc_i_nie_wraca_ta_sama_droga(siec):
    kat, pytania = siec
    w = trasy.zaproponuj(kat, "bieg", LAT, LON, 8)
    assert 2 <= len(w["trasy"]) <= 4 and len({t["nazwa"] for t in w["trasy"]}) == len(w["trasy"])
    for t in w["trasy"]:
        assert abs(t["dl"] - 8000) < 900 and t["powtorki"] < .1
        assert t["punkty"][0] == t["punkty"][-1] and len(t["odcinki"]) == len(t["punkty"]) - 1
        for i, o in enumerate(t["odcinki"]):        # odcinki stykają się w punktach trasy
            assert o[0][:2] == t["punkty"][i] and o[-1][:2] == t["punkty"][i + 1]
        assert t["w_gore"] > 0 and t["czas"] > 8000 / 10000 * 3600 * .8
        assert abs(sum(t["nawierzchnie"].values()) - 1) < .01
    assert len(pytania) == 1
    trasy._SIECI.clear()
    trasy.zaproponuj(kat, "bieg", LAT, LON, 8)
    assert len(pytania) == 1                        # drogi są już na dysku
    inne = trasy.zaproponuj(kat, "bieg", LAT, LON, 8, 1)["trasy"]
    assert inne[0]["odcinki"] != w["trasy"][0]["odcinki"]


def test_tam_i_z_powrotem_oraz_bledy(siec):
    kat, _ = siec
    t = trasy.zaproponuj(kat, "spacer", LAT, LON, 4, powrot=True)["trasy"][0]
    l = [q[:2] for q in trasy.linia_trasy(t)]
    assert l == l[::-1] and abs(t["dl"] - 4000) < 700
    with pytest.raises(trasy.BladTrasy, match="aktywno"):
        trasy.zaproponuj(kat, "pływanie", LAT, LON, 4)
    with pytest.raises(trasy.BladTrasy):            # środek morza: brak dróg
        trasy.zaproponuj(kat, "spacer", 10, 10, 4)


def test_odcinek_trzyma_sie_drog_i_pomija_odciety_chodnik(siec):
    kat, _ = siec
    o = trasy.odcinek(kat, "spacer", (LAT + .0005, LON + .0008), (LAT + .0101, LON + .0101))["linia"]
    assert abs(o[0][0] - LAT) < 1e-5 or abs(o[0][1] - LON) < 1e-5       # nie na chodniku bez połączenia
    assert all(min(abs((q[0] - LAT) / KROK % 1), abs(1 - (q[0] - LAT) / KROK % 1)) < .01 or min(abs((q[1] - LON) / KROK % 1), abs(1 - (q[1] - LON) / KROK % 1)) < .01 for q in o)
    assert trasy.odcinek(kat, "spacer", (LAT, LON), (LAT, LON))["linia"][0][:2] == [LAT, LON]


def test_wagi_i_zakazy():
    w = trasy.waga
    assert w("bieg", {"highway": "path"}) and w("szosa", {"highway": "path"}) is None
    assert w("bieg", {"highway": "residential", "access": "private"}) is None
    assert w("bieg", {"highway": "residential", "access": "private", "foot": "yes"})
    assert w("bieg", {"highway": "motorway"}) is None and w("gravel", {"highway": "track", "bicycle": "no"}) is None
    assert w("wedrowka", {"highway": "path"}, 1) < w("wedrowka", {"highway": "path"})
    assert w("szosa", {"highway": "unclassified", "surface": "gravel"}) > 5 > w("szosa", {"highway": "unclassified"})
    assert w("wedrowka", {"highway": "path", "sac_scale": "alpine_hiking"}) is None
    assert w("bieg", {"highway": "secondary", "sidewalk": "both"}) < w("bieg", {"highway": "secondary"})
    k = trasy._kierunek
    assert k("gravel", {"oneway": "yes"}) == 1 and k("bieg", {"oneway": "yes"}) == 0 and k("gravel", {"oneway": "yes", "oneway:bicycle": "no"}) == 0


def test_zapytanie_ma_ramke_i_rodzaje_drog():
    q = trasy.zapytanie("rzadka", (50, 20, 50.25, 20.4))
    assert "(50.00000,20.00000,50.25000,20.40000)" in q and "secondary" in q and "footway" not in q and q.count("out count") == 2


def odczytaj_fit(b: bytes):
    """Mały czytnik FIT: [(numer komunikatu, {pole: wartość})] i kontrola sum."""
    dl = struct.unpack_from("<I", b, 4)[0]
    assert b[8:12] == b".FIT" and len(b) == 14 + dl + 2
    assert garmin._crc(b[:12]) == struct.unpack_from("<H", b, 12)[0] and garmin._crc(b[:-2]) == struct.unpack("<H", b[-2:])[0]
    i, df, w = 14, {}, []
    fm = {0: "B", 2: "B", 0x84: "H", 0x85: "i", 0x86: "I", 0x8C: "I"}
    while i < 14 + dl:
        n = b[i]
        i += 1
        if n & 0x40:
            nr, ile = struct.unpack_from("<HB", b, i + 2)
            df[n & 15] = (nr, [tuple(b[i + 5 + 3 * j:i + 8 + 3 * j]) for j in range(ile)])
            i += 5 + 3 * ile
            continue
        nr, pola = df[n]
        d = {}
        for p, r, t in pola:
            d[p] = b[i:i + r].split(b"\0")[0].decode() if t == 7 else struct.unpack_from("<" + fm[t], b, i)[0]
            i += r
        w.append((nr, d))
    return w


def test_plik_fit_i_gpx(siec):
    kat, _ = siec
    t = trasy.zaproponuj(kat, "trail", LAT, LON, 6)["trasy"][0]
    d = {"akt": "trail", "nazwa": "Żółta pętla & las", "punkty": t["punkty"], "odcinki": t["odcinki"], "kmh": 10}
    k = odczytaj_fit(garmin.fit(kat, d, 1_800_000_000))
    nr = [x[0] for x in k]
    assert nr[0] == 0 and k[0][1][0] == 6 and nr.count(31) == nr.count(19) == 1 and nr.count(21) == 2
    kurs, okr, rek, zak = k[1][1], k[2][1], [x[1] for x in k if x[0] == 20], [x[1] for x in k if x[0] == 32]
    assert kurs[4] == 1 and kurs[7] == 3 and kurs[5] == "Żółta pętla & las"
    assert abs(okr[9] / 100 - t["dl"]) < 2 and rek[-1][5] == okr[9] and okr[253] == rek[-1][253]
    assert abs(rek[0][0] * 180 / 2 ** 31 - LAT) < .003 and 245 < rek[0][2] / 5 - 500 < 355
    assert all(a[253] <= b[253] and a[5] <= b[5] for a, b in zip(rek, rek[1:]))
    assert zak and {z[5] for z in zak} <= {6, 7, 20, 22, 23} and all(z[6] for z in zak)
    g = garmin.gpx(kat, d).decode()
    assert "<name>Żółta pętla &amp; las</name>" in g and g.count("<trkpt") == len(rek) and "<ele>" in g
    assert garmin.plik(kat, d, "fit")[2] == "Zolta-petla-las.fit"


def test_zakrety_w_lewo_i_w_prawo():
    l = [[50, 20, 1, 0], [50.001, 20, 1, 1], [50.001, 20.002, 1, 1], [50.002, 20.002, 1, 0]]
    z = garmin.zakrety(l, trasy._droga_m(l))
    assert [(x["i"], x["nazwa"]) for x in z] == [(1, "W prawo"), (2, "W lewo")]


def test_moje_trasy_zapis_lista_usuniecie(siec):
    kat, _ = siec
    t = trasy.zaproponuj(kat, "bieg", LAT, LON, 5)["trasy"][0]
    dane = {"akt": "bieg", "nazwa": "  Rano   wokół ", "punkty": t["punkty"], "odcinki": t["odcinki"]}
    w = trasy.zapisz(kat, dane)
    assert w["moje"][0]["nazwa"] == "Rano wokół" and abs(w["moje"][0]["opis"]["dl"] - t["dl"]) < 2
    trasy.zapisz(kat, {**dane, "id": w["id"], "nazwa": "Inna"})
    assert [x["nazwa"] for x in trasy.lista(kat)] == ["Inna"] and trasy.wczytaj(kat, w["id"])["punkty"] == t["punkty"]
    for zle in ("../../x", "", "ABC"):
        with pytest.raises(trasy.BladTrasy):
            trasy.wczytaj(kat, zle)
    for zle in ({"punkty": []}, {"odcinki": []}, {"punkty": [[1, 2], ["x", 3]], "odcinki": [[[1, 2], [1, 3]]]}):
        with pytest.raises(trasy.BladTrasy):
            trasy.zapisz(kat, {**dane, **zle})
    assert trasy.usun(kat, w["id"]) == {"moje": []}


def test_kopiowanie_na_zegarek_dysk_i_mtp(siec, monkeypatch, tmp_path):
    kat, _ = siec
    t = {"akt": "bieg", "nazwa": "Kurs", "punkty": [[50, 20], [50.01, 20]], "odcinki": [[[50, 20, 0, 0], [50.01, 20, 0, 0]]]}
    monkeypatch.setattr(garmin, "mozna_usb", lambda: False)
    with pytest.raises(trasy.BladTrasy, match="Windows"):
        garmin.na_zegarek(kat, t)
    monkeypatch.setattr(garmin, "mozna_usb", lambda: True)
    zwykly, zegarek = tmp_path / "d", tmp_path / "e"
    (zwykly / "Garmin").mkdir(parents=True)         # folder „Garmin” na dysku z kopiami to nie zegarek
    (zegarek / "GARMIN").mkdir(parents=True)
    (zegarek / "GARMIN" / "GarminDevice.xml").write_text("<x/>", encoding="utf-8")
    monkeypatch.setattr(garmin, "_dyski", lambda: [zwykly, zegarek])
    assert garmin.na_zegarek(kat, t)["ok"] and (zegarek / "GARMIN" / "NewFiles" / "Kurs.fit").read_bytes()[8:12] == b".FIT"
    assert not (zwykly / "Garmin" / "NewFiles").exists()
    monkeypatch.setattr(garmin, "_dyski", lambda: [zwykly])
    monkeypatch.setattr(garmin, "_przez_mtp", lambda d, n: {"stan": "ok", "zegarek": "fenix 7"})
    assert garmin.na_zegarek(kat, t)["zegarek"] == "fenix 7"
    for stan, slowo in (("brak", "Nie widzę zegarka"), ("nie", "nie skopiował"), ("blad", "Garmin Connect")):
        monkeypatch.setattr(garmin, "_przez_mtp", lambda d, n, s=stan: {"stan": s})
        with pytest.raises(trasy.BladTrasy, match=slowo):
            garmin.na_zegarek(kat, t)


@pytest.mark.skipif(not garmin.mozna_usb(), reason="tylko Windows")
def test_skrypt_mtp_dziala_bez_zegarka():
    assert garmin._przez_mtp(b"x", "kurs.fit") == {"stan": "brak"}


def test_serwer_komputer_i_telefon(siec, monkeypatch, tmp_path):
    """Ta sama strona i dane na telefonie: dopiero po PIN-ie, a dom tylko za zgodą na Podróże."""
    from katalogator import aplikacja, galeria, pilot, slady
    monkeypatch.setattr(slady, "_dom", lambda k: (50.1, 20.1))
    serwer, url, stan = aplikacja.uruchom_serwer(tmp_path / "dane", port=0)
    threading.Thread(target=serwer.serve_forever, daemon=True).start()
    sg = galeria.SerwerGalerii(stan.galeria("biblioteka"), port=0, pin="2468", host="127.0.0.1", pilot=pilot.Pilot(stan, True), galerie=stan.galeria)
    sg.start()
    baza, token = url.split("/?")[0], url.split("t=")[1]
    tel = f"http://127.0.0.1:{sg.serwer.server_address[1] if hasattr(sg, 'serwer') else sg.port}"

    def zap(adres, dane=None, klucz=""):
        r = urllib.request.Request(adres, data=None if dane is None else json.dumps(dane).encode(), headers={"X-Token": klucz, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(r, timeout=30) as o:
                return o.status, o.read(), dict(o.headers)
        except urllib.error.HTTPError as e:
            return e.code, e.read(), {}
    try:
        assert zap(f"{baza}/api/trasy")[0] in (401, 403) and zap(f"{tel}/api/trasy")[0] == 401
        assert json.loads(zap(f"{baza}/api/trasy", klucz=token)[1])["dom"] == [50.1, 20.1]
        t = json.loads(zap(f"{tel}/api/g/zaloguj", {"pin": "2468"})[1])["t"]
        d = json.loads(zap(f"{tel}/api/trasy", klucz=t)[1])
        assert d["telefon"] and d["dom"] is None and "bieg" in d["aktywnosci"]
        w = json.loads(zap(f"{tel}/api/trasy/zaproponuj", {"akt": "bieg", "start": [LAT, LON], "km": 5}, t)[1])["trasy"][0]
        i = json.loads(zap(f"{tel}/api/trasy/zapisz", {"akt": "bieg", "nazwa": "Z telefonu", "punkty": w["punkty"], "odcinki": w["odcinki"]}, t)[1])["id"]
        assert json.loads(zap(f"{baza}/api/trasy", klucz=token)[1])["moje"][0]["nazwa"] == "Z telefonu"
        kod, plik, nagl = zap(f"{tel}/api/trasy/plik?id={i}&f=gpx", klucz=t)
        assert kod == 200 and b"<trkpt" in plik and 'filename="Z-telefonu.gpx"' in nagl["Content-Disposition"]
        kod, tresc, _ = zap(f"{baza}/api/trasy/zaproponuj", {"akt": "bieg"}, token)
        assert kod == 400 and "blad" in json.loads(tresc)
        assert zap(f"{tel}/ui/trasy/index.html")[0] == 200
    finally:
        sg.stop()
        serwer.shutdown()


@pytest.mark.skipif(not os.environ.get("KAT_SIEC"), reason="prawdziwe serwery map: tylko na żądanie (KAT_SIEC=1)")
@pytest.mark.parametrize("akt, km", [("spacer", 4), ("gravel", 20), ("szosa", 40)])
def test_prawdziwe_drogi_i_wysokosci(tmp_path, akt, km):
    trasy._SIECI.clear()
    t0 = time.time()
    w = trasy.zaproponuj(tmp_path, akt, 50.776, 15.755, km)["trasy"]
    kafel = trasy._wczytaj_kafel(next((tmp_path / "trasy-mapa").glob("*/*.json.gz")))
    print(f"\n{akt} {km} km: {time.time() - t0:.1f} s", [(t["nazwa"], t["dl"], t["w_gore"], t["powtorki"]) for t in w], "szlaki w kaflu:", sum(1 for d in kafel["d"] if d[3]))
    assert w and w[0]["jest"] and abs(w[0]["dl"] - km * 1000) < km * 200
