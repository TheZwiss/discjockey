import { describe, expect, it } from 'vitest';
import { HONEST_NOTE, clampLimit, footerLabels, isChanged, isService } from './limitsModel';

// The zones, verdicts, comparisons, today and backlog lines, warning rows, suggestion and extra options are the
// engine's (tests/test_hub_views.py, tests/fixtures/parity/limits.json); what stays here is the draft and the route.
describe('the draft', () => {
  it('labels Back and Save; both stay, off until something changed', () => {
    const saved = { limit: 60, extra_today: 0 };
    expect(isChanged({ limit: 60, extra: 0 }, saved)).toBe(false);
    expect(isChanged({ limit: 61, extra: 0 }, saved)).toBe(true);
    expect(isChanged({ limit: 60, extra: 5 }, saved)).toBe(true);
    expect(footerLabels({ limit: 60, extra: 0 }, saved)).toEqual({ back: 'Undo', save: 'Save' });
    expect(footerLabels({ limit: 90, extra: 0 }, saved)).toEqual({ back: 'Back to 60', save: 'Save 90 a day' });
    expect(footerLabels({ limit: 60, extra: 10 }, saved)).toEqual({ back: 'Undo', save: 'Save +10 for today' });
    expect(footerLabels({ limit: 60, extra: 0 }, { limit: 60, extra_today: 10 })).toEqual({ back: 'Undo', save: 'Save' });
  });
  it('holds a typed limit to the sent bounds', () => {
    expect([clampLimit(0, 500), clampLimit(-4, 500), clampLimit(61.6, 500), clampLimit(900, 500)]).toEqual([1, 1, 62, 500]);
    expect(clampLimit(70, 60)).toBe(60);
  });
});

describe('the route', () => {
  it('knows the contract services', () => {
    expect(['qobuz', 'youtube', 'soundcloud'].map(isService)).toEqual([true, true, true]);
    expect([isService('tidal'), isService(undefined), isService('')]).toEqual([false, false, false]);
  });
  it('has an honest note for every service', () => {
    expect(HONEST_NOTE.youtube).toMatch(/Google account/);
    expect(Object.keys(HONEST_NOTE)).toEqual(['qobuz', 'youtube', 'soundcloud']);
  });
});
