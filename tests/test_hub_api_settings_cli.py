"""What the command line's api (`CliApi`) needs for the settings writes (issue 39 V4.8a): the checks that answer before a
job, a `set_music_folder` that starts nothing, the scope's items by name, and the words beside each write's result."""
from __future__ import annotations

import threading

import pytest

from discjockey import library, words
from discjockey.hub import outcomes, windows
from discjockey.hub.api import LIKED_NEEDS_LOGIN, CliApi
from discjockey.settings import Account, Settings, save_settings
from hub_helpers import ID1, ID2, make_api, make_root, make_unbound_api, wait_job

BOUNCE, TRANCE = f"playlist:{ID1}", f"playlist:{ID2}"


@pytest.fixture
def root(tmp_path):
    return make_root(tmp_path)


def files_under(path) -> set:
    return {p.relative_to(path) for p in path.rglob("*")}


# --- the checks before a job ---------------------------------------------------------------------------------------

def test_the_checks_of_the_limit_writes_refuse_as_the_job_would_and_write_nothing(root):
    api, _ = make_api(root, api_class=CliApi)
    before = files_under(root.support) | files_under(root.root)
    assert api.prejob_save_limits("qobuz", 40) == {"ok": True}
    assert api.prejob_save_limits("qobuz", 40, 200) == {"ok": True}
    for limit, extra in ((0, 0), (501, 0), (40, 999), (40, -1)):
        answer = api.prejob_save_limits("qobuz", limit, extra)
        assert answer["ok"] is False and "The daily limit goes from 1 to" in answer["message"], (limit, extra)
    answer = api.prejob_save_limits("soundcloud", 10)
    assert (answer["ok"], answer["kind"], answer["message"]) == (False, "refused", "Set up SoundCloud Go+ first.")
    assert api.prejob_mark_warnings_seen("qobuz") == {"ok": True}
    assert api.prejob_mark_warnings_seen("soundcloud")["kind"] == "refused"
    assert files_under(root.support) | files_under(root.root) == before


def test_the_check_of_a_limit_is_the_one_the_dry_run_and_the_write_use(root):
    api, _ = make_api(root, api_class=CliApi)
    for args in (("qobuz", 0, 0), ("qobuz", 40, 999), ("soundcloud", 10, 0)):
        assert api.prejob_save_limits(*args) == api.limits_what_if(*args) == api.save_limits(*args)


def test_the_checks_of_the_limit_writes_need_a_music_folder(tmp_path):
    api, _ = make_unbound_api(tmp_path / "support", api_class=CliApi)
    for answer in (api.prejob_save_limits("qobuz", 40), api.prejob_mark_warnings_seen("qobuz")):
        assert (answer["ok"], answer["kind"]) == (False, "no_library")


def test_the_check_of_the_liked_music_switch(root):
    api, _ = make_api(root, api_class=CliApi)
    answer = api.prejob_set_read_liked_music(True)
    assert (answer["ok"], answer["kind"], answer["message"]) == (False, "not_set_up", LIKED_NEEDS_LOGIN)
    assert api.prejob_set_read_liked_music(False) == {"ok": True}
    assert api.prejob_set_read_liked_music("yes")["kind"] == "refused"
    save_settings(root.settings_file, Settings(accounts={"youtube": Account("chrome", 30)}))
    assert api.prejob_set_read_liked_music(True) == {"ok": True}
    assert not (root.root / "reports").exists() and not (root.support / "jobs").exists()  # nothing was written


def test_the_check_of_the_music_folder_refuses_what_the_write_refuses_and_says_when_the_window_would_ask(root, tmp_path):
    api, _ = make_api(root, api_class=CliApi)
    library.write_music_folder(root.support, root.root)
    support_before = files_under(root.support)
    a_file = tmp_path / "a file"
    a_file.write_text("x")
    answer = api.prejob_set_music_folder(str(a_file))
    assert (answer["ok"], answer["kind"], answer["message"]) == (False, "refused", library.FOLDER_PROBLEMS["not_a_folder"])
    assert answer["message"] == api.set_music_folder(str(a_file))["message"]
    new = tmp_path / "New"
    assert api.prejob_set_music_folder(str(new)) == {"ok": True, "asks": True}  # a library is bound: another folder asks
    assert not new.exists()  # the check makes nothing
    assert api.prejob_set_music_folder(str(root.root)) == {"ok": True, "asks": False}  # the folder in use again
    with_file = tmp_path / "Mine"
    with_file.mkdir()
    (with_file / "song.mp3").write_text("x")
    assert api.prejob_set_music_folder(str(with_file))["asks"] is True
    assert files_under(root.support) == support_before and not (root.support / "jobs").exists()


def test_with_no_folder_chosen_only_a_folder_with_other_files_asks(tmp_path):
    api, _ = make_unbound_api(tmp_path / "support", api_class=CliApi)
    assert api.prejob_set_music_folder(str(tmp_path / "home" / "Music" / "New")) == {"ok": True, "asks": False}
    empty = tmp_path / "Empty"
    empty.mkdir()
    assert api.prejob_set_music_folder(str(empty))["asks"] is False
    mine = tmp_path / "Mine"
    mine.mkdir()
    (mine / "song.mp3").write_text("x")
    assert api.prejob_set_music_folder(str(mine))["asks"] is True
    assert api.prejob_set_music_folder("relative")["kind"] == "refused"
    assert not (tmp_path / "support" / "config.json").exists()


# --- a command binds no services -----------------------------------------------------------------------------------

def test_a_command_with_no_folder_chosen_binds_in_place_and_starts_nothing(tmp_path):
    support = tmp_path / "support"
    api, _ = make_unbound_api(support, api_class=CliApi)
    threads = threading.active_count()
    music = tmp_path / "home" / "Music" / "Discjockey"
    answer = api.set_music_folder(str(music))
    assert answer["ok"] and answer["restart"] is False and answer["music"]["state"] == "ok"
    assert answer["music"]["path"] == str(music.resolve()) and music.is_dir()
    assert library.read_music_folder(support) == music.resolve()
    assert api._bound.root == music.resolve()
    assert threading.active_count() == threads
    assert api._jobs.current is None and not (support / "jobs").exists()
    assert api.sidebar()["ok"]  # the library is there to the next call of this process


# --- the scope's items by name -------------------------------------------------------------------------------------

def resolved(api, *texts):
    answer = api.resolve("scope_item", list(texts))
    return answer["resolved"] if answer["ok"] else answer


def test_a_playlist_is_found_by_its_folder_name_in_any_case_or_by_its_ref(root):
    api, _ = make_api(root, api_class=CliApi)
    assert resolved(api, "playlist:hard_BOUNCE", f"playlist:{ID2}", "kind:weekly", "kind:retry", " playlist:Powertrance ") == [
        BOUNCE, TRANCE, "kind:weekly", "kind:retry", TRANCE]


def test_a_folder_is_found_as_the_collections_take_it(root):
    api, _ = make_api(root, api_class=CliApi)
    assert resolved(api, "folder:Library/Hard_Bounce", "folder:Library/Hard_Bounce/") == [
        "folder:Library/Hard_Bounce"] * 2
    assert resolved(api, f"folder:{root.root}/Library/Hard_Bounce") == ["folder:Library/Hard_Bounce"]


def test_a_playlist_or_folder_nothing_has_is_unknown(root):
    api, _ = make_api(root, api_class=CliApi)
    answer = resolved(api, "playlist:Nope")
    assert (answer["outcome"], answer["reason"], answer["message"]) == (
        "bad_args", "unknown_id", words.NO_PLAYLIST.format(name="Nope"))
    answer = resolved(api, "folder:Nope")
    assert (answer["reason"], answer["message"]) == ("unknown_id", words.NO_FOLDER.format(path="Nope"))


@pytest.mark.parametrize("text", ["all", "Hard_Bounce", "kind:monthly", "kind:other", "playlist:", "folder: ", "unlisted"])
def test_anything_that_is_no_item_says_what_an_item_is(root, text):
    api, _ = make_api(root, api_class=CliApi)
    answer = resolved(api, text)
    assert (answer["outcome"], answer["reason"], answer["message"]) == ("bad_args", "usage", words.SCOPE_ITEM_WORDS)


def test_an_item_left_out_that_nothing_has_any_more_can_be_taken_back(root):
    api, rec = make_api(root, api_class=CliApi)
    gone = ["playlist:spotify:x", "folder:/Volumes/Away/Crate"]
    assert wait_job(api, rec, api.set_sync_scope([], gone)).ok
    assert resolved(api, *gone) == gone
    assert resolved(api, "playlist:other:y")["reason"] == "unknown_id"  # not left out: unknown


def test_with_no_music_folder_the_text_is_as_typed_and_the_write_checks_its_form(tmp_path):
    api, _ = make_unbound_api(tmp_path / "support", api_class=CliApi)
    assert resolved(api, " playlist:Mix ", "folder:/Volumes/X", "all") == ["playlist:Mix", "folder:/Volumes/X", "all"]
    assert api.set_sync_scope([], ["all"])["kind"] == "refused"


def test_a_playlists_file_that_cannot_be_read_has_no_lines(root):
    root.playlists_file.write_bytes(b"\xff\xfe not text")
    api, _ = make_api(root, api_class=CliApi)
    assert resolved(api, "playlist:Hard_Bounce")["reason"] == "unknown_id"
    assert resolved(api, "kind:weekly") == ["kind:weekly"]


# --- the words beside each write's result --------------------------------------------------------------------------

def said(api, method, result) -> dict:
    answer = api.result_words(method, result)
    assert answer["ok"]
    return {k: v for k, v in answer.items() if k != "ok"}


def test_a_saved_limit_says_the_service_and_the_extra(root):
    api, _ = make_api(root, api_class=CliApi)
    assert said(api, "save_limits", {"service": "qobuz", "limit": 40, "extra_today": 0}) == {
        "message": "Qobuz daily limit saved: 40 a day."}
    assert said(api, "save_limits", {"service": "youtube", "limit": 25, "extra_today": 5}) == {
        "message": "YouTube Premium daily limit saved: 25 a day, and 5 extra today."}


def test_got_it_says_which_command_still_lists_the_signs(root):
    api, _ = make_api(root, api_class=CliApi)
    assert said(api, "mark_warnings_seen", {"service": "soundcloud", "seen_until": "2026-10-20T21:47:00"}) == {
        "message": "The warning signs of SoundCloud Go+ are marked as seen. `limits show soundcloud` still lists them "
                   "for 14 days."}


def test_the_liked_music_switch_says_which_way_it_went(root):
    api, _ = make_api(root, api_class=CliApi)
    assert said(api, "set_read_liked_music", {"read_liked_music": True})["message"] == words.LIKED_MUSIC_SET[True]
    assert said(api, "set_read_liked_music", {"read_liked_music": False})["message"] == words.LIKED_MUSIC_SET[False]
    assert "`playlist add-liked`" in words.LIKED_MUSIC_SET[True]


def test_skipping_the_import_says_the_step_counts_as_done(root):
    api, _ = make_api(root, api_class=CliApi)
    assert said(api, "setup_skip_import", {}) == {"message": words.IMPORT_SKIPPED}
    assert "`folder add <folder>`" in words.IMPORT_SKIPPED


def test_a_music_folder_says_where_it_is_and_asks_to_reopen_only_for_a_window_on_another_folder(root, tmp_path):
    api, _ = make_api(root, api_class=CliApi)
    new = tmp_path / "New"
    result = {"music": {"state": "ok", "path": str(new), "suggested": "x"}, "restart": True}
    no_window = {"message": f"Your music folder is {new} now.", "data": {"restart": False}}  # no window open
    assert said(api, "set_music_folder", result) == no_window
    window = windows.register(root.support, root.root)
    try:
        asked = said(api, "set_music_folder", result)
        assert asked["person_steps"] == [outcomes.person_step("reopen_window")] and asked["data"] == {"restart": True}
        on_new = {"music": {"state": "ok", "path": str(root.root), "suggested": "x"}, "restart": False}
        shown = said(api, "set_music_folder", on_new)  # the open window shows this one
        assert "person_steps" not in shown and shown["data"] == {"restart": False}
    finally:
        window.close()
    assert said(api, "set_music_folder", result) == no_window


def test_the_folder_check_says_why_not_what_the_folder_holds_or_nothing(root, tmp_path):
    api, _ = make_api(root, api_class=CliApi)
    refused = api.check_music_folder("relative")
    assert said(api, "check_music_folder", refused) == {"message": library.FOLDER_PROBLEMS["not_absolute"]}
    mine = tmp_path / "Mine"
    mine.mkdir()
    (mine / "song.mp3").write_text("x")
    other = api.check_music_folder(str(mine))
    assert other["kind"] == "other_files"
    assert said(api, "check_music_folder", other) == {"message": words.MUSIC_FOLDER_OTHER_FILES}
    assert said(api, "check_music_folder", api.check_music_folder(str(tmp_path / "New"))) == {}  # kind new
    empty = tmp_path / "Empty"
    empty.mkdir()
    assert said(api, "check_music_folder", api.check_music_folder(str(empty))) == {}


def test_the_restart_answer_names_the_folder_just_saved(tmp_path):
    paths = make_root(tmp_path / "old")
    api, _ = make_api(paths)
    library.write_music_folder(paths.support, paths.root)
    other = tmp_path / "new"
    other.mkdir()
    answer = api.set_music_folder(str(other))
    assert answer["restart"] is True
    assert (answer["music"]["state"], answer["music"]["path"]) == ("ok", str(other.resolve()))
