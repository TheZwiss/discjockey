"""Move to Trash (issue 51; plan `docs/2026-12-08-issue51-dont-want-plan.md` §2.5, §2.6, D7–D13): for a song whose file is
there, the file goes to the macOS Trash (Finder's Put Back brings it back; `macos_trash.py` is the only code that does
it) and the song is forgotten exactly as Don't want it forgets it (`forget.py`: its records go, a playlist song goes on
Never download with every token it was known by, its parked better version is deleted). Nothing else of the user's is
touched, and Discjockey never deletes a music file permanently.

The engine decides everything; the hub wraps it (the window and the command line show its words and decide nothing):
- `why_not(e, away, exists, refusal)`: the first reason a song can't go now, else None (pure). `check(root, e, away)` asks
  the disk and `macos_trash.refusal` for the two facts it needs.
- `preview(...)`: the dry run: per song what happens or why not, the confirmation (the files that go, the rekordbox
  note), read-only. rekordbox's collection is read through the one reader the hub gives it (`HubApi._read_rekordbox`),
  never written.
- `run(...)`: files first, records second. The songs that will run are journaled as one pending step (`kind` `trash`:
  `library.journal_op`) before the first file goes; each file is sent one at a time (Stop is looked at between files,
  `finder_refused` ends the run); then the songs whose file went are forgotten in one save that also ends the journal
  entry. A crash in between leaves the step pending: `recover_trash` (called by `library.recover_pending`, which every
  writer runs before any scan, and a scan waits for a pending step) decides each song by the disk, so the user gets what
  they asked for and not songs back in Missing files.
- Put Back is the undo: Discjockey has none of its own. The forget deletes the song's file row, so a file put back is a
  new file to the next scan, which the import makes a song of the user's own at its old place (D12).

Only the song's own file goes (a song has one file row); copies are other songs. A file in an import folder goes too.
"""
from __future__ import annotations

import os
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, TypeVar

from . import forget, library, macos_trash, missing
from .events import BatchProgress, CancelToken, Emit, no_emit
from .library import Paths, Recovered, Waits

if TYPE_CHECKING:  # master opens SQLCipher: only the annotations name it
    from .rekordbox.master import Master

T = TypeVar("T")

# The reasons a song can't go, with their words (plan §2.5). `check_open` says what Don't want it says. `trash_failed`
# carries Finder's own message (`reason_words`).
REASONS = {
    "no_song": missing.NO_SONG,
    "no_file": "This song has no file.",
    "not_here": "Its file isn't there now: choose Don't want it for it.",
    "away": "Its drive isn't connected; plug it in first.",
    "folder_missing": "Its folder isn't found; put it back first.",
    "check_open": missing.REASONS["check_open"],
    macos_trash.NO_TRASH: "Its drive has no Trash, so Discjockey leaves the file alone.",
    macos_trash.FINDER_REFUSED: ("macOS didn't let this app ask Finder to move files to the Trash. Allow it in System "
                                 "Settings › Privacy & Security › Automation, then try again."),
    macos_trash.TRASH_FAILED: "Finder couldn't move it to the Trash: {detail}",
    "stopped": "Stopped before its turn.",
}
STOPPED = "stopped"
NO_DETAIL = "it did not work"  # `trash_failed` when Finder said nothing

# `views.file_state`'s answers that stop a song, as reasons
FILE_STATE_REASON = {"offline": "away", "folder_missing": "folder_missing", "file_missing": "not_here"}

MENU_LABEL = "Move to Trash…"  # the Library right-click item (it asks first, so it has the dots)
WILL = {"never": "Goes to the Trash; never downloaded again", "plain": "Goes to the Trash"}

# The question (plan §4): sentence 1 names what is forgotten, sentence 2 (the playlist songs, Don't want it's words) the
# way back, then always Put Back.
FORGETS_ONE = "Discjockey forgets its song, your answers about it and any better version waiting for it."
FORGETS_MANY = "Discjockey forgets their songs, your answers about them and any better version waiting for them."
PUT_BACK = "Finder's Put Back returns a file to where it was; Discjockey then adds it as a song of your own."

RB_HOLDS_TITLE = "In your rekordbox collection"
RB_HOLDS = ("rekordbox has {what} and will show {them} as missing. Put a file back from the Trash and rekordbox finds it "
            "again with its cues. Removing a track in rekordbox deletes its beat grid and cues.")
RB_UNCHECKED_TITLE = "rekordbox not checked"
RB_UNCHECKED = ("Discjockey couldn't look in rekordbox's collection just now ({why}). If rekordbox uses these files, it "
                "will show them as missing.")

MOVED_TO = "Moved to the Trash"
FINISHED = "Finished an interrupted Move to Trash: forgot {done}."
FINISHED_SOME = "Finished an interrupted Move to Trash: forgot {done} of {total}; the others keep their files."
NOTHING_WENT = "An interrupted Move to Trash had moved no file, so every song stays."
RECOVERED_NOTE = "Finished after an interruption: its file went to the Trash."
JOB_LABEL = "Move to Trash"
OPERATION = "moved to the Trash"  # the operations log's name (words.OPERATION_WORDS, history._CANT)

# What `preview` is given to read rekordbox with: `HubApi._read_rekordbox`, which opens the library read-only under the
# shared reader lock and answers (the `state` / `writing` part, the words that say why nothing was read or None, what
# `reading` returned or None); it never raises.
RekordboxReader = Callable[[Callable[['Master'], T]], tuple[dict, str | None, T | None]]


def reason_words(reason: str, detail: str = "") -> str:
    """The words of a reason; `trash_failed` says Finder's own message (`detail`)."""
    return REASONS[reason].format(detail=detail or NO_DETAIL)


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


# --- the rules ---

def why_not(e: Mapping | None, away: Mapping[str, str], exists: bool, refusal: str | None = None) -> str | None:
    """Why song entry `e` (None: no such song) can't be moved to the Trash now (a `REASONS` key), else None. Pure. The
    first that applies: `no_song`, `no_file`, then what `views.file_state` says of its file (`away` its import folder's
    drive isn't connected, `folder_missing`, `not_here`: the file isn't at its path now, `exists` is the disk's answer,
    and a song whose file is marked missing is never here), `check_open` (an open rekordbox check: its undo store would
    be left behind), then `refusal`, what `macos_trash.refusal` said of the file's drive (`no_trash`)."""
    from .hub import views  # views is the one rule of where a file is; it must not import this module at load
    if e is None:
        return "no_song"
    if not e.get("path"):
        return "no_file"
    where = views.file_state(dict(e), away, exists)
    if where in FILE_STATE_REASON:
        return FILE_STATE_REASON[where]
    if e.get("rekordbox_check"):
        return "check_open"
    return refusal


def check(root: Path, e: Mapping | None, away: Mapping[str, str]) -> str | None:
    """`why_not` with the two facts it needs asked here: whether the file is at its path under `root`, and whether its
    drive has a Trash (`macos_trash.refusal`)."""
    if e is None or not e.get("path"):
        return why_not(e, away, False)
    file = root / e["path"]
    exists = file.is_file()
    return why_not(e, away, exists, macos_trash.refusal(file) if exists else None)


def will_words(never: bool) -> str:
    return WILL["never" if never else "plain"]


# --- the words ---

def summary(n: int, skipped: int = 0, *, done: bool = False) -> str:
    """The one line of the dry run and of the finished job: "Moves 3 files to the Trash; 1 is skipped." / "Moved …";
    "Nothing to move: 2 files are skipped." for none."""
    if not n:
        return f"Nothing to move: {_plural(skipped, 'file is', 'files are')} skipped."
    tail = f"; {skipped} {'is' if skipped == 1 else 'are'} skipped" if skipped else ""
    return f"{'Moved' if done else 'Moves'} {_plural(n, 'file', 'files')} to the Trash{tail}."


def confirm_for(rows: Sequence[Mapping], note: dict | None) -> dict | None:
    """The question for the songs that will run (`rows`: the preview's items for them, each says whether it goes
    `never` and its `file` and `place`; `note`: the rekordbox note or None): `{title, body, confirm_label, tone, files,
    note}`. None for no song. The body's sentences, each only when it applies: what is forgotten; the playlist songs,
    which are never downloaded again, and the way back; then always Put Back. `files` lists what goes, in order."""
    n = len(rows)
    if not n:
        return None
    k = sum(1 for r in rows if r["never"])
    body = [FORGETS_ONE if n == 1 else FORGETS_MANY]
    if k:
        body.append(missing.NEVER_ONE if n == 1 else missing.NEVER_ALL if k == n
                    else missing.NEVER_SOME.format(k=k, is_are="is" if k == 1 else "are"))
    body.append(PUT_BACK)
    return {"title": "Move this file to the Trash?" if n == 1 else f"Move {n} files to the Trash?",
            "body": " ".join(body), "confirm_label": "Move to Trash", "tone": "danger",
            "files": [{"name": r["file"], "place": r["place"]} for r in rows], "note": note}


def rekordbox_note(n: int, holding: int, state: str, why: str | None) -> dict | None:
    """The rekordbox part of the question, over `n` files that will go: `{title, text}` when rekordbox's collection holds
    `holding` of them (a file it holds will show as missing), or when it could not be looked at (`why` says why; the
    files might be in use there); None when it holds none of them or this Mac has no rekordbox library (`state` none)."""
    if state == "unreadable":
        return {"title": RB_UNCHECKED_TITLE, "text": RB_UNCHECKED.format(why=why or NO_DETAIL)}
    if state != "ready" or not holding:
        return None
    what = "this file" if n == 1 else f"{holding} of these files"
    return {"title": RB_HOLDS_TITLE, "text": RB_HOLDS.format(what=what, them="it" if holding == 1 else "them")}


# --- the dry run ---

def _holding(files: Sequence[Path]) -> Callable[[Master], dict[str, int]]:
    """What the reader runs on rekordbox's library: how many rekordbox tracks hold each file (one `index()`, one
    `entries_for` per file). Nothing is written."""
    def reading(library_: Master) -> dict[str, int]:
        index = library_.index()
        return {str(f): len(library_.entries_for(f, index)) for f in files}
    return reading


def preview(state: Mapping, keys: Sequence[str], root: Path, place: Callable[[str], str], away: Mapping[str, str],
            read: RekordboxReader) -> dict:
    """What Move to Trash would do for `keys`, answered before it runs (plan §3.2); reads only: `{items, n, skipped,
    words, why_text, confirm, rekordbox}`. One item per song in the order asked, `{track_id, artist, title, file (the file's name),
    place (the Folder column's words), will, reason (a `REASONS` key), words (what happens, or the reason's), never (the
    song goes on Never download: `forget.goes_on_never`), upgrade_waiting (a parked better version goes with it),
    in_rekordbox (how many rekordbox tracks hold the file; None: not asked or not known)}`. `n` counts what will run,
    `skipped` the rest; `words` is `summary`; `why_text` the one reason all the songs share when none can go (else None);
    `confirm` the question (None when nothing runs). `rekordbox` is `{state:
    ready | none | unreadable, writing, holding}`: rekordbox's library is read through `read` only when some file will go
    (`holding`: how many of those files it holds); with none, it isn't read and says `none`."""
    items = []
    for key in dict.fromkeys(keys):
        e = (state.get("tracks") or {}).get(key)
        reason = check(root, e, away)
        row = e or {}
        never = reason is None and forget.goes_on_never(key, row)
        items.append({"track_id": key, "artist": row.get("artist") or "", "title": row.get("title") or "",
                      "file": Path(row["path"]).name if row.get("path") else "",
                      "place": place(row["path"]) if row.get("path") else "", "will": reason is None,
                      "reason": reason, "words": will_words(never) if reason is None else reason_words(reason),
                      "never": never, "upgrade_waiting": bool(row.get("upgrade")), "in_rekordbox": None})
    going = [i for i in items if i["will"]]
    rb = {"state": "none", "writing": False, "holding": 0}
    why = None
    if going:
        files = [root / state["tracks"][i["track_id"]]["path"] for i in going]
        part, why, held = read(_holding(files))
        rb = {"state": part["state"], "writing": bool(part.get("writing")), "holding": 0}
        if held is not None:
            for i, f in zip(going, files):
                i["in_rekordbox"] = held[str(f)]
            rb["holding"] = sum(1 for count in held.values() if count)
    note = rekordbox_note(len(going), rb["holding"], rb["state"], why) if going else None
    from .words import skipped_why  # at call time: words imports the outcome words, which import this module
    return {"items": items, "n": len(going), "skipped": len(items) - len(going),
            "words": summary(len(going), len(items) - len(going)),
            "why_text": None if going else skipped_why(i["words"] for i in items),
            "confirm": confirm_for(going, note), "rekordbox": rb}


# --- the run ---

@dataclass(frozen=True)
class ItemResult:
    """One song of a run: `state` `done` | `skipped`; `reason` (a skip's `REASONS` key) and `words` (what was done, or the
    reason's sentence); `trashed_to` where its file went (a path in the Trash, `macos_trash.UNKNOWN_PLACE` when Finder
    did not say; None for a skip). `never`: the song went on Never download; it is the run's own count and not part of the
    answer (`to_dict`: the `words` already say it)."""
    track_id: str
    state: str
    reason: str | None
    words: str | None
    trashed_to: str | None = None
    never: bool = False

    def to_dict(self) -> dict:
        return {"track_id": self.track_id, "state": self.state, "reason": self.reason, "words": self.words,
                "trashed_to": self.trashed_to}


def run_words(results: Sequence[ItemResult]) -> str:
    """The one line of a finished run (the job's `words`), in the dry run's grammar."""
    done = sum(1 for r in results if r.state == "done")
    return summary(done, len(results) - done, done=True)


def _skip(key: str, reason: str, detail: str = "") -> ItemResult:
    return ItemResult(key, "skipped", reason, reason_words(reason, detail))


def skipped_results(p: Mapping) -> list[ItemResult]:
    """The results of a run in which every song is skipped, read off the dry run `p` (`preview` with `n` 0): one skipped
    `ItemResult` per item, with the reason and words the dry run gave. What the command line answers at once, with no
    job, when nothing would run."""
    return [ItemResult(i["track_id"], "skipped", i["reason"], i["words"]) for i in p["items"]]


def _log_note(where: str) -> str:
    return MOVED_TO if where == macos_trash.UNKNOWN_PLACE else f"{MOVED_TO}: {where}"


def _unjournal(state: dict, op: dict) -> None:
    """`op` out of the snapshot's pending steps, so the save that follows ends its journal entry too (library.db's
    pending is replaced by the snapshot's)."""
    state["pending"][:] = [o for o in state["pending"] if o.get("op_id") != op["op_id"]]


def _finish(paths: Paths, state: dict, op: dict, sent: Mapping[str, str], when: datetime) -> None:
    """The records after the files: the songs whose file went are forgotten (`forget.forget`, never entries by
    `forget.goes_on_never` as Don't want it does), saved once together with the end of the journal entry, their parked
    better versions deleted, each logged as `OPERATION` with where its file went. With no file sent, the entry is only
    dropped. The journal entry stays in the snapshot's pending if the save fails (the next save of this snapshot must not
    drop it: `recover_trash` still needs it)."""
    forgotten = forget.forget(state, list(sent), when.date())
    if not forgotten:
        library.end_op(paths, state, op, {})
        return
    _unjournal(state, op)
    try:
        forget.apply(paths, state, forgotten, when=when, what=OPERATION, notes={k: _log_note(w) for k, w in sent.items()})
    except BaseException:
        state["pending"].append(op)  # recovery is idempotent: an entry the save already ended finds nothing to do
        raise


def run(paths: Paths, keys: Sequence[str], *, now: Callable[[], datetime], state: dict, cancel: CancelToken,
        away: Mapping[str, str], emit: Emit = no_emit) -> list[ItemResult]:
    """Move to Trash for `keys` (plan §2.5), under the caller's library lock with `state` opened under it and
    `library.recover_pending` already run. One `ItemResult` per song, in the order given (a key twice counts once). Each
    song is checked again (`check`; a song that changed since the preview is `skipped` with its reason), the songs that
    will run are journaled as one `trash` step, then each file goes to the Trash (`macos_trash.send`): Stop is looked at
    before each file (the rest are `skipped` as `stopped`), a file Finder won't move keeps its song (`trash_failed`,
    `no_trash`), and `finder_refused` ends the run (the rest get the same reason: nothing else would be allowed either).
    Then the songs whose file went are forgotten in one save (`_finish`), also when something interrupts the loop
    (Ctrl-C): a file in the Trash never keeps a song. One `BatchProgress` (batch 0, as New track's job) per file."""
    when = now()
    results: dict[str, ItemResult] = {}
    going: list[str] = []
    for key in dict.fromkeys(keys):
        reason = check(paths.root, state["tracks"].get(key), away)
        if reason:
            results[key] = _skip(key, reason)
        else:
            going.append(key)
    if going:
        op = {"kind": "trash", "label": JOB_LABEL,
              "songs": {k: {"path": state["tracks"][k]["path"]} for k in going}}
        library.journal_op(paths, state, op)
        sent: dict[str, str] = {}
        never = {k: forget.goes_on_never(k, state["tracks"][k]) for k in going}
        # imported at call time: words imports the outcome words, which import this module
        from .words import batch_progress, song_name
        names = {k: song_name(state["tracks"][k]) for k in going}
        try:
            for n, key in enumerate(going):
                if cancel.cancelled:
                    results.update({k: _skip(k, STOPPED) for k in going[n:]})
                    break
                emit(BatchProgress(0, n, len(going), key, names[key], *batch_progress({"trash"}, n, len(going))))
                try:
                    where = macos_trash.send(paths.root / state["tracks"][key]["path"])
                except macos_trash.TrashRefused as refused:
                    results[key] = _skip(key, refused.reason, refused.detail)
                    if refused.reason == macos_trash.FINDER_REFUSED:
                        results.update({k: _skip(k, refused.reason, refused.detail) for k in going[n + 1:]})
                        break
                    continue
                sent[key] = where
                results[key] = ItemResult(key, "done", None, will_words(never[key]), where, never[key])
        finally:
            _finish(paths, state, op, sent, when)
        emit(BatchProgress(0, len(going), len(going), None, None, *batch_progress({"trash"}, len(going), len(going))))
    return [results[k] for k in dict.fromkeys(keys)]


# --- recovery ---

def recover_trash(paths: Paths, state: dict, op: dict, roots: Sequence[Path]) -> tuple[str, bool] | Waits:
    """Finishes a Move to Trash a crash cut off (`library.recover_pending` calls it for a pending `trash` step; D11). The
    disk decides each song of the step: its file isn't at its path any more (and its drive is connected) and the record
    still names that path: the file went, the song is forgotten as `run` would have; the file is still there (it never
    went, or it was put back): the song stays; a drive that isn't connected: nothing is decided, that song waits (the
    step stays pending with only those songs, `library.Waits`). A song the records no longer hold, or whose path changed,
    is left alone. Idempotent: the forgetting and the change of the journal entry are one save. Returns (message, ok), or a
    `Waits` when some song waits for its drive."""
    songs = op.get("songs") or {}
    tracks = state.get("tracks") or {}
    went, waits = [], {}
    for key, s in songs.items():
        e = tracks.get(key)
        file = paths.root / s["path"]
        if e is None or e.get("path") != s["path"]:
            continue
        if not library.online(file, roots):
            waits[key] = s
        elif not os.path.lexists(file):
            went.append(key)
    when = datetime.now()
    forgotten = forget.forget(state, went, when.date())
    if waits and forgotten:
        op["songs"] = waits  # the snapshot's own step: the save below keeps only the songs still to decide journaled
    elif not waits:
        if forgotten:
            _unjournal(state, op)
        else:
            library.end_op(paths, state, op, {})
    if forgotten:
        forget.apply(paths, state, forgotten, when=when, what=OPERATION,
                     notes={f.key: RECOVERED_NOTE for f in forgotten})
    if waits:
        away = library.short_path(paths.root / next(iter(waits.values()))["path"])
        return Waits(JOB_LABEL, Recovered(library.DRIVE_GONE.format(path=away), False, True, drive=away),
                     not library.waits_offline(op, paths.root, roots))
    if not forgotten:
        return NOTHING_WENT, True
    total = len(songs)
    return (FINISHED.format(done=_plural(len(forgotten), "song", "songs")) if len(forgotten) == total
            else FINISHED_SOME.format(done=len(forgotten), total=total)), True
