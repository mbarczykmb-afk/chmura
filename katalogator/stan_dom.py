"""Most do domu: zdalna Przeglądarka przez Tailscale."""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets

from . import aktualizacje, dyski, lokalizacja, most, wykonawca
from .logi import LOG


class Dom:
    """Część klasy Stan (patrz aplikacja.py)."""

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
