"""The command line's text pages (issue 39, design §4.2): `layout.py` is the page framework, `generic.py` prints any
payload as a page, and hand pages (library, to-do, sync, track, verdict and spectrum, runs) join it in later groups.
`page_for(command)` is the printer of a command: its hand page when it has one, else the generic one."""
from __future__ import annotations

from collections.abc import Callable
from functools import partial

from ...hub import catalog
from . import generic, report, todo, track, upgrade

HAND_PAGES: dict[str, Callable] = {"todo list": todo.page, "upgrade list": todo.page, "check list": todo.page,
                                   "missing list": todo.page,
                                   "track show": track.page, "report show": report.page, "report list": report.page}
# the generic page with a change of its own: these keep the headline the shape marks
ON_GENERIC: dict[str, Callable] = {"upgrade apply": upgrade.page, "upgrade discard": upgrade.page, "track undo": upgrade.page}


def headline_key(command: str | None, dry_run: bool = False) -> str | None:
    """The field the shape of `command`'s `data` marks as its page's headline (`F(..., headline=True)`), else None.
    `dry_run`: the shape of its `--dry-run`."""
    from ...hub import shapes
    from .. import housekeeping  # here: housekeeping reaches the parser, which reaches this package
    words = tuple((command or "").split())
    entry = next((e for e in catalog.ENTRIES if e.command == words and not e.planned), None)
    return shapes.headline(housekeeping.cli_data_shape(entry, dry_run)) if entry else None


def page_for(command: str | None, dry_run: bool = False) -> Callable:
    """The function that makes the page of `command` (an envelope's `command`): `page(payload, *, message, verbose,
    limit, offset)`. The generic one knows the field its shape marks as the headline."""
    hand = HAND_PAGES.get(command or "")
    return hand or partial(ON_GENERIC.get(command or "", generic.page), headline_key=headline_key(command, dry_run))
