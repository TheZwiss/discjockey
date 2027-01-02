// What one parked better version's "In rekordbox" card and foot draw of the engine's answer, rendered on the server: the
// card without a choice, and a button the engine blocks.
import { beforeEach, describe, expect, it } from 'vitest';
import { render } from 'svelte/server';
import { _resetBridge, installBridge } from '../bridge/client';
import { dispatch } from '../bridge/events';
import { createFakeBridge } from '../bridge/fake/bridge';
import type { Todo, TrackDetail, Upgrade } from '../bridge/types';
import { KEPT_FILE } from './decisionModel';
import { UpgradeFlow } from './flows.svelte';
import UpgradeFoot from './UpgradeFoot.svelte';
import UpgradeWaysCard from './UpgradeWaysCard.svelte';

let upgrade: Upgrade;

beforeEach(async () => {
  (globalThis as any).window = new EventTarget();
  _resetBridge();
  const fake = createFakeBridge('todo:upgrade-group', { emit: dispatch });
  installBridge(fake);
  const todo = await fake.todo('all', false) as Todo & { ok: true };
  const first = todo.groups.find((g) => g.key === 'upgrade_ready')!.items[0];
  upgrade = (await fake.track(first.track_id) as { track: TrackDetail }).track.upgrade!;
});

/** `upgrade` with the one way it has when Same track isn't possible, its button as given. */
const oneWay = (button: Partial<Upgrade['ways']['options'][number]['button']> = {}): Upgrade => {
  const option = upgrade.ways.options[0];
  return { ...upgrade, ways: { ...upgrade.ways, choice: false, way: option.way, reason_text: 'Sent reason',
    options: [{ ...option, button: { ...option.button, ...button } }] } };
};

describe('the "In rekordbox" card without a choice', () => {
  it('says why first, above what will happen: it is the one thing on the card to act on', () => {
    const { ways } = oneWay();
    const body = render(UpgradeWaysCard, { props: { ways, way: ways.way, onpick: () => {}, kept: KEPT_FILE,
      summary: 'a new track', test: 'upgrade' } }).body;
    const outcome = ways.options[0].outcomes[0].text;
    expect(body.indexOf('Sent reason')).toBeGreaterThan(-1);
    expect(body.indexOf('Sent reason')).toBeLessThan(body.indexOf(outcome));
    expect(body.indexOf(outcome)).toBeLessThan(body.indexOf(KEPT_FILE.text));
  });
});

describe('the upgrade foot with a way the engine blocks', () => {
  it('has its button off and its reason readable, for VoiceOver too', () => {
    const blocked = oneWay({ blocked: true, blocked_text: 'Connect your file\'s drive first' });
    const body = render(UpgradeFoot, { props: { track_id: 't1', rev: null, upgrade: blocked, flow: new UpgradeFlow() } }).body;
    const button = body.match(/<button[^>]*data-test="upgrade-replace"[^>]*>/)![0];
    expect(button).toContain('aria-disabled="true"');
    // the button's description: VoiceOver reads a title after the name, and the pointer gets it as the tooltip
    expect(button).toContain('title="Connect your file\'s drive first"');
    expect(button).not.toContain('aria-hidden');
  });
});
