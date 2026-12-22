"""The buttons an answer offers (`hub/actions.py`, `Action` in `shapes/common.py`): each action names a method of the
catalogue and a command line the command line's own parser takes, songs and folders with any name included."""
import json
import shlex
from pathlib import Path
from typing import get_args

import pytest

from discjockey.cli import parser
from discjockey.hub import actions, catalog, ids
from discjockey.hub.shapes.common import ActionId

NAMES = ("Hard Bounce", "Bob's \"Peak\" › Time")
# every form of a song's key: a Spotify token, `service:id` for the other services, a user's own file
SPOTIFY_KEY = "4uLU6hMCjMI75M1A2tKUQC"
KEYS = (SPOTIFY_KEY, *(f"{prefix}Qx2Lr0vB7-_9" for prefix in ids.SERVICE_PREFIXES), "local:3")

LIBRARY_CASES = [c for c in json.loads(
    (Path(__file__).parent / "fixtures" / "parity" / "library.json").read_text(encoding="utf-8"))["cases"]
    if c["fn"] == "library_actions"]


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
