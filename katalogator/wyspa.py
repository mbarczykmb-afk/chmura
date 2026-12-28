"""🌴 Zakładki „Moja Madera” i „Moja Majorka” na komputerze — te same dane i zasady co w aplikacjach na telefonie.

Szlaki i ciekawe miejsca leżą w `dane/wyspy` (kopia plików z aplikacji — pilnuje tego test). Rozpoznawanie przebytych szlaków
jest przeniesione z aplikacji (Dopasowanie.kt), więc oba miejsca pokazują to samo. Twoje oznaczenia i plan dnia są wspólne:
każde ma czas zmiany, a przy synchronizacji wygrywa nowsze — niezależnie, czy powstało na komputerze, czy na telefonie.
"""
from __future__ import annotations

import html
import json
import logging
import math
import re
import threading
import time
import urllib.request
from functools import lru_cache
from pathlib import Path

from . import madera, plik_json, podroze, slady, wycieczki

LOG = logging.getLogger("katalogator.wyspa")
DANE = Path(__file__).parent / "dane" / "wyspy"
_blokada = threading.Lock()


# --- geometria (jak Geo.kt) -----------------------------------------------------------------------------------------------
_M = 111_195.0


def dekoduj(s: str) -> list[tuple[float, float]]:
    """„Encoded polyline”, 5 miejsc po przecinku."""
    w, i, xy = [], 0, [0, 0]
    while i < len(s):
        for k in (0, 1):
            v = p = 0
            while True:
                b = ord(s[i]) - 63
                i += 1
                v |= (b & 31) << p
                p += 5
                if b < 32:
                    break
            xy[k] += ~(v >> 1) if v & 1 else v >> 1
        w.append((xy[0] / 1e5, xy[1] / 1e5))
    return w


def odleglosc(a, b) -> float:
    k = math.cos((a[0] + b[0]) / 2 * math.pi / 180)
    return math.hypot(a[0] - b[0], (a[1] - b[1]) * k) * _M


def probkuj(linia, krok: float) -> list:
    if len(linia) < 2:
        return list(linia)
    w = [linia[0]]
    for a, b in zip(linia, linia[1:]):
        n = math.ceil(odleglosc(a, b) / krok)
        w += [(a[0] + (b[0] - a[0]) * j / n, a[1] + (b[1] - a[1]) * j / n) for j in range(1, n + 1)]
    return w


class Siatka:
    """Szybkie „czy w promieniu r jest jakiś punkt”."""

    def __init__(self, punkty, r: float):
        self.r, self.dy, self.dx, self.kom = r, r / _M, r / (_M * math.cos(40 * math.pi / 180)), {}
        for p in punkty:
            self.kom.setdefault((math.floor(p[0] / self.dy), math.floor(p[1] / self.dx)), []).append(p)

    def blisko(self, p) -> bool:
        y, x = math.floor(p[0] / self.dy), math.floor(p[1] / self.dx)
        return any(odleglosc(q, p) <= self.r for i in (-1, 0, 1) for j in (-1, 0, 1) for q in self.kom.get((y + i, x + j), ()))


# --- szlaki i miejsca -----------------------------------------------------------------------------------------------------
@lru_cache(maxsize=4)
def szlaki(wyspa: str) -> dict:
    d = json.loads((DANE / f"{wyspa}-szlaki.json").read_text(encoding="utf-8"))
    for s in d["pr"] + d["inne"]:
        s["punkty"] = [dekoduj(x) for x in s.get("slad") or []]
        s["probki"] = [probkuj(o, 40) for o in s["punkty"]]
    return d


@lru_cache(maxsize=4)
def miejsca(wyspa: str) -> list:
    return json.loads((DANE / f"{wyspa}-miejsca.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=4)
def linki(wyspa: str) -> dict:
    """Kamery na żywo, rozkłady autobusów i odznaki."""
    return json.loads((DANE / f"{wyspa}-linki.json").read_text(encoding="utf-8"))


# --- przebyte szlaki (jak Dopasowanie.kt) ---------------------------------------------------------------------------------
ZALICZONY, CZESCIOWO = 0.70, 0.20


def _jeden(s: dict, probki: list, sl: list, zdj: dict, marsze: list, reczne) -> dict:
    def w(dowod, pokrycie=0.0, daty=()):
        return {"dowod": dowod, "pokrycie": round(pokrycie, 3), "daty": sorted(set(daty), reverse=True)}
    if not probki:
        return w("recznie" if reczne else "brak")
    trafione, daty = [False] * len(probki), []
    for data, siatka in sl:
        n = 0
        for i, p in enumerate(probki):
            if siatka.blisko(p):
                trafione[i] = True
                n += 1
        if n >= len(probki) * 0.10 and n >= 5:
            daty.append(data)
    pokrycie = sum(trafione) / len(probki) if daty else 0.0
    if reczne is True:
        return w("slad" if pokrycie >= ZALICZONY else "recznie", pokrycie, daty)
    if reczne is False:
        return w("brak", pokrycie, daty)
    if pokrycie >= ZALICZONY:
        return w("slad", pokrycie, daty)
    if len(probki) >= 10:   # zdjęcia z jednego dnia wzdłuż co najmniej 40% trasy
        dni = []
        for data, siatka in zdj.items():
            czesci = 0
            for c in range(10):
                a = len(probki) * c // 10
                b = max(a + 1, len(probki) * (c + 1) // 10)
                czesci += any(siatka.blisko(p) for p in probki[a:b])
            if czesci >= 4:
                dni.append(data)
        if dni:
            return w("zdjecia", pokrycie, dni)
    if pokrycie >= CZESCIOWO:
        return w("czesciowo", pokrycie, daty)
    linia, km = Siatka(probki, 200), s["km"]
    razem = km * 2 if s.get("tamIzPowrotem") else km
    dni = [d for d, m in marsze if max(1.0, km * 0.5) <= m["km"] <= razem * 1.6 and linia.blisko(m["od"]) and linia.blisko(m["do"])]
    return w("marsz", pokrycie, dni) if dni else w("brak", pokrycie, daty)


def przejscia(lista: list[dict], wyp: dict, zdjecia: list, reczne: dict) -> dict:
    def slady_(rower: bool):
        return [(a["data"], Siatka(probkuj([tuple(p[:2]) for p in a["slad"]], 20), 45)) for a in wyp["aktywnosci"]
                if len(a["slad"]) >= 2 and ("ride" in (a.get("typ") or "").lower()) == rower]
    sl, jazdy = slady_(False), slady_(True)
    dnia: dict[str, list] = {}
    for z in zdjecia:
        if len(z[4]) >= 10:
            dnia.setdefault(z[4][:10], []).append((z[1], z[2]))
    zdj = {d: Siatka(l, 70) for d, l in dnia.items() if len(l) >= 4}
    marsze = [(d["data"], m) for t in wyp["wyprawy"] for d in t["dni"] for m in d["marsze"]]
    wynik = {}
    for s in lista:
        odcinki = s["probki"] if s.get("warianty") else [[p for o in s["probki"] for p in o]]
        if s.get("rodzaj") == "rower":   # trasę rowerową zalicza tylko przejazd rowerem — zdjęcia i marsze o nim nie mówią
            wynik[s["id"]] = _jeden(s, odcinki[0] if odcinki else [], jazdy, {}, [], reczne.get(s["id"]))
            continue
        wyniki = [_jeden(s, o, sl, zdj, marsze, reczne.get(s["id"])) for o in odcinki] or [_jeden(s, [], sl, zdj, marsze, reczne.get(s["id"]))]
        wynik[s["id"]] = max(wyniki, key=lambda x: x["pokrycie"] + (1 if x["dowod"] in ("slad", "recznie") else 0))
    return wynik


def zdjecia_szlaku(s: dict, zdjecia: list, m: float = 60) -> list:
    siatka = Siatka([p for o in s["punkty"] for p in probkuj(o, 25)], m)
    return [z for z in zdjecia if siatka.blisko((z[1], z[2]))]


# --- wspólny stan z telefonem: oznaczenia i plan dnia ---------------------------------------------------------------------
def _plik(katalog, wyspa: str) -> Path:
    return Path(katalog) / "podroze" / f"wyspa-{wyspa}.json"


def wspolny(katalog, wyspa: str) -> dict:
    d = plik_json.czytaj(_plik(katalog, wyspa)) or {}
    return {"oznaczenia": d.get("oznaczenia") or {}, "plany": d.get("plany") or {"t": 0, "lista": []}, "wycieczki": d.get("wycieczki") or {}}


def scal(katalog, wyspa: str, dane: dict) -> dict:
    """Dokłada zmiany z drugiej strony (telefon albo komputer): nowsza wygrywa. Zwraca stan po scaleniu."""
    limit = int(time.time() * 1000) + 60_000   # zegar telefonu może się spieszyć, ale zmiana „z przyszłości” nie blokuje następnych
    with _blokada:
        d = wspolny(katalog, wyspa)
        ozn = dane.get("oznaczenia")
        for id_, x in (ozn.items() if isinstance(ozn, dict) else ()):
            if not (isinstance(x, dict) and re.fullmatch(r"[\w.\-]{1,60}", str(id_)) and x.get("v") in (True, False, None)):
                continue
            t = min(int(x.get("t") or 0), limit)
            if t > (d["oznaczenia"].get(id_) or {}).get("t", -1):
                d["oznaczenia"][id_] = {"v": x.get("v"), "t": t}
        p = dane.get("plany")
        if isinstance(p, dict) and isinstance(p.get("lista"), list) and len(json.dumps(p)) < 300_000:
            t = min(int(p.get("t") or 0), limit)
            if t > d["plany"]["t"]:
                d["plany"] = {"t": t, "lista": p["lista"][:10]}
        wyc = dane.get("wycieczki")
        for id_, x in (list(wyc.items())[:100] if isinstance(wyc, dict) else ()):   # każda wycieczka osobno; usunięta zostaje jako v = null
            if not (isinstance(x, dict) and re.fullmatch(r"[\w\-]{1,40}", str(id_)) and (x.get("v") is None or isinstance(x["v"], dict)) and len(json.dumps(x)) < 400_000):
                continue
            t = min(int(x.get("t") or 0), limit)
            if t > (d["wycieczki"].get(id_) or {}).get("t", -1):
                d["wycieczki"][id_] = {"v": x.get("v"), "t": t}
        f = _plik(katalog, wyspa)
        f.parent.mkdir(parents=True, exist_ok=True)
        plik_json.zapisz(f, d)
        return d


# --- status szlaków na Maderze (jak StatusIfcn.kt) ------------------------------------------------------------------------
ADRES = ("https://ifcn.madeira.gov.pt/pt/atividades-de-natureza/percursos-pedestres-recomendados/"
         "percursos-pedestres-recomendados.html")
_STAN = re.compile(r"^(ABERTO/OPEN|ENCERRADO/CLOSED|ABERTO|ENCERRADO)\s*", re.I)


def odczytaj_status(strona: str) -> dict:
    def tekst(h):
        return re.sub(r"[\s\xa0]+", " ", html.unescape(re.sub(r"(?s)<[^>]+>", " ", h))).strip()
    w, tabela = {}, 0
    for tr in re.findall(r"(?s)<tr.*?</tr>", strona):
        k = [tekst(x) for x in re.findall(r"(?s)<t[dh].*?</t[dh]>", tr)]
        if any("NOME DO PERCURSO" in x for x in k):
            tabela += 1
            continue
        if not tabela or len(k) < 6 or not re.fullmatch(r"\d+(\.\d+)?", k[1]) or not _STAN.match(k[5]):
            continue
        w[("PS PR " if tabela > 1 else "PR ") + k[1]] = {
            "otwarty": k[5].upper().startswith("ABERTO"), "uwaga": _STAN.sub("", k[5]).removesuffix("MAPA").strip()}
    return w


def pobierz_status(katalog) -> dict:
    """Aktualny status prosto z IFCN; przy błędzie zostaje poprzedni."""
    f = Path(katalog) / "podroze" / "status-madera.json"
    try:
        z = urllib.request.Request(ADRES, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
        with urllib.request.urlopen(z, timeout=25) as r:
            s = odczytaj_status(r.read(5 << 20).decode("utf-8", "replace"))
        if len(s) < 20:
            raise ValueError("strona IFCN ma inny układ niż zwykle")
    except (OSError, ValueError) as e:
        LOG.info("Status szlaków: %s", e)
        return {"blad": f"Nie udało się pobrać statusu: {e}"}
    d = {"pobrano": time.strftime("%Y-%m-%d %H:%M"), "szlaki": s}
    f.parent.mkdir(parents=True, exist_ok=True)
    plik_json.zapisz(f, d)
    return d


def _status(katalog, wyspa: str, d: dict) -> dict:
    s = plik_json.czytaj(Path(katalog) / "podroze" / "status-madera.json") if wyspa == "madera" else None
    return s if s and s["pobrano"][:10] >= d["stan"] else {"pobrano": d["stan"], "szlaki": {}}


# --- odpowiedź dla zakładki -----------------------------------------------------------------------------------------------
_pamiec: dict[str, tuple] = {}


def _zdjecia(stan, wyspa: str) -> tuple[str, list]:
    for z in ("przegladarka", "biblioteka", "wszystko"):   # pierwszy zbiór, w którym są zdjęcia z wyspy (jak w aplikacji)
        p = madera.zdjecia(stan.galeria(z), wyspa)["punkty"]
        if p:
            return z, p
    return "przegladarka", []


def _przejscia(stan, wyspa: str) -> tuple:
    kat, d = stan.katalog, szlaki(wyspa)
    wsp = wspolny(kat, wyspa)
    z, zdj = _zdjecia(stan, wyspa)
    trips = podroze.folder_danych(kat) / "sample-trips.json"
    pl_sl = sorted((podroze.folder_danych(kat) / "slady").glob("*.json"))
    klucz = (trips.stat().st_mtime if trips.exists() else 0, tuple((p.name, p.stat().st_mtime) for p in pl_sl), z, len(zdj),
             zdj[0][0] if zdj else 0, json.dumps(wsp["oznaczenia"], sort_keys=True))
    if (p := _pamiec.get(wyspa)) and p[0] == klucz:
        prz, wyp = p[1], p[2]
    else:
        wyp = madera.wyprawy(kat, wyspa)
        reczne = {k: x["v"] for k, x in wsp["oznaczenia"].items() if x["v"] is not None}
        prz = przejscia(d["pr"] + d["inne"], wyp, zdj, reczne)
        _pamiec[wyspa] = (klucz, prz, wyp)
    return d, wsp, z, zdj, prz, wyp


def dane(stan, wyspa: str) -> dict:
    kat = stan.katalog
    d, wsp, z, zdj, prz, wyp = _przejscia(stan, wyspa)
    st = _status(kat, wyspa, d)

    def szlak(s):
        return {**{k: v for k, v in s.items() if k not in ("punkty", "probki", "slad")},
                **st["szlaki"].get(s.get("ref"), {}), "linie": s["punkty"], "przejscie": prz[s["id"]], "reczne": (wsp["oznaczenia"].get(s["id"]) or {}).get("v")}
    return {"wyspa": wyspa, "status": st["pobrano"], "pr": [szlak(s) for s in d["pr"]], "inne": [szlak(s) for s in d["inne"]],
            "miejsca": miejsca(wyspa), "wyprawy": [{k: t[k] for k in ("id", "tytul", "od", "do")} for t in wyp["wyprawy"]],
            "zbior": z, "zdjecia": zdj, "przewodnik": madera.miejsca(kat, wyspa)["miejsca"], "plany": wsp["plany"], "wycieczki": _aktywne(wsp, wyspa), "lotnisko": wycieczki.LOTNISKA[wyspa], "linki": linki(wyspa)}


def przy_szlaku(stan, wyspa: str, id_: str) -> dict:
    d = szlaki(wyspa)
    s = next((s for s in d["pr"] + d["inne"] if s["id"] == id_), None)
    z, zdj = _zdjecia(stan, wyspa)
    return {"zbior": z, "zdjecia": zdjecia_szlaku(s, zdj)[:200] if s else []}


def oznacz(stan, wyspa: str, id_: str, v) -> None:
    scal(stan.katalog, wyspa, {"oznaczenia": {id_: {"v": v if v in (True, False) else None, "t": int(time.time() * 1000)}}})


# --- wycieczki: plan na kilka dni ------------------------------------------------------------------------------------------
def _aktywne(wsp: dict, wyspa: str) -> dict:
    wynik = {}
    for k, x in wsp["wycieczki"].items():
        if x.get("v"):
            try:
                wynik[k] = wycieczki.uzupelnij(wyspa, x["v"])
            except (ValueError, TypeError, AttributeError) as e:   # niepełna wycieczka nie może zatrzymać całej zakładki
                LOG.warning("Wycieczka %s pominięta: %s", k, e)
    return wynik


def planer(stan, wyspa: str, od: str, do: str) -> wycieczki.Planer:
    d, _, _, _, prz, _ = _przejscia(stan, wyspa)
    st = _status(stan.katalog, wyspa, d)["szlaki"]
    return wycieczki.Planer(wyspa, [{**s, **st.get(s.get("ref"), {})} for s in d["pr"] + d["inne"]], miejsca(wyspa), madera.miejsca(stan.katalog, wyspa)["miejsca"],
                            {k for k, x in prz.items() if x["dowod"] in ("slad", "recznie")}, wycieczki.prognozy(wyspa, od, do))


def zapisz_wycieczke(stan, wyspa: str, id_: str, v: dict | None, uloz: dict | None = None) -> dict:
    """Zapis z zakładki na komputerze: godziny i koszty liczą się od nowa. `uloz` = {dzien, godzin, trudnosc…} dobiera szlaki."""
    n = None
    if v is not None:
        w = wycieczki.uporzadkuj(wyspa, v)
        p = planer(stan, wyspa, w["od"], w["do"])
        if uloz is not None:
            n = wycieczki.wypelnij(p, w, uloz, str(uloz.get("dzien") or ""))
        v = wycieczki.policz(p, w)
    wsp = scal(stan.katalog, wyspa, {"wycieczki": {id_: {"v": v, "t": int(time.time() * 1000)}}})
    return {"wycieczki": _aktywne(wsp, wyspa), "ulozono": n}
