"""What the core tells its front ends (console now, hub window later), and how they ask it to stop.

The core never prints. It calls `emit(event)` with one of the records below; a front end decides how to show it.

An event that says something in words fills it itself: a field the emitter never passes (`_own`), set in
`__post_init__` from the event's own fields by a function of `words` (a finished song's badge and the minutes downloads
take by `hub.views`, the rules' home). So every emitter keeps its call, no event goes out without its words, and no
front end words it again. A log written before such a field still reads: the schema does not require it
(`may_be_absent`).
`__post_init__` runs on the thread that emits, a download's too, so it only words what it was given: no I/O, no lock.
Some fields an event cannot know from itself, so its emitter gives them: `Progress.left_text` (how long a download
still takes comes from its rate, which the `Tracker` measures where the bytes arrive, and one event holds only one
amount), `ActionStarted.downloads_left`, `ActionFinished.share` and `ActionFinished.counts_before` (how much is still to
do, how far the run is come and what its results so far were, which the `Executor` counts), `RunFinished.kind` and
`crashed` (what the run was and whether its report holds a crash note: whoever filed the report knows).
"""
from __future__ import annotations

import threading
import time
from dataclasses import InitVar, asdict, dataclass, field
from pathlib import Path
from typing import Callable, Literal

from .models import SYNC, Action

STEPS = ("search", "download", "check", "convert", "analyse", "compare")


def _own(default):
    """A field an event fills itself (module docstring)."""
    return field(init=False, default=default, metadata={"may_be_absent": True})


def _words():
    """`words`, for an event that fills its words. Imported at the call, not at the top: `words` imports `ops`, which
    imports this module. A process that emits has `words` loaded long before its first event, so this is a lookup."""
    from . import words
    return words


def _views():
    """`hub.views`, for an event that needs one of its rules (a finished song's badge, the minutes downloads take, how a
    run ended).
    Imported at the call like `words`: `views` imports most of the engine, which imports this module, and a process that
    only reads events needs none of it."""
    from .hub import views
    return views


class Cancelled(BaseException):
    """The user asked to stop. A BaseException so that `except Exception` handlers never swallow it."""


CTRL_C_REPEAT_S = 1.0  # uv forwards one Ctrl-C a second time: a second press sooner than this is ignored
STOP_CHECK_S = 0.5  # how often a stop file is looked for at most, and the longest step of a sleep


class CancelToken:
    """Set from any thread (Ctrl-C handler, hub button) or, with a stop file, from any process (`job stop` writes the
    file, design §6.4); checked by the core between and inside steps. `on_cancel` is called exactly once, the first time
    the token is cancelled (by `cancel()` or by the stop file being seen); an exception in it is swallowed."""

    def __init__(self, stop_file: Path | None = None, on_cancel: Callable[[], None] | None = None) -> None:
        self._event = threading.Event()
        self._stop_file = stop_file
        self._next_look = 0.0  # the monotonic time before which the file is not looked for again
        self._on_cancel = on_cancel
        self._told = False
        self._told_lock = threading.Lock()

    def _tell(self) -> None:
        if self._told or self._on_cancel is None:
            return
        with self._told_lock:
            if self._told or self._on_cancel is None:
                return
            self._told = True
        try:
            self._on_cancel()
        except Exception:  # noqa: BLE001  a callback never stops the stop
            pass

    def cancel(self) -> None:
        self._event.set()
        self._tell()

    @property
    def cancelled(self) -> bool:
        """The event is set or the stop file exists (one `stat` at most every 0.5 s; once seen, it stays)."""
        if self._event.is_set():
            self._tell()  # set by someone else (a sleep's wake-up): told at most once
            return True
        if self._stop_file is None:
            return False
        now = time.monotonic()
        if now < self._next_look:
            return False
        self._next_look = now + STOP_CHECK_S
        if self._stop_file.exists():
            self._event.set()
            self._tell()
            return True
        return False

    def check(self) -> None:
        if self.cancelled:
            raise Cancelled()

    def sleep(self, seconds: float) -> None:
        """Waits, but wakes up at once (raising Cancelled) when Stop is pressed, and within half a second of a stop file
        appearing: it waits in steps of at most 0.5 s and checks `cancelled` in each."""
        end = time.monotonic() + max(0.0, seconds)
        while True:
            left = end - time.monotonic()
            if left <= 0:
                break
            if self._event.wait(min(STOP_CHECK_S, left)):
                break
            if self.cancelled:
                break
        self.check()


@dataclass(frozen=True)
class Result:
    """The outcome of one action (or one report line). `section` is a report.SECTIONS key."""
    section: str
    folder: str
    artist: str
    title: str
    track_id: str | None = None
    note: str = ""
    status: str | None = None
    source: str | None = None
    cutoff_hz: int | None = None
    path: str | None = None
    error_kind: str | None = None  # errors: network | qobuz | other; not found: not_found
    found_status: str | None = None  # upgrade_ready: the found file's status (`status` stays the current file's)


@dataclass(frozen=True)
class PlannedAction:
    """One action of a run, in the order the run does them."""
    kind: str  # adopt_bought | acquire | upgrade
    track_id: str
    title: str
    artist: str
    image_url: str | None = None  # Spotify's cover, for the rows of the running list


@dataclass(frozen=True)
class RunStarted:
    total: int
    actions: tuple[PlannedAction, ...] = ()


@dataclass(frozen=True)
class ActionStarted:
    """A song's turn has come. `name`: "Artist, Artist – Title" (all its artists); `steps`: the names of the steps it
    goes through, in order (none: a bought file is only added); `text`: what it is doing until its first step says so;
    `after_text`: how many songs come after it ("after that 3 more", "last one"); `position_text`: which song of the run
    it is ("4 of 6"), what every place that says where the run stands reads; `share`: 0..1 of the run behind when this
    song starts, for a bar and a ring; `downloads_left`: how many downloads still run today, this song's included (the
    `Executor` gives it: module docstring); `left_text`: how long those take ("~25 min left"), None when none is
    left."""
    index: int  # 1-based
    total: int
    action: Action
    name: str = _own("")
    steps: tuple[str, ...] = _own(())
    text: str = _own("")
    after_text: str = _own("")
    position_text: str = _own("")
    share: float | None = _own(None)
    downloads_left: int = field(default=0, metadata={"may_be_absent": True})
    left_text: str | None = _own(None)

    def __post_init__(self) -> None:
        words, track = _words(), self.action.track
        for field_name, value in (
                ("name", words.song_name({"artist": ", ".join(track.artists), "title": track.title})),
                ("steps", words.step_names(self.action.kind)),
                ("text", words.song_start_text(self.action.kind)),
                ("after_text", words.after_this_text(self.total - self.index)),
                ("position_text", words.position_text(self.index, self.total)),
                ("share", words.done_share(self.index - 1, self.total)),
                ("left_text", words.run_left_text(_views().run_minutes(self.downloads_left)))):
            object.__setattr__(self, field_name, value)


@dataclass(frozen=True)
class StepChanged:
    """The song in work has come to a step. `text`: what the step does, without the "…" ("Searching"); `number`: its
    place among the song's steps (`ActionStarted.steps`), from 1."""
    track_id: str
    step: str  # one of STEPS
    text: str = _own("")
    number: int = _own(0)

    def __post_init__(self) -> None:
        words = _words()
        object.__setattr__(self, "text", words.step_doing(self.step))
        object.__setattr__(self, "number", words.step_number(self.step))


@dataclass(frozen=True)
class Progress:
    """How far the step in work is: `done` of `total` (None while the size is unknown) in `unit` ("bytes" of a download,
    "seconds" of a conversion). `text`: the amount in words (`words.progress_text`); `share`: 0..1 for the bar and the
    percentage, None while the size is unknown; `left_text`: "12 s left" of a download, None while it can't be said (a
    conversion, no size, before two samples, at the end). The `Tracker` gives `left_text` (module docstring)."""
    track_id: str
    step: str
    done: float
    total: float | None
    unit: str  # "bytes" | "seconds"
    text: str = _own("")
    share: float | None = _own(None)
    left_text: str | None = field(default=None, metadata={"may_be_absent": True})

    def __post_init__(self) -> None:
        words = _words()
        object.__setattr__(self, "text", words.progress_text(self.done, self.total, self.unit))
        object.__setattr__(self, "share", words.done_share(self.done, self.total))


@dataclass(frozen=True)
class Waiting:
    kind: str  # "search" | "between" | "break" | "fallback"
    label: str
    remaining: float
    total: float
    service: str = ""  # "qobuz", "youtube" or "soundcloud" for that account's pauses; "" for the free sources


@dataclass(frozen=True)
class SourceChosen:
    """A download starts: from where, found how (exact | isrc | name | fallback | chosen | upload), and the candidate's
    title. `source_name`: the source by name ("YouTube Music"); `from_text`: the name with how it was found
    ("SoundCloud · the playlist's own upload")."""
    track_id: str
    source: str
    query_kind: str
    title: str
    duration_s: float | None
    source_name: str = _own("")
    from_text: str = _own("")

    def __post_init__(self) -> None:
        words = _words()
        object.__setattr__(self, "source_name", words.source_title(self.source))
        object.__setattr__(self, "from_text", words.from_text(self.source, self.query_kind))


@dataclass(frozen=True)
class Checked:
    """The length check after a download: the file's length against the playlist track's (ok: within 3 s). `text`: the
    check as a line, None when one of the lengths is not known."""
    track_id: str
    file_duration_s: float
    track_duration_s: float
    codec: str
    ok: bool
    text: str | None = _own(None)

    def __post_init__(self) -> None:
        text = _words().length_check_text(self.file_duration_s, self.track_duration_s, self.ok)
        object.__setattr__(self, "text", text)


@dataclass(frozen=True)
class AccountUsage:
    """How much of a service's daily limit (Qobuz, YouTube Premium, SoundCloud Go+) is used: after each download that
    counts toward it, and Qobuz's once when a sync starts (`run.say_qobuz_today`). `text`: "Qobuz 12 of 60 today"."""
    service: str
    used: int
    allowance: int
    text: str = _own("")

    def __post_init__(self) -> None:
        object.__setattr__(self, "text", _words().usage_text(self.service, self.used, self.allowance))


@dataclass(frozen=True)
class ActionFinished:
    """A song is done. `steps`: as at its start, so that its finished bar can stand once the next song has begun.
    `badge`: what its card says of the result (`views.result_badge`, the `ResultBadge` shape), the same a run's row gets
    when the run is read; it belongs to the event, not to the `Result` a report stores. `share`: 0..1 of the run behind
    with this song, as `ActionStarted.share` says it before; the `Executor` gives it (module docstring).
    `counts`: how many of the run's results so far fall under each filter (`ResultCounts`), this song included. The
    `Executor` passes `counts_before` (the `counts` of the song before; None for the first) and the event adds its own
    filter; a line read back brings `counts` itself."""
    action: Action
    result: Result
    steps: tuple[str, ...] = _own(())
    badge: dict = _own(None)
    share: float | None = field(default=None, metadata={"may_be_absent": True})
    counts: dict = field(default=None, metadata={"may_be_absent": True})
    counts_before: InitVar[dict | None] = None

    def __post_init__(self, counts_before: dict | None) -> None:
        views = _views()
        object.__setattr__(self, "steps", _words().step_names(self.action.kind))
        object.__setattr__(self, "badge", views.result_badge(asdict(self.result)))
        if self.counts is None:
            object.__setattr__(self, "counts", views.add_result(counts_before, self.badge["chip"]))


@dataclass(frozen=True)
class RunFinished:
    """The run is over and its report filed. `kind` is the report's (`models.SYNC`, or `AUTO_UPGRADE_ONLY` for the last
    phase alone), `crashed` whether it holds a crash note. `title_text`: how the run ended, the headline the filed run
    has too ("Sync stopped"; `views.run_end`, which says "nothing changed" in its note and not in the title)."""
    exit_code: int  # 0 ok, 1 some tracks failed, 130 stopped
    report_path: str
    kind: str = field(default=SYNC, metadata={"may_be_absent": True})
    crashed: bool = field(default=False, metadata={"may_be_absent": True})
    title_text: str = _own("")

    def __post_init__(self) -> None:
        state = _views().run_state(self.exit_code, self.crashed)
        object.__setattr__(self, "title_text", _words().run_end_title(state, self.kind))


@dataclass(frozen=True)
class ReadingPlaylist:
    """Before each playlist is read: index counts from 1. `text`: the line that says so ("Reading your playlists · 2 of
    7 · Powertrance")."""
    index: int
    total: int
    folder: str
    text: str = _own("")

    def __post_init__(self) -> None:
        object.__setattr__(self, "text", _words().reading_text(self.index, self.total, self.folder))


MoveOutcome = Literal["moved", "skipped", "failed"]


@dataclass(frozen=True)
class MovesProgress:
    """After each move of a move batch (a tidy-up, a folder rename, an undo): `done` of `total` moves handled in this batch.
    `job_done` / `job_total`: the same over the whole job, which may run several batches (a save: one per folder rename,
    then one for the files); the total is the moves asked, so it never shrinks between batches. The engine emits the
    batch's own numbers there; the entry points of `tidy` wrap their `emit` in `tidy.counted`, which makes them the job's.
    `outcome`: what happened to the move just handled, the `job_done`th of the job: it `moved`, it was `skipped` (changed
    since the list was shown, not found, name taken, ... whether at its turn or already at planning) or it `failed` (the
    disk refused it, or it moved but the records could not take it)."""
    batch_id: int
    done: int
    total: int
    job_done: int
    job_total: int
    outcome: MoveOutcome


@dataclass(frozen=True)
class BatchProgress:
    """How far a running batch is (an AIFF batch, the sync's last phase, a New track or Discard list, a batch's undo,
    Move to Trash): `done` of `total` items handled (done, skipped or failed; earlier runs of a resumed batch count);
    `track_id` / `name` the item now in work, both None after the last one. `lead` / `count`: what is going on and how
    far it is, in the batch's own word ("Making AIFF", "3 of 5 made AIFF"), made by `words.batch_progress`, never
    empty. `share`: 0..1 for the bar, None for an empty batch."""
    batch_id: int
    done: int
    total: int
    track_id: str | None
    name: str | None
    lead: str
    count: str
    share: float | None = _own(None)

    def __post_init__(self) -> None:
        object.__setattr__(self, "share", _words().done_share(self.done, self.total))


ImportPhase = Literal["scan", "facts", "tags", "sound", "link"]
IMPORT_PHASES: tuple[ImportPhase, ...] = ("scan", "facts", "tags", "sound", "link")


@dataclass(frozen=True)
class ImportProgress:
    """How far the import is (importer.run_import, plan library stage 4 I8): `phase` one of IMPORT_PHASES (looking
    for music files, reading what the files are (the audio facts), reading tags, checking the sound, linking to the
    playlists); `done` of `total` files of that
    phase (0 of 0 for scan and link); `unreadable`: the files this import couldn't read so far; `text`: the phase's
    line as the card says it (`words.import_phase`); `share`: how far the phase got, 0..1, None while there is nothing
    to count (`words.import_share`). The importer fills both (`importer.progress`): no front end words a phase."""
    phase: ImportPhase
    done: int
    total: int
    unreadable: int
    text: str
    share: float | None


@dataclass(frozen=True)
class Message:
    level: str  # "info" | "warning" | "debug"
    text: str


Emit = Callable[[object], None]

# Words in an error message that mean "the internet connection (or the site) could not be reached".
NETWORK_HINTS = (
    "no connection", "cannot connect to host", "nodename nor servname", "name or service not known",
    "temporary failure in name resolution", "network is unreachable", "connection refused", "connection reset",
    "connection aborted", "max retries exceeded", "timed out", "did not answer within", "unable to download webpage",
    "failed to resolve", "urlopen error", "errno 8]", "errno 51]", "errno 60]", "errno 65]",
)


def error_kind(errors: list[str]) -> str:
    """network | qobuz | other, for the "NO INTERNET" badge and the to-do list."""
    text = " ".join(errors).lower()
    if any(hint in text for hint in NETWORK_HINTS):
        return "network"
    if "qobuz" in text:
        return "qobuz"
    return "other"


def no_emit(event: object) -> None:
    pass


RATE_NEWEST_WEIGHT = 0.3  # of a download's newest rate sample; the rest is the rate measured before


class Tracker:
    """Per-track step and progress reporting; also the place where downloads and conversions notice a stop."""

    def __init__(self, emit: Emit, token: CancelToken, track_id: str, min_interval: float = 0.25,
                 clock: Callable[[], float] = time.monotonic):
        self.emit, self.token, self.track_id = emit, token, track_id
        self.min_interval, self.clock = min_interval, clock
        self.current = ""
        self._last = float("-inf")
        self._forget_rate()

    def step(self, name: str) -> None:
        self.token.check()
        self.current = name
        self._forget_rate()  # what comes next is another download (or none)
        self.emit(StepChanged(self.track_id, name))

    def progress(self, done: float, total: float | None, unit: str) -> None:
        self.token.check()
        now = self.clock()
        finished = bool(total) and done >= total  # a total of 0 is a size nobody knows, not an end
        if not finished and now - self._last < self.min_interval:
            return
        self._last = now
        left = None if finished or unit != "bytes" else self._seconds_left(now, done, total)
        self.emit(Progress(self.track_id, self.current, done, total, unit, _words().seconds_left_text(left)))

    def _forget_rate(self) -> None:
        self._sample: tuple[float, float] | None = None  # when the rate was last measured, and what was done then
        self._rate: float | None = None  # bytes a second, smoothed

    def _seconds_left(self, now: float, done: float, total: float | None) -> float | None:
        """Takes this sample into the download's rate and says how long the rest takes; None before two samples and
        without a size. Less done than before is a download that started over, with a rate of its own."""
        if self._sample is not None:
            then, before = self._sample
            if done < before:
                self._rate = None
            elif now > then:
                newest = (done - before) / (now - then)
                self._rate = (newest if self._rate is None
                              else RATE_NEWEST_WEIGHT * newest + (1 - RATE_NEWEST_WEIGHT) * self._rate)
        self._sample = (now, done)
        return (total - done) / self._rate if total and self._rate else None


def null_tracker() -> Tracker:
    return Tracker(no_emit, CancelToken(), "", min_interval=0)
