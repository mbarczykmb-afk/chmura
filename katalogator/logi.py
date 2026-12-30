"""Zapis błędów i zdarzeń do pliku oraz raport diagnostyczny do wysłania.

Plik: %LOCALAPPDATA%\\Katalogator\\logi\\katalogator.log (rotowany: 1 MB × 4 pliki).
Nieobsłużone wyjątki (także w wątkach) trafiają do dziennika zamiast okienka Windows.
"""

from __future__ import annotations

import re
import logging
import logging.handlers
import os
import platform
import sys
import threading
import time
from pathlib import Path

LOG = logging.getLogger("katalogator")
_plik: Path | None = None


def konfiguruj(katalog: Path) -> Path:
    """Ustawia zapis do pliku (idempotentne). Zwraca ścieżkę dziennika."""
    global _plik
    folder = Path(katalog) / "logi"
    folder.mkdir(parents=True, exist_ok=True)
    plik = folder / "katalogator.log"
    if _plik == plik:
        return plik
    for h in list(LOG.handlers):
        if isinstance(h, logging.handlers.RotatingFileHandler):
            LOG.removeHandler(h)
            h.close()
    h = logging.handlers.RotatingFileHandler(plik, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s [%(threadName)s] %(message)s"))
    LOG.addHandler(h)
    LOG.setLevel(logging.INFO)
    LOG.propagate = False
    _plik = plik

    def hak(typ, wart, tb):
        LOG.critical("Nieobsłużony błąd", exc_info=(typ, wart, tb))

    def hak_watku(a):
        if a.exc_type is not SystemExit:
            LOG.critical("Nieobsłużony błąd w wątku %s", a.thread.name if a.thread else "?",
                         exc_info=(a.exc_type, a.exc_value, a.exc_traceback))

    sys.excepthook = hak
    threading.excepthook = hak_watku
    return plik


def plik() -> Path | None:
    return _plik


_WOLNE = re.compile(r"^(\S+ \S+) .*Wolne zapytanie: (\S+ \S+) — ([\d.]+) s$")


def zwin_powtorki(linie: list[str]) -> list[str]:
    """Kolejne wolne zapytania o to samo w jednej linii, żeby setki powtórek nie zasłaniały reszty."""
    out: list[str] = []
    i = 0
    while i < len(linie):
        m = _WOLNE.match(linie[i])
        j, czasy = i + 1, [float(m[3])] if m else []
        while m and j < len(linie) and (n := _WOLNE.match(linie[j])) and n[2] == m[2]:
            czasy.append(float(n[3])); koniec = n[1]; j += 1
        out.append(f"{m[1]} – {koniec} Wolne zapytanie: {m[2]} — {len(czasy)} razy, {min(czasy)}–{max(czasy)} s" if len(czasy) > 1 else linie[i])
        i = j
    return out


def ogon(linie: int = 400, zwin: bool = False) -> str:
    """Ostatnie linie dziennika (także z poprzedniego pliku po rotacji)."""
    if not _plik:
        return ""
    teksty = []
    for p in (_plik.with_name(_plik.name + ".1"), _plik):
        try:
            teksty.append(p.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            pass
    wszystkie = "".join(teksty).splitlines()
    return "\n".join((zwin_powtorki(wszystkie) if zwin else wszystkie)[-linie:])


def system() -> dict:
    return {
        "system": platform.platform(),
        "python": platform.python_version(),
        "exe": bool(getattr(sys, "frozen", False)),
        "sciezka_programu": sys.executable,
        "czas": time.strftime("%Y-%m-%d %H:%M:%S"),
        "strefa": time.strftime("%z"),
        "jezyk": os.environ.get("LANG") or "",
    }
