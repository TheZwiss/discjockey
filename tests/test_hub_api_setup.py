import errno
import json
import threading
import time
from types import SimpleNamespace

import pytest
from hub_helpers import make_api, make_root, make_unbound_api, wait_job
from tools_helpers import CheckRun, FakePyPI

import discjockey
from discjockey import library, qobuz, tool_updates, tools, words
from discjockey.sources import soundcloud, spotify
from discjockey.library import run_lock
from discjockey.settings import Account, Settings, load_settings, save_settings


@pytest.fixture
def root(tmp_path):
    return make_root(tmp_path)


def test_check_tools(root):
    import yt_dlp.version
    api, _ = make_api(root, which=lambda tool: None if tool == "deno" else f"/opt/homebrew/bin/{tool}")
    t = api.setup_check_tools()
    assert t["tools"] == {"ffmpeg": True, "ffprobe": True, "deno": False}
    assert t["missing"] == ["deno"] and t["hints"] == {"deno": "brew install deno"}
    assert t["redirect_uri"] == "http://127.0.0.1:8888/callback"
    assert "versions" not in t and t["download_tools_problem"] is None
    tools_by_name = {t_["name"]: t_ for t_ in t["download_tools"]}
    assert list(tools_by_name) == ["yt-dlp", "streamrip"]  # in the card's order
    assert tools_by_name["yt-dlp"] == {"name": "yt-dlp", "version": yt_dlp.version.__version__, "source": "built_in",
                                       "waiting": None, "previous": None,
                                       "value_text": f"{yt_dlp.version.__version__} (built in)"}
    assert [(p["name"], p["found"], p["tone"], p["line_text"]) for p in t["programs"]] == [
        ("ffmpeg", True, "good", words.TOOL_PURPOSE["ffmpeg"]), ("ffprobe", True, "good", words.TOOL_PURPOSE["ffprobe"]),
        ("deno", False, "problem", "missing · helps with YouTube downloads")]
    assert t["tone"] == "problem"  # the card's mark: one program is missing
    assert t["fix_text"] == words.TOOLS_FIX_TEXT  # what to do with the lines, while one is missing
    assert [p["fix"] for p in t["programs"]] == [None, None, "brew install deno"]  # the line to type, only under a missing one
    assert (t["needs_reopen"], t["reopen_title"], t["reopen_text"], t["reopen_quit_text"]) == (False, None, None, None)
    assert (t["back_text"], t["back_confirm"]) == (None, None)
    assert tools_by_name["streamrip"]["version"] and tools_by_name["streamrip"]["source"] == "built_in"


def test_a_missing_ffmpeg_and_ffprobe_show_one_install_line_under_ffmpeg(root):
    api, _ = make_api(root, which=lambda tool: None)
    assert {p["name"]: p["fix"] for p in api.setup_check_tools()["programs"]} == {
        "ffmpeg": "brew install ffmpeg", "ffprobe": None, "deno": "brew install deno"}
    api, _ = make_api(root, which=lambda tool: None if tool == "ffprobe" else "/opt/homebrew/bin/" + tool)
    assert {p["name"]: p["fix"] for p in api.setup_check_tools()["programs"]} == {
        "ffmpeg": None, "ffprobe": "brew install ffmpeg", "deno": None}


def test_save_client_id(root):
    api, rec = make_api(root)
    assert api.setup_save_client_id("not one")["kind"] == "refused"
    assert wait_job(api, rec, api.setup_save_client_id(" 4f1c" + "0" * 24 + "e9a2 ")).ok
    assert json.loads(root.spotify_app.read_text()) == {"client_id": "4f1c" + "0" * 24 + "e9a2"}


def test_spotify_login_opens_the_system_browser(root, monkeypatch):
    root.spotify_app.write_text(json.dumps({"client_id": "0" * 32}))
    seen = {}

    def fake_login(client_id, token_path, open_browser, token, on_url=None):
        seen.update(client_id=client_id, token_path=token_path)
        open_browser("https://accounts.spotify.com/authorize?x")
        token_path.write_text("{}")

    monkeypatch.setattr(spotify, "login", fake_login)
    monkeypatch.setattr(spotify, "load_session", lambda p: object())
    monkeypatch.setattr(spotify, "current_user", lambda s: ("dj1", "DJ One"))
    api, rec = make_api(root)
    f = wait_job(api, rec, api.setup_spotify_login())
    assert f.ok and f.result == {"user": "DJ One"} and seen["token_path"] == root.spotify_token
    assert json.loads(root.spotify_app.read_text()) == {"client_id": "0" * 32, "user": "DJ One"}  # Settings shows it
    assert api._svc.calls["open_url"] == ["https://accounts.spotify.com/authorize?x"]


def test_connecting_a_service_clears_its_stored_read_problem(root, monkeypatch):
    root.spotify_app.write_text(json.dumps({"client_id": "0" * 32}))
    monkeypatch.setattr(spotify, "login", lambda client_id, token_path, open_browser, token, on_url=None: None)
    monkeypatch.setattr(spotify, "load_session", lambda p: object())
    monkeypatch.setattr(spotify, "current_user", lambda s: ("dj1", "DJ One"))
    monkeypatch.setattr(qobuz, "password_login", lambda p, e, pw: None)
    api, rec = make_api(root)
    store_failed_read(root, "not_set_up", "spotify", "Connect Spotify first.")
    assert wait_job(api, rec, api.setup_qobuz_login("dj@example.com", "pw")).ok
    assert stored_problem(root) == ("not_set_up", "spotify", "Connect Spotify first.")  # Qobuz's login says nothing about it
    assert wait_job(api, rec, api.setup_spotify_login()).ok
    assert stored_problem(root) == (None, None, "")  # a new window shows no problem: the stored read's is cleared
    store_failed_read(root, "not_set_up", "qobuz", "Connect Qobuz first.")
    assert wait_job(api, rec, api.setup_qobuz_login("dj@example.com", "pw")).ok
    assert stored_problem(root) == (None, None, "")
    assert api.dashboard()["read_status"]["problem"] is None  # the page unblocks without a restart


def store_failed_read(paths, problem, service, message):
    from datetime import datetime
    from discjockey import db
    from discjockey.models import StoredRead
    with db.connect(paths.db_file) as conn:
        db.store_read(conn, StoredRead("sync", datetime.now(), [], None, [], problem, service, message), None)


def stored_problem(paths):
    """What a new window shows of the stored read's problem: (kind, service, words), as a new hub answers them."""
    api, _ = make_api(paths)
    status = api.job_status()["read_status"]
    return status["problem"], status["problem_service"], status["message"]


def test_spotify_login_can_be_cancelled(root, monkeypatch):
    root.spotify_app.write_text(json.dumps({"client_id": "0" * 32}))

    def waiting(client_id, token_path, open_browser, token, on_url=None):
        while True:
            token.check()
            time.sleep(0.01)

    monkeypatch.setattr(spotify, "login", waiting)
    api, rec = make_api(root)
    answer = api.setup_spotify_login()
    time.sleep(0.05)
    assert api.stop()["stopped"]
    assert wait_job(api, rec, answer).problem == "stopped"


def test_spotify_login_without_a_client_id(root):
    api, rec = make_api(root)
    f = wait_job(api, rec, api.setup_spotify_login())
    assert (f.ok, f.message) == (False, "Paste the Client ID first.")


def test_spotify_login_failure_kind(root, monkeypatch):
    root.spotify_app.write_text(json.dumps({"client_id": "0" * 32}))

    def busy(*a, **k):
        raise spotify.SpotifyError("Port 8888 is busy.", "login_failed")

    monkeypatch.setattr(spotify, "login", busy)
    api, rec = make_api(root)
    assert wait_job(api, rec, api.setup_spotify_login()).problem == "login_failed"


def test_qobuz_login_records_its_check(root, monkeypatch):
    logins = []
    monkeypatch.setattr(qobuz, "password_login", lambda p, e, pw: logins.append(("password", e)))
    save_settings(root.settings_file, Settings(qobuz_skipped=True))
    api, rec = make_api(root)
    assert wait_job(api, rec, api.setup_qobuz_login("dj@example.com", "pw")).ok
    assert logins == [("password", "dj@example.com")]
    s = load_settings(root.settings_file)
    assert not s.qobuz_skipped and s.qobuz_last_check == {"ok": True, "problem": None, "kbps": None,
                                                          "at": "2026-10-20T21:47:00"}


def test_a_rejected_qobuz_login_is_recorded_as_failed(root, monkeypatch):
    def refuse(p, e, pw):
        raise qobuz.QobuzLoginRejected("Qobuz did not accept your login. Sign in to Qobuz again with your e-mail address and password.")

    monkeypatch.setattr(qobuz, "password_login", refuse)
    api, rec = make_api(root)
    done = wait_job(api, rec, api.setup_qobuz_login("dj@example.com", "pw"))
    assert not done.ok
    assert load_settings(root.settings_file).qobuz_last_check["problem"] == "login_failed"


def test_an_offline_qobuz_login_records_no_check(root, monkeypatch):
    def offline(p, e, pw):
        raise qobuz.QobuzError("Couldn't reach Qobuz.")

    monkeypatch.setattr(qobuz, "password_login", offline)
    save_settings(root.settings_file, Settings())
    api, rec = make_api(root)
    done = wait_job(api, rec, api.setup_qobuz_login("dj@example.com", "pw"))
    assert (done.ok, done.problem) == (False, "failed")
    assert load_settings(root.settings_file).qobuz_last_check is None


def test_qobuz_login_failure_is_plain(root, monkeypatch):
    def refuse(p, e, pw):
        raise qobuz.QobuzError("Qobuz did not accept your login. Sign in to Qobuz again with your e-mail address and password.")

    monkeypatch.setattr(qobuz, "password_login", refuse)
    api, rec = make_api(root)
    f = wait_job(api, rec, api.setup_qobuz_login("dj@example.com", "secret pw"))
    assert (f.ok, f.problem) == (False, "failed") and "secret" not in f.message


def test_setup_status_says_the_version(tmp_path):
    api, _ = make_unbound_api(tmp_path / "support")
    status = api.setup_status()
    assert status["version"] == discjockey.__version__ and "app_created" not in status


def test_setup_status_without_a_music_folder_says_the_settings_rows(tmp_path):
    api, _ = make_unbound_api(tmp_path / "support")
    status = api.setup_status()
    rows = {r["id"]: r for r in status["rows"]}
    assert [r["id"] for r in status["rows"]] == ["qobuz", "youtube", "soundcloud", "spotify", "youtube_music", "music",
                                                  "upgrades", "programs", "about", "reports"]  # no `folders`: its line is live
    assert (rows["music"]["line_text"], rows["music"]["tone"]) == ("not chosen", "none")
    assert rows["reports"]["line_text"] == "no reports yet" and rows["reports"]["tone"] == "none"
    assert status["reports_text"] == "No reports yet"
    assert rows["about"]["line_text"].startswith(discjockey.__version__)
    assert status["attention"] == "spotify"  # a Spotify that is not set up needs the user first


def test_setup_status_says_the_six_steps_and_keeps_the_five_required_ones_for_next_step(tmp_path):
    api, _ = make_unbound_api(tmp_path / "support")
    status = api.setup_status()
    assert [(s["id"], s["reachable"], s["blocked"]) for s in status["steps"]] == [
        ("music", True, True), ("existing", False, False), ("tools", False, False), ("spotify", False, True),
        ("downloads", False, True), ("playlists", False, True)]  # no folder: only the first step opens
    assert status["steps"][0]["blocked_text"] == "Choose your music folder first." and status["next_step"] == "music"


def test_the_steps_follow_the_library_and_the_settings(root, monkeypatch):
    api, _ = make_api(root, which=lambda tool: None if tool == "deno" else f"/opt/homebrew/bin/{tool}")
    steps = {s["id"]: s for s in api.setup_status()["steps"]}
    assert (steps["tools"]["done"], steps["tools"]["blocked_text"]) == (False, "Install the missing programs, then Check again.")
    assert steps["music"]["done"] and steps["music"]["continue_filled"] and steps["playlists"]["done"]
    assert not steps["spotify"]["reachable"] and steps["existing"]["reachable"]  # the open step locks the later ones, not "existing"
    api._svc.which = lambda tool: f"/opt/homebrew/bin/{tool}"
    save_settings(root.settings_file, Settings(import_skipped=True))
    status = api.setup_status()
    assert {s["id"]: s["done"] for s in status["steps"]}["existing"] and status["next_step"] == "spotify"
    assert [s["id"] for s in status["steps"] if s["blocked"]] == ["spotify", "downloads"]


def test_the_optional_step_never_changes_next_step_or_complete(root):
    api, _ = make_api(root)
    root.spotify_app.write_text(json.dumps({"client_id": "0" * 32}))
    root.spotify_token.write_text(json.dumps({"access_token": "a", "refresh_token": "r"}))
    save_settings(root.settings_file, Settings(qobuz_skipped=True))
    status = api.setup_status()
    assert status["complete"] and status["next_step"] is None and not status["existing"]
    assert all(s["done"] for s in status["steps"] if not s["optional"])
    assert [s["id"] for s in status["steps"] if s["optional"]] == ["existing"]


def test_the_spotify_step_follows_the_state_settings_shows(root):
    """One rule decides "Spotify is done" (`spotify.state` connected or left_out), for the Setup step and Settings' row."""
    api, _ = make_api(root)
    steps = lambda: {s["id"]: s for s in api.setup_status()["steps"]}  # noqa: E731
    root.spotify_token.write_text(json.dumps({"refresh_token": "r"}))  # a login without a Client ID file
    status = api.setup_status()
    assert (status["spotify"]["state"], steps()["spotify"]["done"], status["spotify_tone"], status["spotify_can_skip"]) == (
        "connected", True, "good", False)
    root.spotify_token.unlink()
    save_settings(root.settings_file, Settings(spotify_skipped=True))
    status = api.setup_status()  # the root's playlists.txt lists Spotify playlists. Left out, but a switched-on playlist is Spotify's: Settings says "not set up", Setup agrees
    assert (status["spotify"]["state"], steps()["spotify"]["done"], status["spotify_can_skip"]) == ("not_set_up", False, False)
    assert steps()["spotify"]["blocked_text"] == "Connect Spotify, or choose I don't use Spotify."
    root.playlists_file.write_text("")
    status = api.setup_status()
    assert (status["spotify"]["state"], steps()["spotify"]["done"], status["spotify_tone"], status["spotify_can_skip"]) == (
        "left_out", True, "none", False)


def test_a_refresh_reads_the_setup_facts_once_and_counts_reports_without_parsing_them(root, monkeypatch):
    from discjockey.hub import api as hub_api
    api, _ = make_api(root)
    root.reports.mkdir(parents=True, exist_ok=True)
    (root.reports / "2026-01-02_030405.json").write_text("{}")
    (root.reports / "2026-01-03_030405.json").write_text("not json")  # damaged: the row counts the file, the runs list skips it
    (root.reports / "notes.json").write_text("{}")
    calls = {"status": 0, "music": 0}
    real_status, real_music = hub_api.setup_status, api._music_status
    monkeypatch.setattr(hub_api, "setup_status", lambda *a, **k: calls.__setitem__("status", calls["status"] + 1) or real_status(*a, **k))
    monkeypatch.setattr(api, "_music_status", lambda *a, **k: calls.__setitem__("music", calls["music"] + 1) or real_music(*a, **k))
    monkeypatch.setattr(api, "_reports", lambda: pytest.fail("the reports row counts the files, it parses none"))
    status = api.setup_status()
    assert status["reports_text"] == "2 sync reports"
    assert calls == {"status": 1, "music": 1}


def test_setup_status_says_where_spotify_stands_as_downloads_view_does(root):
    api, _ = make_api(root)
    for facts in ({}, {"client_id": "0" * 32}, {"client_id": "0" * 32, "user": "DJ One"}):
        root.spotify_app.write_text(json.dumps(facts))
        status = api.setup_status()
        assert status["spotify"]["state"] == api.downloads_view()["spotify"]["state"]
    assert status["spotify"]["state"] == "not_connected"
    assert status["spotify_parts"] == [{"text": "Your Spotify app is ready. Connect to log in.", "strong": False}]
    root.spotify_token.write_text(json.dumps({"refresh_token": "r"}))
    status = api.setup_status()
    assert (status["spotify"]["state"], status["spotify_parts"]) == ("connected", [{"text": "Connected as DJ One", "strong": True}])
    root.spotify_token.unlink()
    save_settings(root.settings_file, Settings(spotify_skipped=True))
    assert api.setup_status()["spotify"]["state"] == "not_connected"  # skipped, but a playlist of the file is Spotify's
    root.playlists_file.write_text("")
    status = api.setup_status()
    assert status["spotify"]["state"] == "left_out" and status["spotify_parts"][0] == {"text": "Left out.", "strong": True}


def test_setup_status_rows_follow_the_library_and_the_settings(root):
    api, _ = make_api(root, which=lambda tool: None if tool == "deno" else f"/opt/homebrew/bin/{tool}")
    status = api.setup_status()
    rows = {r["id"]: r for r in status["rows"]}
    assert rows["music"]["line_text"].startswith("/") or rows["music"]["line_text"].startswith("~")
    assert (rows["programs"]["line_text"], rows["programs"]["tone"]) == ("deno missing", "problem")
    assert (rows["upgrades"]["line_text"], rows["upgrades"]["tone"]) == ("Automatic at the end of each sync", "good")
    assert rows["youtube_music"]["line_text"] == "public playlists · Liked music off"
    # the rows say what `downloads_view` says of the same sources, as sent
    downloads = api.downloads_view()
    for service in ("qobuz", "youtube", "soundcloud"):
        assert rows[service]["line_text"] == downloads["downloads"][service]["row_text"]
        assert rows[service]["card_tone"] == downloads["downloads"][service]["card_tone"]
    assert rows["spotify"]["line_text"] == downloads["spotify"]["row_text"]


def test_setup_status_still_answers_when_the_records_cannot_be_read(root):
    api, _ = make_api(root)
    def unreadable():
        raise library.StateError("library.db can't be read")

    api._shown_state = unreadable
    status = api.setup_status()
    assert status["ok"] and status["attention"] in {r["id"] for r in status["rows"]}


def test_open_licenses_opens_the_folder(tmp_path, monkeypatch):
    folder = tmp_path / "licenses"
    folder.mkdir()
    monkeypatch.setattr(tools, "licenses_dir", lambda: folder)
    api, _ = make_unbound_api(tmp_path / "support")
    assert api.open_licenses()["ok"]
    assert api._svc.calls["open_path"] == [folder]


def test_open_licenses_refuses_a_missing_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(tools, "licenses_dir", lambda: tmp_path / "gone")
    api, _ = make_unbound_api(tmp_path / "support")
    assert api.open_licenses()["kind"] == "refused"


def test_the_script_app_is_gone():
    from discjockey.hub import api as api_mod
    assert not hasattr(api_mod.HubApi, "setup_create_app")
    with pytest.raises(ImportError):
        __import__("discjockey.hub.bundle")


def test_update_tools(root):
    api, rec = make_api(root, fetch=FakePyPI("2999.1.1"), run=CheckRun())  # newer than any installed yt-dlp
    f = wait_job(api, rec, api.update_tools())
    assert f.ok and f.result["after"] == {"yt-dlp": "2999.1.1"} and f.result["restart"] is True
    assert f.result["lines_text"] == [f"yt-dlp {f.result['before']['yt-dlp']} → 2999.1.1"]
    checked = api.setup_check_tools()
    yt = {t["name"]: t for t in checked["download_tools"]}["yt-dlp"]
    assert yt["waiting"] == "2999.1.1"
    # the reopen note follows `waiting`, which `restart` equals right after a change (they differ only when a version is unreadable)
    assert checked["needs_reopen"] is True and checked["reopen_text"] == words.reopen_text("2999.1.1", False)
    assert checked["reopen_quit_text"] == words.reopen_text("2999.1.1", True)
    assert checked["reopen_title"] == words.REOPEN_TITLE
    # Go back would only cancel the waiting version: it is offered once the person has reopened
    assert (checked["back_text"], checked["back_confirm"]) == (None, None)
    f = wait_job(api, rec, api.update_tools())  # the same newest again: nothing downloaded, the reopen still waits
    assert f.ok and f.result["before"] == f.result["after"] == {"yt-dlp": "2999.1.1"} and f.result["restart"] is True
    assert f.result["lines_text"] == ["yt-dlp 2999.1.1 (already the newest)"]
    offline, rec2 = make_api(root)  # the default fetch: no network in tests
    f = wait_job(offline, rec2, offline.update_tools())
    assert (f.ok, f.problem, f.message) == (False, "offline", tool_updates.OFFLINE)


def test_update_tools_when_already_the_newest(root):
    api, rec = make_api(root, fetch=FakePyPI("2000.1.1"), run=CheckRun())  # older than the installed yt-dlp
    f = wait_job(api, rec, api.update_tools())
    assert f.ok and f.result["before"] == f.result["after"] and f.result["restart"] is False


def _server_error(url):
    raise tool_updates.HttpStatus(503, url)


def _not_json(url):
    return b"<html>maintenance</html>"


@pytest.mark.parametrize("kwargs,message", [
    ({"fetch": _server_error, "run": CheckRun()}, tool_updates.SERVER_ERROR),
    ({"fetch": _not_json, "run": CheckRun()}, tool_updates.BAD_ANSWER),
    ({"fetch": FakePyPI("2999.1.1", pure=False), "run": CheckRun()}, tool_updates.NO_WHEEL),
    ({"fetch": FakePyPI("2999.1.1", damage="yt"), "run": CheckRun()}, tool_updates.DAMAGED),
    ({"fetch": FakePyPI("2999.1.1"), "run": CheckRun(ok=False)}, tool_updates.CHECK_FAILED),
])
def test_update_tools_failures_are_plain_sentences(root, kwargs, message):
    api, rec = make_api(root, **kwargs)
    f = wait_job(api, rec, api.update_tools())
    assert (f.ok, f.problem, f.message) == (False, "failed", message)
    assert tools.current_folder(root.support) is None


def test_update_tools_disk_problem_is_plain(root, monkeypatch):
    def full(folder):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(tool_updates, "_sync_folder", full)
    api, rec = make_api(root, fetch=FakePyPI("2999.1.1"), run=CheckRun())
    f = wait_job(api, rec, api.update_tools())
    assert (f.ok, f.problem) == (False, "failed")
    assert f.message == tool_updates.DISK.format(reason="the disk is full") and "errno" not in f.message.lower()


def test_rollback_tools(root):
    api, rec = make_api(root, fetch=FakePyPI("2999.1.1"), run=CheckRun())
    assert wait_job(api, rec, api.update_tools()).ok
    checked = api.setup_check_tools()
    previous = {t["name"]: t for t in checked["download_tools"]}["yt-dlp"]["previous"]
    f = wait_job(api, rec, api.rollback_tools())
    assert f.ok and f.result["before"] == {"yt-dlp": "2999.1.1"} and f.result["after"] == {"yt-dlp": previous}
    assert f.result["restart"] is False  # this window never used 2999.1.1
    assert f.result["lines_text"] == [f"yt-dlp 2999.1.1 → {previous}"]
    assert api.setup_check_tools()["needs_reopen"] is False
    assert tools.current_folder(root.support) is None
    f = wait_job(api, rec, api.rollback_tools())
    assert (f.ok, f.problem, f.message) == (False, "refused", tool_updates.NOTHING_TO_UNDO)


def test_update_tools_is_refused_while_a_sync_holds_the_engine(root):
    import threading
    pypi = FakePyPI("2999.1.1")
    api, _ = make_api(root, fetch=pypi, run=CheckRun())
    release = threading.Event()
    api._jobs.start("sync", lambda ctx: release.wait(5) and None)
    try:
        assert api.update_tools()["kind"] == "busy"
    finally:
        release.set()
        api._jobs.wait(5)
    with run_lock(root.lock):  # `discjockey` in a terminal is syncing
        answer = api.update_tools()
    assert answer["ok"] is False and answer["kind"] == "console"
    assert pypi.requested == [] and not tools.tools_root(root.support).exists()


def test_rollback_tools_is_refused_while_a_sync_or_the_console_holds_the_engine(root):
    import threading
    api, rec = make_api(root, fetch=FakePyPI("2999.1.1"), run=CheckRun())
    assert wait_job(api, rec, api.update_tools()).ok
    kept = tools.current_folder(root.support)
    release = threading.Event()
    api._jobs.start("sync", lambda ctx: release.wait(5) and None)
    try:
        assert api.rollback_tools()["kind"] == "busy"
    finally:
        release.set()
        api._jobs.wait(5)
    with run_lock(root.lock):  # `discjockey` in a terminal is syncing
        answer = api.rollback_tools()
    assert answer["ok"] is False and answer["kind"] == "console"
    assert tools.current_folder(root.support) == kept and kept.is_dir()  # nothing was stepped back or deleted


def test_check_tools_survives_a_failing_download_tools_read(root, monkeypatch, caplog):
    def broken(support):
        raise RuntimeError("secret detail")

    monkeypatch.setattr(tool_updates, "current_status", broken)
    api, _ = make_api(root, which=lambda tool: None if tool == "deno" else f"/opt/homebrew/bin/{tool}")
    with caplog.at_level("WARNING"):
        t = api.setup_check_tools()
    assert t["ok"] is not False and t["tools"] == {"ffmpeg": True, "ffprobe": True, "deno": False}
    assert t["missing"] == ["deno"] and t["download_tools"] is None
    assert t["download_tools_problem"] == api_mod.DOWNLOAD_TOOLS_UNREADABLE and "secret" not in t["download_tools_problem"]
    assert "secret detail" in caplog.text
    # the versions are the Programs card's own read: the Settings row still says what `which` found (D11a divergence)
    rows = {r["id"]: r["line_text"] for r in api.setup_status()["rows"]}
    assert rows["programs"] == "deno missing"
    assert (t["reopen_title"], t["reopen_text"], t["back_text"], t["back_confirm"]) == (None, None, None, None)


def test_a_status_that_comes_back_empty_has_the_same_problem_as_one_that_fails(root, monkeypatch):
    """`download_tools` is null exactly when `download_tools_problem` says why: no card is left without a sentence."""
    monkeypatch.setattr(tool_updates, "current_status", lambda support: {})
    api, _ = make_api(root)
    t = api.setup_check_tools()
    assert t["download_tools"] is None and t["download_tools_problem"] == api_mod.DOWNLOAD_TOOLS_UNREADABLE


def test_the_whole_contract_is_there(root):
    from test_hub_api import CONTRACT
    api, _ = make_api(root)
    assert {name for name in dir(api) if not name.startswith("_")} == CONTRACT


def test_the_qobuz_password_step_names_the_page():
    from discjockey.hub.outcomes import person_step
    step = person_step("qobuz_password", email="dj@example.com")
    assert "https://www.qobuz.com/signin/forget-password" in step["say"]


def test_quit_closes_the_window_but_not_during_a_change(root):
    import threading
    api, _ = make_api(root)
    asked = []
    api._quit = lambda: asked.append(1)
    gate = threading.Event()
    api._jobs.start("x", lambda ctx: gate.wait(5))
    try:
        r = api.quit()
        assert (r["ok"], r["kind"]) == (False, "busy") and "quit" in r["message"] and asked == []
    finally:
        gate.set()
        api._jobs.wait(5)
    assert api.quit() == {"ok": True} and asked == [1]


class CheckingFallback:
    answer = {"ok": True, "problem": None, "kbps": 256, "detail": ""}

    def __init__(self, **kw):
        pass

    def check_account(self, service, browser, profile=None, pacer=None):
        return dict(CheckingFallback.answer)


def test_setup_account_checks_saves_and_keeps_the_qobuz_limit(root):
    save_settings(root.settings_file, Settings(75))
    api, rec = make_api(root, fallback=CheckingFallback)
    done = wait_job(api, rec, api.setup_account("youtube", "chrome"))
    assert done.result["saved"] and done.result["check"]["message"] == "✓ YouTube Premium works (256 kbps)."
    s = load_settings(root.settings_file)
    checked = {"ok": True, "problem": None, "kbps": 256, "at": "2026-10-20T21:47:00"}
    assert s.daily_qobuz_limit == 75 and s.accounts["youtube"] == Account("chrome", 30, last_check=checked)
    assert api.setup_status()["accounts"]["youtube"] == {"browser": "chrome", "browser_name": "Chrome",
                                                         "daily_limit": 30, "profile": None, "profile_name": None,
                                                         "last_check": checked}


def test_a_saved_soundcloud_login_clears_a_stored_soundcloud_read_problem(root):
    """A you/likes line whose login SoundCloud did not accept blocks the read (login_expired, service soundcloud) until
    the user signs in again in Settings; saving that login makes the stored problem out of date."""
    api, rec = make_api(root, fallback=CheckingFallback)
    store_failed_read(root, "login_expired", "soundcloud", "SoundCloud didn't accept the login from Chrome.")
    assert wait_job(api, rec, api.setup_account("soundcloud", "chrome")).result["saved"]
    assert stored_problem(root)[0] is None
    store_failed_read(root, "login_expired", "qobuz", "Qobuz is not accepted.")  # another service's problem stays
    assert wait_job(api, rec, api.setup_account("soundcloud", "chrome")).result["saved"]
    assert stored_problem(root)[0] == "login_expired"


def test_a_saved_soundcloud_login_leaves_an_offline_problem(root):
    """A login cannot cure SoundCloud not answering: only login_expired and the likes hint are cleared."""
    api, rec = make_api(root, fallback=CheckingFallback)
    store_failed_read(root, "offline", "soundcloud", "SoundCloud is not responding.")
    assert wait_job(api, rec, api.setup_account("soundcloud", "chrome")).result["saved"]
    assert stored_problem(root)[:2] == ("offline", "soundcloud")


def test_a_saved_soundcloud_login_clears_the_likes_hint_only(root):
    """W8 (a likes link without the account) is cured by the login; W4/W5 (a private or removed set) are not."""
    api, rec = make_api(root, fallback=CheckingFallback)
    store_failed_read(root, "playlist_unreadable", "soundcloud", soundcloud.LIKES_HINT)
    assert wait_job(api, rec, api.setup_account("soundcloud", "chrome")).result["saved"]
    assert stored_problem(root)[0] is None
    for words in (soundcloud.UNREADABLE_SET, soundcloud.UNREADABLE_HINT):
        store_failed_read(root, "playlist_unreadable", "soundcloud", words)
        assert wait_job(api, rec, api.setup_account("soundcloud", "chrome")).result["saved"]
        assert (stored_problem(root)[0], stored_problem(root)[2]) == ("playlist_unreadable", words)


def test_a_youtube_login_without_premium_is_saved_for_liked_music_only(root):
    CheckingFallback.answer = {"ok": False, "problem": "no_premium", "kbps": 129, "detail": ""}
    try:
        api, rec = make_api(root, fallback=CheckingFallback)
        done = wait_job(api, rec, api.setup_account("youtube", "chrome"))
        message = done.result["check"]["message"]
        assert done.result["saved"] and "no YouTube Premium" in message and "Liked music" in message
        s = load_settings(root.settings_file)
        assert s.accounts["youtube"].last_check["problem"] == "no_premium"
        assert "youtube" not in s.download_accounts  # never used for a download
        assert api.setup_status()["youtube_music"]["can_turn_on"]
        assert api.downloads_view()["downloads"]["youtube"]["state"] == "no_premium"
        done = wait_job(api, rec, api.setup_account("soundcloud", "chrome"))  # SoundCloud: saved with a note
        assert done.result["saved"] and "soundcloud" in load_settings(root.settings_file).download_accounts
    finally:
        CheckingFallback.answer = {"ok": True, "problem": None, "kbps": 256, "detail": ""}


def test_checking_a_free_youtube_login_again_with_no_login_keeps_it_as_today(root):
    free = {"ok": False, "problem": "no_premium", "kbps": 129, "at": "2026-10-20T21:47:00"}
    save_settings(root.settings_file, Settings(accounts={"youtube": Account("chrome", 30, last_check=free)}))
    CheckingFallback.answer = {"ok": False, "problem": "not_logged_in", "kbps": None, "detail": ""}
    try:
        api, rec = make_api(root, fallback=CheckingFallback)
        done = wait_job(api, rec, api.setup_account("youtube", "chrome"))
        assert done.ok and not done.result["saved"]
        a = load_settings(root.settings_file).accounts["youtube"]
        assert a.last_check["problem"] == "not_logged_in"
        assert api.downloads_view()["downloads"]["youtube"]["state"] == "off"
    finally:
        CheckingFallback.answer = {"ok": True, "problem": None, "kbps": 256, "detail": ""}


def test_skip_qobuz_and_log_in_again(root):
    api, rec = make_api(root)
    wait_job(api, rec, api.setup_skip_qobuz())
    st = api.setup_status()
    assert st["qobuz_skipped"] and st["next_step"] != "downloads"
    assert load_settings(root.settings_file).qobuz_skipped


def test_forget_account(root):
    save_settings(root.settings_file, Settings(accounts={"youtube": Account("chrome", 30)}))
    api, rec = make_api(root)
    wait_job(api, rec, api.setup_forget_account("youtube"))
    assert api.setup_status()["accounts"] == {"youtube": None, "soundcloud": None}


def test_setup_account_refuses_unknown_names(root):
    api, _ = make_api(root)
    assert api.setup_account("tidal", "chrome")["ok"] is False
    assert api.setup_account("youtube", "arc")["ok"] is False


def test_downloads_view_shows_each_source_and_the_library(root):
    save_settings(root.settings_file, Settings(accounts={"youtube": Account("chrome", 30, profile="Profile 2")}))
    api, _ = make_api(root)
    d = api.downloads_view()["downloads"]
    assert d["qobuz"]["state"] in ("on", "off") and d["youtube"]["state"] == "on"
    assert d["youtube"]["profile"] == "Profile 2" and d["youtube"]["profile_name"] == "Profile 2"  # no browser files
    assert d["soundcloud"]["state"] == "off" and set(d["library"]) == {"lossless", "account", "free", "total"}


# --- signing in through the browser (spec settings-setup §5, §7, §13) ---

from browser_helpers import chrome_cookies, local_state  # noqa: E402

from discjockey import browsers  # noqa: E402
from discjockey.hub import api as api_mod, jobs  # noqa: E402

NO_LOGIN = {"readable": True, "problem": None, "profiles": []}


@pytest.fixture
def chrome_home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    local_state(home, {"Default": "Person 1", "Profile 2": "DJ"})
    (home / "Library/Application Support/Google/Chrome/Default").mkdir(parents=True, exist_ok=True)
    chrome_cookies(home, "Profile 2", [(".youtube.com", "SAPISID")])
    monkeypatch.setattr(browsers, "installed", lambda h, apps=None: ["safari", "chrome"])
    monkeypatch.setattr(browsers, "default_browser", lambda h: "chrome")
    return home


def wait_sign_in(api, rec, answer, timeout=10):
    assert answer["ok"], answer
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        f = rec.finished(answer["job_id"])
        if f is not None:
            return f
        time.sleep(0.01)
    raise AssertionError("the sign-in did not finish")


def test_find_logins_lists_installed_browsers_with_their_profiles(root, chrome_home):
    api, _ = make_api(root, home=chrome_home)
    r = api.find_logins("youtube")
    assert [b["id"] for b in r["browsers"]] == ["chrome", "safari"]  # the default browser first
    chrome = r["browsers"][0]
    assert chrome["default"] and chrome["readable"]
    assert chrome["profiles"] == [{"id": "Default", "name": "Person 1", "signed_in": False},
                                  {"id": "Profile 2", "name": "DJ", "signed_in": True}]
    assert api.find_logins("qobuz")["ok"] is False


def test_find_logins_offers_the_first_login_and_the_browser_menu(root, chrome_home):
    api, _ = make_api(root, home=chrome_home)
    r = api.find_logins("youtube")
    assert r["offer"]["kind"] == "found" and r["offer"]["text"] == "Found your YouTube login in Chrome (DJ)."
    assert r["offer"]["hint_text"] == "Use it, and Discjockey checks one song for the 256 kbps."
    assert "keychain_text" not in r["offer"] and "checked_before" not in r["offer"]  # the hint is `downloads_view`'s
    assert [(c["key"], c["label"], c["note_text"]) for c in r["menu"]] == [
        ("chrome:Default", "Chrome · Person 1", "default browser"), ("chrome:Profile 2", "Chrome · DJ", "signed in"),
        ("safari:#0", "Safari", None)]
    assert [c["offer"]["kind"] for c in r["menu"]] == ["none", "found", "none"]


CHROME_KEYCHAIN = "macOS will ask about “Chrome Safe Storage” once. Click Always Allow."


def test_the_keychain_warning_is_downloads_views_and_leaves_with_the_first_check_in_that_browser(root, chrome_home):
    api, _ = make_api(root, home=chrome_home)
    hints = api.downloads_view()["downloads"]["keychain_text"]
    assert hints["chrome"] == CHROME_KEYCHAIN and set(hints) == {"chrome", "brave", "edge"}  # never Safari or Firefox
    assert "Microsoft Edge Safe Storage" in hints["edge"]
    save_settings(root.settings_file, Settings(75, accounts={"youtube": Account("chrome", 30, last_check={
        "ok": True, "problem": None, "kbps": 256, "at": "2026-10-20T21:47:00"})}))
    after = api.downloads_view()["downloads"]["keychain_text"]  # the same api, read again: as current as the saved check
    assert set(after) == {"brave", "edge"}
    save_settings(root.settings_file, Settings(75, accounts={"youtube": Account("chrome", 30)}))  # saved, never checked
    assert "chrome" in api.downloads_view()["downloads"]["keychain_text"]


def test_sign_in_phase_words(root, chrome_home, monkeypatch):
    polls = iter([NO_LOGIN, NO_LOGIN, NO_LOGIN, {"readable": True, "problem": None, "profiles": ["Profile 2"]}])
    monkeypatch.setattr(browsers, "logins", lambda s, b, h: next(polls))
    monkeypatch.setattr(api_mod, "_SIGN_IN_POLL", 0.01)
    api, rec = make_api(root, home=chrome_home, fallback=CheckingFallback)
    done = wait_sign_in(api, rec, api.account_sign_in("youtube", "chrome"))
    waiting, checking = [e for e in rec.events if isinstance(e, jobs.SignInPhase)]
    assert (waiting.text, checking.text) == ("Waiting for your sign-in in Chrome…", "Checking one song…")
    assert waiting.offer["kind"] == "none" and waiting.offer["searched"] == ["Chrome"]
    assert waiting.offer["text"] == "No YouTube login in Chrome."
    assert waiting.offer["hint_text"] == ("Sign in opens YouTube in Chrome, your default browser. "
                                          "Discjockey notices the login by itself.")
    assert waiting.hint_text == ("Use the window that just opened to sign in. "
                                 "Discjockey keeps watching for 10 minutes.") and checking.hint_text is None
    assert done.result["check"]["tone"] == "good" and done.result["unreadable"] is None


@pytest.mark.parametrize("problem, tone, unreadable", [(None, "good", False), ("no_premium", "warn", False),
                                                       ("not_logged_in", "problem", False), ("cookies_unreadable", "problem", True)])
def test_a_check_says_its_tone_and_safari_offers_full_disk_access(root, problem, tone, unreadable):
    CheckingFallback.answer = {"ok": problem is None, "problem": problem, "kbps": 160, "detail": ""}
    try:
        api, rec = make_api(root, fallback=CheckingFallback)
        done = wait_job(api, rec, api.setup_account("youtube", "safari"))
    finally:
        CheckingFallback.answer = {"ok": True, "problem": None, "kbps": 256, "detail": ""}
    assert done.result["check"]["tone"] == tone
    assert (done.result["unreadable"] or {}).get("kind") == ("unreadable" if unreadable else None)


def test_sign_in_opens_the_page_waits_then_checks_and_saves_the_profile(root, chrome_home, monkeypatch):
    polls = iter([NO_LOGIN, NO_LOGIN, NO_LOGIN, {"readable": True, "problem": None, "profiles": ["Profile 2"]}])
    monkeypatch.setattr(browsers, "logins", lambda s, b, h: next(polls))
    monkeypatch.setattr(api_mod, "_SIGN_IN_POLL", 0.01)
    api, rec = make_api(root, home=chrome_home, fallback=CheckingFallback)
    done = wait_sign_in(api, rec, api.account_sign_in("youtube", "chrome"))
    assert done.ok and done.result["saved"] and done.result["profile"] == "Profile 2"
    assert api._svc.calls["open_in"] == [("chrome", api_mod._SIGN_IN_URLS["youtube"], None)]
    assert [e.phase for e in rec.events if isinstance(e, jobs.SignInPhase)] == ["waiting", "checking"]
    a = load_settings(root.settings_file).accounts["youtube"]
    assert (a.browser, a.profile, a.last_check["ok"], a.last_check["kbps"]) == ("chrome", "Profile 2", True, 256)
    assert api.setup_status()["accounts"]["youtube"]["profile_name"] == "DJ"


def test_sign_in_does_not_block_other_hub_work(root, chrome_home, monkeypatch):
    monkeypatch.setattr(browsers, "logins", lambda s, b, h: NO_LOGIN)
    monkeypatch.setattr(api_mod, "_SIGN_IN_POLL", 0.01)
    api, rec = make_api(root, home=chrome_home)
    start = api.account_sign_in("soundcloud", "chrome")
    other = api.setup_forget_account("youtube")  # a write job while the sign-in waits
    assert other["ok"] and wait_job(api, rec, other).ok
    assert api.job_status()["sign_in"]["kind"] == "account_sign_in"
    assert api.account_sign_in("youtube", "chrome")["kind"] == "busy"  # one sign-in at a time
    assert api.stop()["stopped"] is False  # Stop is for write jobs; it never ends the sign-in
    assert api.stop_sign_in()["stopped"] is True
    done = wait_sign_in(api, rec, start)
    assert not done.ok and done.problem == "stopped"
    assert dict(load_settings(root.settings_file).accounts) == {}


def test_sign_in_times_out_and_changes_nothing(root, chrome_home, monkeypatch):
    monkeypatch.setattr(browsers, "logins", lambda s, b, h: NO_LOGIN)
    monkeypatch.setattr(api_mod, "_SIGN_IN_POLL", 0.01)
    monkeypatch.setattr(api_mod, "_SIGN_IN_TIMEOUT", 0.05)
    api, rec = make_api(root, home=chrome_home)
    done = wait_sign_in(api, rec, api.account_sign_in("youtube", "chrome"))
    assert not done.ok and done.problem == "failed" and "10 minutes" in done.message
    assert dict(load_settings(root.settings_file).accounts) == {}


def test_sign_in_with_safari_without_full_disk_access_ends_at_once(root, chrome_home, monkeypatch):
    monkeypatch.setattr(browsers, "logins", lambda s, b, h: {"readable": False, "problem": "no_access",
                                                            "profiles": []})
    api, rec = make_api(root, home=chrome_home)
    done = wait_sign_in(api, rec, api.account_sign_in("youtube", "safari"))
    assert not done.ok and "Full Disk Access" in done.message
    assert api._svc.calls["open_in"] == []  # nothing opened: it couldn't see the login anyway
    assert api.open_privacy_settings()["ok"]
    assert api._svc.calls["open_url"] == [api_mod._PRIVACY_SETTINGS]


def test_sign_in_refuses_unknown_or_missing_browsers(root, chrome_home):
    api, _ = make_api(root, home=chrome_home)
    assert api.account_sign_in("tidal", "chrome")["ok"] is False
    assert api.account_sign_in("youtube", "arc")["ok"] is False
    r = api.account_sign_in("youtube", "brave")
    assert r["ok"] is False and "isn't installed" in r["message"]


def test_a_failed_check_of_the_saved_login_is_recorded(root):
    save_settings(root.settings_file, Settings(accounts={"youtube": Account("chrome", 30)}))
    CheckingFallback.answer = {"ok": False, "problem": "not_logged_in", "kbps": None, "detail": ""}
    try:
        api, rec = make_api(root, fallback=CheckingFallback)
        done = wait_job(api, rec, api.setup_account("youtube", "chrome"))
        assert done.ok and not done.result["saved"]
        a = load_settings(root.settings_file).accounts["youtube"]
        assert a.browser == "chrome" and a.last_check["problem"] == "not_logged_in"
        assert api.downloads_view()["downloads"]["youtube"]["state"] == "off"
    finally:
        CheckingFallback.answer = {"ok": True, "problem": None, "kbps": 256, "detail": ""}


class QobuzCheckSource:
    def __init__(self, hits=None, error=None):
        self.hits, self.error = hits, error

    def search(self, query, limit=10):
        if self.error:
            raise self.error
        return self.hits

    def close(self):
        pass


def test_qobuz_check_login_records_the_outcome(root):
    api, rec = make_api(root, open_qobuz=lambda p: QobuzCheckSource(["hit"]))
    assert wait_job(api, rec, api.qobuz_check_login()).ok
    assert load_settings(root.settings_file).qobuz_last_check["ok"] is True
    store_failed_read(root, "not_set_up", "qobuz", "Connect Qobuz first.")  # a good check clears the stored read problem...
    assert wait_job(api, rec, api.qobuz_check_login()).ok and stored_problem(root)[0] is None

    def refuse(p):
        raise qobuz.QobuzLoginRejected("Qobuz did not accept your login. Sign in to Qobuz again with your e-mail address and password.")

    api, rec = make_api(root, open_qobuz=refuse)
    store_failed_read(root, "not_set_up", "qobuz", "Connect Qobuz first.")
    done = wait_job(api, rec, api.qobuz_check_login())
    assert not done.ok and done.message == "Qobuz did not accept your login. Sign in to Qobuz again with your e-mail address and password."
    assert load_settings(root.settings_file).qobuz_last_check["problem"] == "login_failed"
    assert stored_problem(root)[0] == "not_set_up"  # ...a refused one doesn't


def test_the_qobuz_check_takes_its_slot_before_asking_qobuz(root):
    order = []

    class Source(QobuzCheckSource):
        def search(self, query, limit=10):
            order.append("request")
            return ["hit"]

    api, rec = make_api(root, open_qobuz=lambda p: order.append("login") or Source(),
                        pacer=lambda support, emit, token: SimpleNamespace(
                            before_qobuz_search=lambda: order.append("slot")))
    assert wait_job(api, rec, api.qobuz_check_login()).ok
    assert order == ["slot", "login", "request"]


def test_a_pacer_that_cannot_write_is_not_a_qobuz_that_cannot_be_reached(root):
    def broken(support, emit, token):
        def slot():
            raise OSError("pace.json is locked")

        return SimpleNamespace(before_qobuz_search=slot)

    api, rec = make_api(root, open_qobuz=lambda p: QobuzCheckSource(["hit"]), pacer=broken)
    done = wait_job(api, rec, api.qobuz_check_login())
    assert not done.ok and "Couldn't reach Qobuz" not in done.message
    assert load_settings(root.settings_file).qobuz_last_check is None


def test_a_setup_account_check_hands_the_pacer_to_the_listing(root):
    given = []

    class Fallback(CheckingFallback):
        def check_account(self, service, browser, profile=None, pacer=None):
            given.append(pacer)
            return super().check_account(service, browser, profile)

    spy = object()
    api, rec = make_api(root, fallback=Fallback, pacer=lambda support, emit, token: spy)
    assert wait_job(api, rec, api.setup_account("youtube", "chrome")).result["saved"]
    assert given == [spy]


def test_qobuz_check_login_logged_in_but_the_search_finds_nothing(root):
    api, rec = make_api(root, open_qobuz=lambda p: QobuzCheckSource([]))
    done = wait_job(api, rec, api.qobuz_check_login())
    assert not done.ok and done.problem == "failed" and "found nothing" in done.message
    last = load_settings(root.settings_file).qobuz_last_check
    assert (last["ok"], last["problem"]) == (False, "search_failed")


@pytest.mark.parametrize("where", ["open", "search", "plain"])
def test_qobuz_check_login_offline_records_no_check(root, where):
    # being offline or a Qobuz hiccup says nothing about the login: the last check stays, Qobuz isn't shown signed out
    save_settings(root.settings_file, Settings(qobuz_last_check={"ok": True, "problem": None, "kbps": None,
                                                                 "at": "2026-10-19T10:00:00"}))

    def opening(p):
        if where == "open":
            raise qobuz.QobuzError("Could not log in to Qobuz (ClientConnectorError). Check the internet connection")
        if where == "search":
            return QobuzCheckSource(error=qobuz.QobuzError("Qobuz did not answer within 30 seconds"))
        return QobuzCheckSource(error=OSError("Network is unreachable"))

    api, rec = make_api(root, open_qobuz=opening)
    done = wait_job(api, rec, api.qobuz_check_login())
    assert not done.ok and done.problem == "failed"
    assert {"open": "internet connection", "search": "did not answer",
            "plain": "Couldn't reach Qobuz"}[where] in done.message
    assert load_settings(root.settings_file).qobuz_last_check["at"] == "2026-10-19T10:00:00"


def test_spotify_sign_out_keeps_the_client_id_and_saves_the_name_at_login(root):
    root.spotify_app.write_text(json.dumps({"client_id": "a" * 32, "user": "DJ One"}))
    root.spotify_token.write_text('{"refresh_token": "r"}')
    api, rec = make_api(root)
    assert api.setup_status()["spotify_user"] == "DJ One"
    assert wait_job(api, rec, api.spotify_sign_out()).ok
    st = api.setup_status()
    assert st["spotify_app"] and not st["spotify_login"] and st["spotify_user"] is None
    assert json.loads(root.spotify_app.read_text()) == {"client_id": "a" * 32}


# --- the sign-in slot and the one-writer rule (spec settings-setup §13) ---

class NoCheckFallback:
    def __init__(self, **kw):
        pass

    def check_account(self, service, browser, profile=None, pacer=None):
        pytest.fail("no account check beside a sync")


def switchable_logins(monkeypatch):
    """browsers.logins that finds nothing until seen["profiles"] is set."""
    seen = {"profiles": []}
    monkeypatch.setattr(browsers, "logins",
                        lambda s, b, h: {"readable": True, "problem": None, "profiles": list(seen["profiles"])})
    monkeypatch.setattr(api_mod, "_SIGN_IN_POLL", 0.01)
    return seen


def wait_for(cond, timeout=5):
    end = time.monotonic() + timeout
    while not cond():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.01)


def waiting_phase(rec):
    return any(isinstance(e, jobs.SignInPhase) and e.phase == "waiting" for e in rec.events)


def test_a_sign_in_that_ends_during_a_hub_sync_does_not_check(root, chrome_home, monkeypatch):
    seen = switchable_logins(monkeypatch)
    api, rec = make_api(root, home=chrome_home, fallback=NoCheckFallback)
    start = api.account_sign_in("youtube", "chrome")
    wait_for(lambda: waiting_phase(rec))
    release = threading.Event()
    sync = api._jobs.start("sync", lambda ctx: release.wait(5) and None)  # the user starts a sync meanwhile
    try:
        seen["profiles"] = ["Profile 2"]
        done = wait_sign_in(api, rec, start)
        assert not done.ok and done.problem == "sync_running" and "Check again after the sync" in done.message
        assert [e.phase for e in rec.events if isinstance(e, jobs.SignInPhase)] == ["waiting"]
    finally:
        release.set()
        assert sync.done.wait(5)
    assert dict(load_settings(root.settings_file).accounts) == {}


def test_a_sign_in_that_ends_during_a_console_run_does_not_check(root, chrome_home, monkeypatch):
    seen = switchable_logins(monkeypatch)
    api, rec = make_api(root, home=chrome_home, fallback=NoCheckFallback)
    start = api.account_sign_in("youtube", "chrome")
    wait_for(lambda: waiting_phase(rec))
    with run_lock(root.lock):  # a terminal run started meanwhile
        seen["profiles"] = ["Profile 2"]
        done = wait_sign_in(api, rec, start)
    assert not done.ok and done.problem == "sync_running"
    assert dict(load_settings(root.settings_file).accounts) == {}


@pytest.mark.shapes_unchecked  # the stub job under the real kind `save_limits` answers {}
def test_a_sign_in_save_never_races_a_write_job(root, chrome_home, monkeypatch):
    # the write job holds the engine lock and changes settings itself: the sign-in's save must not overwrite it
    seen = switchable_logins(monkeypatch)
    save_settings(root.settings_file, Settings(75))
    api, rec = make_api(root, home=chrome_home, fallback=CheckingFallback)
    start = api.account_sign_in("youtube", "chrome")
    wait_for(lambda: waiting_phase(rec))
    release = threading.Event()

    def save_limit(ctx):
        release.wait(5)
        api._update_settings(lambda s: s.with_limit("qobuz", 90, None, 0))  # inside the job: no deadlock
        return {}

    job = api._jobs.start("save_limits", save_limit)
    seen["profiles"] = ["Profile 2"]
    done = wait_sign_in(api, rec, start)
    release.set()
    assert job.done.wait(5) and rec.finished(job.id).ok
    assert not done.ok and done.problem == "busy" and "couldn't save it" in done.message
    s = load_settings(root.settings_file)
    assert s.daily_qobuz_limit == 90 and dict(s.accounts) == {}


def test_sign_in_with_firefox_accepts_a_login_in_any_profile(root, chrome_home, monkeypatch):
    # Firefox can't be told which profile to open: the page opens in its default one, so any login counts
    monkeypatch.setattr(browsers, "installed", lambda h, apps=None: ["firefox", "chrome"])
    polls = iter([NO_LOGIN, {"readable": True, "problem": None, "profiles": ["abc.default-release"]}])
    monkeypatch.setattr(browsers, "logins", lambda s, b, h: next(polls))
    monkeypatch.setattr(api_mod, "_SIGN_IN_POLL", 0.01)
    api, rec = make_api(root, home=chrome_home, fallback=CheckingFallback)
    done = wait_sign_in(api, rec, api.account_sign_in("youtube", "firefox", "xyz.dj"))
    assert done.ok and done.result["saved"] and done.result["profile"] == "abc.default-release"
    a = load_settings(root.settings_file).accounts["youtube"]
    assert (a.browser, a.profile) == ("firefox", "abc.default-release")


def test_sign_in_prefers_the_chosen_profile_and_chromium_waits_for_it(root, chrome_home, monkeypatch):
    monkeypatch.setattr(browsers, "installed", lambda h, apps=None: ["firefox", "chrome"])
    monkeypatch.setattr(browsers, "logins",
                        lambda s, b, h: {"readable": True, "problem": None, "profiles": ["a.default", "b.dj"]})
    monkeypatch.setattr(api_mod, "_SIGN_IN_POLL", 0.01)
    api, rec = make_api(root, home=chrome_home, fallback=CheckingFallback)
    assert wait_sign_in(api, rec, api.account_sign_in("youtube", "firefox", "b.dj")).result["profile"] == "b.dj"

    monkeypatch.setattr(browsers, "logins",
                        lambda s, b, h: {"readable": True, "problem": None, "profiles": ["Default"]})
    monkeypatch.setattr(api_mod, "_SIGN_IN_TIMEOUT", 0.05)
    done = wait_sign_in(api, rec, api.account_sign_in("soundcloud", "chrome", "Profile 2"))
    assert not done.ok and "10 minutes" in done.message  # Chrome opened Profile 2's window: only its login counts


def test_open_in_opens_a_chosen_chromium_profile_in_its_own_window(monkeypatch):
    runs = []
    monkeypatch.setattr(api_mod.subprocess, "run", lambda cmd, check: runs.append(cmd))
    api_mod._open_in("chrome", "https://music.youtube.com", "Profile 2")
    api_mod._open_in("brave", "https://soundcloud.com", None)
    api_mod._open_in("firefox", "https://soundcloud.com", "xyz.dj")
    assert runs == [
        ["open", "-na", "Google Chrome", "--args", "--profile-directory=Profile 2", "https://music.youtube.com"],
        ["open", "-a", "Brave Browser", "https://soundcloud.com"],
        ["open", "-a", "Firefox", "https://soundcloud.com"],
    ]


def test_skip_spotify_and_connect_it_later(root, monkeypatch):
    api, rec = make_api(root)
    assert api.setup_status()["next_step"] == "spotify" and not api.setup_status()["spotify_skipped"]
    assert wait_job(api, rec, api.setup_skip_spotify()).ok
    st = api.setup_status()
    assert st["spotify_skipped"] and not st["spotify_login"]
    assert st["next_step"] == "spotify"  # "I don't use Spotify", yet a switched-on playlist is Spotify's: the login is still needed
    root.playlists_file.write_text("")
    assert api.setup_status()["next_step"] != "spotify"
    assert load_settings(root.settings_file).spotify_skipped
    root.spotify_app.write_text(json.dumps({"client_id": "0" * 32}))
    monkeypatch.setattr(spotify, "login", lambda *a, **k: None)
    monkeypatch.setattr(spotify, "load_session", lambda paths: None)
    monkeypatch.setattr(spotify, "current_user", lambda session: ("id", "DJ One"))
    assert wait_job(api, rec, api.setup_spotify_login()).ok
    assert not load_settings(root.settings_file).spotify_skipped


def test_the_existing_music_step_is_done_by_a_folder_or_a_skip_and_never_blocks(tmp_path, monkeypatch):
    from datetime import datetime
    from hub_helpers import import_folder, music_root
    from discjockey import db
    paths = music_root(tmp_path)
    api, rec = make_api(paths)
    st = api.setup_status()
    assert (st["existing"], st["import_folders"], st["import_skipped"]) == (False, 0, False)
    required = (st["complete"], st["next_step"])
    assert api.setup_skip_import() == {"ok": True}  # a brief save, not a job
    assert rec.events == [] and load_settings(paths.settings_file).import_skipped
    st = api.setup_status()
    assert (st["existing"], st["import_folders"], st["import_skipped"]) == (True, 0, True)
    assert (st["complete"], st["next_step"]) == required  # the required steps are the same either way
    save_settings(paths.settings_file, Settings())
    with db.connect(paths.db_file) as conn:
        db.add_watched_folder(conn, import_folder(tmp_path, 1), datetime(2026, 10, 20))
    st = api.setup_status()
    assert (st["existing"], st["import_folders"], st["import_skipped"]) == (True, 1, False)
    assert (st["complete"], st["next_step"]) == required


def test_skipping_the_existing_music_step_changes_nothing_while_a_folder_is_watched(tmp_path):
    from datetime import date, datetime
    from hub_helpers import import_folder, music_root
    from discjockey import db
    """The engine decides what a skip means (Continue calls it whatever the page last read): a watched folder does the
    step already, so no flag is saved, and removing the last folder later leaves the step open."""
    paths = music_root(tmp_path)
    api, rec = make_api(paths)
    with db.connect(paths.db_file) as conn:
        folder_id = db.add_watched_folder(conn, import_folder(tmp_path, 1), datetime(2026, 10, 20)).id
    assert api.setup_skip_import() == {"ok": True}
    assert load_settings(paths.settings_file).import_skipped is False
    with db.connect(paths.db_file) as conn:
        db.remove_watched_folder(conn, folder_id, date(2026, 10, 21))
    assert api.setup_status()["existing"] is False
    assert api.setup_skip_import() == {"ok": True}
    assert load_settings(paths.settings_file).import_skipped is True
    assert api.setup_skip_import() == {"ok": True} and api.setup_status()["existing"] is True  # twice: still one skip


def test_the_existing_music_step_without_a_music_folder_and_while_a_job_writes(tmp_path):
    api, rec = make_unbound_api(tmp_path / "support")
    st = api.setup_status()
    assert (st["existing"], st["import_folders"]) == (False, 0) and st["next_step"] == "music"
    assert api.setup_skip_import() == {"ok": True}  # Setup's skip works before the library is bound too
    assert api.setup_status()["existing"] is True


def test_skipping_the_existing_music_step_waits_for_a_running_job(root):
    api, rec = make_api(root)
    gate = threading.Event()
    api._jobs.start("x", lambda ctx: gate.wait(5))
    try:
        r = api.setup_skip_import()
        assert (r["ok"], r["kind"]) == (False, "busy") and not load_settings(root.settings_file).import_skipped
    finally:
        gate.set()
        api._jobs.wait(5)
    assert api.setup_skip_import() == {"ok": True}


# --- the person's steps of a login check and a sign-in (issue 39 V4.7a) ---

def recorded_steps(api):
    """Every `ctx.set_person_steps` call of the jobs this api runs, in order (the registry shows only the last)."""
    calls = []
    api._jobs._person_steps_of = lambda job: lambda steps: calls.append([s["id"] for s in steps])
    return calls


def test_a_sign_in_says_sign_in_while_it_waits_then_the_keychain_step_for_a_chromium_check(root, chrome_home, monkeypatch):
    seen = switchable_logins(monkeypatch)
    api, rec = make_api(root, home=chrome_home, fallback=CheckingFallback)
    calls = recorded_steps(api)
    start = api.account_sign_in("youtube", "chrome")
    wait_for(lambda: waiting_phase(rec) and ["step:sign_in"] in calls)
    seen["profiles"] = ["Profile 2"]
    assert wait_sign_in(api, rec, start).ok
    assert calls == [["step:sign_in"], [], ["step:keychain"], [], []]  # waiting, signed in, the read, read done, the end


def test_a_sign_in_to_safari_asks_for_no_keychain_step(root, chrome_home, monkeypatch):
    seen = switchable_logins(monkeypatch)
    seen["profiles"] = ["Default"]
    api, rec = make_api(root, home=chrome_home, fallback=CheckingFallback)
    calls = recorded_steps(api)
    assert wait_sign_in(api, rec, api.account_sign_in("youtube", "safari")).ok
    assert calls == [["step:sign_in"], [], []]


def test_a_chromium_check_says_keychain_while_it_reads_and_nothing_after(root):
    api, rec = make_api(root)
    calls = recorded_steps(api)
    during = []
    api._svc.fallback = lambda **kw: SimpleNamespace(check_account=lambda *a, **k: during.append(list(calls)) or
                                                    dict(CheckingFallback.answer))
    for browser in ("chrome", "brave", "edge", "safari", "firefox"):
        calls.clear(), during.clear()
        assert wait_job(api, rec, api.setup_account("youtube", browser)).ok
        if browser in browsers.CHROMIUM:
            assert (during, calls) == ([[["step:keychain"]]], [["step:keychain"], []])
        else:
            assert (during, calls) == ([[]], [])  # Safari and Firefox read with no macOS question


def test_a_check_that_raises_still_clears_the_keychain_step(root):
    api, rec = make_api(root)
    calls = recorded_steps(api)

    def broken(**kw):
        raise RuntimeError("boom")
    api._svc.fallback = broken
    assert not wait_job(api, rec, api.setup_account("youtube", "chrome")).ok
    assert calls == [["step:keychain"], []]


def test_the_safari_refusal_of_a_sign_in_carries_the_step_and_the_next(root, chrome_home, monkeypatch):
    monkeypatch.setattr(browsers, "logins", lambda s, b, h: {"readable": False, "problem": "no_access", "profiles": []})
    api, rec = make_api(root, home=chrome_home)
    done = wait_sign_in(api, rec, api.account_sign_in("youtube", "safari"))
    error = api._jobs.sign_in.error
    assert done.problem == "failed" and error.next == [{"run": "open privacy-settings", "why": words.PRIVACY_WHY}]
    assert [s["id"] for s in error.person_steps] == ["step:full_disk_access"]
    assert "Discjockey" in error.person_steps[0]["say"]  # the window's own app


CHECKED = {"service": "youtube", "browser": "chrome", "profile": "Profile 2"}


def checked(saved, problem=None, kbps=256, **where):
    return {**CHECKED, **where, "saved": saved, "check": {"ok": saved and problem is None, "problem": problem, "kbps": kbps,
                                                             "message": "the check's own words"}}


@pytest.mark.parametrize("result", (checked(True), checked(True, "no_premium", 128)))
def test_a_saved_login_says_its_message_and_nothing_more(root, result):
    api, _ = make_api(root)
    assert api._result_words("setup_account", result) == {"message": "the check's own words"}


def test_a_login_that_is_not_there_says_how_to_sign_in_with_the_profile_quoted(root):
    api, _ = make_api(root)
    said = api._result_words("setup_account", checked(False, "not_logged_in"))
    assert (said["outcome"], said["reason"]) == ("needs_person", "browser_sign_in")
    assert said["next"] == [{"run": "login sign-in youtube --browser chrome --profile 'Profile 2'",
                             "why": "opens the YouTube sign-in page in Chrome and waits until you have signed in"}]
    plain = api._result_words("account_sign_in", checked(False, "not_logged_in", profile=None, service="soundcloud",
                                                         browser="firefox"))
    assert plain["next"][0]["run"] == "login sign-in soundcloud --browser firefox"


def test_an_unreadable_login_says_what_only_the_person_can_do(root):
    api, _ = make_api(root)
    chrome = api._result_words("setup_account", checked(False, "cookies_unreadable"))
    assert (chrome["outcome"], chrome["reason"], [s["id"] for s in chrome["person_steps"]]) == (
        "needs_person", "keychain", ["step:keychain"])
    assert chrome["person_steps"][0]["then"] is None and "Chrome Safe Storage" in chrome["person_steps"][0]["say"]
    safari = api._result_words("setup_account", checked(False, "cookies_unreadable", browser="safari"))
    assert (safari["outcome"], safari["reason"], [s["id"] for s in safari["person_steps"]]) == (
        "needs_person", "full_disk_access", ["step:full_disk_access"])
    assert safari["next"] == [{"run": "open privacy-settings", "why": words.PRIVACY_WHY}]


@pytest.mark.parametrize("result", (checked(False, "cookies_unreadable", browser="firefox"),
                                    checked(False, "search_failed"), checked(False, "no_stream")))
def test_any_other_unsaved_check_is_failed(root, result):
    api, _ = make_api(root)
    said = api._result_words("setup_account", result)
    assert (said["outcome"], said["reason"]) == ("failed", "failed") and said["message"] == "the check's own words"
