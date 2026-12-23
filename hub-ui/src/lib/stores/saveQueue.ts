// Brief saves that are operations on what is stored (one Favourites edit, one crate switch): the window shows each at
// once and sends them one after the other, because two calls sent side by side can be stored in either order (pywebview
// answers each on its own thread).
import { CRASHED } from '../bridge/client';
import type { Fail, Res } from '../bridge/types';

export type SaveQueueIO<S> = {
  /** what to show instead of what is stored while saves are under way; null: what is stored */
  pending: (shown: S | null) => void;
  /** a save was refused */
  failed: (refusal: Fail) => void;
};

/**
 * `save(shown, send)`: shows `shown` at once and runs `send` (the write and the read that brings it back) after every
 * earlier save. What is shown stays until the last one is done, so no older stored state shows in between. A refusal
 * drops the saves waiting behind it (they were made on top of the refused one), shows what is stored and reports once.
 */
export function saveQueue<S>(io: SaveQueueIO<S>): (shown: S, send: () => Promise<Res<unknown>>) => Promise<void> {
  let tail: Promise<void> = Promise.resolve();
  let asked = 0;
  let dropped = 0;   // saves up to this number are not sent
  return (shown, send) => {
    const mine = ++asked;
    io.pending(shown);
    const done = tail.then(async () => {
      if (mine <= dropped) return;
      const r = await send().catch(() => CRASHED);
      if (!r.ok) {
        dropped = asked;
        io.pending(null);
        io.failed(r);
      } else if (mine === asked) io.pending(null);
    });
    tail = done.catch(() => undefined);
    return done;
  };
}
