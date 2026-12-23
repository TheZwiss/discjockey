// confirm(question) → Promise<boolean>, shown by ConfirmHost (mounted once in App.svelte).
import { writable, type Readable } from 'svelte/store';
import type { Tone } from '$lib/bridge/types';

/** A question in the engine's field names, shown as it comes: the engine's `Confirm` and `TrashConfirm` go in as sent,
 *  and a page's own fixed words take the same shape. `files`: the things the question is about, listed under the body
 *  (Move to Trash's files: name and where it is). `note`: a warning card under the list (the rekordbox note). */
export type ConfirmOptions = { title: string; body?: string; confirm_label?: string; cancel_label?: string; tone?: Tone;
  files?: { name: string; place: string }[]; note?: { title: string; text: string } | null };
type Pending = ConfirmOptions & { resolve: (ok: boolean) => void };
const pending = writable<Pending | null>(null);
export const confirmRequest: Readable<Pending | null> = { subscribe: pending.subscribe };

export function confirm(o: ConfirmOptions): Promise<boolean> {
  return new Promise((resolve) => {
    pending.update((p) => { p?.resolve(false); return { ...o, resolve }; });
  });
}
export function answerConfirm(ok: boolean): void {
  pending.update((p) => { p?.resolve(ok); return null; });
}
