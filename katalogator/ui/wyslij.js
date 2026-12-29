// 📤 Wysyłanie zdjęć: komunikator, e-mail. Ten sam przycisk na komputerze i w aplikacji na telefonie:
//  • aplikacja na telefonie — systemowe okno udostępniania Androida (WhatsApp, Messenger, Gmail…),
//  • komputer — okno udostępniania Windows albo schowek: wklej Ctrl+V w rozmowie lub wiadomości,
//  • zwykła przeglądarka na telefonie (http) — tylko pobranie ZIP.
"use strict";

const W_APCE = /KatalogatorApka\//.test(navigator.userAgent);
const wys = {lista: [], pliki: null, nr: 0};

const wysOkno = document.createElement("div");
wysOkno.id = "wys"; wysOkno.className = "dlg"; wysOkno.hidden = true;
wysOkno.innerHTML = `<div class="okno"><h2>📤 Wyślij</h2><div class="info" id="wys-ile"></div>
  <label class="cb"><input type="radio" name="wys-r" value="0" checked> <span><b>Mniejsze</b> — szybko się wyślą, bez lokalizacji GPS</span></label>
  <label class="cb"><input type="radio" name="wys-r" value="1"> <span><b>Oryginały</b> — pełna jakość, razem z lokalizacją</span></label>
  <div class="info" id="wys-stan"></div><div id="wys-foto" hidden></div>
  <div class="przyc"><button id="wys-nie">Anuluj</button><button id="wys-zip">⬇ ZIP</button><button id="wys-kopiuj">📋 Kopiuj (Ctrl+V)</button><button id="wys-ok" class="akt">Wyślij</button></div></div>`;
document.body.append(wysOkno);
const wysCss = document.createElement("style");
wysCss.textContent = "#wys .cb{display:flex;gap:10px;align-items:flex-start;padding:10px 0;cursor:pointer;line-height:1.35}#wys .cb input{margin-top:3px;flex:none;width:18px;height:18px;accent-color:var(--akc)}#wys .przyc{flex-wrap:wrap}#wys{z-index:2600}#wys-foto{display:grid;grid-template-columns:repeat(auto-fill,minmax(130px,1fr));gap:8px;max-height:46vh;overflow:auto;margin-top:10px}#wys-foto img{width:100%;aspect-ratio:1;object-fit:cover;border-radius:10px;-webkit-touch-callout:default}#wys-foto a{display:grid;place-items:center;aspect-ratio:1;border:1px solid var(--lin);border-radius:10px;padding:8px;font-size:12.5px;overflow-wrap:anywhere;text-align:center;color:var(--akc)}";
document.head.append(wysCss);

const wysOryg = () => wysOkno.querySelector("input[name=wys-r]:checked").value === "1";
const wysMozeOkno = () => !W_APCE && window.isSecureContext && !!navigator.share && !!navigator.canShare;
// iPad / iPhone przez zwykły adres http: Safari nie daje okna udostępniania stronie, ale daje je po przytrzymaniu zdjęcia
const wysIos = () => NA_IOS && !W_PROGRAMIE && !wysMozeOkno();
const wysNazwa = p => wysOryg() || p.rodzaj !== "zdjecie" ? p.nazwa : p.nazwa.replace(/\.[^.]+$/, "") + ".jpg";

function wysOtworz(lista) {
  if (!lista.length) return;
  if (lista.length > 100) { toastG("📤 Naraz można wysłać do 100 zdjęć. Zaznacz mniej albo pobierz ZIP."); return; }
  wys.lista = lista; wys.pliki = null; wys.nr++;
  const filmy = lista.filter(p => p.rodzaj === "film").length;
  $("wys-ile").textContent = liczbaZdjec(lista.length) + (filmy ? ` (w tym filmy: ${filmy}, zawsze w oryginale)` : "");
  $("wys-foto").hidden = true; $("wys-foto").replaceChildren();
  $("wys-ok").hidden = !(W_APCE || wysMozeOkno() || wysIos()); $("wys-ok").textContent = W_APCE ? "Wybierz aplikację" : wysIos() ? "Pokaż zdjęcia" : "Wyślij przez…"; $("wys-ok").disabled = false;
  $("wys-kopiuj").hidden = !W_PROGRAMIE; $("wys-zip").hidden = W_APCE;
  $("wys-stan").textContent = wysIos() ? "Pokażę zdjęcia do wysłania. Przytrzymaj zdjęcie palcem, a iPad zaproponuje „Udostępnij” i „Zachowaj w Zdjęciach”." : !W_APCE && !W_PROGRAMIE && !wysMozeOkno() ? "W przeglądarce telefonu można tylko pobrać ZIP. Wysyłanie do komunikatora działa w aplikacji Katalogator."
    : W_PROGRAMIE ? "„Kopiuj” wkłada zdjęcia do schowka: wklej je Ctrl+V w WhatsAppie, Messengerze albo w e-mailu." : "";
  wysOkno.hidden = false;
}
const wysZamknij = () => { wysOkno.hidden = true; $("wys-foto").replaceChildren(); wys.nr++; wys.pliki = null; };
$("wys-nie").onclick = wysZamknij;
wysOkno.addEventListener("mousedown", e => { if (e.target === wysOkno) wysZamknij(); });
wysOkno.querySelectorAll("input[name=wys-r]").forEach(r => { r.onchange = () => { wys.pliki = null; wys.nr++; $("wys-ok").disabled = false; if (wysIos()) { $("wys-foto").hidden = true; $("wys-foto").replaceChildren(); $("wys-ok").hidden = false; } else if (!W_APCE) $("wys-ok").textContent = "Wyślij przez…"; }; });
$("wys-zip").onclick = () => { pobierzZip({ids: wys.lista.map(p => p.id)}); wysZamknij(); };

$("wys-kopiuj").onclick = async () => {   // program na komputerze przygotowuje pliki i wkłada je do schowka Windows
  const b = $("wys-kopiuj"); b.disabled = true; $("wys-stan").textContent = "Przygotowuję zdjęcia…";
  try {
    const w = await post("/api/g/do-schowka", {ids: wys.lista.map(p => p.id), oryginaly: wysOryg()});
    wysZamknij(); toastG(`📋 Skopiowano: ${liczbaZdjec(w.n)}. Wklej Ctrl+V w rozmowie albo wiadomości e-mail.` + (w.bledy.length ? ` Pominięto ${w.bledy.length}: ${w.bledy[0]}` : ""));
  } catch (e) { $("wys-stan").textContent = "Nie udało się: " + e.message; }
  b.disabled = false;
};

$("wys-ok").onclick = async () => {
  const oryg = wysOryg() ? 1 : 0;
  if (W_APCE) {   // aplikacja sama pobiera pliki i otwiera okno udostępniania
    const u = new URLSearchParams({ids: wys.lista.map(p => p.id).join(","), z: g.zakres, oryg});
    wysZamknij(); location.href = "katalogator://udostepnij?" + u; return;
  }
  if (wysIos()) {
    $("wys-foto").replaceChildren(...wys.lista.map(p => {
      const adr = url("/api/g/do-wyslania", {id: p.id, oryg});
      if (p.rodzaj === "zdjecie") return Object.assign(document.createElement("img"), {src: adr, alt: p.nazwa, loading: "lazy"});
      return Object.assign(document.createElement("a"), {href: url("/api/g/film", {id: p.id}), download: p.nazwa, textContent: "🎬 Pobierz film: " + p.nazwa});
    }));
    $("wys-foto").hidden = false; $("wys-ok").hidden = true; $("wys-stan").textContent = "Przytrzymaj zdjęcie palcem i wybierz „Udostępnij” albo „Zachowaj w Zdjęciach”."; return;
  }
  if (wys.pliki) {   // drugie kliknięcie: okno systemowe wymaga świeżego kliknięcia
    try { await navigator.share({files: wys.pliki}); wysZamknij(); }
    catch (e) { if (e.name !== "AbortError") $("wys-stan").textContent = "Windows nie przyjął tych plików. Użyj „Kopiuj”."; }
    return;
  }
  const nr = ++wys.nr, pliki = []; $("wys-ok").disabled = true;
  try {
    for (const [i, p] of wys.lista.entries()) {
      $("wys-stan").textContent = `Przygotowuję ${i + 1} z ${wys.lista.length}…`;
      const r = await fetch(url("/api/g/do-wyslania", {id: p.id, oryg})); if (nr !== wys.nr) return;
      if (!r.ok) throw new Error(`${p.nazwa}: nie da się odczytać`);
      const bl = await r.blob(), typ = p.rodzaj === "zdjecie" && !(oryg && !/\.jpe?g$/i.test(p.nazwa)) ? "image/jpeg" : bl.type;
      pliki.push(new File([bl], wysNazwa(p), {type: typ}));
    }
    if (nr !== wys.nr) return;
    if (!navigator.canShare({files: pliki})) throw new Error("Windows nie obsługuje wysyłania tych plików. Użyj „Kopiuj”.");
    wys.pliki = pliki; $("wys-stan").textContent = "Gotowe."; $("wys-ok").textContent = "Wybierz aplikację";
  } catch (e) { $("wys-stan").textContent = e.message; }
  $("wys-ok").disabled = false;
};
$("zz-wyslij").onclick = () => wysOtworz(zaznaczone());
$("p-wyslij").onclick = e => { e.stopPropagation(); const p = biezacy(); if (p) wysOtworz([p]); };
document.addEventListener("keydown", e => { if (e.key === "Escape" && !wysOkno.hidden) { e.stopPropagation(); wysZamknij(); } }, true);
