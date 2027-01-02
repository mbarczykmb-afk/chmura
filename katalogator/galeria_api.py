"""Odpowiedzi na zapytania /api/g/… (okno programu, telefon i iPad)."""

from __future__ import annotations

import os
import re
import secrets
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import TYPE_CHECKING

from . import autorzy
from .galeria_pliki import _ZIPY
from .galeria_wspolne import _FILTR, _LISTY

if TYPE_CHECKING:
    from .galeria import Galeria


def wyslij_strumien(h: BaseHTTPRequestHandler, sciezka: str | None) -> None:
    """Film z obsługą zakresów (Range) — przeglądarka czyta tylko potrzebny fragment."""
    if not sciezka or not os.path.isfile(sciezka):
        h.send_response(HTTPStatus.NOT_FOUND)
        h.send_header("Content-Length", "0")
        h.end_headers()
        return
    rozm = os.path.getsize(sciezka)
    typ = {".mp4": "video/mp4", ".m4v": "video/mp4", ".mov": "video/mp4", ".3gp": "video/3gpp",
           ".webm": "video/webm", ".mkv": "video/webm"}.get(Path(sciezka).suffix.lower(), "application/octet-stream")
    start, koniec = 0, rozm - 1
    m = re.match(r"bytes=(\d*)-(\d*)", h.headers.get("Range", ""))
    if m and (m.group(1) or m.group(2)):
        if m.group(1):
            start = int(m.group(1))
            koniec = min(int(m.group(2)) if m.group(2) else rozm - 1, rozm - 1)
        else:
            start = max(0, rozm - int(m.group(2)))
        if start > koniec:
            h.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
            h.send_header("Content-Range", f"bytes */{rozm}")
            h.end_headers()
            return
        h.send_response(HTTPStatus.PARTIAL_CONTENT)
        h.send_header("Content-Range", f"bytes {start}-{koniec}/{rozm}")
    else:
        h.send_response(HTTPStatus.OK)
    h.send_header("Content-Type", typ)
    h.send_header("Accept-Ranges", "bytes")
    h.send_header("Content-Length", str(koniec - start + 1))
    h.end_headers()
    try:
        with open(sciezka, "rb") as f:
            f.seek(start)
            zostalo = koniec - start + 1
            while zostalo > 0:
                k = f.read(min(1 << 20, zostalo))
                if not k:
                    break
                h.wfile.write(k)
                zostalo -= len(k)
    except (ConnectionError, OSError):
        pass  # przeglądarka przerwała pobieranie (np. przewinięcie) — to normalne


def zip_klucz(ids: list[int]) -> dict:
    teraz = time.time()
    for k in [k for k, (t, _) in _ZIPY.items() if teraz - t > 3600]:
        _ZIPY.pop(k, None)
    k = secrets.token_urlsafe(12)
    _ZIPY[k] = (teraz, [int(i) for i in ids][:5000])
    return {"klucz": k, "n": len(_ZIPY[k][1])}


def wyslij_zip(h: BaseHTTPRequestHandler, sciezki: list[str], nazwa: str) -> None:
    """ZIP pakowany w locie (bez kompresji — zdjęcia i filmy są już skompresowane), od razu do przeglądarki."""
    import zipfile
    from urllib.parse import quote
    if not sciezki:
        h.send_response(HTTPStatus.NOT_FOUND)
        h.send_header("Content-Length", "0")
        h.end_headers()
        return
    nazwa = re.sub(r'[\\/:*?"<>|]+', "_", nazwa).strip() or "Zdjecia"
    h.send_response(HTTPStatus.OK)
    h.send_header("Content-Type", "application/zip")
    h.send_header("Content-Disposition", f"attachment; filename=\"zdjecia.zip\"; filename*=UTF-8''{quote(nazwa + '.zip')}")
    h.send_header("Cache-Control", "no-store")
    h.send_header("Connection", "close")
    h.end_headers()
    h.close_connection = True
    uzyte: set[str] = set()
    try:
        with zipfile.ZipFile(h.wfile, "w", zipfile.ZIP_STORED, allowZip64=True) as z:
            for sc in sciezki:
                if not os.path.isfile(sc):
                    continue
                rdzen, rozsz = os.path.splitext(os.path.basename(sc))
                n, i = rdzen + rozsz, 2
                while n.lower() in uzyte:
                    n, i = f"{rdzen} ({i}){rozsz}", i + 1
                uzyte.add(n.lower())
                try:
                    z.write(sc, n)
                except OSError:
                    continue
    except (ConnectionError, OSError, ValueError):
        pass  # pobieranie przerwane w przeglądarce


def obsluz_api(g: Galeria, sciezka: str, q: dict, okno: bool = False):
    """/api/g/… -> (treść, typ) albo („film”, ścieżka) albo None, gdy to nie ścieżka galerii.
    `okno` — zapytanie z okna programu na komputerze (tam widać ukryte albumy); telefon/serwer 24/7 — nie."""
    _FILTR.okno = okno
    r = q.get("r", [""])[0]
    # filtr tylko dla list (oś czasu, mapa, szukanie…) — pojedynczy plik, miniatura, film zawsze bez filtra
    _FILTR.rodzaj = r if r in ("zdjecie", "film", "dokument") and sciezka in _LISTY else ""
    kol = q.get("kol", [""])[0]
    _FILTR.kolejnosc = kol if kol in ("nowe", "stare") and sciezka in _LISTY else ""
    ap = q["ap"][0][:120] if "ap" in q and (sciezka in _LISTY or sciezka == "/api/g/aparaty") else None
    _FILTR.aparat = "" if ap == "~" else ap  # „~” = zdjęcia bez nazwy aparatu (puste parametry giną po drodze)
    _FILTR.autor = q.get("aut", [""])[0][:60] if sciezka in _LISTY or sciezka == "/api/g/aparaty" else ""
    _FILTR.pora = q.get("pora", [""])[0] if sciezka in _LISTY or sciezka == "/api/g/aparaty" else ""
    def i(k, d=0):
        try:
            return int(q.get(k, [d])[0])
        except (TypeError, ValueError):
            return d
    def obszar():
        try:
            o = tuple(float(q[k][0]) for k in ("lat1", "lat2", "lon1", "lon2"))
            return o if all(abs(x) <= 360 for x in o) else None
        except (KeyError, ValueError, IndexError):
            return None
    if sciezka == "/api/g/lata":
        return g.lata(obszar()), None
    if sciezka == "/api/g/pliki":
        return g.pliki(q.get("rok", [""])[0], i("miesiac") or None, i("od"), min(i("ile", 200), 500), obszar()), None
    if sciezka == "/api/g/szukaj":
        return g.szukaj(q.get("q", [""])[0][:200], i("od"), min(i("ile", 200), 500)), None
    if sciezka == "/api/g/miejsce":  # wyszukiwarka miejscowości do ustawiania lokalizacji (bez internetu: Polska)
        from . import miejsca
        w = miejsca.szukaj_miejsca(q.get("q", [""])[0][:100])
        return {"miejsca": [{"nazwa": n, "lat": la, "lon": lo} for la, lo, n in (w or {}).get("pl", [])[:8]]}, None
    if sciezka == "/api/g/znane-miejsca":
        return g.znane_miejsca(min(i("ile", 60), 300)), None
    if sciezka == "/api/g/to-samo-miejsce":
        try:
            la, lo = float(q.get("lat", [""])[0]), float(q.get("lon", [""])[0])
        except ValueError:
            return {"blad": "Nieprawidłowe współrzędne."}, None
        return g.to_samo_miejsce(la, lo, i("pr", 300)), None
    if sciezka == "/api/g/tego-dnia":
        return g.tego_dnia(q.get("md", [""])[0], i("dni")), None
    if sciezka == "/api/g/albumy":
        return g.albumy(), None
    if sciezka == "/api/g/po-skanie":
        return g.po_skanie(q.get("kat", [""])[0], i("od"), min(i("ile", 200), 500)), None
    if sciezka == "/api/g/raw":
        return g.raw(i("od"), min(i("ile", 200), 500)), None
    if sciezka == "/api/g/kolekcja":
        return g.kolekcja(q.get("typ", [""])[0], i("album"), i("od"), min(i("ile", 200), 500), q.get("kat", [""])[0]), None
    if sciezka == "/api/g/mapa":
        return g.mapa(), None
    if sciezka in ("/api/g/zjadacze", "/api/g/podsumowanie", "/api/g/zadanie", "/api/g/film-probka", "/api/g/film-gotowy"):
        from . import dodatki
        if sciezka == "/api/g/zjadacze":
            return dodatki.zjadacze(g), None
        if sciezka == "/api/g/podsumowanie":   # wyprawy tylko w oknie programu — z telefonu wymagają osobnej zgody
            return dodatki.podsumowanie(g, q.get("m", [""])[0], okno), None
        if sciezka == "/api/g/zadanie":
            return dodatki.zadanie(), None
        if sciezka == "/api/g/film-gotowy":
            return "film", dodatki.gotowy(q.get("k", [""])[0])
        return "film", dodatki.probka_sciezka(g, i("id"), q.get("j", [""])[0])
    if sciezka == "/api/g/serie":
        return g.serie(i("od"), min(i("ile", 120), 500)), None
    if sciezka == "/api/g/tagi":
        return {"tagi": g.tagi_wszystkie()}, None
    if sciezka == "/api/g/tresc":   # 🧠 wyszukiwanie po treści — stan modelu i indeksu
        from . import tresc
        return tresc.stan(g), None
    if sciezka in ("/api/g/gps", "/api/g/gps/grupy"):   # 📍 zdjęcia bez GPS — propozycje (bez_gps.py); tylko w oknie programu
        from . import bez_gps
        if not okno:
            return {"blad": "Propozycje lokalizacji są dostępne tylko na komputerze."}, None
        if sciezka == "/api/g/gps":
            return bez_gps.stan(g), None
        return bez_gps.grupy(g, i("od"), min(i("ile", 40), 200), q.get("typ", [""])[0]), None
    if sciezka == "/api/g/seria":
        return g.seria(i("id")), None
    if sciezka == "/api/g/ostrosc":
        return g.ostrosc([int(x) for x in q.get("ids", [""])[0].split(",") if x.isdigit()]), None
    if sciezka == "/api/g/autorzy":
        return autorzy.stan_dla(g, okno and bool(q.get("ustawienia"))), None
    if sciezka == "/api/g/aparaty":
        return g.aparaty(), None
    if sciezka == "/api/g/foldery":
        return g.foldery(), None
    if sciezka == "/api/g/folder":
        return g.folder(q.get("f", [""])[0], bool(i("pod")), i("od"), min(i("ile", 200), 500)), None
    if sciezka in ("/api/g/osoby", "/api/g/twarz", "/api/g/twarze-pliku", "/api/g/osoba", "/api/g/osoba-twarze"):
        from . import twarze
        if sciezka == "/api/g/osoby" and q.get("obcy"):
            return {"obcy": twarze.obcy(g)}, None
        if sciezka == "/api/g/osoby" and q.get("stan"):
            return twarze.postep(g), None
        if sciezka == "/api/g/osoby":
            twarze.policz_na_wprost(g)
            return {**twarze.osoby(g, bool(q.get("wszystkie"))), **({} if q.get("bez_par") else {"pary": twarze.propozycje(g)})}, None
        if sciezka == "/api/g/twarz":
            return twarze.miniatura_twarzy(g, i("id")), "image/jpeg"
        if sciezka == "/api/g/twarze-pliku":
            return twarze.twarze_pliku(g, i("id")), None
        if sciezka == "/api/g/osoba-twarze":   # „Nie wiem, pokaż zdjęcia” przy „Czy to ta sama osoba?”
            return (twarze.twarze_do_wyboru(g, i("id"), i("od")) if q.get("wybor") else twarze.twarze_osoby(g, i("id"), i("twarz"))), None
        return g.osoba(i("id"), i("od"), min(i("ile", 200), 500)), None
    if sciezka == "/api/g/plik":
        return g.plik(i("id")) or {"blad": "nie ma takiego pliku"}, None
    if sciezka == "/api/g/wlasciwosci":
        return g.wlasciwosci(i("id")), None
    if sciezka == "/api/g/miniatura":
        return g.miniatura(i("id"), bool(q.get("srednia"))), "image/jpeg"
    if sciezka == "/api/g/do-wyslania":   # 📤 komunikator, e-mail: mniejsza kopia albo oryginał
        r = g._wiersz(i("id"))
        if r and (i("oryg") or r["rodzaj"] == "film"):
            return "film", r["sciezka"]
        return g.do_wyslania(i("id")), "image/jpeg"
    if sciezka == "/api/g/podglad":
        return g.podglad(i("id")), "image/jpeg"
    if sciezka == "/api/g/film":
        return "film", g.sciezka(i("id"), "film")
    if sciezka == "/api/g/zip":
        if i("album"):
            return "zip", g.pliki_zip(album=i("album")), g.nazwa_albumu(i("album"))
        _, ids = _ZIPY.get(q.get("k", [""])[0], (0, []))
        return "zip", g.pliki_zip(ids), f"Zdjęcia ({len(ids)})"
    if sciezka == "/api/g/film-hls":  # to samo dla iPada / iPhone'a: lista kawałków i kawałki
        from urllib.parse import urlencode

        from . import filmy
        sc = g.sciezka(i("id"), "film")
        if "nr" in q:
            return filmy.hls_kawalek(sc, i("nr")), "video/mp2t"
        stale = {k: q[k][0] for k in ("id", "z", "t") if q.get(k)}
        return filmy.hls_lista(sc, lambda n: "film-hls?" + urlencode({**stale, "nr": n})), "application/vnd.apple.mpegurl"
    if sciezka == "/api/g/film-mp4":  # format, którego przeglądarka nie zna — przerabiany w locie (ffmpeg)
        if q.get("czas"):    # długość dla paska odtwarzania: strumień przerabiany w locie sam jej nie zna
            from . import filmy
            sc = g.sciezka(i("id"), "film")
            return {"czas": filmy.informacje(sc).get("czas", 0) if sc else 0}, None
        return "film-mp4", g.sciezka(i("id"), "film"), max(0, i("od")), q.get("f", [""])[0] == "webm"
    return None


def obsluz_post(g: Galeria, sciezka: str, dane: dict) -> dict | None:
    """Zmiany kolekcji (ulubione, albumy) i miniatury filmów — tylko z okna programu (telefon jest tylko do odczytu)."""
    _FILTR.rodzaj = ""
    _FILTR.aparat, _FILTR.pora, _FILTR.autor = None, "", ""
    _FILTR.okno = True
    ids = [int(x) for x in (dane.get("ids") or []) if str(x).lstrip("-").isdigit()]
    if sciezka == "/api/g/ulubione":
        return g.ulubione(int(dane.get("id") or 0), dane.get("wlacz"))
    if sciezka == "/api/g/autor":   # 👤 ręczne oznaczenie zaznaczonych
        return autorzy.oznacz(g, ids, str(dane.get("autor") or ""))
    if sciezka == "/api/g/ocena":   # ★ ocena i 🏷 tagi
        ocena = dane.get("ocena")
        return g.ocen(ids, None if ocena is None else int(ocena), dane.get("dodaj") or [], dane.get("usun") or [])
    if sciezka == "/api/g/album/nowy":
        return g.album_nowy(str(dane.get("nazwa", "")), ids)
    if sciezka in ("/api/g/szukanie/zapisz", "/api/g/szukanie/usun", "/api/g/zadanie/przerwij", "/api/g/film-probka", "/api/g/film-zmniejsz",
                   "/api/g/film-zmniejsz/cofnij"):
        from . import dodatki
        if sciezka == "/api/g/szukanie/zapisz":
            return dodatki.szukanie_zapisz(g, str(dane.get("nazwa") or ""), str(dane.get("q") or ""))
        if sciezka == "/api/g/szukanie/usun":
            return dodatki.szukanie_usun(g, int(dane.get("id") or 0))
        if sciezka == "/api/g/zadanie/przerwij":
            dodatki.przerwij()
            return {"ok": True}
        if sciezka == "/api/g/film-probka":
            return dodatki.probka(g, int(dane.get("id") or 0), str(dane.get("jakosc") or "wysoka"))
        if sciezka == "/api/g/film-zmniejsz":
            return dodatki.zmniejsz(g, ids, str(dane.get("jakosc") or ""))
        w = [g.edytuj_cofnij(int(x.get("id") or 0), int(x.get("partia") or 0), str(x.get("sciezka") or "")) for x in (dane.get("filmy") or [])[:200] if isinstance(x, dict)]
        return {"przywrocone": sum(1 for x in w if "blad" not in x), "bledy": [x["blad"] for x in w if "blad" in x]}
    if sciezka == "/api/g/album/dodaj":
        return g.album_dodaj(int(dane.get("album") or 0), ids)
    if sciezka == "/api/g/album/usun-pliki":
        return g.album_usun_pliki(int(dane.get("album") or 0), ids)
    if sciezka == "/api/g/album/usun":
        return g.album_usun(int(dane.get("album") or 0))
    if sciezka == "/api/g/album/nazwa":
        return g.album_nazwa(int(dane.get("album") or 0), str(dane.get("nazwa", "")))
    if sciezka == "/api/g/miniatura-filmu":
        import base64
        try:
            jpeg = base64.b64decode(str(dane.get("jpg", "")).split(",")[-1], validate=True)
        except ValueError:
            return {"blad": "zła miniatura"}
        return g.zapisz_miniature_filmu(int(dane.get("id") or 0), jpeg)
    if sciezka == "/api/g/otworz":
        return g.otworz(int(dane.get("id") or 0))
    if sciezka == "/api/g/pokaz-w-folderze":
        return g.pokaz_w_folderze(int(dane.get("id") or 0))
    if sciezka == "/api/g/zip":
        return zip_klucz(ids)
    if sciezka == "/api/g/album/udostepnij":
        dni = dane.get("dni")
        return g.udostepnij(int(dane.get("album") or 0), bool(dane.get("wlacz", True)), None if dni is None else max(0, int(dni)))
    if sciezka == "/api/g/przenies-z-powrotem":  # „Cofnij” po zmianie typu — dokładnie pod starą ścieżkę
        wyn = [g.przenies_plik(int(r.get("id") or 0), sciezka=str(r.get("z") or "")) for r in (dane.get("ruchy") or [])[:5000]
               if isinstance(r, dict)]
        return {"przeniesione": sum(1 for w in wyn if w.get("ok")), "bledy": [w["blad"] for w in wyn if w.get("blad")]}
    if sciezka == "/api/g/do-schowka":
        return g.do_schowka([int(x) for x in (dane.get("ids") or []) if str(x).isdigit()], bool(dane.get("oryginaly")))
    if sciezka == "/api/g/eksport":
        return g.eksportuj(int(dane.get("id") or 0), str(dane.get("cel") or ""), int(dane.get("bok") or 0),
                           int(dane.get("jakosc") or 88), bool(dane.get("bez_gps", True)), str(dane.get("znak") or ""))
    if sciezka == "/api/g/nazwy-podglad":
        return g.nazwy_podglad(ids[:5000], str(dane.get("wzor") or ""), int(dane.get("start") or 1))
    if sciezka == "/api/g/zmien-nazwe":
        return g.zmien_nazwe(int(dane.get("id") or 0), str(dane.get("nazwa") or ""))
    if sciezka == "/api/g/album/ukryj":
        return g.album_ukryj(int(dane.get("album") or 0), bool(dane.get("tak", True)))
    if sciezka == "/api/g/ukrywanie":
        return g.ustaw_ukrywanie(bool(dane.get("wlacz", True)))
    if sciezka in ("/api/g/tresc/pobierz", "/api/g/tresc/indeksuj", "/api/g/tresc/przerwij"):   # 🧠 po treści
        from . import tresc
        if sciezka.endswith("pobierz"):
            return tresc.pobierz()
        if sciezka.endswith("indeksuj"):
            return tresc.indeksuj(g)
        tresc.przerwij()
        return {"ok": True}
    if sciezka.startswith("/api/g/gps/"):   # 📍 propozycje lokalizacji dla zdjęć bez GPS
        from . import bez_gps, geoclip, slady
        if sciezka == "/api/g/gps/skanuj":
            return bez_gps.start(g, dane.get("geoclip") if "geoclip" in dane else None)
        if sciezka == "/api/g/gps/przerwij":
            bez_gps.przerwij(g)
            return {"ok": True}
        if sciezka == "/api/g/gps/odrzuc":
            return bez_gps.odrzuc(g, ids, str(dane.get("typ") or ""))
        if sciezka == "/api/g/gps/przyjete":
            return bez_gps.przyjete(g, ids)
        if sciezka == "/api/g/gps/ustawienia":
            w = bez_gps.zapisz_ustawienia(g, dane)
            return w if "blad" in w else {"ok": True}   # stan (z pustym polem „blad”) zwraca GET /api/g/gps — obecność klucza „blad” to dla serwera błąd 400
        if sciezka == "/api/g/gps/model":
            if not bez_gps.KATALOG:
                return {"blad": "brak folderu danych"}
            return geoclip.pobierz(Path(bez_gps.KATALOG) / "modele")
        if sciezka == "/api/g/gps/slady":   # ślady Stravy / Intervals.icu z dni, w których są zdjęcia bez GPS
            dni = bez_gps.dni_bez_gps(g)
            if not dni:
                return {"blad": "Nie ma zdjęć bez GPS z datą."}
            return slady.pobierz(bez_gps.KATALOG, dni) if bez_gps.KATALOG else {"blad": "brak folderu danych"}
        return None
    if sciezka.startswith(("/api/g/twarze/", "/api/g/osoba/", "/api/g/twarz/")):
        from . import twarze
        o = int(dane.get("id") or 0)
        if sciezka == "/api/g/twarze/start":
            powod = twarze.start(g)
            return {"blad": powod} if powod else {"ok": True, "stan": twarze.stan(g.baza)}
        if sciezka == "/api/g/twarze/przerwij":
            twarze.przerwij(g.baza)
            return {"ok": True}
        if sciezka == "/api/g/osoba/nazwa":
            return twarze.nazwij(g, ids or o, str(dane.get("nazwa", "")))
        if sciezka == "/api/g/osoba/polacz":
            return twarze.polacz(g, ids)
        if sciezka == "/api/g/osoba/para":   # „Czy to ta sama osoba?”
            return twarze.zdecyduj(g, int(dane.get("a") or 0), int(dane.get("b") or 0), bool(dane.get("tak")))
        if sciezka == "/api/g/osoba/ukryj":
            return twarze.ukryj(g, ids or o, bool(dane.get("tak", True)))
        if sciezka == "/api/g/osoba/miniatura":
            return twarze.ustaw_miniature(g, o, int(dane.get("twarz") or 0))
        if sciezka == "/api/g/osoba/cofnij":
            return twarze.cofnij(g)
        if sciezka == "/api/g/twarz/odlacz":
            return twarze.odlacz(g, o)
        if sciezka == "/api/g/twarz/przypisz":
            return twarze.przypisz(g, o, int(dane.get("osoba") or 0))
    return obsluz_usuwanie(g, sciezka, dane)


ZMIANY_PLIKOW = ("/api/g/raw/usun", "/api/g/raw/przywroc", "/api/g/raw/na-stale", "/api/g/usun", "/api/g/usun/cofnij", "/api/g/lokalizacja", "/api/g/data", "/api/g/edytuj",
                 "/api/g/edytuj/cofnij", "/api/g/dokument", "/api/g/przenies-z-powrotem", "/api/g/zmien-nazwe")


def obsluz_usuwanie(g: Galeria, sciezka: str, dane: dict, okno: bool = True) -> dict | None:
    """🗑 Usuń / Cofnij, 📍 lokalizacja — w oknie programu i na telefonie (gdy pozwolono sterować z telefonu)."""
    _FILTR.rodzaj = ""  # zmiany dotyczą wskazanych plików — bez filtra widoku
    _FILTR.aparat, _FILTR.pora, _FILTR.autor = None, "", ""
    _FILTR.okno = okno
    if sciezka == "/api/g/usun":
        return g.usun([int(x) for x in (dane.get("ids") or []) if str(x).isdigit()])
    if sciezka == "/api/g/raw/usun":
        return g.raw_usun([int(x) for x in (dane.get("ids") or []) if str(x).isdigit()])
    if sciezka == "/api/g/raw/przywroc":
        return g.raw_kosz(False)
    if sciezka == "/api/g/raw/na-stale":
        return g.raw_kosz(True) if okno else {"blad": "Usuwanie na stałe jest dostępne tylko na komputerze."}
    if sciezka == "/api/g/usun/cofnij":
        return g.cofnij_usuniecie(int(dane.get("partia") or 0))
    if sciezka == "/api/g/data":
        return g.data([int(x) for x in (dane.get("ids") or []) if str(x).isdigit()], str(dane.get("data") or ""))
    if sciezka == "/api/g/dokument":
        return g.dokument([int(x) for x in (dane.get("ids") or []) if str(x).isdigit()], bool(dane.get("tak", True)),
                          bool(dane.get("przenies", True)))
    if sciezka == "/api/g/edytuj":
        op = dane.get("op") if isinstance(dane.get("op"), dict) else {}
        return g.edytuj(int(dane.get("id") or 0), op, bool(dane.get("zastap")))
    if sciezka == "/api/g/edytuj/cofnij":
        return g.edytuj_cofnij(int(dane.get("id") or 0), int(dane.get("partia") or 0) or None, str(dane.get("sciezka") or ""))
    if sciezka == "/api/g/lokalizacja":
        return g.lokalizacja([int(x) for x in (dane.get("ids") or []) if str(x).isdigit()],
                             dane.get("lat"), dane.get("lon"))
    return None
