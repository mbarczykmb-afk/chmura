"""Kto był na wyprawie, najlepsze zdjęcia, film i wyprawa w jednym pliku."""
import json
import random
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image, ImageDraw, ImageFilter

from katalogator import dodatki, filmy, podroze, skaner, twarze, wspomnienia, zdjecia_wypraw


def _foto(f: Path, nr: int, rozmyte=False):
    r = random.Random(nr)
    im = Image.new("RGB", (640, 480), tuple(r.randrange(80, 200) for _ in "abc"))
    d = ImageDraw.Draw(im)
    for _ in range(40):
        x, y = r.randrange(640), r.randrange(480)
        d.rectangle([x, y, x + r.randrange(20, 160), y + r.randrange(20, 120)], fill=tuple(r.randrange(256) for _ in "abc"))
    (im.filter(ImageFilter.GaussianBlur(14)) if rozmyte else im).save(f, quality=92)


@pytest.fixture
def stan(tmp_path, monkeypatch):
    monkeypatch.setattr(wspomnienia, "_kafelek", lambda *a: None)
    monkeypatch.setattr(wspomnienia, "_NAJ", {})
    zdjecia_wypraw._indeks.clear()
    zdjecia_wypraw._trasy.clear()
    k = tmp_path / "zdj"
    k.mkdir()
    db = skaner.otworz_baze(tmp_path / "p.db")
    twarze.przygotuj(db)
    nr = {}
    for d in (1, 2, 3):
        for i in range(8):
            f = k / f"z{d}{i}.jpg"
            _foto(f, d * 10 + i, rozmyte=i == 3)
            rid = skaner.dodaj_plik(db, str(f), str(k))
            db.execute("UPDATE pliki SET data=?, lat=?, lon=2.9, rodzaj='zdjecie' WHERE rowid=?", (f"2025-06-0{d}T{9 + i:02}:00:00", 39.7 + d / 50, rid))
            nr[f.name] = str(f)
    (k / "kopia.jpg").write_bytes((k / "z10.jpg").read_bytes())       # drugi raz to samo ujęcie, dwie godziny później
    rid = skaner.dodaj_plik(db, str(k / "kopia.jpg"), str(k))
    db.execute("UPDATE pliki SET data='2025-06-01T17:30:00', lat=39.7, lon=2.9, rodzaj='zdjecie' WHERE rowid=?", (rid,))
    for nazwa, ukryta, pliki in (("Anna", 0, ["z10.jpg", "z11.jpg", "z20.jpg"]), ("Jan", 0, ["z10.jpg"]), ("", 0, ["z12.jpg"]), ("Obcy", 1, ["z13.jpg"])):
        o = db.execute("INSERT INTO g_osoby(nazwa, ukryta) VALUES (?,?)", (nazwa, ukryta)).lastrowid
        for j, p in enumerate(pliki):
            t = db.execute("INSERT INTO g_twarze(sciezka,x,y,w,h,wynik,wektor,miniatura,osoba) VALUES (?,0,0,1,1,1,x'00',?,?)", (nr[p], f"{nazwa}{j}".encode(), o)).lastrowid
            db.execute("INSERT INTO g_twarze_przod(id, przod) VALUES (?,?)", (t, 0.9 if j == 1 else 0.3))
    db.commit()
    db.close()
    f = podroze.folder_danych(tmp_path)
    f.mkdir(parents=True)
    dni = [{"date": f"2025-06-0{d}", "path": [[39.7 + d / 50 + j / 900, 2.9 + j / 700] for j in range(30)], "walkDistanceKm": 5, "events": [{"type": "place", "name": "<b>Plaża</b>", "lat": 39.7, "lon": 2.9}]} for d in (1, 2, 3)]
    dni[0]["path"].insert(0, [52.2, 21.0])       # dojazd z domu
    (f / "sample-trips.json").write_text(json.dumps({"trips": [{"id": "a", "title": "Wyspa (czerwiec 2025)", "startDate": "2025-06-01", "endDate": "2025-06-03", "days": dni}]}), encoding="utf-8")
    return SimpleNamespace(katalog=tmp_path, przegladarka=SimpleNamespace(baza=str(tmp_path / "p.db")), podroze_korzenie=list, projekty=SimpleNamespace(skrot=list),
                           podroze_ukryte=set, ustawienia={"cel": str(tmp_path)}, zdj=nr)


def _czekaj(f):
    for _ in range(600):
        w = f()
        if not w.get("trwa"):
            return w
        time.sleep(0.05)
    raise AssertionError("za długo")


def test_kto_byl_na_wyprawie(stan):
    o = zdjecia_wypraw.liczniki(stan)["a"]["osoby"]
    assert [(x["nazwa"], x["n"]) for x in o] == [("Anna", 3), ("Jan", 1)]       # bez imienia i ukryte osoby nie wychodzą na kartę
    id_ = int(o[0]["twarz"].split("id=")[1])
    assert wspomnienia.twarz(stan, id_, "") == b"Anna1"                         # twarz najbardziej na wprost
    assert wspomnienia.twarz(stan, id_, "", {stan.zdj["z11.jpg"]}) is None
    db = skaner.otworz_baze(stan.przegladarka.baza)
    obca = [r[0] for r in db.execute("SELECT t.id FROM g_twarze t JOIN g_osoby o ON o.id=t.osoba WHERE o.nazwa='' OR o.ukryta=1")]
    db.close()
    assert len(obca) == 2 and all(wspomnienia.twarz(stan, i, "") is None for i in obca)
    bez = zdjecia_wypraw.liczniki(stan, {stan.zdj["z10.jpg"]})["a"]["osoby"]
    assert [(x["nazwa"], x["n"]) for x in bez] == [("Anna", 2)]                 # telefon nie liczy ukrytych zdjęć


def test_najlepsze_zdjecia(stan):
    ukryte = {stan.zdj["z21.jpg"]}
    w = _czekaj(lambda: wspomnienia.najlepsze_w_tle(stan, "a", 12, ukryte))["zdjecia"]
    n = [z["name"] for z in w]
    assert len(n) == 12 and [z["timestamp"] for z in w] == sorted(z["timestamp"] for z in w)
    assert not {"z13.jpg", "z23.jpg", "z33.jpg", "z21.jpg"} & set(n)            # rozmyte i ukryte odpadają
    assert not {"z10.jpg", "kopia.jpg"} <= set(n) and {"z10.jpg", "kopia.jpg"} & set(n)      # to samo ujęcie tylko raz
    assert all(sum(x.startswith(f"z{d}") for x in n) >= 3 for d in "123")       # każdy dzień ma swoje zdjęcia
    assert wspomnienia.najlepsze(stan, "nie-ma", 12) == []


def test_wyprawa_w_jednym_pliku(stan):
    ukryte = {stan.zdj["z11.jpg"]}
    w = _czekaj(lambda: wspomnienia.strona_w_tle(stan, "a", ukryte))
    s = podroze.odpowiedz_get(stan.katalog, "api/library-offline", {"plik": [w["klucz"]]}, [], None, stan)
    t = s[1].decode()
    assert s[0] == "bajty" and w["tytul"] == "Wyspa" and w["kiedy"] == "1–3 czerwca 2025" and "<b>Plaża" not in t and "&lt;b&gt;Plaża" in t
    assert "http://" not in t and "https://" not in t and t.count('class="mapa"') == 4 and t.rstrip().endswith("</html>")
    for zly in ("../../p", "", "0" * 40):
        assert podroze.odpowiedz_get(stan.katalog, "api/library-offline", {"plik": [zly or "x"]}, [], None, stan) == ("brak",)
    assert "error" in _czekaj(lambda: wspomnienia.strona_w_tle(stan, "nie-ma"))


def test_trasa_bez_dojazdu_i_daty(stan):
    d = wspomnienia.trasa(wspomnienia.wyprawa(stan, "a"))
    assert len(d) == 3 and max(q[0] for _, p in d for q in p) < 41 and wspomnienia.trasa({"days": []}) == []
    assert wspomnienia.okres("2025-06-30", "2025-07-02") == "30 czerwca – 2 lipca 2025"
    assert wspomnienia.okres("2025-12-30", "2026-01-02") == "30 grudnia 2025 – 2 stycznia 2026"


@pytest.mark.skipif(not filmy.ffmpeg(), reason="brak ffmpeg")
def test_film_z_wyprawy(stan):
    wyb = [f"lib{z[4]}{z[5]}" for z in zdjecia_wypraw.wszystkie(stan)[:3]]
    assert wspomnienia.film(stan, "a", 2, wybrane=wyb)["ok"]
    for _ in range(1200):
        z = dodatki.zadanie()
        if not z["trwa"]:
            break
        time.sleep(0.05)
    assert not z["blad"] and z["wynik"]["plik"] == "Wyspa 2025.mp4" and z["wynik"]["zdjec"] == 5      # tytuł, mapa i trzy zdjęcia
    i = filmy.informacje(dodatki.gotowy(z["wynik"]["klucz"]))
    assert i["szer"] == 1920 and 15 < i["czas"] < 19
    assert "blad" in wspomnienia.film(stan, "nie-ma")
