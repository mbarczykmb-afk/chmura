"""🧰 Ustawienia: kopia do pliku i przywracanie, historia zmian z cofaniem, „Czy wszystko działa”.

Kopia i historia nigdy nie zawierają haseł, PIN-u ani kluczy (SEKRETY): po przywróceniu na nowym komputerze wpisuje się je ponownie.
"""
from __future__ import annotations

import io
import json
import logging
import os
import re
import shutil
import time
import zipfile
from pathlib import Path

from . import __version__, aktualizacje, filmy, plik_json, podroze

LOG = logging.getLogger("katalogator.serwis")
SEKRETY = {"pin_telefonu", "sekret_telefonu", "most_klucz", "most_adres", "zdalna_biblioteka"}
ULOTNE = {"odzysk", "kopia_ostatnia", "sprawdzanie_ostatnie", "proba_ostatnia", "kopia_braki", "pomin_wersje", "port_okna", "ostatni_skan", "ostatnio", "utworzono", "twarze_ostatnie"}
WZORY = ("program.json", "reguly.json", "autorzy.json", "ostatni.json", "przegladarka/ustawienia.json", "przegladarka/zestawy.json", "projekty/*/projekt.json",
         "podroze/wyspa-*.json", "podroze/odrzucone.json", "podroze/dane/koszty.json")
_DOZWOLONE = re.compile(r"program\.json|reguly\.json|ostatni\.json|przegladarka/(ustawienia|zestawy)\.json|projekty/[\w\-]{1,80}/projekt\.json|podroze/(wyspa-(madera|majorka)|odrzucone|dane/koszty)\.json")


# --- 💾 kopia ustawień -----------------------------------------------------------------------------------------------------
def kopia(katalog, okno: dict | None = None) -> bytes:
    """ZIP z ustawieniami. `okno` — wygląd zapamiętany w oknie programu (localStorage)."""
    kat, b = Path(katalog), io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("opis.json", json.dumps({"program": "Katalogator", "wersja": __version__, "czas": time.strftime("%Y-%m-%d %H:%M")}))
        for w in WZORY:
            for f in sorted(kat.glob(w)):
                d = plik_json.czytaj(f)
                if isinstance(d, dict):
                    d = {k: v for k, v in d.items() if k not in SEKRETY and not (f.name == "program.json" and k in ULOTNE)}
                z.writestr(f.relative_to(kat).as_posix(), json.dumps(d, ensure_ascii=False, indent=1))
        z.writestr("okno.json", json.dumps({str(k): str(v) for k, v in (okno or {}).items() if "token" not in str(k).lower()}, ensure_ascii=False))
    return b.getvalue()


def przywroc(katalog, dane: bytes) -> dict:
    """Wgrywa kopię. Sekrety i bieżące zadania tego komputera zostają; poprzednie pliki trafiają do <dane>/ustawienia-przed-<czas>."""
    kat = Path(katalog)
    try:
        z = zipfile.ZipFile(io.BytesIO(dane))
        if json.loads(z.read("opis.json")).get("program") != "Katalogator":
            raise ValueError
        pliki = {}
        for i in z.infolist():
            if _DOZWOLONE.fullmatch(i.filename) and i.file_size < 20 << 20:
                pliki[i.filename] = json.loads(z.read(i))
        okno = json.loads(z.read("okno.json"))
    except (zipfile.BadZipFile, KeyError, ValueError, AttributeError):
        return {"blad": "To nie jest kopia ustawień Katalogatora."}
    stare = kat / f"ustawienia-przed-{time.strftime('%Y%m%d-%H%M%S')}"
    for n, d in pliki.items():
        cel = kat / n
        if cel.is_file():
            (stare / n).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(cel, stare / n)
        if n == "program.json":
            d = {**d, **{k: v for k, v in (plik_json.czytaj(cel) or {}).items() if k in SEKRETY | ULOTNE}}
        cel.parent.mkdir(parents=True, exist_ok=True)
        plik_json.zapisz(cel, d)
    return {"ok": True, "plikow": len(pliki), "okno": {k: v for k, v in okno.items() if isinstance(v, str)}}


# --- 🕘 historia zmian -----------------------------------------------------------------------------------------------------
NAZWY = {"motyw": "Motyw", "sprawdzaj_aktualizacje": "Sprawdzanie aktualizacji", "kopia": "Kopia zapasowa", "podroze": "Podróże", "telefon_auto": "Telefon",
         "twarze_silnik": "Rozpoznawanie twarzy", "twarze_wersja": "Wersja rozpoznawania twarzy", "auto": "Samoczynne odświeżanie", "co_godzin": "Odświeżanie co ile godzin", "zestawy": "Dyski Przeglądarki",
         "aktywny": "Aktywny zestaw dysków", "nazwa": "Nazwa projektu", "notatki": "Notatki", "zrodla": "Foldery źródłowe", "cel": "Biblioteka",
         "przychodzace": "Foldery przychodzące", "dom": "Miejsce zamieszkania", "harmonogram": "Harmonogram", "reguly": "Własne reguły", "powiadomienia": "Powiadomienia"}
MAKS_HISTORII = 100


def sledz_zmiany(katalog) -> None:
    """Od tej chwili każda zmiana pliku ustawień zostawia wpis: co było i co jest."""
    kat = Path(katalog).resolve()

    def po(plik: Path, stare, nowe) -> None:
        try:
            n = plik.resolve().relative_to(kat).as_posix()
        except ValueError:
            return
        if not _DOZWOLONE.fullmatch(n) or n.startswith("podroze/") or n == "ostatni.json" or not isinstance(stare, dict) or not isinstance(nowe, dict):
            return
        zm = {k: [stare.get(k), nowe.get(k)] for k in {*stare, *nowe} - SEKRETY - ULOTNE if stare.get(k) != nowe.get(k)}
        if not zm:
            return
        h = historia(kat)
        t = time.time()
        if h and h[0]["plik"] == n and set(h[0]["zmiany"]) == set(zm) and t - h[0]["czas"] < 5:   # ta sama opcja klikana kilka razy z rzędu
            zm = {k: [h[0]["zmiany"][k][0], v[1]] for k, v in zm.items()}
            h.pop(0)
        plik_json._zapisz_plik(kat / "historia-ustawien.json", json.dumps([{"id": f"{t:.3f}", "czas": t, "plik": n, "zmiany": zm}, *h][:MAKS_HISTORII], ensure_ascii=False))
    plik_json.PO_ZAPISIE[str(kat)] = po


def historia(katalog) -> list[dict]:
    d = plik_json.czytaj(Path(katalog) / "historia-ustawien.json")
    return d if isinstance(d, list) else []


def historia_opis(katalog) -> list[dict]:
    def k(v):
        t = "włączone" if v is True else "wyłączone" if v is False else "nie ustawiono" if v in (None, "", [], {}) else v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
        return t if len(t) <= 90 else t[:87] + "…"
    return [{"id": h["id"], "czas": h["czas"], "gdzie": "Przeglądarka" if h["plik"].startswith("przeg") else "Projekt" if h["plik"].startswith("proj") else "Program",
             "zmiany": [{"co": NAZWY.get(n, n), "bylo": k(a), "jest": k(b)} for n, (a, b) in h["zmiany"].items()]} for h in historia(katalog)]


def cofnij(katalog, id_: str) -> dict:
    h = next((x for x in historia(katalog) if x["id"] == id_), None)
    if not h or not _DOZWOLONE.fullmatch(h["plik"]):
        return {"blad": "Nie ma już tej zmiany w historii."}
    p = Path(katalog) / h["plik"]
    with plik_json.BLOKADA:
        d = plik_json.czytaj(p)
        if d is None:
            return {"blad": "Tego projektu już nie ma."}
        for k, (stare, _) in h["zmiany"].items():
            if stare is None:
                d.pop(k, None)
            else:
                d[k] = stare
        plik_json.zapisz(p, d)
    return {"ok": True}


# --- 🩺 czy wszystko działa ---------------------------------------------------------------------------------------------------
def diagnostyka(stan) -> list[dict]:
    """[{nazwa, stan: ok|uwaga|blad, opis, rada}] — same odczyty, niczego nie zmienia."""
    w: list[dict] = []

    def d(nazwa, st, opis, rada=""):
        w.append({"nazwa": nazwa, "stan": st, "opis": opis, "rada": rada})

    def sprawdz(nazwa, f):
        try:
            f()
        except Exception as e:  # noqa: BLE001 — jedna nieudana kontrola nie zatrzymuje reszty
            LOG.exception("Kontrola: %s", nazwa)
            d(nazwa, "uwaga", f"Nie udało się sprawdzić: {e}")

    def dyski():
        foldery = stan.przegladarka.wszystkie_foldery()
        if not foldery:
            return d("Dyski Przeglądarki", "uwaga", "Nie dodano żadnego folderu.", "Przeglądarka → Dyski i foldery → dodaj folder ze zdjęciami.")
        brak = [f for f in foldery if not os.path.isdir(f)]
        d("Dyski Przeglądarki", "blad" if brak else "ok", "Niedostępne: " + ", ".join(brak) if brak else f"Dostępne: {len(foldery)}",
          "Podłącz dysk albo włącz NAS. Zdjęcia nie zginęły, program tylko ich teraz nie widzi." if brak else "")

    def miejsce():
        for f in dict.fromkeys(x for x in (stan.ustawienia.get("cel"), str(stan.katalog)) if x and os.path.isdir(x)):
            u = shutil.disk_usage(f)
            p = u.free / u.total
            d(f"Wolne miejsce: {f}", "blad" if u.free < 2 << 30 else "uwaga" if p < .08 else "ok", f"{u.free / (1 << 30):.0f} GB z {u.total / (1 << 30):.0f} GB",
              "Zwolnij miejsce: Sprzątanie → Największe pliki." if p < .08 else "")

    def skan():
        o = stan.przegladarka.opis()
        t = o.get("ostatni_skan")
        if o.get("blad"):
            d("Odświeżanie zdjęć", "blad", o["blad"], "Kliknij „Dograj nowe” w Przeglądarce.")
        elif not t:
            d("Odświeżanie zdjęć", "uwaga", "Przeglądarka jeszcze nie przejrzała folderów.", "Kliknij „Dograj nowe”.")
        else:
            h = (time.time() - t) / 3600
            d("Odświeżanie zdjęć", "ok" if h < 72 else "uwaga", f"Ostatnio {h:.0f} h temu", "" if h < 72 else "Kliknij „Dograj nowe” albo włącz samoczynne odświeżanie.")

    def telefon():
        s = stan.serwer_tel
        if s is None:
            return d("Telefon", "uwaga", "Udostępnianie jest wyłączone.", "Ustawienia → Telefon → Włącz.")
        a = s.adresy()
        ts = [x for x in a if re.match(r"http://100\.(6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.", x)]
        d("Telefon", "ok" if a else "blad", f"Włączony, adresów: {len(a)}" if a else "Komputer nie ma adresu w sieci.", "" if a else "Sprawdź Wi-Fi albo kabel sieciowy.")
        d("Tailscale (dostęp poza domem)", "ok" if ts else "uwaga", "Działa" if ts else "Nie widzę adresu Tailscale.", "" if ts else "Uruchom Tailscale na komputerze i w telefonie. W domu nie jest potrzebny.")

    def kopie():
        k = stan.kopia_info()
        o = k.get("ostatnia")
        if not k["folder"]:
            return d("Kopia zapasowa", "uwaga", "Nie ustawiono drugiej kopii biblioteki.", "Ustawienia → Kopia zapasowa → wybierz folder na innym dysku.")
        dni = (time.time() - o["czas"]) / 86400 if o else None
        zle = not k["dostepny"] or dni is None or dni > 14
        d("Kopia zapasowa", "uwaga" if zle else "ok", "Folder kopii jest niedostępny." if not k["dostepny"] else "Jeszcze nie wykonana." if dni is None else f"Ostatnia {dni:.0f} dni temu",
          "Podłącz dysk i kliknij „Kopiuj teraz”." if zle else "")
        if k["problemy"]:
            d("Uszkodzone pliki", "blad", f"Do sprawdzenia: {k['problemy']}", "Ustawienia → Kopia zapasowa → Problemy.")

    def wideo():
        f = filmy.ffmpeg()
        d("Filmy", "ok" if f else "uwaga", "Odtwarzanie i przerabianie działa" if f else "Brak składnika ffmpeg: część filmów się nie odtworzy.", "" if f else "Zainstaluj program z pliku Setup, a nie samego exe.")

    def wyprawy_():
        n = podroze.liczba_wypraw(podroze.folder_danych(stan.katalog) / "sample-trips.json")
        d("Podróże", "ok" if n else "uwaga", f"Wypraw: {n}", "" if n else "Podróże → Nowe → Dodaj brakujące wyprawy.")

    def wersja():
        i = aktualizacje._pobierz_info(4)
        n = str(i.get("tag_name") or "").lstrip("v")
        swieza = [int(x) for x in re.findall(r"\d+", n)] <= [int(x) for x in re.findall(r"\d+", __version__)]
        d("Wersja programu", "ok" if swieza else "uwaga", f"{__version__}" + ("" if swieza else f", dostępna {n}"), "" if swieza else "Ustawienia → Aktualizacje → Sprawdź teraz.")
    for n, f in (("Dyski", dyski), ("Wolne miejsce", miejsce), ("Odświeżanie", skan), ("Telefon", telefon), ("Kopia", kopie), ("Filmy", wideo), ("Podróże", wyprawy_), ("Wersja", wersja)):
        sprawdz(n, f)
    return w
