"""Nazwy odwiedzonych miejsc na całym świecie, bez internetu: miejscowości z GeoNames (narzedzia/zbuduj_swiat.py), a na Maderze
i Majorce także punkty widokowe, zabytki i szlaki z danych tych wysp. W Polsce zostaje miejsca.etykieta()."""
from __future__ import annotations

import gzip
import json
import math
from functools import lru_cache
from pathlib import Path

from . import miejsca

DANE = Path(__file__).parent / "dane"
BLISKO_KM, OKOLICA_KM = 3.0, 60.0      # do 3 km: sama nazwa; dalej „okolice …”; ponad 60 km: brak (morze, pustynia)
MIEJSCE_M, SZLAK_M = 350, 120
MIASTO_KM, MIASTO_LUDZI = 7.0, 60_000  # dzielnica dużego miasta: „Santa Luzia, Funchal”


@lru_cache(maxsize=1)
def _siatka() -> dict:
    w: dict = {}
    with gzip.open(DANE / "swiat.tsv.gz", "rt", encoding="utf-8") as f:
        for linia in f:
            la, lo, kraj, nazwa, ludzi = linia.rstrip("\n").split("\t")
            lat, lon = float(la), float(lo)
            w.setdefault((math.floor(lat * 2), math.floor(lon * 2)), []).append((lat, lon, kraj, nazwa, int(ludzi or 0)))
    return w


@lru_cache(maxsize=1)
def _wyspy() -> tuple[list, dict]:
    """(miejsca wysp, kratka ok. 110 m → nazwa szlaku)."""
    from .wyspa import dekoduj, probkuj
    pkt, szlaki = [], {}
    for w in ("madera", "majorka"):
        for m in json.loads((DANE / "wyspy" / f"{w}-miejsca.json").read_text(encoding="utf-8")):
            if m.get("lat"):
                pkt.append((m["lat"], m["lon"], m["nazwa"]))
        d = json.loads((DANE / "wyspy" / f"{w}-szlaki.json").read_text(encoding="utf-8"))
        for s in d["pr"] + d["inne"]:
            if s.get("rodzaj") == "rower":   # trasa rowerowa biegnie zwykłą drogą: nie nazywa miejsc przy niej
                continue
            n = f"{s['ref']} {s['nazwa']}" if str(s.get("ref") or "").startswith("P") else s["nazwa"]
            n = n.split(" - ")[0]
            for linia in s["slad"]:
                for p in probkuj(dekoduj(linia), 60):
                    szlaki.setdefault((round(p[0] * 1000), round(p[1] * 1000)), (p, n))
    return pkt, szlaki


@lru_cache(maxsize=32768)
def _nazwa(lat: float, lon: float) -> tuple[str, str]:
    miasto = ""
    kraj = miejsca.najblizsze(lat, lon)[0]
    if kraj == "PL":
        e = miejsca.etykieta(lat, lon)
        return ("", "") if e.startswith("@") else (e, e)
    y, x = math.floor(lat * 2), math.floor(lon * 2)
    l = sorted(((miejsca._odl(lat, lon, m[0], m[1]), m) for i in (-1, 0, 1) for j in (-1, 0, 1) for m in _siatka().get((y + i, x + j), ())), key=lambda z: z[0])
    nazwa = ""
    if l and l[0][0] <= OKOLICA_KM:
        km, m = l[0]
        miasto = m[3]
        nazwa = miasto if km <= BLISKO_KM else f"okolice {miasto}"
        duze = max((z for z in l if z[0] <= MIASTO_KM and z[1][4] >= MIASTO_LUDZI and z[1][2] == m[2]), key=lambda z: z[1][4], default=None)
        if duze and duze[1][3] != miasto and duze[1][4] > 2 * m[4]:
            miasto = duze[1][3]
            nazwa = f"{m[3]}, {miasto}" if km <= BLISKO_KM else miasto
    pkt, szlaki = _wyspy()
    b = min(((miejsca._odl(lat, lon, a, o) * 1000, n) for a, o, n in pkt if abs(a - lat) < .01 and abs(o - lon) < .01), default=(1e9, ""))
    if b[0] <= MIEJSCE_M:
        return b[1], miasto
    ky, kx = round(lat * 1000), round(lon * 1000)
    s = min(((miejsca._odl(lat, lon, *v[0]) * 1000, v[1]) for i in (-1, 0, 1) for j in (-1, 0, 1) if (v := szlaki.get((ky + i, kx + j)))), default=(1e9, ""))
    return (s[1], miasto) if s[0] <= SZLAK_M else (nazwa, miasto)


def nazwa(lat: float, lon: float) -> tuple[str, str]:
    """(nazwa miejsca, miejscowość); puste, gdy w pobliżu nic nie ma."""
    return _nazwa(round(float(lat), 4), round(float(lon), 4))
