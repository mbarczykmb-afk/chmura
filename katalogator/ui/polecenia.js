// Jedno pole do wszystkiego (ekran „Dziś” i Ctrl+K): zdjęcia, wyprawy, osoby i czynności programu.
// Dopasowanie działa na tym komputerze, bez AI: odmiana słów („z Majorki”) i drobne różnice w pisowni nie przeszkadzają.
"use strict";

const PRZYIMKI = new Set("a i o u w z na do ze we po przy od dla nad pod oraz".split(" "));
const PUSTE_SLOWA = new Set("mi mój moje moja pokaż pokaz znajdź znajdz szukaj zdjęcia zdjecia zdjęć zdjec otwórz otworz chcę chce proszę prosze".split(" "));
const bezOgonkow = t => t.toLowerCase().replace(/ł/g, "l").normalize("NFD").replace(/[\u0300-\u036f]/g, "");
const slowaZ = t => bezOgonkow(t).split(/[^a-z0-9]+/).filter(Boolean);
function tenSamWyraz(a, b) {   // „majorki” i „majorka”, „kopie” i „kopię”; słowa do 3 liter muszą być równe
  if (a === b) return true;
  const n = Math.min(a.length, b.length); if (n < 4 || /^\d/.test(a)) return false;
  let i = 0; while (i < n && a[i] === b[i]) i++;
  return i >= Math.max(3, n - (n > 6 ? 3 : 2)) && Math.abs(a.length - b.length) <= 4;
}

const klikTryb = t => () => document.querySelector(`.tryby button[data-tryb="${t}"]`).click();
const wPrzegladarce = dod => () => { otworzGalerie("przegladarka", dod); trybGalerii = true; oznaczTryby(); };
const doUstawien = id => async () => { await otworzUstawienia(); const s = $(id); if (s) s.scrollIntoView({block: "start"}); };
async function wPodrozach(id, co = "") {   // aplikacja w ramce sama poczeka na wczytanie wypraw
  await otworzPodroze(); const r = $("podroze-ramka"), w = {typ: "podroze-otworz", id, co}; if (r.hidden) return;
  if (pod.gotowa) r.contentWindow.postMessage(w, location.origin); else pod.poWczytaniu = w;
}
// [nazwa, słowa kluczowe, co zrobić, tylko na komputerze?]
const POLECENIA = [
  ["Zrób kopię zdjęć", "zrób kopię kopia zapasowa backup zabezpiecz", () => startKopii("/api/kopia/start"), 1],
  ["Wypróbuj kopię", "wypróbuj sprawdź kopię odtworzenie próba kopii", () => startKopii("/api/kopia/proba"), 1],
  ["Sprawdź, czy pliki są całe", "sprawdź pliki całe uszkodzone", () => startKopii("/api/kopia/sprawdz"), 1],
  ["Dograj nowe zdjęcia", "dograj nowe zdjęcia skanuj odśwież bibliotekę szukaj nowych", async () => { await api("/api/przegladarka/skanuj", {szybko: true}); toast("Szukam nowych zdjęć."); }],
  ["Zniknięte pliki", "zniknięte zniknęły brakujące pliki brak zdjęć zginęły gdzie są", () => oknoZniknietych()],
  ["Uporządkuj zdjęcia", "uporządkuj porządkowanie porządek segreguj przenieś kopiuj", klikTryb("porzadkowanie")],
  ["Znajdź duplikaty i śmieci", "duplikaty śmieci sprzątanie posprzątaj podobne nieostre", klikTryb("sprzatanie")],
  ["Podpisz osoby", "podpisz osoby twarze kto to imiona ludzie", wPrzegladarce("&widok=osoby")],
  ["Mapa zdjęć", "mapa zdjęć gdzie", wPrzegladarce("&widok=mapa")],
  ["Kolekcje i ulubione", "kolekcje ulubione albumy gwiazdki", wPrzegladarce("&widok=kolekcje")],
  ["Foldery", "foldery katalogi drzewo dyski", wPrzegladarce("&widok=foldery")],
  ["Zdjęcia z tego dnia sprzed lat", "tego dnia wspomnienia sprzed lat rocznica", wPrzegladarce("&dzien=1")],
  ["Podróże", "podróże wyprawy", klikTryb("podroze")],
  ["Zaplanuj wycieczkę", "wycieczki wycieczka trasa trasy spacer bieganie bieg rower garmin zegarek kurs gpx", klikTryb("trasy")],
  ["Moja Madera", "moja madera szlaki plan dnia", klikTryb("madera")],
  ["Moja Majorka", "moja majorka trasy plan dnia", klikTryb("majorka")],
  ["Połącz telefon albo iPada", "telefon ipad kod qr pin połącz", () => $("telefon-btn").click(), 1],
  ["Kosz", "kosz odłożone usunięte przywróć opróżnij", () => $("kosz-btn").click()],
  ["Odzyskaj usunięte pliki", "odzyskaj usunięte skasowane pliki ratuj", () => $("odzysk-btn").click(), 1],
  ["Sprawdź aktualizacje", "aktualizacja nowa wersja sprawdź aktualizacje", () => $("m-aktualizacje").click(), 1],
  ["Ustawienia", "ustawienia opcje konfiguracja", klikTryb("ustawienia")],
  ["Jasny albo ciemny motyw", "motyw jasny ciemny kolory noc wygląd", () => $("motyw-btn").click()],
  ["Pomoc", "pomoc instrukcja jak skróty", () => otworzPomoc()],
  ["Zgłoś problem", "zgłoś problem błąd raport", () => $("m-zglos").click()],
];
// co zrobić z wyprawą: „film z Majorki”, „album z Tatr”
const Z_WYPRAWA = [["film", "Film", 1], ["album pdf druk", "Album PDF", 1], ["animacja", "Animacja trasy"], ["najlepsze", "Najlepsze zdjęcia"], ["koszty wydatki", "Koszty"], ["dziennik opowieść opowiadanie", "Dziennik"]];

let slownikPolecen = null, slownikKiedy = 0;
async function wczytajSlownik() {
  if (!slownikPolecen || Date.now() - slownikKiedy > 60000) {
    slownikKiedy = Date.now();
    try { slownikPolecen = await api("/api/polecenia"); } catch (e) { slownikPolecen = slownikPolecen || {wyprawy: [], osoby: []}; }
  }
  return slownikPolecen;
}

/** Lista propozycji dla wpisanego tekstu, od najlepszej: [{ik, tytul, opis, zrob}] */
function propozycjePolecen(tekst, s) {
  const q = tekst.trim(); if (!q) return [];
  let wazne = q.split(/[\s,;]+/).filter(x => x && !PUSTE_SLOWA.has(x.toLowerCase())); const w = wazne.filter(x => !PRZYIMKI.has(x.toLowerCase())).flatMap(slowaZ), wszystkie = slowaZ(q), zdalnie = document.body.classList.contains("zdalnie"), out = [];
  if (!w.length) return [];
  while (wazne.length > 1 && PRZYIMKI.has(wazne[0].toLowerCase())) wazne = wazne.slice(1);   // „zdjęcia z Majorki” zostaje „z Majorki” dopiero w zapytaniu
  const zapytanie = PRZYIMKI.has((q.split(/[\s,;]+/).filter(x => !PUSTE_SLOWA.has(x.toLowerCase()))[0] || "").toLowerCase()) ? "z " + wazne.join(" ") : wazne.join(" ");
  const trafia = (a, lista) => lista.some(b => tenSamWyraz(a, b) || a.length > 2 && b.startsWith(a));
  const czynnosc = Z_WYPRAWA.find(([k, , pc]) => !(pc && zdalnie) && slowaZ(k).some(x => tenSamWyraz(x, w[0]) || w[0].length > 2 && x.startsWith(w[0]))), reszta = czynnosc ? w.slice(1) : w;
  for (const t of s.wyprawy) {
    const nazwa = [...slowaZ(t.tytul), t.od.slice(0, 4)], n = reszta.filter(x => trafia(x, nazwa)).length;
    if (!reszta.length || n < reszta.length || !reszta.some(x => !/^\d+$/.test(x))) continue;
    if (czynnosc) out.push({ik: czynnosc[1] === "Film" ? "film" : "ksiazka", tytul: `${czynnosc[1]}: ${t.tytul}`, opis: "Zrób z tej wyprawy", waga: 9, zrob: () => wPodrozach(t.id, czynnosc[1])});
    out.push({ik: "podroze", tytul: t.tytul, opis: "Otwórz wyprawę", waga: czynnosc ? 8 : 5, zrob: () => wPodrozach(t.id)});
  }
  for (const o of s.osoby) for (const t of s.wyprawy) {   // „Anna na Majorce”: zdjęcia tej osoby z tej wyprawy
    if (w.length < 2 || !t.do) break;
    const im = slowaZ(o.nazwa), nazwa = [...slowaZ(t.tytul), t.od.slice(0, 4)], bez = w.filter(x => !im.some(y => tenSamWyraz(x, y)));
    if (bez.length < w.length && bez.some(x => !/^\d+$/.test(x)) && bez.every(x => trafia(x, nazwa))) out.push({twarz: o.twarz, tytul: `${o.nazwa}, ${t.tytul}`, opis: "Zdjęcia tej osoby z wyprawy", waga: 8, zrob: wPrzegladarce("&szukaj=" + encodeURIComponent(`${o.nazwa} ${t.od}..${t.do}`))});
  }
  for (const [nazwa, klucze, zrob, pc] of POLECENIA) {
    if (pc && zdalnie) continue;
    const k = slowaZ(nazwa + " " + klucze), n = wszystkie.filter(x => trafia(x, k)).length, zW = w.filter(x => trafia(x, k)).length;
    if (zW && zW === w.length) out.push({ik: "start", tytul: nazwa, opis: "Zrób to", waga: 6 + n / 10 + (slowaZ(nazwa).some(x => tenSamWyraz(x, w[0])) ? 1 : 0), zrob});
  }
  for (const o of s.osoby) if (w.length === 1 && slowaZ(o.nazwa).some(x => tenSamWyraz(w[0], x) || x.startsWith(w[0]))) out.push({twarz: o.twarz, tytul: o.nazwa, opis: "Zdjęcia tej osoby", waga: 8, zrob: wPrzegladarce("&szukaj=" + encodeURIComponent(o.nazwa))});
  out.sort((a, b) => b.waga - a.waga);
  const zdj = {ik: "zdjecie", tytul: `Zdjęcia: ${wazne.join(" ")}`, opis: "Szukaj w bibliotece", waga: 5.5, zrob: wPrzegladarce("&szukaj=" + encodeURIComponent(zapytanie))};
  const gdzie = out.findIndex(x => x.waga < 5.5), lista = gdzie < 0 ? out.slice(0, 7) : [...out.slice(0, gdzie), zdj, ...out.slice(gdzie)].slice(0, 8);
  return lista.includes(zdj) ? lista : [...lista, zdj];
}

/** Pole z listą propozycji. poWyborze: np. zamknięcie okna Ctrl+K. */
function poleWszystko(poWyborze = () => {}) {
  const e = (t, p = {}, ...d) => { const x = Object.assign(document.createElement(t), p); x.append(...d); return x; };
  const p = e("div", {className: "pole-w"}), i = e("input", {type: "search", placeholder: "Szukaj zdjęć albo wpisz, co zrobić", autocomplete: "off", spellcheck: false}), l = e("div", {className: "pole-lista", hidden: true, id: "pl-" + Math.random().toString(36).slice(2)});
  i.setAttribute("aria-label", "Szukaj zdjęć albo wpisz, co zrobić"); i.setAttribute("role", "combobox"); i.setAttribute("aria-controls", l.id); i.setAttribute("aria-expanded", "false"); l.setAttribute("role", "listbox");
  const ik = e("i", {className: "ikl"}); ik.dataset.ik = "szukaj"; ik.innerHTML = window.ikonaLinii ? ikonaLinii("szukaj") : "";
  let poz = [], nr = 0;
  const wykonaj = x => { l.hidden = true; i.setAttribute("aria-expanded", "false"); i.value = ""; i.blur(); poWyborze(); Promise.resolve().then(x.zrob).catch(b => toast(b.message)); };
  const zaznacz = n => { nr = (n + poz.length) % poz.length; [...l.children].forEach((b, k) => b.setAttribute("aria-selected", k === nr)); i.setAttribute("aria-activedescendant", l.id + nr); };
  const rysuj = () => {
    poz = propozycjePolecen(i.value, slownikPolecen || {wyprawy: [], osoby: []});
    l.replaceChildren(...poz.map((x, k) => { const b = e("button", {type: "button", tabIndex: -1, id: l.id + k, onmousedown: z => z.preventDefault(), onclick: () => wykonaj(x), onmousemove: () => k !== nr && zaznacz(k)});
      b.setAttribute("role", "option"); let o;
      if (x.twarz) o = e("img", {alt: "", src: `/api/g/twarz?id=${x.twarz}&z=przegladarka&t=${encodeURIComponent(TOKEN)}`}); else { o = e("i", {className: "ikl"}); o.innerHTML = window.ikonaLinii ? ikonaLinii(x.ik) : ""; }
      b.append(o, e("b", {textContent: x.tytul}), e("span", {textContent: x.opis})); return b; }));
    l.hidden = !poz.length; i.setAttribute("aria-expanded", String(!l.hidden)); if (poz.length) zaznacz(0);
  };
  i.oninput = () => { rysuj(); wczytajSlownik().then(() => { if (i.value) rysuj(); }); };
  i.onfocus = () => { wczytajSlownik(); if (i.value) rysuj(); };
  i.onblur = () => setTimeout(() => { l.hidden = true; i.setAttribute("aria-expanded", "false"); }, 150);
  i.onkeydown = z => {
    if (z.key === "ArrowDown" || z.key === "ArrowUp") { if (poz.length) { z.preventDefault(); zaznacz(nr + (z.key === "ArrowDown" ? 1 : -1)); } }
    else if (z.key === "Enter") { z.preventDefault(); if (!i.value.trim()) return; rysuj(); if (poz[nr]) wykonaj(poz[nr]); }
    else if (z.key === "Escape" && i.value) { z.stopPropagation(); z.preventDefault(); i.value = ""; rysuj(); }
  };
  p.append(ik, i, l); return p;
}

// Ctrl+K w każdej zakładce (także z ramek Przeglądarki i Podróży)
function otworzPolecenia() {
  if (!$("strona-dzis").hidden) { $("dz-pole").querySelector("input").focus(); return; }
  let d = $("okno-polecen");
  if (!d) { d = Object.assign(document.createElement("dialog"), {id: "okno-polecen"}); d.setAttribute("aria-label", "Szukaj albo wpisz, co zrobić"); d.append(poleWszystko(() => d.close())); d.onclick = e => { if (e.target === d) d.close(); }; document.body.append(d); }
  if (!d.open) d.showModal(); d.querySelector("input").focus();
}
document.addEventListener("keydown", e => { if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === "k") { e.preventDefault(); otworzPolecenia(); } });
window.addEventListener("message", e => { if (e.origin === location.origin && e.data === "polecenia") otworzPolecenia(); });
