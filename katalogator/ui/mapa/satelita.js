// 🛰 Satelita bez dziur i rozsądne przybliżanie po kliknięciu liczby zdjęć. Wspólne dla Przeglądarki, Podróży i wysp.
"use strict";
(() => {
  const ADRES = "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}?blankTile=false";
  const PUNKTY = [[20, 20], [60, 60], [128, 20], [236, 20], [20, 236], [128, 236], [236, 236], [200, 60]];
  // Tam, gdzie nie ma dokładnych zdjęć, Esri zamiast błędu przysyła szary kafel „Map data not yet available”:
  // jednolite tło (ok. 204, 204, 204) poza środkiem z napisem. Prawdziwe zdjęcie tak nie wygląda.
  function pustyKafel(im) {
    try {
      const c = document.createElement("canvas"); c.width = c.height = 256;
      const x = c.getContext("2d", {willReadFrequently: true}); x.drawImage(im, 0, 0, 256, 256);
      return PUNKTY.every(([a, b]) => { const p = x.getImageData(a, b, 1, 1).data; return Math.max(p[0], p[1], p[2]) - Math.min(p[0], p[1], p[2]) < 6 && Math.abs(p[0] - 204) < 8; });
    } catch (e) { return false; }
  }
  const Satelita = L.TileLayer.extend({
    createTile(k, gotowe) {   // brak dokładnego kafla → powiększony fragment z mniejszego przybliżenia (do 6 poziomów wyżej)
      const kafel = document.createElement("div"), roz = this.getTileSize();
      kafel.style.overflow = "hidden"; kafel.setAttribute("role", "presentation");
      const probuj = w => {
        const z = k.z - w, ile = 2 ** w, im = new Image();
        if (w > 6 || z < 0) { gotowe(new Error("brak kafla"), kafel); return; }
        im.crossOrigin = "anonymous"; im.alt = "";
        im.onload = () => {
          if (kafel.dataset.stop) return;
          if (pustyKafel(im)) { probuj(w + 1); return; }
          im.style.cssText = `position:absolute;max-width:none;width:${roz.x * ile}px;height:${roz.y * ile}px;left:${-(((k.x % ile) + ile) % ile) * roz.x}px;top:${-(((k.y % ile) + ile) % ile) * roz.y}px`;
          kafel.replaceChildren(im); gotowe(null, kafel);
        };
        im.onerror = () => { if (!kafel.dataset.stop) probuj(w + 1); };
        im.src = L.Util.template(ADRES, {z, x: Math.floor(k.x / ile), y: Math.floor(k.y / ile)});
      };
      probuj(0);
      return kafel;
    },
    _abortLoading() { for (const n in this._tiles) if (this._tiles[n].coords.z !== this._tileZoom && !this._tiles[n].loaded) { const e = this._tiles[n].el; e.dataset.stop = "1"; e.remove(); delete this._tiles[n]; } },
  });
  L.satelita = opcje => new Satelita(ADRES, {maxZoom: 19, attribution: "Tiles &copy; Esri", ...opcje});

  // Klik w liczbę zdjęć: przybliża do ulicy (17), a zdjęcia z jednego miejsca rozkłada wokół punktu, zamiast wjeżdżać do końca skali.
  const ULICA = 17, ROZLOZ = 60;
  L.klikGrupy = (grupa, mapa) => {
    grupa.options.zoomToBoundsOnClick = grupa.options.spiderfyOnMaxZoom = false;
    grupa.on("clusterclick", e => {
      const c = e.layer, teraz = mapa.getZoom(), cel = Math.min(ULICA, mapa.getBoundsZoom(c.getBounds(), false, L.point(60, 60)));
      if (cel > teraz) mapa.setView(c.getBounds().getCenter(), cel);
      else if (c.getChildCount() <= ROZLOZ || teraz >= mapa.getMaxZoom()) c.spiderfy();
      else mapa.setView(c.getLatLng(), teraz + 1);
    });
    return grupa;
  };
})();
