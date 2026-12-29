"""👤 Kto zrobił zdjęcie: inicjały na miniaturach i filtr osób w Przeglądarce.

Dwa takie same telefony mają w EXIF ten sam model, więc o autorze decyduje przede wszystkim to, SKĄD plik przyszedł: dziennik
porządkowania pamięta folder źródłowy każdego pliku (kopia telefonu tej, a nie innej osoby). Kolejność:
1. oznaczenie ręczne; 2. telefon: model przypisany jednej osobie; 3. przy takich samych modelach kopia telefonu, z której plik
przyszedł, a bez niej wersja oprogramowania i numer matrycy porównane ze zdjęciami znanych osób z tych samych dni;
4. osoba domyślna („reszta”). Gdy dwa jednakowe telefony są nie do odróżnienia, zdjęcie zostaje bez oznaczenia, a nie zgadnięte.
"""
from __future__ import annotations

import logging
import math
import os
import re
import sqlite3
import threading
import time
import unicodedata
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path

from . import duplikaty, plik_json, skaner

LOG = logging.getLogger("katalogator.autorzy")
STAN = None            # aplikacja.Stan: ustawiane przy starcie programu
SCHEMAT = """
CREATE TABLE IF NOT EXISTS g_autorzy (sciezka TEXT PRIMARY KEY, autor TEXT NOT NULL, zrodlo TEXT NOT NULL, klucz TEXT);
CREATE INDEX IF NOT EXISTS g_autorzy_autor ON g_autorzy(autor);
CREATE TABLE IF NOT EXISTS g_sygnatury (sciezka TEXT PRIMARY KEY, sygnatura TEXT NOT NULL);
"""
MAKS_ODCZYTOW = 6000   # odczyty EXIF na jedno przeliczenie; reszta przy następnym
# pliki odebrane od innych leżą w kopii telefonu obok własnych: nie świadczą o autorze
_ODEBRANE = re.compile(r"quick ?share|nearby|whats ?app|messenger|bluetooth|download|telegram|signal|odebrane|received|shared", re.I)
_KOPIA_TEL = re.compile(r"dcim|mobilebackup|camera|photolibrary", re.I)      # kopia telefonu albo własna biblioteka Synology Photos
_DOMOWY = re.compile(r"\\?homes?\\[^\\]+\\?", re.I)      # sam katalog domowy, bez wskazania telefonu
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
        osoby.append({"id": id_, "nazwa": nazwa, "telefony": [str(x)[:80] for x in o.get("telefony") or [] if x][:20], "wzorce": [w for w in (" ".join(str(x).split())[:200] for x in o.get("wzorce") or []) if len(w) > 2][:20],
                      "domyslna": bool(o.get("domyslna"))})
    if not osoby:
        return {"blad": "Wpisz przynajmniej jedną osobę."}
    dom = next((o["id"] for o in osoby if o.pop("domyslna")), "")
    for o in osoby:
        o.pop("domyslna", None)
    d = {"wersja": 2, "osoby": osoby[:12], "domyslna": dom}
    plik_json.zapisz(_plik(katalog), d)
    return d


def popraw_domyslna(stan) -> bool:
    """Do 1.71.2 okno miało przy każdej osobie znacznik „reszta” i łatwo było zaznaczyć nie tę. Jeśli projekt nosi imię jednej z osób,
    a reszta zdjęć poszła do kogoś innego, kto ma własną kopię telefonu, poprawiamy to raz. Nowe okno zapisuje wybór na stałe."""
    d = plik_json.czytaj(_plik(stan.katalog)) or {}
    if not d.get("osoby") or d.get("wersja"):
        return False
    imie = _bez_ogonkow(str((getattr(stan, "projekt", None) or {}).get("nazwa") or "").strip())
    ja = next((o for o in d["osoby"] if _bez_ogonkow(o.get("nazwa") or "") == imie), None)
    inna = next((o for o in d["osoby"] if o.get("id") == d.get("domyslna")), None)
    zmiana = bool(ja and inna and inna is not ja and inna.get("wzorce") and not ja.get("telefony"))
    if zmiana:
        LOG.info("Autorzy zdjęć: pozostałe aparaty przypisane teraz osobie z nazwy projektu")
        d["domyslna"] = ja["id"]
    plik_json.zapisz(_plik(stan.katalog), {**d, "wersja": 2})
    return zmiana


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


def _z_folderu(sciezki, osoby: list[dict]) -> tuple[str, bool]:
    """(osoba, czy to pewne) z folderów, którymi plik szedł. Pewna jest kopia telefonu i własna biblioteka osoby
    („\\\\homes\\\\ala\\\\Photos\\\\MobileBackup” albo „…\\\\PhotoLibrary”) oraz folder wskazany dokładniej niż sam katalog domowy."""
    pewne, slabe = Counter(), Counter()
    for s in sciezki:
        n = _norm(s)
        for o in osoby:
            w = next((w for w in map(_norm, o["wzorce"]) if w in n), None)
            if w is not None:
                (pewne if not _DOMOWY.fullmatch(w) or _KOPIA_TEL.search(n) and not _ODEBRANE.search(n) else slabe)[o["id"]] += 1
                break
    for glosy, pewny in ((pewne, True), (slabe, False)):
        l = glosy.most_common(2)
        if l:
            return (l[0][0], pewny) if len(l) == 1 or l[0][1] > l[1][1] else ("", False)
    return "", False


def modele_osob(pliki: list[dict], foldery: dict, osoby: list[dict], domyslna: str) -> dict[str, set]:
    """Czyj jest który telefon: z ustawień, a gdy ich nie ma, najnowszy telefon z kopii tej osoby z ostatniego roku.
    Tylko jeden: w kopii bywają też zdjęcia dostane od innych, a starsze telefony wskazuje się w oknie."""
    u_osoby: dict[str, dict] = defaultdict(lambda: defaultdict(list))
    for p in pliki:
        a, pewny = foldery[p["sciezka"]]
        if pewny and p["aparat"] and p["rodzaj"] == "zdjecie" and (d := _dzien(p["data"])):
            u_osoby[a][p["aparat"]].append(d)
    wynik = {}
    for o in osoby:
        m = u_osoby[o["id"]]
        wynik[o["id"]] = set(o.get("telefony") or ())
        if wynik[o["id"]] or o["id"] == domyslna or not m:
            continue
        ostatni = sorted(d for l in m.values() for d in l)
        od = ostatni[int(len(ostatni) * 0.999)] - 365      # pojedyncza data z przyszłości (zły zegar) nie przesuwa okna
        rok = {x: sorted(d for d in l if d >= od) for x, l in m.items()}
        razem = sum(map(len, rok.values()))
        kand = [x for x, l in rok.items() if l and len(l) >= 0.1 * razem]
        if kand:
            wynik[o["id"]] = {max(kand, key=lambda x: (sorted(m[x])[len(m[x]) // 2], len(m[x])))}
    return wynik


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


def _chwila(d) -> float:
    try:
        return datetime.fromisoformat(str(d)[:19]).timestamp() if len(str(d)) >= 16 else 0
    except (ValueError, OSError, OverflowError):
        return 0


def _dzien(d) -> int:
    try:
        return date.fromisoformat(str(d)[:10]).toordinal()
    except ValueError:
        return 0


def _z_miejsca(pliki: list[dict], wynik: dict, reczne: dict) -> None:
    """Takie same telefony: rozstrzyga miejsce i czas. Zdjęcie oznaczone ręcznie poprawia sąsiednie z tego samego wyjazdu (do 36 godzin
    i 30 km), a nieoznaczone dostaje autora zdjęć zrobionych obok (6 godzin, 10 km). Tam, gdzie zdjęcia robiły obie osoby, nic nie zmieniamy."""
    pkt = sorted(((c, p) for p in pliki if (c := _chwila(p["data"]))), key=lambda x: x[0])
    czasy, przed = [x[0] for x in pkt], dict(wynik)

    def obok(c: float, p: dict, godzin: float, km: float) -> list[dict]:
        w = []
        for t, q in pkt[bisect_left(czasy, c - godzin * 3600):bisect_right(czasy, c + godzin * 3600)]:
            if q is p:
                continue
            if None in (p.get("lat"), p.get("lon"), q.get("lat"), q.get("lon")):
                if abs(t - c) <= 3 * 3600:
                    w.append(q)
            elif math.hypot((p["lat"] - q["lat"]) * 111, (p["lon"] - q["lon"]) * 111 * math.cos(math.radians(p["lat"]))) <= km:
                w.append(q)
        return w
    for c, p in pkt:
        s = p["sciezka"]
        if s in reczne:
            continue
        if reczne:
            blisko = obok(c, p, 36, 30)
            r = {reczne[q["sciezka"]] for q in blisko if reczne.get(q["sciezka"])}
            if len(r) == 1 and len({przed[q["sciezka"]][0] for q in [*blisko, p] if q["sciezka"] not in reczne and przed.get(q["sciezka"], ("", ""))[1] == "folder"}) <= 1:
                wynik[s] = (next(iter(r)), "obok")
                continue
        if s not in przed:
            a = {przed[q["sciezka"]][0] for q in obok(c, p, 6, 10) if q["sciezka"] in przed}
            if len(a) == 1:
                wynik[s] = (next(iter(a)), "obok")


def rozpoznaj(pliki: list[dict], osoby: list[dict], domyslna: str, skad, podpis, modele: dict | None = None,
              reczne: dict | None = None) -> dict[str, tuple[str, str]]:
    """{ścieżka: (autor, z czego wiadomo)}. `skad(plik)` → foldery, którymi szedł; `podpis(ścieżka)` → sygnatura telefonu."""
    wynik: dict[str, tuple[str, str]] = {}
    foldery = {p["sciezka"]: _z_folderu(skad(p), osoby) for p in pliki}
    czyje = modele_osob(pliki, foldery, osoby, domyslna)
    if modele is not None:
        modele.update(czyje)
    # model, którego zdjęcia prawie zawsze przychodzą skądinąd, jest osoby domyślnej: w cudzym folderze to zdjęcia przesłane
    wszystkich, z_folderow = Counter(), Counter()
    for p in pliki:
        if p["aparat"]:
            wszystkich[p["aparat"]] += 1
            a, pewny = foldery[p["sciezka"]]
            z_folderow[p["aparat"]] += bool(pewny and a != domyslna)
    znane, niejasne, bez_modelu = defaultdict(lambda: defaultdict(list)), [], []
    swoje, cudze = Counter(), Counter()
    for p in pliki:
        a, pewny = foldery[p["sciezka"]]
        m = p["aparat"]
        kto = [o["id"] for o in osoby if m and m in czyje[o["id"]]]
        if len(kto) == 1:
            wynik[p["sciezka"]] = (kto[0], "telefon")
        elif kto:                                          # taki sam telefon u kilku osób
            if a in kto and pewny:
                wynik[p["sciezka"]] = (a, "folder")
                if p["rodzaj"] == "zdjecie":
                    znane[m][a].append((_dzien(p["data"]), p["sciezka"]))
            else:
                niejasne.append((p, a if a in kto else ""))
        elif a and pewny and not m:                        # zrzuty ekranu i filmy z kopii telefonu
            bez_modelu.append((p, a))
        elif a and pewny and z_folderow[m] >= 0.2 * wszystkich[m]:      # starszy telefon tej osoby
            wynik[p["sciezka"]] = (a, "folder")
        elif domyslna and (m or p["rodzaj"] == "film"):
            wynik[p["sciezka"]] = (domyslna, "reszta")
        elif a and m:
            wynik[p["sciezka"]] = (a, "folder")
        if a and pewny and m and p["sciezka"] in wynik:
            (swoje if wynik[p["sciezka"]][0] == a else cudze)[a] += 1
    # kopia, w której są też cudze zdjęcia, nie mówi, czyj jest film albo obrazek bez modelu telefonu
    mieszane = {a for a in cudze if cudze[a] > 0.05 * (swoje[a] + cudze[a])}
    wynik.update({p["sciezka"]: (a, "folder") for p, a in bez_modelu if a not in mieszane})
    bez_modelu = [(p, a) for p, a in bez_modelu if a in mieszane]
    def z_wersji(p: dict) -> str:
        """Czyja jest wersja oprogramowania z tego zdjęcia. Telefony aktualizują się w różnych dniach, więc u każdej innej osoby musi być
        widać zdjęcie sprzed i po tym dniu (do 10 dni) z inną wersją; bez tego nie wiadomo, czy nie miała już tej samej."""
        d, l = _dzien(p["data"]), znane[p["aparat"]]
        if not d or p["rodzaj"] != "zdjecie" or len(l) < 2 or not (moja := podpis(p["sciezka"])).strip("|"):
            return ""
        pasuje = []
        for a, z in l.items():
            i, j = bisect_left(z, (d, "")), bisect_left(z, (d + 1, ""))      # zdjęcia z tego samego dnia liczą się po obu stronach
            przed, po = [x for x in z[max(0, j - 3):j] if d - x[0] <= 10], [x for x in z[i:i + 3] if x[0] - d <= 10]
            wersje = {podpis(x[1]) for x in przed + po}
            if moja in wersje:
                pasuje.append(a)
            elif not przed or not po or "" in wersje:
                return ""
        return pasuje[0] if len(pasuje) == 1 else ""

    for l in znane.values():
        for z in l.values():
            z.sort()
    for p, slaby in niejasne:
        if a := z_wersji(p):
            wynik[p["sciezka"]] = (a, "telefon")
            continue
        if slaby:
            wynik[p["sciezka"]] = (slaby, "folder")
        # inaczej: nie do odróżnienia, lepiej bez oznaczenia niż zgadywać
    _z_miejsca([p for p in pliki if p["aparat"] and sum(p["aparat"] in m for m in czyje.values()) > 1], wynik, reczne or {})
    if bez_modelu:      # film z mieszanej kopii: rozstrzygają zdjęcia zrobione w ciągu 5 minut, jeśli wszystkie są jednej osoby
        os_ = sorted((c, wynik[p["sciezka"]][0]) for p in pliki if p["rodzaj"] == "zdjecie" and p["aparat"] and p["sciezka"] in wynik and (c := _chwila(p["data"])))
        czasy = [x[0] for x in os_]
        for p, _a in bez_modelu:
            c = _chwila(p["data"])
            obok = {x[1] for x in os_[bisect_left(czasy, c - 300):bisect_right(czasy, c + 300)]} if c else set()
            if len(obok) == 1 and p["rodzaj"] == "film":
                wynik[p["sciezka"]] = (next(iter(obok)), "obok")
    return wynik


def przelicz(stan) -> dict:
    """Oznacza wszystkie bazy: Przeglądarkę i projekty. Ręczne oznaczenia zostają i idą za przeniesionym plikiem."""
    popraw_domyslna(stan)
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
    _stan["niepelne"] = False
    for baza in dict.fromkeys([str(stan.przegladarka.baza), *_bazy_projektow(stan)]):
        if not os.path.isfile(baza):
            continue
        db = skaner.otworz_baze(baza)
        try:
            db.executescript(SCHEMAT)
            pliki = [dict(r) for r in db.execute("SELECT sciezka, rozmiar, rodzaj, data, coalesce(aparat, '') aparat, lat, lon FROM pliki WHERE rodzaj IN ('zdjecie','film')")
                     if duplikaty.FOLDER_ODLOZONE not in r["sciezka"]]
            pam = {r[0]: r[1] for r in db.execute("SELECT sciezka, sygnatura FROM g_sygnatury")}
            nowe_s: dict[str, str] = {}

            def podpis(s: str) -> str:
                if s not in pam and len(nowe_s) >= MAKS_ODCZYTOW:
                    return ""
                if s not in pam:
                    pam[s] = nowe_s[s] = sygnatura(s)
                return pam[s]
            modele: dict = {}
            klucze = {f"{_nazwa(p['sciezka'])}|{p['rozmiar']}": p["sciezka"] for p in pliki} if db.execute("SELECT 1 FROM g_autorzy WHERE zrodlo='reka' LIMIT 1").fetchone() else {}
            sa, ids = {p["sciezka"] for p in pliki}, {o["id"] for o in u["osoby"]}
            reczne: dict[str, str] = {}
            for s, a, k in db.execute("SELECT sciezka, autor, klucz FROM g_autorzy WHERE zrodlo='reka'").fetchall():
                cel = s if s in sa else klucze.get(k or "")
                if cel and (a in ids or not a):
                    reczne[cel] = a
            w = rozpoznaj(pliki, u["osoby"], u["domyslna"], skad, podpis, modele, reczne)
            w.update({s: (a, "reka") for s, a in reczne.items()})
            wielkosc = {p["sciezka"]: p["rozmiar"] for p in pliki}
            _stan["niepelne"] = _stan["niepelne"] or len(nowe_s) >= MAKS_ODCZYTOW   # reszta odczytów przy następnym starcie
            with db:
                db.execute("DELETE FROM g_autorzy")
                db.executemany("INSERT OR REPLACE INTO g_autorzy VALUES (?,?,?,?)", [(s, a, z, f"{_nazwa(s)}|{wielkosc.get(s, 0)}") for s, (a, z) in w.items()])
                db.executemany("INSERT OR REPLACE INTO g_sygnatury VALUES (?,?)", [(s, x) for s, x in nowe_s.items() if x])
            if baza == str(stan.przegladarka.baza):
                licz = Counter(a for a, _ in w.values())
                _stan["modele"] = {a: sorted(m) for a, m in modele.items()}
                zrodla = Counter(m[0] for p in pliki for s in skad(p)[1:] if (m := re.match(r".*?[\\/]homes?[\\/][^\\/]+(?:[\\/]photos)?[\\/][^\\/]+", s, re.I)))
                LOG.info("Autorzy zdjęć, foldery źródłowe: %s", dict(zrodla.most_common(8)))
                LOG.info("Autorzy zdjęć, skąd wiadomo: %s; telefony: %s", dict(Counter(f"{a}/{z}" for a, z in w.values())), _stan["modele"])
                _stan["aparaty"] = Counter(p["aparat"] for p in pliki if p["aparat"]).most_common(80)
                licz["bez"] = len(pliki) - len(w)
        finally:
            db.close()
    return dict(licz)


def _odcisk(stan) -> str | None:
    """Skrót wszystkiego, od czego zależy wynik: ustawienia, spis plików i dziennik porządkowania. Bez zmian nie ma czego liczyć."""
    import hashlib
    from . import __version__
    h = hashlib.sha1(f"{__version__}|{_plik(stan.katalog).read_text(encoding='utf-8') if _plik(stan.katalog).is_file() else ''}".encode())
    for baza in dict.fromkeys([str(stan.przegladarka.baza), *_bazy_projektow(stan)]):
        if not os.path.isfile(baza):
            continue
        db = skaner.otworz_baze(baza)
        try:
            for sql in ("SELECT count(*), max(rowid), total(rowid * 1.0 * rozmiar), total(mtime), total(length(sciezka)), total(length(coalesce(aparat,''))), total(julianday(data)), total(lat), total(lon) "
                        "FROM pliki WHERE rodzaj IN ('zdjecie','film')",
                        "SELECT count(*), max(id), total(id * cofniete) FROM wykonanie", "SELECT count(*), group_concat(sciezka || autor) FROM g_autorzy WHERE zrodlo='reka'", "SELECT count(*) > 0 FROM g_autorzy"):
                try:
                    h.update(repr(tuple(db.execute(sql).fetchone())).encode())
                except sqlite3.OperationalError:
                    h.update(b"-")
        finally:
            db.close()
    return h.hexdigest()


def _pamiec(stan) -> Path:
    return Path(stan.katalog) / "autorzy-wynik.json"


def bez_zmian(stan) -> bool:
    """Po starcie: te same zdjęcia i ustawienia co ostatnio — wynik zostaje. Liczenie od nowa trwało pół minuty, a zapis do bazy
    kazał jeszcze raz sprawdzać pliki wszystkich wypraw, więc Podróże wczytywały się bardzo długo."""
    d = plik_json.czytaj(_pamiec(stan)) or {}
    try:
        if not d.get("odcisk") or d["odcisk"] != _odcisk(stan):
            return False
    except (OSError, sqlite3.Error):
        return False
    _stan.update(wynik=d.get("wynik"), modele=d.get("modele") or {}, aparaty=d.get("aparaty") or [])
    LOG.info("Autorzy zdjęć: bez zmian od ostatniego razu, %s", d.get("wynik"))
    return True


def _zapamietaj(stan, wynik: dict) -> None:
    try:
        plik_json.zapisz(_pamiec(stan), {"odcisk": None if _stan.get("niepelne") else _odcisk(stan), "wynik": wynik, "modele": _stan.get("modele") or {}, "aparaty": _stan.get("aparaty") or []})
    except (OSError, sqlite3.Error, AttributeError):
        LOG.info("Autorzy zdjęć: wyniku nie zapamiętano", exc_info=True)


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
                _zapamietaj(stan, w)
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
        if not bez_zmian(STAN):
            w_tle(STAN)
    w = g.liczba_autorow() if u["osoby"] else {}
    sk = skroty(u["osoby"])
    d = {"osoby": [{"id": o["id"], "nazwa": o["nazwa"], "skrot": sk[o["id"]], "n": w.get(o["id"], 0), **({"wzorce": o["wzorce"], "telefony": o.get("telefony") or (_stan.get("modele") or {}).get(o["id"], []), "domyslna": o["id"] == u["domyslna"]} if ustawienia else {})}
                   for o in u["osoby"]], "bez": w.get("", 0), "trwa": _stan["trwa"], "blad": _stan["blad"]}
    if ustawienia:
        d["aparaty"] = [[a, n] for a, n in _stan.get("aparaty") or g.aparaty()["aparaty"] if a][:80]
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
    if l and STAN is not None:
        w_tle(STAN)      # poprawka przechodzi na sąsiednie zdjęcia z tego samego wyjazdu
    return {"ok": True, "n": len(l)}


SKAD = {"reka": "oznaczone ręcznie", "folder": "z folderu, z którego przyszło", "telefon": "po telefonie", "obok": "po zdjęciach z tego samego miejsca i czasu", "reszta": "osoba domyślna"}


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
