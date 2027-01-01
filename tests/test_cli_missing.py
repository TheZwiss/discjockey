"""Issue 43 E3b2, issue 51 G1a: the commands for songs whose file is missing, through the command line, end to end (plan §6.2):
`missing list`, `missing download` and `missing dont-want` with a song, with `--all`, with `--dry-run` and (Don't want it)
with and without `--yes`; nothing left, skipped songs and the exit codes. A job's worker runs in this process
(`test_cli_upgrade.inline_workers`). The library is `test_missing_actions`' own: t1 a playlist song with its file missing,
t2 one with a parked better version, t4 a song no playlist lists with a parked version, t5 the same with none, t6 one whose
parked record names a file of the user's, t7 a playlist song whose file is there. The text pages are pinned by
`tests/cli_golden/missing_list.txt` (the read) and `missing_download.txt` / `missing_dont_want.txt`."""
from __future__ import annotations

import json
import re
from datetime import date

import pytest
from hub_helpers import choose_music, entry, make_root, write, write_state
from rekordbox_helpers import make_master

from discjockey import db, words
from discjockey.cli import follow
from discjockey.hub import catalog, ids
from discjockey.hub.api import HubApi
from discjockey.library import load_state
from test_cli_upgrade import inline_workers, run, run_json  # noqa: F401 - fixtures

OK, BAD_ARGS, PARTIAL, REFUSED = 0, 2, 6, 7
SINCE = "2026-11-12T09:30:00"
TODAY = date(2026, 11, 18)  # the day the commands run on: a day of another year is worded with its year
PARKED_OLD = "Upgrades ready/Hard_Bounce/Old Artist - Old Song.aiff"
DECOY = "Library/Hard_Bounce/Decoy - Mine.aiff"
TO_DO_WORDS = "No song whose file is missing waits for"


def song(title, artist, **kw):
    path = kw.pop("path", f"Library/Hard_Bounce/{artist} - {title}.aiff")
    return entry(artist=artist, title=title, duration_ms=180000, folder="Hard_Bounce", path=path, status="lossless",
                 source="qobuz", source_id="q9", source_format="flac", **kw)


def parked(rel):
    return {"file": rel, "source": "qobuz", "source_id": "q2", "source_format": "flac", "found": "2026-10-18",
            "alignment": {"result": "exact", "offset_samples": 0, "offset_ms": 0.0, "drift_ms": 0.0,
                          "text": "matches exactly"}}


def with_missing(paths) -> None:
    """Songs whose file waits as missing, on `make_root(upgrade=True)`'s library (see the module's words)."""
    st = load_state(paths)
    st["tracks"]["t4"] = song("Old Song", "Old Artist", in_playlists=False, upgrade=parked(PARKED_OLD))
    st["tracks"]["t5"] = song("Plain Song", "Plain Artist", in_playlists=False)
    st["tracks"]["t6"] = song("Odd Song", "Odd Artist", in_playlists=False, upgrade=parked(DECOY))
    st["tracks"]["t7"] = song("Here Song", "Here Artist")
    for key in ("t4", "t5", "t6", "t7"):
        write(paths, st["tracks"][key]["path"], b"audio " + key.encode())
    write(paths, PARKED_OLD, b"parked old")
    write(paths, DECOY, b"the user's own file")
    write_state(paths, st)
    gone = [st["tracks"][k]["path"] for k in ("t1", "t2", "t4", "t5", "t6")]
    with db.connect(paths.db_file) as conn:
        for rel in gone:
            conn.execute("UPDATE files SET missing_since = ? WHERE path = ?", (SINCE, rel.removeprefix("Library/")))
        conn.commit()
    for rel in gone:
        (paths.root / rel).unlink()


def missing_library(tmp_path, monkeypatch):
    """The library of this module's words, chosen as the music folder, rekordbox closed with no tracks (also the golden
    harness's, for the page of `missing list`). The hub's day is pinned (`TODAY`), so its words don't change with the day
    the tests run on."""
    monkeypatch.setattr(HubApi, "_today", lambda self: TODAY)
    paths = make_root(tmp_path, upgrade=True)
    with_missing(paths)
    choose_music(tmp_path, monkeypatch)
    make_master(tmp_path / "rekordbox", [])
    monkeypatch.setenv("DISCJOCKEY_REKORDBOX", str(tmp_path / "rekordbox"))
    return paths


@pytest.fixture
def lib(tmp_path, monkeypatch, inline_workers):
    monkeypatch.setattr(ids, "SPOTIFY_ID", re.compile(r"[A-Za-z0-9]{2,22}"))  # t1, t2... pass as song keys
    return missing_library(tmp_path, monkeypatch)


def tracks(paths):
    return load_state(paths)["tracks"]


def tree(paths):
    return sorted(p.relative_to(paths.root).as_posix() for p in paths.root.rglob("*")
                  if p.is_file() and ".discjockey" not in p.parts and ".support" not in p.parts)


def group(env):
    return next(g for g in env["data"]["groups"] if g["key"] == "missing_file")


# --- missing list ---

def test_missing_list_is_the_to_do_group_with_each_songs_action_and_words(lib, capsys):
    code, env = run_json(["missing", "list"], capsys)
    assert code == OK and env["command"] == "missing list" and [g["key"] for g in env["data"]["groups"]] == ["missing_file"]
    g = group(env)
    assert g["all"] == {"download_again": 2, "dont_want": 5, "label": "Select all · 5", "ids": ["t2", "t6", "t4", "t5", "t1"]}
    by = {i["track_id"]: i["missing"] for i in g["items"]}
    assert sorted(by) == ["t1", "t2", "t4", "t5", "t6"]
    assert (by["t1"]["action"], by["t1"]["will"]) == ("download_again", "Downloads again at your next sync")
    assert by["t4"]["action"] == "dont_want" and by["t4"]["upgrade_waiting"] is True and by["t4"]["also"] is None
    assert by["t1"]["also"]["action"] == "dont_want" and by["t1"]["also"]["will"] == "Forgotten, and never downloaded again"


def test_the_text_page_of_missing_list_says_what_each_song_will_get_in_the_engines_words(lib, capsys):
    code, out, err = run(["missing", "list"], capsys)
    assert code == OK and err == ""
    assert "Missing files" in out and "Downloads again at your next sync" in out and "Forgotten from your library" in out
    assert "Forgotten, and never downloaded again" in out          # the second button's words, in their own column
    assert "download_again" not in out and "{" not in out  # no raw keys or dicts of the nested object


def test_the_text_page_leaves_out_the_head_links_words_and_verbose_and_json_keep_them(lib, capsys):
    # (a, FB) "Select all · 5" is the window's link text; the terminal shows the two counts `--all` acts on
    code, out, err = run(["missing", "list"], capsys)
    assert code == OK and "Select all" not in out and re.search(r"Download again\s+2", out)
    code, out, err = run(["missing", "list", "--verbose"], capsys)
    assert code == OK and "Select all · 5" in out
    code, env = run_json(["missing", "list"], capsys)
    assert group(env)["all"]["label"] == "Select all · 5"


# --- missing download ---

def test_download_again_for_a_song_sets_file_gone_and_changes_nothing_else(lib, capsys):
    before = tree(lib)
    code, env = run_json(["missing", "download", "t1"], capsys)
    assert code == OK and env["outcome"] == "ok" and env["command"] == "missing download" and env["job"], env
    assert env["data"]["action"] == "download_again" and env["data"]["done"] == ["t1"] and env["data"]["skipped"] == []
    assert env["message"] == "1 song downloads again at your next sync."
    [row] = env["data"]["results"]
    assert (row["track_id"], row["state"], row["reason"], row["words"]) == \
           ("t1", "done", None, "Downloads again at your next sync")
    assert tracks(lib)["t1"]["file_gone"] and tree(lib) == before


def test_a_missing_rows_old_path_names_the_song(lib, capsys):
    old = tracks(lib)["t1"]["path"]
    code, env = run_json(["missing", "download", old], capsys)
    assert code == OK and env["data"]["done"] == ["t1"], env


def test_download_again_all_acts_on_the_groups_download_again_songs_only(lib, capsys):
    code, env = run_json(["missing", "download", "--all"], capsys)
    assert code == OK and sorted(env["data"]["done"]) == ["t1", "t2"] and env["data"]["skipped"] == [], env
    assert env["message"] == "1 song downloads again and 1 gets the better version already waiting for it, at your next sync."
    assert not any(tracks(lib)[k].get("file_gone") for k in ("t4", "t5", "t6", "t7"))


def test_download_again_all_with_nothing_left_is_done_and_starts_no_job(lib, capsys):
    run_json(["missing", "download", "--all"], capsys)
    code, env = run_json(["missing", "download", "--all"], capsys)
    assert (code, env["outcome"], env["job"]) == (OK, "ok", None), env
    assert env["message"] == TO_DO_WORDS + " Download again." and env["data"]["results"] == []
    # its dry run is done too ("ok", as `upgrade apply --all --dry-run` and the aiff commands' are), in the dry run's own shape
    code, env = run_json(["missing", "download", "--all", "--dry-run"], capsys)
    assert (code, env["outcome"], env["job"]) == (OK, "ok", None), env
    assert env["message"] == TO_DO_WORDS + " Download again."
    real = run_json(["missing", "download", "t1", "--dry-run"], capsys)[1]["data"]
    assert list(env["data"]) == list(real)  # the keys of a dry run with songs
    assert (env["data"]["action"], env["data"]["items"], env["data"]["n"], env["data"]["skipped"]) == ("download_again", [], 0, 0)
    assert env["data"]["words"] == env["message"]
    code, env = run_json(["missing", "dont-want", "--all", "--dry-run"], capsys)  # t4, t5, t6: t1 and t2 left the group
    assert code == OK and env["data"]["n"] == 3


def test_download_again_dry_run_says_per_song_what_would_happen_and_changes_nothing(lib, capsys):
    before, state = tree(lib), tracks(lib)
    code, env = run_json(["missing", "download", "--all", "--dry-run"], capsys)
    assert code == OK and env["outcome"] == "ok" and env["job"] is None, env
    assert env["data"]["action"] == "download_again" and (env["data"]["n"], env["data"]["skipped"]) == (2, 0)
    assert sorted(i["track_id"] for i in env["data"]["items"]) == ["t1", "t2"]
    assert {i["track_id"]: i["upgrade_waiting"] for i in env["data"]["items"]} == {"t1": False, "t2": True}
    assert env["data"]["items"][0]["track_id"] == next(  # the order the group shows them in
        i["track_id"] for i in group(run_json(["missing", "list"], capsys)[1])["items"] if i["track_id"] in ("t1", "t2"))
    assert True and env["message"] == env["data"]["words"]
    assert tree(lib) == before and tracks(lib) == state


def test_a_song_that_gets_the_other_action_is_skipped_and_the_run_is_partial(lib, capsys):
    code, env = run_json(["missing", "download", "t1", "t7", "t4"], capsys)
    assert code == PARTIAL and env["outcome"] == "partial", env
    assert env["data"]["done"] == ["t1"] and env["data"]["skipped"] == ["t7", "t4"]
    rows = {r["track_id"]: r for r in env["data"]["results"]}
    assert (rows["t7"]["reason"], rows["t7"]["words"]) == ("not_missing", "Its file is back.")
    assert rows["t4"]["reason"] == "wrong_action" and rows["t4"]["words"] == "This song gets Don't want it instead."
    assert not tracks(lib)["t4"].get("file_gone")


def jobs_folder(paths):
    return paths.support / "jobs"


def test_every_song_skipped_is_ok_at_once_with_no_job_and_keeps_the_rows(lib, capsys):
    """Issue 51 X-1, the wave A rule (a write that chooses nothing makes no job): the same answer as the job's result would
    have been, with the dry run's words, and no job record."""
    code, env = run_json(["missing", "download", "t7"], capsys)
    assert (code, env["outcome"], env["job"]) == (OK, "ok", None), env
    assert env["message"] == "Its file is back."  # the reason all the songs share, not the count line
    assert env["data"]["done"] == [] and env["data"]["skipped"] == ["t7"] and env["data"]["recovered"] == []
    assert env["data"]["action"] == "download_again" and env["data"]["words"] == "Nothing to do: 1 song is skipped."
    assert env["data"]["n_skipped"] == 1
    [row] = env["data"]["results"]
    assert row["name"] == f"{tracks(lib)['t7']['artist']} – {tracks(lib)['t7']['title']}"
    assert (row["track_id"], row["state"], row["reason"], row["words"]) == ("t7", "skipped", "not_missing",
                                                                          "Its file is back.")
    code, out, err = run(["missing", "download", "t7"], capsys)
    assert code == OK and "Its file is back." in out + err
    assert not jobs_folder(lib).exists() and not tracks(lib)["t7"].get("file_gone")


def test_every_song_skipped_of_dont_want_is_the_same_with_or_without_yes_and_asks_nothing(lib, capsys):
    before, state = tree(lib), tracks(lib)
    st = load_state(lib)
    st["tracks"]["t5"]["rekordbox_check"] = {"batch": 1, "reason": "swap"}
    write_state(lib, st)
    state = tracks(lib)
    for extra in ([], ["--yes"], ["--yes"]):
        code, env = run_json(["missing", "dont-want", "t5", "t7", *extra], capsys)
        assert (code, env["outcome"], env["job"]) == (OK, "ok", None), env
        assert env["message"] == "Nothing to forget: 2 songs are skipped."
        assert [(r["track_id"], r["state"], r["reason"]) for r in env["data"]["results"]] == [
            ("t5", "skipped", "check_open"), ("t7", "skipped", "not_missing")]
        assert env["data"]["done"] == [] and env["data"]["skipped"] == ["t5", "t7"]
    assert not jobs_folder(lib).exists() and tree(lib) == before and tracks(lib) == state
    code, env = run_json(["missing", "dont-want", "t5", "t7", "t4", "--yes"], capsys)   # one song runs: the job, as before
    assert code == PARTIAL and env["outcome"] == "partial" and env["job"] and env["data"]["done"] == ["t4"], env
    code, env = run_json(["missing", "dont-want", "t5", "t7", "--dry-run"], capsys)     # the dry run is its own answer
    assert (code, env["outcome"], env["job"], env["data"]["n"], env["data"]["skipped"]) == (OK, "ok", None, 0, 2)


def test_download_again_without_songs_is_a_usage_error(lib, capsys):
    code, env = run_json(["missing", "download"], capsys)
    assert code == BAD_ARGS and env["outcome"] == "bad_args"


def test_the_text_page_of_a_download_says_the_line_and_each_songs_words(lib, capsys):
    code, out, err = run(["missing", "download", "t1", "t2"], capsys)
    assert code == OK
    assert out.startswith("1 song downloads again and 1 gets the better version already waiting for it, at your next sync.")
    assert "Downloads again at your next sync" in out and "Gets the better version already waiting" in out


# --- missing dont-want ---

def test_dont_want_without_yes_is_refused_with_the_question_and_the_preview_and_forgets_nothing(lib, capsys):
    before, state = tree(lib), tracks(lib)
    code, env = run_json(["missing", "dont-want", "t4"], capsys)
    assert code == REFUSED and (env["outcome"], env["reason"]) == ("refused", "needs_yes"), env
    asked = env["data"]["confirm"]  # the window's question, in the command line's words
    assert env["message"] == f"{asked['title']} {asked['body']}" and asked["title"] == "Don't want this song?"
    assert [(i["track_id"], i["will"], i["upgrade_waiting"], i["never"]) for i in env["data"]["items"]] == [
        ("t4", True, True, False)]
    assert env["job"] is None and tree(lib) == before and tracks(lib) == state


@pytest.mark.parametrize("line, next_line", [
    (["missing", "dont-want", "--all"], "missing dont-want {ids} --yes"),
    (["missing", "dont-want", "t4", "t7", "t5", "--json"], "missing dont-want t4 t5 --yes"),   # t7's file is there
    (["missing", "dont-want", "t4"], "missing dont-want t4 --yes"),
])
def test_the_line_after_the_question_names_exactly_the_songs_the_question_was_about(lib, capsys, line, next_line):
    """Phase 6, F3a-1: a `--yes` run later selects again, so the line the refusal hands out names the dry run's songs."""
    code, env = run_json(line, capsys)
    assert code == REFUSED and env["reason"] == "needs_yes", env
    assert env["next"][0]["run"].removeprefix(follow.command_path() + " ") == next_line.format(ids=" ".join(env["data"]["ids"]))


def test_dont_want_with_yes_forgets_the_song_and_its_parked_download_only(lib, capsys):
    before = tree(lib)
    code, env = run_json(["missing", "dont-want", "t4", "t5", "--yes"], capsys)
    assert code == OK and env["outcome"] == "ok" and env["data"]["done"] == ["t4", "t5"], env
    assert env["message"] == "Forgot 2 songs."
    assert "t4" not in tracks(lib) and "t5" not in tracks(lib) and "t1" in tracks(lib)
    assert [p for p in before if p not in tree(lib)] == [PARKED_OLD]  # no music file: it was missing


def test_dont_want_for_a_playlist_song_puts_it_on_never_download(lib, capsys):
    code, env = run_json(["missing", "dont-want", "t1", "--yes"], capsys)
    assert code == OK and env["data"]["done"] == ["t1"], env
    assert env["message"] == "Forgot 1 song; 1 of them is never downloaded again."
    assert "t1" not in tracks(lib) and set(load_state(lib)["never"]) == {"t1"}
    code, env = run_json(["track", "download", "t1"], capsys)         # the way back, as the confirm says
    assert code == OK, env
    assert "t1" not in load_state(lib)["never"]


def test_dont_want_all_acts_on_every_song_of_the_group_that_can_run_it(lib, capsys):
    code, env = run_json(["missing", "dont-want", "--all", "--yes"], capsys)
    assert code == OK and sorted(env["data"]["done"]) == ["t1", "t2", "t4", "t5", "t6"], env
    assert env["message"] == "Forgot 5 songs; 2 of them are never downloaded again."
    assert DECOY in tree(lib)  # a parked record that names the user's own file leaves that file alone
    assert "t7" in tracks(lib) and set(load_state(lib)["never"]) == {"t1", "t2"}
    code, env = run_json(["missing", "dont-want", "--all", "--yes"], capsys)
    assert (code, env["outcome"], env["job"]) == (OK, "ok", None) and env["message"] == TO_DO_WORDS + " Don't want it."
    code, env = run_json(["missing", "dont-want", "--all", "--dry-run"], capsys)  # and its dry run, nothing left
    assert (code, env["outcome"], env["data"]["n"], env["data"]["items"]) == (OK, "ok", 0, [])
    assert env["message"] == TO_DO_WORDS + " Don't want it."


def test_dont_want_dry_run_needs_no_yes_and_changes_nothing(lib, capsys):
    before, state = tree(lib), tracks(lib)
    code, env = run_json(["missing", "dont-want", "--all", "--dry-run"], capsys)
    assert code == OK and env["data"]["action"] == "dont_want" and env["data"]["n"] == 5, env
    assert env["message"] == "Forgets 5 songs; 2 of them are never downloaded again.", env
    assert tree(lib) == before and tracks(lib) == state


def test_missing_remove_is_gone_and_says_what_to_say_instead(lib, capsys):
    code, out, err = run(["missing", "remove", "t4", "--yes"], capsys)
    assert code == BAD_ARGS and "missing dont-want" in out + err
    assert "t4" in tracks(lib)


# --- the catalogue ---

def test_help_json_lists_the_three_commands_with_their_flags(lib, capsys):
    code, env = run_json(["help"], capsys)
    assert code == OK
    text = str(env["data"])
    for command in ("missing list", "missing download", "missing dont-want"):
        assert command in text
    assert "missing remove" not in text
    code, env = run_json(["help", "missing", "dont-want"], capsys)
    assert code == OK and "--yes" in str(env["data"]) and "--all" in str(env["data"]) and "--dry-run" in str(env["data"])


# --- the text pages ---

def test_golden_the_pages_of_a_download_again_and_a_dont_want(lib, capsys, tmp_path):
    from test_cli_golden import WRITES, check_golden, golden_run
    code, out, err = golden_run(["missing", "download", "t1", "t2"], tmp_path, capsys)
    assert code == OK and "missing_download" in WRITES
    check_golden("missing_download", out)
    code, out, err = golden_run(["missing", "dont-want", "t1", "t4", "t5", "--yes"], tmp_path, capsys)
    assert code == OK and "missing_dont_want" in WRITES
    check_golden("missing_dont_want", out)


def test_track_show_words_a_missing_song_in_the_engines_lines_not_raw_keys(lib, capsys):
    code, out, err = run(["track", "show", "t2"], capsys)
    assert code == OK
    assert "\nMissing\n" in out and "Missing since 12 Nov. It was in Hard_Bounce." in out
    assert "Gets the better version already waiting for it" in out and "download_again" not in out
    missing = out.split("\nMissing\n")[1].split("\n\n")[0]
    assert re.search(r"(?m)^Action +Download again$", missing) and re.search(r"(?m)^In To-do +yes$", out)   # FC: as the window
    assert "Or don't want it  Forgotten, and never downloaded again" in missing
    assert "File state" not in out  # the Missing section says why the file isn't there
    code, out, _ = run(["track", "show", "t7"], capsys)  # a song whose file is there and waits for nothing
    assert code == OK and not any(f"\n{h}\n" in out for h in ("Missing", "Waiting for you", "More"))
    code, out, _ = run(["track", "show", "t2", "--verbose"], capsys)  # `--verbose` adds the raw keys beside the words
    assert "download_again" in out and "Missing since 12 Nov." in out


def test_the_second_column_says_why_not_when_dont_want_is_held_back_and_what_it_does_when_it_can_run(lib, capsys):
    """A2-2: a song whose Don't want it is held back (an open rekordbox check) must not read as if it could run."""
    code, out, _ = run(["missing", "list"], capsys)
    row_of = lambda text, key: next(line for line in text.splitlines() if line.startswith(key + " "))  # noqa: E731
    assert "Forgotten, and never downloaded again" in row_of(out, "t1")
    st = load_state(lib)
    st["tracks"]["t1"]["rekordbox_check"] = {"batch": 1, "reason": "swap"}
    write_state(lib, st)
    code, out, _ = run(["missing", "list"], capsys)
    assert "Downloads again at your next sync" in row_of(out, "t1")             # Download again still runs
    assert "Forgotten, and never downloaded again" not in row_of(out, "t1")
    assert "Its rekordbox check is still open: finish it first." in row_of(out, "t1")
    assert "Forgotten, and never downloaded again" in row_of(out, "t2")        # t2 has no check: unchanged


def test_a_song_held_back_shows_why_and_is_left_out_of_all(lib, capsys):
    st = load_state(lib)
    st["tracks"]["t1"]["rekordbox_check"] = {"batch": 1, "reason": "swap"}
    st["tracks"]["t5"]["rekordbox_check"] = {"batch": 1, "reason": "swap"}
    write_state(lib, st)
    code, out, _ = run(["missing", "list"], capsys)
    assert code == OK and "Held back" in out and "Its rekordbox check is still open: finish it first." in out
    code, env = run_json(["missing", "dont-want", "--all", "--yes"], capsys)
    assert code == OK and sorted(env["data"]["done"]) == ["t2", "t4", "t6"], env   # a check is open for t1 and t5
    code, env = run_json(["missing", "dont-want", "t5", "--yes"], capsys)
    assert (code, env["outcome"]) == (OK, "ok") and env["data"]["results"][0]["reason"] == "check_open"
    code, env = run_json(["missing", "download", "t1"], capsys)                  # Download again is not held back by it
    assert code == OK and env["data"]["done"] == ["t1"]


def test_a_song_on_never_download_is_let_go_not_downloaded(lib, capsys):
    st = load_state(lib)
    st["never"] = {"t1": {}}
    write_state(lib, st)
    code, env = run_json(["missing", "download", "t1"], capsys)
    assert (code, env["outcome"]) == (OK, "ok") and env["data"]["results"][0]["reason"] == "wrong_action", env
    code, env = run_json(["missing", "dont-want", "t1", "--yes"], capsys)
    assert code == OK and env["data"]["done"] == ["t1"], env


def test_history_offers_an_undo_of_a_switch_only_where_its_command_can_run(lib, capsys):
    """Issue 61: `track never` is refused for a song with nothing to leave out, `track hide` skips a song the library
    has no record of: neither is offered as an undo."""
    def line(track, operation):
        return json.dumps({"time": "2026-11-12T10:00:00", "track_id": track, "artist": "A", "title": "T",
                           "operation": operation, "result": "done", "message": ""})

    # t2 waits as missing with a better version parked, zz1 is a forgotten song no playlist has, t7 has its file
    lib.operations_log.parent.mkdir(parents=True, exist_ok=True)
    lib.operations_log.write_text("\n".join([*(line(k, "download allowed") for k in ("t2", "zz1", "t7")),
                                              line("zz1", "unhide")]) + "\n")
    _, env = run_json(["history"], capsys)
    undo = {(e["track_id"], e["text"].split(": ")[1]): (e["undo"], e["cant_text"]) for e in env["data"]["entries"]
            if e["kind"] == "operation"}
    assert undo == {
        ("t2", words.OPERATION_WORDS["download allowed"]): (None, words.NOT_IN_PLAN),
        ("zz1", words.OPERATION_WORDS["download allowed"]): (None, words.NOT_IN_PLAN),
        ("t7", words.OPERATION_WORDS["download allowed"]): ("track never t7", None),
        ("zz1", words.OPERATION_WORDS["unhide"]): (None, words.SONG_GONE)}
    # the same rule that refuses the command
    code, env = run_json(["track", "never", "t2"], capsys)
    assert (env["outcome"], env["message"]) == ("refused", words.NOT_IN_PLAN)
    assert run_json(["track", "never", "t7"], capsys)[1]["outcome"] == "ok"
