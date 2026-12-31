"""Powiadomienie o nowej wersji: sprawdza najnowsze wydanie na GitHubie (najwyżej co 12 h).

Wysyłane jest tylko zwykłe zapytanie o listę wydań (bez żadnych danych o Tobie i Twoich plikach).
Sprawdzanie można wyłączyć w „O programie”.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from . import __version__
from . import plik_json
from .logi import LOG

REPO = "mbarczykmb-afk/chmura"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
CO_ILE = 12 * 3600


def wersja_krotka(tekst: str) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", tekst or "")[:3]) or (0,)


def _ustawienia(katalog: Path) -> dict:
    """program.json: folder kopii, PIN/sekret telefonu, klucz mostu, Podróże… (bezpieczny odczyt — plik_json)."""
    d = plik_json.czytaj(Path(katalog) / "program.json")
    return d if isinstance(d, dict) else {}


def zapisz_ustawienia(katalog: Path, **zmiany) -> dict:
    return plik_json.zmien(Path(katalog) / "program.json", **zmiany)


def wlaczone(katalog: Path) -> bool:
    return _ustawienia(katalog).get("sprawdzaj_aktualizacje", True)


def adres_instalatora(wersja: str) -> str:
    return f"https://github.com/{REPO}/releases/download/v{wersja}/Katalogator-Setup-{wersja}.exe"


def _pobierz_info(timeout: float = 6) -> dict:
    req = urllib.request.Request(API, headers={"Accept": "application/vnd.github+json",
                                               "User-Agent": f"Katalogator/{__version__}"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def sprawdz(katalog: Path, wymus: bool = False, pobierz=None) -> dict:
    """{"biezaca", "najnowsza", "nowa": bool, "url_instalatora", "url_strony", "opis", "blad"}."""
    wynik = {"biezaca": __version__, "najnowsza": None, "nowa": False, "url_instalatora": None,
             "url_strony": f"https://github.com/{REPO}/releases", "opis": "", "blad": None,
             "wlaczone": wlaczone(katalog)}
    if not wymus and not wynik["wlaczone"]:
        return wynik
    pamiec = katalog / "aktualizacje.json"
    try:
        zapis = json.loads(pamiec.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        zapis = {}
    if not wymus and zapis.get("czas", 0) > time.time() - CO_ILE and zapis.get("info"):
        info = zapis["info"]
    else:
        try:
            info = (pobierz or _pobierz_info)()
            pamiec.write_text(json.dumps({"czas": time.time(), "info": info}), encoding="utf-8")
        except Exception as e:  # brak internetu, brak wydań (404), limit zapytań…
            LOG.info("Nie udało się sprawdzić aktualizacji: %s", e)
            wynik["blad"] = "Nie udało się sprawdzić (brak internetu albo jeszcze brak wydań)."
            return wynik
    tag = info.get("tag_name") or ""
    wynik["najnowsza"] = tag.lstrip("v")
    wynik["nowa"] = wersja_krotka(tag) > wersja_krotka(__version__)
    if wynik["nowa"] and not wymus and wynik["najnowsza"] == _ustawienia(katalog).get("pomin_wersje"):
        wynik["nowa"] = False           # z tej wersji użytkownik wrócił do poprzedniej
    wynik["url_strony"] = info.get("html_url") or wynik["url_strony"]
    wynik["opis"] = (info.get("body") or "")[:1500]
    for a in info.get("assets") or []:
        if re.search(r"setup.*\.exe$", a.get("name", ""), re.I):
            wynik["url_instalatora"] = a.get("browser_download_url")
    return wynik


def pobierz_i_uruchom(url: str, postep=None, przerwij=None) -> Path:
    """Pobiera instalator do katalogu tymczasowego i uruchamia go (program potem się zamyka)."""
    if not url or not url.startswith("https://github.com/"):
        raise ValueError("Nieprawidłowy adres instalatora.")
    cel = Path(tempfile.gettempdir()) / os.path.basename(url.split("?")[0])
    req = urllib.request.Request(url, headers={"User-Agent": f"Katalogator/{__version__}"})
    with urllib.request.urlopen(req, timeout=30) as r, open(cel, "wb") as f:
        razem = int(r.headers.get("Content-Length") or 0)
        pobrane = 0
        while True:
            if przerwij is not None and przerwij.is_set():
                raise InterruptedError("Przerwano pobieranie.")
            k = r.read(1 << 20)
            if not k:
                break
            f.write(k)
            pobrane += len(k)
            if postep:
                postep("pobieranie instalatora", pobrane, razem, pobrane)
    if sys.platform == "win32":
        uruchom_instalator(cel)
    LOG.info("Uruchomiono instalator %s", cel)
    return cel


# Windows odmówił uruchomienia: 4551 — Inteligentna kontrola aplikacji (Smart App Control) / App Control,
# 1260 — zasady grupy, 225 — program antywirusowy
ZABLOKOWANE = {4551, 1260, 225}


def uruchom_instalator(cel: Path, popen=subprocess.Popen) -> None:
    try:
        popen([str(cel)], close_fds=True)
    except OSError as e:
        if getattr(e, "winerror", None) not in ZABLOKOWANE:
            raise
        LOG.warning("Windows zablokował instalator %s: %s", cel, e)
        try:  # pokaż pobrany plik — po zmianie ustawień wystarczy go uruchomić
            popen(["explorer", "/select,", str(cel)], close_fds=True)
        except OSError:
            pass
        raise OSError(
            "Windows zablokował instalator, bo nie ma on podpisu cyfrowego (Inteligentna kontrola aplikacji / "
            "Smart App Control). Nowa wersja jest już pobrana: " + str(cel) + ". Aby ją zainstalować: Ustawienia → "
            "Prywatność i zabezpieczenia → Zabezpieczenia Windows → Kontrola aplikacji i przeglądarki → "
            "Ustawienia Inteligentnej kontroli aplikacji → Wyłączone, a potem uruchom ten plik (folder właśnie się "
            "otworzył). Uwaga: przy włączonej kontroli Windows blokuje też sam Katalogator.") from e
