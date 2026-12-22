"""Which buttons an answer offers (`Action`, `shapes/common.py`, its rules included): the one home of that rule, over
the answer as built. It stands beside `views`, not in it: it names commands of `catalog`, which imports `views` through
`select`. `HubApi` calls it last."""
from __future__ import annotations

from collections.abc import Mapping

from .. import words
from . import catalog, ids
from .shapes.common import ActionId


def _action(method: ActionId, label: str, command: str, *, tip: str | None = None, primary: bool = False,
            blocked_text: str | None = None) -> dict:
    return {"id": method, "label": label, "tip_text": tip, "primary": primary, "blocked": blocked_text is not None,
            "blocked_text": blocked_text, "command": command}


def _in_view(view: str, key: str | None) -> list[str]:
    """`--in` for a Library view (`catalog.ALL_NARROWS`), no words for All tracks."""
    if view == "all":
        return []
    return ["--in", view if key is None else f"{view}:{key}"]


def library_actions(lib: Mapping) -> list[dict]:
    """The buttons of a Library view's header (`lib`: `views.library`'s answer): Make AIFF, or Resume while the
    Library's newest Convert batch is stopped; none for a view that is gone, an empty library or a view where the
    button's command (`--all --in <view>`, `views.library_files`) finds no file, `also` files counted."""
    if not lib["has_any_file"] or lib["gone"] or lib["library_empty"]:
        return []
    if stopped := lib["aiff_stopped"]:
        return [_action("batch_resume", words.resume_label(stopped["left"]),
                        catalog.typed("batch resume", ids.fmt("aiff", stopped["batch_id"])), tip=words.RESUME_TIP)]
    return [_action("make_aiff", words.MAKE_AIFF,
                    catalog.typed("aiff convert", "--all", *_in_view(lib["view"], lib["key"])),
                    tip=words.MAKE_AIFF_TIP)]
