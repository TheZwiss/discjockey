"""The Sync scope in settings.json (issue 39 V2.5b): `sync_scope()` reads it, `set_sync_scope(on, off)` is a settings
job. The window's switches and an agent's `sync scope` commands go through the same two methods, so a new `HubApi` (another
process) sees what one saved."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from discjockey.hub import views
from discjockey.models import WatchedFolder
from discjockey.settings import Settings, SettingsError, load_settings, save_settings
from hub_helpers import (ID1, ID2, PLAYLISTS, fake_spotify, make_api, make_root, make_unbound_api, refreshed, wait_job,
                         window)

BOUNCE = f"playlist:{ID1}"
TRANCE = f"playlist:{ID2}"
HARD = "folder:Library/Hard_Bounce"


def test_nothing_is_left_out_until_a_switch_is_turned_off(tmp_path):
    api, _ = make_api(make_root(tmp_path))
    assert api.sync_scope() == {"ok": True, "off": [], "weekly_off": []}


def test_off_adds_in_order_names_them_and_on_takes_them_back(tmp_path):
    paths = make_root(tmp_path)
    api, rec = make_api(paths)
    f = wait_job(api, rec, api.set_sync_scope([], [TRANCE, "kind:weekly", HARD]))
    assert (f.ok, f.kind) == (True, "set_sync_scope")
    want = {"off": [{"target": TRANCE, "name": "Powertrance"}, {"target": HARD, "name": "Hard_Bounce"}],
            "weekly_off": [{"kind": "weekly", "label": "Weekly checks"}]}
    assert f.result == want
    assert {k: v for k, v in api.sync_scope().items() if k != "ok"} == want
    s = load_settings(paths.settings_file)
    assert (s.scope_off, s.weekly_off) == ((TRANCE, HARD), ("weekly",))
    # more off: order kept, a repeat is not listed twice
    wait_job(api, rec, api.set_sync_scope([], [BOUNCE, TRANCE, "kind:retry"]))
    s = load_settings(paths.settings_file)
    assert (s.scope_off, s.weekly_off) == ((TRANCE, HARD, BOUNCE), ("weekly", "retry"))
    # on takes back (an item that was never off is no problem)
    f = wait_job(api, rec, api.set_sync_scope([HARD, "kind:weekly", "kind:retry", "folder:Library/Never"], []))
    assert [c["target"] for c in f.result["off"]] == [TRANCE, BOUNCE] and f.result["weekly_off"] == []
    assert load_settings(paths.settings_file).scope_off == (TRANCE, BOUNCE)


def test_a_target_nothing_has_any_more_stays_listed_under_its_target(tmp_path):
    api, rec = make_api(make_root(tmp_path))
    f = wait_job(api, rec, api.set_sync_scope([], ["playlist:spotify:gone", "folder:/Volumes/Away/Crate/"]))
    assert f.result["off"] == [{"target": "playlist:spotify:gone", "name": "playlist:spotify:gone"},
                               {"target": "folder:/Volumes/Away/Crate/", "name": "Crate"}]


def test_a_new_hub_sees_the_scope_another_one_saved(tmp_path):
    paths = make_root(tmp_path)
    one, rec = make_api(paths)
    assert wait_job(one, rec, one.set_sync_scope([], [BOUNCE, "kind:retry"])).ok
    two, _ = make_api(paths)
    seen = two.sync_scope()
    assert [c["target"] for c in seen["off"]] == [BOUNCE] and seen["off"][0]["name"] == "Hard_Bounce"
    assert seen["weekly_off"] == [{"kind": "retry", "label": "Not found last time"}]


@pytest.mark.parametrize("on, off, word", [
    ([], ["bogus"], "bogus"), (["kind:new"], [], "kind:new"), ([], ["folder:"], "folder:"), ([], [3], "3"),
    ([HARD], [HARD], HARD), (["kind:weekly"], ["kind:weekly"], "kind:weekly")])
def test_a_bad_item_or_one_in_both_lists_is_refused_before_a_job_and_changes_nothing(tmp_path, on, off, word):
    paths = make_root(tmp_path)
    api, rec = make_api(paths)
    answer = api.set_sync_scope(on, off)
    assert window(answer)["kind"] == "refused" and word in window(answer)["message"]
    assert not paths.settings_file.exists() and api._jobs.current is None


def test_the_lists_must_be_lists(tmp_path):
    api, _ = make_api(make_root(tmp_path))
    assert window(api.set_sync_scope(None, []))["kind"] == "refused"
    assert window(api.set_sync_scope([], "kind:weekly"))["kind"] == "refused"


def test_a_scope_write_keeps_every_other_setting(tmp_path):
    paths = make_root(tmp_path)
    save_settings(paths.settings_file, Settings(daily_qobuz_limit=40, qobuz_skipped=True, auto_upgrade=False))
    api, rec = make_api(paths)
    assert wait_job(api, rec, api.set_sync_scope([], [HARD])).ok
    s = load_settings(paths.settings_file)
    assert (s.daily_qobuz_limit, s.qobuz_skipped, s.auto_upgrade, s.scope_off) == (40, True, False, (HARD,))
    assert json.loads(paths.settings_file.read_text())["sync_scope"] == {"off": [HARD], "weekly_off": []}


def test_the_scope_works_with_no_music_folder(tmp_path):
    api, rec = make_unbound_api(tmp_path / "support")
    assert api.sync_scope() == {"ok": True, "off": [], "weekly_off": []}
    f = wait_job(api, rec, api.set_sync_scope([], ["kind:retry", HARD]))
    assert f.ok and f.result["off"] == [{"target": HARD, "name": "Hard_Bounce"}]
    assert api.sync_scope()["weekly_off"] == [{"kind": "retry", "label": "Not found last time"}]


def test_a_settings_file_that_cannot_be_read_shows_everything_on_and_refuses_the_write(tmp_path):
    paths = make_root(tmp_path)
    paths.settings_file.write_text('{"auto_upgrade": "yes"}')
    api, rec = make_api(paths)
    assert api.sync_scope()["off"] == []
    f = wait_job(api, rec, api.set_sync_scope([], [HARD]))
    assert not f.ok and paths.settings_file.read_text() == '{"auto_upgrade": "yes"}'


def test_a_playlists_file_that_is_not_text_still_gives_the_scope_with_targets_as_names(tmp_path):
    paths = make_root(tmp_path)
    api, rec = make_api(paths)
    assert wait_job(api, rec, api.set_sync_scope([], [TRANCE])).ok
    paths.playlists_file.write_bytes(b"\xff\xfe\x00")
    seen = api.sync_scope()
    assert seen["ok"] is True and seen["off"] == [{"target": TRANCE, "name": TRANCE}]


def switch_of(api, target):
    return api.sidebar()["switches"][target]


def test_the_sidebar_says_every_collections_switch_and_follows_a_new_one(tmp_path):
    api, rec = make_api(make_root(tmp_path))
    on = {"on": True, "can": True, "dim": False, "dim_text": None, "tip_text": "Hard_Bounce · in the sync",
          "empty_tip_text": "Hard_Bounce · nothing to sync",
          "locked_tip_text": "Hard_Bounce · in this sync · switch it once the sync ends"}
    assert switch_of(api, BOUNCE) == on
    assert wait_job(api, rec, api.set_sync_scope([], [BOUNCE])).ok
    assert switch_of(api, BOUNCE) == {**on, "on": False, "tip_text": "Hard_Bounce · left out of the sync",
                                      "empty_tip_text": None,
                                      "locked_tip_text": "Hard_Bounce · left out of this sync · switch it once the sync ends"}


def test_a_line_switched_off_since_the_read_still_switches_until_a_read_leaves_it_out(tmp_path, monkeypatch):
    fake_spotify(monkeypatch)
    paths = make_root(tmp_path, upgrade=True)
    api, rec = make_api(paths)
    off = PLAYLISTS.replace("Powertrance", "#off# Powertrance")
    paths.playlists_file.write_text(off)
    assert not switch_of(api, TRANCE)["can"]  # nothing read yet, and the line is off
    paths.playlists_file.write_text(PLAYLISTS)
    refreshed(api, rec)
    paths.playlists_file.write_text(off)
    assert switch_of(api, TRANCE)["can"]  # the plan still holds it
    refreshed(api, rec)
    assert switch_of(api, TRANCE) == {"on": False, "can": False, "dim": True, "dim_text": "switched off",
                                      "empty_tip_text": None, "locked_tip_text": None,
                                      "tip_text": "Powertrance · switched off on the Playlists page"}


def test_the_preview_says_what_each_switch_holds(tmp_path, monkeypatch):
    fake_spotify(monkeypatch)
    api, rec = make_api(make_root(tmp_path, upgrade=True))
    assert api.sync_preview()["collections_text"] == {}  # nothing read yet
    refreshed(api, rec)
    preview = api.sync_preview()
    held = {}
    for a in (a for g in preview["groups"] for a in g["actions"]):
        for t in a["in"]:
            held[t] = held.get(t, 0) + 1
    assert held and preview["collections_text"] == {
        t: f"{preview['collections'][t]} · {n} track{'s' if n > 1 else ''} to sync" for t, n in held.items()}


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads any file")
def test_a_settings_file_that_cannot_be_read_leaves_the_column_standing_with_everything_on(tmp_path):
    paths = make_root(tmp_path)
    api, _ = make_api(paths)
    save_settings(paths.settings_file, Settings(scope_off=(BOUNCE,)))
    paths.settings_file.chmod(0)
    try:
        with pytest.raises(SettingsError, match="can't be read"):
            load_settings(paths.settings_file)
        assert switch_of(api, BOUNCE)["on"] and api.sync_preview()["counts"] is None
    finally:
        paths.settings_file.chmod(0o600)


def test_the_crates_of_a_watched_folder_switch_by_the_folders_around_them():
    track = lambda k: {"artist": "a", "title": k, "status": "ok", "path": f"/Music/Techno/2019/{k}.mp3"}
    state = {"tracks": {"a": track("a"), "b": track("b")}}
    watched = [WatchedFolder(1, Path("/Music/Techno"), "import")]
    folder, crate = "folder:/Music/Techno", "folder:/Music/Techno/2019"
    switches = lambda **kw: views.sidebar(state, [], 0, watched=watched, **kw)["switches"]
    assert switches()[crate]["on"]
    under = switches(off=(folder,))[crate]
    assert (under["on"], under["can"], under["tip_text"]) == (False, False,
                                                             "2019 · left out with Techno · switch Techno on first")
    hidden = switches(overrides={"/Music/Techno/2019": False})[crate]
    assert (hidden["can"], hidden["tip_text"]) == (False, "2019 · hidden, so it goes with Techno")
