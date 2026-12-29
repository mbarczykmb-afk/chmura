"""📱 Katalogator na iPadzie (/ipad): ekran z zakładkami, zgody z komputera, filmy przez HLS."""

import json
import subprocess
import threading
import urllib.error
import urllib.request
from types import SimpleNamespace

import pytest

from katalogator import aplikacja, filmy, galeria, pilot


@pytest.fixture
def ipad(tmp_path):
    serwer, _, stan = aplikacja.uruchom_serwer(tmp_path / "dane")
    threading.Thread(target=serwer.serve_forever, daemon=True).start()
    s = galeria.SerwerGalerii(stan.galeria("wszystko"), port=0, pin="1357", host="127.0.0.1",
                              pilot=pilot.Pilot(stan, sterowanie=True), galerie=stan.galeria).start()

    def pyt(sciezka, dane=None, **nagl):
        r = urllib.request.Request(f"http://127.0.0.1:{s.port}{sciezka}", data=None if dane is None else json.dumps(dane).encode(),
                                   headers={"Content-Type": "application/json", **{k.replace("_", "-"): v for k, v in nagl.items()}})
        try:
            with urllib.request.urlopen(r, timeout=20) as o:
                return o.status, o.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()
    yield SimpleNamespace(pyt=pyt, stan=stan, serwer=s, token=json.loads(pyt("/api/g/zaloguj", {"pin": "1357"})[1])["t"])
    s.stop()
    serwer.shutdown()


def test_ekran_i_zakladki_za_zgoda(ipad):
    pyt, t = ipad.pyt, ipad.token
    kod, html = pyt("/ipad")
    assert kod == 200 and b"apple-mobile-web-app-capable" in html and b"apple-touch-icon" in html
    assert pyt("/ui/ipad/ipad.js")[0] == 200 and pyt("/ui/ipad/ikona-180.png")[1].startswith(b"\x89PNG")
    assert pyt("/api/ipad")[0] == 401
    st = json.loads(pyt("/api/ipad", X_Token=t)[1])
    assert st == {"program": True, "podroze": False, "wyspy": False, "sterowanie": True}
    ipad.stan.podroze_akcja({"podroze_telefon": True, "madera_telefon": True})
    st = json.loads(pyt("/api/ipad", X_Token=t)[1])
    assert st["podroze"] and st["wyspy"]


def test_wyspy_po_pinie_za_zgoda_i_nigdy_przez_most(ipad):
    pyt, t = ipad.pyt, ipad.token
    assert pyt("/api/wyspa?w=madera")[0] == 401
    assert pyt("/api/wyspa?w=madera", X_Token=t)[0] == 403                      # bez zgody na komputerze
    assert pyt("/api/wyspa", {"wyspa": "madera", "id": "PR1", "v": True}, X_Token=t)[0] == 403
    ipad.stan.podroze_akcja({"madera_telefon": True})
    assert pyt("/api/wyspa?w=madera")[0] == 401
    kod, tresc = pyt("/api/wyspa?w=madera", X_Token=t)
    d = json.loads(tresc)
    assert kod == 200 and d["pr"]
    kod, tresc = pyt("/api/wyspa", {"wyspa": "madera", "id": d["pr"][0]["id"], "v": True}, X_Token=t)
    assert kod == 200 and json.loads(tresc)["pr"]                                # oznaczenie z iPada trafia do programu
    ipad.serwer.pilot.sterowanie = False
    assert pyt("/api/wyspa?w=madera", X_Token=t)[0] == 200                       # oglądanie nie wymaga sterowania
    assert pyt("/api/podroze", X_Token=t)[0] == 403                              # zgoda na wyspy nie otwiera panelu z kluczami
    ipad.serwer.klucz_mostu, ipad.serwer.staly_most, ipad.serwer.most_zmiany = "k", "token-mostu", True
    most = {"X_Token": "token-mostu", "Host": "dom.tail.ts.net"}
    assert pyt("/api/wyspa?w=madera", **most)[0] == 403
    assert pyt("/api/wyspa", {"wyspa": "madera"}, **most)[0] == 403
    assert not any(json.loads(pyt("/api/ipad", **most)[1])[k] for k in ("program", "podroze", "wyspy"))


@pytest.mark.skipif(not filmy.ffmpeg(), reason="brak ffmpeg")
def test_stary_film_przez_hls(tmp_path):
    p = tmp_path / "stary.wmv"
    subprocess.run([filmy.ffmpeg(), "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=25:duration=18",
                    "-f", "lavfi", "-i", "sine=duration=18", "-c:v", "wmv2", "-c:a", "wmav2", str(p)], check=True)
    g = SimpleNamespace(sciezka=lambda i, r=None: str(p))
    lista, typ = galeria.obsluz_api(g, "/api/g/film-hls", {"id": ["7"], "z": ["przegladarka"], "t": ["klucz"]})
    wiersze = lista.decode().splitlines()
    kawalki = [w for w in wiersze if w.startswith("film-hls?")]
    assert typ == "application/vnd.apple.mpegurl" and wiersze[0] == "#EXTM3U" and wiersze[-1] == "#EXT-X-ENDLIST"
    assert kawalki == [f"film-hls?id=7&z=przegladarka&t=klucz&nr={n}" for n in range(3)]
    assert 17.5 < sum(float(w[8:-1]) for w in wiersze if w.startswith("#EXTINF:")) < 18.7
    dane, typ = galeria.obsluz_api(g, "/api/g/film-hls", {"id": ["7"], "nr": ["1"]})
    assert typ == "video/mp2t" and dane[0] == 0x47 and len(dane) % 188 == 0
    ts = tmp_path / "1.ts"
    ts.write_bytes(dane)
    w = subprocess.run([filmy.ffmpeg(), "-hide_banner", "-i", str(ts)], capture_output=True).stderr.decode(errors="replace")
    start = float(w.split("start: ")[1].split(",")[0])
    assert "h264" in w and "aac" in w and 7.8 < start < 8.2                     # znaczniki czasu od początku całego filmu
    assert filmy.hls_lista(str(tmp_path / "nie-ma.avi"), str) is None and filmy.hls_kawalek(None, 0) is None
