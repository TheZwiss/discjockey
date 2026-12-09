"""The macOS Trash (issue 51, plan `docs/2026-12-08-issue51-dont-want-plan.md` §2.4, D8–D10): the one place that puts a
music file of the user's in the Trash, and the only code in Discjockey that takes a file out of a watched folder.
`trash.py` is its one caller; nothing else removes a file there (the parked downloads in `Upgrades ready/` are
Discjockey's own and go through `library.delete_parked`).

Why Finder and not `NSFileManager.trashItemAtURL`: that call does not record where the file came from on many macOS
versions, so Finder offers no Put Back for it. Finder's own `delete` does, and Put Back is the undo this feature promises
(there is no undo in Discjockey). So `send` asks Finder over Apple Events through `/usr/bin/osascript`, one file per
call (each answer is its own, Stop works between files). The path is a script argument (`argv`), never spliced into the
script text. macOS asks once whether the app the step runs in may control Finder (Discjockey for the window, the
terminal app for a command); a refusal (error -1743 / -1744) is `finder_refused`, and there is no fallback to a Trash
without Put Back.

Finder deletes a file on a drive with no Trash (a network share) at once, after its own dialog: a permanent delete this
program never does. `refusal` therefore checks, before Finder is asked, that the file's volume is local (Foundation's
`NSURLVolumeIsLocalKey`); anything it cannot tell counts as not local.

The seam: `DISCJOCKEY_TRASH=<folder>` replaces the real Trash. `send` then renames the file into that folder (its name,
else ` 2`, ` 3` … before the extension when the name is taken) and neither Finder nor the volume check is touched.
`tests/conftest.py` sets it for every test and makes `_osascript`, the one place a process starts, raise, so nothing in
the suite can reach the real Trash.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

ENV = "DISCJOCKEY_TRASH"
TIMEOUT_S = 60
FINDER_REFUSED_CODES = ("-1743", "-1744")  # "not authorised to send Apple events", "no user interaction allowed"
UNKNOWN_PLACE = "the Trash"  # where a file went when Finder didn't say

NO_TRASH = "no_trash"
FINDER_REFUSED = "finder_refused"
TRASH_FAILED = "trash_failed"

# The script Finder runs: it moves the file (given as the first argument, a POSIX path) to the Trash and answers where
# the trashed item is. The path never appears in the script's text.
SCRIPT = (
    "on run argv",
    'tell application "Finder"',
    "set trashed to delete (POSIX file (item 1 of argv) as alias)",
    "return POSIX path of (trashed as alias)",
    "end tell",
    "end run",
)


class TrashRefused(Exception):
    """The file was not moved to the Trash: `reason` is `finder_refused` (macOS didn't let the app this runs in ask Finder) or
    `trash_failed` (anything else; Finder's own message is `detail`). The file is where it was."""

    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(f"{reason}: {detail}" if detail else reason)
        self.reason = reason
        self.detail = detail


def seam() -> Path | None:
    """The folder that replaces the real Trash (`DISCJOCKEY_TRASH`), or None."""
    folder = os.environ.get(ENV)
    return Path(folder) if folder else None


def _local_volume(path: Path) -> bool:
    """Whether the file's volume is a local one (a network share or other drive with no Trash is not). Foundation answers;
    a question it cannot answer counts as no."""
    try:
        from Foundation import NSURL, NSURLVolumeIsLocalKey
        found, local, _ = NSURL.fileURLWithPath_(str(path)).getResourceValue_forKey_error_(None, NSURLVolumeIsLocalKey, None)
    except Exception:  # noqa: BLE001 - no Foundation, or it failed: leave the file alone
        return False
    return bool(found and local)


def refusal(path: Path | str) -> str | None:
    """`no_trash` for a file on a volume that is not local (Finder would delete it at once instead of trashing it, D9),
    else None. Always None under the seam."""
    if seam() is not None:
        return None
    return None if _local_volume(Path(path)) else NO_TRASH


def command(path: Path | str) -> list[str]:
    """The `osascript` command line that asks Finder to trash `path`: the script in `-e` pieces, then the path, which
    is the script's `argv`."""
    return ["/usr/bin/osascript", *(a for line in SCRIPT for a in ("-e", line)), str(path)]


def _osascript(path: Path | str) -> subprocess.CompletedProcess:
    """Runs `command(path)` and waits (`TIMEOUT_S`). The one place a process starts, so a test replaces it."""
    return subprocess.run(command(path), capture_output=True, text=True, timeout=TIMEOUT_S, check=False)


def _free_name(folder: Path, name: str) -> Path:
    """`folder/name`, or with ` 2`, ` 3` … before the extension when taken: what Finder does in the Trash."""
    target = folder / name
    stem, suffix = os.path.splitext(name)
    n = 1
    while os.path.lexists(target):
        n += 1
        target = folder / f"{stem} {n}{suffix}"
    return target


def _to_seam(path: Path, folder: Path) -> str:
    folder.mkdir(parents=True, exist_ok=True)
    target = _free_name(folder, path.name)
    shutil.move(str(path), str(target))
    return str(target)


def _failure(done: subprocess.CompletedProcess) -> TrashRefused:
    """What `osascript`'s non-zero answer means: macOS refusing the Apple event is `finder_refused`, anything else
    `trash_failed` with the last line osascript said."""
    said = (done.stderr or "").strip()
    if any(f"({code})" in said for code in FINDER_REFUSED_CODES):
        return TrashRefused(FINDER_REFUSED, said)
    last = said.splitlines()[-1] if said else f"osascript ended with {done.returncode}"
    return TrashRefused(TRASH_FAILED, last)


def send(path: Path | str) -> str:
    """Moves one file to the Trash and returns where it went (its new absolute path; `UNKNOWN_PLACE` when Finder did not
    say). Under the seam a rename into the seam folder, else Finder (D8). Raises `TrashRefused`; the file is then where it
    was. The caller has checked `refusal` and that the file is there."""
    path = Path(path)
    folder = seam()
    if folder is not None:
        try:
            return _to_seam(path, folder)
        except OSError as e:
            raise TrashRefused(TRASH_FAILED, str(e)) from None
    try:
        done = _osascript(path)
    except subprocess.TimeoutExpired:
        if not os.path.lexists(path):  # the Apple event was with Finder and it finished: the file went
            return UNKNOWN_PLACE
        raise TrashRefused(TRASH_FAILED, f"Finder did not answer within {TIMEOUT_S} seconds") from None
    except OSError as e:
        raise TrashRefused(TRASH_FAILED, str(e)) from None
    if done.returncode != 0:
        raise _failure(done)
    if os.path.lexists(path):  # Finder said yes and the file is still there: not trashed
        raise TrashRefused(TRASH_FAILED, "the file is still where it was")
    return (done.stdout or "").strip() or UNKNOWN_PLACE
