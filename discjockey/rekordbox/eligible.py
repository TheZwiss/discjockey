"""Pure: what Same track, Convert to AIFF and Give it its clean name would do for one track, and why not (design
rekordbox-repoint §2.2, §3.5, §5.11; plan stage A §2). No I/O: callers read the facts (`audio.file_facts`, the
rekordbox answer, whether the file is there) and hand them in; the commands, the later bridge method and the batches
all ask these same functions, so a button's count and a command's answer can't differ.

Each action answers `Eligible()` or `Skip(reason)`; the reason keys are `REASONS`, which also holds the words of each
(`ReasonSaid`). `entry` is the song's snapshot entry (`library.load_state`'s `tracks[key]`), `facts` the file's
`audio.FileFacts`, `rb` rekordbox's `master.Status`, `timing` what `rekordbox.timeline_offset` found for the file
(None: not measured, which only matters to a file that isn't an AIFF), `present` whether the file is there:
`"here"`, `"away"` (its drive isn't connected) or `"missing"`.

What only a run can find out (stage B): rekordbox being open (design §5.6), an unclean library, a changed track, too
little space, a rename the repoint can't follow. They are in `REASONS` as the skip reasons of a batch's items; these
pure functions never answer them. `same_track_quick` answers what is known without reading the file.

Tags: `expected_tags` is what the new file's text would say (title and artists from the song record, album from the
record when it has one, the rest from the old file; the comment is the quality line), `tags_clean` whether a file
already says that, `text_plan` which of rekordbox's six text columns a repoint may overwrite and which hold the user's
own edit (design §5.11).
"""
from __future__ import annotations

import os
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Literal, NamedTuple

from .. import quality
from ..audio import TEXT_FIELDS, FileFacts
from ..models import SOURCE_NAMES
from ..names import fold
from .master import Entry, Status
from .offset import TimelineOffset


class ReasonSaid(NamedTuple):
    """The words of one reason in the forms it is read in, side by side so a new reason can't get one and miss
    another. `text`: a piece of a sentence without its full stop (`rekordbox preview`, the reason table of
    `hub.outcomes`, the base of an item's sentence, `batches.words`). `short`: a few words under a song's name, None for
    a reason Same track never gives. `card`: what to do about it where New track is offered beside it, None for the
    rest. `at_sync`: the few words under a song's name after the sync's Auto-upgrade refused it for this (To-do's row
    and the row of the sync's end), which say what stood in the way then; set for exactly the reasons the phase records
    (`auto_upgrade.REFUSALS`), None for the rest."""
    text: str
    short: str | None = None
    card: str | None = None
    at_sync: str | None = None

    @property
    def sentence(self) -> str:
        """`text` as a sentence of its own: a capital first and a full stop."""
        return f"{_first_capital(self.text)}."

    @property
    def sync_line(self) -> str | None:
        """What stood in the way, as a line under a song's name: `at_sync`, else `short`; None without either."""
        said = self.at_sync or self.short
        return _first_capital(said) if said else None


def _first_capital(text: str) -> str:
    """`text` with a capital first; rekordbox keeps its small letter."""
    return text if text.startswith("rekordbox") else text[:1].upper() + text[1:]


# `auto_refused` is the Auto-upgrade phase's own skip (stage C: the phase leaves a track out of its batch because a
# refusal it recorded still holds; `auto_upgrade.plan` lists those, no item carries the key today); the rest from
# `unclean` on are what a run finds (stage B): the write is refused (`unclean`, guard 4; `other_library`, rekordbox's
# library is another one now), the track changed meanwhile, too little room, rekordbox open, another Discjockey window
# holding the rekordbox lock (`busy`), a rename the repoint can't follow, and an undo refused because the track was
# moved or removed in rekordbox since the replace; `later_batch`: the track was planned again in a later batch, so an
# earlier stopped batch gave up its unrun item; `not_reached` (stage C): the sync's Auto-upgrade batch ended (Stop, a
# crash) before this item; `upgrade_waits` (stage D, plan §0.2): the song has a parked better version, so Convert and
# Rename leave the old file to Same track (converting it first would cost a render and space for nothing);
# `not_missing` (issue 43, D9): the placement of a parked version for a missing file found the file back (or never
# marked missing), so nothing is placed
REASONS: dict[str, ReasonSaid] = {
    "no_upgrade": ReasonSaid("no better version is waiting", "no better version waiting"),
    "needs_choice": ReasonSaid("it's a different edit, so you choose", "needs your choice",
                               at_sync="couldn't compare it"),
    "file_missing": ReasonSaid(
        "the file isn't where Discjockey expects it", "its file is missing",
        "Same track needs your file where Discjockey expects it. Put it back, then try again."),
    "away": ReasonSaid("its drive isn't connected", "drive not connected",
                       "Same track needs your file's drive connected. Connect it, then try again."),
    "rekordbox_unreadable": ReasonSaid(
        "Same track needs a rekordbox library Discjockey can open", "rekordbox's library can't be opened",
        "Same track needs a rekordbox library Discjockey can open. Update Discjockey, or replace it as a new track."),
    "timing": ReasonSaid(
        "Discjockey couldn't line the new file up with your rekordbox track exactly; analyse the track again in "
        "rekordbox and try again", "analyse it again in rekordbox",
        "Same track needs the track analysed again in rekordbox. Analyse it again, or replace it as a new track.",
        at_sync="couldn't line it up"),
    "not_analysed": ReasonSaid(
        "rekordbox hasn't analysed this track yet, so Discjockey can't tell exactly where your cues sit; analyse it "
        "in rekordbox, quit rekordbox, and try again", "not analysed in rekordbox yet",
        "Same track needs the track analysed in rekordbox first. Analyse it there, or replace it as a new track.",
        at_sync="not analysed in rekordbox"),
    "cloud": ReasonSaid(
        "this track is in rekordbox's Cloud Library Sync, which Discjockey doesn't change yet",
        "in rekordbox's Cloud Library Sync",
        "Same track can't change a track in rekordbox's Cloud Library Sync yet. Replace it as a new track instead.",
        at_sync="in Cloud Library Sync"),
    "downloaded": ReasonSaid("a file Discjockey downloaded is clean already"),
    "clean_aiff": ReasonSaid("already a clean AIFF"),
    "named_already": ReasonSaid("already has its clean name"),
    "needs_convert": ReasonSaid("needs Convert to AIFF first"),
    "no_name": ReasonSaid("no artist or title known"),
    "not_in_library": ReasonSaid("not a file of your library"),
    "auto_refused": ReasonSaid("an automatic upgrade was refused for it before"),
    "unclean": ReasonSaid("rekordbox didn't close normally last time; open rekordbox, quit it, and try again",
                          "rekordbox didn't close normally"),
    "changed": ReasonSaid("your rekordbox track changed while Discjockey was working on it; try again",
                          "changed in rekordbox meanwhile"),
    "other_library": ReasonSaid("your rekordbox library changed while Discjockey was working on it; try again",
                                "rekordbox's library changed"),
    "space": ReasonSaid("there isn't enough free space for the new AIFF file", "not enough free space",
                        at_sync="not enough free space"),
    "rekordbox_open": ReasonSaid("rekordbox is open; quit rekordbox, then try again", "rekordbox is open"),
    "busy": ReasonSaid("another Discjockey window or the Terminal is changing your rekordbox library; try again when "
                       "it is done", "rekordbox is being changed elsewhere"),
    "rename_blocked": ReasonSaid("Discjockey can only give this file its new name while it can point your rekordbox "
                                 "track at it, and it can't right now", "can't be renamed now"),
    "later_batch": ReasonSaid("it was planned again in a later batch"),
    "not_reached": ReasonSaid("the sync stopped before it got to this one; it is tried again at your next sync"),
    "upgrade_waits": ReasonSaid("a better version is waiting: Same track makes it an AIFF"),
    "not_missing": ReasonSaid("its file is back, so there is nothing to put in its place"),
    "relocated": ReasonSaid("this track was moved or removed in rekordbox since the replace, so Discjockey can't put "
                            "it back safely"),
}
ACTIONS = ("same_track", "convert", "rename")
AIFF_EXTS = (".aiff", ".aif")
OWN = "manual"  # the `source` of a file that wasn't downloaded: a bought file or one the import found

Present = Literal["here", "away", "missing"]


@dataclass(frozen=True)
class Eligible:
    """The action can run."""


@dataclass(frozen=True)
class Skip:
    """The action can't run now: `reason` is one of REASONS."""
    reason: str


Verdict = Eligible | Skip


def reason_of(verdict: Verdict) -> str | None:
    """The `eligible` value of the commands' JSON: None means eligible."""
    return verdict.reason if isinstance(verdict, Skip) else None


def _norm(text: str | None) -> str:
    return unicodedata.normalize("NFC", text or "").strip()


# --- the new file's text ---

def _artists(entry: dict) -> str:
    return ", ".join(entry.get("artists") or ()) or entry.get("artist") or ""


def expected_tags(entry: dict, old_tags: dict[str, str]) -> dict[str, str]:
    """The text the new file would carry, one value per `TEXT_FIELDS`: title and artists (joined by ", ") from the song
    record; album and ISRC from the record when it has them, else the old file's; label from the old file (the record
    has none); the comment is the quality line of the old file's format (a file of the user's own reads "Your own file (MP3)
    · …"), else the old comment when the record has no source, and always the old comment when it is the user's own
    (not empty, not a quality line Discjockey wrote: Mixed In Key's "1A - Energy 6")."""
    old = {f: old_tags.get(f, "") for f in TEXT_FIELDS}
    comment = old["comment"]
    if entry.get("source") in SOURCE_NAMES and not (_norm(comment) and not quality.is_quality_line(comment)):
        comment = quality.quality_line(entry["source"], entry.get("source_format") or "?",
                                       entry.get("status") or "lossless", entry.get("cutoff_hz"),
                                       entry.get("source_kbps"), own=entry.get("placed_by") == "import")
    return {"title": entry.get("title") or "", "artist": _artists(entry),
            "album": entry.get("album") or old["album"], "label": old["label"],
            "isrc": entry.get("isrc") or old["isrc"], "comment": comment}


def tags_clean(facts: FileFacts, entry: dict) -> bool:
    """Whether the file already says what `write_tags` would write from the song record: title, artists and album
    equal (NFC, trimmed), and a cover when the record has one (design §2.2)."""
    expected = expected_tags(entry, facts.tags)
    same = all(_norm(facts.tags.get(f)) == _norm(expected[f]) for f in ("title", "artist", "album"))
    return same and (facts.has_cover or not entry.get("image_url"))


IMPORT_GRACE = 2.0  # seconds: how far after rekordbox's `created_at` a file's mtime still counts as the import's


def changed_since_import(row: Entry, path: Path) -> bool:
    """Whether the old file at `path` was written after rekordbox imported `row` (its mtime is later than the row's
    `created_at`, UTC, plus `IMPORT_GRACE`). rekordbox writes a text edit into the file's own tags too (confirmed
    for AIFF), so the file's tag can then only echo the edit: it is no evidence that the field is unedited (design
    §5.11). Unknown (no `created_at`, an unreadable one, a file that can't be stat'ed) counts as changed: the
    safe side."""
    try:
        stamp = datetime.fromisoformat((row.created_at or "").strip().replace(" +00:00", "+00:00"))
        if stamp.tzinfo is None:
            return True
        return os.stat(path).st_mtime > stamp.timestamp() + IMPORT_GRACE
    except (ValueError, OSError):
        return True


def text_plan(row: Entry, old_tags: dict[str, str], clean: dict[str, str], *, file_changed: bool = False
              ) -> dict[str, str]:
    """Per text column of rekordbox's track `row`: "write" where the repoint may put the clean value there, "kept"
    where the user's own edit stays. A field is written when rekordbox's value still equals the old file's tag, or
    already equals the clean value (nothing to lose); an empty field and a missing tag are equal. With
    `file_changed` (`changed_since_import`: the old file was written after rekordbox imported it) the old file's tag
    is no evidence, so only a value already equal to the clean one is written. The comment is
    also written only when rekordbox's value is empty or a quality line Discjockey wrote (any other comment, made
    in rekordbox or in the file's tag, is the user's, like genre and year), or already equals the clean value."""
    plan = {}
    for field in TEXT_FIELDS:
        shown = _norm(getattr(row, field))
        safe = shown == _norm(clean.get(field)) or (not file_changed and shown == _norm(old_tags.get(field)))
        if field == "comment" and shown != _norm(clean.get(field)):
            safe = safe and (not shown or quality.is_quality_line(shown))
        plan[field] = "write" if safe else "kept"
    return plan


def fields_kept(row: Entry, old_tags: dict[str, str], clean: dict[str, str], *, file_changed: bool = False
                ) -> list[str]:
    return [f for f, what in text_plan(row, old_tags, clean, file_changed=file_changed).items() if what == "kept"]


# --- the three actions ---

def is_aiff_16_44(ext: str, codec: str, bits: int | None, rate: int | None) -> bool:
    """Whether a file with this extension (lower case, with the dot) and stored audio is an AIFF in the library format
    (16-bit PCM, 44.1 kHz): the only kind whose tags can still need a rewrite, so the only one the plans read."""
    return ext in AIFF_EXTS and codec.startswith("pcm_s16") and bits == 16 and rate == 44100


def is_clean_aiff(facts: FileFacts, entry: dict) -> bool:
    """An AIFF in the library format (16-bit, 44.1 kHz) whose tags are the download's."""
    return is_aiff_16_44(facts.ext, facts.codec, facts.bits, facts.sample_rate) and tags_clean(facts, entry)


def _where(present: Present) -> Skip | None:
    return None if present == "here" else Skip("away" if present == "away" else "file_missing")


def _rekordbox_blocks(rb: Status, timing: TimelineOffset | None, *, audio_changes: bool = True) -> Skip | None:
    """Why rekordbox can't follow a new file for this track, else None: its library can't be read (a file that
    could be in it can't be repointed), a track in Cloud Library Sync, or (`audio_changes`) no exact timeline offset.
    A rename keeps the audio, so the timeline doesn't matter to it (design §7.1)."""
    if rb.state == "unreadable" or (timing is not None and timing.why == "unreadable"):
        return Skip("rekordbox_unreadable")
    if timing is None:
        return None
    if any(t.entry.cloud for t in timing.entries):
        return Skip("cloud")
    if audio_changes and timing.why in ("not_analysed", "timing"):
        return Skip(timing.why)
    return None


def same_track(entry: dict, facts: FileFacts | None, rb: Status, timing: TimelineOffset | None, *,
               present: Present = "here") -> Verdict:
    """A parked upgrade of the same edit goes in place of the current file. An AIFF takes the audio in place (rekordbox
    needs nothing); any other format becomes a new AIFF that rekordbox's track is pointed at, which needs rekordbox
    readable, no cloud track and a known offset. The alignment is the one the upgrade check stored; the run measures
    it again."""
    if not entry.get("upgrade"):
        return Skip("no_upgrade")
    if (gone := _where(present)) is not None:
        return gone
    if (entry["upgrade"].get("alignment") or {}).get("result") not in ("exact", "shifted"):
        return Skip("needs_choice")
    if facts is not None and facts.ext in AIFF_EXTS:
        return Eligible()
    return _rekordbox_blocks(rb, timing) or Eligible()


def same_track_quick(entry: dict, rb: Status, present: Present = "here") -> Verdict:
    """`same_track` from what is known without reading the file: a parked upgrade, the file there, the stored
    alignment `exact` or `shifted`, and for a file that isn't an AIFF (by its path) a rekordbox library that is `ready`
    or not there (`none`). For counts and screens (Upgrade all's number, `upgrade list`, the window's panels): the
    full check decodes the file (1-3 s). A track that passes can still be skipped by the run: no waveform, a
    disagreement in timing, a cloud track, rekordbox open (design §7.2)."""
    if not entry.get("upgrade"):
        return Skip("no_upgrade")
    if (gone := _where(present)) is not None:
        return gone
    if (entry["upgrade"].get("alignment") or {}).get("result") not in ("exact", "shifted"):
        return Skip("needs_choice")
    if PurePosixPath(entry.get("path") or "").suffix.lower() in AIFF_EXTS:
        return Eligible()
    return Skip("rekordbox_unreadable") if rb.state == "unreadable" else Eligible()


def convert(entry: dict, facts: FileFacts | None, rb: Status, timing: TimelineOffset | None, *,
            present: Present = "here") -> Verdict:
    """The user's own file becomes the download's format: a 16-bit/44.1 kHz AIFF with the clean tags, rekordbox's track
    pointed at it. Not for a file Discjockey downloaded, a file that already is that, or one rekordbox can't follow."""
    if (gone := _where(present)) is not None:
        return gone
    if entry.get("source") != OWN:
        return Skip("downloaded")
    if not (entry.get("artist") or "").strip() or not (entry.get("title") or "").strip():
        return Skip("no_name")
    if entry.get("upgrade"):
        return Skip("upgrade_waits")
    if facts is not None and is_clean_aiff(facts, entry):
        return Skip("clean_aiff")
    return _rekordbox_blocks(rb, timing) or Eligible()


def rename(entry: dict, facts: FileFacts | None, rb: Status, timing: TimelineOffset | None, *,
           present: Present = "here", clean_path: str | None = None) -> Verdict:
    """An own clean AIFF gets its clean name. `clean_path` is the path that name would be (the NameReserver's answer
    with the file's own name free); the file is named already when it is that path."""
    if (gone := _where(present)) is not None:
        return gone
    if entry.get("source") != OWN:
        return Skip("downloaded")
    if not (entry.get("artist") or "").strip() or not (entry.get("title") or "").strip():
        return Skip("no_name")
    if entry.get("upgrade"):
        return Skip("upgrade_waits")
    if facts is None or not is_clean_aiff(facts, entry):
        return Skip("needs_convert")
    if clean_path is not None and fold(clean_path) == fold(entry.get("path") or ""):
        return Skip("named_already")
    return _rekordbox_blocks(rb, timing, audio_changes=False) or Eligible()


def aiff_action(entry: dict, facts: FileFacts | None, rb: Status, timing: TimelineOffset | None,
                present: Present = "here", clean_path: str | None = None) -> tuple[str, Verdict]:
    """The one rule that says what making a file a clean AIFF means for this track (plan stage D §0.1): ("convert",
    Eligible) when Convert can run, else ("rename", Eligible) when Rename can, else the more telling refusal:
    Convert's, except `clean_aiff` (the file is a clean AIFF, so the name is what is left to say): then Rename's
    answer (`named_already`, or what rekordbox's state says about a rename). Every "all" scope, a selection and
    `aiff convert <track>` ask this; only `rename(...)` and `aiff rename` ask Rename alone."""
    converting = convert(entry, facts, rb, timing, present=present)
    if isinstance(converting, Eligible):
        return "convert", converting
    renaming = rename(entry, facts, rb, timing, present=present, clean_path=clean_path)
    if isinstance(renaming, Eligible) or converting.reason == "clean_aiff":
        return "rename", renaming
    return "convert", converting


def place(entry: dict, rb: Status, timing: TimelineOffset | None, *, present: Present) -> Verdict:
    """Download again on a song with a parked upgrade puts that version in where the missing file was (issue 43, D9,
    `convert.place_parked`): there must be a parked upgrade, and the file must be gone (`present` "missing"; "here":
    `not_missing`, "away": `away`). Nothing about the audio can refuse it (the edit is placed as it is when it isn't
    the same one, the offset is a best guess when unknown); only rekordbox can: a library that can't be read, a track
    in Cloud Library Sync."""
    if not entry.get("upgrade"):
        return Skip("no_upgrade")
    if present != "missing":
        return Skip("not_missing" if present == "here" else "away")
    return _rekordbox_blocks(rb, timing, audio_changes=False) or Eligible()


def place_quick(entry: dict, rb: Status, present: Present) -> Verdict:
    """`place` from what is known without reading rekordbox's tracks (the Auto-upgrade phase's set, the dry run)."""
    return place(entry, rb, None, present=present)
