"""Ulubione, albumy i udostępnianie albumu linkiem."""

from __future__ import annotations

import secrets
import sqlite3
import time

from . import skaner
from .galeria_wspolne import _FILTR, _KOLUMNY, _UKR, _nazwa


class Albumy:
    """Część klasy Galeria (patrz galeria.py)."""

    # --- ulubione i albumy ----------------------------------------------------------------------------
    def _sciezki(self, db, ids, z_kluczem: bool = False) -> list:
        w, arg = self._warunek(raw=True)
        wynik = []
        for i in ids[:5000]:
            r = db.execute(f"SELECT sciezka, {self._klucz_sql()} klucz FROM pliki WHERE rowid=? {w}",
                           [int(i)] + arg).fetchone()
            if r:
                wynik.append((r[0], r[1]) if z_kluczem else r[0])
        return wynik

    def ulubione(self, id_: int, wlacz: bool | None = None) -> dict:
        db = self._db()
        try:
            s = self._sciezki(db, [id_], z_kluczem=True)
            if not s:
                return {"blad": "nie ma takiego pliku"}
            (sc, klucz), = s
            jest = db.execute("SELECT 1 FROM g_ulubione WHERE sciezka=?", (sc,)).fetchone() is not None
            nowe = (not jest) if wlacz is None else bool(wlacz)
            if nowe:
                db.execute("INSERT OR IGNORE INTO g_ulubione(sciezka, czas, klucz) VALUES (?,?,?)", (sc, time.time(), klucz))
            else:
                db.execute("DELETE FROM g_ulubione WHERE sciezka=?", (sc,))
            db.commit()
            return {"ulubione": nowe}
        finally:
            db.close()

    def albumy(self) -> dict:
        w, arg = self._warunek()
        wa, arga = self._warunek(ukryte=False)  # licznik zdjęć w samym albumie (także ukrytym)
        wl, ukryte = self.ukrywanie()
        okno = getattr(_FILTR, "okno", False)
        db = self._db()
        try:
            self._napraw_kolekcje(db)
            wynik = []
            for a in db.execute("SELECT id, nazwa, ukryty FROM g_albumy ORDER BY czas DESC").fetchall():
                if a["ukryty"] and wl and not okno:  # telefon / serwer 24/7: ukrytych albumów nie widać wcale
                    continue
                r = db.execute(f"""SELECT COUNT(*) n, MIN(rowid) okladka FROM pliki WHERE rodzaj IN ('zdjecie','film')
                                   AND sciezka IN (SELECT sciezka FROM g_album_pliki WHERE album=?) {wa}""",
                               [a["id"]] + arga).fetchone()
                t = db.execute("SELECT token, waznosc FROM g_udostepnione WHERE album=? AND coalesce(waznosc, 9e9) > ?", (a["id"], time.time())).fetchone()
                wynik.append({"id": a["id"], "nazwa": a["nazwa"], "n": r["n"], "okladka": r["okladka"],
                              "udostepniony": bool(t), "waznosc": t[1] if t else None, "ukryty": bool(a["ukryty"])})
            u = db.execute(f"""SELECT COUNT(*) n, MIN(rowid) okladka FROM pliki WHERE rodzaj IN ('zdjecie','film')
                               AND sciezka IN (SELECT sciezka FROM g_ulubione) {w}""", arg).fetchone()
            from . import dodatki
            szukania = dodatki.szukania(db)
        finally:
            db.close()
        return {"szukania": szukania, "albumy": wynik, "ulubione": {"n": u["n"], "okladka": u["okladka"]}, "ukrywanie": wl,
                "ukrytych": len(ukryte)}

    def album_nowy(self, nazwa: str, ids=()) -> dict:
        nazwa = " ".join(str(nazwa or "").split())[:80] or "Nowy album"
        db = self._db()
        try:
            a = db.execute("INSERT INTO g_albumy(nazwa, czas) VALUES (?,?)", (nazwa, time.time())).lastrowid
            db.commit()
        finally:
            db.close()
        return {"id": a, "nazwa": nazwa, **self.album_dodaj(a, ids)}

    def album_dodaj(self, album: int, ids) -> dict:
        db = self._db()
        try:
            if not db.execute("SELECT 1 FROM g_albumy WHERE id=?", (int(album),)).fetchone():
                return {"blad": "nie ma takiego albumu"}
            s = self._sciezki(db, list(ids or []), z_kluczem=True)
            db.executemany("INSERT OR IGNORE INTO g_album_pliki(album, sciezka, czas, klucz) VALUES (?,?,?,?)",
                           [(int(album), x, time.time(), k) for x, k in s])
            db.commit()
            return {"dodane": len(s)}
        finally:
            db.close()

    def album_dodaj_sciezke(self, album: int, baza, sciezka: str) -> bool:
        """📤 Zdjęcie z telefonu do albumu Przeglądarki, zanim zobaczy je skan (dane pliku z bazy projektu `baza`)."""
        z = skaner.otworz_baze(baza)
        try:
            r = z.execute(f"SELECT {self._klucz_sql()} FROM pliki WHERE sciezka=?", (sciezka,)).fetchone()
        finally:
            z.close()
        db = self._db()
        try:
            if not r or not db.execute("SELECT 1 FROM g_albumy WHERE id=?", (int(album),)).fetchone():
                return False
            db.execute("INSERT OR IGNORE INTO g_album_pliki(album, sciezka, czas, klucz) VALUES (?,?,?,?)", (int(album), sciezka, time.time(), r[0]))
            db.commit()
            return True
        finally:
            db.close()

    def album_usun_pliki(self, album: int, ids) -> dict:
        db = self._db()
        try:
            s = self._sciezki(db, list(ids or []))
            db.executemany("DELETE FROM g_album_pliki WHERE album=? AND sciezka=?", [(int(album), x) for x in s])
            db.commit()
            return {"usuniete": len(s)}
        finally:
            db.close()

    # --- 🔗 udostępnianie albumu linkiem (bez PIN-u, tylko ten album, tylko do oglądania) ----------------------
    def udostepnij(self, album: int, wlacz: bool = True, dni: int | None = None) -> dict:
        """Link do albumu bez PIN-u. `dni`: ile ma działać (0 = bez końca, None = bez zmiany); po terminie powstaje nowy link."""
        db = self._db()
        try:
            if not db.execute("SELECT 1 FROM g_albumy WHERE id=?", (int(album),)).fetchone():
                return {"blad": "nie ma takiego albumu"}
            if not wlacz:
                db.execute("DELETE FROM g_udostepnione WHERE album=?", (int(album),))
                db.commit()
                return {"token": None}
            db.execute("DELETE FROM g_udostepnione WHERE waznosc IS NOT NULL AND waznosc <= ?", (time.time(),))
            r = db.execute("SELECT token, waznosc FROM g_udostepnione WHERE album=?", (int(album),)).fetchone()
            do = r[1] if r and dni is None else time.time() + min(int(dni), 3650) * 86400 if dni else None
            t = r[0] if r else secrets.token_urlsafe(16)
            db.execute("INSERT OR REPLACE INTO g_udostepnione(token, album, czas, waznosc) VALUES (?,?,?,?)", (t, int(album), time.time(), do))
            db.commit()
            return {"token": t, "waznosc": do}
        finally:
            db.close()

    def album_tokenu(self, token: str) -> int | None:
        if not token or len(token) > 64:
            return None
        db = self._db()
        try:
            r = db.execute("SELECT album FROM g_udostepnione WHERE token=? AND coalesce(waznosc, 9e9) > ?", (token, time.time())).fetchone()
            return r[0] if r else None
        finally:
            db.close()

    def w_albumie(self, album: int, id_: int) -> bool:
        db = self._db()
        try:
            return db.execute("""SELECT 1 FROM pliki p JOIN g_album_pliki a ON a.sciezka = p.sciezka
                                 WHERE p.rowid=? AND a.album=?""", (int(id_), int(album))).fetchone() is not None
        finally:
            db.close()

    def album_usun(self, album: int) -> dict:  # tylko album — zdjęcia zostają na dysku
        db = self._db()
        try:
            db.execute("DELETE FROM g_udostepnione WHERE album=?", (int(album),))
            db.execute("DELETE FROM g_album_pliki WHERE album=?", (int(album),))
            db.execute("DELETE FROM g_albumy WHERE id=?", (int(album),))
            db.commit()
            _UKR.pop(str(self.baza), None)
            return {"ok": True}
        finally:
            db.close()

    def album_nazwa(self, album: int, nazwa: str) -> dict:
        nazwa = " ".join(str(nazwa or "").split())[:80]
        if not nazwa:
            return {"blad": "Podaj nazwę."}
        db = self._db()
        try:
            db.execute("UPDATE g_albumy SET nazwa=? WHERE id=?", (nazwa, int(album)))
            db.commit()
            return {"ok": True, "nazwa": nazwa}
        finally:
            db.close()

    def kolekcja(self, typ: str, album: int = 0, od: int = 0, ile: int = 200, kat: str = "") -> dict:
        if typ in ("najwieksze", "papiery"):
            from . import dodatki
            return dodatki.lista(self, typ, kat, od, ile)
        w, arg = self._warunek()
        if typ == "ulubione":
            pod, a, nazwa = "SELECT sciezka FROM g_ulubione", [], "⭐ Ulubione"
        else:
            pod, a = "SELECT sciezka FROM g_album_pliki WHERE album=?", [int(album)]
        db = self._db()
        try:
            if typ != "ulubione":
                r = db.execute("SELECT nazwa, ukryty FROM g_albumy WHERE id=?", (int(album),)).fetchone()
                if not r or (r["ukryty"] and self.ukrywanie()[0] and not getattr(_FILTR, "okno", False)):
                    return {"blad": "nie ma takiego albumu"}
                nazwa = r[0]
                if r["ukryty"]:  # sam ukryty album pokazuje swoje zdjęcia
                    w, arg = self._warunek(ukryte=False)
            self._napraw_kolekcje(db)
            sql = f"FROM pliki WHERE rodzaj IN ('zdjecie','film') AND sciezka IN ({pod}) {w}"
            razem = db.execute(f"SELECT COUNT(*) {sql}", a + arg).fetchone()[0]
            k = self._kier()
            wiersze = [dict(r) for r in db.execute(f"SELECT {_KOLUMNY} {sql} ORDER BY data {k}, wzgledna {k} "
                                                   f"LIMIT ? OFFSET ?", a + arg + [int(ile), int(od)])]
        finally:
            db.close()
        return {"razem": razem, "pliki": [_nazwa(r) for r in wiersze], "nazwa": nazwa}

    def po_skanie(self, kat: str, od: int = 0, ile: int = 200) -> dict:
        """Pliki z ostatniego dograwania wymagające uwagi: nowe / duplikaty / bez_gps / bez_daty / nieczytelne."""
        if kat not in ("nowe", "duplikaty", "bez_gps", "bez_daty", "nieczytelne"):
            return {"blad": "nieznana lista"}
        w, arg = self._warunek(raw=True)   # liczby z dogrywania obejmują każdy plik
        if self.filtr:   # liczby w komunikacie obejmują wszystkie dograne pliki — także drobne obrazki, które widok pomija
            w = w.replace(self.filtr, "", 1)
        db = self._db()
        try:
            try:
                sql = (f"FROM pliki WHERE rodzaj IN ('zdjecie','film') AND sciezka IN "
                       f"(SELECT sciezka FROM g_nowe WHERE kat = ?) {w}")
                razem = db.execute(f"SELECT COUNT(*) {sql}", [kat] + arg).fetchone()[0]
            except sqlite3.OperationalError:   # tabeli jeszcze nie ma — nic nie dograno
                return {"razem": 0, "pliki": [], "nazwa": ""}
            k = self._kier("nowe")
            wiersze = [dict(r) for r in db.execute(f"SELECT {_KOLUMNY} {sql} ORDER BY data {k} LIMIT ? OFFSET ?",
                                                   [kat] + arg + [int(ile), int(od)])]
        finally:
            db.close()
        nazwy = {"nowe": "🆕 Dograne", "duplikaty": "⚠ Prawdopodobne duplikaty", "bez_gps": "📍 Bez lokalizacji",
                 "bez_daty": "📅 Bez daty zrobienia", "nieczytelne": "❌ Nie da się odczytać"}
        return {"razem": razem, "pliki": [_nazwa(r) for r in wiersze], "nazwa": nazwy[kat]}
