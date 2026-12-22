// Fake scenarios of the Settings page (fake mode only): open them with ?scenario=settings:<name>. Setup stays complete
// in all of them (an incomplete one sends the window to Setup once per session).
import type { PageFake } from '$lib/bridge/fake/bridge';
import { account, at, check, chrome, safari, signedQobuz } from '$lib/bridge/fake/logins';
import type { FakeState } from '$lib/bridge/fake/data';
import { scenarios as library } from '../library/fake';

/** `crates` and `crates_busy`: the library page's folders at their fullest (Rekordbox Library's crates, Albums' 312,
 *  Vinyl Rips away), Edits switched out of the sidebar as in the mockup */
function crates(s: FakeState): void {
  library!.first_look(s);
  s.crateShown['/Users/you/Music/Rekordbox Library/Edits'] = false;
}

// states whose quit is refused, as while a change is still being written
const quitBusy = new WeakSet<FakeState>();
// states whose Update download tools can't reach the download server
const updateFails = new WeakSet<FakeState>();
// states whose tool versions can't be read
const toolsUnread = new WeakSet<FakeState>();
// states whose update / Go back never finishes (the busy line stays for its shot)
const toolsHeld = new WeakSet<FakeState>();
// states whose programs check (setup_check_tools) fails altogether: a bridge failure, not a state the engine can make
// (it finds the programs itself and answers `setup_status`' Programs row from the same scan, so the row stays "all
// there" while the panel shows the failure and its retry)
const checkFails = new WeakSet<FakeState>();
// states whose reads of the page itself (downloads_view, setup_check_tools, watched_folders) never answer
const pageReadsHeld = new WeakSet<FakeState>();
const held = <T>() => new Promise<T>(() => {});

const fake: PageFake = {
  scenarios: {
    // Upgrades (issue 33 stage C): the switch on (the default) / off
    'upgrades-on'(s) { signedQobuz(s); s.setup = { ...s.setup, auto_upgrade: true }; },
    'upgrades-off'(s) { signedQobuz(s); s.setup = { ...s.setup, auto_upgrade: false }; },
    // Watched folders with crates: the switches of the picked folder (Rekordbox Library, Edits off; Albums: too many)
    crates,
    // the same while a running job holds the library file: a switch's save answers busy, the row goes back (a toast)
    crates_busy(s) { crates(s); s.briefBusy = true; },
    // Incoming's crates while its import runs (start_import): one more crate arrives on every step of it
    crates_importing(s) { library!.crates_importing(s); },
    // DJ Stick Jan as the real engine read it during an import (library's crates_import_recorded): its crates stay,
    // the row's waiting count goes down while start_import runs
    crates_import_recorded(s) { library!.crates_import_recorded(s); },
    // six watched folders (the Library, Rekordbox Library, Albums, Vinyl Rips and two more): the list must give way to the switches
    crates_many_folders(s) {
      crates(s);
      for (const [path, files] of [['/Users/you/Music/Warehouse Rips', 86], ['/Users/you/Music/Festival Sets', 41]] as const) {
        s.imp.folders.push({ id: s.imp.nextId++, path, kind: 'import', offline: false, imported: files, waiting: 0, redownload: 0 });
      }
    },
    // the user's case: Qobuz only; YouTube's login is in Chrome's second profile (found → Use this login)
    'yt-found'(s) {
      signedQobuz(s);
      s.browsers = { youtube: [chrome(['Profile 2']), safari()], soundcloud: [chrome(), safari()] };
    },
    // no login anywhere; Sign in never sees one (the waiting state stays for its shot)
    'yt-waiting'(s) { signedQobuz(s); s.browsers = { youtube: [chrome(), safari()] }; s.signInWaits = true; },
    // everything works: Qobuz, YouTube Premium via Chrome (DJ), SoundCloud Go+ via Chrome
    all(s) {
      signedQobuz(s);
      s.accounts.youtube = account(s, 'youtube');
      s.accounts.soundcloud = account(s, 'soundcloud', { profile: null, profileName: null });
      s.browsers = { youtube: [chrome(['Profile 2']), safari()], soundcloud: [chrome(['Default']), safari()] };
    },
    // YouTube is signed in, but the account has no Premium (its last check)
    'no-premium'(s) {
      signedQobuz(s);
      s.accounts.youtube = account(s, 'youtube', { lastCheck: check(s, { ok: false, problem: 'no_premium', kbps: 160 }) });
    },
    // the saved YouTube login is gone (its last check found none)
    'signed-out'(s) {
      signedQobuz(s);
      s.accounts.youtube = account(s, 'youtube', { lastCheck: check(s, { ok: false, problem: 'not_logged_in', kbps: null }) });
      s.browsers = { youtube: [chrome(), safari()] };
    },
    // only Safari, without Full Disk Access
    safari(s) { signedQobuz(s); s.browsers = { youtube: [{ ...safari(), default: true }], soundcloud: [{ ...safari(), default: true }] }; },
    // no browser Discjockey knows
    'no-browsers'(s) { signedQobuz(s); s.browsers = { youtube: [], soundcloud: [] }; },
    // YouTube stopped itself today (three failed downloads)
    paused(s) {
      signedQobuz(s);
      s.accounts.youtube = account(s, 'youtube', { signals: [{ time: at(s, 11), kind: 'auto_stop',
        message: 'YouTube Premium paused for today after 3 failed downloads.' }] });
    },
    // Qobuz didn't accept the saved login at its last check
    'qobuz-rejected'(s) {
      s.qobuzLastCheck = { ok: false, problem: 'login_failed', kbps: null, at: at(s) };
    },
    // deno is missing
    'tools-missing'(s) { signedQobuz(s); s.setup = { ...s.setup, tools: { ...s.setup.tools, deno: false } }; },
    // Spotify is set up but not connected: the engine counts Setup as unfinished then (a step still to do), so the window
    // opens Setup once per session; the shot waits for that and goes on to Settings, as a person who signed out in the
    // session does
    'spotify-off'(s) {
      signedQobuz(s);
      s.setup = { ...s.setup, spotify_login: false };
    },
    // "I don't use Spotify" in Setup, every playlist on Qobuz: Spotify is left out, no problem (plan stage 3, D1)
    'spotify-skipped'(s) {
      signedQobuz(s);
      s.setup = { ...s.setup, spotify_app: false, spotify_login: false, spotify_skipped: true };
      s.playlists = s.playlists.filter((p) => /qobuz\.com/.test(p.link));
    },
    // the licences folder is missing from this copy: Show licences is refused
    'licences-missing'(s) { signedQobuz(s); s.licensesMissing = true; },
    // the update check had no answer (offline): About shows the version only
    'update-unknown'(s) { signedQobuz(s); s.appUpdate = { state: 'unknown', current: '1.0.0', latest: null, url: null }; },
    // setup_status is not answered, so the window has no status: the page says so and its rows and cards stay empty
    'status-unreachable'(s) { signedQobuz(s); s.unanswered = ['setup_status']; },
    // the reads the page makes itself never answer: the ladder, the panel and the folders row show their loading state
    loading(s) { signedQobuz(s); pageReadsHeld.add(s); },
    // Change… saves the new folder, but quit is refused (still busy): the row says it is saved for the next start
    'music-quit-busy'(s) { signedQobuz(s); s.pick = '/Volumes/DJ SSD/Discjockey'; quitBusy.add(s); },
    // yt-dlp was updated and Discjockey reopened; Go back is offered
    'tools-updated'(s) {
      signedQobuz(s);
      s.downloadTools = { ...s.downloadTools,
        'yt-dlp': { version: '2026.10.28', source: 'updated', waiting: null, previous: '2026.10.21' } };
    },
    // an update finished but Discjockey wasn't opened again yet
    'tools-waiting'(s) {
      signedQobuz(s);
      s.downloadTools = { ...s.downloadTools,
        'yt-dlp': { version: '2026.10.21', source: 'built_in', waiting: '2026.10.28', previous: '2026.10.21' } };
    },
    // Update download tools can't reach the download server
    'tools-update-fails'(s) { signedQobuz(s); updateFails.add(s); },
    // the download tools' versions couldn't be read (setup_check_tools answers without them)
    'tools-unread'(s) { signedQobuz(s); toolsUnread.add(s); },
    // Update download tools is running (it never finishes here)
    'tools-updating'(s) { signedQobuz(s); toolsHeld.add(s); },
    // Go back is running (it never finishes here)
    'tools-going-back'(s) {
      signedQobuz(s);
      s.downloadTools = { ...s.downloadTools,
        'yt-dlp': { version: '2026.10.28', source: 'updated', waiting: null, previous: '2026.10.21' } };
      toolsHeld.add(s);
    },
    // the programs check fails at the bridge (the cards give way to a retry); the Programs row, read apart, still says all there
    'tools-check-fails'(s) { signedQobuz(s); checkFails.add(s); },
    // a Discjockey run in the terminal holds the library
    console(s) { signedQobuz(s); s.console_running = true; },
  },
  overrides: {
    quit: (ctx, base) => async () => quitBusy.has(ctx.s)
      ? { ok: false, kind: 'busy', message: 'Discjockey is still busy with a change. Wait until it has finished, then quit.' }
      : base(),
    downloads_view: (ctx, base) => () => pageReadsHeld.has(ctx.s) ? held() : base(),
    watched_folders: (ctx, base) => () => pageReadsHeld.has(ctx.s) ? held() : base(),
    setup_check_tools: (ctx, base) => async () => {
      if (pageReadsHeld.has(ctx.s)) return held();
      if (checkFails.has(ctx.s)) {
        return { ok: false as const, kind: 'failed' as const, message: "Discjockey couldn't check the programs on this Mac. Try again in a moment." };
      }
      const r = await base();
      return r.ok && toolsUnread.has(ctx.s) ? { ...r, download_tools: null,
        download_tools_problem: "Discjockey couldn't read the download tools' versions. Check again in a moment." } : r;
    },
    rollback_tools: (ctx, base) => async () => toolsHeld.has(ctx.s)
      ? ctx.startJob('rollback_tools', null, () => undefined)
      : base(),
    update_tools: (ctx, base) => async () => toolsHeld.has(ctx.s)
      ? ctx.startJob('update_tools', null, () => undefined)
      : updateFails.has(ctx.s)
      ? ctx.startJob('update_tools', null, (finish) => setTimeout(() => finish(false, null, 'offline',
        "Couldn't reach the download server. Check your internet connection and try again. Nothing was changed."),
      800 / ctx.speed))
      : base(),
  },
};
export const scenarios = fake.scenarios;
export const overrides = fake.overrides;
export default fake;
