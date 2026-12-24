"""`history` (issue 39, design §5.3, §7.4): what changed and what can be undone, as one list. Runs, batches (AIFF and
moves) and the single steps of the operations log are put in one order, newest first, and each carries the command that
undoes it or the words that say why none does. Pure: `CliApi.history` gathers the records and gives them here.

A single step that an AIFF batch made is part of that batch (its record holds the track, the line's time lies between
the batch's start and end, and the operation is one an AIFF batch writes): the batch is listed, the step is not. A move
batch folds nothing: `tidy.py` writes no operations-log line.

An undo is offered as a command only when the catalogue has built it (`built`): one that is still planned says so
(`words.UNDO_NOT_YET`), so a later phase's verb appears in `history` by itself when it lands. Nor is the opposite of a
switch offered for a song that command would refuse or skip.

A line of the operations log with a `group` (`ops.log_change`: a change to playlists.txt, or to the settings) is a step
of its own: its text is its message, its undo the words the line holds. A line whose `did` (the command that made it)
is the undo of the newest open line of its group is that line's undo: the pair is closed (the reversed line says it
is undone, and neither blocks an older line), so the undos of several changes can be run one after the other, newest
first. Only the newest open line of a group offers the undo, and so does the newest line of the group when it is an
undo (a redo); a line with a `version` (playlists) only while the group's file is as that line left it (`current`),
and the offered command carries the version it was offered for (`GUARD`), so a change made in between is never
overwritten. A `settings` line has no version: it skips both, and says the value wanted (the last write wins)."""
from __future__ import annotations

import shlex
from collections.abc import Callable, Collection, Mapping, Sequence
from datetime import UTC, datetime
from typing import NamedTuple

from .. import batches as batch_rule, folders, playlists_file as pf, report, settings, words
from ..upgrades import can_undo
from . import since as since_mod, views

# The operations `track undo` puts back: one step of a song that `can_undo` still allows, when it is the song's latest.
_TRACK_UNDO = frozenset(("upgrade_same_track", "upgrade_add_new", "upgrade_place", "aiff_convert", "aiff_rename"))
# The steps whose undo is the opposite switch: `operation -> (method, command)` of the command that does it.
_SWITCHES = {"never download": ("never_download", "track download"), "download allowed": ("never_download", "track never"),
             "hide": ("hide", "track unhide"), "unhide": ("hide", "track hide")}
# `download again` is also the name an old writer logged for a song allowed to download again (`never_download(never=False)`
# wrote it with the message "download again", before the missing-file steps used the name with a sentence).
_OLD_DOWNLOAD_ALLOWED = ("download again", "download again")
# The steps nothing undoes, with the words that say why.
_CANT = {
    "upgrade_discard": words.DISCARD_CANT,
    "undo_upgrade": words.WAS_UNDO, "undo_convert": words.WAS_UNDO, "undo_rename": words.WAS_UNDO,
    "rekordbox_checked": words.CHECKED_CANT,
    folders.SUPERSEDE: words.SUPERSEDED_CANT,
    "download again": words.DOWNLOAD_CANT,
    "don't want": words.DONT_WANT_CANT,
    "moved to the Trash": words.TRASH_CANT,
    "add_bought_file": words.NEW_VERSION_CANT, "use_candidate": words.NEW_VERSION_CANT, "use_link": words.NEW_VERSION_CANT,
    "reject_current": words.UNKNOWN_CANT,
}
# Every operation name the code writes to the log (tests/test_hub_history.py pins this against the writers). The
# changes of a group (`ops.log_change`) carry their undo in the line itself.
OPERATIONS = (_TRACK_UNDO | _SWITCHES.keys() | _CANT.keys()
              | {*pf.LOGGED.values(), pf.SAVED, pf.LIKED_ADDED, *settings.LOGGED.values()})
# What an AIFF batch writes to the log: its steps are folded into the batch.
_BATCH_STEPS = frozenset((*batch_rule.OPERATIONS.values(), *batch_rule.UNDO_OPERATIONS.values()))
_EPOCH = datetime.fromtimestamp(0, UTC)

# `built(method, command)`: whether the catalogue has the command built; `method` None asks about the command alone (the
# undo words of a group's line name no method).
Built = Callable[[str | None, str], bool]
# The flag that keeps a group's undo to the file it was offered for: `--if-version <version>` on the command line.
GUARD = {"playlists": "--if-version"}


def entries(runs: Sequence[Mapping], batches: Sequence[Mapping], operations: Sequence[tuple[int, Mapping]], *,
            tracks: Mapping[str, Mapping], batch_tracks: Mapping[int, Collection[str]],
            batch_actions: Mapping[int, Collection[str]], move_undoable: Mapping[int, int],
            finished_order: Mapping[str, int], built: Built, can_never: Callable[[str], bool], now: datetime,
            since: str | None, current: Mapping[str, str] | None = None) -> list[dict]:
    """Every run, batch and single step from `since` on, newest first (equal times: runs, then batches, then steps, a
    step of a later log line first). `runs`: `views.runs` rows; `batches`: `batches` rows of both kinds; `operations`:
    `(line number, line)` of the operations log, the numbering of `finished_order` (track -> the line of its latest
    finished upgrade step); `tracks`: the library's records; `batch_tracks`: each AIFF batch's songs, by its number;
    `batch_actions`: the actions of each AIFF batch's items, by its number; `move_undoable`: how many moves an undo could
    still make, by each move batch's number (`BatchRow.undoable`);
    `built(method, command)`: whether the catalogue has that command (not planned); `can_never(track)`: whether `track
    never` can take the song now (asked only for a line that would offer it); `since`: an ISO time or None."""
    out = [_run(r) for r in runs if since_mod.after(r["started"], since)]
    out += [_batch(b, built, batch_actions.get(b["batch"], ()), move_undoable) for b in batches
            if since_mod.after(b["started"], since)]
    spans = _spans(batches, batch_tracks, now)
    undone, latest_switch, changes = _undone_steps(operations), _latest_switches(operations), _changes(operations)
    for n, op in sorted(operations, key=lambda numbered: numbered[0], reverse=True):
        if op.get("result") == "done" and since_mod.after(op.get("time"), since) and not _folded(op, spans):
            out.append(_step(n, op, tracks, finished_order, built, can_never, undone, latest_switch, changes,
                             current or {}))
    return sorted(out, key=lambda e: _moment(e["at"]), reverse=True)


def _step_name(op: Mapping) -> str:
    """The operation of a logged step; the old writer's `download again` (a song allowed to download again) is
    `download allowed`."""
    name = op.get("operation", "")
    return "download allowed" if (name, op.get("message")) == _OLD_DOWNLOAD_ALLOWED else name


def _undone_steps(operations: Sequence[tuple[int, Mapping]]) -> set[int]:
    """The line numbers of the upgrade steps a later undo put back: per song, an undo (`undo_upgrade`, ...) undoes the
    step before it that no undo has taken yet, the latest first."""
    undoing = frozenset(batch_rule.UNDO_OPERATIONS.values())
    open_steps: dict[str, list[int]] = {}
    undone: set[int] = set()
    for n, op in sorted(operations, key=lambda numbered: numbered[0]):
        track_id = op.get("track_id")
        if op.get("result") != "done" or not track_id:
            continue
        if op.get("operation") in _TRACK_UNDO:
            open_steps.setdefault(track_id, []).append(n)
        elif op.get("operation") in undoing and open_steps.get(track_id):
            undone.add(open_steps[track_id].pop())
    return undone


def _latest_switches(operations: Sequence[tuple[int, Mapping]]) -> dict[tuple[str, str], int]:
    """`(song, switch) -> line` of the song's latest done step of each switch (hide and unhide are one switch, never
    download and download allowed another): an earlier step of a switch is undone by nothing, the later one came after."""
    latest: dict[tuple[str, str], int] = {}
    for n, op in sorted(operations, key=lambda numbered: numbered[0]):
        found = _SWITCHES.get(_step_name(op))
        if op.get("result") == "done" and op.get("track_id") and found:
            latest[(op["track_id"], found[0])] = n
    return latest


class Changes(NamedTuple):
    """Which lines of the groups of changes (`ops.log_change`) can still be undone, from the whole log (whatever `since`
    says): a line before them is no longer the one to undo."""
    open: Mapping[str, int]  # group -> the newest line no undo has closed: the one whose undo is offered
    newest: Mapping[str, int]  # group -> the newest line, an undo or not: an undo there is offered too (a redo)
    closed: Collection[int]  # the lines an undo reversed


def _changes(operations: Sequence[tuple[int, Mapping]]) -> Changes:
    """Walks each group's lines oldest first with a stack of the open ones: a line whose `did` is the `undo` of the
    stack's top reverses it (it is popped and closed, the undo line itself is no open line); any other line is a new
    open one. An undo of an undo is such another line: it is a change like any, and the line the first undo closed
    stays closed."""
    stacks: dict[str, list[tuple[int, Mapping]]] = {}
    newest: dict[str, int] = {}
    closed: set[int] = set()
    for n, op in sorted(operations, key=lambda numbered: numbered[0]):
        group = op.get("group")
        if op.get("result") != "done" or not group:
            continue
        newest[group] = n
        stack = stacks.setdefault(group, [])
        if op.get("did") and stack and stack[-1][1].get("undo") == op["did"]:
            closed.add(stack.pop()[0])
        else:
            stack.append((n, op))
    return Changes({group: stack[-1][0] for group, stack in stacks.items() if stack}, newest, closed)


def _moment(at: str | None) -> datetime:
    """`at` as an aware time (no zone is local); a stamp that cannot be read comes first in time."""
    try:
        return datetime.fromisoformat(at).astimezone()
    except (TypeError, ValueError):
        return _EPOCH


def _entry(kind: str, id_: str | None, at: str, text: str, undo: str | None, cant_text: str | None, *,
           track_id: str | None = None, artist: str | None = None, title: str | None = None) -> dict:
    return {"kind": kind, "id": id_, "at": at, "text": text, "undo": undo, "cant_text": cant_text, "track_id": track_id,
            "artist": artist, "title": title}


def _command(built: Built, method: str, command: str, argument: str) -> tuple[str | None, str | None]:
    """`(undo, cant_text)` of a command that undoes something: the line to type when the catalogue has it, else the
    words that say it comes later."""
    line = f"{command} {shlex.quote(argument)}"
    if built(method, command):
        return line, None
    return None, words.UNDO_NOT_YET.format(command=line)


def _run(r: Mapping) -> dict:
    counts = r["counts"]
    line = (r.get("auto_upgrade") or {}).get("line") or words.HISTORY_RUN_NOTHING
    kind = r["kind"] if r["kind"] in words.HISTORY_RUN else report.SYNC  # a kind this version does not know reads as a sync
    text = words.HISTORY_RUN[kind].format(line=line, **counts)
    cant = words.RUN_CANT_AUTO if kind == report.AUTO_UPGRADE_ONLY else words.RUN_CANT
    return _entry("run", r["id"], r["started"] or "", text, None, cant)


def _batch(b: Mapping, built: Built, actions: Collection[str], move_undoable: Mapping[int, int]) -> dict:
    if b["kind"] == "aiff":
        what = views.batch_how(b["started_by"], b["what"], actions) or words.HISTORY_AIFF.get(b["what"], b["what"])
        text = words.HISTORY_AIFF_DONE.format(what=what, done=b["done"], total=b["total"])
        method = "batch_undo"
    else:
        text = f"{b['what']} · {views.moves_summary(b['done'], b['skipped'])}"
        method = "undo_moves"
    undo, cant = _batch_undo(b, method, built, move_undoable)
    return _entry("batch", b["id"], b["started"], text, undo, cant)


def _batch_undo(b: Mapping, method: str, built: Built,
                move_undoable: Mapping[int, int]) -> tuple[str | None, str | None]:
    """The undo of a batch, or why it has none. Its `done` counts the items still done: a batch that is all undone
    has none left. A move batch whose files moved again has done moves but `move_undoable` 0: the window's "Nothing
    left to undo"."""
    if b["state"] == "running":
        return None, words.STILL_RUNNING
    if b["started_by"] == "undo":
        return None, words.WAS_UNDO
    if b["undone_by"] is not None:
        return None, words.UNDONE_BY.format(id=b["undone_by"])
    if not b["done"]:
        return None, words.UNDONE if b["undone"] else words.NOTHING_DONE
    if b["kind"] == "moves" and not move_undoable.get(b["batch"]):
        return None, words.NOTHING_LEFT
    return _command(built, method, "batch undo", b["id"])


def _spans(batches: Sequence[Mapping], batch_tracks: Mapping[int, Collection[str]],
           now: datetime) -> list[tuple[datetime, datetime, Collection[str]]]:
    """Each AIFF batch's time from its start (to the second, as the log's lines are) to its end (a batch that has none:
    now), with its songs."""
    return [(_moment(b["started"]).replace(microsecond=0), _moment(b["ended"]) if b["ended"] else now.astimezone(),
             batch_tracks.get(b["batch"], ())) for b in batches if b["kind"] == "aiff"]


def _folded(op: Mapping, spans: Sequence[tuple[datetime, datetime, Collection[str]]]) -> bool:
    """Whether an AIFF batch made this step: one of its songs, an operation a batch writes, inside its time."""
    if op.get("operation") not in _BATCH_STEPS or not op.get("track_id"):
        return False
    when = _moment(op.get("time"))
    return any(start <= when <= end and op["track_id"] in held for start, end, held in spans)


def _step(n: int, op: Mapping, tracks: Mapping[str, Mapping], finished_order: Mapping[str, int],
          built: Built, can_never: Callable[[str], bool], undone: Collection[int],
          latest_switch: Mapping[tuple[str, str], int], changes: Changes, current: Mapping[str, str]) -> dict:
    name = _step_name(op)
    artist, title = op.get("artist"), op.get("title")
    said = words.OPERATION_WORDS.get(name, name)
    track_id = op.get("track_id") or None
    if op.get("group"):
        text = op.get("message") or said
        undo, cant = _change_undo(n, op, built, changes, current)
        return _entry("operation", None, op.get("time") or "", text, undo, cant)
    song = " - ".join(part for part in (artist, title) if part)  # an own song without an artist has its title alone
    text = f"{song}: {said}" if song else said
    undo, cant = _step_undo(name, n, track_id, tracks, finished_order, built, can_never, undone, latest_switch)
    return _entry("operation", None, op.get("time") or "", text, undo, cant, track_id=track_id, artist=artist, title=title)


def _step_undo(name: str, n: int, track_id: str | None, tracks: Mapping[str, Mapping],
               finished_order: Mapping[str, int], built: Built, can_never: Callable[[str], bool],
               undone: Collection[int], latest_switch: Mapping[tuple[str, str], int]) -> tuple[str | None, str | None]:
    if name in _TRACK_UNDO:
        record = tracks.get(track_id) if track_id else None
        if record is None:
            return None, words.SONG_GONE
        if n in undone:  # before the later-step check: a step undone and done again is still undone
            return None, words.UNDONE
        if finished_order.get(track_id) != n:
            return None, words.LATER_STEP
        if not can_undo(record):
            return None, words.CANT_UNDO_NOW
        return _command(built, "undo_upgrade", "track undo", track_id)
    if name in _SWITCHES:
        method, command = _SWITCHES[name]
        if not track_id:
            return None, words.UNKNOWN_CANT
        if latest_switch.get((track_id, method)) != n:  # the same switch was turned again since
            return None, words.LATER_STEP
        if method == "hide" and track_id not in tracks:  # `track hide` skips a song the library has no record of
            return None, words.SONG_GONE
        if command == "track never" and not can_never(track_id):  # e.g. forgotten, or missing with nothing to leave out
            return None, words.NOT_IN_PLAN
        return _command(built, method, command, track_id)
    return None, _CANT.get(name, words.UNKNOWN_CANT)


def _change_undo(n: int, op: Mapping, built: Built, changes: Changes,
                 current: Mapping[str, str]) -> tuple[str | None, str | None]:
    """The undo of a line of a group of changes, or why it has none: the checks run in this order, the first that fails
    answers."""
    group, undo, version = op["group"], op.get("undo"), op.get("version")
    if (not undo or not isinstance(undo, list) or group not in words.LATER_CHANGE
            or not all(isinstance(word, str) for word in undo)):
        return None, words.UNKNOWN_CANT
    if n in changes.closed:
        return None, words.UNDONE
    if n not in (changes.open.get(group), changes.newest.get(group)):
        return None, words.LATER_CHANGE[group]
    if version is not None and version != current.get(group):
        return None, words.CHANGED_SINCE[group]
    line = [*undo, GUARD[group], version] if group in GUARD and version is not None else list(undo)
    if any(built(None, " ".join(undo[:k])) for k in range(len(undo), 0, -1)):
        return shlex.join(line), None
    return None, words.UNDO_NOT_YET.format(command=shlex.join(line))
