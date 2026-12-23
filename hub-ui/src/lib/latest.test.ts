import { describe, expect, it } from 'vitest';
import { latestOnly, newerOnly } from './latest';

describe('latestOnly', () => {
  it('keeps the reply of the newest request only', () => {
    const gate = latestOnly();
    const older = gate.next();
    const newer = gate.next();
    // the older reply comes last (a slow dashboard call): it must not overwrite the newer one
    expect(gate.isLatest(newer)).toBe(true);
    expect(gate.isLatest(older)).toBe(false);
  });
  it('keeps a lone request', () => {
    const gate = latestOnly();
    expect(gate.isLatest(gate.next())).toBe(true);
  });
  it('keeps two gates apart', () => {
    const a = latestOnly();
    const b = latestOnly();
    const t = a.next();
    b.next();
    b.next();
    expect(a.isLatest(t)).toBe(true);
  });
});

describe('newerOnly', () => {
  it('applies an answer while a later request is still out, and never an older one over a newer one', () => {
    const gate = newerOnly();
    const first = gate.next();
    const second = gate.next();
    expect(gate.isNewer(first)).toBe(true);
    gate.applied(first);
    expect(gate.isNewer(second)).toBe(true);
    gate.applied(second);
    expect(gate.isNewer(first)).toBe(false);
  });
  it('applies nothing asked for before it was closed', () => {
    const gate = newerOnly();
    const open = gate.next();
    gate.close();
    expect(gate.isNewer(open)).toBe(false);
    expect(gate.isNewer(gate.next())).toBe(true);
  });
});
