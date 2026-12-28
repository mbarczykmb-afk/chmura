// 🌴 Moja Madera / Moja Majorka na komputerze — te same szlaki, miejsca, oznaczenia i plan co w aplikacjach na telefonie.
"use strict";
const P = new URLSearchParams(location.search), T = P.get("t") || "", W = P.get("w") === "majorka" ? "majorka" : "madera";
history.replaceState(null, "", location.pathname + "?w=" + W);   // klucz nie zostaje w adresie
const MADERA = W === "madera", $ = i => document.getElementById(i);
document.documentElement.dataset.wyspa = W; document.title = $("tytul").textContent = MADERA ? "Moja Madera" : "Moja Majorka";
const st = {d: null, karta: "szlaki", filtr: "", q: "", szlak: null, miejsce: null};
const KARTY = [["szlaki", MADERA ? "Szlaki PR" : "Trasy"], ["przebyte", "Przebyte"], ["odkryj", "Odkryj"], ["przewodnik", MADERA ? "Couple Away" : "Przewodnik"], ["zdjecia", "Zdjęcia"], ["plan", "Wycieczki"]];
const DZIALY = {historia: ["Historia", "#b4532a"], przyroda: ["Przyroda", "#2f8f4e"], ciekawostki: ["Ciekawostki", "#c08a00"], widoki: ["Widoki", "#7a4fb0"], plaze: ["Plaże", "#1283a8"], miasteczka: ["Miasteczka", "#4a5fa8"]};
const KAT = {levady: ["Levady", "#1f78b4"], veredy: ["Veredy", "#1f6b45"], szlaki: ["Inne szlaki", "#5b7f3b"], miradouro: ["Miradouro", "#8e4ea8"], wodospady: ["Wodospady", "#1297a5"], plaze: ["Plaże i baseny", "#cc8a00"],
  kawiarnie: ["Kawiarnie", "#8a5a3b"], restauracje: ["Restauracje", "#c6372c"], atrakcje: ["Atrakcje", "#c2417c"], noclegi: ["Noclegi", "#4a5fa8"], inne: ["Pozostałe", "#68736c"]};

// ---------- drobiazgi ----------
function el(tag, wl = {}, ...dz) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(wl)) if (k === "style" || k.startsWith("aria-") || k === "role") e.setAttribute(k, v); else e[k] = v;
  e.append(...dz.flat().filter(x => x !== null && x !== undefined && x !== false)); return e;
}
const url = (s, p) => s + "?" + new URLSearchParams({...p, t: T});
async function api(sc, p = {}, tresc) {
  const r = await fetch(url(sc, p), tresc ? {method: "POST", headers: {"Content-Type": "application/json", "X-Token": T}, body: JSON.stringify(tresc)} : {});
  const j = await r.json(); if (!r.ok || j.blad) throw new Error(j.blad || r.statusText); return j;
}
const bezOgonkow = s => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/ł/g, "l").replace(/Ł/g, "L").toLowerCase();
const pasuje = (...t) => bezOgonkow(st.q).split(/\s+/).every(s => bezOgonkow(t.join(" ")).includes(s));
const km = v => `${(Math.round(v * 10) / 10).toLocaleString("pl-PL")} km`, czas = m => (m >= 60 ? `${Math.floor(m / 60)} h ` : "") + (m % 60 ? `${m % 60} min` : "");
const data = d => new Date(d + "T12:00").toLocaleDateString("pl-PL", {day: "numeric", month: "short", year: "numeric"}), godz = m => `${Math.floor(m / 60) % 24}:${String(m % 60).padStart(2, "0")}`;
const lp = (n, a, b, c) => `${n.toLocaleString("pl-PL")} ${n === 1 ? a : [2, 3, 4].includes(n % 10) && ![12, 13, 14].includes(n % 100) ? b : c}`;
const nawiguj = (lat, lon) => `https://www.google.com/maps/dir/?api=1&destination=${lat},${lon}`;
const pinezka = (lat, lon) => `https://www.google.com/maps/search/?api=1&query=${lat},${lon}`;
let dymZegar; function dymek(t) { $("dymek").textContent = t; $("dymek").hidden = false; clearTimeout(dymZegar); dymZegar = setTimeout(() => { $("dymek").hidden = true; }, 5000); }
const mini = z => url("/api/g/miniatura", {id: z[0], z: st.d.zbior});
function podglad(src, z) {   // [z] = zdjęcie z położeniem: pod spodem czas i „Pokaż na mapie”
  $("podglad").firstElementChild.src = src; $("podglad").hidden = false; const p = $("podglad").lastElementChild; p.replaceChildren();
  if (z) p.append(el("span", {textContent: z[4].replace("T", " ").slice(0, 16)}), el("button", {className: "pr", textContent: "Pokaż na mapie", onclick: () => wskaz(z, true)}), el("a", {className: "pr", textContent: "Mapy Google ↗", href: pinezka(z[1], z[2]), target: "_blank", rel: "noopener"}));
}
$("podglad").onclick = e => { if (e.target.tagName !== "A") $("podglad").hidden = true; };
document.addEventListener("keydown", e => { if (e.key !== "Escape") return; if (!$("podglad").hidden) $("podglad").hidden = true; else if (st.szlak || st.miejsce) wroc(); });
const duze = z => z[3] ? mini(z) : url("/api/g/podglad", {id: z[0], z: st.d.zbior});

// ---------- autobusy, kamery, morze, odznaki, GPX ----------
const autobus = (lat, lon) => `https://www.google.com/maps/dir/?api=1&destination=${lat},${lon}&travelmode=transit`;
function linkiWyspy() {
  const l = st.d.linki, w = x => el("a", {className: "karta", href: x.url, target: "_blank", rel: "noopener", style: "text-decoration:none;color:inherit"}, el("b", {textContent: x.nazwa + " ↗"}), el("div", {className: "mut maly", textContent: x.opis}));
  return el("details", {className: "karta"}, el("summary", {}, el("b", {textContent: "Kamery na żywo i autobusy"})), el("h3", {textContent: "Kamery na żywo"}), ...l.kamery.map(w), el("h3", {textContent: "Rozkłady jazdy"}), ...l.autobusy.map(w));
}
// prognoza morza na 5 dni (Open-Meteo): te same progi co w aplikacji
const stanMorza = (fala, porywy) => fala >= 1.5 ? ["Wysokie fale, nie wchodź do wody", "zle"] : fala >= 1 ? ["Wyraźne fale, uważaj z dziećmi", "uw"] : porywy >= 50 ? ["Silny wiatr", "uw"] : fala >= .5 ? ["Lekkie fale", "ok"] : ["Spokojne morze", "ok"];
function morze(m) {
  const w = el("div", {}, el("h3", {textContent: "Morze i wiatr"}), el("p", {className: "mut maly", textContent: "Pobieram prognozę…"})), wsp = `latitude=${m.lat}&longitude=${m.lon}&timezone=auto&forecast_days=5`;
  const j = async u => { const r = await fetch(u); if (!r.ok) throw new Error(r.status); return r.json(); };
  Promise.all([j(`https://marine-api.open-meteo.com/v1/marine?${wsp}&daily=wave_height_max&hourly=sea_surface_temperature`), j(`https://api.open-meteo.com/v1/forecast?${wsp}&daily=wind_speed_10m_max,wind_gusts_10m_max,uv_index_max,temperature_2m_max`)]).then(([a, b]) => {
    const woda = i => a.hourly.sea_surface_temperature[i * 24 + 12];
    w.lastChild.replaceWith(el("div", {}, ...a.daily.time.map((d, i) => { const f = a.daily.wave_height_max[i], g = b.daily.wind_gusts_10m_max[i]; if (f == null) return null; const [t, k] = stanMorza(f, g);
      return el("div", {className: "etap"}, el("b", {textContent: `${dzienPL(d)} `}), el("span", {className: "zn " + k, textContent: t}), el("div", {className: "mut maly", textContent: [`fale do ${f.toLocaleString("pl-PL", {maximumFractionDigits: 1})} m`, woda(i) != null && `woda ${Math.round(woda(i))}°C`, `wiatr do ${Math.round(b.daily.wind_speed_10m_max[i])} km/h`, `UV ${Math.round(b.daily.uv_index_max[i])}`].filter(Boolean).join(" · ")})); }),
      el("p", {className: "mut maly", textContent: "Prognoza Open-Meteo dla otwartego morza. W osłoniętej zatoce bywa spokojniej. Na plaży liczy się flaga ratownika."})));
  }).catch(() => { w.lastChild.textContent = "Nie udało się pobrać prognozy morza."; });
  return w;
}
function odznakaStan(o) {   // jak Odznaki.kt
  const l = wszystkie().filter(przebyty);
  return {szlaki: () => l.length, km: () => Math.floor(l.reduce((s, x) => s + kmRazem(x), 0)), trudne: () => l.filter(s => s.trudnosc === 3).length, rower: () => l.filter(s => s.rodzaj === "rower").length, trail: () => l.filter(s => s.rodzaj === "trail").length,
    wysokosc: () => Math.max(0, ...l.flatMap(s => (s.profil || []).map(p => p[1]))), zbior: () => l.filter(s => o.lista.includes(s.id)).length}[o.typ]();
}
function odznaki() {
  const l = st.d.linki.odznaki.map(o => [o, odznakaStan(o)]), ma = l.filter(([o, n]) => n >= o.prog);
  return el("details", {className: "karta", open: ma.length > 0}, el("summary", {}, el("b", {textContent: `Odznaki: ${ma.length} z ${l.length}`})), el("div", {className: "odznaki"}, l.map(([o, n]) => { const jest = n >= o.prog;
    return el("div", {className: "odznaka" + (jest ? " ma" : ""), title: o.opis}, el("i", {style: `--p:${Math.min(100, n / o.prog * 100)}%`}), el("b", {textContent: o.nazwa}), el("small", {textContent: jest ? "Zdobyta" : `${o.opis} (${n.toLocaleString("pl-PL")} z ${o.prog.toLocaleString("pl-PL")})`})); })));
}
function gpx(s) {
  const x = t => String(t).replace(/[<>&"']/g, c => `&#${c.charCodeAt(0)};`), p = s.profil || [], R = 111195; let m = 0, k = 0, poprz = null;
  const wys = d => { if (p.length < 2) return ""; while (k < p.length - 2 && p[k + 1][0] < d) k++; const [a, b] = [p[k], p[k + 1]], q = Math.min(1, Math.max(0, (d - a[0]) / ((b[0] - a[0]) || 1))); return `<ele>${(a[1] + (b[1] - a[1]) * q).toFixed(0)}</ele>`; };
  const seg = (s.warianty ? s.linie.slice(0, 1) : s.linie).map(o => "<trkseg>" + o.map(q => { if (poprz) m += Math.hypot(q[0] - poprz[0], (q[1] - poprz[1]) * Math.cos((q[0] + poprz[0]) / 2 * Math.PI / 180)) * R; poprz = q; return `<trkpt lat="${q[0].toFixed(5)}" lon="${q[1].toFixed(5)}">${wys(m)}</trkpt>`; }).join("") + "</trkseg>").join("");
  const n = `${s.ref ? s.ref + " " : ""}${s.nazwa}`, t = `<?xml version="1.0" encoding="UTF-8"?><gpx version="1.1" creator="Katalogator" xmlns="http://www.topografix.com/GPX/1/1"><trk><name>${x(n)}</name>${seg}</trk></gpx>`;
  const a = el("a", {href: URL.createObjectURL(new Blob([t], {type: "application/gpx+xml"})), download: n.replace(/[^\p{L}\p{N} _-]/gu, "") + ".gpx"}); a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000); dymek("Zapisano GPX. W Garmin Connect: Trening i planowanie → Kursy → Importuj.");
}
// szlaki z planu, które IFCN zamknął
const zamkniete = w => w.dni.filter(d => d.data >= new Date().toLocaleDateString("sv")).flatMap(d => d.przystanki.filter(x => x.rodzaj === "szlak").map(x => wszystkie().find(s => s.id === x.id)).filter(s => s && s.otwarty === false).map(s => [d, s]));
const ostrzezenieZ = w => { const z = zamkniete(w); return z.length ? el("p", {className: "uwaga", role: "alert"}, el("b", {textContent: "Zamknięte szlaki w planie: "}), z.map(([d, s]) => `${s.ref || s.nazwa} (${dzienPL(d.data)})`).join(", ") + ". Zamień je przed wyjazdem.") : ""; };

// ---------- znaczenie przejścia (jak w aplikacji) ----------
const przebyty = s => ["slad", "recznie"].includes(s.przejscie.dowod), prawdop = s => ["zdjecia", "marsz"].includes(s.przejscie.dowod);
const kmRazem = s => s.tamIzPowrotem ? s.km * 2 : s.km;
const wszystkie = () => [...st.d.pr, ...st.d.inne];
function znaczki(s) {
  const w = [], zn = (t, k) => w.push(el("span", {className: "zn " + k, textContent: t}));
  if (s.rodzaj) zn({trail: "Trail", rower: "Rower"}[s.rodzaj] || "Pieszo", s.rodzaj === "pieszy" ? "ok" : "uw");
  if (MADERA && s.ref) { zn(!s.otwarty ? "Zamknięty" : s.uwaga ? "Otwarty – uwagi" : "Otwarty", !s.otwarty ? "zle" : s.uwaga ? "uw" : "ok"); zn(s.platny ? (s.ref === "PR 1" ? "10,50 €" : "4,50 €") : "Bezpłatny", ""); }
  if (s.oplata) zn("Zasady wstępu", "");
  if (przebyty(s)) zn("✓ Przebyty", "by"); else if (prawdop(s)) zn("Prawdopodobnie przebyty", "by"); else if (s.przejscie.dowod === "czesciowo") zn(`Częściowo ${Math.round(s.przejscie.pokrycie * 100)}%`, "by");
  return el("div", {}, w);
}

// ---------- mapa ----------
const mapa = L.map("mapa", {zoomControl: true, preferCanvas: true});
const podklad = {"Topograficzna": L.tileLayer("https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png", {maxZoom: 17, attribution: "© OpenStreetMap, SRTM · OpenTopoMap (CC-BY-SA)"}),
  "Zwykła": L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {maxZoom: 19, attribution: "© OpenStreetMap"}),
  "Satelita": L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}", {maxZoom: 18, attribution: "© Esri"})};
podklad["Topograficzna"].addTo(mapa); L.control.layers(podklad, null, {position: "topright"}).addTo(mapa);
const WYSPA = MADERA ? [[32.62, -17.27], [32.88, -16.65]] : [[39.28, 2.34], [39.95, 3.46]]; mapa.fitBounds(WYSPA);
let warstwa = L.layerGroup().addTo(mapa);
new ResizeObserver(() => mapa.invalidateSize()).observe($("mapa"));
const kolorSzlaku = s => przebyty(s) ? "#7c3aed" : MADERA && s.ref && !s.otwarty ? "#dc2626" : s.rodzaj === "rower" ? "#be185d" : s.rodzaj === "trail" ? "#e8743b" : MADERA ? "#1f6b45" : "#0e6a8a";
function rysujMape(warstwy, zakres) {
  wskaz(null); warstwa.remove(); warstwa = L.layerGroup(warstwy).addTo(mapa);
  if (zakres) { const g = L.featureGroup(warstwy.filter(x => x.getBounds || x.getLatLng)); if (g.getLayers().length) mapa.fitBounds(g.getBounds().pad(.12), {maxZoom: 15}); }
}
const linia = (s, grubo) => L.polyline(s.linie, {color: kolorSzlaku(s), weight: grubo ? 6 : 4, opacity: .85}).bindTooltip(`${s.ref || ""} ${s.nazwa}`).on("click", () => otworzSzlak(s.id));
const pin = (lat, lon, kolor, t, klik) => { const m = L.marker([lat, lon], {icon: L.divIcon({className: "", html: `<div class="pin" style="--kolor:${kolor};width:16px;height:16px"></div>`, iconSize: [16, 16]})}); m.bindTooltip(document.createTextNode(t).textContent.replace(/[<>&]/g, " ")); if (klik) m.on("click", klik); return m; };

// zdjęcia na mapie: miniatura wskazuje swoje miejsce, punkt na mapie — swoją miniaturę
let wskaznik = null;
function wskaz(z, skocz) {
  if (wskaznik) { wskaznik.remove(); wskaznik = null; } if (!z) return;
  wskaznik = L.marker([z[1], z[2]], {icon: L.divIcon({className: "", html: '<div class="wskaz"></div>', iconSize: [34, 34]}), interactive: false, zIndexOffset: 900}).addTo(mapa);
  if (skocz) mapa.setView([z[1], z[2]], Math.max(mapa.getZoom(), 15)); else if (!mapa.getBounds().contains([z[1], z[2]])) mapa.panTo([z[1], z[2]]);
}
function miniatury(l) {
  return el("div", {className: "minis"}, l.map(x => { const i = el("img", {loading: "lazy", src: mini(x), title: x[4].replace("T", " ") + " · kliknij, żeby powiększyć", onclick: () => podglad(duze(x), x)}); i.dataset.z = x[0];
    i.onmouseenter = () => wskaz(x); i.onmouseleave = () => wskaz(null); return i; }));
}
function punktyZdjec(l) {
  return l.map(x => { const m = L.circleMarker([x[1], x[2]], {radius: 6, weight: 2, color: "#fff", fillColor: "#f59e0b", fillOpacity: 1}), mi = () => lewy.querySelector(`img[data-z="${x[0]}"]`);
    m.bindTooltip(() => el("img", {src: mini(x), className: "dymek-foto"}), {direction: "top", opacity: 1}).on("click", () => podglad(duze(x), x));
    m.on("mouseover", () => { const i = mi(); if (i) { i.classList.add("wsk"); i.scrollIntoView({block: "nearest", behavior: "smooth"}); } }).on("mouseout", () => mi()?.classList.remove("wsk")); return m; });
}

// ---------- listy ----------
const lewy = $("lewy");
function filtry(lista, na) {
  return el("div", {className: "filtry"}, lista.map(([k, n]) => { const b = el("button", {textContent: n, onclick: () => { st.filtr = k; na(); }}); b.setAttribute("aria-pressed", st.filtr === k); return b; }));
}
function szukajka(podp, na) {
  const i = el("input", {className: "szukaj", type: "search", placeholder: podp, value: st.q});
  i.oninput = () => { st.q = i.value; const p = i.selectionStart; na(); const n = lewy.querySelector(".szukaj"); n.focus(); n.setSelectionRange(p, p); }; return i;
}
function kartaSzlaku(s) {
  return el("button", {className: "karta", onclick: () => otworzSzlak(s.id)}, el("div", {className: "g"}, s.ref && el("span", {className: "nr", textContent: s.ref}), el("b", {textContent: s.nazwa})),
    s.start && el("div", {className: "mut maly", textContent: `${s.start} → ${s.meta}`}),
    el("div", {className: "maly", textContent: [km(kmRazem(s)), s.czasMin && czas(s.czasMin), s.przewyzszenie && `+${s.przewyzszenie} m`, ["", "łatwy", "średni", "trudny"][s.trudnosc]].filter(Boolean).join(" · ")}),
    znaczki(s), s.przejscie.daty.length && (przebyty(s) || prawdop(s)) ? el("div", {className: "mut maly", textContent: s.przejscie.daty.slice(0, 4).map(data).join(" · ")}) : null);
}
function listaSzlakow() {
  const F = [["", "Wszystkie"], ...(MADERA ? [["otwarte", "Otwarte"]] : [["pieszy", "Piesze"], ["trail", "Trail"], ["rower", "Rowerem"]]), ["nowe", "Do przejścia"], ["latwe", "Łatwe"], ["krotkie", "Do 2 godzin"], ["inne", MADERA ? "Inne trasy" : "GR 221 i inne"]];
  const f = st.filtr, l = (f === "inne" ? st.d.inne.filter(s => s.rodzaj !== "rower") : f === "rower" ? st.d.inne : st.d.pr).filter(s => (!st.q || pasuje(s.ref || "", s.nazwa, s.start || "", s.meta || "", s.opis || "")) &&
    (f === "otwarte" ? s.otwarty : f === "pieszy" || f === "trail" || f === "rower" ? s.rodzaj === f : f === "nowe" ? !przebyty(s) : f === "latwe" ? s.trudnosc === 1 : f === "krotkie" ? s.czasMin <= 120 : true));
  lewy.replaceChildren(szukajka("Szukaj szlaku lub miejsca", listaSzlakow), filtry(F, listaSzlakow),
    el("div", {className: "stan"}, el("span", {textContent: lp(l.length, "szlak", "szlaki", "szlaków") + (MADERA ? ` · status IFCN: ${st.d.status}` : "")}), MADERA && el("button", {className: "link", textContent: "Odśwież status", onclick: e => odswiezStatus(e.target)})),
    ...(l.length ? l.map(kartaSzlaku) : [el("div", {className: "pusto", textContent: "Nic nie pasuje do tych filtrów."})]));
  rysujMape(l.map(s => linia(s)), true);
}
async function odswiezStatus(b) {
  b.disabled = true; b.textContent = "Sprawdzam…";
  try { st.d = await api("/api/wyspa", {}, {wyspa: W, status: true}); dymek("Status szlaków jest aktualny."); } catch (e) { dymek(e.message); }
  listaSzlakow();
}
function listaPrzebytych() {
  const l = wszystkie().filter(przebyty), p = wszystkie().filter(prawdop), pr = l.filter(s => s.ref);
  lewy.replaceChildren(odznaki(), el("p", {}, el("b", {textContent: `${pr.length} z ${st.d.pr.length} ${MADERA ? "szlaków PR" : "tras"}`}), st.d.wyprawy.length ? ` · ${lp(st.d.wyprawy.length, "wyjazd", "wyjazdy", "wyjazdów")}: ${st.d.wyprawy.map(w => w.tytul.includes(w.od.slice(0, 4)) ? w.tytul : `${w.tytul} (${w.od.slice(0, 4)})`).join(", ")}` : ""),
    ...(l.length ? [el("h3", {textContent: "Przebyte"}), ...l.map(kartaSzlaku)] : []), ...(p.length ? [el("h3", {textContent: "Prawdopodobnie przebyte"}), el("p", {className: "mut maly", textContent: "Wskazują na to zdjęcia albo oś czasu, ale nie ma śladu GPS. Otwórz szlak i potwierdź."}), ...p.map(kartaSzlaku)] : []),
    !l.length && !p.length ? el("div", {className: "pusto", textContent: "Tu pojawią się Twoje szlaki. Po powrocie z trasy oznacz ją jako przebytą albo dograj ślad GPS w Podróżach."}) : null);
  rysujMape([...l, ...p].map(s => linia(s)), l.length + p.length > 0);
}

// ---------- szczegóły szlaku ----------
function profil(s) {
  const p = s.profil || []; if (p.length < 3) return null;
  const mx = p[p.length - 1][0], lo = Math.min(...p.map(x => x[1])), hi = Math.max(...p.map(x => x[1]), lo + 50), pkt = p.map(([x, y]) => `${(x / mx * 400).toFixed(1)},${(88 - (y - lo) / (hi - lo) * 78).toFixed(1)}`);
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg"); svg.setAttribute("viewBox", "0 0 400 92"); svg.setAttribute("preserveAspectRatio", "none"); svg.setAttribute("class", "profil");
  for (const [d, w] of [[`M0,92 L${pkt.join(" L")} L400,92 Z`, {fill: "var(--akcent)", "fill-opacity": ".18"}], [`M${pkt.join(" L")}`, {fill: "none", stroke: "var(--akcent)", "stroke-width": "2", "vector-effect": "non-scaling-stroke"}]]) {
    const e = document.createElementNS("http://www.w3.org/2000/svg", "path"); e.setAttribute("d", d); for (const [k, v] of Object.entries(w)) e.setAttribute(k, v); svg.append(e); }
  return [el("h3", {textContent: "Profil wysokości"}), svg, el("div", {className: "stan"}, el("span", {textContent: `najniżej ${lo} m`}), el("span", {textContent: `najwyżej ${Math.max(...p.map(x => x[1]))} m`}))];
}
function parkingi(l, t) {
  return l && l.length ? [el("h3", {textContent: t}), ...l.map(p => el("a", {className: "karta", style: "text-decoration:none;color:inherit", href: nawiguj(p.lat, p.lon), target: "_blank", rel: "noopener"}, el("b", {textContent: [p.droga, p.miejscowosc].filter(Boolean).join(", ") || p.nazwa}),
    el("div", {className: "mut maly", textContent: [p.nazwa, `${p.m} m od startu`, p.platny && "płatny", "nawiguj ↗"].filter(Boolean).join(" · ")})))] : null;
}
async function oznacz(s, v) {
  try { st.d = await api("/api/wyspa", {}, {wyspa: W, id: s.id, v}); postep(); otworzSzlak(s.id); dymek("Zapisano. Telefon pokaże to po synchronizacji."); } catch (e) { dymek(e.message); }
}
async function otworzSzlak(id) {
  const s = wszystkie().find(x => x.id === id); if (!s) return; st.szlak = id; st.miejsce = null;
  const p = (s.parkingi || [])[0], start = p || (s.linie[0] && {lat: s.linie[0][0][0], lon: s.linie[0][0][1]}), foto = el("div");
  const pr = (t, v) => el("button", {className: "pr" + (s.reczne === v ? " gl" : ""), textContent: t, onclick: () => oznacz(s, v)});
  lewy.replaceChildren(el("button", {className: "link", textContent: "← Wróć do listy", onclick: wroc}), s.ref ? el("div", {className: "nr", textContent: s.ref}) : "", el("h2", {textContent: s.nazwa}),
    s.start ? el("div", {className: "mut", textContent: `${s.start} → ${s.meta}`}) : "", znaczki(s),
    el("div", {className: "liczby"}, el("div", {}, el("b", {textContent: km(kmRazem(s))}), el("span", {className: "mut maly", textContent: s.petla ? "pętla" : s.tamIzPowrotem ? "tam i z powrotem" : "w jedną stronę"})),
      el("div", {}, el("b", {textContent: s.czasMin ? czas(s.czasMin) : "–"}), el("span", {className: "mut maly", textContent: s.rodzaj === "trail" ? "czas biegu" : s.rodzaj === "rower" ? "czas przejazdu" : "czas przejścia"})),
      el("div", {}, el("b", {textContent: ["–", "łatwy", "średni", "trudny"][s.trudnosc || 0]}), el("span", {className: "mut maly", textContent: s.przewyzszenie ? `+${s.przewyzszenie} m podejść` : "trudność"}))),
    el("div", {className: "przyc"}, start && el("a", {className: "pr gl", textContent: "Dojazd ↗", href: nawiguj(start.lat, start.lon), target: "_blank", rel: "noopener"}), doPlanu("szlak", s.id), start && el("a", {className: "pr", textContent: "Autobusem ↗", href: autobus(start.lat, start.lon), target: "_blank", rel: "noopener"}), s.linie[0] && el("button", {className: "pr", textContent: "Na zegarek (GPX)", title: "Plik GPX: Garmin Connect → Trening i planowanie → Kursy → Importuj", onclick: () => gpx(s)}), MADERA && s.platny && el("a", {className: "pr", textContent: "Zarezerwuj ↗", href: "https://simplifica.madeira.gov.pt/services/78-82-259", target: "_blank", rel: "noopener"})),
    ...[s.opis && el("p", {textContent: s.opis}), s.rady && el("p", {className: "mut", textContent: s.rady}), s.uwaga && el("p", {}, el("b", {textContent: "Uwagi IFCN: "}), s.uwaga), s.dojscie && el("p", {}, el("b", {textContent: "Dojście: "}), s.dojscie), s.oplata && el("p", {}, el("b", {textContent: "Wstęp: "}), s.oplata)].filter(Boolean),
    el("h3", {textContent: "Twoje przejście"}), el("p", {className: "maly", textContent: {slad: "Rozpoznany ze śladu GPS.", recznie: "Oznaczony przez Ciebie.", czesciowo: `Ślad GPS pokrywa ${Math.round(s.przejscie.pokrycie * 100)}% trasy.`, zdjecia: "Prawdopodobnie: masz zdjęcia wzdłuż trasy.", marsz: "Prawdopodobnie: marsz z osi czasu Google.", brak: "Jeszcze nieprzebyty."}[s.przejscie.dowod] + (s.przejscie.daty.length ? " " + s.przejscie.daty.slice(0, 6).map(data).join(", ") : "")}),
    el("div", {className: "przyc"}, pr("Przebyty", true), pr("Nieprzebyty", false), pr("Rozpoznaj sam", null)),
    ...(profil(s) || []), ...(parkingi(s.parkingi, "Parking") || []), ...(parkingi(s.parkingiMeta, "Parking przy końcu szlaku") || []),
    ...(s.przystanek ? [el("h3", {textContent: "Przystanek"}), el("p", {textContent: `${s.przystanek.nazwa}, ${s.przystanek.m} m od startu`})] : []), foto);
  lewy.scrollTop = 0;
  const w = [linia(s, true)]; for (const x of s.parkingi || []) w.push(pin(x.lat, x.lon, "#2563eb", "Parking " + (x.droga || ""), () => open(nawiguj(x.lat, x.lon), "_blank", "noopener")));
  if (s.linie[0]) w.push(pin(...s.linie[0][0], "#16a34a", "Start")); rysujMape(w, true);
  try {
    const z = await api("/api/wyspa/zdjecia-szlaku", {w: W, id}); if (st.szlak !== id || !z.zdjecia.length) return;
    const l = z.zdjecia.slice(0, 120); L.layerGroup(punktyZdjec(l)).addTo(warstwa);
    foto.append(el("h3", {textContent: `Twoje zdjęcia przy szlaku (${z.zdjecia.length})`}), el("p", {className: "mut maly", textContent: "Pomarańczowe punkty na mapie to miejsca, w których powstały. Najedź na zdjęcie, a mapa wskaże gdzie."}), miniatury(l));
  } catch (e) { /* bez zdjęć */ }
}

// ---------- miejsca: Odkryj i przewodnik ----------
function listaMiejsc(l, slownik, otworz, podp) {
  const uz = [...new Set(l.map(m => m.kategoria))].filter(k => slownik[k]), w = l.filter(m => (!st.filtr || m.kategoria === st.filtr) && (!st.q || pasuje(m.nazwa, m.opis || "", m.region || "")));
  const na = () => listaMiejsc(l, slownik, otworz, podp);
  lewy.replaceChildren(slownik === DZIALY && !st.filtr && !st.q ? linkiWyspy() : "", szukajka(podp, na), filtry([["", "Wszystko"], ...Object.keys(slownik).filter(k => uz.includes(k)).map(k => [k, slownik[k][0]])], na), el("div", {className: "stan"}, el("span", {textContent: lp(w.length, "miejsce", "miejsca", "miejsc")})),
    ...w.map(m => el("button", {className: "karta", onclick: () => otworz(m)}, el("b", {textContent: m.nazwa}), el("div", {className: "maly", style: `color:color-mix(in srgb,${slownik[m.kategoria]?.[1] || "#777"} 70%,var(--kat-fg))`, textContent: [slownik[m.kategoria]?.[0], m.region, "€".repeat(m.ceny || 0)].filter(Boolean).join(" · ")}), el("div", {className: "mut maly", textContent: (m.opis || "").slice(0, 110) + ((m.opis || "").length > 110 ? "…" : "")}))));
  rysujMape(w.filter(m => m.lat != null).map(m => pin(m.lat, m.lon, slownik[m.kategoria]?.[1] || "#777", m.nazwa, () => otworz(m))), true);
}
function otworzMiejsce(m, slownik) {
  st.miejsce = m; st.szlak = null;
  lewy.replaceChildren(el("button", {className: "link", textContent: "← Wróć do listy", onclick: wroc}), el("h2", {textContent: m.nazwa}), el("div", {className: "mut", textContent: [slownik[m.kategoria]?.[0], m.region, m.km && km(m.km), m.czas, "€".repeat(m.ceny || 0)].filter(Boolean).join(" · ")}),
    m.lat != null ? el("div", {className: "przyc"}, el("a", {className: "pr gl", textContent: "Nawiguj ↗", href: nawiguj(m.lat, m.lon), target: "_blank", rel: "noopener"}), el("a", {className: "pr", textContent: "Pinezka ↗", href: pinezka(m.lat, m.lon), target: "_blank", rel: "noopener"}), doPlanu("miejsce", String(m.id)), el("a", {className: "pr", textContent: "Godziny i ceny ↗", title: "Aktualne godziny otwarcia, ceny i opinie w Mapach Google", href: `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(m.nazwa + ", " + (MADERA ? "Madeira" : "Mallorca"))}`, target: "_blank", rel: "noopener"}), el("a", {className: "pr", textContent: "Autobusem ↗", href: autobus(m.lat, m.lon), target: "_blank", rel: "noopener"})) : "", m.lat != null && m.kategoria === "plaze" ? morze(m) : "", el("p", {textContent: m.opis || "", style: "white-space:pre-line"}),
    ...(m.strony && m.strony.length ? [el("h3", {textContent: "Strony przewodnika"}), el("div", {className: "strony"}, m.strony.map(n => { const u = url("/api/wyspa/strona", {w: W, nr: n}), i = el("img", {loading: "lazy", src: u, alt: `Strona ${n}`, onclick: () => podglad(u)}); i.onerror = () => i.remove(); return i; }))] : []));
  lewy.scrollTop = 0; if (m.lat != null) rysujMape([pin(m.lat, m.lon, slownik[m.kategoria]?.[1] || "#777", m.nazwa)], true);
}

// ---------- zdjęcia, plan ----------
function mapaZdjec() {
  const z = st.d.zdjecia, lata = [...new Set(z.map(x => x[4].slice(0, 4)))].filter(Boolean).sort().reverse(), w = z.filter(x => !st.filtr || x[4].startsWith(st.filtr));
  lewy.replaceChildren(filtry([["", "Wszystkie"], ...lata.map(r => [r, r])], mapaZdjec), el("div", {className: "stan"}, el("span", {textContent: lp(w.length, "zdjęcie", "zdjęcia", "zdjęć") + " z lokalizacją"})),
    w.length ? miniatury(w.slice(0, 300)) : el("div", {className: "pusto", textContent: "Nie ma jeszcze zdjęć z tej wyspy w Przeglądarce."}));
  const g = L.markerClusterGroup({maxClusterRadius: 45, chunkedLoading: true});
  g.addLayers(w.map(x => L.marker([x[1], x[2]], {icon: L.divIcon({className: "", html: '<div class="pin" style="--kolor:var(--akcent2);width:14px;height:14px"></div>', iconSize: [14, 14]})}).bindPopup(() => el("img", {src: mini(x), onclick: () => podglad(duze(x), x)}), {minWidth: 200})));
  rysujMape([g]); if (w.length) mapa.fitBounds(g.getBounds().pad(.05));
}
const dzienPL = d => new Date(d + "T12:00").toLocaleDateString("pl-PL", {weekday: "short", day: "numeric", month: "short"});
const KOLDNI = ["#7c3aed", "#0e7490", "#c2410c", "#15803d", "#be185d", "#1d4ed8", "#a16207", "#475569"];
const TYPY = {lotnisko: ["✈", "Lotnisko"], hotel: ["🏨", "Hotel"], inne: ["📍", "Inne miejsce"]};
const uk = {godzin: 8, trudnosc: 2, tylkoNowe: true, przystanki: true, rodzaj: ""};   // jak układać wolne dni
const wyc = () => st.d.wycieczki[st.wyc];
async function zapiszW(id, v, uloz) {
  try { const o = await api("/api/wyspa", {}, {wyspa: W, wycieczka: {id, v}, ...(uloz ? {uloz} : {})}); st.d.wycieczki = o.wycieczki; if (uloz) dymek(o.ulozono ? `Ułożono: ${lp(o.ulozono, "dzień", "dni", "dni")}.` : "Nic nie pasuje do tych ustawień. Zwiększ czas albo trudność."); return true; }
  catch (e) { dymek(e.message); return false; }
}
async function zmienW(f, uloz) { const w = structuredClone(wyc()); f(w); const y = lewy.scrollTop; if (await zapiszW(st.wyc, w, uloz)) dymek(uloz ? $("dymek").textContent : "Zapisano. Telefon pokaże to po synchronizacji."); if (st.karta === "plan" && st.wyc) { wycieczka(); lewy.scrollTop = y; } }
function plan() {
  if (st.wyc && wyc()) return wycieczka(); st.wyc = null;
  const l = Object.entries(st.d.wycieczki).sort((a, b) => b[1].od.localeCompare(a[1].od)), dzis = new Date().toLocaleDateString("sv");
  const nazwa = el("input", {className: "szukaj", placeholder: `Nazwa, np. ${MADERA ? "Madera" : "Majorka"} z rodziną`}), od = el("input", {type: "date", min: "2000-01-01", ariaLabel: "Od"}), doo = el("input", {type: "date", ariaLabel: "Do"});
  od.onchange = () => { if (!doo.value || doo.value < od.value) { const d = new Date(od.value + "T12:00"); d.setDate(d.getDate() + 6); doo.value = d.toLocaleDateString("sv"); } };
  const nowa = el("div", {className: "karta"}, el("b", {textContent: "Nowa wycieczka"}), nazwa, el("div", {className: "daty"}, od, "–", doo), el("button", {className: "pr gl", textContent: "Utwórz", onclick: async () => {
    const id = "w" + Date.now().toString(36); if (await zapiszW(id, {nazwa: nazwa.value, od: od.value, do: doo.value})) { st.wyc = id; st.dzien = ""; plan(); } }}));
  lewy.replaceChildren(...l.map(([id, w]) => el("button", {className: "karta", onclick: () => { st.wyc = id; st.dzien = ""; plan(); lewy.scrollTop = 0; }}, el("b", {textContent: w.nazwa}),
      el("div", {className: "mut maly", textContent: `${data(w.od)} – ${data(w.do)} · ${lp(w.dni.length, "dzień", "dni", "dni")}${w.do < dzis ? " · zakończona" : ""}`}), el("div", {className: "maly", textContent: `Zaplanowane dni: ${w.dni.filter(d => d.przystanki.length).length} z ${w.dni.length}`}), ostrzezenieZ(w))),
    nowa, ...planyTelefonu());
  rysujMape(l.flatMap(([, w]) => mapaW(w)), l.length > 0);
}
function planyTelefonu() {   // propozycje jednego dnia ułożone w aplikacji
  const l = st.d.plany.lista || []; if (!l.length) return [];
  return [el("h3", {textContent: "Propozycje dnia z telefonu"}), ...l.map(p => el("details", {className: "karta"}, el("summary", {}, el("b", {textContent: p.tytul}), el("div", {className: "mut maly", textContent: [p.prefs?.data && data(p.prefs.data), p.zrodlo, p.pogoda].filter(Boolean).join(" · ")})), p.opis ? el("p", {textContent: p.opis}) : "",
    ...p.etapy.map(e => el("div", {className: "etap"}, el("b", {textContent: `${godz(e.przyjazd)}  ${e.nazwa}`}), el("div", {className: "mut maly", textContent: opisEtapu(e)}), e.uwaga ? el("div", {className: "maly", textContent: e.uwaga}) : "")), el("div", {className: "mut maly", textContent: `Powrót: ${godz(p.powrot)}`})))];
}
const opisEtapu = e => [e.dojazdMin && `dojazd ok. ${czas(e.dojazdMin)}`, `na miejscu ${czas(e.trwa)}`, e.powrotNaStart && `powrót do auta ok. ${czas(e.powrotNaStart)}`].filter(Boolean).join(" · ");
function mapaW(w, tylko) {
  const m = w.miejsca.map(x => L.marker([x.lat, x.lon], {icon: L.divIcon({className: "", html: `<div class="miejsce-pin">${TYPY[x.typ][0]}</div>`, iconSize: [30, 30]})}).bindTooltip(document.createTextNode(x.nazwa).textContent.replace(/[<>&]/g, " ")));
  w.dni.forEach((d, i) => { if (!d.plan || tylko && d.data !== tylko) return; const k = KOLDNI[i % KOLDNI.length], p = d.plan;
    m.push(L.polyline([[p.skad.lat, p.skad.lon], ...p.etapy.map(e => [e.lat, e.lon]), [p.dokad.lat, p.dokad.lon]], {color: k, weight: 2, dashArray: "5 7", opacity: .7}));
    p.etapy.forEach((e, n) => { const s = e.rodzaj === "szlak" && wszystkie().find(x => x.id === e.id); if (s) m.push(L.polyline(s.linie, {color: k, weight: 4, opacity: .85}));
      m.push(L.marker([e.lat, e.lon], {icon: L.divIcon({className: "", html: `<div class="nr-pin" style="--kolor:${k}">${n + 1}</div>`, iconSize: [24, 24]})}).bindTooltip(`${dzienPL(d.data)}, ${godz(e.przyjazd)} ${e.nazwa.replace(/[<>&]/g, " ")}`)); }); });
  return m;
}
// lista do wyboru przystanku: szlaki, ciekawe miejsca, przewodnik i własne miejsca wycieczki
const doWyboru = w => [...wszystkie().map(s => ["szlak", s.id, `${s.ref ? s.ref + " " : ""}${s.nazwa}`]), ...st.d.miejsca.map(m => ["miejsce", m.id, m.nazwa]), ...w.miejsca.filter(m => m.typ === "inne").map(m => ["wlasne", m.id, m.nazwa]), ...st.d.przewodnik.filter(m => m.lat != null).map(m => ["miejsce", String(m.id), m.nazwa])];
function wybor(op, w, na, opis) { const s = el("select", {onchange: () => na(s.value), ariaLabel: opis}, op.map(([k, n]) => el("option", {value: k, textContent: n}))); s.value = w; return s; }
function wycieczka() {
  const w = wyc(), pole = (typ, k, opis) => el("input", {type: typ, value: w[k], ariaLabel: opis, onchange: e => zmienW(x => { x[k] = e.target.value; })});
  const wyniki = el("div"), q = el("input", {className: "szukaj", placeholder: "Nazwa hotelu lub miejsca, link z Map Google, współrzędne"}), typ = wybor(Object.entries(TYPY).map(([k, n]) => [k, n[1]]), w.miejsca.some(m => m.typ === "hotel") ? "inne" : "hotel", () => {}, "Rodzaj miejsca");
  const dodaj = m => zmienW(x => { x.miejsca.push({id: "m" + Date.now().toString(36), typ: typ.value, nazwa: m.nazwa || (typ.value === "inne" ? "Moje miejsce" : TYPY[typ.value][1]), lat: m.lat, lon: m.lon});
    if (typ.value === "hotel" && !x.miejsca.slice(0, -1).some(y => y.typ === "hotel")) for (const d of x.dni) { d.skad = d.dokad = ""; } });      // pierwszy hotel: dni zaczynają się i kończą w nim
  const szukaj = async () => { if (q.value.trim().length < 3) return; wyniki.replaceChildren("Szukam…");
    try { const o = await api("/api/wyspa", {}, {wyspa: W, szukaj: q.value}); wyniki.replaceChildren(...(o.miejsca.length ? o.miejsca.map(m => el("button", {className: "karta", onclick: () => dodaj(m)}, el("b", {textContent: "+ " + (m.nazwa || "Wklejone miejsce")}), el("div", {className: "mut maly", textContent: m.adres}))) : ["Nic nie znaleziono. Wklej link z Map Google albo wskaż miejsce na mapie."])); }
    catch (e) { wyniki.replaceChildren(e.message); } };
  q.onkeydown = e => { if (e.key === "Enter") szukaj(); };
  const naMapie = el("button", {className: "pr", textContent: "Wskaż na mapie", onclick: () => { dymek("Kliknij miejsce na mapie."); $("mapa").classList.add("celuj"); mapa.off("click"); mapa.once("click", e => { $("mapa").classList.remove("celuj"); if (st.wyc && wyc() === w) dodaj({nazwa: q.value.trim(), lat: e.latlng.lat, lon: e.latlng.lng}); }); }});
  const ust = (k, op, opis) => wybor(op, String(uk[k]), v => { uk[k] = isNaN(v) || v === "" ? v : +v; }, opis), pt = (k, t) => el("label", {className: "maly"}, el("input", {type: "checkbox", checked: uk[k], onchange: e => { uk[k] = e.target.checked; }}), " " + t);
  lewy.replaceChildren(el("button", {className: "link", textContent: "← Wszystkie wycieczki", onclick: () => { st.wyc = null; plan(); lewy.scrollTop = 0; }}),
    Object.assign(pole("text", "nazwa", "Nazwa wycieczki"), {className: "tytul-w"}), el("div", {className: "daty"}, pole("date", "od", "Od"), "–", pole("date", "do", "Do"), MADERA && el("label", {className: "maly"}, "Osoby ", el("input", {type: "number", min: 1, max: 12, value: w.osob, onchange: e => zmienW(x => { x.osob = +e.target.value; })}))),
    ostrzezenieZ(w), el("h3", {textContent: "Lotnisko, hotel i Twoje miejsca"}), ...(w.miejsca.some(m => m.typ === "hotel") ? [] : [el("p", {className: "uwaga", textContent: "Dodaj hotel, żeby dojazdy liczyły się od niego."})]),
    ...w.miejsca.map(m => el("div", {className: "miejsce-w"}, el("span", {textContent: TYPY[m.typ][0]}), el("input", {value: m.nazwa, ariaLabel: "Nazwa miejsca", onchange: e => zmienW(x => { x.miejsca.find(y => y.id === m.id).nazwa = e.target.value; })}),
      el("a", {className: "link", textContent: "Pinezka ↗", href: pinezka(m.lat, m.lon), target: "_blank", rel: "noopener"}), el("button", {className: "link", textContent: "✕", title: "Usuń", "aria-label": `Usuń ${m.nazwa}`, onclick: () => zmienW(x => { x.miejsca = x.miejsca.filter(y => y.id !== m.id); })}))),
    el("div", {className: "karta"}, el("b", {textContent: "Dodaj miejsce"}), q, el("div", {className: "przyc"}, typ, el("button", {className: "pr gl", textContent: "Szukaj", onclick: szukaj}), naMapie), wyniki),
    el("h3", {textContent: "Dni"}), el("div", {className: "karta"}, el("b", {textContent: "Ułóż wolne dni za mnie"}), el("div", {className: "przyc"}, ust("godzin", [4, 5, 6, 7, 8, 9, 10, 11].map(h => [String(h), `do ${h} h dziennie`]), "Czas na dzień"), ust("trudnosc", [["1", "Łatwe"], ["2", "Do średnich"], ["3", "Wszystkie"]], "Trudność"), !MADERA && ust("rodzaj", [["", "Pieszo i trail"], ["pieszy", "Pieszo"], ["trail", "Trail"]], "Rodzaj")),
      pt("tylkoNowe", "Tylko nieprzebyte szlaki"), el("br"), pt("przystanki", "Widoki, jedzenie i ciekawe miejsca po drodze"), el("div", {className: "przyc"}, el("button", {className: "pr gl", textContent: "Ułóż wolne dni", onclick: e => { e.target.disabled = true; e.target.textContent = "Układam…"; zmienW(() => {}, {...uk}); }})), el("div", {className: "mut maly", textContent: "Dzień przylotu i odlotu zostają wolne, ułożysz je osobno. Szlaki się nie powtarzają."})),
    ...w.dni.map((d, i) => dzienW(w, d, i)),
    el("div", {className: "przyc"}, el("button", {className: "pr", textContent: "Pobierz pinezki (KML)", title: "Plik do Moich Map Google: mymaps.google.com → Utwórz → Importuj", onclick: () => kml(w)}), el("button", {className: "pr", textContent: "Usuń wycieczkę", onclick: async e => { const b = e.target; if (!b.dataset.pewne) { b.dataset.pewne = 1; b.textContent = "Na pewno usunąć, także z telefonu?"; setTimeout(() => { delete b.dataset.pewne; b.textContent = "Usuń wycieczkę"; }, 5000); } else if (await zapiszW(st.wyc, null)) { st.wyc = null; plan(); } }})),
    el("p", {className: "mut maly", textContent: "Dojazdy to szacunek z odległości, bez korków. Prognoza: Open-Meteo, do 15 dni naprzód. Wyszukiwanie: OpenStreetMap."}));
  rysujMape(mapaW(w, st.dzien), true);
}
let niesiony = null;
function dzienW(w, d, i) {
  const p = d.plan, otw = st.dzien === d.data, k = KOLDNI[i % KOLDNI.length], zm = (f, u) => zmienW(x => f(x.dni[i], x), u), m = w.miejsca.map(x => [x.id, `${TYPY[x.typ][0]} ${x.nazwa}`]);
  const wstaw = (n) => { if (!niesiony) return; const [a, b] = niesiony; niesiony = null; zmienW(x => { const [y] = x.dni[a].przystanki.splice(b, 1), c = x.dni[i].przystanki; if (!c.some(z => z.id === y.id)) c.splice(a === i && b < n ? n - 1 : n, 0, y); }); };
  const kar = el("div", {className: "karta dzien-w", style: `--k:${k}`}, el("button", {className: "dzien-g", onclick: () => { st.dzien = otw ? "" : d.data; const y = lewy.scrollTop; wycieczka(); lewy.scrollTop = y; }, "aria-expanded": String(otw)}, el("b", {textContent: `${dzienPL(d.data)} · ${p ? p.tytul : i === 0 ? "Przylot" : i === w.dni.length - 1 ? "Odlot" : "wolny dzień"}`}),
    p ? el("div", {className: "mut maly", textContent: [`${godz(d.wyjazd)}–${godz(p.powrot)}`, p.pogoda, p.kosztOsoba && `szlaki: ${(p.kosztOsoba * w.osob).toLocaleString("pl-PL", {minimumFractionDigits: 2})} €`].filter(Boolean).join(" · ")}) : null));
  kar.ondragover = e => { if (niesiony) e.preventDefault(); }; kar.ondrop = e => { e.preventDefault(); wstaw(d.przystanki.length); };
  if (!otw) return kar;
  const wsz = doWyboru(w), lista = el("datalist", {id: "do-wyboru"}, wsz.map(x => el("option", {value: x[2]}))), pole = el("input", {className: "szukaj", placeholder: "Dodaj szlak albo miejsce…"}); pole.setAttribute("list", "do-wyboru");
  pole.onchange = () => { const x = wsz.find(y => y[2] === pole.value); if (x) zm(y => { if (!y.przystanki.some(z => z.id === x[1])) y.przystanki.push({rodzaj: x[0], id: x[1]}); }); };
  const cz = el("input", {type: "time", value: String(Math.floor(d.wyjazd / 60)).padStart(2, "0") + ":" + String(d.wyjazd % 60).padStart(2, "0"), ariaLabel: "Godzina wyjazdu", onchange: () => { const [g, mi] = cz.value.split(":"); if (cz.value) zm(y => { y.wyjazd = g * 60 + +mi; }); }});
  kar.append(el("div", {className: "dzien-u"}, el("label", {}, "Wyjazd ", cz), el("label", {}, "z ", wybor(m, d.skad, v => zm(y => { y.skad = v; }), "Skąd")), el("label", {}, "do ", wybor(m, d.dokad, v => zm(y => { y.dokad = v; }), "Dokąd"))),
    ...(p ? p.etapy : []).map((e, n) => { const x = el("div", {className: "etap", draggable: true}, el("b", {textContent: `${godz(e.przyjazd)}  ${e.nazwa}`}), el("div", {className: "mut maly", textContent: opisEtapu(e)}), e.rodzaj === "szlak" && wszystkie().find(s => s.id === e.id)?.otwarty === false ? el("span", {className: "zn zle", textContent: "Zamknięty"}) : "",
        el("div", {className: "etap-a"}, e.rodzaj === "szlak" ? el("button", {className: "link", textContent: "Szlak", onclick: () => otworzSzlak(e.id)}) : null, el("a", {className: "link", textContent: "Pinezka ↗", href: pinezka(e.lat, e.lon), target: "_blank", rel: "noopener"}),
          el("label", {className: "maly mut"}, el("input", {type: "number", min: 5, max: 900, step: 5, value: e.trwa, ariaLabel: "Minuty na miejscu", onchange: ev => zm(y => { y.przystanki.find(z => z.id === e.id).trwa = +ev.target.value; })}), " min"),
          el("button", {className: "link", textContent: "↑", title: "Wcześniej", disabled: !n, onclick: () => zm(y => { const c = y.przystanki, a = c.findIndex(z => z.id === e.id); c.splice(a - 1, 0, c.splice(a, 1)[0]); })}), el("button", {className: "link", textContent: "↓", title: "Później", disabled: n === p.etapy.length - 1, onclick: () => zm(y => { const c = y.przystanki, a = c.findIndex(z => z.id === e.id); c.splice(a + 1, 0, c.splice(a, 1)[0]); })}),
          el("button", {className: "link", textContent: "✕", title: "Usuń z dnia", onclick: () => zm(y => { y.przystanki = y.przystanki.filter(z => z.id !== e.id); })})));
      const nr = d.przystanki.findIndex(z => z.id === e.id); x.ondragstart = ev => { niesiony = [i, nr]; ev.dataTransfer.effectAllowed = "move"; ev.dataTransfer.setData("text/plain", e.nazwa); }; x.ondragend = () => { niesiony = null; }; x.ondragover = ev => { if (niesiony) ev.preventDefault(); }; x.ondrop = ev => { ev.preventDefault(); ev.stopPropagation(); wstaw(nr); }; return x; }),
    p ? el("div", {className: "mut maly", textContent: `Powrót: ${godz(p.powrot)} (${p.dokad.nazwa})`}) : "", ...(p ? p.ostrzezenia : []).map(o => el("p", {className: "maly", textContent: "⚠ " + o})), pole, lista,
    el("div", {className: "przyc"}, el("button", {className: "pr", textContent: d.przystanki.length ? "Ułóż inaczej" : "Ułóż ten dzień", onclick: e => { e.target.disabled = true; zmienW(() => {}, {...uk, dzien: d.data, pomin: d.przystanki.map(z => z.id)}); }}),
      p && el("a", {className: "pr", textContent: "Cała trasa ↗", href: `https://www.google.com/maps/dir/?api=1&origin=${p.skad.lat},${p.skad.lon}&destination=${p.dokad.lat},${p.dokad.lon}&waypoints=${p.etapy.map(e => `${e.lat},${e.lon}`).join("%7C")}&travelmode=driving`, target: "_blank", rel: "noopener"}),
      d.przystanki.length ? el("button", {className: "pr", textContent: "Wyczyść", onclick: () => zm(y => { y.przystanki = []; })}) : null));
  return kar;
}
function doPlanu(rodzaj, id) {   // „Dodaj do planu” przy szlaku i miejscu
  const op = Object.entries(st.d.wycieczki).filter(([, w]) => w.do >= new Date().toLocaleDateString("sv")).flatMap(([k, w]) => w.dni.map((d, i) => [`${k}|${i}`, `${w.nazwa}: ${dzienPL(d.data)}`]));
  if (!op.length) return null;
  const s = wybor([["", "+ Dodaj do planu…"], ...op], "", async v => { const [k, i] = v.split("|"); if (!v) return; const w = structuredClone(st.d.wycieczki[k]), c = w.dni[i].przystanki; if (!c.some(x => x.id === id)) c.push({rodzaj, id}); if (await zapiszW(k, w)) dymek("Dodano do planu."); s.value = ""; }, "Dodaj do planu"); s.className = "pr"; return s;
}
function kml(w) {
  const x = t => String(t).replace(/[<>&"']/g, c => `&#${c.charCodeAt(0)};`), p = (n, o, la, lo) => `<Placemark><name>${x(n)}</name><description>${x(o)}</description><Point><coordinates>${lo},${la},0</coordinates></Point></Placemark>`;
  const t = `<?xml version="1.0" encoding="UTF-8"?><kml xmlns="http://www.opengis.net/kml/2.2"><Document><name>${x(w.nazwa)}</name><Folder><name>Miejsca</name>${w.miejsca.map(m => p(m.nazwa, TYPY[m.typ][1], m.lat, m.lon)).join("")}</Folder>` +
    w.dni.filter(d => d.plan).map(d => `<Folder><name>${x(dzienPL(d.data))}</name>${d.plan.etapy.map((e, i) => p(`${i + 1}. ${e.nazwa}`, `${godz(e.przyjazd)}, ${opisEtapu(e)}`, e.lat, e.lon)).join("")}</Folder>`).join("") + "</Document></kml>";
  const a = el("a", {href: URL.createObjectURL(new Blob([t], {type: "application/vnd.google-earth.kml+xml"})), download: w.nazwa.replace(/[^\p{L}\p{N} _-]/gu, "") + ".kml"}); a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}

// ---------- całość ----------
const EKRANY = {szlaki: listaSzlakow, przebyte: listaPrzebytych, odkryj: () => listaMiejsc(st.d.miejsca, DZIALY, m => otworzMiejsce(m, DZIALY), "Szukaj miejsca"),
  przewodnik: () => st.d.przewodnik.length ? listaMiejsc(st.d.przewodnik, KAT, m => otworzMiejsce(m, KAT), "Szukaj w przewodniku") : (rysujMape([]), lewy.replaceChildren(el("div", {className: "pusto", textContent: "Nie ma przewodnika. Wczytaj plik PDF: Podróże → Dane i zdjęcia → Przewodnik PDF."}))), zdjecia: mapaZdjec, plan};
function wroc() { st.szlak = st.miejsce = null; EKRANY[st.karta](); lewy.scrollTop = st.przew || 0; }
function karta(k) { st.karta = k; st.wyc = null; mapa.off("click"); $("mapa").classList.remove("celuj"); st.filtr = st.q = ""; st.szlak = st.miejsce = null; for (const b of $("karty").children) b.setAttribute("aria-selected", b.dataset.k === k); lewy.scrollTop = 0; EKRANY[k](); }
lewy.addEventListener("scroll", () => { if (!st.szlak && !st.miejsce) st.przew = lewy.scrollTop; }, {passive: true});
function postep() { const n = st.d.pr.filter(przebyty).length; $("postep").hidden = false; $("postep").style.setProperty("--p", 100 * n / st.d.pr.length + "%"); $("postep").lastElementChild.textContent = `${n} z ${st.d.pr.length} przebytych`; }
$("karty").append(...KARTY.map(([k, n]) => { const b = el("button", {textContent: n, onclick: () => karta(k), role: "tab"}); b.dataset.k = k; return b; }));
async function wczytaj(cicho) { try { const d = await api("/api/wyspa", {w: W}); st.d = d; postep(); if (!cicho) karta("szlaki"); else if (!st.szlak && !st.miejsce) EKRANY[st.karta](); } catch (e) { lewy.replaceChildren(el("div", {className: "pusto", textContent: e.message})); } }
window.addEventListener("message", e => { if (e.source === window.parent && e.data === "wyspa-pokazana" && st.d) wczytaj(true); });   // wracasz do zakładki — świeże dane z telefonu
wczytaj();
