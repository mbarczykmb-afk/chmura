"""👤 Kto zrobił zdjęcie: inicjały na miniaturach i filtr osób w Przeglądarce.

Dwa takie same telefony mają w EXIF ten sam model, więc o autorze decyduje przede wszystkim to, SKĄD plik przyszedł: dziennik
porządkowania pamięta folder źródłowy każdego pliku (kopia telefonu tej, a nie innej osoby). Kolejność:
1. oznaczenie ręczne; 2. folder pliku albo jego źródła; 3. telefon: model używany tylko przez jedną osobę, a przy takich
samych modelach wersja oprogramowania i numer matrycy porównane ze zdjęciami znanych osób z tych samych dni;
4. osoba domyślna („reszta”). Gdy dwa jednakowe telefony są nie do odróżnienia, zdjęcie zostaje bez oznaczenia, a nie zgadnięte.
"""
from __future__ import annotations

import logging
import os
import re
import sqlite3
import threading
import time
import unicodedata
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

from . import duplikaty, plik_json, skaner

LOG = logging.getLogger("katalogator.autorzy")
STAN = None            # aplikacja.Stan: ustawiane przy starcie programu
SCHEMAT = """
CREATE TABLE IF NOT EXISTS g_autorzy (sciezka TEXT PRIMARY KEY, autor TEXT NOT NULL, zrodlo TEXT NOT NULL, klucz TEXT);
CREATE INDEX IF NOT EXISTS g_autorzy_autor ON g_autorzy(autor);
CREATE TABLE IF NOT EXISTS g_sygnatury (sciezka TEXT PRIMARY KEY, sygnatura TEXT NOT NULL);
"""
OKNO_DNI, PROBEK, MAKS_ODCZYTOW = 21, 30, 6000   # odczyty EXIF na jedno przeliczenie; reszta przy następnym
_KOPIA_TEL = re.compile(r"dcim|mobilebackup|camera", re.I)
_HOMES = re.compile(r"[\\/]homes?[\\/]([^\\/]+)[\\/]", re.I)
_stan = {"trwa": False, "komunikat": "", "blad": "", "wynik": None}
_blok = threading.Lock()
_po: list = []


# --- ustawienia ---------------------------------------------------------------------------------------------------------
def _plik(katalog) -> Path:
    return Path(katalog) / "autorzy.json"


def wczytaj(katalog) -> dict:
    d = plik_json.czytaj(_plik(katalog)) or {}
    return {"osoby": [o for o in d.get("osoby") or [] if o.get("id") and o.get("nazwa")], "domyslna": d.get("domyslna") or ""}


def _bez_ogonkow(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", t.replace("ł", "l").replace("Ł", "L")) if not unicodedata.combining(c)).lower()


def skroty(osoby: list[dict]) -> dict[str, str]:
    """Inicjał, a gdy się powtarza, dwie albo trzy pierwsze litery."""
    w = {}
    for o in osoby:
        n = o["nazwa"].strip()
        slowa = n.split()
        for s in (["".join(x[0] for x in slowa[:2]).upper()] if len(slowa) > 1 else [n[:1].upper()]) + [n[:2].capitalize(), n[:3].capitalize(), n[:4].capitalize()]:
            if s not in w.values():
                w[o["id"]] = s
                break
        else:
            w[o["id"]] = n[:4]
    return w


def zapisz(katalog, dane: dict) -> dict:
    stare = {o["id"] for o in wczytaj(katalog)["osoby"]}
    osoby, zajete = [], set()
    for o in dane.get("osoby") if isinstance(dane.get("osoby"), list) else []:
        nazwa = " ".join(str(o.get("nazwa") or "").split())[:40]
        if not nazwa:
            continue
        id_ = str(o.get("id") or "") if str(o.get("id") or "") in stare else ""
        id_ = id_ or re.sub(r"[^a-z0-9]+", "-", _bez_ogonkow(nazwa)).strip("-") or "osoba"
        while id_ in zajete:
            id_ += "2"
        zajete.add(id_)
        osoby.append({"id": id_, "nazwa": nazwa, "wzorce": [w for w in (" ".join(str(x).split())[:200] for x in o.get("wzorce") or []) if len(w) > 2][:20],
                      "domyslna": bool(o.get("domyslna"))})
    if not osoby:
        return {"blad": "Wpisz przynajmniej jedną osobę."}
    dom = next((o["id"] for o in osoby if o.pop("domyslna")), "")
    for o in osoby:
        o.pop("domyslna", None)
    d = {"osoby": osoby[:12], "domyslna": dom}
    plik_json.zapisz(_plik(katalog), d)
    return d


def _bazy_projektow(stan) -> list[str]:
    return [b for b in (str(stan.projekty.baza(p["id"])) for p in stan.projekty.skrot()) if os.path.isfile(b)]


def _dziennik(stan) -> list[tuple]:
    """(źródło, cel, rozmiar) wszystkich uporządkowanych plików, po kolei."""
    w = []
    for b in _bazy_projektow(stan):
        db = skaner.otworz_baze(b)
        try:
            w += [tuple(r) for r in db.execute("SELECT zrodlo, cel, rozmiar FROM wykonanie WHERE cofniete=0 ORDER BY id")]
        except sqlite3.OperationalError:
            pass
        finally:
            db.close()
    return w


def propozycja(stan) -> dict:
    """Osoby z nazw folderów kopii („\\\\serwer\\homes\\ala\\…”); osoba domyślna = nazwa projektu, jeśli to jedno słowo."""
    foldery = Counter()
    for p in stan.projekty.skrot():
        for z in p.get("zrodla") or []:
            m = _HOMES.search(str(z.get("sciezka") if isinstance(z, dict) else z) + "\\")
            if m:
                foldery[m.group(1)] += 1
    for z, _, _ in _dziennik(stan):
        m = _HOMES.search(z)
        if m:
            foldery[m.group(1)] += 1
    osoby = {}
    for f, _ in foldery.most_common(10):
        osoby.setdefault(_bez_ogonkow(f), {"nazwa": f[:1].upper() + f[1:], "wzorce": [f"\\homes\\{f}\\"], "domyslna": False})
    n = str((getattr(stan, "projekt", None) or {}).get("nazwa") or "").strip()
    if n and " " not in n and n.isalpha():
        o = osoby.setdefault(_bez_ogonkow(n), {"nazwa": n, "wzorce": [], "domyslna": True})
        o["nazwa"], o["domyslna"] = n, True
    return {"osoby": list(osoby.values())}


# --- rozpoznawanie ------------------------------------------------------------------------------------------------------
def _nazwa(s: str) -> str:
    return re.split(r"[\\/]", s)[-1].lower()


def _norm(s: str) -> str:
    return str(s).replace("/", "\\").lower()


def _z_folderu(sciezki, osoby: list[dict]) -> str:
    """Autor z folderów, którymi plik szedł. Ten sam plik z kopii dwóch osób (przesłany): wygrywa kopia z telefonu, a nie album."""
    glosy = Counter()
    for s in sciezki:
        n = _norm(s)
        for o in osoby:
            if any(_norm(w) in n for w in o["wzorce"]):
                glosy[o["id"]] += 10 if _KOPIA_TEL.search(n) else 1
                break
    l = glosy.most_common(2)
    return l[0][0] if l and (len(l) == 1 or l[0][1] > l[1][1]) else ""


def sygnatura(sciezka: str) -> str:
    """Wersja oprogramowania i numer matrycy z EXIF — to, czym różnią się dwa telefony tego samego modelu."""
    try:
        from PIL import Image
        with Image.open(sciezka) as im:
            ex = im.getexif()
            uid = str(ex.get_ifd(0x8769).get(0xA420) or "").strip("\x00 ")
            return f"{str(ex.get(0x0131) or '').strip(chr(0) + ' ')}|{uid[:12]}"
    except Exception:  # noqa: BLE001 — nieczytelny / odłączony: bez sygnatury
        return ""


def _dzien(d) -> int:
    try:
        return date.fromisoformat(str(d)[:10]).toordinal()
    except ValueError:
        return 0


def rozpoznaj(pliki: list[dict], osoby: list[dict], domyslna: str, skad, podpis) -> dict[str, tuple[str, str]]:
    """{ścieżka: (autor, z czego wiadomo)}. `skad(plik)` → foldery, którymi szedł; `podpis(ścieżka)` → sygnatura telefonu."""
    wynik: dict[str, tuple[str, str]] = {}
    znane, reszta = defaultdict(lambda: defaultdict(list)), []
    for p in pliki:
        a = _z_folderu(skad(p), osoby)
        if a:
            wynik[p["sciezka"]] = (a, "folder")
            if p["aparat"]:
                znane[p["aparat"]][a].append(p)
        else:
            reszta.append(p)
    dni: dict[tuple, dict] = {}                            # (model, dzień) → sygnatury zdjęć znanych osób z podobnych dni
    for p in reszta:
        kto = znane.get(p["aparat"]) if p["aparat"] else None
        razem = sum(map(len, kto.values())) if kto else 0
        glowny = max(kto, key=lambda a: len(kto[a])) if kto else ""
        if razem >= 10 and len(kto[glowny]) >= 0.95 * razem:
            wynik[p["sciezka"]] = (glowny, "telefon")
            continue
        if razem >= 10 and p["rodzaj"] == "zdjecie":      # ten sam model u kilku osób
            d = _dzien(p["data"])
            if not d:
                continue
            sygn = dni.get((p["aparat"], d))
            if sygn is None:
                sygn = dni[(p["aparat"], d)] = defaultdict(set)
                for a, l in kto.items():
                    blisko = sorted((abs(_dzien(q["data"]) - d), q["sciezka"]) for q in l if q["rodzaj"] == "zdjecie")
                    for ile, sc in blisko[:PROBEK]:
                        if ile <= OKNO_DNI:
                            sygn[podpis(sc)].add(a)
                sygn.pop("", None)
            moja = podpis(p["sciezka"])
            autorzy = sygn.get(moja, set()) if moja.strip("|") else set()
            porownane = set().union(*sygn.values()) if sygn else set()
            if len(autorzy) == 1 and len(porownane) > 1:
                wynik[p["sciezka"]] = (next(iter(autorzy)), "telefon")
            continue                                       # nie do odróżnienia: lepiej bez oznaczenia niż zgadywać
        if domyslna and (p["aparat"] or p["rodzaj"] == "film"):
            wynik[p["sciezka"]] = (domyslna, "reszta")
    return wynik


def przelicz(stan) -> dict:
    """Oznacza wszystkie bazy: Przeglądarkę i projekty. Ręczne oznaczenia zostają i idą za przeniesionym plikiem."""
    u = wczytaj(stan.katalog)
    if not u["osoby"]:
        return {}
    skad_cel, skad_klucz = defaultdict(list), defaultdict(set)
    for z, c, r in _dziennik(stan):
        n = _norm(c)
        skad_cel[n] += [z, *skad_cel.get(_norm(z), [])]
        skad_klucz[(_nazwa(c), r)].add(z)

    def skad(p: dict) -> list[str]:
        w = skad_cel.get(_norm(p["sciezka"]))
        return [p["sciezka"], *(w or skad_klucz.get((_nazwa(p["sciezka"]), p["rozmiar"]), ()))]
    licz: Counter = Counter()
    for baza in dict.fromkeys([str(stan.przegladarka.baza), *_bazy_projektow(stan)]):
        if not os.path.isfile(baza):
            continue
        db = skaner.otworz_baze(baza)
        try:
            db.executescript(SCHEMAT)
            pliki = [dict(r) for r in db.execute("SELECT sciezka, rozmiar, rodzaj, data, coalesce(aparat, '') aparat FROM pliki WHERE rodzaj IN ('zdjecie','film')")
                     if duplikaty.FOLDER_ODLOZONE not in r["sciezka"]]
            pam = {r[0]: r[1] for r in db.execute("SELECT sciezka, sygnatura FROM g_sygnatury")}
            nowe_s: dict[str, str] = {}

            def podpis(s: str) -> str:
                if s not in pam and len(nowe_s) >= MAKS_ODCZYTOW:
                    return ""
                if s not in pam:
                    pam[s] = nowe_s[s] = sygnatura(s)
                return pam[s]
            w = rozpoznaj(pliki, u["osoby"], u["domyslna"], skad, podpis)
            klucze = {f"{_nazwa(p['sciezka'])}|{p['rozmiar']}": p["sciezka"] for p in pliki} if db.execute("SELECT 1 FROM g_autorzy WHERE zrodlo='reka' LIMIT 1").fetchone() else {}
            sa, ids = {p["sciezka"] for p in pliki}, {o["id"] for o in u["osoby"]}
            for s, a, k in db.execute("SELECT sciezka, autor, klucz FROM g_autorzy WHERE zrodlo='reka'").fetchall():
                cel = s if s in sa else klucze.get(k or "")
                if cel and (a in ids or not a):
                    w[cel] = (a, "reka")
            wielkosc = {p["sciezka"]: p["rozmiar"] for p in pliki}
            with db:
                db.execute("DELETE FROM g_autorzy")
                db.executemany("INSERT OR REPLACE INTO g_autorzy VALUES (?,?,?,?)", [(s, a, z, f"{_nazwa(s)}|{wielkosc.get(s, 0)}") for s, (a, z) in w.items()])
                db.executemany("INSERT OR REPLACE INTO g_sygnatury VALUES (?,?)", [(s, x) for s, x in nowe_s.items() if x])
            if baza == str(stan.przegladarka.baza):
                licz = Counter(a for a, _ in w.values())
                licz["bez"] = len(pliki) - len(w)
        finally:
            db.close()
    return dict(licz)


def w_tle(stan, potem=None) -> bool:
    """`potem`: co zrobić, gdy oznaczanie się skończy."""
    with _blok:
        if potem:
            _po.append(potem)
        if _stan["trwa"]:
            _stan["jeszcze"] = True   # zmiana w trakcie: po skończeniu liczymy jeszcze raz
            return False
        _stan.update(trwa=True, blad="", komunikat="Sprawdzam, kto robił zdjęcia…", jeszcze=False)

    def praca() -> None:
        while True:
            t0 = time.time()
            try:
                w = przelicz(stan)
                LOG.info("Autorzy zdjęć: %s (%.1f s)", w, time.time() - t0)
                _stan.update(wynik=w, blad="")
            except Exception as e:  # noqa: BLE001 — wątek tła
                LOG.exception("Autorzy zdjęć")
                _stan.update(blad=str(e))
            with _blok:
                if not _stan.get("jeszcze"):
                    _stan.update(trwa=False, komunikat="")
                    dalej, _po[:] = list(_po), []
                    break
                _stan["jeszcze"] = False
        for f in dalej:
            f()
    threading.Thread(target=praca, daemon=True, name="autorzy").start()
    return True


# --- dla Przeglądarki ---------------------------------------------------------------------------------------------------
def stan_dla(g, ustawienia: bool = False) -> dict:
    """Osoby z inicjałami i liczbą zdjęć w tym widoku; w oknie programu także foldery i propozycja na start."""
    if STAN is None:
        return {"osoby": []}
    u = wczytaj(STAN.katalog)
    if ustawienia and u["osoby"] and not _stan.get("raz"):
        _stan["raz"] = True   # raz po starcie programu: pliki przeniesione lub dograne od ostatniego razu
        w_tle(STAN)
    w = g.liczba_autorow() if u["osoby"] else {}
    sk = skroty(u["osoby"])
    d = {"osoby": [{"id": o["id"], "nazwa": o["nazwa"], "skrot": sk[o["id"]], "n": w.get(o["id"], 0), **({"wzorce": o["wzorce"], "domyslna": o["id"] == u["domyslna"]} if ustawienia else {})}
                   for o in u["osoby"]], "bez": w.get("", 0), "trwa": _stan["trwa"], "blad": _stan["blad"]}
    if ustawienia and not u["osoby"]:
        d["propozycja"] = propozycja(STAN)["osoby"]
    return d


def oznacz(g, ids: list[int], autor: str) -> dict:
    """Ręczne oznaczenie zaznaczonych; pusty autor = „to nikt z listy”."""
    if autor and (STAN is None or autor not in {o["id"] for o in wczytaj(STAN.katalog)["osoby"]}):
        return {"blad": "Nie ma takiej osoby."}
    db = g._db()
    try:
        l = [s for s in (g.sciezka(i, "zdjecie") or g.sciezka(i, "film") for i in ids[:5000]) if s]
        with db:
            for s in l:
                r = db.execute("SELECT rozmiar FROM pliki WHERE sciezka=?", (s,)).fetchone()
                db.execute("INSERT OR REPLACE INTO g_autorzy VALUES (?,?,'reka',?)", (s, autor, f"{_nazwa(s)}|{r[0] if r else 0}"))
    finally:
        db.close()
    return {"ok": True, "n": len(l)}


SKAD = {"reka": "oznaczone ręcznie", "folder": "z folderu, z którego przyszło", "telefon": "po telefonie", "reszta": "osoba domyślna"}


def opis(g, sciezka: str) -> dict:
    """Do okna Właściwości: autor, skąd wiadomo i pierwotny folder pliku."""
    if STAN is None:
        return {}
    db = g._db()
    try:
        r = db.execute("SELECT autor, zrodlo FROM g_autorzy WHERE sciezka=?", (sciezka,)).fetchone()
    finally:
        db.close()
    nazwy = {o["id"]: o["nazwa"] for o in wczytaj(STAN.katalog)["osoby"]}
    d = {"autor": f"{nazwy[r[0]]} ({SKAD.get(r[1], '')})"} if r and r[0] in nazwy else {}
    for b in _bazy_projektow(STAN):
        x = skaner.otworz_baze(b)
        try:
            z = x.execute("SELECT zrodlo FROM wykonanie WHERE cel=? AND cofniete=0 ORDER BY id DESC LIMIT 1", (sciezka,)).fetchone()
            if z:
                d["skad"] = os.path.dirname(z[0]) or re.sub(r"[\\/][^\\/]+$", "", z[0])
                break
        except sqlite3.OperationalError:
            pass
        finally:
            x.close()
    return d
