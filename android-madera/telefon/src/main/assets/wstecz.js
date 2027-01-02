// Systemowe „wstecz” na stronach Katalogatora: zamyka to, co jest na wierzchu. Zwraca 1, gdy było co zamknąć.
(() => {
  const e = i => document.getElementById(i);
  const widac = i => { const x = e(i); return !!x && !x.hidden && x.getClientRects().length > 0; };
  const esc = () => document.dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true}));
  if (document.querySelector(".dlg-pyt")) { esc(); return 1; }
  if (document.querySelector("dialog[open]")) { document.querySelector("dialog[open]").close(); return 1; }
  if (typeof wsteczTrasy === "function" && wsteczTrasy()) return 1;      // Wycieczki: z propozycji do ustawień
  if (typeof wrocZMapy === "function" && !widac("pelny") && wrocZMapy()) return 1;      // z mapy do zdjęcia, z którego się przyszło
  if (window.katZeStartu && typeof g !== "undefined" && g.widok === "mapa" && !widac("pelny")) { widok("os"); return 0; }      // mapa otwarta z ekranu Start: wstecz = Start
  for (const [okno, przycisk] of [["eks", "eks-anuluj"], ["nzw", "nzw-anuluj"], ["udo", "udo-zamknij"], ["wybierz", "wyb-anuluj"], ["por", "por-zamknij"], ["ed", "ed-anuluj"],
    ["photo-lightbox-modal", "btn-close-lightbox"], ["photo-upload-modal", "btn-close-photo-modal"], ["booking-modal", "btn-close-booking-modal"],
    ["encrypted-timeline-modal", "btn-close-encrypted-modal"], ["help-modal", "btn-close-help"]])
    if (widac(okno) && e(przycisk)) { e(przycisk).click(); return 1; }
  for (const i of ["dt", "lok", "pelny"]) if (widac(i)) { esc(); return 1; }
  if (widac("menu")) { e("menu").hidden = true; return 1; }
  if (typeof g !== "undefined" && g && g.zazn && typeof widok === "function") {   // Przeglądarka: zaznaczenie, potem powrót na oś czasu
    if (g.zazn.size) { esc(); return 1; }
    if (g.widok !== "os" || (g.zrodlo && g.zrodlo.typ !== "os")) { widok("os"); return 1; }
  }
  if (widac("btn-back-to-catalog")) { e("btn-back-to-catalog").click(); return 1; }
  return 0;
})()
