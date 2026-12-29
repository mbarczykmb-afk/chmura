"""Filmy w każdym formacie — także bardzo stare (2000–2012): AVI z DivX/Xvid/MS-MPEG4/MJPEG, MPG/VOB (MPEG-1/2),
3GP/H.263 z telefonów, WMV, FLV, MOD/TOD/MTS z kamer, DV, Indeo, Cinepak…

Przeglądarka (okno programu, telefon) sama odtwarza tylko MP4/H.264 i WebM. Resztę ffmpeg przerabia w locie na
MP4 (H.264 + AAC, „fragmentowany” — odtwarzanie rusza od razu, bez czekania na cały plik); przeplot ze starych kamer
jest usuwany. Miniatura = klatka z ~1. sekundy. Oryginalny plik nie jest zmieniany.

ffmpeg: obok programu (instalator: <program>/ffmpeg/ffmpeg.exe), z pakietu imageio-ffmpeg albo z PATH.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import threading
from pathlib import Path

from .logi import LOG

# te zwykle odtworzy sama przeglądarka (H.264 / VP8 / VP9 / AV1); gdy nie (np. HEVC z iPhone'a) — przerabiamy
NATYWNE = {".mp4", ".m4v", ".mov", ".webm"}
_BEZ_OKNA = 0x08000000 if sys.platform == "win32" else 0  # CREATE_NO_WINDOW — bez migającej konsoli
_sciezka: list = []


def ffmpeg() -> str | None:
    """Ścieżka do ffmpeg albo None (wtedy filmy tylko w formatach, które zna przeglądarka)."""
    if _sciezka:
        return _sciezka[0]
    kandydaci = [os.environ.get("KATALOGATOR_FFMPEG")]
    exe = "ffmpeg.exe" if sys.platform == "win32" else "ffmpeg"
    for baza in (getattr(sys, "_MEIPASS", None), os.path.dirname(sys.executable), Path(__file__).parent.parent):
        if baza:
            kandydaci.append(os.path.join(str(baza), "ffmpeg", exe))
    try:
        import imageio_ffmpeg
        kandydaci.append(imageio_ffmpeg.get_ffmpeg_exe())
    except Exception:
        pass
    kandydaci.append(shutil.which("ffmpeg"))
    znaleziony = next((k for k in kandydaci if k and os.path.isfile(k)), None)
    _sciezka.append(znaleziony)
    LOG.info("ffmpeg: %s", znaleziony or "brak — stare formaty filmów bez podglądu")
    return znaleziony


def klatka(sciezka: str, szer: int = 480, sekunda: float = 1.0) -> bytes | None:
    """JPEG z klatki filmu (ok. 1. sekunda; krótszy film — pierwsza klatka)."""
    f = ffmpeg()
    if not f or not os.path.isfile(sciezka):
        return None
    for ss in (sekunda, 0):
        try:
            w = subprocess.run(
                [f, "-hide_banner", "-loglevel", "error", "-ss", str(ss), "-i", sciezka, "-frames:v", "1",
                 "-vf", f"yadif=deint=interlaced,scale='min({szer},iw)':-2", "-q:v", "4",
                 "-f", "image2pipe", "-vcodec", "mjpeg", "pipe:1"],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=45,
                creationflags=_BEZ_OKNA)
        except (OSError, subprocess.TimeoutExpired) as e:
            LOG.info("Klatka filmu %s: %s", sciezka, e)
            return None
        if w.stdout.startswith(b"\xff\xd8"):
            return w.stdout
    LOG.info("Klatka filmu %s: %s", sciezka, w.stderr.decode(errors="replace")[-300:])
    return None


_CZAS = re.compile(r"creation_time\s*:\s*(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2}):(\d{2})(\S*)")
_MIEJSCE = re.compile(r"location(?:-eng)?\s*:\s*([+-]\d{1,2}\.\d+)([+-]\d{1,3}\.\d+)")


def metadane(sciezka: str) -> dict:
    """Data nagrania i GPS odczytane przez ffmpeg — zapas dla filmów, których nagłówka nie umiemy przeczytać
    sami (stare 3GP z telefonów, nietypowe MP4). {"data": datetime|None, "lat": …, "lon": …}"""
    from datetime import datetime, timezone
    f = ffmpeg()
    wynik: dict = {"data": None, "lat": None, "lon": None}
    if not f:
        return wynik
    try:
        w = subprocess.run([f, "-hide_banner", "-i", sciezka], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.PIPE, timeout=30, creationflags=_BEZ_OKNA)
    except (OSError, subprocess.TimeoutExpired):
        return wynik
    tekst = w.stderr.decode("utf-8", errors="replace")
    wynik["czytelny"] = "Duration:" in tekst and "Invalid data found" not in tekst  # ffmpeg rozumie plik
    c = _CZAS.search(tekst)
    if c:
        try:
            d = datetime(*map(int, c.groups()[:6]))
            if c.group(7).endswith("Z"):  # UTC → czas lokalny
                d = d.replace(tzinfo=timezone.utc).astimezone().replace(tzinfo=None)
            if d.year >= 1990:
                wynik["data"] = d
        except ValueError:
            pass
    g = _MIEJSCE.search(tekst)
    if g:
        lat, lon = float(g.group(1)), float(g.group(2))
        if abs(lat) <= 90 and abs(lon) <= 180 and (lat or lon):
            wynik["lat"], wynik["lon"] = round(lat, 6), round(lon, 6)
    return wynik


def informacje(sciezka: str) -> dict:
    """ℹ Właściwości filmu: czas trwania, rozdzielczość, kodek (z ffmpeg)."""
    import re
    f = ffmpeg()
    if not f:
        return {}
    try:
        w = subprocess.run([f, "-hide_banner", "-i", sciezka], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.PIPE, timeout=30, creationflags=_BEZ_OKNA)
    except (OSError, subprocess.TimeoutExpired):
        return {}
    t = w.stderr.decode("utf-8", errors="replace")
    out: dict = {}
    m = re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", t)
    if m:
        out["czas"] = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    m = re.search(r"Video: (\w+)[^\n]*?, (\d{2,5})x(\d{2,5})", t)
    if m:
        out["kodek"], out["szer"], out["wys"] = m.group(1), int(m.group(2)), int(m.group(3))
    m = re.search(r"Audio: (\w+)", t)
    if m:
        out["dzwiek"] = m.group(1)
    return out


def polecenie_mp4(sciezka: str, od: float = 0, webm: bool = False) -> list[str] | None:
    """MP4 (H.264 + AAC) — najszerzej obsługiwany; WebM (VP8 + Opus) — zapas, gdy w systemie brak H.264
    (np. Windows „N” bez pakietu multimediów)."""
    f = ffmpeg()
    if not f:
        return None
    wejscie = [f, "-hide_banner", "-loglevel", "error", *(["-ss", f"{od:.2f}"] if od > 0 else []), "-i", sciezka,
               "-map", "0:v:0", "-map", "0:a:0?", "-sn", "-dn",
               "-vf", "yadif=deint=interlaced,scale='min(1280,iw)':-2,format=yuv420p"]
    if webm:
        return wejscie + ["-c:v", "libvpx", "-deadline", "realtime", "-cpu-used", "8", "-b:v", "2M", "-g", "48",
                          "-c:a", "libopus", "-b:a", "128k", "-ac", "2", "-f", "webm", "pipe:1"]
    return wejscie + ["-c:v", "libx264", "-preset", "veryfast", "-crf", "24", "-g", "48",
                      "-c:a", "aac", "-b:a", "128k", "-ac", "2",
                      "-movflags", "frag_keyframe+empty_moov+default_base_moof", "-f", "mp4", "pipe:1"]


HLS_S = 8   # długość kawałka filmu w sekundach
_hls = threading.BoundedSemaphore(3)   # iPad prosi o kilka kawałków naraz; więcej procesów ffmpeg tylko by się dławiło


def hls_lista(sciezka: str | None, adres) -> bytes | None:
    """Lista odtwarzania HLS dla iPada i iPhone'a: Safari nie odtwarza strumienia MP4 bez długości, a HLS zna z góry
    czas filmu i pozwala przewijać. `adres(nr)` podaje adres kawałka; kawałki przerabia `hls_kawalek` dopiero na prośbę."""
    czas = informacje(sciezka).get("czas", 0) if sciezka and os.path.isfile(sciezka) else 0
    if not czas:
        return None
    w = ["#EXTM3U", "#EXT-X-VERSION:3", f"#EXT-X-TARGETDURATION:{HLS_S}", "#EXT-X-MEDIA-SEQUENCE:0", "#EXT-X-PLAYLIST-TYPE:VOD"]
    nr = 0
    while nr == 0 or czas - nr * HLS_S > 0.1:   # ogonek krótszy niż parę klatek nie ma własnego kawałka
        w += [f"#EXTINF:{min(HLS_S, czas - nr * HLS_S):.3f},", adres(nr)]
        nr += 1
    return "\n".join([*w, "#EXT-X-ENDLIST", ""]).encode()


def hls_kawalek(sciezka: str | None, nr: int) -> bytes | None:
    """Jeden kawałek filmu (MPEG-TS, H.264 + AAC) ze znacznikami czasu od początku całego filmu."""
    f = ffmpeg()
    if not f or nr < 0 or not sciezka or not os.path.isfile(sciezka):
        return None
    od = nr * HLS_S
    pol = [f, "-hide_banner", "-loglevel", "error", *(["-ss", str(od)] if od else []), "-i", sciezka, "-t", str(HLS_S),
           "-map", "0:v:0", "-map", "0:a:0?", "-sn", "-dn", "-vf", "yadif=deint=interlaced,scale='min(1280,iw)':-2,format=yuv420p",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "24", "-g", "48", "-bf", "0",
           "-c:a", "aac", "-b:a", "128k", "-ac", "2", "-ar", "48000", "-mpegts_flags", "+initial_discontinuity",
           "-output_ts_offset", str(od), "-muxdelay", "0", "-muxpreload", "0", "-f", "mpegts", "pipe:1"]
    with _hls:
        try:
            w = subprocess.run(pol, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120,
                               creationflags=_BEZ_OKNA)
        except (OSError, subprocess.TimeoutExpired) as e:
            LOG.info("Film na iPada %s: %s", sciezka, e)
            return None
    if not w.stdout:
        LOG.info("Film na iPada %s: %s", sciezka, w.stderr.decode(errors="replace")[-300:])
    return w.stdout or None


def wyslij_mp4(handler, sciezka: str | None, od: float = 0, webm: bool = False) -> None:
    """Strumień MP4 przerabiany w locie — do <video>. Koniec połączenia = koniec filmu (bez długości z góry)."""
    from http import HTTPStatus
    pol = polecenie_mp4(sciezka, od, webm) if sciezka and os.path.isfile(sciezka) else None
    if not pol:
        handler.send_response(HTTPStatus.NOT_FOUND)
        handler.send_header("Content-Type", "text/plain; charset=utf-8")
        tresc = ("Brak ffmpeg — ten format filmu da się otworzyć tylko w programie Windows." if not ffmpeg()
                 else "Nie ma takiego filmu.").encode()
        handler.send_header("Content-Length", str(len(tresc)))
        handler.end_headers()
        handler.wfile.write(tresc)
        return
    proc = subprocess.Popen(pol, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            creationflags=_BEZ_OKNA)
    try:
        handler.send_response(HTTPStatus.OK)
        handler.send_header("Content-Type", "video/webm" if webm else "video/mp4")
        handler.send_header("Cache-Control", "no-store")
        handler.send_header("Connection", "close")
        handler.end_headers()
        handler.close_connection = True
        while True:
            kawalek = proc.stdout.read(64 * 1024)
            if not kawalek:
                break
            handler.wfile.write(kawalek)
    except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
        pass  # okno zamknięte / przewinięte — przerywamy przerabianie
    finally:
        proc.kill()
        proc.wait(timeout=10)
