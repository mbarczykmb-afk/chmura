"""Drobne rzeczy wspólne dla okna programu: autostart z Windows, zapytania w toku."""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

from . import analiza, duplikaty
from .logi import LOG


UI = Path(__file__).parent / "ui"
START = time.time()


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
