"""Obsługa zapytań okna programu: strony, zdjęcia i całe /api."""

from __future__ import annotations

import http.cookies
import json
import os
import re
import secrets
import subprocess
import threading
import time
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse
from typing import TYPE_CHECKING

from . import (__version__, aktualizacje, analiza, autorzy, bez_czekania, dodatki, duplikaty, dyski, dzis,
               filmy, galeria, kategorie, kontrola, logi, madera, naprawa, odzyskiwanie, planista, podroze, projekty,
               przychodzace, reguly, serwis, slady, sprzatanie, trasy, usuwanie, wykonawca, wyprawy, wyspa, wysylanie, znikniete)
from .logi import LOG
from .pomocnicze import UI, W_TOKU, _int, _podobne_hurtem, autostart, autostart_mozliwy, ustaw_autostart

if TYPE_CHECKING:
    from .aplikacja import Stan


def _handler(stan: Stan, token: str, zamknij):
    token_podroze = secrets.token_urlsafe(24)   # ciasteczko Podróży: osobny token, tylko do /podroze/

    class H(BaseHTTPRequestHandler):
        server_version = "Katalogator"

        def log_message(self, *a):  # bez wypisywania do konsoli (aplikacja okienkowa)
            pass

        def _ok_token(self, q) -> bool:
            return secrets.compare_digest(self.headers.get("X-Token") or q.get("t", [""])[0], token)

        def _wyslij(self, tresc, typ="application/json; charset=utf-8", kod=HTTPStatus.OK, dodatkowe=None):
            if not isinstance(tresc, (bytes, str)):
                tresc = json.dumps(tresc, ensure_ascii=False)
            dane = tresc.encode("utf-8") if isinstance(tresc, str) else tresc
            if self.command == "POST":
                stan.zmiana()  # po wykonaniu operacji, przed odpowiedzią — odśwież podsumowania
            self.send_response(kod)
            self.send_header("Content-Type", typ)
            self.send_header("Content-Length", str(len(dane)))
            for n, v in {"Cache-Control": "no-store", **(dodatkowe or {})}.items():
                self.send_header(n, v)
            self.end_headers()
            self.wfile.write(dane)

        def _trasy(self, u, q, dane=None):
            """🥾 Wycieczki: propozycje tras, rysowanie i wysyłka na zegarek — to samo na komputerze i telefonie."""
            telefon = bool(self.headers.get("X-Z-Telefonu"))
            try:   # położenie domu to część historii lokalizacji: na telefonie tylko za zgodą na Podróże
                w = trasy.odpowiedz(stan.katalog, u.path, q, dane, telefon, not telefon or bool(stan.podroze_ust().get("podroze_telefon")))
            except trasy.BladTrasy as e:
                return self._wyslij({"blad": str(e)}, kod=HTTPStatus.BAD_REQUEST)
            if isinstance(w, tuple):
                return self._wyslij(w[0], w[1], dodatkowe={"Content-Disposition": f'attachment; filename="{w[2]}"'})
            return self._wyslij(w if w is not None else {"blad": "Nie ma takiej strony."}, kod=HTTPStatus.OK if w is not None else HTTPStatus.NOT_FOUND)

        def _podroze_dostep(self, q) -> bool:
            """Token w adresie / nagłówku albo ciasteczko ustawione przy otwarciu strony Podróży (obrazy i skrypty
            aplikacji nie mogą wysyłać własnych nagłówków)."""
            try:
                if self._ok_token(q):
                    return True
                c = http.cookies.SimpleCookie(self.headers.get("Cookie") or "")
                return "kat_podroze" in c and secrets.compare_digest(c["kat_podroze"].value, token_podroze)
            except (TypeError, http.cookies.CookieError):
                return False

        def _podroze_get(self, u, q):
            if u.path == "/podroze":  # względne adresy aplikacji wymagają ukośnika na końcu
                self.send_response(HTTPStatus.FOUND)
                self.send_header("Location", "/podroze/" + (("?" + u.query) if u.query else ""))
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if not self._podroze_dostep(q):
                return self._wyslij("Brak dostępu — otwórz Podróże z okna Katalogatora (zakładka „Podróże”). "
                                    "Po ponownym uruchomieniu programu stary adres przestaje działać.",
                                    "text/plain; charset=utf-8", HTTPStatus.FORBIDDEN)
            rel = unquote(u.path[len("/podroze/"):])
            if rel in ("", "index.html"):
                ciastko = {"Set-Cookie": f"kat_podroze={token_podroze}; Path=/podroze; HttpOnly; SameSite=Strict"}
                return self._wyslij(galeria.z_wersja((podroze.UI_PODROZE / "index.html").read_bytes()), "text/html; charset=utf-8",
                                    dodatkowe=ciastko)
            w = bez_czekania.odpowiedz(self, lambda: podroze.odpowiedz_get(stan.katalog, rel, q, stan.podroze_korzenie(), stan.podroze_szukaj, stan))
            if w[0] == bez_czekania.PUSTY:
                return self._wyslij(*w)
            if w[0] == "plik":
                return podroze.wyslij_plik(self, w[1], w[2], w[3])
            if w[0] == "bajty":
                return self._wyslij(w[1], w[2])
            if w[0] == "json":
                return self._wyslij(w[1], kod=w[2] if len(w) > 2 else HTTPStatus.OK)
            if w[0] == "zabronione":
                return self._wyslij("Zdjęcie spoza biblioteki", "text/plain; charset=utf-8", HTTPStatus.FORBIDDEN)
            return self._wyslij(b"", "text/plain", HTTPStatus.NOT_FOUND)

        def _podroze_post(self, u):
            if u.path == "/podroze/api/reindex":
                # zdjęcia i dane podróży są odświeżane przez Katalogator (Przeglądarka, import) — tu tylko potwierdzenie
                return self._wyslij({"success": True, "message": "Dane podróży wczytane ponownie."})
            return self._wyslij(b"", "text/plain", HTTPStatus.NOT_FOUND)

        def _strumien(self, sciezka: str | None):
            """Wysyła film z obsługą zakresów (Range) — przeglądarka czyta tylko potrzebny fragment."""
            if not sciezka or not os.path.isfile(sciezka):
                return self._wyslij(b"", "text/plain", HTTPStatus.NOT_FOUND)
            rozm = os.path.getsize(sciezka)
            typ = {".mp4": "video/mp4", ".m4v": "video/mp4", ".mov": "video/mp4", ".3gp": "video/3gpp",
                   ".webm": "video/webm", ".mkv": "video/webm"}.get(Path(sciezka).suffix.lower(),
                                                                   "application/octet-stream")
            start, koniec = 0, rozm - 1
            zakres = self.headers.get("Range", "")
            m = __import__("re").match(r"bytes=(\d*)-(\d*)", zakres)
            if m and (m.group(1) or m.group(2)):
                if m.group(1):
                    start = int(m.group(1))
                    koniec = min(int(m.group(2)) if m.group(2) else rozm - 1, rozm - 1)
                else:
                    start = max(0, rozm - int(m.group(2)))
                if start > koniec:
                    self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                    self.send_header("Content-Range", f"bytes */{rozm}")
                    self.end_headers()
                    return None
                self.send_response(HTTPStatus.PARTIAL_CONTENT)
                self.send_header("Content-Range", f"bytes {start}-{koniec}/{rozm}")
            else:
                self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", typ)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(koniec - start + 1))
            self.end_headers()
            try:
                with open(sciezka, "rb") as f:
                    f.seek(start)
                    zostalo = koniec - start + 1
                    while zostalo > 0:
                        k = f.read(min(1 << 20, zostalo))
                        if not k:
                            break
                        self.wfile.write(k)
                        zostalo -= len(k)
            except (ConnectionError, OSError):
                pass  # przeglądarka przerwała pobieranie (np. przewinięcie) — to normalne
            return None

        def _json(self) -> dict:
            dl = int(self.headers.get("Content-Length") or 0)
            try:
                return json.loads(self.rfile.read(dl) or b"{}")
            except ValueError:
                return {}

        def do_GET(self):
            self._bezpiecznie(self._get)

        def do_POST(self):
            self._bezpiecznie(self._post)

        def _bezpiecznie(self, f):
            klucz = threading.get_ident()
            sciezka = urlparse(self.path).path
            W_TOKU[klucz] = (self.command, sciezka, time.time())
            try:
                f()
            except (ConnectionError, BrokenPipeError):
                pass
            except Exception as e:
                LOG.exception("Błąd obsługi %s %s", self.command, urlparse(self.path).path)
                try:
                    self._wyslij({"blad": f"Błąd programu: {type(e).__name__}: {e}. Szczegóły zapisano w dzienniku "
                                          f"— użyj „Zgłoś problem”."}, kod=HTTPStatus.INTERNAL_SERVER_ERROR)
                except Exception:
                    pass
            finally:
                start = W_TOKU.pop(klucz, (0, 0, time.time()))[2]
                if time.time() - start > 8 and not sciezka.startswith(("/plik", "/film", "/api/g/film")):
                    LOG.info("Wolne zapytanie: %s %s — %.1f s", self.command, sciezka, time.time() - start)

        def _get(self):
            u = urlparse(self.path)
            q = parse_qs(u.query)
            if u.path in ("/", "/index.html"):
                if not self._ok_token(q):
                    return self._wyslij("Brak dostępu", "text/plain; charset=utf-8", HTTPStatus.FORBIDDEN)
                try:
                    html = (UI / "index.html").read_bytes()
                except OSError:   # pliki programu zniknęły spod działającego procesu (trwa / nie udała się aktualizacja)
                    LOG.error("Brak plików interfejsu w %s — instalacja niepełna albo trwa aktualizacja", UI)
                    return self._wyslij(
                        "<!doctype html><meta charset=utf-8><title>Katalogator — instalacja niepełna</title>"
                        "<body style='font:16px system-ui;max-width:640px;margin:60px auto;padding:0 20px'>"
                        "<h2>Instalacja Katalogatora jest niepełna</h2>"
                        "<p>Brakuje plików programu — najpewniej trwa albo nie udała się aktualizacja, a ta kopia została uruchomiona "
                        "w trakcie. Twoje dane (projekty, ustawienia) są bezpieczne w osobnym folderze i nie ucierpiały.</p>"
                        "<ol><li>Zamknij Katalogator (Menedżer zadań → Katalogator.exe → Zakończ zadanie).</li>"
                        "<li>Pobierz najnowszy instalator z <a href='https://github.com/mbarczykmb-afk/chmura/releases/latest'>"
                        "github.com/mbarczykmb-afk/chmura/releases</a> i uruchom go jeszcze raz — nadpisze program, dane zostaną.</li></ol>",
                        "text/html; charset=utf-8", HTTPStatus.SERVICE_UNAVAILABLE)
                motyw = aktualizacje._ustawienia(stan.katalog).get("motyw", "dark")
                if motyw in ("dark", "light"):  # od razu właściwy motyw — bez mignięcia przy starcie
                    html = html.replace(b'<html lang="pl">', f'<html lang="pl" data-theme="{motyw}">'.encode(), 1)
                return self._wyslij(galeria.z_wersja(html), "text/html; charset=utf-8")
            if u.path == "/strava-powrot":   # powrót ze strony Stravy: zamiast tokenu okna jednorazowy znak z adresu
                return self._wyslij(slady.odbierz_polaczenie(stan.katalog, {k: v[0] for k, v in q.items()}), "text/html; charset=utf-8")
            if u.path == "/podroze" or u.path.startswith("/podroze/"):
                return self._podroze_get(u, q)
            if not u.path.startswith("/ui/") and not self._ok_token(q):
                return self._wyslij({"blad": "brak dostępu"}, kod=HTTPStatus.FORBIDDEN)
            if not u.path.startswith("/ui/"):
                stan.ostatni_ping = time.time()
            if u.path == "/api/ping":
                return self._wyslij({"ok": True, "wersja": __version__, "zajety": stan.zajety()})
            if u.path == "/api/stan":
                return self._wyslij(stan.stan())
            if u.path == "/raport":
                return self._wyslij(stan.raport_html(), "text/html; charset=utf-8")
            if u.path.startswith("/ui/"):
                p = galeria.plik_ui(u.path)  # także podfoldery (mapa/leaflet.js) — nigdy spoza katalogu ui
                if p and p[1].startswith("text/html"):
                    p = galeria.z_wersja(p[0]), p[1]
                return self._wyslij(*p, dodatkowe={"Cache-Control": galeria.NA_STALE} if q.get("w") == [__version__] else None) if p else \
                    self._wyslij(b"", "text/plain", HTTPStatus.NOT_FOUND)
            if u.path == "/galeria":
                return self._wyslij(galeria.z_wersja((UI / "galeria.html").read_bytes()), "text/html; charset=utf-8")
            if u.path.startswith("/api/g/"):
                w = bez_czekania.odpowiedz(self, lambda: galeria.obsluz_api(stan.galeria(q.get("z", ["biblioteka"])[0]), u.path, q,
                                                                            okno=not self.headers.get("X-Z-Telefonu")))
                if w is None:
                    return self._wyslij(b"", "text/plain", HTTPStatus.NOT_FOUND)
                if w[0] == "film":
                    return galeria.wyslij_strumien(self, w[1])
                if w[0] == "film-mp4":
                    return filmy.wyslij_mp4(self, w[1], w[2], w[3])
                if w[0] == "zip":
                    return galeria.wyslij_zip(self, w[1], w[2])
                if w[1]:
                    # wycinek twarzy o danym numerze się nie zmienia: przewijanie Osób nie pyta o niego za każdym razem
                    pam = {"Cache-Control": "private, max-age=3600"} if u.path == "/api/g/twarz" and w[0] != bez_czekania.PUSTY else None
                    return self._wyslij(w[0], w[1], dodatkowe=pam) if w[0] is not None else \
                        self._wyslij(b"", "text/plain", HTTPStatus.NOT_FOUND)
                return self._wyslij(w[0])
            if u.path == "/api/odzysk":
                return self._wyslij(stan.odzysk_info())
            if u.path == "/api/odzysk/postep":
                return self._wyslij({"zadanie": odzyskiwanie.postep(stan.odzysk_zadanie())})
            if u.path == "/api/odzysk/wyniki":
                f = [x for x in q.get("f", [""])[0].split(",") if x]
                typ = stan.odzysk_typ({"typ": q.get("typ", ["wszystko"])[0], "formaty": f})
                return self._wyslij(odzyskiwanie.wyniki(stan.odzysk_zadanie(), typ,
                                                        q.get("q", [""])[0], _int(q, "min", 0), _int(q, "od", 0),
                                                        min(_int(q, "ile", 200), 500)))
            if u.path == "/api/odzysk/min":  # miniatura odzyskanego zdjęcia (tylko z folderu wyników)
                sc = q.get("p", [""])[0]
                if not odzyskiwanie.w_wynikach(stan.odzysk_zadanie(), sc):
                    return self._wyslij(b"", "image/jpeg", HTTPStatus.NOT_FOUND)
                try:
                    im, _ = analiza.miniatura(sc, min_bok=150)
                    im.thumbnail((260, 260))
                    buf = __import__("io").BytesIO()
                    im.convert("RGB").save(buf, "JPEG", quality=80)
                    return self._wyslij(buf.getvalue(), "image/jpeg")
                except Exception:
                    return self._wyslij(b"", "image/jpeg", HTTPStatus.NOT_FOUND)
            if u.path == "/api/dzis":   # ☀ ekran „Dziś”; telefon dostaje go bez spraw, których stamtąd nie załatwi
                okno = not self.headers.get("X-Z-Telefonu")
                if q.get("co", [""])[0] == "wspomnienia":
                    return self._wyslij(dzis.wspomnienia(stan, okno))
                w = dzis.sprawy_na_raty(stan, okno, bool(q.get("dalej")))
                if not w["licze"] and not w["sprawy"]:
                    w["kopia"] = okno and stan.kopia_stan()["poziom"] == "ok"
                return self._wyslij(w)
            if u.path == "/api/polecenia":
                return self._wyslij(dzis.slownik(stan, not self.headers.get("X-Z-Telefonu")))
            if u.path == "/api/opisy":
                return self._wyslij(stan.opisy_info())
            if u.path == "/api/znikniete":
                return self._wyslij(znikniete.lista(stan, bool(q.get("od_nowa"))))
            if u.path == "/api/uzycie":
                return self._wyslij(dzis.uzycie(stan.katalog))
            if u.path == "/api/kopia":
                return self._wyslij(stan.kopia_info())
            if u.path == "/api/kopia/stan":
                return self._wyslij(stan.kopia_stan())
            if u.path == "/api/kopia/problemy":
                return self._wyslij({"problemy": stan.kopia_problemy()})
            if u.path == "/api/plan/uwagi":
                return self._wyslij({"rodzaje": stan.z_db(planista.rodzaje_uwag)})
            if u.path == "/api/plan/aktualnosc":
                return self._wyslij(stan.z_db(planista.aktualnosc))
            if u.path == "/api/plan/drzewo":
                return self._wyslij({"foldery": stan.z_db(planista.drzewo),
                                     "podsumowanie": stan.z_db(planista.podsumowanie),
                                     "przejrzane": sorted(stan.z_db(projekty.przejrzane))})
            if u.path == "/api/raport-bledow":
                return self._wyslij({"tekst": stan.raport_diagnostyczny(), "plik_logu": str(logi.plik() or "")})
            if u.path == "/api/kontrola":
                return self._wyslij(kontrola.stan_okna(stan.katalog))
            if u.path == "/api/aktualizacja":
                return self._wyslij(aktualizacje.sprawdz(stan.katalog, wymus=q.get("wymus", ["0"])[0] == "1"))
            if u.path == "/api/o-programie":
                return self._wyslij({"wersja": __version__, "katalog": str(stan.katalog),
                                     "plik_logu": str(logi.plik() or ""), **logi.system(),
                                     "sprawdzaj_aktualizacje": aktualizacje.wlaczone(stan.katalog)})
            if u.path == "/api/projekty":
                return self._wyslij({"projekty": stan.projekty.lista(), "biezacy": stan.pid, "usuniete": stan.projekty.usuniete()})
            if u.path == "/api/historia":
                return self._wyslij(stan.historia())
            if u.path == "/api/projekt/dziennik":
                return self._wyslij({"wpisy": stan.z_db(projekty.dziennik, 60)})
            if u.path == "/api/plan/pliki":
                return self._wyslij(stan.z_db(planista.pliki_folderu, q.get("folder", [""])[0],
                                              _int(q, "od", 0), min(_int(q, "ile", 200), 500)))
            if u.path == "/api/plan/przed-po":
                return self._wyslij(stan.z_db(planista.przed_po, q.get("folder", [""])[0]))
            if u.path == "/api/reguly":
                return self._wyslij({"reguly": reguly.wczytaj(stan.katalog), "typy": reguly.TYPY, "rodzaje": reguly.RODZAJE})
            if u.path == "/api/plan/szukaj":
                return self._wyslij(stan.z_db(planista.szukaj, q.get("q", [""])[0], q.get("filtr", [""])[0],
                                              _int(q, "od", 0), min(_int(q, "ile", 200), 500)))
            if u.path == "/api/plan/sprawdz":
                return self._wyslij(stan.z_db(wykonawca.sprawdz, True, q.get("folder", [""])[0] or None))
            if u.path == "/api/nie-z-aparatu":
                pliki = stan.z_db(duplikaty.zwin_kopie, stan.z_db(kategorie.do_sprawdzenia))  # kopie = 1 karta
                stan.przygotuj_miniatury([p["id"] for p in pliki[:400]], srednia=True)
                return self._wyslij({"pliki": pliki})
            if u.path == "/api/dokumenty":
                kand = stan.z_db(duplikaty.zwin_kopie, stan.z_db(analiza.kandydaci_dokumentow))  # kopie = 1 karta
                kat = stan.z_db(kategorie.kategorie_plikow, [k["id"] for k in kand])
                for k in kand:
                    k["kat"] = kat.get(k["id"])
                stan.przygotuj_miniatury([k["id"] for k in kand[:400]], srednia=True)
                return self._wyslij({"kandydaci": kand})
            if u.path == "/api/podobne":
                przejrz = stan.z_db(duplikaty.przejrzane_klucze, "podobne")
                grupy = [g for g in stan.z_db(analiza.grupy_podobnych)
                         if "|".join(sorted(w["sciezka"] for w in g)) not in przejrz]
                od, ile = _int(q, "od", 0), min(_int(q, "ile", 30), 200)
                wycinek = grupy[od:od + ile]
                zdjec = _int(q, "zdjec", 0)  # ok. tylu zdjęć na stronę (grupy w całości)
                if zdjec:
                    n = 0
                    for i, g in enumerate(wycinek):
                        n += len(g)
                        if n >= zdjec:
                            wycinek = wycinek[:i + 1]
                            break
                kat = stan.z_db(kategorie.kategorie_plikow, [w["id"] for g in wycinek for w in g])
                odc = stan.z_db(duplikaty.odciski_wg_id, [w["id"] for g in wycinek for w in g])
                # ta strona i następna — w tle, zanim okno o nie poprosi
                stan.przygotuj_miniatury([w["id"] for g in grupy[od:od + 2 * len(wycinek)] for w in g], srednia=True)
                return self._wyslij({"razem": len(grupy), "przejrzane": len(przejrz),
                                     "ile_kopii": sum(w.get("kopia", False) for g in grupy for w in g),
                                     "ile_reszty": sum(len(g) - 1 for g in grupy), "grupy": [
                    [{**{k: w[k] for k in ("id", "sciezka", "wzgledna", "mtime", "rozmiar", "szer", "wys", "ostrosc")},
                      "kat": kat.get(w["id"]),
                      # identyczna kopia innego zdjęcia z tej grupy (ten sam odcisk zawartości)
                      "kopia": bool(w.get("kopia")) or bool(odc.get(w["id"]) and any(odc.get(x["id"]) == odc[w["id"]]
                                                                                   for x in g[:i]))}
                     for i, w in enumerate(g)] for g in wycinek]})
            if u.path == "/api/smieci":
                return self._wyslij({"pliki": stan.z_db(sprzatanie.lista_smieci)})
            if u.path == "/api/odlozone":
                # licznik i pilot: z bazy (natychmiast); okno kosza: ?pelne=1 — policzone na dysku
                if q.get("pelne") == ["1"]:
                    if not stan.zajety() and (n := stan.z_db(sprzatanie.uzgodnij)):
                        LOG.info("Kosz: %s wpisów o plikach, których nie ma już w Odłożone, zdjętych z licznika", n)
                    w = dict(sprzatanie.odlozone(stan.korzenie_kosza()))
                else:
                    w = stan.z_db(sprzatanie.odlozone_z_bazy)
                cel = stan.kosz_w_celu()
                if cel:  # kosz w miejscu docelowym — z tego samego dysku; ile jeszcze leży w źródłach na tym dysku
                    w["docelowy"] = os.path.join(cel, duplikaty.FOLDER_ODLOZONE)
                    zrodla_kosza = {os.path.dirname(os.path.dirname(f)) for k in w["kategorie"] for f in k["foldery"]
                                    if not dyski.zawiera(cel, f)}
                    w["poza_celem"] = sum(1 for k in w["kategorie"] for f in k["foldery"] if not dyski.zawiera(cel, f)
                                          and duplikaty._kosz_dla(os.path.dirname(os.path.dirname(f)), cel))
                    w["inne_dyski"] = sorted(z for z in zrodla_kosza if not duplikaty._kosz_dla(z, cel))
                return self._wyslij(w)
            if u.path == "/api/nieostre":
                pliki = stan.z_db(analiza.najmniej_ostre, min(_int(q, "ile", 120), 500))
                stan.przygotuj_miniatury([p["id"] for p in pliki])
                return self._wyslij({"pliki": pliki})
            if u.path == "/api/przegladarka":
                return self._wyslij({**stan.przegladarka.opis(), "katalogator_pracuje": stan.zajety(),
                                     "biblioteka": stan.biblioteka_poza_przegladarka(),
                                     "poza_biblioteka": stan.nowe_poza_biblioteka()})
            if u.path == "/api/zdalna":  # 🌍 zapisany link do biblioteki w domu (komputer w pracy)
                return self._wyslij({"zdalna": aktualizacje._ustawienia(stan.katalog).get("zdalna_biblioteka") or ""})
            if u.path == "/api/ustawienia-programu":  # ⚙ Ustawienia — wszystko w jednym oknie
                ust = aktualizacje._ustawienia(stan.katalog)
                st = stan.serwer_tel
                prz = stan.przegladarka.opis()
                tel = ust.get("telefon_auto") if isinstance(ust.get("telefon_auto"), dict) else {}
                return self._wyslij({
                    "motyw": ust.get("motyw", "dark"), "autostart": autostart(), "autostart_mozliwy": autostart_mozliwy(),
                    "sprawdzaj_aktualizacje": aktualizacje.wlaczone(stan.katalog), "wersja": __version__,
                    "telefon": {"wlaczony": st is not None, "adresy": st.adresy() if st else [],
                                "sterowanie": st.pilot.sterowanie if st else bool(tel.get("sterowanie", True)),
                                "wlasny_pin": bool(ust.get("pin_telefonu")), "pin": st.pin if st else ""},
                    "przegladarka": {"auto": prz.get("auto"), "co_godzin": prz.get("co_godzin"),
                                     "foldery": len(prz.get("foldery") or [])},
                    "kopia": stan.kopia_info(), "most": stan.most_info(),
                    "zdalna": ust.get("zdalna_biblioteka") or ""})
            if u.path == "/api/diagnostyka":
                return self._wyslij({"kontrole": serwis.diagnostyka(stan)})
            if u.path == "/api/historia-ustawien":
                return self._wyslij({"historia": serwis.historia_opis(stan.katalog)})
            if u.path == "/api/podroze":
                stan.podroze_samo()
                return self._wyslij(stan.podroze_info())
            if u.path == "/api/trasy" or u.path.startswith("/api/trasy/"):
                return self._trasy(u, q)
            if u.path.startswith("/api/wyspa"):   # 🌴 zakładki Moja Madera / Moja Majorka
                w = q.get("w", ["madera"])[0]
                if w not in madera.OBSZARY:
                    return self._wyslij({"blad": "Nieznana wyspa."}, kod=HTTPStatus.NOT_FOUND)
                galeria._FILTR.okno, galeria._FILTR.rodzaj, galeria._FILTR.aparat, galeria._FILTR.pora, galeria._FILTR.autor = False, "", None, "", ""
                if u.path == "/api/wyspa":
                    return self._wyslij(wyspa.dane(stan, w))
                if u.path == "/api/wyspa/zdjecia-szlaku":
                    return self._wyslij(wyspa.przy_szlaku(stan, w, q.get("id", [""])[0]))
                if u.path == "/api/wyspa/strona":
                    s = madera.odpowiedz(stan.katalog, None, "/api/g/madera/strona", {"nr": q.get("nr", [""]), "wyspa": [w]})
                    return self._wyslij(*s) if s else self._wyslij(b"", "text/plain", HTTPStatus.NOT_FOUND)
            if u.path == "/api/twarze/silnik":  # 👤 silnik rozpoznawania twarzy (⚙ Ustawienia → Przeglądarka)
                return self._wyslij(stan.twarze_silnik_info())
            if u.path == "/api/dyski":
                return self._wyslij({"dyski": dyski.lista_dyskow()})
            if u.path == "/api/foldery":
                return self._wyslij(dyski.podfoldery(q.get("sciezka", [""])[0]))
            if u.path == "/api/duplikaty":
                try:
                    od, ile = int(q.get("od", ["0"])[0]), min(int(q.get("ile", ["100"])[0]), 200)
                except ValueError:
                    od, ile = 0, 100
                w = stan.grupy(q.get("rodzaj", [""])[0], od, ile)
                stan.przygotuj_miniatury([g["pliki"][0]["id"] for g in w["grupy"] if g["rodzaj"] == "zdjecie"])
                return self._wyslij(w)
            if u.path == "/plik":
                return self._strumien(stan.sciezka_filmu(_int(q, "id", 0)))
            if u.path == "/film-mp4":  # stary / nieznany przeglądarce format — przerabiany w locie
                if q.get("czas"):
                    sc = stan.sciezka_filmu(_int(q, "id", 0))
                    return self._wyslij({"czas": filmy.informacje(sc).get("czas", 0) if sc else 0})
                return filmy.wyslij_mp4(self, stan.sciezka_filmu(_int(q, "id", 0)), max(0, _int(q, "od", 0)),
                                        q.get("f", [""])[0] == "webm")
            if u.path == "/miniatura-filmu":
                jpeg, typ = bez_czekania.odpowiedz(self, lambda: (stan.miniatura_filmu(_int(q, "id", 0)), "image/jpeg"))
                return self._wyslij(jpeg, typ) if jpeg else self._wyslij(b"", "text/plain", HTTPStatus.NOT_FOUND)
            if u.path == "/miniatura":
                try:
                    id_ = int(q.get("id", ["0"])[0])
                    dane, typ = bez_czekania.odpowiedz(self, lambda: (stan.podglad(id_) if q.get("duza") else stan.miniatura(id_, bool(q.get("srednia"))), "image/jpeg"))
                except ValueError:
                    dane = None
                if dane is None:
                    return self._wyslij(b"", "image/jpeg", HTTPStatus.NOT_FOUND)
                return self._wyslij(dane, typ)
            self._wyslij({"blad": "nie ma"}, kod=HTTPStatus.NOT_FOUND)

        def _doczytaj(self) -> None:
            """Odpowiedź bez przeczytania treści zapytania: Windows zrywa wtedy czasem połączenie, zanim odpowiedź dojdzie."""
            try:
                self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 1 << 20))
            except (ValueError, OSError):
                pass

        def _post(self):
            u = urlparse(self.path)
            if u.path.startswith("/podroze/api/"):
                self._doczytaj()
                if not self._podroze_dostep(parse_qs(u.query)):
                    return self._wyslij({"blad": "brak dostępu"}, kod=HTTPStatus.FORBIDDEN)
                return self._podroze_post(u)
            if not self._ok_token(parse_qs(u.query)):
                self._doczytaj()
                return self._wyslij({"blad": "brak dostępu"}, kod=HTTPStatus.FORBIDDEN)
            stan.ostatni_ping = time.time()
            if u.path == "/api/g/wyslij":  # 📤 z telefonu do biblioteki — treść to sam plik (strumieniowo)
                q = parse_qs(u.query)
                try:
                    mt = float(q.get("mtime", ["0"])[0]) / 1000 or None
                except ValueError:
                    mt = None
                def ile(k):
                    v = q.get(k, ["0"])[0]
                    return int(v) if v.isdigit() else 0
                w = wysylanie.przyjmij(stan.baza, stan.ustawienia["cel"], q.get("nazwa", [""])[0], mt, self.rfile,
                                       int(self.headers.get("Content-Length") or 0), q.get("klucz", [""])[0][:200],
                                       ile("od"), ile("rozmiar"))
                if w.get("sciezka"):
                    sc = w.pop("sciezka")
                    if ile("album"):   # album Przeglądarki — ten, który widać w telefonie
                        w["album"] = stan.przegladarka.galeria.album_dodaj_sciezke(ile("album"), stan.baza, sc)
                if w.get("id"):
                    with stan.blokada:
                        stan.wersja_danych += 1
                    stan.przegladarka.zglos_zmiany()
                return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if "blad" in w else HTTPStatus.OK)
            if u.path == "/api/os-czasu":   # ✈ Timeline.json udostępniony z telefonu
                w = wyprawy.przyjmij_os_czasu(stan.katalog, stan.zdjecia_z_gps(), self.rfile, int(self.headers.get("Content-Length") or 0))
                return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if "blad" in w else HTTPStatus.OK)
            if u.path == "/api/g/film-muzyka":   # 🎵 plik z muzyką do filmu ze zdjęć — treść to sam plik
                w = dodatki.muzyka_przyjmij(self.rfile, int(self.headers.get("Content-Length") or 0), parse_qs(u.query).get("nazwa", [""])[0])
                return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if "blad" in w else HTTPStatus.OK)
            dane = self._json()
            if u.path == "/api/g/film-ze-zdjec":
                z = parse_qs(u.query).get("z", ["biblioteka"])[0]
                w = dodatki.film_ze_zdjec(stan.galeria(z), [int(x) for x in (dane.get("ids") or []) if str(x).isdigit()], str(dane.get("tytul") or ""),
                                          float(dane.get("sekundy") or 4), str(dane.get("muzyka") or ""), stan.ustawienia["cel"])
                return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if "blad" in w else HTTPStatus.OK)
            if u.path == "/api/g/wyslij/stan":   # ⏯ wznawianie: ile już mam
                return self._wyslij({"mam": wysylanie.ile_mam(stan.ustawienia["cel"], str(dane.get("klucz") or "")[:200])})
            if u.path == "/api/g/jest-kopia":   # 🧹 zwalnianie miejsca w telefonie: czy ten plik naprawdę leży na dysku
                r = str(dane.get("rozmiar") or "")
                sc = wysylanie.jest_kopia((stan.przegladarka.baza, stan.baza), int(r) if r.isdigit() else 0, str(dane.get("sha1") or ""))
                return self._wyslij({"jest": bool(sc), "gdzie": os.path.basename(os.path.dirname(sc)) if sc else ""})
            if u.path.startswith("/api/g/"):  # ulubione, albumy, miniatury filmów — dane galerii, nie projektu
                z = parse_qs(u.query).get("z", ["biblioteka"])[0]
                usuwa = u.path in galeria.ZMIANY_PLIKOW
                if usuwa and z != "przegladarka" and stan.zajety():
                    return self._wyslij({"blad": "Poczekaj, aż skończy się bieżące zadanie."}, kod=HTTPStatus.CONFLICT)
                if self.headers.get("X-Z-Telefonu") and u.path.startswith("/api/g/tresc/"):
                    return self._wyslij({"blad": "Wyszukiwanie po treści przygotowuje się na komputerze."}, kod=HTTPStatus.FORBIDDEN)
                if self.headers.get("X-Z-Telefonu") and u.path.startswith("/api/g/gps/"):
                    return self._wyslij({"blad": "Propozycje lokalizacji są dostępne tylko na komputerze."}, kod=HTTPStatus.FORBIDDEN)
                if self.headers.get("X-Z-Telefonu") and u.path in ("/api/g/ukrywanie", "/api/g/album/ukryj"):
                    return self._wyslij({"blad": "Ukrywanie albumów zmienia się tylko na komputerze."},
                                        kod=HTTPStatus.FORBIDDEN)
                if self.headers.get("X-Z-Telefonu") and u.path == "/api/g/do-schowka":
                    return self._wyslij({"blad": "Schowek komputera nie jest dostępny z telefonu."}, kod=HTTPStatus.FORBIDDEN)
                if self.headers.get("X-Z-Telefonu") and u.path == "/api/g/raw/na-stale":
                    return self._wyslij({"blad": "Usuwanie na stałe jest dostępne tylko na komputerze."}, kod=HTTPStatus.FORBIDDEN)
                w = galeria.obsluz_post(stan.galeria(z), u.path, dane)
                if w is None:
                    return self._wyslij({"blad": "nie ma"}, kod=HTTPStatus.NOT_FOUND)
                if u.path == "/api/g/lokalizacja" and w.get("sciezki"):
                    stan.rozeslij_lokalizacje(z, w)
                if u.path == "/api/g/data" and w.get("sciezki"):
                    stan.rozeslij_daty(z, w)
                if u.path in ("/api/g/usun", "/api/g/raw/usun") and w.get("usuniete_sciezki"):
                    stan.rozeslij_usuniecie(z, w)
                if u.path == "/api/g/album/udostepnij" and w.get("token"):  # link działa przez serwer telefonu
                    s = stan.serwer_tel
                    w["adresy"] = [a.rstrip("/") + "/a/" + w["token"] for a in s.adresy()] if s else []
                if usuwa and z != "przegladarka":
                    with stan.blokada:
                        stan.wersja_danych += 1
                    stan.przegladarka.zglos_zmiany()
                return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if "blad" in w else HTTPStatus.OK)
            if u.path == "/api/przegladarka/auto":
                return self._wyslij(stan.przegladarka.ustaw_auto(bool(dane.get("auto")), dane.get("co_godzin")))
            stan.zmiana()
            if u.path == "/api/ustawienia":
                stan.zapisz_ustawienia(dane)
                zmiana = None
                if stan.ma_wyniki() and not stan.zajety():  # Kopiuj ↔ Przenieś: od razu w istniejącej propozycji
                    zmiana = stan.z_db(planista.zmien_tryb, stan.ustawienia["zrodla"])
                    if zmiana["zmienione"]:
                        with stan.blokada:
                            stan.wersja_danych += 1
                w = stan.stan()
                if zmiana:
                    w["zmiana_trybu"] = zmiana
                return self._wyslij(w)
            if u.path == "/api/nowy-folder":
                w = dyski.nowy_folder(str(dane.get("w", "")), str(dane.get("nazwa", "")))
                return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if "blad" in w else HTTPStatus.OK)
            if u.path == "/api/odzysk/szybkie":
                return self._wyslij(stan.odzysk_szybkie(stan.odzysk_typ(dane), str(dane.get("fraza") or ""),
                                                        bool(dane.get("kopia"))))
            if u.path == "/api/odzysk/przywroc":
                w = stan.odzysk_przywroc(dane.get("element") if isinstance(dane.get("element"), dict) else {},
                                         str(dane.get("do") or ""))
                return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if "blad" in w else HTTPStatus.OK)
            if u.path == "/api/odzysk/start":
                w = stan.odzysk_start(dane)
                return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if "blad" in w else HTTPStatus.OK)
            if u.path in ("/api/odzysk/diagnoza", "/api/odzysk/napraw"):  # 🛠 naprawa odzyskanych filmów
                sc = str(dane.get("sciezka") or "")
                if not odzyskiwanie.w_wynikach(stan.odzysk_zadanie(), sc):
                    return self._wyslij({"blad": "Naprawiam tylko pliki z folderu odzyskanych."}, kod=HTTPStatus.BAD_REQUEST)
                if u.path.endswith("diagnoza"):
                    return self._wyslij(naprawa.diagnoza(sc))
                wz = str(dane.get("wzorzec") or "") or None
                if dane.get("auto") and not wz:  # wzorzec dobierany sam spośród filmów z dysków
                    w = naprawa.napraw_auto(sc, Path(stan.katalog), stan.filmy_na_wzorce(), stan.wzorce_pamiec,
                                            pomin=(stan.odzysk_zadanie() or {}).get("cel", ""))
                else:
                    w = naprawa.napraw(sc, Path(stan.katalog), wz)
                LOG.info("Naprawa filmu %s: %s", os.path.basename(sc),  # wynik w dzienniku (raport do zgłoszenia)
                         "naprawiony" + (f" (wzorzec {os.path.basename(w['wzorzec'])})" if w.get("wzorzec") else "")
                         if w.get("ok") else "nie udało się — " + str(w.get("blad") or "")[:160])
                return self._wyslij(w)
            if u.path == "/api/odzysk/filmy":  # wybór wzorca: filmy w folderze
                return self._wyslij({"filmy": naprawa.filmy_w(str(dane.get("folder") or ""))})
            if u.path == "/api/odzysk/zapomnij":  # zadanie, które nie ruszyło — można zacząć od nowa
                aktualizacje.zapisz_ustawienia(stan.katalog, odzysk=None)
                return self._wyslij({"ok": True})
            if u.path == "/api/odzysk/instaluj":
                w = odzyskiwanie.instaluj()
                return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if "blad" in w else HTTPStatus.OK)
            if u.path == "/api/odzysk/ssd":
                return self._wyslij({"ssd": odzyskiwanie.ssd(str(dane.get("dysk") or ""))})
            if u.path == "/api/odzysk/pokaz":  # Eksplorator z zaznaczonym plikiem (wyniki, kosze, kopia)
                sc = str(dane.get("sciezka") or "")
                if not os.path.exists(sc):
                    return self._wyslij({"blad": "Nie ma takiego pliku."}, kod=HTTPStatus.BAD_REQUEST)
                if os.name == "nt":
                    subprocess.Popen(["explorer", "/select,", sc] if os.path.isfile(sc) else ["explorer", sc])
                return self._wyslij({"ok": True})
            if u.path == "/api/opisy":
                return self._wyslij(stan.opisy_akcja(dane))
            if u.path == "/api/znikniete/przejrzane":
                return self._wyslij(znikniete.przejrzane(stan))
            if u.path == "/api/znikniete/zapisz":
                return self._wyslij({"plik": str(stan.zapisz_znikniete())})
            if u.path == "/api/uzycie":
                return self._wyslij(dzis.uzycie_zapisz(stan.katalog, dane))
            if u.path == "/api/kopia/ustaw":
                w = stan.kopia_ustaw(dane["folder"] if "folder" in dane else None,
                                     dane["auto"] if "auto" in dane else None,
                                     dane["sprawdzaj_auto"] if "sprawdzaj_auto" in dane else None,
                                     dane["proba_auto"] if "proba_auto" in dane else None)
                return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if "blad" in w else HTTPStatus.OK)
            if u.path in ("/api/kopia/start", "/api/kopia/sprawdz", "/api/kopia/proba"):
                blad = {"start": stan.kopia_start, "sprawdz": stan.sprawdzanie_start, "proba": stan.proba_start}[u.path.rsplit("/", 1)[1]]()
                return self._wyslij({"blad": blad} if blad else stan.stan(),
                                    kod=HTTPStatus.BAD_REQUEST if blad else HTTPStatus.OK)
            if u.path == "/api/kopia/problem":
                w = stan.kopia_problem(str(dane.get("sciezka") or ""), str(dane.get("akcja") or ""))
                return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if "blad" in w else HTTPStatus.OK)
            if u.path == "/api/kopia-ustawien":   # 💾 plik z ustawieniami: bez PIN-ów i kluczy
                import base64
                if "przywroc" in dane:
                    try:
                        w = serwis.przywroc(stan.katalog, base64.b64decode(str(dane["przywroc"]).split(",")[-1]))
                    except ValueError:
                        w = {"blad": "To nie jest kopia ustawień Katalogatora."}
                    return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if "blad" in w else HTTPStatus.OK)
                return self._wyslij({"zip": base64.b64encode(serwis.kopia(stan.katalog, dane.get("okno"))).decode()})
            if u.path == "/api/autorzy":   # 👤 kto robił zdjęcia: osoby i ich foldery
                w = autorzy.zapisz(stan.katalog, dane)
                if "blad" not in w:
                    autorzy.w_tle(stan)
                return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if "blad" in w else HTTPStatus.OK)
            if u.path == "/api/reguly":
                w = reguly.zapisz(stan.katalog, dane.get("reguly"))
                return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if "blad" in w else HTTPStatus.OK)
            if u.path == "/api/historia-ustawien":
                w = serwis.cofnij(stan.katalog, str(dane.get("cofnij") or ""))
                return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if "blad" in w else HTTPStatus.OK)
            if u.path == "/api/autostart":
                blad = ustaw_autostart(bool(dane.get("wlacz")))
                return self._wyslij({"blad": blad} if blad else {"autostart": autostart()},
                                    kod=HTTPStatus.BAD_REQUEST if blad else HTTPStatus.OK)
            if u.path == "/api/most":  # 🌍 most do domu (w domu)
                w = stan.most(bool(dane.get("wlacz")), bool(dane.get("nowy_klucz")))
                return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if "blad" in w and not w.get("link") else HTTPStatus.OK)
            if u.path == "/api/zdalna":  # 🌍 zdalna biblioteka (w pracy): link z kluczem do domu
                link = str(dane.get("link") or "").strip()
                if link and not re.match(r"^https://[a-z0-9.-]+\.ts\.net/?(#k=[A-Za-z0-9-]+)?$", link):
                    return self._wyslij({"blad": "To nie wygląda na link mostu — skopiuj go z Katalogatora w domu "
                                                 "(⚙ Ustawienia → 🌍 Most do domu)."}, kod=HTTPStatus.BAD_REQUEST)
                aktualizacje.zapisz_ustawienia(stan.katalog, zdalna_biblioteka=link)
                return self._wyslij({"zdalna": link})
            if u.path == "/api/telefon":
                return self._wyslij(stan.telefon(bool(dane.get("wlacz")), str(dane.get("zakres") or "biblioteka"),
                                                bool(dane.get("sterowanie", True)),
                                                str(dane["pin"]) if "pin" in dane else None))
            if u.path == "/api/skanuj":
                blad = stan.rozpocznij_skan(bool(dane.get("szybko")))
                return self._wyslij({"blad": blad} if blad else stan.stan(),
                                    kod=HTTPStatus.BAD_REQUEST if blad else HTTPStatus.OK)
            if u.path == "/api/duplikaty/szukaj":
                blad = stan.szukaj_duplikatow()
                return self._wyslij({"blad": blad} if blad else stan.stan(),
                                    kod=HTTPStatus.BAD_REQUEST if blad else HTTPStatus.OK)
            if u.path == "/api/duplikaty/przenies":
                w = stan.przenies_duplikaty(dane.get("decyzje") or [])
                return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if "blad" in w else HTTPStatus.OK)
            if u.path == "/api/duplikaty/cofnij":
                w = stan.cofnij()
                return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if "blad" in w else HTTPStatus.OK)
            proste = {
                "/api/analiza/start": lambda: stan.analizuj(),
                "/api/plan/generuj": lambda: stan.generuj_plan(),
                "/api/wykonaj": lambda: stan.wykonaj(bool(dane.get("usun_puste", True)),
                                                     bool(dane.get("usun_oryginaly", True)),
                                                     str(dane.get("folder") or "") or None),
                "/api/wykonanie/cofnij": lambda: stan.cofnij_wykonanie(),
            }
            if u.path in proste:
                blad = proste[u.path]()
                return self._wyslij({"blad": blad} if blad else stan.stan(),
                                    kod=HTTPStatus.BAD_REQUEST if blad else HTTPStatus.OK)
            if u.path == "/api/tryb":
                blad = stan.przelacz_tryb(str(dane.get("tryb", "")))
                stan._ustaw_kosz()
                return self._wyslij({"blad": blad} if blad else stan.stan(),
                                    kod=HTTPStatus.BAD_REQUEST if blad else HTTPStatus.OK)
            if u.path == "/api/odlozone/do-celu":  # Odłożone ze źródeł → jeden kosz w miejscu docelowym
                blad = stan.przenies_kosz()
                return self._wyslij({"blad": blad} if blad else stan.stan(),
                                    kod=HTTPStatus.BAD_REQUEST if blad else HTTPStatus.OK)
            if u.path == "/api/odlozone/usun" and dane.get("partia"):  # tylko ta jedna operacja odłożenia
                blad = stan.usun_partie(int(dane["partia"]))
                return self._wyslij({"blad": blad} if blad else stan.stan(),
                                    kod=HTTPStatus.BAD_REQUEST if blad else HTTPStatus.OK)
            if u.path == "/api/odlozone/usun":
                kat = dane.get("kategorie")
                blad = stan.usun_odlozone([str(k) for k in kat] if isinstance(kat, list) else None,
                                          bool(dane.get("puste", True)))
                return self._wyslij({"blad": blad} if blad else stan.stan(),
                                    kod=HTTPStatus.BAD_REQUEST if blad else HTTPStatus.OK)
            if u.path == "/api/projekty/nowy":
                pid = stan.projekty.nowy(str(dane.get("nazwa", "")),
                                         {"typ": "sprzatanie" if dane.get("typ") == "sprzatanie" else "porzadkowanie"})
                blad = stan.otworz_projekt(pid)
                return self._wyslij({"blad": blad} if blad else stan.stan(),
                                    kod=HTTPStatus.BAD_REQUEST if blad else HTTPStatus.OK)
            if u.path == "/api/projekty/otworz":
                blad = stan.otworz_projekt(str(dane.get("id", "")))
                return self._wyslij({"blad": blad} if blad else stan.stan(),
                                    kod=HTTPStatus.BAD_REQUEST if blad else HTTPStatus.OK)
            if u.path in ("/api/przychodzace/sprawdz", "/api/przychodzace/wykonaj", "/api/przychodzace/cofnij"):
                blad = stan.przychodzace_zadanie(u.path.rsplit("/", 1)[1])
                return self._wyslij({"blad": blad} if blad else stan.stan(),
                                    kod=HTTPStatus.BAD_REQUEST if blad else HTTPStatus.OK)
            if u.path == "/api/przychodzace/harmonogram":
                try:
                    w = przychodzace.ustaw_harmonogram(stan.projekty, stan.pid, str(dane.get("godzina", "")))
                    stan.projekt = stan.projekty.wczytaj(stan.pid)
                    return self._wyslij(w)
                except ValueError as e:
                    return self._wyslij({"blad": str(e)}, kod=HTTPStatus.BAD_REQUEST)
            if u.path == "/api/log":
                LOG.warning("Okno programu: %s", str(dane.get("tekst", ""))[:2000])
                return self._wyslij({"ok": True})
            if u.path == "/api/raport-bledow/zapisz":
                return self._wyslij({"plik": str(stan.zapisz_raport(str(dane.get("opis", ""))[:5000]))})
            if u.path == "/api/raport-bledow/github":
                url_z = stan.url_zgloszenia(str(dane.get("opis", ""))[:1500])
                webbrowser.open(url_z)
                return self._wyslij({"url": url_z})
            if u.path == "/api/otworz-strone":
                adres = str(dane.get("url", ""))
                if adres.startswith("https://github.com/"):
                    webbrowser.open(adres)
                return self._wyslij({"ok": True})
            if u.path.startswith("/api/trasy/"):
                return self._trasy(u, {}, dane)
            if u.path == "/api/wyspa":
                w = str(dane.get("wyspa") or "")
                if w not in madera.OBSZARY:
                    return self._wyslij({"blad": "Nieznana wyspa."}, kod=HTTPStatus.NOT_FOUND)
                try:   # 🧳 wycieczki: plan na kilka dni
                    if "szukaj" in dane:
                        return self._wyslij({"miejsca": wyspa.wycieczki.szukaj(w, dane["szukaj"])})
                    if "wycieczka" in dane:
                        x = dane["wycieczka"]
                        return self._wyslij(wyspa.zapisz_wycieczke(stan, w, str(x["id"]), x.get("v"), dane.get("uloz")))
                except ValueError as e:
                    return self._wyslij({"blad": str(e)}, kod=HTTPStatus.BAD_REQUEST)
                if dane.get("status"):
                    s = wyspa.pobierz_status(stan.katalog)
                    if "blad" in s:
                        return self._wyslij(s, kod=HTTPStatus.BAD_GATEWAY)
                if dane.get("id"):
                    wyspa.oznacz(stan, w, str(dane["id"]), dane.get("v"))
                galeria._FILTR.okno, galeria._FILTR.rodzaj, galeria._FILTR.aparat, galeria._FILTR.pora, galeria._FILTR.autor = False, "", None, "", ""
                return self._wyslij(wyspa.dane(stan, w))
            if u.path == "/api/podroze":
                w = stan.podroze_akcja(dane)
                return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if "blad" in w else HTTPStatus.OK)
            if u.path == "/api/twarze/silnik":
                w = stan.twarze_silnik(str(dane.get("silnik", "")))
                return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if "blad" in w else HTTPStatus.OK)
            if u.path == "/api/program/ustawienia":
                zmiany = {k: bool(dane[k]) for k in ("sprawdzaj_aktualizacje", "powitanie_widziane") if k in dane}
                if dane.get("motyw") in ("dark", "light", "auto"):
                    zmiany["motyw"] = dane["motyw"]
                return self._wyslij(aktualizacje.zapisz_ustawienia(stan.katalog, **zmiany))
            if u.path == "/api/kontrola":
                return self._wyslij(kontrola.sprawdz(stan))
            if u.path == "/api/aktualizacja/poprzednia":
                blad = stan.wroc_do_poprzedniej(zamknij)
                return self._wyslij({"blad": blad} if blad else {"ok": True}, kod=HTTPStatus.BAD_REQUEST if blad else HTTPStatus.OK)
            if u.path == "/api/aktualizacja/instaluj":
                blad = stan.zainstaluj_aktualizacje(str(dane.get("url", "")), zamknij)
                return self._wyslij({"blad": blad} if blad else {"ok": True},
                                    kod=HTTPStatus.BAD_REQUEST if blad else HTTPStatus.OK)
            if u.path == "/api/projekty/zmien":
                w = stan.zmien_projekt(dane)
                return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if "blad" in w else HTTPStatus.OK)
            if u.path == "/api/historia/cofnij":
                try:
                    partia = int(dane.get("partia") or 0)
                except (TypeError, ValueError):
                    partia = 0
                w = stan.cofnij_z_historii(str(dane.get("rodzaj", "")), partia) if partia else {"blad": "Brak operacji."}
                return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if w.get("blad") else HTTPStatus.OK)
            if u.path == "/api/projekty/przywroc":
                try:
                    pid = stan.projekty.przywroc(str(dane.get("klucz", "")))
                except (ValueError, OSError) as e:
                    return self._wyslij({"blad": str(e)}, kod=HTTPStatus.BAD_REQUEST)
                blad = stan.otworz_projekt(pid)
                return self._wyslij({"blad": blad} if blad else stan.stan(),
                                    kod=HTTPStatus.BAD_REQUEST if blad else HTTPStatus.OK)
            if u.path == "/api/projekty/usun":
                blad = stan.usun_projekt(str(dane.get("id", "")))
                return self._wyslij({"blad": blad} if blad else stan.stan(),
                                    kod=HTTPStatus.BAD_REQUEST if blad else HTTPStatus.OK)
            edycja = {
                "/api/plan/przejrzany": lambda db: projekty.oznacz_przejrzany(
                    db, str(dane.get("folder", "")), bool(dane.get("wartosc", True))),
                "/api/plan/zmien-nazwe": lambda db: planista.zmien_nazwe_folderu(db, str(dane.get("stara", "")),
                                                                                   str(dane.get("nowa", ""))),
                "/api/plan/przenies": lambda db: planista.przenies_pliki(db, [int(i) for i in dane.get("ids") or []],
                                                                         str(dane.get("folder", ""))),
                "/api/plan/wyklucz": lambda db: planista.wyklucz(
                    db, [int(i) for i in dane.get("ids") or []] if "ids" in dane else None,
                    dane.get("folder"), bool(dane.get("wartosc", True))),
                "/api/plan/ustaw-miejsce": lambda db: planista.ustaw_miejsce(
                    db, [int(i) for i in dane.get("ids") or []], str(dane.get("miejsce", ""))),
                "/api/plan/ustaw-date": lambda db: planista.ustaw_date(
                    db, [int(i) for i in dane.get("ids") or []], str(dane.get("data", ""))),
                "/api/plan/cofnij": planista.cofnij,
                "/api/plan/ponow": planista.ponow,
                "/api/dokumenty/zapisz": lambda db: {
                    **analiza.zapisz_decyzje(db, [int(i) for i in dane.get("tak") or []],
                                             [int(i) for i in dane.get("nie") or []]),
                    "plan": planista.zastosuj_kategorie(db)},
                "/api/kategoria": lambda db: {  # jedno kliknięcie w Duplikatach / Dokumentach / Podobnych
                    **kategorie.zapisz(db, {int(i): str(dane.get("kat") or "") for i in dane.get("ids") or []}),
                    "plan": planista.zastosuj_kategorie(db)},
                "/api/nie-z-aparatu/zapisz": lambda db: {
                    **kategorie.zapisz(db, {int(k): str(v) for k, v in (dane.get("wybor") or {}).items()}),
                    "plan": planista.zastosuj_kategorie(db)},
                # ⚡ Podobne hurtem: „kopie” — tylko kopie tych samych zdjęć; „najlepsze” — w każdej grupie zostaje ★
                "/api/plan/uwagi/przyjmij": lambda db: planista.przyjmij_uwagi(db, str(dane.get("rodzaj", ""))),
                "/api/plan/uwagi/cofnij": lambda db: planista.cofnij_uwagi(db, str(dane.get("rodzaj", ""))),
                "/api/podobne/auto": lambda db: duplikaty.odloz(db, _podobne_hurtem(db, dane.get("tryb")), "podobne"),
                "/api/odloz": lambda db: duplikaty.odloz(db, [int(i) for i in dane.get("ids") or []],
                                                         dane.get("typ") if dane.get("typ") in ("podobne", "smieci")
                                                         else "nieostre"),
            }
            if u.path in edycja:
                if u.path in ("/api/odloz", "/api/podobne/auto") and stan.zajety():
                    return self._wyslij({"blad": "Poczekaj, aż skończy się bieżące zadanie."}, kod=HTTPStatus.BAD_REQUEST)
                w = stan.z_db(edycja[u.path])
                if u.path.startswith("/api/plan/uwagi/"):
                    with stan.blokada:
                        stan.wersja_danych += 1  # „do sprawdzenia” w podsumowaniu
                if u.path in ("/api/odloz", "/api/podobne/auto"):
                    stan.przegladarka.zglos_zmiany()
                return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if "blad" in w else HTTPStatus.OK)
            if u.path == "/api/przejrzane":  # „zostaw wszystkie” — grupa znika z Duplikatów / Podobnych
                rodzaj = "podobne" if dane.get("rodzaj") == "podobne" else "dup"
                w = stan.z_db(duplikaty.oznacz_przejrzane, rodzaj, [str(k) for k in dane.get("klucze") or []],
                              bool(dane.get("wartosc", True)))
                with stan.blokada:
                    stan.wersja_danych += 1
                return self._wyslij(w)
            if u.path in ("/api/usun", "/api/usun/cofnij"):  # 🗑 w zakładkach projektu
                if stan.zajety():
                    return self._wyslij({"blad": "Poczekaj, aż skończy się bieżące zadanie."}, kod=HTTPStatus.CONFLICT)
                if u.path == "/api/usun":
                    w = stan.z_db(lambda db: usuwanie.usun(db, [int(i) for i in dane.get("ids") or []]))
                else:
                    w = stan.z_db(lambda db: usuwanie.cofnij(db, int(dane.get("partia") or 0)))
                with stan.blokada:
                    stan.wersja_danych += 1
                stan.przegladarka.zglos_zmiany()
                return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if "blad" in w else HTTPStatus.OK)
            if u.path == "/api/przegladarka/foldery":
                stan.przegladarka.ustaw_foldery([str(f) for f in dane.get("foldery") or []])
                return self._wyslij(stan.przegladarka.opis())
            if u.path == "/api/przegladarka/zestaw":
                w = stan.przegladarka.zestaw(str(dane.get("akcja", "")), int(dane.get("id") or 0) or None,
                                             str(dane.get("nazwa", "")))
                return self._wyslij(w, kod=HTTPStatus.BAD_REQUEST if w.get("blad") and "zestawy" not in w
                                    else HTTPStatus.OK)
            if u.path == "/api/przegladarka/skanuj":
                blad = stan.przegladarka.skanuj(szybko=bool(dane.get("szybko")))
                return self._wyslij({"blad": blad} if blad else stan.przegladarka.opis(),
                                    kod=HTTPStatus.BAD_REQUEST if blad else HTTPStatus.OK)
            if u.path == "/api/przegladarka/przerwij":
                stan.przegladarka.przerwij.set()
                return self._wyslij({"ok": True})
            if u.path == "/api/przerwij":
                LOG.info("Zatrzymanie zadania na żądanie okna (%s)", self.headers.get("User-Agent", "")[:80])
                stan.przerwij.set()
                return self._wyslij({"ok": True})
            if u.path == "/api/zamknij":
                self._wyslij({"ok": True})
                stan.przerwij.set()
                threading.Thread(target=zamknij, daemon=True).start()
                return None
            self._wyslij({"blad": "nie ma"}, kod=HTTPStatus.NOT_FOUND)

    return H
