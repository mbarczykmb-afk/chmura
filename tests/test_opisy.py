"""🏷 Opisy .xmp obok zdjęć: zdjęcie bez zmian, cudzy plik nietknięty, ręczna data i miejsce zostają."""
import hashlib
import time
import xml.etree.ElementTree as ET
from datetime import datetime

from PIL import Image

from katalogator import aplikacja, lokalizacja, opisy, twarze
from katalogator.metadane import Metadane, z_bocznych


def _stan(tmp_path, n=4):
    s = aplikacja.Stan(tmp_path / "dane"); k = tmp_path / "zdj"; k.mkdir()
    for i in range(n):
        Image.effect_noise((1600, 1200), 50 + i).convert("RGB").save(k / f"DSC_{i}.jpg")
    s.przegladarka.ustaw_foldery([str(k)]); s.przegladarka.skanuj()
    while s.przegladarka.stan["trwa"]:
        time.sleep(.03)
    return s, k, s.przegladarka.galeria


def _praca(s, **d):
    assert "blad" not in s.opisy_akcja(d)
    while opisy.STAN["trwa"]:
        time.sleep(.02)
    assert not opisy.STAN["blad"]
    return opisy.STAN["wynik"]


def test_opisy(tmp_path):
    s, k, g = _stan(tmp_path)
    db = g._db(); twarze.przygotuj(db)
    ids = {r[1]: r[0] for r in db.execute("SELECT rowid, sciezka FROM pliki WHERE rodzaj='zdjecie'")}
    a, b, c, d = sorted(ids)
    o = db.execute("INSERT INTO g_osoby(nazwa) VALUES ('Anna <3 & Jan')").lastrowid
    for p in (a, b):
        db.execute("INSERT INTO g_twarze(sciezka,x,y,w,h,wynik,wektor,osoba) VALUES (?,0,0,.1,.1,.9,x'00',?)", (p, o))
    db.execute("UPDATE pliki SET lat=54.6038, lon=18.8035 WHERE sciezka IN (?,?)", (a, d))
    db.execute("INSERT INTO g_oceny VALUES (?,4,'morze')", (c,))
    db.commit(); db.close()
    (k / "DSC_1.xmp").write_bytes(b"<x>Lightroom</x>")          # cudzy opis tego samego zdjęcia
    przed = {p: hashlib.md5(open(p, "rb").read()).hexdigest() for p in ids}
    w = _praca(s, akcja="start")
    assert w["zapisany"] == 2 and w["obcy"] == 1 and w["razem"] == 3
    assert przed == {p: hashlib.md5(open(p, "rb").read()).hexdigest() for p in ids}
    assert (k / "DSC_1.xmp").read_bytes() == b"<x>Lightroom</x>" and not (k / "DSC_1.jpg.xmp").exists() and not (k / "DSC_3.jpg.xmp").exists()
    t = (k / "DSC_0.jpg.xmp").read_text("utf-8"); ET.fromstring(t.split("?>", 1)[1].rsplit("<?", 1)[0])
    assert "<rdf:li>Anna &lt;3 &amp; Jan</rdf:li>" in t and 'photoshop:City="Hel"' in t and 'photoshop:Country="Polska"' in t
    assert 'xmp:Rating="4"' in (k / "DSC_2.jpg.xmp").read_text("utf-8")
    assert _praca(s, akcja="start")["zapisany"] == 0             # nic nowego: nie dotyka dysku
    # ręczna data obok opisu: jedno nie kasuje drugiego
    lokalizacja._zapisz_xmp_date(a, datetime(2020, 1, 2, 3, 4, 5))
    t = (k / "DSC_0.jpg.xmp").read_text("utf-8"); assert "PersonInImage" in t and "2020-01-02" in t
    m = Metadane(); z_bocznych([a + ".xmp"], m); assert m.data == datetime(2020, 1, 2, 3, 4, 5) and m.lat is None
    w = _praca(s, akcja="usun")
    assert w["usuniety"] == 2 and not (k / "DSC_2.jpg.xmp").exists()
    t = (k / "DSC_0.jpg.xmp").read_text("utf-8"); assert "PersonInImage" not in t and "2020-01-02" in t
    assert s.opisy_akcja({"miejsca": True})["miejsca"]
    assert _praca(s, akcja="start")["razem"] == 4
