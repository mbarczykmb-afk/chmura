// ☀ Dziś: po starcie tylko to, co ważne. Wspomnienia z tego dnia i sprawy do załatwienia, każda z jednym przyciskiem.
// Niżej: licznik użycia (zostaje na tym komputerze) i chowanie rzadko używanych zakładek do „Więcej”.
"use strict";

const dz = {sprawy: null};
const AKCJE_DZIS = {
  kontrola: () => doUstawien("ust-samokontrola")(), "kopia-ustaw": () => doUstawien("ust-kopia")(),
  kopia: () => startKopii("/api/kopia/start"), proba: () => startKopii("/api/kopia/proba"), sprawdz: () => startKopii("/api/kopia/sprawdz"),
  odswiez: () => rysujSprawy(), nowe: wPrzegladarce("&nowe=1"), porzadkowanie: klikTryb("porzadkowanie"), przegladarka: klikTryb("przegladarka"),
  osoby: wPrzegladarce("&widok=osoby"), podroze: klikTryb("podroze"), strava: () => polaczStrave(), znikniete: () => oknoZniknietych(),
};
const zostajeNaDzis = new Set(["kopia", "proba", "sprawdz", "odswiez", "strava"]);

function otworzDzis() {
  $("pomoc-menu").hidden = true; zamknijUstawienia(); zamknijPodroze(); zamknijWyspe();
  if (!$("galeria-nakladka").hidden) { zamknijGalerie(); trybGalerii = false; }
  scrollTo(0, 0); wysokoscNaglowka(); $("strona-dzis").hidden = false; trybDzis = true; oznaczTryby();
  const d = new Date().toLocaleDateString("pl-PL", {weekday: "long", day: "numeric", month: "long"});
  $("dz-data").textContent = d[0].toUpperCase() + d.slice(1);
  if (!$("dz-pole").firstChild) $("dz-pole").append(poleWszystko());
  rysujWspomnienia(); rysujSprawy();
}
async function rysujWspomnienia() {
  const m = $("dz-wspomnienia"), dzis = new Date().toDateString(); if (m.dataset.dzien === dzis) return;
  let w; try { w = await api("/api/dzis?co=wspomnienia"); } catch (e) { return; }
  m.dataset.dzien = dzis; m.replaceChildren();
  if (!w.pliki.length) {
    if (!w.najblizszy) return;
    const [mies, dzien] = w.najblizszy.md.split("-"), kiedy = new Date(2024, mies - 1, dzien).toLocaleDateString("pl-PL", {day: "numeric", month: "long"});
    m.append(el("p", {className: "dz-pusto"}, "Z tego dnia nie masz zdjęć sprzed lat. Najbliższe są z ", el("button", {className: "dz-link", textContent: kiedy, on: {click: () => wPrzegladarce("&dzien=" + w.najblizszy.md)()}}), "."));
    return;
  }
  const lata = new Map(); for (const p of w.pliki) { const r = p.data.slice(0, 4); lata.has(r) ? lata.get(r).push(p) : lata.set(r, [p]); }
  const tasma = el("div", {className: "dz-tasma"}); tasma.tabIndex = 0; tasma.setAttribute("aria-label", "Zdjęcia z tego dnia sprzed lat");
  for (const [rok, pliki] of lata) {
    const ile = (w.lata.find(x => String(x.rok) === rok) || {}).lat_temu;
    tasma.append(el("figure", {}, el("div", {}, ...pliki.map(p => el("button", {title: p.nazwa, on: {click: wPrzegladarce(`&dzien=1&pokaz=${p.id}`)}},
      el("img", {alt: `Zdjęcie z ${rok} roku`, src: `/api/g/miniatura?id=${p.id}&srednia=1&z=przegladarka&t=${encodeURIComponent(TOKEN)}`, on: {error: e => { const b = e.target.parentElement, f = b.closest("figure"); b.remove(); if (!f.querySelector("img")) f.remove(); }}}),
      ...(p.rodzaj === "film" ? [el("i", {className: "dz-film", textContent: "▶"})] : [])))),
    el("figcaption", {}, el("b", {textContent: rok}), ile ? ` ${ile} ${ile === 1 ? "rok" : ile % 10 > 1 && ile % 10 < 5 && (ile % 100 < 12 || ile % 100 > 14) ? "lata" : "lat"} temu` : "")));
  }
  m.append(tasma);
  if (w.razem > w.pliki.length) m.append(el("button", {className: "dz-link", textContent: `Wszystkie z tego dnia: ${w.razem.toLocaleString("pl-PL")}`, on: {click: wPrzegladarce("&dzien=1")}}));
}
async function rysujSprawy() {
  const m = $("dz-sprawy"), nr = dz.nr = (dz.nr || 0) + 1, kolej = []; if (!m.firstChild) m.append(el("p", {className: "dz-pusto", textContent: "Sprawdzam, co czeka…"}));
  // gotowe sprawy od razu, reszta dochodzi pod spodem; przy odświeżaniu stara lista zostaje do końca sprawdzania
  for (let dalej = ""; ; dalej = "?dalej=1") {
    let w; try { w = await api("/api/dzis" + dalej); } catch (e) { if (nr === dz.nr && !kolej.length) m.replaceChildren(el("p", {className: "dz-pusto", textContent: e.message})); return; }
    if (nr !== dz.nr) return;
    const nowe = w.sprawy.filter(x => !kolej.includes(x.id)).map(x => x.id);
    if (!w.licze || !dz.sprawy && nowe.length) {
      if (!dz.sprawy) { kolej.push(...nowe); w.sprawy.sort((a, b) => kolej.indexOf(a.id) - kolej.indexOf(b.id)); }   // bez przesuwania tego, w co ktoś właśnie klika
      pokazSprawy(m, w);
    }
    if (!w.licze) { dz.sprawy = w.sprawy; return; }
    await new Promise(r => setTimeout(r, 700));
  }
}
function pokazSprawy(m, {sprawy: s, kopia, licze}) {
  if (!s.length) { m.replaceChildren(el("p", {className: "dz-ok"}, el("b", {textContent: "Wszystko załatwione."}), kopia ? " Zdjęcia mają kopię i nic na Ciebie nie czeka." : " Nic na Ciebie nie czeka.")); return; }
  m.replaceChildren(el("h3", {textContent: "Do zrobienia"}), el("ul", {}, ...s.map((x, nr) => el("li", {className: "s-" + x.stan},
    el("i", {className: "kopia-znak " + x.stan}), el("div", {}, el("b", {textContent: x.tytul}), el("span", {textContent: x.opis})),
    el("button", {className: nr ? "" : "dz-glowny", textContent: x.przycisk, on: {click: async e => {
      if (zostajeNaDzis.has(x.akcja)) { e.target.disabled = true; setTimeout(rysujSprawy, 2500); }
      try { await (AKCJE_DZIS[x.akcja] || (() => {}))(); } catch (b) { toast(b.message); } }}})))), ...(licze ? [el("p", {className: "dz-pusto dz-licze", textContent: "Sprawdzam resztę…"})] : []));
}

// ---------- licznik użycia i chowanie zakładek ----------
const uz = {czeka: {}, ukryte: [], licz: {}, od: null};
const DO_SCHOWANIA = [["tab:podroze", "Podróże"], ["tab:trasy", "Wycieczki"], ["tab:madera", "Moja Madera"], ["tab:majorka", "Moja Majorka"], ["tab:porzadkowanie", "Porządkowanie"], ["tab:sprzatanie", "Sprzątanie"],
  ["w-mapa", "Przeglądarka: Mapa"], ["w-kolekcje", "Przeglądarka: Kolekcje"], ["w-foldery", "Przeglądarka: Foldery"], ["w-osoby", "Przeglądarka: Osoby"], ["w-dzien", "Przeglądarka: Tego dnia"]];
function licz(k) { uz.czeka[k] = (uz.czeka[k] || 0) + 1; uz.licz[k] = {n: ((uz.licz[k] || {}).n || 0) + 1}; }
async function zapiszUzycie(dod = {}) {
  const l = uz.czeka; if (!Object.keys(l).length && !Object.keys(dod).length) return;
  uz.czeka = {}; try { Object.assign(uz, await api("/api/uzycie", {licz: l, ...dod})); } catch (e) { for (const k in l) uz.czeka[k] = (uz.czeka[k] || 0) + l[k]; }
}
const ukryteWGalerii = () => { const w = uz.ukryte.filter(k => k.startsWith("w-")); return w.length ? "&ukryte=" + w.join(",") : ""; };
function ustawSchowane() {
  const m = $("menu-schowane"); m.replaceChildren();
  for (const b of document.querySelectorAll(".tryby button")) {
    b.classList.toggle("schowany", uz.ukryte.includes("tab:" + b.dataset.tryb)); if (!b.classList.contains("schowany")) continue;
    const k = el("button", {on: {click: () => b.click()}}); k.append(b.querySelector(".ikl").cloneNode(true), b.innerText.trim() || b.querySelector(".t").textContent.trim()); m.append(k);
  }
  if (m.firstChild) m.append(document.createElement("hr"));
}
document.addEventListener("click", e => { const b = e.target.closest && e.target.closest(".tryby button,#pomoc-menu button,#kosz-btn"); if (b && e.isTrusted) licz(b.dataset.tryb ? "tab:" + b.dataset.tryb : b.id || "menu"); }, true);
window.addEventListener("message", e => { if (e.origin === location.origin && typeof e.data === "string" && e.data.startsWith("uzycie:")) licz(e.data.slice(7)); });
document.addEventListener("visibilitychange", () => { if (document.hidden) zapiszUzycie(); });
setInterval(zapiszUzycie, 60000);
api("/api/uzycie").then(d => { Object.assign(uz, d); ustawSchowane(); }).catch(() => {});

/** Ustawienia → Co widać w menu */
function sekcjaMenu() {
  const od = uz.od ? new Date(uz.od * 1000).toLocaleDateString("pl-PL", {day: "numeric", month: "long", year: "numeric"}) : "dziś";
  return sekcja("Co widać w menu", el("p", {className: "info", textContent: `Odznacz to, czego nie używasz. Trafi pod „Więcej”, nic nie zginie. Liczby pokazują, ile razy otwierasz zakładkę (od: ${od}). Zostają na tym komputerze.`}),
    ...DO_SCHOWANIA.map(([k, nazwa]) => { const c = el("input", {type: "checkbox", checked: !uz.ukryte.includes(k), on: {change: async () => {
      await zapiszUzycie({ukryte: c.checked ? uz.ukryte.filter(x => x !== k) : [...uz.ukryte, k]}); ustawSchowane(); }}});
    return el("label", {className: "menu-wybor"}, c, el("span", {textContent: nazwa}), el("small", {textContent: String((uz.licz[k] || {}).n || 0)})); }));
}
