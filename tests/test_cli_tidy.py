"""Issue 39 V4.4: `tidy run`, `batch undo moves:<n>` and `import run` through the command line, end to end, and the paging of
a dry run's list. A job's worker runs in this process (`test_cli_upgrade.inline_workers`). The library is the hub
fixture's (`hub_helpers.make_root`: Hard_Bounce and Powertrance, the playlists read stored) with files placed in a
folder the playlist order does not put them in (`test_hub_api_tidy.place_elsewhere`). The engine's own rules (the ways,
the plan's binding, `in_place`) are pinned by tests/test_hub_api_tidy.py; this file pins the words of the line. The text
pages are `tests/cli_golden/{tidy_run,batch_undo_moves,import_run}.txt`."""
from __future__ import annotations

import io
import json
import shlex
from datetime import datetime

import pytest
from hub_helpers import ID1, TRACKS, choose_music, entry, fake_import, import_folder, make_root, music_root, store_sync_read, write
from test_cli_batches import with_batches
from test_cli_golden import WRITES, check_golden, golden_page, with_read
from test_cli_upgrade import inline_workers, run, run_json  # noqa: F401 - fixtures
from test_hub_api_tidy import make_yours, place_elsewhere

import discjockey.cli as cli
from discjockey import db, library, words
from discjockey.cli import parser
from discjockey.hub import catalog, plan_store
from discjockey.models import PlannedMove

OK, BAD_ARGS, REFUSED, PARTIAL = 0, 2, 7, 6
SCRUB = ((r"plan:[0-9a-f]{12}", "plan:<id>"),)
GET_NAUGHTY = "Library/Elsewhere/Armin Hermann - Get Naughty.aiff"  # t2 after `place_elsewhere`
GIMME = "Library/Elsewhere/Vatoz Locoz - Gimme Gimme.aiff"  # t1


@pytest.fixture
def lib(tmp_path, monkeypatch, inline_workers):
    paths = make_root(tmp_path)
    choose_music(tmp_path, monkeypatch)
    with_read(paths, monkeypatch)
    return paths


def typed(line: dict) -> list[str]:
    """A `next` line as a person types it after the program's path."""
    return shlex.split(line["run"])[1:]


def line_of(env: dict, *start: str) -> list[str]:
    found = [typed(n) for n in env["next"] if typed(n)[:len(start)] == list(start)]
    assert found, env["next"]
    return found[0]


def plan_of(lib, plan_id: str) -> plan_store.Plan:
    return plan_store.load(lib.support, plan_id, str(lib.root))


def where(lib) -> dict[str, bool]:
    """Which of the two files stand in `Library/Elsewhere` (True) and which were moved (False)."""
    return {"t1": (lib.root / GIMME).exists(), "t2": (lib.root / GET_NAUGHTY).exists()}


def jobs_of(lib) -> list[str]:
    folder = lib.support / "jobs"
    return sorted(p.name for p in folder.iterdir()) if folder.exists() else []


def big_move_batch(paths, n: int) -> int:
    """A closed move batch of `n` moves (the typed id `moves:<id>` the dry run of `batch undo` answers)."""
    with db.connect(paths.db_file) as conn:
        moves = [PlannedMove("file", None, f"Song {i}", f"Library/Old/Song {i}.aiff", f"Library/New/Song {i}.aiff", None,
                             "import", "playlist") for i in range(n)]
        batch = db.start_batch(conn, started_by="tidy", about=None, undoes=None, now=datetime(2026, 11, 11, 12, 0, 0), moves=moves)
        for move in db.batch_moves(conn, batch):
            db.finish_move(conn, move.id)  # done: the undo lists a row for each (their files are not there: each says why it cannot go back)
        db.close_batch(conn, batch, datetime(2026, 11, 11, 12, 0, 5))
    return batch


def many_out_of_place(paths, n: int) -> None:
    """`n` more songs of Hard_Bounce, each with a file in `Library/Elsewhere` (so `tidy run --all` has `n` + what was placed)."""
    state = library.load_state(paths)
    for i in range(n):
        rel = f"Library/Elsewhere/Artist {i:03d} - Song {i:03d}.aiff"
        write(paths, rel, f"song {i}".encode())
        state["tracks"][f"m{i}"] = entry(artist=f"Artist {i:03d}", title=f"Song {i:03d}", duration_ms=1000, folder="Hard_Bounce",
                                         path=rel, status="lossless", source="qobuz", source_id=f"q{i}", source_format="flac")
    library.save_state(paths, state)


# --- the guided flow and the ways to name files ---

def test_the_guided_flow_from_a_bare_dry_run_to_a_plan_a_run_and_its_undo(lib, capsys):
    place_elsewhere(lib, "t1", "t2")
    code, env = run_json(["tidy", "run", "--dry-run"], capsys)
    assert code == OK and "plan_id" not in env["data"] and "items" not in env["data"]  # nothing chosen, no plan
    assert not (lib.support / "plans").exists()
    assert {r["key"] for r in env["data"]["rows"]} == {"file:1", "file:2"}
    assert [(n["why"]) for n in env["next"] if typed(n)[:2] == ["tidy", "run"]] == [words.TIDY_ALL_WHY]
    code, env = run_json(line_of(env, "tidy", "run"), capsys)  # the line `next` gave, as typed
    assert code == OK and env["data"]["plan_id"].startswith("plan:")
    plan_id = env["data"]["plan_id"]
    assert [i["key"] for i in env["data"]["items"]] == [r["key"] for r in env["data"]["rows"]]
    assert set(plan_of(lib, plan_id).items) == {"file:1", "file:2"}
    code, env = run_json(["tidy", "run", "--plan", plan_id], capsys)
    assert (code, env["outcome"], env["data"]["moved"]) == (OK, "ok", 2) and not env["data"]["skipped"]
    assert where(lib) == {"t1": False, "t2": False}
    batch = env["data"]["batch_id"]
    assert batch.startswith("moves:") and batch[len("moves:"):].isdigit()  # the id `batch undo` takes, as `aiff:N` is for an upgrade's batch
    assert [typed(n) for n in env["next"]][0] == ["batch", "undo", batch, "--dry-run"]
    assert run_json(["history"], capsys)[1]["data"]["entries"][0]["undo"].startswith(f"batch undo {batch}")
    code, env = run_json(["batch", "undo", batch], capsys)  # without --yes: the window's question and the dry run's data
    assert (code, env["outcome"], env["reason"]) == (REFUSED, "refused", "needs_yes")
    assert env["message"] == catalog.confirm_words(catalog.entry_of("undo_moves", "batch undo")) and env["data"]["moving"] == 2 and len(env["data"]["rows"]) == 2
    assert where(lib) == {"t1": False, "t2": False}
    code, env = run_json(["batch", "undo", batch, "--yes"], capsys)
    assert (code, env["outcome"], env["data"]["moved"]) == (OK, "ok", 2)
    assert env["data"]["batch_id"].startswith("moves:") and env["data"]["batch_id"] != batch  # the undo is a batch of its own
    assert where(lib) == {"t1": True, "t2": True}  # the bytes are back


def test_a_plan_with_named_files_moves_those_only_and_a_plan_file_not_named_is_not_skipped(lib, capsys):
    place_elsewhere(lib, "t1", "t2")
    plan_id = run_json(["tidy", "run", "--all", "--dry-run"], capsys)[1]["data"]["plan_id"]
    code, env = run_json(["tidy", "run", "--plan", plan_id, "file:1"], capsys)
    assert (code, env["data"]["moved"], env["data"]["skipped"]) == (OK, 1, [])
    assert where(lib) == {"t1": False, "t2": True}
    assert "new_since_plan" not in env["data"]


def test_files_are_named_by_id_by_path_and_on_stdin(lib, monkeypatch, capsys):
    place_elsewhere(lib, "t1", "t2")
    code, env = run_json(["tidy", "run", "file:1"], capsys)
    assert (code, env["data"]["moved"]) == (OK, 1) and where(lib) == {"t1": False, "t2": True}
    code, env = run_json(["tidy", "run", GET_NAUGHTY], capsys)  # a path in the music folder
    assert (code, env["data"]["moved"]) == (OK, 1) and where(lib) == {"t1": False, "t2": False}
    run_json(["batch", "undo", env["data"]["batch_id"], "--yes"], capsys)
    assert where(lib)["t2"]
    monkeypatch.setattr("sys.stdin", io.StringIO("file:2\n"))
    code, env = run_json(["tidy", "run", "-"], capsys)
    assert (code, env["data"]["moved"]) == (OK, 1) and where(lib)["t2"] is False


def test_all_moves_the_ticked_files_and_with_yours_the_files_you_put_there_too(lib, capsys):
    place_elsewhere(lib, "t1", "t2")
    make_yours(lib, "t1")  # a file the person put where it is
    code, env = run_json(["tidy", "run", "--dry-run"], capsys)
    assert [typed(n)[:4] for n in env["next"] if typed(n)[:2] == ["tidy", "run"]] == [
        ["tidy", "run", "--all", "--dry-run"], ["tidy", "run", "--all", "--with-yours"]]  # both dry runs
    assert [n["why"] for n in env["next"][:2]] == [words.TIDY_ALL_WHY, words.TIDY_YOURS_WHY]
    code, env = run_json(["tidy", "run", "--all"], capsys)
    assert (code, env["data"]["moved"]) == (OK, 1) and where(lib) == {"t1": True, "t2": False}
    code, env = run_json(["tidy", "run", "--all", "--with-yours"], capsys)
    assert (code, env["data"]["moved"]) == (OK, 1) and where(lib) == {"t1": False, "t2": False}


def test_all_with_nothing_out_of_place_says_so_and_makes_no_batch(lib, capsys):
    code, env = run_json(["tidy", "run", "--all"], capsys)
    assert (code, env["outcome"], env["message"]) == (OK, "ok", words.TIDY_NOTHING) and env["data"]["batch_id"] is None


def test_a_file_in_place_is_skipped_and_no_batch_is_kept(lib, capsys):
    code, env = run_json(["tidy", "run", "file:1"], capsys)  # not out of place: a run of it only skips it
    assert (code, env["outcome"], env["data"]["moved"], env["data"]["batch_id"]) == (PARTIAL, "partial", 0, None)
    assert [(s["reason"], s["label"]) for s in env["data"]["skipped"]] == [("in_place", "Vatoz Locoz - Gimme Gimme")]
    assert not any(n["run"].startswith("batch undo") for n in env["next"])
    assert run_json(["batch", "list"], capsys)[1]["data"]["batches"] == []
    assert run_json(["history"], capsys)[1]["data"]["entries"] == []


def test_a_second_undo_of_a_batch_is_refused_with_no_job_no_batch_and_the_undone_by_of_the_real_undo(lib, capsys):
    place_elsewhere(lib, "t1", "t2")
    code, env = run_json(["tidy", "run", "--all"], capsys)
    batch = env["data"]["batch_id"]
    assert (code, env["data"]["moved"]) == (OK, 2)
    code, env = run_json(["batch", "undo", batch, "--yes"], capsys)
    undo = env["data"]["batch_id"].removeprefix("moves:")  # the number: `UNDONE_ALREADY` says `moves:{id}`
    assert (code, env["data"]["moved"]) == (OK, 2) and where(lib) == {"t1": True, "t2": True}
    jobs = jobs_of(lib)
    said = words.UNDONE_ALREADY.format(id=undo)
    code, env = run_json(["batch", "undo", batch, "--yes"], capsys)
    assert (code, env["outcome"], env["message"]) == (REFUSED, "refused", said) and f"by moves:{undo}." in env["message"]
    assert jobs_of(lib) == jobs  # no job record, no worker
    code, env = run_json(["batch", "undo", batch], capsys)  # without --yes: refused first, never asked to confirm
    assert (code, env["outcome"], env["reason"], env["message"]) == (REFUSED, "refused", "refused", said), env
    assert env["data"] is None and jobs_of(lib) == jobs
    code, env = run_json(["batch", "undo", "moves:999"], capsys)  # a batch that is not there is no question either
    assert (code, env["outcome"]) == (2, "bad_args") and jobs_of(lib) == jobs
    code, env = run_json(["batch", "undo", batch, "--dry-run"], capsys)
    assert (code, env["outcome"], env["message"]) == (OK, "ok", said) and env["data"]["undone_by"] == f"moves:{undo}"
    assert env["data"]["batch_id"] == batch and env["data"]["moving"] == 0 and env["data"]["nothing_left"] is True
    listed = {b["id"]: b for b in run_json(["batch", "list"], capsys)[1]["data"]["batches"]}
    assert sorted(listed) == [batch, f"moves:{undo}"] and listed[batch]["undone_by"] == f"moves:{undo}"
    assert {b["via"] for b in listed.values()} == {"terminal"}  # both were started by a command


# --- the refusals, each before any job ---

@pytest.mark.parametrize("line, code, reason, message", [
    (["tidy", "run"], BAD_ARGS, "usage", words.TIDY_SAY_WHICH),
    (["tidy", "run", "--with-yours"], BAD_ARGS, "conflicting_flags", words.TIDY_YOURS_NEEDS_ALL),
    (["tidy", "run", "file:1", "--all"], BAD_ARGS, "conflicting_flags", words.TIDY_ONE_WAY),
    (["tidy", "run", "--plan", "plan:000000000000", "--dry-run"], BAD_ARGS, "conflicting_flags", parser.PLAN_ON_DRY_RUN),
    (["tidy", "run", "file:1", "--dry-run"], BAD_ARGS, "unknown_id", words.TIDY_NOT_LISTED.format(file="file:1")),  # in place
    (["tidy", "run", "--plan", "plan:000000000000"], BAD_ARGS, "unknown_id", None),
])
def test_a_line_that_says_nothing_clear_is_refused_in_the_commands_words_and_starts_no_job(lib, capsys, line, code, reason, message):
    got, env = run_json(line, capsys)
    assert (got, env["reason"]) == (code, reason), env
    assert message is None or env["message"] == message
    assert jobs_of(lib) == []


def test_a_plan_is_not_chosen_again_by_all_or_with_yours(lib, capsys):
    place_elsewhere(lib, "t1", "t2")
    plan_id = run_json(["tidy", "run", "--all", "--dry-run"], capsys)[1]["data"]["plan_id"]
    for extra in (["--all"], ["--all", "--with-yours"]):
        code, env = run_json(["tidy", "run", "--plan", plan_id, *extra], capsys)
        assert (code, env["reason"], env["message"]) == (BAD_ARGS, "conflicting_flags", words.TIDY_PLAN_CHOSE)
    assert jobs_of(lib) == [] and where(lib) == {"t1": True, "t2": True}


def test_a_plan_of_another_command_is_refused_first_and_a_standing_plan_runs(lib, capsys):
    place_elsewhere(lib, "t1", "t2")
    other = plan_store.save(lib.support, "sync run", str(lib.root), {"x": 1}, {"command": "sync run"})
    code, env = run_json(["tidy", "run", "--plan", other], capsys)
    assert (code, env["reason"]) == (BAD_ARGS, "unknown_id") and jobs_of(lib) == [] and where(lib) == {"t1": True, "t2": True}
    plan_id = run_json(["tidy", "run", "--all", "--dry-run"], capsys)[1]["data"]["plan_id"]
    assert run_json(["tidy", "run", "--plan", plan_id], capsys)[1]["data"]["moved"] == 2


def test_a_plans_file_whose_target_changed_since_is_left_out_and_the_run_is_partial(lib, capsys):
    place_elsewhere(lib, "t1", "t2")
    plan_id = run_json(["tidy", "run", "--all", "--dry-run"], capsys)[1]["data"]["plan_id"]
    state = library.load_state(lib)
    state["tracks"]["t1"]["folder"] = "Powertrance"  # the playlist order puts it elsewhere now
    library.save_state(lib, state)
    code, env = run_json(["tidy", "run", "--plan", plan_id], capsys)
    assert (code, env["outcome"], env["data"]["moved"]) == (PARTIAL, "partial", 1)
    [left] = env["data"]["skipped"]
    assert left["reason"] == "changed" and where(lib) == {"t1": True, "t2": False}


# --- the dry run's list pages in --json ---

def test_a_tidy_dry_run_of_250_files_pages_its_rows_and_its_plan_items_together(lib, capsys):
    many_out_of_place(lib, 250)
    code, env = run_json(["tidy", "run", "--all", "--dry-run", "--limit", "10", "--offset", "5"], capsys)
    assert code == OK and env["page"] == {"list": "rows", "offset": 5, "limit": 10, "total": 250, "next_offset": 15}
    keys = [r["key"] for r in env["data"]["rows"]]
    assert len(keys) == 10 and [i["key"] for i in env["data"]["items"]] == keys
    assert len(plan_of(lib, env["data"]["plan_id"]).items) == 250  # the plan is made from the whole answer
    code, env = run_json(["tidy", "run", "--all", "--dry-run", "--offset", "240"], capsys)
    assert env["page"]["next_offset"] is None and len(env["data"]["rows"]) == 10 == len(env["data"]["items"])
    code, out, _ = run(["tidy", "run", "--all", "--dry-run"], capsys)  # the text page cuts each table itself
    assert code == OK and "200 of 250 shown" in out


def test_the_dry_run_of_an_undo_pages_and_so_does_its_needs_yes_refusal(lib, capsys):
    batch = big_move_batch(lib, 250)
    code, env = run_json(["batch", "undo", f"moves:{batch}", "--dry-run", "--limit", "10"], capsys)
    assert code == OK and env["page"] == {"list": "rows", "offset": 0, "limit": 10, "total": 250, "next_offset": 10}
    assert len(env["data"]["rows"]) == 10 and env["data"]["moving"] == 0 and all(r["skip"] for r in env["data"]["rows"])  # their files are not there
    code, env = run_json(["batch", "undo", f"moves:{batch}", "--limit", "10", "--offset", "245"], capsys)
    assert (code, env["reason"]) == (REFUSED, "needs_yes")
    assert env["page"]["total"] == 250 and len(env["data"]["rows"]) == 5 and env["page"]["next_offset"] is None
    code, out, _ = run(["batch", "undo", f"moves:{batch}", "--dry-run"], capsys)
    assert "200 of 250 shown" in out and "--limit 0" in out
    code, out, _ = run(["batch", "undo", f"moves:{batch}", "--dry-run", "--limit", "0"], capsys)
    assert "250 of 250 shown" in out and "Song 0 " in out


def test_a_playlist_change_that_moves_files_pages_its_tidy_rows_and_its_items_by_key(lib, capsys):
    line = ["playlist", "rename", "Hard_Bounce", "Hard_Bounce_2", "--dry-run", "--json"]
    whole = run_json(line[:-1], capsys)[1]["data"]
    assert len(whole["tidy"]["rows"]) >= 2
    renames = [i for i in whole["items"] if not i["key"].startswith("file:")]
    assert renames  # a folder rename item
    code, env = run_json([*line[:-1], "--limit", "1"], capsys)
    first = whole["tidy"]["rows"][0]["key"]
    assert code == OK and env["page"] == {"list": "tidy.rows", "offset": 0, "limit": 1, "total": len(whole["tidy"]["rows"]),
                                          "next_offset": 1}
    assert [r["key"] for r in env["data"]["tidy"]["rows"]] == [first]
    assert [i["key"] for i in env["data"]["items"]] == [i["key"] for i in renames] + [first]  # the renames ride on page one
    code, env = run_json([*line[:-1], "--limit", "1", "--offset", "1"], capsys)
    assert [i["key"] for i in env["data"]["items"]] == [env["data"]["tidy"]["rows"][0]["key"]]  # no rename item on a later page


def test_call_never_pages_a_dry_run(lib, capsys):
    many_out_of_place(lib, 250)
    code, env = run_json(["call", "tidy_up", "--args", json.dumps({"every": True}), "--dry-run"], capsys)
    assert code == OK and env["page"] is None and len(env["data"]["rows"]) == 250 == len(env["data"]["items"])


def test_help_says_which_list_each_command_pages(capsys):
    for line, pages in ((["tidy", "run"], "rows"), (["batch", "undo"], "rows"), (["playlist", "rename"], "tidy.rows"),
                        (["library", "list"], "rows")):
        code, env = run_json(["help", *line], capsys)
        (row,) = env["data"]["commands"]
        assert row["pages"] == pages and "--limit" in row["flags"] and "--offset" in row["flags"], line
    (row,) = run_json(["help", "batch", "undo"], capsys)[1]["data"]["commands"]
    assert row["methods"] == ["batch_undo", "undo_moves"] and row["needs_yes"]


# --- --limit and --offset page a dry run's list: a real run refuses them ---

@pytest.mark.parametrize("line", (["tidy", "run", "--all", "--limit", "1"], ["tidy", "run", "file:1", "--offset", "1"]))
def test_a_tidy_run_with_a_paging_word_is_refused_and_moves_nothing(lib, capsys, line):
    place_elsewhere(lib, "t1", "t2")
    code, env = run_json(line, capsys)
    assert (code, env["outcome"], env["reason"], env["message"]) == (BAD_ARGS, "bad_args", "usage", parser.PAGING_ON_RUN)
    assert jobs_of(lib) == [] and where(lib) == {"t1": True, "t2": True}


def test_an_undo_of_moves_with_yes_and_a_paging_word_is_refused_and_undoes_nothing(lib, capsys):
    place_elsewhere(lib, "t1", "t2")
    batch = run_json(["tidy", "run", "--all"], capsys)[1]["data"]["batch_id"]
    assert where(lib) == {"t1": False, "t2": False}
    ran = jobs_of(lib)
    code, env = run_json(["batch", "undo", batch, "--yes", "--limit", "5"], capsys)
    assert (code, env["reason"], env["message"]) == (BAD_ARGS, "usage", parser.PAGING_ON_RUN)
    assert jobs_of(lib) == ran and where(lib) == {"t1": False, "t2": False}  # still tidied: no undo job ran


def test_a_paging_word_stays_allowed_where_it_pages_a_list(lib, capsys):
    place_elsewhere(lib, "t1", "t2")
    code, env = run_json(["tidy", "run", "--all", "--dry-run", "--limit", "1"], capsys)
    assert code == OK and env["page"]["limit"] == 1 and jobs_of(lib) == []
    batch = big_move_batch(lib, 3)
    code, env = run_json(["batch", "undo", f"moves:{batch}", "--limit", "1"], capsys)  # the refusal shows the dry run it pages
    assert (code, env["reason"]) == (REFUSED, "needs_yes") and env["page"]["limit"] == 1 and len(env["data"]["rows"]) == 1


# --- import run ---

@pytest.fixture
def music(tmp_path, monkeypatch, inline_workers):
    paths = music_root(tmp_path)
    choose_music(paths.root, monkeypatch)
    fake_import(monkeypatch)
    return paths, import_folder(tmp_path, 3)


def test_import_run_reads_the_new_files_of_the_watched_folders(music, capsys):
    paths, folder = music
    assert run_json(["folder", "add", str(folder)], capsys)[0] == OK
    (folder / "Example Artist - Song 4.aiff").write_bytes(b"audio 4" * 50)
    code, env = run_json(["import", "run"], capsys)
    assert (code, env["outcome"], env["command"]) == (OK, "ok", "import run") and env["job"]
    assert env["message"] and env["data"]["files"] >= 1


def test_golden_the_page_of_an_import_run(music, tmp_path, capsys):
    assert "import_run" in WRITES
    paths, folder = music
    assert run_json(["folder", "add", str(folder)], capsys)[0] == OK
    (folder / "Example Artist - Song 4.aiff").write_bytes(b"audio 4" * 50)
    code, page, _, _ = golden_page(["import", "run"], tmp_path, capsys, also=SCRUB)
    assert code == OK
    check_golden("import_run", page)


def test_import_run_with_no_watched_folder_but_the_library_still_answers_ok(music, capsys):
    code, env = run_json(["import", "run"], capsys)
    assert (code, env["outcome"]) == (OK, "ok")


# --- the text pages ---

def test_golden_the_pages_of_a_tidy_run_and_a_batch_undo_of_moves(lib, tmp_path, capsys):
    assert {"tidy_run", "batch_undo_moves"} <= set(WRITES)
    place_elsewhere(lib, "t1", "t2")
    code, page, _, _ = golden_page(["tidy", "run", "--all", "--dry-run"], tmp_path, capsys, also=SCRUB)
    assert code == OK
    check_golden("tidy_run", page)
    moved = with_batches(lib)[1]
    code, page, _, _ = golden_page(["batch", "undo", f"moves:{moved}", "--dry-run"], tmp_path, capsys, also=SCRUB)
    assert code == OK
    check_golden("batch_undo_moves", page)
