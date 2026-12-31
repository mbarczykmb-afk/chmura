"""Lista „Zniknięte pliki”: co zniknęło, co ma kopię, a co usunął sam program."""
import os
import shutil
import time

import pytest
from PIL import Image

from katalogator import aktualizacje, aplikacja, duplikaty, dzis, skaner, znikniete


def _skan(s):
    s.przegladarka.skanuj()
    for _ in range(300):
        if not s.przegladarka.stan["trwa"]:
            return
        time.sleep(.05)
    raise AssertionError("skan trwa za długo")


def _lista(s):
    for _ in range(300):
        d = znikniete.lista(s)
        if not d["licze"]:
            return d
        time.sleep(.02)
    raise AssertionError("liczenie trwa za długo")


@pytest.fixture()
def s(tmp_path):
    s = aplikacja.Stan(tmp_path / "dane")
    b, k = tmp_path / "bibl", tmp_path / "kopia"
    (b / "a").mkdir(parents=True); (b / "b").mkdir()
    for i in range(6):
        Image.effect_noise((60 + i, 60), 50).convert("RGB").save(b / "a" / f"Z{i}.jpg")
        os.utime(b / "a" / f"Z{i}.jpg", (1.7e9 + i, 1.7e9 + i))
    shutil.copytree(b, k)
    os.remove(k / "a" / "Z0.jpg")
    s.ustawienia["cel"] = str(b)
    aktualizacje.zapisz_ustawienia(s.katalog, kopia={"folder": str(k)})
    s.przegladarka.ustaw_foldery([str(b)]); _skan(s)
    s.b = b
    return s


def test_co_zniknelo_i_gdzie_jest_kopia(s):
    assert _lista(s)["grupy"] == []
    os.remove(s.b / "a" / "Z0.jpg"); os.remove(s.b / "a" / "Z1.jpg")
    shutil.move(s.b / "a" / "Z2.jpg", s.b / "b" / "Z2.jpg")
    shutil.move(s.b / "a" / "Z3.jpg", s.b / "b" / "inna nazwa.jpg")
    db = skaner.otworz_baze(s.przegladarka.baza)
    duplikaty.przygotuj(db)
    # odłożony przez program, potem usunięty na stałe: Twoja decyzja, nie zniknięcie
    w = duplikaty.odloz(db, [db.execute("SELECT rowid FROM pliki WHERE sciezka LIKE '%Z4.jpg'").fetchone()[0]], "usuniete")
    assert w["przeniesione"] == 1
    db.execute("INSERT OR REPLACE INTO znikniete (sciezka, rozmiar, rodzaj) VALUES (?,1,'zdjecie')", (str(s.b / "a" / "Z4.jpg"),))
    db.execute("DELETE FROM operacje"); db.commit(); db.close()
    _skan(s)
    d = _lista(s)
    assert d["liczby"] == {"bez": 1, "kopia": 1, "niedostepne": 0, "inne": 2} and d["nowe"] == 2
    assert d["grupy"][0]["stan"] == "bez" and d["grupy"][0]["pliki"][0]["nazwa"] == "Z0.jpg" and d["grupy"][0]["kiedy"]
    assert "Z4" not in znikniete.csv(s) and "nie ma nigdzie" in znikniete.csv(s)
    assert any(x["id"] == "znikniete" and "2 pliki" in x["tytul"].replace("\u00a0", " ") for x in dzis.sprawy(s))
    assert "nie ma nigdzie 1" in znikniete.do_raportu(s)[0]
    znikniete.przejrzane(s)
    assert "znikniete" not in {x["id"] for x in dzis.sprawy(s)} and _lista(s)["liczby"]["bez"] == 1
    # plik wrócił: nie ma go na liście
    shutil.copy(s.b / "b" / "Z2.jpg", s.b / "a" / "Z0.jpg"); _skan(s)
    assert _lista(s)["liczby"]["bez"] == 0


def test_braki_sprzed_tej_wersji_i_odlaczony_dysk(s, monkeypatch):
    db = skaner.otworz_baze(s.przegladarka.baza)
    from katalogator import twarze
    twarze.przygotuj(db)
    mt = os.stat(s.b / "a" / "Z5.jpg").st_mtime
    db.executemany("INSERT INTO g_twarze_pliki VALUES (?,?,0)", [(str(s.b / "a" / "dawne.jpg"), 1.0), (str(s.b / "stary" / "Z5.jpg"), mt), (str(s.b / "a" / "Z1.jpg"), 5.0)])
    # inne zdjęcie z tej samej sekundy i równie duże to nie kopia
    r = db.execute("SELECT rozmiar, mtime, data FROM pliki WHERE sciezka LIKE '%Z3.jpg'").fetchone()
    db.execute("INSERT INTO znikniete (sciezka, rozmiar, mtime, rodzaj, data) VALUES (?,?,?,'zdjecie',?)", (str(s.b / "a" / "seria.jpg"), r[0], r[1] + .4, r[2]))
    db.commit(); db.close()
    d = _lista(s)
    assert d["liczby"] == {"bez": 2, "kopia": 0, "niedostepne": 0, "inne": 1} and d["grupy"][0]["kiedy"] is None
    monkeypatch.setattr(znikniete.os, "listdir", lambda f: (_ for _ in ()).throw(PermissionError()))
    assert znikniete._na_dysku([str(s.b / "x.jpg")]) == {str(s.b / "x.jpg"): None}
