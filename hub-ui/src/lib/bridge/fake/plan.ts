// What the fake adds to a plan's rows once they are final: the ids of its actions, its `plan_id`, the "how many" presets
// (as `run.action_ids`, `HubApi._store_sync_plan` and `views.how_many` give them), each row's section and whether it is
// left out, and the plan's kinds and scope line (`syncPlan.ts`). A small helper of its own: the window's `planModel.presets` goes in V2.3b, so the fake must
// not lean on it.
import type { PreviewAction, SyncPreset, SyncPreview } from '../types';
import { actionId, hash } from './data';
import { DOWNLOADS, inScope, planKinds, planScope, planSection, planSections, type Scope } from './syncPlan';

type Parts = Pick<SyncPreview, 'groups' | 'never' | 'folders' | 'estimate'> & Partial<Pick<SyncPreview, 'collections'>>;
export type PlanIdentity = Pick<SyncPreview, 'plan_id' | 'presets' | 'default_how_many' | 'sections' | 'kinds'
  | 'weekly_kinds' | 'scope_tracks' | 'scope_text'>;

const HOW_MANY_STEPS = [5, 10, 25, 50];

/** A stand-in for the engine's hash of the plan: 12 hex digits that change when the set of actions does. */
function planIdOf(ids: string[]): string {
  const text = JSON.stringify([...ids].sort());
  const hex = (n: number) => (n >>> 0).toString(16).padStart(8, '0');
  return `plan:${(hex(hash(text)) + hex(hash(`${text}|`))).slice(0, 12)}`;
}

/** `views.how_many` over the rows (in `run` order), with `left` the daily allowance left (null: no limit). */
export function howMany(rows: PreviewAction[], left: number | null, scope: Scope):
  { presets: SyncPreset[]; default_how_many: string | null } {
  const scoped = rows.filter((a) => inScope(a, scope)).sort((a, b) => (a.run ?? 0) - (b.run ?? 0));
  if (!scoped.length) return { presets: [], default_how_many: null };
  const total = scoped.filter((a) => DOWNLOADS.includes(a.kind)).length;
  const fits = left !== null && left > 0 && left < total;
  const offered: { key: SyncPreset['key']; label: string; n: number }[] = HOW_MANY_STEPS
    .filter((n) => n < total && !(fits && n === left)).map((n) => ({ key: String(n) as SyncPreset['key'], label: String(n), n }));
  if (fits) offered.push({ key: 'fits', label: `${left} · fits today`, n: left });
  offered.push({ key: 'all', label: total ? `All ${total}` : 'All', n: total });
  const ticks = (n: number): string[] => {
    let done = 0;
    return scoped.filter((a) => !DOWNLOADS.includes(a.kind) || done++ < n).map((a) => a.id);
  };
  return { presets: offered.sort((a, b) => a.n - b.n).map((o) => ({ key: o.key, label: o.label, downloads: o.n, selected: ticks(o.n) })),
    default_how_many: fits ? 'fits' : 'all' };
}

/** Finishes a preview's rows: the ids of all, the section and `left_out` of the grouped ones. Answers the plan's id,
 *  presets, default, sections, kinds and scope. Idempotent: a scenario that changes the rows runs it again on the final plan. */
export function numberPlan(p: Parts, scope: Scope): PlanIdentity {
  for (const a of [...p.groups.flatMap((g) => g.actions), ...p.never]) a.id = actionId(a, p.folders);
  const rows = p.groups.flatMap((g) => g.actions);
  for (const a of rows) {
    a.section = planSection(a, p.collections ?? {}, scope.off);
    a.left_out = !inScope(a, scope);
  }
  const left = p.estimate?.left ?? null;
  const [kinds, weekly_kinds] = planKinds(rows, scope.off, scope.weekly_off);
  const [scope_tracks, scope_text] = planScope(rows, p.collections ?? {}, scope.off);
  return { plan_id: planIdOf(rows.map((a) => a.id)), ...howMany(rows, left, scope),
    sections: planSections(rows, p.folders, left), kinds, weekly_kinds, scope_tracks, scope_text };
}
