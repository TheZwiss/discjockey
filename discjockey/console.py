"""The console front end: turns core events into terminal lines (`follow.py` prints a job's events with it)."""
from __future__ import annotations

import sys

from .events import (AccountUsage, ActionFinished, ActionStarted, BatchProgress, Checked, Message, Progress,
                     ReadingPlaylist, SourceChosen, StepChanged, Waiting)
from .report import folder_label
from .words import step_doing

VERBS = {"adopt_bought": "Adding bought file", "acquire": "Downloading", "upgrade": "Looking for a better version"}
# What happened to a finished song, where its badge doesn't say it: these sections' badges name a quality, or (a queued
# song's) nothing but the section
HAPPENED = {"checked": "no better version yet", "bought": "bought file added", "redownloaded": "downloaded again",
            "queued": "waiting for the next run"}
# The sections whose note adds to those words: where a file is from, why a song waits or failed
NOTED = ("errors", "queued", "fake", "new_not_lossless", "new_lossless", "upgrade_ready")
# of those, the sections whose note is the file's own line (`quality.quality_line`), which says where it is from
SOURCED = ("fake", "new_not_lossless")


class ConsolePrinter:
    """Call it with every event. Progress and pauses share one line that is overwritten in place; what the window's card
    keeps beside them (where a file comes from, what its length check found, today's count) stays as lines."""

    def __init__(self, verbose: bool = False, out=None):
        self.verbose, self._out = verbose, out  # None: whatever sys.stdout is at the time of writing
        self.status_len = 0
        self.header = ""  # the "[3/12] Downloading ..." line, printed once the track shows any work
        self.in_song = False  # a song is in work: what is said of it is indented under its header
        self.waiting_notes: set[str] = set()  # reasons already announced for tracks that only wait

    @property
    def out(self):
        return self._out or sys.stdout

    def _status(self, text: str) -> None:
        pad = max(0, self.status_len - len(text))
        self.out.write("\r" + text + " " * pad)
        self.out.flush()
        self.status_len = len(text)

    def _clear(self) -> None:
        if self.status_len:
            self.out.write("\r" + " " * self.status_len + "\r")
            self.status_len = 0

    def _line(self, text: str) -> None:
        self._clear()
        self.out.write(text + "\n")
        self.out.flush()

    def _show_header(self) -> None:
        if self.header:
            header, self.header = self.header, ""
            self._line(header)

    def _say(self, text: str | None, warning: bool = False) -> None:
        """A line that stays, under the song in work when there is one; nothing without words."""
        if not text:
            return
        self._show_header()
        indent = "  ! " if warning else "    " if self.in_song else ""
        self._line(indent + text)

    def __call__(self, event: object) -> None:
        if isinstance(event, (ActionStarted, StepChanged)):
            self.in_song = True
        elif isinstance(event, ActionFinished):
            self.in_song = False
        if isinstance(event, ActionStarted):
            a = event.action
            left = f" · {event.left_text}" if event.left_text else ""  # the run's time left, as the window's says it
            self.header = (f"[{event.index}/{event.total}] {VERBS[a.kind]} [{folder_label(a.folder)}] "
                           f"{a.track.first_artist} - {a.track.title}{left}")
        elif isinstance(event, ActionFinished) and event.result.section == "queued" and self.header:
            # nothing was tried for this track (e.g. --limit reached): one line for all of them, not one each
            self.header = ""
            if event.result.note not in self.waiting_notes:
                self.waiting_notes.add(event.result.note)
                self._line(f"  Further downloads wait for the next run ({event.result.note}).")
        elif isinstance(event, (StepChanged, Progress, ActionFinished)) or (
                isinstance(event, Waiting) and event.remaining > 0):
            self._show_header()
            self._show_progress(event)
        elif isinstance(event, Waiting):
            self._clear()
        elif isinstance(event, SourceChosen):  # one line per source tried: a second one follows a file that was no use
            self._say(event.from_text)
        elif isinstance(event, Checked):
            self._say(event.text, warning=not event.ok)
        elif isinstance(event, AccountUsage):  # the count a sync starts from, then each counted download's new one
            self._say(event.text)
        elif isinstance(event, BatchProgress):  # one line per track, in the batch's own words
            if event.track_id:
                self._line(f"{event.lead} {event.done + 1} of {event.total}: {event.name}")
        elif isinstance(event, ReadingPlaylist):  # which one, as the window's card says it
            self._line(event.text)
        elif isinstance(event, Message):
            if event.level == "info":
                self._line(event.text)
            elif event.level == "warning":
                self._line(f"  ! {event.text}")
            elif self.verbose:
                self._show_header()
                self._line(f"    {event.text}")

    def _show_progress(self, event: object) -> None:
        if isinstance(event, StepChanged):
            self._status(f"    {event.text}...")
        elif isinstance(event, Progress):  # "Downloading · 3.2 of 41.0 MB · 12 s left"
            parts = (step_doing(event.step), event.text, event.left_text)
            self._status("    " + " · ".join(part for part in parts if part))
        elif isinstance(event, Waiting):
            self._status(f"    {event.label}: {event.remaining:.0f} s")
        elif isinstance(event, ActionFinished):  # what the window says: the badge and the words beside it
            r, badge, happened = event.result, event.badge, HAPPENED.get(event.result.section)
            note = f" ({r.note})" if r.note and r.section in NOTED else ""
            # a lossy file's source, as the window's list of songs says it, where no note says it
            sourced = (note and r.section in SOURCED) or r.source == "manual"  # "bought file added" says it
            text = badge["row_text"] if badge["chip"] == "lossy" and not sourced else badge["text"]
            # a badge that speaks of no quality only names its section, so what happened stands in for it
            said = (happened, text, badge["line_text"]) if badge["quality"] else (happened or text,)
            self._line(f"    -> {' · '.join(words for words in said if words)}{note}")
