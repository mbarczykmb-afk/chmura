"""Serwer Przeglądarki dla telefonu i iPada (PIN)."""

from __future__ import annotations

import json
import os
import re
import secrets
import socket
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse
from typing import TYPE_CHECKING

from . import bez_czekania
from .galeria_api import ZMIANY_PLIKOW, obsluz_api, obsluz_usuwanie, wyslij_strumien, wyslij_zip, zip_klucz
from .galeria_wspolne import UI, _BLOKADA_PIN, _FILTR, plik_ui

if TYPE_CHECKING:
    from .galeria import Galeria


# --- serwer dla telefonu (tylko odczyt, PIN) ------------------------------------------------------

def adresy_ip() -> list[str]:
    """Adresy tego komputera w sieci domowej i w Tailscale (100.x) — do wpisania w telefonie."""
    wynik = []
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith("127.") and ip not in wynik:
                wynik.append(ip)
    except OSError:
        pass
    try:  # adres „wychodzący” (bez wysyłania czegokolwiek)
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("192.168.0.1", 9))
        ip = s.getsockname()[0]
        s.close()
        if not ip.startswith("127.") and ip not in wynik:
            wynik.insert(0, ip)
    except OSError:
        pass
    return sorted(wynik, key=lambda a: (not a.startswith(("192.168.", "10.", "172.")), not a.startswith("100.")))


def _normalizuj_klucz(k: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (k or "").lower())


def losowy_pin() -> str:
    return f"{secrets.randbelow(10**6):06d}"


class _Kawalki:
    """Najwyżej `n` bajtów ze strumienia — ciało zapytania przekazywane dalej bez wczytywania całości."""

    def __init__(self, f, n: int):
        self.f, self.zostalo = f, n

    def read(self, ile: int = -1) -> bytes:
        if self.zostalo <= 0:
            return b""
        k = self.f.read(self.zostalo if ile is None or ile < 0 else min(ile, self.zostalo))
        self.zostalo -= len(k)
        return k


CZAS_ODBIORU = 120   # s ciszy w trakcie odbierania pliku z telefonu


class SerwerGalerii:
    """HTTP na wszystkich interfejsach; dostęp po PIN-ie (token w przeglądarce telefonu). Galeria tylko do odczytu;
    z `pilot` (program na komputerze) telefon widzi też stan pracy i może uruchamiać kolejne kroki."""

    ZAKRESY = ("biblioteka", "wszystko", "przegladarka")

    def __init__(self, galeria: Galeria, port: int = 8765, pin: str | None = None, host: str = "0.0.0.0",
                 pilot=None, galerie=None, staly_token: str | None = None):
        self.galeria = galeria
        self.pilot = pilot        # pilot.Pilot — stan i sterowanie programem
        self.galerie = galerie    # zakres -> Galeria (telefon wybiera: biblioteka / wszystko / przeglądarka)
        self.pin = pin or losowy_pin()
        self.tokeny: set[str] = set()
        self.staly_token = staly_token  # przy własnym PIN-ie: telefon zostaje zalogowany po restarcie programu
        # 🌍 most do domu (Tailscale Funnel): wejście tylko długim kluczem, osobne tokeny, domyślnie tylko oglądanie
        self.klucz_mostu: str | None = None
        self.staly_most: str | None = None
        self.tokeny_most: set[str] = set()
        self.most_zmiany = False
        self.nieudane: dict[str, list[float]] = {}
        self.serwer = ThreadingHTTPServer((host, port), self._handler())
        self.serwer.daemon_threads = True
        self.port = self.serwer.server_address[1]
        self.watek: threading.Thread | None = None

    def start(self) -> "SerwerGalerii":
        self.watek = threading.Thread(target=self.serwer.serve_forever, daemon=True)
        self.watek.start()
        return self

    def stop(self) -> None:
        self.serwer.shutdown()
        self.serwer.server_close()

    def adresy(self) -> list[str]:
        return [f"http://{ip}:{self.port}/" for ip in adresy_ip()]

    def _handler(self):
        s = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _wyslij(self, tresc, typ="application/json; charset=utf-8", kod=HTTPStatus.OK):
                if tresc is None:
                    tresc, typ, kod = b"", "text/plain", HTTPStatus.NOT_FOUND
                dane = (json.dumps(tresc, ensure_ascii=False).encode() if not isinstance(tresc, (bytes, str))
                        else tresc.encode() if isinstance(tresc, str) else tresc)
                self.send_response(kod)
                self.send_header("Content-Type", typ)
                self.send_header("Content-Length", str(len(dane)))
                # strony programu zawsze świeże: inaczej po aktualizacji telefon jeszcze godzinę pokazywał stare przyciski
                strona = typ.startswith(("text/html", "text/javascript", "text/css"))
                self.send_header("Cache-Control", "no-store" if typ.startswith("application/json") or dane == bez_czekania.PUSTY else
                                 "no-cache" if strona else "max-age=3600")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.wfile.write(dane)

            def _z_mostu(self) -> bool:
                """Zapytanie z internetu przez most (Tailscale Funnel / Serve): adres *.ts.net albo pośrednik na
                tym komputerze. Sam PIN tu nie wystarcza — potrzebny klucz mostu."""
                host = (self.headers.get("Host") or "").split(":")[0].lower()
                if host.endswith(".ts.net"):
                    return True
                return self.client_address[0] in ("127.0.0.1", "::1") and bool(
                    self.headers.get("X-Forwarded-For") or self.headers.get("Tailscale-Funnel-Request"))

            def _znany(self, t) -> bool:
                if not t:
                    return False
                if self._z_mostu():
                    return bool(s.klucz_mostu) and (t in s.tokeny_most or bool(s.staly_most) and
                                                    secrets.compare_digest(t, s.staly_most))
                return t in s.tokeny or bool(s.staly_token) and secrets.compare_digest(t, s.staly_token)

            def _most_zabronione(self, u) -> bool:
                """Przez most: tylko Przeglądarka do oglądania (bez pilota, pełnego programu i zmian)."""
                if not self._z_mostu():
                    return False
                if not s.klucz_mostu:
                    self._wyslij({"blad": "Most do domu jest wyłączony."}, kod=HTTPStatus.FORBIDDEN)
                    return True
                if s.most_zmiany and u.path != "/api/os-czasu":   # historia lokalizacji nigdy przez most
                    return False
                if self.command == "POST":
                    ok = u.path in ("/api/g/zaloguj", "/api/g/zip")
                else:
                    ok = u.path in ("/", "/galeria") or u.path.startswith(("/ui/", "/api/g/", "/a/"))
                if not ok:
                    self._wyslij({"blad": "Przez most do domu można tylko oglądać zdjęcia."}, kod=HTTPStatus.FORBIDDEN)
                return not ok

            def _sesja(self) -> str:
                """Ciasteczko sesji z logowania PIN-em — pełny program przez przeglądarkę telefonu (obrazki, filmy)."""
                for k in (self.headers.get("Cookie") or "").split(";"):
                    nazwa, _, wart = k.strip().partition("=")
                    if nazwa == "kat_s":
                        return wart
                return ""

            def _ok(self, q) -> bool:
                return (self._znany(self.headers.get("X-Token") or q.get("t", [""])[0]) or
                        self._znany(self._sesja()))

            def _ciasteczko(self, t: str) -> None:
                self.send_header("Set-Cookie", f"kat_s={t}; Path=/; HttpOnly; SameSite=Lax; Max-Age=31536000")

            def _przekieruj(self, dokad: str, t: str | None = None) -> None:
                self.send_response(HTTPStatus.SEE_OTHER)
                if t:
                    self._ciasteczko(t)
                self.send_header("Location", dokad)
                self.send_header("Content-Length", "0")
                self.end_headers()

            # --- 🖥 pełny program z telefonu: zapytania przekazywane do programu na komputerze -------------
            # nie z telefonu: zamykanie, aktualizacje, Podróże (klucze i lokalizacje), a także wszystko, co zdradza
            # klucz mostu / PIN albo otwiera dostęp z internetu (most, zdalna pomoc), autostart, kopia, odzyskiwanie
            ZABRONIONE = ("/api/zamknij", "/api/wyspa", "/api/aktualizacja/instaluj", "/api/podroze", "/api/most", "/api/telefon",
                          "/api/ustawienia-programu", "/api/zdalna", "/api/autostart", "/api/kopia", "/api/odzysk",
                          "/api/twarze/silnik", "/api/projekty/usun", "/api/kopia-ustawien", "/api/historia-ustawien", "/api/opisy", "/api/diagnostyka", "/api/reguly")

            def _pelny(self):
                return s.pilot.pelny() if s.pilot is not None else None

            def _wyspa_ipad(self, q) -> None:
                """🌴 Moja Madera / Moja Majorka na iPadzie: ta sama zakładka co w programie. Zgoda ta sama co dla aplikacji
                na telefonie (to zdjęcia i historia lokalizacji), nigdy przez most."""
                if self._z_mostu():
                    return self._wyslij({"blad": "Te dane nie są dostępne przez most — połącz się przez dom albo Tailscale."},
                                        kod=HTTPStatus.FORBIDDEN)
                if not self._ok(q):
                    return self._wyslij({"blad": "Podaj PIN"}, kod=HTTPStatus.UNAUTHORIZED)
                stan = getattr(s.pilot, "stan", None)
                if stan is None:
                    return self._wyslij(None)
                if not stan.podroze_ust().get("madera_telefon"):
                    return self._wyslij({"blad": "Włącz na komputerze: ✈ Podróże → Dane i zdjęcia → 🌴 Aplikacje Moja Madera i Moja Majorka → "
                                                 "„Udostępnij dane Madery i Majorki”."}, kod=HTTPStatus.FORBIDDEN)
                glowny = getattr(stan, "glowny", None)
                return self._przekaz(cel=glowny) if glowny else self._wyslij(None)

            def _trasy(self, q) -> None:
                """🥾 Wycieczki na telefonie i iPadzie: po PIN-ie, bez osobnej zgody (to nowe trasy, nie historia lokalizacji), nigdy przez most."""
                if self._z_mostu():
                    return self._wyslij({"blad": "Te dane nie są dostępne przez most — połącz się przez dom albo Tailscale."}, kod=HTTPStatus.FORBIDDEN)
                if not self._ok(q):
                    return self._wyslij({"blad": "Podaj PIN"}, kod=HTTPStatus.UNAUTHORIZED)
                glowny = getattr(getattr(s.pilot, "stan", None), "glowny", None)
                return self._przekaz(cel=glowny) if glowny else self._wyslij(None)

            def _ipad(self) -> dict:
                """Co pokazać na ekranie iPada (/ipad): które zakładki są włączone na komputerze."""
                stan = None if self._z_mostu() else getattr(s.pilot, "stan", None)
                ust = stan.podroze_ust() if stan is not None else {}
                return {"program": stan is not None, "podroze": bool(ust.get("podroze_telefon")), "wyspy": bool(ust.get("madera_telefon")),
                        "sterowanie": bool(s.pilot is not None and s.pilot.sterowanie)}

            def _przekaz(self, sciezka_glowna: str | None = None, cel=None) -> None:
                import http.client
                from urllib.parse import urlencode
                wyspa_ok = cel is not None   # zgoda sprawdzona w _wyspa_ipad i _trasy
                cel = cel or self._pelny()
                if not cel:
                    return self._wyslij({"blad": "Pełny program z telefonu jest wyłączony — na komputerze: 📱 → "
                                                 "„Pozwól sterować z telefonu”."}, kod=HTTPStatus.FORBIDDEN)
                port, token = cel
                u = urlparse(self.path)
                if not wyspa_ok and any(u.path == z or u.path.startswith(z + "/") for z in self.ZABRONIONE):
                    return self._wyslij({"blad": "Tego nie da się zrobić z telefonu."}, kod=HTTPStatus.FORBIDDEN)
                q = parse_qs(u.query, keep_blank_values=True)
                q["t"] = [token]
                adres = (sciezka_glowna or u.path) + "?" + urlencode(q, doseq=True)
                n = int(self.headers.get("Content-Length") or 0)
                # duże wysyłki (📤 filmy z telefonu) — przekazywane kawałkami, bez trzymania w pamięci
                tresc = (_Kawalki(self.rfile, n) if n > 8 * 1024 * 1024 else self.rfile.read(n)) if n else None
                naglowki = {"X-Token": token, "X-Z-Telefonu": "1"}  # program wie, że to telefon (ukryte albumy)
                if n:
                    naglowki["Content-Length"] = str(n)
                for k in ("Content-Type", "Range"):
                    if self.headers.get(k):
                        naglowki[k] = self.headers[k]
                pol = http.client.HTTPConnection("127.0.0.1", port, timeout=900)
                try:
                    pol.request(self.command, adres, body=tresc, headers=naglowki)
                    r = pol.getresponse()
                    self.send_response(r.status)
                    dlugosc = r.getheader("Content-Length")
                    for k in ("Content-Type", "Content-Length", "Content-Range", "Accept-Ranges", "Cache-Control",
                              "Content-Disposition"):
                        if r.getheader(k):
                            self.send_header(k, r.getheader(k))
                    if not dlugosc:
                        self.send_header("Connection", "close")
                        self.close_connection = True
                    self.end_headers()
                    while True:
                        kawalek = r.read(64 * 1024)
                        if not kawalek:
                            break
                        self.wfile.write(kawalek)
                except (OSError, http.client.HTTPException):
                    pass  # telefon zamknął połączenie / program na komputerze zamknięty
                finally:
                    pol.close()

            def _album(self, u, q):
                """🔗 Udostępniony album: /a/<token>[/api|min|pod|film|oryg|zip] — bez PIN-u, tylko ten album."""
                _FILTR.rodzaj = _FILTR.kolejnosc = ""
                cz = u.path.split("/")
                token, co = cz[2] if len(cz) > 2 else "", cz[3] if len(cz) > 3 else ""
                galerie = [s.galerie("wszystko"), s.galerie("przegladarka")] if s.galerie is not None else [s.galeria]
                g = album = None
                for kand in galerie:
                    album = kand.album_tokenu(token)
                    if album:
                        g = kand
                        break
                if not album:
                    return self._wyslij("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'>"
                                        "<body style='font:16px system-ui;padding:30px;text-align:center'>"
                                        "<h2>🔗 Ten link już nie działa</h2><p>Album nie jest już udostępniany albo minęła data ważności linku.</p>",
                                        "text/html; charset=utf-8", HTTPStatus.NOT_FOUND)
                if co == "":
                    return self._wyslij((UI / "album.html").read_bytes(), "text/html; charset=utf-8")
                if co == "api":
                    k = g.kolekcja("album", album, 0, 5000)
                    return self._wyslij({"nazwa": k.get("nazwa"), "pliki": k.get("pliki", [])})
                if co == "zip":
                    return wyslij_zip(self, g.pliki_zip(album=album), g.nazwa_albumu(album))
                try:
                    id_ = int(q.get("id", ["0"])[0])
                except ValueError:
                    id_ = 0
                if not g.w_albumie(album, id_):
                    return self._wyslij(None)
                if co == "min":
                    return self._wyslij(g.miniatura(id_, bool(q.get("s"))), "image/jpeg")
                if co == "pod":
                    return self._wyslij(g.podglad(id_), "image/jpeg")
                if co == "film":
                    return wyslij_strumien(self, g.sciezka(id_, "film"))
                if co == "oryg":
                    sc = g.sciezka(id_, "zdjecie")
                    if not sc or not os.path.isfile(sc):
                        return self._wyslij(None)
                    from urllib.parse import quote
                    with open(sc, "rb") as f:
                        dane = f.read()
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", "application/octet-stream")
                    self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{quote(os.path.basename(sc))}")
                    self.send_header("Content-Length", str(len(dane)))
                    self.end_headers()
                    self.wfile.write(dane)
                    return None
                return self._wyslij(None)

            def _madera(self, g, u, q, dane=None):
                """🌴 Aplikacja „Madera”: wyprawy, zdjęcia i przewodnik — po PIN-ie, za zgodą na komputerze, nigdy przez most."""
                from . import madera
                if self._z_mostu():
                    return self._wyslij({"blad": "Te dane nie są dostępne przez most — połącz się przez dom albo Tailscale."},
                                        kod=HTTPStatus.FORBIDDEN)
                stan = getattr(s.pilot, "stan", None)
                if stan is None:
                    return self._wyslij(None)
                if not stan.podroze_ust().get("madera_telefon"):
                    return self._wyslij({"blad": "Włącz na komputerze: ✈ Podróże → Dane i zdjęcia → 🌴 Aplikacje Moja Madera i Moja Majorka → "
                                                 "„Udostępnij dane Madery i Majorki”."}, kod=HTTPStatus.FORBIDDEN)
                _FILTR.okno, _FILTR.rodzaj, _FILTR.kolejnosc, _FILTR.aparat, _FILTR.pora, _FILTR.autor = False, "", "", None, "", ""
                try:
                    if dane is not None:
                        from . import wyspa as wsp
                        klucz = (q.get("wyspa") or ["madera"])[0]
                        if klucz not in madera.OBSZARY:
                            return self._wyslij(None)
                        return self._wyslij(wsp.scal(stan.katalog, klucz, dane))
                    w = madera.odpowiedz(stan.katalog, g, u.path, q)
                except Exception as e:  # noqa: BLE001 — nie wywracamy serwera
                    return self._wyslij({"blad": str(e)}, kod=HTTPStatus.INTERNAL_SERVER_ERROR)
                if w is None:
                    return self._wyslij(None)
                if u.path.endswith("/wyprawy"):   # aplikacja sama przełącza się między adresem domowym a Tailscale
                    w = ({**w[0], "adresy": s.adresy()}, None)
                return self._wyslij(w[0], w[1]) if w[1] else self._wyslij(w[0])

            def _podroze(self, u, q):
                """✈ Podróże w aplikacji „Katalogator” na telefonie: tylko odczyt, po PIN-ie, za zgodą na komputerze
                (to historia lokalizacji), nigdy przez most."""
                from urllib.parse import unquote

                from . import podroze
                if self._z_mostu():
                    return self._wyslij({"blad": "Podróże nie są dostępne przez most — połącz się przez dom albo Tailscale."},
                                        kod=HTTPStatus.FORBIDDEN)
                if not self._ok(q):
                    return self._wyslij({"blad": "Podaj PIN"}, kod=HTTPStatus.UNAUTHORIZED)
                stan = getattr(s.pilot, "stan", None)
                if stan is None:
                    return self._wyslij(None)
                if not stan.podroze_ust().get("podroze_telefon"):
                    return self._wyslij({"blad": "Włącz na komputerze: ✈ Podróże → Dane i zdjęcia → 📱 Podróże na telefonie → "
                                                 "„Pokazuj Podróże na telefonie”."}, kod=HTTPStatus.FORBIDDEN)
                if u.path == "/podroze":
                    return self._przekieruj("/podroze/")
                rel = unquote(u.path[len("/podroze/"):])
                if self.command == "POST":   # aplikacja prosi tylko o ponowne wczytanie danych
                    return self._wyslij({"success": True} if rel == "api/reindex" else None)
                if rel in ("", "index.html"):
                    stan.podroze_samo()   # nowe wyprawy i nazwy także po otwarciu z telefonu
                    return self._wyslij((podroze.UI_PODROZE / "index.html").read_bytes(), "text/html; charset=utf-8")
                try:
                    w = bez_czekania.odpowiedz(self, lambda: podroze.odpowiedz_get(
                        stan.katalog, rel, q, stan.podroze_korzenie(), stan.podroze_szukaj, stan,
                        ukryte=stan.podroze_ukryte() if rel in ("api/library-photos", "api/library-counts", "api/library-best", "api/library-offline", "api/library-twarz", "api/photo") else ()))
                except Exception as e:  # noqa: BLE001 — nie wywracamy serwera
                    return self._wyslij({"blad": str(e)}, kod=HTTPStatus.INTERNAL_SERVER_ERROR)
                if w[0] == bez_czekania.PUSTY:
                    return self._wyslij(*w)
                if w[0] == "plik":
                    return podroze.wyslij_plik(self, w[1], w[2], w[3])
                if w[0] == "bajty":
                    return self._wyslij(w[1], w[2])
                if w[0] == "json":
                    return self._wyslij(w[1], kod=w[2] if len(w) > 2 else HTTPStatus.OK)
                if w[0] == "zabronione":
                    return self._wyslij({"blad": "Zdjęcie spoza biblioteki"}, kod=HTTPStatus.FORBIDDEN)
                return self._wyslij(None)

            def do_GET(self):
                self.connection.settimeout(None)   # film zatrzymany na pauzie może czekać dowolnie długo
                u = urlparse(self.path)
                q = parse_qs(u.query)
                if self._most_zabronione(u):
                    return None
                if u.path == "/podroze" or u.path.startswith("/podroze/"):
                    return self._podroze(u, q)
                if u.path == "/" and self._z_mostu():  # zdalnie: od razu Przeglądarka (bez pilota)
                    return self._wyslij((UI / "galeria.html").read_bytes(), "text/html; charset=utf-8")
                if u.path.startswith("/a/"):
                    return self._album(u, q)
                if u.path == "/ipad":   # 📱 iPad: Przeglądarka, Podróże i wyspy jako jedna aplikacja z ikoną (Safari → Do ekranu początkowego)
                    return self._wyslij((UI / "ipad" / "index.html").read_bytes(), "text/html; charset=utf-8")
                if u.path == "/api/ipad":
                    return self._wyslij(self._ipad()) if self._ok(q) else self._wyslij({"blad": "Podaj PIN"}, kod=HTTPStatus.UNAUTHORIZED)
                if u.path == "/api/trasy" or u.path.startswith("/api/trasy/"):
                    return self._trasy(q)
                if u.path == "/api/wyspa" or u.path.startswith("/api/wyspa/"):
                    return self._wyspa_ipad(q)
                if u.path == "/program":  # 🖥 pełny program (duplikaty, dokumenty, drzewo…) — po PIN-ie
                    t = q.get("s", [""])[0]
                    if self._znany(t):
                        return self._przekieruj("/program", t)  # ciasteczko sesji z tokenu pilota
                    if not self._znany(self._sesja()):
                        return self._przekieruj("/?dalej=/program")
                    return self._przekaz("/")
                if (s.pilot is not None and u.path not in ("/", "/galeria") and not u.path.startswith(("/ui/", "/api/g/"))
                        and u.path != "/api/pilot"):
                    if not self._ok(q):
                        return self._wyslij({"blad": "Podaj PIN"}, kod=HTTPStatus.UNAUTHORIZED)
                    return self._przekaz()
                if u.path == "/" and s.pilot is not None:
                    return self._wyslij((UI / "pilot.html").read_bytes(), "text/html; charset=utf-8")
                if u.path in ("/", "/galeria"):
                    return self._wyslij((UI / "galeria.html").read_bytes(), "text/html; charset=utf-8")
                if u.path.startswith("/ui/"):
                    p = plik_ui(u.path)
                    return self._wyslij(*p) if p else self._wyslij(None)
                if not self._ok(q):
                    return self._wyslij({"blad": "Podaj PIN"}, kod=HTTPStatus.UNAUTHORIZED)
                if u.path == "/api/pilot":
                    return self._wyslij(s.pilot.status() if s.pilot else None)
                g = s.galeria
                z = q.get("z", [""])[0]
                if s.galerie is not None and z in s.ZAKRESY and not self._z_mostu():   # przez most: tylko ustawiony zakres
                    g = s.galerie(z)
                if u.path.startswith("/api/g/madera/"):
                    return self._madera(g, u, q)
                try:
                    w = bez_czekania.odpowiedz(self, lambda: obsluz_api(g, u.path, q))
                except Exception as e:  # pragma: no cover - nie wywracamy serwera
                    return self._wyslij({"blad": str(e)}, kod=HTTPStatus.INTERNAL_SERVER_ERROR)
                if w is None:
                    return self._wyslij(None)
                if w[0] == "film":
                    return wyslij_strumien(self, w[1])
                if w[0] == "film-mp4":
                    from . import filmy
                    return filmy.wyslij_mp4(self, w[1], w[2], w[3])
                if w[0] == "zip":
                    return wyslij_zip(self, w[1], w[2])
                return self._wyslij(w[0], w[1]) if w[1] else self._wyslij(w[0])

            def do_POST(self):
                self.connection.settimeout(CZAS_ODBIORU)   # telefon zniknął w połowie wysyłania — nie czekamy na niego bez końca
                u = urlparse(self.path)
                if self._most_zabronione(u):
                    return None
                if u.path.startswith("/podroze/"):
                    self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 10000))
                    return self._podroze(u, parse_qs(u.query))
                if u.path.startswith("/api/trasy/"):
                    return self._trasy(parse_qs(u.query))
                if u.path == "/api/wyspa":
                    return self._wyspa_ipad(parse_qs(u.query))
                if u.path.startswith("/api/pilot/") and s.pilot is not None:
                    if not self._ok(parse_qs(u.query)):
                        return self._wyslij({"blad": "Podaj PIN"}, kod=HTTPStatus.UNAUTHORIZED)
                    try:
                        n = int(self.headers.get("Content-Length") or 0)
                        dane = json.loads(self.rfile.read(min(n, 10000)) or b"{}")
                        dane = dane if isinstance(dane, dict) else {}
                    except ValueError:
                        dane = {}
                    try:
                        blad = s.pilot.akcja(u.path.rsplit("/", 1)[1], dane)
                    except Exception as e:  # pragma: no cover - nie wywracamy serwera
                        blad = str(e)
                    if blad:
                        return self._wyslij({"blad": blad}, kod=HTTPStatus.BAD_REQUEST)
                    return self._wyslij(s.pilot.status())
                if u.path == "/api/g/madera/stan":   # 🌴 oznaczenia i plan z aplikacji na telefonie ↔ zakładka na komputerze
                    q = parse_qs(u.query)
                    if not self._ok(q):
                        return self._wyslij({"blad": "Podaj PIN"}, kod=HTTPStatus.UNAUTHORIZED)
                    n = int(self.headers.get("Content-Length") or 0)
                    if n > 1_000_000:
                        return self._wyslij({"blad": "Za dużo danych."}, kod=HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
                    try:
                        dane = json.loads(self.rfile.read(n) or b"{}")
                    except ValueError:
                        dane = {}
                    return self._madera(s.galeria, u, q, dane if isinstance(dane, dict) else {})
                if u.path == "/api/g/zip":  # tylko odczyt — także bez sterowania
                    if not self._ok(parse_qs(u.query)):
                        return self._wyslij({"blad": "Podaj PIN"}, kod=HTTPStatus.UNAUTHORIZED)
                    try:
                        n = int(self.headers.get("Content-Length") or 0)
                        dane = json.loads(self.rfile.read(min(n, 200000)) or b"{}")
                    except ValueError:
                        dane = {}
                    ids = [int(x) for x in (dane.get("ids") or []) if str(x).isdigit()] if isinstance(dane, dict) else []
                    return self._wyslij(zip_klucz(ids))
                if u.path in ZMIANY_PLIKOW and s.pilot is not None:
                    q = parse_qs(u.query)
                    if not self._ok(q):
                        return self._wyslij({"blad": "Podaj PIN"}, kod=HTTPStatus.UNAUTHORIZED)
                    if not s.pilot.sterowanie:
                        return self._wyslij({"blad": "Zmiany z telefonu są wyłączone — włącz sterowanie "
                                                     "na komputerze (📱)."}, kod=HTTPStatus.FORBIDDEN)
                    blad = s.pilot.zajety_projekt(q.get("z", [""])[0])
                    if blad:
                        return self._wyslij({"blad": blad}, kod=HTTPStatus.CONFLICT)
                    try:
                        n = int(self.headers.get("Content-Length") or 0)
                        dane = json.loads(self.rfile.read(min(n, 200000)) or b"{}")
                    except ValueError:
                        dane = {}
                    z = q.get("z", [""])[0]
                    g = s.galerie(z) if s.galerie is not None and z in s.ZAKRESY and not self._z_mostu() else s.galeria
                    w = obsluz_usuwanie(g, u.path, dane if isinstance(dane, dict) else {}, okno=False)
                    s.pilot.po_usunieciu(z, w, u.path)
                    return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if "blad" in w else HTTPStatus.OK)
                if u.path != "/api/g/zaloguj":
                    if s.pilot is not None and self._ok(parse_qs(u.query)):
                        return self._przekaz()  # pełny program: zapisy, decyzje, odkładanie…
                    return self._wyslij(None)
                most = self._z_mostu()
                ip = "most" if most else self.client_address[0]  # przez most wszyscy przychodzą z 127.0.0.1
                teraz = time.time()
                with _BLOKADA_PIN:   # próba zapisana PRZED porównaniem — równoległe zapytania nie obejdą limitu
                    for k in list(s.nieudane):
                        s.nieudane[k] = [t for t in s.nieudane[k] if teraz - t < 300]
                        if not s.nieudane[k]:
                            del s.nieudane[k]
                    proby = s.nieudane.get(ip, [])
                    if len(proby) >= 8 or sum(map(len, s.nieudane.values())) >= 40:   # na adres i łącznie
                        return self._wyslij({"blad": "Za dużo prób — spróbuj za 5 minut."}, kod=HTTPStatus.TOO_MANY_REQUESTS)
                    s.nieudane[ip] = proby + [teraz]
                try:
                    n = int(self.headers.get("Content-Length") or 0)
                    pin = str(json.loads(self.rfile.read(min(n, 1000)) or b"{}").get("pin", "")).strip()
                except (ValueError, AttributeError):
                    pin = ""
                if most:  # przez most tylko klucz mostu — krótki PIN telefonu nie wystarcza w internecie
                    dobry = bool(pin and s.klucz_mostu) and secrets.compare_digest(
                        _normalizuj_klucz(pin), _normalizuj_klucz(s.klucz_mostu))
                else:
                    dobry = bool(pin) and secrets.compare_digest(pin, s.pin)
                if dobry:
                    with _BLOKADA_PIN:   # udana próba nie liczy się do limitu
                        if teraz in s.nieudane.get(ip, []):
                            s.nieudane[ip].remove(teraz)
                    t = (s.staly_most if most else s.staly_token) or secrets.token_urlsafe(24)
                    (s.tokeny_most if most else s.tokeny).add(t)
                    dane = json.dumps({"t": t}).encode()
                    self.send_response(HTTPStatus.OK)
                    self._ciasteczko(t)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Content-Length", str(len(dane)))
                    self.end_headers()
                    self.wfile.write(dane)
                    return
                time.sleep(1)
                return self._wyslij({"blad": "Zły klucz mostu" if most else "Zły PIN"}, kod=HTTPStatus.UNAUTHORIZED)
        return H
