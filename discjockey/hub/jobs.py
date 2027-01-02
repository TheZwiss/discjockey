"""Background work for the hub window, and how the engine's events reach the window (spec "hub" 6.2-6.4).

Events: `HubEvents.emit` only puts the event on a queue; it never blocks and never raises, because the engine calls
`emit` inside download callbacks and error handlers. A dispatcher thread sends them to the window.
"""
from __future__ import annotations

import fcntl
import json
import logging
import os
import shutil
import threading
import traceback
from collections import deque
from collections.abc import Iterable, Mapping, Sequence
from contextlib import AbstractContextManager, ExitStack, contextmanager, nullcontext
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Callable

from .. import (batches, config, db, events as ev, folders, importer, library, login_stage, playlists_file, qobuz, report as rep,
                run, settings, sources, upgrades, words)
from ..rekordbox import session as rbsession
from ..events import Cancelled, CancelToken, Emit
from ..library import LockHeld, Paths
from ..models import SERVICE_NAMES, Protected, StoredRead
from ..ops import OpProblem
from ..pacing import SharedPacer
from ..problem import Problem
from . import catalog, outcomes, registry, shapes

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class JobStarted:
    job_id: str  # `job:<8 hex>` (registry.new_job_id)
    kind: str  # see Jobs.start
    track_id: str | None
    batch_kind: str | None = None  # an AIFF batch job's kind ("upgrade" | "convert" | "mixed"), as the snapshot's (A10)


@dataclass(frozen=True)
class JobFinished:
    job_id: str
    kind: str
    ok: bool
    problem: str | None  # None when ok; else a problem kind (bridge contract)
    message: str  # plain English, never a traceback
    result: dict | None  # what the job returned (per kind, see the bridge contract)
    service: str | None = None  # the playlist service a failed read was about (a key of models.SERVICE_NAMES), else None
    # the problem as a page says it (`words.problem_words`, the `ProblemWords` shape), None when ok; made here from the
    # fields above. A log written before it still reads, so the schema does not require it
    said: dict | None = field(init=False, default=None, metadata={"may_be_absent": True})

    def __post_init__(self) -> None:
        if not self.ok:
            object.__setattr__(self, "said", words.problem_words(self.problem or "crashed", self.message, self.service))


@dataclass(frozen=True)
class ConsoleBusy:
    """Another process's job holds the library lock (the window goes read-only), or has finished. `job`, `kind` and
    `line` name the job from the registry (its id, its kind, its progress line); all None for a holder that has no
    registry entry (an older Discjockey: the lock probe) and when nothing runs. `text` is what the banner says
    (`words.holder_text`; for a holder with no registry entry the sentence for one nobody can name) and
    `sentence_text` the same as a sentence (`words.sentence`), for a banner that says more after it; both None when
    nothing runs. `where` is where it runs as the Sync page's live view says it (`words.holder_where`: "In the Terminal", "In
    another window"); None for a holder with no registry entry and when nothing runs."""
    running: bool
    job: str | None = None
    kind: str | None = None
    line: str | None = None
    text: str | None = None
    where: str | None = None
    sentence_text: str | None = None


@dataclass(frozen=True)
class BlocksChanged:
    """What the running jobs keep from starting has another answer than before (`Jobs.tell_blocks`): the `Blocks` shape
    of `job_status`. The window's alone: it is in no job's file and in no `job follow`."""
    blocks: dict


@dataclass(frozen=True)
class FileDropped:
    """A file was dropped on the window. readable: Discjockey may read it (then add_bought_file can take its `path`)."""
    name: str
    path: str | None  # the full path the window gave (also when it can't be read); None when it gave none
    readable: bool
    message: str  # why it can't be read, else ""


@dataclass(frozen=True)
class SignInPhase:
    """Where a sign-in through the browser is (Settings, Setup): waiting for the login, then checking it."""
    service: str  # youtube | soundcloud
    phase: str  # waiting | checking
    browser: str
    browser_name: str
    text: str  # what the panel says meanwhile ("Waiting for your sign-in in Chrome…", "Checking one song…")
    hint_text: str | None  # its quieter line (`words.sign_in_hint`: where to sign in and for how long Discjockey watches); None while checking
    offer: dict  # a `LoginOffer` (hub/shapes/setup.py): the `none` offer for that browser, what the panel offers if the sign-in ends without a login


@dataclass(frozen=True)
class AppUpdate:
    """The update check's answer changed (spec public-release §8): the sidebar line, Settings -> This Mac."""
    state: str  # available | up_to_date | unknown
    current: str  # discjockey.__version__
    latest: str | None  # "1.1.0" when available
    url: str | None  # its release page when available
    about_text: str | None  # the About row's state after the version (`words.update_about`)
    link_text: str | None  # the link's words (`words.update_link`)
    panel_text: str | None  # the About panel's word for an app that is the newest (`words.update_panel`)


@dataclass(frozen=True)
class DrivesChanged:
    """A watched folder came or went while the window is open (a drive plugged in or ejected, a folder renamed or put
    back): the pages showing a file's or a folder's state read them again. Read only; nothing is scanned."""
    away: int  # how many watched folders are away now


EVENT_TYPES = (ev.RunStarted, ev.ActionStarted, ev.StepChanged, ev.Progress, ev.Waiting, ev.SourceChosen, ev.Checked,
               ev.AccountUsage, ev.ActionFinished, ev.RunFinished, ev.Message, ev.ReadingPlaylist, ev.MovesProgress, ev.BatchProgress, ev.ImportProgress, JobStarted, JobFinished,
               ConsoleBusy, BlocksChanged, FileDropped, SignInPhase, AppUpdate, DrivesChanged)


def event_dict(event: object) -> dict:
    return {"type": type(event).__name__, **asdict(event)}


def event_json(event: object) -> str:
    """JSON that can be put into JavaScript source as it is (ASCII only, no "</")."""
    return json.dumps(event_dict(event), ensure_ascii=True).replace("</", "<\\/")


def finished_of(job_id: str, kind: str, files: registry.JobFiles | None) -> JobFinished:
    """The `JobFinished` of a job that has ended in another process, built from its `result.json` (the window's own end
    for a foreign job: `HubEvents._foreign_ended`, and `HubApi.job_events`' `finished`). No `result.json` (the worker
    died: state `lost`; or the job's folder is gone, `files` None) is `worker_lost`, `failed`."""
    envelope = None
    if files is not None:
        try:
            envelope = files.result()
        except OSError:
            envelope = None
    if envelope is None:  # lost without a word, or its folder is gone (pruned)
        reason = outcomes.REASONS["worker_lost"]
        return JobFinished(job_id, kind, False, "failed", reason.text, None)
    ok = envelope.get("outcome") in ("ok", "partial")
    reason = outcomes.REASONS.get(envelope.get("reason") or "")
    message = envelope.get("message") or (reason.text if reason is not None else "")
    data = envelope.get("data")
    service = None if ok else (data or {}).get("service")  # `_job_envelope` adds it to a failed job's data
    return JobFinished(job_id, kind, ok, outcomes.finished_problem(envelope), message, data,
                       service if service in SERVICE_NAMES else None)


def _same_slot(a: object, b: object) -> bool:
    """Two updates of which only the newer one is worth showing (a page that lags gets the latest only)."""
    if isinstance(a, ev.Progress) and isinstance(b, ev.Progress):
        return (a.track_id, a.step, a.unit) == (b.track_id, b.step, b.unit)
    return isinstance(a, ev.Waiting) and isinstance(b, ev.Waiting) and a.kind == b.kind


class HubEvents:
    """Queue + dispatcher thread between the engine and the window (spec 6.4)."""

    def __init__(self, window: Callable[[], object | None]):
        self.window = window  # the pywebview window, or None once it is gone
        self._queue: deque = deque()
        self._cond = threading.Condition()
        self._stopped = False
        self._thread = threading.Thread(target=self._loop, name="hub-events", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self, timeout: float = 2.0) -> None:
        with self._cond:
            self._stopped = True
            self._cond.notify_all()
        if self._thread.is_alive():
            self._thread.join(timeout)

    def pending(self) -> int:
        with self._cond:
            return len(self._queue)

    def emit(self, event: object) -> None:
        """Never blocks (beyond a very short lock) and never raises."""
        try:
            with self._cond:
                if self._stopped:
                    return
                if self._queue and _same_slot(self._queue[-1], event):
                    self._queue[-1] = event
                else:
                    self._queue.append(event)
                self._cond.notify()
        except Exception:
            pass

    def _loop(self) -> None:
        while True:
            with self._cond:
                while not self._queue and not self._stopped:
                    self._cond.wait()
                if self._stopped:
                    return
                event = self._queue.popleft()
            self._send(event)

    def _send(self, event: object) -> None:
        try:
            script = f"window.dj && window.dj.onEvent({event_json(event)})"
            window = self.window()
            if window is not None:
                window.evaluate_js(script)
        except Exception:  # the page is not ready, is reloading, or the window is closing: drop it
            pass


# --- jobs: one file-changing job at a time, each holding the engine lock for its duration only (spec 6.2) ---

BUSY_TEXT = f"{words.STILL_BUSY} {words.WAIT_FOR_IT}"
SCANNING_TEXT = "Discjockey is checking your Library. Try again in a moment."
# W7 (plan library stage 4 I12): every other write answers busy with these words while the import runs
IMPORTING_TEXT = ("Discjockey is importing your music. Stop the import in Settings → Watched folders to do this now; "
                  "it carries on later where it stopped.")
BUSY_WORDS = {"scan": SCANNING_TEXT, "import": IMPORTING_TEXT}  # what a write answers while a job of this kind runs
ACTIVITY_OPTIONS = 0x00FFFFFF | (1 << 20)  # NSActivityUserInitiated, idle system sleep disabled


class Busy(Problem):
    """A job could not start. kind: busy (the hub's own job runs) | console (a terminal run holds the lock) |
    sync_running. `reason`, `next`, `person_steps` and `data` are `Problem`'s (`data.holder` names who holds it)."""

    def __init__(self, message: str, kind: str, *, reason: str | None = None, next: Iterable[Mapping] = (),
                 person_steps: Iterable[Mapping] = (), data: Mapping | None = None):
        super().__init__(message, reason=reason, next=next, person_steps=person_steps, data=data)
        self.kind = kind


@contextmanager
def keep_awake(reason: str):
    """Keeps App Nap and idle sleep from slowing or pausing a long job (a terminal job's worker has its own `caffeinate`, cli/worker.py)."""
    info = activity = None
    try:
        from Foundation import NSProcessInfo
        info = NSProcessInfo.processInfo()
        activity = info.beginActivityWithOptions_reason_(ACTIVITY_OPTIONS, reason)
    except Exception:
        activity = None
    try:
        yield
    finally:
        if activity is not None:
            try:
                info.endActivity_(activity)
            except Exception:
                pass


def lock_free(path) -> bool:
    """True if nobody holds the engine lock right now (a non-blocking try, released at once). A lock file that does not
    exist is held by no one, and a look never makes it (a dry run writes nothing: T9)."""
    try:
        fd = os.open(path, os.O_RDWR)
    except OSError:
        return True
    with library.LOCK_PROBE:  # never at the same moment as this process's own run_lock (library.try_flock)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        finally:
            os.close(fd)  # closing also releases the lock
    return True


UNEXPECTED = f"{words.CRASHED_OPENING}. Try again, and if it keeps happening, restart Discjockey."


def hub_message(kind: str, message: str, service: str | None) -> str:
    """The words the window shows for a playlist service's problem. A missing login is worded for the command line
    ("... or with `discjockey login qobuz ...`") by the sources; the hub says "Connect Qobuz first." and its card routes
    to Settings."""
    if kind == "not_set_up" and service in SERVICE_NAMES:
        return words.NOT_CONNECTED.format(name=SERVICE_NAMES[service])
    return message


def console_text(holder: Mapping | None) -> str:
    """Why a change is refused while another process holds the library: the words of the buttons that are off for it
    (`blocks_of`). `holder`: `Jobs._holder_of`'s answer, None for a holder nobody can name."""
    holder = holder or {}
    return words.holder_wait_text(holder.get("kind"), holder.get("via"))


def problem_of(e: BaseException) -> tuple[str, str]:
    """(problem kind, plain message) for anything a job or bridge method raised. Never a traceback. A sync's own crash
    arrives as RunCrashed (sync_work files it first), so only a sync says "The sync stopped unexpectedly"."""
    if isinstance(e, run.RunCrashed):  # whatever it was, it stopped a running sync
        return "crashed", rep.CRASH_MESSAGE
    if isinstance(e, importer.ImportStopped):  # W6: how many files are left (a file is never half-done: it is written)
        return "stopped", importer.result_words(e.result)
    if isinstance(e, batches.Stopped):  # Stop between two tracks of an AIFF batch: Resume carries on
        left = sum(1 for i in e.result.results if i.state == "planned")
        return "stopped", f"Stopped after {words.count(e.result.total - left)} of {words.count(e.result.total)}."
    if isinstance(e, batches.UndoStopped):
        return "stopped", "Stopped. The tracks undone so far stay undone."
    if isinstance(e, (Cancelled, KeyboardInterrupt)):
        return "stopped", words.STOPPED
    if isinstance(e, rbsession.RekordboxOpen):  # a batch or an undo that needs rekordbox closed (design §8's words)
        return "rekordbox_open", str(e)
    if isinstance(e, (rbsession.Busy, library.SupportBusy)):  # another process changes rekordbox's library, or saves settings
        return "busy", str(e)
    if isinstance(e, batches.Refused):  # nothing in the batch could be done
        return "refused", str(e)
    if isinstance(e, library.NoLibrary):
        return "no_library", str(e)
    if isinstance(e, LockHeld):  # who holds it is the caller's to look up (`Jobs._work`)
        return "console", console_text(None)
    if isinstance(e, (run.SetupProblem, sources.SourceError)):
        return e.kind, hub_message(e.kind, str(e), e.service)
    if isinstance(e, OpProblem):
        return e.kind, str(e)
    if isinstance(e, config.NotText):  # a file to fix, not a change that is refused
        return e.kind, str(e)
    if isinstance(e, config.ConfigError):
        return ("not_set_up" if e.kind == "not_set_up" else "refused"), str(e)
    if isinstance(e, upgrades.UpgradeProblem):
        return ("changed" if e.forgotten else "refused"), str(e)
    if isinstance(e, playlists_file.PlaylistsChanged):
        return "changed", str(e)
    if isinstance(e, (settings.SettingsError, library.StateError)):  # settings.json, or library.db / the records, cannot be read
        return "config_invalid", str(e)
    if isinstance(e, qobuz.QobuzError):
        return "failed", qobuz.login_problem(e)
    if isinstance(e, Protected):
        return "protected", str(e)
    if isinstance(e, db.FolderRefused):  # W5: a folder that stopped being watchable between the check and the add
        return "refused", folders.refused_words(e)
    if isinstance(e, ValueError):
        return "refused", str(e)
    return "crashed", UNEXPECTED


def service_of(e: BaseException) -> str | None:
    """The playlist service (a key of models.SERVICE_NAMES) a SourceError or SetupProblem is about, else None."""
    if isinstance(e, (run.SetupProblem, sources.SourceError)):
        return e.service
    return None


@dataclass
class JobContext:
    job_id: str
    kind: str
    token: CancelToken
    emit: Emit  # records into the snapshot and sends to the window
    failed_result: dict | None = None  # JobFinished.result if the work raises (a crashed sync: its report)
    message: str = ""  # JobFinished.message if the work returns (the import's "Imported 3 files."); else empty
    # the steps only a person can do, while the job waits for them (`outcomes.person_step`s; `[]` once it moves on): the
    # registered job's record shows them live (`job show`, `job wait`); a job with no record (the window's) drops them
    set_person_steps: Callable[[list[dict]], None] = lambda steps: None


# `Job.last` keeps no event that a later one has made untrue: an event's type -> the types it ends. A `StepChanged` also
# ends the `Progress` of another step (`last_events`). `Message` and `ReadingPlaylist` are the one thing the run says
# now: each ends the other, and a song's start and end take both.
_SAID = ("Message", "ReadingPlaylist")
ENDS: dict[str, tuple[str, ...]] = {
    "ActionStarted": ("StepChanged", "Progress", "Waiting", "SourceChosen", "Checked", *_SAID),
    "ActionFinished": _SAID,
    "SourceChosen": ("Progress", "Checked"),
    "StepChanged": ("Waiting",),
    "Message": ("ReadingPlaylist",),
    "ReadingPlaylist": ("Message",),
}


def last_events(last: Mapping[str, dict], event: Mapping) -> dict:
    """`last` (event type -> the newest event of that type, as JSON data) after `event`: a window that opens in the middle
    of a job reads it, and gets the picture it would have had from watching since the start. A debug message is no part
    of it."""
    if event["type"] == "Message" and event["level"] == "debug":
        return dict(last)
    over = set(ENDS.get(event["type"], ()))
    if event["type"] == "StepChanged" and last.get("Progress", {}).get("step") != event["step"]:
        over.add("Progress")
    return {**{kind: e for kind, e in last.items() if kind not in over}, event["type"]: event}


@dataclass
class Job:
    id: str
    kind: str
    track_id: str | None
    token: CancelToken
    started: str
    batch_kind: str | None = None  # an AIFF batch job's kind ("upgrade" | "convert" | "mixed"), else None: a reload tells whose batch runs
    done: threading.Event = field(default_factory=threading.Event)
    last: dict = field(default_factory=dict)  # event type -> the newest event of that type that still stands (`ENDS`)
    usage: dict = field(default_factory=dict)  # service -> its newest AccountUsage event, in first-seen order
    results: list = field(default_factory=list)  # every ActionFinished so far (as JSON data)
    finished: dict | None = None  # the JobFinished event
    announced: bool = False  # its `JobStarted` has gone out (`Jobs.tell_blocks` waits for it)
    finishing: threading.Lock = field(default_factory=threading.Lock)  # the worker and Stop never both finish it
    error: BaseException | None = None  # what the work raised (a worker process reads its `Problem` fields off it)
    files: registry.JobFiles | None = None  # the registry record of a job the window started (`Jobs.registry`), else None
    writer: registry.EventsWriter | None = None  # its `events.jsonl` writer
    reducer: registry.ProgressReducer | None = None  # its `progress`

    def record(self, event: object) -> None:
        data = event_dict(event)
        self.last = last_events(self.last, data)  # a new dict, so `snapshot` never copies one that changes under it
        if isinstance(event, ev.AccountUsage):
            self.usage[event.service] = data
        if isinstance(event, ev.ActionFinished):
            self.results.append(data)

    def snapshot(self) -> dict:
        return {"id": self.id, "kind": self.kind, "track_id": self.track_id, "started": self.started,
                "batch_kind": self.batch_kind, "running": not self.done.is_set(), "stopping": self.token.cancelled and not self.done.is_set(),
                "last": dict(self.last), "usage": list(self.usage.values()), "results": list(self.results), "finished": self.finished,
                "actions": list(self.last.get("RunStarted", {}).get("actions", []))}


def blocks_of(own: str | None, holder: Mapping | None, sync: bool, sign_in: bool) -> dict:
    """What the running jobs keep from starting, as the `Blocks` shape: the words of the rules that refuse a start
    (`Jobs.start`, `Jobs.sync_running`). `own`: the kind of this process's running write job; `holder`:
    `Jobs.console_holder`'s answer; `sync`: `Jobs.sync_running`'s; `sign_in`: this process waits for a sign-in in the
    browser. The quiet check of the music folder (`scan`) is not said: it is over in a moment, and a change made
    meanwhile meets the refusal itself (`SCANNING_TEXT`)."""
    writes = None
    if own is not None and own != "scan":
        writes = words.own_job_wait_text(own)
    elif holder is not None:
        writes = console_text(holder)
    switches = None
    if own == "sync" or (holder is not None and holder["kind"] in ("sync", None)):  # None: nobody can name it
        switches = "sync"
    elif holder is not None:
        switches = "change"
    reads = words.PROBLEM_TITLES["sync_running"] if sync else None
    accounts = writes or (words.SIGN_IN_WAITS if sign_in else None)
    return {"writes": writes is not None, "writes_text": writes, "network_reads": sync, "network_reads_text": reads,
            "accounts": accounts is not None, "accounts_text": accounts, "switches": switches}


class Jobs:
    def __init__(self, lock: Path | None, emit: Emit, *, keep_awake=keep_awake,
                 now: Callable[[], datetime] = datetime.now, inline: registry.JobFiles | None = None,
                 registry: registry.Registry | None = None):
        """`lock`: the library's .lock; None while no music folder is bound (Setup's first steps): then a write job
        only waits for the hub's other jobs, as there is no library to share with a terminal run. `inline`: the job
        folder of a worker process (`adopt`). `registry`: where the jobs this window starts are recorded
        (`via: window`, design §6.3: `job list`, `job show` and `job stop` reach them); none: nothing is recorded. A
        worker's inline job is already in it and is not created again."""
        self.lock, self.emit, self.keep_awake, self.now = lock, emit, keep_awake, now
        self.registry = registry
        self.own_ids: set[str] = set()  # the ids of this process's own jobs: the ones it started and the adopted one
        self.inline: registry.JobFiles | None = None
        self.inline_token: CancelToken | None = None  # the adopted job's token: Ctrl-C and its `stop` file cancel it
        if inline is not None:
            self.adopt(inline)
        self._mutex = threading.Lock()
        self.current: Job | None = None  # the running (or last) write job
        self.last_ended: dict[str, dict] = {}  # job kind -> the newest `JobFinished` (as data) of this process's jobs of it
        self.refresh: Job | None = None
        self.sign_in: Job | None = None  # a sign-in waiting for the browser (its own slot: it changes no library)
        self._watch: threading.Thread | None = None
        self._closed = threading.Event()
        self._holder = threading.local()  # .on: this thread is a write job's and holds the engine lock; .files: this thread is a read job's (`scan_lock` marks its record)
        self.on_locked: Callable[[], None] | None = None  # called in a write job's thread once it holds the lock
        self.record_of: Callable[[], Mapping] | None = None  # `{method, command, args, roots}` of the call that starts a job (HubApi)
        self.on_finished: Callable[[Job], Mapping] | None = None  # the envelope of a registered job at its end (HubApi)
        self._brief = False  # lock_briefly or a scan holds (or is about to take) the engine lock: no terminal run
        self._scanning = False  # scan_lock holds the engine lock (without the mutex): writers answer busy
        self._briefs = 0  # how many times lock_briefly has taken it (a probe that overlapped one doesn't count)
        self._holder_seen: dict | None = None  # the foreign holder of the registry watch's last look (None: none)
        self._looked = False  # the registry watch has looked once
        self._told: tuple = (False, None, None, None)  # the last `ConsoleBusy` the watch sent
        self._foreign: dict[str, dict] = {}  # the foreign jobs seen active at the last look, by id
        self._settled: set[str] = set()  # jobs seen done or lost: final, so their folders are no longer read
        self._telling = threading.RLock()  # `tell_blocks`: one answer at a time. May be taken under `_mutex`, never over it
        self._blocks_told = blocks_of(None, None, False, False)  # the last `BlocksChanged` sent
        self._ending = threading.local()  # .job: the job this thread is finishing, asking `tell_blocks` just before `done`

    def adopt(self, files: registry.JobFiles) -> None:
        """A worker process (`job _worker`) runs exactly one job, the one `files` is: `start` takes that job's id, runs
        the work on the calling (main) thread, which gets the signals and holds the locks, and returns after the
        job's `JobFinished`. Its token also watches the job's `stop` file."""
        self.inline, self.inline_token = files, CancelToken(files.dir / "stop")
        self.own_ids.add(files.id)

    def bind(self, lock: Path) -> None:
        """The library's lock, once a music folder is bound (at start or when it is first chosen)."""
        with self._mutex:
            self.lock = lock

    def running(self) -> Job | None:
        job = self.current
        return job if job is not None and not self._ended(job) else None

    def _ended(self, job: Job) -> bool:
        """Whether `job` keeps nothing from starting any more: it is done, or this thread is finishing it."""
        return job.done.is_set() or job is getattr(self._ending, "job", None)

    def _busy(self, own: Job | None = None) -> Busy | None:
        """Busy when a write job runs, or only the preview's scan holds the lock (its own words). The mutex is held.
        `own`: the calling thread's own job, which does not count (a job that holds no library lock takes it briefly)."""
        job = self.running()
        if job is not None and job is not own:
            return Busy(BUSY_WORDS.get(job.kind, BUSY_TEXT), "busy")
        return Busy(SCANNING_TEXT, "busy") if self._scanning else None

    def _music(self) -> Path | None:
        """The music folder of the bound library (its lock is `<music>/.discjockey/.lock`)."""
        return self.lock.parent.parent if self.lock is not None else None

    def _listing(self) -> list[dict]:
        """Every job of this support folder that may still run (one seen done or lost is not read again), newest first."""
        return self.registry.list(all=True, skip=self._settled) if self.registry is not None else []

    def foreign_states(self, listing: Sequence[Mapping] | None = None) -> list[dict]:
        """The registry's jobs of this music folder (and those with none) that are not this process's, newest first.
        `listing`: `_listing`'s answer, when the caller has it already."""
        if self.registry is None or self.lock is None:
            return []
        if listing is None:
            listing = self._listing()
        return [s for s in listing if s.get("id") not in self.own_ids and registry.of_music(s, self._music())]

    @staticmethod
    def _holder_words(text: str) -> dict:
        """What the window says of a holder: `text`, and `sentence_text` for a banner that says more after it."""
        return {"text": text, "sentence_text": words.sentence(text)}

    @staticmethod
    def _holder_of(states: Iterable[Mapping]) -> dict | None:
        """The newest running job among `states` (a queued one is still waiting for the lock) that holds the library lock,
        as `{job, via, kind, line, text, sentence_text, where}` (`text`: what the window says of it,
        `words.holder_text`; `where`: `words.holder_where`)."""
        for state in states:
            if state.get("status") in registry.HOLDING and catalog.holds_library(state):
                via, kind, line = state.get("via"), state.get("kind"), (state.get("progress") or {}).get("line")
                return {"job": state.get("id"), "via": via, "kind": kind, "line": line,
                        **Jobs._holder_words(words.holder_text(kind, via, line)), "where": words.holder_where(via)}
        return None

    def _foreign_holder(self) -> dict | None:
        """The foreign job that holds the library lock: the registry watch's last look (checked again, one state read,
        so a job that has just ended no longer counts), before its first look a direct read of the registry."""
        try:
            if not self._looked:
                return self._holder_of(self.foreign_states())
            seen = self._holder_seen
            if seen is None:
                return None
            return self._holder_of([registry.JobFiles(self.registry.root / seen["job"]).state()])
        except Exception:  # noqa: BLE001  the registry only informs; the lock is the arbiter
            return None

    def _console_probe(self) -> bool:
        """The library lock is held by someone that is neither this process's job nor its brief save."""
        if self.running() is not None or self._brief:
            return False
        briefs = self._briefs
        lock = self.lock
        return lock is not None and not lock_free(lock) and not self._brief and briefs == self._briefs

    def console_holder(self) -> dict | None:
        """Who holds the library lock besides this process, as `{job, via, kind, line, text, sentence_text, where}`: a
        foreign job of the
        registry that does, else (a holder with no registry entry: an older Discjockey) the lock itself held by none of
        this process's own job or brief save, whose fields are all None but its words. None when nothing else holds it."""
        return self._foreign_holder() or (self._unnamed_holder() if self._console_probe() else None)

    @staticmethod
    def _unnamed_holder() -> dict:
        return {"job": None, "via": None, "kind": None, "line": None,
                **Jobs._holder_words(words.holder_text(None, None, None)), "where": None}

    def console_running(self) -> bool:
        """Another process's job holds the library lock (`console_holder`)."""
        return self.console_holder() is not None

    def sync_running(self, listing: Sequence[Mapping] | None = None) -> bool:
        """Whether a sync of this support folder runs in any process (its accounts are the support folder's, whatever music
        folder the sync is for): this process's own running job is one, or the registry has a `sync` job that is queued,
        running or stopping (a queued one is about to send paced downloads: unlike the library holder this counts it; a
        terminal job's registry kind is its method name until it runs, so `start_sync` counts too), or the library lock
        is held by a process the registry knows nothing of (an older Discjockey's or the legacy console's sync). What a
        search or a preview asks before it sends anything; it only refuses, nothing waits on it. `listing`: `_listing`'s
        answer, when the caller has it already."""
        job = self.running()
        if job is not None and job.kind == "sync":
            return True
        if self.registry is not None:
            try:
                if any(state.get("status") in registry.ACTIVE and
                       (state.get("kind") == "sync" or state.get("method") == "start_sync")
                       for state in (self._listing() if listing is None else listing)):
                    return True
            except Exception:  # noqa: BLE001  the registry only informs; the library lock is looked at next
                log.warning("the registry could not be read for a running sync", exc_info=True)
        return self._foreign_holder() is None and self._console_probe()

    def _console_busy(self) -> Busy | None:
        """The `console` Busy for a foreign holder (`data.holder` names it, when the registry knows it), else None."""
        holder = self._foreign_holder()
        if holder is None and not self._console_probe():
            return None
        return self._held_by(holder)

    @staticmethod
    def _held_by(holder: Mapping | None) -> Busy:
        """The `console` Busy for `holder` (`console_text`), which `data.holder` names when it is known."""
        return Busy(console_text(holder), "console", data={"holder": holder} if holder else None)

    @contextmanager
    def lock_briefly(self):
        """The engine lock for one short change made outside a write job: a sign-in's or a page check's settings save
        (spec settings-setup §13, one writer at a time). In a write job's own thread the lock is held already, so
        nothing is taken. A job that holds no library lock (`start(hold_library=False)`: a settings job) takes it here,
        and its own run does not make it busy. Raises Busy (busy: the hub's write job; console: a terminal run)
        instead of waiting."""
        if getattr(self._holder, "on", False):
            yield
            return
        with self._mutex, ExitStack() as stack:  # no write job can start meanwhile (start takes the mutex)
            if (busy := self._busy(getattr(self._holder, "job", None))) is not None:
                raise busy
            self._brief, self._briefs = True, self._briefs + 1
            stack.callback(setattr, self, "_brief", False)
            try:
                if self.lock is not None:
                    stack.enter_context(library.run_lock(self.lock))
            except LockHeld:
                raise self._held_by(self._foreign_holder()) from None
            yield

    @contextmanager
    def scan_lock(self):
        """For a read-only job that writes library.db when it can (the preview's scan, which reads files and can
        take minutes): yields True while it holds the engine lock, False when a write job, another scan or a
        terminal run has it. The mutex is held only to check and mark; meanwhile every write job and brief save
        answers busy at once, and the other starts don't wait. In a worker (`adopt`) and in the window's registered
        refresh, the job's registry record says `library_lock: true` while the scan holds."""
        if getattr(self._holder, "on", False):  # a write job's own thread holds the lock already
            yield True
            return
        with ExitStack() as stack:
            with self._mutex:
                held = self.running() is None and not self._scanning
                if held:
                    self._scanning = self._brief = True
                    self._briefs += 1
                    stack.callback(self._end_scan)  # runs after the lock below is released
                    try:
                        if self.lock is not None:
                            stack.enter_context(library.run_lock(self.lock))
                    except LockHeld:  # a terminal run: unmarked again at once (the mutex is held here)
                        stack.pop_all()
                        held = self._scanning = self._brief = False
            files = getattr(self._holder, "files", None) or self.inline  # the registered job that scans: a worker's or the window's refresh
            if held and self.lock is not None and files is not None:  # the registry names the holder while it holds
                self._mark_library_lock(files, True)
                stack.callback(self._mark_library_lock, files, False)  # runs before the lock is let go: never claims one not held
            yield held

    @staticmethod
    def _mark_library_lock(files: registry.JobFiles, held: bool) -> None:
        """The scanning job's registry record says whether it holds the library lock now (`library_lock`; a read holds it
        only for its scan), so other processes name the holder (`words.holder_text`) and their `sync_running` is not
        fooled by an unnamed one. Never fails the scan."""
        try:
            files.update(library_lock=held)
            files.flush()
        except Exception:  # noqa: BLE001  the registry only informs
            log.warning("the registry could not say whether the scan holds the library", exc_info=True)

    def _end_scan(self) -> None:
        with self._mutex:
            self._scanning = self._brief = False

    def _new(self, kind: str, track_id: str | None, batch_kind: str | None = None, *, library_lock: bool = False) -> Job:
        """The job's record in memory, and (when this `Jobs` has a registry and is no worker) its record on disk: the
        folder with its `state.json` as `queued`, the `alive` lock claimed, and its files' writers. A registry that
        cannot be written leaves the job as it was before the registry existed: it runs, unrecorded."""
        files = self.inline
        if files is not None:
            return Job(files.id, kind, track_id, self.inline_token, self.now().isoformat(timespec="seconds"), batch_kind)
        started = self.now().isoformat(timespec="seconds")
        if self.registry is not None:
            job_id = registry.new_job_id()
            self.own_ids.add(job_id)  # before the folder exists: a look of the watch must never see it as foreign
            files = None
            try:
                record = self.record_of() if self.record_of is not None else {}
                files = self.registry.create(kind, record.get("command") or "", record.get("args") or {}, "window",
                                             record.get("roots") or {}, job_id=job_id)
                files.update(method=record.get("method"), library_lock=library_lock)
                files.flush()
                writer = files.events()
            except Exception:  # noqa: BLE001
                log.warning("a job of the window could not be recorded in the registry", exc_info=True)
                self.own_ids.discard(job_id)
                if files is not None:
                    files.release_claim()
                    shutil.rmtree(files.dir, ignore_errors=True)
            else:
                token = CancelToken(files.dir / "stop",  # a stop shows as `stopping` in `job show` too (design §6.2)
                                    on_cancel=lambda f=files: f.update_if(("queued", "running"), status="stopping"))
                return Job(files.id, kind, track_id, token, started, batch_kind, files=files,
                           writer=writer, reducer=registry.ProgressReducer(files))
        return Job(registry.new_job_id(), kind, track_id, CancelToken(), started, batch_kind)

    def start(self, kind: str, work: Callable[[JobContext], dict | None], track_id: str | None = None,
              batch_kind: str | None = None, *, hold_library: bool = True) -> Job:
        """A write job: `work(ctx)` runs in a worker thread while holding the engine lock and keeping the Mac awake.
        `batch_kind`: for an AIFF batch job ("upgrade_batch", "aiff_batch", "batch_resume") the batch's kind, so the
        snapshot of a reloaded window says whose batch runs. Raises Busy at once if another write job runs or the console holds the lock.
        Adopted by a worker process (`adopt`): the same checks, then the work runs here, on the calling thread, and the
        job is finished when this returns. `hold_library=False` is a support-only job (`tools update`, design §6.1; the
        settings jobs): it waits for the hub's other jobs like any write job but holds no library lock for its run (its
        own work takes the support lock, and a settings write takes the library lock briefly inside it: lock order
        support, library, rekordbox.lock), so it runs without a music folder and never makes a library job busy."""
        self._apply_leftover_logins()  # before the mutex: it takes the support lock, which `lock_briefly` holds around it
        with self._mutex:
            if (busy := self._busy()) is not None:
                raise busy
            if (console := self._console_busy()) is not None:
                raise console
            if self.registry is not None and self.inline is None:
                try:
                    self.registry.prune(self.now())  # as every terminal job does: `start` only, never the minute's read
                except Exception:  # noqa: BLE001  a clean-up step never stops a write from starting
                    log.warning("the registry could not be pruned", exc_info=True)
            # no `tell_blocks` between the new job's record and `current`: it would count the job before its `JobStarted`
            with self._telling:
                job = self.current = self._new(kind, track_id, batch_kind,
                                               library_lock=hold_library and self.lock is not None)
            if self.inline is None:
                threading.Thread(target=self._run, args=(job, work, True, hold_library), name=f"hub-job-{job.id}",
                                 daemon=True).start()
        if self.inline is not None:
            self._run(job, work, True, hold_library)  # outside the mutex: the work takes it again (lock_briefly)
        return job

    def start_refresh(self, work: Callable[[JobContext], dict | None]) -> Job:
        """Read-only work (the Spotify read for the preview): no lock, its own Stop; it scans Library/ only when its work
        takes `scan_lock`. Not while a sync runs (any process: `sync_running`). Adopted by a worker process (`adopt`): the
        same refusals, then the work runs here, on the calling thread, and the job is finished when this returns. It is
        `refresh`, never `current`: `scan_lock` holds only while no job is running."""
        with self._mutex:
            if self.refresh is not None and not self.refresh.done.is_set():
                raise Busy("Your playlists are being read already.", "busy")
            if self.sync_running():
                raise Busy(words.SYNC_READING, "busy", reason="sync_running")
            job = self.refresh = self._new("refresh", None)
            if self.inline is None:
                threading.Thread(target=self._run, args=(job, work, False), name=f"hub-refresh-{job.id}",
                                 daemon=True).start()
        if self.inline is not None:
            self._run(job, work, False)  # outside the mutex: the work takes it again (scan_lock)
        return job

    def start_sign_in(self, kind: str, work: Callable[[JobContext], dict | None]) -> Job:
        """A sign-in through the browser (spec settings-setup §13): it waits up to minutes for the user, so it runs
        beside the write jobs, without the engine lock and without keeping the Mac awake. One at a time; its settings
        save takes the lock for a moment (lock_briefly). Adopted by a worker process (`adopt`): the same refusal, then the
        work runs here, on the calling thread, and the job is finished when this returns (a person job of the command
        line: its record shows `step:sign_in` while it waits). It is `sign_in`, never `current`."""
        with self._mutex:
            if self.sign_in is not None and not self.sign_in.done.is_set():
                raise Busy("A sign-in is already waiting for the browser.", "busy")
            job = self.sign_in = self._new(kind, None)
            if self.inline is None:
                threading.Thread(target=self._run, args=(job, work, False), name=f"hub-sign-in-{job.id}",
                                 daemon=True).start()
        if self.inline is not None:
            self._run(job, work, False)  # outside the mutex: the work takes it again (lock_briefly)
        return job

    def stop_sign_in(self) -> bool:
        job = self.sign_in
        if job is None or job.done.is_set():
            return False
        job.token.cancel()
        return True

    def stop(self) -> bool:
        job = self.running()
        if job is None:
            return False
        job.token.cancel()
        return True

    def stop_refresh(self) -> bool:
        """Ends the read at once, even while its thread still waits for one slow Spotify request: the job counts as
        stopped right away, and whatever that thread sends or returns later is dropped (refresh_work stores nothing
        once the token is cancelled). Write jobs are never let go like this: they hold the lock until they end."""
        job = self.refresh
        if job is None or job.done.is_set():
            return False
        job.token.cancel()
        self._finish(job, False, *problem_of(Cancelled()), None)
        return True

    def wait(self, timeout: float | None = None) -> bool:
        job = self.current
        return job is None or job.done.wait(timeout)

    def refresh_running(self) -> bool:
        job = self.refresh
        return job is not None and not job.done.is_set()

    def status(self) -> dict:
        job, sign_in = self.current, self.sign_in
        blocks, holder = self.tell_blocks()  # one look: `console_running`, `console` and `blocks` never disagree
        return {"job": job.snapshot() if job else None,
                "sign_in": sign_in.snapshot() if sign_in else None,
                "refresh_running": self.refresh_running(),
                "console_running": holder is not None, "console": holder, "blocks": blocks}

    def tell_blocks(self, listing: Sequence[Mapping] | None = None) -> tuple[dict, dict | None]:
        """What the running jobs keep from starting (`blocks_of`) and the holder it was asked with (`console_holder`);
        `BlocksChanged` goes out when the answer is another than the last one sent. The one place that asks, compares and
        sends, under `_telling`, so an older answer never follows a newer one. `listing`: `_listing`'s answer, read under
        `_telling` too.

        Nothing goes out from a worker (the event is the window's alone; what a worker emits is the job's file), nor while
        a job of this process has not said `JobStarted` yet: its thread asks again right after."""
        with self._telling:
            holder = self.console_holder()
            own, sign_in = self.running(), self.sign_in
            blocks = blocks_of(own.kind if own else None, holder, self.sync_running(listing),
                               sign_in is not None and not self._ended(sign_in))
            if self.inline is None and not self._unannounced() and blocks != self._blocks_told:
                self._blocks_told = blocks
                self.emit(BlocksChanged(blocks))
            return blocks, holder

    def _unannounced(self) -> bool:
        """Whether a job of this process that counts for `blocks_of` has started and not said `JobStarted` yet."""
        return any(job is not None and not self._ended(job) and not job.announced
                   for job in (self.current, self.sign_in))

    def _say_blocks(self) -> None:
        """`tell_blocks` beside a job's start and end: a look that fails never fails the job (the watch asks again). A
        worker doesn't ask: it has no window to tell, and the ask may probe the library lock, in another job's way."""
        if self.inline is not None:
            return
        try:
            self.tell_blocks()
        except Exception:  # noqa: BLE001
            log.warning("what the running jobs keep from starting could not be asked", exc_info=True)

    def _job_emit(self, job: Job) -> Emit:
        def emit(event: object) -> None:  # like HubEvents.emit: never raises into the engine
            if job.done.is_set():  # a stopped read whose thread is still finishing a request
                return
            try:
                job.record(event)
            except Exception:
                return
            if job.writer is not None:  # the job's own files (a registered job); neither raises into the engine
                job.writer.emit(event)
                try:
                    job.reducer(event)
                except Exception:  # noqa: BLE001
                    pass
            self.emit(event)
        return emit

    def _apply_leftover_logins(self) -> None:
        """Applies the login saves a job left in its folder when it died before it could (`login_stage`, issue 42): at
        every start of a write job, in the window and in a worker alike. Waits briefly for the support lock, for the
        first folder only: once one stayed busy the rest only try once, so a held lock costs a start one wait, not one
        per folder. Never raises, a failure never stops the start."""
        if self.registry is None:
            return
        try:
            wait = library.SUPPORT_WAIT_S
            for files in self.registry.unapplied_logins():
                if not login_stage.apply(files.support, files.dir, wait):
                    wait = 0
        except Exception:  # noqa: BLE001
            log.warning("login saves a job left behind could not be applied", exc_info=True)

    def _at_lock(self) -> None:
        """A write job has the lock: the hub's `on_locked` hook runs (it records the warning signs that waited for the
        lock). Never fails the job."""
        if self.on_locked is not None:
            try:
                self.on_locked()
            except Exception:  # noqa: BLE001
                log.warning("the hook at the start of a write job failed", exc_info=True)

    def _run(self, job: Job, work, write: bool, hold_library: bool = True) -> None:
        """The job's thread (the worker's main thread): a registered job holds its `alive` lock from here to the end, which
        is after its `result.json` and `status: done` (`_finish`)."""
        if job.files is None:
            self._work(job, work, write, hold_library)
        else:
            with job.files.alive():
                self._work(job, work, write, hold_library)

    def _work(self, job: Job, work, write: bool, hold_library: bool) -> None:
        emit = self._job_emit(job)
        emit(JobStarted(job.id, job.kind, job.track_id, job.batch_kind))
        job.announced = True
        self._say_blocks()  # after `JobStarted`
        ok, problem, message, result, service = True, None, "", None, None
        ctx = JobContext(job.id, job.kind, job.token, emit, set_person_steps=self._person_steps_of(job))
        try:
            if write:
                files = self.inline or job.files  # the registry says whether it has the library
                holds_library = hold_library and self.lock is not None
                lock = library.run_lock(self.lock) if holds_library else nullcontext()
                # a job that holds the library saves no login file under the support lock (lock order: support first,
                # issue 42): its saves wait in its folder and are applied once it has let go of the library, whatever
                # the outcome, and before the job is finished (a `job wait` that sees `done` sees them applied)
                stage = login_stage.staging(files.support, files.dir) if holds_library and files is not None else nullcontext()
                try:
                    with lock, self.keep_awake("Discjockey is changing your library"):
                        self._holder.on, self._holder.job = hold_library, job
                        try:
                            if files is not None:
                                files.update(status="running", kind=job.kind, library_lock=holds_library)
                            if hold_library:
                                self._at_lock()
                            with stage:
                                result = work(ctx)
                        finally:
                            self._holder.on, self._holder.job = False, None
                finally:
                    if holds_library and files is not None:
                        login_stage.apply(files.support, files.dir, library.SUPPORT_LOGIN_WAIT_S)
            else:
                files = self.inline or job.files
                if files is not None:  # an adopted job's record says it runs, as a write's, and that it holds no library
                    files.update(status="running", kind=job.kind, library_lock=False)  # (a refresh's scan marks it while it scans)
                self._holder.files = files  # this thread's `scan_lock` says in that record that it holds the library
                try:
                    result = work(ctx)
                finally:
                    self._holder.files = None
            message = ctx.message
        except BaseException as e:  # noqa: BLE001 - every outcome becomes a JobFinished for the window
            ok = False
            job.error = e
            problem, message = problem_of(e)
            if isinstance(e, LockHeld):  # taken since the start's look: named as a refused start names it
                message = console_text(self._foreign_holder())
            service = service_of(e)
            result = ctx.failed_result
            if problem == "crashed":
                traceback.print_exc()  # for whoever looks at the terminal; the window gets the plain message
        self._finish(job, ok, problem, message, result, service)

    def _person_steps_of(self, job: Job) -> Callable[[list[dict]], None]:
        """`JobContext.set_person_steps` for `job`: its registry record's, when it has one. A record that cannot be written
        never fails the job: the steps only inform."""
        files = self.inline or job.files

        def set_steps(steps: list[dict]) -> None:
            if files is None:
                return
            try:
                files.set_person_steps(steps)
                files.flush()
            except Exception:  # noqa: BLE001  the registry only informs
                log.warning("the registry could not say what the person has to do", exc_info=True)
        return set_steps

    def _finish(self, job: Job, ok: bool, problem: str | None, message: str, result: dict | None,
                service: str | None = None) -> bool:
        """The job's one JobFinished. False if it had finished already (a refresh that Stop let go)."""
        with job.finishing:
            if job.done.is_set():
                return False
            finished = JobFinished(job.id, job.kind, ok, problem, message, result, service)
            try:
                job.finished = event_dict(finished)
            except Exception:
                finished = JobFinished(job.id, job.kind, ok, problem, message, None, service)
                job.finished = event_dict(finished)
            if job.files is not None:
                self._end_files(job, finished)  # before `done`: whoever sees the job ended finds its files complete
            shapes.note_result(job.kind, finished.result)  # test mode only (also a not-ok end's result must fit); before `done`, so it is never late
            self.last_ended[job.kind] = job.finished  # before `done`, so a read that sees the job ended also finds its end
            # `BlocksChanged` before `JobFinished`: what runs on a job's end finds the buttons free. No other thread asks
            # between this answer and `done`: it would still count the job, and send that after it
            with self._telling:
                self._ending.job = job
                try:
                    self._say_blocks()
                finally:
                    self._ending.job = None
                job.done.set()
        self.emit(finished)
        return True

    def _end_files(self, job: Job, finished: JobFinished) -> None:
        """The end of a registered job, in the registry's order (design §6.3 step 5): the events file is closed, then
        `result.json`, then `status: done`; the `alive` lock is let go when the job's thread leaves `_run`. Never
        fails the job."""
        files = job.files
        try:
            job.writer.emit(finished)
            job.writer.close()
            files.write_result(self._envelope_of(job, finished))
            files.update(status="done", ended=self.now().astimezone().isoformat(timespec="seconds"))
        except Exception:  # noqa: BLE001
            log.warning("the end of a job could not be written to the registry", exc_info=True)

    def _envelope_of(self, job: Job, finished: JobFinished) -> Mapping:
        if self.on_finished is not None:
            return self.on_finished(job)
        command = (job.files.state().get("command") or "") if job.files is not None else ""
        if finished.ok:  # a `Jobs` without a `HubApi` around it: the plain envelope
            return outcomes.envelope(command, "ok", message=finished.message or None, data=finished.result, job=job.id)
        fields = outcomes.problem_fields(finished.problem or "crashed", job.error)
        return outcomes.envelope(command, fields["outcome"], reason=fields["reason"], message=finished.message,
                                 data={**(finished.result or {}), **(fields["data"] or {})} or None, next=fields["next"],
                                 person_steps=fields["person_steps"], job=job.id)

    # --- other processes' jobs (design §6.6): the registry, once a second; the lock probe for a holder it doesn't know ---

    def watch_registry(self, interval: float = 1.0) -> None:
        def loop() -> None:
            while True:
                try:
                    self._look()
                except Exception:  # noqa: BLE001  a look that fails is the next look's to do again
                    log.warning("the registry watch could not look", exc_info=True)
                if self._closed.wait(interval):
                    return

        self._watch = threading.Thread(target=loop, name="hub-registry-watch", daemon=True)
        self._watch.start()

    def _look(self) -> None:
        """One look at the registry: the foreign holder of the library lock (`ConsoleBusy` when what it says changed),
        what the running jobs keep from starting (`BlocksChanged`, before the ends below) and the foreign jobs that ended
        since the last look (`JobFinished`, as for the window's own jobs)."""
        with self._telling:  # from the listing to the event: an answer from an older listing never follows a newer one
            listing = self._listing()  # one for both questions: who holds the library, and whether a sync runs
            states = self.foreign_states(listing)
            holder = self._holder_of(states)
            shown = holder or (self._unnamed_holder() if self._console_probe() else {})  # {}: nothing holds the library
            tell = (bool(shown), shown.get("job"), shown.get("kind"), shown.get("line"))  # the words follow from these
            self._holder_seen, self._looked = holder, True
            self.tell_blocks(listing)
        by_id = {s["id"]: s for s in states if s.get("id")}
        ended = [(before, by_id.get(job_id)) for job_id, before in self._foreign.items()
                 if job_id not in self.own_ids and (by_id.get(job_id) is None or by_id[job_id].get("status") not in registry.ACTIVE)]
        self._foreign = {job_id: s for job_id, s in by_id.items() if s.get("status") in registry.ACTIVE}
        self._settled.update(s["id"] for s in listing if s.get("id") and s.get("status") not in registry.ACTIVE)
        for before, now in ended:
            self._foreign_ended(before, now)
        if tell != self._told:
            self._told = tell
            self.emit(ConsoleBusy(*tell, shown.get("text"), shown.get("where"), shown.get("sentence_text")))

    def _foreign_ended(self, before: Mapping, now: Mapping | None) -> None:
        """A foreign job seen active at the last look is done, lost or gone: the window's `JobFinished` for it, built
        from its `result.json`. A `refresh` ending while this process's own refresh runs says nothing (the window's
        reader is not told by job id: its own end re-reads)."""
        kind = before.get("kind") or ""
        if kind == "refresh" and self.refresh is not None and not self.refresh.done.is_set():
            return
        job_id = before["id"]
        files = registry.JobFiles(self.registry.root / job_id) if now is not None else None
        event = finished_of(job_id, kind, files)
        self.emit(event)

    @property
    def closed(self) -> threading.Event:
        """Set once the window is gone (watchers stop)."""
        return self._closed

    def close(self) -> None:
        self.stop_refresh()  # a read or a sign-in still running ends as `stopped`, not as `lost` (its lock goes with us)
        sign_in = self.sign_in
        if sign_in is not None and not sign_in.done.is_set():
            sign_in.token.cancel()
            self._finish(sign_in, False, *problem_of(Cancelled()), None)
        self._closed.set()
        if self._watch is not None:
            self._watch.join(2)


# --- the preview and the sync (spec 6.3) ---

class PreviewStore:
    """What only the window remembers of the playlists' reads: that it has started its one automatic read of this
    session (claim_auto_read; `HubApi._auto_lock` guards it). The read itself, its problem and the plan live in
    library.db (the stored read) and in `HubApi._plan`'s derivation of it."""

    def __init__(self) -> None:
        self.auto_read = False  # the hub has started its one automatic read of this session


def refresh_work(paths: Paths, now: Callable[[], datetime] = datetime.now,
                 infos: dict | None = None, lock: Callable[[], AbstractContextManager[bool]] = run.lock_held):
    """A playlists read: run.prepare(read_only=True). Changes no music file, report or download; it scans Library/ into
    library.db first when `lock()` gets the library lock (Jobs.scan_lock), else it plans on the last scan. The read
    stores itself (`run.prepare`); one that fails with a SetupProblem stores its problem too, beside the last good
    tracks (a stopped one stores nothing). With `infos` (a dict the read fills), also reads each playlist's name,
    owner and cover for the playlist page and stores what it found (a failure there is not a problem). The result
    names the stored read (`read_id`, `read:<n>`). A read that could not be stored (library.db busy or not there yet)
    ends `failed`: the plan is derived from the stored read, so without it the page would show no preview."""
    def work(ctx: JobContext) -> dict:
        started = datetime.now()  # the clock `prepare` stamps its reads with: the stored reads' order is by start
        try:
            prep = run.prepare(paths, read_only=True, emit=ctx.emit, token=ctx.token, lock=lock,
                               want_info=infos is not None)
        except run.SetupProblem as e:
            message = hub_message(e.kind, str(e), e.service)
            if not ctx.token.cancelled:
                run.store_read(paths, StoredRead("sync", started, [], None, [], e.kind, e.service, message), keep=None)
            raise
        if prep.read_id is None:  # the plan lives in the stored read: one that could not be stored leaves no plan
            raise OpProblem("Your playlists were read, but the read could not be saved just now (the library was busy). "
                            "Read them again.", "failed")
        ctx.token.check()
        if infos is not None:
            # a source that learned the playlist's page while reading its tracks (Qobuz) has told us already: asking
            # it again would mean a second login (spec D3: one login per read)
            known = {fp.line.ref: fp.info for fp in prep.fetched if fp.info is not None}
            infos.update(known)
            signs: list[tuple[str, str, str]] = []  # a warning sign met by a Liked music read (recorded as a download's)
            gone: set[str] = set()  # playlists that turned unreadable: what was stored of them goes too
            try:
                read_infos(paths, [line.ref for line in prep.lines if line.ref not in known], infos, ctx.token,
                           run.paused_now(paths, prep.state, date.today()), lambda *sign: signs.append(sign), gone)
            finally:  # what was found stands, also when the read of the rest was stopped or failed
                run.store_infos(paths, infos, now(), drop=gone)
                if signs:
                    run.record_signs(paths, prep.state, signs, lock, True)
        return {"actions": len(prep.plan.actions), "read_id": db.read_label(prep.read_id)}
    return work


def read_infos(paths: Paths, refs: list[str], infos: dict, token: CancelToken,
               paused: frozenset[str] = frozenset(),
               on_signal: Callable[[str, str, str], None] | None = None, dropped: set[str] | None = None) -> None:
    """Fills `infos` (playlist ref -> PlaylistInfo) through each service's reader (sources.read_infos); `dropped`
    gets the refs of playlists the service now says it can't show."""
    sources.read_infos(paths, refs, infos, token, paused, on_signal, dropped)


def sync_work(paths: Paths, planned: Mapping[str, tuple[str, str, str]], selected: Sequence[str],
              now: Callable[[], datetime] = datetime.now, rekordbox: dict | None = None, *,
              pacer: Callable = SharedPacer):
    """A sync from a plan (issue 39 phase 2): a fresh plan (recovery, .tmp cleanup, new Spotify read), only the actions
    of the plan the user chose, filtered before open_qobuz; nothing left -> finish_quietly. `planned`: the plan's actions
    by their ids (`run.action_ids`) as `(kind, track_id, to_dir)` (`run.action_key`), the plan the person saw
    (`plan_store`); `selected`: the ids of those the sync runs, each one of `planned`. An action the fresh plan has that
    the plan did not is left for the next sync and listed by its id in the fresh plan (`new_since_plan`). Nothing is
    planned again afterwards: the run's own read stored itself (`run.prepare`), so the next plan is derived from it and
    the library as the run left it, and the Sync page shows what is really left without reading Spotify again.

    Auto-upgrade (issue 33 stage C): both ways a sync ends (`execute` after the actions, `finish_quietly` when there
    were none) get the job's Stop token and `rekordbox`, the hub's services for the phase (`running`, `place`,
    `compare`, `now`: HubApi._rekordbox_services; None: the real ones), so Stop reaches a quiet sync's phase too and a
    test's fake rekordbox is the one the phase asks. `pacer`: `(support, emit, token)` -> the run's pacer (HubApi's
    `Services.pacer`: tests give one that never waits)."""
    previewed = set(planned.values())
    ticked = {planned[act] for act in selected}

    def work(ctx: JobContext) -> dict:
        started = now()
        prep, new_since = None, []
        step = "reading your playlists and working out the plan"

        def outcome(code: int, report: Path) -> dict:
            return {"exit_code": code, "report": str(report), "actions": len(prep.plan.actions) if prep else 0,
                    "new_since_plan": new_since}

        try:
            prep = run.prepare(paths, emit=ctx.emit, token=ctx.token)
            fresh = run.action_ids(prep)
            new_since = [fresh[key] for a in prep.plan.actions if (key := run.action_key(a)) not in previewed]
            where = run.folder_names(prep)
            run.select_actions(prep, previewed, ticked, where)
            if not prep.plan.actions:
                step = "saving the results"
                code, report = run.finish_quietly(prep, emit=ctx.emit, token=ctx.token, rekordbox=rekordbox,
                                                  where=where)
                ctx.emit(ev.RunFinished(code, str(report), prep.log.kind))
            else:
                step = "signing in to Qobuz"
                qobuz_source = run.open_qobuz(prep)
                code, report = run.execute(prep, qobuz_source, emit=ctx.emit, token=ctx.token, where=where,
                                           rekordbox=rekordbox, pacer=pacer(paths.support, ctx.emit, ctx.token))
        except run.RunCrashed as e:  # execute filed the run with its crash note and sent RunFinished
            ctx.failed_result = outcome(1, e.report)
            raise
        except Exception as e:
            if problem_of(e)[0] != "crashed":  # a setup problem, offline, ...: not a crash, nothing to file
                raise
            log = prep.log if prep else rep.RunLog(started)
            try:
                report = rep.write_crash(paths, log, now(), step, e)
            except OSError:  # reports/ can't be written: the crash itself is what the window shows
                raise e from None
            ctx.emit(ev.RunFinished(1, str(report), log.kind, crashed=True))
            ctx.failed_result = outcome(1, report)
            raise run.RunCrashed(e, report) from e
        return outcome(code, report)
    return work


# --- the import of the user's own music, and the answers to its questions (plan library stage 4, D4, D6, D14) ---

def import_work(paths: Paths, plan: Callable[[], run.Prepared | None], now: Callable[[], datetime] = datetime.now, *,
                folder: Path | str | None = None, on_stopped: Callable[[], None] | None = None):
    """The import as a write job (kind "import"): `folder` is watched first (Add folder: folders.add; it was checked
    by the caller and db refuses it again if it changed), then importer.run_import works through every file waiting.
    Its last phase links the playlists (D6) from the plan derived from the stored read (`plan`), or from a read of its
    own when there is none yet; the next plan is derived on the linked library (the To-do questions and the Sync counts
    are right at once). A Stop ends it ImportStopped: JobFinished.result is the import as far as it went, `stopped` true,
    and `on_stopped` tells the hub that the import must not start by itself again (the stop is kept in library.db until Continue import, D14). The result of
    a finished one is ImportResult as a dict; JobFinished.message is W6's line ("Imported 3 files.")."""
    def work(ctx: JobContext) -> dict:
        if folder is not None:
            folders.add(paths, folder, now())

        def link() -> str | None:
            try:
                prep = plan() or run.prepare(paths, emit=ctx.emit, token=ctx.token)
            except (run.SetupProblem, library.StateError, settings.SettingsError):
                prep = None  # link_playlists tries once more and words why it couldn't (W11)
            return importer.link_playlists(paths, prep, emit=ctx.emit, token=ctx.token)

        try:
            result = importer.run_import(paths, emit=ctx.emit, token=ctx.token, link=link)
        except importer.ImportStopped as stopped:
            ctx.failed_result = asdict(stopped.result)
            if on_stopped is not None:
                on_stopped()
            raise
        ctx.message = importer.result_words(result)
        return asdict(result)
    return work
