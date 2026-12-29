// Państwa na mapie podróży: im więcej wypraw, tym mocniejszy kolor; kliknięcie pokazuje tylko wyprawy z tego państwa.
// Państwo wyprawy wyznaczamy ze współrzędnych jej miejsc (granice: kraje.json, Natural Earth — domena publiczna).
"use strict";
(function () {
  const $ = (id) => document.getElementById(id);
  let poligony = null;       // [{a2, n, lx, ly, bbox, wielokaty}]
  let mapa = null, warstwa = null, liczniki = new Map(), wybrane = null, wszystkie = [];

  const nazwaPL = (a2, zapas) => { try { return new Intl.DisplayNames(['pl'], { type: 'region' }).of(a2) || zapas; } catch (e) { return zapas || a2; } };
  const wycieczek = (n) => `${n} ${n === 1 ? 'wycieczka' : (n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 12 || n % 100 > 14)) ? 'wycieczki' : 'wycieczek'}`;

  function wPierscieniu(lon, lat, pierscien) {
    let w = false;
    for (let i = 0, j = pierscien.length - 1; i < pierscien.length; j = i++) {
      const [xi, yi] = pierscien[i], [xj, yj] = pierscien[j];
      if ((yi > lat) !== (yj > lat) && lon < (xj - xi) * (lat - yi) / (yj - yi) + xi) w = !w;
    }
    return w;
  }
  function wielokaty(g) { return g.type === 'Polygon' ? [g.coordinates] : g.coordinates; }
  function przygotuj(dane) {
    poligony = dane.features.map(f => {
      const w = wielokaty(f.geometry);
      const bb = w.map(p => { const o = p[0]; let a = 180, b = 90, c = -180, d = -90; for (const [x, y] of o) { if (x < a) a = x; if (x > c) c = x; if (y < b) b = y; if (y > d) d = y; } return [a, b, c, d]; });
      return { a2: f.properties.a2, n: f.properties.n, lx: f.properties.lx, ly: f.properties.ly, bb, w, f };
    });
  }
  function krajPunktu(lat, lon) {
    if (!poligony) return null;
    for (const k of poligony) {
      for (let i = 0; i < k.w.length; i++) {
        const [a, b, c, d] = k.bb[i];
        if (lon < a || lon > c || lat < b || lat > d) continue;
        const p = k.w[i];
        if (wPierscieniu(lon, lat, p[0]) && !p.slice(1).some(o => wPierscieniu(lon, lat, o))) return k.a2;
      }
    }
    return null;
  }
  // państwa wyprawy: z miejsc (bez lotnisk), te, w których jest ≥ 12% miejsc; zawsze przynajmniej jedno
  function krajeTripu(trip) {
    if (trip._kraje) return trip._kraje;
    if (!poligony) return [];
    const m = (trip.events || []).filter(e => e.type === 'place' && e.category !== 'airport' && isFinite(e.lat) && isFinite(e.lon) && (e.lat || e.lon));
    const krok = Math.max(1, Math.floor(m.length / 80)), licz = new Map();
    let razem = 0;
    for (let i = 0; i < m.length; i += krok) {
      const a2 = krajPunktu(m[i].lat, m[i].lon); razem++;
      if (a2) licz.set(a2, (licz.get(a2) || 0) + 1);
    }
    const posort = [...licz.entries()].sort((a, b) => b[1] - a[1]);
    trip._kraje = posort.filter(([, n], i) => i === 0 || n >= razem * 0.12).map(([a2]) => a2);
    return trip._kraje;
  }

  // od żółtego do ciemnego fioletu: jasność maleje z liczbą wypraw, więc skalę widać też bez rozróżniania barw
  const barwa = (n) => n >= 8 ? '#4a148c' : n >= 4 ? '#c2185b' : n >= 2 ? '#ef6c1a' : '#f5b700';

  function przelicz() {
    liczniki = new Map();
    for (const t of wszystkie) for (const a2 of krajeTripu(t)) liczniki.set(a2, (liczniki.get(a2) || 0) + 1);
  }
  function styl(a2) {   // z bliska wypełnienie znika, żeby było widać mapę; obrys wybranego państwa zostaje
    const n = liczniki.get(a2) || 0, wyb = wybrane === a2, blisko = mapa && mapa.getZoom() >= 7;
    if (!n) return { stroke: false, fillOpacity: 0 };
    return { stroke: true, fillColor: barwa(n), fillOpacity: blisko ? 0.05 : wyb ? 0.85 : wybrane ? 0.28 : 0.68, color: barwa(n), weight: wyb ? 3 : 1, opacity: blisko && !wyb ? 0.3 : 0.9 };
  }

  function rysujMape() {
    if (!poligony || typeof L === 'undefined' || !window.catalogMap) return;
    if (!mapa) {
      mapa = window.catalogMap;
      mapa.createPane('kraje').style.zIndex = 350;   // pod znacznikami wypraw
      // własne kontury lądów pod kafelkami: mapa jest czytelna także bez internetu albo gdy dostawca podkładu odmówi
      mapa.createPane('lady').style.zIndex = 150;
      L.geoJSON({ type: 'FeatureCollection', features: poligony.map(k => k.f) }, { pane: 'lady', interactive: false, renderer: L.canvas({ pane: 'lady' }),
        style: { stroke: true, color: '#94a3b8', weight: 0.6, fillColor: '#94a3b8', fillOpacity: 0.22 } }).addTo(mapa);
      warstwa = L.geoJSON({ type: 'FeatureCollection', features: poligony.map(k => k.f) }, {
        pane: 'kraje', style: (f) => styl(f.properties.a2),
        onEachFeature: (f, sl) => {
          const a2 = f.properties.a2, jest = () => liczniki.get(a2);
          sl.on('click', () => { if (jest() && mapa.getZoom() < 7) wybierz(wybrane === a2 ? null : a2); });
          sl.on('mouseover', () => { if (jest()) sl.setStyle({ weight: 2.5 }); }); sl.on('mouseout', () => sl.setStyle(styl(a2)));
          sl.bindTooltip(() => jest() ? `${nazwaPL(a2, f.properties.n)}: ${wycieczek(jest())}` : nazwaPL(a2, f.properties.n), { sticky: true });
        }
      }).addTo(mapa);
      mapa.on('zoomend', () => warstwa.setStyle((f) => styl(f.properties.a2)));
    }
    warstwa.setStyle((f) => styl(f.properties.a2));
    listaKraje();
    const n = liczniki.size, opis = $('kraje-opis');
    if (opis) opis.textContent = n ? `${n} ${n === 1 ? 'państwo' : n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 12 || n % 100 > 14) ? 'państwa' : 'państw'}. Kliknij państwo, żeby zobaczyć tylko jego wyprawy, albo liczbę, żeby przybliżyć.` : 'W wyprawach nie ma współrzędnych miejsc';
  }
  function listaKraje() {
    const ul = $('kraje-lista'); if (!ul) return;
    const wiersze = [...liczniki.entries()].map(([a2, n]) => ({ a2, n, nazwa: nazwaPL(a2, (poligony.find(k => k.a2 === a2) || {}).n) }))
      .sort((x, y) => y.n - x.n || x.nazwa.localeCompare(y.nazwa, 'pl'));
    ul.replaceChildren(...wiersze.map(w => {
      const li = document.createElement('li'), b = document.createElement('button');
      b.type = 'button'; b.setAttribute('aria-pressed', String(wybrane === w.a2)); b.title = `${w.nazwa} — ${wycieczek(w.n)}`;
      b.innerHTML = `<span class="np-kod">${w.a2}</span><span class="np-nazwa"></span><span class="np-n">${w.n}</span>`;
      b.querySelector('.np-nazwa').textContent = w.nazwa;
      b.onclick = () => wybierz(wybrane === w.a2 ? null : w.a2);
      li.append(b); return li;
    }));
  }
  function pokazSwiat() { if (mapa) mapa.fitBounds([[-50, -150], [72, 165]], { animate: false }); }

  function wybierz(a2) {
    wybrane = a2;
    const f = $('kraje-filtr');
    if (f) {
      f.hidden = !a2;
      if (a2) { const p = poligony.find(k => k.a2 === a2); $('kraje-filtr-nazwa').textContent = `${nazwaPL(a2, p && p.n)} · ${liczniki.get(a2) || 0}`; }
    }
    if (warstwa) warstwa.setStyle((x) => styl(x.properties.a2));
    listaKraje();
    if (typeof renderCatalogGrid === 'function') renderCatalogGrid();
  }

  // wywoływane z app.js po przeliczeniu katalogu
  function po(trips) {
    if (trips !== wszystkie) { wszystkie = trips || []; if (poligony) przelicz(); }
    if (poligony) rysujMape();
  }
  // kontur największego lądu państwa w polu 100 × 100 (oś czasu: przystanek bez zdjęcia)
  const kontury = new Map();
  function sylwetka(a2) {
    if (!kontury.has(a2)) {
      const k = (poligony || []).find(x => x.a2 === a2); if (!k) return '';
      const pole = (o) => Math.abs(o.reduce((s, [x, y], i) => { const [u, v] = o[(i + 1) % o.length]; return s + x * v - u * y; }, 0));
      const o = k.w.map(p => p[0]).sort((a, b) => pole(b) - pole(a))[0], c = Math.cos(k.ly * Math.PI / 180) || 1, X = o.map(q => q[0] * c), Y = o.map(q => -q[1]);
      const [a, b, d, e] = [Math.min(...X), Math.min(...Y), Math.max(...X), Math.max(...Y)], s = 100 / Math.max(d - a, e - b);
      kontury.set(a2, 'M' + X.map((x, i) => `${(50 + (x - (a + d) / 2) * s).toFixed(1)} ${(50 + (Y[i] - (b + e) / 2) * s).toFixed(1)}`).join('L') + 'Z');
    }
    return kontury.get(a2);
  }

  window.kraje = {
    sylwetka,
    punkt: (lat, lon) => poligony ? krajPunktu(lat, lon) : undefined,
    krajeTripu, po, wybrane: () => wybrane || '',
    filtr: (trip) => !wybrane || krajeTripu(trip).includes(wybrane),
    wyczysc: () => wybierz(null)
  };

  const x = $('kraje-filtr-x'); if (x) x.onclick = () => wybierz(null);
  const b1 = $('kraje-odwiedzone'); if (b1) b1.onclick = () => pokazWyprawyNaMapie();
  const b2 = $('kraje-swiat'); if (b2) b2.onclick = pokazSwiat;

  fetch('kraje.json').then(r => r.json()).then(d => {
    przygotuj(d);
    wszystkie = null;   // wyprawy mogły się wczytać wcześniej niż granice — przelicz państwa od nowa
    if (typeof renderCatalogGrid === 'function' && typeof detectedTrips !== 'undefined' && detectedTrips.length) renderCatalogGrid();
  }).catch(() => { const o = $('kraje-opis'); if (o) o.textContent = 'Nie udało się wczytać granic państw'; });
})();
