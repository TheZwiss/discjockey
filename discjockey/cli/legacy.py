"""The old command line, what is left of it: `setup`, the one word whose replacement is not built yet. `parser.route`
sends it here; `setup` and this file leave with V4.7b (issue 39 phase 4). The sync is `sync run` of the new command
line; the bare `discjockey [flags]` sync is gone (`parser.SYNC_MOVED_WORDS` says so). Started by `python -m discjockey`
(discjockey/__main__.py), which prepares the tools first.

`setup` takes the library lock, so nothing changes under a running sync. Exit codes: 0 done, 2 setup problem or no
music folder, 3 another run holds the library lock (or the support lock stayed held), 130 stopped. The words themselves
live in `setup_cmd.py`."""
from __future__ import annotations

import argparse
import sys

from .. import library
from ..library import LockHeld, NoLibrary

LOCK_HELD = "Another Discjockey run is still going. Wait until it has finished."


def parse_args(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="discjockey",
        description="Keep your lossless DJ library in sync with your Spotify, Qobuz, SoundCloud and YouTube Music "
                    "playlists. The sync is `discjockey sync run`; `discjockey help` lists every command.")
    commands = p.add_subparsers(
        dest="command", metavar="command", title="commands", required=True,
        description="setup: one-time logins")
    commands.add_parser("setup", description="One-time logins.")
    return p.parse_args(argv)


def missing_text(folder) -> str:
    return (f"Your music folder isn't there: {folder}\nConnect the drive it is on, or choose another folder in the "
            "Discjockey window (Settings, Music folder). Nothing was changed.")


def main(argv: list[str] | None = None) -> int:
    parse_args(sys.argv[1:] if argv is None else argv)
    resolved = library.resolve_paths()
    if resolved.problem == "missing":
        print(missing_text(resolved.music_folder))
        return 2
    paths = resolved.paths
    try:
        from .. import setup_cmd
        if paths is None:  # `setup` is the one word, and it asks for a music folder first
            paths = setup_cmd.ask_music_folder(resolved.support)
        with library.run_lock(paths.lock):  # nothing may change under a running sync
            return setup_cmd.run_setup(paths)
    except NoLibrary as e:
        print(e)
        return 2
    except LockHeld:
        print(LOCK_HELD)
        return 3
    except library.SupportBusy as e:  # the support lock stayed held for 2 seconds: say so, no traceback
        print(e)
        return 3
    except KeyboardInterrupt:  # Ctrl-C while logging in or at a question
        print("\nStopped.")
        return 130
    except EOFError:  # no keyboard to type into, e.g. started from a prompt that cannot take input
        print("\nDiscjockey needs to ask you something but cannot read your answer here. "
              "Run it in a Terminal window.")
        return 2
