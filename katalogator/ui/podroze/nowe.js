// Menu „＋ Nowe” w nagłówku: wczytanie pliku Google Timeline, odświeżenie danych i wycieczka ITAKA.
"use strict";
(function () {
  const przycisk = document.getElementById('btn-nowe');
  const lista = document.getElementById('menu-nowe');
  const modal = document.getElementById('nowe-plik-modal');
  if (!przycisk || !lista) return;

  const zamknijMenu = () => { lista.hidden = true; przycisk.setAttribute('aria-expanded', 'false'); };
  const zamknijModal = () => { if (modal) modal.hidden = true; };

  przycisk.addEventListener('click', (e) => {
    e.stopPropagation();
    lista.hidden = !lista.hidden;
    przycisk.setAttribute('aria-expanded', String(!lista.hidden));
  });
  document.addEventListener('click', (e) => { if (!lista.hidden && !lista.contains(e.target)) zamknijMenu(); });
  document.addEventListener('keydown', (e) => {
    if (e.key !== 'Escape') return;
    zamknijMenu(); zamknijModal();
  });
  // każda pozycja menu zamyka menu (jej własna akcja jest podpięta w app.js)
  lista.addEventListener('click', (e) => { if (e.target.closest('.np-poz')) setTimeout(zamknijMenu, 0); });

  const otworzPlik = document.getElementById('nowe-plik');
  if (otworzPlik && modal) otworzPlik.addEventListener('click', () => { modal.hidden = false; });
  const zamknij = document.getElementById('nowe-plik-zamknij');
  if (zamknij) zamknij.addEventListener('click', zamknijModal);
  if (modal) {
    modal.addEventListener('click', (e) => { if (e.target === modal) zamknijModal(); });
    const wejscie = document.getElementById('file-input');
    if (wejscie) wejscie.addEventListener('change', () => setTimeout(zamknijModal, 50));
    const karta = document.getElementById('upload-card');
    if (karta) karta.addEventListener('drop', () => setTimeout(zamknijModal, 50));
  }
})();

// Menu „Więcej” w nagłówku (dawniej drugi pasek nad Podróżami) i opis stanu, który podaje program
(function () {
  const p = document.getElementById('btn-wiecej'), l = document.getElementById('menu-wiecej');
  const zamknij = () => { l.hidden = true; p.setAttribute('aria-expanded', 'false'); };
  if (p && l) {
    if (!window.W_OKNIE_PROGRAMU) l.querySelectorAll('.w-programie').forEach(b => b.remove());
    p.addEventListener('click', e => { e.stopPropagation(); l.hidden = !l.hidden; p.setAttribute('aria-expanded', String(!l.hidden)); });
    document.addEventListener('click', e => { if (!l.hidden && !p.contains(e.target)) zamknij(); });
    document.addEventListener('keydown', e => { if (e.key === 'Escape') zamknij(); });
    l.addEventListener('click', e => { const b = e.target.closest('[data-co]'); if (b) window.parent.postMessage({typ: 'podroze-menu', co: b.dataset.co}, location.origin); });
  }
  if (!window.W_OKNIE_PROGRAMU) return;
  window.addEventListener('message', e => {
    if (e.origin !== location.origin || e.source !== window.parent || !e.data) return;
    if (e.data.typ === 'podroze-opis' && e.data.tekst) { const s = document.getElementById('stan-podrozy'); s.dataset.zProgramu = '1'; s.textContent = e.data.tekst; }
    if (e.data.typ === 'podroze-otworz') { const i = detectedTrips.findIndex(t => String(t.id) === e.data.id); if (i < 0) return; showDetailView(i); if (e.data.co) setTimeout(() => window.akcjaWyprawy && window.akcjaWyprawy(e.data.co), 400); }
  });
  document.addEventListener('keydown', e => { if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === 'k') { e.preventDefault(); window.parent.postMessage('polecenia', location.origin); } });
})();
