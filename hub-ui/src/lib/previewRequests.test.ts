import { describe, expect, it } from 'vitest';
import { PREVIEW_DEBOUNCE_MS, previewRequests } from './previewRequests';

describe('preview requests', () => {
  it('drops answers that arrive out of order', async () => {
    const req = previewRequests();
    let shown: string | null = null;
    const ask = async (id: number, answer: string, ms: number) => {
      await new Promise((r) => setTimeout(r, ms));
      if (req.isLatest(id)) shown = answer;
    };
    const slow = ask(req.next(), 'old', 30);
    const fast = ask(req.next(), 'new', 5);
    await Promise.all([slow, fast]);
    expect(shown).toBe('new');
  });
  it('cancel drops the answer in flight', () => {
    const req = previewRequests();
    const id = req.next();
    req.cancel();
    expect(req.isLatest(id)).toBe(false);
    expect(req.isLatest(req.next())).toBe(true);
  });
  it('rests the list for 300 ms before the engine is asked', () => {
    expect(PREVIEW_DEBOUNCE_MS).toBe(300);
  });
});
