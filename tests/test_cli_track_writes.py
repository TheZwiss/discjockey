"""Issue 39 V4.6a: `track hide|unhide|never|download`, `version add-file` and `version reject` through the command line, end to
end. A job's worker runs in this process (`test_cli_upgrade.inline_workers`), with the audio check faked (the bought file is
not real audio). The library is the hub fixture's (`hub_helpers.music_root`): t1 lossless, t2 lossy with its file, t3 with no
file, and a stored read that makes t4 and t5 planned downloads. The engine's own rules (the lists, the already-so rule, the
pre-job checks, the dry runs' words) are pinned by tests/test_hub_api_write.py; this file pins the words of the line. The
text pages are `tests/cli_golden/{track_hide,track_never,version_add_file_dry_run,version_add_file,version_reject_dry_run,
version_reject}.txt`."""
from __future__ import annotations

import json
import re
import shlex

import pytest
from hub_helpers import LOSSY, PARKED, choose_music, music_root
from test_cli_upgrade import inline_workers, run, run_json  # noqa: F401 - fixtures

from discjockey import library, models
from discjockey import words as engine_words
from discjockey.cli import bind, parser
from discjockey.hub import api as api_module, catalog, ids

OK, BAD_ARGS, PARTIAL, REFUSED = 0, 2, 6, 7
STALE = "0000000000"
BOUGHT = "Downloads/Get Naughty (Extended).wav"  # from the folder the test runs in (`tmp_path`)
SCRUB = ((r"plan:[0-9a-f]{12}", "plan:<id>"),)
NEW = {("track", "hide"), ("track", "unhide"), ("track", "never"), ("track", "download"), ("version", "add-file"),
       ("version", "reject")}


@pytest.fixture
def lib(tmp_path, monkeypatch, inline_workers):  # noqa: F811
    from test_cli_golden import with_read
    monkeypatch.setattr(ids, "SPOTIFY_ID", re.compile(r"[A-Za-z0-9]{2,22}"))  # t1, t2... pass as song keys
    paths = music_root(tmp_path)
    choose_music(paths.root, monkeypatch)
    with_read(paths, monkeypatch)  # t4 and t5 are planned downloads
    headless = bind.headless  # the worker's api (`inline_workers` wrapped it): its audio check reads the fake file as PCM

    def faked(resolved, **kw):
        api = headless(resolved, **kw)
        api._svc.analyze = lambda p: ("pcm_s16le", None)
        return api

    monkeypatch.setattr(bind, "headless", faked)
    (tmp_path / "Downloads").mkdir()
    (tmp_path / BOUGHT).write_bytes(b"RIFF bought")
    monkeypatch.chdir(tmp_path)
    return paths


def jobs_of(lib) -> list[str]:
    folder = lib.support / "jobs"
    return sorted(p.name for p in folder.iterdir()) if folder.exists() else []


def operations(lib) -> str:
    log = lib.reports / "operations.jsonl"
    return log.read_text() if log.exists() else ""


def tracks(lib) -> dict:
    return library.load_state(lib)["tracks"]


def rev_of(lib, track_id="t2") -> str:
    return models.rev(tracks(lib)[track_id])


def refused(env, reason=None) -> None:
    assert env["outcome"] == "refused", env
    if reason:
        assert env["reason"] == reason, env


# --- hide and unhide ---

def test_hide_takes_a_path_and_a_key_answers_a_row_each_and_unhide_is_offered_as_the_undo(lib, capsys):
    code, env = run_json(["track", "hide", LOSSY, "t1"], capsys)
    assert (code, env["outcome"]) == (OK, "ok")
    assert [(r["track_id"], r["state"]) for r in env["data"]["results"]] == [("t2", "done"), ("t1", "done")]
    assert env["message"] == engine_words.plural(2, *engine_words.SWITCH_COUNT["hide"])
    assert tracks(lib)["t1"]["hidden"] and tracks(lib)["t2"]["hidden"]
    _, shown = run_json(["todo", "list"], capsys)
    assert "t2" not in json.dumps(shown["data"]["groups"])
    _, history = run_json(["history"], capsys)
    assert {e["undo"] for e in history["data"]["entries"][:2]} == {"track unhide t1", "track unhide t2"}


def test_hiding_what_is_hidden_already_says_so_and_writes_no_line(lib, capsys):
    run_json(["track", "hide", "t1", "t2"], capsys)
    before = operations(lib)
    code, env = run_json(["track", "hide", "t1", "t2"], capsys)
    assert (code, env["outcome"]) == (OK, "ok")
    assert {r["words"] for r in env["data"]["results"]} == {engine_words.SWITCH_ALREADY["hide"]}
    assert operations(lib) == before
    code, env = run_json(["track", "unhide", "t1"], capsys)
    assert code == OK and not tracks(lib)["t1"]["hidden"] and tracks(lib)["t2"]["hidden"]


def test_a_list_from_stdin_hides_too(lib, capsys, monkeypatch):
    import io
    monkeypatch.setattr("sys.stdin", io.StringIO("t1\n"))
    code, env = run_json(["track", "hide", "-"], capsys)
    assert (code, env["outcome"]) == (OK, "ok") and tracks(lib)["t1"]["hidden"]


def test_if_rev_takes_one_song_and_a_stale_one_is_refused_before_any_job(lib, capsys):
    before = jobs_of(lib)
    code, env = run_json(["track", "hide", "t1", "t2", "--if-rev", "0123456789"], capsys)
    assert (code, env["outcome"], env["reason"], env["message"]) == (BAD_ARGS, "bad_args", "usage", engine_words.IF_REV_ONE)
    code, env = run_json(["track", "hide", "t2", "--if-rev", STALE], capsys)
    assert (code, env["outcome"], env["reason"]) == (REFUSED, "refused", "rev_changed") and env["data"]["rev"] == rev_of(lib)
    assert jobs_of(lib) == before and not tracks(lib)["t2"].get("hidden")
    code, env = run_json(["track", "hide", "t2", "--if-rev", rev_of(lib)], capsys)
    assert code == OK and tracks(lib)["t2"]["hidden"]


# --- never download and its undo ---

def test_track_show_offers_allow_downloads_for_a_song_with_a_file_on_never_download(lib, capsys):
    state = library.load_state(lib)
    state["never"] = {"t2": {"artist": "Armin Hermann", "title": "Get Naughty", "folder": "Hard_Bounce",
                             "at": "2026-10-18"}}
    library.save_state(lib, state)
    code, page, _ = run(["track", "show", "t2"], capsys)
    assert code == OK and re.search(rf"^{engine_words.ALLOW_DOWNLOADS} +track download t2$", page, re.M), page
    code, env = run_json(["track", "download", "t2"], capsys)
    assert (code, env["outcome"]) == (OK, "ok") and library.load_state(lib)["never"] == {}
    _, page, _ = run(["track", "show", "t2"], capsys)
    assert engine_words.ALLOW_DOWNLOADS not in page


def test_never_download_takes_a_song_of_the_plan_and_download_is_offered_as_the_undo(lib, capsys):
    code, env = run_json(["track", "never", "t4", "t5"], capsys)
    assert (code, env["outcome"]) == (OK, "ok")
    assert [(r["track_id"], r["words"]) for r in env["data"]["results"]] == [
        ("t4", engine_words.SWITCH_DONE["never"]), ("t5", engine_words.SWITCH_DONE["never"])]
    # the one line says where the window takes it back; the command line's next is its own way
    assert "Never download on the Sync page" in env["message"]
    (back,) = env["next"]
    assert back["run"].endswith("track download t4 t5") and back["why"] == engine_words.NEVER_BACK_WHY
    _, plan = run_json(["sync", "plan"], capsys)
    assert {"t4", "t5"} <= {row["track_id"] for row in plan["data"]["never"]}, plan["data"]["never"]
    assert library.load_state(lib)["never"].keys() == {"t4", "t5"}
    _, history = run_json(["history"], capsys)
    assert "track download t5" in {e["undo"] for e in history["data"]["entries"][:2]}
    code, env = run_json(["track", "download", "t5", "t4"], capsys)
    assert (code, env["outcome"]) == (OK, "ok") and library.load_state(lib)["never"] == {}
    assert env["next"] == []


def test_a_song_the_plan_lacks_is_skipped_and_all_skipped_is_refused_before_a_job(lib, capsys):
    code, env = run_json(["track", "never", "t4", "t3"], capsys)
    assert (code, env["outcome"]) == (PARTIAL, "partial")
    assert {r["track_id"]: (r["state"], r["reason"]) for r in env["data"]["results"]} == {
        "t4": ("done", None), "t3": ("skipped", "changed")}
    before = jobs_of(lib)
    code, env = run_json(["track", "never", "t3"], capsys)
    assert (code, env["outcome"], env["message"]) == (REFUSED, "refused", engine_words.NOT_IN_PLAN)
    assert jobs_of(lib) == before


def test_a_song_with_its_file_goes_on_never_download_and_history_undoes_both_ways(lib, capsys):
    code, env = run_json(["track", "never", "t1"], capsys)
    assert (code, env["outcome"]) == (OK, "ok")
    assert env["message"] == engine_words.plural(1, *engine_words.NEVER_KEPT_COUNT)
    assert engine_words.ALLOW_DOWNLOADS in env["message"]
    assert env["next"][0]["run"].endswith("track download t1")
    _, plan = run_json(["sync", "plan"], capsys)
    assert plan["data"]["never"] == []
    _, shown = run_json(["track", "show", "t1"], capsys)
    actions = {a["id"]: a for a in shown["data"]["track"]["actions"]}
    assert actions["never_download"]["command"] == "track download t1"
    assert actions["reject_current"]["blocked_text"] == engine_words.REJECT_NEVER
    for undo in ("track download t1", "track never t1", "track download t1"):
        _, history = run_json(["history"], capsys)
        assert history["data"]["entries"][0]["undo"] == undo
        code, env = run_json(undo.split(), capsys)
        assert (code, env["outcome"]) == (OK, "ok"), env
    assert library.load_state(lib)["never"] == {}


def test_a_key_that_is_neither_a_record_nor_in_the_plan_says_so(lib, capsys):
    code, env = run_json(["track", "never", "zz9zz"], capsys)
    assert (code, env["outcome"], env["reason"]) == (BAD_ARGS, "bad_args", "unknown_id")
    assert env["message"] == engine_words.NO_PLAN_SONG.format(key="zz9zz")


# --- version add-file ---

def test_add_file_dry_run_says_where_it_goes_and_changes_nothing(lib, capsys, tmp_path):
    before, log = jobs_of(lib), operations(lib)
    code, env = run_json(["version", "add-file", LOSSY, BOUGHT, "--dry-run"], capsys)
    assert (code, env["outcome"]) == (OK, "ok")
    data = env["data"]
    assert data["file"] == str(tmp_path / BOUGHT) and data["current"] == LOSSY and data["rev"] == rev_of(lib)
    assert data["to"] == "Library/Hard_Bounce/Armin Hermann - Get Naughty.wav" and not data["to_aiff"]
    assert env["message"] == data["words"] and "plan_id" not in data
    assert jobs_of(lib) == before and operations(lib) == log and not (lib.root / data["to"]).exists()


def test_add_file_with_the_dry_runs_rev_copies_the_file_and_keeps_the_original(lib, capsys, tmp_path):
    _, dry = run_json(["version", "add-file", LOSSY, BOUGHT, "--dry-run"], capsys)
    code, env = run_json(["version", "add-file", LOSSY, BOUGHT, "--if-rev", dry["data"]["rev"]], capsys)
    assert (code, env["outcome"]) == (OK, "ok")
    assert env["message"] == engine_words.BOUGHT_ADDED.format(path=dry["data"]["to"])
    assert (lib.root / dry["data"]["to"]).is_file() and (tmp_path / BOUGHT).read_bytes() == b"RIFF bought"
    assert not (lib.root / LOSSY).exists()  # the old file went to Superseded/
    assert tracks(lib)["t2"]["path"] == dry["data"]["to"]


def test_add_file_refuses_what_the_engine_refuses_before_any_job(lib, capsys, tmp_path):
    before = jobs_of(lib)
    code, env = run_json(["version", "add-file", "t1", BOUGHT], capsys)
    assert (code, env["outcome"]) == (REFUSED, "refused") and "lossless already" in env["message"]
    code, env = run_json(["version", "add-file", "t2", "Downloads/none.wav"], capsys)
    assert (code, env["outcome"]) == (REFUSED, "refused")
    assert env["message"] == api_module.NO_FILE.format(path=str(tmp_path / "Downloads" / "none.wav"))
    code, env = run_json(["version", "add-file", "t2", BOUGHT, "--if-rev", STALE], capsys)
    assert (code, env["outcome"], env["reason"]) == (REFUSED, "refused", "rev_changed")
    code, env = run_json(["version", "add-file", "t2", BOUGHT, "--if-rev", STALE, "--dry-run"], capsys)
    assert (code, env["outcome"], env["reason"], env["message"]) == (
        BAD_ARGS, "bad_args", "conflicting_flags", parser.IF_REV_ON_DRY_RUN)
    assert jobs_of(lib) == before


# --- version reject ---

def test_reject_dry_run_names_where_the_file_goes_and_without_yes_it_is_the_question(lib, capsys):
    before, log = jobs_of(lib), operations(lib)
    code, env = run_json(["version", "reject", LOSSY, "--dry-run"], capsys)
    assert (code, env["outcome"]) == (OK, "ok")
    to = env["data"]["to"]
    assert to.startswith("Superseded/") and env["message"] == engine_words.REJECT_DRY.format(to=to)
    code, env = run_json(["version", "reject", LOSSY], capsys)
    assert (code, env["outcome"], env["reason"]) == (REFUSED, "refused", "needs_yes")
    asked = env["data"]["confirm"]
    assert env["message"] == f"{asked['title']} {asked['body']}" and env["data"]["to"] == to
    assert jobs_of(lib) == before and operations(lib) == log and (lib.root / LOSSY).is_file()


def test_reject_with_yes_moves_the_file_where_the_dry_run_said(lib, capsys):
    _, dry = run_json(["version", "reject", LOSSY, "--dry-run"], capsys)
    code, env = run_json(["version", "reject", LOSSY, "--if-rev", dry["data"]["rev"], "--yes"], capsys)
    assert (code, env["outcome"]) == (OK, "ok")
    assert env["message"] == engine_words.REJECTED.format(path=dry["data"]["to"])
    assert (lib.root / dry["data"]["to"]).is_file() and not (lib.root / LOSSY).exists()
    assert tracks(lib)["t2"]["status"] == "missing"


def test_reject_refuses_a_song_that_is_in_no_playlist(lib, capsys):
    state = library.load_state(lib)
    state["tracks"]["t2"]["in_playlists"] = False  # no sync would search for another version of it
    library.save_state(lib, state)
    lib.playlists_file.write_text("")  # ... and no playlist lists it any more
    before, log = jobs_of(lib), operations(lib)
    for line in (["version", "reject", "t2", "--dry-run"], ["version", "reject", "t2"],
                 ["version", "reject", "t2", "--yes"]):
        code, env = run_json(line, capsys)
        assert (code, env["outcome"], env["message"]) == (REFUSED, "refused", engine_words.REJECT_NO_PLAYLIST), line
    assert jobs_of(lib) == before and operations(lib) == log and (lib.root / LOSSY).is_file()


def test_reject_asks_the_question_that_names_the_version_that_would_go(lib, capsys):
    state = library.load_state(lib)
    state["tracks"]["t2"]["upgrade"] = {"file": PARKED, "source": "qobuz", "source_id": "q2", "source_format": "flac",
                                        "found": "2026-10-18"}
    library.save_state(lib, state)
    _, dry = run_json(["version", "reject", LOSSY, "--dry-run"], capsys)
    question = dry["data"]["confirm"]
    assert engine_words.DRY_PARKED.format(parked=PARKED) in question["body"]
    code, env = run_json(["version", "reject", LOSSY], capsys)
    assert (env["reason"], env["message"]) == ("needs_yes", f"{question['title']} {question['body']}")


def test_reject_refuses_before_any_job_and_a_dry_run_takes_no_if_rev(lib, capsys):
    before = jobs_of(lib)
    code, env = run_json(["version", "reject", "t3", "--yes"], capsys)
    assert (code, env["outcome"]) == (REFUSED, "refused") and env["message"] == "There is no file for this track yet."
    code, env = run_json(["version", "reject", "t2", "--if-rev", STALE, "--yes"], capsys)
    assert (code, env["outcome"], env["reason"]) == (REFUSED, "refused", "rev_changed")
    code, env = run_json(["version", "reject", "t2", "--if-rev", STALE, "--dry-run"], capsys)
    assert (code, env["outcome"], env["reason"], env["message"]) == (
        BAD_ARGS, "bad_args", "conflicting_flags", parser.IF_REV_ON_DRY_RUN)
    assert jobs_of(lib) == before and (lib.root / LOSSY).is_file()


# --- the catalogue's rows ---

def test_the_new_commands_are_built_and_their_examples_are_made_for_this_fixture(lib):
    rows = [e for e in parser.built() if e.command in NEW]
    assert {e.command for e in rows} == NEW and all(e.example for e in rows)
    for e in rows:
        assert parser.parse(shlex.split(e.example)).command == e.command


@pytest.mark.parametrize("command", sorted(NEW))
def test_every_example_runs_on_this_fixture(lib, capsys, command):
    for e in (e for e in parser.built() if e.command == command):
        code, env = run_json(shlex.split(e.example), capsys)
        want = REFUSED if command == ("version", "reject") and "--dry-run" not in e.example else OK
        assert (code, env["outcome"]) == (want, "refused" if want == REFUSED else "ok"), (e.example, env)


# --- the text pages ---

def test_golden_the_pages_of_the_switches(lib, tmp_path, capsys):
    from test_cli_golden import WRITES, check_golden, golden_page
    assert {"track_hide", "track_never"} <= set(WRITES)
    for name, line in (("track_hide", ["track", "hide", LOSSY, "t1"]), ("track_never", ["track", "never", "t4", "t1", "t3"])):
        code, page, _, _ = golden_page(line, tmp_path, capsys, also=SCRUB)
        assert code in (OK, PARTIAL)
        check_golden(name, page)


def test_golden_the_pages_of_the_dry_runs_and_of_the_two_writes(lib, tmp_path, capsys):
    from test_cli_golden import WRITES, check_golden, golden_page
    assert {"version_add_file_dry_run", "version_add_file", "version_reject_dry_run", "version_reject"} <= set(WRITES)
    _, dry = run_json(["version", "add-file", LOSSY, BOUGHT, "--dry-run"], capsys)
    rev = dry["data"]["rev"]  # the page of the real run must not hold a rev that moves: it is the record's, fixed by the fixture
    for name, line, want in (
            ("version_add_file_dry_run", ["version", "add-file", LOSSY, BOUGHT, "--dry-run"], OK),
            ("version_reject_dry_run", ["version", "reject", LOSSY, "--dry-run"], OK),
            ("version_add_file", ["version", "add-file", LOSSY, BOUGHT, "--if-rev", rev], OK)):
        code, page, _, _ = golden_page(line, tmp_path, capsys, also=SCRUB)
        assert code == want
        check_golden(name, page)
    state = library.load_state(lib)  # the add moved t2 on: the reject is of the file the add put there
    code, page, _, _ = golden_page(["version", "reject", state["tracks"]["t2"]["path"], "--yes"], tmp_path, capsys, also=SCRUB)
    assert code == OK
    check_golden("version_reject", page)
