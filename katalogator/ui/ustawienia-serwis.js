// 🧰 Ustawienia: „Czy wszystko działa”, wyszukiwarka, kopia do pliku, historia zmian, tryb prosty
"use strict";

async function rysujKontrole(od_razu) {
  const t = $("ust-dziala");
  if (!od_razu && t.dataset.jest) return;
  t.dataset.jest = 1; t.replaceChildren(el("div", {className: "info", textContent: "Sprawdzam dyski, telefon, kopię i miejsce…"}));
  try {
    const k = (await api("/api/diagnostyka")).kontrole, zle = k.filter(x => x.stan !== "ok").length;
    t.replaceChildren(sekcja(zle ? `Do sprawdzenia: ${zle}` : "Wszystko działa", ...k.sort((a, b) => ["blad", "uwaga", "ok"].indexOf(a.stan) - ["blad", "uwaga", "ok"].indexOf(b.stan)).map(x =>
      el("div", {className: "kontrola k-" + x.stan}, el("i", {title: {ok: "Działa", uwaga: "Uwaga", blad: "Problem"}[x.stan]}), el("span", {}, el("b", {textContent: x.nazwa}), " · " + x.opis), x.rada ? el("small", {textContent: x.rada}) : null)),
      wiersz(przyc("Sprawdź ponownie", () => rysujKontrole(true)))));
  } catch (e) { t.replaceChildren(el("div", {className: "zle", textContent: e.message})); }
}

// szukanie: sekcja zostaje, gdy pasuje jej tekst albo nagłówek grupy
const bezZnakow = s => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/ł/gi, "l").toLowerCase();
function szukajUstawien() {
  const q = bezZnakow($("ust-szukaj").value).split(/\s+/).filter(Boolean); let ile = 0;
  for (const g of document.querySelectorAll("#strona-ust .ust-grupa")) {
    const tytul = bezZnakow(g.querySelector("h2").textContent), s = [...g.querySelectorAll(".ust > section")]; let n = 0;
    for (const x of s) { const t = tytul + " " + bezZnakow(x.textContent + " " + [...x.querySelectorAll("[title],[placeholder]")].map(y => y.title + " " + (y.placeholder || "")).join(" ")); x.hidden = !q.every(w => t.includes(w)); n += !x.hidden; }
    g.hidden = q.length > 0 && !n; ile += n;
  }
  $("ust-brak").hidden = !q.length || ile > 0;
}
$("ust-szukaj").oninput = szukajUstawien;

function sekcjaPlikuUstawien() {
  const plik = el("input", {type: "file", accept: ".zip", hidden: true, id: "ust-przywroc-plik"});
  plik.onchange = () => { const f = plik.files[0]; plik.value = ""; if (!f) return; const r = new FileReader(); r.onload = async () => {
    if (!await oknoTak("Przywrócić ustawienia z pliku?\n\nObecne ustawienia trafią do osobnego folderu w danych programu. PIN i klucze tego komputera zostają. Program wczyta się od nowa.", {ok: "Przywróć"})) return;
    try { const w = await api("/api/kopia-ustawien", {przywroc: r.result}); for (const [k, v] of Object.entries(w.okno)) lsZapisz(k, v); location.reload(); } catch (e) { toast(e.message); } }; r.readAsDataURL(f); };
  return sekcja("🧳 Plik z ustawieniami", el("div", {className: "info", textContent: "Zapisz wszystkie ustawienia do jednego pliku, np. przed zmianą komputera. Są w nim też projekty, dyski Przeglądarki, oznaczenia szlaków i wycieczki. Nie ma PIN-u, haseł, kluczy ani zdjęć."}),
    wiersz(przyc("Zapisz do pliku", async () => { try {
      const okno = {}; try { for (let i = 0; i < localStorage.length; i++) { const k = localStorage.key(i), v = localStorage.getItem(k); if (v.length < 20000) okno[k] = v; } } catch (e) { /* bez pamięci */ }
      const w = await api("/api/kopia-ustawien", {okno}); el("a", {href: "data:application/zip;base64," + w.zip, download: `Katalogator-ustawienia-${new Date().toLocaleDateString("sv")}.zip`}).click(); } catch (e) { toast(e.message); } }, "glowny"),
      przyc("Przywróć z pliku…", () => plik.click()), plik));
}

async function sekcjaHistorii() {
  let h = []; try { h = (await api("/api/historia-ustawien")).historia; } catch (e) { /* bez historii */ }
  const w = x => el("div", {className: "brak-poz"}, el("span", {style: "flex:1"}, el("b", {textContent: x.zmiany.map(z => z.co).join(", ")}), el("small", {className: "info", textContent: `${dataCzas(x.czas)} · ${x.gdzie}`}),
    ...x.zmiany.map(z => el("small", {className: "info", textContent: `${z.bylo} → ${z.jest}`}))), przyc("Cofnij", async () => { try { await api("/api/historia-ustawien", {cofnij: x.id}); toast("Cofnięto zmianę."); stan = await api("/api/stan"); rysuj(); rysujStroneUstawien(); } catch (e) { toast(e.message); } }));
  return sekcja("🕘 Ostatnie zmiany ustawień", ...(h.length ? [...h.slice(0, 6).map(w), h.length > 6 ? el("details", {}, el("summary", {textContent: `Starsze (${h.length - 6})`}), ...h.slice(6).map(w)) : null] : [el("div", {className: "info", textContent: "Tu pojawią się zmiany, a każdą da się cofnąć."})]));
}

function ustawProsty(v) {
  document.documentElement.toggleAttribute("data-prosty", v); lsZapisz("kat_prosty", v ? "1" : "0");
  if (typeof szukajUstawien === "function" && ustOtwarte()) szukajUstawien();
}
if (lsCzytaj("kat_prosty", "0") === "1") document.documentElement.setAttribute("data-prosty", "");
