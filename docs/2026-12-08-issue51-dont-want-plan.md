# Issue 51: Don't want it, and Move to Trash — plan

Branch `feat/issue51-dont-want` (from main 6691843a, v1.6.0 + the issue 51 entry). A design brief: decisions,
interfaces, words and the behaviours each group's tests pin; the implementers read the code and write it.

## 0. The problem and the user's fixed wishes

The user kept their own version of nine songs and put Discjockey's downloads in the Trash. To-do's Missing files
group then offered only Download again for those playlist songs (Remove is only for a song in no playlist: D11), and
a song on Never download whose file is missing sat in the group with a disabled button and no way out. The user: "no
hiding stuff i want trash gone not clogging my ui". Fixed wishes (kept as stated):

1. **Don't want it** for songs whose file is missing: the song's records are forgotten and it leaves To-do and the
   Library entirely (no hidden rows); a playlist song also goes on Never download; an own song in no playlist gets
   what Remove does today. One or several. To-do's Missing files group, the Library's right-click on such a track, a
   command (`--dry-run`, `--yes`, `--json`, `--all`). Reversible through Never download.
2. **Move to Trash** for a track whose file is there: the file goes to the macOS Trash (Finder's Put Back brings it
   back), never a permanent delete; the records are forgotten as in 1. A confirmation names the files and warns when
   rekordbox's collection holds any of them (read only). One or several. Library right-click and a command.
3. The invariant becomes "never deletes a music file permanently: a file goes only to the macOS Trash, and only when
   the user picks Move to Trash" (CLAUDE.md, README, manual, AGENTS.md).

## 1. Decisions

- **D1 Don't want it replaces Remove from library.** The action `remove` (missing.py, `select.REMOVE_MISSING`,
  `missing remove`) becomes `dont_want` for every song whose file waits as missing: an own song in no playlist gets
  exactly what Remove did (forgotten, its parked download deleted), and a playlist song gets that plus Never
  download. Reason: one action with one name for "I don't want this song any more"; two buttons that mean the same
  for own songs would be a duplicate path. `missing remove` goes into the parser's `MOVED` ("say `missing
  dont-want`"); no alias (no updater niceties).
- **D2 A song's actions.** Every missing song has Don't want it. A playlist song not on Never download keeps
  Download again as its main action and gets Don't want it as a second button (`also`). A song on Never download
  (playlist or not) and an own song have Don't want it as their main action and no second button. Reason: the stuck
  state of issue 51 (Never download + missing file = a disabled button only) is gone because the song's action
  follows what can run; nothing is hidden or forgotten without the user's press.
- **D3 Never download not taking a missing file out of the group is a bug, fixed by D2, not by hiding.** Never
  download stays what it is (the sync leaves the song out); it does not forget records by itself. The group keeps
  listing the song until the user presses Don't want it (or puts the file back). Reason: "no hiding" — a song that
  silently left To-do but stayed in the Library would be the hidden row the user does not want.
- **D4 A forgotten playlist song's Never download entry keeps its tokens.** The never entry is keyed by the song's
  playlist key (an own song linked to a playlist song, `local:<n>` with `in_playlists`, uses its first non-own
  alias) and carries `tokens`: every playlist token of the song (key and non-own aliases). The planner's `_resolve`
  and `views._resolver` map each of those tokens to the never key while no live record holds them (records win:
  `setdefault` after the records' aliases). Reason: once the record is gone nothing else knows that tokens X, Y and Z
  were one song; without this the playlist order would decide which token the plan uses, the Sync page's undo could
  miss it, and the user's own file could be linked to a song they said they don't want. Old never entries (no
  `tokens`) behave exactly as today. No schema change: `never.data` is JSON.
- **D5 Never download songs leave the Library's playlist views.** A playlist view and the sidebar's song counts
  (`views._playlist_songs`, both callers) leave out every song on Never download. Reason: wish 1 ("leaves the
  Library entirely"); a never song shown as "Waiting" was a wrong word already (it never downloads). The way back is
  where it is today: the Sync page's Never download list (Download) and `track download <key>`. The user named
  Settings; the list is on the Sync page, and this plan does not move it (say so in the report).
- **D6 Taking a song off Never download brings it back cleanly.** `never_download(..., never=False)` pops the entry
  with its tokens; the next plan sees no record and no never, so it plans a download (or links a file of the user's
  own that is certainly the same song, or asks "Is this the same song?"). The old record (answers, rejected sources,
  rekordbox check) is gone for good: that is what Don't want it said. The rehearsal pins this path (§7 R6, R7).
- **D7 Move to Trash is its own action with the same forgetting.** New bridge pair `move_to_trash_preview(track_ids)`
  (read) and `move_to_trash(track_ids)` (write job, kind `trash`), command `track trash`. Per song: its file goes to
  the Trash, then the song is forgotten as Don't want it forgets it (D4 for a playlist song). The forgetting is one
  shared function (§2.1), so the two actions cannot drift.
- **D8 The Trash goes through Finder.** `NSFileManager.trashItemAtURL` (pyobjc is already in the app through
  pywebview) does not record the original place on many macOS versions, so Finder offers no Put Back; Finder's own
  `delete` does. So the seam `discjockey/macos_trash.py` asks Finder over Apple Events (`/usr/bin/osascript`, the path
  passed as an argument, never spliced into the script), one file per call (each result is its own, Stop works
  between files), and returns where the file went. Cost: macOS asks once "Discjockey wants to control Finder"; the
  app's Info.plist gains `NSAppleEventsUsageDescription` (the app has no hardened runtime, so no entitlement). A
  refusal (-1743) is the reason `finder_refused` with the person step to allow it; no silent fallback to a Trash
  without Put Back. No new dependency.
- **D9 A file whose drive has no Trash is refused.** Before Finder is asked, the seam checks the volume is local
  (`NSURLVolumeIsLocalKey` through Foundation); a network drive is `no_trash`. Reason: Finder deletes such a file
  immediately after its own dialog — a permanent delete the invariant forbids.
- **D10 The tests' Trash is a folder.** `DISCJOCKEY_TRASH=<folder>` makes the seam move the file into that folder
  (name kept, ` 2`, ` 3` … before the extension when taken) and skip Finder and the volume check. `tests/conftest.py`
  sets it for every test (autouse, beside `DISCJOCKEY_REKORDBOX`), and a test pins that it is set. The rehearsal sets
  it too. Nothing in the suite can reach the real Trash.
- **D11 Move to Trash is journaled, not a batch.** A pending op of kind `trash` is journaled (`db.journal_step`)
  before the first file goes; after the files the job forgets the songs whose file went (one `save_state`), deletes
  their parked downloads, and drops the op. `library.recover_pending` finishes a crashed op
  (`trash.recover_trash`): a song whose recorded path is still its record's and whose file is not there any more
  (its drive connected) is forgotten as planned; a file still there keeps its song; an offline drive waits (as a
  step does). Idempotent. Reason: the invariant "a file change without the journal is a bug", and after a crash the
  user must get what they asked for, not songs back in Missing files. It is no move batch and has no undo in
  Discjockey: Put Back is the undo, and the operations log (`ops.log_operation`, "moved to the Trash") records where
  each file went.
- **D12 Put Back afterwards.** The forget deletes the song's file row (the file is gone when the save runs: the order
  is files first, records second), so a file put back is a new file to the scan: the import makes it a song of the
  user's own at its old place, and rekordbox finds it again by its path. For a playlist song it stays on Never
  download until the user takes it off; then the next plan links that own file to the playlist song (certain match)
  or asks "Is this the same song?". The confirmation says this in one sentence.
- **D13 Parked downloads and Superseded copies.** A song's parked better version in `Upgrades ready/` is deleted with
  the song (as Remove and Discard do today: Discjockey's own download, never placed). Copies in `Superseded/` are no
  record of the song and stay (the user's to delete, `library superseded` lists them). Concern raised for wish 3:
  the literal sentence would be false while Discard and Don't want it delete parked downloads, so the invariant text
  names that one exception (§6); not a watering down, a true statement.
- **D14 The Library right-click.** A row carries `removal` (engine): `dont_want` "Don't want it…" for a row whose file
  waits as missing, `trash` "Move to Trash…" for a row whose file is here, `never` "Never download" for a playlist
  song with no file (Waiting or NOT FOUND: the existing `never_download`, no question, undoable on the Sync page; with
  D5 the row then leaves the playlist view), null for an offline or folder-not-found row. The item acts on the
  selection when the right-clicked row is in it, else on the row; the window sends the keys and the engine's
  preview says per song what runs and why not. Reason: the user asked for a right-click way to get rid of ghost
  rows; NOT FOUND rows are ghosts too and Never download already is their answer. Check first (G1b):
  `never_download` refuses a song the sync plan lacks (`_never_checked`); a NOT FOUND song not due for another look
  may be such a song. `removal` is `never` only for a row the plan holds (`views.library` gets the plan's keys from
  the api's prep, as it gets `planned`), else null.
- **D15 Several songs.** To-do: the Missing files selection panel's second button becomes "Don't want it · {n}…";
  Select all and `missing dont-want --all` act on the group's songs not hidden whose Don't want it can run
  (`all.dont_want`). Library: multi-select (files scope, which holds missing-file rows) + right-click. `track trash`
  takes named songs (and `--rows`, check first) but has no `--all`: the window has no "trash all" button.
- **D16 The engine words everything.** Labels, confirm titles and bodies, the file list, the rekordbox warning, the
  per-song will/why-not words and the job's line are the engine's (`missing.py`, `trash.py`); the window shows them.
  Existing window logic of the Library menu (`rowInTodo`, `playable`) is phase 6's and is not touched.

## 2. Engine (G1a, G1b)

### 2.1 `discjockey/forget.py` (new, G1a) — forgetting a song

Pure but for `apply`: the one place that knows what "forget this song" means.
- `never_entry(key, e, today) -> tuple[str, dict] | None`: None for a song in no playlist (`in_playlists` false);
  else `(never_key, {"artist", "title", "folder", "at", "tokens"})` (D4). Check first: that an own song linked by
  "Yes, same song" holds its playlist token(s) in `aliases` (planner `_resolve`, `tracks[key].setdefault("aliases",
  [])`); an own linked song with no non-own alias gets no never entry and the report says so.
- `forget(state, keys, today) -> list[Forgotten]`: removes each song from `state["tracks"]`, adds its never entry
  (an existing entry for the same key is replaced, tokens merged), and returns per song `{key, before, never_key,
  parked}` (`parked`: the upgrade file to delete after the save). Does not save.
- `apply(paths, state, forgotten, *, when, what)`: `library.save_state` once, then `library.delete_parked` per
  parked file (a `ValueError` leaves the file and adds the existing note), then `ops.log_operation(... what ...)`
  per song, then `rep.write_not_lossless`. Missing's `dont_want` and the trash job both call `forget` + `apply`;
  `missing.remove` and its body go.

### 2.2 `missing.py` (G1a)

- `DONT_WANT = "dont_want"` replaces `REMOVE`; `ACTIONS = (DOWNLOAD_AGAIN, DONT_WANT)`; `ACTION_WORDS[DONT_WANT] =
  "Don't want it"`; `action_label` adds "…" for it.
- `action_for(key, e, state)`: `download_again` for a song in a playlist that is not on Never download, else
  `dont_want` (D2). `also_for(key, e, state)`: `dont_want` when the main action is Download again, else None.
- `why_not(key, e, state, action)`: `wrong_action` only for Download again on a song whose action isn't it;
  Don't want it's reasons are `not_missing`, `away`, `found_twice`, `check_open` (Remove's today). `never`
  disappears from Download again's list (a never song's action is Don't want it) — keep the key in `REASONS` only
  if a test or the CLI still needs it (check first; else delete it).
- `view(...)`: as today for the main action, plus `also: {action, label, tone: "danger", why_not, words,
  foot_note, will} | None`.
- `will_words`: Download again as today; Don't want it: "Forgotten, and never downloaded again" (playlist song) or
  "Forgotten from your library" (own song).
- `preview`: items gain `never: bool` (the song goes on Never download); `confirm` is `confirm_for(DONT_WANT,
  rows)` (§4 words); `button` "Don't want it · {n}…".
- `summary`/`run_words` for Don't want it (§4).
- `dont_want(paths, keys, *, now, state)`: fresh `why_not` per song (a changed song is `skipped`), then
  `forget.forget` + `forget.apply(what="don't want")`. The job keeps Remove's scan first (a file put back since the
  last scan links again and its song is skipped as `not_missing`).
- Hints (`_hint`): To-do: Download again's hint ends "Or download it again at your next sync, or let it go with
  Don't want it."; Don't want it's "Or let it go with Don't want it." Library (`hint_library`): "… Or open it in
  To-do to download it again, or right-click it and choose Don't want it." / "… Or right-click it and choose Don't
  want it." `HINT_REMOVE_PARKED` stays as Don't want it's parked sentence.

### 2.3 Planner and views for D4 / D5 (G1a)

- `planner._resolve` (and so `plan` and `desired_folders`): seed `index[token] = never_key` for every never entry
  with `tokens` whose key has no record, after the records' aliases and never over them.
- `views._resolver`: the same seeding (setdefault). `views._playlist_songs` leaves out songs whose resolved key is in
  `state["never"]`; check first whether the sidebar's count (views ~1300) and `songs.listed` then agree with the
  Sync page's count of the playlist, and pin it.
- `views.todo` group `missing_file`: `all = {download_again, dont_want, label}`, counting a song for Don't want it
  when its main action or `also` is Don't want it and can run.
- `select.DONT_WANT = "dont_want"` replaces `REMOVE_MISSING` (`dont_want_ids`: the group's items not hidden whose
  main or `also` action is Don't want it and can run).

### 2.4 `discjockey/macos_trash.py` (new, G1b) — the seam

- `refusal(path) -> str | None`: `no_trash` for a file on a volume that is not local (D9); None under the seam.
- `send(path) -> str`: moves one file to the Trash and returns its new absolute path. Under `DISCJOCKEY_TRASH` a
  plain rename into that folder (D10); else `osascript` running `tell application "Finder" to delete (POSIX file
  (item 1 of argv))` and returning the trashed item's POSIX path; timeout 60 s. Raises `TrashRefused(reason,
  detail)`: `finder_refused` (error -1743, -1744), `trash_failed` (any other error, Finder's message in `detail`).
- Module docstring: why Finder and not NSFileManager (D8), the seam, and that nothing else in Discjockey removes a
  file from a watched folder.

### 2.5 `discjockey/trash.py` (new, G1b) — Move to Trash

- `REASONS`: `no_song` "Discjockey has no record of this song.", `no_file` "This song has no file.", `not_here`
  "Its file isn't there now: choose Don't want it for it.", `away` "Its drive isn't connected; plug it in first.",
  `folder_missing` "Its folder isn't found; put it back first.", `check_open` (missing's words), `no_trash` "Its
  drive has no Trash, so Discjockey leaves the file alone.", `finder_refused` "macOS didn't let Discjockey ask
  Finder to move files to the Trash. Allow it in System Settings › Privacy & Security › Automation, then try
  again." (the app is named by the `allow_finder` step: the Terminal for a command), `trash_failed` "Finder couldn't move it to the Trash: {detail}", `stopped` "Stopped
  before its turn."
- `why_not(key, e, state, away, exists) -> str | None` (pure; `views.file_state` decides here / offline /
  folder_missing / file_missing).
- `preview(state, keys, place, away, exists, rekordbox) -> dict`: `{items, n, skipped, words, confirm, rekordbox}`
  (§3 shape). `rekordbox` is what the api read (§3.2).
- `run(paths, keys, *, now, state, cancel, away, emit) -> list[ItemResult]`: per song again `why_not` +
  `macos_trash.refusal`; journal the op `{kind: "trash", op_id, songs: {key: {path, never, parked}}}` with the songs
  that will run; send each file (Stop between files: the rest `stopped`; `finder_refused` stops the run, the rest
  get the same reason); then `forget` the songs whose file went + `forget.apply(what="moved to the Trash")` with the
  Trash path in each log note; drop the op. Progress events per file (the existing per-item event kind the missing
  job or a batch uses; check first which one the window's progress reads).
- `recover_trash(paths, state, op)` (D11), dispatched from `library.recover_pending`; `library.op_paths` returns a
  trash op's `songs[*].path` (so `NameReserver` keeps those names until it ends). Check first: that every job's
  `_begin` runs the recovery before a scan can mark those files missing (`rescan_library` and the import too).
- `ItemResult {track_id, state: "done"|"skipped", reason, words, trashed_to}`.

### 2.6 rekordbox (G1b)

Read only, through `HubApi._read_rekordbox(reading)` (the shared reader lock, `writing` / `unreadable` / `none`
answered, never raised): one `index()` and `entries_for(path, index)` per file of the songs that will run. Nothing
in this plan writes master.db or touches rekordbox's analysis files.

## 3. Bridge, shapes, catalog

### 3.1 Changed (G1a)

- `missing_files_preview(track_ids, action)` and `missing_files(track_ids, action)`: `action` is `download_again` |
  `dont_want` (`remove` is `bad_args` with the usage words). The job (kind `missing_files`) runs `missing.dont_want`
  for `dont_want`, after the scan Remove had.
- Shapes (`shapes/todo.py`): `MissingAction` literal `download_again | dont_want`; `MissingView` gains
  `also: MissingAlso | None` (new shape: `action: Literal["dont_want"]`, `label`, `tone: Literal["danger"]`,
  `why_not`, `words`, `foot_note`, `will`); `MissingAll` `remove` → `dont_want`; `MissingPreviewItem` gains `never:
  bool`; field docs reworded (no "Remove"). `MissingConfirm` keeps its shape.
- Catalog: `missing remove` → `missing dont-want` (J, `needs_yes`, `dry_run="missing_files_preview"`, example
  `missing dont-want --all --dry-run`, `ALL_OF` → `select.DONT_WANT`, `MISSING` tuple, `CONFIRM` row from §4);
  `MOVED["missing remove"]` says `missing dont-want`. `api.py` line ~106's list of commands with no plan binding
  names the new word.
- Fake: the builders of the Todo missing item, `MissingAll` and `MissingPreview` follow the shapes; the window's TS
  that names `'remove'` (`missingModel.ts`, `flows.svelte.ts` `MissingFlow`/`MissingPreviews`,
  `MissingSelection.svelte`, todo `Details.svelte`) is renamed mechanically to `dont_want` so `npm run check` stays
  green. No new UI in G1a.

### 3.2 New (G1b)

- `move_to_trash_preview(track_ids) -> TrashPreview` (read; holds no library lock; the rekordbox read as §2.6):
  - `items: TrashPreviewItem[]` in the order asked: `{track_id, artist, title, file (the file's name), place (the
    Folder column's words), will, reason (TrashReason | null), words (will words or the reason's), never (goes on
    Never download), upgrade_waiting, in_rekordbox (int | null: rekordbox tracks holding the file; null: not
    known)}`;
  - `n`, `skipped`, `words` (§4), `confirm: TrashConfirm | null` (null when none will run): `{title, body,
    confirm_label: "Move to Trash", tone: "danger", files: [{name, place}] (the files that will go, in order),
    note: {title, text} | null (the rekordbox warning)}`;
  - `rekordbox: {state: "ready" | "none" | "unreadable", writing: bool, holding: int}` (`holding`: how many of the
    files that will go rekordbox's collection holds).
- `move_to_trash(track_ids) -> {job_id}`: write job kind `trash` (busy / console as every write job); result
  `TrashResult {results: TrashItemResult[], done, skipped, words, recovered}`; every song skipped ends the job
  `changed` with the result kept (the missing job's rule).
- `LibraryRow.removal: RowRemoval | null` (`shapes/library.py`): `{action: "dont_want" | "trash" | "never", label}`
  (D14). Built in `views.library`'s `row` (and the no-file rows of `_playlist_rows`); an `also` row too.
- Shapes regenerated (`uv run python -m discjockey.hub.shapes --export`); `contract.ts` gains both methods,
  `client.ts` their signatures and answer types; fake builders for `TrashPreview`, `TrashResult` and `removal` on
  the fake Library rows (every row kind gets the right value); `docs/hub-bridge-contract.md` only if a rule changes
  (it should not).
- Catalog: `_e("move_to_trash_preview", "", "R", built=True, locks={"rekordbox_r"})`; `_e("move_to_trash", "track
  trash", "J", 'track trash "Library/…/Artist - Title.aiff" --dry-run', params={"track_ids": TRACKS},
  needs_yes=True, dry_run="move_to_trash_preview", built=True, locks={"library"}, partial=("skipped",),
  answers=("changed", "refused"))`; `CONFIRM["track trash"]` (§4). Not in `ALL_OF`. Check first: whether `TRACKS`
  takes `--rows` by itself for a J entry, and whether the outcomes table needs `finder_refused` / `no_trash` as
  reasons (closed list, `hub/outcomes.py`: `finder_refused` → outcome `refused` with a person step "Allow Discjockey
  to control Finder", the System Settings path).
- `words.JOB_TITLES["trash"] = "Move to Trash"`. `packaging/app_info.py`: `NSAppleEventsUsageDescription`:
  "Discjockey asks Finder to move the files you choose to the Trash, so Finder's Put Back can return them." (check
  first: the packaging test that pins the plist keys).
- No new event: the jobs' existing `JobStarted` / progress / `JobFinished`.

## 4. Words (binding)

Don't want it (missing.py):
- Labels: button and menu "Don't want it…"; selection panel "Don't want it · {n}…"; confirm button "Don't want it".
- Confirm title: one "Don't want this song?"; several "Don't want these {n} songs?".
- Confirm body, its sentences in this order, each only when it applies:
  1. one: "Discjockey forgets this song, your answers about it and any better version waiting for it." / several:
     "Discjockey forgets these songs, your answers about them and any better version waiting for them."
  2. playlist songs: one "It is in your playlists and is never downloaded again: to get it back, choose Download
     for it under Never download on the Sync page." / several, k of n: "{k} of them {is|are} in your playlists and
     never downloaded again: to get one back, choose Download for it under Never download on the Sync page." (all:
     "They are in your playlists and are never downloaded again: …").
  3. own songs: one "If its file comes back later, it is added as a new song." / several "If a file comes back
     later, it is added as a new song."
- Will: "Forgotten, and never downloaded again" / "Forgotten from your library".
- Line (dry run / done): "Forgets {n songs}; {k} of them {is|are} never downloaded again{tail}." / "Forgot …";
  without playlist songs "Forgets {n songs}{tail}."; none: "Nothing to forget: {n songs are} skipped." (`tail` as
  today: "; 1 is skipped").
- `CONFIRM["missing dont-want"]`: "Don't want these songs? " + sentence 1 (several) + "Playlist songs are never
  downloaded again; to get one back, say `track download <track>`."

Move to Trash (trash.py):
- Labels: menu "Move to Trash…"; confirm button "Move to Trash".
- Confirm title: one "Move this file to the Trash?"; several "Move {n} files to the Trash?".
- Confirm body: sentence 1 as above with "the song" / "their songs" ("Discjockey forgets its song, your answers about
  it and any better version waiting for it."), sentence 2 as above, then always: "Finder's Put Back returns a file
  to where it was; Discjockey then adds it as a song of your own."
- `files`: each file's name and place (the dialog lists them).
- rekordbox note (`note`), only when it applies: holding k ≥ 1: title "In your rekordbox collection", text "rekordbox
  has {k} of these files and will show {it|them} as missing. Put a file back from the Trash and rekordbox finds it
  again with its cues. Removing a track in rekordbox deletes its beat grid and cues." (one file: "rekordbox has this
  file …"); unreadable or writing: title "rekordbox not checked", text "Discjockey couldn't look in rekordbox's
  collection just now ({the state words `rekordbox_words` gives}). If rekordbox uses these files, it will show them
  as missing."; `none` (no rekordbox on this Mac) or holding 0: null.
- Will: "Goes to the Trash; never downloaded again" (playlist song) / "Goes to the Trash".
- Line: "Moves {n files} to the Trash{tail}." / "Moved {n files} to the Trash{tail}."; none: "Nothing to move: {n
  files are} skipped."
- Reasons: §2.5.
- `CONFIRM["track trash"]`: "Move these files to the Trash? Discjockey forgets their songs, and playlist songs are
  never downloaded again. Finder's Put Back returns a file; Discjockey then adds it as a song of your own."

Library menu: "Never download" (no dots: it asks nothing and is undone on the Sync page).

## 5. Edge cases (each answer is binding; tests pin the starred ones)

| Case | Don't want it | Move to Trash |
|---|---|---|
| Song with several files | A song has one file row (`path`); copies are other songs (duplicates) or, for a missing file found in several places, unlinked rows: `found_twice` skip ✱ | Only the song's own file goes ✱ |
| File in an import folder | Same as Library/ | Allowed; the place words name the folder ✱ |
| Offline drive / folder not found | `away` ✱ | `away` / `folder_missing` ✱ |
| Network drive | n/a (no file) | `no_trash` ✱ |
| Parked upgrade | Deleted after the save (Remove's rule) ✱ | Same ✱ |
| Superseded copies | Stay | Stay (no record of the song) |
| Open rekordbox check (its undo store) | `check_open` ✱ | `check_open` ✱ |
| "Is this the same song?" question | n/a: a held playlist song has no record; the own song's file is there | Trashing the own song: the question goes stale and leaves To-do ✱ |
| Duplicate pair | Allowed | Allowed; the pair dissolves at the next plan ✱ |
| Own song linked to a playlist song | Never entry under its playlist token (D4) ✱ | Same ✱ |
| Song on Never download already | Main action is Don't want it (D2); the entry is replaced with tokens ✱ | Same entry rule ✱ |
| Hidden song | Allowed when named; not in Select all / `--all` ✱ | Allowed |
| Download again asked (`file_gone`) | Allowed from the Library / command (the user changed their mind) ✱ | n/a |
| A stopped AIFF batch names the song | Its Resume skips the gone song (check first: `batches.resume` with a key no longer in state) | Same |
| rekordbox running | Not read | Read as usual (running open); nothing written ✱ |
| rekordbox unreadable / a writer holds the lock | Not read | `note` "rekordbox not checked" ✱ |
| A job already running | `busy` / `console` (start of the job) ✱ | Same ✱ |
| Finder automation refused | n/a | `finder_refused`, the run stops, nothing forgotten for unsent files ✱ |
| Crash between files and save | Records-only: one save | Journal; recovery finishes or keeps per file ✱ |
| File put back from the Trash | n/a | New own song at its old place (D12) |

## 6. Docs (G1b)

- CLAUDE.md: intro "it never deletes a music file permanently"; Invariants first bullet becomes **"Never delete a
  music file permanently or overwrite one."** + "A file goes only to the macOS Trash, and only when the user picks
  Move to Trash (`trash.py`, through `macos_trash.py`, journaled). The one exception: Discjockey's own parked
  download in `Upgrades ready/`, never placed in the library, is deleted when the user discards it or doesn't want
  its song." The "files move only in a batch" bullet names Move to Trash as the user's own pick (no batch, Put Back
  is its undo). Layout rows for `forget.py`, `trash.py`, `macos_trash.py`; `missing.py`'s action names; the
  Commands row's `needs_yes` list (`missing dont-want`, `track trash`); tests row: conftest sets `DISCJOCKEY_TRASH`.
- README.md: the "Never deletes a music file" bullet and "Does it delete my files?" answer say "permanently" and name
  Move to Trash (to the macOS Trash, Put Back returns it). Keep the link test's limits.
- docs/manual.md: the Missing files paragraph (~369: Don't want it replaces Remove, a playlist song goes on Never
  download, the way back on the Sync page, the commands); the Library part gains the right-click items (Don't want
  it…, Move to Trash… with its rekordbox note and Put Back, Never download); line 45's "never deletes"; the command
  list (~533: `track trash`, `missing dont-want`).
- AGENTS.md: line 21 and 198 ("permanently"); safety rule 4 (the commands that take a file away: `track trash`, to
  the Trash, with the person's `--yes`; `upgrade discard` deletes the parked version); the task map rows (`missing
  dont-want` replaces `missing remove`; a `track trash` row).
- docs/issues.md: entry 51 removed.

## 7. Groups

Order: G1a → G1b → G2 → review → rehearsal → the user's live check. Each group runs only its touched tests while
working and the full suite once at the end, in the foreground (`uv run pytest -q | tail -3`, timeout 600000).

### G1a — Don't want it, engine + bridge + command (Sonnet, ~170k)

Read: this plan §0–§5; `discjockey/missing.py` (whole); `hub/api.py` `missing_files_preview`, `missing_files`,
`_missing_action`, `never_download`, `_never_checked`; `hub/select.py` (`_missing_ids` and the VERB_ALL part);
`hub/catalog.py` (CONFIRM, ALL_OF, MISSING, the `missing …` and `track never|download` entries); `cli/parser.py`
`MOVED`; `planner.py` `_resolve` (lines ~320–385) and the never check (~453–470); `hub/views.py` `_resolver`,
`_playlist_songs` and its two callers, `todo` (the `missing_file` part and its `extra`); `shapes/todo.py` (the
Missing shapes); `db.py` never table (load/save of `never.data`); hub-ui `lib/decisions/missingModel.ts`,
`MissingSelection.svelte`, `flows.svelte.ts` (`MissingFlow`), `pages/todo/Details.svelte` (the missing foot), the
fake's missing builders (grep `missing_files_preview` in `hub-ui/src/lib/bridge/fake`).

Changes: new `discjockey/forget.py`; `missing.py`; `planner.py`; `hub/views.py`; `hub/select.py`; `hub/api.py`;
`hub/catalog.py`; `cli/parser.py`; `shapes/todo.py` + regenerated `types.gen.ts` / `schemas.gen.json`; the CLI's
missing page words and goldens (grep `Remove from library` in `discjockey/cli/render` and `tests/cli_golden`); the
TS renames of §3.1; tests.

Keep: `missing_files*` names and answer shapes apart from §3.1; `missing download` unchanged; the `bridge` problem
fields; `ops.log_operation` per song.

Tests pin: (1) a playlist song's view: Download again main + `also` Don't want it; a never song: Don't want it main,
no `also`; an own song: Don't want it, no `also`. (2) `dont_want` forgets the song (records, answers, aliases), adds
the never entry with all tokens for a playlist song, none for an own song, deletes the parked file after the save
and never a path outside `Upgrades ready/`. (3) An own song linked to a playlist song: never key is its playlist
token. (4) Planner: after the forget, a read with the song's tokens in any order plans one never action keyed by the
never key, never a download and never a link to an own file; with the entry popped (`never_download(..., False)`)
the next plan downloads it. (5) Old never entries without `tokens` plan as before. (6) The Library's playlist view
and the sidebar count leave never songs out. (7) Group `all.dont_want` and `select.dont_want_ids` (hidden left out).
(8) The job: scan first; a song changed since the press is skipped with its reason; all skipped → `changed`.
(9) `missing remove` answers `bad_args` naming `missing dont-want`; `missing dont-want --all --dry-run` and `--yes`
through `cli/call.run`. (10) Words of §4 for one/several/mixed, exactly.

Check first: §2.1 (aliases of a linked own song); §2.2 `never` reason still needed; §2.3 sidebar count.
Open: none.

### G1b — Move to Trash, engine + bridge + command + docs (Sonnet, ~200k)

Read: this plan; `forget.py` and `missing.py` as G1a left them; `library.py` `run_op` docstring, `recover_pending`,
`op_paths`, `delete_parked`; `db.py` `journal_step`, `drop_pending`; `hub/api.py` `missing_files` (the job pattern),
`_read_rekordbox`, `_place`, `_away_roots`; `rekordbox/master.py` `PathIndex`, `entries_for`; `hub/views.py`
`file_state`, `library`'s `row`, `_playlist_rows`; `shapes/library.py` `LibraryRow`; `hub/catalog.py`;
`hub/outcomes.py` (reasons, person steps); `words.py` `JOB_TITLES`; `packaging/app_info.py`; `tests/conftest.py`
(the `DISCJOCKEY_REKORDBOX` fixture); `tests/rekordbox_helpers.py` `make_master`; hub-ui `bridge/contract.ts`,
`client.ts`, the fake's Library row builder.

Changes: new `macos_trash.py`, `trash.py`; `library.py` (dispatch, `op_paths`); `hub/api.py` (two methods);
`hub/views.py` (`removal`); `shapes/library.py` (+ the trash shapes, in `shapes/library.py` or a new section) and
the regenerated files; `catalog.py`; `outcomes.py`; `words.py`; `app_info.py`; `tests/conftest.py`; hub-ui
`contract.ts`, `client.ts`, fake builders; docs §6.

Keep: no write to master.db or analysis files; nothing deletes a file in a watched folder; the lock order.

Tests pin: (1) `send` under the seam moves into the folder with a free name; a test pins that conftest sets
`DISCJOCKEY_TRASH`; the Finder branch builds `osascript` with the path as an argument (subprocess patched, never
run) and maps -1743 to `finder_refused`. (2) `refusal` → `no_trash` for a non-local volume (the Foundation call
patched). (3) Preview: per-song reasons of §2.5 and §5; `confirm.files` in order; the rekordbox note for a
`make_master` library holding one file, for an unreadable one and for none. (4) Run: files to the seam folder,
then the records forgotten with never entries (D4) and parked files deleted; a song whose send failed keeps its
record and file; Stop between files; `finder_refused` stops the rest. (5) Crash: an op journaled with one file sent
and no save → `recover_pending` forgets that song only, drops the op, and is a no-op the second time; an offline
drive waits. (6) The file row is gone after the save (so a file put back is a new own song at the next scan:
`scan_library` + import on the tmp library). (7) `removal` per row kind (here, file_missing, offline, a no-file row the plan lacks,
folder_missing, Waiting, NOT FOUND, an `also` row). (8) `track trash` needs `--yes`, `--dry-run` answers the preview,
busy while another job holds the lock. (9) Words of §4 exactly. (10) The plist key.

Check first: §2.5 (progress event, recovery before scans), §3.2 (`--rows`, outcomes reasons, plist test).
Open: none.

### G2 — the window (Opus, ui-build, ~260k)

Read: CLAUDE.md "Critical rules" UI part; `docs/hub-design-language.md` only the parts found by `grep -n
"ContextMenu\|ConfirmHost\|danger\|one filled button\|NoteCard"` (the menu rule ~100–108, buttons ~218–232, the
blocks table rows for ContextMenu, Dialog, NoteCard, Button); `lib/components/confirm.ts`, `ConfirmHost.svelte`,
`ContextMenu.svelte`; `pages/library/LibraryTable.svelte` (the menu, `context`, `pick`), `libraryModel.ts`
(`rowMenu`), `Page.svelte` (how jobs and toasts are started there); `pages/todo/Details.svelte` (the missing foot),
`todoModel.ts` (`actionsFor` missing part); `lib/decisions/missingModel.ts`, `MissingSelection.svelte`,
`flows.svelte.ts` (`MissingFlow`); the fake scenarios of todo and library; `shots.json` of both pages.

Builds:
- To-do details foot: Download again (filled) and Don't want it… (danger) for a playlist song; one button
  otherwise; each disabled with its engine tip/Hint. `missingFoot` returns both from `missing` and `missing.also`.
- Selection panel: the second button is the engine's `button` of the `dont_want` preview (a song can count under
  both buttons; the engine says so).
- Library right-click: `rowMenu` adds the row's `removal` item last, after a separator if the block has one (check
  the block): its label from the engine. On pick: the keys are the selection when the row is in it, else the row;
  `dont_want` → `MissingFlow.dontWant(keys)` (preview → confirm → job → toast); `trash` → a new `TrashFlow`
  (`move_to_trash_preview` → confirm with the files and the note → `move_to_trash` → toast with the job's words);
  `never` → `never_download([id], true)` with the job's words as toast.
- Confirm with a list and a note: `ConfirmOptions` gains `items?: {name, place}[]` and `note?: {title, text}`, shown
  by `ConfirmHost` (a scrolling list under the body with a fixed max height, the note as a warn `NoteCard`): a
  central block change, so the gallery and the design-language doc get it in the same commit, with a decision-log
  line.
- Fake scenarios + `shots.json` entries: To-do foot with two buttons; never song (Don't want it only); selection
  panel; Library menu on a Missing row, a here row, a NOT FOUND row; the Don't want it confirm (mixed playlist and
  own); the Trash confirm with the rekordbox note, with "rekordbox not checked", and with twelve files (the list
  scrolls); the job's ended toasts.
- `*.test.ts`: `missingFoot` (both buttons), `rowMenu` with each `removal`, `TrashFlow` keys (selection vs row),
  the confirm options built from the engine's `confirm` (no word made in the window).

No shots taken by the builder (the shots agent does). `npm run check` and the touched vitest files while working;
`npm run build` at the end. Open: none.

### Review (Sonnet, ~120k)

One review of the whole branch against this plan: §1 decisions each honoured; §4 words verbatim; §5 starred cases
each with a test; the invariants (no permanent delete outside the parked exception, journal, lock, read-only
rekordbox, conftest seam); no window computation of a fact (§9.1); docs of §6. Touched tests only, no full suite.

### Rehearsal (Sonnet, ~110k) — on an APFS clone, in the session scratchpad

Setup: `cp -c -R` of a test library made for it (the fixtures' or a built scratch library with playlist songs, own
songs, two missing files, a parked upgrade, a `make_master` rekordbox library holding one file) into the scratchpad;
`DISCJOCKEY_SUPPORT`, `DISCJOCKEY_REKORDBOX` and `DISCJOCKEY_TRASH` all pointing into the scratchpad, printed first.
Never the user's library, support folder, rekordbox or Trash.

- R1 `missing list --json`: each missing song's action; a playlist song carries `also` Don't want it.
- R2 `missing dont-want --all --dry-run`: the §4 line and confirm; nothing changed (`library.db` unchanged hash).
- R3 `missing dont-want --all --yes`: `missing list` empty; `library` and `todo list` show none of them; `sync run
  --dry-run` lists the playlist songs under Never download and downloads none; the parked file is gone.
- R4 `track trash <here track> --dry-run`: names the file, the rekordbox note for the file `make_master` holds;
  `--yes` moves it into `DISCJOCKEY_TRASH`; records gone; never entry with tokens (read through `help`'s read
  commands, never SQL by hand).
- R5 Put back by hand (`mv` from the seam folder to the old path), `library scan`: the file is a new own song
  (`track show`), not in a playlist.
- R6 `track download <never key>` for the trashed playlist song, `sync run --dry-run` (stored read): it links the
  put-back own file (or asks "Is this the same song?"); record which.
- R7 `track download <key>` for a song R3 let go: `sync run --dry-run` plans its download.
- R8 `missing remove --all --yes` answers `bad_args` naming `missing dont-want`.
- R9 Busy: with the library lock held by a small scratch script, `track trash … --yes` answers busy, exit code as
  `help --json` lists it.

The report lists each step's command, what it showed and pass/fail; the scratch clone is deleted at the end.

## 8. The user's live check (after merge, needs a human)

In the app on a scratch song of their own: Move to Trash… once (macOS asks to let Discjockey control Finder: allow);
in Finder's Trash the file offers **Put Back**; put it back and the Library shows it as their own song. If Put Back
is not offered, D8 is wrong for their macOS and the seam needs another way (report, don't work around).
