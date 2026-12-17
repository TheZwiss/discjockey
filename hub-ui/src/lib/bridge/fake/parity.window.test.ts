// The parity cases on the window's own functions, where it still has one (tests/fixtures/parity/*.json): each adapter
// calls the window function with its signature and says its answer in the engine's field names; only the fields the
// window function makes are compared (`subset`). Cases of an engine-only function are listed in ENGINE_ONLY_FNS by
// function. When the window drops a function, its adapter goes and its cases are listed there; the engine's cases stay.
// The finished clusters (Download limits, Playlists) left no adapter; the accounts cluster (V6.11) has one for each
// function its window files still have, until the window reads the engine's fields (W11a). Where the window and the
// engine differ on purpose the case is listed in ENGINE_ONLY_IDS (the engine's rule wins).
import { describe, expect, it } from 'vitest';
import { compactLine, gainCaption, gainLine, isWorking, panelLine, qobuzShare, SERVICE_TITLES, type AccountService } from '../../components/accountModel';
import { chipLabel, chipTone, ladderLine, ladderState, limitsHref, premiumWords, qobuzLit, qobuzWords } from '../../components/ladderModel';
import { rowLine, type RowContext } from '../../../pages/settings/settingsModel';
import type { DownloadsView, Service } from '../types';
import { withWords, type DownloadsFacts } from './accountWords';
import { CASES, type ParityCase } from './parityCases';

/** The functions the window has no copy of: the engine says them (the Download limits page, V6.9, window W9a; the
 *  Playlists page and AddRow, V6.10, window W9b), the page reads the fields. */
const ENGINE_ONLY_FNS = new Set(['assessment', 'backlog', 'clears_text', 'compare_days', 'compare_run', 'day_label', 'day_tooltip',
  'default_service', 'downloads_count', 'extra_options', 'last_download', 'service_status', 'signal_latest', 'signals_by_kind',
  'suggestion', 'today_line', 'verdict_sub', 'verdict_title', 'zone_index', 'zone_range', 'zone_tone',
  'signal_title', 'limit_suggestion', 'signals_card', 'left_today', 'days_used', 'usage_day', 'zone_rows',
  'change_folders', 'folder_problem', 'listed', 'move_routes', 'overlap_cards', 'playlist_found_line', 'playlist_info',
  'playlist_lossless', 'playlist_read_line', 'playlist_remove_confirm', 'playlist_setup', 'playlist_track_marks', 'tracks_move',
  'undo_counts', 'rows_text', 'overlap_unit', 'overlap_text', 'folders_change', 'undo_going', 'checklist_text', 'unknown_text',
  'sign_out_confirm' /* accountFlow.signOut asks inline */]);

/** The cases where the engine's rule differs from the window's on purpose (the Premium rung follows `download_account`,
 *  the window's `downloadState` only turns a YouTube `no_premium` into `off`): a liked-only YouTube login that is not
 *  `no_premium` is `off` in the engine and still itself in the window. */
const ENGINE_ONLY_IDS = new Set(['ladder_lit_liked_music_only_youtube_lights_nothing',
  'ladder_lit_liked_music_only_youtube_beside_soundcloud']);

const isEngineOnly = (c: ParityCase) => ENGINE_ONLY_FNS.has(c.fn) || ENGINE_ONLY_IDS.has(c.id);

type Obj = Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any

const OFF: DownloadsFacts['youtube'] = { state: 'off', browser: null, browser_name: null, profile: null, profile_name: null,
  last_check: null, tracks: 0 };
type Downloads = { qobuz: DownloadsFacts['qobuz']; youtube?: DownloadsFacts['youtube']; soundcloud?: DownloadsFacts['youtube'];
  library: DownloadsFacts['library'] };
/** The window's functions read a `DownloadsView`: the case's facts with every other source off. */
const viewOf = (d: Downloads): DownloadsView => withWords({ qobuz: d.qobuz, youtube: d.youtube ?? OFF, soundcloud: d.soundcloud ?? OFF,
  library: d.library }, '2026-10-22');
/** The window joins a day and its month with a no-break space, the engine with a plain one. */
const plain = (text: string | null) => (text === null ? null : text.replace(/\u00A0/g, ' '));
const nowOf = (today: string) => { const [y, m, d] = today.split('-').map(Number); return new Date(y, m - 1, d, 12); };

/** fn → the window's function on the case's arguments, in the engine's field names. */
const ADAPTERS: Record<string, (...args: any[]) => unknown> = { // eslint-disable-line @typescript-eslint/no-explicit-any
  account_view(service: Service, rung: DownloadsFacts['youtube'], downloads: Downloads, today: string) {
    const d = viewOf({ ...downloads, [service]: service === 'qobuz' ? { ...rung, tracks: downloads.qobuz.tracks } : rung });
    const now = nowOf(today), line = panelLine(service, d, now);
    return {
      name: SERVICE_TITLES[service], tone: line.tone,
      // AccountPanel's `tone`: the mark's colour for a card frame, else the plain look
      card_tone: line.tone === 'good' || line.tone === 'warn' || line.tone === 'problem' ? line.tone : 'default',
      works: isWorking(service, d), href_kind: limitsHref(service, rung.state) ? 'limits' : null,
      row_text: plain(rowLine(service, { downloads: d, now } as RowContext).text), compact_text: plain(compactLine(service, d, now).text),
      title_text: line.title, sub_text: plain(line.sub), gain_text: gainLine(service, d),
      ...(service === 'qobuz' ? {} : { gain_caption_text: gainCaption(service as AccountService) }),
    };
  },
  qobuz_share(downloads: Downloads) {
    const { share, total } = qobuzShare(viewOf(downloads));
    return { share, total };
  },
  ladder(downloads: { qobuz: { state: string }; youtube: { state: string }; soundcloud: { state: string } }) {
    const d = viewOf({ qobuz: { ...downloads.qobuz, last_check: null, tracks: 0 } as DownloadsFacts['qobuz'],
      youtube: { ...OFF, ...downloads.youtube } as DownloadsFacts['youtube'], soundcloud: { ...OFF, ...downloads.soundcloud } as DownloadsFacts['youtube'],
      library: { lossless: 0, account: 0, free: 0 } });
    const l = ladderState(d);
    const rung = (id: string, lit: boolean, text: string, compact: string, chips: unknown[] = []) =>
      ({ rung: id, lit, text, compact_text: compact, chips });
    return { // SourceLadder's `rungs`: the own-file and free-streams lines are fixed words of the component
      ladder: [
        rung('qobuz', qobuzLit(l.qobuz), qobuzWords(l.qobuz, false), qobuzWords(l.qobuz, true)),
        rung('own', true, 'SoundCloud download button · no login needed', 'no login needed'),
        rung('premium', l.accounts, premiumWords(l, false), premiumWords(l, true), (['youtube', 'soundcloud'] as const).map((service) => ({
          service, state: l[service], tone: chipTone(l[service]), label_text: chipLabel(service, l[service]),
          href_kind: limitsHref(service, l[service]) ? 'limits' : null }))),
        rung('free', true, 'YouTube Music, SoundCloud, YouTube · the last resort', 'the last resort'),
      ],
      ladder_text: ladderLine(l),
    };
  },
};

/** `actual` has the window's fields only: every one of them must equal the case's (the engine's extra fields are not
 * the window's to say). */
function subset(actual: unknown, expected: unknown): unknown {
  if (Array.isArray(actual) && Array.isArray(expected)) return actual.map((a, i) => subset(a, expected[i]));
  if (actual && expected && typeof actual === 'object' && typeof expected === 'object') {
    return Object.fromEntries(Object.keys(actual).map((k) => [k, subset((actual as Obj)[k], (expected as Obj)[k])]));
  }
  return expected;
}

describe('parity cases on the window functions', () => {
  it('skips only functions that have cases, and every other case has an adapter', () => {
    expect([...ENGINE_ONLY_FNS].filter((fn) => !CASES.some((c) => c.fn === fn))).toEqual([]);
    expect(CASES.filter((c) => !isEngineOnly(c) && !(c.fn in ADAPTERS)).map((c) => c.id)).toEqual([]);
    expect(Object.keys(ADAPTERS).filter((fn) => !CASES.some((c) => c.fn === fn))).toEqual([]);
  });
  const twins = CASES.filter((c) => !isEngineOnly(c));
  it.each(twins.map((c): [string, ParityCase] => [c.id, c]))('%s', (_id, c) => {
    const actual = ADAPTERS[c.fn](...c.args);
    expect(actual).toEqual(subset(actual, c.expect));
  });
});
