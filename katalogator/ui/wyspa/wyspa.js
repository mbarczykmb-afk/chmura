// 🌴 Moja Madera / Moja Majorka na komputerze — te same szlaki, miejsca, oznaczenia i plan co w aplikacjach na telefonie.
"use strict";
const P = new URLSearchParams(location.search), T = P.get("t") || "", W = P.get("w") === "majorka" ? "majorka" : "madera";
history.replaceState(null, "", location.pathname + "?w=" + W);   // klucz nie zostaje w adresie
const MADERA = W === "madera", $ = i => document.getElementById(i);
document.documentElement.dataset.wyspa = W; document.title = $("tytul").textContent = MADERA ? "Moja Madera" : "Moja Majorka";
const st = {d: null, karta: "szlaki", filtr: "", q: "", szlak: null, miejsce: null};
const KARTY = [["szlaki", MADERA ? "Szlaki PR" : "Trasy"], ["przebyte", "Przebyte"], ["odkryj", "Odkryj"], ["przewodnik", MADERA ? "Couple Away" : "Przewodnik"], ["zdjecia", "Zdjęcia"], ["plan", "Plan dnia"]];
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
let dymZegar; function dymek(t) { $("dymek").textContent = t; $("dymek").hidden = false; clearTimeout(dymZegar); dymZegar = setTimeout(() => { $("dymek").hidden = true; }, 5000); }
const mini = z => url("/api/g/miniatura", {id: z[0], z: st.d.zbior});
function podglad(src) { $("podglad").firstElementChild.src = src; $("podglad").hidden = false; }
$("podglad").onclick = () => { $("podglad").hidden = true; };
document.addEventListener("keydown", e => { if (e.key !== "Escape") return; if (!$("podglad").hidden) $("podglad").hidden = true; else if (st.szlak || st.miejsce) wroc(); });
const duze = z => z[3] ? mini(z) : url("/api/g/podglad", {id: z[0], z: st.d.zbior});

// ---------- znaczenie przejścia (jak w aplikacji) ----------
const przebyty = s => ["slad", "recznie"].includes(s.przejscie.dowod), prawdop = s => ["zdjecia", "marsz"].includes(s.przejscie.dowod);
const kmRazem = s => s.tamIzPowrotem ? s.km * 2 : s.km;
const wszystkie = () => [...st.d.pr, ...st.d.inne];
function znaczki(s) {
  const w = [], zn = (t, k) => w.push(el("span", {className: "zn " + k, textContent: t}));
  if (s.rodzaj) zn(s.rodzaj === "trail" ? "Trail" : "Pieszo", s.rodzaj === "trail" ? "uw" : "ok");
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
const kolorSzlaku = s => przebyty(s) ? "#7c3aed" : MADERA && s.ref && !s.otwarty ? "#dc2626" : s.rodzaj === "trail" ? "#e8743b" : MADERA ? "#1f6b45" : "#0e6a8a";
function rysujMape(warstwy, zakres) {
  warstwa.remove(); warstwa = L.layerGroup(warstwy).addTo(mapa);
  if (zakres) { const g = L.featureGroup(warstwy.filter(x => x.getBounds || x.getLatLng)); if (g.getLayers().length) mapa.fitBounds(g.getBounds().pad(.12), {maxZoom: 15}); }
}
const linia = (s, grubo) => L.polyline(s.linie, {color: kolorSzlaku(s), weight: grubo ? 6 : 4, opacity: .85}).bindTooltip(`${s.ref || ""} ${s.nazwa}`).on("click", () => otworzSzlak(s.id));
const pin = (lat, lon, kolor, t, klik) => { const m = L.marker([lat, lon], {icon: L.divIcon({className: "", html: `<div class="pin" style="--kolor:${kolor};width:16px;height:16px"></div>`, iconSize: [16, 16]})}); m.bindTooltip(document.createTextNode(t).textContent.replace(/[<>&]/g, " ")); if (klik) m.on("click", klik); return m; };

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
  const F = [["", "Wszystkie"], ...(MADERA ? [["otwarte", "Otwarte"]] : [["pieszy", "Piesze"], ["trail", "Trail"]]), ["nowe", "Do przejścia"], ["latwe", "Łatwe"], ["krotkie", "Do 2 godzin"], ["inne", MADERA ? "Inne trasy" : "GR 221 i inne"]];
  const f = st.filtr, l = (f === "inne" ? st.d.inne : st.d.pr).filter(s => (!st.q || pasuje(s.ref || "", s.nazwa, s.start || "", s.meta || "", s.opis || "")) &&
    (f === "otwarte" ? s.otwarty : f === "pieszy" || f === "trail" ? s.rodzaj === f : f === "nowe" ? !przebyty(s) : f === "latwe" ? s.trudnosc === 1 : f === "krotkie" ? s.czasMin <= 120 : true));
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
  lewy.replaceChildren(el("p", {}, el("b", {textContent: `${pr.length} z ${st.d.pr.length} ${MADERA ? "szlaków PR" : "tras"}`}), st.d.wyprawy.length ? ` · ${lp(st.d.wyprawy.length, "wyjazd", "wyjazdy", "wyjazdów")}: ${st.d.wyprawy.map(w => `${w.tytul} (${w.od.slice(0, 4)})`).join(", ")}` : ""),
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
      el("div", {}, el("b", {textContent: s.czasMin ? czas(s.czasMin) : "–"}), el("span", {className: "mut maly", textContent: s.rodzaj === "trail" ? "czas biegu" : "czas przejścia"})),
      el("div", {}, el("b", {textContent: ["–", "łatwy", "średni", "trudny"][s.trudnosc || 0]}), el("span", {className: "mut maly", textContent: s.przewyzszenie ? `+${s.przewyzszenie} m podejść` : "trudność"}))),
    el("div", {className: "przyc"}, start && el("a", {className: "pr gl", textContent: "Dojazd ↗", href: nawiguj(start.lat, start.lon), target: "_blank", rel: "noopener"}), MADERA && s.platny && el("a", {className: "pr", textContent: "Zarezerwuj ↗", href: "https://simplifica.madeira.gov.pt/services/78-82-259", target: "_blank", rel: "noopener"})),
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
    foto.append(el("h3", {textContent: `Twoje zdjęcia przy szlaku (${z.zdjecia.length})`}), el("div", {className: "minis"}, z.zdjecia.slice(0, 60).map(x => el("img", {loading: "lazy", src: mini(x), title: x[4].replace("T", " "), onclick: () => podglad(duze(x))}))));
  } catch (e) { /* bez zdjęć */ }
}

// ---------- miejsca: Odkryj i przewodnik ----------
function listaMiejsc(l, slownik, otworz, podp) {
  const uz = [...new Set(l.map(m => m.kategoria))].filter(k => slownik[k]), w = l.filter(m => (!st.filtr || m.kategoria === st.filtr) && (!st.q || pasuje(m.nazwa, m.opis || "", m.region || "")));
  const na = () => listaMiejsc(l, slownik, otworz, podp);
  lewy.replaceChildren(szukajka(podp, na), filtry([["", "Wszystko"], ...Object.keys(slownik).filter(k => uz.includes(k)).map(k => [k, slownik[k][0]])], na), el("div", {className: "stan"}, el("span", {textContent: lp(w.length, "miejsce", "miejsca", "miejsc")})),
    ...w.map(m => el("button", {className: "karta", onclick: () => otworz(m)}, el("b", {textContent: m.nazwa}), el("div", {className: "maly", style: `color:color-mix(in srgb,${slownik[m.kategoria]?.[1] || "#777"} 70%,var(--kat-fg))`, textContent: [slownik[m.kategoria]?.[0], m.region, "€".repeat(m.ceny || 0)].filter(Boolean).join(" · ")}), el("div", {className: "mut maly", textContent: (m.opis || "").slice(0, 110) + ((m.opis || "").length > 110 ? "…" : "")}))));
  rysujMape(w.filter(m => m.lat != null).map(m => pin(m.lat, m.lon, slownik[m.kategoria]?.[1] || "#777", m.nazwa, () => otworz(m))), true);
}
function otworzMiejsce(m, slownik) {
  st.miejsce = m; st.szlak = null;
  lewy.replaceChildren(el("button", {className: "link", textContent: "← Wróć do listy", onclick: wroc}), el("h2", {textContent: m.nazwa}), el("div", {className: "mut", textContent: [slownik[m.kategoria]?.[0], m.region, m.km && km(m.km), m.czas, "€".repeat(m.ceny || 0)].filter(Boolean).join(" · ")}),
    m.lat != null ? el("div", {className: "przyc"}, el("a", {className: "pr gl", textContent: "Nawiguj ↗", href: nawiguj(m.lat, m.lon), target: "_blank", rel: "noopener"})) : "", el("p", {textContent: m.opis || "", style: "white-space:pre-line"}),
    ...(m.strony && m.strony.length ? [el("h3", {textContent: "Strony przewodnika"}), el("div", {className: "strony"}, m.strony.map(n => { const u = url("/api/wyspa/strona", {w: W, nr: n}), i = el("img", {loading: "lazy", src: u, alt: `Strona ${n}`, onclick: () => podglad(u)}); i.onerror = () => i.remove(); return i; }))] : []));
  lewy.scrollTop = 0; if (m.lat != null) rysujMape([pin(m.lat, m.lon, slownik[m.kategoria]?.[1] || "#777", m.nazwa)], true);
}

// ---------- zdjęcia, plan ----------
function mapaZdjec() {
  const z = st.d.zdjecia, lata = [...new Set(z.map(x => x[4].slice(0, 4)))].filter(Boolean).sort().reverse(), w = z.filter(x => !st.filtr || x[4].startsWith(st.filtr));
  lewy.replaceChildren(filtry([["", "Wszystkie"], ...lata.map(r => [r, r])], mapaZdjec), el("div", {className: "stan"}, el("span", {textContent: lp(w.length, "zdjęcie", "zdjęcia", "zdjęć") + " z lokalizacją"})),
    w.length ? el("div", {className: "minis"}, w.slice(0, 300).map(x => el("img", {loading: "lazy", src: mini(x), title: x[4].replace("T", " "), onclick: () => podglad(duze(x))}))) : el("div", {className: "pusto", textContent: "Nie ma jeszcze zdjęć z tej wyspy w Przeglądarce."}));
  const g = L.markerClusterGroup({maxClusterRadius: 45, chunkedLoading: true});
  g.addLayers(w.map(x => L.marker([x[1], x[2]], {icon: L.divIcon({className: "", html: '<div class="pin" style="--kolor:var(--akcent2);width:14px;height:14px"></div>', iconSize: [14, 14]})}).bindPopup(() => el("img", {src: mini(x), onclick: () => podglad(duze(x))}), {minWidth: 200})));
  rysujMape([g]); if (w.length) mapa.fitBounds(g.getBounds().pad(.05));
}
function plan() {
  const l = st.d.plany.lista || [];
  lewy.replaceChildren(...(l.length ? l.map(p => el("div", {className: "karta"}, el("b", {textContent: p.tytul}), el("div", {className: "mut maly", textContent: [p.prefs?.data && data(p.prefs.data), p.zrodlo, p.pogoda].filter(Boolean).join(" · ")}), p.opis ? el("p", {textContent: p.opis}) : "",
    ...p.etapy.map(e => el("div", {className: "etap"}, el("b", {textContent: `${godz(e.przyjazd)}  ${e.nazwa}`}), el("div", {className: "mut maly", textContent: [e.dojazdMin && `dojazd ok. ${e.dojazdMin} min`, `na miejscu ${czas(e.trwa)}`].filter(Boolean).join(" · ")}), e.uwaga ? el("div", {className: "maly", textContent: e.uwaga}) : "", e.rodzaj === "szlak" ? el("button", {className: "link", textContent: "Zobacz szlak", onclick: () => otworzSzlak(e.id)}) : "")),
    el("div", {className: "mut maly", textContent: `Powrót: ${godz(p.powrot)}`}), ...(p.ostrzezenia || []).map(o => el("p", {className: "maly", textContent: "⚠ " + o})))) : [el("div", {className: "pusto", textContent: `Nie ma jeszcze planu. Ułóż go w aplikacji ${MADERA ? "Moja Madera" : "Moja Majorka"} na telefonie (Plan dnia), a po synchronizacji pokaże się też tutaj.`})]));
  const w = l.flatMap(p => p.etapy.flatMap(e => { const s = wszystkie().find(x => x.id === e.id); return [s && linia(s), pin(e.lat, e.lon, "#7c3aed", `${godz(e.przyjazd)} ${e.nazwa}`)].filter(Boolean); }));
  rysujMape(w, w.length > 0);
}

// ---------- całość ----------
const EKRANY = {szlaki: listaSzlakow, przebyte: listaPrzebytych, odkryj: () => listaMiejsc(st.d.miejsca, DZIALY, m => otworzMiejsce(m, DZIALY), "Szukaj miejsca"),
  przewodnik: () => st.d.przewodnik.length ? listaMiejsc(st.d.przewodnik, KAT, m => otworzMiejsce(m, KAT), "Szukaj w przewodniku") : (rysujMape([]), lewy.replaceChildren(el("div", {className: "pusto", textContent: "Nie ma przewodnika. Wczytaj plik PDF: Podróże → Dane i zdjęcia → Przewodnik PDF."}))), zdjecia: mapaZdjec, plan};
function wroc() { st.szlak = st.miejsce = null; EKRANY[st.karta](); lewy.scrollTop = st.przew || 0; }
function karta(k) { st.karta = k; st.filtr = st.q = ""; st.szlak = st.miejsce = null; for (const b of $("karty").children) b.setAttribute("aria-selected", b.dataset.k === k); lewy.scrollTop = 0; EKRANY[k](); }
lewy.addEventListener("scroll", () => { if (!st.szlak && !st.miejsce) st.przew = lewy.scrollTop; }, {passive: true});
function postep() { const n = st.d.pr.filter(przebyty).length; $("postep").hidden = false; $("postep").style.setProperty("--p", 100 * n / st.d.pr.length + "%"); $("postep").lastElementChild.textContent = `${n} z ${st.d.pr.length} przebytych`; }
$("karty").append(...KARTY.map(([k, n]) => { const b = el("button", {textContent: n, onclick: () => karta(k), role: "tab"}); b.dataset.k = k; return b; }));
async function wczytaj(cicho) { try { const d = await api("/api/wyspa", {w: W}); st.d = d; postep(); if (!cicho) karta("szlaki"); else if (!st.szlak && !st.miejsce) EKRANY[st.karta](); } catch (e) { lewy.replaceChildren(el("div", {className: "pusto", textContent: e.message})); } }
window.addEventListener("message", e => { if (e.source === window.parent && e.data === "wyspa-pokazana" && st.d) wczytaj(true); });   // wracasz do zakładki — świeże dane z telefonu
wczytaj();
