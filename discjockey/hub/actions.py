"""Which buttons an answer offers (`Action`, `shapes/common.py`, its rules included): the one home of that rule, over
the answer as built. It stands beside `views`, not in it: it names commands of `catalog`, which imports `views` through
`select`. `HubApi` calls it last; the builders of `views` whose answers hold the buttons (`upgrade_ways`,
`_batch_item`, `track_decision`) import it when they run."""
from __future__ import annotations

from collections.abc import Mapping, Sequence

from .. import aiff_plan, words
from ..upgrades import LOSSLESS_VERSION
from . import catalog, ids, outcomes
from .shapes.common import ActionId


def _action(method: ActionId, label: str, command: str, *, tip: str | None = None, primary: bool = False,
            blocked_text: str | None = None) -> dict:
    return {"id": method, "label": label, "tip_text": tip, "primary": primary, "blocked": blocked_text is not None,
            "blocked_text": blocked_text, "command": command}


def way_words(way: str) -> tuple[str, str]:
    """`upgrade apply`'s words for the `way` (`same_track` or `new_track`)."""
    return "--way", way.replace("_", "-")


def upgrade_button(way: str, keys: Sequence[str], label: str, blocked_text: str | None = None) -> dict:
    """The filled button that puts the parked better versions of the songs `keys` in the `way` (`same_track` or
    `new_track`). `blocked_text`: why it can't run now (rekordbox being open is no block, the job says so)."""
    return _action("upgrade", label, catalog.typed("upgrade apply", *keys, *way_words(way)), primary=True,
                   blocked_text=blocked_text)


def discard_button(keys: Sequence[str], asked: Sequence[str] = ()) -> dict:
    """The button that deletes the parked better versions of the songs `keys`; it asks first (the dry run's question).
    With no song that has one it is blocked and its command names `asked`, which answers each song as it stands."""
    return _action("upgrade", words.discard_label(len(keys)), catalog.typed("upgrade discard", *(keys or asked)),
                   tip=words.DISCARD_TIP if len(keys) == 1 else words.DISCARD_TIP_MANY,
                   blocked_text=None if keys else words.NOTHING_TO_DISCARD)


def check_buttons(songs: Sequence[Mapping], *, from_sync: bool = False, aiff_id: str | None = None) -> dict:
    """Done and Undo (`CheckButtons`) for the songs `songs` (`views.undo_facts` of each: `{key, can_undo, reason,
    in_rekordbox}`, `reason` null without an open check). Done closes every song with an open check, Undo every song
    that can be undone now; a button and its command act on the same songs. Of a batch, `aiff_id` is the id its Done
    command takes and `from_sync` names its Undo after the sync. Neither is ever `blocked`: that rekordbox is open is the
    job's to say."""
    checked = [s for s in songs if s["reason"] is not None]
    undoable = [s for s in songs if s["can_undo"]]
    undo_ids = [s["key"] for s in undoable]
    reasons = [s["reason"] for s in undoable]
    done = undo = None
    if checked:
        named = ["--batch", aiff_id] if aiff_id else [s["key"] for s in checked]
        done = _action("rekordbox_checked", words.done_label(checked), catalog.typed("check done", *named),
                       primary=True)
    if undoable:
        undo = _action("undo_upgrade", words.undo_label(reasons, len(songs), from_sync),
                       catalog.typed("track undo", *undo_ids), tip=words.undo_tip(reasons))
    cant = len(songs) - len(undoable)
    return {"done": done, "undo": undo, "undo_ids": undo_ids,
            "cant_text": words.cant_undo_text(cant) if cant else None}


def resume_button(batch_id: int, left: int, *, primary: bool = False) -> dict:
    """The button that goes on with a stopped Convert or upgrade batch."""
    return _action("batch_resume", words.resume_label(left), catalog.typed("batch resume", ids.fmt("aiff", batch_id)),
                   tip=words.RESUME_TIP, primary=primary)


def again_button(method: ActionId, command: str) -> dict:
    """"Try again": the request of the batch job `method` once more, as `command` types it."""
    return _action(method, words.TRY_AGAIN, command, primary=True)


# the outcomes of an end that sending the same request again would only repeat: the person's own Stop, and a refusal
# (`changed` among them: the request carries the song's old rev)
_NO_SECOND_TRY = ("stopped", "refused")


def batch_next(result: Mapping, problem: Mapping | None, again: Mapping | None) -> dict:
    """`BatchEnd.resume` and `again` of a batch job: `result` as built, `problem` the failed job's `{kind, message}`
    (None for a batch that went through), `again` the request (`again_button`, None where there is none). `resume`
    goes on with the songs of this batch not reached yet; `again` sends the whole request once more, only when nothing
    of it was done, what was in the way is outside it and there is nothing to resume."""
    left = sum(r["state"] == "planned" for r in result["results"])
    resume = None
    if result["batch"] is not None and left:
        resume = resume_button(result["batch"], left, primary=True)
    repeats = (resume is not None or problem is None or result["done"]
               or outcomes.KIND_OUTCOME.get(problem["kind"]) in _NO_SECOND_TRY)
    return {"resume": resume, "again": None if repeats else again}


def group_action(key: str, n: int, stopped: Mapping | None) -> dict | None:
    """The head button of the To-do group `key` (`upgrade_ready`, `cdj`; None for any other): Resume while the group's
    newest batch is stopped with items left (`stopped`: `{batch_id, left}`), else Upgrade all or Convert all over the
    `n` songs that can run now, from two on (one song's own button does it)."""
    if key not in ("upgrade_ready", "cdj"):
        return None
    if stopped:
        return resume_button(stopped["batch_id"], stopped["left"])
    if n < 2:
        return None
    if key == "upgrade_ready":
        return _action("upgrade_all", words.upgrade_all_label(n), catalog.typed("upgrade apply", "--all"))
    return _action("make_aiff", words.convert_all_label(n),
                   catalog.typed("aiff convert", *scope_words({"kind": "cdj"})))


def in_view(view: str, key: str | None) -> list[str]:
    """`--in` for a Library view (`catalog.ALL_NARROWS`), no words for All tracks."""
    if view == "all":
        return []
    return ["--in", view if key is None else f"{view}:{key}"]


def scope_words(scope: Mapping) -> list[str]:
    """The words a typed `aiff convert` / `aiff rename` names the files of an AIFF `scope` with (`aiff_plan.plan`'s):
    the songs asked, else `--all` with the view's `--in` or the CDJ group's `--todo cdj` (`aiff rename` takes no
    `--todo`: a CDJ file is never a clean AIFF, so that plan never has a button)."""
    if scope["kind"] == "tracks":
        return list(scope["tracks"])
    if scope["kind"] == "cdj":
        return ["--all", "--todo", "cdj"]
    return ["--all", *in_view(scope["view"], scope["key"])]


def plan_block(plan: Mapping) -> tuple[str, str] | None:
    """Why an AIFF plan can't run, with its colour (`AiffPlan.blocked_tone`); None when it can. A drive that is too full
    comes first, in the problem tone (it takes more than a click); then rekordbox running while it holds a file of the
    plan, where the run would stop at once."""
    short = next((d for d in plan["space"] if not d["enough"]), None)
    if short:
        return words.short_drive_text(short), "problem"
    found = plan["rekordbox"]
    return (words.QUIT_FIRST, "muted") if found["running"] and found["needs_closed"] else None


def plan_run(plan: Mapping, origin: str, only: str | None) -> dict | None:
    """The button that runs the AIFF `plan` (`AiffPlan.run`); None with no file to change. `only` "rename" is Rename,
    of a selection or a collection; else a selection is Convert and a view or the CDJ group Make AIFF. `origin`
    "todo" words it as To-do does."""
    if not plan["total"]:
        return None
    scope = plan["scope"]
    method: ActionId = "rename" if only else "convert" if scope["kind"] == "tracks" else "make_aiff"
    block = plan_block(plan)
    label = words.aiff_run_label(plan["kinds"], plan["total"], scope["kind"] == "cdj" or origin == "todo")
    command = catalog.typed("aiff rename" if only else "aiff convert", *scope_words(scope))
    return _action(method, label, command, primary=True, blocked_text=block[0] if block else None)


def library_actions(lib: Mapping) -> list[dict]:
    """The buttons of a Library view's header (`lib`: `views.library`'s answer): Make AIFF, or Resume while the
    Library's newest Convert batch is stopped; none for a view that is gone, an empty library or a view where the
    button's command (`--all --in <view>`, `views.library_files`) finds no file, `also` files counted."""
    if not lib["has_any_file"] or lib["gone"] or lib["library_empty"]:
        return []
    if stopped := lib["aiff_stopped"]:
        return [resume_button(stopped["batch_id"], stopped["left"])]
    view = {"kind": "lossless", "view": lib["view"], "key": lib["key"]}
    return [_action("make_aiff", words.MAKE_AIFF, catalog.typed("aiff convert", *scope_words(view)),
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


def track_actions(detail: Mapping, group: str | None, rb_state: str, running: bool) -> list[dict]:
    """The buttons of one song's details (`detail`: `track().track` as built, before `actions`). `group`: the To-do
    group it stands in for what it is (`views.own_group`); `rb_state` / `running`: rekordbox's cached state. While a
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
        if has_file:  # the dialog's "None of these": the pages leave it out. A file that isn't there can't be moved
            offered.append(_action("reject_current", words.NONE_OF_THESE, catalog.typed("version reject", key),
                                   blocked_text=words.file_state_text(detail["file_state"])))
    if _wants_bought_file(detail):
        offered.append(_action("add_bought_file", words.PUT_FILE_BACK if missing else words.GET_LOSSLESS_FILE,
                               catalog.typed("version add-file", key, "PATH")))
    if group == "other" and detail["file_state"] == "here":
        offered.append(_action("show_in_finder", words.SHOW_IN_FINDER, catalog.typed("open file", key),
                               primary=free and not any(a["primary"] for a in offered)))
    checking = (detail["decision"] or {}).get("kind") == "check"  # first in the decision order
    if detail["hidden"] or (group and not checking):
        offered.append(_action("hide", words.UNHIDE if detail["hidden"] else words.HIDE,
                               catalog.typed("track unhide" if detail["hidden"] else "track hide", key)))
    return offered
