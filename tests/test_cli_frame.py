"""The command line's frame (issue 39 group 1.2): the parser generated from the catalogue (T2), what a `cli/` module
may call (T3), global flags anywhere, the envelope and exit codes, the first read (`rekordbox status`), `call <method>`
and the old command line's end (`test_t2_the_old_command_line_is_gone`)."""
import ast
import json
import re
import shlex
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest
from hub_helpers import LOSSLESS, choose_music, cmd, make_root, write_state
from rekordbox_helpers import make_master

import discjockey.cli as cli
from discjockey import library, words
from discjockey.cli import bind, call, envelope, parser
from discjockey.hub import catalog
from discjockey.settings import Account, Settings, save_settings
from discjockey.hub.outcomes import EXIT

CLI_DIR = Path(cli.__file__).parent
ENVELOPE_KEYS = ["v", "command", "outcome", "reason", "message", "data", "page", "next", "person_steps", "recovered",
                 "job", "as_of", "sandbox"]


def run(argv, capsys):
    code = cli.main(argv)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def run_json(argv, capsys):
    code, out, err = run(argv, capsys)
    assert len(out.splitlines()) == 1, out  # exactly one object on stdout
    return code, json.loads(out)


# --- T2: the parser and the catalogue ---

def leaf_commands(root) -> set[tuple[str, ...]]:
    """Every command the parser knows, read off its tree."""
    found = set()

    def walk(p):
        action = next((a for a in p._actions if a.__class__.__name__ == "_SubParsersAction"), None)
        if action is None:
            found.add(tuple(p.get_default("_command")))
            return
        for sub in action.choices.values():
            walk(sub)

    walk(root)
    return found


def test_t2_every_built_entry_parses_and_every_parser_command_is_built_or_housekeeping():
    built = parser.built()
    assert built, "1.2 builds at least rekordbox status"
    for entry in built:
        assert entry.example, f"{entry.command} has no example"
        parsed = parser.parse(shlex.split(entry.example))
        assert parsed.command == entry.command and entry.method in {e.method for e in parsed.entries}
    assert leaf_commands(parser.build()) == {e.command for e in built} | set(parser.HOUSEKEEPING)
    # the command line's own words are the catalogue's housekeeping list (the `job` words are the job client's, 1.6)
    assert set(parser.HOUSEKEEPING) == set(catalog.HOUSEKEEPING)


@pytest.mark.parametrize("line,args", [
    ("sync read", {}), ("sync run", {}), ("sync run --auto-upgrade-only", {}),
    ("sync run --plan plan:000000000000 --how-many 5", {"plan_id": "plan:000000000000", "how_many": "5"}),
    ("sync run act:abc --plan plan:000000000000", {"selected": ["act:abc"], "plan_id": "plan:000000000000"}),
])
def test_t2_the_sync_words_parse(line, args):
    parsed = parser.parse(shlex.split(line))
    assert parsed.command == tuple(line.split()[:2]) and parsed.args == args
    assert parsed.flags.switch == ("--auto-upgrade-only" in line)


@pytest.mark.parametrize("line,args", [
    ("limits set qobuz 40", {"service": "qobuz", "limit": "40"}),
    ("limits set qobuz 40 --extra-today 5", {"service": "qobuz", "limit": "40", "extra_today": 5}),
    ("limits seen qobuz", {"service": "qobuz"}),
    ("settings set read-liked-music on", {"on": True}),
    ("setup music ./Music --yes", {"path": "./Music"}),
    ("setup skip-import", {}),
    ("sync scope off playlist:Mix folder:Library/X", {"off": ["playlist:Mix", "folder:Library/X"]}),
])
def test_t2_the_settings_writes_parse(line, args):
    parsed = parser.parse(shlex.split(line))
    assert parsed.args == args and parsed.missing is None
    assert parsed.flags.yes == ("--yes" in line)


@pytest.mark.parametrize("line,args,switch", [
    ("question list", {}, False), ("duplicate list", {}, False),
    ("question answer same:t4~local:3 yes", {"song_key": "same:t4~local:3", "same": "yes"}, False),
    ("duplicate keep dup:3-5 file:3", {"group_id": "dup:3-5", "file_id": "file:3"}, False),
    ("duplicate keep dup:3-5 --all", {"group_id": "dup:3-5"}, True),
])
def test_t2_the_question_and_duplicate_words_parse_and_the_keep_switch_stands_in_for_the_file(line, args, switch):
    """`--all` is `duplicate keep`'s own switch (`catalog.SWITCHES`), not the selection of songs: `flags.all` stays off, and
    with it the file is not asked for."""
    parsed = parser.parse(shlex.split(line))
    assert parsed.command == tuple(line.split()[:2]) and parsed.args == args and parsed.missing is None
    assert parsed.flags.switch is switch and not parsed.flags.all


def test_t2_a_keep_with_a_file_and_the_switch_is_conflicting_flags_and_one_with_neither_says_which():
    line = shlex.split("duplicate keep dup:3-5 file:3 --all")
    entries = parser.commands()[("duplicate", "keep")]
    parsed = parser.parse(line)
    assert parsed.flags.switch and parsed.args["file_id"] == "file:3"  # the parser reads it; `choose` refuses it
    with pytest.raises(parser.UsageError) as e:
        call.choose(entries, parsed.flags, parsed.args)
    assert (e.value.message, e.value.reason) == (parser.KEEP_ALL_WORDS, "conflicting_flags")
    assert call.choose(entries, parser.Flags(switch=True), {"group_id": "dup:3-5"}).method == "keep_duplicates"
    assert call.choose(entries, parser.Flags(), {"group_id": "dup:3-5", "file_id": "file:3"}).method == "keep_file"
    with pytest.raises(parser.UsageError, match="or --all to keep every file"):
        parser.parse(shlex.split("duplicate keep dup:3-5"))


@pytest.mark.parametrize("line,args", [
    ("track hide t2 t3", {"track_ids": ["t2", "t3"]}), ("track hide -", {"track_ids": ["-"]}),
    ("track hide --rows --todo weak", {}), ("track unhide t2", {"track_ids": ["t2"]}),
    ("track hide t2 --if-rev 0123456789", {"track_ids": ["t2"], "expect": "0123456789"}),
    ("track never t4", {"track_ids": ["t4"]}), ("track download t4", {"track_ids": ["t4"]}),
    ("version add-file t2 Downloads/x.wav", {"track_id": "t2", "path": "Downloads/x.wav"}),
    ("version reject t2 --if-rev 0123456789 --yes", {"track_id": "t2", "expect": "0123456789"}),
    ("version search t2", {"track_id": "t2"}),
    ("version preview t2 cand:youtube_music:x", {"track_id": "t2", "candidate": "cand:youtube_music:x"}),
    ("version use t2 cand:youtube_music:x --dry-run", {"track_id": "t2", "candidate": "cand:youtube_music:x"}),
    ("version use t2 cand:youtube_music:x --if-rev 0123456789", {"track_id": "t2", "candidate": "cand:youtube_music:x", "expect": "0123456789"}),
    ("version use t2 --link https://youtu.be/zzzzzzzzzzz", {"track_id": "t2", "url": "https://youtu.be/zzzzzzzzzzz"}),
])
def test_t2_the_switch_and_version_words_parse(line, args):
    parsed = parser.parse(shlex.split(line))
    assert parsed.command == tuple(line.split()[:2]) and parsed.args == args and parsed.missing is None
    assert parsed.flags.switch == ("--link" in line)  # `version use --link URL`: the switch carries its value


def test_t2_the_link_switch_takes_a_value_and_the_other_ways_to_name_a_version_say_which():
    entries = parser.commands()[("version", "use")]
    both = parser.parse(shlex.split("version use t2 cand:youtube_music:x --link https://youtu.be/zzzzzzzzzzz"))
    with pytest.raises(parser.UsageError) as e:
        call.choose(entries, both.flags, both.args)
    assert (e.value.message, e.value.reason) == (parser.SWITCH_WORDS["version use"], "conflicting_flags")
    assert call.choose(entries, parser.Flags(switch=True), {"track_id": "t2", "url": "u"}).method == "use_link"
    assert call.choose(entries, parser.Flags(), {"track_id": "t2", "candidate": "c"}).method == "use_candidate"
    with pytest.raises(parser.UsageError, match="or --link with a link to it"):
        parser.parse(shlex.split("version use t2"))
    with pytest.raises(parser.UsageError, match="--link needs a value"):
        parser.parse(shlex.split("version use t2 --link"))
    assert catalog.switch_value("version use") == "url" and catalog.switch_value("duplicate keep") is None


def test_t2_a_version_add_file_without_its_file_says_which_file():
    with pytest.raises(parser.UsageError, match="Say which file: its path"):
        parser.parse(shlex.split("version add-file t2"))
    with pytest.raises(parser.UsageError):  # the never switches have no `--if-rev`: the engine's guard for them is the plan
        parser.parse(shlex.split("track never t4 --if-rev 0123456789"))


@pytest.mark.parametrize("line,args", [
    ("tidy run", {}), ("tidy run file:1 file:2", {"moves": ["file:1", "file:2"]}), ("tidy run -", {"moves": ["-"]}),
    ("tidy run --all --with-yours", {"every": True, "with_yours": True}),
    ("tidy run --plan plan:000000000000", {"plan_id": "plan:000000000000"}),
    ("tidy run file:1 --plan plan:000000000000", {"moves": ["file:1"], "plan_id": "plan:000000000000"}),
    ("batch undo moves:1 --yes", {"batch_id": "moves:1"}), ("import run", {}),
])
def test_t2_the_tidy_import_and_move_undo_words_parse(line, args):
    """`tidy run`'s own `--all` is its `every` (the command takes no song selection, so `flags.all` stays off)."""
    parsed = parser.parse(shlex.split(line))
    assert parsed.command == tuple(line.split()[:2]) and parsed.args == args and not parsed.flags.all
    assert parsed.flags.yes == ("--yes" in line)


@pytest.mark.parametrize("line", ["sync run --auto-upgrade-only --how-many 5", "sync run --auto-upgrade-only act:abc",
                                  "sync run --dry-run --plan plan:000000000000", "sync run --dry-run --how-many 5"])
def test_t2_a_switch_and_the_words_of_the_whole_run_that_clash_are_conflicting_flags(line, capsys):
    code, env = run_json([*shlex.split(line), "--json"], capsys)
    assert (code, env["outcome"], env["reason"]) == (EXIT["bad_args"], "bad_args", "conflicting_flags")


def test_t2_the_switch_picks_its_entry_and_the_whole_run_is_the_other():
    entries = parser.commands()[("sync", "run")]
    with_switch = call.choose(entries, parser.Flags(switch=True), {})
    without = call.choose(entries, parser.Flags(), {})
    assert (with_switch.method, without.method) == ("auto_upgrade_run", "start_sync")
    assert call.choose(entries, parser.Flags(switch=True, dry_run=True), {"plan_id": "plan:000000000000"}).method == "auto_upgrade_run"


def test_t2_the_old_command_line_is_gone():
    """T2's final case (issue 39 phase 4): every line is read by the parser; no route to an old module is left."""
    import importlib.util
    for name in ("discjockey.cli.legacy", "discjockey.setup_cmd"):
        assert importlib.util.find_spec(name) is None, name
    assert not hasattr(parser, "route") and not hasattr(parser, "LEGACY_WORDS") and not hasattr(cli, "parse_args")


@pytest.mark.parametrize("argv", [["setup"], ["setup", "frobnicate"], ["--wait", "5", "setup"], ["setup", "--yes"]])
def test_t2_setup_alone_is_a_moved_word_that_says_where_it_went(argv, capsys):
    code, env = run_json([*argv, "--json"], capsys)
    assert (code, env["outcome"], env["reason"]) == (EXIT["bad_args"], "bad_args", "usage")
    assert env["message"] == parser.MOVED[("setup",)].text
    assert len(env["next"]) == 1 and env["next"][0]["run"].endswith(" setup status")


def test_no_word_the_program_says_names_the_old_setup_command():
    """\"Run: discjockey setup\" is gone from every message of the engine and the window (issue 39 §3.10): `setup` is
    said only with the word that stayed (`setup status`, `setup music`, `setup skip-import`)."""
    root = Path(cli.__file__).parents[2]
    old = re.compile(r"discjockey setup(?! (?:status|music|skip-import)\b)|run setup again|Run: discjockey", re.I)
    sources = [*(root / "discjockey").rglob("*.py"), *(root / "hub-ui" / "src").rglob("*.ts"),
               *(root / "hub-ui" / "src").rglob("*.svelte")]
    named = [f"{p.relative_to(root)}:{n}" for p in sources if "static" not in p.parts
             for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1) if old.search(line)]
    assert named == []


@pytest.mark.parametrize("line", ["setup status", "setup music /Music/Discjockey --dry-run", "setup skip-import"])
def test_t2_the_moved_setup_never_hides_the_commands_that_stayed(line):
    assert parser.parse(shlex.split(line)).command == tuple(line.split()[:2])


def test_t2_no_argument_is_the_short_help_and_the_catalogue_with_json(capsys):
    from discjockey import cli
    assert cli.main([]) == 0
    out = capsys.readouterr().out
    assert "help --json" in out and "job stop" in out
    assert cli.main(["--json"]) == 0
    env = json.loads(capsys.readouterr().out)
    assert env["command"] == "help" and env["outcome"] == "ok" and env["data"]


def test_the_bare_syncs_words_send_the_extra_to_a_place_that_can_set_it():
    """`--extra N` was today's extra downloads: `limits set` is built, so the words name it."""
    assert catalog.command_built("limits set") and "limits set qobuz <n> --extra-today N" in parser.SYNC_MOVED_WORDS


@pytest.mark.parametrize("argv", [["--dry-run"], ["--yes", "--json"], ["--verbose"], ["--limit", "3"], ["--extra", "5"],
                                  ["--wait", "5"], ["--dry-run", "--yes"]])
def test_t2_the_bare_syncs_flags_say_where_the_sync_went(argv, capsys):
    from discjockey import cli
    code = cli.main(argv)
    captured = capsys.readouterr()
    if "--json" in argv:
        env = json.loads(captured.out)
        assert (env["outcome"], env["reason"], env["message"]) == ("bad_args", "usage", parser.SYNC_MOVED_WORDS)
        assert code == EXIT["bad_args"]
    else:
        assert code == EXIT["bad_args"] and parser.SYNC_MOVED_WORDS in captured.err


# --- T3: the command line computes nothing ---

BANNED_IMPORTS = {"sqlite3", "views", "db", "planner", "library", "run"}


def test_t3_a_cli_module_calls_only_what_its_entries_name():
    allowed = {e.method for e in catalog.ENTRIES} | {"resolve", "save_plan", "scan_next", "plan_checked", "_job_envelope"}  # the last four: a dry run's plan, `next`, a `--plan` checked before anything, and the envelope of a finished job (the worker, `HubApi._job_envelope`)
    assert (CLI_DIR / "housekeeping.py").is_file()  # the command line's own words are checked like every module
    checked = 0
    for path in sorted(CLI_DIR.rglob("*.py")):
        tree = ast.parse(path.read_text())
        checked += 1
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                module = node.module or ""
                if module.startswith("hub.shapes."):  # types only: `hub.shapes.library` is not the engine's `library`
                    module = ""
                names = {a.name for a in node.names} | set(module.split("."))
                banned = names & BANNED_IMPORTS - ({"library"} if path.name == "bind.py" else set())
                assert not banned, f"{path.name} imports {banned}"
            if isinstance(node, ast.Import):
                assert not {a.name for a in node.names} & BANNED_IMPORTS, path.name
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name) \
                    and node.func.value.id == "api":
                # bind.py is the one module that builds the HubApi: it attaches the library and reads the missing folder
                assert node.func.attr in allowed | ({"_attach"} if path.name == "bind.py" else set()), \
                    f"{path.name} calls api.{node.func.attr}"
            if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name):
                assert node.value.id != "state", f"{path.name} indexes into state"
    assert checked >= 8


# --- global flags, the envelope and the exit codes ---

def test_global_flags_stand_anywhere(capsys):
    results = [run_json(argv, capsys) for argv in (["--json", "rekordbox", "status"], ["rekordbox", "--json", "status"],
                                                   ["rekordbox", "status", "--json"])]
    assert results[0] == results[1] == results[2]
    code, env = results[0]
    assert code == 0 and list(env) == ENVELOPE_KEYS
    assert env["v"] == 1 and env["command"] == "rekordbox status" and env["outcome"] == "ok" and env["reason"] is None
    assert env["recovered"] == [] and env["next"] == [] and env["person_steps"] == []
    assert env["as_of"] == {"scanned_at": None, "read_at": None} and env["job"] is None and env["sandbox"] is None


def test_a_flag_the_command_does_not_take_is_bad_args_with_one_object(capsys):
    for argv in (["rekordbox", "status", "--dry-run", "--json"], ["rekordbox", "status", "--nonsense", "--json"],
                 ["--json", "nonsense"], ["rekordbox", "status", "extra", "--json"], ["--json", "call"],
                 ["rekordbox", "status", "--wait", "--json"], ["call", "--json"]):
        code, env = run_json(argv, capsys)
        assert code == EXIT["bad_args"] == 2, argv
        assert (env["outcome"], env["reason"]) == ("bad_args", "usage") and env["message"] and env["data"] is None
        assert list(env) == ENVELOPE_KEYS


def test_conflicting_flags_and_text_usage_errors(capsys):
    code, env = run_json(["rekordbox", "status", "--json", "--jsonl"], capsys)
    assert (code, env["reason"]) == (2, "conflicting_flags")
    code, env = run_json(["rekordbox", "status", "--detach", "--wait", "3", "--json"], capsys)
    assert (code, env["reason"]) == (2, "conflicting_flags")
    code, out, err = run(["rekordbox", "status", "--bogus"], capsys)
    assert code == 2 and out == "" and "--bogus" in err


JOB_FLAG_LINES = (["--detach"], ["--wait", "30"], ["--wait-busy", "5"], ["--jsonl"])


def test_a_job_flag_on_a_command_that_answers_at_once_is_bad_args_never_ignored(capsys):
    """Design §2.2: a flag a command does not take is a usage error. A read, a brief save, `--dry-run` of a write that
    answers at once, and the command line's own words answer at once; --detach, --wait, --wait-busy and --jsonl are
    for a command that runs as a job."""
    for words in (["help"], ["where"], ["batch", "list"], ["rekordbox", "status"], ["job", "list"],
                  ["call", "rekordbox_status"], ["library", "facts", "--dry-run"]):
        for flag in JOB_FLAG_LINES:
            for form in ([], ["--json"]):
                if flag == ["--jsonl"] and form:
                    continue  # --json with --jsonl is its own conflict
                code, out, err = run([*words, *flag, *form], capsys)
                lines = out.splitlines()
                assert code == EXIT["bad_args"] == 2, (words, flag, form)
                if form or flag == ["--jsonl"]:
                    env = json.loads(lines[-1])
                    assert (env["outcome"], env["reason"], env["data"]) == ("bad_args", "usage", None), (words, flag)
                    assert list(env) == ENVELOPE_KEYS and "answers at once" in env["message"] and flag[0] in env["message"]
                else:
                    assert out == "" and "answers at once" in err and flag[0] in err, (words, flag)


def test_a_job_command_still_takes_the_job_flags(monkeypatch, capsys):
    seen = []

    def start(entry, kwargs, command, flags, **rest):
        seen.append((command, flags.detach, flags.wait, flags.jsonl))
        return envelope.envelope(command, "ok", data={"job": "job:x", "status": "running"})

    monkeypatch.setattr(call, "start_job", start)
    for flag in (["--detach"], ["--wait", "30"], ["--jsonl"]):
        code, out, _ = run(["library", "scan", *flag, *([] if flag == ["--jsonl"] else ["--json"])], capsys)
        assert code == 0 and json.loads(out.splitlines()[-1])["outcome"] == "ok", flag
    assert seen == [("library scan", True, None, False), ("library scan", False, 30.0, False),
                    ("library scan", False, None, True)]
    code, env = run_json(["job", "wait", "current", "--wait", "1", "--json"], capsys)  # `job wait` takes --wait
    assert env["reason"] != "usage" or "answers at once" not in env["message"]
    code, env = run_json(["job", "wait", "current", "--detach", "--json"], capsys)  # but not --detach
    assert (code, env["reason"]) == (2, "usage") and "--detach" in env["message"]


def test_help_json_names_the_job_flags_as_the_job_commands_own(capsys):
    code, env = run_json(["help", "--json"], capsys)
    data = env["data"]
    assert {f["flag"] for f in data["global_flags"] if "job commands" in f["says"]} == {
        "--jsonl", "--wait", "--detach", "--wait-busy"}
    job_flags = {"--jsonl", "--wait", "--detach", "--wait-busy"}
    for command in data["commands"]:  # a command that answers at once never lists them
        assert not job_flags & set(command["flags"]) or command["job"], command["command"]
    assert any(c["job"] for c in data["commands"])


def test_a_crash_is_one_failed_envelope_and_exit_1(monkeypatch, capsys):
    def boom(*args, **kwargs):
        raise RuntimeError("inside")
    monkeypatch.setattr(call, "run", boom)
    code, env = run_json(["rekordbox", "status", "--json"], capsys)
    assert code == 1 and (env["outcome"], env["reason"]) == ("failed", "crashed") and "inside" not in json.dumps(env)
    code, out, err = run(["rekordbox", "status"], capsys)
    assert code == 1 and out == "" and "stopped unexpectedly" in err


# --- the first read: rekordbox status ---

def test_rekordbox_status_equals_the_bridge_inside_data(tmp_path, monkeypatch, capsys):
    folder = tmp_path / "rb"
    make_master(folder, [])
    monkeypatch.setenv("DISCJOCKEY_REKORDBOX", str(folder))
    code, env = run_json(["rekordbox", "status", "--json"], capsys)
    answer = bind.default().rekordbox_status()
    assert code == 0 and answer["ok"] and answer["state"] == "ready"
    assert env["data"] == {k: v for k, v in answer.items() if k != "ok"}


def test_rekordbox_status_needs_no_music_folder_and_prints_a_page(capsys):
    code, out, err = run(["rekordbox", "status"], capsys)  # conftest: an empty rekordbox folder, no music folder
    assert code == 0 and err == ""
    assert out.splitlines() == ["no rekordbox library on this Mac", "", "Running      no", "Problem      none",
                                "Version      none", "Library      none", "Db version   none", "Modified at  none",
                                "Size         none"]  # `state_text` is the field its shape marks `headline=True`
    code, env = run_json(["rekordbox", "status", "--json"], capsys)
    assert (code, env["data"]) == (0, {
        "state": "none", "running": False, "state_text": "no rekordbox library on this Mac", "problem": None,
        "problem_text": None, "version": None, "library": None, "db_version": None, "modified_at": None, "size": None})


def test_a_failure_in_the_bridge_answers_failed_with_exit_1(monkeypatch, capsys):
    from discjockey.hub.api import HubApi

    def boom(*a, **k):
        raise PermissionError("no access")
    monkeypatch.setattr(HubApi, "_rekordbox_read", boom)
    code, env = run_json(["rekordbox", "status", "--json"], capsys)
    assert code == 1 and env["outcome"] == "failed" and env["reason"] == "crashed" and env["data"] is None


# --- the headless HubApi ---

def test_the_headless_api_binds_nothing_and_answers_no_library_without_a_folder(tmp_path):
    api = bind.default()
    answer = api.dashboard()
    assert (answer["ok"], answer["kind"], answer["outcome"], answer["reason"]) == (False, "no_library", "refused",
                                                                                   "no_library")
    assert api._jobs.running() is None


def test_the_headless_api_of_a_missing_folder_says_so(tmp_path, monkeypatch):
    gone = tmp_path / "gone"
    gone.mkdir()
    monkeypatch.setenv(library.SUPPORT_ENV, str(tmp_path / "support"))
    library.write_music_folder(tmp_path / "support", gone)
    gone.rmdir()  # the drive went away
    answer = bind.default().dashboard()
    assert answer["reason"] == "no_library" and str(gone) in answer["message"]


# --- HubApi.resolve ---

def test_resolve_turns_a_path_into_the_song_key_and_a_key_stays(tmp_path, monkeypatch):
    paths = make_root(tmp_path)
    choose_music(tmp_path, monkeypatch)
    api = bind.default()
    absolute = str(paths.root / LOSSLESS)
    state = library.load_state(paths)
    state["tracks"]["qobuz:12"] = {**state["tracks"]["t1"], "path": "Library/Hard_Bounce/Other - Song.aiff"}
    write_state(paths, state)
    answer = api.resolve("track", [absolute, LOSSLESS, "qobuz:12"])
    assert answer["ok"] and answer["kind"] == "track"
    assert answer["resolved"] == ["t1", "t1", "qobuz:12"]  # a key stays; one the library lacks is unknown_id
    lacking = api.resolve("track", ["local:7"])
    assert (lacking["outcome"], lacking["reason"]) == ("bad_args", "unknown_id") and "local:7" in lacking["message"]


def test_resolve_builds_the_path_index_once_for_all_the_paths_typed(tmp_path, monkeypatch):
    """Two typed paths answer from one index of the songs by path, not a scan of every song per value."""
    from discjockey.hub.api import CliApi
    paths = make_root(tmp_path)
    choose_music(tmp_path, monkeypatch)
    api = bind.default()
    state = library.load_state(paths)
    state["tracks"]["qobuz:12"] = {**state["tracks"]["t1"], "path": "Library/Hard_Bounce/Other - Song.aiff"}
    write_state(paths, state)
    built = []
    real = CliApi._songs_by_path
    monkeypatch.setattr(CliApi, "_songs_by_path", lambda self, st: (built.append(1), real(self, st))[1])
    typed = [str(paths.root / LOSSLESS), "Library/Hard_Bounce/Other - Song.aiff"]
    assert api.resolve("track", typed[:2])["resolved"] == ["t1", "qobuz:12"] and len(built) == 1
    assert api.resolve("file_move", typed[:2])["resolved"][1][1] == "Library/Hard_Bounce/Other - Song.aiff" and len(built) == 2


def test_resolve_file_move_turns_a_file_a_path_or_a_key_into_the_pair_a_move_takes(tmp_path, monkeypatch):
    paths = make_root(tmp_path)
    choose_music(tmp_path, monkeypatch)
    api = bind.default()
    state = library.load_state(paths)
    state["tracks"]["qobuz:12"] = {**state["tracks"]["t1"], "path": "Library/Hard_Bounce/Other - Song.aiff"}
    write_state(paths, state)
    state = library.load_state(paths)  # (the file rows are made by the write)
    t1, other = state["tracks"]["t1"], state["tracks"]["qobuz:12"]
    answer = api.resolve("file_move", [f"file:{t1['file_id']}", str(paths.root / LOSSLESS), LOSSLESS, "qobuz:12"])
    assert answer["ok"] and answer["kind"] == "file_move"
    assert answer["resolved"] == [[t1["file_id"], LOSSLESS]] * 3 + [[other["file_id"], other["path"]]]
    assert other["file_id"] != t1["file_id"]
    assert api.resolve("file_move", [])["resolved"] == []
    # two files typed in one call: both answer from the one index the call built
    both = api.resolve("file_move", [f"file:{other['file_id']}", f"file:{t1['file_id']}"])
    assert both["resolved"] == [[other["file_id"], other["path"]], [t1["file_id"], LOSSLESS]]


def test_resolve_file_move_refuses_what_names_no_file_in_the_words_of_each_case(tmp_path, monkeypatch):
    paths = make_root(tmp_path)
    choose_music(tmp_path, monkeypatch)
    api = bind.default()
    state = library.load_state(paths)
    state["tracks"]["local:5"] = {**state["tracks"]["t1"], "path": None, "file_id": None}
    write_state(paths, state)
    for text, message in (("file:999", words.NO_FILE_ID.format(file="file:999")),
                          ("/no/such/file.aiff", words.NO_TRACK_FILE.format(path="/no/such/file.aiff")),
                          ("qobuz:404", words.NO_SONG.format(key="qobuz:404")),
                          ("local:5", words.SONG_NO_FILE.format(key="local:5"))):
        answer = api.resolve("file_move", [text])
        assert (answer["ok"], answer["outcome"], answer["reason"], answer["message"]) == (False, "bad_args", "unknown_id", message), text
    assert api.resolve("file_move", ["aiff:3"])["reason"] == "bad_id_kind"
    assert api.resolve("track", ["/no/such/file.aiff"])["message"] == words.NO_TRACK_FILE.format(path="/no/such/file.aiff")


@pytest.mark.parametrize("text, pair", [("A=B", ["A", "B"]), ("A = B", ["A", "B"]), ("A=B=C", ["A", "B=C"]),
                                         ("Cafe\u0301=Caf\u00e9", ["Caf\u00e9", "Caf\u00e9"])])
def test_resolve_folder_rename_splits_at_the_first_equals_sign(text, pair, tmp_path, monkeypatch):
    make_root(tmp_path)
    choose_music(tmp_path, monkeypatch)
    assert bind.default().resolve("folder_rename", [text])["resolved"] == [pair]


@pytest.mark.parametrize("text", ["A", "=B", "A=", " = ", ""])
def test_resolve_folder_rename_refuses_a_missing_side_or_sign(text, tmp_path, monkeypatch):
    make_root(tmp_path)
    choose_music(tmp_path, monkeypatch)
    answer = bind.default().resolve("folder_rename", [text])
    assert (answer["outcome"], answer["reason"], answer["message"]) == ("bad_args", "usage", words.BAD_FOLDER_RENAME)


def test_resolve_refuses_what_it_cannot_make_an_id_of(tmp_path, monkeypatch):
    make_root(tmp_path)
    choose_music(tmp_path, monkeypatch)
    api = bind.default()
    for text in ("/no/such/file.aiff", "hello", "aiff:3", "-"):
        answer = api.resolve("track", [text])
        assert (answer["ok"], answer["outcome"]) == (False, "bad_args"), text
        assert answer["reason"] in ("unknown_id", "bad_id_kind")
    assert api.resolve("nonsense", ["x"])["outcome"] == "failed"
    assert api.resolve("track", [])["resolved"] == []


def test_resolve_of_a_path_needs_the_library(capsys):
    answer = bind.default().resolve("track", ["/some/file.aiff"])
    assert (answer["ok"], answer["reason"]) == (False, "no_library")
    assert bind.default().resolve("track", ["local:3"])["reason"] == "no_library"  # a key is looked up in the records too


def test_call_run_resolves_what_was_typed_and_never_looks_up_itself(tmp_path, monkeypatch):
    paths = make_root(tmp_path)
    choose_music(tmp_path, monkeypatch)
    entry = replace(catalog.by_method("track")[0], planned=None)  # `track show` as if it were built
    env = call.run(entry, {"track_id": str(paths.root / LOSSLESS)}, parser.Flags())
    assert env["command"] == "track show" and env["outcome"] == "ok" and env["data"]["track"]["track_id"] == "t1"
    env = call.run(entry, {"track_id": "/no/such/file"}, parser.Flags())
    assert (env["outcome"], env["reason"]) == ("bad_args", "unknown_id") and env["command"] == "track show"


# --- call <method> ---

def test_call_equals_the_noun_verb_form(capsys):
    _, direct = run_json(["rekordbox", "status", "--json"], capsys)
    code, called = run_json(["call", "rekordbox_status", "--json"], capsys)
    assert code == 0 and called == direct and called["command"] == "rekordbox status"
    code, called = run_json(["call", "rekordbox_status", "--args", "{}", "--json"], capsys)
    assert called == direct
    code, out, err = run(["call", "rekordbox_status"], capsys)
    assert code == 0 and out.splitlines()[0] == "no rekordbox library on this Mac"


def test_call_reads_its_arguments_from_stdin(monkeypatch, capsys):
    import io
    monkeypatch.setattr("sys.stdin", io.StringIO("{}"))
    code, env = run_json(["call", "rekordbox_status", "--args", "-", "--json"], capsys)
    assert code == 0 and env["outcome"] == "ok"


@pytest.mark.parametrize("argv,message", [
    (["call", "quit"], "closes the window"),
    (["call", "pick_folder"], "dialog"),
    (["call", "retry_music_folder"], "starts watching it"),
    (["call", "media_url"], "not offered"),
    (["call", "no_such_method"], "no method"),
    (["call", "rekordbox_status", "--args", "{\"nope\": 1}"], "no argument nope"),
    (["call", "rekordbox_status", "--args", "not json"], "not JSON"),
    (["call", "rekordbox_status", "--password-stdin"], "takes no password"),
    (["call", "never_download", "--args", "{\"track_ids\": [\"a\"]}"], "needs never"),
])
def test_call_refuses_what_is_not_offered_as_bad_args(argv, message, capsys, monkeypatch):
    import io
    monkeypatch.setattr("sys.stdin", io.StringIO("secret\n"))
    code, env = run_json([*argv, "--json"], capsys)
    assert code == 2 and (env["outcome"], env["reason"]) == ("bad_args", "usage"), env
    assert message in env["message"]


def test_call_names_the_entry_its_arguments_pick(capsys):
    from discjockey.cli import call as call_mod
    from discjockey.hub import catalog
    assert call_mod.command_of(call_mod._pick(catalog.by_method("upgrade"), {"mode": "same_track"})) == "upgrade apply"
    code, env = run_json(["call", "upgrade", "--args", "{\"track_ids\": [\"a\"], \"mode\": \"discard\"}", "--json"],
                         capsys)
    assert env["command"] == "upgrade discard"
    code, env = run_json(["call", "todo", "--args", "{\"filter\": \"upgrade_ready\"}", "--json"], capsys)
    assert env["command"] == "upgrade list"


def test_call_of_a_method_whose_row_is_planned_is_bad_args(monkeypatch, capsys):
    """Phase 4 plans no row now: one is made planned here."""
    monkeypatch.setattr(catalog, "ENTRIES", tuple(replace(e, planned="phase 9: test") if e.method == "setup_spotify_login" else e
                                                  for e in catalog.ENTRIES))
    code, env = run_json(["call", "setup_spotify_login", "--json"], capsys)
    assert code == 2 and (env["outcome"], env["reason"]) == ("bad_args", "usage") and "not built yet" in env["message"], env


def test_call_refuses_a_secret_inside_args(capsys):
    code, env = run_json(["call", "setup_qobuz_login", "--args", "{\"email\": \"a@b.c\", \"password\": \"x\"}", "--json"],
                         capsys)
    assert code == EXIT["refused"] == 7 and env["outcome"] == "refused" and "--password-stdin" in env["message"]
    assert "\"x\"" not in json.dumps(env)


def test_call_and_noun_verb_refuse_without_yes(monkeypatch):
    save_settings(library.SupportPaths(support=library.support_dir()).settings_file, Settings(accounts={"youtube": Account("chrome", 30)}))
    entry = replace(catalog.by_method("setup_forget_account")[0], planned=None, kind="B")  # needs --yes, no dry run; a login to forget
    env = call.run(entry, {"service": "youtube"}, parser.Flags())
    assert (env["outcome"], env["reason"]) == ("refused", "needs_yes") and env["command"] == "login sign-out"
    monkeypatch.setattr(catalog, "ENTRIES", (entry,))
    flags = parser.Flags()
    env = call.run_method("setup_forget_account", {"service": "youtube"}, flags)
    assert env["reason"] == "needs_yes"


def test_the_windows_stop_controls_point_to_job_stop(capsys):
    code, env = run_json(["call", "stop", "--json"], capsys)
    assert code == 2 and env["message"] == "stop is the window's Stop safely: use `job stop <job>`."


def test_a_dry_run_on_a_command_without_one_is_bad_args(capsys):
    code, env = run_json(["call", "rekordbox_status", "--dry-run", "--json"], capsys)
    assert code == 2 and "no --dry-run" in env["message"]


def test_a_dry_run_runs_the_entrys_dry_run_method(tmp_path, monkeypatch):
    make_root(tmp_path)
    choose_music(tmp_path, monkeypatch)
    entry = replace(catalog.by_method("save_limits")[0], planned=None)
    env = call.run(entry, {"service": "qobuz", "limit": 40}, parser.Flags(dry_run=True))
    assert env["command"] == "limits set" and env["outcome"] == "ok" and env["data"]["limit"] == 40


# --- the old commands keep their words ---

@pytest.mark.parametrize("argv", [["update"], ["update", "--yes"]])
def test_update_is_gone_and_says_where_it_went(argv, capsys):
    """The old word is no command: `bad_args` (exit 2) with the words of its replacement, and nothing is looked at."""
    code, env = run_json([*argv, "--json"], capsys)
    assert code == 2 and (env["outcome"], env["reason"]) == ("bad_args", "usage"), env
    assert env["message"] == parser.MOVED[("update",)].text and "tools update" in env["message"]
    assert env["next"] == [{"run": cmd("tools update"), "why": "what `update` was"}]


def test_a_removed_word_whose_replacement_needs_more_has_no_next_line():
    """Only a word that is replaced by one line that runs as it stands carries it as `next`."""
    assert {words: moved.run for words, moved in parser.MOVED.items() if moved.run} == {("update",): "tools update", ("setup",): "setup status"}


def test_the_support_folder_of_a_test_is_a_scratch_folder():
    assert "Application Support" not in str(library.support_dir())


def test_a_test_cannot_open_a_real_app_or_page(tmp_path):
    """conftest's guard (C-18): the opener the command line binds (`Services()`) and the calls under it refuse."""
    import subprocess
    import webbrowser
    from discjockey.hub.api import Services
    missing = tmp_path / "nothing-here"
    for call_ in (lambda: subprocess.run(["open", str(missing)], check=False),
                  lambda: subprocess.run(["open", "-R", str(missing)], check=False),
                  lambda: Services().open_path(missing), lambda: Services().reveal(missing),
                  lambda: webbrowser.get()):
        with pytest.raises(AssertionError, match="stub the opener"):
            call_()
    assert subprocess.run(["echo", "hi"], capture_output=True, text=True).stdout == "hi\n"  # other commands run


# --- the generic printer and the page framework ---

def test_the_generic_page_prints_words_for_facts_and_every_field_with_verbose():
    from discjockey.cli.render import generic, layout
    payload = {"cutoff_hz": 16000, "cutoff_hz_text": "FAKE · 16.0 kHz", "running": True, "path": None,
               "tags": ["a", "b"], "inner": {"depth": 2, "deeper": {"x": 1}},
               "rows": [{"id": 1, "name": "One"}, {"id": 2, "name": "Two", "extra": "yes"}]}
    plain = layout.render(generic.page(payload, message="Done."))
    assert plain.splitlines()[0] == "Done."
    assert "FAKE · 16.0 kHz" in plain and "16000" not in plain  # the words stand for the raw fact
    assert "Running  yes" in plain or "Running" in plain
    assert "Inner › Deeper" in plain and "2 of 2 shown" in plain
    verbose = layout.render(generic.page(payload, verbose=True))
    assert all(leaf in verbose for leaf in generic.leaves(payload))
    assert "16000" in verbose


def _track_page(track: dict, **kwargs) -> dict[str, list[str]]:
    """The track page's blocks, each by its first line (the song, "Id", a section's heading)."""
    from discjockey.cli.render import layout
    from discjockey.cli.render import track as track_render
    blocks = [b.splitlines() for b in layout.render(track_render.page({"track": track}, **kwargs)).split("\n\n")]
    return {("Head" if b[0].startswith("Id ") else b[0]): b[1:] for b in blocks}


SONG = {"track_id": "t1", "artist": "Example Artist", "title": "Example Song", "folder": "Example_Folder",
        "path": "Library/Example_Folder/a.aiff", "actions": [], "decision": None, "upgrade": None, "in_todo": False}
UPGRADE = {"what": "lossless version", "quality_line": "Qobuz FLAC", "cue_text": "matches exactly, cues stay",
           "swap_how": "in_place"}


def test_the_track_page_of_a_check_says_its_steps_once_and_what_waits_behind_it():
    from discjockey.cli.render import generic
    check = {"reason": "swapped", "text": "Reload Tag, then look.", "person_steps": [
        {"id": "step:reload_tag", "say": "Reload Tag, then look.", "then": "check done t1"}]}
    item = {**{k: SONG[k] for k in ("track_id", "artist", "title", "folder")}, "group": "rekordbox_check",
            "detail": "Reload Tag", "check": check}
    song = {**SONG, "decision": {"kind": "check", "item_id": "t1", "item": item, "buttons": {"undo": None}},
            "upgrade": UPGRADE}
    page = _track_page(song)
    assert list(page) == ["Example Artist - Example Song", "Head", "Current file", "Waiting for you",
                          "Waiting after that"]
    assert [line.split(None, 1)[0] for line in page["Waiting for you"]] == ["Check", "1", "Then"]
    text = "\n".join(line for block in page.values() for line in block)
    assert text.count("Reload Tag, then look.") == 1 and text.count("Example_Folder/") == 1
    for raw in ("rekordbox_check", "step:", "swapped", "in_place", "none"):
        assert raw not in text
    assert any(line.startswith("Better version  lossless version · Qobuz FLAC") for line in page["Waiting after that"])
    assert "In To-do" not in text  # "no" beside what waits for the person would mislead
    from discjockey.cli.render import layout, track
    verbose = layout.render(track.page({"track": song}, verbose=True))
    assert all(leaf in verbose for leaf in generic.leaves(song))


def test_the_track_page_of_a_check_says_what_was_replaced_and_what_was_kept():
    check = {"text": "Look at it.", "person_steps": [], "in_rekordbox": True,
             "rekordbox_text": "Kept your own title in rekordbox"}
    replaced = {"title_text": "Replaced with lossless", "since_text": "today", "undo_text": "Undo puts it back.",
                "files": [{"what": "file", "name_text": "New AIFF, lossless", "where_text": "in Library/A"},
                          {"what": "folder", "name_text": "Your old file", "where_text": "in Superseded/A"}]}
    decision = {"kind": "check", "item_id": "t1", "item": {"detail": "analyse again", "check": check},
                "replaced": replaced, "buttons": {"undo": None}}
    page = _track_page({**SONG, "decision": decision})
    assert [line.split("  ")[0] for line in page["Waiting for you"]][-1] == "Note"
    lines = [[part.strip() for part in line.split("  ") if part] for line in page["Replaced with lossless · today"]]
    assert lines == [["New AIFF, lossless", "in Library/A"], ["Your old file", "in Superseded/A"],
                     ["To go back", "Undo puts it back."]]
    # Undo's line stands where the check can be undone: the button's words and the line to type
    decision["buttons"] = {"undo": {"label": "Undo the replace", "command": "track undo t1"}}
    last = _track_page({**SONG, "decision": decision})["Waiting for you"][-1]
    assert [part.strip() for part in last.split("  ") if part] == ["Undo the replace", "track undo t1"]
    decision["buttons"] = {"undo": None}
    # a file rekordbox doesn't have: the instruction says so, no second line
    decision["item"]["check"] = {**check, "in_rekordbox": False}
    decision["replaced"] = {**replaced, "since_text": None, "undo_text": None}
    page = _track_page({**SONG, "decision": decision})
    assert "Note" not in [line.split("  ")[0] for line in page["Waiting for you"]]
    assert len(page["Replaced with lossless"]) == 2


def test_the_check_list_says_what_was_kept_also_of_a_batchs_songs():
    from discjockey.cli.render import layout, todo
    song = {"track_id": "t1", "artist": "A", "title": "T", "check": {
        "reason": "swapped", "moved": False, "reload_tag": False, "text": "Look.", "in_rekordbox": True,
        "rekordbox_text": "Kept your own title in rekordbox"}}
    batch = {"track_id": "batch:1", "check": {"text": "Look.", "in_rekordbox": False},
             "batch": {"aiff_id": "aiff:1", "size": 1, "tracks": [song]}}
    group = {"key": "rekordbox_check", "label": "Check in rekordbox", "items": [batch]}
    text = layout.render(todo.page({"groups": [group]}))
    assert "Note" in text and text.count("Kept your own title in rekordbox") == 1
    row = next(line for line in text.splitlines() if line.startswith("aiff:1 ")).rstrip()
    assert row.endswith("before your next gig.") and "Look." not in row  # the card's steps, and an empty note cell
    group["items"] = [{**song, "check": {**song["check"], "in_rekordbox": False}}]
    text = layout.render(todo.page({"groups": [group]}))
    assert "Kept your own" not in text and "What to do" in text
    assert not any(line.rstrip().endswith("Note") for line in text.splitlines())


def test_a_check_that_leaves_no_step_shows_its_own_instruction():
    item = {"detail": "Reload Tag", "check": {"text": "Look at it.", "person_steps": []}}
    decision = {"kind": "check", "item_id": "t1", "item": item, "buttons": {"undo": None}}
    page = _track_page({**SONG, "decision": decision})
    assert [line.split(None, 1) for line in page["Waiting for you"]][1] == ["Do", "Look at it."]


def test_the_track_page_says_where_a_bought_file_goes_only_beside_its_button():
    song = {**SONG, "bought_name": "/x/Song.wav", "bought_name_text": "Library/A/Artist – Song"}
    action = {"id": "add_bought_file", "label": "Get a lossless file", "command": "discjockey version add-file t1 PATH"}
    offered = _track_page({**song, "actions": [action]})["Current file"]
    assert any(line.split("  ")[0] == "A bought file goes to" and line.endswith("Library/A/Artist – Song")
               for line in offered)
    assert not any("bought file goes" in line for line in _track_page(song)["Current file"])
    from discjockey.cli.render import layout, track
    assert "Library/A/Artist – Song" in layout.render(track.page({"track": song}, verbose=True))  # every fact


def test_the_track_page_shows_the_aiff_card_only_beside_its_button_and_what_the_cdjs_refuse_always():
    from discjockey.hub import views
    answer = {"action": "convert", "why_not": None, "kind": "mp3", "from": "MP3 · 320 kbps", "to": "AIFF · 16-bit",
              "name_now": "a.mp3", "new_name": "b.aiff", "bytes": 35_000_000, "lossy": True,
              "cdj": {"short": "MP3", "words": "The CDJ-2000NXS2 can't play it."}}
    aiff = views.aiff_card(answer, "ready", True)
    button = {"id": "convert", "label": "Convert to AIFF", "tip_text": None, "primary": True, "blocked": False,
              "blocked_text": None, "command": "aiff convert t1"}
    page = _track_page({**SONG, "aiff": aiff, "actions": [button]})
    assert [line.split(None, 1) for line in page["AIFF"]] == [
        ["Now", "MP3 · 320 kbps"], ["Becomes", "AIFF · 16-bit"], ["Name", "a.mp3 → b.aiff"],
        ["Space", "+35 MB; your original goes to Superseded/"],
        ["Will", "Your track keeps its cues, playlists and history"], ["First", "Quit rekordbox before you start"],
        ["Note", "An AIFF made from this sounds the same and takes 5–10 times the space."],
        ["CDJs", "The CDJ-2000NXS2 can't play it."]]
    assert [line.split("  ")[0] for line in _track_page({**SONG, "aiff": aiff})["AIFF"]] == ["CDJs"]
    assert "AIFF" not in _track_page({**SONG, "aiff": views.aiff_card({**answer, "cdj": None}, "ready", False)})


def test_the_track_page_names_a_file_that_keeps_its_name_once():
    from discjockey.hub import views
    aiff = views.aiff_card({"action": "rename", "why_not": "rename_blocked", "kind": "name", "from": "AIFF",
                            "to": None, "name_now": "a.aiff", "new_name": None, "bytes": 0, "lossy": False,
                            "cdj": None}, "ready", False)
    button = {"id": "rename", "label": "Give it its clean name", "tip_text": None, "primary": True, "blocked": True,
              "blocked_text": "Every name is taken.", "command": "aiff rename t1"}
    assert [line.split(None, 1) for line in _track_page({**SONG, "aiff": aiff, "actions": [button]})["AIFF"]] == [
        ["Name", "a.aiff"]]


def test_the_track_page_heads_a_song_that_waits_as_the_window_does():
    from discjockey.cli.render import layout, track
    song = {**SONG, "path": None, "quality_label": "NOT FOUND", "quality_text": "no file yet",
            "wait_mark": {"tone": "quiet", "text": "Waiting", "tip_text": "Downloads at the next sync"}}
    page = _track_page(song)
    assert [line.split(None, 1) for line in page["Head"][:2]] == [["Rating", "Waiting · no file yet"],
                                                                 ["Status", "Downloads at the next sync"]]
    assert "NOT FOUND" not in "\n".join(line for block in page.values() for line in block)
    assert "quiet" in layout.render(track.page({"track": song}, verbose=True))  # `--verbose` keeps every fact


def test_the_track_page_leaves_empty_fields_to_verbose_and_prints_a_field_it_has_no_row_for():
    page = _track_page({**SONG, "isrc": None, "free_downloads": [], "duration_s": 0.0, "brand_new": "a fact"})
    assert page["More"] == ["Brand new  a fact"]
    assert not [line for block in page.values() for line in block if line.startswith(("ISRC", "Length"))]


def test_a_free_download_says_what_it_is_once_on_the_track_page():
    from discjockey import words
    found = {"url": "https://hypeddit.com/a/b", "host": "hypeddit.com", "direct": False, "title": "Song (Free DL)",
             "uploader": "Artist", "hint_text": words.free_hint(False)}
    plain, = [b for k, b in _track_page({**SONG, "free_downloads": [found]}).items() if k.endswith("Free downloads")]
    assert plain[0].split() == ["Url", "Host", "Title", "Uploader", "About"] and words.free_hint(False) in plain[1]
    verbose, = [b for k, b in _track_page({**SONG, "free_downloads": [found]}, verbose=True).items()
                if k.endswith("Free downloads")]
    assert "Direct" in verbose[0].split() and "no" in verbose[1].split()


def test_a_reports_pages_say_how_the_run_ended_in_words():
    from discjockey.cli.render import layout, report
    from discjockey.hub import views
    data = {"started": "2026-10-19T21:47:00", "exit_code": 1, "results": [], "crashed": "the report's note"}
    run = views.run_detail("2026-10-19_214700", data, {"tracks": {}, "files": {}}, date(2026, 10, 20))
    shown = layout.render(report.page({"run": run}))
    assert "Sync didn't finish" in shown and "State" not in shown and "Sync rest" not in shown
    assert "The sync stopped unexpectedly. Everything done up to then is saved" in " ".join(shown.split())
    listed = layout.render(report.page({"runs": views.runs([("2026-10-19_214700", data)], date(2026, 10, 20))}))
    assert "Sync didn't finish" in listed and "crashed" not in listed
    everything = layout.render(report.page({"run": run}, verbose=True))
    assert "crashed" in everything and "Sync rest" in everything


def test_a_reports_notes_are_lines_under_its_head_and_say_nothing_twice():
    from discjockey.cli.render import layout, report
    from discjockey.hub import views
    block = {"done": 2, "refused": 0, "results": []}
    data = {"started": "2026-10-19T21:47:00", "exit_code": 0, "auto_upgrade": block,
            "results": [{"section": "checked", "folder": "A", "artist": "X", "title": "a", "track_id": "a",
                         "note": "no better version found yet"}]}
    run = views.run_detail("2026-10-19_214700", data, {"tracks": {}, "files": {}}, date(2026, 10, 20))
    line = run["auto_upgrade"]["line"]
    blocks = layout.render(report.page({"run": run})).split("\n\n")
    assert blocks[0].startswith("Run\n")
    assert blocks[1] == f"Run › Notes\n{line}\n1 track checked, nothing better yet"
    assert "\n\n".join(blocks).count(line) == 1


def test_a_rev_prints_only_with_verbose_in_rows_and_in_table_columns():
    from discjockey.cli.render import generic, layout
    payload = {"rev": "0123456789", "artist": "A",
               "rows": [{"track_id": "t1", "rev": "abcdef0123", "title": "One"}]}
    plain = layout.render(generic.page(payload))
    assert "0123456789" not in plain and "abcdef0123" not in plain and "One" in plain and "Rev" not in plain
    verbose = layout.render(generic.page(payload, verbose=True))
    assert "0123456789" in verbose and "abcdef0123" in verbose and "Rev" in verbose
    assert [k for k, _ in generic._columns(payload["rows"], False)] == ["track_id", "title"]


def test_the_sync_plan_page_says_a_rows_section_only_where_it_is_not_its_folder():
    from discjockey.cli.render import generic, layout
    row = {"kind": "acquire", "reason": "retry", "why": "retry", "artist": "A", "title": "One", "folder": "Home",
           "to_dir": "Library/Home", "run": 0, "section": "Home", "left_out": False}
    payload = {"groups": [{"key": "acquire:retry", "label": "Not found last time", "actions": [row]}],
               "sections": [{"name": "Home", "marked": True}], "presets": [], "default_how_many": None}
    plain = layout.render(generic.page(payload))
    # `why` is the kind and reason again, `sections` the window's drawing order, the section the folder again
    assert "Left out" in plain and not any(w in plain for w in ("Why", "Sections", "Marked", "Section"))
    verbose = layout.render(generic.page(payload, verbose=True))
    assert all(leaf in verbose for leaf in generic.leaves(payload))
    moved = {**payload, "groups": [{**payload["groups"][0], "actions": [{**row, "section": "Other list"}]}]}
    assert "Section" in layout.render(generic.page(moved)) and "Other list" in layout.render(generic.page(moved))


def test_a_job_s_progress_page_labels_the_words_that_stand_for_no_other_field():
    from discjockey.cli.render import generic, layout
    progress = {"from_text": "Qobuz · found by ISRC", "position_text": "4 of 6", "left_text": "~25 min left"}
    plain = layout.render(generic.page({"progress": progress}))
    assert all(label in plain for label in ("From", "Position", "Time left"))
    assert not any(w in plain for w in ("From text", "Position text", "Left text"))
    assert "~25 min left" in plain


def test_an_aiff_plan_s_title_over_the_files_left_is_no_time():
    from discjockey.cli.render import generic, layout
    plan = dict.fromkeys(generic.AIFF_PLAN_KEYS)
    plan.update(scope={"label": "All"}, items=[], skipped=[], waiting=[])
    plan["left_text"] = "3 left as they are"
    assert "left as they are" not in layout.render(generic.page(plan))  # the songs are listed and counted below
    verbose = layout.render(generic.page(plan, verbose=True))
    assert "Left text" in verbose and "Time left" not in verbose


def test_the_sync_plan_page_prints_the_notes_and_not_the_windows_lines_about_its_own_switches():
    from discjockey.cli.render import generic, layout
    payload = {"presets": [], "default_how_many": None, "sections": [], "notes": ["Two songs share a file."],
               "notes_text": "1 note", "limits_text": "60 a day", "up_to_date_text": "1 playlist · 2 tracks",
               "left_out_text": "4 more tracks left out",
               "left_out_where_text": "Playlists you switched off on the left."}
    plain = layout.render(generic.page(payload))
    assert "Two songs share a file." in plain and "Left out" in plain and "4 more tracks left out" in plain
    assert not any(w in plain for w in ("1 note", "a day", "1 playlist", "on the left"))
    verbose = layout.render(generic.page(payload, verbose=True))
    assert all(leaf in verbose for leaf in generic.leaves(payload))


def test_the_sync_plan_page_says_the_note_under_start_that_holds():
    from discjockey.cli.render import generic, layout
    from discjockey.hub import views
    notes = views.start_notes(True, 2, {"closed": "One song gets it.", "open": "One song gets it, once closed."})
    block = {"on": True, "ready": 2, "places": 1,
             "place_notes": {"closed": "One song gets it.", "open": "One song gets it, once closed."},
             "notes": notes, "start_note": views.note_line(notes["closed"])}
    plain = layout.render(generic.page({"auto_upgrade": block}))
    # one line for rekordbox as it is now; the sentences of the other states are the window's to pick from
    assert f"Start note  {block['start_note']}" in plain
    assert not any(w in plain for w in ("rekordbox is open", "once closed", "Notes", "Unknown", "Tone"))
    verbose = layout.render(generic.page({"auto_upgrade": block}, verbose=True))
    assert all(leaf in verbose for leaf in generic.leaves(block))


def test_the_windows_words_of_a_problem_print_only_with_verbose():
    from discjockey.cli.render import generic, layout
    from discjockey.hub import jobs
    finished = jobs.event_dict(jobs.JobFinished("job:1", "sync", False, "not_set_up", "Connect Qobuz first.", None, "qobuz"))
    done = jobs.event_dict(jobs.JobFinished("job:2", "sync", True, None, "", None))
    payload = {"events": [finished, done], "finished": finished}  # as `job show` and `call job_events` carry them
    plain = layout.render(generic.page(payload))
    assert "Said" not in plain and "isn't connected" not in plain and "Connect Qobuz first." in plain
    verbose = layout.render(generic.page(payload, verbose=True))
    assert all(leaf in verbose for leaf in generic.leaves(payload))


def test_a_read_status_says_why_reading_is_off_once():
    from discjockey.cli.render import generic, layout
    from discjockey.hub import views
    off = [{"service": "qobuz", "name": "Qobuz", "connected": False}]
    words = views.read_words("not_set_up", "qobuz", "Connect Qobuz first.", off, False, [("Picks", "qobuz")])
    stored = {"problem": "not_set_up", "message": "Connect Qobuz first.", **words}
    plain = layout.render(generic.page(stored))
    assert plain.count("Connect Qobuz first.") == 1 and "Said" not in plain
    assert "Login block  Picks isn't read until Qobuz is connected." in plain  # which playlists wait: said nowhere else
    fresh = {"problem": None, "message": "", **views.read_words(None, None, "", off, False)}
    assert "Blocked      Connect Qobuz first." in layout.render(generic.page(fresh))  # aligned under "Login block"
    free = {"problem": None, "message": "", **views.read_words(None, None, "", [], False)}
    assert "Blocked  no" in layout.render(generic.page(free)) and "Login block" not in layout.render(generic.page(free))
    verbose = layout.render(generic.page(stored, verbose=True))
    assert all(leaf in verbose for leaf in generic.leaves(stored))


def test_a_collections_tooltip_prints_only_with_verbose_and_a_buttons_stays():
    from discjockey.cli.render import generic, layout
    button = {"id": "make_aiff", "label": "Make AIFF…", "tip_text": "Make all lossless files AIFF", "primary": False,
              "blocked": False, "blocked_text": None, "command": "discjockey aiff plan"}
    payload = {"playlists": [{"name": "A", "target": "playlist:x", "tip_text": "A\nQobuz playlist · 2 songs"}],
               "favourites": [{"key": "playlist:x", "tip_text": "A\nQobuz playlist · 2 songs"}], "actions": [button]}
    plain = layout.render(generic.page(payload))
    assert "Qobuz playlist" not in plain and "Make all lossless files AIFF" in plain
    assert "Action     What it does                  Command" in plain and "Make AIFF " in plain and "…" not in plain
    verbose = layout.render(generic.page(payload, verbose=True))
    assert "A · Qobuz playlist · 2 songs" in verbose  # a tooltip's lines stay one line of the table
    assert all(leaf in verbose for leaf in generic.leaves(payload))


def test_a_blocked_button_says_why_and_the_other_buttons_say_nothing():
    from discjockey.cli.render import generic, layout
    button = {"id": "convert", "label": "Convert to AIFF", "tip_text": None, "primary": True, "blocked": False,
              "blocked_text": None, "command": "aiff convert t1"}
    held = {**button, "id": "rename", "label": "Give it its clean name", "blocked": True,
            "blocked_text": "Close rekordbox first."}
    lines = layout.render(generic.page({"actions": [button, held]})).splitlines()
    assert lines[1].split() == ["Action", "Blocked", "Command"]
    assert lines[2].split() == ["Convert", "to", "AIFF", "aiff", "convert", "t1"]
    assert "Close rekordbox first." in lines[3]


def test_a_rows_state_prints_as_its_words_and_its_dimming_only_with_verbose():
    from discjockey.cli.render import generic, layout
    row = {"name": "Vinyl", "path": "/Volumes/Example Drive/Vinyl", "state": "offline",
           "state_text": "Offline: connect the drive", "dim": True, "dim_text": "switched off"}
    plain = layout.render(generic.page({"watched": [row], "todo": 2}))
    assert "To-do  2" in plain and "State" in plain and "Offline: connect the drive" in plain
    assert "State text" not in plain and "Dim" not in plain and "switched off" not in plain
    verbose = layout.render(generic.page({"watched": [row]}, verbose=True))
    assert all(leaf in verbose for leaf in generic.leaves(row))


def test_what_a_collections_row_offers_the_window_prints_only_with_verbose():
    from discjockey.cli.render import generic, layout
    row = {"name": "Hard", "target": "folder:/m/Sets/Hard", "favourite": False, "reveal_path": "/m/Sets/Hard",
           "around": [{"target": "folder:/m/Sets", "name": "Sets"}], "search_words": "Albums Aphex"}
    plain = layout.render(generic.page({"crates": [row]}))
    for words in ("Favourite", "Reveal path", "Around", "Search words", "Albums Aphex"):
        assert words not in plain
    # the key says the folder's path again where the row has it, and is the address where it does not
    assert "Target" in plain and "Target" not in layout.render(generic.page({"crates": [{**row, "path": "/m/Sets/Hard"}]}))
    verbose = layout.render(generic.page({"crates": [row]}, verbose=True))
    assert all(leaf in verbose for leaf in generic.leaves(row))


def test_the_generic_page_lists_page_by_limit_and_offset_and_a_text_twin_is_never_the_headline():
    from discjockey.cli.render import generic, layout
    rows = [{"n": i} for i in range(5)]
    page = generic.page({"headline": "Five rows.", "rows": rows}, limit=2, offset=1)
    text = layout.render(page)
    assert text.splitlines()[0] == "Five rows."
    assert "2 of 5 shown · --limit 0 for all" in text and text.splitlines()[-3:-1] == ["1", "2"]
    assert "5 of 5 shown" in layout.render(generic.page({"rows": rows}, limit=0))
    ready = generic.page({"state_text": "Ready.", "state": "ready"})  # one fact's words are a row, not the page's verdict
    assert ready.headline is None and [(r.label, r.value) for r in ready.sections[0].rows] == [("State", "Ready.")]


def test_the_generic_page_headline_is_message_then_headline_then_text_and_is_not_repeated():
    from discjockey.cli.render import generic, layout
    page = generic.page({"state_text": "A", "text": "B"})
    assert page.headline == "B"
    lines = layout.render(page).splitlines()
    assert lines[0] == "B" and lines.count("B") == 1 and not [line for line in lines[1:] if line.startswith("Text")]


def test_a_fact_whose_words_are_null_prints_itself_and_the_first_text_field_is_still_a_row():
    from discjockey.cli.render import generic, layout
    plain = layout.render(generic.page({"days_to_load": 0, "days_to_load_text": "nothing to load", "blocked": False,
                                        "blocked_text": None, "off": None, "off_text": None}))
    lines = plain.splitlines()
    assert lines[0] == "Days to load  nothing to load"  # a row, not the headline: the page has none
    assert "Blocked       no" in lines and "Off           none" in lines  # one row each, the fact when it has no words
    assert "Days to load  0" not in plain and "Blocked  none" not in plain and "blocked_text" not in plain.lower()
    table = layout.render(generic.page({"rows": [{"n": 1, "n_text": "one", "b": False, "b_text": None},
                                                 {"n": 2, "n_text": None, "b": True, "b_text": None}]}))
    assert [line.split() for line in table.splitlines()[1:4]] == [["N", "B"], ["one", "no"], ["2", "yes"]]


def test_a_todo_items_row_words_say_again_what_its_columns_say_so_only_verbose_prints_them():
    from discjockey.cli.render import generic, layout
    item = {"track_id": "t1", "artist": "X", "folder": "F", "quality_label": "LOSSLESS", "item_key": "weak/t1",
            "name": "X – Y", "sub": "F · d", "badge": {"tone": "lossless", "text": "LOSSLESS"}}
    plain = layout.render(generic.page({"items": [item]}))
    assert "Track id" in plain and not any(word in plain for word in ("Item key", "Name", "Sub", "Badge", "weak/t1", "X – Y"))
    assert "Item key" not in layout.render(generic.page({"item": item}))
    full = layout.render(generic.page({"items": [item]}, verbose=True))
    assert all(word in full for word in ("Item key", "Name", "Sub", "Badge tone", "X – Y"))
    assert "Name" in layout.render(generic.page({"items": [{"name": "Safari"}]}))  # `name` says other things elsewhere


def test_what_a_row_carries_nested_prints_under_its_table_never_as_one_cell():
    from discjockey.cli.render import generic, layout
    payload = {"routes": [{"from": "A", "to": "B", "tracks": [{"track_id": "t3", "artist": "X", "note_text": None},
                                                               {"track_id": "t4", "artist": "Y", "note_text": "gone"}]},
                          {"from": "C", "to": "D", "tracks": []}],
               "rows": [{"folder": "A", "confirm": {"title": "Remove?", "more": {"tone": "danger"}}, "n": 1}]}
    text = layout.render(generic.page(payload, verbose=True))
    assert "track_id: " not in text and "title: " not in text  # no `key: value` dump in a cell
    assert "Routes › A · B › Tracks" in text and "Rows › A › Confirm" in text
    assert "\nFrom  To  \n" not in text and text.count("t3") == 1 and "2 of 2 shown" in text
    lines = text.splitlines()
    assert lines[lines.index("Routes › A · B › Tracks") + 1].split() == ["Track", "id", "Artist", "Note", "text"]
    assert "Routes › C · D › Tracks" not in text  # an empty list has no leaf
    assert all(leaf in text for leaf in generic.leaves(payload))
    assert "Routes › A · B › Tracks" in layout.render(generic.page(payload, limit=1)) and "C · D" not in layout.render(
        generic.page(payload, limit=1))  # the paging is the table's: the second row's nested part goes with it


def test_a_column_some_rows_nest_says_below_and_a_long_word_does_not_name_a_row():
    from discjockey.cli.render import generic, layout
    rows = [{"name": "One", "link": "https://example.org/" + "x" * 40, "next": [{"run": "go"}]},
            {"name": "Two", "link": "l", "next": None}]
    text = layout.render(generic.page({"rows": rows}))
    lines = text.splitlines()
    assert lines[1].split() == ["Name", "Link", "Next"] and lines[2].split()[-1] == "below" and lines[3].split()[-1] == "none"
    assert "Rows › One › Next\nRun\ngo" in text  # the link is too long to name the row


def test_the_headline_is_the_field_the_shape_marks_and_is_not_a_row_too():
    from discjockey.cli import render
    from discjockey.cli.render import generic, layout
    payload = {"state": "none", "state_text": "no library", "running": False}
    assert generic.page(payload).headline is None  # an unmarked `_text` is a row
    marked = generic.page(payload, headline_key="state_text")
    assert marked.headline == "no library" and [r.label for r in marked.sections[0].rows] == ["Running"]
    assert layout.render(generic.page(payload, message="Said.", headline_key="state_text")).startswith("Said.")  # a message wins
    assert render.headline_key("status") == "ready_text" and render.headline_key("doctor") is None and render.headline_key("rekordbox status") == "state_text"
    assert render.headline_key("rekordbox status", dry_run=True) is None and render.headline_key("nothing here") is None
    assert render.page_for("rekordbox status")({"state_text": "x", "running": False}).headline == "x"


def test_an_object_of_scalars_is_prefixed_columns_and_only_deeper_nesting_is_a_section():
    from discjockey.cli.render import generic, layout
    payload = {"rows": [{"name": "One", "removal": {"action": "trash", "label": "Move"}, "link": {"url": "u", "label": "L"},
                         "pair": {"files": [{"id": 1}], "why": "same"}},
                        {"name": "Two", "removal": None, "link": {"url": "v"}, "pair": {"files": [{"id": 2}], "why": "x"}}]}
    text = layout.render(generic.page(payload, verbose=True))
    header = text.splitlines()[1].split("  ")
    assert [h.strip() for h in header if h.strip()] == ["Name", "Removal action", "Removal label", "Link url", "Link label"]
    assert text.splitlines()[2].split() == ["One", "trash", "Move", "u", "L"]
    assert text.splitlines()[3].split() == ["Two", "none", "v"]  # no object: the value in its first column; none in a key it lacks
    assert "Rows › One › Removal" not in text and "Rows › One › Pair" in text and "Rows › Two › Pair › Files" in text
    assert all(leaf in text for leaf in generic.leaves(payload))
    twin = {"rows": [{"n": 1, "info": {"hint": 5, "hint_text": "five"}}]}
    assert layout.render(generic.page(twin)).splitlines()[1:3] == ["N  Info hint", "1  five"]  # the words stand for the fact


def test_rest_prints_what_a_hand_page_did_not_place_under_more():
    from discjockey.cli.render import generic, layout
    sections = generic.rest({"a": 1, "b": 2, "c": [{"x": 1}]}, {"a"})
    text = layout.render(layout.Page("Hand page", sections))
    assert "More" in text and "B  2" in text and "A  1" not in text and "More › C" in text


def test_colour_only_on_a_terminal_that_wants_it():
    import io
    from discjockey.cli.render import layout

    class Tty(io.StringIO):
        def isatty(self):
            return True
    assert layout.use_color(Tty(), environ={}) is True
    assert layout.use_color(Tty(), no_color=True, environ={}) is False
    assert layout.use_color(Tty(), environ={"NO_COLOR": "1"}) is False
    assert layout.use_color(io.StringIO(), environ={}) is False
    assert "\033[1m" in layout.render(layout.Page("Hi"), color=True) and "\033" not in layout.render(layout.Page("Hi"))


def test_a_problem_prints_its_message_and_steps_on_stderr_and_exits_with_its_number(monkeypatch, capsys):
    from discjockey.cli import envelope
    env = envelope.envelope("track hide", "needs_person", reason="rekordbox_open", message="rekordbox is open.",
                            person_steps=[{"id": "step:quit_rekordbox", "say": "Quit rekordbox.", "then": "track hide x"}],
                            next=[{"run": "track hide x", "why": "after that"}])
    assert cli.emit(env, parser.Flags()) == EXIT["needs_person"] == 4
    captured = capsys.readouterr()
    assert captured.out == "" and captured.err.splitlines() == [
        "rekordbox is open.", f"Your turn: Quit rekordbox. Then: {cmd('track hide x')}", f"Next: {cmd('track hide x')}  (after that)"]
    assert cli.emit(env, parser.Flags(json=True)) == 4
    assert json.loads(capsys.readouterr().out)["person_steps"][0]["id"] == "step:quit_rekordbox"


def test_the_command_lines_own_constants_are_defined_once():
    from discjockey.cli.render import generic
    assert parser.HOUSEKEEPING is catalog.HOUSEKEEPING and parser.DEFAULT_LIMIT is generic.DEFAULT_LIMIT
    for name in ("HELP", "WHERE", "APP_OPEN", "APP_INSTALL", "CALL", *("JOB_" + w for w in ("LIST", "SHOW", "FOLLOW", "WAIT", "STOP"))):
        assert getattr(parser, name) in parser.HOUSEKEEPING, name


def test_every_command_the_envelope_names_is_a_full_command_line(monkeypatch, capsys):
    from discjockey.cli import envelope, housekeeping
    path = housekeeping.command_path()
    env = envelope.envelope("sync read", "needs_person", reason="rekordbox_open", message="Open.",
                            person_steps=[{"id": "step:quit_rekordbox", "say": "Quit.", "then": None},
                                          {"id": "step:reload_tag", "say": "Reload.", "then": "check done t1"}],
                            next=[{"run": "sync read", "why": "again"}, {"run": f"{path} job show job:1", "why": "x"}],
                            data={"person_steps": [{"then": "check done t1"}]})
    assert cli.emit(env, parser.Flags(json=True)) == 4
    out = json.loads(capsys.readouterr().out)
    assert [n["run"] for n in out["next"]] == [cmd("sync read"), f"{path} job show job:1"]  # one path, never two
    assert [s["then"] for s in out["person_steps"]] == [None, cmd("check done t1")]
    assert out["data"] == {"person_steps": [{"then": "check done t1"}]}  # data is the bridge's answer, left alone
    # a path with a space (a checkout under "DJ Downloader/") is quoted, once, also where the line already has it
    monkeypatch.setattr(housekeeping, "command_path", lambda: "/Users/x y/bin/discjockey")
    quoted = "'/Users/x y/bin/discjockey'"
    spaced = envelope.envelope("sync read", "ok", next=[{"run": "sync read", "why": "a"}, {"run": f"{quoted} job wait j", "why": "b"}])
    assert cli.runnable(spaced)["next"] == [{"run": f"{quoted} sync read", "why": "a"}, {"run": f"{quoted} job wait j", "why": "b"}]
    from discjockey.cli import follow
    assert follow.first_line("job:1") == f"Job job:1 started (follow: {quoted} job follow job:1)"
    assert follow.running_envelope("job wait", {"id": "job:1", "status": "running"})["next"][0]["run"].startswith(quoted + " job wait")


def test_both_your_turn_lines_start_with_the_one_prefix(monkeypatch, capsys):
    from discjockey.cli import envelope, follow
    monkeypatch.setattr(envelope, "YOUR_TURN", "Over to you: ")
    env = envelope.envelope("track hide", "needs_person", reason="rekordbox_open",
                            person_steps=[{"id": "step:quit_rekordbox", "say": "Quit rekordbox.", "then": None}])
    assert cli.notices(env)[-1] == "Over to you: Quit rekordbox."
    source = Path(follow.__file__).read_text()
    assert "Your turn" not in source and "envelope.YOUR_TURN" in source


def test_the_envelope_rejects_a_word_it_does_not_know():
    from discjockey.cli import envelope
    with pytest.raises(ValueError):
        envelope.envelope("x", "great")
    with pytest.raises(ValueError):
        envelope.envelope("x", "failed", reason="made_up")
    answer = {"ok": False, "kind": "busy", "message": "Busy.", "outcome": "busy", "reason": "library_lock",
              "next": [], "person_steps": [], "data": {"holder": "sync"}}
    env = envelope.from_answer("sync run", answer)
    assert (env["outcome"], env["reason"], env["data"]) == ("busy", "library_lock", {"holder": "sync"})


def test_an_ok_answers_next_and_person_steps_are_the_envelopes_not_data():
    from discjockey.cli import envelope
    step = {"id": "step:connect_drive", "say": "Connect the drive Gig Stick.", "then": None}
    answer = {"ok": True, "rows": [1], "next": [{"run": "doctor", "why": "look further"}], "person_steps": [step]}
    env = envelope.from_answer("status", answer)
    assert (env["outcome"], env["data"]) == ("ok", {"rows": [1]})
    assert env["next"] == [{"run": "doctor", "why": "look further"}] and env["person_steps"] == [step]
    plain = envelope.from_answer("status", {"ok": True, "rows": []})
    assert plain["next"] == [] and plain["person_steps"] == []


# --- `rev` replaces the window's memory of what it showed ---

def test_the_api_keeps_no_memory_of_what_a_page_showed():
    import inspect

    from discjockey.hub.api import HubApi
    assert not any(hasattr(HubApi, name) for name in ("_shown", "_check_shown", "_remember"))
    assert "remember" not in inspect.signature(HubApi.__init__).parameters
    source = inspect.getsource(HubApi)
    assert not re.search(r"\._shown\b|_check_shown|\._remember\b", source)


def test_a_write_checks_the_rev_only_when_it_is_given(tmp_path):
    import hub_helpers
    from discjockey import models
    paths = make_root(tmp_path)
    api, rec = hub_helpers.make_api(paths)
    stale = hub_helpers.wait_job(api, rec, api.hide(["t1"], True, "0123456789"))  # no page showed t1: only the rev counts
    assert (stale.ok, stale.problem) == (False, "changed")
    current = models.rev(library.load_state(paths)["tracks"]["t1"])
    assert hub_helpers.wait_job(api, rec, api.hide(["t1"], True, current)).ok
    assert hub_helpers.wait_job(api, rec, api.hide(["t1"], False)).ok  # no expect: acts on the record as it is


def test_a_parameter_named_expect_is_the_flag_if_rev():
    import inspect

    from discjockey.hub.api import HubApi
    arg = catalog.generated_arg("expect", inspect.signature(HubApi.hide).parameters["expect"])
    assert arg.flag == "--if-rev" and not arg.positional


# --- the removal of `batch_cmd` and `upgrades_cmd` (issue 39, group 1.12) ---

def test_the_deleted_modules_are_gone_and_no_module_names_them():
    import importlib.util
    import re
    from pathlib import Path
    for name in ("discjockey.batch_cmd", "discjockey.upgrades_cmd"):
        assert importlib.util.find_spec(name) is None, name
    package = Path(__file__).resolve().parent.parent / "discjockey"
    named = [str(p.relative_to(package)) for p in package.rglob("*.py")
             if re.search(r"\b(batch_cmd|upgrades_cmd)\b", p.read_text(encoding="utf-8"))]
    assert named == []


@pytest.mark.parametrize("argv,say", [
    (["upgrades"], "say `upgrade …`"), (["upgrades", "--yes"], "say `upgrade …`"),
    (["rekordbox", "checked", "t1"], "say `check done`"), (["rekordbox", "checked", "--batch", "1"], "say `check done`"),
    (["upgrade", "undo", "t1"], "say `track undo`"),
])
def test_the_removed_words_are_bad_args_that_say_what_to_say_instead(argv, say, capsys):
    code, out, err = run([*argv, "--json"], capsys)
    env = json.loads(out)
    assert (code, env["outcome"], env["reason"]) == (2, "bad_args", "usage") and say in env["message"]
    code, out, err = run(argv, capsys)  # the plain page says it too, on stderr
    assert code == 2 and out == "" and say in err


# --- the command line's words for a wrong line (phase review C-7, C-15) ---

@pytest.mark.parametrize("argv,message", [
    (["batch", "resume"], "Say which batch: aiff:N."),
    (["batch", "show"], "Say which batch: aiff:N|moves:N."),
    (["job", "show"], "Say which job: job:ID|current."),
    (["call"], "Say which method: call <METHOD>."),
    (["settings", "set", "auto-upgrade"], "Say on or off."),
    (["todo", "list", "--foo"], "todo list does not take --foo. `help todo list` lists what it takes."),
    (["upgrade", "apply", "x", "--way"], "--way needs a value."),
    (["todo", "list", "--limit", "many"], "--limit takes a number, not many."),
    (["missing", "dont-want", "--all", "--limit", "5", "--offset", "2"],  # the 5 is not dropped from the words
     "missing dont-want does not take --limit 5 --offset 2. `help missing dont-want` lists what it takes."),
])
def test_a_wrong_line_is_answered_in_the_command_lines_words_not_argparses(argv, message, capsys):
    code, env = run_json([*argv, "--json"], capsys)
    assert (code, env["outcome"], env["reason"], env["message"]) == (2, "bad_args", "usage", message)


def test_a_usage_error_under_jsonl_still_ends_with_the_envelope_line(capsys):
    code, out, err = run(["todo", "list", "--jsonl", "--bogus"], capsys)
    lines = out.splitlines()
    assert code == 2 and len(lines) == 1 and err == ""
    assert json.loads(lines[0])["outcome"] == "bad_args" and "--bogus" in json.loads(lines[0])["message"]


# --- a TypedDict parameter's keys as words (`<param>.<key>`): the mechanism, on test-only entries ---

TRIAL = catalog._e("save_playlists", "playlist trial", "J", "playlist trial A B --to 2", built=True, locks={"library"},
                   dry_run="preview_playlist_change",
                   params={"op.playlist": catalog._positional(), "op.folder": catalog._positional(),
                           "op.to": catalog.Arg("--to", type="int", required=True),
                           "op.off": catalog.Arg("--off", type="bool"), "files.choice": catalog.Arg("--files")},
                   fixed={"op.op": "rename", "lines": None, "loaded_version": None, "plan_id": None})
OTHER = catalog._e("save_playlists", "playlist other", "J", "playlist other A", built=True, locks={"library"},
                   params={"op.playlist": catalog._positional()},
                   fixed={"op.op": "remove", "lines": None, "loaded_version": None, "plan_id": None})


@pytest.fixture
def trial(monkeypatch):
    """The catalogue with two test-only commands that map `save_playlists`' TypedDict parameters, in place of the method's
    own (planned) entries."""
    monkeypatch.setattr(catalog, "ENTRIES", (*(e for e in catalog.ENTRIES if e.method != "save_playlists"), TRIAL, OTHER))
    return TRIAL


def test_a_dotted_word_parses_into_its_dotted_name(trial):
    parsed = parser.parse(shlex.split("playlist trial A B --to 2 --off --files move --dry-run"))
    assert parsed.command == ("playlist", "trial") and parsed.flags.dry_run
    assert parsed.args == {"op.playlist": "A", "op.folder": "B", "op.to": 2, "op.off": True, "files.choice": "move"}
    assert parser.parse(shlex.split("playlist other A")).args == {"op.playlist": "A"}


@pytest.mark.parametrize("line,message", [
    ("playlist trial A B", "--to is missing."),  # a required flag
    ("playlist trial A --to 2", "Say which folder: FOLDER."),  # a dotted positional is named by its key
    ("playlist trial --to 2", "Say which playlist: PLAYLIST."),
    ("playlist trial A B --to x", "--to takes a number, not x."),
    ("playlist trial A B --to", "--to needs a value."),
])
def test_a_dotted_word_that_is_wrong_says_so_in_its_own_words(trial, line, message):
    with pytest.raises(parser.UsageError) as e:
        parser.parse(shlex.split(line))
    assert e.value.message == message


def test_help_says_which_flags_a_command_cannot_run_without(trial):
    from discjockey.cli import housekeeping
    row = housekeeping.index_entry(("playlist", "trial"), [trial])
    assert {a["name"]: (a["word"], a["positional"], a["required"]) for a in row["args"]} == {
        "files.choice": ("--files", False, False), "op.playlist": ("PLAYLIST", True, True),
        "op.folder": ("FOLDER", True, True), "op.to": ("--to", False, True), "op.off": ("--off", False, False)}
    assert row["required_flags"] == ["--to"]
    assert row["flag_values"] == {"--files": "CHOICE", "--to": "TO", "--limit": "N", "--offset": "N"}  # its dry run pages
    # the positionals first, then the flag it cannot run without (no brackets), then the others in their order
    assert row["usage"] == "playlist trial PLAYLIST FOLDER --to TO [--files CHOICE] [--off] [--dry-run] [--limit N] [--offset N]"


def test_a_flag_the_all_word_stands_in_for_is_not_required_in_help(capsys):
    row = run_json(["help", "upgrade", "apply", "--json"], capsys)[1]["data"]["commands"][0]
    way = next(a for a in row["args"] if a["word"] == "--way")
    assert "--all" in row["flags"] and way["required"] is False and row["required_flags"] == []


def test_the_arguments_of_a_command_pack_the_dotted_keys_into_their_dict(trial):
    kwargs, failed = call._arguments(trial, {"op.playlist": "A", "op.folder": "B", "op.to": 2}, "playlist trial", None, False)
    assert failed is None
    assert kwargs == {"op": {"playlist": "A", "folder": "B", "to": 2, "op": "rename"}, "lines": None, "loaded_version": None,
                      "plan_id": None}  # no `files`: no key given


def test_a_dict_given_whole_is_copied_and_never_changed(trial):
    whole = {"playlist": "A", "folder": "B", "to": 2}
    kwargs, failed = call._arguments(trial, {"op": whole}, "playlist trial", None, True)
    assert failed is None and kwargs["op"] == {**whole, "op": "rename"} and kwargs["op"] is not whole
    assert whole == {"playlist": "A", "folder": "B", "to": 2}


def test_packing_leaves_a_dict_out_when_none_of_its_keys_is_given():
    assert call._packed({"lines": None, "loaded_version": "v"}) == {"lines": None, "loaded_version": "v"}
    given = {"op": {"op": "add"}}
    assert call._packed({**given, "op.url": "u", "files.choice": "move"}) == {
        "op": {"op": "add", "url": "u"}, "files": {"choice": "move"}}
    assert given == {"op": {"op": "add"}}


def test_a_dotted_word_with_a_resolver_is_resolved_before_it_is_packed(monkeypatch):
    entry = catalog._e("save_playlists", "playlist trial", "J", built=True, fixed={"op.op": "edit", "lines": None},
                       params={"op.file": catalog.Arg("--file", resolve="local_path", required=True)})

    class Api:
        def resolve(self, kind, values):
            return {"ok": True, "resolved": [f"{kind}:{v}" for v in values]}

    kwargs, failed = call._arguments(entry, {"op.file": "my.txt"}, "playlist trial", Api(), False)
    assert failed is None and kwargs["op"] == {"file": "local_path:my.txt", "op": "edit"}


def test_a_method_call_picks_its_entry_by_a_fixed_key_inside_the_dict(trial):
    entries = catalog.by_method("save_playlists")
    pick = lambda args: (e := call._pick(entries, args)) and call.command_of(e)  # noqa: E731
    assert pick({"op": {"op": "rename", "playlist": "A"}}) == "playlist trial"
    assert pick({"op": {"op": "remove", "playlist": "A"}, "files": {"choice": "move"}}) == "playlist other"
    assert pick({"op": {"op": "add", "url": "u"}}) is None  # no entry takes this value
    assert pick({"lines": ["a = b"]}) is None  # the window's whole-list save is `playlist edit --file`
    assert pick({"op": "rename"}) is None and pick({}) is None


def test_a_method_call_that_names_no_entry_says_which_keys_it_needs(trial):
    def said(method, args):
        env = call.run_method(method, args, parser.Flags())
        assert (env["outcome"], env["reason"]) == ("bad_args", "usage"), env
        return env["message"]

    assert said("save_playlists", {"lines": []}) == "save_playlists needs op.op with one of the values it takes."
    assert said("save_playlists", {"op": {"op": "add"}}) == 'save_playlists takes op.op "remove" or "rename" here, not "add".'
    assert said("refresh", {"auto": True}) == "refresh takes auto false here, not true."
    assert said("never_download", {"track_ids": ["a"]}) == "never_download needs never with one of the values it takes."


def test_a_fixed_value_that_is_its_default_goes_unsaid_in_a_method_call():
    refresh = catalog.by_method("refresh")
    assert call.command_of(call._pick(refresh, {})) == "sync read"  # `auto: False` is the default
    assert call._pick(refresh, {"auto": True}) is None
