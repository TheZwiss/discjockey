import { describe, expect, it, vi } from 'vitest';
import { revealOnShrink, scrollParent, type HeightWatcher } from './reveal';

describe('scrollParent', () => {
  const node = (overflowY: string, parentElement: unknown = null) => ({ overflowY, parentElement }) as unknown as Element;
  const styleOf = (e: Element) => ({ overflowY: (e as unknown as { overflowY: string }).overflowY });

  it('is the nearest ancestor that scrolls vertically, never the element itself', () => {
    const page = node('auto');
    const wrapper = node('visible', page);
    const row = node('scroll', wrapper);
    expect(scrollParent(row, styleOf)).toBe(page);
  });

  it('counts auto, scroll and overlay; hidden, clip and visible do not scroll', () => {
    for (const y of ['auto', 'scroll', 'overlay']) expect(scrollParent(node('visible', node(y)), styleOf)).not.toBeNull();
    for (const y of ['hidden', 'clip', 'visible']) expect(scrollParent(node('visible', node(y)), styleOf)).toBeNull();
  });
});

describe('revealOnShrink', () => {
  // a ResizeObserver whose reports the test sends by hand
  function fake() {
    const watchers: { cb: (e: { contentRect: { height: number } }[]) => void; disconnect: ReturnType<typeof vi.fn> }[] = [];
    class Observer implements HeightWatcher {
      disconnect = vi.fn();
      constructor(cb: (e: { contentRect: { height: number } }[]) => void) { watchers.push({ cb, disconnect: this.disconnect }); }
      observe() {}
    }
    const report = (...heights: number[]) => watchers[0].cb(heights.map((height) => ({ contentRect: { height } })));
    return { Observer, report, watchers };
  }

  it('reveals when the container gets shorter, not on the first report and not when it gets taller', () => {
    const { Observer, report } = fake();
    const reveal = vi.fn();
    revealOnShrink({} as Element, reveal, Observer);
    report(600);
    expect(reveal).not.toHaveBeenCalled();
    report(556);   // the foot came up
    expect(reveal).toHaveBeenCalledTimes(1);
    report(556);
    report(600);   // the foot went
    expect(reveal).toHaveBeenCalledTimes(1);
    report(580);
    expect(reveal).toHaveBeenCalledTimes(2);
  });

  it('judges the last entry of a report and stops watching on request', () => {
    const { Observer, report, watchers } = fake();
    const reveal = vi.fn();
    const stop = revealOnShrink({} as Element, reveal, Observer);
    report(600);
    report(590, 570);
    expect(reveal).toHaveBeenCalledTimes(1);
    stop();
    expect(watchers[0].disconnect).toHaveBeenCalledTimes(1);
  });
});
