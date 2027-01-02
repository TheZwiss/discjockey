"""The recorded event streams the window's tests replay, and the JSON schema of every event."""
import importlib.util
import json
from datetime import date
from pathlib import Path

import pytest
from audio_helpers import needs_ffmpeg

from discjockey import events as events_module, words
from discjockey.hub import jobs, views
from discjockey.hub.registry import ProgressReducer, Registry

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("record_hub_events", ROOT / "scripts" / "record_hub_events.py")
script = importlib.util.module_from_spec(spec)
spec.loader.exec_module(script)
FIXTURES = ROOT / "tests" / "fixtures"
SCHEMA = json.loads((FIXTURES / "hub_events.schema.json").read_text())
RUN_FACTS = json.loads((FIXTURES / "run_facts.json").read_text(encoding="utf-8"))


def lines(name):
    return [json.loads(line) for line in (FIXTURES / name).read_text().splitlines()]


def valid(value, schema, defs) -> bool:
    if "$ref" in schema:
        return valid(value, defs[schema["$ref"].split("/")[-1]], defs)
    if "const" in schema:
        return value == schema["const"]
    if "anyOf" in schema:
        return any(valid(value, s, defs) for s in schema["anyOf"])
    if "oneOf" in schema:
        return sum(valid(value, s, defs) for s in schema["oneOf"]) == 1
    kinds = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
    checks = {"null": value is None, "boolean": isinstance(value, bool), "string": isinstance(value, str),
              "integer": isinstance(value, int) and not isinstance(value, bool),
              "number": isinstance(value, (int, float)) and not isinstance(value, bool),
              "object": isinstance(value, dict), "array": isinstance(value, list)}
    if not any(checks[k] for k in kinds):
        return False
    if isinstance(value, dict) and "properties" in schema:
        props = schema["properties"]
        return set(schema["required"]) <= set(value) <= set(props) and all(valid(value[k], props[k], defs) for k in value)
    if isinstance(value, list) and "items" in schema:
        return all(valid(v, schema["items"], defs) for v in value)
    return True


def test_the_schema_is_up_to_date():
    assert script.event_schema() == SCHEMA  # a renamed field breaks this (rerun the script and update the UI)


@pytest.mark.parametrize("name", [*script.SYNC_RECORDINGS, "hub_events_moves.jsonl", "hub_events_import.jsonl"])
def test_every_recorded_event_fits_the_schema(name):
    for event in lines(name):
        assert valid(event, SCHEMA, SCHEMA["$defs"]), event


def test_the_full_sync_shows_every_kind_of_moment():
    events = lines("hub_events_sync.jsonl")
    types = {e["type"] for e in events}
    assert types >= {"JobStarted", "JobFinished", "RunStarted", "ActionStarted", "StepChanged", "Progress", "Waiting",
                     "SourceChosen", "Checked", "AccountUsage", "ActionFinished", "RunFinished", "Message"}
    sections = [e["result"]["section"] for e in events if e["type"] == "ActionFinished"]
    assert sections == ["new_lossless", "missing", "new_not_lossless", "errors", "upgrade_ready"]
    errors = [e["result"] for e in events if e["type"] == "ActionFinished" and e["result"]["section"] == "errors"]
    assert errors[0]["error_kind"] == "network"
    assert {e["kind"] for e in events if e["type"] == "Waiting"} >= {"search", "between"}
    assert {e["unit"] for e in events if e["type"] == "Progress"} == {"bytes", "seconds"}
    assert "/tmp" not in (FIXTURES / "hub_events_sync.jsonl").read_text()


def test_the_moves_log_carries_the_jobs_numbers_and_the_registry_reduces_them(tmp_path):
    """A save of a folder rename and a file move: two batches, the job's total known from the first event, the job's done
    rising across both. The registry's reduce (`job show`) ends on the job's numbers, not the last batch's."""
    events = lines("hub_events_moves.jsonl")
    progress = [e for e in events if e["type"] == "MovesProgress"]
    assert [(e["batch_id"], e["job_done"], e["job_total"]) for e in progress] == [(1, 1, 2), (2, 2, 2)]
    assert all((e["done"], e["total"]) == (1, 1) for e in progress)  # each batch's own numbers stay beside them
    assert [e["outcome"] for e in progress] == ["moved", "moved"]  # and what happened to the move each one counts
    files = Registry(tmp_path / "support").create("save", "save playlists", {}, "window",
                                                  {"music": None, "support": "/s", "rekordbox": None, "sandbox": None})
    reducer = ProgressReducer(files)
    for e in progress:
        reducer(events_module.MovesProgress(**{k: v for k, v in e.items() if k != "type"}))
    assert (files.state()["progress"]["done"], files.state()["progress"]["total"]) == (2, 2)
    assert files.state()["progress"]["line"] == "2 of 2"


def test_the_import_log_says_each_phase_in_the_engines_words():
    """An import of three files (recorded from the importer on a test library, the paths gone): every ImportProgress carries
    its line and the bar's fill, which the window's fake says the same way (events.schema.test.ts)."""
    progress = [e for e in lines("hub_events_import.jsonl") if e["type"] == "ImportProgress"]
    assert [(e["phase"], e["done"], e["total"], e["text"], e["share"]) for e in progress] == [
        ("scan", 0, 0, "Looking for music files", None), ("tags", 0, 3, "Reading tags · 0 of 3", 0.0),
        ("tags", 3, 3, "Reading tags · 3 of 3", 1.0), ("sound", 0, 3, "Checking the sound · 0 of 3", 0.0),
        ("sound", 3, 3, "Checking the sound · 3 of 3", 1.0), ("link", 0, 0, "Linking to your playlists", None)]
    assert lines("hub_events_import.jsonl")[-1]["message"] == "Imported 3 files."


# What a later event makes untrue, as the contract says it: a kept type -> what ends it (a `Progress` also ends with a
# step other than its own)
UNTRUE_AFTER = {"StepChanged": {"ActionStarted"}, "Progress": {"ActionStarted", "SourceChosen"},
                "Waiting": {"ActionStarted", "StepChanged"}, "SourceChosen": {"ActionStarted"},
                "Checked": {"ActionStarted", "SourceChosen"},
                "Message": {"ReadingPlaylist", "ActionStarted", "ActionFinished"},
                "ReadingPlaylist": {"Message", "ActionStarted", "ActionFinished"}}


def still_standing(events):
    """The newest event of each type that no later event ended: what a snapshot after `events` must hold. A debug
    message is no part of it."""
    events = [e for e in events if (e["type"], e.get("level")) != ("Message", "debug")]
    newest = {e["type"]: i for i, e in enumerate(events)}
    return {kind: events[i] for kind, i in newest.items()
            if not any(later["type"] in UNTRUE_AFTER.get(kind, ())
                       or (kind, later["type"]) == ("Progress", "StepChanged") and later["step"] != events[i]["step"]
                       for later in events[i + 1:])}


@pytest.mark.parametrize("name", script.SYNC_RECORDINGS)
def test_after_every_recorded_line_the_snapshot_holds_only_what_still_stands(name):
    events = lines(name)
    last = {}
    for n, event in enumerate(events, 1):
        last = jobs.last_events(last, event)
        assert last == still_standing(events[:n]), n
        assert len({"Message", "ReadingPlaylist"} & set(last)) <= 1, n


def test_a_recorded_sync_starts_from_qobuzs_count_and_the_first_download_adds_one():
    used = [e["used"] for e in lines("hub_events_sync.jsonl") if e["type"] == "AccountUsage"]
    assert used[1] == used[0] + 1
    run = lines("hub_events_sync.jsonl")
    assert next(i for i, e in enumerate(run) if e["type"] == "AccountUsage") < next(
        i for i, e in enumerate(run) if e["type"] == "RunStarted")


@pytest.mark.parametrize("name", script.SYNC_RECORDINGS)
def test_every_recorded_finished_song_has_the_badge_of_its_result(name):
    finished = [e for e in lines(name) if e["type"] == "ActionFinished"]
    assert finished and all(e["badge"] == views.result_badge(e["result"]) for e in finished)


@pytest.mark.parametrize("name", script.SYNC_RECORDINGS)
def test_every_recorded_finished_song_counts_the_badges_up_to_it(name):
    finished = [e for e in lines(name) if e["type"] == "ActionFinished"]
    for n, event in enumerate(finished, 1):
        chips = [e["badge"]["chip"] for e in finished[:n]]
        assert event["counts"] == {"all": n, **{k: chips.count(k) for k in ("lossless", "lossy", "problems")}}


def test_the_stopped_sync_ends_with_130():
    events = lines("hub_events_stopped.jsonl")
    assert [e["exit_code"] for e in events if e["type"] == "RunFinished"] == [130]
    assert events[-1]["type"] == "JobFinished" and events[-1]["result"]["exit_code"] == 130


def test_the_upgrading_log_is_what_the_script_makes_of_its_list():
    assert (FIXTURES / script.UPGRADING).read_text(encoding="utf-8").splitlines() == script.upgrading_lines()


def test_the_run_facts_are_what_the_engines_reducer_makes_of_the_recordings():
    """The window's run store is tested against the same file: a change of the reducer, of a recording or of the file
    alone fails here (rerun the script and read what changed)."""
    made = {name: script.run_facts((FIXTURES / name).read_text(encoding="utf-8").splitlines())
            for name in script.SYNC_RECORDINGS}
    assert (FIXTURES / "run_facts.json").read_text(encoding="utf-8") == script.facts_text(made)


def test_the_run_facts_show_every_fact_known_and_unknown():
    changes = [change for run in RUN_FACTS.values() for change in run["changes"]]
    for fact in script.RUN_FACTS:
        assert {change[fact] is None for change in changes} == {True, False}, fact


def test_the_run_facts_count_songs_never_playlists():
    reading = [change for run in RUN_FACTS.values() for change in run["changes"]
               if str(change["message"]).startswith(words.READING + " · ")]
    assert reading
    for change in reading:
        assert change["item"] is None, change
    assert any(change["done"] is None and change["total"] is None for change in reading)


def collapse(events):
    out = []
    for e in events:
        key = (e["type"], e.get("result", {}).get("section"))
        if not out or out[-1] != key:
            out.append(key)
    return out


@needs_ffmpeg
def test_the_fixture_comes_from_the_current_code(tmp_path):
    fresh = [json.loads(line) for line in script.record(tmp_path)]
    assert collapse(fresh) == collapse(lines("hub_events_sync.jsonl"))
    # the run as it was stored: its rows hold no badge, and reading it gives each song the one its event had
    [report] = (tmp_path / "Music" / ".discjockey" / "reports").glob("*.json")
    stored = json.loads(report.read_text(encoding="utf-8"))
    assert all("badge" not in row for row in stored["results"])
    detail = views.run_detail(report.stem, stored, {"tracks": {}}, date(2026, 10, 16))
    rows = {row["track_id"]: row["badge"] for section in detail["sections"].values() for row in section}
    assert rows == {e["result"]["track_id"]: e["badge"] for e in fresh if e["type"] == "ActionFinished"}
