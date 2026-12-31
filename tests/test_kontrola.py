"""🩺 Samokontrola po aktualizacji i powrót do poprzedniej wersji."""
import json

import pytest
from PIL import Image

from katalogator import __version__, aktualizacje, aplikacja, kontrola, plik_json, podroze, skaner, twarze


@pytest.fixture
def stan(tmp_path, monkeypatch):
    monkeypatch.setattr(kontrola, "_mapa", lambda: True)
    k = tmp_path / "zdj"
    k.mkdir()
    s = aplikacja.Stan(tmp_path / "dane")
    s.przegladarka.ustaw_foldery([str(k)])
    db = skaner.otworz_baze(s.przegladarka.baza)
    twarze.przygotuj(db)
    for i in range(20):
        Image.new("RGB", (1600, 1200), (i * 10, 90, 120)).save(k / f"{i}.jpg")
        skaner.dodaj_plik(db, str(k / f"{i}.jpg"), str(k))
    db.execute("UPDATE pliki SET rodzaj='zdjecie', data='2025-06-01T10:00:00', zrodlo_daty='exif'")
    db.execute("INSERT INTO g_osoby(nazwa) VALUES ('Anna'),('')")
    db.commit()
    db.close()
    f = podroze.folder_danych(s.katalog)
    f.mkdir(parents=True, exist_ok=True)
    (f / "sample-trips.json").write_text(json.dumps({"trips": [{"id": "a"}, {"id": "b"}]}), encoding="utf-8")
    return s


def test_pliki_stron_sa_w_programie():
    assert kontrola.brakujace_pliki() == []


def test_kontrola_i_porownanie_po_aktualizacji(stan):
    w = kontrola.sprawdz(stan)
    st = {x["nazwa"]: x for x in w["punkty"]}
    assert w["liczby"] == {"wyprawy": 2, "zdjecia": 20, "osoby": 1} and st["Wczytywanie zdjęć"]["stan"] == "ok", st
    assert w["powrot"] is None
    # poprzednia wersja znała 90 zdjęć: po aktualizacji zniknęła większość
    plik_json.zapisz(kontrola._plik(stan.katalog), {**w, "wersja": "1.2.3", "liczby": {"zdjecia": 90, "osoby": 1, "wyprawy": 2}})
    w = kontrola.sprawdz(stan, True)
    assert w["poziom"] == "blad" and w["powrot"] == "1.2.3" and w["liczby"]["zdjecia"] == 90
    assert any("było 90, teraz jest 20" in x["opis"] for x in w["punkty"])
    # kolejne kontrole nadal pamiętają, do czego wrócić
    assert kontrola.sprawdz(stan, True)["powrot"] == "1.2.3"


def test_odlaczony_dysk_to_nie_blad(stan, tmp_path):
    (tmp_path / "zdj").rename(tmp_path / "odlaczony")
    w = kontrola.sprawdz(stan, True)
    assert {x["nazwa"]: x["stan"] for x in w["punkty"]}["Wczytywanie zdjęć"] == "uwaga"


def test_powrot_do_poprzedniej(stan, monkeypatch):
    assert "Nie znam" in stan.wroc_do_poprzedniej(None)
    plik_json.zapisz(kontrola._plik(stan.katalog), {"wersja": __version__, "poprzednia": "1.2.3"})
    adresy = []
    monkeypatch.setattr(stan, "zainstaluj_aktualizacje", lambda url, z: adresy.append(url))
    assert stan.wroc_do_poprzedniej(None) is None
    assert adresy == ["https://github.com/mbarczykmb-afk/chmura/releases/download/v1.2.3/Katalogator-Setup-1.2.3.exe"]
    assert aktualizacje._ustawienia(stan.katalog)["pomin_wersje"] == __version__
    # ta wersja nie jest już sama proponowana, ale „Sprawdź teraz” ją pokaże
    info = lambda: {"tag_name": "v99.0.0"}   # noqa: E731
    aktualizacje.zapisz_ustawienia(stan.katalog, pomin_wersje="99.0.0")
    assert not aktualizacje.sprawdz(stan.katalog, pobierz=info)["nowa"] and aktualizacje.sprawdz(stan.katalog, wymus=True, pobierz=info)["nowa"]
    for zla in ("../../x", "99.0.0", None):
        plik_json.zapisz(kontrola._plik(stan.katalog), {"wersja": __version__, "poprzednia": zla})
        assert kontrola.poprzednia(stan.katalog) is None
