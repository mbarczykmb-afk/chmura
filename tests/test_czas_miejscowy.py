"""✈ Podróże: godziny w czasie miejscowym i vouchery bez zmyślonych danych (zgłoszenie: „czasy przelotów się nie zgadzają”)."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

UI = Path(__file__).parent.parent / "katalogator" / "ui" / "podroze"
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="brak node")


def _js(kod, tz="Europe/Warsaw"):
    poczatek = ("global.window={};const fs=require('fs'),vm=require('vm');"
                f"const w=n=>vm.runInThisContext(fs.readFileSync({json.dumps(str(UI))}+'/'+n,'utf8'));")
    w = subprocess.run(["node", "-e", poczatek + kod], capture_output=True, text=True, encoding="utf-8", timeout=60, env={**os.environ, "TZ": tz})
    assert w.returncode == 0, w.stderr
    return json.loads(w.stdout)


@pytest.mark.parametrize("tz", ["Europe/Warsaw", "Asia/Tokyo", "UTC"])
def test_lot_ma_godziny_obu_lotnisk(tz):
    w = _js("""w('czas.js');window.kraje={punkt:(a,b)=>a>49&&b>14&&b<24?'PL':null};
const lot=(s,e,a,b)=>({startTime:s,endTime:e,start:new Date(s),end:new Date(e),startCoords:a,endCoords:b}),KTW=[50.47,19.08],FNC=[32.6935,-16.7755],c=window.czas;
const tam=lot('2025-07-10T06:10:00+02:00','2025-07-10T11:05:00+02:00',KTW,FNC),nazad=lot('2025-12-19T21:40:00+01:00','2025-12-20T02:20:00+01:00',FNC,KTW);
const z=c.chwila('2025-07-10T12:10:00','Atlantic/Madeira'),g=c.chwila('2025-07-10T12:10:00+02:00','Atlantic/Madeira');
console.log(JSON.stringify({tam:[c.godz(tam),c.godz(tam,true),c.roznica(tam)],nazad:[c.godz(nazad),c.godz(nazad,true),c.roznica(nazad),c.dzien(nazad),c.dzien(nazad,true)],z:z.toISOString(),g:g.toISOString(),
  bez:c.godz({start:new Date('2025-07-10T06:10:00+09:00'),startTime:'2025-07-10T06:10:00.000+09:00',lat:0,lon:-150})}));""", tz)
    assert w["tam"] == ["06:10", "10:05", -60]                                    # czas letni w obu miejscach
    assert w["nazad"] == ["20:40", "02:20", 60, "2025-12-19", "2025-12-20"]       # zimą, z północą po drodze
    assert w["z"] == "2025-07-10T11:10:00.000Z" and w["g"] == "2025-07-10T10:10:00.000Z"   # zdjęcie z zegarka na miejscu / pełny czas bez zmian
    assert w["bez"] == "06:10"                                                    # nieznana strefa: godzina zapisana przez telefon


def test_voucher_bez_zmyslonych_danych():
    w = _js("""w('booking-parser.js');const p=window.bookingParser,f=t=>{const r=p.parseEmailText(t);return {...r,wylot:p.kiedy(r.departureDate),powrot:p.kiedy(r.returnDate)}};
const s=Object.fromEntries(p.getSampleTemplates().map(x=>[x.id,f(x.text)]));
console.log(JSON.stringify({pusty:f('Biuro Podróży ITAKA, dziękujemy za zakup.'),lot:f('Bilet lotniczy, lot rejsowy. Data wylotu: 10.05.2030'),s,
  stary:p.bezZmyslonych({seat:'14A, 14B',bookingNumber:'WZ8KL2',departureDate:new Date('2025-12-10T06:15:00Z'),returnDate:new Date('2025-12-18T10:00:00Z'),hotelName:'Mój hotel'})}));""")
    for k in ("bookingNumber", "hotelName", "flightInfo", "price", "wylot", "powrot"):
        assert w["pusty"][k] == "", k
    assert w["lot"]["wylot"] == "10.05.2030"                                      # dokument nie podał godziny, więc jej nie ma
    assert not any(w["lot"][k] for k in ("seat", "pnr", "price", "departureAirport", "arrivalAirport"))
    pak = w["s"]["przyklad_pakiet"]
    assert "06:10" in pak["wylot"] and "16:20" in pak["powrot"] and "21:50" in pak["flightInfo"]
    assert pak["bookingNumber"] == "ITK-EXA-2030-000001" and pak["hotelName"] == "Hotel Przykładowy Lizbona"
    lot = w["s"]["przyklad_lot"]
    assert lot["departureAirport"].startswith("WAW") and lot["arrivalAirport"].startswith("LIS") and "06:10" in lot["wylot"]
    assert w["s"]["przyklad_hotel"]["bookingNumber"] == "BK-000000001"
    assert w["stary"]["seat"] == w["stary"]["bookingNumber"] == "" and w["stary"]["departureDate"] is None
    assert w["stary"]["returnDate"] and w["stary"]["hotelName"] == "Mój hotel"    # prawdziwe dane zostają
