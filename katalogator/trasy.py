"""🥾 Wycieczki: propozycje tras w okolicy (spacer, bieg, rower…), rysowanie własnych i wysyłka na zegarek Garmin.

Drogi i ścieżki: OpenStreetMap przez Overpass, pobierane kafelkami i trzymane na dysku (`trasy-mapa`), więc druga trasa z tej samej
okolicy nie potrzebuje internetu. Trasy liczy program na tym komputerze; do serwerów map trafia tylko prostokąt okolicy.
Trasa (to samo na komputerze i telefonie): {punkty: [[lat, lon]…], odcinki: [[[lat, lon, nawierzchnia, skrzyżowanie]…]…]} —
odcinek i łączy punkt i z punktem i+1. Nawierzchnia: 0 nieznana / na wprost, 1 asfalt i kostka, 2 szuter i drogi gruntowe, 3 ścieżki.
"""
from __future__ import annotations

import gzip
import heapq
import json
import logging
import math
import random
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

LOG = logging.getLogger("katalogator.trasy")
AGENT = {"User-Agent": "Katalogator (wycieczki)"}
OVERPASS = ("https://overpass-api.de/api/interpreter", "https://overpass.private.coffee/api/interpreter", "https://overpass.kumi.systems/api/interpreter")
WAZNE_DNI = 180          # po tylu dniach drogi pobierają się od nowa
NAWIERZCHNIE = ("inne", "asfalt", "szuter", "sciezka")

_DROGI = ["primary", "secondary", "tertiary", "unclassified", "residential", "living_street", "road"]
_DROGI += [d + "_link" for d in _DROGI[:3]]
_TEREN = ["track", "path", "cycleway", "bridleway", "pedestrian"]
# warstwa: (rodzaje dróg, kafel w stopniach szer., dł.) — im dłuższa trasa, tym rzadsza sieć i większe kafle
WARSTWY = {"gesta": (_DROGI + _TEREN + ["footway", "steps", "service"], .04, .06),
           "srednia": (_DROGI + _TEREN, .10, .15),
           "rzadka": ([d for d in _DROGI if d != "living_street"] + ["cycleway"], .25, .40)}
_TAGI = ("highway", "surface", "tracktype", "access", "foot", "bicycle", "oneway", "oneway:bicycle", "junction", "cycleway", "sidewalk",
         "sidewalk:both", "sidewalk:left", "sidewalk:right", "sac_scale", "trail_visibility", "mtb:scale", "motorroad", "smoothness")

_W = {  # mnożnik długości: poniżej 1 droga chętnie wybierana, None = zakaz
    "spacer": dict(footway=.85, path=.8, track=.85, pedestrian=.85, cycleway=1, bridleway=1, steps=1.3, living_street=.95, residential=1.05, service=1.1, unclassified=1.2, road=1.2, tertiary=1.8, secondary=2.8, primary=4.5),
    "wedrowka": dict(footway=.9, path=.7, track=.8, pedestrian=1, cycleway=1.2, bridleway=.85, steps=1, living_street=1.2, residential=1.4, service=1.4, unclassified=1.5, road=1.5, tertiary=2.4, secondary=4, primary=7),
    "bieg": dict(footway=.85, path=.95, track=.95, pedestrian=1, cycleway=.8, bridleway=1, steps=2.2, living_street=.95, residential=1, service=1.1, unclassified=1.15, road=1.2, tertiary=1.7, secondary=2.7, primary=4.5),
    "trail": dict(footway=1, path=.65, track=.75, pedestrian=1.3, cycleway=1.25, bridleway=.75, steps=1.2, living_street=1.6, residential=1.7, service=1.6, unclassified=1.8, road=1.8, tertiary=2.7, secondary=4.5, primary=8),
    "szosa": dict(track=1.2, pedestrian=3, cycleway=.95, living_street=1.3, residential=1.1, service=1.5, unclassified=.85, road=1.1, tertiary=.85, secondary=1.15, primary=2.2),
    "gravel": dict(footway=3, path=1.5, track=.75, pedestrian=2.5, cycleway=.8, bridleway=1.5, living_street=1, residential=1, service=1.1, unclassified=.85, road=1, tertiary=1.25, secondary=2.1, primary=4.5),
    "mtb": dict(footway=3, path=.7, track=.75, pedestrian=2.5, cycleway=1, bridleway=.9, living_street=1.2, residential=1.3, service=1.3, unclassified=1.2, road=1.2, tertiary=1.8, secondary=3, primary=6),
}
# nazwa, długość od–do i domyślna (km), prędkość na płaskim (km/h), sekundy za metr podejścia, sport i podrodzaj w pliku FIT
AKTYWNOSCI = {
    "spacer": {"nazwa": "Spacer", "od": 1, "do": 20, "km": 5, "kmh": 4.8, "pod": 5, "fit": (11, 0), "gc": "walking"},
    "wedrowka": {"nazwa": "Wędrówka", "od": 3, "do": 40, "km": 12, "kmh": 4.2, "pod": 6, "fit": (17, 0), "gc": "hiking"},
    "bieg": {"nazwa": "Bieganie", "od": 2, "do": 42, "km": 8, "kmh": 10, "pod": 2, "fit": (1, 0), "gc": "running"},
    "trail": {"nazwa": "Bieg w terenie", "od": 3, "do": 42, "km": 10, "kmh": 8.5, "pod": 3, "fit": (1, 3), "gc": "running"},
    "gravel": {"nazwa": "Rower i gravel", "od": 5, "do": 100, "km": 30, "kmh": 20, "pod": 2, "fit": (2, 46), "gc": "cycling"},
    "szosa": {"nazwa": "Rower szosowy", "od": 10, "do": 120, "km": 45, "kmh": 26, "pod": 1.6, "fit": (2, 7), "gc": "cycling"},
    "mtb": {"nazwa": "Rower górski", "od": 5, "do": 60, "km": 20, "kmh": 14, "pod": 3, "fit": (2, 8), "gc": "cycling"},
}
_ROWER = {"szosa", "gravel", "mtb"}
_TWARDE = {"asphalt", "paved", "concrete", "paving_stones", "sett", "cobblestone", "unhewn_cobblestone", "concrete:plates", "concrete:lanes", "bricks", "metal", "chipseal"}
_SZUTER = {"gravel", "fine_gravel", "compacted", "pebblestone", "unpaved", "crushed_limestone"}
ETAP = {"tekst": ""}


class BladTrasy(ValueError):
    """Komunikat dla użytkownika."""


# ---------- drogi: Overpass → kafle na dysku ----------
def _http(adres: str, dane: bytes | None = None, limit: int = 60) -> bytes:
    zad = urllib.request.Request(adres, data=dane, headers={**AGENT, "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(zad, timeout=limit) as r:
        t = r.read(200 << 20)
        return gzip.decompress(t) if r.headers.get("Content-Encoding") == "gzip" else t


def zapytanie(warstwa: str, ramka) -> str:
    """Drogi z ramki, ich punkty i numery dróg, którymi biegną szlaki piesze oraz rowerowe (części dzieli „out count”)."""
    b = ",".join(f"{x:.5f}" for x in ramka)
    return (f'[out:json][timeout:90];way["highway"~"^({"|".join(WARSTWY[warstwa][0])})$"]({b})->.w;.w out body qt;out count;node(w.w);out skel qt;'
            'rel(bw.w)["route"~"^(hiking|foot)$"]->.p;way.w(r.p);out ids qt;out count;rel(bw.w)["route"~"^(bicycle|mtb)$"]->.r;way.w(r.r);out ids qt;')


def _overpass(pyt: str) -> dict:
    blad = None
    for adres in OVERPASS:
        try:
            d = json.loads(_http(adres, urllib.parse.urlencode({"data": pyt}).encode(), 95))
            if "error" in str(d.get("remark", "")):     # brak czasu lub pamięci: odpowiedź jest niepełna
                raise OSError(d["remark"][:160])
            return d
        except (OSError, ValueError) as e:
            blad = e
            if getattr(e, "code", 0) == 400:        # serwer nie rozumie części o szlakach: same drogi też wystarczą
                pyt = pyt.split("rel(bw.w)")[0]
            LOG.warning("Drogi z %s: %s", urllib.parse.urlsplit(adres).netloc, e)
    raise BladTrasy("Nie udało się pobrać dróg z OpenStreetMap. Serwer map bywa przeciążony: spróbuj za minutę albo zmniejsz długość trasy.") from blad


def _rozloz(d: dict) -> tuple[list, dict]:
    """Odpowiedź Overpass → [[numer, punkty, tagi, szlak]] (szlak: 1 pieszy, 2 rowerowy, 3 oba) i {punkt: (lat, lon)}."""
    drogi, wezly, szlak, czesc = {}, {}, {}, 0
    for e in d.get("elements", []):
        if e["type"] == "count":
            czesc += 1
        elif e["type"] == "node":
            wezly[e["id"]] = (e["lat"], e["lon"])
        elif e["type"] == "way":
            if "nodes" in e:
                drogi[e["id"]] = [e["id"], e["nodes"], {k: v for k, v in e.get("tags", {}).items() if k in _TAGI}, 0]
            else:
                szlak[e["id"]] = szlak.get(e["id"], 0) | (1 if czesc < 2 else 2)
    for i, r in szlak.items():
        if i in drogi:
            drogi[i][3] = r
    return list(drogi.values()), wezly


def _folder(katalog) -> Path:
    return Path(katalog) / "trasy-mapa"


def _kafle(warstwa: str, ramka) -> list[tuple[int, int]]:
    _, dy, dx = WARSTWY[warstwa]
    return [(y, x) for y in range(math.floor(ramka[0] / dy), math.floor(ramka[2] / dy) + 1) for x in range(math.floor(ramka[1] / dx), math.floor(ramka[3] / dx) + 1)]


def _zapisz(plik: Path, tresc: bytes) -> None:
    plik.parent.mkdir(parents=True, exist_ok=True)
    tmp = plik.with_suffix(f".{threading.get_ident()}.tmp")
    tmp.write_bytes(tresc)
    tmp.replace(plik)


def _wczytaj_kafel(p: Path) -> dict | None:
    try:
        return json.loads(gzip.decompress(p.read_bytes()))
    except (OSError, ValueError, EOFError):
        return None


def _pobierz_kafle(katalog, warstwa: str, kafle: list) -> None:
    fold, (_, dy, dx) = _folder(katalog) / warstwa, WARSTWY[warstwa]
    plik = {k: fold / f"{k[0]}_{k[1]}.json.gz" for k in kafle}
    swieze = time.time() - WAZNE_DNI * 86400
    brak = [k for k, p in plik.items() if not p.is_file() or p.stat().st_mtime < swieze]
    if not brak:
        return
    ys, xs = [k[0] for k in brak], [k[1] for k in brak]
    ETAP["tekst"] = "Pobieram drogi i ścieżki z okolicy. Pierwszy raz trwa to do minuty."
    try:
        drogi, wezly = _rozloz(_overpass(zapytanie(warstwa, (min(ys) * dy, min(xs) * dx, (max(ys) + 1) * dy, (max(xs) + 1) * dx))))
    except BladTrasy:
        if all(p.is_file() for p in plik.values()):      # stare drogi są lepsze niż żadne
            return
        raise
    w_kaflu: dict = {}
    for d in drogi:
        d[1] = [n for n in d[1] if n in wezly]
        for k in {(math.floor(wezly[n][0] / dy), math.floor(wezly[n][1] / dx)) for n in d[1]}:
            w_kaflu.setdefault(k, []).append(d)
    for y in range(min(ys), max(ys) + 1):
        for x in range(min(xs), max(xs) + 1):
            l = w_kaflu.get((y, x), [])
            _zapisz(fold / f"{y}_{x}.json.gz", gzip.compress(json.dumps({"d": l, "w": {n: wezly[n] for d in l for n in d[1]}}, separators=(",", ":")).encode(), 5))


# ---------- sieć dróg ----------
def nawierzchnia(t: dict) -> int:
    s, h = t.get("surface", ""), t.get("highway", "")
    if s in _TWARDE or s.startswith(("paved", "concrete", "asphalt")):
        return 1
    if s in _SZUTER:
        return 2
    if s:
        return 2 if h == "track" else 3
    if h == "track":
        return 1 if t.get("tracktype") == "grade1" else 2
    return 3 if h in ("path", "bridleway") else 1


def waga(akt: str, t: dict, szlak: int = 0) -> float | None:
    """Ile „kosztuje” metr tej drogi dla aktywności; None: nie wolno albo się nie da."""
    h, rower = t.get("highway", "").removesuffix("_link"), akt in _ROWER
    w = _W[akt].get(h)
    wolno = t.get("bicycle" if rower else "foot", "")
    if w is None or wolno in ("no", "private") or t.get("motorroad") == "yes":
        return None
    if t.get("access") in ("no", "private") and wolno not in ("yes", "designated", "permissive", "official"):
        return None
    if wolno == "use_sidepath":
        w *= 2.5
    sac = t.get("sac_scale", "")
    if "alpine" in sac:
        return None
    if sac == "demanding_mountain_hiking":
        if akt not in ("wedrowka", "trail"):
            return None
        w *= 1.5
    elif sac == "mountain_hiking" and akt not in ("wedrowka", "trail"):
        w *= 1.8
    if t.get("trail_visibility") in ("bad", "horrible", "no"):
        w *= 1.7
    n = nawierzchnia(t)
    if rower:
        if h in ("footway", "pedestrian") and wolno not in ("yes", "designated", "permissive"):
            return None
        if h in ("footway", "path") and wolno in ("yes", "designated") and n == 1:
            w = min(w, 1.0)      # droga rowerowa zapisana jako ścieżka
        if akt == "szosa" and n != 1:
            return 7.0 if h != "track" and t.get("surface") in _SZUTER else None
        if akt != "mtb" and t.get("mtb:scale", "0")[:1] not in "01":
            return None
        if szlak & 2:
            w *= .75
    else:
        if h in ("tertiary", "secondary", "primary") and any(t.get(k) in ("both", "left", "right", "yes", "separate") for k in ("sidewalk", "sidewalk:both", "sidewalk:left", "sidewalk:right")):
            w *= .7
        if akt in ("wedrowka", "trail") and n == 1 and h in ("track", "path"):
            w *= 1.35
        if szlak & 1:
            w *= .65 if akt == "wedrowka" else .8
    return w


def _kierunek(akt: str, t: dict) -> int:
    """Rowerem nie pod prąd: 1 tylko zgodnie z drogą, -1 tylko odwrotnie, 0 w obie strony."""
    if akt not in _ROWER or t.get("oneway:bicycle") == "no" or t.get("cycleway", "").startswith("opposite"):
        return 0
    o = t.get("oneway", "")
    return 1 if o in ("yes", "1", "true") or t.get("junction") in ("roundabout", "circular") else -1 if o in ("-1", "reverse") else 0


class Siec:
    """Graf skrzyżowań dla jednej aktywności. Punkt trasy „wpina się” w najbliższą drogę jako nowe skrzyżowanie."""
    KRATKA = 120.0

    def __init__(self, akt: str, kafle: list[dict]):
        drogi, wez = {}, {}
        for k in kafle:
            for d in k["d"]:
                drogi[d[0]] = d
            for n, p in k["w"].items():
                wez[int(n)] = p
        self.akt, self.zamek = akt, threading.RLock()
        sr = [p for p in wez.values()]
        self.lat0 = sum(p[0] for p in sr) / len(sr) if sr else 0.0
        self.kx, self.ky = 111320 * math.cos(math.radians(self.lat0)), 110574
        ile: dict = {}
        ok = []
        for _, pkt, t, sz in drogi.values():
            w = waga(akt, t, sz)
            if w is None or len(pkt) < 2:
                continue
            ok.append((pkt, w, nawierzchnia(t), _kierunek(akt, t)))
            for n in pkt:
                ile[n] = ile.get(n, 0) + 1
            ile[pkt[0]] += 1
            ile[pkt[-1]] += 1
        self.xy: dict = {}            # skrzyżowanie → (x, y) w metrach
        self.sas: dict = {}           # skrzyżowanie → {krawędź: (drugi koniec, koszt)}
        self.kr: list = []            # krawędź: [a, b, [(x, y)…], długość, waga, nawierzchnia, kierunek] albo None po podziale
        self.krata: dict = {}
        for pkt, w, n, kier in ok:
            if pkt[0] == pkt[-1] and len(pkt) > 3:      # pętla bez skrzyżowań po drodze: środek staje się skrzyżowaniem
                ile[pkt[len(pkt) // 2]] += 2
            od = 0
            for i in range(1, len(pkt)):
                if ile[pkt[i]] > 1:
                    if pkt[od] != pkt[i]:
                        self._dodaj(pkt[od], pkt[i], [self._m(wez[x]) for x in pkt[od:i + 1]], w, n, kier)
                    od = i
        self._skladowe()
        self.min_waga = min((k[4] for k in self.kr), default=1.0)
        self._nowy = -1

    def _m(self, p):
        return p[1] * self.kx, p[0] * self.ky

    def ll(self, q):
        return q[1] / self.ky, q[0] / self.kx

    def _dodaj(self, a, b, pkt, w, n, kier) -> int:
        dl = sum(math.dist(pkt[i - 1], pkt[i]) for i in range(1, len(pkt)))
        i = len(self.kr)
        self.kr.append([a, b, pkt, dl, w, n, kier])
        self.xy[a], self.xy[b] = pkt[0], pkt[-1]
        sa, sb = self.sas.setdefault(a, {}), self.sas.setdefault(b, {})
        if kier >= 0:
            sa[i] = (b, dl * w)
        if kier <= 0:
            sb[i] = (a, dl * w)
        for j in range(1, len(pkt)):
            (x1, y1), (x2, y2) = pkt[j - 1], pkt[j]
            kr = max(1, math.ceil(math.dist(pkt[j - 1], pkt[j]) / self.KRATKA))
            for c in {(int((x1 + (x2 - x1) * s / kr) // self.KRATKA), int((y1 + (y2 - y1) * s / kr) // self.KRATKA)) for s in range(kr + 1)}:
                self.krata.setdefault(c, []).append((i, j))
        return i

    def _skladowe(self) -> None:
        """Zostają tylko drogi połączone z resztą sieci: odcięty chodnik na parkingu nie złapie punktu trasy."""
        self.glowne, nr, rozmiar = {}, 0, {}
        sym: dict = {}
        for k in self.kr:
            sym.setdefault(k[0], []).append(k[1])
            sym.setdefault(k[1], []).append(k[0])
        for s in sym:
            if s in self.glowne:
                continue
            nr += 1
            stos = [s]
            self.glowne[s] = nr
            n = 0
            while stos:
                u = stos.pop()
                n += 1
                for v in sym[u]:
                    if v not in self.glowne:
                        self.glowne[v] = nr
                        stos.append(v)
            rozmiar[nr] = n
        prog = max(rozmiar.values(), default=0) * .25
        self.dobre = {k for k, n in rozmiar.items() if n >= prog}

    def wepnij(self, p, limit: float = 1500, tylko=None, podziel: bool = True) -> int | None:
        """Skrzyżowanie w najbliższym miejscu drogi od (lat, lon); `podziel`: droga dzieli się dokładnie w tym miejscu, inaczej bliższy koniec."""
        x, y = self._m(p)
        cx, cy, naj = int(x // self.KRATKA), int(y // self.KRATKA), None
        for r in range(int(limit // self.KRATKA) + 2):
            if naj and naj[0] <= (r - 1) * self.KRATKA:
                break
            for a in range(cx - r, cx + r + 1):
                for b in (range(cy - r, cy + r + 1) if a in (cx - r, cx + r) else (cy - r, cy + r)):
                    for i, j in self.krata.get((a, b), ()):
                        k = self.kr[i]
                        if k is None or self.glowne.get(k[0]) not in self.dobre or (tylko and k[4] > tylko):
                            continue
                        (x1, y1), (x2, y2) = k[2][j - 1], k[2][j]
                        dx, dy = x2 - x1, y2 - y1
                        t = max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / (dx * dx + dy * dy or 1)))
                        o = math.hypot(x1 + dx * t - x, y1 + dy * t - y)
                        if naj is None or o < naj[0]:
                            naj = (o, i, j, (x1 + dx * t, y1 + dy * t))
        if naj is None or naj[0] > limit:
            return None
        _, i, j, q = naj
        a, b, pkt, _, w, n, kier = self.kr[i]
        if math.dist(q, pkt[0]) < 4:
            return a
        if math.dist(q, pkt[-1]) < 4:
            return b
        if not podziel:
            return a if math.dist(q, pkt[0]) < math.dist(q, pkt[-1]) else b
        self._nowy -= 1
        nowy = self._nowy
        self.kr[i] = None
        self.sas[a].pop(i, None)
        self.sas[b].pop(i, None)
        self.glowne[nowy] = self.glowne[a]
        self._dodaj(a, nowy, pkt[:j] + [q], w, n, kier)
        self._dodaj(nowy, b, [q] + pkt[j:], w, n, kier)
        return nowy

    def droga(self, a: int, b: int, uzyte=frozenset(), kara: float = 5.0) -> list[tuple[int, bool]] | None:
        """A*: [(krawędź, czy zgodnie z jej kierunkiem)]; drogi już użyte w tej pętli kosztują więcej, żeby nie wracać tą samą."""
        if a == b:
            return []
        xy, sas, (bx, by), m = self.xy, self.sas, self.xy[b], self.min_waga
        kopiec, koszt, skad, gotowe = [(0.0, a)], {a: 0.0}, {}, set()
        while kopiec:
            _, u = heapq.heappop(kopiec)
            if u == b:
                break
            if u in gotowe:
                continue
            gotowe.add(u)
            ku = koszt[u]
            for i, (v, k) in sas[u].items():
                if v in gotowe:
                    continue
                n = ku + (k * kara if i in uzyte else k)
                if n < koszt.get(v, 1e18):
                    koszt[v] = n
                    skad[v] = (u, i)
                    x, y = xy[v]
                    heapq.heappush(kopiec, (n + math.hypot(x - bx, y - by) * m, v))
        if b not in skad:
            return None
        wynik = []
        while b != a:
            u, i = skad[b]
            wynik.append((i, self.kr[i][0] == u))
            b = u
        return wynik[::-1]

    def linia(self, kroki) -> list[list]:
        """[(krawędź, kierunek)] → [[lat, lon, nawierzchnia odcinka do tego punktu, czy skrzyżowanie]]."""
        w = []
        for i, zgodnie in kroki:
            k = self.kr[i]
            pkt = k[2] if zgodnie else k[2][::-1]
            for j, q in enumerate(pkt):
                if j == 0 and w:
                    continue
                la, lo = self.ll(q)
                w.append([round(la, 6), round(lo, 6), k[5], 0])
            w[-1][3] = int(len(self.sas[k[1] if zgodnie else k[0]]) > 2)
        return w


_SIECI: dict = {}
_ZAMEK = threading.Lock()


def _warstwa(akt: str, km: float) -> str:
    if akt == "szosa" and km > 35 or km > 65:
        return "rzadka"
    return "srednia" if km > 16 else "gesta"


def siec(katalog, akt: str, warstwa: str, ramka) -> Siec:
    kafle = _kafle(warstwa, ramka)
    if len(kafle) > 400:
        raise BladTrasy("Ten obszar jest za duży. Zbliż punkty do siebie.")
    with _ZAMEK:        # jedno pobieranie naraz; kto czeka, dostanie gotowe kafle z dysku
        zb = frozenset(kafle)
        for (a, w, z), s in reversed(list(_SIECI.items())):
            if a == akt and w == warstwa and zb <= z:
                return s
        _pobierz_kafle(katalog, warstwa, kafle)
        ETAP["tekst"] = "Układam sieć dróg…"
        s = Siec(akt, [k for k in (_wczytaj_kafel(_folder(katalog) / warstwa / f"{y}_{x}.json.gz") for y, x in kafle) if k])
        if not s.kr:
            raise BladTrasy("W tej okolicy nie ma na mapie dróg dla tej aktywności. Wybierz inne miejsce albo inną aktywność.")
        while len(_SIECI) >= 4:
            _SIECI.pop(next(iter(_SIECI)))
        _SIECI[(akt, warstwa, zb)] = s
        return s


# ---------- propozycje ----------
STRONY = ("północ", "północny wschód", "wschód", "południowy wschód", "południe", "południowy zachód", "zachód", "północny zachód")


def strona(a, b) -> int:
    return round(math.degrees(math.atan2((b[1] - a[1]) * math.cos(math.radians(a[0])), b[0] - a[0])) / 45) % 8


def _przytnij(kroki: list) -> list:
    """Wejście w ślepą uliczkę i powrót tą samą drogą (bo punkt pośredni tam trafił) wypada z trasy."""
    w: list = []
    for k in kroki:
        if w and w[-1][0] == k[0] and w[-1][1] != k[1]:
            w.pop()
        else:
            w.append(k)
    while len(w) > 2 and w[0][0] == w[-1][0] and w[0][1] != w[-1][1]:
        w = w[1:-1]
    return w


def _obok(s: Siec, kroki, dl: float) -> float:
    """Jaka część trasy biegnie tuż obok innej jej części (np. chodnikiem po drugiej stronie tej samej ulicy)."""
    krata: dict = {}
    m, ile, razem, nast = 0.0, 0, 0, 0.0
    for i, zgodnie, *_ in kroki:
        pkt = s.kr[i][2] if zgodnie else s.kr[i][2][::-1]
        for (x1, y1), (x2, y2) in zip(pkt, pkt[1:]):
            o = math.hypot(x2 - x1, y2 - y1)
            while nast <= m + o:
                t = (nast - m) / (o or 1)
                x, y = x1 + (x2 - x1) * t, y1 + (y2 - y1) * t
                cx, cy = int(x // 35), int(y // 35)
                razem += 1
                if min(nast, dl - nast) > 120 and any(nast - w > 140 and dl - nast + w > 140 and math.hypot(x - a, y - b) < 32 for p in (-1, 0, 1) for q in (-1, 0, 1) for a, b, w in krata.get((cx + p, cy + q), ())):
                    ile += 1
                krata.setdefault((cx, cy), []).append((x, y, nast))
                nast += 25
            m += o
    return ile / max(1, razem)


def _petla(s: Siec, start: int, cel_m: float, kat: float, ksztalt: float) -> dict | None:
    x0, y0 = s.xy[start]
    r, naj = cel_m / 7.2, None
    for _ in range(7):
        cx, cy = x0 + math.sin(kat) * r, y0 + math.cos(kat) * r
        wezly, kroki, uzyte = [start], [], set()
        for o, d in ((-90 * ksztalt, 1.0), (0, 1.12), (90 * ksztalt, 1.0)):
            k = kat + math.radians(o)
            p = s.ll((cx + math.sin(k) * r * d, cy + math.cos(k) * r * d))
            w = s.wepnij(p, max(150.0, r * .35), s.min_waga * 1.6, False) or s.wepnij(p, max(250.0, r * .7), podziel=False)
            if w is not None and w != wezly[-1]:
                wezly.append(w)
        if len(wezly) < 3:
            r *= .8
            continue
        for a, b in zip(wezly, wezly[1:] + [start]):
            d = s.droga(a, b, uzyte)
            if d is None:
                break
            uzyte.update(i for i, _ in d)
            kroki += [(i, z, a) for i, z in d]
        else:
            kroki = _przytnij(kroki)
            dl = sum(s.kr[k[0]][3] for k in kroki)
            if dl > 0:
                zbior = {k[0]: s.kr[k[0]][3] for k in kroki}
                powt = max(1 - sum(zbior.values()) / dl, _obok(s, kroki, dl))
                jakosc = sum(s.kr[k[0]][3] * s.kr[k[0]][4] for k in kroki) / dl
                ocena = 4 * abs(dl - cel_m) / cel_m + 2.5 * powt + .7 * jakosc
                if naj is None or ocena < naj["ocena"]:
                    naj = {"kroki": kroki, "dl": dl, "ocena": ocena, "zbior": zbior, "powt": powt}
                if abs(dl - cel_m) < cel_m * .03:
                    break
                r *= max(.6, min(1.6, cel_m / dl))
                continue
        r *= .85
    return naj


def _tam_i_z_powrotem(s: Siec, start: int, cel_m: float, kat: float) -> dict | None:
    x0, y0 = s.xy[start]
    r, naj = cel_m / 2 / 1.3, None
    for _ in range(6):
        w = s.wepnij(s.ll((x0 + math.sin(kat) * r, y0 + math.cos(kat) * r)), max(250.0, r * .5), podziel=False)
        d = s.droga(start, w) if w is not None and w != start else None
        if not d:
            r *= .8
            continue
        dl = 2 * sum(s.kr[i][3] for i, _ in d)
        jakosc = sum(s.kr[i][3] * s.kr[i][4] for i, _ in d) * 2 / dl
        ocena = 4 * abs(dl - cel_m) / cel_m + .7 * jakosc
        if naj is None or ocena < naj["ocena"]:
            naj = {"kroki": [(i, z, 0) for i, z in d] + [(i, not z, 1) for i, z in reversed(d)], "dl": dl, "ocena": ocena, "zbior": {i: s.kr[i][3] for i, _ in d}, "powt": .5}
        if abs(dl - cel_m) < cel_m * .03:
            break
        r *= max(.6, min(1.6, cel_m / dl))
    return naj


def _na_trase(s: Siec, t: dict) -> dict:
    """Kroki → punkty do przeciągania i odcinki między nimi."""
    odc, grupa = [], None
    for k in t["kroki"]:
        if k[2] != grupa:
            odc.append([])
            grupa = k[2]
        odc[-1].append(k[:2])
    linie = [s.linia(o) for o in odc]
    return {"punkty": [linie[0][0][:2]] + [l[-1][:2] for l in linie], "odcinki": linie}


def zaproponuj(katalog, akt: str, lat: float, lon: float, km: float, wariant: int = 0, powrot: bool = False, gorki: str = "") -> dict:
    """Do 4 tras w różne strony, najlepsze pierwsze. `wariant` — następny zestaw („Pokaż inne”)."""
    a = _akt(akt)
    km = max(a["od"] * .5, min(a["do"] * 1.25, float(km)))
    cel, warstwa = km * 1000, _warstwa(akt, km)
    zasieg = (cel / 2 / 1.15 if powrot else cel * .33) + 400
    dy, dx = zasieg / 110574, zasieg / (111320 * math.cos(math.radians(lat)))
    s = siec(katalog, akt, warstwa, (lat - dy, lon - dx, lat + dy, lon + dx))
    los = random.Random(wariant * 7919 + 13)
    with s.zamek:
        start = s.wepnij((lat, lon), 3000)
        if start is None:
            raise BladTrasy("W pobliżu tego miejsca nie ma drogi dla tej aktywności. Przesuń start bliżej drogi.")
        kand, koniec, obrot = [], time.time() + 12, los.random() * 45 if wariant else 0
        for n, i in enumerate((0, 4, 2, 6, 1, 5, 3, 7, .5, 4.5, 2.5, 6.5, 1.5, 5.5, 3.5, 7.5)):
            ETAP["tekst"] = f"Szukam najlepszej trasy: {n + 1} z 16"
            if time.time() > koniec and len(kand) >= 3:
                break
            kat = math.radians(i * 45 + obrot)
            t = _tam_i_z_powrotem(s, start, cel, kat) if powrot else _petla(s, start, cel, kat, los.uniform(.75, 1.15) if wariant else 1)
            if t and abs(t["dl"] - cel) < cel * .25:
                t.update(_na_trase(s, t))
                kand.append(t)
    if not kand:
        raise BladTrasy("Nie udało się ułożyć trasy tej długości z tego miejsca. Zmień długość albo przesuń start.")
    ETAP["tekst"] = "Sprawdzam podejścia…"
    for t in kand:
        t["p"] = profil(katalog, [q for o in t["odcinki"] for q in o], akt)
    if gorki in ("malo", "duzo") and all(t["p"]["jest"] for t in kand):
        pod = [t["p"]["w_gore"] / (t["dl"] / 1000) for t in kand]
        for t, p in zip(kand, pod):
            u = (p - min(pod)) / (max(pod) - min(pod) or 1)
            t["ocena"] += 1.2 * (u if gorki == "malo" else 1 - u)
    kand.sort(key=lambda t: t["ocena"])
    wyb: list = []
    for t in kand:
        if len(wyb) < 4 and all(sum(m for i, m in t["zbior"].items() if i in u["zbior"]) < .6 * t["dl"] * (.5 if powrot else 1) for u in wyb):
            wyb.append(t)
    wynik = []
    for t in wyb:
        srodek = [sum(q[j] for o in t["odcinki"] for q in o) / sum(len(o) for o in t["odcinki"]) for j in (0, 1)]
        wynik.append({"nazwa": "Na " + STRONY[strona(t["punkty"][0], srodek)], "punkty": t["punkty"], "odcinki": t["odcinki"], "powtorki": round(t["powt"], 2), **t["p"]})
    for i, t in enumerate(wynik):       # dwie trasy w tę samą stronę muszą się różnić nazwą
        if n := sum(u["nazwa"].split(",")[0] == t["nazwa"] for u in wynik[:i]):
            t["nazwa"] += f", wariant {n + 1}"
    ETAP["tekst"] = ""
    return {"trasy": wynik, "start": wynik[0]["punkty"][0]}


def odcinek(katalog, akt: str, a, b) -> dict:
    """Droga między dwoma punktami rysowanej trasy."""
    from .wyspa import odleglosc
    _akt(akt)
    m = odleglosc(a, b)
    if m > 60000:
        raise BladTrasy("Ten odcinek jest za długi. Dodaj punkt bliżej poprzedniego.")
    zap = max(700.0, m * .3)
    dy, dx = zap / 110574, zap / (111320 * math.cos(math.radians(a[0])))
    s = siec(katalog, akt, _warstwa(akt, m / 1000 * 2.2), (min(a[0], b[0]) - dy, min(a[1], b[1]) - dx, max(a[0], b[0]) + dy, max(a[1], b[1]) + dx))
    ETAP["tekst"] = ""
    with s.zamek:
        u, v = s.wepnij(a, 600), s.wepnij(b, 600)
        if u is None or v is None:
            raise BladTrasy("W pobliżu nie ma drogi dla tej aktywności. Włącz „Na wprost”, żeby poprowadzić trasę mimo to.")
        d = s.droga(u, v)
        if d is None:
            raise BladTrasy("Te punkty nie łączą się drogą dla tej aktywności. Włącz „Na wprost” albo wybierz inne miejsce.")
        if not d:
            la, lo = s.ll(s.xy[u])
            return {"linia": [[round(la, 6), round(lo, 6), 0, 0]] * 2}
        return {"linia": s.linia(d)}


def _akt(akt: str) -> dict:
    if akt not in AKTYWNOSCI:
        raise BladTrasy("Nieznana aktywność.")
    return AKTYWNOSCI[akt]


# ---------- wysokości ----------
TEREN, TEREN_Z = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png", 12
_TEREN_PAM: dict = {}


def _kafel_terenu(katalog, x: int, y: int):
    k = (x, y)
    if k not in _TEREN_PAM:
        from io import BytesIO

        from PIL import Image
        p = _folder(katalog) / "teren" / f"{TEREN_Z}_{x}_{y}.png"
        try:
            if not p.is_file():
                _zapisz(p, _http(TEREN.format(z=TEREN_Z, x=x, y=y), limit=20))
            im = Image.open(BytesIO(p.read_bytes())).convert("RGB")
            if im.size != (256, 256):
                raise ValueError("zły kafel")
            dane = im.tobytes()
        except (OSError, ValueError) as e:
            LOG.warning("Wysokości terenu: %s", e)
            return None
        if len(_TEREN_PAM) > 60:
            _TEREN_PAM.clear()
        _TEREN_PAM[k] = dane
    return _TEREN_PAM[k]


def wysokosc(katalog, lat: float, lon: float) -> float | None:
    n = 2 ** TEREN_Z * 256
    fx = (lon + 180) / 360 * n - .5
    fy = (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n - .5
    x0, y0, suma = math.floor(fx), math.floor(fy), 0.0
    for x, y, w in ((x0, y0, (x0 + 1 - fx) * (y0 + 1 - fy)), (x0 + 1, y0, (fx - x0) * (y0 + 1 - fy)), (x0, y0 + 1, (x0 + 1 - fx) * (fy - y0)), (x0 + 1, y0 + 1, (fx - x0) * (fy - y0))):
        k = _kafel_terenu(katalog, x // 256, y // 256)
        if k is None:
            return None
        i = ((y % 256) * 256 + x % 256) * 3
        suma += w * (k[i] * 256 + k[i + 1] + k[i + 2] / 256 - 32768)
    return suma


def _droga_m(linia) -> list[float]:
    from .wyspa import odleglosc
    d = [0.0]
    for i in range(1, len(linia)):
        d.append(d[-1] + odleglosc(linia[i - 1][:2], linia[i][:2]))
    return d


def _wysokosci(katalog, linia, d) -> list[float] | None:
    """Wysokość w każdym punkcie linii: próbki co ok. 30 m, wygładzone, bo model terenu faluje na stromych zboczach."""
    if not d[-1]:
        return None
    krok = max(30.0, d[-1] / 4000)
    ile = max(2, int(d[-1] // krok) + 1)
    probki, j = [], 1
    for i in range(ile + 1):
        m = d[-1] * i / ile
        while j < len(d) - 1 and d[j] < m:
            j += 1
        t = (m - d[j - 1]) / (d[j] - d[j - 1] or 1)
        h = wysokosc(katalog, linia[j - 1][0] + (linia[j][0] - linia[j - 1][0]) * t, linia[j - 1][1] + (linia[j][1] - linia[j - 1][1]) * t)
        if h is None:
            return None
        probki.append(h)
    gl = [sum(probki[max(0, i - 2):i + 3]) / len(probki[max(0, i - 2):i + 3]) for i in range(len(probki))]
    w = []
    for m in d:
        f = m / d[-1] * ile
        i = min(int(f), ile - 1)
        w.append(gl[i] + (gl[i + 1] - gl[i]) * (f - i))
    return w


def profil(katalog, linia, akt: str, kmh: float = 0) -> dict:
    """Długość, podejścia, czas, nawierzchnie i profil [[km, m n.p.m., lat, lon]] (do 300 punktów)."""
    a = _akt(akt)
    if len(linia) < 2:
        return {"dl": 0, "w_gore": 0, "w_dol": 0, "czas": 0, "jest": False, "profil": [], "nawierzchnie": {}}
    d = _droga_m(linia)
    h = _wysokosci(katalog, linia, d)
    gora = dol = 0.0
    if h:
        ost = h[0]
        for x in h:
            if abs(x - ost) >= 2.5:      # drobne fale modelu terenu nie są podejściem
                gora, dol, ost = gora + max(0, x - ost), dol + max(0, ost - x), x
    naw = [0.0] * 4
    for i in range(1, len(linia)):
        naw[linia[i][2] if len(linia[i]) > 2 and linia[i][2] in (1, 2, 3) else 0] += d[i] - d[i - 1]
    wyb, prog = [], 0.0
    for i, m in enumerate(d):
        if m >= prog or i == len(d) - 1:
            wyb.append([round(m / 1000, 3), round(h[i], 1) if h else 0, linia[i][0], linia[i][1]])
            prog = m + d[-1] / 300
    return {"dl": round(d[-1]), "w_gore": round(gora), "w_dol": round(dol), "czas": round(czas_s(a, d[-1], gora, kmh)), "jest": bool(h), "profil": wyb,
            "nawierzchnie": {NAWIERZCHNIE[i]: round(naw[i] / (d[-1] or 1), 3) for i in (1, 2, 3, 0) if naw[i]}}


def czas_s(a: dict, dl_m: float, gora: float, kmh: float = 0) -> float:
    return dl_m / ((kmh if 1 <= kmh <= 60 else a["kmh"]) / 3.6) + gora * a["pod"]


# ---------- moje trasy ----------
def _moje(katalog) -> Path:
    return Path(katalog) / "trasy"


def _sprawdz(d: dict) -> dict:
    """Trasa od przeglądarki: tylko znane pola i rozsądne rozmiary."""
    _akt(d.get("akt", ""))

    def p(q):
        la, lo = float(q[0]), float(q[1])
        if not (abs(la) <= 85 and abs(lo) <= 180):
            raise ValueError
        return la, lo
    try:
        punkty = [[round(x, 6) for x in p(q)] for q in d["punkty"]]
        odc = [[[round(p(q)[0], 6), round(p(q)[1], 6), int(q[2]) if len(q) > 2 and q[2] in (1, 2, 3) else 0, int(bool(q[3])) if len(q) > 3 else 0] for q in o] for o in d["odcinki"]]
        kmh = float(d.get("kmh") or 0)
    except (KeyError, TypeError, ValueError, IndexError) as e:
        raise BladTrasy("Ta trasa jest uszkodzona i nie da się jej zapisać.") from e
    if len(punkty) < 2 or len(odc) != len(punkty) - 1 or any(len(o) < 2 for o in odc) or len(punkty) > 500 or sum(map(len, odc)) > 60000:
        raise BladTrasy("Trasa musi mieć przynajmniej dwa punkty.")
    return {"nazwa": " ".join(str(d.get("nazwa") or "").split())[:60] or "Trasa", "akt": d["akt"], "punkty": punkty, "odcinki": odc, "kmh": kmh if 1 <= kmh <= 60 else 0}


def linia_trasy(t: dict) -> list:
    w: list = []
    for o in t["odcinki"]:
        w += o[1:] if w and w[-1][:2] == o[0][:2] else o
    return w


def _id_ok(i) -> str:
    if not re.fullmatch(r"[0-9a-z]{6,20}", str(i or "")):
        raise BladTrasy("Nie ma takiej trasy.")
    return str(i)


def zapisz(katalog, d: dict) -> dict:
    t = _sprawdz(d)
    i = _id_ok(d["id"]) if d.get("id") else f"{int(time.time() * 1000):x}{random.randrange(4096):03x}"
    lin = linia_trasy(t)
    p = profil(katalog, lin, t["akt"], t["kmh"])
    t.update(id=i, czas=time.time(), opis={k: p[k] for k in ("dl", "w_gore", "czas")}, szkic=[q[:2] for q in lin[::max(1, len(lin) // 60)]] + [lin[-1][:2]])
    _zapisz(_moje(katalog) / f"{i}.json", json.dumps(t, ensure_ascii=False, separators=(",", ":")).encode())
    return {"id": i, "moje": lista(katalog)}


def wczytaj(katalog, i: str) -> dict:
    try:
        return json.loads((_moje(katalog) / f"{_id_ok(i)}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise e if isinstance(e, BladTrasy) else BladTrasy("Nie ma takiej trasy.") from e


def lista(katalog) -> list[dict]:
    w = []
    for p in _moje(katalog).glob("*.json"):
        try:
            t = json.loads(p.read_text(encoding="utf-8"))
            w.append({k: t[k] for k in ("id", "nazwa", "akt", "czas", "opis", "szkic")})
        except (OSError, ValueError, KeyError):
            continue
    return sorted(w, key=lambda t: -t["czas"])


def usun(katalog, i: str) -> dict:
    (_moje(katalog) / f"{_id_ok(i)}.json").unlink(missing_ok=True)
    return {"moje": lista(katalog)}


# ---------- szukanie miejsca ----------
def szukaj(tekst: str, blisko=None) -> list[dict]:
    from .wycieczki import wspolrzedne
    tekst = " ".join(str(tekst or "").split())[:200]
    if len(tekst) < 3:
        return []
    if p := wspolrzedne(tekst):
        return [{"nazwa": "Wskazane miejsce", "adres": f"{p[0]:.5f}, {p[1]:.5f}", "lat": p[0], "lon": p[1]}]
    q = {"format": "jsonv2", "limit": 6, "accept-language": "pl", "q": tekst}
    if blisko:
        q["viewbox"] = f"{blisko[1] - 1:.1f},{blisko[0] + 1:.1f},{blisko[1] + 1:.1f},{blisko[0] - 1:.1f}"
    try:
        r = json.loads(_http("https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode(q), limit=12))
        return [{"nazwa": x.get("name") or x["display_name"].split(",")[0], "adres": ", ".join(x["display_name"].split(", ")[1:4]), "lat": float(x["lat"]), "lon": float(x["lon"])} for x in r]
    except (OSError, ValueError, KeyError) as e:
        raise BladTrasy("Nie udało się wyszukać miejsca. Sprawdź internet albo wskaż start na mapie.") from e


def odpowiedz(katalog, sciezka: str, q: dict, dane: dict | None = None, telefon: bool = False, dom: bool = True):
    """Jedno wejście dla komputera i telefonu: zwraca słownik albo (bajty, typ, nazwa pliku)."""
    from . import garmin
    co = sciezka.removeprefix("/api/trasy").strip("/")
    try:
        if dane is None:
            if co == "":
                from .slady import _dom
                return {"aktywnosci": {k: {x: a[x] for x in ("nazwa", "od", "do", "km", "kmh", "pod")} for k, a in AKTYWNOSCI.items()}, "moje": lista(katalog), "dom": _dom(katalog) if dom else None,
                        "telefon": telefon, "usb": garmin.mozna_usb()}
            if co == "etap":
                return dict(ETAP)
            if co == "szukaj":
                return {"miejsca": szukaj(q.get("q", [""])[0], _para(q))}
            if co == "trasa":
                return wczytaj(katalog, q.get("id", [""])[0])
            if co == "plik":
                t = wczytaj(katalog, q.get("id", [""])[0])
                return garmin.plik(katalog, t, "gpx" if q.get("f", [""])[0] == "gpx" else "fit")
            return None
        if co == "zaproponuj":
            return zaproponuj(katalog, dane.get("akt", ""), *_p(dane["start"]), float(dane.get("km") or 5), int(dane.get("wariant") or 0) % 1000, bool(dane.get("powrot")), str(dane.get("gorki") or ""))
        if co == "odcinek":
            return odcinek(katalog, dane.get("akt", ""), _p(dane["a"]), _p(dane["b"]))
        if co == "profil":
            t = _sprawdz({**dane, "nazwa": "x"})
            return profil(katalog, linia_trasy(t), t["akt"], t["kmh"])
        if co == "zapisz":
            return zapisz(katalog, dane)
        if co == "usun":
            return usun(katalog, dane.get("id", ""))
        if co == "zegarek":
            return garmin.na_zegarek(katalog, wczytaj(katalog, dane.get("id", "")))
        return None
    except BladTrasy:
        ETAP["tekst"] = ""
        raise
    except (KeyError, TypeError, IndexError, ValueError) as e:
        LOG.warning("Wycieczki %s: %r", co, e)
        raise BladTrasy("Brakuje danych trasy. Odśwież stronę i spróbuj jeszcze raz.") from e


def _p(x) -> tuple[float, float]:
    la, lo = float(x[0]), float(x[1])
    if not (abs(la) <= 75 and abs(lo) <= 180):
        raise BladTrasy("Tego miejsca nie ma na mapie.")
    return la, lo


def _para(q):
    try:
        return float(q["lat"][0]), float(q["lon"][0])
    except (KeyError, ValueError, IndexError):
        return None
