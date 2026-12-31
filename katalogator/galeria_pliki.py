"""Zmiany w plikach z Przeglądarki: kosz, edycja, ZIP, RAW, eksport i zmiana nazw."""

from __future__ import annotations

import datetime
import io
import os
import re
from pathlib import Path

from . import analiza, duplikaty, miejsca
from .galeria_wspolne import _GOTOWE, _KOLUMNY, _RAW, _nazwa, _obok
from .logi import LOG


def _schowek(pliki: list[str]) -> bool:
    """Lista plików do schowka Windows (jak Ctrl+C w Eksploratorze). Ścieżki idą przez stdin, nie w treści polecenia."""
    import subprocess
    skrypt = ("[Console]::InputEncoding=[Text.Encoding]::UTF8;$l=New-Object System.Collections.Specialized.StringCollection;"
              "foreach($p in ([Console]::In.ReadToEnd() -split [char]10)){if($p.Trim()){[void]$l.Add($p.Trim())}};"
              "Add-Type -AssemblyName System.Windows.Forms;[Windows.Forms.Clipboard]::SetFileDropList($l)")
    try:
        return subprocess.run(["powershell", "-NoProfile", "-STA", "-Command", skrypt], input="\n".join(pliki).encode("utf-8"),
                              capture_output=True, timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).returncode == 0
    except (OSError, subprocess.SubprocessError):
        LOG.exception("Schowek")
        return False


_ZIPY: dict[str, tuple[float, list[int]]] = {}  # klucz -> (czas, id) — lista z POST, pobranie zwykłym linkiem (GET)


def biblioteka_pliku(sciezka: str) -> str | None:
    """Korzeń uporządkowanej biblioteki, w której leży plik (folder z „Zdjęcia/Zdjęcia z RRRR” albo
    „Dokumenty/Dokumenty z RRRR”) — albo None, gdy plik leży gdzie indziej."""
    czesci = re.split(r"[\\/]", os.path.abspath(sciezka))
    for i in range(len(czesci) - 2, 0, -1):
        a, b = czesci[i], czesci[i + 1] if i + 1 < len(czesci) else ""
        if (a in ("Zdjęcia", "Filmy") and re.fullmatch(rf"{a} z \d{{4}}", b)) or \
           (a == "Dokumenty" and (re.fullmatch(r"Dokumenty z \d{4}(?: \(.*\))?", b) or b == "Bez daty")):
            return os.sep.join(czesci[:i]) or os.sep
    return None


def folder_w_bibliotece(r: dict, dokument: bool) -> str | None:
    """Gdzie w uporządkowanej bibliotece powinien leżeć plik po zmianie typu (zdjęcie ⇄ dokument)."""
    from datetime import datetime

    from . import planista
    korzen = biblioteka_pliku(r["sciezka"])
    if not korzen:
        return None
    wzgl = os.path.relpath(r["sciezka"], korzen).replace("\\", "/")
    try:
        d = datetime.fromisoformat(r["data"][:19]) if r.get("data") else None
    except ValueError:
        d = None
    if dokument:
        if wzgl.startswith("Dokumenty/"):
            return None  # już w dokumentach
        return os.path.join(korzen, *planista.folder_dokumentow(r.get("data")).split("/"))
    if not wzgl.startswith("Dokumenty/"):
        return None  # już wśród zdjęć
    rok_dir = os.path.join(korzen, "Zdjęcia", f"Zdjęcia z {d.year}") if d else os.path.join(korzen, "Zdjęcia", "Bez daty")
    if not d:
        return rok_dir
    mies = planista.MIESIACE[d.month - 1]
    fraza = ""
    if r.get("lat") is not None:
        try:
            fraza = miejsca.fraza(miejsca.etykieta(r["lat"], r["lon"]))
        except Exception:  # noqa: BLE001
            fraza = ""
    try:  # istniejący folder tego miesiąca (np. „Kwiecień w domu”) — tam, gdzie reszta zdjęć z tego czasu
        juz = sorted(n for n in os.listdir(rok_dir) if (n == mies or n.startswith(mies + " ")) and os.path.isdir(os.path.join(rok_dir, n)))
    except OSError:
        juz = []
    wybor = next((n for n in juz if fraza and n == f"{mies} {fraza}"), None) or (juz[0] if len(juz) == 1 else None)
    return os.path.join(rok_dir, wybor or planista.czysta_nazwa(f"{mies} {fraza}".strip()))


def _znak_wodny(im, tekst: str):
    """Podpis w prawym dolnym rogu (półprzezroczysty, z cieniem) — np. „© Kowalscy 2024”."""
    from PIL import Image, ImageDraw, ImageFont
    rozm = max(14, im.width // 38)
    czcionka = None
    for n in ("arial.ttf", "segoeui.ttf", "DejaVuSans.ttf"):
        try:
            czcionka = ImageFont.truetype(n, rozm)
            break
        except OSError:
            continue
    if czcionka is None:
        try:
            czcionka = ImageFont.load_default(size=rozm)
        except TypeError:  # starszy Pillow
            czcionka = ImageFont.load_default()
    warstwa = Image.new("RGBA", im.size, (0, 0, 0, 0))
    r = ImageDraw.Draw(warstwa)
    l, t, p, d = r.textbbox((0, 0), tekst, font=czcionka)
    m = rozm
    x, y = im.width - (p - l) - m, im.height - (d - t) - m
    r.text((x + 2, y + 2), tekst, font=czcionka, fill=(0, 0, 0, 120))
    r.text((x, y), tekst, font=czcionka, fill=(255, 255, 255, 190))
    return Image.alpha_composite(im.convert("RGBA"), warstwa).convert("RGB")


class Pliki:
    """Część klasy Galeria (patrz galeria.py)."""

    # --- 🗑 usuwanie: do kosza programu (Odłożone/Usunięte), z cofaniem ------------------------------------------
    def usun(self, ids: list[int], typ: str = "usuniete") -> dict:
        """Zdjęcie z pary RAW + JPG usuwa się razem ze swoim surowym plikiem (widać je jako jedno); „Cofnij” przywraca oba."""
        from . import usuwanie
        w, arg = self._warunek(raw=True)
        db = self._db()
        try:
            dozwolone = [int(i) for i in ids[:5000]
                         if db.execute(f"SELECT 1 FROM pliki WHERE rowid=? {w}", [int(i)] + arg).fetchone()]
            if not dozwolone:
                return {"blad": "Nie ma takiego pliku — odśwież widok."}
            sciezki = [r[0] for r in db.execute(
                f"SELECT sciezka FROM pliki WHERE rowid IN ({','.join('?' * len(dozwolone))})", dozwolone)]
            pary = [r[0] for r in db.execute(
                f"SELECT (SELECT r.rowid FROM pliki r WHERE {_obok('r', analiza.RAW)} LIMIT 1) FROM pliki WHERE rowid IN "
                f"({','.join('?' * len(dozwolone))}) AND pliki.rozszerzenie IN ('.jpg','.jpeg','.heic','.heif')", dozwolone)
                    if r[0] and r[0] not in dozwolone] if typ == "usuniete" else []
            sciezki += [r[0] for i in pary for r in db.execute("SELECT sciezka FROM pliki WHERE rowid=?", (i,))]
            w = usuwanie.usun(db, dozwolone + pary, typ)
            zniklo = sum(1 for i in pary if not db.execute("SELECT 1 FROM pliki WHERE rowid=?", (i,)).fetchone())
            w["usuniete"] -= zniklo   # liczymy zdjęcia, nie pliki pary
            # odłożone pliki — do usunięcia także z pozostałych baz (projekty / Przeglądarka)
            w["usuniete_sciezki"] = [x for x in sciezki if not os.path.exists(x)]
            return w
        finally:
            db.close()

    def lokalizacja(self, ids: list[int], lat, lon) -> dict:
        """📍 Dodaj / zmień (np. przesunięta pinezka) / usuń (lat=None) lokalizację — w pliku i w bazie."""
        from . import lokalizacja
        w, arg = self._warunek()
        db = self._db()
        try:
            dozwolone = [int(i) for i in ids[:2000]
                         if db.execute(f"SELECT 1 FROM pliki WHERE rowid=? {w}", [int(i)] + arg).fetchone()]
            if not dozwolone:
                return {"blad": "Nie ma takiego pliku — odśwież widok."}
            try:
                return lokalizacja.ustaw(db, dozwolone, None if lat is None else float(lat),
                                         None if lat is None else float(lon))
            except (TypeError, ValueError):
                return {"blad": "Nieprawidłowe współrzędne."}
        finally:
            db.close()

    def data(self, ids: list[int], tekst: str) -> dict:
        """📅 Zmiana daty zrobienia — w pliku (EXIF albo .xmp obok) i w bazie."""
        from . import lokalizacja
        w, arg = self._warunek()
        db = self._db()
        try:
            dozwolone = [int(i) for i in ids[:2000]
                         if db.execute(f"SELECT 1 FROM pliki WHERE rowid=? {w}", [int(i)] + arg).fetchone()]
            if not dozwolone:
                return {"blad": "Nie ma takiego pliku — odśwież widok."}
            return lokalizacja.ustaw_date(db, dozwolone, tekst)
        finally:
            db.close()

    def dokument(self, ids: list[int], tak: bool, przenies: bool = True) -> dict:
        """📄 To zdjęcie to dokument (albo jednak zwykłe zdjęcie) — filtr „Dokumenty” i projekt widzą decyzję.
        W uporządkowanej bibliotece plik od razu trafia do właściwego folderu (Dokumenty/Dokumenty z RRRR ⇄
        Zdjęcia/Zdjęcia z RRRR/<Miesiąc…>) — `ruchy` pozwalają to cofnąć."""
        w, arg = self._warunek(ukryte=False)
        db = self._db()
        sciezki = []
        try:
            db.execute("CREATE TABLE IF NOT EXISTS decyzje_dok (sciezka TEXT PRIMARY KEY, dokument INTEGER NOT NULL)")
            for i in ids[:5000]:
                r = db.execute(f"SELECT rowid id, sciezka, rodzaj, data, lat, lon FROM pliki WHERE rowid=? {w}",
                               [int(i)] + arg).fetchone()
                if r:
                    db.execute("INSERT OR REPLACE INTO decyzje_dok VALUES (?, ?)", (r["sciezka"], 1 if tak else 0))
                    sciezki.append(dict(r))
            db.commit()
            self._ma_dok = True
        finally:
            db.close()
        ruchy, bledy, foldery = [], [], set()
        if przenies:
            for r in sciezki:
                if r["rodzaj"] != "zdjecie":
                    continue
                cel = folder_w_bibliotece(r, tak)
                if not cel:
                    continue
                w2 = self.przenies_plik(r["id"], cel)
                if w2.get("blad"):
                    bledy.append(w2["blad"])
                elif w2.get("sciezka") != r["sciezka"]:
                    ruchy.append({"id": r["id"], "z": r["sciezka"], "do": w2["sciezka"]})
                    foldery.add(os.path.relpath(cel, biblioteka_pliku(r["sciezka"]) or cel))
        return {"zmienione": len(sciezki), "dokument": bool(tak), "ruchy": ruchy, "bledy": bledy, "foldery": sorted(foldery)}

    def przenies_plik(self, id_: int, folder: str = "", sciezka: str = "") -> dict:
        """Przenosi plik (do folderu albo dokładnie pod `sciezka` — „Cofnij”) i poprawia bazę: ulubione, albumy, osoby…"""
        import shutil
        from . import edycja
        r = self._wiersz(id_)
        if not r or not os.path.isfile(r["sciezka"]):
            return {"blad": "Nie ma pliku (odłączony dysk?)."}
        sc = r["sciezka"]
        if sciezka:
            docel = sciezka
            if os.path.exists(docel):
                return {"blad": f"W tym miejscu jest już plik: {os.path.basename(docel)}"}
        else:
            if os.path.normcase(os.path.dirname(sc)) == os.path.normcase(os.path.abspath(folder)):
                return {"ok": True, "sciezka": sc}
            rdzen, rozsz = os.path.splitext(os.path.basename(sc))
            docel = edycja.wolna_nazwa(folder, rdzen, rozsz)
        try:
            os.makedirs(os.path.dirname(docel), exist_ok=True)
            shutil.move(sc, docel)
            if os.path.isfile(sc + ".xmp"):
                shutil.move(sc + ".xmp", docel + ".xmp")
        except OSError as e:
            return {"blad": f"{os.path.basename(sc)}: {e.strerror or e}"}
        self._w_bazie(r, docel)
        stary = os.path.dirname(sc)  # pusty folder po przeniesieniu (np. stary miesiąc) — sprzątamy
        try:
            if not os.listdir(stary):
                os.rmdir(stary)
        except OSError:
            pass
        return {"ok": True, "sciezka": docel}

    def _w_bazie(self, r, docel: str) -> None:
        """Nowa ścieżka pliku w bazie — w `pliki` i we wszystkich tabelach z kolumną `sciezka`."""
        sc = r["sciezka"]
        db = self._db()
        try:
            try:
                wz = os.path.relpath(docel, r["korzen"])
            except ValueError:  # inny dysk niż korzeń skanu
                wz = docel
            db.execute("UPDATE pliki SET sciezka=?, wzgledna=? WHERE rowid=?", (docel, wz, r["id"]))
            for (t,) in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name != 'pliki'").fetchall():
                if "sciezka" in {c[1] for c in db.execute(f'PRAGMA table_info("{t}")')}:  # ulubione, albumy, twarze…
                    db.execute(f'UPDATE OR IGNORE "{t}" SET sciezka=? WHERE sciezka=?', (docel, sc))
            db.commit()
        finally:
            db.close()
        self._zapomnij_miniatury(r["id"])

    # --- ✏ edycja zdjęcia: kopia obok albo w miejsce oryginału (oryginał do kosza programu) ---------------------
    def _zapomnij_miniatury(self, *ids) -> None:
        with self._blokada:
            for i in ids:
                for sr in (False, True):
                    self._min.pop((int(i), sr), None)

    def edytuj(self, id_: int, op: dict, zastap: bool = False) -> dict:
        from . import edycja
        r = self._wiersz(id_)
        if not r or r["rodzaj"] != "zdjecie":
            return {"blad": "Nie ma takiego zdjęcia — odśwież widok."}
        db = self._db()
        try:
            w = edycja.zapisz(db, r, op, zastap)
            if w.get("id"):
                self._zapomnij_miniatury(id_, w["id"])
                n = db.execute(f"SELECT {_KOLUMNY} FROM pliki WHERE rowid=?", (w["id"],)).fetchone()
                w["plik"] = _nazwa(dict(n)) if n else None
            return w
        finally:
            db.close()

    def edytuj_cofnij(self, id_: int, partia: int | None, sciezka: str = "") -> dict:
        from . import edycja
        if not self._wiersz(id_):
            return {"blad": "Nie ma takiego pliku — odśwież widok."}
        db = self._db()
        try:
            self._zapomnij_miniatury(id_)
            return edycja.cofnij(db, id_, partia, sciezka)
        finally:
            db.close()

    # --- ⬇ ZIP: zaznaczone albo cały album (oryginały) -------------------------------------------------
    def pliki_zip(self, ids=None, album: int | None = None) -> list[str]:
        w, arg = self._warunek(raw=bool(ids))
        db = self._db()
        try:
            if album:
                self._napraw_kolekcje(db)
                return [r[0] for r in db.execute(
                    f"""SELECT sciezka FROM pliki WHERE rodzaj IN ('zdjecie','film') AND sciezka IN
                        (SELECT sciezka FROM g_album_pliki WHERE album=?) {w} ORDER BY data, wzgledna""",
                    [int(album)] + arg)]
            wynik = []
            for i in list(ids or [])[:5000]:
                r = db.execute(f"SELECT sciezka FROM pliki WHERE rowid=? AND rodzaj IN ('zdjecie','film') {w}",
                               [int(i)] + arg).fetchone()
                if r:
                    wynik.append(r[0])
            return wynik
        finally:
            db.close()

    def nazwa_albumu(self, album: int) -> str:
        db = self._db()
        try:
            r = db.execute("SELECT nazwa FROM g_albumy WHERE id=?", (int(album),)).fetchone()
            return r[0] if r else "Album"
        finally:
            db.close()

    # --- 📷 RAW: surowe pliki, które mają gotowe zdjęcie JPG / HEIC --------------------------------------------
    def _raw_wiersze(self, db) -> list[dict]:
        w, arg = self._warunek(raw=True)
        return [dict(r) for r in db.execute(
            f"""SELECT rowid id, sciezka, rozmiar, data, zrodlo_daty, (SELECT jp.rowid FROM pliki jp WHERE {_obok('jp', _GOTOWE)} LIMIT 1) para
                FROM pliki WHERE rodzaj='zdjecie' AND pliki.rozszerzenie IN {_RAW} {w}""", arg)]

    def raw(self, od: int = 0, ile: int = 200) -> dict:
        """Lista surowych plików z parą + ile miejsca zajmują; osobno te bez pary (ich program nie proponuje usunąć)."""
        k = self._kier("nowe")
        db = self._db()
        try:
            wszystkie = self._raw_wiersze(db)
            pary = sorted((r for r in wszystkie if r["para"]), key=lambda r: (r["data"] or "", r["sciezka"]), reverse=k == "DESC")
            strona = [r["id"] for r in pary[od:od + ile]]
            w = {r["id"]: _nazwa(dict(r)) for r in db.execute(
                f"SELECT {_KOLUMNY} FROM pliki WHERE rowid IN ({','.join('?' * len(strona))})", strona)} if strona else {}
            kosz = self._raw_kosz(db)
        finally:
            db.close()
        bez = [r for r in wszystkie if not r["para"]]
        return {"razem": len(pary), "bajty": sum(r["rozmiar"] for r in pary), "pliki": [w[i] for i in strona if i in w],
                "bez_pary": len(bez), "bez_pary_bajty": sum(r["rozmiar"] for r in bez), "kosz": kosz, "nazwa": "📷 RAW z parą JPG"}

    @staticmethod
    def _raw_kosz(db) -> dict:
        duplikaty.przygotuj(db)
        r = db.execute("SELECT COUNT(*), coalesce(SUM(json_extract(wiersz, '$.rozmiar')), 0) FROM operacje WHERE typ='raw' AND cofnieta=0").fetchone()
        return {"n": r[0], "bajty": r[1]}

    @staticmethod
    def _para_sprawdzona(db, r: dict) -> str | None:
        """Powód, dla którego surowego pliku nie wolno odłożyć: gotowe zdjęcie musi być na dysku, dać się odczytać i być z tej samej chwili."""
        jp = db.execute("SELECT sciezka, data, zrodlo_daty FROM pliki WHERE rowid=?", (r["para"],)).fetchone() if r["para"] else None
        nazwa = os.path.basename(r["sciezka"])
        if not jp:
            return f"{nazwa}: nie ma gotowego zdjęcia"
        if r["zrodlo_daty"] == jp["zrodlo_daty"] == "exif" and r["data"] and jp["data"]:
            try:
                if abs((datetime.datetime.fromisoformat(r["data"]) - datetime.datetime.fromisoformat(jp["data"])).total_seconds()) > 120:
                    return f"{nazwa}: gotowe zdjęcie ma inną godzinę zrobienia"
            except (ValueError, TypeError):
                pass
        try:
            analiza._obraz_do_tekstu(jp["sciezka"], 200)
        except Exception:  # noqa: BLE001 — każdy błąd odczytu znaczy: nie ruszamy surowego pliku
            return f"{nazwa}: gotowego zdjęcia nie da się odczytać"
        return None

    def raw_usun(self, ids=None) -> dict:
        """Surowe pliki z parą → kosz programu (Odłożone/RAW). Bez `ids` — wszystkie z listy."""
        db = self._db()
        try:
            wybrane = {int(i) for i in ids} if ids else None
            wiersze = [r for r in self._raw_wiersze(db) if r["para"] and (wybrane is None or r["id"] in wybrane)]
            dobre, pominiete = [], []
            for r in wiersze:
                powod = self._para_sprawdzona(db, r)
                if powod:
                    pominiete.append(powod)
                else:
                    dobre.append(r["id"])
        finally:
            db.close()
        if not dobre:
            return {"blad": pominiete[0] if pominiete else "Nie ma surowych plików z parą JPG."}
        w = {"usuniete": 0, "bajty": 0, "usuniete_sciezki": [], "pominiete": pominiete}
        for i in range(0, len(dobre), 5000):
            c = self.usun(dobre[i:i + 5000], "raw")
            if "blad" in c:
                return c
            for k in ("usuniete", "bajty", "usuniete_sciezki", "pominiete"):
                w[k] += c[k]
        return w

    def raw_kosz(self, na_stale: bool) -> dict:
        """Surowe pliki z kosza: przywróć albo usuń na stałe (tylko one — reszta kosza zostaje)."""
        from . import sprzatanie, usuwanie
        db = self._db()
        try:
            duplikaty.przygotuj(db)
            w = {"n": 0, "bajty": 0, "bledy": []}
            for (p,) in db.execute("SELECT DISTINCT partia FROM operacje WHERE typ='raw' AND cofnieta=0 ORDER BY partia DESC").fetchall():
                c = sprzatanie.usun_partie(db, p) if na_stale else usuwanie.cofnij(db, p)
                w["n"] += c["usuniete" if na_stale else "przywrocone"]
                w["bajty"] += c.get("bajty", 0)
                w["bledy"] += c["bledy"]
            return w
        finally:
            db.close()

    def cofnij_usuniecie(self, partia: int) -> dict:
        from . import usuwanie
        db = self._db()
        try:
            return usuwanie.cofnij(db, partia)
        finally:
            db.close()

    # --- 📦 eksport (zmniejszone kopie do wysłania) i ✎ zmiana nazw hurtem ---------------------------------
    def do_wyslania(self, id_: int) -> bytes | None:
        """Mniejsza kopia do komunikatora / e-maila: 2048 px, JPEG, bez danych o miejscu i aparacie."""
        sc = self.sciezka(id_, "zdjecie")
        if not sc:
            return None
        try:
            buf = io.BytesIO()
            analiza._obraz_do_tekstu(sc, bok=2048).save(buf, "JPEG", quality=88)
            return buf.getvalue()
        except Exception:  # noqa: BLE001 — uszkodzony albo odłączony plik
            return None

    def do_schowka(self, ids: list[int], oryginaly: bool) -> dict:
        """📋 Pliki do schowka Windows — wkleja się je Ctrl+V w komunikatorze albo wiadomości e-mail."""
        import shutil
        import tempfile

        from . import edycja
        if os.name != "nt":
            return {"blad": "Kopiowanie plików do schowka działa w Windows. Użyj ZIP-a."}
        folder = Path(tempfile.gettempdir()) / "Katalogator-do-wyslania"
        shutil.rmtree(folder, ignore_errors=True)   # poprzednie kopie nie zalegają na dysku
        folder.mkdir(parents=True, exist_ok=True)
        pliki, bledy = [], []
        for i in ids[:100]:
            r = self._wiersz(i)
            if not r or not os.path.isfile(r["sciezka"]):
                bledy.append("nie ma pliku (odłączony dysk?)")
            elif oryginaly or r["rodzaj"] != "zdjecie":
                pliki.append(r["sciezka"])
            else:
                rdzen = os.path.splitext(os.path.basename(r["sciezka"]))[0]
                dane = self.do_wyslania(i)
                if dane is None:
                    bledy.append(f"{rdzen}: nie da się odczytać")
                    continue
                cel = Path(edycja.wolna_nazwa(str(folder), rdzen, ".jpg"))
                cel.write_bytes(dane)
                pliki.append(str(cel))
        if not pliki:
            return {"blad": bledy[0] if bledy else "Nie wybrano zdjęć."}
        return {"n": len(pliki), "bledy": bledy} if _schowek(pliki) else {"blad": "Windows nie przyjął plików do schowka."}

    def eksportuj(self, id_: int, cel: str, bok: int = 2048, jakosc: int = 88, bez_gps: bool = True,
                  znak: str = "") -> dict:
        import shutil

        from PIL import Image, ImageOps

        from . import edycja
        r = self._wiersz(id_)
        if not r or r["rodzaj"] not in ("zdjecie", "film") or not os.path.isfile(r["sciezka"]):
            return {"blad": "Nie ma pliku (odłączony dysk?)."}
        if not cel or not os.path.isdir(cel):
            return {"blad": "Folder docelowy nie istnieje."}
        sc = r["sciezka"]
        rdzen, rozsz = os.path.splitext(os.path.basename(sc))
        try:
            if r["rodzaj"] == "film":  # filmy — kopia bez zmian
                docel = edycja.wolna_nazwa(cel, rdzen, rozsz.lower())
                shutil.copy2(sc, docel)
                return {"ok": True, "plik": docel}
            with Image.open(sc) as org:
                ex = org.getexif()
                im = ImageOps.exif_transpose(org).convert("RGB")
            if bok and max(im.size) > bok:
                im.thumbnail((int(bok), int(bok)), Image.LANCZOS)
            if znak.strip():
                im = _znak_wodny(im, znak.strip()[:80])
            ex[0x0112] = 1
            for t in (0x0201, 0x0202):
                ex.pop(t, None)
            if bez_gps:
                ex.pop(0x8825, None)  # 📍 współrzędne zostają u Ciebie
            if r["data"] and len(r["data"]) >= 19:  # data także w kopii z HEIC/PNG (gdy była tylko w .xmp)
                sz = ex.get_ifd(0x8769)
                if 0x9003 not in sz:
                    sz[0x9003] = r["data"][:19].replace("-", ":", 2).replace("T", " ")
            docel = edycja.wolna_nazwa(cel, rdzen, ".jpg")
            im.save(docel, "JPEG", quality=max(40, min(100, int(jakosc))), optimize=True, exif=ex.tobytes())
        except Exception as e:  # noqa: BLE001
            return {"blad": f"{os.path.basename(sc)}: {e}"}
        return {"ok": True, "plik": docel}

    def nazwy_podglad(self, ids: list[int], wzor: str, start: int = 1) -> dict:
        """✎ Nowe nazwy według wzorca: {data} {czas} {rok} {mies} {dzien} {miejsce} {aparat} {folder} {nazwa} {nr}."""
        wynik, szer = [], max(3, len(str(start + len(ids) - 1)))
        zajete: set = set()
        for n, i in enumerate(ids):
            r = self._wiersz(i)
            if not r:
                continue
            stara = os.path.basename(r["sciezka"])
            rdzen, rozsz = os.path.splitext(stara)
            d = r["data"] or ""
            miejsce = ""
            if r["lat"] is not None:
                try:
                    e = miejsca.etykieta(r["lat"], r["lon"])
                    miejsce = e[1:] if e.startswith("@") else e
                except Exception:  # noqa: BLE001
                    pass
            pola = {"data": d[:10], "czas": d[11:19].replace(":", "-"), "rok": d[:4], "mies": d[5:7], "dzien": d[8:10],
                    "miejsce": miejsce, "aparat": r["aparat"] or "", "nazwa": rdzen, "nr": str(start + n).zfill(szer),
                    "folder": os.path.basename(os.path.dirname(r["sciezka"]))}
            nowa = re.sub(r"\{(\w+)\}", lambda m: pola.get(m.group(1), m.group(0)), wzor or "{nazwa}")
            nowa = re.sub(r'[\\/:*?"<>|]+', "-", nowa).strip(" .-_") or rdzen
            nowa = re.sub(r"[-_ ]{2,}", lambda m: m.group(0)[0], nowa) + rozsz
            docel = os.path.join(os.path.dirname(r["sciezka"]), nowa)
            konflikt = (nowa.lower() != stara.lower() and os.path.exists(docel)) or docel.lower() in zajete
            zajete.add(docel.lower())
            wynik.append({"id": r["id"], "stara": stara, "nowa": nowa, "konflikt": konflikt})
        return {"nazwy": wynik}

    def zmien_nazwe(self, id_: int, nowa: str) -> dict:
        r = self._wiersz(id_)
        if not r or not os.path.isfile(r["sciezka"]):
            return {"blad": "Nie ma pliku (odłączony dysk?)."}
        sc, stara = r["sciezka"], os.path.basename(r["sciezka"])
        nowa = str(nowa or "").strip()
        if not nowa or re.search(r'[\\/:*?"<>|]', nowa) or len(nowa) > 200 or nowa in (".", ".."):
            return {"blad": f"Niedozwolona nazwa: „{nowa}”"}
        if os.path.splitext(nowa)[1].lower() != os.path.splitext(stara)[1].lower():
            nowa += os.path.splitext(stara)[1]
        docel = os.path.join(os.path.dirname(sc), nowa)
        if docel == sc:
            return {"ok": True, "id": r["id"], "nazwa": nowa, "stara": stara}
        if os.path.exists(docel) and nowa.lower() != stara.lower():
            return {"blad": f"Plik „{nowa}” już jest w tym folderze."}
        try:
            os.rename(sc, docel)
            if os.path.isfile(sc + ".xmp"):  # data / miejsce zapisane obok — razem z plikiem
                os.replace(sc + ".xmp", docel + ".xmp")
        except OSError as e:
            return {"blad": f"Nie udało się zmienić nazwy: {e.strerror or e}"}
        self._w_bazie(r, docel)
        return {"ok": True, "id": r["id"], "nazwa": nowa, "stara": stara}
