import copy
import json
import sqlite3
import threading
from types import SimpleNamespace
import time
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from audio_helpers import music, write_aiff
from batch_helpers import Lib, make_lib, needs_ffmpeg, prepared, services

from discjockey import auto_upgrade, batches, db, library, run
from discjockey.hub import views
from discjockey.pacing import Budget
from discjockey.sources import spotify, youtube_music
from discjockey.acquire import AcquireResult, Ready
from discjockey.events import (
    AccountUsage, ActionFinished, ActionStarted, BatchProgress, Cancelled, CancelToken, Message, ReadingPlaylist, Result,
    RunFinished, RunStarted,
)
from discjockey.library import Paths, empty_state, save_state
from discjockey.pacing import SharedPacer
from discjockey.models import Action, FetchedPlaylist, Plan, PlannedMove, PlaylistLine, SourceTrack, StoredRead
from discjockey.report import RunLog
from discjockey.settings import Account, Settings, save_settings

PLAYLISTS = "Hard_Bounce = https://open.spotify.com/playlist/0DiscjockeyExampleList\n"
TRACKS = [SourceTrack(f"t{i}", f"Song {i}", ("Artist",), "Al", None, 180000, None) for i in range(1, 4)]


@pytest.fixture
def paths(tmp_path, monkeypatch):
    p = Paths(tmp_path, support=tmp_path / ".support")
    p.data.mkdir()
    p.support.mkdir(parents=True, exist_ok=True)
    p.playlists_file.write_text(PLAYLISTS)
    p.spotify_app.write_text(json.dumps({"client_id": "cid"}))  # what Setup leaves: the login check looks for it
    p.spotify_token.write_text(json.dumps({"access_token": "A", "refresh_token": "R", "expires_at": 0}))
    monkeypatch.setattr(spotify, "load_session", lambda paths: spotify.Session("cid", paths.spotify_token, {}))
    monkeypatch.setattr(spotify, "fetch_playlist", lambda s, line: FetchedPlaylist(line, list(TRACKS), []))
    return p


class FakeAcquirer:
    def __init__(self, on_call=None):
        self.on_call, self.calls = on_call, 0

    def acquire(self, track, rejected, workdir, lossless_only, tracker, better_than=None, exact=None, upload=None):
        self.calls += 1
        if self.on_call:
            self.on_call(self.calls, tracker)
        f = workdir / "q.aiff"
        f.write_bytes(b"audio")
        return AcquireResult("ready", Ready(f, "lossless", "qobuz", "q", "flac", None, "ok"))


def test_prepare_plans_and_needs_qobuz(paths):
    events = []
    prep = run.prepare(paths, emit=events.append)
    assert [a.kind for a in prep.plan.actions] == ["acquire"] * 3 and prep.needs_qobuz
    assert any(isinstance(e, Message) and "Reading your playlists..." == e.text for e in events)
    assert run.budget_text(prep).startswith("Qobuz today: 0 of 80 used")


def test_prepare_reports_recovered_steps(paths):
    state = empty_state()
    state["pending"].append({"track_id": "t9", "renames": [[".discjockey/.tmp/t9/x.aiff", "Library/A/x.aiff"]],
                             "entry": {"artist": "A", "title": "Lost", "path": "Library/A/x.aiff"}})
    save_state(paths, state)
    events = []
    prep = run.prepare(paths, emit=events.append)
    warnings = [e.text for e in events if isinstance(e, Message) and e.level == "warning"]
    assert warnings and "Lost" in warnings[0]
    assert prep.log.section("errors")


def test_prepare_reports_the_steps_the_migration_finished(paths):
    # a state.json still holding an interrupted step: the move into library.db finishes it, and the run's report
    # lists it as well as the messages
    (paths.root / "Library" / "F").mkdir(parents=True)
    (paths.root / "Library" / "F" / "A - Lost.aiff").write_bytes(b"audio")
    entry = {"artist": "A", "title": "Lost", "folder": "F", "path": "Library/F/A - Lost.aiff", "status": "lossless"}
    old = {"version": 1, "tracks": {"t9": {**entry, "path": None, "status": "missing"}},
           "pending": [{"track_id": "t9", "renames": [[".discjockey/.tmp/t9/a.aiff", "Library/F/A - Lost.aiff"]],
                        "entry": entry}], "qobuz_usage": {"days": {}, "signals": []}, "never": {}}
    library.write_json_atomic(paths.state_file, old)
    events = []
    prep = run.prepare(paths, emit=events.append)
    said = [e.text for e in events if isinstance(e, Message) and "Finished an interrupted step" in e.text]
    assert len(said) == 1  # said once
    notes = [r.note for r in prep.log.section("recovered")]
    assert len(notes) == 1 and "Lost" in notes[0] and notes[0] == said[0]
    assert prep.log.section("errors") == []


def test_prepare_closes_a_tidy_up_a_crash_left_open_and_says_so(paths):
    state = empty_state()
    for key in ("s1", "s2"):
        rel = f"Library/Old/A - {key}.aiff"
        (paths.root / rel).parent.mkdir(parents=True, exist_ok=True)
        (paths.root / rel).write_bytes(f"audio of {key}".encode())
        state["tracks"][key] = {"artist": "A", "title": key, "path": rel, "status": "lossless", "folder": "New",
                                "in_playlists": True}
    save_state(paths, state)
    ids = {k: e["file_id"] for k, e in library.load_state(paths)["tracks"].items()}
    moves = [PlannedMove("file", ids[k], f"A - {k}", f"Library/Old/A - {k}.aiff", f"Library/New/A - {k}.aiff",
                         None, "app", "app") for k in ("s1", "s2")]
    with db.connect(paths.db_file) as conn:  # a batch that was started, and nothing moved before the crash
        batch = db.start_batch(conn, started_by="tidy", about=None, undoes=None, moves=moves,
                               now=datetime(2026, 1, 1))
    events = []
    prep = run.prepare(paths, emit=events.append)
    said = [e.text for e in events if isinstance(e, Message) and "tidy-up was stopped" in e.text]
    assert said and "stopped before it moved anything" in said[0]
    assert prep.log.section("recovered")
    for key in ("s1", "s2"):  # the files not reached stay where they are
        assert (paths.root / f"Library/Old/A - {key}.aiff").exists()
        assert not (paths.root / f"Library/New/A - {key}.aiff").exists()
    with db.connect(paths.db_file) as conn:
        assert db.open_batches(conn) == []
        assert db.batch(conn, batch) is None and db.batch_moves(conn, batch) == []  # nothing moved: no batch is kept


def test_setup_problems_are_reported_not_raised_raw(paths):
    paths.playlists_file.write_text("Bouncy =\n")
    with pytest.raises(run.SetupProblem, match="line 1"):
        run.prepare(paths)


def test_execute_writes_everything_and_announces_the_end(paths, monkeypatch):
    monkeypatch.setattr(run, "Acquirer", lambda *a, **k: FakeAcquirer())
    events = []
    prep = run.prepare(paths)
    code, report = run.execute(prep, None, emit=events.append)
    assert code == 0 and report.exists() and report.with_suffix(".json").exists()
    assert isinstance(events[-1], RunFinished) and events[-1].exit_code == 0
    assert sum(isinstance(e, ActionFinished) for e in events) == 3
    assert (paths.data / "not_lossless.md").exists()


def test_stop_from_another_thread_gives_every_action_a_result(paths, monkeypatch):
    """The hub runs execute() in a worker thread and stops it from its window (here: the test's main thread)."""
    token = CancelToken()
    second_track_started = threading.Event()
    release = threading.Event()

    def on_call(n, tracker):
        if n == 2:
            second_track_started.set()
            release.wait(5)
            tracker.progress(1, 10, "bytes")  # the next progress report notices the stop

    monkeypatch.setattr(run, "Acquirer", lambda *a, **k: FakeAcquirer(on_call))
    prep = run.prepare(paths)
    outcome = {}
    worker = threading.Thread(target=lambda: outcome.update(result=run.execute(prep, None, token=token)))
    worker.start()
    assert second_track_started.wait(5)
    token.cancel()
    release.set()
    worker.join(5)
    code, report = outcome["result"]
    assert code == 130
    results = json.loads(report.with_suffix(".json").read_text())["results"]
    assert [r["section"] for r in results] == ["new_lossless", "queued", "queued"]
    assert results[1]["note"] == "stopped before this track was done"
    assert not any((paths.tmp).iterdir())


def usages(events):
    return [(e.service, e.used, e.allowance) for e in events if isinstance(e, AccountUsage)]


@pytest.mark.parametrize("skipped, expected", [(False, [("qobuz", 7, 60)]), (True, [])])
def test_a_sync_says_todays_qobuz_count_before_it_downloads(paths, monkeypatch, skipped, expected):
    """Before `RunStarted`, so a front end has the count before the first download; nothing without Qobuz. A sync with
    nothing to download says it too."""
    monkeypatch.setattr(run, "Acquirer", lambda *a, **k: FakeAcquirer())
    save_settings(paths.settings_file, Settings(qobuz_skipped=skipped, accounts={"youtube": Account("chrome", 30)}))
    today = date.today()
    state = library.open_state(paths)
    state["qobuz_usage"] = {"days": {(today - timedelta(days=1)).isoformat(): 60, today.isoformat(): 7}, "signals": []}
    library.save_state(paths, state)
    events = []
    run.execute(run.prepare(paths), None, emit=events.append)
    assert usages(events) == expected
    if expected:
        first = next(i for i, e in enumerate(events) if isinstance(e, AccountUsage))
        assert first < next(i for i, e in enumerate(events) if isinstance(e, RunStarted))
    monkeypatch.setattr(spotify, "fetch_playlist", lambda s, line: FetchedPlaylist(line, [], []))
    quiet = []
    run.finish_quietly(run.prepare(paths), emit=quiet.append)
    assert usages(quiet) == expected


def test_a_run_starts_with_the_time_the_plan_said_and_counts_down_by_the_download(paths, monkeypatch):
    """One state through both: the plan's outlook before the start and the run's first song say the same downloads and
    the same time, those of what fits today (20 of 30), not of the songs that will wait. Each download counts against
    today's limit and leaves the song's `acquire` behind, so the count falls by one a song and ends at none."""
    tracks = [SourceTrack(f"t{i}", f"Song {i}", ("Artist",), "Al", None, 180000, None) for i in range(1, 31)]
    monkeypatch.setattr(spotify, "fetch_playlist", lambda s, line: FetchedPlaylist(line, tracks, []))
    save_settings(paths.settings_file, Settings(auto_upgrade=False))
    today = date.today()
    state = library.open_state(paths)
    state["qobuz_usage"] = {"days": {(today - timedelta(days=1)).isoformat(): 60, today.isoformat(): 40},
                            "signals": []}
    library.save_state(paths, state)

    class Counting(FakeAcquirer):
        def __init__(self, budget):
            super().__init__()
            self.budget = budget

        def acquire(self, track, rejected, workdir, *args, **kwargs):
            if self.budget.exhausted():
                return AcquireResult("queued", note=self.budget.why_exhausted())
            self.budget.count()
            return super().acquire(track, rejected, workdir, *args, **kwargs)

    monkeypatch.setattr(run, "Acquirer", lambda qobuz, fallback, budget, *a, **k: Counting(budget))
    prep = run.prepare(paths)
    rows = [{"id": a.track_id, "kind": a.kind, "run": n, "section": "Hard_Bounce", "left_out": None}
            for n, a in enumerate(prep.plan.actions)]
    plan = views.sync_outlook(rows, [r["id"] for r in rows], views.moneys(prep.state, prep.settings, today),
                              ["Hard_Bounce"])
    events = []
    run.execute(prep, None, emit=events.append)
    started = [e for e in events if isinstance(e, ActionStarted)]
    assert plan["today"] == started[0].downloads_left == 20
    assert f"{plan['time_value_text']} {plan['time_unit_text']} left" == started[0].left_text == "~25 min left"
    assert [e.downloads_left for e in started] == [max(0, 20 - n) for n in range(30)]
    assert started[-1].left_text is None


def test_todays_room_is_the_plans_rule_over_the_records_and_the_day_as_they_are_when_asked(paths):
    day = [date(2027, 1, 1)]
    state = empty_state()
    state["qobuz_usage"] = {"days": {"2027-01-01": 80}, "signals": []}

    def room(**settings):
        budget = Budget(state, lambda: None, Settings(**settings), today=lambda: day[0])
        return run.downloads_room(budget), budget

    assert room()[0] == 0  # 60 a day and 20 carried over, all used
    asked = room()[1]
    day[0] = date(2027, 1, 2)  # past midnight, the run still going
    assert run.downloads_room(asked) == 60
    asked.stopped = True  # paused after failed requests: Qobuz's songs wait for the next run, whatever is left
    assert run.downloads_room(asked) == 0
    assert room(qobuz_skipped=True)[0] is None  # only the free sources
    assert room(qobuz_skipped=True, accounts={"youtube": Account("chrome", 30)})[0] == 40  # 30 and 10 carried over


def test_finish_quietly_without_actions(paths, monkeypatch):
    monkeypatch.setattr(spotify, "fetch_playlist", lambda s, line: FetchedPlaylist(line, [], []))
    prep = run.prepare(paths)
    code, report = run.finish_quietly(prep)
    assert code == 0 and report.exists() and paths.state_file.exists()


def test_execute_lets_qobuz_calls_notice_a_stop(paths, monkeypatch):
    class FakeQobuz:
        check = None

        def close(self):
            pass

    monkeypatch.setattr(run, "Acquirer", lambda *a, **k: FakeAcquirer())
    token, qobuz = CancelToken(), FakeQobuz()
    run.execute(run.prepare(paths), qobuz, token=token)
    assert qobuz.check == token.check  # a Qobuz search or link request that hangs still reacts to Stop


def test_execute_lets_fallback_searches_notice_a_stop(paths, monkeypatch):
    seen = {}
    monkeypatch.setattr(run, "FallbackSource", lambda **kw: seen.update(kw))
    monkeypatch.setattr(run, "Acquirer", lambda *a, **k: FakeAcquirer())
    token = CancelToken()
    run.execute(run.prepare(paths), None, token=token)
    assert seen["check"] == token.check


def test_a_step_that_could_not_be_finished_keeps_its_downloaded_file(paths, monkeypatch):
    from discjockey import library
    src = ".discjockey/.tmp/t9/x.aiff"
    (paths.root / src).parent.mkdir(parents=True)
    (paths.root / src).write_bytes(b"audio")
    state = empty_state()
    state["pending"].append({"track_id": "t9", "renames": [[src, "Library/A/x.aiff"]],
                             "entry": {"artist": "A", "title": "Stuck", "path": "Library/A/x.aiff"}})
    save_state(paths, state)

    def refuse(root, s, d):
        raise PermissionError("Operation not permitted")

    monkeypatch.setattr(library, "safe_rename", refuse)
    prep = run.prepare(paths)
    assert len(prep.state["pending"]) == 1  # tried again on the next start...
    assert (paths.root / src).read_bytes() == b"audio"  # ...and its file is still there for that


# --- for the hub: problem kinds, Stop while reading Spotify, the fetched playlists ---

def test_prepare_says_which_playlist_it_reads(paths):
    paths.playlists_file.write_text(PLAYLISTS + "Bouncy = https://open.spotify.com/playlist/3DiscjockeyExampleList\n")
    events = []
    run.prepare(paths, read_only=True, emit=events.append)
    assert [e for e in events if isinstance(e, ReadingPlaylist)] == [
        ReadingPlaylist(1, 2, "Hard_Bounce"), ReadingPlaylist(2, 2, "Bouncy")]


def test_prepare_keeps_the_fetched_playlists(paths):
    prep = run.prepare(paths, read_only=True)
    assert [fp.line.folder for fp in prep.fetched] == ["Hard_Bounce"]
    assert [t.id for t in prep.fetched[0].tracks] == ["t1", "t2", "t3"]
    assert [line.folder for line in prep.lines] == ["Hard_Bounce"]


@pytest.mark.parametrize("text,kind", [
    (None, "not_set_up"),
    ("# nothing active yet\n", "not_set_up"),
    ("Bouncy =\n", "config_invalid"),
])
def test_setup_problem_kinds_for_playlists_txt(paths, text, kind):
    if text is None:
        paths.playlists_file.unlink()
    else:
        paths.playlists_file.write_text(text)
    with pytest.raises(run.SetupProblem) as excinfo:
        run.prepare(paths)
    assert excinfo.value.kind == kind


def test_setup_problem_kind_for_a_broken_settings_file(paths):
    paths.support.mkdir(parents=True, exist_ok=True)
    paths.settings_file.write_text("{not json")
    with pytest.raises(run.SetupProblem) as excinfo:
        run.prepare(paths)
    assert excinfo.value.kind == "config_invalid"


@pytest.mark.parametrize("kind", ["not_set_up", "login_expired", "offline", "playlist_unreadable"])
def test_setup_problem_kind_from_spotify(paths, monkeypatch, kind):
    def fail(s, line):
        raise spotify.SpotifyError("Spotify says no", kind)

    monkeypatch.setattr(spotify, "fetch_playlist", fail)
    with pytest.raises(run.SetupProblem) as excinfo:
        run.prepare(paths)
    assert excinfo.value.kind == kind and str(excinfo.value) == "Spotify says no"


def test_a_missing_login_stops_before_any_network_call(paths, monkeypatch):
    paths.spotify_token.unlink()

    def never(*a, **k):
        raise AssertionError("no playlist may be read without a login")

    monkeypatch.setattr(spotify, "load_session", never)
    monkeypatch.setattr(spotify, "fetch_playlist", never)
    monkeypatch.setattr(spotify, "_http", never)
    rec = []
    with pytest.raises(run.SetupProblem) as excinfo:
        run.prepare(paths, emit=rec.append)
    assert excinfo.value.kind == "not_set_up" and excinfo.value.service == "spotify"
    assert str(excinfo.value) == "Spotify is not set up yet. Connect it in Settings."
    assert not [e for e in rec if isinstance(e, ReadingPlaylist)]


def test_a_service_problem_names_its_service(paths, monkeypatch):
    def fail(s, line):
        raise spotify.SpotifyError("Spotify says no", "login_expired")

    monkeypatch.setattr(spotify, "fetch_playlist", fail)
    with pytest.raises(run.SetupProblem) as excinfo:
        run.prepare(paths)
    assert excinfo.value.service == "spotify"


def test_qobuz_problem_kinds(paths, monkeypatch):
    prep = run.prepare(paths)
    with pytest.raises(run.SetupProblem) as excinfo:  # no .streamrip/config.toml yet
        run.open_qobuz(prep)
    assert excinfo.value.kind == "not_set_up"
    assert library.load_state(paths)["qobuz_usage"]["signals"] == []  # not a warning sign from Qobuz: nothing recorded

    from discjockey import qobuz
    cfg = qobuz.config_file(paths)
    cfg.parent.mkdir(parents=True)
    cfg.write_text("")

    def refuse(cls, p):
        raise run.QobuzError("Qobuz did not accept your login. Sign in to Qobuz again with your e-mail address and password.")

    monkeypatch.setattr(run.QobuzSource, "open", classmethod(refuse))
    with pytest.raises(run.SetupProblem) as excinfo:
        run.open_qobuz(prep)
    assert excinfo.value.kind == "qobuz_login_failed"
    assert library.load_state(paths)["qobuz_usage"]["signals"][0]["kind"] == "login_failed"  # recorded: it counts to the pause


def test_stop_while_spotify_asks_to_wait(paths, monkeypatch):
    """The hub's Stop reaches a Spotify read that waits out a rate limit, within about a second."""
    import time

    from discjockey.events import Cancelled, CancelToken
    paths.spotify_app.write_text(json.dumps({"client_id": "cid"}))
    paths.spotify_token.write_text(json.dumps({"access_token": "A", "refresh_token": "R",
                                               "expires_at": time.time() + 3600}))
    monkeypatch.undo()  # the real load_session and fetch_playlist
    monkeypatch.setattr(spotify, "_http", lambda *a, **k: (429, {"retry-after": "100"}, b""))
    token = CancelToken()
    threading.Timer(0.2, token.cancel).start()
    started = time.monotonic()
    with pytest.raises(Cancelled):
        run.prepare(paths, read_only=True, token=token)
    assert time.monotonic() - started < 2


def test_stop_between_playlists(paths, monkeypatch):
    from discjockey.events import Cancelled, CancelToken
    paths.playlists_file.write_text(PLAYLISTS + "Other = https://open.spotify.com/playlist/3DiscjockeyExampleList\n")
    token = CancelToken()
    read = []

    def fetch(s, line):
        read.append(line.folder)
        token.cancel()
        return FetchedPlaylist(line, [], [])

    monkeypatch.setattr(spotify, "fetch_playlist", fetch)
    with pytest.raises(Cancelled):
        run.prepare(paths, read_only=True, token=token)
    assert read == ["Hard_Bounce"]


# --- partial plans: the hub runs only what the user saw and left ticked ---

def test_action_key():
    t = TRACKS[0]
    assert run.action_key(Action("acquire", "t1", "A", t, (0, 0))) == ("acquire", "t1", "Library/A")
    assert run.action_key(Action("adopt_bought", "t1", "B", t, (0, 0), src="Library/A/x.aiff",
                                 dest_dir="Library/B")) == ("adopt_bought", "t1", "Library/B")


def test_select_actions_runs_only_ticked_ones_and_lists_the_rest(paths):
    prep = run.prepare(paths, read_only=True)
    keys = [run.action_key(a) for a in prep.plan.actions]
    previewed = set(keys[:2])  # the third track was added in Spotify after the preview
    run.select_actions(prep, previewed, {keys[0]})
    assert [a.track_id for a in prep.plan.actions] == ["t1"]
    notes = {r.track_id: r.note for r in prep.log.section("queued")}
    assert notes == {"t2": "left out of this run by you", "t3": "new since the preview, next run"}


def test_select_actions_decides_whether_qobuz_is_needed(paths, monkeypatch):
    prep = run.prepare(paths, read_only=True)
    bought = Action("adopt_bought", "t9", "Hard_Bounce", TRACKS[0], (0, 0), src="Library/B/x.aiff",
                    dest_dir="Library/Hard_Bounce")
    prep.plan.actions.append(bought)
    run.select_actions(prep, {run.action_key(a) for a in prep.plan.actions}, {run.action_key(bought)})
    assert not prep.needs_qobuz
    monkeypatch.setattr(run.QobuzSource, "open", classmethod(lambda cls, p: pytest.fail("no Qobuz login needed")))
    assert run.open_qobuz(prep) is None


def test_a_bought_file_whose_target_changed_is_not_run(paths):
    prep = run.prepare(paths, read_only=True)
    seen = ("adopt_bought", "t1", "Library/Old_Target")
    prep.plan.actions = [Action("adopt_bought", "t1", "Hard_Bounce", TRACKS[0], (0, 0), src="Library/B/x.aiff",
                                dest_dir="Library/Hard_Bounce")]
    run.select_actions(prep, {seen}, {seen})
    assert prep.plan.actions == [] and prep.log.section("queued")[0].note == "new since the preview, next run"


class KbpsFallback:
    def __init__(self, rates):
        self.rates, self.asked = rates, []

    def stream_kbps(self, source, source_id):
        self.asked.append(source_id)
        rate = self.rates[source_id]
        if isinstance(rate, Exception):
            raise rate
        return rate


def _lossy(source_id, **extra):
    return {"artist": "A", "title": source_id, "status": "not_lossless", "path": f"Library/F/{source_id}.aiff",
            "source": "youtube_music", "source_id": source_id, **extra}


def test_fill_kbps_asks_only_lossy_downloads_without_a_bitrate():
    state = {"tracks": {
        "a": _lossy("a"), "b": _lossy("b", source_kbps=140), "c": _lossy("c"),
        "d": {**_lossy("d"), "status": "lossless", "source": "qobuz"},
        "e": {**_lossy("e"), "source": "manual"},
    }}
    events = []
    fb = KbpsFallback({"a": 131, "c": RuntimeError("Video unavailable")})
    assert run.fill_kbps(state, fb, events.append) == 1
    assert sorted(fb.asked) == ["a", "c"]
    assert state["tracks"]["a"]["source_kbps"] == 131
    assert not state["tracks"]["c"].get("source_kbps")  # tried again next sync
    assert state["tracks"]["b"]["source_kbps"] == 140
    assert any(isinstance(e, Message) and e.level == "debug" and "Video unavailable" in e.text for e in events)


def test_fill_kbps_does_nothing_when_all_are_known():
    assert run.fill_kbps({"tracks": {"b": _lossy("b", source_kbps=140)}}, None) == 0


def test_needs_qobuz_is_false_when_qobuz_is_skipped(paths):
    save_settings(paths.settings_file, Settings(qobuz_skipped=True))
    prep = run.prepare(paths)
    assert prep.plan.actions and not prep.needs_qobuz
    assert run.open_qobuz(prep) is None


def test_budget_text_has_a_line_per_service(paths):
    save_settings(paths.settings_file, Settings(accounts={"youtube": Account("chrome", 30)}))
    lines = run.budget_text(run.prepare(paths)).splitlines()
    assert [line.split(" today")[0] for line in lines] == ["Qobuz", "YouTube Premium"]
    save_settings(paths.settings_file, Settings(qobuz_skipped=True, accounts={"youtube": Account("chrome", 30)}))
    assert run.budget_text(run.prepare(paths)).startswith("YouTube Premium today:")


def test_execute_hands_the_logins_and_account_budgets_on(paths, monkeypatch):
    save_settings(paths.settings_file, Settings(accounts={"soundcloud": Account("firefox", 60),
                                                          "youtube": Account("chrome", 30)}))
    seen = {}
    monkeypatch.setattr(run, "FallbackSource", lambda **kw: seen.update(fallback=kw))

    def acquirer(*a, **kw):
        seen["accounts"] = kw["accounts"]
        return FakeAcquirer()

    monkeypatch.setattr(run, "Acquirer", acquirer)
    run.execute(run.prepare(paths), None)
    assert seen["fallback"]["logins"] == {"soundcloud": ("firefox", None), "youtube": ("chrome", None)}
    assert list(seen["accounts"]) == ["youtube", "soundcloud"]
    assert seen["accounts"]["youtube"].service == "youtube"


def test_a_free_youtube_login_is_not_handed_to_downloads(paths, monkeypatch):
    free = {"ok": False, "problem": "no_premium", "kbps": 129, "at": "2026-10-20T21:47:00"}
    save_settings(paths.settings_file, Settings(accounts={"soundcloud": Account("firefox", 60),
                                                          "youtube": Account("chrome", 30, last_check=free)}))
    seen = {}
    monkeypatch.setattr(run, "FallbackSource", lambda **kw: seen.update(fallback=kw))
    monkeypatch.setattr(run, "Acquirer", lambda *a, **kw: seen.update(accounts=kw["accounts"]) or FakeAcquirer())
    prep = run.prepare(paths)
    run.execute(prep, None)
    assert seen["fallback"]["logins"] == {"soundcloud": ("firefox", None)}  # no cookies for YouTube
    assert list(seen["accounts"]) == ["soundcloud"]  # no YouTube budget: no usage row, no limit, no auto-stop
    assert [line.split(" today")[0] for line in run.budget_text(prep).splitlines()] == ["Qobuz", "SoundCloud Go+"]


STOPPED = {"failures_in_a_row": 3, "download_failed_in_row": True, "stopped": True}


def stop_services(paths):
    """Qobuz and YouTube stored as paused by the auto-stop (a failed run, in any process)."""
    state = library.open_state(paths)
    for service in ("qobuz", "youtube"):
        state[f"{service}_usage"] = {"days": {}, "signals": [], "streak": dict(STOPPED)}
    library.save_state(paths, state)


def test_execute_ends_the_pause_of_an_earlier_run_before_any_download(paths, monkeypatch):
    save_settings(paths.settings_file, Settings(accounts={"youtube": Account("chrome", 30)}))
    stop_services(paths)
    seen = {}

    def acquirer(qobuz, fallback, budget, pacer, *a, **kw):
        seen.update(qobuz=budget.stopped, youtube=kw["accounts"]["youtube"].stopped, pacer=pacer)
        return FakeAcquirer()

    monkeypatch.setattr(run, "Acquirer", acquirer)
    run.execute(run.prepare(paths), None)
    assert seen["qobuz"] is False and seen["youtube"] is False
    state = library.load_state(paths)
    assert "streak" not in state["qobuz_usage"] and "streak" not in state["youtube_usage"]


def test_execute_builds_this_macs_pacer_unless_given_one(paths, monkeypatch):
    seen = []
    monkeypatch.setattr(run, "Acquirer", lambda qobuz, fallback, budget, pacer, *a, **kw: seen.append(pacer) or FakeAcquirer())
    run.execute(run.prepare(paths), None)
    given = object()
    run.execute(run.prepare(paths), None, pacer=given)
    assert isinstance(seen[0], SharedPacer) and seen[0].support == paths.support and seen[1] is given


def test_finish_quietly_ends_the_pause_too(paths, monkeypatch):
    monkeypatch.setattr(spotify, "fetch_playlist", lambda s, line: FetchedPlaylist(line, [], []))
    stop_services(paths)
    run.finish_quietly(run.prepare(paths))
    state = library.load_state(paths)
    assert "streak" not in state["qobuz_usage"] and "streak" not in state["youtube_usage"]
    assert state["qobuz_usage"]["signals"] == []  # the warning signs themselves stay


# --- the scan before planning (plan library stage 1, task 3.3) ---

def placed(paths, key="t1", rel="Library/Hard_Bounce/Artist - Song 1.aiff"):
    """A song of the playlist Discjockey placed as lossless (records and a real small AIFF)."""
    (paths.root / rel).parent.mkdir(parents=True, exist_ok=True)
    write_aiff(paths.root / rel, music(1))
    state = empty_state()
    state["tracks"][key] = {"artist": "Artist", "title": "Song 1", "folder": "Hard_Bounce", "path": rel,
                            "status": "lossless", "source": "qobuz", "source_id": "q1", "source_format": "flac",
                            "duration_ms": 180000, "aliases": [], "in_playlists": True, "rejected_sources": [],
                            "added": "2026-10-01T10:00:00", "last_attempt": "2026-10-01",
                            "last_upgrade_check": date.today().isoformat()}
    save_state(paths, state)
    return rel


def test_a_file_moved_by_hand_is_not_downloaded_again(paths):
    rel = placed(paths)
    mine = paths.library / "My crate" / "Artist - Song 1.aiff"
    mine.parent.mkdir()
    (paths.root / rel).rename(mine)
    events = []
    prep = run.prepare(paths, emit=events.append)
    assert "t1" not in [a.track.id for a in prep.plan.actions if a.kind == "acquire"]
    e = library.load_state(paths)["tracks"]["t1"]
    assert (e["path"], e["placed_by"]) == ("Library/My crate/Artist - Song 1.aiff", "user")
    assert "Checked your Library: 1 file you moved." in [m.text for m in events if isinstance(m, Message)]


def acquires(prep, key="t1"):
    return [(a.track.id, a.reason) for a in prep.plan.actions if a.kind == "acquire" and a.track.id == key]


def song_row(paths, key="t1"):
    with db.connect(paths.db_file) as conn:
        return conn.execute("SELECT f.id, f.path, f.missing_since, s.file_gone FROM songs s JOIN files f ON f.song = s.id "
                            "WHERE s.key = ?", (key,)).fetchall()


def test_a_playlist_song_whose_file_is_missing_is_neither_downloaded_nor_deleted_and_links_back(paths):
    """The user's repro (issue 43): the sync plans nothing for it, keeps its row, and relinks when the file is back."""
    rel = placed(paths)
    (file_id, *_), = song_row(paths)
    aside = paths.root / "aside.aiff"
    (paths.root / rel).rename(aside)
    prep = run.prepare(paths)
    assert acquires(prep) == [] and [a.track.id for a in prep.plan.actions] == ["t2", "t3"]
    [(fid, path, since, gone)] = song_row(paths)
    assert fid == file_id and since is not None and gone is None
    assert library.load_state(paths)["tracks"]["t1"]["path"] == rel and not prep.plan.dropped
    aside.rename(paths.root / rel)  # put back
    prep = run.prepare(paths)
    assert acquires(prep) == []
    assert song_row(paths) == [(file_id, rel.removeprefix("Library/"), None, None)]


def test_download_again_on_a_missing_playlist_song_plans_a_redownload_unless_the_file_is_back(paths):
    rel = placed(paths)
    (paths.root / rel).rename(paths.root / "aside.aiff")
    run.prepare(paths)
    with db.connect(paths.db_file) as conn:  # what the user's Download again sets
        conn.execute("UPDATE songs SET file_gone = '2026-11-18' WHERE key = 't1'")
    prep = run.prepare(paths)
    assert acquires(prep) == [("t1", "redownload")]
    (paths.root / "aside.aiff").rename(paths.root / rel)  # back before the download: the scan cancels it
    prep = run.prepare(paths)
    assert acquires(prep) == []
    assert song_row(paths)[0][2:] == (None, None)


def test_download_again_on_a_missing_playlist_song_with_a_parked_upgrade_plans_no_download(paths):
    rel = placed(paths)
    (paths.root / rel).rename(paths.root / "aside.aiff")
    (paths.root / "Upgrades ready/Hard_Bounce").mkdir(parents=True)
    write_aiff(paths.root / "Upgrades ready/Hard_Bounce/Artist - Song 1.aiff", music(2))
    state = library.load_state(paths)  # Download again on a song with a parked upgrade
    state["tracks"]["t1"].update(file_gone="2026-11-18", upgrade={
        "file": "Upgrades ready/Hard_Bounce/Artist - Song 1.aiff", "source": "qobuz", "source_id": "q9",
        "source_format": "flac", "found": "2026-11-01", "alignment": {"result": "exact"}})
    save_state(paths, state)
    prep = run.prepare(paths)
    assert acquires(prep) == [] and [a.kind for a in prep.plan.actions if a.track.id == "t1"] == []
    e = library.load_state(paths)["tracks"]["t1"]
    assert e["upgrade"] is not None and e["file_gone"] == "2026-11-18" and e["missing_since"] is not None


def test_a_read_scans_the_library_and_stores_it_but_decides_nothing(paths):
    rel = placed(paths)
    (paths.root / rel).unlink()
    prep = run.prepare(paths, read_only=True)  # the window's refresh and `sync read`
    stored = library.load_state(paths)["tracks"]["t1"]
    assert stored["missing_since"] is not None and stored["file_gone"] is None  # it waits: nothing is decided
    assert prep.state["tracks"]["t1"]["path"] == rel and prep.state["tracks"]["t1"]["missing_since"] is not None


def test_without_the_lock_the_plan_reads_the_last_scan_and_writes_nothing(paths):
    rel = placed(paths)
    (paths.root / rel).unlink()

    @contextmanager
    def taken():
        yield False
    prep = run.prepare(paths, read_only=True, lock=taken)
    assert library.load_state(paths)["tracks"]["t1"]["path"] == rel  # not scanned: nothing written
    assert prep.state["tracks"]["t1"]["path"] == rel


def test_prepare_builds_only_the_snapshots_it_needs(paths, monkeypatch):
    placed(paths)
    built = []
    snapshot = db.snapshot
    monkeypatch.setattr(db, "snapshot", lambda *a, **kw: built.append(1) or snapshot(*a, **kw))
    run.prepare(paths)
    assert len(built) == 2  # one for finishing interrupted steps, one after the scan for the plan
    built.clear()
    run.prepare(paths, read_only=True)
    assert len(built) == 1


def test_a_dry_run_on_a_library_not_yet_migrated_finishes_no_pending_step(paths):
    tmp = paths.data / ".tmp" / "t9" / "x.aiff"
    tmp.parent.mkdir(parents=True)
    write_aiff(tmp, music(1, 0))
    v1 = {"version": 1, "tracks": {}, "never": {}, "qobuz_usage": {"days": {}, "signals": []},
          "pending": [{"track_id": "t9", "renames": [[".discjockey/.tmp/t9/x.aiff", "Library/A/x.aiff"]],
                       "entry": {"artist": "A", "title": "Lost", "folder": "A", "path": "Library/A/x.aiff",
                                 "status": "lossless", "source": "qobuz", "source_id": "q1"}}]}
    library.write_json_atomic(paths.state_file, v1, indent=2)
    before = paths.state_file.read_bytes()
    prep = run.prepare(paths, read_only=True)
    assert tmp.exists() and not (paths.library / "A" / "x.aiff").exists()  # no music file was changed
    assert paths.state_file.read_bytes() == before and not paths.db_file.exists()  # recording the read made none
    assert len(prep.state["pending"]) == 1
    run.prepare(paths)  # the next sync finishes the step and moves the records
    assert (paths.library / "A" / "x.aiff").exists() and paths.db_file.exists()


def test_the_scan_waits_while_a_step_is_pending(paths):
    rel = placed(paths)
    state = library.load_state(paths)
    state["pending"].append({"track_id": "t9", "renames": [[".discjockey/.tmp/t9/x.aiff", "Library/A/x.aiff"]],
                             "entry": None})
    save_state(paths, state)
    (paths.root / rel).unlink()
    run.prepare(paths, read_only=True)  # a dry run doesn't finish the step: its files are between two places
    assert library.load_state(paths)["tracks"]["t1"]["path"] == rel


def test_an_ambiguous_result_carries_the_song_key_not_the_tracks_own_id(paths, monkeypatch):
    qobuz_track = SourceTrack("900000001", "Song", ("Artist",), "Al", None, 180000, None, service="qobuz")
    monkeypatch.setattr(run.planner, "plan", lambda *a, **k: Plan(
        {"tracks": {}}, [], [("t1", qobuz_track, "Hard_Bounce", ["Library/A/x.aiff"])], []))
    prep = run.prepare(paths, read_only=True)
    assert [(r.track_id, r.title) for r in prep.log.section("ambiguous")] == [("t1", "Song")]


# --- the user's own songs (plan library stage 4, task 3.6) ---

def _used_today(n):
    state = empty_state()
    state["qobuz_usage"] = {"days": {date.today().isoformat(): n}, "signals": []}
    return state


@pytest.mark.parametrize("used, room", [(0, 25), (30, 25), (60, 10), (79, 0), (80, 0)])
def test_first_check_room_is_at_most_half_of_what_qobuz_has_left_today(used, room):
    # 60 a day and 20 carried over from a quiet yesterday: 80 today
    assert run.first_check_room(_used_today(used), Settings()) == room


def test_first_check_room_without_qobuz_is_the_cap():
    assert run.first_check_room(_used_today(80), Settings(qobuz_skipped=True)) == run.FIRST_CHECKS_PER_RUN == 25


def test_prepare_and_replan_plan_with_the_first_check_room(paths, monkeypatch):
    seen = []
    real = run.planner.plan
    monkeypatch.setattr(run.planner, "plan", lambda *a, **k: seen.append(k.get("first_checks")) or real(*a, **k))
    prep = run.prepare(paths, read_only=True)  # the preview shows what the run does (W9)
    run.replan(prep)
    assert seen == [25, 25]


def own_song(paths):
    """A song of the user's own (`local:1`) with a file: Song 1 of the playlist, 0.5 s longer."""
    rel = "Library/Mine/Artist - Song 1.aiff"
    (paths.root / rel).parent.mkdir(parents=True, exist_ok=True)
    write_aiff(paths.root / rel, music(1))
    state = empty_state()
    state["tracks"]["local:1"] = {"artist": "Artist", "title": "Song 1", "folder": "", "path": rel,
                                  "status": "lossless", "source": "manual", "source_id": None, "source_format": "flac",
                                  "duration_ms": 180500, "aliases": [], "in_playlists": False, "rejected_sources": [],
                                  "added": "2026-10-01T10:00:00", "last_attempt": None,
                                  "last_upgrade_check": None}
    save_state(paths, state)


def test_link_only_saves_the_links_and_downloads_nothing(paths, monkeypatch):
    own_song(paths)
    monkeypatch.setattr(run, "Acquirer", lambda *a, **k: pytest.fail("nothing is downloaded"))
    monkeypatch.setattr(run.QobuzSource, "open", classmethod(lambda cls, p: pytest.fail("no Qobuz login")))
    prep = run.prepare(paths)
    assert library.load_state(paths)["tracks"]["local:1"]["aliases"] == []  # planned, not saved yet
    meanwhile = library.load_state(paths)  # another write since (the import's): prep's snapshot is stale
    meanwhile["tracks"]["local:1"]["last_attempt"] = "2026-10-02"
    save_state(paths, meanwhile)
    with pytest.raises(library.StateError):
        save_state(paths, copy.deepcopy(prep.state))
    events = []
    fresh = run.link_only(paths, prep, events.append)
    tracks = library.load_state(paths)["tracks"]
    assert tracks["local:1"]["aliases"] == ["t1"] and tracks["local:1"]["in_playlists"] is True
    assert "t2" not in tracks and "t3" not in tracks
    assert [(a.kind, a.track_id) for a in fresh.plan.actions] == [("acquire", "t2"), ("acquire", "t3")]
    assert [e.text for e in events] == ["Artist - Song 1: the same song as a file of yours, not downloaded."]
    assert library.load_state(paths)["tracks"]["local:1"]["last_attempt"] == "2026-10-02"  # the other write stays


def test_an_import_links_its_files_with_the_real_link_only_from_a_stale_read(paths, tmp_path_factory, monkeypatch):
    from discjockey import importer
    from discjockey.quality import AudioInfo
    monkeypatch.setattr(run, "Acquirer", lambda *a, **k: pytest.fail("nothing is downloaded"))
    monkeypatch.setattr(run.QobuzSource, "open", classmethod(lambda cls, p: pytest.fail("no Qobuz login")))
    prep = run.prepare(paths)  # the window's read, before the import writes anything
    mine = tmp_path_factory.mktemp("mine")
    write_aiff(mine / "Artist - Song 1.aiff", music(1))
    with db.connect(paths.db_file) as conn:
        db.add_watched_folder(conn, mine, datetime.now())
    events = []
    result = importer.run_import(paths, emit=events.append, token=CancelToken(),
                                 link=lambda: importer.link_playlists(paths, prep, emit=events.append),
                                 probe=lambda p: AudioInfo("pcm_s16be", 44100, 180.5),
                                 inspect=lambda p: ("pcm_s16be", None))
    assert (result.own_songs, result.link_note) == (1, None)
    tracks = library.load_state(paths)["tracks"]
    assert tracks["local:1"]["aliases"] == ["t1"] and tracks["local:1"]["in_playlists"] is True
    assert tracks["local:1"]["import_state"] == "done"  # the link kept what the import wrote
    assert "t2" not in tracks  # nothing downloaded or planned into the records
    assert "Artist - Song 1: the same song as a file of yours, not downloaded." in [
        e.text for e in events if isinstance(e, Message)]


# --- plan library stage 5, B1.4: every read is kept as the playlists' records (D1) ---

BOUNCE = "0DiscjockeyExampleList"
BOUNCY = "3DiscjockeyExampleList"
TWO_PLAYLISTS = PLAYLISTS + f"Bouncy = https://open.spotify.com/playlist/{BOUNCY}\n"


def recorded(paths):
    """{ref: [track tokens]} of library.db's read records."""
    with db.connect(paths.db_file) as conn:
        return {ref: [t.token for t in r.tracks] for ref, r in db.playlist_records(conn).items()}


def per_playlist(monkeypatch, tracks_of):
    monkeypatch.setattr(spotify, "fetch_playlist",
                        lambda s, line: FetchedPlaylist(line, list(tracks_of[line.playlist_id]), []))


def test_a_sync_keeps_what_it_read_as_the_playlists_records(paths):
    run.prepare(paths)
    with db.connect(paths.db_file) as conn:
        record = db.playlist_records(conn)[BOUNCE]
    assert record.service == "spotify" and record.read_at.startswith(date.today().isoformat())
    assert [(t.position, t.token, t.artist, t.title, t.duration_ms) for t in record.tracks] == [
        (1, "t1", "Artist", "Song 1", 180000), (2, "t2", "Artist", "Song 2", 180000),
        (3, "t3", "Artist", "Song 3", 180000)]


def stored_read(paths):
    with db.connect(paths.db_file, read_only=True) as conn:
        return db.load_read(conn)


def test_prepare_stores_a_sync_read_with_its_lines_and_unread_and_says_its_id(paths):
    prep = run.prepare(paths)
    assert prep.read_id == 1
    loaded = stored_read(paths)
    assert loaded.id == 1 and loaded.lines == prep.lines and loaded.unread == []
    assert [fp.tracks for fp in loaded.fetched] == [fp.tracks for fp in prep.fetched]
    dry = run.prepare(paths, read_only=True)  # a dry run stores one too
    assert dry.read_id == stored_read(paths).id == 2


def test_a_read_that_could_not_be_stored_has_no_read_id(tmp_path, monkeypatch):
    bare = Paths(tmp_path, support=tmp_path / ".support")  # no library.db: nothing is stored, never created
    assert run.store_read(bare, StoredRead("sync", datetime.now(), []), keep=None) is None
    assert not bare.db_file.exists()


def assert_derived_equals_replanned(prep):
    """The plan worked out again from the stored read is the plan worked out again from the read in memory."""
    derived = run.prepared_from_read(prep.paths, stored_read(prep.paths))
    again = run.replan(prep)
    assert [run.action_key(a) for a in derived.plan.actions] == [run.action_key(a) for a in again.plan.actions]
    for name in ("questions", "dropped", "ambiguous", "notes"):
        assert getattr(derived.plan, name) == getattr(again.plan, name), name
    assert derived.unread_folders == again.unread_folders and derived.unread_members == again.unread_members
    assert derived.lines == again.lines and derived.read_id == prep.read_id
    return derived, again


def test_the_plan_derived_from_the_stored_read_is_the_replanned_one(paths):
    prep = run.prepare(paths)
    derived, again = assert_derived_equals_replanned(prep)
    assert len(derived.plan.actions) == 3 and [fp.tracks for fp in derived.fetched] == [fp.tracks for fp in again.fetched]


def test_the_derived_plan_holds_for_a_paused_liked_music_line(liked):
    from discjockey import pacing

    set_liked(liked)
    run.prepare(liked)  # Liked music read once: its record exists
    state = library.load_state(liked)
    pacing.record_signal(state, "auto_stop", "3 requests failed", datetime.now(), "youtube")
    save_state(liked, state)
    prep = run.prepare(liked)
    assert prep.unread_folders == {"Liked_music"}
    assert stored_read(liked).unread == ["youtube_music:LM"]
    derived, _ = assert_derived_equals_replanned(prep)
    assert LM_KEY in derived.unread_members["Liked_music"] and len(derived.unread_members["Liked_music"]) == 3


def test_the_derived_plan_holds_for_a_liked_music_line_switched_off_in_settings(liked):
    set_liked(liked)
    run.prepare(liked)  # an older record of Liked music is stored
    set_liked(liked, on=False)
    prep = run.prepare(liked)
    loaded = stored_read(liked)
    assert [fp.line.folder for fp in loaded.fetched] == ["Hard_Bounce"] and loaded.unread == []  # left out, not unread
    assert "youtube_music:LM" in loaded.checked  # its old record stays
    assert_derived_equals_replanned(prep)


def test_the_derived_plan_holds_with_a_private_soundcloud_track_and_its_token_is_not_stored(paths, monkeypatch):
    private = SourceTrack("900", "Private One", ("Artist",), "", None, 1000, None, "soundcloud",
                          "https://soundcloud.com/example/private-one/s-s3cr3t", secret_token="s-s3cr3t")
    monkeypatch.setattr(spotify, "fetch_playlist", lambda s, line: FetchedPlaylist(line, [private, *TRACKS], []))
    prep = run.prepare(paths)
    assert prep.fetched[0].tracks[0].secret() == "s-s3cr3t"  # this run's own read keeps it for the download
    derived, _ = assert_derived_equals_replanned(prep)
    assert derived.fetched[0].tracks[0].secret() is None
    with db.connect(paths.db_file) as conn:
        assert "s3cr3t" not in "".join(str(row) for t in ("playlist_tracks", "reads", "playlist_infos")
                                       for row in conn.execute(f"SELECT * FROM {t}"))


def test_a_dry_run_keeps_its_read_too_with_or_without_the_lock(paths, monkeypatch):
    save_state(paths, empty_state())  # a library with library.db
    run.prepare(paths, read_only=True)
    assert recorded(paths) == {BOUNCE: ["t1", "t2", "t3"]}

    @contextmanager
    def taken():
        yield False
    monkeypatch.setattr(spotify, "fetch_playlist", lambda s, line: FetchedPlaylist(line, list(TRACKS[:1]), []))
    run.prepare(paths, read_only=True, lock=taken)  # the window's read while a job holds the lock
    assert recorded(paths) == {BOUNCE: ["t1"]}


def test_a_playlist_that_cant_be_read_or_is_switched_off_keeps_its_record(paths, monkeypatch):
    paths.playlists_file.write_text(TWO_PLAYLISTS)
    per_playlist(monkeypatch, {BOUNCE: TRACKS, BOUNCY: TRACKS[2:]})
    run.prepare(paths)
    assert recorded(paths) == {BOUNCE: ["t1", "t2", "t3"], BOUNCY: ["t3"]}

    def unreadable(s, line):
        raise spotify.SpotifyError("Spotify answered HTTP 404.", "playlist_unreadable")
    monkeypatch.setattr(spotify, "fetch_playlist", unreadable)
    with pytest.raises(run.SetupProblem):
        run.prepare(paths)
    assert recorded(paths) == {BOUNCE: ["t1", "t2", "t3"], BOUNCY: ["t3"]}

    paths.playlists_file.write_text(PLAYLISTS + f"#off# Bouncy = https://open.spotify.com/playlist/{BOUNCY}\n")
    per_playlist(monkeypatch, {BOUNCE: TRACKS[:2]})
    run.prepare(paths)
    assert recorded(paths) == {BOUNCE: ["t1", "t2"], BOUNCY: ["t3"]}  # off, not read: its record stays

    paths.playlists_file.write_text(PLAYLISTS)  # its line is gone: so is its record
    run.prepare(paths)
    assert recorded(paths) == {BOUNCE: ["t1", "t2"]}


def test_a_failing_record_never_fails_the_read(paths, monkeypatch, caplog):
    run.prepare(paths)

    def locked(*a, **kw):
        raise sqlite3.OperationalError("database is locked")
    monkeypatch.setattr(db, "store_read", locked)
    prep = run.prepare(paths, read_only=True)
    assert [a.kind for a in prep.plan.actions] == ["acquire"] * 3
    [warning] = [r for r in caplog.records if "couldn't keep the playlists' read records" in r.getMessage()]
    assert warning.exc_info is not None  # unexpected: with its traceback


def test_records_of_another_version_are_one_warning_line(paths, caplog):
    run.prepare(paths)
    fetched = run.prepare(paths, read_only=True).fetched  # (prepare itself then refuses the records before reading)
    with db.connect(paths.db_file) as conn:
        conn.execute("UPDATE meta SET value = ? WHERE key = 'schema_version'", (str(db.SCHEMA_VERSION + 1),))
    assert run.store_read(paths, StoredRead("sync", datetime.now(), fetched), keep=None) is None
    [warning] = [r for r in caplog.records if "couldn't keep the playlists' read records" in r.getMessage()]
    assert warning.exc_info is None and warning.getMessage() == (
        f"couldn't keep the playlists' read records: {db.NEWER}")


def test_a_long_job_transaction_holds_the_read_up_briefly_not_for_the_full_wait(paths, caplog):
    run.prepare(paths)
    before = recorded(paths)
    other = sqlite3.connect(str(paths.db_file), isolation_level=None)
    other.execute("BEGIN IMMEDIATE")  # a job's long transaction (an import's scan)

    @contextmanager
    def taken():
        yield False
    start = time.monotonic()
    try:
        prep = run.prepare(paths, read_only=True, lock=taken)
    finally:
        other.execute("ROLLBACK")
        other.close()
    assert time.monotonic() - start < run.RECORD_WAIT_MS / 1000 + 2  # far below the binding 5 s
    assert [fp.line.folder for fp in prep.fetched] == ["Hard_Bounce"]
    assert "couldn't keep the playlists' read records" in caplog.text
    assert recorded(paths) == before


# --- Liked music (sources-round D5-D7) -------------------------------------------------------------------------------

LM_LINK = "https://music.youtube.com/playlist?list=LM"
LM_FIXTURE = Path(__file__).parent / "fixtures" / "youtube_music" / "album_playlist.json"
LM_KEY = "youtube_music:EXAMPLEalb01"
LM_FILE = "Library/Liked_music/Example Artist - Example Song One.aiff"


class LikedYDL:
    """A yt-dlp that serves Liked music (the recorded album page), or raises `error`; records every use."""

    created: list = []
    requested: list = []
    error: Exception | None = None

    def __init__(self, opts):
        LikedYDL.created.append(opts)

    def extract_info(self, url, download=True, process=True, **kwargs):
        LikedYDL.requested.append(url)
        if LikedYDL.error is not None:
            raise LikedYDL.error
        return json.loads(LM_FIXTURE.read_text())

    def close(self):
        pass


@pytest.fixture
def liked(paths, monkeypatch):
    """A library with a Spotify line and a Liked music line, a Liked music song already downloaded, and a stub yt-dlp."""
    import yt_dlp
    from hub_helpers import entry

    LikedYDL.created, LikedYDL.requested, LikedYDL.error = [], [], None
    monkeypatch.setattr(yt_dlp, "YoutubeDL", LikedYDL)
    paths.playlists_file.write_text(PLAYLISTS + f"Liked_music = {LM_LINK}\n")
    state = empty_state()
    state["tracks"][LM_KEY] = entry(artist="Example Artist", title="Example Song One", duration_ms=200000,
                                    folder="Liked_music", path=LM_FILE, status="lossless", source="qobuz",
                                    source_id="q1", source_format="flac")
    f = paths.root / LM_FILE
    f.parent.mkdir(parents=True)
    f.write_bytes(b"audio")
    save_state(paths, state)
    return paths


def set_liked(paths, on=True, account=True):
    save_settings(paths.settings_file, Settings(accounts={"youtube": Account("chrome", 30)} if account else {},
                                                read_liked_music=on))


def test_a_run_with_liked_music_off_finishes_without_a_problem_and_keeps_its_files(liked):
    set_liked(liked, on=False)
    events = []
    prep = run.prepare(liked, emit=events.append)  # no SetupProblem, no problem card
    assert LikedYDL.created == [] and LikedYDL.requested == []  # no request, no YoutubeDL at all
    assert [fp.line.folder for fp in prep.fetched] == ["Hard_Bounce"]
    assert all(a.track_id != LM_KEY for a in prep.plan.actions)  # nothing is planned for its song
    assert (liked.root / LM_FILE).read_bytes() == b"audio"
    assert prep.state["tracks"][LM_KEY]["path"] == LM_FILE
    assert not any(isinstance(e, Message) and e.level == "warning" for e in events)
    assert prep.log.unread == []  # the person's own choice: the report says nothing of it
    assert LM_KEY in prep.plan.dropped and prep.state["tracks"][LM_KEY]["in_playlists"] is False  # acts as an #off# line


def test_a_run_with_liked_music_on_reads_it_with_the_login(liked):
    set_liked(liked)
    prep = run.prepare(liked)
    assert [fp.line.folder for fp in prep.fetched] == ["Hard_Bounce", "Liked_music"]
    assert LikedYDL.requested == [LM_LINK]
    assert sum("cookiesfrombrowser" in o for o in LikedYDL.created) == 1
    assert any(a.track_id == "youtube_music:EXAMPLEalb02" for a in prep.plan.actions)  # its songs are planned


def test_a_run_never_reads_liked_music_while_the_youtube_account_is_paused(liked):
    from discjockey import pacing

    set_liked(liked)
    state = library.load_state(liked)
    pacing.record_signal(state, "auto_stop", "3 requests failed", datetime.now(), "youtube")
    save_state(liked, state)
    events = []
    prep = run.prepare(liked, emit=events.append)
    assert LikedYDL.created == [] and LikedYDL.requested == []
    assert [fp.line.folder for fp in prep.fetched] == ["Hard_Bounce"]
    said = f"Liked_music: {youtube_music.PAUSED_OUT}"
    assert Message("warning", said) in events and prep.log.unread == [said]
    report = run.finish_quietly(prep)[1]  # the run's report keeps it
    assert said in report.read_text() and json.loads(report.with_suffix(".json").read_text())["unread"] == [said]
    assert (liked.root / LM_FILE).exists() and prep.state["tracks"][LM_KEY]["path"] == LM_FILE


def test_a_run_says_in_its_report_that_youtube_asked_it_to_leave_liked_music(liked):
    set_liked(liked)
    LikedYDL.error = Exception("Sign in to confirm you're not a bot")
    events = []
    prep = run.prepare(liked, emit=events.append)
    said = f"Liked_music: {youtube_music.LIKED_PAUSED}"
    assert Message("warning", said) in events and prep.log.unread == [said]
    assert_kept_like_a_failed_read(prep)


def test_a_sign_waiting_for_the_lock_pauses_a_run_that_has_it_and_is_recorded_then(liked):
    """A pasted Liked music link met a bot check while a job held the lock; the sign waits in a file. The next run
    records it (with the time it was met) before it reads, and so does not ask the account."""
    from discjockey import pacing, pending_signs

    set_liked(liked)
    pending_signs.add(liked, [("youtube", "bot_check", "m")], datetime.now())
    prep = run.prepare(liked)
    assert LikedYDL.created == [] and LikedYDL.requested == []
    assert [fp.line.folder for fp in prep.fetched] == ["Hard_Bounce"]
    assert [s["kind"] for s in library.load_state(liked)["youtube_usage"]["signals"]] == ["bot_check"]
    assert not liked.pending_signs.exists()
    assert_kept_like_a_failed_read(prep)
    assert pacing.account_paused(prep.state, "youtube", date.today())


def test_a_sign_waiting_for_the_lock_still_pauses_a_read_that_cannot_have_it(liked):
    from discjockey import pending_signs

    set_liked(liked)
    pending_signs.add(liked, [("youtube", "bot_check", "m")], datetime.now())

    @contextmanager
    def not_ours():
        yield False

    prep = run.prepare(liked, lock=not_ours)
    assert LikedYDL.created == [] and LikedYDL.requested == []  # paused by the waiting sign
    assert len(pending_signs.load(liked)) == 1  # nothing was written, so it still waits
    assert not library.load_state(liked).get("youtube_usage", {}).get("signals")
    assert_kept_like_a_failed_read(prep)


def test_a_bot_check_met_by_a_read_that_cannot_have_the_lock_waits_in_the_file(liked):
    from discjockey import pending_signs

    set_liked(liked)
    LikedYDL.error = Exception("Sign in to confirm you're not a bot")

    @contextmanager
    def not_ours():
        yield False

    prep = run.prepare(liked, lock=not_ours)
    assert [s["kind"] for s in pending_signs.load(liked)] == ["bot_check"]
    assert not library.load_state(liked).get("youtube_usage", {}).get("signals")  # nothing could be written
    assert [s["kind"] for s in prep.state["youtube_usage"]["signals"]] == ["bot_check"]  # but this plan knows it
    run.prepare(liked)  # the next run holds the lock: written once, and read no more today
    assert [s["kind"] for s in library.load_state(liked)["youtube_usage"]["signals"]] == ["bot_check"]
    assert len(LikedYDL.requested) == 1 and not liked.pending_signs.exists()


def test_a_sign_waiting_from_yesterday_does_not_pause_today_and_is_recorded_with_its_own_day(liked):
    from datetime import timedelta
    from discjockey import pending_signs

    set_liked(liked)
    yesterday = datetime.now() - timedelta(days=1)
    pending_signs.add(liked, [("youtube", "bot_check", "m")], yesterday)
    run.prepare(liked)
    assert LikedYDL.requested == [LM_LINK]  # read as usual
    signs = library.load_state(liked)["youtube_usage"]["signals"]
    assert signs[0]["time"].startswith(yesterday.date().isoformat())


def test_a_paused_liked_music_keeps_a_song_that_left_its_higher_playlist_by_the_stored_read(liked):
    """The song is in Liked music and in Hard_Bounce (its folder), and was removed from Hard_Bounce: Liked music is
    not read today, but its last stored read still holds the song."""
    from discjockey import pacing

    set_liked(liked)
    state = library.load_state(liked)
    state["tracks"][LM_KEY]["folder"] = "Hard_Bounce"
    pacing.record_signal(state, "auto_stop", "3 requests failed", datetime.now(), "youtube")
    save_state(liked, state)
    lm_line = PlaylistLine("Liked_music", "LM", 0, "youtube_music")
    song = SourceTrack("EXAMPLEalb01", "Example Song One", ("Example Artist",), "Example Album", None, 200000, None,
                       service="youtube_music")
    with db.connect(liked.db_file) as conn:
        db.store_read(conn, StoredRead("sync", datetime.now(), [FetchedPlaylist(lm_line, [song], [])], [lm_line]),
                      {"youtube_music:LM"})
    prep = run.prepare(liked)
    assert LikedYDL.requested == [] and prep.unread_members == {"Liked_music": (LM_KEY,)}
    assert_kept_like_a_failed_read(prep)


def test_an_unread_line_without_a_stored_read_still_keeps_the_songs_the_library_knows_it_may_hold(liked):
    """Liked music is paused and its stored read is gone. The song with a YouTube Music token (it may be in Liked
    music) is kept even though its folder is a playlist that no longer lists it; a Spotify song that left its
    playlist is dropped as usual."""
    from hub_helpers import entry
    from discjockey import pacing

    set_liked(liked)
    state = library.load_state(liked)
    state["tracks"][LM_KEY]["folder"] = "Hard_Bounce"
    state["tracks"]["sp_gone"] = entry(artist="Example Artist", title="Gone", duration_ms=100000, folder="Hard_Bounce",
                                       path="Library/Hard_Bounce/gone.aiff", status="lossless", source="qobuz",
                                       source_id="q2", source_format="flac")
    pacing.record_signal(state, "auto_stop", "3 requests failed", datetime.now(), "youtube")
    save_state(liked, state)
    with db.connect(liked.db_file) as conn:
        conn.execute("DELETE FROM playlist_reads")
    prep = run.prepare(liked)
    assert LikedYDL.requested == [] and prep.unread_members == {"Liked_music": (LM_KEY,)}
    assert LM_KEY not in prep.plan.dropped and prep.state["tracks"][LM_KEY]["in_playlists"] is True
    assert "sp_gone" in prep.plan.dropped
    assert run.replan(prep).plan.dropped == prep.plan.dropped  # replan keeps the same membership


def assert_kept_like_a_failed_read(prep):
    """D6: the Liked music songs are not dropped (membership unchanged), the report has no "dropped", no problem."""
    assert prep.state["tracks"][LM_KEY]["in_playlists"] is True
    assert LM_KEY not in prep.plan.dropped
    assert not prep.log.section("dropped") and not prep.log.section("errors")


def test_a_bot_check_met_by_the_liked_music_read_pauses_the_account_like_a_download(liked):
    set_liked(liked)
    LikedYDL.error = Exception("Sign in to confirm you're not a bot. Use --cookies-from-browser")
    events = []
    prep = run.prepare(liked, emit=events.append)  # the run goes on without that line
    assert [fp.line.folder for fp in prep.fetched] == ["Hard_Bounce"]
    assert any(isinstance(e, Message) and e.level == "warning" and "Liked_music" in e.text for e in events)
    stored = library.load_state(liked)["youtube_usage"]["signals"]
    assert [s["kind"] for s in stored] == ["bot_check"] and "Liked music" in stored[0]["message"]
    assert_kept_like_a_failed_read(prep)
    assert (liked.root / LM_FILE).exists()
    assert prep.state["youtube_usage"]["signals"] == stored  # the plan works on the state that holds it
    # and the next read stays away from the account
    LikedYDL.created.clear(), LikedYDL.requested.clear()
    run.prepare(liked)
    assert LikedYDL.requested == []


def test_the_sign_is_kept_in_the_snapshot_when_the_lock_is_not_ours(liked):
    set_liked(liked)
    LikedYDL.error = Exception("HTTP Error 429: Too Many Requests")

    @contextmanager
    def not_held():
        yield False

    prep = run.prepare(liked, lock=not_held)
    assert [s["kind"] for s in prep.state["youtube_usage"]["signals"]] == ["rate_limited"]
    assert "youtube_usage" not in library.load_state(liked) or not library.load_state(liked)["youtube_usage"]["signals"]


def test_a_left_out_own_song_is_filed_under_the_folder_sync_names():
    """Leftovers C2 (issue 29): an own song's check has no playlist folder; the report names the folder of its file."""
    t = TRACKS[0]
    own = Action("upgrade", "t1", "", t, (0, 0))
    state = {"tracks": {"t1": {"artist": "A", "title": "S", "path": "/Music/Rekordbox/Techno/a.mp3"}}}
    prep = SimpleNamespace(plan=SimpleNamespace(actions=[own]), state=state, log=RunLog(datetime(2026, 11, 5)))
    run.select_actions(prep, set(), set(), lambda path: "Rekordbox › Techno")
    assert [r.folder for r in prep.log.section("queued")] == ["Rekordbox › Techno"]
    prep.log, prep.plan.actions = RunLog(datetime(2026, 11, 5)), [own]
    run.select_actions(prep, set(), set())  # no way to name it: the report's own "your music"
    assert [r.folder for r in prep.log.section("queued")] == [""]


# --- the Auto-upgrade phase at the end of a sync (issue 33 stage C; plan stage C §1.4, §5 C2) ---

class FakeExecutor:
    """Stands in for the plan's actions: one finished download, then whatever `after` does (Stop, a crash)."""
    after = None

    def __init__(self, paths, state, log, acquirer, inspect, *, emit, token, limit=None, where=None, room=None):
        self.emit, self.token, self.log = emit, token, log

    def run(self, actions):
        action = Action("acquire", "tn", "A", SourceTrack("tn", "New", ("Artist",), "", None, 0, None), (0, 0))
        self.emit(ActionFinished(action, Result("new_lossless", "A", "Artist", "New", "tn")))
        if FakeExecutor.after:
            FakeExecutor.after(self)


@pytest.fixture
def fake_executor(monkeypatch):
    monkeypatch.setattr(run, "Executor", FakeExecutor)
    monkeypatch.setattr(run, "fill_kbps", lambda *a, **k: 0)
    FakeExecutor.after = None
    yield FakeExecutor
    FakeExecutor.after = None


def batch_rows(lib: Lib) -> int:
    with db.connect(lib.paths.db_file) as conn:
        return db.aiff_batches(conn)[1]


def report_json(path) -> dict:
    return json.loads(path.with_suffix(".json").read_text())


@needs_ffmpeg
def test_with_the_switch_off_neither_way_of_ending_a_sync_moves_a_file(tmp_path, monkeypatch, fake_executor):
    lib = make_lib(tmp_path, monkeypatch, ["mp3", "aiff", "mp3_plain"])
    off = Settings(auto_upgrade=False)
    before = (lib.music(), lib.dump(), library.load_state(lib.paths)["tracks"])
    for ending in ("execute", "finish_quietly"):
        prep = prepared(lib, off)
        events = []
        if ending == "execute":
            code, path = run.execute(prep, None, emit=events.append, rekordbox=services(lib))
        else:
            code, path = run.finish_quietly(prep, events.append, rekordbox=services(lib))
        assert code == 0 and "auto_upgrade" not in report_json(path)
        assert not any(isinstance(e, BatchProgress) for e in events)
        assert (lib.music(), lib.dump(), library.load_state(lib.paths)["tracks"]) == before
        assert batch_rows(lib) == 0
        assert "Upgraded" not in path.read_text() and not (lib.paths.data / "rekordbox").exists()


@needs_ffmpeg
def test_the_phase_runs_after_the_downloads_and_only_for_the_set(tmp_path, monkeypatch, fake_executor):
    lib = make_lib(tmp_path, monkeypatch, ["mp3", "aiff", "stale", "aiff", "aiff", "mp3_free"])
    state = library.load_state(lib.paths)
    state["tracks"][lib.tracks[4]]["hidden"] = True
    library.save_state(lib.paths, state)
    (lib.paths.root / lib.olds[3]).unlink()                         # away/missing: its file is not there
    prep = prepared(lib, questions=[SimpleNamespace(song_key=lib.tracks[5])])     # a held question
    events = []
    code, path = run.execute(prep, None, emit=events.append, rekordbox=services(lib))
    assert code == 0
    kinds = [type(e).__name__ for e in events]
    last_download = max(i for i, k in enumerate(kinds) if k == "ActionFinished")
    assert last_download < kinds.index("BatchProgress") and kinds[-1] == "RunFinished"
    block = report_json(path)["auto_upgrade"]
    assert [(r["track"], r["state"]) for r in block["results"]] == [(lib.tracks[0], "done"), (lib.tracks[1], "done")]
    batch = lib.batch(block["batch"])
    assert batch.started_by == "auto_upgrade" and batch.backup == block["backup"]
    assert [r["section"] for r in report_json(path)["results"] if r["section"] in ("upgraded", "upgrade_waits")] == \
        ["upgraded", "upgraded"]
    for i in (2, 3, 4, 5):
        assert library.load_state(lib.paths)["tracks"][lib.tracks[i]]["upgrade"]
    text = path.read_text()
    assert "## Upgraded (your cues stayed) (2)" in text and f"from before these upgrades: {block['backup']}" in text
    assert text.index("Upgraded 2 tracks; your cues stayed.") < text.index("## Upgraded")
    # the run's save kept both the steps' writes and the phase: the stored records equal the run's
    assert library.load_state(lib.paths)["tracks"] == prep.state["tracks"]


@needs_ffmpeg
def test_an_upgrade_parked_and_done_in_one_sync_is_told_once(tmp_path, monkeypatch, fake_executor):
    lib = make_lib(tmp_path, monkeypatch, ["mp3", "aiff", "stale"])

    def parked(ex):  # the sync's own check parked these three a moment ago
        for k in lib.tracks:
            ex.log.add(Result("upgrade_ready", "A", "Artist", "Song", k, "same edit · waiting in Upgrades ready"))
        ex.log.add(Result("upgrade_ready", "A", "Artist", "Other", "elsewhere", "waiting in Upgrades ready"))

    fake_executor.after = parked
    code, path = run.execute(prepared(lib), None, rekordbox=services(lib))
    sections = [(r["section"], r["track_id"]) for r in report_json(path)["results"]
                if r["section"] != "rekordbox_check"]
    for key in lib.tracks[:2]:                                      # parked and done: only under `upgraded`
        assert [sec for sec, t in sections if t == key] == ["upgraded"]
    # a track the phase did not file keeps the sync's own line
    assert [sec for sec, t in sections if t == lib.tracks[2]] == ["upgrade_ready"]
    assert ("upgrade_ready", "elsewhere") in sections
    text = path.read_text()
    assert "## Upgraded (your cues stayed) (2)" in text
    assert "## Better version found, waiting for you (2)" in text   # stale + elsewhere


@needs_ffmpeg
def test_a_plan_without_actions_runs_the_phase_too(tmp_path, monkeypatch):
    monkeypatch.setattr(run, "fill_kbps", lambda *a, **k: 0)
    lib = make_lib(tmp_path, monkeypatch, ["mp3", "aiff"])
    events = []
    code, path = run.finish_quietly(prepared(lib), events.append, rekordbox=services(lib))
    block = report_json(path)["auto_upgrade"]
    assert code == 0 and block["done"] == 2 and block["backup"] and "## Upgraded (your cues stayed) (2)" in path.read_text()
    assert [type(e).__name__ for e in events].count("BatchProgress") == 3
    assert all(library.load_state(lib.paths)["tracks"][k]["upgrade"] is None for k in lib.tracks)


@needs_ffmpeg
def test_stop_before_the_phase_means_no_phase(tmp_path, monkeypatch, fake_executor):
    lib = make_lib(tmp_path, monkeypatch, ["mp3", "aiff"])
    before = (lib.music(), lib.dump())
    token = CancelToken()
    fake_executor.after = lambda ex: token.cancel()                 # Stop pressed as the last download ended
    code, path = run.execute(prepared(lib), None, token=token, rekordbox=services(lib))
    assert code == 130 and "auto_upgrade" not in report_json(path) and batch_rows(lib) == 0
    assert (lib.music(), lib.dump()) == before

    def stopped(ex):
        raise Cancelled()
    fake_executor.after = stopped                                    # Stop inside the downloads
    code, path = run.execute(prepared(lib), None, rekordbox=services(lib))
    assert code == 130 and batch_rows(lib) == 0 and (lib.music(), lib.dump()) == before


@needs_ffmpeg
def test_a_crash_in_the_plans_actions_runs_no_phase(tmp_path, monkeypatch, fake_executor):
    lib = make_lib(tmp_path, monkeypatch, ["mp3", "aiff"])
    before = (lib.music(), lib.dump())

    def boom(ex):
        raise RuntimeError("power cut")

    fake_executor.after = boom
    events = []
    with pytest.raises(run.RunCrashed) as crashed:
        run.execute(prepared(lib), None, emit=events.append, rekordbox=services(lib))
    data = report_json(crashed.value.report)
    assert data["exit_code"] == 1 and "auto_upgrade" not in data and data["crashed"]
    assert "upgrading at the end of the sync" not in data["crashed"]
    assert batch_rows(lib) == 0 and (lib.music(), lib.dump()) == before
    assert not any(isinstance(e, BatchProgress) for e in events)
    assert isinstance(events[-1], RunFinished) and events[-1].exit_code == 1


@needs_ffmpeg
def test_stop_before_a_quiet_syncs_phase_means_no_phase(tmp_path, monkeypatch):
    monkeypatch.setattr(run, "fill_kbps", lambda *a, **k: 0)
    lib = make_lib(tmp_path, monkeypatch, ["mp3", "aiff"])
    before = (lib.music(), lib.dump())
    token = CancelToken()
    token.cancel()
    code, path = run.finish_quietly(prepared(lib), token=token, rekordbox=services(lib))
    assert code == 130 and "auto_upgrade" not in report_json(path) and batch_rows(lib) == 0
    assert (lib.music(), lib.dump()) == before


def test_with_the_switch_off_the_sync_does_not_even_look_for_rekordbox(tmp_path, monkeypatch, fake_executor):
    """Nothing of rekordbox is read, and a Stop after the last download changes nothing for this run's end."""
    monkeypatch.setattr(run, "locate", lambda: pytest.fail("looked for rekordbox"))
    monkeypatch.setattr(run.process, "running", lambda: pytest.fail("asked whether rekordbox runs"))
    paths = Paths(tmp_path / "m", support=tmp_path / "s")
    paths.data.mkdir(parents=True)
    state = library.empty_state()
    token = CancelToken()
    token.cancel()
    fake_executor.after = lambda ex: None
    for ending in ("execute", "finish_quietly"):
        prep = run.Prepared(paths, state, Settings(auto_upgrade=False), Plan(state, [], [], []), RunLog(datetime.now()))
        code, path = (run.execute(prep, None, token=CancelToken()) if ending == "execute"
                      else run.finish_quietly(prep, token=token))
        assert code == 0 and "auto_upgrade" not in report_json(path)


@needs_ffmpeg
def test_stop_during_the_phase_ends_it_between_tracks_with_code_130(tmp_path, monkeypatch, fake_executor):
    lib = make_lib(tmp_path, monkeypatch, ["mp3", "aiff", "mp3"])
    token = CancelToken()

    def compare(a, b):
        token.cancel()
        return services(lib)["compare"](a, b)

    code, path = run.execute(prepared(lib), None, token=token, rekordbox=services(lib, compare=compare))
    block = report_json(path)["auto_upgrade"]
    assert code == 130 and block["stopped"] and (block["done"], block["waiting"]) == (1, 2)
    assert lib.batch(block["batch"]).state == "done"               # no Resume for it
    with db.connect(lib.paths.db_file) as conn:
        assert db.unfinished_aiff_batches(conn) == []
    assert library.load_state(lib.paths)["tracks"][lib.tracks[0]]["upgrade"] is None     # the done one is saved
    assert report_json(path)["exit_code"] == 130


@needs_ffmpeg
def test_ctrl_c_during_the_phase_ends_the_run_as_stopped(tmp_path, monkeypatch, fake_executor):
    lib = make_lib(tmp_path, monkeypatch, ["mp3", "mp3"])
    calls = []

    def compare(a, b):
        calls.append(1)
        if len(calls) == 2:
            raise KeyboardInterrupt
        return services(lib)["compare"](a, b)

    code, path = run.execute(prepared(lib), None, rekordbox=services(lib, compare=compare))
    block = report_json(path)["auto_upgrade"]
    assert code == 130 and block["stopped"] and (block["done"], block["waiting"]) == (1, 1)
    (tmp_path / "q").mkdir()
    quiet = make_lib(tmp_path / "q", monkeypatch, ["mp3", "mp3"])
    calls.clear()
    code, path = run.finish_quietly(prepared(quiet), rekordbox=services(quiet, compare=compare))
    assert code == 130 and report_json(path)["auto_upgrade"]["stopped"]


@needs_ffmpeg
def test_rekordbox_open_at_the_start_does_nothing_and_the_run_still_ends_normally(tmp_path, monkeypatch, fake_executor):
    lib = make_lib(tmp_path, monkeypatch, ["mp3", "aiff"])
    before = (lib.music(), lib.dump())
    events = []
    code, path = run.execute(prepared(lib), None, emit=events.append, rekordbox=services(lib, running=lambda: True))
    block = report_json(path)["auto_upgrade"]
    assert code == 0 and (block["batch"], block["backup"], block["done"], block["waiting"]) == (None, None, 0, 2)
    assert batch_rows(lib) == 0 and (lib.music(), lib.dump()) == before and not (lib.paths.data / "rekordbox").exists()
    assert all(library.load_state(lib.paths)["tracks"][k]["upgrade"]["auto_waits"] for k in lib.tracks)
    assert Message("info", "2 upgrades wait for rekordbox to be closed.") in events
    assert "2 upgrades wait for rekordbox to be closed." in path.read_text()
    assert [r["section"] for r in report_json(path)["results"]].count("upgrade_waits") == 2


@needs_ffmpeg
def test_a_crash_in_the_phase_is_filed_with_its_step_and_ends_the_batch(tmp_path, monkeypatch, fake_executor):
    lib = make_lib(tmp_path, monkeypatch, ["mp3", "aiff"])

    def boom(paths, batch_id, **options):
        raise RuntimeError("power cut")

    monkeypatch.setattr(batches, "run", boom)
    events = []
    with pytest.raises(run.RunCrashed) as crashed:
        run.execute(prepared(lib), None, emit=events.append, rekordbox=services(lib))
    data = report_json(crashed.value.report)
    assert data["exit_code"] == 1 and "while upgrading at the end of the sync." in data["crashed"]
    assert isinstance(events[-1], RunFinished) and events[-1].exit_code == 1
    with db.connect(lib.paths.db_file) as conn:
        assert db.unfinished_aiff_batches(conn) == []                # ended at once: never a Resume for the sync's batch
    row = lib.batch(1)
    assert row.state == "done" and [(i.state, i.reason) for i in row.items] == [("skipped", "not_reached")] * 2


@needs_ffmpeg
def test_a_crash_in_the_phase_of_a_quiet_sync_is_filed_the_same_way(tmp_path, monkeypatch):
    monkeypatch.setattr(run, "fill_kbps", lambda *a, **k: 0)
    lib = make_lib(tmp_path, monkeypatch, ["aiff"])
    monkeypatch.setattr(batches, "run", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("power cut")))
    events = []
    with pytest.raises(run.RunCrashed) as crashed:
        run.finish_quietly(prepared(lib), events.append, rekordbox=services(lib))
    assert "while upgrading at the end of the sync." in report_json(crashed.value.report)["crashed"]
    assert events[-1] == RunFinished(1, str(crashed.value.report), crashed=True)


@needs_ffmpeg
@pytest.mark.parametrize("way, title", [
    ("finished", "Auto-upgrade finished"), ("problems", "Auto-upgrade finished with some problems"),
    ("stopped", "Auto-upgrade stopped"), ("crashed", "Auto-upgrade didn't finish")])
def test_the_phase_alone_says_how_it_ended_in_the_words_of_its_filed_run(tmp_path, monkeypatch, way, title):
    from discjockey import upgrades
    lib = make_lib(tmp_path, monkeypatch, ["aiff"])
    token = CancelToken()

    def broken(*a, **k):
        raise RuntimeError("power cut")

    if way == "problems":
        monkeypatch.setattr(upgrades, "swap", broken)
    elif way == "stopped":
        token.cancel()
    elif way == "crashed":
        monkeypatch.setattr(batches, "run", broken)
    events = []
    try:
        report = run.auto_upgrade_only(lib.paths, Settings(), emit=events.append, token=token,
                                       rekordbox=services(lib)).report
    except run.RunCrashed as e:
        report = e.report
    filed = report_json(report)
    assert (events[-1].kind, events[-1].crashed) == ("auto_upgrade_only", way == "crashed")
    assert events[-1].title_text == views.run_end(filed, None)["title_text"] == title


@needs_ffmpeg
def test_a_failed_upgrade_makes_the_run_exit_with_code_1(tmp_path, monkeypatch, fake_executor):
    lib = make_lib(tmp_path, monkeypatch, ["aiff"])
    from discjockey import upgrades
    monkeypatch.setattr(upgrades, "swap", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("disk on fire")))
    code, path = run.execute(prepared(lib), None, rekordbox=services(lib))
    assert code == 1 and report_json(path)["auto_upgrade"]["failed"] == 1
    assert [r["section"] for r in report_json(path)["results"] if r["section"] == "errors"] == ["errors"]


def test_the_real_rekordbox_services_are_the_default(tmp_path, monkeypatch):
    """Without `rekordbox=` the phase gets the real process check and alignment check (the tests' stand-ins here), and
    the library `locate()` finds."""
    monkeypatch.setattr(run, "fill_kbps", lambda *a, **k: 0)
    seen = []
    monkeypatch.setattr(auto_upgrade, "run_phase", lambda *a, **k: seen.append(k) or None)
    paths = Paths(tmp_path / "m", support=tmp_path / "s")
    paths.data.mkdir(parents=True)
    state = library.empty_state()
    prep = run.Prepared(paths, state, Settings(), Plan(state, [], [], []), RunLog(datetime.now()))
    run.finish_quietly(prep)
    [options] = seen
    assert options["running"] is run.process.running and options["compare"] is run.align.compare_files
    assert options["place"] == run.locate() and callable(options["now"])


def test_fill_kbps_does_not_look_up_a_missing_or_offline_file():
    """Nothing to learn about a file that isn't there; the write would also reach its row (issue 43, FA)."""
    state = {"tracks": {
        "a": _lossy("a"), "m": _lossy("m", missing_since="2026-11-01T09:00:00"),
        "o": _lossy("o", online=False),
    }}
    fb = KbpsFallback({"a": 131})
    assert run.fill_kbps(state, fb, lambda e: None) == 1
    assert fb.asked == ["a"]
    assert not state["tracks"]["m"].get("source_kbps") and not state["tracks"]["o"].get("source_kbps")


# --- the ids of a Sync plan's actions (issue 39 phase 2) ---

def _track(tid):
    return SourceTrack(tid, f"Song {tid}", ("Artist",), "Al", None, 180000, None)


def _ided(folders, actions, never=()):
    """A plan over playlists.txt folders `folders` (in file order) with `actions` as (kind, track id, folder)."""
    lines = [PlaylistLine(f, f"id{i}", i) for i, f in enumerate(folders, 1)]
    make = lambda kind, tid, folder: run.Action(kind, tid, folder, _track(tid), (0, 0))  # noqa: E731
    plan = Plan({}, [make(*a) for a in actions], [], [], never=[make(*a) for a in never])
    return SimpleNamespace(lines=lines, plan=plan)


def test_action_ids_number_the_folder_by_its_place_in_playlists_txt():
    prep = _ided(["Hard_Bounce", "Powertrance", "Techno"],
                 [("acquire", "t1", "Techno"), ("acquire", "t2", "Hard_Bounce"), ("upgrade", "t3", "Techno")])
    assert run.action_ids(prep) == {("acquire", "t1", "Library/Techno"): "act:acquire:t1:3",
                                    ("acquire", "t2", "Library/Hard_Bounce"): "act:acquire:t2:1",
                                    ("upgrade", "t3", "Library/Techno"): "act:upgrade:t3:3"}
    assert run.action_ids(prep) == run.action_ids(prep)  # the same plan twice: the same ids
    assert len(set(run.action_ids(prep).values())) == 3


def test_a_song_added_to_an_earlier_folder_leaves_every_other_id_alone():
    before = run.action_ids(_ided(["A", "B", "C"], [("acquire", "t1", "B"), ("acquire", "t2", "C")]))
    after = run.action_ids(_ided(["A", "B", "C"], [("acquire", "t0", "A"), ("acquire", "t1", "B"), ("acquire", "t2", "C")]))
    assert {k: v for k, v in after.items() if k in before} == before
    assert after[("acquire", "t0", "Library/A")] == "act:acquire:t0:1"
    gone = run.action_ids(_ided(["A", "B", "C"], [("acquire", "t2", "C")]))  # B lost its only action
    assert gone[("acquire", "t2", "Library/C")] == before[("acquire", "t2", "Library/C")] == "act:acquire:t2:3"


def test_a_never_row_has_an_id_and_a_target_outside_the_folders_is_numbered_after_them():
    prep = _ided(["A", "B"], [("acquire", "t1", "A")], never=[("acquire", "t9", "B")])
    stray = run.Action("adopt_bought", "t5", "A", _track("t5"), (0, 0), dest_dir="Library/Elsewhere")
    prep.plan.actions.append(stray)
    ids = run.action_ids(prep)
    assert ids[("acquire", "t9", "Library/B")] == "act:acquire:t9:2"
    assert ids[("adopt_bought", "t5", "Library/Elsewhere")] == "act:adopt_bought:t5:3"


def test_an_own_songs_weekly_check_keeps_its_id_when_a_folder_is_added():
    one = run.action_ids(_ided(["A"], [("upgrade", "local:1", "")]))
    two = run.action_ids(_ided(["A", "B"], [("upgrade", "local:1", "")]))
    assert list(one.values()) == list(two.values()) == ["act:upgrade:local:1:0"]  # no folder: a fixed place
