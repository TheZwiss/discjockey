// Fake mode only: the Download limits words and decisions, one function for each of discjockey/words.py, accounts.py and
// hub/views.py that says a fact of the page (phase 6, V6.9). Same names (camelCase), same arguments, same answers: the
// parity cases (tests/fixtures/parity/limits.json) run each one here and in Python. Dates arrive as ISO strings and
// `today` as an ISO date, as in Python; a time without an offset is the local clock, as Python reads it.
import type {
  AnySignalKind, Budget, CardTone, EstimateAccount, ExtraOption, LimitBacklog, LimitCard, LimitCompare, LimitSignalRow,
  LimitSuggestion, Service, Signal,
  MarkTone, StatusLine, UsageDay, UsageZone,
} from '../types';
import { count as thousands } from '../../format';

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const two = (n: number) => String(n).padStart(2, '0');
/** `n one` / `n many` with {n} filled, as words.plural: `one` when n is 1. */
const plural = (n: number, one: string, many: string) => (n === 1 ? one : many.replace('{n}', String(n)));

type Zone = { name: string; from: number; to: number };

// ---------- accounts.py ----------

const ZONE_NAMES = ['careful', 'normal', 'faster', 'fast', 'risky'];
export const ZONE_TONES: MarkTone[] = ['good', 'good', 'warn', 'warn', 'problem'];
const ZONE_TOPS: Record<Service, number[]> = { qobuz: [40, 60, 79, 100], youtube: [20, 30, 45, 60], soundcloud: [40, 60, 79, 100] };
export const SERVICE_SIGNALS: Record<Service, AnySignalKind[]> = {
  qobuz: ['login_failed', 'search_failed', 'download_rejected', 'preview_only', 'duration_mismatch', 'auto_stop'],
  youtube: ['cookies_unreadable', 'bot_check', 'rate_limited', 'refused', 'premium_missing', 'download_rejected', 'auto_stop'],
  soundcloud: ['cookies_unreadable', 'rate_limited', 'refused', 'premium_missing', 'download_rejected', 'auto_stop'],
};

/** accounts.zones: [{name, from, to}], "risky" up to 500. */
export function zonesOf(service: Service): Zone[] {
  let from = 1;
  return [...ZONE_TOPS[service], 500].map((to, i) => { const z = { name: ZONE_NAMES[i], from, to }; from = to + 1; return z; });
}
/** accounts.zone_index: the zone a value falls in; below the first 0, above the last the last. */
export function zoneIndex(value: number, zones: Zone[]): number {
  const i = zones.findIndex((z) => value >= z.from && value <= z.to);
  return i >= 0 ? i : value < zones[0].from ? 0 : zones.length - 1;
}
export const zoneTone = (index: number): MarkTone => ZONE_TONES[index];
/** accounts.assessment: the zone that holds the limit; the one table. */
export function assessment(service: Service, limit: number): { level: number; label: string } {
  const zones = zonesOf(service), i = zoneIndex(limit, zones);
  return { level: i + 1, label: zones[i].name };
}

// ---------- views.py: today's allowance ----------

/** `views.moneys`, the part `gate` reads. */
export type Money = Partial<Record<Service, { remaining: number; limit: number }>>;

/** `views.counting`: the accounts a planned download counts against, Qobuz alone when it is set up, else all. */
function counting<T>(money: Partial<Record<Service, T>>): [Service, T][] {
  const all = Object.entries(money) as [Service, T][];
  return money.qobuz ? all.filter(([service]) => service === 'qobuz') : all;
}

const sum = <T,>(counted: [Service, T][], of: (m: T) => number): number => counted.reduce((a, [, m]) => a + of(m), 0);

/** `views.gate`: what is left and the daily limit of the accounts that count, together; null: no limit at all. */
export function gate(money: Money): { remaining: number; limit: number } | null {
  const counted = counting<NonNullable<Money[Service]>>(money);
  return counted.length ? { remaining: sum(counted, (m) => m.remaining), limit: sum(counted, (m) => m.limit) } : null;
}

/** `views.day_limit`: what the accounts that count used today, the day's sum (`used` and what is left, so a limit
 *  lowered below today's use leaves nothing, never less) and each one's name and what its allowance is made of. */
export interface DayLimit {
  accounts: { name: string; limit: number; carry_over: number; extra: number }[]; used: number; allowance: number;
}
export function dayLimit(money: Partial<Record<Service, Budget>>): DayLimit | null {
  const counted = counting<Budget>(money);
  if (!counted.length) return null;
  const used = sum(counted, (m) => m.used);
  const accounts = counted.map(([s, { limit, carry_over, extra }]) => ({ name: NAMES[s], limit, carry_over, extra }));
  return { accounts, used, allowance: used + sum(counted, (m) => m.remaining) };
}

/** `words.day_limit_text` */
export const dayLimitText = (names: string[], allowance: number): string =>
  `${names.length === 1 ? names[0] : 'Both accounts'} · ${thousands(allowance)} today`;

/** `words.day_limit_tip` */
export const dayLimitTip = (accounts: DayLimit['accounts']): string =>
  accounts.map((a) => `${a.name}: ${todayLine(a.limit, a.carry_over, a.extra)}`).join('\n');

/** `accounts.SERVICE_NAMES` */
export const NAMES: Record<Service, string> = { qobuz: 'Qobuz', youtube: 'YouTube Premium', soundcloud: 'SoundCloud Go+' };

/** `views.split`: what `needed` downloads are expected to use of each account. */
export function split(needed: number, money: Money): EstimateAccount[] {
  let rest = needed;
  const counted = counting<NonNullable<Money[Service]>>(money).map(([service]) => service);
  return (Object.entries(money) as [Service, { remaining: number; limit: number }][]).map(([service, m]) => {
    const behind = !counted.includes(service);
    const uses = behind ? null : Math.min(rest, m.remaining);
    rest -= uses ?? 0;
    return { service, name: NAMES[service], uses, left: m.remaining, limit: m.limit, about: service !== 'qobuz' };
  });
}

// ---------- words.py: shared formatters ----------

export function minutesEstimate(minutes: number | null): [string, string] {
  if (minutes === null) return ['—', ''];
  const t = Math.max(0, Math.round(minutes));
  if (t < 120) return [`~${t}`, 'min'];
  return [`~${Math.round(t / 30) / 2}`, 'h'];
}
export const estimateText = (minutes: number | null): string => minutesEstimate(minutes).filter(Boolean).join(' ');
const daysCount = (n: number): string => plural(n, '1 day', '{n} days');
export const downloadsCount = (n: number): string => plural(n, '1 download', '{n} downloads');
const dayOf = (iso: string): Date => new Date(iso.length === 10 ? `${iso}T12:00:00` : iso);
export function dayMonth(iso: string, today: string): string {
  const d = dayOf(iso), day = `${d.getDate()}\u00A0${MONTHS[d.getMonth()]}`; // no-break: a date never splits between day and month
  return d.getFullYear() === Number(today.slice(0, 4)) ? day : `${day} ${d.getFullYear()}`;
}
const clock = (iso: string): string => { const d = new Date(iso); return `${two(d.getHours())}:${two(d.getMinutes())}`; };

// ---------- words.py: Download limits ----------

const VERDICT: Record<number, [string, string]> = {
  1: ['Slow and very careful', 'The safest pace; the backlog takes longer.'],
  2: ['The recommended pace', 'Steady, like someone who listens a lot.'],
  3: ['A bit faster, a bit easier to notice', 'Fine now and then; keep an eye on warning signs.'],
  4: ['Faster, but easier to notice', 'More likely to trigger checks or refused downloads.'],
  5: ['Risky: this many a day stands out', 'Accounts get blocked for traffic like this.'],
};
const verdict = (level: number) => VERDICT[Math.min(5, Math.max(1, Math.round(level)))];
export const verdictTitle = (level: number): string => verdict(level)[0];
export const verdictSub = (level: number): string => verdict(level)[1];

const SIGNAL_OK: Record<AnySignalKind, string> = {
  login_failed: 'Login always worked',
  search_failed: 'No failed searches',
  download_rejected: 'No refused downloads',
  preview_only: 'No preview-only files',
  duration_mismatch: 'Lengths always matched',
  auto_stop: 'Never paused',
  cookies_unreadable: 'Browser login always readable',
  bot_check: 'No “not a bot” checks',
  rate_limited: 'Never asked to slow down',
  refused: 'No refused requests',
  premium_missing: 'Premium formats always there',
};
const SIGNAL_BAD: Record<AnySignalKind, string> = {
  login_failed: 'Login failed',
  search_failed: 'Search failed',
  download_rejected: 'Download refused',
  preview_only: 'Preview-only file',
  duration_mismatch: "Length didn't match",
  auto_stop: 'Paused',
  cookies_unreadable: 'Browser login not readable',
  bot_check: '“Not a bot” check',
  rate_limited: 'Asked to slow down',
  refused: 'Request refused',
  premium_missing: 'Premium formats missing',
};
/** The signs that say "too fast", as the suggestion line names them: [one, many with {n}]. */
const PACE: Partial<Record<AnySignalKind, [string, string]>> = {
  download_rejected: ['refused 1 download', 'refused {n} downloads'],
  search_failed: ['failed 1 search', 'failed {n} searches'],
  preview_only: ['sent 1 preview-only file', 'sent {n} preview-only files'],
  bot_check: ["asked once whether you're a bot", "asked {n} times whether you're a bot"],
  rate_limited: ['asked once to slow down', 'asked {n} times to slow down'],
  refused: ['refused 1 request', 'refused {n} requests'],
  auto_stop: ['made Discjockey pause once', 'made Discjockey pause {n} times'],
};

function cardStatusText(paused: boolean, newWarnings: number, warnings: number): string {
  if (paused) return 'Paused today';
  if (newWarnings) return plural(newWarnings, '1 new warning', '{n} new warnings');
  if (warnings) return `All good · ${warnings} seen`;
  return 'All good';
}
export function todayLine(limit: number, carryOver: number, extra: number): string {
  const adds = [...(carryOver ? [`${carryOver} carried over`] : []), ...(extra ? [`${extra} extra`] : [])];
  return adds.length ? [String(limit), ...adds].join(' + ') : `${limit} a day`;
}
export function lastDownload(iso: string | null, today: string): string | null {
  if (iso === null) return null;
  const d = new Date(iso);
  const sameDay = `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}` === today;
  return `last download ${sameDay ? clock(iso) : dayMonth(iso, today)}`;
}
const backlogUnit = (count: number | null): string => (count === null ? '' : count === 1 ? 'track' : 'tracks');
function backlogLine(behind: string | null, count: number, fitsToday: boolean | null, days: number | null, limit: number): string {
  if (behind) return `${behind} sets the pace`;
  if (!count) return 'Nothing waiting to download';
  if (fitsToday) return 'done today';
  return `about ${daysCount(days ?? 0)} at ${limit} a day`;
}
export const dayLabel = (day: string, last: boolean): string => (last ? 'today' : String(dayOf(day).getDate()));
export const dayTooltip = (day: string, used: number, zone: string, today: string): string =>
  `${dayMonth(day, today)} · ${downloadsCount(used)}${used ? ` · ${zone}` : ''}`;
export const signalTitle = (kind: AnySignalKind, ok: boolean): string => (ok ? SIGNAL_OK : SIGNAL_BAD)[kind];
export const signalLatest = (time: string, message: string, today: string): string =>
  `${dayMonth(time, today)} ${clock(time)} · ${message}`;
export const clearsText = (days: number): string => (days <= 1 ? 'clears tomorrow' : `clears in ${days} days`);
export const watchedText = (titles: string[]): string => `${titles.join(' · ')}.`;
export const limitSuggestion = (name: string, kind: AnySignalKind, n: number): string =>
  `${name} ${plural(n, ...PACE[kind]!)} this week.`;
const insteadOf = (was: string): string => `instead of ${was}`;
const extraLabel = (amount: number): string => (amount ? `+${amount}` : 'None');
export const zoneRange = (zone: Zone, first: boolean, last: boolean): string =>
  first ? `≤ ${zone.to}` : last ? `> ${zone.from - 1}` : `${zone.from}–${zone.to}`;
const dayUnit = (n: number): string => (n === 1 ? 'day' : 'days');
export const daysToLoadText = (behind: string | null): string => (behind ? `set by ${behind}` : 'nothing to load');

// ---------- views.py ----------

export function serviceStatus(card: Pick<LimitCard, 'set_up' | 'paused' | 'new_warnings' | 'warnings'>): StatusLine | null {
  if (!card.set_up) return null;
  const tone: MarkTone = card.paused ? 'problem' : card.new_warnings ? 'warn' : 'good';
  return { tone, text: cardStatusText(card.paused, card.new_warnings, card.warnings) };
}
export const defaultService = (cards: Pick<LimitCard, 'service' | 'set_up'>[]): Service =>
  cards.find((c) => c.set_up)?.service ?? 'qobuz';
export function extraOptions(saved: number, most: number): ExtraOption[] {
  return [...new Set([0, 5, 10, 20, 40, saved])].filter((n) => n <= most).sort((a, b) => a - b)
    .map((amount) => ({ amount, label: extraLabel(amount) }));
}
export const zoneRows = (zones: Zone[]): UsageZone[] =>
  zones.map((z, i) => ({ ...z, tone: ZONE_TONES[i], range_text: zoneRange(z, i === 0, i === zones.length - 1) }));
export function usageDay(day: { date: string; used: number }, zones: Zone[], last: boolean, today: string): UsageDay {
  const i = zoneIndex(day.used, zones);
  return { ...day, zone: zones[i].name, tone: ZONE_TONES[i], today: last, label_text: dayLabel(day.date, last),
    tooltip_text: dayTooltip(day.date, day.used, zones[i].name, today) };
}
type BacklogIn = { still_to_load: { count: number | null; days: number | null; fits_today: boolean | null };
  behind: string | null; setting: { limit: number } };
export function backlog(usage: BacklogIn): LimitBacklog {
  const { still_to_load: still, behind } = usage;
  const count = behind ? null : still.count ?? 0;
  return { count, unit_text: backlogUnit(count),
    line_text: backlogLine(behind, count ?? 0, still.fits_today, still.days, usage.setting.limit),
    done: !behind && (!count || !!still.fits_today) };
}
const compare = (value: string, unit: string, was: string | null, better: boolean): LimitCompare =>
  ({ value_text: value, unit_text: unit, was_text: was ? insteadOf(was) : null, better });
export const compareDays = (next: number, saved: number): LimitCompare =>
  compare(String(next), dayUnit(next), next === saved ? null : daysCount(saved), next < saved);
export function compareRun(nextMin: number, savedMin: number): LimitCompare {
  const [value, unit] = minutesEstimate(nextMin), was = estimateText(savedMin);
  return compare(value, unit, estimateText(nextMin) === was ? null : was, nextMin < savedMin);
}
/** One row per kind of the service: the kinds that happened first (newest sign first; the same minute: the later kind
 * in the service's order first), then the quiet ones in the service's order. */
export function signalsByKind(service: Service, signals: Signal[], paused: boolean, today: string): LimitSignalRow[] {
  const bad: (LimitSignalRow & { time: string; order: number })[] = [], quiet: LimitSignalRow[] = [];
  SERVICE_SIGNALS[service].forEach((kind, order) => {
    const of = signals.filter((g) => g.kind === kind).sort((a, b) => (a.time < b.time ? 1 : a.time > b.time ? -1 : 0));
    if (!of.length) {
      quiet.push({ kind, ok: true, title: signalTitle(kind, true), count: 0, latest_text: null, new: false,
        clears_in: null, clears_text: null, tone: 'good' });
      return;
    }
    const clears = Math.max(...of.map((g) => g.clears_in));
    bad.push({ kind, ok: false, title: signalTitle(kind, false), count: of.length,
      latest_text: signalLatest(of[0].time, of[0].message, today), new: of.some((g) => g.new), clears_in: clears,
      clears_text: clearsText(clears), tone: kind === 'auto_stop' && paused ? 'problem' : 'warn', time: of[0].time, order });
  });
  bad.sort((a, b) => (a.time < b.time ? 1 : a.time > b.time ? -1 : b.order - a.order));
  return [...bad.map(({ time: _t, order: _o, ...row }) => row), ...quiet];
}
/** views.signals_card: the warning-signs card's counts and the colour before and after "Got it". */
export function signalsCard(rows: Pick<LimitSignalRow, 'ok' | 'new'>[], paused: boolean):
  { warning_kinds: number; any_new: boolean; signals_tone: CardTone; signals_seen_tone: CardTone } {
  const anyNew = rows.some((r) => r.new);
  return { warning_kinds: rows.filter((r) => !r.ok).length, any_new: anyNew,
    signals_tone: paused ? 'problem' : anyNew ? 'warn' : 'default', signals_seen_tone: paused ? 'problem' : 'default' };
}
/** views.left_today: what is left of today's allowance, nothing while paused. */
export const leftToday = (paused: boolean, remaining: number): number => (paused ? 0 : remaining);
/** views.days_used: the downloads of the 14 days. */
export const daysUsed = (days: { used: number }[]): number => days.reduce((n, d) => n + d.used, 0);
type SuggestionIn = { name: string; paused: boolean; signals: Signal[]; setting: { limit: number; zones: Zone[] } };
export function suggestion(usage: SuggestionIn): LimitSuggestion | null {
  const careful = usage.setting.zones[0].to;
  if (usage.setting.limit <= careful) return null;
  const recent = usage.signals.filter((g) => g.new && g.clears_in >= 8 && PACE[g.kind]).map((g) => g.kind);
  if (recent.length < 2) return null;
  const count = (k: AnySignalKind) => recent.filter((x) => x === k).length;
  const kind = [...new Set(recent)].sort((a, b) => count(b) - count(a) || Number(a === 'auto_stop') - Number(b === 'auto_stop'))[0];
  return { limit: careful, text: limitSuggestion(usage.name, kind, count(kind)), tone: usage.paused ? 'problem' : 'warn' };
}
