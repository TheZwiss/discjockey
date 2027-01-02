// The dry runs a selection panel reads of the engine before a press (several upgrades, several missing songs): one
// answer per button set (`keys`), asked together. Only the newest read's answers are kept, and an answer stays in
// place while a later read about some of its songs is out (`loading`), so the panel's words don't flicker and its
// buttons wait. `of` gives the record read for the songs selected now.
import { CRASHED } from '$lib/bridge/client';
import type { Res } from '$lib/bridge/types';
import { latestOnly } from '$lib/latest';
import { filesVersion } from '$lib/stores/hub';

/** What was read: `ids` are the songs asked. A failed read has no answers and says why in `message`. */
export type Previews<K extends string, A> =
  { ids: string[]; phase: 'loading' | 'ready' | 'error'; message: string } & Record<K, A | null>;

export class PreviewRead<K extends string, A> {
  value = $state.raw<Previews<K, A> | null>(null);
  #reads = latestOnly();
  #keys: readonly K[];
  #ask: (ids: string[], key: K) => Promise<Res<A>>;

  constructor(keys: readonly K[], ask: (ids: string[], key: K) => Promise<Res<A>>) {
    this.#keys = keys;
    this.#ask = ask;
  }

  async read(ids: string[]): Promise<void> {
    const ticket = this.#reads.next();
    const last = this.value;
    // the last answers stay drawn only while they are about some of these songs: another selection starts without them
    const kept = last && ids.some((id) => last.ids.includes(id)) ? last : null;
    this.value = this.#record(ids, 'loading', '', (key) => kept?.[key] ?? null);
    const answers = await Promise.all(this.#keys.map(async (key) => {
      try { return await this.#ask(ids, key); } catch { return { ...CRASHED, message: '' }; }
    }));
    if (!this.#reads.isLatest(ticket)) return;
    const bad = answers.find((a) => !a.ok);
    // no stale buttons: the engine's message stands where they were
    this.value = bad && !bad.ok ? this.#record(ids, 'error', bad.message || bad.said.title_text, () => null)
      : this.#record(ids, 'ready', '', (_, at) => answers[at] as A);
  }
  /** Reads `ids` now, and again after every finished job and every change on disk (`filesVersion`): a run changes what
   *  the answer is about, so does a file that moved. Returns the stop. */
  watch(ids: string[]): () => void {
    return filesVersion.subscribe(() => void this.read(ids));
  }
  /** What a panel's effect does: watches the songs of `asked` (their ids, one per line, so the effect runs again only
   *  when they change), unless it is `paused` or none is picked. Returns what stops the watch. */
  follow(asked: string, paused: boolean): (() => void) | undefined {
    if (paused || !asked) return undefined;
    return this.watch(asked.split('\n'));
  }
  /** The record read for exactly these songs, in this order, else null. While it is `loading` its answers may still be
   *  the last selection's, so a press checks `phase` too. */
  of(ids: string[]): Previews<K, A> | null {
    const v = this.value;
    return v && v.ids.length === ids.length && v.ids.every((id, i) => id === ids[i]) ? v : null;
  }

  #record(ids: string[], phase: 'loading' | 'ready' | 'error', message: string,
    answer: (key: K, at: number) => A | null): Previews<K, A> {
    const answers = Object.fromEntries(this.#keys.map((key, at) => [key, answer(key, at)])) as Record<K, A | null>;
    return { ids, phase, message, ...answers };
  }
}
