"""Wspólne dla Przeglądarki: schemat bazy, kolumny, typy plików i drobne funkcje."""

from __future__ import annotations

import re
import threading
from pathlib import Path

from . import __version__, analiza, autorzy


UI = Path(__file__).parent / "ui"
_TYPY = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".png": "image/png",
         ".ico": "image/x-icon", ".html": "text/html; charset=utf-8", ".svg": "image/svg+xml",
         ".webp": "image/webp", ".jpg": "image/jpeg", ".woff2": "font/woff2"}


def plik_ui(sciezka_url: str) -> tuple[bytes, str] | None:
    """Plik interfejsu spod /ui/… (także podfoldery, np. /ui/mapa/leaflet.js) — nigdy spoza katalogu ui."""
    wzgl = sciezka_url[len("/ui/"):] if sciezka_url.startswith("/ui/") else ""
    p = (UI / wzgl).resolve()
    if not wzgl or UI.resolve() not in p.parents or p.suffix not in _TYPY or not p.is_file():
        return None
    return p.read_bytes(), _TYPY[p.suffix]


NA_STALE = "private, max-age=31536000, immutable"


def z_wersja(html: bytes) -> bytes:
    """Skrypty i style z numerem wersji w adresie: okno pobiera je raz, a po aktualizacji programu od razu nowe."""
    return re.sub(rb'((?:src|href)="/ui/[^"?]+\.(?:js|css))"', rb'\1?w=' + __version__.encode() + b'"', html)


# Ulubione, albumy i miniatury filmów — w bazie oglądanej galerii (projektu albo Przeglądarki); klucz = ścieżka pliku
SCHEMAT_KOLEKCJI = """
CREATE TABLE IF NOT EXISTS g_ulubione (sciezka TEXT PRIMARY KEY, czas REAL NOT NULL);
CREATE TABLE IF NOT EXISTS g_albumy (id INTEGER PRIMARY KEY AUTOINCREMENT, nazwa TEXT NOT NULL, czas REAL NOT NULL);
CREATE TABLE IF NOT EXISTS g_udostepnione (token TEXT PRIMARY KEY, album INTEGER NOT NULL, czas REAL NOT NULL);
CREATE TABLE IF NOT EXISTS g_album_pliki (album INTEGER NOT NULL, sciezka TEXT NOT NULL, czas REAL NOT NULL,
                                          PRIMARY KEY (album, sciezka));
CREATE TABLE IF NOT EXISTS g_min_filmow (sciezka TEXT PRIMARY KEY, mtime REAL NOT NULL, dane BLOB NOT NULL);
CREATE INDEX IF NOT EXISTS g_album_pliki_sciezka ON g_album_pliki(sciezka);
CREATE TABLE IF NOT EXISTS g_oceny (sciezka TEXT PRIMARY KEY, ocena INTEGER NOT NULL DEFAULT 0, tagi TEXT NOT NULL DEFAULT '');
""" + autorzy.SCHEMAT + """
"""
_MIESIACE_SZUKANIA = [("stycz", 1), ("lut", 2), ("mar", 3), ("kwie", 4), ("maj", 5), ("czerw", 6), ("lip", 7),
                      ("sierp", 8), ("wrze", 9), ("paźdz", 10), ("pazdz", 10), ("listop", 11), ("grud", 12)]
_NAZWY_MIES = ["styczeń", "luty", "marzec", "kwiecień", "maj", "czerwiec", "lipiec", "sierpień", "wrzesień",
               "październik", "listopad", "grudzień"]
_KOLUMNY = ("rowid id, wzgledna, rodzaj, data, lat, lon, rozmiar, "  # + 🗂 albumy, w których jest zdjęcie (znaczek na miniaturze)
            "(SELECT group_concat(n.nazwa, ' · ') FROM g_album_pliki a JOIN g_albumy n ON n.id = a.album "
            "WHERE a.sciezka = pliki.sciezka) albumy, "  # 📄 dokument: Twoja decyzja albo folder „Dokumenty…”
            "(rodzaj = 'zdjecie' AND coalesce((SELECT d.dokument FROM decyzje_dok d WHERE d.sciezka = pliki.sciezka), "
            "lower(wzgledna) LIKE '%dokument%')) dokument, "
            "(SELECT x.autor FROM g_autorzy x WHERE x.sciezka = pliki.sciezka) autor")
# 📷 para RAW + JPG: surowy plik (DNG…) obok gotowego zdjęcia o tej samej nazwie w tym samym folderze = jedno zdjęcie
_RAW = "(" + ",".join(f"'{x}'" for x in analiza.RAW) + ")"
_GOTOWE = (".jpg", ".jpeg", ".heic", ".heif")
_RDZEN = "substr(pliki.sciezka, 1, length(pliki.sciezka) - length(pliki.rozszerzenie))"


def _obok(alias: str, rozsz) -> str:
    """Warunek SQL: plik o tej samej nazwie z jednym z rozszerzeń (po kluczu głównym, więc szybko)."""
    return f"{alias}.sciezka IN (" + ",".join(f"{_RDZEN} || '{e}'" for r in rozsz for e in (r, r.upper())) + ")"


_JEST_RAW = f"(pliki.rozszerzenie IN {_RAW} AND EXISTS (SELECT 1 FROM pliki jp WHERE {_obok('jp', _GOTOWE)}))"
_KOLUMNY += (f", (CASE WHEN pliki.rozszerzenie IN ('.jpg','.jpeg','.heic','.heif') THEN "
             f"(SELECT r.rowid FROM pliki r WHERE {_obok('r', analiza.RAW)} LIMIT 1) END) raw")
_PORY = {"rano": (5, 11), "dzien": (11, 17), "wieczor": (17, 22), "noc": (22, 5)}  # 🕐 godziny [od, do)
_UKR: dict = {}  # baza → (ukrywanie włączone, id ukrytych albumów) — wspólne dla wszystkich galerii tej bazy


def _nazwa(r: dict) -> dict:
    r["nazwa"] = re.split(r"[\\/]", r.pop("wzgledna"))[-1]
    return r


def _nazwa_miejsca(etyk: str) -> str:
    """„Kraków”; za granicą — nazwa kraju („Włochy”)."""
    from . import miejsca
    if not etyk.startswith("@"):
        return etyk
    for nazwa, kod in miejsca.KRAJE_NAZWY.items():
        if kod == etyk[1:]:
            return nazwa[:1].upper() + nazwa[1:]
    return miejsca.fraza(etyk)


_BLOKADA_SCHEMATU = threading.RLock()
_BLOKADA_PIN = threading.Lock()   # licznik nieudanych prób PIN-u / klucza mostu


_FILTR = threading.local()
_LISTY = ("/api/g/lata", "/api/g/pliki", "/api/g/szukaj", "/api/g/tego-dnia", "/api/g/kolekcja", "/api/g/po-skanie", "/api/g/mapa", "/api/g/raw",
          "/api/g/osoba", "/api/g/foldery", "/api/g/folder", "/api/g/serie", "/api/g/to-samo-miejsce")  # filtr rodzaju na czas jednego zapytania (galeria jest wspólna dla okna i telefonu)


def _ulamek(v) -> float | None:
    try:
        return float(v[0]) / float(v[1]) if isinstance(v, tuple) else float(v)
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def exif_szczegoly(sciezka: str) -> dict:
    """📷 Dane z aparatu (przysłona, czas, ISO, ogniskowa, obiektyw, lampa…) i histogram jasności / RGB."""
    from PIL import Image, ImageOps
    out: dict = {}
    try:
        with Image.open(sciezka) as im:
            ex = im.getexif()
            sz = ex.get_ifd(0x8769) if ex else {}
            f = _ulamek(sz.get(0x829D))
            t = _ulamek(sz.get(0x829A))
            iso = sz.get(0x8827)
            ogn = _ulamek(sz.get(0x920A))
            out["exif"] = {k: v for k, v in {
                "przyslona": f"f/{f:.1f}".replace(".0", "") if f else None,
                "czas": (f"1/{round(1 / t)} s" if t < 0.5 else f"{t:.1f} s".replace(".0 ", " ")) if t else None,
                "iso": int(iso[0] if isinstance(iso, tuple) else iso) if iso else None,
                "ogniskowa": (f"{ogn:.0f} mm" + (f" (≈ {sz.get(0xA405)} mm pełnej klatki)" if sz.get(0xA405) else "")) if ogn else None,
                "obiektyw": str(sz.get(0xA434) or "").strip("\x00 ") or None,
                "lampa": ("błysnęła" if int(sz.get(0x9209)) & 1 else "bez lampy") if sz.get(0x9209) is not None else None,
                "korekta": f"{_ulamek(sz.get(0x9204)):+.1f} EV" if _ulamek(sz.get(0x9204)) else None,
                "balans": {0: "automatyczny", 1: "ręczny"}.get(sz.get(0xA403)),
                "producent": str(ex.get(0x010F) or "").strip("\x00 ") or None,
                "model": str(ex.get(0x0110) or "").strip("\x00 ") or None,
                "program": str(ex.get(0x0131) or "").strip("\x00 ") or None,
            }.items() if v}
            try:
                im.draft("RGB", (256, 256))
            except Exception:  # noqa: BLE001
                pass
            m = ImageOps.exif_transpose(im).convert("RGB")
        m.thumbnail((256, 256))
        hist = m.histogram()  # 3 × 256
        jas = m.convert("L").histogram()
        do64 = lambda h: [sum(h[i:i + 4]) for i in range(0, 256, 4)]  # noqa: E731
        n = sum(jas) or 1
        out["histogram"] = {"r": do64(hist[:256]), "g": do64(hist[256:512]), "b": do64(hist[512:]), "l": do64(jas),
                            "ciemne": round(100 * sum(jas[:3]) / n, 1), "jasne": round(100 * sum(jas[253:]) / n, 1)}
    except Exception:  # noqa: BLE001 — uszkodzony / nieobsługiwany plik: bez szczegółów
        pass
    return out
