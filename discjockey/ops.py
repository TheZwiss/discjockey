"""Single operations outside a sync, for the hub's to-do list (spec "hub", 6.7).

Every operation runs through `run_single`, while the caller holds the run lock:
  1. fresh state; interrupted steps are recovered first (and reported);
  2. when the caller gives the `rev` it read (`expect`), the entry must still have it, else nothing is done;
  3. the change itself, through library.run_op (crash-safe, never overwrites);
  4. not_lossless.md is rewritten and a line goes into reports/operations.jsonl.
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Callable

from mutagen.flac import FLAC
from mutagen.id3 import ID3, ID3NoHeaderError

from . import audio, library, models, quality, report as rep
from .accounts import ACCOUNT_OF, signal_of
from .acquire import Acquirer, make_ready
from .candidates import current_key, mark_protected
from .events import AccountUsage, CancelToken, Emit, Result, SourceChosen, Tracker, no_emit
from .execute import Executor, bought_place
from .fallback import short_error
from .library import NameReserver, Paths, delete_parked, full_fsync, run_op
from .models import Action, Candidate, FileAudio, Protected, SourceTrack, song_name, track_of
from .names import expected_stem, fold, split_name, strip_id_suffix
from .pacing import SharedPacer
from .planner import replacement_dir, superseded_dir
from .problem import Problem

CURRENT_VERSION = "This is the version you have now."
NOT_THERE = ("Your current file is not where Discjockey expects it. Run a sync first, so it can find the file "
             "again.")
TRACK_CHANGED = "This track changed in the meantime."  # heads the refusal below (`words.OWN_HEADLINES`)
CHANGED = f"{TRACK_CHANGED} Nothing was done. The page shows it as it is now."
NOT_LOSSLESS_YET = ("missing", "not_lossless", "fake_lossless")
BOUGHT_FORMATS = (".wav", ".aiff", ".aif", ".flac", ".mp3")  # an MP3: the artist's free download (often 320 kbps)
TO_AIFF = (".flac", ".mp3")
QOBUZ_PAUSED = ("Not downloaded: Qobuz is paused, because several Qobuz requests in a row failed (a warning sign for "
                "the account). Discjockey sends Qobuz nothing more until the next sync starts. A YouTube Music or "
                "SoundCloud version still works.")
ADD_STOPPED = "Adding the file stopped before it was done ({reason}). Discjockey finishes it at your next sync."
NO_ACCESS = ("macOS didn't let Discjockey read this file. Move it to Downloads, or allow access in System Settings → "
             "Privacy & Security → Files and Folders.")


class OpProblem(Problem):
    """The operation was not done; the message is for the user. kind: changed | refused | failed | busy | stopped (a
    problem kind of the bridge contract; `stopped`: a job that was stopped and keeps its result, `failed_result`). `reason`, `next`, `person_steps` and `data` are `Problem`'s (design §4.3)."""

    def __init__(self, message: str, kind: str = "refused", *, reason: str | None = None,
                 next: Iterable[Mapping] = (), person_steps: Iterable[Mapping] = (), data: Mapping | None = None):
        super().__init__(message, reason=reason, next=next, person_steps=person_steps, data=data)
        self.kind = kind


@dataclass
class Done:
    result: Result
    recovered: list[tuple[str, bool]]  # interrupted steps finished first: (message, ok)


# The kinds of change `log_change` records (a line's `group`): `history` offers the undo of only the newest open line of
# a group (an undone line is closed, see `hub/history.py`).
GROUPS = ("playlists", "settings")


def _append_log(paths: Paths, line: dict) -> None:
    paths.reports.mkdir(parents=True, exist_ok=True)
    with open(paths.operations_log, "a", encoding="utf-8") as f:
        f.write(json.dumps(line, ensure_ascii=False) + "\n")


def log_operation(paths: Paths, now: datetime, track_id: str, entry: dict | None, operation: str, result: str,
                  message: str) -> None:
    _append_log(paths, {"time": now.isoformat(timespec="seconds"), "track_id": track_id,
                        "artist": (entry or {}).get("artist"), "title": (entry or {}).get("title"),
                        "operation": operation, "result": result, "message": message})


def log_change(paths: Paths, now: datetime, group: str, operation: str, message: str, undo: list[str] | None, *,
               version: str | None = None, did: list[str] | None = None) -> None:
    """Logs a change that belongs to no song and moves no file (a change to playlists.txt, or to the settings): `undo`
    is the command words of the opposite change (None: nothing undoes it), `version` the group's file as the change
    left it, so `history` can tell the undo still fits. A `playlists` line has one; a `settings` line has none (a
    switch says the value wanted, the last write wins, and settings.json is saved by many things that must not end an
    undo). `did` is the command words that made this change (None: no command made it, as a window's whole-list
    save): a line whose `did` is the `undo` of an open line of its group is that line's undo, and `history` closes
    the pair. `group` is one of `GROUPS`."""
    if group not in GROUPS:
        raise ValueError(f"{group!r} is not a group of changes ({', '.join(GROUPS)})")
    _append_log(paths, {"time": now.isoformat(timespec="seconds"), "track_id": "", "artist": None, "title": None,
                        "operation": operation, "result": "done", "message": message, "group": group, "undo": undo,
                        "version": version, "did": did})


def changed(track_id: str, entry: dict | None) -> OpProblem:
    """The refusal of a write whose `expect` is not the record's `rev` now (design §3)."""
    return OpProblem(CHANGED, "changed", reason="rev_changed", data={"rev": models.rev(entry)},
                     next=[{"run": f"track show {track_id}", "why": "the song as it is now, with its rev"}])


def run_single(paths: Paths, operation: str, track_id: str, expect: str | None,
               do: Callable[[dict], Result], now: Callable[[], datetime] = datetime.now) -> Done:
    """Runs `do(state)` as described in the module docstring. The caller holds library.run_lock. The entry is checked
    against `expect` (a `rev`) only when one is given; without it the write acts on the entry as it is, still refusing
    one that is gone."""
    state = library.open_state(paths)
    recovered = library.recover_pending(paths, state)
    library.clear_tmp(paths, state)
    entry = state["tracks"].get(track_id)
    try:
        if entry is None:
            raise OpProblem(CHANGED, "changed")
        if expect is not None and models.rev(entry) != expect:
            raise changed(track_id, entry)
        result = do(state)
    except OpProblem as p:
        log_operation(paths, now(), track_id, entry, operation, p.kind, str(p))
        raise
    except Exception as e:
        log_operation(paths, now(), track_id, entry, operation, "failed", f"{type(e).__name__}: {e}")
        raise
    finally:
        rep.write_not_lossless(paths, state)
    log_operation(paths, now(), track_id, entry, operation, "done", result.note)
    return Done(result, recovered)


def _result(section: str, track_id: str, e: dict, note: str, **fields) -> Result:
    return Result(section, e["folder"], e["artist"], e["title"], track_id, note, **fields)


def set_hidden(paths: Paths, state: dict, track_id: str, hidden: bool) -> Result:
    """"Good enough, hide": the to-do list leaves the track out. Weekly upgrade checks go on."""
    e = state["tracks"][track_id]
    state["tracks"][track_id] = {**e, "hidden": bool(hidden)}
    try:
        library.save_state(paths, state)
    except Exception:
        state["tracks"][track_id] = e  # not written: the records in memory (and the lists made from them) say so too
        raise
    if hidden:
        return _result("hidden", track_id, e, "hidden from the to-do list")
    return _result("unhidden", track_id, e, "back on the to-do list")


def _no_step_pending(state: dict, track_id: str) -> None:
    """Refuses (OpProblem) a song with a step still pending (`library.pending_songs`), before anything is downloaded,
    copied or deleted for it."""
    if track_id in library.pending_songs(state):
        raise OpProblem(library.STEP_PENDING)


def _copy_synced(src: Path, dst: Path) -> None:
    try:
        fin = open(src, "rb")
    except PermissionError:
        raise OpProblem(NO_ACCESS) from None
    with fin, open(dst, "wb") as fout:
        shutil.copyfileobj(fin, fout, 1 << 20)
        fout.flush()
        full_fsync(fout.fileno())


def _flac_to_aiff(flac: Path, aiff: Path, e: dict) -> None:
    """A bought FLAC becomes AIFF like everything else in the library, keeping its title, artists, album and cover."""
    audio.convert_to_aiff(flac, aiff)
    tags = FLAC(str(flac))

    def first(key: str) -> str | None:
        return (tags.get(key) or [None])[0]

    cover = next((p.data for p in tags.pictures if p.mime == "image/jpeg"), None)
    audio.write_tags(aiff, title=first("title") or e["title"], artists=tuple(tags.get("artist") or [e["artist"]]),
                     album=first("album") or "", isrc=first("isrc"), label=first("organization") or first("label"),
                     cover=cover, comment="bought file (FLAC)")


def _mp3_to_aiff(mp3: Path, aiff: Path, e: dict) -> None:
    """An MP3 (an artist's free download) becomes AIFF too, with the track's names and the MP3's cover."""
    audio.convert_to_aiff(mp3, aiff)
    try:
        tags = ID3(str(mp3))
    except ID3NoHeaderError:
        tags = None
    cover = next((f.data for f in tags.getall("APIC") if f.mime == "image/jpeg"), None) if tags else None
    album = str(tags["TALB"]) if tags and "TALB" in tags else ""
    audio.write_tags(aiff, title=e["title"], artists=(e["artist"],), album=album, isrc=e.get("isrc"), label=None,
                     cover=cover, comment="bought file (MP3)")


def _taken(dest: str) -> OpProblem:
    return OpProblem(f"{dest} is already taken by another file. Move or rename that file first.")


def bought_dest(paths: Paths, state: dict, track_id: str, src: Path) -> str:
    """The checks `add_bought_file` makes on the record and the file before it copies anything, and the expected name
    where a lossless replacement of the song's file goes (relative to the music folder). That name may be the song's
    own file's: it moves to Superseded/ in the same step (or isn't there), so only another song's file, or a file of no
    song, takes it. Refused too while the drive or folder that name is in is away, and for the song's own file given as
    the bought one. Raises OpProblem; changes nothing."""
    e = state["tracks"][track_id]
    _no_step_pending(state, track_id)  # its own stopped step may hold the copy in .tmp/<track_id>/
    if e["status"] not in NOT_LOSSLESS_YET:
        raise OpProblem("This track is lossless already, so it needs no bought file.")
    ext = src.suffix.lower()
    if ext not in BOUGHT_FORMATS:
        raise OpProblem("Only WAV, AIFF, FLAC or MP3 files can be added.")
    if not src.is_file():
        raise OpProblem("That file is not there any more.")
    name = f"{expected_stem(e['artist'], e['title'])}{'.aiff' if ext in TO_AIFF else ext}"
    dest = f"{replacement_dir(e, 'lossless')}/{name}"
    roots = library.watched_roots(paths)
    if not library.online(paths.root / dest, roots):  # no folder is ever made where a drive or a watched folder was
        from . import missing, trash  # at call time: both import this module (missing through forget)
        away = "folder_missing" if library.folder_not_found(paths.root / dest, roots) else "offline"
        raise OpProblem(trash.REASONS[missing.AWAY_REASONS[away]])
    old = e.get("path")
    if old and (paths.root / old).is_file() and os.path.samefile(src, paths.root / old):
        raise OpProblem(CURRENT_VERSION)
    names = NameReserver(paths.root, state)
    names.release_song(state, track_id)
    if names.is_taken(dest, leaving=old):
        raise _taken(dest)
    return dest


def bought_final_dest(paths: Paths, state: dict, track_id: str, src: Path) -> str:
    """Where `add_bought_file` leaves the file when it is done, as far as it can be known before the file is judged: for a
    WAV, AIFF or FLAC `bought_dest` (the lossless place; a file found not lossless goes elsewhere, which only the sound
    check can tell). An MP3 is always judged lossy, so it goes where `execute.bought_place` puts a not lossless one.
    Raises what `bought_dest` raises; changes nothing."""
    dest = bought_dest(paths, state, track_id, src)
    if src.suffix.lower() != ".mp3":
        return dest
    return bought_place(paths, state, track_id, PurePosixPath(dest).name, "not_lossless",
                        NameReserver(paths.root, state))


def add_bought_file(paths: Paths, state: dict, track_id: str, src: Path, *,
                    analyze: Callable[[Path], tuple[str, int | None]] = quality.inspect,
                    now: Callable[[], datetime] = datetime.now) -> Result:
    """A file the user bought, dropped into the window. Copied (never moved or changed) into .tmp/<track_id>/, FLAC
    and MP3 turned into AIFF there (an MP3 is judged before, so it stays lossy), then adopted in one step
    (`Executor.place_bought`): under the expected name where a replacement of its quality goes (`replacement_dir`: next
    to the current file, out of a playlist folder's not_lossless/; without a file Library/<Folder>/), the current file
    to Superseded/ in the same step, so the bought one can take its name. Refused (`bought_dest`) if another file holds
    the expected name. A crash leaves nothing changed, or a journaled step that the next start finishes
    (library.recover_pending). A file the user puts into the library by hand under the expected name is the sync's to
    adopt, the same way (planner rules 2a and 5a)."""
    e = state["tracks"][track_id]
    dest = bought_dest(paths, state, track_id, src)
    ext = src.suffix.lower()
    workdir = paths.tmp / track_id
    workdir.mkdir(parents=True, exist_ok=True)
    try:
        staged = workdir / f"bought{ext}"
        _copy_synced(src, staged)
        try:
            found = None
            if ext == ".mp3":  # judged as the MP3 it is: after the conversion it would look like PCM
                found = analyze(staged)
                mp3, staged = staged, workdir / "bought.aiff"
                _mp3_to_aiff(mp3, staged, e)
            if ext == ".flac":
                flac, staged = staged, workdir / "bought.aiff"
                _flac_to_aiff(flac, staged, e)
            found = found or analyze(staged)  # before anything is placed: a file without audio stays out
            audio_facts = _probed(staged)  # what the file is, stored with its row below
        except OpProblem:
            raise
        except Exception as err:
            raise OpProblem(f"Discjockey could not use this file ({err}).") from None
        bought_dest(paths, state, track_id, src)  # again: the check can take long enough for a file to appear there
        ex = Executor(paths, state, rep.RunLog(now()), None, analyze, now=now)
        action = Action("adopt_bought", track_id, e["folder"], track_of(track_id, e), (0, 0))
        try:
            result = ex.place_bought(action, staged.relative_to(paths.root).as_posix(), PurePosixPath(dest).name, *found)
        except Exception as err:
            if fold(track_id) in library.pending_tmp(paths, state):  # the current file has moved; recovery does the rest
                raise OpProblem(ADD_STOPPED.format(reason=err), "failed") from None
            if isinstance(err, FileExistsError):  # a file appeared meanwhile: it is left alone
                raise _taken(dest) from None
            raise
    finally:
        if fold(track_id) not in library.pending_tmp(paths, state):  # a pending step still needs its file
            shutil.rmtree(workdir, ignore_errors=True)
    if audio_facts is not None:
        _store_file_facts(paths, result.path, audio_facts)
    return result


def bought_deletes(e: Mapping) -> str | None:
    """The waiting better version that `add_bought_file` deletes with the record (`Executor._drop_stale_upgrade`), also
    for a song whose file is missing; None without one, or for a song that takes no file (`bought_dest`). The one rule of
    `version add-file`'s dry run and the drop zone's line."""
    return (e.get("upgrade") or {}).get("file") if e["status"] in NOT_LOSSLESS_YET else None


def _probed(path: Path) -> FileAudio | None:
    """The file's own facts, None when ffprobe can't tell (the sound check already accepted the file, so this is not a
    reason to refuse it: the import's facts pass tries again)."""
    try:
        return quality.file_audio(quality.probe(path))
    except Exception:  # noqa: BLE001
        return None


def _store_file_facts(paths: Paths, path: str | None, audio_facts: FileAudio) -> None:
    """The bought file's own facts onto its row (plan rekordbox stage D §0.3). Derived records: a row that can't be
    written now is filled by the import's facts pass, so a failure here never fails the add."""
    from . import db
    try:
        with db.connect(paths.db_file) as conn:
            file_id = db.file_id_at(conn, path) if path else None
            if file_id is not None:
                db.set_file_facts(conn, file_id, audio_facts)
    except (library.StateError, sqlite3.Error, ValueError):
        pass


def superseded_name(paths: Paths, state: dict, track_id: str, e: dict) -> str:
    stem, ext = split_name(strip_id_suffix(PurePosixPath(e["path"]).name, track_id))
    return NameReserver(paths.root, state).choose(superseded_dir(e["path"], library.watched_root(paths, e["path"])),
                                                  stem, ext, track_id)


def _move_away(paths: Paths, state: dict, track_id: str, e: dict, today: str, dst: str | None = None) -> str:
    """The current file goes to Superseded/, mirroring its folder (never deleted); its source is never used again for
    this track and the entry becomes "not found". The next file for this track is a different recording under the same name, so
    the entry asks for a rekordbox check (the old cues belong to the wrong song). Returns where the file went."""
    dst = dst or superseded_name(paths, state, track_id, e)
    wrong = current_key(e)
    rejected = sorted(set(e.get("rejected_sources") or []) | ({wrong} if wrong else set()))
    run_op(paths, state, track_id, [(e["path"], dst)], {
        **e, "path": None, "status": "missing", "source": None, "source_id": None, "source_format": None,
        "cutoff_hz": None, "source_kbps": None, "source_how": None, "rejected_sources": rejected, "last_attempt": None, "upgrade": None,
        "rekordbox_check": {"reason": "wrong_song", "since": today}})
    if e.get("upgrade"):  # a parked better version of the wrong song is stale too
        delete_parked(paths, e["upgrade"]["file"])
    return dst


def refusal(paths: Paths, e: dict, cand: Candidate | None, budget, qobuz: bool) -> str | None:
    """Why "Use this" (or a link) can't go ahead, known before any request to Qobuz; None if it can. `cand` None: not
    known yet (a link). `qobuz`: the version comes from Qobuz."""
    if cand is not None and cand.key == current_key(e):
        return CURRENT_VERSION
    if e.get("path") and not (paths.root / e["path"]).is_file():  # moved in Finder: the next sync finds it again
        return NOT_THERE
    if qobuz and budget.stopped:
        return QOBUZ_PAUSED
    if qobuz and budget.exhausted():
        return (f"Not downloaded: {budget.why_exhausted()}. Try again tomorrow, or allow a few extra downloads on the "
                "Qobuz page.")
    return None


def _premium(cand: Candidate, service: str, account, fallback, track: SourceTrack, emit: Emit, pacer) -> bool:
    """Before "Use this" downloads through an account: its formats, listed through the login exactly like in a run
    (Acquirer.premium: the same warning signs, and the same "premium_missing" when there's no ~256 kbps stream).
    The listing waits for the account's protection pause like any other request of the service (`pacer`, shared with
    every process), and is one claim with the download that follows: it ends here when the answer is no (the free
    stream is taken then), else with the download."""
    pause = Acquirer(None, fallback, None, pacer, make_ready, emit=emit, accounts={service: account})
    pacer.between_account_downloads(service)
    answer = False
    try:
        answer = pause.premium(cand, service, track)
    finally:
        if answer is not True:
            pacer.downloaded(service)
    return answer is True


def use_candidate(paths: Paths, state: dict, track_id: str, cand: Candidate, *, qobuz, fallback, budget,
                  track: SourceTrack | None = None, emit: Emit = no_emit, token: CancelToken | None = None,
                  process: Callable = make_ready, accounts: dict | None = None,
                  now: Callable[[], datetime] = datetime.now, pacer=None) -> Result:
    """"Use this" (or a pasted link): download exactly this version, check its length, convert, analyse and place it
    through run_op. The previous file goes to Superseded/ and its source is never used again for this track. A Qobuz
    download counts toward today's limit and the failure streak like any other (`budget`); a YouTube Music or SoundCloud
    version goes through its account (`accounts`: service -> Budget) while that has downloads left today and its
    formats show a ~256 kbps stream through the login; otherwise it is the free stream. `track`: the track as last read
    from Spotify (album and cover for the tags), else what state.json knows. `pacer`: the Qobuz download and the account's
    listing and download wait for their protection pause on it, as in a sync (default: this Mac's `SharedPacer`)."""
    e = state["tracks"][track_id]
    _no_step_pending(state, track_id)
    problem = refusal(paths, e, cand, budget, cand.source == "qobuz")
    if problem:
        raise OpProblem(problem)
    source = qobuz if cand.source == "qobuz" else fallback
    if source is None:
        raise OpProblem("Qobuz is not set up yet, so this version can't be downloaded.")
    service = ACCOUNT_OF.get(cand.source)
    account = (accounts or {}).get(service)
    if account is not None and account.exhausted():
        account = None  # used up or paused today: the free stream, as before
    # where the current file will go, chosen before the download, so that no name problem costs a Qobuz download
    old_dst = superseded_name(paths, state, track_id, e) if e.get("path") else None
    track = track or track_of(track_id, e)
    token = token or CancelToken()
    pacer = pacer or SharedPacer(paths.support, emit, token)
    tracker = Tracker(emit, token, track_id)
    workdir = paths.tmp / track_id
    workdir.mkdir(parents=True, exist_ok=True)
    try:
        tracker.emit(SourceChosen(track_id, cand.source, "chosen", cand.title, cand.duration_s))
        if account is not None and not _premium(cand, service, account, fallback, track, emit, pacer):
            account = None  # no ~256 kbps stream through the login: the free stream, without using up the account
        claimed = service if account is not None else None  # the claim this download ends (an account's was made above)
        try:
            try:
                if cand.source == "qobuz":
                    pacer.between_qobuz_downloads()
                    claimed = "qobuz"
                tracker.step("download")
                downloaded = source.download(cand, workdir, **({"account": True} if account else {}),
                                             progress=lambda done, total: tracker.progress(done, total, "bytes"))
            finally:
                if claimed:
                    pacer.downloaded(claimed)
        except Protected:
            mark_protected(paths, cand.key)
            raise  # the page says so plainly (problem "protected") and takes the version off the list
        except Exception as err:
            if cand.source == "qobuz" and not getattr(err, "permanent", False):
                budget.failed(f"{song_name(e)}: {err}", getattr(err, "signal", "download_rejected"))
            if account is not None:
                account.failed(f"{song_name(e)}: {short_error(err)}",
                               signal_of(err) or "download_rejected")
            raise OpProblem(f"The download did not work ({err}). Nothing was changed.", "failed") from None
        if cand.source == "qobuz":
            budget.count()
            tracker.emit(AccountUsage("qobuz", budget.used_today(), budget.allowance()))
        elif account is not None:
            account.count()
            tracker.emit(AccountUsage(service, account.used_today(), account.allowance()))
        ready = process(downloaded, track, cand, workdir, tracker)
        if ready is None:  # the length check failed
            if cand.source == "qobuz":
                budget.note("duration_mismatch", f"{song_name(e)}: Qobuz file {cand.id} does not "
                                                 f"have the {'track' if track.duration_ms else 'stated'} length")
            if not track.duration_ms:  # against the version's own stated length: often an account's sample, no verdict
                raise OpProblem("The download is more than 3 seconds longer or shorter than this version says it is "
                                "(often a 30 s sample), so Discjockey did not use it. Nothing was changed.", "failed")
            # the version is not this song: never offered again for this track
            rejected = sorted(set(e.get("rejected_sources") or []) | {cand.key})
            state["tracks"][track_id] = {**e, "rejected_sources": rejected}
            library.save_state(paths, state)
            raise OpProblem("This version is more than 3 seconds longer or shorter than the playlist track, so "
                            "Discjockey did not use it.")
        old = None
        today = now().date().isoformat()
        if old_dst:
            # two steps, each crash-safe on its own: after the first, the track is simply "not found" again (with the
            # wrong version rejected), which is what the next sync would also work from
            old = _move_away(paths, state, track_id, e, today, old_dst)
        dst = NameReserver(paths.root, state).choose(replacement_dir(e, ready.status),  # next to the old file
                                                     expected_stem(e["artist"], e["title"]), ".aiff", track_id)
        rejected = set(state["tracks"][track_id].get("rejected_sources") or []) - {cand.key}
        run_op(paths, state, track_id, [(ready.path.relative_to(paths.root).as_posix(), dst)], {
            **e, "path": dst, "status": ready.status, "source": ready.source, "source_id": ready.source_id,
            "source_format": ready.source_format, "cutoff_hz": ready.cutoff_hz, "source_kbps": ready.kbps,
            "source_how": "chosen",
            "rejected_sources": sorted(rejected),
            "last_attempt": today, "last_upgrade_check": today, "upgrade": None,
            "rekordbox_check": state["tracks"][track_id].get("rekordbox_check")})
        if e.get("upgrade"):  # stale now: the track got a new file another way (already gone if moved away above)
            delete_parked(paths, e["upgrade"]["file"])
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
    note = ready.comment + (f"; the old file is kept as {old}" if old else "")
    return _result("replaced", track_id, e, note, status=ready.status, source=ready.source, cutoff_hz=ready.cutoff_hz,
                   path=dst)


def reject_problem(paths: Paths, e: dict, gap: str | None) -> str | None:
    """Why `reject_current` can't turn this record's file down (no file yet, no sync would search for the song again,
    or the file not where it should be); None if it can. `gap`: the song's `views.search_gap`. The one rule of the job,
    its pre-job answer and its dry run; the button (`actions.track_actions`) follows the same answer."""
    if e["status"] == "missing" or not e.get("path"):
        return "There is no file for this track yet."
    if gap:
        from .words import SEARCH_GAP  # at call time: words imports this module
        return SEARCH_GAP[gap]
    if not (paths.root / e["path"]).is_file():
        return NOT_THERE
    return None


def reject_current(paths: Paths, state: dict, track_id: str, *, gap: str | None,
                   now: Callable[[], datetime] = datetime.now) -> Result:
    """"None of these": the current file moves to Superseded/, its source is never used again, and the track
    becomes "not found" so that the next sync searches again. `gap`: see `reject_problem`."""
    e = state["tracks"][track_id]
    _no_step_pending(state, track_id)
    problem = reject_problem(paths, e, gap)
    if problem:
        raise OpProblem(problem)
    dst = _move_away(paths, state, track_id, e, now().date().isoformat())
    return _result("rejected", track_id, e, f"moved to {dst}; the next sync searches again", status="missing",
                   path=dst)


def rekordbox_checked(paths: Paths, state: dict, track_id: str) -> Result:
    """The user did what the "Check in rekordbox" reminder asked; the reminder goes away, and with it the undo of
    the upgrade that asked for it (its kept download is deleted)."""
    e = state["tracks"][track_id]
    _no_step_pending(state, track_id)  # the check's kept copy may be what the stopped step moves
    state["tracks"][track_id] = {**e, "rekordbox_check": None}
    library.save_state(paths, state)
    library.forget_undo(paths, library.upgrade_undo(e))  # an upgrade's undo ends here
    return _result("rekordbox_checked", track_id, e, "checked in rekordbox")
