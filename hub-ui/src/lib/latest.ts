// Replies that may come back out of order (two quick refreshes: a JobFinished, then a data bump): `next()` numbers a
// request, and only the newest one's reply may be applied (`isLatest`). The older reply is dropped, so it can't put
// an older state back over a newer one (final review M12).
export function latestOnly() {
  let n = 0;
  return {
    next: (): number => ++n,
    isLatest: (ticket: number): boolean => ticket === n,
  };
}

/**
 * For a read somebody waits for (a save and its read back): an answer is applied unless one to a later request is in
 * place already, so a newer request that is still out does not make the older answer go to waste (`latestOnly` would
 * drop it, and the waiting caller would go on with what was there before).
 */
export function newerOnly() {
  let asked = 0;
  let shown = 0;
  return {
    next: (): number => ++asked,
    /** nothing later than `ticket` is in place */
    isNewer: (ticket: number): boolean => ticket >= shown,
    /** `ticket`'s answer is the one in place now */
    applied: (ticket: number): void => { shown = ticket; },
    /** no answer to a request made so far is applied any more */
    close: (): void => { shown = ++asked; },
  };
}
