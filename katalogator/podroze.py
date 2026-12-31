"""✈ Podróże: dziennik wypraw (oś czasu Google, trasy GPS, szczyty, rezerwacje, zdjęcia) jako część Katalogatora.

Aplikacja (HTML + JS w `ui/podroze/`) jest serwowana przez serwer Katalogatora pod `/podroze/` — bez Node.js, bez
osobnego portu. Dane podróży (historia lokalizacji, trasy, rezerwacje) leżą w folderze danych programu
(`%LOCALAPPDATA%\\Katalogator\\podroze\\dane`) i nigdy nie trafiają do repozytorium ani na zewnątrz; do pliku danych
trafiają przez „Importuj” z dotychczasowego folderu projektu. Zdjęcia są odczytywane tylko z folderów, które Katalogator
zna jako bibliotekę (miejsce docelowe projektów, foldery Przeglądarki, dodatkowe foldery z ustawień).
"""
from __future__ import annotations

import html
import json
import logging
import os
import re
import shutil
import threading
import time
from pathlib import Path

LOG = logging.getLogger("katalogator.podroze")

UI_PODROZE = Path(__file__).parent / "ui" / "podroze"

# Pliki danych aplikacji (serwowane z folderu danych); sample-trips.json to jedyny obowiązkowy
DANE_PLIKI = ("sample-trips.json", "sample-data.js", "user-photos-index.js", "matched_user_photos.json",
              "user_photos_dec2025.json", "user_photos_zakopane.json", "places_cache.json", "sample-madera.json", "koszty.json", "dziennik.json")
ZDJECIA = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp",
           ".gif": "image/gif", ".bmp": "image/bmp"}   # bez SVG: otwarty wprost mógłby uruchomić skrypt
_TYPY_STATYCZNE = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
                   ".css": "text/css; charset=utf-8", ".json": "application/json; charset=utf-8",
                   ".woff2": "font/woff2", ".png": "image/png", ".svg": "image/svg+xml", ".ico": "image/x-icon"}


def folder_danych(katalog) -> Path:
    return Path(katalog) / "podroze" / "dane"


def domyslny_folder() -> str:
    """Typowe miejsce dotychczasowego projektu (Antigravity) — podpowiedź przy imporcie."""
    p = Path.home() / ".gemini" / "antigravity" / "scratch" / "google-timeline-travels"
    return str(p) if (p / "sample-trips.json").is_file() else ""


# --- dane ------------------------------------------------------------------------------------------------------------
_licznik: dict[str, tuple[float, int]] = {}


def wyprawy_do_planu(katalog) -> list[tuple]:
    """Wyprawy z Podróży dla propozycji drzewa: [(data_od, data_do, krótki tytuł)] — folder „Lipiec – Madera”.
    Tytuł bez dopisku z datą w nawiasie („Madera (Grudzień 2025)” → „Madera”). Brak danych → []."""
    from datetime import date
    plik = folder_danych(katalog) / "sample-trips.json"
    try:
        d = json.loads(plik.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    lista = d.get("trips") if isinstance(d, dict) else d
    wynik = []
    for t in lista if isinstance(lista, list) else []:
        try:
            od = date.fromisoformat(str(t.get("startDate"))[:10])
            do = date.fromisoformat(str(t.get("endDate") or t.get("startDate"))[:10])
        except (AttributeError, ValueError):
            continue
        tytul = re.sub(r"\s*\([^()]*\d{4}\)\s*$", "", str(t.get("title") or t.get("destination") or "")).strip()
        if tytul and do >= od and (do - od).days <= 120:
            wynik.append((od, do, tytul[:80]))
    return sorted(wynik)


def liczba_wypraw(plik: Path) -> int:
    """Liczba wypraw w pliku — parsujemy raz na zmianę pliku (aplikacja pyta o wersję co kilka sekund)."""
    try:
        mt = plik.stat().st_mtime
    except OSError:
        return 0
    k = str(plik)
    if k in _licznik and _licznik[k][0] == mt:
        return _licznik[k][1]
    try:
        d = json.loads(plik.read_text(encoding="utf-8"))
        n = len(d["trips"]) if isinstance(d, dict) and isinstance(d.get("trips"), list) else (len(d) if isinstance(d, list) else 0)
    except (OSError, ValueError):
        n = 0
    _licznik[k] = (mt, n)
    return n


def wersja(katalog) -> dict:
    plik = folder_danych(katalog) / "sample-trips.json"
    try:
        mt = int(plik.stat().st_mtime * 1000)
    except OSError:
        mt = 0
    return {"version": mt, "totalTrips": liczba_wypraw(plik) if mt else 0, "serverTime": int(time.time() * 1000)}


_import = {"trwa": False, "zrobione": 0, "wszystkie": 0, "komunikat": "", "blad": "", "koniec": 0.0}
_blokada = threading.Lock()


def _rozmiar(d: Path) -> int:
    """Rozmiar folderu; plik może zniknąć w trakcie liczenia (import podmienia pliki .nowy) — wtedy go pomijamy."""
    razem = 0
    if d.is_dir():
        for f in d.rglob("*"):
            try:
                if f.is_file():
                    razem += f.stat().st_size
            except OSError:
                pass
    return razem


def stan(katalog, ust: dict, korzenie: list[str]) -> dict:
    d = folder_danych(katalog)
    plik = d / "sample-trips.json"
    ma = plik.is_file()
    mb = _rozmiar(d) / 1048576
    with _blokada:
        imp = dict(_import)
    return {"ma_dane": ma, "wyprawy": liczba_wypraw(plik) if ma else 0, "rozmiar_mb": round(mb, 1),
            "zaimportowano": plik.stat().st_mtime if ma else None, "import": imp,
            "podpowiedz": domyslny_folder(), "folder_importu": ust.get("folder_importu") or "",
            "korzenie": korzenie, "dodatkowe": list(ust.get("korzenie") or [])}


def importuj(katalog, folder: str) -> dict:
    """Kopiuje dane z dotychczasowego folderu projektu do folderu danych programu (w tle)."""
    kat = Path(folder or "")
    if not folder or not kat.is_dir():
        return {"blad": "Nie ma takiego folderu."}
    if not (kat / "sample-trips.json").is_file():
        return {"blad": "W tym folderze nie ma pliku sample-trips.json — wskaż główny folder projektu Timeline Travels, "
                        "w którym są wygenerowane dane wypraw."}
    pliki = [kat / n for n in DANE_PLIKI if (kat / n).is_file()]
    mini = [p for p in sorted((kat / "thumbnails").glob("*")) if p.suffix.lower() in ZDJECIA] if (kat / "thumbnails").is_dir() else []
    with _blokada:
        if _import["trwa"]:
            return {"blad": "Import już trwa."}
        _import.update(trwa=True, zrobione=0, wszystkie=len(pliki) + len(mini), komunikat="Kopiuję dane podróży…", blad="")
    threading.Thread(target=_kopiuj, args=(Path(katalog), pliki, mini), daemon=True, name="podroze-import").start()
    return {"ok": True}


def _kopiuj(katalog: Path, pliki: list[Path], mini: list[Path]) -> None:
    cel = folder_danych(katalog)
    try:
        (cel / "thumbnails").mkdir(parents=True, exist_ok=True)
        # sample-trips.json na końcu: dopiero on „odblokowuje” widok wypraw, a reszta jest już na miejscu
        kolejka = [(p, cel / p.name) for p in pliki if p.name != "sample-trips.json"] + \
                  [(p, cel / "thumbnails" / p.name) for p in mini] + \
                  [(p, cel / p.name) for p in pliki if p.name == "sample-trips.json"]
        for i, (z, do) in enumerate(kolejka, 1):
            tmp = do.with_name(do.name + ".nowy")
            shutil.copyfile(z, tmp)
            os.replace(tmp, do)
            with _blokada:
                _import.update(zrobione=i, komunikat=f"Kopiuję: {z.name}")
        _licznik.clear()
        try:   # świeżo zaimportowane wyprawy dostają zapamiętane ślady GPS (bez sieci)
            from . import slady
            slady.zloz(katalog)
        except Exception:  # noqa: BLE001 — brak śladów nie może psuć importu
            LOG.exception("Podróże: składanie śladów po imporcie")
        with _blokada:
            _import.update(trwa=False, koniec=time.time(), komunikat=f"Gotowe — skopiowano {len(kolejka)} plików.")
    except OSError as e:
        LOG.exception("Podróże: błąd importu")
        with _blokada:
            _import.update(trwa=False, blad=f"Import nie powiódł się: {e}", komunikat="")


def usun_dane(katalog) -> dict:
    with _blokada:
        if _import["trwa"]:
            return {"blad": "Poczekaj, aż skończy się import."}
    shutil.rmtree(folder_danych(katalog), ignore_errors=True)
    _licznik.clear()
    with _blokada:
        _import.update(zrobione=0, wszystkie=0, komunikat="", blad="")
    return {"ok": True}


def plik_danych(katalog, nazwa: str) -> Path | None:
    """Plik danych aplikacji z listy dozwolonych albo miniatura z thumbnails/ — nigdy nic spoza folderu danych."""
    d = folder_danych(katalog)
    if nazwa in DANE_PLIKI:
        p = d / nazwa
    elif nazwa.startswith("slady/") and nazwa.count("/") == 1:   # ślady GPS wyprawy (Strava / Intervals.icu)
        from . import slady
        return slady.plik_wyprawy(katalog, nazwa[6:])
    elif nazwa.startswith("thumbnails/") and nazwa.count("/") == 1 and Path(nazwa).suffix.lower() in ZDJECIA \
            and ".." not in nazwa and "\\" not in nazwa:
        p = d / nazwa
    else:
        return None
    return p if p.is_file() else None


def zdjecia_json(katalog) -> Path | None:
    """Lista dopasowanych zdjęć dla /api/user-photos — jak w oryginale: najpierw grudzień 2025, potem pełna."""
    for n in ("user_photos_dec2025.json", "matched_user_photos.json"):
        p = folder_danych(katalog) / n
        if p.is_file():
            return p
    return None


# --- zdjęcia z biblioteki ------------------------------------------------------------------------------------------------
def _pod(sciezka: str, korzenie: list[str]) -> bool:
    a = os.path.normcase(sciezka)
    for k in korzenie:
        try:
            b = os.path.normcase(os.path.realpath(k)).rstrip("\\/")
        except (OSError, ValueError):
            continue
        if b and (a == b or a.startswith(b + os.sep)):
            return True
    return False


def rozwiaz_zdjecie(zadanie: str, korzenie: list[str], katalog, szukaj=None) -> tuple[Path | None, str]:
    """(plik, kod): kod = ok | brak | zabronione. Ścieżka bezwzględna musi leżeć w folderze biblioteki;
    sama nazwa pliku jest szukana w miniaturach podróży, a potem w bazie Przeglądarki (szukaj(nazwa) → ścieżka)."""
    zadanie = (zadanie or "").strip()
    if not zadanie or "\x00" in zadanie or Path(zadanie).suffix.lower() not in ZDJECIA:
        return None, "zabronione" if zadanie else "brak"
    kod = "brak"
    if re.match(r"^[a-zA-Z]:[\\/]", zadanie) or zadanie.startswith(("\\\\", "/")):
        try:
            p = os.path.realpath(zadanie)
        except (OSError, ValueError):
            return None, "brak"
        if _pod(p, korzenie):
            if os.path.isfile(p):
                return Path(p), "ok"
        else:
            kod = "zabronione"
        # plik przeniesiony po imporcie danych podróży: szukamy go niżej po nazwie, zawsze tylko w bibliotece
    nazwa = re.split(r"[\\/]", zadanie)[-1]
    # najpierw plik z biblioteki: miniatury starego importu nie mają zapisanego obrotu i bywają bokiem
    if szukaj:
        try:
            znaleziony = szukaj(nazwa)
        except Exception:  # noqa: BLE001 — baza Przeglądarki zajęta / brak: po prostu nie ma
            znaleziony = None
        if znaleziony and os.path.isfile(znaleziony) and _pod(os.path.realpath(znaleziony), korzenie):
            return Path(znaleziony), "ok"
    mini = folder_danych(katalog) / "thumbnails" / nazwa
    if mini.is_file():
        return mini, "ok"
    return None, kod


# kółko na mapie i mały kafelek: przekreślony aparat zamiast nieczytelnego napisu
ZNAK_BRAKU = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><rect width="100" height="100" fill="#e6e3ee"/><g fill="none" stroke="#5b5470" stroke-width="5" stroke-linecap="round" stroke-linejoin="round">'
              '<path d="M26 38h11l5-8h16l5 8h11v32H26z"/><circle cx="50" cy="53" r="9"/><path d="M22 78 78 22"/></g></svg>').encode("utf-8")


def zastepcze_svg(nazwa: str) -> bytes:
    n = html.escape(nazwa or "")
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 300"><rect width="100%" height="100%" fill="#0f172a" rx="12"/>'
            f'<text x="200" y="130" font-size="36" text-anchor="middle" fill="#64748b">📷</text>'
            f'<text x="200" y="175" font-family="system-ui,sans-serif" font-weight="bold" font-size="14" text-anchor="middle" fill="#f8fafc">{n}</text>'
            f'<text x="200" y="200" font-family="system-ui,sans-serif" font-size="11" text-anchor="middle" fill="#94a3b8">'
            f'Brak pliku — podłącz dysk ze zdjęciami</text></svg>').encode("utf-8")


# --- odpowiedzi serwera --------------------------------------------------------------------------------------------------
def odpowiedz_get(katalog, rel: str, q: dict, korzenie: list[str], szukaj=None, biblioteka=None, ukryte=()) -> tuple:
    """Co odpowiedzieć na GET /podroze/<rel>. Zwraca:
    ("plik", Path, typ, cache) | ("bajty", dane, typ) | ("json", obiekt) | ("brak",) | ("zabronione",).
    `ukryte` — ścieżki zdjęć, których nie pokazujemy (telefon: ukryte albumy)."""
    if rel == "api/version":
        return ("json", wersja(katalog))
    if rel == "api/user-photos":
        p = zdjecia_json(katalog)
        return ("plik", p, "application/json; charset=utf-8", "no-cache") if p else ("json", {"error": "No indexed photos found"}, 404)
    if rel == "api/library-photos" and biblioteka:
        zdj = biblioteka.podroze_zdjecia((q.get("od") or [""])[0], (q.get("do") or [""])[0], (q.get("wyprawa") or [""])[0])
        return ("json", [z for z in zdj if z["filePath"] not in ukryte] if ukryte else zdj)
    if rel == "api/library-counts" and biblioteka:   # liczba zdjęć i okładki wszystkich wypraw naraz
        return ("json", biblioteka.podroze_liczniki(ukryte))
    if rel == "api/library-best" and biblioteka:     # ⭐ najlepsze zdjęcia wyprawy: pierwsze pytanie zaczyna wybieranie
        from . import wspomnienia
        ile = (q.get("ile") or ["24"])[0]
        return ("json", wspomnienia.najlepsze_w_tle(biblioteka, (q.get("wyprawa") or [""])[0], int(ile) if ile.isdigit() else 24, ukryte or biblioteka.podroze_ukryte()))
    if rel == "api/library-dziennik" and biblioteka:   # 📖 zapisany dziennik albo ułożony z danych
        from . import dziennik
        d = dziennik.pobierz(biblioteka, (q.get("wyprawa") or [""])[0], bool(q.get("nowy")), ukryte)
        return ("json", d, 404 if "error" in d else 200)
    if rel == "api/library-offline" and biblioteka:  # 📱 wyprawa w jednym pliku: najpierw postęp i klucz, potem sam plik
        from . import wspomnienia
        if q.get("plik"):
            dane = wspomnienia.strona_plik(biblioteka, q["plik"][0])
            return ("bajty", dane, "text/html; charset=utf-8") if dane else ("brak",)
        return ("json", wspomnienia.strona_w_tle(biblioteka, (q.get("wyprawa") or [""])[0], ukryte or biblioteka.podroze_ukryte()))
    if rel == "api/library-twarz" and biblioteka:    # 👤 twarz podpisanej osoby na karcie wyprawy
        from . import wspomnienia
        id_ = (q.get("id") or ["0"])[0]
        dane = wspomnienia.twarz(biblioteka, int(id_) if id_.isdigit() else 0, (q.get("b") or [""])[0], ukryte)
        return ("bajty", dane, "image/jpeg") if dane else ("brak",)
    if rel == "api/library-mini" and biblioteka:
        try:
            dane = biblioteka.podroze_miniatura(int((q.get("id") or ["0"])[0]), (q.get("b") or [""])[0], bool(q.get("duza")), **({"okladka": True} if (q.get("duza") or [""])[0] == "2" else {}))
        except Exception:  # noqa: BLE001 — baza zajęta / plik niedostępny: zwykły brak miniatury, nie błąd serwera
            dane = None
        return ("bajty", dane, "image/jpeg") if dane else ("brak",)
    if rel == "api/photo":
        zadanie = (q.get("path") or q.get("file") or [""])[0]
        szybka = getattr(biblioteka, "podroze_z_pamieci", None) if q.get("mini") else None
        dane = szybka(zadanie) if szybka and zadanie not in ukryte else None
        if dane:
            return ("bajty", dane, "image/jpeg")
        p, kod = rozwiaz_zdjecie(zadanie, korzenie, katalog, szukaj)
        if p is None and q.get("zapas"):   # miniatura z dawnego importu, zapisana pod inną nazwą niż zdjęcie
            p = plik_danych(katalog, "thumbnails/" + q["zapas"][0])
            kod = "ok" if p else kod
        if kod == "zabronione":
            return ("zabronione",)
        if p is None or ukryte and str(p) in {str(Path(u).resolve()) for u in ukryte}:
            if q.get("okladka"):       # okładka wyprawy: aplikacja weźmie następne zdjęcie albo mapkę
                return ("brak",)
            if q.get("mini"):
                return ("bajty", ZNAK_BRAKU, "image/svg+xml; charset=utf-8")
            return ("bajty", zastepcze_svg(re.split(r"[\\/]", zadanie)[-1]), "image/svg+xml; charset=utf-8")
        importu = p.parent == folder_danych(katalog) / "thumbnails"   # bez zapisanego obrotu
        dane = szybka(str(p)) if szybka and not importu else None
        if dane:
            return ("bajty", dane, "image/jpeg")
        if (q.get("mini") or importu) and hasattr(biblioteka, "podroze_mini"):
            dane = biblioteka.podroze_mini(p, importu)
            if dane:
                return ("bajty", dane, "image/jpeg")
        return ("plik", p, ZDJECIA[p.suffix.lower()], "private, max-age=86400")
    if rel.startswith("api/"):
        return ("brak",)
    d = plik_danych(katalog, rel)
    if d:
        typ = ZDJECIA.get(d.suffix.lower()) or _TYPY_STATYCZNE.get(d.suffix.lower(), "application/octet-stream")
        return ("plik", d, typ, "private, max-age=3600" if rel.startswith("thumbnails/") else "no-cache")
    # pliki aplikacji (HTML/JS/CSS) — tylko z katalogu ui/podroze, nigdy spoza niego
    p = (UI_PODROZE / rel).resolve()
    if rel and UI_PODROZE.resolve() in p.parents and p.suffix in _TYPY_STATYCZNE and p.is_file():
        return ("plik", p, _TYPY_STATYCZNE[p.suffix], "no-cache")
    return ("brak",)


def wyslij_plik(h, sciezka: Path, typ: str, cache: str = "no-cache") -> None:
    """Plik z obsługą zakresów (Range) i bez wczytywania całości do pamięci (dane podróży mają dziesiątki MB)."""
    try:
        rozm = os.path.getsize(sciezka)
    except OSError:
        h.send_response(404)
        h.send_header("Content-Length", "0")
        h.end_headers()
        return
    start, koniec = 0, max(0, rozm - 1)
    m = re.match(r"bytes=(\d*)-(\d*)", h.headers.get("Range", ""))
    if m and (m.group(1) or m.group(2)) and rozm:
        if m.group(1):
            start = int(m.group(1))
            koniec = min(int(m.group(2)) if m.group(2) else rozm - 1, rozm - 1)
        else:
            start = max(0, rozm - int(m.group(2)))
        if start > koniec:
            h.send_response(416)
            h.send_header("Content-Range", f"bytes */{rozm}")
            h.end_headers()
            return
        h.send_response(206)
        h.send_header("Content-Range", f"bytes {start}-{koniec}/{rozm}")
    else:
        h.send_response(200)
    dlugosc = koniec - start + 1 if rozm else 0
    h.send_header("Content-Type", typ)
    h.send_header("Accept-Ranges", "bytes")
    h.send_header("Content-Length", str(dlugosc))
    h.send_header("Cache-Control", cache)
    h.end_headers()
    if h.command == "HEAD" or not dlugosc:
        return
    with open(sciezka, "rb") as f:
        f.seek(start)
        zostalo = dlugosc
        while zostalo > 0:
            kawalek = f.read(min(1 << 16, zostalo))
            if not kawalek:
                break
            h.wfile.write(kawalek)
            zostalo -= len(kawalek)
