"""🩺 Samokontrola po aktualizacji: czy w nowej wersji nadal wczytują się zdjęcia, miniatury, wyprawy, osoby i mapy.

Po każdym starcie zapisujemy liczby (zdjęcia, osoby, wyprawy). Gdy wersja programu jest inna niż poprzednio, porównujemy
je z zapisanymi i czytamy kilka losowych zdjęć. Przy poważnym problemie okno proponuje powrót do poprzedniej wersji.
Kontrola niczego nie zmienia w zdjęciach ani w bazach.
"""
from __future__ import annotations

import random
import re
import sqlite3
import threading
import time
import urllib.request
from pathlib import Path

from . import __version__, filmy, plik_json, podroze
from .logi import LOG

STRONY = ("index.html", "galeria.html", "podroze/index.html")
_blok = threading.Lock()


def _plik(katalog) -> Path:
    return Path(katalog) / "kontrola.json"


def ostatnia(katalog) -> dict:
    try:
        return plik_json.czytaj(_plik(katalog)) or {}
    except (OSError, ValueError):
        return {}


def poprzednia(katalog) -> str | None:
    """Wersja sprzed ostatniej aktualizacji, o ile jest starsza od działającej."""
    from .aktualizacje import wersja_krotka
    w = str(ostatnia(katalog).get("poprzednia") or "")
    return w if re.fullmatch(r"\d+\.\d+\.\d+", w) and wersja_krotka(w) < wersja_krotka(__version__) else None


def brakujace_pliki() -> list[str]:
    """Pliki, do których odwołują się strony programu, a których nie ma w instalacji."""
    from . import galeria
    ui = Path(__file__).parent / "ui"
    brak = []
    for s in STRONY:
        try:
            html = (ui / s).read_text(encoding="utf-8")
        except OSError:
            brak.append(s)
            continue
        for adres in re.findall(r'<(?:script|link|img)\b[^>]*?(?:src|href)="([^"#?]+)', html):
            if re.match(r"[a-z]+:|//", adres):
                continue
            if adres.startswith("/ui/"):
                jest = galeria.plik_ui(adres) is not None
            elif adres.startswith("/"):
                continue                                # adres programu, nie plik
            else:
                jest = adres in podroze.DANE_PLIKI or (ui / s).parent.joinpath(adres).is_file()
            if not jest:
                brak.append(f"{s}: {adres}")
    return brak


def liczby(stan) -> dict:
    w = {"wyprawy": podroze.liczba_wypraw(podroze.folder_danych(stan.katalog) / "sample-trips.json")}
    db = sqlite3.connect(f"file:{Path(stan.przegladarka.baza).as_posix()}?mode=ro", uri=True, timeout=20) if Path(stan.przegladarka.baza).is_file() else None
    if db is None:
        return {**w, "zdjecia": 0, "osoby": 0}
    try:
        for k, sql in (("zdjecia", "SELECT COUNT(*) FROM pliki"), ("osoby", "SELECT COUNT(*) FROM g_osoby WHERE nazwa != ''")):
            try:
                w[k] = db.execute(sql).fetchone()[0]
            except sqlite3.OperationalError:            # świeża baza bez tych tabel
                w[k] = 0
    finally:
        db.close()
    return w


def _przyklady(stan, ile: int = 6) -> tuple[int, int, int]:
    """(sprawdzone, wczytane, na odłączonych dyskach): losowe zdjęcia czytane przez Przeglądarkę."""
    import os
    g = stan.przegladarka.galeria
    db = sqlite3.connect(f"file:{Path(stan.przegladarka.baza).as_posix()}?mode=ro", uri=True, timeout=20)
    try:
        maks = db.execute("SELECT MAX(rowid) FROM pliki").fetchone()[0] or 0
        ids = {}
        for _ in range(ile * 6):
            r = db.execute("SELECT rowid, sciezka FROM pliki WHERE rowid >= ? AND rodzaj='zdjecie' LIMIT 1", (random.randint(1, max(1, maks)),)).fetchone()
            if r:
                ids[r[0]] = r[1]
    except sqlite3.OperationalError:
        return 0, 0, 0
    finally:
        db.close()
    spr = dobre = odl = 0
    for i, sc in list(ids.items()):
        if spr >= ile:
            break
        if not g._wiersz(i):                            # ukryte albo spoza folderów Przeglądarki
            continue
        if not os.path.isfile(sc):
            odl += 1
            continue
        spr += 1
        dobre += bool(g.miniatura(i) and g.podglad(i))
    return spr, dobre, odl


def _mapa() -> bool:
    try:
        with urllib.request.urlopen(urllib.request.Request("https://tile.openstreetmap.org/0/0/0.png", headers={"User-Agent": "Katalogator (kontrola map)"}), timeout=6) as r:
            return r.read(8).startswith(b"\x89PNG")
    except Exception:  # noqa: BLE001 — brak internetu to nie błąd programu
        return False


def sprawdz(stan, po_aktualizacji: bool = False) -> dict:
    """Sprawdza i zapisuje wynik: {wersja, czas, poziom, punkty: [{nazwa, stan, opis}], liczby, poprzednia}."""
    with _blok:
        dawne = ostatnia(stan.katalog)
        p: list[dict] = []

        def d(nazwa, st, opis):
            p.append({"nazwa": nazwa, "stan": st, "opis": opis})

        def proba(nazwa, f):
            try:
                f()
            except Exception as e:  # noqa: BLE001 — jedna nieudana kontrola nie zatrzymuje reszty
                LOG.exception("Samokontrola: %s", nazwa)
                d(nazwa, "blad", f"Błąd: {type(e).__name__}: {e}")

        def strony():
            brak = brakujace_pliki()
            d("Okno programu", "blad" if brak else "ok", "Brakuje plików: " + ", ".join(brak[:4]) if brak else "Wszystkie pliki na miejscu.")
        n: dict = {}

        def dane():
            n.update(liczby(stan))
            bylo = dawne.get("liczby") or {}
            for k, nazwa in (("zdjecia", "Zdjęcia i filmy"), ("osoby", "Podpisane osoby"), ("wyprawy", "Wyprawy")):
                b, j = int(bylo.get(k) or 0), n[k]
                if po_aktualizacji and b and j < b * .5:
                    d(nazwa, "blad", f"Przed aktualizacją było {b}, teraz jest {j}.")
                elif po_aktualizacji and b - j > max(5, b * .05):
                    d(nazwa, "uwaga", f"Przed aktualizacją było {b}, teraz jest {j}.")
                else:
                    d(nazwa, "ok", str(j))

        def zdjecia():
            spr, dobre, odl = _przyklady(stan)
            if spr:
                d("Wczytywanie zdjęć", "ok" if dobre == spr else "blad" if dobre < spr / 2 else "uwaga", f"Wczytano {dobre} z {spr} losowych zdjęć.")
            elif odl:
                d("Wczytywanie zdjęć", "uwaga", "Dyski ze zdjęciami są odłączone, więc nie było czego sprawdzić.")

        def film():
            d("Filmy", "ok" if filmy.ffmpeg() else "uwaga", "Odtwarzanie działa." if filmy.ffmpeg() else "Brak składnika ffmpeg: część filmów się nie odtworzy.")

        def mapy():
            ok = _mapa()
            d("Mapy", "ok" if ok else "uwaga", "Serwer map odpowiada." if ok else "Serwer map nie odpowiada. Sprawdź internet.")
        for nazwa, f in (("Okno programu", strony), ("Dane", dane), ("Wczytywanie zdjęć", zdjecia), ("Filmy", film), ("Mapy", mapy)):
            proba(nazwa, f)
        poziom = "blad" if any(x["stan"] == "blad" for x in p) else "uwaga" if any(x["stan"] == "uwaga" for x in p) else "ok"
        # przy błędzie zostają liczby sprzed aktualizacji: następna kontrola też ma je z czym porównać
        w = {"wersja": __version__, "czas": time.time(), "poziom": poziom, "punkty": p, "po_aktualizacji": po_aktualizacji,
             "liczby": (dawne.get("liczby") or n) if poziom == "blad" else n,
             "poprzednia": dawne.get("wersja") if dawne.get("wersja") not in (None, __version__) else dawne.get("poprzednia")}
        plik_json.zapisz(_plik(stan.katalog), w)
        w["powrot"] = poprzednia(stan.katalog)
        LOG.info("Samokontrola %s: %s", __version__, "; ".join(f"{x['nazwa']}: {x['stan']} ({x['opis']})" for x in p))
        return w


def stan_okna(katalog) -> dict:
    """Ostatni wynik dla okna, razem z wersją, do której można wrócić."""
    return {**ostatnia(katalog), "powrot": poprzednia(katalog)}


def po_starcie(stan, opoznienie: float = 45) -> None:
    """Po aktualizacji pełna kontrola, a przy zwykłym starcie tylko świeże liczby do następnego porównania."""
    o = ostatnia(stan.katalog)
    nowa = bool(o.get("wersja")) and o["wersja"] != __version__

    def praca():
        try:
            if nowa or not o or o.get("poziom") == "blad":
                sprawdz(stan, nowa or bool(o.get("po_aktualizacji")))
            else:
                plik_json.zapisz(_plik(stan.katalog), {**o, "liczby": liczby(stan)})
        except Exception:  # noqa: BLE001
            LOG.exception("Samokontrola")
    t = threading.Timer(opoznienie, praca)
    t.daemon = True
    t.start()
