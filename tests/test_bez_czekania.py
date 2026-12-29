"""Wolny dysk nie blokuje okna: miniatura, która nie zdąży, zwalnia połączenie; strona pyta o nią jeszcze raz."""

import threading
import time
import urllib.request

import pytest

from katalogator import __version__, aplikacja, bez_czekania


@pytest.fixture()
def serwer(tmp_path):
    srv, url, stan = aplikacja.uruchom_serwer(tmp_path / "dane")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield url.split("/?t="), stan
    srv.shutdown()
    srv.server_close()


def test_wynik_za_pozno_zwalnia_i_jest_za_drugim_razem():
    wolno = threading.Event()
    ile = []

    def licz():
        ile.append(1)
        wolno.wait(5)
        return b"obraz", "image/jpeg"
    klucz = f"proba-{time.time()}"
    assert bez_czekania.policz(klucz, licz, 0.05) is None
    assert bez_czekania.policz(klucz, licz, 0.05) is None and len(ile) == 1   # to samo zdjęcie czytane raz
    wolno.set()
    assert bez_czekania.policz(klucz, licz, 2) == ((b"obraz", "image/jpeg"),)


def test_martwy_dysk_nie_zajmuje_miejsc_na_stale(monkeypatch):
    stoi = threading.Event()
    for i in range(bez_czekania.NAJWIECEJ):
        bez_czekania.policz(f"martwy-{i}", stoi.wait, 0)
    assert bez_czekania.policz("inny", lambda: 1, 1) is None        # komplet zajęty
    monkeypatch.setattr(bez_czekania, "MARTWE_S", 0)
    assert bez_czekania.policz("inny", lambda: 1, 1) == (1,)
    stoi.set()


def _pobierz(adres, ciastko=None):
    r = urllib.request.urlopen(urllib.request.Request(adres, headers={"Cookie": ciastko} if ciastko else {}), timeout=20)
    return r.read(), r.headers


def test_miniatura_na_wolnym_dysku(serwer, monkeypatch):
    (baza, token), stan = serwer

    def wolna(self, *_a, **_k):
        time.sleep(3)
        return b"JPEG" * 50, "image/jpeg"
    monkeypatch.setattr(aplikacja.Stan, "podroze_miniatura", wolna)
    adres = f"{baza}/podroze/api/library-mini?id=1&t={token}"
    t0 = time.time()
    tresc, nagl = _pobierz(adres, "kat_ponawia=1")
    assert tresc == bez_czekania.PUSTY and time.time() - t0 < 2.5 and "no-store" in nagl["Cache-Control"]


def test_wyglad_i_skrypty_z_pamieci_przegladarki(serwer):
    (baza, token), _ = serwer
    strona = _pobierz(f"{baza}/galeria?t={token}")[0].decode()
    assert f"/ui/galeria.js?w={__version__}" in strona
    assert "max-age" in _pobierz(f"{baza}/ui/galeria.js?w={__version__}")[1]["Cache-Control"]
    assert "no-store" in _pobierz(f"{baza}/ui/galeria.js")[1]["Cache-Control"]
