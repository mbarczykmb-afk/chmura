"""🔎 Zniknięte pliki: zdjęcia i filmy, które program widział, a których nie ma już tam, gdzie były.

Skaner zapisuje je przy odświeżaniu Przeglądarki (tabela `znikniete`). Wcześniejsze braki odtwarzamy ze spisu zdjęć
przejrzanych pod kątem twarzy, bo pamięta on też pliki, których już nie ma. Tylko odczyt: niczego nie przenosi ani nie usuwa.
"""
from __future__ import annotations

import ntpath
import os
import sqlite3
import threading
import time
from collections import Counter, defaultdict

from . import aktualizacje, duplikaty, skaner
from .autorzy import _bazy_projektow
from .logi import LOG

BEZ, KOPIA, INNE, NIEDOSTEPNE = "bez", "kopia", "inne", "niedostepne"   # nigdzie · w kopii zapasowej · w innym miejscu · dysk odłączony
_BLOK = threading.Lock()
_WYNIKI: dict[str, dict] = {}     # baza Przeglądarki -> ostatni wynik
_TRWA: set[str] = set()


def _nazwa(s: str) -> str:
    return ntpath.basename(s).casefold()


def _norm(s: str) -> str:
    return s.replace("/", "\\").casefold()


def _ma_tabele(db: sqlite3.Connection, t: str) -> bool:
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (t,)).fetchone())


def _wczesniejsze(db: sqlite3.Connection) -> None:
    """Braki sprzed tej wersji: zdjęcia ze spisu twarzy, których nie ma w bazie. Kiedy zniknęły, nie wiadomo (kiedy = NULL)."""
    if _ma_tabele(db, "g_twarze_pliki"):
        db.execute("""INSERT OR IGNORE INTO znikniete (sciezka, mtime, rodzaj) SELECT sciezka, mtime, 'zdjecie' FROM g_twarze_pliki
                      WHERE sciezka NOT IN (SELECT sciezka FROM pliki)""")
    db.execute("DELETE FROM znikniete WHERE sciezka IN (SELECT sciezka FROM pliki)")   # wróciły na miejsce
    db.commit()


def _na_dysku(sciezki: list[str]) -> dict[str, bool | None]:
    """Czy pliki są na dysku: True / False, a None = dysku albo folderu nie da się teraz sprawdzić. Jeden odczyt na folder."""
    w: dict[str, bool | None] = {}
    wg, dyski = defaultdict(list), {}
    for s in sciezki:
        wg[os.path.dirname(s)].append(s)
    for f, pliki in wg.items():
        try:
            jest = {os.path.normcase(n) for n in os.listdir(f)}
            w.update({s: os.path.normcase(os.path.basename(s)) in jest for s in pliki})
        except FileNotFoundError:
            d = os.path.splitdrive(f)[0] + os.sep
            if d not in dyski:
                dyski[d] = os.path.isdir(d)
            w.update({s: False if dyski[d] else None for s in pliki})
        except OSError:
            w.update({s: None for s in pliki})
    return w


def _policz(stan) -> dict:
    db = skaner.otworz_baze(stan.przegladarka.baza)
    try:
        _wczesniejsze(db)
        lista = [dict(r) for r in db.execute("SELECT sciezka, rozmiar, mtime, rodzaj, data, kiedy, widziane FROM znikniete")
                 if duplikaty.FOLDER_ODLOZONE not in r["sciezka"]]
        if not lista:
            return {"pliki": [], "czas": time.time()}
        nazwy = {_nazwa(x["sciezka"]) for x in lista}
        obecne: dict[str, list] = defaultdict(list)          # nazwa -> pliki w Przeglądarce
        # ten sam plik pod inną nazwą: wielkość i dokładny czas pliku. Sama sekunda nie wystarcza, bo zdjęcia z serii
        # bywają równie duże, a fałszywe „jest w innym miejscu” byłoby gorsze niż zbędne ostrzeżenie
        po_czasie: dict[tuple, str] = {}
        sa: dict[str, str] = {}
        for r in db.execute("SELECT sciezka, rozmiar, mtime FROM pliki WHERE rodzaj IN ('zdjecie','film')"):
            if duplikaty.FOLDER_ODLOZONE in r["sciezka"]:
                continue
            sa[_norm(r["sciezka"])] = r["sciezka"]
            if (n := _nazwa(r["sciezka"])) in nazwy:
                obecne[n].append((r["sciezka"], r["rozmiar"], r["mtime"]))
            po_czasie[r["rozmiar"], round(r["mtime"] or 0, 3)] = r["sciezka"]
    finally:
        db.close()
    # pliki przeniesione, odłożone albo usunięte przez program: to nie zniknięcie
    swiadome, dokad, rozmiary = set(), {}, {}
    for b in dict.fromkeys([str(stan.przegladarka.baza), *_bazy_projektow(stan)]):
        db = skaner.otworz_baze(b)
        try:
            for t, sql in (("operacje", "SELECT z_ FROM operacje WHERE cofnieta=0"), ("usuniete_swiadomie", "SELECT sciezka FROM usuniete_swiadomie")):
                if _ma_tabele(db, t):
                    swiadome.update(_norm(r[0]) for r in db.execute(sql))
            if _ma_tabele(db, "wykonanie"):
                for z, c, r in db.execute("SELECT zrodlo, cel, rozmiar FROM wykonanie WHERE cofniete=0 ORDER BY id"):
                    dokad[_norm(z)] = c
                    rozmiary[_norm(z)] = rozmiary[_norm(c)] = r
        finally:
            db.close()

    def gdzie_indziej(x: dict) -> str | None:
        k, byly = _norm(x["sciezka"]), set()
        while k in dokad and k not in byly:      # źródło → biblioteka → późniejsze przeniesienie
            byly.add(k); k = _norm(dokad[k])
            if k in sa:
                return sa[k]
        r = x["rozmiar"] = x["rozmiar"] or rozmiary.get(_norm(x["sciezka"]))
        for s, roz, mt in obecne.get(_nazwa(x["sciezka"]), ()):
            # bez znanej wielkości (braki sprzed tej wersji) decyduje data pliku, a kopie ją zachowują
            if roz == r if r else abs((mt or 0) - (x["mtime"] or 0)) <= 2:
                return s
        return po_czasie.get((r, round(x["mtime"], 3))) if r and x["mtime"] else None
    wynik = []
    for x in lista:
        if _norm(x["sciezka"]) in swiadome:
            continue
        x["gdzie"] = gdzie_indziej(x)
        x["stan"] = INNE if x["gdzie"] else BEZ
        wynik.append(x)
    szukac = [x for x in wynik if x["stan"] == BEZ]
    jest = _na_dysku([x["sciezka"] for x in szukac])
    wrocily = {s for s, j in jest.items() if j}
    kopia_f, bibl = (aktualizacje._ustawienia(stan.katalog).get("kopia") or {}).get("folder") or "", stan.ustawienia.get("cel") or ""
    w_kopii: dict[str, str] = {}
    for x in szukac:
        if jest[x["sciezka"]] is None:
            x["stan"] = NIEDOSTEPNE
        if kopia_f and bibl:      # także plik ze źródła: w bibliotece mógł być pod inną nazwą
            for s in (x["sciezka"], dokad.get(_norm(x["sciezka"]))):
                if s and _norm(s).startswith(_norm(bibl).rstrip("\\") + "\\"):
                    w_kopii[x["sciezka"]] = os.path.join(kopia_f, s[len(bibl.rstrip("\\/")) + 1:])
    if w_kopii:
        kj = _na_dysku(list(w_kopii.values()))
        for x in szukac:
            if (k := w_kopii.get(x["sciezka"])) and kj[k]:
                x.update(stan=KOPIA, gdzie=k)
    return {"pliki": [x for x in wynik if x["sciezka"] not in wrocily], "czas": time.time()}


def wynik(stan, od_nowa: bool = False) -> dict | None:
    """Ostatni wynik (None = jeszcze liczę). Liczy w tle: po każdym odświeżeniu Przeglądarki od nowa."""
    k = str(stan.przegladarka.baza)
    skan = float(stan.przegladarka._ust().get("ostatni_skan") or 0)
    with _BLOK:
        w = _WYNIKI.get(k)
        trzeba = od_nowa or w is None or w["skan"] != skan
        if trzeba and k not in _TRWA:
            _TRWA.add(k)

            def praca():
                t0 = time.time()
                try:
                    d = _policz(stan)
                    LOG.info("Zniknięte pliki: %s (%.1f s)", dict(Counter(x["stan"] for x in d["pliki"])) or "brak", time.time() - t0)
                except Exception as e:  # noqa: BLE001 — lista jest dodatkiem
                    LOG.exception("Zniknięte pliki")
                    d = {"pliki": [], "blad": str(e), "czas": time.time()}
                with _BLOK:
                    _WYNIKI[k] = {**d, "skan": skan}
                    _TRWA.discard(k)
            threading.Thread(target=praca, daemon=True, name="znikniete").start()
        return None if od_nowa else w


def lista(stan, od_nowa: bool = False) -> dict:
    """Do okna: liczby i pliki pogrupowane folderami, najpierw te bez żadnej kopii."""
    w = wynik(stan, od_nowa)
    k = str(stan.przegladarka.baza)
    if w is None:
        return {"licze": True}
    wg: dict[tuple, list] = defaultdict(list)
    for x in w["pliki"]:
        wg[x["stan"], ntpath.dirname(x["sciezka"]) or os.path.dirname(x["sciezka"])].append(x)
    kolej = {BEZ: 0, KOPIA: 1, NIEDOSTEPNE: 2, INNE: 3}
    grupy = [{"stan": s, "folder": f, "n": len(p), "kiedy": max((x["kiedy"] or 0 for x in p), default=0) or None,
              "pliki": [{"nazwa": ntpath.basename(x["sciezka"]), "gdzie": x["gdzie"], "data": x["data"]} for x in sorted(p, key=lambda x: x["sciezka"])[:300]]}
             for (s, f), p in wg.items()]
    grupy.sort(key=lambda g: (kolej[g["stan"]], -g["n"], g["folder"]))
    licz = Counter(x["stan"] for x in w["pliki"])
    return {"licze": k in _TRWA, "blad": w.get("blad"), "liczby": {s: licz[s] for s in kolej}, "nowe": nieprzejrzane(w), "grupy": grupy[:400], "wiecej": max(0, len(grupy) - 400)}


def nieprzejrzane(w: dict | None) -> int:
    return sum(1 for x in (w or {}).get("pliki", ()) if x["stan"] in (BEZ, KOPIA) and not x["widziane"])


def przejrzane(stan) -> dict:
    """„Sprawdzone”: ekran Dziś nie przypomina już o tych plikach, na liście zostają."""
    w = wynik(stan)
    pliki = [x for x in (w or {}).get("pliki", ()) if x["stan"] in (BEZ, KOPIA)]
    db = skaner.otworz_baze(stan.przegladarka.baza)
    try:
        db.executemany("UPDATE znikniete SET widziane=1 WHERE sciezka=?", [(x["sciezka"],) for x in pliki])
        db.commit()
    finally:
        db.close()
    for x in pliki:
        x["widziane"] = 1
    return {"ok": True}


def csv(stan) -> str:
    """Lista do Excela (średniki i znacznik UTF-8, żeby polskie litery były czytelne)."""
    nazwy = {BEZ: "nie ma nigdzie", KOPIA: "jest w kopii zapasowej", INNE: "jest w innym miejscu", NIEDOSTEPNE: "dysk niedostępny"}
    kolej = list(nazwy)
    w = ["Plik;Stan;Gdzie jest teraz;Data zdjęcia;Zauważono"]
    for x in sorted((wynik(stan) or {}).get("pliki", ()), key=lambda x: (kolej.index(x["stan"]), x["sciezka"])):
        kiedy = time.strftime("%Y-%m-%d %H:%M", time.localtime(x["kiedy"])) if x["kiedy"] else "wcześniej"
        w.append(";".join('"' + str(v or "").replace('"', '""') + '"' for v in (x["sciezka"], nazwy[x["stan"]], x["gdzie"], x["data"], kiedy)))
    return "\ufeff" + "\r\n".join(w)


def do_raportu(stan) -> list[str]:
    w = wynik(stan)
    if not w:
        return ["Zniknięte pliki: liczę"]
    licz = Counter(x["stan"] for x in w["pliki"])
    if not licz:
        return ["Zniknięte pliki: brak"]
    foldery = Counter(ntpath.dirname(x["sciezka"]) for x in w["pliki"] if x["stan"] in (BEZ, KOPIA))
    nowe = sum(1 for x in w["pliki"] if x["kiedy"] and x["stan"] in (BEZ, KOPIA))
    return [f"Zniknięte pliki: nie ma nigdzie {licz[BEZ]} · w kopii zapasowej {licz[KOPIA]} · w innym miejscu {licz[INNE]} · dysk niedostępny {licz[NIEDOSTEPNE]} · zauważone przy skanie {nowe}",
            *(f"  {n} × {f}" for f, n in foldery.most_common(12))]
