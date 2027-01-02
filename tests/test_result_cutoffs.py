"""A result says the cutoff of the file the song has now beside that file's status, so a lossy one's badge says its kHz
and the run counts it by quality. The places that build a result from a journal entry or from the state, one by one
(`upgrades` is covered by its own flows in test_upgrades.py and test_swap.py)."""
from datetime import datetime

import pytest

from discjockey import auto_upgrade, convert, rename, report
from discjockey.hub import views

ENTRY = {"folder": "A", "artist": "X", "title": "1", "status": "not_lossless", "cutoff_hz": 16000, "source": "youtube",
         "path": "Library/A/X - 1.aiff"}


def check(result):
    assert (result.status, result.cutoff_hz) == ("not_lossless", 16000)
    assert views.result_badge(vars(result))["text"] == "16.0 kHz"


@pytest.mark.parametrize("chain", [None, {"note": "made an AIFF"}])
def test_a_renamed_or_converted_and_renamed_result_says_the_cutoff(chain):
    check(rename._result({"entry": ENTRY, "rekordbox": None, "chain": chain, "track_id": "t1",
                          "new": ENTRY["path"]}))


@pytest.mark.parametrize("op", [
    {"superseded": None, "check": {"repointed": True, "aligned": True}},  # placed for a missing file
    {"superseded": "Superseded/A/X - 1.aiff", "source": "upgrade"},  # swapped (a new AIFF)
    {"superseded": "Superseded/A/X - 1.mp3", "source": "file"},  # converted
])
def test_a_placed_swapped_or_converted_result_says_the_cutoff(op):
    check(convert._result("t1", ENTRY, {**op, "rekordbox": None, "entry": ENTRY, "new": ENTRY["path"]}))


@pytest.mark.parametrize("action", ["same_track", "place"])
def test_an_auto_upgrade_result_says_the_cutoff(action):
    log = report.RunLog(datetime(2026, 11, 1))
    auto_upgrade._file(log, {"tracks": {"t1": ENTRY}},
                       [{"track": "t1", "state": "done", "action": action, "message": ""}], None)
    check(log.results[0])
