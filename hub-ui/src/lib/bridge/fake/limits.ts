// Fake mode only: the Download limits numbers per service, from the fake state (as discjockey/hub/views.py does it).
import type {
  AnySignalKind, Assessment, Budget, EstimateAccount, SyncAccount, LimitCard, Limits, Service, ServiceUsage, WhatIf,
} from '../types';
import { daysToLoad } from '../../days';
import { dateOnly, type FakeService, type FakeState } from './data';
import {
  SERVICE_SIGNALS, ZONE_TONES, assessment as zoneAssessment, backlog, compareDays, compareRun, daysToLoadText,
  defaultService, downloadsCount, extraOptions, lastDownload, serviceStatus, signalTitle, signalsByKind, suggestion,
  todayLine, usageDay, verdictSub, verdictTitle, watchedText, zoneRows, zonesOf,
} from './limitsWords';

export const SERVICES: Service[] = ['qobuz', 'youtube', 'soundcloud'];
export const NAMES: Record<Service, string> = { qobuz: 'Qobuz', youtube: 'YouTube Premium', soundcloud: 'SoundCloud Go+' };
export const RECOMMENDED: Record<Service, number> = { qobuz: 60, youtube: 30, soundcloud: 60 };
export const SIGNAL_KINDS = SERVICE_SIGNALS;

export function serviceOf(s: FakeState, service: Service): FakeService | null {
  if (service === 'qobuz') return s.qobuzSkipped ? null : s.qobuz;
  const a = s.accounts[service] ?? null;
  // as Settings.download_accounts: a YouTube login whose last check found no Premium only reads Liked music
  return service === 'youtube' && a?.lastCheck?.problem === 'no_premium' ? null : a;
}
export const setUp = (s: FakeState): Service[] => SERVICES.filter((k) => serviceOf(s, k));

export function budgetOf(f: FakeService, limit = f.limit, extra = f.extra_today): Budget {
  const carry = Math.min(Math.floor(limit / 3), f.carry_over);
  const allowance = limit + carry + extra;
  return { used: f.used_today, allowance, limit, carry_over: carry, extra,
    remaining: Math.max(0, allowance - f.used_today) };
}
export const zones = zonesOf;
/** views.assessment: the zone that holds the limit (accounts.assessment), with its colour and the verdict's words. */
export function assessment(service: Service, limit: number): Assessment {
  const a = zoneAssessment(service, limit);
  return { ...a, tone: ZONE_TONES[a.level - 1], title_text: verdictTitle(a.level), sub_text: verdictSub(a.level) };
}
/** What every download counts against: Qobuz when set up, else the accounts together; null = no limit. */
export function gate(s: FakeState): { remaining: number; limit: number } | null {
  const up = setUp(s);
  if (!up.length) return null;
  const pick = up.includes('qobuz') ? ['qobuz' as Service] : up;
  const b = pick.map((k) => budgetOf(serviceOf(s, k)!));
  return { remaining: b.reduce((a, x) => a + x.remaining, 0), limit: b.reduce((a, x) => a + x.limit, 0) };
}
export function split(s: FakeState, needed: number): EstimateAccount[] {
  const up = setUp(s);
  let rest = needed;
  return up.map((service) => {
    const b = budgetOf(serviceOf(s, service)!);
    const behind = up.includes('qobuz') && service !== 'qobuz';
    const uses = behind ? null : Math.min(rest, b.remaining);
    rest -= uses ?? 0;
    return { service, name: NAMES[service], uses, left: b.remaining, limit: b.limit, about: service !== 'qobuz' };
  });
}
/** views.sync_estimate's accounts: split() plus each account's `uses` for every count 0 … `most`. */
export function syncSplit(s: FakeState, needed: number, most: number): SyncAccount[] {
  const tables = Array.from({ length: most + 1 }, (_, n) => split(s, n));
  return split(s, needed).map((a, i) => ({ ...a,
    uses_by_downloads: a.uses === null ? null : tables.map((t) => t[i].uses as number) }));
}
/** The warning signs with `new` (after the last "Got it") and `clears_in` (days until they leave the 14 days). */
export function signalsOf(s: FakeState, f: FakeService): ServiceUsage['signals'] {
  const day = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  return f.signals.map((g) => ({ ...g, new: !f.seen || g.time > f.seen,
    clears_in: 14 - Math.round((day(s.now) - day(new Date(g.time))) / 864e5) }));
}
export function cards(s: FakeState): LimitCard[] {
  const today = dateOnly(s.now);
  return SERVICES.map((service) => {
    const f = serviceOf(s, service);
    if (!f) return { service, name: NAMES[service], set_up: false, used: 0, allowance: 0, warnings: 0, new_warnings: 0, paused: false, status: null };
    const b = budgetOf(f);
    const card = { service, name: NAMES[service], set_up: true, used: b.used, allowance: b.allowance,
      warnings: f.signals.length, new_warnings: signalsOf(s, f).filter((g) => g.new).length, paused: f.signals.some((g) => g.kind === 'auto_stop' && g.time.startsWith(today)) };
    return { ...card, status: serviceStatus(card) };
  });
}
/** views._what_if_numbers: the numbers of one limit and extra, before any word. */
function numbers(s: FakeState, service: Service, limit: number, extra: number, count: number) {
  const f = serviceOf(s, service)!;
  const b = budgetOf(f, limit, extra);
  const behind = setUp(s).includes('qobuz') && service !== 'qobuz' ? 'Qobuz' : null;
  const g = gate(s)!;
  const own = budgetOf(f);
  const remaining = g.remaining - own.remaining + b.remaining, total = g.limit - own.limit + limit;
  return { b, behind, days: behind ? null : daysToLoad(count, remaining, total),
    run: Math.max(1, Math.round(Math.min(count, b.remaining) * 0.75)) };
}
/** views.limits_what_if: the numbers of a limit, each beside the saved setting's. */
export function whatIf(s: FakeState, service: Service, limit: number, extra: number, count: number): WhatIf {
  const f = serviceOf(s, service)!;
  const now = numbers(s, service, limit, extra, count), saved = numbers(s, service, f.limit, f.extra_today, count);
  const days = now.days === null || saved.days === null ? null : compareDays(now.days, saved.days);
  return { limit, extra_today: extra, assessment: assessment(service, limit), allowance_today: now.b.allowance,
    remaining_today: now.b.remaining, days_to_load: now.days, run_minutes: now.run, days_compare: days,
    days_to_load_text: days ? null : daysToLoadText(now.behind), run_compare: compareRun(now.run, saved.run) };
}
export function limits(s: FakeState, service: Service, count: number): Limits {
  const all = cards(s);
  const page = { service, cards: all, default_service: defaultService(all), any_set_up: all.some((c) => c.set_up),
    name: NAMES[service] };
  const f = serviceOf(s, service);
  if (!f) return { ...page, usage: null };
  const iso = dateOnly(s.now), table = zonesOf(service);
  const today = new Date(s.now);
  const days = f.days.map((used, i) => {
    const d = new Date(today); d.setDate(d.getDate() - (13 - i));
    return usageDay({ date: dateOnly(d), used: i === 13 ? f.used_today : used }, table, i === 13, iso);
  });
  const summary: Partial<Record<AnySignalKind, number>> = Object.fromEntries(SIGNAL_KINDS[service].map((k) => [k, 0]));
  for (const g of f.signals) if (g.kind in summary) summary[g.kind] = (summary[g.kind] ?? 0) + 1;
  const behind = setUp(s).includes('qobuz') && service !== 'qobuz' ? 'Qobuz' : null;
  const g = gate(s)!;
  const signals = signalsOf(s, f);
  const paused = all.find((c) => c.service === service)!.paused;
  const rows = signalsByKind(service, signals, paused, iso);
  const anyNew = rows.some((r) => r.new);
  const own = budgetOf(f);
  const total = days.reduce((n, d) => n + d.used, 0);
  const base: Omit<ServiceUsage, 'backlog' | 'suggestion'> = {
    service, name: NAMES[service], behind, today: own, days,
    still_to_load: behind ? { count: null, days: null, fits_today: null }
      : { count, days: daysToLoad(count, g.remaining, g.limit), fits_today: count <= g.remaining },
    setting: { limit: f.limit, extra_today: f.extra_today, recommended: RECOMMENDED[service], zones: zoneRows(table),
      min: 1, max: 500, extra_max: 200, extra_options: extraOptions(f.extra_today, 200) },
    assessment: assessment(service, f.limit), what_if: whatIf(s, service, f.limit, f.extra_today, count),
    signals, signal_summary: summary, last_download: f.last_download,
    paused, left_today: paused ? 0 : own.remaining, today_text: todayLine(own.limit, own.carry_over, own.extra),
    last_download_text: lastDownload(f.last_download, iso),
    days_used: total, days_used_text: downloadsCount(total),
    warning_kinds: rows.filter((r) => !r.ok).length, any_new: anyNew,
    signals_tone: paused ? 'problem' : anyNew ? 'warn' : 'default', signals_seen_tone: paused ? 'problem' : 'default',
    signals_by_kind: rows, watched_text: watchedText(SIGNAL_KINDS[service].map((k) => signalTitle(k, true))),
  };
  return { ...page, usage: { ...base, backlog: backlog(base), suggestion: suggestion(base) } };
}
