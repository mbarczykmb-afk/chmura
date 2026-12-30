// Dzień wyprawy jako prawdziwa oś: godzina, miejsce, przejazd, ślad i zdjęcia w kolejności, w jakiej się działy.
"use strict";
(function () {
  const RODZAJE = { peak: 'szczyt', food: 'jedzenie', lodging: 'nocleg', airport: 'lotnisko', home: 'dom' };
  const el = (tag, klasa, tekst) => { const e = document.createElement(tag); if (klasa) e.className = klasa; if (tekst != null) e.textContent = tekst; return e; };
  const liczba = (x, m = 1) => x.toLocaleString('pl-PL', { maximumFractionDigits: x < 10 ? m : 0 });
  const godz = (d) => d instanceof Date && !isNaN(d) ? d.toLocaleTimeString('pl-PL', { hour: '2-digit', minute: '2-digit' }) : '';
  const trwalo = (ms) => { const m = Math.round(ms / 60000); return m < 1 ? '' : m < 60 ? `${m} min` : `${Math.floor(m / 60)} h${m % 60 ? ` ${m % 60} min` : ''}`; };
  const bylo = (d) => d instanceof Date && !isNaN(d) ? +d : 0;

  // wylot i przylot według zegarów na obu lotniskach, a czas lotu z prawdziwych chwil
  function lot(a) {
    if (!a.end || !(a.end > a.start)) return '';
    const r = czas.roznica(a), m = Math.abs(r), inny = czas.dzien(a, true) !== czas.dzien(a);
    return [`przylot ${czas.godz(a, true)}${inny ? ' następnego dnia' : ''}`, `w powietrzu ok. ${trwalo(a.end - a.start)}`,
      r ? `na miejscu ${m % 60 ? `${Math.floor(m / 60)} h ${m % 60} min` : `${m / 60} h`} ${r < 0 ? 'wcześniej' : 'później'}` : ''].filter(Boolean).join(', ');
  }
  function przejazd(a) {
    const t = String(a.activityType || ''), km = (a.distanceMeters || 0) / 1000;
    const jak = t.includes('FLY') ? 'Lot' : /TRAIN|SUBWAY|TRAM/.test(t) ? 'Pociągiem' : t.includes('BUS') ? 'Autobusem' : t.includes('FERRY') ? 'Promem' : /CYCL/.test(t) ? 'Rowerem' : /WALK|HIK|FOOT|RUN/.test(t) ? 'Pieszo' : /VEHICLE|CAR/.test(t) ? 'Autem' : '';
    if (!jak || km < (jak === 'Pieszo' ? 0.5 : 1.5)) return null;
    return { rodzaj: 'droga', od: a.start, zegar: czas.godz(a), tekst: `${jak} ${liczba(km)} km`, ile: jak === 'Lot' ? lot(a) : a.end ? trwalo(a.end - a.start) : '', lot: jak === 'Lot' };
  }

  // ta sama wizyta bywa w eksporcie Google zapisana dwa razy, a krótkie zjazdy na trasie dzielą jeden pobyt na części
  function miejsca(day) {
    const w = [];
    for (const p of day.events.filter(e => e.type === 'place').sort((a, b) => bylo(a.start) - bylo(b.start))) {
      const o = w[w.length - 1];
      if (o && o.nazwa === p.name && bylo(p.start) - bylo(o.do || o.od) < 30 * 60000) { if (bylo(p.end) > bylo(o.do)) { o.do = p.end; o.zegarDo = czas.godz(p, true); o.dzienDo = czas.dzien(p, true); } continue; }
      w.push({ rodzaj: 'miejsce', od: p.start, do: p.end, zegar: czas.godz(p), zegarDo: czas.godz(p, true), dzienOd: czas.dzien(p), dzienDo: czas.dzien(p, true), strefa: czas.strefaZdarzenia(p), nazwa: p.name, kat: p.category, m: p.elevation || p.ele, foto: [] });
    }
    return w;
  }

  function zdjecia(lista) {
    const o = el('div', 'dz-foto'), ile = lista.length > 6 ? 5 : lista.length, krok = lista.length / ile;
    for (let i = 0; i < ile; i++) {
      const z = lista[Math.floor(i * krok)], b = el('button'), im = new Image();
      b.type = 'button'; b.title = 'Powiększ'; im.alt = z.name || 'Zdjęcie'; im.loading = 'lazy'; im.src = z.url || z.thumbnailUrl; b.append(im);
      if (i === ile - 1 && lista.length > ile) b.append(el('span', '', `+${lista.length - ile}`));
      b.addEventListener('click', () => window.photoMatcher.openLightbox(z.id)); o.append(b);
    }
    return o;
  }

  function wiersz(x) {
    const li = el('li', `dz-${x.rodzaj}${x.kat ? ' dz-' + x.kat : ''}`), t = el('time', '', x.rodzaj === 'droga' && !x.lot ? '' : x.zegar ?? godz(x.od)), c = el('div');
    if (x.rodzaj === 'droga') c.append(el('span', '', x.tekst), x.ile ? el('small', '', x.ile) : '');
    else if (x.rodzaj === 'slad') {
      const s = x.slad, f = [`${liczba(+s.distanceKm || 0)} km`, s.elevationGainM ? `${Math.round(s.elevationGainM)} m w górę` : '', s.durationMin ? trwalo(s.durationMin * 60000) : ''].filter(Boolean).join(', ');
      c.append(el('b', '', s.name || 'Aktywność'), el('small', '', f));
      if ((s.polyline || []).length) { const b = el('button', 'btn-focus-gps-track dz-guzik', 'Pokaż ślad'); b.type = 'button'; b.dataset.day = x.dzien; b.dataset.trackIndex = x.nr; c.append(b); }
    } else {
      const nastepny = x.do && x.od && x.dzienDo !== x.dzienOd, opis = [RODZAJE[x.kat], x.m ? `${Math.round(x.m)} m n.p.m.` : '', nastepny ? `do ${x.zegarDo} następnego dnia` : x.do && x.od ? trwalo(x.do - x.od) : ''].filter(Boolean).join(', ');
      c.append(el('b', '', x.nazwa || 'Zdjęcia'), opis ? el('small', '', opis) : '');
    }
    if (x.foto && x.foto.length) c.append(zdjecia(x.foto));
    li.append(t, c); return li;
  }

  window.kartaDnia = (trip, day, numer, fotki, rezerwacje) => {
    const karta = el('article', 'day-itinerary-card dz-karta'), gora = el('header'), d = new Date(day.date), lista = miejsca(day), os = el('ol', 'dz-os');
    karta.dataset.day = numer;
    const h = el('h4', '', d.toLocaleDateString('pl-PL', { weekday: 'long', day: 'numeric', month: 'long' })); h.style.textTransform = 'none'; h.textContent = h.textContent[0].toUpperCase() + h.textContent.slice(1);
    const suma = (re) => day.events.filter(e => e.type === 'activity' && re.test(e.activityType || '')).reduce((s, e) => s + (e.distanceMeters || 0) / 1000, 0);
    const pieszo = Math.max(suma(/WALK|HIK|FOOT|RUN/), +day.walkDistanceKm || 0), autem = suma(/VEHICLE|CAR/);
    const opis = [`Dzień ${numer}`, pieszo >= 0.1 && `${liczba(pieszo)} km pieszo`, autem >= 1 && `${liczba(autem)} km autem`, fotki.length && window.zdjecSlownie(fotki.length)].filter(Boolean).join(', ');
    const tyt = el('div'); tyt.append(h, el('p', '', opis));
    const b = el('button', 'btn-focus-day dz-guzik', 'Pokaż na mapie'); b.type = 'button'; b.dataset.day = numer; gora.append(tyt, b);

    // zdjęcie trafia do miejsca, w którym wtedy byłeś; sprzed pierwszego miejsca: na początek dnia
    const poczatek = { rodzaj: 'miejsce', nazwa: '', foto: [], od: null };
    // zdjęcie ma godzinę z zegarka na miejscu; w dniu przelotu bierzemy strefę miejsca, które wtedy pasuje
    const strefyDnia = [...new Set(lista.map(x => x.strefa).filter(Boolean))], film = (z) => /\.(mp4|mov|m4v|3gp|avi|mpe?g|wmv|mts)$/i.test(z.name || z.filename || '');
    const chwilaZdjecia = (z) => {
      if (film(z)) return +new Date(z.timestamp);              // film ma już czas przeliczony przez komputer
      const s = czas.strefa(z.lat, z.lon) || strefyDnia.find(s => { const t = +czas.chwila(z.timestamp, s); return lista.some(x => x.strefa === s && bylo(x.od) <= t && t <= bylo(x.do || x.od)); }) || strefyDnia[strefyDnia.length - 1];
      return +czas.chwila(z.timestamp, s);
    };
    for (const z of [...fotki].sort((x, y) => new Date(x.timestamp) - new Date(y.timestamp))) {
      const kiedy = chwilaZdjecia(z), m = [...lista].reverse().find(x => bylo(x.od) <= kiedy) || (lista.length ? lista[0] : poczatek); m.foto.push(z);
    }
    const pocz = (s) => { const p = (s.polyline || [])[0]; return p ? czas.strefa(p.lat ?? p[0], p.lon ?? p[1]) : strefyDnia[strefyDnia.length - 1]; };
    const start = (s) => s.start ? czas.chwila(s.start, pocz(s)) : null, zegarSladu = (s) => { const d = s.start ? czas.data(s.start) : null; return !d ? '' : d.zegarkowa ? godz(d) : czas.godz({ start: d, lat: (s.polyline || [{}])[0]?.lat, lon: (s.polyline || [{}])[0]?.lon }); };
    const wiersze = [...lista, ...day.events.filter(e => e.type === 'activity').map(przejazd).filter(Boolean), ...(day.mountainTracks || []).map((s, nr) => ({ rodzaj: 'slad', slad: s, nr, dzien: numer, od: start(s), zegar: zegarSladu(s) }))]
      .sort((x, y) => (bylo(x.od) || Infinity) - (bylo(y.od) || Infinity));
    if (poczatek.foto.length) wiersze.unshift(poczatek);
    for (const r of rezerwacje) { const li = el('li', 'dz-rez'), c = el('div'); c.append(el('b', '', r.title), r.bookingNumber ? el('small', '', `nr ${r.bookingNumber}`) : ''); li.append(el('time'), c); os.append(li); }
    os.append(...wiersze.map(wiersz));
    if (!os.children.length) os.append(el('li', 'dz-pusty', 'Z tego dnia nie ma zapisanych miejsc.'));
    karta.append(gora);
    const mapka = window.mapkaDnia && window.mapkaDnia(day, fotki);
    if (mapka) { const m = el('button', 'dz-mapka'); m.type = 'button'; m.setAttribute('aria-label', `Mapa: dzień ${numer}. Otwórz na całym ekranie`); m.append(mapka, el('span', 'dz-mapka-znak', 'Powiększ')); karta.append(m); }
    karta.append(os); return karta;
  };
})();
