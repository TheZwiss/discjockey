import subprocess
import sys


def test_help_runs():
    r = subprocess.run([sys.executable, "-m", "discjockey", "--help"], capture_output=True, text=True)
    assert r.returncode == 0
    assert "Discjockey" in r.stdout
