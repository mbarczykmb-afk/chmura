"""Aplikacja okienkowa: lokalny serwer + interfejs HTML w oknie Edge (tryb aplikacji).

Serwer słucha tylko na 127.0.0.1 i wymaga losowego tokenu, więc inne strony
ani komputery w sieci nie mają do niego dostępu.
"""

from __future__ import annotations

import datetime
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import webbrowser
import zipfile
from http.server import ThreadingHTTPServer
from pathlib import Path

from . import (__version__, aktualizacje, autorzy, bez_gps, dodatki, dyski, galeria, indeks, kontrola,
               logi, lokalizacja, madera, most, odzyskane, pilot, plik_json, podroze, projekty, przegladarka, serwis,
               slady, stabilnosc, tresc, twarze, wyprawy, zdjecia_wypraw)
from .logi import LOG
from .obsluga import _handler
from .pomocnicze import autostart, autostart_mozliwy
from .stan_dom import Dom
from .stan_kopia import Kopia
from .stan_praca import Praca
from .pomocnicze import _podobne_hurtem, ustaw_autostart  # noqa: F401 — dostępne też stąd


BEZ_PINGU_ZAMKNIJ_PO = 150  # s; przeglądarka spowalnia timery w zminimalizowanym oknie


def katalog_danych() -> Path:
    baza = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    k = Path(baza) / "Katalogator"
    k.mkdir(parents=True, exist_ok=True)
    return k


class Stan(Dom, Kopia, Praca):
    def __init__(self, katalog: Path):
        self.katalog = katalog
        self.projekty = projekty.Projekty(katalog)
        self.blokada = threading.Lock()
        self.przerwij = threading.Event()
        self.ostatni_ping = time.time()
        self.wersja_danych = 0          # rośnie po każdej zmianie danych
        self._samo, self._samo_znak, self._samo_kiedy = threading.Lock(), None, 0.0   # ✈ automatyczne dopisywanie wypraw
        self._raport_blok = threading.Lock()  # raport HTML — liczony raz na wersję danych
        self._podsumowania = (-1, {})   # (wersja, dane) — okno pyta o stan co sekundę
        self._licze_podsumowania = threading.Lock()
        self.tempa: dict[str, stabilnosc.Tempo] = {}
        self._galerie: dict = {}
        # wspólny indeks odczytów: Porządkowanie, Sprzątanie i Przeglądarka czytają każdy plik z dysku raz
        indeks.ustaw(Path(katalog) / "wspolny_indeks.db")
        self.przegladarka = przegladarka.Przegladarka(katalog)  # dyski do oglądania, osobna baza
        self.przegladarka.po_koncu = self._po_dograniu
        serwis.sledz_zmiany(katalog)
        twarze.KATALOG_MODELI = Path(katalog) / "modele"  # model rozpoznawania twarzy (pobierany raz)
        bez_gps.KATALOG = Path(katalog)  # 📍 zdjęcia bez GPS: ślady, oś czasu Podróży, model GeoCLIP
        tresc.KATALOG_MODELI = Path(katalog) / "modele"  # 🧠 wyszukiwanie po treści (CLIP)
        ust_t = aktualizacje._ustawienia(katalog)   # wybór sprzed 1.74 dotyczył starszych silników → najdokładniejszy
        twarze.SILNIK = (ust_t.get("twarze_wersja") and ust_t.get("twarze_silnik")) or "adaface"
        dodatki.KATALOG = odzyskane.KATALOG = Path(katalog)
        autorzy.STAN = self
        self._podroze_blok = threading.Lock()
        self._bez_mini, self._foto_znak, self._foto_wypraw = 0, None, None
        self._braki_w_tle = threading.Lock()
        self._foto_w_tle, self._foto_zapisane = threading.Lock(), {}      # liczniki wypraw: ostatni wynik zostaje na dysku
        slady.PO_POBRANIU = lambda: self.podroze_samo(True)
        dodatki.PO_ZMIANIE = self._po_dodatkach
        self.serwer_tel = None
        self.wzorce_pamiec: dict = {}  # marka ftyp → wzorce, które zadziałały przy naprawie filmów
        pid = self.projekty.ostatni() or self.projekty.nowy("Mój projekt")
        self._otworz(pid)

    def nowe_poza_biblioteka(self) -> int | None:
        """Ile plików z ostatniego dograwania leży poza biblioteką projektu (czeka na Porządkowanie)."""
        cel = self.ustawienia.get("cel")
        if not cel:
            return None
        try:
            db = self.przegladarka.galeria._db()
            try:
                sciezki = [r[0] for r in db.execute("SELECT sciezka FROM g_nowe WHERE kat = 'nowe'")]
            finally:
                db.close()
        except sqlite3.Error:
            return None
        return sum(1 for sc in sciezki if not dyski.zawiera(cel, sc))

    def podroze_ust(self) -> dict:
        d = aktualizacje._ustawienia(self.katalog).get("podroze")
        return d if isinstance(d, dict) else {}

    def podroze_korzenie(self) -> list[str]:
        """Foldery, z których zakładka Podróże może pokazywać zdjęcia: biblioteki projektów (miejsce docelowe),
        foldery Przeglądarki i dodatkowe z ustawień. Nic spoza nich."""
        korz: list[str] = []
        try:
            for p in self.projekty.skrot():   # biblioteka i źródła: zdjęcia przed porządkowaniem też są Twoje
                korz += [p.get("cel") or ""] + [z["sciezka"] for z in dyski.normalizuj_wybor(p.get("zrodla") or [])]
        except OSError:
            pass
        korz += self.przegladarka.wszystkie_foldery()
        korz += [str(k) for k in self.podroze_ust().get("korzenie") or []] + zdjecia_wypraw.nowe_korzenie()
        wynik: list[str] = []
        for k in korz:
            if k and k not in wynik:
                wynik.append(k)
        return wynik

    def podroze_szukaj(self, nazwa: str) -> str | None:
        """Plik o tej nazwie w bazie Przeglądarki (zdjęcia w danych podróży bywają zapisane samą nazwą).
        Słownik nazwa → ścieżka budowany raz na ~10 min, a nie pełny przegląd bazy przy każdym zdjęciu."""
        z = self._podroze_slowniki()[1].get(nazwa.lower())
        z = zdjecia_wypraw.zywe(z) if z else None
        return z[1] if z else None

    def _podroze_slowniki(self) -> tuple:
        """(czas, nazwa → ścieżka, ścieżka → (baza, numer)); jedno budowanie, choćby prosiło kilka zdjęć naraz."""
        with self._podroze_blok:
            pam = getattr(self, "_podroze_nazwy", None)
            if not pam or time.time() - pam[0] > 600:
                nazwy: dict[str, tuple] = {}
                numery: dict[str, tuple] = {}
                for z in zdjecia_wypraw.wszystkie(self):
                    nazwy.setdefault(re.split(r"[\\/]", z[1])[-1].lower(), z)
                    numery[z[1]] = (z[4], z[5])
                pam = self._podroze_nazwy = (time.time(), nazwy, numery)
            return pam

    def podroze_z_pamieci(self, sciezka: str) -> bytes | None:
        """Mała wersja zdjęcia z biblioteki, wspólna z Przeglądarką: raz zrobiona nie wymaga sięgania do dysku ze zdjęciami."""
        n = self._podroze_slowniki()[2].get(str(sciezka))
        r = zdjecia_wypraw.wiersz(self, n[1], n[0]) if n else None
        return self.miniatura(("p", *n), True, wiersz=r) if r and r["sciezka"] == str(sciezka) else None

    def podroze_zdjecia(self, od: str, do: str, wyprawa: str = "") -> list[dict]:
        """Zdjęcia z Przeglądarki i bibliotek projektów z podanych dni (RRRR-MM-DD) — dla wyprawy w Podróżach."""
        return zdjecia_wypraw.lista(self, od, do, wyprawa)

    def _foto_plik(self, ukryte) -> Path:
        import hashlib
        return Path(self.katalog) / "podroze" / f"liczniki{'-' + hashlib.sha1(chr(10).join(sorted(ukryte)).encode()).hexdigest()[:10] if ukryte else ''}.json"

    def podroze_liczniki(self, ukryte=(), z_pamieci: bool = True) -> dict:
        """Zaraz po starcie: ostatni znany wynik od razu, a prawdziwe liczenie w tle (na zimnym dysku trwało do pół minuty)."""
        if z_pamieci and not zdjecia_wypraw._indeks.get("sprawdzone"):
            try:
                dawne = plik_json.czytaj(self._foto_plik(ukryte))
            except (OSError, ValueError):
                dawne = None
            if isinstance(dawne, dict) and dawne:
                if self._foto_w_tle.acquire(blocking=False):
                    def praca() -> None:
                        try:
                            self.podroze_liczniki(ukryte, z_pamieci=False)
                        except Exception:  # noqa: BLE001 — następne zapytanie spróbuje jeszcze raz
                            LOG.exception("Podróże: liczenie zdjęć w tle")
                        finally:
                            self._foto_w_tle.release()
                    threading.Thread(target=praca, daemon=True, name="podroze-liczniki").start()
                return {**dawne, "_sprawdzam": True, "_dawne": True}
        w = {**zdjecia_wypraw.liczniki(self, ukryte), "_slady_od": slady.pierwszy_zapis(self.katalog)}     # wyprawa sprzed pierwszego zapisu nie może mieć śladu
        if not zdjecia_wypraw._indeks.get("sprawdzone"):
            return {**w, "_sprawdzam": True}     # aplikacja zapyta jeszcze raz
        if not ukryte and self._foto_znak != zdjecia_wypraw._indeks.get("znak"):      # wynik dla wszystkich wypraw: do okna i raportu
            self._foto_znak, self._foto_wypraw = zdjecia_wypraw._indeks.get("znak"), zdjecia_wypraw.podsumuj(w)
            LOG.info("Podróże, zdjęcia we wszystkich wyprawach: %s", self._foto_wypraw)
        if w != self._foto_zapisane.get(tuple(sorted(ukryte))):
            try:
                self._foto_plik(ukryte).parent.mkdir(parents=True, exist_ok=True)
                plik_json.zapisz(self._foto_plik(ukryte), w)
                self._foto_zapisane[tuple(sorted(ukryte))] = w
            except OSError:
                LOG.warning("Podróże: nie zapisano liczników")
        return w

    def _po_dodatkach(self, usuniete: list[str]) -> None:
        """🎬 / 🗜 Nowy albo zmniejszony film: pozostałe bazy i widoki."""
        for b in [self.projekty.baza(p["id"]) for p in self.projekty.skrot()] + [self.przegladarka.baza] if usuniete else []:
            if os.path.exists(b):
                lokalizacja.rozeslij_usuniecie(b, usuniete)
        with self.blokada:
            self.wersja_danych += 1
        self.przegladarka.zglos_zmiany()

    def _po_dograniu(self, po: dict | None) -> None:
        """✈ Zakończone wyjazdy ze świeżo dogranych zdjęć trafiają do Podróży same (można wyłączyć w ustawieniach Podróży)."""
        if po and po.get("nowe") and autorzy.wczytaj(self.katalog)["osoby"]:
            # 👤 najpierw inicjały nowych zdjęć, dopiero potem wyprawy: wyjazd innej osoby nie jest Twój
            autorzy.w_tle(self, lambda: self._wyprawy_po_dograniu(po))
        else:
            self._wyprawy_po_dograniu(po)

    def _wyprawy_po_dograniu(self, po: dict | None) -> None:
        if self.podroze_ust().get("auto_wyprawy", True) and po and po.get("nowe"):
            try:
                n = wyprawy.dodaj_samo(self.katalog, self.zdjecia_z_gps(), wyprawy.najnowsza_os(self.katalog))
                if n:
                    LOG.info("Podróże: dopisano wyprawy po dograniu zdjęć: %s", n)
            except Exception:  # noqa: BLE001 — dodatek po skanie nie może go zepsuć
                LOG.exception("Podróże: automatyczne wyprawy")

    def podroze_samo(self, po_sladach: bool = False) -> None:
        """✈ Otwarcie Podróży: w tle dopisuje zakończone wyjazdy ze zdjęć i najnowszego pliku osi czasu, gdy coś się zmieniło."""
        if time.time() - self._samo_kiedy < 60 and not po_sladach or not self.podroze_ust().get("auto_wyprawy", True) or not self._samo.acquire(blocking=False):
            return   # okno dopytuje o stan co kilka sekund
        self._samo_kiedy = time.time()

        def praca() -> None:
            r = {"czas": time.time(), "dopisano": 0, "bledy": []}

            def krok(nazwa, f):
                try:
                    return f()
                except Exception as e:  # noqa: BLE001 — jeden krok nie może zatrzymać pozostałych
                    LOG.exception("Podróże: %s", nazwa)
                    r["bledy"].append(f"{nazwa}: {e}")
                    return None
            try:
                plik = krok("plik osi czasu", lambda: wyprawy.najnowsza_os(self.katalog)) or ""
                z = krok("zdjęcia z położeniem", self.zdjecia_z_gps) or []
                sl = krok("ślady", lambda: slady.stan(self.katalog)) or {}
                znak = (plik, os.path.getmtime(plik) if plik else 0, len(z), max((x[0] for x in z), default=""), sl.get("ze_sladem"), time.strftime("%Y-%m-%d"))
                r.update(plik=plik, zdjec=len(z), ostatnie_zdjecie=max((x[0] for x in z), default="")[:10], sladow=sl.get("ze_sladem", 0), klucze=any((sl.get("klucze") or {}).values()))
                if znak != self._samo_znak:
                    krok("nazwy wypraw", lambda: wyprawy.popraw_tytuly(self.katalog))      # nadaje też brakujące identyfikatory
                    krok("podział wypraw", lambda: wyprawy.rozdziel_domem(self.katalog, z, plik))
                    r["dopisano"] = krok("dopisywanie wypraw", lambda: wyprawy.dodaj_samo(self.katalog, z, plik)) or 0
                    r["zauwazone"] = [x for x in dict.fromkeys(wyprawy.DIAGNOZA) if x[-10:] >= (datetime.date.today() - datetime.timedelta(days=60)).isoformat()][:5]
                    self._samo_znak = znak if not r["bledy"] else None
                    (Path(self.katalog) / "podroze").mkdir(parents=True, exist_ok=True)
                    plik_json.zapisz(Path(self.katalog) / "podroze" / "samo.json", r)
                krok("ślady GPS", lambda: slady.pobierz_samo(self.katalog))
            finally:
                self._samo.release()
        threading.Thread(target=praca, daemon=True, name="podroze-samo").start()

    def zdjecia_z_gps(self) -> list[tuple]:
        """(data, lat, lon) zdjęć i filmów z Przeglądarki i bibliotek wszystkich projektów — z nich powstają brakujące wyprawy."""
        return zdjecia_wypraw.polozenia(self)

    def podroze_mini(self, plik, prostuj: bool) -> bytes | None:
        return zdjecia_wypraw.mini_pliku(self, plik, prostuj)

    def podroze_miniatura(self, id_: int, baza: str = "", duza: bool = False, okladka: bool = False) -> bytes | None:
        """Miniatura zdjęcia wyprawy: numer pochodzi z bazy Przeglądarki (baza = "") albo projektu o podanym id."""
        r = zdjecia_wypraw.wiersz(self, id_, baza)
        if r and okladka and (dane := zdjecia_wypraw.mini_pliku(self, r["sciezka"], bok=1200)):   # ostra okładka wyprawy, raz zrobiona zostaje na dysku
            return dane
        dane = self.miniatura(("p", baza, id_), duza, wiersz=r) if r else None
        if not dane and self._bez_mini < 5:      # przyczyna w raporcie, ale nie setki wierszy
            self._bez_mini += 1
            LOG.info("Podróże: brak miniatury (%s): %s", "nie ma wpisu" if not r else {"jest": "plik jest, ale nie da się go odczytać", "brak": "nie ma pliku", "odlaczony": "dysk odłączony"}[zdjecia_wypraw.stan_pliku(r["sciezka"])], r["sciezka"] if r else id_)
        return dane

    def podroze_ukryte(self) -> set[str]:
        """Ścieżki zdjęć z 🙈 ukrytych albumów — na telefonie nie pokazują się także w Podróżach."""
        wynik: set[str] = set()
        for g in (self.przegladarka.galeria, self.galeria("wszystko")):
            wl, ids = g.ukrywanie()
            if wl and ids:
                db = g._db()
                try:
                    wynik |= {r[0] for r in db.execute(
                        "SELECT sciezka FROM g_album_pliki WHERE album IN (%s)" % ",".join("?" * len(ids)), ids)}
                finally:
                    db.close()
        return wynik | {n for s in wynik if (n := zdjecia_wypraw.nowy_adres(s))}     # także pod adresem po przeprowadzce biblioteki

    def podroze_info(self) -> dict:
        return {**podroze.stan(self.katalog, self.podroze_ust(), self.podroze_korzenie()), "slady": slady.stan(self.katalog), "zdjecia_wypraw": self._foto_wypraw,
                "os_czasu": wyprawy.najnowsza_os(self.katalog), "samo": {**(plik_json.czytaj(Path(self.katalog) / "podroze" / "samo.json") or {}), "trwa": self._samo.locked()}, "auto_wyprawy": bool(self.podroze_ust().get("auto_wyprawy", True)), "podroze_telefon": bool(self.podroze_ust().get("podroze_telefon")),
                "madera": {**madera.stan(self.katalog), "telefon": bool(self.podroze_ust().get("madera_telefon"))}}

    def podroze_akcja(self, dane: dict) -> dict:
        """✈ Podróże: import danych z dotychczasowego folderu projektu, usunięcie danych, dodatkowe foldery ze zdjęciami."""
        ust = dict(self.podroze_ust())
        if "folder_importu" in dane:
            ust["folder_importu"] = os.path.normpath(str(dane["folder_importu"]).strip()) if str(dane["folder_importu"]).strip() else ""
        if "korzenie" in dane:
            nowe = [os.path.normpath(str(k)) for k in dane["korzenie"] or [] if str(k).strip()]
            zle = [k for k in nowe if not os.path.isdir(k)]
            if zle:
                return {"blad": "Nie ma takiego folderu: " + zle[0]}
            ust["korzenie"] = nowe
        if "madera_telefon" in dane:
            ust["madera_telefon"] = bool(dane["madera_telefon"])
        if "auto_wyprawy" in dane:
            ust["auto_wyprawy"] = bool(dane["auto_wyprawy"])
        if "podroze_telefon" in dane:
            ust["podroze_telefon"] = bool(dane["podroze_telefon"])
        if ust != self.podroze_ust():
            aktualizacje.zapisz_ustawienia(self.katalog, podroze=ust)
        sl = dane.get("slady")
        if isinstance(sl, dict):   # ślady GPS: klucze (nie wracają do panelu), pobieranie, usunięcie
            w = self._slady_akcja(sl)
            if "blad" in w:
                return w
        akcja = str(dane.get("akcja") or "")
        if akcja == "importuj":
            w = podroze.importuj(self.katalog, ust.get("folder_importu") or "")
            if "blad" in w:
                return w
        elif akcja == "generuj":   # wyprawy z pliku osi czasu Google (Timeline.json z telefonu)
            w = wyprawy.generuj_w_tle(self.katalog, str(dane.get("plik") or ""), bool(dane.get("osm")))
            if "blad" in w:
                return w
        elif akcja == "brakujace":   # wyprawy, których nie ma w Podróżach: ze zdjęć z GPS, śladów i nowszego pliku osi czasu
            try:
                return wyprawy.brakujace(self.katalog, self.zdjecia_z_gps(), str(dane.get("plik") or ""))
            except (ValueError, OSError, zipfile.BadZipFile) as e:
                return {"blad": f"Nie udało się: {e}"}
        elif akcja == "wyprawa-recznie":
            w = wyprawy.recznie(self.katalog, self.zdjecia_z_gps(), str(dane.get("od") or ""), str(dane.get("do") or ""), str(dane.get("tytul") or ""))
            return w if "blad" in w else {**self.podroze_info(), **w}
        elif akcja == "dodaj-wyprawy":
            w = wyprawy.dodaj(self.katalog, dane.get("id") or [])
            return w if "blad" in w else {**self.podroze_info(), **w}
        elif akcja == "film":   # 🎬 mapa trasy i najlepsze zdjęcia; postęp w /api/g/zadanie
            from . import wspomnienia
            return wspomnienia.film(self, str(dane.get("id") or ""), dane.get("sekundy") or 3, str(dane.get("muzyka") or ""), dane.get("ile") or 24, dane.get("zdjecia"))
        elif akcja == "usun-wyprawe":
            w = wyprawy.usun(self.katalog, str(dane.get("id") or ""))
            return w if "blad" in w else {**self.podroze_info(), **w}
        elif akcja == "nazwa-wyprawy":
            w = wyprawy.nazwij(self.katalog, str(dane.get("id") or ""), str(dane.get("tytul") or ""))
            if "blad" in w:
                return w
        elif isinstance(dane.get("dziennik"), dict):
            from . import dziennik
            w = dziennik.zapisz(self.katalog, dane["dziennik"])
            if "blad" in w:
                return w
        elif isinstance(dane.get("koszty"), dict):
            w = wyprawy.zapisz_koszty(self.katalog, dane["koszty"])
            if "blad" in w:
                return w
        elif akcja == "przerwij-generowanie":
            wyprawy.przerwij()
        elif akcja == "przewodnik":   # 🌴 PDF z przewodnikiem po Maderze → miejsca dla aplikacji na telefon
            w = madera.importuj(self.katalog, str(dane.get("plik") or ""), str(dane.get("wyspa") or "madera"))
            if "blad" in w:
                return w
        elif akcja == "przerwij-przewodnik":
            madera.przerwij()
        elif akcja == "usun-dane":
            w = podroze.usun_dane(self.katalog)
            if "blad" in w:
                return w
        return self.podroze_info()

    def _slady_akcja(self, d: dict) -> dict:
        if isinstance(d.get("klucze"), dict):
            slady.zapisz_klucze(self.katalog, d["klucze"])
        akcja = str(d.get("akcja") or "")
        if akcja == "polacz-strava":
            w = slady.adres_polaczenia(self.katalog, int(d.get("port") or 0))
            if "adres" in w:
                webbrowser.open(w["adres"])
            return {k: v for k, v in w.items() if k == "blad"}
        if akcja == "klucze-z-kopii":
            return slady.klucze_z_kopii(self.katalog, str(d.get("plik") or ""))
        if akcja == "pobierz":
            return slady.pobierz(self.katalog)
        if akcja == "przerwij":
            slady.przerwij()
        elif akcja == "usun":
            return slady.usun(self.katalog)
        elif akcja == "usun-klucze":
            slady.zapisz_klucze(self.katalog, {n: "" for n in slady.POLA_KLUCZY})
        elif akcja == "zloz":
            slady.zloz(self.katalog)
        return {}

    def twarze_po_starcie(self) -> None:
        """Osoby w Przeglądarce: po aktualizacji sposobu rozpoznawania (albo po przerwanym przeglądaniu) dokończ samo, w tle."""
        time.sleep(90)
        for _ in range(60):   # najpierw okno i Podróże: oba czytają te same dyski
            if zdjecia_wypraw.stan_sprawdzania() != "trwa":
                break
            time.sleep(10)
        try:
            g = self.przegladarka.galeria
            if twarze.dostepne() is None and twarze.do_odswiezenia(g):
                twarze.start(g)
            twarze.policz_na_wprost(g)
        except Exception:  # noqa: BLE001 — to tylko udogodnienie
            LOG.exception("Osoby: nie udało się wznowić")

    def twarze_silnik_info(self) -> dict:
        return {"silnik": twarze.SILNIK, "stan": twarze.stan(self.przegladarka.galeria.baza),
                "silniki": [{"id": k, **v, "pobrany": twarze.model_pobrany(k)} for k, v in twarze.SILNIKI.items()]}

    def twarze_silnik(self, silnik: str) -> dict:
        """Zmiana silnika: zapis w ustawieniach i ponowne przejrzenie zdjęć Przeglądarki (w tle; imiona zostają).
        Biblioteki projektów przejdą na nowy silnik przy następnym „Szukaj twarzy” w ich widoku Osoby."""
        if silnik not in twarze.SILNIKI:
            return {"blad": "Nieznany silnik."}
        if silnik == twarze.SILNIK:
            return self.twarze_silnik_info()
        g = self.przegladarka.galeria
        if twarze.stan(g.baza).get("trwa"):
            twarze.przerwij(g.baza)
            for _ in range(100):  # bieżące zdjęcie kończy się w ułamku sekundy
                if not twarze.stan(g.baza).get("trwa"):
                    break
                time.sleep(0.1)
        aktualizacje.zapisz_ustawienia(self.katalog, twarze_silnik=silnik, twarze_wersja=2)
        twarze.SILNIK = silnik
        db = g._db()
        try:  # Przeglądarka używała już Osób — od razu przechodzimy na nowy silnik
            uzywane = db.execute("SELECT 1 FROM sqlite_master WHERE name='g_twarze'").fetchone() and \
                db.execute("SELECT 1 FROM g_twarze LIMIT 1").fetchone()
        finally:
            db.close()
        if uzywane:
            twarze.start(g)
        return self.twarze_silnik_info()

    def biblioteka_poza_przegladarka(self) -> str | None:
        """Uporządkowana biblioteka (miejsce docelowe), której jeszcze nie ma w Przeglądarce — do dodania jednym klikiem."""
        cel = self.ustawienia.get("cel")
        if not cel or not os.path.isdir(cel):
            return None
        c = os.path.normcase(os.path.abspath(cel)).rstrip("\\/") + os.sep
        for f in self.przegladarka.wszystkie_foldery():
            f = os.path.normcase(os.path.abspath(f)).rstrip("\\/") + os.sep
            if c.startswith(f):
                return None
        return cel

    def galeria(self, zakres: str = "biblioteka") -> "galeria.Galeria":
        """Przeglądarka biblioteki: „biblioteka” = miejsce docelowe, „wszystko” = całe dane projektu."""
        if zakres == "przegladarka":  # dowolne dyski, niezależnie od projektu
            return self.przegladarka.galeria
        klucz = (str(self.baza), zakres)
        g = self._galerie.get(klucz)
        if g is None:
            korzenie = (lambda: [self.ustawienia["cel"]] if self.ustawienia["cel"] else []) \
                if zakres == "biblioteka" else (lambda: None)
            g = self._galerie[klucz] = galeria.Galeria(self.baza, korzenie,  # miniatury zapamiętane na dysku
                                                       pamiec_min=Path(self.katalog) / "miniatury" / "galeria")
        return g

    def telefon(self, wlacz: bool, zakres: str = "biblioteka", sterowanie: bool = True,
                pin: str | None = None) -> dict:
        """Telefon (PIN; sieć domowa albo Tailscale): stan pracy, kolejne kroki (gdy `sterowanie`) i galeria.
        `pin`: własny PIN (4–12 cyfr, zapamiętany na stałe), "" = losowy przy każdym włączeniu, None = bez zmian."""
        if pin is not None:
            pin = pin.strip()
            if pin and not (pin.isdigit() and 4 <= len(pin) <= 12):
                return {"blad": "PIN to 4–12 cyfr."}
            # nowy PIN = nowy sekret: stare tokeny (telefon, most) przestają działać, nawet gdyby sekret gdzieś wyciekł
            aktualizacje.zapisz_ustawienia(self.katalog, pin_telefonu=pin, sekret_telefonu=secrets.token_hex(16))
        ust = aktualizacje._ustawienia(self.katalog)
        wlasny = ust.get("pin_telefonu") or None
        staly = None
        if wlasny:  # token zależny od PIN-u: zmiana PIN-u wylogowuje telefony, restart programu — nie
            sekret = ust.get("sekret_telefonu")
            if not sekret:
                sekret = secrets.token_hex(16)
                aktualizacje.zapisz_ustawienia(self.katalog, sekret_telefonu=sekret)
            staly = hmac.new(sekret.encode(), wlasny.encode(), hashlib.sha256).hexdigest()
        with self.blokada:
            if self.serwer_tel is not None and wlacz:  # już działa — zmieniamy tylko sterowanie (i PIN)
                s = self.serwer_tel
                s.pilot.sterowanie = sterowanie
                self.zakres_tel = zakres
                s.galeria = self.galeria(zakres)   # zmiana zakresu działa od razu, bez wyłączania serwera
                aktualizacje.zapisz_ustawienia(self.katalog, telefon_auto={"zakres": zakres, "sterowanie": sterowanie})
                if pin is not None:
                    s.pin = wlasny or galeria.losowy_pin()
                    s.staly_token = staly
                    s.tokeny.clear()  # nowy PIN — telefony logują się od nowa
                    if ust.get("most_auto"):
                        s.tokeny_most.clear()
                        self._most_na_serwerze(s, True)
                return self._tel_info(s, sterowanie, wlasny)
            if self.serwer_tel is not None:
                self.serwer_tel.stop()
                self.serwer_tel = None
            if not wlacz:
                aktualizacje.zapisz_ustawienia(self.katalog, telefon_auto=None)
                if ust.get("most_auto"):  # bez serwera telefonu most nie ma dokąd prowadzić
                    most.wylacz()
                    aktualizacje.zapisz_ustawienia(self.katalog, most_auto=False)
                return {"wlaczone": False}
            for port in (8765, 8766, 8767, 0):
                try:
                    self.zakres_tel = zakres
                    self.serwer_tel = galeria.SerwerGalerii(self.galeria(zakres), port=port, pin=wlasny, staly_token=staly,
                                                            pilot=pilot.Pilot(self, sterowanie),
                                                            galerie=self.galeria).start()
                    break
                except OSError:
                    continue
            s = self.serwer_tel
            if ust.get("most_auto"):
                self._most_na_serwerze(s, True)
        LOG.info("Udostępnianie na telefon: %s", s.adresy())
        aktualizacje.zapisz_ustawienia(self.katalog, telefon_auto={"zakres": zakres, "sterowanie": sterowanie})
        return self._tel_info(s, sterowanie, wlasny)

    @staticmethod
    def _tel_info(s, sterowanie: bool, wlasny) -> dict:
        return {"wlaczone": True, "pin": s.pin, "wlasny_pin": bool(wlasny), "adresy": s.adresy(), "port": s.port,
                "sterowanie": sterowanie, "autostart": autostart(), "autostart_mozliwy": autostart_mozliwy()}

class _Serwer(ThreadingHTTPServer):
    allow_reuse_address = os.name != "nt"       # w Windows ta opcja pozwala zająć port działającego już programu


def uruchom_serwer(katalog: Path | None = None, port: int = 0):
    """Zwraca (serwer, adres_url, stan). Serwer trzeba obsłużyć: serve_forever()."""
    stan = Stan(katalog or katalog_danych())
    token = secrets.token_urlsafe(24)
    serwer: ThreadingHTTPServer | None = None

    def zamknij():
        if serwer is not None:
            serwer.shutdown()

    serwer = _Serwer(("127.0.0.1", port), _handler(stan, token, zamknij))
    serwer.daemon_threads = True
    stan.glowny = (serwer.server_address[1], token)  # dla „pełnego programu z telefonu” (przez serwer telefonu)
    url = f"http://127.0.0.1:{serwer.server_address[1]}/?t={token}"
    return serwer, url, stan


def otworz_okno(url: str) -> None:
    """Edge/Chrome w trybie aplikacji (okno bez paska adresu), inaczej domyślna przeglądarka."""
    kandydaci = []
    if sys.platform == "win32":
        for zm in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
            baza = os.environ.get(zm)
            if baza:
                kandydaci += [Path(baza) / "Microsoft/Edge/Application/msedge.exe",
                              Path(baza) / "Google/Chrome/Application/chrome.exe"]
    else:
        kandydaci += [Path(p) for p in filter(None, (shutil.which("microsoft-edge"),
                                                     shutil.which("google-chrome"),
                                                     shutil.which("chromium")))]
    for exe in kandydaci:
        if exe.exists():
            try:
                subprocess.Popen([str(exe), f"--app={url}", "--start-maximized"])
                return
            except OSError:
                continue
    webbrowser.open(url)


def _dzialajaca_instancja(katalog: Path) -> str | None:
    """Adres okna już działającego Katalogatora (np. po zamknięciu okna w trakcie długiego zadania)."""
    plik = katalog / "instancja.json"
    try:
        url = json.loads(plik.read_text(encoding="utf-8"))["url"]
        baza, token = url.split("/?t=")
        import urllib.request
        with urllib.request.urlopen(f"{baza}/api/ping?t={token}", timeout=3) as r:
            if json.loads(r.read()).get("ok"):
                return url
    except Exception:
        pass
    return None


def main(otworz: bool = True) -> None:
    katalog = katalog_danych()
    logi.konfiguruj(katalog)
    istniejaca = _dzialajaca_instancja(katalog)
    if istniejaca:  # drugi raz nie uruchamiamy — dwa programy na jednej bazie przeszkadzałyby sobie
        LOG.info("Katalogator już działa — otwieram jego okno")
        if otworz:
            otworz_okno(istniejaca)
        return
    LOG.info("Start Katalogatora %s — %s", __version__, logi.system())
    # ten sam port przy każdym starcie: ustawienia okna (kolejność, motyw, schowane paski) należą w przeglądarce do adresu z portem
    port = aktualizacje._ustawienia(katalog).get("port_okna")
    try:
        serwer, url, stan = uruchom_serwer(katalog, port if isinstance(port, int) and 1024 < port < 65536 else 0)
    except OSError:                     # port zajął inny program
        serwer, url, stan = uruchom_serwer(katalog)
    if serwer.server_address[1] != port:
        aktualizacje.zapisz_ustawienia(katalog, port_okna=serwer.server_address[1])
    # Przeglądarka: nowe zdjęcia z dysków same się dopisują — ale nie w trakcie zadań Katalogatora (ten sam dysk)
    stan.przegladarka.uruchom_auto(zajety=stan.zajety)
    plik_instancji = katalog / "instancja.json"
    try:
        plik_instancji.write_text(json.dumps({"url": url, "pid": os.getpid()}), encoding="utf-8")
    except OSError:
        pass

    def pilnuj():  # zamknięcie okna = koniec programu (skan jest wznawialny)
        while True:
            time.sleep(10)
            if time.time() - stan.ostatni_ping > BEZ_PINGU_ZAMKNIJ_PO:
                if stan.zajety() or stan.telefon_wlaczony():
                    continue  # zadanie trwa albo telefon włączony — program działa dalej (bez okna)
                stan.przerwij.set()
                serwer.shutdown()
                return

    threading.Thread(target=pilnuj, daemon=True).start()
    stan.telefon_po_starcie()
    threading.Thread(target=stan.most_po_starcie, daemon=True).start()
    threading.Thread(target=stan.twarze_po_starcie, daemon=True).start()
    stan.kopia_po_starcie()
    stan.sprawdzanie_po_starcie()
    stan.proba_po_starcie()
    stan.opisy_po_starcie()
    kontrola.po_starcie(stan)
    if otworz:
        otworz_okno(url)
    try:
        serwer.serve_forever()
    finally:
        serwer.server_close()
        try:
            if json.loads(plik_instancji.read_text(encoding="utf-8")).get("pid") == os.getpid():
                plik_instancji.unlink()
        except (OSError, ValueError):
            pass


if __name__ == "__main__":
    main()
