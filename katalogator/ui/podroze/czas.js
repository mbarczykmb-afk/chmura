// Godziny w czasie miejscowym. Oś czasu Google zapisuje chwile z przesunięciem telefonu, a przeglądarka pokazuje je w strefie
// komputera, więc przylot na Maderę wypadał godzinę za późno. Tu strefa wynika z miejsca (państwo ze współrzędnych), a letni
// i zimowy czas liczy przeglądarka. Zdjęcia i ślady mają godzinę z zegarka na miejscu: do porównań zamieniamy ją na chwilę.
"use strict";
(function () {
  const PANSTWA = { AD: 'Europe/Andorra', AE: 'Asia/Dubai', AL: 'Europe/Tirane', AM: 'Asia/Yerevan', AT: 'Europe/Vienna', AZ: 'Asia/Baku', BA: 'Europe/Sarajevo', BE: 'Europe/Brussels', BG: 'Europe/Sofia', BY: 'Europe/Minsk',
    CH: 'Europe/Zurich', CN: 'Asia/Shanghai', CO: 'America/Bogota', CR: 'America/Costa_Rica', CU: 'America/Havana', CV: 'Atlantic/Cape_Verde', CY: 'Asia/Nicosia', CZ: 'Europe/Prague', DE: 'Europe/Berlin', DK: 'Europe/Copenhagen',
    DO: 'America/Santo_Domingo', EE: 'Europe/Tallinn', EG: 'Africa/Cairo', ES: 'Europe/Madrid', FI: 'Europe/Helsinki', FO: 'Atlantic/Faroe', FR: 'Europe/Paris', GB: 'Europe/London', GE: 'Asia/Tbilisi', GM: 'Africa/Banjul', GR: 'Europe/Athens',
    HK: 'Asia/Hong_Kong', HR: 'Europe/Zagreb', HU: 'Europe/Budapest', IE: 'Europe/Dublin', IL: 'Asia/Jerusalem', IN: 'Asia/Kolkata', IS: 'Atlantic/Reykjavik', IT: 'Europe/Rome', JM: 'America/Jamaica', JO: 'Asia/Amman', JP: 'Asia/Tokyo',
    KE: 'Africa/Nairobi', KH: 'Asia/Phnom_Penh', KR: 'Asia/Seoul', LA: 'Asia/Vientiane', LI: 'Europe/Vaduz', LK: 'Asia/Colombo', LT: 'Europe/Vilnius', LU: 'Europe/Luxembourg', LV: 'Europe/Riga', MA: 'Africa/Casablanca', MC: 'Europe/Monaco',
    MD: 'Europe/Chisinau', ME: 'Europe/Podgorica', MG: 'Indian/Antananarivo', MK: 'Europe/Skopje', MT: 'Europe/Malta', MU: 'Indian/Mauritius', MV: 'Indian/Maldives', MY: 'Asia/Kuala_Lumpur', NA: 'Africa/Windhoek', NL: 'Europe/Amsterdam', NO: 'Europe/Oslo',
    NP: 'Asia/Kathmandu', OM: 'Asia/Muscat', PA: 'America/Panama', PE: 'America/Lima', PH: 'Asia/Manila', PL: 'Europe/Warsaw', PT: 'Europe/Lisbon', QA: 'Asia/Qatar', RO: 'Europe/Bucharest', RS: 'Europe/Belgrade', SA: 'Asia/Riyadh', SC: 'Indian/Mahe',
    SE: 'Europe/Stockholm', SG: 'Asia/Singapore', SI: 'Europe/Ljubljana', SK: 'Europe/Bratislava', SM: 'Europe/San_Marino', SN: 'Africa/Dakar', TH: 'Asia/Bangkok', TN: 'Africa/Tunis', TR: 'Europe/Istanbul', TW: 'Asia/Taipei', TZ: 'Africa/Dar_es_Salaam',
    UA: 'Europe/Kyiv', VA: 'Europe/Vatican', VN: 'Asia/Ho_Chi_Minh', XK: 'Europe/Belgrade', ZA: 'Africa/Johannesburg' };
  // wyspy, których granice na mapie państw są zbyt grube albo mają inną strefę niż ląd: [lat od, lat do, lon od, lon do, strefa]
  const WYSPY = [[32.2, 33.3, -17.5, -16, 'Atlantic/Madeira'], [27.4, 29.6, -18.4, -13.2, 'Atlantic/Canary'], [36.6, 40, -31.5, -24.7, 'Atlantic/Azores'], [14.5, 17.5, -25.6, -22.4, 'Atlantic/Cape_Verde'],
    [38.4, 40.3, 1, 4.6, 'Europe/Madrid'], [35.7, 36.2, 14.1, 14.7, 'Europe/Malta'], [34.7, 35.8, 23.3, 26.5, 'Europe/Athens']];
  const pamiec = new Map();

  function strefa(lat, lon) {
    if (!isFinite(lat) || !isFinite(lon) || lat == null || lon == null || (!lat && !lon)) return null;
    for (const [a, b, c, d, s] of WYSPY) if (lat >= a && lat <= b && lon >= c && lon <= d) return s;
    const k = `${(+lat).toFixed(1)},${(+lon).toFixed(1)}`;
    if (pamiec.has(k)) return pamiec.get(k);
    const kraj = window.kraje && window.kraje.punkt; if (!kraj) return null;
    let a2 = kraj(+lat, +lon);
    if (a2 === undefined) return null;                                   // granice jeszcze się wczytują
    for (const r of [.15, .4]) for (let i = 0; i < 8 && !a2; i++) a2 = kraj(+lat + r * Math.sin(i * Math.PI / 4), +lon + r * Math.cos(i * Math.PI / 4));   // lotnisko nad morzem
    const s = PANSTWA[a2] || null; pamiec.set(k, s); return s;
  }
  const wzorce = new Map();
  function skladowe(d, s) {
    if (!wzorce.has(s)) wzorce.set(s, new Intl.DateTimeFormat('en-GB', { timeZone: s, hourCycle: 'h23', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit' }));
    return Object.fromEntries(wzorce.get(s).formatToParts(d).map(p => [p.type, p.value]));
  }
  const dobra = (d) => d instanceof Date && !isNaN(d);
  const naZegarze = (d, s) => { const p = skladowe(d, s); return Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute, p.second); };
  // koniec odcinka (lot, przejazd) ma własne położenie, a więc i strefę
  const wsp = (e, koniec) => {
    const c = koniec ? e.endCoords : e.startCoords; if (Array.isArray(c)) return c;
    const [la, lo] = koniec ? [e.endLat, e.endLon] : [e.startLat, e.startLon]; if (la || lo) return [la, lo];
    return [e.lat, e.lon];
  };
  const strefaZdarzenia = (e, koniec = false) => strefa(...wsp(e, koniec));

  window.czas = {
    strefa, strefaZdarzenia,
    /** „HH:MM” na zegarze w tym miejscu; gdy strefy nie znamy — godzina tak, jak zapisał ją telefon. */
    godz(e, koniec = false) {
      const d = koniec ? e.end : e.start; if (!dobra(d)) return '';
      const s = strefaZdarzenia(e, koniec); if (s) { const p = skladowe(d, s); return `${p.hour}:${p.minute}`; }
      const t = /T(\d\d:\d\d).*[+-]\d\d:?\d\d$/.exec(String((koniec ? e.endTime : e.startTime) || ''));
      return t ? t[1] : d.toLocaleTimeString('pl-PL', { hour: '2-digit', minute: '2-digit' });
    },
    /** Dzień „RRRR-MM-DD” na zegarze w tym miejscu. */
    dzien(e, koniec = false) {
      const d = koniec ? e.end : e.start, s = strefaZdarzenia(e, koniec); if (!dobra(d)) return '';
      if (!s) return d.toLocaleDateString('sv'); const p = skladowe(d, s); return `${p.year}-${p.month}-${p.day}`;
    },
    /** O ile minut zegar u celu różni się od zegara na starcie. */
    roznica(e) {
      const a = strefaZdarzenia(e), b = strefaZdarzenia(e, true), d = e.end || e.start;
      return a && b && dobra(d) ? Math.round((naZegarze(d, b) - naZegarze(d, a)) / 60000) : 0;
    },
    /** Data z napisu; zapamiętuje, że bez podanej strefy to godzina z zegarka na miejscu (zdjęcia, ślady). */
    data(t) {
      const d = new Date(t);
      d.zegarkowa = t instanceof Date ? !!t.zegarkowa : typeof t === 'string' && t.length > 10 && !/(Z|[+-]\d\d:?\d\d)$/.test(t);
      return d;
    },
    /** Prawdziwa chwila dla godziny z zegarka w danej strefie. */
    chwila(t, s) {
      const d = this.data(t); if (!s || !dobra(d) || !d.zegarkowa) return d;
      const cel = Date.UTC(d.getFullYear(), d.getMonth(), d.getDate(), d.getHours(), d.getMinutes(), d.getSeconds());
      let w = new Date(cel); for (let i = 0; i < 2; i++) w = new Date(+w + cel - naZegarze(w, s));
      return w;
    },
  };
})();
