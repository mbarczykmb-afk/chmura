"""Kopia zapasowa, sprawdzanie plików, opisy .xmp i odzyskiwanie usuniętych."""

from __future__ import annotations

import os
import sqlite3
import threading
import time
from pathlib import Path

from . import (__version__, aktualizacje, analiza, duplikaty, dyski, filmy, kategorie, kopia, odzyskiwanie,
               opisy, planista, projekty, przychodzace, raport, skaner, sprzatanie, stabilnosc, wykonawca)
from .logi import LOG


class Kopia:
    """Część klasy Stan (patrz aplikacja.py)."""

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
                "sprawdzanie": ust.get("sprawdzanie_ostatnie"), "proba": ust.get("proba_ostatnia"), "proba_auto": k.get("proba_auto", True), "problemy": n, "sprawdzonych_plikow": sumy,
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

    def kopia_ustaw(self, folder: str | None = None, auto: bool | None = None, sprawdzaj_auto: bool | None = None, proba_auto: bool | None = None) -> dict:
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
        if proba_auto is not None:
            k["proba_auto"] = bool(proba_auto)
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

    def proba_start(self) -> str | None:
        """🧪 Odtwarza losowe pliki z kopii do folderu tymczasowego i porównuje je z oryginałami."""
        folder = (aktualizacje._ustawienia(self.katalog).get("kopia") or {}).get("folder") or ""
        cel = self.ustawienia["cel"]
        blad = kopia.sprawdz_miejsce(cel, folder) or (None if os.path.isdir(folder) else "Dysk z kopią jest niedostępny. Podłącz go i spróbuj ponownie.")
        if blad:
            return blad

        def f(db, postep, przerwij):
            kdb = kopia.baza(self.katalog)
            try:
                w = kopia.proba(kdb, cel, folder, postep=postep, przerwij=przerwij)
            except kopia.Przerwano:
                raise skaner.Przerwano(cel) from None
            finally:
                kdb.close()
            if not w["sprawdzone"]:
                return "W kopii nie ma jeszcze plików, które można porównać z oryginałami."
            aktualizacje.zapisz_ustawienia(self.katalog, proba_ostatnia=w)
            return (f"Próba odtworzenia nieudana dla {w['liczba_zlych']} z {w['sprawdzone']} plików. Szczegóły: Ustawienia → Kopia zapasowa." if w["liczba_zlych"]
                    else f"Próba odtworzenia udana: {w['dobre']} losowych plików z kopii zgadza się z oryginałami.")
        return self.uruchom("proba", f)

    def proba_po_starcie(self, opoznienie: float = 900) -> None:
        """Raz w miesiącu, gdy dysk z kopią jest podłączony, a program nic nie robi."""
        i = self.kopia_info()
        if not (i["proba_auto"] and i["dostepny"] and i["ostatnia"]) or time.time() - ((i["proba"] or {}).get("czas") or 0) < 30 * 86400:
            return

        def start():
            blad = self.zajety() or self.proba_start()
            if isinstance(blad, str):
                LOG.info("Próba odtworzenia: %s", blad)
        t = threading.Timer(opoznienie, start)
        t.daemon = True
        t.start()

    def opisy_info(self) -> dict:
        u = aktualizacje._ustawienia(self.katalog).get("opisy") or {}
        return {"auto": bool(u.get("auto")), "miejsca": bool(u.get("miejsca")), "ostatnio": u.get("ostatnio"), "stan": dict(opisy.STAN)}

    def opisy_akcja(self, dane: dict) -> dict:
        """🏷 Opisy .xmp obok zdjęć: tylko na wyraźne życzenie (przycisk albo zaznaczone „Dopisuj sam”)."""
        u = dict(aktualizacje._ustawienia(self.katalog).get("opisy") or {})
        for k in ("auto", "miejsca"):
            if k in dane:
                u[k] = bool(dane[k])
        aktualizacje.zapisz_ustawienia(self.katalog, opisy=u)

        def po(w):
            aktualizacje.zapisz_ustawienia(self.katalog, opisy={**(aktualizacje._ustawienia(self.katalog).get("opisy") or {}), "ostatnio": w})
        if dane.get("akcja") in ("start", "usun"):
            w = opisy.start(self.przegladarka.galeria, bool(u.get("miejsca")), dane["akcja"] == "usun", po)
            if "blad" in w:
                return w
        elif dane.get("akcja") == "przerwij":
            opisy.przerwij()
        return self.opisy_info()

    def opisy_po_starcie(self, opoznienie: float = 1200) -> None:
        i = self.opisy_info()
        if i["auto"] and time.time() - ((i["ostatnio"] or {}).get("czas") or 0) > 20 * 3600:
            t = threading.Timer(opoznienie, lambda: self.zajety() or self.opisy_akcja({"akcja": "start"}))
            t.daemon = True
            t.start()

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
                   "sprawdzanie": "Sprawdzanie plików", "proba": "Próba odtworzenia kopii"}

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
