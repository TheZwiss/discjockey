# Discjockey for AI agents

You are an AI agent (Claude Code, Codex, a ChatGPT agent or similar) and a person has pointed you at Discjockey on
their Mac. This file is everything you need to use it well without reading its source code. It is written for version
1.5.0; the program tells you its own version (`where --json`, `data.version`).

Start here:

1. Find the program (below) and run `discjockey help --json`: every command, with its flags, usage and an example.
2. Run `discjockey status --ready --json` or `discjockey doctor --json` to see where the library stands.
3. Read [Safety rules](#safety-rules) before you change anything. The short version: look first, show the person the
   plan, change things only when they said yes, and never start a sync or a download on your own.

## What Discjockey is

Discjockey keeps a DJ's lossless music library in step with their playlists on Spotify, Qobuz, SoundCloud and YouTube
Music. Each playlist is a folder in the library; a track that sits in several playlists is downloaded once. It looks for
the best version of every song (Qobuz as 16-bit AIFF first, then the artist's own file, a premium stream, a free
stream), measures each file's spectrum to tell real lossless from lossy and "fake lossless", names files
`Artist - Title`, and swaps in better versions later without losing the cue points the person set in rekordbox. It
**never deletes a music file permanently**: a file it replaces moves to `Superseded/`, and a file leaves only to the macOS Trash when the person picks Move to Trash.

The things you will meet:

- **The music folder** (suggested `~/Music/Discjockey`, the person chose it in Setup, it may be on an external
  drive): `playlists.txt` (one playlist per line, `Name = link`, the line further up wins when a song is in several, `#`
  switches a line off), `Library/<Folder>/` (verified lossless files and files the person bought),
  `Library/<Folder>/not_lossless/` (the best version found when Qobuz had none), `Superseded/<Folder>/` (replaced
  files), `Upgrades ready/<Folder>/` (better versions found for lossy files, parked until decided), and the hidden
  `.discjockey/` with `library.db` (Discjockey's records), `reports/`, `not_lossless.md` and
  `rekordbox/backups/`.
- **The support folder** `~/Library/Application Support/Discjockey/`: logins, `settings.json`, `config.json` (names
  the music folder), the programs Discjockey downloaded. Per Mac, not per library.
- **rekordbox's library** (`master.db`, encrypted, plus the analysis files that hold beat grids): the person's DJ
  software. Discjockey writes it only in three steps (Same track, Convert to AIFF, Give it its clean name), only
  while rekordbox is closed, always after a backup.
- **Songs and files.** A *song* is a library entry with a key (a bare Spotify id, `qobuz:…`, `soundcloud:…`,
  `youtube_music:…`, or `local:<n>` for the person's own music). Most commands take a song key or the path of its file.
- **Collections.** A view of the library: `all`, `unlisted` (songs in no playlist), `playlist:<folder>` or
  `folder:<path>` (a watched folder). Every `--in` flag takes one.
- **Quality verdicts:** lossless, good lossy, weak ("audibly weak"), fake ("fake lossless"), and not found.
- **To-do groups** (the keys of `todo list`): `rekordbox_check`, `missing_file`, `same_song`, `duplicate`,
  `upgrade_ready`, `cdj`, `not_found`, `weak`, `good_lossy`, `fake`, `other`.
- **Upgrades.** Same track keeps the rekordbox track, its cues, loops, beat grid, playlists and history, and needs
  rekordbox closed. New track puts the better file in as a new entry (the old file moves to `Superseded/`).
  `upgrade apply --all` is Same track only; name songs to add them as new tracks.
- **Batches.** Changes to files come in logged batches that can be undone: `aiff:<n>` (Same track, Convert, clean
  names; one rekordbox backup each) and `moves:<n>` (files moved: a tidy-up,
  a folder rename, or the move a playlist change asks for).
- **Checks in rekordbox.** After a file changed, the person has to look at it in rekordbox (reload tags, relocate,
  rebuild a USB stick). `check list` lists them; `check done` clears them once the person did it.

## Finding and running the program

One program, two homes. Both are the same engine:

- **Installed app:** `/Applications/Discjockey.app/Contents/MacOS/Discjockey`. Any argument you give it goes to the
  command line, except `--check-tools`, `--self-test`, `app open` and a Finder start. With no argument from a shell it
  prints the short help and exits (a window never opens on a probe).
- **A checkout of the code:** `bin/discjockey` (it runs `uv sync` first).

`discjockey` in the rest of this file stands for the full path of whichever you use (`where --json` prints it as
`data.command`, and every `next[].run` and `person_steps[].then` the program prints begins with it). `where --json` also
says which folders this process works on: `data.music.path`, `data.support`, `data.rekordbox`, `data.not_lossless`
(the buy list, or null), `data.jobs_running`, `data.windows_open`. Run `where --json` before anything else.

`help --json` is the index. `help <noun> [<verb>] --json` describes one command and adds its `data_schema` (the shape
of `data`, with a meaning for each field) and its `dry_run_schema`. `<noun> --help` is the same as `help <noun>`.
`discjockey app open` opens the window on the person's screen; do it only when the person wants the window.

A person who wants to type just `discjockey` runs `discjockey app install-command` (`--dry-run` first; `--dir` for
another folder than `~/.local/bin`). Agents never need it: use the full path.

## The contract

Every command follows the same rules, so you can drive all of them the same way.

- **Grammar:** `discjockey <noun> <verb> [ids] [flags]`. `--json`, `--jsonl`, `--verbose`, `--no-color`, `--wait`,
  `--detach` and `--wait-busy` stand anywhere on the line. A flag a command does not take is a usage error, never
  ignored. A command never prompts: confirmations are flags. The one exception is a password: `login qobuz --email E
  --password-stdin` asks for it at a hidden prompt (on stderr) when it runs in a person's Terminal, else reads all of
  standard input; it is never a word of the line. Always add `--json`.
- **`--dry-run`** shows what a command that changes things would do (`help` lists it in `flags`, and `dry_run` is
  true). `--yes` is the window's confirmation, taken only by the commands whose `needs_yes` is true
  (`upgrade discard`, `track undo`, `batch undo`, `folder remove`, `missing dont-want`, `track trash`, `rekordbox restore`,
  `version reject`, `login sign-out`, `tools rollback`, `setup music`): without it
  they answer `refused` / `needs_yes` with what they would do (`message` is the question the window asks, where it asks
  one), and its `next` is the line you typed (paging and output
  flags left out) plus `--yes`, where the line could reach other songs by then (`--all`, `--rows`, or a typed song the
  dry run skips) with the dry run's `data.ids` in their place; a line that reads standard input names no `next`, the caller supplies that again. Any
  other command answers `bad_args` to the flag.
- **`discjockey call <method> [--args <json|->]`** sends a bridge method the window's own payload, through the same
  refusals as the noun-verb command. `help --json` lists the methods in `data.call_methods`. Prefer the noun-verb
  commands; `call` is for a method that has none. It refuses the three methods only the window can run (the folder
  picker `pick_folder`, `quit`, `retry_music_folder`) and any secret in `--args` (`--password-stdin` is how a
  person sends one).
- **Choosing songs.** A command that acts on songs takes `TRACK…` (keys or file paths), `-` (keys on standard input),
  `--all` (the command's own "all" list), `--rows` (every song of the list the flags describe) or, for `check done`,
  `--batch aiff:N`. `--rows` is read from `--in COLLECTION` (`all`, `unlisted`, `playlist:<folder>`, `folder:<path>`),
  `--todo GROUP`, `--search WORDS` and `--quality QUALITY` (Library: `all`, `lossless`, `good_lossy`, `weak`, `fake`,
  `upgrade_ready`). A flag a list does not take is `bad_args`. `library list` also takes `--sort` (`artist`, `title`,
  `length`, `source`, `quality`, `added`, `order`, `folder`; a `-` in front reverses it).
- **Typed ids** keep a number from meaning two things: `aiff:3` and `moves:3` are different batches; `job:<8 hex>` or
  `current`; `report:<YYYY-MM-DD_HHMMSS>` or `last`; `plan:<12 hex>`; `folder:<path>`; `playlist:<folder>`;
  `file:<n>`. A bare path where a song is meant is looked up for you.
- **The answer.** With `--json`, stdout holds exactly one object, for a usage error and a crash too. Without it the
  answer is a text page, and notices and problems go to stderr. The keys, in this order:
  - `v` (1), `command`, `outcome`, `reason`, `message` (words for the person);
  - `data`: the answer of the command's bridge method minus `ok`, plus what the command line adds (a dry run's
    `plan_id`, a batch's `batch_id`, the counts of `check done`; `shapes.CLI_DATA`). `help <command> --json` prints its
    `data_schema` (and `dry_run_schema`), which fits the `data` printed;
  - `page`: `null`, or for a long list `{list, offset, limit, total, next_offset}`. `--limit N` (default 200, `0` =
    all) and `--offset N` cut the one list `help --json` names as the command's `pages` (`batch list`, `history`,
    `library list`, `library superseded`, `rekordbox match`, `report list`; for a command that changes things, the
    list of its `--dry-run`: `tidy run` and `batch undo` page `rows`, the `playlist` changes `tidy.rows`); other
    commands are never paged. A page of a dry run leaves its plan whole (`plan_id` holds every item), and its `items`
    list keeps the entries of the page's rows. A command that changes things refuses `--limit` and `--offset` on a
    real run (`bad_args`, `usage`), so a count never reads as "do this many"; `batch undo` without `--yes` takes them,
    as its answer is the dry run. Read until `next_offset` is null;
  - `next`: commands to run next (`{run, why}`);
  - `person_steps`: what only the person can do, `{id, say, then}`. `then` is the command to run afterwards, or `null`
    for the same command again. Every `next[].run` and every `then` starts with this program's path, in the answer
    you are given. A job's stored answer, shown inside `data.result` of `job show`, keeps its lines path-less
    (`sync read`, `check done t1`): put the program in front yourself (the command line adds it to the top-level
    envelope only);
  - `recovered` (always a list: what a recovery of an earlier crash put right), `job`, `as_of` (`{scanned_at,
    read_at}`: when the index was last scanned and the playlists last read, from the stored records; both `null`
    without a music folder; an answer is only as fresh as these), `sandbox` (always `null` in this version).
- **Outcome and exit code:** 0 `ok`, 1 `failed`, 2 `bad_args`, 3 `busy`, 4 `needs_person`, 5 `stopped`, 6 `partial`,
  7 `refused`, 8 `running`. `reason` is one word of a closed list (`discjockey/hub/outcomes.py`, in a checkout; each
  command's `reasons` in `help --json` says which it answers with). Read `reason` and `message`, not just the exit
  code. `partial` is not `ok`: some songs were done and others skipped or failed; the rows are in `data.results`.
- **Jobs.** Commands that change the library, and reads that can take minutes (`playlist check`), run in a worker
  process that outlives the command. The first stderr line is `Job job:… started (follow: <path> job follow job:…)`,
  so a killed call still has the id. How a command that starts a job waits: `--detach` answers `ok` (exit 0, `job`
  set) once the job runs, or the job's own answer when it already ended (a `busy` too); `--wait S` answers the job's
  own envelope, or `running` (exit 8, with the progress and any `person_steps`) after S seconds while the job goes on;
  with no flag a terminal follows to the end and anything else waits 90 s. `job list [--all]`, `job show <job|current>
  [--log]`, `job follow <job|current> [--jsonl] [--from-end]`, `job wait <job|current> [--wait S]` and `job stop
  <job|current> [--now]` work on any job from any process (`current` is the one running write job of this music
  folder). Ctrl-C in the command that started a job stops it safely, a second press a second later stops it at once. A
  `--jsonl` answer is one event per line, then the envelope.
- **Dry runs.** A `--dry-run` changes no byte of the music folder, the rekordbox folder, `settings.json` or
  `library.db`; it stores its plan (`<support>/plans/`), caches (`cache/`) and, when it is a read job (`aiff …
  --dry-run`), the job's own record (`jobs/`). Its answer has a `plan_id` (`sync plan` has one too; `tidy run
  --dry-run` with no files named lists the files and makes none). Then run the same line with `--plan <id>` instead of
  `--dry-run`: the run does the plan. The words that say what to run stay on the line: the songs again for `aiff …`
  and `upgrade apply`; a `playlist` change with its own `--files` answer; `sync run --plan <id>` with `--how-many N`
  or action ids (`sync run --dry-run` itself takes none of them); `tidy run --plan <id>` with no `--all` (file ids
  beside it name a subset). What the engine refuses in `sync run`, the `playlist` changes, `tidy run`, `batch undo
  moves:N` and `playlist add-liked` (no read yet, an id or plan that is no good, a version that is not the file's, a
  missing choice, a setting that is off) is answered before any job starts: no job record, no worker, no plan stored
  (`job` is null), and before `--yes` is asked for. A plan is refused when `--plan` comes with `--dry-run`
  (`bad_args`, `conflicting_flags`), when it is unknown or made by another command (or, for a `playlist` change, by
  another change: `bad_args`, `unknown_id`, the right dry run in `next`), and when it is more than a day old
  (`plan_expired`). When things moved since the plan, the run does only what still stands: what changed is not done
  and is listed (`data.skipped` with reason `changed`; for the upgrade phase the song's row is `waiting` / `changed`),
  what the plan had not seen is named in `data.new_since_plan` and left for the next run. A tidy-up or a `playlist`
  change that leaves something out answers `partial`. When nothing of the plan stands the answer is `refused` /
  `changed` (a tidy-up, the upgrade phase), or `refused` / `version_changed` when `playlists.txt` itself changed (its
  `next` is the dry run to repeat). On the aiff commands: `--rows` and `rename --all` with no song, and a plan of a
  clean library, are `ok` with `total` 0; `aiff convert --all` on a clean library is `refused`; a dry run with more
  than 50 own files whose facts are unread is `refused` (`facts_missing`, next `library facts`; up to 50 are read in
  memory and never stored, in the window too; past 50 the window plans on the stored facts and never refuses).
  `--if-rev EXPECT` is taken by the single-song writes (`upgrade apply`, `upgrade discard`, `track hide|unhide`,
  `version add-file`, `version reject`, `version use`): they refuse with `rev_changed` when the song changed since you read it (the
  dry runs of `version add-file`, `version reject` and `version use` give the `rev` to use; `track hide` takes it with one song only).
  The `playlist` changes take `--if-version VERSION` (below). A dry run refuses both guards (`conflicting_flags`).
- **Locks and `busy`.** One writer at a time: a write command takes the library lock like the window does. Another
  Discjockey job, a window's job or a terminal run holding it answers `busy` (exit 3, reasons `library_lock`,
  `console`, `sync_running`, `rekordbox_lock`, `support_lock`). Wait and try again, or add
  `--wait-busy S` to wait up to S seconds for it. Never remove a lock file.
- **Reading is safe.** Reads (`writes: false`) take no library lock and change nothing. Some read the stored records
  only; `track show` and `track spectrum` and `rekordbox preview` read one file (a few seconds).

`help --json` layout: `data` is `{command, version, global_flags: [{flag, says}], commands: [...], call_methods:
[...]}`. Each command has: `command` (`rekordbox status`), `kind` (`R` read, `RJ` read that may run as a job, `J`
write job, `J-control` stops a job, `B` brief save, `words` for `help`, `where`, `app open`, `call` and the `job`
words, rows that also carry `says`, one line on what the word does), `writes`, `job` (runs as a job), `args`
(`{name, word, positional, many, required, type, id}`: what the person types; `word` is the form of a positional
(`aiff:N`, `on|off`, `FOLDER`) or the flag, `id` the id kind a value is read as, else `null`; a command that selects
songs has `track_ids` not required: `songs` lists the ways), `songs` (`["TRACK...", "-", "--all", "--rows",
"--batch"]`, each only where the command has it; empty for a command that selects none), `flags` (the ones beside the
arguments: the selection words `--all`, `--rows`, `--in`, `--todo`, `--search`, `--quality` on a command that takes
songs, `--auto-upgrade-only`, `--dry-run`, `--yes`, `--limit`, `--offset`), `flag_values` (the word of the value of
each flag that takes one: `{"--in": "COLLECTION", "--way": "same-track|new-track"}`), `required_flags` (flags the
command cannot run without), `needs_yes`, `dry_run`, `locks`, `methods` (the bridge methods it runs, `call`'s
names), `dry_run_method`, `reasons` (the `reason`s the command line and the catalogue know the command answers
with; an engine rule may still answer `refused` or `failed` with a reason of its own, `facts_missing` or an
eligibility reason, always one word of the closed list), `example` and `usage` (`(TRACK... | - | --all | --rows)` is
the songs, `[--in COLLECTION]` a flag with its value, a flag without brackets one the command cannot run without; a command
whose services take different words has one form per set of services, `login sign-in youtube|soundcloud --browser BROWSER
[--profile PROFILE] or login sign-in spotify`, and `args`/`required_flags` then call a flag required only where every form does).
`locks` tells you what a command takes: `library`, `support`, `rekordbox_w` (it writes rekordbox's library: rekordbox
must be closed), `rekordbox_r`, `scan` (`sync read`: the library lock for a moment, only when it is free).

## Safety rules

An agent's command counts as the person starting it, so everything Discjockey promises the person holds for you too:
it never deletes a file permanently (a replaced file moves to `Superseded/`; a file leaves only to the macOS Trash, on the person's pick), writes rekordbox's library only while rekordbox is
closed, takes a backup first, can be undone, and takes the library lock like the window. On top of that, you:

1. **Look, show, then change.** For every command with `writes: true` that has `dry_run: true`, run `--dry-run`
   first, tell the person in plain words what it would do (counts, the songs, what goes to `Superseded/`, whether
   rekordbox must be closed), and run it only when they said yes to that. Then run the same line with `--plan <id>`.
   A command that changes things and has no dry run (`check done`, `library scan`, `settings set auto-upgrade`,
   `settings set read-liked-music`, `limits seen`, `setup skip-import`, `sync scope on|off`, `library favourites …`,
   `folder crates …`, `tools update`, `tools rollback`, `sync read`, `import run`,
   `playlist add-liked`, `batch resume`, `track hide`, `track unhide`, `track never`, `track download`,
   `question answer`, `login check`, `login sign-out`, `login skip`, `login use`, `login sign-in`, `login qobuz`,
   `login spotify`) is for a request that names it.
2. **Never start a sync or a download on your own.** The sync downloads from Qobuz, which has a daily limit that
   Discjockey paces on purpose (60 tracks a day by default, a third of yesterday's unused amount carries over, a pause
   after 3 failed requests in a row), and Qobuz's terms do not allow downloading with streamrip, so the person carries
   the account risk. Only the person decides to spend that. `sync plan`, `sync run --dry-run`, `sync scope show`,
   `limits show` and `missing download --dry-run` are free to run, and `sync read` when the person wants a fresh plan
   (it reads their playlists from the services, with their logins where a service needs one, downloads nothing and
   uses no Qobuz quota). A real `sync run`, any loop that retries a failing login or download, and a saved limit or a
   higher limit for today (`limits set qobuz N [--extra-today N]`: `--dry-run` shows what it would do and is free)
   are not yours to start: save a limit only when the person names it. Run `sync run` only when the person said yes to that run after you showed them the dry
   run (how many downloads, `data.estimate`, `data.presets`). `missing download` itself only queues the song for the
   person's next sync.
3. **rekordbox must be closed** for a step that writes its library (`locks` has `rekordbox_w`: `aiff convert`, `aiff
   rename`, `upgrade apply`, `track undo`, `batch undo aiff:N`, `batch resume`, `rekordbox restore`). When it is open
   the answer is `needs_person` with the reason `rekordbox_open` and a person step "Quit rekordbox, then tell me to
   carry on". Relay it, wait for the person, run the same command again. **Never quit or kill rekordbox yourself**: it
   may hold unsaved work or a track on a deck. If rekordbox is opened while a step runs, Discjockey rolls the track in
   work back and stops the batch. `sync run` never stops for it: with rekordbox open the sync downloads as usual and
   its upgrade phase leaves the upgrades waiting (it says "N upgrades wait for rekordbox to be closed", which is no
   error; `sync run --auto-upgrade-only` answers `ok` and lists each as `waiting` / `rekordbox_open`); they go in at
   the next sync with rekordbox closed, or when you run `upgrade apply`. `tidy run`, `batch undo moves:N` and the
   `playlist` changes do not write rekordbox's library, but rekordbox may show a file they moved as missing until the
   person uses its Relocate (it finds files by name): say so.
4. **Never touch music files by hand.** No deleting, moving, renaming or re-tagging in the music folder (`Library/`,
   `Superseded/`, `Upgrades ready/`) or in a watched folder, whatever the file looks like: Discjockey's records know
   where every file is, and rekordbox finds files by name. Every file change goes through a command (convert, rename,
   upgrade, tidy-up, playlist change) so it is logged and undoable. Files in `Superseded/` are the person's to delete,
   once rekordbox no longer points at them (`library superseded` and `rekordbox match` say which); you only report
   them. The commands that take a file away are `track trash` (the song's file goes to the macOS Trash through Finder, so
   Finder's Put Back returns it; never a permanent delete; the song is forgotten and a playlist song is never
   downloaded again) and `upgrade discard` (deletes the parked better version in `Upgrades ready/`, which the person
   chose to throw away). Each needs `--yes` from the person, after you showed them the dry run (for `track trash` its
   files and its rekordbox note). The first time, macOS asks the person to let Discjockey control Finder: if the
   answer is `finder_refused`, relay its `step:allow_finder` and wait.
5. **Never edit Discjockey's or rekordbox's records by hand:** not `.discjockey/library.db` (its layout changes between
   versions and a job may hold it), not `settings.json`, `config.json` or the logins in the support folder, not
   rekordbox's `master.db` or its analysis files (`USBANLZ`). Use the commands. rekordbox deletes the analysis files
   of tracks removed from its collection: never advise "remove from collection" to fix a missing track; Discjockey's
   `rekordbox backups` (copies of master.db and the analysis files of tracks a batch changed) exist for that.
   The one file the person edits by hand is `playlists.txt`, and you change it with the `playlist` commands (see below).
6. **`person_steps` are for the person.** Say them in your words, wait until the person says they did them, then run
   `then` (or the same command again when it is `null`). Run `check done` only after the person has looked in
   rekordbox; it clears their to-do, it is not a way to make the list shorter.
7. **One writer at a time.** If a command answers `busy`, `job list` shows what holds the library; wait for it or use
   `--wait-busy S`. Do not start a second write command next to a running job. A job the window runs holds the library lock too.
8. **No secrets through you.** Passwords, API keys and the macOS keychain are the person's. Logins are the person's: `login sign-in`
   opens the page in their browser and waits for them. The person signs in to Qobuz in the window, or runs `login qobuz
   --email E --password-stdin` in their own Terminal and types the password at its hidden prompt; you never ask for the
   password and never write it anywhere (not in a file, not on a command line, not in your answer). `login sign-in
   spotify` opens their browser too (it takes no `--browser`: the usage form for Spotify is `login sign-in spotify`
   alone). A `needs_person` with `keychain`, `folder_access`, `full_disk_access` or `browser_sign_in` is a question
   only they can answer. `call` refuses a secret in `--args`. A line that carries a password (`--password=…`) is a usage
   error whose `next` is the same `login qobuz --email E` line with `--password-stdin`: the program never repeats a
   word of the password.
9. **Undo and backups.** Every batch can be undone (`history` and `batch list` name the undo; run its `--dry-run`
   first). `rekordbox restore <backup>` puts the whole rekordbox library back as one of the backups holds it and drops
   every change the person made in rekordbox since: only with their go, after `--dry-run`, and say so. Discjockey
   saves the current library first and prints its name. Undo replaces made after that backup first (`batch undo`),
   or those tracks point at files in `Superseded/`.
10. **Report outcomes as they are.** `partial`, `refused`, `running` and `needs_person` are not success. Say what was
    done, what was skipped and why (`data.results[].state` and `reason`), and what is left.

**`playlists.txt`** is the one file the README tells the person to edit by hand. You change it with the `playlist`
commands, never by writing the file: they check names and links, keep the file as it was for the undo `history`
offers, ask what to do with files, and refuse when the file changed since you read it (`--if-version`). `playlist edit
--file PATH` replaces the whole list by a file you made in a scratch folder. Know what a change does: the name on the
left is the folder in `Library/` (files already there stay, new downloads go to the new name), the order is the
priority (only new downloads follow a new order; moving existing files is a tidy-up, `tidy run`), and a link must be
one `playlist check <link>` can read. Run `playlist check <link>` before you add a link.

## Task map

Each row gives the command (see `help <command> --json` for its flags, `data_schema` and example). **W** marks a
command that writes (needs the person's go, dry run first where the command has one). Everything else only reads.

### Get the library gig-ready

| To do | Run |
|---|---|
| One sentence: ready for a gig or not, and the problems a gig depends on, each with what to do | `status --ready` |
| Everything that is wrong, with the next step for each (setup, programs, logins, folder access, rekordbox, locks, lost jobs, records, drives that are not connected, downloads paused today, files out of place, `Superseded/`, rekordbox tracks on missing files, stopped batches, open rekordbox checks, files CDJs won't play well, songs without a file, better versions waiting) | `doctor` |
| The to-do list (what the window's To-do page shows); narrow with `--group fake,weak`, add `--hidden` | `todo list [--group G[,G…]] [--hidden]` |
| Better versions waiting | `upgrade list` |
| **W** Put better versions in (Same track for the same edit, or `--way new-track` for a different edit) | `upgrade apply (TRACK… \| --all \| --rows) [--way same-track\|new-track] --dry-run`, then with `--plan plan:ID` |
| **W** Throw a waiting better version away (deletes the parked file; needs `--yes`) | `upgrade discard (TRACK… \| --rows) --dry-run`, then `--yes` |
| Files CDJs refuse or stutter on (MP3/AAC above 320 kbps or 48 kHz, Opus, Vorbis, WMA, AC-3, WavPack, APE, TTA, lossless that is not 16 or 24 bit or is above 96 kHz or below 44.1 kHz) | `todo list --group cdj` |
| **W** Make files AIFF (16-bit/44.1 kHz, tags and cover kept, original to `Superseded/`); `--all` takes every lossless file of `--in COLLECTION`, `--todo cdj` the CDJ group; a lossy file only joins when named or through the CDJ group | `aiff convert (TRACK… \| --all \| --rows) [--in C] [--todo G] --dry-run`, then `--plan plan:ID` |
| **W** Give a clean AIFF that is named wrongly its clean name (`Artist - Title.aiff`; only the name changes) | `aiff rename (TRACK… \| --all \| --rows) --dry-run`, then `--plan plan:ID` |
| **W** Hide songs from the to-do list, or show them again (nothing moves or downloads) | `track hide TRACK…` / `track unhide TRACK…` (also `-` or `--rows`) |
| **W** Add a file the person bought as a song's file (copied, never moved; FLAC and MP3 become AIFF; a better version waiting for the song is deleted, `data.parked` of the dry run) | `version add-file TRACK PATH --dry-run`, then without |
| **W** None of these: the current file goes to `Superseded/` and the next sync searches again (needs `--yes`; refused for a song no sync would search for: in no playlist (your own files), on Never download (`track download TRACK` first), only in switched-off playlists (`playlist enable` first) or left out on the Sync page, its playlists or `kind:retry` (`sync scope on` first); `data.confirm` is the question) | `version reject TRACK --dry-run`, then `--yes` |
| Other versions of a song from Qobuz, YouTube Music, SoundCloud and YouTube, the one you have first, each with its id (a read job; refused while a sync runs) | `version search TRACK` |
| 30 seconds of a version as a file to play (YouTube Music, SoundCloud, YouTube; not Qobuz) | `version preview TRACK cand:SOURCE:ID` |
| **W** Use a version a search found, or one at a link: it is downloaded, used only if its length fits (the song's; for a song of unknown length the one the version states; with neither, none is checked), and the current file goes to `Superseded/` | `version use TRACK cand:SOURCE:ID --dry-run`, then without (or `--link URL`) |
| What the person still has to check in rekordbox | `check list [--hidden]` |
| **W** Mark those checks done (only after the person did them) | `check done (TRACK… \| --all \| --batch aiff:N)` |
| Songs whose file is missing, with the day it went missing and where it was | `missing list [--hidden]` |
| **W** Ask Download again for them (the next sync downloads them, or puts a waiting better version in) | `missing download (TRACK… \| --all) --dry-run`, then without |
| **W** Don't want them: forget the song, its answers and the better version waiting in `Upgrades ready/` (final, no undo; a playlist song goes on Never download and is never downloaded again, `track download` brings it back; deletes no music file; needs `--yes`) | `missing dont-want (TRACK… \| --all) --dry-run`, then `--yes` |
| **W** Move songs' files to the macOS Trash and forget the songs (Finder's Put Back is the undo; a playlist song goes on Never download; rekordbox shows the file as missing until it is back; no `--all`; needs `--yes`) | `track trash (TRACK… \| --rows) --dry-run`, then `--yes` |
| rekordbox on this Mac: state, version, whether its library can be opened | `rekordbox status` |
| Does rekordbox match the files? (tracks on missing files, in `Superseded/`, on a drive that is not connected; files rekordbox lacks) | `rekordbox match [--in C]` |
| What Same track, Convert and Rename would do for one file, and what rekordbox holds for it | `rekordbox preview TRACK` (or `--path PATH`) |
| The backups of rekordbox's library | `rekordbox backups` |
| **W** Put a backup back | `rekordbox restore BACKUP --dry-run`, then `--yes` |

A song is a key or the old path of its missing file. The action of `missing` follows the song: a song in a playlist
downloads again, any other is forgotten (Don't want it; `missing remove` no longer exists and answers `bad_args`), and one it does not fit is skipped with its reason; the run ends `partial` (exit
6). When every song is skipped nothing is chosen, so no job is made: the answer is `ok` at once (exit 0), with or without
`--yes`, says the reason when all the songs share one, else "Nothing to forget: 2 songs are skipped." (the dry run's
words), and keeps each song's reason in `data.results` (`done` is empty): read the reasons, nothing was done.
`track trash` answers the same way when no named song can go (else "Nothing to move: 2 files are skipped."). `--all` is
the To-do group's list for that action. `upgrade discard` and `track undo` do the same when every named song is skipped
(`message` is the reason they share, else that there is nothing to do; `data.results` has each reason): Discard leaves a
song whose file is missing (use `missing download` or `missing dont-want`), and an undo leaves one whose folder or drive
isn't there.

Before a gig, USB sticks the person exported before a replace still play the old file: tell them to rebuild the stick in
rekordbox (Discjockey says so after a batch and never writes to sticks).

### See the library

| To do | Run |
|---|---|
| The collections (all, unlisted, playlists, folders) with their counts | `library collections` |
| Songs of a collection with quality, filter and sort | `library list [--in C] [--search Q] [--quality F] [--sort S]` |
| Find a song by artist and title words, or by file path | `track find WORDS…` / `track find --path PATH` |
| Everything about one song (the detail view the window shows) | `track show TRACK` |
| A file's spectrum (the measurement behind the quality verdict); `--which current\|upgrade` | `track spectrum TRACK` |
| What sits in `Superseded/`, with its size and whether rekordbox still points at it | `library superseded` |
| **W** Favourites: add, remove, or move one to place N (the order `library collections` lists; `add --to N` adds one right there) | `library favourites add\|remove C…`, `library favourites add\|move C --to N` |
| Read the library's files again (after files moved outside Discjockey) | **W** `library scan` |
| Read the facts of the person's own files (needed before big AIFF plans) | **W** `library facts [--dry-run]` |
| What changed, newest first (changes to `playlists.txt` too), and the command that undoes each (of the playlist changes only the newest one not yet undone offers one, and only while the file is as that change left it; running an undo closes that change, so the undos can be run newest first, one after the other) | `history [--since today\|yesterday\|3d\|12h\|2026-11-20]` |
| Past syncs: list, show one | `report list [--since …]`, `report show report:STAMP\|last` |
| Batches: list, show, carry on a stopped one, undo one | `batch list [--kind K]`, `batch show aiff:N\|moves:N`, **W** `batch resume aiff:N`, **W** `batch undo aiff:N\|moves:N --dry-run`, then `--yes` |
| **W** Undo what the last step did to a song | `track undo TRACK… --dry-run`, then `--yes` |
| Where a file, folder or report is: `--print` prints the path instead of opening Finder; use it | `open file TRACK --print`, `open folder all\|playlist:NAME\|folder:PATH --print`, `open report last\|not-lossless --print` |

`open url URL`, `open licences` and `open privacy-settings` also open things on the person's screen: add `--print` and
tell them instead.

### Sync

The sync reads the playlists, plans downloads, runs them and ends with the Auto-upgrade phase. The person decides it
(safety rule 2). The commands:

| To do | Run |
|---|---|
| The plan the Sync page shows (new, try again, download again, bought files, better versions to look for), narrowed with `--search WORDS`. It is made from the playlists as last read (`as_of.read_at`); `data.plan_id` names it | `sync plan` |
| **W** Read the playlists again from the services and store the read the plan comes from. Downloads nothing, uses no Qobuz quota; no dry run | `sync read` |
| What the sync leaves out (`playlist:<ref>`, `folder:<path>`, `kind:retry`, `kind:weekly`) | `sync scope show` |
| **W** Leave something out, or take it back; an item is `playlist:NAME` (the folder name), `folder:PATH`, `kind:retry` or `kind:weekly` (`sync scope show` prints each one's stored form, which types back too) | `sync scope off ITEM…` / `sync scope on ITEM…` |
| **W** Never download, and its undo: no sync downloads the song. One without a file leaves every sync; a playlist song that has its file keeps it and is only not downloaded again if that file is rejected or lost (a lossy file's upgrade checks go on). A song the plan downloads has no record yet: use the key `sync plan` shows | `track never TRACK…` / `track download TRACK…` |
| The whole plan with its plan id and what each `--how-many` would run (`data.presets`, `data.estimate`). It is `sync plan`'s answer and writes only the plan | `sync run --dry-run` |
| **W** Run the sync: the downloads the plan ticks, the checks, the conversions and, at the end, the upgrades | `sync run --plan plan:ID [--how-many 5\|10\|25\|50\|fits\|all\|N]`, or `sync run act:ID… --plan plan:ID` |
| **W** Only the sync's upgrade phase: Same track for the upgrades that need no decision. Reads no playlists, downloads nothing, but moves files and writes rekordbox | `sync run --auto-upgrade-only --dry-run`, then `--plan plan:ID` |
| What is used today and the daily limits; what another limit would do | `limits show [SERVICE]`, `limits set SERVICE N [--extra-today N] --dry-run` |
| **W** Save a daily limit (and, for today only, an extra; an omitted `--extra-today` keeps today's extra, `--extra-today 0` clears it); only when the person names it. A change is a line of `history` with its undo | `limits set SERVICE N [--extra-today N]` |
| **W** "Got it" on a service's warning signs: they stay listed for 14 days, no longer new. No dry run, no undo | `limits seen SERVICE` |

`sync run` needs a read: with none it is `refused` / `not_set_up` with `sync read` as its `next`, and no job starts
(`sync plan` and `sync run --dry-run` then answer with `plan_id` null). A real run reads the playlists again itself
and runs the actions of the plan that the line chose. With no `--how-many` and no ids it takes the plan's default
choice (`data.default_how_many`: `fits`, what today's Qobuz allowance leaves, when the plan has more downloads than
that, else `all`). `--how-many` is a number of downloads (the actions that are no download come with any number),
`fits` or `all` (every download of the plan); `act:ID…` (the ids in `data.groups[].actions[].id`, which need `--plan`)
run exactly those and do not go with `--how-many`. What the fresh plan has that your plan did not is in
`data.new_since_plan` and waits for the next sync. A plan with nothing to download still runs the upgrade phase.

A sync takes minutes to hours (Discjockey waits between Qobuz downloads): start it with `--detach`, then `job wait
current --wait S` or `job follow current`. The window shows it as "In the Terminal"; Stop safely there, or `job stop`,
ends it after the current step. `data` is `exit_code` (0, or 130 stopped), `report` (the report's path: `report show
last` reads it), `actions` (how many ran), `counts` (each report section with results), `failed[]` (each song that
failed, with its `text`), `batch_id` (`aiff:N`, the batch of the upgrades) and `new_since_plan`. The outcome is `ok`,
`partial` (exit 6: some songs failed, others did not), `failed` (exit 1: only errors) or `stopped` (exit 5); the steps
for rekordbox that follow the upgrades come in `person_steps`, as after `upgrade apply`.

The old sync is gone: `discjockey` with flags and no command word (`--dry-run`, `--yes`, `--limit N`, `--extra N`)
answers `bad_args` / `usage` and names `sync run` (`--extra N` is `limits set qobuz N --extra-today N`). `discjockey`
alone prints the short help.

### Playlists, and the files in their places

| To do | Run |
|---|---|
| The person's playlists: place, folder, link, on or off, and the file's `data.version` | `playlist list` |
| Whether a playlist link can be read, and what is in it, without adding it | `playlist check LINK` |
| **W** Add a playlist (at the end, or at a place counted from 1 at the top; `--off` adds it switched off) | `playlist add LINK [--folder F] [--at N] [--off] --dry-run`, then `--plan plan:ID` |
| **W** Take a playlist out of the list (its files stay) | `playlist remove P --dry-run`, then `--plan plan:ID` |
| **W** Give a playlist another folder name | `playlist rename P FOLDER --dry-run`, then `--plan plan:ID --files move\|leave` |
| **W** Put a playlist at another place (the order is the priority) | `playlist move P --to N --dry-run`, then `--plan plan:ID --files move\|leave` |
| **W** Switch a playlist on or off | `playlist enable P` / `playlist disable P`, each with `--dry-run` first |
| **W** Replace the whole list by the lines of a file | `playlist edit --file PATH --dry-run`, then `--plan plan:ID --files move\|leave` |
| **W** Add YouTube Music's Liked music (no dry run; `refused` `setting_off` while Settings' switch is off, `exists` when listed) | `playlist add-liked` |
| What a tidy-up would move (files out of the playlist order) | `tidy run --dry-run` |
| **W** Move files to where the playlist order puts them | `tidy run (--all [--with-yours] \| FILE…) --dry-run`, then `tidy run --plan plan:ID` |
| **W** Put a batch of moves back (needs `--yes`) | `batch undo moves:N --dry-run`, then `--yes` |
| **W** Import the files waiting in the watched folders, from where a Stop left off | `import run` |

`P` is the playlist's folder name (any case), `playlist:<folder>` or its link. `add` needs `--folder` unless `playlist
check LINK` has read the playlist, then its own name is taken; a short SoundCloud link only works after that check.
`edit --file` takes a path (a relative one counts from the folder you run in).

A change answers its dry run with what the window's preview shows (`data.headline`, `folders`, `tidy` with the files
it would put in another folder, `renames`, `new_downloads`, `problem`, `lines`: the list after the change) plus
`version`, `plan_id`, `items` (every folder rename and file move it offers, each with an id: `rename:<old folder>` or
`file:<n>`) and `next`: the line that makes the change, guarded by `--if-version <version>` (it is refused, `refused`
/ `version_changed` with `playlist list` as `next`, when `playlists.txt` changed in between). Run that line, or the
same line with `--plan <id>`, when the person said yes. A change is logged for `history`, which offers its undo.

When a change would put files in another folder (`rename`, `move`, `edit`), it is `refused` / `needs_choice` and
nothing is done until the line says what to do with them, and that is the person's choice: `--files move` renames the
chosen folders on disk and moves the chosen files (one `moves:N` batch each), `--files leave` only saves the list, and
the files that would have moved count as the person's own placement (`tidy run --with-yours` lists them later). The
refusal's `next` has both lines. To choose one by one, with `--files move`: `--rename OLD=NEW` or `--no-rename` for
the folder renames, `--move ID` or `--no-move ID` for the files (an id of `data.items`, a file's path, or `-` for ids
on standard input), and `--plan <id>` makes only what that dry run offered; a plan alone does not answer the question.
`data.batches[]` names each move batch (its `batch_id` is `moves:N`, the id `batch undo moves:N --dry-run` takes),
a move that failed is in the batch's `skipped`, and either makes the answer `partial` (the list is saved). A pick that
names no offer is `bad_args` / `unknown_id`.

`tidy run --dry-run` alone lists every file the playlist order would put elsewhere (`data.rows`: `key` `file:N`,
`from_path`, the folder it goes `to`, `ticked`, `yours`, `skip`) and makes no plan; its `next` has the dry runs that
do: `--all` (the files a tidy-up ticks) and, when there are some, `--all --with-yours` (also the files the person put
where they are). Name files instead with `file:N`, a file's path or `-`. `tidy run --plan plan:ID` moves the plan's
files that still stand, `--plan plan:ID file:N…` only those named; a file that is in place already, on an offline
drive, not where it was or whose name is taken is `skipped` with its reason (`partial`), and a run in which nothing
moves keeps no batch. `data` is `moved`, `skipped[]`, `batch_id` (`moves:N`, as `next`'s `batch undo
moves:N --dry-run` says it) and `new_since_plan` (files out of place now that the plan had not seen: left). `batch undo
moves:N` without `--yes` is `refused` / `needs_yes` and shows what it would put back (`data.moving`, `rows`); it is
`partial` when some file cannot go back, and a batch an undo put back already is refused. Moving files needs no
rekordbox lock (safety rule 3).

`import run` reads the new files of every watched folder, as the window's Continue import does (`folder add` starts
the first import). `data` is `files`, `own_songs`, `sound_checked`, `unreadable`, `left`, `stopped` and `link_note`.
While an import runs, every other write answers `busy` / `library_lock` (`data.holder` names the import).
`import status` says how the import stands, as the window's import card does: `state` (`running` while an import runs, in any
process; `stopped` when files wait after a Stop; `done` / `failed` only for the window's own last import, so never from the Terminal;
else `idle`), `state_text` (its line), `phase`, `share` (0..1), `waiting` and `can_continue` (`import run` is the next command).

### Folders, settings, setup

| To do | Run |
|---|---|
| The folders Discjockey watches for the person's own music | `folder list` |
| Whether an import runs, which phase, whether files wait for Continue import | `import status` |
| **W** Which of a watched folder's folders the sidebar shows: show, hide, or back to the folder's default | `folder crates show\|hide\|default PATH…` |
| What watching a folder would find, before adding it | `folder check PATH` |
| **W** Watch a folder (nothing is copied, moved, renamed or re-tagged) / stop watching one (needs `--yes`) | `folder add PATH --dry-run` / `folder remove folder:PATH --dry-run`, then `--yes` |
| What Settings holds; the Auto-upgrade switch; reading Liked music (needs a YouTube login) | `settings show`; **W** `settings set auto-upgrade on\|off`, `settings set read-liked-music on\|off` |
| The import's questions: is a file of the person's a song of their playlists? (the To-do answer for the group `same_song`: `todo list --group same_song`) | `question list` |
| **W** Answer one (yes links the file to the playlist song, no lets the next sync download it) | `question answer same:ID yes\|no` |
| Files of the person's that are the same song, in groups (the To-do answer for the group `duplicate`) | `duplicate list` |
| **W** Keep one file of a group (the other files go to `Superseded/`, with no undo) / keep every file | `duplicate keep dup:IDS file:N --dry-run`, then without `--dry-run` / `duplicate keep dup:IDS --all` |
| Download sources: state of each login (YouTube, SoundCloud, Qobuz and Spotify), browsers that hold one | `login list`, `login find SERVICE` |
| **W** Use the login a browser holds for YouTube Premium or SoundCloud Go+: Discjockey checks one song (macOS may ask the person about the browser's "Safe Storage") | `login use youtube\|soundcloud --browser B [--profile P]` |
| **W** Open the sign-in page in the person's browser and wait up to 10 minutes until they have signed in: tell them the `step:sign_in` words, then `job wait` | `login sign-in youtube\|soundcloud --browser B [--profile P]` |
| **W** Sign in to Qobuz with an e-mail address and a password: the person types the password at the hidden prompt of their own Terminal (a pipe sends it on stdin; never put it on the line or in a file) | `login qobuz --email E --password-stdin` |
| **W** Save the Client ID of the person's free Spotify app (`step:spotify_app` says how to make one); a Client ID that is already saved keeps the Spotify login, a new one removes it | `login spotify --client-id ID` |
| **W** Connect Spotify: opens the sign-in page in the person's browser and waits up to 5 minutes (tell them the `step:sign_in` words, then `job wait`) | `login sign-in spotify` |
| **W** Check a saved login again (Qobuz: one search, its daily limit is not used) | `login check qobuz\|youtube\|soundcloud` |
| **W** Sign out: Discjockey forgets the login, the browser stays signed in (needs `--yes`; a service with no saved login answers `ok` at once, asks nothing, makes no job and says "No YouTube Premium login was saved: nothing to sign out of.", with or without `--yes`; Qobuz has no sign-out here, `login skip qobuz` leaves it out) | `login sign-out youtube\|soundcloud\|spotify --yes` |
| **W** Leave Qobuz or Spotify out, as Setup's "I don't have Qobuz" and "I don't use Spotify" | `login skip qobuz\|spotify` |
| The programs Discjockey needs (ffmpeg, ffprobe, deno, yt-dlp) | `tools status` |
| **W** Get the newest yt-dlp (it comes from the internet, goes into the support folder only, and the next command uses it; `next` names the undo) / go back to the yt-dlp from before the last update (needs `--yes`; refused when there is none). One tools job at a time per support folder: another answers `busy` / `support_lock` | `tools update` / `tools rollback --yes` |
| What Setup still needs; whether a folder can be the music folder | `setup status`, `setup music PATH --dry-run` |
| **W** Choose the music folder (your music stays where it is; a relative PATH counts from the folder you run in). `--yes` is needed when the folder holds other files or replaces the one in use. An open window keeps showing the old library: the answer's person step asks to reopen it | `setup music PATH --yes` |
| **W** Count Setup's step "Your existing music" as done (add a folder of music later with `folder add`) | `setup skip-import` |
| This app's version, and whether a newer one is out (`--check` asks the internet) | `app info [--check]` |

`settings set auto-upgrade` changes whether every sync also moves files and writes rekordbox at its end: it is the
person's choice, never yours to flip for convenience. Every change of a setting that changes a value (the two
switches, a limit, `sync scope`) is a line of `history` (group `settings`) with the command that undoes it; only the
newest line of the group that is not undone yet offers its undo (and the undo you just ran, to redo it), and it needs
no `--if-version`: run the offered undos one after the other, newest first, to unwind several.

`question answer` and `duplicate keep` are the person's decisions too: ask, never pick for them (`recommended` and
`recommended_why` in a group of `duplicate list` are the window's hint, to show them). The ids are the ones the lists
print (`same:ID`, `dup:IDS`, `file:N`); an id that has gone stale (the question was answered, a file of the group moved
or went, the group was answered) is `refused` / `changed` with the list in `next`, and nothing was done.

### Jobs

`job list [--all]` (running first), `job show job:ID|current [--log]`, `job follow job:ID|current`, `job wait
job:ID|current [--wait S]`, `job stop job:ID|current [--now]` (a safe stop after the current step; `--now` at once).

## Worked examples

**1. "Which of my tracks will give trouble on the CDJs, and fix them."**

```
discjockey where --json                                   # which library is this? data.music.path
discjockey todo list --group cdj --json                   # the files, each with why ("AAC 420 kbps · CDJs stop at 320")
discjockey aiff convert --all --todo cdj --dry-run --json # data.plan, data.plan_id = "plan:…"
```

Tell the person what the plan says: how many files, which become AIFF, how much room it needs, that every original
goes to `Superseded/`, and that rekordbox must be closed for tracks that are in it. When they agree:

```
discjockey aiff convert --all --todo cdj --plan plan:0123456789ab --detach --json
discjockey job wait current --wait 120 --json             # exit 8 `running` while it goes on: wait again
```

The end answer lists `data.results` (one row per track) and `data.batch_id` (`aiff:12`). If rekordbox was open the
answer is `needs_person` (exit 4), `reason` `rekordbox_open`, person step `step:quit_rekordbox`: say it, wait for the
person, run the same line again. Afterwards tell them about the USB stick, and that `batch undo aiff:12 --dry-run` is
how it goes back.

**2. "Put in the better versions that are waiting."**

```
discjockey upgrade list --json                            # what is waiting, same edit or not
discjockey upgrade apply --all --dry-run --json           # Same track only; data.items, data.space, data.rekordbox, data.plan_id
discjockey upgrade apply --all --plan plan:0123456789ab --detach --json
discjockey job follow current                             # progress lines, then the answer
```

A different edit is never in `--all`: ask the person which songs to add as new tracks (`--way new-track` with the
songs named). The answer may have `person_steps` such as `step:reload_tag` ("In rekordbox, reload the tags of …") with
`then` `check done <tracks>`: tell the person, and run `then` only after they say they did it.

**3. "Is everything ready for Saturday?"**

```
discjockey status --ready --json    # data.ready_text: one sentence; data.ready[]: problems a gig depends on
discjockey doctor --json            # data.problems[] each with text, next[], person_steps[]
```

Report the sentence and the problems in your words. For each problem run its read-only `next` commands (for example
`rekordbox match`, `check list`, `missing list`), propose the fix, and do the fixes the person approves with the
dry-run flow above. Steps that are the person's (connect a drive, allow a folder in macOS, open rekordbox and have a
look) you hand over.

**4. "Bring my library up to date with my playlists."** The person has said they want the sync, not only a look.

```
discjockey sync read --json                               # reads the playlists (a job: exit 8 `running` after 90 s, then `job wait current`); data.read_id
discjockey sync run --dry-run --json                      # data.plan_id, data.presets, data.estimate, data.groups[].actions[]
```

Tell the person the plan in words: how many downloads, how many fit today's Qobuz allowance, the bought files, what
the upgrade phase will do, and that it takes a while. When they say yes to that run:

```
discjockey sync run --plan plan:0123456789ab --how-many fits --detach --json
discjockey job wait current --wait 120 --json             # exit 8 `running` while it goes on: wait again
```

The end answer has `data.counts`, `data.failed[]` (each song that failed, and why: `partial` is not success) and
`data.batch_id` (`aiff:7`, the upgrades; `batch show aiff:7`). The steps in rekordbox come in `person_steps`.

**5. "Rename the Hard_Bounce playlist's folder and move its files."**

```
discjockey playlist list --json                           # data.version, data.rows[].folder
discjockey playlist rename Hard_Bounce Hard_Bounce_2 --dry-run --json   # data.items, data.tidy, data.plan_id, next
```

Whether the files move is the person's choice: say how many would, and that rekordbox may show them as missing until
Relocate. When they chose to move them:

```
discjockey playlist rename Hard_Bounce Hard_Bounce_2 --files move --plan plan:0123456789ab --json
discjockey batch undo moves:5 --dry-run --json            # how it goes back; the batch number is in `batch list` and the next of the answer
```

## What still needs the window (version 1.5.0)

Only one thing is left that is in the window and has no command: **playing a track** in the window's player. Say so and
offer `discjockey app open`; do not work around it by touching files or records. Besides that, three bridge methods
stay the window's own and `call` refuses them: the macOS folder picker (`pick_folder`), `quit`, and `retry_music_folder` (it
reconnects the music folder and starts watching it; `setup music PATH` saves a folder and, when a window is open, its
person step asks the person to reopen it; `setup status` says how the folder stands). More commands may arrive in later
releases, so check `help --json` again after an update.

The old words are gone and answer `bad_args` with what to say instead: `upgrades` (say `upgrade …`), `upgrade undo`
(say `track undo`), `rekordbox checked` (say `check done`), `convert` and `rename` (say `aiff convert …` and
`aiff rename …`), `settings auto-upgrade` (say `settings set auto-upgrade on|off`; `settings show` reads), `update` (say
`tools update`), `setup` alone (say `setup status`, `login …` or `setup music`; those three stay commands).

## If you work on Discjockey's code

A command run by hand always sets `DISCJOCKEY_SUPPORT=<scratch folder>` and `DISCJOCKEY_REKORDBOX=<fixture folder or an
empty folder>`: without them it reads, and a job writes, the real library and the real rekordbox library. `where`
prints what a process resolved. A set but empty `DISCJOCKEY_REKORDBOX=` means "no rekordbox library". Never run a real
sync, upgrade or download while working on the code: it changes the library and counts against the Qobuz daily
limit. The binding rules for code changes are in [CLAUDE.md](CLAUDE.md), the developer notes in
[CONTRIBUTING.md](CONTRIBUTING.md). The shapes of every answer, with each field's meaning, are in
`discjockey/hub/shapes/` (`cli.py` holds the command line's own methods, `cli_first` included).

## Where to read more

- [docs/manual.md](docs/manual.md): the full user manual. Read it for how a feature behaves from the person's side
  (upgrades, AIFF, rekordbox, watched folders, limits).
- `help <command> --json` → `data_schema`: what each field of an answer means.
- [README.md](README.md): what Discjockey is, install, and what to tell your agent.
