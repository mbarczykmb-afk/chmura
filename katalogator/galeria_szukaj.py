"""Wyszukiwarka Przeglądarki i „ten dzień lata temu”."""

from __future__ import annotations

import datetime
import re
import time

from . import indeks, miejsca
from .galeria_wspolne import _KOLUMNY, _MIESIACE_SZUKANIA, _NAZWY_MIES, _nazwa
from .logi import LOG


class Szukanie:
    """Część klasy Galeria (patrz galeria.py)."""

    # --- wyszukiwarka: miejsce, rok, miesiąc, nazwa pliku/folderu, aparat ---------------------------------
    def szukaj(self, tekst: str, od: int = 0, ile: int = 200) -> dict:
        slowa = [s for s in re.split(r"[\s,;]+", (tekst or "").strip()) if s]
        rok, mies, reszta = None, None, []
        zakres = None                 # 2025-06-04..2025-06-07 (np. dni wyprawy)
        for s in list(slowa):
            if m := re.fullmatch(r"(\d{4}-\d\d-\d\d)\.\.(\d{4}-\d\d-\d\d)", s):
                zakres = m.groups(); slowa.remove(s)
        # „na plaży”, „z Majorki”: przyimek nie jest szukanym słowem, ale mówi, że dalej stoi odmieniona nazwa
        po_przyimku = {b for a_, b in zip(slowa, slowa[1:]) if a_.lower() in miejsca.PRZYIMKI}
        if len(slowa) > 1:
            slowa = [s for s in slowa if s.lower() not in miejsca.PRZYIMKI] or slowa
        min_ocena, tagi_sz = None, []
        for s in list(slowa):   # ★4 / *4 / 4★ — co najmniej tyle gwiazdek; #wakacje — tag
            m = re.fullmatch(r"[★*]([1-5])|([1-5])[★*]", s)
            if m:
                min_ocena = int(m.group(1) or m.group(2)); slowa.remove(s)
            elif s.startswith("#") and len(s) > 1:
                tagi_sz.append(s[1:]); slowa.remove(s)
        for s in slowa:
            sl = s.lower()
            m = re.fullmatch(r"(19\d\d|20\d\d)(?:[-./](\d{1,2}))?", sl) or re.fullmatch(r"(\d{1,2})[-./](19\d\d|20\d\d)", sl)
            if m and rok is None:
                a, b = m.groups()
                rok, mm = (a, b) if len(a) == 4 else (b, a)
                if mm and 1 <= int(mm) <= 12:
                    mies = int(mm)
                continue
            mm = next((n for p, n in _MIESIACE_SZUKANIA if len(sl) >= 3 and (sl.startswith(p) or p.startswith(sl))), None)
            if mm and mies is None and not sl.isdigit():
                mies = mm
                continue
            reszta.append(s)
        osoby_ids, osoby_nazwy = [], []
        if reszta:  # 👤 imię osoby (z widoku „Osoby”)
            from . import twarze
            db = self._db()
            try:
                for s in list(reszta):
                    o = twarze.osoba_w_tekscie(db, s)
                    if o:
                        osoby_ids.append(o); reszta.remove(s)
                        osoby_nazwy.append(db.execute("SELECT nazwa FROM g_osoby WHERE id=?", (o,)).fetchone()[0])
            finally:
                db.close()
        miejsce, tekstowe = None, reszta
        if reszta:
            miejsce = miejsca.szukaj_miejsca(" ".join(reszta))
            if miejsce:
                tekstowe = []
            else:
                for i, s in enumerate(reszta):
                    miejsce = miejsca.szukaj_miejsca(s)
                    if miejsce:
                        tekstowe = reszta[:i] + reszta[i + 1:]
                        break
                else:
                    for i, s in enumerate(reszta):
                        if s in po_przyimku and (miejsce := miejsca.odmienione(s)):
                            tekstowe = reszta[:i] + reszta[i + 1:]
                            break
        if not (rok or mies or miejsce or tekstowe or osoby_ids or min_ocena or tagi_sz or zakres):
            return {"razem": 0, "pliki": [], "opis": ""}
        w, arg = self._warunek()
        war, a = [], []
        if zakres:
            war.append("substr(data, 1, 10) BETWEEN ? AND ?"); a += zakres
            osoby_nazwy.append("#" + "–".join(f"{int(d[8:])}.{d[5:7]}.{d[:4]}" for d in zakres))
        if rok:
            war.append("substr(data, 1, 4) = ?"); a.append(rok)
        if mies:
            war.append("CAST(substr(data, 6, 2) AS INTEGER) = ?"); a.append(mies)
        ocr = self._ma_ocr()
        war_t, a_t = [], []   # warunki tekstowe osobno — wyszukiwanie po treści (CLIP) pomija je
        for s in tekstowe:  # 📄 także tekst odczytany z dokumentów (OCR) — „faktura”, „PESEL”, „Orlen”
            z_indeksu = indeks.szukaj_tekstu(s)  # Przeglądarka: tekst przeczytany w projektach (wspólny indeks)
            war_t.append("(lower(wzgledna) LIKE ? OR lower(coalesce(aparat, '')) LIKE ?" +
                         (" OR sciezka IN (SELECT sciezka FROM analiza WHERE pl_lower(ocr_tekst) LIKE ?)" if ocr else "") +
                         (f" OR sciezka IN ({','.join('?' * len(z_indeksu))})" if z_indeksu else "") + ")")
            a_t += [f"%{s.lower()}%"] * (3 if ocr else 2) + z_indeksu
        for o in osoby_ids:
            war.append("sciezka IN (SELECT sciezka FROM g_twarze WHERE osoba=?)"); a.append(o)
        if min_ocena:
            war.append("sciezka IN (SELECT sciezka FROM g_oceny WHERE ocena >= ?)"); a.append(min_ocena)
            osoby_nazwy = osoby_nazwy + ["★" * min_ocena + "+"]
        for t in tagi_sz:
            war.append("sciezka IN (SELECT sciezka FROM g_oceny WHERE ';' || lower(tagi) || ';' LIKE ?)")
            a.append(f"%;{t.lower()};%")
            osoby_nazwy = osoby_nazwy + [f"#{t}"]
        if tekstowe and not miejsce:
            from . import tresc
            if tresc.gotowe():
                try:
                    return self._szukaj_z_trescia(w, arg, war, a, war_t, a_t, tekstowe, osoby_nazwy, rok, mies, od, ile)
                except Exception:  # noqa: BLE001 — model / baza wektorów niedostępne: zwykłe wyszukiwanie
                    LOG.exception("Wyszukiwanie po treści")
        war, a = war + war_t, a + a_t
        if miejsce:
            if miejsce["pl"]:
                war.append("(" + " OR ".join(["(lat BETWEEN ? AND ? AND lon BETWEEN ? AND ?)"] * len(miejsce["pl"])) + ")")
                for la, lo, _ in miejsce["pl"]:
                    a += [la - 0.3, la + 0.3, lo - 0.5, lo + 0.5]
            else:
                war.append("lat IS NOT NULL")
        sql = (f"FROM pliki WHERE rodzaj IN ('zdjecie','film') {w} AND " + " AND ".join(war))
        db = self._db()
        try:
            if miejsce:  # dokładnie: najbliższa miejscowość / kraj zdjęcia (jak w nazwach folderów)
                wiersze = [dict(r) for r in db.execute(f"SELECT {_KOLUMNY} {sql} ORDER BY data {self._kier('nowe')}",
                                                       arg + a)]
                cel = miejsce["nazwa"] if miejsce["pl"] else "@" + miejsce["kraj"]

                def pasuje(r):
                    e = miejsca.etykieta(r["lat"], r["lon"])
                    return e == cel or (miejsce["kraj"] == "PL" and not e.startswith("@"))
                wiersze = [r for r in wiersze if pasuje(r)]
                razem, wiersze = len(wiersze), wiersze[od:od + ile]
            else:
                razem = db.execute(f"SELECT COUNT(*) {sql}", arg + a).fetchone()[0]
                wiersze = [dict(r) for r in db.execute(f"SELECT {_KOLUMNY} {sql} ORDER BY data {self._kier('nowe')} "
                                                       f"LIMIT ? OFFSET ?",
                                                       arg + a + [int(ile), int(od)])]
        finally:
            db.close()
        opis = [n if n.startswith(("★", "#")) else f"👤 {n}" for n in osoby_nazwy] + ([miejsce["nazwa"]] if miejsce else [])
        if mies:
            opis.append(_NAZWY_MIES[mies - 1] + (f" {rok}" if rok else ""))
        elif rok:
            opis.append(rok)
        opis += [f"„{s}”" for s in tekstowe]
        if not razem and tekstowe and (rok or mies or miejsce or osoby_ids or zakres):   # reszta pytania pasuje: pokaż bez słowa, którego nigdzie nie ma
            w2 = self.szukaj(" ".join(s for s in tekst.split() if s.strip(",;") not in tekstowe), od, ile)
            if w2["razem"]:
                return {**w2, "opis": w2["opis"] + " · nigdzie nie ma: " + ", ".join(f"„{s}”" for s in tekstowe)}
        return {"razem": razem, "pliki": [_nazwa(r) for r in wiersze], "opis": " · ".join(opis)}

    def _szukaj_z_trescia(self, w, arg, war, a, war_t, a_t, tekstowe, osoby_nazwy, rok, mies, od, ile) -> dict:
        """Nazwa pliku / tekst z OCR (jak dotąd) + 🧠 zdjęcia podobne treścią (CLIP) spośród tych, które pasują do
        reszty zapytania (rok, miesiąc, osoba). Najpierw trafienia tekstowe, potem podobne — od najbardziej."""
        from . import tresc
        struk = (" AND " + " AND ".join(war)) if war else ""
        db = self._db()
        try:
            tekstowe_ids = [r[0] for r in db.execute(
                f"SELECT rowid FROM pliki WHERE rodzaj IN ('zdjecie','film') {w}{struk} AND " + " AND ".join(war_t) +
                f" ORDER BY data {self._kier('nowe')}", arg + a + a_t)]
            kandydaci = {r[0]: r[1] for r in db.execute(
                f"SELECT sciezka, rowid FROM pliki WHERE rodzaj = 'zdjecie' {w}{struk}", arg + a)}
            juz = set(tekstowe_ids)
            podobne = [kandydaci[sc] for sc, _ in tresc.podobne(" ".join(tekstowe), set(kandydaci))
                       if kandydaci[sc] not in juz]
            ids = tekstowe_ids + podobne
            strona = ids[od:od + ile]
            wiersze = {}
            if strona:
                for r in db.execute(f"SELECT {_KOLUMNY} FROM pliki WHERE rowid IN ({','.join('?' * len(strona))})", strona):
                    wiersze[r["id"]] = dict(r)
        finally:
            db.close()
        opis = [n if n.startswith(("★", "#")) else f"👤 {n}" for n in osoby_nazwy]
        if mies:
            opis.append(_NAZWY_MIES[mies - 1] + (f" {rok}" if rok else ""))
        elif rok:
            opis.append(rok)
        opis.append(f"„{' '.join(tekstowe)}”" + (f" · 🧠 podobne treścią: {len(podobne)}" if podobne else ""))
        return {"razem": len(ids), "pliki": [_nazwa(wiersze[i]) for i in strona if i in wiersze], "opis": " · ".join(opis)}

    # --- ten dzień lata temu ------------------------------------------------------------------------------
    def tego_dnia(self, md: str | None = None, dni: int = 0) -> dict:
        """Zdjęcia i filmy z tego samego dnia (± `dni`) w poprzednich latach, od najnowszych — pogrupowane latami.
        Gdy nic nie ma, podpowiada najbliższy dzień roku, z którego są zdjęcia."""
        md = md if md and re.fullmatch(r"\d\d-\d\d", md) else time.strftime("%m-%d")
        dni = max(0, min(int(dni or 0), 15))
        try:
            srodek = datetime.date(2024, int(md[:2]), int(md[3:]))  # rok przestępny: 29 lutego też istnieje
        except ValueError:
            md, srodek = time.strftime("%m-%d"), datetime.date(2024, *map(int, time.strftime("%m-%d").split("-")))
        dni_md = sorted({(srodek + datetime.timedelta(days=d)).strftime("%m-%d") for d in range(-dni, dni + 1)})
        w, arg = self._warunek()
        teraz = time.strftime("%Y")
        db = self._db()
        try:
            wiersze = [dict(r) for r in db.execute(
                f"""SELECT {_KOLUMNY} FROM pliki WHERE rodzaj IN ('zdjecie','film')
                    AND substr(data, 6, 5) IN ({','.join('?' * len(dni_md))}) AND substr(data, 1, 4) < ? {w}
                    ORDER BY substr(data, 1, 4) {self._kier('nowe')}, data LIMIT 2000""", dni_md + [teraz] + arg)]
            najblizszy = None
            if not wiersze:  # podpowiedź: najbliższy dzień roku ze zdjęciami z poprzednich lat
                dzien_roku = srodek.timetuple().tm_yday
                kandydaci = []
                for r in db.execute(f"""SELECT substr(data, 6, 5) md, COUNT(*) n FROM pliki
                                        WHERE rodzaj IN ('zdjecie','film') AND data IS NOT NULL
                                        AND substr(data, 1, 4) < ? {w} GROUP BY 1""", [teraz] + arg):
                    try:
                        d = datetime.date(2024, int(r["md"][:2]), int(r["md"][3:])).timetuple().tm_yday
                    except ValueError:
                        continue
                    odl = min(abs(d - dzien_roku), 366 - abs(d - dzien_roku))
                    kandydaci.append((odl, r["md"], r["n"]))
                if kandydaci:
                    odl, n_md, n = min(kandydaci)
                    najblizszy = {"md": n_md, "n": n, "dni": odl}
        finally:
            db.close()
        lata: dict[str, int] = {}
        for r in wiersze:
            lata[r["data"][:4]] = lata.get(r["data"][:4], 0) + 1
        return {"md": md, "dni": dni, "razem": len(wiersze),
                "lata": [{"rok": k, "n": v, "lat_temu": int(teraz) - int(k)} for k, v in lata.items()],
                "pliki": [_nazwa(r) for r in wiersze], "najblizszy": najblizszy}
