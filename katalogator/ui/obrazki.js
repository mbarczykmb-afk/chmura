// Miniatura, która nie zdążyła powstać (wolny dysk sieciowy), przychodzi jako pusty obrazek 1×1: pytamy o nią ponownie.
// Dzięki temu wczytywane zdjęcia nie zajmują wszystkich połączeń okna z programem (bez_czekania.py).
"use strict";
(() => {
  const MINI = /\/(api\/g\/(miniatura|twarz)|miniatura|miniatura-filmu|podroze\/api\/(library-mini|photo))\?/;
  const PRZERWY = [600, 1200, 2000, 3000, 4000, 5000], NAJWIECEJ = 60;
  document.cookie = "kat_ponawia=1; path=/; SameSite=Strict";      // serwer wie, że ta strona zapyta ponownie
  const src = Object.getOwnPropertyDescriptor(HTMLImageElement.prototype, "src"), pod = new WeakSet();
  function gotowy(e) {
    const im = e.target;
    if (!(im instanceof HTMLImageElement) || !MINI.test(im.src)) return;
    if (im.naturalWidth !== 1 || im.naturalHeight !== 1) { im.classList.remove("czeka-na-plik"); return; }
    e.stopImmediatePropagation();
    const adres = im.src, n = +((adres.match(/[?&]pon=(\d+)/) || [])[1] || 0) + 1;
    im.classList.add("czeka-na-plik");
    if (n > NAJWIECEJ) { im.dispatchEvent(new Event("error")); return; }
    setTimeout(() => {
      if (im.src === adres) src.set.call(im, /[?&]pon=/.test(adres) ? adres.replace(/([?&]pon=)\d+/, "$1" + n) : adres + "&pon=" + n);
    }, PRZERWY[Math.min(n, PRZERWY.length) - 1]);
  }
  document.addEventListener("load", gotowy, true);      // zdarzenia „load” obrazków nie docierają do window
  // obrazek tworzony w skrypcie, jeszcze poza stroną: jego zdarzenia nie docierają do okna
  Object.defineProperty(HTMLImageElement.prototype, "src", {...src, set(a) {
    src.set.call(this, a);
    if (!pod.has(this) && MINI.test(this.src)) { pod.add(this); this.addEventListener("load", gotowy, true); }
  }});
})();
