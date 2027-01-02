"""Records what the hub window receives during a sync (the JSON passed to `dj.onEvent`), for the window's tests.

    uv run python scripts/record_hub_events.py      # writes tests/fixtures/hub_events_*.jsonl, run_facts.json, the schema

The run uses the real engine and the real hub (HubApi, jobs, run.prepare/execute, Acquirer, make_ready with ffmpeg,
the real SharedPacer with its countdowns) in a throw-away folder. Only the outside world is faked: Spotify answers from a
list, Qobuz and YouTube "download" files made here with ffmpeg, and the pauses don't really wait. No network.
Needs ffmpeg. Three recordings: a whole sync, one stopped by "Stop safely" during the third action (both real runs), and
a sync that ends with an Auto-upgrade, made from a list of events (`upgrading_events`).

`run_facts.json` says what a run has after each line of the three, by the engine's `ProgressReducer`: both reducers of a
run, Python's and the window's, are tested against it (`run_facts` has the rule).

Any ffmpeg version records the same events (only the report's file name has the time in it): what an encoder happens to
write never reaches a number in them (`SENT_BYTES`, `STREAM_SAMPLES`).
"""
from __future__ import annotations

import dataclasses
import functools
import itertools
import json
import math
import os
import random
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import types
import typing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))

from mutagen.flac import FLAC  # noqa: E402

from discjockey import events as ev, execute, run, words  # noqa: E402
from discjockey.sources import spotify  # noqa: E402
from discjockey.sources.base import LoginState  # noqa: E402
from discjockey.hub import ids, jobs, registry  # noqa: E402
from discjockey.hub.api import HubApi, Services  # noqa: E402
from discjockey.hub.registry import ProgressReducer  # noqa: E402
from discjockey.library import Paths, empty_state, save_state  # noqa: E402
from discjockey.models import Action, Candidate, FetchedPlaylist, PlaylistInfo, SourceTrack  # noqa: E402
from discjockey.pacing import SharedPacer  # noqa: E402
from discjockey.planner import ENTRY_KEYS  # noqa: E402
from discjockey.settings import Settings, save_settings  # noqa: E402
from pace_helpers import FakeClock  # noqa: E402

FIXTURES = Path(__file__).resolve().parents[1] / "tests" / "fixtures"
SHOWN_ROOT = "/Users/you/Music/Discjockey"
# a recorded run's report, named after its fake day and not the wall clock, so a new recording changes nothing else
REPORT_NAME = "2026-10-16_214700"
ID1, ID2 = "0DiscjockeyExampleList", "3DiscjockeyExampleList"
SECONDS = 12  # every track is this long (31 for the one with a weekly check: alignment needs 30 s)
# What the fake services send, in bytes: each file is padded to its size, so the download's numbers and the stream's
# bitrate don't follow the encoder (its version decides how much it writes)
SENT_BYTES = {"112233": 1_400_000, "445566": 3_500_000, "nZ3pT0rB3n1": 400_000}
# The AAC stream ends on a whole frame (1024 samples) and its edit list counts in samples, so every ffmpeg converts the
# same number of them: versions differ in whether they cut a last frame's padding off
STREAM_SAMPLES = math.ceil(SECONDS * 44100 / 1024) * 1024
UPGRADING = "hub_events_upgrading.jsonl"
SYNC_RECORDINGS = ("hub_events_sync.jsonl", "hub_events_stopped.jsonl", UPGRADING)  # the ones `run_facts.json` is of
RUN_FACTS = ("done", "total", "item", "step_text", "from_text", "position_text", "left_text", "message")


def t(tid, artist, title, seconds=SECONDS, isrc=None):
    return SourceTrack(tid, title, (artist,), "Album", None, seconds * 1000, isrc)


GIMME = t("4uLU6hMCjMI75M1A2tKUQC", "Vatoz Locoz", "Gimme Gimme", isrc="DECE72605755")
WEEKEND = t("0VjIjW4GlUZAMYd2vXMi3b", "DJ TALLBOY", "THE WEEKEND")
NAUGHTY = t("7ouMYWpwJ422jRcDASZB7P", "Armin Hermann", "Get Naughty", 31, isrc="DEXX12600001")
GONE = t("1301WleyT98MSxVHPZCA6M", "Some Artist", "Gone Track")
NONSTOP = t("3n3Ppam7vgaVa1iaRUc9Lp", "torbentorben", "non stop")
AEIOU = t("2takcwOaAZWiXQijPHIx7B", "Pegassi", "AEIOU")
PLAYLISTS = {ID1: [GIMME, WEEKEND, NAUGHTY, GONE], ID2: [NONSTOP, AEIOU]}
NO_INTERNET = "Cannot connect to host www.qobuz.com:443 ssl:default [nodename nor servname provided, or not known]"


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", *args], check=True)


def noise(path: Path, seconds: int, seed: int, codec: list[str]) -> Path:
    ffmpeg("-f", "lavfi", "-i", f"anoisesrc=d={seconds}:c=pink:r=44100:a=0.3:seed={seed}", "-ac", "2", *codec,
           str(path))
    return path


class FakeQobuz:
    check = None

    def __init__(self, files):
        self.files = files  # Qobuz track id -> a FLAC made here

    def search(self, query, limit=10):
        if "Pegassi" in query or "AEIOU" in query:
            raise RuntimeError(NO_INTERNET)
        hits = {"DECE72605755": Candidate("qobuz", "112233", "Gimme Gimme", "Vatoz Locoz Various", SECONDS,
                                          isrc="DECE72605755"),
                "DEXX12600001": Candidate("qobuz", "445566", "Get Naughty", "Armin Hermann Various", 31,
                                          isrc="DEXX12600001")}
        return [hits[query]] if query in hits else []

    def download(self, cand, workdir, progress=None):
        return _deliver(self.files[cand.id], workdir / f"qobuz_{cand.id}.flac", progress)

    def close(self):
        pass


class FakeFallback:
    def __init__(self, files, **kw):
        self.files = files

    def search(self, track, sources=None):
        if track.id == NONSTOP.id and sources is None:
            return [Candidate("youtube_music", "nZ3pT0rB3n1", "non stop", "torbentorben - Topic", SECONDS,
                              url="https://music.youtube.com/watch?v=nZ3pT0rB3n1")], []
        return [], []

    def free_downloads(self, cands):
        return []

    def stream_kbps(self, source, source_id):
        return 131

    def download(self, cand, workdir, progress=None, section=None):
        return _deliver(self.files[cand.id], workdir / f"{cand.source}_{cand.id}.m4a", progress)


def _deliver(src: Path, dst: Path, progress) -> Path:
    """Copies a file in four parts with a short wait between them, so the progress events look like a download."""
    data = src.read_bytes()
    with open(dst, "wb") as f:
        for i in range(1, 5):
            f.write(data[(i - 1) * len(data) // 4: i * len(data) // 4])
            if progress:
                progress(f.tell(), len(data))
            time.sleep(0.27)
    return dst


def entry(track, folder, path, status, **kw):
    e = dict.fromkeys(ENTRY_KEYS)
    e.update(aliases=[], isrc=track.isrc, artist=track.first_artist, title=track.title,
             duration_ms=track.duration_ms, folder=folder, path=path, status=status, rejected_sources=[],
             in_playlists=True, added="2026-10-13T22:15:00", last_attempt="2026-10-13",
             last_upgrade_check="2026-10-01", upgrade=None, **kw)
    return e


def build(root: Path, audio: Path) -> Paths:
    paths = Paths(root, support=root.parent / "support")
    paths.data.mkdir(parents=True)
    paths.playlists_file.write_text(f"Hard_Bounce = https://open.spotify.com/playlist/{ID1}\n"
                                    f"Powertrance = https://open.spotify.com/playlist/{ID2}\n")
    weekend = "Library/Bouncy/DJ TALLBOY - THE WEEKEND.aiff"
    naughty = "Library/Hard_Bounce/not_lossless/Armin Hermann - Get Naughty.aiff"
    for rel, src in ((weekend, audio / "weekend.aiff"), (naughty, audio / "naughty_lossy.aiff")):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, root / rel)
    state = empty_state()
    state["tracks"][WEEKEND.id] = entry(WEEKEND, "Bouncy", weekend, "lossless", source="qobuz", source_id="998877",
                                        source_format="flac")
    state["tracks"][NAUGHTY.id] = entry(NAUGHTY, "Hard_Bounce", naughty, "not_lossless", source="youtube",
                                        source_id="aBcDeFgHiJk", source_format="aac", cutoff_hz=16000)
    state["qobuz_usage"]["days"] = {"2026-10-15": 60}
    save_state(paths, state)
    # Auto-upgrade (issue 33 stage C) would put the upgrade this sync finds in place at its end and add the batch's
    # events; these recordings are the sync's downloads, so the switch is off (the phase has its own scenarios)
    save_settings(paths.settings_file, Settings(auto_upgrade=False))
    return paths


def pad(path: Path, size: int) -> None:
    """Makes a FLAC or M4A file exactly `size` bytes long, its audio as it was: a longer FLAC padding block, or a `free`
    box at the end of the M4A."""
    if path.suffix == ".flac":
        FLAC(path).save(padding=lambda info: 0)
    spare = size - path.stat().st_size
    if spare < 8:
        raise ValueError(f"{path.name} is {path.stat().st_size:,} bytes, too long to pad to {size:,}: raise SENT_BYTES")
    if path.suffix == ".flac":
        FLAC(path).save(padding=lambda info: spare)
    else:
        with open(path, "ab") as f:
            f.write(struct.pack(">I4s", spare, b"free") + bytes(spare - 8))


def make_audio(folder: Path) -> dict[str, Path]:
    folder.mkdir()
    flac = ["-c:a", "flac"]
    aac = ["-af", "lowpass=f=16000", "-c:a", "aac", "-b:a", "128k"]
    stream = ["-af", f"lowpass=f=19800,atrim=end_sample={STREAM_SAMPLES}", "-c:a", "aac", "-b:a", "256k",
              "-movie_timescale", "44100"]
    files = {"112233": noise(folder / "gimme.flac", SECONDS, 1, flac),
             "445566": noise(folder / "naughty.flac", 31, 2, flac),
             "nZ3pT0rB3n1": noise(folder / "nonstop.m4a", SECONDS + 1, 3, stream)}  # a second more than `atrim` keeps
    for sent_id, path in files.items():
        pad(path, SENT_BYTES[sent_id])
    noise(folder / "weekend.aiff", SECONDS, 4, ["-c:a", "pcm_s16be"])
    lossy = noise(folder / "naughty.m4a", 31, 2, aac)
    ffmpeg("-i", str(lossy), "-c:a", "pcm_s16be", str(folder / "naughty_lossy.aiff"))
    return files


class Recorder:
    def __init__(self, root: Path, stop_at: int | None, api_ref: list):
        self.lines: list[str] = []
        self.root, self.stop_at, self.api_ref = str(root), stop_at, api_ref

    def emit(self, event):
        # the window's alone and in no job's file: the fake replays these streams as a job's and works its own out
        if isinstance(event, jobs.BlocksChanged):
            return
        line = jobs.event_json(event).replace(json.dumps(self.root)[1:-1], SHOWN_ROOT)
        self.lines.append(re.sub(r"reports/\d{4}-\d\d-\d\d_\d{6}", f"reports/{REPORT_NAME}", line))
        if self.stop_at and isinstance(event, ev.ActionStarted) and event.index == self.stop_at:
            self.api_ref[0].stop()  # "Stop safely" pressed while the third action starts


def record(work: Path, stop_at: int | None = None) -> list[str]:
    audio = make_audio(work / "audio")
    paths = build(work / "Music", work / "audio")
    restore = []

    def patch(obj, name, value):
        restore.append((obj, name, getattr(obj, name)))
        setattr(obj, name, value)

    def fetch(session, line):
        return FetchedPlaylist(line, list(PLAYLISTS[line.playlist_id]), [])

    numbers = itertools.count(1)
    patch(registry, "new_job_id", lambda: ids.fmt("job", f"{next(numbers):08x}"))  # the same ids at every recording
    # a download's time left follows its rate: a second passes between any two samples, at every recording
    samples = itertools.count()
    patch(execute, "Tracker", functools.partial(ev.Tracker, clock=lambda: float(next(samples))))
    patch(spotify, "load_session", lambda p: spotify.Session("cid", p.spotify_token, {}))
    patch(spotify, "login_state", lambda p: LoginState("ok"))
    patch(spotify, "fetch_playlist", fetch)
    patch(spotify, "current_user", lambda s: ("you", "You"))
    patch(spotify, "playlist_info", lambda s, pid, me: PlaylistInfo(
        "spotify", pid, "Playlist", "you", "You", False, None, len(PLAYLISTS[pid]), True, True))
    patch(run.QobuzSource, "open", classmethod(lambda cls, p: FakeQobuz(audio)))
    patch(run, "FallbackSource", lambda **kw: FakeFallback(audio, **kw))
    try:
        api_ref: list = []
        rec = Recorder(paths.root, stop_at, api_ref)
        # the real pacing on a clock that only moves when it waits (a sleep of a millisecond on the real clock would wait the
        # gaps for real), with the last Qobuz request a second ago so the first search waits as the old per-run pacer did
        clock = FakeClock(time.time())
        paths.support.mkdir(parents=True, exist_ok=True)
        paths.support.joinpath("pace.json").write_text(json.dumps({"v": 1, "services": {"qobuz": {
            "last_request_at": clock.time() - 1, "last_download_end_at": None, "in_flight": None,
            "since_break": 0, "next_break": 12}}}), encoding="utf-8")
        api = HubApi(paths.support, rec, Services(
            now=lambda: __import__("datetime").datetime(2026, 10, 16, 21, 47),
            pacer=lambda support, emit, token: SharedPacer(support, emit, token, sleep=clock.sleep, clock=clock.time,
                                                           rng=random.Random(7))))
        api._attach(paths)
        api_ref.append(api)
        _wait(api, api.refresh())
        preview = api.sync_preview()
        _wait(api, api.start_sync(preview["plan_id"], [a["id"] for g in preview["groups"] for a in g["actions"]]))
        return rec.lines
    finally:
        for obj, name, value in reversed(restore):
            setattr(obj, name, value)


def _wait(api, answer):
    assert answer["ok"], answer
    while api._jobs.refresh_running() or api._jobs.running():
        time.sleep(0.02)


# --- a sync that ends with an Auto-upgrade, from a list of events ---

def upgrading_events() -> list[object]:
    """A sync of one song that ends with an Auto-upgrade of three, as a real run sends it (`jobs.sync_work`,
    `run.execute`, `auto_upgrade.run_phase`, `batches.run`): the engine's own events, their words its own. The song's
    waits and download progress are left out (they change no fact of the run). No run, no file, no ffmpeg."""
    job = ids.fmt("job", "00000001")
    report = f"{SHOWN_ROOT}/.discjockey/reports/{REPORT_NAME}.md"
    action = Action("acquire", GIMME.id, "Hard_Bounce", GIMME, (0, 0), reason="new")
    result = ev.Result("new_lossless", action.folder, GIMME.first_artist, GIMME.title, GIMME.id,
                       "Qobuz FLAC · verified lossless", status="lossless", source="qobuz",
                       path=f"Library/{action.folder}/{GIMME.first_artist} - {GIMME.title}.aiff")
    upgrades = (WEEKEND, NAUGHTY, NONSTOP)

    def batch(done: int) -> ev.BatchProgress:
        """Before the item after the `done` ones, or after the last one."""
        track = upgrades[done] if done < len(upgrades) else None
        name = track and words.song_name({"artist": track.first_artist, "title": track.title})
        return ev.BatchProgress(1, done, len(upgrades), track and track.id, name,
                                *words.batch_progress({"same_track"}, done, len(upgrades)))

    return [
        jobs.JobStarted(job, "sync", None),
        ev.Message("info", f"{words.READING}..."),
        ev.ReadingPlaylist(1, 1, action.folder),
        ev.AccountUsage("qobuz", 0, 80),
        ev.RunStarted(1, (ev.PlannedAction(action.kind, GIMME.id, GIMME.title, GIMME.first_artist),)),
        ev.ActionStarted(1, 1, action, downloads_left=1),
        ev.StepChanged(GIMME.id, "search"),
        ev.SourceChosen(GIMME.id, "qobuz", "isrc", GIMME.title, SECONDS),
        ev.StepChanged(GIMME.id, "download"),
        ev.AccountUsage("qobuz", 1, 80),
        ev.StepChanged(GIMME.id, "check"),
        ev.Checked(GIMME.id, float(SECONDS), float(SECONDS), "flac", True),
        ev.StepChanged(GIMME.id, "convert"),
        ev.StepChanged(GIMME.id, "analyse"),
        ev.ActionFinished(action, result, share=words.done_share(1, 1)),
        ev.Message("info", words.upgrading_line(len(upgrades))),
        *(batch(done) for done in range(len(upgrades) + 1)),
        ev.RunFinished(0, report),
        jobs.JobFinished(job, "sync", True, None, "",
                         {"exit_code": 0, "report": report, "actions": 1, "new_since_plan": []}),
    ]


def upgrading_lines() -> list[str]:
    return [jobs.event_json(event) for event in upgrading_events()]


# --- the facts a run has, line by line ---

class _NoFiles:
    """The `JobFiles` of a reducer that only reduces: its fields are read from it."""

    def update(self, **fields) -> None:
        pass


def event_of(line: dict) -> object:
    """A recorded line as the event the reducer reads: its class, and the fields as the line holds them. Nothing is
    computed again (no constructor runs), so a changed line changes the facts."""
    event = object.__new__({cls.__name__: cls for cls in jobs.EVENT_TYPES}[line["type"]])
    for name, value in line.items():
        if name != "type":
            object.__setattr__(event, name, value)
    return event


def facts_of(progress: dict) -> dict:
    """The run's facts in `progress`: `RUN_FACTS`, about its songs. While the playlists are read `progress` counts
    playlists and names one, and a run has no song yet: `done`, `total` and `item` are unknown."""
    facts = {name: progress[name] for name in RUN_FACTS}
    if progress["step"] == words.READING_STEP:
        facts.update(done=None, total=None, item=None)
    return facts


def run_facts(lines: list[str]) -> dict:
    """What a sync's run has after each line of a recording, as `run_facts.json` holds it for each of `SYNC_RECORDINGS`:
    `{"first_line", "last_line", "changes"}`. Lines count from 1. `first_line` is the sync's `JobStarted` (the playlists
    read before it is no run), `last_line` the line before `RunFinished` (after it nothing is in work). At `first_line`
    every fact is null. `changes` has an entry for each line that changes a fact: `line`, and every fact of `RUN_FACTS`
    as it stands after it, so that after line n the facts are those of the newest entry up to n.

    The facts are those of `progress` (`ProgressReducer`), by its names (`facts_of`): `done` of `total` songs finished (in
    the Auto-upgrade at the end, of the batch), `item` the song in work, `step_text` what is done with it, `from_text`
    where it comes from, `position_text` and `left_text` where the run is and how long it still takes, `message` the one
    thing the run said last that still stands. A fact that is not known is null."""
    reducer = ProgressReducer(_NoFiles())
    facts = facts_of(reducer.fields)
    first = last = None
    changes = []
    for number, text in enumerate(lines, 1):
        line = json.loads(text)
        if first is None:
            first = number if (line["type"], line.get("kind")) == ("JobStarted", "sync") else None
            continue
        if line["type"] == "RunFinished":
            break
        reducer(event_of(line))
        last = number
        if (now := facts_of(reducer.fields)) != facts:
            facts = now
            changes.append({"line": number, **facts})
    return {"first_line": first, "last_line": last, "changes": changes}


def facts_text(runs: dict[str, dict]) -> str:
    """`run_facts.json`: one change a line, so that a difference reads as one."""
    def one(name: str, run: dict) -> str:
        changes = ",\n".join(f"    {json.dumps(change, ensure_ascii=False)}" for change in run["changes"])
        return (f'  {json.dumps(name)}: {{"first_line": {run["first_line"]}, "last_line": {run["last_line"]}, '
                f'"changes": [\n{changes}\n  ]}}')
    return "{\n" + ",\n".join(one(name, run) for name, run in runs.items()) + "\n}\n"


# --- the JSON schema of every event (the window's tests check the fields against it) ---

def _schema_of(tp, defs: dict) -> dict:
    origin = typing.get_origin(tp)
    if origin in (typing.Union, types.UnionType):
        options = [_schema_of(a, defs) for a in typing.get_args(tp) if a is not type(None)]
        null = type(None) in typing.get_args(tp)
        if len(options) == 1 and "type" in options[0] and null:
            return {**options[0], "type": [options[0]["type"], "null"]}
        return {"anyOf": options + ([{"type": "null"}] if null else [])}
    if origin is typing.Literal:
        values = list(typing.get_args(tp))
        return {"type": {str: "string", int: "integer"}[type(values[0])], "enum": values}
    if origin is tuple:
        args = typing.get_args(tp)
        item = args[0] if args else str
        return {"type": "array", "items": _schema_of(item, defs)}
    if dataclasses.is_dataclass(tp):
        if tp.__name__ not in defs:
            defs[tp.__name__] = {}
            defs[tp.__name__] = _object(tp, defs)
        return {"$ref": f"#/$defs/{tp.__name__}"}
    simple = {int: "integer", float: "number", str: "string", bool: "boolean", dict: "object"}
    return {"type": simple[tp]}


def _object(cls, defs: dict, event: bool = False) -> dict:
    hints = typing.get_type_hints(cls)
    fields = dataclasses.fields(cls)
    props = {f.name: _schema_of(hints[f.name], defs) for f in fields}
    if event:
        props = {"type": {"const": cls.__name__}, **props}
    absent = {f.name for f in fields if f.metadata.get("may_be_absent")}  # a field a log written before it lacks
    return {"type": "object", "properties": props, "required": [name for name in props if name not in absent],
            "additionalProperties": False}


def event_schema() -> dict:
    defs: dict = {}
    variants = {cls.__name__: _object(cls, defs, event=True) for cls in jobs.EVENT_TYPES}
    return {"$schema": "https://json-schema.org/draft/2020-12/schema", "title": "Discjockey hub events",
            "description": "What window.dj.onEvent(event) receives. Made by scripts/record_hub_events.py.",
            "oneOf": [{"$ref": f"#/$defs/{name}"} for name in variants], "$defs": {**variants, **defs}}


def _write_recording(name: str, lines: list[str]) -> None:
    (FIXTURES / name).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{name}: {len(lines)} events")


def main() -> int:
    if shutil.which("ffmpeg") is None:
        print("This needs ffmpeg.")
        return 2
    FIXTURES.mkdir(parents=True, exist_ok=True)
    for name, stop_at in (("hub_events_sync.jsonl", None), ("hub_events_stopped.jsonl", 3)):
        with tempfile.TemporaryDirectory() as tmp:
            # never the maintainer's own: an empty rekordbox folder, and the support folder `build` makes
            (Path(tmp) / "rekordbox").mkdir()
            os.environ.update(DISCJOCKEY_REKORDBOX=str(Path(tmp) / "rekordbox"), DISCJOCKEY_SUPPORT=str(Path(tmp) / "support"))
            lines = record(Path(tmp), stop_at)
        _write_recording(name, lines)
    _write_recording(UPGRADING, upgrading_lines())
    runs = {name: run_facts((FIXTURES / name).read_text(encoding="utf-8").splitlines()) for name in SYNC_RECORDINGS}
    (FIXTURES / "run_facts.json").write_text(facts_text(runs), encoding="utf-8")
    print("run_facts.json written")
    (FIXTURES / "hub_events.schema.json").write_text(json.dumps(event_schema(), indent=2) + "\n", encoding="utf-8")
    print("hub_events.schema.json written")
    return 0


if __name__ == "__main__":
    sys.exit(main())
