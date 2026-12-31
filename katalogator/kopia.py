"""💾 Kopia zapasowa biblioteki i sprawdzanie, czy pliki nie uległy uszkodzeniu.

Kopia: lustro biblioteki w drugim miejscu (inny dysk, NAS) — kopiowane są tylko nowe i zmienione pliki, a z kopii
nic nie jest usuwane (zdjęcie skasowane przez pomyłkę w bibliotece zostaje w kopii). Folder „Odłożone” (kosz
programu) nie jest kopiowany.

Sprawdzanie: suma SHA-1 każdego pliku zapisana przy pierwszym czytaniu. Gdy później zawartość jest inna, a rozmiar
i data pliku te same — plik uległ uszkodzeniu (np. dysk), a nie edycji. Wtedy można przywrócić go z kopii (jeśli
kopia ma właściwą sumę). Sprawdzanie można przerwać — następnym razem zaczyna od plików jeszcze niesprawdzonych.
"""

from __future__ import annotations

import hashlib
import os
import random
import shutil
import sqlite3
import tempfile
import time
from pathlib import Path

from . import typy
from .duplikaty import FOLDER_ODLOZONE

SCHEMAT = """
CREATE TABLE IF NOT EXISTS sumy (sciezka TEXT PRIMARY KEY, rozmiar INTEGER NOT NULL, mtime REAL NOT NULL,
                                 sha TEXT NOT NULL, sprawdzone REAL NOT NULL);
CREATE TABLE IF NOT EXISTS problemy (sciezka TEXT PRIMARY KEY, rodzaj TEXT NOT NULL, opis TEXT NOT NULL,
                                     z_kopii INTEGER NOT NULL DEFAULT 0, czas REAL NOT NULL);
"""
CO_DNI = 30          # ten sam plik sprawdzamy ponownie najwcześniej po miesiącu
TMP = ".katalogator-tmp"
OTWIERANE = {".jpg", ".jpeg", ".png"}  # tylko tu PIL umie sprawdzić cały plik


class Przerwano(Exception):
    pass


def baza(katalog: Path) -> sqlite3.Connection:
    db = sqlite3.connect(str(Path(katalog) / "kopia.db"), timeout=30)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript(SCHEMAT)
    return db


def _pliki(korzen: str):
    """(ścieżka, stat) wszystkich plików biblioteki — bez kosza programu i plików systemowych."""
    stos = [korzen]
    while stos:
        folder = stos.pop()
        try:
            wpisy = sorted(os.scandir(folder), key=lambda w: w.name)
        except OSError:
            continue
        for w in wpisy:
            try:
                if w.is_dir(follow_symlinks=False):
                    if not typy.pominac_folder(w.name) and not (folder == korzen and w.name == FOLDER_ODLOZONE):
                        stos.append(w.path)
                elif w.is_file(follow_symlinks=False) and not typy.pominac_plik(w.name):
                    yield w.path, w.stat(follow_symlinks=False)
            except OSError:
                continue


def _w_srodku(a: str, b: str) -> bool:
    a, b = os.path.normcase(os.path.abspath(a)), os.path.normcase(os.path.abspath(b))
    return a == b or a.startswith(b.rstrip("\\/") + os.sep)


def sprawdz_miejsce(zrodlo: str, cel: str) -> str | None:
    if not zrodlo or not os.path.isdir(zrodlo):
        return "Najpierw wybierz bibliotekę (miejsce docelowe porządkowania)."
    if not cel:
        return "Wybierz folder na kopię — najlepiej na innym dysku albo NAS-ie."
    if _w_srodku(cel, zrodlo) or _w_srodku(zrodlo, cel):
        return "Kopia nie może być w bibliotece (ani biblioteka w kopii) — wybierz inny dysk."
    return None


FOLDER_POPRZEDNICH = "Poprzednie wersje"   # w folderze kopii: wersja sprzed ostatniego nadpisania


def _kopiuj_plik(z: str, do: str, postep_bajty, poprzednia: str | None = None) -> None:
    """Kopia ze sprawdzeniem (suma kontrolna źródła = suma zapisanej kopii) i fsync. Gdy `do` już istnieje,
    a podano `poprzednia` — dotychczasowa wersja jest przenoszona tam, a nie nadpisywana (kopia to nie tylko
    lustro: plik uszkodzony w bibliotece nie zniszczy jedynej dobrej wersji)."""
    os.makedirs(os.path.dirname(do), exist_ok=True)
    tmp = do + TMP
    h = hashlib.blake2b(digest_size=16)
    with open(z, "rb") as fz, open(tmp, "wb") as fd:
        while True:
            k = fz.read(4 << 20)
            if not k:
                break
            h.update(k)
            fd.write(k)
            postep_bajty(len(k))
        fd.flush()
        os.fsync(fd.fileno())
    h2 = hashlib.blake2b(digest_size=16)
    with open(tmp, "rb") as f:
        for k in iter(lambda: f.read(4 << 20), b""):
            h2.update(k)
    if h.digest() != h2.digest():
        os.remove(tmp)
        raise OSError(f"kopia pliku {z} nie zgadza się z oryginałem")
    shutil.copystat(z, tmp)
    if poprzednia and os.path.exists(do):
        os.makedirs(os.path.dirname(poprzednia), exist_ok=True)
        os.replace(do, poprzednia)
    os.replace(tmp, do)


def kopiuj(zrodlo: str, cel: str, postep=None, przerwij=None) -> dict:
    """Nowe i zmienione pliki biblioteki → kopia. Z kopii nic nie znika."""
    blad = sprawdz_miejsce(zrodlo, cel)
    if blad:
        raise ValueError(blad)
    os.makedirs(cel, exist_ok=True)
    do_zrobienia, bez_zmian = [], 0
    for sc, st in _pliki(zrodlo):
        if przerwij is not None and przerwij.is_set():
            raise Przerwano()
        do = os.path.join(cel, os.path.relpath(sc, zrodlo))
        try:
            sd = os.stat(do)
            if sd.st_size == st.st_size and abs(sd.st_mtime - st.st_mtime) < 2:
                bez_zmian += 1
                continue
        except OSError:
            pass
        do_zrobienia.append((sc, do, st.st_size))
        if postep and len(do_zrobienia) % 200 == 0:
            postep("porównywanie", len(do_zrobienia) + bez_zmian, 0, 0)
    razem = sum(r for _, _, r in do_zrobienia)
    bajty, skopiowane, bledy = 0, 0, []

    def dodaj(n):
        nonlocal bajty
        bajty += n
        if przerwij is not None and przerwij.is_set():
            raise Przerwano()

    for i, (sc, do, _) in enumerate(do_zrobienia):
        if postep:
            postep("kopiowanie", i, len(do_zrobienia), bajty, bajty_razem=razem, plik=os.path.relpath(sc, zrodlo))
        try:
            _kopiuj_plik(sc, do, dodaj, os.path.join(cel, FOLDER_POPRZEDNICH, os.path.relpath(sc, zrodlo)))
            skopiowane += 1
        except Przerwano:
            try:
                os.remove(do + TMP)
            except OSError:
                pass
            raise
        except OSError as e:
            bledy.append(f"{os.path.relpath(sc, zrodlo)}: {e.strerror or e}")
    return {"skopiowane": skopiowane, "bajty": bajty, "bez_zmian": bez_zmian, "bledy": bledy[:50],
            "liczba_bledow": len(bledy), "czas": time.time()}


def braki(zrodlo: str, cel: str) -> dict:
    """Czego z biblioteki nie ma w kopii: same nazwy i rozmiary z list folderów, bez czytania plików."""
    w_kopii = {os.path.normcase(os.path.relpath(sc, cel)): st.st_size for sc, st in _pliki(cel)}
    plikow = brak = bajty = 0
    for sc, st in _pliki(zrodlo):
        plikow += 1
        if w_kopii.get(os.path.normcase(os.path.relpath(sc, zrodlo))) != st.st_size:
            brak += 1
            bajty += st.st_size
    return {"plikow": plikow, "brak": brak, "bajty": bajty, "czas": time.time(), "biblioteka": zrodlo, "folder": cel}


def _temu(czas: float, teraz: float) -> str:
    dni = int((teraz - czas) // 86400)
    return "dzisiaj" if dni < 1 else "wczoraj" if dni == 1 else f"{dni} dni temu"


def ocena(info: dict, b: dict | None, teraz: float | None = None) -> dict:
    """Jedna odpowiedź na pytanie „czy moje zdjęcia są bezpieczne?”: poziom ok | uwaga | blad, zdanie i trzy punkty."""
    teraz = teraz or time.time()
    p: list[dict] = []

    def d(stan, tekst):
        p.append({"stan": stan, "tekst": tekst})
    if not info.get("biblioteka"):
        return {"poziom": "uwaga", "tytul": "Nie wybrano biblioteki", "punkty": [{"stan": "uwaga", "tekst": "Kopia obejmuje bibliotekę projektu. Wybierz jej folder w Porządkowaniu."}]}
    o, s = info.get("ostatnia"), info.get("sprawdzanie")
    if not info.get("folder"):
        d("blad", "Nie ma kopii: wszystkie pliki biblioteki są tylko w jednym miejscu.")
    elif not o:
        d("blad", "Miejsce na kopię jest wybrane, ale kopia jeszcze nie powstała.")
    else:
        dni = (teraz - o["czas"]) / 86400
        d("ok" if dni < 8 else "uwaga" if dni < 31 else "blad", f"Ostatnia kopia: {_temu(o['czas'], teraz)}." + ("" if info.get("dostepny") else " Dysk z kopią jest teraz odłączony."))
        if o.get("liczba_bledow"):
            d("uwaga", f"Przy ostatniej kopii nie udało się skopiować plików: {o['liczba_bledow']}.")
        if b:
            n = f"{b['plikow']:,}".replace(",", " ")
            d("uwaga" if b["brak"] else "ok", f"Bez kopii: {b['brak']:,} z {n} plików.".replace(",", " ") if b["brak"] else f"W kopii są wszystkie pliki biblioteki ({n}).")
    pr = info.get("proba") if info.get("folder") and o else None
    if pr:
        if pr["liczba_zlych"]:
            d("blad", f"Próba odtworzenia nieudana: {pr['liczba_zlych']} z {pr['sprawdzone']} plików z kopii jest złych.")
        else:
            d("ok" if teraz - pr["czas"] < 62 * 86400 else "uwaga", f"Próba odtworzenia {_temu(pr['czas'], teraz)}: {pr['dobre']} z {pr['sprawdzone']} losowych plików odzyskanych bez błędu.")
    elif info.get("folder") and o:
        d("uwaga", "Nie sprawdzono jeszcze, czy z kopii da się odtworzyć zdjęcia.")
    if info.get("problemy"):
        d("blad", f"Uszkodzone albo zaginione pliki: {info['problemy']}.")
    elif not s:
        d("uwaga", "Nie sprawdzono jeszcze, czy pliki dają się odczytać bez błędów.")
    else:
        d("ok" if teraz - s["czas"] < 60 * 86400 else "uwaga", f"Pliki sprawdzone {_temu(s['czas'], teraz)}, bez uszkodzeń.")
    poziom = "blad" if any(x["stan"] == "blad" for x in p) else "uwaga" if any(x["stan"] == "uwaga" for x in p) else "ok"
    return {"poziom": poziom, "tytul": {"ok": "Zdjęcia są bezpieczne", "uwaga": "Kopia wymaga uwagi", "blad": "Zdjęcia nie są zabezpieczone"}[poziom], "punkty": p}


def _sha(sciezka: str, dodaj=None) -> str:
    h = hashlib.sha1()
    with open(sciezka, "rb") as f:
        while True:
            k = f.read(4 << 20)
            if not k:
                break
            h.update(k)
            if dodaj:
                dodaj(len(k))
    return h.hexdigest()


def _otwiera_sie(sciezka: str) -> bool:
    if os.path.splitext(sciezka)[1].lower() not in OTWIERANE:
        return True
    try:
        from PIL import Image
        with Image.open(sciezka) as im:
            im.verify()
        return True
    except Exception:
        return False


def _problem(db, sc: str, rodzaj: str, opis: str, z_kopii: bool = False) -> None:
    db.execute("INSERT OR REPLACE INTO problemy VALUES (?,?,?,?,?)", (sc, rodzaj, opis, int(z_kopii), time.time()))


def sprawdz(db: sqlite3.Connection, zrodlo: str, kopia_folder: str | None = None, postep=None, przerwij=None,
            co_dni: float = CO_DNI) -> dict:
    """Sprawdza pliki biblioteki (i ich odpowiedniki w kopii) z zapisanymi sumami. Wznawialne."""
    if not zrodlo or not os.path.isdir(zrodlo):
        raise ValueError("Najpierw wybierz bibliotekę (miejsce docelowe porządkowania).")
    kopia_folder = kopia_folder if kopia_folder and os.path.isdir(kopia_folder) else None
    teraz = time.time()
    znane = {r["sciezka"]: r for r in db.execute("SELECT * FROM sumy")}
    kolejka, pominiete = [], 0
    widziane: dict[tuple[str, int], str] = {}   # (nazwa, rozmiar) → ścieżka — do rozpoznania przeniesionych
    for sc, st in _pliki(zrodlo):
        widziane.setdefault((os.path.basename(sc).casefold(), st.st_size), sc)
        r = znane.get(sc)
        if r and r["rozmiar"] == st.st_size and abs(r["mtime"] - st.st_mtime) < 2 and teraz - r["sprawdzone"] < co_dni * 86400:
            pominiete += 1
            continue
        kolejka.append((sc, st, r))
    kolejka.sort(key=lambda x: x[2]["sprawdzone"] if x[2] else 0)  # najpierw nowe i najdawniej sprawdzane
    zniknely = _zniknale(db, zrodlo, kopia_folder, znane, widziane)
    razem = sum(st.st_size for _, st, _ in kolejka)
    bajty, nowe, dobre, zle, ostatni_zapis = 0, 0, 0, 0, time.monotonic()

    def dodaj(n):
        nonlocal bajty
        bajty += n
        if przerwij is not None and przerwij.is_set():
            raise Przerwano()

    try:
        for i, (sc, st, r) in enumerate(kolejka):
            if postep:
                postep("sprawdzanie", i, len(kolejka), bajty, bajty_razem=razem, plik=os.path.relpath(sc, zrodlo))
            kop = os.path.join(kopia_folder, os.path.relpath(sc, zrodlo)) if kopia_folder else None
            try:
                sha = _sha(sc, dodaj)
            except OSError as e:
                _problem(db, sc, "odczyt", f"Nie da się odczytać: {e.strerror or e}")
                zle += 1
                continue
            if r and r["rozmiar"] == st.st_size and abs(r["mtime"] - st.st_mtime) < 2 and r["sha"] != sha:
                # ta sama data i rozmiar, inna zawartość — uszkodzenie, nie edycja
                z_kopii = bool(kop and os.path.isfile(kop) and _sha(kop) == r["sha"])
                _problem(db, sc, "uszkodzony", "Zawartość zmieniła się, choć data i rozmiar pliku są te same — "
                         "prawdopodobnie uszkodzenie dysku." + (" W kopii jest dobra wersja." if z_kopii else ""), z_kopii)
                zle += 1
                continue
            if not r or r["rozmiar"] != st.st_size or abs(r["mtime"] - st.st_mtime) >= 2:
                nowe += 1
                if not _otwiera_sie(sc):
                    _problem(db, sc, "nie_otwiera", "Zdjęcia nie da się otworzyć — plik jest niekompletny albo uszkodzony.")
                    zle += 1
                    continue
            if kop and os.path.isfile(kop) and os.path.getsize(kop) == st.st_size and _sha(kop, dodaj) != sha:
                _problem(db, sc, "kopia", "Plik w kopii ma inną zawartość niż w bibliotece (uszkodzona kopia) — "
                         "„Napraw kopię” skopiuje go jeszcze raz.")
                zle += 1
            else:
                db.execute("DELETE FROM problemy WHERE sciezka=?", (sc,))
                dobre += 1
            db.execute("INSERT OR REPLACE INTO sumy VALUES (?,?,?,?,?)", (sc, st.st_size, st.st_mtime, sha, time.time()))
            if time.monotonic() - ostatni_zapis > 2:
                db.commit()
                ostatni_zapis = time.monotonic()
    finally:
        db.commit()
    return {"sprawdzone": dobre + zle, "nowe": nowe, "dobre": dobre, "problemy": zle + zniknely, "pominiete": pominiete,
            "zniknely": zniknely,
            "bajty": bajty, "czas": time.time(), "wszystkich_problemow": db.execute("SELECT COUNT(*) FROM problemy").fetchone()[0]}


def _zniknale(db, zrodlo: str, kopia_folder, znane: dict, widziane: dict) -> int:
    """Pliki ze znaną sumą, których nie ma już w bibliotece. Przeniesione (ta sama nazwa i rozmiar gdzie indziej
    w bibliotece) albo odłożone przez program do kosza — tylko poprawiamy zapis; reszta to problem „zniknął”
    (usunięty poza programem, awaria dysku) — z kopii da się go przywrócić."""
    w_koszu: set[tuple[str, int]] = set()
    kosz = os.path.join(zrodlo, FOLDER_ODLOZONE)
    for gdzie, _, pliki in os.walk(kosz):
        for n in pliki:
            try:
                w_koszu.add((n.casefold(), os.path.getsize(os.path.join(gdzie, n))))
            except OSError:
                pass
    n_problemow = 0
    obecne = set(widziane.values())
    for sc, r in znane.items():
        if sc in obecne or not _w_srodku(sc, zrodlo) or os.path.exists(sc):
            continue
        klucz = (os.path.basename(sc).casefold(), r["rozmiar"])
        nowa = widziane.get(klucz)
        if nowa and nowa not in znane:
            db.execute("UPDATE OR IGNORE sumy SET sciezka=? WHERE sciezka=?", (nowa, sc))   # przeniesiony w bibliotece
            db.execute("DELETE FROM sumy WHERE sciezka=?", (sc,))
            continue
        if klucz in w_koszu:   # odłożony przez program (duplikat, usunięty) — to nie zniknięcie
            db.execute("DELETE FROM sumy WHERE sciezka=?", (sc,))
            db.execute("DELETE FROM problemy WHERE sciezka=?", (sc,))
            continue
        kop = os.path.join(kopia_folder, os.path.relpath(sc, zrodlo)) if kopia_folder else None
        z_kopii = bool(kop and os.path.isfile(kop) and os.path.getsize(kop) == r["rozmiar"])
        _problem(db, sc, "zniknal", "Pliku nie ma już w bibliotece (usunięty poza programem albo awaria dysku)." +
                 (" W kopii jest — „Przywróć z kopii”." if z_kopii else " W kopii go nie ma."), z_kopii)
        n_problemow += 1
    db.commit()
    return n_problemow


def problemy(db: sqlite3.Connection) -> list[dict]:
    return [dict(r) for r in db.execute("SELECT * FROM problemy ORDER BY czas DESC LIMIT 500")]


def zapomnij(db: sqlite3.Connection, sciezki) -> None:
    """Plik zmieniony przez program (data, miejsce w EXIF-ie bez zmiany daty pliku) — to nie uszkodzenie."""
    for sc in sciezki or ():
        db.execute("DELETE FROM sumy WHERE sciezka=?", (sc,))
        db.execute("DELETE FROM problemy WHERE sciezka=?", (sc,))
    db.commit()


def przyjmij(db: sqlite3.Connection, sciezka: str) -> dict:
    """„To moja zmiana” — obecna zawartość jest dobra."""
    zapomnij(db, [sciezka])
    return {"ok": True}


def przywroc(db: sqlite3.Connection, zrodlo: str, kopia_folder: str, sciezka: str) -> dict:
    """Zastępuje uszkodzony plik dobrą wersją z kopii; uszkodzony trafia do Odłożone/Uszkodzone."""
    r = db.execute("SELECT * FROM sumy WHERE sciezka=?", (sciezka,)).fetchone()
    if not r or not kopia_folder or not _w_srodku(sciezka, zrodlo):
        return {"blad": "Nie ma czego przywrócić."}
    kop = os.path.join(kopia_folder, os.path.relpath(sciezka, zrodlo))
    if not os.path.isfile(kop) or _sha(kop) != r["sha"]:
        return {"blad": "W kopii nie ma dobrej wersji tego pliku."}
    odl = os.path.join(zrodlo, FOLDER_ODLOZONE, "Uszkodzone", os.path.relpath(sciezka, zrodlo))
    os.makedirs(os.path.dirname(odl), exist_ok=True)
    if os.path.exists(sciezka):
        if os.path.exists(odl):   # już jest tam starszy uszkodzony — ten też zostaje (z dopiskiem czasu)
            nazwa, ext = os.path.splitext(odl)
            odl = f"{nazwa} ({time.strftime('%Y%m%d-%H%M%S')}){ext}"
        os.replace(sciezka, odl)
    _kopiuj_plik(kop, sciezka, lambda n: None)
    st = os.stat(sciezka)
    db.execute("UPDATE sumy SET rozmiar=?, mtime=?, sprawdzone=? WHERE sciezka=?", (st.st_size, st.st_mtime, time.time(), sciezka))
    db.execute("DELETE FROM problemy WHERE sciezka=?", (sciezka,))
    db.commit()
    return {"ok": True, "odlozony": odl}


def napraw_kopie(db: sqlite3.Connection, zrodlo: str, kopia_folder: str, sciezka: str) -> dict:
    """Uszkodzony plik w kopii — kopiujemy go jeszcze raz z biblioteki (o ile biblioteka ma zapisaną sumę)."""
    r = db.execute("SELECT sha FROM sumy WHERE sciezka=?", (sciezka,)).fetchone()
    if not kopia_folder or not _w_srodku(sciezka, zrodlo) or not os.path.isfile(sciezka):
        return {"blad": "Nie ma czego naprawić."}
    if r and _sha(sciezka) != r["sha"]:
        return {"blad": "Plik w bibliotece też się zmienił — sprawdź go najpierw."}
    _kopiuj_plik(sciezka, os.path.join(kopia_folder, os.path.relpath(sciezka, zrodlo)), lambda n: None)
    db.execute("DELETE FROM problemy WHERE sciezka=?", (sciezka,))
    db.commit()
    return {"ok": True}


# --- próba odtworzenia: czy z kopii naprawdę da się coś odzyskać ---------------------------------------------

PROBA_PLIKOW = 40
PROBA_BAJTOW = 2 << 30          # razem najwyżej tyle czytamy z kopii (filmy bywają duże)
PROBA_PLIK = 700 << 20


def proba(db: sqlite3.Connection, zrodlo: str, cel: str, ile: int = PROBA_PLIKOW, postep=None, przerwij=None, losuj=None) -> dict:
    """Odtwarza losowe pliki z kopii do folderu tymczasowego i porównuje je z oryginałami. Niczego nie zmienia ani
    w bibliotece, ani w kopii; folder tymczasowy znika po próbie."""
    blad = sprawdz_miejsce(zrodlo, cel)
    if blad:
        raise ValueError(blad)
    if not os.path.isdir(cel):
        raise ValueError("Dysk z kopią jest niedostępny. Podłącz go i spróbuj ponownie.")
    losuj = losuj or random.Random()
    probka: list[tuple[str, int]] = []
    n = 0
    for sc, st in _pliki(cel):
        if przerwij is not None and przerwij.is_set():
            raise Przerwano()
        rel = os.path.relpath(sc, cel)
        if rel.split(os.sep)[0] == FOLDER_POPRZEDNICH or sc.endswith(TMP) or st.st_size > PROBA_PLIK:
            continue
        n += 1                                  # losowanie bez trzymania całej listy w pamięci
        if len(probka) < ile * 3:
            probka.append((rel, st.st_size))
        elif (i := losuj.randrange(n)) < ile * 3:
            probka[i] = (rel, st.st_size)
        if postep and n % 500 == 0:
            postep("wybieranie plików", 0, ile, 0)
    losuj.shuffle(probka)
    tmp = tempfile.mkdtemp(prefix="katalogator-proba-")
    zle, dobre, bez_wzorca, bajty = [], 0, 0, 0

    def dodaj(k):
        nonlocal bajty
        bajty += k
        if przerwij is not None and przerwij.is_set():
            raise Przerwano()
    try:
        for rel, rozmiar in probka:
            if dobre + len(zle) >= ile or bajty > PROBA_BAJTOW:
                break
            if shutil.disk_usage(tmp).free < rozmiar + (200 << 20):
                raise ValueError("Za mało miejsca na dysku systemowym na próbę odtworzenia.")
            org, do = os.path.join(zrodlo, rel), os.path.join(tmp, "plik" + os.path.splitext(rel)[1])
            if postep:
                postep("odtwarzanie", dobre + len(zle), ile, bajty, plik=rel)
            r = db.execute("SELECT sha, rozmiar FROM sumy WHERE sciezka=?", (org,)).fetchone()
            try:
                _kopiuj_plik(os.path.join(cel, rel), do, lambda k: None)
                sha = _sha(do, dodaj)
            except Przerwano:
                raise
            except OSError as e:
                zle.append({"plik": rel, "opis": f"nie da się odczytać z kopii: {e.strerror or e}"})
                continue
            wzor = r["sha"] if r and r["rozmiar"] == rozmiar else None
            try:
                so, sk = os.stat(org), os.stat(os.path.join(cel, rel))
                if so.st_size != sk.st_size or abs(so.st_mtime - sk.st_mtime) >= 2:
                    wzor = None                 # oryginał zmieniony po ostatniej kopii: to nie błąd kopii
                    bez_wzorca += 1
                    if _otwiera_sie(do):
                        continue
                elif wzor != sha:
                    wzor = _sha(org)
            except OSError:
                pass                            # pliku nie ma już w bibliotece, zostaje zapisana suma
            if wzor and wzor != sha:
                zle.append({"plik": rel, "opis": "po odtworzeniu różni się od oryginału"})
                _problem(db, org, "kopia", "Plik odtworzony z kopii różni się od oryginału. „Napraw kopię” skopiuje go jeszcze raz.")
            elif not _otwiera_sie(do):
                zle.append({"plik": rel, "opis": "po odtworzeniu się nie otwiera"})
                _problem(db, org, "kopia", "Zdjęcie odtworzone z kopii się nie otwiera. „Napraw kopię” skopiuje je jeszcze raz.")
            else:
                dobre += 1
            os.remove(do)
        db.commit()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return {"czas": time.time(), "sprawdzone": dobre + len(zle), "dobre": dobre, "zle": zle[:20], "liczba_zlych": len(zle), "pominiete": bez_wzorca,
            "w_kopii": n, "bajty": bajty, "folder": cel}
