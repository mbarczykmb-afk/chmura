"""👤 Kto zrobił zdjęcie: dwa takie same telefony, folder źródłowy, telefon, osoba domyślna i ręczne poprawki."""
import re
import time
from collections import Counter

from katalogator import autorzy, galeria, skaner, zdjecia_wypraw

OSOBY = [{"id": "ala", "nazwa": "Ala", "wzorce": ["\\homes\\ala\\"]}, {"id": "ola", "nazwa": "Ola", "wzorce": ["/homes/ola/"]}, {"id": "jan", "nazwa": "Jan", "wzorce": []}]


def _p(s, aparat="Tel X", data="2026-12-20T10:00:00", rodzaj="zdjecie", rozmiar=1):
    return {"sciezka": s, "aparat": aparat, "data": data, "rodzaj": rodzaj, "rozmiar": rozmiar}


def test_skroty_bez_powtorzen():
    assert autorzy.skroty([{"id": "a", "nazwa": "Marek"}, {"id": "b", "nazwa": "Magda"}, {"id": "c", "nazwa": "Ola Nowak"}, {"id": "d", "nazwa": "Marta"}]) == \
        {"a": "M", "b": "Ma", "c": "ON", "d": "Mar"}


def test_folder_rozstrzyga_przy_takich_samych_telefonach():
    skad = {"1": ["U:\\B\\1", "\\\\nas\\homes\\Ala\\MobileBackup\\1"], "2": ["U:\\B\\2", "\\\\nas\\homes\\ola\\Photos\\DCIM\\2"],
            "3": ["U:\\B\\3", "\\\\nas\\homes\\ala\\Album\\3", "\\\\nas\\homes\\ola\\DCIM\\3"], "4": ["U:\\B\\4"], "5": ["U:\\B\\5"]}
    w = autorzy.rozpoznaj([_p(k) for k in "1234"] + [_p("5", aparat="")], OSOBY, "jan", lambda p: skad[p["sciezka"]], lambda s: "")
    assert w["1"] == ("ala", "folder") and w["2"] == ("ola", "folder")
    assert w["3"][0] == "ola"               # ten sam plik w albumie Ali i w telefonie Oli
    assert "4" not in w and "5" not in w     # ten sam model bez śladu pochodzenia i obrazek bez aparatu: nie zgadujemy


def test_ten_sam_model_rozroznia_sygnatura_albo_zostaje_bez_oznaczenia():
    pl = [_p(f"a{i}") for i in range(10)] + [_p(f"o{i}") for i in range(10)] + [_p("nowe-a"), _p("nowe-o"), _p("obce"), _p("dawne", data="2020-01-01T10:00:00")]
    skad = lambda p: [{"a": "\\homes\\ala\\DCIM\\", "o": "\\homes\\ola\\DCIM\\"}.get(p["sciezka"][0], "") if p["sciezka"][1:].isdigit() else p["sciezka"]]  # noqa: E731
    w = autorzy.rozpoznaj(pl, OSOBY, "jan", skad, lambda s: {"a": "v1|A", "o": "v2|O"}.get(s[0] if s[1:].isdigit() else s[-1] if "-" in s else "", "v9|Z"))
    assert w["nowe-a"] == ("ala", "telefon") and w["nowe-o"] == ("ola", "telefon")
    assert "obce" not in w and "dawne" not in w
    w = autorzy.rozpoznaj(pl, OSOBY, "jan", skad, lambda s: "v1|")       # identyczne telefony: nie zgadujemy
    assert "nowe-a" not in w and Counter(a for a, _ in w.values()) == {"ala": 10, "ola": 10}


def test_model_jednej_osoby_i_filmy():
    pl = [_p(f"a{i}", aparat="Tel A") for i in range(12)] + [_p("x", aparat="Tel A"), _p("f", aparat="", rodzaj="film")]
    w = autorzy.rozpoznaj(pl, OSOBY, "jan", lambda p: ["\\homes\\ala\\DCIM\\"] if p["sciezka"][0] == "a" else [], lambda s: "")
    assert w["x"] == ("ala", "telefon") and w["f"] == ("jan", "reszta")


def _rodzina(telefony=False):
    """Ala i Ola mają taki sam telefon, a w ich PhotoLibrary są zdjęcia ze starszych telefonów; reszta zdjęć jest Jana."""
    dom, ola = "\\\\nas\\homes\\ala\\Photos\\", "\\\\nas\\homes\\ola\\Photos\\MobileBackup\\"
    pl, skad = [], {}
    for n, ile, ap, zr in (("jan", 400, "S23", "N:\\"), ("stare", 300, "Aparat", "X:\\Photos\\"), ("dawne", 70, "S9", dom + "PhotoLibrary\\"), ("olina", 40, "S25", ola.replace("MobileBackup", "PhotoLibrary")), ("przeslane", 90, "S23", dom + "MobileBackup\\"),
                           ("ala", 80, "S25", dom + "MobileBackup\\"), ("ola", 60, "S25", ola), ("zrzut", 5, "", ola), ("mem", 5, "", dom + "PhotoLibrary\\"), ("nic", 9, "S25", "N:\\")):
        for i in range(ile):
            s = f"{n}{i}"
            pl.append(_p(s, aparat=ap, data=f"20{21 + i % 6 if ap != 'S25' else 26}-12-20T10:00:00"))
            skad[s] = ["U:\\B\\" + s, zr + s]
    os_ = [{**o, "telefony": {"ala": ["S25"], "ola": ["S25"]}.get(o["id"], [])} for o in OSOBY] if telefony else OSOBY
    w = autorzy.rozpoznaj(pl, os_, "jan", lambda p: skad[p["sciezka"]], lambda s: "")
    return Counter((s.rstrip("0123456789"), a) for s, (a, _) in w.items())


def test_biblioteka_osoby_nalezy_do_niej_a_przeslane_zdjecia_do_autora():
    ma = {("jan", "jan"): 400, ("stare", "jan"): 300, ("przeslane", "jan"): 90, ("ala", "ala"): 80, ("ola", "ola"): 60, ("dawne", "ala"): 70, ("olina", "ola"): 40, ("zrzut", "ola"): 5}
    assert _rodzina() == ma                    # telefony rozpoznane same
    assert _rodzina(telefony=True) == ma       # telefony wskazane w oknie


def test_pomylka_w_oknie_reszta_poprawia_sie_raz(tmp_path):
    from types import SimpleNamespace
    st = SimpleNamespace(katalog=tmp_path, projekt={"nazwa": "Łucja"})
    p = tmp_path / "autorzy.json"
    osoby = [{"id": "ala", "nazwa": "Ala", "wzorce": ["\\homes\\ala\\"]}, {"id": "lucja", "nazwa": "Lucja", "wzorce": []}]
    autorzy.plik_json.zapisz(p, {"osoby": osoby, "domyslna": "ala"})
    assert autorzy.popraw_domyslna(st) and autorzy.wczytaj(tmp_path)["domyslna"] == "lucja"
    autorzy.zapisz(tmp_path, {"osoby": [{**osoby[0], "domyslna": True}, osoby[1]]})      # świadomy wybór w nowym oknie zostaje
    assert not autorzy.popraw_domyslna(st) and autorzy.wczytaj(tmp_path)["domyslna"] == "ala"


def test_wersja_telefonu_tylko_gdy_widac_obie_osoby_i_poprawka_przechodzi_na_wyjazd():
    os_ = [{**OSOBY[0], "telefony": ["S25"]}, {**OSOBY[1], "telefony": ["S25"]}, OSOBY[2]]
    def zdj(s, dz, g=10, lat=50.28, lon=19.56):  # noqa: E301
        return {**_p(s, aparat="S25", data=f"2026-11-{dz:02}T{g}:00:00"), "lat": lat, "lon": lon}
    skad = lambda p: [{"a": "\\homes\\ala\\DCIM\\", "o": "\\homes\\ola\\DCIM\\"}.get(p["sciezka"][0], "N:\\")]  # noqa: E731
    # Ola ma już nową wersję; Ali nie widać po aktualizacji, więc wyjazd z nową wersją nie jest automatycznie Oli
    pl = [zdj("a1", 10), zdj("o1", 24), zdj("o2", 28)] + [zdj(f"w{g}", 26, g, 52.23, 21.0) for g in range(10, 15)]
    wersja = lambda s: "v1|M" if s == "a1" else "v2|M"  # noqa: E731
    assert not [s for s in autorzy.rozpoznaj(pl, os_, "jan", skad, wersja) if s[0] == "w"]
    w = autorzy.rozpoznaj(pl, os_, "jan", skad, wersja, None, {"w12": "ala"})                  # jedna ręczna poprawka wystarcza na wyjazd
    assert {w[f"w{g}"] for g in (10, 11, 13, 14)} == {("ala", "obok")} and w["o1"][0] == "ola"
    # błędny folder też da się poprawić jednym zdjęciem, ale tam, gdzie zdjęcia robiły obie osoby, poprawka niczego nie przestawia
    pl2 = [zdj(f"o{g}", 26, g, 52.23, 21.0) for g in range(10, 14)]
    assert {a for a, _ in autorzy.rozpoznaj(pl2, os_, "jan", skad, wersja, None, {"o10": "ala"}).values()} == {"ala", "ola"}
    assert [autorzy.rozpoznaj(pl2, os_, "jan", skad, wersja, None, {"o10": "ala"})[f"o{g}"][0] for g in (11, 12, 13)] == ["ala"] * 3
    w = autorzy.rozpoznaj(pl2 + [zdj("a5", 26, 12, 52.23, 21.0), zdj("a6", 26, 13, 52.23, 21.0)], os_, "jan", skad, wersja, None, {"o10": "ala"})
    assert w["o11"] == ("ola", "folder")


def test_film_z_mieszanej_kopii_po_zdjeciach_z_tej_samej_chwili():
    pl = [_p(f"s23-{i}", aparat="S23", data=f"2026-12-26T10:2{i}:00") for i in range(5)] + [_p(f"s25-{i}", aparat="S25", data=f"2026-12-25T19:2{i}:00") for i in range(5)]
    pl += [_p("f1", aparat="", rodzaj="film", data="2026-12-26T10:23:30"), _p("f2", aparat="", rodzaj="film", data="2026-12-25T19:25:17"), _p("f3", aparat="", rodzaj="film", data="2026-12-24T12:00:00")]
    os_ = [{**OSOBY[0], "telefony": ["S25"]}, OSOBY[2]]
    pl += [_p(f"jan{i}", aparat="S23", data="2020-05-05T10:00:00") for i in range(40)]        # S23 jest Jana, u Ali leżą zdjęcia przesłane
    w = autorzy.rozpoznaj(pl, os_, "jan", lambda p: ["N:\\" if p["sciezka"].startswith("jan") else "\\homes\\ala\\DCIM\\"], lambda s: "")
    assert w["f1"] == ("jan", "obok") and w["f2"] == ("ala", "obok") and "f3" not in w
    assert w["s23-0"][0] == "jan" and w["s25-0"][0] == "ala"


def _baza(plik, wiersze, dziennik=()):
    db = skaner.otworz_baze(plik)
    with db:
        for s, ap, lat in wiersze:
            db.execute("INSERT INTO pliki (korzen,skan,rozszerzenie,sciezka,wzgledna,rozmiar,mtime,rodzaj,data,aparat,lat,lon,zrodlo_daty) VALUES ('/b',1,'.jpg',?,?,7,1,'zdjecie','2026-12-20T10:00:00',?,?,?,'exif')",
                       (s, re.split(r"[\\/]", s)[-1], ap, lat, lat))
        for z, c in dziennik:
            db.execute("INSERT INTO wykonanie (partia,plan_id,zrodlo,cel,tryb,usuniete,rozmiar,mtime,czas,cofniete) VALUES ('p',1,?,?,'przenies',0,7,1,'2026-12-27',0)", (z, c))
    db.close()


def test_caly_przebieg_filtr_reczne_i_wyprawy(tmp_path, monkeypatch):
    monkeypatch.setattr(autorzy, "w_tle", lambda stan: True)
    from katalogator import aplikacja
    srv, _url, s = aplikacja.uruchom_serwer(tmp_path / "dane")
    b, c = tmp_path / "b", tmp_path / "c"
    b.mkdir(), c.mkdir()
    P = lambda f, n: str(f / n)  # noqa: E731 — ukośniki jak w systemie (Windows)
    s.przegladarka.ustaw_foldery([str(b), str(c)])
    try:
        _baza(s.przegladarka.baza, [(P(b, "1.jpg"), "Tel X", 32.1), (P(b, "2.jpg"), "Tel X", 33.1), (P(b, "3.jpg"), "Tel Y", 34.1), (P(b, "4.jpg"), None, None)])
        _baza(s.baza, [], [("\\\\nas\\homes\\ala\\DCIM\\1.jpg", P(b / "tmp", "1.jpg")), (P(b / "tmp", "1.jpg"), P(b, "1.jpg")), ("\\\\nas\\homes\\ola\\DCIM\\2.jpg", P(b, "2.jpg"))])
        assert {o["nazwa"] for o in autorzy.propozycja(s)["osoby"]} >= {"Ala", "Ola"}
        assert "blad" in autorzy.zapisz(s.katalog, {"osoby": []})
        autorzy.zapisz(s.katalog, {"osoby": [{**o, "domyslna": o["id"] == "jan"} for o in OSOBY]})
        assert autorzy.przelicz(s) == {"ala": 1, "ola": 1, "jan": 1, "bez": 1}
        g = s.galeria("przegladarka")

        def lista(aut=""):
            r, _ = galeria.obsluz_api(g, "/api/g/pliki", {"rok": ["2026"], "aut": [aut]}, okno=True)
            return {p["nazwa"]: p["autor"] for p in r["pliki"]}
        assert lista() == {"1.jpg": "ala", "2.jpg": "ola", "3.jpg": "jan", "4.jpg": None}
        assert set(lista("ala")) == {"1.jpg"} and set(lista("~")) == {"4.jpg"}
        st, _ = galeria.obsluz_api(g, "/api/g/autorzy", {"aut": ["ala"], "ustawienia": ["1"]}, okno=True)
        assert [(o["skrot"], o["n"]) for o in st["osoby"]] == [("A", 1), ("O", 1), ("J", 1)] and st["bez"] == 1
        telefon, _ = galeria.obsluz_api(g, "/api/g/autorzy", {"ustawienia": ["1"]}, okno=False)
        assert "wzorce" not in telefon["osoby"][0]                     # telefon nie widzi ścieżek
        assert len(zdjecia_wypraw.polozenia(s)) == 1                   # wyprawy tylko ze zdjęć osoby domyślnej
        db = skaner.otworz_baze(s.przegladarka.baza)
        rid = db.execute("SELECT rowid FROM pliki WHERE sciezka=?", (P(b, "4.jpg"),)).fetchone()[0]
        assert galeria.obsluz_post(g, "/api/g/autor", {"ids": [rid], "autor": "ola"})["n"] == 1
        assert "blad" in galeria.obsluz_post(g, "/api/g/autor", {"ids": [rid], "autor": "nikt"})
        with db:
            db.execute("UPDATE pliki SET sciezka=? WHERE sciezka=?", (P(c, "4.jpg"), P(b, "4.jpg")))      # plik przeniesiony
        db.close()
        autorzy.przelicz(s)
        assert lista("ola") == {"2.jpg": "ola", "4.jpg": "ola"}
    finally:
        galeria._FILTR.autor = ""      # filtr jest wspólny dla wątku testów
        srv.server_close()


def test_kazde_czyszczenie_filtrow_obejmuje_autora():
    from pathlib import Path
    for plik in ("galeria.py", "aplikacja.py"):
        for w in (Path(galeria.__file__).parent / plik).read_text(encoding="utf-8").splitlines():
            if re.search(r"_FILTR\.pora = .*None", w):
                raise AssertionError(w)
            if "_FILTR.pora," in w:
                assert "_FILTR.autor" in w, w


def test_wyprawy_dopiero_po_oznaczeniu(monkeypatch):
    kolejnosc = []
    monkeypatch.setattr(autorzy, "przelicz", lambda s: kolejnosc.append("autorzy") or {})
    autorzy.w_tle(None, lambda: kolejnosc.append("wyprawy"))
    t0 = time.time()
    while len(kolejnosc) < 2 and time.time() - t0 < 10:
        time.sleep(0.01)
    assert kolejnosc == ["autorzy", "wyprawy"] and not autorzy._stan["trwa"]
