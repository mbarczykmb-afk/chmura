"""Praca w tle: skan, duplikaty, miniatury, plan i wykonanie, raport."""

from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import (__version__, aktualizacje, analiza, autorzy, duplikaty, dyski, filmy, kategorie, kontrola,
               logi, planista, podroze, projekty, przychodzace, raport, reguly, skaner, stabilnosc, twarze, wykonawca,
               zdjecia_wypraw, znikniete)
from .logi import LOG
from .pomocnicze import START, zapytania_w_toku


class Praca:
    """Część klasy Stan (patrz aplikacja.py)."""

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
            w += znikniete.do_raportu(self)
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

    def _pobrane(self) -> Path:
        return next((p for p in (Path.home() / "Downloads", Path.home() / "Pobrane", Path.home() / "Desktop") if p.is_dir()), self.katalog)

    def zapisz_znikniete(self) -> Path:
        plik = self._pobrane() / f"Katalogator-znikniete-{time.strftime('%Y%m%d-%H%M%S')}.csv"
        plik.write_text(znikniete.csv(self), encoding="utf-8", newline="")
        if sys.platform == "win32":
            subprocess.Popen(["explorer", "/select,", str(plik)])
        return plik

    def zapisz_raport(self, opis: str = "") -> Path:
        folder = self._pobrane()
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

    def wroc_do_poprzedniej(self, zamknij) -> str | None:
        """↩ Poprzednia wersja programu z GitHuba; nowsza, z której wracasz, nie będzie sama proponowana."""
        w = kontrola.poprzednia(self.katalog)
        if not w:
            return "Nie znam poprzedniej wersji programu."
        blad = self.zainstaluj_aktualizacje(aktualizacje.adres_instalatora(w), zamknij)
        if not blad:
            aktualizacje.zapisz_ustawienia(self.katalog, pomin_wersje=__version__)
        return blad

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
