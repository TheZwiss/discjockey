// Keeping a revealed row in view while its scroll container changes height.
//
// A row that becomes the chosen one is scrolled into view once (ListRow, `block: 'nearest'`). The foot (player, sync
// bar) takes layout space under the page, it does not overlay it: when it comes up after the row was revealed, the
// page, a scroll container, gets shorter and a row that sat at its lower edge is now partly cut off. Nothing moves the
// row, so the reveal is done again whenever the container gets shorter (the foot growing, a window made lower).
// A taller container needs no reveal: what was in view still is.

/** The nearest ancestor of `el` that scrolls vertically, or null. `styleOf` is `getComputedStyle` (a test passes its own). */
export function scrollParent(el: Element, styleOf: (e: Element) => { overflowY: string } = getComputedStyle): Element | null {
  for (let p = el.parentElement; p; p = p.parentElement) {
    if (/^(auto|scroll|overlay)$/.test(styleOf(p).overflowY)) return p;
  }
  return null;
}

/** The ResizeObserver surface this uses (a test passes a fake). */
export interface HeightWatcher {
  observe(target: Element): void;
  disconnect(): void;
}
type Watch = new (cb: (entries: { contentRect: { height: number } }[]) => void) => HeightWatcher;

/**
 * Calls `reveal` each time `scroller` becomes shorter than the last height seen (the first report only sets that
 * height). Returns the function that stops watching.
 */
export function revealOnShrink(scroller: Element, reveal: () => void, Observer: Watch = ResizeObserver): () => void {
  let last: number | null = null;
  const watcher = new Observer((entries) => {
    const h = entries[entries.length - 1].contentRect.height;
    const shrank = last !== null && h < last;
    last = h;
    if (shrank) reveal();
  });
  watcher.observe(scroller);
  return () => watcher.disconnect();
}
