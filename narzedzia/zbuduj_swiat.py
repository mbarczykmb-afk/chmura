"""Buduje katalogator/dane/swiat.tsv.gz: miejscowości poza Polską (GeoNames cities500, CC BY 4.0).

Źródło: pakiet PyPI `geonamescache` (3.x):
    pip download --no-deps geonamescache && unzip geonamescache-*.whl
    python narzedzia/zbuduj_swiat.py geonamescache/data/cities500.json

Wynik (TSV): lat, lon, kod_kraju, nazwa, ludność (tylko od 20 tys.). Największe miasta dostają polskie nazwy.
"""
import gzip
import json
import sys
from pathlib import Path

PL = {("Prague", "CZ"): "Praga", ("Vienna", "AT"): "Wiedeń", ("Munich", "DE"): "Monachium", ("Köln", "DE"): "Kolonia", ("Dresden", "DE"): "Drezno", ("Leipzig", "DE"): "Lipsk",
      ("Nürnberg", "DE"): "Norymberga", ("Hanover", "DE"): "Hanower", ("Hannover", "DE"): "Hanower", ("Mainz", "DE"): "Moguncja", ("Aachen", "DE"): "Akwizgran", ("Regensburg", "DE"): "Ratyzbona",
      ("Paris", "FR"): "Paryż", ("Nice", "FR"): "Nicea", ("Strasbourg", "FR"): "Strasburg", ("Marseille", "FR"): "Marsylia", ("Geneva", "CH"): "Genewa", ("Genève", "CH"): "Genewa",
      ("Zürich", "CH"): "Zurych", ("Lausanne", "CH"): "Lozanna", ("Basel", "CH"): "Bazylea", ("Bern", "CH"): "Berno", ("Luzern", "CH"): "Lucerna", ("Brussels", "BE"): "Bruksela",
      ("Antwerpen", "BE"): "Antwerpia", ("Gent", "BE"): "Gandawa", ("Brugge", "BE"): "Brugia", ("The Hague", "NL"): "Haga", ("Luxembourg", "LU"): "Luksemburg", ("London", "GB"): "Londyn",
      ("Edinburgh", "GB"): "Edynburg", ("Dublin", "IE"): "Dublin", ("Copenhagen", "DK"): "Kopenhaga", ("Stockholm", "SE"): "Sztokholm", ("Göteborg", "SE"): "Göteborg", ("Helsinki", "FI"): "Helsinki",
      ("Tallinn", "EE"): "Tallin", ("Riga", "LV"): "Ryga", ("Vilnius", "LT"): "Wilno", ("Kaunas", "LT"): "Kowno", ("Lviv", "UA"): "Lwów", ("Kyiv", "UA"): "Kijów", ("Budapest", "HU"): "Budapeszt",
      ("Bratislava", "SK"): "Bratysława", ("Košice", "SK"): "Koszyce", ("Ljubljana", "SI"): "Lublana", ("Zagreb", "HR"): "Zagrzeb", ("Belgrade", "RS"): "Belgrad", ("Bucharest", "RO"): "Bukareszt",
      ("Athens", "GR"): "Ateny", ("Thessaloníki", "GR"): "Saloniki", ("Rome", "IT"): "Rzym", ("Venice", "IT"): "Wenecja", ("Florence", "IT"): "Florencja", ("Milan", "IT"): "Mediolan",
      ("Naples", "IT"): "Neapol", ("Turin", "IT"): "Turyn", ("Genoa", "IT"): "Genua", ("Bologna", "IT"): "Bolonia", ("Pisa", "IT"): "Piza", ("Verona", "IT"): "Werona", ("Padova", "IT"): "Padwa",
      ("Lisbon", "PT"): "Lizbona", ("Madrid", "ES"): "Madryt", ("Sevilla", "ES"): "Sewilla", ("Valencia", "ES"): "Walencja", ("Istanbul", "TR"): "Stambuł", ("Jerusalem", "IL"): "Jerozolima",
      ("Marrakesh", "MA"): "Marrakesz", ("Cairo", "EG"): "Kair", ("Beijing", "CN"): "Pekin", ("Shanghai", "CN"): "Szanghaj", ("Seoul", "KR"): "Seul", ("Tokyo", "JP"): "Tokio", ("Kyoto", "JP"): "Kioto",
      ("New York City", "US"): "Nowy Jork", ("Olomouc", "CZ"): "Ołomuniec", ("Hradec Králové", "CZ"): "Hradec Králové", ("Ostrava", "CZ"): "Ostrawa", ("Pilsen", "CZ"): "Pilzno", ("Nicosia", "CY"): "Nikozja"}


def main(zrodlo: str, cel: Path) -> None:
    w = []
    for m in json.load(open(zrodlo, encoding="utf-8")).values():
        if m["countrycode"] != "PL" and m["name"].strip():
            n = PL.get((m["name"], m["countrycode"]), m["name"].strip().replace("\t", " "))
            w.append((m["countrycode"], round(float(m["latitude"]), 3), round(float(m["longitude"]), 3), n, m["population"] if int(m["population"] or 0) >= 20000 else ""))
    w.sort()
    with open(cel, "wb") as f, gzip.GzipFile(fileobj=f, mode="wb", compresslevel=9, mtime=0) as g:
        g.write("".join(f"{la}\t{lo}\t{k}\t{n}\t{p}\n" for k, la, lo, n, p in w).encode("utf-8"))
    print(len(w), "miejscowości,", cel.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main(sys.argv[1], Path(__file__).parent.parent / "katalogator" / "dane" / "swiat.tsv.gz")
