import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { choiceKey, countLine, isOld } from './countLine';
import { PREVIEW_DEBOUNCE_MS } from './previewRequests';

/** A panel in small: the answered line (`key`, `text`) and the engine's answers, which a test settles by hand. */
function panel() {
  const line = countLine();
  const shown = { key: 'start' as string | null, text: 'start line' as string | null };
  const asked: string[] = [];
  const settle = new Map<string, (text: string) => void>();
  /** The person's choice is now `key` (what an effect of the panel does on every change). */
  const choose = (key: string | null) => line.want(key, shown.key, async (isCurrent) => {
    asked.push(String(key));
    const text = await new Promise<string>((resolve) => settle.set(String(key), resolve));
    if (isCurrent()) { shown.key = key; shown.text = text; }
  });
  return { line, shown, asked, settle, choose };
}

describe('the count line controller', () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it('asks once the choice has rested, and only about the newest choice', async () => {
    const p = panel();
    const first = p.choose('a');
    vi.advanceTimersByTime(PREVIEW_DEBOUNCE_MS - 1);
    first();                                   // the choice changed before the rest: the effect cleans up
    p.choose('ab');
    vi.advanceTimersByTime(PREVIEW_DEBOUNCE_MS - 1);
    expect(p.asked).toEqual([]);
    vi.advanceTimersByTime(1);
    expect(p.asked).toEqual(['ab']);
  });

  it('drops an answer to an older choice: the newest one shows', async () => {
    const p = panel();
    p.choose('a');
    vi.advanceTimersByTime(PREVIEW_DEBOUNCE_MS);
    p.choose('ab');                            // a newer choice while the first answer is on its way
    vi.advanceTimersByTime(PREVIEW_DEBOUNCE_MS);
    expect(p.asked).toEqual(['a', 'ab']);
    p.settle.get('ab')!('line for ab');
    await vi.advanceTimersByTimeAsync(0);
    p.settle.get('a')!('line for a (late)');
    await vi.advanceTimersByTimeAsync(0);
    expect(p.shown).toEqual({ key: 'ab', text: 'line for ab' });
  });

  it('the line is old from the moment the choice changes, not 300 ms later', () => {
    expect(isOld('a', 'start')).toBe(true);
    expect(isOld('start', 'start')).toBe(false);
    expect(isOld(null, 'start')).toBe(false);   // no choice is being made
    expect(isOld('a', null)).toBe(true);        // no answer yet
  });

  it('a choice that returns to the answered one asks nothing, and drops an ask on its way', async () => {
    const p = panel();
    p.choose('a');                               // ticked a file ...
    vi.advanceTimersByTime(PREVIEW_DEBOUNCE_MS);
    expect(p.asked).toEqual(['a']);
    p.choose('start');                           // ... and unticked it again while the ask is out
    vi.advanceTimersByTime(PREVIEW_DEBOUNCE_MS * 2);
    expect(p.asked).toEqual(['a']);
    p.settle.get('a')!('line for a');
    await vi.advanceTimersByTimeAsync(0);
    expect(p.shown).toEqual({ key: 'start', text: 'start line' });   // the late answer to the choice left is not shown
  });

  it('a returning choice before the rest asks nothing at all', () => {
    const p = panel();
    const first = p.choose('a');
    vi.advanceTimersByTime(PREVIEW_DEBOUNCE_MS - 10);
    first();
    p.choose('start');
    vi.advanceTimersByTime(PREVIEW_DEBOUNCE_MS * 2);
    expect(p.asked).toEqual([]);
  });

  it('no choice asks nothing', () => {
    const p = panel();
    p.choose(null);
    vi.advanceTimersByTime(PREVIEW_DEBOUNCE_MS * 2);
    expect(p.asked).toEqual([]);
  });

  it('a new list answers for its default choice; the ticks carried over then ask once', () => {
    const p = panel();
    p.line.cancel();                             // a newer list's answer cancels the count asked for the older one
    p.shown.key = choiceKey({ moves: [[1, 'a']] });   // the new list's answer is for the default save
    p.choose(choiceKey({ moves: [[1, 'a'], [2, 'b']] }));   // the person's carried ticks differ from it
    vi.advanceTimersByTime(PREVIEW_DEBOUNCE_MS);
    expect(p.asked).toEqual([choiceKey({ moves: [[1, 'a'], [2, 'b']] })]);
  });

  it('cancel drops the ask on its way', async () => {
    const p = panel();
    p.choose('a');
    vi.advanceTimersByTime(PREVIEW_DEBOUNCE_MS);
    p.line.cancel();
    p.settle.get('a')!('late');
    await vi.advanceTimersByTimeAsync(0);
    expect(p.shown.key).toBe('start');
  });

  it('tells a failed count once per streak, and again after an answer', () => {
    const line = countLine();
    expect([line.failed(), line.failed(), line.failed()]).toEqual([true, false, false]);
    line.answered();
    expect(line.failed()).toBe(true);
  });

  it('two equal choices have one key', () => {
    expect(choiceKey([[1, 'a'], [2, 'b']])).toBe(choiceKey([[1, 'a'], [2, 'b']]));
    expect(choiceKey([[1, 'a']])).not.toBe(choiceKey([[2, 'a']]));
  });
});
