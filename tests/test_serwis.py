"""🧰 Kopia i historia ustawień, kontrola działania, automatyczne wyprawy."""
import io
import json
import time
import zipfile
from datetime import datetime, timedelta

from katalogator import aktualizacje, plik_json, podroze, serwis, wyprawy
from test_madera import stan  # noqa: F401


def test_kopia_ustawien_bez_sekretow(stan, tmp_path):  # noqa: F811
    kat = stan.katalog
    aktualizacje.zapisz_ustawienia(kat, motyw="light", pin_telefonu="9876543", sekret_telefonu="TAJNE", most_klucz="TAJNE2", zdalna_biblioteka="https://x/#k=TAJNE3")
    b = serwis.kopia(kat, {"kat_start": "wybor", "moj_token": "TAJNE4"})
    z = zipfile.ZipFile(io.BytesIO(b))
    calosc = b"".join(z.read(n) for n in z.namelist())
    assert b"TAJNE" not in calosc and b"9876543" not in calosc and json.loads(z.read("program.json"))["motyw"] == "light"
    aktualizacje.zapisz_ustawienia(kat, motyw="dark")
    w = serwis.przywroc(kat, b)
    u = aktualizacje._ustawienia(kat)
    assert w["okno"] == {"kat_start": "wybor"} and u["motyw"] == "light" and u["pin_telefonu"] == "9876543"      # sekrety tego komputera zostają
    assert list(kat.glob("ustawienia-przed-*/program.json"))
    assert "blad" in serwis.przywroc(kat, b"to nie zip")
    zly = io.BytesIO()
    with zipfile.ZipFile(zly, "w") as q:
        q.writestr("opis.json", '{"program":"Katalogator"}'); q.writestr("okno.json", "{}"); q.writestr("../poza.json", "{}"); q.writestr("projekty/../../x/projekt.json", "{}")
    assert serwis.przywroc(kat, zly.getvalue())["plikow"] == 0 and not (kat.parent / "poza.json").exists()


def test_historia_i_cofanie(tmp_path):
    kat = tmp_path / "dane"
    kat.mkdir()
    serwis.sledz_zmiany(kat)
    try:
        aktualizacje.zapisz_ustawienia(kat, motyw="dark", pin_telefonu="1111")
        aktualizacje.zapisz_ustawienia(kat, motyw="light", pin_telefonu="2222", kopia_ostatnia={"czas": 1})
        h = serwis.historia_opis(kat)
        assert len(h) == 1 and h[0]["zmiany"] == [{"co": "Motyw", "bylo": "dark", "jest": "light"}] and "2222" not in (kat / "historia-ustawien.json").read_text()
        assert serwis.cofnij(kat, h[0]["id"]) == {"ok": True}
        u = aktualizacje._ustawienia(kat)
        assert u["motyw"] == "dark" and u["pin_telefonu"] == "2222" and "blad" in serwis.cofnij(kat, "nie-ma")
        plik_json.zapisz(tmp_path / "gdzie-indziej.json", {"a": 1}); plik_json.zapisz(tmp_path / "gdzie-indziej.json", {"a": 2})
        assert len(serwis.historia(kat)) <= 2
    finally:
        plik_json.PO_ZAPISIE.clear()


def test_czy_wszystko_dziala(stan, monkeypatch):  # noqa: F811
    monkeypatch.setattr(aktualizacje, "_pobierz_info", lambda *a: {"tag_name": "v99.0.0"})
    d = {x["nazwa"]: x for x in serwis.diagnostyka(stan)}
    assert d["Wersja programu"]["stan"] == "uwaga" and "99.0.0" in d["Wersja programu"]["opis"] and d["Telefon"]["rada"] and "Kopia zapasowa" in d

    def awaria(*a):
        raise OSError("brak sieci")
    monkeypatch.setattr(aktualizacje, "_pobierz_info", awaria)
    assert any(x["nazwa"] == "Wersja" and "brak sieci" in x["opis"] for x in serwis.diagnostyka(stan))


def _z(d0, dni, c, n=6):
    return [((d0 + timedelta(days=d, minutes=40 * i)).strftime("%Y-%m-%dT%H:%M:%S"), c[0] + i * .02, c[1]) for d in range(dni) for i in range(n)]


def test_wyprawy_same_po_dograniu(tmp_path):
    teraz = datetime.now().replace(hour=8, minute=0)   # wieczorem zdjęcia przechodziłyby na następny dzień
    dom = [z for i in range(40) for z in _z(teraz - timedelta(days=100 + i * 3), 1, (52.2, 21.0), 1)]
    kon = teraz - timedelta(days=30)
    zdj = dom + _z(kon, 3, (32.65, -16.9)) + _z(teraz - timedelta(days=1), 2, (39.55, 2.7))
    assert wyprawy.dodaj_samo(tmp_path, zdj) == 1                       # Majorka jeszcze trwa
    f = podroze.folder_danych(tmp_path) / "sample-trips.json"
    t = json.loads(f.read_text(encoding="utf-8"))["trips"]
    assert len(t) == 1 and t[0]["title"].startswith("Madera") and t[0]["durationDays"] == 3 and wyprawy.dodaj_samo(tmp_path, zdj) == 0
    zdj += _z(kon + timedelta(days=3), 1, (32.7, -16.9))                  # druga osoba dograła ostatni dzień
    assert wyprawy.dodaj_samo(tmp_path, zdj) == 1
    t = json.loads(f.read_text(encoding="utf-8"))["trips"]
    assert len(t) == 1 and t[0]["durationDays"] == 4
    assert wyprawy.usun(tmp_path, t[0]["id"])["usunieto"].startswith("Madera") and "blad" in wyprawy.usun(tmp_path, "x")
    assert wyprawy.dodaj_samo(tmp_path, zdj) == 0 and time.time() > 0     # usunięta nie wraca


def test_nazwa_i_koszty_wyprawy(tmp_path):
    d = podroze.folder_danych(tmp_path)
    d.mkdir(parents=True)
    f = d / "sample-trips.json"
    f.write_text(json.dumps({"trips": [{"id": "a", "title": "Portugalia", "startDate": "2025-12-14", "endDate": "2025-12-20", "zrodlo": "zdjecia", "zdjec": 1}]}), encoding="utf-8")
    assert wyprawy.nazwij(tmp_path, "a", " Święta na Maderze ") == {"ok": True} and "blad" in wyprawy.nazwij(tmp_path, "b", "x")
    w = wyprawy.brakujace(tmp_path, [z for i in range(40) for z in _z(datetime(2025, 6, 1) + timedelta(days=i * 3), 1, (52.2, 21.0), 1)] + _z(datetime(2025, 12, 14, 8), 7, (32.65, -16.9)))["brakujace"]
    assert w[0]["uzupelnia"] and wyprawy.dodaj(tmp_path, [w[0]["id"]]) == {"dodano": 1}
    t = json.loads(f.read_text(encoding="utf-8"))["trips"]
    assert len(t) == 1 and t[0]["title"] == "Święta na Maderze" and t[0]["zdjec"] == 42                    # Twoja nazwa zostaje
    k = {"data": "2025-12-14", "osoby": ["A", "B", "A"], "lista": [{"co": "Auto", "kwota": "100", "kto": "A", "dla": []}, {"co": "x", "kwota": 5, "kto": "Obcy"}]}
    assert wyprawy.zapisz_koszty(tmp_path, k) == {"ok": True}
    assert json.loads((d / "koszty.json").read_text(encoding="utf-8")) == {"2025-12-14": {"osoby": ["A", "B"], "lista": [{"co": "Auto", "kwota": 100.0, "kto": "A", "dla": []}]}}
    assert "blad" in wyprawy.zapisz_koszty(tmp_path, {"data": "x"})
