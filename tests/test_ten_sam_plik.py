"""Ten sam folder widziany pod dwiema nazwami (dwa udziały jednego NAS-a) nie może udawać duplikatów — jedyny plik zostaje."""
import os
import shutil

import pytest

from katalogator import duplikaty, dyski, skaner, wykonawca


@pytest.fixture
def udzialy(tmp_path, monkeypatch):
    """a i b to jeden folder, ale — jak dwa udziały sieciowe — o innych ścieżkach rzeczywistych i numerach plików."""
    a, b = tmp_path / "udzial1", tmp_path / "udzial2"
    a.mkdir()
    (a / "x.jpg").write_bytes(b"zdjecie" * 1000)
    os.symlink(a, b, target_is_directory=True)
    dyski._TE_SAME_FOLDERY.clear()
    monkeypatch.setattr(dyski.os.path, "realpath", lambda p, **k: os.path.abspath(p))
    monkeypatch.setattr(dyski.os.path, "samestat", lambda x, y: False)
    prawdziwy = os.stat

    class St:
        def __init__(self, s, ino):
            self._s, self.st_ino = s, ino

        def __getattr__(self, n):
            return getattr(self._s, n)
    monkeypatch.setattr(dyski.os, "stat", lambda p, *k, **kw: St(prawdziwy(p, *k, **kw), hash(str(p)) & 0xFFFF)
                        if str(p).endswith(".jpg") else prawdziwy(p, *k, **kw))
    return a, b


def _baza(tmp_path, *foldery):
    db = skaner.otworz_baze(tmp_path / "b.sqlite")
    for f in foldery:
        skaner.skanuj(str(f), db, wypisz=lambda *_: None)
    duplikaty.szukaj(db)
    return db, duplikaty.grupy(db)


def test_rozpoznanie(udzialy, tmp_path):
    a, b = udzialy
    assert dyski.ten_sam_plik(str(a / "x.jpg"), str(b / "x.jpg")) and wykonawca._ten_sam_plik(str(a / "x.jpg"), str(b / "x.jpg"))
    c = tmp_path / "kopia"
    c.mkdir()
    shutil.copy2(a / "x.jpg", c / "x.jpg")   # prawdziwa kopia: ta sama nazwa, rozmiar i data
    assert not dyski.ten_sam_plik(str(a / "x.jpg"), str(c / "x.jpg"))
    assert sorted(os.listdir(a)) == ["x.jpg"] == os.listdir(c)   # znacznik posprzątany


@pytest.mark.parametrize("ominiety", [False, True])
def test_jedyny_plik_nie_jest_odkladany(udzialy, tmp_path, monkeypatch, ominiety):
    a, b = udzialy
    db, g = _baza(tmp_path, a, b)
    assert len(g) == 1 and g[0]["n"] == 2
    if ominiety:   # gdyby rozpoznanie zawiodło: plik wraca, bo razem z „kopią” zniknął ten do zostawienia
        monkeypatch.setattr(dyski, "ten_sam_plik", lambda *_: False)
    ids = [p["id"] for p in g[0]["pliki"]]
    w = duplikaty.przenies(db, [{"zostaw": ids[0], "usun": ids[1:]}])
    assert w["przeniesione"] == 0 and "ten sam plik" in w["pominiete"][0]
    assert (a / "x.jpg").read_bytes() == b"zdjecie" * 1000
    assert db.execute("SELECT COUNT(*) FROM pliki").fetchone()[0] == 2 and duplikaty.ostatnia_partia(db) is None
    db.close()


def test_prawdziwa_kopia_dalej_odkladana_i_cofana(tmp_path):
    for n in ("a", "b"):
        (tmp_path / n).mkdir()
        (tmp_path / n / "x.jpg").write_bytes(b"to samo" * 500)
        os.utime(tmp_path / n / "x.jpg", (1e9, 1e9))
    db, g = _baza(tmp_path, tmp_path / "a", tmp_path / "b")
    ids = [p["id"] for p in g[0]["pliki"]]
    assert duplikaty.przenies(db, [{"zostaw": ids[0], "usun": ids[1:]}])["przeniesione"] == 1
    assert duplikaty.cofnij(db)["przywrocone"] == 1 and (tmp_path / "a" / "x.jpg").exists() and (tmp_path / "b" / "x.jpg").exists()
    db.close()
