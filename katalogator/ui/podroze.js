// ✈ Podróże — dziennik wypraw jako część Katalogatora: aplikacja (ui/podroze/) jest serwowana przez serwer programu pod /podroze/
// i pokazywana w ramce. Dane podróży leżą w folderze danych programu; tu: import z dotychczasowego folderu projektu, foldery
// ze zdjęciami i przekazywanie motywu do aplikacji.
"use strict";

const pod = {d: null, zaladowana: false, odpytuje: null};

// Motyw Katalogatora → aplikacja w ramce (katalogator-motyw.js): zmienne --kat-* i atrybut data-katalogator-motyw.
function motywPodrozy() {
  const cs = getComputedStyle(document.documentElement), v = n => cs.getPropertyValue(n).trim();
  return {typ: "katalogator-motyw", motyw: cs.colorScheme.includes("dark") ? "dark" : "light",
          kolory: {"--kat-bg": v("--bg"), "--kat-panel": v("--panel"), "--kat-fg": v("--fg"), "--kat-mut": v("--mut"),
                   "--kat-lin": v("--lin"), "--kat-akc": v("--akc"), "--kat-akc-fg": v("--akc-fg"), "--kat-menu": v("--menu"), "--kat-menu-lin": v("--menu-lin")}};
}
function wyslijMotywPodrozy() {
  const r = $("podroze-ramka");
  if (pod.zaladowana && r.contentWindow) r.contentWindow.postMessage(motywPodrozy(), location.origin);
  for (const x of ramkiWysp()) if (x.src && x.contentWindow) x.contentWindow.postMessage(motywPodrozy(), location.origin);
}
// 🌴 Moja Madera / Moja Majorka: osobna strona dla każdej wyspy, zostaje załadowana między zakładkami
const ramkiWysp = () => [...document.querySelectorAll("#wyspa-nakladka iframe")];
function otworzWyspe(w) {
  $("pomoc-menu").hidden = true; zamknijUstawienia(); zamknijPodroze(); zamknijDzis();
  if (!$("galeria-nakladka").hidden) { zamknijGalerie(); trybGalerii = false; }
  for (const r of ramkiWysp()) {
    r.hidden = r.dataset.w !== w; if (r.hidden) continue;
    if (!r.src) r.src = `/ui/${w === "trasy" ? "trasy/index.html?" : `wyspa/index.html?w=${w}&`}t=${encodeURIComponent(TOKEN)}`; else r.contentWindow.postMessage("wyspa-pokazana", location.origin);
  }
  window.scrollTo(0, 0); wysokoscNaglowka();
  $("wyspa-nakladka").hidden = false; trybWyspa = w; oznaczTryby();
}
window.addEventListener("message", e => {
  if (e.origin !== location.origin || !e.data || e.data.typ !== "katalogator-gotowe") return;
  const r = ramkiWysp().find(x => x.contentWindow === e.source); if (r) r.contentWindow.postMessage(motywPodrozy(), location.origin);
});
window.addEventListener("message", e => {   // aplikacja prosi o motyw po załadowaniu
  if (e.origin === location.origin && e.source === $("podroze-ramka").contentWindow && e.data && e.data.typ === "katalogator-gotowe") {
    wyslijMotywPodrozy();
  }
});
new MutationObserver(wyslijMotywPodrozy).observe(document.documentElement, {attributes: true, attributeFilter: ["data-theme", "style"]});
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", wyslijMotywPodrozy);

const adresPodrozy = () => `/podroze/?t=${encodeURIComponent(TOKEN)}`;

// na pasku krótko (ile wypraw, kiedy sprawdzono); szczegóły są w ⚙ Dane i zdjęcia → Ostatnie sprawdzenie
const ileWypraw = n => `${n} ${n === 1 ? "wyprawa" : n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 12 || n % 100 > 14) ? "wyprawy" : "wypraw"}`;
function kiedyKrotko(t) {
  const d = new Date(t * 1000), dni = Math.round((new Date().setHours(0, 0, 0, 0) - new Date(d).setHours(0, 0, 0, 0)) / 864e5), g = d.toLocaleTimeString("pl-PL", {hour: "2-digit", minute: "2-digit"});
  return dni === 0 ? `dziś o ${g}` : dni === 1 ? `wczoraj o ${g}` : d.toLocaleDateString("pl-PL", {day: "numeric", month: "long"});
}
function opisSamo(d) {
  const s = d.samo || {}, p = (d.slady || {}).pobieranie || {};
  if (s.trwa) return "szukam nowych…";
  if (p.trwa) return p.wszystkie ? `pobieram trasy: ${p.zrobione} z ${p.wszystkie}` : "pobieram trasy…";
  if (s.dopisano) return `dopisano nowe: ${s.dopisano}`;
  return s.czas ? `sprawdzono ${kiedyKrotko(s.czas)}` : "";
}
const okresKrotko = t => t.replace(/(\d{4})-(\d\d)-(\d\d)–(\d{4})-(\d\d)-(\d\d)$/, (_, r, m, a, r2, m2, b) => r + m + a === r2 + m2 + b ? `${+a}.${m}.${r}` : r === r2 && m === m2 ? `${+a}–${+b}.${m}.${r}` : `${+a}.${m}.${r} – ${+b}.${m2}.${r2}`);
async function polaczStrave() {
  try { await api("/api/podroze", {slady: {akcja: "polacz-strava", port: +location.port}}); toast("Otwieram Stravę w przeglądarce. Zaloguj się i kliknij „Autoryzuj”, reszta zrobi się sama."); }
  catch (e) { toast(e.message); await odswiezPodroze().catch(() => {}); pokazKonfiguracjePodrozy(); }
}
function rysujProblem(d) {   // Strava odrzuciła klucz: jedyna rzecz, która wymaga ruchu
  const b = $("podroze-problem"), sl = d && d.slady || {}, p = sl.pobieranie || {};
  b.hidden = !(p.problem === "strava" && !p.trwa); b.title = p.komunikat || p.blad || ""; b.onclick = polaczStrave;
}
function sekcjaSprawdzenia(d) {
  const s = d.samo || {}, sl = d.slady || {}, k = sl.klucze || {}, p = sl.pobieranie || {}, w = [];
  if (!s.czas) return w;
  const dl = el("dl", {className: "pod-spr"}), poz = (a, b) => dl.append(el("dt", {textContent: a}), el("dd", {}, ...[b].flat()));
  poz("Kiedy", dataCzas(s.czas) + (s.dopisano ? `, dopisano nowe: ${s.dopisano}` : ", nic nowego"));
  if (s.bledy && s.bledy.length) poz("Błąd", s.bledy.join("; "));
  if (s.zauwazone && s.zauwazone.length) poz("Ostatnie wyjazdy", s.zauwazone.map(x => el("div", {textContent: okresKrotko(x)})));
  poz("Zdjęcia z położeniem", s.ostatnie_zdjecie ? "najnowsze z " + new Date(s.ostatnie_zdjecie).toLocaleDateString("pl-PL", {day: "numeric", month: "long", year: "numeric"}) : "brak");
  const f = d.zdjecia_wypraw;
  if (f) poz("Zdjęcia w wyprawach", [`${f.zdjec.toLocaleString("pl-PL")} w ${f.ze_zdjeciami} wyprawach` + (f.bez_pliku ? `. Bez pliku: ${f.bez_pliku.toLocaleString("pl-PL")} (wyprawy: ${f.wyprawy_z_brakami})` : ", wszystkie pliki są na miejscu"),
    ...f.najwiecej.map(x => el("div", {className: "info", textContent: `${x.tytul}: brak ${x.brak}, jest ${x.jest}` + (x.gdzie ? `. Ostatnio w: ${x.gdzie}` : "")}))]);
  poz("Oś czasu Google", s.plik ? "jest" : "brak pliku");
  poz("Trasy GPS", !k.strava && !k.intervals ? "brak połączenia ze Stravą i Intervals.icu" : `${sl.ze_sladem || 0}` + (p.blad || p.problem ? `. ${p.blad || p.komunikat}` : ""));
  w.push(el("h4", {textContent: "Ostatnie sprawdzenie", style: "margin:10px 0 0"}), dl); return w;
}
// ile wypraw i kiedy sprawdzono: jedna linijka w nagłówku samych Podróży, zamiast drugiego paska nad nimi
function opiszPodroze() {
  const d = pod.d, r = $("podroze-ramka"); if (!d || !r.contentWindow || !r.src) return;
  r.contentWindow.postMessage({typ: "podroze-opis", tekst: d.wyprawy ? [ileWypraw(d.wyprawy), opisSamo(d)].filter(Boolean).join(", ") : ""}, location.origin);
}
function pokazRamkePodrozy() {
  const r = $("podroze-ramka");
  $("podroze-konfig").hidden = true; r.hidden = false;
  if (!pod.zaladowana) { r.src = adresPodrozy(); pod.zaladowana = true; }   // aplikacja zostaje załadowana między zakładkami
  const d = pod.d;
  $("podroze-wroc").hidden = true; rysujProblem(d); $("podroze-opis").textContent = "Strava odrzuciła połączenie, nowe trasy nie trafią do wypraw."; $("podroze-pasek").hidden = $("podroze-problem").hidden;
  opiszPodroze();
  if (d && (d.samo && d.samo.trwa || d.slady && d.slady.pobieranie && d.slady.pobieranie.trwa)) setTimeout(() => { if (!$("podroze-nakladka").hidden) odswiezPodroze().then(() => { pokazRamkePodrozy(); }).catch(() => {}); }, 4000);
}
function pokazKonfiguracjePodrozy() {
  $("podroze-ramka").hidden = true; $("podroze-konfig").hidden = false;
  $("podroze-opis").textContent = "Dane i zdjęcia podróży"; $("podroze-problem").hidden = true; $("podroze-pasek").hidden = false; $("podroze-wroc").hidden = !(pod.d && pod.d.ma_dane);
  const t = $("podroze-konfig-tresc"); t.replaceChildren();
  t.append(sekcjaPodrozy(pod.d, async () => { await odswiezPodroze(); pokazKonfiguracjePodrozy(); }));
}
async function odswiezPodroze() { pod.d = await api("/api/podroze"); return pod.d; }

async function otworzPodroze() {
  $("pomoc-menu").hidden = true;
  zamknijUstawienia(); zamknijWyspe(); zamknijDzis();
  if (!$("galeria-nakladka").hidden) { zamknijGalerie(); trybGalerii = false; }
  window.scrollTo(0, 0); wysokoscNaglowka();
  $("podroze-nakladka").hidden = false; trybPodroze = true; oznaczTryby();
  try { await odswiezPodroze(); } catch (e) { toast(e.message); return; }
  if (pod.d.ma_dane && !pod.d.import.trwa) pokazRamkePodrozy(); else pokazKonfiguracjePodrozy();
}

// 🧩 Brakujące wyprawy: program szuka ich w zdjęciach z lokalizacją, śladach GPS i pliku osi czasu, a Ty wybierasz, które dodać.
window.addEventListener("message", e => {
  if (e.origin !== location.origin || e.source !== $("podroze-ramka").contentWindow || !e.data) return;
  if (e.data.typ === "podroze-liczba" && pod.d && pod.d.wyprawy !== +e.data.n) { pod.d.wyprawy = +e.data.n; odswiezPodroze().then(() => { if (!$("podroze-ramka").hidden) pokazRamkePodrozy(); }).catch(() => {}); }   // aplikacja wczytała nowsze dane
  if (e.data.typ === "podroze-gotowe") { opiszPodroze(); pod.gotowa = true; if (pod.poWczytaniu) { $("podroze-ramka").contentWindow.postMessage(pod.poWczytaniu, location.origin); pod.poWczytaniu = null; } }
  if (e.data.typ === "podroze-menu") { if (e.data.co === "dane") odswiezPodroze().catch(x => toast(x.message)).then(pokazKonfiguracjePodrozy); if (e.data.co === "okno") window.open(adresPodrozy(), "_blank"); if (e.data.co === "od-nowa") $("podroze-ramka").src = adresPodrozy(); }
  if (e.data.typ === "podroze-brakujace") brakujaceWyprawy();
  if (e.data.typ === "podroze-film") filmWyprawy(e.data);
  if (e.data.typ === "podroze-film-przerwij") api("/api/g/zadanie/przerwij", {}).catch(() => {});
  if (e.data.typ === "podroze-kopiuj") { toast("Przygotowuję zdjęcia…"); api("/api/g/do-schowka?z=przegladarka", {ids: e.data.ids}).then(w => toast(`Skopiowano zdjęcia: ${w.n}. Wklej je Ctrl+V w rozmowie albo wiadomości e-mail.`), x => toast(x.message)); }
  if (e.data.typ === "podroze-slady") pobierzSladyWypraw();
  if (e.data.typ === "podroze-plik" && e.data.plik instanceof Blob) wyslijOsCzasu(e.data.plik);
  if (e.data.typ === "podroze-usun") oknoTak(`Usunąć wyprawę „${e.data.tytul}”?\n\nZdjęcia i ślady GPS zostają. Automat nie doda jej drugi raz.`, {ok: "Usuń"}).then(async t => { if (!t) return;
    try { pod.d = await api("/api/podroze", {akcja: "usun-wyprawe", id: e.data.id}); pod.zaladowana = false; pokazRamkePodrozy(); toast("Usunięto wyprawę."); } catch (x) { toast(x.message); } });
  if (e.data.typ === "podroze-nazwa") api("/api/podroze", {akcja: "nazwa-wyprawy", id: e.data.id, tytul: e.data.tytul}).then(() => toast("Zapisano nazwę."), x => toast(x.message));
  if (e.data.typ === "podroze-dziennik") api("/api/podroze", {dziennik: e.data.dziennik}).then(() => toast("Zapisano dziennik."), x => toast(x.message));
  if (e.data.typ === "podroze-koszty") api("/api/podroze", {koszty: e.data.koszty}).catch(x => toast(x.message));
});
// 🎬 film z wyprawy: okno jest w Podróżach, a zlecenie i postęp idą stąd
async function filmWyprawy(d) {
  const powiedz = x => $("podroze-ramka").contentWindow.postMessage({typ: "podroze-film-stan", ...x}, location.origin), t = `t=${encodeURIComponent(TOKEN)}`;
  try {
    let muzyka = "";
    if (d.muzyka instanceof Blob) { powiedz({opis: "Przesyłam muzykę"}); const r = await fetch(`/api/g/film-muzyka?nazwa=${encodeURIComponent(d.muzyka.name || "")}&${t}`, {method: "POST", headers: {"X-Token": TOKEN, "Content-Type": "application/octet-stream"}, body: d.muzyka}), j = await r.json(); if (!r.ok) throw new Error(j.blad); muzyka = j.klucz; }
    await api("/api/podroze", {akcja: "film", id: d.id, sekundy: d.sekundy, muzyka, zdjecia: d.zdjecia || null});
    for (;;) {
      const z = await api("/api/g/zadanie"); if (z.trwa) powiedz({opis: "Robię film", postep: z.postep});
      else { if (z.blad) throw new Error(z.blad); const w = z.wynik; powiedz({gotowy: `/api/g/film-gotowy?k=${w.klucz}&${t}`, plik: w.plik, folder: w.folder, bajty: w.bajty}); if (!trybPodroze) toast(`Film gotowy: ${w.plik}`); return; }
      await new Promise(ok => setTimeout(ok, 700));
    }
  } catch (x) { powiedz({blad: x.message}); }
}
// 🥾 „Pobierz ślady GPS” na mapie wyprawy
async function pobierzSladyWypraw() {
  try {
    await odswiezPodroze(); const k = (pod.d.slady || {}).klucze || {};
    if (!k.strava && !k.intervals) {
      if (await oknoTak("Ślady pobieram ze Stravy albo Intervals.icu, ale na tym komputerze nie ma jeszcze zapisanych kluczy.\n\nOtworzyć ustawienia śladów?", {ok: "Otwórz"})) { pokazKonfiguracjePodrozy(); const h = [...document.querySelectorAll("#podroze-konfig h4")].find(x => /Ślady GPS/.test(x.textContent)); if (h) h.scrollIntoView(); }
      return;
    }
    if (pod.d.slady.pobieranie.problem === "strava" && !pod.d.slady.pobieranie.trwa) {   // klucz odrzucony: bez zalogowania nic się nie pobierze
      if (await oknoTak("Strava odrzuciła zapisany klucz, dlatego nie ma tras.\n\nZaloguj się w Stravie, a program zapisze nowy klucz i sam pobierze trasy.", {ok: "Połącz ze Stravą"})) polaczStrave();
      return;
    }
    if (!pod.d.slady.pobieranie.trwa) pod.d = await api("/api/podroze", {slady: {akcja: "pobierz"}});
    toast("Pobieram ślady GPS…");
    for (;;) {
      await new Promise(r => setTimeout(r, 2500)); await odswiezPodroze(); const p = pod.d.slady.pobieranie;
      if (p.trwa) { toast(`${p.komunikat} (${p.zrobione} z ${p.wszystkie})`); continue; }
      $("podroze-ramka").contentWindow.postMessage({typ: "podroze-slady-gotowe"}, location.origin);
      if (p.blad) await oknoInfo(p.blad); else toast(p.komunikat);
      return;
    }
  } catch (e) { toast(e.message); }
}
// 🕒 Plik osi czasu wybrany w oknie: zostaje w danych programu, a nowe wyprawy dopisują się same.
async function wyslijOsCzasu(plik) {
  toast("Czytam oś czasu. Duży plik może potrwać minutę…");
  try {
    const r = await fetch("/api/os-czasu", {method: "POST", headers: {"X-Token": TOKEN}, body: plik}), w = await r.json();
    if (!r.ok || w.blad) throw new Error(w.blad || r.statusText);
    await odswiezPodroze(); if (w.dodano) pod.zaladowana = false;
    if (pod.d.ma_dane && !$("podroze-nakladka").hidden) pokazRamkePodrozy();
    await oknoInfo(w.dodano ? `Dopisano wyprawy: ${w.dodano}.\n\n${w.tytuly.join("\n")}\n\n${w.uwagi.join("\n")}` : `W tym pliku nie ma nowych, zakończonych wypraw.\n\n${w.uwagi.join("\n")}`);
    return w;
  } catch (e) { await oknoInfo("Nie udało się wczytać osi czasu.\n\n" + e.message); return null; }
}
function wybierzOsCzasu(po) {
  const i = el("input", {type: "file", accept: ".json,.zip"}); i.onchange = async () => { if (i.files[0]) { const w = await wyslijOsCzasu(i.files[0]); if (po) po(w); } }; i.click();
}
async function brakujaceWyprawy() {
  if (document.getElementById("brak-okno")) return;
  const okno = el("dialog", {id: "brak-okno", className: "okno-brak"}), lista = el("div"), plik = el("input", {type: "text", placeholder: "C:\\…\\Timeline.json (opcjonalnie)", id: "brak-plik"});
  const zamknij = () => { okno.close(); okno.remove(); }, dodaj = przyc("Dodaj zaznaczone", async () => {
    dodaj.disabled = true; const id = [...lista.querySelectorAll("input:checked")].map(x => x.value);
    try { const w = await api("/api/podroze", {akcja: "dodaj-wyprawy", id}); pod.d = w; pod.zaladowana = false; zamknij(); toast(`Dodano wyprawy: ${w.dodano}.`); pokazRamkePodrozy(); } catch (e) { toast(e.message); dodaj.disabled = false; }
  }, "glowny");
  dodaj.hidden = true;
  const szukaj = async () => {
    lista.replaceChildren(el("div", {className: "info", textContent: "⏳ Przeglądam zdjęcia i ślady…"})); dodaj.hidden = true;
    try {
      const w = await api("/api/podroze", {akcja: "brakujace", plik: plik.value.trim()});
      const poz = (b, zazn) => el("label", {className: "brak-poz"}, el("input", {type: "checkbox", value: b.id, checked: zazn}), el("span", {}, el("b", {textContent: `${b.ikona} ${b.tytul}`}),
        el("small", {className: "info", textContent: `${b.od} – ${b.do} · ${b.dni === 1 ? "1 dzień" : b.dni + " dni"} · ${b.zrodlo === "zdjecia" ? `ze zdjęć i śladów GPS (${b.zdjec} zdjęć)` : "z osi czasu Google"}${b.uzupelnia ? " · dłuższa wersja tej, którą już masz" : ""}`})));
      lista.replaceChildren(...w.brakujace.map(b => poz(b, true)), ...(w.usuniete.length ? [el("b", {textContent: "Usunięte wcześniej przez Ciebie"}), ...w.usuniete.map(b => poz(b, false))] : []),
        w.brakujace.length ? "" : el("div", {className: "ok", textContent: "Nie brakuje żadnej wyprawy, którą da się rozpoznać z tych danych."}), ...w.uwagi.map(u => el("div", {className: "info", textContent: u})));
      dodaj.hidden = !w.brakujace.length && !w.usuniete.length;
    } catch (e) { lista.replaceChildren(el("div", {className: "zle", textContent: e.message})); }
  };
  const od = el("input", {type: "date"}), doo = el("input", {type: "date"}), tyt = el("input", {type: "text", placeholder: "Nazwa, np. Madera na święta"});
  const recznie = przyc("Dodaj z tych dat", async () => {
    if (!od.value) return od.focus();
    recznie.disabled = true;
    try { const w = await api("/api/podroze", {akcja: "wyprawa-recznie", od: od.value, do: doo.value || od.value, tytul: tyt.value.trim()}); pod.d = w; pod.zaladowana = false; zamknij(); toast(`Dodano: ${w.tytul}.`); pokazRamkePodrozy(); } catch (e) { toast(e.message); recznie.disabled = false; }
  });
  okno.append(el("h3", {textContent: "🧩 Brakujące wyprawy"}), el("div", {className: "info", textContent: "Wyprawa to pobyt dalej niż 100 km od domu. Dotychczasowe wyprawy zostają bez zmian, a poprzedni plik jest zapisywany jako kopia. " +
      "Jeśli wyjazdu nie ma na liście, dograj jego zdjęcia w Przeglądarce (muszą mieć lokalizację) albo podaj nowy eksport osi czasu: Mapy Google w telefonie → Ustawienia → Twoja oś czasu → Eksportuj."}),
    lista, wiersz(etyk("Oś czasu"), plik, przyc("Wybierz plik…", () => wybierzOsCzasu(async () => { if (pod.d && pod.d.os_czasu) plik.value = pod.d.os_czasu; await szukaj(); })), przyc("Szukaj ponownie", szukaj)),
    el("b", {textContent: "Znasz daty? Dodaj od razu"}), el("div", {className: "info", textContent: "Miejsca, trasa i zdjęcia z tych dni dopiszą się same, jeśli są w bibliotece albo w Stravie."}), wiersz(od, doo, tyt, recznie), wiersz(dodaj, przyc("Zamknij", zamknij)));
  okno.addEventListener("cancel", e => { e.preventDefault(); zamknij(); }); document.body.append(okno); okno.showModal();
  if (pod.d && pod.d.os_czasu) plik.value = pod.d.os_czasu;
  await szukaj();
}

// Sekcja Podróży — w zakładce (gdy brak danych) i w Ustawieniach.
function sekcjaPodrozy(d, odswiez) {
  const s = sekcja("✈ Podróże — dziennik wypraw");
  const zmien = async (dane, komunikat) => {
    try { pod.d = await api("/api/podroze", dane); if (komunikat) toast(komunikat); }
    catch (e) { toast(e.message); }
    odswiez();
  };
  s.append(el("div", {className: "info", innerHTML: "Wyprawy z osi czasu Google, trasy GPS, szczyty, rezerwacje i zdjęcia — <b>jako część Katalogatora</b>, bez osobnego programu. " +
    "<b>Dane podróży zostają na tym komputerze</b> (folder danych programu) — Katalogator ich nie wysyła; zakładka nie jest dostępna przez most do domu ani przez telefon. Wyjątek: jeśli włączysz go niżej, aplikacja „Madera” dostaje po PIN-ie dane z samej Madery."}));

  // 📥 dane
  const imp = d.import || {};
  s.append(el("h4", {textContent: "Dane podróży", style: "margin:6px 0 0"}));
  s.append(wiersz(el("span", {className: d.ma_dane ? "ok" : "info", textContent: d.ma_dane
    ? `✓ ${ileWypraw(d.wyprawy)}, ${d.rozmiar_mb} MB · zaimportowano ${dataCzas(d.zaimportowano)}` : "Brak danych — zaimportuj je z dotychczasowego folderu projektu."}),
    d.ma_dane ? przyc("Otwórz Podróże", () => otworzPodroze(), "glowny") : null));
  s.append(...sekcjaSprawdzenia(d));
  const folder = el("input", {type: "text", value: d.folder_importu || "", id: "podroze-folder",
                              placeholder: d.podpowiedz || "C:\\…\\google-timeline-travels"});
  folder.onchange = () => zmien({folder_importu: folder.value.trim()});
  s.append(wiersz(etyk("Folder projektu"), folder,
    przyc("Wybierz…", () => otworzWyborFolderu("Folder z danymi Timeline Travels (z plikiem sample-trips.json)", d.folder_importu || "",
                                               f => zmien({folder_importu: f})))));
  if (!d.folder_importu && d.podpowiedz)
    s.append(wiersz(el("span", {className: "info", textContent: "Znaleziono projekt: " + d.podpowiedz}),
                    przyc("Użyj tego folderu", () => zmien({folder_importu: d.podpowiedz}), "glowny")));
  const pasek = imp.trwa ? el("div", {className: "info", textContent: `⏳ ${imp.komunikat} (${imp.zrobione} z ${imp.wszystkie})`}) : null;
  s.append(wiersz(przyc(d.ma_dane ? "↻ Importuj ponownie" : "▶ Importuj dane", () => zmien({akcja: "importuj", folder_importu: folder.value.trim()}), d.ma_dane ? "" : "glowny",
                       "Kopiuje sample-trips.json, zdjęcia dopasowane do wypraw i miniatury do folderu danych programu; oryginały zostają"),
                  d.ma_dane ? przyc("Usuń dane", async () => {
                    if (await oknoTak("Usunąć dane Podróży z Katalogatora?\n\nOryginalny folder projektu zostaje nietknięty — dane możesz zaimportować jeszcze raz.")) zmien({akcja: "usun-dane"}, "Usunięto dane Podróży.");
                  }) : null, pasek));
  if (imp.blad) s.append(el("div", {className: "zle", textContent: imp.blad}));
  else if (!imp.trwa && imp.komunikat) s.append(el("div", {className: "ok", textContent: imp.komunikat}));

  // 🧭 generator wypraw z osi czasu Google (zamiast osobnych skryptów): plik Timeline.json z telefonu → wyprawy
  s.append(el("h4", {textContent: "Wygeneruj wyprawy z osi czasu Google", style: "margin:10px 0 0"}));
  s.append(el("div", {className: "info", innerHTML: "W Google Maps na telefonie: <b>Ustawienia → Twoja oś czasu → Eksportuj dane z osi czasu</b> — powstaje plik <code>Timeline.json</code>. " +
    "Program sam wykrywa Twój dom, wyprawy (pobyt dalej niż 100 km albo lot), dni, trasy i kraje. Dotychczasowe wyprawy zostają w kopii <code>.poprzedni</code>; " +
    "zdjęcia i rezerwacje wypraw o tej samej dacie początku są przenoszone."}));
  const plikOsi = el("input", {type: "text", placeholder: "C:\\…\\Timeline.json (albo .zip z eksportu)", id: "podroze-os-czasu", value: pod.plikOsi || ""});
  plikOsi.onchange = () => { pod.plikOsi = plikOsi.value.trim(); };
  const osm = el("input", {type: "checkbox", id: "podroze-osm", checked: !!pod.osm});
  osm.onchange = () => { pod.osm = osm.checked; };
  s.append(wiersz(etyk("Plik osi czasu"), plikOsi, przyc("Wybierz plik i dopisz wyprawy…", () => wybierzOsCzasu(odswiez), "glowny", "Dopisuje nowe wyprawy, a dotychczasowe zostawia")));
  s.append(wiersz(el("label", {className: "info"}, osm, " Nazwy miejsc z OpenStreetMap (hotele, szczyty, restauracje) — do serwisu trafiają tylko współrzędne odwiedzonych miejsc; ok. 1 miejsce na sekundę, wyniki są zapamiętywane")));
  s.append(wiersz(imp.trwa ? przyc("Przerwij", () => zmien({akcja: "przerwij-generowanie"}))
    : przyc("🧭 Wygeneruj wyprawy", async () => {
        if (d.ma_dane && !await oknoTak("Wygenerować wyprawy od nowa?\n\nDotychczasowy plik wypraw zostanie zapisany jako kopia (sample-trips.json.poprzedni).")) return;
        zmien({akcja: "generuj", plik: plikOsi.value.trim(), osm: osm.checked});
      }, "glowny")));

  s.append(wiersz(przyc("🧩 Dodaj brakujące wyprawy", brakujaceWyprawy, "glowny", "Szuka wyjazdów w zdjęciach z lokalizacją, śladach GPS i osi czasu")));
  const auto = el("input", {type: "checkbox", id: "podroze-auto", checked: !!d.auto_wyprawy}); auto.onchange = () => zmien({auto_wyprawy: auto.checked}, auto.checked ? "Zakończone wyjazdy będą dopisywać się same." : "Wyłączono.");
  s.append(wiersz(el("label", {}, auto, " Po dograniu zdjęć dopisuj zakończone wyjazdy samodzielnie")));

  // 🖼 zdjęcia
  s.append(el("h4", {textContent: "Zdjęcia", style: "margin:10px 0 0"}));
  s.append(el("div", {className: "info", textContent: "Zakładka pokazuje zdjęcia tylko z tych folderów — to biblioteki Twoich projektów i foldery Przeglądarki. " +
    "Zdjęcie spoza nich nie zostanie pokazane."}));
  if (!d.korzenie.length) s.append(pustoEl("Brak folderów — ustaw bibliotekę w projekcie albo dodaj dysk w Przeglądarce."));
  for (const k of d.korzenie) {
    const dodatkowy = d.dodatkowe.includes(k);
    s.append(wiersz(sciezkaEl(k), dodatkowy ? przyc("✕", () => zmien({korzenie: d.dodatkowe.filter(x => x !== k)}), "", "Usuń dodatkowy folder") : el("span", {className: "info", textContent: "z programu"})));
  }
  s.append(wiersz(przyc("+ Dodaj folder ze zdjęciami…", () => otworzWyborFolderu("Dodatkowy folder ze zdjęciami podróży", "", f => {
    if (!d.dodatkowe.includes(f)) zmien({korzenie: [...d.dodatkowe, f]});
  }))));

  s.append(...sekcjaSlady(d, zmien));
  s.append(...sekcjaTelefon(d, zmien), ...sekcjaMadera(d, zmien));

  const sl = d.slady || {pobieranie: {}};
  if ((imp.trwa || sl.pobieranie.trwa || (d.madera || {}).trwa) && !pod.odpytuje) {   // postęp importu i pobierania śladów: odświeżaj, aż się skończy
    pod.odpytuje = setInterval(async () => {
      try {
        const n = await api("/api/podroze"), trwa = n.import.trwa || (n.slady && n.slady.pobieranie.trwa) || (n.madera && n.madera.trwa);
        if (!trwa) { clearInterval(pod.odpytuje); pod.odpytuje = null; pod.zaladowana = false; }
        pod.d = n; odswiez();
      } catch (e) { clearInterval(pod.odpytuje); pod.odpytuje = null; }
    }, 900);
  }
  return s;
}

// 📱 Aplikacja „Katalogator” na telefon: zgoda na oglądanie Podróży (historia lokalizacji) poza komputerem.
function sekcjaTelefon(d, zmien) {
  const zgoda = el("input", {type: "checkbox", id: "podroze-telefon", checked: !!d.podroze_telefon});
  zgoda.onchange = () => zmien({podroze_telefon: zgoda.checked}, zgoda.checked ? "Podróże są widoczne w aplikacji na telefonie." : "Wyłączono.");
  return [el("h4", {textContent: "📱 Podróże na telefonie", style: "margin:10px 0 0"}),
    el("div", {className: "info", innerHTML: "Aplikacja <b>Katalogator</b> na Androida pokaże wyprawy, mapy i zdjęcia — tylko do oglądania, po PIN-ie z <b>📱 Telefon</b>, w domu albo przez Tailscale. " +
      "To historia Twoich lokalizacji, dlatego domyślnie jest wyłączone; przez most do domu (internet) nie jest wysyłana."}),
    wiersz(el("label", {}, zgoda, " Pokazuj Podróże na telefonie"))];
}

// 🌴 Aplikacja „Madera” na telefon: zgoda na udostępnienie danych z Madery i wczytanie przewodnika PDF.
function sekcjaMadera(d, zmien) {
  const m = d.madera; if (!m) return [];
  const w = [el("h4", {textContent: "🌴 Aplikacje Moja Madera i Moja Majorka (telefon)", style: "margin:10px 0 0"}),
    el("div", {className: "info", innerHTML: "Aplikacje na Androida biorą stąd przebyte szlaki, zdjęcia i miejsca z przewodnika. Łączą się po PIN-ie z <b>📱 Telefon</b>, w domu albo przez Tailscale. " +
      "Każda dostaje <b>tylko dane ze swojej wyspy</b>; przez most do domu (internet) nie są wysyłane."})];
  const zgoda = el("input", {type: "checkbox", id: "madera-telefon", checked: !!m.telefon});
  zgoda.onchange = () => zmien({madera_telefon: zgoda.checked}, zgoda.checked ? "Udostępniono dane aplikacjom na telefonie." : "Wyłączono.");
  w.push(wiersz(el("label", {}, zgoda, " Udostępnij dane Madery i Majorki aplikacjom na telefonie")));
  for (const [wyspa, nazwa] of [["madera", "Madera"], ["majorka", "Majorka"]]) {
    const x = (m.wyspy || {})[wyspa] || {}, klucz = "przewodnik-" + wyspa;
    const plik = el("input", {type: "text", id: wyspa + "-pdf", value: pod[klucz] || x.plik || (wyspa === "madera" ? m.podpowiedz : "") || "", placeholder: "C:\\…\\przewodnik.pdf"});
    plik.onchange = () => { pod[klucz] = plik.value.trim(); };
    w.push(wiersz(etyk("Przewodnik PDF: " + nazwa), plik));
    w.push(wiersz(m.trwa ? przyc("Przerwij", () => zmien({akcja: "przerwij-przewodnik"}))
        : przyc(x.miejsca ? "↻ Wczytaj ponownie" : "📖 Wczytaj przewodnik", () => { pod[klucz] = plik.value.trim(); zmien({akcja: "przewodnik", plik: pod[klucz], wyspa}); }, x.miejsca || wyspa !== "madera" ? "" : "glowny",
                "Odczytuje miejsca, opisy i strony; położenie bierze z linków do Google Maps w przewodniku"),
      el("span", {className: "info", textContent: m.trwa ? `⏳ ${m.etap} (${m.zrobione} z ${m.wszystkie})` : x.miejsca ? `✓ ${x.miejsca} miejsc, ${x.na_mapie} na mapie · ${x.czas}` : "Plik i jego treść zostają na tym komputerze i Twoim telefonie."})));
  }
  if (m.blad) w.push(el("div", {className: "zle", textContent: m.blad}));
  else if (!m.trwa && m.komunikat) w.push(el("div", {className: "ok", textContent: m.komunikat}));
  return w;
}

// 🥾 Ślady GPS wypraw ze Stravy i Intervals.icu — zamiast prostych kresek tam, gdzie Google zapisał tylko początek i koniec.
function sekcjaSlady(d, zmien) {
  const sl = d.slady || {klucze: {}, pobieranie: {}}, p = sl.pobieranie || {}, wyniki = [];
  const pole = (etykieta, nazwa, ustawione, podpowiedz, haslo) => {
    const i = el("input", {type: haslo ? "password" : "text", autocomplete: "off", placeholder: ustawione ? "zapisany — wpisz, aby zmienić" : podpowiedz});
    i.onchange = () => { if (i.value.trim()) zmien({slady: {klucze: {[nazwa]: i.value.trim()}}}, "Zapisano na tym komputerze."); };
    return wiersz(etyk(etykieta), i);
  };
  wyniki.push(el("h4", {textContent: "Ślady GPS (Strava / Intervals.icu)", style: "margin:10px 0 0"}));
  wyniki.push(el("div", {className: "info", innerHTML: "Prawdziwy ślad z aktywności z dni wypraw — na mapie zamiast prostych kresek. " +
    "<b>Klucze zostają tylko na tym komputerze</b>; program łączy się wyłącznie ze strava.com i intervals.icu. Najpierw próbuje Intervals.icu (klucz się nie zmienia), Stravę — gdy tam śladu nie ma."}));
  wyniki.push(pole("Intervals.icu — identyfikator", "intervals_athlete_id", sl.klucze.intervals, "np. i123456", false));
  wyniki.push(pole("Intervals.icu — klucz API", "intervals_api_key", sl.klucze.intervals, "Ustawienia → Developer Settings", true));
  wyniki.push(pole("Strava — Client ID", "strava_client_id", sl.klucze.strava, "z aplikacji API Stravy", false));
  wyniki.push(pole("Strava — Client Secret", "strava_client_secret", sl.klucze.strava, "", true));
  wyniki.push(pole("Strava — Refresh Token", "strava_refresh_token", sl.klucze.strava, "", true));
  if (sl.strava_aplikacja) wyniki.push(wiersz(przyc("Połącz ze Stravą", polaczStrave, p.problem === "strava" || !sl.klucze.strava ? "glowny" : "", "Otwiera stronę zgody Stravy; Refresh Token zapisze się sam"),
    el("span", {className: "info", textContent: "Refresh Token wpisze się sam, z właściwym dostępem do aktywności."})));
  const kopia = el("input", {type: "text", id: "slady-kopia", placeholder: "C:\\…\\kopia-szczyty.json — kopia zapasowa aplikacji Szczyty"});
  wyniki.push(wiersz(etyk("Wczytaj klucze z kopii"), kopia,
    przyc("Wczytaj", () => { if (kopia.value.trim()) zmien({slady: {akcja: "klucze-z-kopii", plik: kopia.value.trim()}}, "Wczytano klucze z kopii."); },
          "", "Kopiuje klucze Stravy i Intervals.icu z pliku kopii aplikacji Szczyty; nic nie jest pokazywane ani wysyłane")));
  const stanKluczy = `${sl.klucze.intervals ? "Intervals.icu ✓" : "Intervals.icu —"}  ·  ${sl.klucze.strava ? "Strava ✓" : "Strava —"}`;
  wyniki.push(wiersz(el("span", {className: "info", textContent: stanKluczy}),
    (sl.klucze.intervals || sl.klucze.strava) ? przyc("Usuń klucze", async () => {
      if (await oknoTak("Usunąć zapisane klucze Stravy i Intervals.icu z tego komputera?")) zmien({slady: {akcja: "usun-klucze"}}, "Usunięto klucze.");
    }) : null));
  wyniki.push(wiersz(
    p.trwa ? przyc("■ Przerwij", () => zmien({slady: {akcja: "przerwij"}})) :
      przyc(sl.ze_sladem ? "↻ Pobierz nowe ślady" : "⬇ Pobierz ślady wypraw", () => zmien({slady: {akcja: "pobierz"}}), sl.ze_sladem ? "" : "glowny",
            "Pobiera ślady aktywności z dni wypraw i zapamiętuje je na komputerze; można przerwać i wznowić"),
    sl.aktywnosci ? el("span", {className: "info", textContent: `${sl.ze_sladem} śladów z ${sl.aktywnosci} aktywności · ${sl.rozmiar_mb} MB`}) : null,
    sl.aktywnosci && !p.trwa ? przyc("Usuń ślady", async () => {
      if (await oknoTak("Usunąć pobrane ślady GPS? Klucze zostają, ślady można pobrać jeszcze raz.")) zmien({slady: {akcja: "usun"}}, "Usunięto ślady.");
    }) : null));
  if (p.trwa) wyniki.push(el("div", {className: "info", textContent: `⏳ ${p.komunikat}${p.wszystkie ? ` (${p.zrobione} z ${p.wszystkie})` : ""}`}));
  else if (p.blad) wyniki.push(el("div", {className: "zle", textContent: p.blad}));
  else if (p.komunikat) wyniki.push(el("div", {className: p.problem ? "zle" : "ok", textContent: p.komunikat}));
  return wyniki;
}

$("podroze-wroc").onclick = pokazRamkePodrozy;
