"""🧷 Własne reguły porządkowania: „zrzuty ekranu → Zdjęcia/Zrzuty ekranu/{rok}”.

Pierwsza pasująca reguła wygrywa z automatem; Twoja decyzja przy konkretnym pliku (dokument, śmieci, zdjęcie) wygrywa
z regułą. Reguły są wspólne dla wszystkich projektów."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from . import plik_json

TYPY = {"zrzut": "Zrzut ekranu", "nazwa": "Nazwa pliku zawiera", "folder": "Folder na dysku zawiera", "rozszerzenie": "Rozszerzenie pliku", "aparat": "Aparat zawiera"}
RODZAJE = {"": "Zdjęcia i filmy", "zdjecie": "Tylko zdjęcia", "film": "Tylko filmy"}
_ZRZUT = re.compile(r"(^|[\W_])(screen[ _-]?shot|zrzut[ _-]?(ekranu)?|screen[ _-]?cap|screenrecord\w*|screen[ _-]?recording|nagranie[ _-]?ekranu|captura)", re.I)


def _plik(katalog) -> Path:
    return Path(katalog) / "reguly.json"


def wczytaj(katalog) -> list[dict]:
    d = plik_json.czytaj(_plik(katalog)) or {}
    return [r for r in d.get("reguly") or [] if isinstance(r, dict) and r.get("typ") in TYPY and r.get("folder")]


def zapisz(katalog, reguly) -> dict:
    from . import planista
    w = []
    for r in reguly if isinstance(reguly, list) else []:
        typ, tekst = str(r.get("typ") or ""), " ".join(str(r.get("tekst") or "").split())[:100]
        # {rok} i {miesiąc} przechodzą przez czyszczenie nazw bez zmian — nawiasy klamrowe są dozwolone w Windows
        folder = planista.czysta_sciezka(str(r.get("folder") or ""))[:180]
        if typ not in TYPY:
            return {"blad": "Nieznany rodzaj reguły."}
        if typ != "zrzut" and not tekst:
            return {"blad": f"Uzupełnij pole „{TYPY[typ]}”."}
        if not folder:
            return {"blad": "Podaj folder, do którego mają trafiać pliki."}
        if folder.split("/")[0].lower() == "odłożone":
            return {"blad": "Folder „Odłożone” to kosz programu. Wybierz inny."}
        w.append({"typ": typ, "tekst": tekst, "rodzaj": str(r.get("rodzaj") or "") if r.get("rodzaj") in RODZAJE else "", "folder": folder, "wl": bool(r.get("wl", True))})
    plik_json.zapisz(_plik(katalog), {"reguly": w[:50]})
    return {"reguly": w[:50]}


def pasuje(r: dict, p: dict) -> bool:
    if not r.get("wl", True) or p["rodzaj"] not in ("zdjecie", "film") or (r.get("rodzaj") and r["rodzaj"] != p["rodzaj"]):
        return False
    sc = p["sciezka"].replace("\\", "/")
    folder, _, nazwa = sc.rpartition("/")
    t = r.get("tekst", "").lower()
    if r["typ"] == "zrzut":
        return bool(_ZRZUT.search(nazwa) or _ZRZUT.search(folder.rsplit("/", 1)[-1]))
    if r["typ"] == "rozszerzenie":
        return nazwa.lower().rpartition(".")[2] in [x.strip(" .*") for x in re.split(r"[,; ]+", t)]
    return t in {"nazwa": nazwa, "folder": folder, "aparat": p.get("aparat") or ""}[r["typ"]].lower()


def folder(reguly: list[dict], p: dict) -> str | None:
    """Docelowy folder pliku według pierwszej pasującej reguły albo None."""
    r = next((x for x in reguly if pasuje(x, p)), None)
    if not r:
        return None
    from . import planista
    try:
        d = datetime.fromisoformat(p["data"][:19]) if p.get("data") else datetime.fromtimestamp(p["mtime"])
    except (ValueError, OSError):
        d = datetime.fromtimestamp(p["mtime"])
    f = re.sub(r"\{rok\}", str(d.year), r["folder"], flags=re.I)
    return re.sub(r"\{miesi[ąa]c\}", planista.MIESIACE[d.month - 1], f, flags=re.I)
