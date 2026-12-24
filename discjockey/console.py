"""The console front end: turns core events into terminal lines (`follow.py` prints a job's events with it)."""
from __future__ import annotations

import sys

from .events import (AccountUsage, ActionFinished, ActionStarted, BatchProgress, Checked, Message, Progress,
                     SourceChosen, StepChanged, Waiting)
from .report import folder_label
from .words import step_doing

VERBS = {"adopt_bought": "Adding bought file", "acquire": "Downloading", "upgrade": "Looking for a better version"}
SHORT = {"new_lossless": "lossless", "new_not_lossless": "not lossless", "fake": "fake lossless",
         "upgrade_ready": "better version found, waiting for you", "checked": "no better version yet",
         "bought": "bought file added",
         "redownloaded": "downloaded again", "missing": "not found",
         "queued": "waiting for the next run", "errors": "error"}


def _size(n: float) -> str:
    return f"{n / 1_000_000:.1f} MB"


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
            self.header = (f"[{event.index}/{event.total}] {VERBS[a.kind]} [{folder_label(a.folder)}] "
                           f"{a.track.first_artist} - {a.track.title}")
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
            if event.track_id:  # `lead` is "" only in a job's log from before every batch had words (`job follow`)
                self._line(f"{event.lead or 'Upgrading'} {event.done + 1} of {event.total}: {event.name}")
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
        elif isinstance(event, Progress):
            if event.unit == "bytes":
                total = f" of {_size(event.total)}" if event.total else ""
                self._status(f"    {step_doing(event.step)} {_size(event.done)}{total}")
            else:
                total = f" of {event.total:.0f} s" if event.total else ""
                self._status(f"    {step_doing(event.step)} {event.done:.0f} s{total}")
        elif isinstance(event, Waiting):
            self._status(f"    {event.label}: {event.remaining:.0f} s")
        elif isinstance(event, ActionFinished):
            r = event.result
            note = f" ({r.note})" if r.note and r.section in ("errors", "queued", "fake",
                                                                 "new_not_lossless", "new_lossless",
                                                                 "upgrade_ready") else ""
            self._line(f"    -> {SHORT.get(r.section, r.section)}{note}")
