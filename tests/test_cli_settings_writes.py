"""Group V4.8a (issue 39 phase 4, wave B): the settings writes through the command line, on a fixture music folder whose
support folder is the test's own (`DISCJOCKEY_SUPPORT`, never a real one; every `setup music` path is under `tmp_path`):
`limits set`, `limits seen`, `settings set read-liked-music`, `setup music`, `setup skip-import` and `sync scope` by name.
A job's worker runs in this process (`test_cli_upgrade.inline_workers`), on the fixed clock of the hub fixtures
(2026-10-20 21:47), so the pages that word today's date or a time never move. Each settings change is a line of `history`
with the command that undoes it. The pages are `tests/cli_golden/{limits_set,limits_set_dry_run,limits_seen,
settings_set_read_liked_music,setup_music,setup_music_dry_run,setup_skip_import}.txt`; the locks rows are T10's
(`test_cli_locks.DRIVERS`), the dry runs T9's (`test_cli_dryrun.T9`)."""
from __future__ import annotations

import json
import os
import re
import shlex
import threading
from datetime import date, datetime
from pathlib import Path

import pytest

from discjockey import db, library, words
from discjockey.cli import bind, parser
from discjockey.hub import catalog, outcomes, windows
from discjockey.hub.api import LIKED_NEEDS_LOGIN
from discjockey.hub.catalog import NO_SCAN_HINT
from discjockey.library import FOLDER_PROBLEMS, run_lock
from discjockey.settings import Account, Settings, load_settings, save_settings
from hub_helpers import ID1, choose_music, music_root
from test_cli_golden import check_golden, golden_page
from test_cli_tidy import big_move_batch
from test_cli_upgrade import inline_workers, run_json  # noqa: F401 - fixtures

OK, BAD_ARGS, BUSY, REFUSED = 0, 2, 3, 7
NOW = datetime(2026, 10, 20, 21, 47)  # the clock of `hub_helpers.services()`
TODAY = date(2026, 10, 20)


@pytest.fixture
def lib(tmp_path, monkeypatch, inline_workers):
    """A music folder `tmp_path/music` with the Library's three songs and its own support folder, the command line's
    clock fixed, the working folder `tmp_path` (a relative path of `setup music` is under it)."""
    paths = music_root(tmp_path)
    choose_music(paths.root, monkeypatch)
    monkeypatch.chdir(tmp_path)
    real = bind.headless

    def headless(resolved, **kw):  # the client's api and the worker's: one clock
        api = real(resolved, **kw)
        api._svc.now = lambda: NOW
        return api
    monkeypatch.setattr(bind, "headless", headless)
    return paths


def entries(capsys):
    """The lines of `history`, newest first."""
    return run_json(["history"], capsys)[1]["data"]["entries"]


def settings_lines(capsys):
    return [e for e in entries(capsys) if e["kind"] == "operation"]


def jobs_folder(paths) -> Path:
    return paths.support / "jobs"


def elsewhere(tmp_path) -> Path:
    return tmp_path / "Elsewhere" / "Discjockey"


# --- limits set -----------------------------------------------------------------------------------------------------

def test_limits_set_dry_run_answers_the_what_if_as_data_with_no_plan_and_no_scan_hint(lib, capsys):
    api = bind.default()
    code, env = run_json(["limits", "set", "qobuz", "40", "--dry-run"], capsys)
    assert (code, env["outcome"], env["command"]) == (OK, "ok", "limits set")
    assert env["data"] == {k: v for k, v in api.limits_what_if("qobuz", 40).items() if k != "ok"} and "plan_id" not in env["data"]
    assert env["next"] == [] and env["as_of"] is not None
    assert not (lib.support / "plans").exists() and not jobs_folder(lib).exists()


def test_a_what_if_takes_the_extra_for_today(lib, capsys):
    api = bind.default()
    code, env = run_json(["limits", "set", "qobuz", "40", "--extra-today", "5", "--dry-run"], capsys)
    assert code == OK and env["data"]["extra_today"] == 5
    assert env["data"] == {k: v for k, v in api.limits_what_if("qobuz", 40, 5).items() if k != "ok"}


def test_a_dry_run_that_plans_on_the_scan_asks_for_one_when_a_folder_changed_since(lib, capsys):
    """`tidy run --dry-run` and `batch undo moves:<n> --dry-run` read the last scan's files, so they say `library scan`
    when a folder changed after it; the dry runs in `NO_SCAN_HINT` (`limits set`, `setup music`) read nothing the scan
    holds: no hint."""
    from discjockey import db
    with db.connect(lib.db_file) as conn, db.transaction(conn):
        conn.execute("UPDATE watched_folders SET last_scan = ?", ("2026-11-01T10:00:00",))
    os.utime(lib.library, (datetime(2026, 11, 2).timestamp(),) * 2)  # Library/ changed after that scan
    batch = big_move_batch(lib, 1)
    for argv in (["tidy", "run", "--dry-run"], ["batch", "undo", f"moves:{batch}", "--dry-run"]):
        code, env = run_json(argv, capsys)
        assert code == OK and [n["run"].split()[-2:] for n in env["next"]] == [["library", "scan"]], argv
        assert "plan_id" not in env["data"]
    assert NO_SCAN_HINT == {"limits_what_if", "check_music_folder"}
    for argv in (["limits", "set", "qobuz", "40", "--dry-run"], ["setup", "music", str(elsewhere(lib.root.parent)), "--dry-run"]):
        code, env = run_json(argv, capsys)
        assert code == OK and env["next"] == [], argv


def test_limits_set_dry_run_refuses_the_job_flags_and_yes(lib, capsys):
    code, env = run_json(["limits", "set", "qobuz", "40", "--dry-run", "--detach"], capsys)
    assert (code, env["reason"]) == (BAD_ARGS, "usage")
    code, env = run_json(["limits", "set", "qobuz", "40", "--dry-run", "--yes"], capsys)
    assert code == BAD_ARGS  # `--yes` is for a command that asks first: this one does not


def test_limits_set_saves_the_limit_and_says_it(lib, capsys):
    code, env = run_json(["limits", "set", "qobuz", "40"], capsys)
    assert (code, env["outcome"], env["command"]) == (OK, "ok", "limits set"), env
    assert env["message"] == words.LIMIT_SAVED.format(service="Qobuz", limit=40)
    s = load_settings(lib.settings_file)
    assert (s.daily_qobuz_limit, s.extra_amount) == (40, 0)
    code, env = run_json(["limits", "set", "qobuz", "45", "--extra-today", "5"], capsys)
    assert code == OK and env["message"] == words.LIMIT_SAVED_EXTRA.format(service="Qobuz", limit=45, extra=5)
    s = load_settings(lib.settings_file)
    assert (s.daily_qobuz_limit, s.extra_date, s.extra_amount) == (45, TODAY.isoformat(), 5)


def test_a_limit_is_a_line_of_history_and_its_undo_is_a_command_that_sets_the_old_one_back(lib, capsys):
    assert run_json(["limits", "set", "qobuz", "40"], capsys)[0] == OK
    [line] = settings_lines(capsys)
    assert line["text"] == words.SETTING_LOGGED["limit"].format(service="Qobuz", limit=40, old=60)
    assert (line["undo"], line["cant_text"]) == ("limits set qobuz 60", None)
    code, env = run_json(shlex.split(line["undo"]), capsys)
    assert (code, env["outcome"]) == (OK, "ok") and load_settings(lib.settings_file).daily_qobuz_limit == 60
    newest = settings_lines(capsys)[0]
    assert newest["undo"] == "limits set qobuz 40"  # the undo is a change of its own: undone the same way


def test_an_extra_of_today_is_in_the_line_and_its_undo_keeps_it(lib, capsys):
    assert run_json(["limits", "set", "qobuz", "40", "--extra-today", "5"], capsys)[0] == OK
    assert run_json(["limits", "set", "qobuz", "50"], capsys)[0] == OK
    newest = settings_lines(capsys)[0]
    assert newest["undo"] == "limits set qobuz 40 --extra-today 5"
    assert run_json(shlex.split(newest["undo"]), capsys)[0] == OK
    s = load_settings(lib.settings_file)
    assert (s.daily_qobuz_limit, s.extra_date, s.extra_amount) == (40, TODAY.isoformat(), 5)


def test_an_omitted_extra_keeps_todays_and_a_zero_clears_it(lib, capsys):
    assert run_json(["limits", "set", "qobuz", "40", "--extra-today", "5"], capsys)[0] == OK
    code, env = run_json(["limits", "set", "qobuz", "50"], capsys)
    assert code == OK and env["data"]["extra_today"] == 5, env
    assert env["message"] == words.LIMIT_SAVED_EXTRA.format(service="Qobuz", limit=50, extra=5)
    s = load_settings(lib.settings_file)
    assert (s.daily_qobuz_limit, s.extra_date, s.extra_amount) == (50, TODAY.isoformat(), 5)
    code, env = run_json(["limits", "set", "qobuz", "50", "--extra-today", "0"], capsys)
    assert code == OK and env["data"]["extra_today"] == 0 and env["message"] == words.LIMIT_SAVED.format(service="Qobuz", limit=50)
    assert load_settings(lib.settings_file).extra_amount == 0
    assert settings_lines(capsys)[0]["text"] == words.SETTING_LOGGED["extra"].format(service="Qobuz", extra="none", old=5)


def test_a_dry_run_with_the_extra_omitted_answers_with_the_stored_one(lib, capsys):
    assert run_json(["limits", "set", "qobuz", "40", "--extra-today", "5"], capsys)[0] == OK
    code, env = run_json(["limits", "set", "qobuz", "40", "--dry-run"], capsys)
    assert code == OK and env["data"]["extra_today"] == 5
    code, env = run_json(["limits", "set", "qobuz", "40", "--extra-today", "0", "--dry-run"], capsys)
    assert code == OK and env["data"]["extra_today"] == 0
    assert load_settings(lib.settings_file).extra_amount == 5  # a dry run writes nothing


def test_the_undo_of_a_change_that_added_an_extra_clears_it(lib, capsys):
    assert run_json(["limits", "set", "qobuz", "60", "--extra-today", "5"], capsys)[0] == OK
    newest = settings_lines(capsys)[0]
    assert newest["undo"] == "limits set qobuz 60 --extra-today 0"
    assert run_json(shlex.split(newest["undo"]), capsys)[0] == OK
    s = load_settings(lib.settings_file)
    assert (s.daily_qobuz_limit, s.extra_amount) == (60, 0)


def test_the_same_limit_again_is_a_success_and_no_new_line(lib, capsys):
    assert run_json(["limits", "set", "qobuz", "40"], capsys)[0] == OK
    code, env = run_json(["limits", "set", "qobuz", "40"], capsys)
    assert (code, env["outcome"]) == (OK, "ok") and len(settings_lines(capsys)) == 1


def test_a_limit_out_of_range_or_of_a_service_without_an_account_is_refused_before_any_job(lib, capsys):
    code, env = run_json(["limits", "set", "qobuz", "0"], capsys)
    assert (code, env["outcome"]) == (REFUSED, "refused"), env
    code, env = run_json(["limits", "set", "soundcloud", "10"], capsys)
    assert (code, env["outcome"], env["message"]) == (REFUSED, "refused", "Set up SoundCloud Go+ first.")
    assert not jobs_folder(lib).exists() and not lib.settings_file.exists()


# --- limits seen ----------------------------------------------------------------------------------------------------

def test_limits_seen_marks_the_warning_signs_and_logs_nothing(lib, capsys):
    code, env = run_json(["limits", "seen", "qobuz"], capsys)
    assert (code, env["outcome"], env["command"]) == (OK, "ok", "limits seen"), env
    assert env["message"] == words.WARNINGS_SEEN.format(service="Qobuz", key="qobuz")
    assert load_settings(lib.settings_file).warnings_seen == {"qobuz": NOW.isoformat(timespec="seconds")}
    assert settings_lines(capsys) == []


def test_limits_seen_of_a_service_without_an_account_is_refused_and_starts_no_job(lib, capsys):
    code, env = run_json(["limits", "seen", "soundcloud"], capsys)
    assert (code, env["outcome"]) == (REFUSED, "refused"), env
    assert not jobs_folder(lib).exists()


# --- settings set read-liked-music --------------------------------------------------------------------------------

def test_read_liked_music_off_while_off_is_ok_and_logs_nothing(lib, capsys):
    code, env = run_json(["settings", "set", "read-liked-music", "off"], capsys)
    assert (code, env["outcome"], env["data"]) == (OK, "ok", {"read_liked_music": False}), env
    assert env["message"] == words.LIKED_MUSIC_SET[False] and settings_lines(capsys) == []


def test_read_liked_music_on_without_a_youtube_login_is_not_set_up_and_starts_no_job(lib, capsys):
    code, env = run_json(["settings", "set", "read-liked-music", "on"], capsys)
    assert (env["outcome"], env["reason"], env["message"]) == ("refused", "not_set_up", LIKED_NEEDS_LOGIN), env
    assert not jobs_folder(lib).exists()


def test_read_liked_music_on_with_a_youtube_login_is_saved_and_logged_with_its_undo(lib, capsys):
    save_settings(lib.settings_file, Settings(accounts={"youtube": Account("chrome", 30)}))
    code, env = run_json(["settings", "set", "read-liked-music", "on"], capsys)
    assert (code, env["outcome"], env["data"]) == (OK, "ok", {"read_liked_music": True}), env
    assert env["message"] == words.LIKED_MUSIC_SET[True]
    [line] = settings_lines(capsys)
    assert (line["text"], line["undo"]) == (words.SETTING_LOGGED["read_liked_music"].format(state="on"),
                                            "settings set read-liked-music off")
    assert run_json(shlex.split(line["undo"]), capsys)[0] == OK and load_settings(lib.settings_file).read_liked_music is False


def test_read_liked_music_works_without_a_music_folder_and_logs_nothing(tmp_path, monkeypatch, capsys, inline_workers):
    support = tmp_path / "support"
    monkeypatch.setenv(library.SUPPORT_ENV, str(support))
    save_settings(support / "settings.json", Settings(accounts={"youtube": Account("chrome", 30)}, read_liked_music=True))
    code, env = run_json(["settings", "set", "read-liked-music", "off"], capsys)
    assert (code, env["outcome"]) == (OK, "ok"), env
    assert load_settings(support / "settings.json").read_liked_music is False
    assert sorted(p.name for p in tmp_path.iterdir()) == ["support"]  # no operations log anywhere


def test_a_later_settings_change_ends_the_offer_of_an_earlier_undo(lib, capsys):
    assert run_json(["settings", "set", "auto-upgrade", "off"], capsys)[0] == OK
    [line] = settings_lines(capsys)
    assert line["undo"] == "settings set auto-upgrade on"
    assert run_json(["limits", "set", "qobuz", "40"], capsys)[0] == OK
    older = next(e for e in settings_lines(capsys) if e["text"].startswith("Upgrade automatically"))
    assert (older["undo"], older["cant_text"]) == (None, words.LATER_CHANGE["settings"])


def offered(capsys):
    """The undo commands history offers, newest first."""
    return [e["undo"] for e in settings_lines(capsys) if e["undo"]]


def current_limit(lib) -> int:
    return load_settings(lib.settings_file).limit_of("qobuz")


def test_three_limit_changes_are_undone_newest_first_through_historys_own_undo_lines(lib, capsys):
    first = current_limit(lib)
    for limit in (50, 40, 30):
        assert run_json(["limits", "set", "qobuz", str(limit)], capsys)[0] == OK
    assert offered(capsys) == ["limits set qobuz 40"]  # only the newest change
    for back in (40, 50, first):
        undo = offered(capsys)[-1]  # the oldest offered: the next change to unwind (the newest offered is a redo)
        assert undo == f"limits set qobuz {back}"
        assert run_json(shlex.split(undo), capsys)[0] == OK and current_limit(lib) == back
    done = [(e["undo"], e["cant_text"]) for e in settings_lines(capsys)]
    assert [cant for _, cant in done[-3:]] == [words.UNDONE] * 3  # the three changes, all undone
    assert offered(capsys) == ["limits set qobuz 50"]  # what is left is the newest undo (a redo of the first change)


def test_after_one_undo_the_older_change_is_offered_and_the_undone_one_is_not(lib, capsys):
    for limit in (50, 40):
        assert run_json(["limits", "set", "qobuz", str(limit)], capsys)[0] == OK
    assert run_json(shlex.split(offered(capsys)[0]), capsys)[0] == OK  # 40 -> 50
    lines = settings_lines(capsys)
    undone = next(e for e in lines if e["text"].startswith("Qobuz daily limit: 40"))
    older = next(e for e in lines if "(was 60)" in e["text"])
    assert (undone["undo"], undone["cant_text"]) == (None, words.UNDONE)
    assert (older["undo"], older["cant_text"]) == ("limits set qobuz 60", None)


def test_the_redo_of_the_newest_undo_works_and_the_change_it_redoes_stays_undone(lib, capsys):
    assert run_json(["limits", "set", "qobuz", "40"], capsys)[0] == OK
    assert run_json(shlex.split(offered(capsys)[0]), capsys)[0] == OK  # the undo: back to 60
    redo = offered(capsys)[0]
    assert redo == "limits set qobuz 40"
    assert run_json(shlex.split(redo), capsys)[0] == OK and current_limit(lib) == 40
    lines = settings_lines(capsys)
    assert [e["cant_text"] for e in lines][1:] == [words.LATER_CHANGE["settings"], words.UNDONE]  # redo is newest, undo is under it
    assert lines[0]["undo"] == "limits set qobuz 60"


def test_a_scope_change_and_a_switch_unwind_the_same_way(lib, capsys):
    assert run_json(["settings", "set", "auto-upgrade", "off"], capsys)[0] == OK
    assert run_json(["sync", "scope", "off", "kind:weekly"], capsys)[0] == OK
    assert run_json(shlex.split(offered(capsys)[0]), capsys)[0] == OK  # the scope comes back
    older = offered(capsys)[-1]
    assert older == "settings set auto-upgrade on"
    assert run_json(shlex.split(older), capsys)[0] == OK and load_settings(lib.settings_file).auto_upgrade is True


# --- setup music ----------------------------------------------------------------------------------------------------

def check(argv, capsys):
    code, env = run_json(["setup", "music", *argv, "--dry-run"], capsys)
    assert (code, env["outcome"], env["command"]) == (OK, "ok", "setup music"), env
    return env


def test_the_dry_run_of_a_new_folder_checks_it_and_makes_nothing(lib, tmp_path, capsys):
    folder = elsewhere(tmp_path)
    env = check([str(folder)], capsys)
    assert (env["data"]["usable"], env["data"]["kind"], env["data"]["path"]) == (True, "new", str(folder))
    assert env["data"]["line_text"] == words.FOLDER_CHECK_LINES["new"] and "plan_id" not in env["data"]
    assert not folder.exists() and not (lib.support / "plans").exists() and not jobs_folder(lib).exists()


def test_the_dry_run_of_a_folder_with_other_files_says_so(lib, tmp_path, capsys):
    folder = tmp_path / "Stuff"
    folder.mkdir()
    (folder / "notes.txt").write_text("mine")
    env = check([str(folder)], capsys)
    assert (env["data"]["kind"], env["data"]["line_text"]) == ("other_files", words.OTHER_FILES_BODY)


def test_a_relative_path_is_the_callers(lib, tmp_path, capsys):
    env = check(["Fresh"], capsys)
    assert env["data"]["path"] == str((tmp_path / "Fresh").resolve())
    assert not (tmp_path / "Fresh").exists()


def test_another_folder_than_the_one_in_use_needs_yes_and_shows_the_check(lib, tmp_path, capsys):
    before = library.read_music_folder(lib.support)
    code, env = run_json(["setup", "music", str(elsewhere(tmp_path))], capsys)
    assert (code, env["outcome"], env["reason"]) == (REFUSED, "refused", "needs_yes"), env
    assert env["message"] == catalog.confirm_words(catalog.entry_of("set_music_folder", "setup music")) and env["data"]["kind"] == "new"
    assert library.read_music_folder(lib.support) == before and not elsewhere(tmp_path).exists()


def test_the_folder_in_use_again_asks_nothing_and_changes_nothing(lib, capsys):
    config = (lib.support / "config.json").read_bytes()
    code, env = run_json(["setup", "music", str(lib.root)], capsys)
    assert (code, env["outcome"], env["data"]["restart"]) == (OK, "ok", False), env
    assert (lib.support / "config.json").read_bytes() == config and not jobs_folder(lib).exists()


def test_a_file_as_the_folder_is_refused_with_the_reason_never_offered_for_yes(lib, tmp_path, capsys):
    file = tmp_path / "a-file.txt"
    file.write_text("x")
    code, env = run_json(["setup", "music", str(file)], capsys)
    assert (code, env["outcome"], env["message"]) == (REFUSED, "refused", FOLDER_PROBLEMS["not_a_folder"]), env
    assert env["reason"] != "needs_yes"
    code, env = run_json(["setup", "music", str(file), "--yes"], capsys)
    assert (env["outcome"], env["message"]) == ("refused", FOLDER_PROBLEMS["not_a_folder"])
    assert library.read_music_folder(lib.support) == lib.root


def test_yes_chooses_the_folder_and_says_to_reopen_only_where_a_window_shows_another(lib, tmp_path, capsys):
    folder = elsewhere(tmp_path)
    code, env = run_json(["setup", "music", str(folder), "--yes"], capsys)
    assert (code, env["outcome"]) == (OK, "ok"), env
    assert env["message"] == words.MUSIC_FOLDER_SET.format(path=str(folder.resolve()))
    assert (env["data"]["restart"], env["data"]["music"]["path"], env["person_steps"]) == (False, str(folder.resolve()), [])  # no window
    assert library.read_music_folder(lib.support) == folder.resolve() and folder.is_dir()
    assert run_json(["setup", "status"], capsys)[1]["data"]["music"]["path"] == str(folder.resolve())
    assert not jobs_folder(lib).exists()  # an answer at once: no job, no worker


def test_a_window_that_shows_another_library_gets_a_person_step_to_reopen(lib, tmp_path, capsys):
    window = windows.register(lib.support, lib.root)
    try:
        code, env = run_json(["setup", "music", str(elsewhere(tmp_path)), "--yes"], capsys)
        assert code == OK and env["person_steps"][0]["id"] == outcomes.person_step("reopen_window")["id"], env
        assert env["data"]["restart"] is True
        assert env["person_steps"][0]["say"] == outcomes.STEPS["reopen_window"].say
        code, env = run_json(["setup", "music", str(lib.root), "--yes"], capsys)  # back to the folder the window shows
        assert (code, env["person_steps"], env["data"]["restart"]) == (OK, [], False)
    finally:
        window.close()
    assert library.read_music_folder(lib.support) == lib.root


def test_with_no_folder_chosen_a_new_folder_asks_nothing_and_one_with_files_asks(tmp_path, monkeypatch, capsys, inline_workers):
    support = tmp_path / "support"
    monkeypatch.setenv(library.SUPPORT_ENV, str(support))
    stuff = tmp_path / "Stuff"
    stuff.mkdir()
    (stuff / "notes.txt").write_text("mine")
    code, env = run_json(["setup", "music", str(stuff)], capsys)
    asked = env["data"]["confirm"]  # the window's question
    assert (code, env["reason"], env["message"]) == (REFUSED, "needs_yes", f"{asked['title']} {asked['body']}"), env
    before = threading.active_count()
    code, env = run_json(["setup", "music", str(tmp_path / "Fresh")], capsys)
    assert (code, env["outcome"], env["data"]["restart"]) == (OK, "ok", False), env
    assert library.read_music_folder(support) == (tmp_path / "Fresh").resolve()
    assert threading.active_count() == before and not (support / "jobs").exists()  # a command starts no watch and no read


def test_setup_music_takes_no_job_flags(lib, tmp_path, capsys):
    code, env = run_json(["setup", "music", str(elsewhere(tmp_path)), "--yes", "--detach"], capsys)
    assert (code, env["reason"]) == (BAD_ARGS, "usage")
    assert library.read_music_folder(lib.support) == lib.root


def test_help_of_setup_music_has_yes_and_dry_run_and_requires_no_flag(capsys):
    code, env = run_json(["help", "setup", "music"], capsys)
    (data,) = env["data"]["commands"]
    assert code == OK and {"--yes", "--dry-run"} <= set(data["flags"]) and data["required_flags"] == []
    assert data["dry_run"] is True and data["dry_run_method"] == "check_music_folder" and data["needs_yes"] is True
    (limits,) = run_json(["help", "limits", "set"], capsys)[1]["data"]["commands"]
    assert limits["dry_run_method"] == "limits_what_if" and limits["required_flags"] == [] and "[--extra-today N]" in limits["usage"]
    assert limits["flag_values"]["--extra-today"] == "N"  # a count is N, as `--limit N` (the catalog's `Arg.word`)


def test_call_runs_the_dry_run_reads_as_reads_and_the_write_with_its_dry_run(lib, tmp_path, capsys):
    path = json.dumps({"path": str(elsewhere(tmp_path))})
    code, env = run_json(["call", "check_music_folder", "--args", path, "--dry-run"], capsys)
    assert (code, env["reason"]) == (BAD_ARGS, "usage") and "has no --dry-run" in env["message"]
    code, env = run_json(["call", "check_music_folder", "--args", path], capsys)
    assert code == OK and env["data"]["usable"] is True
    code, env = run_json(["call", "set_music_folder", "--args", path, "--dry-run"], capsys)
    assert (code, env["outcome"], env["data"]["kind"]) == (OK, "ok", "new")


# --- setup skip-import ----------------------------------------------------------------------------------------------

def test_skip_import_counts_the_step_as_done_and_starts_no_job(lib, capsys):
    code, env = run_json(["setup", "skip-import"], capsys)
    assert (code, env["outcome"], env["command"], env["message"]) == (OK, "ok", "setup skip-import", words.IMPORT_SKIPPED), env
    assert load_settings(lib.settings_file).import_skipped is True and not jobs_folder(lib).exists()


def test_skip_import_is_a_no_op_while_a_folder_is_watched_and_after_an_earlier_skip(lib, tmp_path, capsys):
    """The engine decides what a skip means: a watched folder already does the step, and a flag saved then would keep it
    done after the last folder is removed."""
    watched = tmp_path / "Watched"
    watched.mkdir()
    with db.connect(lib.db_file) as conn:
        db.add_watched_folder(conn, watched, datetime(2026, 11, 20, 9, 0))
    code, env = run_json(["setup", "skip-import"], capsys)
    assert (code, env["outcome"]) == (OK, "ok"), env
    assert load_settings(lib.settings_file).import_skipped is False


def test_skip_import_works_without_a_music_folder(tmp_path, monkeypatch, capsys, inline_workers):
    support = tmp_path / "support"
    monkeypatch.setenv(library.SUPPORT_ENV, str(support))
    code, env = run_json(["setup", "skip-import"], capsys)
    assert (code, env["outcome"]) == (OK, "ok"), env
    assert load_settings(support / "settings.json").import_skipped is True


def test_skip_import_while_another_run_holds_the_library_is_busy(lib, capsys):
    with run_lock(lib.lock):
        code, env = run_json(["setup", "skip-import"], capsys)
    assert (code, env["outcome"]) == (BUSY, "busy"), env
    assert not lib.settings_file.exists()


# --- sync scope by name ---------------------------------------------------------------------------------------------

def test_a_playlist_is_left_out_and_taken_back_by_its_folder_name_in_any_case(lib, capsys):
    code, env = run_json(["sync", "scope", "off", "playlist:hard_BOUNCE"], capsys)
    assert (code, env["outcome"]) == (OK, "ok"), env
    assert env["data"]["off"] == [{"target": f"playlist:{ID1}", "name": "Hard_Bounce"}]
    assert load_settings(lib.settings_file).scope_off == (f"playlist:{ID1}",)
    [line] = [e for e in settings_lines(capsys) if e["text"].startswith("Left out")]
    assert line["text"] == words.SETTING_LOGGED["scope_off"].format(names="Hard_Bounce")
    assert line["undo"] == f"sync scope on playlist:{ID1}"
    code, env = run_json(shlex.split(line["undo"]), capsys)  # the stored target types back
    assert (code, env["data"]["off"]) == (OK, []) and load_settings(lib.settings_file).scope_off == ()
    code, env = run_json(["sync", "scope", "off", "playlist:Powertrance"], capsys)
    assert code == OK
    code, env = run_json(["sync", "scope", "on", "playlist:powertrance"], capsys)
    assert (code, env["data"]["off"]) == (OK, [])


def test_sync_scope_on_and_off_say_what_changed_in_the_words_of_the_history_line(lib, capsys):
    off_playlist = words.SETTING_LOGGED["scope_off"].format(names="Hard_Bounce")
    code, env = run_json(["sync", "scope", "off", "playlist:hard_BOUNCE"], capsys)
    assert (code, env["message"]) == (OK, off_playlist)
    assert env["message"] in [e["text"] for e in settings_lines(capsys)]  # the history line's own sentence
    code, env = run_json(["sync", "scope", "off", "folder:Library/Hard_Bounce", "kind:weekly"], capsys)
    assert env["message"] == words.SETTING_LOGGED["scope_off"].format(names="Hard_Bounce, Weekly checks")
    code, env = run_json(["sync", "scope", "on", "playlist:Hard_Bounce"], capsys)
    assert (code, env["message"]) == (OK, words.SETTING_LOGGED["scope_on"].format(names="Hard_Bounce"))
    code, env = run_json(["sync", "scope", "on", "folder:Library/Hard_Bounce", "kind:weekly"], capsys)
    assert env["message"] == words.SETTING_LOGGED["scope_on"].format(names="Hard_Bounce, Weekly checks")


def test_sync_scope_that_changes_nothing_says_so(lib, capsys):
    code, env = run_json(["sync", "scope", "on", "playlist:Hard_Bounce"], capsys)  # nothing is left out
    assert (code, env["outcome"], env["message"]) == (OK, "ok", words.SCOPE_UNCHANGED)
    assert settings_lines(capsys) == []


def test_a_folder_is_left_out_by_its_path_as_the_collections_take_it(lib, capsys):
    code, env = run_json(["sync", "scope", "off", "folder:Library/Hard_Bounce"], capsys)
    assert code == OK and env["data"]["off"] == [{"target": "folder:Library/Hard_Bounce", "name": "Hard_Bounce"}], env


def test_an_unknown_playlist_or_folder_and_a_word_that_is_no_item_are_bad_args(lib, capsys):
    code, env = run_json(["sync", "scope", "off", "playlist:Nope"], capsys)
    assert (code, env["outcome"], env["reason"]) == (BAD_ARGS, "bad_args", "unknown_id"), env
    code, env = run_json(["sync", "scope", "off", "folder:Nope"], capsys)
    assert (code, env["reason"]) == (BAD_ARGS, "unknown_id")
    for word in ("all", "Hard_Bounce", "kind:monthly"):
        code, env = run_json(["sync", "scope", "off", word], capsys)
        assert (code, env["reason"], env["message"]) == (BAD_ARGS, "usage", words.SCOPE_ITEM_WORDS), word
    assert not lib.settings_file.exists()


# --- the pages -------------------------------------------------------------------------------------------------------

GOLDEN_LINES = {
    "limits_set_dry_run": ["limits", "set", "qobuz", "40", "--dry-run"],
    "limits_set": ["limits", "set", "qobuz", "40", "--extra-today", "5"],
    "limits_seen": ["limits", "seen", "qobuz"],
    "settings_set_read_liked_music": ["settings", "set", "read-liked-music", "off"],
    "setup_music_dry_run": ["setup", "music", "<elsewhere>", "--dry-run"],
    "setup_music": ["setup", "music", "<elsewhere>", "--yes"],
    "setup_skip_import": ["setup", "skip-import"],
}


@pytest.mark.parametrize("name", sorted(GOLDEN_LINES))
def test_the_page_is_the_golden_text(name, lib, tmp_path, capsys):
    argv = [str(elsewhere(tmp_path)) if word == "<elsewhere>" else word for word in GOLDEN_LINES[name]]
    # `setup music --yes` answers the suggested folder, which is under this Mac's home: a page must not hold it
    code, page, _, _ = golden_page(argv, tmp_path, capsys, also=((re.escape(str(Path.home())), "<home>"),))
    assert code == OK
    check_golden(name, page)


def test_every_golden_line_parses():
    for argv in GOLDEN_LINES.values():
        assert parser.parse(argv).command[0] in ("limits", "settings", "setup"), argv
