// A group head's button, rendered on the server with the heads the engine's fake sends, while another program writes:
// only a Resume waits for it. "Upgrade all" and "Convert all" only select rows.
import { beforeAll, describe, expect, it } from 'vitest';
import { render } from 'svelte/server';
import { createFakeBridge } from '$lib/bridge/fake/bridge';
import { _resetBridge, installBridge } from '$lib/bridge/client';
import { refreshHub } from '$lib/stores/hub';
import type { Todo } from '$lib/bridge/types';
import HeadButton from './HeadButton.svelte';
import { groupOf, headOf, type GroupHead } from './todoModel';

async function cdjHeadOf(scenario: string): Promise<GroupHead> {
  const view = (await createFakeBridge(scenario, { speed: 1000 }).todo('cdj', true)) as unknown as Todo;
  const head = headOf(groupOf(view, 'cdj'), { phase: undefined, offers: undefined });
  if (!head) throw new Error(`no head button in ${scenario}`);
  return head;
}
const draw = (head: GroupHead) =>
  render(HeadButton, { props: { head, onclick: () => {}, test: 'sent-test' } }).body;

let all: GroupHead;
let resume: GroupHead;
beforeAll(async () => {
  all = await cdjHeadOf('todo:cdj');
  resume = await cdjHeadOf('todo:cdj-resume');
});

describe('a group head\'s button', () => {
  it('is the engine\'s words, on while nothing writes', () => {
    for (const head of [all, resume]) {
      const body = draw(head);
      expect(body).toContain(head.action.label);
      expect(body).toContain('data-test="sent-test"');
      expect(body).not.toContain('aria-disabled');
    }
  });

  it('while something writes, only a Resume waits, with the reason as its tooltip', async () => {
    (globalThis as any).window = new EventTarget();  // the bridge's window (node has no DOM)
    _resetBridge();
    installBridge(createFakeBridge('console'));
    await refreshHub();
    expect(draw(all)).not.toContain('aria-disabled');
    const waiting = draw(resume);
    expect(waiting).toContain('aria-disabled="true"');
    expect(waiting).toMatch(/title="[^"]*terminal[^"]*"/);
  });

  it('a button the engine blocks is off with its reason, whichever it is', () => {
    for (const head of [all, resume]) {
      const body = draw({ ...head, off: true, action: { ...head.action, blocked: true, blocked_text: 'Sent reason' } });
      expect(body).toContain('aria-disabled="true"');
    }
    const body = draw({ ...all, off: true, action: { ...all.action, blocked: true, blocked_text: 'Sent reason' } });
    expect(body).toContain('title="Sent reason"');
  });
});
