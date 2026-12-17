// confirm({title, body, confirmLabel, tone}) → Promise<boolean>, shown by ConfirmHost (mounted once in App.svelte).
import { writable, type Readable } from 'svelte/store';
import type { Confirm, MissingConfirm, Tone, TrashConfirm } from '$lib/bridge/types';

/** `items`: the things the question is about, listed under the body (Move to Trash's files: name and where it is).
 *  `note`: a warning card under the list (the rekordbox note). Both are the engine's words, shown as they come. */
export type ConfirmOptions = { title: string; body?: string; confirmLabel?: string; cancelLabel?: string;
  tone?: Tone; items?: { name: string; place: string }[]; note?: { title: string; text: string } };

/** The question as the engine words it (`MissingConfirm`, `TrashConfirm`) turned into what the dialog shows. Nothing
 *  is worded here: each field is the engine's, and the list and the note come only when the engine sends them. */
export function confirmOptions(c: Confirm | MissingConfirm | TrashConfirm): ConfirmOptions {
  const o: ConfirmOptions = { title: c.title, body: c.body, confirmLabel: c.confirm_label, tone: c.tone };
  if (!('files' in c)) return o;
  o.items = c.files.map((f) => ({ name: f.name, place: f.place }));
  if (c.note) o.note = { title: c.note.title, text: c.note.text };
  return o;
}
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
