"""Ikona Katalogatora z jednego rysunku (narzedzia/grafika/ikona.webp): Windows, strony programu i aplikacja na Androida."""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

KORZEN = Path(__file__).resolve().parents[1]
ANDROID = KORZEN / "android-madera" / "telefon" / "src" / "main" / "res"
RAMKA = (28, 36, 1220, 1212)   # świecąca ramka na rysunku 1254×1254


def _maska(rozmiar, ramka, promien, rozmycie):
    m = Image.new("L", rozmiar, 0)
    ImageDraw.Draw(m).rounded_rectangle(ramka, promien, fill=255)
    return m.filter(ImageFilter.GaussianBlur(rozmycie))


def main() -> None:
    zrodlo = Image.open(KORZEN / "narzedzia" / "grafika" / "ikona.webp").convert("RGB")
    # pełna ikona: czarne rogi poza ramką są przezroczyste
    cala = zrodlo.convert("RGBA")
    cala.putalpha(_maska(cala.size, RAMKA, 300, 1.5))
    cala = cala.crop(RAMKA)
    bok = max(cala.size)
    duza = Image.new("RGBA", (bok, bok))
    duza.paste(cala, ((bok - cala.width) // 2, (bok - cala.height) // 2))
    duza.resize((256, 256), Image.Resampling.LANCZOS).save(
        KORZEN / "katalogator" / "dane" / "ikona.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    duza.resize((192, 192), Image.Resampling.LANCZOS).save(KORZEN / "katalogator" / "ui" / "ikona.png", optimize=True)
    (ANDROID / "drawable-nodpi").mkdir(parents=True, exist_ok=True)
    duza.resize((256, 256), Image.Resampling.LANCZOS).save(ANDROID / "drawable-nodpi" / "logo.webp", quality=90)
    # Android sam przycina ikonę (koło, kwadrat…): ramka by się ucięła, więc zostaje sam rysunek na ciemnym tle.
    # Rysunek ma 1050 px szerokości i mieści się w bezpiecznym kole 66 dp z płótna 108 dp.
    czarne = Image.new("RGB", zrodlo.size)
    srodek = Image.composite(zrodlo, czarne, _maska(zrodlo.size, (74, 90, 1176, 1150), 230, 14))
    px = 432
    skala = px / 108 * 68 / 1050
    maly = srodek.resize((round(zrodlo.width * skala),) * 2, Image.Resampling.LANCZOS)
    plotno = Image.new("RGB", (px, px))
    plotno.paste(maly, (round(px / 2 - 620 * skala), round(px / 2 - 600 * skala)))   # środek rysunku, nie całego obrazka
    (ANDROID / "mipmap-xxxhdpi").mkdir(parents=True, exist_ok=True)
    plotno.save(ANDROID / "mipmap-xxxhdpi" / "ikona_przod.webp", quality=92)


if __name__ == "__main__":
    main()
