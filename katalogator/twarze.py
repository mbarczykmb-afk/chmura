"""👤 Osoby: wykrywanie twarzy na zdjęciach i grupowanie ich w osoby — w całości na komputerze, bez chmury.

Trzy silniki do wyboru (⚙ Ustawienia):
• najdokładniejszy (domyślny) — wykrywanie SCRFD-10G, rozpoznawanie AdaFace IR-101 (WebFace12M, IJB-C 97,66%;
  265 MB, pobierany raz z wydania yakhyo/adaface-onnx na GitHubie);
• dokładny — InsightFace buffalo_l (jak w Immich): SCRFD-10G + ArcFace ResNet50 (ok. 190 MB);
• szybki — YuNet (w programie) + SFace (38 MB, z repozytorium OpenCV).
Licencje modeli AdaFace i InsightFace: tylko użytek niekomercyjny (prywatne zdjęcia — tak).
Zmiana silnika: zdjęcia są przeglądane ponownie (w tle, można przerwać), a nowa twarz przejmuje osobę (imię)
od starej twarzy w tym samym miejscu zdjęcia — imiona i połączenia zostają. Dla każdej twarzy zapisujemy wektor cech
i mały wycinek (miniaturę twarzy); twarze o podobnych wektorach łączymy w osoby. Imię nadajesz Ty —
potem zdjęcia danej osoby znajdziesz w widoku „Osoby” albo wpisując imię w wyszukiwarkę.
Dane trzymamy w bazie oglądanej galerii (projektu albo Przeglądarki), obok ulubionych i albumów."""
from __future__ import annotations

import hashlib
import io
import json
import logging
import os
import threading
import time
import urllib.request
import zipfile
from pathlib import Path

from PIL import Image, ImageOps

from . import skaner

LOG = logging.getLogger("katalogator.twarze")

DANE = Path(__file__).with_name("dane") / "twarze"
MODEL_WYKRYWANIA = DANE / "face_detection_yunet_2023mar.onnx"
MODEL_OCZU = DANE / "oczy_ocec_s.onnx"     # OCEC-S (PINTO0309, MIT): czy oko jest otwarte
MODEL_ROZPOZNAWANIA = "face_recognition_sface_2021dec.onnx"
URL_ROZPOZNAWANIA = ("https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/"
                     "face_recognition_sface/face_recognition_sface_2021dec.onnx")
SHA_ROZPOZNAWANIA = "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79"
KATALOG_MODELI: Path | None = None  # <dane programu>/modele — ustawia aplikacja

BOK = 1280          # zdjęcie zmniejszamy do tylu pikseli (szybko, a twarze zostają czytelne)
MIN_TWARZ = 36      # mniejsze twarze (tłum w tle) pomijamy — i tak nie da się ich rozpoznać
PEWNOSC = 0.86      # próg wykrywania YuNet
PODOBNE = 0.40      # cosinus z średnią osoby: od tylu „to ta sama osoba” (SFace: 0.363 = ta sama tożsamość)

URL_BUFFALO = "https://github.com/deepinsight/insightface/releases/download/v0.7/buffalo_l.zip"
URL_ADAFACE = "https://github.com/yakhyo/adaface-onnx/releases/download/weights/"
PLIKI_ADAFACE = {"det_10g.onnx": "5838f7fe053675b1c7a08b633df49e7af5495cee0493c7dcf6697200b85b5b91",
                 "adaface_ir_101.onnx": "f2eb07d03de0af560a82e1214df799fec5e09375d43521e2868f9dc387e5a43e"}
PLIKI_BUFFALO = {"det_10g.onnx": "5838f7fe053675b1c7a08b633df49e7af5495cee0493c7dcf6697200b85b5b91",
                 "w600k_r50.onnx": "4c06341c33c2ca1f86781dab0e829f88ad5b64be9fba56e56bc9ebdefc619e43"}
# dim — długość wektora cech (po niej poznajemy, którym silnikiem policzono twarz); podobne — próg jak PODOBNE
# (ArcFace: jak w Immich, ostrożnie — rozdzieloną osobę łatwo połączyć, złączone różne osoby trudniej rozplątać)
# laczenie — od jakiego średniego podobieństwa dwie grupy to ta sama osoba (zmierzone: obce osoby 0,00 ± 0,06, ta sama 0,6 ± 0,12)
SILNIKI = {"adaface": {"nazwa": "Najdokładniejszy (SCRFD + AdaFace IR-101)", "mb": 265, "dim": 512, "podobne": 0.45, "laczenie": 0.30},
           "sface": {"nazwa": "Szybki (OpenCV YuNet + SFace)", "mb": 38, "dim": 128, "podobne": PODOBNE, "laczenie": 0.36, "wiek": 0.75},
           "arcface": {"nazwa": "Dokładny (InsightFace buffalo_l: SCRFD + ArcFace)", "mb": 190, "dim": 512,
                       "podobne": 0.5, "laczenie": 0.31}}
SILNIK = "adaface"  # wybrany w ustawieniach programu — ustawia aplikacja
PEWNOSC_SCRFD = 0.6
WIEK = 0.60         # tyle podobieństwa uśrednionych twarzy (po co najmniej 8 zdjęć) łączy tę samą osobę z różnych lat
_WZORZEC_ARCFACE = [[38.2946, 51.6963], [73.5318, 51.5014], [56.0252, 71.7366], [41.5493, 92.3655], [70.7299, 92.2041]]

SCHEMAT = """
CREATE TABLE IF NOT EXISTS g_twarze_pliki (sciezka TEXT PRIMARY KEY, mtime REAL NOT NULL, n INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS g_osoby (id INTEGER PRIMARY KEY AUTOINCREMENT, nazwa TEXT NOT NULL DEFAULT '',
                                    ukryta INTEGER NOT NULL DEFAULT 0, okladka INTEGER);
CREATE TABLE IF NOT EXISTS g_twarze (id INTEGER PRIMARY KEY AUTOINCREMENT, sciezka TEXT NOT NULL,
                                     x REAL, y REAL, w REAL, h REAL, wynik REAL, wektor BLOB NOT NULL,
                                     osoba INTEGER, reczna INTEGER NOT NULL DEFAULT 0, miniatura BLOB);
CREATE INDEX IF NOT EXISTS g_twarze_sciezka ON g_twarze(sciezka);
DROP INDEX IF EXISTS g_twarze_osoba;
CREATE INDEX IF NOT EXISTS g_twarze_lista ON g_twarze(osoba, wynik, sciezka);
CREATE TABLE IF NOT EXISTS g_twarze_przod (id INTEGER PRIMARY KEY, przod REAL NOT NULL);
CREATE TABLE IF NOT EXISTS g_twarze_oczy (id INTEGER PRIMARY KEY, oczy REAL NOT NULL);
CREATE TABLE IF NOT EXISTS g_twarze_pary (a INTEGER NOT NULL, b INTEGER NOT NULL, ta_sama INTEGER NOT NULL, PRIMARY KEY (a, b));
CREATE TABLE IF NOT EXISTS g_twarze_meta (klucz TEXT PRIMARY KEY, wartosc TEXT);
CREATE TABLE IF NOT EXISTS g_twarze_cofnij (id INTEGER PRIMARY KEY AUTOINCREMENT, opis TEXT NOT NULL, dane TEXT NOT NULL);
"""

_STANY: dict[str, dict] = {}   # baza → stan zadania (jedno wykrywanie na bazę naraz)
_BLOKADA = threading.Lock()


def dostepne() -> str | None:
    """None, gdy można wykrywać; inaczej powód (brak OpenCV / ONNX Runtime)."""
    try:
        import cv2  # noqa: F401
        import numpy  # noqa: F401
        if SILNIK != "sface":
            import onnxruntime  # noqa: F401
    except ImportError:
        return "Brak modułu OpenCV / ONNX Runtime — zainstaluj nową wersję Katalogatora."
    return None


def _katalog_modeli() -> Path:
    return Path(KATALOG_MODELI or Path.home() / ".katalogator" / "modele")


def model_pobrany(silnik: str | None = None) -> bool:
    if (silnik or SILNIK) == "adaface":
        return all((_katalog_modeli() / "adaface" / n).is_file() for n in PLIKI_ADAFACE)
    if (silnik or SILNIK) == "arcface":
        return all((_katalog_modeli() / "buffalo_l" / n).is_file() for n in PLIKI_BUFFALO)
    return _plik_modelu().is_file()


def _sha(sciezka: Path) -> str:
    h = hashlib.sha256()
    with open(sciezka, "rb") as f:
        for k in iter(lambda: f.read(1 << 20), b""):
            h.update(k)
    return h.hexdigest()


def pobierz_adaface(postep=lambda *_: None) -> Path:
    """Wykrywanie SCRFD i rozpoznawanie AdaFace IR-101 (265 MB, raz) — z wydania na GitHubie; sprawdzamy sumy SHA-256."""
    kat = _katalog_modeli() / "adaface"
    kat.mkdir(parents=True, exist_ok=True)
    for nazwa, sha in PLIKI_ADAFACE.items():
        cel, tmp = kat / nazwa, kat / (nazwa + ".pobieranie")
        if cel.is_file():
            continue
        try:
            with urllib.request.urlopen(URL_ADAFACE + nazwa, timeout=60) as r, open(tmp, "wb") as f:
                razem, n = int(r.headers.get("Content-Length") or 0), 0
                while k := r.read(1 << 20):
                    f.write(k); n += len(k)
                    postep(n, razem)
            if _sha(tmp) != sha:
                raise OSError(f"pobrany model {nazwa} ma złą sumę kontrolną")
            os.replace(tmp, cel)
        finally:
            tmp.unlink(missing_ok=True)
    return kat


def _pola(b: memoryview, od: int, do: int):
    """Pola komunikatu protobuf: (numer, początek, koniec) dla pól z zawartością, (numer, wartość, None) dla liczb."""
    def liczba(i):
        w = p = 0
        while True:
            x = b[i]; i += 1
            w |= (x & 127) << p; p += 7
            if x < 128:
                return w, i
    while od < do:
        klucz, od = liczba(od)
        typ = klucz & 7
        if typ == 0:
            w, od = liczba(od)
            yield klucz >> 3, w, None
        elif typ == 2:
            n, od = liczba(od)
            yield klucz >> 3, od, od + n
            od += n
        else:
            od += 8 if typ == 1 else 4


def _model_szybki(sciezka) -> bytes:
    """Model ONNX z wyzerowanymi mikroskopijnymi wagami (poniżej 1e-15). Na wynik nie mają wpływu, a procesor liczy na nich
    dziesiątki razy wolniej (liczby zdenormalizowane): AdaFace przyspiesza przez to ok. 7 razy, ArcFace 2 razy."""
    import numpy as np
    dane = bytearray(Path(sciezka).read_bytes())
    b = memoryview(dane)
    try:
        for nr, p, k in _pola(b, 0, len(b)):
            if nr != 7 or k is None:            # ModelProto.graph
                continue
            for nr2, p2, k2 in _pola(b, p, k):
                if nr2 != 5 or k2 is None:      # GraphProto.initializer
                    continue
                typ, surowe = 0, None
                for nr3, p3, k3 in _pola(b, p2, k2):
                    if nr3 == 2 and k3 is None:
                        typ = p3
                    elif nr3 == 9 and k3 is not None:
                        surowe = (p3, k3)
                if typ == 1 and surowe:         # float32
                    a = np.frombuffer(b[surowe[0]:surowe[1]], np.dtype("<f4"))
                    a[np.abs(a) < 1e-15] = 0
    except (IndexError, ValueError) as e:       # nieznany układ pliku: model działa, tylko wolniej
        LOG.warning("model %s bez przyspieszenia: %s", sciezka, e)
        return Path(sciezka).read_bytes()
    return bytes(dane)


def pobierz_buffalo(postep=lambda *_: None) -> Path:
    """Modele InsightFace buffalo_l — raz, z oficjalnego wydania na GitHubie (paczka 275 MB, zostają 2 pliki
    ok. 190 MB); sprawdzamy sumy SHA-256 rozpakowanych plików."""
    kat = _katalog_modeli() / "buffalo_l"
    if model_pobrany("arcface"):
        return kat
    kat.mkdir(parents=True, exist_ok=True)
    paczka = kat / "buffalo_l.zip.pobieranie"
    try:
        with urllib.request.urlopen(URL_BUFFALO, timeout=60) as r, open(paczka, "wb") as f:
            razem, n = int(r.headers.get("Content-Length") or 0), 0
            while True:
                k = r.read(1 << 20)
                if not k:
                    break
                f.write(k); n += len(k)
                postep(n, razem)
        with zipfile.ZipFile(paczka) as z:
            for nazwa, sha in PLIKI_BUFFALO.items():
                cel = kat / nazwa
                tmp = cel.with_suffix(".tmp")
                with z.open(nazwa) as zr, open(tmp, "wb") as f:
                    for k in iter(lambda: zr.read(1 << 20), b""):
                        f.write(k)
                if _sha(tmp) != sha:
                    tmp.unlink(missing_ok=True)
                    raise OSError(f"pobrany model {nazwa} ma złą sumę kontrolną")
                os.replace(tmp, cel)
    except zipfile.BadZipFile as e:
        raise OSError(f"uszkodzona paczka modeli ({e})") from e
    finally:
        paczka.unlink(missing_ok=True)
    return kat


def przygotuj(db) -> None:
    db.executescript(SCHEMAT)


def _plik_modelu() -> Path:
    return _katalog_modeli() / MODEL_ROZPOZNAWANIA


def pobierz_model(postep=lambda *_: None) -> Path:
    """Model rozpoznawania (38 MB) — raz, z oficjalnego repozytorium OpenCV; sprawdzamy sumę SHA-256."""
    cel = _plik_modelu()
    if cel.is_file():
        return cel
    cel.parent.mkdir(parents=True, exist_ok=True)
    tmp = cel.with_suffix(".pobieranie")
    h = hashlib.sha256()
    with urllib.request.urlopen(URL_ROZPOZNAWANIA, timeout=60) as r, open(tmp, "wb") as f:
        razem, n = int(r.headers.get("Content-Length") or 0), 0
        while True:
            k = r.read(1 << 20)
            if not k:
                break
            f.write(k); h.update(k); n += len(k)
            postep(n, razem)
    if h.hexdigest() != SHA_ROZPOZNAWANIA:
        tmp.unlink(missing_ok=True)
        raise OSError("pobrany model ma złą sumę kontrolną")
    os.replace(tmp, cel)
    return cel


def na_wprost(pkt) -> float:
    """0–1: jak bardzo twarz patrzy w obiektyw. pkt: oko lewe i prawe (na obrazie), nos, kąciki ust lewy i prawy."""
    import numpy as np
    p = np.asarray(pkt, np.float64).reshape(5, 2)
    os_oczu = p[1] - p[0]
    d = float(np.hypot(*os_oczu))
    if d < 1e-6 or os_oczu[0] <= 0:   # punkty na odwrót — profil albo głowa do góry nogami
        return 0.0
    u = os_oczu / d
    v = np.array([-u[1], u[0]])       # w dół twarzy
    oczy, usta = (p[0] + p[1]) / 2, (p[3] + p[4]) / 2
    wys = float((usta - oczy) @ v)
    if wys <= 0:
        return 0.0
    bok = abs(float((p[2] - (oczy + usta) / 2) @ u)) / d                 # nos obok osi twarzy = głowa w bok
    waska = min(1.0, d / wys / 0.75)                                     # z profilu oczy zbliżają się do siebie
    gora = abs(float((p[2] - oczy) @ v) / wys - 0.5)                     # nos za wysoko / nisko = głowa w górę lub w dół
    przechyl = abs(float(np.degrees(np.arctan2(u[1], u[0])))) / 90
    return max(0.0, 1 - 2.2 * bok) * waska * max(0.0, 1 - 1.5 * gora) * max(0.0, 1 - 0.7 * przechyl)


def _jakosc(przod: float, wycinek) -> float:
    """Na wprost × czytelność miniatury: mała albo rozmyta twarz przegrywa z wyraźną."""
    import cv2
    import numpy as np
    szary = np.asarray(wycinek.convert("L"))
    ostrosc = float(cv2.Laplacian(cv2.resize(szary, (112, 112)), cv2.CV_64F).var())
    return przod * (0.5 + 0.5 * min(1.0, max(wycinek.size) / 130)) * (0.6 + 0.4 * min(1.0, ostrosc / 150))


OCZY_OTWARTE = 0.5    # od tylu oboje oczu na pewno otwarte; poniżej bywają też otwarte, ale zmrużone, w cieniu albo za ciemnymi szkłami
_WYCINKI_OKA = ((0.6, 0.3), (0.75, 0.35), (0.9, 0.45))   # szerokość i wysokość w odległościach między oczami; średnia z trzech jest pewniejsza


class _Oczy:
    """0–1: czy oboje oczu są otwarte (gorsze z dwojga). Liczone z miniatury 160 px i punktów oczu."""

    def __init__(self):
        import cv2
        import numpy as np
        # z pamięci, nie ze ścieżki: OpenCV w Windows nie otwiera ścieżek z polskimi literami
        self.cv2, self.siec = cv2, cv2.dnn.readNetFromONNX(np.frombuffer(MODEL_OCZU.read_bytes(), np.uint8))

    def ocen(self, rgb, pkt) -> float:
        import numpy as np
        p = np.asarray(pkt, np.float64).reshape(5, 2)[:2]
        d = float(np.hypot(*(p[1] - p[0])))
        if d < 6:
            return 0.0
        u, obraz = (p[1] - p[0]) / d, np.asarray(rgb)
        obrot, oczy = np.array([[u[0], u[1]], [-u[1], u[0]]]), []
        for szer, wys in _WYCINKI_OKA:
            a = np.diag([40 / (szer * d), 24 / (wys * d)]) @ obrot
            for q in p:
                m = np.hstack([a, (np.array([20.0, 12.0]) - a @ q)[:, None]])
                oczy.append(self.cv2.warpAffine(obraz, m, (40, 24), flags=self.cv2.INTER_LINEAR, borderMode=self.cv2.BORDER_REPLICATE))
        self.siec.setInput(np.stack(oczy).astype(np.float32).transpose(0, 3, 1, 2) / 255)
        return float(self.siec.forward().reshape(-1, 2).mean(0).min())

    def z_twarzy(self, wyc, pkt, x0: float, y0: float, skala: float) -> float:
        """Jak `ocen`, gdy punkty są w pikselach dużego zdjęcia: (x0, y0) to róg wycinka, a `skala` jego zmniejszenie."""
        import numpy as np
        return self.ocen(wyc, (np.asarray(pkt, np.float64).reshape(5, 2) - [x0, y0]) * skala)


def _obraz(sciezka: str):
    """Zdjęcie jako tablica BGR (OpenCV), zmniejszone do BOK, z obrotem z EXIF."""
    import numpy as np
    with Image.open(sciezka) as im:
        try:
            im.draft("RGB", (BOK, BOK))  # JPEG: dekodowanie od razu w mniejszej skali — kilka razy szybciej
        except Exception:  # noqa: BLE001
            pass
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((BOK, BOK))
        return np.ascontiguousarray(np.asarray(im)[:, :, ::-1]), im


class _Silnik:
    def __init__(self, model_rozp: Path):
        import cv2
        self.cv2 = cv2
        self.oczy = _Oczy()
        self.det = cv2.FaceDetectorYN.create(str(MODEL_WYKRYWANIA), "", (320, 320), PEWNOSC, 0.3, 50)
        self.rec = cv2.FaceRecognizerSF.create(str(model_rozp), "")

    def twarze(self, sciezka: str, obraz=None) -> list[dict]:
        import numpy as np
        bgr, rgb = obraz or _obraz(sciezka)
        h, w = bgr.shape[:2]
        self.det.setInputSize((w, h))
        _, wyn = self.det.detect(bgr)
        out = []
        for f in (wyn if wyn is not None else []):
            x, y, fw, fh = (float(v) for v in f[:4])
            if min(fw, fh) < MIN_TWARZ:
                continue
            cecha = self.rec.feature(self.rec.alignCrop(bgr, f)).flatten().astype(np.float32)
            cecha /= (np.linalg.norm(cecha) or 1.0)
            m = max(fw, fh) * 0.25  # wycinek z marginesem — miniatura w widoku „Osoby”
            wyc = rgb.crop((max(0, int(x - m)), max(0, int(y - m)), min(w, int(x + fw + m)), min(h, int(y + fh + m))))
            szer = wyc.width
            wyc.thumbnail((160, 160))
            buf = io.BytesIO(); wyc.save(buf, "JPEG", quality=85)
            out.append({"x": x / w, "y": y / h, "w": fw / w, "h": fh / h, "wynik": float(f[14]),
                        "oczy": self.oczy.z_twarzy(wyc, f[4:14], max(0, int(x - m)), max(0, int(y - m)), wyc.width / max(1, szer)),
                        "przod": _jakosc(na_wprost(f[4:14]), wyc),
                        "wektor": cecha.tobytes(), "miniatura": buf.getvalue()})
        return out


class _SilnikArcFace:
    """InsightFace buffalo_l przez ONNX Runtime: SCRFD (twarze + 5 punktów) → wyrównanie do 112×112 → ArcFace."""
    WEJSCIE = 640
    PLIK, RGB = "w600k_r50.onnx", True

    def __init__(self, kat: Path):
        import cv2
        import onnxruntime as ort
        self.cv2 = cv2
        opcje = ort.SessionOptions()
        opcje.log_severity_level = 3
        # przegląd całej biblioteki trwa godzinami — zostawiamy część procesora, żeby dało się normalnie pracować
        opcje.intra_op_num_threads = max(1, (os.cpu_count() or 2) // 2)
        opcje.add_session_config_entry("session.intra_op.allow_spinning", "0")
        self.oczy = _Oczy()
        self.det = ort.InferenceSession(_model_szybki(kat / "det_10g.onnx"), opcje, providers=["CPUExecutionProvider"])
        self.rec = ort.InferenceSession(_model_szybki(kat / self.PLIK), opcje, providers=["CPUExecutionProvider"])
        self._kotwice: dict = {}

    def _wykryj(self, bgr):
        import numpy as np
        cv2, rozm = self.cv2, self.WEJSCIE
        h, w = bgr.shape[:2]
        skala = rozm / max(h, w)
        mala = cv2.resize(bgr, (max(1, int(w * skala)), max(1, int(h * skala))))
        plotno = np.zeros((rozm, rozm, 3), np.uint8)
        plotno[:mala.shape[0], :mala.shape[1]] = mala
        blob = cv2.dnn.blobFromImage(plotno, 1.0 / 128, (rozm, rozm), (127.5, 127.5, 127.5), swapRB=True)
        wy = self.det.run(None, {self.det.get_inputs()[0].name: blob})
        ramki, wyniki, punkty = [], [], []
        for i, krok in enumerate((8, 16, 32)):
            s, b, k = wy[i][:, 0], wy[i + 3] * krok, wy[i + 6] * krok
            klucz = (rozm // krok, krok)
            if klucz not in self._kotwice:
                n = rozm // krok
                srodki = (np.stack(np.mgrid[:n, :n][::-1], axis=-1).astype(np.float32) * krok).reshape(-1, 2)
                self._kotwice[klucz] = np.repeat(srodki, 2, axis=0)  # 2 kotwice na punkt siatki
            c = self._kotwice[klucz]
            ok = np.where(s >= PEWNOSC_SCRFD)[0]
            ramki.append(np.hstack([c[ok] - b[ok, :2], c[ok] + b[ok, 2:]]))
            punkty.append(np.stack([c[ok, 0:1] + k[ok, 0::2], c[ok, 1:2] + k[ok, 1::2]], axis=-1))
            wyniki.append(s[ok])
        ramki, wyniki, punkty = np.vstack(ramki) / skala, np.concatenate(wyniki), np.vstack(punkty) / skala
        zostaw = cv2.dnn.NMSBoxes([[float(x1), float(y1), float(x2 - x1), float(y2 - y1)] for x1, y1, x2, y2 in ramki],
                                  [float(v) for v in wyniki], PEWNOSC_SCRFD, 0.4)
        zostaw = np.array(zostaw).flatten() if len(zostaw) else []
        return [(ramki[j], float(wyniki[j]), punkty[j]) for j in zostaw]

    def _cecha(self, bgr, pkt):
        import numpy as np
        cv2 = self.cv2
        m, _ = cv2.estimateAffinePartial2D(pkt.astype(np.float32), np.array(_WZORZEC_ARCFACE, np.float32),
                                           method=cv2.LMEDS)
        twarz = cv2.warpAffine(bgr, m, (112, 112), borderValue=0.0)
        blob = cv2.dnn.blobFromImage(twarz, 1.0 / 127.5, (112, 112), (127.5, 127.5, 127.5), swapRB=self.RGB)
        v = self.rec.run(None, {self.rec.get_inputs()[0].name: blob})[0].flatten().astype(np.float32)
        return v / (np.linalg.norm(v) or 1.0)

    def twarze(self, sciezka: str, obraz=None) -> list[dict]:
        bgr, rgb = obraz or _obraz(sciezka)
        h, w = bgr.shape[:2]
        out = []
        for (x1, y1, x2, y2), wynik, pkt in self._wykryj(bgr):
            x, y, fw, fh = max(0.0, float(x1)), max(0.0, float(y1)), float(x2 - x1), float(y2 - y1)
            if min(fw, fh) < MIN_TWARZ:
                continue
            m = max(fw, fh) * 0.25
            wyc = rgb.crop((max(0, int(x - m)), max(0, int(y - m)), min(w, int(x + fw + m)), min(h, int(y + fh + m))))
            szer = wyc.width
            wyc.thumbnail((160, 160))
            buf = io.BytesIO(); wyc.save(buf, "JPEG", quality=85)
            out.append({"x": x / w, "y": y / h, "w": fw / w, "h": fh / h, "wynik": wynik,
                        "oczy": self.oczy.z_twarzy(wyc, pkt, max(0, int(x - m)), max(0, int(y - m)), wyc.width / max(1, szer)),
                        "przod": _jakosc(na_wprost(pkt), wyc),
                        "wektor": self._cecha(bgr, pkt).tobytes(), "miniatura": buf.getvalue()})
        return out


class _SilnikAdaFace(_SilnikArcFace):
    """AdaFace IR-101 (WebFace12M): głębsza sieć uczona z uwzględnieniem jakości zdjęcia — lepsza dla twarzy małych, rozmytych
    i ciemnych. To samo wykrywanie i wyrównanie co ArcFace, kolory w kolejności BGR."""
    PLIK, RGB = "adaface_ir_101.onnx", False


def _iou(a, b) -> float:
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[0] + a[2], b[0] + b[2]), min(a[1] + a[3], b[1] + b[3])
    wsp = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    suma = a[2] * a[3] + b[2] * b[3] - wsp
    return wsp / suma if suma > 0 else 0.0


def _zapisz_twarze(db, sc: str, lista: list[dict], dim: int) -> None:
    """Nowe twarze pliku. Stare twarze z innego silnika (zmiana silnika) — ich osobę (imię) i ręczne decyzje
    przejmuje nowa twarz w tym samym miejscu zdjęcia, potem znikają. Ręczne przypisania z tego samego silnika
    zostają, jak dotąd."""
    stare = db.execute("SELECT id, x, y, w, h, osoba, reczna, length(wektor) dl FROM g_twarze WHERE sciezka=?",
                       (sc,)).fetchall()
    inne = [r for r in stare if r["dl"] != dim * 4]
    # zdjęcie czytane od nowa tym samym silnikiem: wybrana miniatura osoby przechodzi na tę samą twarz
    okladki = [(r, o[0]) for r in stare if r["dl"] == dim * 4 and not r["reczna"]
               for o in db.execute("SELECT id FROM g_osoby WHERE okladka=?", (r["id"],)).fetchall()]
    db.execute("DELETE FROM g_twarze WHERE sciezka=? AND reczna=0 AND length(wektor)=?", (sc, dim * 4))
    uzyte = set()
    for t in lista:
        osoba, reczna, stara = None, 0, None
        if inne:
            naj = max(inne, key=lambda r: _iou((t["x"], t["y"], t["w"], t["h"]), (r["x"], r["y"], r["w"], r["h"])))
            if naj["id"] not in uzyte and _iou((t["x"], t["y"], t["w"], t["h"]), (naj["x"], naj["y"], naj["w"], naj["h"])) >= 0.3:
                uzyte.add(naj["id"]); osoba, reczna, stara = naj["osoba"], naj["reczna"], naj["id"]
        nowa = db.execute("INSERT INTO g_twarze (sciezka, x, y, w, h, wynik, wektor, miniatura, osoba, reczna) "
                          "VALUES (?,?,?,?,?,?,?,?,?,?)", (sc, t["x"], t["y"], t["w"], t["h"], t["wynik"], t["wektor"],
                                                           t["miniatura"], osoba, reczna)).lastrowid
        if t.get("przod") is not None:
            db.execute("INSERT OR REPLACE INTO g_twarze_przod VALUES (?,?)", (nowa, t["przod"]))
        if t.get("oczy") is not None:
            db.execute("INSERT OR REPLACE INTO g_twarze_oczy VALUES (?,?)", (nowa, t["oczy"]))
        for r, o in okladki:
            if _iou((t["x"], t["y"], t["w"], t["h"]), (r["x"], r["y"], r["w"], r["h"])) >= 0.5:
                db.execute("UPDATE g_osoby SET okladka=? WHERE id=?", (nowa, o))
                db.execute("UPDATE g_twarze SET osoba=coalesce(osoba, ?) WHERE id=?", (o, nowa))
        if stara is not None:
            db.execute("UPDATE g_osoby SET okladka=? WHERE okladka=?", (nowa, stara))
            for k_ in ("a", "b"):   # Twoje „ta sama / różne osoby” przechodzi na nową twarz
                db.execute(f"UPDATE OR IGNORE g_twarze_pary SET {k_}=? WHERE {k_}=?", (nowa, stara))
    if inne:
        db.execute(f"DELETE FROM g_twarze WHERE id IN ({','.join('?' * len(inne))})", [r["id"] for r in inne])


def stan(baza) -> dict:
    with _BLOKADA:
        return dict(_STANY.get(str(baza)) or {"trwa": False})


def przerwij(baza) -> None:
    with _BLOKADA:
        s = _STANY.get(str(baza))
        if s:
            s["przerwij"] = True


def start(galeria) -> str | None:
    """Wykrywanie twarzy w tle na zdjęciach z zakresu galerii, których jeszcze nie przejrzano (albo zmienionych)."""
    powod = dostepne()
    if powod:
        return powod
    k = str(galeria.baza)
    with _BLOKADA:
        if (_STANY.get(k) or {}).get("trwa"):
            return None  # już trwa
        _STANY[k] = {"trwa": True, "zrobione": 0, "wszystkie": 0, "twarzy": 0, "komunikat": "Przygotowuję…",
                     "blad": "", "przerwij": False, "start": time.time()}
    threading.Thread(target=_praca, args=(galeria,), daemon=True, name="twarze").start()
    return None


def _ustaw(k: str, **z) -> bool:
    with _BLOKADA:
        s = _STANY[k]
        s.update(z)
        return not s.get("przerwij")


def _z_wyprzedzeniem(lista, watkow: int = 3):
    """(ścieżka, mtime, obraz albo błąd): następne zdjęcia czytają się z dysku, gdy model liczy bieżące."""
    from collections import deque
    from concurrent.futures import ThreadPoolExecutor

    def czytaj(sc):
        try:
            return _obraz(sc)
        except Exception as e:  # noqa: BLE001
            return e
    with ThreadPoolExecutor(watkow, thread_name_prefix="twarze-czytanie") as pula:
        kolejka, it = deque(), iter(lista)
        try:
            while True:
                while len(kolejka) < watkow * 2 and (x := next(it, None)):
                    kolejka.append((x[0], x[1], pula.submit(czytaj, x[0])))
                if not kolejka:
                    return
                sc, mt, f = kolejka.popleft()
                yield sc, mt, f.result()
        finally:
            for _, _, f in kolejka:
                f.cancel()


def do_odswiezenia(galeria) -> bool:
    """Czy widok Osoby był używany i czeka go praca: nowy silnik, nowy sposób łączenia albo nieprzejrzane zdjęcia."""
    db = galeria._db()
    try:
        przygotuj(db)
        if not db.execute("SELECT 1 FROM g_twarze LIMIT 1").fetchone():
            return False
        meta = dict(db.execute("SELECT klucz, wartosc FROM g_twarze_meta").fetchall())
        if (meta.get("silnik") or "sface") != SILNIK or meta.get("grupowanie") != f"{GRUPOWANIE}/{SILNIK}":
            return True
        w, arg = galeria._warunek()
        return bool(db.execute(f"SELECT 1 FROM pliki WHERE rodzaj='zdjecie' {w} AND sciezka NOT IN (SELECT sciezka FROM g_twarze_pliki) LIMIT 1", arg).fetchone())
    finally:
        db.close()


_PRZOD_TRWA: set[str] = set()


def policz_na_wprost(galeria, w_tle: bool = True) -> None:
    """Twarze znalezione przez starsze wersje: ustawienie głowy i oczy oceniamy z miniatur zapisanych w bazie, bez czytania zdjęć."""
    k = str(galeria.baza)
    if dostepne():
        return
    with _BLOKADA:
        if k in _PRZOD_TRWA:
            return
        _PRZOD_TRWA.add(k)

    def praca():
        import cv2
        import numpy as np
        try:
            db = galeria._db()
            try:
                przygotuj(db)
                if db.execute("SELECT 1 FROM g_osoby WHERE nazwa='Bez imienia'").fetchone():   # okno ✎ Imię podpowiadało ten napis jako imię
                    db.execute("UPDATE g_osoby SET nazwa='' WHERE nazwa='Bez imienia'"); db.commit()
                wg: dict[int, list] = {}
                for o, id_, przod, gotowe in db.execute(
                    """SELECT t.osoba, t.id, p.przod, e.id FROM g_twarze t INDEXED BY g_twarze_lista LEFT JOIN g_twarze_przod p ON p.id=t.id
                       LEFT JOIN g_twarze_oczy e ON e.id=t.id WHERE t.osoba > 0"""):
                    wg.setdefault(o, []).append((-(przod if przod is not None else 1), id_, przod is not None, gotowe is not None))
                # najpierw po 20 najlepszych twarzy każdej osoby (od tych z największą liczbą zdjęć): miniatury poprawiają się od razu
                kolejka = []
                for l_ in wg.values():
                    kolejka += [(i // 20, -len(l_), id_, p) for i, (_, id_, p, e) in enumerate(sorted(l_)) if not (p and e)]
                kolejka.sort()
                z_przodem = {x[2] for x in kolejka if x[3]}
                kolejka = [x[2] for x in kolejka]
                if not kolejka:
                    return
                oczy = _Oczy()
                t0, det = time.time(), cv2.FaceDetectorYN.create(str(MODEL_WYKRYWANIA), "", (160, 160), 0.5, 0.3, 20)
                for i in range(0, len(kolejka), 200):
                    czesc, wyn, wyn_o = kolejka[i:i + 200], [], []
                    for id_, dane in db.execute(f"SELECT id, miniatura FROM g_twarze WHERE id IN ({','.join('?' * len(czesc))})", czesc).fetchall():
                        przod, o_ = _oceny_z_miniatury(det, oczy, dane, np)
                        wyn_o.append((id_, o_))
                        if id_ not in z_przodem:
                            wyn.append((id_, przod))
                    db.executemany("INSERT OR REPLACE INTO g_twarze_przod VALUES (?,?)", wyn)
                    db.executemany("INSERT OR REPLACE INTO g_twarze_oczy VALUES (?,?)", wyn_o)
                    db.commit()
                    time.sleep(0.05)  # program ma w tym czasie działać normalnie
                LOG.info("Osoby: ustawienie twarzy i oczy ocenione (%d) w %.0f s", len(kolejka), time.time() - t0)
            finally:
                db.close()
        except Exception:  # noqa: BLE001 — bez tego zostaje najwyraźniejsza twarz, jak dotąd
            LOG.exception("Osoby: nie udało się policzyć ustawienia twarzy")
        finally:
            with _BLOKADA:
                _PRZOD_TRWA.discard(k)
    if w_tle:
        threading.Thread(target=praca, daemon=True, name="twarze-na-wprost").start()
    else:
        praca()


def _oceny_z_miniatury(det, oczy, dane, np) -> tuple[float, float]:
    """(na wprost, oczy otwarte) z miniatury zapisanej w bazie."""
    try:
        with Image.open(io.BytesIO(dane)) as im:
            im = im.convert("RGB")
            skala = 160 / max(im.size)
            bgr = np.ascontiguousarray(np.asarray(im.resize((max(1, round(im.width * skala)), max(1, round(im.height * skala)))))[:, :, ::-1])
            det.setInputSize((bgr.shape[1], bgr.shape[0]))
            _, wyn = det.detect(bgr)
            if wyn is None or not len(wyn):
                return 0.0, 0.0
            f = max(wyn, key=lambda x: x[2] * x[3])
            return _jakosc(na_wprost(f[4:14]), im), oczy.ocen(bgr[:, :, ::-1].copy(), f[4:14])
    except Exception:  # noqa: BLE001 — uszkodzona miniatura
        return 0.0, 0.0


def _praca(galeria) -> None:
    k = str(galeria.baza)
    wybrany = SILNIK if SILNIK in SILNIKI else "sface"
    dim = SILNIKI[wybrany]["dim"]
    try:
        komunikat = (lambda n, r: _ustaw(k, komunikat=f"Pobieram model rozpoznawania twarzy (raz): "
                                                     f"{n // 1048576} z {max(1, r // 1048576)} MB"))
        try:
            model = {"adaface": pobierz_adaface, "arcface": pobierz_buffalo}.get(wybrany, pobierz_model)(komunikat)
        except OSError as e:
            _ustaw(k, trwa=False, blad=f"Nie udało się pobrać modelu rozpoznawania twarzy ({e}). "
                                       "Sprawdź internet i spróbuj ponownie — potrzebny tylko raz.")
            return
        db = galeria._db()
        try:
            przygotuj(db)
            meta = dict(db.execute("SELECT klucz, wartosc FROM g_twarze_meta").fetchall())
            poprzedni = meta.get("silnik") or "sface"
            # nowy sposób łączenia działa od razu na twarzach, które już są — zanim nowy silnik przejrzy wszystkie zdjęcia
            if meta.get("grupowanie") != f"{GRUPOWANIE}/{poprzedni}" and poprzedni in SILNIKI:
                _ustaw(k, komunikat="Łączę rozdzielone osoby…")
                w = uporzadkuj(db, lambda s: _ustaw(k, komunikat=s), poprzedni)
                LOG.info("Osoby: nowy podział (%s): %s", poprzedni, w)
            if poprzedni != wybrany:  # zmiana silnika: wszystkie zdjęcia od nowa (imiona przechodzą na nowe twarze)
                db.execute("DELETE FROM g_twarze_pliki")
                db.execute("INSERT OR REPLACE INTO g_twarze_meta VALUES ('silnik', ?)", (wybrany,))
                db.commit()
            w, arg = galeria._warunek()
            znane = {r[0]: r[1] for r in db.execute("SELECT sciezka, mtime FROM g_twarze_pliki")}
            do_zrobienia = [(r[0], r[1]) for r in db.execute(
                f"SELECT sciezka, mtime FROM pliki WHERE rodzaj='zdjecie' {w} ORDER BY data DESC", arg)
                if znane.get(r[0]) is None or abs((znane.get(r[0]) or 0) - (r[1] or 0)) > 1]
            _ustaw(k, wszystkie=len(do_zrobienia), liczy_od=time.time(), komunikat="Szukam twarzy na zdjęciach…")
            silnik = None
            if do_zrobienia:
                silnik = {"adaface": _SilnikAdaFace, "arcface": _SilnikArcFace}.get(wybrany, _Silnik)(model)
            twarzy, ostatni_zapis = 0, time.time()
            for i, (sc, mt, obraz) in enumerate(_z_wyprzedzeniem(do_zrobienia), 1):
                try:
                    if isinstance(obraz, Exception):
                        raise obraz
                    lista = silnik.twarze(sc, obraz)
                except Exception as e:  # noqa: BLE001 — uszkodzony / nieobsługiwany plik: pomijamy
                    LOG.debug("twarze: %s — %s", sc, e)
                    lista = []
                _zapisz_twarze(db, sc, lista, dim)
                db.execute("INSERT OR REPLACE INTO g_twarze_pliki VALUES (?,?,?)", (sc, mt or 0, len(lista)))
                twarzy += len(lista)
                # zapis od razu: transakcja nie wisi otwarta, gdy czytamy kolejne zdjęcie z NAS-a („database is locked”)
                db.commit()
                # grupowanie wczytuje wszystkie wektory — rzadko, a nie co 3 s
                if time.time() - ostatni_zapis > (60 if i < 3000 else 300):
                    grupuj(db)
                    db.commit(); ostatni_zapis = time.time()
                if not _ustaw(k, zrobione=i, twarzy=twarzy):
                    db.commit(); grupuj(db)
                    _ustaw(k, trwa=False, komunikat="Przerwano — znalezione osoby już są widoczne.")
                    return
            db.commit()
            grupuj(db)
            if twarzy or not do_zrobienia and meta.get("grupowanie") != f"{GRUPOWANIE}/{wybrany}":
                _ustaw(k, komunikat="Łączę twarze w osoby…")
                LOG.info("Osoby: podział (%s): %s", wybrany, uporzadkuj(db, lambda s: _ustaw(k, komunikat=s)))
            _ustaw(k, trwa=False, komunikat=f"Gotowe — przejrzano {len(do_zrobienia)} zdjęć, nowych twarzy: {twarzy}.")
        finally:
            db.close()
    except Exception as e:  # noqa: BLE001
        LOG.exception("twarze: błąd")
        _ustaw(k, trwa=False, blad=str(e))


def grupuj(db) -> int:
    """Szybko, w trakcie przeglądania zdjęć: twarze bez osoby → do najbardziej podobnej osoby (średni wektor) albo nowa osoba.
    Ostateczny podział robi na koniec `uporzadkuj`. Twarze odłączone ręcznie (reczna=1, osoba NULL) zostają bez osoby."""
    import numpy as np
    sil = SILNIKI.get(SILNIK, SILNIKI["sface"])
    dim, prog = sil["dim"], sil["podobne"]
    # tylko wektory bieżącego silnika (w trakcie zmiany silnika w bazie są jeszcze twarze starego)
    nowe = db.execute("SELECT id, wektor FROM g_twarze WHERE osoba IS NULL AND reczna=0 AND length(wektor)=? ORDER BY id",
                      (dim * 4,)).fetchall()
    if not nowe:
        return 0
    srodki: dict[int, list] = {}  # osoba → [suma wektorów, liczba]
    for o, v in db.execute("SELECT osoba, wektor FROM g_twarze WHERE osoba IS NOT NULL AND length(wektor)=?", (dim * 4,)):
        s = srodki.setdefault(o, [np.zeros(dim, np.float32), 0])
        s[0] += np.frombuffer(v, np.float32); s[1] += 1
    ids = list(srodki)
    # miejsce na nowe osoby od razu — dokładanie po jednym wierszu kopiowało całą macierz za każdym razem
    macierz = np.zeros((len(ids) + len(nowe), dim), np.float32)
    for i, o in enumerate(ids):
        macierz[i] = srodki[o][0] / (np.linalg.norm(srodki[o][0]) or 1)
    for tid, v in nowe:
        wek = np.frombuffer(v, np.float32)
        j = -1
        if ids:
            pod = macierz[:len(ids)] @ wek
            j = int(pod.argmax())
            if pod[j] < prog:
                j = -1
        if j < 0:
            o = db.execute("INSERT INTO g_osoby (nazwa) VALUES ('')").lastrowid
            srodki[o] = [np.zeros(dim, np.float32), 0]
            j = len(ids); ids.append(o)
        s = srodki[ids[j]]
        s[0] += wek; s[1] += 1
        macierz[j] = s[0] / (np.linalg.norm(s[0]) or 1)
        db.execute("UPDATE g_twarze SET osoba=? WHERE id=?", (ids[j], tid))
    db.commit()
    return len(nowe)


def polacz_grupy(wektory, grupa, prog: float, imiona=None, zdjecia=None, rozne=(), kawalek: int = 10000, wiek: float = WIEK):
    """Łączy twarze w osoby metodą średnich połączeń (UPGMA): podobieństwo dwóch grup to średnia z podobieństw wszystkich par
    twarzy. Średnia z wielu par mało się myli — obce osoby wychodzą blisko zera, a ta sama osoba sprzed lat wyraźnie wyżej.
    W każdej rundzie scalamy grupy, które są dla siebie nawzajem najbliższe; wynik nie zależy od kolejności zdjęć.

    wektory — n×dim, znormalizowane; grupa — początkowe numery grup (0…); imiona — {grupa: osoba}: grup z różnymi imionami
    nie łączymy; zdjecia — numer zdjęcia każdej twarzy: kto stale jest obok kogoś na zdjęciach, jest kimś innym;
    rozne — pary twarzy, o których powiedziałeś „to różne osoby”. Zwraca numer grupy każdej twarzy."""
    import numpy as np
    wektory, grupa = np.asarray(wektory, np.float32), np.asarray(grupa, np.int64)
    if not len(grupa):
        return grupa
    imiona, m = dict(imiona or {}), int(grupa.max()) + 1
    kol = np.argsort(grupa, kind="stable")
    g_, gdzie = np.unique(grupa[kol], return_index=True)
    srednie = np.zeros((m, wektory.shape[1]), np.float32)
    srednie[g_] = np.add.reduceat(wektory[kol], gdzie, axis=0)
    licz = np.maximum(np.bincount(grupa, minlength=m), 1).astype(np.float32)
    srednie /= licz[:, None]
    rodzic, zywe = np.arange(m), np.zeros(m, bool)
    zywe[g_] = True
    zdj: dict[int, set] = {}
    if zdjecia is not None:
        for x, z in zip(grupa.tolist(), np.asarray(zdjecia).tolist()):
            zdj.setdefault(x, set()).add(z)
    zakaz: dict[int, set] = {}

    def zabron(a: int, b: int) -> None:
        zakaz.setdefault(a, set()).add(b); zakaz.setdefault(b, set()).add(a)
    for a, b in rozne:
        if grupa[a] != grupa[b]:
            zabron(int(grupa[a]), int(grupa[b]))

    def wolno(a: int, b: int) -> bool:
        if imiona.get(a) and imiona.get(b) and imiona[a] != imiona[b]:
            return False
        za, zb = zdj.get(a, ()), zdj.get(b, ())
        razem = len(za & zb) if za and zb else 0   # odbicie w lustrze albo kolaż to pojedyncze zdjęcia, nie reguła
        return not razem or (min(len(za), len(zb)) > 1 and razem <= 0.02 * min(len(za), len(zb)))

    def scal(a: int, b: int) -> int:
        if licz[a] < licz[b]:
            a, b = b, a
        srednie[a] = (srednie[a] * licz[a] + srednie[b] * licz[b]) / (licz[a] + licz[b])
        licz[a] += licz[b]; zywe[b] = False; rodzic[b] = a
        if b in zdj:
            zdj.setdefault(a, set()).update(zdj.pop(b))
        if imiona.get(b):
            imiona[a] = imiona.pop(b)
        for c in zakaz.pop(b, ()):
            zakaz[c].discard(b); zabron(a, c)
        return a

    naj, pod = np.full(m, -1, np.int64), np.full(m, -1.0, np.float32)
    poz = np.full(m, -1, np.int64)

    def lacz(czynne, prog_: float) -> None:
        """Łączy grupy z `czynne`, dopóki podobieństwo ≥ prog_. Najbliższych liczymy od nowa tylko tam, gdzie coś się zmieniło;
        grupa bez nikogo ≥ prog_ odpada na dobre (przy średnich połączeniach podobieństwo już nie urośnie)."""
        brudne = czynne
        while len(czynne) > 1 and len(brudne):
            M = srednie[czynne]
            poz[czynne] = np.arange(len(czynne))
            for p in range(0, len(brudne), 1024):
                kto = brudne[p:p + 1024]
                s = srednie[kto] @ M.T
                s[np.arange(len(kto)), poz[kto]] = -1
                if zakaz:
                    for w_, x in enumerate(kto.tolist()):
                        z = [poz[c] for c in zakaz.get(x, ()) if poz[c] >= 0]
                        if z:
                            s[w_, z] = -1
                j = s.argmax(1)
                naj[kto], pod[kto] = czynne[j], s[np.arange(len(kto)), j]
            poz[czynne] = -1
            czynne = czynne[pod[czynne] >= prog_]
            if len(czynne) < 2:
                return
            para = czynne[(naj[naj[czynne]] == czynne) & (czynne < naj[czynne])]
            if not len(para):   # remisy zaokrągleń (identyczne zdjęcia): bierzemy najlepszą parę wprost
                para = czynne[[int(pod[czynne].argmax())]]
            zmienione = np.zeros(m, bool)
            pary = [(x, int(naj[x])) for x in para.tolist()]
            # duża grupa wchłania w jednej rundzie wszystkie małe, dla których jest najbliższa (jej średnia prawie się nie zmienia);
            # po jednej na rundę osoba z tysiącami zdjęć wymagałaby tysięcy rund
            cel = naj[czynne]
            male = czynne[(licz[cel] >= 25) & (licz[czynne] <= 0.04 * licz[cel])]
            zapas = {int(x): 0.2 * float(licz[x]) for x in np.unique(naj[male])}
            juz = set(para.tolist()) | set(naj[para].tolist())
            for x in male[np.argsort(-pod[male])].tolist():
                c = int(naj[x])
                if x not in juz and zapas[c] >= licz[x]:
                    zapas[c] -= float(licz[x]); pary.append((x, c))
            for a, b in pary:
                while not zywe[b]:   # grupa docelowa mogła w tej rundzie wejść w większą
                    b = int(rodzic[b])
                if a == b:
                    continue
                if wolno(a, b):
                    scal(a, b)
                else:
                    zabron(a, b)
                zmienione[a] = zmienione[b] = True
            czynne = czynne[zywe[czynne]]
            brudne = czynne[zmienione[czynne] | zmienione[naj[czynne]]]

    # najpierw w kawałkach (zdjęcia z jednego dnia leżą obok siebie) i tylko pewne pary: porównanie 200 tys. twarzy
    # każdej z każdą trwałoby minuty
    if m > kawalek:
        for p in range(0, m, kawalek):
            c = np.arange(p, min(m, p + kawalek))
            lacz(c[zywe[c]], max(prog + 0.2, 0.55))
    lacz(np.where(zywe)[0], prog)
    # osoby z wieloma zdjęciami rozdzielone na okresy (inny wiek, broda, okulary): porównujemy ich uśrednione twarze —
    # rozrzut jakości zdjęć już nie zaniża wyniku, a próg jest dużo powyżej podobieństwa rodzeństwa
    while True:
        duze = np.where(zywe & (licz >= 8))[0]
        if not 1 < len(duze) <= 20000:
            break
        nr = srednie[duze] / (np.linalg.norm(srednie[duze], axis=1, keepdims=True) + 1e-9)
        pary = []
        for p in range(0, len(duze), 1024):
            s = nr[p:p + 1024] @ nr.T
            x, y = np.where(s >= wiek)
            pary += [(-float(s[i, j]), int(duze[p + i]), int(duze[j])) for i, j in zip(x.tolist(), y.tolist()) if p + i < j]
        uzyte: set[int] = set()
        for _, a, b in sorted(pary):
            if a not in uzyte and b not in uzyte and b not in zakaz.get(a, ()) and wolno(a, b):
                uzyte |= {a, b}; scal(a, b)
        if not uzyte:
            break
    while not (rodzic[rodzic] == rodzic).all():
        rodzic = rodzic[rodzic]
    return rodzic[grupa]


GRUPOWANIE = "2"   # zmiana sposobu łączenia → przy najbliższym przeglądaniu podział powstaje od nowa


def uporzadkuj(db, postep=lambda *_: None, silnik: str | None = None) -> dict:
    """Pełny podział wszystkich twarzy na osoby, od nowa. Zostają: imiona, osoby ukryte, ręczne przypisania i odłączenia oraz
    Twoje odpowiedzi „ta sama / różne osoby”. Osoby bez imienia powstają na nowo, więc te rozbite na kilka grup łączą się w jedną."""
    from collections import Counter

    import numpy as np
    silnik = silnik or SILNIK
    sil = SILNIKI.get(silnik, SILNIKI["sface"])
    dim, prog = sil["dim"], sil["laczenie"]
    ile = db.execute("SELECT COUNT(*) FROM g_twarze WHERE length(wektor)=?", (dim * 4,)).fetchone()[0]
    if not ile:
        return {"osob": 0, "twarzy": 0}
    w = np.empty((ile, dim), np.float32)
    ids, stare, reczne, zdj = np.empty(ile, np.int64), [], [], []
    numer: dict[str, int] = {}
    i = -1
    for i, r in enumerate(db.execute("SELECT id, wektor, osoba, reczna, sciezka FROM g_twarze WHERE length(wektor)=? ORDER BY sciezka, id LIMIT ?",
                                     (dim * 4, ile))):
        w[i] = np.frombuffer(r[1], np.float32); ids[i] = r[0]; stare.append(r[2]); reczne.append(r[3])
        zdj.append(numer.setdefault(r[4], len(numer)))
    znane = {r[0] for r in db.execute("SELECT id FROM g_osoby WHERE nazwa != '' OR ukryta = 1")}
    gdzie = {int(t): n for n, t in enumerate(ids)}
    pary = [(gdzie[a], gdzie[b], t) for a, b, t in db.execute("SELECT a, b, ta_sama FROM g_twarze_pary") if a in gdzie and b in gdzie]
    udzial = [n for n in range(ile) if not (reczne[n] and stare[n] is None)]   # „to nie ta osoba” → bez osoby, poza podziałem
    if not udzial:
        return {"osob": 0, "twarzy": 0}
    # grupy startowe: twarze przypisane ręcznie i potwierdzone pary razem, każda inna osobno
    r_ = list(range(ile))

    def korzen(x: int) -> int:
        while r_[x] != x:
            r_[x] = r_[r_[x]]; x = r_[x]
        return x
    pierwsza: dict[int, int] = {}
    for n in udzial:
        if reczne[n]:
            r_[korzen(n)] = korzen(pierwsza.setdefault(stare[n], n))
    for a, b, t in pary:
        if t:
            r_[korzen(a)] = korzen(b)
    nr: dict[int, int] = {}
    start = [nr.setdefault(korzen(n), len(nr)) for n in udzial]
    imie = {g_: stare[n] for n, g_ in zip(udzial, start) if reczne[n] and stare[n] in znane}
    miejsce = {n: k for k, n in enumerate(udzial)}
    postep(f"Łączę {ile} twarzy w osoby…")
    wynik = polacz_grupy(w[udzial], start, prog, imie, [zdj[n] for n in udzial],
                         [(miejsce[a], miejsce[b]) for a, b, t in pary if not t and a in miejsce and b in miejsce], wiek=sil.get("wiek", WIEK))
    # imię dostaje grupa, w której twarze tej osoby są większością spośród podpisanych i stanowią zauważalną część całości
    grupy: dict[int, list[int]] = {}
    for n, g_ in zip(udzial, wynik.tolist()):
        grupy.setdefault(g_, []).append(n)
    zmiany, uzyte, osoby_grup = [], set(), {}
    for g_, lista in sorted(grupy.items(), key=lambda x: -len(x[1])):
        reka = Counter(stare[n] for n in lista if reczne[n] and stare[n] is not None)
        c = Counter(stare[n] for n in lista if stare[n] in znane)
        cel = reka.most_common(1)[0][0] if reka else None
        if cel is None and c and c.most_common(1)[0][1] >= max(1, 0.2 * len(lista)):
            cel = c.most_common(1)[0][0]
        if cel is None:   # osoba bez imienia: najczęstszy dawny numer, jeśli wolny — otwarte widoki i okładki dalej pasują
            for o, _ in Counter(stare[n] for n in lista if stare[n] is not None and stare[n] not in znane).most_common(3):
                if o not in uzyte:
                    cel = o; break
        if cel is None:
            cel = db.execute("INSERT INTO g_osoby (nazwa) VALUES ('')").lastrowid
        uzyte.add(cel); osoby_grup[g_] = cel
        zmiany += [(cel, int(ids[n])) for n in lista if not reczne[n] and stare[n] != cel]
    db.executemany("UPDATE g_twarze SET osoba=? WHERE id=?", zmiany)
    db.execute("DELETE FROM g_osoby WHERE nazwa='' AND ukryta=0 AND id NOT IN (SELECT osoba FROM g_twarze WHERE osoba IS NOT NULL)")
    for t_ in ("g_twarze_przod", "g_twarze_oczy"):
        db.execute(f"DELETE FROM {t_} WHERE id NOT IN (SELECT id FROM g_twarze)")
    db.execute("UPDATE g_osoby SET okladka=NULL WHERE okladka IS NOT NULL AND okladka NOT IN (SELECT id FROM g_twarze WHERE osoba=g_osoby.id)")
    db.execute("INSERT OR REPLACE INTO g_twarze_meta VALUES ('grupowanie', ?)", (f"{GRUPOWANIE}/{silnik}",))
    db.execute("INSERT OR REPLACE INTO g_twarze_meta VALUES ('propozycje', ?)",
               (json.dumps(_propozycje(w, ids, grupy, osoby_grup, zdj, [(a, b) for a, b, t in pary if not t], znane, prog)),))
    db.commit()
    return {"osob": len(grupy), "twarzy": len(udzial), "przeniesione": len(zmiany)}


def _propozycje(w, ids, grupy, osoby_grup, zdj, rozne, znane, prog: float, ile: int = 80) -> list:
    """Pary osób podobnych, ale za mało, żeby łączyć bez pytania (dziecko i ono samo kilka lat później, okulary, broda)."""
    import numpy as np
    lista = [g_ for g_, l in sorted(grupy.items(), key=lambda x: -len(x[1])) if len(l) >= 4][:3000]
    if len(lista) < 2:
        return []
    sr = np.stack([w[grupy[g_]].mean(0) for g_ in lista])
    # tu porównujemy same „twarze uśrednione”: rozrzut zdjęć wewnątrz osoby nie zaniża wyniku
    nr = sr / np.linalg.norm(sr, axis=1, keepdims=True)
    s, n = nr @ nr.T, np.array([len(grupy[g_]) for g_ in lista])
    s[np.tril_indices(len(lista))] = -1
    gdzie = {x: i for i, g_ in enumerate(lista) for x in grupy[g_]}
    zakaz = {(min(gdzie[a], gdzie[b]), max(gdzie[a], gdzie[b])) for a, b in rozne if a in gdzie and b in gdzie}
    x, y = np.where(s >= prog)
    waga = s[x, y] * np.log1p(np.minimum(n[x], n[y]))   # najpierw te, które porządkują najwięcej zdjęć
    out, zdjecia = [], {}
    for k in np.argsort(-waga).tolist():
        i, j = int(x[k]), int(y[k])
        a, b = osoby_grup[lista[i]], osoby_grup[lista[j]]
        if (i, j) in zakaz or a == b or (a in znane and b in znane):
            continue
        for q in (i, j):
            if q not in zdjecia:
                zdjecia[q] = {zdj[v] for v in grupy[lista[q]]}
        if len(zdjecia[i] & zdjecia[j]) > 0.02 * min(n[i], n[j]):   # bywają razem na zdjęciach → dwie osoby
            continue
        naj = [int(ids[grupy[lista[q]][int((w[grupy[lista[q]]] @ nr[q]).argmax())]]) for q in (i, j)]  # najbardziej typowa twarz
        out.append([naj[0], naj[1], round(float(s[i, j]), 3)])
        if len(out) >= ile:
            break
    return out


def _do_pytania(db, osoba: int, twarz: int) -> dict:
    """Liczba zdjęć i miniatura do pytania o parę: ta sama, którą osoba ma na liście."""
    l_ = db.execute("""SELECT t.id, p.przod, t.wynik, (SELECT data FROM pliki WHERE sciezka=t.sciezka), e.oczy, t.sciezka
                       FROM g_twarze t INDEXED BY g_twarze_lista LEFT JOIN g_twarze_przod p ON p.id=t.id LEFT JOIN g_twarze_oczy e ON e.id=t.id
                       WHERE t.osoba=?""", (osoba,)).fetchall()
    n, wybrana = len({r[5] for r in l_}), (db.execute("SELECT okladka FROM g_osoby WHERE id=?", (osoba,)).fetchone() or [None])[0]
    return {"n": n, "twarz": wybrana if wybrana in {r[0] for r in l_} else _wybierz_twarz([tuple(r)[:5] for r in l_], n) or twarz}


def propozycje(galeria, ile: int = 12) -> list[dict]:
    """„Czy to ta sama osoba?” — pary do potwierdzenia, bez tych, o których już zdecydowano."""
    db = galeria._db()
    try:
        przygotuj(db)
        r = db.execute("SELECT wartosc FROM g_twarze_meta WHERE klucz='propozycje'").fetchone()
        out, byly = [], set()
        for a, b, pod in (json.loads(r[0]) if r else []):
            o = {x[0]: x for x in db.execute("SELECT t.id, t.osoba, coalesce(o.nazwa, ''), o.ukryta FROM g_twarze t JOIN g_osoby o ON o.id=t.osoba WHERE t.id IN (?,?)", (a, b))}
            if len(o) < 2 or o[a][1] == o[b][1] or (o[a][2] and o[b][2]) or o[a][3] or o[b][3]:
                continue
            para = tuple(sorted((o[a][1], o[b][1])))
            if para in byly or db.execute("SELECT 1 FROM g_twarze_pary WHERE ta_sama=0 AND ((a=? AND b=?) OR (a=? AND b=?))", (a, b, b, a)).fetchone():
                continue
            byly.add(para)
            out.append({"a": a, "b": b, "podobne": pod, "osoby": [{"id": o[x][1], "nazwa": o[x][2],
                                                                      **_do_pytania(db, o[x][1], x)} for x in (a, b)]})
            if len(out) >= ile:
                break
        return out
    finally:
        db.close()


def zdecyduj(galeria, a: int, b: int, ta_sama: bool) -> dict:
    """Odpowiedź na pytanie „czy to ta sama osoba?”; pamiętana także przy następnym podziale."""
    a, b = int(a), int(b)
    db = galeria._db()
    try:
        przygotuj(db)
        o = [r[0] for x in (a, b) if (r := db.execute("SELECT osoba FROM g_twarze WHERE id=? AND osoba IS NOT NULL", (x,)).fetchone())]
        if len(o) < 2:
            return {"blad": "Tych twarzy już nie ma — odśwież widok Osoby."}
        razem = bool(ta_sama) and o[0] != o[1]
        with _zmiana(db, "połączenie dwóch osób" if ta_sama else "odpowiedź „Nie, różne”", o if razem else ()) as z:
            z.para(a, b, int(bool(ta_sama)))
            cel = _scal(db, z, o) if razem else None
        return {"ok": True, **({"osoba": cel, "zniknela": next(x for x in o if x != cel)} if razem else {})}
    finally:
        db.close()


class _zmiana:
    """Zapisuje stan osób sprzed zmiany, żeby dało się ją cofnąć („↶ Cofnij” w Osobach). Zmiana i zapis idą razem."""

    def __init__(self, db, opis: str, osoby_=()):
        self.db, self.opis, self.pary, ids = db, opis, [], list(dict.fromkeys(int(o) for o in osoby_))
        self.osoby, self.twarze = [], {}
        for o in ids:
            r = db.execute("SELECT id, nazwa, ukryta, okladka FROM g_osoby WHERE id=?", (o,)).fetchone()
            if r:
                self.osoby.append(list(r))

    def twarze_osoby(self, o: int) -> None:
        self.twarze[str(o)] = [r[0] for r in self.db.execute("SELECT id FROM g_twarze WHERE osoba=?", (o,))]

    def para(self, a: int, b: int, ta_sama: int) -> None:
        for x, y in ((a, b), (b, a)):   # ta sama para mogła być zapisana w odwrotnej kolejności
            r = self.db.execute("SELECT ta_sama FROM g_twarze_pary WHERE a=? AND b=?", (x, y)).fetchone()
            if r or (x, y) == (a, b):
                self.pary.append([x, y, r[0] if r else None])
        self.db.execute("DELETE FROM g_twarze_pary WHERE a=? AND b=?", (b, a))
        self.db.execute("INSERT OR REPLACE INTO g_twarze_pary VALUES (?,?,?)", (a, b, ta_sama))

    def __enter__(self):
        return self

    def __exit__(self, typ, *_):
        if typ:
            self.db.rollback()
            return False
        self.db.execute("INSERT INTO g_twarze_cofnij (opis, dane) VALUES (?,?)",
                        (self.opis, json.dumps({"osoby": self.osoby, "twarze": self.twarze, "pary": self.pary})))
        self.db.execute("DELETE FROM g_twarze_cofnij WHERE id <= (SELECT MAX(id) FROM g_twarze_cofnij) - 100")
        self.db.commit()
        return False


def cofnij(galeria) -> dict:
    """Cofa ostatnią zmianę w Osobach (łączenie, imię, ukrycie, odpowiedź), potem następną — od najnowszej."""
    db = galeria._db()
    try:
        przygotuj(db)
        r = db.execute("SELECT id, opis, dane FROM g_twarze_cofnij ORDER BY id DESC LIMIT 1").fetchone()
        if not r:
            return {"blad": "Nie ma już czego cofnąć."}
        d = json.loads(r["dane"])
        for o, nazwa, ukryta, okladka in d["osoby"]:
            db.execute("INSERT OR REPLACE INTO g_osoby (id, nazwa, ukryta, okladka) VALUES (?,?,?,?)", (o, nazwa, ukryta, okladka))
        for o, ids in d["twarze"].items():
            db.executemany("UPDATE g_twarze SET osoba=? WHERE id=?", [(int(o), i) for i in ids])
        for a, b, bylo in reversed(d["pary"]):
            db.execute("DELETE FROM g_twarze_pary WHERE a=? AND b=?", (a, b))
            if bylo is not None:
                db.execute("INSERT INTO g_twarze_pary VALUES (?,?,?)", (a, b, bylo))
        db.execute("DELETE FROM g_twarze_cofnij WHERE id=?", (r["id"],))
        db.commit()
        return {"ok": True, "opis": r["opis"]}
    finally:
        db.close()


def _scal(db, z: _zmiana, ids: list[int], cel: int | None = None) -> int:
    """Wszystkie osoby z listy w jedną; zostaje wskazana, potem ta z imieniem, potem pierwsza. Zmianę `z` otwarto z tymi osobami."""
    ids = list(dict.fromkeys(ids))
    if cel is None:
        cel = next((i for i in ids if (db.execute("SELECT nazwa FROM g_osoby WHERE id=?", (i,)).fetchone() or [""])[0]), ids[0])
    for i in ids:
        if i == cel:
            continue
        # połączenie przetrwa ponowny podział: zapisujemy je jako parę twarzy
        t = [db.execute("SELECT id FROM g_twarze WHERE osoba=? ORDER BY wynik DESC LIMIT 1", (o,)).fetchone() for o in (cel, i)]
        if all(t):
            z.para(t[0][0], t[1][0], 1)
        z.twarze_osoby(i)
        db.execute("UPDATE g_osoby SET okladka=coalesce(okladka, (SELECT okladka FROM g_osoby WHERE id=?)) WHERE id=?", (i, cel))
        db.execute("UPDATE g_twarze SET osoba=? WHERE osoba=?", (cel, i))
        db.execute("DELETE FROM g_osoby WHERE id=?", (i,))
    return cel


# --- dane dla widoku „Osoby” --------------------------------------------------------------------------------
def postep(galeria) -> dict:
    """Sam postęp przeglądania — bez listy tysięcy osób."""
    db = galeria._db()
    try:
        przygotuj(db)
        w, arg = galeria._warunek()
        zdjec = db.execute(f"SELECT COUNT(*) FROM pliki WHERE rodzaj='zdjecie' {w}", arg).fetchone()[0]
        return {"przejrzane": min(db.execute("SELECT COUNT(*) FROM g_twarze_pliki").fetchone()[0], zdjec), "zdjec": zdjec, "stan": stan(galeria.baza)}
    finally:
        db.close()


def podsumowanie(galeria) -> str:
    """Do raportu: ile policzono do tej pory (z bazy, więc także po ponownym uruchomieniu)."""
    p = postep(galeria)
    db = galeria._db()
    try:
        t, o = db.execute("SELECT COUNT(*), COUNT(DISTINCT osoba) FROM g_twarze").fetchone()
        n = db.execute("SELECT COUNT(*) FROM g_osoby WHERE nazwa!=''").fetchone()[0]
    finally:
        db.close()
    return f"przejrzane {p['przejrzane']} z {p['zdjec']} zdjęć, twarzy {t}, osób {o}, z imieniem {n}"


DUZA_GRUPA = 20      # od tylu zdjęć miniaturą osoby jest najnowsza dobra twarz, a nie najlepsza ze wszystkich
DOBRA_TWARZ = 0.75   # „dobra” = co najmniej tyle jakości najlepszej twarzy tej osoby


def _wybierz_twarz(twarze_osoby: list[tuple], zdjec: int) -> int | None:
    """Miniatura osoby z listy (id, na wprost albo None, pewność, data, oczy albo None): otwarte oczy, patrzy w obiektyw,
    a w dużej grupie jest też najnowsza. Gdy nikt nie ma na pewno otwartych oczu, najlepsza z tego, co jest."""
    oczy = [t for t in twarze_osoby if len(t) > 4 and t[4] is not None and t[1] is not None]
    otwarte = [(t[0], t[1] * (0.2 + 0.8 * t[4]), *t[2:]) for t in oczy if t[4] >= OCZY_OTWARTE and t[1] >= 0.15]   # im pewniej otwarte, tym lepiej
    if oczy and not otwarte and (naj := max(oczy, key=lambda t: (t[1] * (0.2 + 0.8 * t[4]), t[0])))[1] > 0:
        return naj[0]
    ocenione = otwarte or [t for t in twarze_osoby if t[1] is not None]
    if not ocenione or max(t[1] for t in ocenione) <= 0:
        return max(twarze_osoby, key=lambda t: (t[2] or 0, t[0]))[0] if twarze_osoby else None
    naj = max(ocenione, key=lambda t: (t[1], t[2] or 0, t[0]))
    if zdjec < DUZA_GRUPA:
        return naj[0]
    jutro = time.strftime("%Y-%m-%d", time.localtime(time.time() + 86400)) + "~"
    dobre = [t for t in ocenione if t[1] >= DOBRA_TWARZ * naj[1] and t[3] and str(t[3]) <= jutro]  # zły zegar aparatu: data z przyszłości
    return max(dobre, key=lambda t: (str(t[3]), t[1]))[0] if dobre else naj[0]


def osoby(galeria, wszystkie: bool = False) -> dict:
    db = galeria._db()
    try:
        przygotuj(db)
        w, arg = galeria._warunek()
        # sam indeks g_twarze_lista: tabela trzyma wektory i miniatury (setki MB), a z zimnego dysku czytała się kilkanaście sekund
        daty = dict(db.execute(f"SELECT sciezka, data FROM pliki WHERE rodzaj='zdjecie' {w}", arg).fetchall())
        grupy: dict[int, tuple[list, set]] = {}
        for o, id_, wynik, sc, przod, oczy in db.execute(
                """SELECT t.osoba, t.id, t.wynik, t.sciezka, p.przod, e.oczy FROM g_twarze t INDEXED BY g_twarze_lista
                   LEFT JOIN g_twarze_przod p ON p.id = t.id LEFT JOIN g_twarze_oczy e ON e.id = t.id WHERE t.osoba > 0"""):
            if sc in daty:
                l_, pliki_ = grupy.setdefault(o, ([], set()))
                l_.append((id_, przod, wynik, daty[sc], oczy)); pliki_.add(sc)
        opisy = db.execute("SELECT id, nazwa, ukryta, okladka FROM g_osoby").fetchall()
        przejrzane = db.execute("SELECT COUNT(*) FROM g_twarze_pliki").fetchone()[0]
        ost = db.execute("SELECT opis FROM g_twarze_cofnij ORDER BY id DESC LIMIT 1").fetchone()
    finally:
        db.close()
    zdjec = len(daty)
    lista = [{"id": r["id"], "nazwa": r["nazwa"], "n": len(grupy[r["id"]][1]), "ukryta": bool(r["ukryta"]),
              "twarz": r["okladka"] if r["okladka"] and any(t[0] == r["okladka"] for t in grupy[r["id"]][0]) else _wybierz_twarz(grupy[r["id"]][0], len(grupy[r["id"]][1]))} for r in opisy if r["id"] in grupy]
    lista.sort(key=lambda o: (not o["nazwa"], -o["n"]))
    widoczne = [o for o in lista if not o["ukryta"] and (o["nazwa"] or o["n"] >= 2)]
    return {"osoby": lista if wszystkie else widoczne, "pozostale": len(lista) - len(widoczne),
            "przejrzane": min(przejrzane, zdjec), "zdjec": zdjec, "stan": stan(galeria.baza), "niedostepne": dostepne(),
            "cofnij": ost[0] if ost else "", "ocenia": str(galeria.baza) in _PRZOD_TRWA}


def miniatura_twarzy(galeria, id_: int) -> bytes | None:
    db = galeria._db()
    try:
        przygotuj(db)
        # tylko twarze ze zdjęć w bieżącym zakresie (bez ukrytych albumów) — także przez telefon i most
        w, arg = galeria._warunek()
        # o ten jeden plik, a nie „IN (wszystkie pliki)”: przy 80 tys. zdjęć każda twarz kosztowała osobne przejście całej listy
        r = db.execute("SELECT miniatura, sciezka FROM g_twarze WHERE id=?", (int(id_),)).fetchone()
        if r and not db.execute(f"SELECT 1 FROM pliki WHERE sciezka=? {w}", [r[1], *arg]).fetchone():
            r = None
    finally:
        db.close()
    return r[0] if r else None


def twarze_pliku(galeria, id_: int) -> dict:
    sc = galeria.sciezka(id_, "zdjecie")
    if not sc:
        return {"twarze": []}
    db = galeria._db()
    try:
        przygotuj(db)
        t = [dict(r) for r in db.execute(
            "SELECT t.id, t.x, t.y, t.w, t.h, t.osoba, coalesce(o.nazwa, '') nazwa FROM g_twarze t "
            "LEFT JOIN g_osoby o ON o.id = t.osoba WHERE t.sciezka=? ORDER BY t.x", (sc,))]
    finally:
        db.close()
    return {"twarze": t}


def twarze_osoby(galeria, osoba: int, pierwsza: int = 0, ile: int = 40) -> dict:
    """Zdjęcia do porównania dwóch osób: najpierw to z miniatury, potem najlepsze z każdego roku (ludzie się zmieniają), potem reszta."""
    db = galeria._db()
    try:
        przygotuj(db)
        w, arg = galeria._warunek()
        l_ = db.execute("""SELECT t.id, t.sciezka, t.wynik, p.przod FROM g_twarze t INDEXED BY g_twarze_lista
                            LEFT JOIN g_twarze_przod p ON p.id=t.id WHERE t.osoba=?""", (int(osoba),)).fetchall()
        pliki_ = {}
        for sc in {r["sciezka"] for r in l_}:
            r = db.execute(f"SELECT rowid, data FROM pliki WHERE sciezka=? AND rodzaj='zdjecie' {w}", [sc, *arg]).fetchone()
            if r:
                pliki_[sc] = (r[0], r[1] or "")
        l_ = sorted((r for r in l_ if r["sciezka"] in pliki_), key=lambda r: (-(r["przod"] or 0), -(r["wynik"] or 0)))
        w_roku: dict[str, int] = {}
        kolej = []
        for r in l_:
            rok = pliki_[r["sciezka"]][1][:4]
            kolej.append((r["id"] != int(pierwsza), w_roku.get(rok, 0), len(kolej), r))
            w_roku[rok] = w_roku.get(rok, 0) + 1
        out = []
        for *_, r in sorted(kolej, key=lambda k: k[:3])[:ile]:
            m = db.execute("SELECT x, y, w, h FROM g_twarze WHERE id=?", (r["id"],)).fetchone()
            out.append({"twarz": r["id"], "id": pliki_[r["sciezka"]][0], "data": pliki_[r["sciezka"]][1], **dict(m)})
    finally:
        db.close()
    return {"zdjecia": out}


def twarze_do_wyboru(galeria, osoba: int, od: int = 0, ile: int = 60) -> dict:
    """Miniatury do wyboru dla osoby: najpierw z otwartymi oczami i na wprost."""
    db = galeria._db()
    try:
        przygotuj(db)
        w, arg = galeria._warunek()
        daty = {}
        l_ = db.execute("""SELECT t.id, t.sciezka, p.przod, e.oczy FROM g_twarze t INDEXED BY g_twarze_lista LEFT JOIN g_twarze_przod p ON p.id=t.id
                           LEFT JOIN g_twarze_oczy e ON e.id=t.id WHERE t.osoba=?""", (int(osoba),)).fetchall()
        for sc in {r["sciezka"] for r in l_}:
            r = db.execute(f"SELECT data FROM pliki WHERE sciezka=? AND rodzaj='zdjecie' {w}", [sc, *arg]).fetchone()
            if r:
                daty[sc] = r[0] or ""
        wybrana = (db.execute("SELECT okladka FROM g_osoby WHERE id=?", (int(osoba),)).fetchone() or [None])[0]
    finally:
        db.close()
    l_ = [r for r in l_ if r["sciezka"] in daty]
    l_.sort(key=lambda r: ((r["oczy"] or 0) < OCZY_OTWARTE or (r["przod"] or 0) < 0.15, -(r["przod"] or 0) * (0.2 + 0.8 * (r["oczy"] or 0)), r["id"]))
    return {"twarze": [{"id": r["id"], "data": daty[r["sciezka"]]} for r in l_[max(0, od):max(0, od) + ile]], "razem": len(l_),
            "wybrana": wybrana if any(r["id"] == wybrana for r in l_) else None}


def ustaw_miniature(galeria, osoba: int, twarz: int) -> dict:
    """Miniatura wybrana przez Ciebie; twarz=0: program znowu wybiera sam."""
    db = galeria._db()
    try:
        przygotuj(db)
        if twarz and not db.execute("SELECT 1 FROM g_twarze WHERE id=? AND osoba=?", (int(twarz), int(osoba))).fetchone():
            return {"blad": "Tej twarzy nie ma już u tej osoby."}
        with _zmiana(db, "zmiana miniatury", [int(osoba)]):
            db.execute("UPDATE g_osoby SET okladka=? WHERE id=?", (int(twarz) or None, int(osoba)))
    finally:
        db.close()
    return {"ok": True}


def sciezki_osoby_sql() -> str:
    return "SELECT sciezka FROM g_twarze WHERE osoba=?"


def nazwij(galeria, osoba, nazwa: str) -> dict:
    """Imię dla jednej osoby albo dla kilku zaznaczonych (wtedy to jedna osoba)."""
    nazwa = " ".join(str(nazwa).split())[:60]
    if nazwa.casefold() == "bez imienia":   # napis z listy, nie imię — inaczej „scalałby” obce osoby
        nazwa = ""
    ids = [int(o) for o in (osoba if isinstance(osoba, (list, tuple)) else [osoba])]
    if len(ids) > 1 and not nazwa:
        return {"blad": "Wpisz imię."}
    db = galeria._db()
    try:
        przygotuj(db)
        # to samo imię co inna osoba = ta sama osoba — łączymy (porównanie w Pythonie: lower() w SQLite nie zna Ł, Ś, Ż)
        inne = [r[0] for r in db.execute("SELECT id, nazwa FROM g_osoby WHERE nazwa != '' ORDER BY id")
                if r[1].casefold() == nazwa.casefold() and r[0] not in ids] if nazwa else []
        razem = inne + ids
        if len(razem) > 1:
            with _zmiana(db, f"podpis „{nazwa}”", razem) as z:
                cel = _scal(db, z, razem, razem[0])
                # podpisana właśnie osoba nie może zniknąć z listy
                db.execute("UPDATE g_osoby SET ukryta=0, nazwa=CASE WHEN ? THEN nazwa ELSE ? END WHERE id=?", (bool(inne), nazwa, cel))
            return {"ok": True, "polaczono": cel}
        with _zmiana(db, f"podpis „{nazwa}”" if nazwa else "usunięcie imienia", ids):
            db.execute("UPDATE g_osoby SET nazwa=? WHERE id=?", (nazwa, ids[0]))
    finally:
        db.close()
    return {"ok": True}


def polacz(galeria, ids: list[int]) -> dict:
    ids = list(dict.fromkeys(int(i) for i in ids))
    if len(ids) < 2:
        return {"blad": "Zaznacz co najmniej dwie osoby."}
    db = galeria._db()
    try:
        przygotuj(db)
        with _zmiana(db, f"połączenie osób ({len(ids)})", ids) as z:
            cel = _scal(db, z, ids)
    finally:
        db.close()
    return {"ok": True, "osoba": cel}


def ukryj(galeria, osoba, tak: bool = True) -> dict:
    """Jedna osoba albo lista (obcy z tła)."""
    ids = [int(o) for o in (osoba if isinstance(osoba, (list, tuple)) else [osoba])]
    db = galeria._db()
    try:
        przygotuj(db)
        with _zmiana(db, ("ukrycie" if tak else "pokazanie") + (f" osób ({len(ids)})" if len(ids) > 1 else " osoby"), ids):
            db.executemany("UPDATE g_osoby SET ukryta=? WHERE id=?", [(1 if tak else 0, o) for o in ids])
    finally:
        db.close()
    return {"ok": True}


OBCY_BOK = 0.045     # twarz węższa niż tyle szerokości zdjęcia = ktoś w tle
OBCY_SLABA = 0.25    # poniżej tylu punktów (na wprost × ostrość) twarz jest nieczytelna


def obcy(galeria) -> list[int]:
    """Podpowiedź: kto wygląda na przechodnia. Bez imienia, tylko jeden dzień, mało zdjęć i zawsze mała albo nieczytelna twarz
    (albo mniejsza niż połowa największej twarzy na tym zdjęciu). Nic nie ukrywa — listę zatwierdza człowiek."""
    d = osoby(galeria)
    db = galeria._db()
    try:
        out = []
        for o in d["osoby"]:
            if o["nazwa"] or o["ukryta"] or o["n"] > 6:
                continue
            l_ = db.execute("""SELECT t.id, t.sciezka, p.przod, substr(f.data, 1, 10) dzien FROM g_twarze t INDEXED BY g_twarze_lista
                               LEFT JOIN g_twarze_przod p ON p.id=t.id LEFT JOIN pliki f ON f.sciezka=t.sciezka WHERE t.osoba=?""", (o["id"],)).fetchall()
            if len({r["dzien"] for r in l_}) != 1:
                continue
            tlo = 0
            for r in l_:
                szer = {x[0]: x[1] for x in db.execute("SELECT id, w FROM g_twarze WHERE sciezka=?", (r["sciezka"],))}
                w = szer.get(r["id"]) or 0
                tlo += w < OBCY_BOK and (max(szer.values()) > 2 * w or w < OBCY_BOK / 2) or (r["przod"] is not None and r["przod"] < OBCY_SLABA and w < 2 * OBCY_BOK)
            if tlo == len(l_):
                out.append(o["id"])
        return out
    finally:
        db.close()


def odlacz(galeria, twarz: int) -> dict:
    """„To nie ta osoba” — twarz zostaje bez osoby i grupowanie już jej nie przypisze."""
    db = galeria._db()
    try:
        przygotuj(db)
        db.execute("UPDATE g_twarze SET osoba=NULL, reczna=1 WHERE id=?", (int(twarz),))
        db.commit()
    finally:
        db.close()
    return {"ok": True}


def przypisz(galeria, twarz: int, osoba: int) -> dict:
    db = galeria._db()
    try:
        przygotuj(db)
        db.execute("UPDATE g_twarze SET osoba=?, reczna=1 WHERE id=?", (int(osoba), int(twarz)))
        db.commit()
    finally:
        db.close()
    return {"ok": True}


def osoba_w_tekscie(db, slowo: str) -> int | None:
    """Imię z wyszukiwarki → id osoby (pełne imię albo początek, min. 3 litery)."""
    s = slowo.strip().lower()
    if len(s) < 3:
        return None
    try:
        r = db.execute("SELECT id FROM g_osoby WHERE nazwa != '' AND (lower(nazwa) = ? OR lower(nazwa) LIKE ?) "
                       "ORDER BY lower(nazwa) = ? DESC LIMIT 1", (s, s + "%", s)).fetchone()
    except Exception:  # noqa: BLE001 — baza bez tabel osób
        return None
    return r[0] if r else None


def otworz_baze(baza):  # dla testów / narzędzi
    db = skaner.otworz_baze(baza)
    przygotuj(db)
    return db
