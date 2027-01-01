// What the Library's details draw from the song's answer (`decision`, `actions`), rendered on the server with the fake
// backend's own details: a decision draws its foot; without one the foot has Convert or Rename and Open in To-do, in
// the engine's order and no other button, and the AIFF card stands with the first of the two.
import { afterAll, beforeAll, describe, expect, it, vi } from 'vitest';
import { render } from 'svelte/server';
import TrackDetails from './TrackDetails.svelte';
import { createFakeBridge } from '$lib/bridge/fake/bridge';
import { failed } from '$lib/bridge/fake/problemWords';
import type { Picture } from '$lib/decisions';
import { isDuplicate, type Action, type ActionId, type Fail, type LibraryRow, type TrackDetail } from '$lib/bridge/types';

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
function draw(detail: TrackDetail | null, more: { current?: Picture; upgrade?: Picture; error?: Fail; pending?: LibraryRow } = {}) {
  const none = () => {};
  const { body } = render(TrackDetails, { props: { detail, onretry: none, onrecheck: none, onfinder: none, ontodo: none,
    list: () => null, ...more } });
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
    const group = list.groups.flatMap((g) => g.items).filter(isDuplicate).find((d) => d.pair.why === 'same_song')!;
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
  it('None of these is the dialog\'s button: the panel draws it nowhere', async () => {
    const t = await track('normal', 't2');   // a playlist song: the user's own songs are never offered it
    expect(t.actions.map((a) => a.id)).toContain('reject_current');
    expect(draw(t).body).not.toContain('None of these');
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
    const drawn = draw(t, { current: { spectrum: r.spectrum, loading: true, error: null } }).body;
    expect(drawn).toContain('<canvas');
    expect(drawn).toContain('role="img"');
    const first = draw(t, { current: { spectrum: null, loading: true, error: null } }).body;
    expect(first).not.toContain('<canvas');
    expect(first).not.toContain('data-test="spectrum-empty"');
  });
  it('a file that is not there says why in its place', async () => {
    const t = await track('library:aiff-flac', 'own:1');
    const gone = { ...t, audio_url: null, file_state: 'offline' as const, file_state_text: 'Offline: connect the drive', actions: [] };
    expect(draw(gone).body).toMatch(/data-test="spectrum-empty"[^>]*><span[^>]*>Offline: connect the drive</);
  });
  it('the upgrade cards: the new version waits, or says why it failed, and never "No file yet" for it', async () => {
    const t = await track('normal', 't2');
    const r = await createFakeBridge('normal', { speed: 1000 }).spectrum('t2', 'current');
    if (!r.ok) throw new Error(r.message);
    const now = { spectrum: r.spectrum, loading: false, error: null };
    const waiting = draw(t, { current: now, upgrade: { spectrum: null, loading: true, error: null } }).body;
    expect(waiting).not.toContain('No file yet');
    const failed = draw(t, { current: now, upgrade: { spectrum: null, loading: false, error: "Couldn't read it." } }).body;
    expect(failed).toContain('title="Couldn\'t read it."');
    expect(failed).not.toContain('No file yet');
  });
});

describe('what stands over the track card', () => {
  const broke = failed('failed', 'It broke.');
  it('a re-read of the song on screen that fails says so, above the details from before', async () => {
    const t = await track('library:aiff-flac', 'own:1');
    const { body } = draw(t, { error: broke });
    expect(body).toContain('It broke.');
    expect(body.indexOf('It broke.')).toBeLessThan(body.indexOf('data-test="head-line"'));
    expect(draw(t).body).not.toContain('It broke.');
  });
  it('a waiting song is headed by what it waits for, not by a quality badge', async () => {
    const t = await track('normal', 't2');
    const { body } = draw({ ...t, wait_mark: { tone: 'quiet', text: 'Waiting', tip_text: 'Downloads at the next sync' } });
    const head = body.slice(body.indexOf('data-test="head-state"'), body.indexOf('data-test="current-file"'));
    expect(head).toContain('>Waiting<');
    expect(head).not.toContain('class="qb"');
  });
  it('an unknown "Added" is the dash of every other unknown fact', async () => {
    const t = await track('library:aiff-flac', 'own:1');
    expect(draw({ ...t, added: null }).body).toMatch(/Added<[\s\S]{0,200}>–</);
  });
});

describe('a song without a file, drawn from its row', () => {
  const row = async (): Promise<LibraryRow> => {
    const f = createFakeBridge('normal', { speed: 1000 });
    const r = await f.library('all', null, '', 'all', null);
    if (!r.ok) throw new Error(r.message);
    return r.rows.find((x) => x.file_state === 'no_file')!;
  };
  it('its head has the row\'s mark, its note the row\'s words, and Open in To-do stands while it is on the list', async () => {
    const pending = await row();
    const mark = { tone: 'quiet' as const, text: 'Waiting', tip_text: '' };
    const listed = draw(null, { pending: { ...pending, wait_mark: mark, no_file_text: 'What happens next.', in_todo: true } });
    expect(listed.body).toContain('>Waiting<');
    expect(listed.body).toContain('What happens next.');
    expect(listed.tests).toEqual(['details-todo']);
    expect(draw(null, { pending: { ...pending, in_todo: false } }).tests).toEqual([]);
  });
});

describe('a song with a file on Never download', () => {
  const never = async (scenario: string, id: string): Promise<TrackDetail> => {
    const f = createFakeBridge(scenario, { speed: 1000 });
    (f as any)._ctx.s.never.push(id);
    const r = await f.track(id);
    if (!r.ok) throw new Error(r.message);
    return r.track;
  };
  it('Allow downloads under whatever else the foot holds', async () => {
    expect(draw(await never('normal', 't2')).tests).toEqual(['upgrade-replace', 'upgrade-discard', 'allow-downloads']);
    const checked = draw(await never('library:aiff-check-converted', 'own:1')).tests;
    expect(checked).toContain('rekordbox-done');
    expect(checked.at(-1)).toBe('allow-downloads');
    const t = await track('normal', 't2');
    const plain = { ...t, decision: null, actions: [todo, offer('never_download', 'Allow downloads')] };
    expect(draw(plain).tests).toEqual(['details-todo', 'allow-downloads']);
  });
  it('under a duplicate group’s Keep', async () => {
    const f = createFakeBridge('todo_duplicates', { speed: 1000 });
    const list = await f.todo('all', true);
    if (!list.ok) throw new Error(list.message);
    const id = list.groups.flatMap((g) => g.items).filter(isDuplicate).find((d) => d.pair.why === 'same_song')!
      .pair.files.find((x) => x.song_key)!.song_key!;
    (f as any)._ctx.s.never.push(id);
    const r = await f.track(id);
    if (!r.ok) throw new Error(r.message);
    const tests = draw(r.track).tests;
    expect(tests).toContain('duplicates-keep');
    expect(tests.at(-1)).toBe('allow-downloads');
  });
  it('no such button for a song that may be downloaded', async () => {
    expect(draw(await track('normal', 't2')).tests).not.toContain('allow-downloads');
  });
});
