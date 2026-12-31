"""Przeglądarka — dodatki: albumy samouzupełniające się, papiery (paragony, faktury…), największe pliki, podsumowanie
miesiąca, film ze zdjęć z muzyką i zmniejszanie dużych filmów.

Dłuższe prace (film, zmniejszanie) idą po jednej naraz w tle; stan: GET /api/g/zadanie.
"""

from __future__ import annotations

import hashlib
import io
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from . import filmy, indeks, odzyskane, plik_json
from .logi import LOG

KATALOG: Path | None = None
PO_ZMIANIE = None      # funkcja(usunięte ścieżki) — pozostałe bazy i widoki (ustawia aplikacja)

# --- 🔎 albumy samouzupełniające się: zapisane wyszukiwania -------------------------------------------------------------
SCHEMAT = "CREATE TABLE IF NOT EXISTS g_szukania (id INTEGER PRIMARY KEY AUTOINCREMENT, nazwa TEXT NOT NULL, q TEXT NOT NULL, czas REAL NOT NULL)"


def szukania(db) -> list[dict]:
    db.execute(SCHEMAT)
    return [{"id": r[0], "nazwa": r[1], "q": r[2]} for r in db.execute("SELECT id, nazwa, q FROM g_szukania ORDER BY czas DESC")]


def szukanie_zapisz(g, nazwa: str, q: str) -> dict:
    q, nazwa = " ".join(str(q).split())[:200], " ".join(str(nazwa).split())[:80]
    if not q:
        return {"blad": "Najpierw coś wyszukaj."}
    db = g._db()
    try:
        db.execute(SCHEMAT)
        r = db.execute("INSERT INTO g_szukania(nazwa, q, czas) VALUES (?,?,?)", (nazwa or q, q, time.time())).lastrowid
        db.commit()
        return {"id": r, "nazwa": nazwa or q, "q": q}
    finally:
        db.close()


def szukanie_usun(g, id_: int) -> dict:
    db = g._db()
    try:
        db.execute(SCHEMAT)
        db.execute("DELETE FROM g_szukania WHERE id=?", (int(id_),))
        db.commit()
        return {"ok": True}
    finally:
        db.close()


# --- 🧾 papiery i 🐘 największe -------------------------------------------------------------------------------------------
PAPIERY = {   # nazwa, słowa w odczytanym tekście, opis dla wyszukiwania po treści
    "wszystkie": ("Dokumenty", "", "dokument tekst kartka papieru"),
    "paragony": ("Paragony", r"paragon|fiskaln|sprzeda[żz] opodatk|suma pln|receipt|recibo|ticket|\bnif\b", "paragon ze sklepu"),
    "faktury": ("Faktury i rachunki", r"faktur|rachunek|invoice|factura|fatura|nabywca|sprzedawca", "faktura rachunek"),
    "bilety": ("Bilety i rezerwacje", r"bilet|boarding|ticket|rezerwac|booking|\blot\b|flight|peron", "bilet karta pokładowa"),
    "umowy": ("Umowy i pisma", r"umow|agreement|contract|podpis|o[śs]wiadcz|wniosek|zaświadcz|decyzj", "umowa pismo urzędowe"),
    "zdrowie": ("Zdrowie", r"recept|pacjent|badani|skierowani|laborator|szczepi|lekarz|wynik", "recepta wyniki badań"),
    "gwarancje": ("Gwarancje i instrukcje", r"gwaranc|warranty|instrukcj|serial|nr seryjny|model", "karta gwarancyjna instrukcja obsługi"),
}


def _teksty(db) -> dict[str, str]:
    """Tekst odczytany ze zdjęć: wspólny indeks wszystkich projektów + analiza tej bazy."""
    w = dict(indeks.teksty())
    if "ocr_tekst" in {r[1] for r in db.execute("PRAGMA table_info(analiza)")}:
        w.update((r[0], r[1]) for r in db.execute("SELECT sciezka, ocr_tekst FROM analiza WHERE ocr_znaki >= 20"))
    return w


def lista(g, typ: str, kat: str, od: int, ile: int) -> dict:
    from . import galeria
    w, arg = g._warunek(raw=typ == "najwieksze")
    db = g._db()
    try:
        baza = "FROM pliki WHERE rodzaj IN ('zdjecie','film') "
        if typ == "najwieksze":
            film = " AND rodzaj='film'" if kat == "filmy" else " AND rodzaj='zdjecie'" if kat == "zdjecia" else ""
            sql, a, porz, nazwa = f"{baza}{film} {w}", arg, "rozmiar DESC", "Zjadacze miejsca"
        else:
            nazwa, wz, opis = PAPIERY.get(kat) or PAPIERY["wszystkie"]
            t = _teksty(db)
            r = re.compile(wz, re.I)
            sciezki = {s for s, x in t.items() if len(x or "") >= 60 and (not wz or r.search(x))}
            if not wz:   # także wskazane przez Ciebie i leżące w folderach „Dokumenty”
                sciezki |= {x[0] for x in db.execute("SELECT sciezka FROM decyzje_dok WHERE dokument=1")}
                sciezki |= {x[0] for x in db.execute("SELECT sciezka FROM pliki WHERE rodzaj='zdjecie' AND lower(wzgledna) LIKE '%dokument%'")}
            from . import tresc
            if tresc.gotowe():
                try:
                    dozw = {x[0] for x in db.execute(f"SELECT sciezka {baza} AND rodzaj='zdjecie' {w}", arg)}
                    sciezki |= {s for s, _ in tresc.podobne(opis, dozw)[:300]}
                except Exception:  # noqa: BLE001 — bez modelu zostaje tekst z OCR
                    LOG.exception("Papiery: wyszukiwanie po treści")
            sciezki -= {x[0] for x in db.execute("SELECT sciezka FROM decyzje_dok WHERE dokument=0")}
            db.execute("CREATE TEMP TABLE IF NOT EXISTS t_papiery (sciezka TEXT PRIMARY KEY)")
            db.executemany("INSERT OR IGNORE INTO t_papiery VALUES (?)", [(s,) for s in sciezki])
            sql, a, porz = f"{baza} AND sciezka IN (SELECT sciezka FROM t_papiery) {w}", arg, f"data {g._kier('nowe')}"
        razem, bajty = db.execute(f"SELECT COUNT(*), COALESCE(SUM(rozmiar), 0) {sql}", a).fetchone()
        wiersze = [dict(r) for r in db.execute(f"SELECT {galeria._KOLUMNY} {sql} ORDER BY {porz} LIMIT ? OFFSET ?", [*a, int(ile), int(od)])]
    finally:
        db.close()
    return {"razem": razem, "bajty": bajty, "pliki": [galeria._nazwa(r) for r in wiersze], "nazwa": nazwa, "kat": kat,
            "kategorie": [{"klucz": k, "nazwa": v[0]} for k, v in PAPIERY.items()] if typ == "papiery" else []}


def zjadacze(g) -> dict:
    """Foldery zajmujące najwięcej: [(folder, pliki, bajty)] i podział na zdjęcia / filmy."""
    w, arg = g._warunek(raw=True)
    db = g._db()
    try:
        foldery: dict[str, list] = {}
        rodz: dict[str, list] = {}
        for sc, r, b in db.execute(f"SELECT sciezka, rodzaj, rozmiar FROM pliki WHERE rodzaj IN ('zdjecie','film') {w}", arg):
            for d, k in ((foldery, re.split(r"[\\/][^\\/]*$", sc)[0]), (rodz, r)):
                x = d.setdefault(k, [0, 0])
                x[0] += 1
                x[1] += b
    finally:
        db.close()
    naj = sorted(foldery.items(), key=lambda x: -x[1][1])[:12]
    return {"foldery": [{"f": f, "n": n, "bajty": b} for f, (n, b) in naj], "rodzaje": {k: {"n": n, "bajty": b} for k, (n, b) in rodz.items()},
            "odzyskane": odzyskane.stan()}


# --- 📅 podsumowanie miesiąca ------------------------------------------------------------------------------------------------
def podsumowanie(g, miesiac: str, podroze_: bool) -> dict:
    from . import galeria, miejsca
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", miesiac or ""):
        t = time.localtime()
        r, m = (t.tm_year, t.tm_mon - 1) if t.tm_mon > 1 else (t.tm_year - 1, 12)
        miesiac = f"{r}-{m:02d}"
    w, arg = g._warunek()
    db = g._db()
    try:
        wiersze = [dict(r) for r in db.execute(f"SELECT {galeria._KOLUMNY}, sciezka FROM pliki WHERE rodzaj IN ('zdjecie','film') {w} "
                                               "AND substr(data, 1, 7) = ? ORDER BY data", [*arg, miesiac])]
        rok_temu = f"{int(miesiac[:4]) - 1}{miesiac[4:]}"
        rok = db.execute(f"SELECT COUNT(*) FROM pliki WHERE rodzaj IN ('zdjecie','film') {w} AND substr(data, 1, 7) = ?", [*arg, rok_temu]).fetchone()[0]
        ulub = {r[0] for r in db.execute("SELECT sciezka FROM g_ulubione")}
        oceny = dict(db.execute("SELECT sciezka, ocena FROM g_oceny WHERE ocena > 0").fetchall())
    finally:
        db.close()
    dni: dict[str, int] = {}
    msc: dict[str, int] = {}
    for r in wiersze:
        dni[r["data"][:10]] = dni.get(r["data"][:10], 0) + 1
        if r["lat"] is not None:
            e = galeria._nazwa_miejsca(miejsca.etykieta(r["lat"], r["lon"]))
            msc[e] = msc.get(e, 0) + 1
    # wybór: ulubione i najwyżej ocenione, potem po jednym zdjęciu z dni, w których było ich najwięcej
    zdj = [r for r in wiersze if r["rodzaj"] == "zdjecie" and not r["dokument"]]
    wyb = sorted((r for r in zdj if r["sciezka"] in ulub or r["sciezka"] in oceny), key=lambda r: -(oceny.get(r["sciezka"], 0) + 3 * (r["sciezka"] in ulub)))[:12]
    wedlug: dict[str, list] = {}
    for r in zdj:
        wedlug.setdefault(r["data"][:10], []).append(r)
    for d in sorted(wedlug, key=lambda d: -len(wedlug[d])):
        if len(wyb) >= 12:
            break
        k = wedlug[d][len(wedlug[d]) // 2]
        if k not in wyb:
            wyb.append(k)
    wyb.sort(key=lambda r: r["data"])
    for r in wyb:
        r.pop("sciezka")
    o = {"miesiac": miesiac, "zdjecia": sum(r["rodzaj"] == "zdjecie" for r in wiersze), "filmy": sum(r["rodzaj"] == "film" for r in wiersze),
         "rok_temu": rok, "dni": len(dni), "miejsca": sorted(({"nazwa": k, "n": n} for k, n in msc.items()), key=lambda x: -x["n"])[:6],
         "rekord": max(({"data": d, "n": n} for d, n in dni.items()), key=lambda x: x["n"], default=None),
         "wybrane": [galeria._nazwa(r) for r in wyb], "odzyskane": odzyskane.stan()["miesiace"].get(miesiac, 0), "km": None, "wyprawy": []}
    if podroze_ and KATALOG:
        from . import podroze
        try:
            t = plik_json.czytaj(podroze.folder_danych(KATALOG) / "sample-trips.json") or {}
            km = 0.0
            for x in t.get("trips", []):
                d = [y for y in x.get("days") or [] if str(y.get("date", "")).startswith(miesiac)]
                if d:
                    km += sum(max(float(y.get("walkDistanceKm") or 0), sum(float(s.get("distanceKm") or 0) for s in y.get("mountainTracks") or [])) for y in d)
                    o["wyprawy"].append(str(x.get("title") or ""))
            o["km"] = round(km, 1)
        except (ValueError, OSError, TypeError):
            pass
    return o


# --- zadania w tle ----------------------------------------------------------------------------------------------------------------
_BLOKADA = threading.Lock()
_PRZERWIJ = threading.Event()
_STAN: dict = {"trwa": False, "co": "", "opis": "", "postep": 0.0, "blad": "", "wynik": None}


class Przerwano(Exception):
    pass


def zadanie() -> dict:
    with _BLOKADA:
        return dict(_STAN)


def przerwij() -> None:
    _PRZERWIJ.set()


def _ustaw(**z) -> None:
    with _BLOKADA:
        _STAN.update(z)


def _start(co: str, opis: str, f) -> dict:
    with _BLOKADA:
        if _STAN["trwa"]:
            return {"blad": "Poczekaj, aż skończy się poprzednie zadanie."}
        _STAN.update(trwa=True, co=co, opis=opis, postep=0.0, blad="", wynik=None)
        _PRZERWIJ.clear()

    def praca():
        try:
            _ustaw(trwa=False, postep=1.0, wynik=f())
        except Przerwano:
            _ustaw(trwa=False, blad="Przerwano. Oryginalne pliki są bez zmian.")
        except Exception as e:  # noqa: BLE001 — błąd widać w oknie
            LOG.exception("Zadanie: %s", co)
            _ustaw(trwa=False, blad=str(e) or type(e).__name__)
    threading.Thread(target=praca, daemon=True, name=f"dodatki-{co}").start()
    return {"ok": True}


def _ffmpeg(arg: list[str], czas: float, od: float = 0.0, zakres: float = 1.0) -> None:
    """Uruchamia ffmpeg, śledzi postęp (time=…) i reaguje na „Przerwij”."""
    p = subprocess.Popen([filmy.ffmpeg(), "-hide_banner", "-y", "-progress", "pipe:1", "-nostats", "-loglevel", "error", *arg],
                         stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=filmy._BEZ_OKNA)
    bledy: list[bytes] = []
    cz = threading.Thread(target=lambda: bledy.append(p.stderr.read()), daemon=True)
    cz.start()
    try:
        for lin in p.stdout:
            if _PRZERWIJ.is_set():
                raise Przerwano
            m = re.match(rb"out_time_us=(\d+)", lin)
            if m and czas > 0:
                _ustaw(postep=round(od + zakres * min(1.0, int(m.group(1)) / 1e6 / czas), 3))
        p.wait()
    finally:
        if p.poll() is None:
            p.kill()
            p.wait()
    cz.join(5)
    if p.returncode:
        raise RuntimeError("Nie udało się przerobić filmu: " + (b"".join(bledy).decode(errors="replace").strip()[-200:] or "nieznany błąd"))


# --- 🎬 film ze zdjęć -----------------------------------------------------------------------------------------------------------------
FPS, PRZEJSCIE = 25, 0.8


def _klatka(sc: str, rodzaj: str, szer: int, wys: int):
    """Zdjęcie na całą klatkę, a wolne miejsce wypełnia jego rozmyte tło (pionowe zdjęcia bez czarnych pasów)."""
    from PIL import Image, ImageFilter, ImageOps

    from . import analiza
    if rodzaj == "film":
        j = filmy.klatka(sc, szer=szer)
        if not j:
            raise ValueError("nie da się odczytać filmu")
        im = Image.open(io.BytesIO(j)).convert("RGB")
    else:
        im = analiza._obraz_do_tekstu(sc, bok=max(szer, wys)).convert("RGB")
    tlo = ImageOps.fit(im.resize((max(1, im.width // 8), max(1, im.height // 8))), (szer // 8, wys // 8)).filter(ImageFilter.GaussianBlur(6))
    tlo = tlo.resize((szer, wys), Image.BICUBIC).point(lambda v: v * 0.55)
    im = ImageOps.contain(im, (szer, wys), Image.LANCZOS)
    tlo.paste(im, ((szer - im.width) // 2, (wys - im.height) // 2))
    return tlo


def _film(pliki: list[tuple[str, str]], cel: str, sekundy: float, muzyka: str | None, szer: int = 1920, wys: int = 1080) -> int:
    def kroki():
        for i, (sc, rodz) in enumerate(pliki):
            try:
                yield sekundy, _klatka(sc, rodz, szer, wys)
            except Exception as e:  # noqa: BLE001 — jedno uszkodzone zdjęcie nie psuje filmu
                LOG.info("Film: pomijam %s: %s", sc, e)
    return _koduj(kroki(), len(pliki), len(pliki) * sekundy, cel, muzyka, szer, wys)


def _koduj(kroki, ile: int, dl: float, cel: str, muzyka: str | None, szer: int, wys: int, od: float = 0.0) -> int:
    """Film z kroków: (sekundy, obraz) albo ("ruch", kolejne klatki); między krokami przenikanie. `od` — ile postępu już było."""
    from PIL import Image
    przej = round(PRZEJSCIE * FPS)
    tmp = cel + ".part"
    wejscie = ["-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{szer}x{wys}", "-r", str(FPS), "-i", "pipe:0"]
    if muzyka:   # utwór powtarza się do końca zdjęć; cichnie razem z ostatnim
        wejscie += ["-stream_loop", "-1", "-i", muzyka, "-map", "0:v", "-map", "1:a", "-af", f"afade=t=in:d=1,afade=t=out:st={max(0.0, dl - 3):.2f}:d=3",
                    "-c:a", "aac", "-b:a", "192k", "-shortest"]
    p = subprocess.Popen([filmy.ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", *wejscie, "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                          "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-f", "mp4", tmp],
                         stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, creationflags=filmy._BEZ_OKNA)
    bledy: list[bytes] = []
    cz = threading.Thread(target=lambda: bledy.append(p.stderr.read()), daemon=True)
    cz.start()
    uzyte = 0

    def klatka(im) -> None:
        if _PRZERWIJ.is_set():
            raise Przerwano
        p.stdin.write(im if isinstance(im, bytes) else im.tobytes())
    try:
        poprz = Image.new("RGB", (szer, wys))
        for i, (jak, tresc) in enumerate(kroki):
            klatki = iter(tresc) if jak == "ruch" else None
            nast = next(klatki) if klatki else tresc
            for k in range(1, przej + 1):
                klatka(Image.blend(poprz, nast, k / przej))
            if klatki:
                for nast in klatki:  # noqa: B020 — ostatnia klatka ruchu przenika w następny krok
                    klatka(nast)
            else:
                b = nast.tobytes()
                for _ in range(max(1, round((jak - PRZEJSCIE) * FPS))):
                    klatka(b)
            poprz, uzyte = nast, uzyte + 1
            _ustaw(postep=round(od + (1 - od) * (i + 1) / ile * .97, 3))
        for k in range(1, przej + 1):
            klatka(Image.blend(poprz, Image.new("RGB", (szer, wys)), k / przej))
        p.stdin.close()
        p.wait()
        cz.join(5)
        if p.returncode or not uzyte:
            raise RuntimeError("Nie udało się zrobić filmu: " + (b"".join(bledy).decode(errors="replace").strip()[-200:] or "żadnego zdjęcia nie da się odczytać"))
        os.replace(tmp, cel)
    except BrokenPipeError:
        cz.join(5)
        raise RuntimeError("Nie udało się zrobić filmu: " + b"".join(bledy).decode(errors="replace").strip()[-200:]) from None
    finally:
        if p.poll() is None:
            p.kill()
            p.wait()
        if os.path.exists(tmp):
            os.remove(tmp)
    return uzyte


def _pamiec() -> Path:
    f = Path(tempfile.gettempdir()) / "katalogator-dodatki"
    f.mkdir(exist_ok=True)
    for p in f.iterdir():   # próbki i muzyka starsze niż doba
        try:
            if time.time() - p.stat().st_mtime > 86400:
                p.unlink()
        except OSError:
            pass
    return f


def muzyka_przyjmij(strumien, dlugosc: int, nazwa: str) -> dict:
    roz = os.path.splitext(nazwa)[1].lower()
    if roz not in (".mp3", ".m4a", ".aac", ".wav", ".ogg", ".flac", ".opus", ".wma"):
        return {"blad": "To nie jest plik z muzyką (MP3, M4A, WAV, OGG, FLAC)."}
    if not 0 < dlugosc <= 300 << 20:
        return {"blad": "Plik z muzyką jest pusty albo większy niż 300 MB."}
    h = hashlib.sha1()
    p = _pamiec() / f"muzyka-{time.time_ns()}{roz}"
    with open(p, "wb") as f:
        while dlugosc > 0:
            k = strumien.read(min(1 << 20, dlugosc))
            if not k:
                raise ConnectionError("przerwane wysyłanie")
            f.write(k)
            h.update(k)
            dlugosc -= len(k)
    return {"klucz": p.name}


def film_ze_zdjec(g, ids: list[int], tytul: str, sekundy: float, muzyka: str, cel: str) -> dict:
    if not filmy.ffmpeg():
        return {"blad": "Brak składnika ffmpeg. Zainstaluj program z pliku Setup."}
    pliki = [(r["sciezka"], r["rodzaj"]) for r in (g._wiersz(i) for i in ids[:500]) if r]
    if not pliki:
        return {"blad": "Zaznacz zdjęcia do filmu."}
    m = _utwor(muzyka)
    if m == "":
        return {"blad": "Wybierz muzykę jeszcze raz."}
    docel = _docelowy(tytul, cel)
    sekundy = min(12.0, max(1.5, float(sekundy or 4)))

    def praca():
        return _gotowy_film(docel, _film(pliki, str(docel), sekundy, m))
    return _start("film", f"Film z {len(pliki)} zdjęć", praca)


def film_wyprawy(tytul: str, przygotuj, muzyka: str, cel: str) -> dict:
    """🎬 Film z wyprawy: `przygotuj(szer, wys)` (w tle) oddaje kroki, długość i ich liczbę."""
    if not filmy.ffmpeg():
        return {"blad": "Brak składnika ffmpeg. Zainstaluj program z pliku Setup."}
    m = _utwor(muzyka)
    if m == "":
        return {"blad": "Wybierz muzykę jeszcze raz."}
    docel = _docelowy(tytul, cel)

    def praca():
        kroki, dl, ile = przygotuj(1920, 1080)
        return _gotowy_film(docel, _koduj(kroki, ile, dl, str(docel), m, 1920, 1080, 0.3))
    return _start("film", f"Film: {tytul}", praca)


def _utwor(muzyka: str) -> str | None:
    """Wgrany plik z muzyką; None = bez muzyki, "" = pliku już nie ma."""
    if not muzyka:
        return None
    m = _pamiec() / os.path.basename(muzyka)
    return str(m) if m.name.startswith("muzyka-") and m.is_file() else ""


def _docelowy(tytul: str, cel: str) -> Path:
    from . import planista
    folder = Path(cel) / "Filmy" / "Ze zdjęć" if cel and os.path.isdir(cel) else (Path(KATALOG) if KATALOG else Path.home()) / "filmy"
    folder.mkdir(parents=True, exist_ok=True)
    nazwa = planista.czysta_nazwa(" ".join(str(tytul or "").split())[:80] or f"Film {time.strftime('%Y-%m-%d')}")
    docel, i = folder / f"{nazwa}.mp4", 2
    while docel.exists():
        docel, i = folder / f"{nazwa} ({i}).mp4", i + 1
    return docel


def _gotowy_film(docel: Path, zdjec: int) -> dict:
    if PO_ZMIANIE:
        PO_ZMIANIE([])
    return {"plik": docel.name, "folder": str(docel.parent), "zdjec": zdjec, "bajty": docel.stat().st_size, "klucz": _wydaj(str(docel))}


_WYDANE: dict[str, str] = {}   # gotowe filmy do pobrania: klucz → ścieżka (tylko pliki, które sam program zrobił)


def _wydaj(sciezka: str) -> str:
    k = hashlib.sha1(f"{sciezka}{time.time_ns()}".encode()).hexdigest()[:20]
    _WYDANE[k] = sciezka
    return k


def gotowy(klucz: str) -> str | None:
    return _WYDANE.get(klucz)


# --- 🗜 zmniejszanie filmów -----------------------------------------------------------------------------------------------------------
JAKOSCI = {"wysoka": (1920, 23), "srednia": (1280, 24), "mala": (854, 26)}   # dłuższy bok, CRF
PROBKA = 6.0


def _kodowanie(jakosc: str) -> list[str]:
    bok, crf = JAKOSCI.get(jakosc) or JAKOSCI["wysoka"]
    skala = f"scale='if(gte(iw,ih),min({bok},iw),-2)':'if(gte(iw,ih),-2,min({bok},ih))',scale=trunc(iw/2)*2:trunc(ih/2)*2,format=yuv420p"
    return ["-map", "0:v:0", "-map", "0:a:0?", "-sn", "-dn", "-vf", "yadif=deint=interlaced," + skala, "-c:v", "libx264", "-preset", "medium", "-crf", str(crf),
            "-c:a", "aac", "-b:a", "160k"]


def _probka_plik(r, jakosc: str) -> Path:
    k = hashlib.sha1("|".join((r["sciezka"], str(r["rozmiar"]), jakosc)).encode()).hexdigest()[:20]
    return _pamiec() / f"probka-{k}.mp4"


def probka(g, id_: int, jakosc: str) -> dict:
    """Kilka sekund ze środka filmu w nowej jakości i w oryginale (do porównania) + szacunek całego rozmiaru."""
    r = g._wiersz(id_)
    if not r or r["rodzaj"] != "film":
        return {"blad": "Nie ma takiego filmu."}
    if not filmy.ffmpeg():
        return {"blad": "Brak składnika ffmpeg. Zainstaluj program z pliku Setup."}
    i = filmy.informacje(r["sciezka"])
    czas = i.get("czas") or 0
    if not czas:
        return {"blad": "Nie da się odczytać tego filmu."}
    ss, t = max(0.0, czas / 2 - PROBKA / 2), min(PROBKA, czas)
    for j, arg in ((jakosc, _kodowanie(jakosc)), ("oryginal", ["-map", "0:v:0", "-vf", "yadif=deint=interlaced,scale=trunc(iw/2)*2:trunc(ih/2)*2,format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", "14", "-an"])):
        p = _probka_plik(r, j)
        if not p.is_file():
            tmp = f"{p}.{threading.get_ident()}.part"
            w = subprocess.run([filmy.ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{ss:.2f}", "-i", r["sciezka"], "-t", f"{t:.2f}", *arg, "-movflags", "+faststart", "-f", "mp4", tmp],
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=300, creationflags=filmy._BEZ_OKNA)
            if w.returncode:
                return {"blad": "Nie udało się przygotować próbki: " + w.stderr.decode(errors="replace").strip()[-160:]}
            os.replace(tmp, p)
    return {"id": id_, "jakosc": jakosc, "rozmiar": r["rozmiar"], "szacunek": int(_probka_plik(r, jakosc).stat().st_size / t * czas), "czas": czas,
            "szer": i.get("szer"), "wys": i.get("wys"), "kodek": i.get("kodek")}


def probka_sciezka(g, id_: int, jakosc: str) -> str | None:
    r = g._wiersz(id_)
    p = _probka_plik(r, jakosc) if r else None
    return str(p) if p and p.is_file() else None


def zmniejsz(g, ids: list[int], jakosc: str) -> dict:
    """Nowa wersja filmu w miejscu starej; oryginał trafia do kosza programu (Odłożone/Usunięte) i można go przywrócić.
    Zamiana dopiero po sprawdzeniu: ta sama długość i dźwięk, a plik mniejszy o co najmniej 10%."""
    if not filmy.ffmpeg():
        return {"blad": "Brak składnika ffmpeg. Zainstaluj program z pliku Setup."}
    if jakosc not in JAKOSCI:
        return {"blad": "Nieznana jakość."}
    wiersze = [r for r in (g._wiersz(i) for i in ids[:200]) if r and r["rodzaj"] == "film"]
    if not wiersze:
        return {"blad": "Zaznacz filmy."}

    def praca():
        zrobione, przed, po, pominiete, cofnij = 0, 0, 0, [], []
        for i, r in enumerate(wiersze):
            if _PRZERWIJ.is_set():
                break
            nazwa = os.path.basename(r["sciezka"])
            _ustaw(opis=f"Zmniejszam {i + 1} z {len(wiersze)}: {nazwa}")
            try:
                w = _zmniejsz_jeden(g, r, jakosc, i / len(wiersze), 1 / len(wiersze))
            except Przerwano:
                break
            except Exception as e:  # noqa: BLE001 — następne filmy mogą się udać
                LOG.info("Zmniejszanie %s: %s", r["sciezka"], e)
                w = {"blad": str(e)}
            if w.get("ok"):
                zrobione, przed, po = zrobione + 1, przed + r["rozmiar"], po + w["bajty"]
                cofnij.append({"id": w["id"], "partia": w["partia"], "sciezka": w["sciezka"]})
            else:
                pominiete.append(f"{nazwa}: {w['blad']}")
        if zrobione == 0 and _PRZERWIJ.is_set():
            raise Przerwano
        return {"zrobione": zrobione, "przed": przed, "po": po, "pominiete": pominiete, "cofnij": cofnij}
    return _start("zmniejszanie", f"Zmniejszam filmy: {len(wiersze)}", praca)


def _zmniejsz_jeden(g, r, jakosc: str, od: float, zakres: float) -> dict:
    from . import skaner, usuwanie
    sc = r["sciezka"]
    i0 = filmy.informacje(sc)
    if not i0.get("czas"):
        return {"blad": "nie da się odczytać"}
    folder, nazwa = os.path.split(sc)
    if shutil.disk_usage(folder).free < r["rozmiar"] + 200 * 1024 ** 2:
        return {"blad": "za mało wolnego miejsca na tym dysku na nową wersję (oryginał zostaje do opróżnienia kosza)"}
    rdzen, roz = os.path.splitext(nazwa)
    tmp = os.path.join(folder, f".{rdzen}.katalogator-tmp")
    try:
        _ffmpeg(["-i", sc, *_kodowanie(jakosc), "-map_metadata", "0", "-movflags", "+faststart+use_metadata_tags", "-f", "mp4", tmp], i0["czas"], od, zakres)
        i1, nowy = filmy.informacje(tmp), os.path.getsize(tmp)
        if abs((i1.get("czas") or 0) - i0["czas"]) > max(1.0, i0["czas"] * .01) or bool(i0.get("dzwiek")) != bool(i1.get("dzwiek")):
            return {"blad": "nowa wersja jest niepełna, zostawiam oryginał"}
        if nowy > r["rozmiar"] * .9:
            return {"blad": "już jest mały, zostawiam oryginał"}
        os.utime(tmp, (os.path.getmtime(sc),) * 2)
        db = g._db()
        try:
            stary = dict(db.execute("SELECT * FROM pliki WHERE sciezka=?", (sc,)).fetchone())
            u = usuwanie.usun(db, [r["id"]])
            if not u.get("usuniete"):
                return {"blad": "nie udało się odłożyć oryginału"}
            cel, k = os.path.join(folder, rdzen + (roz if roz.lower() == ".mp4" else ".mp4")), 2
            while os.path.exists(cel):
                cel, k = os.path.join(folder, f"{rdzen} ({k}).mp4"), k + 1
            try:
                os.rename(tmp, cel)
            except OSError:
                usuwanie.cofnij(db, u["partia"])
                raise
            id_ = skaner.dodaj_plik(db, cel, stary["korzen"])
            # data i miejsce, które program znał (także ustawione ręcznie), albumy i ulubione zostają przy filmie
            db.execute("UPDATE pliki SET data=?, zrodlo_daty=?, lat=?, lon=?, aparat=coalesce(aparat, ?) WHERE rowid=?",
                       (stary["data"], stary["zrodlo_daty"], stary["lat"], stary["lon"], stary["aparat"], id_))
            if cel != sc:
                for t in ("g_ulubione", "g_album_pliki", "g_oceny"):
                    db.execute(f"UPDATE OR IGNORE {t} SET sciezka=? WHERE sciezka=?", (cel, sc))
            db.commit()
        finally:
            db.close()
        g._zapomnij_miniatury(id_)
        odzyskane.dodaj(-nowy)   # oryginał policzy się po usunięciu z kosza
        if PO_ZMIANIE:
            PO_ZMIANIE([sc] if cel != sc else [])
        return {"ok": True, "id": id_, "partia": u["partia"], "sciezka": cel, "bajty": nowy}
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
