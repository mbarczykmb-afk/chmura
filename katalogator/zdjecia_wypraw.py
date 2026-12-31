"""✈ Zdjęcia wypraw: z Przeglądarki i z bibliotek wszystkich projektów, dobrane po dacie i miejscu.

Biblioteka bywa wspólna dla domowników, więc sama data nie wystarcza: zdjęcie z GPS zrobione daleko od trasy wyprawy należy do kogoś,
kto w tym czasie był gdzie indziej. Zdjęcie bez GPS zostaje, bo nie da się tego sprawdzić.
"""
from __future__ import annotations

import datetime as dt
import logging
import os
import re
import threading
import time
from bisect import bisect_left
from collections import Counter
from urllib.parse import quote, unquote

from . import duplikaty, plik_json, podroze, skaner

LOG = logging.getLogger("katalogator.podroze")
KRATKA = 0.5          # stopnia; liczy się kratka trasy i jej sąsiednie (ok. 35–110 km)
_blok = threading.Lock()
_indeks: dict = {}
_trasy: dict = {}
_foldery: dict = {}      # folder → (kiedy, nazwy plików | None gdy folderu nie ma | "odlaczony")
_bez_korzenia: dict = {}  # nieistniejący folder nadrzędny → kiedy; wszystko pod nim odpada bez pytania dysku
FOLDER_WAZNY_S = 1800
_nowe_miejsca: dict = {}  # przeniesiona biblioteka: stary początek ścieżki → nowy (sprawdzony na prawdziwym pliku)
UDZIALY = ("photo", "photos", "foto", "zdjecia", "zdjęcia")   # typowe nazwy udziałów ze zdjęciami na serwerach domowych (Synology: photo)
PROB_SZUKANIA = 20       # folderów na każdy dysk: stare foldery z C:\ nie zużywają prób dla biblioteki z innego dysku
DOBRE_BAJTY = 250_000     # mniejsze pliki to zwykle miniatury z internetu i komunikatorów: na okładce są rozmyte


def _dysk(sc: str) -> str:
    m = re.match(r"([A-Za-z]:)[\\/]|(\\\\[^\\/]+[\\/][^\\/]+)", sc)
    return (m[1] + "\\" if m[1] else m[2]) if m else "/"


def stan_pliku(sc: str, tylko_znane: bool = False) -> str:
    """"jest", "brak" albo "odlaczony" (nie ma całego dysku). Czyta zawartość folderu raz, a nie każdy plik osobno."""
    folder, nazwa = re.match(r"(.*?)[\\/]?([^\\/]*)$", sc, re.S).groups()
    w = _foldery.get(folder)
    if not w and _bez_korzenia and _pod_brakujacym(folder, tylko_znane):
        w = _foldery[folder] = (time.time(), None)
    if not w or time.time() - w[0] > FOLDER_WAZNY_S and not tylko_znane:
        if tylko_znane:
            return "jest"
        try:
            with os.scandir(folder or os.sep) as it:
                nazwy = frozenset(os.path.normcase(e.name) for e in it)
        except (FileNotFoundError, NotADirectoryError):
            nazwy = None if os.path.isdir(_dysk(sc)) else "odlaczony"
            if nazwy is None:
                _zapamietaj_brak(folder, _dysk(sc))
        except OSError:
            nazwy = "odlaczony"
        w = _foldery[folder] = (time.time(), nazwy)
    return "odlaczony" if w[1] == "odlaczony" else "jest" if w[1] and os.path.normcase(nazwa) in w[1] else "brak"


def _pod_brakujacym(folder: str, dowolny_wiek: bool) -> bool:
    """Czy któryś z folderów nadrzędnych już nie istnieje. Zapytania idą w górę ścieżki (kilka), a nie po całej liście braków:
    przy tysiącach brakujących folderów porównywanie każdego pliku z każdym z nich zatrzymywało program na dwie minuty."""
    while folder:
        t = _bez_korzenia.get(folder)
        if t and (dowolny_wiek or time.time() - t < FOLDER_WAZNY_S):
            return True
        i = max(folder.rfind("\\"), folder.rfind("/"))
        if i <= 0:
            return False
        folder = folder[:i]
    return False


def _zapamietaj_brak(folder: str, dysk: str) -> None:
    """Najwyższy nieistniejący folder: po przeprowadzce biblioteki na inny dysk stare adresy to tysiące takich podfolderów."""
    while (wyzej := re.sub(r"[\\/][^\\/]*$", "", folder)) != folder and len(wyzej) > len(dysk) and not os.path.isdir(wyzej):
        folder = wyzej
    _bez_korzenia[folder] = time.time()


def zywe(z: tuple, tylko_znane: bool = False) -> tuple | None:
    """To zdjęcie albo jego kopia pod innym adresem (po porządkowaniu stary wpis bywa bez pliku); None: pliku nie ma nigdzie."""
    if (s := stan_pliku(z[1], tylko_znane)) == "jest":
        return z
    inne = [(stan_pliku(x[1], tylko_znane), x) for x in _indeks.get("kopie", {}).get(_klucz(z[1], z[0]), ())]
    if not any(t == "jest" for t, _ in inne) and s == "brak" and (n := nowy_adres(z[1])) and stan_pliku(n, tylko_znane) == "jest":
        return (z[0], n, *z[2:])
    return next((x for t, x in inne if t == "jest"), None) or (z if s == "odlaczony" else next((x for t, x in inne if t == "odlaczony"), None))


def nowy_adres(sc: str) -> str | None:
    """Adres po przeprowadzce całej biblioteki, np. „Z:\\Uporządkowane\\…” → „\\\\serwer\\photo\\Uporządkowane\\…”."""
    return next((nowy + sc[len(stary):] for stary, nowy in list(_nowe_miejsca.items()) if sc.startswith(stary)), None)


def _mozliwe_adresy(sc: str, korzenie: list[str]):
    """(stary początek, nowy początek) do sprawdzenia: ten sam układ folderów w znanych folderach, na ich dyskach i serwerach."""
    s = "\\" if "\\" in sc else "/"
    czesci = re.split(r"[\\/]", sc[len(_dysk(sc)):].strip("\\/"))
    dysk, byly = _dysk(sc).rstrip("\\/") + s, set()

    def para(i: int, baza: str):
        stary = dysk + s.join(czesci[:i + 1]) + s
        nowy = baza.rstrip("\\/") + s
        if nowy != stary and (stary, nowy) not in byly:
            byly.add((stary, nowy))
            yield stary, nowy
    for k in korzenie:
        nazwa = re.split(r"[\\/]", k.rstrip("\\/"))[-1].lower()
        for i, c in enumerate(czesci[:-1]):
            if c.lower() == nazwa:
                yield from para(i, k)
    if len(czesci) < 2:
        return
    for k in korzenie:
        d = _dysk(k).rstrip("\\/")
        if d:
            yield from para(0, d + s + czesci[0])
        if d.startswith("\\\\"):
            for u in UDZIALY:
                yield from para(0, "\\\\" + re.split(r"[\\/]", d)[2] + "\\" + u + "\\" + czesci[0])


def _szukaj_biblioteki(brakujace: list[str], korzenie: list[str], plik: str | None = None) -> None:
    """Kilka brakujących plików z różnych folderów wystarczy, żeby trafić na przeniesioną bibliotekę. Tylko odczyt."""
    proby, foldery = Counter(), set()
    for sc in brakujace:
        f = re.sub(r"[\\/][^\\/]*$", "", sc)
        d = _dysk(sc)
        if f in foldery or proby[d] >= PROB_SZUKANIA or nowy_adres(sc):
            continue
        foldery.add(f)
        proby[d] += 1
        for stary, nowy in _mozliwe_adresy(sc, korzenie):
            if os.path.isfile(nowy + sc[len(stary):]):
                _nowe_miejsca[stary] = nowy
                LOG.info("Zdjęcia wypraw: przeniesiona biblioteka %s → %s", stary, nowy)
                if plik:
                    plik_json.zapisz(plik, _nowe_miejsca)
                break
    if proby:
        LOG.info("Zdjęcia wypraw: szukanie przeniesionej biblioteki, sprawdzone foldery %s, znane nowe miejsca %s", dict(proby), _nowe_miejsca or "brak")


def stan_sprawdzania() -> str:
    """Do raportu: czy sprawdzanie plików wypraw po starcie już się skończyło."""
    return "jeszcze nie zaczęte" if not _indeks.get("znak") else "sprawdzone" if _indeks.get("sprawdzone") else "trwa"


def nowe_korzenie() -> list[str]:
    return [n.rstrip("\\/") for n in _nowe_miejsca.values()]


def _klucz(sc: str, data) -> tuple[str, str]:
    return re.split(r"[\\/]", sc)[-1].lower(), str(data)[:19].replace("T", " ")


def _przejrzyj_foldery(sciezki: list[str]) -> None:
    """Zawartość folderów czytana kilkoma wątkami naraz: na dysku sieciowym czeka się głównie na odpowiedź serwera."""
    from concurrent.futures import ThreadPoolExecutor
    foldery = {re.sub(r"[\\/][^\\/]*$", "", s): s for s in sciezki}
    with ThreadPoolExecutor(8, thread_name_prefix="podroze-foldery") as w:
        list(w.map(stan_pliku, foldery.values()))


def _sprawdz_pliki(lista: list[tuple], znak, korzenie=(), plik=None) -> None:
    """W tle: czyta foldery zdjęć, żeby liczby i okładki na liście wypraw nie obejmowały nieistniejących plików."""
    t0, ile = time.time(), Counter()
    if plik and not _nowe_miejsca:
        try:
            _nowe_miejsca.update({k: v for k, v in (plik_json.czytaj(plik) or {}).items() if isinstance(v, str)})
        except OSError:
            pass      # nowe miejsce znajdzie się jeszcze raz
    _przejrzyj_foldery([z[1] for z in lista])
    # kopie i nowe miejsca tylko tam, gdzie pierwszego adresu już nie ma
    _przejrzyj_foldery([x[1] for z in lista if stan_pliku(z[1]) != "jest" for x in _indeks.get("kopie", {}).get(_klucz(z[1], z[0]), ())])
    brakuje = [z[1] for z in lista if not zywe(z)]
    if brakuje and korzenie:
        _szukaj_biblioteki(brakuje, list(korzenie), plik)
    for z in lista:
        if _indeks.get("znak") != znak:
            return      # baza się zmieniła, sprawdzi to następny przebieg
        if (s := stan_pliku(z[1])) != "jest":
            y = zywe(z)
            ile["inna kopia" if y and y is not z else f"{'dysk odłączony' if s == 'odlaczony' else 'bez pliku'}: {_dysk(z[1])}"] += 1
    if _indeks.get("znak") == znak:
        _indeks["sprawdzone"] = True
    LOG.info("Zdjęcia wypraw: %s wpisów, %s (%.1f s)", len(lista), dict(ile) or "wszystkie pliki są", time.time() - t0)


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
    from . import twarze
    b = bazy(stan)
    zapis = (str(stan.katalog), tuple((k, p, _znak(p)) for k, p in b))
    with _blok:
        _indeks["bazy"] = b
        # do tej samej bazy zapisują też twarze, autorzy i miniatury: sama data pliku nie znaczy, że zmieniły się zdjęcia
        if _indeks.get("zapis") == zapis or _indeks.get("zapis", ("",))[0] == zapis[0] and time.time() - _indeks["czytane"] < 30 and any(twarze.stan(p).get("trwa") for _, p in b):
            return _indeks["lista"]
        dane, odciski = [], []
        for k, plik in b:
            db = skaner.otworz_baze(plik)
            try:
                dane.append((k, db.execute("SELECT rowid, sciezka, data, lat, lon, rozmiar, coalesce(aparat, '') FROM pliki WHERE rodzaj='zdjecie' AND data IS NOT NULL ORDER BY rowid").fetchall()))
            finally:
                db.close()
            odciski.append((k, plik, len(dane[-1][1]), hash(tuple(dane[-1][1]))))
        korzenie = [os.path.normcase(str(k)).rstrip("\\/") + os.sep for k in stan.podroze_korzenie()]
        znak = (str(stan.katalog), tuple(odciski), tuple(korzenie))
        _indeks.update(zapis=zapis, czytane=time.time())
        if _indeks.get("znak") == znak:
            return _indeks["lista"]
        wynik, byly, kopie, dobre = [], {}, {}, set()
        for k, wiersze in dane:
            for rid, sc, data, lat, lon, rozmiar, aparat in wiersze:
                czesci = re.split(r"[\\/]", sc)
                klucz = _klucz(sc, data)
                if duplikaty.FOLDER_ODLOZONE in czesci or k and not os.path.normcase(sc).startswith(tuple(korzenie)):
                    continue
                z = (str(data), sc, lat, lon, k, rid)
                if aparat and (rozmiar or 0) >= DOBRE_BAJTY:
                    dobre.add((k, rid))
                if klucz in byly:
                    if byly[klucz] != sc:
                        kopie.setdefault(klucz, []).append(z)
                    continue
                byly[klucz] = sc
                wynik.append(z)
        wynik.sort(key=lambda x: x[0])
        _indeks.update(znak=znak, lista=wynik, kopie=kopie, dobre=dobre, sprawdzone=False)
        threading.Thread(target=_sprawdz_pliki, args=(wynik, znak, stan.podroze_korzenie(), str(podroze.folder_danych(stan.katalog) / "przeprowadzki.json")), daemon=True, name="podroze-pliki").start()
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
    wynik, tytuly, zdjecia = {}, {}, {}
    miniatury = plik.parent / "thumbnails"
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
        zdjecia[str(t.get("id") or f"trip-{i}")] = [_stare(p, miniatury) for p in t.get("photos") or [] if isinstance(p, dict) and (p.get("filePath") or p.get("filename") or p.get("name"))]
        wynik[str(t.get("id") or f"trip-{i}")] = (str(t["startDate"])[:10], str(t.get("endDate") or t["startDate"])[:10], frozenset(daleko or k))
    with _blok:
        _trasy.update(znak=znak, dane=wynik, tytuly=tytuly, zdjecia=zdjecia)
    return wynik


def _stare(p: dict, miniatury) -> tuple[str, str, bool]:
    """(nazwa jak w aplikacji, ścieżka, czy jest miniatura z importu) zdjęcia zapisanego w danych wyprawy."""
    sc = str(p.get("filePath") or "")
    adresy = [str(p.get(k) or "") for k in ("thumbnailUrl", "url")]
    m = next((m for a in adresy if (m := re.search(r"thumbnails/([^/?#]+)", a))), None)
    mini = any(a.startswith("data:") for a in adresy) or bool(m and stan_pliku(str(miniatury / unquote(m[1]))) == "jest")
    if not sc and (q := next((q for a in adresy if (q := re.search(r"[?&](?:path|file)=([^&]+)", a))), None)):
        sc = unquote(q[1])
    return re.split(r"[\\/]", str(p.get("filename") or p.get("name") or sc))[-1].lower(), sc, mini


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
        if z := zywe(z):
            wynik.append(wpis(z))
    return wynik


def wpis(z: tuple) -> dict:
    """Jedno zdjęcie w postaci, jaką zna aplikacja Podróży."""
    data, sc, lat, lon, k, rid = z
    nazwa, gps = re.split(r"[\\/]", sc)[-1], lat is not None and lon is not None
    return {"id": f"lib{k}{rid}", "name": nazwa, "filename": nazwa, "filePath": sc, "timestamp": data,
            "url": adres_mini(z), "fullUrl": "api/photo?path=" + quote(sc), "lat": lat if gps else None, "lon": lon if gps else None,
            "hasGps": gps, "geotagSource": "exif_camera" if gps else "", "fromLibrary": True,
            **({"odlaczony": _dysk(sc)} if stan_pliku(sc) == "odlaczony" else {})}


def _okladki(l: list[tuple], ukryte=(), ile: int = 5, do: float = float("inf")) -> list[tuple]:
    """Do pięciu zdjęć na okładkę: z aparatu, w pełnej wielkości, z różnych chwil wyprawy; pierwsze ze środka. Każde sprawdzone na dysku,
    bo spis bywa starszy niż ostatnia przeprowadzka plików, a jedno martwe zdjęcie zamieniało okładkę w mapę."""
    dobre = _indeks.get("dobre") or set()
    grupy = [[z for z in l if z[4:] in dobre and z[2] is not None], [z for z in l if z[4:] in dobre], [z for z in l if z[2] is not None], l]
    wynik, byly = [], set()
    for g in grupy:
        n = len(g)
        proby = [g[n // 2], *(g[i * n // ile] for i in range(ile)), *(g[i * n // 20] for i in range(20))] if n else []
        for z in dict.fromkeys(proby):
            znane = time.time() > do      # lista wypraw nie czeka na wolny dysk: reszta okładek po sprawdzeniu plików w tle
            y = zywe(z, znane)
            if y and y[1] not in byly and y[1] not in ukryte and stan_pliku(y[1], znane) == "jest":
                byly.add(y[1])
                wynik.append(y)
            if len(wynik) == ile:
                return wynik
        if wynik:      # mniej, ale dobrych: nie dokładamy rozmytych obrazków ani zrzutów ekranu
            return wynik
    return wynik


def liczniki(stan, ukryte=()) -> dict:
    """Dla każdej wyprawy: ile ma zdjęć, okładka i kilka miniatur na listę — jednym zapytaniem dla wszystkich."""
    wynik, w = {}, wszystkie(stan)   # raz na całość, nie raz na wyprawę
    from . import wspomnienia
    try:
        podpisane = wspomnienia.podpisane_twarze(stan, _indeks.get("bazy"))
    except Exception:  # noqa: BLE001 — uczestnicy są dodatkiem do liczników
        LOG.exception("Podróże: uczestnicy wypraw")
        podpisane = {}
    termin = time.time() + (60 if _indeks.get("sprawdzone") else 4)
    for id_, (od, do, kratki) in trasy(stan.katalog).items():
        wsz = [z for z in z_dni(stan, od, do, kratki, w) if z[1] not in ukryte]
        l = [y for z in wsz if (y := zywe(z, True)) and y[1] not in ukryte]
        if l:
            okl = _okladki(l, ukryte, do=termin)
            kto = wspomnienia.uczestnicy(wsz, podpisane)
            wynik[id_] = {"n": len(l), **({"osoby": kto} if kto else {}), **({"okladka": adres_mini(okl[0]), "mini": [adres_mini(z) for z in okl]} if okl else {})}
        bez = [z[1] for z in wsz if not zywe(z, True)] if _indeks.get("sprawdzone") else []
        if bez:      # wpisy bez pliku: aplikacja mówi, gdzie były, zamiast pokazywać puste miejsca
            gdzie = Counter(re.sub(r"[\\/][^\\/]*$", "", s) for s in bez).most_common(1)[0][0]
            wynik.setdefault(id_, {"n": 0})["bez_pliku"] = {"n": len(bez), "gdzie": gdzie}
    if _indeks.get("sprawdzone"):      # zdjęcia ze starego importu, których pliku nie ma już nigdzie
        nazwy = {re.split(r"[\\/]", z[1])[-1].lower() for z in w}
        for id_, zd in _trasy.get("zdjecia", {}).items():
            brak = [n for n, sc, mini in zd if n not in nazwy and not mini and stan_pliku(sc) != "jest"]
            if brak:
                wynik.setdefault(id_, {"n": 0})["brak"] = brak
    for id_, tytul in _trasy.get("tytuly", {}).items():
        if tytul:
            wynik.setdefault(id_, {"n": 0})["tytul"] = tytul
    return wynik


def podsumuj(w: dict) -> dict:
    """Wynik sprawdzenia zdjęć we wszystkich wyprawach: ile jest w porządku, a gdzie brakuje plików."""
    t = [(x.get("n", 0), (x.get("bez_pliku") or {}).get("n", 0) + len(x.get("brak") or ()), x.get("tytul") or i, (x.get("bez_pliku") or {}).get("gdzie") or "") for i, x in w.items() if isinstance(x, dict)]
    zle = sorted((x for x in t if x[1]), key=lambda x: -x[1])
    return {"ze_zdjeciami": sum(1 for x in t if x[0]), "zdjec": sum(x[0] for x in t), "bez_pliku": sum(x[1] for x in t), "wyprawy_z_brakami": len(zle),
            "bez_zadnego": sum(1 for x in zle if not x[0]), "najwiecej": [{"tytul": x[2], "brak": x[1], "jest": x[0], "gdzie": x[3]} for x in zle[:8]]}


def wiersz(stan, id_: int, baza: str = ""):
    plik = dict(bazy(stan)).get(baza)
    if not plik:
        return None
    db = skaner.otworz_baze(plik)   # tylko odczyt
    try:
        r = db.execute("SELECT sciezka, rozmiar, mtime FROM pliki WHERE rowid=? AND rodzaj='zdjecie'", (id_,)).fetchone()
        if r and _nowe_miejsca and (n := nowy_adres(r["sciezka"])) and stan_pliku(r["sciezka"]) == "brak":
            return {"sciezka": n, "rozmiar": r["rozmiar"], "mtime": r["mtime"]}
        return r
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


def mini_pliku(stan, plik, prostuj: bool = False, bok: int = 600) -> bytes | None:
    """Mała wersja zdjęcia podanego ścieżką (dane starego importu), zapamiętana na dysku."""
    import hashlib
    import io
    from pathlib import Path

    from . import analiza
    try:
        st = os.stat(plik)
        k = hashlib.sha1(f"{plik}|{st.st_size}|{st.st_mtime}|{prostuj}{'' if bok == 600 else bok}".encode()).hexdigest()
        cel = Path(stan.katalog) / "miniatury" / "podroze" / f"{k}.jpg"
        if cel.is_file():
            return cel.read_bytes()
        # duża okładka z samego zdjęcia: miniatura zapisana w pliku bywa za mała i po rozciągnięciu rozmyta
        im = analiza._obraz_do_tekstu(str(plik), bok=bok) if bok > 600 else analiza.miniatura(str(plik), min_bok=200)[0]
        im = wyprostuj(im) if prostuj else im
        im.thumbnail((bok, bok))
        buf = io.BytesIO()
        im.convert("RGB").save(buf, "JPEG", quality=84)
        cel.parent.mkdir(parents=True, exist_ok=True)
        cel.write_bytes(buf.getvalue())
        return buf.getvalue()
    except Exception:  # noqa: BLE001 — nieczytelny plik: aplikacja pokaże znak zastępczy
        return None
