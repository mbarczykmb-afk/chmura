"""💾 Ile miejsca odzyskał Katalogator: pliki usunięte na stałe z kosza programu i zmniejszone filmy."""

from __future__ import annotations

import time
from pathlib import Path

from . import plik_json

KATALOG: Path | None = None


def dodaj(bajty: int) -> None:
    if not KATALOG or not bajty:
        return
    with plik_json.BLOKADA:
        d = stan()
        m = time.strftime("%Y-%m")
        d["razem"] += int(bajty)
        d["miesiace"][m] = d["miesiace"].get(m, 0) + int(bajty)
        d["od"] = d["od"] or time.strftime("%Y-%m-%d")
        plik_json.zapisz(KATALOG / "odzyskane.json", d)


def stan() -> dict:
    try:
        d = plik_json.czytaj(KATALOG / "odzyskane.json") if KATALOG else None
    except ValueError:
        d = None
    d = d if isinstance(d, dict) else {}
    return {"razem": int(d.get("razem") or 0), "miesiace": dict(d.get("miesiace") or {}), "od": str(d.get("od") or "")}
