// 🥾 Wycieczki: trasa w okolicy na spacer, bieg albo rower, rysowanie własnej i wysyłka na zegarek Garmin.
// Ta sama strona w programie, na iPadzie i w aplikacji na telefonie. Trasy liczy komputer (trasy.py); opis danych jest tam.
"use strict";
const $ = i => document.getElementById(i), P = new URLSearchParams(location.search);
const pamiec = {daj(k, d) { try { const x = localStorage.getItem("kat_trasy_" + k); return x === null ? d : JSON.parse(x); } catch (e) { return d; } },
  zapisz(k, v) { try { localStorage.setItem("kat_trasy_" + k, JSON.stringify(v)); } catch (e) { /* prywatne okno */ } }};
const T = P.get("t") || (() => { try { return localStorage.getItem("katalogator_galeria_t") || ""; } catch (e) { return ""; } })();
history.replaceState(null, "", location.pathname + (P.get("ipad") ? "?ipad=1" : ""));   // klucz nie zostaje w adresie
const APKA = /KatalogatorApka\/(\d+)\.(\d+)/.exec(navigator.userAgent), APKA_GPS = !!APKA && (+APKA[1] > 1 || +APKA[2] >= 3);   // GPS i wysyłka tras od 1.3.0
const DOTYK = matchMedia("(pointer:coarse)").matches;

// ---------- drobiazgi ----------
function el(tag, wl = {}, ...dz) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(wl)) if (v === undefined) continue; else if (k === "style" || k === "role" || k.startsWith("aria-")) e.setAttribute(k, v); else e[k] = v;
  e.append(...dz.flat().filter(x => x !== null && x !== undefined && x !== false)); return e;
}
const IK = {
  gps: '<circle cx="12" cy="12" r="7"/><circle cx="12" cy="12" r="2.5"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3"/>',
  spacer: '<circle cx="13" cy="4" r="2"/><path d="m8 21 3-7 3 3 1 4"/><path d="M11 14l1-6-4 2-1 4"/><path d="m12 8 3 3 3 1"/>',
  wedrowka: '<circle cx="12" cy="4" r="2"/><path d="m8 21 2-7 3 3v4"/><path d="m10 14 1-6 3 3h4"/><path d="M8 7.5 6.5 13l2 .5"/><path d="M18 9v12"/>',
  bieg: '<circle cx="15" cy="4" r="2"/><path d="m4 17 4 .5 2.5-4"/><path d="m16 21-1.5-5-4-3 2.5-6-4 .5L7 11"/><path d="m13 7 2.5 4H19"/>',
  trail: '<path d="m2 20 6-11 4 6 3-4 7 9Z"/><circle cx="17" cy="5" r="2"/>',
  gravel: '<circle cx="5.5" cy="17" r="3.5"/><circle cx="18.5" cy="17" r="3.5"/><path d="M5.5 17 9 9h7l2.5 8M9 9l3.5 8L16 9M8 6.5h3M16 9l-.5-3H18"/>',
  szosa: '<circle cx="5.5" cy="17" r="3.5"/><circle cx="18.5" cy="17" r="3.5"/><path d="m5.5 17 4-7 5 7 2-7h-7M8 8h3M18.5 17l-3-11h3.5a1.5 1.5 0 0 1 0 3"/>',
  mtb: '<circle cx="5.5" cy="18" r="3"/><circle cx="18.5" cy="18" r="3"/><path d="m5.5 18 3.5-6h6l3.5 6M9 12l3 6 3-6M8 10h3M15 12l-1-3h3"/><path d="m3 7 4-4 3 3 3-4 4 4"/>',
  cofnij: '<path d="M3 7v6h6"/><path d="M21 17a9 9 0 0 0-15-6.700L3 13"/>', ponow: '<path d="M21 7v6h-6"/><path d="M3 17a9 9 0 0 1 15-6.700L21 13"/>',
  odwroc: '<path d="m7 21-4-4 4-4"/><path d="M3 17h18"/><path d="m17 3 4 4-4 4"/><path d="M21 7H3"/>', petla: '<path d="M12 4a8 8 0 1 1-7.4 5"/><path d="M4 3v6h6"/>',
  powrot: '<path d="M9 14 4 9l5-5"/><path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H11"/>', prosto: '<circle cx="5" cy="19" r="2"/><circle cx="19" cy="5" r="2"/><path d="M6.5 17.5l11-11" stroke-dasharray="3 3"/>',
  kosz: '<path d="M3 6h18M8 6V4h8v2M19 6l-1 14H6L5 6M10 11v5M14 11v5"/>', zamknij: '<path d="M18 6 6 18M6 6l12 12"/>', wroc: '<path d="m15 18-6-6 6-6"/>',
  zegarek: '<circle cx="12" cy="12" r="6"/><path d="M12 10v2l1 1M9 6.5 9.5 2h5L15 6.5M9 17.5l.5 4.5h5l.5-4.5"/>',
};
const ik = n => { const s = el("span", {style: "display:contents"}); s.innerHTML = `<svg class="ik" viewBox="0 0 24 24" aria-hidden="true">${IK[n]}</svg>`; return s; };
const adres = (s, p = {}) => "/api/trasy" + s + "?" + new URLSearchParams({...p, t: T});
async function api(s, p = {}, tresc) {
  let r; try { r = await fetch(adres(s, p), tresc ? {method: "POST", headers: {"Content-Type": "application/json", "X-Token": T}, body: JSON.stringify(tresc)} : {headers: {"X-Token": T}}); }
  catch (e) { throw new Error("Brak połączenia z programem na komputerze."); }
  const j = await r.json().catch(() => ({blad: "Ten Katalogator nie ma jeszcze Wycieczek. Zaktualizuj go na komputerze do wersji 1.79.0."}));
  if (!r.ok || j.blad) throw new Error(j.blad || r.statusText); return j;
}
const liczba = (x, m = 1) => x.toLocaleString("pl-PL", {minimumFractionDigits: 0, maximumFractionDigits: m});
const km = m => m < 995 ? [String(Math.round(m / 10) * 10), "m"] : [liczba(m / 1000, m < 99500 ? 1 : 0), "km"];
const czasS = s => { const m = Math.round(s / 60); return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, "0")} min`; };
let zegarDymku; function dymek(t) { $("dymek").textContent = t; $("dymek").hidden = false; clearTimeout(zegarDymku); zegarDymku = setTimeout(() => { $("dymek").hidden = true; }, 6000); }
function rada(t, trwa = false) { $("rada").hidden = !t; $("rada").replaceChildren(...[trwa && el("i", {className: "kreci"}), el("span", {textContent: t || ""})].filter(Boolean)); }

// ---------- stan ----------
const st = {d: null, karta: "szukaj", start: pamiec.daj("start", null), akt: pamiec.daj("akt", "spacer"), km: pamiec.daj("km", {}), powrot: false, gorki: "", wariant: 0, propozycje: [], ktora: -1,
  t: null /* otwarta trasa: {id, nazwa, akt, punkty, odcinki, prosto} */, p: null /* jej profil */, cofnij: [], ponow: [], prosto: false, zapisana: true, tempo: pamiec.daj("tempo", {})};
const A = () => st.d.aktywnosci[st.akt];
const dlugosc = () => Math.min(A().do, Math.max(A().od, st.km[st.akt] || A().km));

// ---------- mapa ----------
const mapa = L.map("mapa", {zoomControl: false, maxZoom: 19}).setView([52.1, 19.4], 6);
L.control.zoom({position: "bottomright", zoomInTitle: "Przybliż", zoomOutTitle: "Oddal"}).addTo(mapa);
const osm = "© OpenStreetMap", podklady = {
  "Mapa": L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {maxZoom: 19, attribution: osm, className: "kafle-osm"}),
  "Góry i szlaki": L.tileLayer("https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png", {maxZoom: 19, maxNativeZoom: 17, attribution: osm + ", SRTM © OpenTopoMap (CC-BY-SA)", className: "kafle-osm"}),
  "Satelita": L.satelita()};
(podklady[pamiec.daj("podklad", "Mapa")] || podklady.Mapa).addTo(mapa);
L.control.layers(podklady, null, {position: "topright"}).addTo(mapa); mapa.on("baselayerchange", e => pamiec.zapisz("podklad", e.name));
const wInne = L.layerGroup().addTo(mapa), wTrasa = L.layerGroup().addTo(mapa), wPunkty = L.layerGroup().addTo(mapa), wJa = L.layerGroup().addTo(mapa);
const ikonka = (k, r, tekst = "") => L.divIcon({className: k, html: tekst, iconSize: Array.isArray(r) ? r : [r, r]});
const linia = t => t.odcinki.flatMap((o, i) => i ? o.slice(1) : o), polozenia = t => linia(t).map(q => [q[0], q[1]]);
new ResizeObserver(() => mapa.invalidateSize({pan: false})).observe($("mapa"));

const dopasujMape = g => { const waska = innerWidth <= 820; mapa.fitBounds(g, {paddingTopLeft: [26, waska ? 20 : 76], paddingBottomRight: [waska ? 26 : 60, waska ? 74 : 26]}); };   // trasa nie chowa się pod przyciskami
function pokazStart() {
  wJa.clearLayers(); if (st.gps) { L.circle([st.gps.lat, st.gps.lon], {radius: Math.min(st.gps.dokl || 0, 2000), color: "#2563eb", weight: 1, fillOpacity: .1, interactive: false}).addTo(wJa); L.marker([st.gps.lat, st.gps.lon], {icon: ikonka("tu-jestem", 18), interactive: false, zIndexOffset: -200}).addTo(wJa); }
  if (st.start && !st.t && st.karta === "szukaj") { const m = L.marker([st.start.lat, st.start.lon], {icon: ikonka("pkt start", 24), draggable: true, title: "Start. Przeciągnij, żeby zmienić."}).addTo(wJa); m.on("dragend", () => ustawStart(m.getLatLng().lat, m.getLatLng().lng, "Miejsce z mapy")); }
}
function ustawStart(lat, lon, nazwa, pokaz = false) {
  st.start = {lat, lon, nazwa}; pamiec.zapisz("start", st.start); czyscPropozycje(); pokazStart(); if (pokaz) mapa.setView([lat, lon], Math.max(mapa.getZoom(), 14)); rysuj();
}
function czyscPropozycje() { st.propozycje = []; st.ktora = -1; st.wariant = 0; if (st.karta === "szukaj") { st.t = null; st.p = null; } wInne.clearLayers(); rysujTrase(); }

// ---------- położenie ----------
// Przeglądarka podaje GPS tylko w programie na komputerze i po https. Aplikacja na telefonie pyta Androida sama i oddaje wynik tutaj.
window.katGps = d => { if (gpsCzeka) { const f = gpsCzeka; gpsCzeka = null; f(d); } };
let gpsCzeka = null;
function gps() {
  return new Promise((ok, zle) => {
    if (APKA_GPS) {
      gpsCzeka = d => d.blad ? zle(new Error(d.blad)) : ok(d); location.href = "katalogator://gps";
      setTimeout(() => { if (gpsCzeka) { gpsCzeka = null; zle(new Error("Nie udało się ustalić położenia. Wyjdź na otwartą przestrzeń albo wskaż start na mapie.")); } }, 45000); return;
    }
    if (APKA) return zle(new Error("Wykrywanie położenia wymaga aplikacji Katalogator 1.3.0 lub nowszej. Możesz też dotknąć mapy w miejscu startu."));
    if (!window.isSecureContext || !navigator.geolocation) return zle(new Error("Ta przeglądarka nie udostępnia tu położenia. Dotknij mapy w miejscu startu albo wpisz adres."));
    navigator.geolocation.getCurrentPosition(p => ok({lat: p.coords.latitude, lon: p.coords.longitude, dokl: p.coords.accuracy}),
      e => zle(new Error(e.code === 1 ? "Położenie jest zablokowane. Włącz je w Ustawieniach Windows → Prywatność i zabezpieczenia → Lokalizacja albo kliknij start na mapie." : "Nie udało się ustalić położenia. Kliknij start na mapie albo wpisz adres.")),
      {enableHighAccuracy: true, timeout: 15000, maximumAge: 60000});
  });
}
async function znajdzMnie(cicho = false) {
  rada("Ustalam Twoje położenie…", true);
  try {
    const d = await gps(); st.gps = d; rada("");
    if (st.karta === "rysuj") { pokazStart(); mapa.setView([d.lat, d.lon], 15); } else ustawStart(d.lat, d.lon, "Twoje położenie", true);
    if (d.dokl > 1500) dymek(`Położenie jest przybliżone (do ${liczba(d.dokl / 1000)} km). Popraw start na mapie.`);
  } catch (e) { rada(""); if (!cicho) dymek(e.message); }
}

// ---------- propozycje ----------
let praca = 0;
async function zaproponuj(nastepne = false) {
  if (!st.start) return dymek("Najpierw wybierz start: przycisk GPS, adres albo miejsce na mapie.");
  st.wariant = nastepne ? st.wariant + 1 : 0; const moja = ++praca; st.szuka = true; rysuj(); rada("Szukam tras…", true);
  const etap = setInterval(async () => { try { const e = await api("/etap"); if (moja === praca && st.szuka && e.tekst) rada(e.tekst, true); } catch (e) { /* następnym razem */ } }, 1200);
  try {
    const w = await api("/zaproponuj", {}, {akt: st.akt, start: [st.start.lat, st.start.lon], km: dlugosc(), wariant: st.wariant, powrot: st.powrot, gorki: st.gorki});
    if (moja !== praca) return;
    st.propozycje = w.trasy; st.szuka = false; rada(""); wybierz(0, true);
    $("tresc").scrollTop = 0;
  } catch (e) { if (moja === praca) { st.szuka = false; rada(""); dymek(e.message); rysuj(); } }
  finally { clearInterval(etap); }
}
function wybierz(i, dopasuj = false) {
  const x = st.propozycje[i]; st.ktora = i; st.cofnij = []; st.ponow = [];
  st.t = {nazwa: `${st.d.aktywnosci[st.akt].nazwa}, ${km(x.dl).join(" ")} ${x.nazwa.toLowerCase()}`, akt: st.akt, punkty: x.punkty, odcinki: x.odcinki, kmh: st.tempo[st.akt] || 0}; st.p = x; st.zapisana = false;
  if (st.t.kmh) policz();
  wInne.clearLayers(); st.propozycje.forEach((y, j) => { if (j !== i) L.polyline(polozenia(y), {color: "#fff", weight: 7, opacity: .7, interactive: false}).addTo(wInne), L.polyline(polozenia(y), {color: "#71717a", weight: 4, opacity: .85}).addTo(wInne).on("click", e => { L.DomEvent.stop(e); wybierz(j); }); });
  rysujTrase(); rysuj(); if (dopasuj) { const g = L.latLngBounds(st.propozycje.flatMap(polozenia)); dopasujMape(g); }
}

// ---------- trasa na mapie i jej zmiana ----------
function rysujTrase() {
  wTrasa.clearLayers(); wPunkty.clearLayers(); pokazStart(); naTrasie(null);
  const t = st.t; $("narzedzia").hidden = st.karta === "moje" || !t && st.karta !== "rysuj"; document.body.classList.toggle("z-narzedziami", !$("narzedzia").hidden); narzedzia(); if (!t) return;
  t.odcinki.forEach((o, i) => {
    const p = o.map(q => [q[0], q[1]]);
    L.polyline(p, {color: "#fff", weight: 9, opacity: .9, interactive: false}).addTo(wTrasa);
  });
  t.odcinki.forEach((o, i) => {   // szeroka niewidoczna linia łapie palec; przeciągnięcie albo kliknięcie dodaje punkt w tym miejscu
    const p = o.map(q => [q[0], q[1]]), proste = (t.prosto || [])[i];
    L.polyline(p, {color: "#6d28d9", weight: 5, dashArray: proste ? "2 9" : null, interactive: false}).addTo(wTrasa);
    L.polyline(p, {color: "#000", weight: 22, opacity: 0}).addTo(wTrasa).on("click", e => { L.DomEvent.stop(e); wstaw(i, e.latlng); });
  });
  kilometry(linia(t)); const n = t.punkty.length, petla = n > 2 && odl(t.punkty[0], t.punkty[n - 1]) < 30;
  t.punkty.forEach((q, i) => {
    if (petla && i === n - 1) return;
    const brzeg = i === 0 ? "start" : i === n - 1 ? "meta" : "", m = L.marker(q, {icon: ikonka("pkt " + brzeg, brzeg ? 24 : DOTYK ? 20 : 15), draggable: true, title: i === 0 ? petla ? "Start i meta" : "Start" : i === n - 1 ? "Meta" : "Przeciągnij, żeby zmienić trasę. Kliknij, żeby usunąć.", zIndexOffset: 300}).addTo(wPunkty);
    m.on("dragend", () => przesun(i, m.getLatLng()));
    m.on("click", () => { if (n > 2) usunPunkt(i); else if (st.karta === "rysuj") usunPunkt(i); });
  });
}
function kilometry(l) {
  const r = l.length ? dlug(l) / 1000 : 0, co = r > 60 ? 10 : r > 25 ? 5 : r > 12 ? 2 : 1; let d = 0, nast = co;
  for (let i = 1; i < l.length; i++) { const o = odl(l[i - 1], l[i]) / 1000; while (d + o >= nast && nast < r - .15) { const f = (nast - d) / (o || 1); L.marker([l[i - 1][0] + (l[i][0] - l[i - 1][0]) * f, l[i - 1][1] + (l[i][1] - l[i - 1][1]) * f], {icon: ikonka("kmz", [nast > 9 ? 24 : 18, 18], String(nast)), interactive: false}).addTo(wTrasa); nast += co; } d += o; }
}
const odl = (a, b) => mapa.distance([a[0], a[1]], [b[0], b[1]]), dlug = l => l.reduce((s, q, i) => i ? s + odl(l[i - 1], q) : 0, 0);
function zapamietaj() { st.cofnij.push(migawka()); if (st.cofnij.length > 60) st.cofnij.shift(); st.ponow = []; }
const migawka = () => st.t ? {punkty: [...st.t.punkty], odcinki: [...st.t.odcinki], prosto: [...(st.t.prosto || [])]} : null;
function przywroc(z, na) { if (!z.length) return; na.push(migawka()); const s = z.pop(); if (s) st.t = {...(st.t || nowaReczna()), ...s}; else { st.t = null; st.p = null; } poZmianie(false); }
const nowaReczna = () => ({nazwa: `${A().nazwa}, moja trasa`, akt: st.akt, punkty: [], odcinki: [], prosto: [], reczna: true, kmh: st.tempo[st.akt] || 0});
function poZmianie(zmiana = true) {
  if (st.t && zmiana) { st.zapisana = false; if (st.ktora >= 0) { st.ktora = -1; st.propozycje = []; wInne.clearLayers(); } }
  if (st.t) st.zapisana = false; rysujTrase(); policz(); rysuj();
}
let kolejka = Promise.resolve();
const poKolei = f => { kolejka = kolejka.then(f).catch(e => { rada(""); dymek(e.message); rysujTrase(); }); return kolejka; };   // szybkie kliknięcia nie mieszają kolejności punktów
async function polacz(a, b, prosto) {
  if (prosto) return [[a[0], a[1], 0, 0], [b[0], b[1], 0, 0]];
  rada("Prowadzę drogami…", true); const w = await api("/odcinek", {}, {akt: st.t ? st.t.akt : st.akt, a, b}); rada(""); return w.linia;
}
// punkt „siada” na drodze dokładnie tam, gdzie zaczyna i kończy się policzony odcinek
const ustalone = (t, i) => { const o = t.odcinki[i]; if (!(t.prosto || [])[i]) { if (!(t.prosto || [])[i - 1] || i === 0) t.punkty[i] = o[0].slice(0, 2); t.punkty[i + 1] = o[o.length - 1].slice(0, 2); } };
const dodajPunkt = ll => poKolei(async () => {
  const q = [ll.lat, ll.lng], t = st.t; if (t && t.punkty.length > 150) throw new Error("Trasa ma już bardzo dużo punktów.");
  if (!t || !t.punkty.length) { zapamietaj(); st.t = nowaReczna(); st.t.punkty = [q]; st.ktora = -1; st.propozycje = []; wInne.clearLayers(); st.p = null; rysujTrase(); rysuj(); return; }
  const a = t.punkty[t.punkty.length - 1], o = await polacz(a, q, st.prosto);
  zapamietaj(); const n = {...t, punkty: [...t.punkty, q], odcinki: [...t.odcinki, o], prosto: [...(t.prosto || t.odcinki.map(() => false)), st.prosto]}; ustalone(n, n.odcinki.length - 1); st.t = n; poZmianie();
});
async function przelicz(t, ktore) {
  const pr = t.prosto || t.odcinki.map(() => false), w = await Promise.all(ktore.map(i => polacz(t.punkty[i], t.punkty[i + 1], pr[i])));
  ktore.forEach((i, j) => { t.odcinki[i] = w[j]; }); ktore.forEach(i => ustalone(t, i)); return t;
}
const przesun = (i, ll) => poKolei(async () => {
  const t = {...st.t, punkty: [...st.t.punkty], odcinki: [...st.t.odcinki]}, n = t.punkty.length, petla = n > 2 && odl(t.punkty[0], t.punkty[n - 1]) < 30; t.punkty[i] = [ll.lat, ll.lng];
  const k = []; if (i > 0) k.push(i - 1); if (i < n - 1) k.push(i); if (petla && i === 0) { t.punkty[n - 1] = [ll.lat, ll.lng]; k.push(n - 2); }
  await przelicz(t, k); zapamietaj(); st.t = t; poZmianie();
});
const wstaw = (i, ll) => poKolei(async () => {   // punkt na istniejącej linii: dzieli odcinek bez liczenia od nowa
  const t = st.t, o = t.odcinki[i]; let naj = [1e9, 0]; o.forEach((q, j) => { const d = mapa.distance([q[0], q[1]], ll); if (j && j < o.length - 1 && d < naj[0]) naj = [d, j]; }); if (!naj[1]) return dodajPunkt(ll);
  zapamietaj(); const j = naj[1], pr = [...(t.prosto || t.odcinki.map(() => false))]; pr.splice(i, 0, pr[i]);
  st.t = {...t, punkty: [...t.punkty.slice(0, i + 1), o[j].slice(0, 2), ...t.punkty.slice(i + 1)], odcinki: [...t.odcinki.slice(0, i), o.slice(0, j + 1), o.slice(j), ...t.odcinki.slice(i + 1)], prosto: pr}; rysujTrase(); rada("Przeciągnij nowy punkt tam, którędy chcesz iść."); setTimeout(() => rada(""), 4000);
});
const usunPunkt = i => poKolei(async () => {
  const t = {...st.t, punkty: [...st.t.punkty], odcinki: [...st.t.odcinki], prosto: [...(st.t.prosto || st.t.odcinki.map(() => false))]}, n = t.punkty.length; zapamietaj();
  t.punkty.splice(i, 1);
  if (n === 1) { st.t = null; st.p = null; return poZmianie(); }
  if (i === 0) { t.odcinki.shift(); t.prosto.shift(); } else if (i === n - 1) { t.odcinki.pop(); t.prosto.pop(); } else { t.odcinki.splice(i - 1, 2, null); t.prosto.splice(i - 1, 2, t.prosto[i - 1] && t.prosto[i]); try { await przelicz(t, [i - 1]); } catch (e) { st.cofnij.pop(); throw e; } }
  st.t = t; poZmianie();
});
function odwroc(t) { const n = t.odcinki.length; return {...t, punkty: [...t.punkty].reverse(), prosto: [...(t.prosto || t.odcinki.map(() => false))].reverse(), odcinki: [...t.odcinki].reverse().map(o => o.map((q, i) => [q[0], q[1], (o[i + 1] || q)[2], q[3]]).reverse())}; }
function narzedzia() {
  const t = st.t, ma = !!t && t.odcinki.length > 0, otwarta = ma && odl(t.punkty[0], t.punkty[t.punkty.length - 1]) > 30;
  const b = (i, n, f, wl = true, opis = n, akt) => el("button", {type: "button", title: opis, disabled: !wl, onclick: f, "aria-pressed": akt === undefined ? undefined : String(akt)}, ik(i), n);
  const w = [
    b("cofnij", "Cofnij", () => przywroc(st.cofnij, st.ponow), st.cofnij.length > 0, "Cofnij ostatnią zmianę (Ctrl+Z)"), b("ponow", "Ponów", () => przywroc(st.ponow, st.cofnij), st.ponow.length > 0, "Ponów (Ctrl+Y)"),
    b("odwroc", "Odwróć", () => { zapamietaj(); st.t = odwroc(t); poZmianie(); }, ma, "Ta sama trasa w drugą stronę"),
    b("petla", "Zamknij", () => poKolei(async () => { const a = t.punkty[t.punkty.length - 1], z = t.punkty[0], o = await polacz(a, z, st.prosto); zapamietaj(); const n = {...t, punkty: [...t.punkty, z], odcinki: [...t.odcinki, o], prosto: [...(t.prosto || t.odcinki.map(() => false)), st.prosto]}; ustalone(n, n.odcinki.length - 1); st.t = n; poZmianie(); }), otwarta, "Wróć na start najlepszą drogą"),
    b("powrot", "Z powrotem", () => { zapamietaj(); const r = odwroc(t); st.t = {...t, punkty: [...t.punkty, ...r.punkty.slice(1)], odcinki: [...t.odcinki, ...r.odcinki], prosto: [...(t.prosto || t.odcinki.map(() => false)), ...r.prosto]}; poZmianie(); }, otwarta, "Wróć na start tą samą drogą"),
    b("prosto", "Na wprost", () => { st.prosto = !st.prosto; narzedzia(); }, true, "Nowe odcinki na wprost, bez trzymania się dróg", st.prosto)];
  $("narzedzia").replaceChildren(...st.karta === "rysuj" ? w : w.slice(0, 5).filter(x => !x.disabled));   // przy propozycjach tylko to, co ma sens
}
mapa.on("click", e => { if (st.karta === "rysuj") dodajPunkt(e.latlng); else if (st.karta === "szukaj" && !st.szuka && !st.t) ustawStart(e.latlng.lat, e.latlng.lng, "Miejsce z mapy"); });
document.addEventListener("keydown", e => {
  if (e.target.tagName === "INPUT" || $("okno").open || !(e.ctrlKey || e.metaKey)) return; const k = e.key.toLowerCase();
  if (k === "z" && !e.shiftKey) { e.preventDefault(); przywroc(st.cofnij, st.ponow); } else if (k === "y" || k === "z") { e.preventDefault(); przywroc(st.ponow, st.cofnij); }
});
let liczenie = 0, zegarL;
function policz() {
  clearTimeout(zegarL); const t = st.t, moje = ++liczenie; if (!t || !t.odcinki.length) { st.p = null; return; }
  zegarL = setTimeout(async () => { try { const p = await api("/profil", {}, {akt: t.akt, punkty: t.punkty, odcinki: t.odcinki, kmh: t.kmh || 0}); if (moje === liczenie) { st.p = p; rysuj(); } } catch (e) { dymek(e.message); } }, 250);
}

// ---------- panel ----------
function segment(opcje, wartosc, f) { return el("div", {className: "seg", role: "group"}, opcje.map(([k, n]) => el("button", {type: "button", textContent: n, "aria-pressed": String(k === wartosc), onclick: () => f(k)}))); }
function aktywnosci(zmien) {
  return el("div", {className: "akt", role: "group", "aria-label": "Aktywność"}, Object.entries(st.d.aktywnosci).map(([k, a]) => el("button", {type: "button", "aria-pressed": String(k === st.akt), onclick: () => { st.akt = k; pamiec.zapisz("akt", k); zmien(); }}, ik(k), a.nazwa)));
}
function tempoTekst(akt, kmh) { const v = kmh || st.d.aktywnosci[akt].kmh; if (akt !== "bieg" && akt !== "trail") return `${liczba(v)} km/h`; const s = Math.round(3600 / v); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")} /km`; }
function skad() {
  const pole = el("input", {type: "text", placeholder: "Start: adres, miejsce…", "aria-label": "Start", autocomplete: "off", value: st.start ? st.start.nazwa : ""}), podp = el("div", {className: "podp", hidden: true}); pole.onfocus = () => pole.select();
  const f = el("form", {onsubmit: async e => {
    e.preventDefault(); if (pole.value.trim().length < 3) return; const c = mapa.getCenter(); rada("Szukam miejsca…", true);
    try { const w = await api("/szukaj", {q: pole.value, lat: c.lat, lon: c.lng}); rada(""); podp.hidden = false;
      podp.replaceChildren(...w.miejsca.map(m => el("button", {type: "button", onclick: () => ustawStart(m.lat, m.lon, m.nazwa, true)}, m.nazwa, el("small", {textContent: m.adres})))); if (!w.miejsca.length) podp.replaceChildren(el("p", {className: "mut", style: "padding:4px 12px", textContent: "Nie ma takiego miejsca. Dopisz miejscowość."}));
      else if (w.miejsca.length === 1) podp.firstChild.click();
    } catch (x) { rada(""); dymek(x.message); } }}, pole);
  return [el("div", {className: "skad"}, f, el("button", {type: "button", className: "pr", title: "Moje położenie", "aria-label": "Moje położenie", onclick: () => znajdzMnie()}, ik("gps"))), podp,
    el("div", {style: "display:flex;justify-content:space-between;gap:10px"}, el("span", {className: "mut maly", style: "padding:6px 0", textContent: st.start ? "Start przesuniesz też na mapie." : DOTYK ? "Albo dotknij mapy w miejscu startu." : "Albo kliknij mapę w miejscu startu."}), st.d.dom && el("button", {className: "link maly", textContent: "Z domu", onclick: () => ustawStart(st.d.dom[0], st.d.dom[1], "Dom", true)}))];
}
function panelSzukaj() {
  const a = A(), d = dlugosc(), wart = el("output", {}), ile = el("span", {className: "mut"}), su = el("input", {type: "range", min: a.od, max: a.do, step: a.do > 60 ? 1 : .5, value: d, "aria-label": "Długość trasy w kilometrach"});
  const pokaz = () => { const v = +su.value; wart.replaceChildren(liczba(v), el("small", {textContent: "km"})); ile.textContent = "ok. " + czasS(v * 3600 / (st.tempo[st.akt] || a.kmh)); su.style.setProperty("--p", `${(v - a.od) / (a.do - a.od) * 100}%`); su.setAttribute("aria-valuetext", `${liczba(v)} km`); };
  su.oninput = () => { st.km[st.akt] = +su.value; pokaz(); }; su.onchange = () => { pamiec.zapisz("km", st.km); if (st.propozycje.length) { czyscPropozycje(); rysuj(); } }; pokaz();
  const inny = f => v => { f(v); czyscPropozycje(); rysuj(); };
  return [...skad(), aktywnosci(() => { czyscPropozycje(); rysuj(); }),
    el("div", {className: "dl"}, wart, ile), su, el("div", {className: "skala"}, el("span", {textContent: a.od + " km"}), el("span", {textContent: a.do + " km"})),
    el("div", {className: "wyb"}, el("span", {textContent: "Kształt"}), segment([[false, "Pętla"], [true, "Tam i z powrotem"]], st.powrot, inny(v => { st.powrot = v; }))),
    el("div", {className: "wyb"}, el("span", {textContent: "Podejścia"}), segment([["malo", "Mało"], ["", "Obojętnie"], ["duzo", "Dużo"]], st.gorki, inny(v => { st.gorki = v; }))),
    el("div", {className: "glowny"}, el("button", {className: "pr gl szer", disabled: !!st.szuka, textContent: st.szuka ? "Szukam…" : "Zaproponuj trasy", onclick: () => zaproponuj()})),
    !st.start && !st.szuka && el("p", {className: "mut maly", textContent: "Mapa i drogi: OpenStreetMap. Do serwerów map trafia tylko okolica startu."})];
}
function szkic(l) { const p = l.map(q => [q[1] * Math.cos(l[0][0] * Math.PI / 180), -q[0]]), x = p.map(q => q[0]), y = p.map(q => q[1]), a = Math.min(...x), b = Math.min(...y), s = 44 / (Math.max(Math.max(...x) - a, Math.max(...y) - b) || 1), dx = (54 - (Math.max(...x) - a) * s) / 2, dy = (54 - (Math.max(...y) - b) * s) / 2;
  const w = el("span", {style: "display:contents"}); w.innerHTML = `<svg class="szkic" viewBox="0 0 54 54" aria-hidden="true"><path d="M${p.map(q => ((q[0] - a) * s + dx).toFixed(1) + " " + ((q[1] - b) * s + dy).toFixed(1)).join("L")}"/></svg>`; return w; }
const wiersz = (x, o, f, akt) => el("button", {type: "button", className: "tr", onclick: f, "aria-pressed": akt === undefined ? undefined : String(akt)}, szkic(x), el("span", {}, el("b", {textContent: o.nazwa}), el("span", {className: "mut maly", textContent: o.opis})), el("span", {className: "km", textContent: km(o.dl).join(" ")}));
const wrocDoUstawien = () => el("button", {className: "link", onclick: () => { czyscPropozycje(); rysuj(); }}, el("span", {style: "display:inline-flex;align-items:center;gap:4px"}, ik("wroc"), "Zmień ustawienia"));
function listaPropozycji() {
  return [wrocDoUstawien(),
    el("div", {className: "lista"}, st.propozycje.map((x, i) => { const l = linia(x); return wiersz(l.filter((_, j) => j % Math.ceil(l.length / 60) === 0 || j === l.length - 1), {nazwa: x.nazwa, dl: x.dl, opis: [x.jest && `podejścia ${x.w_gore} m`, czasS(x.czas), x.powtorki > .15 && !st.powrot && `${Math.round(x.powtorki * 100)}% powtórzonej drogi`].filter(Boolean).join(", ")}, () => wybierz(i), i === st.ktora); })),
    el("button", {className: "link", textContent: "Pokaż inne trasy", disabled: !!st.szuka, onclick: () => zaproponuj(true)})];
}
const NAW = {asfalt: ["Asfalt i kostka", 1], szuter: ["Szuter i drogi gruntowe", 2], sciezka: ["Ścieżki", 3], inne: ["Na wprost", 0]};
function panelTrasy(zNazwa = true) {
  const t = st.t, p = st.p; if (!t.odcinki.length) return [el("p", {className: "mut", textContent: "Start ustawiony. Teraz wskaż na mapie kolejne miejsce, a trasa poprowadzi się drogami."})];
  const nazwa = el("input", {className: "nazwa", value: t.nazwa, maxLength: 60, "aria-label": "Nazwa trasy", oninput: e => { t.nazwa = e.target.value; st.zapisana = false; }});
  const gotowe = p && p.dl > 0, d = km(gotowe ? p.dl : dlug(linia(t)));
  return [zNazwa && nazwa,
    el("div", {className: "liczby"}, el("div", {}, el("b", {textContent: d.join(" ")}), el("span", {textContent: "długość"})),
      gotowe && p.jest && el("div", {}, el("b", {textContent: `${liczba(p.w_gore, 0)} m`}), el("span", {textContent: "podejścia"})), gotowe && p.jest && el("div", {}, el("b", {textContent: `${liczba(p.w_dol, 0)} m`}), el("span", {textContent: "zejścia"})),
      gotowe && el("div", {}, el("b", {textContent: czasS(p.czas)}), el("span", {textContent: "czas ruchu"})),
      el("button", {type: "button", title: "Zmień tempo", onclick: zmienTempo}, el("b", {textContent: tempoTekst(t.akt, t.kmh)}), el("span", {textContent: t.akt === "bieg" || t.akt === "trail" ? "tempo na płaskim" : "prędkość na płaskim"}))),
    gotowe && p.jest ? rysujProfil(p) : gotowe && el("p", {className: "mut maly", textContent: "Nie udało się pobrać wysokości terenu. Trasa działa, tylko bez profilu."}),
    gotowe && el("div", {className: "naw", "aria-hidden": "true"}, Object.entries(p.nawierzchnie).map(([k, v]) => el("i", {style: `--c:var(--n${NAW[k][1]});flex:${v}`}))),
    gotowe && el("div", {className: "naw-op"}, Object.entries(p.nawierzchnie).map(([k, v]) => el("span", {style: `--c:var(--n${NAW[k][1]})`, textContent: `${NAW[k][0]} ${Math.round(v * 100)}%`}))),
    el("div", {className: "akcje"}, el("button", {className: "pr gl szer", onclick: wyslijOkno}, ik("zegarek"), "Wyślij na zegarek"),
      el("button", {className: "pr", textContent: st.zapisana ? "Zapisana w Moich trasach" : t.id ? "Zapisz zmiany" : "Zapisz trasę", disabled: st.zapisana, onclick: () => zapisz().then(() => dymek("Trasa jest w zakładce Moje trasy.")).catch(e => dymek(e.message))}))];
}
function zmienTempo() {
  const t = st.t, bieg = t.akt === "bieg" || t.akt === "trail", v = t.kmh || st.d.aktywnosci[t.akt].kmh, pole = el("input", {type: "text", inputMode: "decimal", value: bieg ? tempoTekst(t.akt, v).split(" ")[0] : String(Math.round(v * 10) / 10).replace(".", ","), "aria-label": bieg ? "Minuty na kilometr" : "Kilometry na godzinę", style: "width:110px;height:46px;padding:0 12px;border:1px solid var(--kat-lin);border-radius:11px;background:var(--kat-bg);font-size:20px"});
  okno(bieg ? "Tempo na płaskim" : "Prędkość na płaskim", el("form", {onsubmit: e => {
    e.preventDefault(); const x = pole.value.trim().replace(",", "."), m = x.match(/^(\d+):(\d{1,2})$/), n = bieg ? 60 / (m ? +m[1] + m[2] / 60 : +x) : +x;
    if (!(n >= 1 && n <= 60)) { pole.focus(); return dymek(bieg ? "Wpisz tempo jak 5:30." : "Wpisz prędkość w km/h."); }
    t.kmh = Math.round(n * 1000) / 1000; st.tempo[t.akt] = t.kmh; pamiec.zapisz("tempo", st.tempo); st.zapisana = false; $("okno").close(); policz(); rysuj(); }},
    el("p", {className: "mut", textContent: "Z tego liczy się czas, a zegarek pokaże, czy jesteś przed planem. Podejścia dolicza program."}), el("div", {style: "display:flex;gap:10px;align-items:center;margin-top:12px"}, pole, bieg ? "min/km" : "km/h", el("button", {className: "pr gl", style: "margin-left:auto", textContent: "Ustaw"})))); pole.select();
}
function rysujProfil(p) {
  const B = 354, H = 128, g = 8, dol = 20, lewo = 34, d = p.profil, max = d[d.length - 1][0], ys = d.map(q => q[1]); let a = Math.min(...ys), b = Math.max(...ys); const zap = Math.max(20 - (b - a), 0) / 2; a = Math.floor((a - zap) / 10) * 10; b = Math.ceil((b + zap) / 10) * 10;
  const X = k => lewo + k / max * (B - lewo - 6), Y = h => g + (b - h) / (b - a) * (H - g - dol), s = d.map(q => `${X(q[0]).toFixed(1)} ${Y(q[1]).toFixed(1)}`).join("L"), krok = [.5, 1, 2, 5, 10, 20, 50].find(k => max / k <= 6) || 50; let osie = "";
  for (let k = 0; k <= max + 1e-6; k += krok) if (k < max * .93) osie += `<text class="os" x="${X(k)}" y="${H - 5}" text-anchor="${k ? "middle" : "start"}">${liczba(k)}${k ? "" : " km"}</text>`;
  for (const h of [a, (a + b) / 2, b]) osie += `<line class="siatka" x1="${lewo}" x2="${B - 6}" y1="${Y(h)}" y2="${Y(h)}"/><text class="os" x="${lewo - 5}" y="${Y(h) + 4}" text-anchor="end">${Math.round(h)}</text>`;
  const w = el("div", {id: "profil"}), odcz = el("div", {id: "odczyt", textContent: `Od ${Math.round(Math.min(...ys))} do ${Math.round(Math.max(...ys))} m n.p.m.`}), zw = odcz.textContent;
  w.innerHTML = `<svg viewBox="0 0 ${B} ${H}" role="img" aria-label="Profil wysokości">${osie}<path class="pole" d="M${X(0)} ${H - dol}L${s}L${X(max)} ${H - dol}Z"/><path class="lin" d="M${s}"/><line class="tu" y1="${g}" y2="${H - dol}" visibility="hidden"/></svg>`;
  const svg = w.firstChild, tu = svg.querySelector(".tu"), ruch = e => { const r = svg.getBoundingClientRect(), k = Math.max(0, Math.min(max, ((e.clientX - r.left) / r.width * B - lewo) / (B - lewo - 6) * max)), i = d.findIndex(q => q[0] >= k), q = d[i < 0 ? d.length - 1 : i], z = d[Math.max(0, i - 3)], n = d[Math.min(d.length - 1, i + 3)], spad = (n[1] - z[1]) / ((n[0] - z[0]) * 10 || 1);
    tu.setAttribute("x1", X(q[0])); tu.setAttribute("x2", X(q[0])); tu.setAttribute("visibility", "visible"); odcz.textContent = `${liczba(q[0], 2)} km, ${Math.round(q[1])} m n.p.m., nachylenie ${Math.round(spad)}%`; naTrasie([q[2], q[3]]); };
  w.onpointermove = ruch; w.onpointerdown = ruch; w.onpointerleave = () => { tu.setAttribute("visibility", "hidden"); odcz.textContent = zw; naTrasie(null); };
  w.append(odcz); return w;
}
let znTrasa = null; function naTrasie(q) { if (znTrasa) { znTrasa.remove(); znTrasa = null; } if (q) znTrasa = L.marker(q, {icon: ikonka("na-trasie", 18), interactive: false, zIndexOffset: 900}).addTo(mapa); }
function panelRysuj() {
  const t = st.t; if (t && t.punkty.length) return [el("div", {className: "gora"}, el("span", {className: "mut maly", textContent: `${DOTYK ? "Dotknij" : "Kliknij"} mapę, żeby przedłużyć trasę.`}), el("button", {className: "link", style: "margin-left:auto", textContent: "Narysuj nową", onclick: () => { zapamietaj(); st.t = null; st.p = null; poZmianie(); }})), ...panelTrasy()];
  const plik = el("input", {type: "file", accept: ".gpx,application/gpx+xml", hidden: true, onchange: () => plik.files[0] && wczytajGpx(plik.files[0])});
  return [el("h2", {textContent: "Narysuj trasę"}), el("p", {className: "mut", textContent: `${DOTYK ? "Dotykaj" : "Klikaj"} kolejne miejsca na mapie, a trasa sama poprowadzi się drogami dla wybranej aktywności. Punkty przeciągniesz, a ${DOTYK ? "dotknięcie" : "kliknięcie"} punktu go usuwa.`}), aktywnosci(rysuj),
    el("div", {className: "akcje"}, el("button", {className: "pr", onclick: () => znajdzMnie()}, ik("gps"), "Pokaż moje położenie"), el("button", {className: "pr", textContent: "Wczytaj plik GPX", onclick: () => plik.click()}), plik)];
}
async function wczytajGpx(f) {
  try {
    const x = new DOMParser().parseFromString(await f.text(), "application/xml"), q = [...x.getElementsByTagNameNS("*", "trkpt")], r = q.length ? q : [...x.getElementsByTagNameNS("*", "rtept")];
    let l = r.map(p => [+(+p.getAttribute("lat")).toFixed(6), +(+p.getAttribute("lon")).toFixed(6), 0, 0]).filter(p => isFinite(p[0]) && isFinite(p[1]) && (p[0] || p[1])); if (l.length < 2) throw new Error("W tym pliku nie ma trasy.");
    while (l.length > 20000) l = l.filter((_, i) => i % 2 === 0 || i === l.length - 1);
    const n = x.querySelector("trk > name, rte > name, metadata > name"); zapamietaj();
    st.t = {...nowaReczna(), nazwa: (n ? n.textContent : f.name.replace(/\.gpx$/i, "")).trim().slice(0, 60) || "Trasa z pliku", punkty: [l[0].slice(0, 2), l[l.length - 1].slice(0, 2)], odcinki: [l], prosto: [false]}; poZmianie(); dopasujMape(l.map(p => [p[0], p[1]]));
  } catch (e) { dymek(e.message); }
}
function panelMoje() {
  if (!st.d.moje.length) return [el("div", {className: "pusto"}, el("p", {textContent: "Nie masz jeszcze zapisanych tras. Zapisane tutaj są też na telefonie i iPadzie."}), el("button", {className: "pr gl", textContent: "Zaproponuj trasę", onclick: () => karta("szukaj")}))];
  return [el("div", {className: "lista", style: "margin-top:-8px"}, st.d.moje.map(m => el("div", {className: "wiersz"}, wiersz(m.szkic, {nazwa: m.nazwa, dl: m.opis.dl, opis: `${st.d.aktywnosci[m.akt].nazwa}, ${m.opis.w_gore ? `podejścia ${m.opis.w_gore} m, ` : ""}${czasS(m.opis.czas)}`}, () => otworz(m.id)),
    el("button", {className: "kosz", title: "Usuń trasę", "aria-label": `Usuń trasę ${m.nazwa}`, onclick: () => potwierdz(`Usunąć trasę „${m.nazwa}”?`, "Zniknie z komputera i telefonu. Kursy wysłane już na zegarek zostaną.", "Usuń trasę", async () => { st.d.moje = (await api("/usun", {}, {id: m.id})).moje; if (st.t && st.t.id === m.id) { st.t = null; st.p = null; rysujTrase(); } rysuj(); })}, ik("kosz")))))];
}
async function otworz(id) {
  try { const t = await api("/trasa", {id}); st.t = {...t, reczna: true}; st.akt = t.akt; st.p = null; st.cofnij = []; st.ponow = []; st.ktora = -1; st.propozycje = []; wInne.clearLayers(); karta("rysuj"); st.zapisana = true; rysujTrase(); policz(); rysuj(); dopasujMape(polozenia(t)); } catch (e) { dymek(e.message); }
}
async function zapisz() {
  const t = st.t; await kolejka; const w = await api("/zapisz", {}, {id: t.id, nazwa: t.nazwa, akt: t.akt, punkty: t.punkty, odcinki: t.odcinki, kmh: t.kmh || 0}); t.id = w.id; st.d.moje = w.moje; if (st.t === t) st.zapisana = true; rysuj(); return w.id;
}
window.wsteczTrasy = () => { if ($("okno").open) { $("okno").close(); return true; } if (st.karta === "szukaj" && st.t) { czyscPropozycje(); rysuj(); return true; } if (st.karta !== "szukaj") { karta("szukaj"); return true; } return false; };   // systemowe „wstecz” w aplikacji
function karta(k) {
  if (k === "rysuj" && st.t && !st.t.reczna) st.t = {...st.t, reczna: true};      // wybraną propozycję można dalej rysować
  if (k === "szukaj" && st.t && st.karta !== "szukaj") { st.propozycje = []; st.ktora = -1; if (!st.zapisana && st.t.odcinki.length) zapamietaj(); st.t = null; st.p = null; wInne.clearLayers(); }
  st.karta = k; if (k !== "szukaj") wInne.clearLayers(); rysujTrase(); rysuj(); $("tresc").scrollTop = 0;
}
function rysuj() {
  if (!st.d) return; const mial = document.activeElement && document.activeElement.className === "nazwa"; if (mial) { clearTimeout(rysuj.z); rysuj.z = setTimeout(rysuj, 400); return; }   // nie zabieraj pola w trakcie pisania
  for (const b of $("karty").children) b.setAttribute("aria-selected", String(b.dataset.k === st.karta)); $("ile").textContent = st.d.moje.length || ""; document.body.classList.toggle("celuj", st.karta === "rysuj" || st.karta === "szukaj" && !st.t);
  const t = st.karta === "moje" ? panelMoje() : st.karta === "rysuj" ? panelRysuj() : st.propozycje.length ? [...listaPropozycji(), ...panelTrasy()] : st.t ? [wrocDoUstawien(), ...panelTrasy()] : panelSzukaj();
  const y = $("tresc").scrollTop; $("tresc").replaceChildren(...t.flat().filter(Boolean)); $("tresc").scrollTop = y; narzedzia();
}
for (const b of $("karty").children) b.onclick = () => karta(b.dataset.k);

// ---------- okna i wysyłka ----------
function okno(tytul, ...tresc) {
  $("okno").replaceChildren(el("div", {className: "okno-g"}, el("h2", {textContent: tytul}), el("button", {className: "zam", "aria-label": "Zamknij", onclick: () => $("okno").close()}, ik("zamknij"))), ...tresc); if (!$("okno").open) $("okno").showModal();
}
$("okno").onclick = e => { if (e.target === $("okno")) $("okno").close(); };
function potwierdz(pyt, opis, tak, f) { okno(pyt, el("p", {className: "mut", textContent: opis}), el("div", {style: "display:flex;gap:8px;justify-content:flex-end;margin-top:16px"}, el("button", {className: "pr", textContent: "Anuluj", onclick: () => $("okno").close()}), el("button", {className: "pr gl", textContent: tak, onclick: async () => { $("okno").close(); try { await f(); } catch (e) { dymek(e.message); } }}))); }
const pobierz = (id, f) => { const a = el("a", {href: adres("/plik", {id, f}), download: ""}); document.body.append(a); a.click(); a.remove(); };
const www = (href, n, gl) => el("a", {className: "pr" + (gl ? " gl" : ""), href, target: "_blank", rel: "noopener", textContent: n});
async function wyslijOkno() {
  let id; try { rada("Zapisuję trasę…", true); id = st.zapisana && st.t.id ? st.t.id : await zapisz(); rada(""); } catch (e) { rada(""); return dymek(e.message); }
  const wyn = el("div", {hidden: true, role: "status"}), powiedz = (t, zle) => { wyn.hidden = false; wyn.className = "wynik" + (zle ? " zle" : ""); wyn.textContent = t; };
  const kabel = el("button", {className: "pr gl", textContent: "Skopiuj na zegarek", onclick: async () => {
    kabel.disabled = true; kabel.textContent = "Kopiuję…"; powiedz("Szukam zegarka. To może potrwać kilkanaście sekund.");
    try { const w = await api("/zegarek", {}, {id}); powiedz(`Trasa jest na zegarku ${w.zegarek === "Garmin" ? "" : w.zegarek}. Odłącz kabel, a znajdziesz ją w aktywności, w menu Nawigacja → Kursy.`.replace("  ", " ").replace(" .", ".")); } catch (e) { powiedz(e.message, true); }
    kabel.disabled = false; kabel.textContent = "Skopiuj na zegarek"; }});
  const udostepnij = (f, cel = "") => { location.href = "katalogator://trasa?" + new URLSearchParams({id, f, cel, nazwa: st.t.nazwa}); };
  const connect = APKA_GPS
    ? el("div", {className: "droga"}, el("h3", {textContent: "Przez Garmin Connect"}), el("p", {className: "mut", textContent: "Zegarek musi być sparowany z tym telefonem."}), el("ol", {}, ["Trasa otworzy się w Garmin Connect. Gdy pojawi się lista aplikacji, wskaż go.", "Zapisz kurs.", "Otwórz go, wybierz ⋮ → Wyślij do urządzenia i wskaż zegarek."].map(t => el("li", {textContent: t}))), el("div", {className: "przyc"}, el("button", {className: "pr gl", textContent: "Otwórz w Garmin Connect", onclick: () => udostepnij("gpx", "garmin")})))
    : el("div", {className: "droga"}, el("h3", {textContent: DOTYK ? "Przez Garmin Connect, bez kabla" : "Przez stronę Garmin Connect"}), el("ol", {}, (DOTYK ? ["Pobierz plik GPX i otwórz go w aplikacji Garmin Connect.", "Zapisz kurs.", "Wybierz ⋮ → Wyślij do urządzenia i wskaż zegarek."] : ["Pobierz plik GPX.", "W Garmin Connect otwórz Kursy, wybierz Importuj i wskaż ten plik.", "Zapisz kurs i wybierz Wyślij do urządzenia."]).map(t => el("li", {textContent: t}))),
      el("div", {className: "przyc"}, el("button", {className: "pr" + (st.d.usb ? "" : " gl"), textContent: "Pobierz GPX", onclick: () => pobierz(id, "gpx")}), www("https://connect.garmin.com/modern/courses", "Kursy w Garmin Connect ↗")));
  const usb = st.d.usb && el("div", {className: "droga"}, el("h3", {textContent: st.d.telefon ? "Kablem, przez komputer" : "Kablem USB"}), el("p", {className: "mut", textContent: st.d.telefon ? "Gdy zegarek jest podłączony do komputera z Katalogatorem." : "Podłącz fēnixa, Forerunnera albo inny zegarek Garmin z nawigacją do tego komputera."}), el("div", {className: "przyc"}, kabel), wyn);
  const telefon = !st.d.telefon && el("div", {className: "droga"}, el("h3", {textContent: "Telefonem, bez kabla i bez pliku"}), el("p", {className: "mut", textContent: "Ta trasa jest już w aplikacji Katalogator na telefonie z Androidem (od wersji 1.3)."}),
    el("ol", {}, ...["W telefonie otwórz Wycieczki → Moje trasy i wybierz ją.", "Dotknij „Wyślij na zegarek”, potem „Otwórz w Garmin Connect”.", "Zapisz kurs i wyślij do urządzenia."].map(t => el("li", {textContent: t}))));
  okno("Wyślij trasę", ...(st.d.telefon ? [connect, usb] : [usb, telefon, connect]).filter(Boolean),
    el("div", {className: "droga"}, el("h3", {textContent: "Strava i inne"}), el("p", {className: "mut", textContent: `W Stravie utwórz nową trasę i wgraj ${APKA_GPS ? "" : "ten sam "}plik GPX. Plik FIT ma wskazówki skrętów i możesz go sam skopiować na zegarek do folderu GARMIN/NewFiles.`}),
      el("p", {className: "mut", textContent: "Trasa oznaczona w Stravie gwiazdką sama trafia na zegarek przy synchronizacji. Raz włącz na to zgodę: Garmin Connect → Więcej → Ustawienia → Połączone aplikacje → Strava → Kursy."}),
      el("div", {className: "przyc"}, ...(APKA_GPS ? [el("button", {className: "pr", textContent: "Udostępnij GPX", onclick: () => udostepnij("gpx")}), el("button", {className: "pr", textContent: "Udostępnij FIT", onclick: () => udostepnij("fit")})] : [el("button", {className: "pr", textContent: "Pobierz FIT", onclick: () => pobierz(id, "fit")})]), www("https://www.strava.com/routes/new", "Nowa trasa w Stravie ↗"))));
}

// ---------- start ----------
window.addEventListener("message", async e => { if (e.source === window.parent && e.data === "wyspa-pokazana" && st.d) { mapa.invalidateSize(); try { st.d.moje = (await api("")).moje; $("ile").textContent = st.d.moje.length || ""; if (st.karta === "moje") rysuj(); } catch (x) { /* zostaje poprzednia lista */ } } });
(async () => {
  try { st.d = await api(""); } catch (e) { $("tresc").replaceChildren(el("div", {className: "pusto"}, el("p", {textContent: e.message}), el("button", {className: "pr", textContent: "Spróbuj ponownie", onclick: () => location.reload()}))); return; }
  if (!st.d.aktywnosci[st.akt]) st.akt = "spacer";
  if (st.start) mapa.setView([st.start.lat, st.start.lon], 14); else if (st.d.dom) mapa.setView(st.d.dom, 13);
  rysujTrase(); rysuj(); if (!st.start || st.start.nazwa === "Twoje położenie") if (APKA_GPS || window.isSecureContext && !APKA) znajdzMnie(true);
})();
