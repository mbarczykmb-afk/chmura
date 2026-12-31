"""Przeglądarka biblioteki: oś czasu (lata → miesiące) i mapa miejsc (OpenStreetMap).

Działa w oknie programu (dane projektu) i jako osobny serwer tylko do odczytu dla telefonu —
z komputera (sieć domowa / Tailscale, z PIN-em) albo 24/7 z Raspberry Pi:
    python -m katalogator galeria --folder /mnt/mycloud/Biblioteka --pin 1234
"""

from __future__ import annotations

import io
import math
import os
import re
import sqlite3
import threading
import time
from collections import OrderedDict
from pathlib import Path

from . import analiza, autorzy, miejsca, skaner
from .galeria_serwer import SerwerGalerii
from .galeria_wspolne import SCHEMAT_KOLEKCJI, _BLOKADA_SCHEMATU, _FILTR, _GOTOWE, _JEST_RAW, _KOLUMNY, _PORY, _UKR, _nazwa, _nazwa_miejsca, _obok, exif_szczegoly
from .galeria_szukaj import Szukanie
from .galeria_pliki import Pliki
from .galeria_albumy import Albumy
from .galeria_api import ZMIANY_PLIKOW, obsluz_api, obsluz_post, obsluz_usuwanie, wyslij_strumien, wyslij_zip  # noqa: F401 — dostępne też stąd
from .galeria_serwer import losowy_pin  # noqa: F401 — dostępne też stąd
from .galeria_pliki import biblioteka_pliku  # noqa: F401 — dostępne też stąd
from .galeria_wspolne import NA_STALE, plik_ui, z_wersja  # noqa: F401 — dostępne też stąd


class Galeria(Szukanie, Pliki, Albumy):
    """Dane dla osi czasu i mapy z bazy skanu. korzenie() -> lista folderów (None = wszystko w bazie)."""

    def __init__(self, baza, korzenie=None, pamiec_min: Path | None = None, tylko_zdjecia_ludzi: bool = False):
        self.baza = baza
        # Przeglądarka całych dysków: pomijamy drobne obrazki bez daty z aparatu/nazwy (ikony, grafiki programów)
        self.filtr = (" AND (zrodlo_daty IN ('exif','film','nazwa') OR rozmiar >= 150000 OR rodzaj = 'film')"
                      if tylko_zdjecia_ludzi else "")
        self.korzenie = korzenie or (lambda: None)
        self.wszystkie_korzenie = None   # Przeglądarka: dyski ze wszystkich zestawów (naprawa albumów)
        self.pamiec_min = pamiec_min  # katalog na miniatury (serwer 24/7) — w oknie tylko pamięć RAM
        self._min: OrderedDict = OrderedDict()
        self._blokada = threading.Lock()

    def _db(self):
        db = skaner.otworz_baze(self.baza)
        db.create_function("pl_lower", 1, lambda s: s.lower() if s else s, deterministic=True)  # SQLite: Ł, Ź…
        if not getattr(self, "_schemat", False):
            with _BLOKADA_SCHEMATU:   # dwa wątki naraz (żądanie + skan w tle) nie mogą jednocześnie dodawać kolumny
                if getattr(self, "_schemat", False):
                    return db
                db.executescript(SCHEMAT_KOLEKCJI)
                if "ukryty" not in {r[1] for r in db.execute("PRAGMA table_info(g_albumy)")}:  # od 1.35: 🙈 ukryte albumy
                    db.execute("ALTER TABLE g_albumy ADD COLUMN ukryty INTEGER NOT NULL DEFAULT 0")
                db.execute("CREATE TABLE IF NOT EXISTS g_ustawienia (klucz TEXT PRIMARY KEY, wartosc TEXT)")
                db.execute("CREATE TABLE IF NOT EXISTS decyzje_dok (sciezka TEXT PRIMARY KEY, dokument INTEGER NOT NULL)")
                if "waznosc" not in {r[1] for r in db.execute("PRAGMA table_info(g_udostepnione)")}:  # od 1.70: link do dnia
                    db.execute("ALTER TABLE g_udostepnione ADD COLUMN waznosc REAL")
                for t in ("g_ulubione", "g_album_pliki"):  # od 1.9.3: nazwa|rozmiar|data — odnajdywanie po przeniesieniu
                    if "klucz" not in {r[1] for r in db.execute(f"PRAGMA table_info({t})")}:
                        db.execute(f"ALTER TABLE {t} ADD COLUMN klucz TEXT")
                db.commit()
                self._schemat = True
        return db

    def _ma_ocr(self) -> bool:
        """Czy w tej bazie jest tekst odczytany z dokumentów (analiza projektu z OCR)."""
        db = self._db()
        try:
            return "ocr_tekst" in {r[1] for r in db.execute("PRAGMA table_info(analiza)")}
        finally:
            db.close()

    @staticmethod
    def _klucz_sql() -> str:  # nazwa pliku (małe litery) | rozmiar | data zdjęcia
        return ("lower(replace(wzgledna, rtrim(wzgledna, replace(replace(wzgledna, '\\', '/'), '/', '')), '')) "
                "|| '|' || rozmiar || '|' || coalesce(data, '')")

    def _napraw_kolekcje(self, db) -> int:
        """Zdjęcia z ulubionych/albumów przeniesione (Katalogator, Odłożone, ręcznie) — odnajdujemy je po nazwie,
        rozmiarze i dacie i poprawiamy ścieżkę. Także po przeniesieniu całej biblioteki na inny dysk (np. My Cloud
        Z: → NAS U:): wpis wskazujący poza oglądane foldery szukamy w oglądanych. Zwraca liczbę naprawionych."""
        k = self._klucz_sql()
        korz = self.korzenie()
        pref = tuple(os.path.normcase(os.path.abspath(r).rstrip("\\/") + os.sep) for r in korz or [])

        def w_zakresie(s: str) -> bool:
            return korz is None or os.path.normcase(s).startswith(pref)
        # dyski ze WSZYSTKICH zestawów Przeglądarki: zdjęcie z innego zestawu (np. kopia na dysku USB) nie jest
        # „przenoszone” na kopię przy przełączeniu zestawu; przepinamy tylko wpisy z dysków, których nigdzie już nie ma
        wszystkie = self.wszystkie_korzenie() if self.wszystkie_korzenie else None
        pref_wsz = tuple(os.path.normcase(os.path.abspath(r).rstrip("\\/") + os.sep) for r in wszystkie or [])

        def do_naprawy(r) -> bool:
            if not r["jest"]:
                return True
            if w_zakresie(r["sciezka"]):
                return False
            return not (pref_wsz and os.path.normcase(r["sciezka"]).startswith(pref_wsz))
        brak = {t: [r for r in db.execute(
                    f"SELECT rowid, sciezka, klucz, sciezka IN (SELECT sciezka FROM pliki) jest FROM {t} "
                    f"WHERE klucz IS NOT NULL").fetchall() if do_naprawy(r)]
                for t in ("g_ulubione", "g_album_pliki")}
        if not any(brak.values()) or korz == []:
            return 0
        # zdjęcie z albumu leży tylko na dysku, którego już nie oglądamy — nie szukamy go przy każdym otwarciu albumu,
        # dopóki nie zmienią się pliki w bazie albo lista brakujących
        stan = (tuple(sorted(r["klucz"] for w in brak.values() for r in w)), pref,
                tuple(db.execute("SELECT COUNT(*), MAX(rowid) FROM pliki").fetchone()))
        if getattr(self, "_bez_zmian_kolekcji", None) == stan:
            return 0
        potrzebne = {r["klucz"] for w in brak.values() for r in w}
        gdzie: dict[str, str] = {}
        for r in db.execute(f"SELECT sciezka, {k} klucz FROM pliki WHERE rodzaj IN ('zdjecie','film')"):
            if r["klucz"] in potrzebne and r["klucz"] not in gdzie and w_zakresie(r["sciezka"]):
                gdzie[r["klucz"]] = r["sciezka"]
        n = 0
        for t, wiersze in brak.items():
            for r in wiersze:
                nowa = gdzie.get(r["klucz"])
                if nowa:
                    db.execute(f"UPDATE OR IGNORE {t} SET sciezka=? WHERE rowid=?", (nowa, r["rowid"]))
                    n += 1
        db.commit()
        self._bez_zmian_kolekcji = None if n else stan
        return n

    def _warunek(self, obszar: tuple | None = None, ukryte: bool = True, raw: bool = False) -> tuple[str, list]:
        """raw=False: surowe pliki, które mają obok gotowe zdjęcie, nie są osobną pozycją."""
        w, arg = self._zakres(ukryte)
        if not raw:
            w += f" AND NOT {_JEST_RAW}"
        if obszar:  # prostokąt z mapy: (lat1, lat2, lon1, lon2)
            w += " AND lat BETWEEN ? AND ? AND lon BETWEEN ? AND ?"
            arg = arg + [min(obszar[:2]), max(obszar[:2]), min(obszar[2:]), max(obszar[2:])]
        return w, arg

    def _rodzaj(self) -> str:
        """Filtr 📷 zdjęcia / 🎬 filmy / 📄 dokumenty z bieżącego zapytania (parametr r) — „” = wszystko."""
        r = getattr(_FILTR, "rodzaj", "")
        if not r:
            return ""
        if not hasattr(self, "_ma_dok"):
            db = skaner.otworz_baze(self.baza)
            try:
                self._ma_dok = bool(db.execute("SELECT 1 FROM sqlite_master WHERE name='decyzje_dok'").fetchone())
            finally:
                db.close()
        # dokument: Twoja decyzja w projekcie albo zdjęcie w folderze „Dokumenty…” (np. Dokumenty z 2023)
        dok = ("((lower(wzgledna) LIKE '%dokument%' AND sciezka NOT IN (SELECT sciezka FROM decyzje_dok WHERE dokument=0))"
               " OR sciezka IN (SELECT sciezka FROM decyzje_dok WHERE dokument=1))") if self._ma_dok \
            else "(lower(wzgledna) LIKE '%dokument%')"
        return {"zdjecie": f" AND rodzaj='zdjecie' AND NOT {dok}", "film": " AND rodzaj='film'",
                "dokument": f" AND rodzaj='zdjecie' AND {dok}"}.get(r, "")

    @staticmethod
    def _kier(domyslna: str = "stare") -> str:
        """⇅ Kolejność z bieżącego zapytania (parametr kol): „nowe” = od najnowszych, „stare” = od najstarszych."""
        return "DESC" if (getattr(_FILTR, "kolejnosc", "") or domyslna) == "nowe" else "ASC"

    # --- 🙈 ukryte albumy (np. „Praca”): ich zdjęcia nie pokazują się na osi czasu, mapie, w szukaniu… -------
    def ukrywanie(self) -> tuple[bool, tuple]:
        """(włączone, id ukrytych albumów) — zapamiętane, odświeżane po każdej zmianie."""
        k = str(self.baza)
        if _UKR.get(k) is None:
            db = self._db()
            try:
                r = db.execute("SELECT wartosc FROM g_ustawienia WHERE klucz='ukrywanie'").fetchone()
                ids = tuple(x[0] for x in db.execute("SELECT id FROM g_albumy WHERE ukryty=1"))
            finally:
                db.close()
            _UKR[k] = (r is None or r[0] != "0", ids)
        return _UKR[k]

    def _bez_ukrytych(self) -> str:
        wl, ids = self.ukrywanie()
        if not wl or not ids:
            return ""
        return (" AND sciezka NOT IN (SELECT sciezka FROM g_album_pliki WHERE album IN (%s))"
                % ",".join(str(int(i)) for i in ids))

    def album_ukryj(self, album: int, tak: bool = True) -> dict:
        db = self._db()
        try:
            db.execute("UPDATE g_albumy SET ukryty=? WHERE id=?", (1 if tak else 0, int(album)))
            db.commit()
        finally:
            db.close()
        _UKR.pop(str(self.baza), None)
        return {"ok": True, "ukryty": bool(tak)}

    def ustaw_ukrywanie(self, wlacz: bool) -> dict:
        db = self._db()
        try:
            db.execute("INSERT OR REPLACE INTO g_ustawienia VALUES ('ukrywanie', ?)", ("1" if wlacz else "0",))
            db.commit()
        finally:
            db.close()
        _UKR.pop(str(self.baza), None)
        return {"ok": True, "ukrywanie": bool(wlacz)}

    @staticmethod
    def _filtry(bez_aparatu: bool = False) -> tuple[str, list]:
        """📷 aparat i 🕐 pora dnia z bieżącego zapytania (parametry ap, pora)."""
        sql, arg = "", []
        ap = getattr(_FILTR, "aparat", None)
        if ap is not None and not bez_aparatu:
            if ap:
                sql += " AND aparat = ?"; arg.append(ap)
            else:
                sql += " AND coalesce(aparat, '') = ''"
        aut = getattr(_FILTR, "autor", "")   # 👤 kto zrobił zdjęcie; „~” = nieoznaczone
        if aut and not getattr(_FILTR, "bez_autora", False):
            sql += " AND sciezka NOT IN (SELECT sciezka FROM g_autorzy WHERE autor<>'')" if aut == "~" else " AND sciezka IN (SELECT sciezka FROM g_autorzy WHERE autor=?)"
            arg += [] if aut == "~" else [aut]
        p = getattr(_FILTR, "pora", "")
        if p in _PORY:
            od, do = _PORY[p]
            godz = "CAST(substr(data, 12, 2) AS INTEGER)"
            sql += " AND length(data) >= 13 AND " + (f"({godz} >= {od} OR {godz} < {do})" if od > do
                                                      else f"{godz} >= {od} AND {godz} < {do}")
        return sql, arg

    def liczba_autorow(self) -> dict[str, int]:
        """Ile zdjęć i filmów każdej osoby jest w oglądanym zakresie; "" = nieoznaczone."""
        _FILTR.bez_autora = True
        try:
            w, arg = self._warunek()
        finally:
            _FILTR.bez_autora = False
        db = self._db()
        try:
            return {r[0]: r[1] for r in db.execute("SELECT coalesce((SELECT x.autor FROM g_autorzy x WHERE x.sciezka = pliki.sciezka), '') a, COUNT(*) "
                                                   f"FROM pliki WHERE rodzaj IN ('zdjecie','film') {w} GROUP BY a", arg)}
        finally:
            db.close()

    def aparaty(self) -> dict:
        """Aparaty i telefony w bieżącym widoku (z liczbą zdjęć) — do filtra 📷."""
        _FILTR.bez_aparatu = True
        try:
            w, arg = self._warunek()
        finally:
            _FILTR.bez_aparatu = False
        db = self._db()
        try:
            r = db.execute(f"SELECT coalesce(aparat, '') a, COUNT(*) n FROM pliki WHERE rodzaj IN ('zdjecie','film') {w} "
                           "GROUP BY a ORDER BY n DESC", arg).fetchall()
        finally:
            db.close()
        return {"aparaty": [[x["a"], x["n"]] for x in r]}

    def _zakres(self, ukryte: bool = True) -> tuple[str, list]:
        u = self._bez_ukrytych() if ukryte else ""
        fs, fa = self._filtry(getattr(_FILTR, "bez_aparatu", False))
        u += fs
        k = self.korzenie()
        if k is None:  # wszystko w bazie
            return self.filtr + self._rodzaj() + u, fa
        if not k:  # zakres pusty (np. biblioteka, gdy nie wybrano miejsca docelowego)
            return " AND 0", []
        czesci, arg = [], []
        for r in k:
            r = os.path.abspath(r)
            pref = r.rstrip("\\/") + os.sep
            czesci.append("(korzen = ? OR substr(sciezka, 1, ?) = ?)")
            arg += [r, len(pref), pref]
        return " AND (" + " OR ".join(czesci) + ")" + self.filtr + self._rodzaj() + u, arg + fa

    def lata(self, obszar: tuple | None = None) -> dict:
        w, arg = self._warunek(obszar)
        db = self._db()
        try:
            lata: dict[str, dict] = {}
            for r in db.execute(
                    f"""SELECT substr(data, 1, 4) rok, CAST(substr(data, 6, 2) AS INTEGER) mies, COUNT(*) n,
                               SUM(lat IS NOT NULL) gps FROM pliki
                        WHERE rodzaj IN ('zdjecie', 'film') AND data IS NOT NULL {w}
                        GROUP BY rok, mies ORDER BY rok DESC, mies DESC""", arg):
                rok = lata.setdefault(r["rok"], {"rok": r["rok"], "n": 0, "gps": 0, "miesiace": []})
                rok["n"] += r["n"]
                rok["gps"] += r["gps"] or 0
                rok["miesiace"].append({"m": r["mies"], "n": r["n"]})
            bez = db.execute(f"SELECT COUNT(*) FROM pliki WHERE rodzaj IN ('zdjecie','film') AND data IS NULL {w}",
                             arg).fetchone()[0]
        finally:
            db.close()
        l = list(lata.values())
        return {"lata": l, "razem": sum(x["n"] for x in l) + bez, "z_gps": sum(x["gps"] for x in l),
                "bez_daty": bez}

    def pliki(self, rok: str, miesiac: int | None, od: int = 0, ile: int = 200, obszar: tuple | None = None) -> dict:
        w, arg = self._warunek(obszar)
        filtr = "substr(data, 1, 4) = ?" + (" AND CAST(substr(data, 6, 2) AS INTEGER) = ?" if miesiac else "")
        k = self._kier()
        a = [str(rok)] + ([int(miesiac)] if miesiac else [])
        db = self._db()
        try:
            razem = db.execute(f"SELECT COUNT(*) FROM pliki WHERE rodzaj IN ('zdjecie','film') AND {filtr} {w}",
                               a + arg).fetchone()[0]
            wiersze = [dict(r) for r in db.execute(
                f"""SELECT {_KOLUMNY} FROM pliki
                    WHERE rodzaj IN ('zdjecie','film') AND {filtr} {w} ORDER BY data {k}, wzgledna {k} LIMIT ? OFFSET ?""",
                a + arg + [int(ile), int(od)])]
        finally:
            db.close()
        for r in wiersze:
            r["nazwa"] = re.split(r"[\\/]", r.pop("wzgledna"))[-1]
        return {"razem": razem, "pliki": wiersze}

    def mapa(self) -> dict:
        """Wszystkie zdjęcia i filmy z GPS — zwięźle: [id, lat, lon, 1 = film]."""
        w, arg = self._warunek()
        db = self._db()
        try:
            punkty = [[r[0], round(r[1], 5), round(r[2], 5), 1 if r[3] == "film" else 0] for r in db.execute(
                f"""SELECT rowid, lat, lon, rodzaj FROM pliki
                    WHERE rodzaj IN ('zdjecie','film') AND lat IS NOT NULL AND lon IS NOT NULL {w}""", arg)]
        finally:
            db.close()
        return {"punkty": punkty}

    def znane_miejsca(self, ile: int = 60) -> dict:
        """Miejsca, które już są w bibliotece (zdjęcia z GPS) — do szybkiego wyboru przy ustawianiu lokalizacji.
        W Polsce — miejscowość, za granicą — okolica ~10 km w danym kraju; punkt = najczęstsze miejsce w grupie.
        `lat` = z ilu różnych lat są zdjęcia (do „to samo miejsce w różnym czasie”)."""
        from . import miejsca
        w, arg = self._warunek()
        db = self._db()
        try:
            komorki = db.execute(
                f"""SELECT round(lat, 3), round(lon, 3), COUNT(*), MAX(data), group_concat(DISTINCT substr(data, 1, 4))
                    FROM pliki WHERE rodzaj IN ('zdjecie','film') AND lat IS NOT NULL AND lon IS NOT NULL {w}
                    GROUP BY 1, 2""", arg).fetchall()
        finally:
            db.close()
        grupy = {}
        for la, lo, n, data, lata in komorki:
            et = miejsca.etykieta(la, lo)
            klucz = (et, round(la, 1), round(lo, 1)) if et.startswith("@") else (et,)
            gr = grupy.setdefault(klucz, {"n": 0, "data": "", "naj": (0, la, lo), "lata": set()})
            gr["n"] += n
            gr["data"] = max(gr["data"], data or "")
            gr["lata"].update((lata or "").split(","))
            if n > gr["naj"][0]:
                gr["naj"] = (n, la, lo)
        wynik = [{"nazwa": _nazwa_miejsca(klucz[0]), "lat": gr["naj"][1], "lon": gr["naj"][2], "n": gr["n"],
                  "data": gr["data"][:10], "lat_n": len(gr["lata"] - {""})} for klucz, gr in grupy.items()]
        wynik.sort(key=lambda x: (-x["n"], x["nazwa"]))
        return {"miejsca": wynik[:ile]}

    def to_samo_miejsce(self, lat: float, lon: float, r: int = 300) -> dict:
        """📍🕰 Zdjęcia i filmy z tego samego miejsca (w promieniu `r` metrów) — od najnowszych, pogrupowane latami."""
        from . import miejsca
        r = max(50, min(int(r or 300), 20000))
        dla = r / 111200
        dlo = dla / max(math.cos(math.radians(lat)), 0.05)
        w, arg = self._warunek()
        teraz = time.strftime("%Y")
        db = self._db()
        try:
            wiersze = [dict(x) for x in db.execute(
                f"""SELECT {_KOLUMNY} FROM pliki WHERE rodzaj IN ('zdjecie','film') AND data IS NOT NULL
                    AND lat BETWEEN ? AND ? AND lon BETWEEN ? AND ? {w}
                    ORDER BY substr(data, 1, 4) {self._kier('nowe')}, data LIMIT 5000""",
                [lat - dla, lat + dla, lon - dlo, lon + dlo] + arg)]
        finally:
            db.close()
        wiersze = [x for x in wiersze if miejsca._odl(lat, lon, x["lat"], x["lon"]) * 1000 <= r]
        lata: dict[str, int] = {}
        for x in wiersze:
            lata[x["data"][:4]] = lata.get(x["data"][:4], 0) + 1
        return {"lat": lat, "lon": lon, "r": r, "nazwa": _nazwa_miejsca(miejsca.etykieta(lat, lon)),
                "razem": len(wiersze),
                "lata": [{"rok": k, "n": v, "lat_temu": int(teraz) - int(k)} for k, v in lata.items()],
                "pliki": [_nazwa(x) for x in wiersze]}

    def _wiersz(self, id_: int):
        w, arg = self._warunek(ukryte=not getattr(_FILTR, "okno", False), raw=True)
        db = self._db()
        try:
            return db.execute(f"SELECT rowid id, * FROM pliki WHERE rowid = ? {w}", [int(id_)] + arg).fetchone()
        finally:
            db.close()

    def plik(self, id_: int) -> dict | None:
        r = self._wiersz(id_)
        if not r:
            return None
        miejsce = None
        if r["lat"] is not None:
            try:
                e = miejsca.etykieta(r["lat"], r["lon"])
                miejsce = e if not e.startswith("@") else miejsca.fraza(e)
            except Exception:
                miejsce = None
        db = self._db()
        try:
            ulub = db.execute("SELECT 1 FROM g_ulubione WHERE sciezka=?", (r["sciezka"],)).fetchone() is not None
            albumy = [x[0] for x in db.execute("SELECT album FROM g_album_pliki WHERE sciezka=?", (r["sciezka"],))]
            nazwy_alb = [x[0] for x in db.execute("SELECT n.nazwa FROM g_album_pliki a JOIN g_albumy n ON n.id=a.album "
                                                   "WHERE a.sciezka=?", (r["sciezka"],))]
            try:
                d = db.execute("SELECT dokument FROM decyzje_dok WHERE sciezka=?", (r["sciezka"],)).fetchone()
            except sqlite3.OperationalError:
                d = None
            dokument = bool(d[0]) if d else "dokument" in r["wzgledna"].lower()
            oc = db.execute("SELECT ocena, tagi FROM g_oceny WHERE sciezka=?", (r["sciezka"],)).fetchone()
        finally:
            db.close()
        return {"id": r["id"], "nazwa": re.split(r"[\\/]", r["wzgledna"])[-1], "folder": os.path.dirname(r["wzgledna"]),
                "data": r["data"], "rodzaj": r["rodzaj"], "aparat": r["aparat"], "lat": r["lat"], "lon": r["lon"],
                "miejsce": miejsce, "rozmiar": r["rozmiar"], "ulubione": ulub, "albumy": albumy, "dokument": dokument,
                "nazwy_albumow": nazwy_alb, "ocena": oc[0] if oc else 0,
                "tagi": [t for t in (oc[1] if oc else "").split(";") if t]}

    def ocen(self, ids: list[int], ocena=None, dodaj=None, usun=None) -> dict:
        """★ ocena (0–5) i/lub 🏷 tagi (dodaj / usuń) — w bazie i, dla JPEG, w EXIF pliku (Eksplorator Windows)."""
        from . import lokalizacja
        w, arg = self._warunek()
        dodaj = [t.strip()[:40] for t in (dodaj or []) if t and t.strip() and ";" not in t][:20]
        usun = {t.strip().casefold() for t in (usun or []) if t}
        db = self._db()
        zapisane, bledy = 0, []
        try:
            for i in ids[:2000]:
                r = db.execute(f"SELECT sciezka, rodzaj FROM pliki WHERE rowid=? {w}", [int(i)] + arg).fetchone()
                if not r:
                    continue
                st = db.execute("SELECT ocena, tagi FROM g_oceny WHERE sciezka=?", (r[0],)).fetchone()
                o = int(st[0]) if st else 0
                tagi = [t for t in (st[1] if st else "").split(";") if t]
                if ocena is not None:
                    o = max(0, min(5, int(ocena)))
                tagi = [t for t in tagi if t.casefold() not in usun]
                tagi += [t for t in dodaj if t.casefold() not in {x.casefold() for x in tagi}]
                if r[1] == "zdjecie":
                    try:
                        if lokalizacja.zapisz_ocene_tagi(r[0], o, tagi):
                            zapisane += 1
                    except Exception as e:  # noqa: BLE001 — plik tylko do odczytu / uszkodzony: zostaje w bazie
                        bledy.append(f"{os.path.basename(r[0])}: {e}")
                db.execute("INSERT OR REPLACE INTO g_oceny VALUES (?,?,?)", (r[0], o, ";".join(tagi)))
            db.commit()
        finally:
            db.close()
        return {"ok": True, "w_pliku": zapisane, "bledy": bledy[:5]}

    def tagi_wszystkie(self) -> list[str]:
        db = self._db()
        try:
            licz: dict[str, int] = {}
            for (t,) in db.execute("SELECT tagi FROM g_oceny WHERE tagi != ''"):
                for x in t.split(";"):
                    licz[x] = licz.get(x, 0) + 1
            return [t for t, _ in sorted(licz.items(), key=lambda kv: -kv[1])][:60]
        finally:
            db.close()

    def sciezka(self, id_: int, rodzaj: str | None = None) -> str | None:
        r = self._wiersz(id_)
        if not r or (rodzaj and r["rodzaj"] != rodzaj):
            return None
        return r["sciezka"]

    def miniatura(self, id_: int, srednia: bool = False) -> bytes | None:
        # jedno zapytanie (z warunkiem zakresu/ukrytych) zamiast dwóch — siatka 200 miniatur to 200, nie 400 połączeń
        wiersz = self._wiersz(id_)
        if not wiersz:
            return None
        film = wiersz["sciezka"] if wiersz["rodzaj"] == "film" else None
        if film:  # klatka zapisana przez okno programu (przeglądarka wyciąga ją z filmu)
            db = self._db()
            try:
                r = db.execute("SELECT mtime, dane FROM g_min_filmow WHERE sciezka=?", (film,)).fetchone()
            finally:
                db.close()
            try:
                if r and abs(r["mtime"] - os.path.getmtime(film)) < 1:
                    return r["dane"]
            except OSError:
                return None
            # każdy format (także stare AVI/MPG/3GP/WMV) — klatka z ffmpeg, zapamiętana w bazie galerii
            from . import filmy
            jpeg = filmy.klatka(film, 480)
            if jpeg:
                self.zapisz_miniature_filmu(id_, jpeg)
            return jpeg
        klucz = (int(id_), srednia)
        with self._blokada:
            if klucz in self._min:
                self._min.move_to_end(klucz)
                return self._min[klucz]
        if wiersz["rodzaj"] != "zdjecie":
            return None
        sc = wiersz["sciezka"]
        plik_cache = None
        if self.pamiec_min and not srednia:  # na dysku tylko małe miniatury siatki (średnie są duże)
            # w nazwie data i rozmiar pliku z bazy (bez pytania NAS-a o każdy plik) — zmieniony plik po
            # odświeżeniu bazy = nowa miniatura
            plik_cache = self.pamiec_min / f"{id_ % 100:02d}" / f"{id_}-{int(wiersz['mtime'] or 0)}-{wiersz['rozmiar']}.jpg"
        dane = None
        if wiersz["rozszerzenie"] in analiza.RAW:   # podgląd z gotowego zdjęcia obok — bez czytania dziesiątek MB z dysku sieciowego
            db = self._db()
            try:
                jp = db.execute(f"SELECT jp.sciezka FROM pliki JOIN pliki jp ON {_obok('jp', _GOTOWE)} WHERE pliki.rowid=? LIMIT 1", (int(id_),)).fetchone()
            finally:
                db.close()
            sc = jp[0] if jp else sc
        if plik_cache and plik_cache.exists():
            dane = plik_cache.read_bytes()
        if dane is None:
            try:
                if srednia:
                    im, _ = analiza.miniatura(sc, min_bok=200)
                    im.thumbnail((600, 600))
                else:
                    im, _ = analiza.miniatura(sc, min_bok=150)
                    im.thumbnail((260, 260))
                buf = io.BytesIO()
                im.save(buf, "JPEG", quality=82)
                dane = buf.getvalue()
            except Exception:
                return None
            if plik_cache:
                try:
                    plik_cache.parent.mkdir(parents=True, exist_ok=True)
                    plik_cache.write_bytes(dane)
                    self._zapisanych = getattr(self, "_zapisanych", 0) + 1
                    if self._zapisanych % 500 == 0:
                        threading.Thread(target=self._przytnij_pamiec, daemon=True).start()
                except OSError:
                    pass
        with self._blokada:
            self._min[klucz] = dane
            while len(self._min) > 800:
                self._min.popitem(last=False)
        return dane

    # --- 🔀 serie: kilka ujęć tej samej sceny zrobionych w ciągu paru sekund (ten sam folder) ----------------
    PRZERWA_SERII = 6  # s — dłuższa przerwa między zdjęciami = nowa seria

    @staticmethod
    def _sekundy(d: str | None) -> float | None:
        from datetime import datetime
        try:
            return datetime.fromisoformat(d[:19]).timestamp() if d and len(d) >= 19 else None
        except ValueError:
            return None

    def _lancuchy(self, wiersze) -> list[list]:
        """Kolejne zdjęcia z tego samego folderu, każde najwyżej PRZERWA_SERII s po poprzednim → seria (≥ 2)."""
        grupy, biez, poprz = [], [], None
        for r in wiersze:
            t, fol = self._sekundy(r["data"]), os.path.dirname(r["sciezka"])
            if biez and poprz and t is not None and poprz[0] is not None and fol == poprz[1] and 0 <= t - poprz[0] <= self.PRZERWA_SERII:
                biez.append(r)
            else:
                if len(biez) >= 2:
                    grupy.append(biez)
                biez = [r]
            poprz = (t, fol)
        if len(biez) >= 2:
            grupy.append(biez)
        return grupy

    def serie(self, od: int = 0, ile: int = 120) -> dict:
        w, arg = self._warunek()
        db = self._db()
        try:
            wiersze = db.execute(f"SELECT rowid id, sciezka, data FROM pliki WHERE rodzaj='zdjecie' AND length(data) >= 19 {w} "
                                 "ORDER BY data, sciezka", arg).fetchall()
        finally:
            db.close()
        grupy = self._lancuchy(wiersze)
        if self._kier("nowe") == "DESC":
            grupy.reverse()
        return {"razem": len(grupy), "zdjec": sum(len(x) for x in grupy),
                "serie": [{"ids": [r["id"] for r in x], "n": len(x), "data": x[0]["data"],
                           "folder": os.path.basename(os.path.dirname(x[0]["sciezka"]))} for x in grupy[od:od + ile]]}

    def seria(self, id_: int) -> dict:
        """Seria, do której należy zdjęcie (albo samo zdjęcie) — do porównania obok siebie."""
        r = self._wiersz(id_)
        t = self._sekundy(r["data"]) if r else None
        if not r or t is None:
            return {"ids": [int(id_)] if r else []}
        from datetime import datetime, timedelta
        d0 = datetime.fromtimestamp(t)
        w, arg = self._warunek()
        db = self._db()
        try:
            wiersze = db.execute(f"SELECT rowid id, sciezka, data FROM pliki WHERE rodzaj='zdjecie' AND data BETWEEN ? AND ? {w} "
                                 "ORDER BY data, sciezka", [(d0 - timedelta(minutes=10)).isoformat(),
                                                            (d0 + timedelta(minutes=10)).isoformat()] + arg).fetchall()
        finally:
            db.close()
        for x in self._lancuchy(wiersze):
            if any(y["id"] == int(id_) for y in x):
                return {"ids": [y["id"] for y in x]}
        return {"ids": [int(id_)]}

    def ostrosc(self, ids: list[int]) -> dict:
        """Ostrość (krawędzie na zmniejszonym zdjęciu) — podpowiedź przy wyborze najlepszego ujęcia."""
        out = {}
        for i in ids[:12]:
            sc = self.sciezka(i, "zdjecie")
            if not sc:
                continue
            try:
                im, _ = analiza.miniatura(sc, min_bok=600)
                out[str(i)] = round(analiza.ostrosc(im), 1)
            except Exception:  # noqa: BLE001
                pass
        return {"ostrosc": out}

    # --- 🌳 drzewo folderów: gdzie leżą zdjęcia i filmy ----------------------------------------------------
    def foldery(self) -> dict:
        """Każdy folder ze zdjęciami/filmami i ich liczba (bez podfolderów) — drzewo składa przeglądarka."""
        from collections import Counter
        w, arg = self._warunek()
        db = self._db()
        try:
            ile = Counter(os.path.dirname(r[0]) for r in db.execute(
                f"SELECT sciezka FROM pliki WHERE rodzaj IN ('zdjecie','film') {w}", arg))
        finally:
            db.close()
        return {"foldery": sorted([f, n] for f, n in ile.items())}

    def folder(self, sciezka: str, podfoldery: bool = False, od: int = 0, ile: int = 200) -> dict:
        sep = "\\" if "\\" in sciezka else "/"
        pref = sciezka.rstrip("\\/") + sep
        w, arg = self._warunek()
        war, a = "substr(sciezka, 1, ?) = ?", [len(pref), pref]
        if not podfoldery:  # tylko ten folder: w reszcie ścieżki nie ma już separatora
            war += " AND instr(substr(sciezka, ?), ?) = 0"
            a += [len(pref) + 1, sep]
        sql = f"FROM pliki WHERE rodzaj IN ('zdjecie','film') AND {war} {w}"
        k = self._kier("nowe")
        db = self._db()
        try:
            razem = db.execute(f"SELECT COUNT(*) {sql}", a + arg).fetchone()[0]
            wiersze = [dict(x) for x in db.execute(f"SELECT {_KOLUMNY} {sql} ORDER BY data {k}, wzgledna {k} "
                                                   f"LIMIT ? OFFSET ?", a + arg + [int(ile), int(od)])]
        finally:
            db.close()
        return {"razem": razem, "pliki": [_nazwa(x) for x in wiersze],
                "nazwa": os.path.basename(sciezka.rstrip("\\/")) or sciezka}

    # --- 👤 osoby (twarze) ----------------------------------------------------------------------------------
    def osoba(self, osoba: int, od: int = 0, ile: int = 200) -> dict:
        from . import twarze
        w, arg = self._warunek()
        db = self._db()
        try:
            twarze.przygotuj(db)
            r = db.execute("SELECT nazwa FROM g_osoby WHERE id=?", (int(osoba),)).fetchone()
            if not r:
                return {"blad": "nie ma takiej osoby"}
            sql = f"FROM pliki WHERE rodzaj='zdjecie' AND sciezka IN ({twarze.sciezki_osoby_sql()}) {w}"
            razem = db.execute(f"SELECT COUNT(*) {sql}", [int(osoba)] + arg).fetchone()[0]
            k = self._kier("nowe")
            wiersze = [dict(x) for x in db.execute(f"SELECT {_KOLUMNY} {sql} ORDER BY data {k}, wzgledna {k} "
                                                   f"LIMIT ? OFFSET ?", [int(osoba)] + arg + [int(ile), int(od)])]
        finally:
            db.close()
        return {"razem": razem, "pliki": [_nazwa(x) for x in wiersze], "nazwa": r[0] or "Bez imienia"}

    # --- filmy: miniatura wyciągnięta przez okno programu, odtwarzacz systemowy ---------------------------
    def zapisz_miniature_filmu(self, id_: int, jpeg: bytes) -> dict:
        film = self.sciezka(id_, "film")
        if not film or not jpeg.startswith(b"\xff\xd8") or len(jpeg) > 400_000:
            return {"blad": "zła miniatura"}
        try:
            mt = os.path.getmtime(film)
        except OSError:
            return {"blad": "nie ma pliku"}
        db = self._db()
        try:
            db.execute("INSERT OR REPLACE INTO g_min_filmow VALUES (?,?,?)", (film, mt, jpeg))
            db.commit()
        finally:
            db.close()
        return {"ok": True}

    def otworz(self, id_: int) -> dict:
        sc = self.sciezka(id_, "film") or self.sciezka(id_, "zdjecie")  # tylko zdjęcia i filmy — nigdy programy
        if not sc or not os.path.isfile(sc):
            return {"blad": "nie ma pliku"}
        try:
            if os.name == "nt":
                os.startfile(sc)  # noqa: S606 — domyślny program Windows (np. Filmy i TV, VLC)
            else:
                import subprocess
                subprocess.Popen(["xdg-open", sc], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as e:
            return {"blad": str(e)}
        return {"ok": True}

    def wlasciwosci(self, id_: int) -> dict:
        """ℹ Właściwości: gdzie leży plik, rozmiar, wymiary, skąd data, aparat, miejsce, osoby."""
        r = self._wiersz(id_)
        if not r:
            return {"blad": "nie ma takiego pliku"}
        sc = r["sciezka"]
        d = {"sciezka": sc, "folder": os.path.dirname(sc), "nazwa": os.path.basename(sc), "rodzaj": r["rodzaj"],
             "rozmiar": r["rozmiar"], "zmieniony": r["mtime"], "data": r["data"], "zrodlo_daty": r["zrodlo_daty"],
             "aparat": r["aparat"], "lat": r["lat"], "lon": r["lon"], "istnieje": os.path.isfile(sc)}
        if r["lat"] is not None:
            try:
                e = miejsca.etykieta(r["lat"], r["lon"])
                d["miejsce"] = e if not e.startswith("@") else miejsca.fraza(e)
            except Exception:  # noqa: BLE001
                pass
        if d["istnieje"]:
            if r["rodzaj"] == "zdjecie":
                try:
                    from PIL import Image
                    with Image.open(sc) as im:  # tylko nagłówek — szybko
                        d["szer"], d["wys"], d["format"] = im.width, im.height, im.format
                        o = im.getexif().get(0x0112)
                        if o in (5, 6, 7, 8):
                            d["szer"], d["wys"] = d["wys"], d["szer"]
                except Exception:  # noqa: BLE001
                    pass
            elif r["rodzaj"] == "film":
                from . import filmy
                d.update(filmy.informacje(sc))
        if d["istnieje"] and r["rodzaj"] == "zdjecie":
            d.update(exif_szczegoly(sc))
        try:
            from . import twarze
            d["osoby"] = sorted({t["nazwa"] for t in twarze.twarze_pliku(self, id_)["twarze"] if t["nazwa"]})
        except Exception:  # noqa: BLE001
            d["osoby"] = []
        try:
            d.update(autorzy.opis(self, sc))
        except Exception:  # noqa: BLE001 — dodatek
            pass
        return d

    def pokaz_w_folderze(self, id_: int) -> dict:
        """📂 Eksplorator Windows z zaznaczonym plikiem (inne systemy: sam folder)."""
        sc = self.sciezka(id_, "film") or self.sciezka(id_, "zdjecie")
        if not sc or not os.path.exists(sc):
            return {"blad": "Pliku nie ma już w tym miejscu (odłączony dysk?)."}
        import subprocess
        try:
            if os.name == "nt":
                subprocess.Popen(["explorer", "/select,", os.path.normpath(sc)])  # noqa: S603,S607
            else:
                subprocess.Popen(["xdg-open", os.path.dirname(sc)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as e:
            return {"blad": str(e)}
        return {"ok": True}

    MAKS_PAMIEC_MIN = 1_500_000_000  # ~1,5 GB miniatur na dysku; potem usuwamy najdawniej używane

    def _przytnij_pamiec(self) -> None:
        try:
            pliki = [(p.stat().st_atime, p.stat().st_size, p) for p in Path(self.pamiec_min).rglob("*.jpg")]
        except OSError:
            return
        razem = sum(r for _, r, _ in pliki)
        if razem <= self.MAKS_PAMIEC_MIN:
            return
        for _, r, p in sorted(pliki):
            try:
                p.unlink()
            except OSError:
                continue
            razem -= r
            if razem <= self.MAKS_PAMIEC_MIN * 0.8:
                break

    def podglad(self, id_: int) -> bytes | None:
        sc = self.sciezka(id_, "zdjecie")
        if not sc:
            return None
        try:
            im = analiza._obraz_do_tekstu(sc, bok=1800)
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=86)
            return buf.getvalue()
        except Exception:
            return None


def serwer_24h(folder: str, port: int = 8080, pin: str | None = None, baza: str | None = None,
               co_ile_h: float = 6.0) -> None:  # pragma: no cover - uruchamiane na Raspberry Pi
    """Tryb serwera: skanuje folder biblioteki (na starcie i co kilka godzin) i udostępnia galerię."""
    folder = os.path.abspath(folder)
    dane = Path(baza) if baza else Path.home() / ".katalogator-galeria"
    dane.mkdir(parents=True, exist_ok=True)
    plik_bazy = dane / "galeria.db"
    g = Galeria(plik_bazy, lambda: [folder], pamiec_min=dane / "miniatury")
    srv = SerwerGalerii(g, port=port, pin=pin).start()
    print(f"Galeria: {', '.join(srv.adresy())}  PIN: {srv.pin}", flush=True)
    while True:
        try:
            db = skaner.otworz_baze(plik_bazy)
            try:
                w = skaner.skanuj(folder, db, watki=4, wypisz=lambda *_: None)
                print(f"Skan: {w['wszystkie']} plików ({w['nowe_lub_zmienione']} nowych/zmienionych)", flush=True)
            finally:
                db.close()
        except Exception as e:
            print(f"Skan nieudany: {e}", flush=True)
        time.sleep(co_ile_h * 3600)
