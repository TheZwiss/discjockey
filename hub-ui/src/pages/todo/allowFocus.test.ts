// Where the focus goes once "Allow downloads" has run and its button is gone (issue 64): both details hand it to the list
// the song was picked from. The button itself is replaced here, so what it is given is read off its props.
import { afterAll, beforeAll, describe, expect, it, vi } from 'vitest';
import { render } from 'svelte/server';
import TrackDetails from '../library/TrackDetails.svelte';
import Details from './Details.svelte';
import { createFakeBridge } from '$lib/bridge/fake/bridge';
import type { TrackDetail } from '$lib/bridge/types';

const given = vi.hoisted(() => [] as unknown[]);
vi.mock('$lib/decisions/AllowDownloads.svelte', () => ({
  default: (_renderer: unknown, props: { then?: unknown }) => { given.push(props.then); },
}));

const track = async (): Promise<TrackDetail> => {
  const r = await createFakeBridge('normal', { speed: 1000 }).track('t2');
  if (!r.ok) throw new Error(r.message);
  return r.track;
};
const none = () => {};
// the compare player stops its animation when it goes, which the server render does at once
beforeAll(() => { vi.stubGlobal('cancelAnimationFrame', () => {}); });
afterAll(() => { vi.unstubAllGlobals(); });

describe('the focus "Allow downloads" leaves behind', () => {
  it("goes to To-do's selected row", async () => {
    given.length = 0;
    const row = () => null;
    void render(Details, { props: { track: await track(), item: null, onhidden: none, onversions: none, onretry: none,
      selectedRow: row } }).body;
    expect(given).toEqual([row]);
  });
  it("goes to the Library's list", async () => {
    given.length = 0;
    const list = () => null;
    void render(TrackDetails, { props: { detail: await track(), onretry: none, onrecheck: none, onfinder: none,
      ontodo: none, list } }).body;
    expect(given).toEqual([list]);
  });
});
