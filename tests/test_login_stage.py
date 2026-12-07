"""Issue 42: a job that holds the library never takes the support lock for a login save. Its saves (Spotify's refreshed
token, Qobuz's app id and secrets) wait in `<support>/jobs/<id>/logins/` and are applied once the library is let go."""
import contextlib
import json
import os
import stat
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta

import pytest

from discjockey import library, login_stage, qobuz
from discjockey.hub import registry
from discjockey.hub.jobs import Jobs
from discjockey.library import Paths, SupportPaths
from discjockey.sources import spotify

pytestmark = pytest.mark.shapes_unchecked  # stub work under a real job kind

SECRET = "refresh-secret-4711"


class Recorder:
    def __init__(self):
        self.events = []

    def emit(self, event):
        self.events.append(event)


@pytest.fixture
def env(tmp_path):
    paths = Paths(tmp_path, support=tmp_path / ".support")
    paths.data.mkdir()

    @contextmanager
    def awake(reason):
        yield

    reg = registry.Registry(paths.support)
    return paths, Jobs(paths.lock, Recorder().emit, keep_awake=awake, registry=reg), reg


@pytest.fixture
def breaches(monkeypatch):
    """Every time a thread takes the support lock while it holds the library lock (the order issue 42 is about)."""
    seen, held = [], threading.local()
    real_support, real_run = library.support_lock, library.run_lock

    @contextmanager
    def run_lock(*args, **kwargs):
        with real_run(*args, **kwargs):
            held.library = True
            try:
                yield
            finally:
                held.library = False

    @contextmanager
    def support_lock(*args, **kwargs):
        if getattr(held, "library", False):
            seen.append(threading.current_thread().name)
        with real_support(*args, **kwargs):
            yield

    monkeypatch.setattr(library, "run_lock", run_lock)
    monkeypatch.setattr(library, "support_lock", support_lock)
    return seen


def token(refresh="r0", expires=1000.0, access="a0"):
    return {"access_token": access, "refresh_token": refresh, "expires_at": expires}


def put_token(support, **kw):
    support.mkdir(parents=True, exist_ok=True)
    spotify._write_token_file(support / ".spotify_token.json", token(**kw))


def file_token(support):
    return json.loads((support / ".spotify_token.json").read_text())


def qobuz_cfg(paths, app_id="999", secrets=("s1", "s2")):
    qobuz.write_config(paths)
    cfg = qobuz._load_config(qobuz.config_file(paths))
    cfg.file.qobuz.app_id, cfg.file.qobuz.secrets = app_id, list(secrets)
    return cfg


def run_job(js, work, kind="sync", **kw):
    job = js.start(kind, work, **kw)
    assert job.done.wait(10)
    return job


def leftover(reg, paths, *, alive=False, token_data=None, app=None):
    """A job of a worker that died before it applied its saves."""
    files = reg.create("sync", "sync run", {}, "terminal", {"music": str(paths.root), "support": str(paths.support)})
    if token_data is not None:
        login_stage._write(files.dir / login_stage.LOGINS / login_stage.SPOTIFY_TOKEN, token_data)
    if app is not None:
        login_stage._write(files.dir / login_stage.LOGINS / login_stage.QOBUZ_APP, app)
    if not alive:
        files.release_claim()
    return files


def test_a_library_job_takes_no_support_lock_and_its_saves_are_applied_after_it(env, breaches):
    paths, js, reg = env
    support = paths.support
    put_token(support)
    cfg = qobuz_cfg(SupportPaths(support=support))
    seen = {}

    def work(ctx):
        spotify._save_token(support / ".spotify_token.json", token("r1", 2000.0, "a1"))
        qobuz._save_secrets(SupportPaths(support=support), cfg)
        seen["on_disk"] = spotify._token_on_disk(support / ".spotify_token.json")
        seen["session"] = spotify.load_session(SupportPaths(support=support)).token
        seen["file"] = file_token(support)
        seen["config"] = qobuz._load_config(qobuz.config_file(SupportPaths(support=support))).file.qobuz.app_id
        seen["folder"] = sorted(p.name for p in (jobdir() / "logins").iterdir())
        return {}

    def jobdir():
        return next(reg.root.iterdir())

    support.joinpath(".spotify_app.json").write_text('{"client_id": "c"}')
    job = run_job(js, work)
    assert job.finished["ok"]
    assert breaches == []  # no support lock while the library was held
    assert seen["on_disk"]["refresh_token"] == "r1" and seen["session"]["refresh_token"] == "r1"  # the staged one is seen
    assert seen["file"]["refresh_token"] == "r0" and seen["config"] == ""  # the support files are not touched yet
    assert seen["folder"] == sorted([login_stage.QOBUZ_APP, login_stage.SPOTIFY_TOKEN])
    assert file_token(support)["refresh_token"] == "r1"  # applied once the job let go of the library
    assert qobuz._load_config(qobuz.config_file(SupportPaths(support=support))).file.qobuz.app_id == "999"
    assert not (jobdir() / "logins").exists()


def test_a_failed_job_applies_what_it_saved_too_and_keeps_its_own_outcome(env, breaches):
    paths, js, reg = env
    put_token(paths.support)

    def work(ctx):
        spotify._save_token(paths.support / ".spotify_token.json", token("r1", 2000.0))
        raise RuntimeError("boom")

    job = run_job(js, work)
    assert not job.finished["ok"] and file_token(paths.support)["refresh_token"] == "r1"


def test_a_token_save_outside_a_job_is_written_at_once(env):
    paths, js, reg = env
    put_token(paths.support)
    spotify._save_token(paths.support / ".spotify_token.json", token("r1", 2000.0))
    assert file_token(paths.support)["refresh_token"] == "r1"
    assert login_stage.folder(paths.support) is None


def test_an_older_staged_token_never_replaces_a_newer_file(env):
    paths, js, reg = env
    put_token(paths.support, refresh="r0", expires=1000.0)

    def work(ctx):
        spotify._save_token(paths.support / ".spotify_token.json", token("r0", 1500.0, "staged"))
        put_token(paths.support, refresh="r0", expires=3000.0)  # another process refreshed it with the same refresh token
        return {}

    run_job(js, work)
    assert file_token(paths.support)["expires_at"] == 3000.0 and file_token(paths.support)["access_token"] == "a0"


def test_a_busy_support_lock_at_the_end_keeps_the_saves_and_the_job_still_ends_ok(env, monkeypatch):
    paths, js, reg = env
    monkeypatch.setattr(library, "SUPPORT_LOGIN_WAIT_S", 0.2)
    put_token(paths.support)

    def work(ctx):
        spotify._save_token(paths.support / ".spotify_token.json", token("r1", 2000.0))
        return {}

    with library.support_lock(paths.support):
        job = run_job(js, work)
    assert job.finished["ok"] and file_token(paths.support)["refresh_token"] == "r0"
    folder = next(reg.root.iterdir()) / "logins"
    assert (folder / login_stage.SPOTIFY_TOKEN).is_file()
    run_job(js, lambda ctx: {}, kind="hide")  # the next start applies it: its job is over
    assert file_token(paths.support)["refresh_token"] == "r1" and not folder.exists()


def test_a_leftover_of_a_dead_job_is_applied_at_the_next_start_and_one_that_runs_is_left(env):
    paths, js, reg = env
    put_token(paths.support)
    dead = leftover(reg, paths, token_data={"replaces": "r0", "token": token("r1", 2000.0)})
    running = leftover(reg, paths, alive=True, token_data={"replaces": "r0", "token": token("r2", 3000.0)})
    run_job(js, lambda ctx: {}, kind="hide")
    assert file_token(paths.support)["refresh_token"] == "r1"
    assert not (dead.dir / "logins").exists() and (running.dir / "logins").is_dir()
    running.release_claim()


def test_a_leftover_qobuz_app_is_merged_into_the_config(env):
    paths, js, reg = env
    support = SupportPaths(support=paths.support)
    qobuz.write_config(support)
    dead = leftover(reg, paths, app={"app_id": "777", "secrets": ["x"]})
    run_job(js, lambda ctx: {}, kind="hide")
    fresh = qobuz._load_config(qobuz.config_file(support)).file.qobuz
    assert (fresh.app_id, list(fresh.secrets)) == ("777", ["x"]) and not (dead.dir / "logins").exists()


def test_a_leftover_with_no_config_file_is_dropped(env):
    paths, js, reg = env
    dead = leftover(reg, paths, app={"app_id": "777", "secrets": ["x"]})
    run_job(js, lambda ctx: {}, kind="hide")
    assert not (dead.dir / "logins").exists() and not qobuz.config_file(SupportPaths(support=paths.support)).exists()


def test_prune_keeps_a_folder_that_still_holds_login_saves(env):
    paths, js, reg = env
    old = leftover(reg, paths, token_data={"replaces": "r0", "token": token("r1")})
    plain = reg.create("sync", "sync run", {}, "terminal", {"music": str(paths.root), "support": str(paths.support)})
    plain.release_claim()
    for files in (old, plain):
        files.update(started=(datetime.now().astimezone() - timedelta(days=400)).isoformat())
        files.flush()
    keep = registry.KEEP_JOBS
    registry.KEEP_JOBS = 0
    try:
        removed = reg.prune(datetime.now().astimezone())
    finally:
        registry.KEEP_JOBS = keep
    assert removed == [plain.id] and old.dir.is_dir()


def test_staged_files_are_private(env):
    paths, js, reg = env
    put_token(paths.support)
    seen = {}

    def work(ctx):
        spotify._save_token(paths.support / ".spotify_token.json", token("r1", 2000.0))
        folder = login_stage.folder(paths.support)
        seen["file"] = stat.S_IMODE(os.stat(folder / login_stage.SPOTIFY_TOKEN).st_mode)
        seen["folder"] = stat.S_IMODE(os.stat(folder).st_mode)
        return {}

    run_job(js, work)
    assert seen == {"file": 0o600, "folder": 0o700}


@pytest.mark.parametrize("change", ["signed_out", "new_client_id", "new_login_elsewhere"])
def test_a_staged_token_stops_counting_when_the_login_it_refreshed_changes(env, change):
    paths, js, reg = env
    sp = paths.support / ".spotify_token.json"
    put_token(paths.support, refresh="r0", expires=1000.0)
    seen = {}

    def work(ctx):
        spotify._save_token(sp, token("r1", 2000.0))
        assert spotify._token_on_disk(sp)["refresh_token"] == "r1"  # counts while the file still holds r0
        if change == "signed_out":
            sp.unlink()  # spotify_sign_out
        elif change == "new_client_id":
            sp.unlink()  # HubApi._save_client_id removes the old app's token
        else:
            put_token(paths.support, refresh="other", expires=500.0)  # another process signed in again
        seen["on_disk"] = spotify._token_on_disk(sp)
        seen["current"] = login_stage.current_spotify_tokens(paths.support)
        return {}

    run_job(js, work)
    assert seen["current"] == []
    assert seen["on_disk"] == (None if change != "new_login_elsewhere" else token("other", 500.0))
    if change == "new_login_elsewhere":
        assert file_token(paths.support)["refresh_token"] == "other"  # apply dropped the copy, wrote nothing
    else:
        assert not sp.exists()  # the removed login did not come back
    assert not (next(reg.root.iterdir()) / "logins").exists()


def test_with_no_token_file_nothing_is_staged(env):
    paths, js, reg = env
    seen = {}

    def work(ctx):
        spotify._save_token(paths.support / ".spotify_token.json", token("r1", 2000.0))
        seen["staged"] = login_stage.staged(paths.support, login_stage.SPOTIFY_TOKEN)
        return {}

    run_job(js, work)
    assert seen["staged"] == [] and not (paths.support / ".spotify_token.json").exists()


def test_the_staging_cannot_end_between_the_token_lookup_and_the_decision(tmp_path, monkeypatch):
    """With no token file the login was removed during the run: nothing is written, by the caller either. The lookup of
    the file is where the staging could end (another thread leaving the job), so it must happen under the staging's
    guard: the ending thread, started inside the lookup, has to wait for the decision."""
    ender = []
    real_lookup = login_stage._file_refresh_token

    def lookup(support):
        stack = ender[0]
        t = threading.Thread(target=stack.close)
        ender.append(t)
        t.start()
        t.join(0.05)  # unguarded, the staging is over by now; guarded, the thread waits for the guard
        return real_lookup(support)

    stack = contextlib.ExitStack()
    stack.enter_context(login_stage.staging(tmp_path, tmp_path / "jobs" / "a"))
    ender.append(stack)
    monkeypatch.setattr(login_stage, "_file_refresh_token", lookup)
    assert login_stage.stage_spotify_token(tmp_path, token()) is True  # handled: the caller writes no file
    ender[1].join(5)
    assert not ender[1].is_alive() and login_stage.folder(tmp_path) is None  # the staging ended after the decision
    assert not (tmp_path / ".spotify_token.json").exists()


def test_a_new_login_is_never_staged(env, monkeypatch):
    paths, js, reg = env
    support = paths.support
    seen = {}

    def work(ctx):
        monkeypatch.setattr(spotify, "_wait_for_redirect", lambda url, open_browser, on_url=None, token=None: {"code": "c", "state": "S"})
        monkeypatch.setattr(spotify.secrets, "token_urlsafe", lambda n: "S")
        monkeypatch.setattr(spotify, "_http", lambda *a, **k: (200, {}, json.dumps(
            {"access_token": "A", "refresh_token": "R", "expires_in": 3600}).encode()))
        spotify.login("cid", support / ".spotify_token.json")
        seen["staged"] = login_stage.staged(support, login_stage.SPOTIFY_TOKEN)
        return {}

    run_job(js, work, kind="hide")  # (a library job; `login sign-in` itself runs in a settings job)
    assert seen["staged"] == [] and file_token(support)["refresh_token"] == "R"


def test_a_new_qobuz_login_is_never_staged(env, monkeypatch):
    paths, js, reg = env
    seen = {}

    class Client:
        def __init__(self, cfg):
            self.cfg = cfg

        async def login(self):
            self.cfg.file.qobuz.app_id, self.cfg.file.qobuz.secrets = "555", ["z"]

    monkeypatch.setattr(qobuz, "QobuzClient", Client)
    monkeypatch.setattr(qobuz, "_test_search", lambda client, runner: None)

    def work(ctx):
        qobuz._save_login(SupportPaths(support=paths.support), "dj@example.com", "hash")
        seen["staged"] = login_stage.staged(paths.support, login_stage.QOBUZ_APP)
        return {}

    run_job(js, work, kind="hide")
    assert seen["staged"] == []
    assert qobuz._load_config(qobuz.config_file(SupportPaths(support=paths.support))).file.qobuz.app_id == "555"


def test_a_second_staging_of_the_same_support_folder_is_a_bug(tmp_path):
    with login_stage.staging(tmp_path, tmp_path / "jobs" / "a"):
        with pytest.raises(RuntimeError):
            with login_stage.staging(tmp_path, tmp_path / "jobs" / "b"):
                pass
    assert login_stage.folder(tmp_path) is None


def test_an_unreadable_staged_file_is_skipped_and_no_secret_reaches_the_log(env, caplog):
    paths, js, reg = env
    put_token(paths.support)
    (paths.support / ".spotify_token.json").chmod(0o600)
    files = leftover(reg, paths, token_data={"replaces": "r0", "token": token(SECRET, 9999.0)})
    (files.dir / "logins" / login_stage.QOBUZ_APP).write_text("not json")  # unreadable: dropped, not fatal
    assert login_stage.apply(paths.support, files.dir, 1.0)
    assert SECRET not in caplog.text


def test_a_qobuz_part_that_fails_does_not_stop_the_spotify_part(env, monkeypatch):
    paths, js, reg = env
    put_token(paths.support)
    qobuz.write_config(SupportPaths(support=paths.support))

    def broken(*args, **kwargs):
        raise OSError("config.toml is not writable")

    monkeypatch.setattr(qobuz, "_merge_secrets", broken)
    files = leftover(reg, paths, token_data={"replaces": "r0", "token": token("r1", 2000.0)},
                     app={"app_id": "777", "secrets": ["x"]})
    assert login_stage.apply(paths.support, files.dir, 1.0) is False
    assert file_token(paths.support)["refresh_token"] == "r1"  # Spotify's token went in
    assert (files.dir / login_stage.LOGINS).is_dir()  # the folder stays: the next start tries Qobuz again


def test_a_spotify_part_that_fails_does_not_stop_the_qobuz_part(env, monkeypatch):
    paths, js, reg = env
    put_token(paths.support)
    support = SupportPaths(support=paths.support)
    qobuz.write_config(support)

    def broken(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(spotify, "_write_token_file", broken)
    files = leftover(reg, paths, token_data={"replaces": "r0", "token": token("r1", 2000.0)},
                     app={"app_id": "777", "secrets": ["x"]})
    assert login_stage.apply(paths.support, files.dir, 1.0) is False
    assert qobuz._load_config(qobuz.config_file(support)).file.qobuz.app_id == "777"
    assert (files.dir / login_stage.LOGINS).is_dir()


def test_a_save_after_the_staging_ended_is_written_at_once(tmp_path):
    assert login_stage.try_stage(tmp_path, login_stage.QOBUZ_APP, {"app_id": "1"}) is False  # nothing is staging
    with login_stage.staging(tmp_path, tmp_path / "jobs" / "a"):
        assert login_stage.try_stage(tmp_path, login_stage.QOBUZ_APP, {"app_id": "1"}) is True
        assert (tmp_path / "jobs" / "a" / "logins" / login_stage.QOBUZ_APP).is_file()
    assert login_stage.folder(tmp_path) is None
    assert login_stage.try_stage(tmp_path, login_stage.QOBUZ_APP, {"app_id": "2"}) is False
    assert json.loads((tmp_path / "jobs" / "a" / "logins" / login_stage.QOBUZ_APP).read_text()) == {"app_id": "1"}


def test_a_folder_that_another_process_applied_meanwhile_is_not_a_failure(env, monkeypatch, caplog):
    paths, js, reg = env
    put_token(paths.support)
    files = leftover(reg, paths, token_data={"replaces": "r0", "token": token("r1", 2000.0)})
    real = library.support_lock

    @contextmanager
    def lock(*args, **kwargs):
        with real(*args, **kwargs):
            import shutil
            shutil.rmtree(files.dir / login_stage.LOGINS)  # the other process got there first
            yield

    monkeypatch.setattr(library, "support_lock", lock)
    assert login_stage.apply(paths.support, files.dir, 1.0) is True
    assert "could not be applied" not in caplog.text


def test_a_busy_support_lock_costs_a_start_one_wait_not_one_per_leftover(env, monkeypatch):
    import time
    paths, js, reg = env
    monkeypatch.setattr(library, "SUPPORT_WAIT_S", 0.3)
    put_token(paths.support)
    folders = [leftover(reg, paths, token_data={"replaces": "r0", "token": token("r1", 2000.0)}) for _ in range(2)]
    with library.support_lock(paths.support):
        began = time.monotonic()
        job = js.start("hide", lambda ctx: {})
        took = time.monotonic() - began
        assert job.done.wait(10)
    assert took < 0.6  # two folders at 0.3 s each would be 0.6 s or more
    assert all((f.dir / login_stage.LOGINS).is_dir() for f in folders)


def test_a_refused_start_still_applies_a_dead_jobs_leftover(env):
    from discjockey.hub.jobs import Busy
    paths, js, reg = env
    put_token(paths.support)
    started, release = threading.Event(), threading.Event()

    def hold(ctx):
        started.set()
        assert release.wait(10)
        return {}

    running = js.start("hide", hold)
    assert started.wait(10)
    dead = leftover(reg, paths, token_data={"replaces": "r0", "token": token("r1", 2000.0)})
    try:
        with pytest.raises(Busy):
            js.start("hide", lambda ctx: {})
        assert not (dead.dir / login_stage.LOGINS).exists() and file_token(paths.support)["refresh_token"] == "r1"
    finally:
        release.set()
        assert running.done.wait(10)
