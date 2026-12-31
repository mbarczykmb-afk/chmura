"""🐘 Najczęstsze zapytania okna na dużej bibliotece: szybko i bez pytania dysku o każdy plik."""
import subprocess
import sys
from pathlib import Path


def test_duza_biblioteka(tmp_path):
    p = Path(__file__).resolve().parents[1] / "narzedzia" / "duza_biblioteka.py"
    w = subprocess.run([sys.executable, "-X", "utf8", str(p), "--ile", "20000", "--folder", str(tmp_path)], capture_output=True, text=True, encoding="utf-8", timeout=240)
    assert w.returncode == 0, w.stdout + w.stderr
