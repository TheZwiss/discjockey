"""Issue 51 G1b-1: the seam to the macOS Trash (`discjockey/macos_trash.py`, plan §2.4, D8–D10). Nothing here starts
osascript or touches the real Trash: conftest sets DISCJOCKEY_TRASH and makes `_osascript` raise, and the Finder tests put
a fake in its place."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from discjockey import macos_trash


def test_every_test_runs_with_the_trash_seam_and_no_way_to_ask_finder(tmp_path):
    folder = macos_trash.seam()
    assert folder is not None and folder.is_dir() and not str(folder).startswith(str(Path.home() / ".Trash"))
    with pytest.raises(AssertionError, match="asked Finder"):
        macos_trash._osascript(tmp_path / "x.aiff")


def test_send_under_the_seam_moves_the_file_into_the_folder_and_returns_where_it_went(tmp_path):
    file = tmp_path / "Artist - Title.aiff"
    file.write_bytes(b"audio")
    went = macos_trash.send(file)
    assert not file.exists()
    assert Path(went) == macos_trash.seam() / "Artist - Title.aiff" and Path(went).read_bytes() == b"audio"


def test_a_taken_name_gets_2_3_before_the_extension(tmp_path):
    names = []
    for n in range(3):
        file = tmp_path / f"d{n}" / "Artist - Title.aiff"
        file.parent.mkdir()
        file.write_bytes(bytes([n]))
        names.append(Path(macos_trash.send(file)).name)
    assert names == ["Artist - Title.aiff", "Artist - Title 2.aiff", "Artist - Title 3.aiff"]
    assert sorted(p.name for p in macos_trash.seam().iterdir()) == sorted(names)


def test_a_file_the_seam_cannot_move_is_trash_failed_and_stays(tmp_path):
    with pytest.raises(macos_trash.TrashRefused) as e:
        macos_trash.send(tmp_path / "gone.aiff")
    assert e.value.reason == "trash_failed" and e.value.detail


def test_the_refusal_is_none_under_the_seam_and_never_asks_foundation(monkeypatch, tmp_path):
    monkeypatch.setattr(macos_trash, "_local_volume", lambda path: pytest.fail("the seam skips the volume check"))
    assert macos_trash.refusal(tmp_path / "x.aiff") is None


def test_a_file_on_a_volume_that_is_not_local_is_no_trash(monkeypatch, tmp_path):
    monkeypatch.delenv(macos_trash.ENV)
    asked = []
    monkeypatch.setattr(macos_trash, "_local_volume", lambda path: asked.append(path) or False)
    assert macos_trash.refusal(tmp_path / "x.aiff") == "no_trash" and asked == [tmp_path / "x.aiff"]
    monkeypatch.setattr(macos_trash, "_local_volume", lambda path: True)
    assert macos_trash.refusal(tmp_path / "x.aiff") is None


def test_foundation_says_a_local_folder_is_local_and_an_unreadable_path_is_not(tmp_path):
    assert macos_trash._local_volume(tmp_path) is True  # read-only question to Foundation
    assert macos_trash._local_volume(tmp_path / "no" / "such") is False


# --- the Finder branch (never run: `_osascript` is replaced) ---

def completed(code=0, out="", err=""):
    return subprocess.CompletedProcess([], code, out, err)


def test_the_osascript_command_passes_the_path_as_an_argument_never_inside_the_script():
    path = '/Users/you/Music/A "quoted" - T\'itle.aiff'
    argv = macos_trash.command(path)
    assert argv[0] == "/usr/bin/osascript" and argv[-1] == path
    script = [argv[i + 1] for i, a in enumerate(argv) if a == "-e"]
    assert script == list(macos_trash.SCRIPT) and not any(path in line or "quoted" in line for line in script)
    assert "item 1 of argv" in " ".join(script) and 'tell application "Finder"' in script


def test_finder_branch_returns_the_trashed_path_finder_gave(monkeypatch, tmp_path):
    monkeypatch.delenv(macos_trash.ENV)
    file = tmp_path / "a.aiff"
    file.write_bytes(b"x")
    seen = []

    def finder(path):
        seen.append(path)
        file.unlink()  # Finder moved it
        return completed(0, "/Users/you/.Trash/a.aiff\n")
    monkeypatch.setattr(macos_trash, "_osascript", finder)
    assert macos_trash.send(file) == "/Users/you/.Trash/a.aiff" and seen == [file]


@pytest.mark.parametrize("code", ["-1743", "-1744"])
def test_a_refused_apple_event_is_finder_refused(monkeypatch, tmp_path, code):
    monkeypatch.delenv(macos_trash.ENV)
    file = tmp_path / "a.aiff"
    file.write_bytes(b"x")
    err = f"execution error: Not authorized to send Apple events to Finder. ({code})"
    monkeypatch.setattr(macos_trash, "_osascript", lambda path: completed(1, "", err))
    with pytest.raises(macos_trash.TrashRefused) as e:
        macos_trash.send(file)
    assert e.value.reason == "finder_refused" and file.exists()


def test_any_other_osascript_error_is_trash_failed_with_its_last_line(monkeypatch, tmp_path):
    monkeypatch.delenv(macos_trash.ENV)
    file = tmp_path / "a.aiff"
    file.write_bytes(b"x")
    monkeypatch.setattr(macos_trash, "_osascript", lambda path: completed(1, "", "noise\nFinder got an error: Can't delete. (-8060)"))
    with pytest.raises(macos_trash.TrashRefused) as e:
        macos_trash.send(file)
    assert (e.value.reason, e.value.detail) == ("trash_failed", "Finder got an error: Can't delete. (-8060)")


def test_a_timeout_or_a_missing_osascript_is_trash_failed(monkeypatch, tmp_path):
    monkeypatch.delenv(macos_trash.ENV)
    file = tmp_path / "a.aiff"
    file.write_bytes(b"x")

    def timeout(path):
        raise subprocess.TimeoutExpired("osascript", 60)
    monkeypatch.setattr(macos_trash, "_osascript", timeout)
    with pytest.raises(macos_trash.TrashRefused) as e:
        macos_trash.send(file)
    assert e.value.reason == "trash_failed" and "60 seconds" in e.value.detail

    def absent(path):
        raise FileNotFoundError("osascript")
    monkeypatch.setattr(macos_trash, "_osascript", absent)
    with pytest.raises(macos_trash.TrashRefused) as e:
        macos_trash.send(file)
    assert e.value.reason == "trash_failed"


def test_finder_saying_yes_while_the_file_is_still_there_is_not_a_success(monkeypatch, tmp_path):
    monkeypatch.delenv(macos_trash.ENV)
    file = tmp_path / "a.aiff"
    file.write_bytes(b"x")
    monkeypatch.setattr(macos_trash, "_osascript", lambda path: completed(0, "/x/.Trash/a.aiff"))
    with pytest.raises(macos_trash.TrashRefused) as e:
        macos_trash.send(file)
    assert e.value.reason == "trash_failed" and os.path.exists(file)


def test_finder_saying_nothing_is_still_a_success_when_the_file_went(monkeypatch, tmp_path):
    monkeypatch.delenv(macos_trash.ENV)
    file = tmp_path / "a.aiff"
    file.write_bytes(b"x")

    def finder(path):
        file.unlink()
        return completed(0, "")
    monkeypatch.setattr(macos_trash, "_osascript", finder)
    assert macos_trash.send(file) == macos_trash.UNKNOWN_PLACE


def test_a_timeout_after_finder_moved_the_file_is_a_success_and_a_timeout_with_the_file_there_is_a_failure(monkeypatch, tmp_path):
    monkeypatch.delenv(macos_trash.ENV)
    gone = tmp_path / "gone.aiff"
    gone.write_bytes(b"x")

    def late(path):
        gone.unlink()                                  # Finder finished after osascript was given up on
        raise subprocess.TimeoutExpired("osascript", 60)
    monkeypatch.setattr(macos_trash, "_osascript", late)
    assert macos_trash.send(gone) == macos_trash.UNKNOWN_PLACE

    there = tmp_path / "there.aiff"
    there.write_bytes(b"x")

    def never(path):
        raise subprocess.TimeoutExpired("osascript", 60)
    monkeypatch.setattr(macos_trash, "_osascript", never)
    with pytest.raises(macos_trash.TrashRefused) as e:
        macos_trash.send(there)
    assert e.value.reason == "trash_failed" and there.exists()
