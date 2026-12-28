#!/usr/bin/env python3
"""Buduje wyspy/src/main/assets/madera/szlaki.json: ślady z OpenStreetMap (waymarkedtrails.org, licencja ODbL), status z IFCN,
opisy własne z opisy.json. Potem uruchom parkingi.py (dopisuje parkingi). Użycie: zbuduj_szlaki.py <folder z pobranymi danymi> (dane/ids.json, dane/r/*.json, ifcn.html)."""
import html, json, math, re, sys
from datetime import date
from pathlib import Path

D = Path(sys.argv[1]); TU = Path(__file__).parent
OPISY = json.loads((TU / "opisy.json").read_text(encoding="utf-8"))

def geo(x, y):
    return (math.degrees(2 * math.atan(math.exp(y / 6378137)) - math.pi / 2), math.degrees(x / 6378137))

def odl(a, b):
    k = math.cos(math.radians((a[0] + b[0]) / 2))
    return math.hypot(a[0] - b[0], (a[1] - b[1]) * k) * 111195

def upros(p, tol=4.0):
    if len(p) < 3: return p
    k = math.cos(math.radians(p[0][0])) * 111195
    xy = [(q[1] * k, q[0] * 111195) for q in p]
    zost = {0, len(p) - 1}; stos = [(0, len(p) - 1)]
    while stos:
        a, b = stos.pop()
        (ax, ay), (bx, by) = xy[a], xy[b]; dx, dy = bx - ax, by - ay; dl = dx * dx + dy * dy
        naj, idx = tol, -1
        for i in range(a + 1, b):
            px, py = xy[i]; t = max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / dl)) if dl else 0
            d = math.hypot(px - ax - t * dx, py - ay - t * dy)
            if d > naj: naj, idx = d, i
        if idx > 0: zost.add(idx); stos += [(a, idx), (idx, b)]
    return [p[i] for i in sorted(zost)]

def koduj(p):
    w, pa, po = [], 0, 0
    for la, lo in p:
        a, o = round(la * 1e5), round(lo * 1e5)
        for v in (a - pa, o - po):
            v = ~(v << 1) if v < 0 else v << 1
            while v >= 0x20: w.append(chr((0x20 | (v & 0x1f)) + 63)); v >>= 5
            w.append(chr(v + 63))
        pa, po = a, o
    return "".join(w)

def trasa(rid):
    """→ (odcinki [(lat, lon)], profil [[m, wysokość]])"""
    d = json.loads((D / f"dane/r/{rid}.json").read_text())
    try: ele = json.loads((D / f"dane/r/{rid}.ele.json").read_text())["segments"]
    except (OSError, ValueError, KeyError): ele = {}
    wys = {}
    for s in ele.values():
        for e in s["elevation"]: wys[(round(e["x"] / 25), round(e["y"] / 25))] = e["ele"]
    odc = []
    for s in d["route"]["main"]:
        drogi = s.get("ways") or s.get("forward") or []
        for w in drogi:
            g = w.get("geometry") or {}
            c = [tuple(q) for q in g.get("coordinates", [])]
            if len(c) < 2: continue
            if not odc: odc.append(c); continue
            o = odc[-1]; r = lambda a, b: math.dist(a, b)
            moz = min((r(o[-1], c[0]), 0), (r(o[-1], c[-1]), 1))
            if moz[0] > 60 and len(odc) == 1 and len(o) and min(r(o[0], c[0]), r(o[0], c[-1])) < 2:   # pierwszy odcinek odwrócony
                o.reverse(); moz = min((r(o[-1], c[0]), 0), (r(o[-1], c[-1]), 1))
            if moz[1]: c = c[::-1]
            if moz[0] < 60: o.extend(c[1:] if moz[0] < .5 else c)
            else: odc.append(c)
    prof, m, pop = [], 0.0, None
    for o in odc:
        pop = None
        for q in o:
            g = geo(*q)
            if pop: m += odl(pop, g)
            pop = g
            k = (round(q[0] / 25), round(q[1] / 25))
            h = next((wys[(k[0] + i, k[1] + j)] for i in (0, 1, -1) for j in (0, 1, -1) if (k[0] + i, k[1] + j) in wys), None)
            if h is not None: prof.append([round(m), round(h)])
    if len(prof) > 90:
        kr = (len(prof) - 1) / 89; prof = [prof[round(i * kr)] for i in range(90)]
    return [upros([geo(*q) for q in o]) for o in odc], prof, round(m)

def ifcn(tekst):
    """Tabele IFCN: pierwsza — Madera, druga — Porto Santo → {ref: status}. Ten sam odczyt robi telefon (StatusIfcn.kt)."""
    w, nr = {}, 0
    for tr in re.findall(r"(?s)<tr.*?</tr>", tekst):
        k = [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", c))).strip() for c in re.findall(r"(?s)<t[dh].*?</t[dh]>", tr)]
        if any("NOME DO PERCURSO" in c for c in k): nr += 1; continue
        if nr and len(k) >= 6 and re.fullmatch(r"\d+(\.\d+)?", k[1]):
            st = k[5]
            w[("PS PR " if nr > 1 else "PR ") + k[1]] = {"nazwa": k[2], "dystans": k[3], "przebieg": k[4],
                "otwarty": st.upper().startswith("ABERTO"), "uwaga": re.sub(r"^(ABERTO/OPEN|ENCERRADO/CLOSED|ABERTO|ENCERRADO)\s*", "", st).replace("MAPA", "").strip(), "zarzadca": k[6] if len(k) > 6 else ""}
    return w

ids = json.loads((D / "dane/ids.json").read_text())
status = ifcn((D / "ifcn.html").read_text(encoding="utf-8"))
# w OSM biegną odwrotnie niż oficjalny opis (początek śladu = parking, do którego prowadzi nawigacja)
ODWROC = {"PR 1.3", "PR 2", "PR 6.5", "PR 7", "PR 13.1", "PR 16", "PR 17", "PR 27"}
PS = {5740533: "PS PR 1", 5740536: "PS PR 2", 5740534: "PS PR 2", 13603089: "PS PR 3"}
pr, inne = {}, []
for rid, x in ids.items():
    rid = int(rid); ref = PS.get(rid) or (x.get("ref") or "")
    odc, prof, m = trasa(rid)
    if ref in OPISY:
        if ref in pr: pr[ref][0].extend(odc); continue   # drugi wariant tego samego szlaku
        pr[ref] = [odc, prof, m, rid]
    elif not ref.startswith(("PR ", "PPM", "RB ", "CR2")) and m > 600 and x.get("name"):
        inne.append({"id": f"osm-{rid}", "ref": "", "nazwa": x["name"], "km": round(m / 1000, 1), "slad": [koduj(o) for o in odc], "profil": prof, "osm": rid})
brak = set(OPISY) - set(pr); assert not brak, brak
wynik = []
for ref, o in OPISY.items():
    odc, prof, m, rid = pr[ref]; s = status[ref]
    if ref in ODWROC:
        odc = [o[::-1] for o in odc[::-1]]; dl = prof[-1][0] if prof else 0; prof = [[dl - a, h] for a, h in reversed(prof)]
    km = float(re.search(r"\d+(?:,\d+)?", s["dystans"]).group().replace(",", "."))
    wynik.append({"id": ref.replace(" ", "-").lower(), "ref": ref, "nazwa": s["nazwa"], "km": km, "tamIzPowrotem": o["tam"], "czasMin": o["czas"],
        "trudnosc": o["trud"], "start": o["z"], "meta": o["do"], "opis": o["opis"], "rady": o["rady"], "otwarty": s["otwarty"], "uwaga": s["uwaga"],
        "platny": s["zarzadca"] == "IFCN", "zarzadca": s["zarzadca"], "slad": [koduj(x) for x in odc], "profil": prof, "osm": rid, **({"warianty": True} if ref == "PS PR 2" else {})})
inne.sort(key=lambda t: t["nazwa"])
plik = TU.parent / "wyspy/src/main/assets/madera/szlaki.json"
plik.write_text(json.dumps({"stan": date.today().isoformat(), "pr": wynik, "inne": inne}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
print(len(wynik), "PR,", len(inne), "innych,", plik.stat().st_size // 1024, "KB; otwarte:", sum(t["otwarty"] for t in wynik))
for t in wynik:
    p = [h for _, h in t["profil"]]; print(t["ref"], t["nazwa"], t["km"], "OSM", round(pr[t["ref"]][2] / 1000, 1), "odc", len(t["slad"]), "wys", (p[0], max(p), min(p), p[-1]) if p else None, "" if t["otwarty"] else "ZAMK", t["uwaga"][:60])
