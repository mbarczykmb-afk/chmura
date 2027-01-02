"""Ekran „Dziś”, pole poleceń, licznik użycia i szukanie z odmienionymi nazwami."""
import datetime as dt

import pytest
from PIL import Image

from katalogator import aplikacja, dzis, miejsca


@pytest.fixture()
def stan(tmp_path):
    s = aplikacja.Stan(tmp_path / "dane")
    k = tmp_path / "zdj"; k.mkdir()
    d = dt.date.today()
    for nr, rok in enumerate((d.year - 1, d.year - 1, d.year - 3)):
        im = Image.effect_noise((1600, 1200), 60 + nr).convert("RGB")
        e = Image.Exif(); e[0x8769] = {0x9003: f"{rok}:{d.month:02}:{min(d.day, 28) if d.month == 2 else d.day:02} 1{nr}:00:00"}
        im.save(k / f"DSC_{nr}.jpg", exif=e)
    s.przegladarka.ustaw_foldery([str(k)]); s.przegladarka.skanuj();
    for _ in range(200):
        if not s.przegladarka.stan["trwa"]:
            break
        __import__("time").sleep(.05)
    return s


def test_dzis(stan):
    w = dzis.wspomnienia(stan)
    assert w["razem"] == 3 and len(w["pliki"]) == 3
    s = {x["id"]: x for x in dzis.sprawy(stan)}
    assert all(x["przycisk"] and x["akcja"] for x in s.values())
    assert "dyski" not in s
    __import__("shutil").rmtree(stan.przegladarka.foldery()[0])
    assert "dyski" in {x["id"] for x in dzis.sprawy(stan)}
    assert not {"kopia", "strava"} & {x["id"] for x in dzis.sprawy(stan, okno=False)}


def test_uzycie(tmp_path):
    dzis.uzycie_zapisz(tmp_path, {"licz": {"tab:podroze": 2, "zle": "x"}})
    w = dzis.uzycie_zapisz(tmp_path, {"licz": {"tab:podroze": 1}, "ukryte": ["tab:majorka"]})
    assert w["licz"]["tab:podroze"]["n"] == 3 and "zle" not in w["licz"] and w["ukryte"] == ["tab:majorka"]
    assert dzis.uzycie(tmp_path)["ukryte"] == ["tab:majorka"]


@pytest.mark.parametrize("slowo,nazwa", [("Majorki", "Majorka"), ("Maderze", "Madera"), ("Krakowie", "Kraków"), ("Zakopanem", "Zakopane"), ("Włoch", "Włochy"),
                                         ("Gdańsku", "Gdańsk"), ("Warszawie", "Warszawa"), ("Sopocie", "Sopot"), ("Hiszpanii", "Hiszpania"), ("Helu", "Hel")])
def test_odmiana(slowo, nazwa):
    assert miejsca.odmienione(slowo)["nazwa"] == nazwa


def test_odmiana_pospolite():
    assert not miejsca.odmienione("plaży") and not miejsca.odmienione("górach") and not miejsca.odmienione("lesie")


def test_szukanie_zakresu_i_bez_nieznanego_slowa(stan):
    g, r = stan.przegladarka.galeria, dt.date.today().year - 1
    assert g.szukaj(f"{r}-01-01..{r}-12-31")["razem"] == 2
    w = g.szukaj(f"na plażyxx {r}")
    assert w["razem"] == 2 and "plażyxx" in w["opis"]
    assert g.szukaj("plażyxx")["razem"] == 0


def test_ten_sam_port(tmp_path):
    a, _, _ = aplikacja.uruchom_serwer(tmp_path / "a")
    port = a.server_address[1]
    with pytest.raises(OSError):
        aplikacja.uruchom_serwer(tmp_path / "b", port)
    a.server_close()
    b, _, _ = aplikacja.uruchom_serwer(tmp_path / "b", port)
    assert b.server_address[1] == port
    b.server_close()


def test_pasek_nowej_wersji_jest_nad_kazda_nakladka():
    """Wszystko, co zakrywa całe okno (z-index 1500), musi wypychać pasek aktualizacji na wierzch."""
    import re
    from pathlib import Path
    ui = Path(aplikacja.__file__).parent / "ui"
    css = (ui / "index.html").read_text(encoding="utf-8") + (ui / "uklad.css").read_text(encoding="utf-8")
    nakladki = set(re.findall(r"(#[a-z-]+)\{position:fixed;inset:0;top:var\(--nag,0px\);z-index:1500", css)) - {"#galeria-nakladka"}
    reguly = re.findall(r"body:is\(\.galeria-otwarta,:has\((.*?)\)\) \.baner", css)
    assert len(nakladki) >= 4 and len(reguly) == 2
    assert all(f"{n}:not([hidden])" in r for n in nakladki for r in reguly)


def test_wolna_sprawa_nie_zatrzymuje_reszty(stan, monkeypatch):
    """Gotowe sprawy od razu, wolna dochodzi przy dopytaniu i liczy się tylko raz."""
    import threading
    import time
    puszczaj, ile = threading.Event(), []

    def wolne(g):
        ile.append(1); puszczaj.wait(20)
        return [{}, {}]
    monkeypatch.setattr(dzis.twarze, "propozycje", wolne)
    __import__("shutil").rmtree(stan.przegladarka.foldery()[0])
    t0 = time.monotonic()
    w = dzis.sprawy_na_raty(stan)
    assert time.monotonic() - t0 < 5 and w["licze"]
    assert "dyski" in {x["id"] for x in w["sprawy"]} and "pary" not in {x["id"] for x in w["sprawy"]}
    assert dzis.sprawy_na_raty(stan, czekaj=.1)["licze"]      # ponowne otwarcie ekranu nie zaczyna ciężkiej części drugi raz
    puszczaj.set()
    w = dzis.sprawy_na_raty(stan, dalej=True, czekaj=10)
    assert not w["licze"] and "pary" in {x["id"] for x in w["sprawy"]} and len(ile) == 1


def test_osoby_bez_par(stan):
    from katalogator import galeria
    g = stan.przegladarka.galeria
    assert "pary" in galeria.obsluz_api(g, "/api/g/osoby", {}, True)[0]
    assert "pary" not in galeria.obsluz_api(g, "/api/g/osoby", {"bez_par": ["1"]}, True)[0]
