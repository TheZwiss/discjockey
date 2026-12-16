import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { __mounted } from './mounted';

describe('__mounted', () => {
  beforeEach(() => { (globalThis as any).window = {}; });
  afterEach(() => { delete (globalThis as any).window; });

  it('collects each path once in window.__mounted', () => {
    __mounted('src/lib/components/A.svelte');
    __mounted('src/lib/components/A.svelte');
    __mounted('src/pages/B.svelte');
    const set = (globalThis as any).window.__mounted as Set<string>;
    expect(set).toBeInstanceOf(Set);
    expect(set.size).toBe(2);
    expect(set.has('src/pages/B.svelte')).toBe(true);
  });
});
