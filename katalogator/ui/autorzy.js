// 👤 Kto zrobił zdjęcie: inicjały na miniaturach, filtr jednej osoby, okno „Kto robił zdjęcia” i ręczne oznaczanie.
"use strict";
const aut = {
  osoby: [], bez: 0, propozycja: [],
  // stałe kolory w kolejności osób; każdy ma kontrast z białą literą co najmniej 4,5:1
  KOLORY: ["#1d5fd0", "#b3420f", "#0b7a4b", "#8a35b8", "#a81e5b", "#0a7285", "#7a5c00", "#5a4bc7", "#8c2f2f", "#3f6b12", "#37536e", "#6b4a3a"],
  kto: id => aut.osoby.find(o => o.id === id),
  kolor: id => aut.KOLORY[Math.max(0, aut.osoby.findIndex(o => o.id === id)) % aut.KOLORY.length],
  znaczek(id) {   // kółko z inicjałem na miniaturze
    const o = aut.kto(id); if (!o) return null;
    const s = dod.el("span", {className: "aut", textContent: o.skrot, title: "Zdjęcie: " + o.nazwa});
    s.style.setProperty("--os", aut.kolor(id)); s.dataset.aut = id; return s;
  },
  oznaczSiatke() {   // po wczytaniu osób: dopisz kółka do już narysowanych miniatur
    document.querySelectorAll("#siatka .k").forEach(k => {
      const p = g.pliki[+k.dataset.i], ob = k.querySelector(".ob"); if (!p || !ob || k.dataset.i === undefined) return;
      const s = ob.querySelector(".aut"); if (s) s.remove();
      const n = p.autor && aut.znaczek(p.autor); ob.classList.toggle("ma-aut", !!n); if (n) ob.append(n);
    });
  },
  async wczytaj() {
    let r; try { r = await api("/api/g/autorzy", W_PROGRAMIE ? {ustawienia: 1} : {}); } catch (e) { return; }
    aut.osoby = r.osoby || []; aut.bez = r.bez || 0; aut.propozycja = r.propozycja || []; aut.aparaty = r.aparaty || []; aut.trwa = r.trwa; aut.blad = r.blad;
    if (g.autor && g.autor !== "~" && !aut.kto(g.autor)) g.autor = "";
    aut.rysuj(); aut.oznaczSiatke();
    clearTimeout(aut.zegar);
    if (r.trwa) { aut.zegar = setTimeout(aut.wczytaj, 2500); }
    else if (aut.liczyl) { aut.liczyl = false; przeladujWidok(); if (r.blad) toastG("Nie oznaczono zdjęć: " + r.blad); else toastG("Zdjęcia oznaczone. Kliknij inicjał u góry, żeby zobaczyć jedną osobę."); }
  },
  rysuj() {
    const w = $("autorzy"), ile = n => n.toLocaleString("pl-PL"); w.replaceChildren();
    w.hidden = !aut.osoby.length && !W_PROGRAMIE;
    if (!aut.osoby.length) {
      if (W_PROGRAMIE) w.append(dod.el("button", {className: "aut-start", title: "Oznacz zdjęcia inicjałami osób, które je robiły", onclick: aut.okno}, "Kto robił?"));
    } else w.append(dod.el("button", {className: "aut-wsz" + (g.autor ? "" : " akt"), title: "Zdjęcia wszystkich osób", onclick: () => aut.pokaz("")}, "Wszyscy"));
    for (const o of aut.osoby) {
      const akt = g.autor === o.id, b = dod.el("button", {className: "aut-b" + (akt ? " akt" : ""), title: akt ? "Pokaż znowu wszystkie zdjęcia" : `Tylko zdjęcia: ${o.nazwa} (${ile(o.n)})`, onclick: () => aut.pokaz(akt ? "" : o.id)});
      const k = dod.el("i", {textContent: o.skrot}); k.style.setProperty("--os", aut.kolor(o.id));
      b.setAttribute("aria-pressed", String(akt)); b.setAttribute("aria-label", "Tylko zdjęcia: " + o.nazwa); b.append(k); if (akt) b.append(dod.el("span", {textContent: o.nazwa}), dod.el("em", {textContent: "✕"})); w.append(b);
    }
    if (aut.osoby.length) w.firstChild.setAttribute("aria-pressed", String(!g.autor));
    const s = $("filtr-autor"); s.replaceChildren(new Option("wszyscy", ""), ...aut.osoby.map(o => new Option(`${o.nazwa} (${ile(o.n)})`, o.id)), new Option(`nieoznaczone (${ile(aut.bez)})`, "~")); s.value = g.autor || "";
    $("filtr-autor-w").hidden = !aut.osoby.length; $("autorzy-ust").hidden = !W_PROGRAMIE;
    odswiezZnakFiltrow();
  },
  pokaz(id) { g.autor = id; aut.rysuj(); przeladujWidok(); },
  okno() {
    const lista = dod.el("div", {className: "aut-lista"}), zrodlo = aut.osoby.length ? aut.osoby : aut.propozycja;
    // jedno pytanie zamiast znacznika przy każdej osobie: łatwo było wskazać nie tę
    let glowny = null; const gl = dod.el("select", {id: "aut-gl"});
    const rysujGl = () => { const l = [...lista.children].filter(w => w.querySelector(".aut-n").value.trim());
      gl.replaceChildren(new Option("nikt (zostaw bez inicjału)", ""), ...l.map((w, i) => new Option(w.querySelector(".aut-n").value.trim(), String(i)))); gl.value = l.includes(glowny) ? String(l.indexOf(glowny)) : "";
      gl.onchange = () => { glowny = gl.value === "" ? null : l[+gl.value]; }; };
    const wiersz = (o = {}) => {
      const n = dod.el("input", {value: o.nazwa || "", placeholder: "Imię", maxLength: 40, className: "aut-n"}), f = dod.el("textarea", {value: (o.wzorce || []).join("\n"), rows: Math.max(1, (o.wzorce || []).length), placeholder: "np. \\homes\\ala\\", spellcheck: false, className: "aut-f"});
      n.setAttribute("aria-label", "Imię"); f.setAttribute("aria-label", "Foldery tej osoby");
      const tel = new Set(o.telefony || []), tl = dod.el("div", {className: "aut-tel"});
      const rysujTel = () => { const s = dod.el("select", {}, new Option("＋ telefon / aparat", ""), ...aut.aparaty.filter(([a]) => !tel.has(a)).map(([a, i]) => new Option(`${a} (${i.toLocaleString("pl-PL")})`, a)));
        s.setAttribute("aria-label", "Dodaj telefon tej osoby"); s.onchange = () => { if (s.value) { tel.add(s.value); rysujTel(); } };
        tl.replaceChildren(...[...tel].map(a => { const b = dod.el("button", {type: "button", textContent: a + " ✕", title: "To nie jest telefon tej osoby", onclick: () => { tel.delete(a); rysujTel(); }}); return b; }), s); };
      rysujTel();
      const w = dod.el("div", {className: "aut-w"}, n, f, przycisk("🗑", () => { if (glowny === w) glowny = null; w.remove(); rysujGl(); }, "Usuń osobę z listy (zdjęcia zostają)"), tl);
      w.dane = () => ({id: o.id || "", nazwa: n.value, wzorce: f.value.split("\n"), telefony: [...tel], domyslna: w === glowny}); if (o.domyslna) glowny = w; n.oninput = rysujGl; lista.append(w); rysujGl(); return n;
    };
    zrodlo.forEach(wiersz); if (!zrodlo.length) wiersz();
    const zapisz = przycisk("Zapisz i oznacz zdjęcia", async () => {
      try { await post("/api/autorzy", {osoby: [...lista.children].map(w => w.dane())}); t.zamknij(); toastG("Oznaczam zdjęcia. Potrwa to od kilku sekund do kilku minut, możesz dalej oglądać."); aut.liczyl = true; setTimeout(aut.wczytaj, 600); } catch (e) { toastG(e.message); }
    }, "", "akt");
    const t = dod.okno("Kto robił zdjęcia", true,
      dod.el("p", {textContent: "Wybierz telefony każdej osoby. Gdy dwie mają taki sam, program rozpoznaje je po folderze, z którego przyszło zdjęcie: wpisz fragment ścieżki kopii telefonu (każdy w osobnej linii)."}),
      lista, przycisk("＋ Dodaj osobę", () => wiersz().focus()),
      dod.el("label", {className: "aut-gl"}, dod.el("b", {textContent: "Kto robił zdjęcia wszystkimi pozostałymi aparatami i telefonami?"}), gl),
      dod.el("p", {className: "info", textContent: "Obrazki bez danych aparatu (np. z komunikatorów) i zdjęcia, których nie da się rozstrzygnąć, zostają bez inicjału. Pojedyncze poprawisz ręcznie: zaznacz je i kliknij 👤 Autor."}),
      dod.dol(przycisk("Anuluj", () => t.zamknij()), zapisz));
  },
  reczne() {
    const l = zaznaczone(); if (!l.length) return;
    if (!aut.osoby.length) return aut.okno();
    const daj = async id => {
      try { await post("/api/g/autor", {ids: l.map(p => p.id), autor: id}); l.forEach(p => { p.autor = id || null; }); aut.oznaczSiatke(); t.zamknij(); toastG(`${liczbaZdjec(l.length)}: ${id ? aut.kto(id).nazwa : "bez oznaczenia"}. Sprawdzam sąsiednie zdjęcia z tego wyjazdu…`); aut.liczyl = true; setTimeout(aut.wczytaj, 600); } catch (e) { toastG(e.message); }
    };
    const t = dod.okno("Kto zrobił zaznaczone zdjęcia?", false, dod.el("div", {className: "aut-wybor"}, ...aut.osoby.map(o => { const b = przycisk("", () => daj(o.id)), i = dod.el("i", {textContent: o.skrot}); i.style.setProperty("--os", aut.kolor(o.id)); b.append(i, o.nazwa); return b; }), przycisk("Nikt z listy", () => daj(""))),
      dod.dol(przycisk("Anuluj", () => t.zamknij())));
  },
};
document.addEventListener("click", e => {   // klik w kółko na miniaturze = tylko ta osoba
  const s = e.target.closest && e.target.closest(".k .aut"); if (!s || document.body.classList.contains("zaznaczanie") || matchMedia("(hover:none)").matches) return;
  e.stopPropagation(); e.preventDefault(); aut.pokaz(g.autor === s.dataset.aut ? "" : s.dataset.aut);
}, true);
$("filtr-autor").onchange = () => aut.pokaz($("filtr-autor").value);
$("autorzy-ust").onclick = () => { $("filtry-menu").hidden = true; aut.okno(); };
$("zz-autor").onclick = aut.reczne;
aut.wczytaj();
