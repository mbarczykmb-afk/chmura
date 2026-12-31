// Dodatki do Podróży: porównanie wypraw, animacja trasy, album do druku (PDF), koszty z rozliczeniem, usuwanie wyprawy.
"use strict";
(function () {
  const APKA = /KatalogatorApka/.test(navigator.userAgent), W_PROGRAMIE = window.W_OKNIE_PROGRAMU;
  const el = (t, w = {}, ...d) => { const e = document.createElement(t); for (const [k, v] of Object.entries(w)) if (k === "style" || k.startsWith("aria-")) e.setAttribute(k, v); else e[k] = v; e.append(...d.flat().filter(x => x != null && x !== false)); return e; };
  const biezaca = () => detectedTrips[currentTripIndex], dzien = d => new Date(d).toLocaleDateString("sv"), pl = n => Number(n || 0).toLocaleString("pl-PL", {maximumFractionDigits: 1});
  const KL = "px-3 py-1.5 text-xs font-semibold bg-slate-800 hover:bg-slate-700 text-slate-200 rounded-xl border border-slate-700", POLE = "background:var(--kat-bg,#131416);color:inherit;border:1px solid var(--kat-lin,#333);border-radius:8px;padding:6px 9px;font:inherit";
  const guzik = (t, f, tytul = "") => el("button", {className: KL, textContent: t, onclick: f, title: tytul});
  function okno(tytul, ...tresc) {
    const o = el("dialog", {style: "border:1px solid var(--kat-lin,#333);border-radius:18px;background:var(--kat-panel,#1b1c1f);color:var(--kat-fg,#eee);padding:20px 22px;width:min(860px,95vw);max-height:88vh;overflow:auto"});
    const zamknij = () => { o.close(); o.remove(); };
    o.append(el("div", {style: "display:flex;align-items:center;gap:12px;margin-bottom:12px"}, el("h2", {textContent: tytul, style: "font-size:20px;font-weight:700;flex:1"}), guzik("Zamknij", zamknij)), ...tresc);
    o.addEventListener("cancel", e => { e.preventDefault(); zamknij(); }); document.body.append(o); o.showModal(); return o;
  }
  const podejscie = t => (t.days || []).flatMap(d => d.mountainTracks || []).reduce((s, x) => { const p = x.polyline || []; let g = 0, z = p[0] && p[0].ele; for (const q of p) { if (q.ele == null || z == null) continue; if (q.ele - z > 3) { g += q.ele - z; z = q.ele; } else if (q.ele < z) z = q.ele; } return s + (x.elevationGain || g); }, 0);

  // ---------- ⚖️ porównanie ----------
  const POROWNANIE = [["Dni", t => t.stats.days, ""], ["Pieszo", t => t.stats.walkKm, " km"], ["Autem", t => t.stats.driveKm, " km"], ["Samolotem", t => t.totalKmFlight, " km"], ["Podejścia", podejscie, " m"], ["Pieszo dziennie", t => t.stats.walkKm / Math.max(1, t.stats.days), " km"], ["Miejsca", t => t.stats.placesCount, ""], ["Zdjęcia", t => t.photos.length || t.zdjec, ""]];
  const btn = document.getElementById("dod-porownaj");
  if (btn) btn.onclick = () => {
    if (detectedTrips.length < 2) return showToast("Do porównania potrzebne są co najmniej dwie wyprawy.");
    let wyb = [0, 1, ...(detectedTrips.length > 2 ? [2] : [])]; const t = el("div");
    const rysuj = () => { const w = wyb.map(i => detectedTrips[i]);
      t.replaceChildren(el("div", {style: `display:grid;grid-template-columns:110px repeat(${w.length},minmax(130px,1fr));gap:10px 14px;align-items:center;overflow-x:auto`}, el("span"), ...wyb.map((x, k) => { const s = el("select", {style: POLE + ";max-width:100%", onchange: () => { wyb[k] = +s.value; rysuj(); }}, detectedTrips.map((d, i) => el("option", {value: i, textContent: d.title}))); s.value = x; return s; }),
        ...POROWNANIE.flatMap(([n, f, j]) => { const v = w.map(x => Number(f(x)) || 0), m = Math.max(...v, .001); return [el("span", {textContent: n, style: "color:var(--kat-mut,#999);font-size:13px"}), ...v.map(x => el("div", {}, el("b", {textContent: pl(Math.round(x * 10) / 10) + j}), el("div", {style: `height:7px;border-radius:9px;margin-top:4px;background:${x === m ? "#7c3aed" : "#64748b"};width:${Math.max(2, 100 * x / m)}%`})))]; }),
        el("span", {textContent: "Kierunek", style: "color:var(--kat-mut,#999);font-size:13px"}), ...w.map(x => el("span", {textContent: `${x.icon || ""} ${x.destination || x.title}`})))); };
    rysuj(); okno("Porównanie wypraw", t, el("div", {style: "margin-top:14px;display:flex;gap:8px"}, guzik("Dodaj kolumnę", () => { if (wyb.length < Math.min(5, detectedTrips.length)) { wyb.push(detectedTrips.findIndex((_, i) => !wyb.includes(i))); rysuj(); } }), guzik("Usuń kolumnę", () => { if (wyb.length > 2) { wyb.pop(); rysuj(); } })));
  };

  // ---------- ▶ animacja trasy ----------
  let anim = null; const napisz = (b, x) => { (b.querySelector("span") || b).textContent = x; };
  function punkty(t) { return (t.days || []).map((d, i) => { let p = (d.path || []).map(x => Array.isArray(x) ? x : [x.lat, x.lon]); if (p.length < 2) p = (d.mountainTracks || []).flatMap(x => (x.polyline || []).map(q => [q.lat, q.lon])); if (p.length < 2) p = (d.events || []).filter(e => e.lat).map(e => [e.lat, e.lon]); return {nr: i + 1, data: d.date, p: p.filter(q => q[0] && q[1])}; }).filter(d => d.p.length); }
  function animuj(b) {
    if (anim) { anim.stop(); return; }
    const dni = punkty(biezaca()), wsz = dni.flatMap(d => d.p.map(p => [p, d])); if (wsz.length < 2 || !map) return showToast("Ta wyprawa nie ma zapisanej trasy.");
    const linia = L.polyline([], {color: "#f59e0b", weight: 5, opacity: .95}).addTo(map), znak = L.circleMarker(wsz[0][0], {radius: 9, color: "#fff", weight: 3, fillColor: "#ea580c", fillOpacity: 1}).addTo(map), napis = el("div", {style: "position:absolute;left:50%;bottom:26px;white-space:nowrap;transform:translateX(-50%);z-index:900;background:rgba(0,0,0,.75);color:#fff;border-radius:99px;padding:7px 16px;font-weight:700"});
    map.getContainer().append(napis); map.getContainer().scrollIntoView({behavior: "smooth", block: "center"}); map.fitBounds(L.latLngBounds(wsz.map(x => x[0])).pad(.15), {animate: false}); napisz(b, "Zatrzymaj");
    const odl = [0]; for (let i = 1; i < wsz.length; i++) { const a = wsz[i - 1][0], c = wsz[i][0]; odl.push(odl[i - 1] + Math.sqrt(Math.hypot(a[0] - c[0], (a[1] - c[1]) * Math.cos(a[0] * Math.PI / 180)))); }   // pierwiastek: lot nie zjada całej animacji
    const ms = Math.min(30000, 6000 + dni.length * 1800); let start = null, i = 0, on = true;
    anim = {stop() { on = false; anim = null; napisz(b, "Animacja trasy"); setTimeout(() => { linia.remove(); znak.remove(); napis.remove(); }, 1500); }};
    const krok = ts => { if (!on) return; start ??= ts; const cel = odl[odl.length - 1] * Math.min(1, (ts - start) / ms); while (i < wsz.length - 1 && odl[i] <= cel) linia.addLatLng(wsz[i++][0]); znak.setLatLng(wsz[i][0]); const d = wsz[i][1]; napis.textContent = `Dzień ${d.nr} · ${new Date(d.data + "T12:00").toLocaleDateString("pl-PL", {day: "numeric", month: "long"})}`; if (ts - start < ms) requestAnimationFrame(krok); else anim.stop(); };
    requestAnimationFrame(krok);
  }

  // ---------- 📖 dziennik ----------
  // Program układa tekst z trasy, zdjęć i osób; po poprawkach i zapisaniu widać go przy dniach, w albumie, filmie i bez internetu.
  let dzienniki = {}; const wczytajDzienniki = async () => { try { const r = await fetch("dziennik.json?t=" + Date.now()); dzienniki = r.ok ? await r.json() : {}; } catch (e) { /* bez dziennika */ } };
  const dziennikWyprawy = t => dzienniki[dzien(t.startDate)] || null, akapity = (x, k = "dziennik-tekst") => x.split("\n").filter(l => l.trim()).map(l => el("p", {className: k, textContent: l}));
  window.pokazDziennik = () => {
    document.querySelectorAll(".dziennik-tekst").forEach(x => x.remove()); const t = biezaca(), d = t && dziennikWyprawy(t); if (!d) return;
    if (d.wstep) document.getElementById("detail-fakty").after(...akapity(d.wstep));
    for (const k of document.querySelectorAll(".dz-karta[data-day]")) { const x = t.days[k.dataset.day - 1], txt = x && d.dni[String(x.date).slice(0, 10)]; if (txt) k.querySelector("header").after(...akapity(txt)); }
  };
  async function dziennik() {
    const t = biezaca(), c = el("div", {className: "dziennik-okno"}), o = okno("Dziennik wyprawy", c); let zmienione = false;
    const rysuj = async nowy => {
      c.replaceChildren(el("p", {textContent: nowy ? "Układam od nowa…" : "Układam z trasy, zdjęć i osób…"})); let d;
      try { const r = await fetch(`api/library-dziennik?wyprawa=${encodeURIComponent(t.id)}${nowy ? "&nowy=1" : ""}`); d = await r.json(); if (!r.ok) throw new Error(d.error || d.blad || "Program nie odpowiada."); } catch (e) { c.replaceChildren(el("p", {textContent: e.message})); return; }
      if (!o.isConnected) return; const rosnij = a => { a.style.height = "auto"; a.style.height = a.scrollHeight + 2 + "px"; };
      const pole = (v, nazwa) => { const a = el("textarea", {value: v, rows: 1, readOnly: !W_PROGRAMIE, "aria-label": nazwa, placeholder: "Dopisz coś od siebie", oninput: () => { zmienione = true; rosnij(a); }}); return a; };
      const w = pole(d.wstep, "Wstęp"), dni = d.dni.filter(x => W_PROGRAMIE || x.tekst).map(x => [x.data, pole(x.tekst, x.data)]);
      const zapisz = W_PROGRAMIE && el("button", {className: "wyp-guzik glowny", textContent: "Zapisz dziennik", onclick: () => { const dane = {data: dzien(t.startDate), wstep: w.value, dni: Object.fromEntries(dni.map(([k, a]) => [k, a.value]))};
        window.parent.postMessage({typ: "podroze-dziennik", dziennik: dane}, location.origin); dzienniki[dane.data] = dane; zmienione = false; pokazDziennik(); o.close(); o.remove(); }});
      c.replaceChildren(el("p", {className: "dziennik-info", textContent: d.zapisany ? "Zapisany dziennik. Jest przy dniach wyprawy, w albumie PDF, w filmie i w wersji bez internetu." : W_PROGRAMIE ? "Program ułożył to z trasy, zdjęć i osób. Popraw, co chcesz, i zapisz: wtedy tekst trafi do dni wyprawy, albumu PDF i filmu." : "Tak program opisuje tę wyprawę. Poprawić i zapisać można na komputerze."}),
        w, ...dni.flatMap(([k, a]) => [el("h3", {textContent: new Date(k + "T12:00").toLocaleDateString("pl-PL", {weekday: "long", day: "numeric", month: "long"}).replace(/^./, x => x.toUpperCase())}), a]),
        W_PROGRAMIE && el("div", {className: "dziennik-dol"}, zapisz, W_PROGRAMIE && el("button", {className: "wyp-guzik", textContent: "Ułóż od nowa", onclick: () => { if (!zmienione && !d.zapisany || confirm("Zastąpić ten tekst nowym? Zapisany dziennik zmieni się dopiero po „Zapisz dziennik”.")) rysuj(true); }})) || "");
      c.querySelectorAll("textarea").forEach(rosnij);
    };
    await rysuj();
  }

  // ---------- 📄 album ----------
  const wczytaj = src => new Promise(ok => { const i = new Image(); i.onload = () => ok(i); i.onerror = () => ok(null); i.src = src; });
  async function zmniejsz(z) { const i = await wczytaj(z.fullUrl) || await wczytaj(z.url); if (!i) return null; const s = Math.min(1, 1500 / Math.max(i.naturalWidth, i.naturalHeight)), c = el("canvas", {width: Math.round(i.naturalWidth * s), height: Math.round(i.naturalHeight * s)}); c.getContext("2d").drawImage(i, 0, 0, c.width, c.height); try { return {src: c.toDataURL("image/jpeg", .86), pion: c.height > c.width}; } catch (e) { return null; } }
  function mapka(t) {
    const d = punkty(t).map(x => x.p), w = d.flat(); if (w.length < 2) return ""; const k = Math.cos(w[0][0] * Math.PI / 180), xs = w.map(p => p[1] * k), ys = w.map(p => -p[0]), x0 = Math.min(...xs), y0 = Math.min(...ys), s = 620 / Math.max(Math.max(...xs) - x0, Math.max(...ys) - y0, 1e-6);
    return `<svg viewBox="-20 -20 660 660" class="mapka">${d.map((p, i) => `<polyline fill="none" stroke="hsl(${(i * 47) % 360} 65% 45%)" stroke-width="4" stroke-linejoin="round" points="${p.filter((_, j) => j % Math.ceil(p.length / 400) === 0).map(q => `${((q[1] * k - x0) * s).toFixed(1)},${((-q[0] - y0) * s).toFixed(1)}`).join(" ")}"/>`).join("")}</svg>`;
  }
  async function album(gotowe) {   // gotowe: zdjęcia wybrane w „Najlepsze zdjęcia”; bez nich program bierze po kilka z każdego dnia
    const t = biezaca(), ile = el("select", {style: POLE}, [[24, "krótki: do 24 zdjęć"], [60, "zwykły: do 60 zdjęć"], [120, "duży: do 120 zdjęć"]].map(([v, n]) => el("option", {value: v, textContent: n}))), stan = el("p", {style: "margin-top:10px"}); ile.value = 60;
    const o = okno("Album z wyprawy", el("p", {textContent: "Program ułoży okładkę, mapę i zdjęcia dzień po dniu. W oknie drukowania wybierz „Zapisz jako PDF”."}), el("div", {style: "display:flex;gap:8px;margin-top:12px"}, !gotowe && ile, guzik("Przygotuj", async e => {
      e.target.disabled = true; let wsz = gotowe; if (!wsz) { const r = await fetch(`api/library-photos?od=${dzien(t.startDate)}&do=${dzien(t.endDate)}&wyprawa=${encodeURIComponent(t.id ?? "")}`); wsz = r.ok ? await r.json() : []; } if (!wsz.length) { stan.textContent = "W bibliotece nie ma zdjęć z tych dni i miejsc."; e.target.disabled = false; return; }
      const dni = {}; for (const z of wsz) (dni[z.timestamp.slice(0, 10)] ??= []).push(z); const D = Object.keys(dni).sort(), na = gotowe ? Infinity : Math.max(1, Math.floor(+ile.value / D.length)), stron = []; let n = 0, razem = D.reduce((s, d) => s + Math.min(na, dni[d].length), 0);
      const esc = x => String(x).replace(/[<>&"]/g, c => `&#${c.charCodeAt(0)};`); let okl = null; await wczytajDzienniki(); const dz = dziennikWyprawy(t) || {}, opisany = x => (x || "").split("\n").filter(l => l.trim()).map(l => `<p class="dz">${esc(l)}</p>`).join("");
      for (const d of D) { const l = dni[d], co = Math.max(1, l.length / na), wyb = Array.from({length: Math.min(na, l.length)}, (_, i) => l[Math.floor(i * co)]), f = []; for (const z of wyb) { stan.textContent = `Przygotowuję zdjęcia: ${++n} z ${razem}`; const m = await zmniejsz(z); if (m) { f.push(m); if (!okl || okl.pion && !m.pion) okl = m; } if (!o.isConnected) return; }
        const info = (t.days || []).find(x => x.date === d); stron.push(`<section><h2>${new Date(d + "T12:00").toLocaleDateString("pl-PL", {weekday: "long", day: "numeric", month: "long"})}</h2>${info && info.walkDistanceKm ? `<p>${pl(info.walkDistanceKm)} km pieszo</p>` : ""}${opisany(dz.dni?.[d])}<div class="f">${f.map(m => `<img class="${m.pion ? "p" : ""}" src="${m.src}">`).join("")}</div></section>`); }
      const html = `<!doctype html><html lang="pl"><meta charset="utf-8"><title>${esc(t.title)}</title><style>@page{size:A4;margin:12mm}body{font:12pt/1.45 Georgia,serif;margin:0;color:#1c1917}.ok{height:270mm;display:flex;flex-direction:column;justify-content:flex-end;break-after:page;background:#1c1917 center/cover;border-radius:4mm;color:#fff;overflow:hidden;position:relative;-webkit-print-color-adjust:exact;print-color-adjust:exact}.ok img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}.ok div{position:relative;padding:60mm 14mm 14mm;background:linear-gradient(transparent,rgba(0,0,0,.8))}h1{font-size:34pt;line-height:1.1;margin:0}h2{font-size:18pt;margin:8mm 0 2mm;break-after:avoid}p{margin:0 0 3mm;color:#57534e}.ok p{color:#fff}.dz{color:#1c1917;max-width:165mm}.mapka{width:150mm;height:150mm;display:block;margin:6mm auto}.mp{break-after:page}.f{display:flex;flex-wrap:wrap;gap:3mm}.f img{height:62mm;flex:1 1 auto;max-width:100%;object-fit:cover;border-radius:1.5mm;break-inside:avoid}.f img.p{height:84mm;flex:0 1 auto}</style><div class="ok">${okl ? `<img src="${okl.src}">` : ""}<div><h1>${esc(t.title)}</h1><p>${new Date(t.startDate).toLocaleDateString("pl-PL", {day: "numeric", month: "long"})} – ${new Date(t.endDate).toLocaleDateString("pl-PL", {day: "numeric", month: "long", year: "numeric"})}</p></div></div>${mapka(t) ? `<div class="mp"><h2>Trasa</h2><p>${pl(t.stats.walkKm)} km pieszo · ${pl(t.stats.driveKm)} km autem · dni: ${t.stats.days}</p>${opisany(dz.wstep)}${mapka(t)}</div>` : opisany(dz.wstep)}${stron.join("")}</html>`;
      const ram = el("iframe", {style: "position:fixed;right:0;bottom:0;width:1px;height:1px;border:0;opacity:0", id: "album-druk"}); document.getElementById("album-druk")?.remove(); document.body.append(ram); ram.srcdoc = html; ram.onload = () => { stan.textContent = "Gotowe. Jeśli okno drukowania się nie otworzyło, kliknij „Drukuj”."; e.target.disabled = false; e.target.textContent = "Drukuj"; e.target.onclick = () => ram.contentWindow.print(); ram.contentWindow.print(); };
    })), stan);
  }

  // ---------- ⭐ najlepsze zdjęcia ----------
  const czekaj = ms => new Promise(ok => setTimeout(ok, ms));
  async function wTle(adres, o, stan, opis) {   // program liczy w tle; okno pokazuje postęp, a zamknięte przestaje pytać
    for (;;) { let w; try { const r = await fetch(adres); w = await r.json(); if (!r.ok && !w.error) w = {error: w.blad || "Program nie odpowiada."}; } catch (e) { w = {error: "Nie ma połączenia z komputerem."}; }
      if (!o.isConnected) return null; if (w.error) { stan.textContent = w.error; return null; } if (!w.trwa) return w; stan.textContent = `${opis}: ${Math.round((w.postep || 0) * 100)}%`; await czekaj(700); }
  }
  async function najlepsze() {
    const t = biezaca(), stan = el("p", {"aria-live": "polite"}), siatka = el("div", {className: "naj-siatka"}), dol = el("div", {className: "naj-dol"}), ile = el("select", {style: POLE, "aria-label": "Ile zdjęć", onchange: () => wczytajNaj()}, [12, 24, 40, 60].map(v => el("option", {value: v, textContent: `${v} zdjęć`}))); ile.value = 24;
    const o = okno("Najlepsze zdjęcia", el("p", {textContent: "Ostre, z różnych chwil i ze wszystkich dni, z twarzami zwróconymi do aparatu. Dotknij zdjęcia, którego nie chcesz."}), el("div", {style: "display:flex;gap:12px;align-items:center;margin:12px 0"}, ile, stan), siatka, dol);
    let lista = [], bez = new Set(), nr = 0; const wyb = () => lista.filter(z => !bez.has(z.id));
    const opis = () => { const n = wyb().length; stan.textContent = `Wybrane: ${n} z ${lista.length}`; dol.querySelectorAll("button").forEach(b => { b.disabled = !n; }); };
    async function wczytajNaj() {
      const moj = ++nr; siatka.replaceChildren(); dol.replaceChildren(); const w = await wTle(`api/library-best?wyprawa=${encodeURIComponent(t.id ?? "")}&ile=${ile.value}`, o, stan, "Wybieram zdjęcia"); if (!w || moj !== nr) return;
      lista = w.zdjecia; bez = new Set(); if (!lista.length) { stan.textContent = "Nie ma zdjęć z tej wyprawy albo dysk z nimi jest odłączony."; return; }
      siatka.replaceChildren(...lista.map(z => { const i = el("img", {src: z.url, alt: "", loading: "lazy"}), b = el("button", {type: "button", title: z.name, "aria-pressed": "true", "aria-label": `Zdjęcie z ${new Date(z.timestamp).toLocaleString("pl-PL", {day: "numeric", month: "long", hour: "2-digit", minute: "2-digit"})}`, onclick: () => { bez.has(z.id) ? bez.delete(z.id) : bez.add(z.id); b.setAttribute("aria-pressed", !bez.has(z.id)); opis(); }}, i); return b; }));
      const wys = l => l.map(z => /^lib(\d+)$/.exec(z.id)).filter(Boolean).map(m => m[1]);   // zdjęcia z Przeglądarki; te z projektu wysyła się stamtąd
      dol.replaceChildren(...[!APKA && guzik("📄 Album PDF", () => album(wyb())),
        W_PROGRAMIE && guzik("🎬 Film", () => filmZWyprawy(wyb().map(z => z.id))),
        (W_PROGRAMIE || APKA) && guzik(APKA ? "📤 Wyślij" : "📋 Kopiuj do wysłania", () => { const l = wyb(), ids = wys(l); if (!ids.length) return showToast("Tych zdjęć nie ma w Przeglądarce. Dodaj ich folder w Przeglądarce → Dyski."); if (ids.length < l.length) showToast(`Poza Przeglądarką, pominięte: ${l.length - ids.length}.`);
          if (APKA) location.href = "katalogator://udostepnij?" + new URLSearchParams({ids: ids.join(","), z: "przegladarka", oryg: 0}); else window.parent.postMessage({typ: "podroze-kopiuj", ids: ids.map(Number)}, location.origin); }, APKA ? "" : "Wklej je potem Ctrl+V w WhatsAppie, Messengerze albo e-mailu")].filter(Boolean));
      if (!dol.children.length) dol.append(el("p", {textContent: "Żeby zapisać zdjęcie, przytrzymaj je palcem."})); opis();
    }
    wczytajNaj();
  }

  // ---------- 🎬 film z wyprawy (robi go program na komputerze) ----------
  let filmStan = null; window.addEventListener("message", e => { if (e.origin === location.origin && e.source === window.parent && e.data && e.data.typ === "podroze-film-stan" && filmStan) filmStan(e.data); });
  function filmZWyprawy(zdjecia) {
    const t = biezaca(), tempo = el("select", {style: POLE}, [[2.5, "Szybko, 2,5 s na zdjęcie"], [4, "Spokojnie, 4 s"], [6, "Wolno, 6 s"]].map(([v, n]) => el("option", {value: v, textContent: n}))), muz = el("input", {type: "file", accept: "audio/*,.mp3,.m4a,.wav,.ogg,.flac", style: "max-width:100%"});
    const pole = (n, x) => el("label", {style: "display:grid;gap:5px;margin-top:14px;font-weight:600"}, n, x), stan = el("p", {"aria-live": "polite", style: "margin-top:14px"}), pasek = el("progress", {max: 1, value: 0, hidden: true, style: "width:100%;accent-color:var(--kat-akc)"}), dol = el("div", {className: "naj-dol"}), wyslij = x => window.parent.postMessage(x, location.origin);
    const zrob = guzik("Zrób film", () => { zrob.disabled = tempo.disabled = muz.disabled = true; pasek.hidden = false; stan.textContent = "Zaczynam…"; dol.replaceChildren(zrob, guzik("Przerwij", () => wyslij({typ: "podroze-film-przerwij"}))); wyslij({typ: "podroze-film", id: t.id, sekundy: +tempo.value, muzyka: muz.files[0] || null, zdjecia: zdjecia || null}); }); dol.append(zrob);
    const o = okno(`Film: ${bezMiesiaca(t.title)}`, el("p", {textContent: `Tytuł, mapa z rysującą się trasą i ${zdjecia ? "wybrane zdjęcia" : "24 najlepsze zdjęcia"}, dzień po dniu. Jakość Full HD.`}), pole("Tempo", tempo), pole("Muzyka z Twojego pliku, jeśli chcesz", muz), stan, pasek, dol);
    filmStan = x => { if (!o.isConnected) return;
      if (x.blad) { stan.textContent = x.blad; pasek.hidden = true; zrob.disabled = tempo.disabled = muz.disabled = false; dol.replaceChildren(zrob); return; }
      if (x.gotowy) { o.replaceChildren(o.firstChild, el("video", {src: x.gotowy + "#t=1.5", controls: true, playsInline: true, style: "width:100%;border-radius:12px;background:#000"}), el("p", {style: "margin-top:10px", textContent: `${x.plik}, ${(x.bajty / 1048576).toLocaleString("pl-PL", {maximumFractionDigits: 1})} MB. Zapisany w: ${x.folder}`}), el("div", {className: "naj-dol"}, el("a", {className: KL, href: x.gotowy, download: x.plik, textContent: "Pobierz"}))); return; }
      stan.textContent = x.opis + (x.postep ? `: ${Math.round(x.postep * 100)}%` : ""); pasek.value = x.postep || 0; };
  }

  // ---------- 📱 bez internetu ----------
  async function bezInternetu() {
    const t = biezaca(), stan = el("p", {"aria-live": "polite"}), dol = el("div", {className: "naj-dol"}), wer = (/KatalogatorApka\/([\d.]+)/.exec(navigator.userAgent) || [])[1], nowaApka = !!wer && wer.localeCompare("1.2.0", undefined, {numeric: true}) >= 0;
    const o = okno(nowaApka ? "Zapisz w telefonie" : "Wyprawa bez internetu", el("p", {style: "margin-bottom:12px", textContent: nowaApka ? "Mapy i najlepsze zdjęcia z tej wyprawy obejrzysz na ekranie Start, także gdy komputer jest wyłączony." : "Mapy i najlepsze zdjęcia w jednym pliku. Otworzysz go na telefonie, tablecie i komputerze bez połączenia z tym programem."}), stan, dol);
    const w = await wTle(`api/library-offline?wyprawa=${encodeURIComponent(t.id ?? "")}`, o, stan, "Przygotowuję mapy i zdjęcia"); if (!w) return;
    const plik = `api/library-offline?plik=${w.klucz}`, mb = `${(w.bajty / 1048576).toLocaleString("pl-PL", {maximumFractionDigits: 1})} MB`;
    if (nowaApka) { stan.textContent = `Zapisuję w telefonie (${mb})…`; location.href = "katalogator://zapisz-wyprawe?" + new URLSearchParams({plik: w.klucz, id: t.id, tytul: w.tytul, kiedy: w.kiedy, od: w.od}); setTimeout(() => { o.close(); o.remove(); }, 1200); return; }
    stan.textContent = `Gotowe, ${mb}.`; dol.append(el("a", {className: KL, href: plik, download: `${w.tytul.replace(/[\\/:*?"<>|]/g, "_")} ${w.od.slice(0, 4)}.html`, textContent: "Pobierz plik"}));
  }

  // ---------- 💶 koszty ----------
  function rozlicz(osoby, lista) { const s = Object.fromEntries(osoby.map(o => [o, 0])); for (const x of lista) { const d = x.dla.length ? x.dla : osoby; s[x.kto] += x.kwota; for (const o of d) s[o] -= x.kwota / d.length; }
    const plus = osoby.filter(o => s[o] > .005).map(o => [o, s[o]]), minus = osoby.filter(o => s[o] < -.005).map(o => [o, -s[o]]), w = []; while (plus.length && minus.length) { plus.sort((a, b) => b[1] - a[1]); minus.sort((a, b) => b[1] - a[1]); const k = Math.min(plus[0][1], minus[0][1]); w.push([minus[0][0], plus[0][0], k]); plus[0][1] -= k; minus[0][1] -= k; if (plus[0][1] < .005) plus.shift(); if (minus[0][1] < .005) minus.shift(); } return w; }
  window.rozliczKoszty = rozlicz;
  async function koszty() {
    const t = biezaca(), data = dzien(t.startDate); let wsz = {}; try { const r = await fetch("koszty.json?t=" + Date.now()); if (r.ok) wsz = await r.json(); } catch (e) { /* pierwszy raz */ }
    const k = wsz[data] || {osoby: [], lista: []}, c = el("div"), zl = x => x.toLocaleString("pl-PL", {minimumFractionDigits: 2, maximumFractionDigits: 2}) + " €", zapisz = () => { if (W_PROGRAMIE) window.parent.postMessage({typ: "podroze-koszty", koszty: {data, ...k}}, location.origin); rysuj(); };
    const rysuj = () => { const suma = k.lista.reduce((s, x) => s + x.kwota, 0), r = rozlicz(k.osoby, k.lista), os = el("input", {placeholder: "Dodaj osobę i Enter", style: POLE, onkeydown: e => { const v = os.value.trim(); if (e.key === "Enter" && v && !k.osoby.includes(v)) { k.osoby.push(v); zapisz(); } }}), co = el("input", {placeholder: "Za co", style: POLE + ";flex:2"}), ile = el("input", {placeholder: "Kwota w €", type: "number", step: ".01", min: "0", style: POLE + ";width:120px"}), kto = el("select", {style: POLE}, k.osoby.map(o => el("option", {textContent: "płaci: " + o, value: o}))), dla = k.osoby.map(o => el("label", {style: "display:inline-flex;gap:5px;align-items:center"}, el("input", {type: "checkbox", checked: true, value: o}), o));
      c.replaceChildren(el("div", {style: "display:flex;gap:8px;flex-wrap:wrap;align-items:center"}, ...k.osoby.map(o => el("span", {style: "border:1px solid var(--kat-lin,#333);border-radius:99px;padding:4px 12px"}, o, W_PROGRAMIE && !k.lista.some(x => x.kto === o || x.dla.includes(o)) && el("button", {textContent: " ✕", title: "Usuń", onclick: () => { k.osoby = k.osoby.filter(x => x !== o); zapisz(); }}))), W_PROGRAMIE && os),
        W_PROGRAMIE && k.osoby.length ? el("div", {style: "display:flex;gap:8px;flex-wrap:wrap;margin-top:12px;align-items:center"}, co, ile, kto, el("span", {}, "dla: "), ...dla, guzik("Dodaj", () => { const q = +ile.value; if (!(q > 0)) return ile.focus(); const d = dla.map(x => x.firstChild).filter(x => x.checked).map(x => x.value); if (!d.length) return showToast("Zaznacz, za kogo jest ten wydatek."); k.lista.push({co: co.value.trim() || "Wydatek", kwota: Math.round(q * 100) / 100, kto: kto.value, dla: d.length === k.osoby.length ? [] : d}); zapisz(); })) : null,
        ...k.lista.map((x, i) => el("div", {style: "display:flex;gap:10px;padding:9px 0;border-bottom:1px solid var(--kat-lin,#333)"}, el("span", {style: "flex:1", textContent: x.co}), el("span", {style: "color:var(--kat-mut,#999)", textContent: `${x.kto}${x.dla.length ? " za: " + x.dla.join(", ") : ""}`}), el("b", {textContent: zl(x.kwota)}), W_PROGRAMIE && el("button", {textContent: "✕", title: "Usuń", onclick: () => { k.lista.splice(i, 1); zapisz(); }}))),
        k.lista.length ? el("div", {style: "margin-top:14px"}, el("b", {textContent: `Razem ${zl(suma)}` + (k.osoby.length > 1 ? `, średnio ${zl(suma / k.osoby.length)} na osobę` : "")}), ...(r.length ? r.map(([a, b, q]) => el("div", {textContent: `${a} oddaje ${zl(q)} → ${b}`})) : [el("div", {textContent: k.osoby.length > 1 ? "Wszyscy są rozliczeni." : ""})])) : el("p", {style: "margin-top:12px;color:var(--kat-mut,#999)", textContent: W_PROGRAMIE ? "Dodaj osoby, a potem wydatki. Program policzy, kto komu ile oddaje." : "Koszty dopisuje się na komputerze."})); };
    rysuj(); okno("Koszty wyprawy", c);
  }

  // ---------- przyciski w szczegółach ----------
  const p = document.getElementById("dod-przyciski"); if (!p) return;
  const ikona = n => { const i = el("i", {className: "ikl"}); i.innerHTML = window.ikonaLinii ? ikonaLinii(n) : ""; return i; }, klik = id => () => document.getElementById(id).click();
  const akcja = (n, t, f, tytul = "") => { const b = el("button", {className: "wyp-guzik", onclick: f, title: tytul}); b.append(ikona(n), el("span", {textContent: t})); return b; };
  const an = akcja("start", "Animacja trasy", () => { animuj(an); });
  const lista = el("div", {className: "np-menu-lista wyp-wiecej-lista", hidden: true}), w = akcja("wiecej", "Więcej", e => { e.stopPropagation(); lista.hidden = !lista.hidden; w.setAttribute("aria-expanded", String(!lista.hidden)); });
  w.setAttribute("aria-haspopup", "true"); document.addEventListener("click", () => { lista.hidden = true; w.setAttribute("aria-expanded", "false"); });
  const glowne = [akcja("gwiazda", "Najlepsze zdjęcia", najlepsze), akcja("dziennik", "Dziennik", dziennik), W_PROGRAMIE && akcja("film", "Film", () => filmZWyprawy()), !APKA && akcja("dokument", "Album PDF", () => album()),
    akcja("telefon", APKA ? "Zapisz w telefonie" : "Bez internetu", bezInternetu, "Wyprawa do oglądania bez połączenia z komputerem")];
  const reszta = [an, akcja("etykieta", "Koszty", koszty), akcja("poczta", "Rezerwacje i vouchery", klik("btn-open-booking-parser")), ...(APKA ? [] : [akcja("mapa", "Zapisz do Google Maps", klik("btn-export-kml")), akcja("statystyki", "Zapisz do Excela", klik("btn-export-csv")),
    akcja("kalendarz", "Zapisz do kalendarza", klik("btn-export-ics")), akcja("pobierz", "Zapisz plan jako tekst", klik("btn-download-md")), akcja("schowek", "Skopiuj plan", klik("btn-copy-md"))]),
    W_PROGRAMIE && Object.assign(akcja("kosz", "Usuń wyprawę", () => { const t = biezaca(); window.parent.postMessage({typ: "podroze-usun", id: t.id, tytul: t.title}, location.origin); }), {className: "wyp-guzik zly"})];
  lista.append(...reszta.filter(Boolean)); p.append(...glowne.filter(Boolean), el("div", {className: "np-menu"}, w, lista));
  wczytajDzienniki().then(pokazDziennik);
  // z pola poleceń: „film z Majorki”, „album z Tatr”
  window.akcjaWyprawy = co => { const b = [...p.querySelectorAll(".wyp-guzik")].find(x => x.textContent === co); if (b) b.click(); };
})();
