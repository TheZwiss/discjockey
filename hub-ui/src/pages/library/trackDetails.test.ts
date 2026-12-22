// What the Library's details draw from the song's answer (`decision`, `actions`), rendered on the server with the fake
// backend's own details: a decision draws its foot; without one the foot has Convert or Rename and Open in To-do, in
// the engine's order and no other button, and the AIFF card stands with the first of the two.
import { afterAll, beforeAll, describe, expect, it, vi } from 'vitest';
import { render } from 'svelte/server';
import TrackDetails from './TrackDetails.svelte';
import { createFakeBridge } from '$lib/bridge/fake/bridge';
import { isDuplicate, type Action, type ActionId, type Spectrum, type TrackDetail } from '$lib/bridge/types';

// the compare player stops its animation when it goes, which the server render does at once
beforeAll(() => { vi.stubGlobal('cancelAnimationFrame', () => {}); });
afterAll(() => { vi.unstubAllGlobals(); });

const track = async (scenario: string, id: string): Promise<TrackDetail> => {
  const r = await createFakeBridge(scenario, { speed: 1000 }).track(id);
  if (!r.ok) throw new Error(r.message);
  return r.track;
};
const offer = (id: ActionId, label: string): Action =>
  ({ id, label, tip_text: null, primary: false, blocked: false, blocked_text: null, command: '' });
const todo = offer('todo', 'Open in To-do');
const convert = offer('convert', 'Convert to AIFF');

/** the panel's html and its foot's `data-test`s, in the order drawn */
function draw(detail: TrackDetail, more: { spectrum?: Spectrum | null; spectrumLoading?: boolean } = {}) {
  const none = () => {};
  const { body } = render(TrackDetails, { props: { detail, onretry: none, onrecheck: none, onfinder: none, ontodo: none,
    ...more } });
  const at = body.indexOf('data-panel-foot');
  const foot = at < 0 ? '' : body.slice(at);
  return { body, foot, tests: [...foot.matchAll(/data-test="([^"]*)"/g)].map((m) => m[1]) };
}

describe('the foot of a song with a decision', () => {
  it('the parked upgrade: Replace with lossless and Discard', async () => {
    const t = await track('normal', 't2');
    expect(t.decision?.kind).toBe('upgrade');
    expect(draw(t).tests).toEqual(['upgrade-replace', 'upgrade-discard']);
    expect(draw(t).body).not.toContain('data-test="aiff-card"');
  });
  it('the rekordbox check a Convert left: Done and Undo', async () => {
    const t = await track('library:aiff-check-converted', 'own:1');
    expect(t.decision?.kind).toBe('check');
    expect(draw(t).tests).toEqual(expect.arrayContaining(['rekordbox-done']));
    expect(draw(t).body).not.toContain('data-test="aiff-card"');
  });
  it('a duplicate group one of its files is in: Keep the file that stays', async () => {
    const f = createFakeBridge('todo_duplicates', { speed: 1000 });
    const list = await f.todo('all', true);
    if (!list.ok) throw new Error(list.message);
    const group = list.groups.flatMap((g) => g.items).find(isDuplicate)!;
    const r = await f.track(group.pair.files.find((x) => x.song_key)!.song_key!);
    if (!r.ok) throw new Error(r.message);
    expect(r.track.decision?.kind).toBe('duplicate');
    expect(draw(r.track).tests).toEqual(expect.arrayContaining(['duplicates-keep']));
  });
});

describe('the foot of a song without a decision: its actions the Library has a place for, in their order', () => {
  it('Convert and Open in To-do, either way round, and no other button', async () => {
    const t = await track('library:aiff-flac', 'own:1');
    const others = [offer('search_candidates', 'Wrong song?'), offer('hide', 'Hide')];
    expect(draw({ ...t, actions: [convert, todo, ...others] }).tests).toEqual(['aiff-run', 'details-todo']);
    expect(draw({ ...t, actions: [todo, convert, ...others] }).tests).toEqual(['details-todo', 'aiff-run']);
    expect(draw({ ...t, actions: others }).tests).toEqual([]);
  });
  it('the AIFF card stands only while Convert or Rename is offered', async () => {
    const t = await track('library:aiff-flac', 'own:1');
    expect(draw(t).body).toContain('data-test="aiff-card"');
    expect(draw({ ...t, actions: [todo] }).body).not.toContain('data-test="aiff-card"');
    const renamed = await track('library:aiff-rename', 'own:7');
    expect(renamed.actions.map((a) => a.id)).toContain('rename');
    expect(draw(renamed).tests).toContain('aiff-run');
  });
  it('a song whose file waits as missing: Open in To-do lands on its Missing files item', async () => {
    const t = await track('missing_files', 't7');
    expect(t.missing?.in_missing_files).toBe(true);
    const { tests, foot } = draw(t);
    expect(tests).toEqual(['missing-open-todo']);
    expect(foot).toContain('href="#/todo?filter=missing_file&amp;track=t7"');
  });
});

describe("the file's picture", () => {
  it('stays while the next one is fetched; a skeleton only before the first', async () => {
    const t = await track('library:aiff-flac', 'own:1');
    const r = await createFakeBridge('library:aiff-flac', { speed: 1000 }).spectrum('own:1', 'current');
    if (!r.ok) throw new Error(r.message);
    const drawn = draw(t, { spectrum: r.spectrum, spectrumLoading: true }).body;
    expect(drawn).toContain('<canvas');
    const first = draw(t, { spectrumLoading: true }).body;
    expect(first).not.toContain('<canvas');
    expect(first).not.toContain('data-test="spectrum-empty"');
  });
  it('a file that is not there says why in its place', async () => {
    const t = await track('library:aiff-flac', 'own:1');
    const gone = { ...t, audio_url: null, file_state: 'offline' as const, file_state_text: 'Offline: connect the drive', actions: [] };
    expect(draw(gone).body).toMatch(/data-test="spectrum-empty"[^>]*>Offline: connect the drive</);
  });
});
