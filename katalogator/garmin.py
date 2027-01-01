"""⌚ Trasa na zegarek Garmin (fēnix, Forerunner…): plik kursu FIT albo GPX i kopiowanie przez USB.

Zegarek wczytuje kurs z folderu GARMIN/NewFiles po odłączeniu kabla. Starsze modele widać jako dysk, nowsze (fēnix 7/8, Forerunner
965…) jako urządzenie MTP, do którego dostaje się tylko Eksplorator Windows: dlatego kopiuje je PowerShell przez Shell.Application.
Bez kabla: plik otwiera aplikacja Garmin Connect i wysyła go na zegarek. Garmin nie daje zwykłym programom wysyłki wprost na konto.
"""
from __future__ import annotations

import base64
import json
import logging
import math
import os
import re
import string
import struct
import subprocess
import sys
import tempfile
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from xml.sax.saxutils import escape

from . import trasy

LOG = logging.getLogger("katalogator.garmin")
EPOKA = 631065600      # 1989-12-31 UTC
_CRC = (0, 0xCC01, 0xD801, 0x1400, 0xF001, 0x3C00, 0x2800, 0xE401, 0xA001, 0x6C00, 0x7800, 0xB401, 0x5000, 0x9C01, 0x8801, 0x4400)


def _crc(dane: bytes) -> int:
    c = 0
    for b in dane:
        for n in (b & 15, b >> 4):
            c = (c >> 4) & 0x0FFF ^ _CRC[c & 15] ^ _CRC[n]
    return c


_TYPY = {"enum": (0x00, "B", 255), "u8": (0x02, "B", 255), "u16": (0x84, "H", 65535), "s32": (0x85, "i", 2147483647), "u32": (0x86, "I", 4294967295), "u32z": (0x8C, "I", 0)}


class _Fit:
    def __init__(self):
        self.t, self.def_ = bytearray(), {}

    def dodaj(self, nr: int, pola: list) -> None:
        """pola: [(numer, typ albo („tekst”, długość), wartość)]"""
        lokalny = self.def_.get(nr)
        if lokalny is None:
            lokalny = self.def_[nr] = len(self.def_)      # każdy rodzaj komunikatu ma własny numer, więc opis pól zapisuje się raz
            self.t += bytes([0x40 | lokalny, 0, 0]) + struct.pack("<HB", nr, len(pola))
            for p, t, _ in pola:
                self.t += bytes((p, t[1], 7) if isinstance(t, tuple) else (p, struct.calcsize("<" + _TYPY[t][1]), _TYPY[t][0]))
        self.t.append(lokalny)
        for _, t, v in pola:
            if isinstance(t, tuple):
                b = str(v).encode()[:t[1] - 1].decode(errors="ignore").encode()
                self.t += b.ljust(t[1], b"\0")
            else:
                self.t += struct.pack("<" + _TYPY[t][1], _TYPY[t][2] if v is None else int(v))

    def bajty(self) -> bytes:
        n = struct.pack("<BBHI4s", 14, 0x20, 2194, len(self.t), b".FIT")
        n += struct.pack("<H", _crc(n))
        return n + bytes(self.t) + struct.pack("<H", _crc(n + bytes(self.t)))


def zakrety(linia: list, d: list[float]) -> list[dict]:
    """Skręty na skrzyżowaniach: [{i, typ FIT, nazwa}]. Kierunek liczony z 25 m przed i za, żeby nie mylił go kształt krawężnika."""
    def punkt(m):
        from bisect import bisect_left
        m = max(0.0, min(d[-1], m))
        j = max(1, bisect_left(d, m))
        t = (m - d[j - 1]) / (d[j] - d[j - 1] or 1)
        return linia[j - 1][0] + (linia[j][0] - linia[j - 1][0]) * t, linia[j - 1][1] + (linia[j][1] - linia[j - 1][1]) * t

    def azymut(a, b):
        return math.degrees(math.atan2((b[1] - a[1]) * math.cos(math.radians(a[0])), b[0] - a[0]))
    w = []
    for i in range(1, len(linia) - 1):
        if len(linia[i]) < 4 or not linia[i][3] or d[i] < 20 or d[-1] - d[i] < 20 or (w and d[i] - d[w[-1]["i"]] < 20):
            continue
        k = (azymut(linia[i], punkt(d[i] + 25)) - azymut(punkt(d[i] - 25), linia[i]) + 540) % 360 - 180
        b = abs(k)
        if b < 40:
            continue
        lewo = k < 0
        typ, nazwa = (23, "Zawróć") if b > 165 else (20 if lewo else 22, "Ostro w lewo" if lewo else "Ostro w prawo") if b > 120 else (6 if lewo else 7, "W lewo" if lewo else "W prawo")
        w.append({"i": i, "typ": typ, "nazwa": nazwa})
    return w


def _przygotuj(katalog, t: dict):
    lin = []
    for q in trasy.linia_trasy(t):
        if not lin or lin[-1][:2] != q[:2]:
            lin.append(q)
    if len(lin) < 2:
        raise trasy.BladTrasy("Trasa jest za krótka.")
    d = trasy._droga_m(lin)
    h = trasy._wysokosci(katalog, lin, d)
    a = trasy.AKTYWNOSCI[t["akt"]]
    v = (t.get("kmh") or a["kmh"]) / 3.6
    czas = [0.0]
    for i in range(1, len(lin)):
        czas.append(czas[-1] + (d[i] - d[i - 1]) / v + (max(0, h[i] - h[i - 1]) * a["pod"] if h else 0))
    return lin, d, h, czas, a


def fit(katalog, t: dict, teraz: float | None = None) -> bytes:
    lin, d, h, czas, a = _przygotuj(katalog, t)
    t0 = int(teraz or time.time()) - EPOKA

    def s(x):
        return round(x * 2 ** 31 / 180)
    gora = dol = 0.0
    if h:
        ost = h[0]
        for x in h:
            if abs(x - ost) >= 2.5:
                gora, dol, ost = gora + max(0, x - ost), dol + max(0, ost - x), x
    f = _Fit()
    f.dodaj(0, [(0, "enum", 6), (1, "u16", 255), (2, "u16", 1), (3, "u32z", t0 & 0xFFFFFFF or 1), (4, "u32", t0)])
    f.dodaj(31, [(4, "enum", a["fit"][0]), (7, "enum", a["fit"][1]), (5, ("tekst", 48), t["nazwa"])])
    f.dodaj(19, [(253, "u32", t0 + czas[-1]), (2, "u32", t0), (3, "s32", s(lin[0][0])), (4, "s32", s(lin[0][1])), (5, "s32", s(lin[-1][0])), (6, "s32", s(lin[-1][1])),
                 (7, "u32", czas[-1] * 1000), (8, "u32", czas[-1] * 1000), (9, "u32", d[-1] * 100), (21, "u16", gora), (22, "u16", dol)])
    f.dodaj(21, [(253, "u32", t0), (0, "enum", 0), (1, "enum", 0), (4, "u8", 0)])
    zak = {z["i"]: z for z in zakrety(lin, d)[:200]}
    for i, q in enumerate(lin):
        if i in zak:
            f.dodaj(32, [(1, "u32", t0 + czas[i]), (2, "s32", s(q[0])), (3, "s32", s(q[1])), (4, "u32", d[i] * 100), (5, "enum", zak[i]["typ"]), (6, ("tekst", 16), zak[i]["nazwa"])])
        f.dodaj(20, [(253, "u32", t0 + czas[i]), (0, "s32", s(q[0])), (1, "s32", s(q[1])), (2, "u16", (h[i] + 500) * 5 if h else None), (5, "u32", d[i] * 100)])
    f.dodaj(21, [(253, "u32", t0 + czas[-1]), (0, "enum", 0), (1, "enum", 9), (4, "u8", 0)])
    return f.bajty()


def gpx(katalog, t: dict) -> bytes:
    lin, _, h, _, a = _przygotuj(katalog, t)
    p = "".join(f'<trkpt lat="{q[0]:.6f}" lon="{q[1]:.6f}">' + (f"<ele>{h[i]:.1f}</ele>" if h else "") + "</trkpt>" for i, q in enumerate(lin))
    return (f'<?xml version="1.0" encoding="UTF-8"?>\n<gpx version="1.1" creator="Katalogator" xmlns="http://www.topografix.com/GPX/1/1"><metadata><name>{escape(t["nazwa"])}</name>'
            f'<time>{datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ}</time></metadata><trk><name>{escape(t["nazwa"])}</name><type>{a["gc"]}</type><trkseg>{p}</trkseg></trk></gpx>').encode()


def nazwa_pliku(nazwa: str, rozsz: str) -> str:
    n = unicodedata.normalize("NFKD", nazwa.replace("ł", "l").replace("Ł", "L")).encode("ascii", "ignore").decode()
    return (re.sub(r"[^A-Za-z0-9]+", "-", n).strip("-")[:40] or "trasa") + "." + rozsz


def plik(katalog, t: dict, rodzaj: str) -> tuple[bytes, str, str]:
    return (gpx(katalog, t), "application/gpx+xml", nazwa_pliku(t["nazwa"], "gpx")) if rodzaj == "gpx" else (fit(katalog, t), "application/vnd.ant.fit", nazwa_pliku(t["nazwa"], "fit"))


# ---------- USB ----------
def mozna_usb() -> bool:
    return sys.platform == "win32"


def _dyski() -> list[Path]:
    return [Path(f"{x}:\\") for x in string.ascii_uppercase[2:]]


def _na_dysk(dane: bytes, nazwa: str) -> str | None:
    """Zegarek widoczny jako dysk z folderem GARMIN."""
    for d in _dyski():
        try:
            g = next((d / n for n in ("GARMIN", "Garmin") if (d / n).is_dir()), None)
            # folder „Garmin” na zwykłym dysku to nie zegarek: ten zawsze ma opis urządzenia GarminDevice.xml
            if not g or not any((g / n).is_file() for n in ("GarminDevice.xml", "GARMINDEVICE.XML")):
                continue
            cel = g / "NewFiles"
            cel.mkdir(exist_ok=True)
            (cel / nazwa).write_bytes(dane)
            return str(d)
        except OSError as e:
            LOG.warning("Zegarek na %s: %s", d, e)
    return None


_PS = r"""
$ErrorActionPreference='Stop'; [Console]::OutputEncoding=[Text.Encoding]::UTF8
$s=New-Object -ComObject Shell.Application; $plik=$env:KAT_KURS; $nazwa=[IO.Path]::GetFileNameWithoutExtension($plik); $w=@{stan='brak'}
function Pod($f,$n){ foreach($x in $f.Items()){ if($x.Name -ieq $n -and $x.IsFolder){ return $x } } }
foreach($u in $s.NameSpace(17).Items()){
  if($u.IsFileSystem -or -not $u.IsFolder){ continue }
  try{ $kand=@($u)+@($u.GetFolder.Items() | Where-Object { $_.IsFolder }) }catch{ continue }
  foreach($m in $kand){
    $g=Pod $m.GetFolder 'GARMIN'; if(-not $g){ continue }
    $n=Pod $g.GetFolder 'NewFiles'; if(-not $n){ $w=@{stan='folder';zegarek=$u.Name}; continue }
    $cel=$n.GetFolder; $cel.CopyHere($plik,20)
    $w=@{stan='nie';zegarek=$u.Name}
    for($i=0;$i -lt 50;$i++){ Start-Sleep -Milliseconds 400
      foreach($x in $cel.Items()){ if([IO.Path]::GetFileNameWithoutExtension($x.Name) -ieq $nazwa){ $w=@{stan='ok';zegarek=$u.Name}; break } }
      if($w.stan -eq 'ok'){ break } }
    break }
  if($w.stan -ne 'brak'){ break } }
$w | ConvertTo-Json -Compress
"""


def _przez_mtp(dane: bytes, nazwa: str) -> dict:
    with tempfile.TemporaryDirectory(prefix="kat-kurs-") as tmp:
        p = Path(tmp) / nazwa
        p.write_bytes(dane)
        r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-STA", "-ExecutionPolicy", "Bypass", "-EncodedCommand", base64.b64encode(_PS.encode("utf-16-le")).decode()],
                           capture_output=True, timeout=60, env={**os.environ, "KAT_KURS": str(p)}, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), check=False)
        try:
            return json.loads(r.stdout.decode("utf-8", "replace").strip().splitlines()[-1])
        except (ValueError, IndexError):
            LOG.warning("Zegarek przez MTP: %s", r.stderr.decode("utf-8", "replace")[:400])
            return {"stan": "blad"}


def na_zegarek(katalog, t: dict) -> dict:
    if not mozna_usb():
        raise trasy.BladTrasy("Kopiowanie na zegarek działa w programie na Windows. Pobierz plik FIT i skopiuj go do folderu GARMIN/NewFiles.")
    dane = fit(katalog, t)
    nazwa = nazwa_pliku(t["nazwa"], "fit")
    if _na_dysk(dane, nazwa):
        return {"ok": True, "zegarek": "Garmin"}
    try:
        w = _przez_mtp(dane, nazwa)
    except (OSError, subprocess.SubprocessError) as e:
        LOG.warning("Zegarek przez MTP: %s", e)
        w = {"stan": "blad"}
    if w.get("stan") == "ok":
        return {"ok": True, "zegarek": w.get("zegarek") or "Garmin"}
    raise trasy.BladTrasy({
        "brak": "Nie widzę zegarka. Podłącz go do tego komputera kablem i poczekaj, aż pojawi się w Eksploratorze Windows. Zamknij też Garmin Express, bo blokuje zegarek.",
        "nie": "Zegarek jest podłączony, ale plik się nie skopiował. Zamknij Garmin Express, odłącz zegarek, podłącz jeszcze raz i powtórz.",
        "folder": "Zegarek jest podłączony, ale nie udostępnia folderu na nowe trasy. Wyślij trasę przez Garmin Connect.",
    }.get(w.get("stan"), "Nie udało się połączyć z zegarkiem przez kabel. Wyślij trasę przez Garmin Connect."))
