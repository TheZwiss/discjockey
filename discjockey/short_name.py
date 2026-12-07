"""The short name `discjockey` for the Terminal (`app install-command`, design §2.1): a two-line shell script in a
folder (`~/.local/bin` unless a person names another) that runs this program. The command line only reads the words and
prints the answer; what to write, what is its own file and whether the folder is on the PATH are decided here.

The script is `#!/bin/sh` and `exec <this program> "$@"`. Only a file that is such a script, running a program called
`Discjockey` or `discjockey`, counts as Discjockey's own and may be replaced; any other file, a symlink or a folder at
that name is left as it is. A dry run answers what the write would and makes no folder and no file."""
from __future__ import annotations

import os
import re
import shlex
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from . import tool_updates, words
from .hub import outcomes

NAME = "discjockey"
DEFAULT_FOLDER = Path("~/.local/bin")  # `expanduser`ed by the caller
_SCRIPT = re.compile(r'#!/bin/sh\nexec (.+) "\$@"\n')
_OWN_PROGRAMS = ("Discjockey", "discjockey")  # the last part of the program an own script runs (the app's binary, the checkout's launcher)


@dataclass(frozen=True)
class Installed:
    """What `install` answers: the command line prints it as the envelope's own fields."""
    outcome: str  # ok | refused | bad_args | failed
    reason: str | None  # exists | usage | failed
    message: str
    data: dict
    person_steps: list[dict] = field(default_factory=list)


def script_text(target: str) -> str:
    """The two lines of the script, running `target` (an absolute path, quoted for the shell)."""
    return f'#!/bin/sh\nexec {shlex.quote(target)} "$@"\n'


def runs_of(text: str) -> str | None:
    """The program a script of this module runs, or None when `text` is not one of its own: the whole text is the two
    lines, the program is one shell word and its last part is Discjockey's."""
    found = _SCRIPT.fullmatch(text)
    if found is None:
        return None
    try:
        parts = shlex.split(found.group(1))
    except ValueError:
        return None
    if len(parts) != 1 or Path(parts[0]).name not in _OWN_PROGRAMS:
        return None
    return parts[0]


def on_path(folder: Path, path_env: str) -> bool:
    """Whether a non-empty entry of `path_env` is `folder` (`~` and symlinks resolved on both sides)."""
    here = _real(folder)
    return any(_real(Path(entry)) == here for entry in path_env.split(os.pathsep) if entry)


def _real(path: Path) -> Path:
    return Path(os.path.realpath(path.expanduser()))


def _escaped(folder: str) -> str:
    """`folder` for inside double quotes of a shell line."""
    for char in ("\\", '"', "$", "`"):
        folder = folder.replace(char, "\\" + char)
    return folder


def _nearest(folder: Path) -> Path:
    """`folder` itself when it exists, else the nearest parent that does (what the write would run into first)."""
    probe = folder
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    return probe


def _writable(folder: Path) -> bool:
    """Whether the folder, or its nearest existing parent when it is not there yet, takes a new file (and can be entered)."""
    return os.access(_nearest(folder), os.W_OK | os.X_OK)


def install(folder: Path, target: str, *, dry_run: bool, path_env: str) -> Installed:
    """Makes `folder/discjockey` run `target`, or says what it would (`dry_run`). A refusal is the same on a dry run: a
    folder name that is a file or lies below one (`bad_args`), a file there that is not ours (`refused`, `exists`), a
    folder that cannot be written to (`failed`)."""
    file = folder / NAME
    base = {"file": str(file), "folder": str(folder), "runs": target, "on_path": on_path(folder, path_env)}
    off_path = not base["on_path"]
    steps = [outcomes.person_step("add_to_path", folder=_escaped(str(folder)))] if off_path else []

    def answer(outcome: str, reason: str | None, message: str, state: str | None, steps=()) -> Installed:
        return Installed(outcome, reason, message, {**base, **({"state": state} if state else {})}, list(steps))

    nearest = _nearest(folder)
    if not nearest.is_dir():  # `folder` is a file, or a missing folder lies below one
        said = (words.SHORT_NAME_NOT_A_FOLDER.format(folder=folder) if nearest == folder
                else words.SHORT_NAME_BELOW_A_FILE.format(typed=folder, file=nearest))
        return answer("bad_args", "usage", said, None)
    if file.is_symlink() or (file.exists() and not file.is_file()):
        return answer("refused", "exists", words.SHORT_NAME_NOT_OURS.format(file=file), None)
    text = script_text(target)
    if file.exists():
        try:
            old = file.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):  # a file we cannot read is not ours to replace
            old = None
        if old is None or runs_of(old) is None:
            return answer("refused", "exists", words.SHORT_NAME_NOT_OURS.format(file=file), None)
        if old == text:
            message = words.SHORT_NAME_SAME.format(file=file) + (words.SHORT_NAME_SAME_OFF_PATH if off_path else "")
            return answer("ok", None, message, "already", steps)
    if dry_run:
        if not _writable(folder):
            return answer("failed", "failed", words.SHORT_NAME_FAILED.format(
                file=file, reason=tool_updates.disk_reason(PermissionError(13, "not writable"))), None)
        message = words.SHORT_NAME_DRY.format(file=file, runs=target) + (words.SHORT_NAME_DRY_OFF_PATH if off_path else "")
        return answer("ok", None, message, "would_write")  # a dry run asks nothing of the person yet
    try:
        _write(folder, file, text)
    except OSError as e:
        return answer("failed", "failed", words.SHORT_NAME_FAILED.format(file=file, reason=tool_updates.disk_reason(e)), None)
    message = (words.SHORT_NAME_OFF_PATH if off_path else words.SHORT_NAME_WRITTEN).format(file=file)
    return answer("ok", None, message, "written", steps)


def _write(folder: Path, file: Path, text: str) -> None:
    """The script into `file` by a temp file in the same folder and a rename: a reader never sees half of it, and an
    error leaves no temp file behind."""
    folder.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=f".{NAME}.", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.chmod(name, 0o755)
        os.replace(name, file)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise
