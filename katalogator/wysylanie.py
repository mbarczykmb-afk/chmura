"""📤 Zdjęcia i filmy wysłane z telefonu (albo z innego komputera) prosto do biblioteki.

Plik trafia do `<biblioteka>/Z telefonu/<RRRR-MM>/` (miesiąc zrobienia zdjęcia — z EXIF-u, a gdy go brak, z daty
pliku w telefonie). Ten sam plik wysłany drugi raz (identyczna zawartość) nie tworzy kopii.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import threading
import time

from . import duplikaty, metadane, skaner, typy

FOLDER = "Z telefonu"
MAKS = 50 * 1024 ** 3  # 50 GB — jeden film
_BLOKADA = threading.Lock()
_W_TOKU: set[str] = set()   # ten sam plik nie jest zapisywany dwa razy naraz


def _bezpieczna(nazwa: str) -> str:
    nazwa = os.path.basename(str(nazwa or "").replace("\\", "/"))
    nazwa = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", nazwa).strip(" .")
    return nazwa[:180] or "plik"


def _sha(sciezka: str) -> str:
    h = hashlib.sha1()
    with open(sciezka, "rb") as f:
        for k in iter(lambda: f.read(1 << 20), b""):
            h.update(k)
    return h.hexdigest()


def _part(katalog: str, klucz: str) -> str:
    return os.path.join(katalog, f".wysylka-{hashlib.sha1(klucz.encode()).hexdigest()[:24]}.part")


def ile_mam(cel: str, klucz: str) -> int:
    """⏯ Ile bajtów przerwanej wysyłki już tu leży — telefon wysyła resztę."""
    try:
        return os.path.getsize(_part(os.path.join(cel, FOLDER), klucz)) if cel and klucz else 0
    except OSError:
        return 0


def _posprzataj(katalog: str) -> None:
    """Porzucone kawałki (nikt nie wznowił przez 2 tygodnie)."""
    for n in os.listdir(katalog):
        p = os.path.join(katalog, n)
        if n.startswith(".") and n.endswith(".part") and time.time() - os.path.getmtime(p) > 14 * 86400:
            os.remove(p)


def przyjmij(baza, cel: str, nazwa: str, mtime: float | None, strumien, dlugosc: int, klucz: str = "", od: int = 0,
             rozmiar: int = 0) -> dict:
    """Zapisuje `dlugosc` bajtów ze `strumien` do biblioteki `cel` i dopisuje plik do bazy projektu.

    Z `klucz` (numer pliku w telefonie) wysyłkę można wznowić: `od` = od którego bajtu, `rozmiar` = cały plik.
    Zapisane kawałki zostają po zerwaniu połączenia."""
    if not cel or not os.path.isdir(cel):
        return {"blad": "Najpierw wybierz na komputerze miejsce docelowe (bibliotekę) — tam trafiają wysłane zdjęcia."}
    nazwa = _bezpieczna(nazwa)
    rodz = typy.rodzaj(nazwa)
    if rodz not in (typy.ZDJECIE, typy.FILM):
        return {"blad": f"„{nazwa}” to nie zdjęcie ani film."}
    calosc = rozmiar or dlugosc
    if not 0 < calosc <= MAKS or od < 0 or dlugosc < 0 or od + dlugosc > calosc:
        return {"blad": "Pusty albo zbyt duży plik."}
    wolne = shutil.disk_usage(cel).free
    if calosc - (ile_mam(cel, klucz) if klucz else 0) > wolne - 500 * 1024 ** 2:
        return {"blad": f"Na dysku biblioteki zostało {wolne / 1024 ** 3:.1f} GB — za mało na „{nazwa}”. Zwolnij miejsce na komputerze."}
    katalog = os.path.join(cel, FOLDER)
    os.makedirs(katalog, exist_ok=True)
    if klucz:
        tymcz = _part(katalog, klucz)
        with _BLOKADA:
            if tymcz in _W_TOKU:
                return {"zajete": True, "mam": ile_mam(cel, klucz)}
            _W_TOKU.add(tymcz)
        try:
            mam = ile_mam(cel, klucz)
            if od != mam:   # telefon i komputer widzą to inaczej — telefon zaczyna od tego, co naprawdę jest
                if od:
                    return {"mam": mam}
                mam = 0
            try:
                with open(tymcz, "r+b" if mam else "wb") as f:
                    f.seek(mam)
                    _przepisz(strumien, f, dlugosc)
            except OSError:
                if ile_mam(cel, klucz) == 0 and os.path.exists(tymcz):
                    os.remove(tymcz)
                raise
            if ile_mam(cel, klucz) < calosc:
                return {"mam": ile_mam(cel, klucz)}
            try:
                return _dopisz(baza, cel, katalog, tymcz, nazwa, rodz, mtime, calosc, _sha(tymcz))
            except BaseException:
                _skasuj(tymcz)
                raise
        finally:
            with _BLOKADA:
                _W_TOKU.discard(tymcz)
    try:
        _posprzataj(katalog)
    except OSError:
        pass
    tymcz = os.path.join(katalog, f".{nazwa}.{os.getpid()}.{time.time_ns()}.part")
    try:
        with open(tymcz, "wb") as f:
            sha = _przepisz(strumien, f, dlugosc)
        return _dopisz(baza, cel, katalog, tymcz, nazwa, rodz, mtime, dlugosc, sha)
    except BaseException:
        _skasuj(tymcz)
        raise


def _skasuj(p: str) -> None:
    try:
        os.remove(p)
    except OSError:
        pass


def _przepisz(strumien, f, dlugosc: int) -> str:
    h = hashlib.sha1()
    zostalo = dlugosc
    while zostalo > 0:
        k = strumien.read(min(1 << 20, zostalo))
        if not k:
            raise ConnectionError("przerwane wysyłanie")
        f.write(k)
        h.update(k)
        zostalo -= len(k)
    return h.hexdigest()


def _dopisz(baza, cel, katalog, tymcz, nazwa, rodz, mtime, rozmiar, sha) -> dict:
    if mtime:
        os.utime(tymcz, (mtime, mtime))
    db = skaner.otworz_baze(baza)
    try:
        # już jest w bibliotece? (ten sam rozmiar → porównanie zawartości)
        pref = os.path.abspath(cel).rstrip("\\/") + os.sep
        for (id_, sc) in db.execute("SELECT rowid, sciezka FROM pliki WHERE rozmiar=? AND substr(sciezka, 1, ?)=?",
                                    (rozmiar, len(pref), pref)).fetchall():
            try:
                if not _w_koszu(sc) and os.path.isfile(sc) and _sha(sc) == sha:
                    os.remove(tymcz)
                    return {"ok": True, "juz_jest": True, "nazwa": os.path.basename(sc), "sha": sha, "sciezka": sc,
                            "folder": os.path.relpath(os.path.dirname(sc), cel)}
            except OSError:
                continue
        m = metadane.odczytaj(tymcz, rodz, mtime or time.time())
        kiedy = m.data or time.localtime(mtime or time.time())
        miesiac = kiedy.strftime("%Y-%m") if hasattr(kiedy, "strftime") else time.strftime("%Y-%m", kiedy)
        folder = os.path.join(katalog, miesiac)
        os.makedirs(folder, exist_ok=True)
        rdzen, rozsz = os.path.splitext(nazwa)
        docel = os.path.join(folder, nazwa)
        i = 2
        while os.path.exists(docel):
            docel = os.path.join(folder, f"{rdzen} ({i}){rozsz}")
            i += 1
        os.replace(tymcz, docel)
        rowid = skaner.dodaj_plik(db, docel, cel)
    finally:
        db.close()
    return {"ok": True, "id": rowid, "nazwa": os.path.basename(docel), "folder": os.path.relpath(folder, cel), "sha": sha,
            "sciezka": docel}


def _w_koszu(sciezka: str) -> bool:
    return duplikaty.FOLDER_ODLOZONE in re.split(r"[\\/]", sciezka)


def jest_kopia(bazy, rozmiar: int, sha1: str) -> str | None:
    """🧹 „Zwolnij miejsce w telefonie”: ścieżka pliku o dokładnie tej samej zawartości, odczytanego teraz z dysku.
    Pliki z „Odłożone” się nie liczą — stamtąd są usuwane."""
    if rozmiar <= 0 or not re.fullmatch(r"[0-9a-f]{40}", sha1 or ""):
        return None
    for baza in bazy:
        db = skaner.otworz_baze(baza)
        try:
            kandydaci = [r[0] for r in db.execute("SELECT sciezka FROM pliki WHERE rozmiar=? AND rodzaj IN ('zdjecie','film') LIMIT 200", (rozmiar,))]
        finally:
            db.close()
        for sc in kandydaci:
            try:
                if not _w_koszu(sc) and os.path.getsize(sc) == rozmiar and _sha(sc) == sha1:
                    return sc
            except OSError:
                continue
    return None
