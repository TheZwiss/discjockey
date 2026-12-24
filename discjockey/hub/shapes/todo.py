"""The shapes of To-do and of one song's details (issue 39, phase 2, E7b): `todo`, `track`, the Missing files preview,
the upgrade and undo previews, the rekordbox preview, the song finder and the selection of a listing, and the results of
the jobs that act on a song (`hide`, `never_download`, the bought file, a candidate, a link, the rekordbox check, Missing
files, the upgrade batches and their undo). The meanings are those of `docs/hub-bridge-contract.md` ("Reads", "Upgrades
and batches", "Auto-upgrade", "Missing files").

`ANSWERS` maps a method to the shape of its answer without `ok` (a J method: the shape of its job's result); `RESULTS`
maps a job kind to the shape of its `JobFinished.result`."""
from typing import Annotated, Literal, NotRequired, TypedDict

from .common import (Action, AwayMark, Confirm, EmptyKind, FailNext, FailPersonStep, MarkTone, Outcome, PlaylistService,
                     Quality, Result, SourceHow, TextPart, TodoFilter, TrackRow, WaitMark)
from .kernel import F, alias, shape, values

TodoGroupKey = alias(
    "TodoGroupKey",
    Literal["rekordbox_check", "missing_file", "same_song", "duplicate", "upgrade_ready", "cdj", "not_found", "weak",
            "good_lossy", "fake", "other"],
    doc="A To-do group: a `TodoFilter` without `all`. The groups always come in this order.")
FileState = alias(
    "FileState", Literal["here", "offline", "folder_missing", "file_missing"],
    doc="Whether a file is there now: `here`; `offline` (its drive is not connected); `folder_missing` (its watched "
        "folder is not found); `file_missing` (the folder is there, the file's path is not: it went since the last "
        "scan, or its row waits as missing).")
MissingAction = alias(
    "MissingAction", Literal["download_again", "dont_want"],
    doc="What the user can do for a song whose file waits as missing: Download again for a song in a playlist that is "
        "not on Never download, Don't want it for any other (the song decides, `missing.action_for`); a Download "
        "again song gets Don't want it as a second button (`MissingView.also`).")
MissingReason = alias(
    "MissingReason",
    Literal["not_missing", "away", "wrong_action", "found_twice", "check_open", "place_refused", "asked"],
    doc="Why the Missing files action can't run for a song now (`missing.why_not`), the first that applies.")


# --- the parts of a song's details (`track`, its answer below: its decision is made of To-do's items) ---

@shape
class Alignment(TypedDict):
    """How well a parked version lines up with the current file (the measurement behind \"the cues stay\")."""
    drift_ms: Annotated[float | None, F("Drift over the file in milliseconds, or null when not measured.",
                                        shown=False)]
    offset_ms: Annotated[float | None, F("Offset between the two files in milliseconds, or null when not measured.",
                                         shown=False)]
    offset_samples: Annotated[int | None, F("The offset in samples, or null when not measured.", shown=False)]
    result: Annotated[str, F("What the two files measured as: exact, shifted, different or unknown.")]
    text: Annotated[str, F("The measurement in words (\"matches exactly\").")]


@shape
class AutoRefused(TypedDict):
    """The refusal the sync's Auto-upgrade phase recorded on a parked upgrade; shown whatever the switch says."""
    reason: Annotated[Literal["timing", "not_analysed", "cloud", "space", "needs_choice"],
                      F("Why the phase left it alone.")]
    message: Annotated[str, F("The refusal in words.")]
    at: Annotated[str | None, F("When it was recorded, an ISO time.")]


@shape
class UpgradeRekordbox(TypedDict):
    """rekordbox's cached state on this Mac."""
    state: Annotated[Literal["ready", "none", "unreadable"],
                     F("`ready`: a library Discjockey can open; `none`: no rekordbox library; `unreadable`: one it "
                       "cannot open.")]
    running: Annotated[bool, F("Whether rekordbox is open.")]


UpgradeWayKey = alias(
    "UpgradeWayKey", Literal["same_track", "new_track"],
    doc="One way a parked better version goes in, the word `upgrade` takes: `same_track` keeps rekordbox's track (its "
        "cues), `new_track` adds the file as a new one.")


@shape
class UpgradeWay(TypedDict):
    """One way a better version goes in."""
    way: Annotated[UpgradeWayKey, F("The way.", shown=False)]
    label: Annotated[str, F("The way's name: \"Same track\", for a selection \"Same track · 3\".")]
    summary_text: Annotated[str, F("Its one line while the other way is picked.")]
    outcomes: Annotated[list[Outcome], F("What it does, in order.")]
    recommended: Annotated[bool, F("True for Same track when both ways are offered.")]
    button: Annotated[Action, F("The filled button that replaces the file this way.")]


@shape
class UpgradeWays(TypedDict):
    """The \"In rekordbox\" card of a parked better version."""
    choice: Annotated[bool, F("Both ways can be picked.")]
    way: Annotated[UpgradeWayKey, F("The way the button runs before a pick (Same track with a choice).")]
    options: Annotated[list[UpgradeWay], F("Both ways with a choice, else exactly the one that will run, its "
                                           "`outcomes` what will happen.")]
    title_text: Annotated[str, F("The card's title: \"In rekordbox\", or \"The new file\" on a Mac without rekordbox.")]
    reason_text: Annotated[str | None, F("Why Same track isn't offered, or what it means without rekordbox; null with a "
                                         "choice.")]
    tip_text: Annotated[str | None, F("\"Quit rekordbox before you replace\", only where a rekordbox write follows and "
                                      "no outcome says it.")]


@shape
class Upgrade(TypedDict):
    """The better version parked for a song (`track().upgrade`); null on the song when none waits. Swap only when
    `swap_safe` and `swap_possible`; `cue_text` is the line to show."""
    file: Annotated[str, F("The parked file's path, under Upgrades ready/.", shown=False)]
    source: Annotated[str, F("Where it came from: one of `Source`'s values or another word the engine reports.")]
    source_name: Annotated[str, F("The source in short words (Qobuz, YT Music, SoundCloud).")]
    source_id: Annotated[str, F("The source's own id for it.", shown=False)]
    found: Annotated[str, F("The day it was found, an ISO date.")]
    what: Annotated[str, F("What it is (\"lossless version\", or e.g. \"256 kbps version\").")]
    quality_line: Annotated[str, F("The new version's quality, as the current file's `format_line` says it "
                                   "(\"FLAC · lossless\").")]
    format_line: Annotated[str, F("The parked version's quality in the words of the current file's "
                                  "`source_format_line` (\"FLAC · lossless\", \"AAC · 256 kbps\").")]
    alignment: Annotated[Alignment, F("How it lines up with the current file.")]
    cue_text: Annotated[str, F("The line about the cues: the measurement combined with `swap_possible`.")]
    edit_text: Annotated[str, F("Whether it is the same edit as the current file, in words (\"The same edit, 12 ms "
                                "apart\").")]
    edit_tone: Annotated[Literal["good", "warn", "muted"], F("The dot beside `edit_text`: the same edit (`good`), "
                                                             "another one (`warn`), not compared (`muted`).")]
    swap_safe: Annotated[bool, F("The two files measured as the same edit (exact or shifted).")]
    swap_possible: Annotated[bool, F("Same track can run now (any format); `why_not` says why not otherwise.")]
    why_not: Annotated[str | None, F("The eligibility reason key that blocks Same track, null when it can run.")]
    swap_how: Annotated[Literal["in_place", "new_aiff"],
                        F("`in_place`: an AIFF takes the audio; `new_aiff`: a new AIFF with a clean name, rekordbox's "
                          "track pointed at it.")]
    rekordbox: Annotated[UpgradeRekordbox, F("rekordbox's cached state on this Mac.")]
    auto_refused: Annotated[AutoRefused | None, F("The refusal the sync's Auto-upgrade phase recorded, or null; also "
                                                  "null while `auto_waits` (waiting is said first).")]
    auto_waits: Annotated[bool, F("The sync met rekordbox open for this upgrade: true only while the switch is on and "
                                  "Same track could run.")]
    audio_url: Annotated[str | None, F("The media URL of the parked file, or null.", shown=False)]
    ways: Annotated[UpgradeWays, F("How the new version can go in, and each way's button.")]
    discard: Annotated[Action, F("The button that deletes the new version; whatever the ways say, it is offered.")]


@shape
class FreeDownload(TypedDict):
    """The artist's free download of a SoundCloud version: a gate page (follow, like or e-mail) or SoundCloud's own
    download button."""
    url: Annotated[str, F("The page to open (SoundCloud's own page when `direct`).", shown=False)]
    host: Annotated[str, F("The gate page's host (hypeddit.com).")]
    direct: Annotated[bool, F("SoundCloud's own download button, not a gate page.")]
    title: Annotated[str, F("The title of the upload.")]
    uploader: Annotated[str, F("Who uploaded it.")]
    hint_text: Annotated[str, F("What it asks for and usually gives: \"The artist's own file · …\" when `direct`, "
                                "\"For a follow, a like or an e-mail · …\" for a gate page.")]


@shape
class TrackLink(TypedDict):
    """The track's page on the service it was read from."""
    url: Annotated[str, F("The page to open.", shown=False)]
    label: Annotated[str, F("\"Open in Spotify\", \"Open in Qobuz\", \"Open in SoundCloud\" or \"Open in YouTube "
                            "Music\".")]
    service: Annotated[PlaylistService, F("The service the page belongs to (the logo beside \"Open in …\").")]


@shape
class TrackBuyLinks(TypedDict):
    """Where to buy the song."""
    beatport: Annotated[str, F("A Beatport search for it.", shown=False)]
    bandcamp: Annotated[str, F("A Bandcamp search for it.", shown=False)]


@shape
class CdjWords(TypedDict):
    """What the CDJs refuse in a file, in words (the `cdj` of `track().aiff` and of an AIFF plan item)."""
    short: Annotated[str, F("To-do's one line.")]
    words: Annotated[str, F("The sentence for the panels.")]


@shape
class AiffRow(TypedDict):
    """One row of the AIFF card: a label with its words, or, in the Name row, with the file's names."""
    label: Annotated[str, F("\"Now\", \"Becomes\", \"Name\" or \"Space\".")]
    text: Annotated[str | None, F("The row's words; null in the Name row, which has the file's names instead.")]
    file_name: Annotated[str | None, F("The file's name now; only in the Name row.")]
    new_name: Annotated[str | None, F("The name the file gets; null when it keeps its name, when no name is free, and "
                                      "in every other row.")]


# `from` is a Python keyword, so the shape is written in the functional form
TrackAiff = TypedDict("TrackAiff", {
    "action": Annotated[Literal["convert", "rename"] | None, F("What can run, or null when nothing can.")],
    "why_not": Annotated[str | None, F("An `EligibleReason` key when the action is blocked, else null.")],
    "kind": Annotated[str | None, F("The kind of item (an `AiffKind`: flac, wav, alac, aiff_hires, tags, name, ...); "
                                    "null when `action` is.")],
    "from": Annotated[str | None, F("The file's format line (\"FLAC · 24-bit · 96 kHz\").", shown=False)],
    "to": Annotated[str | None, F("What a Convert makes (\"AIFF · 16-bit · 44.1 kHz\"); null for a rename.",
                                  shown=False)],
    "name_now": Annotated[str, F("The file's name now.", shown=False)],
    "new_name": Annotated[str | None, F("The file's name when done (equal to `name_now` for a Convert whose AIFF ends "
                                        "where the old file was).", shown=False)],
    "bytes": Annotated[int, F("The room the render needs.", shown=False)],
    "lossy": Annotated[bool, F("Whether the file is lossy.", shown=False)],
    "cdj": Annotated[CdjWords | None, F("What the CDJs refuse in the file, or null.")],
    "rows": Annotated[list[AiffRow], F("What the file is and what the step makes of it, in the order drawn: Now, "
                                       "Becomes, Name, Space for a Convert (a blocked one too), Name alone for a "
                                       "rename, Now alone where nothing can run. A format that is not known has no Now "
                                       "row.")],
    "outcomes": Annotated[list[Outcome], F("What a Convert that can run promises, only with a rekordbox library "
                                           "Discjockey can open: the track keeps its cues, it becomes an AIFF file "
                                           "and, while rekordbox runs, the step to quit it. Else empty.")],
    "lossy_text": Annotated[str | None, F("What an AIFF of a lossy file costs; null for a lossless file, a rename and "
                                          "a step that is blocked.")],
})
TrackAiff.__doc__ = (
    "What Convert and \"Give it its clean name\" can do for a file (issue 33 stage D); null on the song: no file, a "
    "download or a parked upgrade (the upgrade decision stands). `why_not` set means the action is blocked: for "
    "`rekordbox_unreadable`, `cloud` and `rename_blocked` the `action` and its `kind` / `to` / `new_name` / `bytes` are "
    "still the step's own (judged as if rekordbox were not in the way; no free name is a rename with `new_name` null), "
    "so the card shows Becomes, Name and Space and says why it waits. For any other reason (an `EligibleReason` key "
    "such as `named_already`, `away`) `action` is null, `kind` / `to` / `new_name` null, `bytes` 0. `from`, `lossy` and "
    "`cdj` always say what the file is. `rows`, `outcomes` and `lossy_text` say the same in the words of the card.")
shape(TrackAiff)


@shape
class MissingAlso(TypedDict):
    """The second button of a song whose main action is Download again (`missing.view`'s `also`): Don't want it, with
    its own reason and words."""
    action: Annotated[Literal["dont_want"], F("Always Don't want it.")]
    label: Annotated[str, F("The button's words, \"Don't want it…\" (it asks first).")]
    tone: Annotated[Literal["danger"], F("The button's tone.")]
    why_not: Annotated[MissingReason | None, F("Why it can't run now, null when it can.")]
    words: Annotated[str | None, F("The reason's sentence, null when `why_not` is null.")]
    foot_note: Annotated[str | None, F("The words to show under a disabled button, as the main button's.")]
    will: Annotated[str, F("What it does for this song (\"Forgotten, and never downloaded again\" for a playlist "
                           "song).")]


@shape
class MissingView(TypedDict):
    """What the user can do for a song whose file waits as missing (`missing.view`): the single song's button, why it
    can't run, and what it does."""
    since: Annotated[str, F("The ISO day of the first scan that missed the file.")]
    place: Annotated[str, F("Where the file was (the Folder column's words); empty without a path.")]
    action: Annotated[MissingAction, F("The song's main action (the song decides, not a choice).")]
    label: Annotated[str, F("The song's main button: \"Download again\" or \"Don't want it…\".")]
    tone: Annotated[Literal["filled", "danger"], F("The button's tone: `filled` for Download again, `danger` for "
                                                   "Don't want it (it asks first).")]
    why_not: Annotated[MissingReason | None, F("Why the action can't run now, null when it can.")]
    words: Annotated[str | None, F("The reason's sentence, null when `why_not` is null.")]
    foot_note: Annotated[str | None, F("The words to show under a disabled button: `words`, null when nothing holds "
                                       "the action back or the note above says them already (found in several "
                                       "places, its drive away).")]
    will: Annotated[str, F("What the action does for this song (\"Downloads again at your next sync\", \"Gets the "
                           "better version already waiting for it at your next sync; nothing is downloaded\", "
                           "\"Forgotten, and never downloaded again\", \"Forgotten from your library\").")]
    also: Annotated[MissingAlso | None, F("The second button, Don't want it, for a song whose main action is Download "
                                          "again; null for any other song.")]
    upgrade_waiting: Annotated[bool, F("A parked better version waits (Download again puts it in, Don't want it "
                                       "deletes it).")]
    in_missing_files: Annotated[bool, F("To-do's Missing files group lists the song: true unless Download again was "
                                        "asked and no held refusal keeps it there.")]


@shape
class MissingDetail(MissingView):
    """`track().missing`: the song's `MissingView` plus the words of the details panel. Null on the song when its file
    isn't marked missing (a file gone since the last scan shows `file_state` `file_missing` without it)."""
    line: Annotated[str, F("\"Missing since 12 Nov. It was in Techno 2019.\"; in several places \"Found in 2 places: "
                           "Techno 2019 and Old crates.\"")]
    hint: Annotated[str, F("What can be done, by `why_not` first and then by action: the To-do panel's, with its "
                           "buttons.")]
    hint_library: Annotated[str, F("The same for the Library, whose foot only opens To-do; the same text when the song "
                                   "was found in several places or was asked for already.")]


# --- To-do ---

@shape
class CdjWhy(CdjWords):
    """Why the CDJ-3000 or the CDJ-2000NXS2 refuses or stutters on a file (`cdj.cdj_problem`)."""
    reason: Annotated[Literal["format", "bitrate", "bits", "rate_high", "rate_low"], F("The problem's key.")]


@shape
class RekordboxCheckBatch(TypedDict):
    """The AIFF batch that left a check."""
    id: Annotated[int, F("The batch's id.", shown=False)]
    size: Annotated[int, F("How many of its checks are still open.")]


@shape
class RekordboxCheckWritten(TypedDict):
    """What was written in rekordbox."""
    entries: Annotated[int, F("How many tracks.")]
    kept: Annotated[list[str], F("The fields kept as the user edited them.")]


@shape
class RekordboxCheckView(TypedDict):
    """A `rekordbox_check` item's check (`views.check_view`): the step that left it, what the two files measured as and
    what to do in rekordbox. The item's `detail` is the row's short line."""
    reason: Annotated[str, F("The step that left the check: wrong_song, added_as_new, swapped, repointed, converted, "
                             "renamed or placed_missing.")]
    since: Annotated[str | None, F("When the check was left, an ISO time, or null.")]
    match: Annotated[str | None, F("What the two files measured as (exact, shifted, different, unknown); null in "
                                   "records from before it.")]
    offset_ms: Annotated[float | None, F("The measured offset in milliseconds, or null.", shown=False)]
    moved: Annotated[bool, F("Whether the audio moved against rekordbox's timeline.")]
    aligned: Annotated[bool, F("An added file that Discjockey rendered lined up with rekordbox's timeline of the old "
                               "one: the old track's cues fit it to the sample; false for a swap and in records from "
                               "before it.")]
    text: Annotated[str, F("The whole instruction for the person.")]
    old_path: Annotated[str | None, F("Where the old file (added) or the copy of the old audio (swap) is now; null "
                                      "without an undo record.")]
    relocate: Annotated[bool, F("An added file whose old file is an AIFF, so rekordbox's Relocate takes the new file; "
                                "false for any other old file and for records from before it.")]
    reload_tag: Annotated[bool, F("False when Discjockey wrote rekordbox's text itself (no Reload Tag step); true for "
                                  "older records.")]
    batch: Annotated[RekordboxCheckBatch | None, F("The AIFF batch that left the check, null when none.")]
    rekordbox: Annotated[RekordboxCheckWritten | None, F("What was written in rekordbox, null when nothing.")]
    old_name: Annotated[str | None, F("A `renamed` check's old base name (\"Artist - Title [FREE DL].aiff\"), null for "
                                      "every other check.")]
    undo_text: Annotated[str, F("What the check's undo button says (\"Undo the conversion\"; \"Undo the replace\" for "
                                "a step that put in a better version).")]
    in_rekordbox: Annotated[bool, F("Whether rekordbox has the check's track: what was written there, else a swap's "
                                    "track.")]
    rekordbox_text: Annotated[str | None, F("What to say about rekordbox under the check's row: the texts kept as the "
                                            "person edited them, or that the file isn't in the collection; null when "
                                            "there is nothing to add.")]
    file_name: Annotated[str | None, F("The name of the song's file now; null without a file.")]
    person_steps: Annotated[list[FailPersonStep], F("The card's numbered steps as the command line says them (the "
                                                    "window draws `card.steps`), in order; a card without steps that "
                                                    "waits for the person is one step with the whole note; empty for a "
                                                    "check that leaves nothing to do.")]


BadgeTone = alias("BadgeTone", Literal[(*values("Quality"), "muted")],
                  doc="The colour of a To-do row's badge: a quality class, or `muted` for a batch whose tracks differ.")


@shape
class TodoBadge(TypedDict):
    """The badge in a To-do row's quality column."""
    tone: Annotated[BadgeTone, F("Its colour.")]
    text: Annotated[str, F("Its words: \"LOSSLESS\", \"16.0 kHz\", \"MIXED\".")]


@shape
class TodoItemBase(TrackRow):
    """One song of a To-do group: the row plus the group's own words. `pair`, `can_undo` and the others are set only on
    the groups that use them. `free` and `own` are NotRequired because the engine leaves them off some items (findings,
    the window's types call both always there)."""
    group: Annotated[TodoGroupKey, F("The group the item is in.")]
    detail: Annotated[str, F("The row's short line (what to do, or why it is here).")]
    item_key: Annotated[str, F("The item's key, unique over all groups: `<group>/<track_id>`, a question "
                               "`same_song/<song key>/<own key>`, a duplicate group `duplicate/<group id>`.",
                               shown=False)]
    name: Annotated[str, F("The row's name: the song's \"Artist – Title\" (a part that is empty is left out), a batch's "
                           "\"3 tracks upgraded\".", shown=False)]
    sub: Annotated[str, F("The row's second line: \"folder · detail\" (a part that is empty is left out), a batch's "
                          "\"today · Same track\".", shown=False)]
    badge: Annotated[TodoBadge, F("The row's quality badge: the track's; a question's is its file's; a batch's the one "
                                  "its tracks share, else MIXED.", shown=False)]
    away: Annotated[AwayMark | None, F("Why the item's file isn't there to play, said in place of its badge; null for "
                                       "a file that is here, a song without a file, a batch, and in Missing files for "
                                       "a file that is missing (the group's head says it).")]
    dim: Annotated[bool, F("The row's cover and name are dimmed: no playlist holds the song any more (never an own "
                           "file), its file is away (`away`), or a CDJ file's Convert has to wait (`aiff`).")]
    dim_text: Annotated[str | None, F("Why the row is dimmed, for its tooltip, where no tag says it: a song that left "
                                      "every playlist, a Convert that waits; null on every other row and where those "
                                      "have no words.")]
    free: NotRequired[Annotated[bool, F("The artist gives it away: a not found, weak, good lossy or fake track with a "
                                        "free download (the row's FREE tag). Not sent by the engine on a "
                                        "`rekordbox_check` item (finding).")]]
    own: NotRequired[Annotated[bool, F("A file of the user's own that the import found (no playlist holds it). Not sent "
                                       "by the engine on a duplicate group's item (finding); a `TrackRow` has it "
                                       "always.")]]
    file_state: Annotated[Literal["here", "offline", "folder_missing", "file_missing", "no_file"],
                          F("Whether the item's file is there now (`FileState`), or `no_file`: the song has none "
                            "(Not found).")]
    missing: NotRequired[Annotated[MissingView, F("`missing_file` items (issue 43): the song's waiting file, with its "
                                                  "action and the engine's words.")]]
    can_undo: NotRequired[Annotated[bool, F("`rekordbox_check` items: the check belongs to a swap or an added file "
                                            "`undo_upgrade` can still put back.", shown=False)]]
    check: NotRequired[Annotated[RekordboxCheckView, F("`rekordbox_check` items: the check.")]]
    same_track: NotRequired[Annotated[str | None, F("`upgrade_ready` items: why Same track can't run now (an "
                                                    "`EligibleReason` key), null when it can.")]]
    cdj: NotRequired[Annotated[CdjWhy, F("`cdj` items: what the CDJs refuse in the file.")]]
    aiff: NotRequired[Annotated[str | None, F("`cdj` items: why Convert can't run now (an `EligibleReason` key), null "
                                              "when it can.")]]


# --- the import's two groups: a question and a duplicate group ---

@shape
class FileSide(TypedDict):
    """One file of a question or of a duplicate group. `path` is absolute for an import folder's file."""
    file_id: Annotated[int, F("The file's id.", shown=False)]
    id: Annotated[str, F("The file's id as the command line takes it, `file:<n>`; the player queues the file under it.")]
    song_key: Annotated[str | None, F("The song the file is linked to, or null.", shown=False)]
    path: Annotated[str, F("The file's path.")]
    name: Annotated[str, F("The file's name.")]
    folder_text: Annotated[str, F("The last folder of its path; empty for a file at the root.")]
    format_text: Annotated[str, F("Its format as the extension says it (\"AIFF\", \"MP3\"); empty without one.")]
    artist: Annotated[str, F("The artist.")]
    title: Annotated[str, F("The title.")]
    duration_s: Annotated[float, F("The length in seconds.")]
    quality: Annotated[Quality, F("The colour class.")]
    quality_label: Annotated[str, F("The words next to the colour.")]
    online: Annotated[bool, F("The file is there by the folder rule only (`here`), not offline.")]
    audio_url: Annotated[str | None, F("The media URL to play; null only for a file that is offline or can't be "
                                       "played (an import folder's file plays through `file/<file_id>`).",
                                       shown=False)]
    in_playlist: Annotated[bool, F("Whether the file is the library's file of a playlist song.")]


@shape
class DuplicateFile(FileSide):
    """A file of a duplicate group, with what keeping it says."""
    recommended: Annotated[bool, F("The panel picks this file to keep (`pair.recommended` names it): at most one of a "
                                   "group.")]
    keep_text: Annotated[str, F("The button that keeps this file: \"Keep the AIFF\", \"Keep the lossless file\", "
                                "\"Keep the one in Old\", else \"Keep this file\".")]


@shape
class QuestionPairTrack(TypedDict):
    """The playlist song a question is about."""
    artist: Annotated[str, F("The artist.")]
    title: Annotated[str, F("The title.")]
    duration_s: Annotated[float, F("The length in seconds.")]
    folder: Annotated[str, F("The playlist folder.")]
    link: Annotated[TrackLink | None, F("The song's page (\"Open in Qobuz\"), or null.", shown=False)]


QuestionWhy = alias("QuestionWhy", Literal["artist", "no_artist", "length", "no_length"],
                    doc="Why a question is asked: the artist matched, the file has no artist, the lengths differ, or one "
                        "has none.")
DuplicateWhy = alias("DuplicateWhy", Literal["same_audio", "same_song"], doc="Why the files of a group are one group.")


@shape
class CompareLine(TypedDict):
    """One line of \"Is this the same song?\": the playlist song beside the user's file."""
    key: Annotated[Literal["title", "artist", "length", "where"], F("What the line compares.")]
    song_text: Annotated[str, F("The playlist song's value as shown; \"—\" for one that isn't there.")]
    file_text: Annotated[str, F("The file's value as shown; \"—\" for one that isn't there.")]
    differs: Annotated[bool, F("The line the question's `why` is about.")]
    tip_text: Annotated[str | None, F("The file's whole path on `where`, else null.")]


@shape
class QuestionPair(TypedDict):
    """\"Is this the same song?\": a playlist song a file of the user's own might be."""
    id: Annotated[str, F("The question's id as the command line takes it, `same:<song key>~<own key>` (the window "
                         "ignores it).")]
    song_key: Annotated[str, F("The playlist song's key.", shown=False)]
    own_key: Annotated[str, F("The user's own song's key.", shown=False)]
    why: Annotated[QuestionWhy, F("Why it is asked.")]
    delta_s: Annotated[int | None, F("The file's length minus the song's in whole seconds; null with `no_length`.")]
    track: Annotated[QuestionPairTrack, F("The playlist song.")]
    file: Annotated[FileSide, F("The user's own file.")]
    lines: Annotated[list[CompareLine], F("The two side by side: title, artist, length, where.")]


@shape
class DuplicatePair(TypedDict):
    """A group of files that are the same audio or the same song: two or more, by file id."""
    group_id: Annotated[str, F("The group's id.", shown=False)]
    why: Annotated[DuplicateWhy, F("Why the files are one group.")]
    files: Annotated[list[DuplicateFile], F("The files of the group.")]
    recommended: Annotated[int | None, F("The `file_id` the panel picks to keep (the better sound, then AIFF), null "
                                         "when there is no clear winner.", shown=False)]
    recommended_why: Annotated[str | None, F("The recommendation's one line (\"Recommended: best quality\").")]
    keep_all_text: Annotated[str, F("The row that keeps every file: \"Keep both\" or \"Keep all\".")]
    keep_all_hint_text: Annotated[str, F("What that row does: the files stay and the to-do goes away.")]


@shape
class TodoPlainItem(TodoItemBase):
    """An item that is not a batch: one of a batch's checks, or any other single item."""
    pair: NotRequired[Annotated[QuestionPair | DuplicatePair, F("Only the import's two groups (`same_song`, "
                                                                "`duplicate`) have one.")]]
    key: NotRequired[Annotated[str, F("A batch item's key, `batch:<id>`.", shown=False)]]


@shape
class CheckButtons(TypedDict):
    """What can be done with one rekordbox check or several: the foot of a check's panel, of a batch's and of the
    selection (`hub/actions.py` `check_buttons`)."""
    done: Annotated[Action | None, F("Done for every song asked that has an open check (`rekordbox_checked`); null when "
                                     "none has one.")]
    undo: Annotated[Action | None, F("Undo of the songs in `undo_ids` (`undo_upgrade`); null when none can be undone.")]
    undo_ids: Annotated[list[str], F("The songs that can be undone now, in the order given.", shown=False)]
    cant_text: Annotated[str | None, F("\"2 can't be undone\", for the songs asked that Undo leaves out; null when all "
                                       "can.")]


@shape
class CheckStep(TypedDict):
    """One numbered step in rekordbox."""
    id: Annotated[str, F("`step:reload_tag`, `step:analyse_again`, `step:auto_relocate`, `step:relocate_new`, "
                         "`step:add_new_track`, `step:rebuild_usb`, or `step:placed_missing` (a batch's step "
                         "for a better version put in).", shown=False)]
    step_parts: Annotated[list[TextPart], F("The step's sentence, its emphasis marked.")]
    note_text: Annotated[str | None, F("The quieter words after the sentence, or null.")]
    songs: Annotated[list[str], F("The names of the songs a batch's step is about (Reload Tag, Auto Relocate, a "
                                  "version put in); empty on a step for all of the batch's songs and on a single "
                                  "check's step.")]


@shape
class CheckCard(TypedDict):
    """What is left to do in rekordbox for one check (`views.check_card`) or a batch's checks together
    (`views.batch_card`): the numbered steps, or the whole note."""
    tone: Annotated[Literal["warn", "info"], F("`warn`: something waits for the person; `info`: nothing is left to do.")]
    summary_text: Annotated[str | None, F("What the steps come to (\"same track, cues kept\", \"a new track\"); null "
                                          "without steps.")]
    lead_text: Annotated[str | None, F("The paragraph over the steps, or the whole note of a card without steps.")]
    steps: Annotated[list[CheckStep], F("The steps in the order to do them; empty when the note says it all.")]
    hint_text: Annotated[str | None, F("The line under the steps: what was kept as the person edited it, or where a "
                                       "missing track is found.")]


@shape
class BatchCheck(TypedDict):
    """A `BatchCheckItem`'s batch: the open checks of one AIFF batch, as one item. The engine words the batch, the
    window prints the words as they are."""
    id: Annotated[int, F("The batch's id.", shown=False)]
    size: Annotated[int, F("How many open checks the batch has.")]
    started: Annotated[str | None, F("The earliest check's date.")]
    aiff_id: NotRequired[Annotated[str, F("`aiff:<id>`, the id the command line takes for this batch (the window "
                                          "ignores it).", shown=False)]]
    started_by: Annotated[str | None, F("Who started the batch (`aiff_batches.started_by`): user, upgrade_all, "
                                        "make_aiff, cdj_all, auto_upgrade (the sync's Auto-upgrade phase), "
                                        "download_again (the same phase with the switch off, putting in the parked "
                                        "better version of a missing song); null when unknown.")]
    from_sync: Annotated[bool, F("The sync's last phase made the batch: it reads as \"Upgraded during your sync\".")]
    kind: Annotated[Literal["upgrade", "convert", "mixed"] | None,
                    F("The batch's own kind (`aiff_batches.kind`): a Convert batch says \"Made AIFF\"; null when "
                      "unknown.")]
    tip_text: Annotated[str, F("The names of its tracks, a line each: the row's tooltip.")]
    day_text: Annotated[str | None, F("The batch's day as it follows the list's title: \"today\", \"yesterday\", "
                                      "\"on 12 Nov\"; null without a day.")]
    card: Annotated[CheckCard | None, F("The steps for the batch's songs together; null when none has a step (each "
                                        "row says why).")]
    list_title: Annotated[str, F("The title of the batch's list.")]
    card_summary: Annotated[str | None, F("The summary of the \"In rekordbox\" card (\"same track(s), cues kept\", "
                                          "\"better versions in\"); null when the card has no steps.")]
    placed_summary: Annotated[str | None, F("\"better versions in\" when the batch holds a placement, else null.")]
    tracks: Annotated[list[TodoPlainItem], F("The batch's checks as single items.")]
    buttons: Annotated[CheckButtons, F("Done and Undo for the batch's checks.")]


@shape
class TodoItem(TodoPlainItem):
    """A To-do item as a group lists it: any of the optional keys of the groups' items."""
    batch: NotRequired[Annotated[BatchCheck, F("A batch's open checks (two or more) are one item.")]]


@shape
class QuestionItem(TodoItemBase):
    """An item of the `same_song` group."""
    pair: Annotated[QuestionPair, F("The question.")]


@shape
class DuplicateItem(TodoItemBase):
    """An item of the `duplicate` group."""
    pair: Annotated[DuplicatePair, F("The group of files.")]


@shape
class BatchCheckItem(TodoItemBase):
    """An item of the `rekordbox_check` group that stands for an AIFF batch (`group` `rekordbox_check`; the first
    track's row fields)."""
    key: Annotated[str, F("`batch:<id>`, also the item's `track_id`.", shown=False)]
    batch: Annotated[BatchCheck, F("The batch.")]


# --- what a song waits for: `track().decision` ---

@shape
class ReplacedFile(TypedDict):
    """One line of the card about what a check's step replaced."""
    what: Annotated[Literal["file", "folder"], F("`file`: the song's file; `folder`: what was put away.", shown=False)]
    name_text: Annotated[str, F("What the line is (\"New AIFF, lossless\", \"Your old file\"), for a clean name the "
                                "file's name itself.")]
    where_text: Annotated[str, F("Where it is (\"in Library/Hard_Bounce\", \"in Example Drive › Music\"), for a clean "
                                 "name \"its name now\" or \"its name before\".")]


@shape
class CheckReplaced(TypedDict):
    """What the step behind a check replaced and where it is now (`views.check_replaced`)."""
    title_text: Annotated[str, F("\"Replaced with lossless\", \"Replaced with the better version\", \"Converted to "
                                 "AIFF\" or \"Given its clean name\".")]
    since_text: Annotated[str | None, F("The day of the step (\"today\", \"yesterday\", \"12 Nov\"); null without one.")]
    files: Annotated[list[ReplacedFile], F("The file now, then the old one.")]
    undo_text: Annotated[str | None, F("What Undo puts back; null when it can't be undone now.")]


@shape
class CheckDecision(TypedDict):
    """The song has an open check in rekordbox."""
    kind: Annotated[Literal["check"], F("`check`.")]
    item_id: Annotated[str, F("The to-do item's id: the song's key.", shown=False)]
    item: Annotated[TodoItem, F("The check as To-do lists it for this song (never a batch's item).")]
    card: Annotated[CheckCard, F("What the panel draws of the check: its steps or its note.")]
    replaced: Annotated[CheckReplaced | None, F("What the step replaced and where it is now; null when it replaced "
                                                "nothing to show (the wrong song, a placement).")]
    buttons: Annotated[CheckButtons, F("Done and Undo for this check.")]


@shape
class DuplicateDecision(TypedDict):
    """A duplicate group holds one of the song's files."""
    kind: Annotated[Literal["duplicate"], F("`duplicate`.")]
    item_id: Annotated[str, F("The to-do item's id: the group's id.", shown=False)]
    item: Annotated[DuplicateItem, F("The group as To-do lists it: the panel draws its files.")]


@shape
class UpgradeDecision(TypedDict):
    """A better version waits for the song; its facts are `TrackDetail.upgrade`."""
    kind: Annotated[Literal["upgrade"], F("`upgrade`.")]
    item_id: Annotated[str, F("The to-do item's id: the song's key.", shown=False)]


TrackDecision = alias("TrackDecision", CheckDecision | DuplicateDecision | UpgradeDecision,
                      doc="The decision a song waits for, told apart by `kind`.")


# --- a song's details: `track` ---

@shape
class Cutoff(TypedDict):
    """The current file's cutoff as its stat card shows it: where the highs end."""
    value: Annotated[str | None, F("The measured cutoff in kHz with one decimal (\"16.0\"; the card adds the unit); null "
                                   "when the analysis found no edge.")]
    label: Annotated[str, F("What it means (\"where the highs end · lossless reaches about 22 kHz\"); a fake lossless "
                            "file names the format it really is.")]


@shape
class TrackDetail(TrackRow):
    """One song's details (`track`): the row plus everything the details panel shows. `audio_url` is null for every
    `file_state` but `here`."""
    sound_checked: Annotated[bool, F("False: an imported file whose sound isn't judged yet; `quality_line` then ends "
                                     "\"sound not checked yet\".")]
    file_state: Annotated[Literal["here", "offline", "folder_missing", "file_missing", "no_file"],
                          F("Whether the file is there now, decided per watched folder and, for a song whose file "
                            "waits as missing, by the stored mark (`offline` wins when its drive is away). "
                            "`no_file`: the song has no file (`path` is null, its `status` is `missing`).")]
    wait_mark: Annotated[WaitMark | None, F(
        "A song without a file that a playlist holds and that isn't on Never download: what it waits for, the mark of "
        "its Library row (NOT FOUND, Waiting or Switched off, with its tooltip), which heads the song instead of the "
        "quality badge; null otherwise.")]
    place: Annotated[str | None, F("Where the file sits, as the Folder column says it; null without a file.")]
    cutoff: Annotated[Cutoff | None, F("The cutoff stat card; null for a lossless file, a song without a file and a "
                                       "sound not checked yet.")]
    cutoff_text: Annotated[str | None, F("`cutoff` as one phrase (\"16.0 kHz · where the highs end · lossless reaches "
                                         "about 22 kHz\"); null when it is.")]
    isrc: Annotated[str | None, F("The song's ISRC, or null.")]
    playlists: Annotated[list[str] | None, F("The playlists whose read holds the song, switched-off ones too, as "
                                             "its Library row names them; null while none was read.")]
    in_playlist_count: Annotated[int | None, F("How many playlists hold the song; null until the playlists were "
                                               "read.")]
    quality_line: Annotated[str | None, F("The file's source and quality (\"YouTube OPUS · cutoff 16.0 kHz\"); null "
                                           "without a file.")]
    format_line: Annotated[str | None, F("The file itself (\"AIFF · 16-bit\", \"WAV · 24-bit\", \"FLAC\"); null "
                                         "without a file.")]
    source_full: Annotated[str | None, F("The source in full words (\"YouTube Music\", \"bought\", \"your own "
                                         "file\"); null without a file.")]
    source_format_line: Annotated[str | None, F("What the download was made from (\"Opus · 135 kbps\", \"FLAC\"); "
                                                "null without a file and for an own or bought file.")]
    source_how: Annotated[SourceHow | None, F("How the source was found; null for an own or bought file and for a "
                                              "file from before this was stored.")]
    source_url: Annotated[str | None, F("The source's page; null when it is the song's own page (`track_link`).",
                                        shown=False)]
    track_link: Annotated[TrackLink | None, F("The track's page on the service it was read from, or null.")]
    next_qobuz_check: Annotated[str | None, F("An ISO date, `next_sync`, or null.")]
    next_qobuz_check_text: Annotated[str | None, F("`next_qobuz_check` in words (\"tried again at the next sync\", "
                                                   "\"next try in 3 days\"), as a Library row's `next_try_text` says "
                                                   "it; null when it is.", shown=False)]
    rejected_sources: Annotated[list[str], F("The sources the user rejected for this song.")]
    buy_links: Annotated[TrackBuyLinks, F("Search links to buy the song.")]
    free_downloads: Annotated[list[FreeDownload], F("The artists' free downloads found on SoundCloud while the track "
                                                    "is not lossless.")]
    bought_name: Annotated[str, F("The path a bought file would be dropped at.", shown=False)]
    bought_name_text: Annotated[str, F("`bought_name` as the drop zone words it: its folder as the app words folders "
                                       "(the home folder as ~, another drive as \"Drive › folders\"), without "
                                       "\".wav\".")]
    audio_url: Annotated[str | None, F("The media URL of the file; null for every `file_state` but `here`.",
                                       shown=False)]
    upgrade: Annotated[Upgrade | None, F("The parked better version, or null.")]
    decision: Annotated[TrackDecision | None,
                        F("What stands before anything else can be done with the song: its open rekordbox check, then "
                          "a duplicate group with its file, then a better version waiting (none while the song's file "
                          "waits as missing); null when nothing does.")]
    aiff: Annotated[TrackAiff | None, F("What Convert and the clean name can do for this file, or null.")]
    missing: Annotated[MissingDetail | None, F("The song's file waits as missing, or null.")]
    in_todo: Annotated[bool, F("The song is on the To-do list, so \"Open in To-do\" lands on it: as on a Library row.")]
    actions: Annotated[list[Action], F(
        "The song's buttons (`Action`), in the order drawn: Convert or its clean name and Open in To-do (To-do first "
        "when the Convert is not `primary`), then Find a version or Wrong song?, a bought file, Show in Finder, "
        "Hide.")]
    place_text: Annotated[str | None, F("`place` as the head says it: \"in Techno 2019\"; null without a file.")]
    playlists_text: Annotated[str | None, F("The names of `playlists`, joined; null when no playlist holds the song, or "
                                            "while the playlists weren't read (`playlists` tells the two apart).")]
    file_name: Annotated[str | None, F("The file's name without its folders; null without a file.")]
    source_url_text: Annotated[str | None, F("`source_url` cut short for a line (\"youtube.com/watch?v=…\"); null "
                                             "without one.")]
    source_how_text: Annotated[str | None, F("How the source was found, in words (\"found by ISRC\"); null when "
                                             "`source_how` is.")]
    quality_text: Annotated[str, F("What the quality class means, beside the badge (\"hard to hear\" where the "
                                   "badge already says LOSSY, \"sound not checked yet\").")]
    file_state_text: Annotated[str | None, F("Why the file isn't there (\"Offline: connect the drive\"); null when it "
                                             "is, or without one.")]


@shape
class TrackAnswer(TypedDict):
    """The answer of `track`."""
    track: Annotated[TrackDetail, F("The song's details.")]


# --- the groups and the page ---

@shape
class MissingAll(TypedDict):
    """The `missing_file` group's `all`: what the head link and the commands' `--all` act on."""
    download_again: Annotated[int, F("Items not hidden whose action is Download again and can run now.")]
    dont_want: Annotated[int, F("Items not hidden whose main action or second button is Don't want it and can run "
                                "now.")]
    label: Annotated[str | None, F("The head link's words, \"Select all · {k}\" over the group's items that are not "
                                   "hidden; null under two.")]
    ids: Annotated[list[str], F("The songs \"Select all\" selects, in list order: every item that is not hidden, one "
                                "that can't act now too.", shown=False)]


@shape
class TodoGroupStopped(TypedDict):
    """The newest stopped batch with items left."""
    batch_id: Annotated[int, F("The batch's id.", shown=False)]
    left: Annotated[int, F("How many items are left.")]


@shape
class TodoGroupHead(TypedDict):
    """What every To-do group has."""
    label: Annotated[str, F("The group's name.")]
    hint: Annotated[str, F("The group's one line.")]
    multi: Annotated[bool, F("Whether several items of the group can be selected at once.", shown=False)]
    items: Annotated[list[TodoItem], F("The items of the group.")]
    n: Annotated[int, F("How many items the group lists, a batch as one (hidden ones too when they are listed): the "
                        "count in its head.")]
    head_action: Annotated[Action | None, F("The group's head button (`upgrade_ready` and `cdj`: Upgrade all or Convert "
                                            "all from two songs that can run, Resume while a batch is stopped), or "
                                            "null.")]
    stopped: NotRequired[Annotated[TodoGroupStopped | None, F("The newest stopped batch with items left "
                                                              "(`upgrade_ready`, `cdj`).")]]


@shape
class MissingGroup(TodoGroupHead):
    """The `missing_file` group (issue 43)."""
    key: Annotated[Literal["missing_file"], F("The group's key.")]
    all: NotRequired[Annotated[MissingAll, F("Counts by action what the head link and the commands' `--all` act "
                                             "on.")]]


@shape
class CountedGroupAll(TypedDict):
    """`all` of a counted group. `upgrade_ready`: Upgrade all's counts (Same track can run `n` / the edit needs a
    choice `m` / waits for something else `k`). `cdj`: what Convert all can do now `n` and what waits `k`, no `m`."""
    n: Annotated[int, F("What can run now.")]
    m: NotRequired[Annotated[int, F("`upgrade_ready` only: what needs a choice.")]]
    k: Annotated[int, F("What waits for something else.")]
    ids: Annotated[list[str], F("The songs the group's \"all\" button selects, in list order: the items that are not "
                                "hidden, in `cdj` only those that can run now (`n` of them).", shown=False)]


@shape
class CountedGroup(TodoGroupHead):
    """Every group but `missing_file`. `upgrade_ready` and `cdj` carry `all` and `stopped`."""
    key: Annotated[Literal["rekordbox_check", "same_song", "duplicate", "upgrade_ready", "cdj", "not_found", "weak",
                           "good_lossy", "fake", "other"], F("The group's key.")]
    all: NotRequired[Annotated[CountedGroupAll, F("What the group's bulk button acts on.")]]


TodoGroup = alias("TodoGroup", MissingGroup | CountedGroup, doc="One group of the To-do page.")


@shape
class TodoFilterChip(TypedDict):
    """One segment of To-do's filter strip."""
    key: Annotated[TodoFilter, F("The filter `todo` takes.", shown=False)]
    label: Annotated[str, F("The segment's words.")]
    count: Annotated[int, F("The items it holds (`chips`).")]
    dot: Annotated[Quality | None, F("Its quality dot; null where the filter is no quality.", shown=False)]


@shape
class Todo(TypedDict):
    """The To-do page (`todo`): the groups always in the order of `TodoFilter` (the import adds `same_song` and
    `duplicate` after the first; issue 43 `missing_file` second). `chips` counts exclude hidden items."""
    chips: Annotated[dict[str, int], F("How many items each filter holds, a key for every `TodoFilter` (hidden ones "
                                       "left out; `chips.all` counts each song once; `rekordbox_check` counts items, "
                                       "a batch is one).")]
    filters: Annotated[list[TodoFilterChip], F("The filter strip in its order: All, each filter that counts "
                                               "something, and the ones asked for (at zero too).")]
    check_tracks: Annotated[int, F("The tracks with an open check in rekordbox whatever the filter (a batch counts "
                                   "its `size`): the page header's number.")]
    hidden_count: Annotated[int, F("How many hidden items there are, for \"Show hidden (N)\".")]
    show_hidden: Annotated[bool, F("Whether hidden items are listed.")]
    sub: Annotated[list[str], F("The page header's second line as parts in order of importance (\"3 tracks are not "
                                "lossless yet\", \"2 songs are missing their file\"; [\"Nothing to do\"] when "
                                "none).")]
    groups: Annotated[list[TodoGroup], F("The groups with items, in order.")]
    empty: Annotated[EmptyKind | None, F("Why the page has nothing to show, or null.")]
    empty_text: Annotated[str | None, F("`empty`'s words for the command line (\"Everything is lossless.\"); for a "
                                        "listing of one group with nothing in it, that group's own (\"No questions are "
                                        "waiting.\"); null for no state or one the engine has no words for.")]


# --- Missing files ---

@shape
class MissingPreviewItem(TypedDict):
    """One song of `missing_files_preview` (`missing.preview`)."""
    track_id: Annotated[str, F("The song's key.", shown=False)]
    artist: Annotated[str, F("The artist.")]
    title: Annotated[str, F("The title.")]
    place: Annotated[str, F("Where its file was.")]
    since: Annotated[str | None, F("The ISO day its file was first missed; null when it is not missing.")]
    will: Annotated[bool, F("Whether the action runs for it now.")]
    reason: Annotated[MissingReason | None, F("Why not, null when `will`.")]
    words: Annotated[str, F("The action's `will` sentence when it does, else the reason's sentence.")]
    upgrade_waiting: Annotated[bool, F("A parked better version waits (Download again puts it in, Don't want it "
                                       "deletes it).")]
    never: Annotated[bool, F("Don't want it puts the song on Never download (a song in a playlist); false for Download "
                             "again, for a song in no playlist and for a song that will not run.")]


@shape
class MissingPreview(TypedDict):
    """`missing_files_preview`: what Download again or Don't want it would do for these songs, one item per song in the order
    asked (a key that is no song is an item with `reason` `not_missing`)."""
    action: Annotated[MissingAction, F("The action asked.")]
    items: Annotated[list[MissingPreviewItem], F("One item per song.")]
    n: Annotated[int, F("How many will run.")]
    ids: Annotated[list[str], F("The keys of the songs that run, in the order asked.", shown=False)]
    skipped: Annotated[int, F("How many will not.")]
    words: Annotated[str, F("The one line (\"2 songs download again at your next sync; 1 is skipped.\").")]
    button: Annotated[str | None, F("The selection panel's button over the `n` (\"Download again · 2\", \"Don't want it · "
                                    "2…\"); null when none runs.")]
    none_text: Annotated[str | None, F("The selection panel's line when neither action runs for any of these songs, "
                                       "the same in both actions' answers; null when one runs.")]
    why_text: Annotated[str | None, F("When this action runs for none of the songs, the one reason they all share; "
                                      "else null.")]
    confirm: Annotated[Confirm | None, F("Don't want it's question for them (the plural for several); null for Download "
                                         "again and for none.")]


@shape
class MissingItemResult(TypedDict):
    """One song of a finished `missing_files` job."""
    track_id: Annotated[str, F("The song's key.", shown=False)]
    name: NotRequired[Annotated[str, F("\"Artist – Title\", so a list of what was skipped needs no other answer; not "
                                       "in a result stored before it was added.")]]
    action: Annotated[MissingAction, F("The action asked.")]
    state: Annotated[Literal["done", "skipped"], F("What became of it.")]
    reason: Annotated[MissingReason | None, F("Why it was skipped, null when done.")]
    words: Annotated[str | None, F("A done song's `will` sentence or a skipped song's reason sentence.")]


@shape
class MissingResult(TypedDict):
    """`JobFinished.result` of `missing_files`. Every song skipped ends the job `changed` with this result kept."""
    action: Annotated[MissingAction, F("The action run.")]
    results: Annotated[list[MissingItemResult], F("One row per song.")]
    done: Annotated[list[str], F("The keys of the songs done.", shown=False)]
    skipped: Annotated[list[str], F("The keys of the songs skipped.", shown=False)]
    n_skipped: NotRequired[Annotated[int, F("How many were skipped; not in a result stored before it was added.")]]
    words: Annotated[str, F("The one line in the past (\"Forgot 2 songs; 1 of them is never downloaded again; 1 is "
                            "skipped.\").")]
    recovered: Annotated[list[tuple[str, bool]], F("What a recovery of an earlier crash put right, `[what, ok]` per "
                                                   "line.")]


@shape
class SwitchItemResult(TypedDict):
    """One song of a finished `hide` or `never_download` job."""
    track_id: Annotated[str, F("The song's key, as `track …` takes it.")]
    artist: Annotated[str | None, F("The song's artist, null when nothing knows it.")]
    title: Annotated[str | None, F("The song's title, null when nothing knows it.")]
    state: Annotated[Literal["done", "skipped"], F("What became of it; a song already as asked is `done`.")]
    reason: Annotated[Literal["changed"] | None, F("Why it was skipped (it is not in the library, or not in the sync plan), "
                                                   "null when done.")]
    words: Annotated[str, F("What became of it, in one sentence.")]


@shape
class SwitchResult(TypedDict):
    """`JobFinished.result` of `hide` (and `unhide`) and `never_download`: one row per song. Every song skipped ends
    the job `changed` with this result kept."""
    switch: Annotated[Literal["hide", "unhide", "never", "download"], F("The switch set.")]
    results: Annotated[list[SwitchItemResult], F("One row per song, in the order asked.")]
    done: Annotated[list[str], F("The keys of the songs done.", shown=False)]
    skipped: Annotated[list[str], F("The keys of the songs skipped.", shown=False)]
    words: Annotated[str, F("The one line (\"2 songs are hidden from the to-do list. 1 song is skipped.\").")]
    title_text: Annotated[str | None, F(
        "What heads the answer to `never_download`: \"Won't download Artist – Title\" or \"Back in the plan: Artist – "
        "Title\", the number of songs for several; null for `hide` and `unhide`, whose line is `words`, and with no "
        "song done.", shown=False)]
    recovered: Annotated[list[tuple[str, bool]], F("What a recovery of an earlier crash put right, `[what, ok]` per "
                                                   "line.")]


# --- the results of the jobs that act on a song ---

@shape
class OpResult(TypedDict):
    """The result of `add_bought_file`, `use_candidate`, `use_link` and `reject_current`."""
    track_id: Annotated[str, F("The song's key.", shown=False)]
    result: Annotated[Result, F("The report line of what was done.")]
    recovered: Annotated[list[tuple[str, bool]], F("What a recovery of an earlier crash put right, `[what, ok]` per "
                                                   "line.")]


@shape
class ItemResultRekordbox(TypedDict):
    """What was written in rekordbox for one track."""
    entries: Annotated[list[str], F("The rekordbox tracks written.", shown=False)]
    kept: Annotated[list[str], F("The fields kept as the user edited them.")]


@shape
class ItemResult(TypedDict):
    """One track of a batch."""
    track: Annotated[str, F("The song's key.", shown=False)]
    action: Annotated[str, F("What was done: same_track, add_new, convert, rename, ...")]
    state: Annotated[Literal["planned", "done", "skipped", "failed", "undone"], F("What became of it.")]
    reason: Annotated[str | None, F("An `EligibleReason` key (skipped only).")]
    message: Annotated[str | None, F("The words: a finished sentence for a skipped or failed track, a done one's note; "
                                     "null for one not run.")]
    path: Annotated[str | None, F("The file's path.")]
    rekordbox: Annotated[ItemResultRekordbox | None, F("What was written in rekordbox, or null.")]


@shape
class BatchEndRow(TypedDict):
    """One song a batch skipped, failed or did not reach, as a list of its end shows it."""
    track_id: Annotated[str, F("The song's key.", shown=False)]
    name: Annotated[str, F("The song's name, \"Artist – Title\"; its key for a song the records no longer have.")]
    folder: Annotated[str, F("The playlist folder its file is in, as `TrackRow.folder`.")]
    cover_url: Annotated[str | None, F("As `TrackRow.cover_url`.", shown=False)]
    tone: Annotated[MarkTone | None, F("The row's mark: `warn` for a skipped song, `problem` for a failed one; null for "
                                       "one the batch did not reach.")]
    text: Annotated[str | None, F("Why it did not go; null for one the batch did not reach.")]


@shape
class BatchEndList(TypedDict):
    """One list of a batch's end."""
    title_text: Annotated[str, F("Over its songs, with their number: \"2 not upgraded\", \"3 left\".")]
    rows: Annotated[list[BatchEndRow], F("Its songs, in the batch's order.")]


@shape
class BatchEnd(TypedDict):
    """How a batch ended, as a page says it: the number of songs done with `unit_text` and `done_text` behind it, one
    note for why it ended early, and the songs that need the person's eye."""
    done_text: Annotated[str | None, F("What became of the songs done, behind their number and `unit_text`: \"upgraded, "
                                       "your cues stayed\". Null when the number would add nothing: the batch holds no "
                                       "song, nothing was done in a run that ended early, or `note_text` counts "
                                       "already.")]
    unit_text: Annotated[str | None, F("What that number counts: \"tracks\", \"files\", \"new version\". Null with "
                                       "`done_text`.")]
    note_text: Annotated[str | None, F("Why it ended early: the job's own message. Null for a batch that went through.")]
    note_tone: Annotated[Literal["info", "warn"] | None, F("`info` when the person pressed Stop, `warn` for the rest; "
                                                           "null without a note.")]
    song_text: Annotated[str | None, F("Why the one song of a batch of one did not go, as its own card says it: its "
                                       "row's message, else `note_text`. Null when it went, and for a batch of "
                                       "several (or none).", shown=False)]
    lists: Annotated[list[BatchEndList], F("The songs skipped or failed, then the songs not reached; a list with no "
                                           "song is left out. A done song is only counted (`results` has each).")]
    resume: Annotated[Action | None, F("Goes on with this batch: exactly its songs not reached yet (`batch_resume`). "
                                       "Null when none is left, and for a list without a batch (New track, Discard), "
                                       "whose songs still wait in To-do.")]
    again: Annotated[Action | None, F("Sends the same request once more, when nothing of it was done and what was in "
                                      "the way is outside it (rekordbox open, another Discjockey at work, a crash). Null "
                                      "whenever `resume` is there, and for an end that would only repeat itself: the "
                                      "person's Stop, a refusal, a song changed meanwhile.")]


@shape
class AiffBatchResult(TypedDict):
    """The result of `upgrade` (Same track, New track, Discard), `upgrade_all`, `batch_resume` and, in stage D,
    `convert`, `rename` and `make_aiff`. New track and Discard lists have the same shape with `batch` null. A job carries
    it however it ends; one that fails before its batch began carries an empty one."""
    batch: Annotated[int | None, F("The batch's id, null for a New track or Discard list.", shown=False)]
    state: Annotated[Literal["running", "stopped", "done"], F("How the batch ended.")]
    stop_reason: Annotated[Literal["stop", "rekordbox_open", "busy", "crash"] | None,
                           F("Why it stopped, null when it did not.")]
    total: Annotated[int, F("How many tracks it holds.")]
    done: Annotated[int, F("How many were done.")]
    skipped: Annotated[int, F("How many were skipped.")]
    failed: Annotated[int, F("How many failed.")]
    results: Annotated[list[ItemResult], F("One row per track.")]
    backup: Annotated[str | None, F("The id of the copy of rekordbox's library made for it, or null.")]
    recovered: Annotated[list[tuple[str, bool]], F("What a recovery of an earlier crash put right, `[what, ok]` per "
                                                   "line.")]
    end: Annotated[BatchEnd, F("How it ended, as a page says it: also on a job that failed, before its batch began "
                               "included.", shown=False)]
    new_since_plan: NotRequired[Annotated[list[str], F("A run with a plan (`--plan`): the songs named that the plan "
                                                       "did not have, left out.", shown=False)]]


@shape
class UndoItem(TypedDict):
    """One track of an undo."""
    track: Annotated[str, F("The song's key.", shown=False)]
    state: Annotated[Literal["undone", "refused", "failed", "waiting"], F("What became of it.")]
    reason: Annotated[str | None, F("Why it was refused.")]
    message: Annotated[str, F("The words.")]


@shape
class UndoResult(TypedDict):
    """The result of `undo_upgrade` (and of `batch_undo`)."""
    batch: Annotated[int | None, F("The batch undone, null for single songs.", shown=False)]
    total: Annotated[int, F("How many tracks.")]
    undone: Annotated[int, F("How many were undone.")]
    refused: Annotated[int, F("How many were refused.")]
    failed: Annotated[int, F("How many failed.")]
    results: Annotated[list[UndoItem], F("One row per track.")]
    recovered: Annotated[list[tuple[str, bool]], F("What a recovery of an earlier crash put right, `[what, ok]` per "
                                                   "line.")]
    not_undone_text: Annotated[str | None, F("The line for the songs the undo refused or failed: the one song by name, "
                                             "several counted; null when every song went back, and when the undo ended "
                                             "early (rekordbox opened, Stop), where the job's message says it.",
                                             shown=False)]
    words: NotRequired[Annotated[str, F("What the undo says about the songs that went back (\"Conversion undone. Your "
                                        "old file is back.\"), also when it ended early; absent when none did.")]]


@shape
class CheckedResult(TypedDict):
    """The result of `rekordbox_checked`."""
    results: Annotated[list[Result], F("One report line per track checked.")]
    checked: Annotated[list[str], F("The keys of the checks cleared.", shown=False)]
    not_checked: Annotated[list[str], F("The keys that had no open check.", shown=False)]
    recovered: Annotated[list[tuple[str, bool]], F("What a recovery of an earlier crash put right, `[what, ok]` per "
                                                   "line.")]
    batch: NotRequired[Annotated[int, F("Only when `rekordbox_checked` was sent a `batch_id` (the command line's "
                                        "`--batch`); a batch whose tracks were all checked already is a finished "
                                        "job with nothing in it.", shown=False)]]
    newer: NotRequired[Annotated[dict[str, str | None], F(
        "Only with `batch`: the songs of the batch whose check a later batch took, each with that batch's id "
        "(`aiff:<n>`), or null when it is not an AIFF batch.", shown=False)]]


# --- the command line's reads (cli-first) ---

@shape
class FoundTrack(TypedDict):
    """One song `find_tracks` found."""
    track_id: Annotated[str, F("The song's key.", shown=False)]
    artist: Annotated[str, F("The artist.")]
    title: Annotated[str, F("The title.")]
    rel_path: Annotated[str | None, F("The file's path relative to the music folder; null without a file and for a "
                                      "file of an import folder.")]
    path: Annotated[str | None, F("The file's absolute path; null without a file.")]


@shape
class FindTracksAnswer(TypedDict):
    """The songs that match, in artist then title order. With no hit and playlists read long ago, `next` says to
    read them."""
    rows: Annotated[list[FoundTrack], F("The songs found.")]
    total: Annotated[int, F("How many.")]
    next: NotRequired[Annotated[list[FailNext], F("`sync read`, when there is no hit and the playlists were read before "
                                                  "their last change or more than a day ago.")]]


@shape
class SelectListingAnswer(TypedDict):
    """The songs a listing selects."""
    ids: Annotated[list[str], F("Every song the screen of the listing shows, each once, in the order shown.",
                                shown=False)]
    message: NotRequired[Annotated[str, F("A verb's \"all\" that selects none: the words the window says then.")]]


@shape
class UpgradePreviewRekordbox(TypedDict):
    """rekordbox's state for a batch preview."""
    state: Annotated[Literal["ready", "none", "unreadable"], F("rekordbox's cached state on this Mac.")]
    running: Annotated[bool, F("Whether rekordbox is open.")]
    needs_rekordbox_closed: Annotated[bool, F("A Same track that is not a swap must wait for rekordbox to be quit.")]


@shape
class UpgradePreviewItem(TypedDict):
    """One song of an upgrade preview (`batches.preview_row`)."""
    key: Annotated[str, F("The song's key.", shown=False)]
    action: Annotated[str, F("What the plan names: same_track or add_new.")]
    state: Annotated[Literal["planned", "skipped"], F("Whether it would run.")]
    reason: Annotated[str | None, F("Why not, an `EligibleReason` key.")]
    what_text: Annotated[str, F("The row's few words: \"Same track\" or \"New track\", or why it stays.")]
    file: Annotated[str | None, F("The current file's absolute path.")]
    new_file: Annotated[str | None, F("The file it would make, an absolute path; null when none.")]
    superseded: Annotated[str | None, F("Where the old file would go, an absolute path; null when none.")]


@shape
class DiscardPreviewItem(TypedDict):
    """One song of a Discard preview."""
    key: Annotated[str, F("The song's key.", shown=False)]
    action: Annotated[Literal["discard"], F("Always discard.")]
    state: Annotated[Literal["planned", "skipped"], F("Whether it would run.")]
    reason: Annotated[str | None, F("Why not (`no_upgrade`).")]
    file: Annotated[str | None, F("The current file (it stays), an absolute path.")]
    parked: Annotated[str | None, F("The parked better version that is deleted for good, an absolute path.")]


@shape
class UpgradePreviewSpace(TypedDict):
    """What the new files need on one drive."""
    drive: Annotated[str, F("The folder that decides the drive.")]
    needed: Annotated[int, F("Bytes needed.")]
    free: Annotated[int, F("Bytes free.")]
    enough: Annotated[bool, F("Whether it fits.")]


@shape
class UpgradePreviewAnswer(TypedDict):
    """What an upgrade would do, answered before it runs (the dry run of `upgrade apply`; Upgrade all). Discard's items
    are the current file that stays and the parked download that is deleted, and it has no `space`, `rekordbox`,
    `discard`, `ways` or `before_text`. Reads only."""
    mode: Annotated[Literal["same_track", "new_track", "discard"], F("The mode asked.")]
    total: Annotated[int, F("How many songs.")]
    planned: Annotated[int, F("How many would run.")]
    skipped: Annotated[int, F("How many would not.")]
    items: Annotated[list[UpgradePreviewItem | DiscardPreviewItem], F("One item per song.")]
    ids: Annotated[list[str], F("The songs a run of this mode would do, in the order asked (`planned` of them).",
                                shown=False)]
    rev: Annotated[str | None, F("That one song's rev when exactly one would run, else null: what `upgrade(…, expect)` "
                                 "takes.", shown=False)]
    discard: NotRequired[Annotated[Action, F("Delete the parked versions of the selection (not for Discard).")]]
    ways: NotRequired[Annotated[UpgradeWays, F("The \"In rekordbox\" card of the selection, the same for both ways "
                                               "(not for Discard).")]]
    before_text: NotRequired[Annotated[str | None, F("What Same track does for the selection and what stays; null when "
                                                     "nothing stays or none can be Same track (not for Discard).")]]
    space: NotRequired[Annotated[list[UpgradePreviewSpace], F("What the new files need per drive (not for Discard).")]]
    rekordbox: NotRequired[Annotated[UpgradePreviewRekordbox, F("rekordbox's state (not for Discard).")]]
    confirm: Annotated[Confirm | None, F("Discard's question over the planned songs; null for the two ways (they can "
                                         "be undone, so nothing is asked) and when none runs.")]


@shape
class UndoPreviewItem(TypedDict):
    """One song of an undo preview."""
    key: Annotated[str, F("The song's key.", shown=False)]
    action: Annotated[Literal["undo"], F("Always undo.")]
    state: Annotated[Literal["planned", "skipped"], F("Whether it would run.")]
    reason: Annotated[str | None, F("Why it can't be undone.")]
    message: Annotated[str | None, F("The reason's words.")]
    file: Annotated[str | None, F("The song's file, an absolute path.")]
    step: Annotated[str | None, F("The kind of file step an undo would put back (swap, add_new, convert, rename).")]


@shape
class UndoPreviewRekordbox(TypedDict):
    """rekordbox's state for an undo preview."""
    running: Annotated[bool, F("Whether rekordbox is open.")]
    needs_rekordbox_closed: Annotated[bool, F("A step that wrote rekordbox can only be undone with rekordbox quit.")]


@shape
class UndoPreviewFacts(TypedDict):
    """What an undo would do to each song: the part `undo_upgrade_preview` and `batch_undo_preview` share."""
    total: Annotated[int, F("How many songs.")]
    planned: Annotated[int, F("How many would be undone.")]
    skipped: Annotated[int, F("How many would not.")]
    items: Annotated[list[UndoPreviewItem], F("One item per song.")]
    rekordbox: Annotated[UndoPreviewRekordbox, F("rekordbox's state.")]


@shape
class UndoUpgradePreviewAnswer(UndoPreviewFacts):
    """What `undo_upgrade` of these songs would do, before it runs. Whether the files changed since is only known when
    the undo runs."""
    confirm: Annotated[Confirm | None, F("Undo's question over the planned songs; null when none can be undone.")]
    why_text: Annotated[str | None, F("Why none of the songs can be undone: the one reason they all share, else \"None "
                                      "of these can be undone.\"; null when one can.")]
    buttons: Annotated[CheckButtons, F("Done and Undo over the songs asked.")]


@shape
class AutoUpgradeResult(TypedDict):
    """One track of the sync's Auto-upgrade phase (`auto_upgrade.py`)."""
    track: Annotated[str, F("The song's key.", shown=False)]
    name: Annotated[str, F("The song's name.")]
    state: Annotated[Literal["done", "would", "waiting", "refused", "failed"],
                     F("What became of it; `would` only in a dry run.")]
    reason: Annotated[str | None, F("A waiting row's `rekordbox_open`, `busy` or `not_reached`, a refused row's "
                                    "`EligibleReason` key.")]
    message: Annotated[str | None, F("The words.")]
    how: Annotated[Literal["in_place", "new_aiff", "placed"] | None,
                   F("The way Same track goes, or `placed` for a placement (Download again put the parked better "
                     "version in for a song whose file is missing).")]
    action: NotRequired[Annotated[Literal["same_track", "place"], F("What the row does; absent in a report from before "
                                                                    "issue 43 (read it as `same_track`).")]]


@shape
class AutoUpgradeBlock(TypedDict):
    """A run's Auto-upgrade block (the report's `.json` key `auto_upgrade`). Placements are rows like the others and
    count in `done` / `waiting` / `refused`. With the switch off the block is there only when a placement is coming or
    was done."""
    batch: Annotated[int | None, F("The batch's id, null when no batch ran.", shown=False)]
    backup: Annotated[str | None, F("The copy of rekordbox's library made for it, or null.")]
    done: Annotated[int, F("How many were done.")]
    waiting: Annotated[int, F("How many wait (rekordbox open + busy + not reached).")]
    refused: Annotated[int, F("How many the phase refuses and To-do shows.")]
    failed: Annotated[int, F("How many failed.")]
    stopped: Annotated[bool, F("The run was stopped.")]
    dry_run: Annotated[bool, F("Nothing was written: this is the plan.")]
    results: Annotated[list[AutoUpgradeResult], F("One row per track.")]


@shape
class AutoUpgradePreviewAnswer(TypedDict):
    """What the sync's last phase would do now (`sync run --auto-upgrade-only --dry-run`)."""
    auto_upgrade: Annotated[AutoUpgradeBlock | None, F("The phase's block, null when Settings' switch is off and no "
                                                       "placement is coming.")]
    start_note: Annotated[str | None, F("The Sync page's before-start line for it; null when nothing is coming.")]


@shape
class RekordboxPreviewState(TypedDict):
    """What rekordbox's library is like for a preview."""
    state: Annotated[Literal["ready", "none", "unreadable"], F("The library's state.")]
    running: Annotated[bool, F("Whether rekordbox is open.")]
    problem: Annotated[Literal["unclean", "busy", "key", "db_version", "schema"] | None,
                       F("What is wrong with the library, or null.")]
    state_text: Annotated[str, F("`state` in words.")]
    problem_text: Annotated[str | None, F("`problem` in words.")]
    writing: NotRequired[Annotated[bool, F("True while a writer of any Discjockey process holds the lock: master.db "
                                           "was not opened and the timing is `unreadable`.")]]
    writing_text: NotRequired[Annotated[str, F("`writing` in words.")]]


@shape
class RekordboxPreviewTiming(TypedDict):
    """How the timing of the file against rekordbox came out."""
    result: Annotated[str, F("The outcome: no_rekordbox, not_in_rekordbox, format, no_cues, measured, not_analysed, "
                             "timing, unreadable or missing_file.")]
    offset_samples: Annotated[int | None, F("The measured offset in samples, null when not measured.", shown=False)]
    result_text: Annotated[str, F("`result` in words.")]


@shape
class RekordboxContentFile(TypedDict):
    """An analysis file rekordbox keeps for a track."""
    path: Annotated[str, F("Its path relative to rekordbox's share folder.", shown=False)]
    hash: Annotated[str | None, F("The hash rekordbox noted when it was made.", shown=False)]
    size: Annotated[int | None, F("The size rekordbox noted.", shown=False)]
    updated_at: Annotated[str | None, F("When its row was last changed.", shown=False)]


@shape
class RekordboxPreviewEntry(TypedDict):
    """One rekordbox track that holds the file."""
    id: Annotated[str, F("The rekordbox track's id.", shown=False)]
    cues: Annotated[int, F("How many cues the analysis holds.")]
    grid: Annotated[bool, F("The analysis holds a beat grid.")]
    pwv3: Annotated[bool, F("The analysis holds a waveform to measure.")]
    offset_ms: Annotated[float | None, F("The measured offset in milliseconds.", shown=False)]
    expected_ms: Annotated[float | None, F("The expected value it snapped to, in milliseconds.", shown=False)]
    score: Annotated[float | None, F("How well the match scored.", shown=False)]
    cloud: Annotated[bool, F("The track is in rekordbox's Cloud Library Sync.")]
    fields_kept: Annotated[list[str], F("The text fields that would stay as the user edited them.")]
    folder_path: Annotated[str, F("The path rekordbox has for the file.", shown=False)]
    content_file: Annotated[list[RekordboxContentFile], F("The analysis files rekordbox keeps for it.")]
    updated_at: Annotated[str | None, F("When the track row was last changed.", shown=False)]


@shape
class RekordboxPreviewEligible(TypedDict):
    """What each action would do for the file: the reason key (null when it can run) and its words."""
    same_track: Annotated[str | None, F("Why Same track can't run (an `EligibleReason` key), null when it can; "
                                        "`not_in_library` for a file the library does not know.")]
    same_track_text: Annotated[str, F("`same_track` in words (\"possible\" when it can run).")]
    convert: Annotated[str | None, F("The same for Convert to AIFF.")]
    convert_text: Annotated[str, F("`convert` in words.")]
    rename: Annotated[str | None, F("The same for Give it its clean name.")]
    rename_text: Annotated[str, F("`rename` in words.")]


@shape
class RekordboxPreviewAnswer(TypedDict):
    """What Same track, Convert and Rename would do for one file, and what rekordbox holds for it (read only: it
    decodes the file). The engine's own `ok` is part of it (it answers `ok` once: this is the same key)."""
    ok: Annotated[Literal[True], F("Always true.", shown=False)]
    track: Annotated[str | None, F("The song's key, null for a file the library does not know.", shown=False)]
    file: Annotated[str, F("The file's absolute path.")]
    codec: Annotated[str, F("The file's codec.")]
    sample_rate: Annotated[int | None, F("The sample rate in Hz.")]
    bits: Annotated[int | None, F("The bit depth.")]
    new_file: Annotated[str | None, F("The file the first action that can run would make, an absolute path; null when "
                                      "none can.")]
    superseded: Annotated[str | None, F("Where the old file would go, an absolute path; null when none.")]
    rekordbox: Annotated[RekordboxPreviewState, F("rekordbox's library.")]
    timing: Annotated[RekordboxPreviewTiming, F("How the file's timing against rekordbox came out.")]
    entries: Annotated[list[RekordboxPreviewEntry], F("The rekordbox tracks that hold the file.")]
    eligible: Annotated[RekordboxPreviewEligible, F("What each action would do.")]


ANSWERS: dict[str, str] = {
    "todo": "Todo", "track": "TrackAnswer", "missing_files_preview": "MissingPreview",
    "find_tracks": "FindTracksAnswer", "rekordbox_preview": "RekordboxPreviewAnswer",
    "upgrade_preview": "UpgradePreviewAnswer", "undo_upgrade_preview": "UndoUpgradePreviewAnswer",
    "auto_upgrade_preview": "AutoUpgradePreviewAnswer", "select_listing": "SelectListingAnswer",
    "hide": "SwitchResult", "add_bought_file": "OpResult", "use_candidate": "OpResult", "use_link": "OpResult",
    "reject_current": "OpResult", "rekordbox_checked": "CheckedResult", "never_download": "SwitchResult",
    "missing_files": "MissingResult", "upgrade": "AiffBatchResult", "upgrade_all": "AiffBatchResult",
    "undo_upgrade": "UndoResult",
}
RESULTS: dict[str, str] = {
    "hide": "SwitchResult", "unhide": "SwitchResult", "add_bought_file": "OpResult", "use_candidate": "OpResult",
    "use_link": "OpResult", "reject_current": "OpResult", "rekordbox_checked": "CheckedResult",
    "never_download": "SwitchResult", "missing_files": "MissingResult", "upgrade_batch": "AiffBatchResult",
    "upgrade_add_new": "AiffBatchResult", "upgrade_discard": "AiffBatchResult", "undo_upgrade": "UndoResult",
}
