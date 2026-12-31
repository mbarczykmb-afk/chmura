"""📍 Lokalizacja i 📅 data zdjęć i filmów ustawiane ręcznie: dodawanie, zmiana (np. przesunięcie pinezki) i usuwanie.

- JPEG: GPS zapisywany w EXIF samego pliku — bez ponownego kodowania obrazu (podmieniamy tylko segment EXIF),
  przez plik tymczasowy i podmianę; data modyfikacji pliku zostaje ta sama. Widzą to inne programy (Windows,
  Google Zdjęcia, telefony).
- Pozostałe (HEIC, PNG, RAW, filmy): plik `<nazwa>.xmp` obok (format Lightroom / darktable / digiKam) —
  oryginał nie jest ruszany. Znacznik `katalogator:Lokalizacja` sprawia, że przy skanie ten plik ma pierwszeństwo
  przed GPS zapisanym w samym pliku („brak” = lokalizacja usunięta).
"""

from __future__ import annotations

import os
import re
import sqlite3
from datetime import datetime

from . import indeks
from .logi import LOG

ZNACZNIK = b"katalogator:Lokalizacja"
NASZ = b"xmlns:katalogator="  # każdy .xmp zapisany przez Katalogator (lokalizacja i/lub data)
_DATA_XMP = re.compile(rb'katalogator:Data="([^"]+)"')
_GPS_XMP = re.compile(rb'exif:GPSLatitude="[^"]*" exif:GPSLongitude="[^"]*"')
_JPEG = (".jpg", ".jpeg", ".jfif")


def _dms(w: float) -> tuple[float, float, float]:
    w = abs(w)
    st = int(w)
    m = int((w - st) * 60)
    s = round(((w - st) * 60 - m) * 60, 4)
    return float(st), float(m), s


def _segmenty(dane: bytes):
    """(początek, koniec, znacznik) segmentów JPEG przed danymi obrazu."""
    if dane[:2] != b"\xff\xd8":
        raise ValueError("to nie jest prawidłowy plik JPEG")
    i = 2
    while i + 4 <= len(dane):
        if dane[i] != 0xFF:
            raise ValueError("uszkodzona struktura JPEG")
        while dane[i + 1] == 0xFF:  # bajty wypełnienia
            i += 1
        znak = dane[i + 1]
        if znak in (0xDA, 0xD9):  # początek danych obrazu / koniec
            return
        if 0xD0 <= znak <= 0xD7 or znak == 0x01:
            i += 2
            continue
        dl = int.from_bytes(dane[i + 2:i + 4], "big")
        yield i, i + 2 + dl, znak
        i += 2 + dl


def _jpeg_z_nowym_exif(dane: bytes, exif: bytes) -> bytes:
    if len(exif) + 2 > 65535:
        raise ValueError("dane EXIF są za duże")
    nowy = b"\xff\xe1" + (len(exif) + 2).to_bytes(2, "big") + exif
    wstaw = 2
    for p, k, znak in _segmenty(dane):
        if znak == 0xE1 and dane[p + 4:p + 10] == b"Exif\x00\x00":
            return dane[:p] + nowy + dane[k:]
        if znak == 0xE0 and p == 2:  # po nagłówku JFIF
            wstaw = k
    return dane[:wstaw] + nowy + dane[wstaw:]


def _zmien_exif_jpeg(sciezka: str, zmien, sprawdz) -> None:
    """Podmiana samego segmentu EXIF (obraz bez ponownego kodowania), przez plik tymczasowy; data pliku bez zmian.
    zmien(exif) — zmienia dane; sprawdz(exif nowego pliku) -> bool."""
    from PIL import Image
    with open(sciezka, "rb") as f:
        dane = f.read()
    with Image.open(sciezka) as im:
        exif = im.getexif()
    zmien(exif)
    nowe = _jpeg_z_nowym_exif(dane, exif.tobytes())
    st = os.stat(sciezka)
    tmp = os.path.join(os.path.dirname(sciezka), "." + os.path.basename(sciezka) + ".katalogator-tmp")
    try:
        with open(tmp, "wb") as f:
            f.write(nowe)
            f.flush()
            os.fsync(f.fileno())   # zanik prądu po podmianie nie zostawi pustego oryginału
        # sprawdzenie przed podmianą: obraz się otwiera, a zapisane dane są takie, jak trzeba
        with Image.open(tmp) as im:
            im.verify()
        with Image.open(tmp) as im:
            if not sprawdz(im.getexif()):
                raise ValueError("zapis danych EXIF nie powiódł się")
        os.replace(tmp, sciezka)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    os.utime(sciezka, (st.st_atime, st.st_mtime))  # data modyfikacji bez zmian


def _zapisz_jpeg(sciezka: str, lat: float | None, lon: float | None) -> None:
    def zmien(exif):
        gps = exif.get_ifd(0x8825)
        gps.clear()
        if lat is None:
            exif.pop(0x8825, None)
        else:
            gps.update({0: b"\x02\x03\x00\x00", 1: "N" if lat >= 0 else "S", 2: _dms(lat),
                        3: "E" if lon >= 0 else "W", 4: _dms(lon)})
    _zmien_exif_jpeg(sciezka, zmien, lambda e: (lat is None) == (not e.get_ifd(0x8825).get(2)))
    _usun_nasz_xmp(sciezka, tylko="gps")


def _zapisz_jpeg_date(sciezka: str, data: datetime) -> None:
    tekst = data.strftime("%Y:%m:%d %H:%M:%S")

    def zmien(exif):
        exif[0x0132] = tekst                    # DateTime
        ifd = exif.get_ifd(0x8769)              # Exif: DateTimeOriginal, DateTimeDigitized
        ifd[0x9003] = tekst
        ifd[0x9004] = tekst
    _zmien_exif_jpeg(sciezka, zmien, lambda e: e.get_ifd(0x8769).get(0x9003) == tekst)
    _usun_nasz_xmp(sciezka, tylko="data")


_PROCENT = {0: 0, 1: 1, 2: 25, 3: 50, 4: 75, 5: 99}   # RatingPercent (tak zapisuje Eksplorator Windows)


def zapisz_ocene_tagi(sciezka: str, ocena: int, tagi: list[str]) -> bool:
    """★ ocena 0–5 i 🏷 tagi w EXIF zdjęcia JPEG (Rating, RatingPercent, XPKeywords) — widać je w Eksploratorze
    Windows (Właściwości → Szczegóły) i w programach zdjęciowych. Inne formaty: False (zostają w bazie programu)."""
    if os.path.splitext(sciezka)[1].lower() not in _JPEG:
        return False
    ocena = max(0, min(5, int(ocena)))
    slowa = ";".join(t for t in tagi if t)
    kodowane = (slowa.encode("utf-16-le") + b"\0\0") if slowa else b""

    def zmien(exif):
        exif[0x4746], exif[0x4749] = ocena, _PROCENT[ocena]
        if kodowane:
            exif[0x9C9E] = kodowane
        elif 0x9C9E in exif:
            del exif[0x9C9E]

    def sprawdz(exif):
        k = exif.get(0x9C9E)
        k = bytes(k) if isinstance(k, (bytes, tuple, list)) else b""
        return exif.get(0x4746) == ocena and (k.rstrip(b"\0") == kodowane.rstrip(b"\0"))
    _zmien_exif_jpeg(sciezka, zmien, sprawdz)
    return True


_OPIS = re.compile(rb'  <rdf:Description rdf:about="" xmlns:dc=.*?katalogator:Opis="1".*?</rdf:Description>\n', re.S)   # imiona, oceny, tagi (opisy.py)


def _xmp(gps, data: str | None = None, opis: str = "") -> bytes:
    """gps: None — bez lokalizacji w pliku, () — lokalizacja usunięta, (lat, lon) — ustawiona; data: ISO albo None."""
    pola = []
    if gps == ():
        pola.append('katalogator:Lokalizacja="brak"')
    elif gps:
        lat, lon = gps

        def wsp(w, dod, uj):
            st = int(abs(w))
            return f"{st},{(abs(w) - st) * 60:.6f}{dod if w >= 0 else uj}"
        pola.append(f'exif:GPSLatitude="{wsp(lat, "N", "S")}" exif:GPSLongitude="{wsp(lon, "E", "W")}" '
                    f'katalogator:Lokalizacja="reczna"')
    if data:
        pola.append(f'exif:DateTimeOriginal="{data}" katalogator:Data="{data}"')
    return ('<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>\n'
            '<x:xmpmeta xmlns:x="adobe:ns:meta/">\n'
            ' <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">\n'
            '  <rdf:Description rdf:about="" xmlns:exif="http://ns.adobe.com/exif/1.0/"\n'
            '    xmlns:katalogator="https://github.com/mbarczykmb-afk/chmura/ns/1.0/"\n'
            f'    {" ".join(pola)}/>\n{opis}'
            ' </rdf:RDF>\n'
            '</x:xmpmeta>\n<?xpacket end="w"?>\n').encode("utf-8")


def _nasz_xmp(sciezka: str) -> str:
    return sciezka + ".xmp"


def _czytaj_nasz(sciezka: str):
    """(gps, data) z naszego .xmp obok pliku; (None, None), gdy go nie ma. Cudzy .xmp — ValueError."""
    x = _nasz_xmp(sciezka)
    try:
        with open(x, "rb") as f:
            dane = f.read(100_000)
    except FileNotFoundError:
        return None, None
    if NASZ not in dane and ZNACZNIK not in dane:
        raise ValueError(f"obok jest plik {os.path.basename(x)} innego programu — nie nadpisuję go")
    gps = None
    if b'katalogator:Lokalizacja="brak"' in dane:
        gps = ()
    elif ZNACZNIK in dane:
        from .metadane import Metadane, z_xmp
        m = Metadane()
        z_xmp(dane, m)
        gps = (m.lat, m.lon) if m.lat is not None else None
    d = _DATA_XMP.search(dane)
    return gps, (d.group(1).decode() if d else None)


def _opis_z_pliku(sciezka: str) -> str:
    try:
        with open(_nasz_xmp(sciezka), "rb") as f:
            m = _OPIS.search(f.read(200_000))
        return m.group(0).decode("utf-8") if m else ""
    except OSError:
        return ""


def _usun_nasz_xmp(sciezka: str, tylko: str | None = None) -> None:
    """Usuwa nasz .xmp (albo tylko jego część: „gps” / „data”, gdy druga część zostaje)."""
    try:
        gps, data = _czytaj_nasz(sciezka)
    except (OSError, ValueError):
        return
    if tylko == "gps":
        gps = None
    elif tylko == "data":
        data = None
    else:
        gps = data = None
    x, opis = _nasz_xmp(sciezka), _opis_z_pliku(sciezka)
    try:
        if gps is None and data is None and not opis:
            if os.path.exists(x):
                os.remove(x)
        else:
            _zapisz_tresc(x, _xmp(gps, data, opis))
    except OSError:
        pass


def _zapisz_tresc(x: str, tresc: bytes) -> None:
    tmp = x + ".katalogator-tmp"
    with open(tmp, "wb") as f:
        f.write(tresc)
    os.replace(tmp, x)


def _zapisz_xmp(sciezka: str, lat: float | None, lon: float | None) -> None:
    _, data = _czytaj_nasz(sciezka)  # data ustawiona wcześniej zostaje
    _zapisz_tresc(_nasz_xmp(sciezka), _xmp(() if lat is None else (lat, lon), data, _opis_z_pliku(sciezka)))


def _zapisz_xmp_date(sciezka: str, data: datetime) -> None:
    gps, _ = _czytaj_nasz(sciezka)  # lokalizacja ustawiona wcześniej zostaje
    _zapisz_tresc(_nasz_xmp(sciezka), _xmp(gps, data.isoformat(timespec="seconds"), _opis_z_pliku(sciezka)))


def zapisz_w_pliku(sciezka: str, lat: float | None, lon: float | None) -> None:
    if os.path.splitext(sciezka)[1].lower() in _JPEG:
        _zapisz_jpeg(sciezka, lat, lon)
    else:
        _zapisz_xmp(sciezka, lat, lon)


def zapisz_date_w_pliku(sciezka: str, data: datetime) -> None:
    if os.path.splitext(sciezka)[1].lower() in _JPEG:
        _zapisz_jpeg_date(sciezka, data)
    else:
        _zapisz_xmp_date(sciezka, data)


def ustaw_date(db: sqlite3.Connection, ids: list[int], tekst: str) -> dict:
    """📅 Data zrobienia zdjęcia / nagrania filmu ustawiona ręcznie: w pliku (EXIF albo .xmp obok) i w bazie."""
    try:
        data = datetime.fromisoformat(str(tekst).strip().replace(" ", "T"))
    except ValueError:
        return {"blad": "Nieprawidłowa data."}
    if not 1900 <= data.year <= datetime.now().year + 1:
        return {"blad": "Nieprawidłowa data."}
    iso = data.isoformat(timespec="seconds")
    zmienione, bledy, poprzednie, sciezki = 0, [], {}, []
    for i in dict.fromkeys(int(x) for x in ids):
        r = db.execute("SELECT rowid, sciezka, wzgledna, rodzaj, rozmiar, mtime, data FROM pliki WHERE rowid=?",
                       (i,)).fetchone()
        if not r or r["rodzaj"] not in ("zdjecie", "film"):
            bledy.append("Plik nieaktualny — przeskanuj ponownie.")
            continue
        try:
            st = os.stat(r["sciezka"])
            if (st.st_size, st.st_mtime) != (r["rozmiar"], r["mtime"]):
                raise ValueError("plik zmienił się od skanu — przeskanuj ponownie")
            zapisz_date_w_pliku(r["sciezka"], data)
            st = os.stat(r["sciezka"])
        except (OSError, ValueError) as e:
            bledy.append(f"{r['wzgledna']}: {getattr(e, 'strerror', None) or e}")
            continue
        poprzednie[i] = r["data"]
        db.execute("UPDATE pliki SET data=?, zrodlo_daty='exif', rozmiar=?, mtime=? WHERE rowid=?",
                   (iso, st.st_size, st.st_mtime, i))
        try:
            db.execute("DELETE FROM odciski WHERE sciezka=?", (r["sciezka"],))
        except sqlite3.OperationalError:
            pass
        db.commit()
        sciezki.append(r["sciezka"])
        zmienione += 1
    indeks.usun(sciezki)
    return {"zmienione": zmienione, "bledy": bledy[:20], "poprzednie": poprzednie, "sciezki": sciezki, "data": iso}


def rozeslij_date(baza: str, sciezki: list[str], iso: str) -> None:
    try:
        db = sqlite3.connect(str(baza), timeout=10)
        try:
            for s_ in sciezki:
                try:
                    st = os.stat(s_)
                except OSError:
                    continue
                db.execute("UPDATE pliki SET data=?, zrodlo_daty='exif', rozmiar=?, mtime=? WHERE sciezka=?",
                           (iso, st.st_size, st.st_mtime, s_))
            db.commit()
        finally:
            db.close()
    except sqlite3.Error:
        pass


def ustaw(db: sqlite3.Connection, ids: list[int], lat: float | None, lon: float | None) -> dict:
    """Ustawia (lat, lon) albo usuwa lokalizację (None) wskazanym zdjęciom/filmom: w pliku i w bazie."""
    if lat is not None:
        lat, lon = float(lat), float(lon)
        if not (abs(lat) <= 90 and abs(lon) <= 180):
            return {"blad": "Nieprawidłowe współrzędne."}
        lat, lon = round(lat, 6), round(lon, 6)
    zmienione, bledy, poprzednie, sciezki = 0, [], {}, []
    for i in dict.fromkeys(int(x) for x in ids):
        r = db.execute("SELECT rowid, sciezka, wzgledna, rodzaj, rozmiar, mtime, lat, lon FROM pliki WHERE rowid=?",
                       (i,)).fetchone()
        if not r or r["rodzaj"] not in ("zdjecie", "film"):
            bledy.append("Plik nieaktualny — przeskanuj ponownie.")
            continue
        try:
            st = os.stat(r["sciezka"])
            if (st.st_size, st.st_mtime) != (r["rozmiar"], r["mtime"]):
                raise ValueError("plik zmienił się od skanu — przeskanuj ponownie")
            zapisz_w_pliku(r["sciezka"], lat, lon)
            st = os.stat(r["sciezka"])
        except (OSError, ValueError) as e:
            bledy.append(f"{r['wzgledna']}: {getattr(e, 'strerror', None) or e}")
            continue
        poprzednie[i] = [r["lat"], r["lon"]]
        db.execute("UPDATE pliki SET lat=?, lon=?, rozmiar=?, mtime=? WHERE rowid=?",
                   (lat, lon, st.st_size, st.st_mtime, i))
        try:  # zawartość JPEG-a się zmieniła — odcisk (duplikaty) policzymy od nowa
            db.execute("DELETE FROM odciski WHERE sciezka=?", (r["sciezka"],))
        except sqlite3.OperationalError:
            pass
        db.commit()  # po każdym pliku — zapis do pliku na dysku sieciowym trwa; baza nie czeka zablokowana
        sciezki.append(r["sciezka"])
        zmienione += 1
    db.commit()
    indeks.usun(sciezki)
    return {"zmienione": zmienione, "bledy": bledy[:20], "poprzednie": poprzednie, "sciezki": sciezki,
            "lat": lat, "lon": lon}


def rozeslij_usuniecie(baza: str, sciezki: list[str]) -> int:
    """Pliki odłożone / usunięte w jednej bazie znikają też z innej — propozycja drzewa nie sięgnie po plik,
    który leży już w „Odłożone”. Tylko pliki, których naprawdę nie ma na dysku."""
    sciezki = [s for s in sciezki if not os.path.exists(s)]
    if not sciezki:
        return 0
    from .skaner import otworz_baze
    n = 0
    try:
        db = otworz_baze(baza)
        try:
            for i in range(0, len(sciezki), 500):
                cz = sciezki[i:i + 500]
                n += db.execute(f"DELETE FROM pliki WHERE sciezka IN ({','.join('?' * len(cz))})", cz).rowcount
            db.commit()
        finally:
            db.close()
    except sqlite3.Error as e:
        LOG.warning("Nie udało się usunąć %s plików z bazy %s: %s", len(sciezki), baza, e)
    return n


def rozeslij(baza: str, sciezki: list[str], lat: float | None, lon: float | None) -> None:
    """Ta sama zmiana w innej bazie (inny projekt, Przeglądarka), gdzie te pliki też są."""
    try:
        db = sqlite3.connect(str(baza), timeout=10)
        try:
            for s in sciezki:
                try:
                    st = os.stat(s)
                except OSError:
                    continue
                db.execute("UPDATE pliki SET lat=?, lon=?, rozmiar=?, mtime=? WHERE sciezka=?",
                           (lat, lon, st.st_size, st.st_mtime, s))
            db.commit()
        finally:
            db.close()
    except sqlite3.Error:
        pass
