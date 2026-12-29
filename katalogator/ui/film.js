// 🎬 Pasek odtwarzania filmów w starych formatach (WMV, AVI, MPG, 3GP, FLV…). Przerabia je w locie ffmpeg, więc <video> nie zna
// długości i nie umie przewijać. Pasek bierze długość z programu, a po przewinięciu prosi o strumień od wybranej sekundy.
"use strict";
// iPad przedstawia się jako Mac, zdradza go ekran dotykowy
const NA_IOS = /iPad|iPhone|iPod/.test(navigator.userAgent) || (/Macintosh/.test(navigator.userAgent) && navigator.maxTouchPoints > 1);
async function filmPasek(v, zrodlo) {   // zrodlo: adres strumienia bez „od”; pasek pojawia się w rodzicu <video>
  if (v._pasek) { v._pasek.zrodlo = zrodlo; v._pasek.od = 0; return; }
  const s = v._pasek = {zrodlo, od: 0, czas: 0, ciagnie: false, zegar: 0};
  try { const r = await fetch(zrodlo + "&czas=1"); s.czas = r.ok ? Math.floor((await r.json()).czas || 0) : 0; } catch (e) { s.czas = 0; }
  if (s.czas < 2 || !v.isConnected) return;   // długość nieznana: zostaje zwykły odtwarzacz
  const el = (t, w = {}, ...d) => { const e = Object.assign(document.createElement(t), w); e.append(...d); return e; };
  const txt = x => { x = Math.max(0, Math.floor(x)); const h = Math.floor(x / 3600), m = Math.floor(x / 60) % 60, k = String(x % 60).padStart(2, "0"); return h ? `${h}:${String(m).padStart(2, "0")}:${k}` : `${m}:${k}`; };
  const graj = el("button", {type: "button"}), suwak = el("input", {type: "range", min: 0, max: s.czas, step: 1, value: 0, className: "fp-suwak"}), czas = el("span", {className: "fp-czas"});
  const cisza = el("button", {type: "button"}), glos = el("input", {type: "range", min: 0, max: 1, step: .05, value: v.volume, className: "fp-glos"}), pelny = el("button", {type: "button", textContent: "⛶", title: "Pełny ekran"});
  suwak.setAttribute("aria-label", "Miejsce w filmie"); glos.setAttribute("aria-label", "Głośność"); pelny.setAttribute("aria-label", "Pełny ekran");
  const pasek = el("div", {className: "fp"}, graj, suwak, czas, cisza, glos, pelny), ramka = el("div", {className: "fp-ramka"});
  v.controls = false; v.replaceWith(ramka); ramka.append(v, pasek); if (!v.ended && v.autoplay) v.play().catch(() => {});
  const teraz = () => Math.min(s.czas, s.od + v.currentTime);
  const rysuj = () => {
    const t = s.ciagnie ? +suwak.value : teraz(); if (!s.ciagnie) suwak.value = t;
    suwak.style.setProperty("--p", `${100 * t / s.czas}%`); suwak.setAttribute("aria-valuetext", `${txt(t)} z ${txt(s.czas)}`); czas.textContent = `${txt(t)} / ${txt(s.czas)}`;
    graj.textContent = v.paused ? "▶" : "❚❚"; graj.title = v.paused ? "Odtwórz" : "Zatrzymaj"; graj.setAttribute("aria-label", graj.title);
    cisza.textContent = v.muted || !v.volume ? "🔇" : "🔊"; cisza.title = v.muted ? "Włącz dźwięk" : "Wycisz"; cisza.setAttribute("aria-label", cisza.title);
  };
  const skocz = t => {
    t = Math.max(0, Math.min(s.czas - 1, Math.round(t)));
    const w = t - s.od; let jest = false;
    for (let i = 0; i < v.buffered.length; i++) if (w >= v.buffered.start(i) && w < v.buffered.end(i) - .3) jest = true;
    if (jest) v.currentTime = w;                    // ten fragment jest już wczytany
    else { const stoi = v.paused && !v.ended; s.od = t; v.autoplay = !stoi; v.src = s.zrodlo + (t ? "&od=" + t : ""); ramka.classList.add("czeka"); if (!stoi) v.play().catch(() => {}); }
    rysuj();
  };
  const przelacz = () => { if (v.ended) skocz(0); else if (v.paused) v.play().catch(() => {}); else v.pause(); };
  graj.onclick = przelacz; v.onclick = e => { e.stopPropagation(); przelacz(); };
  suwak.oninput = () => { s.ciagnie = true; rysuj(); };
  suwak.onchange = () => { s.ciagnie = false; skocz(+suwak.value); };
  cisza.onclick = () => { v.muted = !v.muted; }; glos.oninput = () => { v.volume = +glos.value; v.muted = false; };
  pelny.onclick = () => { if (document.fullscreenElement) document.exitFullscreen(); else (ramka.requestFullscreen ? ramka.requestFullscreen().catch(() => {}) : v.webkitEnterFullscreen && v.webkitEnterFullscreen()); };
  for (const z of ["timeupdate", "play", "pause", "ended", "volumechange", "seeked", "loadeddata"]) v.addEventListener(z, rysuj);
  for (const z of ["loadeddata", "error", "seeked"]) v.addEventListener(z, () => ramka.classList.remove("czeka"));
  pasek.onclick = pasek.ondblclick = e => e.stopPropagation();    // klik w pasek nie zamyka podglądu
  for (const z of ["pointerdown", "touchstart", "touchmove", "touchend", "wheel"]) pasek.addEventListener(z, e => e.stopPropagation(), {passive: true});
  pasek.addEventListener("keydown", e => {        // strzałki przewijają film, a nie listę zdjęć
    if (e.key === "Escape" || e.key === "Tab") return;
    e.stopPropagation(); if (e.target === suwak && (e.key === "ArrowLeft" || e.key === "ArrowRight")) { e.preventDefault(); skocz(teraz() + (e.key === "ArrowLeft" ? -10 : 10)); }
  });
  rysuj();
}
(() => { const c = document.createElement("style"); c.textContent = `
.fp-ramka{position:relative;display:inline-flex;flex-direction:column;max-width:100%;background:#000;border-radius:8px;overflow:hidden}
.fp-ramka:fullscreen{width:100%;height:100%;border-radius:0}.fp-ramka:fullscreen video{flex:1;min-height:0;max-width:100%!important;max-height:none!important;width:100%;object-fit:contain}
.fp{display:flex;align-items:center;gap:10px;padding:7px 12px;background:#14161c;color:#fff;font:500 13px/1 system-ui,sans-serif}
.fp button{min-width:36px;height:36px;padding:0;border:0;border-radius:8px;background:none;color:#fff;font-size:15px;cursor:pointer}.fp button:hover{background:rgb(255 255 255/.14)}
.fp button:focus-visible,.fp input:focus-visible{outline:2px solid #a78bfa;outline-offset:2px}
.fp input{accent-color:#a78bfa;cursor:pointer;margin:0;height:28px}.fp-suwak{flex:1;min-width:60px}.fp-glos{width:76px}.fp-czas{white-space:nowrap;font-variant-numeric:tabular-nums}
.fp-ramka.czeka::after{content:"";position:absolute;left:50%;top:42%;width:34px;height:34px;margin:-17px;box-sizing:border-box;border:4px solid rgb(255 255 255/.35);border-top-color:#fff;border-radius:50%;animation:fp-obrot .9s linear infinite;pointer-events:none}
@keyframes fp-obrot{to{transform:rotate(360deg)}}
@media (max-width:600px){.fp-glos{display:none}.fp{gap:6px;padding:6px 8px}}`; document.head.append(c); })();
