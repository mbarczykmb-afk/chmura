// Oś czasu wypraw jako szlak: kolejne przystanki ze zdjęciem, nad nimi linia, która wspina się tym wyżej, im dłuższy był wyjazd.
// Pasek lat u góry pokazuje całość (kreski = wyjazdy w ciągu roku) i przenosi do wybranego roku. Filtry pokazują tylko pasujące wyprawy.
"use strict";
(function () {
  const DZIEN = 86400000, KROK = 188, ROK = 116, WYS = 76, DOL = 62;   // przystanek, znacznik roku, wysokość linii i jej podstawa
  const MSC = ['sty', 'lut', 'mar', 'kwi', 'maj', 'cze', 'lip', 'sie', 'wrz', 'paź', 'lis', 'gru'];
  const $ = (id) => document.getElementById(id), p = $('os-czasu-przew');
  let dane = null, pozycje = new Map(), podpis = '', obserwator = null;

  const el = (tag, klasa, tekst) => { const e = document.createElement(tag); if (klasa) e.className = klasa; if (tekst != null) e.textContent = tekst; return e; };
  const krotki = (t) => String(t || '').replace(/\s*\([^()]*\d{4}\)\s*$/, '').trim() || 'Wyprawa';
  const kon = (t) => t.endDate instanceof Date && !isNaN(t.endDate) ? t.endDate : t.startDate;
  const dni = (t) => Math.max(1, Math.round((kon(t) - t.startDate) / DZIEN) + 1);
  const wypraw = (n) => `${n} ${n === 1 ? 'wyprawa' : n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 12 || n % 100 > 14) ? 'wyprawy' : 'wypraw'}`;
  const kraj = (t) => (window.kraje && window.kraje.krajeTripu ? window.kraje.krajeTripu(t)[0] : '') || '';
  const okres = (t) => {
    const a = t.startDate, b = kon(t), m = (d) => MSC[d.getMonth()];
    if (dni(t) === 1) return `${a.getDate()} ${m(a)}`;
    return a.getMonth() === b.getMonth() ? `${a.getDate()}–${b.getDate()} ${m(a)}` : `${a.getDate()} ${m(a)} – ${b.getDate()} ${m(b)}`;
  };
  const barwa = (a2) => { let h = 0; for (const c of a2 || 'x') h = h * 31 + c.charCodeAt(0); return `oklch(62% .15 ${(h * 47) % 360})`; };

  // zdjęcie przystanku: z biblioteki (app.js: policzZdjecia), a gdy go nie ma, zapisane w wyprawie; wczytywane, gdy przystanek jest widoczny
  function wstawZdjecie(ramka, t) {
    const f = t.coverPhoto || (t.photos || [])[0], kolejka = [t._okladka, f && (typeof f === 'string' ? f : f.thumbnailUrl || f.url)].filter(Boolean);
    const nast = () => { const u = kolejka.shift(); if (!u) { const m = window.mapkaWyprawy && window.mapkaWyprawy(t, 168, 118); if (m) ramka.replaceChildren(m); return; } const i = new Image(); i.alt = ''; i.draggable = false; i.onload = () => ramka.append(i); i.onerror = nast; i.src = u; };
    nast();
  }

  function przystanek(t, otworz) {
    const b = el('button', 'os-stop'), k = kraj(t), foto = el('span', 'os-foto');
    b.type = 'button'; b.style.setProperty('--kolor', barwa(k)); b.title = `${krotki(t.title)}, ${t.startDate.toLocaleDateString('pl-PL')}`;
    const s = window.kraje && window.kraje.sylwetka ? window.kraje.sylwetka(k) : '';
    foto.innerHTML = `<svg viewBox="0 0 100 100" aria-hidden="true"><path d="${s || 'M4 86 34 34l17 27 14-20 31 45Z'}"/></svg>`;   // bez kraju: góry
    b.append(foto, el('b', '', krotki(t.title)), el('span', 'os-kiedy', okres(t)), el('span', 'os-ile', dni(t) === 1 ? '1 dzień' : `${dni(t)} dni`));
    b.addEventListener('click', () => { if (!p._przeciagnieto) otworz(dane.wszystkie.indexOf(t)); });
    b._trip = t;
    return b;
  }

  function pasekLat(lista, widz) {
    const lata = $('os-czasu-lata'), od = lista[0].startDate.getFullYear(), doo = lista[lista.length - 1].startDate.getFullYear();
    lata.replaceChildren();
    for (let r = od; r <= doo; r++) {
      const l = lista.filter(t => t.startDate.getFullYear() === r), b = el('button', 'os-rok'), os = el('span', 'os-kreski');
      b.type = 'button'; b.dataset.rok = r; b.disabled = !l.some(t => widz.has(t)); b.title = `${r}: ${wypraw(l.length)}`;
      const pocz = new Date(r, 0, 1), dlug = new Date(r + 1, 0, 1) - pocz;
      for (const t of l) {
        const i = el('i', widz.has(t) ? '' : 'poza'); i.style.left = `${(t.startDate - pocz) / dlug * 100}%`; i.style.width = `max(3px, ${dni(t) * DZIEN / dlug * 100}%)`;
        i.style.background = barwa(kraj(t)); os.append(i);
      }
      b.append(el('b', '', r), os); b.addEventListener('click', () => doRoku(r)); lata.append(b);
    }
  }

  function rysuj(wszystkie, widoczne, otworz) {
    dane = { wszystkie: wszystkie || [], widoczne: widoczne || [], otworz };
    const sekcja = $('os-czasu'), tor = $('os-czasu-tor'); if (!sekcja || !tor) return;
    const jest = (t) => t.startDate instanceof Date && !isNaN(t.startDate), poKolei = (a, b) => a.startDate - b.startDate;
    const wsz = dane.wszystkie.filter(jest).sort(poKolei), widz = new Set(dane.widoczne), lista = wsz.filter(t => widz.has(t));
    sekcja.hidden = !wsz.length; if (!wsz.length) return;
    pasekLat(wsz, widz);
    $('os-czasu-opis').textContent = lista.length === wsz.length ? `${wypraw(wsz.length)} od ${wsz[0].startDate.getFullYear()} roku. Im wyżej biegnie szlak, tym dłuższy wyjazd.` : `Pasuje ${wypraw(lista.length)} z ${wsz.length}.`;

    pozycje = new Map(); tor.replaceChildren();
    if (obserwator) obserwator.disconnect();
    obserwator = new IntersectionObserver((w) => w.forEach(x => { if (x.isIntersecting) { obserwator.unobserve(x.target); wstawZdjecie(x.target.querySelector('.os-foto'), x.target._trip); } }), { root: p, rootMargin: '0px 400px' });
    let x = 0, rok = null; const punkty = [[0, DOL]], naj = Math.log(1 + Math.max(7, ...lista.map(dni)));
    const wezly = [];
    for (const t of lista) {
      const r = t.startDate.getFullYear();
      if (r !== rok) { rok = r; pozycje.set(r, x); const z = el('div', 'os-znak', r); z.style.left = `${x}px`; tor.append(z); punkty.push([x + ROK / 2, DOL]); x += ROK; }
      const y = DOL - Math.log(1 + dni(t)) / naj * (DOL - 12), sx = x + (KROK - 20) / 2, b = przystanek(t, otworz);
      b.style.left = `${x}px`; tor.append(b); obserwator.observe(b);
      punkty.push([sx, y]); wezly.push([sx, y, barwa(kraj(t))]); x += KROK;
    }
    punkty.push([x, DOL]);
    // łagodna linia przez wszystkie przystanki: styczne poziome, więc nigdy nie przestrzeliwuje szczytu
    let d = `M${punkty[0].join(' ')}`;
    for (let i = 1; i < punkty.length; i++) { const [ax, ay] = punkty[i - 1], [bx, by] = punkty[i], m = (ax + bx) / 2; d += `C${m} ${ay} ${m} ${by} ${bx} ${by}`; }
    const svg = `<svg class="os-szlak" width="${x}" height="${WYS}" aria-hidden="true"><path class="os-stok" d="${d}V${WYS}H0Z"/><path class="os-linia" d="${d}"/>${wezly.map(([a, b, k]) => `<circle cx="${a}" cy="${b}" r="6" style="fill:${k}"/>`).join('')}</svg>`;
    tor.insertAdjacentHTML('afterbegin', svg); tor.style.width = `${x}px`;
    const nowy = `${lista.length}|${lista.length ? lista[lista.length - 1].id : ''}`;
    if (nowy !== podpis) { podpis = nowy; p.scrollLeft = p.scrollWidth; }   // na starcie i po zmianie filtru: najnowsze
    zaznaczRok();
  }

  const doRoku = (r) => p.scrollTo({ left: pozycje.get(r) || 0, behavior: 'smooth' });
  function zaznaczRok() {
    const s = p.scrollLeft + p.clientWidth, od = p.scrollLeft + ROK, wid = [...pozycje.entries()].filter(([, x], i, l) => x < s - KROK / 2 && (i + 1 < l.length ? l[i + 1][1] : Infinity) > od).map(([r]) => r);
    document.querySelectorAll('#os-czasu-lata .os-rok').forEach(b => b.classList.toggle('os-widac', wid.includes(+b.dataset.rok)));
    $('os-czasu-lewo').disabled = p.scrollLeft < 4; $('os-czasu-prawo').disabled = s > p.scrollWidth - 4;
  }

  if (p) {
    const przesun = (k) => p.scrollBy({ left: k * Math.max(KROK, p.clientWidth - KROK), behavior: 'smooth' });
    $('os-czasu-lewo').onclick = () => przesun(-1); $('os-czasu-prawo').onclick = () => przesun(1);
    p.addEventListener('scroll', zaznaczRok, { passive: true });
    let start = null, bylo = 0;   // przeciąganie myszą (sekcja bywa ukryta, więc szerokość pilnuje ResizeObserver)
    p.addEventListener('pointerdown', (e) => { if (e.button === 0 && e.pointerType === 'mouse') start = { x: e.clientX, l: p.scrollLeft }; });
    window.addEventListener('pointermove', (e) => {
      if (!start) return;
      const dx = e.clientX - start.x; if (Math.abs(dx) > 4) { p._przeciagnieto = true; p.classList.add('np-chwyt'); }
      if (p._przeciagnieto) p.scrollLeft = start.l - dx;
    });
    window.addEventListener('pointerup', () => { start = null; p.classList.remove('np-chwyt'); setTimeout(() => { p._przeciagnieto = false; }, 0); });
    new ResizeObserver(() => { if (!bylo && p.clientWidth) p.scrollLeft = p.scrollWidth; bylo = p.clientWidth; if (dane && bylo) zaznaczRok(); }).observe(p);
  }
  window.osCzasu = { rysuj, odswiez: () => dane && rysuj(dane.wszystkie, dane.widoczne, dane.otworz) };
})();
