"""Which buttons an answer offers (`Action`, `shapes/common.py`, its rules included): the one home of that rule, over
the answer as built. It stands beside `views`, not in it: it names commands of `catalog`, which imports `views` through
`select`. `HubApi` calls it last; `views.upgrade_ways`, whose buttons belong to the ways it builds, imports it when it
runs."""
from __future__ import annotations

from collections.abc import Mapping, Sequence

from .. import aiff_plan, words
from ..missing import AWAY_REASONS
from ..upgrades import LOSSLESS_VERSION
from . import catalog, ids
from .shapes.common import ActionId


def _action(method: ActionId, label: str, command: str, *, tip: str | None = None, primary: bool = False,
            blocked_text: str | None = None) -> dict:
    return {"id": method, "label": label, "tip_text": tip, "primary": primary, "blocked": blocked_text is not None,
            "blocked_text": blocked_text, "command": command}


def upgrade_button(way: str, keys: Sequence[str], label: str, blocked_text: str | None = None) -> dict:
    """The filled button that puts the parked better versions of the songs `keys` in the `way` (`same_track` or
    `new_track`). `blocked_text`: why it can't run now (rekordbox being open is no block, the job says so)."""
    return _action("upgrade", label, catalog.typed("upgrade apply", *keys, "--way", way.replace("_", "-")),
                   primary=True, blocked_text=blocked_text)


def discard_button(keys: Sequence[str], asked: Sequence[str] = (), missing_files: int = 0) -> dict:
    """The button that deletes the parked better versions of the songs `keys`; it asks first (the dry run's question).
    With none it is blocked and its command names `asked`, which answers each song as it stands; `missing_files` says
    how many of those have a new version that Discard leaves because their file is missing."""
    why = words.discard_missing_blocked(missing_files) if missing_files else words.NOTHING_TO_DISCARD
    return _action("upgrade", words.discard_label(len(keys)), catalog.typed("upgrade discard", *(keys or asked)),
                   tip=words.DISCARD_TIP_MANY if len(keys) > 1 else words.DISCARD_TIP,
                   blocked_text=None if keys else why)


def _resume(batch_id: int, left: int) -> dict:
    """The button that goes on with a stopped Convert or upgrade batch."""
    return _action("batch_resume", words.resume_label(left), catalog.typed("batch resume", ids.fmt("aiff", batch_id)),
                   tip=words.RESUME_TIP)


def group_action(key: str, n: int, stopped: Mapping | None) -> dict | None:
    """The head button of the To-do group `key` (`upgrade_ready`, `cdj`; None for any other): Resume while the group's
    newest batch is stopped with items left (`stopped`: `{batch_id, left}`), else Upgrade all or Convert all over the
    `n` songs that can run now, from two on (one song's own button does it)."""
    if key not in ("upgrade_ready", "cdj"):
        return None
    if stopped:
        return _resume(stopped["batch_id"], stopped["left"])
    if n < 2:
        return None
    if key == "upgrade_ready":
        return _action("upgrade_all", words.upgrade_all_label(n), catalog.typed("upgrade apply", "--all"))
    return _action("make_aiff", words.convert_all_label(n), catalog.typed("aiff convert", "--all", "--todo", "cdj"))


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
        return [_resume(stopped["batch_id"], stopped["left"])]
    return [_action("make_aiff", words.MAKE_AIFF,
                    catalog.typed("aiff convert", "--all", *_in_view(lib["view"], lib["key"])),
                    tip=words.MAKE_AIFF_TIP)]


def _aiff_step(detail: Mapping, rb_state: str, running: bool) -> dict | None:
    """Convert or Rename for a file that is there, when the step can run or waits for a reason the AIFF card explains.
    Filled for a lossless file, a file the CDJs refuse and a Rename; any other lossy file only offers it: an AIFF of it
    costs space and is no recommendation."""
    aiff = detail["aiff"]
    if detail["file_state"] != "here" or not aiff or not (aiff["action"] or aiff["why_not"] in aiff_plan.BLOCKED):
        return None
    method: ActionId = "rename" if aiff["action"] == "rename" else "convert"
    return _action(method, words.aiff_label(aiff["action"]), catalog.typed(f"aiff {method}", detail["track_id"]),
                   primary=method == "rename" or bool(aiff["cdj"]) or not aiff["lossy"],
                   blocked_text=words.aiff_blocked_text(aiff["why_not"], aiff["action"], rb_state, running))


def _wants_bought_file(detail: Mapping) -> bool:
    """Whether a file the user buys can help: the song isn't lossless and no lossless version waits for its decision.
    A song whose file waits as missing has no such decision: it takes one while Download again is its action."""
    if detail["status"] == "lossless":
        return False
    if missing := detail["missing"]:
        return missing["action"] == "download_again"
    return not (detail["upgrade"] and detail["upgrade"]["what"] == LOSSLESS_VERSION)


def track_actions(detail: Mapping, group: str | None, rb_state: str, running: bool, gap: str | None,
                  never: bool) -> list[dict]:
    """The buttons of one song's details (`detail`: `track().track` as built, before `actions`). `group`: the To-do
    group it stands in for what it is (`views.own_group`); `rb_state` / `running`: rekordbox's cached state; `gap`: why
    no sync would search for another version (`views.search_gap`); `never`: it is on Never download. While a
    decision stands (`detail["decision"]`) its own foot is the filled button, and the AIFF step and "Open in To-do"
    wait for it. A song with an open rekordbox check is not hidden from here: the check comes first."""
    key, missing, free = detail["track_id"], detail["missing"], detail["decision"] is None
    step = _aiff_step(detail, rb_state, running) if free else None
    todo = None
    # a file the CDJs refuse is To-do's CDJ item: the AIFF step stands in for going there
    if free and detail["in_todo"] and not (step and detail["aiff"]["cdj"]):
        # on the list without a group of its own: its "Is this the same song?" question is open
        todo = _action("todo", words.OPEN_IN_TODO, catalog.typed("todo list", "--group", group or "same_song"))
    first = (step, todo) if step and step["primary"] else (todo, step)
    offered = [a for a in first if a]
    if not missing:
        has_file = detail["status"] != "missing"
        offered.append(_action("search_candidates", words.WRONG_SONG if has_file else words.FIND_A_VERSION,
                               catalog.typed("version search", key), primary=free and not has_file))
        # the dialog's "None of these": the pages leave it out. It is `ops.reject_problem`'s rule: a song in no
        # playlist would never be searched again, so nothing is offered; one on Never download or in switched-off
        # playlists can be changed, so it is blocked and says so; a file that isn't there can't be moved
        if has_file and gap != "no_playlist":
            offered.append(_action("reject_current", words.NONE_OF_THESE, catalog.typed("version reject", key),
                                   blocked_text=words.SEARCH_GAP[gap] if gap
                                   else words.file_state_text(detail["file_state"])))
        # the way off Never download for a song that has a file: the Sync page lists only the songs it would download
        if has_file and never:
            offered.append(_action("never_download", words.ALLOW_DOWNLOADS, catalog.typed("track download", key)))
    if _wants_bought_file(detail):
        # `ops.bought_dest`: nothing is written where the song's drive or watched folder is away
        away = detail["file_state"] in AWAY_REASONS
        offered.append(_action("add_bought_file", words.PUT_FILE_BACK if missing else words.GET_LOSSLESS_FILE,
                               catalog.typed("version add-file", key, "PATH"),
                               blocked_text=words.file_state_text(detail["file_state"]) if away else None))
    if group == "other" and detail["file_state"] == "here":
        offered.append(_action("show_in_finder", words.SHOW_IN_FINDER, catalog.typed("open file", key),
                               primary=free and not any(a["primary"] for a in offered)))
    checking = (detail["decision"] or {}).get("kind") == "check"  # first in the decision order
    if detail["hidden"] or (group and not checking):
        offered.append(_action("hide", words.UNHIDE if detail["hidden"] else words.HIDE,
                               catalog.typed("track unhide" if detail["hidden"] else "track hide", key)))
    return offered
