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
import http.cookies
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from . import (__version__, aktualizacje, analiza, duplikaty, dyski, filmy, galeria, indeks, kopia, logi, lokalizacja, most, naprawa, odzyskiwanie, pilot, planista, projekty, przegladarka,
               przychodzace, raport, kategorie, skaner, sprzatanie, stabilnosc, twarze, usuwanie, wykonawca, wysylanie)
from . import autorzy, bez_czekania, bez_gps, dodatki, madera, odzyskane, plik_json, podroze, reguly, serwis, slady, tresc, wyprawy, wyspa, zdjecia_wypraw
from .logi import LOG

UI = Path(__file__).parent / "ui"
START = time.time()
BEZ_PINGU_ZAMKNIJ_PO = 150  # s; przeglądarka spowalnia timery w zminimalizowanym oknie


def katalog_danych() -> Path:
    baza = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    k = Path(baza) / "Katalogator"
    k.mkdir(parents=True, exist_ok=True)
    return k


class Stan:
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

    # --- 🌍 most do domu: zdalna Przeglądarka przez Tailscale Funnel (bez VPN-u na komputerze w pracy) ----------
    def _most_klucz(self, nowy: bool = False) -> str:
        k = aktualizacje._ustawienia(self.katalog).get("most_klucz")
        if nowy or not k:
            k = most.nowy_klucz()
            aktualizacje.zapisz_ustawienia(self.katalog, most_klucz=k)
        return k

    def _most_na_serwerze(self, s, wlacz: bool) -> None:
        if s is None:
            return
        if not wlacz:
            s.klucz_mostu = s.staly_most = None
            s.tokeny_most.clear()
            return
        k = self._most_klucz()
        sekret = aktualizacje._ustawienia(self.katalog).get("sekret_telefonu")
        if not sekret:
            sekret = secrets.token_hex(16)
            aktualizacje.zapisz_ustawienia(self.katalog, sekret_telefonu=sekret)
        if s.klucz_mostu != k:
            s.tokeny_most.clear()
        s.klucz_mostu = k
        # stały token mostu: komputer w pracy zostaje zalogowany po restarcie programu w domu (do zmiany klucza)
        s.staly_most = hmac.new(sekret.encode(), ("most:" + k).encode(), hashlib.sha256).hexdigest()

    def most(self, wlacz: bool, nowy_klucz: bool = False) -> dict:
        if not wlacz:
            w = most.wylacz()
            self._most_na_serwerze(self.serwer_tel, False)
            aktualizacje.zapisz_ustawienia(self.katalog, most_auto=False)
            LOG.info("Most do domu wyłączony")
            return {**self.most_info(), **({"blad": w["blad"]} if "blad" in w else {})}
        gotowe = most.sprawdz()
        if "blad" in gotowe:
            return gotowe
        if self.serwer_tel is None:  # most prowadzi do serwera Przeglądarki — tego samego, co dla telefonu
            ust = aktualizacje._ustawienia(self.katalog)
            tel = ust.get("telefon_auto") if isinstance(ust.get("telefon_auto"), dict) else {}
            w = self.telefon(True, "biblioteka", bool(tel.get("sterowanie", True)))
            if "blad" in w:
                return w
        if nowy_klucz:
            self._most_klucz(nowy=True)
        w = most.wlacz(self.serwer_tel.port)
        if "blad" in w:
            return w
        self._most_na_serwerze(self.serwer_tel, True)
        aktualizacje.zapisz_ustawienia(self.katalog, most_auto=True, most_adres=w["adres"])
        LOG.info("Most do domu włączony: %s", w["adres"])
        return self.most_info()

    def most_info(self) -> dict:
        ust = aktualizacje._ustawienia(self.katalog)
        s = self.serwer_tel
        wl = bool(ust.get("most_auto")) and s is not None and bool(s.klucz_mostu)
        adres, k = ust.get("most_adres") or "", ust.get("most_klucz") or ""
        return {"wlaczony": wl, "adres": adres if wl else "", "klucz": k if wl else "",
                "link": f"{adres}#k={k}" if wl and adres else "", "tailscale": bool(most.tailscale())}

    def most_po_starcie(self) -> None:
        if aktualizacje._ustawienia(self.katalog).get("most_auto") and self.serwer_tel is not None:
            try:
                w = most.wlacz(self.serwer_tel.port)  # port serwera mógł się zmienić — Funnel na nowo
                if "blad" in w:
                    LOG.warning("Most do domu po starcie: %s", w["blad"])
            except Exception:
                LOG.exception("Nie udało się włączyć mostu po starcie")

    def telefon_po_starcie(self) -> None:
        """Telefon był włączony przy poprzednim zamknięciu — włączamy od razu (ten sam PIN, ten sam adres)."""
        a = aktualizacje._ustawienia(self.katalog).get("telefon_auto")
        if isinstance(a, dict):
            try:
                self.telefon(True, str(a.get("zakres") or "biblioteka"), bool(a.get("sterowanie", True)))
            except Exception:
                LOG.exception("Nie udało się włączyć telefonu po starcie")

    def telefon_wlaczony(self) -> bool:
        return self.serwer_tel is not None

    def _otworz(self, pid: str) -> None:
        self.projekt = self.projekty.wczytaj(pid)
        self.pid = pid
        self.baza = self.projekty.baza(pid)
        self.ustawienia = {"zrodla": dyski.normalizuj_wybor(self.projekt.get("zrodla") or []),
                           "cel": self.projekt.get("cel") or ""}
        self.skan = {"trwa": False, "przejrzano": 0, "wszystkie": 0, "etap": "", "folder": "", "komunikat": "",
                     "blad": ""}
        self.dup = {"trwa": False, "etap": "", "zrobione": 0, "wszystkie": 0, "bajty": 0, "bajty_razem": 0,
                    "komunikat": "", "blad": ""}
        self.zad = {n: self._pusty() for n in ("analiza", "plan", "wykonanie", "przychodzace", "aktualizacja",
                                               "usuwanie", "kopia", "sprawdzanie")}
        self.miniatury: dict[int, bytes] = {}
        self.projekty.ustaw_ostatni(pid)
        self.wersja_danych += 1
        self._ustaw_kosz()
        tel = getattr(self, "serwer_tel", None)
        if tel is not None:   # telefon pokazuje bibliotekę nowo otwartego projektu, nie poprzedniego
            tel.galeria = self.galeria(getattr(self, "zakres_tel", "biblioteka"))
        try:  # decyzje sprzed porządkowania — pod nowymi ścieżkami (pliki w bibliotece)
            if self.baza.exists():
                self.z_db(wykonawca.przenies_decyzje)
        except Exception:
            LOG.exception("Przeniesienie decyzji do biblioteki")

    def otworz_projekt(self, pid: str) -> str | None:
        if self.zajety():
            return "Poczekaj, aż skończy się bieżące zadanie."
        try:
            self._otworz(pid)
        except ValueError as e:
            return str(e)
        return None

    def rozeslij_lokalizacje(self, zakres: str, w: dict) -> None:
        """📍 Zmiana lokalizacji widoczna od razu wszędzie: w pozostałych projektach i w Przeglądarce."""
        bazy = [self.projekty.baza(p["id"]) for p in self.projekty.skrot()] + [self.przegladarka.baza]
        zrodlo = self.przegladarka.baza if zakres == "przegladarka" else self.baza
        for b in bazy:
            if os.path.abspath(str(b)) != os.path.abspath(str(zrodlo)) and os.path.exists(b):
                lokalizacja.rozeslij(b, w["sciezki"], w.get("lat"), w.get("lon"))
        self._kopia_zapomnij(w["sciezki"])

    def rozeslij_usuniecie(self, zakres: str, w: dict) -> None:
        """🗑 Plik odłożony w Przeglądarce / projekcie znika z pozostałych baz (plan nie sięgnie po niego)."""
        bazy = [self.projekty.baza(p["id"]) for p in self.projekty.skrot()] + [self.przegladarka.baza]
        zrodlo = self.przegladarka.baza if zakres == "przegladarka" else self.baza
        for b in bazy:
            if os.path.abspath(str(b)) != os.path.abspath(str(zrodlo)) and os.path.exists(b):
                lokalizacja.rozeslij_usuniecie(b, w["usuniete_sciezki"])
        with self.blokada:
            self.wersja_danych += 1

    def rozeslij_daty(self, zakres: str, w: dict) -> None:
        """📅 Zmiana daty widoczna od razu w pozostałych projektach i w Przeglądarce."""
        bazy = [self.projekty.baza(p["id"]) for p in self.projekty.skrot()] + [self.przegladarka.baza]
        zrodlo = self.przegladarka.baza if zakres == "przegladarka" else self.baza
        for b in bazy:
            if os.path.abspath(str(b)) != os.path.abspath(str(zrodlo)) and os.path.exists(b):
                lokalizacja.rozeslij_date(b, w["sciezki"], w["data"])
        self._kopia_zapomnij(w["sciezki"])

    # --- 💾 kopia zapasowa biblioteki i sprawdzanie plików -----------------------------------------
    def _kopia_zapomnij(self, sciezki) -> None:
        """Zmiana EXIF-u przez program (data pliku zostaje) — sprawdzanie nie może uznać jej za uszkodzenie."""
        try:
            db = kopia.baza(self.katalog)
            try:
                kopia.zapomnij(db, sciezki)
            finally:
                db.close()
        except sqlite3.Error:
            LOG.exception("Kopia: nie udało się zapomnieć sum")

    def kopia_info(self) -> dict:
        ust = aktualizacje._ustawienia(self.katalog)
        k = ust.get("kopia") or {}
        db = kopia.baza(self.katalog)
        try:
            n = db.execute("SELECT COUNT(*) FROM problemy").fetchone()[0]
            sumy = db.execute("SELECT COUNT(*) FROM sumy").fetchone()[0]
        finally:
            db.close()
        folder = k.get("folder") or ""
        return {"folder": folder, "auto": bool(k.get("auto")), "sprawdzaj_auto": bool(k.get("sprawdzaj_auto")), "biblioteka": self.ustawienia["cel"],
                "dostepny": bool(folder) and os.path.isdir(folder), "ostatnia": ust.get("kopia_ostatnia"),
                "sprawdzanie": ust.get("sprawdzanie_ostatnie"), "problemy": n, "sprawdzonych_plikow": sumy,
                "blad_miejsca": kopia.sprawdz_miejsce(self.ustawienia["cel"], folder) if folder else None}

    def kopia_stan(self) -> dict:
        """🛡 Karta bezpieczeństwa. Porównanie biblioteki z kopią idzie w tle: najwyżej raz na 6 godzin i po każdej kopii."""
        i = self.kopia_info()
        b = aktualizacje._ustawienia(self.katalog).get("kopia_braki")
        if b and (b.get("biblioteka"), b.get("folder")) != (i["biblioteka"], i["folder"]):
            b = None
        stare = not b or time.time() - b["czas"] > 6 * 3600 or (i["ostatnia"] or {}).get("czas", 0) > b["czas"]
        if stare and i["dostepny"] and i["ostatnia"] and i["biblioteka"] and os.path.isdir(i["biblioteka"]) and self._braki_w_tle.acquire(blocking=False):
            def praca() -> None:
                try:
                    aktualizacje.zapisz_ustawienia(self.katalog, kopia_braki=kopia.braki(i["biblioteka"], i["folder"]))
                except Exception:  # noqa: BLE001 — karta pokaże resztę danych
                    LOG.exception("Porównanie biblioteki z kopią")
                finally:
                    self._braki_w_tle.release()
            threading.Thread(target=praca, daemon=True, name="kopia-braki").start()
        return {**kopia.ocena(i, b), "folder": i["folder"], "dostepny": i["dostepny"], "problemy": i["problemy"], "licze": self._braki_w_tle.locked()}

    def kopia_ustaw(self, folder: str | None = None, auto: bool | None = None, sprawdzaj_auto: bool | None = None) -> dict:
        k = dict(aktualizacje._ustawienia(self.katalog).get("kopia") or {})
        if folder is not None:
            folder = os.path.normpath(folder.strip()) if folder.strip() else ""
            blad = kopia.sprawdz_miejsce(self.ustawienia["cel"], folder) if folder else None
            if blad:
                return {"blad": blad}
            k["folder"] = folder
        if auto is not None:
            k["auto"] = bool(auto)
        if sprawdzaj_auto is not None:
            k["sprawdzaj_auto"] = bool(sprawdzaj_auto)
        aktualizacje.zapisz_ustawienia(self.katalog, kopia=k)
        return self.kopia_info()

    def kopia_start(self) -> str | None:
        folder = (aktualizacje._ustawienia(self.katalog).get("kopia") or {}).get("folder") or ""
        cel = self.ustawienia["cel"]
        blad = kopia.sprawdz_miejsce(cel, folder)
        if blad:
            return blad

        def f(db, postep, przerwij):
            try:
                w = kopia.kopiuj(cel, folder, postep, przerwij)
            except kopia.Przerwano:
                raise skaner.Przerwano(cel) from None
            aktualizacje.zapisz_ustawienia(self.katalog, kopia_ostatnia=w)
            return (f"Kopia gotowa: {w['skopiowane']} nowych lub zmienionych plików "
                    f"({raport.rozmiar_txt(w['bajty'])}), {w['bez_zmian']} bez zmian" +
                    (f" · błędy: {w['liczba_bledow']} ({w['bledy'][0]})" if w["liczba_bledow"] else "."))
        return self.uruchom("kopia", f)

    def sprawdzanie_start(self) -> str | None:
        cel = self.ustawienia["cel"]
        if not cel or not os.path.isdir(cel):
            return "Najpierw wybierz bibliotekę (miejsce docelowe porządkowania)."
        folder = (aktualizacje._ustawienia(self.katalog).get("kopia") or {}).get("folder") or None

        def f(db, postep, przerwij):
            kdb = kopia.baza(self.katalog)
            try:
                w = kopia.sprawdz(kdb, cel, folder, postep, przerwij)
            except kopia.Przerwano:
                raise skaner.Przerwano(cel) from None
            finally:
                kdb.close()
            aktualizacje.zapisz_ustawienia(self.katalog, sprawdzanie_ostatnie=w)
            return (f"Sprawdzono {w['sprawdzone']} plików ({raport.rozmiar_txt(w['bajty'])})" +
                    (f" · ⚠ problemy: {w['wszystkich_problemow']} — Ustawienia → Kopia zapasowa"
                     if w["wszystkich_problemow"] else " — wszystko w porządku."))
        return self.uruchom("sprawdzanie", f)

    def kopia_problemy(self) -> list[dict]:
        db = kopia.baza(self.katalog)
        try:
            return kopia.problemy(db)
        finally:
            db.close()

    def kopia_problem(self, sciezka: str, akcja: str) -> dict:
        folder = (aktualizacje._ustawienia(self.katalog).get("kopia") or {}).get("folder") or ""
        db = kopia.baza(self.katalog)
        try:
            if akcja == "przywroc":
                return kopia.przywroc(db, self.ustawienia["cel"], folder, sciezka)
            if akcja == "napraw":
                return kopia.napraw_kopie(db, self.ustawienia["cel"], folder, sciezka)
            if akcja == "przyjmij":
                return kopia.przyjmij(db, sciezka)
            return {"blad": "Nieznana akcja."}
        except OSError as e:
            return {"blad": f"{e.strerror or e}"}
        finally:
            db.close()

    # --- 🛟 odzyskiwanie usuniętych plików ------------------------------------------------------------
    def odzysk_zadanie(self) -> dict | None:
        return aktualizacje._ustawienia(self.katalog).get("odzysk")

    def odzysk_info(self) -> dict:
        wsz = [x for x in dyski.lista_dyskow() if x.get("dostepny")]
        d = [x for x in wsz if x.get("rodzaj") in ("lokalny", "wymienny")]  # skąd: tylko dyski w komputerze / USB
        # dokąd: dysk w komputerze albo USB — Windows File Recovery nie zapisuje na sieciowe (błąd 0x80070356)
        cele = [x for x in wsz if x.get("rodzaj") in ("lokalny", "wymienny")]
        z = self.odzysk_zadanie()
        return {"winfr": bool(odzyskiwanie.winfr()), "windows": odzyskiwanie.WINDOWS, "dyski": d, "cele": cele,
                "typy": odzyskiwanie.TYPY,
                "foldery": odzyskiwanie.foldery_uzytkownika(), "zadanie": odzyskiwanie.postep(z),
                "kopia": (aktualizacje._ustawienia(self.katalog).get("kopia") or {}).get("folder") or ""}

    def _odzysk_miejsca(self) -> dict:
        litery = [x["sciezka"] for x in dyski.lista_dyskow() if x.get("rodzaj") in ("lokalny", "wymienny")]
        return {"dyski": litery, "kopia": (aktualizacje._ustawienia(self.katalog).get("kopia") or {}).get("folder") or ""}

    @staticmethod
    def odzysk_typ(dane: dict):
        """Rodzaj („filmy”) albo wybrane formaty (["mp4", "mov"]) — formaty mają pierwszeństwo."""
        f = dane.get("formaty")
        if isinstance(f, list) and odzyskiwanie.rozszerzenia(f):
            return odzyskiwanie.rozszerzenia(f)
        t = str(dane.get("typ") or "wszystko")
        return t if t in odzyskiwanie.TYPY else "wszystko"

    def odzysk_szybkie(self, typ, fraza: str, z_kopii: bool) -> dict:
        m = self._odzysk_miejsca()
        w = {"kosz_windows": odzyskiwanie.kosze_windows(m["dyski"], typ, fraza),
             "kosz_programu": odzyskiwanie.kosz_programu(self.korzenie_kosza(), typ, fraza)}
        if z_kopii:
            k = odzyskiwanie.z_kopii(self.ustawienia["cel"], m["kopia"], typ, fraza)
            w["kopia"], w["kopia_przerwane"] = k["pliki"], k["przerwane"]
        return w

    def filmy_na_wzorce(self) -> list[str]:
        """Filmy MP4/MOV znane programowi (projekt, Przeglądarka, Wideo, Zoom) — kandydaci na wzorzec naprawy."""
        teraz = time.time()
        if getattr(self, "_wzorce", None) and teraz - self._wzorce[0] < 600:
            return self._wzorce[1]
        wynik: list[str] = []
        for b in (self.baza, self.przegladarka.baza):
            try:
                db = skaner.otworz_baze(b)
                try:
                    wynik += [r[0] for r in db.execute(
                        "SELECT sciezka FROM pliki WHERE rodzaj='film' AND rozszerzenie IN ('.mp4','.mov','.m4v','.3gp') "
                        "ORDER BY rozmiar LIMIT 3000")]
                finally:
                    db.close()
            except sqlite3.Error:
                continue
        dom = os.path.expanduser("~")
        for f in (os.path.join(dom, "Videos"), os.path.join(dom, "Documents", "Zoom"), os.path.join(dom, "Downloads"),
                  os.path.join(dom, "Desktop")):
            for katalog, _, pliki in os.walk(f):
                wynik += [os.path.join(katalog, n) for n in pliki if os.path.splitext(n)[1].lower() in (".mp4", ".mov", ".m4v")]
                if len(wynik) > 6000:
                    break
        self._wzorce = (teraz, list(dict.fromkeys(wynik)))
        return self._wzorce[1]

    def odzysk_przywroc(self, element: dict, do_folderu: str | None = None) -> dict:
        m = self._odzysk_miejsca()
        try:
            w = odzyskiwanie.przywroc(element, {"kosze": odzyskiwanie._kosze(m["dyski"]), "kopia": m["kopia"]},
                                      do_folderu or None)
        except OSError as e:
            return {"blad": f"{e.strerror or e}"}
        if w.get("ok"):
            self.przegladarka.zglos_zmiany()
        return w

    def odzysk_start(self, dane: dict) -> dict:
        zrodlo = str(dane.get("zrodlo") or "")
        dysk, folder = odzyskiwanie.podziel(zrodlo)
        cel = str(dane.get("cel") or "")
        udzial = ""
        if odzyskiwanie.WINDOWS:
            d = next((x for x in dyski.lista_dyskow() if x["sciezka"][:1].upper() == cel[:1].upper()), None)
            if d and d.get("rodzaj") == "sieciowy":
                return {"blad": odzyskiwanie.SIEC}
            if not d or d.get("rodzaj") not in ("lokalny", "wymienny"):
                return {"blad": "Wybierz folder na dysku w komputerze albo na pendrivie / dysku USB."}
        w = odzyskiwanie.uruchom(dysk, cel, folder, self.odzysk_typ(dane), str(dane.get("fraza") or ""),
                                 bool(dane.get("dokladnie", True)), udzial, str(Path(self.katalog) / "odzysk"))
        if w.get("ok"):
            zad = {k: w[k] for k in ("cel", "robocze", "start", "polecenie")} | {"zrodlo": zrodlo, "typ": self.odzysk_typ(dane),
                                                                     "fraza": dane.get("fraza") or ""}
            aktualizacje.zapisz_ustawienia(self.katalog, odzysk=zad)
            LOG.info("Odzyskiwanie: winfr %s", w["polecenie"])
            return {"ok": True, "zadanie": odzyskiwanie.postep(zad)}
        return w

    def sprawdzanie_po_starcie(self, opoznienie: float = 600) -> None:
        """🔍 Samoczynne sprawdzanie biblioteki raz w tygodniu (gdy włączone i program akurat nic nie robi).
        Każdy plik jest czytany ponownie najwcześniej po miesiącu — tygodniowe sprawdzanie obejmuje nowe pliki,
        część starych i wykrywa pliki, które zniknęły."""
        ust = aktualizacje._ustawienia(self.katalog)
        if not (ust.get("kopia") or {}).get("sprawdzaj_auto"):
            return
        if time.time() - ((ust.get("sprawdzanie_ostatnie") or {}).get("czas") or 0) < 7 * 86400:
            return

        def start():
            if not self.zajety():
                blad = self.sprawdzanie_start()
                if blad:
                    LOG.info("Samoczynne sprawdzanie: %s", blad)
        t = threading.Timer(opoznienie, start)
        t.daemon = True
        t.start()

    def kopia_po_starcie(self, opoznienie: float = 120) -> None:
        """Automatyczna kopia: raz na dobę (po starcie programu) i po porządkowaniu plików."""
        ust = aktualizacje._ustawienia(self.katalog)
        if not (ust.get("kopia") or {}).get("auto"):
            return
        if time.time() - ((ust.get("kopia_ostatnia") or {}).get("czas") or 0) < 86400:
            return

        def start():
            if not self.zajety():
                blad = self.kopia_start()
                if blad:
                    LOG.info("Automatyczna kopia: %s", blad)
        t = threading.Timer(opoznienie, start)
        t.daemon = True
        t.start()

    def przelacz_tryb(self, tryb: str) -> str | None:
        """Porządkowanie ↔ Sprzątanie: otwiera ostatni projekt danego rodzaju (albo zakłada nowy)."""
        if tryb not in ("porzadkowanie", "sprzatanie"):
            return "Nieznany tryb."
        if self.projekt.get("typ", "porzadkowanie") == tryb:
            return None
        pid = next((p["id"] for p in self.projekty.skrot() if p.get("typ", "porzadkowanie") == tryb), None)
        if pid is None:
            pid = self.projekty.nowy("Sprzątanie dysku" if tryb == "sprzatanie" else "Mój projekt", {"typ": tryb})
        blad = self.otworz_projekt(pid)
        if not blad:
            self.projekty.ustaw_ostatni(pid)
        return blad

    def korzenie_kosza(self) -> list[str]:
        """Foldery, w których może leżeć kosz (Odłożone): wybrane foldery i miejsce docelowe."""
        k = [z["sciezka"] for z in self.ustawienia["zrodla"]]
        cel = self.ustawienia.get("cel")
        if cel and os.path.isdir(cel) and not any(dyski.zawiera(z, cel) for z in k):
            k.append(cel)
        return k + self.z_db(lambda db: sprzatanie.dawne_korzenie(db, k))

    def kosz_w_celu(self) -> str | None:
        """Porządkowanie z miejscem docelowym: wszystko, co odkładasz, trafia do <cel>/Odłożone (jeden kosz)."""
        if (self.projekt.get("typ") or "porzadkowanie") == "porzadkowanie" and self.ustawienia.get("cel"):
            return self.ustawienia["cel"]
        return None

    def _ustaw_kosz(self) -> None:
        try:
            self.z_db(duplikaty.ustaw_kosz, self.kosz_w_celu())
        except Exception:
            LOG.exception("Nie udało się ustawić kosza")

    def przenies_kosz(self) -> str | None:
        """Istniejące foldery Odłożone ze źródeł → <cel>/Odłożone (z zachowaniem „Cofnij”)."""
        cel = self.kosz_w_celu()
        if not cel or not os.path.isdir(cel):
            return "Najpierw wybierz dostępne miejsce docelowe („Dokąd?”)."
        zrodla = [z["sciezka"] for z in self.ustawienia["zrodla"]]

        def f(db, postep, przerwij):
            w = sprzatanie.przenies_do_celu(db, zrodla, cel, postep, przerwij)
            if not w["wszystkie"]:
                return "W folderach źródłowych nie ma już nic w „Odłożone”."
            k = (f"Przeniesiono {w['przeniesione']} plików ({raport.rozmiar_txt(w['bajty'])}) "
                 f"do {os.path.join(cel, duplikaty.FOLDER_ODLOZONE)}.")
            if w["bledy"]:
                k += f" Nie udało się: {len(w['bledy'])} (np. {w['bledy'][0]})."
            return k
        return self.uruchom("usuwanie", f)

    def usun_partie(self, partia: int) -> str | None:
        def f(db, postep, przerwij):
            w = sprzatanie.usun_partie(db, partia, postep, przerwij)
            k = f"Usunięto na stałe {w['usuniete']} plików ({raport.rozmiar_txt(w['bajty'])})."
            if w["bledy"]:
                k += f" Nie udało się usunąć: {len(w['bledy'])} (np. {w['bledy'][0]})."
            return k
        return self.uruchom("usuwanie", f)

    def usun_odlozone(self, kategorie_: list[str] | None, puste: bool) -> str | None:
        korzenie = self.korzenie_kosza()

        def f(db, postep, przerwij):
            w = sprzatanie.usun_odlozone(db, korzenie, kategorie_, postep, przerwij)
            k = f"Usunięto na stałe {w['usuniete']} plików ({raport.rozmiar_txt(w['bajty'])})."
            if puste:
                n = sprzatanie.usun_puste_foldery(korzenie)
                k += f" Usunięto pustych folderów: {n}." if n else ""
            if w["bledy"]:
                k += f" Nie udało się usunąć: {len(w['bledy'])} (np. {w['bledy'][0]})."
            return k
        wynik = self.uruchom("usuwanie", f)
        self.przegladarka.zglos_zmiany()
        return wynik

    def zmien_projekt(self, dane: dict) -> dict:
        pid = dane.get("id") or self.pid
        zmiany = {k: str(dane[k])[:20000] for k in ("nazwa", "notatki", "dom") if k in dane}
        if "nazwy_wypraw" in dane:
            zmiany["nazwy_wypraw"] = bool(dane["nazwy_wypraw"])
        if "nazwa" in zmiany and not zmiany["nazwa"].strip():
            return {"blad": "Nazwa nie może być pusta."}
        wynik = self.projekty.zapisz(pid, zmiany)
        if pid == self.pid:
            self.projekt = wynik
        return wynik

    def usun_projekt(self, pid: str) -> str | None:
        if pid == self.pid:
            if self.zajety():
                return "Poczekaj, aż skończy się bieżące zadanie."
            inne = [p["id"] for p in self.projekty.skrot() if p["id"] != pid]
            self._otworz(inne[0] if inne else self.projekty.nowy("Mój projekt"))
        try:
            self.projekty.usun(pid)
        except (ValueError, OSError) as e:
            return str(e)
        return None

    def dziennik(self, typ: str, opis: str) -> None:
        try:
            db = skaner.otworz_baze(self.baza)
            try:
                projekty.dopisz(db, typ, opis)
            finally:
                db.close()
        except Exception:
            pass

    def zmiana(self) -> None:
        with self.blokada:
            self.wersja_danych += 1

    @staticmethod
    def _pusty() -> dict:
        return {"trwa": False, "etap": "", "zrobione": 0, "wszystkie": 0, "bajty": 0, "komunikat": "", "blad": ""}

    def zapisz_ustawienia(self, dane: dict) -> None:
        zrodla = dyski.normalizuj_wybor(dane.get("zrodla") or [])
        cel = str(dane.get("cel", "")).strip()
        self.ustawienia = {"zrodla": zrodla, "cel": os.path.normpath(cel) if cel else ""}
        zmiany = dict(self.ustawienia)
        if "przychodzace" in dane:
            zmiany["przychodzace"] = [os.path.normpath(str(p)) for p in dane["przychodzace"] if str(p).strip()]
        self.projekt = self.projekty.zapisz(self.pid, zmiany)
        self._ustaw_kosz()

    def ma_wyniki(self) -> bool:
        if not self.baza.exists():
            return False
        db = skaner.otworz_baze(self.baza)
        try:
            return db.execute("SELECT 1 FROM pliki LIMIT 1").fetchone() is not None
        finally:
            db.close()

    def db(self):
        db = skaner.otworz_baze(self.baza)
        wykonawca.przygotuj(db)  # tworzy też tabele duplikatów, analizy i planu
        projekty.przygotuj(db)
        return db

    def stan(self) -> dict:
        with self.blokada:
            skan, dup = dict(self.skan), dict(self.dup)
        ma = self.ma_wyniki()
        with self.blokada:
            zad = {k: dict(v) for k, v in self.zad.items()}
        dane = {"wersja": __version__, "windows": dyski.WINDOWS, "sep": os.sep, **self.ustawienia, "skan": skan,
                "projekt": {k: self.projekt.get(k) for k in ("id", "nazwa", "notatki", "przychodzace", "dom", "nazwy_wypraw",
                                                             "harmonogram", "typ")},
                "dup": dup, "zad": zad, "ma_wyniki": ma, "duplikaty": None, "do_cofniecia": None,
                "analiza": None, "plan": None, "wykonanie": None, "przychodzace": None}
        dane["biezace"] = self._biezace(skan, dup, zad)
        dane["ffmpeg"] = bool(filmy.ffmpeg())
        with self.przegladarka.blokada:  # skan Przeglądarki (także samoczynny w tle) — dla wskaźnika pracy
            ps = self.przegladarka.stan
            dane["przegladarka"] = {k: ps.get(k) for k in ("trwa", "zrobione", "wszystkie", "etap", "auto")}
        ust = aktualizacje._ustawienia(self.katalog)
        dane["powitanie_widziane"] = bool(ust.get("powitanie_widziane"))
        dane["motyw"] = ust.get("motyw", "dark")
        if ma:
            with self.blokada:
                wersja, (w_cache, cache) = self.wersja_danych, self._podsumowania
            # W trakcie zadania pokazujemy ostatnie podsumowania (przy 50 tys. plików liczenie ich co sekundę
            # spowalniało zadanie i okno — wątki zadania zajmują procesor); po zakończeniu zadania wersja
            # danych rośnie i liczymy od nowa.
            # Liczy tylko jeden wątek naraz — pozostałe zapytania dostają poprzedni wynik.
            if w_cache != wersja and not dane["biezace"] and self._licze_podsumowania.acquire(blocking=False):
                # Liczymy w osobnym wątku; czekamy najwyżej 1,5 s — przy dużym projekcie okno pokazuje się od razu,
                # a podsumowania dochodzą przy następnym odświeżeniu.
                wynik: dict = {}

                def licz():
                    try:
                        wynik.update(self._przelicz_podsumowania(wersja))
                        self._blad_podsumowan = None
                    except Exception as e:
                        LOG.exception("Nie udało się policzyć podsumowań")
                        self._blad_podsumowan = f"{type(e).__name__}: {e}"
                    finally:
                        self._licze_podsumowania.release()
                w = threading.Thread(target=licz, daemon=True)
                w.start()
                w.join(0.25)  # okno nie czeka — wyniki dojdą przy następnym odświeżeniu
                if not w.is_alive():
                    cache = wynik
            dane["wczytuje"] = self._licze_podsumowania.locked() and w_cache < 0
            dane["blad_wczytania"] = getattr(self, "_blad_podsumowan", None) if w_cache < 0 else None
            dane.update(cache)
        return dane

    def _przelicz_podsumowania(self, wersja: int) -> dict:
        cache = {}
        db = self.db()
        try:
            if duplikaty.szukano(db):
                cache["duplikaty"] = duplikaty.podsumowanie(db)
            cache["do_cofniecia"] = duplikaty.ostatnia_partia(db)
            if db.execute("SELECT 1 FROM analiza LIMIT 1").fetchone():
                cache["analiza"] = analiza.podsumowanie(db)
            if planista.istnieje(db):
                cache["plan"] = planista.podsumowanie(db)
            cache["nie_z_aparatu"] = sum(1 for p in kategorie.do_sprawdzenia(db) if not p["decyzja"])
            cache["plikow"] = db.execute("SELECT COUNT(*) FROM pliki").fetchone()[0]
            cache["ostatni_skan"] = db.execute("SELECT MAX(koniec) FROM skany").fetchone()[0]
            cache["wykonanie"] = wykonawca.ostatnia_partia(db)
        finally:
            db.close()
        try:
            cache["przychodzace"] = przychodzace.podsumowanie(self.projekty, self.pid)
        except Exception:
            cache["przychodzace"] = None
        with self.blokada:
            self._podsumowania = (wersja, cache)
        return cache

    NAZWY_ZADAN = {"skan": "Skanowanie", "dup": "Szukanie duplikatów", "analiza": "Analiza zdjęć",
                   "plan": "Tworzenie propozycji", "wykonanie": "Porządkowanie plików",
                   "przychodzace": "Folder przychodzący", "aktualizacja": "Aktualizacja",
                   "usuwanie": "Usuwanie odłożonych plików", "kopia": "Kopia zapasowa",
                   "sprawdzanie": "Sprawdzanie plików"}

    def _biezace(self, skan: dict, dup: dict, zad: dict) -> dict | None:
        """Jedno trwające zadanie w jednolitej postaci — dla paska postępu u góry okna."""
        if skan["trwa"]:
            nazwa, z = "skan", {"etap": skan.get("etap") or "", "zrobione": skan.get("zrobione", 0),
                                "wszystkie": skan.get("wszystkie", 0), "plik": skan.get("folder", ""),
                                "czeka": skan.get("czeka"), "opis": skan.get("komunikat", "")}
        elif dup["trwa"]:
            nazwa, z = "dup", dup
        else:
            nazwa = next((n for n, v in zad.items() if v["trwa"]), None)
            if nazwa is None:
                return None
            z = zad[nazwa]
        w = {"nazwa": nazwa, "tytul": self.NAZWY_ZADAN.get(nazwa, nazwa)}
        for k in ("etap", "zrobione", "wszystkie", "bajty", "bajty_razem", "plik", "czeka", "opis"):
            if z.get(k):
                w[k] = z[k]
        t = self.tempa.get(nazwa)
        if t:
            w.update(t.wynik())
        return w

    def _tempo(self, nazwa: str, z: dict) -> None:
        """Zapisz próbkę postępu (pod blokadą) — z niej liczymy prędkość i czas do końca."""
        t = self.tempa.get(nazwa)
        if t is None:
            return
        klucz = (z.get("etap"), z.get("wszystkie"), z.get("bajty_razem"))
        if getattr(t, "klucz", None) != klucz:  # nowy etap — liczymy tempo od nowa
            t.probki.clear()
            t.klucz = klucz
        if z.get("bajty_razem"):
            u = min(1.0, (z.get("bajty") or 0) / z["bajty_razem"])
        elif z.get("wszystkie"):
            u = min(1.0, (z.get("zrobione") or 0) / z["wszystkie"])
        else:
            return
        t.dodaj(u, z.get("zrobione") or 0, z.get("bajty") or 0)

    def _zajety(self) -> bool:  # wywoływać pod blokadą
        return self.skan["trwa"] or self.dup["trwa"] or any(z["trwa"] for z in self.zad.values())

    def zajety(self) -> bool:
        with self.blokada:
            return self._zajety()

    def uruchom(self, nazwa: str, funkcja) -> str | None:
        """Zadanie w tle: funkcja(db, postep, przerwij) -> komunikat."""
        with self.blokada:
            if self._zajety():
                return "Poczekaj, aż skończy się bieżące zadanie."
            self.zad[nazwa] = {**self._pusty(), "trwa": True, "etap": "przygotowanie"}
            self.tempa[nazwa] = stabilnosc.Tempo()
        self.przerwij.clear()

        def praca():
            db = self.db()

            def postep(etap, zrobione, wszystkie, bajty, **dod):
                with self.blokada:
                    z = self.zad[nazwa]
                    if etap != z.get("etap"):
                        z.pop("bajty_razem", None)
                        z.pop("plik", None)
                    z.update(etap=etap, zrobione=zrobione, wszystkie=wszystkie, bajty=bajty, **dod)
                    self._tempo(nazwa, z)

            def czeka(tekst):
                with self.blokada:
                    self.zad[nazwa]["czeka"] = tekst
            postep.czeka = czeka
            try:
                with stabilnosc.Czuwanie():
                    komunikat, blad = funkcja(db, postep, self.przerwij), ""
            except skaner.Przerwano:
                komunikat, blad = "Przerwano. Postęp zapisany — możesz dokończyć później.", ""
            except Exception as e:
                LOG.exception("Zadanie „%s” nie powiodło się", nazwa)
                komunikat, blad = "Nie powiodło się.", f"{e}" if isinstance(e, (OSError, ValueError)) else \
                    f"{type(e).__name__}: {e}"
            finally:
                db.close()
            with self.blokada:
                self.zad[nazwa].update(trwa=False, komunikat=komunikat, blad=blad)
                self.wersja_danych += 1
            self.dziennik(nazwa, komunikat + (" " + blad if blad else ""))
            LOG.info("Zadanie „%s”: %s %s", nazwa, komunikat, blad)
            if nazwa in ("wykonanie", "cofanie", "przychodzace", "usuwanie"):
                self.przegladarka.zglos_zmiany()  # pliki zmieniły miejsce — Przeglądarka odświeży się sama
            if nazwa == "wykonanie" and not blad:
                ust = aktualizacje._ustawienia(self.katalog)
                if (ust.get("kopia") or {}).get("auto"):  # nowe zdjęcia w bibliotece — od razu do kopii
                    t = threading.Timer(3, lambda: self.zajety() or self.kopia_start())
                    t.daemon = True
                    t.start()

        threading.Thread(target=praca, daemon=True).start()
        return None

    # --- skan w tle ----------------------------------------------------
    def rozpocznij_skan(self, szybko: bool = False) -> str | None:
        foldery = [z["sciezka"] for z in self.ustawienia["zrodla"]]
        cel = self.ustawienia["cel"]
        if not foldery:
            return "Najpierw wybierz folder do uporządkowania."
        brak = [f for f in foldery if not os.path.isdir(f)]
        if brak:
            return "Nie mogę otworzyć folderu: " + ", ".join(brak)
        # miejsce docelowe też skanujemy (o ile już istnieje i nie leży w źródle) — nowy folder powstanie przy porządkowaniu
        if cel and os.path.isdir(cel) and not any(dyski.zawiera(z, cel) for z in foldery):
            foldery.append(cel)
        with self.blokada:
            if self._zajety():
                return "Poczekaj, aż skończy się bieżące zadanie."
            self.skan = {"trwa": True, "przejrzano": 0, "wszystkie": 0, "etap": "sprawdzanie folderów" if szybko else "liczenie plików",
                         "folder": "", "komunikat": "Rozpoczynam…", "blad": "", "szybko": bool(szybko)}
            self.tempa["skan"] = stabilnosc.Tempo()
        self.przerwij.clear()
        threading.Thread(target=self._skanuj, args=(foldery, szybko), daemon=True).start()
        return None

    def _skanuj(self, foldery: list[str], szybko: bool = False) -> None:
        db = skaner.otworz_baze(self.baza)
        razem = 0

        def czeka(tekst):
            with self.blokada:
                self.skan["czeka"] = tekst
        straznik = stabilnosc.Straznik(foldery, self.przerwij, czeka)
        nieczytelne: list[str] = []
        szybko_pelny = nowe_pliki = 0
        try:
            with stabilnosc.Czuwanie():
                for i, folder in enumerate(foldery, 1):
                    def postep(n, gdzie, wszystkie=0, etap="", _i=i, _baza=razem):
                        with self.blokada:
                            if etap == "liczenie plików":  # przejrzano = wszystkie znalezione pliki
                                self.skan.update(przejrzano=_baza + n)
                            self.skan.update(zrobione=n, wszystkie=wszystkie, folder=gdzie, etap=etap,
                                             komunikat=f"Folder {_i} z {len(foldery)}")
                            self._tempo("skan", {"etap": (etap, _i), "zrobione": n, "wszystkie": wszystkie})
                    w = skaner.skanuj(folder, db, postep=postep, przerwij=self.przerwij, straznik=straznik, szybko=szybko)
                    if w.get("szybko_niemozliwe"):   # pierwszy raz po aktualizacji: brak zapisanych dat folderów — pełny skan
                        szybko_pelny += 1
                        w = skaner.skanuj(folder, db, postep=postep, przerwij=self.przerwij, straznik=straznik)
                    razem += w["wszystkie"]
                    nowe_pliki += w.get("nowe_lub_zmienione", 0)
                    with self.blokada:
                        self.skan["przejrzano"] = razem
                    nieczytelne += w.get("nieczytelne") or []
            # foldery odznaczone od poprzedniego skanu: ich pliki znikają z listy projektu (decyzje zostają
            # zapamiętane — po ponownym zaznaczeniu folderu wrócą)
            wybrane = [os.path.abspath(f) for f in foldery]  # tak zapisuje je skaner
            stare = [r[0] for r in db.execute(
                f"SELECT DISTINCT korzen FROM pliki WHERE korzen NOT IN ({','.join('?' * len(wybrane))})", wybrane)]
            usuniete = 0
            for k in stare:
                usuniete += db.execute("DELETE FROM pliki WHERE korzen = ?", (k,)).rowcount
            db.commit()
            komunikat, blad = f"Gotowe — przejrzano {razem} plików.", ""
            if szybko and not szybko_pelny:
                komunikat = f"Gotowe — dograno {nowe_pliki} nowych lub zmienionych plików (sprawdzono tylko foldery, w których coś się zmieniło)."
            elif szybko:
                komunikat += " (Pierwszy raz po aktualizacji — pełny skan; kolejne „Dograj nowe” będą już szybkie.)"
            if usuniete:
                komunikat += (f" Z listy zniknęło {usuniete} plików z folderów, których już nie wybrano "
                              f"({', '.join(stare[:3])}{'…' if len(stare) > 3 else ''}).")
                LOG.info("Usunięto z projektu %s plików z niewybranych folderów: %s", usuniete, stare)
            if nieczytelne:
                komunikat += (f" Nie udało się otworzyć {len(nieczytelne)} folderów (np. {nieczytelne[0]}) — "
                              "ich wcześniejsze wyniki zostały zachowane.")
                LOG.warning("Nieczytelne foldery przy skanie: %s", nieczytelne[:50])
        except skaner.Przerwano:
            komunikat, blad = "Przerwano. Postęp zapisany — kolejny skan dokończy resztę.", ""
        except Exception as e:  # pokaż błąd w oknie zamiast cichej awarii
            LOG.exception("Skan nie powiódł się")
            komunikat, blad = "Skan nie powiódł się.", f"{type(e).__name__}: {e}"
        finally:
            db.close()
        with self.blokada:
            self.skan.update(trwa=False, komunikat=komunikat, blad=blad)
            self.wersja_danych += 1
        self.dziennik("skan", komunikat + (" " + blad if blad else ""))
        nastepny, self._po_skanie = getattr(self, "_po_skanie", None), None
        if nastepny == "plan" and not blad and not komunikat.startswith("Przerwano"):
            w = self.generuj_plan(odswiez=False)   # „Utwórz propozycję” zaczęło od skanu zmian — teraz propozycja
            if w:
                LOG.info("Propozycja po skanie: %s", w)

    # --- duplikaty w tle --------------------------------------------------
    def szukaj_duplikatow(self) -> str | None:
        if not self.ma_wyniki():
            return "Najpierw zeskanuj foldery."
        with self.blokada:
            if self._zajety():
                return "Poczekaj, aż skończy się bieżące zadanie."
            self.dup = {"trwa": True, "etap": "przygotowanie", "zrobione": 0, "wszystkie": 0, "bajty": 0,
                        "bajty_razem": 0, "komunikat": "", "blad": ""}
            self.tempa["dup"] = stabilnosc.Tempo()
        self.przerwij.clear()
        threading.Thread(target=self._duplikaty, daemon=True).start()
        return None

    def _duplikaty(self) -> None:
        db = self.db()

        def postep(etap, zrobione, wszystkie, bajty, **dod):
            with self.blokada:
                self.dup.update(etap=etap, zrobione=zrobione, wszystkie=wszystkie, bajty=bajty, **dod)
                self._tempo("dup", self.dup)

        def czeka(tekst):
            with self.blokada:
                self.dup["czeka"] = tekst
        postep.czeka = czeka
        try:
            with stabilnosc.Czuwanie():
                w = duplikaty.szukaj(db, postep=postep, przerwij=self.przerwij)
            komunikat = (f"Znaleziono {w['nadmiar']} zbędnych kopii ({raport.rozmiar_txt(w['bajty'])})."
                         if w["nadmiar"] else "Nie znaleziono duplikatów.")
            komunikat, blad = komunikat + (f" Uwaga: {w['problemy']}." if w.get("problemy") else ""), ""
        except skaner.Przerwano:
            komunikat, blad = ("Przerwano. Sprawdzone pliki są zapamiętane — wznowienie zacznie od miejsca przerwania. "
                               "Największe pliki (filmy, archiwa) są sprawdzane na końcu, więc dalsza część "
                               "idzie wolniej w liczbie plików; przerwany duży plik sprawdzany jest od początku."), ""
        except Exception as e:
            LOG.exception("Wyszukiwanie duplikatów nie powiodło się")
            komunikat, blad = "Wyszukiwanie nie powiodło się.", f"{type(e).__name__}: {e}"
        finally:
            db.close()
        with self.blokada:
            self.dup.update(trwa=False, komunikat=komunikat, blad=blad)
            self.wersja_danych += 1
        self.dziennik("duplikaty", komunikat + (" " + blad if blad else ""))

    def grupy(self, rodzaj: str | None, od: int, ile: int) -> dict:
        db = self.db()
        try:
            cele = {os.path.abspath(self.ustawienia["cel"])} if self.ustawienia["cel"] else set()
            grupy = duplikaty.grupy(db, rodzaj or None, od, ile, cele)
            kat = kategorie.kategorie_plikow(db, [f["id"] for g in grupy for f in g["pliki"]])
            for g in grupy:
                g["kat"] = next((kat[f["id"]] for f in g["pliki"] if f["id"] in kat), None)
            return {"grupy": grupy, "podsumowanie": duplikaty.podsumowanie(db),
                    "przejrzane": duplikaty.ile_przejrzanych(db, "dup")}
        finally:
            db.close()

    def przenies_duplikaty(self, decyzje: list) -> dict:
        if self.zajety():
            return {"blad": "Poczekaj, aż skończy się bieżące zadanie."}
        db = self.db()
        try:
            return duplikaty.przenies(db, decyzje)
        finally:
            db.close()
            self.przegladarka.zglos_zmiany()

    def cofnij(self) -> dict:
        if self.zajety():
            return {"blad": "Poczekaj, aż skończy się bieżące zadanie."}
        db = self.db()
        try:
            return duplikaty.cofnij(db)
        finally:
            db.close()
            self.przegladarka.zglos_zmiany()

    # --- miniatury: pamięć na dysku (<dane>/miniatury, do 1,5 GB) + przygotowywanie z wyprzedzeniem ---------------
    # Przez sieć (My Cloud) każda miniatura to odczyt z dysku sieciowego — robimy ją raz, a listę (duplikaty,
    # podobne, dokumenty) przygotowujemy w tle, zanim okno poprosi o kolejne obrazki.
    MAKS_PAMIEC_MIN = 1_500_000_000

    def _plik_miniatury(self, sciezka: str, rozmiar, mtime, srednia: bool) -> Path:
        import hashlib
        k = hashlib.sha1(f"{sciezka}|{rozmiar}|{mtime}|{'s' if srednia else 'm'}".encode()).hexdigest()
        return Path(self.katalog) / "miniatury" / k[:2] / f"{k}.jpg"

    def _wiersz_zdjecia(self, id_: int):
        # Tylko odczyt: miniatura idzie równolegle przy każdym zdjęciu, więc nie uruchamiamy tu przygotowania
        # tabel (zapis pod blokadą skanu dawał „database is locked” i puste miniatury w Podróżach).
        db = skaner.otworz_baze(self.baza)
        try:
            r = db.execute("SELECT sciezka, rozmiar, mtime FROM pliki WHERE rowid=? AND rodzaj='zdjecie'", (id_,)).fetchone()
            if not r:  # plik z planu, którego nie ma już w skanie (np. w miejscu docelowym)
                try:
                    r = db.execute("SELECT sciezka, rozmiar, NULL mtime FROM plan WHERE plik_id=? AND rodzaj='zdjecie'",
                                   (id_,)).fetchone()
                except sqlite3.OperationalError:   # tabeli planu jeszcze nie ma
                    r = None
        finally:
            db.close()
        return r

    def miniatura(self, id_: int, srednia: bool = False, wiersz=None) -> bytes | None:
        klucz = ("s", id_) if srednia else id_
        if klucz in self.miniatury:
            return self.miniatury[klucz]
        r = wiersz or self._wiersz_zdjecia(id_)
        if not r:
            return None
        plik = self._plik_miniatury(r["sciezka"], r["rozmiar"], r["mtime"], srednia)
        try:
            dane = plik.read_bytes()
        except OSError:
            dane = None
        if dane is None:
            try:
                import io
                if srednia:  # do porównywania podobnych — wyraźniejsza niż miniatura z EXIF
                    im, _ = analiza.miniatura(r["sciezka"], min_bok=200)
                    im.thumbnail((600, 600))
                else:
                    im, _ = analiza.miniatura(r["sciezka"], min_bok=150)
                    im.thumbnail((260, 260))
                buf = io.BytesIO()
                im.save(buf, "JPEG", quality=82)
                dane = buf.getvalue()
            except Exception:
                return None
            try:
                plik.parent.mkdir(parents=True, exist_ok=True)
                tmp = plik.with_suffix(".tmp")
                tmp.write_bytes(dane)
                os.replace(tmp, plik)
                self._nowych_min = getattr(self, "_nowych_min", 0) + 1
                if self._nowych_min % 2000 == 0:
                    threading.Thread(target=self._przytnij_miniatury, daemon=True).start()
            except OSError:
                pass
        if len(self.miniatury) > 600:
            self.miniatury.clear()
        self.miniatury[klucz] = dane
        return dane

    def _przytnij_miniatury(self) -> None:
        try:
            pliki = [(p.stat().st_atime, p.stat().st_size, p) for p in (Path(self.katalog) / "miniatury").rglob("*.jpg")]
        except OSError:
            return
        razem = sum(r for _, r, _ in pliki)
        for _, r, p in sorted(pliki):
            if razem <= self.MAKS_PAMIEC_MIN * 0.8:
                break
            try:
                p.unlink()
                razem -= r
            except OSError:
                pass

    def przygotuj_miniatury(self, ids, srednia: bool = False) -> None:
        """Miniatury listy w tle (3 wątki, najpierw te z góry listy) — okno dostaje je potem od razu."""
        with self.blokada:
            if not hasattr(self, "_kolejka_min"):
                import collections
                self._kolejka_min, self._w_kolejce, self._watki_min = collections.deque(), set(), 0
            nowe = [(int(i), srednia) for i in ids if (int(i), srednia) not in self._w_kolejce]
            self._kolejka_min.extendleft(reversed(nowe))  # najnowsza lista ma pierwszeństwo
            self._w_kolejce.update(nowe)
            while len(self._kolejka_min) > 3000:  # stare, nieobejrzane — porzucamy
                self._w_kolejce.discard(self._kolejka_min.pop())
            uruchom = min(3 - self._watki_min, len(self._kolejka_min))
            self._watki_min += max(0, uruchom)
        for _ in range(max(0, uruchom)):
            threading.Thread(target=self._watek_miniatur, daemon=True, name="miniatury").start()

    def _watek_miniatur(self) -> None:
        while True:
            with self.blokada:
                if not self._kolejka_min:
                    self._watki_min -= 1
                    return
                id_, srednia = self._kolejka_min.popleft()
                self._w_kolejce.discard((id_, srednia))
            if self._zajety():  # trwa skan / porządkowanie — dysk jest potrzebny zadaniu
                time.sleep(0.5)
            try:
                self.miniatura(id_, srednia)
            except Exception:
                pass

    def sciezka_filmu(self, id_: int) -> str | None:
        db = self.db()
        try:
            r = db.execute("SELECT sciezka FROM pliki WHERE rowid=? AND rodzaj='film'", (id_,)).fetchone() or \
                db.execute("SELECT sciezka FROM plan WHERE plik_id=? AND rodzaj='film'", (id_,)).fetchone()
        finally:
            db.close()
        return r["sciezka"] if r else None

    def miniatura_filmu(self, id_: int) -> bytes | None:
        """Klatka filmu (ffmpeg — każdy format), zapamiętana na dysku: <dane>/miniatury_filmow/."""
        import hashlib
        sc = self.sciezka_filmu(id_)
        if not sc:
            return None
        try:
            st = os.stat(sc)
        except OSError:
            return None
        k = hashlib.sha1(f"{sc}|{st.st_size}|{st.st_mtime}".encode()).hexdigest()
        plik = Path(self.katalog) / "miniatury_filmow" / f"{k}.jpg"
        try:
            return plik.read_bytes()
        except OSError:
            pass
        jpeg = filmy.klatka(sc, 480)
        if jpeg:
            try:
                plik.parent.mkdir(exist_ok=True)
                plik.write_bytes(jpeg)
            except OSError:
                pass
        return jpeg

    def podglad(self, id_: int) -> bytes | None:
        """Duży podgląd zdjęcia (np. do porównania podobnych) — bez zapamiętywania."""
        db = self.db()
        try:
            r = db.execute("SELECT sciezka FROM pliki WHERE rowid=? AND rodzaj='zdjecie'", (id_,)).fetchone()
        finally:
            db.close()
        if not r:
            return None
        try:
            import io
            im = analiza._obraz_do_tekstu(r["sciezka"], bok=1400)
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=85)
            return buf.getvalue()
        except Exception:
            LOG.info("Brak podglądu dla %s", r["sciezka"], exc_info=True)
            return None

    # --- zadania: analiza, plan, wykonanie ---------------------------------------
    def analizuj(self) -> str | None:
        if not self.ma_wyniki():
            return "Najpierw zeskanuj foldery."

        def f(db, postep, przerwij):
            w = analiza.analizuj(db, postep=postep, przerwij=przerwij)
            return (f"Przeanalizowano {w['przeanalizowane']} zdjęć: możliwych dokumentów {w['dokumenty']}, "
                    f"grup podobnych {w['podobne_grupy']}.")
        return self.uruchom("analiza", f)

    SKAN_SWIEZY_S = 30 * 60   # starszy skan → „Utwórz propozycję” najpierw sam skanuje zmiany

    def _ostatni_skan(self) -> float | None:
        try:
            db = skaner.otworz_baze(self.baza)
            try:
                return db.execute("SELECT MAX(koniec) FROM skany").fetchone()[0]
            finally:
                db.close()
        except sqlite3.Error:
            return None

    def generuj_plan(self, odswiez: bool = True) -> str | None:
        if not self.ustawienia["cel"]:
            return "Najpierw wybierz miejsce docelowe („Dokąd?”)."
        kon = self._ostatni_skan() if self.ma_wyniki() else None
        if odswiez and (kon is None or time.time() - kon > self.SKAN_SWIEZY_S or getattr(self, "_po_cofnieciu", False)):
            # propozycja liczy się ze skanu, nie z dysku — stary skan nie zna nowych plików (np. z telefonu),
            # więc najpierw szybki skan zmian (czytane są tylko nowe/zmienione pliki), a po nim sama propozycja
            blad = self.rozpocznij_skan(szybko=kon is not None)   # ⚡ przy istniejącym skanie tylko zmienione foldery
            if blad:
                return blad
            self._po_skanie = "plan"
            self._po_cofnieciu = False
            return None
        if not self.ma_wyniki():
            return "Najpierw zeskanuj foldery."
        zrodla, cel = list(self.ustawienia["zrodla"]), self.ustawienia["cel"]

        def f(db, postep, przerwij):
            wyprawy = podroze.wyprawy_do_planu(self.katalog) if self.projekt.get("nazwy_wypraw", True) else []
            w = planista.generuj(db, zrodla, cel, postep=postep, przerwij=przerwij, wyprawy=wyprawy,
                                 dom=(self.projekt.get("dom") or "").strip() or None, wlasne=reguly.wczytaj(self.katalog))   # miejscowość z projektu
            k = f"Propozycja gotowa: {w['kopiuj'] + w['przenies']} plików do uporządkowania."
            if not w["kopiuj"] + w["przenies"]:   # częsta pułapka: plan liczy się z OSTATNIEGO skanu, nie z dysku
                kon = db.execute("SELECT MAX(koniec) FROM skany").fetchone()[0]
                kiedy = time.strftime("%d.%m.%Y %H:%M", time.localtime(kon)) if kon else "nigdy"
                k += (f" Propozycja powstaje z ostatniego skanu ({kiedy}) — wszystko, co wtedy znalazłem, jest już "
                      "w bibliotece. Nowe pliki (np. z telefonu) pojawią się po ponownym „Skanuj”.")
            return k
        return self.uruchom("plan", f)

    def wykonaj(self, usun_puste: bool, usun_oryginaly: bool = True, folder: str | None = None) -> str | None:
        folder_proj = self.projekty.baza(self.pid).parent

        def f(db, postep, przerwij):
            with projekty.blokada_plikow(folder_proj):   # nie równolegle z automatem z Harmonogramu
                w = wykonawca.wykonaj(db, postep=postep, przerwij=przerwij, usun_puste=usun_puste,
                                      usun_oryginaly=usun_oryginaly, folder=folder)
            k = (f"Próba — folder „{folder}”: " if folder else "") + \
                f"Gotowe: {w['zrobione']} plików ({raport.rozmiar_txt(w['bajty'])})."
            if w["bledy"]:
                k += f" Błędy: {w['bledy']} — szczegóły w drzewie (czerwone)."
            if w["usuniete_foldery"]:
                k += f" Usunięto pustych folderów: {w['usuniete_foldery']}."
            return k
        return self.uruchom("wykonanie", f)

    def historia(self) -> dict:
        """↶ Historia operacji projektu: porządkowania i odłożenia (duplikaty, podobne, śmieci, usunięte)."""
        def f(db):
            wpisy = [{**r, "rodzaj": "porzadkowanie"} for r in wykonawca.historia(db)]
            wpisy += [{**r, "rodzaj": "odlozenie"} for r in duplikaty.historia(db)]
            return sorted(wpisy, key=lambda r: -(r["czas"] or 0))[:60]
        return {"wpisy": self.z_db(f)}

    def cofnij_z_historii(self, rodzaj: str, partia: int) -> dict:
        if rodzaj == "porzadkowanie":
            blad = self.cofnij_wykonanie(partia)
            return {"blad": blad} if blad else {"ok": True, "w_tle": True}
        if rodzaj == "odlozenie":
            if self.zajety():
                return {"blad": "Poczekaj, aż skończy się bieżące zadanie."}
            self._po_cofnieciu = True   # propozycja ma najpierw zobaczyć przywrócone pliki
            db = self.db()
            try:
                w = duplikaty.cofnij(db, partia)
            finally:
                db.close()
                self.przegladarka.zglos_zmiany()
            with self.blokada:
                self.wersja_danych += 1
            return w
        return {"blad": "Nieznana operacja."}

    def cofnij_wykonanie(self, partia: int | None = None) -> str | None:
        folder_proj = self.projekty.baza(self.pid).parent

        def f(db, postep, przerwij):
            with projekty.blokada_plikow(folder_proj):
                self._po_cofnieciu = True   # przywróconych plików nie ma w ostatnim skanie (także po przerwaniu)
                w = wykonawca.cofnij(db, postep=postep, przerwij=przerwij, partia=partia)
            k = f"Cofnięto {w['cofniete']} plików. Nowa propozycja sama przeskanuje foldery."
            if w["bledy"]:
                k += " Problemy: " + "; ".join(w["bledy"][:5])
            return k
        return self.uruchom("wykonanie", f)

    def przychodzace_zadanie(self, co: str) -> str | None:
        pid = self.pid

        def f(db, postep, przerwij):
            if co == "sprawdz":
                w = przychodzace.sprawdz(self.projekty, pid, postep=postep, przerwij=przerwij)
                return (f"Nowe pliki: {w['przenies']} do przeniesienia" +
                        (f", {w['pominiete']} zostaje do ręcznego przejrzenia" if w["pominiete"] else "") + ".")
            if co == "wykonaj":
                w = przychodzace.wykonaj(self.projekty, pid, postep=postep, przerwij=przerwij)
                return f"Przeniesiono do biblioteki {w['zrobione']} plików" + (
                    f", błędy: {w['bledy']}." if w["bledy"] else ".")
            w = przychodzace.cofnij(self.projekty, pid, postep=postep, przerwij=przerwij)
            return f"Cofnięto {w['cofniete']} plików." + (" Problemy: " + "; ".join(w["bledy"][:3]) if w["bledy"] else "")
        return self.uruchom("przychodzace", f)

    # --- raport diagnostyczny ----------------------------------------------------
    def raport_diagnostyczny(self) -> str:
        w = ["=== Raport Katalogatora ===", f"Wersja: {__version__}"]
        w += [f"{k}: {v}" for k, v in logi.system().items()]
        w += [f"Katalog danych: {self.katalog}", f"Dziennik błędów: {logi.plik()}", "",
              "=== Projekt ===", f"Nazwa: {self.projekt.get('nazwa')} ({self.pid})",
              "Źródła: " + "; ".join(f"{z['sciezka']} [{z['tryb']}]" for z in self.ustawienia["zrodla"]),
              f"Miejsce docelowe: {self.ustawienia['cel']}",
              "Foldery przychodzące: " + "; ".join(self.projekt.get("przychodzace") or []),
              f"Harmonogram: {self.projekt.get('harmonogram') or 'wyłączony'}", ""]
        try:
            wt = zapytania_w_toku()
            w += ["=== Okno czeka na (dłużej niż 2 s) ==="] + (wt or ["nic — wszystkie zapytania szybkie"])
            w += [f"Podsumowania: {'liczę' if self._licze_podsumowania.locked() else 'gotowe'} · "
                  f"przeglądarka: {'skanuje' if self.przegladarka.stan.get('trwa') else 'spokój'}",
                  f"Program działa od {round((time.time() - START) / 60, 1)} min · pliki wypraw: {zdjecia_wypraw.stan_sprawdzania()} · "
                  f"autorzy zdjęć: {'liczę' if autorzy._stan['trwa'] else 'gotowe'} · wyprawy: {'sprawdzam' if self._samo.locked() else 'spokój'}"]
            t = twarze.stan(self.przegladarka.galeria.baza)
            w += [f"Osoby (silnik {twarze.SILNIK}, model {'pobrany' if twarze.model_pobrany() else 'niepobrany'}): {'TRWA · ' if t.get('trwa') else ''}{t.get('komunikat') or 'spokój'} "
                  f"{t.get('zrobione') or 0} z {t.get('wszystkie') or 0} zdjęć, twarzy {t.get('twarzy') or 0} {t.get('blad') or ''}".rstrip()] if t.get("trwa") or t.get("blad") else [
                  f"Osoby (silnik {twarze.SILNIK}): {twarze.podsumowanie(self.przegladarka.galeria)}"]
            w.append("")
            st = self.stan()
            w.append("=== Stan ===")
            for k in ("skan", "dup"):  # „trwa” — żeby „Folder 2 z 2” nie wyglądał na zawieszony stan
                w.append(f"{k}: {'TRWA · ' if st[k].get('trwa') else ''}{st[k].get('komunikat') or ''} {st[k].get('blad') or ''}".rstrip())
            for k, z in st["zad"].items():
                if z.get("komunikat") or z.get("blad"):
                    w.append(f"{k}: {z.get('komunikat')} {z.get('blad')}")
            for k in ("plan", "analiza", "duplikaty", "przychodzace"):
                if st.get(k):
                    krotko = {a: b for a, b in st[k].items() if not isinstance(b, (list, dict))}
                    w.append(f"{k}: {krotko}")
            db = self.db()
            try:
                w.append("Pliki wg rodzaju: " + ", ".join(
                    f"{r[0]} {r[1]}" for r in db.execute("SELECT rodzaj, COUNT(*) FROM pliki GROUP BY rodzaj")))
                bledy = db.execute("SELECT wzgledna, blad FROM pliki WHERE blad IS NOT NULL LIMIT 15").fetchall()
                n_bledow = db.execute("SELECT COUNT(*) FROM pliki WHERE blad IS NOT NULL").fetchone()[0]
                if n_bledow:
                    w += ["", f"=== Pliki z nieczytelnymi metadanymi ({n_bledow}) ==="]
                    w += [f"{r[0]}: {r[1]}" for r in bledy]
                bl_wyk = db.execute("SELECT sciezka, wynik FROM plan WHERE wynik LIKE 'blad%' LIMIT 15").fetchall()
                if bl_wyk:
                    w += ["", "=== Błędy porządkowania ==="] + [f"{r[0]}: {r[1]}" for r in bl_wyk]
                w += ["", "=== Dziennik prac (ostatnie) ==="]
                w += [time.strftime("%Y-%m-%d %H:%M", time.localtime(x["czas"])) + f"  [{x['typ']}] {x['opis']}"
                      for x in projekty.dziennik(db, 20)]
            finally:
                db.close()
        except Exception as e:
            w.append(f"(nie udało się zebrać stanu: {type(e).__name__}: {e})")
        w += ["", "=== Dziennik błędów (ostatnie linie) ===", logi.ogon(300, zwin=True) or "(pusty)"]
        return "\n".join(w)

    def zapisz_raport(self, opis: str = "") -> Path:
        folder = next((p for p in (Path.home() / "Downloads", Path.home() / "Pobrane", Path.home() / "Desktop")
                       if p.is_dir()), self.katalog)
        plik = folder / f"Katalogator-raport-{time.strftime('%Y%m%d-%H%M%S')}.txt"
        tekst = self.raport_diagnostyczny()
        if opis.strip():
            tekst = "=== Opis problemu ===\n" + opis.strip() + "\n\n" + tekst
        plik.write_text(tekst, encoding="utf-8")
        if sys.platform == "win32":
            subprocess.Popen(["explorer", "/select,", str(plik)])
        LOG.info("Zapisano raport diagnostyczny: %s", plik)
        return plik

    def url_zgloszenia(self, opis_uzytkownika: str = "") -> str:
        from urllib.parse import quote
        bledy = [l for l in logi.ogon(400).splitlines() if " ERROR " in l or " CRITICAL" in l or "Traceback" in l
                 or l.startswith(("  ", "\t")) or "Error" in l]
        tresc = (f"**Opis problemu:**\n{opis_uzytkownika or '(opisz, co robiłeś i co poszło nie tak)'}\n\n"
                 f"**Wersja:** {__version__}\n**System:** {logi.system()['system']}\n\n"
                 "**Ostatnie błędy z dziennika:**\n```\n" + "\n".join(bledy[-60:])[-4500:] + "\n```\n\n"
                 "_Pełny raport zapisz przyciskiem „Zapisz plik” w programie i dołącz tutaj (przeciągnij plik)._")
        tytul = "Problem: " + (opis_uzytkownika.splitlines()[0][:80] if opis_uzytkownika else "Katalogator " + __version__)
        return (f"https://github.com/{aktualizacje.REPO}/issues/new?title={quote(tytul)}&body={quote(tresc)}"
                )[:7800]

    def zainstaluj_aktualizacje(self, url: str, zamknij) -> str | None:
        def f(db, postep, przerwij):
            aktualizacje.pobierz_i_uruchom(url, postep=postep, przerwij=przerwij)
            threading.Timer(3, zamknij).start()  # zwolnij plik programu dla instalatora
            # program bez okna zostaje przy życiu, gdy działa serwer telefonu / most — a instalator nie podmieni
            # Katalogator.exe, dopóki proces żyje („DeleteFile; kod 5, odmowa dostępu”): jeśli łagodne zamknięcie
            # nie wystarczy, kończymy proces twardo
            t = threading.Timer(10, lambda: os._exit(0))
            t.daemon = True
            t.start()
            return "Uruchomiono instalator nowej wersji — Katalogator zaraz się zamknie."
        return self.uruchom("aktualizacja", f)

    def z_db(self, funkcja, *a, **kw):
        db = self.db()
        try:
            return funkcja(db, *a, **kw)
        finally:
            db.close()

    def raport_html(self) -> str:
        # duża biblioteka (~90 tys. plików): zbieranie trwa kilkanaście sekund, a okno pyta o raport kilka razy
        # naraz przy starcie — liczymy raz i pamiętamy do następnej zmiany danych (albo zmiany projektu)
        with self._raport_blok:
            klucz = (self.pid, self.wersja_danych)
            if getattr(self, "_raport", (None,))[0] == klucz:
                return self._raport[1]
            db = skaner.otworz_baze(self.baza)
            try:
                html = raport.html_raport(raport.zbierz(db))
            finally:
                db.close()
            self._raport = (klucz, html)
            return html


def _handler(stan: Stan, token: str, zamknij):
    token_podroze = secrets.token_urlsafe(24)   # ciasteczko Podróży: osobny token, tylko do /podroze/

    class H(BaseHTTPRequestHandler):
        server_version = "Katalogator"

        def log_message(self, *a):  # bez wypisywania do konsoli (aplikacja okienkowa)
            pass

        def _ok_token(self, q) -> bool:
            return secrets.compare_digest(self.headers.get("X-Token") or q.get("t", [""])[0], token)

        def _wyslij(self, tresc, typ="application/json; charset=utf-8", kod=HTTPStatus.OK, dodatkowe=None):
            if not isinstance(tresc, (bytes, str)):
                tresc = json.dumps(tresc, ensure_ascii=False)
            dane = tresc.encode("utf-8") if isinstance(tresc, str) else tresc
            if self.command == "POST":
                stan.zmiana()  # po wykonaniu operacji, przed odpowiedzią — odśwież podsumowania
            self.send_response(kod)
            self.send_header("Content-Type", typ)
            self.send_header("Content-Length", str(len(dane)))
            for n, v in {"Cache-Control": "no-store", **(dodatkowe or {})}.items():
                self.send_header(n, v)
            self.end_headers()
            self.wfile.write(dane)

        def _podroze_dostep(self, q) -> bool:
            """Token w adresie / nagłówku albo ciasteczko ustawione przy otwarciu strony Podróży (obrazy i skrypty
            aplikacji nie mogą wysyłać własnych nagłówków)."""
            try:
                if self._ok_token(q):
                    return True
                c = http.cookies.SimpleCookie(self.headers.get("Cookie") or "")
                return "kat_podroze" in c and secrets.compare_digest(c["kat_podroze"].value, token_podroze)
            except (TypeError, http.cookies.CookieError):
                return False

        def _podroze_get(self, u, q):
            if u.path == "/podroze":  # względne adresy aplikacji wymagają ukośnika na końcu
                self.send_response(HTTPStatus.FOUND)
                self.send_header("Location", "/podroze/" + (("?" + u.query) if u.query else ""))
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if not self._podroze_dostep(q):
                return self._wyslij("Brak dostępu — otwórz Podróże z okna Katalogatora (zakładka „Podróże”). "
                                    "Po ponownym uruchomieniu programu stary adres przestaje działać.",
                                    "text/plain; charset=utf-8", HTTPStatus.FORBIDDEN)
            rel = unquote(u.path[len("/podroze/"):])
            if rel in ("", "index.html"):
                ciastko = {"Set-Cookie": f"kat_podroze={token_podroze}; Path=/podroze; HttpOnly; SameSite=Strict"}
                return self._wyslij(galeria.z_wersja((podroze.UI_PODROZE / "index.html").read_bytes()), "text/html; charset=utf-8",
                                    dodatkowe=ciastko)
            w = bez_czekania.odpowiedz(self, lambda: podroze.odpowiedz_get(stan.katalog, rel, q, stan.podroze_korzenie(), stan.podroze_szukaj, stan))
            if w[0] == bez_czekania.PUSTY:
                return self._wyslij(*w)
            if w[0] == "plik":
                return podroze.wyslij_plik(self, w[1], w[2], w[3])
            if w[0] == "bajty":
                return self._wyslij(w[1], w[2])
            if w[0] == "json":
                return self._wyslij(w[1], kod=w[2] if len(w) > 2 else HTTPStatus.OK)
            if w[0] == "zabronione":
                return self._wyslij("Zdjęcie spoza biblioteki", "text/plain; charset=utf-8", HTTPStatus.FORBIDDEN)
            return self._wyslij(b"", "text/plain", HTTPStatus.NOT_FOUND)

        def _podroze_post(self, u):
            if u.path == "/podroze/api/reindex":
                # zdjęcia i dane podróży są odświeżane przez Katalogator (Przeglądarka, import) — tu tylko potwierdzenie
                return self._wyslij({"success": True, "message": "Dane podróży wczytane ponownie."})
            return self._wyslij(b"", "text/plain", HTTPStatus.NOT_FOUND)

        def _strumien(self, sciezka: str | None):
            """Wysyła film z obsługą zakresów (Range) — przeglądarka czyta tylko potrzebny fragment."""
            if not sciezka or not os.path.isfile(sciezka):
                return self._wyslij(b"", "text/plain", HTTPStatus.NOT_FOUND)
            rozm = os.path.getsize(sciezka)
            typ = {".mp4": "video/mp4", ".m4v": "video/mp4", ".mov": "video/mp4", ".3gp": "video/3gpp",
                   ".webm": "video/webm", ".mkv": "video/webm"}.get(Path(sciezka).suffix.lower(),
                                                                   "application/octet-stream")
            start, koniec = 0, rozm - 1
            zakres = self.headers.get("Range", "")
            m = __import__("re").match(r"bytes=(\d*)-(\d*)", zakres)
            if m and (m.group(1) or m.group(2)):
                if m.group(1):
                    start = int(m.group(1))
                    koniec = min(int(m.group(2)) if m.group(2) else rozm - 1, rozm - 1)
                else:
                    start = max(0, rozm - int(m.group(2)))
                if start > koniec:
                    self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                    self.send_header("Content-Range", f"bytes */{rozm}")
                    self.end_headers()
                    return None
                self.send_response(HTTPStatus.PARTIAL_CONTENT)
                self.send_header("Content-Range", f"bytes {start}-{koniec}/{rozm}")
            else:
                self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", typ)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(koniec - start + 1))
            self.end_headers()
            try:
                with open(sciezka, "rb") as f:
                    f.seek(start)
                    zostalo = koniec - start + 1
                    while zostalo > 0:
                        k = f.read(min(1 << 20, zostalo))
                        if not k:
                            break
                        self.wfile.write(k)
                        zostalo -= len(k)
            except (ConnectionError, OSError):
                pass  # przeglądarka przerwała pobieranie (np. przewinięcie) — to normalne
            return None

        def _json(self) -> dict:
            dl = int(self.headers.get("Content-Length") or 0)
            try:
                return json.loads(self.rfile.read(dl) or b"{}")
            except ValueError:
                return {}

        def do_GET(self):
            self._bezpiecznie(self._get)

        def do_POST(self):
            self._bezpiecznie(self._post)

        def _bezpiecznie(self, f):
            klucz = threading.get_ident()
            sciezka = urlparse(self.path).path
            W_TOKU[klucz] = (self.command, sciezka, time.time())
            try:
                f()
            except (ConnectionError, BrokenPipeError):
                pass
            except Exception as e:
                LOG.exception("Błąd obsługi %s %s", self.command, urlparse(self.path).path)
                try:
                    self._wyslij({"blad": f"Błąd programu: {type(e).__name__}: {e}. Szczegóły zapisano w dzienniku "
                                          f"— użyj „Zgłoś problem”."}, kod=HTTPStatus.INTERNAL_SERVER_ERROR)
                except Exception:
                    pass
            finally:
                start = W_TOKU.pop(klucz, (0, 0, time.time()))[2]
                if time.time() - start > 8 and not sciezka.startswith(("/plik", "/film", "/api/g/film")):
                    LOG.info("Wolne zapytanie: %s %s — %.1f s", self.command, sciezka, time.time() - start)

        def _get(self):
            u = urlparse(self.path)
            q = parse_qs(u.query)
            if u.path in ("/", "/index.html"):
                if not self._ok_token(q):
                    return self._wyslij("Brak dostępu", "text/plain; charset=utf-8", HTTPStatus.FORBIDDEN)
                try:
                    html = (UI / "index.html").read_bytes()
                except OSError:   # pliki programu zniknęły spod działającego procesu (trwa / nie udała się aktualizacja)
                    LOG.error("Brak plików interfejsu w %s — instalacja niepełna albo trwa aktualizacja", UI)
                    return self._wyslij(
                        "<!doctype html><meta charset=utf-8><title>Katalogator — instalacja niepełna</title>"
                        "<body style='font:16px system-ui;max-width:640px;margin:60px auto;padding:0 20px'>"
                        "<h2>Instalacja Katalogatora jest niepełna</h2>"
                        "<p>Brakuje plików programu — najpewniej trwa albo nie udała się aktualizacja, a ta kopia została uruchomiona "
                        "w trakcie. Twoje dane (projekty, ustawienia) są bezpieczne w osobnym folderze i nie ucierpiały.</p>"
                        "<ol><li>Zamknij Katalogator (Menedżer zadań → Katalogator.exe → Zakończ zadanie).</li>"
                        "<li>Pobierz najnowszy instalator z <a href='https://github.com/mbarczykmb-afk/chmura/releases/latest'>"
                        "github.com/mbarczykmb-afk/chmura/releases</a> i uruchom go jeszcze raz — nadpisze program, dane zostaną.</li></ol>",
                        "text/html; charset=utf-8", HTTPStatus.SERVICE_UNAVAILABLE)
                motyw = aktualizacje._ustawienia(stan.katalog).get("motyw", "dark")
                if motyw in ("dark", "light"):  # od razu właściwy motyw — bez mignięcia przy starcie
                    html = html.replace(b'<html lang="pl">', f'<html lang="pl" data-theme="{motyw}">'.encode(), 1)
                return self._wyslij(galeria.z_wersja(html), "text/html; charset=utf-8")
            if u.path == "/strava-powrot":   # powrót ze strony Stravy: zamiast tokenu okna jednorazowy znak z adresu
                return self._wyslij(slady.odbierz_polaczenie(stan.katalog, {k: v[0] for k, v in q.items()}), "text/html; charset=utf-8")
            if u.path == "/podroze" or u.path.startswith("/podroze/"):
                return self._podroze_get(u, q)
            if not u.path.startswith("/ui/") and not self._ok_token(q):
                return self._wyslij({"blad": "brak dostępu"}, kod=HTTPStatus.FORBIDDEN)
            if not u.path.startswith("/ui/"):
                stan.ostatni_ping = time.time()
            if u.path == "/api/ping":
                return self._wyslij({"ok": True, "wersja": __version__, "zajety": stan.zajety()})
            if u.path == "/api/stan":
                return self._wyslij(stan.stan())
            if u.path == "/raport":
                return self._wyslij(stan.raport_html(), "text/html; charset=utf-8")
            if u.path.startswith("/ui/"):
                p = galeria.plik_ui(u.path)  # także podfoldery (mapa/leaflet.js) — nigdy spoza katalogu ui
                if p and p[1].startswith("text/html"):
                    p = galeria.z_wersja(p[0]), p[1]
                return self._wyslij(*p, dodatkowe={"Cache-Control": galeria.NA_STALE} if q.get("w") == [__version__] else None) if p else \
                    self._wyslij(b"", "text/plain", HTTPStatus.NOT_FOUND)
            if u.path == "/galeria":
                return self._wyslij(galeria.z_wersja((UI / "galeria.html").read_bytes()), "text/html; charset=utf-8")
            if u.path.startswith("/api/g/"):
                w = bez_czekania.odpowiedz(self, lambda: galeria.obsluz_api(stan.galeria(q.get("z", ["biblioteka"])[0]), u.path, q,
                                                                            okno=not self.headers.get("X-Z-Telefonu")))
                if w is None:
                    return self._wyslij(b"", "text/plain", HTTPStatus.NOT_FOUND)
                if w[0] == "film":
                    return galeria.wyslij_strumien(self, w[1])
                if w[0] == "film-mp4":
                    return filmy.wyslij_mp4(self, w[1], w[2], w[3])
                if w[0] == "zip":
                    return galeria.wyslij_zip(self, w[1], w[2])
                if w[1]:
                    # wycinek twarzy o danym numerze się nie zmienia: przewijanie Osób nie pyta o niego za każdym razem
                    pam = {"Cache-Control": "private, max-age=3600"} if u.path == "/api/g/twarz" and w[0] != bez_czekania.PUSTY else None
                    return self._wyslij(w[0], w[1], dodatkowe=pam) if w[0] is not None else \
                        self._wyslij(b"", "text/plain", HTTPStatus.NOT_FOUND)
                return self._wyslij(w[0])
            if u.path == "/api/odzysk":
                return self._wyslij(stan.odzysk_info())
            if u.path == "/api/odzysk/postep":
                return self._wyslij({"zadanie": odzyskiwanie.postep(stan.odzysk_zadanie())})
            if u.path == "/api/odzysk/wyniki":
                f = [x for x in q.get("f", [""])[0].split(",") if x]
                typ = stan.odzysk_typ({"typ": q.get("typ", ["wszystko"])[0], "formaty": f})
                return self._wyslij(odzyskiwanie.wyniki(stan.odzysk_zadanie(), typ,
                                                        q.get("q", [""])[0], _int(q, "min", 0), _int(q, "od", 0),
                                                        min(_int(q, "ile", 200), 500)))
            if u.path == "/api/odzysk/min":  # miniatura odzyskanego zdjęcia (tylko z folderu wyników)
                sc = q.get("p", [""])[0]
                if not odzyskiwanie.w_wynikach(stan.odzysk_zadanie(), sc):
                    return self._wyslij(b"", "image/jpeg", HTTPStatus.NOT_FOUND)
                try:
                    im, _ = analiza.miniatura(sc, min_bok=150)
                    im.thumbnail((260, 260))
                    buf = __import__("io").BytesIO()
                    im.convert("RGB").save(buf, "JPEG", quality=80)
                    return self._wyslij(buf.getvalue(), "image/jpeg")
                except Exception:
                    return self._wyslij(b"", "image/jpeg", HTTPStatus.NOT_FOUND)
            if u.path == "/api/kopia":
                return self._wyslij(stan.kopia_info())
            if u.path == "/api/kopia/stan":
                return self._wyslij(stan.kopia_stan())
            if u.path == "/api/kopia/problemy":
                return self._wyslij({"problemy": stan.kopia_problemy()})
            if u.path == "/api/plan/uwagi":
                return self._wyslij({"rodzaje": stan.z_db(planista.rodzaje_uwag)})
            if u.path == "/api/plan/aktualnosc":
                return self._wyslij(stan.z_db(planista.aktualnosc))
            if u.path == "/api/plan/drzewo":
                return self._wyslij({"foldery": stan.z_db(planista.drzewo),
                                     "podsumowanie": stan.z_db(planista.podsumowanie),
                                     "przejrzane": sorted(stan.z_db(projekty.przejrzane))})
            if u.path == "/api/raport-bledow":
                return self._wyslij({"tekst": stan.raport_diagnostyczny(), "plik_logu": str(logi.plik() or "")})
            if u.path == "/api/aktualizacja":
                return self._wyslij(aktualizacje.sprawdz(stan.katalog, wymus=q.get("wymus", ["0"])[0] == "1"))
            if u.path == "/api/o-programie":
                return self._wyslij({"wersja": __version__, "katalog": str(stan.katalog),
                                     "plik_logu": str(logi.plik() or ""), **logi.system(),
                                     "sprawdzaj_aktualizacje": aktualizacje.wlaczone(stan.katalog)})
            if u.path == "/api/projekty":
                return self._wyslij({"projekty": stan.projekty.lista(), "biezacy": stan.pid, "usuniete": stan.projekty.usuniete()})
            if u.path == "/api/historia":
                return self._wyslij(stan.historia())
            if u.path == "/api/projekt/dziennik":
                return self._wyslij({"wpisy": stan.z_db(projekty.dziennik, 60)})
            if u.path == "/api/plan/pliki":
                return self._wyslij(stan.z_db(planista.pliki_folderu, q.get("folder", [""])[0],
                                              _int(q, "od", 0), min(_int(q, "ile", 200), 500)))
            if u.path == "/api/plan/przed-po":
                return self._wyslij(stan.z_db(planista.przed_po, q.get("folder", [""])[0]))
            if u.path == "/api/reguly":
                return self._wyslij({"reguly": reguly.wczytaj(stan.katalog), "typy": reguly.TYPY, "rodzaje": reguly.RODZAJE})
            if u.path == "/api/plan/szukaj":
                return self._wyslij(stan.z_db(planista.szukaj, q.get("q", [""])[0], q.get("filtr", [""])[0],
                                              _int(q, "od", 0), min(_int(q, "ile", 200), 500)))
            if u.path == "/api/plan/sprawdz":
                return self._wyslij(stan.z_db(wykonawca.sprawdz, True, q.get("folder", [""])[0] or None))
            if u.path == "/api/nie-z-aparatu":
                pliki = stan.z_db(duplikaty.zwin_kopie, stan.z_db(kategorie.do_sprawdzenia))  # kopie = 1 karta
                stan.przygotuj_miniatury([p["id"] for p in pliki[:400]], srednia=True)
                return self._wyslij({"pliki": pliki})
            if u.path == "/api/dokumenty":
                kand = stan.z_db(duplikaty.zwin_kopie, stan.z_db(analiza.kandydaci_dokumentow))  # kopie = 1 karta
                kat = stan.z_db(kategorie.kategorie_plikow, [k["id"] for k in kand])
                for k in kand:
                    k["kat"] = kat.get(k["id"])
                stan.przygotuj_miniatury([k["id"] for k in kand[:400]], srednia=True)
                return self._wyslij({"kandydaci": kand})
            if u.path == "/api/podobne":
                przejrz = stan.z_db(duplikaty.przejrzane_klucze, "podobne")
                grupy = [g for g in stan.z_db(analiza.grupy_podobnych)
                         if "|".join(sorted(w["sciezka"] for w in g)) not in przejrz]
                od, ile = _int(q, "od", 0), min(_int(q, "ile", 30), 200)
                wycinek = grupy[od:od + ile]
                zdjec = _int(q, "zdjec", 0)  # ok. tylu zdjęć na stronę (grupy w całości)
                if zdjec:
                    n = 0
                    for i, g in enumerate(wycinek):
                        n += len(g)
                        if n >= zdjec:
                            wycinek = wycinek[:i + 1]
                            break
                kat = stan.z_db(kategorie.kategorie_plikow, [w["id"] for g in wycinek for w in g])
                odc = stan.z_db(duplikaty.odciski_wg_id, [w["id"] for g in wycinek for w in g])
                # ta strona i następna — w tle, zanim okno o nie poprosi
                stan.przygotuj_miniatury([w["id"] for g in grupy[od:od + 2 * len(wycinek)] for w in g], srednia=True)
                return self._wyslij({"razem": len(grupy), "przejrzane": len(przejrz),
                                     "ile_kopii": sum(w.get("kopia", False) for g in grupy for w in g),
                                     "ile_reszty": sum(len(g) - 1 for g in grupy), "grupy": [
                    [{**{k: w[k] for k in ("id", "sciezka", "wzgledna", "mtime", "rozmiar", "szer", "wys", "ostrosc")},
                      "kat": kat.get(w["id"]),
                      # identyczna kopia innego zdjęcia z tej grupy (ten sam odcisk zawartości)
                      "kopia": bool(w.get("kopia")) or bool(odc.get(w["id"]) and any(odc.get(x["id"]) == odc[w["id"]]
                                                                                   for x in g[:i]))}
                     for i, w in enumerate(g)] for g in wycinek]})
            if u.path == "/api/smieci":
                return self._wyslij({"pliki": stan.z_db(sprzatanie.lista_smieci)})
            if u.path == "/api/odlozone":
                # licznik i pilot: z bazy (natychmiast); okno kosza: ?pelne=1 — policzone na dysku
                if q.get("pelne") == ["1"]:
                    if not stan.zajety() and (n := stan.z_db(sprzatanie.uzgodnij)):
                        LOG.info("Kosz: %s wpisów o plikach, których nie ma już w Odłożone, zdjętych z licznika", n)
                    w = dict(sprzatanie.odlozone(stan.korzenie_kosza()))
                else:
                    w = stan.z_db(sprzatanie.odlozone_z_bazy)
                cel = stan.kosz_w_celu()
                if cel:  # kosz w miejscu docelowym — z tego samego dysku; ile jeszcze leży w źródłach na tym dysku
                    w["docelowy"] = os.path.join(cel, duplikaty.FOLDER_ODLOZONE)
                    zrodla_kosza = {os.path.dirname(os.path.dirname(f)) for k in w["kategorie"] for f in k["foldery"]
                                    if not dyski.zawiera(cel, f)}
                    w["poza_celem"] = sum(1 for k in w["kategorie"] for f in k["foldery"] if not dyski.zawiera(cel, f)
                                          and duplikaty._kosz_dla(os.path.dirname(os.path.dirname(f)), cel))
                    w["inne_dyski"] = sorted(z for z in zrodla_kosza if not duplikaty._kosz_dla(z, cel))
                return self._wyslij(w)
            if u.path == "/api/nieostre":
                pliki = stan.z_db(analiza.najmniej_ostre, min(_int(q, "ile", 120), 500))
                stan.przygotuj_miniatury([p["id"] for p in pliki])
                return self._wyslij({"pliki": pliki})
            if u.path == "/api/przegladarka":
                return self._wyslij({**stan.przegladarka.opis(), "katalogator_pracuje": stan.zajety(),
                                     "biblioteka": stan.biblioteka_poza_przegladarka(),
                                     "poza_biblioteka": stan.nowe_poza_biblioteka()})
            if u.path == "/api/zdalna":  # 🌍 zapisany link do biblioteki w domu (komputer w pracy)
                return self._wyslij({"zdalna": aktualizacje._ustawienia(stan.katalog).get("zdalna_biblioteka") or ""})
            if u.path == "/api/ustawienia-programu":  # ⚙ Ustawienia — wszystko w jednym oknie
                ust = aktualizacje._ustawienia(stan.katalog)
                st = stan.serwer_tel
                prz = stan.przegladarka.opis()
                tel = ust.get("telefon_auto") if isinstance(ust.get("telefon_auto"), dict) else {}
                return self._wyslij({
                    "motyw": ust.get("motyw", "dark"), "autostart": autostart(), "autostart_mozliwy": autostart_mozliwy(),
                    "sprawdzaj_aktualizacje": aktualizacje.wlaczone(stan.katalog), "wersja": __version__,
                    "telefon": {"wlaczony": st is not None, "adresy": st.adresy() if st else [],
                                "sterowanie": st.pilot.sterowanie if st else bool(tel.get("sterowanie", True)),
                                "wlasny_pin": bool(ust.get("pin_telefonu")), "pin": st.pin if st else ""},
                    "przegladarka": {"auto": prz.get("auto"), "co_godzin": prz.get("co_godzin"),
                                     "foldery": len(prz.get("foldery") or [])},
                    "kopia": stan.kopia_info(), "most": stan.most_info(),
                    "zdalna": ust.get("zdalna_biblioteka") or ""})
            if u.path == "/api/diagnostyka":
                return self._wyslij({"kontrole": serwis.diagnostyka(stan)})
            if u.path == "/api/historia-ustawien":
                return self._wyslij({"historia": serwis.historia_opis(stan.katalog)})
            if u.path == "/api/podroze":
                stan.podroze_samo()
                return self._wyslij(stan.podroze_info())
            if u.path.startswith("/api/wyspa"):   # 🌴 zakładki Moja Madera / Moja Majorka
                w = q.get("w", ["madera"])[0]
                if w not in madera.OBSZARY:
                    return self._wyslij({"blad": "Nieznana wyspa."}, kod=HTTPStatus.NOT_FOUND)
                galeria._FILTR.okno, galeria._FILTR.rodzaj, galeria._FILTR.aparat, galeria._FILTR.pora, galeria._FILTR.autor = False, "", None, "", ""
                if u.path == "/api/wyspa":
                    return self._wyslij(wyspa.dane(stan, w))
                if u.path == "/api/wyspa/zdjecia-szlaku":
                    return self._wyslij(wyspa.przy_szlaku(stan, w, q.get("id", [""])[0]))
                if u.path == "/api/wyspa/strona":
                    s = madera.odpowiedz(stan.katalog, None, "/api/g/madera/strona", {"nr": q.get("nr", [""]), "wyspa": [w]})
                    return self._wyslij(*s) if s else self._wyslij(b"", "text/plain", HTTPStatus.NOT_FOUND)
            if u.path == "/api/twarze/silnik":  # 👤 silnik rozpoznawania twarzy (⚙ Ustawienia → Przeglądarka)
                return self._wyslij(stan.twarze_silnik_info())
            if u.path == "/api/dyski":
                return self._wyslij({"dyski": dyski.lista_dyskow()})
            if u.path == "/api/foldery":
                return self._wyslij(dyski.podfoldery(q.get("sciezka", [""])[0]))
            if u.path == "/api/duplikaty":
                try:
                    od, ile = int(q.get("od", ["0"])[0]), min(int(q.get("ile", ["100"])[0]), 200)
                except ValueError:
                    od, ile = 0, 100
                w = stan.grupy(q.get("rodzaj", [""])[0], od, ile)
                stan.przygotuj_miniatury([g["pliki"][0]["id"] for g in w["grupy"] if g["rodzaj"] == "zdjecie"])
                return self._wyslij(w)
            if u.path == "/plik":
                return self._strumien(stan.sciezka_filmu(_int(q, "id", 0)))
            if u.path == "/film-mp4":  # stary / nieznany przeglądarce format — przerabiany w locie
                if q.get("czas"):
                    sc = stan.sciezka_filmu(_int(q, "id", 0))
                    return self._wyslij({"czas": filmy.informacje(sc).get("czas", 0) if sc else 0})
                return filmy.wyslij_mp4(self, stan.sciezka_filmu(_int(q, "id", 0)), max(0, _int(q, "od", 0)),
                                        q.get("f", [""])[0] == "webm")
            if u.path == "/miniatura-filmu":
                jpeg, typ = bez_czekania.odpowiedz(self, lambda: (stan.miniatura_filmu(_int(q, "id", 0)), "image/jpeg"))
                return self._wyslij(jpeg, typ) if jpeg else self._wyslij(b"", "text/plain", HTTPStatus.NOT_FOUND)
            if u.path == "/miniatura":
                try:
                    id_ = int(q.get("id", ["0"])[0])
                    dane, typ = bez_czekania.odpowiedz(self, lambda: (stan.podglad(id_) if q.get("duza") else stan.miniatura(id_, bool(q.get("srednia"))), "image/jpeg"))
                except ValueError:
                    dane = None
                if dane is None:
                    return self._wyslij(b"", "image/jpeg", HTTPStatus.NOT_FOUND)
                return self._wyslij(dane, typ)
            self._wyslij({"blad": "nie ma"}, kod=HTTPStatus.NOT_FOUND)

        def _doczytaj(self) -> None:
            """Odpowiedź bez przeczytania treści zapytania: Windows zrywa wtedy czasem połączenie, zanim odpowiedź dojdzie."""
            try:
                self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 1 << 20))
            except (ValueError, OSError):
                pass

        def _post(self):
            u = urlparse(self.path)
            if u.path.startswith("/podroze/api/"):
                self._doczytaj()
                if not self._podroze_dostep(parse_qs(u.query)):
                    return self._wyslij({"blad": "brak dostępu"}, kod=HTTPStatus.FORBIDDEN)
                return self._podroze_post(u)
            if not self._ok_token(parse_qs(u.query)):
                self._doczytaj()
                return self._wyslij({"blad": "brak dostępu"}, kod=HTTPStatus.FORBIDDEN)
            stan.ostatni_ping = time.time()
            if u.path == "/api/g/wyslij":  # 📤 z telefonu do biblioteki — treść to sam plik (strumieniowo)
                q = parse_qs(u.query)
                try:
                    mt = float(q.get("mtime", ["0"])[0]) / 1000 or None
                except ValueError:
                    mt = None
                def ile(k):
                    v = q.get(k, ["0"])[0]
                    return int(v) if v.isdigit() else 0
                w = wysylanie.przyjmij(stan.baza, stan.ustawienia["cel"], q.get("nazwa", [""])[0], mt, self.rfile,
                                       int(self.headers.get("Content-Length") or 0), q.get("klucz", [""])[0][:200],
                                       ile("od"), ile("rozmiar"))
                if w.get("sciezka"):
                    sc = w.pop("sciezka")
                    if ile("album"):   # album Przeglądarki — ten, który widać w telefonie
                        w["album"] = stan.przegladarka.galeria.album_dodaj_sciezke(ile("album"), stan.baza, sc)
                if w.get("id"):
                    with stan.blokada:
                        stan.wersja_danych += 1
                    stan.przegladarka.zglos_zmiany()
                return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if "blad" in w else HTTPStatus.OK)
            if u.path == "/api/os-czasu":   # ✈ Timeline.json udostępniony z telefonu
                w = wyprawy.przyjmij_os_czasu(stan.katalog, stan.zdjecia_z_gps(), self.rfile, int(self.headers.get("Content-Length") or 0))
                return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if "blad" in w else HTTPStatus.OK)
            if u.path == "/api/g/film-muzyka":   # 🎵 plik z muzyką do filmu ze zdjęć — treść to sam plik
                w = dodatki.muzyka_przyjmij(self.rfile, int(self.headers.get("Content-Length") or 0), parse_qs(u.query).get("nazwa", [""])[0])
                return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if "blad" in w else HTTPStatus.OK)
            dane = self._json()
            if u.path == "/api/g/film-ze-zdjec":
                z = parse_qs(u.query).get("z", ["biblioteka"])[0]
                w = dodatki.film_ze_zdjec(stan.galeria(z), [int(x) for x in (dane.get("ids") or []) if str(x).isdigit()], str(dane.get("tytul") or ""),
                                          float(dane.get("sekundy") or 4), str(dane.get("muzyka") or ""), stan.ustawienia["cel"])
                return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if "blad" in w else HTTPStatus.OK)
            if u.path == "/api/g/wyslij/stan":   # ⏯ wznawianie: ile już mam
                return self._wyslij({"mam": wysylanie.ile_mam(stan.ustawienia["cel"], str(dane.get("klucz") or "")[:200])})
            if u.path == "/api/g/jest-kopia":   # 🧹 zwalnianie miejsca w telefonie: czy ten plik naprawdę leży na dysku
                r = str(dane.get("rozmiar") or "")
                sc = wysylanie.jest_kopia((stan.przegladarka.baza, stan.baza), int(r) if r.isdigit() else 0, str(dane.get("sha1") or ""))
                return self._wyslij({"jest": bool(sc), "gdzie": os.path.basename(os.path.dirname(sc)) if sc else ""})
            if u.path.startswith("/api/g/"):  # ulubione, albumy, miniatury filmów — dane galerii, nie projektu
                z = parse_qs(u.query).get("z", ["biblioteka"])[0]
                usuwa = u.path in galeria.ZMIANY_PLIKOW
                if usuwa and z != "przegladarka" and stan.zajety():
                    return self._wyslij({"blad": "Poczekaj, aż skończy się bieżące zadanie."}, kod=HTTPStatus.CONFLICT)
                if self.headers.get("X-Z-Telefonu") and u.path.startswith("/api/g/tresc/"):
                    return self._wyslij({"blad": "Wyszukiwanie po treści przygotowuje się na komputerze."}, kod=HTTPStatus.FORBIDDEN)
                if self.headers.get("X-Z-Telefonu") and u.path.startswith("/api/g/gps/"):
                    return self._wyslij({"blad": "Propozycje lokalizacji są dostępne tylko na komputerze."}, kod=HTTPStatus.FORBIDDEN)
                if self.headers.get("X-Z-Telefonu") and u.path in ("/api/g/ukrywanie", "/api/g/album/ukryj"):
                    return self._wyslij({"blad": "Ukrywanie albumów zmienia się tylko na komputerze."},
                                        kod=HTTPStatus.FORBIDDEN)
                if self.headers.get("X-Z-Telefonu") and u.path == "/api/g/do-schowka":
                    return self._wyslij({"blad": "Schowek komputera nie jest dostępny z telefonu."}, kod=HTTPStatus.FORBIDDEN)
                if self.headers.get("X-Z-Telefonu") and u.path == "/api/g/raw/na-stale":
                    return self._wyslij({"blad": "Usuwanie na stałe jest dostępne tylko na komputerze."}, kod=HTTPStatus.FORBIDDEN)
                w = galeria.obsluz_post(stan.galeria(z), u.path, dane)
                if w is None:
                    return self._wyslij({"blad": "nie ma"}, kod=HTTPStatus.NOT_FOUND)
                if u.path == "/api/g/lokalizacja" and w.get("sciezki"):
                    stan.rozeslij_lokalizacje(z, w)
                if u.path == "/api/g/data" and w.get("sciezki"):
                    stan.rozeslij_daty(z, w)
                if u.path in ("/api/g/usun", "/api/g/raw/usun") and w.get("usuniete_sciezki"):
                    stan.rozeslij_usuniecie(z, w)
                if u.path == "/api/g/album/udostepnij" and w.get("token"):  # link działa przez serwer telefonu
                    s = stan.serwer_tel
                    w["adresy"] = [a.rstrip("/") + "/a/" + w["token"] for a in s.adresy()] if s else []
                if usuwa and z != "przegladarka":
                    with stan.blokada:
                        stan.wersja_danych += 1
                    stan.przegladarka.zglos_zmiany()
                return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if "blad" in w else HTTPStatus.OK)
            if u.path == "/api/przegladarka/auto":
                return self._wyslij(stan.przegladarka.ustaw_auto(bool(dane.get("auto")), dane.get("co_godzin")))
            stan.zmiana()
            if u.path == "/api/ustawienia":
                stan.zapisz_ustawienia(dane)
                zmiana = None
                if stan.ma_wyniki() and not stan.zajety():  # Kopiuj ↔ Przenieś: od razu w istniejącej propozycji
                    zmiana = stan.z_db(planista.zmien_tryb, stan.ustawienia["zrodla"])
                    if zmiana["zmienione"]:
                        with stan.blokada:
                            stan.wersja_danych += 1
                w = stan.stan()
                if zmiana:
                    w["zmiana_trybu"] = zmiana
                return self._wyslij(w)
            if u.path == "/api/nowy-folder":
                w = dyski.nowy_folder(str(dane.get("w", "")), str(dane.get("nazwa", "")))
                return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if "blad" in w else HTTPStatus.OK)
            if u.path == "/api/odzysk/szybkie":
                return self._wyslij(stan.odzysk_szybkie(stan.odzysk_typ(dane), str(dane.get("fraza") or ""),
                                                        bool(dane.get("kopia"))))
            if u.path == "/api/odzysk/przywroc":
                w = stan.odzysk_przywroc(dane.get("element") if isinstance(dane.get("element"), dict) else {},
                                         str(dane.get("do") or ""))
                return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if "blad" in w else HTTPStatus.OK)
            if u.path == "/api/odzysk/start":
                w = stan.odzysk_start(dane)
                return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if "blad" in w else HTTPStatus.OK)
            if u.path in ("/api/odzysk/diagnoza", "/api/odzysk/napraw"):  # 🛠 naprawa odzyskanych filmów
                sc = str(dane.get("sciezka") or "")
                if not odzyskiwanie.w_wynikach(stan.odzysk_zadanie(), sc):
                    return self._wyslij({"blad": "Naprawiam tylko pliki z folderu odzyskanych."}, kod=HTTPStatus.BAD_REQUEST)
                if u.path.endswith("diagnoza"):
                    return self._wyslij(naprawa.diagnoza(sc))
                wz = str(dane.get("wzorzec") or "") or None
                if dane.get("auto") and not wz:  # wzorzec dobierany sam spośród filmów z dysków
                    w = naprawa.napraw_auto(sc, Path(stan.katalog), stan.filmy_na_wzorce(), stan.wzorce_pamiec,
                                            pomin=(stan.odzysk_zadanie() or {}).get("cel", ""))
                else:
                    w = naprawa.napraw(sc, Path(stan.katalog), wz)
                LOG.info("Naprawa filmu %s: %s", os.path.basename(sc),  # wynik w dzienniku (raport do zgłoszenia)
                         "naprawiony" + (f" (wzorzec {os.path.basename(w['wzorzec'])})" if w.get("wzorzec") else "")
                         if w.get("ok") else "nie udało się — " + str(w.get("blad") or "")[:160])
                return self._wyslij(w)
            if u.path == "/api/odzysk/filmy":  # wybór wzorca: filmy w folderze
                return self._wyslij({"filmy": naprawa.filmy_w(str(dane.get("folder") or ""))})
            if u.path == "/api/odzysk/zapomnij":  # zadanie, które nie ruszyło — można zacząć od nowa
                aktualizacje.zapisz_ustawienia(stan.katalog, odzysk=None)
                return self._wyslij({"ok": True})
            if u.path == "/api/odzysk/instaluj":
                w = odzyskiwanie.instaluj()
                return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if "blad" in w else HTTPStatus.OK)
            if u.path == "/api/odzysk/ssd":
                return self._wyslij({"ssd": odzyskiwanie.ssd(str(dane.get("dysk") or ""))})
            if u.path == "/api/odzysk/pokaz":  # Eksplorator z zaznaczonym plikiem (wyniki, kosze, kopia)
                sc = str(dane.get("sciezka") or "")
                if not os.path.exists(sc):
                    return self._wyslij({"blad": "Nie ma takiego pliku."}, kod=HTTPStatus.BAD_REQUEST)
                if os.name == "nt":
                    subprocess.Popen(["explorer", "/select,", sc] if os.path.isfile(sc) else ["explorer", sc])
                return self._wyslij({"ok": True})
            if u.path == "/api/kopia/ustaw":
                w = stan.kopia_ustaw(dane["folder"] if "folder" in dane else None,
                                     dane["auto"] if "auto" in dane else None,
                                     dane["sprawdzaj_auto"] if "sprawdzaj_auto" in dane else None)
                return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if "blad" in w else HTTPStatus.OK)
            if u.path in ("/api/kopia/start", "/api/kopia/sprawdz"):
                blad = stan.kopia_start() if u.path.endswith("start") else stan.sprawdzanie_start()
                return self._wyslij({"blad": blad} if blad else stan.stan(),
                                    kod=HTTPStatus.BAD_REQUEST if blad else HTTPStatus.OK)
            if u.path == "/api/kopia/problem":
                w = stan.kopia_problem(str(dane.get("sciezka") or ""), str(dane.get("akcja") or ""))
                return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if "blad" in w else HTTPStatus.OK)
            if u.path == "/api/kopia-ustawien":   # 💾 plik z ustawieniami: bez PIN-ów i kluczy
                import base64
                if "przywroc" in dane:
                    try:
                        w = serwis.przywroc(stan.katalog, base64.b64decode(str(dane["przywroc"]).split(",")[-1]))
                    except ValueError:
                        w = {"blad": "To nie jest kopia ustawień Katalogatora."}
                    return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if "blad" in w else HTTPStatus.OK)
                return self._wyslij({"zip": base64.b64encode(serwis.kopia(stan.katalog, dane.get("okno"))).decode()})
            if u.path == "/api/autorzy":   # 👤 kto robił zdjęcia: osoby i ich foldery
                w = autorzy.zapisz(stan.katalog, dane)
                if "blad" not in w:
                    autorzy.w_tle(stan)
                return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if "blad" in w else HTTPStatus.OK)
            if u.path == "/api/reguly":
                w = reguly.zapisz(stan.katalog, dane.get("reguly"))
                return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if "blad" in w else HTTPStatus.OK)
            if u.path == "/api/historia-ustawien":
                w = serwis.cofnij(stan.katalog, str(dane.get("cofnij") or ""))
                return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if "blad" in w else HTTPStatus.OK)
            if u.path == "/api/autostart":
                blad = ustaw_autostart(bool(dane.get("wlacz")))
                return self._wyslij({"blad": blad} if blad else {"autostart": autostart()},
                                    kod=HTTPStatus.BAD_REQUEST if blad else HTTPStatus.OK)
            if u.path == "/api/most":  # 🌍 most do domu (w domu)
                w = stan.most(bool(dane.get("wlacz")), bool(dane.get("nowy_klucz")))
                return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if "blad" in w and not w.get("link") else HTTPStatus.OK)
            if u.path == "/api/zdalna":  # 🌍 zdalna biblioteka (w pracy): link z kluczem do domu
                link = str(dane.get("link") or "").strip()
                if link and not re.match(r"^https://[a-z0-9.-]+\.ts\.net/?(#k=[A-Za-z0-9-]+)?$", link):
                    return self._wyslij({"blad": "To nie wygląda na link mostu — skopiuj go z Katalogatora w domu "
                                                 "(⚙ Ustawienia → 🌍 Most do domu)."}, kod=HTTPStatus.BAD_REQUEST)
                aktualizacje.zapisz_ustawienia(stan.katalog, zdalna_biblioteka=link)
                return self._wyslij({"zdalna": link})
            if u.path == "/api/telefon":
                return self._wyslij(stan.telefon(bool(dane.get("wlacz")), str(dane.get("zakres") or "biblioteka"),
                                                bool(dane.get("sterowanie", True)),
                                                str(dane["pin"]) if "pin" in dane else None))
            if u.path == "/api/skanuj":
                blad = stan.rozpocznij_skan(bool(dane.get("szybko")))
                return self._wyslij({"blad": blad} if blad else stan.stan(),
                                    kod=HTTPStatus.BAD_REQUEST if blad else HTTPStatus.OK)
            if u.path == "/api/duplikaty/szukaj":
                blad = stan.szukaj_duplikatow()
                return self._wyslij({"blad": blad} if blad else stan.stan(),
                                    kod=HTTPStatus.BAD_REQUEST if blad else HTTPStatus.OK)
            if u.path == "/api/duplikaty/przenies":
                w = stan.przenies_duplikaty(dane.get("decyzje") or [])
                return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if "blad" in w else HTTPStatus.OK)
            if u.path == "/api/duplikaty/cofnij":
                w = stan.cofnij()
                return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if "blad" in w else HTTPStatus.OK)
            proste = {
                "/api/analiza/start": lambda: stan.analizuj(),
                "/api/plan/generuj": lambda: stan.generuj_plan(),
                "/api/wykonaj": lambda: stan.wykonaj(bool(dane.get("usun_puste", True)),
                                                     bool(dane.get("usun_oryginaly", True)),
                                                     str(dane.get("folder") or "") or None),
                "/api/wykonanie/cofnij": lambda: stan.cofnij_wykonanie(),
            }
            if u.path in proste:
                blad = proste[u.path]()
                return self._wyslij({"blad": blad} if blad else stan.stan(),
                                    kod=HTTPStatus.BAD_REQUEST if blad else HTTPStatus.OK)
            if u.path == "/api/tryb":
                blad = stan.przelacz_tryb(str(dane.get("tryb", "")))
                stan._ustaw_kosz()
                return self._wyslij({"blad": blad} if blad else stan.stan(),
                                    kod=HTTPStatus.BAD_REQUEST if blad else HTTPStatus.OK)
            if u.path == "/api/odlozone/do-celu":  # Odłożone ze źródeł → jeden kosz w miejscu docelowym
                blad = stan.przenies_kosz()
                return self._wyslij({"blad": blad} if blad else stan.stan(),
                                    kod=HTTPStatus.BAD_REQUEST if blad else HTTPStatus.OK)
            if u.path == "/api/odlozone/usun" and dane.get("partia"):  # tylko ta jedna operacja odłożenia
                blad = stan.usun_partie(int(dane["partia"]))
                return self._wyslij({"blad": blad} if blad else stan.stan(),
                                    kod=HTTPStatus.BAD_REQUEST if blad else HTTPStatus.OK)
            if u.path == "/api/odlozone/usun":
                kat = dane.get("kategorie")
                blad = stan.usun_odlozone([str(k) for k in kat] if isinstance(kat, list) else None,
                                          bool(dane.get("puste", True)))
                return self._wyslij({"blad": blad} if blad else stan.stan(),
                                    kod=HTTPStatus.BAD_REQUEST if blad else HTTPStatus.OK)
            if u.path == "/api/projekty/nowy":
                pid = stan.projekty.nowy(str(dane.get("nazwa", "")),
                                         {"typ": "sprzatanie" if dane.get("typ") == "sprzatanie" else "porzadkowanie"})
                blad = stan.otworz_projekt(pid)
                return self._wyslij({"blad": blad} if blad else stan.stan(),
                                    kod=HTTPStatus.BAD_REQUEST if blad else HTTPStatus.OK)
            if u.path == "/api/projekty/otworz":
                blad = stan.otworz_projekt(str(dane.get("id", "")))
                return self._wyslij({"blad": blad} if blad else stan.stan(),
                                    kod=HTTPStatus.BAD_REQUEST if blad else HTTPStatus.OK)
            if u.path in ("/api/przychodzace/sprawdz", "/api/przychodzace/wykonaj", "/api/przychodzace/cofnij"):
                blad = stan.przychodzace_zadanie(u.path.rsplit("/", 1)[1])
                return self._wyslij({"blad": blad} if blad else stan.stan(),
                                    kod=HTTPStatus.BAD_REQUEST if blad else HTTPStatus.OK)
            if u.path == "/api/przychodzace/harmonogram":
                try:
                    w = przychodzace.ustaw_harmonogram(stan.projekty, stan.pid, str(dane.get("godzina", "")))
                    stan.projekt = stan.projekty.wczytaj(stan.pid)
                    return self._wyslij(w)
                except ValueError as e:
                    return self._wyslij({"blad": str(e)}, kod=HTTPStatus.BAD_REQUEST)
            if u.path == "/api/log":
                LOG.warning("Okno programu: %s", str(dane.get("tekst", ""))[:2000])
                return self._wyslij({"ok": True})
            if u.path == "/api/raport-bledow/zapisz":
                return self._wyslij({"plik": str(stan.zapisz_raport(str(dane.get("opis", ""))[:5000]))})
            if u.path == "/api/raport-bledow/github":
                url_z = stan.url_zgloszenia(str(dane.get("opis", ""))[:1500])
                webbrowser.open(url_z)
                return self._wyslij({"url": url_z})
            if u.path == "/api/otworz-strone":
                adres = str(dane.get("url", ""))
                if adres.startswith("https://github.com/"):
                    webbrowser.open(adres)
                return self._wyslij({"ok": True})
            if u.path == "/api/wyspa":
                w = str(dane.get("wyspa") or "")
                if w not in madera.OBSZARY:
                    return self._wyslij({"blad": "Nieznana wyspa."}, kod=HTTPStatus.NOT_FOUND)
                try:   # 🧳 wycieczki: plan na kilka dni
                    if "szukaj" in dane:
                        return self._wyslij({"miejsca": wyspa.wycieczki.szukaj(w, dane["szukaj"])})
                    if "wycieczka" in dane:
                        x = dane["wycieczka"]
                        return self._wyslij(wyspa.zapisz_wycieczke(stan, w, str(x["id"]), x.get("v"), dane.get("uloz")))
                except ValueError as e:
                    return self._wyslij({"blad": str(e)}, kod=HTTPStatus.BAD_REQUEST)
                if dane.get("status"):
                    s = wyspa.pobierz_status(stan.katalog)
                    if "blad" in s:
                        return self._wyslij(s, kod=HTTPStatus.BAD_GATEWAY)
                if dane.get("id"):
                    wyspa.oznacz(stan, w, str(dane["id"]), dane.get("v"))
                galeria._FILTR.okno, galeria._FILTR.rodzaj, galeria._FILTR.aparat, galeria._FILTR.pora, galeria._FILTR.autor = False, "", None, "", ""
                return self._wyslij(wyspa.dane(stan, w))
            if u.path == "/api/podroze":
                w = stan.podroze_akcja(dane)
                return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if "blad" in w else HTTPStatus.OK)
            if u.path == "/api/twarze/silnik":
                w = stan.twarze_silnik(str(dane.get("silnik", "")))
                return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if "blad" in w else HTTPStatus.OK)
            if u.path == "/api/program/ustawienia":
                zmiany = {k: bool(dane[k]) for k in ("sprawdzaj_aktualizacje", "powitanie_widziane") if k in dane}
                if dane.get("motyw") in ("dark", "light", "auto"):
                    zmiany["motyw"] = dane["motyw"]
                return self._wyslij(aktualizacje.zapisz_ustawienia(stan.katalog, **zmiany))
            if u.path == "/api/aktualizacja/instaluj":
                blad = stan.zainstaluj_aktualizacje(str(dane.get("url", "")), zamknij)
                return self._wyslij({"blad": blad} if blad else {"ok": True},
                                    kod=HTTPStatus.BAD_REQUEST if blad else HTTPStatus.OK)
            if u.path == "/api/projekty/zmien":
                w = stan.zmien_projekt(dane)
                return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if "blad" in w else HTTPStatus.OK)
            if u.path == "/api/historia/cofnij":
                try:
                    partia = int(dane.get("partia") or 0)
                except (TypeError, ValueError):
                    partia = 0
                w = stan.cofnij_z_historii(str(dane.get("rodzaj", "")), partia) if partia else {"blad": "Brak operacji."}
                return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if w.get("blad") else HTTPStatus.OK)
            if u.path == "/api/projekty/przywroc":
                try:
                    pid = stan.projekty.przywroc(str(dane.get("klucz", "")))
                except (ValueError, OSError) as e:
                    return self._wyslij({"blad": str(e)}, kod=HTTPStatus.BAD_REQUEST)
                blad = stan.otworz_projekt(pid)
                return self._wyslij({"blad": blad} if blad else stan.stan(),
                                    kod=HTTPStatus.BAD_REQUEST if blad else HTTPStatus.OK)
            if u.path == "/api/projekty/usun":
                blad = stan.usun_projekt(str(dane.get("id", "")))
                return self._wyslij({"blad": blad} if blad else stan.stan(),
                                    kod=HTTPStatus.BAD_REQUEST if blad else HTTPStatus.OK)
            edycja = {
                "/api/plan/przejrzany": lambda db: projekty.oznacz_przejrzany(
                    db, str(dane.get("folder", "")), bool(dane.get("wartosc", True))),
                "/api/plan/zmien-nazwe": lambda db: planista.zmien_nazwe_folderu(db, str(dane.get("stara", "")),
                                                                                   str(dane.get("nowa", ""))),
                "/api/plan/przenies": lambda db: planista.przenies_pliki(db, [int(i) for i in dane.get("ids") or []],
                                                                         str(dane.get("folder", ""))),
                "/api/plan/wyklucz": lambda db: planista.wyklucz(
                    db, [int(i) for i in dane.get("ids") or []] if "ids" in dane else None,
                    dane.get("folder"), bool(dane.get("wartosc", True))),
                "/api/plan/ustaw-miejsce": lambda db: planista.ustaw_miejsce(
                    db, [int(i) for i in dane.get("ids") or []], str(dane.get("miejsce", ""))),
                "/api/plan/ustaw-date": lambda db: planista.ustaw_date(
                    db, [int(i) for i in dane.get("ids") or []], str(dane.get("data", ""))),
                "/api/plan/cofnij": planista.cofnij,
                "/api/plan/ponow": planista.ponow,
                "/api/dokumenty/zapisz": lambda db: {
                    **analiza.zapisz_decyzje(db, [int(i) for i in dane.get("tak") or []],
                                             [int(i) for i in dane.get("nie") or []]),
                    "plan": planista.zastosuj_kategorie(db)},
                "/api/kategoria": lambda db: {  # jedno kliknięcie w Duplikatach / Dokumentach / Podobnych
                    **kategorie.zapisz(db, {int(i): str(dane.get("kat") or "") for i in dane.get("ids") or []}),
                    "plan": planista.zastosuj_kategorie(db)},
                "/api/nie-z-aparatu/zapisz": lambda db: {
                    **kategorie.zapisz(db, {int(k): str(v) for k, v in (dane.get("wybor") or {}).items()}),
                    "plan": planista.zastosuj_kategorie(db)},
                # ⚡ Podobne hurtem: „kopie” — tylko kopie tych samych zdjęć; „najlepsze” — w każdej grupie zostaje ★
                "/api/plan/uwagi/przyjmij": lambda db: planista.przyjmij_uwagi(db, str(dane.get("rodzaj", ""))),
                "/api/plan/uwagi/cofnij": lambda db: planista.cofnij_uwagi(db, str(dane.get("rodzaj", ""))),
                "/api/podobne/auto": lambda db: duplikaty.odloz(db, _podobne_hurtem(db, dane.get("tryb")), "podobne"),
                "/api/odloz": lambda db: duplikaty.odloz(db, [int(i) for i in dane.get("ids") or []],
                                                         dane.get("typ") if dane.get("typ") in ("podobne", "smieci")
                                                         else "nieostre"),
            }
            if u.path in edycja:
                if u.path in ("/api/odloz", "/api/podobne/auto") and stan.zajety():
                    return self._wyslij({"blad": "Poczekaj, aż skończy się bieżące zadanie."}, kod=HTTPStatus.BAD_REQUEST)
                w = stan.z_db(edycja[u.path])
                if u.path.startswith("/api/plan/uwagi/"):
                    with stan.blokada:
                        stan.wersja_danych += 1  # „do sprawdzenia” w podsumowaniu
                if u.path in ("/api/odloz", "/api/podobne/auto"):
                    stan.przegladarka.zglos_zmiany()
                return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if "blad" in w else HTTPStatus.OK)
            if u.path == "/api/przejrzane":  # „zostaw wszystkie” — grupa znika z Duplikatów / Podobnych
                rodzaj = "podobne" if dane.get("rodzaj") == "podobne" else "dup"
                w = stan.z_db(duplikaty.oznacz_przejrzane, rodzaj, [str(k) for k in dane.get("klucze") or []],
                              bool(dane.get("wartosc", True)))
                with stan.blokada:
                    stan.wersja_danych += 1
                return self._wyslij(w)
            if u.path in ("/api/usun", "/api/usun/cofnij"):  # 🗑 w zakładkach projektu
                if stan.zajety():
                    return self._wyslij({"blad": "Poczekaj, aż skończy się bieżące zadanie."}, kod=HTTPStatus.CONFLICT)
                if u.path == "/api/usun":
                    w = stan.z_db(lambda db: usuwanie.usun(db, [int(i) for i in dane.get("ids") or []]))
                else:
                    w = stan.z_db(lambda db: usuwanie.cofnij(db, int(dane.get("partia") or 0)))
                with stan.blokada:
                    stan.wersja_danych += 1
                stan.przegladarka.zglos_zmiany()
                return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if "blad" in w else HTTPStatus.OK)
            if u.path == "/api/przegladarka/foldery":
                stan.przegladarka.ustaw_foldery([str(f) for f in dane.get("foldery") or []])
                return self._wyslij(stan.przegladarka.opis())
            if u.path == "/api/przegladarka/zestaw":
                w = stan.przegladarka.zestaw(str(dane.get("akcja", "")), int(dane.get("id") or 0) or None,
                                             str(dane.get("nazwa", "")))
                return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if w.get("blad") and "zestawy" not in w
                                    else HTTPStatus.OK)
            if u.path == "/api/przegladarka/skanuj":
                blad = stan.przegladarka.skanuj(szybko=bool(dane.get("szybko")))
                return self._wyslij({"blad": blad} if blad else stan.przegladarka.opis(),
                                    kod=HTTPStatus.BAD_REQUEST if blad else HTTPStatus.OK)
            if u.path == "/api/przegladarka/przerwij":
                stan.przegladarka.przerwij.set()
                return self._wyslij({"ok": True})
            if u.path == "/api/przerwij":
                LOG.info("Zatrzymanie zadania na żądanie okna (%s)", self.headers.get("User-Agent", "")[:80])
                stan.przerwij.set()
                return self._wyslij({"ok": True})
            if u.path == "/api/zamknij":
                self._wyslij({"ok": True})
                stan.przerwij.set()
                threading.Thread(target=zamknij, daemon=True).start()
                return None
            self._wyslij({"blad": "nie ma"}, kod=HTTPStatus.NOT_FOUND)

    return H


# --- uruchamianie razem z Windows (bez okna; okno otwiera skrót Katalogatora) -------------------------------
_KLUCZ_RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
_NAZWA_RUN = "Katalogator"


def autostart_mozliwy() -> bool:
    return sys.platform == "win32" and bool(getattr(sys, "frozen", False))


def autostart() -> bool:
    if not autostart_mozliwy():
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _KLUCZ_RUN) as k:
            winreg.QueryValueEx(k, _NAZWA_RUN)
        return True
    except OSError:
        return False


def ustaw_autostart(wlacz: bool) -> str | None:
    if not autostart_mozliwy():
        return "Uruchamianie z Windows działa tylko w zainstalowanym programie na Windows."
    import winreg
    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _KLUCZ_RUN) as k:
            if wlacz:
                winreg.SetValueEx(k, _NAZWA_RUN, 0, winreg.REG_SZ, f'"{sys.executable}" --w-tle')
            else:
                try:
                    winreg.DeleteValue(k, _NAZWA_RUN)
                except FileNotFoundError:
                    pass
    except OSError as e:
        return f"Nie udało się zmienić autostartu: {e}"
    LOG.info("Autostart z Windows: %s", wlacz)
    return None


def _podobne_hurtem(db, tryb) -> list[int]:
    """Pliki do odłożenia ze WSZYSTKICH nieprzejrzanych grup podobnych."""
    przejrz = duplikaty.przejrzane_klucze(db, "podobne")
    ids = []
    for g in analiza.grupy_podobnych(db):
        if "|".join(sorted(w["sciezka"] for w in g)) in przejrz:
            continue
        ids += [w["id"] for w in (g[1:] if tryb == "najlepsze" else g) if tryb == "najlepsze" or w.get("kopia")]
    return ids


W_TOKU: dict[int, tuple] = {}  # wątek -> (metoda, ścieżka, start) — zapytania okna w toku (do raportu)


def zapytania_w_toku(min_s: float = 2.0) -> list[str]:
    """Zapytania okna trwające dłużej niż min_s — z miejscem w kodzie, w którym akurat są (raport diagnostyczny)."""
    import sys
    import traceback
    ramki = sys._current_frames()
    wynik = []
    for watek, (metoda, sciezka, start) in list(W_TOKU.items()):
        t = time.time() - start
        if t < min_s or sciezka.startswith(("/plik", "/film", "/api/g/film")):
            continue
        gdzie = ""
        if watek in ramki:
            st = [f"{os.path.basename(f.filename)}:{f.lineno} {f.name}" for f in traceback.extract_stack(ramki[watek])
                  if "katalogator" in f.filename.replace("\\", "/")]
            gdzie = " ← ".join(reversed(st[-4:]))
        wynik.append(f"{metoda} {sciezka}: {t:.0f} s · {gdzie}")
    return wynik


def _int(q: dict, klucz: str, domyslnie: int) -> int:
    try:
        return int(q.get(klucz, [domyslnie])[0])
    except (TypeError, ValueError):
        return domyslnie


def uruchom_serwer(katalog: Path | None = None, port: int = 0):
    """Zwraca (serwer, adres_url, stan). Serwer trzeba obsłużyć: serve_forever()."""
    stan = Stan(katalog or katalog_danych())
    token = secrets.token_urlsafe(24)
    serwer: ThreadingHTTPServer | None = None

    def zamknij():
        if serwer is not None:
            serwer.shutdown()

    serwer = ThreadingHTTPServer(("127.0.0.1", port), _handler(stan, token, zamknij))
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
    serwer, url, stan = uruchom_serwer(katalog)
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
