"""🧳 Wycieczki na Maderę i Majorkę: plan na kilka dni z lotniskiem, hotelem i własnymi miejscami — wspólny z telefonem.

Wycieczka: {nazwa, od, do, miejsca: [{id, typ: lotnisko|hotel|inne, nazwa, lat, lon}], dni: [{data, skad, dokad, wyjazd, przystanki, plan}]}.
`przystanki` to wybór użytkownika, a `plan` (godziny, dojazdy, koszty, ostrzeżenia) liczy zawsze program: tu i w aplikacji
(Plan.kt, klasa Planer) według tych samych wzorów — zmieniaj oba naraz. Prognoza: Open-Meteo, trafiają tam tylko współrzędne
początków szlaków. Szukanie miejsca po nazwie: OpenStreetMap (Nominatim), po linku z Map Google: sam link.
"""
from __future__ import annotations

import json
import logging
import math
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, timedelta

from . import madera

LOG = logging.getLogger("katalogator.wycieczki")
LOTNISKA = {"madera": {"id": "lotnisko", "typ": "lotnisko", "nazwa": "Lotnisko Madera (FNC)", "lat": 32.6935, "lon": -16.7755},
            "majorka": {"id": "lotnisko", "typ": "lotnisko", "nazwa": "Lotnisko Palma (PMI)", "lat": 39.54799, "lon": 2.73117}}
STREFY = {"madera": "Atlantic/Madeira", "majorka": "Europe/Madrid"}
CZAS_MIEJSCA = {"historia": 60, "przyroda": 45, "ciekawostki": 40, "widoki": 25, "miasteczka": 60, "miradouro": 25, "kawiarnie": 40,
                "restauracje": 70, "plaze": 90, "wodospady": 30, "atrakcje": 60}
PRZERWA = 15                     # parkowanie, buty, zdjęcia
HITY = {"madera": {"PR 8", "PR 6", "PR 9", "PR 11", "PR 13", "PR 1"}, "majorka": {"S 1", "S 2", "S 6", "S 9", "S 15", "T 1", "T 4", "T 7"}}
TYPY = ("lotnisko", "hotel", "inne")
MAKS_DNI = 31


def _zaokr(x: float) -> int:
    return math.floor(x + 0.5)


def godzina(m: int) -> str:
    return f"{m // 60 % 24}:{m % 60:02d}"


def _odl(a, b) -> float:
    from .wyspa import odleglosc
    return odleglosc(a, b)


def jazda(a, b) -> tuple[int, int]:
    """Szacunek jazdy autem (min, km): drogi są kręte, więc dłuższe od linii prostej, a średnia prędkość niewielka."""
    prosta = _odl(a, b) / 1000
    if prosta < .25:
        return 0, 0
    km = prosta * 1.5
    return max(1, _zaokr((km / 42 * 60 + 4) / 5)) * 5, max(1, _zaokr(km))


def start(s: dict):
    if s.get("parkingi"):
        return s["parkingi"][0]["lat"], s["parkingi"][0]["lon"]
    return s["punkty"][0][0] if s.get("punkty") and s["punkty"][0] else None


def w_jedna_strone(s: dict) -> bool:
    p = s.get("punkty") or []
    return bool(p and p[0]) and not s.get("tamIzPowrotem") and not s.get("petla") and _odl(p[0][0], p[-1][-1]) > 500


def koszt_dnia(wyspa: str, szlaki: list[dict]) -> float:
    """Taksy IFCN (jak Cennik w aplikacji): PR 1 obejmuje PR 1.1–1.3, dwa inne szlaki i więcej to taksa dzienna."""
    if wyspa != "madera":
        return 0.0
    p = {s["ref"] for s in szlaki if s.get("platny")}
    pr1 = "PR 1" in p
    reszta = [r for r in p if not (pr1 and r in ("PR 1", "PR 1.1", "PR 1.2", "PR 1.3"))]
    return (10.5 if pr1 else 0.0) + min(len(reszta) * 4.5, 9.0)


# --- prognoza (jak Pogoda.kt) ---------------------------------------------------------------------------------------------
_prognozy: dict[tuple, tuple[float, dict]] = {}


def ryzyko(p: dict) -> int:
    k, mm, por = p["kod"], p["mm"], p["porywy"]
    return min(10, (5 if k >= 95 else 0) + (6 if mm >= 15 else 4 if mm >= 6 else 2 if mm >= 2 else 1 if p["proc"] >= 60 else 0)
               + (5 if por >= 80 else 3 if por >= 60 else 1 if por >= 45 else 0) + (1 if 45 <= k <= 48 else 0))


def opis_pogody(p: dict) -> str:
    k = p["kod"]
    niebo = "słonecznie" if k == 0 else "przejaśnienia" if k in (1, 2) else "pochmurno" if k == 3 else "zmiennie"
    for (a, b), n in {(45, 48): "mgła", (51, 57): "mżawka", (61, 67): "deszcz", (71, 77): "śnieg", (80, 82): "przelotny deszcz",
                      (85, 86): "przelotny śnieg", (95, 99): "burze"}.items():
        if a <= k <= b:
            niebo = n
    return f"{niebo}, {p['tmin']}–{p['tmax']}°C, opady {p['proc']}%" + (f", porywy {p['porywy']} km/h" if p["porywy"] >= 45 else "")


def _siatka(p) -> tuple:
    return round(p[0] * 50) / 50, round(p[1] * 50) / 50


def prognozy(wyspa: str, od: str, do: str) -> dict:
    """{(siatka, dzień): prognoza} dla początków szlaków; tylko dni, które prognoza obejmuje. Bez sieci: {}."""
    from .wyspa import szlaki
    dzis = date.today()
    a, b = max(date.fromisoformat(od), dzis), min(date.fromisoformat(do), dzis + timedelta(days=15))
    if a > b:
        return {}
    klucz = (wyspa, a, b)
    if klucz in _prognozy and time.time() < _prognozy[klucz][0]:
        return _prognozy[klucz][1]
    pkt = sorted({_siatka(start(s)) for s in szlaki(wyspa)["pr"] if start(s)})
    wynik: dict = {}
    try:
        q = urllib.parse.urlencode({"latitude": ",".join(f"{p[0]:.2f}" for p in pkt), "longitude": ",".join(f"{p[1]:.2f}" for p in pkt),
                                    "daily": "weather_code,temperature_2m_min,temperature_2m_max,precipitation_probability_max,precipitation_sum,"
                                             "wind_gusts_10m_max,sunset", "timezone": STREFY[wyspa], "start_date": a, "end_date": b})
        with urllib.request.urlopen(urllib.request.Request("https://api.open-meteo.com/v1/forecast?" + q, headers={"User-Agent": "Katalogator"}), timeout=8) as r:
            d = json.loads(r.read(8 << 20))
        for p, x in zip(pkt, d if isinstance(d, list) else [d]):
            t = x["daily"]
            for i, dzien in enumerate(t["time"]):
                def w(k, i=i, t=t):
                    return t[k][i] or 0
                z = str(t["sunset"][i] or "")[11:16]
                wynik[p, dzien] = {"kod": int(w("weather_code")), "tmin": _zaokr(w("temperature_2m_min")), "tmax": _zaokr(w("temperature_2m_max")),
                                   "proc": int(w("precipitation_probability_max")), "mm": float(w("precipitation_sum")), "porywy": _zaokr(w("wind_gusts_10m_max")),
                                   "zachod": int(z[:2]) * 60 + int(z[3:]) if len(z) == 5 else 0}
    except (OSError, ValueError, KeyError, TypeError) as e:
        LOG.info("Prognoza: %s", e)
    _prognozy[klucz] = (time.time() + (1800 if wynik else 120), wynik)
    return wynik


def _tytul(n: list[str]) -> str:
    if len(n) < 2:
        return n[0] if n else "Dzień bez planu"
    n = [re.sub(r"^(Vereda|Levada|Caminho)( Real)? (do|da|dos|das|de) ", "", x) for x in n]
    return ", ".join(n[:-1]) + " i " + n[-1]


# --- układanie dnia (jak Planer w Plan.kt) ----------------------------------------------------------------------------------
class Planer:
    def __init__(self, wyspa: str, szlaki: list[dict], miejsca: list[dict], przewodnik: list[dict], przebyte: set, pogoda: dict | None = None):
        self.wyspa, self.pogoda, self.przebyte = wyspa, pogoda or {}, przebyte
        self.szlaki = {s["id"]: s for s in szlaki}
        self.miejsca = {m["id"]: m for m in miejsca}
        self.przewodnik = {str(m["id"]): m for m in przewodnik if m.get("lat") is not None}

    def prognoza(self, s: dict, dzien: str):
        p = start(s)
        return self.pogoda.get((_siatka(p), dzien)) if p else None

    def rozpisz(self, przystanki: list[dict], skad: dict, dokad: dict, dzien: str, wyjazd: int, wlasne: list[dict] = (), tytul: str = "",
                opis: str = "", zrodlo: str = "Twój plan", godzin: int = 0, osob: int = 2) -> dict:
        tu, t, etapy, juz = (skad["lat"], skad["lon"]), wyjazd, [], set()
        moje = {m["id"]: m for m in wlasne}
        for x in przystanki:
            r, id_ = x.get("rodzaj"), str(x.get("id"))
            s = self.szlaki.get(id_) if r == "szlak" else None
            m = None if s else moje.get(id_) if r == "wlasne" else self.miejsca.get(id_) or self.przewodnik.get(id_)
            if (r, id_) in juz or not (s and start(s) or m):
                continue
            juz.add((r, id_))
            na_start = 0
            if s:
                gdzie, trwa = start(s), s["czasMin"] + PRZERWA
                if w_jedna_strone(s):
                    na_start = jazda(s["punkty"][-1][-1], gdzie)[0] + 20
            else:
                gdzie, trwa = (m["lat"], m["lon"]), CZAS_MIEJSCA.get(m.get("kategoria"), 45)
            trwa = int(x.get("trwa") or 0) or trwa
            mi, km = jazda(tu, gdzie)
            t += mi
            etapy.append({"rodzaj": r, "id": id_, "nazwa": (s or m)["nazwa"], "lat": gdzie[0], "lon": gdzie[1], "dojazdMin": mi, "dojazdKm": km,
                          "przyjazd": t, "trwa": trwa, "uwaga": str(x.get("uwaga") or "")[:300], "powrotNaStart": na_start})
            t += trwa + na_start
            tu = gdzie
        wr = jazda(tu, (dokad["lat"], dokad["lon"]))[0]
        t += wr
        szl = [self.szlaki[e["id"]] for e in etapy if e["rodzaj"] == "szlak"]
        prog = [p for p in (self.prognoza(s, dzien) for s in szl) if p]
        najgorsza = max(prog, key=ryzyko) if prog else None
        ost = []
        for s in szl:
            if not s.get("otwarty", True):
                ost.append(f"{s['ref']} {s['nazwa']} jest teraz zamknięty.")
            elif s.get("uwaga"):
                ost.append(f"{s['ref']}: IFCN podaje uwagi – przeczytaj je w opisie szlaku.")
            elif s.get("oplata"):
                ost.append(f"{s['nazwa']}: {s['oplata']}")
        if godzin and t - wyjazd > godzin * 60 + 20:
            ost.append(f"Plan trwa {(t - wyjazd) // 60} h {(t - wyjazd) % 60} min, czyli dłużej niż wybrane {godzin} h.")
        if t >= 23 * 60:
            ost.append(f"Dzień kończy się dopiero o {godzina(t)}. Usuń coś albo wyjedź wcześniej.")
        if najgorsza:
            o = next(e for e in reversed(etapy) if e["rodzaj"] == "szlak")
            if najgorsza["zachod"] and o["przyjazd"] + o["trwa"] > najgorsza["zachod"] - 30:
                ost.append(f"Ostatni szlak kończy się blisko zachodu słońca ({godzina(najgorsza['zachod'])}) – zabierz czołówkę albo wyjedź wcześniej.")
            if ryzyko(najgorsza) >= 6:
                ost.append(f"Prognoza jest niekorzystna: {opis_pogody(najgorsza)}. Sprawdź ją jeszcze raz rano.")
        for s in szl:
            if w_jedna_strone(s):
                ost.append(f"{s.get('ref') or s['nazwa']} prowadzi w jedną stronę: na powrót do samochodu potrzebna jest taksówka albo drugie auto. "
                           "Czas powrotu jest doliczony szacunkowo, a koszt taksówki nie jest wliczony.")
        nazwy = [e["nazwa"] for e in etapy if e["rodzaj"] == "szlak"] or [e["nazwa"] for e in etapy]
        return {"tytul": tytul or _tytul(nazwy[:3]),
                "opis": opis, "etapy": etapy, "powrotDojazd": wr, "powrot": t, "kosztOsoba": koszt_dnia(self.wyspa, szl),
                "prefs": {"data": dzien, "baza": skad["nazwa"], "wyjazd": wyjazd, "godzin": godzin or max(1, math.ceil((t - wyjazd) / 60)), "osob": osob},
                "rady": [], "ostrzezenia": ost, "zrodlo": zrodlo, "pogoda": opis_pogody(najgorsza) if najgorsza else "",
                "skad": {k: skad[k] for k in ("nazwa", "lat", "lon")}, "dokad": {k: dokad[k] for k in ("nazwa", "lat", "lon")}}

    def zaproponuj(self, skad: dict, dokad: dict, dzien: str, wyjazd: int, p: dict, uzyte: set) -> list[dict]:
        """Najlepszy zestaw przystanków na dzień (puste = nic nie pasuje). `uzyte`: szlaki i miejsca z innych dni wycieczki."""
        godzin, trud = int(p.get("godzin") or 8), int(p.get("trudnosc") or 2)

        def wart(s):
            pr = self.prognoza(s, dzien)
            return (12 + s["czasMin"] / 20 + (-6 if s["id"] in self.przebyte else 0) - (ryzyko(pr) if pr else 0) * 2.2 - (6 if w_jedna_strone(s) else 0)
                    - (2 if s.get("uwaga") else 0) + (4 if s.get("ref") in HITY[self.wyspa] else 0))
        k = [s for s in self.szlaki.values() if s.get("ref") and s.get("otwarty", True) and not s["ref"].startswith("PS") and 1 <= s.get("trudnosc", 0) <= trud
             and s.get("czasMin") and start(s) and not s.get("dojscie") and s["id"] not in uzyte and (not p.get("rodzaj") or s.get("rodzaj") == p["rodzaj"])
             and (p.get("tylkoNowe") is False or s["id"] not in self.przebyte) and s["czasMin"] + 60 <= godzin * 60]
        k = sorted(k, key=wart, reverse=True)[:20]
        piesze = [s for s in k if s.get("rodzaj") != "trail"]
        zestawy = [[s] for s in k] + [[a, b] for a in piesze for b in piesze if a is not b and (a.get("meta") or a["id"]) != (b.get("meta") or b["id"])]
        zapas, naj = (110 if p.get("przystanki", True) else 45), None

        def dlugosc(l):
            return self.rozpisz(l, skad, dokad, dzien, wyjazd)["powrot"] - wyjazd
        for z in zestawy:
            pl = self.rozpisz([{"rodzaj": "szlak", "id": s["id"]} for s in z], skad, dokad, dzien, wyjazd)
            zost = godzin * 60 - (pl["powrot"] - wyjazd)
            if zost < 0:
                continue
            ocena = sum(map(wart, z)) - (sum(e["dojazdMin"] for e in pl["etapy"]) + pl["powrotDojazd"]) / 7 - abs(zost - zapas) / 14
            if naj is None or ocena > naj[0]:
                naj = (ocena, z)
        if not naj:
            return []
        z, l = naj[1], [{"rodzaj": "szlak", "id": s["id"]} for s in naj[1]]
        if p.get("przystanki", True):
            for kat, koniec in (({"restauracje", "kawiarnie"}, True), ({"miradouro"}, False)):
                przy = start(z[-1] if koniec else z[0])
                m = [(_odl((m["lat"], m["lon"]), przy) - (1500 if m.get("glowne") else 0), i) for i, m in self.przewodnik.items() if m.get("kategoria") in kat and i not in uzyte]
                if m and min(m)[0] <= 9000:
                    x = {"rodzaj": "miejsce", "id": min(m)[1]}
                    n = [*l, x] if koniec else [l[0], x, *l[1:]]
                    l = n if dlugosc(n) <= godzin * 60 else l
            kon, dom = start(z[-1]), (dokad["lat"], dokad["lon"])
            c = [(_odl((m["lat"], m["lon"]), kon) + _odl((m["lat"], m["lon"]), dom) * .35, i) for i, m in self.miejsca.items()
                 if m["kategoria"] != "plaze" and i not in uzyte and 300 < _odl((m["lat"], m["lon"]), kon) < 12_000]   # bliżej 300 m = i tak tam jesteś
            if c and dlugosc(n := [*l, {"rodzaj": "miejsce", "id": min(c)[1]}]) <= godzin * 60:
                l = n
        return l


# --- wycieczka ------------------------------------------------------------------------------------------------------------
def uporzadkuj(wyspa: str, v: dict) -> dict:
    """Sprawdza i uzupełnia wycieczkę z formularza: po jednym wpisie na każdy dzień, zawsze z lotniskiem."""
    try:
        od, do = date.fromisoformat(str(v.get("od"))[:10]), date.fromisoformat(str(v.get("do"))[:10])
    except ValueError:
        raise ValueError("Podaj daty wycieczki.") from None
    if do < od:
        raise ValueError("Data końca jest wcześniejsza niż początku.")
    if (do - od).days >= MAKS_DNI:
        raise ValueError(f"Wycieczka może mieć najwyżej {MAKS_DNI} dni.")
    miejsca, idy = [], set()
    for m in (v.get("miejsca") or [])[:60]:
        try:
            la, lo = float(m["lat"]), float(m["lon"])
        except (KeyError, TypeError, ValueError):
            continue
        id_ = str(m.get("id") or "")
        if re.fullmatch(r"[\w\-]{1,40}", id_) and id_ not in idy and -90 <= la <= 90 and -180 <= lo <= 180:
            idy.add(id_)
            miejsca.append({"id": id_, "typ": m.get("typ") if m.get("typ") in TYPY else "inne", "nazwa": str(m.get("nazwa") or "Miejsce").strip()[:80],
                            "lat": round(la, 6), "lon": round(lo, 6)})
    lot = next((m for m in miejsca if m["typ"] == "lotnisko"), None)
    if not lot:
        lot = dict(LOTNISKA[wyspa])
        miejsca.insert(0, lot)
    hotel = next((m for m in miejsca if m["typ"] == "hotel"), lot)
    idy = {m["id"] for m in miejsca}
    stare = {d.get("data"): d for d in v.get("dni") or [] if isinstance(d, dict)}
    dni = []
    for i in range((do - od).days + 1):
        data = (od + timedelta(days=i)).isoformat()
        d = stare.get(data) or {}
        skad = d.get("skad") if d.get("skad") in idy else (lot if i == 0 else hotel)["id"]
        dokad = d.get("dokad") if d.get("dokad") in idy else (lot if data == do.isoformat() and i else hotel)["id"]
        prz = [{"rodzaj": x["rodzaj"], "id": str(x.get("id"))[:60], "uwaga": str(x.get("uwaga") or "")[:300], "trwa": max(0, min(900, int(x.get("trwa") or 0)))}
               for x in (d.get("przystanki") or [])[:20] if isinstance(x, dict) and x.get("rodzaj") in ("szlak", "miejsce", "wlasne")]
        dni.append({"data": data, "skad": skad, "dokad": dokad, "wyjazd": max(0, min(1439, int(d.get("wyjazd") or 540))), "przystanki": prz})
    return {"nazwa": str(v.get("nazwa") or "").strip()[:80] or f"{wyspa.capitalize()} {od.year}", "od": od.isoformat(), "do": do.isoformat(),
            "osob": max(1, min(12, int(v.get("osob") or 2))), "miejsca": miejsca, "dni": dni}


def policz(planer: Planer, w: dict) -> dict:
    m = {x["id"]: x for x in w["miejsca"]}
    for d in w["dni"]:
        d["plan"] = planer.rozpisz(d["przystanki"], m[d["skad"]], m[d["dokad"]], d["data"], d["wyjazd"], w["miejsca"], osob=w["osob"]) if d["przystanki"] else None
    return w


def wypelnij(planer: Planer, w: dict, p: dict, dzien: str = "") -> int:
    """Układa jeden dzień albo wszystkie puste (bez dnia przylotu i odlotu). Zwraca liczbę ułożonych dni."""
    m, n = {x["id"]: x for x in w["miejsca"]}, 0
    for d in w["dni"]:
        if dzien and d["data"] != dzien or not dzien and (d["przystanki"] or "lotnisko" in (m[d["skad"]]["typ"], m[d["dokad"]]["typ"])):
            continue
        uzyte = {x["id"] for y in w["dni"] if y is not d for x in y["przystanki"]} | {str(x) for x in p.get("pomin") or []}
        l = planer.zaproponuj(m[d["skad"]], m[d["dokad"]], d["data"], d["wyjazd"], p, uzyte)
        if l:
            d["przystanki"] = [{**x, "uwaga": "", "trwa": 0} for x in l]
            n += 1
    return n


# --- położenie miejsca: współrzędne, link z Map Google albo nazwa ---------------------------------------------------------------
_L = r"(-?\d{1,3}\.\d+)"


def wspolrzedne(tekst: str):
    """Współrzędne z tekstu albo linku Map Google (pinezka !3d!4d jest dokładniejsza niż środek mapy @)."""
    t = urllib.parse.unquote(urllib.parse.unquote(tekst))
    for w in (rf"!3d{_L}!4d{_L}", rf"[?&](?:q|query|ll|destination|daddr|center)=(?:loc:)?\s*{_L},\s*\+?{_L}", rf"/(?:place|search|dir)/{_L},\s*\+?{_L}", rf"@{_L},{_L}",
              rf"^\s*{_L}\s*°?\s*[,; ]\s*{_L}\s*°?\s*$"):
        if m := re.search(w, t):
            a, b = float(m[1]), float(m[2])
            if -90 <= a <= 90 and -180 <= b <= 180:
                return a, b
    return None


class _BezPrzekierowan(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def _mapy_google(adres: str) -> bool:
    u = urllib.parse.urlsplit(adres)
    return u.scheme == "https" and bool(re.fullmatch(r"(maps\.app\.)?goo\.gl|([a-z]+\.)?google\.[a-z]{2,3}(\.[a-z]{2})?", u.hostname or ""))


def _rozwin(adres: str):
    """Krótki link (maps.app.goo.gl) → współrzędne z kolejnych przekierowań; odpytujemy wyłącznie Google."""
    otw = urllib.request.build_opener(_BezPrzekierowan)
    for _ in range(5):
        if not _mapy_google(adres):
            return None
        try:
            with otw.open(urllib.request.Request(adres, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}), timeout=10):
                return None
        except urllib.error.HTTPError as e:
            cel = e.headers.get("Location")
            if e.code not in (301, 302, 303, 307, 308) or not cel:
                return None
            adres = urllib.parse.urljoin(adres, cel)
            if p := wspolrzedne(adres):
                return p
    return None


def szukaj(wyspa: str, tekst: str) -> list[dict]:
    """[{nazwa, adres, lat, lon}] dla współrzędnych, linku z Map Google albo nazwy (OpenStreetMap, tylko w okolicy wyspy)."""
    tekst = str(tekst or "").strip()[:2000]
    if len(tekst) < 3:
        return []
    link = re.search(r"https?://\S+", tekst)
    p = wspolrzedne(link[0] if link else tekst) or (_rozwin(link[0].replace("http://", "https://")) if link else None)
    if p:
        n = re.search(r"/place/([^/@]+)", urllib.parse.unquote_plus(link[0])) if link else None
        nazwa = (n[1] if n else re.sub(r"https?://\S+", "", tekst).strip() if link else "").strip()
        return [{"nazwa": "" if wspolrzedne(nazwa) else nazwa[:80], "adres": f"{p[0]:.5f}, {p[1]:.5f}", "lat": p[0], "lon": p[1]}]
    if link:
        raise ValueError("Z tego linku nie da się odczytać położenia. Skopiuj współrzędne z Map Google (przytrzymaj punkt na mapie) i wklej je tutaj.")
    a, b, c, d = madera.OBSZARY[wyspa]
    q = urllib.parse.urlencode({"format": "jsonv2", "limit": 6, "accept-language": "pl", "q": tekst, "viewbox": f"{c},{b},{d},{a}", "bounded": 1})
    try:
        with urllib.request.urlopen(urllib.request.Request("https://nominatim.openstreetmap.org/search?" + q, headers={"User-Agent": "Katalogator (plan wycieczki)"}), timeout=12) as r:
            return [{"nazwa": x.get("name") or x["display_name"].split(",")[0], "adres": ", ".join(x["display_name"].split(", ")[1:4]), "lat": float(x["lat"]), "lon": float(x["lon"])}
                    for x in json.loads(r.read(1 << 20))]
    except (OSError, ValueError, KeyError) as e:
        raise ValueError(f"Nie udało się wyszukać miejsca ({e}). Możesz wkleić link albo współrzędne z Map Google.") from e


def uzupelnij(wyspa: str, v: dict) -> dict:
    """Wycieczka zapisana na telefonie: aplikacja pomija pola z wartością domyślną, a strona oczekuje kompletu."""
    w = uporzadkuj(wyspa, v)
    m = {x["id"]: x for x in w["miejsca"]}
    plany = {d.get("data"): d.get("plan") for d in v.get("dni") or [] if isinstance(d, dict)}
    for d in w["dni"]:
        p = plany.get(d["data"])
        if not isinstance(p, dict) or not d["przystanki"]:
            d["plan"] = None
            continue
        etapy = [{"dojazdMin": 0, "dojazdKm": 0, "przyjazd": 0, "trwa": 0, "uwaga": "", "powrotNaStart": 0, **e} for e in p.get("etapy") or []]
        d["plan"] = {"tytul": "", "opis": "", "powrotDojazd": 0, "powrot": 0, "kosztOsoba": 0, "prefs": {}, "rady": [], "ostrzezenia": [], "zrodlo": "", "pogoda": "",
                     **{k: {n: m[d[k]][n] for n in ("nazwa", "lat", "lon")} for k in ("skad", "dokad")}, **p, "etapy": etapy}
    return w
