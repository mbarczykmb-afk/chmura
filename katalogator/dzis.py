"""☀ Ekran „Dziś”: tylko to, co teraz ważne, każda sprawa z jednym przyciskiem. Do tego dane dla pola poleceń i licznik użycia.

Zapytania są lekkie: gotowe wyniki innych części programu, bez czytania zdjęć z dysku.
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

from . import galeria, kontrola, plik_json, podroze, twarze, znikniete
from .logi import LOG

ILE_WSPOMNIEN = 14


def _forma(n: int, jedna: str, kilka: str, wiele: str) -> str:
    t = f"{n:,}".replace(",", "\u00a0")
    return f"{t} {jedna if n == 1 else kilka if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14) else wiele}"


def wspomnienia(stan, okno: bool = True) -> dict:
    """Zdjęcia z tego dnia w poprzednich latach: po kilka z każdego roku, bez niemal jednakowych ujęć z tej samej minuty."""
    g = stan.przegladarka.galeria
    w = galeria.obsluz_api(g, "/api/g/tego-dnia", {}, okno)[0]
    lata: dict[str, list] = {}
    byly = set()
    for p in w["pliki"]:
        d = str(p.get("data") or "")
        if d[:16] not in byly:
            byly.add(d[:16])
            lata.setdefault(d[:4], []).append(p)
    wyb, i = [], 0
    while len(wyb) < ILE_WSPOMNIEN and any(i < len(x) for x in lata.values()):
        # z każdego roku równo rozłożone po dniu, a nie pierwsze z rana
        wyb += [x[(i * 7) % len(x)] if len(x) > 7 else x[i] for x in lata.values() if i < len(x)]
        i += 1
    uni = {p["id"]: p for p in wyb[:ILE_WSPOMNIEN * 2]}
    pliki = sorted(list(uni.values())[:ILE_WSPOMNIEN], key=lambda p: str(p.get("data")), reverse=True)
    return {"razem": w["razem"], "lata": w["lata"], "najblizszy": w["najblizszy"], "md": w["md"],
            "pliki": [{k: p.get(k) for k in ("id", "data", "rodzaj", "nazwa")} for p in pliki]}


class _Czesc:
    """Jedna sprawa liczona we własnym wątku: dysk, który śpi albo nie odpowiada, nie zatrzymuje pozostałych."""

    def __init__(self, f, po=()):
        self.gotowe, self.w = threading.Event(), []

        def praca():
            for p in po:                 # najcięższa na końcu: niech nie zabiera dysku szybkim
                p.gotowe.wait(5)
            t0 = time.monotonic()
            try:
                f(self.w)
            except Exception:  # noqa: BLE001 — jedna sprawa nie zabiera całego ekranu
                LOG.exception("Dziś: %s", f.__name__)
            self.gotowe.set()
            if (s := time.monotonic() - t0) > 2:
                LOG.info("Dziś: %s %.1f s", f.__name__.strip("_"), s)      # widać w raporcie, co spowalnia ekran startowy
        threading.Thread(target=praca, daemon=True, name="dzis-" + f.__name__).start()


_SPRAWY: dict[tuple, dict[str, _Czesc]] = {}      # (projekt, baza, okno) -> ostatnie sprawdzanie
_SPRAWY_BLOK = threading.Lock()


def sprawy_na_raty(stan, okno: bool = True, dalej: bool = False, czekaj: float = 1.0) -> dict:
    """{sprawy, licze}: to, co gotowe po chwili. `dalej`: dopytanie o resztę tego samego sprawdzania."""
    klucz = (stan.pid, str(stan.przegladarka.baza), okno)
    with _SPRAWY_BLOK:
        b = _SPRAWY.get(klucz)
        if b is None or not dalej:
            # część, która jeszcze się liczy, dokończy się raz; drugie równoległe liczenie tylko by ją spowolniło
            trwa, b = {k: c for k, c in (b or {}).items() if not c.gotowe.is_set()}, {}
            for f in _czesci(stan, okno):
                n = f.__name__
                b[n] = trwa.get(n) or _Czesc(f, list(b.values()) if n == "osoby" else ())
            _SPRAWY[klucz] = b
    koniec = time.monotonic() + czekaj
    for c in b.values():
        c.gotowe.wait(max(0.0, koniec - time.monotonic()))
    gotowe = [c for c in b.values() if c.gotowe.is_set()]
    kolej = {"blad": 0, "uwaga": 1, "info": 2}
    return {"sprawy": sorted((x for c in gotowe for x in c.w), key=lambda x: kolej[x["stan"]]), "licze": len(gotowe) < len(b)}


def sprawy(stan, okno: bool = True) -> list[dict]:
    """Wszystkie sprawy naraz (czeka do końca)."""
    w = sprawy_na_raty(stan, okno, czekaj=600)
    return w["sprawy"]


def _czesci(stan, okno: bool) -> list:
    """Funkcje dopisujące do listy sprawy {id, stan: blad|uwaga|info, tytul, opis, przycisk, akcja}. `okno`: program na komputerze."""
    def d(w, id_, st, tytul, opis, przycisk, akcja):
        w.append({"id": id_, "stan": st, "tytul": tytul, "opis": opis, "przycisk": przycisk, "akcja": akcja})
    g = stan.przegladarka.galeria
    foldery = stan.przegladarka.foldery()

    def po_aktualizacji(w):
        k = kontrola.ostatnia(stan.katalog)
        zle = [x for x in k.get("punkty") or [] if x["stan"] == "blad"]
        if zle and k.get("po_aktualizacji"):
            d(w, "kontrola", "blad", f"Po aktualizacji do {k['wersja']} coś nie działa", " ".join(f"{x['nazwa']}: {x['opis']}" for x in zle), "Zobacz", "kontrola")

    def odlaczone(w):
        brak = [f for f in foldery if not os.path.isdir(f)]
        if brak:
            d(w, "dyski", "uwaga", "Odłączony dysk ze zdjęciami", ", ".join(brak[:3]) + ". Zdjęcia nie zginęły, program ich teraz nie widzi.", "Sprawdź ponownie", "odswiez")

    def zniknelo(w):
        w_ = znikniete.wynik(stan)
        n = znikniete.nieprzejrzane(w_)
        if n:
            bez = sum(1 for x in w_["pliki"] if x["stan"] == znikniete.BEZ and not x["widziane"])
            d(w, "znikniete", "uwaga", _forma(n, "plik zniknął", "pliki zniknęły", "plików zniknęło") + " z dysku", (_forma(bez, "pliku", "plików", "plików") + " nie widać nigdzie indziej." if bez
              else "Wszystkie są w kopii zapasowej.") , "Zobacz listę", "znikniete")

    def kopie(w):
        k = stan.kopia_stan()
        zly = [p["tekst"] for p in k["punkty"] if p["stan"] == k["poziom"]]
        if k["poziom"] == "ok" or k["tytul"] == "Nie wybrano biblioteki" and not stan.ustawienia.get("zrodla"):
            return
        i = stan.kopia_info()
        if not i["folder"]:
            p, a = "Wybierz miejsce", "kopia-ustaw"
        elif i["problemy"] or (i["proba"] or {}).get("liczba_zlych") or not i["dostepny"]:
            p, a = "Zobacz", "kopia-ustaw"
        elif not i["ostatnia"] or time.time() - i["ostatnia"]["czas"] > 7 * 86400 or any("Bez kopii" in t for t in zly):
            p, a = "Zrób kopię", "kopia"
        elif not i["proba"] or time.time() - i["proba"]["czas"] > 62 * 86400:
            p, a = "Wypróbuj kopię", "proba"
        else:
            p, a = "Sprawdź pliki", "sprawdz"
        d(w, "kopia", k["poziom"], k["tytul"], zly[0] if zly else "", p, a)

    def nowe(w):
        po = stan.przegladarka.opis().get("po_skanie") or {}
        n = int(po.get("nowe") or 0)
        poza = stan.nowe_poza_biblioteka() or 0
        if n:
            d(w, "nowe", "info", "Dograno " + _forma(n, "nowe zdjęcie", "nowe zdjęcia", "nowych zdjęć"), "Obejrzyj je, zanim zginą wśród starszych.", "Obejrzyj", "nowe")
        if poza:
            d(w, "porzadek", "info", _forma(poza, "zdjęcie czeka", "zdjęcia czekają", "zdjęć czeka") + " na uporządkowanie", "Leżą poza biblioteką, więc nie obejmuje ich kopia.", "Uporządkuj", "porzadkowanie")
        if not foldery:
            d(w, "start", "uwaga", "Program nie wie jeszcze, gdzie są zdjęcia", "Wskaż folder albo dysk. Niczego nie przeniesiemy.", "Wskaż folder", "przegladarka")

    def osoby(w):
        # pytania o pary są gotowe w bazie; przejście wszystkich twarzy (na dużym zbiorze kilkanaście sekund) tylko wtedy, gdy ich nie ma
        pary = len(twarze.propozycje(g))
        bez = [] if pary else [o for o in galeria.obsluz_api(g, "/api/g/osoby", {"bez_par": ["1"]}, okno)[0].get("osoby") or []
                               if not o["nazwa"] and not o["ukryta"] and o["n"] >= 15]
        if pary:
            d(w, "pary", "info", "Czy to ta sama osoba?", ("Co najmniej " if pary >= 12 else "") + _forma(pary, "pytanie", "pytania", "pytań") + ", odpowiadasz jednym kliknięciem.", "Odpowiedz", "osoby")
        elif bez:
            d(w, "osoby", "info", "Kto to jest?", _forma(len(bez), "osoba", "osoby", "osób") + " bez imienia na co najmniej 15 zdjęciach.", "Podpisz", "osoby")

    def wyprawy_(w):
        i = stan.podroze_info()
        if ((i.get("slady") or {}).get("pobieranie") or {}).get("problem") == "strava" and okno:
            d(w, "strava", "uwaga", "Strava odrzuciła połączenie", "Bez niego nowe trasy GPS nie trafią do wypraw.", "Połącz ponownie", "strava")
        s = i.get("samo") or {}
        if s.get("dopisano") and time.time() - (s.get("czas") or 0) < 7 * 86400:
            d(w, "wyprawy", "info", "Dopisano " + _forma(int(s["dopisano"]), "nową wyprawę", "nowe wyprawy", "nowych wypraw"), "Znalazłem ją w zdjęciach i śladach GPS." if s["dopisano"] == 1 else "Znalazłem je w zdjęciach i śladach GPS.", "Otwórz Podróże", "podroze")
    return ([po_aktualizacji, odlaczone, zniknelo, kopie] if okno else [odlaczone, zniknelo]) + [nowe] \
        + ([wyprawy_] if okno or stan.podroze_ust().get("podroze_telefon") else []) + [osoby]


def slownik(stan, okno: bool = True) -> dict:
    """Nazwy dla pola „Szukaj albo wpisz, co zrobić”: wyprawy i podpisane osoby."""
    wyprawy = []
    if okno or stan.podroze_ust().get("podroze_telefon"):
        try:
            t = json.loads((podroze.folder_danych(stan.katalog) / "sample-trips.json").read_text(encoding="utf-8"))
            for x in t["trips"] if isinstance(t, dict) else t:
                wyprawy.append({"id": str(x.get("id")), "tytul": str(x.get("title") or ""), "od": str(x.get("startDate") or "")[:10], "do": str(x.get("endDate") or "")[:10]})
        except (OSError, ValueError, KeyError, AttributeError):
            pass
    try:
        o = galeria.obsluz_api(stan.przegladarka.galeria, "/api/g/osoby", {"bez_par": ["1"]}, okno)[0]
        osoby = [{"id": x["id"], "nazwa": x["nazwa"], "twarz": x["twarz"]} for x in o.get("osoby") or [] if x["nazwa"] and not x["ukryta"]]
    except Exception:  # noqa: BLE001
        LOG.exception("Pole poleceń: osoby")
        osoby = []
    return {"wyprawy": sorted(wyprawy, key=lambda x: x["od"], reverse=True), "osoby": osoby}


# --- licznik użycia: zostaje na tym komputerze i służy tylko do podpowiedzi, co schować ---------------------------
_BLOK = threading.Lock()


def _plik(katalog) -> Path:
    return Path(katalog) / "uzycie.json"


def uzycie(katalog) -> dict:
    try:
        d = plik_json.czytaj(_plik(katalog)) or {}
    except (OSError, ValueError):
        d = {}
    return {"od": d.get("od"), "licz": d.get("licz") or {}, "ukryte": d.get("ukryte") or []}


def uzycie_zapisz(katalog, dane: dict) -> dict:
    with _BLOK:
        d = uzycie(katalog)
        d["od"] = d["od"] or time.time()
        for k, n in list((dane.get("licz") or {}).items())[:60]:
            k = str(k)[:40]
            if (k in d["licz"] or len(d["licz"]) < 200) and isinstance(n, int) and 0 < n < 10000:
                r = d["licz"].setdefault(k, {"n": 0})
                r["n"], r["t"] = r["n"] + n, time.time()
        if isinstance(dane.get("ukryte"), list):
            d["ukryte"] = sorted({str(k)[:40] for k in dane["ukryte"][:60]})
        if dane.get("wyczysc"):
            d["licz"], d["od"] = {}, time.time()
        plik_json.zapisz(_plik(katalog), d)
    return d
