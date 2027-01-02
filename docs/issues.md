# Open issues

Bugs, wishes and open checks that are noted but not done yet. The newest go at the top. Remove an entry once its fix is
committed. Moved here from `docs/archive/pre-public/2026-10-16-hub-plan.md` when that plan was archived (2026-10-20).

## 69. A file in `Upgrades ready/` can be left that no record names (found by issue 39 phase 6, fix part FX3-E9b, 2027-01-02)

- **Left behind already:** before the fix of the replacements' drop (it is now part of their journaled step), a crash or a
  step finished at a later start could leave the waiting version's file with no record. Nothing removes those files.
- **Still possible:** Don't want it and Move to Trash save first and delete the parked file after
  (`forget.apply`), so a crash between the two leaves it. Removing a song isn't a `run_op` step.
- Harmless apart from the space: Discjockey never reads such a file, and a new download takes another name.
- Recommended: no automatic deleting (the folder could hold a file a person put there). The sync's log names the files
  in `Upgrades ready/` that no record, no check's undo and no pending step names, and the person removes them in Finder.

## 66. A bought file that takes the old file's name leaves no rekordbox reminder and no undo (found by issue 39 phase 6, fix part FX3-E8, 2027-01-02)

- `version add-file` and the drop zone replace a file under its own name (a file outside a playlist folder, or a bought
  MP3 for a lossy AIFF). rekordbox's track keeps its path and plays the new file with the old cues, grid and analysis,
  and nothing says so: `Executor.place_bought` leaves no `rekordbox_check` (the sync's adoption of a file put in by hand
  never did). Nothing undoes it either; the old file is in `Superseded/`.
- Proposed: a check of its own for that one case ("rekordbox's track plays your copy now: analyse it again and check its
  cues"), as `placed_missing` leaves one for a file under the missing file's name. It is a new reminder on To-do, so it
  is the person's decision.
- An open check from an earlier step stays as it was after any replacement, with its words about the file before.

## 68. Removing a folder with an unfinished step says to connect its drive, whatever the step waits for (found by issue 39 phase 6, fix part FX3-E9a, 2027-01-02)

- `folders.PENDING_HERE` ("Connect its drive and open Discjockey again") also answers for a step that waits because the
  system refused a move (a permission, a file in use). The start's own message names the real cause; this one should not
  name a drive unless one is away.

## 63. Opening a report or a web page drops the engine's refusal (found by issue 39 phase 6, fix part FX3-W2a1, 2027-01-01)

- `open_report` (`pages/sync/EndScreen.svelte`, `lib/components/ProblemCard.svelte`) and `open_external` (`ExternalLink`,
  `Button` with a web `href`, `main.ts`, the Library's row menu) are called without reading the answer, so a press can do
  nothing without a word. "Show in Finder" had the same fault and is fixed (`lib/finder.ts`); the same shape fits here.

## 59. An away file is said two ways in places (found by issue 39 phase 6, fix part FX3-E2a, 2026-12-24)

- **A watched folder that isn't found is called a drive that isn't connected** outside the upgrade cards, To-do's Missing
  files and Don't want it / Move to Trash: the eligibility rules know only `away` (`rekordbox/eligible.py`), so Convert,
  Rename and CDJ words (`rekordbox/preview.REASON_WORDS`, `rbstep.py`, the AIFF plan's waiting rows) name a drive for a
  folder that was moved or deleted. The upgrade surfaces tell them apart by `words.upgrade_reason`; the others could too.
- **The stored marks outlive the fact until the next scan.** `views.file_state` says `offline` for a row the last scan
  marked away, and `file_missing` for one it marked missing, even when the file is back (drive replugged, file put
  back). A song's card then blocks New track ("Connect your file's drive first") while the dry run of a selection, which
  looks at the disk (`batches.present`), runs it.

## 57. Two small faults the pictures show (found by issue 39 phase 6, fix part W5e, 2026-12-23)

- **The Sync page's result card keeps a song's first spectrum** (`hub-ui/src/pages/sync/SyncCard.svelte`, V6.7/V6.8's
  card): it reads the picture once per `track_id`, so a later result for the same song while the card stays mounted shows
  the file from before. `PicturesFlow` (`lib/decisions`) already reads again on every change on disk: use it there.
- **The fake's plain `console` scenario says two things at once**: the banner reads "4 of 60" (`console.ts` LINES) while
  the Terminal sync the window follows says "Reading your playlists" and later "1 of 5" (the recorded stream). Only the
  `base-shell-console` picture shows both.

## 54. Until the next sync, Library playlist rows don't know the songs the last read linked (found by issue 39 phase 6, fix part E1a, 2026-12-22)

A read links a new playlist's track to a song you already have (by ISRC, or a Qobuz id) by adding an alias in the plan
only (`prep.state`); the records get it with the next sync. `views.library` takes those planned aliases for `track_link`
alone: its `_resolver(state)` (playlist rows, the Playlists column, the sidebar's counts) and `views.song_playlists`
(the details) know only the stored ones. So the new playlist's view lists the track as a row of its own, "Waiting ·
Downloads at the next sync", although the sync only links it, and the song's other rows don't name that playlist. Fix
direction: one resolver over the stored and the planned aliases for every answer that reads the playlists' records.

## 53. A context menu opened with the mouse doesn't take the arrow keys (found by issue 51's fix round F2, 2026-12-09)

`hub-ui/src/lib/components/ContextMenu.svelte`: only a menu opened from the keyboard (`focusFirst`) moves focus into
itself. A right-click menu leaves focus where it was, so the arrow keys, Home/End and Return do nothing until a Tab or
a click puts focus in the menu. A Mac menu opened by mouse takes the arrow keys at once. Fix in the block (focus the
menu itself on open, no item highlighted until a key is pressed), with its gallery shot pressing a key after a click.

## 52. Files from watched folders are second-class: To-do and the sync treat them differently (user, 2026-12-09)

Found in a real library: a sync's upgrade checks covered 32 lossy files, "no better version found yet" for most, while To-do's
"Fake lossless" group showed only 7. Of the library's 64 fake lossless files, 57 are the user's own (imported from
watched folders, `local:<n>`, in no playlist); only the 7 playlist songs are listed. The user's point: a file on the drive
is a track in the library like any other, so it must not be treated as a lesser class.

What differs today: `views.todo_listed` lists a song only if it is in a playlist, or is an own song with a parked upgrade
(`upgrade_ready`), or waits as missing (issue 43). So an own lossy, weak or fake file is checked by every sync
(`planner` rule 4, weekly upgrade check, Auto-upgrade swaps it) but never shows as a to-do, not even after the sync
found nothing. No design note gives a reason for the filter (it dates from the watched-folders work, `a9480aa5`).
The sync's result rows add to it: a checked file reads "FAKE · —" (the old file's quality, no cutoff, no "nothing found"
word) and an upgraded one still reads "UPGRADE READY" after the swap.

To solve (a later agent, after a design round for what is a product choice):
- Make own files first-class wherever a playlist song is: To-do's quality groups (Not found excepted: an own file has
  nothing to find), their counts and sub line, `todo list` and the other commands that read the same engine answer, the
  Dashboard and the Library's "Open in to-do". One rule in the engine, not a window copy.
- Do not rely on the findings above: they come from one sync and one screen. Look for every other place where a file
  from a watched folder is treated as a lesser class than a playlist song: each screen (Dashboard, Library, To-do,
  Sync, Playlists, Settings), each command and report, the planner's rules, the quality checks, upgrades and
  rekordbox steps, the counts and the words. Compare what a playlist song gets with what an own file gets, one
  feature at a time, and list every difference you find in the report.
- Audit every place that branches on `in_playlists` or `is_own` (`rg "in_playlists|is_own"` in `discjockey/` and
  `hub-ui/src`) and, for each, either remove the difference or write down why an own file must differ (for example
  "Find a version" has no playlist to take the Qobuz id from; hiding; the dim rule in `views.row_state`).
- Say in the sync's result rows what the check found (nothing better / better version parked / upgraded), not only the old
  file's quality. This is window wording that plan v2 phase 6 owns: check `.claude/scope-check.sh` first.
- README (To-do), `docs/hub-bridge-contract.md` (the "own songs are on To-do only under …" line) and tests follow.

## 50. After the music folder is moved, read commands show the Library folder at its old path until the first write (found by the V4.5b rehearsal, 2026-12-01)

When the config names a new music folder (the folder was moved, or the drive renamed), the Library row of the watched
folders keeps the old path in `library.db`. `folder list` (and any other read that lists the watched folders, the
window's Folders page included) then shows `Library/` at the old path, offline, until the first write job opens the
library and `db.sync_library_path` (discjockey/db.py; called from `db.save`, `db.end_step` and `db.migrate`) changes the row. Reads open the records read-only and never call it (it writes only when the path differs). Fix direction: let the row follow the configured folder at read time (the watched-folders read gives
`paths.library` for the `library` row, whatever the stored path says), or have the open of the library sync it once under
the lock the open already takes. Not touched by V4.5.

## 48. Discjockey keeps rekordbox's playlists in step with the synced playlists (user, 2026-11-24; to discuss and plan)

The user's flow today: after a sync, drag a playlist's `Library/<Folder>/` into the rekordbox playlist of the same name
with "skip duplicates". That can't stay complete or free of doubles: rekordbox tells tracks apart by path only, a song
that is in several playlists has its one file in only one folder (40 of the user's 546 playlist songs), and a song the
user owns in another version than the service's (an extended mix with cue points beside the downloaded edit) leaves two
files of it. Wish: Discjockey updates rekordbox's playlists itself after a sync, each holding exactly its playlist's
songs, pointing at the file that carries the cue points, with the master.db writer of issue 33 (backup, journal, undo,
rekordbox closed). Open questions for the design round: which rekordbox playlists it manages (the user's own of the
same name, adding only, or its own in a "Discjockey" folder that mirrors exactly, removals included); whether a version
the user owns counts as the playlist song (no download of the service's edit) or both are kept; songs removed from a
playlist; the CLI command (agent-ready). Found while cleaning up a real library: until it exists, the second versions
were moved out by hand and those playlist songs wait as missing (don't Download again).

## 46. The Playlists change panel words the rekordbox and undo notes itself (issue 39 phase 3 fix round, 2026-11-22)

`ChangePanel.svelte` (the save question's warning card) joins the window's own constants `R1`, `R2`, `U1` from
`tidyModel.ts`; the Moves panel shows the engine's `TidyPreview.rekordbox` and `undo_note`. Same sentences, two sources
(a window-computed sentence: design §9.1). Fix: `ChangePreviewTidy` (`preview_playlist_change`) carries the two notes from
`views.REKORDBOX_NOTES` / `views.UNDO_NOTE`, the panel shows them, `R1`/`R2`/`U1` go; shape, fake, contract and the
vitest data of `ChangePreviewTidy` change in one commit. Until then `U1` holds the engine's current word.

Engine half done (issue 39 V4.2a): `ChangePreviewTidy` carries `rekordbox` and `undo_note`, with shape, fake, contract and
the vitest data. The panel showing them and `R1`/`R2`/`U1` going: phase 6.

## 41. To-do multi-select for the other groups' actions (Hide, Find a version, …) (2026-11-08)

Issue 33's stage B gives To-do a selection model and a selection panel for the Upgrade ready group (Replace, Discard)
and the check group ("Done, checked in rekordbox"). The other groups still act on one track at a time: Hide, Find a
version, Mark as bought and the like. Every action should take one track, a selection or all eligible ones (the rule
for file actions). Reuse the stage B model (`lib/decisions`); each action needs its console command too (issue 39).

## 40. rekordbox follows Discjockey's own moves; what Discjockey does with moves made by hand (user, 2026-11-07)

**Follow Discjockey's own moves** (issue 33's stage E, after its stage B live test). When Discjockey moves a file (a
tidy-up and its undo, a folder rename on disk, a swap out of `not_lossless/`, a duplicate to `Superseded/`, any move
batch), it points rekordbox's track at the new path itself, so the user never needs Relocate for them. The same engine
and safety as issue 33's design (`docs/2026-11-07-rekordbox-repoint-design.md` §5: rekordbox closed, backup per
batch, journal, undo per field, refusals). A move never waits for rekordbox: the repoint of a batch made while
rekordbox runs is queued and done once it is closed, and Relocate still works meanwhile because a move keeps the name.
Needs its own short design round (where the queue shows, what an undo of the move does to the repoint).

**Not for moves the user makes by hand** in Finder: those stay with rekordbox's own (Auto) Relocate. Instead, an
audit of what Discjockey itself does, written down and pinned by tests, then said in plain words in the manual (docs/manual.md): a file
moved or renamed inside one watched folder, between watched folders, to another drive, out of every watched folder
(waits as missing in To-do, never downloaded by itself: issue 43, manual "Missing files"), copied instead of moved (a duplicate), and a whole watched
folder moved or renamed (today it waits as "Folder not found"). Today's behaviour: inside `Library/` and the watched
folders a file is found again by its content key, with no new download or import (manual, `scanner.py`).

## 39. Discjockey fully usable by an AI agent: audit, agent docs, commands (user, 2026-11-07)

The user's wish: any AI agent they point at Discjockey (Claude Code, Codex, …) can run it fully and safely: sync,
upgrades, the To-do answers, Library and folder actions, Settings, and reading every screen's state. The development
rule is in `CLAUDE.md` ("Agent-ready"). Phase 1 of plan v2 (`docs/2026-11-15-agent-cli-plan-v2.md`) built the command
line's frame (`discjockey/cli/`, `discjockey help --json`) and the rekordbox, upgrade, AIFF, batch, check, folder,
settings, library, report, to-do and track commands; the other phases follow. Background: on 2026-10-31 an agent
repointed 38 rekordbox entries for the user with throwaway scripts of its own rather than through Discjockey.
- **Audit:** list every hub bridge method (`hub/api.py`) and screen (`hub/views.py`). For each, say whether an agent
  can reach it today and how (command, flags, output, exit code), and where it can't.
- **Design the agent surface:** console commands that run without prompts, `--json` output, exit codes for ok, busy
  and failed, and progress an agent can follow. Weigh whether an MCP server (tool calls) should be added on top, and
  how an agent finds the user's music folder and support folder.
- **Agent docs:** what Discjockey is, the safety rules an agent must keep (the invariants: lock, Qobuz protection,
  never delete, never move outside a batch the user started, dry run first), and every command with an example. Put
  them where agents look (e.g. `AGENTS.md` at the repo root, plus a README section for users who point their agent
  at the app). Hand-written `AGENTS.md` for v1.4.0 done 2026-11-24 (Commands for scripts and agents moved out of
  CONTRIBUTING.md into it); V8.1 generates the rest (`help agents`, `help concepts`, `help --markdown`, T11) and keeps
  AGENTS.md current.
- **Pin it:** a test that fails when a bridge method has no command or no agent-docs entry.
- The 33 work (rekordbox repoint) has its commands under the rule (phase 1): `rekordbox status | preview | backups |
  restore`, `upgrade list | apply | discard`, `track undo`, `batch list | show | resume | undo`, `check list | done`,
  `aiff convert | rename`, `settings show | set auto-upgrade`, `sync run --auto-upgrade-only`. The whole sync is `sync read`
  then `sync run [--plan …] --json` (the bare `discjockey --yes --json` is gone, V4.1b).
- For V3.4's hand pages (end of phase 6): `question list` and `duplicate list` print the generic page, not the To-do hand
  page (`HAND_PAGES` in `discjockey/cli/render/__init__.py` has no entry for them, as it has for `todo list`).

## 33. Lossless AIFF for imported files, with rekordbox pointed at them (user, 2026-10-31) — stage E open (issue 40)

Design: `docs/2026-11-07-rekordbox-repoint-design.md` (the user's answers and wishes A–C built in; stage E is issue 40).

**Stage A** is merged into main (43e6797: the read side, New track lined up, `rekordbox status` / `preview`); its live
check is pending (`docs/2026-11-07-rekordbox-stage-a-plan.md` §8). **Stage B** is merged into main
(0c2261b, verify 1081 shots green): the rekordbox write side, backups and restore,
Same track for any format as one AIFF batch with undo, Upgrade all, To-do multi-select, the batch check card and the
console commands (`upgrade …`, `batch …`, `rekordbox checked | backups | restore`); its live test is plan stage B §9.

**Stage C** is merged into main (de95052, verify 1129 shots green): Auto-upgrade on sync (Setup and Settings switch,
on by default; the sync's last phase as one AIFF batch with its backup and undo; `auto_refused` / `auto_waits`; the
end screen's Upgraded / Still waiting / Couldn't go in; `settings auto-upgrade`, the run's `--json` block); its live
test is plan stage C §9, before any release.

**Stage D** is merged into main (verify 1216 shots green): Convert to AIFF, Give it its clean name, To-do's **Won't play well on CDJs** group
with Convert all, and **Make all lossless files AIFF** (Library's **Make AIFF…**, wish C), each as one AIFF batch with
its backup, undo and check card; console `convert` (`--all <view>`, `--all cdj`) and `rename` (CONTRIBUTING); rehearsal on a copy
216 checks passed. Its live test is plan stage D §9, before any release.

**Still open:** stage E is issue 40. The live tests of stages A–D (each plan's last section) wait for the user.

**Facts the later stages build on:** cues and beatgrid live at rekordbox's track, not in the file; Relocate matches on
file name only; rekordbox keeps following files it finds anywhere in a watched folder; every write to the user's
rekordbox library happens with rekordbox closed, after a backup, with an undo.

## 24. Identify files by their sound (AcoustID) — agreed design, a stage after stage 6

Audit 2026-11-05: parked, nothing of it is built (no AcoustID, `fpcalc` or Chromaprint code or licence file, no Settings
switch). The "check first" of layer 1 is answered: `identify.compare` already uses the lengths (`SAME_LENGTH_MS`,
`CERTAIN_MS`, `PLAUSIBLE_MS`), so only layers 2 and 3 are new.

Follow-up of `docs/2026-10-23-library-and-sources-design.md` (§1 out of scope, §10.3). Today files are identified
only from tags and file names. Design agreed with the user on 2026-10-29 (limits checked on acoustid.org/webservice,
acoustid.biz and the MusicBrainz rate-limiting page that day):

- **Off by default.** One switch in Settings, with one plain sentence saying what it sends.
- **Layer 1, local, nothing sent.** Tags and file name as today. New: compare the file's length with the matched
  playlist track's length (Spotify and Qobuz give it). A large difference means wrong tags or another version (radio
  edit vs extended mix). Check first whether `identify.py` already uses the length.
- **Layer 2: a fingerprint is sent only for** (a) files nothing identifies, (b) unsure matches that would become a
  question, (c) confident matches whose length doesn't fit. A file whose tags match and whose length agrees sends
  nothing.
- **Layer 3: the answer is evidence, never a re-tag.** If the sound agrees with a playlist track, link it without
  asking. If it disagrees with the tags, the question shows both ("Tags say X · the sound says Y"). If AcoustID doesn't
  know the track, behave as today. **An answer the user already gave always wins.** Never rename or re-tag a file.
- **What is sent:** the Chromaprint fingerprint, the duration and the app key. No names, paths, tags or email.
  The MusicBrainz User-Agent gives the GitHub repo URL as its contact, never an email.
- **Limits.** AcoustID is free for non-commercial and open-source apps, at most 3 requests per second, one request
  per file (no batch lookup), and needs a registered app key. It asks to be told in advance of significant traffic.
  MusicBrainz allows 1 request per second per IP and answers 503 above it. Its User-Agent must name the app and a
  contact. Pace AcoustID at 1 per second at most. Call MusicBrainz (for the ISRC) only when a file needs it for an
  upgrade search. Store every answer keyed by the file's content key, so a file is never sent twice. Expected volume:
  about 10 % of a library, once, then only new files.
- **Service unavailable** (offline, down, slow, 503 or 429): nothing waits for it. Import and sync finish as today.
  Local checks still run. Files wait in a queue that is tried again on the next sync, with a growing pause between
  tries and no fast retries. Late answers settle their questions automatically. No banners: one quiet line under the
  switch ("AcoustID unreachable (last tried 14:02) · 12 files waiting"). A missing or failing `fpcalc` is handled the
  same way.
- **Needs:** a registered AcoustID app key; `fpcalc` bundled, with its licence in `packaging/licenses/`.
- **Before the release:** write to AcoustID. Ask whether the 3 per second is counted per app key (shared by every
  user) or per IP, and give the expected traffic. This is outward-facing: only with the user's go and wording.
- **Later wish, nothing sent:** compare fingerprints locally to find the same song in different formats (MP3 vs FLAC).
  Today only same-file duplicates are found.
