// The parity cases on the fake's functions (tests/fixtures/parity/*.json; the same cases run on Python in
// tests/test_parity_cases.py): the fake says what the engine says.
import { describe, expect, it } from 'vitest';
import { PARITY } from './parity';
import { CASES } from './parityCases';

describe('parity cases on the fake', () => {
  it('has cases with unique ids', () => {
    expect(CASES.length).toBeGreaterThan(0);
    expect(new Set(CASES.map((c) => c.id)).size).toBe(CASES.length);
  });
  it('names a function of the registry in every case, and uses every function of it', () => {
    const named = new Set(CASES.map((c) => c.fn));
    expect([...named].filter((n) => !(n in PARITY))).toEqual([]);
    expect(Object.keys(PARITY).filter((n) => !named.has(n))).toEqual([]);
  });
  it.each(CASES.map((c) => [c.id, c] as const))('%s', (_id, c) => {
    expect(PARITY[c.fn](...c.args)).toEqual(c.expect);
  });
});
