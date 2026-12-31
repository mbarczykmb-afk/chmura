"""🐘 Test na dużej bibliotece: sztuczny zbiór ok. 100 tys. plików i „wolny dysk”.

Mierzy najczęstsze zapytania okna na bazie z --ile plikami i liczy, ile razy każde sięga do dysku: na NAS-ie jedno
sięgnięcie to kilka–kilkadziesiąt ms, więc zapytanie, które pyta dysk o każdy plik, zawiesza okno.
Uruchamianie:  python narzedzia/duza_biblioteka.py --ile 100000 [--folder katalog-roboczy]
Kod wyjścia 1, gdy coś przekracza limit.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def zbuduj(folder: Path, ile: int) -> Path:
    """Baza Przeglądarki z `ile` plikami. Na dysku leżą prawdziwe pliki (dowiązania do kilkudziesięciu wzorów)."""
    from PIL import Image

    from katalogator import podroze, skaner, twarze
    los = random.Random(7)
    dane, zdj = folder / "dane", folder / "zdjecia"
    wzory = folder / "wzory"
    wzory.mkdir(parents=True, exist_ok=True)
    for i in range(24):
        Image.effect_noise((900, 675), 60 + i).convert("RGB").save(wzory / f"{i}.jpg", quality=70)
    miejsca = [(32.7, -16.9), (39.6, 2.9), (49.3, 19.9), (52.2, 21.0), (50.1, 14.4), None, None]
    db = skaner.otworz_baze(dane / "przegladarka" / "katalog.db") if (dane / "przegladarka").mkdir(parents=True, exist_ok=True) is None else None
    twarze.przygotuj(db)
    kol = [r[1] for r in db.execute("PRAGMA table_info(pliki)")]
    wiersze = []
    for i in range(ile):
        rok, mies, dzien = 2004 + i * 21 // ile, los.randrange(1, 13), los.randrange(1, 28)
        gdzie = zdj / str(rok) / f"{mies:02d}"
        if i % 400 == 0 or not gdzie.is_dir():
            gdzie.mkdir(parents=True, exist_ok=True)
        sc = gdzie / f"IMG_{i:06d}.jpg"
        w = wzory / f"{i % 24}.jpg"
        try:
            os.link(w, sc)
        except FileExistsError:
            pass
        except OSError:                                   # za dużo dowiązań do jednego pliku albo dysk bez nich
            sc.write_bytes(w.read_bytes())
        m = los.choice(miejsca)
        p = {"sciezka": str(sc), "korzen": str(zdj), "wzgledna": f"{rok}/{mies:02d}/{sc.name}", "nazwa": sc.name, "rozszerzenie": ".jpg", "rodzaj": "zdjecie",
             "rozmiar": 200000 + i % 9000, "mtime": 1.6e9, "skan": 1, "data": f"{rok}-{mies:02d}-{dzien:02d}T{los.randrange(8, 21):02d}:{los.randrange(60):02d}:00",
             "zrodlo_daty": "exif", "aparat": los.choice(["SM-S901B", "SM-S911B", "Canon EOS"]), "lat": m and m[0] + los.random() / 9, "lon": m and m[1] + los.random() / 9}
        wiersze.append([p.get(k) for k in kol])
    db.executemany(f"INSERT OR REPLACE INTO pliki({','.join(kol)}) VALUES ({','.join('?' * len(kol))})", wiersze)
    for i in range(60):
        o = db.execute("INSERT INTO g_osoby(nazwa) VALUES (?)", (f"Osoba {i}" if i < 25 else "",)).lastrowid
        db.executemany("INSERT INTO g_twarze(sciezka,x,y,w,h,wynik,wektor,miniatura,osoba) VALUES (?,.1,.1,.2,.2,1,x'00',x'00',?)",
                       [(wiersze[los.randrange(ile)][kol.index("sciezka")], o) for _ in range(max(5, ile // 400))])
    db.commit()
    db.close()
    f = podroze.folder_danych(dane)
    f.mkdir(parents=True, exist_ok=True)
    wypr = [{"id": f"w{n}", "title": f"Wyprawa {n}", "startDate": f"{2005 + n % 20}-{n % 12 + 1:02d}-03", "endDate": f"{2005 + n % 20}-{n % 12 + 1:02d}-10",
             "days": [{"date": f"{2005 + n % 20}-{n % 12 + 1:02d}-{d:02d}", "path": [[39.6 + d / 100 + j / 900, 2.9] for j in range(60)], "events": []} for d in range(3, 11)]} for n in range(80)]
    (f / "sample-trips.json").write_text(json.dumps({"trips": wypr}), encoding="utf-8")
    return dane


class Dysk:
    """Liczy sięgnięcia do folderu ze zdjęciami (stat, open, listowanie) w trakcie jednego zapytania."""

    def __init__(self, korzen: Path):
        self.korzen, self.n, self.wlaczony = str(korzen), 0, False
        sys.addaudithook(self._hak)
        self._stat, self._zawijane = os.stat, []
        for n in ("stat", "lstat"):
            f = getattr(os, n)
            setattr(os, n, self._z(f))
        import genericpath
        for m in {os.path, genericpath}:
            for n in ("isfile", "exists", "getmtime", "getsize", "isdir"):
                setattr(m, n, self._z(getattr(m, n)))

    def _z(self, f):
        def g(p, *a, **k):
            if self.wlaczony and str(p).startswith(self.korzen):
                self.n += 1
            return f(p, *a, **k)
        return g

    def _hak(self, zd, arg):
        if self.wlaczony and zd in ("open", "os.scandir", "os.listdir") and arg and isinstance(arg[0], (str, os.PathLike)) and str(arg[0]).startswith(self.korzen):
            self.n += 1


# (nazwa, funkcja(stan, g), limit s, limit sięgnięć do dysku)
def zapytania():
    from katalogator import galeria, zdjecia_wypraw
    def api(sc, **q):  # noqa: E306
        return lambda s, g: galeria.obsluz_api(g, sc, {k: [str(v)] for k, v in q.items()})
    return [
        ("Oś czasu: lata", api("/api/g/lata"), 1.5, 5),
        ("Oś czasu: pierwsze zdjęcia", api("/api/g/pliki", rok="2015", ile=200), 1.0, 5),
        ("Oś czasu: daleko w głąb", api("/api/g/pliki", rok="2015", od=4000, ile=200), 1.0, 5),
        ("Mapa", api("/api/g/mapa"), 2.5, 5),
        ("Szukaj: rok i miejsce", api("/api/g/szukaj", q="madera 2015"), 2.0, 5),
        ("Szukaj: osoba", api("/api/g/szukaj", q="Osoba 3"), 2.0, 5),
        ("Szukaj: nazwa pliku", api("/api/g/szukaj", q="IMG_012345"), 2.0, 5),
        ("Tego dnia", api("/api/g/tego-dnia"), 1.5, 5),
        ("Osoby", api("/api/g/osoby"), 2.0, 70),
        ("Albumy", api("/api/g/albumy"), 1.0, 5),
        ("Foldery", api("/api/g/foldery"), 2.0, 5),
        ("Aparaty", api("/api/g/aparaty"), 1.5, 5),
        ("Stan okna", lambda s, g: s.stan(), 1.0, 5),
        ("Podróże: liczniki (pierwszy raz)", lambda s, g: zdjecia_wypraw.liczniki(s), 12.0, 600),
        ("Podróże: liczniki (kolejny raz)", lambda s, g: zdjecia_wypraw.liczniki(s), 3.0, 600),
        ("Podróże: zdjęcia wyprawy", lambda s, g: s.podroze_zdjecia("2015-02-03", "2015-02-10"), 3.0, 400),
    ]


def main() -> int:
    a = argparse.ArgumentParser()
    a.add_argument("--ile", type=int, default=100000)
    a.add_argument("--folder")
    a = a.parse_args()
    from katalogator import aplikacja, kopia
    r = Path(a.folder or tempfile.mkdtemp(prefix="katalogator-duza-"))
    t = time.perf_counter()
    dane = r / "dane"
    if not (dane / "przegladarka" / "katalog.db").is_file():
        zbuduj(r, a.ile)
    print(f"Biblioteka: {a.ile} plików ({time.perf_counter() - t:.0f} s)\n")
    t = time.perf_counter()
    s = aplikacja.Stan(dane)
    s.przegladarka.ustaw_foldery([str(r / "zdjecia")])
    g = s.przegladarka.galeria
    print(f"{'Start programu':36} {time.perf_counter() - t:7.2f} s")
    dysk = Dysk(r / "zdjecia")
    zle = []
    for nazwa, f, limit, limit_dysku in zapytania():
        dysk.n, dysk.wlaczony = 0, True
        t = time.perf_counter()
        try:
            w = f(s, g)
            blad = "" if w is not None else "brak odpowiedzi"
        except Exception as e:  # noqa: BLE001
            blad = f"{type(e).__name__}: {e}"
        czas = time.perf_counter() - t
        dysk.wlaczony = False
        ok = not blad and czas <= limit and dysk.n <= limit_dysku
        if not ok:
            zle.append(nazwa)
        print(f"{nazwa:36} {czas:7.2f} s  dysk {dysk.n:6}  {'ok' if ok else 'ZA WOLNO' if not blad else 'BŁĄD ' + blad}")
    t = time.perf_counter()
    b = kopia.braki(str(r / "zdjecia"), str(r / "wzory"))
    print(f"{'Porównanie z kopią (w tle)':36} {time.perf_counter() - t:7.2f} s  plików {b['plikow']}")
    print("\nWszystko w limitach." if not zle else "\nPoza limitem: " + ", ".join(zle))
    return bool(zle)


if __name__ == "__main__":
    sys.exit(main())
