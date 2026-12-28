#!/usr/bin/env python3
"""Dopisuje do szlaki.json parkingi przy początku i końcu szlaku (OpenStreetMap, ODbL): nazwa, droga, miejscowość, odległość.
Użycie: parkingi.py <folder na pobrane wycinki mapy>. Pobrane pliki są używane ponownie."""
import json, math, subprocess, sys, time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

D = Path(sys.argv[1]); D.mkdir(parents=True, exist_ok=True)
PLIK = Path(__file__).parent.parent / "wyspy/src/main/assets/madera/szlaki.json"
PROMIEN = 700            # m od początku / końca szlaku
SLOWA = {"surface": "parking", "street_side": "miejsca przy drodze", "lane": "miejsca przy drodze", "underground": "parking podziemny", "multi-storey": "parking piętrowy", "layby": "zatoka przy drodze", "on_kerb": "miejsca przy drodze"}

def odl(a, b):
    k = math.cos(math.radians((a[0] + b[0]) / 2)); return math.hypot(a[0] - b[0], (a[1] - b[1]) * k) * 111195

def dekoduj(s):
    w, i, la, lo = [], 0, 0, 0
    def l():
        nonlocal i
        v = p = 0
        while True:
            b = ord(s[i]) - 63; i += 1; v |= (b & 31) << p; p += 5
            if b < 32: return ~(v >> 1) if v & 1 else v >> 1
    while i < len(s): la += l(); lo += l(); w.append((la / 1e5, lo / 1e5))
    return w

def wycinek(p):
    f = D / f"{p[0]:.4f}_{p[1]:.4f}.osm"
    def dobry():
        try: return ET.parse(f).getroot()
        except (OSError, ET.ParseError): return None
    if (r := dobry()) is None:
        dla, dlo = (PROMIEN + 150) / 111195, (PROMIEN + 150) / 93500
        u = f"https://api.openstreetmap.org/api/0.6/map?bbox={p[1]-dlo:.5f},{p[0]-dla:.5f},{p[1]+dlo:.5f},{p[0]+dla:.5f}"
        for i in range(6):
            subprocess.run(["curl", "-sf", "--compressed", "-m", "60", "-A", "MojaMadera-narzedzia/1", u, "-o", str(f)])
            if (r := dobry()) is not None: break
            time.sleep(2 + 2 * i)
        else: raise SystemExit(f"Nie pobrano {u}")
    return r

def do_odcinka(p, a, b):
    k = math.cos(math.radians(p[0])); ax, ay, bx, by, px, py = a[1] * k, a[0], b[1] * k, b[0], p[1] * k, p[0]
    dx, dy = bx - ax, by - ay; q = dx * dx + dy * dy; t = max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / q)) if q else 0
    return math.hypot(px - ax - t * dx, py - ay - t * dy) * 111195

def parkingi(p):
    r = wycinek(p); wez = {n.get("id"): (float(n.get("lat")), float(n.get("lon"))) for n in r.iter("node")}
    drogi, park, miejsca = [], [], []
    for e in list(r.iter("node")) + list(r.iter("way")):
        t = {x.get("k"): x.get("v") for x in e.findall("tag")}
        if not t: continue
        g = [wez[e.get("id")]] if e.tag == "node" else [wez[n.get("ref")] for n in e.findall("nd") if n.get("ref") in wez]
        if not g: continue
        if t.get("highway") in ("motorway", "trunk", "primary", "secondary", "tertiary", "unclassified", "residential", "service", "track") and (t.get("name") or t.get("ref")): drogi.append((t, g))
        if t.get("place") in ("village", "hamlet", "suburb", "town", "city", "locality", "isolated_dwelling", "neighbourhood", "quarter") and t.get("name"): miejsca.append((t["name"], g[0], t["place"] == "locality"))
        if t.get("amenity") == "parking" and t.get("access") not in ("private", "no", "permit", "customers", "delivery", "employees") and t.get("parking") != "bus" and (t.get("name") or "").lower() not in ("bus", "bus parking"):
            s = (sum(x[0] for x in g) / len(g), sum(x[1] for x in g) / len(g)); park.append((odl(s, p), s, t))
    w = []
    for d, s, t in sorted(park, key=lambda x: x[0]):
        if d > PROMIEN or any(odl(s, (y["lat"], y["lon"])) < 60 for y in w): continue
        dr = min(((min(do_odcinka(s, a, b) for a, b in zip(g, g[1:])), x) for x, g in drogi if len(g) > 1), key=lambda z: z[0], default=(1e9, {}))
        droga = " – ".join(filter(None, (dr[1].get("ref"), dr[1].get("name")))) if dr[0] < 150 else ""
        mj = min(((odl(s, g) * (3 if lok else 1), n) for n, g, lok in miejsca), default=(1e9, ""))   # wieś przed nazwą terenową
        w.append({"nazwa": t.get("name") or SLOWA.get(t.get("parking"), "parking").capitalize(), "droga": droga, "miejscowosc": mj[1] if mj[0] < 1500 and mj[1] != t.get("name") else "",
                  "lat": round(s[0], 5), "lon": round(s[1], 5), "m": round(d / 10) * 10, **({"platny": True} if t.get("fee") not in (None, "no") else {}),
                  **({"miejsc": int(t["capacity"])} if (t.get("capacity") or "").isdigit() else {})})
        if len(w) == 3: break
    return w

d = json.loads(PLIK.read_text(encoding="utf-8")); punkty = {}
for s in d["pr"] + d["inne"]:
    a, b = dekoduj(s["slad"][0])[0], dekoduj(s["slad"][-1])[-1]
    punkty[s["id"]] = (a, b if not s.get("tamIzPowrotem") and odl(a, b) > 500 else None)
with ThreadPoolExecutor(3) as pula:
    wyn = dict(zip(punkty, pula.map(lambda q: (parkingi(q[0]), parkingi(q[1]) if q[1] else []), punkty.values())))
for s in d["pr"] + d["inne"]:
    a, b = wyn[s["id"]]
    for k, v in (("parkingi", a), ("parkingiMeta", b)):
        s.pop(k, None)
        if v: s[k] = v
teixeira = next(s for s in d["pr"] if s["ref"] == "PR 1.2")
for s in d["pr"]:   # początek w górach, bez drogi dla samochodów
    if s["ref"] in ("PR 1.1", "PR 1.3"):
        s["parkingi"] = [dict(x, m=2800) for x in teixeira["parkingi"][:1]]
        s["dojscie"] = "Szlak zaczyna się wysoko w górach, przy schronisku Pico Ruivo. Z parkingu Achada do Teixeira dojdziesz tam szlakiem PR 1.2 (2,8 km)."
PLIK.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
for s in d["pr"]: print(s["ref"], "|", s["start"], "|", [(x["nazwa"], x["droga"], x["miejscowosc"], x["m"]) for x in s.get("parkingi", [])], "| META", s["meta"], [(x["nazwa"], x["droga"], x["miejscowosc"], x["m"]) for x in s.get("parkingiMeta", [])])
print("bez numeru z parkingiem:", sum("parkingi" in s for s in d["inne"]), "/", len(d["inne"]))
