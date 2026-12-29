"""🌴 Dane dla aplikacji „Moja Madera” i „Moja Majorka” na Androida: wyprawy i ślady z Podróży, zdjęcia z GPS i miejsca z przewodnika PDF.

Telefon dostaje wyłącznie to, co leży na wybranej wyspie (OBSZARY), po PIN-ie i dopiero po włączeniu przełącznika
na komputerze. Przez most do domu (internet) dane wypraw i przewodnik nie wychodzą — patrz galeria.py.
Przewodnik (np. kupiony e-book Couple Away) czytany jest z pliku użytkownika i zostaje na jego komputerze; w kodzie
programu nie ma żadnej jego treści.
"""
from __future__ import annotations

import http.client
import json
import logging
import os
import re
import string
import threading
import time
import urllib.parse
from pathlib import Path

from . import plik_json, podroze

LOG = logging.getLogger("katalogator.madera")
OBSZARY = {"madera": (32.38, 33.15, -17.32, -16.22), "majorka": (39.10, 40.00, 2.28, 3.52)}   # lat od–do, lon od–do; Madera z Porto Santo
WERSJA = 1

_stan = {"trwa": False, "etap": "", "zrobione": 0, "wszystkie": 0, "komunikat": "", "blad": ""}
_blokada = threading.Lock()
_przerwij = threading.Event()


def na_wyspie(lat, lon, wyspa: str = "madera") -> bool:
    o = OBSZARY[wyspa]
    try:
        return o[0] <= float(lat) <= o[1] and o[2] <= float(lon) <= o[3]
    except (TypeError, ValueError):
        return False


def folder(katalog, wyspa: str = "madera") -> Path:
    return Path(katalog) / "podroze" / ("przewodnik" if wyspa == "madera" else f"przewodnik-{wyspa}")


# --- wyprawy i ślady ------------------------------------------------------------------------------------------------------
def _pkt(p):
    if isinstance(p, dict):
        return p.get("lat"), p.get("lon")
    return (p[0], p[1]) if isinstance(p, (list, tuple)) and len(p) >= 2 else (None, None)


def _slad(punkty, wyspa: str) -> list[list[float]]:
    return [[round(float(a), 5), round(float(b), 5)] for a, b in map(_pkt, punkty or []) if na_wyspie(a, b, wyspa)]


def _km(v) -> float:
    try:
        return round(float(v or 0), 2)
    except (TypeError, ValueError):
        return 0.0


def wyprawy(katalog, wyspa: str = "madera") -> dict:
    """Wyprawy na wyspę z zakładki Podróże: dni (km pieszo, marsze) i zapisane aktywności ze śladem."""
    from . import slady
    try:
        dane = json.loads((podroze.folder_danych(katalog) / "sample-trips.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        dane = []
    lista = dane.get("trips") if isinstance(dane, dict) else dane
    wynik, akt, byly = [], [], set()

    def dodaj(data, nazwa, typ, km, minuty, zrodlo, slad):
        klucz = (data, round(km, 1), nazwa)
        if len(slad) >= 2 and klucz not in byly:
            byly.add(klucz)
            akt.append({"data": data, "nazwa": nazwa or "Wędrówka", "typ": typ or "", "km": km, "min": minuty, "zrodlo": zrodlo, "slad": slad})

    for t in lista or []:
        if not isinstance(t, dict):
            continue
        dni, tu = [], False
        for d in t.get("days") or []:
            data, marsze = str(d.get("date") or "")[:10], []
            for e in d.get("events") or []:
                if na_wyspie(e.get("lat"), e.get("lon"), wyspa):
                    tu = True
                typ = str(e.get("activityType") or "")
                if "WALK" in typ or "HIK" in typ or "RUN" in typ:
                    a, b = _slad([e.get("startCoords")], wyspa), _slad([e.get("endCoords")], wyspa)
                    if a or b:
                        tu = True
                        marsze.append({"km": round(_km(e.get("distanceMeters")) / 1000, 2), "od": (a or b)[0], "do": (b or a)[0]})
            for m in d.get("mountainTracks") or []:
                s = _slad(m.get("polyline"), wyspa)
                if s:
                    tu = True
                    dodaj(data, m.get("name"), "Hike", _km(m.get("distanceKm")), int(_km(m.get("durationMin"))), "podróże", s)
            dni.append({"data": data, "km": _km(d.get("walkDistanceKm")), "marsze": marsze})
        try:
            pobrane = json.loads((podroze.folder_danych(katalog) / "slady" / (slady.nazwa_pliku(t.get("id")) + ".json")).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pobrane = {}
        for a in (pobrane.get("aktywnosci") or []) if isinstance(pobrane, dict) else []:
            s = _slad(a.get("pts"), wyspa)
            if s:
                tu = True
                dodaj(str(a.get("start") or "")[:10], a.get("nazwa"), a.get("typ"), _km(a.get("km")), 0, a.get("zrodlo") or "", s)
        if tu:
            wynik.append({"id": str(t.get("id")), "tytul": str(t.get("title") or ""), "od": str(t.get("startDate") or "")[:10],
                          "do": str(t.get("endDate") or "")[:10], "dni": dni})
    akt.sort(key=lambda a: a["data"], reverse=True)
    return {"wersja": WERSJA, "wyprawy": sorted(wynik, key=lambda t: t["od"], reverse=True), "aktywnosci": akt}


def zdjecia(g, wyspa: str = "madera") -> dict:
    """Zdjęcia i filmy z GPS na wyspie: [id, lat, lon, 1 = film, data]. Ukryte albumy pomija ten sam warunek co na mapie."""
    w, arg = g._warunek()
    db = g._db()
    try:
        return {"punkty": [[r[0], round(r[1], 5), round(r[2], 5), 1 if r[3] == "film" else 0, (r[4] or "")[:16]] for r in db.execute(
            f"""SELECT rowid, lat, lon, rodzaj, data FROM pliki WHERE rodzaj IN ('zdjecie','film')
                AND lat BETWEEN ? AND ? AND lon BETWEEN ? AND ? {w} ORDER BY data DESC""", [*OBSZARY[wyspa]] + arg)]}
    finally:
        db.close()


# --- przewodnik PDF -------------------------------------------------------------------------------------------------------
_MAPY = re.compile(r"https?://(?:maps\.app\.goo\.gl|goo\.gl/maps|(?:www\.|maps\.)?google\.[a-z.]+/maps)", re.I)
_NAGLOWEK = re.compile(r"((?:PÓŁNOCNY|POŁUDNIOWY|PÓŁNOC|POŁUDNIE|CENTRUM|CENTRALN\w+|WSCHÓD|ZACHÓD|PORTO SANTO|FUNCHAL)[A-ZĄĆĘŁŃÓŚŹŻ \-]*)?\s*✿\s*([A-ZĄĆĘŁŃÓŚŹŻ][A-ZĄĆĘŁŃÓŚŹŻ &,/\-]+)")
# kolejność ma znaczenie: pierwsze trafienie wygrywa
_KATEGORIE = [
    ("kawiarnie", r"kawiarni|kawiarn|cukierni|piekarni|pastelaria|padaria|caf[eé]|coffee|lodziarni"),
    ("restauracje", r"restaurac|restaurante|jedzeni|gdzie zje|gastronomi|taberna|tasca|churrasc|marisqueira|snack|poncha|\bbary?\b|\bbar\b"),
    ("levady", r"\blevadas?\b|\blewad"),
    ("veredy", r"\bvereda\b|caminho real|\bpr\s?\d"),
    ("miradouro", r"mirad[uo]+ro|punkt\w* widokow|widokow"),
    ("wodospady", r"cascata|wodospad|po[cç]o d|lagoa"),
    ("plaze", r"pla[zż]|praia|basen|piscina|k[aą]pieli|calhau"),
    ("noclegi", r"nocleg|hotel|apartament|quinta "),
    ("atrakcje", r"atrakcj|zwiedz|muze|ogr[oó]d|jardim|kolejk|telef[eé]rico|miast|zabyt|igreja|capela"),
]


_PUSTY_LINK = re.compile(r"(?:(?:otwórz|pokaż|zobacz|sprawdź)\b.*\b(?:map\w*|maps)|tutaj|link|map[ay]|google maps|klik|kliknij)\W*$", re.I)
_JEDZENIE = ("restauracje", "kawiarnie")


def kategoria(nazwa: str, dzial: str) -> str:
    """Najpierw nazwa miejsca (Levada…, Miradouro…), potem dział przewodnika."""
    for tekst in (nazwa, dzial):
        for k, wz in _KATEGORIE:
            if re.search(wz, tekst or "", re.I):
                if tekst is nazwa and k not in _JEDZENIE and dzial and kategoria("", dzial) in _JEDZENIE:
                    break       # restauracja w hotelu albo „przy lewadzie” to nadal restauracja
                return k
    return "szlaki" if re.search("szlak", dzial or "", re.I) else "inne"


def _czysc(t: str) -> str:
    t = re.sub(r"[\ufffe\u00ad\x02]", "", t.replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " "))
    t = re.sub(r"Licencja dla:\s*\S+", "", t)            # osobisty znak wodny nie trafia na telefon
    t = _NAGLOWEK.sub("", t)
    t = re.sub(r"(?m)^\s*(\d{1,3}|✿|🌿|Kliknij, by przejść do mapki.*)\s*$", "", t)
    t = re.sub(r"(\w)-\n(\w)", r"\1\2", t)
    t = re.sub(r"(?<![.!?:\n])[ \t]*\n(?=\S)", " ", re.sub(r"[ \t]+\n", "\n", t))   # koniec wiersza to nie koniec akapitu
    return re.sub(r"\n{2,}", "\n", re.sub(r"[ \t]+", " ", t)).strip()


def _linki(raw, doc, strona) -> list[tuple[str, tuple]]:
    import ctypes
    poz, link, wynik = ctypes.c_int(0), raw.FPDF_LINK(), []
    while raw.FPDFLink_Enumerate(strona, poz, link):
        a = raw.FPDFLink_GetAction(link)
        n = raw.FPDFAction_GetURIPath(doc, a, None, 0) if a else 0
        if not n:
            continue
        b, r = ctypes.create_string_buffer(n), raw.FS_RECTF()
        raw.FPDFAction_GetURIPath(doc, a, b, n)
        raw.FPDFLink_GetAnnotRect(link, r)
        wynik.append((b.value.decode("utf-8", "replace"), (min(r.left, r.right), min(r.top, r.bottom), max(r.left, r.right), max(r.top, r.bottom))))
    return wynik


def _tytul(tp, prost, wys) -> str:
    """Największy napis nad ikoną pinezki (strona tytułowa miejsca)."""
    linie: list[list] = []
    for i in range(tp.count_chars()):
        z = tp.get_text_range(i, 1)
        if not z.strip():
            if linie:
                linie[-1][3] += " "
            continue
        l, d, p, g = tp.get_charbox(i)
        if d < prost[3] - 4 or d > prost[3] + 260 or z in "✿€":
            continue
        if linie and abs(linie[-1][0] - d) < 9:
            linie[-1][3] += z
            linie[-1][1] = max(linie[-1][1], g - d)
        else:
            linie.append([d, g - d, l, z])
    linie = [x for x in linie if len(x[3].strip()) > 2 and "Licencja" not in x[3] and x[0] < wys - 32]   # bez nagłówka strony
    if not linie:
        return ""
    maks = max(x[1] for x in linie)
    duze = sorted((x for x in linie if x[1] >= maks * .8), key=lambda x: -x[0])
    return re.sub(r"\s+", " ", " ".join(x[3] for x in duze)).strip(" •")[:120]


def _znaki(raw, tp) -> list[tuple]:
    """Znaki strony w kolejności tekstu: (znak, czcionka, lewo, dół, prawo, góra)."""
    import ctypes
    wynik, nazwa = [], ctypes.create_string_buffer(200)
    for i in range(tp.count_chars()):
        z = tp.get_text_range(i, 1)
        nazwa.value = b""
        raw.FPDFText_GetFontInfo(tp, i, nazwa, 200, ctypes.c_int())
        wynik.append((z, nazwa.value.decode("utf-8", "replace"), *tp.get_charbox(i, loose=True)))
    return wynik


def _lista(znaki: list[tuple], ikony: list[tuple], szer: float) -> list[dict | None]:
    """Strony z lokalami i atrakcjami: nazwa obok małej pinezki (w barach pinezka jest po prawej), opis pod nazwą, a nad grupą
    pasek z miastem. Nazwy mają inną czcionkę niż opisy — po niej widać też, gdzie zaczyna się następne miejsce (także bez
    pinezki). Dla ikony bez nazwy obok (strona tytułowa szlaku) zwraca None."""
    widoczne = [z for z in znaki if z[0].strip()]
    ile: dict[str, int] = {}
    for z in widoczne:
        ile[z[1]] = ile.get(z[1], 0) + 1
    if not ile:
        return [None] * len(ikony)
    opisowa = max(ile, key=ile.get)
    wynik: list[dict | None] = []
    for _, r in ikony:
        l, d, p, g = r
        obok = [q for _, q in ikony if q is not r and abs(q[1] - d) < 6]
        pas = [z for z in znaki if d - 2 <= (z[3] + z[5]) / 2 <= g + 6 and z[1] != opisowa]
        if l > szer * .6 and not obok:
            pas = [z for z in pas if z[4] <= l + 2]
        else:
            pas = [z for z in pas if z[2] >= p - 2 and z[2] < min([q[0] for q in obok if q[0] > l], default=szer)]
        litery = [z for z in pas if z[0].isalnum()]
        if p - l >= 42 or not litery:
            wynik.append(None)
            continue
        duza = max(z[5] - z[3] for z in litery)
        nazwa = re.sub(r"\s+", " ", "".join(z[0] for z in pas if z[0] not in "€✿" and (not z[0].strip() or z[5] - z[3] > duza * .8) and ord(z[0]) < 0x2600)).strip()
        miejsce = re.sub(r"\s+", " ", "".join(z[0] for z in pas if z[5] - z[3] <= duza * .8 and z[0] not in "€✿")).strip()
        if nazwa.startswith("[") and wynik and wynik[-1]:   # drugi lokal tej samej firmy: „A Confeitaria [Madalenas] … [Barreiros]”
            nazwa = wynik[-1]["nazwa"].split(" (")[0] + " " + nazwa
        nazwa = re.sub(r"\[([^\]]*)\]", lambda m: "(" + m[1].replace(".", " ") + ")", nazwa)
        naglowki = [z for z in widoczne if z[1] != opisowa and z[0].isalpha() and duza * .8 < z[5] - z[3]]
        miasta = [z for z in naglowki if z[5] - z[3] > 26.5 and z[3] > g - 4]       # pasek z miastem bywa tylko nad pierwszym lokalem
        miasto = "".join(z[0] for z in znaki if miasta and z[1] != opisowa and z[5] - z[3] > 26.5 and abs(z[3] - min(m[3] for m in miasta)) < 4).strip()
        dol = max((z[5] for z in naglowki if z[5] < d + 8), default=20)              # następne miejsce albo następne miasto
        nazwowa, opis, wiersz, w_opisie, pop = litery[0][1], [], d, False, None
        for z in znaki:
            if not z[0].strip():
                if w_opisie:
                    opis.append(z[0])
                continue
            sr = (z[3] + z[5]) / 2
            w_opisie = z[1] not in (nazwowa, "Helvetica") and "Dingbats" not in z[1] and dol - 6 < sr < d   # kursywa i pogrubienie to też opis
            if w_opisie:
                if wiersz - sr > 48:      # duża przerwa: ramka z ciekawostką, już nie opis tego miejsca
                    break
                wiersz = min(wiersz, sr)
                if pop and opis[-1].strip() and abs(pop[3] - z[3]) < 3 and z[2] - pop[4] > 1.6:
                    opis.append(" ")      # w tekście strony brakuje czasem spacji, widać ją po odstępie
                opis.append(z[0])
                pop = z
        wynik.append({"nazwa": nazwa[:1].upper() + nazwa[1:120], "opis": _czysc("".join(opis))[:2500], "miejscowosc": miejsce, "miasto": miasto, "ceny": min(3, sum(z[0] == "€" for z in pas))})
    return wynik


def _liczby(t: str) -> dict:
    w = {}
    if m := re.search(r"(\d+(?:[,.]\d+)?(?:\s*[-–]\s*\d+(?:[,.]\d+)?)?)\s*(godz|min)", t):
        w["czas"] = f"{m[1]} {m[2]}."
    if m := re.search(r"(\d+(?:[,.]\d+)?)\s*km\b", t):
        w["km"] = float(m[1].replace(",", "."))
    if m := re.search(r"\bkm\s+(\d{1,4})\s*m\b", t):
        w["podejscie"] = int(m[1])
    return w


def odczytaj(plik, postep=None, obrazy: Path | None = None) -> list[dict]:
    """PDF → miejsca: strona tytułowa z ikoną mapy = pełny wpis (z kolejnymi stronami opisu), link w tekście = wzmianka."""
    import pypdfium2
    import pypdfium2.raw as raw
    doc, wynik, wpis = pypdfium2.PdfDocument(str(plik)), [], None
    region = dzial = miasto = ""
    try:
        n = len(doc)
        for nr in range(n):
            if _przerwij.is_set():
                raise InterruptedError
            if postep:
                postep(nr, n)
            strona = doc[nr]
            tp = strona.get_textpage()
            surowy = tp.get_text_range()
            calosc = re.sub(r"(?:-|\ufffe|\u00ad|\x02)\s*\r?\n?", "", surowy)
            szer = strona.get_width()
            if m := _NAGLOWEK.search(surowy):
                nowy = m[2].strip()
                if nowy != dzial:
                    wpis = wpis if wpis and wpis["_nowy"] else None
                if nowy != dzial:
                    miasto = ""
                region, dzial = (m[1] or (region if nowy == dzial else "")).strip().capitalize(), nowy
                if wpis and wpis["_nowy"]:
                    wpis.update(region=region, dzial=dzial, _nowy=False)
            linki = [(u, r) for u, r in _linki(raw, doc, strona) if _MAPY.match(u)]
            ikony = [(u, r) for u, r in linki if r[2] - r[0] >= 25 and r[3] - r[1] >= 25 and r[2] - r[0] < 1.8 * (r[3] - r[1])]
            nowe = []
            ikony.sort(key=lambda x: (-round(x[1][1] / 6), x[1][0]))        # od góry strony
            lista = _lista(_znaki(raw, tp), ikony, szer) if ikony else []
            for (u, r), z in zip(ikony, lista):
                if z:
                    miasto = _nazwa_wlasna(z["miasto"]) or miasto
                    nowe.append({"nazwa": z["nazwa"], "url": u, "region": _nazwa_wlasna(z["miejscowosc"]) or miasto or region, "dzial": dzial, "strony": [nr + 1],
                                 "opis": z["opis"], "glowne": True, "_nowy": False, "_pewna": True, **({"ceny": z["ceny"]} if z["ceny"] else {})})
                    continue
                nazwa = _tytul(tp, r, strona.get_height())
                if nazwa:
                    opis = ""
                    if _zdanie(nazwa):   # przy pinezce nie ma tytułu, tylko opis lokalu: tekst nad tą ikoną (stamtąd wzięła się „nazwa”), do następnej wyżej
                        wyzej = [q[1] - 2 for _, q in ikony if q[1] > r[3]]
                        opis = _czysc(tp.get_text_bounded(0, r[1] - 12, szer, min(wyzej, default=r[3] + 260)))[:1500]
                    nowe.append({"nazwa": nazwa, "url": u, "region": region, "dzial": dzial, "strony": [nr + 1], "opis": opis,
                                 "glowne": True, "_nowy": True, **_liczby(surowy)})
            if nowe:
                wpis = nowe[-1] if not nowe[-1].get("_pewna") else None      # opis lokalu mieści się na jego stronie
                wynik += nowe
            elif wpis and len(wpis["strony"]) < 8:
                wpis["strony"].append(nr + 1)
                wpis["opis"] = (wpis["opis"] + "\n\n" + _czysc(surowy)).strip()
            tekstowe: dict[str, list] = {}
            for u, r in linki:
                if (u, r) not in ikony:
                    tekstowe.setdefault(u, []).append(r)
            for u, rr in tekstowe.items():
                rr.sort(key=lambda r: -r[3])
                nazwa = ""
                for r in rr:   # link złamany na dwie linie: „Casca-” + „ta do Rabo” sklejamy bez spacji
                    kawalek = re.sub(r"\s+", " ", tp.get_text_bounded(r[0] - 1, r[1], r[2] + 1, r[3])).strip()
                    ciag = re.sub(r"[-\ufffe\u00ad\x02]+$", "", nazwa)
                    slowo = kawalek.split(" ")[0]
                    sklej = nazwa != ciag or (nazwa and slowo and (ciag.split(" ")[-1] + slowo) in calosc)
                    nazwa = ciag + ("" if sklej or not nazwa else " ") + kawalek
                nazwa = re.sub(r"[\ufffe\u00ad\x02]", "", nazwa).strip(" .,;:()")
                if len(nazwa) < 3 or _PUSTY_LINK.match(nazwa):      # „Otwórz w Google Maps ↗”: nazwa miejsca bywa w samym adresie
                    nazwa = nazwa_z_adresu(u)
                    if not nazwa:
                        continue
                gora, dol = rr[0][3] + 12, max(0, rr[-1][1] - 110)
                lokal = next((n for n, (_, q) in reversed(list(zip(nowe, ikony))) if n.get("_pewna") and q[1] > rr[0][3]), None) if len(nowe) == len(ikony) else None
                if lokal:    # link w opisie lokalu, np. kolejne kawiarnie tej samej sieci
                    wynik.append({**lokal, "nazwa": f"{lokal['nazwa']} – {nazwa}", "url": u, "glowne": False})
                    continue
                wynik.append({"nazwa": nazwa[0].upper() + nazwa[1:], "url": u, "region": region, "dzial": dzial, "strony": [nr + 1],
                              "opis": _czysc(tp.get_text_bounded(0, dol, szer, gora))[:700], "glowne": False, "_nowy": False})
            if obrazy and (nowe or tekstowe or (wpis and wpis["strony"][-1] == nr + 1)):
                cel = obrazy / f"{nr + 1}.jpg"
                if not cel.is_file():
                    cel.parent.mkdir(parents=True, exist_ok=True)
                    tmp = cel.with_suffix(".tmp")
                    strona.render(scale=1000 / szer).to_pil().convert("RGB").save(tmp, "JPEG", quality=80)
                    os.replace(tmp, cel)
            tp.close()
            strona.close()
    finally:
        doc.close()
    # to samo miejsce bywa linkowane wiele razy: zostaje wpis główny, a wzmianki dokładają tylko strony
    po_url: dict[str, dict] = {}
    for w in sorted(wynik, key=lambda w: not w["glowne"]):
        stary = po_url.get(w["url"])
        if stary:
            if not stary["glowne"]:
                stary["strony"] = sorted(set(stary["strony"] + w["strony"]))
            continue
        w.pop("_nowy")
        w["kategoria"] = kategoria(w["nazwa"], w["dzial"])
        po_url[w["url"]] = w
    return list(po_url.values())


def wsp_z_adresu(url: str) -> tuple[float, float] | None:
    u = urllib.parse.unquote(url or "")
    for wz in (r"!3d(-?\d+\.\d+)!4d(-?\d+\.\d+)", r"[?&](?:q|query|destination|ll|daddr)=(?:loc:)?(-?\d+\.\d+),\s*\+?(-?\d+\.\d+)",
               r"/(?:place|search|dir/)/?(-?\d+\.\d+),\+?(-?\d+\.\d+)", r"@(-?\d+\.\d+),(-?\d+\.\d+)"):
        for m in reversed(re.findall(wz, u)):
            if any(na_wyspie(*m, w) for w in OBSZARY):
                return round(float(m[0]), 6), round(float(m[1]), 6)
    return None


def nazwa_z_adresu(url: str) -> str:
    """Nazwa miejsca z pełnego adresu Google Maps: …/maps/place/<nazwa>/… albo ?q=<nazwa>, <adres>."""
    p = urllib.parse.urlsplit(url or "")
    m = re.search(r"/maps/place/([^/@?]+)", p.path)
    n = urllib.parse.unquote_plus(m[1]) if m else next((v[0] for k in ("q", "query") if (v := urllib.parse.parse_qs(p.query).get(k))), "").split(",")[0]
    n = re.sub(r"\s+", " ", n).strip()
    return "" if len(n) < 3 or re.match(r"(?:loc:)?[-\d.,°'\"\s+NSEW]+$", n) else n[:90]


_W_ZDANIU = re.compile(r"\w{3,}[.!?…]\s+\S|\b(?:jest|są|się|który|która|które|gdzie|warto|można|polecamy|znajdziecie|menu|euro)\b", re.I)


def _nazwa_wlasna(t: str) -> str:
    """„MADALENA DO MAR” → „Madalena do Mar”; działy („BARY”, „PUBY”) to nie miasta."""
    if re.fullmatch(r"(?i)(?:bary?|puby?|kluby?|restauracje|kawiarnie|inne|pozosta\w+)(?: i \w+)?", t.strip()):
        return ""
    return re.sub(r"\b(D[aeo]s?|E)\b(?!^)", lambda m: m[1].lower(), " ".join(w.capitalize() for w in t.split()))


def _zdanie(nazwa: str) -> bool:
    """Kawałek opisu, a nie nazwa miejsca („10 euro. W menu jest…”)."""
    return len(nazwa) > 90 or bool(_W_ZDANIU.search(nazwa)) or len(nazwa.split()) > 9 or nazwa[:1].islower() or nazwa.rstrip().endswith((",", "!")) \
        or bool(re.match(r"(?:W tym miejscu|Sprawdź|Tutaj|Stąd|Drugie miejsce)\b", nazwa))


_RODZAJE = {"levady": "Lewada", "veredy": "Szlak", "miradouro": "Punkt widokowy", "wodospady": "Wodospad", "plaze": "Plaża", "kawiarnie": "Kawiarnia",
            "restauracje": "Restauracja", "atrakcje": "Atrakcja", "noclegi": "Nocleg", "szlaki": "Szlak"}
_ADRES = re.compile(r"(?:Rua|R\.|Estrada|Estr\.|Caminho|Avenida|Av\.|Largo|Travessa|Beco|ER\s?\d|VE\s?\d)\b.*\d|\d{4}-\d{3}", re.I)


def _nazwa_z_mapy(m: dict) -> bool:
    """Czy pytać Mapy Google o nazwę: zamiast nazwy jest zdanie albo to lokal (tam układ strony bywa różny)."""
    return _zdanie(m["nazwa"]) or (not m.get("_pewna") and kategoria("", m["dzial"]) in _JEDZENIE)


def _dozwolony(host: str) -> bool:
    return host in ("goo.gl", "maps.app.goo.gl") or bool(re.fullmatch(r"(?:[a-z]+\.)?google\.(?:com|pl|pt)", host))


def _naglowek_przekierowania(url: str) -> tuple[str, str]:
    """→ (adres następny albo „”, początek treści). Łączy się wyłącznie z adresami map Google."""
    p = urllib.parse.urlsplit(url)
    if p.scheme != "https" or not _dozwolony(p.hostname or ""):
        return "", ""
    c = http.client.HTTPSConnection(p.hostname, timeout=15)
    try:
        c.request("GET", (p.path or "/") + ("?" + p.query if p.query else ""), headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "pl"})
        r = c.getresponse()
        dalej = r.getheader("Location") or ""
        return urllib.parse.urljoin(url, dalej) if dalej else "", "" if dalej else r.read(300_000).decode("utf-8", "replace")
    finally:
        c.close()


def wspolrzedne(url: str, pobierz=_naglowek_przekierowania, nazwy: list | None = None) -> tuple[float, float] | None:
    """Krótki link Google Maps → współrzędne (z adresu, na który przekierowuje); nazwy: tu trafia nazwa miejsca."""
    url = url.replace("http://", "https://", 1)
    for _ in range(6):
        if nazwy is not None and (n := nazwa_z_adresu(url)):
            nazwy[:] = [n]
        if w := wsp_z_adresu(url):
            return w
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        if "continue" in q:   # strona zgody na ciasteczka: właściwy adres jest w parametrze
            url = q["continue"][0]
            continue
        dalej, tresc = pobierz(url)
        if not dalej:
            for m in re.findall(r"(3[23]\.\d{4,})(?:,|%2C)\s*(-1[67]\.\d{4,})", tresc):
                if any(na_wyspie(*m, w) for w in OBSZARY):
                    return round(float(m[0]), 6), round(float(m[1]), 6)
            return None
        url = dalej
    return None


def podpowiedz() -> str:
    """Plik przewodnika w typowych miejscach: Pobrane, Pulpit, Dokumenty, Dysk Google."""
    dom = Path.home()
    miejsca = [dom / "Downloads", dom / "Desktop", dom / "Documents", dom / "Pobrane"]
    if os.name == "nt":
        miejsca += [Path(f"{l}:\\") / n for l in string.ascii_uppercase[6:] for n in ("Mój dysk", "My Drive") if os.path.isdir(f"{l}:\\{n}")]
    for m in miejsca:
        try:
            for p in sorted(m.glob("*.pdf")):
                if re.search(r"couple.?away", p.name, re.I):
                    return str(p)
        except OSError:
            continue
    return ""


def _praca(katalog, plik: Path, wyspa: str = "madera") -> None:
    f = folder(katalog, wyspa)
    try:
        def postep(i, n):
            _stan.update(etap="Czytanie przewodnika", zrobione=i, wszystkie=n)
        if (f / "zrodlo.json").is_file():
            stare = plik_json.czytaj(f / "zrodlo.json") or {}
            if stare.get("rozmiar") != plik.stat().st_size:   # inne wydanie przewodnika — strony od nowa
                for p in (f / "strony").glob("*.jpg"):
                    p.unlink()
        miejsca = odczytaj(plik, postep, f / "strony")
        if not miejsca:
            raise ValueError("W tym pliku nie ma linków do Google Maps — to na pewno przewodnik?")
        pamiec = plik_json.czytaj(f / "wspolrzedne.json") or {}
        nazwy = plik_json.czytaj(f / "nazwy.json") or {}
        for i, m in enumerate(miejsca):
            if _przerwij.is_set():
                raise InterruptedError
            _stan.update(etap="Ustalanie położenia miejsc", zrobione=i, wszystkie=len(miejsca))
            zla = not m.get("_pewna") and _zdanie(m["nazwa"])
            if m["url"] not in pamiec or (_nazwa_z_mapy(m) and m["url"] not in nazwy):
                try:
                    zn: list = []
                    if w := wspolrzedne(m["url"], nazwy=zn):
                        pamiec[m["url"]] = list(w)
                    nazwy[m["url"]] = zn[0] if zn else ""
                except (OSError, http.client.HTTPException) as e:
                    LOG.info("Położenie nieustalone (%s): %s", m["nazwa"], e)
                if i % 20 == 0:
                    plik_json.zapisz(f / "wspolrzedne.json", pamiec)
                    plik_json.zapisz(f / "nazwy.json", nazwy)
                time.sleep(0.15)
            z_mapy = nazwy.get(m["url"]) or ""
            if z_mapy and _nazwa_z_mapy(m) and (zla or not _ADRES.match(z_mapy)):
                m["nazwa"] = z_mapy
                m["kategoria"] = kategoria(m["nazwa"], m["dzial"])
            elif zla:   # Mapy też nie znają nazwy (sam punkt): rodzaj miejsca i strona zamiast urwanego zdania
                m["nazwa"] = _RODZAJE.get(m["kategoria"], "Miejsce") + (f" (str. {m['strony'][0]})" if m.get("strony") else "")
            if m["url"] in pamiec:
                m["lat"], m["lon"] = pamiec[m["url"]]
            m["id"] = i + 1
            m.pop("_pewna", None)
        plik_json.zapisz(f / "wspolrzedne.json", pamiec)
        plik_json.zapisz(f / "nazwy.json", nazwy)
        plik_json.zapisz(f / "miejsca.json", {"wersja": WERSJA, "czas": time.strftime("%Y-%m-%d %H:%M:%S"), "miejsca": miejsca})
        plik_json.zapisz(f / "zrodlo.json", {"plik": str(plik), "rozmiar": plik.stat().st_size})
        z = sum("lat" in m for m in miejsca)
        _stan.update(komunikat=f"Gotowe: {len(miejsca)} miejsc, z położeniem na mapie: {z}.", blad="")
    except InterruptedError:
        _stan.update(komunikat="Przerwano — odczytane położenia zostają zapamiętane.")
    except Exception as e:  # noqa: BLE001 — komunikat dla użytkownika zamiast cichego końca wątku
        LOG.exception("Import przewodnika")
        _stan.update(blad=f"Nie udało się odczytać przewodnika: {e}")
    finally:
        _stan.update(trwa=False, etap="")


def importuj(katalog, plik: str, wyspa: str = "madera") -> dict:
    p = Path(str(plik or "").strip().strip('"'))
    if wyspa not in OBSZARY:
        return {"blad": "Nieznana wyspa."}
    if p.suffix.lower() != ".pdf" or not p.is_file():
        return {"blad": "Wskaż plik PDF z przewodnikiem."}
    try:
        import pypdfium2  # noqa: F401
    except ImportError:
        return {"blad": "Ta wersja programu nie ma modułu do czytania PDF — zainstaluj aktualizację."}
    with _blokada:
        if _stan["trwa"]:
            return {"blad": "Przewodnik jest właśnie wczytywany."}
        _stan.update(trwa=True, etap="Start", zrobione=0, wszystkie=0, komunikat="", blad="")
        _przerwij.clear()
    threading.Thread(target=_praca, args=(katalog, p, wyspa), daemon=True).start()
    return {"ok": True}


def przerwij() -> None:
    _przerwij.set()


def miejsca(katalog, wyspa: str = "madera") -> dict:
    return plik_json.czytaj(folder(katalog, wyspa) / "miejsca.json") or {"wersja": WERSJA, "czas": "", "miejsca": []}


def stan(katalog) -> dict:
    m = miejsca(katalog)
    return {**_stan, "miejsca": len(m["miejsca"]), "na_mapie": sum("lat" in x for x in m["miejsca"]), "czas": m["czas"],
            "plik": (plik_json.czytaj(folder(katalog) / "zrodlo.json") or {}).get("plik", ""), "podpowiedz": podpowiedz(),
            "wyspy": {w: {"miejsca": len(x["miejsca"]), "na_mapie": sum("lat" in y for y in x["miejsca"]), "czas": x["czas"],
                          "plik": (plik_json.czytaj(folder(katalog, w) / "zrodlo.json") or {}).get("plik", "")}
                      for w in OBSZARY for x in [miejsca(katalog, w)]}}


# --- odpowiedzi dla telefonu ----------------------------------------------------------------------------------------------
def odpowiedz(katalog, g, sciezka: str, q: dict):
    """/api/g/madera/… → (treść, typ) albo None."""
    co = sciezka.rsplit("/", 1)[1]
    wyspa = (q.get("wyspa") or ["madera"])[0]   # starsza Moja Madera nie podaje wyspy
    if wyspa not in OBSZARY:
        return None
    if co == "stan":   # wspólne oznaczenia szlaków i plan dnia (wyspa.py)
        from . import wyspa as w
        return w.wspolny(katalog, wyspa), None
    if co == "wyprawy":
        return wyprawy(katalog, wyspa), None
    if co == "zdjecia":
        return zdjecia(g, wyspa), None
    if co == "przewodnik":
        return miejsca(katalog, wyspa), None
    if co == "strona":
        nr = (q.get("nr") or [""])[0]
        if not re.fullmatch(r"\d{1,4}", nr):
            return None
        try:
            return (folder(katalog, wyspa) / "strony" / f"{int(nr)}.jpg").read_bytes(), "image/jpeg"
        except OSError:
            return None
    return None
