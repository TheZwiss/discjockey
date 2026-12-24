// Fake mode only: downloads_view() from the fake state, the way views.downloads computes it (spec settings-setup §6.4).
import type { DownloadsAccount, DownloadsView, DownloadsViewSpotify, LastCheck, LimitCard } from '../types';
import { dateOnly, readStatus, type FakeState } from './data';
import { cards } from './limits';
import { BROWSER_NAMES } from './browsers';
import { withWords } from './accountWords';
import { spotifyPanel } from './settingsWords';

const PREMIUM_MIN_KBPS = 200;
const STREAMS = ['youtube_music', 'soundcloud', 'youtube'];
const SOURCE_OF = { youtube: 'youtube_music', soundcloud: 'soundcloud' } as const;

function cardState(c: LimitCard | undefined): 'paused' | 'used_up' | null {
  if (!c) return null;
  if (c.paused) return 'paused';
  return c.allowance && c.used >= c.allowance ? 'used_up' : null;
}

/** Spotify's state beside the ladder, as views.spotify_view finds it: connected; else left out (skipped, no switched-on
 *  Spotify line); else not connected (a Client ID is saved); else not set up. */
export function spotifyView(s: FakeState): DownloadsViewSpotify {
  // no music folder: no playlists.txt, so no line is Spotify's (the engine's `_logins()` answers none)
  const used = s.setup.music.state === 'ok' && readStatus(s).services.some((x) => x.service === 'spotify');
  return spotifyPanel(s.setup.spotify_app, s.setup.spotify_login, s.spotifyUser ?? 'DJ One', s.setup.spotify_skipped, used);
}

/** A YouTube login's `liked_only` after a check (`Settings.with_check`; a login saved again starts from `false` with no
 *  check): a check that found no Premium sets it, one that found Premium clears it, any other failure leaves it as it
 *  was. SoundCloud's is never set. */
export function likedOnlyAfter(service: 'youtube' | 'soundcloud', old: { likedOnly?: boolean; lastCheck?: LastCheck | null },
  check: { ok: boolean; problem: string | null }): boolean {
  if (service !== 'youtube') return false;
  if (check.ok) return false;
  if (check.problem === 'no_premium') return true;
  return !!old.likedOnly || old.lastCheck?.problem === 'no_premium';
}

export function downloads(s: FakeState): DownloadsView {
  const byService = new Map(cards(s).map((c) => [c.service, c]));
  // no music folder: the engine counts an empty library
  const live = s.setup.music.state === 'ok' ? s.tracks.filter((t) => t.in_playlists && !t.hidden) : [];
  const lossy = live.filter((t) => t.status === 'not_lossless' && t.source && STREAMS.includes(t.source));
  const premium = (t: { kbps?: number }) => (t.kbps ?? 0) >= PREMIUM_MIN_KBPS;
  const q = s.qobuzLastCheck ?? null;
  const qstate = s.qobuzSkipped ? 'skipped' : !s.setup.qobuz || (q && !q.ok) ? 'off'
    : cardState(byService.get('qobuz')) ?? 'on';
  const account = (service: 'youtube' | 'soundcloud') => {
    const a = s.accounts[service];
    const check = a?.lastCheck ?? null;
    const state: DownloadsAccount['state'] = !a ? 'off'
      : check && !check.ok ? (check.problem === 'no_premium' ? 'no_premium' : check.problem === 'cookies_unreadable' ? 'unreadable' : 'off')
      : cardState(byService.get(service)) ?? 'on';
    // Settings.download_accounts: a YouTube login whose check found no Premium, or kept only for Liked music, downloads nothing
    return { state, browser: a?.browser ?? null, browser_name: a ? BROWSER_NAMES[a.browser] : null,
      profile: a?.profile ?? null, profile_name: a ? a.profileName ?? null : null, last_check: check,
      tracks: lossy.filter((t) => t.source === SOURCE_OF[service] && premium(t)).length,
      download_account: !!a && !(service === 'youtube' && (a.likedOnly || check?.problem === 'no_premium')) };
  };
  return withWords({
    qobuz: { state: qstate, last_check: q, tracks: live.filter((t) => t.source === 'qobuz').length },
    youtube: account('youtube'), soundcloud: account('soundcloud'),
    library: { lossless: live.filter((t) => t.status === 'lossless' && !t.unchecked).length,
      account: lossy.filter(premium).length, free: lossy.filter((t) => !premium(t)).length },
  }, dateOnly(s.now));
}
