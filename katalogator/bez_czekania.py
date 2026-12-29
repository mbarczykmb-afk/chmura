"""Miniatury bez blokowania okna.

Przeglądarka otwiera do programu najwyżej 6 połączeń naraz. Gdy dysk sieciowy się budzi albo jest zajęty, sześć miniatur potrafiło
zająć wszystkie na pół minuty i nic innego (nawet wygląd następnej zakładki) nie miało jak się wczytać. Dlatego miniatura, która
nie jest gotowa po chwili, powstaje dalej w tle, a okno dostaje PUSTY obrazek 1×1 i pyta o nią ponownie (ui/obrazki.js).
"""
from __future__ import annotations

import base64
import threading
import time

CZEKAJ_S = 1.0
CZEKAJ_KOLEJKA_S = 0.1   # gdy inne miniatury już zalegają: nie trzymamy połączenia
WAZNE_S = 120          # gotowa miniatura, o którą nikt już nie zapytał (zmiana widoku)
NAJWIECEJ = 12         # tyle powstaje naraz; reszta pyta ponownie
MARTWE_S = 45          # dysk, który nie odpowiada, nie może na stałe zająć wszystkich miejsc
PUSTY = base64.b64decode("R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7")

_blok = threading.Lock()
_w_toku: dict = {}


class _Praca:
    def __init__(self, f):
        self.gotowe, self.wynik, self.blad, self.kiedy = threading.Event(), None, None, time.time()
        self.f = f

    def __call__(self):
        try:
            self.wynik = self.f()
        except Exception as e:  # noqa: BLE001 — błąd oddajemy pytającemu
            self.blad = e
        self.f, self.kiedy = None, time.time()
        self.gotowe.set()


def policz(klucz, f, czekaj: float | None = None):
    """Wynik f() albo None, gdy jeszcze niegotowy (wtedy f liczy się dalej; ten sam klucz odbierze wynik)."""
    teraz = time.time()
    with _blok:
        for k in [k for k, p in _w_toku.items() if p.gotowe.is_set() and teraz - p.kiedy > WAZNE_S]:
            del _w_toku[k]
        p, zalega = _w_toku.get(klucz), sum(not x.gotowe.is_set() and teraz - x.kiedy < MARTWE_S for x in _w_toku.values())
        if czekaj is None:
            czekaj = CZEKAJ_KOLEJKA_S if zalega >= 3 else CZEKAJ_S
        if p is None:
            if zalega >= NAJWIECEJ:
                return None
            p = _w_toku[klucz] = _Praca(f)
            threading.Thread(target=p, daemon=True, name="miniatura").start()
    if not p.gotowe.wait(czekaj):
        return None
    with _blok:
        if _w_toku.get(klucz) is p:
            del _w_toku[klucz]
    if p.blad is not None:
        raise p.blad
    return (p.wynik,)


MINI = ("/api/g/miniatura", "/api/g/twarz", "/miniatura", "/miniatura-filmu", "/podroze/api/library-mini", "/podroze/api/photo")


def odpowiedz(h, f):
    """f() dla zapytania h; dla miniatury najwyżej chwilę. PUSTY dostaje tylko strona, która umie zapytać ponownie (ciasteczko
    z obrazki.js) — aplikacja na Androida i starsze strony czekają jak dotąd."""
    from urllib.parse import parse_qsl, urlparse
    u = urlparse(h.path)
    if u.path not in MINI or "kat_ponawia=1" not in (h.headers.get("Cookie") or ""):
        return f()
    klucz = (h.server.server_address[1], u.path, tuple(x for x in parse_qsl(u.query) if x[0] not in ("pon", "t")))
    w = policz(klucz, f)
    return w[0] if w else (PUSTY, "image/gif")
