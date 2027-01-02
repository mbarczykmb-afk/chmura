// Przeglądarka biblioteki: oś czasu i mapa (OpenStreetMap). Działa w oknie programu i na telefonie.
"use strict";

const $ = id => document.getElementById(id);
const P = new URLSearchParams(location.search);
const W_PROGRAMIE = P.get("app") === "1";
const KLUCZ = "katalogator_galeria_t";
if (P.get("ipad")) document.documentElement.dataset.ipad = "";
let TOKEN = P.get("t") || (() => { try { return localStorage.getItem(KLUCZ) || ""; } catch (e) { return ""; } })();
const MIESIACE = ["styczeń", "luty", "marzec", "kwiecień", "maj", "czerwiec", "lipiec", "sierpień", "wrzesień",
                  "październik", "listopad", "grudzień"];
const g = {widok: "os", lata: [], rok: null, mies: null, pliki: [], razem: 0, mapa: null, klaster: null, punkty: null,
           lista: [], poz: 0, zakres: "biblioteka",
           zrodlo: {typ: "os"},   // co pokazuje siatka: oś czasu / wyniki szukania / kolekcja / tego dnia
           obszar: null,          // prostokąt z mapy [lat1, lat2, lon1, lon2] — oś czasu tylko z tego miejsca
           dzien: null, pokaz: null,
           zazn: new Set(), ostatnioZazn: -1};  // ☑ zaznaczone zdjęcia (id) — akcje hurtem
const obszarParam = () => g.obszar ? {lat1: g.obszar[0], lat2: g.obszar[1], lon1: g.obszar[2], lon2: g.obszar[3]} : {};

// na telefonie: który zbiór oglądamy (z pilota: biblioteka / cały projekt / Przeglądarka dysków)
const Z_TELEFON = !W_PROGRAMIE && ["biblioteka", "wszystko", "przegladarka"].includes(P.get("z")) ? P.get("z") : "";
if (Z_TELEFON) g.zakres = Z_TELEFON;

function url(sciezka, param = {}) {
  const u = new URLSearchParams(param);
  if (TOKEN) u.set("t", TOKEN);
  if (W_PROGRAMIE || Z_TELEFON) u.set("z", g.zakres);
  return sciezka + "?" + u.toString();
}
async function api(sciezka, param) {
  if (g.rodzaj) param = {...(param || {}), r: g.rodzaj};  // filtr: zdjęcia / filmy / dokumenty
  param = {...(param || {}), kol: g.kol};                  // ⇅ od najnowszych / od najstarszych
  if (g.aparat !== undefined && g.aparat !== null) param.ap = g.aparat === "" ? "~" : g.aparat;  // 📷 filtr aparatu
  if (g.autor) param.aut = g.autor;                                                             // 👤 kto zrobił zdjęcie
  if (g.pora) param.pora = g.pora;                                                              // 🕐 pora dnia
  const r = await fetch(url(sciezka, param));
  if (r.status === 401 || r.status === 403) { pokazLogin(); throw new Error("Podaj PIN"); }
  const j = await r.json();
  if (!r.ok || j.blad) throw new Error(j.blad || r.statusText);
  return j;
}
const miniatura = (id, srednia = true) => url("/api/g/miniatura", srednia ? {id, srednia: 1} : {id});
// dzień roku jako "MM-DD" (bez roku) — do „Tego dnia”
const mdDzis = () => { const d = new Date(); return `${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
function mdPrzesun(md, o) {
  const d = new Date(2024, +md.slice(0, 2) - 1, +md.slice(3) + o);  // rok przestępny: 29 lutego istnieje
  return `${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}
const mdTxt = md => new Date(2024, +md.slice(0, 2) - 1, +md.slice(3)).toLocaleDateString("pl-PL", {day: "numeric", month: "long"});
const latTemu = n => n === 1 ? "rok temu" : `${n} ${n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 10 || n % 100 >= 20) ? "lata" : "lat"} temu`;
const dataTxt = d => d ? new Date(d).toLocaleDateString("pl-PL", {day: "numeric", month: "long", year: "numeric"}) : "bez daty";

// ---------- logowanie (telefon) ----------
function pokazLogin() { if (!W_PROGRAMIE) { $("login").hidden = false; $("pin").focus(); } }
$("login-form").onsubmit = async e => {
  e.preventDefault();
  $("login-blad").textContent = "";
  try {
    const r = await fetch("/api/g/zaloguj", {method: "POST", headers: {"Content-Type": "application/json"},
                                               body: JSON.stringify({pin: $("pin").value})});
    const j = await r.json();
    if (!r.ok || !j.t) throw new Error(j.blad || "Zły PIN");
    TOKEN = j.t;
    try { localStorage.setItem(KLUCZ, TOKEN); } catch (err) { /* prywatne okno */ }
    $("login").hidden = true;
    start();
  } catch (err) { $("login-blad").textContent = err.message; }
};

// ---------- oś czasu ----------
async function wczytajLata(tylkoLiczby = false) {
  const r = await api("/api/g/lata", obszarParam());
  g.lata = r.lata;
  $("licznik").textContent = `${r.razem.toLocaleString("pl-PL")} zdjęć i filmów · z miejscem: ${r.z_gps.toLocaleString("pl-PL")}`;
  rysujWykres();
  if (tylkoLiczby && (g.zrodlo.typ !== "os" || g.widok !== "os")) { uklad(); return; }  // skan w toku: nie przerywaj wyników
  if (tylkoLiczby && g.rok && g.lata.some(x => x.rok === g.rok)) { oznaczWykres(); return; }  // skan w toku
  const l = $("lata"); l.replaceChildren();
  if (!g.lata.length) {
    if (g.zrodlo.typ !== "os") return;
    if (g.autor || g.pora || g.rodzaj || g.aparat !== undefined && g.aparat !== null) {   // pusto przez filtr, a nie dlatego, że nie ma dysków
      const o = g.autor && typeof aut !== "undefined" && aut.kto(g.autor), d = document.createElement("div"); d.className = "pusto";
      d.append(o ? `Żadne zdjęcie nie jest oznaczone jako: ${o.nazwa}.` : "Żadne zdjęcie nie pasuje do wybranych filtrów.", document.createElement("br"), document.createElement("br"),
        przycisk("Pokaż wszystkie", () => { if (g.rodzaj) ustawRodzaj(""); $("filtry-wyczysc").click(); }, "", "akt"));
      if (o && W_PROGRAMIE) d.append(" ", przycisk("Sprawdź, kto robił zdjęcia", () => aut.okno()));
      $("siatka").replaceChildren(d); $("miesiace").replaceChildren(); return;
    }
    $("siatka").innerHTML = `<div class="pusto">${g.obszar ? "Brak zdjęć z datą w tym obszarze." : W_PROGRAMIE && g.zakres === "biblioteka"
      ? "<img class=\"ik3d-pusto\" alt=\"\" src=\"/ui/ikony3d/biblioteka.webp\"><br>Biblioteka jest jeszcze pusta — uporządkuj pliki albo wybierz „Wszystko w projekcie”."
      : g.zakres === "przegladarka"
        ? "<img class=\"ik3d-pusto\" alt=\"\" src=\"/ui/ikony3d/przegladarka.webp\"><br>Dodaj dysk lub folder (＋) i kliknij „Skanuj”. Przeglądarka tylko czyta dyski — niczego sama nie zmienia (usuwasz tylko Ty, przyciskiem 🗑, z możliwością cofnięcia)."
        : "Brak zdjęć z datą."}</div>`;
    $("miesiace").replaceChildren(); return;
  }
  const lata = g.kol === "stare" ? [...g.lata].reverse() : g.lata;  // lata w tej samej kolejności co zdjęcia
  for (const rok of lata) {
    const b = document.createElement("button");
    b.innerHTML = `${rok.rok}<small>${rok.n.toLocaleString("pl-PL")}</small>`;
    b.onclick = () => wybierzRok(rok.rok);
    b.dataset.rok = rok.rok; l.append(b);
  }
  wybierzRok(g.lata.some(x => x.rok === g.rok) ? g.rok : lata[0].rok);
}
function wybierzRok(rok, mies = null) {
  g.rok = rok;
  document.querySelectorAll("#lata button").forEach(b => b.classList.toggle("akt", b.dataset.rok === rok));
  const r = g.lata.find(x => x.rok === rok);
  const m = $("miesiace"); m.replaceChildren();
  const wsz = document.createElement("button"); wsz.innerHTML = `cały rok<small>${r.n}</small>`; wsz.dataset.m = "";
  wsz.onclick = () => wybierzMiesiac(null); m.append(wsz);
  for (const x of [...r.miesiace].sort((a, b) => g.kol === "stare" ? a.m - b.m : b.m - a.m)) {
    const b = document.createElement("button"); b.innerHTML = `${MIESIACE[x.m - 1] || "?"}<small>${x.n}</small>`;
    b.dataset.m = x.m; b.onclick = () => wybierzMiesiac(x.m); m.append(b);
  }
  wybierzMiesiac(mies);
  document.querySelector(`#lata button[data-rok="${rok}"]`)?.scrollIntoView({inline: "nearest", block: "nearest"});
}
async function wybierzMiesiac(mies) {
  g.mies = mies; g.pliki = [];
  if (g.zrodlo.typ !== "os") { g.zrodlo = {typ: "os"}; $("szukaj").value = ""; uklad(); }
  document.querySelectorAll("#miesiace button").forEach(b => b.classList.toggle("akt", b.dataset.m === String(mies || "")));
  oznaczWykres();
  await wczytajPliki();
}

// ---------- wykres: liczba zdjęć w każdym miesiącu (ciągła oś czasu, klik = miesiąc) ----------
function rysujWykres() {
  const w = $("wykres"); w.replaceChildren();
  const ile = new Map(); let min = Infinity, max = -Infinity, maks = 0;
  for (const r of g.lata) for (const m of r.miesiace) {
    if (!(m.m >= 1 && m.m <= 12)) continue;
    const k = +r.rok * 12 + m.m - 1; ile.set(k, m.n);
    min = Math.min(min, k); max = Math.max(max, k); maks = Math.max(maks, m.n);
  }
  w.hidden = !ile.size || g.widok !== "os";
  if (!ile.size) return;
  const tor = document.createElement("div"); tor.className = "w-tor";
  for (let rok = Math.floor(min / 12); rok <= Math.floor(max / 12); rok++) {
    const kol = document.createElement("div"); kol.className = "w-rok"; kol.dataset.rok = rok;
    const sl = document.createElement("div"); sl.className = "w-slupki";
    for (let m = 1; m <= 12; m++) {
      const n = ile.get(rok * 12 + m - 1) || 0;
      const b = document.createElement("button"); b.className = "w-s"; b.dataset.m = m; b.disabled = !n;
      b.setAttribute("aria-label", `${MIESIACE[m - 1]} ${rok}: ${n} zdjęć i filmów`);
      const i = document.createElement("i"); i.style.height = n ? `max(3px, ${(n / maks * 100).toFixed(1)}%)` : "0";
      b.append(i);
      const pokaz = () => tip(b, n, `${MIESIACE[m - 1]} ${rok}`);
      b.onpointerenter = pokaz; b.onfocus = pokaz; b.onpointerleave = b.onblur = () => tip(null);
      if (n) b.onclick = () => { if (g.rok !== String(rok)) wybierzRok(String(rok), m); else wybierzMiesiac(m); };
      sl.append(b);
    }
    const et = document.createElement("button"); et.className = "w-et"; et.textContent = rok;
    const suma = (g.lata.find(x => x.rok === String(rok)) || {}).n || 0;
    et.title = `${rok}: ${suma.toLocaleString("pl-PL")} — pokaż cały rok`;
    et.disabled = !suma; if (suma) et.onclick = () => wybierzRok(String(rok));
    kol.append(sl, et); tor.append(kol);
  }
  const mx = document.createElement("div"); mx.className = "w-max";
  mx.textContent = `najwięcej: ${maks.toLocaleString("pl-PL")} w miesiącu`;
  w.append(tor, mx);
  oznaczWykres();
}
function oznaczWykres() {
  document.querySelectorAll("#wykres .w-rok").forEach(k => {
    const ten = k.dataset.rok === String(g.rok);
    k.classList.toggle("akt", ten);
    k.querySelectorAll(".w-s").forEach(s => s.classList.toggle("akt", ten && g.mies === +s.dataset.m));
    if (ten) k.scrollIntoView({inline: "nearest", block: "nearest"});
  });
}
function tip(el, n, opis) {
  const t = $("w-tip");
  if (!el) { t.hidden = true; return; }
  t.replaceChildren();
  const b = document.createElement("b"); b.textContent = n.toLocaleString("pl-PL");
  const s = document.createElement("span"); s.textContent = opis;
  t.append(b, s); t.hidden = false;
  const r = el.getBoundingClientRect(), tr = t.getBoundingClientRect();
  t.style.left = Math.max(6, Math.min(innerWidth - tr.width - 6, r.left + r.width / 2 - tr.width / 2)) + "px";
  t.style.top = Math.max(6, r.top - tr.height - 8) + "px";
}
async function wczytajPliki(wiecej = false) {
  const od = wiecej ? g.pliki.length : 0, z = g.zrodlo;
  const r = z.typ === "szukaj" ? await api("/api/g/szukaj", {q: z.q, od, ile: 200})
    : z.typ === "kolekcja" ? await api("/api/g/kolekcja", {typ: z.kol, album: z.album || 0, kat: z.kat || "", od, ile: 200})
    : z.typ === "po-skanie" ? await api("/api/g/po-skanie", {kat: z.kat, od, ile: 200})
    : z.typ === "raw" ? await api("/api/g/raw", {od, ile: 200})
    : z.typ === "osoba" ? await api("/api/g/osoba", {id: z.osoba, od, ile: 200})
    : z.typ === "folder" ? await api("/api/g/folder", {f: z.f, pod: z.pod ? 1 : 0, od, ile: 200})
    : z.typ === "dzien" ? await api("/api/g/tego-dnia", {md: z.md || mdDzis(), dni: z.dni || 0})
    : z.typ === "miejsce" ? await (async () => {
        if (z.lat == null) {  // bez wskazanego miejsca: to, z którego są zdjęcia z największej liczby lat
          const m = await znaneMiejsca(), naj = [...m].sort((a, b) => b.lat_n - a.lat_n || b.n - a.n)[0];
          if (!naj) return {pliki: [], razem: 0, lata: []};
          Object.assign(z, {lat: naj.lat, lon: naj.lon});
        }
        return api("/api/g/to-samo-miejsce", {lat: z.lat, lon: z.lon, pr: z.pr || 300});
      })()
    : await api("/api/g/pliki", {rok: g.rok, miesiac: g.mies || 0, od, ile: 200, ...obszarParam()});
  if (z !== g.zrodlo) return;  // w międzyczasie wybrano coś innego
  const bylo = wiecej ? g.pliki.length : 0;
  if (!wiecej) { g.zazn.clear(); g.ostatnioZazn = -1; }
  g.pliki = wiecej ? g.pliki.concat(r.pliki) : r.pliki; g.razem = r.razem;
  if (r.kategorie) { z.kategorie = r.kategorie; z.bajty = r.bajty; }
  if (r.opis !== undefined && !z.zapisane) z.opis = r.opis;
  if (r.nazwa) z.nazwa = r.nazwa;
  if (z.typ === "dzien") { z.md = r.md; z.lata = r.lata; z.najblizszy = r.najblizszy; }
  if (z.typ === "miejsce") z.lata = r.lata;
  if (z.typ === "raw") z.dane = r;
  rysujSiatke(bylo); rysujFiltr(); odswiezZazn();
}
// Przewijanie do końca siatki doczytuje kolejne zdjęcia (bez klikania „Pokaż kolejne”)
const doczytaj = "IntersectionObserver" in window ? new IntersectionObserver(wpisy => {
  for (const w of wpisy) if (w.isIntersecting && !g.doczytuje && w.target.isConnected) {
    g.doczytuje = true;
    wczytajPliki(true).catch(() => {}).finally(() => { g.doczytuje = false; });
  }
}, {root: $("siatka"), rootMargin: "0px 0px 800px 0px"}) : null;
function rysujSiatke(odIndeksu = 0) {  // odIndeksu > 0: dopisujemy tylko nowe (przewinięcie zostaje)
  const s = $("siatka");
  if (odIndeksu) s.querySelectorAll(":scope > .wiecej").forEach(b => { if (doczytaj) doczytaj.unobserve(b); b.remove(); });
  else s.replaceChildren();
  const dzien = g.zrodlo.typ === "dzien" || g.zrodlo.typ === "miejsce";  // nagłówki lat
  let rok = odIndeksu && g.pliki[odIndeksu - 1] && g.pliki[odIndeksu - 1].data ? g.pliki[odIndeksu - 1].data.slice(0, 4) : null;
  g.pliki.forEach((p, i) => {
    if (i < odIndeksu) return;
    if (dzien && p.data && p.data.slice(0, 4) !== rok) {  // „Tego dnia”: nagłówek każdego roku
      rok = p.data.slice(0, 4);
      const n = (g.zrodlo.lata || []).find(x => x.rok === rok);
      const h = document.createElement("div"); h.className = "rok-nagl";
      h.append(rok); const sm = document.createElement("small");
      sm.textContent = (n ? latTemu(n.lat_temu) + " · " + liczbaZdjec(n.n) : ""); h.append(sm); s.append(h);
    }
    const k = document.createElement("div"); k.className = "k" + (g.zazn.has(p.id) ? " zazn" : ""); k.title = p.nazwa;
    k.dataset.i = i;
    const ob = document.createElement("div"); ob.className = "ob";
    if (p.rodzaj === "zdjecie") {
      const im = new Image(); im.loading = "lazy"; im.alt = ""; im.draggable = false; im.src = miniatura(p.id, robocza.kafel >= DUZE);  // mała: szybka, zapamiętywana na dysku
      im.onerror = () => { ob.textContent = "🖼️"; }; ob.append(im);
    } else miniaturaFilmu(p, ob);
    if (p.albumy) {  // 🗂 już jest w albumie
      const a = document.createElement("span"); a.className = "alb"; a.textContent = "🗂 " + p.albumy;
      a.title = "Jest w albumie: " + p.albumy; ob.append(a);
    }
    const au = p.autor && typeof aut !== "undefined" && aut.znaczek(p.autor);  // 👤 inicjał autora
    if (au) { ob.classList.add("ma-aut"); ob.append(au); }
    if (p.raw) {  // 📷 para RAW + JPG pokazana jako jedno zdjęcie
      const a = document.createElement("span"); a.className = "raw"; a.textContent = "RAW";
      a.title = "Obok jest surowy plik z aparatu (np. DNG). Wszystkie takie pliki: ⭐ Kolekcje → 📷 RAW"; ob.append(a);
    }
    if (MOZE_USUWAC && p.rodzaj === "zdjecie") {  // ✏ tryb edycji: szybki obrót / edytor na miniaturze
      const sz = document.createElement("span"); sz.className = "szyb";
      for (const [t, op, tyt] of [["↺", {obrot: 270}, "Obróć w lewo"], ["↻", {obrot: 90}, "Obróć w prawo"], ["✏", null, "Edytuj (przytnij, kolory…)"]]) {
        const b = document.createElement("button"); b.textContent = t; b.title = tyt;
        b.onclick = e => { e.stopPropagation(); if (op) edycjaPlikow([p], op, (t === "↺" ? "↺ Obrót w lewo" : "↻ Obrót w prawo"), false);
                           else { pokazPelny(g.pliki, i); otworzEdytor(p); } };
        sz.append(b);
      }
      ob.append(sz);
    }
    if (MOZE_USUWAC) {
      const x = document.createElement("button"); x.className = "kosz"; x.textContent = "🗑"; x.title = "Usuń (do kosza programu, można cofnąć)";
      x.onclick = e => { e.stopPropagation(); usunPliki([p]); }; ob.append(x);
    }
    const zz = document.createElement("button"); zz.className = "zz"; zz.title = "Zaznacz (Ctrl+klik, Shift+klik — zakres)";
    zz.setAttribute("aria-label", "Zaznacz"); zz.onclick = e => { e.stopPropagation(); zaznacz(i, e.shiftKey); }; ob.append(zz);
    const op = document.createElement("div"); op.className = "op";
    op.innerHTML = "<div></div><div class='m'></div>";
    op.children[0].textContent = p.nazwa;
    op.children[1].textContent = (g.zrodlo.kol === "najwieksze" ? rozmiarTxt(p.rozmiar) + " · " : "") + dataTxt(p.data) + (p.lat != null ? " · 📍" : "");
    k.append(ob, op);
    k.onclick = e => {
      if (g.dlugie) { g.dlugie = false; return; }  // po przytrzymaniu palcem (zaznaczenie) — bez otwierania
      if (g.poRamce) { g.poRamce = false; return; }  // koniec zaznaczania oknem — bez otwierania
      if (g.zazn.size || g.trybZazn || e.ctrlKey || e.metaKey || e.shiftKey) { zaznacz(i, e.shiftKey); return; }
      pokazPelny(g.pliki, i);
    };
    s.append(k);
  });
  if (g.pliki.length < g.razem) {
    const b = document.createElement("button"); b.className = "wiecej";
    b.textContent = `Pokaż kolejne (zostało ${(g.razem - g.pliki.length).toLocaleString("pl-PL")})`;
    b.onclick = () => wczytajPliki(true); s.append(b);
    if (doczytaj) doczytaj.observe(b);
  }
  if (!g.pliki.length) s.innerHTML = `<div class="pusto">${g.zrodlo.typ === "szukaj" ? "Nic nie znaleziono. Spróbuj: miejscowość, kraj, rok, miesiąc albo fragment nazwy."
    : g.zrodlo.typ === "kolekcja" ? (g.zrodlo.kol === "ulubione" ? "Brak ulubionych — otwórz zdjęcie i kliknij ☆ Ulubione (albo F)." : "Album jest pusty — otwórz zdjęcie i kliknij ＋ Album.")
    : g.zrodlo.typ === "folder" ? PUSTY_FOLDER
    : g.zrodlo.typ === "miejsce" ? (g.zrodlo.lat == null ? "Żadne zdjęcie nie ma jeszcze miejsca — dodaj je w podglądzie (📍)." : "Brak innych zdjęć z tego miejsca — zwiększ promień.")
    : g.zrodlo.typ === "dzien" ? `Brak zdjęć z ${mdTxt(g.zrodlo.md || mdDzis())}${g.zrodlo.dni ? " (± " + g.zrodlo.dni + " dni)" : ""} z poprzednich lat.`
    : "Brak zdjęć w tym okresie."}</div>`;
  if (!odIndeksu) kafelkiPodfolderow(s);
  if (!g.pliki.length && g.zrodlo.typ === "dzien" && g.zrodlo.najblizszy) {
    const nb = g.zrodlo.najblizszy;
    s.firstElementChild.append(document.createElement("br"), przycisk(`Najbliższy dzień ze zdjęciami: ${mdTxt(nb.md)} (${liczbaZdjec(nb.n)}) →`,
      () => pokazWyniki({...g.zrodlo, md: nb.md}), "", "akt"));
  }
}

// ---------- ☑ zaznaczanie wielu: Ctrl/Shift+klik, kółko na miniaturze, przytrzymanie palcem ----------
function zaznacz(i, zakres = false) {
  const p = g.pliki[i]; if (!p) return;
  if (zakres && g.ostatnioZazn >= 0) {  // Shift: wszystko pomiędzy
    const [a, b] = [Math.min(g.ostatnioZazn, i), Math.max(g.ostatnioZazn, i)];
    for (let j = a; j <= b; j++) if (g.pliki[j]) g.zazn.add(g.pliki[j].id);
  } else if (g.zazn.has(p.id)) g.zazn.delete(p.id); else g.zazn.add(p.id);
  g.ostatnioZazn = i;
  odswiezZazn();
}
function odswiezZazn() {
  document.querySelectorAll("#siatka .k").forEach(k => {
    const p = g.pliki[+k.dataset.i]; k.classList.toggle("zazn", !!p && g.zazn.has(p.id));
  });
  const n = g.zazn.size, wyb = zaznaczone();
  document.body.classList.toggle("zaznaczanie", n > 0 || !!g.trybZazn);
  $("zz").hidden = !n && !g.trybZazn;
  $("zaznacz-btn").classList.toggle("akt", n > 0 || !!g.trybZazn);
  const kilka = n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 10 || n % 100 >= 20);
  $("zz-ile").textContent = `${n.toLocaleString("pl-PL")} ${n === 1 || kilka ? "zaznaczone" : "zaznaczonych"}`;
  $("zz-data").hidden = $("zz-miejsce").hidden = $("zz-usun").hidden = !MOZE_USUWAC;
  $("zz-ed").hidden = !MOZE_USUWAC || !trybEdycji();
  $("zz-eksport").hidden = $("zz-nazwy").hidden = !W_PROGRAMIE;
  const zdj = wyb.filter(p => p.rodzaj === "zdjecie").length;
  $("zz-por").hidden = zdj < 2; $("zz-film").hidden = !MOZE_USUWAC || n < 2; $("zz-zmniejsz").hidden = !MOZE_USUWAC || !wyb.some(p => p.rodzaj === "film");
  $("zz-autor").hidden = !W_PROGRAMIE;
  $("zz-dok").hidden = !W_PROGRAMIE || !wyb.some(p => p.rodzaj === "zdjecie");
  $("zz-album").hidden = !W_PROGRAMIE;
  $("zz-z-albumu").hidden = !(W_PROGRAMIE && g.zrodlo.typ === "kolekcja" && g.zrodlo.kol === "album");
  const dok = wyb.filter(p => p.rodzaj === "zdjecie"), wszDok = dok.length && dok.every(p => p.dokument);
  $("zz-dok").textContent = wszDok ? "📷 Zmień na zdjęcia" : "📄 Zmień na dokumenty";
  $("zz-wszystkie").textContent = g.pliki.length && g.pliki.every(p => g.zazn.has(p.id)) ? "☐ Odznacz" : "☑ Wszystkie";
}
const zaznaczone = () => g.pliki.filter(p => g.zazn.has(p.id));
function koniecZazn() { g.zazn.clear(); g.ostatnioZazn = -1; g.trybZazn = false; zamknijMenuAlb(); odswiezZazn(); }
// ☑ tryb zaznaczania (przycisk w pasku): klik zaznacza, pasek z „Wszystkie / Odznacz” widać od razu
$("zaznacz-btn").onclick = () => {
  if (g.trybZazn || g.zazn.size) { koniecZazn(); return; }
  g.trybZazn = true; odswiezZazn();
  toastG(matchMedia("(hover:none)").matches ? "☑ Stukaj zdjęcia, żeby je zaznaczyć." : "☑ Klikaj zdjęcia, żeby je zaznaczyć — albo przeciągnij myszą, żeby zaznaczyć oknem. „☑ Wszystkie” zaznacza cały widok.");
};
// ⬚ zaznaczanie oknem: przeciągnij myszą po siatce (z Ctrl / Shift — dodaje do zaznaczonych)
const ramka = {start: null, akt: false, baza: null, el: null, klatka: 0};
$("siatka").addEventListener("pointerdown", e => {
  if (e.pointerType !== "mouse" || e.button !== 0 || e.target.closest("button, .wiecej, input, a")) return;
  ramka.start = {x: e.clientX, y: e.clientY + $("siatka").scrollTop}; ramka.akt = false;
  ramka.baza = e.ctrlKey || e.metaKey || e.shiftKey ? new Set(g.zazn) : new Set();
});
addEventListener("pointermove", e => {
  if (!ramka.start) return;
  const s = $("siatka"), y0 = ramka.start.y - s.scrollTop;
  if (!ramka.akt) {
    if (Math.hypot(e.clientX - ramka.start.x, e.clientY - y0) < 8) return;
    ramka.akt = true; document.body.classList.add("ciagnie");
    ramka.el = document.createElement("div"); ramka.el.id = "ramka-zazn"; document.body.append(ramka.el);
  }
  const r = s.getBoundingClientRect();  // przewijanie przy krawędzi
  if (e.clientY > r.bottom - 30) s.scrollTop += 18; else if (e.clientY < r.top + 30) s.scrollTop -= 18;
  const x1 = Math.min(ramka.start.x, e.clientX), x2 = Math.max(ramka.start.x, e.clientX);
  const ya = ramka.start.y - s.scrollTop, y1 = Math.min(ya, e.clientY), y2 = Math.max(ya, e.clientY);
  Object.assign(ramka.el.style, {left: x1 + "px", top: Math.max(r.top, y1) + "px", width: (x2 - x1) + "px",
                                 height: (Math.min(r.bottom, y2) - Math.max(r.top, y1)) + "px"});
  cancelAnimationFrame(ramka.klatka);
  ramka.klatka = requestAnimationFrame(() => {
    const z = new Set(ramka.baza);
    s.querySelectorAll(".k").forEach(k => {
      const b = k.getBoundingClientRect(), p = g.pliki[+k.dataset.i];
      if (p && b.right > x1 && b.left < x2 && b.bottom > y1 && b.top < y2) z.add(p.id);
    });
    g.zazn = z; odswiezZazn();
  });
});
addEventListener("pointerup", () => {
  if (!ramka.start) return;
  if (ramka.akt) { g.poRamce = true; setTimeout(() => { g.poRamce = false; }, 50); ramka.el.remove(); document.body.classList.remove("ciagnie"); }
  ramka.start = null; ramka.akt = false;
});
$("zz-koniec").onclick = koniecZazn;
$("zz-wszystkie").onclick = async () => {
  if (g.pliki.length && g.pliki.every(p => g.zazn.has(p.id))) {  // ☐ Odznacz — w trybie zaznaczania pasek zostaje
    if (g.trybZazn) { g.zazn.clear(); g.ostatnioZazn = -1; odswiezZazn(); } else koniecZazn();
    return;
  }
  // wszystkie z widoku — także jeszcze niewczytane (do 5000)
  while (g.pliki.length < g.razem && g.pliki.length < 5000) { const n = g.pliki.length; await wczytajPliki(true); if (g.pliki.length === n) break; }
  for (const p of g.pliki) g.zazn.add(p.id);
  odswiezZazn();
};
$("zz-data").onclick = () => { const w = zaznaczone(); if (w.length) oknoDaty(w[0], w); };
$("zz-miejsce").onclick = () => { const w = zaznaczone(); if (w.length) oknoLokalizacji(w[0], w); };
$("zz-usun").onclick = async () => {
  const w = zaznaczone(); if (!w.length) return;
  if (w.length > 1 && !await oknoTak(`Usunąć ${liczbaZdjec(w.length)}? Trafią do kosza programu (Odłożone/Usunięte) — można cofnąć.`)) return;
  await usunPliki(w); koniecZazn();
};
$("zz-dok").onclick = async () => {
  const w = zaznaczone().filter(p => p.rodzaj === "zdjecie"); if (!w.length) return;
  const tak = !w.every(p => p.dokument);
  const r = await zmienTyp(w, tak); if (!r) return;
  if (g.rodzaj || g.zrodlo.typ === "folder") { koniecZazn(); wczytajLata(true).catch(() => {}); wczytajPliki().catch(() => {}); } else odswiezZazn();
};
$("zz-album").onclick = e => {
  e.stopPropagation();
  if (document.querySelector(".menu-alb")) { zamknijMenuAlb(); return; }
  menuAlbumow($("zz"), zaznaczone().map(p => p.id), n => toastG(`＋ Dodano do „${n}”: ${liczbaZdjec(g.zazn.size)}`));
};
$("zz-z-albumu").onclick = async () => {
  const w = zaznaczone(); if (!w.length) return;
  await post("/api/g/album/usun-pliki", {album: g.zrodlo.album, ids: w.map(p => p.id)});
  koniecZazn(); wczytajPliki().catch(() => {}); toastG(`− Usunięto z albumu: ${liczbaZdjec(w.length)} (pliki zostają na dysku)`);
};
$("zz-zip").onclick = () => pobierzZip({ids: zaznaczone().map(p => p.id)});
// ⬇ ZIP: zaznaczone albo cały album — przeglądarka pobiera plik (bez czekania na spakowanie całości)
async function pobierzZip(co) {
  try {
    const r = co.ids ? await post("/api/g/zip", {ids: co.ids}) : {klucz: ""};
    const a = document.createElement("a");
    a.href = url("/api/g/zip", co.ids ? {k: r.klucz} : {album: co.album});
    a.download = ""; document.body.append(a); a.click(); a.remove();
    toastG("⬇ Pobieranie ZIP rozpoczęte — zdjęcia w oryginalnej jakości.");
  } catch (e) { toastG("Nie udało się: " + e.message); }
}
// menu albumów (podgląd i zaznaczone): istniejące + nowy
async function menuAlbumow(gdzie, ids, gotowe) {
  const m = document.createElement("div"); m.className = "menu-alb"; m.onclick = ev => ev.stopPropagation();
  m.textContent = "Wczytuję…"; gdzie.append(m);
  const r = await api("/api/g/albumy"); m.replaceChildren();
  for (const a of r.albumy) m.append(przycisk(`🗂 ${a.nazwa}`, async () => {
    await post("/api/g/album/dodaj", {album: a.id, ids}); zamknijMenuAlb(); gotowe(a.nazwa);
  }));
  m.append(przycisk("＋ Nowy album…", async () => {
    const n = await oknoWpisz("Nazwa nowego albumu:"); if (!n) return;
    const w = await post("/api/g/album/nowy", {nazwa: n, ids}); zamknijMenuAlb(); gotowe(w.nazwa);
  }));
}
// telefon: przytrzymanie palcem na miniaturze zaczyna zaznaczanie
$("siatka").addEventListener("pointerdown", e => {
  const k = e.target.closest(".k"); if (!k || e.pointerType === "mouse") return;
  clearTimeout(g.dlugieZegar);
  const x = e.clientX, y = e.clientY;
  g.dlugieZegar = setTimeout(() => { g.dlugie = true; zaznacz(+k.dataset.i); if (navigator.vibrate) navigator.vibrate(30); }, 520);
  const stop = ev => { if (ev.type !== "pointermove" || Math.hypot(ev.clientX - x, ev.clientY - y) > 10) { clearTimeout(g.dlugieZegar); off(); } };
  const off = () => ["pointerup", "pointercancel", "pointermove"].forEach(t => $("siatka").removeEventListener(t, stop));
  ["pointerup", "pointercancel", "pointermove"].forEach(t => $("siatka").addEventListener(t, stop));
});
$("siatka").addEventListener("contextmenu", e => { if (e.target.closest(".k") && g.dlugie) e.preventDefault(); });
document.addEventListener("keydown", e => {
  if (!$("pelny").hidden || !$("ed").hidden) return;
  if (!$("dt").hidden) { if (e.key === "Escape") $("dt").hidden = true; if (e.key === "Enter") $("dt-zapisz").click(); return; }
  if (!$("lok").hidden) { if (e.key === "Escape") zamknijLok(); return; }
  if (/^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName)) return;
  if (e.key === "Escape" && g.zazn.size) koniecZazn();
  if ((e.ctrlKey || e.metaKey) && (e.key === "a" || e.key === "A") && g.pliki.length) { e.preventDefault(); $("zz-wszystkie").click(); }
  if (e.key === "Delete" && g.zazn.size && MOZE_USUWAC) $("zz-usun").click();
});

// ---------- podgląd na cały ekran ----------
async function pokazPelny(lista, poz) {
  g.lista = lista; g.poz = poz;
  $("pelny").hidden = false; zoomReset();
  const p = lista[poz], t = $("pelny-tresc"); t.replaceChildren();
  if (p.rodzaj === "film") {
    const v = document.createElement("video"); v.controls = true; v.autoplay = true; v.playsInline = true;
    // MP4/MOV/WebM — oryginał; stare formaty (AVI, MPG, 3GP, WMV…) albo błąd (HEVC) — MP4 przerabiany w locie (ffmpeg)
    const natywny = /\.(mp4|m4v|mov|webm)$/i.test(p.nazwa || "");
    const zrodla = [...(natywny ? [url("/api/g/film", {id: p.id})] : []), ...(NA_IOS ? [url("/api/g/film-hls", {id: p.id})] : []), url("/api/g/film-mp4", {id: p.id}),
                    url("/api/g/film-mp4", {id: p.id, f: "webm"})];
    let nr = 0; const pasek = () => { if (/film-mp4/.test(zrodla[nr])) filmPasek(v, zrodla[nr]); };
    const info = document.createElement("div"); info.className = "film-info";
    info.textContent = "⏳ Przygotowuję stary format filmu…"; info.hidden = natywny;
    v.onplaying = () => { info.hidden = true; };
    v.src = zrodla[0];
    v.onerror = () => {  // np. HEVC z iPhone'a albo AVI — kolejne źródło: MP4, potem WebM (przerabiane w locie)
      if (++nr < zrodla.length) { info.hidden = false; v.src = zrodla[nr]; v.play().catch(() => {}); pasek(); return; }
      const b = document.createElement("div"); b.className = "film-blad";
      b.append("🎬 Tego filmu nie da się odtworzyć (uszkodzony albo nietypowy format).", document.createElement("br"));
      if (W_PROGRAMIE) {
        const o = document.createElement("button"); o.textContent = "⤢ Otwórz w programie Windows"; o.onclick = e => { e.stopPropagation(); otworzWProgramie(p); }; b.append(o);
      } else {
        const a = document.createElement("a"); a.href = url("/api/g/film", {id: p.id}); a.download = p.nazwa; a.textContent = "⬇ Pobierz film"; b.append(a);
      }
      t.replaceChildren(b);
    };
    v.onended = () => { if (g.pokaz) krokPokazu(); };
    t.append(v, info); pasek();
  } else {
    const mini = new Image(); mini.src = miniatura(p.id); t.append(mini);  // najpierw szybka miniatura
    const im = new Image(); im.src = url("/api/g/podglad", {id: p.id});
    im.onload = () => { if (g.lista[g.poz] === p) { t.replaceChildren(im); zoomRysuj(); } };
  }
  $("pelny-opis").textContent = `${p.nazwa} · ${dataTxt(p.data)}`;
  $("pelny-opis").title = "Kółko myszy / szczypanie = powiększenie · dwuklik = 250% · przeciągnij, żeby przesunąć · 0 = całe";
  narzedziaPelnego(p); miniMapa(p);
  if (!$("wl").hidden) wlasciwosci(p);
  $("p-seria").hidden = true;
  if (p.rodzaj === "zdjecie") {  // 🔀 czy to zdjęcie jest częścią serii (kilka ujęć w parę sekund)?
    api("/api/g/seria", {id: p.id}).then(r => { if (biezacy() === p && r.ids.length > 1) { $("p-seria").hidden = false;
      $("p-seria").textContent = `🔀 Seria (${r.ids.length})`; p.seria = r.ids; } }).catch(() => {});
  }
  if (p.miejsce === undefined) {
    try {
      const d = await api("/api/g/plik", {id: p.id}); p.miejsce = d.miejsce; p.ulubione = d.ulubione; p.dokument = d.dokument;
      p.ocena = d.ocena || 0; p.tagi = d.tagi || [];
      if (p.lat == null && d.lat != null) { p.lat = d.lat; p.lon = d.lon; }
    }
    catch (e) { p.miejsce = null; }
  }
  if (g.lista[g.poz] === p) { narzedziaPelnego(p); miniMapa(p); }
  if (g.lista[g.poz] === p && p.miejsce) $("pelny-opis").textContent += " · " + p.miejsce;
  if (g.lista[g.poz] === p && p.albumy) $("pelny-opis").textContent += " · 🗂 " + p.albumy;
  if (p.rodzaj === "zdjecie") {  // 👤 kto jest na zdjęciu (imiona nadane w „Osoby”)
    if (p.osoby === undefined) {
      try { p.osoby = [...new Set((await api("/api/g/twarze-pliku", {id: p.id})).twarze.map(t => t.nazwa).filter(Boolean))]; }
      catch (e) { p.osoby = []; }
    }
    if (g.lista[g.poz] === p && p.osoby.length) $("pelny-opis").textContent += " · 👤 " + p.osoby.join(", ");
  }
  $("pelny").querySelector(".pop").hidden = poz <= 0;
  $("pelny").querySelector(".nast").hidden = poz >= lista.length - 1;
}
// mała mapa w rogu podglądu: gdzie zrobiono zdjęcie; klik = duża mapa w tym miejscu
function miniMapa(p) {
  const el = $("mini-mapa");
  if (!p || p.lat == null || typeof L === "undefined") { el.hidden = true; return; }
  el.hidden = false;
  if (!g.miniMapa) {
    g.miniMapa = L.map("mini-mapa-m", {zoomControl: false, attributionControl: false, dragging: false, scrollWheelZoom: false,
                                       doubleClickZoom: false, boxZoom: false, keyboard: false, touchZoom: false});
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {maxZoom: 19}).addTo(g.miniMapa);
    g.miniZnacznik = L.marker([p.lat, p.lon]).addTo(g.miniMapa);
    el.onclick = e => {
      e.stopPropagation();
      naMape(g.lista[g.poz]);
    };
  }
  g.miniZnacznik.setLatLng([p.lat, p.lon]);
  setTimeout(() => { g.miniMapa.invalidateSize(); g.miniMapa.setView([p.lat, p.lon], 13); }, 30);
  $("mini-mapa-t").textContent = p.miejsce ? "📍 " + p.miejsce : "📍 pokaż na dużej mapie";
}
// 🗺 „Zlokalizuj na mapie”: duża mapa z wyróżnionym miejscem zdjęcia i powrotem do tego samego zdjęcia
async function naMape(p, powrot = true) {
  if (!p) return;
  if (p.lat === undefined || p.lat === null) try { const d = await api("/api/g/plik", {id: p.id}); p.lat = d.lat; p.lon = d.lon; if (p.miejsce == null) p.miejsce = d.miejsce; } catch (e) { toastG(e.message); return; }
  if (p.lat == null) { toastG("To zdjęcie nie ma zapisanego miejsca." + (MOZE_USUWAC ? " Wskażesz je przyciskiem „Dodaj miejsce”." : "")); return; }
  const skad = powrot ? {lista: g.lista, poz: g.poz, widok: g.widok, y: scrollY} : null;
  if (!$("pelny").hidden) zamknijPelny();
  widok("mapa"); window.katZeStartu = powrot ? 0 : 1;
  try { await pokazMape(); } catch (e) { info(e.message); }
  if (g.widok !== "mapa") return;
  if (g.cel) g.cel.remove();
  g.skad = skad; info(""); g.mapa.invalidateSize({animate: false}); g.mapa.setView([p.lat, p.lon], 16, {animate: false});
  const div = document.createElement("div"); div.className = "popup"; const im = new Image(); im.src = miniatura(p.id); im.alt = ""; im.title = "Kliknij, aby zobaczyć całe";
  const wroc = () => { if (!wrocZMapy()) pokazPelny([p], 0); }; im.onclick = wroc;
  const n = document.createElement("div"); n.className = "n"; n.textContent = p.miejsce || "Miejsce zdjęcia";
  const d = document.createElement("div"); d.className = "m"; d.textContent = dataTxt(p.data);
  const b = document.createElement("button"); b.className = "wroc-zdj"; b.textContent = skad ? "← Wróć do zdjęcia" : "🔍 Całe zdjęcie"; b.onclick = wroc; div.append(im, n, d, b);
  g.cel = L.circleMarker([p.lat, p.lon], {radius: 13, color: "#fff", weight: 4, fillColor: "#7c3aed", fillOpacity: 1}).addTo(g.mapa).bindPopup(div, {maxWidth: 260, autoPanPadding: [20, 60]}).openPopup();
}
function wrocZMapy() {
  const s = g.skad; if (!s || g.widok !== "mapa") return false;
  g.skad = null; g.widok = s.widok; uklad(); scrollTo(0, s.y); pokazPelny(s.lista, s.poz); return true;
}
// aplikacja na telefonie, ekran Start: od razu mapa z tym zdjęciem
async function zlokalizuj(id) { await g.start; let p; try { p = await api("/api/g/plik", {id}); } catch (e) { toastG(e.message); return; } naMape(p, false); }
$("p-namape").onclick = e => { e.stopPropagation(); naMape(biezacy()); };
document.addEventListener("keydown", e => { if (e.key === "Escape" && $("pelny").hidden && $("lok").hidden && !e.defaultPrevented && wrocZMapy()) { e.preventDefault(); e.stopImmediatePropagation(); } });   // inaczej ten sam Esc zamknąłby zdjęcie
function zamknijPelny() { stopPokaz(); $("pelny").hidden = true; $("pelny-tresc").replaceChildren(); zoomReset(); zamknijMenuAlb(); }

// ---------- powiększanie: kółko myszy (do kursora), dwuklik, szczypanie na telefonie, przeciąganie ----------
const zoom = {s: 1, x: 0, y: 0, palce: new Map(), start: null, zegar: null};
const obrazPelny = () => $("pelny-tresc").querySelector("img");
function zoomUstaw(s, px, py) {  // s — nowa skala; (px, py) — punkt ekranu, który ma zostać pod kursorem
  const im = obrazPelny(); if (!im) return;
  s = Math.min(8, Math.max(1, s));
  const r = im.getBoundingClientRect();
  const cx = (px ?? r.left + r.width / 2) - r.left, cy = (py ?? r.top + r.height / 2) - r.top;
  zoom.x += cx - cx * s / zoom.s; zoom.y += cy - cy * s / zoom.s; zoom.s = s;
  if (s === 1) { zoom.x = 0; zoom.y = 0; }
  zoomRysuj();
  const e = $("pelny-skala"); e.textContent = Math.round(s * 100) + "%"; e.style.opacity = s > 1 ? 1 : 0;
  clearTimeout(zoom.zegar); zoom.zegar = setTimeout(() => { e.style.opacity = 0; }, 1200);
}
function zoomRysuj() {
  const im = obrazPelny(); if (!im) return;
  im.style.transform = zoom.s === 1 ? "" : `translate(${zoom.x}px, ${zoom.y}px) scale(${zoom.s})`;
  im.classList.toggle("zoom", zoom.s > 1);
}
// obraz zaczyna się pod paskiem narzędzi (pasek zawija się w wąskim oknie — mierzymy jego wysokość)
new ResizeObserver(() => $("pelny").style.setProperty("--pn", ($("pelny").querySelector(".narz").offsetHeight || 58) + "px"))
  .observe($("pelny").querySelector(".narz"));
function zoomReset() { zoom.s = 1; zoom.x = 0; zoom.y = 0; zoom.palce.clear(); zoomRysuj(); $("pelny-skala").style.opacity = 0; }
$("pelny-tresc").addEventListener("wheel", e => {
  if (!obrazPelny()) return;
  e.preventDefault();
  zoomUstaw(zoom.s * Math.exp(-e.deltaY * (e.deltaMode === 1 ? 0.05 : 0.0022)), e.clientX, e.clientY);
}, {passive: false});
$("pelny-tresc").addEventListener("dblclick", e => {
  if (e.target.tagName !== "IMG") return;
  e.preventDefault(); zoomUstaw(zoom.s > 1 ? 1 : 2.5, e.clientX, e.clientY);
});
$("pelny-tresc").addEventListener("pointerdown", e => {
  if (e.target.tagName !== "IMG") return;
  zoom.palce.set(e.pointerId, {x: e.clientX, y: e.clientY});
  e.target.setPointerCapture(e.pointerId);
  if (zoom.palce.size === 2) {
    const [a, b] = [...zoom.palce.values()];
    zoom.start = {d: Math.hypot(a.x - b.x, a.y - b.y), s: zoom.s};
  }
  e.target.classList.add("ciagnie");
});
$("pelny-tresc").addEventListener("pointermove", e => {
  const p = zoom.palce.get(e.pointerId); if (!p) return;
  if (zoom.palce.size === 2 && zoom.start) {  // szczypanie
    p.x = e.clientX; p.y = e.clientY;
    const [a, b] = [...zoom.palce.values()];
    zoomUstaw(zoom.start.s * Math.hypot(a.x - b.x, a.y - b.y) / zoom.start.d, (a.x + b.x) / 2, (a.y + b.y) / 2);
  } else if (zoom.s > 1) {  // przesuwanie powiększonego zdjęcia
    zoom.x += e.clientX - p.x; zoom.y += e.clientY - p.y; p.x = e.clientX; p.y = e.clientY; zoomRysuj();
  }
});
for (const t of ["pointerup", "pointercancel"]) $("pelny-tresc").addEventListener(t, e => {
  zoom.palce.delete(e.pointerId); if (zoom.palce.size < 2) zoom.start = null;
  const im = obrazPelny(); if (im && !zoom.palce.size) im.classList.remove("ciagnie");
});
function krok(d) { const n = g.poz + d; if (n >= 0 && n < g.lista.length) pokazPelny(g.lista, n); }
function krokRecznie(d) { stopPokaz(); krok(d); }
$("pelny").querySelector(".zam").onclick = zamknijPelny;
$("pelny").querySelector(".pop").onclick = e => { e.stopPropagation(); krokRecznie(-1); };
$("pelny").querySelector(".nast").onclick = e => { e.stopPropagation(); krokRecznie(1); };
$("pelny").onclick = e => { if (e.target.id === "pelny" || e.target.id === "pelny-tresc") zamknijPelny(); };
document.addEventListener("keydown", e => {
  if ($("pelny").hidden) return;
  if (!$("dt").hidden) { if (e.key === "Escape") $("dt").hidden = true; if (e.key === "Enter") $("dt-zapisz").click(); return; }
  if (e.key === "Escape") { if (g.pokaz) stopPokaz(); else if (zoom.s > 1) zoomReset(); else zamknijPelny(); }
  if (e.key === "ArrowLeft" && zoom.s === 1) krokRecznie(-1);
  if (e.key === "ArrowRight" && zoom.s === 1) krokRecznie(1);
  if (e.key === "p" || e.key === "P") przelaczPokaz();
  if ((e.key === "f" || e.key === "F") && W_PROGRAMIE) $("p-ulub").click();
  if (/^[1-5]$/.test(e.key) && W_PROGRAMIE && window.ocenBiezacy) window.ocenBiezacy(+e.key);   // ★1–★5
  if (!$("lok").hidden) { if (e.key === "Escape") zamknijLok(); return; }
  if (e.key === "Delete" && MOZE_USUWAC) $("p-usun").click();
  if ((e.key === "l" || e.key === "L") && MOZE_USUWAC) $("p-miejsce").click();
  if (e.key === "i" || e.key === "I") $("p-info").click();
  if (e.key === "m" || e.key === "M") $("p-namape").click();
  if ((e.key === "d" || e.key === "D") && W_PROGRAMIE && !$("p-dok").hidden) $("p-dok").click();
  if (e.key === "+" || e.key === "=") zoomUstaw(zoom.s * 1.4);
  if (e.key === "-") zoomUstaw(zoom.s / 1.4);
  if (e.key === "0") zoomUstaw(1);
});
let dotyk = null;  // przesuwanie palcem na telefonie
$("pelny").addEventListener("touchstart", e => { dotyk = e.touches.length === 1 ? e.touches[0].clientX : null; }, {passive: true});
$("pelny").addEventListener("touchend", e => {
  if (dotyk === null || zoom.s > 1 || zoom.palce.size) { dotyk = null; return; }  // powiększone: palec przesuwa
  const d = e.changedTouches[0].clientX - dotyk; dotyk = null;
  if (Math.abs(d) > 50) krokRecznie(d < 0 ? 1 : -1);
});

// ---------- mapa ----------
// 🗺 rodzaje mapy takie same jak w Podróżach: przełącznik w prawym górnym rogu, wybór pamiętany i wspólny dla map Przeglądarki
function warstwyMapy(mapa, blad) {
  const osm = '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a>';
  const w = {
    "Mapa": L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {maxZoom: 19, attribution: osm}),
    "Satelita": L.satelita(),
    "Góry i szlaki": L.tileLayer("https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png", {maxZoom: 19, maxNativeZoom: 17, attribution: osm + ", SRTM &copy; OpenTopoMap (CC-BY-SA)"}),
  };
  let wybor = "Mapa"; try { wybor = localStorage.getItem("rodzaj-mapy") || wybor; } catch (e) { /* bez pamięci */ }
  if (blad) for (const x of Object.values(w)) x.on("tileerror", blad);
  (w[wybor] || w["Mapa"]).addTo(mapa);
  L.control.layers(w, null, {position: "topright"}).addTo(mapa);
  mapa.on("baselayerchange", e => { try { localStorage.setItem("rodzaj-mapy", e.name); } catch (x) { /* bez pamięci */ } });
}
let mapaWczytuje = null;   // dwa wywołania naraz nie mogą dodać pinezek podwójnie
function pokazMape() { return mapaWczytuje ||= wczytajMape().finally(() => { mapaWczytuje = null; }); }
async function wczytajMape() {
  if (!g.mapa) {
    g.mapa = L.map("mapa", {doubleClickZoom: false, worldCopyJump: true}).setView([52, 19], 6);
    let bledy = 0;
    warstwyMapy(g.mapa, () => { if (++bledy === 3) info("Mapa się nie wczytuje. Sprawdź internet albo wybierz inny rodzaj mapy (pinezki działają)."); });
  }
  setTimeout(() => g.mapa.invalidateSize(), 50);
  if (g.punkty) return;
  info("Wczytuję miejsca…");
  const r = await api("/api/g/mapa");
  g.punkty = r.punkty;
  if (g.klaster) g.mapa.removeLayer(g.klaster);
  g.klaster = L.klikGrupy(L.markerClusterGroup({chunkedLoading: true, maxClusterRadius: 50, showCoverageOnHover: false}), g.mapa);
  const markery = g.punkty.map(([id, lat, lon, film]) => {
    const m = L.marker([lat, lon], {title: film ? "film" : "zdjęcie", draggable: MOZE_USUWAC, autoPan: true});
    m.on("click", () => otworzPinezke(m, id, film));
    if (MOZE_USUWAC) m.on("dragend", () => {  // 📍 przesunięta pinezka = nowe miejsce zdjęcia
      const ll = m.getLatLng(), stare = [lat, lon];
      ustawLokalizacje([id], ll.lat, ll.lng, {[id]: stare}).then(ok => {
        if (ok) { lat = ll.lat; lon = ll.lng; } else m.setLatLng(stare);
      });
    });
    m.on("dblclick", e => { L.DomEvent.stop(e); pelnyZPinezki(id, film); });
    return m;
  });
  g.klaster.addLayers(markery);
  g.mapa.addLayer(g.klaster);
  if (markery.length) g.mapa.fitBounds(g.klaster.getBounds(), {padding: [30, 30], maxZoom: 14, animate: false});   // animacja nadpisałaby „Zlokalizuj na mapie”
  info(markery.length
    ? `${markery.length.toLocaleString("pl-PL")} zdjęć i filmów na mapie · kliknij pinezkę = miniatura, dwa razy = całe zdjęcie` +
      (MOZE_USUWAC ? " · przeciągnij pinezkę = zmień miejsce" : "")
    : "Brak zdjęć z zapisanym miejscem (GPS).");
}
function info(t) { $("mapa-info").hidden = !t; $("mapa-info").textContent = t || ""; }
async function otworzPinezke(m, id, film) {
  const div = document.createElement("div"); div.className = "popup";
  div.innerHTML = film ? '<div style="font-size:48px;text-align:center">🎬</div>' : "";
  if (!film) {
    const im = new Image(); im.src = miniatura(id); im.alt = ""; im.title = "Kliknij, aby zobaczyć całe";
    im.onclick = () => pelnyZPinezki(id, film); div.append(im);
  }
  const n = document.createElement("div"); n.className = "n"; n.textContent = "…";
  const d = document.createElement("div"); d.className = "m";
  const b = document.createElement("button"); b.textContent = film ? "▶ Odtwórz" : "🔍 Całe zdjęcie";
  b.onclick = () => pelnyZPinezki(id, film);
  div.append(n, d, b);
  if (MOZE_USUWAC) {
    const u = document.createElement("button"); u.textContent = "✖ Usuń lokalizację"; u.className = "lok-usun";
    u.onclick = async () => {
      const ll = m.getLatLng();
      if (await ustawLokalizacje([id], null, null, {[id]: [ll.lat, ll.lng]})) { g.klaster.removeLayer(m); }
    };
    div.append(u);
  }
  m.bindPopup(div, {maxWidth: 260}).openPopup();
  try {
    const p = await api("/api/g/plik", {id});
    n.textContent = p.nazwa; d.textContent = dataTxt(p.data) + (p.miejsce ? " · " + p.miejsce : "");
  } catch (e) { n.textContent = e.message; }
}
async function pelnyZPinezki(id, film) {
  let p;
  try { p = await api("/api/g/plik", {id}); } catch (e) { p = {id, nazwa: "", data: null}; }
  p.rodzaj = film ? "film" : "zdjecie";
  pokazPelny([p], 0);
}

// ---------- zwarty nagłówek: tytuł, ⋯ menu, 📊 wykres, 💽 dyski, 🔍 na telefonie ----------
const naglowek = (() => {
  const czytaj = (k, d) => { try { const v = localStorage.getItem(k); return v === null ? d : v === "1"; } catch (e) { return d; } };
  return {wykres: czytaj("kat_g_wykres", innerWidth > 760), dyski: czytaj("kat_g_dyski", false)};
})();
function zapamietaj(k, v) { try { localStorage.setItem(k, v ? "1" : "0"); } catch (e) { /* bez pamięci */ } }
function tytul(ikona, nazwa) {
  const h = $("tytul"); h.replaceChildren(ikona);
  const t = document.createElement("span"); t.className = "t"; t.textContent = " " + nazwa; h.append(t);
  h.title = nazwa;
}
function pokazDyski() {
  const p = g.zakres === "przegladarka";
  $("prz").hidden = !p || !naglowek.dyski;
  $("dyski-btn").classList.toggle("akt", p && naglowek.dyski);
}
$("dyski-btn").onclick = () => { naglowek.dyski = !naglowek.dyski; zapamietaj("kat_g_dyski", naglowek.dyski); pokazDyski(); };
$("wykres-btn").onclick = () => { naglowek.wykres = !naglowek.wykres; zapamietaj("kat_g_wykres", naglowek.wykres); uklad(); };
$("menu-btn").onclick = e => {
  e.stopPropagation(); $("menu").hidden = !$("menu").hidden;
  if (!$("menu").hidden && W_PROGRAMIE) odswiezUkrywanie();
};
// 🙈 ukryte albumy: główny przełącznik (włącz / wyłącz ukrywanie wszystkich albumów oznaczonych 🙈)
async function odswiezUkrywanie() {
  try { const r = await api("/api/g/albumy"); $("menu-ukr").checked = r.ukrywanie; $("menu-ukr-w").hidden = !r.ukrytych;
        $("menu-ukr-w").lastChild.textContent = ` 🙈 Ukrywaj wybrane albumy (${r.ukrytych})`; } catch (e) { /* bez zmian */ }
}
async function ustawUkrywanie(wlacz) {
  await post("/api/g/ukrywanie", {wlacz});
  toastG(wlacz ? "🙈 Ukryte albumy znów są ukryte" : "👁 Pokazuję wszystko — także ukryte albumy (włączysz w ⋯ albo w ⭐ Kolekcje)");
  g.punkty = null; g.przeladuj = true;
  if (g.widok === "kolekcje") rysujKolekcje(); else if (g.zrodlo.typ === "os") { g.przeladuj = false; start(); } else pokazWyniki(g.zrodlo);
}
$("menu-ukr").onchange = () => ustawUkrywanie($("menu-ukr").checked).catch(e => toastG(e.message));
$("menu").onclick = e => { if (e.target.tagName === "BUTTON" && !e.target.closest(".menu-rz")) $("menu").hidden = true; };
document.addEventListener("click", e => { if (!$("menu").hidden && !e.target.closest(".menu-w")) $("menu").hidden = true; });
// --- przestrzeń robocza: rozmiar miniatur, podpisy, chowanie pasków, pełny ekran (zapamiętane na tym urządzeniu) ---
const telefonWaski = matchMedia("(max-width:600px)").matches;
const robocza = (() => {
  let z = {};
  try { z = JSON.parse(localStorage.getItem("kat_g_robocza") || "{}"); } catch (e) { /* bez pamięci */ }
  return {kafel: z.kafel || (telefonWaski ? 105 : 200), podpisy: z.podpisy ?? !telefonWaski, chowaj: z.chowaj ?? true};
})();
const DUZE = telefonWaski ? 170 : 300;   // od tej wielkości kafelka mała miniatura byłaby rozmyta
function ustawRobocza(zmiany = {}) {
  const bylo = robocza.kafel >= DUZE;
  Object.assign(robocza, zmiany);
  robocza.kafel = Math.max(80, Math.min(380, robocza.kafel));
  document.documentElement.style.setProperty("--kafel", robocza.kafel + "px");
  document.body.classList.toggle("bez-podpisow", !robocza.podpisy);
  if (!robocza.chowaj) document.body.classList.remove("zwiniete");
  if (bylo !== (robocza.kafel >= DUZE)) document.querySelectorAll("#siatka .k[data-i] .ob > img").forEach(im => {
    const p = g.pliki[+im.closest(".k").dataset.i]; if (p && p.rodzaj === "zdjecie") im.src = miniatura(p.id, robocza.kafel >= DUZE);
  });
  $("kafel").value = $("kafel2").value = robocza.kafel; $("podpisy").checked = robocza.podpisy; $("chowaj").checked = robocza.chowaj;
  try { localStorage.setItem("kat_g_robocza", JSON.stringify(robocza)); } catch (e) { /* bez pamięci */ }
}
ustawRobocza();
$("kafel").oninput = () => ustawRobocza({kafel: +$("kafel").value});
$("kafel2").oninput = () => ustawRobocza({kafel: +$("kafel2").value});
$("kafel-mn").onclick = () => { ustawRobocza({kafel: robocza.kafel - 30}); };
$("kafel-wi").onclick = () => { ustawRobocza({kafel: robocza.kafel + 30}); };
$("podpisy").onchange = () => ustawRobocza({podpisy: $("podpisy").checked});
$("chowaj").onchange = () => ustawRobocza({chowaj: $("chowaj").checked});
$("siatka").addEventListener("wheel", e => {  // Ctrl + kółko = większe / mniejsze miniatury
  if (!e.ctrlKey) return;
  e.preventDefault(); ustawRobocza({kafel: robocza.kafel + (e.deltaY < 0 ? 20 : -20)});
}, {passive: false});
// dwa palce na siatce = większe / mniejsze miniatury
const szczypta = {d: 0, k: 0};
const rozstaw = e => Math.hypot(e.touches[0].clientX - e.touches[1].clientX, e.touches[0].clientY - e.touches[1].clientY);
$("siatka").addEventListener("touchstart", e => { if (e.touches.length === 2) { szczypta.d = rozstaw(e); szczypta.k = robocza.kafel; clearTimeout(g.dlugieZegar); } }, {passive: true});
$("siatka").addEventListener("touchmove", e => {
  if (e.touches.length !== 2 || !szczypta.d) return;
  e.preventDefault(); const k = Math.round(szczypta.k * rozstaw(e) / szczypta.d / 5) * 5;
  if (k !== robocza.kafel) ustawRobocza({kafel: k});
}, {passive: false});
$("siatka").addEventListener("touchend", e => { if (e.touches.length < 2) szczypta.d = 0; }, {passive: true});
let ostatniScroll = 0, chowanieDo = 0;
// Schowanie / pokazanie wykresu zmienia wysokość siatki. Przy samym dole przeglądarka sama cofa wtedy przewinięcie
// (o wysokość wykresu) — to nie jest ruch użytkownika: bez tej blokady wykres chował się i wracał w kółko (drganie).
function zwin(tak) {
  if (document.body.classList.contains("zwiniete") === tak) return;
  document.body.classList.toggle("zwiniete", tak);
  chowanieDo = performance.now() + 450;
  requestAnimationFrame(() => requestAnimationFrame(() => { ostatniScroll = $("siatka").scrollTop; }));
}
$("siatka").addEventListener("scroll", () => {
  const s = $("siatka"), y = s.scrollTop;
  if (performance.now() < chowanieDo) { ostatniScroll = y; return; }  // przeskok po zmianie układu
  if (robocza.chowaj) {
    const naDole = y + s.clientHeight >= s.scrollHeight - 4;
    if (y > 160 && y > ostatniScroll + 30) zwin(true);
    else if (y < 40 || (y < ostatniScroll - 30 && !naDole)) zwin(false);
  }
  if (Math.abs(y - ostatniScroll) > 30 || y < 40) ostatniScroll = y;
}, {passive: true});
const pelnyEkranMozliwy = !!(document.fullscreenEnabled && document.documentElement.requestFullscreen);
$("pelny-ekran").hidden = !pelnyEkranMozliwy;
$("pelny-ekran").onclick = () => {
  if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
  else document.documentElement.requestFullscreen().catch(() => {});
};
document.addEventListener("fullscreenchange", () => {
  $("pelny-ekran").textContent = document.fullscreenElement ? "⛶ Zamknij pełny ekran" : "⛶ Pełny ekran";
});
// --- filtr rodzaju: wszystko / zdjęcia / filmy / dokumenty (zapamiętany) ---
g.rodzaj = (() => { try { return localStorage.getItem("kat_g_rodzaj") || ""; } catch (e) { return ""; } })();
function rysujRodzaje() {
  document.querySelectorAll("#rodzaje button").forEach(b => b.classList.toggle("akt", b.dataset.r === g.rodzaj));
  $("rodzaj-sel").value = g.rodzaj;
  if (window.odswiezZnakFiltrow) odswiezZnakFiltrow();
}
$("rodzaje").onclick = e => { const b = e.target.closest("button"); if (b) ustawRodzaj(b.dataset.r); };
$("rodzaj-sel").onchange = () => ustawRodzaj($("rodzaj-sel").value);
function ustawRodzaj(r) {
  g.rodzaj = r; try { localStorage.setItem("kat_g_rodzaj", g.rodzaj); } catch (er) { /* bez pamięci */ }
  rysujRodzaje();
  g.punkty = null; g.rok = null; g.mies = null;
  if (g.zrodlo.typ === "os") start(); else pokazWyniki(g.zrodlo);
}
rysujRodzaje();
// --- ⇅ kolejność: od najnowszych / od najstarszych (zapamiętana) ---
g.kol = (() => { try { return localStorage.getItem("kat_g_kol") === "stare" ? "stare" : "nowe"; } catch (e) { return "nowe"; } })();
function rysujKolejnosc() {
  const nowe = g.kol === "nowe";
  $("kolejnosc-t").textContent = nowe ? " Od najnowszych" : " Od najstarszych";
  $("kolejnosc").title = (nowe ? "Teraz: od najnowszych" : "Teraz: od najstarszych") + " — kliknij, żeby odwrócić kolejność zdjęć";
  $("kolejnosc").firstChild.textContent = nowe ? "↓" : "↑";
  $("menu-kol").textContent = nowe ? "⇅ Kolejność: od najnowszych" : "⇅ Kolejność: od najstarszych";
}
$("kolejnosc").onclick = () => {
  g.kol = g.kol === "nowe" ? "stare" : "nowe";
  try { localStorage.setItem("kat_g_kol", g.kol); } catch (e) { /* bez pamięci */ }
  rysujKolejnosc();
  if (g.widok === "kolekcje" || g.widok === "mapa") return;  // zadziała przy następnym otwarciu listy
  // oś czasu: od pierwszego roku w nowej kolejności (najnowszy / najstarszy)
  if (g.zrodlo.typ === "os") { g.rok = null; g.mies = null; wczytajLata().catch(() => {}); } else pokazWyniki(g.zrodlo);
};
rysujKolejnosc();
$("menu-kol").onclick = () => $("kolejnosc").click();
// --- pasek Przeglądarki chowany strzałką (zapamiętane) ---
function ustawPasek(schowany) {
  document.body.classList.toggle("pasek-schowany", schowany);
  try { localStorage.setItem("kat_g_pasek", schowany ? "1" : "0"); } catch (e) { /* bez pamięci */ }
}
ustawPasek((() => { try { return localStorage.getItem("kat_g_pasek") === "1"; } catch (e) { return false; } })());
$("pasek-schowaj").onclick = () => ustawPasek(true);
$("pasek-pokaz").onclick = () => ustawPasek(false);
$("menu-pokaz").onclick = () => { if (g.pliki.length) { pokazPelny(g.pliki, 0); startPokaz(); } };
$("szukaj-btn").onclick = () => {
  const h = document.querySelector("header"), on = !h.classList.contains("szuka");
  h.classList.toggle("szuka", on); if (on) $("szukaj").focus();
};
$("szukaj").addEventListener("blur", () => {
  if (!$("szukaj").value.trim()) document.querySelector("header").classList.remove("szuka");
});

// ---------- przełączanie widoków ----------
function uklad() {  // co widać: oś czasu (wykres, miesiące), wyniki/kolekcja (sama siatka), kolekcje, mapa
  const w = g.widok, os = w === "os" && g.zrodlo.typ === "os";
  $("w-os").classList.toggle("akt", os); $("w-mapa").classList.toggle("akt", w === "mapa");
  $("w-kolekcje").classList.toggle("akt", w === "kolekcje" || (w === "os" && g.zrodlo.typ === "kolekcja"));
  $("w-dzien").classList.toggle("akt", w === "os" && (g.zrodlo.typ === "dzien" || g.zrodlo.typ === "miejsce"));
  $("w-osoby").classList.toggle("akt", w === "osoby" || (w === "os" && g.zrodlo.typ === "osoba"));
  $("w-foldery").classList.toggle("akt", w === "foldery");
  $("w-serie").classList.toggle("akt", w === "serie");
  $("w-gps").classList.toggle("akt", w === "gps");
  $("wiecej-btn").classList.toggle("akt", w === "serie" || w === "gps");
  $("wiecej-t").textContent = w === "serie" ? "Serie" : w === "gps" ? "Bez GPS" : "Więcej";
  $("drzewo").hidden = w !== "foldery"; document.body.classList.toggle("foldery", w === "foldery");
  $("os").hidden = w === "mapa"; $("lata").hidden = !os; $("miesiace").hidden = !os; tip(null);
  $("wykres").hidden = !os || !$("wykres").childElementCount || !naglowek.wykres;
  $("wykres-btn").hidden = !os; $("wykres-btn").classList.toggle("akt", naglowek.wykres);
  $("mapa").hidden = w !== "mapa"; $("mapa-info").hidden = w !== "mapa"; $("mapa-os").hidden = w !== "mapa";
  rysujFiltr();
}
function widok(w) {
  g.widok = w; g.skad = null; window.katZeStartu = 0;
  if (w === "os" && g.przeladuj) { g.przeladuj = false; g.zrodlo = {typ: "os"}; $("szukaj").value = ""; g.rok = null; start(); }
  else if (w === "os" && g.zrodlo.typ !== "os") { g.zrodlo = {typ: "os"}; $("szukaj").value = ""; wczytajPliki(); }
  uklad();
  if (w === "mapa") pokazMape().catch(e => info(e.message));
  if (w === "kolekcje") rysujKolekcje();
  if (w === "osoby") rysujOsoby();
  if (w === "foldery") rysujDrzewo();
  if (w === "serie") rysujSerie();
  if (w === "gps") rysujGps();
}
function pokazWyniki(zrodlo) {  // wyniki szukania, ulubione, album, tego dnia — w tej samej siatce
  g.zrodlo = zrodlo; g.widok = "os"; g.pliki = []; g.razem = 0;
  $("siatka").innerHTML = '<div class="pusto">Szukam…</div>';
  uklad(); return wczytajPliki().catch(e => { $("siatka").innerHTML = `<div class="pusto">${e.message}</div>`; });
}
$("wiecej-btn").onclick = e => { e.stopPropagation(); $("wiecej-menu").hidden = !$("wiecej-menu").hidden; $("menu").hidden = true; };
$("wiecej-menu").onclick = () => { $("wiecej-menu").hidden = true; };
document.addEventListener("click", e => { if (!e.target.closest("#wiecej-w")) $("wiecej-menu").hidden = true; });
document.addEventListener("keydown", e => { if (e.key === "Escape" && (!$("wiecej-menu").hidden || !$("menu").hidden || !$("filtry-menu").hidden)) { $("wiecej-menu").hidden = $("menu").hidden = $("filtry-menu").hidden = true; e.stopPropagation(); } }, true);
$("w-os").onclick = () => widok("os");
$("w-mapa").onclick = () => widok("mapa");
$("w-kolekcje").onclick = () => widok("kolekcje");
$("w-osoby").onclick = () => widok("osoby");
$("w-foldery").onclick = () => widok("foldery");
$("w-serie").onclick = () => widok("serie");
$("w-gps").onclick = () => widok("gps");
$("w-gps").hidden = !W_PROGRAMIE;   // 📍 propozycje lokalizacji — tylko na komputerze
$("w-dzien").onclick = () => { g.widok = "os"; pokazWyniki({typ: "dzien", md: mdDzis(), dni: 0}); };

// ---------- w oknie programu: zakres, zamykanie, udostępnianie na telefon ----------
if (W_PROGRAMIE) {
  document.body.classList.add("w-programie");
  $("zakres").hidden = false; $("na-telefon").hidden = false; $("zamknij").hidden = false;
  g.zakres = P.get("z") || "biblioteka"; $("zakres").value = g.zakres;
  $("zakres").onchange = () => { g.zakres = $("zakres").value; g.punkty = null; g.rok = null; ustawZakres(); start(); };
  $("zamknij").onclick = () => window.parent.postMessage("zamknij-galerie", "*");
  // 📖 pomoc programu (okno nadrzędne) — z menu ⋯ i klawiszem F1
  $("menu-pomoc").hidden = false;
  // zakładki schowane w Ustawieniach idą do „Więcej”; program liczy też, które są używane (tylko na tym komputerze)
  for (const id of (P.get("ukryte") || "").split(",")) if (/^w-[a-z]+$/.test(id) && $(id)) $("wiecej-menu").append($(id));
  document.querySelector(".seg.widoki").addEventListener("click", e => { const b = e.target.closest("button[id^='w-']"); if (b && e.isTrusted) window.parent.postMessage("uzycie:" + b.id, location.origin); }, true);
  document.addEventListener("keydown", e => { if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === "k") { e.preventDefault(); window.parent.postMessage("polecenia", location.origin); } });
  $("menu-pomoc").onclick = () => window.parent.postMessage("pomoc:przegladarka", "*");
  document.addEventListener("keydown", e => { if (e.key === "F1") { e.preventDefault(); window.parent.postMessage("pomoc:przegladarka", "*"); } });
  $("na-telefon").onclick = () => telefon(true);
  $("tel-zamknij").onclick = () => { $("telefon").hidden = true; };
  $("tel-wylacz").onclick = () => telefon(false);
  ustawZakres();
  if (P.get("tel") === "1") telefon(true);  // 📱 w nagłówku programu
}
if (!W_PROGRAMIE && P.get("pilot")) {  // telefon: powrót do pilota (stan komputera, kolejne kroki)
  $("zamknij").hidden = false; $("zamknij").textContent = "←"; $("zamknij").title = "Wróć do pilota";
  $("zamknij").onclick = () => { location.href = "/"; };
  if (P.get("ipad")) $("zamknij").hidden = true;   // na iPadzie między ekranami przełącza pasek z boku
  tytul(...({przegladarka: ["🔭", "Przeglądarka"], wszystko: ["🗂", "Projekt"]}[g.zakres] || ["📚", "Biblioteka"]));
}
function telSterowanie() {
  const c = $("tel-ster");
  if (c) return c.checked;
  try { return localStorage.getItem("katalogator_tel_ster") !== "0"; } catch (e) { return true; }
}
async function telefon(wlacz, pin) {
  $("telefon").hidden = false; $("tel-tresc").textContent = wlacz ? "Uruchamiam…" : "Wyłączam…";
  try {
    const r = await fetch(url("/api/telefon"), {method: "POST", headers: {"Content-Type": "application/json", "X-Token": TOKEN},
                                                 body: JSON.stringify({wlacz, zakres: g.zakres, sterowanie: telSterowanie(),
                                                                       ...(pin !== undefined ? {pin} : {})})});
    const j = await r.json();
    if (!r.ok || j.blad) throw new Error(j.blad || r.statusText);
    if (!j.wlaczone) { $("telefon").hidden = true; return; }
    const adr = j.adresy[0] || "";
    const qr = qrcode(0, "M"); qr.addData(adr); qr.make();
    $("tel-tresc").innerHTML = `<div class="qr"><div>${qr.createSvgTag({cellSize: 5, margin: 2})}</div>
      <div><div class="info">PIN</div><div class="pin"></div>
        <button id="tel-pin" class="tel-pin" title="Własny PIN — zapamiętany na stałe (np. łatwy do zapamiętania w domowej sieci)">✎ Ustaw swój PIN</button>
        <div class="info" id="tel-pin-info"></div></div></div>
      <div>Zeskanuj kod aparatem telefonu albo wpisz w przeglądarce telefonu: <code id="tel-adr"></code></div>
      <ul><li>Telefon musi być w tej samej sieci Wi-Fi — albo mieć włączony <b>Tailscale</b> (wtedy działa z każdego miejsca;
      adres zaczyna się od 100.): <span id="tel-inne"></span></li>
      <li>Windows może zapytać o zaporę — zaznacz <b>sieci prywatne</b> i kliknij <b>Zezwalaj</b>.</li>
      <li>Działa, dopóki komputer jest włączony: zamknięcie okna nie wyłącza telefonu (program pracuje w tle),
      a po ponownym uruchomieniu telefon włącza się sam — z tym samym PIN-em. Wyłączasz przyciskiem „Wyłącz” niżej.</li>
      <li>Na telefonie: pilot (postęp, kolejne kroki) i <b>🖥 Pełny program</b> — Duplikaty, Dokumenty, Podobne, Drzewo,
      kosz, jak na komputerze (gdy zaznaczone niżej „Pozwól sterować”).</li>
      <li><b>Spoza domu</b>: włącz w telefonie VPN do domu (WireGuard na domowym serwerze albo Tailscale) i otwórz ten sam adres.
      Programu nie wystawiamy wprost do internetu.</li></ul>
      <div class="qr" id="tel-ipad"><div id="tel-ipad-qr"></div><div><b>iPad</b>
        <div>Otwórz w Safari: <code id="tel-ipad-adr"></code></div>
        <div>Podaj PIN, dotknij „Udostępnij”, potem „Do ekranu początkowego”. Powstanie ikona Katalogatora.</div>
        <select id="tel-ipad-wybor" aria-label="Gdzie używasz iPada"></select></div></div>
      <label class="tel-ster"><input type="checkbox" id="tel-ster"> Pozwól sterować z telefonu (uruchamianie kroków, przerywanie)</label>
      <label class="tel-ster" id="tel-auto-w"><input type="checkbox" id="tel-auto"> Uruchamiaj Katalogator razem z Windows (w tle, bez okna) —
      telefon działa od razu po restarcie komputera</label>`;
    // ikona na iPadzie pamięta jeden adres, więc wybór jest tutaj: dom albo Tailscale (działa wszędzie)
    const wyb = $("tel-ipad-wybor"), rysujIpad = () => {
      const a = wyb.value + "ipad", q = qrcode(0, "M"); q.addData(a); q.make();
      $("tel-ipad-qr").innerHTML = q.createSvgTag({cellSize: 3, margin: 2}); $("tel-ipad-adr").textContent = a;
    };
    for (const a of j.adresy) wyb.append(new Option(/^http:\/\/100\./.test(a) ? "W domu i poza domem (Tailscale na iPadzie)" : "Tylko w domowym Wi‑Fi", a));
    wyb.hidden = j.adresy.length < 2; wyb.onchange = rysujIpad; $("tel-ipad").hidden = !j.adresy.length; if (j.adresy.length) rysujIpad();
    $("tel-auto-w").hidden = !j.autostart_mozliwy;
    $("tel-auto").checked = !!j.autostart;
    $("tel-auto").onchange = async () => {
      const c = $("tel-auto");
      try {
        const r = await fetch(url("/api/autostart"), {method: "POST", headers: {"Content-Type": "application/json", "X-Token": TOKEN},
                                                       body: JSON.stringify({wlacz: c.checked})});
        const w = await r.json();
        if (!r.ok || w.blad) throw new Error(w.blad || r.statusText);
        c.checked = !!w.autostart;
      } catch (e) { c.checked = !c.checked; oknoInfo(e.message); }
    };
    $("tel-ster").checked = j.sterowanie !== false;
    $("tel-pin-info").textContent = j.wlasny_pin ? "Twój PIN — stały" : "losowy przy każdym włączeniu";
    $("tel-pin").onclick = async () => {
      const n = await oknoWpisz("Twój PIN na telefon (4–12 cyfr) — zostanie zapamiętany.\nZostaw puste, żeby wrócić do losowego PIN-u.",
                       j.wlasny_pin ? j.pin : "");
      if (n !== null) telefon(true, n.trim());
    };
    $("tel-ster").onchange = () => {
      try { localStorage.setItem("katalogator_tel_ster", $("tel-ster").checked ? "1" : "0"); } catch (e) { /* bez pamięci */ }
      telefon(true);
    };
    $("tel-tresc").querySelector(".pin").textContent = j.pin;
    $("tel-adr").textContent = adr;
    $("tel-inne").textContent = j.adresy.slice(1).join(", ") || "—";
  } catch (e) {
    if (pin !== undefined) { oknoInfo(e.message); return telefon(true); }  // zły PIN — wracamy do bieżącego
    $("tel-tresc").textContent = e.message;
  }
}

// ---------- pasek nad siatką: szukanie, obszar z mapy, kolekcja, tego dnia ----------
function liczbaZdjec(n) {
  const f = n === 1 ? "zdjęcie" : n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 10 || n % 100 >= 20) ? "zdjęcia" : "zdjęć";
  return `${n.toLocaleString("pl-PL")} ${f}`;
}
function przycisk(tekst, akcja, tytul = "", klasa = "") {
  const b = document.createElement("button"); b.textContent = tekst; b.onclick = akcja;
  if (tytul) b.title = tytul; if (klasa) b.className = klasa; return b;
}
function znacznik(tekst, zamknij, tytul) {
  const z = document.createElement("span"); z.className = "zn"; z.append(tekst);
  const x = przycisk("✕", zamknij, tytul); z.append(x); return z;
}
// 🕰 „Tego dnia”: ta sama data w różnych latach  |  to samo miejsce w różnym czasie
function trybDnia(akt) {
  const s = document.createElement("span"); s.className = "seg-dnia";
  s.append(przycisk("📅 Ta sama data", () => akt !== "dzien" && pokazWyniki({typ: "dzien", md: mdDzis(), dni: 0}),
                    "Zdjęcia z tego samego dnia w poprzednich latach", akt === "dzien" ? "akt" : ""),
           przycisk("📍 To samo miejsce", () => akt !== "miejsce" && pokazWyniki({typ: "miejsce", pr: 300}),
                    "Zdjęcia z tego samego miejsca w różnych latach", akt === "miejsce" ? "akt" : ""));
  const x = przycisk("✕", () => widok("os"), "Wróć do osi czasu"); x.className = "zamk"; s.append(x);
  return s;
}
async function znaneMiejsca() {
  if (!g.znane) try { g.znane = (await api("/api/g/znane-miejsca", {ile: 300})).miejsca || []; } catch (e) { g.znane = []; }
  return g.znane;
}
function rysujFiltr() {
  const f = $("filtr"); f.replaceChildren();
  const z = g.zrodlo, ile = liczbaZdjec;
  const inf = t => { const s = document.createElement("span"); s.className = "info"; s.textContent = t; return s; };
  const pokaz = () => g.pliki.length ? przycisk("▶ Pokaz slajdów", () => { pokazPelny(g.pliki, 0); startPokaz(); }, "Pokaz na cały ekran (P)") : null;
  if (g.widok === "kolekcje") {
    const t = document.createElement("span"); t.className = "tyt"; t.textContent = "⭐ Kolekcje"; f.append(t, inf("ulubione i albumy"));
    const k = g.kolekcje || {};
    if (W_PROGRAMIE && k.ukrytych) f.append(przycisk(k.ukrywanie ? `🙈 Ukrywanie włączone (${k.ukrytych})` : "👁 Ukrywanie wyłączone",
      () => ustawUkrywanie(!k.ukrywanie), k.ukrywanie ? "Zdjęcia z albumów 🙈 nie pokazują się w Przeglądarce — kliknij, żeby pokazać wszystko"
                                                   : "Teraz widać wszystko — kliknij, żeby znów ukryć albumy 🙈", k.ukrywanie ? "akt" : ""));
  } else if (g.widok === "osoby") {
    filtrOsob(f, inf);
  } else if (g.widok === "gps") {
    const t = document.createElement("span"); t.className = "tyt"; t.textContent = "📍 Bez GPS"; f.append(t);
    f.append(inf("propozycje miejsca dla zdjęć bez lokalizacji — sprawdź na mapie i zdecyduj"));
  } else if (g.widok === "serie") {
    const t = document.createElement("span"); t.className = "tyt"; t.textContent = "🔀 Serie"; f.append(t);
    if (g.serie) f.append(inf(`${g.serie.razem.toLocaleString("pl-PL")} ${g.serie.razem === 1 ? "seria" : [2, 3, 4].includes(g.serie.razem % 10) && ![12, 13, 14].includes(g.serie.razem % 100) ? "serie" : "serii"} · ${liczbaZdjec(g.serie.zdjec)} — kliknij serię, porównaj i zostaw najlepsze`));
  } else if (g.widok === "foldery") {
    if (z.typ === "folder") f.append(okruszki(z.f));
    else { const t = document.createElement("span"); t.className = "tyt"; t.textContent = "📁 Foldery"; f.append(t); }
    if (z.typ === "folder") {
      if (g.razem) f.append(inf(ile(g.razem)));
      const l = document.createElement("label"); l.className = "menu-cb"; l.title = "Pokaż też zdjęcia z folderów wewnątrz";
      const c = document.createElement("input"); c.type = "checkbox"; c.checked = !!z.pod;
      c.onchange = () => pokazFolder(z.f, c.checked); l.append(c, " z podfolderami"); f.append(l);
      const p = pokaz(); if (p) f.append(p);
    } else f.append(inf("wybierz folder z drzewa po lewej"));
  } else if (g.widok === "os" && z.typ === "osoba") {
    f.append(przycisk("← Osoby", () => widok("osoby")));
    const t = document.createElement("span"); t.className = "tyt"; t.textContent = "👤 " + (z.nazwa || "Bez imienia"); f.append(t, inf(ile(g.razem)));
    const p = pokaz(); if (p) f.append(p);
    if (zmieniaOsoby()) f.append(przycisk("✎ Imię", async () => {
      const n = await oknoWpisz("Imię (albo opis, np. „Babcia Zosia”):", z.nazwa === "Bez imienia" ? "" : z.nazwa || "", {pole: (p, ok) => podpowiadajImiona(p, z.osoba, ok)}); if (n === null) return;
      const w = await post("/api/g/osoba/nazwa", {id: z.osoba, nazwa: n});
      if (w.polaczono) { z.osoba = w.polaczono; toastG(`👤 Połączono z „${n.trim()}” — to ta sama osoba.`, cofnijOsoby); }
      osoby.dane = null; z.nazwa = n.trim(); pokazWyniki(z);
    }, "Nadaj imię — potem znajdziesz tę osobę także wpisując imię w wyszukiwarkę"),
    przycisk("Zmień miniaturę", () => wybierzMiniature({id: z.osoba, nazwa: z.nazwa === "Bez imienia" ? "" : z.nazwa}), "Wybierz, która twarz ma być na liście osób"),
    przycisk("🙈 Ukryj", async () => { await post("/api/g/osoba/ukryj", {id: z.osoba, tak: true}); widok("osoby"); toastG("Ukryto osobę. Zdjęcia zostają.", cofnijOsoby); },
             "Ukryj tę osobę na liście (np. obcy w tle) — zdjęcia zostają"));
    if (g.razem) f.append(przycisk("＋ Zapisz jako album", () => zapiszJakoAlbum(z.nazwa || "Osoba"), "Nowy album ze zdjęciami tej osoby"));
  } else if (g.widok === "os" && z.typ === "szukaj") {
    f.append(znacznik("🔍 " + (z.opis || z.q), () => { $("szukaj").value = ""; widok("os"); }, "Wyczyść szukanie"), inf(ile(g.razem)));
    const p = pokaz(); if (p) f.append(p);
    if (z.zapisane) f.append(przycisk("🗑 Usuń ten album", async () => { if (await oknoTak(`Usunąć album „${z.opis}”?\n\nZdjęcia zostają na dysku.`)) { await post("/api/g/szukanie/usun", {id: z.zapisane}); widok("kolekcje"); } }));
    else if (MOZE_USUWAC) f.append(przycisk("🔎 Zapisz, niech się uzupełnia", () => zapiszSzukanie(z), "Album, do którego nowe pasujące zdjęcia trafiają same"));
    if (W_PROGRAMIE && g.razem) f.append(przycisk("＋ Zapisz jako album", () => zapiszJakoAlbum(z.opis || z.q), "Nowy album z wynikami (do 5000), bez późniejszych zmian"));
  } else if (g.widok === "os" && z.typ === "po-skanie") {
    f.append(znacznik(z.nazwa || "Dograne", () => { $("szukaj").value = ""; widok("os"); }, "Wróć do osi czasu"), inf(ile(g.razem)));
    const p = pokaz(); if (p) f.append(p);
    if (W_PROGRAMIE && g.razem && z.kat !== "nieczytelne") f.append(przycisk("＋ Zapisz jako album", () => zapiszJakoAlbum(z.nazwa || "Dograne"), "Nowy album z tych zdjęć"));
  } else if (g.widok === "os" && z.typ === "raw") {
    const d = z.dane || {kosz: {}}, n = d.razem || 0, plikow = k => `${k.toLocaleString("pl-PL")} ${k === 1 ? "plik" : [2, 3, 4].includes(k % 10) && ![12, 13, 14].includes(k % 100) ? "pliki" : "plików"}`;
    f.append(przycisk("← Kolekcje", () => widok("kolekcje")));
    const t = document.createElement("span"); t.className = "tyt"; t.textContent = "📷 RAW z parą JPG"; f.append(t);
    f.append(inf(n ? `${plikow(n)} · ${rozmiarTxt(d.bajty)} — każdy ma obok gotowe zdjęcie JPG` : "Nie ma surowych plików z gotowym zdjęciem obok."));
    const zrob = async (sciezka, tekst) => {
      try { toastG("📷 Pracuję…"); const w = await post(sciezka, {}); toastG(tekst(w) + ((w.bledy || w.pominiete || []).length ? ` · pominięto ${(w.bledy || w.pominiete).length}: ${(w.bledy || w.pominiete)[0]}` : "")); }
      catch (e) { toastG(e.message); }
      wczytajLata(true).catch(() => {}); wczytajPliki().catch(() => {});
    };
    if (MOZE_USUWAC && n) f.append(przycisk(`🗑 Usuń wszystkie RAW (${rozmiarTxt(d.bajty)})`, async () => {
      if (await oknoTak(`Usunąć ${plikow(n)} RAW (${rozmiarTxt(d.bajty)})?\n\nZdjęcia JPG zostają. Każde sprawdzę przed usunięciem: gdy JPG-a nie da się otworzyć, RAW zostanie. Pliki trafią do kosza programu, a miejsce zwolni się po usunięciu ich na stałe.`))
        zrob("/api/g/raw/usun", w => `🗑 W koszu: ${plikow(w.usuniete)} RAW (${rozmiarTxt(w.bajty)})`);
    }, "Do kosza programu (można przywrócić)", "akt"));
    if (d.kosz.n) {
      f.append(inf(`🗑 W koszu: ${plikow(d.kosz.n)} · ${rozmiarTxt(d.kosz.bajty)}`));
      if (MOZE_USUWAC) f.append(przycisk("↩ Przywróć", () => zrob("/api/g/raw/przywroc", w => `↩ Przywrócono: ${plikow(w.n)}`)));
      if (W_PROGRAMIE) f.append(przycisk("Usuń na stałe i zwolnij miejsce", async () => {
        if (await oknoTak(`Usunąć NA STAŁE ${plikow(d.kosz.n)} RAW (${rozmiarTxt(d.kosz.bajty)})?\n\nTego nie da się cofnąć. Zdjęcia JPG zostają, reszta kosza też.`))
          zrob("/api/g/raw/na-stale", w => `Zwolniono ${rozmiarTxt(w.bajty)} (${plikow(w.n)} RAW).`);
      }));
    }
    if (d.bez_pary) f.append(inf(`Bez gotowego zdjęcia: ${plikow(d.bez_pary)} (${rozmiarTxt(d.bez_pary_bajty)}). Tych nie ruszam — to jedyne wersje.`));
  } else if (g.widok === "os" && z.typ === "kolekcja") {
    f.append(przycisk("← Kolekcje", () => widok("kolekcje")));
    const t = document.createElement("span"); t.className = "tyt"; t.textContent = z.nazwa || ""; f.append(t, inf(ile(g.razem) + (z.bajty ? ` · ${rozmiarTxt(z.bajty)}` : "")));
    if (z.kol === "papiery" || z.kol === "najwieksze") filtrDodatkow(f, z, inf);
    const p = pokaz(); if (p) f.append(p);
    if (g.razem && z.kol !== "najwieksze") f.append(przycisk("⬇ ZIP", () => z.kol === "album" ? pobierzZip({album: z.album}) : pobierzZip({ids: g.pliki.map(x => x.id)}),
                                   "Pobierz cały album jako ZIP (oryginały)"));
    if (MOZE_USUWAC && z.kol === "album") f.append(przycisk(z.udostepniony ? "🔗 Udostępniony" : "🔗 Udostępnij",
      () => udostepnij(z), "Link do tego albumu dla rodziny — bez PIN-u, tylko oglądanie i pobieranie", z.udostepniony ? "akt" : ""));
    if (W_PROGRAMIE && z.kol === "album") f.append(przycisk(z.ukryty ? "👁 Pokazuj w Przeglądarce" : "🙈 Ukryj w Przeglądarce", async () => {
      const w = await post("/api/g/album/ukryj", {album: z.album, tak: !z.ukryty}); z.ukryty = w.ukryty; rysujFiltr(); g.punkty = null; g.przeladuj = true;
      toastG(z.ukryty ? `🙈 „${z.nazwa}” ukryty — jego zdjęć nie widać na osi czasu, mapie, w szukaniu i na telefonie. Sam album zostaje w ⭐ Kolekcje.`
                      : `👁 „${z.nazwa}” znów widoczny wszędzie.`);
    }, z.ukryty ? "Zdjęcia z tego albumu znów będą widoczne na osi czasu, mapie i w szukaniu"
                : "Np. „Praca”: zdjęcia z tego albumu znikną z osi czasu, mapy, szukania i telefonu (pliki zostają na dysku)", z.ukryty ? "akt" : ""));
    if (W_PROGRAMIE && z.kol === "album") {
      f.append(przycisk("✎ Zmień nazwę", async () => {
        const n = await oknoWpisz("Nowa nazwa albumu:", z.nazwa || ""); if (!n) return;
        const w = await post("/api/g/album/nazwa", {album: z.album, nazwa: n}); z.nazwa = w.nazwa; rysujFiltr();
      }), przycisk("🗑 Usuń album", async () => {
        if (!await oknoTak(`Usunąć album „${z.nazwa}”?\n\nZdjęcia zostają na dysku — znika tylko album.`)) return;
        await post("/api/g/album/usun", {album: z.album}); widok("kolekcje");
      }));
    }
  } else if (g.widok === "os" && z.typ === "miejsce") {
    f.append(trybDnia("miejsce"));
    const sel = document.createElement("select"); sel.title = "Miejsce — z biblioteki (od miejsc z największej liczby lat)";
    const znane = [...(g.znane || [])].sort((a, b) => b.lat_n - a.lat_n || b.n - a.n);
    const tu = znane.find(m => Math.abs(m.lat - z.lat) < 1e-6 && Math.abs(m.lon - z.lon) < 1e-6);
    if (!tu && z.lat != null) {
      const o = document.createElement("option"); o.value = ""; o.textContent = "📍 " + (z.nazwa || "to miejsce"); sel.append(o);
    }
    znane.forEach((m, i) => {
      const o = document.createElement("option"); o.value = i;
      o.textContent = `📍 ${m.nazwa} · ${m.lat_n === 1 ? "1 rok" : m.lat_n + (m.lat_n < 5 ? " lata" : " lat")} · ${m.n}`;
      if (m === tu) o.selected = true; sel.append(o);
    });
    sel.onchange = () => { const m = znane[+sel.value]; if (m) pokazWyniki({...z, lat: m.lat, lon: m.lon, nazwa: m.nazwa}); };
    const pr = document.createElement("select"); pr.title = "Jak blisko tego miejsca";
    for (const [v, t] of [[100, "± 100 m"], [300, "± 300 m"], [1000, "± 1 km"], [5000, "± 5 km"]]) {
      const o = document.createElement("option"); o.value = v; o.textContent = t; pr.append(o);
    }
    pr.value = z.pr || 300; pr.onchange = () => pokazWyniki({...z, pr: +pr.value});
    f.append(sel, pr);
    if (g.razem) f.append(inf(ile(g.razem) + " · z " + (z.lata || []).length + ((z.lata || []).length === 1 ? " roku" : " lat")));
    const p = pokaz(); if (p) f.append(p);
  } else if (g.widok === "os" && z.typ === "dzien") {
    f.append(trybDnia("dzien"));
    const md = z.md || mdDzis();
    const nav = document.createElement("span"); nav.className = "dzien-nav";
    const b = document.createElement("b"); b.textContent = mdTxt(md) + (md === mdDzis() ? " (dziś)" : "");
    nav.append(przycisk("‹", () => pokazWyniki({...z, md: mdPrzesun(md, -1)}), "Dzień wcześniej"), b,
               przycisk("›", () => pokazWyniki({...z, md: mdPrzesun(md, 1)}), "Dzień później"));
    f.append(nav);
    if (md !== mdDzis()) f.append(przycisk("Dziś", () => pokazWyniki({...z, md: mdDzis()})));
    const sel = document.createElement("select"); sel.title = "Ile dni wokół tej daty";
    for (const [v, t] of [[0, "tylko ten dzień"], [3, "± 3 dni"], [7, "± tydzień"]]) {
      const o = document.createElement("option"); o.value = v; o.textContent = t; sel.append(o);
    }
    sel.value = z.dni || 0; sel.onchange = () => pokazWyniki({...z, dni: +sel.value}); f.append(sel);
    if (g.razem) f.append(inf(ile(g.razem) + " · z " + (z.lata || []).length + ((z.lata || []).length === 1 ? " roku" : " lat")));
    const p = pokaz(); if (p) f.append(p);
  } else if (g.widok === "os") {
    if (g.obszar) f.append(znacznik("📍 Obszar z mapy", () => { g.obszar = null; g.rok = null; wczytajLata(); rysujFiltr(); },
                                    "Pokaż wszystkie miejsca"));
    const p = pokaz(); if (p && f.childElementCount) f.append(p);
  }
  f.hidden = !f.childElementCount;
  const d = g.dzien && g.dzien.razem ? g.dzien : null;  // „tego dnia lata temu” — znaczek na 🕰 zamiast paska
  $("dzien-ile").hidden = !d; $("dzien-ile").textContent = d ? (d.razem > 99 ? "99+" : d.razem) : "";
  $("w-dzien").title = d ? `Tego dnia w poprzednich latach: ${d.lata.map(x => x.rok).slice(0, 6).join(", ")} (${d.razem})`
    : "Zdjęcia z tego samego dnia w poprzednich latach";
  $("menu-pokaz").disabled = !g.pliki.length;
}

// ---------- wyszukiwarka ----------
let szukajZegar = null;
$("szukaj").addEventListener("input", () => {
  clearTimeout(szukajZegar);
  szukajZegar = setTimeout(() => {
    const q = $("szukaj").value.trim();
    if (q.length >= 2) pokazWyniki({typ: "szukaj", q}); else if (!q && g.zrodlo.typ === "szukaj") widok("os");
  }, 450);
});
$("szukaj").addEventListener("keydown", e => {
  if (e.key === "Enter") { clearTimeout(szukajZegar); const q = $("szukaj").value.trim(); if (q) pokazWyniki({typ: "szukaj", q}); }
  if (e.key === "Escape") { $("szukaj").value = ""; if (g.zrodlo.typ === "szukaj") widok("os"); }
});
async function wszystkieId() {  // wszystkie wyniki (do 5000) — np. do zapisania jako album
  while (g.pliki.length < Math.min(g.razem, 5000)) { const n = g.pliki.length; await wczytajPliki(true); if (g.pliki.length === n) break; }
  return g.pliki.map(p => p.id);
}
async function zapiszJakoAlbum(nazwa) {
  const n = await oknoWpisz("Nazwa nowego albumu:", nazwa); if (!n) return;
  const ids = await wszystkieId();
  const w = await post("/api/g/album/nowy", {nazwa: n, ids});
  oknoInfo(`Utworzono album „${w.nazwa}” (${w.dodane} zdjęć). Znajdziesz go w ⭐ Kolekcje.`);
}

// ---------- kolekcje: ulubione i albumy ----------
async function rysujKolekcje() {
  const s = $("siatka"); s.innerHTML = '<div class="pusto">Wczytuję…</div>';
  let r; try { r = await api("/api/g/albumy"); } catch (e) { s.innerHTML = `<div class="pusto">${e.message}</div>`; return; }
  if (g.widok !== "kolekcje") return;
  g.kolekcje = r; rysujFiltr();
  s.replaceChildren();
  const kafel = (ikona, nazwa, n, okladka, klik, klasa = "") => {
    const k = document.createElement("div"); k.className = "k album " + klasa; k.style.cursor = "pointer";
    const ob = document.createElement("div"); ob.className = "ob"; ob.textContent = ikona;
    if (okladka) { const im = new Image(); im.src = miniatura(okladka, false); im.alt = ""; ob.append(im); }
    const op = document.createElement("div"); op.className = "op"; op.innerHTML = "<div></div><div class='m'></div>";
    op.children[0].textContent = nazwa; op.children[1].textContent = n === null ? "" : liczbaZdjec(n);
    k.append(ob, op); k.onclick = klik; s.append(k); return k;
  };
  kafel("⭐", "Ulubione", r.ulubione.n, r.ulubione.okladka, () => pokazWyniki({typ: "kolekcja", kol: "ulubione"}));
  api("/api/g/raw", {ile: 1}).then(w => {   // 📷 surowe pliki, które mają gotowe zdjęcie — ile zajmują miejsca
    if (g.widok !== "kolekcje" || !(w.razem || w.kosz.n)) return;
    kafel("📷", w.razem ? `RAW · ${rozmiarTxt(w.bajty)}` : `RAW w koszu · ${rozmiarTxt(w.kosz.bajty)}`, w.razem || w.kosz.n, w.pliki[0] && w.pliki[0].id, () => pokazWyniki({typ: "raw"}));
    const n = s.querySelector(".nowy"); if (n) s.append(n);
  }).catch(() => {});
  for (const a of r.albumy) kafel("🗂", a.nazwa, a.n, a.okladka, () => pokazWyniki({typ: "kolekcja", kol: "album", album: a.id, nazwa: a.nazwa, udostepniony: a.udostepniony, ukryty: a.ukryty}), a.ukryty ? "ukryty" : "");
  kafleDodatkow(r, kafel);
  if (W_PROGRAMIE) kafel("＋", "Nowy album", null, null, async () => {
    const n = await oknoWpisz("Nazwa nowego albumu:", "Wakacje " + new Date().getFullYear()); if (!n) return;
    await post("/api/g/album/nowy", {nazwa: n, ids: []}); rysujKolekcje();
  }, "nowy");
}

// ---------- 👤 osoby: twarze z dysków, grupowane w osoby (wykrywanie w tle, na tym komputerze) ----------
const osoby = {wyb: new Set(), dane: null, zegar: null, wszystkie: false, uzywane: false, tryb: false, obcy: null, ost: null, pytanie: null};
const zmieniaOsoby = () => typeof MOZE_USUWAC !== "undefined" && MOZE_USUWAC;   // w programie i na telefonie z włączonym sterowaniem
function zostaloTwarzy(st) {   // przegląd całej biblioteki trwa godzinami: mówimy, ile jeszcze, żeby nie wyglądał na zawieszony
  if (!st.liczy_od || st.zrobione < 30) return "";
  const min = (Date.now() / 1000 - st.liczy_od) / st.zrobione * (st.wszystkie - st.zrobione) / 60;
  return min < 1 ? "" : ` · jeszcze ok. ${min < 90 ? Math.ceil(min) + " min" : Math.round(min / 60) + " godz."}, możesz normalnie pracować`;
}
function filtrOsob(f, inf) {
  const t = document.createElement("span"); t.className = "tyt"; t.textContent = "👤 Osoby"; f.append(t);
  const d = osoby.dane;
  if (!d) return;
  const st = d.stan || {};
  if (st.trwa) {
    const pr = st.wszystkie ? st.zrobione / st.wszystkie : 0;
    const p = document.createElement("span"); p.className = "twarze-pasek"; p.innerHTML = "<i></i>"; p.firstChild.style.width = Math.round(pr * 100) + "%";
    f.append(inf(st.wszystkie && !/^Łączę/.test(st.komunikat || "") ? `Szukam twarzy: ${st.zrobione.toLocaleString("pl-PL")} z ${st.wszystkie.toLocaleString("pl-PL")} zdjęć${zostaloTwarzy(st)}` : st.komunikat || "…"), p);
    if (W_PROGRAMIE) f.append(przycisk("Przerwij", async () => { await post("/api/g/twarze/przerwij", {}); rysujOsoby(); }));
  } else {
    f.append(inf(st.blad ? "⚠ " + st.blad : `${liczbaOsob(d.osoby.length)} · przejrzane zdjęcia: ${d.przejrzane.toLocaleString("pl-PL")} z ${d.zdjec.toLocaleString("pl-PL")}`));
    if (W_PROGRAMIE && d.przejrzane < d.zdjec && !d.niedostepne && (d.przejrzane || d.osoby.length))
      f.append(przycisk(d.przejrzane ? "👤 Szukaj na nowych zdjęciach" : "👤 Znajdź twarze", startTwarzy, "Przegląda zdjęcia na tym komputerze — nic nie wysyła do internetu", "akt"));
  }
  if (d.pozostale || osoby.wszystkie) f.append(przycisk(osoby.wszystkie ? "Tylko ważne" : `Pokaż wszystkie (+${d.pozostale})`,
    () => { osoby.wszystkie = !osoby.wszystkie; rysujOsoby(); }, "Także osoby z jednego zdjęcia i ukryte"));
  if (!zmieniaOsoby()) return;
  const n = osoby.wyb.size, ids = [...osoby.wyb];
  if (osoby.obcy) {   // podpowiedziani obcy z tła: odznaczasz znajomych, resztę ukrywasz naraz
    f.append(przycisk(`Ukryj zaznaczone (${n})`, () => zmienOsoby("/api/g/osoba/ukryj", {ids, tak: true}, `Ukryto: ${liczbaOsob(n)}. Zdjęcia zostają.`), "Znikną z listy osób, zdjęcia zostają", "akt"),
             przycisk("Anuluj", koniecZaznaczaniaOsob));
    f.children[f.children.length - 2].disabled = !n; return;
  }
  if (n) {
    f.append(przycisk(n > 1 ? `Podpisz jako jedną (${n})` : "Podpisz", podpiszZaznaczone, "Jedno imię dla zaznaczonych twarzy; staną się jedną osobą", "akt"));
    if (n === 1) f.append(przycisk("Zmień miniaturę", () => { const o = osoby.dane.osoby.find(x => x.id === ids[0]); koniecZaznaczaniaOsob(); if (o) wybierzMiniature(o); }, "Wybierz, która twarz ma być na liście"));
    if (n > 1) f.append(przycisk("Połącz bez imienia", () => zmienOsoby("/api/g/osoba/polacz", {ids}, "Połączono w jedną osobę."), "Ta sama osoba rozpoznana jako kilka"));
    f.append(przycisk("Ukryj", () => zmienOsoby("/api/g/osoba/ukryj", {ids, tak: true}, `Ukryto: ${liczbaOsob(n)}. Zdjęcia zostają.`), "Zniknie z listy osób, zdjęcia zostają"));
  }
  if (n || osoby.tryb) f.append(przycisk(n ? "Odznacz" : "Gotowe", koniecZaznaczaniaOsob, "Esc"));
  else if (d.osoby.length) {
    f.append(przycisk("Zaznacz kilka", () => { osoby.tryb = true; $("siatka").classList.add("wybiera"); rysujFiltr(); }, "Potem jedno imię, połączenie albo ukrycie dla wszystkich naraz. Shift+klik zaznacza zakres."),
             przycisk("Obcy z tła", pokazObcych, "Wskaż przechodniów: małe albo nieostre twarze widziane jednego dnia"));
    if (d.cofnij) f.append(przycisk("↶ Cofnij", cofnijOsoby, `Cofnij: ${d.cofnij}`));
  }
}
function koniecZaznaczaniaOsob() {
  const obcy = osoby.obcy; osoby.wyb.clear(); osoby.tryb = false; osoby.obcy = osoby.ost = null; $("siatka").classList.remove("wybiera");
  if (obcy) rysujOsoby(); else { document.querySelectorAll("#siatka>.k.osoba.wyb").forEach(k => k.classList.remove("wyb")); rysujFiltr(); }
}
async function cofnijOsoby() {
  try { const w = await post("/api/g/osoba/cofnij", {}); toastG(`Cofnięto: ${w.opis}.`); } catch (e) { toastG(e.message); }
  osoby.dane = null; osoby.pytanie = null; if (g.widok === "osoby") rysujOsoby();
}
async function zmienOsoby(adres, dane, tekst) {
  try { await post(adres, dane); } catch (e) { toastG(e.message); return; }
  koniecZaznaczaniaOsob(); rysujOsoby(); toastG(tekst, cofnijOsoby);
}
async function podpiszZaznaczone() {
  const ids = [...osoby.wyb], maja = osoby.dane.osoby.filter(o => osoby.wyb.has(o.id) && o.nazwa);
  const n = await oknoWpisz(ids.length > 1 ? `Kto to? Jedno imię dla ${ids.length} zaznaczonych twarzy:` : "Kto to?", maja.length ? maja[0].nazwa : "", {ok: "Zapisz", pole: (p, ok) => podpowiadajImiona(p, null, ok)});
  if (n === null || !n.trim()) return;
  zmienOsoby("/api/g/osoba/nazwa", {ids, nazwa: n.trim()}, `Zapisano: ${n.trim()}`);
}
async function pokazObcych() {
  toastG("Szukam przechodniów…");
  let l; try { l = (await api("/api/g/osoby", {obcy: 1})).obcy; } catch (e) { toastG(e.message); return; }
  if (g.widok !== "osoby") return;
  if (!l.length) { toastG("Nie widzę tu nikogo, kto wygląda na przechodnia."); return; }
  osoby.obcy = new Set(l); osoby.wyb = new Set(l); osoby.tryb = true;
  await rysujOsoby(); $("siatka").scrollTop = 0; toastG(`Zaznaczyłem ${l.length}. Stuknij twarz, którą znasz, żeby ją zostawić.`);
}
// „Czy to ta sama osoba?” — podobne grupy, których program nie łączy bez pytania (inny wiek, okulary, broda)
const kluczPary = p => p.a + "-" + p.b;
function pytanieOPare(nowe) {
  const jest = osoby.pytanie;
  if (jest) {   // lista narysowana od nowa: to samo pytanie zostaje na ekranie, dochodzą tylko nowe
    const swieze = new Map(nowe.map(p => [kluczPary(p), p])), stare = jest.pary.filter(p => swieze.has(kluczPary(p))).map(p => swieze.get(kluczPary(p)));
    const byly = new Set(stare.map(kluczPary)), pierwsza = jest.pary[0] && kluczPary(jest.pary[0]);
    jest.pary.splice(0, Infinity, ...stare, ...nowe.filter(p => !byly.has(kluczPary(p)) && !jest.odp.has(kluczPary(p))));
    if ((jest.pary[0] && kluczPary(jest.pary[0])) !== pierwsza || !jest.box.firstChild) jest.pokaz();
    return jest.box;
  }
  const box = document.createElement("div"), pary = [...nowe], odpowiedziane = new Set(); box.className = "para-pyt";
  let zajete = false;
  const pokaz = () => {
    const p = pary[0];
    box.hidden = !p; if (!p) { box.replaceChildren(); return; }
    const twarz = (id, o) => {
      const f = document.createElement("figure"), im = new Image(), c = document.createElement("figcaption");
      im.src = url("/api/g/twarz", {id}); im.alt = o.nazwa || "Osoba bez imienia"; im.title = "Pokaż zdjęcia";
      im.onclick = () => pokazWyniki({typ: "osoba", osoba: o.id, nazwa: o.nazwa});
      c.textContent = (o.nazwa ? o.nazwa + ", " : "") + liczbaZdjec(o.n); f.append(im, c); return f;
    };
    const tekst = document.createElement("div"), h = document.createElement("b"), i = document.createElement("span"), a = document.createElement("div");
    h.textContent = "Czy to ta sama osoba?"; i.textContent = matchMedia("(hover:hover)").matches ? "Klawisze: T tak, N nie, spacja pomija, P pokazuje zdjęcia." : "Pomyłkę cofniesz przyciskiem „Cofnij”.";
    const [tak, nie, pomin, wiecej] = [() => odp(true), () => odp(false), jest_.pomin, () => porownajOsoby(p, () => odp(true), () => odp(false), jest_.pomin)];
    Object.assign(jest_, {tak, nie, wiecej});
    a.className = "para-odp"; a.append(przycisk("Tak, ta sama", tak, "Połącz w jedną osobę (T)", "akt"), przycisk("Nie, różne", nie, "Nie pytaj więcej o tę parę (N)"),
      przycisk("Nie wiem, pokaż zdjęcia", wiecej, "Oba zdjęcia obok siebie, duże, z zaznaczoną twarzą (P)"),
      przycisk("Pomiń", pomin, "Pokaż następną parę (spacja)"));
    tekst.className = "para-tekst"; tekst.append(h, i, a);
    box.replaceChildren(twarz(p.osoby[0].twarz || p.a, p.osoby[0]), twarz(p.osoby[1].twarz || p.b, p.osoby[1]), tekst);
  };
  async function odp(tak) {
    const p = pary[0]; if (!p || zajete) return;
    zajete = true;
    try {
      const w = await post("/api/g/osoba/para", {a: p.a, b: p.b, tak});
      odpowiedziane.add(kluczPary(p)); pary.shift();
      if (w.zniknela) {   // połączona osoba może być w następnych pytaniach
        const n = p.osoby[0].n + p.osoby[1].n, nazwa = p.osoby[0].nazwa || p.osoby[1].nazwa;
        for (const x of pary) for (const o of x.osoby) if (o.id === w.zniknela || o.id === w.osoba) Object.assign(o, {id: w.osoba, n, nazwa});
        for (let i = pary.length - 1; i >= 0; i--) if (pary[i].osoby[0].id === pary[i].osoby[1].id) pary.splice(i, 1);
      }
      toastG(tak ? "Połączono w jedną osobę." : "Zapamiętano: to różne osoby.", cofnijOsoby);
    } catch (e) { toastG(e.message); return; } finally { zajete = false; }
    pokaz();
    clearTimeout(osoby.poPytaniach); osoby.poPytaniach = setTimeout(() => { if (g.widok === "osoby" && !osoby.wyb.size && !document.querySelector(".imie-pole,.dlg-pyt")) rysujOsoby(); }, pary.length ? 2500 : 0);
  }
  const jest_ = osoby.pytanie = {box, pary, pokaz, odp: odpowiedziane, pomin: () => { pary.push(pary.shift()); pokaz(); }};
  pokaz(); return box;
}
document.addEventListener("keydown", e => {   // osoby: T / N / spacja / P przy pytaniu, Esc kończy zaznaczanie
  if (g.widok !== "osoby" || e.ctrlKey || e.metaKey || e.altKey || /^(INPUT|TEXTAREA|SELECT|BUTTON)$/.test(e.target.tagName) && !(e.target.closest(".para-pyt") && e.key !== " ") || !$("pelny").hidden || document.querySelector(".dlg-pyt")) return;
  if (e.key === "Escape" && (osoby.wyb.size || osoby.tryb)) { koniecZaznaczaniaOsob(); return; }
  const p = osoby.pytanie; if (!p || !p.pary.length || !p.box.isConnected || osoby.wyb.size) return;
  const a = {t: p.tak, n: p.nie, " ": p.pomin, p: p.wiecej}[e.key.toLowerCase()];
  if (a) { e.preventDefault(); a(); }
});
// miniatura osoby: program proponuje twarze z otwartymi oczami, a Ty możesz wskazać dowolną
function wybierzMiniature(o) {
  const el = (t, k, x) => { const e = document.createElement(t); if (k) e.className = k; if (x) e.textContent = x; return e; };
  const guzik = (t, k, akcja) => { const b = el("button", k, t); b.type = "button"; b.onclick = akcja; return b; };
  const tlo = el("div", "dlg-pyt"), okno = el("div", "okno min-wybor"), siatka = el("div", "min-siatka"), dol = el("div", "pyt-dol"), przed = document.activeElement;
  tlo.setAttribute("role", "dialog"); tlo.setAttribute("aria-modal", "true"); tlo.setAttribute("aria-label", "Miniatura osoby");
  const zamknij = () => { document.removeEventListener("keydown", klaw, true); tlo.remove(); if (przed && przed.isConnected) przed.focus({preventScroll: true}); };
  const klaw = e => { if (e.key === "Escape") { e.preventDefault(); zamknij(); } e.stopPropagation(); };
  const zapisz = async twarz => {
    try { await post("/api/g/osoba/miniatura", {id: o.id, twarz}); } catch (e) { toastG(e.message); return; }
    zamknij(); toastG(twarz ? "Zmieniono miniaturę." : "Miniaturę znowu wybiera program.", cofnijOsoby); osoby.dane = g.widok === "osoby" ? osoby.dane : null; if (g.widok === "osoby") rysujOsoby();
  };
  const sam = guzik("Niech wybiera program", "pyt-nie", () => zapisz(0)), wiecej = guzik("Pokaż więcej", "pyt-nie", () => doczytaj()); sam.hidden = wiecej.hidden = true;
  let ile = 0;
  const doczytaj = async () => {
    wiecej.disabled = true;
    let d; try { d = await api("/api/g/osoba-twarze", {id: o.id, wybor: 1, od: ile}); } catch (e) { siatka.textContent = e.message; return; }
    if (!ile) siatka.replaceChildren(...(d.twarze.length ? [] : [el("p", "", "Nie ma już zdjęć tej osoby.")]));
    for (const t of d.twarze) {
      const b = guzik("", t.id === d.wybrana ? "wybrana" : "", () => zapisz(t.id)), im = new Image(), kiedy = t.data ? new Date(t.data.slice(0, 10) + "T12:00").toLocaleDateString("pl-PL", {month: "long", year: "numeric"}) : "";
      im.src = url("/api/g/twarz", {id: t.id}); im.alt = ""; im.loading = "lazy"; b.ariaLabel = `Twarz${kiedy ? ", " + kiedy : ""}${t.id === d.wybrana ? ", wybrana" : ""}`; b.append(im, el("span", "", kiedy)); siatka.append(b);
    }
    if (!ile && siatka.querySelector("button")) siatka.querySelector("button").focus({preventScroll: true});
    ile += d.twarze.length; sam.hidden = !d.wybrana; wiecej.hidden = ile >= d.razem; wiecej.disabled = false;
  };
  const gl = el("div", "por-gl"); gl.append(el("div", "pyt-tekst", o.nazwa ? `Miniatura: ${o.nazwa}` : "Miniatura osoby"), guzik("✕", "por-x", zamknij)); gl.lastChild.ariaLabel = gl.lastChild.title = "Zamknij";
  siatka.append(el("p", "", "Wczytuję…")); dol.append(sam, wiecej);
  okno.append(gl, el("p", "min-opis", "Kliknij twarz, która ma być na liście. Najpierw te na wprost i z otwartymi oczami."), siatka, dol); tlo.append(okno); tlo.onmousedown = e => { if (e.target === tlo) zamknij(); };
  document.addEventListener("keydown", klaw, true); document.body.append(tlo); gl.lastChild.focus({preventScroll: true}); doczytaj();
}
// dwa duże zdjęcia obok siebie, twarz w ramce; ‹ › to inne zdjęcia tej osoby, klik w zdjęcie = twarz z bliska
function porownajOsoby(p, tak, nie, pomin) {
  const el = (t, k, x) => { const e = document.createElement(t); if (k) e.className = k; if (x) e.textContent = x; return e; };
  const tlo = el("div", "dlg-pyt"), okno = el("div", "okno porownaj"), obok = el("div", "por-obok"), dol = el("div", "pyt-dol");
  tlo.setAttribute("role", "dialog"); tlo.setAttribute("aria-modal", "true"); tlo.setAttribute("aria-label", "Czy to ta sama osoba?");
  let blisko = false; const strony = [];
  const zamknij = () => { document.removeEventListener("keydown", klaw, true); removeEventListener("resize", uloz); tlo.remove(); };
  const klaw = e => { if (e.key === "Escape") { e.preventDefault(); zamknij(); } e.stopPropagation(); };
  const uloz = () => strony.forEach(s => s());
  const strona = (o, id) => {
    const f = el("figure"), kadr = el("div", "por-kadr"), im = new Image(), ramka = el("i"), stan = el("span", "por-stan", "Wczytuję…"), pod = el("figcaption"), kto = el("b", "", o.nazwa || "Bez imienia"), opis = el("span");
    const wstecz = el("button", "por-str", "‹"), dalej = el("button", "por-str dalej", "›");
    wstecz.title = wstecz.ariaLabel = "Poprzednie zdjęcie tej osoby"; dalej.title = dalej.ariaLabel = "Następne zdjęcie tej osoby";
    let l = [], nr = 0; im.alt = "";
    strony.push(() => {
      const z = l[nr]; if (!z || !im.naturalWidth) return;
      const W = kadr.clientWidth, H = kadr.clientHeight, mala = Math.min(W / im.naturalWidth, H / im.naturalHeight), iw = im.naturalWidth, ih = im.naturalHeight;
      // z bliska: twarz na ponad pół kadru, ale bez pokazywania pustego tła dookoła zdjęcia
      const s = blisko ? Math.max(mala, Math.min(W / (z.w * iw), H / (z.h * ih)) * .55) : mala, na = (r, sr, k) => k * s <= r ? (r - k * s) / 2 : Math.min(0, Math.max(r - k * s, r / 2 - sr * k * s));
      const x = na(W, z.x + z.w / 2, iw), y = na(H, z.y + z.h / 2, ih);
      im.style.cssText = `width:${iw * s}px;height:${ih * s}px;left:${x}px;top:${y}px`; im.hidden = false;
      ramka.style.cssText = `left:${x + z.x * iw * s - 4}px;top:${y + z.y * ih * s - 4}px;width:${z.w * iw * s + 8}px;height:${z.h * ih * s + 8}px`; ramka.hidden = blisko;
    });
    const uloz1 = strony[strony.length - 1];
    const wczytaj = () => {
      const z = l[nr]; im.hidden = ramka.hidden = true; stan.hidden = false; stan.textContent = "Wczytuję…"; im.src = url("/api/g/podglad", {id: z.id});
      wstecz.disabled = !nr; dalej.disabled = nr >= l.length - 1;
      opis.textContent = [z.data && new Date(z.data.slice(0, 10) + "T12:00").toLocaleDateString("pl-PL", {day: "numeric", month: "long", year: "numeric"}), `${nr + 1} z ${l.length}`].filter(Boolean).join(", ");
    };
    im.onload = () => { stan.hidden = true; uloz1(); };
    im.onerror = () => { im.hidden = true; stan.textContent = "Nie mogę wczytać tego zdjęcia. Zobacz następne."; };
    wstecz.onclick = () => { nr--; wczytaj(); }; dalej.onclick = () => { nr++; wczytaj(); };
    kadr.onclick = e => { if (!e.target.closest("button")) lupa.click(); };
    im.hidden = ramka.hidden = true; wstecz.disabled = dalej.disabled = true;
    kadr.append(stan, im, ramka, wstecz, dalej); pod.append(kto, opis); f.append(kadr, pod);
    api("/api/g/osoba-twarze", {id: o.id, twarz: id}).then(d => { l = d.zdjecia; if (l.length) wczytaj(); else stan.textContent = "Nie ma już zdjęć tej osoby."; }).catch(e => { stan.textContent = e.message; });
    return f;
  };
  const guzik = (t, k, akcja) => { const b = el("button", k, t); b.onclick = akcja; return b; }, i = fn => () => { zamknij(); fn(); };
  const lupa = guzik("Twarze z bliska", "pyt-nie por-lupa", () => { blisko = !blisko; lupa.textContent = blisko ? "Całe zdjęcia" : "Twarze z bliska"; uloz(); });
  const gl = el("div", "por-gl"); gl.append(el("div", "pyt-tekst", "Czy to ta sama osoba?"), guzik("✕", "por-x", zamknij)); gl.lastChild.ariaLabel = gl.lastChild.title = "Zamknij";
  dol.append(lupa, guzik("Nadal nie wiem", "pyt-nie", i(pomin)), guzik("Nie, różne", "pyt-nie", i(nie)), guzik("Tak, ta sama", "pyt-ok", i(tak)));
  obok.append(strona(p.osoby[0], p.osoby[0].twarz || p.a), strona(p.osoby[1], p.osoby[1].twarz || p.b));
  okno.append(gl, obok, dol); tlo.append(okno); tlo.onmousedown = e => { if (e.target === tlo) zamknij(); };
  document.addEventListener("keydown", klaw, true); addEventListener("resize", uloz); document.body.append(tlo); lupa.focus({preventScroll: true});
}
function liczbaOsob(n) {
  const k = n % 10, d = n % 100;
  return `${n} ${n === 1 ? "osoba" : k >= 2 && k <= 4 && !(d >= 12 && d <= 14) ? "osoby" : "osób"}`;
}
// lista imion już użytych, pod polem do wpisywania: klik albo ↑ ↓ Enter; wybranie istniejącego imienia łączy obie grupy zdjęć
const bezOgonkow = s => s.toLocaleLowerCase("pl").replace(/ł/g, "l").normalize("NFD").replace(/[\u0300-\u036f]/g, "");
function podpowiadajImiona(pole, bezOsoby, wybrano) {
  const lista = document.createElement("div"); lista.className = "imiona-lista"; lista.setAttribute("role", "listbox"); lista.id = "imiona-lista";
  const wOknie = !!pole.closest(".okno"); if (wOknie) lista.classList.add("w-oknie");   // w oknie pytania lista rozsuwa je, zamiast zasłaniać OK
  let wsz = [], widoczne = [], nr = -1, pisane = false;
  const schowaj = () => { lista.remove(); removeEventListener("scroll", ustaw, true); removeEventListener("resize", ustaw); };
  function ustaw() {
    if (!pole.isConnected) { schowaj(); return; }
    if (wOknie) return;
    const p = pole.getBoundingClientRect(), szer = Math.min(Math.max(p.width, 230), innerWidth - 16), dol = innerHeight - p.bottom - 12, gora = p.top - 12, wgore = dol < 180 && gora > dol;
    lista.style.width = szer + "px"; lista.style.left = Math.max(8, Math.min(p.left + p.width / 2 - szer / 2, innerWidth - szer - 8)) + "px";
    lista.style.maxHeight = Math.min(300, wgore ? gora : dol) + "px";
    lista.style.top = wgore ? "" : p.bottom + 4 + "px"; lista.style.bottom = wgore ? innerHeight - p.top + 4 + "px" : "";
  }
  const zaznacz = n => { nr = n; [...lista.children].forEach((e, i) => { e.setAttribute("aria-selected", i === nr); if (i === nr) e.scrollIntoView({block: "nearest"}); }); };
  const pokaz = () => {
    const q = pisane ? bezOgonkow(pole.value.trim()) : "", b = o => bezOgonkow(o.nazwa);
    widoczne = wsz.filter(o => b(o).includes(q)).sort((x, y) => b(y).startsWith(q) - b(x).startsWith(q) || y.n - x.n);
    nr = -1;
    lista.replaceChildren(...widoczne.map(o => {
      const w = document.createElement("div"), n = document.createElement("b"), m = document.createElement("span"); w.setAttribute("role", "option");
      if (o.twarz) { const im = new Image(); im.src = url("/api/g/twarz", {id: o.twarz}); im.alt = ""; w.append(im); }
      n.textContent = o.nazwa; m.textContent = liczbaZdjec(o.n); w.append(n, m); w.title = `To ${o.nazwa} — połącz z tą osobą`;
      w.onmousedown = e => { e.preventDefault(); e.stopPropagation(); }; w.onclick = e => { e.stopPropagation(); wybierz(o); };
      return w;
    }));
    if (widoczne.length) { if (!lista.isConnected) { if (wOknie) pole.after(lista); else document.body.append(lista); addEventListener("scroll", ustaw, true); addEventListener("resize", ustaw); } ustaw(); } else schowaj();
  };
  const wybierz = o => { pole.value = o.nazwa; schowaj(); wybrano(); };
  pole.setAttribute("autocomplete", "off"); pole.setAttribute("aria-controls", "imiona-lista");
  pole.addEventListener("input", () => { pisane = true; pokaz(); });
  pole.addEventListener("blur", schowaj);
  pole.addEventListener("focus", () => { if (wsz.length) pokaz(); });
  const zrodlo = osoby.dane ? Promise.resolve(osoby.dane) : api("/api/g/osoby");
  zrodlo.then(d => { wsz = d.osoby.filter(o => o.nazwa && o.id !== bezOsoby); if (document.activeElement === pole) pokaz(); }).catch(() => {});
  return e => {   // klawisze listy: true = obsłużone
    if (!lista.isConnected) return false;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") { const n = widoczne.length; zaznacz(e.key === "ArrowDown" ? (nr + 1) % n : (nr <= 0 ? n : nr) - 1); }
    else if (e.key === "Enter" && nr >= 0) wybierz(widoczne[nr]);
    else return false;
    e.preventDefault(); return true;
  };
}
function edytujImie(o, el) {
  const pole = document.createElement("input"); pole.className = "imie-pole"; pole.value = o.nazwa || "";
  pole.placeholder = "Imię…"; pole.maxLength = 60;
  el.replaceWith(pole); pole.focus(); pole.select();
  let koniec = false;
  const zapisz = async ok => {
    if (koniec) return; koniec = true;
    const n = pole.value.trim();
    if (!ok || n === (o.nazwa || "")) { pole.replaceWith(el); return; }
    try {
      const w = await post("/api/g/osoba/nazwa", {id: o.id, nazwa: n});
      toastG(w.polaczono ? `„${n}” to ta sama osoba, połączyłem obie grupy zdjęć.` : n ? `Zapisano: ${n}` : "Usunięto imię", cofnijOsoby);
    } catch (e) { toastG(e.message); }
    rysujOsoby();
  };
  const klawisz = podpowiadajImiona(pole, o.id, () => zapisz(true));
  pole.onclick = e => e.stopPropagation();
  pole.onkeydown = e => { e.stopPropagation(); if (klawisz(e)) return; if (e.key === "Enter") zapisz(true); if (e.key === "Escape") zapisz(false); };
  pole.onblur = () => zapisz(true);
}
async function startTwarzy() {
  try { await post("/api/g/twarze/start", {}); } catch (e) { toastG(e.message); return; }
  toastG("👤 Szukam twarzy w tle — możesz dalej oglądać zdjęcia.");
  rysujOsoby();
}
async function rysujOsoby() {
  const s = $("siatka");
  if (!osoby.dane) s.innerHTML = '<div class="pusto">Wczytuję…</div>';
  let d; try { d = await api("/api/g/osoby", osoby.wszystkie ? {wszystkie: 1} : {}); } catch (e) { s.innerHTML = `<div class="pusto">${e.message}</div>`; return; }
  if (g.widok !== "osoby") return;
  osoby.dane = d; osoby.uzywane = d.przejrzane > 0;
  clearTimeout(osoby.zegar);
  const narysowane = Date.now();
  const odswiez = async () => {  // w trakcie szukania sam postęp; tysiące kafelków od nowa dopiero na końcu (albo dopóki nikogo nie ma)
    if (g.widok !== "osoby" || osoby.dane !== d) return;
    let n; try { n = await api("/api/g/osoby", {stan: 1}); } catch (e) { osoby.zegar = setTimeout(odswiez, 5000); return; }
    if (g.widok !== "osoby" || osoby.dane !== d) return;
    const pisze = document.querySelector(".imie-pole"), skonczone = !(n.stan && n.stan.trwa);
    if (!pisze && !osoby.wyb.size && (skonczone || !d.osoby.length && Date.now() - narysowane > 8000)) { rysujOsoby(); return; }
    Object.assign(d, n); if (!pisze) rysujFiltr();
    osoby.zegar = setTimeout(odswiez, 2500);
  };
  if (d.stan && d.stan.trwa) osoby.zegar = setTimeout(odswiez, 2500);
  else if (d.ocenia) {   // program ocenia właśnie, na których zdjęciach oczy są otwarte: miniatury poprawiają się same
    const jeszcze = () => { if (g.widok !== "osoby" || osoby.dane !== d) return; if (osoby.wyb.size || osoby.tryb || document.querySelector(".imie-pole,.dlg-pyt")) osoby.zegar = setTimeout(jeszcze, 5000); else rysujOsoby(); };
    osoby.zegar = setTimeout(jeszcze, osoby.ocenia = Math.min(30000, (osoby.ocenia || 2500) * 2));
  } else osoby.ocenia = 0;
  rysujFiltr();
  // kafelki, w których nic się nie zmieniło, zostają: po wpisaniu imienia nie wczytujemy od nowa tysięcy twarzy
  const stare = new Map([...s.querySelectorAll(":scope>.k.osoba")].map(k => [k.dataset.osoba, k])), nowe = [];
  if (!d.osoby.length) {
    s.innerHTML = `<div class="pusto"><img class="ik3d-pusto" alt="" src="/ui/ikony3d/przegladarka.webp"><br>${
      d.niedostepne ? d.niedostepne
      : d.stan && d.stan.trwa ? "Szukam twarzy… pierwsze osoby pojawią się tu za chwilę."
      : d.przejrzane ? "Nie znalazłem jeszcze osób, które są na co najmniej dwóch zdjęciach."
      : W_PROGRAMIE ? "Katalogator znajdzie twarze na Twoich zdjęciach i zgrupuje je w osoby — wszystko na tym komputerze, bez wysyłania do internetu.<br>Potem nadaj imiona i szukaj zdjęć po imieniu."
      : "Twarze wyszukuje program na komputerze (👤 Osoby)."}</div>`;
    if (W_PROGRAMIE && !d.niedostepne && !(d.stan && d.stan.trwa) && d.przejrzane < d.zdjec)
      s.firstChild.append(document.createElement("br"), document.createElement("br"), przycisk("👤 Znajdź twarze na zdjęciach", startTwarzy, "", "akt"));
    return;
  }
  if (zmieniaOsoby() && (d.pary || []).length && !osoby.obcy) nowe.push(pytanieOPare(d.pary));
  const widac = osoby.obcy ? d.osoby.filter(o => osoby.obcy.has(o.id)) : d.osoby;
  for (const o of widac) {
    const znak = JSON.stringify([o.id, o.nazwa, o.n, o.twarz, o.ukryta]), byl = stare.get(znak);
    if (byl && !byl.querySelector(".imie-pole")) { byl.classList.toggle("wyb", osoby.wyb.has(o.id)); nowe.push(byl); continue; }
    const k = document.createElement("div"); k.className = "k osoba" + (osoby.wyb.has(o.id) ? " wyb" : ""); k.dataset.osoba = znak;
    const ob = document.createElement("div"); ob.className = "ob";
    if (o.twarz) { const im = new Image(); im.src = url("/api/g/twarz", {id: o.twarz}); im.alt = ""; im.loading = "lazy"; ob.append(im); } else ob.textContent = "👤";
    const zn = document.createElement("span"); zn.className = "zn-wyb"; zn.textContent = "✓";
    const op = document.createElement("div"); op.className = "op"; op.innerHTML = "<div></div><div class='m'></div>";
    op.children[0].textContent = o.nazwa || "Bez imienia"; op.children[0].className = "imie" + (o.nazwa ? "" : " bez");
    if (zmieniaOsoby()) {  // ✎ imię wpisujesz od razu pod twarzą; to samo imię co inna osoba = łączymy w jedną
      op.children[0].title = "Kliknij, żeby wpisać imię. Takie samo imię przy dwóch twarzach = połączę je w jedną osobę.";
      op.children[0].onclick = e => { if (osoby.tryb || osoby.wyb.size) return; e.stopPropagation(); edytujImie(o, op.children[0]); };
    }
    op.children[1].textContent = liczbaZdjec(o.n) + (o.ukryta ? " · ukryta" : "");
    k.title = (o.nazwa || "Bez imienia") + " — kliknij: zdjęcia" + (zmieniaOsoby() ? " · Ctrl+klik albo kółko w rogu: zaznacz" : "");
    k.append(zn, ob, op);
    if (zmieniaOsoby()) {
      const m = document.createElement("button"); m.type = "button"; m.className = "zn-min"; m.title = m.ariaLabel = `Zmień miniaturę: ${o.nazwa || "bez imienia"}`; m.innerHTML = '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 20h9M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/></svg>';
      m.onclick = e => { e.stopPropagation(); wybierzMiniature(o); }; k.append(m);
    }
    const zaznacz = e => {
      const kaf = [...s.querySelectorAll(":scope>.k.osoba")], i = kaf.indexOf(k), od = osoby.ost === null ? -1 : kaf.findIndex(x => +JSON.parse(x.dataset.osoba)[0] === osoby.ost);
      const wlacz = !osoby.wyb.has(o.id), zakres = e.shiftKey && od >= 0 ? kaf.slice(Math.min(i, od), Math.max(i, od) + 1) : [k];
      for (const x of zakres) { const id = JSON.parse(x.dataset.osoba)[0]; osoby.wyb[wlacz ? "add" : "delete"](id); x.classList.toggle("wyb", wlacz); }
      osoby.ost = o.id; s.classList.toggle("wybiera", osoby.tryb || osoby.wyb.size > 0); rysujFiltr();
    };
    if (zmieniaOsoby()) zn.onclick = e => { e.stopPropagation(); zaznacz(e); };
    k.onclick = e => {
      if (zmieniaOsoby() && (e.ctrlKey || e.metaKey || e.shiftKey || osoby.wyb.size || osoby.tryb)) { zaznacz(e); return; }
      if (o.ukryta && zmieniaOsoby()) post("/api/g/osoba/ukryj", {id: o.id, tak: false}).catch(() => {});
      pokazWyniki({typ: "osoba", osoba: o.id, nazwa: o.nazwa});
    };
    nowe.push(k);
  }
  const wys = s.scrollTop; s.replaceChildren(...nowe); s.scrollTop = wys; s.classList.toggle("osoby-zm", zmieniaOsoby()); s.classList.toggle("wybiera", osoby.tryb || osoby.wyb.size > 0);
}

// ---------- 🌳 foldery (jak w Synology Photos): drzewo po lewej, okruszki ścieżki, kafelki podfolderów nad zdjęciami ----------
const PUSTY_FOLDER = '<svg class="pusto-ilu" viewBox="0 0 160 110" aria-hidden="true"><ellipse cx="80" cy="98" rx="62" ry="7" class="pi-cien"/><path d="M28 30a6 6 0 0 1 6-6h28l8 8h56a6 6 0 0 1 6 6v50a6 6 0 0 1-6 6H34a6 6 0 0 1-6-6z" class="fz-tyl"/><path d="M24 44a6 6 0 0 1 6-6h100a6 6 0 0 1 6 6v44a6 6 0 0 1-6 6H30a6 6 0 0 1-6-6z" class="fz-przod"/><circle cx="118" cy="22" r="9" class="pi-slonce"/></svg><b>Brak zdjęć</b><br>W tym folderze nie ma zdjęć ani filmów.';
const drzewo = {start: null, wezly: new Map(), otwarte: new Set(), wybrany: null};
const STRZALKA = '<svg viewBox="0 0 16 16" width="12" height="12" aria-hidden="true"><path d="M6 3.5 10.5 8 6 12.5" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>';
const IKONA_FOLDERU = '<svg viewBox="0 0 48 40" aria-hidden="true"><path d="M3 7a4 4 0 0 1 4-4h11l5 5h18a4 4 0 0 1 4 4v21a4 4 0 0 1-4 4H7a4 4 0 0 1-4-4z" class="fz-tyl"/><path d="M3 14a4 4 0 0 1 4-4h34a4 4 0 0 1 4 4v19a4 4 0 0 1-4 4H7a4 4 0 0 1-4-4z" class="fz-przod"/></svg>';
async function rysujDrzewo() {
  const d = $("drzewo");
  if (g.zrodlo.typ !== "folder") { $("siatka").innerHTML = '<div class="pusto">📁 Wybierz folder z drzewa po lewej.</div>'; rysujFiltr(); }
  if (!drzewo.start) d.textContent = "Wczytuję…";
  let r; try { r = await api("/api/g/foldery"); } catch (e) { d.textContent = e.message; return; }
  if (g.widok !== "foldery") return;
  // drzewo: każdy folder rozbity na części ścieżki; liczby z podfolderami
  const korzen = {dz: new Map(), n: 0, razem: 0, sc: "", rodzic: null};
  for (const [sc, n] of r.foldery) {
    const sep = sc.includes("\\") ? "\\" : "/", czesci = sc.split(/[\\/]/).filter(Boolean);
    let w = korzen, droga = sc.startsWith("/") ? "" : null;
    for (const c of czesci) {
      droga = droga === null ? c : droga + sep + c;
      if (!w.dz.has(c)) w.dz.set(c, {dz: new Map(), n: 0, razem: 0, sc: sc.startsWith("/") && !droga.startsWith("/") ? "/" + droga : droga, nazwa: c, rodzic: w});
      w = w.dz.get(c); w.razem += n;
    }
    w.n += n; korzen.razem += n;
  }
  // wspólny początek (np. Z:\Uporządkowane) — zwijamy w jeden węzeł
  let start = korzen, prefiks = [];
  while (start.dz.size === 1 && !start.n) { const [c, w] = [...start.dz][0]; prefiks.push(c); start = w; }
  if (prefiks.length) start.nazwa = prefiks[prefiks.length - 1];
  start.rodzic = null;
  drzewo.start = start; drzewo.wezly = new Map();
  (function zbierz(w) { drzewo.wezly.set(w.sc, w); for (const x of w.dz.values()) zbierz(x); })(start);
  if (!r.foldery.length) { d.textContent = "Brak folderów ze zdjęciami."; return; }
  rysujGalezie();
}
const dzieci = w => [...w.dz.values()].sort((a, b) => a.nazwa.localeCompare(b.nazwa, "pl", {numeric: true}));
function rysujGalezie() {
  const d = $("drzewo"), przewin = d.scrollTop;
  d.replaceChildren();
  const naglowek = document.createElement("div"); naglowek.className = "drz-nagl"; naglowek.textContent = "Foldery";
  const wezel = (w, poziom) => {
    const box = document.createElement("div");
    const wiersz = document.createElement("div"); wiersz.className = "w" + (drzewo.wybrany === w.sc ? " akt" : "");
    wiersz.style.paddingLeft = (6 + poziom * 16) + "px"; wiersz.tabIndex = 0;
    const ma = w.dz.size > 0, otw = ma && (drzewo.otwarte.has(w.sc) || poziom < 1);
    const str = document.createElement("span"); str.className = "str" + (otw ? " otw" : ""); if (ma) str.innerHTML = STRZALKA;
    const nz = document.createElement("span"); nz.className = "nz"; nz.textContent = w.nazwa || w.sc;
    const n = document.createElement("span"); n.className = "n"; n.textContent = w.razem.toLocaleString("pl-PL");
    wiersz.append(str, nz, n); box.append(wiersz);
    if (otw) for (const x of dzieci(w)) box.append(wezel(x, poziom + 1));
    str.onclick = e => {
      e.stopPropagation(); if (!ma) return;
      if (otw) { drzewo.otwarte.delete(w.sc); if (poziom < 1) drzewo.otwarte.add("!" + w.sc); } else { drzewo.otwarte.add(w.sc); drzewo.otwarte.delete("!" + w.sc); }
      rysujGalezie();
    };
    wiersz.onclick = () => pokazFolder(w.sc);
    wiersz.onkeydown = e => {
      if (e.key === "Enter") pokazFolder(w.sc);
      else if (e.key === "ArrowRight" && ma && !otw) str.onclick(e);
      else if (e.key === "ArrowLeft" && ma && otw) str.onclick(e);
    };
    return box;
  };
  // korzeń zwinięty ręcznie zostaje zwinięty
  const s = drzewo.start;
  if (drzewo.otwarte.has("!" + s.sc)) drzewo.otwarte.delete(s.sc);
  d.append(naglowek, wezel(s, 0));
  d.scrollTop = przewin;
  const akt = d.querySelector(".w.akt"); if (akt) akt.scrollIntoView({block: "nearest"});
}
function sciezkaWezlow(sc) {  // od korzenia drzewa do folderu
  const out = []; let w = drzewo.wezly.get(sc);
  while (w) { out.unshift(w); w = w.rodzic; }
  return out;
}
function pokazFolder(sc, pod = false) {
  drzewo.wybrany = sc;
  for (const w of sciezkaWezlow(sc).slice(0, -1)) { drzewo.otwarte.add(w.sc); drzewo.otwarte.delete("!" + w.sc); }
  if (drzewo.start) rysujGalezie();
  g.zrodlo = {typ: "folder", f: sc, pod, nazwa: sc.split(/[\\/]/).filter(Boolean).pop()}; g.pliki = []; g.razem = 0;
  $("siatka").innerHTML = '<div class="pusto">Wczytuję…</div>'; rysujFiltr();
  wczytajPliki().then(rysujFiltr).catch(e => { $("siatka").innerHTML = `<div class="pusto">${e.message}</div>`; });
}
// okruszki: Foldery › Uporządkowane › Zdjęcia › Zdjęcia z 2010 › Czerwiec w domu
function okruszki(sc) {
  const nav = document.createElement("nav"); nav.className = "okruszki"; nav.setAttribute("aria-label", "Ścieżka folderu");
  const czesci = sciezkaWezlow(sc);
  if (!czesci.length) { const b = document.createElement("b"); b.textContent = sc.split(/[\\/]/).filter(Boolean).pop() || sc; nav.append(b); return nav; }
  czesci.forEach((w, i) => {
    if (i) { const s = document.createElement("span"); s.className = "ok-sep"; s.innerHTML = STRZALKA; nav.append(s); }
    if (i === czesci.length - 1) { const b = document.createElement("b"); b.textContent = w.nazwa; b.title = w.sc; nav.append(b); }
    else { const a = document.createElement("button"); a.type = "button"; a.textContent = w.nazwa; a.title = w.sc; a.onclick = () => pokazFolder(w.sc); nav.append(a); }
  });
  return nav;
}
// kafelki podfolderów nad zdjęciami (tylko widok „ten folder”, bez „z podfolderami”)
function kafelkiPodfolderow(s) {
  const z = g.zrodlo; if (z.typ !== "folder" || z.pod) return;
  const w = drzewo.wezly.get(z.f); if (!w || !w.dz.size) return;
  const box = document.createElement("div"); box.className = "folderki";
  for (const x of dzieci(w)) {
    const b = document.createElement("button"); b.type = "button"; b.className = "folderek"; b.title = x.sc;
    b.innerHTML = IKONA_FOLDERU + "<span class='fz-n'></span><span class='fz-l'></span>";
    b.querySelector(".fz-n").textContent = x.nazwa;
    b.querySelector(".fz-l").textContent = liczbaZdjec(x.razem) + (x.dz.size ? ` · ${x.dz.size} ${x.dz.size === 1 ? "folder" : [2, 3, 4].includes(x.dz.size % 10) && ![12, 13, 14].includes(x.dz.size % 100) ? "foldery" : "folderów"}` : "");
    b.onclick = () => pokazFolder(x.sc);
    box.append(b);
  }
  s.prepend(box);
  if (!g.pliki.length) {  // folder bez własnych zdjęć — tylko podfoldery, jak w Synology Photos
    s.querySelectorAll(":scope > .pusto").forEach(x => x.remove());
    const p = document.createElement("div"); p.className = "pusto pusto-folder";
    p.append(Object.assign(document.createElement("span"), {textContent: "W tym folderze są tylko podfoldery. "}),
             przycisk(`Pokaż wszystkie zdjęcia z podfolderów (${w.razem.toLocaleString("pl-PL")})`, () => pokazFolder(z.f, true), "", "akt"));
    s.append(p);
  }
}

// ---------- ✏ tryb edycji: narzędzia edycji obrazu widać tylko w nim ----------
function trybEdycji() { try { return localStorage.getItem("kat_edycja") === "1"; } catch (e) { return false; } }
function ustawTrybEdycji(on) {
  try { localStorage.setItem("kat_edycja", on ? "1" : "0"); } catch (e) { /* bez pamięci */ }
  document.body.classList.toggle("tryb-edycji", on && MOZE_USUWAC);
  $("edycja-btn").classList.toggle("akt", on); $("edycja-zast").hidden = !on || !MOZE_USUWAC;
  odswiezZazn(); if (!$("pelny").hidden && biezacy()) narzedziaPelnego(biezacy());
}
$("edycja-btn").onclick = () => {
  const on = !trybEdycji(); ustawTrybEdycji(on);
  toastG(on ? "✏ Tryb edycji: ↺ ↻ ✏ na miniaturach (najedź myszą), ✏ Edytuj w podglądzie, edycja hurtem po zaznaczeniu."
            : "👁 Tryb przeglądania — narzędzia edycji schowane.");
};
$("edycja-zast-cb").onchange = () => { $("zz-zastap").checked = $("edycja-zast-cb").checked; $("zz-zastap").onchange && $("zz-zastap").onchange(); };

// 🔗 udostępnianie albumu: link przez serwer telefonu (sieć domowa / Tailscale), bez PIN-u, tylko ten album
async function udostepnij(z, wlacz = true, dni) {
  let w;
  try { w = await post("/api/g/album/udostepnij", {album: z.album, wlacz, ...(dni === undefined ? {} : {dni})}); } catch (e) { oknoInfo(e.message); return; }
  z.udostepniony = !!w.token; rysujFiltr();
  if (!w.token) { $("udo").hidden = true; toastG("🔗 Link do albumu wyłączony — przestał działać."); return; }
  const t = $("udo-tresc"); t.replaceChildren();
  const adr = (w.adresy || [])[0];
  if (!adr && !W_PROGRAMIE) t.textContent = "Na komputerze włącz udostępnianie na telefon.";
  else if (!adr) {
    t.innerHTML = `<p>Link jest gotowy, ale zadziała dopiero po włączeniu <b>📱 Na telefon</b> (menu ⋯) — album
      jest udostępniany przez ten sam serwer co telefon.</p>`;
    t.append(przycisk("📱 Włącz teraz", async () => { $("udo").hidden = true; await telefon(true); udostepnij(z); }, "", "akt"));
  } else {
    const qr = qrcode(0, "M"); qr.addData(adr); qr.make();
    t.innerHTML = `<div class="qr"><div>${qr.createSvgTag({cellSize: 4, margin: 2})}</div><div>
      <div class="info">Link do albumu „<span id="udo-nazwa"></span>”</div><code id="udo-adr"></code>
      <div style="margin-top:8px"><button id="udo-kopiuj" class="akt">📋 Kopiuj link</button></div></div></div>
      <ul><li>Bez PIN-u: kto ma link, widzi <b>tylko ten album</b> (oglądanie, pobieranie, ZIP) — nic więcej.</li>
      <li>Działa w Twojej sieci domowej oraz dla osób w Twoim <b>Tailscale</b> (adresy 100.…: <span id="udo-inne"></span>) —
      rodzinie spoza domu udostępnij komputer w Tailscale (Share…) albo wyślij ZIP.</li>
      <li>Dopóki komputer jest włączony i działa „📱 Na telefon”.</li></ul>`;
    const waz = document.createElement("select"); waz.id = "udo-dni"; waz.setAttribute("aria-label", "Jak długo link ma działać");
    const opis = w.waznosc ? `Działa do ${new Date(w.waznosc * 1000).toLocaleDateString("pl-PL", {day: "numeric", month: "long", year: "numeric"})}` : "Działa bez końca";
    for (const [v, x] of [["", opis], [1, "Ważny 1 dzień"], [7, "Ważny 7 dni"], [30, "Ważny 30 dni"], [90, "Ważny 3 miesiące"], [0, "Bez końca"]]) waz.append(new Option(x, v));
    waz.onchange = () => { if (waz.value !== "") udostepnij(z, true, +waz.value); }; $("udo-kopiuj").after(" ", waz);
    $("udo-nazwa").textContent = z.nazwa || ""; $("udo-adr").textContent = adr;
    $("udo-inne").textContent = w.adresy.slice(1).join(", ") || "—";
    $("udo-kopiuj").onclick = async () => {
      try { await navigator.clipboard.writeText(adr); $("udo-kopiuj").textContent = "✓ Skopiowano"; }
      catch (e) { await oknoWpisz("Skopiuj link:", adr); }
    };
  }
  $("udo-wylacz").onclick = async () => { if (await oknoTak("Wyłączyć link? Kto go ma, nie zobaczy już albumu.")) udostepnij(z, false); };
  $("udo").hidden = false;
}
$("udo-zamknij").onclick = () => { $("udo").hidden = true; };

// 📤 wysyłanie do biblioteki (telefon: zdjęcia prosto z galerii) — plik po pliku, z postępem
$("wyslij-btn").onclick = () => $("wyslij-pliki").click();
$("wyslij-pliki").onchange = async () => {
  const pliki = [...$("wyslij-pliki").files]; $("wyslij-pliki").value = "";
  if (!pliki.length) return;
  const razem = pliki.reduce((a, f) => a + f.size, 0);
  let wyslane = 0, juz = 0, bledy = [], bajty = 0, folder = "";
  for (const [i, f] of pliki.entries()) {
    try {
      const w = await new Promise((ok, nie) => {
        const x = new XMLHttpRequest();
        x.open("POST", url("/api/g/wyslij", {nazwa: f.name, mtime: f.lastModified || 0}));
        x.setRequestHeader("X-Token", TOKEN); x.setRequestHeader("Content-Type", "application/octet-stream");
        x.upload.onprogress = e => {
          const pr = Math.round(100 * (bajty + e.loaded) / Math.max(razem, 1));
          toastG(`📤 Wysyłam ${i + 1} z ${pliki.length} · ${pr}%`);
        };
        x.onload = () => { let j = {}; try { j = JSON.parse(x.responseText); } catch (e) { /* nie JSON */ }
                           x.status < 300 && !j.blad ? ok(j) : nie(new Error(j.blad || x.statusText)); };
        x.onerror = () => nie(new Error("brak połączenia"));
        x.send(f);
      });
      if (w.juz_jest) juz++; else { wyslane++; folder = w.folder; }
    } catch (e) { bledy.push(`${f.name}: ${e.message}`); }
    bajty += f.size;
  }
  toastG(`📤 Wysłano: ${liczbaZdjec(wyslane)}` + (folder ? ` → biblioteka/${folder}` : "") +
         (juz ? ` · już były w bibliotece: ${juz}` : "") + (bledy.length ? ` · nie udało się: ${bledy.length} (${bledy[0]})` : ""));
  if (wyslane) { wczytajLata(true).catch(() => {}); if (g.zrodlo.typ === "os") wczytajPliki().catch(() => {}); }
};

// ---------- 📍 lokalizacja: dodaj / zmień / usuń (w pliku: JPEG — EXIF, inne — .xmp obok) ----------
// poprzednie: {id: [lat, lon] | [null, null]} — do „Cofnij”
// postep(zrobione) — przy wielu plikach zapis idzie porcjami (pasek „w tle”)
async function ustawLokalizacje(ids, lat, lon, poprzednie, cicho = false, postep = null) {
  const w = {zmienione: 0, bledy: [], poprzednie: {}};
  const PORCJA = postep ? 20 : ids.length || 1;
  for (let i = 0; i < ids.length; i += PORCJA) {
    const czesc = ids.slice(i, i + PORCJA);
    try {
      const r = await post("/api/g/lokalizacja", {ids: czesc, lat, lon});
      w.zmienione += r.zmienione || 0; w.bledy.push(...(r.bledy || [])); Object.assign(w.poprzednie, r.poprzednie || {});
      for (const tab of [g.pliki, g.lista]) for (const p of tab || []) if (r.poprzednie && r.poprzednie[p.id]) { p.lat = lat; p.lon = lon; }
    } catch (e) { w.bledy.push(e.message); }
    if (postep) postep(Math.min(ids.length, i + PORCJA));
  }
  if (!w.zmienione) { toastG("Nie zapisano lokalizacji: " + (w.bledy[0] || "")); return false; }
  if (g.widok !== "mapa") g.punkty = null;  // mapa wczyta się na nowo
  g.znane = null; lok.znane = null;  // 📍 znane miejsca — na nowo
  wczytajLata(true).catch(() => {});
  if (!$("pelny").hidden) { narzedziaPelnego(biezacy()); miniMapa(biezacy()); }
  if (cicho) return true;
  const n = w.zmienione, co = n === 1 ? "zdjęcia" : `${n} zdjęć`;
  toastG((lat === null ? `📍 Usunięto lokalizację ${co}` : `📍 Zapisano lokalizację ${co}`) +
         (w.bledy.length ? ` · nie udało się: ${w.bledy.length} (${w.bledy[0]})` : ""), async () => {
    // cofnięcie: każdemu przywracamy jego poprzednie miejsce (grupami)
    const grupy = new Map();
    for (const [id, [la, lo]] of Object.entries(poprzednie || w.poprzednie)) {
      if (!(id in w.poprzednie)) continue;
      const k = la === null ? "brak" : `${la},${lo}`;
      if (!grupy.has(k)) grupy.set(k, {la, lo, ids: []});
      grupy.get(k).ids.push(+id);
    }
    for (const x of grupy.values()) await ustawLokalizacje(x.ids, x.la, x.lo, null, true);
    g.punkty = null; if (g.widok === "mapa") pokazMape().catch(() => {});
    toastG("↶ Przywrócono poprzednią lokalizację");
  });
  return true;
}

// okno wyboru miejsca: kliknij na mapie / przeciągnij pinezkę / wyszukaj miejscowość
const lok = {mapa: null, znacznik: null, p: null};
function oknoLokalizacji(p, zbior = null) {
  lok.p = p; lok.zbior = zbior; stopPokaz();
  $("lok").hidden = false;
  $("lok-tyt").textContent = zbior ? `📍 ${liczbaZdjec(zbior.length)}` : `📍 ${p.nazwa || "Lokalizacja"}`;
  $("lok-szukaj").value = ""; $("lok-wyniki").replaceChildren();
  // „także inne zdjęcia z tego dnia bez lokalizacji” — najczęstszy przypadek: aparat bez GPS na wycieczce
  const dzien = (p.data || "").slice(0, 10);
  const inne = dzien && !zbior ? (g.lista || []).filter(x => x.id !== p.id && x.lat == null && (x.data || "").slice(0, 10) === dzien) : [];
  $("lok-inne").hidden = !inne.length; $("lok-inne-cb").checked = false;
  lok.inne = inne; lok.wybrane = new Set(inne.map(x => x.id));
  rysujInneLok();
  $("lok-usun").hidden = zbior ? !zbior.some(x => x.lat != null) : p.lat == null;
  wczytajZnaneMiejsca();
  if (!lok.mapa) {
    lok.mapa = L.map("lok-mapa", {doubleClickZoom: false}).setView([52, 19], 6);
    warstwyMapy(lok.mapa);
    lok.mapa.on("click", e => ustawZnacznik(e.latlng.lat, e.latlng.lng));
  }
  if (lok.znacznik) { lok.mapa.removeLayer(lok.znacznik); lok.znacznik = null; }
  setTimeout(() => {
    lok.mapa.invalidateSize();
    if (p.lat != null) { ustawZnacznik(p.lat, p.lon); lok.mapa.setView([p.lat, p.lon], 14); }
    else lok.mapa.setView(lok.ostatnie || [52, 19], lok.ostatnie ? 12 : 6);
  }, 30);
  $("lok-zapisz").disabled = true;
  $("lok-pomoc").textContent = p.lat == null ? "Kliknij na mapie, gdzie zrobiono zdjęcie — albo wyszukaj miejscowość."
                                              : "Przeciągnij pinezkę albo kliknij w nowe miejsce.";
}
// 📍 miejsca, które już są w bibliotece — jedno kliknięcie zamiast szukania na mapie
async function wczytajZnaneMiejsca() {
  if (!lok.znane) try { lok.znane = (await api("/api/g/znane-miejsca")).miejsca || []; } catch (e) { lok.znane = []; }
  rysujZnane();
}
function rysujZnane() {
  const q = $("lok-szukaj").value.trim().toLowerCase(), l = $("lok-znane-l");
  const lista = (lok.znane || []).filter(m => !q || m.nazwa.toLowerCase().includes(q)).slice(0, q ? 30 : 16);
  $("lok-znane").hidden = !lista.length; l.replaceChildren();
  const zn = lok.znacznik && lok.znacznik.getLatLng();
  for (const m of lista) {
    const b = document.createElement("button"); b.type = "button";
    b.className = zn && Math.abs(zn.lat - m.lat) < 1e-6 && Math.abs(zn.lng - m.lon) < 1e-6 ? "akt" : "";
    b.title = `${m.nazwa} — ${liczbaZdjec(m.n)}` + (m.data ? `, ostatnio ${m.data}` : "") + " · kliknij, żeby wybrać to miejsce";
    b.append("📍 " + m.nazwa, Object.assign(document.createElement("small"), {textContent: m.n}));
    b.onclick = () => { ustawZnacznik(m.lat, m.lon); lok.mapa.setView([m.lat, m.lon], 13); $("lok-wyniki").replaceChildren(); };
    l.append(b);
  }
}
function ustawZnacznik(la, lo) {
  if (!lok.znacznik) {
    lok.znacznik = L.marker([la, lo], {draggable: true}).addTo(lok.mapa);
    lok.znacznik.on("dragend", () => { $("lok-zapisz").disabled = false; rysujZnane(); });
  } else lok.znacznik.setLatLng([la, lo]);
  $("lok-zapisz").disabled = false; rysujZnane();
}
// miniatury pozostałych zdjęć z tego dnia: widać, czego dotyczy zmiana; klik — wyłącz / włącz zdjęcie
function rysujInneLok() {
  const n = lok.inne.filter(x => lok.wybrane.has(x.id)).length, wsz = lok.inne.length;
  $("lok-inne-t").textContent = `także ${liczbaZdjec(n)} z tego dnia bez lokalizacji` + (n < wsz ? ` (z ${wsz})` : "");
  const m = $("lok-inne-min"); m.hidden = !$("lok-inne-cb").checked || !wsz;
  if (m.hidden) return;
  m.replaceChildren();
  for (const x of lok.inne) {
    const b = document.createElement("button"); b.type = "button";
    b.className = "lok-min" + (lok.wybrane.has(x.id) ? " wyb" : "");
    b.title = (x.nazwa || "") + (lok.wybrane.has(x.id) ? " — kliknij, żeby pominąć" : " — pominięte; kliknij, żeby dołączyć");
    if (x.rodzaj === "film") b.textContent = "🎬";
    else { const im = new Image(); im.loading = "lazy"; im.alt = ""; im.src = miniatura(x.id, false); b.append(im); }
    b.onclick = () => { lok.wybrane.has(x.id) ? lok.wybrane.delete(x.id) : lok.wybrane.add(x.id); rysujInneLok(); };
    m.append(b);
  }
}
$("lok-inne-cb").onchange = rysujInneLok;
function zamknijLok() { $("lok").hidden = true; }
$("lok-anuluj").onclick = zamknijLok;
$("lok").onclick = e => { if (e.target.id === "lok") zamknijLok(); };
$("lok-zapisz").onclick = async () => {
  if (!lok.znacznik) return;
  const ll = lok.znacznik.getLatLng(), p = lok.p;
  const cele = lok.zbior || [p, ...($("lok-inne-cb").checked ? lok.inne.filter(x => lok.wybrane.has(x.id)) : [])];
  const pop = Object.fromEntries(cele.map(x => [x.id, [x.lat ?? null, x.lon ?? null]]));
  lok.ostatnie = [ll.lat, ll.lng]; lok.znane = null; zamknijLok();  // okno znika od razu — zapis idzie w tle, można dalej przeglądać
  zadanieTla("📍 Zapisuję lokalizację", cele.length, postep => ustawLokalizacje(cele.map(x => x.id), ll.lat, ll.lng, pop, false, postep));
};
$("lok-usun").onclick = async () => {
  const cele = (lok.zbior || [lok.p]).filter(x => x.lat != null);
  zamknijLok();
  if (cele.length) zadanieTla("📍 Usuwam lokalizację", cele.length,
    postep => ustawLokalizacje(cele.map(x => x.id), null, null, Object.fromEntries(cele.map(x => [x.id, [x.lat, x.lon]])), false, postep));
};

// ---------- ⏳ operacje w tle: kolejka + panel z paskami z boku ekranu ----------
const tlo = {kolejka: Promise.resolve(), ile: 0};
function zadanieTla(nazwa, razem, praca) {
  const wiersz = document.createElement("div"); wiersz.className = "tlo-z";
  const tyt = document.createElement("div"), pasek = document.createElement("div"), wyp = document.createElement("i");
  pasek.className = "tlo-p"; pasek.append(wyp);
  const pokaz = (n, stan = "") => {
    tyt.textContent = `${nazwa} · ${n} / ${razem}${stan}`;
    wyp.style.width = (razem ? Math.round(100 * n / razem) : 100) + "%";
  };
  wiersz.append(tyt, pasek); $("tlo").append(wiersz); $("tlo").hidden = false; tlo.ile++;
  pokaz(0, " · czeka");
  const koniec = () => {
    wiersz.classList.add("gotowe"); pokaz(razem, " ✓");
    setTimeout(() => { wiersz.remove(); if (!--tlo.ile) $("tlo").hidden = true; }, 2500);
  };
  tlo.kolejka = tlo.kolejka.then(() => { pokaz(0); return praca(n => pokaz(n)); }).catch(e => toastG(nazwa + ": " + e.message)).finally(koniec);
  return tlo.kolejka;
}
// zamknięcie okna w trakcie — zapytaj (przerwany zapis = część plików bez zmiany)
window.addEventListener("beforeunload", e => { if (tlo.ile) { e.preventDefault(); e.returnValue = ""; } });
let lokZegar = null;
$("lok-szukaj").oninput = () => {
  clearTimeout(lokZegar);
  const q = $("lok-szukaj").value.trim();
  rysujZnane();
  if (q.length < 2) { $("lok-wyniki").replaceChildren(); return; }
  lokZegar = setTimeout(async () => {
    let wyniki = [];
    try { wyniki = (await api("/api/g/miejsce", {q})).miejsca; } catch (e) { /* bez wyników lokalnych */ }
    if (!wyniki.length) {  // poza Polską / ulice — OpenStreetMap (internet, jak podkład mapy)
      try {
        const r = await fetch("https://nominatim.openstreetmap.org/search?format=json&limit=6&accept-language=pl&q=" + encodeURIComponent(q));
        wyniki = (await r.json()).map(x => ({nazwa: x.display_name, lat: +x.lat, lon: +x.lon}));
      } catch (e) { /* brak internetu */ }
    }
    const l = $("lok-wyniki"); l.replaceChildren();
    if (!wyniki.length) { l.append(Object.assign(document.createElement("div"), {className: "info", textContent: "Nic nie znaleziono."})); return; }
    for (const m of wyniki) l.append(przycisk("📍 " + m.nazwa, () => {
      ustawZnacznik(m.lat, m.lon); lok.mapa.setView([m.lat, m.lon], 13); l.replaceChildren();
    }));
  }, 300);
};
$("p-tsm").onclick = e => {  // 🕰 to samo miejsce w innych latach
  e.stopPropagation(); const p = biezacy(); if (!p || p.lat == null) return;
  zamknijPelny(); znaneMiejsca().then(() => pokazWyniki({typ: "miejsce", lat: p.lat, lon: p.lon, pr: 300}));
};
$("p-miejsce").onclick = e => { e.stopPropagation(); const p = biezacy(); if (p) oknoLokalizacji(p); };

// ---------- 🗑 usuwanie: do kosza programu (Odłożone/Usunięte), z cofaniem ----------
// w oknie programu i na telefonie z pilotem (serwer 24/7 jest tylko do oglądania)
const MOZE_USUWAC = W_PROGRAMIE || !!P.get("pilot");
$("wyslij-btn").hidden = $("menu-wyslij").hidden = !MOZE_USUWAC;
$("menu-wyslij").onclick = () => $("wyslij-pliki").click();
function toastG(tekst, cofnij) {
  const t = $("toast-g"); t.replaceChildren(tekst);
  if (cofnij) t.append(przycisk("Cofnij", async () => { t.hidden = true; await cofnij(); }));
  t.hidden = false; clearTimeout(toastG.z); toastG.z = setTimeout(() => { t.hidden = true; }, 8000);
}
async function usunPliki(lista) {
  let w;
  try { w = await post("/api/g/usun", {ids: lista.map(p => p.id)}); } catch (e) { toastG("Nie usunięto: " + e.message); return; }
  const ids = new Set(lista.map(p => p.id));
  const bylPelny = !$("pelny").hidden, poz = g.poz;
  for (const tab of [g.pliki, g.lista]) {
    for (let i = tab.length - 1; i >= 0; i--) if (ids.has(tab[i].id)) tab.splice(i, 1);
  }
  g.razem = Math.max(0, g.razem - w.usuniete);
  rysujSiatke(); rysujFiltr(); wczytajLata(true).catch(() => {});
  if (bylPelny) { if (!g.lista.length) zamknijPelny(); else pokazPelny(g.lista, Math.min(poz, g.lista.length - 1)); }
  const n = w.usuniete;
  toastG((n === 1 ? `🗑 Usunięto „${lista[0].nazwa}”` : `🗑 Usunięto ${liczbaZdjec(n)}`) +
         (w.pominiete && w.pominiete.length ? ` · pominięto ${w.pominiete.length}: ${w.pominiete[0]}` : ""),
         async () => {
           try {
             const c = await post("/api/g/usun/cofnij", {partia: w.partia});
             toastG(`Przywrócono ${liczbaZdjec(c.przywrocone)}` + (c.bledy.length ? ` · ${c.bledy[0]}` : ""));
           } catch (e) { toastG(e.message); }
           wczytajLata(true).catch(() => {}); wczytajPliki().catch(() => {});
         });
}
$("p-usun").onclick = e => { e.stopPropagation(); const p = biezacy(); if (p) usunPliki([p]); };

// ---------- podgląd: ulubione, album, pokaz slajdów, otwieranie w programie ----------
function narzedziaPelnego(p) {
  if (window.ocenyPelnego) window.ocenyPelnego(p);   // ★ ocena i 🏷 tagi (oceny.js)
  const ul = $("p-ulub");
  ul.hidden = !W_PROGRAMIE; ul.classList.toggle("akt", !!p.ulubione); ul.textContent = p.ulubione ? "★ Ulubione" : "☆ Ulubione";
  $("p-album").hidden = !W_PROGRAMIE;
  $("p-z-albumu").hidden = !(W_PROGRAMIE && g.zrodlo.typ === "kolekcja" && g.zrodlo.kol === "album" && g.lista === g.pliki);
  $("p-otworz").hidden = !W_PROGRAMIE;
  $("p-usun").hidden = !MOZE_USUWAC;
  $("p-miejsce").hidden = !MOZE_USUWAC;
  if (p) $("p-miejsce").textContent = p.lat != null ? "📍 Zmień miejsce" : "📍 Dodaj miejsce";
  $("p-tsm").hidden = !p || p.lat == null;
  $("p-data").hidden = !MOZE_USUWAC;
  $("p-edytuj").hidden = !MOZE_USUWAC || !trybEdycji() || !p || p.rodzaj !== "zdjecie";
  $("p-typ").hidden = !W_PROGRAMIE || !p || p.rodzaj === "film";  // Typ: 📷 Zdjęcie | 📄 Dokument
  for (const b of $("p-typ").querySelectorAll("button[data-t]")) b.classList.toggle("akt", (b.dataset.t === "d") === !!(p && p.dokument));
  $("p-pokaz").textContent = g.pokaz ? "⏸ Pauza" : "▶ Pokaz";
}
const biezacy = () => g.lista[g.poz];
// ℹ właściwości: gdzie leży plik (folder, pełna ścieżka), rozmiar, wymiary, aparat, skąd data, miejsce, osoby
const ZRODLA_DATY = {exif: "z aparatu (EXIF)", film: "z nagrania", nazwa: "z nazwy pliku", folder: "z nazwy folderu",
                     plik: "data zmiany pliku (brak daty z aparatu — sprawdź)"};
function rozmiarTxt(b) {
  if (b == null) return "";
  const j = ["B", "KB", "MB", "GB"]; let i = 0, v = b;
  while (v >= 1024 && i < j.length - 1) { v /= 1024; i++; }
  return (i ? v.toLocaleString("pl-PL", {maximumFractionDigits: 1}) : v) + " " + j[i];
}
function czasTxt(s) {
  s = Math.round(s); const h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60, x = String(s % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${x}` : `${m}:${x}`;
}
async function wlasciwosci(p) {
  const t = $("wl-tresc"); t.textContent = "Wczytuję…";
  let d; try { d = await api("/api/g/wlasciwosci", {id: p.id}); } catch (e) { t.textContent = e.message; return; }
  if (biezacy() !== p) return;
  t.replaceChildren();
  const dl = document.createElement("dl");
  const wiersz = (k, v) => { if (v === null || v === undefined || v === "") return; const dt = document.createElement("dt"); dt.textContent = k;
    const dd = document.createElement("dd"); if (v instanceof Node) dd.append(v); else dd.textContent = v; dl.append(dt, dd); };
  const kod = x => { const c = document.createElement("code"); c.textContent = x; return c; };
  wiersz("Nazwa", d.nazwa);
  wiersz("Folder", kod(d.folder));
  wiersz("Rodzaj", (d.rodzaj === "film" ? "🎬 film" : "📷 zdjęcie") + (d.format ? " · " + d.format : "") + (d.kodek ? " · " + d.kodek : ""));
  wiersz("Rozmiar", rozmiarTxt(d.rozmiar));
  if (d.szer) wiersz("Wymiary", `${d.szer} × ${d.wys} px` + (d.rodzaj === "zdjecie" ? ` (${(d.szer * d.wys / 1e6).toLocaleString("pl-PL", {maximumFractionDigits: 1})} Mpx)` : ""));
  if (d.czas) wiersz("Długość", czasTxt(d.czas) + (d.dzwiek ? " · dźwięk " + d.dzwiek : ""));
  wiersz("Zrobione", d.data ? dataTxt(d.data) + (d.data.length > 10 ? ", " + d.data.slice(11, 16) : "") : "brak daty");
  wiersz("Skąd data", ZRODLA_DATY[d.zrodlo_daty] || d.zrodlo_daty);
  wiersz("Aparat", d.aparat);
  wiersz("Autor", d.autor);
  if (d.skad && d.skad !== d.folder) wiersz("Przyszło z", kod(d.skad));
  const ex = d.exif || {};
  if (ex.przyslona || ex.czas || ex.iso) wiersz("Ekspozycja", [ex.przyslona, ex.czas, ex.iso ? "ISO " + ex.iso : "", ex.korekta].filter(Boolean).join(" · "));
  wiersz("Ogniskowa", ex.ogniskowa); wiersz("Obiektyw", ex.obiektyw); wiersz("Lampa", ex.lampa);
  if (ex.balans) wiersz("Balans bieli", ex.balans);
  if (ex.program) wiersz("Program", ex.program);
  if (d.histogram) {
    const h = d.histogram, m = Math.max(1, ...h.l, ...h.r, ...h.g, ...h.b), W = 256, H = 70;
    const linia = (a, kol, wyp) => `<path d="M0 ${H} ${a.map((v, i) => `L${(i + 0.5) * W / a.length} ${H - v / m * (H - 4)}`).join(" ")} L${W} ${H} Z" fill="${wyp}" stroke="${kol}" stroke-width="1"/>`;
    const sv = document.createElementNS("http://www.w3.org/2000/svg", "svg"); sv.setAttribute("viewBox", `0 0 ${W} ${H}`); sv.setAttribute("preserveAspectRatio", "none");
    sv.classList.add("hist");
    sv.innerHTML = linia(h.l, "rgba(255,255,255,.7)", "rgba(255,255,255,.18)") + linia(h.r, "rgba(248,113,113,.8)", "none") +
                   linia(h.g, "rgba(74,222,128,.8)", "none") + linia(h.b, "rgba(96,165,250,.9)", "none");
    const box = document.createElement("div"); box.append(sv);
    const opis = document.createElement("div"); opis.className = "info";
    opis.textContent = (h.jasne > 2 ? `⚠ prześwietlone: ${h.jasne}%` : "") + (h.ciemne > 4 ? `${h.jasne > 2 ? " · " : ""}⚠ bardzo ciemne: ${h.ciemne}%` : "") ||
                       "jasność bez przepaleń";
    box.append(opis); wiersz("Histogram", box);
  }
  if (d.lat != null) wiersz("Miejsce", (d.miejsce ? d.miejsce + " · " : "") + `${d.lat.toFixed(5)}, ${d.lon.toFixed(5)}`);
  if (d.osoby && d.osoby.length) wiersz("Osoby", "👤 " + d.osoby.join(", "));
  wiersz("Zmieniony", d.zmieniony ? new Date(d.zmieniony * 1000).toLocaleString("pl-PL") : "");
  t.append(dl);
  if (!d.istnieje) { const z = document.createElement("div"); z.className = "zle"; z.textContent = "⚠ Pliku nie ma w tym miejscu — dysk odłączony albo plik przeniesiono."; t.append(z); }
  const ak = document.createElement("div"); ak.className = "wl-akcje";
  if (W_PROGRAMIE) ak.append(przycisk("📂 Pokaż w folderze", async () => {
    try { await post("/api/g/pokaz-w-folderze", {id: p.id}); } catch (e) { toastG(e.message); }
  }, "Otwiera Eksplorator Windows z zaznaczonym plikiem"));
  ak.append(przycisk("📋 Kopiuj ścieżkę", async () => {
    try { await navigator.clipboard.writeText(d.sciezka); toastG("📋 Skopiowano: " + d.sciezka); }
    catch (e) { await oknoWpisz("Ścieżka pliku:", d.sciezka); }
  }));
  if (p.rodzaj === "zdjecie" && d.lat == null && MOZE_USUWAC) ak.append(przycisk("📍 Dodaj miejsce", () => $("p-miejsce").click()));
  t.append(ak);
  const sc = document.createElement("div"); sc.className = "info"; sc.style.opacity = ".75"; sc.append("Pełna ścieżka: ", kod(d.sciezka)); t.append(sc);
}
$("p-info").onclick = e => {
  e && e.stopPropagation && e.stopPropagation();
  const w = $("wl"); w.hidden = !w.hidden; $("p-info").classList.toggle("akt", !w.hidden);
  try { localStorage.setItem("kat_wl", w.hidden ? "0" : "1"); } catch (er) { /* bez pamięci */ }
  if (!w.hidden && biezacy()) wlasciwosci(biezacy());
};
$("wl-zamknij").onclick = e => { e.stopPropagation(); $("p-info").click(); };
$("wl").addEventListener("click", e => e.stopPropagation());
$("wl").addEventListener("wheel", e => e.stopPropagation(), {passive: true});
try { if (localStorage.getItem("kat_wl") === "1") { $("wl").hidden = false; $("p-info").classList.add("akt"); } } catch (e) { /* bez pamięci */ }
// 📄 zdjęcie ↔ dokument
// 📄 ⇄ 📷 zmiana typu: decyzja + (w uporządkowanej bibliotece) przeniesienie do właściwego folderu, z „Cofnij”
async function zmienTyp(lista, tak) {
  lista = lista.filter(p => p.rodzaj === "zdjecie" && !!p.dokument !== tak);
  if (!lista.length) return;
  let w;
  try { w = await post("/api/g/dokument", {ids: lista.map(p => p.id), tak}); } catch (e) { toastG(e.message); return; }
  for (const p of lista) p.dokument = tak;
  const co = lista.length === 1 ? `„${lista[0].nazwa}”` : liczbaZdjec(lista.length);
  const gdzie = (w.foldery || []).length ? ` → przeniesione do ${w.foldery.slice(0, 2).join(", ")}${w.foldery.length > 2 ? "…" : ""}` : "";
  toastG((tak ? `📄 ${co} — dokument` : `📷 ${co} — zdjęcie`) + gdzie + (w.bledy && w.bledy.length ? ` · nie przeniesiono: ${w.bledy.length} (${w.bledy[0]})` : ""),
    async () => {
      try {
        await post("/api/g/dokument", {ids: lista.map(p => p.id), tak: !tak, przenies: false});
        if ((w.ruchy || []).length) await post("/api/g/przenies-z-powrotem", {ruchy: w.ruchy});
        for (const p of lista) p.dokument = !tak;
        toastG("↶ Przywrócono typ" + ((w.ruchy || []).length ? " i miejsce pliku" : ""));
        if (!$("pelny").hidden && biezacy()) narzedziaPelnego(biezacy());
        if (g.rodzaj || g.zrodlo.typ === "folder") wczytajPliki().catch(() => {});
      } catch (e) { toastG(e.message); }
    });
  if (!$("pelny").hidden && biezacy()) narzedziaPelnego(biezacy());
  if (w.ruchy && w.ruchy.length && !$("wl").hidden && biezacy()) wlasciwosci(biezacy());
  return w;
}
$("p-dok").onclick = e => { e && e.stopPropagation && e.stopPropagation(); const p = biezacy(); if (p) zmienTyp([p], !p.dokument); };
$("p-typ").addEventListener("click", e => {
  const b = e.target.closest("button[data-t]"); if (!b) return; e.stopPropagation();
  const p = biezacy(); if (p) zmienTyp([p], b.dataset.t === "d");
});
// 📅 zmiana daty zrobienia (w pliku: EXIF w JPEG, .xmp obok w innych formatach)
function oknoDaty(p, zbior = null) {
  stopPokaz();
  const pad = n => String(n).padStart(2, "0");
  const iso = t => `${t.getFullYear()}-${pad(t.getMonth() + 1)}-${pad(t.getDate())}T${pad(t.getHours())}:${pad(t.getMinutes())}:${pad(t.getSeconds())}`;
  let inne;
  if (zbior) {  // zaznaczone: najwcześniejsza data jako punkt odniesienia
    const z = zbior.filter(x => x.data).sort((a, b) => a.data < b.data ? -1 : 1);
    p = z[0] || zbior[0]; inne = zbior.filter(x => x !== p);
    $("dt-tyt").textContent = `📅 ${liczbaZdjec(zbior.length)}`;
    $("dt-inne-t").textContent = "zachowaj odstępy między nimi (przesuń wszystkie o tyle samo; bez zaznaczenia — każde dostanie tę samą datę)";
    $("dt-inne").hidden = false; $("dt-inne-cb").checked = z.length > 1;
  } else {
    $("dt-tyt").textContent = `📅 ${p.nazwa || "Data"}`;
    const dzien = (p.data || "").slice(0, 10);
    inne = dzien ? (g.lista || []).filter(x => x.id !== p.id && (x.data || "").slice(0, 10) === dzien) : [];
    $("dt-inne").hidden = !inne.length; $("dt-inne-cb").checked = false;
    $("dt-inne-t").textContent = `przesuń też ${liczbaZdjec(inne.length)} z tego samego dnia o tyle samo`;
  }
  $("dt-wart").value = (p.data || "").slice(0, 16) || "";
  $("dt").hidden = false; $("dt-wart").focus();
  $("dt-zapisz").onclick = async () => {
    const nowa = $("dt-wart").value;
    if (!nowa) return;
    const cele = [{p, data: nowa}];
    const przesun = $("dt-inne-cb").checked && p.data;
    const roznica = przesun ? new Date(nowa) - new Date(p.data.slice(0, 19)) : 0;
    for (const x of inne) {
      if (przesun && x.data) cele.push({p: x, data: iso(new Date(new Date(x.data.slice(0, 19)).getTime() + roznica))});
      else if (zbior) cele.push({p: x, data: nowa});  // zaznaczone bez zachowania odstępów: ta sama data
    }
    $("dt").hidden = true;  // okno znika od razu — zapis idzie w tle, można dalej przeglądać
    zadanieTla("📅 Zmieniam datę", cele.length, async postep => {
      let zm = 0, bl = [];
      for (const c of cele) {
        try {
          const w = await post("/api/g/data", {ids: [c.p.id], data: c.data});
          if (w.zmienione) { c.p.data = w.data; zm++; } else bl = bl.concat(w.bledy || []);
        } catch (err) { bl.push(err.message); }
        postep(zm + bl.length);
      }
      toastG(`📅 Zmieniono datę: ${liczbaZdjec(zm)}` + (bl.length ? ` · nie udało się: ${bl.length} (${bl[0]})` : ""));
      if (!$("pelny").hidden && biezacy() === p) $("pelny-opis").textContent = `${p.nazwa} · ${dataTxt(p.data)}` + (p.miejsce ? " · " + p.miejsce : "");
      if (zbior) rysujSiatke();
      g.punkty = null; wczytajLata(true).catch(() => {});
    });
  };
}
// 📅 zmiana daty zrobienia (w pliku: EXIF w JPEG, .xmp obok w innych formatach)
$("p-data").onclick = e => { e.stopPropagation(); const p = biezacy(); if (p) oknoDaty(p); };
$("dt-anuluj").onclick = () => { $("dt").hidden = true; };
$("dt").onclick = e => { if (e.target.id === "dt") $("dt").hidden = true; };
$("p-ulub").onclick = async e => {
  e && e.stopPropagation && e.stopPropagation();
  const p = biezacy(); if (!p) return;
  try { const w = await post("/api/g/ulubione", {id: p.id}); p.ulubione = w.ulubione; narzedziaPelnego(p); } catch (err) { oknoInfo(err.message); }
};
$("p-z-albumu").onclick = async e => {
  e.stopPropagation(); const p = biezacy(); if (!p) return;
  await post("/api/g/album/usun-pliki", {album: g.zrodlo.album, ids: [p.id]});
  const i = g.pliki.indexOf(p); g.pliki.splice(i, 1); g.razem--; rysujSiatke(); rysujFiltr();
  if (!g.pliki.length) zamknijPelny(); else pokazPelny(g.pliki, Math.min(i, g.pliki.length - 1));
};
$("p-otworz").onclick = e => { e.stopPropagation(); const p = biezacy(); if (p) otworzWProgramie(p); };
async function otworzWProgramie(p) { stopPokaz(); try { await post("/api/g/otworz", {id: p.id}); } catch (e) { oknoInfo(e.message); } }
function zamknijMenuAlb() { document.querySelectorAll(".menu-alb").forEach(m => m.remove()); }
$("p-album").onclick = e => {
  e.stopPropagation();
  if (document.querySelector(".menu-alb")) { zamknijMenuAlb(); return; }
  const p = biezacy(); if (!p) return;
  menuAlbumow($("pelny"), [p.id], nazwa => {
    const b = $("p-album"); b.textContent = `✓ W „${nazwa}”`; setTimeout(() => { b.textContent = "＋ Album"; }, 1800);
  });
};
function startPokaz() {
  if (g.pokaz) return;
  g.pokaz = setTimeout(krokPokazu, 4000);
  try { if (!document.fullscreenElement) $("pelny").requestFullscreen().catch(() => {}); } catch (e) { /* bez pełnego ekranu */ }
  narzedziaPelnego(biezacy() || {});
}
function stopPokaz() {
  if (!g.pokaz) return;
  clearTimeout(g.pokaz); g.pokaz = null;
  try { if (document.fullscreenElement) document.exitFullscreen().catch(() => {}); } catch (e) { /* nic */ }
  if (!$("pelny").hidden) narzedziaPelnego(biezacy() || {});
}
function przelaczPokaz() { if (g.pokaz) stopPokaz(); else startPokaz(); }
async function krokPokazu() {
  if (!g.pokaz) return;
  const v = $("pelny-tresc").querySelector("video");
  if (v && !v.ended && !v.error && !v.paused) { g.pokaz = setTimeout(krokPokazu, 1000); return; }  // film gra do końca
  if (g.poz >= g.lista.length - 1 && g.lista === g.pliki && g.pliki.length < g.razem) await wczytajPliki(true);
  if (!g.pokaz) return;
  if (g.poz < g.lista.length - 1) { krok(1); g.pokaz = setTimeout(krokPokazu, 4000); } else stopPokaz();
}
$("p-pokaz").onclick = e => { e.stopPropagation(); przelaczPokaz(); };

// ---------- filmy: klatka jako miniatura (wyciągana w przeglądarce, zapamiętywana przez program) ----------
const filmy = {kolejka: [], trwa: 0};
const obserwator = "IntersectionObserver" in window ? new IntersectionObserver(wpisy => {
  for (const w of wpisy) if (w.isIntersecting) { obserwator.unobserve(w.target); filmy.kolejka.push(w.target._film); nastepnyFilm(); }
}, {rootMargin: "300px"}) : null;
function miniaturaFilmu(p, ob) {
  const z = document.createElement("span"); z.className = "znak-f"; z.textContent = "▶ film"; ob.append("🎬", z);
  ob._film = {p, ob, z};
  if (obserwator) obserwator.observe(ob);  // zapamiętana klatka albo wyciągnięcie jej z filmu — gdy kafelek jest widoczny
  else filmy.kolejka.push(ob._film);
}
function nastepnyFilm() {
  while (filmy.trwa < 2 && filmy.kolejka.length) {
    const {p, ob, z} = filmy.kolejka.shift(); filmy.trwa++;
    if (!p.bezMin) {  // najpierw klatka zapamiętana wcześniej przez program
      const im = new Image(); im.alt = "";
      im.onload = () => { ob.prepend(im); filmy.trwa--; nastepnyFilm(); };
      im.onerror = () => { p.bezMin = true; filmy.trwa--; filmy.kolejka.unshift({p, ob, z}); nastepnyFilm(); };
      im.src = miniatura(p.id, false);
      continue;
    }
    const v = document.createElement("video"); v.muted = true; v.preload = "metadata"; v.playsInline = true;
    let koniec = false;
    const zakoncz = () => { if (koniec) return; koniec = true; clearTimeout(zeg); v.removeAttribute("src"); v.load(); filmy.trwa--; nastepnyFilm(); };
    const zeg = setTimeout(zakoncz, 20000);
    v.onloadedmetadata = () => {
      if (isFinite(v.duration)) z.textContent = "▶ " + Math.floor(v.duration / 60) + ":" + String(Math.floor(v.duration % 60)).padStart(2, "0");
      v.currentTime = Math.min(1, (v.duration || 2) * 0.1);
    };
    v.onseeked = () => {
      try {
        const c = document.createElement("canvas"), sk = Math.min(1, 360 / (v.videoWidth || 360));
        c.width = Math.round((v.videoWidth || 320) * sk); c.height = Math.round((v.videoHeight || 240) * sk);
        c.getContext("2d").drawImage(v, 0, 0, c.width, c.height);
        const d = c.toDataURL("image/jpeg", 0.8);
        const im = new Image(); im.alt = ""; im.src = d; ob.prepend(im);
        if (W_PROGRAMIE) post("/api/g/miniatura-filmu", {id: p.id, jpg: d}).catch(() => {});
      } catch (e) { /* bez klatki */ }
      zakoncz();
    };
    v.onerror = () => { z.textContent = "▶ film"; z.title = "Stary format — odtwarzany po przerobieniu (ffmpeg)"; zakoncz(); };
    v.src = url("/api/g/film", {id: p.id});
  }
}

// ---------- mapa → oś czasu ----------
$("mapa-os").onclick = () => {
  if (!g.mapa) return;
  const b = g.mapa.getBounds();
  g.obszar = [b.getSouth(), b.getNorth(), b.getWest(), b.getEast()].map(x => Math.round(x * 1e5) / 1e5);
  g.rok = null; g.zrodlo = {typ: "os"}; $("szukaj").value = "";
  widok("os"); wczytajLata();
};

// ---------- przeglądarka dysków: wybrane dyski tylko skanowane i oglądane ----------
async function post(sciezka, dane) {
  const r = await fetch(url(sciezka), {method: "POST", headers: {"Content-Type": "application/json", "X-Token": TOKEN},
                                       body: JSON.stringify(dane || {})});
  const j = await r.json();
  if (!r.ok || j.blad) throw new Error(j.blad || r.statusText);
  return j;
}
const prz = {foldery: [], trwa: false, zegar: null, licz: 0};
function ustawZakres() {
  const p = g.zakres === "przegladarka";
  $("dyski-btn").hidden = !p; $("szybko-btn").hidden = !(p && W_PROGRAMIE); pokazDyski();
  tytul(...(p ? ["🔭", "Przeglądarka"] : ["📚", "Biblioteka"]));
  document.title = (p ? "Przeglądarka" : "Biblioteka") + " — Katalogator";
  if (p) odswiezPrz();
}
function rysujPrz(s) {
  prz.foldery = s.foldery; prz.trwa = s.trwa;
  const sb = $("szybko-btn");   // ⚡ zawsze widoczny przycisk; w trakcie skanu pokazuje postęp
  sb.disabled = !!s.trwa || !s.foldery.length;
  sb.querySelector(".t").textContent = s.trwa ? ` ${s.zrobione && s.wszystkie ? Math.round(100 * s.zrobione / s.wszystkie) + "%" : "pracuję…"}` : " Dograj nowe";
  const sel = $("prz-zestaw"); sel.replaceChildren();
  for (const z of s.zestawy || []) {
    const o = document.createElement("option"); o.value = z.id;
    o.textContent = `📂 ${z.nazwa}` + (z.n ? ` (${z.n})` : ""); sel.append(o);
  }
  sel.value = s.aktywny; prz.aktywny = s.aktywny;
  prz.nazwa = ((s.zestawy || []).find(z => z.id === s.aktywny) || {}).nazwa || "";
  $("prz-z-usun").disabled = (s.zestawy || []).length < 2;
  const f = $("prz-foldery"); f.replaceChildren();
  for (const sc of s.foldery) {
    const c = document.createElement("span"); c.className = "prz-f"; c.title = sc;
    const n = document.createElement("span"); n.textContent = "\u200E📁 " + sc + "\u200E";
    const x = document.createElement("button"); x.textContent = "✕"; x.title = "Usuń z przeglądarki (pliki zostają na dysku)";
    x.onclick = async () => { rysujPrz(await post("/api/przegladarka/foldery", {foldery: prz.foldery.filter(y => y !== sc)})); g.punkty = null; start(); };
    c.append(n, x); f.append(c);
  }
  $("prz-skanuj").disabled = s.trwa || !s.foldery.length;
  $("prz-auto").checked = s.auto !== false;
  $("prz-auto").parentElement.title = "Przy starcie programu i potem co " + (s.co_godzin || 6) + " h wczytuję nowe i zmienione pliki (tylko odczyt)" +
    (s.ostatni_skan ? " · ostatnio: " + new Date(s.ostatni_skan * 1000).toLocaleString("pl-PL") : "");
  $("prz-przerwij").hidden = !s.trwa;
  const pasek = $("prz-pasek"); pasek.hidden = !s.trwa;
  if (s.trwa) {
    const u = s.wszystkie ? Math.min(1, s.zrobione / s.wszystkie) : null;
    pasek.firstChild.style.width = u === null ? "15%" : (u * 100).toFixed(1) + "%";
    $("prz-stan").textContent = [s.komunikat, s.etap, s.wszystkie ? `${s.zrobione.toLocaleString("pl-PL")} / ${s.wszystkie.toLocaleString("pl-PL")}`
      : s.zrobione ? s.zrobione.toLocaleString("pl-PL") + " plików" : "", s.eta ? `zostało ok. ${Math.ceil(s.eta / 60)} min` : "",
      s.czeka || ""].filter(Boolean).join(" · ");
  } else {
    $("prz-stan").textContent = s.blad ? "Błąd: " + s.blad : (s.komunikat || (s.foldery.length ? "Kliknij „Skanuj”, żeby wczytać zdjęcia." : ""));
  }
  const zn = $("dyski-stan");
  zn.hidden = !(s.trwa || s.blad || !s.foldery.length);
  zn.textContent = s.trwa ? (s.wszystkie ? Math.round(100 * Math.min(1, s.zrobione / s.wszystkie)) + "%" : "⟳") : s.blad ? "!" : "+";
  // 📚 uporządkowana biblioteka — w Przeglądarce od razu (pusta Przeglądarka: sama; inaczej jednym klikiem)
  const bib = $("prz-bib"); bib.hidden = !s.biblioteka;
  if (s.biblioteka) {
    bib.textContent = "📚 Dodaj bibliotekę"; bib.title = "Dodaj uporządkowaną bibliotekę do Przeglądarki: " + s.biblioteka;
    bib.onclick = () => dodajBiblioteke(s.biblioteka);
    if (!s.foldery.length && !s.trwa && !prz.bibAuto) { prz.bibAuto = true; dodajBiblioteke(s.biblioteka, true); return; }
  }
  if (!s.foldery.length && !naglowek.dyski) { naglowek.dyski = true; pokazDyski(); }  // nic nie dodano — od razu pokaż
  if (s.katalogator_pracuje && !s.trwa)  // ten sam dysk sieciowy — dwa zadania naraz idą wolniej
    $("prz-stan").textContent += " · Katalogator teraz porządkuje pliki — odświeżę się sam, gdy skończy";
}
async function dodajBiblioteke(sc, samo = false) {
  try {
    rysujPrz(await post("/api/przegladarka/foldery", {foldery: [...prz.foldery, sc]}));
    await post("/api/przegladarka/skanuj", {});
    toastG(samo ? `📚 Przeglądarka pokazuje Twoją bibliotekę (${sc}) — wczytuję zdjęcia…` : `📚 Dodano bibliotekę — wczytuję zdjęcia…`);
    odswiezPrz();
  } catch (e) { toastG(e.message); }
}
async function odswiezPrz() {
  try {
    const s = await api("/api/przegladarka");
    const bylo = prz.trwa; rysujPrz(s);
    if (s.trwa) {
      if (++prz.licz % 4 === 0) wczytajLata(true).catch(() => {});  // zdjęcia pojawiają się w trakcie skanu
      clearTimeout(prz.zegar); prz.zegar = setTimeout(odswiezPrz, 1000);
    } else if (bylo) { g.punkty = null; start(); if (s.komunikat) toastG((s.blad ? "⚠ " : "⚡ ") + (s.blad || s.komunikat)); }
    if (!s.trwa) pokazPoSkanie(s);
  } catch (e) { $("prz-stan").textContent = e.message; }
}
$("prz-skanuj").onclick = async () => {
  try { rysujPrz(await post("/api/przegladarka/skanuj")); odswiezPrz(); } catch (e) { $("prz-stan").textContent = e.message; }
};
$("szybko-btn").onclick = $("prz-szybko").onclick = async () => {   // ⚡ tylko foldery ze zmienioną datą
  try { rysujPrz(await post("/api/przegladarka/skanuj", {szybko: true})); odswiezPrz(); } catch (e) { $("prz-stan").textContent = e.message; }
};
$("prz-przerwij").onclick = () => post("/api/przegladarka/przerwij").catch(() => {});

// 🔔 Po dograniu: co wymaga Twojej uwagi (duplikaty, bez GPS, bez daty, nieczytelne, pliki poza biblioteką)
function pokazPoSkanie(s) {
  const po = s.po_skanie;
  let zamkniete = 0; try { zamkniete = +localStorage.getItem("kat_po_skanie") || 0; } catch (e) { /* bez pamięci */ }
  if (!po || !po.nowe || po.czas <= zamkniete) return;
  const k = po.kategorie || {}, poza = s.poza_biblioteka || 0;
  const wiersze = [];
  const pokaz = (kat, nazwa) => () => { zamknijPoSkanie(false); pokazWyniki({typ: "po-skanie", kat, nazwa}); };
  const lp = (n, a, b, c) => `${n} ${n === 1 ? a : (n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 10 || n % 100 >= 20)) ? b : c}`;
  wiersze.push(["🆕", `Dograno ${lp(po.nowe, "nowy plik", "nowe pliki", "nowych plików")}.`, [["Pokaż", pokaz("nowe", "🆕 Dograne")]]]);
  if (k.duplikaty) wiersze.push(["⚠", `${k.duplikaty} z nich wygląda na duplikat (ta sama wielkość i data zrobienia co wcześniejsze zdjęcie). ` +
    "Sprawdź i usuń zbędne — albo uruchom Duplikaty w Porządkowaniu.", [["Pokaż", pokaz("duplikaty", "⚠ Prawdopodobne duplikaty")]]]);
  if (k.bez_gps) wiersze.push(["📍", `${lp(k.bez_gps, "zdjęcie", "zdjęcia", "zdjęć")} bez lokalizacji GPS — program może zaproponować miejsce (ze śladów, osi czasu, sąsiednich zdjęć).`,
    [["Przypisz lokalizację", () => { zamknijPoSkanie(false); $("w-gps").click(); }], ["Pokaż", pokaz("bez_gps", "📍 Bez lokalizacji")]]]);
  if (k.bez_daty) wiersze.push(["📅", `${lp(k.bez_daty, "plik", "pliki", "plików")} bez daty zrobienia (użyto daty pliku — może być błędna). Ustaw datę w podglądzie.`,
    [["Pokaż", pokaz("bez_daty", "📅 Bez daty zrobienia")]]]);
  if (k.nieczytelne) wiersze.push(["❌", `${lp(k.nieczytelne, "plik", "pliki", "plików")} — nie da się odczytać (uszkodzone?). Sprawdź je lub usuń.`,
    [["Pokaż", pokaz("nieczytelne", "❌ Nie da się odczytać")]]]);
  if (poza) wiersze.push(["🗂", `${lp(poza, "plik leży", "pliki leżą", "plików leży")} poza Twoją biblioteką — uruchom Porządkowanie (Skan → Propozycja drzewa → Porządkowanie), żeby je tam przenieść.`, []]);
  const tlo = $("po-skanie") || document.body.appendChild(Object.assign(document.createElement("div"), {id: "po-skanie"}));
  tlo.className = "po-skanie"; tlo.replaceChildren();
  const h = document.createElement("div"); h.className = "po-gl";
  const t = document.createElement("b"); t.textContent = k.duplikaty || k.bez_gps || k.bez_daty || k.nieczytelne || poza ? "Dograno — coś wymaga Twojej uwagi" : "Dograno nowe pliki";
  const x = document.createElement("button"); x.className = "po-x"; x.textContent = "✕"; x.title = "Zamknij"; x.onclick = () => zamknijPoSkanie(true);
  h.append(t, x); tlo.append(h);
  for (const [ik, tekst, akcje] of wiersze) {
    const w = document.createElement("div"); w.className = "po-w";
    const o = document.createElement("span"); o.textContent = `${ik} ${tekst}`; w.append(o);
    for (const [nazwa, fn] of akcje) { const b = document.createElement("button"); b.className = "maly"; b.textContent = nazwa; b.onclick = fn; w.append(b); }
    tlo.append(w);
  }
  tlo.hidden = false; tlo._czas = po.czas;
}
function zamknijPoSkanie(zapamietaj) {
  const t = $("po-skanie"); if (!t) return;
  t.hidden = true;
  if (zapamietaj) try { localStorage.setItem("kat_po_skanie", String(t._czas || Date.now() / 1000)); } catch (e) { /* bez pamięci */ }
}
(() => {
  const css = document.createElement("style");
  css.textContent = `.po-skanie{position:fixed;right:16px;bottom:16px;z-index:55;width:min(460px,92vw);background:var(--panel);color:var(--fg,inherit);
    border:1px solid var(--akc);border-radius:14px;padding:12px 14px;box-shadow:0 10px 30px rgba(0,0,0,.35);font-size:13px}
.po-skanie[hidden]{display:none}.po-gl{display:flex;justify-content:space-between;align-items:center;margin-bottom:6px}
.po-x{border:0;background:transparent;color:var(--mut);font-size:16px;cursor:pointer}
.po-w{display:flex;flex-wrap:wrap;gap:6px;align-items:center;padding:5px 0;border-top:1px solid var(--lin)}.po-w span{flex:1 1 220px;line-height:1.4}`;
  document.head.append(css);
})();
async function zestaw(akcja, dane = {}) {  // przełączenie zestawu = nowa oś czasu, mapa i wyszukiwanie
  try { rysujPrz(await post("/api/przegladarka/zestaw", {akcja, ...dane})); }
  catch (e) { oknoInfo(e.message); return; }
  if (akcja === "nazwa") return;
  g.punkty = null; g.rok = null; g.obszar = null; g.zrodlo = {typ: "os"}; $("szukaj").value = "";
  if (g.widok === "kolekcje") g.widok = "os";
  start();
  if (akcja === "nowy") { $("wybierz").hidden = false; pokazWybor(null); }  // od razu dodaj pierwszy dysk
}
$("prz-zestaw").onchange = () => zestaw("wybierz", {id: +$("prz-zestaw").value});
$("prz-z-nowy").onclick = async () => {
  const n = await oknoWpisz("Nazwa nowego zestawu dysków (np. Rodzina, Praca, Stary laptop):"); if (n) zestaw("nowy", {nazwa: n});
};
$("prz-z-nazwa").onclick = async () => {
  const n = await oknoWpisz("Nowa nazwa zestawu:", prz.nazwa); if (n) zestaw("nazwa", {id: prz.aktywny, nazwa: n});
};
$("prz-z-usun").onclick = async () => {
  if (await oknoTak(`Usunąć zestaw „${prz.nazwa}”?\n\nDyski i zdjęcia zostają — znika tylko ta lista w Przeglądarce.`))
    zestaw("usun", {id: prz.aktywny});
};
$("prz-auto").onchange = () => post("/api/przegladarka/auto", {auto: $("prz-auto").checked}).then(rysujPrz).catch(() => {});
// wybór dysku / folderu
const wyb = {sciezka: null};
async function pokazWybor(sciezka) {
  wyb.sciezka = sciezka;
  const l = $("wyb-lista"); l.replaceChildren(); $("wyb-ok").disabled = !sciezka;
  $("wyb-sciezka").textContent = sciezka || "Dyski";
  $("wyb-gora").disabled = !sciezka;
  try {
    if (!sciezka) {
      const r = await api("/api/dyski");
      for (const d of r.dyski) {
        const b = document.createElement("button");
        b.textContent = `${d.siec ? "🌐" : "💽"} ${d.sciezka}${d.etykieta ? " — " + d.etykieta : ""}`;
        b.disabled = d.dostepny === false; b.onclick = () => pokazWybor(d.sciezka); l.append(b);
      }
    } else {
      const r = await api("/api/foldery", {sciezka});
      if (r.blad) l.textContent = r.blad;
      for (const f of r.foldery || []) {
        const b = document.createElement("button"); const p = f.sciezka || f;
        b.textContent = "📁 " + (f.nazwa || String(p).split(/[\\/]/).filter(Boolean).pop());
        b.onclick = () => pokazWybor(p); l.append(b);
      }
      if (!(r.foldery || []).length && !r.blad) l.innerHTML = '<div class="info" style="padding:10px">Brak podfolderów — możesz wybrać ten folder.</div>';
    }
  } catch (e) { l.textContent = e.message; }
}
$("prz-dodaj").onclick = () => { wyb.cb = null; $("wyb-tytul").textContent = "Dodaj dysk lub folder"; $("wybierz").hidden = false; pokazWybor(null); };
function wybierzFolder(tytul, cb) {  // to samo okno wyboru — np. folder dla 📦 eksportu
  wyb.cb = cb; $("wyb-tytul").textContent = tytul; $("wybierz").hidden = false; pokazWybor(null);
}
$("wyb-anuluj").addEventListener("click", () => { wyb.cb = null; });
$("wyb-anuluj").onclick = () => { $("wybierz").hidden = true; };
$("wyb-gora").onclick = () => {  // folder wyżej; z katalogu głównego dysku — lista dysków
  const s = (wyb.sciezka || "").replace(/[\\/]+$/, "");
  if (!s || /^[A-Za-z]:$/.test(s)) { pokazWybor(null); return; }
  const i = Math.max(s.lastIndexOf("\\"), s.lastIndexOf("/"));
  let nad = i < 0 ? null : i === 0 ? "/" : s.slice(0, i);
  if (nad && /^[A-Za-z]:$/.test(nad)) nad += "\\";
  if (nad && /^\\\\[^\\]*$/.test(nad)) nad = null;  // \\serwer — wracamy do dysków
  pokazWybor(nad);
};
$("wyb-ok").onclick = async () => {
  $("wybierz").hidden = true;
  if (wyb.cb) { const cb = wyb.cb; wyb.cb = null; $("wyb-tytul").textContent = "Dodaj dysk lub folder"; cb(wyb.sciezka); return; }
  try {
    rysujPrz(await post("/api/przegladarka/foldery", {foldery: [...prz.foldery, wyb.sciezka]}));
    $("prz-skanuj").click();  // od razu wczytaj
  } catch (e) { $("prz-stan").textContent = e.message; }
};

async function start() {
  try {
    await wczytajLata();
    if (g.widok === "mapa") await pokazMape();
    try { g.dzien = await api("/api/g/tego-dnia"); } catch (e) { g.dzien = null; }
    if (g.widok === "kolekcje") rysujKolekcje();
    if (!start.byl) {   // wejście z ekranu „Dziś” albo z pola poleceń: od razu to, o co chodziło
      start.byl = true; const md = P.get("dzien"), q = P.get("szukaj"), w = P.get("widok");
      if (md) { await pokazWyniki({typ: "dzien", md: /^\d\d-\d\d$/.test(md) ? md : mdDzis(), dni: 0}); const i = g.pliki.findIndex(p => p.id === +P.get("pokaz")); if (i >= 0) pokazPelny(g.pliki, i); return; }
      if (q) { $("szukaj").value = q; pokazWyniki({typ: "szukaj", q}); return; }
      if (P.get("nowe")) { pokazWyniki({typ: "po-skanie", kat: "nowe", nazwa: "Dograne"}); return; }
      if (["osoby", "mapa", "kolekcje", "foldery"].includes(w)) { widok(w); return; }
    }
    uklad();
  }
  catch (e) { if (e.message !== "Podaj PIN") $("siatka").innerHTML = `<div class="pusto">${e.message}</div>`; }
}
// 🌍 most do domu (adres *.ts.net): zamiast PIN-u telefonu — klucz mostu; link „…/#k=KLUCZ” loguje od razu
// (część po # nie trafia do serwera ani do historii adresów — po zalogowaniu znika też z paska)
if (/\.ts\.net$/i.test(location.hostname)) {
  const pin = $("pin"); pin.inputMode = "text"; pin.maxLength = 40; pin.placeholder = "Klucz mostu, np. k7pq2-9hm4x-…";
  pin.autocomplete = "off";
  $("login").querySelector(".info").textContent = "Podaj klucz mostu z Katalogatora w domu (⚙ Ustawienia → 🌍 Most do domu).";
}
(async () => {
  const k = new URLSearchParams(location.hash.slice(1)).get("k");
  if (k && !W_PROGRAMIE) {
    history.replaceState(null, "", location.pathname + location.search);
    try {
      const r = await fetch("/api/g/zaloguj", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({pin: k})});
      const j = await r.json();
      if (r.ok && j.t) { TOKEN = j.t; try { localStorage.setItem(KLUCZ, TOKEN); } catch (e) { /* prywatne okno */ } }
    } catch (e) { /* nie ma połączenia — pokaże się logowanie */ }
  }
  g.start = start();
})();
