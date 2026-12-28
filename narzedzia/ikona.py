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


def mala(bok: int) -> Image.Image:
    """Ten sam motyw (folder ze zdjęciem, kartki, fiolet) w wersji na pasek zadań i do kart przeglądarki: bez tła i poświaty,
    z grubymi kształtami, bo pełny rysunek przy 16–48 px zlewa się w ciemną plamę."""
    k = 16
    im = Image.new("RGBA", (64 * k, 64 * k))
    d = ImageDraw.Draw(im)

    def ksztalt(pkt, kolor):
        d.polygon([(x * k, y * k) for x, y in pkt], fill=kolor)

    def ramka(x0, y0, x1, y1, r, kolor):
        d.rounded_rectangle((x0 * k, y0 * k, x1 * k, y1 * k), r * k, fill=kolor)
    ramka(8, 3, 36, 40, 4, "#fff3e0")          # zdjęcie i dokument wystają z folderu
    ramka(12, 7, 32, 24, 2, "#1d5f99")
    ramka(33, 8, 57, 44, 4, "#7c3aed")
    ramka(2, 16, 28, 34, 5, "#c2410c")         # zakładka i tył folderu
    ramka(2, 21, 62, 60, 6, "#c2410c")
    ramka(2, 27, 62, 61, 7, "#ff9a1f")         # przód
    ksztalt([(10, 55), (24, 37), (33, 48), (40, 41), (54, 55)], "#fffaf0")   # góry
    d.ellipse((42 * k, 31 * k, 50 * k, 39 * k), fill="#fffaf0")
    return im.resize((bok, bok), Image.Resampling.LANCZOS)


def main() -> None:
    zrodlo = Image.open(KORZEN / "narzedzia" / "grafika" / "ikona.webp").convert("RGB")
    # pełna ikona: czarne rogi poza ramką są przezroczyste
    cala = zrodlo.convert("RGBA")
    cala.putalpha(_maska(cala.size, RAMKA, 300, 1.5))
    cala = cala.crop(RAMKA)
    bok = max(cala.size)
    duza = Image.new("RGBA", (bok, bok))
    duza.paste(cala, ((bok - cala.width) // 2, (bok - cala.height) // 2))
    # małe rozmiary (pasek zadań, tytuł okna, karta przeglądarki) mają własny, prosty rysunek
    male = [mala(n) for n in (16, 20, 24, 32, 40, 48, 64)]
    duza.resize((256, 256), Image.Resampling.LANCZOS).save(
        KORZEN / "katalogator" / "dane" / "ikona.ico", sizes=[*(m.size for m in male), (128, 128), (256, 256)], append_images=male)
    mala(128).save(KORZEN / "katalogator" / "ui" / "ikona-mala.png", optimize=True)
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
