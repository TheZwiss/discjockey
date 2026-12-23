// Settings → Watched folders: an import folder's crates as switches (plan library stage 5, B7; D8, D15). Pure, so it
// is tested; FoldersPanel and CrateSwitches render it. A switch says whether the crate is a row in the sidebar's
// Folders; the save is brief (`set_crates_shown`), so the rows show the new state at once (`pending`) and are put back
// when the save is refused.
import { CRASHED } from '$lib/bridge/client';
import type { Fail, Res, WatchedFolderRow } from '$lib/bridge/types';
import type { ToggleItem } from '$lib/components/toggleModel';

/** More crates than this and All needs a search first (D8's limit: past it the sidebar shows the folder as one row). */
export const ALL_MAX = 25;

/** The folder whose crates show: the route's (`#/settings/folders/<path>`, Library's "Show some in the sidebar…"; the
 *  engine's one spelling of the folder), else the first one with switches; null when none has any. */
export function pickedFolder(folders: WatchedFolderRow[] | null | undefined, path: string | undefined): WatchedFolderRow | null {
  const all = (folders ?? []).filter((f) => f.crate_switches);
  return all.find((f) => f.path === path) ?? all[0] ?? null;
}

/** The switch rows: label and files as the sidebar shows them, on = in the sidebar (a save under way wins), the full
 *  way from the watched folder as the tooltip, and the folders it sits in as more words to find it by. */
export function crateItems(f: WatchedFolderRow, pending: Record<string, boolean> = {}): ToggleItem[] {
  return f.crates.map((c) => ({
    key: c.path, label: c.label, count: c.files, on: pending[c.path] ?? !c.hidden, tip: c.tip, find: c.search_words,
  }));
}

/** What a switch (or All · None over `keys`) saves: the crates whose state changes. */
export function crateChanges(f: WatchedFolderRow, keys: string[], on: boolean, pending: Record<string, boolean> = {}): string[] {
  const now = new Map(crateItems(f, pending).map((i) => [i.key, i.on]));
  return keys.filter((k) => now.has(k) && now.get(k) !== on);
}

export type CrateSavesIO = {
  folder: () => WatchedFolderRow;
  /** stores the state asked for of these crates, all or nothing */
  send: (paths: string[], shown: boolean) => Promise<Res<unknown>>;
  /** reads the folders again, so the rows then show what is stored */
  reload: () => Promise<void>;
  /** the switches whose save is under way, by path: their value shows instead of the stored one */
  pending: (p: Record<string, boolean>) => void;
  /** a save was refused */
  failed: (refusal: Fail) => void;
};

/**
 * The saves behind the switches. A click shows its value at once (`pending`) and is sent after every earlier click
 * (one chain, so a later click is always stored after an earlier one, also a second All · None during the first,
 * which is queued; its changes are worked out against what the rows show). Each path remembers which click set it
 * last: an older answer never takes back a newer click. A refused save puts its switches back; a stored one keeps
 * showing its value until the folders are read again, so nothing flickers back and forth. Resolves when that click's
 * save is done.
 */
export function crateSaves(io: CrateSavesIO): (keys: string[], on: boolean) => Promise<void> {
  let pending: Record<string, boolean> = {};
  const owner = new Map<string, number>();
  let seq = 0;
  let tail: Promise<void> = Promise.resolve();
  const release = (paths: string[], mine: number) => {
    const next = { ...pending };
    for (const p of paths) if (owner.get(p) === mine) { owner.delete(p); delete next[p]; }
    pending = next;
    io.pending({ ...pending });
  };
  async function run(paths: string[], on: boolean, mine: number) {
    const r = await io.send(paths, on).catch(() => CRASHED);
    if (r.ok) { try { await io.reload(); } catch { /* the rows keep what they show */ } }
    release(paths, mine);
    if (!r.ok) io.failed(r);
  }
  return (keys, on) => {
    const paths = crateChanges(io.folder(), keys, on, pending);
    if (!paths.length) return Promise.resolve();
    const mine = ++seq;
    for (const p of paths) owner.set(p, mine);
    pending = { ...pending, ...Object.fromEntries(paths.map((p) => [p, on])) };
    io.pending({ ...pending });
    const done = tail.then(() => run(paths, on, mine));
    tail = done.catch(() => undefined);
    return done;
  };
}
