"""👤 Osoby: grupowanie twarzy (bez modeli) i pełne wykrywanie (gdy są OpenCV i modele)."""
import os
import shutil
import time
from pathlib import Path

from PIL import Image
import pytest

np = pytest.importorskip("numpy")

from katalogator import galeria, skaner, twarze  # noqa: E402


def _wektor(baza, szum=0.0, ziarno=0):
    r = np.random.default_rng(ziarno)
    v = baza + r.normal(0, szum, 128)
    return (v / np.linalg.norm(v)).astype(np.float32).tobytes()


def test_grupowanie_laczy_podobne_i_rozdziela_rozne(tmp_path, monkeypatch):
    monkeypatch.setattr(twarze, "SILNIK", "sface")
    db = twarze.otworz_baze(tmp_path / "k.db")
    r = np.random.default_rng(1)
    a, b = r.normal(size=128), r.normal(size=128)
    for i in range(4):
        db.execute("INSERT INTO g_twarze (sciezka, wektor) VALUES (?, ?)", (f"a{i}.jpg", _wektor(a, 0.15, i)))
        db.execute("INSERT INTO g_twarze (sciezka, wektor) VALUES (?, ?)", (f"b{i}.jpg", _wektor(b, 0.15, 10 + i)))
    assert twarze.grupuj(db) == 8
    grupy = {}
    for sc, o in db.execute("SELECT sciezka, osoba FROM g_twarze"):
        grupy.setdefault(o, set()).add(sc[0])
    assert sorted("".join(sorted(g)) for g in grupy.values()) == ["a", "b"]
    # nowa twarz osoby A trafia do istniejącej osoby, odłączona ręcznie — zostaje bez osoby
    db.execute("INSERT INTO g_twarze (sciezka, wektor) VALUES ('a9.jpg', ?)", (_wektor(a, 0.15, 99),))
    db.execute("INSERT INTO g_twarze (sciezka, wektor, reczna) VALUES ('x.jpg', ?, 1)", (_wektor(a, 0.15, 98),))
    twarze.grupuj(db)
    oa = db.execute("SELECT osoba FROM g_twarze WHERE sciezka='a0.jpg'").fetchone()[0]
    assert db.execute("SELECT osoba FROM g_twarze WHERE sciezka='a9.jpg'").fetchone()[0] == oa
    assert db.execute("SELECT osoba FROM g_twarze WHERE sciezka='x.jpg'").fetchone()[0] is None


MODELE = Path(os.environ.get("KATALOGATOR_MODELE", "/tmp/claude-0/modele"))
ZDJECIA = [Path(os.environ.get("KATALOGATOR_TWARZE", "/tmp/claude-0")) / n for n in ("lena.jpg", "messi5.jpg")]


@pytest.mark.skipif(twarze.dostepne() is not None or not (MODELE / twarze.MODEL_ROZPOZNAWANIA).is_file()
                    or not all(p.is_file() for p in ZDJECIA), reason="brak OpenCV, modelu lub zdjęć z twarzami")
def test_wykrywanie_osoby_nazwa_szukanie(tmp_path, monkeypatch):
    from PIL import Image
    monkeypatch.setattr(twarze, "KATALOG_MODELI", MODELE)
    monkeypatch.setattr(twarze, "SILNIK", "sface")
    k = tmp_path / "zdj"
    k.mkdir()
    shutil.copy(ZDJECIA[0], k / "lena1.jpg")
    Image.open(ZDJECIA[0]).transpose(Image.FLIP_LEFT_RIGHT).resize((400, 400)).save(k / "lena2.jpg")
    im = Image.open(ZDJECIA[1]); im.resize((im.width * 2, im.height * 2)).save(k / "messi.jpg")  # twarz > MIN_TWARZ
    db = skaner.otworz_baze(tmp_path / "k.db")
    skaner.skanuj(str(k), db, wypisz=lambda *_: None)
    db.close()
    g = galeria.Galeria(tmp_path / "k.db")
    assert twarze.start(g) is None
    for _ in range(300):
        if not twarze.stan(g.baza).get("trwa"):
            break
        time.sleep(0.1)
    s = twarze.stan(g.baza)
    assert not s.get("blad") and s["zrobione"] == 3 and s["twarzy"] >= 3
    o = twarze.osoby(g)
    assert o["przejrzane"] == 3
    lena = next(x for x in o["osoby"] if x["n"] == 2)  # dwa zdjęcia Leny = jedna osoba
    assert twarze.miniatura_twarzy(g, lena["twarz"]).startswith(b"\xff\xd8")
    twarze.nazwij(g, lena["id"], "Lena")
    assert {p["nazwa"] for p in g.osoba(lena["id"])["pliki"]} == {"lena1.jpg", "lena2.jpg"}
    w = g.szukaj("lena")
    assert w["razem"] == 2 and "Lena" in w["opis"]
    # ponowne uruchomienie nie przegląda drugi raz tych samych zdjęć
    twarze.start(g)
    for _ in range(100):
        if not twarze.stan(g.baza).get("trwa"):
            break
        time.sleep(0.1)
    assert twarze.stan(g.baza)["wszystkie"] == 0
    # ⚙ zmiana silnika na dokładniejszy (InsightFace buffalo_l): zdjęcia od nowa, imię zostaje przy osobie
    if not twarze.model_pobrany("arcface"):
        return
    monkeypatch.setattr(twarze, "SILNIK", "arcface")
    if twarze.dostepne():
        return
    twarze.start(g)
    for _ in range(600):
        if not twarze.stan(g.baza).get("trwa"):
            break
        time.sleep(0.1)
    s = twarze.stan(g.baza)
    assert not s.get("blad") and s["zrobione"] == 3
    db = twarze.otworz_baze(tmp_path / "k.db")
    assert {r[0] for r in db.execute("SELECT DISTINCT length(wektor) FROM g_twarze")} == {512 * 4}  # stare znikły
    o = twarze.osoby(g)
    lena2 = next(x for x in o["osoby"] if x["nazwa"] == "Lena")
    assert {p["nazwa"] for p in g.osoba(lena2["id"])["pliki"]} == {"lena1.jpg", "lena2.jpg"}
    assert twarze.miniatura_twarzy(g, lena2["twarz"]).startswith(b"\xff\xd8")  # okładka wskazuje nową twarz
    messi = db.execute("SELECT osoba FROM g_twarze WHERE sciezka LIKE '%messi.jpg'").fetchone()[0]
    assert messi != lena2["id"]


def test_pobieranie_modeli_buffalo_sprawdza_sumy(tmp_path, monkeypatch):
    """Paczka buffalo_l: rozpakowujemy tylko 2 potrzebne modele i sprawdzamy ich sumy; zła suma = nic nie zostaje."""
    import hashlib
    import zipfile
    paczka = tmp_path / "buffalo_l.zip"
    with zipfile.ZipFile(paczka, "w") as z:
        z.writestr("det_10g.onnx", b"wykrywanie")
        z.writestr("w600k_r50.onnx", b"rozpoznawanie")
        z.writestr("1k3d68.onnx", b"niepotrzebny")
    monkeypatch.setattr(twarze, "URL_BUFFALO", paczka.as_uri())
    monkeypatch.setattr(twarze, "KATALOG_MODELI", tmp_path / "modele")
    with pytest.raises(OSError):
        twarze.pobierz_buffalo()
    assert not twarze.model_pobrany("arcface") and not list((tmp_path / "modele" / "buffalo_l").glob("*.zip*"))
    monkeypatch.setattr(twarze, "PLIKI_BUFFALO", {n: hashlib.sha256(b).hexdigest() for n, b in
                                                 (("det_10g.onnx", b"wykrywanie"), ("w600k_r50.onnx", b"rozpoznawanie"))})
    kat = twarze.pobierz_buffalo()
    assert twarze.model_pobrany("arcface") and sorted(p.name for p in kat.iterdir()) == ["det_10g.onnx", "w600k_r50.onnx"]


# --- 1.74: łączenie rozbitych osób -------------------------------------------------------------------------------
def _jedn(v):
    return (v / np.linalg.norm(v)).astype(np.float32)


def _osoba(r, baza, ile, szum):
    return [_jedn(baza + szum * _jedn(r.normal(size=512))) for _ in range(ile)]


def _wstaw(db, zdj, wek, **pola):
    k = ["sciezka", "wektor", "wynik", *pola]
    return db.execute(f"INSERT INTO g_twarze ({','.join(k)}) VALUES ({','.join('?' * len(k))})",
                      (zdj, wek.tobytes(), 0.9, *pola.values())).lastrowid


def test_ta_sama_osoba_rozbita_na_grupy_laczy_sie(tmp_path, monkeypatch):
    """Zgłoszenie: jedna osoba w czterech grupach. Podział nie zależy od kolejności i zachowuje imiona."""
    monkeypatch.setattr(twarze, "SILNIK", "adaface")
    r = np.random.default_rng(5)
    a, b, c = (_jedn(r.normal(size=512)) for _ in range(3))
    db = twarze.otworz_baze(tmp_path / "k.db")
    ids = {}
    for o, naz in ((1, ""), (2, ""), (3, "Ola"), (4, "")):
        db.execute("INSERT INTO g_osoby (id, nazwa) VALUES (?,?)", (o, naz))
    for i, w in enumerate(_osoba(r, a, 30, 0.9)):       # jedna osoba, dziś rozbita na numery 1, 2, 4
        ids[f"a{i}"] = _wstaw(db, f"a{i}.jpg", w, osoba=(1, 2, 4)[i % 3])
    for i, w in enumerate(_osoba(r, b, 10, 0.9)):
        ids[f"b{i}"] = _wstaw(db, f"b{i}.jpg", w, osoba=3 if i < 6 else None)
    for i, w in enumerate(_osoba(r, c, 5, 0.9)):
        _wstaw(db, f"c{i}.jpg", w)
    odl = _wstaw(db, "a0.jpg", _jedn(a), reczna=1)       # „to nie ta osoba” zostaje bez osoby
    twarze.uporzadkuj(db)
    grupy = {}
    for sc, o in db.execute("SELECT sciezka, osoba FROM g_twarze WHERE osoba IS NOT NULL"):
        grupy.setdefault(o, set()).add(sc[0])
    assert sorted("".join(sorted(g)) for g in grupy.values()) == ["a", "b", "c"]
    assert grupy[3] == {"b"} and db.execute("SELECT nazwa FROM g_osoby WHERE id=3").fetchone()[0] == "Ola"
    assert db.execute("SELECT osoba FROM g_twarze WHERE id=?", (odl,)).fetchone()[0] is None
    assert db.execute("SELECT COUNT(*) FROM g_osoby").fetchone()[0] == 3   # puste osoby bez imienia znikają


def test_razem_na_zdjeciach_to_dwie_osoby_a_decyzje_zostaja(tmp_path, monkeypatch):
    monkeypatch.setattr(twarze, "SILNIK", "adaface")
    r = np.random.default_rng(6)
    a = _jedn(r.normal(size=512))
    blizniak = _jedn(a + 0.5 * _jedn(r.normal(size=512)))
    pozniej = _jedn(0.36 * a + 0.9 * _jedn(r.normal(size=512)))   # ta sama osoba po latach: podobna, ale nie dość pewnie
    plik = tmp_path / "k.db"
    db = twarze.otworz_baze(plik)
    for i, (x, y) in enumerate(zip(_osoba(r, a, 12, 0.6), _osoba(r, blizniak, 12, 0.6))):
        _wstaw(db, f"wspolne{i}.jpg", x); _wstaw(db, f"wspolne{i}.jpg", y)
    for i, x in enumerate(_osoba(r, pozniej, 12, 0.6)):
        _wstaw(db, f"pozniej{i}.jpg", x)
    twarze.uporzadkuj(db)
    assert db.execute("SELECT COUNT(DISTINCT osoba) FROM g_twarze").fetchone()[0] == 3
    db.close()
    g = galeria.Galeria(plik)
    p = twarze.propozycje(g)
    assert p and all(len(x["osoby"]) == 2 for x in p)      # program pyta, zamiast zgadywać
    assert twarze.zdecyduj(g, p[0]["a"], p[0]["b"], True).get("ok")
    for x in twarze.propozycje(g):
        twarze.zdecyduj(g, x["a"], x["b"], False)
    assert twarze.propozycje(g) == []
    db = twarze.otworz_baze(plik)
    twarze.uporzadkuj(db)                                   # nowy podział pamięta odpowiedzi
    assert db.execute("SELECT COUNT(DISTINCT osoba) FROM g_twarze").fetchone()[0] == 2
    db.close()
    assert twarze.propozycje(g) == []


def test_przyspieszenie_modelu_zmienia_tylko_znikome_wagi(tmp_path):
    def pole(nr, dane):
        n, dl = len(dane), b""
        while True:
            dl += bytes([(n & 127) | (128 if n > 127 else 0)]); n >>= 7
            if not n:
                return bytes([nr << 3 | 2]) + dl + dane
    wagi = np.array([1.5, 1e-39, -3e-20, -0.25] * 50, np.float32)
    tensor = lambda typ, w: pole(5, bytes([2 << 3, typ]) + pole(9, w.tobytes()))  # noqa: E731
    calk = np.arange(9, dtype=np.int64)
    plik = tmp_path / "m.onnx"
    plik.write_bytes(bytes([1 << 3, 7]) + pole(7, pole(2, b"graf") + tensor(1, wagi) + tensor(7, calk)))
    w = twarze._model_szybki(plik)
    oczek = np.where(np.abs(wagi) < 1e-15, 0, wagi).astype(np.float32)
    assert len(w) == plik.stat().st_size and oczek.tobytes() in w and calk.tobytes() in w and b"graf" in w


def test_lista_osob_czyta_sam_indeks_nie_wektory(tmp_path):
    """Tabela twarzy ma setki MB wektorów i miniatur: lista osób nie może jej czytać (kilkanaście sekund z zimnego dysku)."""
    from types import SimpleNamespace

    from katalogator import skaner, twarze
    plik = tmp_path / "k.db"
    db = skaner.otworz_baze(plik)
    twarze.przygotuj(db)
    for i in range(5):
        db.execute("INSERT INTO pliki (sciezka,korzen,wzgledna,rozmiar,mtime,rodzaj,rozszerzenie,skan) VALUES (?,?,?,1,1,'zdjecie','.jpg',1)", (f"/z/{i}.jpg", "/z", f"{i}.jpg"))
    db.execute("INSERT INTO g_osoby(id,nazwa) VALUES (1,''),(2,'Ala')")
    for i, (o, wynik) in enumerate([(1, .7), (1, .9), (1, .8), (2, .9), (2, .95), (None, .9)]):
        db.execute("INSERT INTO g_twarze(id,sciezka,wynik,wektor,osoba) VALUES (?,?,?,x'00',?)", (i + 1, f"/z/{i % 5}.jpg", wynik, o))
    db.commit()
    zapytania = []

    def _db():
        d = skaner.otworz_baze(plik)
        d.set_trace_callback(zapytania.append)
        return d
    g = SimpleNamespace(_db=_db, _warunek=lambda *_: ("", ()), baza=plik)
    w = twarze.osoby(g)
    assert [(o["id"], o["n"], o["twarz"]) for o in w["osoby"]] == [(2, 2, 5), (1, 3, 2)]
    lista = next(z for z in zapytania if "g_twarze_przod p" in z and "t.osoba > 0" in z)
    plan = [r[3] for r in db.execute("EXPLAIN QUERY PLAN " + lista) if "g_twarze" in r[3]]
    assert plan and all("COVERING INDEX g_twarze_lista" in p for p in plan), plan
    assert "twarzy 6, osób 2, z imieniem 1" in twarze.podsumowanie(g)


def test_powtorki_wolnych_zapytan_zwiniete_w_raporcie():
    from katalogator import logi
    lin = [f"2026-12-30 02:5{i}:00,1 INFO    [Thread-{i} (x)] Wolne zapytanie: GET /api/g/osoby — {10 + i}.5 s" for i in range(4)]
    w = logi.zwin_powtorki(["a"] + lin + ["b", lin[0]])
    assert len(w) == 4 and "4 razy, 10.5–13.5 s" in w[1] and w[2:] == ["b", lin[0]]


def test_na_wprost_wygrywa_z_profilem():
    prosto = [(30, 40), (70, 40), (50, 62), (34, 82), (66, 82)]
    bokiem = [(30, 40), (52, 40), (58, 62), (34, 82), (52, 82)]
    w_dol = [(30, 40), (70, 40), (50, 78), (34, 82), (66, 82)]
    assert twarze.na_wprost(prosto) > 0.9
    assert twarze.na_wprost(bokiem) < 0.4 and twarze.na_wprost(w_dol) < 0.6
    assert twarze.na_wprost([(70, 40), (30, 40), (50, 62), (66, 82), (34, 82)]) == 0


def test_miniatura_osoby_na_wprost_a_w_duzej_grupie_najnowsza():
    # (id, na wprost, pewność, data)
    t = [(1, .9, .8, "2015-01-01 10:00:00"), (2, .8, .9, "2024-05-01 10:00:00"), (3, .2, .99, "2025-01-01 10:00:00"), (4, .85, .9, "2099-01-01 00:00:00")]
    assert twarze._wybierz_twarz(t, 4) == 1                      # mała grupa: najlepiej widoczna twarz
    assert twarze._wybierz_twarz(t, 30) == 2                     # duża: najnowsza dobra — nie profil i nie data z przyszłości
    assert twarze._wybierz_twarz([(5, None, .7, None), (6, None, .9, None)], 2) == 6   # jeszcze nie policzone: jak dotąd


def _baza_osob(tmp_path, nazwy):
    from types import SimpleNamespace
    plik = tmp_path / "o.db"
    db = twarze.otworz_baze(plik)
    for i, n in enumerate(nazwy, 1):
        db.execute("INSERT INTO pliki (sciezka,korzen,wzgledna,rozmiar,mtime,rodzaj,rozszerzenie,skan) VALUES (?,?,?,1,1,'zdjecie','.jpg',1)", (f"/z/{i}.jpg", "/z", f"{i}.jpg"))
        db.execute("INSERT INTO g_osoby(id,nazwa) VALUES (?,?)", (i, n))
        db.execute("INSERT INTO g_twarze(id,sciezka,wynik,wektor,osoba) VALUES (?,?,.9,x'00',?)", (i, f"/z/{i}.jpg", i))
    db.commit()
    return db, SimpleNamespace(_db=lambda: skaner.otworz_baze(plik), _warunek=lambda *_: ("", ()), baza=plik)


def test_to_samo_imie_scala_takze_z_polskimi_literami(tmp_path):
    db, g = _baza_osob(tmp_path, ["Łukasz", "", "łukasz", ""])
    db.execute("UPDATE g_osoby SET ukryta=1 WHERE id=1"); db.commit()
    assert twarze.nazwij(g, 2, " ŁUKASZ ") == {"ok": True, "polaczono": 1}
    assert [(o["id"], o["nazwa"], o["n"]) for o in twarze.osoby(g)["osoby"]] == [(1, "Łukasz", 3)]   # wszystkie razem i widoczna
    # napis „Bez imienia” to nie imię: nie nadaje się go i nie scala po nim
    assert twarze.nazwij(g, 4, "Bez imienia") == {"ok": True}
    assert db.execute("SELECT nazwa FROM g_osoby WHERE id=4").fetchone()[0] == ""


def _obraz_bazy(db):
    return [[tuple(r) for r in db.execute(s)] for s in ("SELECT id, nazwa, ukryta FROM g_osoby ORDER BY id", "SELECT id, osoba FROM g_twarze ORDER BY id",
                                                        "SELECT * FROM g_twarze_pary ORDER BY a, b")]


def test_kazda_zmiane_w_osobach_mozna_cofnac(tmp_path):
    db, g = _baza_osob(tmp_path, ["Łukasz", "", "łukasz", "", ""])
    stany = [_obraz_bazy(db)]
    for w in (lambda: twarze.nazwij(g, 2, "Łukasz"), lambda: twarze.zdecyduj(g, 4, 5, False), lambda: twarze.zdecyduj(g, 5, 4, True),
              lambda: twarze.nazwij(g, [1, 5], "Anna"), lambda: twarze.ukryj(g, [1], True)):
        assert "blad" not in w()
        stany.append(_obraz_bazy(db))
    assert stany[-1][0] == [(1, "Anna", 1)]
    assert twarze.osoby(g, True)["cofnij"].startswith("ukrycie")
    for s in reversed(stany[:-1]):
        assert twarze.cofnij(g)["ok"]
        assert _obraz_bazy(db) == s
    assert "blad" in twarze.cofnij(g) and twarze.osoby(g)["cofnij"] == ""


def test_kilka_zaznaczonych_dostaje_jedno_imie(tmp_path):
    db, g = _baza_osob(tmp_path, ["", "", "", "Ola"])
    assert "blad" in twarze.nazwij(g, [1, 2], " ")
    twarze.nazwij(g, [1, 2], "Zosia")
    assert [(o["nazwa"], o["n"]) for o in twarze.osoby(g)["osoby"]] == [("Zosia", 2), ("Ola", 1)]


def test_obcy_z_tla_to_male_twarze_z_jednego_dnia(tmp_path):
    db, g = _baza_osob(tmp_path, ["", "", "", "", "Ewa"])
    db.execute("DELETE FROM g_twarze")
    def tw(id_, sc, w, o): db.execute("INSERT INTO g_twarze(id,sciezka,x,y,w,h,wynik,wektor,osoba) VALUES (?,?,.1,.1,?,?,.9,x'00',?)", (id_, f"/z/{sc}.jpg", w, w, o))
    db.execute("UPDATE pliki SET data='2024-06-01 10:00:00'"); db.execute("UPDATE pliki SET data='2024-06-09 10:00:00' WHERE sciezka='/z/3.jpg'")
    for i, (sc, w, o) in enumerate([(1, .03, 1), (2, .03, 1), (1, .2, 2), (2, .2, 2),     # 1: tło przy dużej twarzy osoby 2
                                    (2, .03, 3), (3, .03, 3), (4, .04, 4), (5, .04, 4),   # 3: dwa różne dni; 4: mała, ale jedyna na zdjęciu
                                    (1, .02, 5), (2, .02, 5)], 1):                        # 5: podpisana
        tw(i, sc, w, o)
    db.commit()
    assert twarze.obcy(g) == [1]


@pytest.mark.skipif(bool(twarze.dostepne()), reason="brak OpenCV / ONNX Runtime")
def test_starsze_twarze_oceniane_z_miniatur(tmp_path, monkeypatch):
    db, g = _baza_osob(tmp_path, ["", "Bez imienia"])
    db.execute("UPDATE g_twarze SET miniatura=x'01' WHERE id=1"); db.commit()
    prawdziwa = twarze._oceny_z_miniatury
    monkeypatch.setattr(twarze, "_oceny_z_miniatury", lambda det, oczy, dane, *a: (.8, .9) if dane == b"\x01" else prawdziwa(det, oczy, dane, *a))
    twarze.policz_na_wprost(g, w_tle=False)
    assert dict(db.execute("SELECT id, przod FROM g_twarze_przod").fetchall()) == {1: .8, 2: 0}   # druga nie ma miniatury
    assert dict(db.execute("SELECT id, oczy FROM g_twarze_oczy").fetchall()) == {1: .9, 2: 0}
    assert db.execute("SELECT COUNT(*) FROM g_osoby WHERE nazwa!=''").fetchone()[0] == 0


def test_zdjecia_do_porownania_najpierw_miniatura_potem_kazdy_rok(tmp_path):
    db, g = _baza_osob(tmp_path, ["", "", "", "", ""])
    db.execute("UPDATE g_twarze SET osoba=1, x=.1, y=.2, w=.3, h=.4 WHERE id<5")
    for i, (rok, przod) in enumerate([(2020, .9), (2020, .8), (2015, .3), (2018, .5)], 1):
        db.execute("UPDATE pliki SET data=? WHERE sciezka=?", (f"{rok}-05-01 10:00:00", f"/z/{i}.jpg"))
        db.execute("INSERT INTO g_twarze_przod VALUES (?,?)", (i, przod))
    db.commit()
    w = twarze.twarze_osoby(g, 1, 3)["zdjecia"]
    assert [z["twarz"] for z in w] == [3, 1, 4, 2]
    assert (w[0]["x"], w[0]["h"], w[0]["data"][:4]) == (.1, .4, "2015") and w[0]["id"]


def test_miniatura_twarzy_pyta_o_jeden_plik(tmp_path):
    """„IN (wszystkie pliki)” przy 80 tys. zdjęć zapychało okno: tysiące ponawianych pytań o twarze."""
    db, g = _baza_osob(tmp_path, ["", ""])
    db.execute("UPDATE g_twarze SET miniatura=x'01'"); db.commit()
    g._warunek = lambda *_: ("AND sciezka != ?", ["/z/2.jpg"])
    zapytania, otworz = [], g._db

    def _db():
        d = otworz(); d.set_trace_callback(zapytania.append); return d
    g._db = _db
    assert twarze.miniatura_twarzy(g, 1) == b"\x01"
    assert twarze.miniatura_twarzy(g, 2) is None          # zdjęcie spoza zakresu (np. ukryty album)
    for z in (z for z in zapytania if z.startswith("SELECT")):
        assert not any(r[3].startswith("SCAN") for r in db.execute("EXPLAIN QUERY PLAN " + z)), z


def test_miniatura_tylko_z_otwartymi_oczami():
    # (id, na wprost, pewność, data, oczy)
    t = [(1, .9, .9, "2024-01-01", .02), (2, .6, .9, "2020-01-01", .95), (3, .1, .9, "2025-01-01", .99), (4, .7, .9, "2019-01-01", .7)]
    assert twarze._wybierz_twarz(t, 4) == 2                      # zamknięte oczy przegrywają mimo lepszego ustawienia głowy
    assert twarze._wybierz_twarz(t, 30) == 2                     # duża grupa: najnowsza dobra z otwartymi; profil (3) odpada
    assert twarze._wybierz_twarz([(1, .9, .9, "2024", .0), (2, .7, .9, "2024", .4)], 2) == 2      # nikt na pewno: najbardziej otwarte
    assert twarze._wybierz_twarz([(1, .9, .9, "2024", None), (2, .7, .9, "2024", None)], 2) == 1  # jeszcze nie ocenione
    oczy = twarze._Oczy()
    assert 0 <= oczy.ocen(Image.new("RGB", (160, 160), "#caa"), [50, 70, 100, 70, 75, 95, 55, 120, 95, 120]) <= 1


def test_wybrana_miniatura_zostaje_i_mozna_ja_cofnac(tmp_path):
    db, g = _baza_osob(tmp_path, ["Ola", "", ""])
    db.execute("UPDATE g_twarze SET osoba=1 WHERE id IN (2)")
    db.executemany("INSERT INTO g_twarze_przod VALUES (?,?)", [(1, .9), (2, .5), (3, .9)]); db.executemany("INSERT INTO g_twarze_oczy VALUES (?,?)", [(1, .9), (2, .1), (3, .9)]); db.commit()
    mini = lambda: {o["id"]: o["twarz"] for o in twarze.osoby(g, True)["osoby"]}  # noqa: E731
    assert mini()[1] == 1
    w = twarze.twarze_do_wyboru(g, 1)
    assert [t["id"] for t in w["twarze"]] == [1, 2] and w["razem"] == 2 and w["wybrana"] is None
    assert "blad" in twarze.ustaw_miniature(g, 1, 3)               # twarz innej osoby
    assert twarze.ustaw_miniature(g, 1, 2)["ok"] and mini()[1] == 2 and twarze.twarze_do_wyboru(g, 1)["wybrana"] == 2
    assert twarze._do_pytania(db, 1, 1)["twarz"] == 2
    assert twarze.polacz(g, [3, 1])["osoba"] == 1 and mini()[1] == 2    # po połączeniu wybór zostaje
    twarze.cofnij(g); assert mini()[1] == 2
    assert twarze.cofnij(g)["opis"] == "zmiana miniatury" and mini()[1] == 1
    twarze.ustaw_miniature(g, 1, 2)
    # zdjęcie zmienione na dysku i czytane od nowa: ta sama twarz dalej jest miniaturą
    db.execute("UPDATE g_twarze SET x=.1, y=.1, w=.2, h=.2 WHERE id=2"); db.commit()
    twarze._zapisz_twarze(db, "/z/2.jpg", [{"x": .11, "y": .1, "w": .2, "h": .2, "wynik": .9, "wektor": b"1234", "miniatura": b"", "przod": .5, "oczy": .1}], 1)
    db.commit()
    nowa = db.execute("SELECT id FROM g_twarze WHERE sciezka='/z/2.jpg' ORDER BY id DESC").fetchone()[0]
    assert mini()[1] == nowa and db.execute("SELECT x FROM g_twarze WHERE id=?", (nowa,)).fetchone()[0] == .11
