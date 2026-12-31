"""Dodatki 1.70: wznawiana wysyłka, kopia w bibliotece, linki z datą, zapisane szukania, papiery, filmy, reguły."""
import hashlib
import io
import os
import subprocess
import time

import pytest
from PIL import Image

from katalogator import dodatki, filmy, galeria, indeks, odzyskane, planista, reguly, skaner, wysylanie


@pytest.fixture
def bib(tmp_path, monkeypatch):
    k = tmp_path / "bib"
    k.mkdir()
    for i in range(4):
        e = Image.Exif()
        e[0x8769] = {0x9003: f"2025:06:{10 + i} 12:00:00"}
        Image.new("RGB", (300, 200), (40 * i, 90, 120)).save(k / f"IMG_{i}.jpg", exif=e, quality=70 + 5 * i)
    monkeypatch.setattr(odzyskane, "KATALOG", tmp_path)
    monkeypatch.setattr(dodatki, "KATALOG", tmp_path)
    monkeypatch.setattr(dodatki, "PO_ZMIANIE", None)
    db = skaner.otworz_baze(tmp_path / "k.db")
    skaner.skanuj(str(k), db, wypisz=lambda *_: None)
    db.close()
    return k, tmp_path / "k.db", galeria.Galeria(tmp_path / "k.db")


def czekaj():
    for _ in range(1200):
        z = dodatki.zadanie()
        if not z["trwa"]:
            return z
        time.sleep(.05)
    raise AssertionError("zadanie trwa za długo")


def test_wznawianie_wysylki(bib):
    k, baza, g = bib
    b = io.BytesIO()
    Image.effect_noise((900, 700), 60).convert("RGB").save(b, "JPEG", quality=95)
    d = b.getvalue()

    class Zerwane(io.BytesIO):
        def read(self, n=-1):
            return super().read(min(n, 50_000)) if self.tell() < 100_000 else b""
    with pytest.raises(ConnectionError):
        wysylanie.przyjmij(baza, str(k), "a.jpg", None, Zerwane(d), len(d), "1:5", 0, len(d))
    mam = wysylanie.ile_mam(str(k), "1:5")
    assert mam == 100_000
    assert wysylanie.przyjmij(baza, str(k), "a.jpg", None, io.BytesIO(d[7:]), len(d) - 7, "1:5", 7, len(d)) == {"mam": mam}   # zły początek
    w = wysylanie.przyjmij(baza, str(k), "a.jpg", None, io.BytesIO(d[mam:]), len(d) - mam, "1:5", mam, len(d))
    assert w["ok"] and w["sha"] == hashlib.sha1(d).hexdigest() and open(w["sciezka"], "rb").read() == d
    assert wysylanie.ile_mam(str(k), "1:5") == 0
    assert wysylanie.przyjmij(baza, str(k), "b.jpg", None, io.BytesIO(d), len(d), "2:5", 0, len(d))["juz_jest"]
    assert wysylanie.jest_kopia([baza], len(d), w["sha"]) == w["sciezka"]
    assert wysylanie.jest_kopia([baza], len(d), "0" * 40) is None and wysylanie.jest_kopia([baza], len(d), "x") is None
    os.remove(w["sciezka"])   # baza jeszcze pamięta, dysk już nie
    assert wysylanie.jest_kopia([baza], len(d), w["sha"]) is None
    assert not [n for n in os.listdir(k / "Z telefonu") if n.endswith(".part")]


def test_do_albumu_przed_skanem(bib):
    k, baza, g = bib
    a = g.album_nowy("Wakacje")["id"]
    sc = str(k / "IMG_1.jpg")
    assert g.album_dodaj_sciezke(a, baza, sc) and not g.album_dodaj_sciezke(999, baza, sc)
    assert g.kolekcja("album", a)["razem"] == 1


def test_link_do_albumu_wygasa(bib, monkeypatch):
    g = bib[2]
    a = g.album_nowy("Rodzina", [1])["id"]
    t = g.udostepnij(a, True, 7)
    assert g.album_tokenu(t["token"]) == a and 6.9 < (t["waznosc"] - time.time()) / 86400 < 7.1
    assert g.udostepnij(a)["waznosc"] == t["waznosc"]
    assert g.udostepnij(a, True, 0) == {"token": t["token"], "waznosc": None}
    g.udostepnij(a, True, 1)
    czas = time.time
    monkeypatch.setattr(time, "time", lambda: czas() + 2 * 86400)
    assert g.album_tokenu(t["token"]) is None and not g.albumy()["albumy"][0]["udostepniony"]
    assert g.udostepnij(a)["token"] != t["token"]   # po terminie nowy link, stary nie ożywa


def test_szukania_papiery_najwieksze_podsumowanie(bib):
    k, baza, g = bib
    s = dodatki.szukanie_zapisz(g, "Czerwiec", "czerwiec 2025")
    assert g.albumy()["szukania"] == [{"id": s["id"], "nazwa": "Czerwiec", "q": "czerwiec 2025"}] and "blad" in dodatki.szukanie_zapisz(g, "", " ")
    dodatki.szukanie_usun(g, s["id"])
    assert g.albumy()["szukania"] == []
    indeks.ustaw(k.parent / "i.db")
    try:
        sc = str(k / "IMG_2.jpg")
        indeks.zapisz("ocr", [{"sciezka": sc, "rozmiar": 1, "mtime": 1.0, "znaki": 90, "tekst": "PARAGON FISKALNY sklep Pod Lipą, masło 7,99, chleb 5,50, SUMA PLN 13,49 dziękujemy"}])
        assert [p["nazwa"] for p in g.kolekcja("papiery", kat="paragony")["pliki"]] == ["IMG_2.jpg"]
        assert g.kolekcja("papiery", kat="umowy")["razem"] == 0 and g.kolekcja("papiery")["razem"] == 1
    finally:
        indeks.ustaw(None)
    n = g.kolekcja("najwieksze")["pliki"]
    assert [p["rozmiar"] for p in n] == sorted((p["rozmiar"] for p in n), reverse=True) and len(n) == 4
    z = dodatki.zjadacze(g)
    assert z["foldery"][0]["n"] == 4 and z["rodzaje"]["zdjecie"]["n"] == 4
    p = dodatki.podsumowanie(g, "2025-06", True)
    assert (p["zdjecia"], p["dni"], len(p["wybrane"])) == (4, 4, 4) and "sciezka" not in p["wybrane"][0]
    assert dodatki.podsumowanie(g, "zle", False)["miesiac"] < time.strftime("%Y-%m")


def test_licznik(bib):
    odzyskane.dodaj(1000)
    odzyskane.dodaj(500)
    assert odzyskane.stan()["razem"] == 1500 and list(odzyskane.stan()["miesiace"].values()) == [1500]


@pytest.mark.skipif(not filmy.ffmpeg(), reason="brak ffmpeg")
def test_film_i_zmniejszanie(bib):
    k, baza, g = bib
    m = k.parent / "m.wav"
    subprocess.run([filmy.ffmpeg(), "-loglevel", "error", "-f", "lavfi", "-i", "sine=440:d=2", str(m)], check=True)
    kl = dodatki.muzyka_przyjmij(open(m, "rb"), m.stat().st_size, "m.wav")["klucz"]
    assert "blad" in dodatki.muzyka_przyjmij(io.BytesIO(b"x"), 1, "a.exe") and "blad" in dodatki.film_ze_zdjec(g, [1], "", 2, "../m.wav", str(k))
    assert dodatki.film_ze_zdjec(g, [1, 2, 3], "Mój: film", 2, kl, str(k))["ok"]
    z = czekaj()
    assert not z["blad"], z
    f = dodatki.gotowy(z["wynik"]["klucz"])
    i = filmy.informacje(f)
    assert i["szer"] == 1920 and i["dzwiek"] == "aac" and 5.5 < i["czas"] < 7.5 and z["wynik"]["plik"] == "Mój_ film.mp4"
    # duży film z szumem → mniejszy, oryginał w koszu, album zostaje, można cofnąć
    d = k / "duzy.avi"
    subprocess.run([filmy.ffmpeg(), "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=s=1280x720:d=4", "-f", "lavfi", "-i", "sine=300:d=4", "-c:v", "mjpeg", "-q:v", "2", str(d)], check=True)
    db = g._db()
    id_ = skaner.dodaj_plik(db, str(d), str(k))
    db.execute("UPDATE pliki SET lat=50, lon=20, data='2025-06-01T10:00:00' WHERE rowid=?", (id_,))
    db.commit()
    db.close()
    a = g.album_nowy("F", [id_])["id"]
    p = dodatki.probka(g, id_, "srednia")
    assert 0 < p["szacunek"] < p["rozmiar"] and os.path.isfile(dodatki.probka_sciezka(g, id_, "oryginal"))
    bylo = d.read_bytes()
    assert dodatki.zmniejsz(g, [id_], "srednia")["ok"]
    z = czekaj()
    assert z["wynik"]["zrobione"] == 1, z
    assert (k / "duzy.mp4").is_file() and not d.exists()
    w = g.kolekcja("album", a)["pliki"][0]
    assert w["nazwa"] == "duzy.mp4" and w["lat"] == 50 and w["data"].startswith("2025-06-01")
    c = galeria.obsluz_post(g, "/api/g/film-zmniejsz/cofnij", {"filmy": z["wynik"]["cofnij"]})
    assert c == {"przywrocone": 1, "bledy": []} and d.read_bytes() == bylo and not (k / "duzy.mp4").exists()


def test_reguly_i_przed_po(tmp_path):
    zr, cel = tmp_path / "zr", tmp_path / "cel"
    zr.mkdir()
    cel.mkdir()
    for n in ("Screenshot_20250601-101010.jpg", "IMG_20250602_101010.jpg"):
        Image.effect_noise((640, 480), 50).save(zr / n)
    db = skaner.otworz_baze(tmp_path / "p.db")
    skaner.skanuj(str(zr), db, wypisz=lambda *_: None)
    assert "blad" in reguly.zapisz(tmp_path, [{"typ": "nazwa", "folder": "A"}]) and "blad" in reguly.zapisz(tmp_path, [{"typ": "zrzut", "folder": "Odłożone/x"}])
    assert reguly.zapisz(tmp_path, [{"typ": "zrzut", "folder": "Zdjęcia/Zrzuty: ekranu/{rok}/../{miesiąc}"}])["reguly"][0]["folder"] == "Zdjęcia/Zrzuty_ ekranu/{rok}/{miesiąc}"
    planista.generuj(db, [{"sciezka": str(zr), "tryb": "kopiuj"}], str(cel), wlasne=reguly.wczytaj(tmp_path))
    cele = {r[0] for r in db.execute("SELECT cel FROM plan")}
    assert "Zdjęcia/Zrzuty_ ekranu/2025/Czerwiec/Screenshot_20250601-101010.jpg" in cele and len(cele) == 2
    w = planista.przed_po(db, "Zdjęcia/Zrzuty_ ekranu")
    assert w["przed"][0]["folder"] == str(zr) and w["przed"][0]["n"] == 1 and w["po"][0]["nowe"] == 1
    assert sum(x["nowe"] for x in planista.przed_po(db, "")["po"]) == 2
    db.close()


def test_telefon_znika_w_polowie_i_wraca(tmp_path, monkeypatch):
    """Prawdziwe serwery: telefon milknie w trakcie wysyłania (bez zamknięcia połączenia), potem wysyła resztę."""
    import json
    import socket
    import threading
    import urllib.request

    from katalogator import aplikacja, pilot
    from katalogator import galeria_serwer
    monkeypatch.setattr(galeria_serwer, "CZAS_ODBIORU", 1)
    k = tmp_path / "bib"
    k.mkdir()
    srv, url, stan = aplikacja.uruchom_serwer(tmp_path / "dane")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    stan.ustawienia["cel"] = str(k)
    s = galeria.SerwerGalerii(stan.galeria("biblioteka"), port=0, pin="2468", host="127.0.0.1", pilot=pilot.Pilot(stan, True), galerie=stan.galeria).start()
    try:
        port = s.srv.server_address[1] if hasattr(s, "srv") else s.port

        def post(sc, dane, typ="application/json"):
            r = urllib.request.Request(f"http://127.0.0.1:{port}{sc}", data=dane, headers={"X-Token": tok, "Content-Type": typ})
            return json.load(urllib.request.urlopen(r, timeout=30))
        tok = ""
        tok = post("/api/g/zaloguj", b'{"pin": "2468"}')["t"]
        b = io.BytesIO()
        Image.effect_noise((2600, 2000), 90).convert("RGB").save(b, "JPEG", quality=97)
        d = b.getvalue()
        assert len(d) > 8 << 20 or len(d) > 1 << 20
        c = socket.create_connection(("127.0.0.1", port))
        c.sendall(f"POST /api/g/wyslij?nazwa=duze.jpg&klucz=t:1&od=0&rozmiar={len(d)} HTTP/1.1\r\nHost: x\r\nX-Token: {tok}\r\nContent-Length: {len(d)}\r\n\r\n".encode() + d[:len(d) // 2])
        for _ in range(100):   # cisza → po chwili komputer puszcza plik i mówi, ile ma
            time.sleep(.1)
            w = post("/api/g/wyslij/stan", b'{"klucz": "t:1"}')["mam"]
            if w and _ > 25:
                break
        w = post("/api/g/wyslij/stan", b'{"klucz": "t:1"}')["mam"]
        if w == 0:   # mały plik czytany w całości przed przekazaniem — wysyłka od początku
            w = 0
        o = post(f"/api/g/wyslij?nazwa=duze.jpg&klucz=t:1&od={w}&rozmiar={len(d)}", d[w:], "application/octet-stream")
        assert o.get("ok"), o
        c.close()
        pliki = [p for p in (k / "Z telefonu").rglob("*.jpg")]
        assert len(pliki) == 1 and pliki[0].read_bytes() == d
        assert post("/api/g/jest-kopia", json.dumps({"rozmiar": str(len(d)), "sha1": hashlib.sha1(d).hexdigest()}).encode())["jest"] is True
    finally:
        s.stop()
        srv.shutdown()
