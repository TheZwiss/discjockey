# Discjockey hub — bridge contract (Part B → Part C)

## Shapes

Every payload shape is a `TypedDict` in `discjockey/hub/shapes/` with each field's meaning beside it; this document keeps
the rules only. `uv run python -m discjockey.hub.shapes --export` writes `hub-ui/src/lib/bridge/types.gen.ts` and
`schemas.gen.json` (which shape answers which method and job kind); `discjockey help <command> --json` prints a
command's schema (`data_schema`, and `dry_run_schema` for its `--dry-run`; where the command line adds keys to the
answer, `CLI_DATA` in `shapes/cli.py` maps the method to the shape of the `data` it prints). A pytest fails when the generated files are
stale, every test checks what the engine answers and what a job finishes with, and the `data` the command line prints,
against the shapes (test mode,
`DISCJOCKEY_CHECK_SHAPES=1`), and `hub-ui/src/lib/bridge/fake/schemaSweep.ts` (run by `schemas.<n>.test.ts`) checks the fake's. A shape changes in
its TypedDict and is regenerated; never in the generated files.

A field marked `F(doc, headline=True)` is the sentence that opens the command line's text page of that shape (the
verdict or the state: `status --ready`'s `ready_text`, `rekordbox status`'s `state_text`): at most one per shape, a `str`;
`schemas.gen.json` carries it as `x-headline`, the generic printer reads it through the shape (`shapes.headline(name)`), and
the window and the payload ignore it. A `<fact>_text` without the mark is a row, never the headline.

Source of truth: `discjockey/hub/api.py` (methods), `discjockey/hub/shapes/` (payloads), `discjockey/hub/views.py` (how
they are built), `discjockey/hub/jobs.py` (events).
Pinned by tests: `tests/test_hub_api*.py` (the page sees exactly these methods: `test_the_whole_contract_is_there`),
`tests/test_hub_shapes.py` (shapes, completeness), `tests/test_hub_views.py`, `tests/test_hub_fixture.py` (event schema).

## Calling

- `await window.pywebview.api.<method>(arg1, arg2, ...)` — **positional** arguments in the order listed. Every method
  resolves (never rejects) to `{"ok": true, ...fields}` or `{"ok": false, "kind": <problem>, "message": <plain English>}`.
  A problem with a playlist service (a `SourceError`: Spotify, Qobuz, SoundCloud or YouTube Music) also carries `"service": "spotify" | "qobuz" | "soundcloud" | "youtube_music"`;
  for every other problem the key is absent. The page names that service in its card.
- Write methods return `{"ok": true, "job_id": "job:<8 hex>"}` at once (every job id is this string, the window's jobs
  and the terminal's alike: `JobStarted.job_id`, `JobFinished.job_id`, `job_status().job.id` and `.sign_in.id`); the outcome arrives as a `JobFinished` event with the
  same `job_id` (see Jobs). At most one write job runs; others are refused with kind `busy` (hub) or `console`
  (a terminal run holds the lock). **The exception: brief saves** (`edit_favourites`, `set_crate_shown`,
  `set_crates_shown`, plus `setup_skip_import`) answer their result at once (`FavouritesEdited` / `{path, shown}` /
  `{paths, shown}`) and start no job and send no
  `JobFinished`. The Favourites and crate saves also take no engine lock: they write the Favourites and the crate switches, which
  are records beside the library, not library state (`library.db` tables `favourites` and `crate_shown`, never in the
  snapshot, no `generation` bump). So pinning a playlist or switching a crate works during a sync, an import or a
  terminal run, where every job is refused. SQLite's busy timeout (1.5 s) orders them against a running job's
  transactions; a save that still can't be made answers `busy` (nothing was changed) and the page puts its list back
  and says so. They do not use localStorage because the window's saved settings start over when its port changes
  (`hub/window_port.py`), which is fine for a width but not for a curated list.
- After a write job finishes, re-fetch the screens you show (`track`, `todo`, `sidebar`, ...). After a playlists save,
  `read_status.lines_changed` is true until the next read: offer ↻ (`refresh()`; "playlists.txt changed since this read:
  the plan below is from the old lines"). After a sync (finished, stopped or crashed) `sync_preview` is the plan
  derived from the sync's own stored read and the library as the run left it, so what the run did is not offered again;
  after any other write too: nothing re-plans, the plan is derived on every ask (see `sync_preview`).
- A song's `rekordbox_check` (in `state.json`) is kept by every sync; only `rekordbox_checked(track_id)` clears it. The
  page sees it through `todo()`'s `rekordbox_check` group and the report section of the same name; `track()` does not
  return it. The panel builds its numbered steps from `reason`, `match`, `offset_ms`, `moved` and `aligned`: an added file's first step is a manual Relocate, never Auto Relocate, while `relocate` is true; with `relocate` false the one step is `report.NO_RELOCATE`'s words. It keeps `text` for any other reason.
- An own file (the import's) is in no playlist by nature: the Library table dims a row only when `!in_playlists && !own`.
- Disable write buttons while `job_status().job.running` or `console_running`. `job_status().console` is the holder (`{job, via, kind, line, text, sentence_text, where}`, null when none): a reloaded window shows the banner's words from it at once, as the `ConsoleBusy` event says them later. ↻ is refused during the hub's own sync.

### Problem kinds (`kind` on ok:false, `problem` on JobFinished)

| kind | meaning / UI |
|---|---|
| `busy` | another hub job runs (or a refresh already runs) |
| `console` | another process's job (a terminal run) holds the library lock → read-only banner. `data.holder` `{job, via, kind, line, text, sentence_text, where}` names it when the registry knows it (none for a holder with no registry entry, an older Discjockey); `text` is the banner's words for it ("Sync running in the Terminal · 4 of 60", `words.holder_text`) and `where` where it runs as the Sync page's live view says it ("In the Terminal" or "In another window", `words.holder_where`; null for a holder with no registry entry). The message is `words.holder_wait_text` of that holder ("Sync running in the Terminal. Wait until it has finished."; a holder nobody can name: "A Discjockey command is running in the Terminal. …"), the words of `blocks.writes_text` for it; `said` heads it with the holder's sentence |
| `sync_running` | network read refused while any sync runs (searches, previews, playlist reads) |
| `not_set_up` | Spotify/Qobuz/playlists.txt not set up (SoundCloud and YouTube Music playlists need no login, so they never are) → wizard (`service` names the playlist service that isn't, when it is one). `message` is the inline wording ("Connect Qobuz first." for a pasted link, a read or a sync alike; `JobFinished.service` names the service for a read or sync too); a card's title and button ("Qobuz isn't connected.", "Connect Qobuz →") are `said`, made from `kind` + `service` |
| `login_expired` | Spotify login expired → wizard Spotify step. With `service` `soundcloud`: a `soundcloud.com/you/likes` line (or a pasted one) is read through the SoundCloud login of Settings and SoundCloud didn't accept it ("SoundCloud didn't accept the login from {browser}. Log in to SoundCloud there, or use your profile's likes link (soundcloud.com/your-name/likes)."); it blocks reading like any login problem (`read_status.problem` + `problem_service`, the banner's "Connect SoundCloud →" goes to Settings' SoundCloud row) until a login is saved there |
| `offline` | no connection / a playlist service not answering (`service` says which, for Qobuz: "Qobuz is not responding (…). Try again later."; SoundCloud and YouTube Music say the same with their names, or "{name} asked Discjockey to slow down. Try again in an hour." for too many requests or a bot check) → "No internet connection. Try again when you're online." + Retry |
| `playlist_unreadable` | a playlist can't be read → the hint of its service (`service` on the answer; `info.hint`). Also a link the service refuses to read at all: YouTube Music's liked videos, Watch later and mixes ("Discjockey can't read your liked videos or Watch later. …", "This is a YouTube mix, …"), and `soundcloud.com/you/likes` without a SoundCloud login ("To read your own likes, use your profile's likes link: …"). YouTube Music's Liked music (`list=LM`) is not among them since the sources round: it answers `setting_off` (a choice in Settings); liked videos (`LL`) and Watch later (`WL`) stay refused |
| `config_invalid` | playlists.txt / settings.json / state.json needs fixing → show message |
| `qobuz_login_failed` | Qobuz login failed at sync start, or when reading a Qobuz playlist (`add_playlist`, a read; `service` `qobuz`) → wizard Qobuz step |
| `login_failed` | Spotify login in the wizard failed (port busy, timeout, refused). With `service` `youtube_music`: the YouTube login couldn't be read for the Liked music read ("Discjockey couldn't read your YouTube login to read your Liked music. Check it in Settings, YouTube Premium.") |
| `setting_off` | the playlist needs a choice in Settings that is off (sources round, Liked music): `add_playlist` for `music.youtube.com/playlist?list=LM`, `add_liked_music`, and a direct read; `message` "Reading your Liked music is off. Turn it on in Settings." On `add_playlist`'s answer `service` is `youtube_music` and `setting` names the choice (`read_liked_music`, its key in settings.json); the page shows its "needs a setting" form with a button to that Settings row. It is also what a Liked music line reads as while the choice is off (a `needs_setting` row, no problem card) |
| `exists` | `add_liked_music`: a Liked music line is in playlists.txt already, switched on or off ("Liked music is in your playlists already.") |
| `changed` | the track changed since it was read (an `expect` that is not the record's `rev` now; reason `rev_changed`, `data.rev` the current one) → re-fetch, show message. `save_playlists` with `op` and a `loaded_version` that is not the file's now: reason `version_changed` |
| `refused` | not possible (bad input, rule) → show message. `save_playlists` with `op` that puts files elsewhere and no `files`: reason `needs_choice` |
| `failed` | a download / login / tool step failed → show message |
| `stopped` | ended by Stop (nothing half-done) |
| `protected` | the version is DRM-protected (yt-dlp refuses it; Discjockey never works around DRM) → the plain message; "Wrong song?" takes the version off its list, and later searches leave it out (`.cache/protected_sources.json`) |
| `no_library` | no music folder is bound (not chosen yet, or the chosen one isn't there) → Setup's music step or the missing-folder screen; every method in `LIBRARY_METHODS` answers it while unbound |
| `crashed` | unexpected error → "Something went wrong" + message (a sync: "The sync stopped unexpectedly. Everything done up to then is saved, and the next sync carries on from there."; any other bridge call: "Something unexpected went wrong. Try again, and if it keeps happening, restart Discjockey."); for a sync: + Open report. A crashed sync is filed like any run: its report (`reports/<run_id>.md`, exit code 1) starts with a plain crash note (when, the step it was on, that what was done is saved; no error type in it; the error and traceback only at the very end), its .json has `crashed` (that note); `RunFinished` (exit code 1, that report) comes first, and the `JobFinished` carries the same `result` as a finished sync. A crash in another job files nothing (`result` null) |
| `bad_args` | the command line's: a typed id or word that names nothing (`resolve`, a `plan_id`, a batch id; `todo` with a filter that is no group). The window sends one only when a place went away between its read of the sidebar and a press (`edit_favourites`): it shows the message and reads the sidebar again; any other means the window sent something wrong, and the page shows it as `crashed` |

What a page says of a problem is `said` (`ProblemWords {title_text, detail_text, action}`, `words.problem_words`):
on every ok:false answer but `bad_args`, and on `JobFinished` when the job did not go well (null when it did). The
headline follows from the kind (an unknown one says the `crashed` words); a playlist service's `not_set_up`,
`login_expired`, `login_failed` and `offline` name the service. Some messages carry their own headline instead
(`words.OWN_HEADLINES`, by kind): the message's first sentence heads it (a crashed sync's "The sync stopped
unexpectedly", "This track changed in the meantime.", "playlists.txt was changed elsewhere.", "Discjockey is still busy
with the last change.", "Liked music is in your playlists already.", …). `detail_text` is `message` without a repeat of
the headline, null when nothing is left or when the button already says it (a service's `not_set_up`, "Connect Qobuz
first."); a headline is cut off only where its sentence ends (`.`, `…`, `:`), so a detail never starts mid-sentence.
`action` is
`{label, goto}` or null (a headline of the message's own may have its own button, `words.OWN_ACTIONS`: "Your music
folder isn't there any more." offers "Choose the folder →"); `goto` is one of `retry`, `report`, `setup`, `setup_music`, `playlists`, `settings_spotify`,
`settings_qobuz`, `settings_soundcloud`, which the window maps to an address or to its own Retry / Open report.
YouTube Music has no login, so no button. A command prints `message`; `said` shows with `--verbose` only.

A `message` names no command, since the window shows it too: what a person types is in `next`. A login problem of
Spotify or Qobuz and a playlists.txt that names no playlist carry theirs even where the raiser named none
(`api._moves_on`).

Beside `ok`, `kind`, `message`, `said` (and `service`, `setting`) every ok:false answer also carries what the command line
reads (issue 39; additive, the page ignores it; the `Fail` shape has every field; a failure with kind `bad_args` is the `CliFail` shape, without `said`; the window gets one only from `edit_favourites`, see the `bad_args` row): `outcome` is the row of `kind` in
`discjockey/hub/outcomes.py` `KIND_OUTCOME` (`busy`, `console`, `sync_running` are `busy`; `not_set_up`, `no_library`,
`setting_off`, `exists`, `changed`, `refused`, `protected` are `refused`; `login_expired`, `rekordbox_open` are
`needs_person`; `stopped` is `stopped`; the rest are `failed`), `reason` is a key of `REASONS` in the same module (the
engine's own where the raiser named one, else the kind's), `person_steps` are what only a person can do (`rekordbox_open`
carries `step:quit_rekordbox`). An ok:true answer is unchanged.

The command line also calls methods the window does not have (the catalogue's `cli_first` entries, marked
`@cli_first` and kept on `CliApi(HubApi)`, because pywebview hands the page every public name of its object: the same
answers, but not in `contract.ts`, `types.ts` or the fake). `resolve(kind, values)` (group 1.2)
turns what a person typed into the method's argument: `{"kind", "resolved": [..]}`, one resolved argument per value in
the same order; kind `track` takes a song key (kept as it is) or the path of a library file (absolute, or relative to
the music folder) and answers the song key. Kind `folder` takes a watched import folder's path (absolute, `~` or relative to where the command runs; `folder:<path>` too) and
answers its folder id; the Library, a folder nobody watches and a path of no folder are `unknown_id`, no music folder is `no_library`. The command line's `settings_view()` (`@cli_first`; works without a music folder) answers what Settings holds, in the
page's words (the `SettingsView` shape); a settings file that cannot be read is `config_invalid`. A text no id can be made of answers `{ok: false, kind: "bad_args",
outcome: "bad_args", reason: "unknown_id" | "bad_id_kind"}`; a kind nobody resolves yet is `failed`. A single-track write checks the record only when it is given `expect` (see "Write jobs").

## Methods

Adding or removing a method changes `contract.ts` (`CONTRACT_METHODS`) and the catalogue together: a method whose catalogue kind (`discjockey/hub/catalog.py`) is J, J-control or B goes into `WRITE_METHODS`, one of kind W into `WINDOW_ONLY_METHODS`, each in contract order; the logic checker's `flows` rule and the shots' `reads` use these lists, and `tests/test_hub_catalog.py` compares them with the catalogue.

### Read, any time

`dashboard()` — the start page: greeting, the read status, the tiles, the plan that is ready, what needs the user, one bar
per playlist folder and the newest runs.
Shape: `Dashboard` (generated: `hub-ui/src/lib/bridge/types.gen.ts`, `discjockey help <command> --json`).
`ready` is null until the playlists were read; it carries the estimate fields of `sync_preview` (without its two
tables), the plan's counts, and the next sync as it starts by itself: `run_tracks`, `time_value_text`, `time_unit_text`,
`limit_reached` and `blocked_text`, the `SyncOutlook` of the default choice (`sync run` without a flag) and so without a
switched-off collection or kind, or `up_to_date_text` while the plan holds no action. Its day card is `day_bar`, the
whole day of the accounts downloads count against (Qobuz alone when it is set up, else all of them): used by earlier runs,
that choice's `today`, then what waits (`later`) or what is left (`free`); `limits_text` and `limits_tip_text` say whose
limit it is, the bar's sum and where it comes from. Without a daily limit there is no `used`, `free` or limit words, and
no bar at all while up to date. The lossless tile and each folder bar come in words too: `share_text` (the line under the
share: the checked songs that are lossless and the songs not found, or why there is no share), `by_quality_text` (the
bar, as the Library's strip words it; null while it is empty) and a folder's `count_text` and `tip_text`. A share is
never rounded to "100 %" or "0 %" while it isn't all or none (`words.percent_text`). `tiles.account_today` is the
first set-up card of `limits()` (Qobuz first, then YouTube Premium, then SoundCloud Go+), null when no service is set
up.

`sidebar()` — counts and lists for the sidebar (to-do badge, Favourites, one entry per `playlists.txt` line, the watched import folders with their crates, the Library folders no line uses, Not in a playlist).
Shape: `Sidebar` (generated: `hub-ui/src/lib/bridge/types.gen.ts`, `discjockey help <command> --json`).
`playlists` has every line of `playlists.txt` in file order, switched-off ones too (`#off#` lines). Its `songs` are the
distinct songs of the playlist's read record (the last successful read of it, kept per playlist in `library.db`; a token
resolves through a song's key or alias); a read that found no song is a record of 0 songs, not `null`, which is a playlist
never read. `switches` holds the Sync switch of every row, by target, with its tooltips (`views.collection_switch`): what
`settings.json`'s `sync_scope` leaves out is off, and a line switched off on the Playlists page can switch only while the
stored read was made with it on. `library_folders` are the `Library/` folders with files that no line uses (case and Unicode form ignored, as the
disk does). A file belongs to the folder it sits in, not to its song's folder: a file outside its song's folder counts
where it is, and a folder holding only the user's own files has its row. So every `files` (a Library folder's, a watched
folder's, a crate's) is the length of the `rows` of the view it opens, as are `all_tracks`, `not_in_playlist` and a
playlist's `songs`.
`watched` has the watched import folders (not the Library) ordered by name; `place` writes the path in words (the home
folder as `~`, a folder on another drive with the drive's name first and a no-break blank before the `›`), `state` is
checked live. `crates` are the folders below it that hold a file themselves (wrapper folders get no row; files directly
in the watched folder belong to no crate; a file under two watched folders belongs to the deeper one, also when it lies
directly in it, so that folder is its own row and no crate of the outer one; a crate's `files` are all at or below it),
all of them in
label order (numbers read as numbers, case ignored), hidden ones too. A crate is `hidden` by the user's switch
(`set_crate_shown`) or, without one, by the default: shown, but hidden when the watched folder has more than 25 crates
(`too_many`; the folder is then one row, and Settings switches single crates on). A label never depends on what is hidden.
`favourites` are the stored Favourites keys in their order, resolved; a key whose playlist or folder is gone is
left out of the answer, and stays stored.
Every row says its collection key (`target`; a Favourite's `key`) and its tooltip (`tip_text`, lines parted by a line
break); a folder that isn't there says why in `state_text`, and a switched-off playlist is `dim` with `dim_text` (a folder
never is). A Favourite says what its row says, except that a hidden crate's tooltip leaves out that it is hidden; its `hidden` says it (a hidden crate has no Sync switch of its own and goes with its folder).
What a row offers: `favourite` (its key is among `favourites`; a Favourite needs no mark); `reveal_path`, what `reveal`
opens (`Library/<name>` of a playlist, null until its first download makes the folder; a Library folder; an import
folder or crate, null while the folder is away); on a crate and its Favourite `around`, the folders it lies in as
`{target, name}`, outer to inner: its watched folder, then the shown crates that hold it (`[]` for every other
Favourite). A crate's `search_words` are the folders between the watched folder and it, more words to find it by.
`set_crate_shown(path, shown)` refuses a path that is no crate of a watched folder; `set_crates_shown(paths, shown)` is the same
for several crates in one write (all or none, a path given twice counts once). `shown` is the state asked for; the engine stores a
switch only where it differs from the folder's default (`views.crate_defaults`), so asking for the default state stores nothing. Both and `edit_favourites` are brief saves
that start no job: they answer `CrateSaved`, `CratesSaved` and `FavouritesEdited` (generated, as above). `reveal(path)` also
opens an absolute path inside a watched import folder (the folder, a crate); any other absolute path is refused.
`limits_warning` is true when a set-up service has a warning sign the user hasn't marked as seen ("Got it",
`mark_warnings_seen`), or is paused today (the dot on "Download limits").
`todo_text` ("5 to look at", null when `todo` is 0) and `limits_warning_text` ("a warning sign to look at, or a service
paused today", null without `limits_warning`) say those two signals in words, after the page's name.
The page reads `sidebar()` again after `JobFinished` of kind `refresh`, `sync` or `import` (each changes what it counts
and lists), after `DrivesChanged` (a folder's `state`), and after its own `edit_favourites` / `set_crate_shown` / `set_crates_shown`; no
event was added for it. The hub store reads it after every `JobFinished`, which includes those.

`sync_preview(search?)` — the check before Start. Each action's `id` (`act:<kind>:<track>:<n>`, `n` the place of its target
folder in playlists.txt, opaque to the page) is sent back ticked to `start_sync`, with the preview's `plan_id`: the plan
(its actions by id, the read and the records' generation) is stored in `<support>/plans/` for 24 hours, saved when its actions or their targets
change, or an hour after its last save, so every process finds it. `presets` are the "how many" choices (`key`, `label`,
`downloads`, the ids it ticks `selected`) for the actions in the Sync scope (settings.json's `sync_scope`) and
`default_how_many` the key to start from (`fits` when offered, else `all`); null `plan_id`, no presets before the first
read. Each preset also carries `chip_text`, its words on a chip; `stands_for`, the choices a person may have kept that
mean it now (a kept choice stands under one preset or under none, so it is matched without working out any number); and
`outlook`, what `sync_outlook` answers for its `selected`, so that a chip costs no call. A plain `sync plan` page prints
none of the three (`--verbose` does).
Each row says `why` it is planned; a row of `groups` also the `section` it stands under and whether the switches
leave it out (`left_out`), and `sections` lists, in drawing order, the sections the sync takes rows from. A fact of
a kind is said once, not per row: `kinds` (and `weekly_kinds`, the two that switch) hold each kind's words, count,
switch and whether ⊘ is offered; `scope_tracks` and `scope_text` say what the switches leave in. `search` (the
command line's `--search`; the window sends none) narrows the actions of `groups` to the songs the
Library's search finds by artist and title (the same rule: case and accents ignored), a group left with none is left out,
and the answer's `search` says the words (null for the whole plan); every other field, `plan_id` included, stays the
whole plan's.
Shape: `SyncPreview` (generated: `hub-ui/src/lib/bridge/types.gen.ts`, `discjockey help <command> --json`).
Before the first read the counts are 0, `counts` and `estimate` are null and `collections` is empty. `waiting_answers`
are held back until the user answers "Is this the same song?" (the plan's `questions`) and are not downloaded meanwhile.
`auto_upgrade` (stage C) is null when the switch is off and no placement is coming, settings.json can't be read, or
there is no preview yet — see "Auto-upgrade" below. `read_id` names the stored read the plan is derived from
(`read:<n>`; null before the first read). The plan is derived, never stored: every process that asks (the window, the
command line, a second window) gets the plan for the stored read and the library as they are now, and asking writes
nothing but the plan file above (`plans/`, the one place a read writes; so a dry run is this answer). A plan that can't be derived (a settings.json the planner refuses) is the error
of `sync_preview`, `start_sync` and `never_download` (`config_invalid`, its words); every other page that shows the plan
(the dashboard, Library, To-do, Playlists, Limits, the sidebar, `tidy_preview`) shows what it has without one, and
`read_status` then says `problem: config_invalid` with the words. `job_status` derives no plan: its `read_status` is the
stored read's head (and names a refused settings.json), and `lines_changed` also holds when every line was switched
off or removed.
`sync_outlook(plan_id, selected)` — what the ticked actions mean before Start: `plan_id` a preview's, `selected` action
ids of it, as `start_sync` takes them. It changes nothing. `run_tracks` run today (the ticked actions in the Sync scope,
without the downloads that wait), `today` of them are downloads, `time_value_text` and `time_unit_text` say about how long
that takes, `next_sync` are the ids of the ticked downloads over today's allowance, in run order, and `later` (with
`later_days`) the downloads in scope this run leaves, ticked or not (both null without a daily limit; `later_days` null
at a limit of 0). A ticked action that is left out counts nowhere. `services` says what the ticked downloads use of
each account with a daily limit (`{service, name, text, short_text, share}`, in quality order; `share` null for a backup
behind Qobuz; once nothing is left today, an account with nothing left is not in it), `sections` the head of each of the
preview's `sections` (`{name, total, ticked, text, all_wait}`), and `blocked` with `blocked_text` whether these ticks
leave Start nothing to run, and why. The rows, the sections and the allowance are the ones the last
preview showed, kept in the window's process, so the window asks on every tick: no file is read, no lock taken, no job
waited for. Any other `plan_id` plans again as `sync_preview` does; one that is then still another (the plan changed, or
nothing was read) is `refused` `plan_expired`, and the window's next preview has the new id. An id the plan does not
hold, or a `selected` that is no list, is `refused` as `start_sync` refuses it. The command line has no command of its
own: `call sync_outlook` asks it, and plans afresh, for a command keeps no plan.
Shape: `SyncOutlook`.

Group `key`s/labels in order: `acquire:new` Download (new), `acquire:retry` Try again, `acquire:redownload` Download
again (its file is missing; planned only for a song whose Download again the user asked for, issue 43: a missing file alone plans nothing), `adopt_bought` Add a bought file, `upgrade` Look for a better version (weekly check). There are no `move` or
`adopt` groups, no `counts.moves` / `counts.adopts` (in `sync_preview` and in the dashboard's `ready.counts`) and no
`from_folder` on a row any more (library stage 1): a sync moves no files, and files moved by hand are found by the
scan (`rescan_library`). An action's `key` is `[kind, track_id, to_dir]` (3 strings).
A row's `in` names the collections of the browser column its song belongs to (issue 37), by their sidebar keys: every
playlist line whose read holds it (`playlist:<ref>`, playlists.txt order; a line not read this time by its last stored
read, else by the songs' folder), then the folders its file sits in, outer to inner (`folder:<path>`: the watched import
folder, each crate of it shown in the sidebar that holds the file, or a Library folder no playlist uses; a file in a
playlist's own Library folder is in no folder). Sync leaves a row out only when every collection in it is switched off
(a folder by its own switch and those of the folders around it); a row with an empty `in` has nothing that can switch it
off. The preview's `collections` names each of them and `collections_text` says beside each, as the browser column's
tooltip, how many tracks of the kinds switched on it holds. `api.sync_preview` passes `views.song_places` (watched folders,
crate visibility).
A row's `run` is its index in the order the sync works through them (bought files, then downloads, then weekly checks;
inside each, playlists.txt order). Downloads of tracks in the "never download" list are not in `groups` but in `never`
(same rows, without `run`); marking or unmarking a track moves it at once, without reading Spotify again.
`estimate.duration_min` counts only the downloads that fit into today's Qobuz allowance (`min(qobuz_needed, qobuz_left)`
× 70 s, rounded to 5 min): the rest is queued at once and waits for the next sync. `estimate.accounts` says which service
the downloads are expected to use, one entry per set-up service in quality order (`uses` null for an account behind
Qobuz, which only gets the tracks Qobuz lacks; `about` true for every service but Qobuz: an estimate); the `qobuz_*`
fields are kept for one release. `estimate.minutes_by_downloads[n]` (the preview only, not the dashboard's) is the time
for `n` downloads, `n = 0 … qobuz_uses` (the most any ticked subset can run today), and each account's
`uses_by_downloads[n]` its `uses` for `n` downloads (the engine's `views.split(n, …)`): the page looks up the count of the
actions the user ticked (a larger count takes the last entry), so the formula (70 s a download, rounded to 5 minutes)
and the split are in the engine only (`views.minutes_by_downloads`) and ticking needs no bridge call.

`refresh(auto=false)` → `{"job_id"}` — read-only playlists read: "↻ Read playlists", and by itself whenever
playlists.txt changes on disk (mtime or size, checked every 2 s; retried until no hub sync blocks it). `auto=true`: the
session's one automatic read (the hub when it opens; the Sync page when it opens and `read_status.auto_read` is still
false, e.g. the hub's own read could not start). It sets `read_status.auto_read` when it starts; later `auto=true` calls are
refused (`refused`), so a stopped or failed automatic read is never redone by itself. Each playlist read emits
`ReadingPlaylist`. Outcome: `JobFinished` kind `refresh`, result `RefreshResult` (`{actions, read_id}`; a read that could not be stored, e.g. the library was busy, ends `failed` since the plan is derived from the stored read); on problems (`offline`, ...) the
last preview stays with `read_status.problem` set.

`read_status` says what that means for a page (`views.read_words`): `said` is the last read's problem in words (as
above; null when `problem` is). `login_block` (`LoginBlock` or null) is a playlist service that has to be connected,
or connected again, before a read: `kind` (`not_set_up` or `login_expired`), `service`, and the words as `ProblemWords`
(the banner reads their headline and link; an expired login also has the read's message as `detail_text`, as `said`
does). It is, in this order, an expired login the read found
(Spotify when the read names no service), the first service in `services` that isn't connected, or a login the read
found missing for a service `services` doesn't list. `blocked_text` says why Read playlists can't run: "Connect Qobuz
first." for the `login_block`'s service, else "Finish setup first." while a read's `not_set_up` without a service stands
and playlists.txt has no playlist switched on (or there is no file); null when it can, and `blocked` is that there is a
reason. A running sync is no part of it (no answer comes when one starts): the page adds that itself. A command prints `blocked_text` unless it only repeats `message`.
A refresh is also refused (`sync_running`) while a sync of another process runs; the command line's `sync read` is this method run in its own process (as the `refresh` job, not a write job; its scan marks the job's registry record `library_lock` while it holds the library). A job's registry record says `library_lock: true` only while it holds the library for its run (a write job that takes the library lock); a settings job, a sign-in and a refresh outside its scan say `false`, and a queued job holds nothing, so no other process (the window's banner, `tools update`) sees the music folder as busy for them.
`stop_refresh()` → `Stopped` (`{"stopped": bool}`; `stop()` and `stop_sign_in()` answer it too). The read's `JobFinished` (`stopped`) comes at once, also while one slow
Spotify request is still under way; that request's late answer is dropped (the last preview stays).

`job_events(job_id, after = 0)` — the events of any job of this support folder, the window's own or the Terminal's, from position `after`
on: what `job follow --jsonl` reads (`events.jsonl`, then the rolling tail; the `Truncated` marker never shows). Positions count the lines of the
files, so `next` (`after` plus the lines delivered, at most 500 an answer) is the next `after`; a line that does not parse is left out of `events`
but has its place. `status` is the job's `state.json` status read before the lines; `done` is true when it was `done` or `lost` and fewer than 500
lines came, so the last events are never cut off. Once `done`, `finished` is the job's end as a `JobFinished` event object, made from its `result.json` by the engine (`jobs.finished_of`, the same words a foreign job's end has: `worker_lost` when it left no result; its `service` is the one a failed job's `data.service` names), so a follower ends on it and never works the end out from the lines (the file has no `JobFinished` line when the worker died, and may hold an earlier retry's); null until `done`. A long job's file keeps the first 2 000 and the last 10 000 lines plus, beyond them, every `JobStarted`, `RunStarted`, `ActionStarted`, `ActionFinished`, `RunFinished` and `JobFinished` line, so a late reader still counts every finished action. The hub keeps one reader per followed job (at most 4): an `after` equal to what it delivered
reads on, any other (0, a reload, another window) starts a fresh reader that drops the first `after` lines. The window sends only 0 or the `next` it
was given. An id the registry has no folder for answers `bad_args` `unknown_id`. Shape: `JobEvents`.

`job_status()` — snapshot after a reload. `last_sync` is null or `{job, args: {plan_id, selected}, ended}` of the newest
sync of this music folder in the job registry (the window's or the terminal's; `ended` null while it runs): what was
ticked, for a reloaded window and `job show`. `sign_in` is null or the browser sign-in's snapshot, the same shape as `job` (see
Settings). `job` is null or a `JobSnap`: the events are not shapes (`tests/fixtures/hub_events.schema.json` pins them), so
`last`, `results` and `finished` hold them as events.ts `HubEvent`s.
`last` holds the newest event of each type that still stands, so that a window opened in the middle of a job draws what it
would have drawn had it watched from the start. A later event drops the ones it made untrue: `ActionStarted` drops
`StepChanged`, `Progress`, `Waiting`, `SourceChosen` and `Checked`; `SourceChosen` (a second source for the song, after a
file that was no use) drops `Progress` and `Checked`; `StepChanged` drops `Waiting`, and a `Progress` of another step.
`Message` and `ReadingPlaylist` are the one thing the run says now: each drops the other, `ActionStarted` and
`ActionFinished` drop both, and a debug `Message` is not recorded. A job's `progress.message` in the registry (`job show`)
holds the same one thing: an info or warning `Message`, or `ReadingPlaylist.text`, null once a song starts or ends; once
the run is over, `RunFinished.title_text`.
While the playlists are read, `progress.line` is that reading line ("Reading your playlists · 2 of 7 · Powertrance"),
whatever else is said meanwhile; `done`, `total` and `item` stay beside it as numbers, and `RunStarted` clears `item`.
Shape: `JobStatus` (generated: `hub-ui/src/lib/bridge/types.gen.ts`, `discjockey help <command> --json`).
`blocks` (`Blocks`) is what the jobs that run now, here or in another process, keep from starting, in the words a button says: `writes` (a change to the library or the settings; this window's own job, else who holds the library; not the quiet `scan`, whose refusal a change meets itself), `network_reads` (a search, a preview or a playlists read: a sync runs in any process), `accounts` (`writes`, else a sign-in waiting for the browser), each with a `<fact>_text`, and `switches` (`sync`: a sync of this library holds the Sync switches; `change`: another process's other job does; null: they switch). The event `BlocksChanged` carries the same whenever it changes. `status` answers it too, as `blocks`; its text page leaves it out while nothing is kept from starting.
`batch_kind` is set for an AIFF batch job (kinds `upgrade_batch`, `aiff_batch`, `batch_resume`, and the
one-after-the-other `upgrade_add_new` / `upgrade_discard`): `"upgrade"` for Same track (`upgrade`, `upgrade_all`, add as
new, discard), `"convert"` for what Convert, Give it its clean name, Make all and the CDJ group's Convert all start, and,
for `batch_resume`, the stopped batch's own kind (`upgrade` / `convert` / `mixed`), so a reloaded window can tell a
resumed Convert batch from Same track's. The `JobStarted` event carries the same `batch_kind`, so a snapshot built from
the live event says what `job_status` says after a reload. `usage` has the newest `AccountUsage` event of each service, in
the order the services first reported (`last` keeps only the newest one overall) — the "Qobuz 42 of 80 today" lines after
a reload. `actions` are the run's planned actions in the order the run does them (copied from `RunStarted.actions`) —
"Up next" and the time left after a reload.

`library(view="all", key=null, query="", filter="all", sort=null)` — one view of the library. `view`: `all` (All
tracks), `unlisted` (Not in a playlist), `playlist` (`key` = the playlist's folder name, any case) or `folder` (`key` = a
folder's snapshot path: `Library/<name>` for a Library folder, the absolute path for a watched folder or a crate). A
playlist or folder view without its `key`, an unknown view or filter is `refused` ("view must be one of …"). A playlist or
folder that is not there (any more) is no error: the answer has `empty: "gone"`, `rows: []`, `subtitle: []`. filter:
`all|lossless|good_lossy|weak|fake|upgrade_ready`. sort:
`title|artist|length|source|quality|added|folder|order` (folder: tracks in no playlist last; `order`: the playlist's own
order, its read record's; outside a playlist it means `artist`), prefix `-` for descending; `null` = the view's own
order (`order` in a playlist, else `artist`).

*What the views list.* All tracks, Not in a playlist and the folder views list files. A folder view lists the files at
or below its path (a path match with a `/` boundary, NFC: `Old Sets 2` is not in `Old Sets`). A watched folder is a view
even when it holds no file yet; any other folder without a file, and a path that is none of the kinds, is `gone`.
`not_lossless/` directly under a Library folder is never a crate or a subfolder. A **playlist** view lists the songs of the
playlist's read record in the record's order, each once; the record is what the last successful read found, so the view
shows what the playlist holds now, not where the files are. A song of the record without a file is a row too:
`file_state` `no_file`, `path` `null`, `wait` `waiting` (the sync has yet to get it) or `not_found` (the sync found
nothing usable: the song is in To-do's Not found group). A not-found song the user hid in To-do keeps `not_found` and
carries `hidden: true`: the page doesn't offer "Open in To-do" for it, as To-do doesn't show it. `also` holds the files in the playlist's own Library folder
whose song the playlist does not hold (null in every other view), by artist, then title. The search narrows `rows` and `also` (artist and title, case and accents ignored: `names.search_fold`, as the command line's `track find`); the quality
filter, the quality `chips` and `summary` count only the rows with a file; `chips.all` counts every row the table lists
under All (a read playlist's songs without a file too, never `also`), so the All segment says 18 beside 18 rows. A
playlist's `subtitle` and `summary.tracks` count its songs with a file, the table also shows the waiting ones, and the
sidebar's `songs` counts them all (so the page's strip names both, "13 of 18 downloaded", from `songs`, and the header
leaves out the subtitle's count, rather than let the numbers seem to disagree). An empty folder, and a playlist that was
read and holds nothing, both come with `empty: "no_match"` even without search text; the page tells them apart by
`view`, `folder_kind` and `read_at`.

*Rows.* Shape: `Library` (generated: `hub-ui/src/lib/bridge/types.gen.ts`, `discjockey help <command> --json`).
A row with `sound_checked: false` (an imported file whose sound isn't judged yet, `import_state` `identified`) is left out of
the quality chips (Lossless, Good lossy, Weak, Fake), of `summary.by_quality` and `summary.lossless_share` (a share of the
checked files), and it sorts after every checked file by quality; it still counts under All and in `summary.tracks`.
`file_state` is read now exactly as `track()`'s (below: the live away set of the import folders, a stored `online = 0`
stays `offline`), but per watched folder only: a row whose file waits as missing (issue 43, "Missing files" below) says
`file_missing` from its stored mark, no disk check, after the offline checks (a drive that is away says `offline`). A row
that isn't `here` doesn't play (Enter, double-click and its cover do nothing). The same holds for `dashboard`'s
`lossless_share` tile and folder bars (`by_quality`, `lossless_share`; `tracks` stays the whole count), and the to-do
list holds no such file (but the Missing files group: its items say `file_missing`). The user's own songs (the import)
are in no folder: their rows have `folder: ""` and `in_playlists: false`, they show in All tracks, Not in a playlist and
the folder views, never under a playlist folder. `also` rows carry the same fields.
`view` and `key` say what is answered, which may not be what was asked (`views.library_target`): a name no playlist
line has but a Library folder with files does, asked as a `playlist` (an old link to a folder no playlist uses), is
answered as `folder` with `Library/<name>`; a line wins over a folder of the same name, the match ignores case and
Unicode form, and a folder with no file left stays a `playlist` that is `gone`. A playlist's `key` is spelled as
`playlists.txt` spells it, a folder's is its stored path (NFC, no trailing slash, so it equals the sidebar's `path`);
`folder` keeps the old meaning (`null`, `"__not_in_playlist__"`, the playlist's folder name or the folder's key).

*Subtitle.* `subtitle` is what the view is, as parts in order of importance, every count in it (`1 track` for one). The
header's second line is `header_subtitle`, made from these: a read playlist's count says "13 of 18 downloaded" while the
view has no file and leaves the line while it has one (the filter strip says it there); the page drops the last parts
first when the line is too long and keeps the first whole. `subtitle`: All tracks `["{n} tracks", "every folder"]`; Not in a playlist
`["{n} tracks", "in no playlist"]`; a playlist `["{Service} playlist", "{n} tracks", ("switched off",) "Library ›
{folder}"]`, or `["{Service} playlist", "not read yet"]` while it was never read (the service leads both: it is the
one part the view says nowhere else in words, so it is the last to drop); a Library folder no line uses
`["{n} tracks", "no playlist uses it", "Library › {name}"]`; a watched folder `["{n} tracks", ("Offline: connect the
drive" | "Folder not found",) "{k} folders with music", "{place}"]` (the folders part is left out at none; `{place}` as
the sidebar's `place`); a crate `["{n} tracks", ("Offline: …" | "Folder not found",) "{tip}"]`. An away folder (the
innermost watched folder holding it is offline or not found) puts its words second.

`track(track_id)` — details panel (Library and To-do). The answer is `{track: TrackDetail}`.
Shape: `TrackAnswer` (generated: `hub-ui/src/lib/bridge/types.gen.ts`, `discjockey help <command> --json`).
Beside the facts it says the panel's words (V6.1, `views.track_words`): `place_text`, `playlists_text` (null both
for no playlist and while none were read: `playlists` tells which; it names the playlists as the song's Library row
does, from their read records, switched-off ones too), `file_name`, `source_url_text`, `source_how_text`,
`quality_text`, `file_state_text`, `next_qobuz_check_text` (`next_qobuz_check` as a Library row's `next_try_text`
says it); and `in_todo`, by the same rule as a Library row's.
A song without a file that a playlist holds and that isn't on Never download says `wait_mark`, the wait of its Library
row (`views.wait_of`; Switched off only when no switched-on playlist holds it): it heads the panel and `track show` in
place of the quality badge, which says NOT FOUND for every song without a file; null otherwise. A song that waits
(`waiting`) is not looked for, so its `next_qobuz_check` is null.
The command line prints the
whole value where the words only cut it short (path, link, place), and those cut forms with `--verbose`.

`decision` (V6.1, `views.track_decision`): what stands before anything else can be done with the song, else null: its
open rekordbox check (`{kind: "check", item_id, item, card, replaced, buttons}` (`buttons`: "Done and Undo", below), `item` as `todo` lists it for this song, never a batch's;
`card` is what the panel draws of the check, `views.check_card`: `{tone, summary_text, lead_text, steps, hint_text}`, the
numbered steps `{id, step_parts, note_text, songs}` (`songs` empty on a single check's) of `words.check_steps` with their summary ("same track, cues kept", "a new
track"), or no step and the check's `text` as `lead_text`; `tone` is `info` where nothing is left to do (a clean name, a
Convert or a new AIFF rekordbox doesn't have), else `warn`; `replaced` is what the step replaced and where it is now,
`views.check_replaced` over the item: `{title_text, since_text, files: [{what, name_text, where_text}], undo_text}`, the
file now then the old one (a clean name: the two names), folders as `views.place` words them ("in your library" for the
music folder itself), `since_text` as `words.day_text` (null without a day), `undo_text` null exactly when the item's
`can_undo` is false; `replaced` is null for the wrong song and a placement, which replaced nothing to show), then
the first duplicate group in To-do's order holding the song or a file at its path (`{kind: "duplicate", item_id, item}`;
none while a file of the group is away), then a parked upgrade (`{kind: "upgrade", item_id}`; none while the song's file
waits as missing). `item_id` is the to-do item's id (the song's key, a group's `dup:` id).

`track_link`: `url` is the track's page on the service it was read from: the link of the first fetched track (playlist order) that is this song, else the link its key gives (all four services; null for a key with none: SoundCloud's is its player page `https://w.soundcloud.com/player/?url=…/tracks/{id}`, YouTube Music's `https://music.youtube.com/watch?v={id}`; a fetched SoundCloud track carries its real `permalink_url`). The hub shows the service's logo beside "Open in …" from `service`, never from the label's words.
`playlists` matches a song by its key and aliases (tokens), so a Qobuz song lists its folders too.
`upgrade`: Swap only when `swap_safe && swap_possible`. `cue_text` combines the measurement with `swap_possible`: exact/shifted on a file that can be swapped says the cues stay; on one that can't (MP3, WAV: "Add as new file" is the only way in, which rekordbox sees as a new entry) it says it is the same edit but a new rekordbox entry, and that relocating the old entry to the new file keeps its cues; a mismatch or unknown keeps its own line (the Library's card shows it). `format_line` of the upgrade is the parked version's quality in the words of the current file's `source_format_line` ("FLAC · lossless", "AAC · 256 kbps"): the To-do panel's New beside Now. The To-do row's `detail` for `upgrade_ready` is a short line (`views.upgrade_status`): "Lossless ready · cues can stay" (swap possible), "· new rekordbox track" (same edit, no swap), "· different edit", "· not compared" ("256 kbps ready · …" for a better lossy stream); `upgrade.ways` says the rest (below; the panel still words its own card from `alignment` and `swap_possible` until phase 6 draws the sent one).

The media server (`audio_url`) answers `Access-Control-Allow-Origin: http://127.0.0.1:<window port>` to requests from the
page's own origin, and nothing (never `*`) to any other: the compare player `fetch()`es both files to decode them, and
the page and the server run on different ports. A CORS preflight (`OPTIONS`) is answered the same way.

`track()`'s words: `free_downloads` are the artists' free downloads found on SoundCloud while the track is not lossless, each with `hint_text` (what it asks for and usually gives); `quality_line` of a lossy download carries the bitrate when known ("YouTube Music OPUS 135 kbps · cutoff 20.1 kHz"); `cutoff` is the stat card's cutoff, `{value, label}` ("16.0" over "where the highs end · …"; null for a lossless file, a song without a file and a sound not checked yet), and `cutoff_text` the same as one phrase; a fake lossless file's label names the format of the file's extension ("16.0 kHz · where the highs end · a lossy file inside the WAV", else "a lossless file"). A dropped bought file may be WAV, AIFF, FLAC or MP3. `format_line` is the file itself: a download is always `"AIFF · 16-bit"` (every download is converted), an own or bought file names its container by its extension (`AIFF`, `WAV`, `FLAC`, `MP3`, `AAC`, `ALAC`) plus the bit depth when its stored codec is a PCM one (`"WAV · 24-bit"`; a FLAC or MP3 stays `"FLAC"`, `"MP3"`); `source_format_line` is what a download was made from (the bitrate only for a lossy download). `source_how` is stored in `library.db` as `files.source_how` (schema 5) and travels with the file: a parked upgrade carries it as `how`, a Swap or Add as new file moves it into the entry and an undo puts the old one back; `source_how_text` words it
(`words.SOURCE_HOW`; To-do's panel and the Sync card still word it in `copy.ts`). For a file with `sound_checked: false`, `quality_line` ends "sound not checked yet" instead of "verified lossless" ("Your own file (PCM) · sound not checked yet"; a lossy codec: "Your own file (MP3) · lossy, sound not checked yet").
`track()` also carries `file_state` (2026-10-29, replaces the boolean `online`): `here`, `offline` (the file's drive is
not connected), `folder_missing` (its watched folder is not found: moved, renamed or deleted while the drive is there)
or `file_missing` (the folder is there, the file's path is not: it went since the last scan, or its row waits as
missing: the stored mark of issue 43). Away is read now, not
from the last scan: an import folder is away when the scanner's rule says so (`scanner.away_reason`: `unmounted` when
its `/Volumes/<drive>` is not mounted, else `missing` when the path is not a folder; checked live once per request, like
`watched_folders()`'s states), so an unplugged drive counts before any scan has seen it; the innermost watched folder
holding the file decides. A file row that says `online = 0` and lies in no away folder stays `offline`. `file_missing`
is checked for this one track (`Path.exists()`) in the api, and also holds for a row marked missing (after the offline
checks). A track without a file is `here`. For every state but
`here` `audio_url` is null too: the panel says the words where the picture would be ("Offline: connect the drive" ·
"Folder not found" · "This file isn't there any more."), keeps the player off, requests no spectrum and offers no Show in
Finder. `todo()` question and duplicate sides (`FileSide.online`) mean `here` by the folder rule only (and carry no
`audio_url` when false). The `detail` of lossy and fake rows is the source and bitrate ("YT Music · 131 kbps", "Qobuz"), as the badge already says the kHz.

`todo(filter="all", show_hidden=false)` — filter: `all|rekordbox_check|missing_file|same_song|duplicate|upgrade_ready|cdj|not_found|weak|good_lossy|fake|other` (any other word is `bad_args` / `usage`), or a list of those: every comma-separated word of every text is a group key, `all` among them (or none) means every group, and the groups come in the order below whatever order they were named in (the command line's `todo list --group fake,weak`; the window sends one key). `chips` count every group whichever are listed. Every group carries `multi` (bool): several of its items can be selected at once (`upgrade_ready`, `rekordbox_check`, `cdj`, `missing_file`).
Groups always in that order; `chips` counts exclude hidden; `filters` is the filter strip as shown (All, every filter that counts something, and each one asked for, at zero too, with its words and quality dot); `hidden_count` for "Show hidden (N)". The import adds two
groups after the first (see "Watched folders and the import" below): `same_song` and `duplicate`, whose items also carry
a `pair`; the user's own songs (`local:<n>`, in no playlist) are on To-do only under `upgrade_ready`, `missing_file`
(issue 43), in a question and in a duplicate group (their quality is for the Library to show). First group
`rekordbox_check` (label "Check in rekordbox", hint "the file changed; rekordbox needs a hand"): every track with a
`rekordbox_check`, also hidden tracks and tracks no longer in a playlist; `detail` is what to do in rekordbox ("This
track now plays the right song. In rekordbox: analyse it again and delete the old cues (they belong to the wrong
song)." / "This is a different edit. In rekordbox: analyse it again and set the cues again." for a real mismatch, no
measurement or an old record; "This is the same edit. In rekordbox: relocate the old entry to the new file, its cues
fit." when the two files were measured as the same edit; the two `swapped` texts after a swap); its button calls
`rekordbox_checked(track_id)`. Its items also carry `can_undo` (bool): the check belongs to a swap or an added file
that `undo_upgrade(track_id)` can still put back (the track still has that file and no newer version waits; whether
the files changed is checked when it runs). False for every other check and for upgrades from before undo existed. A track can be in two groups (e.g. Check in rekordbox and Not found); `chips.all`
counts each track once, `chips.rekordbox_check` every check item (hidden ones too; a batch is one item). `check_tracks`
counts the same checks as **tracks**: a batch counts its `size`, hidden tracks too, whatever the filter.

**Done and Undo** (`CheckButtons`, `actions.check_buttons`) stand on `track().decision`, on a `BatchCheck` and on
`undo_upgrade_preview` (over the songs asked, which is what a selection of several checks reads): `{done, undo,
undo_ids, cant_text}`. `done` is the `Action` `rekordbox_checked` over every song with an open check, `primary`, "Done"
when each is a Convert or a clean name of a file rekordbox doesn't have, else "Done, checked in rekordbox"; null when no
song has one. `undo` is the `Action` `undo_upgrade` over `undo_ids`, the songs that can be undone now: "Undo the
replace" / "Undo the conversion" / "Undo the clean name" for one song asked, "Undo all 3" for all of several (a batch of
the sync: "Undo all from this sync"), "Undo 2" for a part; `tip_text` says what goes back; null when none can.
`cant_text` is "2 can't be undone" for the songs asked that Undo leaves out, else null. Neither button is ever
`blocked` (that rekordbox is open is the job's to say). Their commands are `check done <keys>` (a batch: `check done
--batch aiff:<n>`) and `track undo <keys>`, for a batch too: `batch undo` would also try the songs already marked Done.
They are not in `TrackDetail.actions`. The page header
says "{n} tracks to check in rekordbox" from it, and "{n} tracks are not lossless yet" from the sum of the chips of the
groups below lossless (`upgrade_ready`, `not_found`, `weak`, `good_lossy`, `fake`, `other`), never from `chips.all`.
`sub` (`string[]`, amended at FC) is that header line itself, worded by the engine (`words.todo_sub`) as parts in order
of importance: "{n} tracks are not lossless yet", "{n} questions about your files" (`same_song` + `duplicate`), "{n}
tracks to check in rekordbox" (`check_tracks`), "{n} files won't play well on CDJs" (`chips.cdj`), "{n} songs are
missing their file" (`chips.missing_file`), each with its own singular ("1 track is not lossless yet", "1 question about
your files", "1 track to check in rekordbox", "1 file won't play well on CDJs", "1 song is missing its file") and only
when its number is above 0; `["Nothing to do"]` when none. The page shows the parts and drops whole ones where they don't
fit; the command line prints them joined by " · " on a "Summary" row of `todo list`.
`empty_text` is `empty`'s words for the command line (`all_lossless` "Everything is lossless.", `all_hidden` "Only hidden
tracks are left.", `nothing_here` "Nothing here."), null when `empty` is null; a listing of ONE group with nothing in it
(`question list`, `duplicate list`, `missing list`, `todo list --group G`) says that group's own words instead
(`words.TODO_GROUP_EMPTY`: "No questions are waiting.", "No duplicates to look at.", "No files are missing."), or
"Only hidden tracks are left." when only hidden items hold it; the window keeps its own copy until phase 6.
Shape: `Todo` (generated: `hub-ui/src/lib/bridge/types.gen.ts`, `discjockey help <command> --json`).

`playlists()` — rows top = highest priority.
Shape: `Playlists` (generated: `hub-ui/src/lib/bridge/types.gen.ts`, `discjockey help <command> --json`).
Each row's `place` is its place in the list counted from 1 at the top: the number `--at`, `--to` and the undo words of a
change to playlists.txt take (it was the 0-based `index` before issue 39 V4.2a).
`playlist_id` is the playlist's **ref** (a Spotify id stays bare, every other service's is `<service>:<id>`: `qobuz:<id>`,
`soundcloud:<user>/sets/<slug>` or `soundcloud:<user>/likes` (the link's path, lower case), `youtube_music:<list id>`); the page keys rows by it. `service` is one of `spotify|qobuz|soundcloud|youtube_music`, `service_name` is "Spotify",
"Qobuz", "SoundCloud" or "YouTube Music". `info.hint` words, always set once `info` is, what the row's service says for a playlist it won't show (Spotify:
"Follow ≠ own: make your own copy in Spotify."; Qobuz: "Make it public in Qobuz, or use one of your own playlists."; SoundCloud: "Make it public in SoundCloud, or use its private share link."; YouTube Music: "Set it to public or unlisted in YouTube Music."). `info.owner_name` is `""` when the name already says it (a SoundCloud likes list is named "{username}'s likes"), so the page names the owner once.
`needs_setting` (sources round) is `"read_liked_music"` for a listed YouTube Music Liked music line (`youtube_music:LM`, on or off in the file) while Settings' choice is off or no YouTube login is set up (the row reads "Liked music is off in Settings", it is not read and raises no problem), else `null`.
`info` is null until read (refresh or add_playlist); `tracks` is null when neither the tracks nor the playlist's count were read
(the row then shows no count). `quality` is always the five counts, all 0 while the playlist's tracks were not read (a
switched-off playlist is never read), never null: the row reads it when it is switched on. `version` must be sent to
`save_playlists`. `overlaps` is for the panel when nothing is unsaved: each track that is in several switched-on
playlists, with `folders` (in list order) and `lands_in` (the first). `problem` is what the sync would say about the file.
`tidy.waiting` counts what a tidy-up would tick by default (`planner.out_of_place`: files the playlist order puts
elsewhere, not placed by the user); the page's "Tidy up files" badge; it is 0 while no playlist is listed. `rows_text` says how many
lines `rows` has in words ("1 playlist", "3 playlists"): Setup's list head.

`limits(service="qobuz")` — the Download limits page. `service`: `qobuz|youtube|soundcloud` (else refused).
Shape: `Limits` (generated: `hub-ui/src/lib/bridge/types.gen.ts`, `discjockey help <command> --json`).
`cards` are always all three services in quality order; a service that is not set up has zeros. `usage` is null when
`service` is not set up, else the page of that service: `days` are 14 entries oldest first; `zones` are 5 entries (Qobuz
and SoundCloud: careful 1–40, normal 41–60, faster 61–79, fast 80–100, risky 101–500; YouTube: careful 1–20, normal
21–30, faster 31–45, fast 46–60, risky 61–500); `recommended` is 60 Qobuz, 30 YouTube, 60 SoundCloud. `behind` is "Qobuz"
for an account while Qobuz is set up (it only gets the tracks Qobuz lacks; `still_to_load` is then all null and
`what_if.days_to_load` null), else null. `signals` are those of the last 14 days (`new`: after the time in settings.json
`warnings_seen[service]`, or never marked; `clears_in`: days until it leaves the 14 days, 1 = tomorrow);
`signal_summary` has a count for every kind of the service: Qobuz `login_failed, search_failed, download_rejected,
preview_only, duration_mismatch, auto_stop`; YouTube `cookies_unreadable, bot_check, rate_limited, refused,
premium_missing, download_rejected, auto_stop`; SoundCloud the same without `bot_check`. A card's `paused` is an
`auto_stop` today; `warnings` counts the signals of the last 14 days, `new_warnings` those after the last "Got it".

`limits_what_if(service, limit, extra_today=None)` — "What N per day means" while the slider moves (no write). The service
must be set up (else refused "Set up YouTube Premium first."); `limit` 1–500, `extra_today` 0–200; `None` (the command
line's omitted `--extra-today`) keeps today's extra, 0 clears it. For an account behind
Qobuz `days_to_load` is null.
Shape: `WhatIf` (generated: `hub-ui/src/lib/bridge/types.gen.ts`, `discjockey help <command> --json`).

`runs(since?)` → `Runs` (`{"runs": [RunSummary, newest first]}`); `since` (an ISO time, the command line's `--since` after it resolved the word) keeps the runs that started at or after it, a run with no readable time is kept; the window sends none. `run(run_id)` (the command line also says `report:<id>` or `last`, the newest report that reads) → `RunAnswer` (`{"run": RunDetail}`), the end screen; it reads that one report file, and an id with no report file, or one whose file does not read, is `refused`. `RunSummary.end` says how a run ended (`views.run_end`; the first that fits of `crashed`, `stopped`, `problems`, `nothing`, `finished`); `RunDetail.said` is a crashed run's problem in the words of its `JobFinished.said`. `RunDetail.sync_rest`: a stopped run whose songs the next sync takes up (not the ones left out or over a daily limit) and after which no sync has filed a report; only then are the report files filed after it read too (an Auto-upgrade alone takes none of those songs; a file that does not read counts as a sync).
Shape: `RunAnswer` (generated: `hub-ui/src/lib/bridge/types.gen.ts`, `discjockey help <command> --json`).
`RunDetail.lists` (`views.end_lists`) is the end screen's lists in its order, each a list of `EndPart`s (`title_text`,
`count_text`, `path`, `rows`), one with no song left out; `RunDetail.rest` is the parts the screen only counts. Every row
of the report is in exactly one part. `needs_you`: the rows of `PROBLEM_SECTIONS` with a song, one a song (its worst
problem's row, the notes of all), so as many as `counts.needs_you`. `added`: the new files, one a song (as
`counts.added`; its row badged by the file the run left it with), a part per playlist folder, in playlists.txt order,
the others after by name, each by artist and title; `path` is the folder Show in Finder opens, null when it is not on the
disk or the song is in none. `auto_upgrade`: `upgraded`, `waiting` and `refused` (an `upgrade_waits` row the run's block
says was refused). `placed`: `placed_missing`. `other`: every other section with a song that `rest` does not name.
`rekordbox`: every open check. `rest`: `checked`, `queued`, `skipped`, `recovered` and every row that names no song,
one part a section, without cover and badge. `sections`, `needs_you`, `for_rekordbox`, `folder_order`, `queued`,
`upgrades_ready`, `section_labels` and `part_labels` stay until the window reads the lists.
`RunDetail.notes` (`views.end_notes`, `EndNote {key, text, act_text}`) is what the numbers can't say, in this order:
`auto_upgrade` (the block's `line`), `trouble` (the note of each `errors` row that names no song; past five, four and a
count of the rest), `unread` (each playlist the run left unread, as the report's `unread` holds it), `upgrades` (the
songs of To-do's Upgrade ready list; `act_text` "Review" opens them), `paused` and `limit` (one a service: songs
waiting because it was paused after failed requests, or was over its daily limit), `new_since` (songs new since the
preview), `checked` (songs checked for a better version) and `waiting` (the other songs the next sync takes up). A
waiting song is told apart by the note of its `queued` row and counted in one note; those the user left out are in none.
`upgrades` and `new_since` stand only in the newest report, which the files' names tell without reading one (an older
run's new songs count under `waiting`). A
stopped run has no `paused`, `new_since` or `waiting`: its `end.note_text` counts those songs.
The report's `.json` has `unread` (a list of lines, "<folder>: <why>", absent when every playlist was read) and its
`.md` the section "Playlists not read this time". A run leaves a playlist unread, and goes on, when its account is
paused today or the read met a warning sign (today only YouTube Music's Liked music); a Liked music line that is switched
off in Settings is the user's choice and is not listed.
Every row of `lists`, `sections` and `needs_you` with a `track_id` except `queued` carries `cover_url` (the file's own cover, else Spotify's, else null) and
`badge` (`ResultBadge`, `views.result_badge`: `tone` and `quality` for the colour, `text`, `row_text` (the badge in a
list of songs: for a lossy file with its source, "20.0 kHz · YT Music", for no internet "NO INTERNET · retried next
run"), `chip` (`"lossless"`, `"lossy"`, `"problems"` or null: the filter of a live list the row falls under, null for one
that is in "All" alone), `line_text`, and `picture`, the `which` of `spectrum` for the line's file, null without one);
both are made when the run is read, the report holds neither.
`section_labels` are the report's own title of every section (`report.SECTIONS`; the end screen's part of the placements
reads `placed_missing`) and `part_labels` the titles of the Auto-upgrade parts that hold rows of more than one section
(`report.PART_LABELS`: `upgraded`, `waiting`, `refused`); the window prints them as they are.

`spectrum(track_id, which="current")` — which: `current|upgrade`; answers `SpectrumAnswer` (`{"spectrum": Spectrum}`).
Shape: `SpectrumAnswer` (generated: `hub-ui/src/lib/bridge/types.gen.ts`, `discjockey help <command> --json`).
`data` is base64 of `cols*bands` bytes, row by row in time, each row low→high frequency (band width `max_hz/bands`); byte v → dB
= `floor_db * (1 - v/255)` (0 dB = loudest cell). Draw the cutoff line at `cutoff_hz` (null = none). `waveform` is base64
of `cols` bytes, one per column (the same columns as the matrix): the largest sample anywhere in that column's stretch
of the track (1/`cols` of its length), 0 = silence, 255 = the loudest column, linear. A kick's attack shows as its peak;
the matrix's mean energy would not show it. Files cached before the field existed are made again.

(`media_url` is gone, issue 39 V2.5b: no page called it; a row's `audio_url` is the playable address. Its command-line
row answers the `dropped` refusal.)

`setup_status()` — what is set up; open the wizard when `complete` is false. Unbound (no music folder yet) `playlists`
and `complete` are false. `downloads` is Setup's Downloads step (Qobuz and the other download logins): done when Qobuz is
signed in or left out (`qobuz_skipped`; `qobuz` itself stays false). Setup's "Your existing music" step (after `music`)
is not among the required steps: `existing` (an import folder is watched, or `import_skipped`, set by
`setup_skip_import`) never changes `next_step` or `complete` and never blocks Continue. `auto_upgrade` is false too when
settings.json can't be read, because a sync can't start from it. The `spotify` step is done in
`spotify.state` `connected` (a saved login, with or without a Client ID) or `left_out` (`spotify_skipped` and no switched-on
Spotify line): one rule for Setup and Settings (`views.setup_done`). A skipped Spotify is no problem in the read status
unless `playlists.txt` has a Spotify line (`services` lists only the services the lines use), and then it is not done
either. `spotify_tone` marks Setup's Spotify line (`good` connected, else `none`) and `spotify_can_skip` says whether
"I don't use Spotify" is offered; connecting Spotify (`setup_spotify_login`) clears it. `youtube_music.liked_music` only
counts with a YouTube account: forgetting that login turns it off for good; `set_read_liked_music` changes it,
`add_liked_music` lists it. It never carries a secret, only whether it is there.
Shape: `SetupStatus` (generated: `hub-ui/src/lib/bridge/types.gen.ts`, `discjockey help <command> --json`).

### Tidy-up and the move log (read, any time; in `LIBRARY_METHODS`)

`tidy_preview(moves = null, every = false, with_yours = false)` — every file the playlist order puts somewhere else
("Tidy up files"; the window sends no argument). Each row is a track row (as `library()` rows) with where it is and where
it goes and `key` (`file:<file_id>`, the id the command line names it by; the window ignores it); a `skip` (`offline`
"Offline, skipped", `not_found` "Not where Discjockey last saw it", `name_taken` "A file with this name is already in
{to}") means the row cannot be ticked; `ticked` rows move by default (no `skip`, placed by the app). With a selection it
is `tidy run`'s dry run: `moves` (`[[file_id, from_path]]`, the named files), or `every` (`--all`: the ticked rows), with
`with_yours` (the rows placed by `user` or `import` and not skipped, as the window's "Put these in playlist order too");
`rows` then lists only the chosen rows (in preview order) and `ticked` counts those, `items` has one per chosen row
(`{key, file_id, from_path, to}`, `to` the folder it goes to: the plan's answer for the file, so one whose target moved
since is `changed`) and `plan_extra` is `{way: "files" | "all" | "all_with_yours"}` (the plan keeps it; the command line
does not print it); `empty`, `empty_text`, `yours`, `rekordbox` and `undo_note` stay answers about every row. The ways go together by
one rule (`api.tidy_way`): `moves` with `every` is `bad_args` `conflicting_flags` (`TIDY_ONE_WAY`), `with_yours` without
`every` too (`TIDY_YOURS_NEEDS_ALL`), `moves == []` is `refused` ("No files were chosen to move."), a named file that is not out of
place is `bad_args` `unknown_id` (`TIDY_NOT_LISTED`). Without a selection the answer also has `next`: the dry run of
`tidy run --all` (when `ticked` > 0) and of `tidy run --all --with-yours` (when `yours.movable` > 0), each making a plan. `empty_text` is the text shown instead of the list (`empty` is true exactly when it is set): "Every file is where
the playlist order puts it." with no rows, or "{n} files are where you put them, not where the playlist order puts
them." when only `yours` rows are left (the button then stays usable). `yours` is the "You put these here" group of the
list with its one control "Put these in playlist order too" (ticks every movable row of the group). Each row has `group` (`skipped` when it has a `skip`, else `yours`, else `main`) and `from_text`/`to_text` (`""` is "Library"); `tickable` counts the rows with no `skip`, and `count_text` is the line over the files this answer moves ("8 files move from A to B."): the rows ticked by default, with a selection the chosen rows that can move, null when none moves (`words.tidy_count`). An undo row has the same `from_text`/`to_text` and `name_text` ("{label}, the whole folder" for a folder row).
Shape: `TidyPreview` (generated: `hub-ui/src/lib/bridge/types.gen.ts`, `discjockey help <command> --json`).

`move_batches()` — the 20 newest move batches, newest first, and how many there are in all (`total`); empty while
nothing was ever moved. `title`: "Tidy-up", "Saved playlists", "Renamed {old} to {new}", "Undo of: {title}"; `moved` counts
the files moved (a folder rename counts the files it carried); `undoable` is how many moves an undo could still make
today (0: the Undo button reads "Nothing left to undo"); `summary` "{n} files moved" / "1 file moved", plus " · {k} not
moved". The engine says the row's words and the button's gate: `when_text` ("Today 21:47", "Yesterday 21:47", else "Mon 13 Oct",
with the year when it is not this year's; `words.run_when`), `undo_text` (the summary, or "Nothing left to undo" when no move can
go back) and `blocked` / `blocked_text` (Undo is off, and why).
Shape: `MoveBatches` (generated: `hub-ui/src/lib/bridge/types.gen.ts`, `discjockey help <command> --json`).

`undo_preview(batch_id)` — what undoing a batch would do, move by move (a batch the log does not know: `refused`,
"Discjockey has no record of that tidy-up."). A row's `skip` is as above, plus `moved_on` "Moved or changed since" / "The
folder {new} isn't there any more", `place_taken` "Another file is in its old place now" / "A folder called {old} is in
your Library again." / "Another playlist is called {old} now.", `playlist_renamed` "The playlist isn't called {new} any
more". For a folder row `files` is how many files are in the folder now, else the count the rename carried; for a file
row it is null. `warning` holds the lines for the confirmation (rekordbox; for a folder rename also that the folder and
the playlist get their old name back); `nothing_left` true: the page then offers no Undo, and `nothing_left_text` says why
("Nothing left to undo"; null otherwise); `confirm_text` is the confirm button ("Move 2 files back"). `undone_by` (absent otherwise) is the id of the undo that put the batch back already, when nothing of it can go back now: the command line's dry run then says so in its `message` (`UNDONE_ALREADY`). The command line pages `rows` in
`--json` (`--limit`, `--offset`: `page.list` "rows"), as it pages `tidy_preview`'s `rows` and a playlist change's `tidy.rows`
(a list `items` keeps the entries of the page's rows, matched by `key`, and on the first page the rename items).
Shape: `UndoPreview` (generated: `hub-ui/src/lib/bridge/types.gen.ts`, `discjockey help <command> --json`).

### Read with network (refused with `sync_running` while any sync runs)

`search_candidates(track_id)` — the versions the sources offer for a song. The current version is first (`current: true`,
"you marked it as wrong" when `rejected`); colour `length_diff_s` green within ±3 s. Send a Candidate back unchanged to
`preview` / `use_candidate`. The current version's row carries its download link (`url`; null for Qobuz, whose
versions have no link and no preview). Each row has `cand_id`, `cand:<source>:<id>`, the id the command line names the
version by (the window ignores it): every search remembers its versions in `<support>/cache/versions/`, one file each
(`<source>_<id>.json`, the newest search's facts, never a `secret` or a `direct` flag), so a later command of any process
can name one. Each Qobuz request waits its slot in the one pacing of this Mac (2-5 s after the previous Qobuz
request of any process); a Qobuz that three failed requests in a row paused (until the next sync starts, in any process)
is not asked at all: `notes` says "Qobuz was not searched: it is paused after 3 failed requests in a row." A search never
changes that streak. "Any sync" is any process's (the registry, a queued one too), whatever music folder it is for.
Shape: `Candidates` (generated: `hub-ui/src/lib/bridge/types.gen.ts`, `discjockey help <command> --json`).

`preview(track_id, candidate)` — 30 s AIFF for youtube_music/soundcloud/youtube only (`can_preview`); qobuz → refused
"Qobuz versions have no preview." Plays 20 s of it in the UI. The answer is `{url, path}`: `path` is the AIFF's absolute
path (`<support>/cache/previews/<source>_<id>.aiff`); `url` is the media server's address when there is a media server
(the window; "The preview can't be played here." only when it gives none), else on the command line the file's
`file://` address.
Shape: `PreviewAnswer` (generated: `hub-ui/src/lib/bridge/types.gen.ts`, `discjockey help <command> --json`).

`add_playlist(url, lines = null)` — pasted link, a playlist of Spotify, Qobuz, SoundCloud or YouTube Music (`sources.recognise`); its info and tracks are read
through that service's reader. The link is first run through `sources.expand`: a short SoundCloud link (`on.soundcloud.com/…`) becomes the set's or likes list's link, and `soundcloud.com/you/likes` becomes `<your permalink>/likes` through the SoundCloud login of Settings (the stored line then needs no login; this may ask macOS for the browser's Keychain access). A failure there (or in the read) is an ordinary `ok: false` answer with its `kind` and `service`, never a rejection. `lines` is the window's draft (`PlaylistLine`s; the command line never sends it): a playlist the draft lists already (`sources.recognise`'s ref, however the link is written) is refused `exists` with `playlist_words.PLAYLIST_LISTED`, before any reader opens or login is checked. The answer carries the words of the found card and of the new row (`info_text`/`info_tone`, `found_text`, `read_text`).
Shape: `AddedPlaylist` (generated: `hub-ui/src/lib/bridge/types.gen.ts`, `discjockey help <command> --json`).
Add the row with `link` and `suggested_folder` (editable). `hint` (when not readable) is the service's words, the same as
`info.hint`. The answers that are not ok carry the service:
`{"ok": false, "kind": "playlist_unreadable", "service": "qobuz", "message": "Qobuz doesn't show this playlist. It
must be public or one of yours. Check the link."}` (a Qobuz playlist Qobuz won't show), and
`{"ok": false, "kind": "not_set_up", "service": "qobuz"|"spotify", "message": "Connect Qobuz first."}` (that service
isn't connected: nothing is read; SoundCloud and YouTube Music need no login), and, with the words of the engine,
`{"ok": false, "kind": "playlist_unreadable", "service": "soundcloud", "message": "SoundCloud doesn't show this playlist. It may be private or removed; for a private set, use its private share link."}`,
`{"ok": false, "kind": "playlist_unreadable", "service": "youtube_music", "message": "This is a YouTube mix, which changes every time it plays. Save its songs to a playlist and paste that link."}` (a mix, or liked videos / Watch later: the YouTube Music reader refuses them before any request),
`{"ok": false, "kind": "setting_off", "setting": "read_liked_music", "service": "youtube_music", "message": "Reading your Liked music is off. Turn it on in Settings."}` (a `list=LM` link while the choice is off, or on without a YouTube login: nothing is read, there are no other facts; the page shows its "needs a setting" form named `Liked music`, owner `yours`). While it is on, the link is read through the YouTube login like any playlist and answers the normal found card (name, owner, count); while the YouTube account is paused today (a bot check or too many requests recorded for it) the answer is `{"ok": false, "kind": "offline", "service": "youtube_music", …}` before any request, and a bot check met by this read is recorded as that account's warning sign,
`{"ok": false, "kind": "login_expired", "service": "soundcloud", …}` and `{"ok": false, "kind": "offline", "service": "soundcloud"|"youtube_music", …}`. A link that is no service's is `refused` without `service`: "That isn't a playlist link Discjockey can read. Open the playlist in Spotify, Qobuz, SoundCloud or YouTube Music, choose Share, then Copy link, and paste it here."

`preview_playlist_change(lines = null, op = null, read_unread = false, files = null)` — `lines`: `[{"folder", "link", "enabled"}]` in the new order
(top first); `null` is the file's own lines. `op` is one change (`PlaylistOp`: `add`, `remove`, `rename`, `move`, `enable`,
`disable`, `edit`, each with the keys it needs; the command line's `playlist …` words) made to those lines, so the answer
is the change of the lines after it; the answer's `lines` are the lines after it and `version` is the file's version the
preview was made on (what `save_playlists` checks). `items` lists every choice the save question offers, each with the id the
command line names it by (`SaveItem`: `key` `rename:<old folder>` or `file:<id>`, `kind`, `from`, `to`, and for a move
`file_id`, `from_path`, `ticked` (the window's tick), `by_rename` (the old folder whose rename on disk carries it); for a
rename `files`, how many files it carries): first the folder renames that are offered, then the files that can move, in
row order; no page reads it yet. A change `op` on the file's own rows (no `lines`) adds `plan_extra` `{version, change}`,
what the plan of its dry run keeps beside `items` (the command line keeps it in the plan and does not print it): the command line stores every such dry run as a plan, also one with no
items, and `change` (12 hex of the list the change leaves) makes `rename A B` and `rename A C` two plans. A change that can't be made is `refused` with its words ("None of your
playlists is called {name}.", "A place in your playlists goes from 1 to {n}.", …); an `add` of a short SoundCloud link is
`bad_args` (`usage`) with `next` `playlist check <link>` (a preview opens nothing), an `add` without `folder` of a playlist
nobody read is `bad_args` (`usage`) with the same `next`, one whose playlist is read takes its suggested folder.
Only with `read_unread` (the window sends `true`): a running sync refuses the preview (`sync_running`), and a switched-on
line whose playlist was not read yet is read once, through its own service's reader; a service that
isn't connected, or a playlist its service won't show, is skipped without an error (that line then counts as unread). A Liked music line while the choice is off or the YouTube account is paused is not read either; for the paused account the read says so (a warning, and in a run's report).
Without `read_unread` nothing goes to the network and library.db is not written: an unread line is in `unknown`, and `next`
holds `playlist check <link>` for each. With `op` (and no `lines`) and no `problem`, `next` then ends with the line that makes the
change (`playlist … --if-version <version>`, the version the preview read; with `tidy`, two lines: `--files move` and `--files leave`),
so the change is made only if playlists.txt is still as the preview read it; the command line's `call` may add `library scan` after them.
`headline` is ready to show (for `moves` and `rename` it is "{n} files would sit in a different folder" / "1 file would
sit in a different folder"); `checklist` is 3-4 lines (for `moves` and `rename`: the downloads line, "Nothing is deleted",
"Files move only if you choose to", "Moves can be undone on this page"; for the other kinds "Happens at the next sync, not
right away").
`switch_off`: a playlist is switched off by this edit and nothing else changes (also when none of its songs was read:
`stopped` 0); its `headline` is "Left out of the sync, its files stay" (as Sync's switch: nothing is downloaded for it, no
file is deleted or moved). `folders` lists a switched-off playlist's folder with `after` 0, because the counts are made of
the playlists that are on; the page does not show it as a folder whose files change.
`tidy` has the files with a place this change would put elsewhere (each a row of `tidy_preview()`; `by_rename` names the
old folder whose rename on disk would put the file at its target, else null). `renames` has one offer per playlist whose
folder name changes other than in case and whose old folder is in `Library/`: `offered` false means the page shows
`why_not` ("A folder called {new} is already in your Library." / "{old} is still the folder of another playlist.")
instead of the choice; `option` "Rename the folder on disk too", `detail` "One folder move instead of {n} file moves.".
`tidy` also carries `rekordbox` (the notes about rekordbox when files move) and `undo_note`, the tidy-up preview's words, and `count_text`, the line over the files the save moves: with no `files` the default save (each offered rename as one route of the files it carries, then the ticked rows no offered rename carries), else the answer `files` (the save's third argument, checked as `save_playlists` checks it, the window's own answer counted as sent; `leave` moves nothing: null). `files` changes nothing else of the answer, and the command line's `--dry-run` passes it.
`reroute`: only tracks without a file yet change folder ("24 tracks will go to 03_06_2026 instead of Powertrance"), no
file moves; `problem`: what is wrong with the lines (Save would be refused), else null. The old `moves` list is gone.
Shape: `ChangePreview` (generated: `hub-ui/src/lib/bridge/types.gen.ts`, `discjockey help <command> --json`).

### Write jobs (→ `{"job_id"}`; outcome in `JobFinished.result`)

Every write method answers `{"job_id"}` at once and the job ends with exactly one `JobFinished`: `ok` true with its
`result`, or a `problem` kind (the table above) with a `message`, and for some kinds a `result` that still carries what was
done (`stopped`, `rekordbox_open`, `busy`, `refused`). A job's success can carry words in `JobFinished.message`, empty
otherwise (the import's "Imported 3 files."). A job that crashed has `result` null, except a batch job and a crashed sync (see below).
Stop (`stop()` → `{"stopped": bool}`, not a job) stops the current write job safely: what was done is saved, the job ends
`stopped` and still carries its result so far. The batch jobs (`upgrade_batch`, `upgrade_add_new`, `upgrade_discard`,
`aiff_batch`, `batch_resume`) carry their result however they end, with `end` (`BatchEnd`: how it ended, as a page says
it, with a list of the songs skipped or failed and one of the songs not reached, and `resume` or `again`, its Resume or
Try again); one that fails before its batch began, a crash included, carries the empty batch (`batch` null, `total` 0, no rows),
and the command line prints no page for it. A crash after a batch began leaves it `stopped` (`stop_reason` `crash`) with
the songs not reached still `planned`, so `batch_resume` goes on with them. `stop(job_id)` does the same for any job of this support folder, the Terminal's too (it writes the job's stop file, as `job stop`
does; only "Stop safely"): `{"stopped": true}` for a queued, running or stopping job, `false` for one that has ended, `bad_args` `unknown_id` for an id
the registry has no folder for. The result of each job kind is its shape: `RESULTS` in
`discjockey/hub/shapes/` maps the kind to it (`schemas.gen.json` `results`), and the method's own entry in `ANSWERS` names the
same shape. Rules per method:

**`rev` and `expect`.** Every `TrackRow` (so every read of a song) carries `rev`, 10 hex characters of the record's `models.snapshot` (status, path, the source and source id of the file that stands, and the parked file with its source, source id and found date; null for a row with no record, a duplicate group or a batch). The single-track writes (`hide` and `upgrade` for one song, `add_bought_file`, `use_candidate`, `use_link`, `reject_current`) take an optional last parameter `expect` (`hide` and `upgrade` only with one song: with several it is `bad_args` `usage`, "--if-rev takes one song."), the command line's `--if-rev`: when given and different from the record's `rev` now, the write is refused `changed` with reason `rev_changed`, `data.rev` the current rev, and nothing is done; without it the write acts on the record as it is (a song that is gone is `changed` either way). The window sends the `rev` of the row it acted on; the hub keeps no memory of what a page showed.

(The import's jobs — `add_watched_folder`, `start_import`, `remove_watched_folder`, `answer_same_song`,
`keep_duplicates`, `keep_file` — are in "Watched folders and the import"; `setup_skip_import`,
`edit_favourites` and `set_crate_shown` are brief saves.)

| method (positional args) | job kind | rules of its outcome |
|---|---|---|
| `start_sync(plan_id, selected, how_many)` — the preview's `plan_id` and the ticked action `id`s of that plan; the window sends both. No plan id: the stored read's plan, as a fresh `sync_preview` shows it (`refused` `not_set_up`, "sync read" next, while nothing was read), and `selected` without a plan id is `bad_args` `usage` (ids belong to a plan). No `selected` (the command line's `--how-many`): `how_many` — `5`, `10`, `25`, `50`, a number of downloads, `fits` (what today's allowance leaves) or `all` — ticks the plan's actions in the Sync scope as the window's chip does (`views.ticks`: every action that is no download, and that many downloads in run order), the preview's default chip when none is given; `selected` and `how_many` together are `bad_args` `conflicting_flags`, any other `how_many` `usage`. An unknown plan `bad_args` `unknown_id`; one older than 24 hours or of another music folder `refused` `plan_expired`; an id the plan does not hold, or a `selected` that is no list, `refused`; an empty `selected` starts a sync with no actions: it still reads your playlists and runs the Auto-upgrade phase (`finish_quietly`), so for an agent `start_sync(plan, [])` is not a no-op). Only those actions run, as `run.select_actions` decides against the run's fresh plan; the actions the fresh plan has that the plan did not (a moved target counts) are left for the next sync and listed by their fresh ids in the result's `new_since_plan`. The job's registry `args` are `{plan_id, selected}` (a Terminal sync's: the plan used and the ids it chose, `how_many` as typed beside them, not the words of its line) and `job_status().last_sync` answers the newest sync's | `sync` | with the switch on, the run's last phase is Auto-upgrade: it sends `BatchProgress` events and the report's `.json` carries `auto_upgrade`, see below; with the switch off the phase still runs for the placements of missing songs (issue 43), alone, see "Auto-upgrade"; a `crashed` sync still carries its result (`exit_code` 1, `report` its crash note, `actions` 0 when it crashed before the plan); the command line's `data` (`SyncRunData`) adds `counts` (each report section with a result: its key and how many) and `failed` (the report's Errors, `{track_id, artist, title, text}`), and `batch_id` (the batch the Auto-upgrade phase made; with the envelope's `next` and `person_steps` it says what to do in rekordbox, from the one rule `--auto-upgrade-only` uses too), and its outcome is `partial` when something failed and something was done, `failed` when only failures (or a report that cannot be read after a failing exit code), else `ok` |
| `save_playlists(lines = null, loaded_version = null, files = null, op = null, plan_id = null)` — exactly one of `lines` (the window's whole list) and `op` (one change, `PlaylistOp`, made to the file's rows under the lock: no rows on the command line or in the job's files); both or neither is `refused`. `loaded_version` null is no check; a different one is `changed` (with `op`: reason `version_changed`, `next` `playlist list`, answered before any job and before the change's own name and link checks, then asked again under the lock). `files` answers the save question when the change retargets files: `null` (nothing to ask) or `{choice: "leave"\|"move", renames: [[old, new]], moves: [[file_id, from_path]], no_rename: bool, no_moves: [[file_id, from_path]]}` (`from_path` as `preview_playlist_change`'s rows send it). What "move" chooses is one rule (`api.save_keys`) on the change's offers (`items`): without picks every offered folder rename and every ticked file no chosen rename carries; `renames` and `moves` are exactly those named, `no_rename` no folder rename (the files it would have carried move one by one), `no_moves` every default move but those. A pick that names no offer is `bad_args` (`unknown_id`), `renames` with `no_rename`, `moves` with `no_moves`, or a file a chosen rename carries named by `moves`/`no_moves` is `bad_args` (`conflicting_flags`), a pick with no `choice` is `bad_args` (`usage`) and with `leave` `bad_args` (`conflicting_flags`), each answered before any job (the window's `leave` sends empty lists: still fine). The window's own save (`lines`) that sends both `renames` and `moves` and no `no_*` key is taken as sent: a stale entry is skipped `changed` by the move batch, as before. `plan_id` (an `op` only; with `lines` it is `refused`) is the plan of that change's dry run (`plan_extra`): its `version` is the file's version to hold (`loaded_version` too, when it is the same one, else `bad_args` `conflicting_flags`; a file that changed since is `version_changed` whose `next` is the change's dry run), and a plan of another command or another change is `bad_args` `unknown_id` (with that dry run as `next`). The write runs only the offers the plan saw: one whose answer changed since (the plan's, or without a plan the command's start) is left out and listed in the result's `skipped` (`changed`), one the plan had not seen in `new_since_plan`; a plan does not answer the save question (`needs_choice` as without it). An `op` that would put files elsewhere and no `files` is `refused` with reason `needs_choice` and the change preview as `data` (without `lines`, `unknown`, `next`: those carry the file's links); its own `next` has the two lines that make the change, `--files move` and `--files leave`, each guarded by the version the refusal read. A save that changes the file keeps the file as it was in `<music>/.discjockey/playlists/<stamp>.txt` (the newest 20; for the window's whole-list save and `edit`) and is logged for `history` (`ops.log_change`). `leave` makes the files this save would have moved the user's own placement (a later tidy-up lists them apart); `move` renames the chosen folders on disk (one batch each), then moves the chosen files (one batch). A malformed `files` is `refused` before a job starts. The result is `{version, batches, skipped?, new_since_plan?, moved, moves_skipped, undo_batch, undo_list, undo_blocked_text}`: `moved` the files moved over all the batches, `moves_skipped` every batch's skipped moves in batch order (each with `tone`, `problem` for `failed`, else `warn`), and where Undo goes: `undo_batch` the one batch that moved files, `undo_list` true when more than one did (a failed or stopped result has them too), `undo_blocked_text` "Nothing left to undo" when none did (else null; a `BatchResult` says it the same way when it has no `batch_id`). A typed link of an `op` is in the job's `args` (state.json); the file's rows never are | `save_playlists` | problem `changed` = "playlists.txt was changed elsewhere…". On the command line the outcome is `partial` (the file is saved) when a batch has skipped moves ("playlists.txt was saved, but N files were not moved. The batches below say which and why.") or the result lists a chosen offer in `skipped` (it changed since the plan; "N choices changed since they were shown and were not made. The skipped list below says which."), the two sentences one after the other when both happen. A Stop after the save ends with problem `stopped` and the same result |
| `tidy_up(moves = null, every = false, with_yours = false, plan_id = null)` — exactly one way to say which files (`api.tidy_way`, the same rule as the preview's): `moves`, `[[file_id, from_path]]` from `tidy_preview` rows (an empty list is `refused`; the window's only way); `every` (the command line's `--all`: the rows a tidy-up ticks as they are when it starts) with `with_yours` (adds the rows the user put where they are); or `plan_id` (the plan of a `tidy_preview` with a selection, loaded and its command checked first: a plan of another command is `bad_args` `unknown_id`). Nothing said is `bad_args` `usage` (`TIDY_SAY_WHICH`), `moves` with `every`, `plan_id` with `every` or `with_yours`, `with_yours` without `every` are `bad_args` `conflicting_flags`, all answered before any job. Each sent file moves only if it still looks as shown. With a plan only its files that still stand run (as the dry run showed them: where the file is and the folder it goes to); one whose answer is another now is not moved and is a `skipped` row of the result with reason `changed`, one that is out of place now and the plan had not seen is not moved and is listed by `file:<id>` in `new_since_plan`; no file of a plan standing is `refused` `changed`, no job. `moves` beside `plan_id` name a subset: only those files are held against the plan, a named file the plan lacks is `new_since_plan`, one that is neither in the plan nor out of place is `unknown_id` (`TIDY_NOT_LISTED`). A sent file already where the playlist order puts it is skipped `in_place` ("Nothing to move: the playlist order doesn't put it anywhere else now"), not `not_found`. A way that chooses nothing makes no batch (`batch_id` null) and `JobFinished.message` is `TIDY_NOTHING`; a run in which nothing moved (every file skipped, or stopped first) keeps no batch either: `batch_id` null, `moved` 0, the files still listed in `skipped` with their reasons, and no row in the move log or `history`. A batch a command line starts says `via` `terminal` (`batch list`), the window's `window` | `tidy` | `BatchResult` (`new_since_plan` only when there are some). A Stop ends with problem `stopped` and the batch so far as `result`. On the command line the outcome is `partial` when something is `skipped`, and `next` has `batch undo moves:<id> --dry-run` (a batch was made) and `tidy run --dry-run` (`new_since_plan`) |
| `undo_moves(batch_id)` — undoes a batch as a batch of its own | `undo_moves` | an undo with nothing left to move, or in which nothing went back, has `batch_id` null (no batch is kept, and the batch it tried keeps its real `undone_by`); a Stop as for `tidy`; on the command line `batch undo moves:<n> --yes` (without `--yes` it is `refused` `needs_yes` with `undo_preview`'s answer), `partial` when something is `skipped`. A batch the log does not know, or one an undo has put back already so that nothing of it can go back now (`UNDONE_ALREADY`, naming that undo as `moves:<m>`), is `refused` before any job |
| `save_limits(service, limit, extra_today=None)` — the service must be set up (else refused); 1–500, 0–200; `None` keeps today's extra (the command line's omitted `--extra-today`), 0 clears it (the window always sends the number); the answer's `extra_today` is the extra saved | `save_limits` | |
| `mark_warnings_seen(service)` — "Got it" on Download limits; the service must be set up (else refused). Saves settings.json `warnings_seen[service]` = now: its signals up to now are no longer `new` | `mark_warnings_seen` | |
| `hide(track_ids, hidden, expect?)` — one song or several (`track_ids`, a list; the window sends one). One job, kind `hide` / `unhide`, one row per song in `results` (`SwitchResult`): a song that is not in the library any more is `skipped` (`changed`), a song already as asked is `done` ("nothing to change") and writes no line to the operations log, every other song gets its own log line. Every song skipped ends the job `changed` (`NONE_IN_LIBRARY`) with the result kept; the command line's `prejob_hide` answers that, and a lone song that is gone or changed, before any job | `hide` / `unhide` | `SwitchResult` |
| `never_download(track_ids, never)` — one song or several; with `never` a song must be in the sync plan (its actions or never rows, the plan as it is derived now), else it is `skipped` (`changed`), and none in it is `changed` before any job (`NOT_IN_PLAN` for one song, `NONE_IN_PLAN` for several); taking it back (`never` false) needs no plan row. One job per call, one row per song in `results` (`SwitchResult`); a song already as asked is `done` and writes no log line; every song skipped ends the job `changed` with the result kept (`prejob_never_download` answers the plan check before a job). With `never`, `words` also says where to take it back (`missing.NEVER_BACK`: the row leaves the Library's playlist view, so the toast is where the person learns it), and the command line's `next` is `track download` with the songs done | `never_download` | `SwitchResult` |
| `add_bought_file(track_id, path, expect?)` — `path` is an absolute path of a file this process can read (the `path` of a `FileDropped` with `readable: true`, or any file a command names); refused (`refused`, before a job starts) when there is no file at it or macOS doesn't let Discjockey read it; nothing is remembered between the drop and the call, so "Add" can be tried again with the same path | `add_bought_file` | |
| `use_candidate(track_id, candidate, expect?)` — answers `sync_running` (no job) while any sync runs, as the searches do: the download is paced like a sync's | `use_candidate` | |
| `use_link(track_id, url, expect?)` — Qobuz track / YouTube / YT Music / SoundCloud link; `sync_running` while any sync runs, as `use_candidate` | `use_link` | |
| `reject_current(track_id, expect?)` — "None of these"; sets `rekordbox_check` (`wrong_song`) | `reject_current` | |
| `rekordbox_checked(track_ids, batch_id?)` — "Done, checked in rekordbox" for a list (a batch card sends its done tracks): clears `rekordbox_check` and with it the undo. `batch_id` (the command line's `--batch aiff:<n>`; `track_ids` is then `[]`, both is `refused`, an unknown batch `refused`): the tracks that AIFF batch did; the window sends none | `rekordbox_checked` | `changed` when none of the named tracks had a check (the result still lists them as `not_checked`); the command line's own api finishes that job `ok` instead, `check done` answers `ok` with total 0 and the tracks as `skipped` rows |
| `upgrade(track_ids, mode, plan_id?, expect?)` — `same_track\|new_track\|discard`, a list (one track is a list of one; a string, an empty list or an unknown mode, `swap` and `add_new` included, is `refused`). `same_track` is **Same track for any format** and runs one AIFF batch; `new_track` / `discard` run the list one after the other | `upgrade_batch` (same_track) / `upgrade_add_new` / `upgrade_discard` | One song with `expect` is checked first (`changed`, reason `rev_changed`); more than one song with `expect` is `bad_args` (`usage`, "--if-rev takes one song."). One-track `new_track`/`discard` also refuse a song that is gone, and a failure ends the job with its own words. A batch ends as a problem that still carries the batch in `JobFinished.result`: `stopped` ("Stopped after {done} of {total}."), `rekordbox_open`, `busy` (another window or the Terminal holds `rekordbox.lock`), `refused` (nothing in it could be done; each reason in `results`). A batch of one track that meets rekordbox open or `busy` before anything ran is closed (`state` done, the item skipped `rekordbox_open`/`busy`), so no Resume is offered; a bigger batch stays `stopped`. `plan_id` (the command line's `--plan`, `same_track` / `new_track` only; `discard` refuses it): only the songs of that plan that still stand run, the others are `skipped` with reason `changed`, and `new_since_plan` lists the songs the plan did not have; an unknown plan is `bad_args`, an old one `refused`, a plan with nothing standing `refused` (`changed`). |
| `upgrade_all(plan_id?)` — Same track for every parked upgrade the To-do group counts as possible (`all.n`); `refused` ("None of these can be upgraded right now.") when none. The command line's `upgrade_all` also refuses (`refused`, reason `not_stopped`, `next: batch resume aiff:<n>`) while a stopped upgrade batch waits; the window's does not (it hides the button) | `upgrade_batch` (started by `upgrade_all`) | |
| `batch_resume(batch_id)` — the planned tracks of a stopped batch, eligibility asked again; `refused` for an unknown batch or one that is not stopped | `batch_resume` | |
| `batch_undo(batch_id)` — every track the batch did, newest first. For the command line (`batch undo aiff:<n> --yes`); the hub's batch card and its "Undo all {n}" send `undo_upgrade` over the card's own undoable tracks (`batch_undo` would also try tracks already marked Done and list them as refused) | `batch_undo` | `rekordbox_open` (nothing undone, every track `waiting`) or `stopped` carry the result; `refused` when nothing could be undone |
| `undo_upgrade(track_ids)` — "Undo" on `can_undo` items, a list, newest first (the order of the steps in operations.log, then batch/row id: timestamps are only seconds), one job: puts a swap, an added file or a Same track back (the upgrade waits again). Needs rekordbox closed where a step wrote it. Gone once `rekordbox_checked` ran | `undo_upgrade` | the job is `refused` (with the one track's own words, or "None of these could be undone.") when nothing was undone, `rekordbox_open` when rekordbox runs |

`rescan_library` answers like every write method: `console` (the holder's words, `words.holder_wait_text`: "Sync
running in the Terminal. Wait until it has finished.") while a terminal run holds the lock, `busy` ("Discjockey is still busy with the last change. Wait until it
has finished.") while another write job runs. While a scan runs (the `scan` job, or the scan that `sync_preview` runs
first) every write method answers `busy` with "Discjockey is checking your Library. Try again in a moment.". `scan` is the
job kind for `JobStarted` / `JobFinished`; it has no `track_id`. `library scan --json` prints the job's result. Issue 43:
nothing a song has is decided by one scan; a song whose file the scan does not see waits as missing and To-do lists it.

`use_candidate` / `use_link` answer `sync_running` while any sync runs (before anything else, as the searches do) and are
refused (problem `refused`) before any request to Qobuz (no login, no link lookup,
nothing counted) with the messages of `ops.refusal`: "This is the version you have now." (the candidate is the
current file); "Your current file is not where Discjockey expects it. Run a sync first, so it can find the file again."
(the file was moved in Finder); for Qobuz versions while Qobuz is paused "Not downloaded: Qobuz is paused, because
several Qobuz requests in a row failed (a warning sign for the account). Discjockey sends Qobuz nothing more until the
next sync starts. A YouTube Music or SoundCloud version still works."; and when the daily limit is used up "Not
downloaded: daily Qobuz limit reached. Try again tomorrow, or allow a few extra downloads on the Qobuz page." When the
old file was moved away to Superseded/, the entry gets `rekordbox_check` (`wrong_song`).

`upgrade(track_id, "new_track")`: the current file moves to `Superseded/<Folder>/` and the new lossless file gets the
correct name `Library/<Folder>/<Artist - Title>.aiff` (no "(lossless)"; an ID suffix only if another file has that
name); the entry gets `rekordbox_check` (`added_as_new`, with the measurement of the two files: `match`,
`offset_ms`, `aligned`), because rekordbox sees a new file as a new entry; an old AIFF entry can be relocated to it (by
hand: right-click › Relocate; rekordbox offers only files of the same type, so any other old file gets the new one as
a new track) and keeps its cues when the two are the same edit. When Discjockey knows rekordbox's
timeline of the old file, the new file is rendered lined up with it (`aligned: true`) and the cues fit to the sample;
otherwise the download is only renamed and the cues fit to within the measured offset.

The single operations (`hide`, `add_bought_file`, `use_candidate`, `use_link`, `reject_current`) check that the song is
as the page showed it: `expect` is the `rev` of the row acted on (see "`rev` and `expect`"); the hub keeps no memory of
what a page showed. Interrupted steps are finished first and shown (`recovered`).

The operations log (`reports/operations.jsonl`) also holds the changes that belong to no song: a line of `ops.log_change` has `track_id` "", `artist` and `title` null, and `group` (`playlists` or `settings`), `undo` (the command words of the opposite change, or null) and `version` (the playlists file after the change; null for a `settings` line, which has no guard) besides `time`, `operation`, `result` and `message`. `history` lists it with the message as its text; only the newest done line of its group offers its undo, and a `playlists` line only while the file is still at `version`; its offered command carries `--if-version <version>`. A change to playlists.txt is logged by `save_playlists` (a change `op`, `edit`, the window's whole-list save as `playlist_saved`) and by `add_liked_music` (`liked_music_add`). `set_auto_upgrade`, `set_read_liked_music`, `save_limits` and `set_sync_scope` each write a `settings` line (`setting_auto_upgrade`, `setting_read_liked_music`, `setting_limit`, `sync_scope_off` / `sync_scope_on`) when the value they save differs from the one before and a music folder is chosen; a switch says the value wanted, so the last write wins and no file version ends an undo.

Download jobs (`use_candidate`, `use_link`, `sync`) send the engine events (SourceChosen, Progress, ...) too.

Report section `rekordbox_check` ("Check in rekordbox", in `run(run_id).sections` and the .md report): every track
that still has a `rekordbox_check` when the run's report is written, `note` = the same text as the to-do `detail`.

### Other

`show_in_finder(track_id, which="current")`, `reveal(rel_path)` (inside the music folder only, e.g.
`"Library/Hard_Bounce"`, `".discjockey/reports"`; `"."` is the music folder itself), `open_report(run_id)`, `open_licenses()` (the licences folder, `Contents/Resources/licenses` in the app, in Finder; refused
when it is missing: "The licences folder is missing from this copy of Discjockey."), `open_external(url)` (web links, `http://` or `https://`,
system browser) → `Opened` `{target, opened, text}` (`target`: the absolute path or the web address; `text`: "Opened <target>.", with `print_only` "Would open <target>; nothing was opened."; generated). Each takes a last
parameter `print_only=false`, which the window never sends: the command line's `--print` runs every check, opens nothing and
answers `opened: false`. `show_in_finder(…, "upgrade")` is refused with "That file is not there." when the song has no parked file. `open_report("not-lossless")` opens `.discjockey/not_lossless.md` (the buy list), refused with "There is
no buy list yet: …" when the file is not there. `open_external`, `open_licenses` and `open_privacy_settings` work without a music folder.

`app_update(check?)` (immediate, also without a music folder: not a library method) — the last answer of the update check
(spec public-release §8). Without `check` it never touches the network: the window's own check keeps the answer in
memory, and a process with no window (the command line's `app info`) reads the cache while it is at most a day old. With
`check` (`app info --check`) the update check runs: GitHub is asked only when the cache is a day old or missing, and never
for a developer's version (it is never compared). `ran_check` says this call ran the check; `checked_at` is when the last
answer was fetched (null: never). `unknown` means no answer (offline, rate limit, or a version that isn't plain), and
then the page shows nothing; a call with `check` that ends `unknown` says why in `message` ("No answer: this is a
developer's version." / "No answer: GitHub could not be reached."), else `message` is null. `latest` and `url` are set
only for `available`, and the page opens `url` with `open_external`. Read it at boot; the `AppUpdate` event brings later
changes and carries `state`, `current`, `latest` and `url` with the three texts: `about_text` ("up to date", "1.8 is available",
null without an answer: the About row's state after the version), `link_text` ("Discjockey 1.8 is available" while
`available` with `latest` and `url`, else null) and `panel_text` ("Up to date" while `up_to_date`, else null: the About
panel's word), made by `views.update_words`.
Shape: `AppUpdate` (generated: `hub-ui/src/lib/bridge/types.gen.ts`, `discjockey help <command> --json`).

`quit()` (immediate) — closes the hub window (after `update_tools` or `rollback_tools` with `restart`: the page says
"Open Discjockey again" first, then calls it). Refused with `busy` ("Discjockey is still busy with the last change. Wait until
it has finished, then quit.") while a write job runs; otherwise `{}` and the window closes about 0.3 s later.

### Setup wizard

`setup_check_tools()` (immediate) — which programs are found, and the download tools of Settings → This Mac
(`download_tools`, a list in the card's order, yt-dlp then streamrip, each with its `name`: `version` is what this window
runs, `waiting` the version the next start uses when it differs (an update or a step back waits for a reopen), `previous`
the version **Go back** would use; streamrip is always `built_in` with null `waiting`/`previous`). If reading them fails
unexpectedly (or answers nothing), `download_tools` is null and `download_tools_problem` holds a plain sentence (the
logged detail stays out of it): it is set exactly when `download_tools` is null. The rest of the check still answers. The engine says the
words of the Programs card: `programs` (ffmpeg, ffprobe, deno in order: `purpose_text`, and `line_text` with "missing · "
in front while it isn't found, its `tone` (`good` found, `problem` missing) and `fix`, the Terminal line to type: once per command, so `brew install ffmpeg` stands under
ffmpeg only while ffmpeg and ffprobe are both missing, under ffprobe when only it is; null for a program that is found),
`tone` of the card as a whole (`problem` while any program is missing, else `good`: Settings' Programs row marks the same),
each download tool's `value_text` ("2025.10.22 (updated)", "(built in)", "not installed"),
`needs_reopen` (yt-dlp's `waiting` is set) with `reopen_title`, `reopen_text` and `reopen_quit_text` (before and after
Quit was pressed; null while nothing waits) and `back_text` ("Go back to yt-dlp 2025.1") with `back_confirm` (the question
before Go back): both null without a `previous` and, too, while a version waits for a reopen (Go back would only cancel
it: the person reopens first).
`update_tools` and `rollback_tools` end with `lines_text`, one line per tool ("yt-dlp 2025.1 → 2025.2", or "(already
the newest)"). `ToolsChange.restart` and `needs_reopen` agree right after a change; they can differ only when a
version can't be read.
Shape: `SetupTools` (generated: `hub-ui/src/lib/bridge/types.gen.ts`, `discjockey help <command> --json`).

| method | job kind | result |
|---|---|---|
| `setup_save_client_id(client_id)` (32 hex; a bad format is `refused` at once, with `step:spotify_app` in `person_steps`; the same ID as the saved one changes nothing: the token and the name stay; another ID removes the Spotify token and the name, in one hold of the support lock) | `setup_save_client_id` | Shape: `Empty` |
| `setup_spotify_login()` — opens the system browser; ends by itself, after 5 min (`login_failed`), or with `stop()` (`stopped`) → show Retry. While it waits its record carries the `step:sign_in` words in `person_steps` (cleared when it ends); its `JobFinished.service` is null. A Client ID saved while it waits ends it `refused` and drops the token it just saved; a name Spotify does not give leaves the login saved without one | `setup_spotify_login` | Shape: `SpotifyLogin` |
| `setup_qobuz_login(email, password)` — also stores `qobuz_last_check` (ok, or `login_failed` when Qobuz refuses the login; being offline or a Qobuz hiccup records nothing); a failed login puts the previous streamrip config back. An account made with Google, Apple or Facebook first sets a Qobuz password at `https://www.qobuz.com/signin/forget-password` (the page opens it with `open_external`) | `setup_qobuz_login` | Shape: `Empty` (`failed` + message) |
| `setup_skip_qobuz()` — "I don't have Qobuz": the Qobuz step counts as done | `setup_skip_qobuz` | Shape: `Empty` |
| `setup_skip_spotify()` — "I don't use Spotify": sets `spotify_skipped` (the Spotify step counts as done while no switched-on playlist is Spotify's) (playlists then come from the links of the other services); a later `setup_spotify_login` clears it | `setup_skip_spotify` | Shape: `Empty` |
| `set_read_liked_music(on)` — Settings' "Read my Liked music" (sources round): whether YouTube Music's Liked music line is read, through the YouTube login (a `YoutubeDL` of the read's own, never the download path's). Off by default; `on` must be a bool (`refused`); turning it on without a YouTube account fails `not_set_up` ("Sign in to YouTube first: Discjockey reads your Liked music through that login."). Turning it off never touches playlists.txt. While it is off a listed Liked music line is left out of every read like a switched-off line (no request, no problem, its files stay; its tracks are marked as not in a playlist like any switched-off line's); the same while the YouTube account is paused today (an `auto_stop`, `bot_check` or `rate_limited` sign recorded today), and a bot check or "too many requests" met by the Liked music read itself is recorded as the YouTube account's warning sign (Settings shows it, the account is then paused for the next Liked music reads) and ends only that line | `set_read_liked_music` | Shape: `LikedMusicSet` (the window ignores it, the command line says it) |
| `set_auto_upgrade(on)` — "Upgrade automatically when I sync" (Settings › Upgrades, Setup's Downloads step; stage C): whether a sync ends with Same track for every upgrade that needs no decision, while rekordbox is closed. On by default; `on` must be a bool (`refused`: "on must be true or false."). A settings job like every settings write: it holds no library lock for its run; its save takes the support lock (`busy` / `support_lock` after 2 s) and the library lock for the moment of the save (`busy` / `console`). Turning it off touches nothing that waits | `set_auto_upgrade` | Shape: `AutoUpgradeSet` (the window ignores it, the command line says it) |
| `sync_scope()` — the Sync scope (issue 39 V2.5b; settings.json `sync_scope`): the playlists and folders left out of a sync (`off`: `{target, name}`; `target` is `playlist:<ref>` or `folder:<path>`, `name` the playlists.txt line's folder name or the path's last part, the target itself when no line or folder has it any more) and the weekly kinds switched off (`weekly_off`: `{kind: retry\|weekly, label}`, "Not found last time" / "Weekly checks"). Nothing listed: everything on. Works without a music folder; a settings.json that can't be read answers the defaults | `sync_scope` | Shape: `SyncScope` (the window's `syncScope` store reads it at start and when a job ends; the command line's `sync scope show`) |
| `set_sync_scope(on, off)` — switches collections (`playlist:<ref>`, `folder:<path>`) and weekly kinds (`kind:retry`, `kind:weekly`) back in (`on`) or out (`off`) of the sync: a settings job (`set_sync_scope`, no library lock for its run, as `set_auto_upgrade`). `off` adds, `on` removes, the order is kept, none twice. A switch states the wanted value, so there is no `expect`: the last write wins. `refused` before a job starts for anything else or an item in both lists (the words name the item). The window sends one job at a time and merges the flips made meanwhile; the engine applies the scope to a run's selection only in the command line's `sync run` (phase 4), the window keeps working it out from the store | `set_sync_scope` | Shape: `SyncScope` (the scope as saved; `sync scope on|off`) |
| `add_liked_music()` — "Add Liked music to Playlists" (a `LIBRARY_METHODS` member): appends `Liked_music = https://music.youtube.com/playlist?list=LM` to the end of playlists.txt through the writer `save_playlists` uses (YouTube Music shares no link for it; a folder `Liked_music` taken by another playlist becomes `Liked_music_2`, …). Fails `setting_off` while the choice is off and `exists` when a Liked music line is listed already (on or off). A Playlists page with an unsaved draft meets it through its "changed elsewhere" answer (`playlists().version` changes) | `add_liked_music` | Shape: `LikedMusicAdded` |
| `setup_account(service, browser, profile?)` — `service` `youtube|soundcloud`, `browser` `safari|chrome|firefox|brave|edge`, `profile` that browser's profile folder (null: the default); checks the login in that profile (only cookie names are read), then saves the browser, the profile and the check (`last_check`). A login without Premium or Go+ is saved too (`saved: true`, its check recorded): SoundCloud's is used for downloads, YouTube's only to read Liked music and never for a download (`Settings.download_accounts`: no cookies, no limit card, no usage row, no `premium_missing`). A later check that finds Premium makes it the download account. A failed check of the saved login itself (same browser and profile) is recorded on it. While a Chrome, Brave or Edge login is read, the job's registry record carries `step:keychain` (macOS may ask about the browser's "Safe Storage"; cleared after the read; the window ignores it) | `setup_account` | Shape: `AccountSaved` |
| `setup_forget_account(service)` — removes the saved browser of that account (forgetting the YouTube login also turns Liked music off: signing in again does not turn it back on) | `setup_forget_account` | Shape: `AccountForgotten` |
| `update_tools()` — the newest yt-dlp (+ the yt-dlp-ejs it pins) from PyPI into the support folder, tested in its own process before use; streamrip only changes with Discjockey releases. `offline` + "Couldn't reach the download server..." when the download server can't be reached (reason `offline`; the command line tells it from a broken download), and `failed` + a plain sentence (never a traceback or an OS error text) when the server answers with an error status ("The download server has a problem right now..."), its answer is not understood, there is no wheel for this Mac, the download was damaged, the disk refuses (the sentence names the reason in plain words: full, not allowed, refused), or the new version failed its test. The tools in use always stay. `busy` while a write job of this support folder runs (this window's, a terminal job found in the registry, or a terminal run holding the library: `library_lock`), and `busy` / `support_lock` while another tools update or rollback of this support folder runs anywhere (the registry says; the same word `tools update` and `tools rollback` give). It takes no library lock itself; it takes the support lock (`.support.lock`) only once the download is in memory, to change `tools/` (as `tool_updates`' docstring says), and answers `busy` / `support_lock` when another process holds that for 2 s. `stopped` when Stop is pressed (the test process ends too) | `update_tools` | Shape: `ToolsChange`: `restart` true when the version the next start uses isn't the one this window runs → ask to reopen, then `quit()`; already the newest: `before == after` (`restart` still true when an earlier update waits for a reopen) |
| `rollback_tools()` — back to the yt-dlp used before the last update (the folder stepped back from is deleted unless this window runs it); `refused` "There is no earlier version to go back to."; `busy` and disk problems as `update_tools` | `rollback_tools` | Shape: `ToolsChange` as `update_tools` |

The shapes are generated: `hub-ui/src/lib/bridge/types.gen.ts`, `discjockey help <command> --json`.

(`setup_check_account` is gone, issue 39 V2.5b: the page re-checks a login with `setup_account`. Its command-line row
answers the `dropped` refusal.)

### Settings

Signing in through the browser (spec settings-setup §5, §7, §13). Only cookie *names* are read, from copies; macOS
never asks for a password while Discjockey looks. A sign-in runs in its own slot beside the write jobs (no library lock:
waiting changes nothing), one at a time; `job_status().sign_in` is its snapshot (`last.SignInPhase` = where it is).
A sync may start while it waits; the check then doesn't run. Every settings write takes the support lock (waited for 2 s, then `busy` / `support_lock`) and, inside it, the library lock for the moment of the save, answered `busy` / `console` instead of waiting: a settings job holds no library lock for its run, a sign-in holds none at all (one writer at a time; lock order support, library, rekordbox.lock). A settings write that changes a value is logged for `history` (the operations log's `settings` group), while that library lock is held and once the file is saved.

| method | kind | result / notes |
|---|---|---|
| `find_logins(service)` — `youtube\|soundcloud` | immediate | The installed browsers, the default one first, and which profiles hold a login. `problem` `no_access` (Safari without Full Disk Access) \| `locked` \| null; `profiles[].id` null = Safari's only profile. Shape: `FindLogins` |
| `account_sign_in(service, browser, profile?)` — refused with `sync_running` during any sync, `busy` while another sign-in waits (within one process), `refused` for a browser that isn't installed | job `account_sign_in` (sign-in slot; in a command line worker it runs on the calling thread, as `refresh` does, and its record carries `step:sign_in` while it waits, `[]` after, and `step:keychain` while a Chromium login is read: `job show`, `job wait`, a `running` answer and `job follow` show them, `--jsonl` does not) | Opens the sign-in page in that browser (that Chrome/Brave/Edge profile in its own window; Firefox and Safari open their default profile), then looks every 3 s: for Chrome/Brave/Edge with a profile only that profile's login counts, otherwise a login in any profile of the browser (the chosen one first). `SignInPhase` `waiting` → `checking`; then like `setup_account` (Shape: `AccountSaved`), `profile` the one whose login was found. Ends `failed` after 10 minutes ("Didn't see a login in 10 minutes. Sign in again.") or at once when macOS refuses the browser's files (the Full Disk Access message); `stopped` by `stop_sign_in()` (in the command line `job stop`: nothing saved); `sync_running` ("… Check again after the sync.") when a sync started while it waited (no check runs); `busy` / `console` when the login was checked but a write job or a terminal run held the lock at the save (nothing saved) |
| `stop_sign_in()` | immediate | `{stopped}` — Cancel on a waiting sign-in; `stop()` never ends it, and it never ends a sync |
| `open_privacy_settings(print_only=false)` | immediate | `Opened` — System Settings at Full Disk Access (`target`: its `x-apple.systempreferences:` address) |
| `qobuz_check_login()` — refused with `sync_running` during any sync | job `qobuz_check_login` | `{}`: logs in with the saved login and searches once; stores `qobuz_last_check`: `login_failed` only when Qobuz refuses the login, `search_failed` when logged in but the search finds nothing (then `failed` + message). Offline, a Qobuz error or a failed search store nothing (the last check stays) and end `failed` with a plain message. `refused` / `not_set_up` when no Qobuz login was ever saved (nothing recorded); a rejected login is `failed` with the reason `qobuz_login_failed`, Qobuz out of reach `failed` with `offline` |
| `spotify_sign_out()` | job `spotify_sign_out` | `{}`: forgets the Spotify login; the Client ID stays |

`setup_account(service, browser, profile?)` saves the profile and the check (`last_check`) with the login; its result
carries `profile`. A failed check of the saved login (same browser and profile) is recorded on it, so Settings shows
"not signed in" instead of a stale ✓.

`downloads_view()` (immediate; answers `{downloads, spotify}`) — the source ladder and the account panels of Settings and Setup
(spec settings-setup §4, §6.4): each download source's state and the library counted by rung. A login without Premium
(YouTube) is used only to read Liked music, never for a download. Without a music folder the library counts are zero. `spotify` (`DownloadsViewSpotify`: `state`, `user`, `text`) is Spotify's state, which is no rung
of the ladder (`views.spotify_view`: `connected`, else `left_out` when skipped and no switched-on playlist line is Spotify's, else
`not_connected` when a Client ID is saved, else `not_set_up`); `login list` prints it, and the window ignores it (Settings'
own row says the same through `setup_status().rows`). `DownloadsViewSpotify` also says the state's `tone` and `card_tone`
(the mark and the panel's frame), `title_text` (the panel's headline) and `row_text` (Settings' row).
Shape: `DownloadsViewAnswer` (generated: `hub-ui/src/lib/bridge/types.gen.ts`, `discjockey help <command> --json`).


### The music folder

Where the library lives (spec public-release §4). The hub opens without one: Setup's first step chooses it, and
`setup_status().music` says where things stand. These four methods work without a bound folder.

| method | kind | result / notes |
|---|---|---|
| `pick_folder(start?)` | immediate | `{path, path_text}`: the Mac's folder dialog, opened at `start`, else `~/Music` (the nearest folder that exists). `path_text` is the path as a page says it (`~` for the home folder), so the chosen folder is not shown whole before its check answers; `MusicStatus.suggested_text` says the suggested folder the same way. `path` and `path_text` are null when the user cancelled. `refused` when no window dialog exists |
| `check_music_folder(path)` | immediate | Changes nothing. `path` is the resolved folder. `usable` false: `problem` names why and `message` says it in plain words (always given then). `kind` is set for usable folders (`other_files`: the page asks before using it). `line_text` and `line_tone` (`good` / `warn` / `problem`) are the one line under the checked folder (`views.folder_line`: what a usable folder holds, `words.FOLDER_CHECK_LINES`, or `message` for one that cannot be used); `setup music --dry-run` prints it as the page's headline. `path_text` is `path` as the page says it (`~` for the home folder); `needs_yes` and `confirm` are the question the page asks before `set_music_folder` (a folder with other files, or another folder while this window has one open: it closes; one question for both, led by the other-files sentence; null for a refused folder), made by `views.music_confirm`; a command line process has no window folder open, so there only the other-files question is left. `views.closes_window(path, open_path)` is the one rule for "this set closes the window": the question asks it, and `set_music_folder`'s `restart` answers it (for any caller). `MusicStatus` (in `setup_status`, `retry_music_folder`, `set_music_folder`) has `ready` (`state` is `ok`) and `path_text`. Shape: `FolderCheck` |
| `set_music_folder(path)` | immediate | Uses the folder (made when new). Without a bound library (none chosen, or the chosen one missing) it is bound at once, `restart` false. A bound library is never swapped while the window is open: the choice is saved and `restart` is true, then the page calls `quit()`; `music` then names the folder just saved (the open window keeps its library until reopened). The folder already in use again changes nothing (`restart` false). On the command line `restart` is the window's word: true only when a window shows another library (with the `reopen_window` step), false otherwise, as the next command uses the new folder. Refused: `refused` with the check's message, `busy` while a change runs, `console` while a terminal run holds the library. Shape: `MusicFolderSet` |
| `retry_music_folder()` | immediate | The missing-folder screen's Try again; binds the library when the folder is back; `music.state` becomes `not_chosen` when `config.json` no longer names a folder. With a library bound already (see "bound but missing" below) there is nothing to bind: it answers the status, `ok` once the folder is back. Shape: `MusicFolderAnswer` |

While no music folder is bound, every method in `LIBRARY_METHODS` answers `no_library` before anything runs, with
"Choose your music folder first. It is the first step of Setup." (not chosen) or "Your music folder isn't there any
more. Connect the drive it is on, or choose the folder again. It was at {path}." (missing). `LIBRARY_METHODS` (api.py, `contract.ts`;
a test compares them): `dashboard`, `sidebar`, `sync_preview`, `refresh`, `library`, `track`, `todo`, `playlists`,
`limits`, `limits_what_if`, `save_limits`, `mark_warnings_seen`, `runs`, `run`, `spectrum`,
`search_candidates`, `preview`, `add_playlist`, `preview_playlist_change`, `start_sync`, `save_playlists`, `hide`,
`never_download`, `add_bought_file`, `use_candidate`, `use_link`, `reject_current`, `rekordbox_checked`, `upgrade`, `upgrade_all`,
`undo_upgrade`, `batch_resume`, `batch_undo`, `rescan_library`, `show_in_finder`, `reveal`, `open_report`, `tidy_preview`, `move_batches`, `undo_preview`, `tidy_up`,
`undo_moves`, `watched_folders`, `edit_favourites`, `set_crate_shown`, `check_import_folder`, `removal_preview`, `add_watched_folder`,
`remove_watched_folder`, `start_import`, `answer_same_song`, `keep_duplicates`, `keep_file`, `add_liked_music`,
`missing_files_preview`, `missing_files`, `move_to_trash_preview`, `move_to_trash`, `upgrade_preview`, `undo_upgrade_preview`,
`sync_outlook`. Everything else works without a music folder, `open_licenses` included (Setup and Settings before one
is chosen); `downloads_view()` then counts zero tracks.

**Bound but missing.** A folder that vanishes while the hub runs (an unplugged drive) behaves as an unbound one: every
`LIBRARY_METHODS` method answers `no_library` with "Your music folder isn't there any more. Connect the drive it is on,
or choose the folder again. Nothing was changed." (`library.MUSIC_GONE`; its first sentence heads the problem card), and `setup_status().music` is `{state: "missing", path}`
with the bound folder's path. It is never shown as an empty library. The bridge client calls the hub store's
`refreshOnNoLibrary` on any `no_library` answer, so the shell reads `setup_status` again and shows the missing screen
whichever page asked. Nothing is rebound while the window lives: `retry_music_folder` answers `ok` when the folder is
back, and "Choose another…" saves the other folder and returns `restart: true` (the page calls `quit()`).

### Watched folders and the import (read: `LIBRARY_METHODS`; writes are jobs, except the brief saves)

The user's own music (spec library-and-sources §10; plan library stage 4): folders Discjockey indexes where they are.
Every word below is the engine's (`folders.py`, `importer.py`, `jobs.py`, `views.py`) and is shown as given. The shapes are generated: `hub-ui/src/lib/bridge/types.gen.ts`, `discjockey help <command> --json`.

| method | kind | result / notes |
|---|---|---|
| `watched_folders()` | read | The Library first (always `online`, or `scanning` while an import looks for files; `name` "Library"; its `waiting` and `unreadable` count like an import folder's: files that came into Library/ before an import finished them), then the import folders by id. `offline`: the folder's drive is not connected (path under `/Volumes/<drive>`, that mount absent). `missing`: any other folder that is not a folder now (moved, renamed or deleted; the page says "Folder not found: moved, renamed or deleted? Put it back or remove it here." and the row keeps its ×). Both: checked live, rows kept, nothing downloads. `files` is the sidebar's number for the same folder (`views.listed_counts`: one definition for both; the Library row counts `Library/...`; a file the import has not read yet or could not read is no track yet and is in `waiting` or `unreadable` instead). `crates` are the user's switches applied (`Crate` as in `sidebar()`); the Library row has none. Top level: `unreadable` lists the files it couldn't read (in the Library and every import folder), each with the id of its folder and the reason in words; `stopped` is true after the user stopped an import, in any window or process (library.db `import_state.stopped_at`, schema 13: it outlives the window; the page offers Continue import). The live phase and counts come from the `ImportProgress` event, not from here. The words and marks are the engine's: each row's `state_text` ("Always watched", "Online", "Offline: connect the drive", "Importing · 1,500 waiting"; a row never carries the import's run numbers), `tone` (`good`, `warn` offline or not found, null while an import works on it: the window draws its spinner), `files_text` ("1 file", "1,240 files"), `label_text` (the name, with its short path when another folder has the same name, case apart), `path_text` (the path with the home folder as `~`) `too_many_text` (with `too_many`: "312 folders with music, too many for the sidebar: switch on the ones you want there.", else null) and `crate_switches` (an import folder with a crate: Settings opens its switches); each unreadable file's `name` and `where_text` (its folder inside the watched one, that folder's name at its top or outside it, its own short path when the watched folder is not known); and the list's `watching` (an import folder is watched: Setup's Your existing music), `unreadable_text` ("Couldn't read (3)", null for none) and `row`, Settings' `folders` row as a `SettingsRowLine` (a folder away says "{label} is offline" / "{label} isn't found" with `warn`, none watched "Library only" with `none`, else `good` "2 folders · 1,240 files"; while an import runs the window says the live `ImportProgress.text` instead). Shape: `WatchedFolders` |
| `import_status()` | read | The import card as data (`ImportStatus`; the command line's `import status`). `state`: `running` while an import job runs, in this process or another (a Terminal `import run`): its `job_id` (`stop` with it ends it, the window's own too) and `stopping` (a stop was asked, the current step still runs), its `phase`, `state_text` the phase's line ("Reading tags · 340 of 1,500"; "Looking for music files" until the first progress) and `share` the bar's fill; else `stopped` when the user stopped one and files wait (`state_text` "Import stopped with 12 files to go. It carries on where it stopped."); else `done` / `failed`, this process's own last import job that was not stopped, however many jobs of other kinds ran since (`Jobs.last_ended`) (its message, else "Imported 1,240 files."; a failure needs a message; `tone` `good` / `problem`, else `default`; `mark_tone` the card's mark: `good` / `problem`, else `warn`) — a command-line process has none; else `idle` (`state_text`, `phase` and `share` null). `waiting`: the files an import would work through now (the same number as `watched_folders().waiting`, read on its own: two light counts from library.db, not the folders' answer); `can_continue`: Continue import is offered, files wait and no import runs (also when no stop was asked: a drive came back). Shape: `ImportStatus` |
| `check_import_folder(path)` | read | Changes nothing. `usable` false: `problem` says why and `message` says it: "This is inside your music folder, which Discjockey watches already." · "This folder holds your music folder. Choose a folder inside it instead." · "This is inside {name}, which Discjockey watches already." · "Discjockey watches this folder already." · "That folder isn't there. If it is on a drive, connect the drive first." · "macOS doesn't let Discjockey read that folder." (and the music folder check's words for the first four). Usable: `kind` `import`; `merges` the folders inside it that it would take over (their files and links are kept). Shape: `ImportFolderCheck` |
| `removal_preview(folder_id)` | read | The folder's file count, and the playlist songs whose only file is there (they download again at the next sync), with `confirm`, the question the window asks (title "Remove {name}?", the body saying what goes and what stays, led by "This is the folder at {~ path}. " when another watched folder has the name, button "Remove folder", tone `danger`). `refused` for the Library or a number that is no watched folder ("That folder isn't one of the watched folders."). Shape: `RemovalPreview` |
| `add_watched_folder(path)` | write → job `import` | Checks the folder as above (`refused` with its message when it can't be watched), watches it, then imports in the same job. `JobFinished.result`: `ImportResult` (below) |
| `start_import()` | write → job `import` | "Continue import": the import again where it stopped. Clears `import_state.stopped_at`, which lets the import start by itself again (a Stop holds that for every window and process; a start that fails puts the stop back) |
| `remove_watched_folder(folder_id)` | write → job `folders` | The result is `RemovedFolder`: the `name`, `files` and `redownload` that `removal_preview` said (`name` is for the command line's words). The files stay where they are; own songs left with no file go; playlist songs left with no file download again. The preview is planned again at once. `refused` for the Library or an unknown number |
| `answer_same_song(song_key, own_key, same)` | write → job `answer` | "Is this the same song?" answered (`same`: bool): the preview is planned again (Yes: the next plan links the file to the playlist song; No: the song downloads at the next sync, and is never asked again). `result` is `Empty`. `changed` when `song_key` isn't a playlist song any more, or when the question isn't open now (answered since, or its own file gone from the records: `views.question_open`), before the job (the command line's check) and in it (under the lock, so a question is never answered twice); `JobFinished.message` says the answer ("Linked: …" / "Kept apart: …"; the window shows its own toast) |
| `keep_duplicates(group_id, paths)` | write → job `answer` | "Keep both" / "Keep all": the group isn't asked again; it applies to every file of the group (a group can hold more than two). `paths`: the group's files' `path`s as the card showed them (list of strings, any order); `changed` when they are not the group's files now (a file id can be given out again to another file). `result` is `Empty`. `JobFinished.message`: "Kept every file. This group isn't asked about again." (the window shows its own toast) |
| `keep_file(group_id, file_id, paths)` | write → job `supersede` | "Keep this file" of a duplicate group (the panel's "Keep the …"): every other file of the group goes to Superseded/ in one job (`folders.keep_file`: one move after the other, each checked against the group as it is then); nothing is deleted. `file_id` is the file that stays. `paths`: as for `keep_duplicates`; `file_id` not in the group, or a group that isn't as the page showed it (a file gone, offline or a different group), is `changed` before anything moves. `result` is `KeepFileResult`: `results` one report line per moved file in the order they moved (`section` `replaced`, `path` where the file went, relative to the music folder, `track_id` the song it was linked to), `recovered` `[]`, `kept_track` the song the kept file belongs to afterwards (a playlist song takes it over from an own song when its own file moved; null when linked to no song). `JobFinished.message`: "Moved to {path}." for one file, "Moved {n} files to Superseded/." for more. A move that is refused stops the job (`failed`, "Nothing was moved: …"): the files moved before stay moved, listed in the failed job's `result` (`kept_track` null) |
| `edit_favourites(op, keys, to?)` | brief save | `FavouritesEdited` `{op, favourites, changed, unchanged, place, total}`: edits the stored list of Favourites, keys `playlist:<ref>` / `folder:<path>` in the user's order (the command line's `library favourites add\|remove\|move`, and every Favourites change of the window). Not a job and no engine lock: it works during a sync, an import and a terminal run (see "Calling"). `add` appends the keys not stored yet (a stored one, also one whose place is gone right now, is `unchanged`; any other key that is no place the sidebar lists is `bad_args` / `unknown_id` and nothing is saved); with `to` (one key) it puts that key at the place instead, stored already or not; `remove` takes keys out (a gone one too); `move` puts one stored key at `to` (a key that isn't stored is `bad_args` / `unknown_id`). `to` counts among the favourites the Library lists (stored and there right now) from 1, past the end being the last; the gone keys keep their places. A list that comes out as it was is not written. `bad_args` / `usage` for an unknown `op`, a `to` with `remove`, more than one key or a `to` below 1 where a place is meant; `refused` for a gone key asked to a place, and for anything but a list of such keys. A stored key whose playlist or folder is gone right now (`sidebar()` leaves it out; a playlist taken out of playlists.txt for a while, a folder on an unplugged drive) stays stored until `remove` names it; a renamed playlist keeps its favourite (the key is its ref). `busy` ("Discjockey couldn't save that just now. Try again in a moment.") when a running job's write holds `library.db` past the 1.5 s wait, nothing changed; `refused` with "Discjockey has no records of your library yet, so it can't save that. Quit and open Discjockey again." while there is no `library.db` |
| `set_crate_shown(path, shown)` | brief save | `{path, shown}`: shows (`true`) or hides (`false`) the crate at snapshot path `path` in the sidebar, or goes back to the default (`null`: shown, hidden under a folder with more than 25 crates). Settings' switch. Not a job either; `busy` and the refusal without `library.db` as `edit_favourites` (`refused` for an empty path or a `shown` that is neither bool nor null, and for a path that is no crate of a watched folder right now: `BAD_CRATE`). `shown` is the state asked for; the engine stores a switch only where it differs from the folder's default (shown, or hidden under a folder with more than 25 crates), and `null` or the default state removes it, so what the window sends and what a command sends end the same |
| `setup_skip_import()` | brief save | Sets `import_skipped` in settings.json (Setup's "Your existing music" step counts as done). Not a job; `busy` while a job writes, `console` while a terminal run does. Answers `Empty` |

**Jobs.** `import` runs the import: `ImportProgress` events (phase `scan` · `facts` · `tags` · `sound` · `link`, `done` of `total`
files of that phase, `unreadable` so far), then ends. `JobFinished.result` is `ImportResult` (`link_note` is null or the
words of a link that didn't happen: "Your playlists couldn't be read, so the imported files are linked to them at the next
sync."). `JobFinished.message`
is the end line: "Imported {files} files." (the thousands counted as "1,240"; singular: "Imported 1 file."). `stop()` ends an import between two files:
`JobFinished` with problem `stopped`, `result` the import as far as it went (`stopped` true) and `message` "Import
stopped with {left} files to go. It carries on where it stopped." ("1 file" when 1). What was done is written; the
rest waits. The import starts by itself after Add folder (the same job) and when the window opens with files waiting
(after the first read's scan, once, when nothing else writes); after a Stop (kept in library.db) only with `start_import`; the window's one automatic start per session stays a flag of the window. While it runs
every other write answers `busy` (and `lock_briefly` saves such as `setup_skip_import`) with: "Discjockey is importing
your music. Stop the import in Settings → Watched folders to do this now; it carries on later where it stopped."
`folders`, `answer` and `supersede` are ordinary short write jobs (`busy` / `console` as every write); each ends with
the preview planned again from the last read.

**To-do items of the import.** `todo()` items of the groups `same_song` ("Is this the same song?", "a file of yours
might be a playlist song") and `duplicate` ("Duplicates", "the same song more than once") are TodoItems plus `pair`:
- `same_song`: `track_id` is the playlist song's key (its track token while it isn't stored yet); the item is that
  song, which waits for the answer (not listed as Not found meanwhile). `pair = {id, song_key, own_key, why, delta_s,
  track: {artist, title, duration_s, folder, link}, file: FileSide}`; `why` `artist` · `no_artist` · `length` ·
  `no_length`, `id` the question's id as the command line takes it, `same:<song_key>~<own_key>` (the window ignores
  it), `delta_s` the file's length minus the song's in whole seconds (null with `no_length`). `detail` is the
  why in words: "Same title, different artist" · "Same title, no artist in your file" · "Same artist and title, {s} s
  longer" / "{s} s shorter" · "Same artist and title, the length couldn't be read".
- `duplicate`: `track_id` is the `group_id`. `pair = {group_id, why: same_audio\|same_song, files: DuplicateFile[],
  recommended, recommended_why, keep_all_text, keep_all_hint_text}`, files by file id; a group can hold more than two files, and "Keep both"
  (`keep_duplicates`) applies to all of them. `recommended`: the file id the panel picks to keep (`views.recommend`:
  the better sound, lossless before lossy then the higher cutoff, then AIFF before any other format; being in a
  playlist or in `Library/` breaks no tie), null when there is no clear winner; `recommended_why` its line
  ("Recommended: best quality" / "Recommended: AIFF keeps tags"), null with it. A `DuplicateFile` is a `FileSide` plus
  `recommended` (true for exactly the file `pair.recommended` names) and `keep_text`, the button that keeps it, which
  names the first thing that tells the file from every other one: its format ("Keep the AIFF"), its quality ("Keep the
  lossless file"), a folder of at most 16 characters ("Keep the one in Old"), else "Keep this file".
  `keep_all_text` ("Keep both" / "Keep all") and `keep_all_hint_text` word the row that keeps every file. The text page
  of `duplicate list` leaves these button words out (`--verbose` and `--json` keep them). Keeping one file of a group is
  one `keep_file` job. `detail`:
  "The same audio in {n} files" · "{n} files of the same song". A group found both by the plan and by the records
  shows once, as `same_audio`. Groups with a file offline now, held or gone are left out: "offline now" is the same live away set as the panels' (a group on a just-ejected drive or a renamed folder is neither listed nor counted in `chips`, the filter or the sidebar, even before a scan).
- `FileSide = {file_id, id, song_key, path, name, folder_text, format_text, artist, title, duration_s, quality,
  quality_label, online, audio_url, in_playlist}`: `id` is the file's id as the command line takes it, `file:<file_id>` (the window's player queues the file under it); `path` is absolute for an import folder's file; `name` is the file's name, `folder_text` the
  last folder of its path (empty at a root) and `format_text` its format as the extension says it ("AIFF", "MP3"; empty
  without one); `audio_url` is a media address
  like any other; a file outside the music folder (an import folder's) plays through `file/<file_id>`, which the
  media server serves only for a known file row that is online in a watched folder and whose real path, links
  resolved, stays inside that folder's root. It is null for a file that is offline, gone, or leads out of its folder.

## Events

The window must define `window.dj = { onEvent(event) {...} }`; the hub calls it with one object per event. Every
event has `type` (class name) plus the fields below. Exact JSON schema: `tests/fixtures/hub_events.schema.json`
(regenerated by `scripts/record_hub_events.py`; `test_the_schema_is_up_to_date` fails on any rename). Recorded
streams to replay: `tests/fixtures/hub_events_sync.jsonl` (refresh + full sync: move, Qobuz lossless, not found,
YouTube Music lossy, network error, weekly check parking an upgrade), `hub_events_stopped.jsonl` (Stop during
the third action) and `hub_events_upgrading.jsonl` (one song, then an Auto-upgrade of three: made from a list of
events, not from a run; no waits, no download progress).

A run has the same facts in both reducers of it, the registry's `ProgressReducer` and the window's run store:
`tests/fixtures/run_facts.json` holds them for the three streams of a sync, made by the record script from the former and
read by the tests of both. For each stream: `first_line` (the sync's `JobStarted`, lines count from 1), `last_line` (the
line before `RunFinished`) and `changes`, one entry for each line that changes a fact, with `line` and every fact as it
stands after it; before the first entry all are null. The facts, by `progress`'s names: `done` and `total` (songs of the
run; of the batch in the Auto-upgrade at its end), `item` (the song in work), `step_text`, `from_text`, `position_text`,
`left_text` and `message`. While the playlists are read `done`, `total` and `item` are null: there `progress` counts
playlists, and the run has no song yet.

Events are dataclasses (`discjockey/events.py`; the hub's own in `discjockey/hub/jobs.py`), not shapes:
`tests/fixtures/hub_events.schema.json` pins them on both sides, and `hub-ui/src/lib/bridge/events.ts` (type and
`EVENT_FIELDS`) follows it.

An event that says something in words fills it itself from its own fields, through `words` (`ActionStarted.name`,
`Checked.text`, `JobFinished.said`, and `ActionFinished.badge` through `views.result_badge`): the emitter never passes
it, no event goes out without it, and the window prints it as it is. A log written before such a field lacks it, so the
schema does not require it and events.ts types it optional. Four fields an event cannot know from itself, so its
emitter passes them: `Progress.left_text` (a download's rate is measured where its bytes arrive, `events.Tracker`, and one
event holds only one amount), `ActionStarted.downloads_left`, `ActionFinished.share` and `ActionFinished.counts` (the run
counts its songs and results, `execute.Executor`).

| type | fields |
|---|---|
| `JobStarted` | `job_id` str (`job:<8 hex>`), `kind` str, `track_id` str\|null, `batch_kind` `"upgrade"\|"convert"\|"mixed"`\|null (an AIFF batch job's kind as the snapshot's; null for any other job) |
| `JobFinished` | `job_id`, `kind`, `ok` bool, `problem` kind\|null, `message` str, `result` object\|null, `service` `spotify\|qobuz\|soundcloud\|youtube_music`\|null (the playlist service a failed job's problem is about — a sync or read that stops at a missing login, a rejected login, an unreadable playlist, a service not answering; null for everything else and for success), `said` `ProblemWords`\|null (the problem as a page says it, see Problem kinds; null when `ok`; an `events.jsonl` written before it lacks it) |
| `ConsoleBusy` | `running` bool, `job`, `kind`, `line`, `text`, `sentence_text`, `where` (each a string or null: another process's job holds the library lock or has ended → banner, read-only). `job`, `kind` (a job kind, as `state.json`'s) and `line` (its progress line, `words.job_line`: the playlist being read, "Reading your playlists · 2 of 7 · Powertrance", which song a sync has in work, "4 of 60 · Artist – Title", else how many are done of how many, "12 of 80") come from the registry; `text` is what the banner says (`words.holder_text`: "<job> running in the Terminal · <line>", "... in another window" for a window's job, without " · <line>" while no line is known) and `sentence_text` the same as a sentence (`words.sentence`: a full stop unless it ends in one or in "…"); `where` is "In the Terminal" or "In another window" (`words.holder_where`), the Sync page's live view says it of a followed sync; all null when `running` is false, and for a holder with no registry entry (an older Discjockey or the legacy console: the lock probe) only `text` and `sentence_text` are set, the sentence "A Discjockey command is running in the Terminal". Sent when `running`, `job`, `kind` or `line` changes (the words follow from them), so a changed `line` is a new event; the registry is looked at once a second, the first look sends only when something runs. A foreign job's end, any kind, is a `JobFinished` of the same shape the window sends for its own (rebuilt from the job's `result.json`; `worker_lost` words when it left none), so the pages re-read; a foreign `refresh` ending while the window's own refresh runs sends none. The banner shows `sentence_text`, then "You can look around; changes wait until it's finished." |
| `BlocksChanged` | `blocks` (`Blocks`, as `job_status().blocks`): what the running jobs keep from starting has another answer than before. Sent only then, never for a holder's progress line. At a job's start after its `JobStarted`, at its end before its `JobFinished` (the window's own jobs and another process's alike); beside another process's job, before the `ConsoleBusy` of the same look. It is the window's alone, as `ConsoleBusy`: in no job's `events.jsonl`, in no `job follow`, in no recorded stream |
| `FileDropped` | `name` str, `path` str\|null (the full path the window gave, also for a file that can't be read; null when it gave none), `readable` bool, `message` str ("" when readable; else why not: "macOS didn't let Discjockey read this file…", or "…Drag it from a Finder window." when there is no path). The engine remembers no drop and no selection: the window knows which to-do item a drop belongs to and passes the `path` back in `add_bought_file` |
| `SignInPhase` | `service` (`youtube\|soundcloud`), `phase` `waiting\|checking`, `browser`, `browser_name`, `text` (what the panel says meanwhile), `hint_text` (its quieter line while it waits: where to sign in and how long Discjockey watches; null while it checks), `offer` (a `LoginOffer`: the `none` offer for the browser, what the panel offers if the sign-in ends without a login) — a sign-in through the browser (Settings, Setup) |
| `AppUpdate` | `state`, `current`, `latest`, `url`, `about_text`, `link_text` as `app_update()` — sent when the update check's answer changes (at start, then at most daily) |
| `DrivesChanged` | `away` int (how many watched folders are away now) — sent once when the set of import folders that are away (and why: `unmounted` or `missing`, `scanner.away_reason`) differs from the last look: a drive plugged in or ejected, a watched folder renamed or put back while the window is open. The hub's drives watch looks every 2 s, read only (no scan, no write); its first look is the baseline and sends nothing, and a look that can't read `library.db` sends nothing and keeps the last answer. The page re-reads what shows a file's or a watched folder's state (`library()` and the open `track()`, `todo()` and its panel, `watched_folders()`, `sidebar()`), not every page. A new event rather than `JobFinished` (no job ran) or `ConsoleBusy` (it means the window goes read-only) |
| `RunStarted` | `total` int, `actions` [{`kind`, `track_id`, `title`, `artist`, `image_url` str\|null}] — every action of the run in the order the run does them ("Up next", time left; `image_url`: Spotify's cover for the rows) |
| `ActionStarted` | `index` (1-based), `total`, `action` {kind, track_id, folder, track {id, title, artists[], album, image_url, duration_ms, isrc, service, link\|null, streamable, account_only}, order [int,int], src, dest_dir, aliases[], reason, qobuz_id\|null, upload SourceTrack\|null} (`track.service` `spotify\|qobuz\|soundcloud\|youtube_music`: the service the track was read from; `id` is that service's own id, and `link` its page; `track.account_only`: only the SoundCloud Go+ account plays the whole track; `upload`: the playlist's own SoundCloud or YouTube Music upload of the song, tried after Qobuz and before the search (null: none), a `SourceTrack` with the same fields as `track`); `name` ("Artist, Artist – Title": all its artists, the house dash), `steps` (the names of the steps it goes through, in order: `Search`, `Download`, `Check`, `Convert`, `Analyse`, `Compare` for an upgrade; empty for a bought file), `text` (what it is doing until its first step: "Searching", for a bought file "Adding the bought file"), `after_text` ("after that 3 more", "last one"), `position_text` (which song of the run it is, "4 of 6": what every place that says where the run stands reads), `share` number\|null (0..1 of the run behind when this song starts, for the bar and the ring: the finished songs alone), `downloads_left` int (how many downloads still run today, this song's included: its `acquire` and `upgrade` actions from this one on, as far as today's limits — the plan's rule, `views.gate`; nothing once Qobuz is paused — and `--limit` allow; 0 in a log from before it), `left_text` str\|null (how long those take, "~25 min left", in the plan's five-minute steps: the first song says the time the plan said before the start; null when none is left). It changes at each `ActionStarted`, nowhere else. `RunStarted.actions[index - 1]` is this song. A job's `progress` takes `item` (`name`), `done` (`index - 1`: the finished songs), `position_text` and `left_text` (both null before the first song, from the first `BatchProgress` on and after `RunFinished`), and `progress.line`, which says the song in work: "4 of 6 · Artist – Title" until the next one starts, after `RunFinished` "6 of 6" |
| `StepChanged` | `track_id`, `step`: `search|download|check|convert|analyse|compare`; `text` (what the step does, without the "…": "Searching", "Downloading", "Checking", "Converting", "Analysing", "Comparing"), `number` (its place among the song's `ActionStarted.steps`, from 1). `progress.step_text` is the newest of `ActionStarted.text` and `StepChanged.text`, null when no song is in work (`job show` prints it for `step`) |
| `Progress` | `track_id`, `step`, `done` number, `total` number\|null (the size; unknown when null or 0), `unit` `bytes` (download) \| `seconds` (conversion), `text` (how much of how much: "3.2 of 41.0 MB", "3.2 MB" while the size is unknown, "0:05 of 3:12" for a conversion; never more done than the size), `share` number\|null (0..1 for the bar and the percentage, null while the size is unknown), `left_text` str\|null ("12 s left" of a download, from the rate `events.Tracker` smooths, 0.3 for the newest sample; null for a conversion, without a size, before two samples, while nothing arrives and at the end). At most four a second (the last one of a step always), and the logs keep two |
| `Waiting` | `kind` `search|between|break|fallback`, `label`, `remaining` s, `total` s, `service` (`qobuz`, `youtube`, `soundcloud`; empty for free sources) — pause card only for `between`/`break` |
| `SourceChosen` | `track_id`, `source`, `query_kind` `exact|isrc|name|fallback|chosen|upload` (`exact`: the Qobuz id the playlist track carries, "exact Qobuz track"; `upload`: the playlist's own upload, "the playlist's own upload" (W20), whether its free download, the account's stream or the free stream is the one tried), `title`, `duration_s`\|null, `source_name` (the source by name: "Qobuz", "YouTube Music", "SoundCloud", "YouTube"), `from_text` (the name with how it was found, "SoundCloud · the playlist's own upload", "Qobuz · found by ISRC"; the name alone without a how). `progress.from_text` is the newest one's of the song in work, null from its `ActionStarted` until its source is chosen (`job show` prints it as "From") — sent before the protection pause (`Waiting` `between`/`break`) that precedes a Qobuz download, so the pause card can name the next source |
| `Checked` | `track_id`, `file_duration_s`, `track_duration_s` (the playlist track's length, whichever service; was `spotify_duration_s`), `codec`, `ok`, `text`\|null (the check as a line, `ok` its colour: "Length matches (3:12 = playlist 3:12)", "Length differs (3:12, playlist 3:20)"; null when one of the two lengths is not known, 0) |
| `AccountUsage` | `service`, `used`, `allowance`, `text` (under the account's name: "Qobuz 42 of 80 today", "YouTube Premium 3 of 30 today") — after each download that counts toward a service's daily limit, and Qobuz's once at the start of a sync that has Qobuz set up (as `limits()` counts it: not "I don't have Qobuz"), before `RunStarted`, also when nothing is to be downloaded. A download job of one song sends only the former |
| `ActionFinished` | `action` (as above), `result` Result, `steps` (as at its `ActionStarted`: the finished song's bar stands when the next song has begun), `badge` `ResultBadge` (the finished song's badge, the words beside it and which file's picture is its own, as `run()`'s rows carry it; a field of the event, not of `result`, so no report stores it), `share` number\|null (0..1 of the run behind with this song, 1 after the last; a stop leaves the share where it was), `counts` `ResultCounts {all, lossless, lossy, problems}` (how many of the run's results so far fall under each `badge.chip`, this one included, so that the newest event says them all, also to a window opened mid-run and a followed run; only the run's own actions send this event, not the Auto-upgrade at its end. `run()`'s `counts` (`RunCounts`) counts the filed report, by song, so the two can differ) — `chip` `"problems"` = sections missing/errors/conflicts/ambiguous; `error_kind: network` → "NO INTERNET" |
| `RunFinished` | `exit_code` (0, 1, 130), `report_path` (.md), `kind` (the report's, `sync` \| `auto_upgrade_only`), `crashed` bool (the report holds a crash note), `title_text` (how the run ended, as `run(run_id)`'s `end.title_text`: "Sync finished", "Sync stopped"; a job's `progress.message` from here on, while `progress.line` counts the songs) (a log written before them lacks all three) — then `run(run_id)` with the report's stem for the end screen; also sent for a crashed sync (1, its crash note), before its `JobFinished` |
| `Message` | `level` `info|warning|debug`, `text` (hide debug) |
| `ReadingPlaylist` | `index`, `total`, `folder`, `text` ("Reading your playlists · 2 of 7 · Powertrance") — before each playlist is read (a refresh, or a sync's start) |
| `MovesProgress` | `batch_id`, `done`, `total`, `job_done`, `job_total`, `outcome` — after each move of a move batch, during `tidy`, `undo_moves` and a moving `save_playlists` (a folder rename counts as one move). `done`/`total` are the batch's; `job_done`/`job_total` the whole job's: a save runs one batch per folder rename, then one for the files, and its `job_total` is the moves asked (renames plus files) from the first event on, never less than the batches' own, so it does not shrink; a one-batch job says the batch's numbers. The registry reduces them, so `job show` says the job's. The numbers count the moves the page listed, so a batch ends at its total: a tidy-up's or save's moves skipped at planning (`changed`, a refused folder rename) are counted and send their event; an undo lists only the rows that go back, so its moves skipped at planning are not counted. The `tidy` entry points (`tidy_up`, `rename_folder`, `undo`, `after_save`) make the numbers the job's themselves (`tidy.counted`); a finished batch is folded into the sums, not kept by `batch_id` (a dropped batch's id is given to the next one). `outcome` (`moved` / `skipped` / `failed`) says what happened to the move just handled, the `job_done`th of the job: `moved` it was made, `failed` the disk refused it (skip reason `failed`), `skipped` any other skip reason, whether at its turn or already at planning. The registry's reduce keeps only the numbers; the window marks each listed move by its outcome |
| `BatchProgress` | `batch_id`, `done`, `total`, `track_id`, `name` ("Artist – Title" with the house dash), `lead`, `count`, `share` number\|null (0..1 of `done` over `total` for the bar, null for an empty batch) — `lead` / `count`: what is going on and how far it is, in the batch's own word, printed as they are and never empty (`words.batch_progress`, from the actions of the whole batch, so a resumed one keeps its words): `lead` / "{done} of {total} …" — Same track "Upgrading" / "upgraded", placements of missing songs "Putting in better versions" / "put in", Convert "Making AIFF" / "made AIFF", clean names "Giving clean names" / "given clean names", New track "Adding as new tracks" / "added as new", Discard "Discarding" / "discarded", `batch_undo` "Undoing" / "undone", Move to Trash "Moving to the Trash" / "moved", Convert with clean names "Making AIFF" / "done", any other mix "Upgrading" / "done" — before each song and after the last (`track_id`/`name` null then), during `upgrade_batch`, `aiff_batch`, `batch_resume`, `batch_undo`, a `sync` (its Auto-upgrade phase, stage C: one batch, `batch_id` its real id) and, with `batch_id` 0 (no batch record), `upgrade_add_new` / `upgrade_discard` lists and `trash`. `done` counts tracks handled, earlier runs of a resumed batch included |
| `ImportProgress` | `phase` `scan|facts|tags|sound|link`, `done`, `total` (0 of 0 for scan and link), `unreadable` (files this import couldn't read so far), `text` (the phase's line, `words.import_phase`: "Reading tags · 340 of 1,500"), `share` (the bar's fill 0..1, null for scan, link or a zero total; `words.import_share`) — during an import (importer.run_import), at each phase's start and end and at most every 25 files or 0.5 s between |

Pause card: the pause runs inside the next action after its `ActionStarted` and search, so "next up" is the current
action and "after that N more" is its `after_text`. Progress and Waiting may be coalesced when the page lags (only the
latest is sent). The pause card's source is the latest `SourceChosen` of the current action.


## Upgrades and batches (issue 33 stage B)

- **Problem kind `rekordbox_open`**: a batch or an undo needs rekordbox closed ("rekordbox is open. Quit rekordbox, then try again. Discjockey changes your rekordbox tracks only while rekordbox is closed."; stopped mid-way: "rekordbox was opened, so Discjockey stopped after {done} of {total}. Quit rekordbox and press Resume."). `JobFinished.result` is the stopped `AiffBatchResult` (or the `UndoResult`) when items ran.
- **`upgrade` block** (`track().upgrade`): `swap_possible` means "Same track can run now" (the quick answer: a parked upgrade, the file there, a stored alignment `exact`/`shifted`, and for a file that isn't AIFF a rekordbox library Discjockey can open or none); `why_not` is the eligibility reason key when it can't; `rekordbox` is the cached state (see below); `edit_text` / `edit_tone` are the Edit line ("The same edit, 12 ms apart"; `good` the same edit, `warn` another one, `muted` not compared); `auto_refused` is the Auto-upgrade phase's record (stage C, see "Auto-upgrade" below), null while `auto_waits`. `upgrade_status` says "cues can stay" whenever Same track is possible.
- **`check_view`** (`check`): gains `person_steps` (issue 39, the command line's): `[{id, say, then}]`, the numbered steps of the check's card (`views.check_card`, so one text for the panel and the Terminal), in order: `id` is the step's, `say` its sentence with its note and a full stop, `then` `check done <track_id>` on each (a step of another command, such as quitting rekordbox, has `then: null`: run the same command again). The step that brings an added file into rekordbox (`step:relocate_new`, or `step:add_new_track` when the old file is no AIFF) ends "The new file: <absolute path>". A card without steps that waits for the person (a wrong song, a placement for a missing file) is one step `step:look` with the whole note (a placement that is a new file to rekordbox names it too: a placement's row has no `path`, the song's file now is it); a card with nothing left to do (a clean name, a Convert or new AIFF rekordbox doesn't have) has none. A batch result's `person_steps` are the steps of its card over the songs done (`words.batch_person_steps`: each step once, a step about only some of the songs naming them after its sentence, `then` `check done --batch aiff:N`), and each row in `results` has its own song's (`words.person_steps`); a New track list, which is no batch, has each song's own. The window draws `decision.card` and ignores it. `in_rekordbox` says whether rekordbox has the check's track: what was written there, else a swap's track. `rekordbox_text` is what to say under the check's row (`words.rekordbox_note`): the texts kept as the person edited them, else, after a step that would have written there (repointed, converted, renamed), that the file isn't in the collection; else null. `file_name` is the name of the song's file now, null without one. Reasons include `repointed` and `placed_missing` (a better version put in for a missing file, see "Auto-upgrade"); a record without `reload_tag` still asks for Reload Tag (`true`). Shape of a check: `RekordboxCheckView`.
- **`todo()`, the rows and heads** (phase 6): every group says `n`, how many items the answer lists in it (a batch is
  one; hidden ones too when they are listed). Every item says its row: `item_key` (unique over all groups), `name`,
  `sub`, `badge` (`views.todo_row`), `away` (`AwayMark {text, tip_text}`: why its file isn't there to play, said in
  place of the badge; null for a file that is there, a song without one, a batch, and a missing file in Missing files,
  whose group head says it), `dim` (cover and name dimmed: no playlist holds the song any more, only in the groups
  about the song itself and never an own file; or `away`; or a `cdj` file's Convert waits) and `dim_text` (why, where
  no tag says it: the song left every playlist, or the words of the Convert that waits) (`views.todo_row_state`). The
  command line's text page leaves these out: its columns already say the facts.
- **`todo()`**: every `upgrade_ready` item carries `same_track` (null, or the reason key); the group's `all` counts Same track can run (`n`) / the edit needs a choice (`m`) / waits for something else (`k`), hidden tracks left out, its `all.ids` (the songs "Upgrade all" selects: every item not hidden, one that needs a choice or waits included; the same songs `todo list --group upgrade_ready` shows), and its `stopped` is the newest stopped batch with tracks left. `head_action` is a group's head button (`Action`, null for every group but `upgrade_ready` and `cdj`): "Resume · k left" (`batch_resume`) while the group's batch is stopped, else from two songs that can run now (`all.n`) "Upgrade all · n" (`upgrade_all`, `upgrade apply --all`) or, for `cdj`, "Convert all · n" (`make_aiff`, `aiff convert --all --todo cdj`), else null. The open checks of one batch with two or more tracks are one item, `BatchCheckItem` (`key` = `track_id` = `batch:<id>`, `group: "rekordbox_check"`, the first track's row fields, `batch`: the `BatchCheck`; `aiff_id` is `aiff:<id>`, the id the command line takes, the window ignores it), counted once in `chips`; one open check stays a plain item.
- **`upgrade_preview(track_ids, mode, all?)`** (read, also the dry run of `upgrade apply` / `upgrade discard`): what `mode` (`same_track` | `new_track` | `discard`) would do, one item per song. `ids` are the songs a run of this mode would do, in the order asked (`planned` of them); `rev` is that one song's rev when exactly one would run, else null (what `upgrade(…, expect)` takes). Each item of a way has `what_text` ("Same track" / "New track", or why it stays). For `same_track` and `new_track` the answer also has the selection panel's words, equal for both: `ways` (the `UpgradeWays` card: `label` "Same track · 3", each `button` naming the songs its way replaces, `blocked` when none go that way), `discard` (the button for the songs that have a parked version) and `before_text` ("2 upgrades keep their cues. 1 needs your choice and stays."; null when nothing stays or none can be Same track). Every mode also has `confirm` (`Confirm`): Discard's question over the planned songs, null for the two ways (they can be undone, so nothing is asked) and when none runs. The command line's text page leaves these out (`--verbose` and `--json` keep them). A bad `mode` is `bad_args`; `all` (Upgrade all's songs) goes only with `same_track` and no `track_ids`.
- **`undo_upgrade_preview(track_ids)`** (read, also the dry run of `track undo`): `{total, planned, skipped, items, rekordbox, confirm, why_text, buttons}`, one item per song `{key, action: "undo", state, reason, message, file, step}`. `confirm` (`Confirm`) is Undo's question over the planned songs: one song's own words ("Undo the conversion?"), else the count ("Undo 3 replaces?"); null when none can be undone, and then `why_text` is the one reason all the songs share, else "None of these can be undone." (null when one can). `buttons` is Done and Undo over the songs asked (`CheckButtons`). The text page leaves `confirm`, `why_text` and `buttons` out (`--verbose` and `--json` keep them).
- **Shapes of the batches**: results of `upgrade`, `upgrade_all` and the batch jobs: `AiffBatchResult`; of `undo_upgrade`: `UndoResult`; of `rekordbox_checked`: `CheckedResult`; of `add_bought_file`, `use_candidate`, `use_link` and `reject_current`: `OpResult`; of `hide` and `never_download`: `SwitchResult` (`{switch, results[], done[], skipped[], words, recovered}`, one `SwitchItemResult` per song); the dry runs `upgrade_preview` and `undo_upgrade_preview`: `UpgradePreviewAnswer` and `UndoUpgradePreviewAnswer`.
  Shape: `AiffBatchResult` (generated: `hub-ui/src/lib/bridge/types.gen.ts`, `discjockey help <command> --json`).
- **Cached rekordbox state**: `HubApi._rekordbox_status()` keyed on master.db's modified time and size plus whether rekordbox runs; one read open per change. A reader takes `rekordbox.lock` shared and without waiting (`rekordbox.lock.reader_lock`); while a writer of any Discjockey process (a batch's session, a restore, a recovery of analysis files) holds it, master.db is never opened and the answer is the last value (`writing`, see `rekordbox_status()`). The same goes for the plan behind To-do's CDJ group and the `aiff_plan` read: with a writer holding the lock they plan on rekordbox's cached state and no lookup. A write job that holds no rekordbox session does not stop the read. Services `rekordbox_running` and `rekordbox_place` are injected (tests and the fake never touch a real library).


## Auto-upgrade (issue 33 stage C)

The sync's last phase (`discjockey/auto_upgrade.py`): with Settings' switch on (the default), a sync ends with one AIFF
batch that does Same track for exactly the set Upgrade all would do, while rekordbox is closed. rekordbox open means
nothing is upgraded that run and the upgrades are marked as waiting. The hub changes nothing about how a sync starts
or stops: `sync_work` passes the job's Stop token and the hub's rekordbox services (`rekordbox_running`,
`rekordbox_place`, `compare`, `now`) to both ways a sync ends, so Stop reaches the phase even when the plan had no
action.

- **`set_auto_upgrade(on)`** (write job `set_auto_upgrade`, result `{auto_upgrade}`: the value saved, for the command line's words): see Settings. **`setup_status().auto_upgrade`**
  is the switch. `SettingKey` is unchanged (no read needs the switch).
- **`rekordbox_status()`** (read, any time; works without a music folder, not a `LIBRARY_METHODS` member): issue 39's
  command line gets a richer answer than the window, which reads `state` and `running` only (`library` is the path of
  master.db, `modified_at` its local modified time to the second and `size` its size, so "master.db untouched meanwhile"
  can be checked). `state` is the cached `_rekordbox_status()` (one read open per change of master.db; with a writer
  holding `rekordbox.lock` it answers its last value, with `writing: true` and `as_of`), `running` is asked on every
  call. The Sync page reads it when it opens and when the window gets focus again (no timer); `none`: no rekordbox
  library on this Mac, `unreadable`: one Discjockey cannot open. Shape: `RekordboxStatusAnswer` (generated:
  `hub-ui/src/lib/bridge/types.gen.ts`, `discjockey help <command> --json`).
- **`sync_preview().auto_upgrade`** → `{on: bool, ready: n, places: p, place_notes: {closed, open} | null} | null`. `on` is the Auto-upgrade switch. `n` = the phase's upgrade set now: To-do's Upgrade ready
  list (hidden left out, songs waiting for an answer to "Is this the same song?" left out) filtered by the quick Same
  track answer (the cached rekordbox state; nothing of rekordbox's library is opened), minus the tracks a recorded
  refusal still holds (`auto_refused`): a refusal that only a read of rekordbox's analysis files could tell counts as
  holding, one of `space` or `needs_choice` is checked. It counts the upgrades that would wait for rekordbox too (rekordbox
  running does not change `n`); the placements are not in `n`. `p` = the missing songs whose parked better version the phase would put in (Download again was asked, the file is missing; with the switch off too: `on: false`), those that would wait for rekordbox counted; `place_notes` is `{closed, open}`, the sentence for them (`words.place_plan_line`, rekordbox closed / open: "2 missing songs get their better version at the end of the sync." / "... at the end of the sync, once rekordbox is closed."; with one song the sentence names it: "Artist – Title gets its better version at the end of the sync."), null when `p` is 0. A placement whose rekordbox library can't be read waits too (`rekordbox_unreadable`, no `auto_waits`) and is counted. null: the switch is off and `p` is 0, settings.json can't be read, or `empty` is `no_preview`.
  The Sync page's before-start Hint ("rekordbox is open: quit it before the sync ends, so the sync can put {n} upgrades in
  place.", "1 upgrade" for one) shows when `ready >= 1` and `rekordbox_status().running`.
- **`upgrade` block** (`track().upgrade`): `auto_refused` is the refusal the phase recorded on the parked upgrade (`AutoRefused`, or null): `reason` one of `timing`, `not_analysed`, `cloud`, `space`, `needs_choice`; shown whatever the switch says, but null while `auto_waits` (waiting is said first; the record keeps it). `auto_waits`: the phase met rekordbox open for this upgrade; true only while the switch is on and Same track could run now (`swap_possible`).
- **`todo()`**: an `upgrade_ready` item's `detail` is, in this order: "Waits for rekordbox to be closed" (`auto_waits`
  as above), "{Short} · not upgraded at your sync" (the reason first, so the end of the row can be cut; a recorded refusal that still applies: `short`, capitalised, is `timing`
  "couldn't line it up", `not_analysed` "not analysed in rekordbox", `cloud` "in Cloud Library Sync", `space` "not
  enough free space", `needs_choice` "couldn't compare it"; a `needs_choice` record is dropped once a measurement says
  "a different edit"), else `upgrade_status`. A batch's `started_by` (`aiff_batches.started_by`: `user`, `upgrade_all`, `auto_upgrade`, `download_again`, …; null when
  unknown) says who made it; for `auto_upgrade` and `download_again` (the same phase with the switch off, which runs the
  placements alone: issue 43) the
  item's `detail` is "{date} · Upgraded during your sync" (in place of "{date} · Same track"). The batch also has
  `from_sync: bool` (`views.SYNC_STARTERS`: true for `auto_upgrade` and `download_again`): the page names the card and its
  foot from it ("Undo all from this sync"), so it keeps no list of starters. The engine words the batch, the window prints
  them as they are: the item's `name` ("{n} tracks upgraded"; Convert and mixed batches "{n} tracks"; every check a
  placement `placed_missing` "{n} better versions put in"; a mix of placements and others "{n} tracks changed"), its
  `sub` ("{day} · {how}", the day "today", "yesterday" or "12 Nov"; `how` as the item's `detail` says it, and
  "Better versions put in during your sync" when every check is a placement), `batch.tip_text` (the tracks' names, a
  line each), `batch.list_title` ("Upgraded", "Made AIFF",
  "Clean names", "Better versions put in", "Changed" for a mix) and `batch.card_summary` (the summary of the batch's "In
  rekordbox" card, every batch has one: "same track, cues kept" / "same tracks, cues kept" by how many of its checks that
  are no placement have steps to do in rekordbox (a track rekordbox has, no clean name); else "better versions in" when
  placements are there; null when the card has no steps) and `batch.placed_summary` ("better versions in" when the batch
  holds a placement, else null: a panel held after an undo that left only placements shows it). `batch.day_text` is the batch's
  day after the list's title ("today", "yesterday", "on 12 Nov"; null without a day, `words.on_day`). `batch.card` is what is left
  to do in rekordbox for the batch's songs together (`CheckCard`, `views.batch_card`; null when none has a step, then each row says
  why): only the songs rekordbox has get the steps of an upgrade or a Convert (a clean name none, a Convert the USB step only);
  `step:auto_relocate` and `step:reload_tag` name their songs in `songs`, then one `step:placed_missing` for each different sentence of
  the better versions put in, with its songs; a step about every song of the batch, and every other step, names none. `lead_text` only
  when every rekordbox step is for a converted file (`words.batch_lead`); `summary_text` is `card_summary`, `hint_text` null. It is
  about the checks still open: after Done or an undo the next read has it for the ones left.
  The card's steps for a placement are its `check.text`, one step per distinct text. `batch.buttons` is Done and Undo
  over the batch's checks (`CheckButtons`, see "Done and Undo" above).
- **`run(run_id)` / `runs()`** (`RunSummary.auto_upgrade`): the report's `.json` key `auto_upgrade` plus `line`
  (`report.auto_upgrade_line`: "Upgraded 2 tracks; your cues stayed. 1 waits for rekordbox to be closed." …; null when
  nothing happened), or null. The block is an `AutoUpgradeBlock` (`action` and `how: "placed"`: issue 43, below; a report from before it has no `action`: read it as `same_track`); `waiting` counts `rekordbox_open`, `busy` and `not_reached` results and every skip nothing is recorded for
  (`changed`, `unclean`, `other_library`, `rekordbox_unreadable`, …: a waiting row then carries that skip's `reason` and
  its specific `message`, and counts for "your next sync"); `refused` (state and count) only the reasons the phase
  records and To-do shows (`timing`, `not_analysed`, `cloud`, `space`, `needs_choice`).
  `sections` carry `upgraded` (done; counted in `counts.lossless` / `lossy` by `status` like `swapped`, and not a new
  file for rekordbox), `placed_missing` (a done placement, below; counted in `counts.lossless` the same way) and
  `upgrade_waits` (waiting, refused, not reached; never an error: a failed item is in `errors`).
- **Placements for missing songs (issue 43 E4b).** The phase also puts in the parked better version of a song whose file
  is missing and whose Download again the user asked for (`missing.place_keys`; hidden songs included, a song found in
  two places or on an away drive left out): a row with `action: "place"` and `how: "placed"`, listed before the upgrades
  in the one batch. A placement counts in the block's `done` / `waiting` / `refused` / `failed` like any row. It runs with
  the switch off too, because Download again is its go: the phase then holds the placements alone, and the batch's
  `started_by` is `download_again` (with the switch on: `auto_upgrade`; no Resume is offered for either). **With the
  switch off the block, `auto_upgrade_preview()`'s `auto_upgrade` and the report's `auto_upgrade` key are present only
  when a placement is coming or was done, otherwise null** (nothing is read or written then). rekordbox open: the
  placement waits (`rekordbox_open`) whether or not rekordbox holds the song, the song stays missing with its mark; its
  waiting rows say "…its better version goes in at your next sync" in place of "…it is upgraded at your next sync". A
  refusal the phase records (`space`, `cloud`) goes on the parked upgrade as for an upgrade; the song keeps its mark. A done
  row's `message` is "Its better version is in, at {name}; rekordbox's track plays it with its cues." (`; check its cues in
  rekordbox.` when the missing file's timeline was unknown or another edit has its name; no clause when rekordbox's track was
  left alone) and its result is in section `placed_missing` ("Better versions put in (their files were missing)"). The block's
  `line` counts placements apart, after the upgrades' clauses: "1 missing song got its better version." / "… waits for its
  better version until your next sync." / "… couldn't get its better version yet." The dry run's rows say `would`;
  `auto_upgrade_preview().start_note` adds "{n} missing songs get their better version at the end of the sync[, once rekordbox is
  closed]." (one song is named: "Artist – Title gets its better version at the end of the sync[, once rekordbox is
  closed]."; after the upgrades' line; with the switch off it is the only line). `sync_preview().auto_upgrade` still counts
  upgrades only (`ready`; null with the switch off): a placement is visible in the dry run's block, not in that count.
- **The check of a placement** (`rekordbox_check.reason: "placed_missing"`, `check_view.reason`; the batch item's `batch` and
  `started_by` as above): the record holds `match`, `offset_ms`, `aligned` (the new file was rendered lined up with
  rekordbox's timeline of the missing file; false when that timeline was unknown, or another edit took the missing file's
  name) and `repointed` (rekordbox's track of the missing file was pointed at the new file), and `reload_tag` false
  (rekordbox's text columns are never written). `check_view` sends `match`, `offset_ms`, `aligned` and `text`, not
  `repointed`: the window reads the case from `text` and the row's `detail`.
  The row's short line (`views.check_status`) and the card's `text` (`report.placed_check_text`), five cases: repointed and
  aligned "better version in place: play it once"; repointed, not aligned "better version in place: check cues and grid";
  not repointed, the same edit "better version in place, not in rekordbox"; not repointed, another edit as a new file "add as a
  new track, set the cues"; not repointed, another edit under the missing file's name "check cues and grid". Its undo puts
  the song back in Missing files (Download again is asked again).
- **`auto_upgrade_preview()`** answers `{auto_upgrade, start_note}`: the phase's block (`dry_run: true`) or null, and the Sync page's before-start line.
  Shape: `AutoUpgradePreviewAnswer` (generated: `hub-ui/src/lib/bridge/types.gen.ts`, `discjockey help <command> --json`).
- **Events:** a sync job sends `BatchProgress` during its phase, after a `Message` "Upgrading {n} tracks at the end of
  the sync…" (and, for placements, "Putting in the better version of {n} missing song(s) at the end of the sync…"; when
  rekordbox is open, "{n} upgrade(s) wait for rekordbox to be closed." and "{n} missing song(s) wait for rekordbox to be closed
  to get their better version.") (`done` of `total` handled; `track_id` / `name` the track in work). The phase starts only when the run
  reached its end: never after Stop or a crash. A Stop during the phase ends the batch (the rest are
  `skipped` / `not_reached`, no Resume is offered for it) and the sync's `exit_code` is 130.
- **Fake scenarios:** `trash_not_checked`, `trash_twelve`, `removal_not_found` (Move to Trash, below), `missing_files` (the end of its sync holds a done `place` row, `rekordbox` open makes it wait; with the switch off a batch `download_again`), `sync:auto-done`, `sync:auto-rekordbox-open`, `sync:auto-running`, `todo:auto-waits`,
  `todo:auto-refused`, `todo:auto-batch`, `settings:upgrades-on`, `settings:upgrades-off`, `setup:downloads-auto`; the
  dev toolbar's "rekordbox open" toggle sets `rekordbox_status().running`.


## Convert and clean names (issue 33 stage D)

Convert to AIFF, Give it its clean name, Make all lossless files AIFF and To-do's "Won't play well on CDJs" group (design
`docs/2026-11-07-rekordbox-repoint-design.md` §2, plan `docs/2026-11-13-rekordbox-stage-d-plan.md`). The shapes below
are generated (`hub-ui/src/lib/bridge/types.gen.ts`, `discjockey help <command> --json`: `AiffPlan`, `AiffScope`, `AiffBatchResult`, `TrackAiff`, `CdjWhy`, `CdjWords`); the new methods are in `contract.ts` and, as `LIBRARY_METHODS` members,
answer `no_library` without a music folder.

- **`aiff_plan(scope, only?)`** (read, any time) → `{plan: AiffPlan}` (`aiff_plan.AiffPlan.to_dict`). Shape: `AiffPlanAnswer`.
  `only` is the command line's (`aiff rename --dry-run`; the window sends none): `"rename"` plans Rename's answer alone, as
  `rename` runs it (a file that needs a Convert is left out, in a `tracks` scope `skipped` as `needs_convert`); any other
  value is `refused`. `scope` is a selection (`tracks`, each song once), a view's own files (`lossless`: as `library()`
  lists them without filter or search, whose stored codec is lossless; `key` is null for `all` / `unlisted`) or `cdj`
  (To-do's group). Anything else is `refused` ("That isn't a set of files Discjockey can make AIFF."; an empty or malformed
  `tracks`: "No tracks were chosen."). The plan's `scope` is the scope plus a `label` ("Selection", "Won't play well on
  CDJs", else the view's title).
  - `items` are the files the run would change, in order; a Convert whose AIFF takes the name the old file held ends at the
    old path. `kinds` lists the kinds with files, in the panel's order ("FLAC → AIFF", "WAV → AIFF", "ALAC → AIFF", "AIFF
    24-bit or above 44.1 kHz → 16-bit", "New tags", "Clean name only", then "{format} → AIFF"). `skipped` is for a `tracks`
    scope only: the songs left as they are, `reason` an eligibility key (`eligible.REASONS`: `named_already`,
    `downloaded`, `needs_convert`, `away`, …) with its words.
  - `waiting` has the files that can't run now but may later, each file once and never an item, in every scope, in this
    order: `away`, `file_missing`, `no_name`, `rekordbox_unreadable`, `cloud`, `rename_blocked`, `upgrade_waits`.
    `rename_blocked` is only ever the no-free-name case here, and its words (in `waiting` and `skipped`) are "Every name
    this file could take is in use, so it keeps its name for now. Nothing was changed.", not about rekordbox.
  - `rekordbox.needs_closed` is true when an item's file is in rekordbox's library; `writing: true` (only then present) says
    a writer of any Discjockey process held `rekordbox.lock`, so master.db was not opened and the plan took rekordbox's
    cached state with no lookup of its tracks (as `rekordbox_status` answers `writing`).
  - A plan only reads: stored file facts, tags of the own AIFFs whose tags decide, no decoding. Own files without stored facts are read in memory (ffprobe) and never stored
    (`aiff_plan.with_facts`), for the window and the command line alike, for the files the scope looks at that `library
    facts` would store: at most 50, read again at every call, so the panel shows what the run (which fills the facts
    first) will do. With more, the command line's answer is `refused` (`kind` `refused`, `reason` `facts_missing`,
    `data` `{missing, most: 50}`, `next: library facts`) and nothing is planned; the window's plans on the stored facts
    alone (own files without facts left out) and never refuses for this. To-do's CDJ group counts on the stored facts
    only, so while files lack them its panel can list more than its count. A file ffprobe found no sound in (marked) is not counted and is not read.
    The command line's empty answers: `--rows` and `rename --all` with no song, and a plan of a clean library, are `ok`
    with `total` 0; `aiff convert --all` on a clean library is `refused`.
- **`track().aiff`** (`aiff_plan.file_answer`): `null` (no file, a download (also while its drive is away), a better version waiting: the upgrade decision
  stands) or `{action: "convert"\|"rename"\|null, why_not: reason\|null, kind, from, to, name_now, new_name, bytes, lossy,
  cdj: {short, words}\|null}`. `kind`, `to` ("AIFF · 16-bit · 44.1 kHz" for a Convert, null for a rename), `new_name`
  (equal to `name_now` for a Convert whose AIFF ends where the old file was) and `bytes` say what the step would do.
  **An action with a `why_not` is blocked**: `why_not` set is the reason it can't run now (`eligible.REASONS`), and for the
  three reasons that wait on something else, `rekordbox_unreadable`, `cloud` and `rename_blocked`, the answer still
  carries the `action` and its `kind` / `to` / `new_name` / `bytes`, judged as if rekordbox were not in the way (an
  unreadable library as rekordbox `none`), so the card can show Becomes, Name and Space and say why it waits. No free file
  name is a Rename with `new_name` null and `bytes` 0. For every other reason (`named_already`, `away`, `needs_convert`,
  `no_name`, …) `action` is null, `kind` / `to` / `new_name` null and `bytes` 0. `from`, `lossy` and `cdj` always say what
  the file is. rekordbox is read from the cached state. The same meaning holds for a plan's `skipped` (a reason is a
  blocked or empty answer, never an item); views, api, the fake and the command line's `aiff convert --dry-run` read the one
  `aiff_plan` and add nothing of their own.
- **Write jobs** `convert(track_ids, origin = "library" \| "todo", plan_id?)`, `rename(track_ids, plan_id?)` and `make_aiff(scope, plan_id?)` (scope
  `lossless` or `cdj`; any other is `refused`) → `{job_id}`; job kind `aiff_batch`, progress `BatchProgress`, result
  `AiffBatchResult` (items' `action` is `convert` or `rename`). One selected id is a batch
  "alone" (its job carries the `track_id`).
  - A plan binds only the command that made it: every write that takes `plan_id` loads it through `HubApi._load_plan(plan_id,
    command)`, and a plan made by another command is `bad_args` (`unknown_id`) naming that command, with `<command> --dry-run`
    as `next` (a plan with no command says "another command").
  - `plan_id` (the command line's `--plan`; the window sends none): only the items of that plan that still stand run
    (each item's answer as `aiff_plan` gives it now equals the one the dry run saw, keyed by song), as one batch; the
    others are `skipped` with reason `changed` (a named-songs run lists only the songs it was given), and
    `new_since_plan: [track ids]` (only when there are some) lists the songs that have an item now and had none in the
    plan. A plan none of whose songs stands (also one whose songs the run does not name) is `changed` (as for
    `upgrade`); a plan that had no items ends the job done with `batch` null and `total` 0, and the job's message says
    what a run of nothing says (below), unless `new_since_plan` lists songs; an unknown plan is `bad_args`, an old one
    `refused` (`plan_expired`), as for `upgrade`.
  - A run of nothing says `words.aiff_none_text` of its scope: with files left out "Nothing can be changed now.", else the
    scope's empty words ("Every lossless file here is a clean AIFF already." for a view, "Nothing to change: these are
    clean AIFFs already." for the CDJ group or a selection, "Nothing to rename: every clean AIFF here has its clean name."
    for a Rename).
  - Command line: a dry run's message is `words.aiff_plan_line` (`empty_text`, else "2 files would be made AIFF, 1 given
    its clean name.", with files left out only "Nothing can be changed now."), and its `data.plan.run.command` ends with
    `--plan <id>`, so the printed line runs exactly those files. The bridge's own answer has no plan id in it.
  - `convert` does each file's own answer (`eligible.aiff_action`: Convert, or only the name for a clean AIFF); `rename` is
    Rename's answer alone (a file that needs a Convert is left out as `needs_convert`); `make_aiff` plans again at its start.
  - The batch's `started_by` / `scope`: `convert` → `user` / `library:selection` or `todo:selection`; `rename` → `user` /
    `library:selection`; `make_aiff` lossless → `make_aiff` / `library:<view>[:<key>]`; cdj → `cdj_all` / `todo:cdj`. A batch a
    command starts (the command line's `CliApi`) says `via` `terminal` (the window's `window`) and its selection's scope `selection`; the
    `console` scope is gone (older console batches were migrated to `via` `terminal`, scope null). The
    batch's `kind` (`aiff_batches.kind`) is `convert` (`mixed` with a Same track item).
  - A selection's results also list the songs the plan left out, as `skipped` items (counted in `total` and `skipped`).
  - Refusals end the job `refused` with `batch` null, `state` "done" and the skipped items in the result: a selection says
    the one song's own words, else "None of these can be changed right now."; `make_aiff` with nothing to do says
    what a run of nothing says (above). `rekordbox_open`, `stopped` and `busy` carry the batch as for
    Same track; one song alone that meets an open rekordbox closes its batch (no Resume), otherwise it is `stopped` and
    resumable. An item whose answer changed meanwhile is skipped with the new reason, never switched to the other action.
  - `batch_resume`, `batch_undo`, `undo_upgrade` and `rekordbox_checked` are unchanged; their `UndoResult` has `words`
    whenever a song went back, also on an undo that rekordbox or Stop ended early, and none otherwise
    (`words.undone_words`: "Conversion undone. Your old file is back.", "Clean name undone. Your old name is back.",
    "Upgrade undone. Your old file is back."; several: "Undone. Your old files are back." / "…old names are back." /
    "…old files and names are back."; a placement for a missing file has no old file: "Upgrade undone. The song's file
    is missing again.", several "Undone. The songs' files are missing again.", among others "Undone. Your songs are as
    they were before."). `not_undone_text` (`words.not_undone_text`) is the line for the songs refused or failed:
    "Artist – Title not undone" for one, "2 not undone: each row says why" for several, null when all went back and when
    the undo ended early (the job's message says why the rest waits).
  - A job's facts fill emits `ImportProgress` (`phase` `facts`, "Reading what your files are") through the job's events; a page may show import-style progress.
- **`library()`**: the answer gains `aiff_stopped: {batch_id, left} \| null`, the newest stopped `library:*` batch with
  items left (the header's Resume). Rows are unchanged.
- **`todo()`**: `TodoFilter` and the group list gain `cdj` after `upgrade_ready` (label "Won't play well on CDJs", hint "CDJs
  refuse or stutter on these files"; `chips.cdj`). An item is a row (`TodoItem`) with `group: "cdj"`, `detail` = its `cdj.short`,
  `free` false, `cdj: {reason: format\|bitrate\|bits\|rate_high\|rate_low, short, words}` and `aiff: reason\|null` (null:
  Convert can run now; the reason is the one the head's `all.k` counts: a file the `cdj` plan holds back says its reason there, a
  Cloud Library Sync file's `cloud` among them, so the group's not-hidden rows with `aiff` null are exactly `all.n`). The group lists an own file with stored facts the rule flags (CDJ-3000 and CDJ-2000NXS2: MP3 / AAC up
  to 320 kbps and 48 kHz, WAV / AIFF / FLAC / ALAC 16- or 24-bit at 44.1-96 kHz; anything else), no parked upgrade (that song
  is Upgrade ready's), hidden as any item, and not a song whose own file an open "Is this the same song?" question or a
  listed duplicate group asks about (that decision comes first: the question's `own_key`, the songs of the group's files; a
  group with a file away is not listed, so its songs stay here); a song listed there is listed nowhere else, and the `cdj`
  plan (head, Convert all) leaves the same songs out. The group carries `all: {n, k, ids}`
  (what Convert all can do now / what waits, from the `cdj` plan: `total` and the sum of `waiting[].n`; no `m`; `ids` the
  songs Convert all selects, the items not hidden whose `aiff` is null: `n` of them, the `cdj` plan's) and
  `stopped: {batch_id, left} \| null` (the newest stopped `todo:*` batch). Upgrade ready's `stopped` counts only
  Same track batches. The `cdj` plan behind `all` and the rows' `aiff` is remembered on the records' generation, rekordbox's
  cache key (master.db's change, whether it runs), the folders away, the decided songs and the group's files that are not
  there now: a To-do read that changed none of them opens no library of rekordbox's.
- **Check items**: `check.reason` adds `converted` and `renamed`; `check_status` says "an AIFF now: nothing to redo" (or "an
  AIFF now, not in rekordbox") and "clean name now". `check_view` gains `old_name` (a `renamed` check: the file's old base
  name; else null) and `undo_text` (what the single check's undo button says, "Undo the conversion"); a `converted` check's `old_path` is where the old file is now (`Superseded/`), a `renamed` one has none.
  A `BatchCheckItem`'s `batch` gains `kind` (`upgrade`\|`convert`\|`mixed`\|null) and its `detail` is "{day} · Made AIFF" for a
  Convert batch ("{day} · Clean name" when every check is a clean name).
- **Fake backend** (`bridge/fake/convert.ts`, ports of `cdj.py` and `aiff_plan.py`): a scenario sets data only. Per track:
  `audio` (the stored facts: `codec`, `rate`, `bits`, `kbps`, `ext`, `tagsClean`; unset: what the extension suggests, a WAV is
  24-bit PCM at 44.1 kHz), `file` (the path, to give a file another name), `cloud`, `inRekordbox` (default true), `away`,
  `upgrade`, `hidden`. On the state: `rekordbox_state`, `rekordbox_running`, `freeBytes` (per drive; default 400 GB),
  `batchSkip` (a run-time skip reason per track), `batchStep`, and `batches` (batches that exist from the start: `kind`,
  `scope`, `state` `stopped`\|`done`, `started_by`, `items [{track, action, state: done\|planned}]`).

## Missing files (issue 43)

A file that one scan doesn't see is never decided: its song waits as missing (`files.missing_since`) with everything it
has, links back when the file shows up in any watched folder, and To-do lists it. Only the user's word removes an own
song or downloads a playlist song again. This section is the read side (E3a) and the two actions (`missing_files_preview`,
`missing_files`, E3b); the Auto-upgrade block's placement rows (E4b) are in "Auto-upgrade" above.

- **`todo()`**: `TodoFilter` and `TodoGroupKey` gain `missing_file`; the group is second, after `rekordbox_check` (label
  "Missing files", hint "not where they were; put a file back and it links again"; `chips.missing_file`). It lists every
  song whose file waits as missing, an own song or a song no playlist lists any more included, hidden ones as any item
  (a hidden song only with `show_hidden`, counted in `hidden_count`). It wins over every group but Check in rekordbox
  (a song with an open check is in both; `chips.all` counts it once): Upgrade ready, Won't play well on CDJs, Not found,
  Weak, Good lossy, Fake, Other and the CDJ group never hold a missing song, and `upgrade_ready_keys` (Upgrade all,
  `upgrade list`, Auto-upgrade's set) leaves it out; its parked upgrade stays. A song for which Download again was asked
  (`file_gone` set) is in no group: the sync downloads it (or puts its parked version in), unless the sync's phase
  refused that placement for a held reason (`space`, `cloud`; `auto_refused` on the parked upgrade): then the song stays in
  Missing files, `why_not` is `place_refused` with the record's own message as `words`, and `next_qobuz_check` is null
  (amended at FB). A song with no file row and
  `file_gone` (after `folder remove`) is no Not found either; its Library row says `wait: "waiting"`.
- **A missing item** is a `TodoItem` (`group: "missing_file"`, `free` false, `file_state` `file_missing`, or `offline` / `folder_missing` when its drive or folder is away) whose `detail` is "Missing since 12 Nov · was in Techno 2019" (in several places: "In 2 places now · keep one and it links again") and whose `missing` is a `MissingView`. The song decides its main action, never a choice (issue 51 D2): `download_again` for a song in a playlist (an own key linked to one included) that is not on Never download, `dont_want` for any other (an own song, a song on Never download: it is never downloaded, so Download again could only be a disabled button). The single song's button is "Download again" (tone `filled`) or "Don't want it…" (tone `danger`: the dots because it asks first). A song whose main action is Download again also has `also`, a second button with the same fields (`action` `dont_want`, `label`, `tone` `danger`, `why_not`, `words`, `foot_note`, `will`: a `MissingAlso`); null for any other song. `why_not` is the first reason that applies (below). `foot_note` is `words`, null when `why_not` is null or the note above says them already, which is the case for `found_twice` and `away`: `hint` is those very words. `will` is what the action does for this song: "Downloads again at your next sync", "Gets the better version already waiting for it at your next sync; nothing is downloaded" (Download again with a parked upgrade: the parked version goes in), "Forgotten, and never downloaded again" (Don't want it for a playlist song) or "Forgotten from your library" (any other). `in_missing_files` is true unless Download again was asked and no held refusal keeps the song in the group (one rule, `missing.in_group`, for the group, this field and the Library's). The window shows these words and decides nothing.
  Shape: `MissingView` (generated: `hub-ui/src/lib/bridge/types.gen.ts`, `discjockey help <command> --json`).
- **The group carries `all: {download_again: n, dont_want: m, label}`**: `n` and `m` count the items not hidden whose
  main button (or, for `m`, `also` button) of that action has `why_not` null: what the commands' `--all` act on (a
  Download again song is in both counts: the person picks the action). `label` is the head link's words,
  "Select all · {k}", where `k` counts what Select all selects: every item of the group that is not hidden (a song that
  can't act now too; the selection panel says why); null when `k` is under 2 (with one, the row's own button does it).
  `ids` are those songs, in list order (`views.group_all_ids`).
  The window shows it as it is.
- **`track()`** gains `missing` (`MissingDetail`: the item's `MissingView` plus `line`, `hint` and `hint_library`; null
  when the song's file isn't marked missing). `line` is "Missing since 12 Nov. It was in Techno 2019." (in several
  places "Found in 2 places: Techno 2019 and Old crates."). `hint` is what can be done, by
  action; with `upgrade_waiting` the placement's or Don't want it's variant; amended at FC: by `why_not` first, so it never
  advises what the disabled button under it refuses: `check_open` and `place_refused` say the first sentence
  only ("Put the file back in any watched folder and it links again with everything it had."), `away` says its reason's
  words ("Its drive isn't connected; plug it in to decide."), `asked` the first sentence and "You asked for it already:
  it happens at your next sync."; in several places "Delete or move away the copies
  you don't want; the one left links again.") and `hint_library` (the same first sentence, for the Library, whose foot
  has no such buttons and only opens To-do: "... Or open it in To-do to download it again, or right-click it and choose
  Don't want it." / with `upgrade_waiting` "... Or open it in To-do to download it again: the better version already
  waiting for it goes in, and nothing is downloaded. Or right-click it and choose Don't want it." / "... Or right-click
  it and choose Don't want it." (Don't want it's parked-version sentence follows as in `hint`); a hidden song's two
  download-again hints say "You hid it from To-do: show hidden tracks there to download it again" in place of "Or open
  it in To-do ...", since To-do lists it only there; the several-places hint is the same in both; amended at FC: for a song already asked for (`asked`, which
  To-do doesn't list) it is the same as `hint`, the first sentence and "You asked for it already: it happens at your next
  sync.", never "open it in To-do"). A file gone since the last scan shows `file_state: "file_missing"` from the
  live check, without `missing`. `next_qobuz_check` is `"next_sync"` for a song whose Download again was asked.
- **`library()`**: a row's `file_state` may be `file_missing` (the stored mark; `LibraryRow.file_state` is `FileState |
  "no_file"`); every row carries `in_missing_files` (amended at FC: true only for a row whose file waits as missing and
  that To-do's Missing files group lists, by `missing.in_group`: false for every other row and for a song whose Download
  again was asked; the window decides nothing about whether To-do lists a song); `summary.to_do` counts a missing song (own ones too). A `not_found` row's `next_try` is `"next_sync"` after
  Download again, and a song with no file row and `file_gone` is `waiting`, not `not_found`.
  Every row also says what the table shows of it (V6.1): `in_todo` (the song is on the To-do list, so "Open in To-do"
  lands on it: in the group of its own state, not hidden, or as an open "Is this the same song?" question,
  `views.in_todo`; a song listed only for a rekordbox check, in a duplicate group, as a CDJ file or under Other is false; `summary.to_do` and
  Upgrade all count the first kind only, `views.has_state_to_do`), `playable`, `away` (the same `AwayMark` as a To-do
  item's, `views.away_mark`: null for a file that is here and a song without a file), `dim` and `dim_text` (`views.row_state`;
  dimmed while the file isn't there or no switched-on playlist holds the song, own files aside; `dim_text` is null
  unless the file is here, and says a switched-off playlist when one holds it), `place_text` (a playlist view's row outside the playlist's folder), `playlists_text` and
  `playlists_more`. The window decides none of them. Nor the view's state: `gone`, `library_empty`, `has_files`, `has_any_file`,
  `never_read`, and which empty state shows (`empty_kind`, `empty_text`, `empty_body_text`; with `also` rows and no
  `rows` the table stays and `empty_text` is its one line), `also_text` beside "Also in this folder" and `also_count_text`, how many rows that part lists.
  `sort` is the order the rows are in, `-` when descending: the one asked for, else the view's default (`order` in a playlist, `artist` elsewhere; `order` asked outside a playlist is `artist`, `views.applied_sort`). `summary.not_lossless_in_todo` counts the `not_lossless` files among the `to_do` ones (To-do also lists lossless files: a better version waits, or the file is missing); `to_do_text` and `to_do_tip_text` are what the strip says of it beside "Not lossless yet" ("all / 41 / none in To-do", and why fewer are), null when nothing is not lossless (`views.to_do_words`).
  A row without a file says `wait_mark` (the Quality column: NOT FOUND, Waiting or Switched off, with its tooltip;
  a song whose "Is this the same song?" question is open only waits for the answer: `wait` is `waiting`, `next_try`
  null, `views.row_wait`),
  `next_try_text` and `no_file_text` (the note of its details). The header's second line is `header_subtitle`, the filter
  strip `filters` (`chips` with their words and dots; Fake only while it counts a row, after the search, or is the
  filter asked for), and a folder view says `has_subfolders` and, past `CRATE_LIMIT` folders, `too_many_text`.
- **Reasons**: the seven `why_not` keys are `refused` reasons in `hub/outcomes.py` (the command line's result rows use
  them; `away` keeps the row the rekordbox flows have). Offline wins: a missing song whose drive isn't connected is
  skipped by both actions (its drive isn't there to tell), checked right after `not_missing`.
  Words (`wrong_action` names the action the song gets instead): `not_missing` "Its file is back."; `away` "Its drive
  isn't connected; plug it in to decide."; `wrong_action` (Download again only: the song's main action is Don't want it)
  "This song gets {Download again | Don't want it} instead."; `found_twice` "Delete or move away the copies you don't
  want; the one left links again." (the same sentence as the details' hint; refused for both actions, amended at FB: a song
  whose file is in several places isn't forgotten, both copies are there); `check_open` (Don't want it only) "Its rekordbox check is still open:
  finish it first."; `place_refused` "The sync couldn't put its better version in; it tries again when that changes." (the fallback;
  the item says the refusal record's own message instead, e.g. "Not enough free space on that drive."); `asked` "You asked for it already: it happens at your next sync."
- **Fake backend**: scenario `missing_files` (`hub-ui/src/lib/bridge/fake/missingFiles.ts`): the plain scenario with eleven
  songs whose file waits as missing (a playlist song, one with a parked better version, one found in two places, one
  marked Never download, a hidden one, one whose Download again was asked, one whose Download again was asked and whose
  better version is parked (the sync's last phase places it: a done `place` row), and four own songs: plain, with a parked
  version, with an open rekordbox check, on a drive that is away). `todo()`, `track()` and `library()` answer from them as
  the engine does (the group, `missing`, `all`, `file_state`, `next_qobuz_check`); the engine's words are pinned against
  `discjockey/missing.py` by `missingFiles.test.ts`. `missing_files_preview` and `missing_files` answer from the same
  state with the engine's rules and words (`previewMissing`, `runMissing`, `summary`; the summary line's sentences are
  pinned against `tests/test_missing_actions.py`): Download again sets `fileGone` (the song leaves To-do, its parked
  version stays), Don't want it forgets the song and its parked version (a playlist song goes on `never`; the fake's Sync page lists its never songs from the tracks, so a forgotten one is not listed there), a song the action does not fit is a `skipped` row
  with its reason, and every song skipped ends the job `changed` with the result kept. An unknown action is `bad_args` in
  the fake as in the engine (`outcome` and `kind` `bad_args`, `reason` `usage`; the window sends only the two words). The
  fake's Sync plan lists the download that Download again asks for (group `acquire:redownload` "Download again", rows
  `acquire` / `redownload`) for a missing playlist song with no parked version and not marked Never download; a song with a
  parked version plans none, the sync's last phase places it (the fake's `planPhase`: `place` rows first, `placed_missing`
  section, the batch's `started_by` by the switch).

### The two actions (read: `missing_files_preview`; write job: `missing_files`; both in `LIBRARY_METHODS`)

A song's main action follows the song (`missing.action_for`), never a choice: `download_again` for a song in a playlist
that is not on Never download, `dont_want` for any other; a Download again song may also be let go (`also_for`). Both
methods take `track_ids` (a non-empty list of song keys, each once; a lone string or an empty list is `refused`) and
`action` (`download_again` | `dont_want`; any other word, `remove` included, is `bad_args`, "action must be one of
download_again, dont_want."). A song the action does not fit is not switched to the other action: it is skipped with its
reason.

- **`missing_files_preview(track_ids, action)`** (read, the dry run of both commands): one item per song, in the order
  asked. `will` says the action runs for it now; `words` is the action's `will` sentence when `will`, else the
  reason's sentence; `never` says Don't want it puts the song on Never download (a song in a playlist that will run).
  A key that is no song is an item with `reason: "not_missing"`. `words` of the preview is the one
  line ("2 songs download again at your next sync; 1 is skipped." / "Forgets 3 songs; 2 of them are never downloaded
  again; 1 is skipped." / with parked versions among them: "1 song downloads again and 1 gets the better version
  already waiting for it, at your next sync."). `button` is the selection panel's button over the `n` that run
  ("Download again · {n}" / "Don't want it · {n}…"; null when `n` is 0) and `confirm` Don't want it's question for
  them: "Don't want this song?" for one, "Don't want these {n} songs?" for several, a body of up to three sentences in
  this order, each only when it applies (what is forgotten; the playlist songs, which are never downloaded again, and
  the way back under Never download on the Sync page; the own songs, whose file would come back as a new song),
  `confirm_label` "Don't want it", `tone` "danger"; null for Download again and for `n` 0. The window sends the
  ids whose item has `will` and shows these words as they are. Reads only: no lock beyond the hub's read, nothing
  is stored.
  Shape: `MissingPreview` (generated: `hub-ui/src/lib/bridge/types.gen.ts`, `discjockey help <command> --json`).
- **`missing_files(track_ids, action)`** (write job, kind `missing_files`; answers `busy`, `console` and `sync_running`
  as every write method): each song is asked again when the job runs under the library lock, so a song that changed
  since the click (its file came back, Download again's action is not its own any more (Never download), an open rekordbox
  check, Download again asked already) is `skipped` with its reason. `JobFinished.result` is a `MissingResult`:
  one row per song with its words (a done song's `will` sentence, a skipped song's reason sentence, `wrong_action`
  naming the action the song gets instead) and the one line of the preview's grammar in the past for Don't want it
  ("Forgot 2 songs; 1 of them is never downloaded again; 1 is skipped."). **Every song skipped** ends
  the job `changed` (`message` = `words`) with the same `MissingResult` kept in `JobFinished.result` (the window never
  sends such a call: it sends none when the preview's `confirm` / `n` say nothing runs; the command line answers it
  before any job, see below). The sync's plan
  is made again when the job ends, so the Sync page shows the planned download at once (a song with a parked version
  plans none: the sync's last phase places it).
  Shape: `MissingResult` (generated: `hub-ui/src/lib/bridge/types.gen.ts`, `discjockey help <command> --json`).
  - **Download again** sets `file_gone` and changes nothing else: the file row, the parked upgrade and its file, every
    answer. The next sync downloads the song, or puts its parked version in.
  - **Don't want it** (issue 51) is final (the window asks first; `forget.py` does it for this and for Move to Trash):
    it deletes the song's records (its missing file row, the song, its aliases, the answers naming it) and the parked
    download in `Upgrades ready/` its song had, and puts a song in a playlist on Never download under its playlist
    token with every token it was known by (`tokens`, so the sync and the Library's playlist views still know them for
    one song; taking it off Never download makes the next sync download it as a new song). It deletes no music file:
    the song's own file is not there, and a parked record that names a path outside `Upgrades ready/` leaves that
    file alone. The job scans the watched folders first, so a file put back since the last scan is not forgotten.
    Nothing is forgotten by a scan, a sync or the preview, only by this call. A song on Never download is left out of
    a Library playlist view and the sidebar's count of it (`views._playlist_songs`); a song on Never download that still
    has a file is listed under `also`, as any file of the playlist's folder whose song the playlist does not hold (no
    file is ever hidden from the Library).
- **Problem kinds**: `bad_args` (unknown action), `refused` (no songs), `changed` (every song skipped), and the write
  methods' `busy` / `console` / `sync_running` / `no_library`.
- **Command line** (`discjockey missing list | download | dont-want`; `missing remove` is `bad_args`, `cli/parser.py`
  `MOVED`): `missing list [--hidden]` is `todo` with the filter
  `missing_file`; `missing download` and `missing dont-want` take songs (a song key, or the path of a missing row's old
  file) or `--all`, which is this group's `all` split by action (the songs the window's "Select all · n" selects; with
  none left the command answers `ok`, "No song whose file is missing waits for …", and starts no job; its `--dry-run` answers `ok` too, with
  the preview's own shape: `items` empty, `n` and `skipped` 0). `--dry-run` is
  `missing_files_preview`; `missing dont-want` needs `--yes`. A run with a skipped song ends `partial` (exit 6). A run in
  which **every named song is skipped** is a write that chooses nothing, so it makes no job (the house rule of
  `login sign-out`; `CliApi.prejob_missing_files`, `call._prejob`'s `nothing`): `ok` (exit 0) at once, `job` null, with
  or without `--yes` and with no question, `message` the preview's `words` ("Nothing to forget: 2 songs are skipped.")
  and `data` the `MissingResult` the job would have kept (`done` empty, every row `skipped` with its reason). The
  check is made on the records as they are now; Don't want it's scan of the folders (inside the job) can still skip a
  song that looked ready, and that ends the job `changed` as before. `data` is the method's answer, its rows are
  `MissingItemResult`s.

### Move to Trash (issue 51; read: `move_to_trash_preview`; write job: `move_to_trash`; both in `LIBRARY_METHODS`)

For a song whose file is there. Both methods take `track_ids` (a non-empty list of song keys, each once; anything else
is `refused`). The engine is `discjockey/trash.py` (the rules, the question, the run, its journaled step and recovery)
and `macos_trash.py` (the one place a file goes to the macOS Trash, through Finder so Put Back works); the bridge
only wraps them and the window shows the engine's words.

- **`move_to_trash_preview(track_ids)`** (read, no library lock; the dry run of `track trash`): `TrashPreview`, one item
  per song in the order asked with `will`, `reason` (`TrashReason`: `no_song`, `no_file`, `not_here` (its file isn't
  there: Don't want it is its action), `away`, `folder_missing`, `check_open`, `no_trash`), `words`, `never` (a playlist
  song also goes on Never download), `upgrade_waiting`, `in_rekordbox` (how many rekordbox tracks hold the file). `n`,
  `skipped` and `words` ("Moves 2 files to the Trash; 1 is skipped."), `confirm` (null when none runs): `title`
  ("Move this file to the Trash?" / "Move {n} files to the Trash?"), `body`, `confirm_label` "Move to Trash", `tone`
  "danger", `files` (name and place of each file that goes, in order) and `note` (the rekordbox warning: "In your
  rekordbox collection" when it holds any of them, "rekordbox not checked" when it could not be looked at). `rekordbox`
  is `{state: ready | none | unreadable, writing, holding}`: rekordbox's collection is read only (`_read_rekordbox`, the
  shared reader hold, never raised) and only when some file will go.
- **`move_to_trash(track_ids)`** (write job, kind `trash`; `busy`, `console` and `no_library` as every write method): each
  song is asked again when the job runs, the songs that will run are journaled as one step before the first file goes,
  each file goes to the Trash and its song is forgotten as Don't want it forgets it (`forget.py`). `JobFinished.result`
  is a `TrashResult`: one row per song (`state`, `reason`, `words`, `trashed_to`: where the file went) and the line in
  the preview's grammar in the past ("Moved 2 files to the Trash; 1 is skipped."). **Stop** ends the job `stopped` (the
  files that went stay gone and forgotten; the rest are `skipped` as `stopped`) and **every song skipped** ends it
  `changed`, each with the `TrashResult` kept (the window never sends such a call; the command line answers it before
  any job, see below). Finder refusing the automation (`finder_refused`) stops the run: the rest are skipped with the
  same reason, and when no file went the job's message is that reason's sentence ("... Allow it in System Settings ›
  Privacy & Security › Automation, then try again."); the command line's envelope adds the person's step
  `step:allow_finder`, which names the app macOS asks about: the Terminal (iTerm, VS Code ...) a command runs in
  (`HubApi._app_name`, as `step:full_disk_access`), Discjockey for the window.
- **`LibraryRow.removal`** (`views.removal_of`; null or `{action, label}`): what the row's right-click offers to get rid of
  its song. `trash` ("Move to Trash…") for a song whose file is here (also with an open rekordbox check: the preview
  says why it can't run), `dont_want` ("Don't want it…") for a song whose file waits as missing, `never` ("Never
  download") for a playlist song without a file (Waiting or NOT FOUND) that the sync plan holds, else null: its drive
  isn't connected, its folder isn't found, or the plan lacks the song (`never_download` would refuse it).
- **Command line** (`discjockey track trash <track…> | --rows …`; no `--all`): `--dry-run` is
  `move_to_trash_preview`; `--yes` is required; a run with a skipped song ends `partial` (exit 6). A run in which no named song can go makes
  no job, as `missing download | dont-want` (`CliApi.prejob_move_to_trash`): `ok` (exit 0) at once, `job` null, with
  or without `--yes`, `message` the preview's `words` ("Nothing to move: 2 files are skipped.") and `data` the
  `TrashResult` the job would have kept (`done` empty, every row `skipped` with its reason); rekordbox is not read.
  `data` is the method's answer.
- **Fake backend** (`hub-ui/src/lib/bridge/fake/trash.ts`): "the fake's Trash is a song that leaves the tracks" (a file
  that goes is a song removed, as the engine forgets it). `move_to_trash_preview` and `move_to_trash` answer from the
  fake's tracks with the engine's rules and words (`previewTrash`, `runTrash`; the words are pinned against
  `discjockey/trash.py` by `fake/trash.test.ts`). `removal` is on every fake Library row: `removalOfFile` (`trash` /
  `dont_want` / null by the file's state: `trash` for a file that is here, also with an open check; `dont_want` for one
  that waits as missing; null when its drive or folder is away) and `removalOfWaiting` (`never` for a playlist song
  without a file, null for a Not found song not yet due). Scenarios, each on the `missing_files` scenario's songs:
  `trash_not_checked` (rekordbox's library can't be read: the question's note is "rekordbox not checked"),
  `trash_twelve` (twelve files go at once, ten playlist songs and two of the user's own, all held by rekordbox: the
  question's list scrolls inside the dialog) and `removal_not_found` (a Not found song whose next try is due, t3: its
  menu offers Never download).

## Phase 6 fields (issue 39, phase 6)

Phase 6 moves every fact and sentence a window page derives into the answer, so the window shows and the command line
prints the same words. Rules, in force for every field of this phase: (D4.1) a sentence is a function of
`discjockey/words.py` (a data word next to its facts), never a literal in `views.py` or `api.py`; the builder only calls
it. (D4.2) a fact is a bare field (`count`, `paused`, `tone`), its words are `<fact>_text`, a sentence with emphasis is
`<fact>_parts` (a list of `TextPart`); a field that the window used to compute is named after the fact, not the
window's variable. (D4.3) the shared shapes are declared once in `shapes/common.py`: `Tone` (the one list of colour
words, exported as `TONES`; a group extends it, never adds a second), `OutcomeTone`, `TextPart {text, strong}`,
`Outcome {tone, text}`, `Action {id, label, tip_text, primary, blocked, blocked_text, command}` (a button, below),
`Confirm {title, body, confirm_label, tone}` and `StatusLine {tone, text}` (a
mark and its words); a shape declared before an answer uses it
stands in `DECLARED_UNUSED` in `tests/test_hub_shapes.py` (empty now: a shape nothing uses that is not on it fails the
test, and so does one on it that is used), and the later groups' shapes extend the shared ones. A field whose mark or card knows fewer colours is
typed with the subset (`MarkTone` good/warn/problem, `StateTone` those and `none`, `CardTone` those and `default`), so the
window passes it on without a cast. (D4.2) a `<fact>_text` stands right after its fact in its shape and its builder (the
command line's page prints in payload order). Every count in a sentence has its thousands ("1,240"), the gain lines and the
tidy-up's count lines included: a deliberate one-rule change, the window's old copies of those lines had none. (D4.7) one commit changes the shape, the builder, `words.py`, the fake, the case file
and the goldens together. (D4.6) the cases of a function are `tests/fixtures/parity/<area>.json` (`{id, fn, args,
expect}`): `tests/test_parity_cases.py` runs them on Python, `fake/parity.test.ts` on the fake's twin and
`fake/parity.window.test.ts` on the window's own function while it still exists; a case naming no function, and a
function no case uses, fail. The first area is Download limits (V6.9): `limits` and `limits_what_if` carry the zone,
tone and words of every number the page shows (`UsageZone.tone`/`range_text`, `UsageDay.zone`/`tone`/`label_text`/
`tooltip_text`, `Assessment.tone`/`title_text`/`sub_text`, `WhatIf.days_compare`/`run_compare`, `ServiceUsage.backlog`/
`signals_by_kind`/`suggestion`/`today_text`/`last_download_text`, `LimitCard.status`, `Limits.default_service`), and
`accounts.zones` is the only zone table (`assessment` is the zone that holds the limit, so 79 and 80 cannot answer one
question twice). Two answers differ from the window's old copy on purpose (the engine's rule wins): the warning rows of
a service whose newest signs share a minute put the later kind first (the pause above the refusal that caused it), and
a date of another year than today's says its year ("30 Dec 2025", in `latest_text` and `tooltip_text`).

The Playlists page (V6.10) is the second area: each `PlaylistRow` carries `info_text`/`info_tone` (the line while it is
switched on: the Settings choice it needs, "not read yet", the service's hint, else `"name" · owner`), `setup_text`/
`setup_tone` (Setup's line: "switched off · files stay", else the info line and the track count of a read playlist) and
`off_text` (what it says while it is switched off, "switched off · files stay"; an `AddedPlaylist` carries it too) and
`lossless_text`; each `PlaylistTrack` (also `PlaylistOverlap`, `ChangeReroute`) says `badge` and `note_text` (without a badge:
"never download", else "not downloaded yet" while it has no file); `Playlists.overlap_cards` is `overlaps` by the playlist that loses them (`OverlapCard`,
`OverlapGoTo`, `hint_text`); `Playlists.overlap_count`/`overlap_unit`/`overlap_text` say how many tracks are in several
playlists and what that count is of (the flat `overlaps` stays: a track held by three folders is in two cards, so the
cards cannot give the count); `PlaylistsTidy.blocked`/`blocked_text` gate "Tidy up files" when there is no playlist.
Switched off is the window's own draft word, not an engine line: a saved row's off line is `setup_text`.

The change half of the Playlists page (V6.9): `ChangePreviewFolder` carries `delta` and `shown` (the count changes and no
playlist of `lines` that is switched off has this folder), `ChangePreview.routes` holds the tracks without a file that
change folder, grouped by route (`MoveRoute`, biggest first, each track in exactly one route: there is no flat
`reroutes`) with `reroutes_text` ("1 track moves" / "{n} tracks move"); `folders_text` ("1 folder changes" / "{n} folders
change") heads the `shown` folders, `unknown_text` is `unknown` on one line, `checklist_text` is `checklist` as one
sentence and `changed` is the line the change `op` wrote (an add, rename, enable or disable; else null), found by
`playlists_file.written`, never by a position in `lines`; `UndoPreview.going`/`skipped` count the rows that go back and
those that can't and `going_text` says it ("2 of 3 go back"). A preview works the old and the new rows' placement out
once each, for every part of its answer. `PlaylistRow.remove_confirm` is the question before a saved row leaves the list (its files stay in the
saved folder). The draft's own checks are the engine's: `preview_playlist_change(lines, op)` with an `add` or `rename`
`op` refuses with `playlists_file.folder_problem`'s or `PLAYLIST_LISTED`'s words (`refused`, `message`) and answers the
`lines` after the change (folder NFC and trimmed); it reads nothing and writes nothing without `read_unread`. Setup's
step saves one `save_playlists(op={add, url, folder})` to the file's rows as they are, with no lines and no version.

The download sources (V6.11, first half; `downloads_view()` / `login list`): `DownloadsAccount` (YouTube, SoundCloud) and
`DownloadsViewQobuz` carry `name`, `tone`/`card_tone` (the mark and the panel card's frame), `works` (downloads now or
comes back by itself), `href_kind` (`limits` while paused or used up) and the state in four forms for the four places
that show it: `row_text` (Settings' row; "not set up · <what it gives>" while not set up), `compact_text` (Setup's card
head), `title_text` over `sub_text` (the panel) and `gain_text` (what the source brought in); an account adds
`gain_caption_text`, `download_account` (downloads go through this login, `Settings.download_accounts`: false for a
YouTube login kept only to read Liked music) and `sign_out_confirm`; Qobuz adds `share`/`share_text` (its share of the
library, and the stat card's label). `DownloadsViewLibrary.total` counts the three rungs. `DownloadsView.ladder` is four
`LadderRung`s in `RUNG_IDS` order (`lit`, `text`, `compact_text`, and on `premium` two `LadderChip`s) and `ladder_text`
the one line under it. The ladder follows `download_account`, not the login's state: an account that is no download
account is `off` on its chip and lights nothing, so it differs from the window's old copy on purpose (the engine's rule
wins). A date of another year than today's says its year ("checked 30 Dec 2025"), as everywhere (`words.day_month`); a
no-break space joins its day and month, so a line never splits a date between them.
The cases of the area are `tests/fixtures/parity/settings.json` (`account_view`, `qobuz_share`, `ladder`,
`sign_out_confirm`).

The Settings list (V6.11, second half; `setup_status()` / `setup status`): `rows` is one `SettingsRowLine` for every row
of `SettingsRowId` but `folders` (its line counts a running import live, so the window reads it from
`watched_folders().row`, or the live import line while one runs), in order: its `tone` (the mark, `StateTone`: `none` is the dashed ring of something not set up; null where the row has no mark: About, Reports, and the live import line), `line_text` and `card_tone` (the colour of
its panel's card, `default` where the panel has no state card). The download rows say what `downloads_view()` says of the
same sources, Spotify's row `spotify.row_text`. `attention` is the row `#/settings` opens: the first row (never `folders`)
whose mark is `problem` or `warn`, else `qobuz`. The status reads the library's records for the rows, and falls back to
an empty library when they can't be read, as `doctor` does. `youtube_music` also says `on` (the switch as shown),
`can_add` ("Add Liked music to my playlists" is offered) and `sub_text`. The Spotify panel reads one source: `spotify` (a
`DownloadsViewSpotify`: its state, `app` (the Client ID is saved), the words, marks and the `note_text` under the
headline), built from the same read as `spotify_app`/`spotify_login`/`spotify_user`; `reports_text` is the Reports panel's
headline ("No reports yet", "1 sync report", "1,240 sync reports"). The cases are in the same file (`settings_rows`,
`update_words`, `spotify_panel`, `liked_music_panel`, `tool_rows`, `tool_value`, `tools_change_lines`, `tools_waiting`,
`tools_back`, `reports_text`).

Setup's steps (V6.11; `setup_status()` / `setup status`): `steps` is one `SetupStepRow` for each of `SETUP_STEPS` (the six:
music, existing, tools, spotify, downloads, playlists) while `next_step` and `complete` keep the five required ones. A row says
`done`, `reachable` (the strip can open it: with no music folder only the first step, else the done steps, every optional
step and the steps up to the first required one not done), `optional` (Your existing music), `blocked` with `blocked_text`
(Continue is off: a required step not done, and why) and `continue_filled` (Continue is the screen's filled button: not
blocked and, on an optional step, done) and `card_tone` (the frame of the step's card: `good` once the thing itself is set
up, as the music folder, a watched import folder and a connected Spotify; else `default`: a step still to do is not wrong,
so Setup's Spotify card stays `default` where Settings' is `problem`). The Programs step's `done` reads the engine's own `which` (the three programs), not
`setup_check_tools`. `spotify` is `downloads_view`'s `spotify` (the Spotify step's `done` reads its `state`; Setup's Client ID form shows while `spotify_app` is false) and `spotify_parts` Setup's Spotify line as pieces
(`text`, `strong`). The cases are in the same file (`setup_steps_*` from the status's facts, `setup_spotify_*`,
`tool_rows_fix_*`).

The login the account panel offers (V6.11, second half; `login find`, the sign-in): `find_logins` adds `offer` (a
`LoginOffer`: `kind` `found`/`none`/`unreadable`, the browser and profile, `searched`, `needs_full_disk_access` (an
unreadable Safari: only the person can give the access, so the panel's button opens System Settings) and its words
`text` and `hint_text`: what Use it does for a found login, what Sign in does for a none offer, what to do about a shut
one) and `menu` (one `LoginChoice` per browser and profile, the default browser first, each with the `offer` that picking it
makes). `DownloadsAccount.unreadable` is the `unreadable` offer while the state is `unreadable`. A `SignInPhase` event
carries `text` (what the panel says meanwhile), `hint_text` and `offer` (the `none` offer for its browser, what the
panel offers if the sign-in ends without a login). The keychain warning is no part of an offer: an offer is a copy
made before the check that makes macOS ask, so `DownloadsView.keychain_text` carries it, by Chromium browser (`chrome`,
`brave`, `edge`), rebuilt at every `downloads_view` from the saved checks: a browser with a saved check has no entry
(Safari and Firefox never have one). The window reads `keychain_text[offer.browser]`. `DownloadsAccount` also carries
the figures of its gain card: `plan_text`, `gain_with_kbps`, `gain_without_kbps` and `gain_without_share` (the free
bar's width as a whole percent). `AccountCheck.tone` is `good`, `warn` (no Premium or Go+) or `problem`; `AccountSaved.unreadable` is the Full Disk Access offer after Safari's cookies could not
be read. The cases are `login_offer`,
`login_menu`, `sign_in_phase` and `check_tone` of the same case file.

Buttons (V6.1/V6.2): an answer that offers buttons carries a list of `Action` (`hub/actions.py` builds it; the rules of
every list are in the shape's docstring, `shapes/common.py`). `id` is the closed `ActionId`, the catalogue method the
button calls; `command` is the line a person types for the same thing (`catalog.typed`, quoted for a shell). Lists stand
on an answer, never on a list's rows: a row's menu has its own facts (`removal`, `track_link`, `in_todo`). What a list
says depends on the songs' records and files, the To-do list and the stopped batch, so it is read again with
`filesVersion`, as the answer it sits on; `blocked` can also follow rekordbox, of which no event tells, so a page that
draws a `blocked` button asks again when the window gets focus. `Library.actions` is empty while neither the view's rows
nor its "Also in this folder" hold a file (`has_any_file`, the files `--all --in <view>` acts on; `has_files` speaks
of the rows alone), and for a view that is `gone` or an empty library; else it is one button: `batch_resume` ("Resume · 3 left", the
batch of `aiff_stopped`) while a `library:*` batch is stopped, otherwise `make_aiff` ("Make AIFF…", `aiff convert --all`
with the view as `--in`); never `primary`, never `blocked`. Its cases are `library_actions_*` of the Library's case file.
`TrackDetail.actions` (`actions.track_actions`), each there only when it makes sense for the song, in this order:
`convert` or `rename` (no `decision`, the file is there, and `aiff` has an action or waits for a reason its card
explains; a `rename` is always `primary`, and a `convert` is but for a lossy file the CDJs accept, which is not and
stands after `todo`; `blocked_text` says why it can't
run, an open rekordbox blocking `rename` alone), `todo` (no `decision`, `in_todo`, and no AIFF step for a file the CDJs
refuse), `search_candidates` ("Wrong song?", or "Find a version" and `primary` for a song without a file; none while the
file waits as missing), `add_bought_file` (the song isn't lossless and no lossless version waits; for a missing file
while Download again is its action; `PATH` stands for the file), `show_in_finder` (To-do's Other, with its file; `primary` when no other button is and no `decision` stands),
`hide` (hidden: "Unhide"; else "Hide" for a song with a To-do group of its own, `views.own_group`, and no open
rekordbox check). While a `decision`
stands none is `primary`: its foot is the filled button. Cases: `track_actions_*` and `aiff_blocked_*`.
The command line's page prints a button's words (without a trailing "…"), what it does, why it is blocked and its command
("Action", "What it does", "Blocked", "Command"); `id` and `primary` only with `--verbose`.

A better version's decision (V6.3, `views.upgrade_ways`) is two named fields of the `upgrade` block, not a list, since its
buttons differ in an argument. `ways` (`UpgradeWays`) is the "In rekordbox" card: both ways (`same_track`, `new_track`;
`choice`, `way` the one that runs before a pick, Same track with a choice) exactly when `swap_safe && swap_possible`, but
for a `new_aiff` upgrade on a Mac without rekordbox, which offers only Same track (the clean AIFF, `title_text` "The new
file"). Each `option` says its `label`, `summary_text`, `outcomes`, `recommended` and its `button` ("Replace with
lossless" / "Replace with the better version", `upgrade apply <song> --way …`; never `blocked`, rekordbox being open is
said by the job). `reason_text` says why Same track isn't offered; `tip_text` is "Quit rekordbox before you replace"
where a rekordbox write follows and no outcome says it. `discard` (`upgrade discard <song>`) is there whatever the ways
say. The cases are `ways_*` of `todo.json`.
