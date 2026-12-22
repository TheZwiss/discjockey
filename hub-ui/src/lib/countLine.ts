// The count line of a panel the person edits (Playlists: the tidy-up's ticks, the save question's switches and ticks):
// the engine counts the choice as the person has it now, asked once they rest, and until its answer comes the line
// shown stays, dimmed. One controller for both panels (MovesPanel, ChangePanel); the panel holds the answer (`key` of
// the choice it is for, and the text) in its own state and passes the key it shows to `want`.
import { PREVIEW_DEBOUNCE_MS, previewRequests } from './previewRequests';

/** A choice as a key: the choice the bridge is sent, as JSON, so two equal choices have one key (ticking a file and
 *  unticking it again is the choice the line already answers). */
export const choiceKey = (choice: unknown): string => JSON.stringify(choice);

/** The shown line answers an older choice than the person's now (dimmed from the moment the choice changes, not once
 *  the question is asked). `key` null: no choice is being made. */
export const isOld = (key: string | null, answered: string | null): boolean => key !== null && key !== answered;

/** Timers the controller sets and clears (injected by a test). */
export type Timers = { set: (fn: () => void, ms: number) => unknown; clear: (handle: unknown) => void };
const SYSTEM_TIMERS: Timers = { set: (fn, ms) => setTimeout(fn, ms), clear: (h) => clearTimeout(h as ReturnType<typeof setTimeout>) };

export function countLine(timers: Timers = SYSTEM_TIMERS, rest = PREVIEW_DEBOUNCE_MS) {
  const requests = previewRequests();
  let failing = false;
  return {
    /** The person's choice is `key`; the line shown answers `answered`. Asks (`ask`) once the choice has rested, unless
     *  the line already answers it (or there is no choice): then nothing is asked and an ask still on its way is dropped.
     *  `ask` gets `isCurrent`: false once a newer choice, `cancel()` or an answer to the shown key came, so a late answer
     *  is not shown. Returns what an effect cleans up with (the pending timer). */
    want(key: string | null, answered: string | null, ask: (isCurrent: () => boolean) => void | Promise<void>): () => void {
      if (key === null || key === answered) { requests.cancel(); return () => {}; }
      const id = requests.next();
      const handle = timers.set(() => void ask(() => requests.isLatest(id)), rest);
      return () => timers.clear(handle);
    },
    /** No answer is wanted any more (the panel is left, its list is replaced, a nearer answer came). */
    cancel: (): void => requests.cancel(),
    /** A count failed: true for the first failure of a streak, which the panel tells; the line shown stays (dimmed) and
     *  the next choice asks again, so a streak must not toast on every tick. */
    failed(): boolean {
      const first = !failing;
      failing = true;
      return first;
    },
    /** A count was answered (or the list is new): the next failure starts a new streak. */
    answered(): void { failing = false; },
  };
}
