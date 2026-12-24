// What the fake adds to a plan's rows once they are final: the ids of its actions, its `plan_id`, the "how many" presets
// (as `run.action_ids`, `HubApi._store_sync_plan` and `views.how_many` give them), each row's section and whether it is
// left out, and the plan's kinds and scope line (`syncPlan.ts`). A small helper of its own: the window's `planModel.presets` goes in V2.3b, so the fake must
// not lean on it.
import type { SyncPreset, SyncPreview } from '../types';
import { actionId, hash } from './data';
import { gate, type Money } from './limitsWords';
import { DOWNLOADS, collectionTips, inScope, planKinds, planScope, planSection, planSections, previewWords, syncOutlook,
  type OutlookRow, type PreviewWords, type Scope } from './syncPlan';

type Parts = Pick<SyncPreview, 'groups' | 'never' | 'folders' | 'estimate'>
  & Partial<Pick<SyncPreview, 'collections' | 'dropped' | 'ambiguous' | 'notes' | 'empty' | 'in_playlists'>>;
export type PlanIdentity = Pick<SyncPreview, 'plan_id' | 'presets' | 'default_how_many' | 'sections' | 'kinds'
  | 'weekly_kinds' | 'scope_tracks' | 'scope_text' | 'collections_text'> & PreviewWords;

const HOW_MANY_STEPS = [5, 10, 25, 50];

/** A stand-in for the engine's hash of the plan: 12 hex digits that change when the set of actions does. */
function planIdOf(ids: string[]): string {
  const text = JSON.stringify([...ids].sort());
  const hex = (n: number) => (n >>> 0).toString(16).padStart(8, '0');
  return `plan:${(hex(hash(text)) + hex(hash(`${text}|`))).slice(0, 12)}`;
}

/** `views._first_ticks`: of rows in run order, every one that is no download and the first `n` downloads. */
function firstTicks(taken: OutlookRow[], n: number): string[] {
  let done = 0;
  return taken.filter((a) => !DOWNLOADS.includes(a.kind) || done++ < n).map((a) => a.id);
}

/** `views._stands_for`: by preset key, the choices a person may have kept that mean it now, its own first. `offered`:
 *  [key, downloads] in the order of the presets. */
function standsFor(offered: [SyncPreset['key'], number][], total: number, left: number | null): Record<string, string[]> {
  const asked: [string, number][] = [...HOW_MANY_STEPS.map((n): [string, number] => [String(n), Math.min(n, total)]),
    ['fits', left === null ? total : Math.min(left, total)], ['all', total]];
  const out: Record<string, string[]> = Object.fromEntries(offered.map(([key]) => [key, [key]]));
  for (const [choice, n] of asked) {
    const same = offered.find(([, downloads]) => downloads === n);
    if (!(choice in out) && !offered.some(([key]) => key === choice) && same) out[same[0]].push(choice);
  }
  return out;
}

/** `words.how_many_chip` */
export const howManyChip = (key: string, label: string, downloads: number): string =>
  key === 'fits' ? `${downloads.toLocaleString('en-US')} ✦` : label;

/** `views.how_many`: the choices of a plan's rows; `money` and `sections` as `syncOutlook` takes them. */
export function howMany(rows: OutlookRow[], money: Money, sections: string[]):
  { presets: SyncPreset[]; default_how_many: string | null } {
  const taken = rows.filter((a) => !a.left_out).sort((a, b) => (a.run ?? 0) - (b.run ?? 0));
  if (!taken.length) return { presets: [], default_how_many: null };
  const total = taken.filter((a) => DOWNLOADS.includes(a.kind)).length;
  const left = gate(money)?.remaining ?? null;
  const fits = left !== null && left > 0 && left < total;
  const offered: { key: SyncPreset['key']; label: string; n: number }[] = HOW_MANY_STEPS
    .filter((n) => n < total && !(fits && n === left)).map((n) => ({ key: String(n) as SyncPreset['key'], label: String(n), n }));
  if (fits) offered.push({ key: 'fits', label: `${left.toLocaleString('en-US')} · fits today`, n: left });
  offered.push({ key: 'all', label: total ? `All ${total.toLocaleString('en-US')}` : 'All', n: total });
  offered.sort((a, b) => a.n - b.n);
  const meant = standsFor(offered.map((o) => [o.key, o.n]), total, left);
  return { default_how_many: fits ? 'fits' : 'all', presets: offered.map(({ key, label, n }) => {
    const selected = firstTicks(taken, n);
    return { key, label, chip_text: howManyChip(key, label, n), downloads: n, stands_for: meant[key], selected,
      outlook: syncOutlook(rows, selected, money, sections) };
  }) };
}

/** Finishes a preview's rows: the ids of all, the section and `left_out` of the grouped ones. Answers the plan's id,
 *  presets (their outlook with `money`, as `moneys()`), default, sections, kinds, scope and the words said of the
 *  finished plan (`previewWords`, from `p` as it is: hand it the lists the preview shows). Idempotent: a scenario that
 *  changes the rows runs it again on the final plan. */
export function numberPlan(p: Parts, scope: Scope, money: Money): PlanIdentity {
  for (const a of [...p.groups.flatMap((g) => g.actions), ...p.never]) a.id = actionId(a, p.folders);
  const rows = p.groups.flatMap((g) => g.actions);
  for (const a of rows) {
    a.section = planSection(a, p.collections ?? {}, scope.off);
    a.left_out = !inScope(a, scope);
  }
  const left = p.estimate?.left ?? null;
  const [kinds, weekly_kinds] = planKinds(rows, scope.off, scope.weekly_off);
  const [scope_tracks, scope_text] = planScope(rows, p.collections ?? {}, scope.off);
  const sections = planSections(rows, p.folders, left);
  const collections_text = collectionTips(rows, p.collections ?? {}, scope.weekly_off);
  const choices = howMany(rows, money, sections.map((x) => x.name));
  return { plan_id: planIdOf(rows.map((a) => a.id)), ...choices, sections, kinds, weekly_kinds, scope_tracks, scope_text,
    collections_text, ...previewWords(rows, scope_tracks, scope, p, choices.presets) };
}
