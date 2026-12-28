"""Mapa turystyczna do telefonu na zapas (MBTiles, WebP 256 px): własny rysunek z otwartych danych.

Masowe pobieranie gotowych kafelków OpenStreetMap i OpenTopoMap jest zabronione, więc mapę rysujemy sami:
drogi, ścieżki, zabudowa, woda, lasy i nazwy z Overture Maps (© autorzy OpenStreetMap, ODbL), wysokości z SRTM / Mapzen Terrain Tiles.
Użycie: python rysuj.py madera|majorka FOLDER_DANYCH wynik.mbtiles [z,z,…]    (dane: <wyspa>-<warstwa>.parquet i N??[EW]???.hgt.gz)
"""
import gzip
import math
import sqlite3
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import shapely
import shapely.wkb as W
import skia
from shapely.strtree import STRtree

OBSZAR = {"madera": (-17.30, 32.61, -16.63, 32.89), "majorka": (2.29, 39.24, 3.50, 39.97)}
META = 6          # tyle kafelków naraz (na bok)
BRZEG = 48        # zapas na napisy i grube linie

w, DANE, WYNIK = sys.argv[1], Path(sys.argv[2]), sys.argv[3]
ZOOMY = [int(z) for z in sys.argv[4].split(",")] if len(sys.argv) > 4 else [9, 10, 11, 12, 13, 14, 15]


def mx(lon):
    return (np.asarray(lon) + 180) / 360


def my(lat):
    s = np.sin(np.radians(lat))
    return .5 - np.log((1 + s) / (1 - s)) / (4 * np.pi)


def wczytaj(n):
    t = pq.read_table(DANE / f"{w}-{n}.parquet").to_pylist()
    g = shapely.transform(np.array([W.loads(x["geometry"]) for x in t]), lambda p: np.column_stack([mx(p[:, 0]), my(p[:, 1])]))
    return [(a, x) for a, x in zip(g, t) if not a.is_empty]


# --- wysokości ---------------------------------------------------------------------------------------------------------------
def wysokosci():
    lon0, lat0, lon1, lat1 = OBSZAR[w]
    a, b, c, d = math.floor(lon0 - .02), math.floor(lon1 + .02), math.floor(lat0 - .02), math.floor(lat1 + .02)
    duza = None
    for la in range(c, d + 1):
        for lo in range(a, b + 1):
            f = DANE / f"{'N' if la >= 0 else 'S'}{abs(la):02}{'E' if lo >= 0 else 'W'}{abs(lo):03}.hgt.gz"
            if not f.exists():
                continue
            h = np.frombuffer(gzip.open(f).read(), ">i2").astype("f4")
            n = int(math.sqrt(h.size))
            if duza is None:
                duza = np.zeros(((d - c + 1) * (n - 1) + 1, (b - a + 1) * (n - 1) + 1), "f4")
            y, x = (d - la) * (n - 1), (lo - a) * (n - 1)
            duza[y:y + n, x:x + n] = np.maximum(h.reshape(n, n), -20)
    k = np.array([1, 4, 6, 4, 1], "f4") / 16      # lekkie wygładzenie: spokojniejsze poziomice
    for os_ in (0, 1):
        duza = np.apply_along_axis(lambda v: np.convolve(v, k, "same"), os_, duza)
    return duza, a, d + 1, n - 1


DEM = None


def probka(X, Y):
    """Wysokość (m) w punktach siatki Mercatora, interpolacja dwuliniowa."""
    H, a, gora, n = DEM
    lon, lat = X * 360 - 180, np.degrees(np.arctan(np.sinh(np.pi * (1 - 2 * Y))))
    x, y = np.clip((lon - a) * n, 0, H.shape[1] - 1.001), np.clip((gora - lat) * n, 0, H.shape[0] - 1.001)
    i, j = x.astype(int), y.astype(int)
    fx, fy = (x - i).astype("f4"), (y - j).astype("f4")
    return (H[j, i] * (1 - fx) + H[j, i + 1] * fx) * (1 - fy) + (H[j + 1, i] * (1 - fx) + H[j + 1, i + 1] * fx) * fy


# --- styl ---------------------------------------------------------------------------------------------------------------------
def k(h, a=255):
    return skia.Color(int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16), a)


MORZE = "#a9d3e6"
POKRYCIE = {"forest": "#c3dcae", "shrub": "#dde6c0", "grass": "#e3ecc9", "crop": "#f0ecd2", "barren": "#e6e0d3", "urban": "#e9e4de", "wetland": "#cfe3d6"}
DROGI = {  # klasa: (kolor, obrys, szerokość na z15, od zoomu)
    "motorway": ("#f0a35e", "#b8651b", 8, 9), "trunk": ("#f0a35e", "#b8651b", 7.5, 9), "primary": ("#f6cb74", "#b98a2c", 6.5, 10), "secondary": ("#fbe7a1", "#b59f55", 5.5, 11),
    "tertiary": ("#ffffff", "#a49a8c", 4.6, 12), "unclassified": ("#ffffff", "#aaa196", 3.6, 13), "residential": ("#ffffff", "#b5ada3", 3.4, 13), "living_street": ("#ffffff", "#b5ada3", 3, 14),
    "pedestrian": ("#f3efe9", "#b5ada3", 2.6, 14), "service": ("#ffffff", "#c2bbb2", 2, 14)}
KROJ = {g: skia.Typeface("DejaVu Sans", skia.FontStyle.Bold() if g else skia.FontStyle.Normal()) for g in (0, 1)}


def sciezka(g, X0, Y0, s):
    p = skia.Path()
    for q in getattr(g, "geoms", [g]):
        for r in ([q.exterior, *q.interiors] if q.geom_type == "Polygon" else [q] if q.geom_type == "LineString" else []):
            c = shapely.get_coordinates(r)
            p.addPoly([skia.Point(float(a), float(b)) for a, b in np.column_stack([(c[:, 0] - X0) * s, (c[:, 1] - Y0) * s])], q.geom_type == "Polygon")
    p.setFillType(skia.PathFillType.kEvenOdd)
    return p


def pedzel(kol, sz=0, kreski=None):
    p = skia.Paint(AntiAlias=True, Color=kol if isinstance(kol, int) else k(kol))
    if sz:
        p.setStyle(skia.Paint.kStroke_Style); p.setStrokeWidth(sz); p.setStrokeJoin(skia.Paint.kRound_Join); p.setStrokeCap(skia.Paint.kButt_Cap if kreski else skia.Paint.kRound_Cap)
        if kreski:
            p.setPathEffect(skia.DashPathEffect.Make(kreski, 0))
    return p


D = {}


def przygotuj():
    global DEM
    DEM = wysokosci()
    lad = [g for g, x in wczytaj("land") if x["subtype"] == "land" and g.geom_type in ("Polygon", "MultiPolygon")]
    D["lad"] = shapely.union_all(shapely.make_valid(np.array(lad)))
    D["pok"] = [(g, x["subtype"]) for g, x in wczytaj("land_cover") if x["subtype"] in POKRYCIE]
    D["las"] = [g for g, x in wczytaj("land") if x["class"] in ("wood", "forest") and g.geom_type in ("Polygon", "MultiPolygon")]
    D["klif"] = [g for g, x in wczytaj("land") if x["class"] == "cliff" and g.geom_type.endswith("LineString")]
    wo = wczytaj("water")
    D["woda"] = [g for g, x in wo if x["subtype"] in ("lake", "pond", "reservoir", "water", "river") and g.geom_type in ("Polygon", "MultiPolygon")]
    D["strumien"] = [g for g, x in wo if x["class"] in ("stream", "river", "canal") and g.geom_type.endswith("LineString")]
    D["drogi"] = [(g, x["class"]) for g, x in wczytaj("segment") if x["subtype"] == "road"]
    nz = []
    for g, x in wczytaj("division"):
        n = (x["names"] or {}).get("primary")
        if n and x["subtype"] in ("locality", "neighborhood", "macrohood", "microhood"):
            r, z, wag = {"city": (17, 9, 0), "town": (15, 10, 1), "village": (13, 12, 2), "hamlet": (11, 13, 4)}.get(x["class"], (11, 14, 5) if x["subtype"] != "locality" else (13, 12, 2))
            nz.append((wag, z, g.centroid.x, g.centroid.y, n, r, "#2b2520", 0))
    for g, x in wczytaj("land"):
        n = (x["names"] or {}).get("primary")
        if n and x["class"] in ("peak", "volcano"):
            h = x.get("elevation") or 0
            nz.append((3 - h / 3000, 12 if h > 1200 else 13 if h > 500 else 14, g.centroid.x, g.centroid.y, f"{n}\n{h}" if h else n, 11, "#6b3410", 1))
    for g, x in wo:
        n = (x["names"] or {}).get("primary")
        if n and x["class"] in ("waterfall", "bay", "cape"):
            nz.append((6, 14, g.centroid.x, g.centroid.y, n, 10.5, "#1c5f86", 0))
    D["nazwy"] = sorted(nz)
    for n in ("pok", "drogi"):
        D[n + "_t"] = STRtree([g for g, _ in D[n]])
    for n in ("las", "klif", "woda", "strumien"):
        D[n + "_t"] = STRtree(D[n])


def napisy(z):
    """Rozmieszczenie napisów na całym zoomie naraz: nic się nie urywa na granicy kafelków i nie nachodzi na siebie."""
    s, siatka, wynik = 256 * 2 ** z, {}, []
    for _, od, x, y, t, r, kol, szczyt in D["nazwy"]:
        if z < od:
            continue
        f = skia.Font(KROJ[1 if r > 12 else 0], r)
        lin = t.split("\n")
        sz, wy = max(f.measureText(q) for q in lin) + 6, r * 1.2 * len(lin) + 4
        X, Y = x * s, y * s
        pr = (X - sz / 2, Y + (6 if szczyt else -wy / 2), X + sz / 2, Y + (6 if szczyt else -wy / 2) + wy)
        kom = [(i, j) for i in range(int(pr[0] // 128), int(pr[2] // 128) + 1) for j in range(int(pr[1] // 128), int(pr[3] // 128) + 1)]
        if any(pr[0] < q[2] and q[0] < pr[2] and pr[1] < q[3] and q[1] < pr[3] for c in kom for q in siatka.get(c, ())):
            continue
        for c in kom:
            siatka.setdefault(c, []).append(pr)
        wynik.append((X, Y, lin, r, kol, szczyt, pr))
    return wynik


def fragment(arg):
    z, tx, ty, na = arg
    s, bok = 256 * 2 ** z, META * 256 + 2 * BRZEG
    ox, oy = tx * 256 - BRZEG, ty * 256 - BRZEG
    X0, Y0, e = ox / s, oy / s, bok / s
    ramka = shapely.box(X0, Y0, X0 + e, Y0 + e)
    lad = shapely.intersection(D["lad"], ramka)
    if lad.is_empty:
        return []
    pow_ = skia.Surface(bok, bok)
    c = pow_.getCanvas()
    c.clear(k(MORZE))
    maska = sciezka(lad, X0, Y0, s)
    for sz, a in ((22, 40), (12, 60), (5, 90)):     # jaśniejsza woda przy brzegu
        c.drawPath(maska, pedzel(k("#ffffff", a), sz))
    c.drawPath(maska, pedzel("#f3efe2"))
    c.save(); c.clipPath(maska, doAntiAlias=True)
    uprosc = .35 / s
    for i in D["pok_t"].query(ramka):
        g, t = D["pok"][i]
        c.drawPath(sciezka(shapely.clip_by_rect(shapely.simplify(g, uprosc), *ramka.buffer(e * .02).bounds), X0, Y0, s), pedzel(POKRYCIE[t]))
    if z >= 12:
        for i in D["las_t"].query(ramka):
            c.drawPath(sciezka(D["las"][i], X0, Y0, s), pedzel(k("#a9cc93", 150)))
    # cieniowanie i poziomice
    os_ = (np.arange(bok) + .5) / s
    XX, YY = np.meshgrid(X0 + os_, Y0 + os_)
    H = probka(XX, YY)
    m_px = 40075016 * math.cos(math.atan(math.sinh(math.pi * (1 - 2 * (Y0 + e / 2))))) / s
    gy, gx = np.gradient(H, m_px)
    wzm = 1.0 if z >= 13 else 1.6
    sw = (1 + .75 * wzm * (gx + gy)) / np.sqrt(1 + (wzm * gx) ** 2 + (wzm * gy) ** 2) - 1
    rgba = np.zeros((bok, bok, 4), "u1")
    ciemne = sw < 0
    rgba[..., 3] = np.where(ciemne, np.clip(-sw * 165, 0, 92), np.clip(sw * 210, 0, 110))
    rgba[..., :3] = np.where(ciemne[..., None], (52, 44, 70), (255, 252, 236)) * (rgba[..., 3:] / 255)
    c.drawImage(skia.Image.fromarray(rgba.copy(), skia.kRGBA_8888_ColorType, skia.kPremul_AlphaType), 0, 0)
    if z >= 12:
        co = {12: 100, 13: 50, 14: 20, 15: 20}.get(z, 20)
        a = np.zeros((bok, bok), "f4")
        nach = np.hypot(gx, gy) * m_px + 1e-6
        for krok, moc, gr in ((co, .42, .55), (co * 5, .75, 1.0)):
            odl = np.abs((H / krok + .5) % 1 - .5) * krok / nach       # odległość od poziomicy w pikselach
            a = np.maximum(a, np.clip(gr + .5 - odl, 0, 1) * moc)
        a[H < co * .5] = 0
        rgba[..., 3] = a * 255
        rgba[..., :3] = np.array((150, 98, 52)) * a[..., None]
        c.drawImage(skia.Image.fromarray(rgba.copy(), skia.kRGBA_8888_ColorType, skia.kPremul_AlphaType), 0, 0)
    if z >= 13:
        for i in D["strumien_t"].query(ramka):
            c.drawPath(sciezka(D["strumien"][i], X0, Y0, s), pedzel("#5ba7cc", .8 if z < 15 else 1.3))
    for i in D["woda_t"].query(ramka):
        c.drawPath(sciezka(D["woda"][i], X0, Y0, s), pedzel("#8cc4e0"))
    if z >= 14:
        for i in D["klif_t"].query(ramka):
            c.drawPath(sciezka(D["klif"][i], X0, Y0, s), pedzel(k("#7a6a58", 170), 1.6, [2, 2.5]))
    c.restore()
    c.drawPath(maska, pedzel("#5d93ad", 1))
    # drogi
    sk = {9: .28, 10: .32, 11: .38, 12: .46, 13: .58, 14: .78, 15: 1}.get(z, 1.2)
    idx = D["drogi_t"].query(ramka)
    klasy: dict = {}
    for i in idx:
        klasy.setdefault(D["drogi"][i][1], []).append(sciezka(D["drogi"][i][0], X0, Y0, s))
    if z >= 13:
        for kl, kol, sz, kr in (("steps", "#b3402f", 1.5, [1.6, 1.4]), ("footway", "#b3402f", 1.3, [3.5, 2.2]), ("path", "#b3261e", 1.7, [6, 2.6]), ("track", "#8a5a2b", 1.9, [8, 2.5])):
            if kl in ("steps", "footway") and z < 15:
                continue
            for p in klasy.get(kl, ()):
                c.drawPath(p, pedzel(k("#ffffff", 150), (sz + 1.8) * max(sk, .7)))
            for p in klasy.get(kl, ()):
                c.drawPath(p, pedzel(kol, sz * max(sk, .75), kr))
    kol_ = [n for n in reversed(DROGI) if z >= DROGI[n][3]]
    for n in kol_:
        for p in klasy.get(n, ()):
            c.drawPath(p, pedzel(DROGI[n][1], DROGI[n][2] * sk + 1.3))
    for n in kol_:
        for p in klasy.get(n, ()):
            c.drawPath(p, pedzel(DROGI[n][0], DROGI[n][2] * sk))
    for X, Y, lin, r, kol, szczyt, pr in na:
        if pr[2] < ox or pr[0] > ox + bok or pr[3] < oy or pr[1] > oy + bok:
            continue
        f = skia.Font(KROJ[1 if r > 12 else 0], r)
        if szczyt:
            t = skia.Path(); t.addPoly([skia.Point(X - ox - 5, Y - oy + 4), skia.Point(X - ox, Y - oy - 5), skia.Point(X - ox + 5, Y - oy + 4)], True)
            c.drawPath(t, pedzel("#6b3410"))
        for i, t in enumerate(lin):
            x, y = X - ox - f.measureText(t) / 2, pr[1] - oy + r * (1.05 + 1.2 * i)
            c.drawString(t, x, y, f, pedzel(k("#fffdf6", 225), 3.2)); c.drawString(t, x, y, f, pedzel(kol))
    obr = pow_.makeImageSnapshot()
    wyn = []
    n = 2 ** z
    for i in range(META):
        for j in range(META):
            if shapely.intersects(D["lad"], shapely.box((tx + i - .3) / n, (ty + j - .3) / n, (tx + i + 1.3) / n, (ty + j + 1.3) / n)):
                q = obr.makeSubset(skia.IRect.MakeXYWH(BRZEG + i * 256, BRZEG + j * 256, 256, 256))
                wyn.append((z, tx + i, n - 1 - (ty + j), bytes(q.encodeToData(skia.kWEBP, 62))))
    return wyn


def main():
    przygotuj()
    a, b, c, d = OBSZAR[w]
    Path(WYNIK).unlink(missing_ok=True)
    db = sqlite3.connect(WYNIK)
    db.executescript("CREATE TABLE metadata (name TEXT, value TEXT); CREATE TABLE tiles (zoom_level INTEGER, tile_column INTEGER, tile_row INTEGER, tile_data BLOB); ")
    db.executemany("INSERT INTO metadata VALUES (?,?)", [("name", f"Katalogator {w}"), ("format", "webp"), ("type", "baselayer"), ("version", "1"), ("bounds", f"{a},{b},{c},{d}"),
                                                         ("minzoom", str(min(ZOOMY))), ("maxzoom", str(max(ZOOMY))), ("attribution", "© autorzy OpenStreetMap (ODbL), Overture Maps; wysokości: SRTM")])
    for z in ZOOMY:
        n = 2 ** z
        x0, x1, y0, y1 = int(mx(a) * n), int(mx(c) * n), int(my(d) * n), int(my(b) * n)
        na = napisy(z)
        zad = [(z, x, y, na) for x in range(x0, x1 + 1, META) for y in range(y0, y1 + 1, META)]
        ile = 0
        with ProcessPoolExecutor(4) as ex:
            for wyn in ex.map(fragment, zad):
                db.executemany("INSERT INTO tiles VALUES (?,?,?,?)", wyn)
                ile += len(wyn)
        db.commit()
        print("zoom", z, "kafelków", ile, flush=True)
    db.execute("CREATE UNIQUE INDEX tile_index ON tiles (zoom_level, tile_column, tile_row)")
    db.commit()
    db.execute("VACUUM")
    db.close()
    print(WYNIK, round(Path(WYNIK).stat().st_size / 1e6, 1), "MB")


if __name__ == "__main__":
    main()
