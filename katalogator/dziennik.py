"""📖 Dziennik wyprawy: tekst dzień po dniu ułożony z trasy, zdjęć, osób i miejsc. Poprawiasz go i zapisujesz; potem trafia
do albumu, filmu i wyprawy bez internetu.

Zdania powstają na tym komputerze, bez AI i bez zmyślania: jest w nich tylko to, co wynika z danych. Formy są nieosobowe,
bo program nie wie, kto to czyta. Klucz to data początku wyprawy (numery wypraw się zmieniają), tak jak w kosztach.
"""
from __future__ import annotations

import re
import time
from datetime import date

from . import miejsca, plik_json, podroze, wspomnienia, zdjecia_wypraw

PLIK = "dziennik.json"
_BEZ_NAZWY = {"", "dom", "home", "odwiedzone miejsce", "miejsce bez nazwy", "praca", "lotnisko"}


def _km(x: float) -> str:
    return f"{x:.0f}" if x >= 20 else f"{x:.1f}".replace(".", ",").removesuffix(",0")


def _i(lista: list[str]) -> str:
    return lista[0] if len(lista) == 1 else ", ".join(lista[:-1]) + " i " + lista[-1] if lista else ""


def _godz(z: str) -> str:
    return z[11:16].lstrip("0") if len(z) >= 16 else ""


def _suma(dzien: dict, wzor: str) -> float:
    return sum(float(e.get("distanceMeters") or 0) for e in dzien.get("events") or [] if e.get("type") == "activity" and re.search(wzor, str(e.get("activityType") or ""))) / 1000


def dzien_tekst(d: dict, zdj: list[tuple], osoby: list[str], pierwszy: bool, ostatni: bool, znane: set[str]) -> str:
    """Kilka zdań o jednym dniu; pusty tekst, gdy nic o nim nie wiadomo. `znane`: miejsca opisane wcześniej."""
    zd = []
    nazwy = [n for e in d.get("events") or [] if e.get("type") == "place" and (n := str(e.get("name") or e.get("placeName") or "").strip()).lower() not in _BEZ_NAZWY]
    nazwy = list(dict.fromkeys(nazwy))
    lot, autem = _suma(d, "FLY"), _suma(d, "VEHICLE|CAR|BUS")
    pociag, prom = _suma(d, "TRAIN"), _suma(d, "FERRY|BOAT")
    if lot > 100:
        zd.append(("Podróż zaczyna się w powietrzu" if pierwszy else "Czas wracać: lot" if ostatni else "Tego dnia lot") + f", {_km(lot)} km.")
    elif pociag > 20:
        zd.append(f"Droga pociągiem, {_km(pociag)} km.")
    if prom > 2:
        zd.append(f"Po drodze prom, {_km(prom)} km.")
    slady = [s for s in d.get("mountainTracks") or [] if float(s.get("distanceKm") or 0) >= 1]
    for s in sorted(slady, key=lambda s: -float(s.get("distanceKm") or 0))[:2]:
        gora, h = float(s.get("elevationGainM") or 0), float(s.get("durationMin") or 0)
        n = str(s.get("name") or "").strip()
        fakty = [f"{_km(float(s['distanceKm']))} km"] + ([f"{gora:.0f} m podejścia"] if gora >= 50 else []) + ([f"{int(h // 60)} h" + (f" {int(h % 60)} min" if h % 60 >= 1 else "")] if h >= 60 else [])
        zd.append((f"Główny punkt dnia: {n}, " if n and s is slady[0] else f"Do tego {n}, " if n else "Na szlaku ") + _i(fakty) + ".")
    nowe = [n for n in nazwy if n not in znane]
    if nowe:
        if len(nowe) == 1:
            zd.append(f"Odwiedzone miejsce: {nowe[0]}.")
        else:
            zd.append(f"Po kolei: {_i(nowe[:6])}" + (f", a do tego jeszcze {len(nowe) - 6} innych miejsc" if len(nowe) > 6 else "") + ".")
        znane.update(nowe)
    elif not nazwy:                                     # bez nazw z osi czasu: miejscowości ze zdjęć
        gdzie = [miejsca.etykieta(z[2], z[3]) for z in zdj if len(z) > 3 and isinstance(z[2], (int, float)) and isinstance(z[3], (int, float))]
        gdzie = [n for n in dict.fromkeys(gdzie) if not n.startswith("@") and n not in znane][:4]
        if gdzie:
            zd.append(f"Zdjęcia prowadzą przez: {_i(gdzie)}.")
            znane.update(gdzie)
    pieszo = float(d.get("walkDistanceKm") or 0)
    ruch = ([f"{_km(pieszo)} km pieszo"] if pieszo >= 1 and not (slady and pieszo < 1.3 * sum(float(s["distanceKm"]) for s in slady)) else []) + ([f"{_km(autem)} km autem"] if autem >= 5 else [])
    if ruch:
        zd.append(f"Razem {_i(ruch)}.")
    if osoby:
        zd.append(f"Na zdjęciach {'jest ' if len(osoby) == 1 else 'są '}{_i(osoby[:6])}.")
    a, b = (str(zdj[0][0])[11:16], str(zdj[-1][0])[11:16]) if len(zdj) >= 2 else ("", "")
    wstali, zeszlo = "03:00" <= a < "07:00", b >= "21:30"          # zwykłe godziny nic nie mówią
    if wstali or zeszlo:
        zd.append("Pierwsze zdjęcie jest już z " + _godz(zdj[0][0]) + (f", ostatnie z {b}." if zeszlo else ".") if wstali else f"Ostatnie zdjęcie jest z {b}.")
    return " ".join(zd)


def uloz(stan, id_: str, ukryte=()) -> dict:
    """{"wstep": …, "dni": {data: tekst}} z danych wyprawy."""
    w = wspomnienia.wyprawa(stan, id_)
    if not w:
        return {"blad": "Nie ma już tej wyprawy."}
    tr = zdjecia_wypraw.trasy(stan.katalog).get(id_)
    zdj = [z for z in zdjecia_wypraw.z_dni(stan, *tr) if z[1] not in ukryte] if tr else []
    twarze = wspomnienia.podpisane_twarze(stan) if zdj else {}
    wg: dict[str, list] = {}
    for z in zdj:
        wg.setdefault(str(z[0])[:10], []).append(z)
    dni = {str(d.get("date") or "")[:10]: d for d in w.get("days") or []}
    daty = sorted({x for x in (*dni, *wg) if re.fullmatch(r"\d{4}-\d\d-\d\d", x)})
    od, do = str(w["startDate"])[:10], str(w.get("endDate") or w["startDate"])[:10]
    kto = [o["nazwa"] for o in wspomnienia.uczestnicy(zdj, twarze)]
    znane: set[str] = set()
    poprzednio = set(kto)                   # skład z wstępu; dzień wymienia osoby dopiero, gdy jest inny
    teksty = {}
    for d in daty:
        l_ = wg.get(d, [])
        osoby = [o["nazwa"] for o in wspomnienia.uczestnicy(l_, twarze)]
        inni = osoby if set(osoby) != poprzednio else []
        poprzednio = set(osoby) or poprzednio
        t = dzien_tekst(dni.get(d) or {}, l_, inni, d == od, d == do and od != do, znane)
        if t:
            teksty[d] = t
    n = (date.fromisoformat(do) - date.fromisoformat(od)).days + 1
    pieszo = sum(float(d.get("walkDistanceKm") or 0) for d in dni.values())
    w_gore = sum(float(s.get("elevationGainM") or 0) for d in dni.values() for s in d.get("mountainTracks") or [])
    liczby = ([f"{_km(pieszo)} km pieszo"] if pieszo >= 2 else []) + ([f"{w_gore:.0f} m w górę"] if w_gore >= 200 else []) + ([f"{len(zdj)} " + ("zdjęcie" if len(zdj) == 1 else "zdjęcia" if len(zdj) % 10 in (2, 3, 4) and len(zdj) % 100 not in (12, 13, 14) else "zdjęć")] if zdj else [])
    wstep = ("Jeden dzień" if n == 1 else f"{n} dni") + (f", {_i(liczby)}" if liczby else "") + "." + (f" Na zdjęciach {'jest ' if len(kto) == 1 else 'są '}{_i(kto[:8])}." if kto else "")
    return {"wstep": wstep, "dni": teksty}


def _wszystkie(katalog) -> dict:
    try:
        return plik_json.czytaj(podroze.folder_danych(katalog) / PLIK) or {}
    except (OSError, ValueError):
        return {}


def zapisany(katalog, od: str) -> dict | None:
    d = _wszystkie(katalog).get(str(od)[:10])
    return d if isinstance(d, dict) else None


def pobierz(stan, id_: str, nowy: bool = False, ukryte=()) -> dict:
    w = wspomnienia.wyprawa(stan, id_)
    if not w:
        return {"error": "Nie ma już tej wyprawy."}
    z = None if nowy else zapisany(stan.katalog, str(w["startDate"]))
    d = z or uloz(stan, id_, ukryte)
    dni = sorted({*d.get("dni", {}), *(str(x.get("date") or "")[:10] for x in w.get("days") or [])} - {""})
    return {"zapisany": bool(z), "wstep": d.get("wstep", ""), "dni": [{"data": x, "tekst": d.get("dni", {}).get(x, "")} for x in dni]}


def zapisz(katalog, d: dict) -> dict:
    """{data: początek, wstep, dni: {data: tekst}}; pusty tekst usuwa dziennik."""
    try:
        od = date.fromisoformat(str(d.get("data"))[:10]).isoformat()
        dni = {date.fromisoformat(str(k)[:10]).isoformat(): str(v).strip()[:8000] for k, v in list((d.get("dni") or {}).items())[:130] if str(v).strip()}
    except (ValueError, TypeError, AttributeError):
        return {"blad": "Nieprawidłowy dziennik."}
    wstep = str(d.get("wstep") or "").strip()[:8000]
    p = podroze.folder_danych(katalog) / PLIK
    p.parent.mkdir(parents=True, exist_ok=True)
    with podroze._blokada:
        w = _wszystkie(katalog)
        if dni or wstep:
            w[od] = {"wstep": wstep, "dni": dni, "czas": int(time.time())}
        else:
            w.pop(od, None)
        plik_json.zapisz(p, w)
    return {"ok": True}
