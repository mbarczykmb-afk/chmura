"""Analiza zdjęć: wykrywanie zdjęć dokumentów, podobnych zdjęć i nieostrych.

Żeby nie czytać całych plików przez sieć, korzystamy z miniatury zapisanej przez aparat
w nagłówku EXIF (pierwsze ~256 KB pliku). Pełny obraz dekodujemy tylko, gdy jej brak.
Wyniki trafiają do tabeli `analiza` i są liczone ponownie tylko dla zmienionych plików.
Etap 3: zdjęcia podejrzane o bycie dokumentem czyta OCR (ocr.py) — odczytany tekst potwierdza dokument albo go
wyklucza (pasy, kafelki, żaluzje bez liter) i można go potem wyszukać.
"""

from __future__ import annotations

import io
import json
import logging
import operator
import re
import sqlite3
import threading
import zlib
from concurrent.futures import ThreadPoolExecutor

from PIL import Image, ImageChops, ImageFilter, ImageOps, ImageStat

from . import indeks
from .skaner import Przerwano

LOG = logging.getLogger("katalogator.analiza")

SCHEMAT = """
CREATE TABLE IF NOT EXISTS analiza (
    sciezka  TEXT PRIMARY KEY,
    rozmiar  INTEGER NOT NULL,
    mtime    REAL NOT NULL,
    dhash    TEXT,
    dokument REAL,
    ostrosc  REAL,
    szer     INTEGER,
    wys      INTEGER,
    blad     TEXT
);
CREATE TABLE IF NOT EXISTS podobne_pamiec (  -- policzone grupy podobnych: po ponownym uruchomieniu od razu
    klucz TEXT PRIMARY KEY,
    dane  BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS decyzje_dok (
    sciezka  TEXT PRIMARY KEY,
    dokument INTEGER NOT NULL
);
"""
NAGLOWEK = 256 * 1024
WERSJA_DOKUMENTOW = 3  # 1.25: bez faktur z długimi pasami (blacha, żaluzje). 2 — 1.4: kartka + drobne znaki w wierszach (wcześniej: jasność i wiersze na całym kadrze)
PROG_WSTEPNY = 0.45    # etap 1 (miniatura): jasne, mało kolorowe — tylko te sprawdzamy dokładniej
PROG_KANDYDAT = 0.6    # etap 2 (tekst): od tej oceny zdjęcie pokazujemy jako możliwy dokument
PROG_PEWNY = 0.8       # od tej — wstępnie zaznaczone
PROG_OCR = 0.35        # etap 3 (OCR): od tej oceny tekstu czytamy, co jest na zdjęciu
PROG_PODOBNE = 8       # maks. różnica bitów odcisku obrazu (wstępne dopasowanie)
PROG_SZAROSCI = 14     # maks. średnia różnica jasności podpisów 8×8 (0–255)
PROG_KOLORU = 16       # maks. średnia różnica kolorów podpisów 4×4
_ZRZUT = re.compile(r"screenshot|zrzut|screen_shot|scr_", re.IGNORECASE)
_ORIENTACJA = {2: (Image.Transpose.FLIP_LEFT_RIGHT,), 3: (Image.Transpose.ROTATE_180,),
               4: (Image.Transpose.FLIP_TOP_BOTTOM,), 5: (Image.Transpose.TRANSPOSE,),
               6: (Image.Transpose.ROTATE_270,), 7: (Image.Transpose.TRANSVERSE,),
               8: (Image.Transpose.ROTATE_90,)}


def przygotuj(db: sqlite3.Connection) -> None:
    db.executescript(SCHEMAT)
    kol = {r[1] for r in db.execute("PRAGMA table_info(analiza)")}
    for nazwa, typ in (("podpis", "TEXT"), ("tekst", "REAL"),  # kolumny od wersji 1.2.1
                       ("ocr_znaki", "INTEGER"), ("ocr_tekst", "TEXT")):  # 1.47: OCR (-1 = nie dało się przeczytać)
        if nazwa not in kol:
            db.execute(f"ALTER TABLE analiza ADD COLUMN {nazwa} {typ}")
    db.commit()


RAW = (".dng", ".cr2", ".cr3", ".nef", ".arw", ".orf", ".rw2", ".raf")   # surowe zdjęcia z aparatu


def podglad_raw(sciezka: str) -> Image.Image:
    """Największy zwykły JPEG osadzony w pliku RAW (dane z matrycy bywają zapisane jako JPEG bezstratny — tych nie czytamy)."""
    with open(sciezka, "rb") as f:
        dane = f.read(80 << 20)
    naj, i, prob, orientacja = None, dane.find(b"\xff\xd8\xff"), 0, 1
    try:
        with Image.open(io.BytesIO(dane[:NAGLOWEK])) as im:
            orientacja = im.getexif().get(0x0112, 1) or 1
    except Exception:  # noqa: BLE001 — nagłówek nie do odczytania: bez obrotu
        pass
    while i >= 0 and prob < 40:
        prob += 1
        try:
            im = Image.open(io.BytesIO(memoryview(dane)[i:]))
            if naj is None or im.size[0] * im.size[1] > naj.size[0] * naj.size[1]:
                im.draft("RGB", (1800, 1800))
                im.load()
                naj = im
        except Exception:  # noqa: BLE001 — przypadkowe bajty albo JPEG bezstratny
            pass
        i = dane.find(b"\xff\xd8\xff", i + 3)
    if naj is None:   # brak podglądu JPEG: niektóre DNG mają zwykły obraz TIFF
        naj = Image.open(io.BytesIO(dane))
    naj = naj.convert("RGB")
    for t in _ORIENTACJA.get(orientacja, ()):
        naj = naj.transpose(t)
    return naj


def miniatura(sciezka: str, min_bok: int = 100) -> tuple[Image.Image, tuple[int, int] | None]:
    """(mały obraz RGB we właściwej orientacji, rozmiar oryginału)."""
    with open(sciezka, "rb") as f:
        glowa = f.read(NAGLOWEK)
    rozmiar, orientacja, mini = None, 1, None
    try:
        with Image.open(io.BytesIO(glowa)) as im:
            rozmiar = im.size
            orientacja = im.getexif().get(0x0112, 1) or 1
    except Exception:
        pass
    if glowa[:2] == b"\xff\xd8":
        i = glowa.find(b"\xff\xd8\xff", 2)
        j = glowa.find(b"\xff\xd9", i + 2) if i > 0 else -1
        if i > 0 and j > 0:
            try:
                kandydat = Image.open(io.BytesIO(glowa[i:j + 2]))
                kandydat.load()
                if min(kandydat.size) >= min_bok * 0.75:
                    mini = kandydat.convert("RGB")
                    for t in _ORIENTACJA.get(orientacja, ()):
                        mini = mini.transpose(t)
            except Exception:
                mini = None
    if mini is None and sciezka.lower().endswith(RAW):   # surowe z aparatu: podgląd JPEG zapisany w środku pliku
        mini = podglad_raw(sciezka)
        rozmiar = rozmiar or mini.size
        mini.thumbnail((min_bok * 3, min_bok * 3))
    if mini is None:
        with Image.open(sciezka) as im:
            rozmiar = rozmiar or im.size
            im.draft("RGB", (min_bok * 3, min_bok * 3))
            mini = ImageOps.exif_transpose(im).convert("RGB")
            mini.thumbnail((min_bok * 3, min_bok * 3))
    return mini, rozmiar


def dhash(im: Image.Image) -> int:
    g = im.convert("L").resize((9, 8), Image.Resampling.BILINEAR)
    px = g.tobytes()
    bity = 0
    for y in range(8):
        for x in range(8):
            bity = (bity << 1) | (px[y * 9 + x] > px[y * 9 + x + 1])
    return bity


def ostrosc(im: Image.Image) -> float:
    g = im.convert("L")
    g.thumbnail((256, 256))
    return float(ImageStat.Stat(g.filter(ImageFilter.FIND_EDGES)).var[0])


def _ogr(x: float) -> float:
    return max(0.0, min(1.0, x))


def _rampa(x: float, od: float, do: float) -> float:
    return _ogr((x - od) / (do - od))


def _kartka(im: Image.Image, siatka: int = 48) -> tuple[float, float, tuple | None]:
    """Największy spójny obszar „kartki” (jasny i bez koloru — papier, także w cieniu).
    Zwraca (udział w kadrze, wypełnienie prostokąta, prostokąt 0..1)."""
    hsv = im.convert("RGB").filter(ImageFilter.BoxBlur(3)).convert("HSV")
    _, s, v = hsv.split()
    jasne = ImageOps.autocontrast(v, cutoff=1)  # względnie jasne: słabe światło / cień też się liczą
    maska = ImageChops.multiply(s.point(lambda x: 255 if x < 60 else 0), jasne.point(lambda x: 255 if x > 150 else 0))
    gw, gh = siatka, max(4, round(siatka * im.height / im.width))
    ok = [c > 170 for c in maska.resize((gw, gh), Image.Resampling.BOX).tobytes()]
    widz, najw = [False] * len(ok), []
    for st in range(len(ok)):
        if not ok[st] or widz[st]:
            continue
        stos, blob = [st], []
        widz[st] = True
        while stos:
            i = stos.pop()
            blob.append(i)
            x = i % gw
            for j in (i - 1 if x > 0 else -1, i + 1 if x < gw - 1 else -1, i - gw, i + gw):
                if 0 <= j < len(ok) and ok[j] and not widz[j]:
                    widz[j] = True
                    stos.append(j)
        if len(blob) > len(najw):
            najw = blob
    if not najw:
        return 0.0, 0.0, None
    xs, ys = [i % gw for i in najw], [i // gw for i in najw]
    x0, x1, y0, y1 = min(xs), max(xs) + 1, min(ys), max(ys) + 1
    return len(najw) / len(ok), len(najw) / ((x1 - x0) * (y1 - y0)), (x0 / gw, y0 / gh, x1 / gw, y1 / gh)


def ocena_dokumentu(im: Image.Image) -> float:
    """Etap 1 (miniatura z nagłówka), 0..1: czy jest tu kartka — jasny, bezbarwny, zwarty prostokąt z drobną
    teksturą (tekst). Dokument na ciemnym stole też przechodzi; ściana czy niebo bez tekstu — nie."""
    im = im.copy()
    im.thumbnail((300, 300))
    udzial, wyp, bb = _kartka(im, 32)
    if not bb:
        return 0.0
    g = im.convert("L")
    W, H = g.size
    c = g.crop((int(bb[0] * W), int(bb[1] * H), int(bb[2] * W), int(bb[3] * H)))
    tekstura = ImageChops.difference(c, c.filter(ImageFilter.BoxBlur(2))).point(
        lambda v: 255 if v > 10 else 0).tobytes().count(255) / max(1, c.width * c.height)
    return round(_rampa(udzial, 0.03, 0.08) * _rampa(wyp, 0.45, 0.6) * _rampa(tekstura, 0.05, 0.1), 3)


def podpis(im: Image.Image) -> str:
    """64 bajty jasności (8×8) + 48 bajtów koloru (4×4 RGB) — do potwierdzania podobieństwa."""
    return (im.convert("L").resize((8, 8), Image.Resampling.BOX).tobytes()
            + im.convert("RGB").resize((4, 4), Image.Resampling.BOX).tobytes()).hex()


def _roznice_podpisow(a: str, b: str) -> tuple[float, float]:
    return _roznice_bajtow(bytes.fromhex(a), bytes.fromhex(b))


def _roznice_bajtow(x: bytes, y: bytes) -> tuple[float, float]:
    szar = sum(map(abs, map(operator.sub, x[:64], y[:64]))) / 64
    kol = sum(map(abs, map(operator.sub, x[64:112], y[64:112]))) / 48
    return szar, kol


def _okresowosc(prof: list[float]) -> float:
    """Siła regularnego powtarzania się wierszy (tekst: wiersz, przerwa, wiersz…), 0–1."""
    n = len(prof)
    if n < 30:
        return 0.0
    sr = sum(prof) / n
    d = [v - sr for v in prof]
    war = sum(v * v for v in d)
    if war <= 1e-9:
        return 0.0
    ac = [sum(map(operator.mul, d, d[lag:])) / war for lag in range(min(90, n // 3))]  # map: kilka razy szybciej
    minimum = None
    for lag in range(2, len(ac)):
        if ac[lag] < 0 and (minimum is None or ac[lag] < ac[minimum]):
            minimum = lag
        elif minimum is not None and ac[lag] > ac[lag - 1] and ac[lag] > 0:
            break
    if minimum is None:  # brak naprzemienności — łagodne przejścia (niebo, sylwetka), nie tekst
        return 0.0
    return max(0.0, min(max(ac[minimum:]) - ac[minimum], 2.0) / 2)


def ocena_tekstu(im: Image.Image, bok: int = 1000, pasy: int = 6) -> float:
    """Etap 2 (obraz ~1000 px), 0..1 — czy to zdjęcie dokumentu:
    1) jest kartka (jasny, bezbarwny, zwarty prostokąt),
    2) na kartce jest tusz — ale nie za dużo (kratki, żaluzje, cegły),
    3) tusz tworzy drobne znaki (krótkie odcinki w obu kierunkach — litery, nie ciągłe linie czy okna),
    4) znaki układają się w regularne wiersze (w poziomie albo w pionie — kartka bokiem)."""
    im = im.convert("RGB")
    im.thumbnail((bok, bok))
    udzial, wyp, bb = _kartka(im)
    if not bb:
        return 0.0
    g = im.convert("L")
    W, H = g.size
    x0, y0, x1, y1 = bb
    mx, my = (x1 - x0) * 0.06, (y1 - y0) * 0.06  # bez krawędzi kartki
    c = g.crop((int((x0 + mx) * W), int((y0 + my) * H), int((x1 - mx) * W), int((y1 - my) * H)))
    if c.width < 40 or c.height < 40:
        return 0.0
    tusz = ImageChops.subtract(c.filter(ImageFilter.BoxBlur(8)), c).point(lambda v: 255 if v > 25 else 0)
    n = tusz.tobytes().count(255)
    udzial_tuszu = n / (c.width * c.height)
    biegi, okres = [], 0.0
    for t in (tusz, tusz.transpose(Image.Transpose.ROTATE_90)):
        poczatki = ImageChops.difference(t, ImageChops.offset(t, 1, 0)).tobytes().count(255) / 2
        biegi.append(n / max(1.0, poczatki))  # średnia długość odcinka tuszu w tym kierunku
        prof = t.resize((pasy, t.height), Image.Resampling.BOX).tobytes()
        for p in range(pasy):
            okres = max(okres, _okresowosc([prof[y * pasy + p] / 255 for y in range(t.height)]))
    s_kartka = _rampa(udzial, 0.04, 0.09) * _rampa(wyp, 0.35, 0.5)
    s_tusz = _rampa(udzial_tuszu, 0.012, 0.025) * (1 - _rampa(udzial_tuszu, 0.25, 0.35))
    s_znaki = 1 - _rampa(min(biegi), 4.5, 7.0)
    # litery są krótkie w OBU kierunkach; długie ciągłe pasy w jednym (falista blacha, żaluzje, deski, fugi
    # w kostce) to faktura, nie tekst
    s_znaki *= 1 - _rampa(max(biegi), 25.0, 60.0)
    s_wiersze = _rampa(okres, 0.25, 0.45)
    return round(s_kartka * s_tusz * s_znaki * s_wiersze, 3)


def _obraz_do_tekstu(sciezka: str, bok: int = 1000) -> Image.Image:
    if sciezka.lower().endswith(RAW):
        im = podglad_raw(sciezka)
        im.thumbnail((bok, bok))
        return im
    with Image.open(sciezka) as im:
        im.draft("RGB", (bok, bok))  # JPEG: dekodowanie od razu w zmniejszonej skali
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((bok, bok))
        return im


def _analizuj_plik(w) -> tuple:
    try:
        im, rozm = miniatura(w["sciezka"])
        h = dhash(im)
        return (w["sciezka"], w["rozmiar"], w["mtime"], f"{h:016x}", ocena_dokumentu(im), ostrosc(im),
                rozm[0] if rozm else im.width, rozm[1] if rozm else im.height, None, podpis(im), None)
    except Exception as e:
        if isinstance(e, OSError) and e.errno is not None:
            raise  # błąd dostępu (np. sieć) — nie zapisujemy, spróbujemy ponownie
        return (w["sciezka"], w["rozmiar"], w["mtime"], None, None, None, None, None,
                f"{type(e).__name__}: {e}"[:200], None, None)


def analizuj(db: sqlite3.Connection, postep=None, przerwij=None, watki: int = 4) -> dict:
    """Etap 1: miniatura z nagłówka (wszystkie zdjęcia). Etap 2: tekst na większym obrazie
    (tylko jasne kandydaty na dokumenty). Liczone są tylko nowe/zmienione zdjęcia."""
    przygotuj(db)
    from .skaner import Zatwierdzanie
    db.execute("CREATE TABLE IF NOT EXISTS analiza_meta (klucz TEXT PRIMARY KEY, wartosc TEXT)")
    w = db.execute("SELECT wartosc FROM analiza_meta WHERE klucz='wersja_dokumentow'").fetchone()
    if not w or int(w[0]) < WERSJA_DOKUMENTOW:  # nowy detektor dokumentów — przelicz oceny (decyzje zostają)
        if not w or int(w[0]) < 2:
            db.execute("UPDATE analiza SET podpis=NULL, tekst=NULL")  # stary etap 1 — wszystko od nowa
        else:
            db.execute("UPDATE analiza SET tekst=NULL")  # tylko etap 2 (kandydaci na dokumenty) — bez czytania reszty
        db.execute("INSERT OR REPLACE INTO analiza_meta VALUES ('wersja_dokumentow', ?)", (str(WERSJA_DOKUMENTOW),))
        db.commit()
    zatwierdz = Zatwierdzanie(db)
    wiersze = db.execute(
        """SELECT p.sciezka, p.rozmiar, p.mtime FROM pliki p
           LEFT JOIN analiza a ON a.sciezka = p.sciezka AND a.rozmiar = p.rozmiar AND a.mtime = p.mtime
           WHERE p.rodzaj = 'zdjecie' AND (a.sciezka IS NULL OR (a.blad IS NULL AND a.podpis IS NULL))"""
    ).fetchall()

    from .stabilnosc import Straznik
    straznik = Straznik([r[0] for r in db.execute("SELECT DISTINCT korzen FROM pliki")], przerwij,
                        getattr(postep, "czeka", None))

    # wspólny indeks: zdjęcia przeanalizowane w innym trybie / projekcie — bez czytania z dysku
    z_indeksu = indeks.pobierz("analiza", [(w["sciezka"], w["rozmiar"], w["mtime"]) for w in wiersze],
                               WERSJA_DOKUMENTOW)
    _KOL = ("sciezka", "rozmiar", "mtime", "dhash", "dokument", "ostrosc", "szer", "wys", "blad", "podpis", "tekst")

    def zadanie(w):
        if przerwij is not None and przerwij.is_set():
            raise Przerwano(w["sciezka"])
        zi = z_indeksu.get(w["sciezka"])
        if zi and (zi["podpis"] or zi["blad"]):
            return tuple(zi[k] for k in _KOL)
        try:
            return straznik.wykonaj(_analizuj_plik, w["sciezka"], w)
        except Przerwano:
            raise
        except OSError:
            return None  # brak dostępu — zostaje do następnej analizy

    if postep:
        postep("analiza zdjęć", 0, len(wiersze), 0)
    nowe: list[dict] = []
    with ThreadPoolExecutor(max_workers=watki) as pula:
        for i, wynik in enumerate(pula.map(zadanie, wiersze), 1):
            if wynik is None:
                continue
            db.execute("INSERT OR REPLACE INTO analiza(sciezka, rozmiar, mtime, dhash, dokument, ostrosc, szer, wys, "
                       "blad, podpis, tekst) VALUES (?,?,?,?,?,?,?,?,?,?,?)", wynik)
            if wynik[0] not in z_indeksu:
                nowe.append({**dict(zip(_KOL, wynik)), "wersja": WERSJA_DOKUMENTOW})
                if len(nowe) >= 200:
                    indeks.zapisz("analiza", nowe); nowe = []
            zatwierdz()
            if postep and i % 20 == 0:
                postep("analiza zdjęć", i, len(wiersze), 0)
    zatwierdz(wymus=True)
    indeks.zapisz("analiza", nowe)

    kandydaci = db.execute(
        f"""SELECT a.sciezka FROM analiza a JOIN pliki p ON {_AKTUALNE}
            WHERE a.dokument >= ? AND a.tekst IS NULL AND a.blad IS NULL""", (PROG_WSTEPNY,)).fetchall()

    def tekst(w):
        if przerwij is not None and przerwij.is_set():
            raise Przerwano(w[0])
        try:
            return w[0], ocena_tekstu(straznik.wykonaj(_obraz_do_tekstu, w[0], w[0]))
        except Przerwano:
            raise
        except Exception:
            return w[0], 0.0

    if postep:
        postep("szukanie tekstu (dokumenty)", 0, len(kandydaci), 0)
    with ThreadPoolExecutor(max_workers=watki) as pula:
        for i, (sc, t) in enumerate(pula.map(tekst, kandydaci), 1):
            db.execute("UPDATE analiza SET tekst=? WHERE sciezka=?", (t, sc))
            indeks.uzupelnij("analiza", sc, tekst=t)
            zatwierdz()
            if postep and i % 5 == 0:
                postep("szukanie tekstu (dokumenty)", i, len(kandydaci), 0)
    zatwierdz(wymus=True)
    _czytaj_tekst(db, straznik, postep, przerwij, zatwierdz)
    grupy_podobnych(db, postep=postep)  # liczone raz, tu — potem z pamięci
    return podsumowanie(db)


_AKTUALNE = "a.sciezka = p.sciezka AND a.rozmiar = p.rozmiar AND a.mtime = p.mtime"
# ocena „dokument” z OCR: dużo przeczytanych liter = dokument; wzór „jak wiersze tekstu” bez liter = nie dokument
OCENA_SQL = """CASE WHEN a.ocr_znaki IS NULL OR a.ocr_znaki < 0 THEN a.tekst
                    WHEN a.ocr_znaki >= 150 THEN MAX(COALESCE(a.tekst, 0), 0.9)
                    WHEN a.ocr_znaki >= 60 THEN MAX(COALESCE(a.tekst, 0), 0.7)
                    WHEN a.ocr_znaki < 10 THEN MIN(COALESCE(a.tekst, 0), 0.4)
                    ELSE a.tekst END"""


def _czytaj_tekst(db, straznik, postep, przerwij, zatwierdz) -> None:
    """Etap 3: OCR zdjęć z oceną tekstu od PROG_OCR — tylko jeszcze nieprzeczytanych (wznawialne)."""
    from . import ocr
    powod = ocr.dostepne()
    if powod:
        LOG.info("OCR pominięty: %s", powod)
        return
    wiersze = [tuple(r) for r in db.execute(
        f"""SELECT a.sciezka, a.rozmiar, a.mtime FROM analiza a JOIN pliki p ON {_AKTUALNE}
            WHERE a.tekst >= ? AND a.ocr_znaki IS NULL AND a.blad IS NULL""", (PROG_OCR,))]
    # przeczytane już w innym projekcie / trybie — ze wspólnego indeksu, bez czytania z dysku
    z_indeksu = indeks.pobierz("ocr", wiersze)
    for sc, zi in z_indeksu.items():
        db.execute("UPDATE analiza SET ocr_znaki=?, ocr_tekst=? WHERE sciezka=?", (zi["znaki"], zi["tekst"], sc))
    zatwierdz(wymus=True)
    rozm = {w[0]: w[1:] for w in wiersze}
    do_czytania = [w[0] for w in wiersze if w[0] not in z_indeksu]

    def czytaj(sc):
        if przerwij is not None and przerwij.is_set():
            raise Przerwano(sc)
        try:
            return sc, straznik.wykonaj(ocr.czytaj, sc, sc)
        except Przerwano:
            raise
        except OSError as e:
            if e.errno is not None:
                return sc, None  # brak dostępu (sieć) — spróbujemy przy następnej analizie
            return sc, {"znaki": -1, "tekst": None}
        except Exception as e:  # noqa: BLE001 — nietypowy plik: nie czytamy go w kółko
            LOG.info("OCR %s: %s", sc, e)
            return sc, {"znaki": -1, "tekst": None}

    if postep:
        postep("czytanie tekstu dokumentów (OCR)", 0, len(do_czytania), 0)
    with ThreadPoolExecutor(max_workers=2) as pula:  # dekodowanie obok czytania; samo OCR i tak po kolei
        for i, (sc, w) in enumerate(pula.map(czytaj, do_czytania), 1):
            if w is not None:
                db.execute("UPDATE analiza SET ocr_znaki=?, ocr_tekst=? WHERE sciezka=?", (w["znaki"], w["tekst"], sc))
                indeks.zapisz("ocr", [{"sciezka": sc, "rozmiar": rozm[sc][0], "mtime": rozm[sc][1], **w}])
                zatwierdz()
            if postep and i % 3 == 0:
                postep("czytanie tekstu dokumentów (OCR)", i, len(do_czytania), 0)
    zatwierdz(wymus=True)


def podsumowanie(db: sqlite3.Connection) -> dict:
    przygotuj(db)
    r = db.execute(f"SELECT COUNT(*) n FROM pliki p JOIN analiza a ON {_AKTUALNE} WHERE p.rodzaj='zdjecie'").fetchone()
    wsz = db.execute("SELECT COUNT(*) n FROM pliki WHERE rodzaj='zdjecie'").fetchone()
    return {"przeanalizowane": r["n"], "zdjecia": wsz["n"],
            "dokumenty": len(kandydaci_dokumentow(db, tylko_nowe=True)),
            "dokumenty_potwierdzone": db.execute("SELECT COUNT(*) FROM decyzje_dok WHERE dokument=1").fetchone()[0],
            "podobne_grupy": len(grupy_podobnych(db))}


# --- dokumenty ---------------------------------------------------------------------

def kandydaci_dokumentow(db: sqlite3.Connection, tylko_nowe: bool = False) -> list[dict]:
    przygotuj(db)
    wiersze = db.execute(
        f"""SELECT * FROM (SELECT p.rowid id, p.sciezka, p.wzgledna, p.data, COALESCE({OCENA_SQL}, 0) ocena,
                                  d.dokument decyzja, substr(a.ocr_tekst, 1, 160) ocr
            FROM pliki p JOIN analiza a ON {_AKTUALNE}
            LEFT JOIN decyzje_dok d ON d.sciezka = p.sciezka
            WHERE p.rodzaj='zdjecie') WHERE ocena >= ? OR decyzja = 1
            ORDER BY ocena DESC""", (PROG_KANDYDAT,)).fetchall()
    wynik = []
    for w in wiersze:
        if _ZRZUT.search(w["wzgledna"]):
            continue  # zrzuty ekranu zostają ze zdjęciami
        if tylko_nowe and w["decyzja"] is not None:
            continue
        d = dict(w)
        d["zaznacz"] = bool(w["decyzja"]) if w["decyzja"] is not None else w["ocena"] >= PROG_PEWNY
        wynik.append(d)
    return wynik


def zapisz_decyzje(db: sqlite3.Connection, tak: list[int], nie: list[int]) -> dict:
    przygotuj(db)
    for ids, wart in ((tak, 1), (nie, 0)):
        for i in ids:
            r = db.execute("SELECT sciezka FROM pliki WHERE rowid=?", (i,)).fetchone()
            if r:
                db.execute("INSERT OR REPLACE INTO decyzje_dok VALUES (?,?)", (r["sciezka"], wart))
    db.commit()
    return {"dokumenty": db.execute("SELECT COUNT(*) FROM decyzje_dok WHERE dokument=1").fetchone()[0]}


def dokumenty_potwierdzone(db: sqlite3.Connection) -> set[str]:
    przygotuj(db)
    return {r[0] for r in db.execute("SELECT sciezka FROM decyzje_dok WHERE dokument=1")}


# --- podobne i nieostre ----------------------------------------------------------------

def grupy_podobnych(db: sqlite3.Connection, prog: int = PROG_PODOBNE, postep=None) -> list[list[dict]]:
    """Grupy wizualnie podobnych zdjęć (bez grup samych identycznych plików).

    1) wstępnie: odcisk dHash różni się o ≤ prog bitów (wyszukiwanie przez pasma),
    2) potwierdzenie: podobna jasność (8×8) i kolory (4×4),
    3) grupa powstaje wokół jednego zdjęcia-wzorca — każde w grupie jest podobne do wzorca
       (bez łańcuchów A≈B≈C…, które sklejały zupełnie różne zdjęcia)."""
    przygotuj(db)
    klucz = _odcisk_danych(db, prog)
    if klucz in _PAMIEC_PODOBNYCH:
        return _PAMIEC_PODOBNYCH[klucz]
    # jedno liczenie naraz: okno (zakładka Podobne) i podsumowania w tle nie liczą tego samego dwa razy
    with _LICZE_PODOBNE:
        if klucz in _PAMIEC_PODOBNYCH:
            return _PAMIEC_PODOBNYCH[klucz]
        wynik = _po_usunieciu(db, klucz)
        if wynik is None:
            wynik = _z_dysku(db, klucz)
        if wynik is None:
            wynik = _grupy_podobnych(db, prog, postep)
            _na_dysk(db, klucz, wynik)
        _PAMIEC_PODOBNYCH.clear()  # pamiętamy tylko najnowszy wynik
        _PAMIEC_PODOBNYCH[klucz] = wynik
    return wynik


_LICZE_PODOBNE = threading.Lock()


def _po_usunieciu(db: sqlite3.Connection, klucz: tuple):
    """Zdjęcia tylko ubyły (odłożone, usunięte) i analiza bez zmian — poprzednie grupy bez nich, zamiast liczyć
    wszystko od nowa (przy 90 tys. zdjęć to dziesiątki sekund po każdym „Odłóż”)."""
    if not _PAMIEC_PODOBNYCH:
        return None
    (stary, wynik), = _PAMIEC_PODOBNYCH.items()
    if stary[:4] != klucz[:4] or klucz[4] > stary[4] or (klucz[5] or 0) > (stary[5] or 0):
        # inna baza / próg / analiza albo przybyło zdjęć — liczymy od nowa
        return None
    ids = {w["id"] for g in wynik for w in g}
    jest = set()
    lista = list(ids)
    for i in range(0, len(lista), 900):
        cz = lista[i:i + 900]
        jest.update(r[0] for r in db.execute(
            f"SELECT rowid FROM pliki WHERE rodzaj='zdjecie' AND rowid IN ({','.join('?' * len(cz))})", cz))
    if len(jest) == len(ids):
        return wynik  # ubyły zdjęcia spoza grup — grupy te same
    nowe = []
    for g in wynik:
        g2 = [w for w in g if w["id"] in jest]
        if len(g2) < 2 or len({w.get("pelny") or f"{w['rozmiar']}:{w['dhash']}" for w in g2}) < 2:
            continue
        widziane = set()
        g3 = []
        for w in g2:  # pierwszy z każdego „tego samego zdjęcia” nie jest kopią
            k = w.get("wezel", w["id"])
            g3.append({**w, "kopia": k in widziane})
            widziane.add(k)
        nowe.append(g3)
    nowe.sort(key=lambda g: -len(g))
    return nowe
WERSJA_PODOBNYCH = 2  # 1.22: kopie z wielu folderów = jedno zdjęcie


def _klucz_txt(klucz: tuple) -> str:
    return json.dumps([WERSJA_PODOBNYCH, *klucz[1:]], default=str)  # bez ścieżki bazy — projekt można przenieść


def _z_dysku(db: sqlite3.Connection, klucz: tuple):
    try:
        r = db.execute("SELECT dane FROM podobne_pamiec WHERE klucz=?", (_klucz_txt(klucz),)).fetchone()
        return json.loads(zlib.decompress(r[0])) if r else None
    except (sqlite3.Error, ValueError, zlib.error):
        return None


def _na_dysk(db: sqlite3.Connection, klucz: tuple, wynik: list) -> None:
    try:
        db.execute("DELETE FROM podobne_pamiec")
        db.execute("INSERT INTO podobne_pamiec VALUES (?, ?)",
                   (_klucz_txt(klucz), zlib.compress(json.dumps(wynik, separators=(",", ":")).encode(), 6)))
        db.commit()
    except sqlite3.Error:
        pass  # baza tylko do odczytu / zajęta — następnym razem policzymy od nowa


_PAMIEC_PODOBNYCH: dict = {}
MAKS_SASIADOW = 60  # dłuższa seria niemal jednakowych ujęć (np. timelapse) dzieli się na kilka grup — i nie
                   # porównujemy każdego z każdym (koszt rósłby z kwadratem)
MAKS_KUBELEK = 2000  # większe kubełki (setki niemal jednakowych ujęć, np. ciemne) pomijamy — koszt rośnie z kwadratem


def _odcisk_danych(db: sqlite3.Connection, prog: int) -> tuple:
    """Tani „odcisk” stanu bazy: zmienia się, gdy dochodzą/znikają zdjęcia lub wyniki analizy."""
    plik = next((r[2] for r in db.execute("PRAGMA database_list") if r[1] == "main"), "")
    a = db.execute("SELECT COUNT(*), MAX(rowid) FROM analiza").fetchone()
    # tylko przeanalizowane i nadal istniejące zdjęcia — np. dopisanie plików biblioteki po porządkowaniu
    # nie zmienia wyniku, więc nie liczymy wszystkiego od nowa
    p = db.execute(f"SELECT COUNT(*), MAX(p.rowid), TOTAL(p.rowid) FROM pliki p JOIN analiza a ON {_AKTUALNE} "
                   "WHERE p.rodzaj='zdjecie'").fetchone()
    o = db.execute("SELECT COUNT(pelny), MAX(rowid) FROM odciski").fetchone() if _ma_odciski(db) else (0, 0)
    return (plik or id(db), prog, *a, *p, *o)


_KOPIA_NAZWY = re.compile(r"(\s*\(\d+\)|\s*-\s*(kopia|copy)(\s*\(\d+\))?|_copy|~\d+)$", re.IGNORECASE)


def _rdzen_nazwy(sciezka: str) -> str:
    """IMG_1234.JPG, IMG_1234 (1).jpg, IMG_1234 - kopia.jpg → img_1234."""
    nazwa = re.split(r"[\\/]", sciezka)[-1]
    rdzen = nazwa.rsplit(".", 1)[0] if "." in nazwa else nazwa
    return _KOPIA_NAZWY.sub("", rdzen).strip().lower()


def _to_samo_zdjecie(hashe: list) -> list[int]:
    """Korzeń „tego samego zdjęcia” dla każdego elementu: kopie w różnych folderach (bajt w bajt albo zapisane
    na nowo — inny rozmiar, inna miniatura w EXIF) liczą się jako jedno zdjęcie. Rozpoznanie: ten sam odcisk
    zawartości albo ta sama nazwa (bez „(1)”, „- kopia”) i ta sama data zrobienia co do sekundy."""
    rodzic = list(range(len(hashe)))

    def korzen(i):
        while rodzic[i] != i:
            rodzic[i] = rodzic[rodzic[i]]
            i = rodzic[i]
        return i

    def polacz(i, j):
        a, b = korzen(i), korzen(j)
        if a != b:
            rodzic[max(a, b)] = min(a, b)

    pierwszy: dict = {}
    for i, (h, w) in enumerate(hashe):
        klucze = []
        if w.get("pelny"):
            klucze.append(("p", w["pelny"]))
        if w.get("data"):
            klucze.append(("n", w["data"], _rdzen_nazwy(w["sciezka"])))
        for k in klucze:
            j = pierwszy.setdefault(k, i)
            if j == i:
                continue
            # ta sama nazwa i data z pliku (nie z EXIF) — tylko gdy obraz też się zgadza
            if k[0] == "n" and (w.get("zrodlo_daty") == "plik" or hashe[j][1].get("zrodlo_daty") == "plik") \
                    and (h ^ hashe[j][0]).bit_count() > 12:
                continue
            polacz(i, j)
    return [korzen(i) for i in range(len(hashe))]


def _jakosc(w: dict) -> tuple:
    return (-(w["szer"] or 0) * (w["wys"] or 0), -(w["ostrosc"] or 0), w["mtime"])


def _grupy_podobnych(db: sqlite3.Connection, prog: int, postep=None) -> list[list[dict]]:
    odc = ", o.pelny" if _ma_odciski(db) else ", NULL pelny"
    zl = ("LEFT JOIN odciski o ON o.sciezka = p.sciezka AND o.rozmiar = p.rozmiar AND o.mtime = p.mtime"
          if _ma_odciski(db) else "")
    wiersze = [dict(w) for w in db.execute(
        f"""SELECT p.rowid id, p.sciezka, p.korzen, p.wzgledna, p.mtime, p.rozmiar, p.data, p.zrodlo_daty,
                   a.dhash, a.ostrosc, a.szer, a.wys, a.podpis {odc}
            FROM pliki p JOIN analiza a ON {_AKTUALNE} {zl}
            WHERE p.rodzaj='zdjecie' AND a.dhash IS NOT NULL AND a.podpis IS NOT NULL""")]
    hashe = []
    for w in wiersze:
        h = int(w["dhash"], 16)
        if 6 <= h.bit_count() <= 58:  # pomijamy jednolite obrazy (czarne, białe)
            hashe.append((h, w))
    podpisy = [bytes.fromhex(w["podpis"]) for _, w in hashe]
    liczby = [h for h, _ in hashe]
    sasiedzi: dict[int, set[int]] = {}
    odrzucone: set[tuple[int, int]] = set()
    # Odcisk dzielimy na prog+2 pasm: dwa odciski różniące się o ≤ prog bitów mają co najmniej DWA pasma
    # identyczne, więc wystarczy porównywać odciski ze wspólną parą pasm. Kubełki są wtedy ok. 60× mniejsze
    # niż przy jednym paśmie (200 tys. zdjęć: kilkanaście sekund zamiast kilku minut), a nic nie umyka.
    pasma = prog + 2
    granice = [round(64 * k / pasma) for k in range(pasma + 1)]
    maski = [((1 << (granice[k + 1] - granice[k])) - 1, granice[k]) for k in range(pasma)]
    kawalki = [[(h >> przes) & m for m, przes in maski] for h in liczby]
    pary = [(x, y) for x in range(pasma) for y in range(x + 1, pasma)]
    for n, (pa, pb) in enumerate(pary):
        if postep and n % 3 == 0:
            postep("szukanie podobnych zdjęć", n, len(pary), 0)
        kubelki: dict[tuple[int, int], list[int]] = {}
        for i, k in enumerate(kawalki):
            kubelki.setdefault((k[pa], k[pb]), []).append(i)
        for lista in kubelki.values():
            if len(lista) < 2 or len(lista) > MAKS_KUBELEK:
                continue
            for x in range(len(lista)):
                i = lista[x]
                hi, si = liczby[i], sasiedzi.get(i, ())
                if len(si) >= MAKS_SASIADOW:
                    continue
                for j in lista[x + 1:]:
                    if (hi ^ liczby[j]).bit_count() > prog or j in si or (i, j) in odrzucone:
                        continue
                    if len(sasiedzi.get(j, ())) >= MAKS_SASIADOW:
                        continue
                    if len(sasiedzi.get(i, ())) >= MAKS_SASIADOW:
                        break
                    szar, kol = _roznice_bajtow(podpisy[i], podpisy[j])
                    if szar <= PROG_SZAROSCI and kol <= PROG_KOLORU:
                        sasiedzi.setdefault(i, set()).add(j)
                        sasiedzi.setdefault(j, set()).add(i)
                        si = sasiedzi[i]
                    else:
                        odrzucone.add((i, j))
    # Kopie tego samego zdjęcia (np. ten sam album w kilku folderach / kopiach zapasowych) = jeden „węzeł”:
    # grupy budujemy z węzłów, więc ta sama seria nie wraca osobno dla każdego folderu.
    wezel = _to_samo_zdjecie(hashe)
    czlonkowie_w: dict[int, list[int]] = {}
    for i, k in enumerate(wezel):
        czlonkowie_w.setdefault(k, []).append(i)
    sas_w: dict[int, set[int]] = {}
    for i, s_i in sasiedzi.items():
        for j in s_i:
            a, b = wezel[i], wezel[j]
            if a != b:
                sas_w.setdefault(a, set()).add(b)
    for k, cz in czlonkowie_w.items():  # kilka wersji tego samego zdjęcia — też do przejrzenia
        if len(cz) > 1:
            sas_w.setdefault(k, set())

    def rozwin(wezly: list[int]) -> list[dict]:
        """Węzły od najlepszego; w węźle najlepsza kopia pierwsza, pozostałe oznaczone jako „kopia”."""
        bloki = []
        for k in wezly:
            cz = sorted((hashe[i][1] for i in czlonkowie_w[k]), key=_jakosc)
            bloki.append([{**w, "kopia": n > 0, "wezel": k} for n, w in enumerate(cz)])
        bloki.sort(key=lambda b: _jakosc(b[0]))
        return [w for b in bloki for w in b]

    wykorzystane: set[int] = set()
    wynik = []
    for wzor in sorted(sas_w, key=lambda k: (-len(sas_w[k]), -len(czlonkowie_w[k]))):
        if wzor in wykorzystane:
            continue
        wezly = [wzor] + [j for j in sas_w[wzor] if j not in wykorzystane]
        g = rozwin(wezly)
        if len(g) < 2:
            continue
        # same identyczne pliki (np. zdjęcie i jego kopia w bibliotece) — to zakładka „Duplikaty”, nie „Podobne”;
        # bez pełnego odcisku rozpoznajemy je po rozmiarze w bajtach i odcisku obrazu
        tozsamosc = {w["pelny"] or f"{w['rozmiar']}:{w['dhash']}" for w in g}
        if len(tozsamosc) == 1:
            continue
        wykorzystane.update(wezly)
        wynik.append(g)
    wynik.sort(key=lambda g: -len(g))
    return wynik


def _ma_odciski(db) -> bool:
    return db.execute("SELECT 1 FROM sqlite_master WHERE name='odciski'").fetchone() is not None


def najmniej_ostre(db: sqlite3.Connection, ile: int = 120) -> list[dict]:
    przygotuj(db)
    return [dict(w) for w in db.execute(
        f"""SELECT p.rowid id, p.sciezka, p.wzgledna, p.data, a.ostrosc FROM pliki p JOIN analiza a ON {_AKTUALNE}
            WHERE p.rodzaj='zdjecie' AND a.ostrosc IS NOT NULL ORDER BY a.ostrosc LIMIT ?""", (ile,))]
