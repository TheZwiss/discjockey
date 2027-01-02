import dataclasses
import json
import subprocess
import sys
from pathlib import Path

import pytest

from discjockey import events
from discjockey.cli import follow
from discjockey.hub import jobs, shapes, views
from discjockey.models import Action, SourceTrack

FIXTURES = Path(__file__).parent / "fixtures"
TRACK = SourceTrack("t1", "Gimme Gimme", ("Vatoz Locoz", "Other"), "Album", "https://i/x.jpg", 156000, "DE1")
ACTION = Action("acquire", "t1", "Hard_Bounce", TRACK, (0, 3), dest_dir="Library/Hard_Bounce", reason="new")
RESULT = events.Result("new_lossless", "Hard_Bounce", "Vatoz Locoz", "Gimme Gimme", "t1", "",
                       "lossless", "qobuz", None, "Library/Hard_Bounce/x.aiff", None)
SAMPLES = [
    events.RunStarted(3),
    events.ActionStarted(1, 3, ACTION),
    events.StepChanged("t1", "download"),
    events.Progress("t1", "download", 19.8e6, 31.0e6, "bytes"),
    events.Waiting("between", "Protection pause between Qobuz downloads", 34.0, 41.5),
    events.SourceChosen("t1", "qobuz", "isrc", "Gimme Gimme", 156.0),
    events.Checked("t1", 156.1, 156.0, "flac", True),
    events.AccountUsage("qobuz", 42, 80),
    events.ActionFinished(ACTION, RESULT),
    events.RunFinished(0, "/x/reports/2026-10-20_120000.md"),
    events.Message("info", "Reading your playlists..."),
    events.ReadingPlaylist(2, 7, "Powertrance"),
    events.MovesProgress(4, 2, 9, 5, 12, "skipped"),
    events.BatchProgress(7, 1, 3, "t1", "Vatoz Locoz - Gimme Gimme", "Upgrading", "1 of 3 upgraded"),
    events.ImportProgress("tags", 120, 4000, 2, "Reading tags · 120 of 4,000", 0.03),
    jobs.JobStarted("job:00000007", "sync", None),
    jobs.JobFinished("job:00000007", "sync", True, None, "", {"exit_code": 0}),
    jobs.ConsoleBusy(True, "job:00000007", "sync", "4 of 60", "Sync running in the Terminal · 4 of 60", "In the Terminal",
                     "Sync running in the Terminal · 4 of 60."),
    jobs.BlocksChanged(jobs.blocks_of("sync", None, True, False)),
    jobs.FileDropped("Get Naughty (Extended Mix).wav", "/Users/you/Downloads/Get Naughty (Extended Mix).wav", True, ""),
    jobs.SignInPhase("youtube", "waiting", "chrome", "Chrome", "Waiting for your sign-in in Chrome…",
                     "Use the window that just opened to sign in. Discjockey keeps watching for 10 minutes.",
                     {"kind": "none", "browser": "chrome", "browser_name": "Chrome", "searched": ["Chrome"]}),
    jobs.AppUpdate("available", "1.0.0", "1.1.0", "https://github.com/TheZwiss/discjockey/releases/tag/v1.1.0",
                   "1.1 is available", "Discjockey 1.1 is available", None),
    jobs.DrivesChanged(1),
]


def test_every_event_type_has_a_sample():
    assert {type(e) for e in SAMPLES} == set(jobs.EVENT_TYPES)


@pytest.mark.parametrize("event", SAMPLES, ids=lambda e: type(e).__name__)
def test_every_event_type_serialises_to_json(event):
    data = json.loads(jobs.event_json(event))
    assert data["type"] == type(event).__name__
    assert set(data) == {"type"} | {f.name for f in dataclasses.fields(event)}


def test_nested_records_become_plain_json():
    data = json.loads(jobs.event_json(events.ActionStarted(1, 3, ACTION)))
    assert data["action"]["track"]["artists"] == ["Vatoz Locoz", "Other"]
    assert data["action"]["order"] == [0, 3] and data["action"]["dest_dir"] == "Library/Hard_Bounce"
    finished = json.loads(jobs.event_json(events.ActionFinished(ACTION, RESULT)))
    assert finished["result"]["section"] == "new_lossless" and finished["result"]["error_kind"] is None


def test_a_song_s_events_carry_their_words():
    started = events.ActionStarted(1, 3, ACTION)
    assert started.name == "Vatoz Locoz, Other – Gimme Gimme"
    assert started.steps == ("Search", "Download", "Check", "Convert", "Analyse")
    assert (started.text, started.after_text) == ("Searching", "after that 2 more")
    assert events.ActionFinished(ACTION, RESULT).steps == started.steps
    assert json.loads(jobs.event_json(started))["steps"] == list(started.steps)


def test_a_finished_song_carries_its_badge_and_a_followed_job_gets_the_same_one():
    finished = events.ActionFinished(ACTION, RESULT)
    assert finished.badge == views.result_badge(dataclasses.asdict(RESULT))
    assert shapes.validate(finished.badge, "ResultBadge") == []
    line = json.loads(jobs.event_json(finished))
    assert line["badge"] == finished.badge and "badge" not in line["result"]  # a report stores the result alone
    assert follow.revive(line) == finished
    del line["badge"]  # a log written before the field
    assert follow.revive(line).badge == finished.badge


def test_the_events_import_alone_and_load_the_views_only_for_the_events_that_need_their_rules():
    """`views` takes most of a second and most of the engine: neither `events` nor `execute` may load it at import, and
    a fresh process must be able to make the events that do (an import circle would show here)."""
    code = """
import sys
from discjockey import events, execute
from discjockey.models import Action, SourceTrack
assert "discjockey.hub.views" not in sys.modules
action = Action("acquire", "t1", "A", SourceTrack("t1", "T", ("X",), "", None, 0, None), (0, 0))
print(events.ActionStarted(1, 1, action, downloads_left=1).left_text)
print(events.ActionFinished(action, events.Result("missing", "A", "X", "T", "t1")).badge["text"])
print(events.RunFinished(0, "/r.md").title_text)
"""
    done = subprocess.run([sys.executable, "-c", code], cwd=FIXTURES.parents[1], capture_output=True, text=True)
    assert (done.returncode, done.stdout) == (0, "~5 min left\nNOT FOUND\nSync finished\n"), done.stderr


def test_a_run_s_last_event_says_how_it_ended():
    assert events.RunFinished(0, "/r.md").title_text == "Sync finished"
    assert events.RunFinished(1, "/r.md", crashed=True).title_text == "Sync didn't finish"
    alone = events.RunFinished(130, "/r.md", "auto_upgrade_only")
    assert alone.title_text == "Auto-upgrade stopped"
    line = json.loads(jobs.event_json(alone))
    assert (line["kind"], line["crashed"], line["title_text"]) == ("auto_upgrade_only", False, "Auto-upgrade stopped")
    assert follow.revive(line) == alone
    del line["kind"], line["crashed"], line["title_text"]  # a log written before them still reads
    assert follow.revive(line).exit_code == 130
    defs = json.loads((FIXTURES / "hub_events.schema.json").read_text(encoding="utf-8"))["$defs"]
    assert defs["RunFinished"]["required"] == ["type", "exit_code", "report_path"]


def test_a_step_carries_its_words():
    step = events.StepChanged("t1", "convert")
    assert (step.text, step.number) == ("Converting", 4)
    assert json.loads(jobs.event_json(step)) == {"type": "StepChanged", "track_id": "t1", "step": "convert",
                                                 "text": "Converting", "number": 4}


def test_a_download_s_events_carry_their_words():
    chosen = events.SourceChosen("t1", "youtube_music", "fallback", "Gimme Gimme", 156.0)
    assert (chosen.source_name, chosen.from_text) == ("YouTube Music", "YouTube Music · found by name")
    assert events.Checked("t1", 156.1, 268.0, "flac", False).text == "Length differs (2:36, playlist 4:28)"
    assert events.Checked("t1", 156.1, 0.0, "flac", False).text is None  # the playlist says no length
    assert events.AccountUsage("youtube", 3, 30).text == "YouTube Premium 3 of 30 today"
    assert json.loads(jobs.event_json(chosen))["from_text"] == chosen.from_text


def test_a_followed_job_says_the_same_place_in_the_run():
    started = events.ActionStarted(4, 6, ACTION, downloads_left=3)
    finished = events.ActionFinished(ACTION, RESULT, share=4 / 6)
    assert (started.position_text, started.share, started.left_text) == ("4 of 6", 0.5, "~5 min left")
    for event in (started, finished):
        line = json.loads(jobs.event_json(event))
        assert follow.revive(line) == event
    del line["share"]  # a log written before the field: nobody counts the run again
    assert follow.revive(line).share is None
    older = json.loads(jobs.event_json(started))
    del older["downloads_left"], older["left_text"]  # a log written before them says no time
    assert (follow.revive(older).downloads_left, follow.revive(older).left_text) == (0, None)


def test_a_log_written_before_a_song_s_words_still_reads():
    defs = json.loads((FIXTURES / "hub_events.schema.json").read_text(encoding="utf-8"))["$defs"]
    assert defs["ActionStarted"]["required"] == ["type", "index", "total", "action"]
    assert defs["ActionFinished"]["required"] == ["type", "action", "result"]
    assert defs["StepChanged"]["required"] == ["type", "track_id", "step"]
    assert defs["SourceChosen"]["required"] == ["type", "track_id", "source", "query_kind", "title", "duration_s"]
    assert defs["Checked"]["required"] == ["type", "track_id", "file_duration_s", "track_duration_s", "codec", "ok"]
    assert defs["AccountUsage"]["required"] == ["type", "service", "used", "allowance"]


def test_json_is_safe_inside_javascript():
    text = jobs.event_json(events.Message("info", "BΞNZ0 –   </script>"))
    assert text.isascii() and "</" not in text
    assert json.loads(text)["text"] == "BΞNZ0 –   </script>"


def test_the_blocks_of_the_event_are_the_blocks_shape():
    for args in (("sync", None, True, False), (None, {"kind": "tidy", "via": "terminal"}, False, True), (None, None, False, False)):
        assert shapes.validate(jobs.blocks_of(*args), "Blocks") == []
