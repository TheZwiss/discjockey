"""Group V1.10, part a (issue 39, design §7.1 and §7.2): the call path of a dry run (its plan, its `as_of`, its `next`),
`--plan`, `--yes` and `needs_yes`, and the read-only opens.

No built entry has a `dry_run` or `needs_yes` yet (the groups that build the writes add them), so the call path is tried
through hand-made entries (kind `B`: no worker) whose methods are put on `CliApi` for the test, and never in the
catalogue (T1 and the ceiling test would trip). The selection and `upgrade apply --dry-run` tests are part b's."""
import re
import hashlib
import json
import os
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from hub_helpers import choose_music, make_root, services

from discjockey import db, library, ops, report as rep, run as run_mod, words
from discjockey import cli
from discjockey.cli import bind, call, parser
from discjockey.cli.parser import Flags
from discjockey.hub import catalog, ids, plan_store
from discjockey.hub.api import CliApi, cli_first
from discjockey.hub.catalog import Entry

STATE: dict[str, str] = {}  # item key -> what the "engine" says about it today (a test changes it between two calls)
WRITTEN: list[list[str]] = []


def rows(ids):
    return {i: {"key": i, "action": STATE.get(i, "convert")} for i in ids}


def demo_dry(self, ids: list[str]) -> dict:
    return {"items": list(rows(ids).values()), "total": len(ids)}


def demo_write(self, ids: list[str], plan_id: str | None = None) -> dict:
    if plan_id is None:
        WRITTEN.append(list(ids))
        return {"ran": list(ids)}
    plan, bound = self._bind_plan(plan_id, rows(ids), "demo write")
    WRITTEN.append(list(bound.run))
    return {"ran": list(bound.run), "skipped": [{"key": k, "state": "skipped", "reason": "changed"} for k in bound.changed],
            "new_since_plan": list(bound.new)}


def what_if(self) -> dict:
    return {"limit": 5}  # a what-if: no `items`, so no plan


def change(self) -> dict:
    WRITTEN.append(["change"])
    return {}


def entry(**kw) -> Entry:
    fields = dict(method="demo_write", command=("demo", "write"), kind="B", dry_run="demo_dry")
    return Entry(**{**fields, **kw})


@pytest.fixture
def lib(tmp_path, monkeypatch):
    for fn in (demo_dry, demo_write, what_if, change):
        monkeypatch.setattr(CliApi, fn.__name__, cli_first(fn), raising=False)
    STATE.clear()
    WRITTEN.clear()
    paths = make_root(tmp_path)
    choose_music(tmp_path, monkeypatch)
    return paths


def tree(root: Path, skip: tuple[Path, ...] = ()) -> dict[str, str]:
    """Every file below `root` (but not below `skip`) by its path and the hash of its bytes."""
    out = {}
    for path in sorted(root.rglob("*")):
        if path.is_file() and not any(path.is_relative_to(s) for s in skip):
            out[str(path.relative_to(root))] = hashlib.sha256(path.read_bytes()).hexdigest()
    return out


def go(e: Entry, args: dict, **flags) -> dict:
    return call.run(e, args, Flags(**flags), api=bind.default())


# --- the plan of a dry run ---

def test_a_dry_run_saves_its_plan_and_says_its_id_in_data(lib):
    env = go(entry(), {"ids": ["a", "b"]}, dry_run=True)
    assert env["outcome"] == "ok" and env["data"]["total"] == 2
    plan_id = env["data"]["plan_id"]
    assert plan_id.startswith("plan:")
    plan = plan_store.load(lib.support, plan_id, str(lib.root))
    assert plan.kind == "demo write" and set(plan.items) == {"a", "b"} and plan.command == "demo write"
    assert WRITTEN == []  # the dry run ran the entry's dry_run method, never the write


def test_the_same_dry_run_twice_gives_the_same_plan_id(lib):
    first = go(entry(), {"ids": ["a", "b"]}, dry_run=True)["data"]["plan_id"]
    again = go(entry(), {"ids": ["b", "a"]}, dry_run=True)["data"]["plan_id"]
    assert first == again
    assert go(entry(), {"ids": ["a"]}, dry_run=True)["data"]["plan_id"] != first


def test_a_what_if_without_items_makes_no_plan(lib):
    env = go(entry(dry_run="what_if", method="change"), {}, dry_run=True)
    assert env["outcome"] == "ok" and env["data"] == {"limit": 5}
    assert not (lib.support / "plans").exists()


def test_a_dry_run_that_the_entry_does_not_have_is_bad_args(lib):
    env = go(entry(dry_run=None), {"ids": ["a"]}, dry_run=True)
    assert env["outcome"] == "bad_args" and env["reason"] == "usage"


# --- --plan ---

def test_a_run_with_a_plan_runs_its_items_skips_a_changed_one_and_lists_a_new_one(lib):
    plan_id = go(entry(), {"ids": ["a", "b", "c"]}, dry_run=True)["data"]["plan_id"]
    STATE["b"] = "rename"  # b's answer is another now
    env = go(entry(), {"ids": ["a", "b", "d"], "plan_id": plan_id}, yes=True)
    assert env["outcome"] == "ok"
    assert env["data"] == {"ran": ["a"], "skipped": [{"key": "b", "state": "skipped", "reason": "changed"},
                                                     {"key": "c", "state": "skipped", "reason": "changed"}],
                           "new_since_plan": ["d"]}
    assert WRITTEN == [["a"]]


def test_a_run_without_a_plan_plans_fresh(lib):
    env = go(entry(), {"ids": ["a", "b"]}, yes=True)
    assert env["data"] == {"ran": ["a", "b"]} and WRITTEN == [["a", "b"]]


def test_an_unknown_plan_is_bad_args_unknown_id(lib):
    for text in ("plan:0123456789ab", "nonsense", "plan:../x"):
        env = go(entry(), {"ids": ["a"], "plan_id": text}, yes=True)
        assert (env["outcome"], env["reason"]) == ("bad_args", "unknown_id"), text
    assert WRITTEN == []


def test_a_plan_of_another_music_folder_is_refused_expired_with_the_dry_run_as_next(lib):
    other = plan_store.save(lib.support, "demo write", "/somewhere/else", rows(["a"]), {"command": "demo write"})
    env = go(entry(), {"ids": ["a"], "plan_id": other}, yes=True)
    assert (env["outcome"], env["reason"]) == ("refused", "plan_expired")
    assert [n["run"] for n in env["next"]] == ["demo write --dry-run"]
    assert WRITTEN == []


def test_a_plan_older_than_a_day_is_refused_expired(lib):
    old = plan_store.save(lib.support, "demo write", str(lib.root), rows(["a"]), {"command": "demo write"},
                          now=datetime.now() - timedelta(hours=25))
    env = go(entry(), {"ids": ["a"], "plan_id": old}, yes=True)
    assert (env["outcome"], env["reason"]) == ("refused", "plan_expired")
    assert env["next"][0]["run"] == "demo write --dry-run" and WRITTEN == []


# --- a plan of another command binds nothing (every write that takes `--plan`) ---

# (the command line of the write, how it is called with a plan id): `HubApi._load_plan` is the one check they all share.
# (`upgrade_all` binds through the same `_plan_run` as `upgrade`; it answers "no upgrades" before it looks at a plan here)
PLAN_TAKERS = {
    "aiff convert (named songs)": ("aiff convert", lambda api, plan: api.convert(["t1"], plan_id=plan)),
    "aiff convert --all": ("aiff convert", lambda api, plan: api.make_aiff({"kind": "cdj"}, plan_id=plan)),
    "aiff rename (named songs)": ("aiff rename", lambda api, plan: api.rename(["t1"], plan_id=plan)),
    "aiff rename --all": ("aiff rename", lambda api, plan: api.select_listing({"verb_all": "rename_all", "in": "all", "plan": plan})),
    "upgrade apply": ("upgrade apply", lambda api, plan: api.upgrade(["t1"], "same_track", plan_id=plan)),
    "sync run --auto-upgrade-only": ("sync run --auto-upgrade-only", lambda api, plan: api.auto_upgrade_run(plan_id=plan)),
    "sync run": ("sync run", lambda api, plan: api.start_sync(plan_id=plan)),
    "tidy run": ("tidy run", lambda api, plan: api.tidy_up(plan_id=plan)),
}


@pytest.mark.parametrize("name", PLAN_TAKERS)
def test_a_plan_of_another_command_is_unknown_id_with_that_commands_dry_run_to_repeat_and_nothing_is_done(name, lib):
    command, call_it = PLAN_TAKERS[name]
    api = bind.default()
    other = "playlist rename" if command != "playlist rename" else "tidy run"
    plan = plan_store.save(lib.support, other, str(lib.root), {}, {"command": other})
    before = lib.db_file.read_bytes() if lib.db_file.exists() else b""
    answer = call_it(api, plan)
    assert (answer["ok"], answer["outcome"], answer["reason"]) == (False, "bad_args", "unknown_id"), answer
    assert answer["message"] == words.PLAN_OTHER_COMMAND.format(other=other, command=command)
    assert answer["next"] == [{"run": f"{command} --dry-run", "why": words.PLAN_COMMAND_WHY}]
    assert api._jobs.registry.list() == []
    assert (lib.db_file.read_bytes() if lib.db_file.exists() else b"") == before


# a plan of another command is refused FIRST, whatever the selection is and before any job (`call._plan_checked`): an
# empty selection (`--all` with nothing to do, no song named) never hides it, and a refusal leaves no job record.
FOREIGN_PLAN_LINES = {
    "upgrade apply --all": ["upgrade", "apply", "--all"],
    "upgrade apply (no songs)": ["upgrade", "apply"],
    "upgrade apply (a song)": ["upgrade", "apply", "t1", "--way", "same-track"],
    "upgrade apply (no way)": ["upgrade", "apply", "t1"],
    "aiff rename (no songs)": ["aiff", "rename"],
    "aiff rename --all": ["aiff", "rename", "--all"],
    "aiff convert --all": ["aiff", "convert", "--all"],
    "aiff convert (no songs)": ["aiff", "convert"],
    "sync run --auto-upgrade-only": ["sync", "run", "--auto-upgrade-only"],
    "sync run": ["sync", "run"],
    "playlist rename": ["playlist", "rename", "Hard_Bounce", "Hard_New"],
}


@pytest.mark.parametrize("name", FOREIGN_PLAN_LINES)
def test_a_plan_of_another_command_is_refused_before_the_selection_and_before_any_job(name, lib, capsys, monkeypatch):
    started = []
    monkeypatch.setattr(call, "spawn_worker", lambda *a, **k: started.append(a))
    plan = plan_store.save(lib.support, "tidy run", str(lib.root), {}, {"command": "tidy run"})
    code = cli.main([*FOREIGN_PLAN_LINES[name], "--plan", plan, "--json"])
    env = json.loads(capsys.readouterr().out)
    assert code != 0 and (env["outcome"], env["reason"]) == ("bad_args", "unknown_id"), (env["message"], env["reason"])
    assert env["message"].startswith("That plan was made by tidy run, not by "), env["message"]
    jobs = lib.support / "jobs"
    assert env["job"] is None and started == [] and not (jobs.exists() and list(jobs.iterdir()))  # no job record
    assert env["next"][0]["run"].endswith("--dry-run")


def test_a_plan_of_this_command_with_no_song_named_still_says_which_songs(lib, capsys):
    """The plan is judged first, not instead: once it is this command's, what the line leaves out is said."""
    plan = plan_store.save(lib.support, "aiff rename", str(lib.root), {}, {"command": "aiff rename"})
    code = cli.main(["aiff", "rename", "--plan", plan, "--json"])
    env = json.loads(capsys.readouterr().out)
    assert code != 0 and (env["outcome"], env["reason"]) == ("bad_args", "usage") and "Say which songs" in env["message"]


def test_the_phases_plan_is_no_syncs_and_a_syncs_plan_is_no_phases(lib):
    api = bind.default()
    phase = plan_store.save(lib.support, "auto", str(lib.root), {}, {"command": "sync run --auto-upgrade-only"})
    sync = plan_store.save(lib.support, "sync", str(lib.root), {}, {"command": "sync run"})
    assert api.start_sync(plan_id=phase)["message"] == words.PLAN_OTHER_COMMAND.format(
        other="sync run --auto-upgrade-only", command="sync run")
    assert api.auto_upgrade_run(plan_id=sync)["message"] == words.PLAN_OTHER_COMMAND.format(
        other="sync run", command="sync run --auto-upgrade-only")


def test_a_plan_with_no_command_says_another_command(lib):
    nameless = plan_store.save(lib.support, "x", str(lib.root), {}, {})
    assert words.PLAN_UNNAMED_COMMAND in bind.default().start_sync(plan_id=nameless)["message"]


# --- --yes ---

def test_a_command_the_window_asks_about_is_refused_without_yes_and_shows_its_dry_run(lib):
    env = go(entry(needs_yes=True, confirm="Undo these? Their files go back."), {"ids": ["a", "b"]})
    assert (env["outcome"], env["reason"]) == ("refused", "needs_yes")
    assert env["message"] == "Undo these? Their files go back."
    assert [r["key"] for r in env["data"]["items"]] == ["a", "b"] and env["data"]["plan_id"].startswith("plan:")
    assert WRITTEN == []  # nothing was done


def test_without_a_question_of_its_own_the_refusal_says_the_reasons_own_words(lib):
    env = go(entry(needs_yes=True), {"ids": ["a"]})
    assert env["reason"] == "needs_yes" and "needs --yes" in env["message"]


def test_a_needs_yes_command_without_a_dry_run_is_refused_with_no_data(lib):
    env = go(entry(needs_yes=True, dry_run=None), {"ids": ["a"]})
    assert (env["outcome"], env["reason"], env["data"]) == ("refused", "needs_yes", None)
    assert WRITTEN == []


def test_yes_runs_it_and_a_dry_run_never_needs_it(lib):
    assert go(entry(needs_yes=True), {"ids": ["a"]}, yes=True)["data"] == {"ran": ["a"]}
    assert WRITTEN == [["a"]]
    assert go(entry(needs_yes=True), {"ids": ["a"]}, dry_run=True)["outcome"] == "ok"
    assert WRITTEN == [["a"]]  # the dry run wrote nothing


def test_a_command_the_window_does_not_ask_about_needs_no_yes(lib):
    assert go(entry(), {"ids": ["a"]})["outcome"] == "ok"
    assert WRITTEN == [["a"]]


def test_call_cannot_get_round_needs_yes(lib, monkeypatch):
    # `call <method>` picks the entry its arguments name and runs it through `run`: the refusal stands
    monkeypatch.setattr(catalog, "by_method", lambda method: [entry(needs_yes=True)] if method == "demo_write" else [])
    env = call.run_method("demo_write", {"ids": ["a"]}, Flags(), api=bind.default())
    assert (env["outcome"], env["reason"]) == ("refused", "needs_yes") and WRITTEN == []
    assert call.run_method("demo_write", {"ids": ["a"]}, Flags(yes=True), api=bind.default())["outcome"] == "ok"
    assert WRITTEN == [["a"]]


# --- as_of and next of a dry run ---

def stamp_scan(paths, stamp: str) -> None:
    with db.connect(paths.db_file) as conn, db.transaction(conn):
        conn.execute("UPDATE watched_folders SET last_scan = ?", (stamp,))


def test_a_dry_run_says_when_the_last_scan_was_and_asks_for_a_scan_when_a_folder_is_newer(lib):
    stamp_scan(lib, "2026-11-01T10:00:00")
    os.utime(lib.library, (datetime(2026, 11, 2).timestamp(),) * 2)  # Library/ changed after that scan
    env = go(entry(), {"ids": ["a"]}, dry_run=True)
    assert env["as_of"]["scanned_at"] == "2026-11-01T10:00:00"
    assert [n["run"] for n in env["next"]] == ["library scan"]
    assert "last scan" in env["next"][0]["why"]


def test_a_stale_scan_speaks_of_a_plan_only_where_one_is_stored(lib):
    stamp_scan(lib, "2026-11-01T10:00:00")
    os.utime(lib.library, (datetime(2026, 11, 2).timestamp(),) * 2)
    planned = go(entry(), {"ids": ["a"]}, dry_run=True)  # stores a plan: the plan's words
    assert "plan_id" in planned["data"] and planned["next"][0]["why"] == words.SCAN_OLDER
    unplanned = go(entry(dry_run="what_if", method="change"), {}, dry_run=True)  # stores none: no word of a plan
    assert "plan_id" not in unplanned["data"] and unplanned["next"][0]["why"] == words.SCAN_OLDER_ANSWER
    kept = go(entry(command=("duplicate", "keep")), {"ids": ["a"]}, dry_run=True)  # lists items, but `NO_PLAN_COMMANDS`
    assert "plan_id" not in kept["data"] and kept["next"][0]["why"] == words.SCAN_OLDER_ANSWER
    assert "plan" not in words.SCAN_OLDER_ANSWER


def test_a_dry_run_after_the_scan_has_no_next(lib):
    future = (datetime.now() + timedelta(days=1)).isoformat(timespec="seconds")
    stamp_scan(lib, future)
    env = go(entry(), {"ids": ["a"]}, dry_run=True)
    assert env["as_of"]["scanned_at"] == future and env["next"] == []


def test_a_library_never_scanned_is_asked_to_scan(lib):
    env = go(entry(), {"ids": ["a"]}, dry_run=True)
    assert [n["run"] for n in env["next"]] == ["library scan"] and env["as_of"]["scanned_at"] is None


# --- a dry run writes nothing but its plan (the part of T9 this group can pin) ---

def test_a_dry_run_changes_no_byte_outside_plans_and_cache(lib):
    stamp_scan(lib, "2026-11-01T10:00:00")
    skip = (lib.support / "plans", lib.support / "cache")
    before = tree(lib.root, skip)
    env = go(entry(needs_yes=True), {"ids": ["a", "b"]}, dry_run=True)
    assert env["outcome"] == "ok"
    assert tree(lib.root, skip) == before
    assert [p.name for p in (lib.support / "plans").iterdir()] == [f"{env['data']['plan_id'][5:]}.json"]


# --- read-only opens ---

def data_files(paths) -> list[str]:
    return sorted(p.name for p in paths.data.iterdir())


def test_reads_leave_no_wal_shm_or_new_database_beside_library_db(lib):
    assert not Path(f"{lib.db_file}-wal").exists() and not Path(f"{lib.db_file}-shm").exists()
    files, bytes_before = data_files(lib), lib.db_file.read_bytes()
    api = bind.default()
    api.todo()
    api.freshness()
    api.rekordbox_status()
    library.load_state(lib)
    assert data_files(lib) == files
    assert lib.db_file.read_bytes() == bytes_before


def test_a_library_without_library_db_gets_none_from_a_read(tmp_path):
    paths = library.Paths(tmp_path, support=tmp_path / ".support")
    paths.data.mkdir(parents=True)
    library.open_state(paths, read_only=True)
    library.load_state(paths)
    assert not paths.db_file.exists() and data_files(paths) == []


def test_a_read_only_open_of_a_database_that_is_not_there_fails_and_makes_none(tmp_path):
    with pytest.raises(library.StateError):
        db.connect(tmp_path / "library.db", read_only=True)
    assert list(tmp_path.iterdir()) == []


def test_a_read_only_connection_cannot_write(lib):
    with db.connect(lib.db_file, read_only=True) as conn:
        db.check(conn)
        with pytest.raises(sqlite3.OperationalError):
            conn.execute("CREATE TABLE stray (x)")
    assert not Path(f"{lib.db_file}-wal").exists() and not Path(f"{lib.db_file}-shm").exists()


def test_a_read_beside_a_writer_sees_what_it_committed_and_leaves_the_writers_files(lib):
    writer = db.connect(lib.db_file)
    try:
        with db.transaction(writer):
            writer.execute("UPDATE watched_folders SET last_scan = '2026-11-03T08:00:00'")
        assert Path(f"{lib.db_file}-wal").exists()
        with db.connect(lib.db_file, read_only=True) as conn:
            assert db.freshness(conn)[0] == "2026-11-03T08:00:00"
        assert Path(f"{lib.db_file}-wal").exists() and Path(f"{lib.db_file}-shm").exists()  # the writer's: left alone
    finally:
        writer.close()
    assert not Path(f"{lib.db_file}-wal").exists() and not Path(f"{lib.db_file}-shm").exists()


def test_the_tidy_checkpoints_a_writers_committed_row_with_fullfsync(lib, monkeypatch):
    class Recorder:
        def __init__(self, conn):
            self.conn, self.calls = conn, []

        def execute(self, sql, *args):
            self.calls.append(sql)
            return self.conn.execute(sql, *args)

        def close(self):
            self.calls.append("close")
            self.conn.close()

    tidies = []
    real = db.sqlite3.connect
    monkeypatch.setattr(db.sqlite3, "connect",
                        lambda *a, **kw: (tidies.append(Recorder(real(*a, **kw))) or tidies[-1]) if kw.get("timeout") == 0
                        else real(*a, **kw))
    assert not Path(f"{lib.db_file}-wal").exists()
    reader = db.connect(lib.db_file, read_only=True)  # no sidecars before it: its first read makes them
    reader.execute("SELECT COUNT(*) FROM sqlite_master").fetchall()
    writer = db.connect(lib.db_file)
    with db.transaction(writer):
        writer.execute("UPDATE watched_folders SET last_scan = '2026-11-03T09:00:00'")
    writer.close()  # not the last connection: its pages stay in the log
    assert Path(f"{lib.db_file}-wal").exists()
    reader.close()  # now the tidy is the last connection and checkpoints the row
    assert not Path(f"{lib.db_file}-wal").exists() and not Path(f"{lib.db_file}-shm").exists()
    plain = real(str(lib.db_file))
    try:
        assert plain.execute("SELECT last_scan FROM watched_folders").fetchone()[0] == "2026-11-03T09:00:00"
    finally:
        plain.close()
    [tidy] = tidies
    assert tidy.calls[:2] == ["PRAGMA fullfsync = ON", "PRAGMA checkpoint_fullfsync = ON"] and tidy.calls[-1] == "close"


@pytest.mark.skipif(os.geteuid() == 0, reason="root can write anywhere")
def test_in_a_folder_nobody_can_write_the_read_is_immutable_and_still_works(lib):
    before = lib.db_file.read_bytes()
    lib.data.chmod(0o555)
    try:
        assert library.load_state(lib)["tracks"]
        assert data_files(lib) == [n for n in data_files(lib) if "-wal" not in n and "-shm" not in n]
    finally:
        lib.data.chmod(0o755)
    assert lib.db_file.read_bytes() == before


def test_the_api_reads_open_read_only(lib, monkeypatch):
    opened = []
    real = db.connect
    monkeypatch.setattr(db, "connect", lambda path, **kw: opened.append(kw.get("read_only", False)) or real(path, **kw))
    api = bind.default()
    api.todo()
    api.freshness()
    api.rekordbox_status()
    assert opened and all(opened)


# --- a dry run of the sync stores no scan ---

def library_rows(paths) -> tuple:
    with db.connect(paths.db_file, read_only=True) as conn:
        return (conn.execute("SELECT id, path, size, mtime_ns FROM files ORDER BY id").fetchall(),
                conn.execute("SELECT MAX(last_scan) FROM watched_folders").fetchone()[0])


def test_a_read_scans_the_library_and_stores_what_it_found(lib):
    """`prepare(read_only=True)` (the window's refresh, `sync read`) scans Library/ and stores it (issue 39 design §7.1).
    The previews that only look never call it: T9 pins that they change nothing."""
    (lib.root / "Library" / "Hard_Bounce" / "New Artist - New Song.aiff").write_bytes(b"new audio")
    before = library_rows(lib)
    run_mod._open(lib, rep.RunLog(datetime.now()), lambda e: None, read_only=True)
    after = library_rows(lib)
    assert any("New Artist - New Song" in row[1] for row in after[0]) and after != before


# --- the dry run of `upgrade apply` (part b): the engine's preview, through the real catalogue rows ---


from discjockey.hub import api as api_module  # noqa: E402

from batch_helpers import make_lib, needs_ffmpeg, use  # noqa: E402
from convert_helpers import EXACT  # noqa: E402
from discjockey import align  # noqa: E402
from discjockey.rekordbox import process  # noqa: E402
from test_cli_upgrade import inline_workers, run  # noqa: E402,F401 - the aiff dry runs are read jobs: a worker answers them
from test_hub_api_playlists import SC_SET  # noqa: E402

KINDS = ["mp3", "stale", "aiff", "mp3_plain"]


def upgrade_row() -> Entry:
    """The catalogue's `upgrade apply` row that answers the command and its `--dry-run`."""
    [row] = [e for e in catalog.ENTRIES if e.method == "upgrade" and e.command == ("upgrade", "apply")]
    assert row.dry_run == "upgrade_preview" and not row.planned
    return row


@pytest.fixture
def upgrades(tmp_path, monkeypatch):
    monkeypatch.setattr(ids, "SPOTIFY_ID", re.compile(r"[A-Za-z0-9]{2,22}"))  # the fixture's keys (t1, t2…) pass as song keys; the real resolver runs
    lib = make_lib(tmp_path, monkeypatch, KINDS)
    use(lib, monkeypatch)
    monkeypatch.setattr(align, "compare_files", lambda a, b: EXACT)
    return lib


def preview(lib, args: dict | None = None, **flags) -> dict:
    return call.run(upgrade_row(), args if args is not None else {"track_ids": lib.tracks}, Flags(dry_run=True, **flags),
                    api=bind.default())


@needs_ffmpeg
def test_upgrade_apply_all_dry_run_lists_what_upgrade_all_would_run(upgrades):
    lib = upgrades
    api = bind.default()
    group = next(g for g in api.todo("upgrade_ready")["groups"])
    wanted = [i["track_id"] for i in group["items"] if i["same_track"] is None]
    assert lib.tracks[1] not in wanted and len(wanted) == 3  # `stale`: the edit differs, so the person chooses
    env = preview(lib, {}, all=True)
    assert env["outcome"] == "ok", env
    data = env["data"]
    assert [r["key"] for r in data["items"]] == wanted == [lib.tracks[0], lib.tracks[2], lib.tracks[3]]
    assert (data["mode"], data["total"], data["planned"], data["skipped"]) == ("same_track", 3, 3, 0)
    first = data["items"][0]
    root = lib.paths.root
    assert (first["state"], first["action"], first["file"], first["new_file"], first["superseded"]) == (
        "planned", "same_track", str(root / lib.olds[0]), str(root / "Library/A/Artist - Song 0.aiff"),
        str(root / "Superseded/A/Old 0.mp3"))
    assert set(first) == {"key", "action", "state", "reason", "what_text", "dim", "file", "new_file", "superseded"}
    assert first["what_text"] == "Same track" and data["ids"] == wanted
    [place] = data["space"]
    assert set(place) == {"drive", "needed", "free", "enough"} and place["needed"] > 0 and place["enough"] is True
    assert data["rekordbox"] == {"state": "ready", "running": False, "needs_rekordbox_closed": False}
    assert env["data"]["plan_id"].startswith("plan:") and env["as_of"]["scanned_at"] is None


@needs_ffmpeg
def test_upgrade_apply_dry_run_of_named_songs_says_why_each_is_skipped(upgrades, monkeypatch):
    lib = upgrades
    monkeypatch.setattr(process, "running", lambda: True)
    env = preview(lib, {"track_ids": [lib.tracks[0], lib.tracks[1], lib.tracks[0]]})
    data = env["data"]
    assert [(r["key"], r["state"], r["reason"]) for r in data["items"]] == [
        (lib.tracks[0], "planned", None), (lib.tracks[1], "skipped", "needs_choice")]  # each song once
    assert data["rekordbox"] == {"state": "ready", "running": True, "needs_rekordbox_closed": True}
    plan = plan_store.load(lib.paths.support, data["plan_id"], str(lib.paths.root))
    assert set(plan.items) == {lib.tracks[0], lib.tracks[1]} and plan.kind == "upgrade apply same_track"
    api = bind.default()
    nobody = api.upgrade_preview(["nope"])
    assert [(r["state"], r["reason"]) for r in nobody["items"]] == [("skipped", "no_upgrade")]


@needs_ffmpeg
def test_upgrade_preview_asks_for_songs_or_all_but_not_both_and_all_is_same_track_only(upgrades):
    api = bind.default()
    answer = api.upgrade_preview()
    assert (answer["ok"], answer["kind"], answer["reason"]) == (False, "bad_args", "usage")
    assert api.upgrade_preview(["", 3])["kind"] == "refused"  # the window's own rule for a list that is no songs
    for kwargs in ({"track_ids": upgrades.tracks, "all": True}, {"all": True, "mode": "new_track"}):
        answer = api.upgrade_preview(**kwargs)
        assert (answer["kind"], answer["reason"]) == ("bad_args", "conflicting_flags"), kwargs
    assert api.upgrade_preview(upgrades.tracks, "swap")["reason"] == "usage"
    assert api.upgrade_preview(upgrades.tracks, all=True, mode="discard")["reason"] == "conflicting_flags"


@needs_ffmpeg
def test_the_new_track_preview_names_the_files_it_would_add(upgrades):
    answer = bind.default().upgrade_preview(upgrades.tracks[:3:2], "new_track")
    assert answer["ok"] and answer["mode"] == "new_track" and answer["planned"] == 2
    assert {r["action"] for r in answer["items"]} == {"add_new"} and all(r["new_file"] for r in answer["items"])
    assert answer["rekordbox"]["needs_rekordbox_closed"] is False  # New track never writes rekordbox


@needs_ffmpeg
def test_the_dry_runs_text_page_leaves_the_selection_panels_fields_to_json_and_verbose(upgrades, capsys):
    """The rows say each fact once (state, reason); the panel's card, buttons, ids, row words and before-line say it
    again, so the page leaves them out."""
    apply = ["upgrade", "apply", *upgrades.tracks, "--way", "same-track", "--dry-run"]
    _, page, _ = run(apply, capsys)
    # a skipped row says why in the row's words; the raw key and a planned row's "Same track" are the window's
    assert "needs your choice" in page and "needs_choice" not in page and "Reason" in page
    for words_of_the_panel in ("Same track", "keep their cues", "Ways", "Replace ", "Discard ", "What text", "Reason text", "Dim"):
        assert words_of_the_panel not in page, words_of_the_panel
    _, verbose, _ = run([*apply, "--verbose"], capsys)
    assert "needs your choice" in verbose and "keep their cues" in verbose and "Ways" in verbose
    _, out, _ = run([*apply, "--json"], capsys)
    data = json.loads(out)["data"]
    assert data["ids"] and data["ways"] and data["before_text"] and data["discard"]["command"]
    _, page, _ = run(["upgrade", "discard", *upgrades.tracks, "--dry-run"], capsys)
    assert "Ids" not in page


# --- T9: a dry run changes no byte outside plans/, cache/ and jobs/ (and a read job's `jobs/`) ---

def snapshot(folder: Path, skip: tuple[Path, ...]) -> dict[str, str]:
    return tree(folder, skip)


T9 = {  # command -> (what to run for its `--dry-run`: the arguments and flags)
    "upgrade apply": [({"track_ids": "all-tracks"}, {}), ({}, {"all": True})],
    "upgrade discard": [({"track_ids": "all-tracks"}, {})],
    "track undo": [({"track_ids": "all-tracks"}, {})],
    "missing download": [({"track_ids": "all-tracks"}, {})],  # (these songs' files are there: every one is skipped, nothing is stored)
    "missing dont-want": [({"track_ids": "all-tracks"}, {})],
    "track trash": [({"track_ids": "all-tracks"}, {})],  # (their files are there: the dry run says what would go, and moves nothing)
    "batch undo": [({"batch_id": "a-batch"}, {}), ({"batch_id": "a-move-batch"}, {})],
    "tidy run": [({"every": True}, {}), ({"every": True, "with_yours": True}, {}), ({"moves": "a-file-out-of-place"}, {})],
    "rekordbox restore": [({"backup": "a-backup"}, {})],
    "library facts": [({}, {})],
    "aiff convert": [({"track_ids": "all-tracks"}, {}), ({}, {"all": True}), ({}, {"all": True, "todo": "cdj"})],
    "aiff rename": [({"track_ids": "all-tracks"}, {}), ({}, {"all": True})],
    "sync run": [({}, {}), ({}, {"switch": True})],
    "duplicate keep": [({"group_id": "a-duplicate-group", "file_id": "its-first-file"}, {}),
                       ({"group_id": "a-duplicate-group"}, {"switch": True})],
    "folder add": [({"path": "a-folder"}, {})],
    "limits set": [({"service": "qobuz", "limit": 40}, {}), ({"service": "qobuz", "limit": 40, "extra_today": 5}, {})],
    "setup music": [({"path": "a-new-folder"}, {})],
    "folder remove": [({"folder_id": "a-watched-folder"}, {})],
    "playlist add": [({"op.url": SC_SET, "op.folder": "New_set"}, {})],  # (SC_SET is not listed: the file holds A and B)
    "playlist remove": [({"op.playlist": "B"}, {})],
    "playlist rename": [({"op.playlist": "A", "op.folder": "A_new"}, {}), ({"op.playlist": "A", "op.folder": "A_new", "files.choice": "move"}, {})],
    "playlist move": [({"op.playlist": "B", "op.to": 1}, {})],
    "playlist enable": [({"op.playlist": "B"}, {})],
    "playlist disable": [({"op.playlist": "A"}, {})],
    "playlist edit": [({"op.file": "a-playlists-file"}, {})],
    "version add-file": [({"track_id": "a-lossy-track", "path": "a-bought-file"}, {})],
    "version reject": [({"track_id": "first-track"}, {})],
    "version use": [({"track_id": "a-lossy-track", "candidate": "a-found-version"}, {}),
                    ({"track_id": "a-lossy-track", "url": "https://music.youtube.com/watch?v=Qx2Lr0vB7sE"}, {"switch": True})],
}


WHAT_IFS = {"limits set", "setup music"}  # their dry run is a what-if or a check: it lists no items, so it makes no plan


def t9_cases():
    return [(command, args, flags) for command, runs in T9.items() for args, flags in runs]


@needs_ffmpeg
@pytest.mark.parametrize("command,args,flags", t9_cases(), ids=lambda v: str(v) if isinstance(v, str) else "")
def test_t9_a_dry_run_changes_no_byte_outside_plans_cache_and_jobs(upgrades, inline_workers, tmp_path_factory, monkeypatch, command, args, flags):
    lib = upgrades
    given = Flags(dry_run=True, **flags)
    args = {k: (lib.tracks if v == "all-tracks" else v) for k, v in args.items()}
    if args.get("batch_id") == "a-batch":  # a batch of the first song, done (what an undo would look at)
        with db.connect(lib.paths.db_file) as conn:
            batch = db.start_aiff_batch(conn, "upgrade", "user", "selection", [(lib.tracks[0], "same_track")],
                                        datetime(2026, 11, 16, 9, 0, 0))
            db.set_aiff_item(conn, batch, 0, "done", None, {})
        args["batch_id"] = f"aiff:{batch}"
    if args.get("batch_id") == "a-move-batch":  # a closed move batch of three moves, typed as the id of its kind
        from test_cli_tidy import big_move_batch
        args["batch_id"] = f"moves:{big_move_batch(lib.paths, 3)}"
    if "every" in args or "moves" in args:  # the first song's file in a folder the playlist order does not put it in, with its record
        from test_hub_api_tidy import place_elsewhere
        place_elsewhere(lib.paths, lib.tracks[0])
        if "moves" in args:
            args["moves"] = [library.load_state(lib.paths)["tracks"][lib.tracks[0]]["path"]]
    if args.get("backup") == "a-backup":  # a copy of the fixture rekordbox library (what a restore would put back)
        from discjockey.rekordbox import backup as rb_backup
        with rb_backup.master.open_read(lib.place, False) as m:
            dbid = m.dbid
        made = rb_backup.Backup.ensure(lib.paths, lib.place, dbid=dbid, batch_id=None, tracks=[])
        made.close(lib.place)
        args["backup"] = made.id
    if args.get("group_id") == "a-duplicate-group":  # the import's duplicate group of two own files (the import's own job record is the setup's)
        import shutil

        from hub_helpers import fake_import, own_questions
        group = own_questions(lib.paths, fake_import(monkeypatch))["group"]
        shutil.rmtree(lib.paths.support / "jobs")
        args["group_id"] = group["group_id"]
        if args.get("file_id") == "its-first-file":
            args["file_id"] = group["files"][0]["id"]
    if args.get("track_id") in ("a-lossy-track", "first-track"):  # every `make_lib` song is a not lossless one with its file
        args["track_id"] = lib.tracks[0]
        assert library.load_state(lib.paths)["tracks"][lib.tracks[0]]["status"] in ops.NOT_LOSSLESS_YET
    if args.get("candidate") == "a-found-version":  # a version a search found and remembered: named by its id
        from discjockey import candidates
        found = candidates.Candidate("youtube_music", "Qx2Lr0vB7sE", "Get Naughty", "Armin Hermann - Topic", 268.0,
                                     url="https://music.youtube.com/watch?v=Qx2Lr0vB7sE")
        candidates.remember(lib.paths, [found])
        args["candidate"] = f"cand:{found.key}"
    if args.get("path") == "a-bought-file":  # a WAV outside the music folder (what `version add-file` would copy in)
        bought = tmp_path_factory.mktemp("bought") / "Bought.wav"
        bought.write_bytes(b"RIFF bought")
        args["path"] = str(bought)
    if args.get("path") == "a-folder":  # a folder outside the music folder, empty (what `folder add` would watch)
        args["path"] = str(tmp_path_factory.mktemp("to-watch"))
    if args.get("path") == "a-new-folder":  # a folder that does not exist yet, outside the music folder (what `setup music` would choose)
        args["path"] = str(tmp_path_factory.mktemp("room") / "Elsewhere" / "Discjockey")
    if args.get("folder_id") == "a-watched-folder":  # a watched import folder, typed as its path
        watched = tmp_path_factory.mktemp("watched")
        with db.connect(lib.paths.db_file) as conn:
            db.add_watched_folder(conn, watched, datetime(2026, 11, 16, 9, 0, 0))
        args["folder_id"] = str(watched)
    if any(k.startswith("op.") for k in args):  # a playlists.txt of two lines: A on, B off (`#off# `; `playlist add` refuses a listed link)
        from hub_helpers import ID1, QOBUZ_LINK
        lib.paths.playlists_file.write_text(f"A = https://open.spotify.com/playlist/{ID1}\n#off# B = {QOBUZ_LINK}\n")
    if args.get("op.file") == "a-playlists-file":  # a file holding the A line only (what `playlist edit` would put there)
        from hub_helpers import ID1
        file = tmp_path_factory.mktemp("edit") / "a-playlists.txt"
        file.write_text(f"A = https://open.spotify.com/playlist/{ID1}\n")
        args["op.file"] = str(file)
    entry = call.choose(parser.commands()[tuple(command.split())], given, args)  # the entry the line runs (`sync run` has two)
    if command == "sync run":  # the whole sync's dry run is `sync plan`'s answer: it plans on the stored read, never reads
        from hub_helpers import ID1, ID2, TRACKS, store_sync_read
        from discjockey.models import FetchedPlaylist, PlaylistLine
        store_sync_read(lib.paths, [FetchedPlaylist(PlaylistLine("Hard_Bounce", ID1, 2), TRACKS[ID1], []),
                                    FetchedPlaylist(PlaylistLine("Powertrance", ID2, 3), TRACKS[ID2], [])])
    support, music, rekordbox = lib.paths.support, lib.paths.root, lib.folder
    # (`jobs/` is the registry's record of a job, bookkeeping like plans/ and cache/: the dry run of a read job (kind RJ,
    # the aiff ones) is answered by a worker, so its job exists whatever it reads; the read itself writes nothing but the plan)
    shown = catalog.entry_of(entry.dry_run, command)
    is_read_job = shown is not None and shown.kind == "RJ"
    skip = (support / "plans", support / "cache", support / "jobs")
    before = [snapshot(f, skip) for f in (support, music, rekordbox)]
    assert not (support / "plans").exists()
    env = call.run(entry, args, given, api=bind.default())
    assert env["outcome"] == "ok", env
    after = [snapshot(f, skip) for f in (support, music, rekordbox)]
    assert after == before  # every byte and every file outside plans/, cache/ and jobs/, library.db and rekordbox included
    if not is_read_job:  # no job at all: a dry run that is not a read job leaves no record of one
        assert not (support / "jobs").exists()
    if command in api_module.NO_PLAN_COMMANDS or command in WHAT_IFS:  # Discard and Undo run on what is there when --yes comes: no plan, no file
        assert "plan_id" not in env["data"] and not (support / "plans").exists()
    else:
        assert [p.name for p in (support / "plans").iterdir()] == [f"{env['data']['plan_id'][5:]}.json"]


def test_a_sync_preview_answer_saves_no_plan_of_its_own_and_the_phases_outcome_still_does(tmp_path):
    """`sync run --dry-run` answers `sync_preview`, whose `auto_upgrade` is the summary `{on, ready, places, place_notes}`
    (no rows) and whose `plan_id` is the stored sync plan the run takes: `save_plan` must neither crash on it nor make a
    second plan. The phase alone's answer (`Outcome`: its `results` list) is its plan."""
    root = make_root(tmp_path)
    api = CliApi(root.support, None, services())
    api._attach(root)
    preview = {"groups": [], "plan_id": "plan:0123456789ab",
               "auto_upgrade": {"on": True, "ready": [], "places": [], "place_notes": []}}
    assert api.save_plan("sync run", preview, "sync run --dry-run") is None
    assert api.save_plan("sync run", {**preview, "auto_upgrade": None}, "sync run --dry-run") is None
    phase = {"auto_upgrade": {"results": [{"track": "t1", "state": "done"}, {"track": "t2", "state": "waiting"}]}}
    plan_id = api.save_plan("sync run", phase, "sync run --auto-upgrade-only")
    plan = plan_store.load(root.support, plan_id, str(root.root))
    assert list(plan.items) == ["t1", "t2"] and plan.extra["command"] == "sync run --auto-upgrade-only"


def test_t9_covers_every_built_entry_with_a_dry_run():
    """A group that builds a command with a `--dry-run` adds its row to `T9`: until then the command is not covered."""
    built = {" ".join(e.command) for e in catalog.ENTRIES if e.dry_run and e.planned is None and e.command}
    assert built <= set(T9), f"add the dry run of {sorted(built - set(T9))} to T9"
    planned_with_cases = {c for c in T9 if any(" ".join(e.command) == c and e.dry_run for e in catalog.ENTRIES)}
    assert planned_with_cases == set(T9)


def test_a_rekordbox_reader_makes_no_lock_file_and_still_sees_a_writer(tmp_path):
    from discjockey.rekordbox import lock
    with lock.reader_lock(tmp_path) as free:
        assert free is True
    assert list(tmp_path.iterdir()) == []  # a read, and a dry run that is one, writes nothing
    with lock.writer_lock(tmp_path):
        with lock.reader_lock(tmp_path) as free:
            assert free is False
    with lock.reader_lock(tmp_path) as free:
        assert free is True


def test_upgrade_all_with_nothing_parked_is_a_dry_run_of_nothing_on_both_paths(lib):
    """No parked upgrade (the common state): `--all` selects no song, the preview of none answers ok with total 0, and
    `upgrade_preview(all=True)` says the same."""
    api = bind.default()
    for answer in (api.upgrade_preview(all=True), api.upgrade_preview([])):
        assert answer["ok"] and (answer["total"], answer["planned"], answer["items"], answer["space"]) == (0, 0, [], [])
    env = call.run(upgrade_row(), {}, Flags(dry_run=True, all=True), api=api)
    assert env["outcome"] == "ok" and env["data"]["total"] == 0 and "plan_id" in env["data"]


# --- --plan on a --dry-run is refused (design §2.2: a flag is never ignored) ---

# the command lines of the writes that take `--plan` (PLAN_TAKERS' commands, selections both ways) and one playlist change
PLAN_WITH_DRY_RUN = {
    "aiff convert (named songs)": ["aiff", "convert", "t1"],
    "aiff convert --all": ["aiff", "convert", "--all"],
    "aiff rename (named songs)": ["aiff", "rename", "t1"],
    "aiff rename --all": ["aiff", "rename", "--all"],
    "upgrade apply": ["upgrade", "apply", "t1", "--way", "same-track"],
    "playlist rename": ["playlist", "rename", "Hard_Bounce", "Hard_Bounce_2"],
    "tidy run --all": ["tidy", "run", "--all"],
    "tidy run (a file)": ["tidy", "run", "file:1"],
}


@pytest.mark.parametrize("name", PLAN_WITH_DRY_RUN)
def test_plan_with_a_dry_run_is_refused_and_no_plan_is_made(name, lib, capsys):
    before = (tree(lib.root), tree(lib.support))
    code = cli.main([*PLAN_WITH_DRY_RUN[name], "--dry-run", "--plan", "plan:000000000000", "--json"])
    env = json.loads(capsys.readouterr().out)
    assert (code, env["outcome"], env["reason"]) == (2, "bad_args", "conflicting_flags"), env
    assert env["message"] == parser.PLAN_ON_DRY_RUN
    assert (tree(lib.root), tree(lib.support)) == before  # no plan file, nothing else
