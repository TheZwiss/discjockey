# Discjockey manual

The full user manual for [Discjockey](../README.md): what it does, how to install and set it up, and how every page
works. New here? The [README](../README.md) is the two-minute version; come back here when you want the details.

## Contents

- **Overview:** [Why Discjockey](#why-discjockey) · [How it works](#how-it-works) · [What you get](#what-you-get) ·
  [What you need](#what-you-need)
- **Getting started:** [Download](#download) · [Requirements](#requirements) · [Legal note](#legal-note) ·
  [Install and "Open Anyway"](#install-and-open-anyway) · [Updates](#updates) · [One-time setup](#one-time-setup)
- **Setting up:** [Settings](#settings) · [Where things live](#where-things-live) · [playlists.txt](#playliststxt)
- **Your music:** [Your existing music](#your-existing-music) · [Tidying up files](#tidying-up-files) ·
  [Daily use](#daily-use) · [The Library page](#the-library-page) · [Folders](#folders) ·
  [Reports and not_lossless.md](#reports-and-not_losslessmd)
- **Better files:** [Upgrades](#upgrades) · [Making files AIFF](#making-files-aiff) · [rekordbox](#rekordbox)
- **Trouble and risk:** [When something breaks](#when-something-breaks) · [Account risk](#account-risk) ·
  [Licence](#licence)


## Why Discjockey

You find music in streaming apps, but you play sets from files. Getting from one to the other by hand means looking
up every track, buying or downloading it, checking that the "lossless" file really is lossless, naming it, putting it
in the right folder and doing it all again every time a playlist changes. When a better version turns up later,
swapping it in usually costs you the cue points you set in rekordbox.

Discjockey does that work for you. Your playlists stay the place where you collect music; Discjockey makes the
library follow them.

## How it works

1. **Paste your playlist links.** Spotify, Qobuz, SoundCloud (sets and likes) and YouTube Music playlists. Each
   playlist becomes a folder in your library, and the order of the list decides where a track that sits in several
   playlists goes. It is downloaded once.
2. **Review the plan, then sync.** Before anything downloads, Discjockey shows what is new, what it will look for
   again and what left your playlists. You untick what should wait and choose how much to do today.
3. **It gets the best version it can find.** Every track is looked for on Qobuz first and saved as 16-bit AIFF. When
   Qobuz doesn't have it, Discjockey takes the next best source in this order: the artist's own file (SoundCloud's
   download button), a premium stream through your YouTube Premium or SoundCloud Go+ login, and only then a free stream.
4. **Every file is checked.** Discjockey measures each file's spectrum and tells real lossless apart from good lossy,
   audibly weak and "fake lossless" (a lossless file made from a lossy source). Files are named `Artist - Title`, and
   the comment tag says where each one came from, so you can see it in rekordbox.
5. **It keeps going.** Each sync adds what is new. Once a week it looks again for songs it couldn't find and for
   lossless versions of the files that aren't lossless yet. It never deletes a music file for good: anything it replaces
   is kept in `Superseded/`, and a file leaves only when you choose **Move to Trash**, which uses the macOS Trash.

<img src="readme/app-settings.png" alt="Settings: where your music comes from, best first: Qobuz lossless, the artist's own file, premium streams at about 256 kbps, free streams at about 130 kbps">

<sub><b>Settings</b> shows the order Discjockey tries for every song and which of your logins are working.</sub>

## What you get

### Review before anything downloads

The Sync page shows the whole plan: new downloads, missing songs looked for again, lossy files checked for a lossless
copy, songs you asked to download again and files you bought. Switch a playlist or folder off on the left, untick single tracks,
and pick how many downloads run today; the rest waits for the next sync.

<img src="readme/app-sync.png" alt="The Sync page: playlists with switches on the left, the plan with 228 tracks in five kinds in the middle, today's amount, the weekly checks and Start sync on the right">

### Every track, with its quality

The Library lists every track you have, by playlist, by folder or all at once, with its quality at a glance. Select one
to see its spectrum, where it came from and how it was found, and to listen to it in the window.

<img src="readme/app-library.png" alt="The Library: a playlist's tracks with their quality badges, and the details of a lossless track with its spectrum, player, format and source">

### Upgrades that keep your cues

When Discjockey later finds a lossless version of a lossy track, the To-do page lets you listen to both and shows
whether they are the same edit. When they are, the lossless audio takes the place of your file (any format, one track
or all of them at once) and rekordbox keeps your cue points, loops and beatgrid. With **Upgrade automatically when I
sync** on, which it is at first, the same-edit ones go in at the end of each sync while rekordbox is closed; a
different edit always waits for you. Not-found tracks come with buy links, and every replace can be undone until you
have checked it in rekordbox.

<img src="readme/app-todo.png" alt="The To-do page: upgrades ready, songs not found and weak versions, with an upgrade open on the right comparing the current file and the lossless one">

### Files that play on every player

Your own music keeps whatever format it has until you choose. Select a file in the Library and **Convert to AIFF** makes it
the format every CDJ plays and every download has (16-bit, 44.1 kHz), with clean tags and the name `Artist - Title`;
**Make AIFF…** does it for every lossless file in a view. rekordbox's tracks follow the new files with their cues,
playlists and history, your original goes to `Superseded/`, and every change can be undone. The To-do page also lists
the files CDJs won't play well, with **Convert all**.

### And more

<table>
  <tr>
    <td width="50%" valign="top"><img src="readme/app-sync-running.png" alt="A sync running: track 3 of 5 downloading from YouTube Music, with the steps search, download, check, convert and analyse"><br><sub><b>A sync you can follow</b>: each track's steps, what came in, and what needs you. Stopping is safe at any time.</sub></td>
    <td width="50%" valign="top"><img src="readme/app-playlists.png" alt="The Playlists page with ten playlists in priority order and the Tidy up files panel listing the files that would move"><br><sub><b>Playlists</b>: drag to set the priority. Tidy up moves files to where the order puts them, with a preview first and undo after.</sub></td>
  </tr>
  <tr>
    <td width="50%" valign="top"><img src="readme/app-library-folders.png" alt="The Library showing a watched folder of the user's own music with its subfolders as crates"><br><sub><b>Music you already have</b>: watch your existing folders. Discjockey reads them where they are, never downloads a song you already own, and points out duplicates.</sub></td>
    <td width="50%" valign="top"><img src="readme/app-limits.png" alt="The Download limits page: Qobuz at 37 of 80 today, the daily limit of 60 and the last 14 days"><br><sub><b>Download limits</b>: your own daily limit per service, paced downloads and a pause after repeated failures, to keep your accounts safe.</sub></td>
  </tr>
</table>

## What you need

- A Mac with Apple Silicon (M1 or later) and macOS 12 Monterey or later.
- For lossless files, a Qobuz subscription. Without one, Discjockey gets every track from YouTube Music, YouTube or
  SoundCloud, and only an artist's own file can come in lossless.
- Spotify Premium only if you sync Spotify playlists. Qobuz, SoundCloud and YouTube Music playlists don't need it.

The details are under [Requirements](#requirements). Please read the [Legal note](#legal-note) and
[Account risk](#account-risk) before your first sync.

## Download

Download `Discjockey-<version>.dmg` (for example `Discjockey-1.2.0.dmg`) from the
[latest release](https://github.com/TheZwiss/discjockey/releases/latest). It is free.

## Requirements

- **A Mac with Apple Silicon** (M1 or later) and **macOS 12 Monterey** or later.
- **Spotify Premium, if you sync Spotify playlists.** Setup asks you to create a small Spotify "app" of your own,
  and Spotify only allows that with a Premium account. Discjockey syncs your own playlists and collaborative ones
  (a Spotify rule). If you only use Qobuz playlists, skip Spotify in Setup.
- **A Qobuz subscription** for lossless files: a paid plan that plays full tracks. Without Qobuz, choose
  **I don't have Qobuz** in Setup. Discjockey then gets every track from YouTube Music, YouTube or SoundCloud,
  and nothing comes in lossless, except an artist's own file when there is one.
- **Optional:** YouTube Premium or SoundCloud Go+ for better streams when Qobuz doesn't have a track.

## Legal note

Discjockey is a tool that runs on your Mac. It reads your Spotify, Qobuz, SoundCloud and YouTube Music playlists and downloads their tracks with your own
accounts: Qobuz first, then YouTube Music, YouTube or SoundCloud. It comes with no music and no accounts. You need
your own accounts for the services you use, and you are responsible for following the terms of use of Spotify, Qobuz and
every other service you use with it. Read [Account risk](#account-risk) before your first sync.

Spotify, Qobuz, SoundCloud and YouTube names and logos are trademarks of their owners, used only to show where a
playlist comes from; Discjockey isn't affiliated with them.

## Install and "Open Anyway"

Discjockey isn't registered with Apple, so the first time macOS asks you to confirm that you want to open it. You do
this once for every version you download.

1. Open the `.dmg` you downloaded and drag **Discjockey** onto **Applications**.
2. Open Discjockey from your Applications folder. macOS doesn't open it and shows a warning instead.

   <img src="readme/open-anyway-1-warning.png" width="274" alt="The warning: Discjockey Not Opened, with Move to Trash and Done">

3. Click **Done** (the button that isn't **Move to Trash**).
4. Open **System Settings** and click **Privacy & Security** (on macOS 12: **System Preferences**, then
   **Security & Privacy**, then **General**). Near the bottom is a line about Discjockey. It only shows after you
   tried to open Discjockey, and only for about an hour; if it's gone, open Discjockey once more.

   <img src="readme/open-anyway-2-privacy.png" width="560" alt="Privacy &amp; Security: Discjockey was blocked to protect your Mac, with Open Anyway">

5. Click **Open Anyway** on that line.
6. The warning shows once more. Click **Open Anyway** (on older macOS: **Open**), then confirm with your Mac's
   password or Touch ID.

   <img src="readme/open-anyway-3-confirm.png" width="269" alt="The second warning, with Open Anyway"> <img src="readme/open-anyway-4-password.png" width="278" alt="macOS asks for Touch ID or the password">

Discjockey opens and starts Setup.

## Updates

Discjockey looks for a newer version once a day: it asks GitHub for the latest release (nothing about you or your
library is sent). When one is out, a line under its name in the sidebar says so; click it to open the download page.
In the Terminal, `discjockey app info` says what the last check found (and when it ran); `app info --check` runs the check
now, still at most once a day.

To update, download the new `.dmg` and drag Discjockey onto Applications again, replacing the old one. Your music,
logins and settings stay where they are. Then confirm it once with "Open Anyway", as above.

## One-time setup

The first time you open Discjockey, it shows **Setup**, a short guide in up to six steps.
A row of steps at the top shows where you are; **Continue** lights up once a step is done,
and a line next to it says what is still missing. **Finish later** closes the guide; it comes
back by itself the next time while a needed step is still open.

1. **Music folder:** where Discjockey keeps your library. Choose **A new folder** (the
   suggestion is `Discjockey` in your Music folder, `~/Music/Discjockey`) or **A folder I
   already have**, pick it with **Choose…**, then click **Use this folder**. A folder that
   already holds a Discjockey library is used as it is. If other files are in it, they stay
   where they are and Discjockey adds its folders next to them (it asks first). Later, point
   rekordbox at its `Library` folder.
2. **Your existing music** (optional): click **Add folder…** for each folder that already holds music you
   have, and Discjockey starts reading it. **Continue** works with or without a folder.
   See [Your existing music](#your-existing-music).
3. **Programs:** Setup skips this step unless a program Discjockey needs is missing. Then it
   shows the line to paste into Terminal; click **Check again**.
4. **Spotify:** create a free "app" in Spotify's developer dashboard (the step lists what to
   click, with a **Copy** button for the Redirect URI), paste its Client ID and click
   **Connect**. Your browser opens to log in to Spotify. Discjockey only reads your playlists.
   If you don't use Spotify playlists, choose **I don't use Spotify**; you can connect it later in Settings.
5. **Downloads:** sign in to Qobuz, or choose **I don't have Qobuz**. YouTube Premium and
   SoundCloud Go+ are optional; see [Settings](#settings) for how their logins work. Beside
   the logins, "Where your music comes from" lights up as each one works. Under them, **Upgrades** shows the switch
   **Upgrade automatically when I sync**, on at first (see [Upgrades](#upgrades)); you can turn it off here or later.
6. **First playlist:** paste the link of a Spotify, Qobuz, SoundCloud or YouTube Music playlist and click **Add to the list**.
   Add more and change their order later on the Playlists page. **Finish** opens the Sync page.

Everything in Setup can be changed later in **Settings**. Once setup is done, a link to a
setup step opens the same thing in Settings.

## Settings

**Settings** (bottom left in the window) lists every login and option in one place. Click a
line to see it on the right.

- **Where your music comes from**, at the top, shows the order Discjockey tries for each song,
  best first: **Qobuz** (lossless), **the artist's own file** (SoundCloud's download button,
  often lossless), **premium streams** through YouTube Premium or SoundCloud Go+ (about 256
  kbps) and, as the last resort, **free streams** (about 130 kbps). Each line lights up when
  it works, and the note under it says where the songs Qobuz doesn't have come from.
- **Qobuz:** enter your Qobuz e-mail and password and click **Sign in**; Discjockey tests the
  login with one search. They are stored only on this Mac. If you log in to Qobuz with
  **Google, Apple or Facebook**, give your Qobuz account a password once first: open
  https://www.qobuz.com/signin/forget-password, enter your account's e-mail, open the e-mail
  from Qobuz and choose a password. Your Google, Apple or Facebook sign-in keeps working, and
  Discjockey signs in with that e-mail and password.
- **YouTube Premium and SoundCloud Go+:** Discjockey uses the login in your web browser. If it
  finds one (in Chrome, Brave, Edge, Firefox or Safari, for each Chrome profile separately),
  it says so: click **Use this login**, and Discjockey checks one song. If there is none, click
  **Sign in**: the sign-in page opens in your browser, and Discjockey notices the login by
  itself (it waits up to 10 minutes; **Cancel** stops waiting). **Another browser** picks a
  different browser or profile. The first time, macOS asks about "Chrome Safe Storage" (or
  your browser's name): click **Always Allow**. Safari's logins can only be read when
  Discjockey has Full Disk Access (System Settings, Privacy & Security); the card has a button
  that opens that page.
  A YouTube login without Premium is kept too: Discjockey uses it to read your Liked music (see
  [playlists.txt](#playliststxt)), but YouTube downloads stay free, at about 130 kbps. Settings says "no Premium"
  without a tick, and the sources list shows YouTube Premium as not set up. If you get Premium later, **Check again**
  turns the login into the Premium one.
- **Check again** tests a saved login again; **Sign out** forgets it.
  In the Terminal, for YouTube and SoundCloud: `login use <service> --browser <browser>` is **Use this login**, `login
  sign-in <service> --browser <browser>` is **Sign in** (it opens the sign-in page in your browser and waits until you
  have signed in), and `login check <service>` is **Check again**. `login sign-out <service> --yes` is **Sign out**; with
  no login saved it answers at once that there is nothing to sign out of. `login skip qobuz` or `login skip spotify` is
  Setup's **I don't have Qobuz** or **I don't use Spotify**. `login qobuz --email <e-mail> --password-stdin` is Qobuz's
  **Sign in**: type the password at the hidden prompt it shows in your own Terminal (a program can send it on standard
  input instead); the password is never part of the line, so it is not shown or saved anywhere. `login spotify
  --client-id <ID>` saves the Spotify app's Client ID, and `login sign-in spotify` (no `--browser`) is **Connect**: it
  opens your browser and waits up to 5 minutes. `login sign-out spotify --yes` is Spotify's **Sign out**.
- **Spotify:** shows which account is connected, with **Connect again** and **Sign out**.
  The Spotify app's Client ID can be changed under "Spotify app (Client ID)". If you skipped Spotify in Setup,
  connect it here when you want to use Spotify playlists.
- **Watched folders:** the folders Discjockey reads for music you already have, and the import's progress
  (see [Your existing music](#your-existing-music)). Each folder also says which of its crates show in Library's
  sidebar (see [The Library page](#the-library-page)).
- **Upgrades:** the switch **Upgrade automatically when I sync** (see [Upgrades](#upgrades)).
- **This Mac:** the **Music folder** (**Change…** picks another one and closes Discjockey so it
  starts again with it; **Show in Finder** opens it), the programs Discjockey uses and its download
  tools: yt-dlp shows its version and "built in" (it came with Discjockey) or "updated". **Update
  download tools** gets the newest yt-dlp, checks it, and asks you to open Discjockey again;
  **Go back to …** undoes the last update. In the Terminal: `tools status`, `tools update` and `tools rollback --yes`
  (it goes back to the yt-dlp from before the last update, and says so when there is none).
  **About Discjockey** shows the version and whether it is up to date;
  **Show licences** opens the licences of everything Discjockey includes. Then the reports folder.

## Where things live

- **Your music folder** (`~/Music/Discjockey`, or the one you chose) holds your library:
  `Library/`, `Superseded/`, `Upgrades ready/` and `playlists.txt`. It also has a hidden
  `.discjockey/` folder with Discjockey's notes about your library: `library.db` (Discjockey's records of your
  tracks and where their files are), `state.v1.json` (a copy of the old records, kept after the update below), the
  `reports/`, `not_lossless.md`, `rekordbox/backups/` (the copies of rekordbox's library made before Same track,
  Convert to AIFF or Give it its clean name changes it) and, now and then, `pending_signs.json` (a YouTube warning sign Discjockey met while
  another job had your library busy; it goes into `library.db` as soon as it can, and the file disappears). It can be on
  an external drive.
- **Updating from an earlier version:** the first time a new Discjockey opens your library, it says
  "Updating Discjockey's records…" and turns the old records into `library.db`. This happens once and can take a
  minute. Your music files are not touched, and `state.v1.json` stays as a copy of the old records.
- **Files you move by hand:** you can move or rename files inside `Library/` in Finder. Discjockey looks at
  `Library/` when the window opens or comes back to the front, and before every sync, and finds the files where
  they are now. It doesn't download them again.
- **`~/Library/Application Support/Discjockey/`** holds what belongs to this Mac: your logins,
  the settings (`settings.json`), `config.json`, which remembers where your music folder is, and `tools/`, where
  **Update download tools** keeps a newer yt-dlp (the one that came with Discjockey stays inside it).
- **Moving the library:** move the folder in Finder. If Discjockey is open, use Settings, Music
  folder, **Change…**. If it was closed, it opens on the "isn't there" screen; click **Choose another…**
  there and pick the folder at its new place.
- **If the music folder isn't there** (for example, the external drive is unplugged), the window
  says so. Connect the drive and click **Try again**, or click **Choose another…**.

## playlists.txt

`playlists.txt` in your music folder holds your playlists, one per line. The **Playlists** page in the window
changes it for you; you can also edit it in any text editor:

```
Hard_Bounce = https://open.spotify.com/playlist/...
Powertrance = https://open.qobuz.com/playlist/...
Warehouse = https://soundcloud.com/some-label/sets/...
Mixes = https://music.youtube.com/playlist?list=...
```

- The name on the left is the folder in `Library/`.
- **Links:** each line takes a playlist link from Spotify, Qobuz, SoundCloud or YouTube Music. In each service's app,
  **Share**, then **Copy link** gives you one.
  - **Qobuz:** the link from the Qobuz player (`open.qobuz.com/playlist/...`, `play.qobuz.com/playlist/...` or
    `listen.qobuz.com/playlist/...`) or from the Qobuz store (`www.qobuz.com/gb-en/playlists/.../...`).
  - **SoundCloud:** a set (`soundcloud.com/<name>/sets/<set>`), a private set's share link
    (`soundcloud.com/<name>/sets/<set>/s-...`) or someone's likes (`soundcloud.com/<name>/likes`). Your own likes
    work with your profile's likes link too (open your profile, click Likes, copy the address). If you paste
    `soundcloud.com/you/likes` or a short `on.soundcloud.com/...` link in the window, Discjockey turns it into the full
    link first; for `you/likes` it uses your SoundCloud login from Settings once to learn your name (macOS may ask
    for your Mac's password to let Discjockey read the browser's login). A `you/likes` line typed into
    `playlists.txt` uses that login on every read, and a short link only works when pasted in the window.
  - **YouTube Music:** playlists and albums (`music.youtube.com/playlist?list=...`); links from youtube.com
    (`youtube.com/playlist?list=...`, or a video link with `&list=...`) work too. "Liked music" is read with your
    YouTube login (YouTube Premium is not needed), only when Settings turns it on (it stays unread while off, and
    while the YouTube account is paused).
    Not "Liked videos", "Watch later" or mixes (they are personal or change on every play): add the songs to a
    playlist, set it to public or unlisted, and paste that link.
- **Priority:** the line further up wins. A track that is in several playlists goes into the
  folder of the first one.
- **Switching a playlist off:** put `#` at the start of its line. Its tracks stay where they
  are; nothing is moved or deleted.
- **Renaming a folder:** change the name on the left. Files already in `Library/` stay where they are, and new
  downloads go into the new folder. To move the files you have, see [Tidying up files](#tidying-up-files).
- **Changing the order:** a track that is in several playlists stays in the folder it is in now. Only new
  downloads follow the new order. [Tidying up files](#tidying-up-files) moves the files you have to where the order puts them.
- **Spotify playlists** must be your own or collaborative ones (a Spotify rule). Spotify only has to be connected
  when a line uses it.
- **Qobuz playlists** must be public or your own. Qobuz has to be set up (signed in) when a line uses it. A track
  in a Qobuz playlist is downloaded as that exact Qobuz track, with no search. Reading a Qobuz playlist does not
  count against the daily [Qobuz limit](#daily-use); only downloads do.
- **SoundCloud playlists** must be public, or a private set with its share link. **YouTube Music playlists** must be
  public or unlisted. Neither needs a login to be read, and reading them counts against no limit; only downloads do.
  Their titles are split into artist and title, and tags like `[FREE DL]` or `(Premiere)` are dropped, so
  "Artist - Title [FREE DL]" is saved as `Artist - Title`.
- **How a track is found:** Discjockey looks for it on Qobuz by ISRC and name (a Qobuz playlist's track is fetched by its
  exact id). If Qobuz doesn't have it and the track comes from a SoundCloud or YouTube Music playlist, it then tries that
  upload itself: SoundCloud's free download first, if the artist offers one, then its stream (through your SoundCloud
  Go+ login when you set one up). Only after that it searches YouTube Music, SoundCloud and YouTube. An upload that
  only Go+ plays in full (everyone else gets a 30 s preview) is downloaded only through your Go+ login. If Go+ gives it
  at about 128 kbps only, that stream counts like any other source of that quality: a better one, or an equal one
  that costs no Go+ download, goes first. A private upload's free download is fetched the same way, but you get no link
  to it: its address holds a secret key to the upload, which Discjockey never shows or writes into a report.
- **In the Terminal:** `playlist add <link> [--folder <name>] [--at <place>] [--off]`, `playlist remove <playlist>`,
  `playlist rename <playlist> <new folder>`, `playlist move <playlist> --to <place>`, `playlist enable <playlist>`,
  `playlist disable <playlist>` and `playlist edit --file <file>` (the whole list from a file) change `playlists.txt` as
  the **Playlists** page does. A place counts from 1 at the top, and `<playlist>` is the folder name or the link.
  `playlist add` without `--folder` takes the playlist's own name once `playlist check <link>` has read it, and
  `playlist add-liked` adds YouTube Music's Liked music when Settings reads it.
  - **Look first:** add `--dry-run` to see what a change does. It also gives a plan id, and its `Next:` lines include the
    command that makes the change, with `--if-version`, so nothing is changed if `playlists.txt` changed in between.
  - **Files:** when a change would put files in another folder, say `--files move` to move them or `--files leave` to
    leave them where they are; without either, nothing is done. To choose one by one, the dry run lists each folder rename
    and file move with its id: `--rename <old>=<new>` or `--no-rename` choose the folder renames, `--move <file>` or
    `--no-move <file>` the files (each with `--files move`), and `--plan <id>` makes only what that dry run showed.
  - **Undo:** `history` lists each change, and the newest one not yet undone, while `playlists.txt` is as it left it, with the command
    that undoes it; run it, and the change before comes next. A batch of file moves has its own undo: see [Tidying up files](#tidying-up-files).

## Your existing music

Music you already have, outside `Library/`, can be part of Discjockey too: it shows in **Library**, a playlist song
you already own isn't downloaded again, and duplicates are pointed out. Discjockey reads these files where they are.
**Nothing is copied, moved, renamed or re-tagged** by the import.

**Watched folders** (Settings, or Setup's "Your existing music"): click **Add folder…** and choose a folder, on this
Mac or on a drive. Your `Library/` is always watched and is listed first. A music file you put into `Library/` yourself (or put back
there from the Trash) is added as a song of your own and stays where you put it.

- **Adding:** a folder inside your music folder or inside another watched folder is refused (it is watched already),
  and so is one that holds your music folder. A folder that holds other watched folders takes them over, and what
  Discjockey already knows about their files stays.
- **Offline:** a folder on a drive that isn't connected shows "Offline: connect the drive". Its songs stay in
  Library; they just can't be played or moved until the drive is back, and nothing is forgotten.
- **Folder not found:** a folder that was moved, renamed or deleted (its drive is there) shows "Folder not found:
  moved, renamed or deleted? Put it back or remove it here." It waits the same way.
- **Missing files:** a song whose file was moved out of every watched folder, or deleted (its folder is there), waits.
  It shows under **Missing files** on the To-do page, with the day it went missing and where it was. Nothing is
  downloaded and nothing is forgotten: its upgrades, answers and rekordbox check stay with it. Put the file back
  anywhere in a watched folder, under any name, and it links up again with all of that. A song from your playlists
  has **Download again**: the next sync downloads it, and when a better version is already waiting for it, that one
  goes in at the end of the sync with its rekordbox cues and nothing is downloaded. Any song can also be let go
  with **Don't want it…**, which asks first. Discjockey then forgets the song, your answers about it and any better
  version waiting for it. A song from your playlists goes on **Never download** and is never downloaded again: to get
  it back, choose **Download again** for it under **Never download** on the Sync page. (A song that still has its file
  can be on Never download too; its details then have **Allow downloads**.) If the file of a song of your own
  comes back later, it is added as a new song. Select several, or **Select all**, to do it for all of them at once. In
  the Terminal: `discjockey missing list`, `missing download <track>… | --all` and `missing dont-want <track>… | --all
  --yes`, the last two with `--dry-run` to see the plan first.
- **Removing:** **Remove** asks first. Discjockey forgets the folder's files; the files stay where they are. If a
  song from your playlists had its only copy there, the dialog says so, and the next sync downloads it again. While
  Discjockey still has a change to finish in the folder (its drive isn't connected, or the system refused a move),
  **Remove** does nothing and says what it is waiting for.

**The import** starts by itself after **Add folder…** and when the window opens with files waiting. Each folder shows
"Importing · {n} waiting" and Settings shows the live phase:

1. *Looking for music files.*
2. *Reading tags*, for every file: its artist, title, length and format (the codec, sample rate and bit depth are
   remembered too, which is how Discjockey knows what a CDJ would make of it). A file with no tags is named from its
   file name, and a title such as "Artist - Title [FREE DL]" is cleaned into artist and title. Each file becomes a track
   in Library as "Not checked": until its sound is checked, its format is all Discjockey knows of its quality.
3. *Checking the sound*, for every file: the same quality check as for downloads. This takes the longest, which is why
   the tags come first: a sync after a stopped import already knows which songs you have.
4. *Linking to your playlists:* a playlist song you already own is linked to your file instead of being downloaded.
   If your playlists can't be read just then, this waits for the next sync.

- **Stop** (on the import's card) stops the import. "Import stopped with {n} files to go. It carries on
  where it stopped." The import doesn't restart by itself during the session; **Continue import**, or opening the
  window again, carries on exactly where it stopped. After a crash or a power cut it picks up the same way.
  In the Terminal, `discjockey import run` does the same.
- **Couldn't read:** files that can't be read are listed with the reason and tried again at the next import. A file
  whose sound check failed stays "Not checked" until then, wherever it shows (Library, a To-do question or duplicate
  group, the Playlists page): it counts under no quality, gets no upgrade check, and no button names it by a quality.
- While it runs, actions that change your files (a sync, a tidy-up) say "Discjockey is importing your music…" and
  don't start. Stop the import in Settings → Watched folders, then go ahead; it carries on later.
- A sync in the Terminal never imports; `import run` does.

**New groups on the To-do page** (for what your own music raises):

- **Is this the same song?** A file of yours might be a playlist song: same title with another artist, or the same
  artist and title with a different length. Until you answer, Discjockey doesn't download that song. **Yes, it's the
  same song** links your file to it; **No, keep them apart** lets the next sync download it.
- **Duplicates:** the same song more than once among your files. Under **Which file stays?** you pick the file to
  keep; when one is clearly better (lossless, or an AIFF beside a WAV) Discjockey picks it for you and says why. The
  button names the result (for example **Keep the AIFF**); the other files move to `Superseded/`. Nothing is deleted.
  **Keep both** (**Keep all**), the list's last row, leaves them all.
- **Missing files:** a song whose file isn't in any watched folder any more (see "Missing files" above). Both your own music and your playlists' songs can be in it.

In the Terminal: `discjockey question list`, `question answer same:ID yes|no`, `duplicate list`, `duplicate keep dup:IDS file:N|--all`.

Your own music appears on the To-do page only here, under **Upgrade ready**, under **Won't play well on CDJs** (see
[Making files AIFF](#making-files-aiff)) and under **Missing files**, never as "weak" or "fake" lossless: the Library
shows each file's quality.

**Upgrade checks are spread over runs.** The first look on Qobuz for a better version of each imported lossy file
runs at most 25 per sync, and never more than half of what is left of today's Qobuz allowance, so a big import doesn't
use up the downloads of your playlists. The Sync page says how many wait for a later run.

## Tidying up files

A sync only adds files; it never moves one that is already in `Library/`, apart from the upgrades that go in at its end
while **Upgrade automatically when I sync** is on (see [Upgrades](#upgrade-automatically-when-i-sync)). Files move only
when you ask for it on the **Playlists** page. Nothing is deleted, and every move can be undone there.

- **When you save a change that would put files in a different folder,** Discjockey asks first. It tells you how many
  files would sit in a different folder. **Save and move the files** moves them right away.
  **Save, leave files where they are** only saves the list: the files stay, and Discjockey treats them as placed by you.
- **The Tidy up files button** shows what would move before anything does. Each file has a tick, and you can untick
  what should stay. Click the **Move … files** button to go ahead. Files that can't be moved are listed with the reason: the drive is
  offline, a file with that name is already in the folder, the file isn't where Discjockey last saw it, or the system
  refused. The rest still move.
- **"You put these here"** lists the files you chose to leave where they are (or put there yourself). They are not
  ticked, so a tidy-up leaves them alone. Click **Put these in playlist order too** to tick them all. A file a
  tidy-up moves follows the playlist order from then on.
- **Renaming a folder on disk:** when you rename a playlist, **Rename the folder on disk too** moves the whole folder
  in one step instead of file by file. It is not offered if a folder with the new name is already in your Library, or
  if the old folder still belongs to another playlist.
- **Undo:** **Undo** on the Playlists page puts a batch of moves back. Undoing a folder rename puts the folder and the
  playlist name back. If the playlist has been renamed again since, nothing moves. A file that was moved or changed
  since, or whose old place is taken by another file, is skipped and listed.
- **If a tidy-up is stopped halfway,** Discjockey finishes the file it is moving and stops there. Files it hadn't
  reached stay where they are. The **Tidy up files** button offers them again, and you can undo what did move. If
  the Mac loses power instead, the file being moved is finished or put back the next time Discjockey starts, and it
  tells you so.
- **In the Terminal,** `discjockey doctor` (its `out_of_place` check) and `playlist list` (its `tidy.waiting` count)
  say how many files are not where the playlist order puts them. They count only files a tidy-up would tick by
  default, so files you chose to leave don't nag you. A sync never tidies files up; `tidy run` does.

Discjockey never renames a file when it moves it. rekordbox may show moved tracks as missing; its Relocate finds
them again by file name (see [rekordbox](#rekordbox)).

**In the Terminal:** `discjockey tidy run --dry-run` lists the files the playlist order would put elsewhere, as the
**Tidy up files** button's preview does. `tidy run --all --dry-run` (add `--with-yours` for the files you put where they
are, as **Put these in playlist order too** does) or `tidy run <file>… --dry-run` lists just the files that would move,
each with an id (`file:12`; a file's path works too), and makes a plan: `tidy run --plan <id>` then moves exactly those.
`tidy run --all` and `tidy run <file>…` move the files straight away, with no preview. `batch list` names the batches of
moves; `batch undo moves:<n> --dry-run` shows what undoing one would do and `batch undo moves:<n> --yes` does it.

## Daily use

Open Discjockey and click **Sync** in the sidebar. Before anything changes, it shows the plan:
new downloads, bought files to add, and tracks no longer in any playlist. Untick what should wait, then click
**Start sync**.

- **Your playlists and folders stand on the left**, as in Library, each with a switch: switch one off to leave it
  out of the sync, and nothing at all is done with its files (no download, no check for a better copy). A track in
  several playlists or folders stays in while any of them is on. A folder switched off takes the folders inside it
  along. The strip on top of the plan shows how much of it is new downloads, missing songs looked for again, lossy
  files checked for a lossless copy, songs you asked to download again and bought files.
- **The plan** lists every track by playlist, each with a tick and an icon that says why it is there (point at a
  row to read it in words). **Tick all** and **None** work per playlist; the search field above (**⌘F**) finds an
  artist or title.
- **How many** on the right picks how many downloads this run takes: 5, 10, 25, 50 or all of them, and, when not
  all fit, the number that fits today's download limit (marked ✦). The bar above says how many run today
  and how many wait for later, with the days that takes.
- **Weekly checks** on the right switch the two weekly checks on or off: songs not found last time, and files that
  aren't lossless yet.
- **The switches are saved**, so they are the same the next time you open Discjockey and in the Terminal: `sync scope show`
  says what is left out, `sync scope off <playlist:name | folder:path | kind:retry | kind:weekly>…` leaves them out and
  `sync scope on …` takes them back (the program path from [When something breaks](#when-something-breaks) in front).
- Discjockey reads your playlists by itself once each time you open it and whenever `playlists.txt` changes;
  **Read playlists** at the top reads them again.

- A run of 60 downloads takes 1 to 2 hours, because Discjockey waits between Qobuz downloads.
  The Mac stays awake while it runs.
- **Stopping:** **Stop safely** stops after the current track. Nothing is left half done, and the next sync
  continues where this one stopped.
- **A sync started in the Terminal** (by you or an agent) shows on the Sync page as one started here does, track by
  track, marked "In the Terminal", and ends on its results. **Stop safely** stops it from the window too.
- **In the Terminal:** `discjockey sync read` reads your playlists again, as **Read playlists** does, and keeps what it
  read: the plan comes from it. `sync plan [--search <words>]` prints the plan the Sync page shows, narrowed to the songs
  that match, and `sync run --dry-run` shows the same plan with an id (`plan:…`) and changes nothing but that. `sync run`
  runs the sync, as **Start sync** does: it reads your playlists once more first, then does what the plan's **how many**
  choice would. `--how-many <5|10|25|50|fits|all|n>` picks how many downloads, and `--plan <id>` with action ids (the plan
  shows them) runs only those actions. Until `sync read` has kept a read, `sync run` says there is no plan.
  `sync run --auto-upgrade-only` runs only the last part, Auto-upgrade, and reads no playlists. `sync read` and
  `sync run` take `--detach` to leave the job running; `job follow` and `job wait` look at it again.

**Qobuz limit.** Discjockey downloads at most 60 tracks a day from Qobuz. Up to a third of
yesterday's unused amount is added on top. The **Download limits** page changes the daily limit and can allow some
extra downloads for today only. After 3 failed Qobuz requests in a row, Qobuz pauses for the rest of the run, and
those tracks are tried again next time.

**In the Terminal:** `discjockey limits show [<service>]` prints what the **Download limits** page shows (what is used,
the days, the signals, the zones, the suggestion), and `limits set <service> <n> [--extra-today <n>] --dry-run` says what
another limit would do, and the same line without `--dry-run` saves it (the extra counts for today only; leave `--extra-today` out to keep today's extra, `--extra-today 0` clears it). `limits seen
<service>` is the **Got it** button of the warning signs. `settings set read-liked-music on|off` is the **Read my Liked
music** switch. Each change of a setting is a line of `history` with the command that undoes it; run the undos one after the other, newest first, to unwind several. `playlist list` lists your playlists;
`playlist check <link>` reads a link the way **Add to the list** does, and shows the playlist it found, without adding it
to `playlists.txt`. The commands that change your playlists are in [playlists.txt](#playliststxt). `login list` shows each download source's state (Spotify's too: not set up, not connected, connected or left out), `login find <service>` the browsers that hold a login for it,
`tools status` whether the programs Discjockey needs are there, `setup status` what Setup still needs, and
`setup music <folder> --dry-run` whether a folder can be your music folder; `setup music <folder> --yes` chooses it
(`--yes` is needed when the folder holds other files or replaces the one in use; a window that is open keeps showing
the old library until you open Discjockey again) and `setup skip-import` counts Setup's step "Your existing music" as done.
`doctor` is the one command for "something broke": it checks the setup (music folder, programs, logins), whether Discjockey can
open each folder it needs, rekordbox, a library lock nobody explains, jobs that stopped without finishing this week, cut-off
file steps, watched folders on a drive that is not connected and downloads paused today, and the library itself (whether its records
can be read, files out of place, what sits in `Superseded/`, rekordbox tracks on missing or superseded files, stopped batches, open rekordbox checks, files
CDJs won't play well, songs without a file and better versions waiting). It lists each problem with what to do
next (a command, or a step only you can do, such as allowing the Terminal to open a folder).

`discjockey status` prints what the Dashboard and the sidebar show, the jobs that run now (and, as "Your turn" lines, what
one of them waits for you to do). `status --ready` is the check for a gig: it says in one sentence whether the library is ready, and lists the problems of
`doctor` that matter for playing a set (the checks marked for a gig in `doctor --json`: `gig: true`), each with what to do
next.

The To-do page is `discjockey todo list [--group <group>[,<group>…]] [--hidden]`: `--group fake,weak` lists only those groups (the
keys are the ones `todo list` prints), `upgrade list`, `missing list` and `check list` list one group each. `track hide|unhide <track>…` hides songs from the to-do list or shows them again, `track never|download <track>…` is **Never download** and its undo (for a song that already has its file it means: don't download it again if that file is rejected or lost; better versions of a lossy file are still looked for), `track trash <track>… --yes` is **Move to Trash**, `missing dont-want <track>… --yes` is **Don't want it**, `version add-file <track> <file>` adds a file you bought (a better version waiting for the song is deleted) and `version reject <track> --yes` is **None of these** (add `--dry-run` to see first; only for a song a sync searches for: not for your own files, which are in no playlist (choose another version or use Move to Trash), nor while the song is on Never download (`track download <track>` allows it again), all its playlists are switched off, or the Sync page leaves it out: its playlists or **Not found last time** switched off). `version search <track>`, `version preview <track> <version>` and `version use <track> <version>` (or `--link <link>`) are **Wrong song?**.

### Listening through a list

Press ▶ on a track's cover in **Library** (or in its details, or a to-do's details) and Discjockey plays that track,
then the rest of the list as you see it: the folder with its filter, search and sort, or the to-do list. Only tracks
that have a file are played. Changing the filter later doesn't change what plays.

- A bar along the bottom of the window shows what plays, wherever you go: ⏮ previous, ⏯ play/pause, ⏭ next. The thin
  orange line above it is the position: point at it to see the time, click or drag to jump.
- ⏮ starts the track again after its first 3 seconds; in the first 3 seconds it goes back one track.
- ⤮ **Shuffle** plays the rest of the list in random order; off goes back to the list's order.
- After the last track it stops at "End of …"; ▶ plays the list again from the top.
- The track's name takes you back to its list with the playing track selected.
- ⌄ **Hide player** folds the bar into a **Now playing** row in the sidebar (⏯ still works there); ⌃ or the title
  brings it back. × **Stop** ends it.
- Keys: **Space** plays or pauses, **⌘→** next, **⌘←** previous (not while you type in a field).
- If a file can't be played, the bar says so and waits; ⏭ goes on.

## The Library page

**Library** shows every track you have, with its quality. Its sidebar is a narrow **rail** of icons, and next to it
stands the **browser column**: your Favourites, your playlists, your Library folders and the folders you
watch. Click a name to see its tracks. Click a track (or move with ↑ ↓) and its details open on the right; they follow the track you select. They
only show while a track is selected and in the list: when you open Library, switch to another playlist, or a filter
or search hides the selected track, they close, and the details button waits (greyed) until you select a track. If you
close them with the details button at the top right or **⌘I**, they stay closed: clicking a track then only selects
it, and the button reads **Show details** (dashed, its symbol struck through) so you can see they are hidden on
purpose. Discjockey remembers this, also after a restart. Press the button or **⌘I** again, or click a track's quality
badge, to show them again; from then on a click opens them again. Below 1240 pixels of window width the details take
the room of the browser column, which waits behind the rail until you close them (⌘K or the Library icon ♫ also
brings it back and closes the details; that doesn't count as hiding them, so the next track you click opens them
again).

In the details, **FORMAT** is the file itself (a downloaded track is always `AIFF · 16-bit`), and **SOURCE** is what it
was made from (`FLAC`, `Opus · 135 kbps`), with a second line on how Discjockey found it: `exact Qobuz track`, `found
by ISRC`, `found by name`, `the playlist's own upload` or `picked by you`. Files from before this line existed, and
your own and bought files, show no second line.

- **Two sidebar forms.** The rail (icons only) is the form Library starts with. Every other page starts with the full
  sidebar (icons and names). **⌃⌘S**, or the button at the top of the sidebar, folds it into the rail or opens it
  again. Library remembers its own form, and all the other pages share another. Point at a rail icon to see its name.
- **Filter the browser.** Type in the field at the top of the browser column (or press **⌘K** on any page) to find
  a playlist or folder by name. Every match shows once, in its own section. The last row, **Search tracks for "…"**,
  opens All tracks searched for what you typed. **Enter** opens the highlighted row, **Esc** clears the field.
- **Favourites.** The playlists and folders you use most can sit at the top of the column. Right-click any
  playlist or folder and choose **Add to favourites**, or drag its row into the **Favourites** section. Drag a
  favourite up or down to put them in your order (with a favourite selected, **⌥↑** and **⌥↓** move it by keyboard).
  **Remove from favourites** in the same right-click menu takes it out again. On the other pages the full
  sidebar lists your favourites too, without counts; a click opens Library at that one. An empty Favourites section
  says **Drag a playlist or folder here**. Discjockey saves the order at once, and puts it back and tells you if it
  couldn't.
  In the Terminal: `library favourites add playlist:NAME` (or `folder:PATH`), `library favourites remove …`, and
  `library favourites move … --to N` for the place in the list `library collections` shows. `add … --to N` puts
  one new or existing favourite right at that place.
- **Watched folders and their crates.** Each folder you watch (see [Your existing music](#your-existing-music))
  gets a place in the column, and the folders with music inside it, its **crates**, sit below it. Open or fold a
  watched folder with its arrow. A folder that is offline shows a **!**; its tooltip says to connect the drive.
  Right-click a crate and choose **Hide from sidebar** if you don't want to see it; the filter above still finds
  hidden crates and offers **Show in sidebar**. To bring crates back, or to choose which ones to show, go to **Settings → Watched folders**: each
  folder has an **In the sidebar** group with a switch per crate and a search field for folders with many crates.
  A folder with too many crates for the sidebar says so: switch on the ones you want, or search and then press **All**. Its **Show some in the sidebar…** link opens Settings → Watched folders on that folder.
  In the Terminal: `folder crates hide PATH`, `folder crates show PATH`, and `folder crates default PATH` (back to what the
  folder would do by itself).
- **A right-click menu on every row.** **Open**, **Play**, **Add to favourites** or **Remove from favourites**,
  **Hide from sidebar** (crates only) and **Show in Finder** (where the folder is one Discjockey can open).
- **Getting rid of a song.** Right-click a track in the list. The menu offers one of three, by what the song is:
  - **Move to Trash…** for a song whose file is there. It asks first and lists the files. The file goes to the macOS
    Trash, never deleted for good, and Discjockey forgets the song, your answers about it and any better version
    waiting for it. A song from your playlists is never downloaded again. If rekordbox holds the file, the dialog
    says so: rekordbox will show it as missing. Put the file back from the Trash (Finder's **Put Back**) and
    rekordbox finds it again with its cues; Discjockey then adds it as a song of your own. Removing a track in
    rekordbox deletes its beat grid and cues, so don't. A file on a drive that isn't connected, or on a network
    drive, can't be moved; the dialog says why. The first time, macOS asks whether Discjockey may control Finder:
    say yes.
  - **Don't want it…** for a song whose file is missing (see [Your existing music](#your-existing-music)).
  - **Never download** for a playlist song that has no file yet. It asks nothing; undo it on the Sync page. A song that
    has its file can be on Never download too (`track never` in the Terminal): it isn't downloaded again if that file is
    rejected or lost. The Sync page doesn't list it, so its details, in the Library and on the To-do page, have
    **Allow downloads**. The **Wrong song?** dialog has it too, beside the reason why **None of these** is off.

  In the Terminal: `track trash <track>… --yes` (with `--dry-run` first to see the files and the rekordbox note),
  and `missing dont-want`.
- **A playlist's view.** The line under its name says how many songs you have: **13 of 18 downloaded** means five
  are still to come. A song that has no file yet shows as **Waiting** (it downloads at the next sync), or as
  **NOT FOUND** when Discjockey found nothing usable yet (To-do has other ways to get it). Below the playlist's
  songs, a title with **in {place}** after it is a song whose file sits in another folder than the playlist's. **Also in this folder** lists the files in the playlist's folder that aren't in the playlist. Switched-off playlists stay in the list; their files stay and nothing new downloads. A
  playlist Discjockey hasn't read yet says so, with a **Read playlists** button.
- **A folder's view.** Opening a watched folder or a crate lists every track in it and below it. A **Subfolder**
  column says which of its folders a track is in, and a **Playlist** column names the playlist that holds the song, if
  any (a **+2** means it is in more playlists; point at it to see their names). A column that would say the same on every row is left out.
- **Make the column wider or narrower.** Drag its right edge. Double-click the edge to go back to the usual width.
- **Select several tracks.** ⌘-click adds or removes a track, ⇧-click selects a range, **⌘A** selects every track on
  screen and Esc goes back to one. The details then show what Discjockey can do for the selection (see
  [Making files AIFF](#making-files-aiff)). A song that has no file yet can't be part of a selection.
- **Keys:**

| Key | What it does |
|-----|-----|
| **⌘1** to **⌘6** | Dashboard, Sync, To-do, Playlists, Download limits, Library |
| **⌘,** | Settings |
| **⌘K** | Opens Library and puts the cursor in the browser's filter |
| **⌘I** | Opens or closes the details (Library only) |
| **⌘A** | Selects the tracks on screen (Library's list) |
| **⌃⌘S** | Folds the sidebar into the rail, or opens it again |

The keys work while you type in a field, but not while a dialog is open.

**In the Terminal:** `discjockey library list [--in all | unlisted | playlist:<name> | folder:<path>] [--search <words>]
[--quality <quality>] [--sort <sort>]` lists the songs of a collection and `library collections` lists the collections;
with `--json`, `--limit <n>` (default 200, `0` is all) and `--offset <n>` cut the list to a page, and the answer's `page`
says where the next one starts. A dry run's list pages the same way; a command that really changes something refuses them, so a count word never reads as "do this many". `track spectrum <track> [--which current|upgrade]` reads a file's spectrum.
`library superseded` lists what sits in `Superseded/` with its size and which of those files rekordbox still points at (Discjockey
never deletes them: you can, in the Finder), and `rekordbox match [--in <collection>]` lists the rekordbox tracks whose file is
missing, in `Superseded/`, on a drive that is not connected or in your music folder but no song's file, and your files
rekordbox lacks.

## Folders

- `Library/<Folder>/` holds lossless tracks (verified) and files you bought.
- `Library/<Folder>/not_lossless/` holds the best available version when Qobuz doesn't have
  the track. These are lossy or "fake lossless" (a lossless file made from a lossy source).
- `Superseded/<Folder>/` holds files that were replaced: the old lossy file when you add a
  bought copy or add a lossless version as a new file, and the backup of a swapped file
  (its name ends in "(lossy)"). A bought file or a better version goes into the folder the current file is in,
  and the old file goes to the same folder under `Superseded/`. Nothing here is ever deleted by Discjockey. Once rekordbox no
  longer uses a file there, you can delete it by hand.
- `Upgrades ready/<Folder>/` holds lossless versions Discjockey found for your lossy tracks,
  waiting for you to decide (see [Upgrades](#upgrades)). It sits next to `Library/`, so rekordbox doesn't
  see these files, but you can listen to them in Finder.

**In the Terminal:** `discjockey folder list` lists the folders Discjockey watches, `folder check <path>` says what
watching a folder would find, before you add it, and `import status` says whether an import is running and how far it is.

## Reports and not_lossless.md

After every run, Discjockey writes a report to `.discjockey/reports/` in your music folder and shows a short
summary. Each section of the report says what happened: new lossless tracks, new tracks
that are not lossless, fake lossless, lossless versions found and waiting for you, moved, no
longer in any playlist, not found anywhere, waiting for the next run (the Qobuz limit was
reached), and errors (tried again next run).

`.discjockey/not_lossless.md` lists every track that isn't lossless yet, with buy links.
If you buy one, save it under the exact name shown (as `.wav` or `.aiff`) in its folder. The
next run picks it up and takes the place of the lossy copy. When a lossless version is
waiting for a track, the list says so.

**In the Terminal:** `discjockey report list [--since today|yesterday|3d|12h|2026-11-20]` lists the reports of past
syncs, newest first, and `report show <id>|last` shows one. `batch list [--since ...]` lists the batches Discjockey made
(upgrades, AIFF, tidy-ups), newest first, with the same `--since` words. `history [--since ...]` is the one list of what
changed (syncs, batches and single steps such as hiding a song), newest first, and for each entry the command that undoes
it or the words that say why nothing does (a sync's downloads, for one, stay; a song that has since left your library
can't be hidden or shown again, and one no sync would download can't go back on Never download).
`open report <id>|last|not-lossless` opens a report, or the buy list, in the Finder's usual app; `open file <track>
[--which current|upgrade]`, `open folder all|playlist:<name>|folder:<path>|<path>`, `open url <link>`, `open licences` and
`open privacy-settings` show what the window's **Show in Finder** and its links do. Each says what it opened; `--print`
says it without opening anything.

## Upgrades

Once a week, Discjockey looks on Qobuz for a lossless version of each track in `not_lossless/`.
When it finds one, it doesn't replace anything yet. It **parks** the new file in
`Upgrades ready/<Folder>/` and checks whether the two versions line up exactly (same edit,
same start). The track then shows on the **To-do** page as "Upgrade ready", and you can decide it there or in the
track's details in the **Library** (the same choice, in the same words), or let the next sync do it
(see [Upgrade automatically when I sync](#upgrade-automatically-when-i-sync)). For music
you imported from your own folders, the first check of each file is spread over several runs (see
[Your existing music](#your-existing-music)).

**Quit rekordbox first.** For each waiting track you see the file you have now (**Now**) and the new
one (**New**), side by side with the quality of each, and whether they are the same edit. A small player lets you
listen to both in the window before you choose. **Replace with lossless** puts the lossless audio in place of your
file either way; the only difference is what rekordbox sees, which you pick under **In rekordbox**:

- **Same track** (offered for any format, when it is the same edit; recommended). rekordbox keeps the track with your
  cue points, loops, beatgrid, playlists and play history. Discjockey points rekordbox's track at the lossless file
  itself, so it needs rekordbox **closed** (see [rekordbox](#rekordbox) for what it changes there).
  - An **AIFF** file gets the lossless audio put into it. If the new version starts a few milliseconds earlier or
    later, Discjockey shifts it so your cues still sit on the same beat. Before anything is overwritten, a checked
    copy of your old file is saved in `Superseded/<Folder>/` with "(lossy)" in its name. If the file was in
    `not_lossless/`, it moves up into the folder itself (unless a file with that name is already there). The file
    keeps its name.
  - An **MP3, M4A, WAV or other** file becomes a new file, `<Artist - Title>.aiff`, in the same folder; your old file
    moves to `Superseded/<Folder>/` under its own name. The new file is lined up with your old one to the sample, the
    way rekordbox's timeline sits against it, so your cues fit exactly. Discjockey needs rekordbox to have analysed the
    track for that. If it can't tell, or the track is in your Cloud Library, or the disk is too full, it does nothing
    for that track and says why; you can then use **New track**.
  - If rekordbox is open, Discjockey doesn't change its library: an AIFF still gets its new audio, and the To-do page
    ("Check in rekordbox") lists what to do by hand (right-click → **Reload Tag**, analyse the track again). A track
    that needs the change in rekordbox waits until you quit rekordbox.
  - Afterwards the To-do page ("Check in rekordbox") asks you to open rekordbox and have a look. On a USB stick the
    track still plays the old file until you rebuild the stick in rekordbox (see [rekordbox](#rekordbox)).
- **New track** (for a different edit, or versions that couldn't be compared). Your
  old file moves to `Superseded/` first, then the lossless
  file goes into the folder under the correct name, `<Artist - Title>.aiff` (files in
  `Library/` always carry the correct name; only a file that is in the way gets an ID added).
  When Discjockey can measure how rekordbox's timeline sits against your old file (it reads
  rekordbox's library for that, and never changes it) and the two versions are the same edit,
  the new file is lined up with your old one to the sample, so your cue points fit it exactly.
  rekordbox's **Relocate** (right-click the track) offers only files of the same type, so it
  works only when your old file is an AIFF too: relocate your old track to the new file by hand
  and analyse the track again. For any other old file, add the new file to rekordbox as a new
  track and set its cues there; your old track keeps playing the old file in `Superseded/`. When Discjockey can't measure
  rekordbox's timing, the new file is the download as it is: if the two versions are the same
  edit (they line up, maybe a few milliseconds apart), your cues and beatgrid still fit to
  within that difference; if they are a different edit, analyse the track again and set the
  cues again. Discjockey tells you which: the run report and the To-do page ("Check in
  rekordbox") list the track with the steps until you mark it as done.
- **Discard the new version.** The parked file is deleted and Discjockey never offers that file again.
- Or leave it: nothing changes, and it waits for next time.

### Upgrade automatically when I sync

With this switch on, which it is at first, the end of every sync does what **Upgrade all** does: **Same track** for the
upgrades that need no decision, the ones measured as the same edit as your file. A different edit, or two files
Discjockey can't compare, always waits for you on the To-do page. You see the switch in **Setup** (Downloads) and in
**Settings** under **Upgrades**; in the Terminal, `settings set auto-upgrade off` (or `on`; `settings show` says which it is)
does the same, with the program path from [When something breaks](#when-something-breaks) in front of it. Turned off,
a sync moves no file at all; **Upgrade all** still works by hand. Turning it on also covers the upgrades already
waiting.

- **Only while rekordbox is closed.** If rekordbox is open when the sync gets to the upgrades, nothing is upgraded in
  that sync, not even an AIFF (rekordbox may have the file loaded on a deck). The sync says "3 upgrades wait for
  rekordbox to be closed", and the To-do page marks those tracks "Waits for rekordbox to be closed". They go in at your
  next sync with rekordbox closed, or at once with **Upgrade all**. The Sync page tells you before you start when
  rekordbox is open and upgrades are waiting. If you open rekordbox while the upgrades run, the track in work is rolled
  back and the rest waits the same way. The sync never waits for rekordbox: what can't go in waits for the next one.
- **A track it can't do waits with its reason.** If rekordbox hasn't analysed the track, the timing can't be lined up,
  the track is in your Cloud Library, or the disk is too full, it stays in Upgrade ready with that reason. Later syncs
  leave it alone until something changes (rekordbox analyses the track again, a file changes, or there is more room
  on the disk), so a sync doesn't try it again each time. **Replace** and **Upgrade all** still try it whenever you
  press them.
- **One batch, one backup, one undo.** Each sync's upgrades are one batch with a copy of rekordbox's library made first
  (see [rekordbox](#rekordbox)). The sync's result list shows them under "Upgraded", and a line such as "Upgraded 12
  tracks; your cues stayed. 3 wait for rekordbox to be closed." The batch is one line under **Check in rekordbox**,
  where you can undo a track or, with **Undo all from this sync**, all of them. **Stop safely** stops between tracks; the
  rest is tried at the next sync.
- **In a script:** `sync read`, then `sync run [--plan …] --json` runs a sync and prints one JSON answer that includes
  these upgrades ([AGENTS.md](../AGENTS.md) lists it with the other commands).

**Several at once.** Select several tracks of **Upgrade ready** on the To-do page to replace or discard them
together ("Replace 5 with lossless"): ⌘-click adds or removes a track, ⇧-click selects a range, ⌘A the whole group,
and Esc goes back to one. **Upgrade all · 12** at the group's head selects the whole group; the panel then lists the
tracks and says how many keep their cues and how many need your choice and stay, and Replace runs Same track for
every track it can run for (✕ on a row leaves it out). Same track runs the tracks as one **batch**: one rekordbox
backup, a progress line ("3 of 8"), and **Stop**, which finishes the track it is on and keeps what is done ("Stopped
after 3 of 8"). **Resume · 5 left** (in the panel, and at the group's head while the batch waits) carries on with the rest
(Discjockey asks again for each track, so a track that changed meanwhile is skipped with its reason). If you open
rekordbox during a batch, Discjockey rolls back the track it was on, stops, and waits for you to quit rekordbox and
press Resume. A track it can't do is skipped with its reason and the others go on; the panel lists them when the
batch ends. A finished batch is one line under **Check in rekordbox** ("12 tracks upgraded · today · Same track"):
its panel has the steps for all of them in rekordbox (analyse them again; Reload Tag, by name, only for a track whose
names Discjockey couldn't write itself), every track with its new file and anything kept as you had edited it in
rekordbox, and **Done, checked in rekordbox** for the whole batch. Checks can be selected several at once too, like
upgrades, for one **Done** over all of them.

**Changed your mind?** Until you press **Done, checked in rekordbox**, the To-do page offers
**Undo the replace** under the track, **Undo all** under a batch (or **Undo** on one of its tracks), and **Undo 3**
for several checks selected: your old file goes back where it was, the new
version waits in `Upgrades ready/` again, and the upgrade is offered as before. For Same track, Discjockey also puts
rekordbox's track back (it needs rekordbox closed, and keeps cue points you added in the meantime; text you changed
yourself stays too). Discjockey refuses a track if either file was changed since (for example edited by another
program) or if you relocated the track in rekordbox; the others in the batch are still undone, and the refused ones
are listed. After **Done** there is no undo; for a swap Discjockey then deletes the copy of the new version it kept
for the undo, and the backup of rekordbox's library is released.

A replace, a batch and an undo are safe to interrupt. If Discjockey or the Mac stops in the middle of one, Discjockey
finishes it or puts your old file back the next time it works on your library; a batch it was running is stopped,
and **Resume** carries on.

`Upgrades ready/` only holds Discjockey's own downloads. If you delete a file there by hand,
Discjockey simply forgets it. If you buy the track or it gets downloaded again, the waiting
version is removed because it's no longer needed.

## Making files AIFF

A downloaded file is always a 16-bit, 44.1 kHz AIFF with its clean name. Music you added yourself keeps the format and the
name it came with, which is fine until a player won't play it. Three actions make such a file what a download is. You
start them from a file's details or from several selected files, in the **Library** and in **To-do**'s CDJ group
(below), and **Make AIFF…** in the Library does a whole view: **Every file becomes a 16-bit/44.1 kHz AIFF, the format
every CDJ plays and every download has; your original stays in Superseded/.**

- **Convert to AIFF** (a track's details): the file becomes a new AIFF with the song's tags and cover and the name
  `Artist - Title.aiff`, in the same folder. The details first show what you have now, what it becomes and how much room
  it needs. The sound is the same: a 24-bit or 96 kHz original is reduced to 16-bit/44.1 kHz, and a lossy file (MP3,
  AAC, Opus) becomes an AIFF that sounds the same and takes 5 to 10 times the space, so Discjockey only does that
  when you pick the file yourself. The new file is lined up with rekordbox's timeline of your old one, so your cues stay
  on the same beat; for that rekordbox must have analysed the track.
- **Give it its clean name** (a track's details, for a file that is a clean AIFF already but is named something else, such
  as `01 Some Song.aiff`): only the name changes, to `Artist - Title.aiff`. Nothing is rendered and no room is needed.
  If another file already has that name, the song's ID is added.
- **Make all lossless files AIFF** (**Make AIFF…** at the top of the Library): every lossless file (FLAC, WAV, ALAC,
  AIFF in another depth or rate, and the rarer WavPack, APE and TTA) in the view on screen, whether that is All tracks,
  Not in a playlist, a playlist or a folder. The search and the quality filter don't narrow it; **select** the rows
  with ⌘A instead if you want a part. The details list what happens by kind ("FLAC → AIFF 40 · WAV → AIFF 12 · New tags
  7 · Clean name only 30"), the files it leaves as they are with the reason, the room it needs on each drive and that
  your originals (with their size) go to `Superseded/` on the same drive. A view with nothing to do says "Every lossless
  file here is a clean AIFF already." Lossy files only join when you select them, or through the CDJ group below.

**What is left alone.** Files Discjockey downloaded (they are clean AIFFs already), files on a drive that isn't connected
and files with no artist or title wait for another time and say why ("Left as they are"). A track with a better version
waiting under **Upgrade ready** is left to that: **Same track** there makes the better version an AIFF in one step.
rekordbox's side is the same as for Same track (see [rekordbox](#rekordbox)): rekordbox must be **closed** when a file
that is in rekordbox changes ("Quit rekordbox before you start"), it must have analysed the track, the track must not be in
Cloud Library Sync, and Discjockey must be able to open this rekordbox version's library; otherwise the file is left
as it is and says why, with nothing changed. A file that isn't in rekordbox needs none of that. Your tracks keep their
cues, playlists and history.

**One batch, one backup, one undo.** Several files are one **batch**, as with Upgrade all: one copy of rekordbox's library
made first, a progress line ("Converting 3 of 52: Artist – Title"), **Stop** between files and **Resume · {k} left** where
you started it. It ends with "Made 52 files AIFF" and "{k} left as they are". The finished batch is one line under **Check
in rekordbox**. There is nothing to analyse again, because the sound is the same and Discjockey wrote rekordbox's text
itself; the one step is for a USB stick: it still plays the old files, so **Rebuild the stick** in rekordbox before your
next gig (only for tracks that are in rekordbox; a batch of clean names has no step). **Undo all {n}** (**Undo {n}**
when some can't be undone) puts the old files back with their old names and rekordbox's tracks back too, one file's
check says **Undo the conversion** or **Undo the clean name**, all until you press **Done, checked in rekordbox**. If
Discjockey or the Mac stops halfway, the file in work is finished or put back the next time it opens your library.

**Won't play well on CDJs.** A group on the **To-do** page (hint "CDJs refuse or stutter on these files") lists your own
files that the two players you meet in clubs, the CDJ-3000 and the CDJ-2000NXS2, refuse or stutter on:
- an MP3 or AAC file above 320 kbps, or above 48 kHz;
- a format they don't read at all: Opus, Vorbis, WMA, AC-3, WavPack, APE, TTA;
- a lossless file that isn't 16- or 24-bit (32-bit float, 8-bit);
- a lossless file above 96 kHz or below 44.1 kHz.

Each row says why in a few words ("AAC 420 kbps · CDJs stop at 320"). **Convert all · {n}** at the group's head makes them all
AIFFs in one batch, and you can select some rows instead. FLAC, ALAC and 88.2/96 kHz files are not in the group: both
players play them. A file with a better version waiting is in **Upgrade ready** instead. A file Discjockey hasn't read
yet isn't listed until it has.

Playing on XDJ players (XDJ-RX3, XDJ-XZ, XDJ-700) or an older CDJ? They stop at 48 kHz and some don't play FLAC or ALAC: Make
all lossless files AIFF makes every lossless file one they play.

**In the Terminal:** `discjockey aiff convert <track>…`, `aiff convert --all [--in playlist:<name> | folder:<path> |
unlisted]`, `aiff convert --all --todo cdj` and `aiff rename <track>… | --all [--in …]` do the same, each with
`--dry-run` to see the plan first (`discjockey help aiff` lists them; add `--json` to any of them for one JSON answer).
They are for scripts and agents; the window's buttons are the way for everyone else.

## rekordbox

- Import the folders in `Library/` (inside your music folder) into rekordbox.
- The comment column shows where each file came from and how good it is.
- Discjockey doesn't move your files when you change the playlist order or a folder name, so rekordbox keeps
  finding them. If you move a file yourself (in Finder, or with **Tidy up**), rekordbox may show it as missing. Use
  rekordbox's Relocate to point it at the new place. Discjockey never renames a file when it moves it, so Relocate
  finds moved files by their file name. Auto Relocate searches only the folders set for it in rekordbox's
  settings: add your music folder there once, and it finds every moved file on its own.
  The only steps that give a file a new name are the ones you start yourself (Same track, Convert to AIFF and Give it its
  clean name), and each points rekordbox's track at the new name itself.
- When you add a bought copy, the old lossy file moves to `Superseded/`, and rekordbox's entry
  (with your cue points) goes with it. The bought file is a new entry: set the cues again,
  then remove the old entry. One case is different: when your copy gets exactly the old file's
  name in the same folder, rekordbox's entry now plays your copy, with the old cues and grid. Analyse
  it again in rekordbox and check that the cues sit on the beat.
- Discjockey can't add your copy while the song's drive isn't connected, or while the watched folder
  it is in isn't found; the place you drop it on says which, and takes no file until then.
- A better version still waiting for that song in `Upgrades ready/` is deleted when you add your copy; the
  place you drop it on says so beforehand.
- A lossless version from Qobuz replaces your file when you decide on the To-do page, or at the end of a sync while
  **Upgrade automatically when I sync** is on and the two files are the same edit (see [Upgrades](#upgrades)).

### When Discjockey changes rekordbox's library

Only **Same track**, **Convert to AIFF** and **Give it its clean name** do (see [Making files AIFF](#making-files-aiff)),
and only while rekordbox is closed (if rekordbox is open, they do nothing there and tell you; if you open rekordbox
while one works, the track it was on is rolled back and the batch stops). You start it on
the To-do page, or leave it to **Upgrade automatically when I sync**: with that switch on, which it is at first, a
sync also changes rekordbox's library at its end, for the same-edit upgrades only. They also refuse
when rekordbox's library looks unusual (a newer version it doesn't know, or rekordbox didn't close properly last
time: open rekordbox once and quit it normally).

- **What it changes** for the tracks it replaces or converts: the track's file name and place (it points at the new
  AIFF), the size and format details of the file, and the **text columns**: title, artist, album, label, ISRC and the comment,
  so you don't need to Reload Tag.
- **What it never changes:** cue points, loops, the beatgrid, key, BPM, rating, colour, My Tags, play counts,
  playlists, history and artwork. It never edits or deletes an existing artist, album or label in rekordbox (it
  reuses the one with the same name, or adds a new one).
- **The text-column rule: your edits are safe.** A name, title, album, label or ISRC is only changed where rekordbox
  still shows what the old file's tag says; if you edited it in rekordbox, it stays and the result says "Kept your
  own title in rekordbox." The comment is written only when it is empty or is Discjockey's own quality line (like
  "Qobuz FLAC · verified lossless"); Mixed In Key values and your own notes in the comment are left alone.
- **Backups.** Before the first change of a batch, Discjockey copies rekordbox's library and the analysis files of the
  tracks it will change into `.discjockey/rekordbox/backups/` in your music folder. One backup serves a whole batch.
  Discjockey keeps the backups an undo still needs, plus the newest three. The Terminal commands under [When something breaks](#when-something-breaks)
  list them.
- **Undo** puts the track back, field by field, and keeps what you did in rekordbox since (see [Upgrades](#upgrades)).
- **A USB stick** you exported before the replace still plays the old file, and Discjockey doesn't write to sticks.
  Rebuild the stick in rekordbox before your next gig. (After a batch, Discjockey says so.)
- **Cloud Library Sync:** tracks that rekordbox syncs to your account are not changed for now; Discjockey skips them
  with a reason.

## When something breaks

- **Every YouTube download fails with "403":** open Settings, This Mac, Programs and click **Update download tools**,
  then open Discjockey again.
- **Qobuz login fails:** open Settings, click Qobuz and sign in again. If it still fails, Qobuz may have changed
  something that a newer Discjockey fixes: Qobuz's part is updated with Discjockey itself.
- **Spotify says a playlist is not accessible:** it has to be your own playlist or a
  collaborative one.
- **Qobuz doesn't show a playlist:** it has to be public or one of yours. Check the link, or put `#` in front of
  the line.
- **"Another Discjockey run is still going":** wait until the other run has finished.
- **rekordbox looks wrong after a replace and you can't undo it:** quit rekordbox, then in the Terminal list the
  copies Discjockey made and put rekordbox's whole library back as one of them holds it (the commands are below).
  This drops every change you made in rekordbox since that backup, and Discjockey saves your current library first
  (its name is printed). Tracks Discjockey replaced after the backup point at their old files, which are in
  `Superseded/`: undo those replaces first (`batch list` shows them: `aiff:12` is batch 12), or Relocate them in rekordbox.
  `--dry-run` shows which tracks that would be, and changes nothing.

```
/Applications/Discjockey.app/Contents/MacOS/Discjockey rekordbox backups
/Applications/Discjockey.app/Contents/MacOS/Discjockey rekordbox restore <name> --dry-run
/Applications/Discjockey.app/Contents/MacOS/Discjockey rekordbox restore <name> --yes
/Applications/Discjockey.app/Contents/MacOS/Discjockey batch list
/Applications/Discjockey.app/Contents/MacOS/Discjockey batch undo aiff:<number> --yes
# In a checkout of the code, bin/discjockey takes the place of the long path.
```

`discjockey app install-command` makes the short name `discjockey`, so the long path above becomes just `discjockey`:
it writes a two-line script into `~/.local/bin` (`--dry-run` shows what it would do first; `--dir` names another
folder) and, when that folder is not on your PATH yet, says the line to add to `~/.zprofile`.

A command never asks you a question while it runs. One that does something you may want to think about twice (signing
out of a login, going back to an older yt-dlp, choosing a music folder that holds other files, undoing a batch, putting a
rekordbox backup back) answers without `--yes` with what it would do and the same line with `--yes` added; run that line
when you agree.

## Account risk

Downloading with streamrip is against Qobuz's terms of use. The pauses, the daily limit and
the automatic pause after repeated failures reduce the risk that Qobuz notices, but can't
remove it.

Reading your **Liked music** signs in to YouTube with your browser's login.
Many reads in a row can set off YouTube's bot check. Discjockey then leaves Liked music unread until tomorrow; its
songs stay where they are. With YouTube Premium it also pauses YouTube downloads for the rest of the day (Download
limits shows the warning sign). Leave the setting off, or read it rarely, if that worries you.

## Licence

Discjockey is free software under the GNU General Public License, version 3 (GPL-3.0); the full text is in
[LICENSE](../LICENSE). The programs it includes (ffmpeg, ffprobe, deno, yt-dlp and others) come with their own
licences: Settings → This Mac → **Show licences** opens them.

People who want to run Discjockey from its source code, or help with it, find the notes in
[CONTRIBUTING.md](../CONTRIBUTING.md). That is also where the Terminal version is described.
