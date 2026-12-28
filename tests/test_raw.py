"""📷 RAW + JPG: jedna pozycja w Przeglądarce, lista surowych plików, usuwanie tylko tych z dobrym JPG-iem."""
import io
import os

import pytest
from PIL import Image

from katalogator import analiza, galeria, skaner
from test_katalogator import _jpg_z_exif


def _dng(sciezka, kolor="green", podglad=True):
    """Udawany DNG: nagłówek TIFF, śmieci (dane z matrycy), a w środku mały i duży podgląd JPEG."""
    dane = b"II*\x00\x08\x00\x00\x00\x00\x00" + os.urandom(3000)
    if podglad:
        for bok in (160, 1200):
            b = io.BytesIO()
            Image.new("RGB", (bok, bok * 3 // 4), kolor).save(b, "JPEG")
            dane += b.getvalue() + os.urandom(500)
    sciezka.write_bytes(dane)


@pytest.fixture
def g(tmp_path):
    k = tmp_path / "z"
    k.mkdir()
    for n in ("20261221_150101", "20261221_150026", "20261221_145923"):
        _jpg_z_exif(k / f"{n}.jpg", data="2026:12:21 15:01:01", gps=(32.7, -16.8))
    _dng(k / "20261221_150101.dng")
    _dng(k / "20261221_150026.DNG")
    _dng(k / "20261221_120000.dng")   # jedyna wersja zdjęcia
    db = skaner.otworz_baze(tmp_path / "k.db")
    skaner.skanuj(str(k), db, wypisz=lambda *_: None)
    db.close()
    galeria._FILTR.rodzaj = galeria._FILTR.kolejnosc = galeria._FILTR.pora = ""
    galeria._FILTR.aparat, galeria._FILTR.okno = None, True
    x = galeria.Galeria(tmp_path / "k.db")
    x.k = k
    return x


def _nazwy(w):
    return sorted(p["nazwa"] for p in w["pliki"])


def test_para_to_jedno_zdjecie(g):
    w = g.pliki("2026", None)
    assert _nazwy(w) == ["20261221_120000.dng", "20261221_145923.jpg", "20261221_150026.jpg", "20261221_150101.jpg"]
    assert w["razem"] == 4 == g.lata()["razem"]
    assert [bool(p["raw"]) for p in sorted(w["pliki"], key=lambda p: p["nazwa"])] == [False, False, True, True]
    r = g.raw()
    assert _nazwy(r) == ["20261221_150026.DNG", "20261221_150101.dng"] and r["razem"] == 2 and r["bez_pary"] == 1
    assert r["bajty"] == sum((g.k / n).stat().st_size for n in _nazwy(r))
    for p in r["pliki"]:                                                                  # surowy plik da się obejrzeć z listy
        assert g.miniatura(p["id"])[:2] == b"\xff\xd8" and g.podglad(p["id"])[:2] == b"\xff\xd8"


def test_usuwanie_wszystkich_raw_przywracanie_i_na_stale(g):
    w = g.raw_usun()
    assert w["usuniete"] == 2 and len(w["usuniete_sciezki"]) == 2 and not w["pominiete"]
    assert sorted(p.name for p in g.k.iterdir() if p.is_file()) == ["20261221_120000.dng", "20261221_145923.jpg", "20261221_150026.jpg", "20261221_150101.jpg"]
    assert (g.k / "Odłożone" / "RAW" / "20261221_150101.dng").is_file()
    r = g.raw()
    assert r["razem"] == 0 and r["kosz"] == {"n": 2, "bajty": w["bajty"]}
    inne = g.usun([p["id"] for p in g.pliki("2026", None)["pliki"] if p["nazwa"].endswith("145923.jpg")])  # zwykły kosz
    assert g.raw_kosz(False)["n"] == 2 and g.raw()["razem"] == 2 and (g.k / "20261221_150026.DNG").is_file()
    g.raw_usun()
    w = g.raw_kosz(True)
    assert w["n"] == 2 and w["bajty"] > 0 and not w["bledy"] and not (g.k / "Odłożone" / "RAW").exists()
    assert g.raw()["kosz"]["n"] == 0 and "blad" in g.raw_usun()
    assert (g.k / "Odłożone" / "Usunięte" / "20261221_145923.jpg").is_file() and g.cofnij_usuniecie(inne["partia"])["przywrocone"] == 1


def test_raw_zostaje_gdy_jpg_jest_zly(g):
    jpg = g.k / "20261221_150101.jpg"
    jpg.write_bytes(jpg.read_bytes()[:300])                                                # ucięty plik
    w = g.raw_usun()
    assert w["usuniete"] == 1 and "nie da się odczytać" in w["pominiete"][0] and (g.k / "20261221_150101.dng").is_file()
    (g.k / "20261221_150026.jpg").unlink()
    g.raw_kosz(False)
    assert "blad" in g.raw_usun() and (g.k / "20261221_150026.DNG").is_file()


def test_usuniecie_zdjecia_zabiera_jego_raw(g):
    p = next(p for p in g.pliki("2026", None)["pliki"] if p["nazwa"] == "20261221_150101.jpg")
    w = g.usun([p["id"]])
    assert w["usuniete"] == 1 and not (g.k / "20261221_150101.dng").exists() and len(w["usuniete_sciezki"]) == 2
    assert g.pliki("2026", None)["razem"] == 3
    assert g.cofnij_usuniecie(w["partia"])["przywrocone"] == 2 and (g.k / "20261221_150101.dng").is_file()


def test_na_stale_tylko_na_komputerze(g):
    g.raw_usun()
    assert "blad" in galeria.obsluz_usuwanie(g, "/api/g/raw/na-stale", {}, okno=False) and g.raw()["kosz"]["n"] == 2
    assert galeria.obsluz_usuwanie(g, "/api/g/raw/na-stale", {}, okno=True)["n"] == 2


def test_podglad_bez_jpg(g, tmp_path):
    im = analiza.podglad_raw(str(g.k / "20261221_120000.dng"))
    assert max(im.size) == 1200                                                            # największy z podglądów
    _dng(tmp_path / "x.dng", podglad=False)
    with pytest.raises(Exception):
        analiza.podglad_raw(str(tmp_path / "x.dng"))
