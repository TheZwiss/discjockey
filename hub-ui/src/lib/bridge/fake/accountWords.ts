// Fake mode only: the words and decisions of the download sources (Settings' rows, the account panels, Setup's cards
// and the source ladder), one function for each of discjockey/words.py and hub/views.py that says a fact of them
// (phase 6, V6.11). Same names (camelCase), same arguments, same answers: the parity cases
// (tests/fixtures/parity/settings.json) run each one here and in Python. `today` is an ISO date, as in Python.
import type { Confirm, DownloadsAccount, DownloadsView, DownloadsViewQobuz, HrefKind, LadderChip, LadderRung, RungId, Service,
  Tone } from '../types';
import { dayMonth } from './limitsWords';

type AccountService = Exclude<Service, 'qobuz'>;
/** What the words of a source read of it (the facts of `DownloadsAccount` / `DownloadsViewQobuz`). */
type AccountFacts = Pick<DownloadsAccount, 'state' | 'browser' | 'browser_name' | 'profile_name' | 'last_check'>;
type QobuzFacts = Pick<DownloadsViewQobuz, 'state' | 'last_check'>;
type Rung = AccountFacts | QobuzFacts;
type State = DownloadsAccount['state'];

// ---------- words.py: Accounts and the source ladder ----------

export const SERVICE_TITLES: Record<Service, string> = { qobuz: 'Qobuz', youtube: 'YouTube Premium', soundcloud: 'SoundCloud Go+' };
const SITE: Record<AccountService, string> = { youtube: 'YouTube', soundcloud: 'SoundCloud' };
const PLAN: Record<AccountService, string> = { youtube: 'Premium', soundcloud: 'Go+' };
const WHAT_IT_GIVES: Record<Service, string> = {
  qobuz: 'lossless for most songs', youtube: 'about 256 kbps instead of 130', soundcloud: 'about 256 kbps instead of 130',
};
const GAIN_KBPS = { with: 256, without: 130 } as const;
export const SIGN_OUT_BODY = 'Discjockey forgets which browser holds the login. '
  + 'Downloads use the free streams until you sign in again; your browser stays signed in.';
const SIGN_OUT_LABEL = 'Sign out';

const join = (...parts: (string | null | undefined | false)[]) => parts.filter(Boolean).join(' · ');
const capital = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
type Said = [row: string, title: string, sub: string | null];

export const browserLabel = (browserName: string, profileName: string | null): string =>
  (profileName ? `${browserName} (${profileName})` : browserName);

/** "checked today" / "checked 21 Oct" for a saved check; '' without one, and without a `today` (the title never says when). */
function checked(rung: Rung, today: string | null): string {
  const at = rung.last_check?.at;
  if (!at || today === null) return '';
  return at.slice(0, 10) === today ? 'checked today' : `checked ${dayMonth(at, today)}`;
}

function accountSaid(service: AccountService, a: AccountFacts, today: string | null): Said {
  const where = a.browser_name ? browserLabel(a.browser_name, a.profile_name) : null;
  const via = where ? `via ${where}` : null;
  const kbps = a.last_check?.kbps ? `${a.last_check.kbps} kbps` : null;
  const when = checked(a, today);
  switch (a.state) {
    case 'on': return [join(via, kbps, when), via ? `Signed in ${via}` : 'Signed in', join(kbps, when) || null];
    case 'no_premium':
      return service === 'youtube'
        ? ['no Premium · signed in for your Liked music', 'Signed in, no Premium',
          `Reads your Liked music; downloads stay at about ${GAIN_KBPS.without} kbps`]
        : ['signed in · Go+ not confirmed', 'Signed in · Go+ not confirmed', join('Discjockey still downloads with it', when)];
    case 'unreadable': {
      const text = `can't read the login in ${a.browser_name ?? 'the browser'}`;
      return [text, capital(text), when || null];
    }
    case 'paused': return ['paused today', 'Paused today', via ? `Signed in ${via}` : null];
    case 'used_up': return ["today's downloads used up", "Today's downloads used up", via ? `Signed in ${via}` : null];
    default: {
      if (!a.browser) return ['not set up', 'Not set up yet', null];
      const text = `not signed in any more${a.browser_name ? ` in ${a.browser_name}` : ''}`;
      return [text, capital(text), when || null];
    }
  }
}

function qobuzSaid(q: QobuzFacts, today: string | null): Said {
  const when = checked(q, today);
  switch (q.state) {
    case 'on': return [join('signed in', when), 'Signed in', when || null];
    case 'skipped': return ['left out', 'Left out', 'Discjockey starts at the other sources'];
    case 'paused': return ['paused today', 'Paused today', 'Signed in'];
    case 'used_up': return ["today's downloads used up", "Today's downloads used up", 'Signed in'];
    default:
      return q.last_check && !q.last_check.ok
        ? ["Qobuz didn't accept the login", "Qobuz didn't accept the login", when || null]
        : ['not set up', 'Not set up yet', null];
  }
}

const said = (service: Service, rung: Rung, today: string | null): Said =>
  (service === 'qobuz' ? qobuzSaid(rung as QobuzFacts, today) : accountSaid(service, rung as AccountFacts, today));

export function accountRow(service: Service, rung: Rung, today: string): string {
  const row = said(service, rung, today)[0];
  return row === 'not set up' ? `not set up · ${WHAT_IT_GIVES[service]}` : row;
}
export const accountTitle = (service: Service, rung: Rung): string => said(service, rung, null)[1];
export const accountSub = (service: Service, rung: Rung, today: string): string | null => said(service, rung, today)[2];
export function accountCompact(service: Service, rung: Rung, today: string): string {
  const row = said(service, rung, today)[0];
  return row === 'not set up' ? WHAT_IT_GIVES[service] : row;
}

type Counts = { qobuz: { tracks: number }; library: { lossless: number; account: number; free: number } };

export function gainLine(service: Service, d: Counts): string | null {
  if (service === 'qobuz') return d.qobuz.tracks > 0 ? `${d.qobuz.tracks} of your tracks came from Qobuz.` : null;
  return d.library.free > 0 ? `${d.library.free} of your tracks came from free streams at about ${GAIN_KBPS.without} kbps.` : null;
}
export const gainCaption = (service: AccountService): string => `with ${PLAN[service]} · about ${GAIN_KBPS.without} without`;
export const qobuzShareText = (total: number): string => (total ? `lossless from Qobuz · of ${total}` : 'lossless from Qobuz · 16-bit AIFF');
export const signOutTitle = (service: Service): string => `Sign out of ${SERVICE_TITLES[service]}?`;

const CHIP_WORDS: Partial<Record<State, (service: AccountService) => string>> = {
  on: () => 'signed in', no_premium: (s) => `${PLAN[s]} not confirmed`, paused: () => 'paused today, see Download limits',
  used_up: () => 'used up today, see Download limits', unreadable: () => "the login can't be read",
};
export const ladderChipLabel = (service: AccountService, state: State): string =>
  `${SERVICE_TITLES[service]}: ${CHIP_WORDS[state]?.(service) ?? 'not set up'}`;

/** Each source's state as the ladder sees it (an account that is no download account is `off`), and whether the
 *  Premium rung is lit. */
type Seen = { qobuz: DownloadsViewQobuz['state']; youtube: State; soundcloud: State; accounts: boolean };
const ACCOUNTS: AccountService[] = ['youtube', 'soundcloud'];

function qobuzRungText(state: Seen['qobuz'], compact: boolean): string {
  if (state === 'on') return 'signed in';
  if (state === 'paused' || state === 'used_up') {
    const what = state === 'paused' ? 'paused today' : 'used up today';
    return compact ? what : `signed in · ${what}`;
  }
  return state === 'skipped' ? 'not used' : 'not signed in';
}

function premiumRungText(l: Seen, compact: boolean): string {
  const on = ACCOUNTS.filter((a) => l[a] === 'on');
  if (on.length === 2) return compact ? 'through Premium and Go+' : `through ${SERVICE_TITLES.youtube} and ${SERVICE_TITLES.soundcloud}`;
  if (on.length === 1) return `through ${SERVICE_TITLES[on[0]]}`;
  if (l.accounts) return compact ? 'Go+ not confirmed' : 'through SoundCloud · Go+ not confirmed';
  for (const a of ACCOUNTS) {
    const s = l[a];
    if (s === 'paused' || s === 'used_up') return `${compact ? SITE[a] : SERVICE_TITLES[a]} ${s === 'paused' ? 'paused today' : 'used up today'}`;
    if (s === 'unreadable') return `can't read the ${SITE[a]} login`;
  }
  return compact ? 'needs Premium or Go+' : `needs ${SERVICE_TITLES.youtube} or ${SERVICE_TITLES.soundcloud}`;
}

function ladderRungText(rung: RungId, l: Seen, compact: boolean): string {
  if (rung === 'qobuz') return qobuzRungText(l.qobuz, compact);
  if (rung === 'premium') return premiumRungText(l, compact);
  if (rung === 'own') return compact ? 'no login needed' : 'SoundCloud download button · no login needed';
  return compact ? 'the last resort' : 'YouTube Music, SoundCloud, YouTube · the last resort';
}

function ladderLine(l: Seen): string {
  const qobuz = l.qobuz === 'on' || l.qobuz === 'paused' || l.qobuz === 'used_up';  // paused or used up, it comes back by itself
  if (qobuz && l.accounts) {
    return `Songs Qobuz doesn't have come in at about ${GAIN_KBPS.with} kbps through ${SERVICE_TITLES[l.youtube === 'on' ? 'youtube' : 'soundcloud']}.`;
  }
  if (qobuz) return `Songs Qobuz doesn't have come from free YouTube at about ${GAIN_KBPS.without} kbps.`;
  if (l.accounts) return "Without Qobuz nothing comes in lossless, except the artists' own files.";
  return `Without Qobuz or an account, most songs come in at about ${GAIN_KBPS.without} kbps.`;
}

// ---------- views.py: the fields of a source, Qobuz's share, the ladder, the sign-out question ----------

/** The mark of a source's state: good signed in, warn something to look at, problem the login is gone or can't be read,
 *  none nothing to say (not set up, left out, YouTube without Premium: it never downloads, so no tick). */
function accountTone(service: Service, rung: Rung): Tone {
  switch (rung.state) {
    case 'on': return 'good';
    case 'paused': case 'used_up': return 'warn';
    case 'no_premium': return service === 'youtube' ? 'none' : 'warn';
    case 'unreadable': return 'problem';
    case 'skipped': return 'none';
    default:
      if (service === 'qobuz') return rung.last_check && !rung.last_check.ok ? 'problem' : 'none';
      return (rung as AccountFacts).browser ? 'problem' : 'none';
  }
}

const limitsKind = (state: string): HrefKind | null => (state === 'paused' || state === 'used_up' ? 'limits' : null);

type AccountViewFields = Pick<DownloadsAccount, 'name' | 'tone' | 'card_tone' | 'works' | 'href_kind' | 'row_text' | 'compact_text' | 'title_text'
  | 'sub_text' | 'gain_text'> & { gain_caption_text?: string };

export function accountView(service: Service, rung: Rung, downloads: Counts, today: string): AccountViewFields {
  const tone = accountTone(service, rung);
  return {
    name: SERVICE_TITLES[service], tone, card_tone: tone === 'good' || tone === 'warn' || tone === 'problem' ? tone : 'default' as const,
    works: rung.state === 'on' || rung.state === 'paused' || rung.state === 'used_up', href_kind: limitsKind(rung.state),
    row_text: accountRow(service, rung, today), compact_text: accountCompact(service, rung, today),
    title_text: accountTitle(service, rung), sub_text: accountSub(service, rung, today), gain_text: gainLine(service, downloads),
    ...(service === 'qobuz' ? {} : { gain_caption_text: gainCaption(service) }),
  };
}

export function qobuzShare(d: Counts): { share: number | null; total: number; share_text: string } {
  const total = d.library.lossless + d.library.account + d.library.free;
  return { share: total ? Math.min(1, d.qobuz.tracks / total) : null, total, share_text: qobuzShareText(total) };
}

export const signOutConfirm = (service: AccountService): Confirm =>
  ({ title: signOutTitle(service), body: SIGN_OUT_BODY, confirm_label: SIGN_OUT_LABEL, tone: 'danger' });

const chipTone = (state: State): Tone => (state === 'on' ? 'good' : state === 'no_premium' || state === 'paused' || state === 'used_up' ? 'warn' : 'none');

type LadderIn = { qobuz: { state: DownloadsViewQobuz['state'] }; youtube: { state: State; download_account: boolean };
  soundcloud: { state: State; download_account: boolean } };

/** The ladder from the download accounts, not the login states (see views.ladder): an account that is no download
 *  account is `off`; SoundCloud saved without confirmed Go+ is still used and lights the Premium rung. */
export function ladder(d: LadderIn): { ladder: LadderRung[]; ladder_text: string } {
  const chips: LadderChip[] = ACCOUNTS.map((service) => {
    const state = d[service].download_account ? d[service].state : 'off';
    return { service, state, tone: chipTone(state), label_text: ladderChipLabel(service, state), href_kind: limitsKind(state) };
  });
  const state = { youtube: chips[0].state, soundcloud: chips[1].state };
  const seen: Seen = { qobuz: d.qobuz.state, ...state,
    accounts: ACCOUNTS.some((s) => state[s] === 'on' || (s === 'soundcloud' && state[s] === 'no_premium')) };
  const lit: Record<RungId, boolean> = { qobuz: seen.qobuz === 'on' || seen.qobuz === 'paused' || seen.qobuz === 'used_up',
    own: true, premium: seen.accounts, free: true };
  return {
    ladder: (['qobuz', 'own', 'premium', 'free'] as const).map((rung) => ({ rung, lit: lit[rung],
      text: ladderRungText(rung, seen, false), compact_text: ladderRungText(rung, seen, true), chips: rung === 'premium' ? chips : [] })),
    ladder_text: ladderLine(seen),
  };
}

/** A `DownloadsView` before its words: each source's facts, as the engine reads them (`download_account` where it is
 *  known: the engine's `Settings.download_accounts`; else an account that is not set up, or a YouTube login without
 *  Premium, is none). */
export type DownloadsFacts = {
  qobuz: Pick<DownloadsViewQobuz, 'state' | 'last_check' | 'tracks'>;
  youtube: AccountFacts & Pick<DownloadsAccount, 'profile' | 'tracks'> & { download_account?: boolean };
  soundcloud: AccountFacts & Pick<DownloadsAccount, 'profile' | 'tracks'> & { download_account?: boolean };
  library: { lossless: number; account: number; free: number };
};

/** The whole `DownloadsView`: the facts and every field the engine adds (`views.downloads`). The fake's `downloads_view`,
 *  the window's tests and the gallery build their views from facts with it. */
export function withWords(f: DownloadsFacts, today: string): DownloadsView {
  const share = qobuzShare(f);
  const account = (service: AccountService): DownloadsAccount => {
    const a = f[service];
    const download_account = a.download_account ?? (a.state !== 'off' && !(service === 'youtube' && a.state === 'no_premium'));
    return { ...a, ...accountView(service, a, f, today), gain_caption_text: gainCaption(service), download_account,
      sign_out_confirm: signOutConfirm(service) };
  };
  const youtube = account('youtube'), soundcloud = account('soundcloud');
  return {
    qobuz: { ...f.qobuz, ...accountView('qobuz', f.qobuz, f, today), share: share.share, share_text: share.share_text },
    youtube, soundcloud, library: { ...f.library, total: share.total }, ...ladder({ qobuz: f.qobuz, youtube, soundcloud }),
  };
}
