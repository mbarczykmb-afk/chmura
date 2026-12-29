/* Odbiera motyw od Katalogatora (okno nadrzędne): atrybut data-katalogator-motyw="dark|light" na <html> i zmienne CSS
   --kat-bg, --kat-panel, --kat-fg, --kat-mut, --kat-lin, --kat-akc, --kat-akc-fg. Prosi o nie po załadowaniu, a potem
   dostaje je przy każdej zmianie motywu. Przyjmuje wiadomości tylko od okna nadrzędnego i tylko zmienne --kat-*. */
(function () {
  "use strict";
  // ramka w wersji na iPada (/ipad) to nie okno programu na komputerze: Podróże i wyspy zachowują się tam jak na telefonie
  window.W_OKNIE_PROGRAMU = window.parent !== window && !/[?&]ipad=1/.test(location.search);
  var w = window, doc = document.documentElement, DOZWOLONE = /^--kat-[a-z-]+$/;
  function zastosuj(d) {
    if (!d || d.typ !== "katalogator-motyw") return;
    if (d.motyw === "dark" || d.motyw === "light") doc.setAttribute("data-katalogator-motyw", d.motyw);
    var k = d.kolory || {};
    Object.keys(k).forEach(function (n) {
      if (DOZWOLONE.test(n) && typeof k[n] === "string" && k[n].length < 200) doc.style.setProperty(n, k[n]);
    });
  }
  w.addEventListener("message", function (e) { if (e.source === w.parent) zastosuj(e.data); });
  if (w.W_OKNIE_PROGRAMU) w.parent.postMessage({typ: "katalogator-gotowe"}, "*");
  else {   // samodzielnie (aplikacja na telefonie): motyw systemu
    doc.setAttribute("data-samodzielnie", "");
    var m = w.matchMedia("(prefers-color-scheme: dark)"), ustaw = function () { doc.setAttribute("data-katalogator-motyw", m.matches ? "dark" : "light"); };
    ustaw(); if (m.addEventListener) m.addEventListener("change", ustaw);
  }
})();
