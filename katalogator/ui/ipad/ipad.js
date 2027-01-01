// 📱 Katalogator na iPadzie: jeden ekran z zakładkami. Każda zakładka to ta sama strona co w programie na komputerze i w aplikacji
// na telefonie, więc zmiany w nich pojawiają się tu same. Strona wczytuje się przy pierwszym otwarciu i zostaje w pamięci.
"use strict";
const $ = id => document.getElementById(id);
const KLUCZ = "katalogator_galeria_t";   // ten sam klucz sesji co Przeglądarka i pilot
const pamiec = {
  daj(k) { try { return localStorage.getItem(k) || ""; } catch (e) { return ""; } },
  zapisz(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* prywatne okno */ } },
};
const EKRANY = [
  {id: "przegladarka", nazwa: "Zdjęcia", ikona: "zdjecie", adres: () => "/galeria?z=przegladarka&pilot=1&ipad=1", jest: () => true},
  {id: "podroze", nazwa: "Podróże", ikona: "podroze", adres: () => "/podroze/?ipad=1", jest: s => s.podroze},
  {id: "trasy", nazwa: "Wycieczki", ikona: "trasa", adres: () => "/ui/trasy/index.html?ipad=1&t=" + encodeURIComponent(pamiec.daj(KLUCZ)), jest: s => s.program},
  {id: "madera", nazwa: "Madera", ikona: "madera", adres: () => "/ui/wyspa/index.html?w=madera&ipad=1", jest: s => s.wyspy},
  {id: "majorka", nazwa: "Majorka", ikona: "majorka", adres: () => "/ui/wyspa/index.html?w=majorka&ipad=1", jest: s => s.wyspy},
  {id: "komputer", nazwa: "Komputer", ikona: "ekran", adres: () => "/?ipad=1", jest: s => s.program, dol: true},
];
const ramki = {};
let stan = null, otwarty = "";

function rysujPasek() {
  $("pasek").replaceChildren(...EKRANY.filter(e => e.jest(stan)).map(e => {
    const b = document.createElement("button"), i = document.createElement("span");
    b.type = "button"; b.dataset.id = e.id; if (e.dol) b.className = "na-dole";
    i.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true">${IKONY_LINII[e.ikona]}</svg>`;
    b.append(i.firstChild, e.nazwa); b.onclick = () => otworz(e.id);
    return b;
  }));
  zaznacz();
}
function zaznacz() {
  for (const b of $("pasek").children) if (b.dataset.id === otwarty) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current");
}
function otworz(id) {
  const e = EKRANY.find(x => x.id === id && x.jest(stan)) || EKRANY[0];
  let r = ramki[e.id];
  if (!r) {
    r = ramki[e.id] = document.createElement("iframe");
    r.title = e.nazwa; r.allow = "fullscreen; web-share"; r.allowFullscreen = true; r.src = e.adres(); $("ekrany").append(r);
  } else if (otwarty === e.id) r.src = e.adres();   // drugie dotknięcie: powrót na początek zakładki
  else if (e.id === "madera" || e.id === "majorka") r.contentWindow.postMessage("wyspa-pokazana", location.origin);
  for (const [k, x] of Object.entries(ramki)) { x.classList.toggle("widoczny", k === e.id); x.inert = k !== e.id; }
  if (otwarty && otwarty !== e.id) uciszFilmy(ramki[otwarty]);
  otwarty = e.id; pamiec.zapisz("kat_ipad_ekran", e.id); zaznacz();
}
function uciszFilmy(r) { try { for (const v of r.contentDocument.querySelectorAll("video,audio")) v.pause(); } catch (e) { /* strona jeszcze się wczytuje */ } }

async function polacz() {
  let r;
  try {
    r = await fetch("/api/ipad", {headers: {"X-Token": pamiec.daj(KLUCZ)}, cache: "no-store", signal: AbortSignal.timeout(8000)});
  } catch (e) { $("brak").hidden = false; return; }
  $("brak").hidden = true;
  if (r.status === 401) { $("login").hidden = false; return; }
  if (!r.ok) { $("brak").hidden = false; return; }
  const nowy = await r.json(), zmiana = JSON.stringify(nowy) !== JSON.stringify(stan);
  $("login").hidden = true; stan = nowy;
  if (!zmiana) return;
  for (const e of EKRANY) if (!e.jest(stan) && ramki[e.id]) { ramki[e.id].remove(); delete ramki[e.id]; if (otwarty === e.id) otwarty = ""; }
  rysujPasek();
  if (!otwarty) otworz(pamiec.daj("kat_ipad_ekran"));
  $("ikona-rada").hidden = navigator.standalone !== false || !!pamiec.daj("kat_ipad_ikona");   // tylko Safari na iPadzie, nie z ikony
}

$("login-form").onsubmit = async e => {
  e.preventDefault(); $("login-blad").textContent = "";
  try {
    const r = await fetch("/api/g/zaloguj", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({pin: $("pin").value})});
    const j = await r.json();
    if (!r.ok || !j.t) throw new Error(j.blad || "Zły PIN");
    pamiec.zapisz(KLUCZ, j.t); $("pin").value = ""; $("pin").blur();
    for (const k of Object.keys(ramki)) { ramki[k].remove(); delete ramki[k]; }   // stare strony miały nieważny klucz
    stan = null; otwarty = ""; polacz();
  } catch (err) { $("login-blad").textContent = err instanceof TypeError ? "Brak połączenia z komputerem." : err.message; }
};
$("ponow").onclick = polacz;
$("ikona-ok").onclick = () => { pamiec.zapisz("kat_ipad_ikona", "1"); $("ikona-rada").hidden = true; };
document.addEventListener("visibilitychange", () => { if (!document.hidden) polacz(); });   // iPad obudzony po przerwie
polacz();
