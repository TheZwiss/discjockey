"""Typed ids (issue 39, design §3): each kind round-trips, a bare batch number is refused with the words to say."""
import pytest

from discjockey.hub import ids

SPOTIFY = "4uLU6hMCjMI75M1A2tKUQC"

ROUND_TRIPS = [
    ("track", SPOTIFY, "track"), ("track", "qobuz:123456", "track"), ("track", "soundcloud:777", "track"),
    ("track", "youtube_music:abcDEF-1", "track"), ("track", "local:12", "track"),
    ("file", 7, "file"), ("aiff", 12, "aiff"), ("moves", 12, "moves"), ("job", "1a2b3c4d", "job"),
    ("report", "2026-11-15_093000", "report"), ("plan", "0123456789ab", "plan"),
    ("folder", "/Music/Crates/House", "folder"), ("playlist", "Warm Up", "playlist"),
    ("collection", "all", "collection"), ("collection", "unlisted", "collection"),
    ("collection", "playlist:Warm Up", "collection"), ("collection", "folder:/Music/Crates/House", "collection"),
    ("duplicate", "dup:3-5", "duplicate"), ("question", "t4~local:1", "question"),
    ("candidate", "youtube_music:Qx2Lr0vB7sE", "candidate"),
]


@pytest.mark.parametrize("kind,value,expect", ROUND_TRIPS)
def test_each_kind_round_trips(kind, value, expect):
    printed = ids.fmt(kind, value)
    assert ids.parse(printed, [kind]) == ids.Ident(expect, value)


def test_printed_forms():
    assert ids.fmt("aiff", 12) == "aiff:12"
    assert ids.fmt("moves", 3) == "moves:3"
    assert ids.fmt("file", 5) == "file:5"
    assert ids.fmt("folder", "/a/b") == "folder:/a/b"
    assert ids.fmt("track", "local:2") == "local:2"
    with pytest.raises(ValueError):
        ids.fmt("nothing", 1)


def test_a_bare_number_for_a_batch_says_which_batch():
    for kinds in (["aiff"], ["moves"], ["aiff", "moves"]):
        with pytest.raises(ids.BadId) as e:
            ids.parse("12", kinds)
        assert e.value.reason == "bad_id_kind"
        assert "say aiff:12 or moves:12" in e.value.message


def test_the_words_for_a_wrong_kind_use_the_right_article():
    for text, allowed, said in (("moves:1", ["aiff"], "moves:1 is a move batch id, but this command takes an aiff batch"),
                                ("aiff:1", ["moves"], "aiff:1 is an aiff batch id, but"),
                                ("job:1a2b3c4d", ["track"], "job:1a2b3c4d is a job id, but")):
        with pytest.raises(ids.BadId) as e:
            ids.parse(text, allowed)
        assert said in e.value.message
    with pytest.raises(ids.BadId) as e:
        ids.parse("moves:x", ["moves"])
    assert "is not a move batch id: moves:<number> is." in e.value.message


def test_a_batch_id_of_the_other_kind_is_refused():
    with pytest.raises(ids.BadId) as e:
        ids.parse("aiff:3", ["moves"])
    assert e.value.reason == "bad_id_kind"
    assert ids.parse("moves:3", ["aiff", "moves"]) == ids.Ident("moves", 3)


def test_an_id_of_another_kind_is_bad_id_kind_and_a_broken_one_is_unknown():
    with pytest.raises(ids.BadId) as e:
        ids.parse("job:1a2b3c4d", ["track"])
    assert e.value.reason == "bad_id_kind"
    for text in ("aiff:x", "job:xyz", "plan:12", "report:yesterday", "file:", "local:", "", "  "):
        with pytest.raises(ids.BadId) as e:
            ids.parse(text, list(ids.KINDS))
        assert e.value.reason == "unknown_id", text


def test_a_track_key_passes_as_it_is():
    for key in (SPOTIFY, "qobuz:55", "soundcloud:a:b", "youtube_music:LM", "local:9"):
        assert ids.parse(key, ["track"]) == ids.Ident("track", key)
    assert ids.parse("-", ["track"]) == ids.Ident("track", "-")


def test_words_and_paths():
    assert ids.parse("last", ["report"]) == ids.Ident("report", "last")
    assert ids.parse("2026-11-15_093000", ["report"]) == ids.Ident("report", "2026-11-15_093000")
    assert ids.parse("current", ["job"]) == ids.Ident("job", "current")
    assert ids.parse("/Music/Library/a.aiff", ["track", "file"]) == ids.Ident("path", "/Music/Library/a.aiff")
    assert ids.parse("Library/a.aiff", ["track"]).kind == "path"
    assert ids.parse("/Music/Crate", ["folder"]) == ids.Ident("folder", "/Music/Crate")
    assert ids.parse("folder:/Music/Crate", ["collection"]) == ids.Ident("collection", "folder:/Music/Crate")
    assert ids.parse("Warm Up", ["playlist"]) == ids.Ident("playlist", "Warm Up")
    assert ids.parse("playlist:Warm Up", ["playlist", "collection"]) == ids.Ident("playlist", "Warm Up")
    # a 22-letter word is a Spotify id where a track is meant, a folder name where only a playlist is
    assert ids.parse(SPOTIFY, ["playlist", "track"]) == ids.Ident("track", SPOTIFY)
    assert ids.parse(SPOTIFY, ["playlist"]) == ids.Ident("playlist", SPOTIFY)


def test_a_word_no_kind_takes_is_unknown():
    with pytest.raises(ids.BadId) as e:
        ids.parse("whatever", ["moves"])
    assert e.value.reason == "unknown_id"
    with pytest.raises(ValueError):
        ids.parse("x", ["bogus"])


def test_a_duplicate_group_id_is_the_engines_own_with_its_ids_sorted():
    assert ids.parse("dup:5-3", ["duplicate"]) == ids.Ident("duplicate", "dup:3-5")
    assert ids.parse("dup:10-9-2", ["duplicate"]) == ids.Ident("duplicate", "dup:2-9-10")  # numbers, not texts
    assert ids.fmt("duplicate", "dup:3-5") == "dup:3-5"
    for text in ("dup:3", "dup:3-3", "dup:a-b", "dup:", "dup:3-", "dup:-3-5"):
        with pytest.raises(ids.BadId) as e:
            ids.parse(text, ["duplicate"])
        assert e.value.reason == "unknown_id" and "is not a duplicate group id" in e.value.message, text


def test_a_question_id_splits_at_the_last_tilde():
    assert ids.parse("same:t4~local:1", ["question"]) == ids.Ident("question", "t4~local:1")
    assert ids.parse("same:qobuz:9~x~local:2", ["question"]) == ids.Ident("question", "qobuz:9~x~local:2")
    assert ids.fmt("question", "t4~local:1") == "same:t4~local:1"
    for text in ("same:t4", "same:~local:1", "same:t4~local:x", "same:", "same:t4~"):
        with pytest.raises(ids.BadId) as e:
            ids.parse(text, ["question"])
        assert e.value.reason == "unknown_id" and "is not a question id" in e.value.message, text


def test_a_group_or_question_id_where_another_kind_is_meant_is_bad_id_kind():
    for text, allowed, said in (("dup:3-5", ["file"], "dup:3-5 is a duplicate group id, but this command takes a file"),
                                ("same:t4~local:1", ["file"], "same:t4~local:1 is a question id, but"),
                                ("file:3", ["duplicate"], "file:3 is a file id, but this command takes a duplicate group (dup:IDS)"),
                                ("file:3", ["question"], "a question (same:ID)")):
        with pytest.raises(ids.BadId) as e:
            ids.parse(text, allowed)
        assert e.value.reason == "bad_id_kind" and said in e.value.message, text
    assert ids.FORMS["duplicate"] == "dup:IDS" and ids.FORMS["question"] == "same:ID"


def test_a_version_id_is_cand_source_id_and_a_song_keys_form_is_not_one():
    assert ids.fmt("candidate", "youtube_music:x") == "cand:youtube_music:x"
    assert ids.FORMS["candidate"] == "cand:SOURCE:ID"
    assert ids.parse("cand:soundcloud:123", ["candidate"]) == ids.Ident("candidate", "soundcloud:123")
    for text in ("cand:x", "cand:", "cand::x", "cand:qobuz:"):
        with pytest.raises(ids.BadId) as e:
            ids.parse(text, ["candidate"])
        assert e.value.reason == "unknown_id" and "is not a version id: cand:SOURCE:ID is." in e.value.message, text
    with pytest.raises(ids.BadId) as e:  # a song key's own form is a track
        ids.parse("youtube_music:x", ["candidate"])
    assert e.value.reason == "bad_id_kind"
    assert "is a track id, but this command takes a version (cand:SOURCE:ID)" in e.value.message
    with pytest.raises(ids.BadId) as e:
        ids.parse("cand:qobuz:1", ["track"])
    assert e.value.reason == "bad_id_kind" and "is a version id, but this command takes a track" in e.value.message


@pytest.mark.parametrize("kind", ids.KINDS)
def test_no_sentence_that_names_a_kind_puts_its_form_in_parentheses_twice(kind):
    """The kind names carry their own `(form)`; the sentences that name them add no parentheses of their own (rehearsal
    V4.6b: "(a version (cand:SOURCE:ID))")."""
    other = "file" if kind != "file" else "job"
    messages = [ids._not_an_id("nonsense", (kind,)).message, ids._not_an_id("nonsense", (kind, other)).message,
                ids._wrong_kind(other, (kind,), "x").message]
    try:
        ids.parse("nonsense", [kind])
    except ids.BadId as e:
        messages.append(e.message)
    except ValueError:
        pass
    for message in messages:
        assert "((" not in message and "))" not in message and message.count("(") <= 1, message
    if f"({ids.FORMS[kind]})" in ids._KIND_WORDS[kind]:  # the kinds whose name carries its form: the message shows it
        assert ids.FORMS[kind] in messages[0], messages[0]
