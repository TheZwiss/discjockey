"""`short_name.install`: the two-line script that makes `discjockey` a word of the Terminal (`app install-command`,
design §2.1). Every test works in `tmp_path`; the end-to-end line of the command is tests/test_cli_tools_app.py."""
import errno
import os
import stat

import pytest

from discjockey import short_name, tool_updates, words
from discjockey.hub import outcomes

TARGET = "/Applications/Discjockey.app/Contents/MacOS/Discjockey"


def install(folder, target=TARGET, *, dry_run=False, path_env=""):
    return short_name.install(folder, target, dry_run=dry_run, path_env=path_env)


def test_it_writes_the_two_lines_executable(tmp_path):
    done = install(tmp_path / "bin")
    file = tmp_path / "bin" / "discjockey"
    assert file.read_text() == f'#!/bin/sh\nexec {TARGET} "$@"\n'
    assert stat.S_IMODE(file.stat().st_mode) == 0o755
    assert (done.outcome, done.reason, done.data["state"]) == ("ok", None, "written")
    assert done.data == {"file": str(file), "folder": str(tmp_path / "bin"), "runs": TARGET, "on_path": False,
                         "state": "written"}
    assert os.listdir(tmp_path / "bin") == ["discjockey"]  # no temp file left


def test_a_target_with_a_space_is_quoted_for_the_shell(tmp_path):
    install(tmp_path, "/Users/dj/My Apps/Discjockey")
    assert (tmp_path / "discjockey").read_text() == "#!/bin/sh\nexec '/Users/dj/My Apps/Discjockey' \"$@\"\n"
    assert short_name.runs_of((tmp_path / "discjockey").read_text()) == "/Users/dj/My Apps/Discjockey"


def test_the_same_script_again_is_already_and_writes_nothing(tmp_path):
    install(tmp_path)
    file = tmp_path / "discjockey"
    os.utime(file, (1, 1))
    done = install(tmp_path)
    assert (done.outcome, done.data["state"]) == ("ok", "already")
    assert done.message == words.SHORT_NAME_SAME.format(file=file) + words.SHORT_NAME_SAME_OFF_PATH
    assert file.stat().st_mtime == 1


def test_its_own_script_that_runs_another_copy_is_rewritten(tmp_path):
    install(tmp_path, "/old/place/discjockey")
    done = install(tmp_path)
    assert done.data["state"] == "written"
    assert (tmp_path / "discjockey").read_text() == short_name.script_text(TARGET)


@pytest.mark.parametrize("text", [
    "#!/bin/sh\necho hi\n",
    '#!/bin/sh\nexec /usr/bin/python3 "$@"\n',  # a script of the same shape that runs something else
    '#!/bin/sh\nexec /x/discjockey "$@"\necho more\n',  # more than the two lines
    '#!/bin/sh\nexec /x/discjockey --flag "$@"\n',  # not one word
    "", "binary \x00 text",
])
def test_a_file_that_is_not_its_own_is_refused_and_untouched(tmp_path, text):
    (tmp_path / "discjockey").write_text(text)
    for dry in (False, True):
        done = install(tmp_path, dry_run=dry)
        assert (done.outcome, done.reason) == ("refused", "exists")
        assert done.message == words.SHORT_NAME_NOT_OURS.format(file=tmp_path / "discjockey")
    assert (tmp_path / "discjockey").read_text() == text and os.listdir(tmp_path) == ["discjockey"]


def test_a_symlink_a_folder_and_an_unreadable_file_at_the_name_are_refused(tmp_path):
    (tmp_path / "real").write_text("x")
    (tmp_path / "a").mkdir()
    os.symlink(tmp_path / "real", tmp_path / "a" / "discjockey")
    (tmp_path / "b" / "discjockey").mkdir(parents=True)
    (tmp_path / "c").mkdir()
    (tmp_path / "c" / "discjockey").write_bytes(b"\xff\xfe not utf-8")
    for folder in ("a", "b", "c"):
        for dry in (False, True):
            done = install(tmp_path / folder, dry_run=dry)
            assert (done.outcome, done.reason) == ("refused", "exists"), folder
    assert (tmp_path / "real").read_text() == "x" and (tmp_path / "b" / "discjockey").is_dir()


def test_a_symlink_to_its_own_script_is_still_not_overwritten(tmp_path):
    """A link is somebody's arrangement: the file it points at is not written through it."""
    install(tmp_path / "real")
    (tmp_path / "bin").mkdir()
    os.symlink(tmp_path / "real" / "discjockey", tmp_path / "bin" / "discjockey")
    assert install(tmp_path / "bin").reason == "exists"


def test_a_dir_that_is_a_file_is_a_usage_error_also_on_a_dry_run(tmp_path):
    (tmp_path / "bin").write_text("x")
    for dry in (False, True):
        done = install(tmp_path / "bin", dry_run=dry)
        assert (done.outcome, done.reason) == ("bad_args", "usage")
        assert done.message == words.SHORT_NAME_NOT_A_FOLDER.format(folder=tmp_path / "bin")
    assert (tmp_path / "bin").read_text() == "x"


def test_a_dir_below_a_regular_file_is_a_usage_error_naming_the_file_on_a_dry_run_and_the_write(tmp_path):
    (tmp_path / "afile").write_text("x")
    for dry in (True, False):
        done = install(tmp_path / "afile" / "sub", dry_run=dry)
        assert (done.outcome, done.reason) == ("bad_args", "usage")
        assert done.message == words.SHORT_NAME_BELOW_A_FILE.format(typed=tmp_path / "afile" / "sub", file=tmp_path / "afile")
        assert done.message == f"--dir names {tmp_path / 'afile' / 'sub'}, but {tmp_path / 'afile'} is a file, not a folder."
    assert os.listdir(tmp_path) == ["afile"] and (tmp_path / "afile").read_text() == "x"


def test_a_dry_run_makes_no_file_and_not_the_folder_either(tmp_path):
    done = install(tmp_path / "deep" / "bin", dry_run=True)
    assert (done.outcome, done.reason, done.data["state"]) == ("ok", None, "would_write")
    assert done.message == words.SHORT_NAME_DRY.format(file=tmp_path / "deep" / "bin" / "discjockey", runs=TARGET) \
        + words.SHORT_NAME_DRY_OFF_PATH
    assert list(tmp_path.iterdir()) == []


def test_a_dry_run_says_already_as_the_write_does(tmp_path):
    install(tmp_path)
    done = install(tmp_path, dry_run=True)
    assert done.data["state"] == "already" and done.message.startswith(str(tmp_path / "discjockey"))


def test_a_folder_it_cannot_write_to_is_failed_on_a_dry_run_and_on_the_write(tmp_path):
    folder = tmp_path / "ro"
    folder.mkdir()
    folder.chmod(0o555)
    try:
        for deeper in (folder, folder / "new" / "bin"):  # the folder itself, and one whose nearest parent is read-only
            for dry in (False, True):
                done = install(deeper, dry_run=dry)
                assert (done.outcome, done.reason) == ("failed", "failed"), (deeper, dry)
                assert "isn't allowed to write there" in done.message and "Nothing was changed" in done.message
        assert list(folder.iterdir()) == []
    finally:
        folder.chmod(0o755)


def test_a_write_error_leaves_no_temp_file_and_says_the_disks_words(tmp_path, monkeypatch):
    def full(*a, **k):
        raise OSError(errno.ENOSPC, "no space")

    monkeypatch.setattr(os, "replace", full)
    done = install(tmp_path)
    assert (done.outcome, done.reason) == ("failed", "failed")
    assert done.message == words.SHORT_NAME_FAILED.format(file=tmp_path / "discjockey",
                                                          reason=tool_updates.disk_reason(OSError(errno.ENOSPC, "")))
    assert "the disk is full" in done.message and os.listdir(tmp_path) == []


# --- the PATH ---

def test_on_the_path_means_a_non_empty_entry_that_is_the_folder_after_tilde_and_symlinks(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    real = tmp_path / ".local" / "bin"
    real.mkdir(parents=True)
    link = tmp_path / "link"
    os.symlink(real, link)
    for entry in (str(real), f"{real}/", "~/.local/bin", str(link), f"/nowhere{os.pathsep}{real}"):
        assert short_name.on_path(real, entry), entry
    assert short_name.on_path(link, str(real))  # also the other way round
    for entry in ("", os.pathsep, "/usr/bin", str(tmp_path / ".local"), str(tmp_path / ".local" / "bin" / "x")):
        assert not short_name.on_path(real, entry), entry


def test_on_the_path_the_answer_has_no_step_and_says_it_works_now(tmp_path):
    done = install(tmp_path, path_env=f"/usr/bin{os.pathsep}{tmp_path}")
    assert done.data["on_path"] is True and done.person_steps == []
    assert done.message == words.SHORT_NAME_WRITTEN.format(file=tmp_path / "discjockey")


def test_off_the_path_the_answer_carries_the_step_with_the_exact_line(tmp_path):
    done = install(tmp_path / "bin", path_env="/usr/bin")
    step = done.person_steps[0]
    assert step["id"] == "step:add_to_path" and step["then"] == "where"
    assert step["say"] == ('Add this line to ~/.zprofile, then open a new Terminal tab: '
                           f'`export PATH="{tmp_path / "bin"}:$PATH"`.')
    assert done.message == words.SHORT_NAME_OFF_PATH.format(file=tmp_path / "bin" / "discjockey")


def test_an_already_written_script_off_the_path_still_carries_the_step(tmp_path):
    install(tmp_path)
    done = install(tmp_path, path_env="/usr/bin")
    assert done.data["state"] == "already" and [s["id"] for s in done.person_steps] == ["step:add_to_path"]


def test_a_dry_run_off_the_path_says_so_in_its_message_and_gives_no_person_step(tmp_path):
    done = install(tmp_path, dry_run=True, path_env="/usr/bin")
    assert done.person_steps == [] and done.data["on_path"] is False and done.data["state"] == "would_write"
    assert done.message == (words.SHORT_NAME_DRY.format(file=tmp_path / "discjockey", runs=TARGET)
                            + words.SHORT_NAME_DRY_OFF_PATH)


def test_the_exported_line_escapes_what_a_double_quoted_shell_word_reads(tmp_path):
    folder = tmp_path / 'we"ird $HOME `x` back\\slash'
    step = install(folder, path_env="/usr/bin").person_steps[0]
    assert f'export PATH="{tmp_path}/we\\"ird \\$HOME \\`x\\` back\\\\slash:$PATH"' in step["say"]


def test_the_step_is_one_of_the_outcomes_table():
    assert outcomes.person_step("add_to_path", folder="/x/bin")["say"] == (
        'Add this line to ~/.zprofile, then open a new Terminal tab: `export PATH="/x/bin:$PATH"`.')
