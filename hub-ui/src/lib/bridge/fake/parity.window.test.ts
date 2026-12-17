// The parity cases on the window's own functions, where it still has one (tests/fixtures/parity/*.json): each adapter
// calls the window function with its signature and says its answer in the engine's field names; only the fields the
// window function makes are compared (`subset`). Cases of an engine-only function are listed in ENGINE_ONLY by id.
// When the window drops a function (W9), its adapter and its cases here go; the engine's cases stay.
import { describe, expect, it } from 'vitest';
import type { LimitCard, PlaylistTrack, ServiceUsage, Signal } from '../types';
import { plural } from '../../format';
import {
  RISK, RISK_TONE, backlog, clearsText, compareDays, compareRun, dayLabel, barTooltip, defaultService, extraOptions,
  lastDownload, serviceStatus, suggestion, todayLine, verdict, warningRows, zoneIndex,
} from '../../../pages/limits/limitsModel';
import {
  foldTrack, infoLine, losslessText, overlapCards, setupLine, type DraftRow,
} from '../../../pages/playlists/changeModel';
import { CASES, type ParityCase } from './parityCases';

/** Cases with no window twin: the engine's own function, or one that lives inside a component. */
const ENGINE_ONLY = new Set([
  ...['qobuz_40', 'qobuz_41', 'qobuz_79', 'qobuz_80', 'qobuz_100', 'qobuz_101', 'youtube_45', 'youtube_46', 'youtube_60', 'youtube_61']
    .map((s) => `assessment_${s}`),
  'zone_range_first', 'zone_range_middle', 'zone_range_last', // RiskScale's `range`, inside the component
  'signal_latest_this_year', 'signal_latest_other_year', // the line inside warningRows
  'suggestion_tie_first_in_order', // the window's sort names the later of two equal kinds, by its comparator
]);

type Obj = Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
const rename = (o: Obj, names: Record<string, string>): Obj =>
  Object.fromEntries(Object.entries(o).map(([k, v]) => [names[k] ?? k, v]));
const compare = (c: { value: string; unit: string; was: string | null; better: boolean }) =>
  rename(c, { value: 'value_text', unit: 'unit_text', was: 'was_text' });

const ADAPTERS: Record<string, (...args: any[]) => unknown> = { // eslint-disable-line @typescript-eslint/no-explicit-any
  zone_index: (value: number, zones: Obj[]) => zoneIndex(value, zones as never),
  zone_tone: (i: number) => RISK_TONE[RISK[i]],
  verdict_title: (level: number) => verdict(level).title,
  verdict_sub: (level: number) => verdict(level).sub,
  compare_days: (next: number, saved: number) => compare(compareDays(next, saved)),
  compare_run: (next: number, saved: number) => compare(compareRun(next, saved)),
  extra_options: (saved: number, most: number) => extraOptions(saved, most).map((o) => ({ amount: Number(o.key), label: o.label })),
  today_line: (limit: number, carry_over: number, extra: number) => todayLine({ today: { limit, carry_over, extra } } as ServiceUsage),
  last_download: (iso: string | null, today: string) =>
    lastDownload({ last_download: iso } as ServiceUsage, new Date(`${today}T12:00:00`)),
  backlog: (u: Obj) => {
    const b = backlog(u as ServiceUsage);
    return { count: b.value === '—' ? null : Number(b.value), unit_text: b.unit, line_text: b.line, done: b.done };
  },
  service_status: (card: Obj) => serviceStatus(card as LimitCard),
  default_service: (cards: Obj[]) => defaultService(cards as LimitCard[]),
  signals_by_kind: (service: 'qobuz' | 'youtube' | 'soundcloud', signals: Obj[]) => warningRows(service, signals as Signal[])
    .map((r) => (r.ok ? { kind: r.kind, ok: true, title: r.title } : { kind: r.kind, ok: false, title: r.title, count: r.count,
      latest_text: r.latest, new: r.isNew, clears_in: r.clearsIn })),
  clears_text: (days: number) => clearsText(days),
  suggestion: (u: Obj) => suggestion(u as ServiceUsage, u.setting.limit),
  day_label: (day: string, last: boolean) => dayLabel(day, last),
  day_tooltip: (day: string, used: number, zone: string) => barTooltip(day, used, zone),
  downloads_count: (n: number) => plural(n, 'download'),
  ...playlistAdapters(),
};

/** The Playlists page (V6.10): a window row from the case's snippet, the window's `bad` tone as the engine's `problem`. */
function playlistAdapters(): Record<string, (...args: any[]) => unknown> { // eslint-disable-line @typescript-eslint/no-explicit-any
  const draft = (r: Obj): DraftRow => ({ key: 'k', folder: 'F', link: 'l', enabled: r.enabled ?? true, info: r.info ?? null,
    tracks: r.tracks ?? null, quality: { lossless: 0, good_lossy: 0, weak: 0, fake: 0, missing: 0 }, isNew: false,
    service: 'spotify', serviceName: 'Spotify', needsSetting: r.needs_setting ?? null });
  const tone = (t: 'muted' | 'bad') => (t === 'bad' ? 'problem' : t);
  return {
    playlist_info: (r: Obj) => { const l = infoLine(draft(r)); return { info_text: l.text, info_tone: tone(l.tone) }; },
    playlist_setup: (r: Obj) => { const l = setupLine(draft(r)); return { setup_text: l.text, setup_tone: tone(l.tone) }; },
    playlist_lossless: (q: Obj) => losslessText(q as never),
    playlist_track_marks: (t: Obj) => { const f = foldTrack(t as PlaylistTrack); return { badge: f.badge !== null, note_text: f.note }; },
    overlap_cards: (overlaps: Obj[], rows: Obj[]) => overlapCards(overlaps as never, rows.map((r) => ({ folder: r.folder, tracks: null })))
      .map((c) => ({ folder: c.folder, go_to: c.goTo, tracks: c.lost, split: c.goTo.length > 1, hint_text: c.hint })),
  };
}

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
  it('skips only cases that exist, and every other case has an adapter', () => {
    const ids = new Set(CASES.map((c) => c.id));
    expect([...ENGINE_ONLY].filter((id) => !ids.has(id))).toEqual([]);
    expect(CASES.filter((c) => !ENGINE_ONLY.has(c.id) && !(c.fn in ADAPTERS)).map((c) => c.id)).toEqual([]);
    expect(Object.keys(ADAPTERS).filter((fn) => !CASES.some((c) => c.fn === fn))).toEqual([]);
  });
  const twins = CASES.filter((c) => !ENGINE_ONLY.has(c.id));
  it.each(twins.map((c): [string, ParityCase] => [c.id, c]))('%s', (_id, c) => {
    const actual = ADAPTERS[c.fn](...c.args);
    expect(actual).toEqual(subset(actual, c.expect));
  });
});
