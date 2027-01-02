// Fake mode only: the Dashboard's answer (`views.dashboard`) over the fake's state and the plan its preview shows.
import type { Dashboard, PlanCounts, SyncEstimate, SyncOutlook, SyncPreview } from '../types';
import { byQuality, qualityOf, readStatus, type FakeState } from './data';
import { membersOf, noShareLine, qualitySplit, shareOf, sidebarOf } from './library';
import { budgetOf, cards, moneys } from './limits';
import { dayLimit, dayLimitText, dayLimitTip, type DayLimit, type Money } from './limitsWords';
import { howMany, numberPlan } from './plan';
import { playlistsCount } from './playlists';
import { count, percent } from '../../format';
import { dayBar, syncOutlook, upToDateLine, upgradesReady, type OutlookRow } from './syncPlan';

/** The plan as the fake's preview makes it, before its rows have ids. */
type Plan = Pick<SyncPreview, 'groups' | 'never' | 'folders'>
  & { counts: PlanCounts; actions: number; estimate: SyncEstimate; in_playlists: number };

/** The dashboard's estimate has no minutes or uses tables (only the Sync page ticks subsets). */
const dashboardEstimate = ({ minutes_by_downloads: _table, accounts, ...rest }: SyncEstimate) =>
  ({ ...rest, accounts: accounts.map(({ uses_by_downloads: _uses, ...a }) => a) });

/** `views.next_sync`: the outlook of the choice `sync run` takes without a flag. */
export function nextSync(rows: OutlookRow[], money: Money): SyncOutlook {
  const { presets, default_how_many } = howMany(rows, money, []);
  const outlook = presets.find((p) => p.key === default_how_many)?.outlook ?? syncOutlook(rows, [], money, []);
  return rows.length ? outlook : { ...outlook, blocked: false, blocked_text: null };
}

/** `views.day_card`: the bar of the whole day and the limit in words, over the next sync's outlook. */
export function dayCard(outlook: SyncOutlook, day: DayLimit | null, upToDate: boolean)
  : Pick<NonNullable<Dashboard['ready']>, 'day_bar' | 'limits_text' | 'limits_tip_text'> {
  if (!day) return { day_bar: upToDate ? null : outlook.day_bar, limits_text: null, limits_tip_text: null };
  const { today, later, later_days, day_bar } = outlook;
  return { day_bar: dayBar(today, later, later_days, day_bar.text, day.used, day.allowance),
    limits_text: dayLimitText(day.accounts.map((a) => a.name), day.allowance), limits_tip_text: dayLimitTip(day.accounts) };
}

const tracksText = (n: number): string => (n === 1 ? '1 track' : `${count(n)} tracks`);
const notFound = (missing: number): string => (missing ? ` · ${count(missing)} not found` : '');

/** words.health_line: the line under the lossless share. */
export function healthLine(lossless: number, checked: number, tracks: number, missing: number): string {
  return noShareLine(tracks, checked) ?? `lossless · ${count(lossless)} of ${tracksText(checked)}${notFound(missing)}`;
}

/** words.folder_count: a folder's number column. */
export function folderCount(tracks: number, share: number | null): string {
  return tracks ? `${count(tracks)} · ${percent(share)}` : 'empty';
}

/** words.folder_tip: a folder's tooltip. */
export function folderTip(name: string, tracks: number, share: number | null, missing: number): string {
  if (!tracks) return `${name} · empty`;
  const said = share === null ? 'none checked yet' : `${percent(share)} lossless`;
  return `${name} · ${tracksText(tracks)} · ${said}${notFound(missing)}`;
}

/** `views.lossless_share`: the lossless tile of the songs in playlists. */
function losslessTile(songs: FakeState['tracks']): Dashboard['tiles']['lossless'] {
  const by = byQuality(songs);
  const checked = Object.values(by).reduce((n, c) => n + c, 0);
  return { share: shareOf(by), lossless: by.lossless, total: checked, by_quality: by,
    share_text: healthLine(by.lossless, checked, songs.length, by.missing), by_quality_text: qualitySplit(by, 0) };
}

/** `views.folder_bars`' row of one playlist folder. */
function folderBar(folder: string, songs: FakeState['tracks']): Dashboard['folders'][number] {
  const by = byQuality(songs), share = shareOf(by);
  return { folder, tracks: songs.length, lossless_share: share, by_quality: by, by_quality_text: qualitySplit(by, 0),
    count_text: folderCount(songs.length, share), tip_text: folderTip(folder, songs.length, share, by.missing) };
}

/** The plan's rows with their collections, ids and `left_out`, as the engine's `plan_rows` has them. */
function planRows(s: FakeState, plan: Plan): OutlookRow[] {
  const members = membersOf(s, sidebarOf(s, 0, false));
  const rows = plan.groups.flatMap((g) => g.actions);
  for (const a of rows) a.in = members.of(a);
  numberPlan({ ...plan, collections: members.names }, s.scope, moneys(s));
  return rows;
}

function ready(s: FakeState, plan: Plan): Dashboard['ready'] {
  const money = moneys(s);
  const outlook = nextSync(planRows(s, plan), money);
  const { run_tracks, time_value_text, time_unit_text, limit_reached, blocked_text } = outlook;
  return { counts: plan.counts, actions: plan.actions, ...dashboardEstimate(plan.estimate),
    run_tracks, time_value_text, time_unit_text, limit_reached, blocked_text, ...dayCard(outlook, dayLimit(money), !plan.actions),
    up_to_date_text: plan.actions ? null : upToDateLine(plan.folders.length, plan.in_playlists) };
}

export function dashboardOf(s: FakeState, { plan, stillToLoad, runs, setupComplete }: {
  plan: Plan; stillToLoad: Dashboard['tiles']['still_to_load']; runs: Dashboard['last_runs']; setupComplete: boolean;
}): Dashboard {
  const inPl = s.tracks.filter((t) => t.in_playlists);
  const upgrades = inPl.filter((t) => t.upgrade);
  const hour = new Date().getHours();
  return {
    greeting: hour < 12 ? 'Good morning' : hour < 18 ? 'Good afternoon' : 'Good evening',
    read_status: readStatus(s),
    tiles: { lossless: losslessTile(inPl), qobuz_today: budgetOf(s.qobuz),
      still_to_load: s.previewRead ? stillToLoad : { count: null, days: null, fits_today: null },
      account_today: cards(s).find((c) => c.set_up) ?? null },
    ready: s.previewRead ? ready(s, plan) : null,
    needs_you: { upgrades: upgrades.length, upgrades_text: upgradesReady(upgrades.length),
      swappable: upgrades.filter((t) => t.upgrade?.swap_safe).length,
      not_found: inPl.filter((t) => qualityOf(t) === 'missing' && !t.hidden).length,
      weak: inPl.filter((t) => qualityOf(t) === 'weak' && !t.hidden).length },
    folders: s.playlists.map((pl) => folderBar(pl.folder, inPl.filter((t) => t.folder === pl.folder))),
    folders_text: playlistsCount(s.playlists.length),
    last_runs: runs.slice(0, 30), has_more_runs: runs.length > 30,
    next_checks: plan.counts.weekly_checks,
    empty: !setupComplete ? 'not_set_up' : !s.playlists.length ? 'no_playlists' : null,
  };
}
