"""A settings change that changes a value is a line of the operations log (`history`, group `settings`; issue 39 V4.8a):
`set_auto_upgrade`, `set_read_liked_music`, `save_limits` and `set_sync_scope` write one, with the words of the command
that undoes it. The line has no version, is written after the save and while the library lock is held, and is not
made when nothing changed or no music folder is chosen. The login writes, `mark_warnings_seen`, `setup_skip_import`
and `set_music_folder` log nothing."""
from __future__ import annotations

import json

import pytest

from discjockey import library, ops, words
from discjockey.hub.api import CliApi
from discjockey.settings import Account, Settings, load_settings, save_settings
from hub_helpers import ID1, ID2, make_api, make_root, make_unbound_api, wait_job

BOUNCE, TRANCE = f"playlist:{ID1}", f"playlist:{ID2}"
FIELDS = ("group", "track_id", "version", "result")


def lines(paths) -> list[dict]:
    """The operations log's lines, in order (none when there is no log)."""
    if not paths.operations_log.exists():
        return []
    return [json.loads(line) for line in paths.operations_log.read_text(encoding="utf-8").splitlines()]


def logged(paths) -> list[tuple]:
    """`(operation, message, undo)` of every line of the log."""
    return [(line["operation"], line["message"], line["undo"]) for line in lines(paths)]


@pytest.fixture
def root(tmp_path):
    return make_root(tmp_path)


def test_auto_upgrade_logs_a_change_with_the_opposite_switch_as_its_undo(root):
    api, rec = make_api(root)
    assert wait_job(api, rec, api.set_auto_upgrade(False)).ok
    (line,) = lines(root)
    assert (line["group"], line["track_id"], line["version"], line["result"]) == ("settings", "", None, "done")
    assert (line["operation"], line["message"], line["undo"]) == (
        "setting_auto_upgrade", "Upgrade automatically when I sync: turned off.", ["settings", "set", "auto-upgrade", "on"])
    assert line["time"] == "2026-10-20T21:47:00" and line["artist"] is None and line["title"] is None
    assert wait_job(api, rec, api.set_auto_upgrade(False)).ok  # the same value again: the job ends ok, no new line
    assert len(lines(root)) == 1
    assert wait_job(api, rec, api.set_auto_upgrade(True)).ok
    assert logged(root)[1] == ("setting_auto_upgrade", "Upgrade automatically when I sync: turned on.",
                               ["settings", "set", "auto-upgrade", "off"])


def test_read_liked_music_logs_the_stored_choice_and_says_it_in_its_result(root):
    save_settings(root.settings_file, Settings(accounts={"youtube": Account("chrome", 30)}))
    api, rec = make_api(root)
    f = wait_job(api, rec, api.set_read_liked_music(True))
    assert f.ok and f.result == {"read_liked_music": True}
    assert logged(root) == [("setting_read_liked_music", "Read my Liked music: turned on.",
                             ["settings", "set", "read-liked-music", "off"])]
    assert wait_job(api, rec, api.set_read_liked_music(True)).ok and len(lines(root)) == 1
    assert wait_job(api, rec, api.set_read_liked_music(False)).result == {"read_liked_music": False}
    assert logged(root)[1] == ("setting_read_liked_music", "Read my Liked music: turned off.",
                               ["settings", "set", "read-liked-music", "on"])


def test_a_refused_liked_music_switch_logs_nothing(root):
    api, rec = make_api(root)
    assert not wait_job(api, rec, api.set_read_liked_music(True)).ok  # no YouTube account
    assert api.set_read_liked_music("yes")["kind"] == "refused"
    assert lines(root) == []


def test_a_limit_logs_what_changed_and_the_extra_only_when_it_was_todays(root):
    save_settings(root.settings_file, Settings(accounts={"youtube": Account("chrome", 30)}))
    api, rec = make_api(root)
    assert wait_job(api, rec, api.save_limits("qobuz", 40, 0)).ok  # only the limit
    assert wait_job(api, rec, api.save_limits("qobuz", 40, 0)).ok  # nothing changed: no line
    assert wait_job(api, rec, api.save_limits("qobuz", 40, 5)).ok  # only today's extra: 0 -> 5
    assert wait_job(api, rec, api.save_limits("qobuz", 50, 5)).ok  # only the limit, the extra stays
    assert wait_job(api, rec, api.save_limits("qobuz", 50, 0)).ok  # only the extra: 5 -> 0
    assert wait_job(api, rec, api.save_limits("qobuz", 45, 7)).ok  # both
    assert wait_job(api, rec, api.save_limits("youtube", 25)).ok  # an account's limit
    assert [(o, m, u) for o, m, u in logged(root)] == [
        ("setting_limit", "Qobuz daily limit: 40 a day (was 60).", ["limits", "set", "qobuz", "60"]),
        ("setting_limit", "Qobuz extra for today: 5 (was none).",
         ["limits", "set", "qobuz", "40", "--extra-today", "0"]),
        ("setting_limit", "Qobuz daily limit: 50 a day (was 40).",
         ["limits", "set", "qobuz", "40", "--extra-today", "5"]),
        ("setting_limit", "Qobuz extra for today: none (was 5).",
         ["limits", "set", "qobuz", "50", "--extra-today", "5"]),
        ("setting_limit", "Qobuz daily limit: 45 a day (was 50). Qobuz extra for today: 7 (was none).",
         ["limits", "set", "qobuz", "50", "--extra-today", "0"]),
        ("setting_limit", "YouTube Premium daily limit: 25 a day (was 30).",
         ["limits", "set", "youtube", "30"])]
    assert {line["group"] for line in lines(root)} == {"settings"} and {line["version"] for line in lines(root)} == {None}


def test_no_extra_given_keeps_todays_extra_through_the_api(root):
    api, rec = make_api(root)
    assert wait_job(api, rec, api.save_limits("qobuz", 40, 5)).ok
    saved = wait_job(api, rec, api.save_limits("qobuz", 50, None))
    assert saved.ok and saved.result == {"service": "qobuz", "limit": 50, "extra_today": 5}
    assert load_settings(root.settings_file).extra_of("qobuz", api._today()) == 5
    assert api.limits_what_if("qobuz", 50)["extra_today"] == 5  # a dry run says it too
    assert api.limits_what_if("qobuz", 50, 0)["extra_today"] == 0
    assert wait_job(api, rec, api.save_limits("qobuz", 50, 0)).result["extra_today"] == 0
    assert api.save_limits("qobuz", 50, 999)["kind"] == "refused"  # a number out of range is still refused


def test_an_extra_of_another_day_is_not_the_old_extra(root):
    save_settings(root.settings_file, Settings(extra_date="2026-10-19", extra_amount=9))
    api, rec = make_api(root)
    assert wait_job(api, rec, api.save_limits("qobuz", 40)).ok
    assert logged(root)[0][2] == ["limits", "set", "qobuz", "60"]  # yesterday's extra is gone, not an extra to restore
    save_settings(root.settings_file, Settings(extra_date="2026-10-19", extra_amount=9))
    assert wait_job(api, rec, api.save_limits("qobuz", 60)).ok  # same limit and no extra today: no line
    assert len(lines(root)) == 1


def test_the_scope_logs_each_direction_with_the_names_and_the_opposite_command(root):
    api, rec = make_api(root)
    assert wait_job(api, rec, api.set_sync_scope([], [BOUNCE, "kind:weekly", "folder:/Volumes/Away/Crate"])).ok
    assert wait_job(api, rec, api.set_sync_scope([], [BOUNCE])).ok  # already off: no line
    assert wait_job(api, rec, api.set_sync_scope([BOUNCE], [])).ok
    assert logged(root) == [
        ("sync_scope_off", "Left out of the sync: Hard_Bounce, Crate, Weekly checks.",
         ["sync", "scope", "on", *sorted([BOUNCE, "folder:/Volumes/Away/Crate", "kind:weekly"])]),  # the items sorted
        ("sync_scope_on", "Back in the sync: Hard_Bounce.", ["sync", "scope", "off", BOUNCE])]


def test_a_mixed_scope_change_logs_two_lines_off_first(root):
    api, rec = make_api(root)
    assert wait_job(api, rec, api.set_sync_scope([], [TRANCE, "kind:retry"])).ok
    assert wait_job(api, rec, api.set_sync_scope([TRANCE, "kind:retry"], [BOUNCE])).ok
    assert [(o, m) for o, m, _ in logged(root)[1:]] == [("sync_scope_off", "Left out of the sync: Hard_Bounce."),
                                                        ("sync_scope_on", "Back in the sync: Powertrance, Not found last time.")]
    assert logged(root)[2][2] == ["sync", "scope", "off", "kind:retry", TRANCE]


def test_with_no_music_folder_the_change_is_saved_and_no_log_is_made(tmp_path):
    support = tmp_path / "support"
    api, rec = make_unbound_api(support)
    assert wait_job(api, rec, api.set_auto_upgrade(False)).ok
    assert wait_job(api, rec, api.set_sync_scope([], ["kind:weekly"])).ok
    assert not load_settings(support / "settings.json").auto_upgrade
    assert not list(tmp_path.rglob("operations.jsonl")) and not list(tmp_path.rglob("reports"))


def test_a_settings_file_that_cannot_be_read_logs_nothing(root):
    root.settings_file.write_text("{ not json")
    api, rec = make_api(root)
    f = wait_job(api, rec, api.set_auto_upgrade(False))
    assert not f.ok and f.problem == "config_invalid"
    assert lines(root) == [] and root.settings_file.read_text() == "{ not json"


def test_the_line_is_written_after_the_save_and_while_the_library_lock_is_held(root, monkeypatch):
    api, rec = make_api(root)
    seen = []
    real = ops.log_change

    def reading(paths, now, group, operation, message, undo, **kw):
        try:
            with library.run_lock(root.lock):
                held = False
        except library.LockHeld:
            held = True
        seen.append((load_settings(root.settings_file).auto_upgrade, held))
        real(paths, now, group, operation, message, undo, **kw)

    monkeypatch.setattr(ops, "log_change", reading)
    assert wait_job(api, rec, api.set_auto_upgrade(False)).ok
    assert seen == [(False, True)]  # the new value is in the file, and the library lock is not let go yet


def test_a_log_that_cannot_be_written_never_fails_the_saved_change(root, monkeypatch):
    api, rec = make_api(root)

    def failing(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(ops, "log_change", failing)
    assert wait_job(api, rec, api.set_auto_upgrade(False)).ok
    assert not load_settings(root.settings_file).auto_upgrade


def test_a_change_that_raises_writes_no_line(root, monkeypatch):
    api, _ = make_api(root)
    with pytest.raises(RuntimeError):
        api._update_settings(lambda s: (_ for _ in ()).throw(RuntimeError("no")), log=lambda b, a: [("x", "y", None, None)])
    assert lines(root) == []


def test_the_other_settings_writes_log_nothing(root, tmp_path):
    api, rec = make_api(root)
    assert wait_job(api, rec, api.mark_warnings_seen("qobuz")).ok
    assert api.setup_skip_import()["ok"]
    library.write_music_folder(root.support, root.root)
    other = tmp_path / "elsewhere"
    other.mkdir()
    assert api.set_music_folder(str(other))["restart"] is True
    assert wait_job(api, rec, api.setup_skip_qobuz()).ok
    assert lines(root) == []


def test_history_offers_the_newest_settings_undo_with_no_guard_and_older_ones_say_why_not(root):
    api, rec = make_api(root, api_class=CliApi)
    assert wait_job(api, rec, api.set_auto_upgrade(False)).ok
    assert wait_job(api, rec, api.save_limits("qobuz", 40)).ok
    by_text = {e["text"]: e for e in api.history()["entries"]}
    limit = by_text["Qobuz daily limit: 40 a day (was 60)."]
    switch = by_text["Upgrade automatically when I sync: turned off."]
    assert switch["undo"] is None and switch["cant_text"] == words.LATER_CHANGE["settings"]
    assert (limit["undo"], limit["cant_text"]) == ("limits set qobuz 60", None)  # the newest: no `--if-version`
    assert wait_job(api, rec, api.set_auto_upgrade(True)).ok
    undoable = [e for e in api.history()["entries"] if e["undo"]]
    assert [e["undo"] for e in undoable] == ["settings set auto-upgrade off"]


def test_the_liked_music_undo_is_offered_as_its_command(root):
    save_settings(root.settings_file, Settings(accounts={"youtube": Account("chrome", 30)}))
    api, rec = make_api(root, api_class=CliApi)
    assert wait_job(api, rec, api.set_read_liked_music(True)).ok
    (entry,) = [e for e in api.history()["entries"] if e["text"].startswith("Read my Liked music")]
    assert (entry["undo"], entry["cant_text"]) == ("settings set read-liked-music off", None)



def test_every_settings_line_carries_the_command_that_made_it(root):
    api, rec = make_api(root)
    for limit in (50, 40):
        assert wait_job(api, rec, api.save_limits("qobuz", limit)).ok
    assert wait_job(api, rec, api.set_auto_upgrade(False)).ok
    assert wait_job(api, rec, api.set_sync_scope([], ["kind:weekly", BOUNCE])).ok
    assert [line["did"] for line in lines(root)] == [
        ["limits", "set", "qobuz", "50"], ["limits", "set", "qobuz", "40"], ["settings", "set", "auto-upgrade", "off"],
        ["sync", "scope", "off", *sorted([BOUNCE, "kind:weekly"])]]
    assert lines(root)[1]["undo"] == lines(root)[0]["did"]  # the undo of one change is the command that made the one before


def test_history_closes_the_pair_when_an_undo_is_run_and_offers_the_older_change(root):
    api, rec = make_api(root, api_class=CliApi)
    for limit in (50, 40):
        assert wait_job(api, rec, api.save_limits("qobuz", limit)).ok
    assert wait_job(api, rec, api.save_limits("qobuz", 50)).ok  # the undo of the newest, run as history typed it
    by_text = {e["text"]: e for e in api.history()["entries"]}
    reversed_ = by_text["Qobuz daily limit: 40 a day (was 50)."]
    assert (reversed_["undo"], reversed_["cant_text"]) == (None, words.UNDONE)
    assert by_text["Qobuz daily limit: 50 a day (was 40)."]["undo"] == "limits set qobuz 40"  # the undo: a redo
    assert by_text["Qobuz daily limit: 50 a day (was 60)."]["undo"] == "limits set qobuz 60"  # the older change
