// Przeglądarka — dodatki: szybki przegląd, zapisane wyszukiwania, dokumenty, zjadacze miejsca, podsumowanie miesiąca,
// film ze zdjęć, zmniejszanie filmów. Korzysta z galeria.js ($, g, api, post, przycisk, pokazWyniki…).
"use strict";

const dod = {
  el(t, w = {}, ...d) { const e = Object.assign(document.createElement(t), w); e.append(...d.filter(x => x != null)); return e; },
  okno(tytul, szerokie, ...tresc) {
    const o = dod.el("div", {className: "okno" + (szerokie ? " szerokie" : "")}, dod.el("h2", {textContent: tytul}), ...tresc), t = dod.el("div", {className: "dlg dod-okno"}, o);
    const klaw = e => { if (e.key === "Escape" && !document.querySelector(".dlg-pyt")) { e.stopPropagation(); t.zamknij(); } };
    t.setAttribute("role", "dialog"); t.setAttribute("aria-modal", "true"); t.setAttribute("aria-label", tytul);
    t.zamknij = () => { document.removeEventListener("keydown", klaw, true); t.remove(); if (t.poZamknieciu) t.poZamknieciu(); };
    t.onmousedown = e => { if (e.target === t) t.zamknij(); };
    document.addEventListener("keydown", klaw, true); document.body.append(t); t.okno = o; return t;
  },
  dol: (...b) => dod.el("div", {className: "przyc"}, ...b),
  mies: m => `${MIESIACE[+m.slice(5) - 1]} ${m.slice(0, 4)}`,
};

// ---------- 🔎 albumy samouzupełniające się ----------
async function zapiszSzukanie(z) {
  const n = await oknoWpisz("Nazwa albumu:\n\nBędzie się uzupełniał sam: po każdym dograniu dojdą nowe zdjęcia pasujące do tego wyszukiwania.", z.opis || z.q); if (n === null) return;
  try { const w = await post("/api/g/szukanie/zapisz", {nazwa: n, q: z.q}); toastG(`Zapisano „${w.nazwa}”. Znajdziesz go w ⭐ Kolekcje.`); } catch (e) { toastG(e.message); }
}
function kafleDodatkow(r, kafel) {
  for (const s of r.szukania || []) {
    const k = kafel("🔎", s.nazwa, null, null, () => pokazWyniki({typ: "szukaj", q: s.q, opis: s.nazwa, zapisane: s.id}), "samo");
    k.querySelector(".m").textContent = "uzupełnia się sam";
    api("/api/g/szukaj", {q: s.q, ile: 1}).then(w => { k.querySelector(".m").textContent = `${liczbaZdjec(w.razem)} · uzupełnia się sam`;
      if (w.pliki[0]) { const im = new Image(); im.alt = ""; im.src = miniatura(w.pliki[0].id, false); k.querySelector(".ob").append(im); } }).catch(() => {});
  }
  const opis = (k, t) => { k.querySelector(".m").textContent = t; };
  opis(kafel("🧾", "Dokumenty", null, null, () => pokazWyniki({typ: "kolekcja", kol: "papiery", kat: "wszystkie", nazwa: "Dokumenty"})), "paragony, faktury, bilety");
  opis(kafel("🐘", "Zjadacze miejsca", null, null, () => pokazWyniki({typ: "kolekcja", kol: "najwieksze", kat: "", nazwa: "Zjadacze miejsca"})), "od największych plików");
  opis(kafel("📅", "Podsumowanie miesiąca", null, null, () => podsumowanieMiesiaca()), "liczby i najlepsze zdjęcia");
}
// pasek nad siatką dla dokumentów i największych plików
function filtrDodatkow(f, z, inf) {
  if (z.kol === "papiery") for (const k of z.kategorie || []) f.append(przycisk(k.nazwa, () => pokazWyniki({...z, kat: k.klucz, nazwa: k.nazwa}), "", k.klucz === z.kat ? "akt" : ""));
  else {
    for (const [k, n] of [["", "Wszystko"], ["filmy", "Filmy"], ["zdjecia", "Zdjęcia"]]) f.append(przycisk(n, () => pokazWyniki({...z, kat: k}), "", k === z.kat ? "akt" : ""));
    f.append(przycisk("Które foldery?", () => oknoZjadaczy()));
    if (MOZE_USUWAC) f.append(inf("Zaznacz filmy i kliknij 🗜 Zmniejsz albo usuń zbędne."));
  }
}
async function oknoZjadaczy() {
  const t = dod.okno("🐘 Co zajmuje miejsce", true, dod.el("div", {className: "info", textContent: "Liczę…"}));
  try {
    const d = await api("/api/g/zjadacze"), naj = d.foldery[0] ? d.foldery[0].bajty : 1, r = d.rodzaje, o = d.odzyskane;
    t.okno.lastChild.replaceWith(
      dod.el("div", {className: "dod-liczby"}, ...[["Zdjęcia", r.zdjecie], ["Filmy", r.film]].map(([n, x]) => dod.el("div", {}, dod.el("b", {textContent: x ? rozmiarTxt(x.bajty) : "0"}), n)),
        dod.el("div", {title: "Pliki usunięte na stałe z kosza programu i zmniejszone filmy"}, dod.el("b", {textContent: rozmiarTxt(Math.max(0, o.razem))}), o.od ? `odzyskane od ${new Date(o.od).toLocaleDateString("pl-PL")}` : "odzyskane miejsce")),
      dod.el("div", {className: "dod-foldery"}, ...d.foldery.map(x => { const b = dod.el("button", {title: x.f}, dod.el("span", {textContent: x.f.split(/[\\/]/).slice(-2).join(" / ")}), dod.el("em", {textContent: `${rozmiarTxt(x.bajty)} · ${x.n.toLocaleString("pl-PL")}`}));
        b.style.setProperty("--p", `${Math.max(2, x.bajty / naj * 100)}%`); b.onclick = () => { t.zamknij(); pokazFolder(x.f, false); }; return b; })),
      dod.dol(przycisk("Zamknij", t.zamknij, "", "akt")));
  } catch (e) { t.okno.lastChild.textContent = e.message; }
}

// ---------- 📅 podsumowanie miesiąca ----------
async function podsumowanieMiesiaca(m = "") {
  let d; try { d = await api("/api/g/podsumowanie", {m}); } catch (e) { toastG(e.message); return; }
  document.querySelectorAll(".dod-okno").forEach(x => x.zamknij());
  const przes = n => { const [r, x] = d.miesiac.split("-").map(Number), q = new Date(r, x - 1 + n, 1); podsumowanieMiesiaca(`${q.getFullYear()}-${String(q.getMonth() + 1).padStart(2, "0")}`); };
  const licz = (b, t) => dod.el("div", {}, dod.el("b", {textContent: b}), t), wszystkie = d.zdjecia + d.filmy, roz = d.rok_temu ? wszystkie - d.rok_temu : null;
  const t = dod.okno("📅 " + dod.mies(d.miesiac), true,
    wszystkie ? dod.el("div", {className: "dod-liczby"}, licz(d.zdjecia.toLocaleString("pl-PL"), "zdjęć"), licz(d.filmy.toLocaleString("pl-PL"), "filmów"), licz(d.dni, "dni ze zdjęciami"), d.km ? licz(d.km.toLocaleString("pl-PL") + " km", "pieszo") : null,
      d.odzyskane > 0 ? licz(rozmiarTxt(d.odzyskane), "odzyskanego miejsca") : null) : dod.el("div", {className: "info", textContent: "W tym miesiącu nie ma zdjęć."}),
    d.miejsca.length ? dod.el("p", {textContent: "Miejsca: " + d.miejsca.map(x => `${x.nazwa} (${x.n})`).join(", ")}) : null, d.wyprawy.length ? dod.el("p", {textContent: "Wyprawy: " + d.wyprawy.join(", ")}) : null,
    d.rekord ? dod.el("p", {textContent: `Najwięcej zdjęć: ${new Date(d.rekord.data + "T12:00").toLocaleDateString("pl-PL", {day: "numeric", month: "long"})}, ${liczbaZdjec(d.rekord.n)}.` + (roz ? ` Rok temu w tym miesiącu: ${d.rok_temu.toLocaleString("pl-PL")}.` : "")}) : null,
    dod.el("div", {className: "dod-zdj"}, ...d.wybrane.map((p, i) => { const b = dod.el("button", {title: p.nazwa, onclick: () => { t.zamknij(); pokazPelny(d.wybrane, i); }}), im = new Image(); im.alt = p.nazwa; im.loading = "lazy"; im.src = miniatura(p.id, true); b.append(im); return b; })),
    dod.dol(przycisk("‹ Wcześniejszy", () => przes(-1)), przycisk("Następny ›", () => przes(1)), dod.el("span", {style: "flex:1"}),
      wszystkie && MOZE_USUWAC ? przycisk("🎬 Film z tych zdjęć", () => { t.zamknij(); oknoFilmu(d.wybrane, dod.mies(d.miesiac)); }) : null, przycisk("Zamknij", () => t.zamknij(), "", "akt")));
}

// ---------- 👈👉 szybki przegląd: w lewo kosz, w prawo zostaje ----------
function szybkiPrzeglad() {
  const lista = (g.zazn.size ? zaznaczone() : g.pliki).slice(); if (!lista.length) { toastG("Najpierw wybierz miesiąc albo album ze zdjęciami."); return; }
  $("toast-g").hidden = true; const doKosza = new Set(); let i = 0, x0 = null, dx = 0, kroki = [];
  const licz = dod.el("b"), kosz = dod.el("span", {className: "info"}), scena = dod.el("div", {className: "przeg-scena"}), karta = dod.el("div", {className: "przeg-karta"}), znak = dod.el("div", {className: "przeg-znak"});
  const w = dod.el("div", {className: "przeg"}, dod.el("div", {className: "przeg-gora"}, licz, kosz, dod.el("span", {style: "flex:1"}), przycisk("↶ Cofnij", () => cofnij()), przycisk("Zakończ", () => koniec(), "", "akt")), scena,
    dod.el("div", {className: "przeg-dol"}, przycisk("🗑 Do kosza", () => decyzja(true), "Strzałka w lewo", "przeg-l"), przycisk("✓ Zostaw", () => decyzja(false), "Strzałka w prawo", "przeg-p")));
  w.setAttribute("role", "dialog"); w.setAttribute("aria-label", "Szybki przegląd"); karta.append(znak); scena.append(karta);
  const rusz = v => { dx = v; karta.style.transform = v ? `translateX(${v}px) rotate(${v / 30}deg)` : ""; znak.textContent = v < -30 ? "🗑 Kosz" : v > 30 ? "✓ Zostaje" : ""; znak.className = "przeg-znak " + (v < 0 ? "l" : "p"); };
  function pokaz() {
    if (i >= lista.length) return koniec();
    const p = lista[i]; karta.classList.remove("leci"); rusz(0); karta.querySelectorAll("img,video").forEach(x => x.remove());
    const m = p.rodzaj === "film" ? dod.el("video", {src: url("/api/g/film", {id: p.id}), controls: true, playsInline: true, preload: "metadata", poster: miniatura(p.id, true)}) : dod.el("img", {src: url("/api/g/podglad", {id: p.id}), alt: p.nazwa, draggable: false});
    karta.prepend(m); licz.textContent = `${i + 1} z ${lista.length}`; kosz.textContent = `do kosza: ${doKosza.size}`;
    if (lista[i + 1] && lista[i + 1].rodzaj === "zdjecie") new Image().src = url("/api/g/podglad", {id: lista[i + 1].id});
  }
  function decyzja(k) {
    if (i >= lista.length || karta.classList.contains("leci")) return; const p = lista[i]; if (k) doKosza.add(p); kroki.push(k); i++;
    karta.classList.add("leci"); rusz(k ? -innerWidth : innerWidth); setTimeout(pokaz, matchMedia("(prefers-reduced-motion:reduce)").matches ? 0 : 180);
  }
  function cofnij() { if (!kroki.length) return; i--; kroki.pop(); doKosza.delete(lista[i]); pokaz(); }
  const klaw = e => { if (document.querySelector(".dlg-pyt")) return; const a = {ArrowLeft: () => decyzja(true), Delete: () => decyzja(true), ArrowRight: () => decyzja(false), Backspace: cofnij, Escape: () => koniec()}[e.key]; e.stopPropagation(); if (a) { e.preventDefault(); a(); } };
  async function koniec() {
    const l = [...doKosza];
    if (l.length && !await oknoTak(`Przenieść ${liczbaZdjec(l.length)} do kosza programu?\n\nMożna to cofnąć. Na stałe usuwa się je dopiero w Sprzątaniu.`, {ok: "Do kosza", anuluj: "Nie usuwaj"})) l.length = 0;
    document.removeEventListener("keydown", klaw, true); w.remove(); if (l.length) usunPliki(l);
  }
  scena.onpointerdown = e => { if (e.target.tagName === "VIDEO") return; x0 = e.clientX; scena.setPointerCapture(e.pointerId); };
  scena.onpointermove = e => { if (x0 !== null) rusz(e.clientX - x0); };
  scena.onpointerup = scena.onpointercancel = e => { if (x0 === null) return; x0 = null; const prog = Math.min(120, innerWidth * .25); if (e.type === "pointerup" && Math.abs(dx) > prog) decyzja(dx < 0); else rusz(0); };
  document.addEventListener("keydown", klaw, true); document.body.append(w); pokaz();
}

// ---------- praca w tle: film i zmniejszanie ----------
async function sledzZadanie(t, gotowe) {
  const op = dod.el("div", {className: "info"}), pas = dod.el("progress", {max: 1, value: 0});
  t.okno.replaceChildren(t.okno.firstChild, op, pas, dod.dol(przycisk("Przerwij", () => post("/api/g/zadanie/przerwij").catch(() => {})), przycisk("Schowaj", () => t.zamknij(), "Praca trwa dalej, dam znać, gdy się skończy")));
  for (;;) {
    let z; try { z = await api("/api/g/zadanie"); } catch (e) { await new Promise(r => setTimeout(r, 3000)); continue; }
    op.textContent = z.opis; pas.value = z.postep; if (window.aktywnosc) z.trwa ? window.aktywnosc.ustaw("dodatki", {tytul: z.opis, zrobione: Math.round(z.postep * 100), wszystkie: 100}) : window.aktywnosc.usun("dodatki");
    if (!z.trwa) { t.zamknij(); if (z.blad) oknoInfo(z.blad); else gotowe(z.wynik); return; }
    await new Promise(r => setTimeout(r, 700));
  }
}

function oknoFilmu(lista, tytul = "") {
  const n = dod.el("input", {value: tytul, placeholder: "Np. Wakacje 2026", maxLength: 80}), s = dod.el("select", {}, ...[[2.5, "Szybko (2,5 s na zdjęcie)"], [4, "Spokojnie (4 s)"], [6, "Wolno (6 s)"]].map(([v, x]) => dod.el("option", {value: v, textContent: x, selected: v === 4})));
  const m = dod.el("input", {type: "file", accept: "audio/*,.mp3,.m4a,.wav,.ogg,.flac"}), stan = dod.el("div", {className: "info"}), start = przycisk("Zrób film", async () => {
    start.disabled = true; let muzyka = "";
    try {
      if (m.files[0]) { stan.textContent = "Przesyłam muzykę…"; const r = await fetch(url("/api/g/film-muzyka", {nazwa: m.files[0].name}), {method: "POST", headers: {"X-Token": TOKEN, "Content-Type": "application/octet-stream"}, body: m.files[0]}), j = await r.json(); if (!r.ok) throw new Error(j.blad); muzyka = j.klucz; }
      await post("/api/g/film-ze-zdjec", {ids: lista.map(p => p.id), tytul: n.value, sekundy: +s.value, muzyka});
      sledzZadanie(t, w => { const o = dod.okno("🎬 Film gotowy", true, dod.el("video", {src: url("/api/g/film-gotowy", {k: w.klucz}) + "#t=1.5", controls: true, playsInline: true, className: "dod-film"}),
        dod.el("div", {className: "info", textContent: `${w.plik} · ${rozmiarTxt(w.bajty)} · zapisany w: ${w.folder}`}), dod.dol(dod.el("a", {href: url("/api/g/film-gotowy", {k: w.klucz}), download: w.plik, textContent: "⬇ Pobierz", className: "dod-guzik"}), przycisk("Zamknij", () => o.zamknij(), "", "akt"))); });
    } catch (e) { stan.textContent = e.message; start.disabled = false; }
  }, "", "akt");
  const t = dod.okno("🎬 Film ze zdjęć", false, dod.el("div", {className: "info", textContent: `${liczbaZdjec(lista.length)}, w kolejności dat, z płynnymi przejściami, w jakości Full HD.`}), dod.el("label", {}, "Tytuł (nazwa pliku)", n), dod.el("label", {}, "Tempo", s),
    dod.el("label", {}, "Muzyka z Twojego pliku (niekoniecznie)", m), stan, dod.dol(przycisk("Anuluj", () => t.zamknij()), start));
}

const JAKOSCI_FILMU = [["wysoka", "Bardzo dobra (do Full HD)"], ["srednia", "Dobra (do 720p)"], ["mala", "Mała (do wysłania, 480p)"]];
function oknoZmniejszania(lista) {
  const filmyL = lista.filter(p => p.rodzaj === "film"), j = dod.el("select", {}, ...JAKOSCI_FILMU.map(([v, n]) => dod.el("option", {value: v, textContent: n}))), podg = dod.el("div", {className: "dod-dwa"}), stan = dod.el("div", {className: "info"});
  let nr = 0;
  const probka = async () => {
    const k = ++nr, p = filmyL[0]; podg.replaceChildren(); stan.textContent = "Przygotowuję próbkę ze środka filmu…";
    try {
      const w = await post("/api/g/film-probka", {id: p.id, jakosc: j.value}); if (k !== nr) return;
      const v = (jak, opis) => dod.el("figure", {}, dod.el("video", {src: url("/api/g/film-probka", {id: p.id, j: jak}), loop: true, muted: true, autoplay: true, playsInline: true}), dod.el("figcaption", {textContent: opis}));
      podg.append(v("oryginal", `Teraz: ${rozmiarTxt(w.rozmiar)}, ${w.szer}×${w.wys}`), v(j.value, `Po zmniejszeniu: około ${rozmiarTxt(w.szacunek)}`));
      const [a, b] = podg.querySelectorAll("video"); a.ontimeupdate = () => { if (Math.abs(a.currentTime - b.currentTime) > .25) b.currentTime = a.currentTime; };
      stan.textContent = w.szacunek < w.rozmiar * .9 ? `Zyskasz około ${rozmiarTxt(w.rozmiar - w.szacunek)}` + (filmyL.length > 1 ? " na pierwszym filmie." : ".") : "Ten film jest już dobrze skompresowany, w tej jakości nic nie zyskasz.";
    } catch (e) { if (k === nr) stan.textContent = e.message; }
  };
  j.onchange = probka;
  const t = dod.okno("🗜 Zmniejsz filmy", true, dod.el("label", {}, "Jakość", j), podg, stan,
    dod.el("div", {className: "info", textContent: "Nowa wersja zastąpi film dopiero po sprawdzeniu, że jest cała. Oryginał trafi do kosza programu, więc można to cofnąć. Miejsce zwolni się po opróżnieniu kosza."}),
    dod.dol(przycisk("Anuluj", () => t.zamknij()), przycisk(filmyL.length > 1 ? `Zmniejsz filmy (${filmyL.length})` : "Zmniejsz film", async () => {
      try { await post("/api/g/film-zmniejsz", {ids: filmyL.map(p => p.id), jakosc: j.value}); } catch (e) { stan.textContent = e.message; return; }
      nr++; sledzZadanie(t, w => {
        koniecZazn(); wczytajPliki().catch(() => {});
        toastG((w.zrobione ? `🗜 Zmniejszono filmy: ${w.zrobione}. Było ${rozmiarTxt(w.przed)}, jest ${rozmiarTxt(w.po)}.` : "Nic nie zmniejszono.") + (w.pominiete.length ? ` Pominięte: ${w.pominiete.length} (${w.pominiete[0]})` : ""),
          w.zrobione ? async () => { try { const c = await post("/api/g/film-zmniejsz/cofnij", {filmy: w.cofnij}); toastG(`Przywrócono oryginały: ${c.przywrocone}.`); } catch (e) { toastG(e.message); } wczytajPliki().catch(() => {}); } : null);
      });
    }, "", "akt")));
  probka();
}
$("zz-film").onclick = () => oknoFilmu([...zaznaczone()].sort((a, b) => String(a.data).localeCompare(String(b.data))));
$("zz-zmniejsz").onclick = () => oknoZmniejszania(zaznaczone());
$("menu-przeglad").hidden = !MOZE_USUWAC;
$("menu-przeglad").onclick = szybkiPrzeglad; $("menu-podsum").onclick = () => podsumowanieMiesiaca();
