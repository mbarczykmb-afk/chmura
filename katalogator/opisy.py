"""🏷 Imiona, oceny, tagi i miejsca zapisane obok zdjęć w standardowych plikach .xmp, żeby czytały je inne programy.

Zdjęcia nie są ruszane: obok „IMG_1.jpg” powstaje „IMG_1.jpg.xmp” (tak robią digiKam i darktable; pola dc:subject,
Iptc4xmpExt:PersonInImage, xmp:Rating, photoshop:City/Country). Pliku .xmp innego programu nigdy nie zmieniamy,
a w naszym zostaje to, co zapisała lokalizacja.py (miejsce i data ustawione ręcznie).
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from xml.sax.saxutils import escape, quoteattr

from . import lokalizacja, miejsca
from .logi import LOG

_PRZERWIJ = threading.Event()
_BLOK = threading.Lock()
STAN = {"trwa": False, "zrobione": 0, "wszystkie": 0, "wynik": None, "blad": ""}
SKROT = "CREATE TABLE IF NOT EXISTS g_xmp (sciezka TEXT PRIMARY KEY, skrot TEXT NOT NULL)"


def _lista(pole: str, wartosci: list[str]) -> str:
    return f"   <{pole}><rdf:Bag>" + "".join(f"<rdf:li>{escape(w)}</rdf:li>" for w in wartosci) + f"</rdf:Bag></{pole}>\n" if wartosci else ""


def blok(o: dict) -> str:
    """rdf:Description z opisem. o: {osoby, tagi, ocena, miasto, kraj, kod}"""
    atr = "".join(f" {k}={quoteattr(str(v))}" for k, v in (("xmp:Rating", o.get("ocena")), ("photoshop:City", o.get("miasto")),
                                                              ("photoshop:Country", o.get("kraj")), ("Iptc4xmpCore:CountryCode", o.get("kod"))) if v)
    slowa = list(dict.fromkeys([*o.get("osoby", []), *o.get("tagi", []), *([o["miasto"]] if o.get("miasto") else []), *([o["kraj"]] if o.get("kraj") else [])]))
    return ('  <rdf:Description rdf:about="" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:xmp="http://ns.adobe.com/xap/1.0/"\n'
            '    xmlns:photoshop="http://ns.adobe.com/photoshop/1.0/" xmlns:Iptc4xmpCore="http://iptc.org/std/Iptc4xmpCore/1.0/xmlns/"\n'
            '    xmlns:Iptc4xmpExt="http://iptc.org/std/Iptc4xmpExt/2008-02-29/" xmlns:katalogator="https://github.com/mbarczykmb-afk/chmura/ns/1.0/"\n'
            f'    katalogator:Opis="1"{atr}>\n' + _lista("dc:subject", slowa) + _lista("Iptc4xmpExt:PersonInImage", o.get("osoby", [])) + "  </rdf:Description>\n")


def zapisz_obok(sciezka: str, o: dict | None) -> str:
    """'zapisany' | 'bez zmian' | 'usuniety' | 'obcy'. o=None: usuwa nasz opis (ręczna lokalizacja i data zostają)."""
    x = lokalizacja._nasz_xmp(sciezka)
    if o is not None and os.path.exists(os.path.splitext(sciezka)[0] + ".xmp"):
        return "obcy"                    # Lightroom i podobne: „IMG_1.xmp” opisuje to samo zdjęcie
    try:
        gps, data = lokalizacja._czytaj_nasz(sciezka)
    except ValueError:
        return "obcy"
    nowy = blok(o) if o else ""
    if not nowy and gps is None and data is None:
        if not os.path.exists(x):
            return "bez zmian"
        os.remove(x)
        return "usuniety"
    tresc = lokalizacja._xmp(gps, data, nowy)
    try:
        with open(x, "rb") as f:
            if f.read() == tresc:
                return "bez zmian"
    except FileNotFoundError:
        pass
    lokalizacja._zapisz_tresc(x, tresc)
    return "zapisany" if o else "usuniety"


def zbierz(galeria, same_miejsca: bool = False) -> dict[str, dict]:
    """{ścieżka: opis} dla zdjęć i filmów, o których program coś wie."""
    from .wyprawy import _nazwy_krajow
    kraje = _nazwy_krajow()
    db = galeria._db()
    try:
        w, arg = galeria._warunek()
        pliki = db.execute(f"SELECT sciezka, lat, lon FROM pliki WHERE rodzaj IN ('zdjecie','film') {w}", arg).fetchall()
        tabele = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        osoby: dict[str, list] = {}
        if "g_twarze" in tabele:
            for sc, n in db.execute("SELECT DISTINCT t.sciezka, o.nazwa FROM g_twarze t JOIN g_osoby o ON o.id=t.osoba WHERE o.nazwa != '' AND o.ukryta = 0 ORDER BY o.nazwa"):
                osoby.setdefault(sc, []).append(n)
        oceny = {r[0]: (r[1], [t for t in r[2].split(";") if t]) for r in db.execute("SELECT sciezka, ocena, tagi FROM g_oceny")} if "g_oceny" in tabele else {}
    finally:
        db.close()
    out = {}
    for sc, lat, lon in pliki:
        ocena, tagi = oceny.get(sc, (0, []))
        o = {"osoby": osoby.get(sc, []), "tagi": tagi, "ocena": ocena}
        if not (o["osoby"] or tagi or ocena or same_miejsca and lat is not None):
            continue
        if lat is not None:
            e = miejsca.etykieta(lat, lon)
            kod = e[1:] if e.startswith("@") else "PL"
            o.update(kod=kod, kraj="Polska" if kod == "PL" else kraje.get(kod, ""), miasto="" if e.startswith("@") else e)
        out[sc] = o
    return out


def _zapisz_wszystkie(galeria, same_miejsca: bool) -> dict:
    opisy = zbierz(galeria, same_miejsca)
    db = galeria._db()
    licz = {"zapisany": 0, "usuniety": 0, "obcy": 0, "blad": 0}
    try:
        db.execute(SKROT)
        znane = dict(db.execute("SELECT sciezka, skrot FROM g_xmp"))
        skrot = {sc: hashlib.md5(json.dumps(o, sort_keys=True).encode()).hexdigest() for sc, o in opisy.items()}
        do = [(sc, opisy[sc]) for sc, s in skrot.items() if znane.get(sc) != s] + [(sc, None) for sc in znane if sc not in opisy]
        STAN["wszystkie"] = len(do)
        for nr, (sc, o) in enumerate(do, 1):
            if _PRZERWIJ.is_set():
                break
            try:
                if o is None and not os.path.isdir(os.path.dirname(sc)):
                    continue                        # odłączony dysk: sprawdzimy następnym razem
                w = zapisz_obok(sc, o) if o is None or os.path.exists(sc) else "blad"
            except OSError as e:
                w = "blad"
                LOG.info("Opis XMP %s: %s", sc, e)
            licz[w] = licz.get(w, 0) + 1
            if w != "blad":
                if o is None:
                    db.execute("DELETE FROM g_xmp WHERE sciezka=?", (sc,))
                else:
                    db.execute("INSERT OR REPLACE INTO g_xmp VALUES (?,?)", (sc, skrot[sc]))
            STAN["zrobione"] = nr
            if nr % 200 == 0:
                db.commit()
        db.commit()
    finally:
        db.commit()
        db.close()
    return {**licz, "razem": len(opisy), "przerwane": _PRZERWIJ.is_set(), "czas": time.time()}


def _usun_wszystkie(galeria) -> dict:
    db = galeria._db()
    n = 0
    try:
        db.execute(SKROT)
        lista = [r[0] for r in db.execute("SELECT sciezka FROM g_xmp")]
        STAN["wszystkie"] = len(lista)
        for nr, sc in enumerate(lista, 1):
            if _PRZERWIJ.is_set():
                break
            try:
                if not os.path.isdir(os.path.dirname(sc)):
                    continue
                n += zapisz_obok(sc, None) == "usuniety"
                db.execute("DELETE FROM g_xmp WHERE sciezka=?", (sc,))
            except OSError:
                pass
            STAN["zrobione"] = nr
    finally:
        db.commit()
        db.close()
    return {"usuniety": n, "usuwanie": True, "czas": time.time()}


def start(galeria, same_miejsca: bool = False, usun: bool = False, po=None) -> dict:
    with _BLOK:
        if STAN["trwa"]:
            return {"blad": "Zapisywanie opisów już trwa."}
        _PRZERWIJ.clear()
        STAN.update(trwa=True, zrobione=0, wszystkie=0, wynik=None, blad="")

    def praca():
        try:
            STAN["wynik"] = _usun_wszystkie(galeria) if usun else _zapisz_wszystkie(galeria, same_miejsca)
            if po:
                po(STAN["wynik"])
        except Exception as e:  # noqa: BLE001
            LOG.exception("Opisy XMP")
            STAN["blad"] = str(e)
        finally:
            STAN["trwa"] = False
    threading.Thread(target=praca, daemon=True, name="opisy-xmp").start()
    return {"ok": True}


def przerwij() -> None:
    _PRZERWIJ.set()
