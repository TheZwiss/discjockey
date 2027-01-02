import json
import re
import shutil
import unicodedata
from datetime import date, datetime
from pathlib import Path

import pytest

from discjockey import library, models, ops, quality
from discjockey.acquire import Ready
from discjockey.events import AccountUsage, Cancelled, CancelToken, Result, SourceChosen
from hub_helpers import records
from test_acquire import noise_flac
from discjockey.library import Paths, empty_state, load_state, save_state
from discjockey.models import Candidate
from discjockey.ops import OpProblem
from discjockey.pacing import Budget, NoPacer
from discjockey.planner import ENTRY_KEYS
from discjockey.settings import Account, Settings

NOW = datetime(2026, 10, 20, 12, 0, 0)
LOSSY = "Library/A/not_lossless/Artist - Song.aiff"


def make_entry(path=LOSSY, status="not_lossless", **kw):
    e = dict.fromkeys(ENTRY_KEYS)
    e.update(aliases=[], artist="Artist", title="Song", duration_ms=180000, folder="A", path=path, status=status,
             source="youtube_music", source_id="y1", source_format="opus", cutoff_hz=16000, rejected_sources=[],
             in_playlists=True, added="2026-10-01T10:00:00", last_attempt="2026-10-01",
             last_upgrade_check="2026-10-10")
    if status == "missing":
        e.update(path=None, source=None, source_id=None, source_format=None, cutoff_hz=None)
    e.update(kw)
    return e


def touch(paths, rel, data=b"old audio"):
    f = paths.root / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(data)
    return f


@pytest.fixture
def paths(tmp_path):
    p = Paths(tmp_path, support=tmp_path / ".support")
    p.data.mkdir()
    state = empty_state()
    state["tracks"]["t1aaaaaaa"] = make_entry()
    save_state(p, state)
    touch(p, LOSSY)
    return p


def shown(paths, tid="t1aaaaaaa"):
    """The rev a read showed: taken from the state as it was when the page asked."""
    return models.rev(load_state(paths)["tracks"].get(tid))


def oplog(paths):
    f = paths.reports / "operations.jsonl"
    return [json.loads(line) for line in f.read_text().splitlines()] if f.exists() else []


class NoiseFallback:
    """A source whose download is 30 s of real audio."""

    def download(self, cand, workdir, progress=None, section=None):
        out = workdir / f"{cand.source}_{cand.id}.flac"
        noise_flac(out, 30)
        return out


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")
def test_use_candidate_for_a_song_of_unknown_length(paths):
    """A record without a length (an own file the import couldn't measure) checks none: the version is placed and
    nothing is turned down for good."""
    state = load_state(paths)
    state["tracks"]["t1aaaaaaa"]["duration_ms"] = None
    assert models.track_of("t1aaaaaaa", state["tracks"]["t1aaaaaaa"]).duration_ms == 0
    cand = Candidate("youtube", "zzzzzzzzzzz", "Song", "Artist", 30.0, url="https://youtu.be/zzzzzzzzzzz")
    ops.use_candidate(paths, state, "t1aaaaaaa", cand, qobuz=None, fallback=NoiseFallback(), budget=None,
                      pacer=NoPacer(), now=lambda: NOW)
    e = load_state(paths)["tracks"]["t1aaaaaaa"]
    assert (e["source"], e["source_id"]) == ("youtube", "zzzzzzzzzzz")
    assert e["rejected_sources"] == ["youtube_music:y1"]  # only the replaced version, not the one just used


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")
def test_a_sample_is_not_used_for_a_song_of_unknown_length_and_not_held_against_the_version(paths):
    """Held to the length the version states, it fails; the version itself may be right, so it can be tried again."""
    state = load_state(paths)
    state["tracks"]["t1aaaaaaa"]["duration_ms"] = None
    cand = Candidate("youtube", "zzzzzzzzzzz", "Song", "Artist", 200.0, url="https://youtu.be/zzzzzzzzzzz")
    with pytest.raises(OpProblem, match="than this version says") as excinfo:
        ops.use_candidate(paths, state, "t1aaaaaaa", cand, qobuz=None, fallback=NoiseFallback(), budget=None,
                          pacer=NoPacer(), now=lambda: NOW)
    assert excinfo.value.kind == "failed"
    e = load_state(paths)["tracks"]["t1aaaaaaa"]
    assert e["rejected_sources"] == [] and e["path"] == LOSSY and (paths.root / LOSSY).read_bytes() == b"old audio"


def test_snapshot_and_rev():
    e = make_entry(upgrade={"file": "Upgrades ready/A/x.aiff"})
    assert models.snapshot(e) == {"status": "not_lossless", "path": LOSSY, "source": e.get("source"),
                                  "source_id": e.get("source_id"), "upgrade_file": "Upgrades ready/A/x.aiff",
                                  "upgrade_source": None, "upgrade_source_id": None, "upgrade_found": None}
    assert models.snapshot(None) is None and models.rev(None) is None
    rev = models.rev(e)
    assert re.fullmatch(r"[0-9a-f]{10}", rev) and models.rev(dict(e)) == rev
    assert len({rev, models.rev({**e, "status": "lossless"}), models.rev({**e, "path": "Library/A/B.aiff"}),
                models.rev({**e, "upgrade": {"file": "Upgrades ready/A/y.aiff"}}), models.rev({**e, "upgrade": None})}) == 5
    assert models.rev({**e, "hidden": True, "title": "Other"}) == rev  # only the snapshot's facts count


def test_a_hide_that_could_not_be_saved_leaves_the_record_as_it_was(paths, monkeypatch):
    state = load_state(paths)

    def failing(paths, state):
        raise library.StateError("disk full")
    monkeypatch.setattr(library, "save_state", failing)
    with pytest.raises(library.StateError):
        ops.set_hidden(paths, state, "t1aaaaaaa", True)
    assert not state["tracks"]["t1aaaaaaa"].get("hidden")


def test_hide_and_unhide(paths):
    done = ops.run_single(paths, "hide", "t1aaaaaaa", shown(paths),
                          lambda state: ops.set_hidden(paths, state, "t1aaaaaaa", True), now=lambda: NOW)
    assert done.result.section == "hidden" and done.recovered == []
    assert load_state(paths)["tracks"]["t1aaaaaaa"]["hidden"] is True
    assert "(hidden)" in paths.not_lossless_md.read_text()
    ops.run_single(paths, "unhide", "t1aaaaaaa", shown(paths),
                   lambda state: ops.set_hidden(paths, state, "t1aaaaaaa", False), now=lambda: NOW)
    assert load_state(paths)["tracks"]["t1aaaaaaa"]["hidden"] is False
    assert "(hidden)" not in paths.not_lossless_md.read_text()
    assert [(r["operation"], r["result"]) for r in oplog(paths)] == [("hide", "done"), ("unhide", "done")]
    assert oplog(paths)[0] == {"time": "2026-10-20T12:00:00", "track_id": "t1aaaaaaa", "artist": "Artist",
                               "title": "Song", "operation": "hide", "result": "done",
                               "message": "hidden from the to-do list"}


def test_refused_when_the_track_changed_in_the_meantime(paths):
    expect = shown(paths)
    state = load_state(paths)  # meanwhile the console placed a lossless file
    state["tracks"]["t1aaaaaaa"] = make_entry(path="Library/A/Artist - Song.aiff", status="lossless")
    save_state(paths, state)
    before = load_state(paths)
    called = []
    with pytest.raises(OpProblem) as excinfo:
        ops.run_single(paths, "hide", "t1aaaaaaa", expect, lambda s: called.append(1), now=lambda: NOW)
    assert excinfo.value.kind == "changed" and "changed in the meantime" in str(excinfo.value)
    assert excinfo.value.reason == "rev_changed" and excinfo.value.data == {"rev": shown(paths)} and expect != shown(paths)
    assert excinfo.value.next == [{"run": "track show t1aaaaaaa", "why": "the song as it is now, with its rev"}]
    assert called == [] and load_state(paths) == before
    assert oplog(paths)[-1]["result"] == "changed"


def test_unknown_track_is_refused(paths):
    with pytest.raises(OpProblem) as excinfo:
        ops.run_single(paths, "hide", "nope", "0123456789", lambda s: None, now=lambda: NOW)
    assert excinfo.value.kind == "changed"
    with pytest.raises(OpProblem) as excinfo:  # no expect: the entry is still looked up
        ops.run_single(paths, "hide", "nope", None, lambda s: None, now=lambda: NOW)
    assert excinfo.value.kind == "changed"


def test_without_expect_the_entry_is_not_checked(paths):
    state = load_state(paths)
    state["tracks"]["t1aaaaaaa"] = make_entry(path="Library/A/Artist - Song.aiff", status="lossless")
    save_state(paths, state)
    done = ops.run_single(paths, "hide", "t1aaaaaaa", None,
                          lambda s: ops.set_hidden(paths, s, "t1aaaaaaa", True), now=lambda: NOW)
    assert done.result.section == "hidden"


def test_pending_steps_are_recovered_first(paths):
    src, dst = ".discjockey/.tmp/t2/x.aiff", "Library/B/Other - Two.aiff"
    touch(paths, src, b"placed")
    state = load_state(paths)
    state["pending"].append({"track_id": "t2", "renames": [[src, dst]],
                             "entry": make_entry(path=dst, status="lossless", title="Two", artist="Other")})
    save_state(paths, state)
    seen = {}

    def do(state):
        seen["pending"] = list(state["pending"])
        return ops.set_hidden(paths, state, "t1aaaaaaa", True)

    done = ops.run_single(paths, "hide", "t1aaaaaaa", shown(paths), do, now=lambda: NOW)
    assert seen["pending"] == [] and (paths.root / dst).read_bytes() == b"placed"
    assert done.recovered and done.recovered[0][1] is True and "Two" in done.recovered[0][0]
    assert load_state(paths)["tracks"]["t2"]["path"] == dst


def test_an_unexpected_error_is_logged_and_passed_on(paths):
    def boom(state):
        raise OSError("disk full")

    with pytest.raises(OSError):
        ops.run_single(paths, "hide", "t1aaaaaaa", shown(paths), boom, now=lambda: NOW)
    assert oplog(paths)[-1]["result"] == "failed" and "disk full" in oplog(paths)[-1]["message"]
    assert paths.not_lossless_md.exists()  # rewritten whatever happened


def test_a_refusal_from_the_operation_is_logged(paths):
    def refuse(state):
        raise OpProblem("Not possible.")

    with pytest.raises(OpProblem):
        ops.run_single(paths, "hide", "t1aaaaaaa", shown(paths), refuse, now=lambda: NOW)
    assert oplog(paths)[-1]["result"] == "refused" and oplog(paths)[-1]["message"] == "Not possible."


def test_the_result_is_a_result(paths):
    done = ops.run_single(paths, "hide", "t1aaaaaaa", shown(paths),
                          lambda state: ops.set_hidden(paths, state, "t1aaaaaaa", True), now=lambda: NOW)
    assert isinstance(done.result, Result) and done.result.track_id == "t1aaaaaaa"


# --- a bought file dropped into the window ---

def bought(tmp_path, name="My Purchase.wav", data=b"RIFF bought audio"):
    downloads = tmp_path / "Downloads"
    downloads.mkdir(exist_ok=True)
    f = downloads / name
    f.write_bytes(data)
    return f


def add(paths, src, analyze=lambda p: ("pcm_s16le", None), tid="t1aaaaaaa"):
    state = load_state(paths)
    return ops.add_bought_file(paths, state, tid, src, analyze=analyze, now=lambda: NOW), state


def test_a_bought_file_for_a_song_whose_file_is_missing_goes_nowhere_near_superseded(paths, tmp_path):
    """Issue 43 §3, §7.2: nothing is there to supersede; the song's row takes the bought file's place and the mark goes."""
    from discjockey import db
    (paths.root / LOSSY).unlink()
    with db.connect(paths.db_file) as conn:
        conn.execute("UPDATE files SET missing_since = '2026-11-10T09:00:00'")
        (file_id,) = conn.execute("SELECT id FROM files").fetchone()
    state = load_state(paths)
    assert state["tracks"]["t1aaaaaaa"]["missing_since"]
    result, state = add(paths, bought(tmp_path))
    e = state["tracks"]["t1aaaaaaa"]
    assert result.section == "bought" and e["path"] == "Library/A/Artist - Song.wav" and e["status"] == "lossless"
    assert not (paths.root / "Superseded").exists()
    assert (paths.root / e["path"]).read_bytes() == b"RIFF bought audio"
    with db.connect(paths.db_file) as conn:
        assert conn.execute("SELECT id, path, missing_since FROM files").fetchall() == [
            (file_id, "A/Artist - Song.wav", None)]
    assert not load_state(paths)["tracks"]["t1aaaaaaa"].get("missing_since")


def test_bought_wav_is_filed_under_the_expected_name(paths, tmp_path):
    src = bought(tmp_path)
    before = (src.read_bytes(), src.stat().st_mtime_ns)
    result, state = add(paths, src)
    e = state["tracks"]["t1aaaaaaa"]
    assert result.section == "bought"
    assert e["path"] == "Library/A/Artist - Song.wav" and e["status"] == "lossless" and e["source"] == "manual"
    assert (paths.root / e["path"]).read_bytes() == b"RIFF bought audio"
    assert (paths.root / "Superseded/A/Artist - Song.aiff").read_bytes() == b"old audio"  # the lossy one, kept
    assert (src.read_bytes(), src.stat().st_mtime_ns) == before  # the user's own file is only read
    assert records(load_state(paths)) == records(state) and state["pending"] == []
    assert not (paths.tmp / "t1aaaaaaa").exists()


def test_bought_file_for_a_missing_track(paths, tmp_path):
    state = load_state(paths)
    state["tracks"]["t1aaaaaaa"] = make_entry(status="missing")
    save_state(paths, state)
    result, state = add(paths, bought(tmp_path, "x.aif"))
    assert state["tracks"]["t1aaaaaaa"]["path"] == "Library/A/Artist - Song.aif"
    assert not (paths.root / "Superseded").exists()


def test_bought_fake_lossless_goes_to_not_lossless(paths, tmp_path):
    result, state = add(paths, bought(tmp_path), analyze=lambda p: ("pcm_s16le", 16000))
    e = state["tracks"]["t1aaaaaaa"]
    assert e["status"] == "fake_lossless" and e["path"] == "Library/A/not_lossless/Artist - Song.wav"


def test_bought_file_never_overwrites(paths, tmp_path):
    touch(paths, "Library/A/artist - song.wav", b"someone else's file")
    before = load_state(paths)
    with pytest.raises(OpProblem, match="already taken"):
        add(paths, bought(tmp_path))
    assert (paths.root / "Library/A/artist - song.wav").read_bytes() == b"someone else's file"
    assert (paths.root / LOSSY).read_bytes() == b"old audio" and load_state(paths) == before


def test_bought_file_never_overwrites_a_file_that_appears_meanwhile(paths, tmp_path):
    def analyze(p):  # while Discjockey checks the copy, a file with the same name lands in the folder
        touch(paths, "Library/A/Artist - Song.wav", b"appeared")
        return "pcm_s16le", None

    with pytest.raises(OpProblem, match="already taken"):
        add(paths, bought(tmp_path), analyze=analyze)
    assert (paths.root / "Library/A/Artist - Song.wav").read_bytes() == b"appeared"
    state = load_state(paths)
    assert state["pending"] == [] and state["tracks"]["t1aaaaaaa"]["path"] == LOSSY
    assert not (paths.tmp / "t1aaaaaaa").exists()


@pytest.mark.parametrize("name", ["x.m4a", "x.opus", "x"])
def test_only_wav_aiff_flac_or_mp3(paths, tmp_path, name):
    with pytest.raises(OpProblem, match="WAV, AIFF, FLAC or MP3"):
        add(paths, bought(tmp_path, name))


def test_a_file_macos_does_not_let_us_read(paths, tmp_path):
    src = bought(tmp_path)
    src.chmod(0)
    try:
        with pytest.raises(OpProblem, match="macOS didn't let Discjockey read this file"):
            add(paths, src)
    finally:
        src.chmod(0o644)


def test_a_file_without_audio_is_refused_before_anything_is_placed(paths, tmp_path):
    def analyze(p):
        raise RuntimeError("ffprobe found no audio in bought.wav")

    with pytest.raises(OpProblem, match="no audio"):
        add(paths, bought(tmp_path), analyze=analyze)
    assert not (paths.root / "Library/A/Artist - Song.wav").exists()
    assert (paths.root / LOSSY).exists()


def test_a_lossless_track_takes_no_bought_file(paths, tmp_path):
    state = load_state(paths)
    state["tracks"]["t1aaaaaaa"] = make_entry(path="Library/A/Artist - Song.aiff", status="lossless")
    save_state(paths, state)
    with pytest.raises(OpProblem, match="lossless already"):
        add(paths, bought(tmp_path))


def test_a_bought_file_makes_a_parked_upgrade_stale(paths, tmp_path):
    touch(paths, "Upgrades ready/A/Artist - Song.aiff", b"parked")
    state = load_state(paths)
    state["tracks"]["t1aaaaaaa"]["upgrade"] = {"file": "Upgrades ready/A/Artist - Song.aiff", "source": "qobuz",
                                               "source_id": "q1", "source_format": "flac", "found": "2026-10-10",
                                               "alignment": {"result": "exact"}}
    save_state(paths, state)
    result, state = add(paths, bought(tmp_path))
    assert state["tracks"]["t1aaaaaaa"]["upgrade"] is None
    assert not (paths.root / "Upgrades ready/A/Artist - Song.aiff").exists()


needs_ffmpeg = pytest.mark.skipif(__import__("shutil").which("ffmpeg") is None, reason="ffmpeg not installed")


@needs_ffmpeg
def test_bought_flac_is_converted_to_aiff_with_its_tags(paths, tmp_path):
    import subprocess

    from mutagen.aiff import AIFF

    from discjockey import quality
    src = tmp_path / "Downloads" / "bought.flac"
    src.parent.mkdir()
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "anoisesrc=d=5:c=white:r=44100:a=0.3",
                    "-metadata", "title=Song (Extended)", "-metadata", "artist=Artist", "-metadata", "album=EP",
                    "-c:a", "flac", str(src)], check=True)
    result, state = add(paths, src, analyze=quality.inspect)
    e = state["tracks"]["t1aaaaaaa"]
    assert e["path"] == "Library/A/Artist - Song.aiff" and e["status"] == "lossless"
    assert e["source_format"].startswith("pcm_")
    tags = AIFF(str(paths.root / e["path"])).tags
    assert str(tags["TIT2"]) == "Song (Extended)" and str(tags["TPE1"]) == "Artist" and str(tags["TALB"]) == "EP"
    assert src.exists()


@needs_ffmpeg
def test_bought_mp3_stays_lossy_and_takes_the_old_files_name(paths, tmp_path):
    from mutagen.aiff import AIFF
    from mutagen.id3 import APIC, ID3, TALB

    from discjockey import quality
    src = tmp_path / "Downloads" / "Song [FREE DL].mp3"
    src.parent.mkdir()
    # a committed MP3 (1 s of white noise, LAME at 128 kbps, no ID3 tag): the app's own ffmpeg has no MP3 encoder (it
    # never makes MP3s), and CI runs the tests with that ffmpeg. Made with
    #   ffmpeg -f lavfi -i anoisesrc=d=1:c=white:r=44100:a=0.3 -ac 1 -c:a libmp3lame -b:a 128k -write_xing 1 -id3v2_version 0 noise-128k.mp3
    # (generated noise, no licence). The test gives its copy the ID3 tag an artist's download has.
    shutil.copyfile(Path(__file__).parent / "fixtures" / "noise-128k.mp3", src)
    from audio_helpers import picture
    cover = picture(64, 64)  # a baseline JPEG within the CDJ limits is written as it is
    id3 = ID3()
    id3.add(TALB(encoding=3, text="Free EP"))
    id3.add(APIC(encoding=3, mime="image/jpeg", type=3, desc="", data=cover))
    id3.save(src)
    result, state = add(paths, src, analyze=quality.inspect)
    e = state["tracks"]["t1aaaaaaa"]
    assert e["path"] == LOSSY and e["status"] == "not_lossless" and e["source_format"] == "mp3"
    assert (paths.root / LOSSY).read_bytes()[:4] == b"FORM"  # AIFF now, in the old file's place
    assert [p.name for p in (paths.root / "Superseded/A").iterdir()] == ["Artist - Song.aiff"]
    tags = AIFF(str(paths.root / LOSSY)).tags
    assert str(tags["TIT2"]) == "Song" and str(tags["TALB"]) == "Free EP"  # the MP3's album
    assert [f.data for f in tags.getall("APIC")] == [cover]  # and its cover
    assert result.section == "bought" and src.exists()
    from discjockey import db
    with db.connect(paths.db_file) as conn:  # the bought file's own facts: the AIFF it is now (plan stage D §0.3)
        assert conn.execute("SELECT file_codec, file_rate, file_bits FROM files WHERE source = 'manual'").fetchall() == [
            ("pcm_s16be", 44100, 16)]


def test_through_run_single(paths, tmp_path):
    src = bought(tmp_path)
    done = ops.run_single(paths, "add_bought_file", "t1aaaaaaa", shown(paths),
                          lambda state: ops.add_bought_file(paths, state, "t1aaaaaaa", src,
                                                            analyze=lambda p: ("pcm_s16le", None), now=lambda: NOW),
                          now=lambda: NOW)
    assert done.result.section == "bought" and oplog(paths)[-1]["result"] == "done"
    assert "Every track in your playlists is lossless." in paths.not_lossless_md.read_text()


# --- a bought file under the name the song's own file has ---

OWN = "Library/Sets/2024/Artist - Song.wav"  # outside a playlist folder: a replacement goes beside the file
AIFF_NAME = "Library/A/not_lossless/Artist - Song.aiff"


def keep(paths, path=OWN, data=b"old audio", **kw):
    """The song's record points at `path`; its file holds `data` (None: the file is gone)."""
    state = load_state(paths)
    state["tracks"]["t1aaaaaaa"] = make_entry(path=path, **kw)
    save_state(paths, state)
    (paths.root / LOSSY).unlink(missing_ok=True)
    if data is not None:
        touch(paths, path, data)


def mark_missing(paths):
    from discjockey import db
    with db.connect(paths.db_file) as conn:
        conn.execute("UPDATE files SET missing_since = '2026-11-10T09:00:00'")


@pytest.mark.parametrize("old, superseded", [
    (OWN, "Superseded/Sets/2024/Artist - Song.wav"),
    ("Library/Sets/2024/artist - SONG.wav", "Superseded/Sets/2024/artist - SONG.wav"),  # this disk ignores case
])
def test_a_bought_file_takes_the_name_of_the_songs_own_file(paths, tmp_path, old, superseded):
    keep(paths, old)
    result, state = add(paths, bought(tmp_path))
    e = load_state(paths)["tracks"]["t1aaaaaaa"]
    assert result.section == "bought" and (e["path"], e["status"], e["source"]) == (OWN, "lossless", "manual")
    assert (paths.root / OWN).read_bytes() == b"RIFF bought audio"
    assert [p.name for p in (paths.root / "Library/Sets/2024").iterdir()] == ["Artist - Song.wav"]  # no suffix
    assert (paths.root / superseded).read_bytes() == b"old audio"
    assert load_state(paths)["pending"] == [] and not (paths.tmp / "t1aaaaaaa").exists()


def test_the_songs_own_name_is_found_however_its_accents_are_stored(paths, tmp_path):
    decomposed = unicodedata.normalize("NFD", "Library/Sets/Artist - Sóng.wav")
    keep(paths, decomposed, title="Sóng")
    result, state = add(paths, bought(tmp_path))
    assert result.section == "bought" and unicodedata.normalize("NFC", result.path) == "Library/Sets/Artist - Sóng.wav"
    assert (paths.root / result.path).read_bytes() == b"RIFF bought audio"
    assert [p.read_bytes() for p in (paths.root / "Superseded/Sets").iterdir()] == [b"old audio"]


@pytest.mark.parametrize("marked", [False, True])  # gone since the last scan, or already marked missing by it
def test_a_bought_file_puts_a_missing_file_back_under_its_own_name(paths, tmp_path, marked):
    keep(paths, data=None)
    if marked:
        mark_missing(paths)
    assert ops.bought_dest(paths, load_state(paths), "t1aaaaaaa", bought(tmp_path)) == OWN
    result, state = add(paths, bought(tmp_path))
    e = load_state(paths)["tracks"]["t1aaaaaaa"]
    assert result.section == "bought" and e["path"] == OWN and not e.get("missing_since")
    assert (paths.root / OWN).read_bytes() == b"RIFF bought audio"
    assert not (paths.root / "Superseded").exists()


@needs_ffmpeg
@pytest.mark.parametrize("there", [True, False])  # the old file is replaced, or is missing
def test_a_bought_mp3_takes_the_name_of_a_lossy_file_in_one_step_without_a_suffix(paths, tmp_path, there):
    if not there:
        (paths.root / LOSSY).unlink()
        mark_missing(paths)
    src = bought(tmp_path, "x.mp3", (Path(__file__).parent / "fixtures" / "noise-128k.mp3").read_bytes())
    assert ops.bought_final_dest(paths, load_state(paths), "t1aaaaaaa", src) == AIFF_NAME
    result, state = add(paths, src, analyze=quality.inspect)
    assert result.path == AIFF_NAME and result.status == "not_lossless"
    assert (paths.root / AIFF_NAME).is_file() and (paths.root / "Superseded").exists() == there


def other_song(paths, **kw):
    state = load_state(paths)
    state["tracks"]["t2bbbbbbb"] = make_entry(artist="Other", **kw)
    save_state(paths, state)


@pytest.mark.parametrize("theirs", [
    {"path": "Library/Sets/2024/Other - Song.wav", "upgrade": {"file": OWN, "source": "qobuz"}},
    {"path": "Library/Sets/2024/Other - Song.wav", "rekordbox_check": {
        "reason": "swapped", "since": "2026-10-19", "undo": {"kind": "swap", "before": {"path": OWN}}}},
])
def test_a_name_another_song_reserves_stays_taken_though_it_is_this_songs_too(paths, tmp_path, theirs):
    keep(paths, data=None)
    other_song(paths, **theirs)
    with pytest.raises(OpProblem, match="already taken"):
        add(paths, bought(tmp_path))
    assert not (paths.root / OWN).exists()


def test_the_name_the_songs_own_undo_record_reserves_is_the_songs(paths, tmp_path):
    keep(paths, "Library/Sets/2024/Artist - Song.aiff", rekordbox_check={
        "reason": "converted", "since": "2026-10-19", "undo": {"kind": "convert", "before": {"path": OWN},
                                                             "old": "Superseded/Sets/2024/Artist - Song.wav"}})
    result, state = add(paths, bought(tmp_path))
    assert result.path == OWN


def test_the_songs_own_file_is_not_a_bought_file(paths):
    keep(paths)
    with pytest.raises(OpProblem, match="This is the version you have now."):
        add(paths, paths.root / OWN)
    assert (paths.root / OWN).read_bytes() == b"old audio" and not (paths.root / "Superseded").exists()


# --- a bought file while the song's drive or watched folder is away ---

def watched(tmp_path):
    """A song of the user's own in a watched folder beside the music folder. Returns (paths, its file)."""
    from discjockey import db
    p = Paths(tmp_path / "music", support=tmp_path / ".support")
    p.data.mkdir(parents=True)
    stick = tmp_path / "Stick"
    stick.mkdir()
    save_state(p, empty_state())
    with db.connect(p.db_file) as conn:
        db.add_watched_folder(conn, stick, NOW)
    file = stick / "Artist - Song.wav"
    file.write_bytes(b"own audio")
    state = load_state(p)
    state["tracks"]["t1aaaaaaa"] = make_entry(path=file.as_posix())
    save_state(p, state)
    return p, file


@pytest.mark.parametrize("unplugged, words", [
    (False, "Its folder isn't found; put it back first."),
    (True, "Its drive isn't connected; plug it in first."),
])
def test_nothing_is_written_where_the_songs_drive_or_folder_was(tmp_path, monkeypatch, unplugged, words):
    from discjockey import scanner
    p, file = watched(tmp_path)
    if unplugged:  # a /Volumes drive that is not mounted; its folder as the Mac left it doesn't matter
        volume_of = scanner.volume_of
        monkeypatch.setattr(scanner, "volume_of",
                            lambda path: "Example Stick" if path == file.parent else volume_of(path))
    else:
        file.parent.rename(tmp_path / "Renamed")
    before = load_state(p)
    with pytest.raises(OpProblem) as refused:
        add(p, bought(tmp_path))
    assert str(refused.value) == words and refused.value.kind == "refused"
    assert load_state(p) == before and not p.tmp.exists()
    assert file.parent.exists() == unplugged and not (p.root / "Superseded").exists()


def test_a_bought_file_replaces_a_file_in_a_watched_folder_under_the_same_name(tmp_path):
    p, file = watched(tmp_path)
    result, state = add(p, bought(tmp_path))
    assert result.path == file.as_posix() and file.read_bytes() == b"RIFF bought audio"
    assert [f.read_bytes() for f in (p.root / "Superseded").rglob("*.wav")] == [b"own audio"]


# --- a crash at every cut point of adding a bought file that takes the old file's name ---

class PowerOff(BaseException):
    """The Mac went off: nothing after it runs."""


def cut_add(monkeypatch, paths, src, at):
    """Runs the add and stops the process at `at`: no clean-up runs (neither run_op's nor add_bought_file's)."""
    from discjockey import db, execute

    def die(*a, **k):
        raise PowerOff

    with monkeypatch.context() as m:
        m.setattr(db, "drop_pending", lambda conn, op_id: 0)
        m.setattr(ops.shutil, "rmtree", lambda *a, **k: None)
        if at == "converted":
            m.setattr(db, "journal_step", die)
        elif at in ("journaled", "old_moved"):
            real, calls = library.move_path, []

            def move(*a, **k):
                calls.append(a)
                if len(calls) == (1 if at == "journaled" else 2):
                    raise PowerOff
                real(*a, **k)
            m.setattr(library, "move_path", move)
        elif at == "both_moved":
            m.setattr(library, "_finish_step", die)
        elif at == "adopted":
            m.setattr(execute.Executor, "_drop_stale_upgrade", die)
        with pytest.raises(PowerOff):
            add(paths, src)


def next_start(paths):
    state = load_state(paths)
    library.clear_tmp(paths, state)
    messages = library.recover_pending(paths, state)
    library.clear_tmp(paths, state)
    return messages


@pytest.mark.parametrize("at", ["converted", "journaled", "old_moved", "both_moved", "adopted"])
def test_a_crash_while_adding_a_bought_file_leaves_the_song_as_it_was_or_finished(paths, tmp_path, monkeypatch, at):
    keep(paths)
    src = bought(tmp_path)
    before = load_state(paths)
    cut_add(monkeypatch, paths, src, at)
    messages = next_start(paths)
    state = load_state(paths)
    assert state["pending"] == [] and not (paths.tmp / "t1aaaaaaa").exists()
    assert src.read_bytes() == b"RIFF bought audio"  # the user's own file is only read
    if at == "converted":  # nothing was journaled: nothing changed
        assert messages == [] and state == before
        assert (paths.root / OWN).read_bytes() == b"old audio" and not (paths.root / "Superseded").exists()
    else:
        assert messages == ([] if at == "adopted" else [("Finished an interrupted step for Artist – Song", True)])
        e = state["tracks"]["t1aaaaaaa"]
        assert (e["path"], e["status"], e["source"]) == (OWN, "lossless", "manual")
        assert (paths.root / OWN).read_bytes() == b"RIFF bought audio"
        assert (paths.root / "Superseded/Sets/2024/Artist - Song.wav").read_bytes() == b"old audio"
    found = library.scan_library(paths, analyze=lambda p: ("pcm_s16le", None))  # what the next sync's scan finds
    assert (found.replaced, found.missing, found.new, found.moved) == (0, 0, 0, 0)


def test_a_step_that_stops_halfway_keeps_the_new_file_for_the_next_start(paths, tmp_path, monkeypatch):
    keep(paths)
    tid = "4uLU6hMCjMI75M1A2tKUQC"  # a Spotify id has capitals; .tmp/ folders are looked up ignoring case
    state = load_state(paths)
    state["tracks"][tid] = state["tracks"].pop("t1aaaaaaa")
    save_state(paths, state)
    real, calls = library.move_path, []

    def move(*a, **k):
        calls.append(a)
        if len(calls) == 2:
            raise PermissionError("not allowed")
        real(*a, **k)

    with monkeypatch.context() as m:
        m.setattr(library, "move_path", move)
        with pytest.raises(OpProblem, match="finishes it at your next sync") as stopped:
            add(paths, bought(tmp_path), tid=tid)
    assert stopped.value.kind == "failed" and (paths.tmp / tid).is_dir()
    assert next_start(paths) == [("Finished an interrupted step for Artist – Song", True)]
    assert (paths.root / OWN).read_bytes() == b"RIFF bought audio"
    assert (paths.root / "Superseded/Sets/2024/Artist - Song.wav").read_bytes() == b"old audio"

# --- "Wrong song?": use another version, or none of these ---

class FakeSource:
    def __init__(self, fail=None, stop_with=None):
        self.fail, self.stop_with, self.downloads = fail, stop_with, []

    def download(self, cand, workdir, progress=None):
        if self.stop_with:
            self.stop_with.cancel()
            progress(1, 10)
        if self.fail:
            raise self.fail
        self.downloads.append(cand.key)
        p = workdir / f"{cand.source}_{cand.id}.dl"
        p.write_bytes(b"downloaded")
        return p


def fake_process(status="lossless", length_ok=True, kbps=None):
    def process(downloaded, track, cand, workdir, tracker):
        if not length_ok:
            return None
        out = workdir / f"{cand.source}_{cand.id}.aiff"
        out.write_bytes(b"new audio")
        fmt = "flac" if cand.source == "qobuz" else "opus"
        return Ready(out, status, cand.source, cand.id, fmt, None if status == "lossless" else 20000, "comment",
                     kbps)
    return process


def budget_for(state, used=0, paths=None):
    """`paths`: the budget saves what it counts at once, as the hub's does (api._budget)."""
    state["qobuz_usage"]["days"] = {"2026-10-19": 60, "2026-10-20": used}
    save = (lambda: None) if paths is None else (lambda: save_state(paths, state))
    return Budget(state, save, Settings(60), today=lambda: date(2026, 10, 20), now=lambda: NOW)


def use(paths, cand, source=None, process=None, used=0, events=None, token=None):
    state = load_state(paths)
    source = source or FakeSource()
    result = ops.use_candidate(paths, state, "t1aaaaaaa", cand, qobuz=source, fallback=source,
                               budget=budget_for(state, used, paths), emit=(events if events is not None else []).append,
                               token=token, process=process or fake_process(), now=lambda: NOW)
    return result, state, source


QC = Candidate("qobuz", "q7", "Song", "Artist", 180.0)
YC = Candidate("youtube_music", "abc", "Song", "Artist - Topic", 180.0, url="https://music.youtube.com/watch?v=abc")


def test_use_a_qobuz_version(paths):
    events = []
    result, state, source = use(paths, QC, events=events)
    e = state["tracks"]["t1aaaaaaa"]
    assert result.section == "replaced" and source.downloads == ["qobuz:q7"]
    assert e["path"] == "Library/A/Artist - Song.aiff" and e["status"] == "lossless"
    assert (e["source"], e["source_id"], e["source_format"]) == ("qobuz", "q7", "flac")
    assert e["source_how"] == "chosen"  # "Use this" is the user's pick, whatever found the version
    assert (paths.root / e["path"]).read_bytes() == b"new audio"
    assert (paths.root / "Superseded/A/Artist - Song.aiff").read_bytes() == b"old audio"  # never deleted
    assert "youtube_music:y1" in e["rejected_sources"]  # the wrong one is never used again
    assert e["last_attempt"] == "2026-10-20" and e["upgrade"] is None
    assert state["qobuz_usage"]["days"]["2026-10-20"] == 1  # counts toward today's limit
    assert SourceChosen("t1aaaaaaa", "qobuz", "chosen", "Song", 180.0) in events
    assert AccountUsage("qobuz", 1, 60) in events
    assert records(load_state(paths)) == records(state) and not (paths.tmp / "t1aaaaaaa").exists()


def test_use_a_lossy_version_with_the_same_name(paths):
    result, state, _ = use(paths, YC, process=fake_process("not_lossless"))
    e = state["tracks"]["t1aaaaaaa"]
    assert e["path"] == LOSSY and (paths.root / LOSSY).read_bytes() == b"new audio"
    assert (paths.root / "Superseded/A/Artist - Song.aiff").read_bytes() == b"old audio"
    assert state["qobuz_usage"]["days"]["2026-10-20"] == 0  # YouTube downloads don't count


@pytest.mark.parametrize("cand, status, kbps", [(YC, "not_lossless", 256), (QC, "lossless", None)])
def test_use_this_records_the_new_files_bitrate(paths, cand, status, kbps):
    # else the weekly upgrade check keeps asking for "better than 129 kbps" and fetches the same 256 kbps stream
    state = load_state(paths)
    state["tracks"]["t1aaaaaaa"]["source_kbps"] = 129
    save_state(paths, state)
    _, state, _ = use(paths, cand, process=fake_process(status, kbps=kbps))
    assert state["tracks"]["t1aaaaaaa"]["source_kbps"] == kbps


def test_the_current_version_cannot_be_chosen(paths):
    with pytest.raises(OpProblem, match="the version you have now"):
        use(paths, Candidate("youtube_music", "y1", "Song", "Artist", 180.0, url="https://x"))


def test_a_version_with_the_wrong_length_is_rejected_and_nothing_moves(paths):
    with pytest.raises(OpProblem, match="3 seconds") as excinfo:
        use(paths, YC, process=fake_process(length_ok=False))
    assert excinfo.value.kind == "refused"
    state = load_state(paths)
    assert "youtube_music:abc" in state["tracks"]["t1aaaaaaa"]["rejected_sources"]
    assert state["tracks"]["t1aaaaaaa"]["path"] == LOSSY and (paths.root / LOSSY).read_bytes() == b"old audio"


def test_daily_limit_reached(paths):
    with pytest.raises(OpProblem, match="limit") as excinfo:
        use(paths, QC, used=60)
    assert excinfo.value.kind == "refused"


def test_failed_qobuz_download_counts_toward_the_auto_stop(paths):
    state = load_state(paths)
    budget = budget_for(state)
    with pytest.raises(OpProblem, match="did not work") as excinfo:
        ops.use_candidate(paths, state, "t1aaaaaaa", QC, qobuz=FakeSource(RuntimeError("timeout")), fallback=None,
                          budget=budget, process=fake_process(), now=lambda: NOW)
    assert excinfo.value.kind == "failed" and budget.failures_in_a_row == 1
    assert state["qobuz_usage"]["signals"][-1]["kind"] == "download_rejected"
    assert (paths.root / LOSSY).read_bytes() == b"old audio"


def test_stop_during_the_download_changes_nothing(paths):
    token = CancelToken()
    with pytest.raises(Cancelled):
        use(paths, YC, source=FakeSource(stop_with=token), token=token)
    state = load_state(paths)
    assert state["tracks"]["t1aaaaaaa"]["path"] == LOSSY and not (paths.tmp / "t1aaaaaaa").exists()


def test_using_a_version_makes_a_parked_upgrade_stale(paths):
    touch(paths, "Upgrades ready/A/Artist - Song.aiff", b"parked")
    state = load_state(paths)
    state["tracks"]["t1aaaaaaa"]["upgrade"] = {"file": "Upgrades ready/A/Artist - Song.aiff", "source": "qobuz",
                                               "source_id": "q1", "source_format": "flac", "found": "2026-10-10",
                                               "alignment": {"result": "exact"}}
    save_state(paths, state)
    use(paths, YC, process=fake_process("not_lossless"))
    assert not (paths.root / "Upgrades ready/A/Artist - Song.aiff").exists()


def test_a_version_chosen_after_it_was_rejected_is_no_longer_rejected(paths):
    state = load_state(paths)
    state["tracks"]["t1aaaaaaa"]["rejected_sources"] = ["youtube_music:abc"]
    save_state(paths, state)
    result, state, _ = use(paths, YC, process=fake_process("not_lossless"))
    assert state["tracks"]["t1aaaaaaa"]["rejected_sources"] == ["youtube_music:y1"]


def test_none_of_these(paths):
    state = load_state(paths)
    result = ops.reject_current(paths, state, "t1aaaaaaa", gap=None)
    e = state["tracks"]["t1aaaaaaa"]
    assert result.section == "rejected"
    assert (paths.root / "Superseded/A/Artist - Song.aiff").read_bytes() == b"old audio"
    assert not (paths.root / LOSSY).exists()
    assert e["status"] == "missing" and e["path"] is None and e["source"] is None and e["last_attempt"] is None
    assert e["rejected_sources"] == ["youtube_music:y1"]
    assert records(load_state(paths)) == records(state)


def test_none_of_these_forgets_the_old_files_bitrate(paths):
    state = load_state(paths)
    state["tracks"]["t1aaaaaaa"]["source_kbps"] = 129
    ops.reject_current(paths, state, "t1aaaaaaa", gap=None)
    assert state["tracks"]["t1aaaaaaa"]["source_kbps"] is None


def test_none_of_these_forgets_how_the_old_file_was_found(paths):
    state = load_state(paths)
    state["tracks"]["t1aaaaaaa"]["source_how"] = "fallback"
    ops.reject_current(paths, state, "t1aaaaaaa", gap=None)
    assert state["tracks"]["t1aaaaaaa"]["source_how"] is None
    assert load_state(paths)["tracks"]["t1aaaaaaa"]["source_how"] is None


def test_none_of_these_then_the_next_sync_searches_again_without_it(paths):
    from discjockey.models import FetchedPlaylist, PlaylistLine
    from discjockey.planner import plan
    state = load_state(paths)
    ops.reject_current(paths, state, "t1aaaaaaa", gap=None)
    fetched = [FetchedPlaylist(PlaylistLine("A", "pl", 1), [ops.track_of("t1aaaaaaa", state["tracks"]["t1aaaaaaa"])],
                               [])]
    p = plan(fetched, state, [], date(2026, 10, 20))
    assert [(a.kind, a.reason) for a in p.actions] == [("acquire", "retry")]


def test_track_of_names_the_service_of_the_songs_key(paths):
    e = {"title": "Song", "artist": "Artist", "duration_ms": 180000, "isrc": None}
    spotify = ops.track_of("t1aaaaaaa", e)
    assert (spotify.id, spotify.service, spotify.key) == ("t1aaaaaaa", "spotify", "t1aaaaaaa")
    qobuz = ops.track_of("qobuz:900000101", e)
    assert (qobuz.id, qobuz.service, qobuz.key) == ("900000101", "qobuz", "qobuz:900000101")
    assert qobuz.link == "https://open.qobuz.com/track/900000101"


def test_none_of_these_needs_the_file(paths):
    (paths.root / LOSSY).unlink()
    with pytest.raises(OpProblem, match="not where Discjockey expects it"):
        ops.reject_current(paths, load_state(paths), "t1aaaaaaa", gap=None)


def test_a_crash_between_the_two_steps_leaves_a_track_the_next_sync_searches_again(paths, monkeypatch):
    real = ops.run_op
    calls = []

    def crash_on_second(*args, **kw):
        calls.append(args[3])
        if len(calls) == 2:
            raise KeyboardInterrupt  # the power goes off before the new file is placed
        return real(*args, **kw)

    monkeypatch.setattr(ops, "run_op", crash_on_second)
    with pytest.raises(KeyboardInterrupt):
        use(paths, YC, process=fake_process("not_lossless"))
    e = load_state(paths)["tracks"]["t1aaaaaaa"]
    assert e["status"] == "missing" and e["path"] is None and e["rejected_sources"] == ["youtube_music:y1"]
    assert (paths.root / "Superseded/A/Artist - Song.aiff").read_bytes() == b"old audio"
    assert load_state(paths)["pending"] == []


def test_a_different_recording_at_the_path_asks_for_a_rekordbox_check(paths):
    result, state, _ = use(paths, YC, process=fake_process("not_lossless"))
    assert state["tracks"]["t1aaaaaaa"]["rekordbox_check"] == {"reason": "wrong_song", "since": "2026-10-20"}


def test_a_first_file_for_a_missing_track_needs_no_rekordbox_check(paths):
    state = load_state(paths)
    state["tracks"]["t1aaaaaaa"] = make_entry(status="missing")
    save_state(paths, state)
    result, state, _ = use(paths, YC, process=fake_process("not_lossless"))
    assert state["tracks"]["t1aaaaaaa"].get("rekordbox_check") is None


def test_none_of_these_asks_for_a_rekordbox_check(paths):
    state = load_state(paths)
    ops.reject_current(paths, state, "t1aaaaaaa", gap=None, now=lambda: NOW)
    e = state["tracks"]["t1aaaaaaa"]
    assert e["rekordbox_check"] == {"reason": "wrong_song", "since": "2026-10-20"}
    assert records(load_state(paths)) == records(state)


def test_rekordbox_checked_clears_the_reminder(paths):
    state = load_state(paths)
    state["tracks"]["t1aaaaaaa"]["rekordbox_check"] = {"reason": "added_as_new", "since": "2026-10-19"}
    save_state(paths, state)
    result = ops.rekordbox_checked(paths, state, "t1aaaaaaa")
    assert result.section == "rekordbox_checked" and state["tracks"]["t1aaaaaaa"]["rekordbox_check"] is None
    assert records(load_state(paths)) == records(state)


def test_a_fourth_replacement_still_finds_a_superseded_name(paths):
    for name in ("Artist - Song", "Artist - Song [t1aaaa]", "Artist - Song [t1aaaaaaa]"):
        touch(paths, f"Superseded/A/{name}.aiff", b"an earlier wrong song")
    result, state, _ = use(paths, YC, process=fake_process("not_lossless"))
    assert (paths.root / "Superseded/A/Artist - Song (2).aiff").read_bytes() == b"old audio"


def test_the_superseded_name_is_chosen_before_anything_is_downloaded(paths, monkeypatch):
    real = ops.NameReserver.choose

    def no_name(self, dest_dir, *args):
        if dest_dir.startswith("Superseded/"):
            raise FileExistsError("no free file name")
        return real(self, dest_dir, *args)

    monkeypatch.setattr(ops.NameReserver, "choose", no_name)
    source = FakeSource()
    with pytest.raises(FileExistsError):
        use(paths, QC, source=source)
    state = load_state(paths)
    assert source.downloads == [] and state["qobuz_usage"]["days"].get("2026-10-20", 0) == 0


def test_qobuz_versions_are_refused_while_qobuz_is_paused(paths):
    state = load_state(paths)
    budget = budget_for(state)
    budget.stopped = True
    source = FakeSource()
    with pytest.raises(OpProblem, match="Qobuz is paused"):
        ops.use_candidate(paths, state, "t1aaaaaaa", QC, qobuz=source, fallback=source, budget=budget,
                          process=fake_process(), now=lambda: NOW)
    assert source.downloads == []


def test_use_this_needs_the_file_where_state_says(paths):
    (paths.root / LOSSY).unlink()  # moved or renamed in Finder
    source = FakeSource()
    with pytest.raises(OpProblem, match="not where Discjockey expects it"):
        use(paths, YC, source=source)
    assert source.downloads == []
    assert load_state(paths)["tracks"]["t1aaaaaaa"]["path"] == LOSSY


class AccountSource(FakeSource):
    """Lists formats through the login (`kbps`, or `probe_error`) and downloads with or without it."""
    kbps, probe_error = 256, None

    def stream_kbps(self, source, source_id, account=False):
        self.probes = getattr(self, "probes", []) + [(f"{source}:{source_id}", account)]
        if self.probe_error:
            raise self.probe_error
        return self.kbps

    def download(self, cand, workdir, progress=None, account=False):
        if self.fail:
            raise self.fail
        self.downloads.append(("account:" if account else "") + cand.key)
        p = workdir / f"{cand.source}_{cand.id}.dl"
        p.write_bytes(b"downloaded")
        return p


def youtube_budget(state, used=0):
    state["youtube_usage"] = {"days": {"2026-10-19": 30, "2026-10-20": used}, "signals": []}
    return Budget(state, lambda: None, Settings(accounts={"youtube": Account("chrome", 30)}),
                  today=lambda: date(2026, 10, 20), now=lambda: NOW, service="youtube")


def use_with_account(paths, used, kbps=256, probe_error=None):
    state = load_state(paths)
    source, events = AccountSource(), []
    source.kbps, source.probe_error = kbps, probe_error
    yt = youtube_budget(state, used)
    ops.use_candidate(paths, state, "t1aaaaaaa", YC, qobuz=None, fallback=source, budget=budget_for(state),
                      accounts={"youtube": yt}, emit=events.append, process=fake_process("not_lossless"),
                      now=lambda: NOW)
    return source, state, events


def test_use_this_downloads_through_the_account_and_counts(paths):
    source, state, events = use_with_account(paths, used=0)
    assert source.probes == [("youtube_music:abc", True)]  # the formats are listed first, like in a run
    assert source.downloads == ["account:youtube_music:abc"]
    assert state["youtube_usage"]["days"]["2026-10-20"] == 1
    assert AccountUsage("youtube", 1, 30) in events


def test_use_this_without_a_premium_stream_downloads_free_and_spends_no_account_download(paths):
    source, state, events = use_with_account(paths, used=0, kbps=129)
    assert source.probes == [("youtube_music:abc", True)] and source.downloads == ["youtube_music:abc"]
    assert state["youtube_usage"]["days"]["2026-10-20"] == 0
    assert not any(isinstance(e, AccountUsage) for e in events)
    assert state["youtube_usage"]["signals"][-1]["kind"] == "premium_missing"  # as in a run (spec §4)
    assert load_state(paths)["tracks"]["t1aaaaaaa"]["source"] == "youtube_music"


def test_use_this_with_a_failed_listing_downloads_free_and_notes_the_warning_sign(paths):
    source, state, _ = use_with_account(paths, used=0, probe_error=RuntimeError("HTTP Error 429: Too Many Requests"))
    assert source.downloads == ["youtube_music:abc"]
    assert state["youtube_usage"]["signals"][-1]["kind"] == "rate_limited"
    assert state["youtube_usage"]["days"]["2026-10-20"] == 0


def test_use_this_lists_nothing_when_the_account_is_used_up(paths):
    source, _, _ = use_with_account(paths, used=30)
    assert getattr(source, "probes", []) == []


def test_use_this_keeps_only_the_first_200_characters_of_an_account_error(paths):
    state = load_state(paths)
    error = "ERROR: HTTP Error 403: Forbidden " + "x" * 400 + "\nTraceback (most recent call last): ..."
    source = AccountSource(fail=RuntimeError(error))
    yt = youtube_budget(state)
    with pytest.raises(OpProblem):
        ops.use_candidate(paths, state, "t1aaaaaaa", YC, qobuz=None, fallback=source, budget=budget_for(state),
                          accounts={"youtube": yt}, process=fake_process("not_lossless"), now=lambda: NOW)
    signal = state["youtube_usage"]["signals"][-1]
    who = models.song_name(state['tracks']['t1aaaaaaa'])
    assert signal["kind"] == "refused" and signal["message"] == f"{who}: {error[:200]}"


def test_use_this_downloads_free_when_the_account_is_used_up(paths):
    source, state, _ = use_with_account(paths, used=30)
    assert source.downloads == ["youtube_music:abc"]
    assert state["youtube_usage"]["days"]["2026-10-20"] == 30


def test_a_bought_file_lands_next_to_a_file_kept_elsewhere(paths, tmp_path):
    state = empty_state()  # option A (spec §7): the user keeps this one outside its playlist folder
    state["tracks"]["t1aaaaaaa"] = make_entry(path="Library/Sets/2024/x.aiff")
    touch(paths, "Library/Sets/2024/x.aiff")
    result = ops.add_bought_file(paths, state, "t1aaaaaaa", bought(tmp_path), analyze=lambda p: ("pcm_s16le", None),
                                 now=lambda: NOW)
    assert result.section == "bought"
    assert state["tracks"]["t1aaaaaaa"]["path"] == "Library/Sets/2024/Artist - Song.wav"
    assert (paths.root / "Superseded/Sets/2024/x.aiff").read_bytes() == b"old audio"
    assert not (paths.root / "Library/A/Artist - Song.wav").exists()


def test_a_version_used_lands_next_to_a_file_kept_elsewhere(paths):
    state = empty_state()
    state["tracks"]["t1aaaaaaa"] = make_entry(path="Library/Sets/2024/x.aiff")
    touch(paths, "Library/Sets/2024/x.aiff")
    result = ops.use_candidate(paths, state, "t1aaaaaaa", QC, qobuz=FakeSource(), fallback=FakeSource(),
                               budget=budget_for(state), process=fake_process(), now=lambda: NOW)
    assert result.path == state["tracks"]["t1aaaaaaa"]["path"] == "Library/Sets/2024/Artist - Song.aiff"
    assert (paths.root / "Library/Sets/2024/Artist - Song.aiff").read_bytes() == b"new audio"
    assert (paths.root / "Superseded/Sets/2024/x.aiff").read_bytes() == b"old audio"


def test_log_change_writes_a_line_that_belongs_to_no_song(tmp_path):
    paths = Paths(tmp_path, support=tmp_path / ".support")
    ops.log_change(paths, NOW, "playlists", "playlist_add", "Added the playlist Q at place 1.",
                   ["playlist", "remove", "playlist:Q"], version="abc",
                   did=["playlist", "add", "L", "--folder", "Q"])
    ops.log_change(paths, NOW, "playlists", "playlist_edit", "Replaced.", None)
    first, second = (json.loads(line) for line in paths.operations_log.read_text(encoding="utf-8").splitlines())
    assert first == {"time": "2026-10-20T12:00:00", "track_id": "", "artist": None, "title": None,
                     "operation": "playlist_add", "result": "done", "message": "Added the playlist Q at place 1.",
                     "group": "playlists", "undo": ["playlist", "remove", "playlist:Q"], "version": "abc",
                     "did": ["playlist", "add", "L", "--folder", "Q"]}
    assert (second["undo"], second["version"], second["did"], second["group"]) == (None, None, None, "playlists")


def test_log_change_refuses_an_unknown_group(tmp_path):
    paths = Paths(tmp_path, support=tmp_path / ".support")
    with pytest.raises(ValueError):
        ops.log_change(paths, NOW, "colours", "x", "y", None)
    assert not paths.operations_log.exists()
    assert ops.GROUPS == ("playlists", "settings")


def test_log_operation_lines_have_no_group_fields(tmp_path):
    paths = Paths(tmp_path, support=tmp_path / ".support")
    ops.log_operation(paths, NOW, "t1", {"artist": "A", "title": "B"}, "hide", "done", "hidden")
    assert json.loads(paths.operations_log.read_text(encoding="utf-8")) == {
        "time": "2026-10-20T12:00:00", "track_id": "t1", "artist": "A", "title": "B", "operation": "hide",
        "result": "done", "message": "hidden"}


def test_a_bought_file_for_a_missing_song_deletes_its_waiting_version_as_the_drop_zone_says(paths, tmp_path):
    state = load_state(paths)
    parked = "Upgrades ready/Artist - Song.aiff"
    touch(paths, parked)
    state["tracks"]["t1aaaaaaa"]["upgrade"] = {"file": parked, "source": "qobuz"}
    save_state(paths, state)
    (paths.root / LOSSY).unlink()
    assert ops.bought_deletes(load_state(paths)["tracks"]["t1aaaaaaa"]) == parked
    result, state = add(paths, bought(tmp_path))
    assert result.section == "bought" and state["tracks"]["t1aaaaaaa"]["upgrade"] is None
    assert not (paths.root / parked).exists()
