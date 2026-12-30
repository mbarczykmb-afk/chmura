"""🗺 Podróże na telefonie: mapa dnia ma być w karcie dnia, a nie pod całym planem."""
import re
from pathlib import Path

P = Path(__file__).resolve().parents[1] / "katalogator" / "ui" / "podroze"


def _t(n):
    return (P / n).read_text(encoding="utf-8")


def test_kazdy_dzien_ma_mapke_ktora_otwiera_duza_mape():
    assert "dz-mapka" in _t("dzien.js") and "window.mapkaDnia(day, fotki)" in _t("dzien.js")
    assert "otworzMapeDnia(dayNumber, allMapPoints)" in _t("app.js")
    waski = _t("nowe.css").split("@media (max-width:1023px){")[-1]
    assert "#map-container{order:-1" in waski and ".dz-mapka{position:relative;display:block" in waski
    assert 'id="btn-zamknij-mape"' in _t("index.html")


def test_wstecz_w_aplikacji_zamyka_mape_a_nie_wyprawe():
    wstecz = (P.parents[2] / "android-madera/telefon/src/main/assets/wstecz.js").read_text(encoding="utf-8")
    assert wstecz.index(".dlg-pyt") < wstecz.index("btn-back-to-catalog")
    assert "znak.className = 'dlg-pyt'" in _t("app.js")


def test_trasa_dnia_nie_zalezy_od_pola_daynumber():
    assert not re.search(r"\.dayNumber", _t("trasa.js"))      # zapisane wyprawy go nie mają
