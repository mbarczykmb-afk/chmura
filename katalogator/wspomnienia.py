"""✨ Wspomnienia z wyprawy: kto na niej był, najlepsze zdjęcia i krótki film (mapa z trasą, dni, zdjęcia).

Wszystko liczone na tym komputerze. Z internetu idą tylko kafelki mapy OpenStreetMap do filmu; bez nich mapa ma gładkie tło."""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import html
import io
import logging
import math
import os
import re
import threading
import time
import urllib.request
from collections import defaultdict
from pathlib import Path

from . import analiza, plik_json, podroze, skaner, zdjecia_wypraw

LOG = logging.getLogger("katalogator.wspomnienia")
MIESIACE = "stycznia lutego marca kwietnia maja czerwca lipca sierpnia września października listopada grudnia".split()
DNI = "poniedziałek wtorek środa czwartek piątek sobota niedziela".split()


# --- 👤 kto był na wyprawie -------------------------------------------------------------------------------------------------------
def podpisane_twarze(stan, bazy=None) -> dict[str, dict[str, list[tuple]]]:
    """baza → ścieżka → [(imię, twarz, na wprost)] osób z imieniem i nieukrytych; z samych indeksów, bez wektorów i miniatur."""
    from . import twarze
    wynik = {}
    for k, plik in bazy or zdjecia_wypraw.bazy(stan):
        db = skaner.otworz_baze(plik)
        d: dict[str, list] = {}
        try:
            twarze.przygotuj(db)
            for o, nazwa, okladka in db.execute("SELECT id, nazwa, okladka FROM g_osoby WHERE nazwa != '' AND ukryta=0").fetchall():
                for t, sc, przod in db.execute("""SELECT t.id, t.sciezka, CASE WHEN t.id=? THEN 9 ELSE coalesce(p.przod, 0) * (0.2 + 0.8 * coalesce(e.oczy, 0.5)) END
                                                  FROM g_twarze t INDEXED BY g_twarze_lista LEFT JOIN g_twarze_przod p ON p.id=t.id
                                                  LEFT JOIN g_twarze_oczy e ON e.id=t.id WHERE t.osoba=?""", (okladka, o)):
                    d.setdefault(sc, []).append((nazwa, t, przod))
        finally:
            db.close()
        wynik[k] = d
    return wynik


def uczestnicy(zdj: list[tuple], podpisane: dict, ile: int = 12) -> list[dict]:
    """Osoby ze zdjęć jednej wyprawy: imię, liczba zdjęć i ich najlepsza twarz (otwarte oczy, na wprost) właśnie z tego wyjazdu."""
    osoby: dict[str, dict] = {}
    for z in zdj:
        for nazwa, t, przod in {x[0].casefold(): x for x in podpisane.get(z[4], {}).get(z[1], ())}.values():
            o = osoby.setdefault(nazwa.casefold(), {"nazwa": nazwa, "n": 0, "_p": -1.0})
            o["n"] += 1
            if przod > o["_p"]:
                o.update(_p=przod, twarz=f"api/library-twarz?id={t}" + (f"&b={z[4]}" if z[4] else ""))
    return [{k: v for k, v in o.items() if k != "_p"} for o in sorted(osoby.values(), key=lambda o: (-o["n"], o["nazwa"]))][:ile]


def twarz(stan, id_: int, baza: str, ukryte=()) -> bytes | None:
    plik = dict(zdjecia_wypraw.bazy(stan)).get(baza)
    if not plik:
        return None
    db = skaner.otworz_baze(plik)
    try:
        # tylko osoby podpisane: lista wypraw nie pokazuje nikogo innego
        r = db.execute("SELECT t.miniatura, t.sciezka FROM g_twarze t JOIN g_osoby o ON o.id=t.osoba WHERE t.id=? AND o.nazwa != '' AND o.ukryta=0", (id_,)).fetchone()
        return r[0] if r and r[1] not in ukryte else None
    finally:
        db.close()


# --- ⭐ najlepsze zdjęcia ----------------------------------------------------------------------------------------------------------
CHWILA = 120          # tyle sekund przerwy zaczyna nową „chwilę” (seria ujęć tego samego)
DO_OCENY = 160        # tyle zdjęć najwyżej otwieramy
PODOBNE_BITY = 10
_NAJ: dict = {}
_BLOK = threading.Lock()


def _s(data: str) -> float:
    try:
        return dt.datetime.fromisoformat(str(data)[:19].replace(" ", "T")).timestamp()
    except ValueError:
        return 0.0


def _wstepnie(stan, zdj: list[tuple]) -> dict[tuple, float]:
    """Punkty z tego, co już wiadomo: gwiazdki, ulubione, twarze na wprost."""
    from . import twarze
    p: dict[tuple, float] = defaultdict(float)
    wg = defaultdict(set)
    for z in zdj:
        wg[z[4]].add(z[1])
    for k, plik in zdjecia_wypraw.bazy(stan):
        if k not in wg:
            continue
        db = skaner.otworz_baze(plik)
        try:
            twarze.przygotuj(db)
            tabele = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "g_ulubione" in tabele:
                for (sc,) in db.execute("SELECT sciezka FROM g_ulubione"):
                    p[k, sc] += 0.8
            if "g_oceny" in tabele:
                for sc, o in db.execute("SELECT sciezka, ocena FROM g_oceny WHERE ocena > 0"):
                    p[k, sc] += (o - 2) * 0.35       # jedna gwiazdka to raczej „słabe”
            for sc in wg[k]:
                tw = db.execute("""SELECT max(coalesce(p.przod, 0)), max(coalesce(o.nazwa, '') != ''), min(coalesce(e.oczy, 0.5))
                                   FROM g_twarze t LEFT JOIN g_twarze_przod p ON p.id=t.id LEFT JOIN g_twarze_oczy e ON e.id=t.id
                                   LEFT JOIN g_osoby o ON o.id=t.osoba WHERE t.sciezka=? AND coalesce(o.ukryta, 0)=0""", (sc,)).fetchone()
                if tw and tw[0] is not None:
                    p[k, sc] += 0.5 * tw[0] + 0.15 * tw[1] + 0.2 * (tw[2] >= twarze.OCZY_OTWARTE)     # wszyscy mają otwarte oczy
        finally:
            db.close()
    return p


def wybierz(oceny: list[dict], ile: int) -> list[dict]:
    """Z ocenionych zdjęć {dzien, chwila, punkty, dhash}: z każdego dnia coś, z jednej chwili jedno, bez prawie takich samych."""
    dni = defaultdict(list)
    for o in oceny:
        dni[o["dzien"]].append(o)
    if not dni:
        return []
    for l in dni.values():
        l.sort(key=lambda o: -o["punkty"])
    waga = {d: math.sqrt(len(l)) for d, l in dni.items()}
    razem = sum(waga.values())
    wyb: list[dict] = []

    def pasuje(o, luzno: bool) -> bool:
        return all((o["dhash"] ^ w["dhash"]).bit_count() > PODOBNE_BITY and (luzno or o["chwila"] != w["chwila"]) for w in wyb)
    kolej = sorted(dni, key=lambda d: -dni[d][0]["punkty"])[:ile]    # więcej dni niż miejsc: dni z najlepszymi zdjęciami
    for luzno in (False, True):
        for d in kolej:
            limit = max(1, round(ile * waga[d] / razem))
            n = sum(1 for w in wyb if w["dzien"] == d)
            for o in dni[d]:
                if n >= limit or len(wyb) >= ile:
                    break
                if o not in wyb and pasuje(o, luzno):
                    wyb.append(o)
                    n += 1
    for o in sorted(oceny, key=lambda o: -o["punkty"]):             # niewykorzystane miejsca dni, w których zabrakło zdjęć
        if len(wyb) >= ile:
            break
        if o not in wyb and pasuje(o, False):
            wyb.append(o)
    return sorted(wyb, key=lambda o: o["czas"])


def najlepsze(stan, wyprawa: str, ile: int = 24, ukryte=(), postep=lambda x: None) -> list[tuple]:
    from PIL import Image, ImageStat
    t = zdjecia_wypraw.trasy(stan.katalog).get(wyprawa)
    if not t:
        return []
    zdj = [y for z in zdjecia_wypraw.z_dni(stan, *t) if z[1] not in ukryte and (y := zdjecia_wypraw.zywe(z, True)) and y[1] not in ukryte
           and zdjecia_wypraw.stan_pliku(y[1], True) != "odlaczony" and not analiza._ZRZUT.search(os.path.basename(y[1]))]
    dobre = zdjecia_wypraw._indeks.get("dobre") or set()
    aparat = [z for z in zdj if z[4:] in dobre]       # przesłane komunikatorem i zmniejszone kopie tylko, gdy innych brakuje
    zdj = aparat if len(aparat) >= ile else zdj
    punkty = _wstepnie(stan, zdj)
    chwile, pop, nr = defaultdict(list), None, 0
    for z in zdj:
        s = _s(z[0])
        nr += pop is not None and s - pop > CHWILA
        pop = s
        chwile[nr].append(z)
    # z każdej chwili kilka kandydatów, a przy długiej wyprawie co któraś chwila z każdego dnia
    kand = []
    for tura in range(4):
        w_turze = []
        for nr, l in chwile.items():
            l_ = sorted(l, key=lambda z: -punkty[z[4], z[1]]) if tura == 0 else l
            if tura < len(l_):
                w_turze.append((nr, l_[0] if tura == 0 else l_[tura * len(l_) // 4]))
        w_turze = [x for x in w_turze if x not in kand]
        miejsca = DO_OCENY - len(kand)
        if len(w_turze) > miejsca:
            w_turze = [w_turze[i * len(w_turze) // miejsca] for i in range(miejsca)] if miejsca > 0 else []
        kand += w_turze
    oceny = []
    for i, (nr, z) in enumerate(kand):
        postep(i / max(1, len(kand)))
        dane = zdjecia_wypraw.mini_pliku(stan, z[1])
        if not dane:
            continue
        im = Image.open(io.BytesIO(dane)).convert("RGB")
        st = ImageStat.Stat(im.convert("L"))
        oceny.append({"z": z, "dzien": z[0][:10], "chwila": nr, "czas": z[0], "dhash": analiza.dhash(im), "ostr": analiza.ostrosc(im), "jas": st.mean[0], "kontrast": st.stddev[0]})
    if not oceny:
        return []
    wzor = sorted(o["ostr"] for o in oceny)[len(oceny) * 6 // 10] or 1.0
    for o in oceny:
        ciemne = 0.6 if o["jas"] < 30 or o["jas"] > 235 else 0.25 if o["jas"] < 55 or o["jas"] > 215 else 0
        o["punkty"] = min(1.0, o["ostr"] / wzor) + min(0.3, o["kontrast"] / 200) - ciemne - (0.5 if o["ostr"] < 0.25 * wzor else 0) + punkty[o["z"][4], o["z"][1]]
    return [o["z"] for o in wybierz(oceny, ile)]


def _w_tle(klucz: tuple, praca, wazne: float = 600) -> dict:
    """Pierwsze pytanie zaczyna pracę, następne oddają postęp, a potem gotowy wynik (przez chwilę z pamięci)."""
    with _BLOK:
        z = _NAJ.get(klucz)
        if z and (z["trwa"] or time.time() - z["czas"] < wazne and not z["blad"]):
            return {"trwa": True, "postep": z["postep"]} if z["trwa"] else z["wynik"]
        if z and z["blad"]:
            _NAJ.pop(klucz)
            return {"error": z["blad"]}
        z = _NAJ[klucz] = {"trwa": True, "postep": 0.0, "czas": time.time(), "wynik": {}, "blad": ""}

    def robot():
        try:
            z["wynik"] = praca(lambda x: z.update(postep=round(x, 2)))
        except Exception as e:  # noqa: BLE001 — błąd widać w oknie
            LOG.exception("Wspomnienia: %s", klucz[1:])
            z["blad"] = str(e) or type(e).__name__
        finally:
            z.update(trwa=False, czas=time.time())
    threading.Thread(target=robot, daemon=True, name="wspomnienia").start()
    return {"trwa": True, "postep": 0.0}


def najlepsze_w_tle(stan, wyprawa: str, ile: int, ukryte=()) -> dict:
    ile = max(5, min(60, ile))
    return _w_tle((str(stan.katalog), "zdjecia", wyprawa, ile, len(ukryte)),
                  lambda postep: {"zdjecia": [zdjecia_wypraw.wpis(x) for x in najlepsze(stan, wyprawa, ile, ukryte, postep)]})


def wyprawa(stan, id_: str) -> dict | None:
    d = plik_json.czytaj(podroze.folder_danych(stan.katalog) / "sample-trips.json") or {}
    return next((t for i, t in enumerate((d.get("trips") or []) if isinstance(d, dict) else d) if isinstance(t, dict) and str(t.get("id") or f"trip-{i}") == id_), None)


def _tytul(w: dict) -> str:
    return re.sub(r"\s*\([^()]*\d{4}\)\s*$", "", str(w.get("title") or "")).strip() or "Wyprawa"


# --- 🎬 film z wyprawy -------------------------------------------------------------------------------------------------------------
def _czcionka(rozm: int, gruba: bool = False):
    from PIL import ImageFont
    for n in (("segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf") if gruba else ("segoeui.ttf", "arial.ttf", "DejaVuSans.ttf")):
        try:
            return ImageFont.truetype(n, rozm)
        except OSError:
            continue
    return ImageFont.load_default(size=rozm)


def _data(d: str, tydzien: bool = False) -> str:
    x = dt.date.fromisoformat(d[:10])
    return (f"{DNI[x.weekday()].capitalize()}, " if tydzien else "") + f"{x.day} {MIESIACE[x.month - 1]}" + ("" if tydzien else f" {x.year}")


def okres(od: str, do: str) -> str:
    a, b = dt.date.fromisoformat(od[:10]), dt.date.fromisoformat(do[:10])
    if a == b:
        return _data(od)
    if (a.year, a.month) == (b.year, b.month):
        return f"{a.day}–{_data(do)}"
    return f"{_data(od) if a.year != b.year else _data(od)[:-5]} – {_data(do)}"


def _podpis(im, duzy: str, maly: str = "", srodek: bool = False):
    """Napis na przyciemnionym dole zdjęcia (albo na środku planszy tytułowej)."""
    from PIL import Image, ImageDraw
    w, h = im.size
    im = im.copy()
    cien = Image.new("L", (1, h))
    for y in range(h):
        cien.putpixel((0, y), 110 if srodek else int(185 * max(0.0, (y / h - 0.62) / 0.38)))
    im.paste((8, 9, 14), (0, 0, w, h), cien.resize((w, h)))
    r, rd = ImageDraw.Draw(im), h // (9 if srodek else 17)
    f = _czcionka(rd, True)
    while r.textlength(duzy, font=f) > w * 0.88 and rd > 20:
        rd = int(rd * 0.9)
        f = _czcionka(rd, True)
    fm = _czcionka(max(16, int(rd * (0.42 if srodek else 0.58))))
    if srodek:
        r.text((w / 2, h / 2), duzy, font=f, fill="white", anchor="ms")
        r.text((w / 2, h / 2 + rd * 0.5), maly, font=fm, fill=(226, 228, 236), anchor="mt")
    else:
        x, y = w * 0.05, h * 0.93
        r.text((x, y), maly, font=fm, fill=(226, 228, 236), anchor="ls")
        r.text((x, y - (rd * 0.9 if maly else 0)), duzy, font=f, fill="white", anchor="ls")
    return im


def trasa(wyprawa: dict) -> list[tuple[str, list[tuple[float, float]]]]:
    """(dzień, punkty) bez dojazdu z domu: punkty bardzo odległe od reszty rozciągnęłyby mapę na pół świata."""
    dni = []
    for d in wyprawa.get("days") or []:
        p = [(float(x["lat"]), float(x["lon"])) for s in d.get("mountainTracks") or [] for x in s.get("polyline") or [] if isinstance(x, dict) and x.get("lat")]
        p = p or [(float(x[0]), float(x[1])) for x in d.get("path") or [] if isinstance(x, (list, tuple)) and len(x) > 1 and (x[0] or x[1])]
        p = p or [(float(e["lat"]), float(e["lon"])) for e in d.get("events") or [] if e.get("type") == "place" and e.get("lat") and e.get("lon")]
        if p:
            dni.append((str(d.get("date") or "")[:10], p[:: max(1, len(p) // 400)] + p[-1:]))
    # środek z mediany dni, a nie punktów: jeden gęsty ślad GPS nie przesuwa całej mapy
    wsz = sorted(p[len(p) // 2] for _, p in dni)
    if not wsz:
        return []
    sr = (sorted(x[0] for x in wsz)[len(wsz) // 2], sorted(x[1] for x in wsz)[len(wsz) // 2])

    def km(p):
        return math.hypot((p[0] - sr[0]) * 111.2, (p[1] - sr[1]) * 111.2 * math.cos(math.radians(sr[0])))
    odl = sorted(km(q) for _, p in dni for q in p)
    prog = max(25.0, odl[len(odl) * 3 // 4] * 4)
    return [(d, q) for d, p in dni if (q := [x for x in p if km(x) <= prog])]


_BEZ_SIECI_DO = 0.0


def _kafelek(z: int, x: int, y: int, pamiec: Path):
    from PIL import Image
    global _BEZ_SIECI_DO
    p = pamiec / f"{z}-{x}-{y}.png"
    try:
        if not p.is_file():
            if time.time() < _BEZ_SIECI_DO:
                return None
            with urllib.request.urlopen(urllib.request.Request(f"https://tile.openstreetmap.org/{z}/{x}/{y}.png",
                                                               headers={"User-Agent": "Katalogator (mapa wyprawy)"}), timeout=8) as r:
                dane = r.read()
            Image.open(io.BytesIO(dane)).verify()
            pamiec.mkdir(parents=True, exist_ok=True)
            p.write_bytes(dane)
        return Image.open(p).convert("RGB")
    except Exception:  # noqa: BLE001 — bez internetu mapa ma gładkie tło; nie czekamy na każdy kafelek osobno
        _BEZ_SIECI_DO = time.time() + 60
        return None


def _mapa(dni: list, szer: int, wys: int, pamiec: Path):
    """(obraz mapy, funkcja punkt → piksel) z całą trasą w kadrze."""
    from PIL import Image, ImageDraw
    wsz = [q for _, p in dni for q in p]

    def rzut(q, z):
        s = math.sin(math.radians(max(-85, min(85, q[0]))))
        return (q[1] + 180) / 360 * 256 * 2 ** z, (0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)) * 256 * 2 ** z
    z = 14
    while z > 3:
        xy = [rzut(q, z) for q in wsz]
        if max(a for a, _ in xy) - min(a for a, _ in xy) < szer * 0.36 and max(b for _, b in xy) - min(b for _, b in xy) < wys * 0.33:
            break
        z -= 1
    xy = [rzut(q, z) for q in wsz]
    # kafelki rysowane dwa razy większe: napisy na mapie czytelne z kanapy
    w2, h2 = szer // 2, wys // 2
    x0, y0 = (min(a for a, _ in xy) + max(a for a, _ in xy)) / 2 - w2 / 2, (min(b for _, b in xy) + max(b for _, b in xy)) / 2 - h2 / 2
    im = Image.new("RGB", (w2, h2), (222, 230, 222))
    sa = False
    for ty in range(int(y0 // 256), int((y0 + h2) // 256) + 1):
        for tx in range(int(x0 // 256), int((x0 + w2) // 256) + 1):
            if 0 <= ty < 2 ** z and (k := _kafelek(z, tx % 2 ** z, ty, pamiec)):
                im.paste(k, (round(tx * 256 - x0), round(ty * 256 - y0)))
                sa = True
    im = im.resize((szer, wys), Image.LANCZOS)
    if sa:
        ImageDraw.Draw(im).text((szer - 14, wys - 10), "© OpenStreetMap", font=_czcionka(max(14, wys // 60)), fill=(60, 60, 60), anchor="rs")
    return im, lambda q: tuple((a - b) * 2 for a, b in zip(rzut(q, z), (x0, y0)))


def _klatki_mapy(dni: list, szer: int, wys: int, klatek: int, pamiec: Path):
    """Trasa rysuje się dzień po dniu; prędkość wyrównana pierwiastkiem, żeby jeden długi przejazd nie zjadł animacji."""
    from PIL import ImageDraw
    baza, px = _mapa(dni, szer, wys, pamiec)
    pkt = [(px(q), i) for i, (_, p) in enumerate(dni) for q in p]
    odl = [0.0]
    for (a, _), (b, _) in zip(pkt, pkt[1:]):
        odl.append(odl[-1] + math.sqrt(math.hypot(a[0] - b[0], a[1] - b[1])))
    r, gr, i, f = ImageDraw.Draw(baza), max(5, wys // 150), 0, _czcionka(wys // 24, True)
    for k in range(klatek):
        cel = odl[-1] * min(1.0, (k + 1) / (klatek * 0.88))
        while i < len(pkt) - 1 and odl[i + 1] <= cel + 1e-9:
            a, b = pkt[i][0], pkt[i + 1][0]
            r.line([a, b], fill=(255, 255, 255), width=gr + 5, joint="curve")
            r.line([a, b], fill=(109, 40, 217), width=gr, joint="curve")
            i += 1
        im = baza.copy()
        d = ImageDraw.Draw(im)
        x, y = pkt[i][0]
        d.ellipse([x - gr * 2.2, y - gr * 2.2, x + gr * 2.2, y + gr * 2.2], fill=(255, 255, 255))
        d.ellipse([x - gr * 1.5, y - gr * 1.5, x + gr * 1.5, y + gr * 1.5], fill=(234, 88, 12))
        if data := dni[pkt[i][1]][0]:
            t = _data(data, True)
            w = d.textlength(t, font=f)
            d.rounded_rectangle([szer * 0.04, wys * 0.07, szer * 0.04 + w + wys * 0.05, wys * 0.07 + wys * 0.075], wys // 60, fill=(255, 255, 255))
            d.text((szer * 0.04 + wys * 0.025, wys * 0.07 + wys * 0.0375), t, font=f, fill=(28, 21, 48), anchor="lm")
        yield im


def film(stan, id_: str, sekundy: float = 3.0, muzyka: str = "", ile: int = 24, wybrane=None) -> dict:
    """Plansza z tytułem, animowana mapa trasy, najlepsze zdjęcia (albo `wybrane` w oknie) z datami dni. Zapis jak przy „Film ze zdjęć”."""
    from . import dodatki
    w = wyprawa(stan, id_)
    if not w:
        return {"blad": "Nie ma już tej wyprawy."}
    tytul = _tytul(w)
    od, do = str(w["startDate"])[:10], str(w.get("endDate") or w["startDate"])[:10]
    sekundy, ile = min(8.0, max(2.0, float(sekundy or 3))), max(8, min(60, int(ile or 24)))

    def przygotuj(szer: int, wys: int):
        if wybrane:
            chce, tr = set(map(str, wybrane)), zdjecia_wypraw.trasy(stan.katalog).get(id_)
            zdj = [y for z in zdjecia_wypraw.z_dni(stan, *tr) if (y := zdjecia_wypraw.zywe(z, True)) and {f"lib{z[4]}{z[5]}", f"lib{y[4]}{y[5]}"} & chce] if tr else []
        else:
            zdj = najlepsze(stan, id_, ile, stan.podroze_ukryte(), lambda x: dodatki._ustaw(postep=round(x * 0.3, 3)))
        if not zdj:
            raise RuntimeError("Nie ma zdjęć z tej wyprawy albo dysk ze zdjęciami jest odłączony.")
        dni = trasa(w)
        plan = [("tytul", zdj[len(zdj) // 2])] + ([("mapa", dni)] if sum(len(p) for _, p in dni) > 1 else []) + [("zdjecie", z) for z in zdj]
        from . import dziennik
        opis = (dziennik.zapisany(stan.katalog, od) or {}).get("dni", {})   # pierwsze zdanie dnia pod datą
        dlugosc = 3.5 + (min(10.0, 4 + len(dni)) if plan[1][0] == "mapa" else 0) + len(zdj) * sekundy

        def kroki():
            dzien = ""
            for rodzaj, x in plan:
                if rodzaj == "mapa":
                    yield "ruch", _klatki_mapy(x, szer, wys, int(min(10.0, 4 + len(x)) * dodatki.FPS), Path(stan.katalog) / "miniatury" / "mapa")
                    continue
                try:
                    im = dodatki._klatka(x[1], "zdjecie", szer, wys)
                except Exception as e:  # noqa: BLE001 — jedno uszkodzone zdjęcie nie psuje filmu
                    LOG.info("Film z wyprawy: pomijam %s: %s", x[1], e)
                    continue
                if rodzaj == "tytul":
                    yield 3.5, _podpis(im, tytul, okres(od, do), True)
                else:
                    nowy, dzien = x[0][:10] != dzien, x[0][:10]
                    yield sekundy, _podpis(im, _data(dzien, True), _zdanie(opis.get(dzien, ""))) if nowy else im
        return kroki(), dlugosc, len(plan)
    return dodatki.film_wyprawy(tytul + f" {od[:4]}", przygotuj, muzyka, stan.ustawienia["cel"])


# --- 📱 wyprawa bez internetu ------------------------------------------------------------------------------------------------------
KOLORY_DNI = [(109, 40, 217), (194, 65, 12), (15, 118, 110), (190, 24, 93), (29, 78, 216), (77, 124, 15), (161, 98, 7), (71, 85, 105)]


def _mapa_jpg(dni: list, szer: int, wys: int, pamiec: Path, od_koloru: int = 0) -> str:
    """Mapa z narysowaną trasą jako data:…; każdy dzień innym kolorem, początek i koniec zaznaczone."""
    from PIL import ImageDraw
    im, px = _mapa(dni, szer, wys, pamiec)
    r = ImageDraw.Draw(im)
    for i, (_, p) in enumerate(dni):
        xy = [px(q) for q in p]
        if len(xy) > 1:
            r.line(xy, fill=(255, 255, 255), width=11, joint="curve")
            r.line(xy, fill=KOLORY_DNI[(i + od_koloru) % len(KOLORY_DNI)], width=6, joint="curve")
        for q, kolor in ((xy[0], (255, 255, 255)), (xy[-1], KOLORY_DNI[(i + od_koloru) % len(KOLORY_DNI)])) if len(dni) == 1 else ():
            r.ellipse([q[0] - 10, q[1] - 10, q[0] + 10, q[1] + 10], fill=kolor, outline=(28, 21, 48), width=3)
    return _obraz(im, 82)


def _obraz(im, jakosc: int = 80) -> str:
    buf = io.BytesIO()
    im.convert("RGB").save(buf, "JPEG", quality=jakosc, optimize=True)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def strona(stan, id_: str, ile: int = 40, ukryte=(), postep=lambda x: None) -> str:
    """Cała wyprawa w jednym pliku HTML: mapy, dni i zdjęcia w środku. Otwiera się bez internetu i bez komputera."""
    w = wyprawa(stan, id_)
    if not w:
        raise RuntimeError("Nie ma już tej wyprawy.")
    e, pamiec = html.escape, Path(stan.katalog) / "miniatury" / "mapa"
    zdj = najlepsze(stan, id_, ile, ukryte, lambda x: postep(x * 0.5))
    dni = trasa(w)
    daty = {d: i for i, (d, _) in enumerate(dni)}
    fakty = [f"{_ile_dni(w)}"]
    pieszo = sum(float(d.get("walkDistanceKm") or 0) for d in w.get("days") or [])
    if pieszo >= 1:
        fakty.append(f"{pieszo:.0f} km pieszo")
    zdjecia, wg = [], defaultdict(list)
    for i, z in enumerate(zdj):
        postep(0.5 + 0.4 * i / len(zdj))
        try:
            im = analiza._obraz_do_tekstu(z[1], bok=1280).convert("RGB")
            im.thumbnail((1280, 1280))
        except Exception as x:  # noqa: BLE001 — jedno uszkodzone zdjęcie nie psuje wyprawy
            LOG.info("Wyprawa bez internetu: pomijam %s: %s", z[1], x)
            continue
        wg[z[0][:10]].append(len(zdjecia))
        zdjecia.append((_obraz(im), z[0], im.width, im.height))

    def foto(i):
        src, data, sz, wy = zdjecia[i]
        return f'<button data-n="{i}" aria-label="Zdjęcie, {_data(data)}, {data[11:16]}"><img src="{src}" width="{sz}" height="{wy}" alt=""></button>'
    from . import dziennik
    dz = dziennik.zapisany(stan.katalog, str(w["startDate"])) or {}

    def akapit(t: str) -> str:
        return "".join(f'<p class="dz">{e(x)}</p>' for x in t.split("\n") if x.strip())
    czesci = []
    opis_dni = {str(d.get("date") or "")[:10]: d for d in w.get("days") or []}
    for nr, d in enumerate(sorted(set(opis_dni) | set(wg)), 1):
        o, i = opis_dni.get(d) or {}, daty.get(d)
        miejsca = list(dict.fromkeys(str(x.get("name") or "").strip() for x in o.get("events") or [] if x.get("type") == "place"))
        miejsca = [m for m in miejsca if m and m.lower() not in ("dom", "odwiedzone miejsce")][:8]
        mapa_d = f'<img class="mapa" src="{_mapa_jpg([dni[i]], 1000, 620, pamiec, i)}" width="1000" height="620" alt="Mapa dnia {nr}">' if i is not None and len(dni[i][1]) > 1 else ""
        if not (mapa_d or miejsca or wg.get(d) or dz.get("dni", {}).get(d)):
            continue
        km = float(o.get("walkDistanceKm") or 0)
        czesci.append(f'<section><h2>{_data(d, True)}</h2>' + (f"<p>{km:.1f} km pieszo</p>".replace(".", ",", 1) if km >= 0.1 else "") + akapit(dz.get("dni", {}).get(d, "")) + mapa_d
                      + (f'<p>{e(", ".join(miejsca))}</p>' if miejsca else "") + (f'<div class="f">{"".join(foto(i) for i in wg[d])}</div>' if wg.get(d) else "") + "</section>")
        postep(0.9 + 0.09 * nr / max(1, len(opis_dni)))
    calosc = f'<img class="mapa" src="{_mapa_jpg(dni, 1000, 760, pamiec)}" width="1000" height="760" alt="Mapa całej wyprawy">' if sum(len(p) for _, p in dni) > 1 else ""
    if not zdjecia and not calosc:
        raise RuntimeError("Ta wyprawa nie ma jeszcze ani trasy, ani zdjęć na podłączonych dyskach.")
    okl = next((z[0] for z in zdjecia if z[2] > z[3]), zdjecia[0][0] if zdjecia else "")
    return (_STRONA.replace("{TYTUL}", e(_tytul(w))).replace("{KIEDY}", okres(str(w["startDate"]), str(w.get("endDate") or w["startDate"]))).replace("{FAKTY}", ", ".join(fakty))
            .replace("{MAPA}", akapit(dz.get("wstep", "")) + calosc).replace("{DNI}", "".join(czesci)).replace("{OKLADKA}", f'<img class="okl" src="{okl}" alt="">' if okl else ""))


def _zdanie(t: str, ile: int = 90) -> str:
    """Pierwsze zdanie, a gdy za długie na podpis filmu, urwane na słowie."""
    t = re.split(r"(?<=[.!?])\s", t.replace("\n", " ").strip(), maxsplit=1)[0]
    return t if len(t) <= ile else t[:ile].rsplit(" ", 1)[0].rstrip(",;:") + "…"


def _ile_dni(w: dict) -> str:
    n = (dt.date.fromisoformat(str(w.get("endDate") or w["startDate"])[:10]) - dt.date.fromisoformat(str(w["startDate"])[:10])).days + 1
    return "1 dzień" if n == 1 else f"{n} dni"


def strona_w_tle(stan, id_: str, ukryte=()) -> dict:
    """Postęp przygotowania, a na końcu klucz pliku do pobrania."""
    def praca(postep):
        f = Path(stan.katalog) / "miniatury" / "wyprawy"
        f.mkdir(parents=True, exist_ok=True)
        for p in f.glob("*.html"):       # przygotowane wcześniej, już pobrane
            if time.time() - p.stat().st_mtime > 3600:
                p.unlink(missing_ok=True)
        tresc = strona(stan, id_, 40, ukryte, postep).encode()
        klucz = hashlib.sha1(tresc).hexdigest()
        (f / f"{klucz}.html").write_bytes(tresc)
        w = wyprawa(stan, id_) or {}
        return {"klucz": klucz, "bajty": len(tresc), "tytul": _tytul(w), "kiedy": okres(str(w["startDate"]), str(w.get("endDate") or w["startDate"])), "od": str(w["startDate"])[:10]}
    return _w_tle((str(stan.katalog), "strona", id_, len(ukryte)), praca, 60)


def strona_plik(stan, klucz: str) -> bytes | None:
    if not re.fullmatch(r"[0-9a-f]{40}", klucz or ""):
        return None
    p = Path(stan.katalog) / "miniatury" / "wyprawy" / f"{klucz}.html"
    return p.read_bytes() if p.is_file() else None


_STRONA = """<!doctype html><html lang="pl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';img-src data:;style-src 'unsafe-inline';script-src 'unsafe-inline'"><title>{TYTUL}</title><style>
:root{color-scheme:light dark;--t:#f7f6fb;--f:#1c1530;--m:#5d5670;--l:#ddd8ea}@media(prefers-color-scheme:dark){:root{--t:#15121d;--f:#f1eef9;--m:#b3abc7;--l:#352e47}}
*{box-sizing:border-box}body{margin:0 auto;max-width:900px;background:var(--t);color:var(--f);font:17px/1.5 system-ui,sans-serif;padding-bottom:40px}
.okl{display:block;width:100%;height:min(62vw,440px);object-fit:cover}header,section{padding:0 18px}h1{font-size:clamp(28px,7vw,44px);line-height:1.1;letter-spacing:-.02em;margin:22px 0 6px;text-wrap:balance}
header p,section p{margin:0 0 12px;color:var(--m)}h2{font-size:22px;line-height:1.25;margin:34px 0 4px}.mapa{display:block;width:100%;height:auto;border-radius:12px;margin:12px 0;border:1px solid var(--l)}
.f{columns:2;column-gap:8px}@media(min-width:700px){.f{columns:3}}.f button{display:block;width:100%;padding:0;margin:0 0 8px;border:0;background:none;break-inside:avoid;cursor:pointer}.f img{display:block;width:100%;height:auto;border-radius:8px}
button:focus-visible{outline:3px solid #8b5cf6;outline-offset:2px}dialog{border:0;padding:0;margin:0;width:100vw;height:100dvh;max-width:none;max-height:none;background:#000}dialog img{width:100%;height:100%;object-fit:contain;touch-action:pan-y pinch-zoom}
dialog button{position:absolute;top:calc(12px + env(safe-area-inset-top));right:12px;min-width:48px;height:48px;border:0;border-radius:24px;background:rgb(0 0 0/.6);color:#fff;font:600 16px system-ui;padding:0 18px}
.dz{max-width:68ch;line-height:1.6}</style></head><body>{OKLADKA}<header><h1>{TYTUL}</h1><p>{KIEDY}, {FAKTY}</p>{MAPA}</header>{DNI}<dialog aria-label="Zdjęcie"><img alt=""><button>Zamknij</button></dialog><script>
const d=document.querySelector("dialog"),i=d.querySelector("img"),b=[...document.querySelectorAll("[data-n]")];let n=0,x=null;
const p=k=>{n=(k+b.length)%b.length;i.src=b[n].firstChild.src;if(!d.open)d.showModal()};b.forEach((e,k)=>e.onclick=()=>p(k));d.querySelector("button").onclick=()=>d.close();
i.onclick=e=>p(n+(e.clientX<innerWidth/2?-1:1));d.onkeydown=e=>{if(e.key=="ArrowRight")p(n+1);if(e.key=="ArrowLeft")p(n-1)};
d.addEventListener("touchstart",e=>x=e.touches.length==1?e.touches[0].clientX:null,{passive:true});d.addEventListener("touchend",e=>{if(x==null)return;const r=e.changedTouches[0].clientX-x;x=null;if(Math.abs(r)>50)p(n+(r<0?1:-1))},{passive:true});
</script></body></html>"""
