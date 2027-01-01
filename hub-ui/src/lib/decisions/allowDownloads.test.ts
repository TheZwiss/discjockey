// "Allow downloads", drawn: only when the engine offers it, in its words, never filled, and off while another change
// runs. That both details draw it is in their own tests; what a press does is AllowFlow's (flows.test.ts).
import { describe, expect, it, vi } from 'vitest';
import { render } from 'svelte/server';
import type { Action } from '$lib/bridge/types';
import AllowDownloads from './AllowDownloads.svelte';

const busy = vi.hoisted(() => ({ on: false }));
vi.mock('$lib/stores/hub', async (original) => {
  const { readable } = await import('svelte/store');
  return { ...(await original<typeof import('$lib/stores/hub')>()),
    writeBusy: { subscribe: (run: (v: boolean) => void) => readable(busy.on).subscribe(run) },
    writeBlockedReason: { subscribe: (run: (v: string) => void) => readable('Another change, says the store').subscribe(run) } };
});

const allow: Action = { id: 'never_download', label: 'Label, says the engine', tip_text: null, primary: false,
  blocked: false, blocked_text: null, command: '' };
const draw = (actions: Action[], compact = false) => render(AllowDownloads, { props: { track_id: 't1', actions, compact } }).body;

describe('AllowDownloads', () => {
  it('draws the sent button, quiet, and nothing when it is not offered', () => {
    busy.on = false;
    const body = draw([allow]);
    expect(body).toContain('Label, says the engine');
    expect(body).toContain('data-test="allow-downloads"');
    expect(body).not.toContain('data-primary');
    expect(body).not.toContain('aria-disabled');
    expect(draw([{ ...allow, id: 'hide' }])).not.toContain('<button');
  });
  it('is a panel foot\'s wide button, or small at its own width beside a reason line', () => {
    busy.on = false;
    expect(draw([allow])).toContain('data-stretch');
    const compact = draw([allow], true);
    expect(compact).not.toContain('data-stretch');
    expect(compact).toMatch(/class="[^"]*\bsm\b/);
  });
  it('waits while another change runs, and says why', () => {
    busy.on = true;
    const body = draw([allow]);
    expect(body).toContain('aria-disabled="true"');
    expect(body).toContain('Another change, says the store');
  });
});
