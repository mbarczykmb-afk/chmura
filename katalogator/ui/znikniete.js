// 🔎 Zniknięte pliki: co było, a czego nie ma już na swoim miejscu. Najpierw to, czego nie widać nigdzie indziej.
"use strict";

const ZN_STANY = {
  bez: ["Nie ma nigdzie", "Zajrzyj do kosza na dysku sieciowym albo w telefonie. Kosz bywa opróżniany sam, więc nie zwlekaj."],
  kopia: ["Są w kopii zapasowej", "W bibliotece ich nie ma, ale kopia je zachowała."],
  niedostepne: ["Nie da się sprawdzić", "Dysk albo folder jest teraz niedostępny."],
  inne: ["Są w innym miejscu", "Ten sam plik jest w bibliotece gdzie indziej. Nic nie trzeba robić."],
};
async function oknoZniknietych() {
  const tlo = el("div", {className: "dlg-pyt"}), przed = document.activeElement, tresc = el("div", {className: "zn-tresc"}), dol = el("div", {className: "pyt-dol"});
  tlo.setAttribute("role", "dialog"); tlo.setAttribute("aria-modal", "true"); tlo.setAttribute("aria-label", "Zniknięte pliki");
  const zamknij = () => { document.removeEventListener("keydown", klaw, true); tlo.remove(); if (przed && przed.isConnected) przed.focus({preventScroll: true}); };
  const klaw = e => { if (e.key === "Escape") { e.preventDefault(); zamknij(); } e.stopPropagation(); };
  const guzik = (t, k, f) => el("button", {type: "button", className: k, textContent: t, on: {click: f}});
  const x = guzik("✕", "zn-x", zamknij); x.setAttribute("aria-label", "Zamknij");
  tlo.append(el("div", {className: "okno zn-okno"}, el("div", {className: "zn-gl"}, el("div", {className: "pyt-tekst", textContent: "Zniknięte pliki"}), x),
    el("p", {className: "zn-opis", textContent: "Zdjęcia i filmy, które program widział, a których nie ma już tam, gdzie były. Usunięte w programie są pomijane, ale przy „zauważone wcześniej” (przed wersją 1.78.2) mogą się tu jeszcze pojawić."}), tresc, dol));
  tlo.addEventListener("mousedown", e => { if (e.target === tlo) zamknij(); });
  document.addEventListener("keydown", klaw, true); document.body.append(tlo); x.focus();
  const liczba = n => n.toLocaleString("pl-PL");
  const rysuj = async odNowa => {
    let d; try { d = await api("/api/znikniete" + (odNowa ? "?od_nowa=1" : "")); } catch (e) { tresc.textContent = e.message; return; }
    if (!tlo.isConnected) return;
    if (d.licze) { tresc.replaceChildren(el("p", {className: "zn-opis", textContent: "Sprawdzam dyski i kopię. Przy dużej bibliotece trwa to do minuty."})); dol.replaceChildren(); setTimeout(() => rysuj(false), 1500); return; }
    if (d.blad) { tresc.textContent = "Nie udało się sprawdzić: " + d.blad; dol.replaceChildren(guzik("Sprawdź ponownie", "pyt-nie", () => rysuj(true))); return; }
    tresc.replaceChildren();
    for (const [s, [nazwa, opis]] of Object.entries(ZN_STANY)) {
      if (!d.liczby[s]) continue;
      const cz = el("details", {className: "zn-stan zn-" + s, open: s === "bez" || s === "kopia"}, el("summary", {}, el("b", {textContent: nazwa}), el("span", {textContent: liczba(d.liczby[s])})), el("p", {className: "zn-opis", textContent: opis}));
      for (const g of d.grupy.filter(g => g.stan === s)) {
        const kiedy = g.kiedy ? "zauważone " + new Date(g.kiedy * 1000).toLocaleDateString("pl-PL", {day: "numeric", month: "long", year: "numeric"}) : "zauważone wcześniej";
        const f = el("details", {className: "zn-folder"}, el("summary", {}, el("span", {className: "zn-sc", textContent: g.folder}), el("small", {textContent: `${liczba(g.n)} · ${kiedy}`})));
        f.addEventListener("toggle", () => { if (f.open && !f.querySelector("ul")) f.append(el("ul", {}, ...g.pliki.map(p => el("li", {}, el("b", {textContent: p.nazwa}), p.gdzie ? el("small", {textContent: "teraz: " + p.gdzie}) : "")),
          ...(g.n > g.pliki.length ? [el("li", {textContent: `i ${liczba(g.n - g.pliki.length)} więcej, pełna lista jest w pliku do Excela`})] : []))); });
        cz.append(f);
      }
      tresc.append(cz);
    }
    const razem = Object.values(d.liczby).reduce((a, b) => a + b, 0);
    if (!razem) tresc.append(el("p", {className: "zn-opis", textContent: "Nic nie zginęło. Wszystkie pliki są na swoich miejscach."}));
    if (d.wiecej) tresc.append(el("p", {className: "zn-opis", textContent: `Folderów jest więcej (${liczba(d.wiecej)}). Pełna lista jest w pliku do Excela.`}));
    dol.replaceChildren(guzik("Sprawdź ponownie", "pyt-nie", () => rysuj(true)));
    if (razem && !document.body.classList.contains("zdalnie")) dol.append(guzik("Zapisz listę do Excela", "pyt-nie", async () => { try { toast("Zapisano: " + (await api("/api/znikniete/zapisz", {})).plik); } catch (e) { toast(e.message); } }));
    if (d.nowe) dol.append(guzik("Sprawdzone, nie przypominaj", "pyt-ok", async () => { try { await api("/api/znikniete/przejrzane", {}); zamknij(); if (!$("strona-dzis").hidden) rysujSprawy(); } catch (e) { toast(e.message); } }));
  };
  rysuj(false);
}
