"""The Dashboard's next sync is Sync's own (issue 39 V6.7/V6.8): `dashboard().ready` says the outlook of the choice that
`sync_preview()` starts with and `sync run` takes without a flag, for the same records, settings and folders."""
from __future__ import annotations

from datetime import datetime

import pytest

from discjockey import db, library, pending_signs
from discjockey.hub import views
from discjockey.settings import Settings, save_settings
from hub_helpers import (ID1, ID2, LOSSY, TRACKS, entry, fake_spotify, make_api, make_root, refreshed, track,
                         write, write_state)

BOUNCE, TRANCE = f"playlist:{ID1}", f"playlist:{ID2}"
TODAY = "2026-10-20"  # the day of `hub_helpers.services()`


def library_with_a_plan(tmp_path, monkeypatch, settings=Settings(), used=None, tracks=None):
    """A library read once. Its plan: a weekly check of "Get Naughty" (both playlists), downloads of "AEIOU"
    (Hard_Bounce) and "non stop" (Powertrance), and a weekly check of "Crate Song" (Hard_Bounce), whose file sits in a
    watched folder. `used`: the Qobuz downloads made today."""
    paths = make_root(tmp_path / "music")
    watched = tmp_path / "Crates" / "Techno"  # outside the music folder, as a watched folder must be
    write(paths, str(watched / "Example Artist - Crate Song.mp3"), b"lossy crate song")
    with db.connect(paths.db_file) as conn:
        db.add_watched_folder(conn, watched.parent, datetime(2026, 10, 1))
    state = library.load_state(paths)
    state["tracks"]["t6"] = entry(artist="Example Artist", title="Crate Song", duration_ms=180000, folder="Hard_Bounce",
                                  path=str(watched / "Example Artist - Crate Song.mp3"), status="not_lossless",
                                  source="youtube", source_id="c", source_format="opus", cutoff_hz=16000)
    if used is not None:
        state["qobuz_usage"]["days"] = {TODAY: used}
    write_state(paths, state)
    save_settings(paths.settings_file, settings)
    fake_spotify(monkeypatch, tracks or {ID1: [*TRACKS[ID1], track("t6", "Crate Song", "Example Artist")], ID2: TRACKS[ID2]})
    api, rec = make_api(paths)
    refreshed(api, rec)
    return paths, api


def both(api):
    """(the preview, the Dashboard's facts of the next sync, the outlook the preview starts with: of its default
    choice, of no tick without one)."""
    preview = api.sync_preview()
    ready = api.dashboard()["ready"]
    chosen = next((p["outlook"] for p in preview["presets"] if p["key"] == preview["default_how_many"]), None)
    outlook = chosen or api.sync_outlook(preview["plan_id"], [])
    return preview, ready, {k: outlook[k] for k in views.NEXT_SYNC_FIELDS}


def facts(ready):
    return {k: ready[k] for k in views.NEXT_SYNC_FIELDS}


def sync_parts(bar):
    """What a bar says of this run and the days after: the counts of its `today` and `later` parts."""
    return {k: bar[k] and bar[k]["count"] for k in ("today", "later")}


def assert_the_day_card_speaks_of_the_same_songs(api, preview, ready):
    """The Dashboard's bar has the `today` and `later` of the Sync page's bar for the choice it starts with."""
    chosen = next((p["outlook"] for p in preview["presets"] if p["key"] == preview["default_how_many"]), None)
    outlook = chosen or api.sync_outlook(preview["plan_id"], [])
    assert sync_parts(ready["day_bar"]) == sync_parts(outlook["day_bar"]) if ready["day_bar"] else not outlook["today"]


# the watched folder is "Crates" and its crate "Crates/Techno"
@pytest.mark.parametrize("settings, used, runs, blocked", [
    (Settings(), None, 4, None),                                                   # all fit
    (Settings(qobuz_skipped=True), None, 4, None),                                 # no daily limit
    (Settings(), 1000, 0, "Nothing to run today · downloads start tomorrow"),      # nothing left today
    (Settings(daily_qobuz_limit=1), None, 1, None),                                # what fits today
    (Settings(scope_off=(BOUNCE,)), None, 3, None),                                # the crate keeps its song
    (Settings(weekly_off=("weekly",)), None, 2, None),
    (Settings(scope_off=(BOUNCE, TRANCE, "folder:{crates}")), None, 0, "Everything is switched off"),
])
def test_the_dashboard_says_what_the_previews_default_choice_says(tmp_path, monkeypatch, settings, used, runs,
                                                                  blocked):
    off = tuple(t.format(crates=tmp_path / "Crates") for t in settings.scope_off)
    _, api = library_with_a_plan(tmp_path, monkeypatch, Settings(**{**settings.__dict__, "scope_off": off}), used)
    preview, ready, outlook = both(api)
    assert facts(ready) == outlook
    assert_the_day_card_speaks_of_the_same_songs(api, preview, ready)
    assert (ready["run_tracks"], ready["blocked_text"]) == (runs, blocked) and ready["up_to_date_text"] is None
    assert bool(ready["run_tracks"]) != bool(blocked)  # every plan with an action says one of the two


def test_a_switched_off_folder_takes_its_song_with_it_when_no_playlist_holds_it_on(tmp_path, monkeypatch):
    _, api = library_with_a_plan(tmp_path, monkeypatch,
                                 Settings(scope_off=(BOUNCE, f"folder:{tmp_path / 'Crates'}")))
    preview, ready, outlook = both(api)
    assert facts(ready) == outlook and ready["run_tracks"] == 2  # "Get Naughty" and "non stop", which Powertrance has
    assert {r["track_id"] for g in preview["groups"] for r in g["actions"] if r["left_out"]} == {"t4", "t6"}


def test_the_warning_signs_that_wait_for_the_lock_change_no_number(tmp_path, monkeypatch):
    # the Dashboard shows them with the records (`_shown_state`); a running job holds them back like this
    paths, api = library_with_a_plan(tmp_path, monkeypatch, Settings(daily_qobuz_limit=2))
    before = facts(api.dashboard()["ready"])
    pending_signs.add(paths, [("qobuz", "auto_stop", "Paused after three failures")], datetime(2026, 10, 20, 21, 46))
    _, ready, outlook = both(api)
    assert facts(ready) == outlook == before


def test_a_plan_without_an_action_is_up_to_date_in_the_previews_words(tmp_path, monkeypatch):
    paths = make_root(tmp_path)
    fake_spotify(monkeypatch, {ID1: [TRACKS[ID1][0]], ID2: []})
    api, rec = make_api(paths)
    refreshed(api, rec)
    preview, ready = api.sync_preview(), api.dashboard()["ready"]
    assert preview["groups"] == [] and ready["actions"] == 0
    assert ready["up_to_date_text"] == preview["up_to_date_text"] == "2 playlists · 1 track"
    assert facts(ready) == {"run_tracks": 0, "time_value_text": "0", "time_unit_text": "min", "limit_reached": False,
                            "blocked_text": None}
