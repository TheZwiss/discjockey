import { describe, expect, it } from 'vitest';
import { HONEST_NOTE, clampLimit, isChanged, isService, saveProblem } from './limitsModel';

// The zones, verdicts, comparisons, today and backlog lines, warning rows, suggestion and extra options are the
// engine's (tests/test_hub_views.py, tests/fixtures/parity/limits.json); what stays here is the draft and the route.
describe('the draft', () => {
  it('is changed when the limit or the extra differs from the saved setting', () => {
    const saved = { limit: 60, extra_today: 0 };
    expect(isChanged({ limit: 60, extra: 0 }, saved)).toBe(false);
    expect(isChanged({ limit: 61, extra: 0 }, saved)).toBe(true);
    expect(isChanged({ limit: 60, extra: 5 }, saved)).toBe(true);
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

describe('the foot\'s note of a failed save', () => {
  const said = (title_text: string, detail_text: string | null) => ({ title_text, detail_text, action: null });
  it('is a refusal\'s message alone', () => {
    expect(saveProblem({ kind: 'refused', message: 'Not saved: close it.', said: said('That isn\'t possible.', 'Not saved: close it.') }))
      .toEqual({ title: null, message: 'Not saved: close it.' });
  });
  it('stands the headline over its detail, so no sentence is said twice', () => {
    expect(saveProblem({ kind: 'crashed', message: 'Something unexpected went wrong. Try again.',
      said: said('Something went wrong', 'Try again.') })).toEqual({ title: 'Something went wrong', message: 'Try again.' });
  });
  it('is the headline alone when there is nothing under it', () => {
    const line = 'Not while a sync runs. Try again when it\'s finished.';
    expect(saveProblem({ kind: 'sync_running', message: line, said: said(line, null) })).toEqual({ title: null, message: line });
  });
});
