// What one decision panel's flow is doing. A panel serves one song (group, pick) after another, so a running action and
// a question being read belong to what they were pressed on: no other one's button spins for it, and once the panel has
// moved on no question comes up over it. Also the dry run a press reads before it asks (`dryRun`).
import { untrack } from 'svelte';
import { CRASHED } from '$lib/bridge/client';
import type { Confirm, Res } from '$lib/bridge/types';
import { confirm } from '$lib/components/confirm';
import { latestOnly } from '$lib/latest';
import { toasts } from '$lib/stores/toasts';

/** A dry run read at a press: null when it can't be read (a toast says why). */
export async function dryRun<A>(call: () => Promise<Res<A>>): Promise<(A & { ok: true }) | null> {
  let p: Res<A>;
  try { p = await call(); } catch { p = { ...CRASHED, message: '' }; }
  if (p.ok) return p;
  toasts.problem(p);
  return null;
}

/** One action's run: `here()` says whether the panel still shows what it was pressed on (if not, what came of it is a
 *  toast, not words in the panel); `end()` says it is over, and leaves a later run alone. */
export type Run = { here: () => boolean; end: () => void };

export class PanelWork<A> {
  /** what the panel shows: its key; a symbol once it moved on to something that has none (`leave`) */
  #shown = $state.raw<string | symbol>('');
  /** the last press's action, and what the panel showed then */
  #action = $state.raw<A | null>(null);
  #pressedOn = $state.raw<string | symbol>('');
  #runs = latestOnly();
  #reads = latestOnly();
  /** a question is being read or is open */
  #asking = false;

  /** The action that runs for what the panel shows now, else null. */
  get running(): A | null {
    return this.#pressedOn === this.#shown ? this.#action : null;
  }
  /** The panel shows `key` now: true when that is news, and the flow starts over. Safe in a panel's effect. */
  show(key: string): boolean {
    if (untrack(() => this.#shown) === key) return false;
    this.#shown = key;
    this.drop();
    return true;
  }
  /** The panel moves on to something with no key (the next pick), or is gone. */
  leave(): void {
    this.#shown = Symbol();
    this.drop();
  }
  /** A question still being read is not asked (one that is open stays). */
  drop(): void {
    this.#reads.next();
    this.#asking = false;
  }
  start(action: A): Run {
    const on = untrack(() => this.#shown);
    const ticket = this.#runs.next();
    this.#pressedOn = on;
    this.#action = action;
    return {
      here: () => untrack(() => this.#shown) === on,
      end: () => { if (this.#runs.isLatest(ticket)) this.#action = null; },
    };
  }
  /** A press that asks first: reads the engine's dry run `call` (`waits`: the action shown as running meanwhile, not
   *  while the question is open) and, when the panel still wants it, asks its `confirm`. After a yes: the dry run, to
   *  run over the songs it names; else null. A dry run without a question (nothing can run) goes to `none`, which says
   *  so or runs what needs no yes. One question at a time: a press while one is read or open asks nothing. */
  async ask<P extends { confirm: Confirm | null }>(call: () => Promise<Res<P>>, none: (p: P & { ok: true }) => void,
    waits?: A): Promise<(P & { ok: true }) | null> {
    if (this.#asking) return null;
    this.#asking = true;
    const ticket = this.#reads.next();
    const read = waits === undefined ? null : this.start(waits);
    try {
      const p = await dryRun(call);
      read?.end();
      if (!p || !this.#reads.isLatest(ticket)) return null;
      if (!p.confirm) { none(p); return null; }
      return (await confirm(p.confirm)) ? p : null;
    } finally {
      if (this.#reads.isLatest(ticket)) this.#asking = false;
    }
  }
}
