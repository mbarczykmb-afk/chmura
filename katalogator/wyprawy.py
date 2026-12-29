"""✈ Generator wypraw: oś czasu Google (eksport z telefonu: semanticSegments) → dziennik wypraw dla Podróży.

Bez żadnych danych osobistych w kodzie: dom jest wykrywany sam (miejsce, w którym spędzasz najwięcej czasu, albo
wizyty oznaczone przez Google jako „HOME”), wyprawa to pobyt dalej niż 100 km od domu albo lot. Nazwy miejsc: offline
(najbliższa miejscowość PL / kraj z wbudowanej bazy) i — gdy zaznaczysz — z OpenStreetMap (Nominatim, 1 zapytanie/s,
wyniki zapamiętane w places_cache.json; do serwisu trafiają tylko współrzędne odwiedzonych miejsc, nic więcej).
Wynik: <dane>/podroze/dane/sample-trips.json (poprzedni plik zostaje jako kopia .poprzedni).
"""
from __future__ import annotations

import json
import logging
import math
import os
import re
import shutil
import threading
import time
import urllib.parse
import urllib.request
import zipfile
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

from . import miejsca, nazwy_swiata, plik_json, podroze

LOG = logging.getLogger("katalogator.wyprawy")

PROMIEN_KM = 100.0     # dalej niż tyle od domu = poza domem
LUKA_DNI = 2.5         # przerwa między zdarzeniami „poza domem” kończąca wyprawę
MIN_ZDARZEN = 5        # krótszy pobyt bez lotu to nie wyprawa
OKOLICA_DOMU_KM = 15.0  # miejscowości tak blisko domu nie nazywają wyprawy
POD_DOMEM_KM = 25.0    # przejazd kończący się tak blisko domu to powrót (parkowanie, zakupy po drodze)
NOC_W_DOMU_H = 8        # powrót do domu na co najmniej tyle godzin to koniec wyprawy, nawet gdy nazajutrz jest następna
OSM_MAKS = 400         # najwyżej tyle nowych zapytań do OpenStreetMap w jednym uruchomieniu (reszta przy następnym)
MIESIACE = ["styczeń", "luty", "marzec", "kwiecień", "maj", "czerwiec", "lipiec", "sierpień", "wrzesień",
            "październik", "listopad", "grudzień"]
GRADIENTY = ["from-teal-600 to-emerald-700", "from-sky-600 to-blue-700", "from-amber-600 to-orange-700",
             "from-purple-600 to-pink-700", "from-rose-600 to-red-800", "from-indigo-600 to-slate-800",
             "from-emerald-700 to-slate-800", "from-cyan-700 to-slate-800"]

_stan_przerwij = threading.Event()


class Przerwano(Exception):
    pass


def przerwij() -> None:
    _stan_przerwij.set()


# --- współrzędne i czas --------------------------------------------------------------------------------------------------
def wsp(v):
    """Współrzędne z formatów Google: „50.1°, 19.9°”, „geo:50.1,19.9”, {latLng}, {latitudeE7, longitudeE7} → (lat, lon)."""
    if not v:
        return None
    if isinstance(v, dict):
        if v.get("latLng"):
            return wsp(v["latLng"])
        if v.get("latitude") is not None and v.get("longitude") is not None:
            return _ok(float(v["latitude"]), float(v["longitude"]))
        if v.get("latitudeE7") is not None and v.get("longitudeE7") is not None:
            return _ok(v["latitudeE7"] / 1e7, v["longitudeE7"] / 1e7)
        return None
    if isinstance(v, str):
        cz = v.replace("°", "").replace("geo:", "").strip().split(",")
        if len(cz) >= 2:
            try:
                return _ok(float(cz[0]), float(cz[1]))
            except ValueError:
                return None
    return None


def _ok(lat: float, lon: float):
    return (lat, lon) if -90 <= lat <= 90 and -180 <= lon <= 180 else None


def odl_km(a, b) -> float:
    R = 6371.0
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * R * math.asin(math.sqrt(h))


def _czas(s: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")) if s else None
    except ValueError:
        return None


def _godz(a: str | None, b: str | None) -> float:
    ta, tb = _czas(a), _czas(b)
    return max(0.0, (tb - ta).total_seconds() / 3600) if ta and tb else 0.0


# --- odczyt pliku -----------------------------------------------------------------------------------------------------------
def wczytaj(plik: str) -> list[dict]:
    """semanticSegments z pliku .json albo .zip (największy .json w archiwum)."""
    p = Path(plik)
    if not p.is_file():
        raise ValueError("Nie ma takiego pliku.")
    if zipfile.is_zipfile(p):   # po treści, nie po nazwie: z telefonu archiwum przychodzi bez rozszerzenia
        with zipfile.ZipFile(p) as z:
            js = sorted((i for i in z.infolist() if i.filename.lower().endswith(".json")),
                        key=lambda i: ("timeline" not in i.filename.lower().rsplit("/", 1)[-1], -i.file_size))
            if not js:
                raise ValueError("W archiwum ZIP nie ma pliku .json z osią czasu.")
            with z.open(js[0]) as f:
                dane = json.load(f)
    else:
        with open(p, "r", encoding="utf-8") as f:
            dane = json.load(f)
    seg = dane.get("semanticSegments") if isinstance(dane, dict) else dane   # iPhone zapisuje samą listę
    seg = [s for s in seg if isinstance(s, dict)] if isinstance(seg, list) else None
    if seg and not any(k in s for s in seg for k in ("visit", "activity", "timelinePath")):
        seg = None
    if not isinstance(seg, list) or not seg:
        raise ValueError("To nie wygląda na eksport osi czasu z telefonu (brak „semanticSegments”). W Google Maps: "
                         "Ustawienia → Twoja oś czasu → Eksportuj dane z osi czasu — plik Timeline.json.")
    return seg


# --- analiza -----------------------------------------------------------------------------------------------------------------
def zdarzenia(segmenty: list[dict]) -> list[dict]:
    """Wizyty (place) i przejazdy / loty / spacery (activity) w jednym formacie. Dni, w których Google zapisał same punkty
    trasy (bez rozpoznanych wizyt), też się liczą: z punktów powstają miejsca."""
    wynik, punkty = [], []
    for s in segmenty:
        st, en = s.get("startTime"), s.get("endTime")
        if not st:
            continue
        if "visit" in s:
            tc = (s["visit"] or {}).get("topCandidate") or {}
            c = wsp(tc.get("placeLocation"))
            if c:
                wynik.append({"type": "place", "startTime": st, "endTime": en or st, "date": st[:10], "lat": c[0], "lon": c[1],
                              "home": str(tc.get("semanticType") or "").upper().endswith("HOME"), "placeId": tc.get("placeId") or ""})
        elif "activity" in s:
            a = s["activity"] or {}
            typ = str((a.get("topCandidate") or {}).get("type") or "UNKNOWN").upper().replace(" ", "_")
            sc, ec = wsp(a.get("start")), wsp(a.get("end"))
            sciezka = [c for c in (wsp(p.get("point")) for p in s.get("timelinePath") or []) if c]
            wynik.append({"type": "activity", "startTime": st, "endTime": en or st, "date": st[:10], "activityType": typ,
                          "distanceMeters": float(a.get("distanceMeters") or 0), "startCoords": sc, "endCoords": ec,
                          "pathPoints": sciezka})
        elif s.get("timelinePath"):
            for q in s["timelinePath"]:
                c = wsp(q.get("point"))
                if c:
                    punkty.append((q.get("time") or st, c))
    znane, o = {e["date"] for e in wynik}, None
    for kiedy, c in sorted(punkty):
        if kiedy[:10] in znane:
            continue
        if o and o["date"] == kiedy[:10] and odl_km((o["lat"], o["lon"]), c) <= 1.0:
            o["endTime"] = kiedy
        else:
            o = {"type": "place", "startTime": kiedy, "endTime": kiedy, "date": kiedy[:10], "lat": c[0], "lon": c[1], "home": False, "placeId": ""}
            wynik.append(o)
    return wynik


def wykryj_dom(zd: list[dict]):
    """Dom: wizyty oznaczone „HOME” (najczęstsza komórka 0,02°), w razie braku — miejsce o największym czasie pobytu."""
    def komorka(e):
        return (round(e["lat"] / 0.02), round(e["lon"] / 0.02))
    wizyty = [e for e in zd if e["type"] == "place"]
    if not wizyty:
        return None
    dom = [e for e in wizyty if e.get("home")]
    licz: Counter = Counter()
    if dom:
        for e in dom:
            licz[komorka(e)] += 1
    else:
        for e in wizyty:
            licz[komorka(e)] += max(0.05, _godz(e["startTime"], e["endTime"]))
    k = licz.most_common(1)[0][0]
    w = [e for e in (dom or wizyty) if komorka(e) == k]
    return (sum(e["lat"] for e in w) / len(w), sum(e["lon"] for e in w) / len(w))


def _koniec_zd(e: dict, poczatek: bool = False):
    """Położenie na początku / końcu zdarzenia: miejsce ma jedno, przejazd dwa."""
    if e.get("type") == "place":
        return wsp({"latitude": e["lat"], "longitude": e["lon"]}) if e.get("lat") is not None and e.get("lon") is not None else None
    c = e.get("startCoords" if poczatek else "endCoords")
    try:
        return (float(c["lat"]), float(c["lon"])) if isinstance(c, dict) else (float(c[0]), float(c[1])) if c else None
    except (KeyError, TypeError, ValueError, IndexError):
        return None


def podziel_domem(g: list[dict], dom, pobyty=(), min_czesc: int = 3) -> list[list[dict]]:
    """Dwa wyjazdy z nocą w domu pomiędzy (Zakopane, dom, Opoczno) to dwie wyprawy. Dowodem powrotu jest przejazd kończący się albo
    zaczynający pod domem lub wizyta w domu (`pobyty`: początek, koniec). Części po parę zdarzeń zostają razem, żeby nic nie zniknęło."""
    def w_domu(p) -> bool:
        return p is not None and odl_km(dom, p) <= POD_DOMEM_KM

    def dojechal(i: int) -> bool:
        """Przejazd bez zapisanego celu, którego długość zgadza się z drogą do domu."""
        e, km = g[i], float(g[i].get("distanceMeters") or 0) / 1000
        skad = _koniec_zd(e, True) or next((p for x in g[i - 1::-1] if i and (p := _koniec_zd(x))), None)
        return e.get("type") == "activity" and not _koniec_zd(e) and skad is not None and (d := odl_km(dom, skad)) > 50 and d <= km <= 1.6 * d

    def godzin(a, b) -> float:
        try:
            return (b - a).total_seconds() / 3600 if a and b else 0.0
        except TypeError:      # jedna godzina ze strefą, druga bez
            return (b.replace(tzinfo=None) - a.replace(tzinfo=None)).total_seconds() / 3600
    def byl_w_domu(i: int, a, b) -> bool:
        """Pobyt w domu w przerwie. Zdjęcie w domu mógł zrobić ktoś inny, więc musi być czas na drogę, a krótki ślad liczy się
        tylko wtedy, gdy dalej jedziesz gdzie indziej niż przedtem."""
        p, q = _koniec_zd(g[i - 1]), _koniec_zd(g[i], True)
        droga = sum(odl_km(dom, x) for x in (p, q) if x) / 80
        if godzin(a, b) < NOC_W_DOMU_H + droga:
            return False
        gdzie_indziej = not p or not q or odl_km(p, q) > 30
        return any(godzin(a, k) > 0 and godzin(s, b) > 0 and (gdzie_indziej or godzin(s, k) >= 1) for s, k in pobyty)
    czesci, od = [], 0
    for i in range(1, len(g)):
        a, b = _czas(g[i - 1].get("endTime") or g[i - 1].get("startTime")), _czas(g[i].get("startTime"))
        if godzin(a, b) < NOC_W_DOMU_H:
            continue
        if (w_domu(_koniec_zd(g[i - 1])) or dojechal(i - 1) or w_domu(_koniec_zd(g[i], True)) or byl_w_domu(i, a, b)) \
                and i - od >= min_czesc and len(g) - i >= min_czesc:
            czesci.append(g[od:i])
            od = i
    return [*czesci, g[od:]]


def wyprawy_z_zdarzen(zd: list[dict], dom, promien_km: float = PROMIEN_KM, min_zdarzen: int = MIN_ZDARZEN) -> list[list[dict]]:
    for e in zd:
        if e["type"] == "place":
            e["dom_km"] = odl_km(dom, (e["lat"], e["lon"]))
        else:   # przejazd z / do domu też należy do wyprawy: liczy się dalszy z końców
            e["dom_km"] = max([odl_km(dom, c) for c in (e.get("startCoords"), e.get("endCoords")) if c] or [0.0])
    daleko = sorted((e for e in zd if e["dom_km"] > promien_km or e.get("activityType") == "FLYING"),
                    key=lambda e: e["startTime"])
    wyprawy, biezaca = [], []
    pobyty = [(p, k) for e in zd if e["type"] == "place" and e["dom_km"] <= OKOLICA_DOMU_KM and (p := _czas(e["startTime"])) and (k := _czas(e.get("endTime") or e["startTime"]))]

    def zamknij():
        if biezaca and (len(biezaca) >= min_zdarzen or any(x.get("activityType") == "FLYING" for x in biezaca)):
            a, b = biezaca[0]["startTime"][:10], biezaca[-1]["startTime"][:10]
            wyprawy.extend(podziel_domem(biezaca, dom, [(p, k) for p, k in pobyty if a <= p.date().isoformat() <= b or a <= k.date().isoformat() <= b]))
    for e in daleko:
        if biezaca:
            a, b = _czas(biezaca[-1]["startTime"]), _czas(e["startTime"])
            if a and b and (b - a).total_seconds() / 86400 > LUKA_DNI:
                zamknij()
                biezaca = []
        biezaca.append(e)
    zamknij()
    return wyprawy


# --- nazwy ------------------------------------------------------------------------------------------------------------------
def _nazwy_krajow() -> dict[str, str]:
    wynik: dict[str, str] = {}
    for nazwa, kod in miejsca.KRAJE_NAZWY.items():
        wynik.setdefault(kod, nazwa[:1].upper() + nazwa[1:])
    return wynik


def flaga(kod: str) -> str:
    return "".join(chr(0x1F1E6 + ord(c) - 65) for c in kod.upper()) if len(kod) == 2 and kod.isalpha() else "🗺️"


_KAT_OSM = {"hotel": ("lodging", "🏨"), "guest_house": ("lodging", "🏨"), "hostel": ("lodging", "🏨"), "apartment": ("lodging", "🏨"),
            "motel": ("lodging", "🏨"), "alpine_hut": ("lodging", "🏔️"), "restaurant": ("food", "🍽️"), "cafe": ("food", "☕"),
            "fast_food": ("food", "🍽️"), "bar": ("food", "🍽️"), "pub": ("food", "🍽️"), "peak": ("attraction", "⛰️"),
            "volcano": ("attraction", "⛰️"), "beach": ("attraction", "🏖️"), "viewpoint": ("attraction", "🌄"),
            "museum": ("attraction", "🏛️"), "castle": ("attraction", "🏰"), "monument": ("attraction", "🏛️"),
            "aerodrome": ("transit", "✈️"), "station": ("transit", "🚆"), "bus_stop": ("transit", "🚌")}


def opisz_osm(dane: dict) -> dict:
    """Odpowiedź Nominatim → {name, city, country, category, icon} (jak w dawnym enrich_places_osm)."""
    a = dane.get("address") or {}
    typ = dane.get("type") or ""
    nazwa = ((dane.get("namedetails") or {}).get("name:pl") or (dane.get("namedetails") or {}).get("name") or dane.get("name") or "").strip()
    miasto = a.get("city") or a.get("town") or a.get("village") or a.get("municipality") or ""
    droga = a.get("road") or a.get("pedestrian") or a.get("footway")
    kat, ikona = _KAT_OSM.get(typ) or _KAT_OSM.get(a.get("tourism") or "") or _KAT_OSM.get(a.get("amenity") or "") or ("attraction", "📍")
    if len(nazwa) > 1:
        wys = f"{nazwa} ({miasto})" if miasto and miasto.lower() not in nazwa.lower() else nazwa
    elif droga:
        wys = f"{droga}, {miasto}" if miasto else droga
    elif miasto:
        wys = miasto
    else:
        wys = (dane.get("display_name") or "").split(",")[0]
    return {"name": wys or "Odwiedzone miejsce", "city": miasto, "country": a.get("country") or "", "category": kat, "icon": ikona}


def _osm(lat: float, lon: float) -> dict | None:
    url = "https://nominatim.openstreetmap.org/reverse?" + urllib.parse.urlencode(
        {"format": "json", "lat": f"{lat:.6f}", "lon": f"{lon:.6f}", "zoom": 18, "addressdetails": 1, "namedetails": 1,
         "accept-language": "pl"})
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Katalogator (dziennik wypraw)"}),
                                    timeout=15) as r:  # noqa: S310 — stały adres serwisu
            return opisz_osm(json.loads(r.read().decode("utf-8")))
    except Exception as e:  # noqa: BLE001 — brak sieci / limit: miejsce zostaje z nazwą offline
        LOG.info("OSM: %s", e)
        return None


def _wyspa(ev_list: list[dict]) -> str:
    """Madera albo Majorka, gdy to tam spędzono większość wyprawy."""
    from .madera import OBSZARY, na_wyspie
    m = [e for e in ev_list if e["type"] == "place" and not e.get("home")]
    for w in OBSZARY:
        if m and sum(na_wyspie(e["lat"], e["lon"], w) for e in m) * 2 > len(m):
            return w.capitalize()
    return ""


# --- budowa wypraw --------------------------------------------------------------------------------------------------------------
def zbuduj(wyprawy: list[list[dict]], dom, cache: dict, postep=None, przerwij_fn=None, osm: bool = False) -> list[dict]:
    kraje = _nazwy_krajow()
    kraj_domu = miejsca.najblizsze(*dom)[0] if dom else ""
    if osm:   # nazwy miejsc z OpenStreetMap — tylko dla miejsc spoza okolicy domu, z zapamiętywaniem wyników
        do_zapytan = []
        for ev_list in wyprawy:
            for e in ev_list:
                if e["type"] == "place" and not e.get("home") and e["dom_km"] > OKOLICA_DOMU_KM:
                    k = f"{e['lat']:.4f},{e['lon']:.4f}"
                    if k not in cache and (e["lat"], e["lon"]) not in [x[1] for x in do_zapytan]:
                        do_zapytan.append((k, (e["lat"], e["lon"])))
        do_zapytan = do_zapytan[:OSM_MAKS]
        for i, (k, (la, lo)) in enumerate(do_zapytan, 1):
            if przerwij_fn and przerwij_fn():
                raise Przerwano()
            if postep:
                postep(i, len(do_zapytan), f"Nazwy miejsc z OpenStreetMap: {i} z {len(do_zapytan)}")
            w = _osm(la, lo)
            if w:
                cache[k] = w
            time.sleep(1.1)   # limit serwisu: 1 zapytanie na sekundę

    def z_cache(lat, lon):
        w = cache.get(f"{lat:.4f},{lon:.4f}")
        if w:
            return w
        for k, v in cache.items():
            la, lo = k.split(",")
            if abs(float(la) - lat) < 0.0015 and abs(float(lo) - lon) < 0.0015:
                return v
        return None

    wynik = []
    for idx, ev_list in enumerate(wyprawy):
        dni_wyp = sorted({e["date"] for e in ev_list})
        d0, d1 = dni_wyp[0], dni_wyp[-1]
        dt0, dt1 = datetime.strptime(d0, "%Y-%m-%d"), datetime.strptime(d1, "%Y-%m-%d")
        czas_kraju: Counter = Counter()
        czas_miasta: Counter = Counter()
        nazwy_miejsc = set()
        dni: dict[str, list] = {}
        for e in ev_list:
            dni.setdefault(e["date"], []).append(e)
            if e["type"] == "place":
                kraj = miejsca.najblizsze(e["lat"], e["lon"])[0]
                h = max(0.1, _godz(e["startTime"], e["endTime"]))
                if kraj:
                    czas_kraju[kraj] += h
                if e["dom_km"] > OKOLICA_DOMU_KM and not e.get("home"):
                    w = z_cache(e["lat"], e["lon"])
                    miasto = (w or {}).get("city") or nazwy_swiata.nazwa(e["lat"], e["lon"])[1]
                    if miasto:
                        czas_miasta[miasto] += h
        top_kraje = [k for k, _ in czas_kraju.most_common(3) if k]
        obce = [k for k in top_kraje if k != kraj_domu]
        if obce:
            cel = " i ".join(kraje.get(k, k) for k in obce[:2])
            if czas_miasta and len(obce) == 1:
                cel += f" ({czas_miasta.most_common(1)[0][0]})"
            odznaka = f"{cel} • za granicą"
            ikona = flaga(obce[0])
        elif czas_miasta:
            cel = czas_miasta.most_common(1)[0][0]
            odznaka = f"{cel} • wyjazd"
            ikona = "📍"
        else:
            cel, odznaka, ikona = "Wyprawa", "Podróż", "🗺️"
        if w := _wyspa(ev_list):   # „Madera”, a nie „Portugalia (Funchal)”
            cel, odznaka = w, f"{w} • za granicą"
        tytul = f"{cel} ({MIESIACE[dt0.month - 1].capitalize()} {dt0.year})"
        gradient = GRADIENTY[sum(map(ord, cel)) % len(GRADIENTY)]

        dni_dane, suma_pieszo, suma_auto, suma_lot = [], 0.0, 0.0, 0.0
        for nr, d in enumerate(sorted(dni), start=1):
            pieszo = auto = 0.0
            sciezka, zdarzenia_dnia = [], []
            for e in sorted(dni[d], key=lambda x: x["startTime"]):
                t0, t1 = e["startTime"][11:16], e["endTime"][11:16]
                if e["type"] == "place":
                    w = z_cache(e["lat"], e["lon"])
                    if e.get("home") or e["dom_km"] <= 1.0:
                        nazwa, miasto, kat, ik = "Dom", "", "home", "🏠"
                    elif w:
                        nazwa, miasto, kat, ik = w["name"], w.get("city", ""), w.get("category", "attraction"), w.get("icon", "📍")
                    else:
                        nazwa, miasto = nazwy_swiata.nazwa(e["lat"], e["lon"])
                        nazwa = nazwa or kraje.get(miejsca.najblizsze(e["lat"], e["lon"])[0], "Odwiedzone miejsce")
                        kat, ik = "attraction", "📍"
                    nazwy_miejsc.add(nazwa)
                    sciezka.append([e["lat"], e["lon"]])
                    zdarzenia_dnia.append({"type": "place", "time": f"{t0} - {t1}", "startTime": e["startTime"], "endTime": e["endTime"],
                                           "name": nazwa, "city": miasto, "category": kat, "icon": ik, "lat": e["lat"], "lon": e["lon"]})
                else:
                    typ, dyst = e["activityType"], e["distanceMeters"]
                    if typ == "FLYING":
                        suma_lot += dyst
                        etykieta, ik = "Lot samolotem", "✈️"
                    elif "WALK" in typ or "HIKE" in typ:
                        pieszo += dyst
                        etykieta, ik = "Piesza wędrówka", "🥾"
                    elif "VEHICLE" in typ or "CAR" in typ:
                        auto += dyst
                        etykieta, ik = "Przejazd samochodem", "🚗"
                    else:
                        etykieta, ik = "Spacer", "🚶"
                    if e["pathPoints"]:
                        sciezka += [list(p) for p in e["pathPoints"]]
                    elif e["startCoords"] and e["endCoords"]:
                        sciezka += [list(e["startCoords"]), list(e["endCoords"])]
                    zdarzenia_dnia.append({"type": "activity", "time": f"{t0} - {t1}", "startTime": e["startTime"], "endTime": e["endTime"],
                                           "label": etykieta, "distanceStr": f"{dyst / 1000:.1f} km" if dyst >= 1000 else f"{dyst:.0f} m",
                                           "distanceMeters": dyst, "activityType": typ, "icon": ik,
                                           "startCoords": e["startCoords"], "endCoords": e["endCoords"]})
            suma_pieszo += pieszo
            suma_auto += auto
            dni_dane.append({"dayNumber": nr, "date": d, "title": f"Dzień {nr}: {d}",
                             "description": f"Trasa dnia ({round(pieszo / 1000, 1)} km pieszo, {round(auto / 1000, 1)} km autem)",
                             "walkDistanceKm": round(pieszo / 1000, 1), "driveDistanceKm": round(auto / 1000, 1),
                             "events": zdarzenia_dnia, "path": sciezka, "mountainTracks": []})
        wynik.append({"id": f"trip-{d0}-{idx}", "title": tytul, "destination": cel, "badge": odznaka, "icon": ikona,
                      "gradient": gradient, "dates": f"{d0} – {d1}", "startDate": d0, "endDate": d1,
                      "durationDays": (dt1 - dt0).days + 1, "totalKmWalk": round(suma_pieszo / 1000, 1),
                      "totalKmDrive": round(suma_auto / 1000, 1), "totalKmFlight": round(suma_lot / 1000, 0),
                      "placesCount": len(nazwy_miejsc), "highlights": sorted(nazwy_miejsc)[:8], "days": dni_dane})
    wynik.sort(key=lambda t: t["startDate"], reverse=True)
    return wynik


# --- całość -----------------------------------------------------------------------------------------------------------------------
GENEROWANE = {"id", "title", "destination", "badge", "icon", "gradient", "dates", "startDate", "endDate", "durationDays",
              "totalKmWalk", "totalKmDrive", "totalKmFlight", "placesCount", "highlights", "days", "zrodlo"}


def generuj(katalog, plik: str, osm: bool = False, postep=None, przerwij_fn=None, dom=None) -> dict:
    """Plik osi czasu → sample-trips.json w folderze danych Podróży. Dopiski wcześniejszych wypraw (zdjęcia,
    rezerwacje) o tej samej dacie początku są przenoszone do nowych."""
    def p(z, w, k):
        if postep:
            postep(z, w, k)
    p(0, 0, "Wczytuję plik osi czasu…")
    seg = wczytaj(plik)
    p(0, 0, f"Analizuję {len(seg):,} wpisów…".replace(",", " "))
    zd = zdarzenia(seg)
    dom = dom or wykryj_dom(zd)
    if not dom:
        raise ValueError("W pliku nie ma wizyt — nie da się ustalić, gdzie mieszkasz.")
    wyp = wyprawy_z_zdarzen(zd, dom)
    d = podroze.folder_danych(katalog)
    d.mkdir(parents=True, exist_ok=True)
    cache_plik = d / "places_cache.json"
    try:
        cache = plik_json.czytaj(cache_plik) or {}
    except (OSError, ValueError):
        cache = {}
    try:
        trasy = zbuduj(wyp, dom, cache, p, przerwij_fn, osm)
    finally:
        if osm and cache:
            plik_json.zapisz(cache_plik, cache, 1)
    cel = d / "sample-trips.json"
    if cel.is_file():   # dopiski z poprzednich wypraw o tej samej dacie początku
        try:
            wszystkie = [t for t in (plik_json.czytaj(cel) or {}).get("trips", []) if isinstance(t, dict)]
        except (OSError, ValueError):
            wszystkie = []
        stare = {t.get("startDate"): t for t in wszystkie}
        for t in trasy:
            s = stare.get(t["startDate"])
            if s:
                t.update({k: v for k, v in s.items() if k not in GENEROWANE})
                t["title"] = s.get("wlasnyTytul") or t["title"]
        # plik osi czasu obejmuje tylko swój okres: wyprawy spoza niego i te dodane ze zdjęć zostają
        od, do = min(e["date"] for e in zd), max(e["date"] for e in zd)
        trasy += [t for t in wszystkie if t.get("startDate") and not any(_nachodzi(t, n) for n in trasy)
                  and (t.get("zrodlo") == "zdjecia" or t["startDate"] > do or str(t.get("endDate") or t["startDate"]) < od)]
        trasy.sort(key=lambda t: t["startDate"], reverse=True)
        try:
            os.replace(cel, d / "sample-trips.json.poprzedni")
        except OSError:
            pass
    plik_json.zapisz(cel, {"trips": trasy, "totalTrips": len(trasy), "generatedAt": datetime.now().isoformat(),
                           "dom": {"lat": round(dom[0], 3), "lon": round(dom[1], 3)}}, 1)
    podroze._licznik.clear()
    try:   # ślady GPS ze Stravy / Intervals.icu dla nowych wypraw (z pamięci, bez sieci)
        from . import slady
        slady.zloz(katalog)
    except Exception:  # noqa: BLE001
        LOG.exception("Wyprawy: składanie śladów")
    return {"wyprawy": len(trasy), "zdarzen": len(zd), "dom": dom}


# --- brakujące wyprawy: z nowszego pliku osi czasu, zdjęć z lokalizacją i śladów GPS ------------------------------------------------
def _nachodzi(a: dict, b: dict) -> bool:
    """Czy to ta sama wyprawa: wspólne co najmniej dwa dni albo połowa krótszej (sam dzień powrotu i wyjazdu to dwie różne)."""
    try:
        a0, a1, b0, b1 = (date.fromisoformat(str(x)[:10]) for x in (a["startDate"], a.get("endDate") or a["startDate"], b["startDate"], b.get("endDate") or b["startDate"]))
    except (KeyError, ValueError):
        return False
    wsp_dni = (min(a1, b1) - max(a0, b0)).days + 1
    return wsp_dni >= 2 or (wsp_dni == 1 and min((a1 - a0).days, (b1 - b0).days) <= 1)


def znajdz_os_czasu() -> str:
    """Najnowszy eksport osi czasu z typowych folderów (Pobrane, Pulpit) — podpowiedź."""
    pliki = []
    for f in ("Downloads", "Pobrane", "Desktop", "Pulpit", "OneDrive/Desktop", "OneDrive/Pulpit", "Documents", "Dokumenty", "OneDrive/Documents", "OneDrive/Dokumenty",
              "G:/Mój dysk", "G:/My Drive", "Downloads/*", "Pobrane/*"):
        for w in ("[Tt]imeline*.json", "O[sś] czasu*.json", "location-history*.json", "[Tt]imeline*.zip"):
            try:
                folder, maska = (Path.home() / f[:-2], "*/" + w) if f.endswith("/*") else (Path.home() / f, w)   # „G:/…” zostaje sobą
                pliki += [(p.stat().st_mtime, str(p)) for p in folder.glob(maska) if p.stat().st_size > 2000]
            except OSError:
                pass
    return max(pliki)[1] if pliki else ""


def zdarzenia_ze_zdjec(zdjecia, aktywnosci=()) -> list[dict]:
    """Zdjęcia (data, lat, lon) z jednego miejsca (do 1 km, tego samego dnia) → wizyta; marsz ze śladem GPS → przejście."""
    wynik: list[dict] = []
    for data, lat, lon in sorted(z for z in zdjecia if z[0] and len(z[0]) >= 16 and z[1] is not None and z[2] is not None and (z[1] or z[2])):
        data = data[:19].replace(" ", "T")
        o = wynik[-1] if wynik else None
        if o and o["date"] == data[:10] and odl_km((o["lat"], o["lon"]), (lat, lon)) <= 1.0:
            o["endTime"] = data
            o["zdjec"] += 1
        else:
            wynik.append({"type": "place", "startTime": data, "endTime": data, "date": data[:10], "lat": lat, "lon": lon, "home": False,
                          "placeId": "", "zdjec": 1})
    for start, km, typ, slad in aktywnosci:
        if len(slad) > 1:
            t0 = str(start)[:19]
            wynik.append({"type": "activity", "startTime": t0, "endTime": t0, "date": t0[:10], "distanceMeters": km * 1000,
                          "activityType": "CYCLING" if "ride" in typ.lower() else "WALKING", "startCoords": tuple(slad[0][:2]),
                          "endCoords": tuple(slad[-1][:2]), "pathPoints": [tuple(p[:2]) for p in slad[::max(1, len(slad) // 300)]]})
    return sorted(wynik, key=lambda e: e["startTime"])


def dom_ze_zdjec(zd: list[dict]):
    """Okolica, w której zdjęcia powstawały w największej liczbie różnych dni."""
    dni: dict[tuple, set] = {}
    for e in zd:
        if e["type"] == "place":
            dni.setdefault((round(e["lat"] / 0.2), round(e["lon"] / 0.3)), set()).add(e["date"])
    if not dni:
        return None
    k = max(dni, key=lambda x: len(dni[x]))
    w = [e for e in zd if e["type"] == "place" and (round(e["lat"] / 0.2), round(e["lon"] / 0.3)) == k]
    return (sum(e["lat"] for e in w) / len(w), sum(e["lon"] for e in w) / len(w))


_znalezione: dict[str, dict] = {}
DIAGNOZA: list[str] = []   # wyjazdy zauważone przy ostatnim szukaniu, także te już znane


def _dni(t: dict) -> tuple[str, str]:
    return str(t["startDate"])[:10], str(t.get("endDate") or t["startDate"])[:10]


def _wolne(g: list[dict], zajete: list[dict], dom) -> list[list[dict]]:
    """Część wyjazdu poza dniami znanych wypraw. Zdjęcia kilku osób potrafią skleić dwa wyjazdy w jeden:
    bez tego nowy przepadał, bo „nachodził” na stary."""
    z = [_dni(t) for t in zajete]
    reszta = [e for e in g if not any(a <= e["date"] <= b for a, b in z)]
    return [w for w in wyprawy_z_zdarzen(reszta, dom, min_zdarzen=1)
            if (date.fromisoformat(max(e["date"] for e in w)) - date.fromisoformat(min(e["date"] for e in w))).days >= 2]


def szukaj(katalog, zdjecia, plik: str = "") -> tuple[list[dict], list[str], list[dict]]:
    """(nowe wyprawy, uwagi, wyprawy usunięte wcześniej przez użytkownika). Niczego nie zapisuje."""
    d = podroze.folder_danych(katalog)
    stare = plik_json.czytaj(d / "sample-trips.json") or {}
    lista = [t for t in (stare.get("trips") if isinstance(stare, dict) else stare) or [] if isinstance(t, dict) and t.get("startDate")]
    cache = plik_json.czytaj(d / "places_cache.json") or {}
    dm = stare.get("dom") if isinstance(stare, dict) else None
    dom = (dm["lat"], dm["lon"]) if dm else None
    nowe: list[dict] = []
    uwagi: list[str] = []
    diag = DIAGNOZA
    diag.clear()
    w_domu = ""   # ostatni ślad pobytu w okolicy domu: wyprawa sprzed niego na pewno się skończyła

    def rozpatrz(g: list[dict], zrodlo: str, warunek) -> None:
        """Wyjazd → nowa wyprawa, dłuższa wersja znanej albo to, co wystaje poza znane."""
        if not warunek(g):
            return
        n = sum(e.get("zdjec", 0) for e in g)
        t = {**zbuduj([g], dom, cache)[0], "zrodlo": zrodlo, "zdjec": n, "ostatnie": max(e["startTime"] for e in g)[:19]}
        diag.append(f"{t['title']} {t['startDate']}–{t['endDate']}")
        kolizje = [s for s in lista + nowe if _nachodzi(t, s) and not (zrodlo == "os-czasu" and s.get("zrodlo") == "zdjecia")]
        if not kolizje:
            nowe.append(t)
            return
        (a, b), s = _dni(t), kolizje[0]
        c, e = _dni(s)
        # plik osi czasu kończył się w trakcie wyjazdu albo doszły zdjęcia: dłuższa wersja zastępuje krótszą
        dluzsza = len(kolizje) == 1 and a <= c and b >= e and any(s is x for x in lista) and s.get("id")
        if dluzsza and (zrodlo == "os-czasu" and (a, b) != (c, e) and s.get("zrodlo") in (None, "os-czasu")
                        or zrodlo == "zdjecia" == s.get("zrodlo") and n > int(s.get("zdjec") or 0)):
            nowe.append({**t, "uzupelnia": True, "zamiast": str(s["id"])})
            return
        for w in _wolne(g, kolizje, dom):
            if warunek(w):
                x = {**zbuduj([w], dom, cache)[0], "zrodlo": zrodlo, "zdjec": sum(e.get("zdjec", 0) for e in w), "ostatnie": max(e["startTime"] for e in w)[:19]}
                if not any(_nachodzi(x, s) for s in lista + nowe):
                    nowe.append(x)

    plik = str(plik or "").strip().strip('"')
    if plik:
        zd = zdarzenia(wczytaj(plik))
        dom = wykryj_dom(zd) or dom
        if dom:
            for g in wyprawy_z_zdarzen(zd, dom):
                rozpatrz(g, "os-czasu", lambda g: len(g) >= MIN_ZDARZEN or any(x.get("activityType") == "FLYING" for x in g))
            w_domu = max([w_domu] + [e["startTime"][:19] for e in zd if e["type"] == "place" and e["dom_km"] < 50])
        if zd:
            kon = max(e["date"] for e in zd)
            uwagi.append(f"Plik osi czasu kończy się {kon}." + (" Nowszych wyjazdów w nim nie ma: zrób w telefonie nowy eksport."
                         if kon < (date.today() - timedelta(days=7)).isoformat() else ""))
    from . import slady
    akt = [(a["start"], a.get("km") or 0, a.get("typ") or "", slady._wczytaj_slad(katalog, a["zrodlo"], a["id"]))
           for a in slady._indeks(katalog).values() if a.get("slad")]
    zd = zdarzenia_ze_zdjec(zdjecia, akt)
    dom = dom or dom_ze_zdjec(zd)

    def dosc(g: list[dict]) -> bool:   # kilka zdjęć z trasy to nie wyprawa
        n, dni = sum(e.get("zdjec", 0) for e in g), len({e["date"] for e in g})
        return bool(n >= 5 and (dni >= 2 or n >= 20) or dni >= 2 and any(e["type"] == "activity" for e in g))
    if dom:
        for g in wyprawy_z_zdarzen(zd, dom, min_zdarzen=1):
            rozpatrz(g, "zdjecia", dosc)
        w_domu = max([w_domu] + [e["startTime"][:19] for e in zd if e["dom_km"] < 50])
    granica = (date.today() - timedelta(days=2)).isoformat()
    for t in nowe:
        t["zakonczona"] = t["endDate"] <= granica or t.pop("ostatnie") < w_domu
        t.pop("ostatnie", None)
    odrz = plik_json.czytaj(d.parent / "odrzucone.json") or []
    usuniete = [t for t in nowe if any(_nachodzi(t, o) for o in odrz)]
    nowe = [t for t in nowe if not any(t is u for u in usuniete)]   # usunięte przez Ciebie same nie wracają
    for i, t in enumerate(nowe + usuniete):
        t["id"] = f"trip-{t['startDate']}-n{i}-{int(time.time())}"
    ost = max((z[0] for z in zdjecia if z[0]), default="")
    if ost:
        uwagi.append(f"Ostatnie zdjęcie z lokalizacją w bibliotece: {ost[:10]}.")
    return sorted(nowe, key=lambda t: t["startDate"], reverse=True), uwagi, sorted(usuniete, key=lambda t: t["startDate"], reverse=True)


def brakujace(katalog, zdjecia, plik: str = "") -> dict:
    """Wyprawy, których nie ma w Podróżach: wynik czeka na dodaj(). Usunięte wcześniej są na końcu, do przywrócenia."""
    nowe, uwagi, usuniete = szukaj(katalog, zdjecia, plik)
    _znalezione.clear()
    _znalezione.update({t["id"]: t for t in nowe + usuniete})

    def opis(t: dict) -> dict:
        return {"id": t["id"], "tytul": t["title"], "od": t["startDate"], "do": t["endDate"], "dni": t["durationDays"], "ikona": t["icon"],
                "zrodlo": t["zrodlo"], "zdjec": t.get("zdjec", 0), "uzupelnia": bool(t.get("uzupelnia")), "zakonczona": t["zakonczona"]}
    return {"brakujace": [opis(t) for t in nowe], "usuniete": [opis(t) for t in usuniete], "uwagi": uwagi, "plik": str(plik or "")}


def _dopisz(katalog, nowe: list[dict]) -> dict:
    """Istniejące wyprawy zostają bez zmian; zastępowana jest tylko krótsza wersja tej samej (dopiski i własna nazwa przechodzą)."""
    d = podroze.folder_danych(katalog)
    d.mkdir(parents=True, exist_ok=True)
    cel = d / "sample-trips.json"
    nowe = [{k: v for k, v in t.items() if k not in ("uzupelnia", "zakonczona")} for t in nowe]
    with podroze._blokada:
        if podroze._import["trwa"]:
            return {"blad": "Poczekaj, aż skończy się import."}
        stare = plik_json.czytaj(cel) or {}
        dane = stare if isinstance(stare, dict) else {"trips": stare}
        lista = []
        for t in dane.get("trips") or []:
            n = next((n for n in nowe if n.get("zamiast") and n["zamiast"] == str(t.get("id")) or t.get("zrodlo") == "zdjecia" and _nachodzi(t, n)), None)
            if n:
                n.update({k: v for k, v in t.items() if k not in GENEROWANE and k != "zdjec"})
                n["title"] = t.get("wlasnyTytul") or n["title"]
            else:
                lista.append(t)
        for n in nowe:
            n.pop("zamiast", None)
        lista = sorted(lista + nowe, key=lambda t: str(t.get("startDate")), reverse=True)
        if cel.is_file():
            shutil.copyfile(cel, d / "sample-trips.json.poprzedni")
        plik_json.zapisz(cel, {**dane, "trips": lista, "totalTrips": len(lista)}, 1)
        odrz = plik_json.czytaj(d.parent / "odrzucone.json") or []
        zostaje = [o for o in odrz if not any(_nachodzi(n, o) for n in nowe)]
        if len(zostaje) != len(odrz):   # świadomie przywrócone
            plik_json.zapisz(d.parent / "odrzucone.json", zostaje)
    podroze._licznik.clear()
    from . import slady
    slady.zloz(katalog)
    return {"dodano": len(nowe)}


def dodaj(katalog, idy) -> dict:
    """Dopisuje wyprawy wybrane z ostatniego brakujace()."""
    nowe = [dict(_znalezione[i]) for i in idy or [] if i in _znalezione]
    if not nowe:
        return {"blad": "Najpierw wyszukaj brakujące wyprawy."}
    w = _dopisz(katalog, nowe)
    if "blad" not in w:
        _znalezione.clear()
    return w


NAZWY_KRAJOW = {"czech": "CZ", "prag": "CZ", "francj": "FR", "paryż": "FR", "niemc": "DE", "berlin": "DE", "holandi": "NL", "amsterdam": "NL",
                "belgi": "BE", "szwajcar": "CH", "grecj": "GR", "turcj": "TR", "chorwacj": "HR", "włoch": "IT", "rzym": "IT", "słowacj": "SK",
                "austri": "AT", "węgr": "HU", "hiszpan": "ES", "portugal": "PT", "marok": "MA", "bułgar": "BG"}


_granice: list = []


def kraj_punktu(lat: float, lon: float) -> str:
    """Kod państwa z granic (jak na mapie Podróży). Najbliższe miasto myli się przy granicy: Kotlina Kłodzka wychodziła „czeska”."""
    if not _granice:
        for f in json.loads((podroze.UI_PODROZE / "kraje.json").read_text(encoding="utf-8"))["features"]:
            g = f["geometry"]
            for w in [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]:
                xs, ys = [p[0] for p in w[0]], [p[1] for p in w[0]]
                _granice.append((f["properties"]["a2"], min(xs), min(ys), max(xs), max(ys), w))

    def w_srodku(o) -> bool:
        w, j = False, len(o) - 1
        for i, (x, y) in enumerate(o):
            u, v = o[j]
            if (y > lat) != (v > lat) and lon < (u - x) * (lat - y) / (v - y) + x:
                w = not w
            j = i
        return w
    for k, a, b, c, d, w in _granice:
        if a <= lon <= c and b <= lat <= d and w_srodku(w[0]) and not any(w_srodku(o) for o in w[1:]):
            return k
    return miejsca.najblizsze(lat, lon)[0]


_nazwy_miast: dict = {}


def nazwa_z_miejsc(t: dict) -> str:
    """Właściwa nazwa wyprawy, jeśli obecna jest wymyślona przez dawny generator; "" = zostaje. Dawny generator nazywał po
    prostokącie na mapie („Czechy i Praga” dla Wałbrzycha) albo samym państwem („Francja”). Nazwa bierze się z miejscowości,
    w której wyjazd trwał najdłużej, a gdy druga jest niemal równa, z obu. Własnych nazw i wycieczek z biura nie ruszamy."""
    tytul = str(t.get("title") or "")
    goly = re.sub(r"\s*\([^()]*\d{4}\)\s*$", "", tytul).strip().lower()
    kody = {k for s, k in NAZWY_KRAJOW.items() if re.search(r"\b" + s, goly)}
    if not kody or t.get("wlasnyTytul") or t.get("itakaDetails") or "itaka" in goly or "mader" in goly:
        return ""
    kraje, miasta = Counter(), Counter()
    for x in t.get("days") or []:
        for e in (x or {}).get("events") or []:
            try:
                lat, lon = float(e.get("lat")), float(e.get("lon"))
            except (TypeError, ValueError, AttributeError):
                continue
            if e.get("type") != "place" or e.get("category") in ("home", "airport") or str(e.get("name") or "") == "Dom" or not (lat or lon):
                continue
            klucz = (round(lat, 3), round(lon, 3))
            if klucz not in _nazwy_miast:
                _nazwy_miast[klucz] = (kraj_punktu(lat, lon), nazwy_swiata.nazwa(lat, lon)[1])
            kraj, etyk = _nazwy_miast[klucz]
            h = min(14.0, max(0.2, _godz(str(e.get("startTime") or e.get("start") or ""), str(e.get("endTime") or e.get("end") or ""))))
            kraje[kraj] += h
            nazwa = str(e.get("name") or "")
            m = str(e.get("city") or "").strip() or (nazwa.rsplit(",", 1)[-1].strip() if "," in nazwa and not re.search(r"\d", nazwa.rsplit(",", 1)[-1]) else "") or etyk
            naw = re.search(r"\(([^()\d]{3,40})\)\s*$", nazwa)
            miasta[naw.group(1).strip() if naw else m] += h
    miasta.pop("", None)
    if not miasta:
        return ""
    if sum(kraje[k] for k in kody) >= 0.12 * sum(kraje.values()):
        stare = "prag" in goly and not any("prag" in m.lower() for m in miasta) or not re.search(r"\bi\b|,", goly) and len(goly.split()) == 1
        if not stare:
            return ""   # państwo się zgadza, a nazwa mówi coś więcej niż samo państwo
    top = miasta.most_common(2)
    top = [(re.sub(r"^gmina\s+", "", m, flags=re.I), n) for m, n in top]
    cel = top[0][0] + (f" i {top[1][0]}" if len(top) > 1 and top[1][1] >= 0.6 * top[0][1] else "")
    d0 = str(t.get("startDate") or "")[:10]
    try:
        return f"{cel} ({MIESIACE[int(d0[5:7]) - 1].capitalize()} {d0[:4]})"
    except (ValueError, IndexError):
        return cel


def nazwij_miejsca(t: dict) -> int:
    """Miejsca zapisane samym państwem („Portugalia”) albo bez nazwy dostają nazwę miejscowości, punktu lub szlaku."""
    ogolne = set(_nazwy_krajow().values()) | {"Odwiedzone miejsce", "Miejsce bez nazwy", "Nieznane miejsce", ""}
    n = 0
    for x in t.get("days") or []:
        for e in (x or {}).get("events") or []:
            if not isinstance(e, dict) or e.get("type") != "place" or e.get("category") == "home" or str(e.get("name") or "").strip() not in ogolne:
                continue
            try:
                nazwa, miasto = nazwy_swiata.nazwa(e["lat"], e["lon"])
            except (KeyError, TypeError, ValueError):
                continue
            if nazwa:
                e["name"], e["city"] = nazwa, e.get("city") or miasto
                n += 1
    if n:
        l = Counter(e["name"] for x in t["days"] for e in x.get("events") or [] if e.get("type") == "place" and e.get("category") not in ("home", "airport") and e.get("name") and e["name"] != "Dom")
        t["highlights"] = [m for m, _ in l.most_common(8)]
        t["placesCount"] = max(int(t.get("placesCount") or 0), len(l))
    return n


def rozdziel_domem(katalog, zdjecia=(), plik: str = "") -> list[str]:
    """Zapisane wyprawy, które łączą dwa wyjazdy z powrotem do domu pomiędzy, stają się dwiema. Nazwanych przez Ciebie, dodanych ręcznie
    i wycieczek z biura nie ruszamy. Zwraca opisy rozdzielonych."""
    d = podroze.folder_danych(katalog)
    opis: list[str] = []
    dane = plik_json.czytaj(d / "sample-trips.json") or {}
    if not dane:
        return []
    try:
        os_czasu = zdarzenia(wczytaj(plik)) if plik else []
    except (ValueError, OSError, zipfile.BadZipFile, KeyError, TypeError, AttributeError):
        os_czasu = []
    dm = dane.get("dom") if isinstance(dane, dict) else None      # dane z dawnego importu nie mają zapisanego domu
    ze_zdjec = [] if isinstance(dm, dict) else zdarzenia_ze_zdjec(zdjecia)
    dom, skad = ((dm["lat"], dm["lon"]), "z danych wypraw") if isinstance(dm, dict) else (x, "z osi czasu") if os_czasu and (x := wykryj_dom(os_czasu)) else (dom_ze_zdjec(ze_zdjec), "ze zdjęć")
    if not dom:
        LOG.info("Podział wypraw: nie wiadomo, gdzie jest dom")
        return []
    # wizyty w domu z osi czasu i zdjęcia zrobione w domu: przejazd bywa zapisany tak, że nie kończy się pod samym domem
    pobyty = [(str(z[0]), str(z[0])) for z in zdjecia if z[1] is not None and z[2] is not None and odl_km(dom, (z[1], z[2])) <= OKOLICA_DOMU_KM]
    pobyty += [(e["startTime"], e.get("endTime") or e["startTime"]) for e in os_czasu if e["type"] == "place" and odl_km(dom, (e["lat"], e["lon"])) <= OKOLICA_DOMU_KM]
    bez_dowodu: list[str] = []
    with podroze._blokada:
        dane = plik_json.czytaj(d / "sample-trips.json") or {}
        if podroze._import["trwa"]:
            return []
        dane = dane if isinstance(dane, dict) else {"trips": dane}
        wynik = []
        for t in dane.get("trips") or []:
            try:
                cz = [] if not isinstance(t, dict) or t.get("wlasnyTytul") or t.get("itakaDetails") or t.get("zrodlo") == "recznie" else _czesci_wyprawy(t, dom, pobyty, bez_dowodu)
            except Exception:  # noqa: BLE001 — jedna dziwna wyprawa zostaje, jaka jest
                LOG.exception("Wyprawy: podział")
                cz = []
            wynik += cz or [t]
            if cz:
                opis.append(f"{t.get('title')} → {', '.join(c['title'] for c in cz)}")
        if opis:
            shutil.copyfile(d / "sample-trips.json", d / "sample-trips.json.poprzedni")
            wynik.sort(key=lambda t: str(t.get("startDate") if isinstance(t, dict) else ""), reverse=True)
            plik_json.zapisz(d / "sample-trips.json", {**dane, "trips": wynik, "totalTrips": len(wynik)}, 1)
            LOG.info("Wyprawy rozdzielone (powrót do domu w środku): %s", "; ".join(opis))
    LOG.info("Podział wypraw: %s sprawdzonych, dom %s, pobytów w domu %s, rozdzielonych %s, długa przerwa bez śladu powrotu: %s", len(wynik), skad, len(pobyty), len(opis), "; ".join(bez_dowodu[:8]) or "brak")
    if opis:
        podroze._licznik.clear()
        from . import slady
        slady.zloz(katalog)
    return opis


def _zdarzenia_wyprawy(t: dict) -> list[dict]:
    """Zdarzenia zapisanej wyprawy w jednym formacie: starszy import nazywał pola inaczej (start, startLat, sama ścieżka dnia)."""
    wynik = []

    def para(la, lo):
        try:
            return (float(la), float(lo)) if la is not None and lo is not None and (float(la) or float(lo)) else None
        except (TypeError, ValueError):
            return None
    for x in t.get("days") or []:
        lista = sorted((e for e in x.get("events") or [] if isinstance(e, dict) and (e.get("startTime") or e.get("start"))), key=lambda e: str(e.get("startTime") or e.get("start")))
        sciezka = [p for p in (para(*(q if isinstance(q, (list, tuple)) else (q.get("lat"), q.get("lon")))[:2]) for q in x.get("path") or [] if q) if p]
        for i, e in enumerate(lista):
            n = {**e, "startTime": str(e.get("startTime") or e.get("start")), "endTime": str(e.get("endTime") or e.get("end") or e.get("startTime") or e.get("start")), "_o": e}
            if n.get("type") != "place":
                a, b = _koniec_zd(e, True) or para(e.get("startLat"), e.get("startLon")), _koniec_zd(e) or para(e.get("endLat"), e.get("endLon"))
                n.update(type="activity", startCoords=a or (sciezka[0] if sciezka and i == 0 else None), endCoords=b or (sciezka[-1] if sciezka and i == len(lista) - 1 else None))
            wynik.append(n)
    return sorted(wynik, key=lambda e: e["startTime"])


def _czesci_wyprawy(t: dict, dom, pobyty=(), bez_dowodu: list | None = None) -> list[dict]:
    zd = _zdarzenia_wyprawy(t)
    a, b = _dni(t)
    w_czasie = [(_czas(p), _czas(k)) for p, k in pobyty if a <= p[:10] <= b or a <= k[:10] <= b]
    grupy = podziel_domem(zd, dom, [(p, k) for p, k in w_czasie if p and k])
    if bez_dowodu is not None and len(grupy) < 2:      # do raportu: skok o ponad 80 km w przerwie, z której nic nie wiadomo
        for x, y in zip(zd, zd[1:]):
            p, q = _koniec_zd(x), _koniec_zd(y, True)
            if p and q and odl_km(p, q) > 80 and _godz(x["endTime"][:19], y["startTime"][:19]) >= NOC_W_DOMU_H:
                bez_dowodu.append(f"{t.get('title')} {x['endTime'][:16]} ({odl_km(dom, p):.0f} km od domu) → {y['startTime'][:16]} ({odl_km(dom, q):.0f} km)")
                break
    # każda część musi naprawdę być wyjazdem, a nie dniem spędzonym pod domem
    if len(grupy) < 2 or not all(any((p := _koniec_zd(e)) and odl_km(dom, p) > 50 for e in g if e["type"] == "place") for g in grupy):
        return []
    gdzie = {id(e["_o"]): n for n, g in enumerate(grupy) for e in g}
    poczatki = [str(g[0]["startTime"])[:19] for g in grupy]

    def czesc(data) -> int:      # zdjęcie, rezerwacja: ostatnia część, która już się zaczęła
        return max((n for n, p in enumerate(poczatki) if p[:len(str(data)[:19])] <= str(data)[:19]), default=0) if data else 0
    wynik = []
    for n, g in enumerate(grupy):
        dni = []
        for x in t["days"]:
            ev = [e for e in x.get("events") or [] if gdzie.get(id(e), 0) == n]
            if not ev and (x.get("events") or czesc(f"{x.get('date')}T23:59:59") != n):      # dzień bez zdarzeń zostaje przy swojej części
                continue
            caly = len(ev) == len(x.get("events") or [])
            k = {**x, "events": ev, "dayNumber": len(dni) + 1, "title": f"Dzień {len(dni) + 1}: {x.get('date')}"}
            if not caly:       # powrót i następny wyjazd tego samego dnia
                k["path"] = [list(p) for e in g if any(e["_o"] is x for x in ev) for p in ([_koniec_zd(e)] if e["type"] == "place" else [_koniec_zd(e, True), _koniec_zd(e)]) if p]
                m = [float(e.get("distanceMeters") or 0) / 1000 * bool(re.search(w, str(e.get("activityType") or ""))) for w in ("WALK|HIKE", "VEHICLE|CAR") for e in ev]
                k["walkDistanceKm"], k["driveDistanceKm"] = round(sum(m[:len(ev)]), 1), round(sum(m[len(ev):]), 1)
            dni.append(k)
        a, b = dni[0]["date"], dni[-1]["date"]
        nazwy = sorted({str(e.get("name") or e.get("placeName") or "") for e in g if e["type"] == "place"} - {"", "Dom"})
        c = {**t, "id": t["id"] if n == 0 else f"{t['id']}-{n + 1}", "days": dni, "startDate": a, "endDate": b, "dates": f"{a} – {b}",
             "durationDays": (date.fromisoformat(b) - date.fromisoformat(a)).days + 1, "placesCount": len(nazwy), "highlights": nazwy[:8],
             "totalKmWalk": round(sum(float(x.get("walkDistanceKm") or 0) for x in dni), 1), "totalKmDrive": round(sum(float(x.get("driveDistanceKm") or 0) for x in dni), 1),
             "totalKmFlight": round(sum(float(e.get("distanceMeters") or 0) for e in g if e.get("activityType") == "FLYING") / 1000)}
        c.pop("stats", None)
        for pole, daty in (("photos", ("timestamp",)), ("bookings", ("pickupDate", "checkInDate", "departureDate", "visitDate", "date"))):
            if t.get(pole):
                c[pole] = [p for p in t[pole] if czesc(next((p[k] for k in daty if isinstance(p, dict) and p.get(k)), "")) == n]
        cel = _glowna_miejscowosc(c)
        if cel and (n or cel.lower() not in str(t.get("title") or "").lower()) and not (n == 0 and _pasuje(t.get("title"), nazwy, g)):
            c.update(title=f"{cel} ({MIESIACE[int(a[5:7]) - 1].capitalize()} {a[:4]})", destination=cel, badge=f"{cel} • wyjazd")
        wynik.append(c)
    return wynik


def _pasuje(tytul, nazwy: list[str], g: list[dict]) -> bool:
    """Czy dotychczasowa nazwa („Tatry i Zakopane”) opisuje pierwszą część: któreś jej słowo jest w nazwach albo miejscowościach."""
    slowa = [s for s in re.findall(r"\w{4,}", re.sub(r"\([^()]*\)", "", str(tytul or "").lower())) if s not in MIESIACE]
    tekst = " ".join([*nazwy, *(str(e.get("city") or "") for e in g)]).lower()
    return any(s[:max(4, len(s) - 2)] in tekst for s in slowa)


def _glowna_miejscowosc(t: dict) -> str:
    """Miejscowość, w której wyjazd trwał najdłużej."""
    licz: Counter = Counter()
    for x in t["days"]:
        for e in x["events"]:
            p = _koniec_zd(e) if e["type"] == "place" else None
            if p and e.get("category") not in ("home", "airport") and e.get("name") != "Dom":
                naw = re.search(r"\(([^()\d]{3,40})\)\s*$", str(e.get("name") or ""))
                m = str(e.get("city") or "").strip() or (naw.group(1).strip() if naw else "") or nazwy_swiata.nazwa(*p)[1]
                licz[re.sub(r"^gmina\s+", "", m, flags=re.I)] += min(14.0, max(0.2, _godz(str(e.get("startTime") or e.get("start") or ""), str(e.get("endTime") or e.get("end") or ""))))
    licz.pop("", None)
    return licz.most_common(1)[0][0] if licz else ""


def popraw_tytuly(katalog) -> int:
    """Zapisuje poprawione nazwy, a wyprawom bez identyfikatora nadaje stały (bez niego nie działały ślady i usuwanie)."""
    d = podroze.folder_danych(katalog)
    with podroze._blokada:
        dane = plik_json.czytaj(d / "sample-trips.json") or {}
        n = zmiana = 0
        for i, t in enumerate((dane.get("trips") if isinstance(dane, dict) else dane) or []):
            if not isinstance(t, dict):
                continue
            if t.get("id") in (None, ""):
                t["id"], zmiana = f"trip-{str(t.get('startDate') or '')[:10]}-s{i}", 1
            try:
                zmiana += nazwij_miejsca(t)
                nowa = nazwa_z_miejsc(t)
                if not t.get("wlasnyTytul") and re.match(r"gmina\s", t.get("title") or "", re.I):      # „gmina Opoczno” → „Opoczno”
                    nowa = re.sub(r"^gmina\s+", "", nowa or t["title"], flags=re.I)
            except Exception:  # noqa: BLE001 — jedna dziwna wyprawa nie może zatrzymać pozostałych
                LOG.exception("Wyprawy: nazwa")
                continue
            if nowa and nowa != t.get("title"):
                cel = re.sub(r"\s*\([^()]*\)$", "", nowa)
                t["staryTytul"], t["title"], t["destination"], t["badge"] = t["title"], nowa, cel, f"{cel} • wyjazd"
                n += 1
        if n or zmiana:
            shutil.copyfile(d / "sample-trips.json", d / "sample-trips.json.poprzedni")
            plik_json.zapisz(d / "sample-trips.json", dane, 1)
            LOG.info("Wyprawy: poprawiono nazwy: %s, miejsca bez nazwy: %s", n, zmiana)
    if n or zmiana:
        from . import slady
        slady.zloz(katalog)
    return n


def recznie(katalog, zdjecia, od: str, do: str, tytul: str) -> dict:
    """Wyprawa z podanych dat: miejsca i trasa ze zdjęć oraz śladów z tych dni, a gdy ich nie ma, same dni."""
    try:
        a, b = date.fromisoformat(od[:10]), date.fromisoformat((do or od)[:10])
    except ValueError:
        return {"blad": "Podaj datę początku i końca."}
    if b < a or (b - a).days > 120:
        return {"blad": "Koniec musi być po początku, a wyprawa może mieć najwyżej 120 dni."}
    d = podroze.folder_danych(katalog)
    stare = plik_json.czytaj(d / "sample-trips.json") or {}
    from . import slady
    akt = [(x["start"], x.get("km") or 0, x.get("typ") or "", slady._wczytaj_slad(katalog, x["zrodlo"], x["id"]))
           for x in slady._indeks(katalog).values() if x.get("slad") and a.isoformat() <= x["start"][:10] <= b.isoformat()]
    zd = zdarzenia_ze_zdjec([z for z in zdjecia if a.isoformat() <= str(z[0])[:10] <= b.isoformat()], akt)
    dm = stare.get("dom") if isinstance(stare, dict) else None
    dom = (dm["lat"], dm["lon"]) if dm else None
    grupy = wyprawy_z_zdarzen(zd, dom, min_zdarzen=1) if dom else []
    g = [e for w in grupy for e in w] or zd
    for e in g:
        e.setdefault("dom_km", 999.0)
    pusta = {"title": "", "destination": "", "badge": "wyjazd", "icon": "🗺️", "gradient": GRADIENTY[0], "totalKmWalk": 0, "totalKmDrive": 0, "totalKmFlight": 0, "placesCount": 0, "highlights": [], "days": []}
    t = zbuduj([g], dom, plik_json.czytaj(d / "places_cache.json") or {})[0] if g else pusta
    dni = {x["date"]: x for x in t["days"]}
    t["days"] = []
    for i in range((b - a).days + 1):
        dz = (a + timedelta(days=i)).isoformat()
        t["days"].append({**(dni.get(dz) or {"date": dz, "description": "", "walkDistanceKm": 0, "driveDistanceKm": 0, "events": [], "path": [], "mountainTracks": []}),
                          "dayNumber": i + 1, "title": f"Dzień {i + 1}: {dz}"})
    nazwa = tytul.strip()[:120] or (t["destination"] or "Wyprawa") + f" ({MIESIACE[a.month - 1].capitalize()} {a.year})"
    t.update(id=f"trip-{a.isoformat()}-r{int(time.time())}", title=nazwa, startDate=a.isoformat(), endDate=b.isoformat(), dates=f"{a.isoformat()} – {b.isoformat()}",
             durationDays=(b - a).days + 1, zrodlo="recznie", zdjec=0)
    if tytul.strip():
        t["wlasnyTytul"] = nazwa
    w = _dopisz(katalog, [t])
    return w if "blad" in w else {**w, "tytul": nazwa}


def najnowsza_os(katalog) -> str:
    """Najświeższy plik osi czasu: przysłany z telefonu, wskazany w programie albo leżący w Pobranych czy na Pulpicie."""
    pliki = [str(podroze.folder_danych(katalog).parent / "Timeline-z-telefonu.json"), znajdz_os_czasu()]
    return max((p for p in pliki if p and os.path.isfile(p)), key=os.path.getmtime, default="")


def dodaj_samo(katalog, zdjecia, plik: str = "") -> int:
    """Zakończone wyjazdy trafiają do Podróży same: gdy widać już powrót do domu albo minęły dwa dni."""
    try:
        nowe = szukaj(katalog, zdjecia, plik)[0]
    except (ValueError, OSError, zipfile.BadZipFile, KeyError, TypeError, AttributeError):   # uszkodzony plik osi czasu nie blokuje zdjęć
        if not plik:
            raise
        LOG.warning("Wyprawy: nie da się odczytać pliku osi czasu")
        nowe = szukaj(katalog, zdjecia)[0]
    # w bibliotece bywają zdjęcia domowników: starsze wyjazdy z samych zdjęć czekają na Twoje „tak” w oknie brakujących wypraw
    swieze = (date.today() - timedelta(days=120)).isoformat()
    nowe = [t for t in nowe if t["zakonczona"] and (t["zrodlo"] == "os-czasu" or t["endDate"] >= swieze)]
    return _dopisz(katalog, nowe).get("dodano", 0) if nowe else 0


def przyjmij_os_czasu(katalog, zdjecia, strumien, dlugosc: int) -> dict:
    """📱 Timeline.json wysłany z telefonu: plik zostaje w danych Podróży, a nowe, zakończone wyprawy dopisują się same."""
    if not 0 < dlugosc <= 1 << 30:
        return {"blad": "Plik osi czasu jest pusty albo za duży."}
    d = podroze.folder_danych(katalog).parent
    d.mkdir(parents=True, exist_ok=True)
    cel, tmp = d / "Timeline-z-telefonu.json", d / f"Timeline-{time.time_ns()}.part"
    try:
        with open(tmp, "wb") as f:
            while dlugosc > 0:
                k = strumien.read(min(1 << 20, dlugosc))
                if not k:
                    raise ConnectionError("przerwane wysyłanie")
                f.write(k)
                dlugosc -= len(k)
        try:
            w = brakujace(katalog, zdjecia, str(tmp))
        except (ValueError, KeyError, TypeError, AttributeError):
            return {"blad": "To nie jest plik osi czasu Google (Timeline.json)."}
        if not any("osi czasu" in u for u in w["uwagi"]):
            return {"blad": "W tym pliku nie ma osi czasu Google."}
        os.replace(tmp, cel)
    finally:
        if tmp.exists():
            tmp.unlink()
    dzis = date.today().isoformat()
    n = [x for x in w["brakujace"] if x["zakonczona"] or x["do"] < dzis]
    dodano = dodaj(katalog, [x["id"] for x in n]).get("dodano", 0) if n else 0
    uwagi = w["uwagi"][:1] + ([f"Wcześniej usunięte przez Ciebie: {', '.join(x['tytul'] for x in w['usuniete'][:3])}. Przywrócisz je w „Dodaj brakujące wyprawy”."] if w["usuniete"] else [])
    return {"dodano": dodano, "tytuly": [f"{x['tytul']} ({x['od']})" for x in n][:10], "uwagi": uwagi, "plik": str(cel)}


def usun(katalog, id_: str) -> dict:
    """Usuwa wyprawę z Podróży (zdjęcia i ślady zostają) i zapamiętuje, żeby automat jej nie przywracał."""
    d = podroze.folder_danych(katalog)
    with podroze._blokada:
        dane = plik_json.czytaj(d / "sample-trips.json") or {}
        lista = dane.get("trips") if isinstance(dane, dict) else dane
        t = next((x for x in lista or [] if str(x.get("id")) == id_), None)
        if not t:
            return {"blad": "Nie ma takiej wyprawy."}
        shutil.copyfile(d / "sample-trips.json", d / "sample-trips.json.poprzedni")
        reszta = [x for x in lista if x is not t]
        plik_json.zapisz(d / "sample-trips.json", {**(dane if isinstance(dane, dict) else {}), "trips": reszta, "totalTrips": len(reszta)}, 1)
        o = plik_json.czytaj(d.parent / "odrzucone.json") or []
        plik_json.zapisz(d.parent / "odrzucone.json", [*o, {"startDate": t["startDate"], "endDate": t.get("endDate") or t["startDate"], "title": t.get("title", "")}][-300:])
    podroze._licznik.clear()
    return {"usunieto": t.get("title", "")}


def nazwij(katalog, id_: str, tytul: str) -> dict:
    """Twoja nazwa wyprawy: zostaje także po ponownym wygenerowaniu z osi czasu (pole wlasnyTytul)."""
    tytul, plik = tytul.strip()[:120], podroze.folder_danych(katalog) / "sample-trips.json"
    with podroze._blokada:
        d = plik_json.czytaj(plik) or {}
        t = next((x for x in (d.get("trips") if isinstance(d, dict) else d) or [] if str(x.get("id")) == id_), None)
        if not t or not tytul:
            return {"blad": "Nie udało się zapisać nazwy."}
        t["title"] = t["wlasnyTytul"] = tytul
        plik_json.zapisz(plik, d, 1)
    return {"ok": True}


def zapisz_koszty(katalog, d: dict) -> dict:
    """Koszty jednej wyprawy: {data: początek, osoby: [..], lista: [{co, kwota, kto, dla: [..]}]}. Klucz = data początku, bo numer wyprawy się zmienia."""
    try:
        data = date.fromisoformat(str(d.get("data"))[:10]).isoformat()
        osoby = list(dict.fromkeys(str(o).strip()[:40] for o in (d.get("osoby") or [])[:20] if str(o).strip()))
        lista = [{"co": str(x.get("co") or "")[:80], "kwota": round(float(x["kwota"]), 2), "kto": str(x.get("kto") or ""), "dla": [o for o in x.get("dla") or [] if o in osoby]}
                 for x in (d.get("lista") or [])[:500] if x.get("kto") in osoby and 0 < float(x.get("kwota") or 0) < 1e7]
    except (ValueError, TypeError, AttributeError):
        return {"blad": "Nieprawidłowe koszty."}
    p = podroze.folder_danych(katalog) / "koszty.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    with podroze._blokada:
        w = plik_json.czytaj(p) or {}
        w[data] = {"osoby": osoby, "lista": lista}
        plik_json.zapisz(p, w)
    return {"ok": True}


def generuj_w_tle(katalog, plik: str, osm: bool = False) -> dict:
    """Uruchamia generator w wątku; postęp w podroze._import (ten sam pasek co przy imporcie)."""
    plik = str(plik or "").strip().strip('"')
    if not plik:
        return {"blad": "Wskaż plik osi czasu (Timeline.json z telefonu)."}
    if not Path(plik).is_file():
        return {"blad": "Nie ma takiego pliku: " + plik}
    with podroze._blokada:
        if podroze._import["trwa"]:
            return {"blad": "Poczekaj, aż skończy się import."}
        podroze._import.update(trwa=True, zrobione=0, wszystkie=0, komunikat="Zaczynam…", blad="")
    _stan_przerwij.clear()

    def postep(z, w, k):
        with podroze._blokada:
            podroze._import.update(zrobione=z, wszystkie=w, komunikat=k)

    def praca():
        try:
            w = generuj(katalog, plik, osm, postep, _stan_przerwij.is_set)
            with podroze._blokada:
                podroze._import.update(trwa=False, koniec=time.time(),
                                       komunikat=f"Gotowe — {w['wyprawy']} wypraw z {w['zdarzen']:,} wpisów osi czasu.".replace(",", " "))
        except Przerwano:
            with podroze._blokada:
                podroze._import.update(trwa=False, komunikat="Przerwano — nazwy z OpenStreetMap zapamiętane, kolejne uruchomienie dokończy.")
        except (ValueError, OSError, json.JSONDecodeError, zipfile.BadZipFile) as e:
            LOG.exception("Wyprawy: błąd")
            with podroze._blokada:
                podroze._import.update(trwa=False, blad=f"Nie udało się: {e}", komunikat="")
    threading.Thread(target=praca, daemon=True, name="wyprawy").start()
    return {"ok": True}
