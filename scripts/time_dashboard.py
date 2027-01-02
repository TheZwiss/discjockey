"""How long the Dashboard's and the Sync page's answers take, and how big they are, on a made-up library.

    uv run python scripts/time_dashboard.py [--songs 20000] [--playlists 40] [--crates 300] [--plan 5000]
                                           [--reports 500] [--rows 200] [--repeat 5]

Builds a throwaway library in a temporary folder (removed at the end; the real support folder, music folder and
rekordbox are never touched) and asks it what the window asks: `songs` songs in `playlists` playlists, of which `plan`
have no file yet (the Sync plan's rows) and one in five of the others has its file in a watched import folder of `crates`
crates; `reports` run reports of `rows` rows. Prints, in milliseconds, the first `dashboard()` (it derives the Sync plan)
and the smallest of `repeat` later ones of `dashboard()` and of `sync_preview()`, and the size of each answer's JSON.
The limit for a change to either is +20 % or +50 ms. Tested in tests/test_time_dashboard.py with a tiny library."""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

NOW = datetime(2027, 1, 2, 12, 0)
SOURCE_ID = "0DiscjockeyExampleList"


def build(temp: Path, a: argparse.Namespace):
    """The library under `temp` (the music folder, the support folder and the watched folder); returns its `Paths`."""
    from discjockey import config, db, library
    from discjockey.hub import views
    from discjockey.models import FetchedPlaylist, SourceTrack, StoredRead
    from discjockey.planner import ENTRY_KEYS

    root = temp / "music"
    paths = library.Paths(root, support=temp / "support")
    for folder in (paths.data, paths.support, paths.library, paths.reports):
        folder.mkdir(parents=True, exist_ok=True)
    library.write_music_folder(paths.support, root)
    watched = temp / "watched"
    watched.mkdir()
    paths.playlists_file.write_text("".join(
        f"List_{n:02} = https://open.spotify.com/playlist/{n:02}{SOURCE_ID[2:]}\n" for n in range(a.playlists)))
    lines = config.load_playlists(paths.playlists_file)
    library.save_state(paths, library.empty_state())  # library.db, so the watched folder can be added
    with db.connect(paths.db_file) as conn:
        db.add_watched_folder(conn, watched, NOW)

    state = library.load_state(paths)  # of this library.db: a save of another generation is refused
    tracks: list[list[SourceTrack]] = [[] for _ in lines]
    have = a.songs - a.plan  # the rest have no record: the plan downloads them
    for i in range(a.songs):
        n, key = i % len(lines), f"s{i:06}"
        tracks[n].append(SourceTrack(key, f"Title {i}", (f"Artist {i % 900}",), "Album", None, 200000, None))
        if i >= have:
            continue
        name = f"Artist {i % 900} - Title {i}.aiff"
        if i % 5 == 0:
            path = watched / f"Crate {i // 5 % a.crates:03}" / name
        else:
            path = paths.library / lines[n].folder / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(b"x")
        entry = dict.fromkeys(ENTRY_KEYS)
        entry.update(aliases=[], rejected_sources=[], in_playlists=True, artist=f"Artist {i % 900}", title=f"Title {i}",
                     duration_ms=200000, folder=lines[n].folder,
                     path=str(path) if path.is_relative_to(watched) else str(path.relative_to(root)),
                     status="lossless", source="qobuz", source_id=key, source_format="flac",
                     added="2026-10-13T22:15:00", last_attempt="2026-10-13", last_upgrade_check="2027-01-01")
        state["tracks"][key] = entry
    library.save_state(paths, state)
    with db.connect(paths.db_file) as conn:
        fetched = [FetchedPlaylist(line, tracks[n], []) for n, line in enumerate(lines)]
        db.store_read(conn, StoredRead("sync", NOW, fetched, lines, []), None, now=NOW)

    sections = [views.NEW_FILE_SECTIONS[0], views.PROBLEM_SECTIONS[0], "checked", "queued"]
    for r in range(a.reports):
        stamp = f"2026-{1 + r // 300:02}-{1 + r % 28:02}_{r % 24:02}{r % 60:02}{r % 60:02}"
        results = [{"section": sections[i % len(sections)], "track_id": f"s{i:06}", "folder": lines[0].folder,
                    "artist": f"Artist {i}", "title": f"Title {i}", "note": "", "status": "lossless", "source": "qobuz",
                    "cutoff_hz": None, "path": None, "error_kind": None} for i in range(a.rows)]
        (paths.reports / f"{stamp}.json").write_text(json.dumps(
            {"started": "2026-10-13T10:00:00", "finished": "2026-10-13T10:10:00", "exit_code": 0, "results": results}))
    return paths


def api_of(paths):
    """A hub on `paths` with this Mac taken out: a fixed clock and no browsers; rekordbox isn't running, and where its
    library would be is the empty folder `DISCJOCKEY_REKORDBOX` names."""
    from discjockey.hub.api import HubApi, Services

    api = HubApi(paths.support, None, Services(
        which=lambda tool: f"/opt/homebrew/bin/{tool}", now=lambda: NOW, home=Path("/nonexistent-home"),
        applications=(), rekordbox_running=lambda: False))
    api._attach(paths)
    return api


def timed(call, repeat: int) -> tuple[float, dict]:
    """The smallest of `repeat` runs of `call` in ms, and its last answer."""
    best = None
    for _ in range(repeat):
        start = time.perf_counter()
        answer = call()
        taken = (time.perf_counter() - start) * 1000
        best = taken if best is None else min(best, taken)
    if not answer.get("ok", True):
        raise SystemExit(f"the call failed: {answer}")
    return best, answer


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for name, value in (("songs", 20000), ("playlists", 40), ("crates", 300), ("plan", 5000), ("reports", 500),
                        ("rows", 200), ("repeat", 5)):
        p.add_argument(f"--{name}", type=int, default=value)
    a = p.parse_args(argv)
    with tempfile.TemporaryDirectory() as temp:
        where = Path(temp).resolve()
        os.environ["DISCJOCKEY_SUPPORT"] = str(where / "support")
        os.environ["DISCJOCKEY_REKORDBOX"] = str(where / "rekordbox")
        (where / "rekordbox").mkdir()
        paths = build(where, a)
        api = api_of(paths)
        first, _ = timed(api.dashboard, 1)
        dash, answer = timed(api.dashboard, a.repeat)
        preview, plan = timed(api.sync_preview, a.repeat)
        rows = sum(len(g["actions"]) for g in plan["groups"])
        print(f"dashboard: first {first:.0f} ms, then {dash:.0f} ms, {len(json.dumps(answer)):,} bytes")
        print(f"sync_preview: {preview:.0f} ms, {len(json.dumps(plan)):,} bytes, {rows:,} rows")


if __name__ == "__main__":
    main()
