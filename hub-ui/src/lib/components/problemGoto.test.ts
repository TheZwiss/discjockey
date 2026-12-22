import { describe, expect, it } from 'vitest';
import { CASES } from '../bridge/fake/parityCases';
import type { ProblemAction } from '../bridge/types';
import { gotoLink } from './problemGoto';

describe('gotoLink', () => {
  // every button the engine's problem words can carry, as the parity cases record them
  const actions = CASES.filter((c) => c.fn === 'problem_words')
    .map((c) => (c.expect as { action: ProblemAction | null }).action).filter((a) => a !== null);
  it('gives every place the engine names an address, the card\'s own buttons none', () => {
    expect(actions.length).toBeGreaterThan(0);
    for (const a of actions) {
      if (a.goto === 'retry' || a.goto === 'report') expect(gotoLink(a)).toBeNull();
      else expect(gotoLink(a)).toEqual({ label: a.label, href: `#/${a.goto.replace('_', '/')}` });
    }
  });
  it('has no link for a problem without a way on', () => expect(gotoLink(null)).toBeNull());
});
