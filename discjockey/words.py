"""The words the engine owns for the command line (issue 39, design §8.3): the steps only a person can do after a
change that rekordbox does not notice by itself. `check_steps` words the numbered steps of a check's card; the window still
builds its own copy from the same facts (`decisionModel.ts`) until its phase 6 parts read the engine's. A later group adds the words
of the other answers here.

The module also holds the window's banner words for another process's job (`JOB_TITLES`, `job_title`, `holder_text`,
`holder_where`, `UNNAMED_HOLDER`, `HOLDER_PLACES`, `HOLDER_WHERE`): `Jobs._holder_of` makes them, and they reach the
window as `ConsoleBusy.text` / `ConsoleBusy.where`, `JobStatus.console` and `Busy.data.holder`. Why a button is off
while a job runs (`holder_wait_text`, `own_job_wait_text`, `SIGN_IN_WAITS`) reaches it as `JobStatus.blocks`;
`holder_wait_text` is also the message of the call refused for another process's job (`jobs.console_text`).

`person_steps` turns one open rekordbox check into the steps of `HubApi.todo`'s `check.person_steps`, one for each
numbered step of its card (`check_steps`), and `batch_person_steps` does the same for a batch's card (`batch_steps`):
the step's `id` is the card's, its `say` the card's sentence with its note. The track's name is its key: `check done
<key>` is the next command (a batch: `check done --batch aiff:<n>`)."""
from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence
from datetime import date, datetime, timedelta
from pathlib import Path, PurePosixPath
from typing import NamedTuple
from urllib.parse import urlsplit

from . import convert, missing, ops, pacing, playlist_words, rbstep, rename, report, scanner
from .accounts import SERVICE_NAMES as SERVICE_TITLES  # where a panel or row names a source: the one list of names
from .hub.outcomes import LIBRARY_JOB, PLAN_OUTDATED, person_step
from .hub.shapes.common import ProblemAction, ProblemWords, TextPart
from .library import MUSIC_GONE_TITLE
from .models import CONTAINER_NAMES, SOURCE_NAMES
from .models import SERVICE_NAMES as PLAYLIST_NAMES  # the playlist services by name (a problem's `service`)
from .rekordbox import eligible
from .report import whole_ms


# --- shared formatters (the counts, days and times every page says the same way) ---

NO_VALUE = "—"  # stands for a value that isn't there


def minutes_estimate(minutes: int | None) -> tuple[str, str]:
    """A time estimate in one format, value and unit apart: below 2 h in minutes ("~75", "min"), then hours to the half
    hour ("~3.5", "h"); no number: (NO_VALUE, "")."""
    if minutes is None:
        return NO_VALUE, ""
    t = max(0, int(minutes + 0.5))
    if t < 120:
        return f"~{t}", "min"
    halves = int(t / 30 + 0.5)
    return (f"~{halves // 2}" if halves % 2 == 0 else f"~{halves / 2}"), "h"


def estimate_text(minutes: int | None) -> str:
    """`minutes_estimate` as one phrase: "~75 min", "~3.5 h", "—"."""
    return " ".join(part for part in minutes_estimate(minutes) if part)


def minutes_long(minutes: float) -> str:
    """A length of time that is known, to the minute, a half rounding up: "24 min", "1 h", "1 h 5 min" (hub-ui
    `minutesLong`, lib/format.ts); an estimate is `minutes_estimate`'s."""
    total = int(minutes + 0.5)
    if total < 60:
        return f"{total} min"
    hours, rest = divmod(total, 60)
    return f"{count(hours)} h {rest} min" if rest else f"{count(hours)} h"


def took_text(seconds: int | None) -> str | None:
    """How long a run took: "under a minute", else `minutes_long`; None when it isn't known, or the finish is before
    the start (a clock set back)."""
    if seconds is None or seconds < 0:
        return None
    return "under a minute" if seconds < 60 else minutes_long(seconds / 60)


def run_time(minutes: int, tracks: int) -> tuple[str, str]:
    """How long the `tracks` of a run take, value and unit apart as Sync's time card shows them: nothing runs "0" "min"
    (the card keeps its place), tracks without a download among them (no `minutes`: bought files) "1–2" "min", else
    `minutes_estimate`."""
    if not tracks:
        return "0", "min"
    if minutes <= 0:
        return "1–2", "min"
    return minutes_estimate(minutes)


def song_length(seconds: float) -> str:
    """A song's length as shown, "3:12", from an hour on "1:02:03" (hub-ui `duration`, lib/format.ts, which rounds a
    half up); `seconds` is not negative."""
    total = int(seconds + 0.5)
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


def count(n: int) -> str:
    """A count as people read it, with its thousands: "1,240" (the engine's counts are never negative)."""
    return f"{n:,}"


def files_count(n: int) -> str:
    """"1 file", "1,240 files"."""
    return "1 file" if n == 1 else f"{count(n)} files"


def songs_count(n: int) -> str:
    """"1 song", "1,240 songs"."""
    return "1 song" if n == 1 else f"{count(n)} songs"


def tracks_count(n: int) -> str:
    """"1 track", "1,240 tracks"."""
    return "1 track" if n == 1 else f"{count(n)} tracks"


def days_count(n: int) -> str:
    """"1 day", "3 days"."""
    return plural(n, "1 day", "{n} days")


def downloads_count(n: int) -> str:
    """"1 download", "37 downloads"."""
    return plural(n, "1 download", "{n} downloads")


def _local(iso: str) -> datetime:
    """A stored time as the local wall clock: a time without an offset is already local (what the engine writes), one
    with an offset is converted. The window's `new Date(iso)` reads it the same way."""
    t = datetime.fromisoformat(iso)
    return t.astimezone().replace(tzinfo=None) if t.tzinfo else t


def day_month(iso: str, today: str) -> str:
    """The day of an ISO date or time in few words ("18 Oct"; the year only for another year than `today`'s). A no-break
    space joins day and month, so a line never splits a date between them."""
    day = date.fromisoformat(iso) if len(iso) == 10 else _local(iso).date()
    return short_day(day, date.fromisoformat(today)).replace(" ", "\u00a0", 1)


def clock(iso: str) -> str:
    """The local clock of a stored time: "21:47"."""
    return _local(iso).strftime("%H:%M")


# a file that cannot be decoded (`rekordbox preview`, `track spectrum`): the file's name, then the tool's reason
COULDNT_READ = "Discjockey couldn't read {file}: {why}"

REKORDBOX_STATE = {"ready": "rekordbox's library can be read", "none": "no rekordbox library on this Mac",
                   "unreadable": "rekordbox's library can't be read"}
REKORDBOX_PROBLEM = {
    "unclean": eligible.REASONS["unclean"].text,
    "busy": "rekordbox is open and its library is busy right now",
    "key": "Discjockey can't unlock rekordbox's library",
    "db_version": "rekordbox's library is a version Discjockey doesn't know",
    "schema": "rekordbox's library is laid out differently than Discjockey expects",
}

# a dry run answers on the last scan; this is what it says when a folder has changed since (design §7.1). The plan's words
# for a dry run that stores a plan, the answer's for one that stores none (`NO_PLAN_COMMANDS`, a what-if)
SCAN_OLDER = "Library/ or a watched folder changed after the last scan, so this plan is on the files as that scan saw them."
SCAN_OLDER_ANSWER = "Library/ or a watched folder changed after the last scan, so this answer is on the files as that scan saw them."

# a collection (`--in`) that is not there (`HubApi.resolve("collection", ...)`; the words the console's `convert --in` had)
# One line for each noun of the command line, for the short `help` list (tests/test_cli_housekeeping.py: a noun with no
# words cannot ship)
NOUN_WORDS = {
    "aiff": "Make files AIFF and give them clean names.",
    "batch": "The batches Discjockey made: list, show, carry on or undo one.",
    "check": "The checks to do in rekordbox after a file changed.",
    "folder": "The folders Discjockey watches for your own files, and which of their folders the sidebar shows.",
    "library": "Your library: list it, its collections, your favourites, what is in Superseded/, read it again, read file facts.",
    "missing": "Songs whose file is missing: list them, download again or let one go with Don't want it.",
    "rekordbox": "rekordbox's library: its state, whether it matches your files, what a change would do, its backups.",
    "report": "The reports of past syncs: list them, show one.",
    "settings": "What Settings holds, and changing it.",
    "status": "What the Dashboard shows, the running jobs, and whether you're ready for a gig.",
    "sync": "The sync: read your playlists, see the plan, run it.",
    "todo": "Your to-do list.",
    "track": "One song: find it, show it, its spectrum, hide it, never download it, undo its last step.",
    "version": "Another version of a song: search the sources, hear 30 seconds, use one or a link, add a file you bought, or turn down the one you have.",
    "upgrade": "Better versions waiting: list, put in, throw away.",
    "job": "Long runs: list, show, follow, wait for, stop.",
    "tidy": "Move files into the folders the playlist order puts them in.",
    "import": "Read in the new files of the folders Discjockey watches.",
    "limits": "The daily download limits: what is used, what another limit would do.",
    "playlist": "Your playlists: list them, check a link, and add, remove, rename, move or switch one on or off.",
    "login": "The download logins: their state, the browsers that hold one.",
    "tools": "The programs Discjockey needs: are they there, get the newest yt-dlp, or go back to the one before.",
    "setup": "Setup: what it still needs, whether a folder can be your music folder.",
    "app": "This app: open its window, its version, whether a newer one is out, and the short name `discjockey` for the Terminal.",
    "open": "Show a song, a folder or a report in the Finder, or open a web page.",
    "history": "What changed, newest first, and how to undo it.",
    "doctor": "Everything that is wrong, and what to do about it.",
    "question": "The import's questions: is a file of yours a song of your playlists? List them, answer one.",
    "duplicate": "Files of yours that are the same song: list the groups, keep one file or all of them.",
}

NO_PLAYLIST = "No playlist called “{name}”."
NO_SONG = "Your library has no song {key}. `track find <words>` finds a song's id."
NO_REPORT_YET = "There is no run report yet."
NO_BUY_LIST = "There is no buy list yet: Discjockey writes it when a sync finds songs it can only get lossy."
NO_PLACE = "unlisted is no single folder: say all, playlist:<name>, folder:<path> or a path."
NO_REPORT = "There is no report {stamp}. `report show last` shows the newest; a sync prints the id of its report."
NO_FOLDER = "No folder at {path}."
NOT_WATCHED = "{path} is not one of the watched folders."
LIBRARY_NOT_REMOVABLE = "{path} is your Library: it is always watched and cannot be removed."
BAD_FOLDER = "A folder is its path, or folder:<path>."
BAD_COLLECTION = "A collection is all, unlisted, playlist:<name> or folder:<path>."
UPDATE_NO_ANSWER_DEV = "No answer: this is a developer's version."  # `app info --check` that asked nobody
UPDATE_NO_ANSWER_OFFLINE = "No answer: GitHub could not be reached."  # `app info --check` that asked and got nothing
BAD_SINCE = ("--since takes today, yesterday, a number of days or hours (3d, 12h) or a date or time (2026-11-20, "
             "2026-11-20T18:00), not {text}.")

# the playlist writes (`playlist add` ... `playlist edit`, issue 39 V4.2b): the words of their flags that are resolved
LOCAL_PATH_MISSING = "Say which file, as a path."
BAD_PLAYLIST_VERSION = ("--if-version takes the version that `playlist list` or a dry run shows: 64 letters and "
                        "digits.")
BAD_FILES_CHOICE = "--files is move or leave, not {text}."
BAD_FOLDER_RENAME = "--rename takes OLD=NEW: the folder's name now, =, and its new name."
NO_FILE_ID = "No song in your library has the file {file}."
NO_TRACK_FILE = "Your library has no track with the file {path}."
SONG_NO_FILE = "{key} has no file in your library, so there is nothing to move."
NEVER_BACK_WHY = "takes this back"  # the command line's next after `track never`
# the four switches (`track hide|unhide|never|download`; issue 39 V4.6): what each song's row and the one line say
SWITCH_DONE = {"hide": "Hidden from the to-do list.", "unhide": "Back on the to-do list.",
               "never": "Left out of every sync: it is never downloaded.", "download": "The sync can download it again."}
SWITCH_ALREADY = {"hide": "Hidden already: nothing to change.", "unhide": "On the to-do list already: nothing to change.",
                  "never": "Set to never download already: nothing to change.",
                  "download": "Not set to never download: nothing to change."}
SWITCH_COUNT = {"hide": ("1 song is hidden from the to-do list.", "{n} songs are hidden from the to-do list."),
                "unhide": ("1 song is back on the to-do list.", "{n} songs are back on the to-do list."),
                "never": (f"1 song is left out of every sync: {missing.NEVER_BACK.format(one='it')}",
                          "{n} songs are left out of every sync: " + missing.NEVER_BACK.format(one="one")),
                "download": ("1 song can download again.", "{n} songs can download again.")}
SWITCH_SKIPPED = ("1 song is skipped.", "{n} songs are skipped.")
SWITCH_GONE = "This song is not in your library any more."
NONE_IN_LIBRARY = "None of these songs is in your library any more."
NOT_IN_PLAN = "This track is not in the sync plan any more."
NONE_IN_PLAN = "None of these songs is in the sync plan any more."
NO_PLAN_SONG = ("Neither your library nor the sync plan has a song {key}. `sync plan` lists the songs a sync would "
                "download.")
IF_REV_ONE = "--if-rev takes one song."
# `version add-file` and `version reject` (issue 39 V4.6a): their dry runs' lines and what each says when it is done
ADD_FILE_DRY = "Your file would be copied to {to}. The file you gave stays as it is."
ADD_FILE_DRY_AIFF = "Your file would be made AIFF at {to}. The file you gave stays as it is."
ADD_FILE_DRY_LOSSY = ("Your MP3 would be made AIFF at {to}. An MP3 is not lossless, so it goes with the song's not "
                      "lossless files.")
ADD_FILE_DRY_CURRENT = "Your current file, {current}, would move to Superseded/."
ADD_FILE_DRY_CHECK = ("If Discjockey finds your file is not lossless (an MP3 never is), it goes with the song's not "
                      "lossless files instead.")
BOUGHT_ADDED = "Your file is this song's now: {path}. The file you gave stays where it was."
REJECT_DRY = "The current file would move to {to}, and the next sync searches for another version."
REJECTED = "The current file is in {path} now. The next sync searches for another version."
# `version search`, `version preview` and `version use` (issue 39 V4.6b)
VERSION_FORM = "Say a version by the id version search lists for it: cand:SOURCE:ID, where SOURCE is qobuz, youtube_music, soundcloud or youtube."
VERSION_UNKNOWN = "{id} is not a version a search found. Run version search for the song and use an id it lists, or give the link with --link."
VERSION_PROTECTED = "{id} is protected, so Discjockey never offers it. Run version search for the song and use another version."
VERSION_SEARCH_WHY = "lists the versions Discjockey can use for this song"
NO_VERSION_GIVEN = "Say a version from version search, or a link."
USE_DRY = "Discjockey would download {what} from {source}, and use it only if its length is within 3 seconds of the song's."
USE_DRY_LINK = "the version at this link"
USE_DRY_CURRENT = "Your current file, {current}, would then move to {to}."
USE_DRY_QOBUZ = "It counts toward today's Qobuz downloads."
USE_DRY_ACCOUNT = "If your {account} login offers its better stream, the download goes through it and counts toward its downloads today."
DRY_PARKED = "The better version waiting for this song in Upgrades ready, {parked}, would be deleted: it belongs to the file that goes."
USED = "The version you chose is this song's file now: {path}."
# the import's two groups (`question answer`, `duplicate keep`; issue 39 V4.5)
QUESTION_GONE = "This question isn't open any more: it was answered, or a file changed. Nothing was done."
SAME_ANSWERED = {True: "Linked: your file is this playlist song now, so it isn't downloaded.",
                 False: "Kept apart: the next sync downloads the playlist song."}
BAD_SAME_ANSWER = "Say yes (it is the same song) or no (keep them apart), not {text}."
GROUP_CHANGED = ("This group of files isn't the same any more: a file went or moved, or the group was answered. "
                 "Nothing was done.")
NOT_IN_GROUP = "{file} is not a file of {group}."
KEPT_ALL = "Kept every file. This group isn't asked about again."
KEEP_DRY_ONE = "1 file would go to Superseded/."
KEEP_DRY = "{n} files would go to Superseded/."
KEEP_NO_UNDO = "Nothing is deleted, and Discjockey can't undo it: move a file back in the Finder to use it again."
KEEP_ALL_DRY = "Every file stays where it is. This group isn't asked about again."
# a plan made by another command (`HubApi._load_plan`)
PLAN_OTHER_COMMAND = "That plan was made by {other}, not by {command}. Make this command's plan with its --dry-run."
PLAN_UNNAMED_COMMAND = "another command"
PLAN_COMMAND_WHY = "makes this command's plan"
# `tidy run`: its ways (`HubApi.tidy_way`), the dry run's and the result's lines
TIDY_SAY_WHICH = ("Say which files to move: their ids or paths, --all for the ones a tidy-up moves for sure, or --plan "
                  "with the plan of a dry run.")
TIDY_ONE_WAY = "Say the files or --all, not both."
TIDY_PLAN_CHOSE = ("A plan already says which files: leave out --all and --with-yours, or name some of its files to "
                   "move only those.")
TIDY_YOURS_NEEDS_ALL = ("--with-yours goes with --all, where it adds the files you put where they are. Files you name "
                        "move whoever put them there.")
TIDY_NOT_LISTED = ("{file} is not out of place, so a tidy-up has nothing to move: tidy run --dry-run lists the files it "
                   "would move.")
UNDONE_ALREADY = "These moves were undone already, by moves:{id}. Nothing is left to put back."
TIDY_NOTHING = "Nothing was moved: every file a tidy-up would move is in place already."
TIDY_ALL_WHY = "the files a tidy-up moves for sure, as a plan you can run"
TIDY_YOURS_WHY = "the files you put where they are too"
TIDY_UNDO_WHY = "what undoing this tidy-up would put back"
TIDY_NEW_WHY = "the files out of place now, the new ones too"
# the dry run's line that makes the change (`HubApi._apply_next`)
APPLY_WHY = "makes this change, if playlists.txt is still as this preview read it"
APPLY_MOVE_WHY = "makes this change and moves the files to where it puts them"
APPLY_LEAVE_WHY = "makes this change and leaves the files where they are"

# file facts (`library facts`, and the dry runs that read a few in memory: design §5.3, §7.1)
FACTS_MISSING = ("{n} files have not been read yet, which is more than can be read at once ({most} at most). "
                 "Read them once first, then try again.")
FACTS_READ = "Read the facts of {n} file{s}."
FACTS_NONE = "Nothing to read: Discjockey knows the facts of every file already."
FACTS_WOULD = "{n} file{s} would be read."
FACTS_UNREADABLE = "{n} file{s} could not be read and {stay} without facts."

# `rekordbox restore` (design §7.4): why a restore was refused (`RestoreRefused.reason`), what it says when done, and what
# it says of the tracks that now point at files Discjockey moved
RESTORE_REFUSED = {
    "no_rekordbox": "There is no rekordbox library on this Mac, so nothing was changed.",
    "not_found": "There is no backup with that name; `rekordbox backups` lists them. Nothing was changed.",
    "damaged": "This backup is damaged (its copy of rekordbox's library is not the one its notes name), so nothing "
               "was changed.",
    "other_library": "This backup was made from another rekordbox library than this Mac's, so nothing was changed.",
    "rekordbox_open": convert.REKORDBOX_OPEN,
    "unclean": rbstep.REFUSED["unclean"],
    "changed": "rekordbox's library changed while it was being saved, so nothing was changed. Try again.",
}
RESTORED = "Restored rekordbox's library from {backup}. Your library as it was is saved as {saved}."
MISSING_AFTER = ("{n} of your rekordbox tracks now point at files that Discjockey has since moved to Superseded/. "
                 "Undo those batches first (`batch undo`), or Relocate them in rekordbox.")
WOULD_MISSING = ("{n} of your rekordbox tracks would point at files that Discjockey has since moved to Superseded/. "
                 "Undo those batches first (`batch undo`), or Relocate them in rekordbox.")

# Auto-upgrade, the sync's last phase (`sync run --auto-upgrade-only`; plan stage C §3). `before_start_line` is the Sync page's
# line before a start while rekordbox is open, `AUTO_PLAN_LINE` the one it shows while rekordbox is closed (both are
# built by the window itself in `planModel.ts` today; phase 6 takes that copy away), `waiting_line` what the phase says
# when it meets rekordbox open at the end of a sync, `AUTO_UPGRADE_OFF` what the phase alone says with the switch off.
AUTO_UPGRADE_OFF = "Auto-upgrade is off, so nothing was moved."
AUTO_UPGRADE_NOTHING = "No upgrade was waiting, so nothing was moved."

# `sync run` (`HubApi.start_sync`): what it refuses before a job starts.
SYNC_IDS_NEED_PLAN = "Action ids belong to a plan: say --plan with the plan_id of the sync plan that showed them."
SYNC_IDS_OR_HOW_MANY = "Say the actions or how many, not both."
SYNC_NEEDS_READ = "Your playlists have not been read yet, so there is no plan to run."
BAD_HOW_MANY = "--how-many takes 5, 10, 25, 50, fits, all or a number."
SYNC_READING = "A sync is running; it reads your playlists itself."


# What the openers say (`Opened.text`: `show_in_finder`, `reveal`, `open_report`, `open_licenses`, `open_external`,
# `open_privacy_settings`; the command line's `open ...`).
OPENED = "Opened {target}."
NOT_OPENED = "Would open {target}; nothing was opened."  # with `--print`


# `history` (design §5.3, §7.4): the text of each entry, and for each one the command that undoes it or the words that say
# why nothing does. `HISTORY_RUN` is by the run's kind; an AIFF batch says what it did (`HISTORY_AIFF`, by the batch's
# `what`), or "Upgraded during your sync" when the sync's last phase made it; a move batch says its title and what moved.
BATCH_MADE_AIFF = "Made AIFF"  # the sub of the To-do item of a Convert batch's checks (plan stage D §3), and a history entry's
AUTO_BATCH_DETAIL = "Upgraded during your sync"  # the sub of the To-do item of an Auto-upgrade batch's checks, and a history entry's
BATCH_CLEAN_NAME = "Clean name"  # the sub of a batch that only gave clean names, in the To-do list and in `history`
BATCH_PLACED = "Better versions put in during your sync"  # ... of a batch of placements only (issue 43), in both
HISTORY_RUN = {report.SYNC: "Sync: {did}",  # `history_run_text`, by the report's kind
               report.AUTO_UPGRADE_ONLY: "Auto-upgrade alone: {did}"}
HISTORY_RUN_NOTHING = "nothing to do"  # an Auto-upgrade alone without a line
HISTORY_AIFF = {"upgrade": "Better versions put in", "convert": BATCH_MADE_AIFF,
                "mixed": "Better versions put in and made AIFF"}
HISTORY_AIFF_DONE = "{what} · {done} of {total} done"
# a logged step, by the operation's name in operations.jsonl; a name that is not here says itself
OPERATION_WORDS = {
    "upgrade_same_track": "better version put in",
    "upgrade_add_new": "better version added as a new track",
    "upgrade_place": "parked version put in for its missing file",
    "upgrade_discard": "better version thrown away",
    "aiff_convert": "made AIFF",
    "aiff_rename": "given its clean name",
    "undo_upgrade": "upgrade undone",
    "undo_convert": "AIFF undone",
    "undo_rename": "clean name undone",
    "rekordbox_checked": "checked in rekordbox",
    "move_to_superseded": "other files moved to Superseded/",
    "never download": "set to never download",
    "download allowed": "allowed to download again",
    "download again": "to be downloaded again (its file was missing)",
    "don't want": "forgotten (not wanted any more)",
    "moved to the Trash": "file moved to the Trash, song forgotten",
    "hide": "hidden",
    "unhide": "shown again",
    "add_bought_file": "bought file added",
    "use_candidate": "another version downloaded",
    "use_link": "downloaded from a link",
    "reject_current": "its version turned down",
    "playlist_add": "playlist added",
    "playlist_remove": "playlist removed",
    "playlist_rename": "playlist renamed",
    "playlist_move": "playlist moved",
    "playlist_enable": "playlist switched on",
    "playlist_disable": "playlist switched off",
    "playlist_edit": "playlists replaced from a file",
    "playlist_saved": "playlists saved in the window",
    "liked_music_add": "Liked music added",
    "setting_auto_upgrade": "auto-upgrade switched",
    "setting_read_liked_music": "Liked music reading switched",
    "setting_limit": "daily limit changed",
    "sync_scope_off": "left out of the sync",
    "sync_scope_on": "taken back into the sync",
}
UNDO_NOT_YET = "Undoing this comes in a later version ({command})."
RUN_CANT = "A sync's downloads stay: Discjockey never deletes music."
RUN_CANT_AUTO = "Its upgrades are listed as a batch: undo that one."  # an Auto-upgrade-only run
STILL_RUNNING = "Still running."
WAS_UNDO = "This was an undo."
UNDONE = "Undone already."
UNDONE_BY = "Undone by {id}."
NOTHING_DONE = "Nothing was changed, so there is nothing to undo."
LATER_STEP = "A later step of this song comes first: undo that one."
NOTHING_LEFT = "Nothing left to undo: those files moved again since."
CANT_UNDO_NOW = "This step can't be undone any more: the files changed since."
SONG_GONE = "This song is no longer in your library."
DISCARD_CANT = "Thrown-away versions are not offered again."
CHECKED_CANT = "Marked as checked in rekordbox: nothing to undo."
SUPERSEDED_CANT = "The other files are in Superseded/; move one back in the Finder to use it again."
DOWNLOAD_CANT = "A download is not undone: Discjockey never deletes music."
DONT_WANT_CANT = ("A song you don't want comes back when its file is added again; a playlist song also needs Download "
                  "for it under Never download on the Sync page.")
TRASH_CANT = ("In Finder's Trash, choose Put Back to return the file; Discjockey then adds it as a song of your own, "
              "and a playlist song stays on Never download until you take it off.")
NEW_VERSION_CANT = "A new version stays: Discjockey never deletes music."
UNKNOWN_CANT = "Discjockey can't undo this step."
# a group of changes (`ops.log_change`), by its name: why an undo older than the group's newest open change (one no undo
# has reversed), or than a change made to its file since, is not offered
LATER_CHANGE = {"playlists": "A later change to your playlists comes first: undo that one.",
                "settings": "A later change to your settings comes first: undo that one."}
# (a settings line has no version, so no `CHANGED_SINCE`: nothing can have changed "since" for it)
CHANGED_SINCE = {"playlists": "playlists.txt was changed again since, by hand or by undoing a folder rename, so this "
                              "undo is no longer offered."}


def plural(n: int, one: str, many: str) -> str:
    """`one` when `n` is 1, else `many` with its `{n}` filled: the one helper for the count texts ("1 file moved", "3 files
    moved")."""
    return one if n == 1 else many.format(n=n)


# the Sync plan's kinds (`PlanKind`): each one's name, what it means (the strip's tooltip) and why a row of it is in the
# plan (the row's tooltip and its why column)
PLAN_KIND_WORDS = {
    "new": ("New downloads", "Songs in your playlists with no file yet", "not downloaded yet"),
    "redownload": (report.DOWNLOAD_AGAIN, "Songs you asked to download again because their file is missing: downloaded "
                                          "at this sync", report.DOWNLOAD_AGAIN_WHY),
    "retry": ("Not found last time", "Not found last time: looked for again once a week", "not found last time"),
    "weekly": ("Lossy files", "Files that aren't lossless: checked once a week for a lossless copy", "weekly check"),
    "bought": ("Bought files", "Files you bought, put in their playlists: nothing to download", "bought file"),
}


def plan_kind_words(key: str) -> tuple[str, str, str]:
    """(label, tip, why) of one kind of the Sync plan (`SyncKind`)."""
    return PLAN_KIND_WORDS[key]


def plan_scope_text(tracks: int, playlists: int, folders: int, all_off: bool) -> str:
    """The line under the number of tracks the sync would take: where they are (`playlists` and `folders`: the plan's
    sections that hold them), or that the switches leave nothing. `all_off`: every playlist and folder with rows in the
    plan is switched off (not the weekly checks)."""
    if all_off:
        return "every playlist and folder switched off"
    if not tracks:
        return "everything switched off"
    lists = playlists_count(playlists)
    crates = plural(folders, "1 folder", "{n:,} folders")
    where = f"{lists} and {crates}" if playlists and folders else crates if folders else lists
    return f"to sync in {where}"


def left_out_text(left_out: int, taken: int) -> str | None:
    """The head of the note on what the switches leave out of a plan (`left_out` rows; `taken`: the rows the sync still
    takes): "4 more tracks left out", without "more" when no row stands above it. None: nothing is left out."""
    if not left_out:
        return None
    if not taken:
        return f"{tracks_count(left_out)} left out"
    return plural(left_out, "1 more track left out", "{n:,} more tracks left out")


def left_out_where(playlists: bool, folders: bool, kinds: bool) -> str | None:
    """Which switches leave those out, where the Sync page has them: playlists and folders on its left, the weekly checks
    on its right. None: none of the three does."""
    if not (playlists or folders or kinds):
        return None
    if not (playlists or folders):
        return "Weekly checks you switched off on the right."
    what = "Playlists and folders" if playlists and folders else "Folders" if folders else "Playlists"
    if kinds:
        return f"{what} switched off on the left and weekly checks switched off on the right."
    return f"{what} you switched off on the left."


def limits_line(limit: int | None, fits: bool) -> str | None:
    """The line under the day bar before a start: what the ✦ of a "how many" choice means while one has it (`fits`), and
    the daily limit while there is one (`limit`; None: no limit). None: neither."""
    parts = ["✦ fits today"] if fits else []
    if limit is not None:
        parts.append(f"{limit:,} a day")
    return " · ".join(parts) or None


# what each closed list of a plan says after its number of tracks, for one and for more
_FOLD_WORDS = {
    "never": ("your choice, the sync skips it", "your choice, the sync skips them"),
    "dropped": ("nothing is deleted", "nothing is deleted"),  # some never had a file
    "ambiguous": ("the sync leaves it alone", "the sync leaves them alone"),
}


def plan_fold(fold: str, n: int) -> str | None:
    """The summary of one of a plan's closed lists (`fold`: never, dropped, ambiguous, notes); None while it is empty."""
    if not n:
        return None
    if fold == "notes":
        return plural(n, "1 note", "{n:,} notes")
    return f"{tracks_count(n)} · {plural(n, *_FOLD_WORDS[fold])}"


def up_to_date_line(playlists: int, tracks: int) -> str:
    """Under "Up to date": what the read holds."""
    return f"{playlists_count(playlists)} · {tracks_count(tracks)}"


def next_sync_line(run_tracks: int, time_value: str, time_unit: str, limit_reached: bool, blocked: str | None,
                   up_to_date: str | None) -> str:
    """`status`' one line for the next sync that starts by itself: why it has nothing to run (`blocked`), "Up to date ·
    5 playlists · 49 tracks", or what runs and how long, "12 tracks · ~15 min"; with today's limit used up it says that
    the waiting downloads start tomorrow."""
    if up_to_date:
        return f"Up to date · {up_to_date}"
    if blocked:
        return blocked
    line = f"{tracks_count(run_tracks)} · {time_value} {time_unit}"
    return f"{line} · downloads start tomorrow" if limit_reached else line


def upgrades_ready(n: int) -> str | None:
    """"3 upgrades ready": the better versions that wait; None with none."""
    return plural(n, "1 upgrade ready", "{n:,} upgrades ready") if n else None


def waiting_answers_text(n: int) -> str | None:
    """Beside the Sync plan: the songs held back until the user answers "Is this the same song?"; None with none."""
    if n <= 0:
        return None
    return plural(n, "1 song waits for your answer on the To-do page.",
                  "{n:,} songs wait for your answer on the To-do page.")


def deferred_checks_text(n: int) -> str | None:
    """Beside the Sync plan: the first upgrade checks of imported music that the per-run cap left for later; None with
    none."""
    if n <= 0:
        return None
    allowance = "so today's Qobuz allowance isn't used up."
    return plural(n, f"1 first upgrade check of your imported music waits for later runs, {allowance}",
                  f"{{n:,}} first upgrade checks of your imported music wait for later runs, {allowance}")


def how_many_chip(key: str, label: str, downloads: int) -> str:
    """A "how many" choice's words on its chip: what fits today is its number of downloads marked ✦, every other choice
    says its `label`."""
    return f"{downloads:,} ✦" if key == "fits" else label


# what the ticked songs of a plan mean before a start (`SyncOutlook`)
NOTHING_TICKED = "Nothing ticked"


def service_use(row: Mapping) -> tuple[str, str]:
    """(the sentence, the number column) of what a run uses of one account today; `row`: one of `views.split`'s. `uses`
    None: a backup behind Qobuz, which takes only the songs Qobuz doesn't have, so what is left is said."""
    name, uses, left = row["name"], row["uses"], row["left"]
    if uses is None:
        return f"{name}: {left:,} left today · for tracks Qobuz doesn't have", f"{left:,} left"
    today = " today" if row["service"] == "qobuz" else ""
    about, mark = ("about ", "~") if row["about"] else ("", "")
    return f"{name}{today}: uses {about}{uses:,} of {left:,} left", f"{mark}{uses:,} of {left:,}"


def section_ticks(ticked: int, total: int, waiting: int) -> str:
    """A section head's count: the ticked rows of those the sync would take, and how many of the ticked ones wait for
    the next sync."""
    wait = f" · {waiting:,} next sync" if waiting else ""
    return f"{ticked:,} of {total:,} ticked{wait}"


def start_blocked_text(in_scope: int, ticked: int, run_tracks: int) -> str | None:
    """Why Start has nothing to run, the first that holds: the switches leave no row (`in_scope`), none of those is
    `ticked`, or every ticked one waits for the next sync (`run_tracks` 0). None while something runs."""
    if not in_scope:
        return "Everything is switched off"
    if not ticked:
        return NOTHING_TICKED
    return None if run_tracks else "Nothing to run today · downloads start tomorrow"


# the day bar (`DayBar`): what a run takes of the daily download limit, and why a bar is empty
NO_DAILY_LIMIT = "No daily limit"


def day_segment(part: str, count: int, days: int | None, whole_day: bool) -> str:
    """The words of one part of the day bar. `part`: "used" (by earlier runs today), "today" (this run's share; "This
    sync" on a `whole_day` bar, where "Today" beside "Used" would read as used today), "later" (the days after: `days`
    of them, None where no limit gives a number) or "free" (still left today)."""
    n = f"{count:,}"
    if part == "used":
        return f"Used {n}"
    if part == "today":
        return f"{'This sync' if whole_day else 'Today'} {n}"
    if part == "free":
        return f"{n} left"
    if days is None:
        return f"Later {n}"
    return f"Tomorrow {n}" if days <= 1 else f"Later {n} · ~{days:,} days"


def day_bar_empty(in_scope: int, ticked: int) -> str:
    """Why the day bar is empty, the first that holds: the switches leave no row (`in_scope`), none of those is `ticked`,
    or nothing ticked is a download."""
    if not in_scope:
        return "Everything switched off"
    return "No downloads" if ticked else NOTHING_TICKED


def outlook_waiting(waiting: int) -> str:
    """Under the day bar: the ticked downloads over today's limit."""
    return plural(waiting, "1 ticked waits for the next sync", "{n:,} ticked wait for the next sync")


def start_label(run_tracks: int) -> str:
    """Start's words: what runs today, "Start sync" alone when nothing does."""
    return f"Start sync · {tracks_count(run_tracks)}" if run_tracks else "Start sync"


def before_start_line(n: int) -> str:
    """Plan stage C §3's Sync before-start Hint: said before a sync starts (the Sync page). The
    check happens when the phase begins, at the end of the sync, so rekordbox may still be quit until then. The phase
    itself, which meets rekordbox open at that moment, says `waiting_line` instead."""
    return (f"rekordbox is open: quit it before the sync ends, so the sync can put {n} "
            f"upgrade{'s' if n != 1 else ''} in place.")


def auto_plan_line(n: int) -> str:
    """The Sync page's one-line Hint under Start while rekordbox is closed: what the sync will do at its end."""
    return f"{n} {'upgrade goes' if n == 1 else 'upgrades go'} in at the end; cues stay."


def waiting_line(n: int) -> str:
    """What the phase says when it meets rekordbox open at the end of a sync (the same words as the summary line's
    clause for n = 0): nothing was upgraded, `n` upgrades wait."""
    return f"{count(n)} upgrade{' waits' if n == 1 else 's wait'} for rekordbox to be closed."


def upgrading_line(n: int) -> str:
    """What the phase says as it starts its upgrades (`placing_line`'s sibling)."""
    return f"Upgrading {count(n)} track{'s' if n != 1 else ''} at the end of the sync..."


def place_plan_line(n: int, waits: bool = False, name: str | None = None) -> str:
    """The Sync page's before-start clause for the placements (issue 43, D9, plan §5.4): songs the user asked to download
    again whose file is missing and whose better version is parked get it at the end of the sync, with the Auto-upgrade
    switch off too. `waits`: rekordbox is open, so they go in once it is closed. `name`: the one song's "Artist – Title"
    when n is 1 (the clause names it; with several it keeps the count)."""
    if n == 1 and name:
        songs = f"{name} gets its better version"
    else:
        songs = "1 missing song gets its better version" if n == 1 else f"{count(n)} missing songs get their better version"
    return f"{songs} at the end of the sync{', once rekordbox is closed' if waits else ''}."


# a duplicate group's words: what keeps one of its files and what keeps them all
_FOLDER_IN_KEEP = 16  # a longer folder name makes "Keep the one in …" too wide for the panel's button


def file_format(path: str) -> str:
    """"AIFF", "Opus", "M4A": a file's format as its extension says it; empty without one."""
    ext = PurePosixPath(path).suffix.lower()
    return CONTAINER_NAMES.get(ext, ext[1:].upper())


def _keep_quality(file: Mapping) -> str:
    """A file's quality as a keep button says it: "lossless", "fake lossless", "lossy", else its badge's cutoff."""
    if file["quality"] in ("lossless", "fake"):
        return "lossless" if file["quality"] == "lossless" else "fake lossless"
    return "lossy" if file["quality_label"] == "LOSSY" else file["quality_label"]


def keep_file_text(file: Mapping, files: Sequence[Mapping]) -> str:
    """The button that keeps `file` of a duplicate group, naming the first thing that tells it from every other file:
    its format, then its quality, then its folder (a short one). "Keep this file" when none does. `file` and `files`:
    the sides as the answer has them (`file_id`, `format_text`, `quality`, `quality_label`, `folder_text`)."""
    others = [f for f in files if f["file_id"] != file["file_id"]]

    def alone(key: str) -> bool:
        return all(f[key] != file[key] for f in others)

    quality = _keep_quality(file)
    if file["format_text"] and alone("format_text"):
        return f"Keep the {file['format_text']}"
    if all(_keep_quality(f) != quality for f in others):
        return f"Keep the {quality} file"
    if file["folder_text"] and len(file["folder_text"]) <= _FOLDER_IN_KEEP and alone("folder_text"):
        return f"Keep the one in {file['folder_text']}"
    return "Keep this file"


def keep_all_text(n: int) -> str:
    """The row that keeps every file of a group of `n`."""
    return "Keep all" if n > 2 else "Keep both"


def keep_all_hint_text(n: int) -> str:
    """What that row does, under its name."""
    return f"{'All' if n > 2 else 'Both'} stay; this to-do goes away"


def length_check_text(file_s: float, track_s: float, ok: bool) -> str | None:
    """The length check of a download as a line: the file's length against the playlist track's, `ok` when they are
    close enough. None when either length is not known (0)."""
    if not file_s or not track_s:
        return None
    file, track = song_length(file_s), song_length(track_s)
    return f"Length matches ({file} = playlist {track})" if ok else f"Length differs ({file}, playlist {track})"


def usage_text(service: str, used: int, allowance: int) -> str:
    """How much of a service's daily limit is used ("Qobuz 12 of 60 today"), under the name its account is called by; a
    service the list lacks says its own key."""
    return f"{SERVICE_TITLES.get(service, service)} {count(used)} of {count(allowance)} today"


def song_name(e: Mapping) -> str:
    """A song's "Artist – Title" (the house dash) for a line or row that names it, as the window's `artistTitle` words
    it: a part that is empty is left out; "?" for a song with neither (one the records no longer know)."""
    parts = (e.get("artist"), e.get("title"))
    return " – ".join(p for p in parts if p and str(p).strip()) or "?"


def never_title(never: bool, songs: Sequence[Mapping]) -> str:
    """What heads the answer to "Never download" (`never`) or to taking it back: one song by its name (`song_name`),
    several by their number. `songs`: those the job did, at least one."""
    if len(songs) == 1:
        name = song_name(songs[0])
        return f"Won't download {name}" if never else f"Back in the plan: {name}"
    return f"{len(songs):,} songs won't be downloaded" if never else f"{len(songs):,} songs are back in the plan"


# The song a run has in work (`events.ActionStarted`): its steps and what it says before the first of them.
class StepWords(NamedTuple):
    name: str  # the step under the card's bar
    doing: str  # what the card says while it runs, without the "…"


# the one table of step words (the card, To-do, the Terminal); its keys and their order are `events.STEPS`
STEP_WORDS: dict[str, StepWords] = {
    "search": StepWords("Search", "Searching"),
    "download": StepWords("Download", "Downloading"),
    "check": StepWords("Check", "Checking"),
    "convert": StepWords("Convert", "Converting"),
    "analyse": StepWords("Analyse", "Analysing"),
    "compare": StepWords("Compare", "Comparing"),
}


def step_names(kind: str) -> tuple[str, ...]:
    """The names of the steps a song of an action of `kind` goes through, in order: none for a bought file (it is only
    added); Compare only for an upgrade, which compares the better version with the file there is."""
    if kind == "adopt_bought":
        return ()
    return tuple(w.name for step, w in STEP_WORDS.items() if step != "compare" or kind == "upgrade")


def step_doing(step: str) -> str:
    """What `step` does while it runs, without the "…"; a step the table lacks says its own key."""
    return STEP_WORDS[step].doing if step in STEP_WORDS else step


def step_number(step: str) -> int:
    """The place of `step` among the steps of the song in work (`step_names`), from 1; 0 for one the table lacks. It
    needs no kind: Compare, the one step only some songs have, is the last, so every song's steps are the first ones of
    the table."""
    return list(STEP_WORDS).index(step) + 1 if step in STEP_WORDS else 0


def song_start_text(kind: str) -> str:
    """What a song of an action of `kind` is doing until its first step says it."""
    return "Adding the bought file" if kind == "adopt_bought" else STEP_WORDS["search"].doing


def after_this_text(left: int) -> str:
    """How many songs of the run come after the one in work, `left`."""
    return f"after that {count(left)} more" if left else "last one"


# A source in a few words, where a row, a badge or a panel has no room for its full name (`models.SOURCE_NAMES`).
SHORT_SOURCE = {"qobuz": "Qobuz", "youtube_music": "YT Music", "soundcloud": "SoundCloud", "youtube": "YouTube",
                "manual": "bought"}
SHORT_OWN = "own file"  # SHORT_SOURCE["manual"] for a file the import found


# A finished song's badge and the few words beside it (`views.result_badge`).
PROBLEM_BADGES = {"network": "NO INTERNET", "qobuz": "QOBUZ PROBLEM"}  # by `error_kind`; any other says "PROBLEM"
RESULT_LINES = {"lossless": "full spectrum up to 22 kHz", "good_lossy": "lossy, hard to hear",
                "weak": "audibly lossy", "fake": "not really lossless"}  # by the quality the badge speaks of


def result_badge_text(section: str, quality_label: str | None, error_kind: str | None, folder: str) -> str:
    """The words of the badge of a result in `section`: what happened where that says more than a quality, else
    `quality_label`, the badge of the quality it speaks of; a line that speaks of none says its section. `folder` is
    where a moved file went."""
    if section == "moved":
        return f"MOVED → {folder}"
    if section == "upgrade_ready":
        return "UPGRADE READY"
    if section == "missing":
        return "NOT FOUND"
    if section in report.PROBLEM_SECTIONS:
        return PROBLEM_BADGES.get(error_kind, "PROBLEM")
    return quality_label or section.replace("_", " ").upper()


def result_row_text(text: str, chip: str | None, source_name: str | None, error_kind: str | None) -> str:
    """The badge `text` as a list of songs says it: a lossy one with where its file is from, and a song the internet
    kept from its run with what happens next. `chip`: the filter the result falls under (`views.result_badge`)."""
    if chip == "problems" and error_kind == "network":
        return f"{PROBLEM_BADGES['network']} · retried next run"
    if chip == "lossy" and source_name:
        return f"{text} · {source_name}"
    return text


def result_line_text(section: str, quality: str | None, error_kind: str | None) -> str | None:
    """The few words beside a finished song's badge; None when the badge says it all. `quality` is the one the badge
    speaks of."""
    if section == "upgrade_ready":
        return "a better version waits for you"
    if section in report.PROBLEM_SECTIONS:
        return "tried again next run" if section != "missing" and error_kind == "network" else None
    return RESULT_LINES.get(quality)


# the badge of a batch whose tracks differ in quality
MIXED = "MIXED"


def row_sub(folder: str, detail: str) -> str:
    """A To-do row's second line, "folder · detail"; a part that is empty is left out."""
    return " · ".join(p for p in (folder, detail) if p)


def batch_tip_text(tracks: Sequence[Mapping]) -> str:
    """The tooltip of a batch's row: the names of its tracks, a line each."""
    return "\n".join(song_name(t) for t in tracks)


def new_version_failed(adding: bool, song: str) -> str:
    """A new version that couldn't be added as a new track, or thrown away, for a reason that has no words of its own."""
    return f"Could not {'add' if adding else 'discard'} {song}."


def placing_line(n: int) -> str:
    """What the phase says as it starts the placements."""
    return f"Putting in the better version of {count(n)} missing song{'s' if n != 1 else ''} at the end of the sync..."


def place_waiting_line(n: int) -> str:
    """What the phase says when it meets rekordbox open for the placements (`waiting_line`'s sibling)."""
    return (f"{count(n)} missing song{' waits' if n == 1 else 's wait'} for rekordbox to be closed to get "
            f"{'its' if n == 1 else 'their'} better version.")


# Settings (`settings show`, `settings set auto-upgrade`): the names the Settings page gives its two switches, and what
# a change says
AUTO_UPGRADE_LABEL = "Upgrade automatically when I sync"
LIKED_MUSIC_LABEL = "Read my Liked music"
AUTO_UPGRADE_SET = {True: "Upgrade automatically when I sync: on. Nothing moves until the next sync.",
                    False: "Upgrade automatically when I sync: off. The upgrades that are ready wait in your to-do list."}

ON_OFF = {True: "on", False: "off"}  # a switch as the command line says it (`settings set auto-upgrade on|off`)
LIKED_MUSIC_SET = {
    True: "Read my Liked music: on. A Liked music line in your playlists is read from the next sync on; `playlist "
          "add-liked` adds one.",
    False: "Read my Liked music: off. A Liked music line in your playlists is left out of every read; its files stay."}
# What a settings change says in `history` (`settings.LOGGED` names the operations; the undo words are the engine's)
SETTING_LOGGED = {"auto_upgrade": "Upgrade automatically when I sync: turned {state}.",
                  "read_liked_music": "Read my Liked music: turned {state}.",
                  "limit": "{service} daily limit: {limit} a day (was {old}).",
                  "extra": "{service} extra for today: {extra} (was {old}).",
                  "scope_off": "Left out of the sync: {names}.", "scope_on": "Back in the sync: {names}."}
# What `setup skip-import` says
IMPORT_SKIPPED = ("Setup's step \"Your existing music\" counts as done. Add a folder of your music any time: `folder "
                  "add <folder>`.")
# The login commands' words (`login skip`, `login sign-out`, `login check`): what a finished write says beside its empty result
QOBUZ_SKIPPED = ("Qobuz left out. Syncs now start with the artists' own files on SoundCloud, then your download "
                 "accounts. Sign in to Qobuz any time to use it again: `login qobuz --email <e-mail> --password-stdin`.")
SPOTIFY_SKIPPED = ("Spotify left out. Your playlists come from your Qobuz, SoundCloud and YouTube Music links. Connect "
                   "Spotify any time to read its playlists too: `login sign-in spotify`.")
LOGIN_FORGOTTEN = "Discjockey no longer uses a {service} login. Your browser stays signed in."  # true whether or not one was saved
# said after forgetting the YouTube login (`Settings.with_account` switches Liked music off with it); true whether or not it was on
LIKED_MUSIC_OFF_AFTER_SIGN_OUT = ("Reading your Liked music is off now. Signing in again does not turn it back on: "
                                  "`settings set read-liked-music on`.")
# said at once, with no job, when `login sign-out` finds no login saved: nothing is changed, so nothing is recorded
SIGN_OUT_NOTHING = "No {service} login was saved: nothing to sign out of."
SPOTIFY_SIGNED_OUT = ("Signed out of Spotify. Discjockey stops reading your Spotify playlists until you connect again. "
                      "Your Client ID stays, so that takes one step.")
# `login qobuz` (the password is never in a word of this file: it is typed at a hidden prompt or sent on stdin)
QOBUZ_EMAIL_NEEDED = "--email needs your Qobuz e-mail address, with an @ in it."  # none given, or one without an @
QOBUZ_PASSWORD_NEEDED = ("No password came in. Send your Qobuz password on stdin with --password-stdin: it asks at a hidden "
                         "prompt, or reads standard input.")
QOBUZ_LOGIN_SAVED = "✓ Qobuz works: your login is saved and a test search found music."
QOBUZ_LOGIN_WHY = "signs in to Qobuz; the password is typed at a hidden prompt or sent on stdin, never put on the line"
SECRET_LOST = "The password did not reach the job. Run the command again."  # a worker started by hand
SECRET_NOT_ON_LINE = ("{command} never takes a password on the line. Add --password-stdin: it asks for the password at a "
                      "hidden prompt, or reads it from standard input.")  # a usage error says no word of what was typed
SECRET_PROMPT = "Password (not shown): "  # the hidden prompt of a secret at a terminal
QOBUZ_PASSWORD_PROMPT = "Qobuz password (not shown): "
# `login spotify --client-id` (the Client ID is no secret: it is in every sign-in link; the app has no Client secret here)
CLIENT_ID_BAD = "That does not look like a Client ID (32 letters and digits)."
SPOTIFY_APP_KEPT = "Spotify Client ID saved. Spotify stays connected."
SPOTIFY_APP_SAVED = "Spotify Client ID saved."
SPOTIFY_ID_CHANGED = "The Client ID changed while you signed in, so that sign-in was dropped. Connect Spotify again."
SPOTIFY_SIGN_IN_WHY = "opens Spotify's sign-in page in your browser and waits until you have signed in"
SPOTIFY_APP_WHY = "saves the Client ID of your free Spotify app"
TOOLS_UPDATE_WHY = "gets the newest download tools"  # the next of a Qobuz login that out-of-date tools may have failed
FIRST_PLAYLIST_WHY = "adds a playlist, by its link"  # the next of a run or read with no playlists.txt, or none switched on
# `login sign-in spotify`
SPOTIFY_APP_MISSING = ("Spotify needs a Client ID first: Discjockey reads your playlists through a free Spotify app of your "
                       "own.")
SPOTIFY_CONNECTED = "✓ Spotify is connected as {user}. Discjockey reads your Spotify playlists from now on."
SPOTIFY_CONNECTED_NO_NAME = "✓ Spotify is connected. Discjockey reads your Spotify playlists from now on."
# `login list`'s Spotify line (`downloads_view().spotify.text`), by the state `views.spotify_view` finds
SPOTIFY_STATE = {
    "connected": "Connected as {user}.",
    "left_out": "Left out: your playlists come from your Qobuz, SoundCloud and YouTube Music links.",
    "not_connected": "Not connected. The Client ID is saved, so `login sign-in spotify` connects in one step.",
    "not_set_up": "Not set up: it needs the Client ID of a free Spotify app of your own "
                  "(`login spotify --client-id <ID>`).",
}
SPOTIFY_STATE_NO_NAME = "Connected."  # `connected` when the account's name is not known
YES_WHY = "does it: run it once the question above has been answered yes"  # the next of a `needs_yes` refusal
BROWSER_UNKNOWN = "{browser} is not a browser Discjockey knows. Say one of: {keys}."  # `login use|sign-in --browser`
QOBUZ_LOGIN_WORKS = "✓ Qobuz works: the saved login signed in and a test search found music."  # the form of `accounts.check_message`
LOGIN_NOT_SAVED = "No {service} login is saved yet, so there is nothing to check."
LOGIN_FIND_WHY = "the browsers on this Mac that are signed in to {site}"  # the next of a check with no saved login
BROWSER_MISSING = "{browser} isn't installed on this Mac."
SIGN_IN_WHY = "opens the {site} sign-in page in {browser} and waits until you have signed in"
PRIVACY_WHY = "opens System Settings at Full Disk Access"
MUSIC_FOLDER_SET = "Your music folder is {path} now."
# `library favourites add|remove|move` (the Favourites of the Library's sidebar; a favourite's name is its playlist's
# folder name, else the last part of its folder's path)
FAVOURITE_WORDS = "Say a playlist (playlist:<name>) or a folder (folder:<path>): favourites hold those."
FAVOURITE_NOT_A_PLACE = ("{name} can't be a favourite: a favourite is a playlist, a Library folder that no playlist uses, "
                         "a watched folder or a folder inside one.")
FAVOURITE_PLAYLIST_WHY = "adds the playlist that uses this folder"  # the next of FAVOURITE_NOT_A_PLACE for such a folder
FAVOURITE_MOVE_ONE = "Move one favourite at a time: name one playlist or folder, and --to N."
FAVOURITE_ONE_PLACE = "A place takes one favourite: name one playlist or folder with --to N."  # `add --to` with more
FAVOURITE_TO = "--to counts from 1, the first favourite."
FAVOURITE_NOT_STORED = "{name} is not one of your favourites."
FAVOURITE_AWAY = ("{name} isn't there right now (a playlist taken out of playlists.txt, or a folder on a drive that is "
                  "away), so it has no place to move to.")
FAVOURITE_REMOVE_WHY = "takes it out of your favourites"  # the next of FAVOURITE_AWAY
FAVOURITE_OP = "Say add, remove or move; remove takes no place (--to N)."
FAVOURITES_ADDED = "Added to your favourites: {names}."
FAVOURITES_ALREADY = "Already in your favourites: {names}."
FAVOURITES_REMOVED = "Removed from your favourites: {names}."
FAVOURITES_NOT_THERE = "Not in your favourites: {names}."
FAVOURITE_MOVED = "{name} is now favourite {place} of {total}."
FAVOURITE_IN_PLACE = "{name} is favourite {place} of {total} already."
NOTHING_CHANGED = "Nothing was changed."
# a skip whose stored reason the list of reasons no longer knows (an older batch's)
SKIPPED_UNKNOWN = f"Discjockey can't do this right now. {NOTHING_CHANGED}"
UNDO_LATER_WHY = "undoes the later batch first"  # the next of a track that `batches.NEWER_BATCH` refuses
UPGRADES_WAIT_WHY = "lists the better versions waiting for you"  # the next of a sync that found one
# `tools update` and `tools rollback` (yt-dlp in the support folder; `tool_updates` holds the errors' words)
TOOLS_UPDATING = "Another Discjockey job is already updating the tools."
TOOLS_JOB_RUNNING = f"{TOOLS_UPDATING} Wait until it has finished."
TOOLS_NEWEST = "yt-dlp {now} is already the newest. Nothing was changed."
TOOLS_UPDATED = "Updated yt-dlp from {was} to {now}. Discjockey's next command uses it."
TOOLS_GOT = "Got yt-dlp {now}. Discjockey's next command uses it."
TOOLS_BACK = ("Went back from yt-dlp {was} to {now}, the version before the last update. Discjockey's next command "
              "uses it.")
TOOLS_BACK_WHY = "goes back to yt-dlp {was} if downloads got worse"
# `app install-command` (the short name `discjockey`: a two-line script in a folder on the PATH)
SHORT_NAME_WRITTEN = "Wrote {file}: typing `discjockey` in a new Terminal tab now runs Discjockey."
SHORT_NAME_OFF_PATH = ("Wrote {file}. Its folder is not on your PATH yet, so `discjockey` works once you have done the "
                       "step below.")
SHORT_NAME_SAME = "{file} already runs this Discjockey. Nothing was changed."
SHORT_NAME_SAME_OFF_PATH = " Its folder is not on your PATH yet: see the step below."
SHORT_NAME_DRY = "Would write {file}, a two-line script that runs {runs}."
SHORT_NAME_DRY_OFF_PATH = " Its folder is not on your PATH yet."
SHORT_NAME_NOT_OURS = ("{file} is there already and Discjockey did not write it, so it stays as it is. Name another "
                       "folder with --dir.")
SHORT_NAME_NOT_A_FOLDER = "--dir names {folder}, which is not a folder."
SHORT_NAME_BELOW_A_FILE = "--dir names {typed}, but {file} is a file, not a folder."  # --dir lies below a file
SHORT_NAME_FAILED = "Discjockey couldn't write {file} ({reason}). Nothing was changed."
# `folder crates show|hide|default` (which of a watched folder's folders the sidebar lists as crates)
CRATE_WORDS = "Say a folder with music inside a watched folder, as a path or folder:<path>."
NOT_A_CRATE = "{path} is not a folder with music inside a watched folder. `folder list` lists them."
CRATES_SHOWN_ONE = "{name} shows in the sidebar now."
CRATES_SHOWN = "{n} folders show in the sidebar now."
CRATES_HIDDEN_ONE = ("{name} is hidden from the sidebar now. Library's filter still finds it; `folder crates show` "
                     "brings it back.")
CRATES_HIDDEN = ("{n} folders are hidden from the sidebar now. Library's filter still finds them; `folder crates show` "
                 "brings them back.")
# `crates default`: which default each folder goes back to (shown, or hidden under a folder with more than {limit} crates)
CRATES_DEFAULT_ONE_SHOWN = "{name} is back to its folder's default: shown."
CRATES_DEFAULT_ONE_HIDDEN = ("{name} is back to its folder's default: hidden, because its folder holds more than {limit} "
                             "folders with music.")
CRATES_DEFAULT_SHOWN = "{n} folders are back to their folder's default: shown."
CRATES_DEFAULT_HIDDEN = ("{n} folders are back to their folder's default: hidden, because their folders hold more than "
                         "{limit} folders with music.")
CRATES_DEFAULT_MIXED = ("{n} folders are back to their folder's default: {shown} shown, {hidden} hidden because their "
                        "folders hold more than {limit} folders with music.")

# `sync scope on|off` takes a playlist or folder by its name (`CliApi._resolve_scope_item`)
SCOPE_ITEM_WORDS = "Say a playlist (playlist:<name>), a folder (folder:<path>) or a weekly kind (kind:retry, kind:weekly)."
SCOPE_UNCHANGED = "The Sync scope is as you asked already: nothing to change."  # `sync scope on|off` that changed nothing

# The Sync scope's weekly kinds (`sync scope show|on|off`; the Sync page's two weekly switches)
SCOPE_KIND_LABELS = {"retry": "Not found last time", "weekly": "Weekly checks"}

# Watched folders (`folder add`, `folder remove`): the words of the window's remove question (`removeWords`), and what the
# command says once the folder is no longer watched
REMOVAL_FORGETS = "Discjockey forgets its {files}. The files stay where they are."
REMOVAL_AGAIN = {1: "1 song from your playlists had its only copy there. It will be downloaded again at the next sync.",
                 None: "{n} songs from your playlists had their only copy there. They will be downloaded again at the "
                       "next sync."}
REMOVED = "Stopped watching {name}."


def removal_words(files: int, redownload: int) -> str:
    """What removing a watched folder takes away: its files (they stay on disk) and the playlist songs that download
    again (the window's `removeWords` body)."""
    out = [REMOVAL_FORGETS.format(files=files_count(files))]
    if redownload > 0:
        out.append(REMOVAL_AGAIN[1] if redownload == 1 else REMOVAL_AGAIN[None].format(n=count(redownload)))
    return " ".join(out)


ADDED_REASON = "added_as_new"                          # a new file: the old rekordbox track is pointed at it by hand
PLACED_REASON = "placed_missing"                       # Download again put the parked version in for a missing file


def rekordbox_words(state: str, problem: str | None) -> tuple[str, str | None]:
    """(what state rekordbox's library is in, what is wrong with it or None) in words, for `rekordbox_status` and the
    preview's `rekordbox` part."""
    return REKORDBOX_STATE[state], REKORDBOX_PROBLEM[problem] if problem else None


def step_text(step: Mapping) -> str:
    """A numbered step (`CheckStep`) as one sentence: its `step_parts` joined, then its note."""
    sentence = "".join(part["text"] for part in step["step_parts"])
    return f"{sentence} {step['note_text']}" if step["note_text"] else sentence


def _step_say(step: Mapping) -> str:
    """`step_text` as a sentence of its own: the card's steps have no full stop, the Terminal's do."""
    text = step_text(step)
    return text if text.endswith((".", "!", "?")) else f"{text}."


def _with_new_files(say: str, paths: Sequence[str]) -> str:
    """`say` with the new file(s) it is about, by their absolute paths, at the end."""
    return f"{say} The new file{'' if len(paths) == 1 else 's'}: {'; '.join(paths)}"


def _names_new_file(check: Mapping) -> bool:
    """Whether a placement's check is one for a new file to rekordbox: its words say so, and the person has to add it."""
    return check["reason"] == PLACED_REASON and check["text"] == report.PLACED_NEW_FILE_CHECK


# the reasons that, with no step, leave nothing to do in rekordbox: a clean name, and a file rekordbox doesn't have
NO_WORK_REASONS = ("converted", "renamed", "repointed")


def person_steps(track_id: str, check: Mapping, new_path: str | None = None) -> list[dict]:
    """The steps for the open check of `track_id`, one for each numbered step of its card (`check_steps`) over the check
    as `views.check_view` built it. A card without steps that waits for the person (a wrong song, a placement for a
    missing file) is one step with the whole note; a card with nothing left to do has none. An added file's new file
    (`new_path`, absolute) stands at the end of the step that brings it into rekordbox; a placement that is a new file
    to rekordbox names it too. Every step's `then` is `check done <track_id>`."""
    if not check.get("reason"):
        return []
    worded = [(s["id"].removeprefix("step:"), _step_say(s)) for s in check_steps(check)]
    if not worded and check["reason"] not in NO_WORK_REASONS:
        worded = [("look", check["text"])]
    steps = []
    for name, say in worded:
        if new_path and (name in ("relocate_new", "add_new_track") or _names_new_file(check)):
            say = _with_new_files(say, [new_path])
        steps.append({**person_step(name, tracks=track_id), "say": say})
    return steps


# The To-do page's words for an empty list (`HubApi.todo`'s `empty_text`, from its `empty`); the window keeps its own copy
# (hub-ui copy.ts `EMPTY`) until phase 6
TODO_EMPTY = {"all_lossless": "Everything is lossless.", "all_hidden": "Only hidden tracks are left.",
              "nothing_here": "Nothing here."}
# What a listing of ONE To-do group (`question list`, `duplicate list`, `missing list`, `upgrade list`, `check list`,
# `todo list --group G`) says when that group has nothing: the page's sentence ("Everything is lossless.") would be
# wrong for it, other groups may hold items. A group whose items are all hidden says `TODO_EMPTY["all_hidden"]`.
TODO_GROUP_EMPTY = {
    "rekordbox_check": "No checks are open in rekordbox.",
    "missing_file": "No files are missing.",
    "same_song": "No questions are waiting.",
    "duplicate": "No duplicates to look at.",
    "upgrade_ready": "No upgrades are ready.",
    "cdj": "No files that CDJs play badly.",
    "not_found": "No songs are without a version.",
    "weak": "No weak tracks.",
    "good_lossy": "No good lossy tracks.",
    "fake": "No fake lossless tracks.",
    "other": "Nothing else is in the way.",
}


# To-do's filter strip: short, so it holds five segments and More on one line at 1100 (the section heads carry the full
# names)
TODO_FILTERS = {"all": "All", "rekordbox_check": "rekordbox", "missing_file": "Missing", "same_song": "Same song?",
                "duplicate": "Duplicates", "upgrade_ready": "Upgrades", "cdj": "CDJs", "not_found": "Not found",
                "weak": "Weak", "good_lossy": "Good lossy", "fake": "Fake lossless", "other": "Other"}

# The To-do page header's sentence parts, in order of importance (`todo_sub`): one with 1 song, one for the rest ({n}).
TODO_SUB_NOTHING = "Nothing to do"
TODO_SUB_TRACKS = ("1 track is not lossless yet", "{n} tracks are not lossless yet")
TODO_SUB_QUESTIONS = ("1 question about your files", "{n} questions about your files")
TODO_SUB_CHECKS = ("1 track to check in rekordbox", "{n} tracks to check in rekordbox")
TODO_SUB_CDJ = ("1 file won't play well on CDJs", "{n} files won't play well on CDJs")
TODO_SUB_MISSING = ("1 song is missing its file", "{n} songs are missing their file")


def todo_sub(chips: Mapping[str, int], check_tracks: int) -> list[str]:
    """The To-do page's second line as parts in order of importance (the window drops whole parts where they don't fit).
    Every number counts tracks, as its words say: "not lossless yet" is the sum of the chips of the groups of tracks
    below lossless (Upgrade ready, Not found, Weak, Good lossy, Fake lossless, Other: not `chips["all"]` minus the rest,
    which counts a track once however many groups it is in); the questions (Same song, Duplicates) are about the user's
    own files; the checks are `check_tracks` (`chips["rekordbox_check"]` counts items, a batch is one); the CDJ group's
    files are named after them (they can be lossless, so no part of "not lossless yet"); the songs whose file went
    missing (`chips["missing_file"]`) last. Nothing in any of them: ["Nothing to do"]."""
    tracks = sum(chips[g] for g in ("upgrade_ready", "not_found", "weak", "good_lossy", "fake", "other"))
    questions = chips["same_song"] + chips["duplicate"]
    parts = [plural(n, *words) for n, words in ((tracks, TODO_SUB_TRACKS), (questions, TODO_SUB_QUESTIONS),
                                                 (check_tracks, TODO_SUB_CHECKS), (chips["cdj"], TODO_SUB_CDJ),
                                                 (chips["missing_file"], TODO_SUB_MISSING)) if n]
    return parts or [TODO_SUB_NOTHING]


def free_hint(direct: bool) -> str:
    """Under an artist's free download: what the user does there (SoundCloud's own button gives the artist's file, a
    gate page asks for something first) and what they usually get."""
    first = "The artist's own file" if direct else "For a follow, a like or an e-mail"
    return f"{first} · usually WAV or 320 kbps MP3"


TIMING_WORDS = {
    "no_rekordbox": "no rekordbox library on this Mac, so nothing to line up with",
    "not_in_rekordbox": "not in your rekordbox collection",
    "format": "this format has no delay",
    "no_cues": "no cues or beat grid in rekordbox to keep in place",
    "measured": "measured",
    "not_analysed": "rekordbox hasn't analysed it yet",
    "timing": "couldn't be measured exactly",
    "unreadable": "rekordbox's library can't be read",
}
WRITING_WORDS = "Discjockey is changing your rekordbox library in another window or the Terminal; try again when it is done"


# `rekordbox match` (does rekordbox match my files?) and `library superseded` (what sits in Superseded/?). A rekordbox
# track needs a look when its file is missing, sits in Superseded/ or is in your music folder but no song's file;
# a track on a drive that is not connected, and a file of your own elsewhere, are not problems.
MATCH_KINDS = {"missing": "File missing", "superseded": "Points at Superseded/",
               "away": "On a drive that isn't connected", "not_in_library": "In your library's folders but no song's file",
               "not_in_rekordbox": "Not in rekordbox"}
MATCH_PROBLEMS = ("1 rekordbox track needs a look", "{n} rekordbox tracks need a look")
MATCH_LACKING = ("1 of your files is not in rekordbox", "{n} of your files are not in rekordbox")
MATCH_TEXT = "{problems}, {lacking}."
MATCH_ALL_GOOD = "rekordbox and your library match."
MATCH_NO_REKORDBOX = "There is no rekordbox library on this Mac."
SUPERSEDED_FILES = ("1 file", "{n} files")
SUPERSEDED_HELD = ("still uses 1 of them", "still uses {n} of them")
SUPERSEDED_TEXT = "{files} in Superseded/, {size}; rekordbox {held}."
SUPERSEDED_BLIND = "{files} in Superseded/, {size}."  # rekordbox can't be read now: no word of what it uses
SUPERSEDED_NONE_HELD = "uses none of them"
NO_SUPERSEDED = "Superseded/ is empty."
DELETE_SUPERSEDED = "Discjockey never deletes music. You can delete these files in the Finder."


def match_text(problems: int, lacking: int) -> str:
    """The one sentence of `rekordbox match`: how many rekordbox tracks need a look and how many of your files it lacks,
    or that they match."""
    if not problems and not lacking:
        return MATCH_ALL_GOOD
    return MATCH_TEXT.format(problems=plural(problems, *MATCH_PROBLEMS), lacking=plural(lacking, *MATCH_LACKING))


def superseded_text(files: int, size: int, held: int | None) -> str:
    """The one sentence of `library superseded`: how many files, how big, and how many of them rekordbox still uses
    (`held` None: rekordbox can't be read now)."""
    count = plural(files, *SUPERSEDED_FILES)
    if held is None:
        return SUPERSEDED_BLIND.format(files=count, size=convert.size_text(size))
    return SUPERSEDED_TEXT.format(files=count, size=convert.size_text(size),
                                  held=plural(held, *SUPERSEDED_HELD) if held else SUPERSEDED_NONE_HELD)


# The music folder as the window's gate and `doctor` say it (`HubApi._paths` raises them as `no_library`)
NOT_CHOSEN = "Choose your music folder first. It is the first step of Setup."
MISSING = f"{MUSIC_GONE_TITLE} Connect the drive it is on, or choose the folder again. It was at {{path}}."

# `doctor`: every check that found something says it in one sentence (a count takes its one-form through `plural`);
# what to do next is a command (`next`) or a step only the person can do (`outcomes.STEPS`)
DOCTOR_PROBLEMS = ("1 problem", "{n} problems")
DOCTOR_NOTES = ("1 note", "{n} notes")
DOCTOR_TEXT = "{problems}, {notes}."
DOCTOR_ALL_GOOD = "Nothing wrong found."
DOCTOR_TOOLS = "Programs Discjockey needs are missing: {tools}."
DOCTOR_LOGIN = "{service}: its last login check failed."
DOCTOR_ACCESS = "Discjockey can't open {folder}."
DOCTOR_FOREIGN_LOCK = "Something outside Discjockey's job list holds your library: {text}."
DOCTOR_LOST = ("1 job stopped without finishing this week.", "{n} jobs stopped without finishing this week.")
DOCTOR_PENDING = "Some file steps were cut off; the next change finishes them first."
DOCTOR_AWAY = ("1 watched folder is on a drive that isn't connected.",
               "{n} watched folders are on a drive that isn't connected.")
DOCTOR_GONE = ("1 watched folder is not there.", "{n} watched folders are not there.")  # on no external drive: moved or deleted
DOCTOR_PAUSED = "Paused today to protect your account: {services}."
# the library's own checks (a count takes its one-form through `plural`; Superseded/ reuses `SUPERSEDED_FILES`)
DOCTOR_OUT_OF_PLACE = ("1 file is not where the playlist order puts it.",
                       "{n} files are not where the playlist order puts them.")
DOCTOR_SUPERSEDED = "{files} in Superseded/, {size}."
DOCTOR_RB_FILES = ("1 rekordbox track points at a file that is missing or in Superseded/.",
                   "{n} rekordbox tracks point at files that are missing or in Superseded/.")
DOCTOR_STOPPED = ("1 batch stopped before its end.", "{n} batches stopped before their end.")
DOCTOR_CHECKS = ("1 track waits for a check in rekordbox.", "{n} tracks wait for a check in rekordbox.")
DOCTOR_CDJ = ("1 file won't play well on CDJs.", "{n} files won't play well on CDJs.")
DOCTOR_MISSING_FILES = ("1 song's file is missing.", "{n} songs' files are missing.")
DOCTOR_TO_LOAD = ("1 playlist song has no file yet.", "{n} playlist songs have no file yet.")
DOCTOR_UPGRADES = ("1 better version waits for you.", "{n} better versions wait for you.")
# the records (library.db) could not be read: the failure's own words, then that the checks reading them did not run
DOCTOR_RECORDS_SKIPPED = "The checks that read your library's records were not run."
# rekordbox is there but its tracks could not be compared with your files (`why`: the words of the read that failed)
DOCTOR_RB_NOT_COMPARED = "rekordbox's tracks could not be compared with your files: {why}."
# what each `next` of a problem is for
DOCTOR_WHY_SETUP = "what Setup still needs"
DOCTOR_WHY_REKORDBOX = "what rekordbox's library says"
DOCTOR_WHY_BACKUPS = "the backups Discjockey made of it"
DOCTOR_WHY_LOGINS = "each login's state"
DOCTOR_WHY_JOBS = "every job Discjockey knows of"
DOCTOR_WHY_LOST = "what it did before it stopped"
DOCTOR_WHY_SCAN = "finishes them, then scans"
DOCTOR_WHY_LIMITS = "today's downloads and why they paused"
DOCTOR_WHY_TIDY = "which files a tidy-up would move"
DOCTOR_WHY_SUPERSEDED = "the files and what rekordbox still uses"
DOCTOR_WHY_MATCH = "which tracks, and their files"
DOCTOR_WHY_RESUME = "goes on where it stopped"
DOCTOR_WHY_CHECKS = "the checks and what to do in rekordbox"
DOCTOR_WHY_CDJ = "the files and why"
DOCTOR_WHY_MISSING = "the songs and what can be done"
DOCTOR_WHY_SYNC_PLAN = "what the next sync downloads"
DOCTOR_WHY_UPGRADES = "the versions waiting"
DOCTOR_WHY_LOGIN_CHECK = "checks the saved login again"
DOCTOR_WHY_RECORDS = "where Discjockey keeps its records"
DOCTOR_WHY_NOT_COMPARED = "whether rekordbox can be read now"
# what each check of `doctor` looks at (keyed like `hub/doctor.py`'s `CHECKS`)
DOCTOR_LABELS = {
    "music_folder": "Music folder", "tools": "Programs", "logins": "Logins", "folder_access": "Folder access",
    "rekordbox": "rekordbox", "stale_lock": "Library lock", "lost_jobs": "Jobs", "records": "Records",
    "pending_steps": "Cut-off steps", "drives_away": "Drives", "downloads_paused": "Download limits",
    "out_of_place": "Files out of place", "superseded": "Superseded/", "rekordbox_files": "rekordbox tracks",
    "stopped_batches": "Stopped batches", "open_checks": "rekordbox checks", "cdj": "CDJ problems",
    "songs_without_file": "Songs without a file", "upgrades_waiting": "Better versions"}
# `library superseded`: why a file's `next` is offered
SUPERSEDED_WHY_OPEN = "show them in the Finder"
SUPERSEDED_WHY_MATCH = "which rekordbox tracks still use them"
# `status --ready`: the verdict in one sentence, beside the problems a gig depends on
READY_YES = "Ready for a gig: nothing to look at."
READY_NOT = ("1 thing to look at before a gig.", "{n} things to look at before a gig.")

# the apps a command can run in, by the bundle id macOS gives them and by `TERM_PROGRAM`: the app a person grants
# access to a folder (macOS charges a command to the app it started from, not to Discjockey)
APP_BY_BUNDLE = {"com.apple.Terminal": "Terminal", "com.googlecode.iterm2": "iTerm",
                 "com.microsoft.VSCode": "Visual Studio Code", "dev.warp.Warp-Stable": "Warp"}
APP_BY_TERM = {"Apple_Terminal": "Terminal", "iTerm.app": "iTerm", "vscode": "Visual Studio Code",
               "WarpTerminal": "Warp"}
UNKNOWN_APP = "the app you run this command in"


def running_app(environ: Mapping[str, str]) -> str:
    """The app this command runs in, named as System Settings › Privacy & Security › Files and Folders names it: the
    bundle id first, else `TERM_PROGRAM`, else `UNKNOWN_APP`."""
    return (APP_BY_BUNDLE.get(environ.get("__CFBundleIdentifier", "")) or APP_BY_TERM.get(environ.get("TERM_PROGRAM", ""))
            or UNKNOWN_APP)


def doctor_superseded(files: int, size: int) -> str:
    """`doctor`'s note on Superseded/: how many files it holds and how big they are together."""
    return DOCTOR_SUPERSEDED.format(files=plural(files, *SUPERSEDED_FILES), size=convert.size_text(size))


def ready_text(n: int) -> str:
    """The sentence of `status --ready`: whether the library is ready for a gig, or how many things to look at first."""
    return plural(n, *READY_NOT) if n else READY_YES


def doctor_text(problems: int, notes: int) -> str:
    """The one sentence of `doctor`: how many problems and notes, or that there is nothing wrong."""
    if not problems and not notes:
        return DOCTOR_ALL_GOOD
    return DOCTOR_TEXT.format(problems=plural(problems, *DOCTOR_PROBLEMS), notes=plural(notes, *DOCTOR_NOTES))


def preview_words(out: dict) -> dict:
    """`preview`'s answer with the console's words beside the facts (`<fact>_text`, the generic page prints them): what
    each action would do, how the timing came out, what state rekordbox's library is in."""
    rb = out["rekordbox"]
    state_text, problem_text = rekordbox_words(rb["state"], rb["problem"])
    return {**out,
            "rekordbox": {**rb, "state_text": state_text, "problem_text": problem_text,
                          **({"writing_text": WRITING_WORDS} if rb.get("writing") else {})},
            "timing": {**out["timing"], "result_text": TIMING_WORDS[out["timing"]["result"]]},
            "eligible": {k: v for action, reason in out["eligible"].items() for k, v in (
                (action, reason),
                (f"{action}_text", "possible" if reason is None else eligible.REASONS[reason].text))}}


# English month abbreviations, never the locale's (the words are the engine's, the window and the command line say the
# same thing)
DAY_NAMES = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")  # `date.weekday()` order
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def short_day(d: date, today: date) -> str:
    """A day in few words: "12 Nov" in `today`'s year, "12 Nov 2025" otherwise."""
    day = f"{d.day} {MONTHS[d.month - 1]}"
    return day if d.year == today.year else f"{day} {d.year}"


def position_text(index: int, total: int) -> str:
    """The short form of where a sync's run stands: "4 of 6", the song in work among all of them, from 1."""
    return f"{count(index)} of {count(total)}"


def run_left_text(minutes: int) -> str | None:
    """How long the downloads still to come today take, "~25 min left", in the steps a plan says it in before a start
    (`views.run_minutes`); None when none is left (its 0)."""
    return f"{estimate_text(minutes)} left" if minutes > 0 else None


READING = "Reading your playlists"
READING_STEP = "reading playlists"  # `progress.step` while the playlists are read


def reading_text(index: int, total: int, folder: str) -> str:
    """Which playlist is read, among all of them, from 1: "Reading your playlists · 2 of 7 · Powertrance"."""
    return f"{READING} · {count(index)} of {count(total)} · {folder}"


def job_line(fields: dict) -> str | None:
    """The one line a running job's progress is said in (`state.json`'s `progress.line`, what another process's banner
    shows of the job): while the playlists are read, which one (`reading_text`), whatever else was said meanwhile; while
    a sync has a song in work, which one (`position_text`, "4 of 6"); everything else that counts says how many are done
    ("3 of 12"); both with " · <item>" when an item is in work. Without a total the last message, else None. A data word
    (design §8.3): it counts and names, it explains nothing."""
    total = fields.get("total")
    if fields.get("step") == READING_STEP:
        return reading_text((fields.get("done") or 0) + 1, total, fields["item"])
    if total is not None:
        line = fields.get("position_text") or f"{count(fields.get('done') or 0)} of {count(total)}"
        return f"{line} · {fields['item']}" if fields.get("item") else line
    return fields.get("message") or None


# A job kind as the window names it, sentence case (the banner "Sync running in the Terminal · 4 of 60"); a kind not
# listed says its own name (`job_title`)
JOB_TITLES = {
    "sync": "Sync", "refresh": "Playlists read", "tidy": "Tidy-up", "scan": "Library scan", "import": "Import",
    "aiff_batch": "AIFF conversion", "batch_resume": "AIFF batch", "upgrade_batch": "Upgrade",
    "auto_upgrade": "Auto-upgrade", "missing_files": "Missing files", "trash": "Move to Trash",
    "undo_moves": "Undo of a tidy-up",
    "undo_upgrade": "Undo of an upgrade", "use_candidate": "Download of a version", "use_link": "Download from a link",
    "supersede": "Same-song choice", "update_tools": "Tools update", "rollback_tools": "Tools rollback",
}
# what the banner says of a holder nobody can name: an older Discjockey or the legacy console, which may run a sync, a
# setup or an update
UNNAMED_HOLDER = "A Discjockey command is running in the Terminal"
HOLDER_PLACES = {"terminal": "the Terminal", "window": "another window"}
# where a holder runs as the Sync page's live view names it ("In the Terminal"), carried as `ConsoleBusy.where`
HOLDER_WHERE = {via: f"In {place}" for via, place in HOLDER_PLACES.items()}


def job_title(kind: str) -> str:
    """The job kind as the window names it: its entry of `JOB_TITLES`, else its words with `_` as a space and a capital
    first letter ("auto_upgrade_run" says "Auto upgrade run")."""
    return JOB_TITLES.get(kind) or kind.replace("_", " ").capitalize()


def holder_where(via: str | None) -> str:
    """Where a holder runs, for the Sync page's live view ("In the Terminal", "In another window"): the same places as
    `holder_text`, and a `via` the registry does not say counts as the Terminal too."""
    return HOLDER_WHERE.get(via or "terminal", HOLDER_WHERE["terminal"])


def holder_text(kind: str | None, via: str | None, line: str | None) -> str:
    """What the window says while another process's job holds the library (design §8.3, a data word next to its facts):
    "<job> running in the Terminal" (`via` terminal) or "... in another window" (`via` window), with " · <line>" when the
    job's progress is known; for a holder with no registry entry (`kind` None) `UNNAMED_HOLDER`. A `via` the registry
    does not say counts as the Terminal (the registry only knows `terminal` and `window`)."""
    if not kind:
        return UNNAMED_HOLDER
    place = HOLDER_PLACES.get(via or "terminal", HOLDER_PLACES["terminal"])
    text = f"{job_title(kind)} running in {place}"
    return f"{text} · {line}" if line else text


# why something can't start while a job runs (`jobs.blocks_of`)
WAIT_FOR_IT = "Wait until it has finished."
SIGN_IN_WAITS = "Another sign-in is waiting for the browser."  # an account's buttons while a sign-in waits for its login


def holder_wait_text(kind: str | None, via: str | None) -> str:
    """Why a change can't start while another process's job holds the library (a button that is off, and a refused
    call): the job and where it runs (`holder_text`, without its progress line, which would change these words at every
    song), then that it has to finish first."""
    return f"{sentence(holder_text(kind, via, None))} {WAIT_FOR_IT}"


def own_job_wait_text(kind: str) -> str:
    """Why a change can't start while this window's own job of `kind` runs."""
    return "Wait until the sync has finished." if kind == "sync" else PROBLEM_TITLES["busy"]


# --- Download limits (phase 6, V6.9) ---
LIMIT_SAVED = "{service} daily limit saved: {limit} a day."
LIMIT_SAVED_EXTRA = "{service} daily limit saved: {limit} a day, and {extra} extra today."
WARNINGS_SEEN = "The warning signs of {service} are marked as seen. `limits show {key}` still lists them for 14 days."


def limit_logged(service: str, limit: int, old_limit: int, extra: int, old_extra: int) -> str:
    """The history line of a saved limit: a sentence for what changed, the limit and/or today's extra ("none" for 0),
    joined with a space. Empty when neither changed."""
    parts = []
    if limit != old_limit:
        parts.append(SETTING_LOGGED["limit"].format(service=service, limit=limit, old=old_limit))
    if extra != old_extra:
        parts.append(SETTING_LOGGED["extra"].format(service=service, extra=extra or "none", old=old_extra or "none"))
    return " ".join(parts)


# What a limit means, by the zone that holds it (level 1 careful ... 5 risky): the verdict's title and what it means.
VERDICT = {
    1: ("Slow and very careful", "The safest pace; the backlog takes longer."),
    2: ("The recommended pace", "Steady, like someone who listens a lot."),
    3: ("A bit faster, a bit easier to notice", "Fine now and then; keep an eye on warning signs."),
    4: ("Faster, but easier to notice", "More likely to trigger checks or refused downloads."),
    5: ("Risky: this many a day stands out", "Accounts get blocked for traffic like this."),
}
# A warning sign of this kind when nothing of it happened, and when it did (the titles of a row)
SIGNAL_OK = {
    "login_failed": "Login always worked",
    "search_failed": "No failed searches",
    "download_rejected": "No refused downloads",
    "preview_only": "No preview-only files",
    "duration_mismatch": "Lengths always matched",
    "auto_stop": "Never paused",
    "cookies_unreadable": "Browser login always readable",
    "bot_check": "No “not a bot” checks",
    "rate_limited": "Never asked to slow down",
    "refused": "No refused requests",
    "premium_missing": "Premium formats always there",
}
SIGNAL_BAD = {
    "login_failed": "Login failed",
    "search_failed": "Search failed",
    "download_rejected": "Download refused",
    "preview_only": "Preview-only file",
    "duration_mismatch": "Length didn't match",
    "auto_stop": "Paused",
    "cookies_unreadable": "Browser login not readable",
    "bot_check": "“Not a bot” check",
    "rate_limited": "Asked to slow down",
    "refused": "Request refused",
    "premium_missing": "Premium formats missing",
}
# The signs that say "too fast", as the suggestion line names them: (one, many with {n}). A failed login or an
# unreadable browser login is an account problem, not a pace one: not in this table, so no suggestion for those.
PACE = {
    "download_rejected": ("refused 1 download", "refused {n} downloads"),
    "search_failed": ("failed 1 search", "failed {n} searches"),
    "preview_only": ("sent 1 preview-only file", "sent {n} preview-only files"),
    "bot_check": ("asked once whether you're a bot", "asked {n} times whether you're a bot"),
    "rate_limited": ("asked once to slow down", "asked {n} times to slow down"),
    "refused": ("refused 1 request", "refused {n} requests"),
    "auto_stop": ("made Discjockey pause once", "made Discjockey pause {n} times"),
}


def verdict_title(level: int) -> str:
    """The verdict's title for a level of the assessment (clamped to 1..5)."""
    return VERDICT[min(5, max(1, round(level)))][0]


def verdict_sub(level: int) -> str:
    """What the verdict means, for a level of the assessment (clamped to 1..5)."""
    return VERDICT[min(5, max(1, round(level)))][1]


def card_status_text(paused: bool, new_warnings: int, warnings: int) -> str:
    """A service card's state: paused today, new warnings, else all good (warnings already seen keep it good and say how
    many)."""
    if paused:
        return "Paused today"
    if new_warnings:
        return plural(new_warnings, "1 new warning", "{n} new warnings")
    if warnings:
        return f"All good · {warnings} seen"
    return "All good"


def today_line(limit: int, carry_over: int, extra: int) -> str:
    """Where today's allowance comes from: "60 + 20 carried over", "60 + 10 extra", "60 a day"."""
    adds = ([f"{carry_over} carried over"] if carry_over else []) + ([f"{extra} extra"] if extra else [])
    return " + ".join([str(limit), *adds]) if adds else f"{limit} a day"


def percent_text(share: float | None) -> str:
    """A share (0 to 1) as people read it: "82 %", "—" when it isn't known. A half rounds up (Python's `round` does
    not), and "0 %" and "100 %" are said only of none and of all: 99.6 % is "99 %", 0.3 % is "1 %"."""
    if share is None:
        return NO_VALUE
    whole = math.floor(share * 100 + 0.5)
    if 0 < share < 1:
        whole = min(max(whole, 1), 99)
    return f"{whole} %"


def _no_share_line(tracks: int, checked: int) -> str | None:
    """Why there is no lossless share to say something about; None when there is one."""
    if not tracks:
        return "lossless · no tracks yet"
    return None if checked else "lossless · none checked yet"


def _not_found(missing: int) -> str:
    """" · 3 not found" after the words about playlist songs, which count those without a file; "" with none."""
    return f" · {count(missing)} not found" if missing else ""


def health_line(lossless: int, checked: int, tracks: int, missing: int) -> str:
    """The line under the Dashboard's lossless share: "lossless · 1 of 3 tracks · 1 not found". `tracks`: the songs in
    playlists; `checked`: those whose sound is checked, which the share is of; `missing`: not found, among them."""
    return _no_share_line(tracks, checked) or (
        f"lossless · {count(lossless)} of {plural(checked, '1 track', '{n:,} tracks')}{_not_found(missing)}")


def folder_count(tracks: int, share: float | None) -> str:
    """A playlist folder's number column on the Dashboard: "49 · 82 %", "empty"."""
    return f"{count(tracks)} · {percent_text(share)}" if tracks else "empty"


def folder_tip(name: str, tracks: int, share: float | None, missing: int) -> str:
    """A playlist folder's tooltip on the Dashboard: "Hard_Bounce · 49 tracks · 82 % lossless · 1 not found"."""
    if not tracks:
        return f"{name} · empty"
    said = "none checked yet" if share is None else f"{percent_text(share)} lossless"
    return f"{name} · {plural(tracks, '1 track', '{n:,} tracks')} · {said}{_not_found(missing)}"


def day_limit_text(names: Sequence[str], allowance: int) -> str:
    """The limit under the day card: "Qobuz · 80 today", "Both accounts · 70 today". `names`: the accounts that count
    (`views.day_limit`: one, or the two logged-in ones without Qobuz); `allowance`: the whole bar's sum."""
    return f"{names[0] if len(names) == 1 else 'Both accounts'} · {allowance:,} today"


def day_limit_tip(accounts: Sequence[Mapping]) -> str:
    """Where that sum comes from, a line for each account that counts: "Qobuz: 60 + 20 carried over"."""
    return "\n".join(f"{a['name']}: {today_line(a['limit'], a['carry_over'], a['extra'])}" for a in accounts)


def last_download(iso: str | None, today: str) -> str | None:
    """"last download 21:47" (today) or "last download 18 Oct" (another day); None before the first."""
    if iso is None:
        return None
    same_day = _local(iso).date().isoformat() == today
    return f"last download {clock(iso) if same_day else day_month(iso, today)}"


def backlog_unit(count: int | None) -> str:
    """The unit of the backlog's number: "track", "tracks"; none when the number is not known."""
    if count is None:
        return ""
    return "track" if count == 1 else "tracks"


def backlog_line(behind: str | None, count: int, fits_today: bool | None, days: int | None, limit: int) -> str:
    """When the backlog is done: "Qobuz sets the pace" behind an account, "Nothing waiting to download", "done today",
    or "about 3 days at 60 a day"."""
    if behind:
        return f"{behind} sets the pace"
    if not count:
        return "Nothing waiting to download"
    if fits_today:
        return "done today"
    return f"about {days_count(days or 0)} at {limit} a day"


def day_label(day: str, last: bool) -> str:
    """A day under the 14-day chart: "today", else the day of the month."""
    return "today" if last else str(date.fromisoformat(day).day)


def day_tooltip(day: str, used: int, zone: str, today: str) -> str:
    """A bar of the chart: "18 Oct · 3 downloads · careful" (no zone for a day without downloads)."""
    return f"{day_month(day, today)} · {downloads_count(used)}" + (f" · {zone}" if used else "")


def signal_title(kind: str, ok: bool) -> str:
    """A warning-sign row's title: what the kind says when nothing happened (`ok`) or when it did."""
    return (SIGNAL_OK if ok else SIGNAL_BAD)[kind]


def signal_latest(time: str, message: str, today: str) -> str:
    """The latest sign of a kind: "18 Oct 21:54 · <message>"."""
    return f"{day_month(time, today)} {clock(time)} · {message}"


def clears_text(days: int) -> str:
    """When a sign leaves the 14 days: "clears tomorrow", "clears in 9 days"."""
    return "clears tomorrow" if days <= 1 else f"clears in {days} days"


def watched_text(titles: list[str]) -> str:
    """What Discjockey watches, for the all-quiet card: the kinds' titles joined, ending with a full stop."""
    return " · ".join(titles) + "."


def limit_suggestion(name: str, kind: str, n: int) -> str:
    """"Qobuz refused 2 downloads this week." for `n` new signs of a pace kind."""
    return f"{name} {plural(n, *PACE[kind])} this week."


def instead_of(was: str) -> str:
    """What a what-if number replaces: "instead of 3 days"."""
    return f"instead of {was}"


def extra_label(amount: int) -> str:
    """An amount of the "Extra just for today" control: "None" for 0, else "+5"."""
    return f"+{amount}" if amount else "None"


def zone_range(zone: dict, first: bool, last: bool) -> str:
    """The limits a zone covers, for the scale under the slider: "≤ 40", "41–60", "> 100"."""
    if first:
        return f"≤ {zone['to']}"
    if last:
        return f"> {zone['from'] - 1}"
    return f"{zone['from']}–{zone['to']}"


def day_unit(n: int) -> str:
    """The unit beside a number of days: "day", "days"."""
    return "day" if n == 1 else "days"


def days_to_load_text(behind: str | None) -> str:
    """Why there is no number of days to load: "set by Qobuz" behind an account, else "nothing to load"."""
    return f"set by {behind}" if behind else "nothing to load"


# --- Playlists (phase 6, V6.10) ---
PLAYLIST_OFF_LINE = "switched off · files stay"
PLAYLIST_NOT_READ = "not read yet"
# What a listed line says while the Settings choice it needs is off, by that choice's `SettingKey`
NEEDS_SETTING_LINE = {"read_liked_music": "Liked music is off in Settings"}
TIDY_NO_PLAYLISTS = "Add a playlist first."
PLAYLIST_NEVER_NOTE = "never download"
PLAYLIST_NOT_DOWNLOADED = "not downloaded yet"


def playlist_owner(info: Mapping) -> str:
    """Whose a playlist is, as its line says it: "yours", "collaborative", else the owner's name (empty when the name
    already says it)."""
    if info["yours"]:
        return "yours"
    return "collaborative" if info["collaborative"] else info["owner_name"]


def playlist_info_line(row: Mapping) -> str:
    """The line of a playlist that is switched on (a row or an added playlist: `needs_setting` and `info`): what the
    Settings choice it needs says, "not read yet", the service's hint for a playlist it won't show, else its name and
    owner (`"Name" · yours`; the owner is left out when empty)."""
    if row.get("needs_setting"):
        return NEEDS_SETTING_LINE[row["needs_setting"]]
    info = row.get("info")
    if not info:
        return PLAYLIST_NOT_READ
    if not info["readable"]:
        return info["hint"]
    return " · ".join(part for part in (f'"{info["name"]}"', playlist_owner(info)) if part)


def playlist_setup_line(row: Mapping) -> str:
    """Setup's line for a saved row: "switched off · files stay" when it is off, else its info line and, for a playlist
    that was read, can be read, needs no setting and has a count, its tracks (`"Name" · yours · 24 tracks`)."""
    if not row["enabled"]:
        return PLAYLIST_OFF_LINE
    line = playlist_info_line(row)
    info, tracks = row.get("info"), row.get("tracks")
    if row.get("needs_setting") or not info or not info["readable"] or tracks is None:
        return line
    return f"{line} · {tracks_count(tracks)}"


def playlist_lossless(quality: Mapping) -> str | None:
    """"1 of 4 lossless" over a row's five quality counts; None while it counts no track."""
    n = sum(quality[k] for k in ("lossless", "good_lossy", "weak", "fake", "missing"))
    return f"{quality['lossless']} of {n} lossless" if n else None


def playlist_track_note(badge: bool, never: bool, downloaded: bool) -> str | None:
    """A playlist track's note when it shows no quality badge: "never download" when the user left it out, else
    "not downloaded yet" while it has no file; None with a badge, or with a file the quality is not known of."""
    if badge:
        return None
    if never:
        return PLAYLIST_NEVER_NOTE
    return None if downloaded else PLAYLIST_NOT_DOWNLOADED


def overlap_hint(go_to: list[Mapping]) -> str:
    """Where an overlap card's tracks land: "lands in H" for one folder, else "1 in H · 2 in P"."""
    if len(go_to) == 1:
        return f"lands in {go_to[0]['to']}"
    return " · ".join(f"{g['count']} in {g['to']}" for g in go_to)


def playlists_count(n: int) -> str:
    """"1 playlist", "1,240 playlists"."""
    return plural(n, "1 playlist", "{n:,} playlists")


def overlap_unit(n: int) -> str:
    """The unit beside the count of tracks that are in several playlists: "track", "tracks"."""
    return plural(n, "track", "tracks")


def overlap_text(n: int) -> str:
    """What the count of tracks in several playlists is of: said once there are some, "downloaded once" being what the
    overlap means for the files."""
    return "in several playlists, downloaded once" if n else "in several playlists"


PLAYLIST_REMOVE_TITLE = "Remove this playlist from Discjockey?"
PLAYLIST_REMOVE_LABEL = "Remove"
PLAYLIST_READ_LIKED = "Discjockey reads it through your YouTube login"
PLAYLIST_READ_OTHER = "Discjockey can read this playlist"


def playlist_remove_body(folder: str) -> str:
    """What a removed playlist leaves behind: its files, in the folder the list has saved for it."""
    return f"Its files stay in Library/{folder}."


def playlist_found_line(service_name: str, owner: str, tracks: int | None) -> str:
    """The found card's line for an added playlist: "Qobuz · Example Curator · 18 tracks" (the service, the owner and
    the track count; a part that is not known, an empty `owner` or no `tracks`, is left out)."""
    parts = (service_name, owner, "" if tracks is None else tracks_count(tracks))
    return " · ".join(part for part in parts if part)


def playlist_read_line(liked: bool) -> str:
    """What reading a found playlist takes: Liked music goes through the YouTube login, any other is just read."""
    return PLAYLIST_READ_LIKED if liked else PLAYLIST_READ_OTHER


def tracks_move(n: int) -> str | None:
    """The head of the tracks that land in another folder later: "1 track moves" / "7 tracks move"; None when none."""
    return plural(n, "1 track moves", "{n} tracks move") if n else None


# --- What a playlist change says (phase 6, V6.10): the heads of the change panel and of an undo ---
SAVE_HEADLINE = "{n} files would sit in a different folder"
SAVE_HEADLINE_ONE = "1 file would sit in a different folder"
SWITCH_OFF_HEADLINE = "Left out of the sync, its files stay"
UNKNOWN_HEADLINE = "Discjockey hasn't read the new playlist yet"
NO_CHANGE_HEADLINE = "Nothing changes in your library"
CHECK_NO_DOWNLOADS = "No downloads, no Qobuz quota used"
CHECK_NOTHING_DELETED = "Nothing is deleted"
CHECK_NEXT_SYNC = "Happens at the next sync, not right away"
CHECK_CHOICE = "Files move only if you choose to"
CHECK_UNDO = "Moves can be undone on this page"


def save_headline(n: int) -> str:
    """The head of the files a save would put in another folder: "3 files would sit in a different folder"."""
    return plural(n, SAVE_HEADLINE_ONE, SAVE_HEADLINE)


def tracks_will(n: int) -> str:
    """The start of a sentence about tracks without a file that change folder: "1 track will", "3 tracks will"."""
    return plural(n, "1 track will", "{n} tracks will")


def rename_headline(n: int) -> str:
    """A rename that moves no file: where its tracks without a file go."""
    return f"{tracks_will(n)} go to the new folder name"


def reroute_headline(n: int, route: tuple[str, str] | None) -> str:
    """Tracks without a file that land in another folder: by the one `route` (from, to) they all take, else "another
    folder"."""
    if route is None:
        return f"{tracks_will(n)} go to another folder"
    return f"{tracks_will(n)} go to {route[1]} instead of {route[0]}"


def add_headline(n: int, days: int) -> str:
    """New downloads and how long they take at the current limit: "3 new downloads, about 2 days at the current limit"."""
    return f"{plural(n, '1 new download', '{n} new downloads')}, about {plural(days, '1 day', '{n} days')} at the current limit"


def check_downloads(n: int) -> str:
    """The checklist line for a change that downloads: how many, and that they count toward the Qobuz limit."""
    return f"{plural(n, '1 download', '{n} downloads')}, counted toward your Qobuz limit"


def checklist_text(lines: list[str]) -> str:
    """The checklist as the one sentence behind the "What this change keeps safe" tip: its lines, each ending in a
    full stop."""
    return ". ".join(lines) + "."


def unknown_text(unknown: list[str]) -> str | None:
    """The playlists a change names that Discjockey has not read yet, on one line; None when there are none."""
    return " · ".join(unknown) if unknown else None


def folders_change(n: int) -> str | None:
    """The head of the folders a change alters: "1 folder changes" / "{n} folders change"; None when none."""
    return plural(n, "1 folder changes", "{n} folders change") if n else None


def undo_going(going: int, total: int) -> str:
    """The head of an undo's rows: how many of them go back ("2 of 3 go back")."""
    return f"{going} of {total} go back"


# --- Accounts and the source ladder (phase 6, V6.11) ---

SITE = {"youtube": "YouTube", "soundcloud": "SoundCloud"}  # where a sentence talks about its login ("the YouTube login")
PLAN = {"youtube": "Premium", "soundcloud": "Go+"}  # the plan's name ("with Premium")
WHAT_IT_GIVES = {"qobuz": "lossless for most songs", "youtube": "about 256 kbps instead of 130",
                 "soundcloud": "about 256 kbps instead of 130"}  # what a login gives, while it isn't set up
GAIN_KBPS = {"with": 256, "without": 130}  # a stream's quality with an account and without one
SIGN_IN_MINUTES = 10  # how long a sign-in through the browser waits for the login
SIGN_OUT_BODY = ("Discjockey forgets which browser holds the login. Downloads use the free streams until you sign in "
                 "again; your browser stays signed in.")
SIGN_OUT_LABEL = "Sign out"


def _join(*parts: str | None) -> str:
    return " · ".join(p for p in parts if p)


def _capital(text: str) -> str:
    return text[:1].upper() + text[1:]


def browser_label(browser_name: str, profile_name: str | None) -> str:
    """"Chrome (DJ)": the browser, with the profile's name when there is one to tell apart."""
    return f"{browser_name} ({profile_name})" if profile_name else browser_name


def _checked(rung: Mapping, today: str | None) -> str:
    """"checked today" / "checked 21 Oct" for a saved check; "" without one, and without a `today` (the panel's title
    never says when)."""
    at = (rung.get("last_check") or {}).get("at")
    if not at or today is None:
        return ""
    return "checked today" if at[:10] == today else f"checked {day_month(at, today)}"


class Said(NamedTuple):
    """A source's state in three forms (and whether it is not set up at all, which the row and the compact card say
    differently: what the login would give)."""
    row: str  # the Settings row's line
    title: str  # the panel's headline
    sub: str | None  # its second line; None for none
    unset: bool = False  # the source is not set up


def _account_said(service: str, rung: Mapping, today: str | None) -> Said:
    """The state of a YouTube or SoundCloud account in its three forms."""
    where = browser_label(rung["browser_name"], rung["profile_name"]) if rung["browser_name"] else None
    via = f"via {where}" if where else None
    check = rung["last_check"] or {}
    kbps = f"{check['kbps']} kbps" if check.get("kbps") else None
    checked = _checked(rung, today)
    state = rung["state"]
    if state == "on":
        return Said(_join(via, kbps, checked), f"Signed in {via}" if via else "Signed in", _join(kbps, checked) or None)
    if state == "no_premium":
        if service == "youtube":  # kept only to read Liked music: nothing here works as a Premium account would
            return Said("no Premium · signed in for your Liked music", "Signed in, no Premium",
                        f"Reads your Liked music; downloads stay at about {GAIN_KBPS['without']} kbps")
        return Said("signed in · Go+ not confirmed", "Signed in · Go+ not confirmed",
                    _join("Discjockey still downloads with it", checked))
    if state == "unreadable":
        text = f"can't read the login in {rung['browser_name'] or 'the browser'}"
        return Said(text, _capital(text), checked or None)
    if state == "paused":
        return Said("paused today", "Paused today", f"Signed in {via}" if via else None)
    if state == "used_up":
        return Said("today's downloads used up", "Today's downloads used up", f"Signed in {via}" if via else None)
    if not rung["browser"]:
        return Said("not set up", "Not set up yet", None, unset=True)
    in_browser = f" in {rung['browser_name']}" if rung["browser_name"] else ""
    text = f"not signed in any more{in_browser}"
    return Said(text, _capital(text), checked or None)


def _qobuz_said(rung: Mapping, today: str | None) -> Said:
    """The state of Qobuz in the same forms."""
    checked = _checked(rung, today)
    state = rung["state"]
    if state == "on":
        return Said(_join("signed in", checked), "Signed in", checked or None)
    if state == "skipped":
        return Said("left out", "Left out", "Discjockey starts at the other sources")
    if state == "paused":
        return Said("paused today", "Paused today", "Signed in")
    if state == "used_up":
        return Said("today's downloads used up", "Today's downloads used up", "Signed in")
    if rung["last_check"] and not rung["last_check"]["ok"]:
        return Said("Qobuz didn't accept the login", "Qobuz didn't accept the login", checked or None)
    return Said("not set up", "Not set up yet", None, unset=True)


def _said(service: str, rung: Mapping, today: str | None) -> Said:
    return _qobuz_said(rung, today) if service == "qobuz" else _account_said(service, rung, today)


def account_row(service: str, rung: Mapping, today: str) -> str:
    """The state of a download source as Settings' row says it ("via Chrome (DJ) · 256 kbps · checked today"); a login
    not set up says what it would give ("not set up · about 256 kbps instead of 130"). `rung`: the DownloadsAccount
    or DownloadsViewQobuz as built."""
    said = _said(service, rung, today)
    return f"not set up · {WHAT_IT_GIVES[service]}" if said.unset else said.row


def account_title(service: str, rung: Mapping) -> str:
    """The state in the panel's headline ("Signed in via Chrome (DJ)"); the dates stay in the sub line."""
    return _said(service, rung, None).title


def account_sub(service: str, rung: Mapping, today: str) -> str | None:
    """The quieter second line under the panel's headline ("256 kbps · checked today"); None without one."""
    return _said(service, rung, today).sub


def account_compact(service: str, rung: Mapping, today: str) -> str:
    """Setup's compact card head: the state when there is one, else what the login gives."""
    said = _said(service, rung, today)
    return WHAT_IT_GIVES[service] if said.unset else said.row


def gain_line(service: str, downloads: Mapping) -> str | None:
    """What the source brought in, from the library numbers; None when it brought none."""
    if service == "qobuz":
        tracks = downloads["qobuz"]["tracks"]
        return f"{count(tracks)} of your tracks came from Qobuz." if tracks > 0 else None
    free = downloads["library"]["free"]
    return (f"{count(free)} of your tracks came from free streams at about {GAIN_KBPS['without']} kbps."
            if free > 0 else None)


def gain_caption(service: str) -> str:
    """What an account lifts a stream's quality from ("with Premium · about 130 without")."""
    return f"with {PLAN[service]} · about {GAIN_KBPS['without']} without"


def gain_without_share() -> int:
    """The free stream's bar against the account's, as a whole percent (the Premium bar is the full 100)."""
    return int(GAIN_KBPS["without"] * 100 / GAIN_KBPS["with"] + 0.5)


def qobuz_share_text(total: int) -> str:
    """The label of Qobuz's stat card: what share of the library is lossless from Qobuz, of how many tracks."""
    return f"lossless from Qobuz · of {count(total)}" if total else "lossless from Qobuz · 16-bit AIFF"


def sign_out_title(service: str) -> str:
    """The question before a login is forgotten."""
    return f"Sign out of {SERVICE_TITLES[service]}?"


def _chip_state_words(service: str, state: str) -> str:
    return {"on": "signed in", "no_premium": f"{PLAN[service]} not confirmed",
            "paused": "paused today, see Download limits", "used_up": "used up today, see Download limits",
            "unreadable": "the login can't be read"}.get(state, "not set up")


def ladder_chip_label(service: str, state: str) -> str:
    """An account chip's state in words, for screen readers and its tooltip ("YouTube Premium: signed in")."""
    return f"{SERVICE_TITLES[service]}: {_chip_state_words(service, state)}"


def _qobuz_rung_text(state: str, compact: bool) -> str:
    if state == "on":
        return "signed in"
    if state in ("paused", "used_up"):
        what = "paused today" if state == "paused" else "used up today"
        return what if compact else f"signed in · {what}"
    return "not used" if state == "skipped" else "not signed in"


def _premium_rung_text(ladder: Mapping, compact: bool) -> str:
    accounts = ("youtube", "soundcloud")
    on = [a for a in accounts if ladder[a] == "on"]
    if len(on) == 2:
        return "through Premium and Go+" if compact else f"through {SERVICE_TITLES['youtube']} and {SERVICE_TITLES['soundcloud']}"
    if on:
        return f"through {SERVICE_TITLES[on[0]]}"
    if ladder["accounts"]:
        return "Go+ not confirmed" if compact else "through SoundCloud · Go+ not confirmed"
    for a in accounts:
        state = ladder[a]
        if state in ("paused", "used_up"):
            what = "paused today" if state == "paused" else "used up today"
            return f"{SITE[a] if compact else SERVICE_TITLES[a]} {what}"
        if state == "unreadable":
            return f"can't read the {SITE[a]} login"
    return "needs Premium or Go+" if compact else f"needs {SERVICE_TITLES['youtube']} or {SERVICE_TITLES['soundcloud']}"


def ladder_rung_text(rung: str, ladder: Mapping, compact: bool) -> str:
    """The line under a rung's name, in the full ladder and in the compact one. `ladder`: each source's state as the
    ladder sees it (an account that is no download account is `off`) and `accounts`, whether the Premium rung is lit."""
    if rung == "qobuz":
        return _qobuz_rung_text(ladder["qobuz"], compact)
    if rung == "premium":
        return _premium_rung_text(ladder, compact)
    if rung == "own":
        return "no login needed" if compact else "SoundCloud download button · no login needed"
    return "the last resort" if compact else "YouTube Music, SoundCloud, YouTube · the last resort"


def ladder_line(ladder: Mapping) -> str:
    """The one line under the ladder: what this setup means (exactly four sentences)."""
    qobuz = ladder["qobuz"] in ("on", "paused", "used_up")  # paused or used up, it comes back by itself
    if qobuz and ladder["accounts"]:
        name = SERVICE_TITLES["youtube" if ladder["youtube"] == "on" else "soundcloud"]
        return f"Songs Qobuz doesn't have come in at about {GAIN_KBPS['with']} kbps through {name}."
    if qobuz:
        return f"Songs Qobuz doesn't have come from free YouTube at about {GAIN_KBPS['without']} kbps."
    if ladder["accounts"]:
        return "Without Qobuz nothing comes in lossless, except the artists' own files."
    return f"Without Qobuz or an account, most songs come in at about {GAIN_KBPS['without']} kbps."


# the Chromium browsers macOS asks a keychain question about, with the name in that question
CHROMIUM = {"chrome": "Chrome", "brave": "Brave", "edge": "Microsoft Edge"}
NO_READABLE_BROWSER = "No browser Discjockey can read is on this Mac."
INSTALL_HINT = "Install Chrome or Firefox, sign in there, then look again."
SIGN_IN_NOTICED = "Discjockey notices the login by itself."  # said after what Sign in does: nothing to click afterwards


def or_list(names: list[str]) -> str:
    """"A, B or C": the names a sentence lists."""
    if len(names) <= 1:
        return names[0] if names else ""
    return f"{', '.join(names[:-1])} or {names[-1]}"


def login_offer_text(service: str, offer: Mapping) -> str:
    """The sentence of a login the panel offers (`offer`: kind, browser, browser_name, profile_name, searched,
    needs_full_disk_access): found ("Found your YouTube login in Chrome (DJ)."), none ("No YouTube login in Chrome,
    Firefox or Safari.") or one macOS keeps shut."""
    where = offer["browser_name"]
    if offer["kind"] == "found":
        return f"Found your {SITE[service]} login in {browser_label(where, offer['profile_name'])}."
    if offer["kind"] == "unreadable":
        return "macOS didn't let Discjockey read Safari's logins." if offer["needs_full_disk_access"] \
            else f"macOS didn't let Discjockey read {where}'s login."
    if not offer["browser"]:
        return NO_READABLE_BROWSER
    return f"No {SITE[service]} login in {or_list(offer['searched'] or [where or ''])}."


def login_offer_hint(service: str, offer: Mapping, default_name: str | None) -> str | None:
    """The quieter line under an offer: what Use it does for a found one (it checks one song), what Sign in does for a
    none offer (the default browser's form only without a profile; it notices the login by itself), what to do for one
    macOS keeps shut (`offer`: kind, browser, browser_name, profile_name, needs_full_disk_access)."""
    if offer["kind"] == "found":
        return f"Use it, and Discjockey checks one song for the {GAIN_KBPS['with']} kbps."
    if offer["kind"] == "unreadable":
        return "Turn on Discjockey under Full Disk Access, then come back." if offer["needs_full_disk_access"] \
            else "Use this login again and click Always Allow."
    if not offer["browser"]:
        return INSTALL_HINT
    if not offer["browser_name"]:
        return None
    where = browser_label(offer["browser_name"], offer["profile_name"])
    opens = f"Sign in opens {SITE[service]} in {where}"
    opens += ", your default browser." if offer["browser_name"] == default_name and not offer["profile_name"] else "."
    return f"{opens} {SIGN_IN_NOTICED}"


def keychain_hint(browser: str | None, checked_before: bool) -> str | None:
    """The one-line warning before the first check of a Chromium browser; None for Safari and Firefox, and once that
    browser has been checked before (macOS asked already)."""
    name = CHROMIUM.get(browser or "")
    if not name or checked_before:
        return None
    return f"macOS will ask about “{name} Safe Storage” once. Click Always Allow."


def login_choice_label(browser_name: str, profile_name: str | None) -> str:
    """A row of the browser menu: "Chrome · DJ" (the profile only for a browser with several)."""
    return _join(browser_name, profile_name)


def login_choice_note(no_access: bool, signed_in: bool, default: bool) -> str | None:
    """The mark on a row of the browser menu; the first that applies: needs Full Disk Access, signed in, default
    browser."""
    if no_access:
        return "needs Full Disk Access"
    if signed_in:
        return "signed in"
    return "default browser" if default else None


def sign_in_phase(phase: str, browser_name: str) -> str:
    """Where a sign-in through the browser stands: `waiting` for the login, or `checking` it."""
    return f"Waiting for your sign-in in {browser_name}…" if phase == "waiting" else "Checking one song…"


def sign_in_hint(phase: str) -> str | None:
    """The quieter line under a sign-in phase: while it waits, where to sign in and for how long Discjockey watches;
    None while it checks."""
    if phase != "waiting":
        return None
    return f"Use the window that just opened to sign in. Discjockey keeps watching for {SIGN_IN_MINUTES} minutes."


# --- Settings (phase 6, V6.11) ---

TOOL_PURPOSE = {"ffmpeg": "converts files to AIFF", "ffprobe": "checks length and quality (comes with ffmpeg)",
                "deno": "helps with YouTube downloads"}  # what each program does for Discjockey
LIKED_NO_LOGIN = "Sign in to YouTube first"  # the Liked music switch's sub line while no YouTube login is saved
LIKED_USES_LOGIN = "uses your YouTube login"
AUTO_UPGRADE_LINE = {True: "Automatic at the end of each sync",
                     False: "Off: upgrades wait for you in To-do"}  # Settings' Upgrades row, by the switch
TOOLS_BACK_BODY = ("Use this when downloads got worse after the last update. Discjockey uses the earlier version once "
                   "you open it again.")  # the question before Go back puts the earlier yt-dlp in place
TOOLS_BACK_LABEL = "Go back"
UPDATE_UP_TO_DATE = "Up to date"  # the About panel's word for an app that is the newest
SPOTIFY_NOTE = {  # the line under the Spotify panel's headline: what Spotify is for, or why it is left out
    "left_out": "You chose I don't use Spotify in Setup. Connect it when a playlist of yours is on Spotify.",
    "other": "Discjockey reads your playlists from Spotify; it never changes them.",
}
REOPEN_TITLE = "Open Discjockey again"  # the card that says a yt-dlp waits for a reopen
MISSING_TOOL = "missing · {purpose}"  # Setup's line for a program that is not found
TOOL_NOT_INSTALLED = "not installed"  # a download tool or version that is not there


def short_version(v: str) -> str:
    """"1.8.0" -> "1.8" (a patch of 0 is dropped); "1.8.1" and anything that is not x.y.z stay as they are."""
    parts = v.split(".")
    if len(parts) == 3 and all(p.isascii() and p.isdigit() for p in parts) and parts[2] == "0":
        return f"{parts[0]}.{parts[1]}"
    return v


def update_about(state: str, latest: str | None) -> str | None:
    """The About row's state after the version: "up to date", "1.8 is available", or None without an answer."""
    if state == "up_to_date":
        return "up to date"
    return f"{short_version(latest)} is available" if state == "available" and latest else None


def update_panel(state: str) -> str | None:
    """The About panel's word for an answer that needs no link: "Up to date" while the app is the newest, else None."""
    return UPDATE_UP_TO_DATE if state == "up_to_date" else None


def update_link(state: str, latest: str | None, url: str | None) -> str | None:
    """The link's text while a newer version is out and its page is known ("Discjockey 1.8 is available"), else
    None."""
    if state != "available" or not latest or not url:
        return None
    return f"Discjockey {short_version(latest)} is available"


def short_path(path: str, home: str) -> str:
    """A path for the user's eyes: the home folder as `~`; a path outside it stays as it is."""
    home = home.rstrip("/")
    if home and path == home:
        return "~"
    return f"~{path[len(home):]}" if home and path.startswith(home + "/") else path


def spotify_title(state: str, user: str | None) -> str:
    """Spotify's state as its panel's headline (`user` only while connected)."""
    if state == "connected":
        return f"Connected as {user}" if user else "Connected"
    return {"left_out": "Left out", "not_connected": "Not connected"}.get(state, "Not set up")


def spotify_note(state: str) -> str:
    """The line under the Spotify panel's headline."""
    return SPOTIFY_NOTE["left_out" if state == "left_out" else "other"]


def spotify_row(state: str, user: str | None) -> str:
    """Spotify's state as Settings' row says it."""
    if state == "connected":
        return f"connected as {user}" if user else "connected"
    return {"left_out": "left out", "not_connected": "not connected"}.get(state, "not set up")


def _music_row(facts: Mapping) -> str:
    if facts["state"] == "ok" and facts["path"]:
        return short_path(facts["path"], facts["home"])
    return "not found" if facts["state"] == "missing" else "not chosen"


def _programs_row(facts: Mapping) -> str:
    return f"{', '.join(facts['missing'])} missing" if facts["missing"] else "all there"


def _about_row(facts: Mapping) -> str:
    return _join(facts["version"], facts["about_text"])


def _reports_row(facts: Mapping) -> str:
    return _reports_phrase(facts["count"])


def _reports_phrase(reports: int) -> str:
    return "no reports yet" if reports == 0 else "1 sync report" if reports == 1 else f"{count(reports)} sync reports"


def reports_text(reports: int) -> str:
    """The Reports panel's headline, the row's words with a capital: "No reports yet", "1 sync report", "1,240 sync
    reports"."""
    phrase = _reports_phrase(reports)
    return phrase[0].upper() + phrase[1:]


def settings_row_line(row: str, facts: Mapping) -> str:
    """The one line a Settings row says about its state. `facts` by row: a download source its `row_text` (E11a's, as
    sent); spotify `state`, `user`; youtube_music `liked_music`; music `state`, `path`, `home`; upgrades `auto_upgrade`;
    programs `missing` (the programs not found); about `version`, `about_text`; reports `count`."""
    if row in SERVICE_TITLES:
        return facts["row_text"]
    if row == "spotify":
        return spotify_row(facts["state"], facts["user"])
    if row == "youtube_music":
        return f"public playlists · Liked music {ON_OFF[facts['liked_music']]}"
    if row == "upgrades":
        return AUTO_UPGRADE_LINE[facts["auto_upgrade"]]
    return {"music": _music_row, "programs": _programs_row, "about": _about_row, "reports": _reports_row}[row](facts)


def liked_music_sub(can_turn_on: bool) -> str:
    """The Liked music switch's second line: what it uses, or why it can't be turned on."""
    return LIKED_USES_LOGIN if can_turn_on else LIKED_NO_LOGIN


def tool_purpose(name: str) -> str:
    """What a program does for Discjockey."""
    return TOOL_PURPOSE[name]


def tool_line(name: str, found: bool) -> str:
    """Setup's line for a program: what it does, with "missing · " in front while it isn't found."""
    return TOOL_PURPOSE[name] if found else MISSING_TOOL.format(purpose=TOOL_PURPOSE[name])


TOOLS_FIX_TEXT = "Paste the line into the Terminal app, press Return, then Check again."


def tool_value(version: str | None, source: str) -> str:
    """A download tool as the Programs card says it: "2025.10.22 (updated)", "(built in)", or "not installed"."""
    if not version:
        return TOOL_NOT_INSTALLED
    return f"{version} ({'updated' if source == 'updated' else 'built in'})"


def tools_change_lines(before: Mapping[str, str | None], after: Mapping[str, str | None]) -> list[str]:
    """What an update or a step back did, one line per tool (those of `before`, then the new ones of `after`):
    "yt-dlp 2025.1 → 2025.2", or "yt-dlp 2025.2 (already the newest)" when the version didn't change."""
    lines = []
    for name in dict.fromkeys([*before, *after]):
        was, now = before.get(name) or TOOL_NOT_INSTALLED, after.get(name) or TOOL_NOT_INSTALLED
        lines.append(f"{name} {now} (already the newest)" if was == now else f"{name} {was} → {now}")
    return lines


def reopen_text(waiting: str, quitting: bool) -> str:
    """The note while a yt-dlp waits for Discjockey to be opened again: Quit first, then (`quitting`) open it."""
    what = f"yt-dlp {waiting}"
    return f"Open Discjockey again to start using {what}." if quitting \
        else f"Quit Discjockey and open it again to start using {what}."


def tools_back_text(version: str) -> str:
    """The Go back link: which yt-dlp it goes back to."""
    return f"Go back to yt-dlp {version}"


def tools_back_title(version: str) -> str:
    """The question before Go back: which yt-dlp it goes back to."""
    return f"Go back to yt-dlp {version}?"


# --- Setup (phase 6, V6.11) ---

# why Continue is off on a step (`SetupStepRow.blocked_text`); "Your existing music" never blocks
SETUP_STEP_BLOCKED = {
    "music": "Choose your music folder first.",
    "tools": "Install the missing programs, then Check again.",
    "spotify": "Connect Spotify, or choose I don't use Spotify.",
    "downloads": "Sign in to Qobuz, or choose I don't have Qobuz.",
    "playlists": "Add a playlist first.",
}
SETUP_SPOTIFY = {  # Setup's Spotify line by state: (strong lead, rest); `connected` is built from the account
    "left_out": ("Left out.", " Connect it here or in Settings when a playlist of yours is on Spotify."),
    "not_connected": ("", "Your Spotify app is ready. Connect to log in."),
    "not_set_up": ("", "Not set up. It needs a free Spotify app, once (about 2 minutes)."),
}


def setup_step_blocked(step: str) -> str:
    """Why Continue is off on a Setup step that blocks it."""
    return SETUP_STEP_BLOCKED[step]


def setup_spotify_parts(state: str, user: str | None) -> list[TextPart]:
    """Setup's Spotify line as pieces, the strong ones marked: "Connected as dj" (just "Connected" without a name) while
    connected, "Left out." in front of what to do when it is left out, else one plain sentence."""
    if state == "connected":
        return [TextPart(text=f"Connected as {user}" if user else "Connected", strong=True)]
    lead, rest = SETUP_SPOTIFY[state]
    return ([TextPart(text=lead, strong=True)] if lead else []) + [TextPart(text=rest, strong=False)]


# --- Tidy-up (phase 6, V6.11) ---

LIBRARY_PLACE = "Library"  # the Library folder itself, where a path relative to `Library/` is ""


def library_place(folder: str) -> str:
    """A folder as the page says it: `""` (the Library folder itself) is "Library", any other is its own name."""
    return folder or LIBRARY_PLACE


def tidy_count(pairs: Sequence[tuple[str, str, int]]) -> str | None:
    """The line over the files a tidy-up or a save moves, from `(from, to, how many)` of each route in order of
    appearance, or None when no file moves. One route: "8 files move from A to B."; two or three: "2 files move: 1 from
    A to B, 1 from C to D."; more: "4 files move between 5 folders." (the folders are counted by name, once each)."""
    n = sum(files for _, _, files in pairs)
    if not n:
        return None
    verb = plural(n, "1 file moves", f"{count(n)} files move")

    def route(frm: str, to: str) -> str:
        return f"from {library_place(frm)} to {library_place(to)}"

    if len(pairs) == 1:
        return f"{verb} {route(pairs[0][0], pairs[0][1])}."
    if len(pairs) <= 3:
        return f"{verb}: " + ", ".join(f"{count(files)} {route(frm, to)}" for frm, to, files in pairs) + "."
    folders = {folder for frm, to, _ in pairs for folder in (frm, to)}
    return f"{verb} between {len(folders)} folders."


def undo_row_name(label: str, kind: str) -> str:
    """The name of a row of an undo: a folder says so ("Sets_2025, the whole folder"), a file is its "Artist - Title"."""
    return f"{label}, the whole folder" if kind == "folder" else label


# --- the tidy-up and the move log (phase 6, V6.12) ---

TIDY_EMPTY = "Every file is where the playlist order puts it."
TIDY_ONLY_YOURS = "{n} files are where you put them, not where the playlist order puts them."
TIDY_ONLY_YOURS_ONE = "1 file is where you put it, not where the playlist order puts it."
NOTHING_TO_UNDO = "Nothing left to undo"  # the Undo button's reason when no move of a batch can go back


def tidy_only_yours(n: int) -> str:
    """The tidy list's text when every file out of place is one you put there (`n` of them can be moved)."""
    return plural(n, TIDY_ONLY_YOURS_ONE, TIDY_ONLY_YOURS)


def _run_did(counts: Mapping) -> str:
    """The parts of `run_did_text`; "" when there is nothing to count."""
    parts = [f"{count(counts[key])} {key}" for key in ("added", "upgraded", "moved") if counts[key]]
    if needs := counts["needs_you"]:
        parts.append(f"{count(needs)} {'needs' if needs == 1 else 'need'} you")
    return ", ".join(parts)


def run_did_text(counts: Mapping) -> str:
    """What a run did, in one line (`views.run_counts`): "12 added, 2 upgraded, 1 moved, 3 need you"; a part with
    nothing to count is left out, and "nothing changed" stands when all are."""
    return _run_did(counts) or "nothing changed"


# the lists of a run's end screen (`views.end_lists`): the ones the report's sections don't name
NEEDS_YOU = "Needs you"
OTHER_CHANGES = "Other changes"
YOUR_MUSIC = "Your music"  # the heading of the new files that are in no playlist folder


def new_tracks(n: int) -> str:
    """"1 new track", "1,240 new tracks"."""
    return plural(n, "1 new track", "{n:,} new tracks")


def both_notes(notes: Sequence[str]) -> str:
    """The notes of the rows of one song, said as one line, each once."""
    return " · ".join(dict.fromkeys(n for n in notes if n))


# the line under a song's name on the end screen of a run, and the button beside it (`end_detail`, `views.run_detail`)
WAITS_FOR_REKORDBOX = "Waits for rekordbox to be closed"  # To-do's row says it too
WAITS_FOR_SYNC = "Waits for your next sync"
# how an upgraded song went, by the Auto-upgrade block's `how`, when the note adds nothing of its own
UPGRADED_HOW = {"new_aiff": "Now an AIFF file; rekordbox follows it", "in_place": "Same AIFF, lossless audio"}
END_FIX = "Fix"
END_REVIEW = "Review"
# the two things an upgrade's note can add, found by the constants that wrote them (`convert._result`)
_KEPT_RE = re.compile(re.escape(convert.KEPT_NOTE).replace(re.escape("{fields}"), "[^.]*?"))
_NO_TRACK_RE = re.compile(re.escape(rbstep.NO_TRACK_NOTE))
_MOVED_FROM_RE = re.compile("from Library/([^/]+)/")


def upgraded_detail(note: str, how: str | None) -> str | None:
    """The line of an upgraded song: what its note adds of its own (the edits kept in rekordbox, that the file isn't
    in the rekordbox collection), else how it went (`how`: the block's; a placement's words are its note), else None."""
    found = [m.group().removesuffix(".") for m in (p.search(note) for p in (_KEPT_RE, _NO_TRACK_RE)) if m]
    return both_notes(found) if found else UPGRADED_HOW.get(how)


def refused_detail(reason: str | None) -> str:
    """The line of a song the sync's phase refused: what stood in the way (`eligible.REASONS`), else "Couldn't go
    in"."""
    said = eligible.REASONS.get(reason) if reason else None
    return (said and said.sync_line) or report.PART_LABELS["refused"]


def sync_refused_text(reason: str) -> str:
    """To-do's line of a song the sync's phase refused (`reason`: one it records). The reason comes first: the row
    cuts the end of a long line."""
    return f"{refused_detail(reason)} · not upgraded at your sync"


def other_detail(row: Mapping, has_file: bool) -> str | None:
    """The line of a row under "Other changes": where a moved file came from, that an adopted one was found again, that
    a dropped song is in no playlist now ("the file stays" only of a song with a file: `has_file`); else the few words
    beside its badge ("a better version waits for you"), else its note."""
    section = row.get("section")
    if section == "moved":
        found = _MOVED_FROM_RE.match(row.get("note") or "")
        return f"from {found[1]}" if found else None
    if section == "adopted":
        return "found again after you moved it"
    if section == "dropped":
        return "no longer in a playlist; the file stays" if has_file else "no longer in a playlist"
    return (row.get("badge") or {}).get("line_text") or row.get("note") or None


def end_detail(part: str, row: Mapping, auto: Mapping | None, has_file: bool) -> str | None:
    """The line under a song's name on the end screen of a run; the row's `note` is the whole sentence. `part`: the
    list the row stands in, for the Auto-upgrade its part (`upgraded`, `waiting`, `refused`); `auto`: the Auto-upgrade
    block's row for the song; `has_file`: the song has a file now (`other_detail`)."""
    auto = auto or {}
    if part == "needs_you":
        return row.get("folder") or None
    if part == "upgraded":
        return upgraded_detail(row.get("note") or "", auto.get("how"))
    if part == "waiting":
        return WAITS_FOR_REKORDBOX if auto.get("reason") == "rekordbox_open" else WAITS_FOR_SYNC
    if part == "refused":
        return refused_detail(auto.get("reason"))
    if part == "other":
        return other_detail(row, has_file)
    return row.get("note") or None  # added, placed, rekordbox


def end_notes_text(key: str, n: int, name: str | None) -> str:
    """A note of the end screen of a run (`views.end_notes`, shape `EndNote`), by its `key`: `n` the songs it is about
    (`trouble`: the errors it only counts), `name` the service of a pause or a daily limit. The other notes are said in
    the words of the report: the Auto-upgrade's line, an error's note, what was said of a playlist left unread."""
    if key == "trouble":
        return plural(n, "1 more error is in the run's report", "{n:,} more errors are in the run's report")
    if key == "upgrades":
        return plural(n, "1 upgrade ready to review", "{n:,} upgrades ready to review")
    if key == "paused":
        return f"{name} was paused after {pacing.AUTO_STOP_AFTER} failed requests in a row; {waiting_text(n)}"
    if key == "limit":
        return f"The daily {name} limit was reached; {tracks_count(n)} {'waits' if n == 1 else 'wait'} for another day"
    if key == "new_since":
        return plural(n, "1 new since the check, it waits for the next sync",
                      "{n:,} new since the check, they wait for the next sync")
    if key == "checked":
        return f"{tracks_count(n)} checked, nothing better yet"
    return waiting_text(n)  # "waiting"


def section_title(section: str) -> str:
    """The title of a report section; one this version does not know is said from its key."""
    return dict(report.SECTIONS).get(section) or section.replace("_", " ").capitalize()


def history_run_text(kind: str, state: str, counts: Mapping, line: str | None) -> str:
    """A run's line in `history`: what it did, "Sync: 3 added, 1 needs you". A run that stopped or crashed is headed by
    how it ended ("Sync stopped: 3 added"), and so is one with problems that its parts don't name ("Sync finished with
    some problems"). `state`: `views.run_end`'s; `line`: the Auto-upgrade's own (`report.auto_upgrade_line`), what an
    Auto-upgrade alone did."""
    alone = kind == report.AUTO_UPGRADE_ONLY
    did = (line or "") if alone else _run_did(counts)
    names_them = bool(line) if alone else bool(counts["needs_you"])
    if state in ("stopped", "crashed") or (state == "problems" and not names_them):
        head = run_end_title(state, kind)
        return f"{head}: {did}" if did else head
    template = HISTORY_RUN.get(kind, HISTORY_RUN[report.SYNC])  # a kind this version does not know reads as a sync
    return template.format(did=did or (HISTORY_RUN_NOTHING if alone else run_did_text(counts)))


# how a run ended (`views.run_state`, `views.run_end`), by what it was
RUN_NAMES = {report.SYNC: "Sync", report.AUTO_UPGRADE_ONLY: "Auto-upgrade"}
RUN_END_TITLES = {"finished": "{run} finished", "nothing": "{run} finished",
                  "problems": "{run} finished with some problems", "stopped": "{run} stopped",
                  "crashed": "{run} didn't finish"}
RUN_NOTHING_NOTE = "Nothing changed."


def run_end_title(state: str, kind: str) -> str:
    """The headline of a run that ended: "Sync finished", "Sync stopped". `state`: `views.run_state`'s, or "nothing";
    `kind`: the report's (one this version does not know reads as a sync)."""
    return RUN_END_TITLES[state].format(run=RUN_NAMES.get(kind, RUN_NAMES[report.SYNC]))


def waiting_text(n: int) -> str:
    """"1 track waits for the next sync", "1,240 tracks wait for the next sync"."""
    return f"{tracks_count(n)} {'waits' if n == 1 else 'wait'} for the next sync"


def stopped_text(after: int | None, waiting: int) -> str:
    """What a stop left behind. `after`: the songs the run had done (`views.stopped_after`, None when not known);
    `waiting`: those the next sync takes up (`views.still_waiting`)."""
    if after is None:
        when = ""
    elif after == 0:
        when = " before the first track"
    else:
        when = f" after {tracks_count(after)}"
    rest = waiting_text(waiting) if waiting else "the next sync continues"
    return f"Stopped by you{when}. Nothing is half done; {rest}."


def run_when(iso: str, today: date) -> str:
    """When a batch started, in few words: "Today 21:47", "Yesterday 21:47", else "Mon 13 Oct" ("Mon 13 Oct 2025" in
    another year than `today`'s). The stored time is read as the local clock (`_local`)."""
    at = _local(iso)
    clock_time = at.strftime("%H:%M")
    if at.date() == today:
        return f"Today {clock_time}"
    if at.date() == today - timedelta(days=1):
        return f"Yesterday {clock_time}"
    return f"{DAY_NAMES[at.weekday()]} {day_month(at.date().isoformat(), today.isoformat())}"


def undo_confirm(n: int) -> str:
    """The confirm button of an undo that puts `n` files back: "Move 2 files back"."""
    return plural(n, "Move 1 file back", "Move {n} files back")


# --- Watched folders and import (phase 6, V6.11) ---

# the music folder's questions (`check_music_folder`'s `confirm`; `setup music --dry-run` says OTHER_FILES_BODY alone)
CLOSE_TITLE = "Discjockey closes to use the new folder"
CLOSE_BODY = "Your music stays where it is. To move it, move the folder in Finder first, then choose it here."
CLOSE_LABEL = "Close and use it"
OTHER_FILES_TITLE = "Use a folder with other files in it?"
OTHER_FILES_BODY = "Other files are in it. Discjockey adds its folders next to them."
OTHER_FILES_LABEL = "Use this folder"
# the one line under a checked, usable folder (`FolderCheck.line_text`), by what the folder holds
FOLDER_CHECK_LINES = {
    "new": "Discjockey makes this folder.",
    "empty": "An empty folder.",
    "discjockey_library": "Your Discjockey library is here; it is used as it is.",
    "other_files": OTHER_FILES_BODY,
}


def folder_check_line(kind: str) -> str:
    """The line under a usable folder: what is there (`kind`)."""
    return FOLDER_CHECK_LINES[kind]


def music_close_body(other: bool) -> str:
    """The body of the question before the window closes to use another music folder; `other`: the folder holds other
    files, so its sentence leads."""
    return f"{OTHER_FILES_BODY} {CLOSE_BODY}" if other else CLOSE_BODY

# the import card's lines (importer.py's progress and end; the window's `ImportProgress.text` and `ImportStatus.state_text`)
IMPORT_PHASE_LINES = {
    "scan": "Looking for music files",
    "facts": "Reading what your files are · {done} of {total}",
    "tags": "Reading tags · {done} of {total}",
    "sound": "Checking the sound · {done} of {total}",
    "link": "Linking to your playlists",
}
IMPORT_STOPPED = "Import stopped with {files} to go. It carries on where it stopped."
IMPORT_DONE = "Imported {files}."


def import_phase(phase: str, done: int, total: int) -> str:
    """The line of a running import's phase ("Reading tags · 340 of 1,500"); looking for files and linking count nothing."""
    return IMPORT_PHASE_LINES[phase].format(done=count(done), total=count(total))


def done_share(done: float, total: float | None) -> float | None:
    """How much of `total` is done, 0..1, for a bar and its percentage; None while there is no total to measure against
    (none, or 0)."""
    if total is None or total <= 0:
        return None
    return max(0.0, min(1.0, done / total))


def progress_text(done: float, total: float | None, unit: str) -> str:
    """How much of how much: "3.2 of 41.0 MB" for a download (`unit` "bytes", MB as Finder counts them), "0:05 of 3:12"
    for a conversion ("seconds"); the amount done alone while the size is unknown. A `total` that `done` has passed was
    too small (an estimate): the total is said as done, as the bar is full (`done_share`)."""
    known = total is not None and total > 0
    done = min(done, total) if known else done
    if unit == "bytes":
        return f"{done / 1e6:,.1f} of {total / 1e6:,.1f} MB" if known else f"{done / 1e6:,.1f} MB"
    return f"{song_length(done)} of {song_length(total)}" if known else song_length(done)


def seconds_left_text(seconds: float | None) -> str | None:
    """"12 s left", in whole seconds rounded up (a thousandth over is measuring noise); None when it isn't known or
    nothing is left, so no line says "0 s left"."""
    if seconds is None or seconds <= 0:
        return None
    return f"{count(max(1, math.ceil(round(seconds, 3))))} s left"


def import_share(phase: str, done: int, total: int) -> float | None:
    """How far the phase got, 0..1, for the card's bar; None while there is nothing to count (looking for files, linking,
    a phase with no files)."""
    return None if phase in ("scan", "link") else done_share(done, total)


def import_stopped(left: int) -> str:
    """What a stopped import says: the files still to go."""
    return IMPORT_STOPPED.format(files=files_count(left))


def import_done(files: int) -> str:
    """What a finished import says: the files it brought in."""
    return IMPORT_DONE.format(files=files_count(files))

IMPORT_LINK_LATER = "Your playlists couldn't be read, so the imported files are linked to them at the next sync."
IMPORT_LINK_FAILED = "Your playlists couldn't be linked yet: {reason}."  # playlists.txt or the settings need fixing


def import_link_later() -> str:
    """The end of an import whose playlists couldn't be read: its files are linked at the next sync."""
    return IMPORT_LINK_LATER


def import_link_failed(reason: str) -> str:
    """The end of an import whose playlists couldn't be linked (playlists.txt or the settings stand in the way); `reason`
    is the problem's own words, with no closing full stop."""
    return IMPORT_LINK_FAILED.format(reason=reason)


# the watched folders' rows and lists (`WatchedFolderRow`, `WatchedFolders`, `UnreadableFile`, `RemovalPreview`)
OFFLINE_WORDS = "Offline: connect the drive"  # a folder whose drive is away; also the state line of a file's picture
FOLDER_NOT_FOUND_LINE = "Folder not found: moved, renamed or deleted? Put it back or remove it here."
LIBRARY_LINE = "Always watched"
FOLDER_STATE_LINES = {"online": "Online", "offline": OFFLINE_WORDS, "missing": FOLDER_NOT_FOUND_LINE,
                      "scanning": "Checking for new files"}
FOLDER_IMPORTING = "Importing"
FOLDER_WAITING_ONE = "1 file waiting"
FOLDER_WAITING_MANY = "Importing · {n} waiting"
FOLDER_AWAY_ROW = {"offline": "{label} is offline", "missing": "{label} isn't found"}
FOLDERS_LIBRARY_ONLY = "Library only"
FOLDERS_ROW = "{folders} · {files}"
UNREADABLE_LABEL = "Couldn't read ({n})"
REMOVAL_TITLE = "Remove {name}?"
REMOVE_ROW = "Remove {label}"
REMOVAL_LABEL = "Remove folder"
REMOVAL_WHERE = "This is the folder at {where}. "


def folders_count(n: int) -> str:
    """"1 folder", "2 folders"."""
    return "1 folder" if n == 1 else f"{count(n)} folders"


def folder_state(kind: str, state: str, waiting: int) -> str:
    """A watched folder's state line. The Library is always watched; an import runs through its files, so a folder says
    how many of its own wait (never the run's numbers: the import card has those)."""
    if kind == "library":
        return LIBRARY_LINE
    if state != "importing":
        return FOLDER_STATE_LINES[state]
    if waiting <= 0:
        return FOLDER_IMPORTING
    return FOLDER_WAITING_ONE if waiting == 1 else FOLDER_WAITING_MANY.format(n=count(waiting))


def folder_label(name: str, path: str, shared: bool, home: str) -> str:
    """The folder as a sentence names it: its name, with its short path when another watched folder has the same name
    (`~/Music/Crates` and `/Volumes/Drive/Crates`)."""
    return f"{name} ({short_path(path, home)})" if shared else name


def folders_row_line(away: Mapping | None, imports: int, files: int, home: str) -> str:
    """The Settings row of the watched folders. `away`: the first import folder whose drive or folder is away, as
    `{state, name, path, shared}`, else None; `imports`: the import folders; `files`: the tracks they list."""
    if away is not None:
        label = folder_label(away["name"], away["path"], away["shared"], home)
        return FOLDER_AWAY_ROW[away["state"]].format(label=label)
    if not imports:
        return FOLDERS_LIBRARY_ONLY
    return FOLDERS_ROW.format(folders=folders_count(imports), files=files_count(files))


def unreadable_label(n: int) -> str:
    """The head of the list of files the import could not read."""
    return UNREADABLE_LABEL.format(n=count(n))


def unreadable_where(path: str, root_path: str | None, root_name: str | None, home: str) -> str:
    """Where an unreadable file is, not its name again: its folder inside the watched folder, that folder's name when the
    file lies at its top or outside it, the short path of its own folder when the watched folder is not known."""
    where = path.rsplit("/", 1)[0] if "/" in path else ""
    if root_path is None or root_name is None:
        return short_path(where, home)
    base = root_path.rstrip("/")
    if where == base or not where.startswith(base + "/"):
        return root_name
    return where[len(base) + 1:]


def remove_row_text(label: str) -> str:
    """A watched folder's Remove button, for its tooltip and screen readers: `label` is `folder_label`."""
    return REMOVE_ROW.format(label=label)


def removal_title(name: str) -> str:
    """The question before a watched folder is removed."""
    return REMOVAL_TITLE.format(name=name)


def removal_body(files: int, redownload: int, where: str | None) -> str:
    """What the removal question says: which folder it is when another has the same name (`where`, its short path), what
    goes and what stays (`removal_words`)."""
    lead = REMOVAL_WHERE.format(where=where) if where else ""
    return lead + removal_words(files, redownload)


# --- Library (phase 6, V6.1) ---

ROW_DIM_TEXT = "Not in any playlist any more"


def row_dim_text(off: bool, here: bool, playlists: int) -> str | None:
    """Why a Library row whose file is here is dimmed (`off`): its song is in no playlist any more, or only in
    switched-off ones (`playlists`: how many hold it). None otherwise: an away row and a song without a file say why
    in the Quality column."""
    if not (off and here):
        return None
    return plural(playlists, "Its playlist is switched off", "Its playlists are switched off") if playlists \
        else ROW_DIM_TEXT


def in_place(place: str | None) -> str | None:
    """After the title of a playlist's row whose file sits outside the playlist's own folder: "in Techno 2019"."""
    return f"in {place}" if place else None


def names_text(names: Sequence[str]) -> str | None:
    """The playlists that hold a song, by name; None when none does."""
    return ", ".join(names) or None


# The details of one song (V6.1)
# a fallback search is a name search, so it says the same as `name`
SOURCE_HOW = {"exact": "exact Qobuz track", "isrc": "found by ISRC", "name": "found by name",
              "fallback": "found by name", "chosen": "picked by you", "upload": "the playlist's own upload"}
QUALITY_TEXT = {"lossless": "verified lossless", "good_lossy": "lossy, hard to hear", "weak": "lossy, audible",
                "fake": "fake lossless", "missing": "no file yet"}
FILE_STATE_TEXT = {"offline": OFFLINE_WORDS, "folder_missing": "Folder not found",
                   "file_missing": "This file isn't there any more."}
# the same, short, where a list row says it in place of its quality badge (`views.away_mark`)
AWAY_TAG = {"offline": "Offline", "folder_missing": "Folder not found", "file_missing": "Missing"}
SHORT_URL_REST = 9  # characters of a link's path and query a line keeps


def source_how_text(how: str | None) -> str | None:
    """How a download's source was found, in words; None without one (a file from before it was stored, an own or bought
    file)."""
    return SOURCE_HOW.get(how)


def source_title(source: str) -> str:
    """Where a download comes from, by its full name ("YouTube Music"); a source the list lacks says its own key."""
    return SOURCE_NAMES.get(source, source)


def from_text(source: str, how: str | None) -> str:
    """Where the file of the song in work comes from and how it was found ("SoundCloud · the playlist's own upload");
    the source's name alone without a how."""
    return " · ".join(part for part in (source_title(source), source_how_text(how)) if part)


def quality_text(quality: str, label: str, checked: bool) -> str:
    """What a quality class means, beside its badge (whose label may already say "LOSSY"); `checked` False: the sound
    isn't judged yet."""
    if not checked:
        return "sound not checked yet"
    if label == "LOSSY" and quality == "good_lossy":
        return "hard to hear"
    return QUALITY_TEXT[quality]


def file_state_text(state: str) -> str | None:
    """Why a song's file isn't there; None when it is, and for a song without a file."""
    return FILE_STATE_TEXT.get(state)


def version_line(artist: str, current: bool, rejected: bool) -> str:
    """The second line of a version in "Wrong song?": its artist, then what the version is to this song."""
    notes = (artist, "current version" if current else "", "rejected before" if rejected else "")
    return " · ".join(n for n in notes if n)


def no_preview_text(source: str) -> str | None:
    """Why a version of `source` has no ▶, and why `preview` refuses it; None for the sources that can preview."""
    return "Qobuz versions have no preview." if source == "qobuz" else None


def away_tag(state: str) -> str | None:
    """`file_state_text`, short, for a list row; None when the file is there, and for a song without a file."""
    return AWAY_TAG.get(state)


def short_url(url: str | None) -> str | None:
    """A link cut short for a line ("youtube.com/watch?v=…"): the host without "www.", then the start of its path and
    query. What isn't a URL with a host stays as it is; None without one."""
    if not url:
        return None
    try:
        parts = urlsplit(url)
    except ValueError:  # a bracket that never closes, say
        return url
    if not parts.scheme or not parts.hostname:
        return url
    host = parts.hostname.removeprefix("www.")
    rest = ("" if parts.path == "/" else parts.path) + (f"?{parts.query}" if parts.query else "")
    return f"{host}{rest[:SHORT_URL_REST]}…" if len(rest) > SHORT_URL_REST else f"{host}{rest}"


# The empty states of a Library view (the window keeps its own copy of the first one, copy.ts `EMPTY`, until phase 6)
LIBRARY_NO_TRACKS = "No tracks yet. Run a sync to fill your library."
LIBRARY_GONE = {"playlist": "This playlist isn't in your list any more.",
                "folder": "This folder isn't in your library any more."}
# a playlist added since the last read, or one that read couldn't open (the header's "read 2 min ago" may stand beside it)
NOT_IN_LAST_READ = "This playlist wasn't in the last read."
NEVER_READ_BODY = "It was added since, or it couldn't be opened. Read your playlists to see its songs."
LIBRARY_EMPTY_VIEW = {"all": LIBRARY_NO_TRACKS, "unlisted": "Every track is in a playlist.",
                      "playlist": "This playlist is empty.", "folder": "No music in this folder."}


def library_empty_text(kind: str, view: str, title: str, query: str, beside: bool) -> str:
    """The headline of a view's empty state (`kind`: a `LibraryEmptyKind`). `beside`: the files of the playlist's folder
    that it doesn't hold are shown under it, so the words speak of the playlist's own songs (one line of the table)."""
    if kind == "library":
        return LIBRARY_NO_TRACKS
    if kind == "gone":
        return LIBRARY_GONE[view]
    if kind == "never_read":
        return NOT_IN_LAST_READ
    if kind == "search":
        found = f"“{query.strip()}”"
        return f"None of the playlist's songs match {found}." if beside else f"Nothing in {title} matches {found}."
    if kind == "filter":
        return "None of the playlist's songs have this quality." if beside else "No tracks with this quality here."
    return LIBRARY_EMPTY_VIEW[view]


def library_empty_body(kind: str) -> str | None:
    """The second line of a view's empty state; only a playlist that was in no read has one."""
    return NEVER_READ_BODY if kind == "never_read" else None


def also_text(folder: str, never_read: bool) -> str:
    """The hint beside "Also in this folder". Before the playlist was ever read nobody knows which of its folder's files
    it holds, so it doesn't claim they aren't in it."""
    return (f"files in {folder}, until the playlist is read" if never_read
            else f"files in {folder} that aren't in this playlist")


LIBRARY_FILTER_LABELS = {"all": "All", "lossless": "Lossless", "good_lossy": "Good lossy", "weak": "Weak", "fake": "Fake",
                         "upgrade_ready": "Upgrade ready"}  # the Library's filter strip


# A playlist song without a file: its Quality column (`wait`: "waiting" or "not_found"; `off`: its playlist is switched
# off, so nothing new downloads), the column's tooltip and the note of its details (issue 39 V6.1)
def next_try_text(next_try: str | None, today: str) -> str | None:
    """When the sync looks for a song again (`views.next_due`: an ISO day, "next_sync" or None for never) in words,
    against `today` (ISO): a day that has come counts as the next sync."""
    if next_try is None:
        return None
    if next_try == "next_sync" or next_try <= today:
        return "tried again at the next sync"
    days = (date.fromisoformat(next_try) - date.fromisoformat(today)).days
    return f"next try in {plural(days, '1 day', '{n} days')}"


SWITCHED_OFF_TIP = "Switched off: its files stay, nothing new downloads"  # why a switched-off playlist waits


def wait_text(wait: str, off: bool) -> str:
    """The Quality column of a song without a file: a song nothing usable was found for stays "NOT FOUND" in a switched
    off playlist too, only a waiting one says "Switched off"."""
    if wait == "not_found":
        return "NOT FOUND"
    return "Switched off" if off else "Waiting"


def wait_tip(wait: str, off: bool, next_try: str | None, hidden: bool, today: str) -> str:
    """The tooltip of `wait_text`: what happened, when the sync looks again and where to go meanwhile (To-do, unless the
    user hid the song there)."""
    if wait == "not_found":
        line = next_try_text(next_try, today)
        where = "You hid it from To-do." if hidden else "To-do has other ways to get it."
        return f"Nothing usable found yet{f', {line}' if line else ''}. {where}"
    return SWITCHED_OFF_TIP if off else "Downloads at the next sync"


# a song held by "Is this the same song?" (issue 39 phase 6): the tooltip of its "Waiting" and the note of its details
ASKED_WAIT_TIP = "Waits for your answer in To-do"
ASKED_NO_FILE_TEXT = "To-do asks whether a file of yours is this song. It downloads only if you answer no."


def no_file_text(wait: str, next_try: str | None, off: bool, hidden: bool, today: str) -> str:
    """The note of the details of a song without a file: what it waits for, or what the sync found, when Qobuz looks
    again and what To-do offers. A song not found that the user hid from To-do is not sent there."""
    if wait != "not_found":
        if off:
            return "Its playlist is switched off, so nothing new downloads. Switch it on in Playlists to get this song."
        return "It downloads at the next sync: from Qobuz when it has it, else from the best other source."
    again = ""
    if next_try is not None:
        due = next_try == "next_sync" or next_try <= today
        again = f" Qobuz looks again {'at the next sync' if due else 'on ' + day_month(next_try, today)}."
    where = "You hid it from To-do." if hidden else "To-do has links to buy it or get it another way."
    return f"No source had a usable copy when the sync looked.{again} {where}"


def downloaded_of(with_file: int, listed: int) -> str:
    """A read playlist's count, "13 of 18 downloaded": its songs with a file of all it lists."""
    return f"{count(with_file)} of {count(listed)} downloaded"


def folders_with_music(n: int) -> str:
    """"1 folder with music", "1,240 folders with music"."""
    return "1 folder with music" if n == 1 else f"{count(n)} folders with music"


def cutoff_label(value: str | None, fake: bool, inside: str | None) -> str:
    """What the cutoff stat card says under its number: where the highs end and what that means. A fake lossless file
    names the format it really is (`inside`, None: a format with no name)."""
    if fake:
        return f"where the highs end · a lossy file inside {f'the {inside}' if inside else 'a lossless file'}"
    return "where the highs end · lossless reaches about 22 kHz" if value else "no clear edge in the highs"


def cutoff_text(value: str | None, label: str) -> str:
    """The cutoff card as one phrase: "16.0 kHz · where the highs end · …"."""
    return f"{value} kHz · {label}" if value else label


def checked_line(lossless: int, checked: int, tracks: int, songs: Mapping | None) -> str:
    """Under the strip's lossless share: "290 of 460 checked tracks". A read playlist (`songs`: its `listed` and
    `with_file`) also says how many of its songs have a file, "9 of 13 checked · 13 of 18 downloaded". Without a share
    (no `tracks`, or none `checked` yet) the line names it: "lossless · none checked yet"."""
    line = _no_share_line(tracks, checked) or f"{count(lossless)} of {count(checked)} checked{'' if songs else ' tracks'}"
    return f"{line} · {downloaded_of(songs['with_file'], songs['listed'])}" if songs else line


_SPLIT_WORDS = {"lossless": "lossless", "good_lossy": "good lossy", "weak": "weak", "fake": "fake", "missing": "missing"}


def quality_split(by_quality: Mapping[str, int], waiting: int) -> str | None:
    """The quality bar in words, in its order: "9 lossless · 2 weak · 5 waiting" (`waiting`: songs with no file yet).
    None when the bar is empty."""
    parts = [f"{count(by_quality[q])} {word}" for q, word in _SPLIT_WORDS.items() if by_quality.get(q)]
    if waiting:
        parts.append(f"{count(waiting)} waiting")
    return " · ".join(parts) or None


def in_todo_text(in_todo: int, not_lossless: int) -> str | None:
    """Beside the strip's "Not lossless yet": how many of them are in To-do. None with none at all ("· none in To-do"
    beside a 0 says nothing)."""
    if not not_lossless:
        return None
    if in_todo == not_lossless:
        return "all in To-do"
    return f"{count(in_todo)} in To-do" if in_todo else "none in To-do"


def in_todo_tip(in_todo: int, not_lossless: int) -> str | None:
    """Why fewer of them are in To-do than are not lossless; None when all of them are."""
    if in_todo >= not_lossless:
        return None
    return (f"{count(in_todo) if in_todo else 'None'} of them in To-do: files of your own in no playlist and hidden "
            f"tracks aren't")


def _too_many_for_the_sidebar(crates: int) -> str:
    return f"{count(crates)} folders with music, too many for the sidebar"


def crates_too_many(crates: int) -> str:
    """Why a watched folder with more folders with music than the sidebar lists shows as one row, and where to choose."""
    return f"{_too_many_for_the_sidebar(crates)}: choose which to show in Settings"


def crates_too_many_note(crates: int) -> str:
    """The same on the pages that show the folder itself (the Library's folder view, Settings' switches), which lead to
    its switches: what to do there."""
    return f"{_too_many_for_the_sidebar(crates)}: switch on the ones you want there."


def bought_target(folder: str, stem: str) -> str:
    """Where a file the user buys goes, as the drop zone shows it: "Library/Techno/Artist – Title"."""
    return f"{folder}/{stem.replace(' - ', ' – ', 1)}"


# --- Browser and sidebar (phase 6, V6.2) ---
SWITCHED_OFF_DIM = "switched off"  # why a switched-off playlist's row is dimmed
NO_PLAYLIST_USES_IT = "no playlist uses it"  # a Library folder no playlist downloads into


def todo_signal(todo: int) -> str | None:
    """What To-do's page says in its tooltip, beside its name; None with nothing to do."""
    return f"{count(todo)} to look at" if todo > 0 else None


def limits_signal(warning: bool) -> str | None:
    """What Download limits' page says in its tooltip when its dot shows; None otherwise."""
    return "a warning sign to look at, or a service paused today" if warning else None


# --- the Sync switch of a playlist or folder (V6.7) ---
SWITCH_TIPS = {
    "off_on_playlists": "{name} · switched off on the Playlists page",
    "follows": "{name} · hidden, so it goes with {by}",
    "under": "{name} · left out with {by} · switch {by} on first",
    "off": "{name} · left out of the sync",
    "on": "{name} · in the sync",
    "empty": "{name} · nothing to sync",
    "locked_on": "{name} · in this sync · switch it once the sync ends",
    "locked_off": "{name} · left out of this sync · switch it once the sync ends",
}


def switch_tip(name: str, state: str, by: str | None = None) -> str:
    """What a collection's Sync switch says in its tooltip: `off_on_playlists` (the line is switched off there),
    `follows` (a crate hidden from the sidebar goes with `by`, the folder around it), `under` (`by`, a folder around it,
    is off), `off`, `on`, `empty` (on, the plan holds nothing of it) and `locked_on` / `locked_off` (a sync runs)."""
    return SWITCH_TIPS[state].format(name=name, by=by)


def switch_count_tip(name: str, tracks: int) -> str:
    """What a switch that is on says when the plan holds `tracks` of it: "Techno · 12 tracks to sync"."""
    return f"{name} · {tracks_count(tracks)} to sync"


def _away_line(state: str) -> str:
    """The tooltip line of a folder that isn't there, with its line break; empty when it is."""
    text = file_state_text(state)
    return f"\n{text}" if text else ""


def playlist_tip(name: str, service: str | None, songs: int | None, enabled: bool) -> str:
    """A playlist row's tooltip: its name, its service and songs (None: never read), and that it is switched off."""
    kind = f"{PLAYLIST_NAMES[service]} playlist · " if service else ""
    held = PLAYLIST_NOT_READ if songs is None else songs_count(songs)
    off = "" if enabled else f"\n{SWITCHED_OFF_TIP}"
    return f"{name}\n{kind}{held}{off}"


def watched_tip(place: str, files: int, shown: int, crates: int, too_many: bool, state: str) -> str:
    """A watched folder's tooltip: where it is, its tracks, how many of its `crates` are `shown` (when some are not),
    that it is away, and why it is one row when it has `too_many`."""
    line = tracks_count(files)
    if not too_many and shown < crates:
        line += f" · {count(shown)} of {count(crates)} folders shown"
    many = f"\n{crates_too_many(crates)}" if too_many else ""
    return f"{place}\n{line}{_away_line(state)}{many}"


def crate_tip(way: str, files: int, state: str, folder: str, hidden: bool, too_many: bool, crates: int) -> str:
    """A crate's tooltip: the `way` to it from its watched folder `folder`, its tracks, that the folder is away, and
    for a `hidden` one why it is not in the sidebar."""
    out = ""
    if hidden:
        out = (f"\nNot in the sidebar: {folder} has {count(crates)} folders with music" if too_many
               else "\nHidden from the sidebar: Settings brings it back")
    return f"{way}\n{tracks_count(files)}{_away_line(state)}{out}"


def library_folder_tip(name: str, files: int) -> str:
    """The tooltip of a Library folder no playlist uses."""
    return f"Library › {name}\n{tracks_count(files)} · {NO_PLAYLIST_USES_IT}"


# --- the buttons an answer offers (phase 6, `Action`, hub/actions.py) ---
MAKE_AIFF = "Make AIFF…"  # the Library view's button
MAKE_AIFF_TIP = "Make all lossless files AIFF"
RESUME_TIP = "Carry on with the files this batch left"
TRY_AGAIN = "Try again"  # the button that sends a batch's request once more (`BatchEnd.again`)


def resume_label(left: int) -> str:
    """The button that goes on with a stopped batch: "Resume · 3 left"."""
    return f"Resume · {count(left)} left"


def resume_why(stop_reason: str | None) -> str:
    """Why a command's answer names `batch resume` as what to run next: it goes on with a batch that waits, for
    `busy` once the other Discjockey is done with rekordbox."""
    return "carries on where it stopped" + (", once the other Discjockey is done" if stop_reason == "busy" else "")


def upgrade_all_label(n: int) -> str:
    """The Upgrade ready group's head button, for the `n` songs Same track can run for."""
    return f"Upgrade all · {count(n)}"


def convert_all_label(n: int) -> str:
    """The CDJ group's head button, for the `n` songs Convert can run for."""
    return f"Convert all · {count(n)}"


# a song's buttons (`track().actions`)
CONVERT_LABEL = "Convert to AIFF"
RENAME_LABEL = "Give it its clean name"
OPEN_IN_TODO = "Open in To-do"
FIND_A_VERSION = "Find a version"  # a song without a file
WRONG_SONG = "Wrong song?"         # a song with one: the same search
NONE_OF_THESE = "None of these"    # a song with one: turn its version down (`reject_current`), from that search
GET_LOSSLESS_FILE = "Get a lossless file"
PUT_FILE_BACK = "Put its file back"  # the same button for a song whose file is missing
SHOW_IN_FINDER = "Show in Finder"
HIDE = "Hide"
UNHIDE = "Unhide"
# why Convert or Rename cannot be pressed: the engine's refusals cut to what fits under a button, without "Nothing was
# changed." (the button never tried)
AIFF_UNREADABLE = "Discjockey can't open rekordbox's library yet, so it can't point your track at the file."
AIFF_CLOUD = rbstep.REFUSED["cloud"].removesuffix(" Nothing was changed.")
AIFF_NO_FREE_NAME = rbstep.NO_FREE_NAME_WORDS.removesuffix(" Nothing was changed.")
AIFF_NEW_NAME_WAITS = "{why}, so Discjockey can't point your track at the new name."  # why: rename.BLOCKED_WHY


def aiff_label(action: str | None) -> str:
    """The AIFF button's words for `TrackAiff.action`: a Rename, else a Convert (also with no step to name)."""
    return RENAME_LABEL if action == "rename" else CONVERT_LABEL


# what happens to one file of a plan (`AiffPlanItem.kind_text`, `AiffPlanKind.label`): the fixed kinds' own words
KIND_LABELS = {"flac": "FLAC → AIFF", "wav": "WAV → AIFF", "alac": "ALAC → AIFF",
               "aiff_hires": "AIFF 24-bit or above 44.1 kHz → 16-bit", "tags": "New tags", "name": "Clean name only"}


def aiff_kind_text(kind: str, format_name: str) -> str:
    """The words of a plan's `kind` (`aiff_plan.kind_of`): the fixed ones, else "{format} → AIFF" (`format_name`:
    the file's format as `cdj.format_name` says it)."""
    return KIND_LABELS.get(kind) or f"{format_name} → AIFF"


def aiff_left_title(n: int) -> str | None:
    """Over the `n` files a plan or a batch leaves: "1 left as it is", "2 left as they are"; None with none."""
    return f"{count(n)} left as {'it is' if n == 1 else 'they are'}" if n else None


# the rows of a file's AIFF card (`TrackAiff.rows`), and what an AIFF of a lossy file costs
AIFF_NOW = "Now"
AIFF_BECOMES = "Becomes"
AIFF_NAME = "Name"
AIFF_SPACE = "Space"
_AIFF_COST = "sounds the same and takes 5–10 times the space."  # what an AIFF of a lossy file is and takes
AIFF_LOSSY = f"An AIFF made from this {_AIFF_COST}"


def aiff_space_text(size: int) -> str:
    """The Space row of a Convert: the room the new file takes, and where the old one goes."""
    return f"+{convert.size_text(size)}; your original goes to Superseded/"


# the head and the button of an AIFF plan (`AiffPlan.title_text`, `sub_text`, `empty_text`, `run`)
NOTHING_TO_CHANGE = "Nothing to change: these are clean AIFFs already."
EMPTY_VIEW = "Every lossless file here is a clean AIFF already."
NOTHING_SHORT = "Nothing to change"
NOTHING_TO_RENAME = "Nothing to rename: every clean AIFF here has its clean name."
AIFF_NONE_NOW = "Nothing can be changed now."  # no file to change, but some are left out


def aiff_plan_title(scope: Mapping, waiting: int, total: int, origin: str) -> str:
    """What an AIFF plan is about: a view's "Make all lossless files AIFF", the CDJ group's files (those that wait
    included: `waiting` of them, `total` can change), else the songs asked, which To-do calls files for CDJs
    (`origin`)."""
    if scope["kind"] == "lossless":
        return MAKE_AIFF_TIP
    if scope["kind"] == "cdj":
        return f"{files_count(total + waiting)} for CDJs"
    asked = len(scope["tracks"])
    return f"{files_count(asked)} for CDJs" if origin == "todo" else f"{tracks_count(asked)} selected"


def aiff_plan_sub(scope: Mapping, total: int) -> str:
    """The line under the title: where a view's plan looks, else how many of the `total` can change."""
    if scope["kind"] == "lossless":
        return f"in {scope['label']}"
    if not total:
        return NOTHING_SHORT
    return convert_all_label(total) if scope["kind"] == "cdj" else f"{count(total)} can become clean AIFF"


def aiff_empty_text(kind: str, only: str | None = None) -> str:
    """A plan of the scope `kind` with no file to change and none left out. A plan of Rename alone (`only` "rename")
    says nothing of the files that need a Convert, so it can't call them clean AIFFs."""
    if only == "rename":
        return NOTHING_TO_RENAME
    return EMPTY_VIEW if kind == "lossless" else NOTHING_TO_CHANGE


def aiff_none_text(kind: str, only: str | None, left: bool) -> str:
    """A run, or "all" of Rename, that finds no file to change in a scope: `left` when files are left out."""
    return AIFF_NONE_NOW if left else aiff_empty_text(kind, only)


def aiff_plan_line(plan: Mapping) -> str:
    """The one line over the dry run of `plan` (an `AiffPlan`): its `empty_text`, else what would happen ("2 files would
    be made AIFF, 1 given its clean name."); with files left out only, that nothing can be changed now."""
    total = plan["total"]
    if not total:
        return plan["empty_text"] or AIFF_NONE_NOW
    made = sum(i["action"] == "convert" for i in plan["items"])
    (first, said), *rest = [(n, _done_after(kind, n)) for kind, n in (("convert", made), ("rename", total - made)) if n]
    return ", ".join([f"{files_count(first)} would be {said}", *(f"{count(n)} {words}" for n, words in rest)]) + "."


def aiff_run_label(kinds: Sequence[Mapping], total: int, cdj: bool) -> str:
    """The button that runs a plan of `total` files of these `kinds` (`AiffPlan.kinds`): the CDJ group and To-do
    (`cdj`) convert; a plan of clean names only says what it does, since a clean AIFF can't be made AIFF."""
    if cdj:
        return f"Convert {count(total)} to AIFF"
    if all(k["kind"] == "name" for k in kinds):
        return "Give 1 file its clean name" if total == 1 else f"Give {count(total)} files their clean names"
    return f"Make {files_count(total)} AIFF"


# what a plan promises (`AiffPlan.format_text`, `outcomes`, `lossy_text`, `space`)
AIFF_FORMAT = ("Every file becomes a 16-bit/44.1 kHz AIFF, the format every CDJ plays and every download has; your "
               "original stays in Superseded/.")


def aiff_format_text(converts: int) -> str | None:
    """What every file of a plan becomes; None when nothing is converted."""
    return AIFF_FORMAT if converts else None


def aiff_keeps_text(n: int) -> str:
    """What rekordbox keeps of the `n` files of a plan."""
    return f"{'Your track keeps its' if n == 1 else 'Your tracks keep their'} cues, playlists and history"


def aiff_originals_text(converts: int, size: int) -> str:
    """Where the originals of the `converts` files a plan converts go, and their `size` together."""
    who, goes = ("original", "goes") if converts == 1 else ("originals", "go")
    return f"Your {who} ({convert.size_text(size)}) {goes} to Superseded/ on the same drive."


def aiff_plan_lossy(n: int) -> str | None:
    """How many of a plan's files are lossy and what their AIFFs cost; None with none."""
    if not n:
        return None
    are, them = ("is", "it") if n == 1 else ("are", "them")
    return f"{count(n)} of these {are} lossy: an AIFF made from {them} {_AIFF_COST}"


def aiff_needs(space: Mapping) -> str:
    """The room the new files of a plan need on the drive `space` (an `AiffPlanSpace`)."""
    return f"Needs {convert.size_text(space['needed'])} on {drive_name(space['drive'])}"


def aiff_free(space: Mapping) -> str:
    """The room left on the drive `space` (an `AiffPlanSpace`)."""
    return f"{convert.size_text(space['free'])} free"


def drive_name(folder: str) -> str:
    """The drive a folder is on by name: an external drive's own, else "this Mac"."""
    return scanner.volume_of(Path(folder)) or "this Mac"


def short_drive_text(space: Mapping) -> str:
    """Why a plan can't run: its drive `space` (an `AiffPlanSpace`) has not the room."""
    return (f"Not enough space on {drive_name(space['drive'])}: {convert.size_text(space['needed'])} needed, "
            f"{convert.size_text(space['free'])} free")


def aiff_blocked_text(why_not: str | None, action: str | None, rb_state: str, running: bool) -> str | None:
    """Why the AIFF button is off (None: it can run). `why_not` / `action`: `TrackAiff`'s; `rb_state` / `running`:
    rekordbox's cached state. A Rename also waits while rekordbox is open or can't be read, since it points
    rekordbox's track at the new name (not on a Mac without rekordbox); an open rekordbox never holds a Convert
    back here: its run says so."""
    blocked = {"rekordbox_unreadable": AIFF_UNREADABLE, "cloud": AIFF_CLOUD, "rename_blocked": AIFF_NO_FREE_NAME}
    if why_not in blocked:
        return blocked[why_not]
    if action != "rename" or rb_state == "none":
        return None
    why = "unreadable" if rb_state == "unreadable" else "open" if running else None
    return why and AIFF_NEW_NAME_WAITS.format(why=rename.BLOCKED_WHY[why])


# --- problems (phase 6, V6.2): a failed answer's and a failed job's words as a page says them ---

STOPPED = "Stopped. Nothing was left half-done."  # a stopped job's message and headline
STILL_BUSY = "Discjockey is still busy with the last change."  # opens `jobs.BUSY_TEXT` and the refused quit

# The headline of every problem kind; an unknown kind says the `crashed` words
PROBLEM_TITLES = {
    "busy": "Wait until the current change is finished.",
    "console": f"{UNNAMED_HOLDER}.",  # a named holder's message heads itself (`problem_title`)
    "sync_running": "Not while a sync runs. Try again when it's finished.",
    "not_set_up": "Discjockey isn't set up yet.",
    "login_expired": "Your Spotify login has expired.",
    "offline": "No internet connection. Try again when you're online.",
    "playlist_unreadable": "A playlist can't be read.",  # the message says which one and what to do
    "config_invalid": "Something in your settings needs fixing.",
    "qobuz_login_failed": "Qobuz didn't accept the login.",
    "login_failed": "The Spotify login didn't work.",
    "changed": "Something changed in the meantime.",
    "refused": "That isn't possible.",
    "failed": "That didn't work.",
    "protected": "This version is DRM-protected.",
    "stopped": STOPPED,
    "rekordbox_open": "rekordbox is open.",
    "no_library": "Choose your music folder first.",
    "crashed": "Something went wrong",
    "setting_off": "That needs a choice in Settings.",
    "exists": "That is in your playlists already.",
}
# The button that moves on from a problem: (label, `ProblemGoto`); a kind with none has no button
PROBLEM_ACTIONS = {
    "not_set_up": ("Open setup →", "setup"),
    "login_expired": ("Connect Spotify →", "settings_spotify"),
    "offline": ("Retry", "retry"),
    "playlist_unreadable": ("Open Playlists", "playlists"),
    "qobuz_login_failed": ("Open Qobuz in Settings →", "settings_qobuz"),
    "no_library": ("Open setup →", "setup_music"),
    "crashed": ("Open report", "report"),
}
# Where each playlist service's login lives in Settings. YouTube Music is read without a login, so it has no place
SERVICE_SETTINGS = {"spotify": "settings_spotify", "qobuz": "settings_qobuz", "soundcloud": "settings_soundcloud"}
NOT_CONNECTED = "Connect {name} first."  # a playlist service that isn't logged in
FINISH_SETUP_FIRST = "Finish setup first."
CRASHED_OPENING = "Something unexpected went wrong"  # how the crash message (`jobs.UNEXPECTED`) opens
# Messages that carry their own headline, by problem kind: one that opens with a sentence listed here is headed by it
# instead of by its kind's words, and the rest of it is the line under it
OWN_HEADLINES = {
    "crashed": (report.CRASHED,),
    "changed": (ops.TRACK_CHANGED, playlist_words.PLAYLISTS_CHANGED_ELSEWHERE, PLAN_OUTDATED),
    "busy": (STILL_BUSY, LIBRARY_JOB, TOOLS_UPDATING),
    "exists": (playlist_words.LIKED_LISTED,),
    "no_library": (MUSIC_GONE_TITLE,),
}
# A headline of `OWN_HEADLINES` whose way on differs from its kind's
OWN_ACTIONS = {MUSIC_GONE_TITLE: ("Choose the folder →", "setup_music")}
# A kind's headline said in other words, as a message may open
_RESTATED = {PROBLEM_TITLES["crashed"]: (CRASHED_OPENING,), STOPPED: ("Stopped.",)}


def _after(opening: str, text: str) -> str | None:
    """What `text` says after the sentence `opening` ("" when nothing follows); None when it doesn't open with that
    sentence, or goes on inside it ("..., so nothing was done."): a line never starts mid-sentence."""
    said = re.sub(r"[.…]+$", "", opening.strip())
    if not said or not text.lower().startswith(said.lower()):
        return None
    rest = text[len(said):]
    return None if rest and rest[0] not in ".…:" else rest.lstrip(".…: \t\n")


def problem_title(kind: str, message: str | None, service: str | None) -> str:
    """The headline of a problem: the message's own (`OWN_HEADLINES`; for `console` the holder's sentence, as
    `holder_wait_text` puts it before what to do), else its kind's. `service`, the playlist service that caused it,
    names it where the service's login or server is what failed."""
    own = next((h for h in OWN_HEADLINES.get(kind, ()) if _after(h, (message or "").strip()) is not None), None)
    if own:
        return own
    if kind == "console" and (message or "").endswith(f" {WAIT_FOR_IT}"):
        return message.removesuffix(f" {WAIT_FOR_IT}")
    if service and kind == "not_set_up":
        return f"{PLAYLIST_NAMES[service]} isn't connected."
    if service and kind == "login_expired":
        return f"Your {PLAYLIST_NAMES[service]} login has expired."
    if service and kind == "login_failed":
        return f"The {PLAYLIST_NAMES[service]} login didn't work."
    if service and kind == "offline":
        return f"{PLAYLIST_NAMES[service]} isn't answering."
    return PROBLEM_TITLES.get(kind, PROBLEM_TITLES["crashed"])


def problem_action(kind: str, service: str | None) -> ProblemAction | None:
    """The one way on from a problem, else None. A service's missing or expired login leads to its Settings row (none
    for YouTube Music, which needs no login)."""
    if service and kind in ("not_set_up", "login_expired"):
        goto = SERVICE_SETTINGS.get(service)
        return {"label": f"Connect {PLAYLIST_NAMES[service]} →", "goto": goto} if goto else None
    found = PROBLEM_ACTIONS.get(kind if kind in PROBLEM_TITLES else "crashed")
    return {"label": found[0], "goto": found[1]} if found else None


def problem_detail(message: str | None, title: str) -> str | None:
    """The message as the line under `title`, without a repeat of the headline ("Your Spotify login has expired."
    twice: nothing; "Something went wrong. Try again.": "Try again."); None when nothing is left."""
    text = (message or "").strip()
    if not text or not title.strip():
        return text or None
    for said in (title, *_RESTATED.get(title, ())):
        rest = _after(said, text)
        if rest is not None:
            return rest or None
    return text


def problem_words(kind: str, message: str | None, service: str | None) -> ProblemWords:
    """A problem as a page says it: the headline, the message without a repeat of it, the way on. A service's missing
    login has no detail: its message ("Connect Qobuz first.") is the button beside the headline."""
    title = problem_title(kind, message, service)
    own = OWN_ACTIONS.get(title)
    action = {"label": own[0], "goto": own[1]} if own else problem_action(kind, service)
    button_says_it = kind == "not_set_up" and bool(service) and action is not None
    return {"title_text": title, "detail_text": None if button_says_it else problem_detail(message, title),
            "action": action}


def sentence(text: str) -> str:
    """`text` as a sentence: a full stop after it unless it already ends in one or in "…" (a banner puts its own words
    behind the holder's)."""
    return text if text.endswith((".", "!", "?", "…")) else f"{text}."


def read_blocked_text(service: str | None, needs_setup: bool) -> str | None:
    """Why the playlists can't be read, else None: `service` has to be connected first, or setup isn't finished."""
    if service:
        return NOT_CONNECTED.format(name=PLAYLIST_NAMES[service])
    return FINISH_SETUP_FIRST if needs_setup else None


def login_block_line(kind: str, service: str, folders: Sequence[str]) -> str:
    """What the login of a read status' `login_block` holds up: the switched-on playlists of `service` by their
    `folders` (three at most, the rest counted; none known: "Your Qobuz playlists"). `kind`: `not_set_up` |
    `login_expired`. It says nothing of the other services' playlists: one missing login stops the whole read
    (`sources.read`)."""
    name = PLAYLIST_NAMES[service]
    until = f"you connect {name} again" if kind == "login_expired" else f"{name} is connected"
    shown, more = list(folders[:3]), len(folders) - 3
    if more > 0:
        subject = f"{', '.join(shown)} and {count(more)} more"
    elif len(shown) > 1:
        subject = f"{', '.join(shown[:-1])} and {shown[-1]}"
    else:
        subject = shown[0] if shown else f"Your {name} playlists"
    verb = "isn't" if len(folders) == 1 else "aren't"
    return f"{subject} {verb} read until {until}."


# --- To-do decisions (phase 6, V6.3) ---
# the "In rekordbox" card of a parked better version (`Upgrade.ways`) and its buttons; a selection's words are in the
# same section
SAME_TRACK = "Same track"
NEW_TRACK = "New track"
SAME_TRACK_SUMMARY = "Cues and beatgrid stay"
IN_REKORDBOX = "In rekordbox"
THE_NEW_FILE = "The new file"  # no rekordbox on this Mac: "In rekordbox" would sit over "No rekordbox on this Mac"
THE_NEW_FILES = "The new files"  # ... for several upgrades
KEEPS_CUES = "Your track keeps its cues"
KEEPS_EVERYTHING = "Your track keeps its cues, playlists and history"
BECOMES_AIFF = "Becomes an AIFF file"
NO_REKORDBOX = "No rekordbox on this Mac: the new file is a new track"
NO_REKORDBOX_MANY = "No rekordbox on this Mac: the new files are new tracks"
QUIT_REKORDBOX = "Quit rekordbox before you replace"  # where a rekordbox write follows (design §8's console tip)
QUIT_FIRST = "Quit rekordbox before you start"  # the same step before a Convert: nothing is replaced
NEW_REKORDBOX_TRACK = "rekordbox lists it as a new track"
CUES_LAND = "Cues set at the same times land on the same beats"
CUES_FIT = "Relocate your old track: cues fit"
CUES_DIFFERENT_EDIT = "A different edit: set the cues again"
CUES_UNSURE = "Unsure if your cues fit: listen first"
SAME_EDIT_NEEDED = "Same track needs the same edit"
MEASURED_MATCH_NEEDED = "Same track needs a measured match"
SAME_TRACK_NOT_NOW = "Same track isn't possible for this track right now"
AIFF_FILE_NEEDED = "Same track needs an AIFF file"
DISCARD_NEW_VERSION = "Discard the new version"
DISCARD_TIP = "Deletes the new version; it isn't offered again"
DISCARD_TIP_MANY = "Deletes the new versions; they aren't offered again"
NOTHING_TO_DISCARD = "None of these has a new version"
# several upgrades selected (`UpgradePreviewAnswer`): the card's words and the rows' few words
NOT_UPGRADEABLE_NOW = "can't be upgraded right now"
FILES_BECOME_AIFF = "Files that aren't AIFF become AIFF files"
NEW_REKORDBOX_TRACKS = "rekordbox lists them as new tracks"
CUES_MAY_NEED_SETTING = "Cues may need setting again"
NONE_SAME_TRACK = "None of these can stay the same track: each row says why"
NONE_THIS_WAY = "None of these can be replaced this way"


def same_track_short(reason: str | None) -> str:
    """Why a selected song stays, in a few words; "Same track" when nothing keeps it (`reason` None)."""
    if not reason:
        return SAME_TRACK
    said = eligible.REASONS.get(reason)
    return (said and said.short) or NOT_UPGRADEABLE_NOW


def way_label(way: str, n: int | None) -> str:
    """A way's name, with the number of songs it replaces for a selection: "Same track", "New track · 3"."""
    name = SAME_TRACK if way == "same_track" else NEW_TRACK
    return name if n is None else f"{name} · {count(n)}"


def keeps_text(n: int) -> str:
    """Same track's outcome for a selection, "2 keep their cues, playlists and history"."""
    return plural(n, "1 keeps its cues, playlists and history", "{n:,} keep their cues, playlists and history")


def keeps_cues_text(n: int) -> str:
    """Same track's outcome for the files of a selection that stay AIFF on a Mac without rekordbox: there are no
    playlists or history to keep."""
    return plural(n, "1 keeps its cues", "{n:,} keep their cues")


def become_aiff_text(n: int) -> str:
    """The outcome of `n` songs whose new version is filed as a new AIFF: one song's card says the same."""
    return plural(n, BECOMES_AIFF, "Become AIFF files")


def may_differ_text(n: int) -> str:
    """New track's outcome for the songs of a selection that may be another edit."""
    return f"{count(n)} may be another edit: listen first"


def before_text(n: int, m: int, k: int, *, cues: bool = True) -> str | None:
    """What Same track does for a selection and what stays: `n` keep their cues (`cues` False: some become new files
    with no rekordbox track to keep cues on, so they only can be replaced), `m` need your choice, `k` wait for something
    else. None when nothing stays (the card says it) or nothing can be Same track (the card says why)."""
    if not n or not (m or k):
        return None
    parts = [plural(n, "1 upgrade keeps its cues.", "{n:,} upgrades keep their cues.") if cues
             else plural(n, "1 upgrade can be replaced.", "{n:,} upgrades can be replaced.")]
    if m:
        parts.append(plural(m, "1 needs your choice and stays.", "{n:,} need your choice and stay."))
    if k:
        parts.append(plural(k, "1 waits for something else.", "{n:,} wait for something else."))
    return " ".join(parts)


def discard_label(n: int) -> str:
    """The button that deletes the parked versions of `n` songs: the one-song words for one, else the count."""
    return DISCARD_NEW_VERSION if n == 1 else f"Discard {count(n)} new versions"


# The questions Discard and Undo ask with their dry runs (`views.discard_confirm`, `views.upgrade_undo_confirm`)
DISCARD_CONFIRM_LABEL = "Discard"
# the undo button of one check, by the step that left it (`check.reason`); any other step is a replace
UNDO_REPLACE = "Undo the replace"
UNDO_ONE = {"converted": "Undo the conversion", "renamed": "Undo the clean name"}
# several checks: (what the question counts, what it says goes back); "replace" is every step that is no Convert or
# clean name, "changes" a mix of kinds. A placement for a missing file (`PLACED_REASON`) counts as a replace, but it
# had no old file to bring back: alone it has its own line, among others `UNDO_AS_BEFORE` stands for them all
UNDO_MANY = {
    "replace": ("replaces", "Your old files go back where they were. The new versions wait in Upgrades ready again."),
    "converted": ("conversions", "Your old files go back where they were."),
    "renamed": ("clean names", "Your files get their old names back."),
    "changes": ("changes", "Your old files and names go back where they were."),
    PLACED_REASON: ("replaces", "The new versions go back to Upgrades ready and the songs' files are missing again."),
}
UNDO_AS_BEFORE = "Your songs go back to how they were."


def discard_title(n: int) -> str:
    """Discard's question: one song's new version, or `n` of them."""
    return "Throw away the new version?" if n == 1 else f"Throw away {count(n)} new versions?"


def discard_body(n: int) -> str:
    """What Discard does: the current files stay, and the versions are not offered again."""
    if n == 1:
        return "Your current file stays. This version is not offered again."
    return "Your current files stay. These versions are not offered again."


def undo_text(reason: str | None) -> str:
    """What one check's undo button says (and the confirm button of its question): `reason` is the step that left it."""
    return UNDO_ONE.get(reason or "", UNDO_REPLACE)


def undo_title(reason: str | None) -> str:
    """The question over one check: "Undo the conversion?"."""
    return f"{undo_text(reason)}?"


def undo_body(reason: str | None, in_rekordbox: bool) -> str:
    """What undoing one check puts back. Only a track that is in rekordbox plays the old file or follows the old name."""
    if reason == "converted":
        clause = ", and your rekordbox track plays it again" if in_rekordbox else ""
        return f"Your old file goes back where it was{clause}."
    if reason == "renamed":
        clause = ", and your rekordbox track follows it" if in_rekordbox else ""
        return f"Your file gets its old name back{clause}."
    if reason == PLACED_REASON:
        then = "your rekordbox track points at the missing file" if in_rekordbox else "the song's file is missing"
        return f"The new version goes back to Upgrades ready and {then} again."
    back = "Your old audio goes back in the file" if reason == "swapped" else "Your old file goes back where it was"
    return f"{back}. The new version waits in Upgrades ready again."


def undo_many_label(n: int) -> str:
    return f"Undo {count(n)}"


# --- the foot of a check, a batch or several: Done and Undo (`actions.check_buttons`) ---
DONE = "Done"
DONE_CHECKED = "Done, checked in rekordbox"
UNDO_FROM_SYNC = "Undo all from this sync"
NONE_CAN_UNDO = "None of these can be undone."
# the Undo button's tooltip as (one song, several), by what it puts back: "replace" is every step that is no Convert or
# clean name, "names_and_files" both of those, "changes" a mix with a replace
UNDO_TIPS = {
    "replace": ("Puts your old file back; the new version waits again",
                "Puts your old files back; the new versions wait again"),
    "converted": ("Puts your old file back", "Puts your old files back"),
    "renamed": ("Puts your old name back", "Puts your old names back"),
    "names_and_files": ("Puts your old files and names back",) * 2,
    "changes": ("Puts your old files and names back; upgraded files wait again",) * 2,
}


def done_label(checks: Sequence[Mapping]) -> str:
    """The Done button over the checks it closes (`{reason, in_rekordbox}` each, at least one): "Done" when nothing is
    left in rekordbox, that is every check a Convert or a clean name of a file rekordbox doesn't have, else "Done,
    checked in rekordbox"."""
    own = all(c["reason"] in UNDO_ONE and not c["in_rekordbox"] for c in checks)
    return DONE if own else DONE_CHECKED


def undo_label(reasons: Sequence[str | None], asked: int, from_sync: bool) -> str:
    """The Undo button's words: `reasons` of the songs that can be undone (at least one) out of the `asked` ones. One
    song asked: its own words (`undo_text`); every one of several: "Undo all 3" (a batch of the sync, `from_sync`: "Undo
    all from this sync"); a part of them: "Undo 2"."""
    if asked == 1:
        return undo_text(reasons[0])
    if len(reasons) < asked:
        return undo_many_label(len(reasons))
    return UNDO_FROM_SYNC if from_sync else f"Undo all {count(asked)}"


def undo_tip(reasons: Sequence[str | None]) -> str:
    """The Undo button's tooltip, over the songs it undoes (at least one): what goes back."""
    own = [r for r in reasons if r in UNDO_ONE]
    if not own:
        kind = "replace"
    elif len(own) < len(reasons):
        kind = "changes"
    else:
        kind = own[0] if len(set(own)) == 1 else "names_and_files"
    return UNDO_TIPS[kind][len(reasons) > 1]


def cant_undo_text(n: int) -> str:
    """"2 can't be undone": the line under the buttons, for the songs asked that Undo leaves out."""
    return f"{count(n)} can't be undone"


def undo_why_text(reasons: Iterable[str | None]) -> str:
    """Why none of the songs asked can be undone: the one reason they all share, else the plain sentence."""
    return skipped_why(reasons) or NONE_CAN_UNDO


def undo_many_question(reasons: Sequence[str | None]) -> tuple[str, str]:
    """The question over several checks as (title, body), by their steps: all replaces, all conversions, all clean names,
    all placements for missing files, or a mix."""
    kinds = {r if r in UNDO_ONE or r == PLACED_REASON else "replace" for r in reasons}
    if kinds == {PLACED_REASON}:
        what, body = UNDO_MANY[PLACED_REASON]
    elif PLACED_REASON in kinds:
        what = UNDO_MANY["replace" if kinds == {"replace", PLACED_REASON} else "changes"][0]
        body = UNDO_AS_BEFORE
    else:
        what, body = UNDO_MANY[kinds.pop() if len(kinds) == 1 else "changes"]
    return f"{undo_many_label(len(reasons))} {what}?", body


# --- what an undo says when it has run (`UndoResult.words`, `.not_undone_text`) ---
WENT_BACK_UPGRADE = "Upgrade undone. Your old file is back."
WENT_BACK_CONVERT = "Conversion undone. Your old file is back."
WENT_BACK_RENAME = "Clean name undone. Your old name is back."
WENT_BACK_FILES = "Undone. Your old files are back."
WENT_BACK_NAMES = "Undone. Your old names are back."
WENT_BACK_BOTH = "Undone. Your old files and names are back."
WENT_BACK_PLACED = "Upgrade undone. The song's file is missing again."
WENT_BACK_PLACED_MANY = "Undone. The songs' files are missing again."
WENT_BACK_AS_BEFORE = "Undone. Your songs are as they were before."


def undone_words(reasons: Sequence[str | None]) -> str | None:
    """What an undo says about the songs that went back, None when none did: `reasons` are the `rekordbox_check` reasons
    they had before the undo (a Convert→Rename chain has `converted`, the undo record knows both steps). One song:
    "Upgrade undone", "Conversion undone" or "Clean name undone" with what came back; several: "Undone. Your old files are
    back." ("names" when every one was a clean name, "files and names" when both kinds are there). A placement for a
    missing file had no old file, so it says the file is missing again; among others, that the songs are as before. The
    engine's `UndoResult` carries no section: its `upgrade_undone` name stays internal and never reaches a screen."""
    if not reasons:
        return None
    placed = sum(1 for r in reasons if r == PLACED_REASON)
    if placed:
        if placed < len(reasons):
            return WENT_BACK_AS_BEFORE
        return WENT_BACK_PLACED if placed == 1 else WENT_BACK_PLACED_MANY
    if len(reasons) == 1:
        return {"converted": WENT_BACK_CONVERT, "renamed": WENT_BACK_RENAME}.get(reasons[0] or "", WENT_BACK_UPGRADE)
    names = sum(1 for r in reasons if r == "renamed")
    if names == 0:
        return WENT_BACK_FILES
    return WENT_BACK_NAMES if names == len(reasons) else WENT_BACK_BOTH


def not_undone_text(names: Sequence[str]) -> str | None:
    """The line for the songs an undo refused or failed (`names`): the one song by name, several counted; None for none."""
    if not names:
        return None
    if len(names) == 1:
        return f"{names[0]} not undone"
    return f"{count(len(names))} not undone: each row says why"


def skipped_why(reasons: Iterable[str | None]) -> str | None:
    """The one reason every song that will not run shares (its words, as a sentence), else None: what a selection with
    nothing to do says once, and what a job in which every song is skipped says as its message."""
    shared = set(reasons)
    why = shared.pop() if len(shared) == 1 else None
    return sentence(why) if why else None


def missing_none_text(dont_want_only: bool, n: int) -> str:
    """The Missing files panel's line when neither action runs for any of `n` songs: Don't want it's line when that is
    every song's main action, else Download again's (`missing.none_line` decides which)."""
    return missing.summary(missing.DONT_WANT if dont_want_only else missing.DOWNLOAD_AGAIN, skipped=n)


# the Edit line of a parked better version: what the two files measured as, beside its tone
SAME_EDIT = "The same edit as yours"
DIFFERENT_EDIT = "A different edit"
NOT_COMPARED = "Couldn't compare them"


def edit_text(result: str, offset_ms: float | None) -> str:
    """Whether a parked version is the same edit as the user's file: "The same edit as yours", "The same edit, 12 ms
    apart" (an offset under half a ms is none), "A different edit" or, for a result that says neither, "Couldn't compare
    them"."""
    if result == "different":
        return DIFFERENT_EDIT
    if result not in ("exact", "shifted"):
        return NOT_COMPARED
    ms = whole_ms(offset_ms) if result == "shifted" else 0
    return f"The same edit, {count(ms)} ms apart" if ms else SAME_EDIT


def moved_text(ms: int) -> str:
    """What Same track does about two versions that start apart, "Moved 12 ms to sit on your cues"."""
    return f"Moved {count(ms)} ms to sit on your cues"


def replace_label(lossless: bool, n: int | None = None) -> str:
    """The button that replaces one file, or the `n` of a selection, named by the result: "Replace with lossless",
    "Replace 3 with the better versions"."""
    if n is None:
        return f"Replace with {'lossless' if lossless else 'the better version'}"
    return f"Replace {count(n)} with {'lossless' if lossless else 'the better versions'}"


def new_track_summary(fits: bool, new_aiff: bool) -> str:
    """New track's line while Same track is picked. `fits`: the two versions measured as the same edit; `new_aiff`: the
    old file isn't an AIFF, so rekordbox's Relocate (which offers only files of the same type) can't take the new one."""
    if not fits:
        return "Set the cues again"
    return "Set the cues again, on the same beats" if new_aiff else "Relocate your old track to keep cues"


def same_track_reason_text(why_not: str | None, result: str) -> str:
    """Why Same track isn't offered: a reason with its own line, then a different edit, then no measured match, then
    "isn't possible right now" (a reason without a line of its own), then the AIFF line. `why_not`: the upgrade's reason
    key; `result`: what the two files measured as."""
    if (said := eligible.REASONS.get(why_not or "")) and said.card:
        return said.card
    if result == "different":
        return SAME_EDIT_NEEDED
    if result not in ("exact", "shifted"):
        return MEASURED_MATCH_NEEDED
    return SAME_TRACK_NOT_NOW if why_not else AIFF_FILE_NEEDED


# --- To-do checks and batches (phase 6, V6.5) ---
CHECK_SAME_TRACK = "same track, cues kept"  # the summary of a check's steps: the rekordbox track is the old one ...
CHECK_NEW_TRACK = "a new track"             # ... or a new entry (an added file)
# the summary of a batch's card: its upgrades' steps are one song's or several's; a batch of placements alone says what
# was put in
CARD_SUMMARY_ONE = CHECK_SAME_TRACK
CARD_SUMMARY_MANY = "same tracks, cues kept"
CARD_SUMMARY_PLACED = "better versions in"
# over the steps of a batch whose rekordbox steps are all for converted files
CONVERTED_BATCH_LEAD = ("Your files are now AIFFs with clean names and tags, and your rekordbox tracks play them with their "
                        "cues, playlists and history. The sound is the same.")
# the reasons of a check that upgraded nothing: a Convert and a clean name keep the sound
_OWN_FILE_REASONS = ("converted", "renamed")
# under a check's row: the file rekordbox doesn't have, after a step that would have written there
CHECK_NOT_IN_REKORDBOX = "Not in your rekordbox collection, so there was nothing to keep there"
_WRITES_REKORDBOX = ("repointed", "converted", "renamed")
# the card "Replaced with …": the steps that left a file behind to show (the wrong song and a placement show none)
REPLACED_REASONS = ("swapped", "repointed", ADDED_REASON, "converted", "renamed")
REPLACED_SUPERSEDED = "Superseded/"  # where the old file is, without a record of the place
REPLACED_NAME_NOW, REPLACED_NAME_BEFORE = "its name now", "its name before"  # a clean name's two lines
REPLACED_CLEAN_NAME, REPLACED_OLD_NAME = "Its clean name", "Its old name"  # ... without the names themselves
# the hint of a swap whose kept edits there are none of: what to do if rekordbox lost the file
FOUND_BY_AUTO_RELOCATE = "Shows as missing? Auto Relocate finds it by its name, cues and all."


def _parts(sentence: str, *strong: str) -> list[TextPart]:
    """`sentence` as pieces with each of `strong`, parts of it in the order they stand in, set in bold."""
    pieces, rest = [], sentence
    for bold in strong:
        before, _, rest = rest.partition(bold)
        pieces += [(before, False), (bold, True)]
    pieces.append((rest, False))
    return [TextPart(text=text, strong=bold) for text, bold in pieces if text]


def _step(step_id: str, sentence: str, *strong: str, note: str | None = None, songs: Sequence[str] = ()) -> dict:
    """A numbered step (`CheckStep`); `songs`: the names of the songs a batch's step is about, none when it is about
    all of them."""
    return {"id": f"step:{step_id}", "step_parts": _parts(sentence, *strong), "note_text": note, "songs": list(songs)}


def _reload_tag() -> dict:
    return _step("reload_tag", "Right-click the track › Reload Tag", "Reload Tag")


def _analyse_again(many: bool = False) -> dict:
    them = "them" if many else "it"
    return _step("analyse_again", f"Analyse {them} again, so the waveform shows the full sound", note=report.BEATGRID)


def _rebuild_usb(many: bool = False) -> dict:
    # the card's step has no full stop, unlike the sentence of the same step (`report.USB_STEP`)
    sentence = report.USB_STEP.removesuffix(".")
    if many:
        sentence = sentence.replace("the old file.", "the old files.")
    return _step("rebuild_usb", sentence, "Rebuild the stick")


def _added_steps(check: Mapping) -> list[dict]:
    """The steps for an added file. An added file is never found by Auto Relocate (its name or extension can differ, and
    the old file sits in Superseded/), so the person points the old track at it by hand; rekordbox's Relocate takes only
    a file of the same type (`relocate`: the old file is an AIFF too), else the new file is added as a new track. The
    note after "Analyse it again" says what the measurement says about the cues."""
    match = check["match"]
    same_edit = match in ("exact", "shifted")
    if check["aligned"] and same_edit:
        analyse = _step("analyse_again", "Analyse it again", note="· your cues fit exactly")
    elif match == "exact":
        analyse = _step("analyse_again", "Analyse it again", note="· your cues fit")
    elif match == "shifted":
        ms = whole_ms(check["offset_ms"])
        note = f"· your cues fit to within {count(ms)}\u00a0ms" if ms else "· your cues fit"
        analyse = _step("analyse_again", "Analyse it again", note=note)
    else:
        analyse = _step("analyse_again", "Analyse it again and set the cues again", "set the cues again",
                        note="· a different edit" if match == "different" else "· it couldn't be compared")
    if check["relocate"]:
        return [_step("relocate_new", "Right-click your old track › Relocate › choose the new file", "Relocate"),
                analyse]
    add = _step("add_new_track", report.NO_RELOCATE)  # rekordbox can't point the old track at it
    return [add] if same_edit else [add, analyse]


def check_steps(check: Mapping) -> list[dict]:
    """The numbered steps one open check (`views.check_view`) leaves the person in rekordbox, in the order to do them:
    each with its id, its sentence (the emphasis marked) and the quieter words after it. Empty when the check's text
    says it all: a clean name, a wrong song, a placement for a missing file, and a Convert or a new AIFF that rekordbox
    doesn't have. Reload Tag only where Discjockey couldn't write rekordbox's text itself (`reload_tag`): where it could,
    Reload Tag would only overwrite the person's own edits."""
    reason = check.get("reason")
    if reason == "converted":
        # the rekordbox track plays the new file with everything it had: only a USB stick still has the old one
        return [_rebuild_usb()] if check["in_rekordbox"] else []
    if reason == ADDED_REASON:
        return _added_steps(check)
    if reason not in ("repointed", "swapped"):
        return []
    reload = [_reload_tag()] if check["reload_tag"] else []
    if reason == "repointed":
        return [*reload, _analyse_again(), _rebuild_usb()] if check["in_rekordbox"] else []
    if check["moved"]:  # the file moved up out of not_lossless/: rekordbox shows the track as missing first
        relocate = _step("auto_relocate",
                         "The track shows as missing: Auto Relocate finds it by its name, cues and all", "Auto Relocate")
        steps = [relocate, *reload, _analyse_again()]
    else:
        steps = [*reload, _analyse_again()]
    return [*steps, _rebuild_usb()] if check["in_rekordbox"] else steps  # the audio changed: a stick has the old


def _auto_relocate_many(songs: Sequence[str]) -> dict:
    """The step for the songs of a batch whose file moved: rekordbox shows their tracks as missing first."""
    lead = "These show as missing: " if len(songs) > 1 else "This one shows as missing: "
    finds = " finds them by their names, cues and all" if len(songs) > 1 else " finds it by its name, cues and all"
    return _step("auto_relocate", f"{lead}Auto Relocate{finds}", "Auto Relocate", songs=songs)


def _reload_tags(songs: Sequence[str]) -> dict:
    """The Reload Tag step of a batch, for the songs whose text Discjockey couldn't write in rekordbox."""
    these = "these tracks (⌘-click each)" if len(songs) > 1 else "this track"
    return _step("reload_tag", f"In rekordbox's Collection, select {these}, right-click › Reload Tag · don't select all"
                               ": it replaces every name you changed in rekordbox",
                 "Reload Tag", "don't select all", songs=songs)


def _batch_work(tracks: Sequence[Mapping]) -> list[tuple[dict, list[str]]]:
    """The numbered steps a batch's open checks (its songs as `views` built them: artist, title, `check`) leave the
    person in rekordbox, each step once, each with the names of the songs it is about. Only the songs rekordbox has get
    the steps of an upgrade or a Convert: a clean name adds none, a Convert only the USB stick (the sound is the same and
    the text is written). Auto Relocate, Reload Tag and a version put in for a missing file name their songs, the other
    steps are for all. A better version put in for a missing file follows with the check's own sentence, one step for
    each different one."""
    checked = [(song_name(t), t["check"]) for t in tracks]
    here = [(name, c) for name, c in checked if c["reason"] != "placed_missing" and c["in_rekordbox"]]
    upgraded = [(name, c) for name, c in here if c["reason"] not in _OWN_FILE_REASONS]
    on_stick = [name for name, c in here if c["reason"] != "renamed"]
    work = []
    if on_stick:
        moved = [name for name, c in upgraded if c["reason"] == "swapped" and c["moved"]]
        reload = [name for name, c in upgraded if c["reload_tag"]]
        if moved:
            work.append((_auto_relocate_many(moved), moved))
        if reload:
            work.append((_reload_tags(reload), reload))
        if upgraded:
            work.append((_analyse_again(len(upgraded) > 1), [name for name, _ in upgraded]))
        work.append((_rebuild_usb(len(on_stick) > 1), on_stick))
    placed = [(name, c["text"]) for name, c in checked if c["reason"] == "placed_missing"]
    for sentence in dict.fromkeys(text for _, text in placed):
        names = [name for name, text in placed if text == sentence]
        work.append((_step("placed_missing", sentence, songs=names), names))
    return work


def batch_steps(tracks: Sequence[Mapping]) -> list[dict]:
    """The numbered steps of a batch's card (`_batch_work`): a step about every song of the batch names none."""
    steps = [step for step, _ in _batch_work(tracks)]
    for step in steps:
        if len(step["songs"]) == len(tracks):
            step["songs"] = []
    return steps


def batch_person_steps(tracks: Sequence[Mapping], then: str) -> list[dict]:
    """The steps of a batch's card as the Terminal says them (`person_steps`' shape, `tracks` as for `batch_steps`; a
    track may have `new_path`, the absolute path of its new file): a step about only some of the songs names them after
    its sentence, the step for a new file rekordbox doesn't have names the files, `then` is on each."""
    steps = []
    for step, about in _batch_work(tracks):
        say = _step_say(step)
        if len(about) < len(tracks):
            say = f"{say} {'Song' if len(about) == 1 else 'Songs'}: {'; '.join(about)}."
        if step["id"] == "step:placed_missing":
            files = [t["new_path"] for t in tracks
                     if t.get("new_path") and t["check"]["text"] == step_text(step) and _names_new_file(t["check"])]
            if files:
                say = _with_new_files(say, files)
        steps.append({**person_step(step["id"].removeprefix("step:"), tracks=""), "say": say, "then": then})
    return steps


def batch_lead(checks: Sequence[Mapping]) -> str | None:
    """The paragraph over a batch's steps (`checks`: the checks as `views.check_view` built them): only when every
    rekordbox step is for a converted file, so nothing was upgraded. One check besides the placements leads with its own
    words, several with `CONVERTED_BATCH_LEAD`; None otherwise."""
    own = [c for c in checks if c["reason"] != "placed_missing"]
    here = [c["reason"] for c in own if c["in_rekordbox"]]
    if "converted" not in here or any(reason not in _OWN_FILE_REASONS for reason in here):
        return None
    return own[0]["text"] if len(own) == 1 else CONVERTED_BATCH_LEAD


def check_summary(reason: str) -> str:
    """What a check's steps come to, beside "In rekordbox": an added file is a new track, every other keeps the old
    one."""
    return CHECK_NEW_TRACK if reason == ADDED_REASON else CHECK_SAME_TRACK


def kept_text(kept: Sequence[str]) -> str | None:
    """"Kept your own title, artist and album in rekordbox": the fields a step left as the person edited them; None for
    none."""
    if not kept:
        return None
    listed = kept[0] if len(kept) == 1 else f"{', '.join(kept[:-1])} and {kept[-1]}"
    return f"Kept your own {listed} in rekordbox"


def rekordbox_note(check: Mapping) -> str | None:
    """What is worth saying about rekordbox under a check's row: the texts kept as the person edited them, else that the
    file isn't in the collection (only after a step that would have written there); None when there is nothing to add.
    `check`: its `reason`, `rekordbox` (what was written there, or None) and `in_rekordbox`."""
    if kept := kept_text((check["rekordbox"] or {}).get("kept") or []):
        return kept
    if check["reason"] in _WRITES_REKORDBOX and not check["in_rekordbox"]:
        return CHECK_NOT_IN_REKORDBOX
    return None


def replaced_title(reason: str, lossless: bool) -> str:
    """The card's title over what was replaced (`reason` of `REPLACED_REASONS`)."""
    if reason == "converted":
        return "Converted to AIFF"
    if reason == "renamed":
        return "Given its clean name"
    return "Replaced with lossless" if lossless else "Replaced with the better version"


def replaced_names(reason: str, lossless: bool) -> tuple[str, str]:
    """The names of the card's two lines, the file now and what was put away, for every step but a clean name (its
    lines are the two file names themselves)."""
    if reason == "converted":
        return "New AIFF with a clean name", "Your old file"
    now = "lossless" if lossless else "the better version"
    if reason == "swapped":
        return f"Your file, now {now}", "A copy of the old audio"
    return f"{'New AIFF' if reason == 'repointed' else 'New file'}, {now}", "Your old file"


def replaced_undo(reason: str, in_rekordbox: bool) -> str:
    """What Undo puts back, under the card."""
    if reason == "swapped":
        return "Undo puts your old audio back in the file."
    if reason == ADDED_REASON:
        return "Undo puts both back as they were."
    if reason == "renamed":
        return ("Undo gives it its old name and points rekordbox back at it." if in_rekordbox
                else "Undo gives it its old name back.")
    return ("Undo points rekordbox back at your old file." if in_rekordbox
            else "Undo puts your old file back as it was.")


def in_folder(folder: str) -> str:
    """Where a file is, by its folder as `views.place` words it; "" is the music folder itself."""
    return f"in {folder}" if folder else "in your library"


def day_text(started: str | None, today: date | None) -> str:
    """The day of an ISO time as a row or card says it: "today", "yesterday", else "12 Nov" (`day_month`, with the year
    for another year than `today`'s); "" without a time. Without `today` the day is said as its own year's."""
    if not started:
        return ""
    day = date.fromisoformat(started[:10])
    if today is not None and day in (today, today - timedelta(days=1)):
        return "today" if day == today else "yesterday"
    return day_month(started[:10], (today or day).isoformat())


def on_day(started: str | None, today: date) -> str | None:
    """`day_text` as it follows a title ("Upgraded today", "Upgraded on 12 Nov"): "today", "yesterday", else "on" and
    the day; None without a time."""
    if not started:
        return None
    said = day_text(started, today)
    recent = date.fromisoformat(started[:10]) in (today, today - timedelta(days=1))
    return said if recent else f"on {said}"


# --- what a batch says, running (`BatchProgress.lead` and `.count`) and ended (`BatchEnd`): phase 6, V6.5/V6.6 ---
class ActionWords(NamedTuple):
    lead: str  # what is going on
    done: str  # how far it is, after "3 of 5"; an end says it too, unless `after` or `alone` does
    unit: str = "track"  # what an end counts (its plural adds "s")
    after: tuple[str, str] | None = None  # an end's words after its number, for one song and for several
    alone: str | None = None  # said instead when the batch did only this, and did something
    skipped: str | None = None  # a list of songs it did not do, after "2 not ", when that isn't `done`


# by what a batch does: its items' `action`, else the job's own (New track, Discard, an undo, Move to Trash)
BATCH_ACTIONS: dict[str, ActionWords] = {
    "same_track": ActionWords("Upgrading", "upgraded", alone="upgraded, your cues stayed"),
    "place": ActionWords("Putting in better versions", "put in", after=("put in where the file was missing",) * 2),
    "convert": ActionWords("Making AIFF", "made AIFF", unit="file"),
    "rename": ActionWords("Giving clean names", "given clean names", unit="file",
                          after=("given its clean name", "given their clean names")),
    "add_new": ActionWords("Adding as new tracks", "added as new", skipped="added"),
    "discard": ActionWords("Discarding", "discarded", unit="new version"),
    "undo": ActionWords("Undoing", "undone"),
    "trash": ActionWords("Moving to the Trash", "moved"),
}
# a batch of several actions: Convert with clean names makes AIFF, any other mix upgrades
_CONVERT_AND_RENAME = ActionWords("Making AIFF", "done")
_MIXED = ActionWords("Upgrading", "done")


def batch_progress(actions: Collection[str], done: int, total: int) -> tuple[str, str]:
    """(`lead`, `count`) of a `BatchProgress`, printed as they are: ("Making AIFF", "3 of 5 made AIFF"). `actions` are
    those of the whole batch, not of what is left, so a resumed batch keeps its words; `done` counts songs handled."""
    kinds = set(actions)
    if len(kinds) == 1:
        said = BATCH_ACTIONS[next(iter(kinds))]
    else:
        said = _CONVERT_AND_RENAME if kinds == {"convert", "rename"} else _MIXED
    return said.lead, f"{count(done)} of {count(total)} {said.done}"


def batch_done_words(results: Sequence[Mapping]) -> tuple[str, str]:
    """(`unit`, `text`) of what became of the songs a batch did, said behind their number: ("tracks", "upgraded, your
    cues stayed"), ("files", "made AIFF"). The words come from what the done songs' items did (`action`), with none done
    from every item's; a batch that did several things counts each ("2 made AIFF, 1 given its clean name"). `results`
    are a batch's rows, at least one."""
    done = Counter(r["action"] for r in results if r["state"] == "done")
    total = done.total()
    kinds = done or Counter(r["action"] for r in results)
    units = {BATCH_ACTIONS[k].unit for k in kinds}
    unit = units.pop() if len(units) == 1 else "track"  # files with a Same track or a placement among them: tracks
    unit += "" if total == 1 else "s"

    if len(kinds) > 1:
        each = [f"{count(done[k])} {_done_after(k, done[k])}" for k in BATCH_ACTIONS if done[k]]
        return unit, ", ".join(each) or _MIXED.done
    (kind,) = kinds
    return unit, (total and BATCH_ACTIONS[kind].alone) or _done_after(kind, total)


def _done_after(kind: str, n: int) -> str:
    """What `n` songs got by the action `kind`, said behind their number: "made AIFF", "given their clean names"."""
    said = BATCH_ACTIONS[kind]
    return said.after[n != 1] if said.after else said.done


def _of_files(results: Sequence[Mapping]) -> bool:
    """Whether a batch worked on files only (a Convert, clean names): a Same track or a placement makes them tracks."""
    return all(BATCH_ACTIONS[r["action"]].unit == "file" for r in results)


def not_done_title(results: Sequence[Mapping]) -> str | None:
    """Over the songs a batch skipped or failed: "2 not upgraded", "1 not discarded", "1 not added"; of files "1 left
    as it is". `results` are a batch's rows; None with none such."""
    n = sum(r["state"] in ("skipped", "failed") for r in results)
    if not n:
        return None
    if _of_files(results):
        return aiff_left_title(n)
    kinds = {r["action"] for r in results}
    said = BATCH_ACTIONS[kinds.pop() if len(kinds) == 1 else "same_track"]
    return f"{count(n)} not {said.skipped or said.done}"


def left_title(results: Sequence[Mapping]) -> str | None:
    """Over the songs a batch did not reach: "2 left", of files "2 still to do"; None with none."""
    n = sum(r["state"] == "planned" for r in results)
    if not n:
        return None
    return f"{count(n)} {'still to do' if _of_files(results) else 'left'}"


def batch_line(result: Mapping) -> str | None:
    """The one line a command prints over a finished batch: what was done ("2 tracks upgraded, your cues stayed.",
    "2 files: 1 made AIFF, 1 given its clean name."), then the two lists' titles ("1 not upgraded."). Nothing done:
    the titles alone. None for a batch without rows."""
    results = result["results"]
    done = [r for r in results if r["state"] == "done"]
    said = []
    if done:
        unit, text = batch_done_words(results)
        colon = ":" if len({r["action"] for r in done}) > 1 else ""
        said.append(f"{count(len(done))} {unit}{colon} {text}")
    said += [t for t in (not_done_title(results), left_title(results)) if t]
    return " ".join(f"{part}." for part in said) or None


def one_song_text(result: Mapping, note: str | None) -> str | None:
    """Why the one song of the batch `result` (one row) did not go (`BatchEnd.song_text`): its row's own message, else
    `note`, why the job ended early; None when it went."""
    row = result["results"][0]
    if row["state"] in ("done", "undone"):
        return None
    return row.get("message") or note


def batch_note(problem: Mapping | None) -> tuple[str, str] | None:
    """(`tone`, `text`) of why a batch ended early, from the failed job's `{kind, message}`: its own message, `info`
    when the person pressed Stop and `warn` for the rest. None for a batch that went through."""
    if problem is None:
        return None
    return "info" if problem["kind"] == "stopped" else "warn", problem["message"]
