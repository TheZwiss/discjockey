"""scripts/time_dashboard.py builds its made-up library and times both answers (a tiny library here)."""
import re
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "time_dashboard.py"


def test_it_times_the_dashboard_and_the_sync_preview_of_the_library_it_made():
    out = subprocess.run([sys.executable, str(SCRIPT), "--songs", "60", "--playlists", "3", "--crates", "4", "--plan",
                          "12", "--reports", "2", "--rows", "4", "--repeat", "1"],
                         capture_output=True, text=True, check=True).stdout.splitlines()
    assert re.fullmatch(r"dashboard: first \d+ ms, then \d+ ms, [\d,]+ bytes", out[0])
    assert re.fullmatch(r"sync_preview: \d+ ms, [\d,]+ bytes, 12 rows", out[1])
