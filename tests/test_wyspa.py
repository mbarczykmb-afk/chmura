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

APKA = Path(__file__).parents[1] / "android-madera" / "app" / "src"


@pytest.mark.parametrize("w", madera.OBSZARY)
def test_te_same_dane_co_w_aplikacji_na_telefonie(w):
    for n in ("szlaki", "miejsca"):
        assert (wyspa.DANE / f"{w}-{n}.json").read_text(encoding="utf-8") == (APKA / w / "assets" / f"{n}.json").read_text(encoding="utf-8"), \
            f"Zmiana w {n}.json musi trafić i do aplikacji {w}, i do katalogator/dane/wyspy"
    d = wyspa.szlaki(w)
    assert len(d["pr"]) > 40 and all(madera.na_wyspie(*p, w) for s in d["pr"] for o in s["punkty"] for p in o)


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
    assert wyspa.wspolny(tmp_path, "majorka") == {"oznaczenia": {}, "plany": {"t": 0, "lista": []}}
    wyspa.scal(tmp_path, "majorka", {"plany": {"t": 7, "lista": [{"tytul": "x"}]}})
    assert wyspa.scal(tmp_path, "majorka", {"plany": {"t": 6, "lista": []}})["plany"]["lista"] == [{"tytul": "x"}]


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
        assert pyt(adres, zmiana)[0] == 401 and pyt(adres, zmiana, **t)[0] == 403                          # PIN, potem zgoda na komputerze
        stan.podroze_akcja({"madera_telefon": True})
        assert pyt(adres, zmiana, **t)[1]["oznaczenia"]["maj-t1"]["v"] is True
        assert pyt("/api/g/madera/stan?wyspa=kreta", zmiana, **t)[0] == 404 and pyt("/api/wyspa?w=majorka", **t)[0] == 403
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
