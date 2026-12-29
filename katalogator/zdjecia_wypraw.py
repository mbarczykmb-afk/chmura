"""✈ Zdjęcia wypraw: z Przeglądarki i z bibliotek wszystkich projektów, dobrane po dacie i miejscu.

Biblioteka bywa wspólna dla domowników, więc sama data nie wystarcza: zdjęcie z GPS zrobione daleko od trasy wyprawy należy do kogoś,
kto w tym czasie był gdzie indziej. Zdjęcie bez GPS zostaje, bo nie da się tego sprawdzić.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import threading
from bisect import bisect_left
from urllib.parse import quote

from . import duplikaty, plik_json, podroze, skaner

KRATKA = 0.5          # stopnia; liczy się kratka trasy i jej sąsiednie (ok. 35–110 km)
_blok = threading.Lock()
_indeks: dict = {}
_trasy: dict = {}


def _kratka(lat, lon) -> tuple[int, int] | None:
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return None
    return (round(lat / KRATKA), round(lon / KRATKA)) if (lat or lon) else None


def bazy(stan) -> list[tuple[str, str]]:
    """(oznaczenie, plik bazy): najpierw Przeglądarka, potem projekty."""
    wynik = [("", str(stan.przegladarka.baza))]
    try:
        wynik += [(str(p["id"]), str(stan.projekty.baza(p["id"]))) for p in stan.projekty.skrot()]
    except OSError:
        pass
    return [(k, b) for k, b in wynik if os.path.isfile(b)]


def _znak(plik: str) -> tuple:
    return tuple(os.path.getmtime(plik + k) if os.path.exists(plik + k) else 0 for k in ("", "-wal"))


def wszystkie(stan) -> list[tuple]:
    """(data, ścieżka, lat, lon, baza, rowid) po kolei, bez powtórzeń tego samego zdjęcia (nazwa i data) i bez „Odłożonych”."""
    b = bazy(stan)
    znak = (str(stan.katalog), tuple((k, p, _znak(p)) for k, p in b))
    with _blok:
        if _indeks.get("znak") == znak:
            return _indeks["lista"]
        korzenie = [os.path.normcase(str(k)).rstrip("\\/") + os.sep for k in stan.podroze_korzenie()]
        wynik, byly = [], set()
        for k, plik in b:
            db = skaner.otworz_baze(plik)
            try:
                wiersze = db.execute("SELECT rowid, sciezka, data, lat, lon FROM pliki WHERE rodzaj='zdjecie' AND data IS NOT NULL").fetchall()
            finally:
                db.close()
            for rid, sc, data, lat, lon in wiersze:
                czesci = re.split(r"[\\/]", sc)
                klucz = (czesci[-1].lower(), str(data)[:19].replace("T", " "))
                if klucz in byly or duplikaty.FOLDER_ODLOZONE in czesci or k and not os.path.normcase(sc).startswith(tuple(korzenie)):
                    continue
                byly.add(klucz)
                wynik.append((str(data), sc, lat, lon, k, rid))
        wynik.sort(key=lambda x: x[0])
        _indeks.update(znak=znak, lista=wynik)
        return wynik


def polozenia(stan) -> list[tuple]:
    """(data, lat, lon) zdjęć i filmów ze wszystkich baz; data musi być z aparatu, nie z pliku."""
    from . import autorzy
    ja = autorzy.wczytaj(stan.katalog)["domyslna"]   # wyjazdy innych domowników nie stają się Twoimi wyprawami
    wynik = set()
    for _, plik in bazy(stan):
        db = skaner.otworz_baze(plik)
        try:
            db.executescript(autorzy.SCHEMAT)
            cudze = {r[0] for r in db.execute("SELECT sciezka FROM g_autorzy WHERE autor NOT IN (?, '')", (ja,))} if ja else ()
            for sc, data, lat, lon in db.execute("SELECT sciezka, data, lat, lon FROM pliki WHERE rodzaj IN ('zdjecie','film') AND lat IS NOT NULL AND lon IS NOT NULL "
                                                 "AND data IS NOT NULL AND zrodlo_daty IS NOT 'plik'"):
                if duplikaty.FOLDER_ODLOZONE not in sc and sc not in cudze:
                    wynik.add((str(data)[:19].replace(" ", "T"), round(lat, 5), round(lon, 5)))
        finally:
            db.close()
    return sorted(wynik)


def trasy(katalog) -> dict[str, tuple[str, str, frozenset]]:
    """id wyprawy → (od, do, kratki trasy poza okolicą domu)."""
    plik = podroze.folder_danych(katalog) / "sample-trips.json"
    try:
        znak = (str(plik), plik.stat().st_mtime)
    except OSError:
        return {}
    with _blok:
        if _trasy.get("znak") == znak:
            return _trasy["dane"]
    d = plik_json.czytaj(plik) or {}
    lista = d.get("trips") if isinstance(d, dict) else d
    dom = d.get("dom") if isinstance(d, dict) else None
    dom_k = _kratka(dom.get("lat"), dom.get("lon")) if isinstance(dom, dict) else None
    wynik, tytuly = {}, {}
    from .wyprawy import nazwa_z_miejsc
    for i, t in enumerate(lista or []):
        if not isinstance(t, dict) or not t.get("startDate"):
            continue
        k = set()
        for x in t.get("days") or []:
            for e in x.get("events") or []:
                if e.get("category") != "home" and e.get("type") == "place":
                    k.add(_kratka(e.get("lat"), e.get("lon")))
            for p in (x.get("path") or [])[::10]:
                k.add(_kratka(p[0], p[1]) if isinstance(p, (list, tuple)) and len(p) > 1 else None)
        k.discard(None)
        daleko = {c for c in k if not dom_k or max(abs(c[0] - dom_k[0]), abs(c[1] - dom_k[1])) > 1}
        try:
            tytuly[str(t.get("id") or f"trip-{i}")] = nazwa_z_miejsc(t)
        except Exception:  # noqa: BLE001 — nazwa jest dodatkiem
            pass
        wynik[str(t.get("id") or f"trip-{i}")] = (str(t["startDate"])[:10], str(t.get("endDate") or t["startDate"])[:10], frozenset(daleko or k))
    with _blok:
        _trasy.update(znak=znak, dane=wynik, tytuly=tytuly)
    return wynik


def _przy_trasie(z: tuple, kratki: frozenset) -> bool:
    c = _kratka(z[2], z[3])
    return not c or not kratki or any((c[0] + a, c[1] + b) in kratki for a in (-1, 0, 1) for b in (-1, 0, 1))


def z_dni(stan, od: str, do: str, kratki: frozenset = frozenset(), w: list | None = None) -> list[tuple]:
    try:
        d0, d1 = dt.date.fromisoformat((od or "")[:10]), dt.date.fromisoformat((do or "")[:10])
    except ValueError:
        return []
    if d1 < d0 or (d1 - d0).days > 120:
        return []
    w = wszystkie(stan) if w is None else w
    a, b = (bisect_left(w, x, key=lambda z: z[0]) for x in (d0.isoformat(), (d1 + dt.timedelta(days=1)).isoformat()))
    return [z for z in w[a:b] if _przy_trasie(z, kratki)]


def adres_mini(z: tuple) -> str:
    return f"api/library-mini?id={z[5]}" + (f"&b={quote(z[4])}" if z[4] else "")


def lista(stan, od: str, do: str, wyprawa: str = "") -> list[dict]:
    """Zdjęcia dla aplikacji Podróży, z podanych dni; `wyprawa` zawęża do okolic jej trasy."""
    t = trasy(stan.katalog).get(wyprawa) if wyprawa else None
    wynik = []
    for z in z_dni(stan, od, do, t[2] if t else frozenset())[:3000]:
        data, sc, lat, lon, k, rid = z
        nazwa, gps = re.split(r"[\\/]", sc)[-1], lat is not None and lon is not None
        wynik.append({"id": f"lib{k}{rid}", "name": nazwa, "filename": nazwa, "filePath": sc, "timestamp": data,
                      "url": adres_mini(z), "fullUrl": "api/photo?path=" + quote(sc), "lat": lat if gps else None, "lon": lon if gps else None,
                      "hasGps": gps, "geotagSource": "exif_camera" if gps else "", "fromLibrary": True})
    return wynik


def liczniki(stan, ukryte=()) -> dict:
    """Dla każdej wyprawy: ile ma zdjęć, okładka i kilka miniatur na listę — jednym zapytaniem dla wszystkich."""
    wynik, w = {}, wszystkie(stan)   # raz na całość, nie raz na wyprawę
    for id_, (od, do, kratki) in trasy(stan.katalog).items():
        l = [z for z in z_dni(stan, od, do, kratki, w) if z[1] not in ukryte]
        if l:
            z_gps = [z for z in l if z[2] is not None] or l   # aparat, a nie zrzut ekranu czy obrazek z komunikatora
            wynik[id_] = {"n": len(l), "okladka": adres_mini(z_gps[len(z_gps) // 2]), "mini": [adres_mini(z_gps[i * len(z_gps) // 5]) for i in range(min(5, len(z_gps)))]}
    for id_, tytul in _trasy.get("tytuly", {}).items():
        if tytul:
            wynik.setdefault(id_, {"n": 0})["tytul"] = tytul
    return wynik


def wiersz(stan, id_: int, baza: str = ""):
    plik = dict(bazy(stan)).get(baza)
    if not plik:
        return None
    db = skaner.otworz_baze(plik)   # tylko odczyt
    try:
        return db.execute("SELECT sciezka, rozmiar, mtime FROM pliki WHERE rowid=? AND rodzaj='zdjecie'", (id_,)).fetchone()
    finally:
        db.close()


def wyprostuj(im):
    """Zdjęcie leżące na boku, bez zapisanego obrotu (miniatury starego importu): o właściwym ułożeniu decydują twarze."""
    try:
        import cv2
        import numpy as np
        from . import twarze
        det = cv2.FaceDetectorYN.create(str(twarze.MODEL_WYKRYWANIA), "", (320, 320), 0.6, 0.3, 20)
    except Exception:  # noqa: BLE001 — bez OpenCV zdjęcie zostaje, jakie jest
        return im
    mala = im.copy()
    mala.thumbnail((640, 640))
    wyniki = {}
    for kat in (0, 90, 270, 180):
        o = mala.rotate(kat, expand=True) if kat else mala
        det.setInputSize(o.size)
        _, w = det.detect(np.ascontiguousarray(np.asarray(o.convert("RGB"))[:, :, ::-1]))
        wyniki[kat] = max((float(f[14]) for f in w), default=0.0) if w is not None else 0.0
    kat = max(wyniki, key=wyniki.get)
    return im.rotate(kat, expand=True) if kat and wyniki[kat] >= 0.75 and wyniki[kat] > wyniki[0] + 0.1 else im


def mini_pliku(stan, plik, prostuj: bool = False) -> bytes | None:
    """Mała wersja zdjęcia podanego ścieżką (dane starego importu), zapamiętana na dysku."""
    import hashlib
    import io
    from pathlib import Path

    from . import analiza
    try:
        st = os.stat(plik)
        k = hashlib.sha1(f"{plik}|{st.st_size}|{st.st_mtime}|{prostuj}".encode()).hexdigest()
        cel = Path(stan.katalog) / "miniatury" / "podroze" / f"{k}.jpg"
        if cel.is_file():
            return cel.read_bytes()
        im, _ = analiza.miniatura(str(plik), min_bok=200)
        im = wyprostuj(im) if prostuj else im
        im.thumbnail((600, 600))
        buf = io.BytesIO()
        im.convert("RGB").save(buf, "JPEG", quality=84)
        cel.parent.mkdir(parents=True, exist_ok=True)
        cel.write_bytes(buf.getvalue())
        return buf.getvalue()
    except Exception:  # noqa: BLE001 — nieczytelny plik: aplikacja pokaże znak zastępczy
        return None
