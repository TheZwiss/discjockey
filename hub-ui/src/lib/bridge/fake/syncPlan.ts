// Fake mode only: what each row of the Sync plan is, as `views.plan_why`, `in_scope`, `plan_section` and `plan_sections`
// say it (issue 39, phase 6, V6.7/V6.8). `numberPlan` (plan.ts) puts the facts on a scenario's rows.
import type { PlanSection, PreviewAction, SyncKind } from '../types';

export type Scope = { off: string[]; weekly_off: string[] };
type Held = Pick<PreviewAction, 'in'>;
type Why = Pick<PreviewAction, 'kind' | 'reason'>;

export const DOWNLOADS = ['acquire', 'upgrade'];

/** `views.plan_why`: why a row is in the plan. */
export function planWhy(a: Why): SyncKind {
  if (a.kind === 'acquire') return a.reason === 'retry' || a.reason === 'redownload' ? a.reason : 'new';
  return a.kind === 'upgrade' ? 'weekly' : 'bought';
}

/** `views._target_on`: a playlist by its own switch; a folder by its own and those of the folders around it (`folders`:
 *  the row's, outer to inner). */
const targetOn = (folders: string[], t: string, off: string[]): boolean =>
  t.startsWith('folder:') ? folders.slice(0, folders.indexOf(t) + 1).every((f) => !off.includes(f)) : !off.includes(t);
const foldersOf = (a: Held) => a.in.filter((t) => t.startsWith('folder:'));

/** `views.in_scope`: any playlist of the row on keeps it; else its innermost folder and those around it must be on. */
export function inScope(a: Why & Held, scope: Scope): boolean {
  if (scope.weekly_off.includes(planWhy(a))) return false;
  if (!a.in.length || a.in.some((t) => t.startsWith('playlist:') && !scope.off.includes(t))) return true;
  const folders = foldersOf(a);
  return folders.length > 0 && targetOn(folders, folders[folders.length - 1], scope.off);
}

/** `views.plan_section`: the row's `folder` while that collection is on, else the first playlist on, else the innermost
 *  folder on. */
export function planSection(a: Held & Pick<PreviewAction, 'folder'>, names: Record<string, string>, off: string[]): string {
  const folders = foldersOf(a);
  const home = a.in.find((t) => names[t] === a.folder);
  if (home === undefined || targetOn(folders, home, off)) return a.folder;
  const on = a.in.filter((t) => targetOn(folders, t, off));
  const pick = on.find((t) => t.startsWith('playlist:')) ?? on[on.length - 1];
  return (pick && names[pick]) || a.folder;
}

type Row = Pick<PreviewAction, 'kind' | 'run' | 'why' | 'section' | 'left_out'>;

/** `views.plan_sections`: the sections with a row the sync would take, playlists.txt first, then as the sync reaches
 *  them; `marked`: a row is no plain new song, or is a download that may wait (`left`: today's allowance, null: no
 *  limit). */
export function planSections(rows: Row[], folders: string[], left: number | null): PlanSection[] {
  const taken = rows.filter((a) => !a.left_out).sort((a, b) => (a.run ?? 0) - (b.run ?? 0));
  const mayWait = left !== null && left > 0 && taken.filter((a) => DOWNLOADS.includes(a.kind)).length > left;
  const marked = new Map<string, boolean>();
  for (const a of taken) {
    marked.set(a.section!, (marked.get(a.section!) ?? false) || a.why !== 'new' || (mayWait && DOWNLOADS.includes(a.kind)));
  }
  return [...new Set([...folders, ...marked.keys()])].filter((n) => marked.has(n)).map((name) => ({ name, marked: marked.get(name)! }));
}
