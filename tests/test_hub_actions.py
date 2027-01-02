"""The buttons an answer offers (`hub/actions.py`, `Action` in `shapes/common.py`): each action names a method of the
catalogue and a command line the command line's own parser takes, songs and folders with any name included."""
import itertools
import json
import shlex
from pathlib import Path
from typing import get_args

import pytest

from discjockey.cli import call, parser
from discjockey.hub import actions, catalog, ids, views
from discjockey.hub.shapes.common import ActionId

NAMES = ("Hard Bounce", "Bob's \"Peak\" › Time")
# every form of a song's key: a Spotify token, `service:id` for the other services, a user's own file
SPOTIFY_KEY = "4uLU6hMCjMI75M1A2tKUQC"
KEYS = (SPOTIFY_KEY, *(f"{prefix}Qx2Lr0vB7-_9" for prefix in ids.SERVICE_PREFIXES), "local:3")

CASES = json.loads((Path(__file__).parent / "fixtures" / "parity" / "library.json").read_text(encoding="utf-8"))["cases"]
LIBRARY_CASES = [c for c in CASES if c["fn"] == "library_actions"]
TRACK_CASES = [c for c in CASES if c["fn"] == "track_actions"]
TODO_CASES = json.loads((Path(__file__).parent / "fixtures" / "parity" / "todo.json").read_text(encoding="utf-8"))["cases"]
WAYS_CASES = [c for c in TODO_CASES if c["fn"] == "upgrade_ways"]


def parsed(command: str) -> parser.Parsed:
    return parser.parse(shlex.split(command))


def test_every_action_id_is_a_method_of_the_catalogue_with_a_built_command():
    for method in get_args(get_args(ActionId)[0]):
        assert any(catalog.command_built(" ".join(e.command)) for e in catalog.by_method(method)), method


@pytest.mark.parametrize("key", KEYS)
def test_a_typed_command_hands_the_parser_every_key_form_of_a_song(key):
    assert parsed(catalog.typed("track show", key)).args == {"track_id": key}
    assert parsed(catalog.typed("track hide", key)).args == {"track_ids": [key]}
    assert ids.parse(key, ("track",)) == ids.Ident("track", key)


@pytest.mark.parametrize("name", NAMES)
def test_a_typed_command_keeps_a_name_with_spaces_quotes_and_arrows_one_word(name):
    assert parsed(catalog.typed("open file", name)).args == {"track_id": name}
    assert parsed(catalog.typed("version add-file", name, "PATH")).args == {"track_id": name, "path": "PATH"}
    where = f"playlist:{name}"
    assert parsed(catalog.typed("aiff convert", "--all", "--in", where)).flags.where == where


def test_typed_alone_is_the_command_and_an_unknown_one_raises():
    assert catalog.typed("aiff convert") == "aiff convert"
    for unknown in ("aiff explode", "aiff", ""):
        with pytest.raises(ValueError):
            catalog.typed(unknown)


@pytest.mark.parametrize("key, stopped, method", [
    ("upgrade_ready", None, "upgrade_all"), ("cdj", None, "make_aiff"), ("cdj", {"batch_id": 4, "left": 2}, "batch_resume")])
def test_a_groups_head_button_runs_the_method_it_names(key, stopped, method):
    button = actions.group_action(key, 3, stopped)
    line = parsed(button["command"])
    # a verb's own `--all` is a method of its own (`catalog.ALL_METHOD`, as `call.run` swaps it in)
    ran = (catalog.ALL_METHOD[" ".join(line.command)] if line.flags.all
           else call.choose(line.entries, line.flags, line.args).method)
    assert (button["id"], ran, button["primary"], button["blocked"]) == (method, method, False, False)


@pytest.mark.parametrize("case", LIBRARY_CASES, ids=lambda c: c["id"])
def test_a_library_view_offers_one_button_at_most_and_its_command_parses(case):
    (lib,) = case["args"]
    offered = actions.library_actions(lib)
    assert len(offered) <= 1
    for a in offered:
        assert not a["primary"] and not a["blocked"] and a["blocked_text"] is None
        line = parsed(a["command"])
        assert a["id"] in {e.method for e in line.entries}
        if a["id"] == "make_aiff":
            assert line.flags.all and line.flags.where == (
                None if lib["view"] == "all" else lib["view"] if lib["key"] is None else f"{lib['view']}:{lib['key']}")


def check_list(offered: list[dict]) -> None:
    """Rules 2, 4 and 5 of `Action`, over one list."""
    assert len({a["id"] for a in offered}) == len(offered), offered
    assert sum(a["primary"] for a in offered) <= 1, offered
    for a in offered:
        assert a["blocked"] == (a["blocked_text"] is not None), a


@pytest.mark.parametrize("case", TRACK_CASES, ids=lambda c: c["id"])
def test_a_songs_buttons_keep_the_rules_and_every_command_parses(case):
    offered = actions.track_actions(*case["args"])
    check_list(offered)
    for a in offered:
        line = parsed(a["command"])
        assert a["id"] in {e.method for e in line.entries}, a
        if a["id"] == "add_bought_file":
            assert line.args["path"] == "PATH"
        if a["id"] == "todo":
            assert line.args["filter"] == [shlex.split(a["command"])[-1]]


@pytest.mark.parametrize("key", (*KEYS, *(f"local:{name}" for name in NAMES)))
@pytest.mark.parametrize("case", WAYS_CASES, ids=lambda c: c["id"])
def test_every_way_offers_the_button_that_replaces_the_song_that_way(case, key):
    up = case["args"][0]
    offered = views.upgrade_ways(up, key)
    gone = up["why_not"] in ("away", "file_missing")  # no file, no way runs; New track says why
    for option in offered["options"]:
        button = option["button"]
        assert button["primary"] and button["blocked"] == gone == (button["blocked_text"] is not None)
        assert button["tip_text"] is None
        line = parsed(button["command"])
        assert button["id"] in {e.method for e in line.entries}
        assert (line.args["track_ids"], line.args["mode"]) == ([key], option["way"].replace("_", "-"))
    assert offered["way"] == offered["options"][0]["way"]
    assert offered["choice"] == (len(offered["options"]) == 2) == any(o["recommended"] for o in offered["options"])


@pytest.mark.parametrize("key", (*KEYS, *(f"local:{name}" for name in NAMES)))
def test_discard_names_the_song_and_is_not_the_main_button(key):
    button = actions.discard_button([key])
    line = parsed(button["command"])
    assert "upgrade" in {e.method for e in line.entries} and line.args["track_ids"] == [key]
    assert not button["primary"] and button["label"] == "Discard the new version" and button["tip_text"]


def test_discard_for_several_songs_names_them_and_with_none_to_discard_is_blocked():
    button = actions.discard_button(["local:a", "local:b"], ["local:a", "local:b", "local:c"])
    assert button["label"] == "Discard 2 new versions" and button["tip_text"].startswith("Deletes the new versions")
    assert parsed(button["command"]).args["track_ids"] == ["local:a", "local:b"] and not button["blocked"]
    none = actions.discard_button([], ["local:c"])
    assert (none["blocked"], none["blocked_text"]) == (True, "None of these has a new version")
    assert (none["label"], none["tip_text"]) == ("Discard the new version",
                                                 "Deletes the new version; it isn't offered again")
    assert parsed(none["command"]).args["track_ids"] == ["local:c"]


def test_the_rules_hold_for_every_mix_of_facts():
    steps = [None, *({"action": act, "why_not": why, "lossy": lossy, "cdj": cdj} for act, why, lossy, cdj in (
        ("convert", None, False, None), ("convert", None, True, None), ("convert", None, True, {"short": "x"}),
        ("rename", None, True, None), (None, "rekordbox_unreadable", True, None),
        ("convert", "cloud", False, None), ("rename", "rename_blocked", False, None), (None, "away", False, None)))]
    mixes = itertools.product(
        ("lossless", "not_lossless", "missing"), ("here", "offline", "folder_missing", "file_missing", "no_file"), (None, {"kind": "check"}), steps,
        (None, {"action": "download_again"}, {"action": "dont_want"}), (False, True), (False, True),
        (None, "cdj", "other", "weak"), (None, "no_playlist", "never", "switched_off", "sync_off", "retry_off"),
        (False, True))
    for status, file_state, decision, aiff, missing, in_todo, hidden, group, gap, never in mixes:
        detail = {"track_id": SPOTIFY_KEY, "status": status, "file_state": file_state, "decision": decision,
                  "aiff": aiff, "missing": missing, "in_todo": in_todo, "hidden": hidden, "upgrade": None}
        if (status == "missing") != (file_state == "no_file"):
            continue  # a song is missing exactly while it has no file
        offered = actions.track_actions(detail, group, "ready", True, gap, never)
        check_list(offered)
        none = [a for a in offered if a["id"] == "reject_current"]
        # beside "Wrong song?", for a song with a file, unless it is in no playlist; blocked where no sync would search
        # for it as things stand (`views.search_gap`), or its file isn't there
        assert bool(none) == (status != "missing" and not missing and gap != "no_playlist"), detail
        assert all(a["blocked"] == (gap is not None or file_state != "here") and not a["primary"] for a in none), detail
        # a bought file can take a missing file's place, but nothing is written where a drive or folder is away
        assert all(a["blocked"] == (file_state in ("offline", "folder_missing")) for a in offered
                   if a["id"] == "add_bought_file"), detail
        assert not decision or not {a["id"] for a in offered} & {"convert", "rename", "todo"}, detail
        assert not decision or not any(a["primary"] for a in offered), detail
        allow = [a for a in offered if a["id"] == "never_download"]  # for a song with a file that is on Never download
        assert bool(allow) == (never and status != "missing" and not missing), detail
        assert not any(a["blocked"] or a["primary"] for a in allow), detail


@pytest.mark.parametrize("running", (False, True))
def test_an_open_rekordbox_blocks_the_new_name_only(running):
    def step(act, state):
        detail = {"track_id": SPOTIFY_KEY, "status": "lossless", "file_state": "here", "decision": None,
                  "aiff": {"action": act, "why_not": None, "lossy": False, "cdj": None}, "missing": None,
                  "in_todo": False, "hidden": False, "upgrade": None}
        return actions.track_actions(detail, None, state, running, None, False)[0]

    assert step("rename", "ready")["blocked_text"] == (
        "rekordbox is open, so Discjockey can't point your track at the new name." if running else None)
    assert not step("convert", "ready")["blocked"] and not step("convert", "unreadable")["blocked"]
    assert not step("rename", "none")["blocked"]                       # no rekordbox on this Mac: nothing to point
    assert step("rename", "unreadable")["blocked"]
