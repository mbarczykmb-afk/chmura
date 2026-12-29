"""Filmy w starych formatach (AVI/DivX, MPG z przeplotem, 3GP, WMV): klatka do miniatury i MP4/WebM w locie."""

import io
import subprocess

import pytest

from katalogator import aplikacja, filmy

pytestmark = pytest.mark.skipif(not filmy.ffmpeg(), reason="brak ffmpeg")


def _film(sciezka, *opcje):
    subprocess.run([filmy.ffmpeg(), "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                    "testsrc=size=320x240:rate=25:duration=2", *opcje, str(sciezka)], check=True)


@pytest.mark.parametrize("nazwa,opcje", [
    ("divx_2009.avi", ["-c:v", "msmpeg4v2"]),
    ("kamera.mpg", ["-c:v", "mpeg2video", "-flags", "+ilme+ildct"]),
    ("telefon.3gp", ["-s", "176x144", "-c:v", "h263"]),
    ("stary.wmv", ["-c:v", "wmv2"]),
])
def test_stare_formaty(tmp_path, nazwa, opcje):
    p = tmp_path / nazwa
    _film(p, *opcje)
    k = filmy.klatka(str(p), 200)
    assert k and k.startswith(b"\xff\xd8")
    from PIL import Image
    assert Image.open(io.BytesIO(k)).size[0] <= 200  # nie powiększamy małych (3GP 176 px)
    for webm in (False, True):
        w = subprocess.run(filmy.polecenie_mp4(str(p), webm=webm), capture_output=True, timeout=60)
        assert w.returncode == 0 and len(w.stdout) > 1000
        assert w.stdout[4:8] == b"ftyp" if not webm else w.stdout[:4] == b"\x1a\x45\xdf\xa3"


def test_film_w_programie(tmp_path):
    import time
    zr = tmp_path / "filmy"
    zr.mkdir()
    _film(zr / "stary.avi", "-c:v", "mpeg4")
    stan = aplikacja.Stan(tmp_path / "dane")
    stan.zapisz_ustawienia({"zrodla": [{"sciezka": str(zr), "tryb": "kopiuj"}], "cel": ""})
    stan.rozpocznij_skan()
    while stan.zajety():
        time.sleep(0.05)
    fid = stan.z_db(lambda db: db.execute("SELECT rowid FROM pliki WHERE rodzaj='film'").fetchone()[0])
    j = stan.miniatura_filmu(fid)
    assert j.startswith(b"\xff\xd8") and stan.miniatura_filmu(fid) == j  # druga — z pamięci na dysku
    assert stan.galeria("wszystko").miniatura(fid).startswith(b"\xff\xd8")  # galeria i telefon — klatka z ffmpeg


@pytest.mark.parametrize("nazwa,opcje", [("stary.wmv", ["-c:v", "wmv2"]), ("kamera.mpg", ["-c:v", "mpeg2video", "-flags", "+ilme+ildct"]), ("divx.avi", ["-c:v", "msmpeg4v2"])])
def test_przewijanie_starego_formatu(tmp_path, nazwa, opcje):
    """Zgłoszenie z grudnia 2026: suwak nie działa w WMV. Pasek dostaje długość, a strumień rusza od wybranej sekundy."""
    from types import SimpleNamespace
    from katalogator import galeria
    p = tmp_path / nazwa
    subprocess.run([filmy.ffmpeg(), "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=25:duration=8", *opcje, str(p)], check=True)
    g = SimpleNamespace(sciezka=lambda i, r=None: str(p))
    assert round(galeria.obsluz_api(g, "/api/g/film-mp4", {"id": ["1"], "czas": ["1"]})[0]["czas"]) == 8
    assert galeria.obsluz_api(g, "/api/g/film-mp4", {"id": ["1"], "od": ["5"]})[2] == 5
    dalej = tmp_path / "od5.mp4"
    dalej.write_bytes(subprocess.run(filmy.polecenie_mp4(str(p), 5), capture_output=True, timeout=60).stdout)
    assert 2 <= filmy.informacje(str(dalej))["czas"] <= 4


def test_data_filmu_z_ffmpeg_gdy_naglowek_nieczytelny(tmp_path, monkeypatch):
    """Stary 3GP/MP4, którego nagłówka nie umiemy przeczytać („Invalid argument”) — data z ffmpeg."""
    import subprocess
    from katalogator import metadane
    f = filmy.ffmpeg()
    if not f:
        pytest.skip("brak ffmpeg")
    p = tmp_path / "Wideo 0001.mp4"
    subprocess.run([f, "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=duration=1:size=176x144:rate=10",
                    "-metadata", "creation_time=2006-05-04T10:11:12", "-c:v", "libx264", str(p)], check=True)
    q = tmp_path / "Wideo 0001.3gp"
    p.rename(q)

    def zepsuty(*_):
        raise OSError(22, "Invalid argument")
    monkeypatch.setattr(metadane, "z_mp4", zepsuty)
    m = metadane.odczytaj(str(q), "film", 0)
    assert m.blad is None and m.zrodlo_daty == "film" and m.data.year == 2006
