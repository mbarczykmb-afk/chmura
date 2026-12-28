"""Przeglądarka dysków: wybrane dyski/foldery są tylko skanowane (nic nie jest zmieniane) i pokazywane
na osi czasu i mapie. Osobna baza — niezależna od projektów porządkowania."""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

from . import dyski, galeria, plik_json, skaner, stabilnosc
from .logi import LOG


# Całe dyski (np. C:) — foldery systemu i programów są pełne ikon i grafik, nie zdjęć
FOLDERY_SYSTEMOWE = frozenset({"windows", "program files", "program files (x86)", "programdata", "appdata",
                               "$windows.~bt", "$windows.~ws", "windows.old", "msocache", "intel", "amd", "nvidia",
                               "node_modules", "site-packages", "__pycache__", "application data",
                               "local settings", "perflogs", "recovery", "boot"})


class Przegladarka:
    def __init__(self, katalog: Path):
        self.katalog = Path(katalog) / "przegladarka"
        self.katalog.mkdir(parents=True, exist_ok=True)
        self.baza = self.katalog / "katalog.db"
        self.blokada = threading.Lock()
        self.przerwij = threading.Event()
        self.po_koncu = None       # funkcja(podsumowanie) po udanym skanie, np. nowe wyprawy w Podróżach
        self.stan = {"trwa": False, "etap": "", "zrobione": 0, "wszystkie": 0, "folder": "", "komunikat": "",
                     "blad": "", "czeka": "", "po_skanie": None}
        self.tempo = stabilnosc.Tempo()
        self._auto_watek: threading.Thread | None = None
        self._zmiany = 0.0  # kiedy Katalogator ostatnio przeniósł/odłożył pliki (0 = nic do odświeżenia)
        self._po_zmianach = 0.0  # kiedy ostatnio odświeżaliśmy z powodu zmian
        # galeria widzi tylko aktualnie wybrane foldery (usunięty z listy znika od razu, bez kasowania bazy)
        self.galeria = galeria.Galeria(self.baza, lambda: self.foldery(), pamiec_min=self.katalog / "miniatury",
                                       tylko_zdjecia_ludzi=True)
        self.galeria.wszystkie_korzenie = self.wszystkie_foldery

    # --- zestawy dysków („projekty” Przeglądarki): każdy ma własną listę dysków/folderów -------------------
    # Jedna baza na wszystkie zestawy — ten sam dysk w dwóch zestawach skanuje się raz; ulubione i albumy wspólne.
    def _plik(self) -> Path:
        return self.katalog / "zestawy.json"

    def _zestawy(self) -> dict:
        try:   # pamięć wg daty pliku — korzenie() woła się przy każdej miniaturze
            mt = self._plik().stat().st_mtime_ns
        except OSError:
            mt = None
        pam = getattr(self, "_pam_zestawow", None)
        if mt is not None and pam and pam[0] == mt:
            return json.loads(pam[1])
        d = plik_json.czytaj(self._plik())   # nieczytelny plik → wyjątek, a nie jeden pusty zestaw „Moje dyski”
        if isinstance(d, dict) and d.get("zestawy"):
            if mt is not None:
                self._pam_zestawow = (mt, json.dumps(d))
            return d
        stare = []  # do 1.9.1 jedna lista w foldery.json
        try:
            stare = [str(f) for f in json.loads((self.katalog / "foldery.json").read_text(encoding="utf-8"))]
        except (OSError, ValueError, TypeError):
            pass
        return {"aktywny": 1, "zestawy": [{"id": 1, "nazwa": "Moje dyski", "foldery": stare}]}

    def _zapisz_zestawy(self, d: dict) -> None:
        plik_json.zapisz(self._plik(), d, 1)

    def _aktywny(self, d: dict) -> dict:
        return next((z for z in d["zestawy"] if z["id"] == d.get("aktywny")), d["zestawy"][0])

    def foldery(self) -> list[str]:
        """Dyski/foldery aktywnego zestawu."""
        return list(self._aktywny(self._zestawy())["foldery"])

    def wszystkie_foldery(self) -> list[str]:
        """Wszystkie dyski ze wszystkich zestawów (samoczynne odświeżanie)."""
        wybor = dyski.normalizuj_wybor([{"sciezka": f, "tryb": "kopiuj"}
                                        for z in self._zestawy()["zestawy"] for f in z["foldery"]])
        return [w["sciezka"] for w in wybor]

    def ustaw_foldery(self, foldery: list[str]) -> list[str]:
        wybor = dyski.normalizuj_wybor([{"sciezka": str(f), "tryb": "kopiuj"} for f in foldery if str(f).strip()])
        lista = [w["sciezka"] for w in wybor]
        d = self._zestawy()
        self._aktywny(d)["foldery"] = lista
        self._zapisz_zestawy(d)
        return lista

    def zestaw(self, akcja: str, id_: int | None = None, nazwa: str = "") -> dict:
        """akcja: nowy (i od razu aktywny) | wybierz | nazwa | usun."""
        d = self._zestawy()
        nazwa = " ".join(str(nazwa or "").split())[:60]
        z = next((x for x in d["zestawy"] if x["id"] == id_), None)
        if akcja == "nowy":
            nowy = {"id": max(x["id"] for x in d["zestawy"]) + 1, "nazwa": nazwa or "Nowy zestaw", "foldery": []}
            d["zestawy"].append(nowy)
            d["aktywny"] = nowy["id"]
        elif akcja == "wybierz" and z:
            d["aktywny"] = z["id"]
        elif akcja == "nazwa" and z and nazwa:
            z["nazwa"] = nazwa
        elif akcja == "usun" and z:
            if len(d["zestawy"]) == 1:
                return {"blad": "To jedyny zestaw — można go wyczyścić, ale nie usunąć."}
            d["zestawy"].remove(z)  # zdjęcia na dyskach zostają; znika tylko zestaw
            if d.get("aktywny") == z["id"]:
                d["aktywny"] = d["zestawy"][0]["id"]
        else:
            return {"blad": "Nieznany zestaw."}
        self._zapisz_zestawy(d)
        return self.opis()

    # --- samoczynne odświeżanie: przy starcie programu i co kilka godzin (tylko nowe/zmienione pliki) ---------
    def _ust(self) -> dict:
        try:
            d = plik_json.czytaj(self.katalog / "ustawienia.json")
        except (OSError, ValueError):
            return {}   # tylko odczyt (np. częstotliwość odświeżania) — zapis i tak odmówi nadpisania
        return d if isinstance(d, dict) else {}

    def _zapisz_ust(self, **zmiany) -> dict:
        return plik_json.zmien(self.katalog / "ustawienia.json", **zmiany)

    def ustaw_auto(self, auto: bool, co_godzin=None) -> dict:
        zm = {"auto": bool(auto)}
        try:
            if co_godzin is not None:
                zm["co_godzin"] = min(168.0, max(1.0, float(co_godzin)))
        except (TypeError, ValueError):
            pass
        self._zapisz_ust(**zm)
        return self.opis()

    def do_odswiezenia(self, teraz: float | None = None) -> bool:
        u = self._ust()
        if not u.get("auto", True) or not self.wszystkie_foldery():
            return False
        return (teraz or time.time()) - float(u.get("ostatni_skan", 0)) >= float(u.get("co_godzin", 6)) * 3600

    def zglos_zmiany(self) -> None:
        """Katalogator przeniósł, odłożył albo przywrócił pliki — Przeglądarka odświeży się, gdy skończy."""
        self._zmiany = time.time()

    CISZA_PO_ZMIANACH = 300      # s bez nowych zmian (np. seria decyzji w Podobnych) — dopiero wtedy odświeżamy
    ODSTEP_PO_ZMIANACH = 1800    # s — i nie częściej niż co 30 min: każde odświeżenie to przejście dysków po sieci

    def _zmiany_do_odswiezenia(self, teraz: float | None = None) -> bool:
        teraz = teraz or time.time()
        return bool(self._zmiany) and teraz - self._zmiany >= self.CISZA_PO_ZMIANACH \
            and teraz - self._po_zmianach >= self.ODSTEP_PO_ZMIANACH

    def teraz_odswiezyc(self, zajety=lambda: False) -> bool:
        if self.stan["trwa"] or zajety():  # w trakcie zadań Katalogatora nie obciążamy tego samego dysku
            return False
        return self.do_odswiezenia() or (self._zmiany_do_odswiezenia() and self._ust().get("auto", True)
                                         and bool(self.wszystkie_foldery()))

    def uruchom_auto(self, pierwsze_po: float = 30, sprawdzaj_co: float = 60, zajety=lambda: False) -> None:
        """Wątek w tle: po starcie programu i potem co `sprawdzaj_co` s — skan, gdy minął ustawiony czas
        albo Katalogator zmienił pliki (i akurat nic nie robi)."""
        if self._auto_watek:
            return

        def petla():
            time.sleep(pierwsze_po)
            while True:
                try:
                    if self.teraz_odswiezyc(zajety):
                        LOG.info("Przeglądarka: samoczynne odświeżanie")
                        if self._zmiany_do_odswiezenia():
                            self._po_zmianach = time.time()
                        self._zmiany = 0.0
                        self.skanuj(auto=True)
                except Exception:  # noqa: BLE001
                    LOG.exception("Przeglądarka: odświeżanie")
                time.sleep(sprawdzaj_co)
        self._auto_watek = threading.Thread(target=petla, daemon=True, name="przegladarka-auto")
        self._auto_watek.start()

    # --- skanowanie (tylko odczyt) -------------------------------------------------------------
    def opis(self) -> dict:
        with self.blokada:
            s = dict(self.stan)
        d = self._zestawy()
        s["foldery"] = list(self._aktywny(d)["foldery"])
        s["zestawy"] = [{"id": z["id"], "nazwa": z["nazwa"], "n": len(z["foldery"])} for z in d["zestawy"]]
        s["aktywny"] = self._aktywny(d)["id"]
        u = self._ust()
        s["auto"], s["co_godzin"], s["ostatni_skan"] = u.get("auto", True), u.get("co_godzin", 6), u.get("ostatni_skan")
        if s["trwa"]:
            s.update(self.tempo.wynik())
        return s

    def skanuj(self, auto: bool = False, szybko: bool = False) -> str | None:
        foldery = self.wszystkie_foldery() if auto else self.foldery()
        if not foldery:
            return "Najpierw dodaj dysk albo folder."
        with self.blokada:
            if self.stan["trwa"]:
                return "Skanowanie już trwa."
            self.stan.update(trwa=True, etap="sprawdzanie folderów" if szybko else "liczenie plików", zrobione=0,
                             wszystkie=0, folder="",
                             komunikat="Odświeżam (samoczynnie)…" if auto else "Rozpoczynam…", blad="", czeka="",
                             auto=auto, szybko=bool(szybko), po_skanie=None)
            self.tempo = stabilnosc.Tempo()
        self.przerwij.clear()
        threading.Thread(target=self._skanuj, args=(foldery, szybko), daemon=True, name="przegladarka").start()
        return None

    def _twarze_po_skanie(self, db) -> None:
        """Gdy w Przeglądarce działa już wykrywanie twarzy — nowe zdjęcia przeglądamy od razu (w tle)."""
        try:
            uzywane = db.execute("SELECT 1 FROM g_twarze_pliki LIMIT 1").fetchone()
        except Exception:  # noqa: BLE001 — tabeli jeszcze nie ma: „Osoby” nieużywane
            return
        if uzywane:
            from . import twarze
            twarze.start(self.galeria)

    def _po_skanie(self, db, max_przed: int) -> dict | None:
        """Co po dograniu wymaga Twojej uwagi: nowe pliki (rowid większy niż przed skanem), prawdopodobne duplikaty
        (ta sama wielkość i data zrobienia co wcześniejsze zdjęcie), zdjęcia bez GPS, bez daty zrobienia i nieczytelne.
        Lista plików każdej kategorii zostaje w bazie (g_nowe) — „Pokaż” w oknie ją otwiera."""
        db.execute("CREATE TABLE IF NOT EXISTS g_nowe (sciezka TEXT NOT NULL, kat TEXT NOT NULL, PRIMARY KEY (sciezka, kat))")
        db.execute("DELETE FROM g_nowe")
        if not max_przed:   # pierwszy skan — wszystko jest „nowe”, nie ma czego zgłaszać
            db.commit()
            return None
        nowe = db.execute("SELECT sciezka, rodzaj, rozmiar, data, lat, blad, zrodlo_daty FROM pliki WHERE rowid > ? "
                          "AND rodzaj IN ('zdjecie','film')", (max_przed,)).fetchall()
        if not nowe:
            db.commit()
            return {"czas": time.time(), "nowe": 0, "kategorie": {}}
        stare = {(r[0], r[1]) for r in db.execute("SELECT rozmiar, data FROM pliki WHERE rowid <= ? AND data IS NOT NULL "
                                                  "AND rodzaj IN ('zdjecie','film')", (max_przed,))}
        wpisy: list[tuple[str, str]] = []
        for r in nowe:
            wpisy.append((r["sciezka"], "nowe"))
            if r["data"] and (r["rozmiar"], r["data"]) in stare:
                wpisy.append((r["sciezka"], "duplikaty"))
            if r["rodzaj"] == "zdjecie" and r["lat"] is None and not r["blad"]:
                wpisy.append((r["sciezka"], "bez_gps"))
            if r["blad"]:
                wpisy.append((r["sciezka"], "nieczytelne"))
            elif r["zrodlo_daty"] == "plik":
                wpisy.append((r["sciezka"], "bez_daty"))
        db.executemany("INSERT OR IGNORE INTO g_nowe VALUES (?,?)", wpisy)
        db.commit()
        kat: dict[str, int] = {}
        for _, k in wpisy:
            kat[k] = kat.get(k, 0) + 1
        return {"czas": time.time(), "nowe": len(nowe), "kategorie": kat}

    def _skanuj(self, foldery: list[str], szybko: bool = False) -> None:
        db = skaner.otworz_baze(self.baza)
        max_przed = db.execute("SELECT COALESCE(MAX(rowid), 0) FROM pliki").fetchone()[0]
        t0, plikow, nowe_lub_zmienione, pelny, pominiete = time.time(), 0, 0, 0, []

        def czeka(tekst):
            with self.blokada:
                self.stan["czeka"] = tekst or ""
        straznik = stabilnosc.Straznik(foldery, self.przerwij, czeka)
        try:
            with stabilnosc.Czuwanie():
                for i, folder in enumerate(foldery, 1):
                    if not os.path.isdir(folder):
                        pominiete.append(folder)
                        continue

                    def postep(n, gdzie, wszystkie=0, etap="", _i=i):
                        with self.blokada:
                            self.stan.update(zrobione=n, wszystkie=wszystkie, folder=gdzie, etap=etap,
                                             komunikat=f"Dysk / folder {_i} z {len(foldery)}")
                            if wszystkie:
                                self.tempo.dodaj(min(1.0, n / wszystkie), n, 0)
                    w = skaner.skanuj(folder, db, postep=postep, przerwij=self.przerwij, straznik=straznik,
                                      wypisz=lambda *_: None, pomijaj=FOLDERY_SYSTEMOWE, szybko=szybko)
                    if w.get("szybko_niemozliwe"):   # brak zapisanych dat folderów (pierwszy raz) — pełny skan
                        pelny += 1
                        w = skaner.skanuj(folder, db, postep=postep, przerwij=self.przerwij, straznik=straznik,
                                          wypisz=lambda *_: None, pomijaj=FOLDERY_SYSTEMOWE)
                    plikow += w.get("wszystkie", 0)
                    nowe_lub_zmienione += w.get("nowe_lub_zmienione", 0)
            self._zapisz_ust(ostatni_skan=time.time())
            if szybko and not pelny:
                k = f"Gotowe — dograno {nowe_lub_zmienione} nowych lub zmienionych plików w {time.time() - t0:.0f} s."
            else:
                k = f"Gotowe — przejrzano {plikow:,} plików w {time.time() - t0:.0f} s.".replace(",", " ")
                if szybko:
                    k += " (Pierwszy raz — pełny skan; kolejne „Dograj nowe” będą już szybkie.)"
            if pominiete:
                k += " Niedostępne: " + ", ".join(pominiete)
            try:
                po = self._po_skanie(db, max_przed)
            except Exception:  # noqa: BLE001 — podsumowanie jest dodatkiem; skan się udał
                LOG.exception("Przeglądarka: podsumowanie po skanie")
                po = None
            with self.blokada:
                self.stan.update(trwa=False, komunikat=k, etap="", czeka="", po_skanie=po)
            self._twarze_po_skanie(db)
            if self.po_koncu:
                self.po_koncu(po)
        except skaner.Przerwano:
            db.commit()
            with self.blokada:
                self.stan.update(trwa=False, komunikat="Przerwano — to, co przejrzane, jest już widoczne.",
                                 etap="", czeka="")
        except Exception as e:  # noqa: BLE001 — błąd pokazujemy w oknie, szczegóły w dzienniku
            LOG.exception("Przeglądarka: błąd skanowania")
            with self.blokada:
                self.stan.update(trwa=False, blad=str(e), etap="", czeka="")
        finally:
            db.close()
