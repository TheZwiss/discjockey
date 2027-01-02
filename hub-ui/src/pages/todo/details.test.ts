// What To-do's details draw from the selected item and the song's answer (`check`, `missing`, `upgrade`, `actions`),
// rendered on the server with the fake backend's own details: the foot holds the check's, the missing song's or the
// upgrade's buttons, else the one button of the song's actions To-do has a place for.
import { afterAll, beforeAll, describe, expect, it, vi } from 'vitest';
import { render } from 'svelte/server';
import Details from './Details.svelte';
import { createFakeBridge } from '$lib/bridge/fake/bridge';
import { missingSet } from '$lib/bridge/fake/missingFiles';
import type { Action, ActionId, Fail, TodoGroupKey, TodoItem, TrackDetail } from '$lib/bridge/types';

// the compare player stops its animation when it goes, which the server render does at once
beforeAll(() => { vi.stubGlobal('cancelAnimationFrame', () => {}); });
afterAll(() => { vi.unstubAllGlobals(); });

type Fake = ReturnType<typeof createFakeBridge>;
const fake = (scenario: string): Fake => createFakeBridge(scenario, { speed: 1000 });
async function itemsOf(f: Fake, group: TodoGroupKey): Promise<TodoItem[]> {
  const r = await f.todo('all', true);
  if (!r.ok) throw new Error(r.message);
  return r.groups.find((g) => g.key === group)?.items ?? [];
}
async function detailOf(f: Fake, id: string): Promise<TrackDetail> {
  const r = await f.track(id);
  if (!r.ok) throw new Error(r.message);
  return r.track;
}
/** the first item of a group (or the one of `id`) with its song's details */
async function picked(scenario: string, group: TodoGroupKey, id?: string) {
  const f = fake(scenario);
  const item = (await itemsOf(f, group)).find((i) => !id || i.track_id === id);
  if (!item) throw new Error(`no ${group} item in ${scenario}`);
  return { item, track: await detailOf(f, item.track_id) };
}
const offer = (id: ActionId, label: string, primary = false): Action =>
  ({ id, label, tip_text: null, primary, blocked: false, blocked_text: null, command: '' });

const testIds = (html: string): string[] => [...html.matchAll(/data-test="([^"]*)"/g)].map((m) => m[1]);
/** the panel's html, the `data-test`s of its body and of its foot in the order drawn */
function draw(track: TrackDetail, item: TodoItem | null, more: { error?: Fail } = {}) {
  const none = () => {};
  const { body } = render(Details, { props: { track, item, onhidden: none, onversions: none, onretry: none,
    selectedRow: () => null, ...more } });
  const at = body.indexOf('data-panel-foot');
  const foot = at < 0 ? '' : body.slice(at);
  return { body, tests: testIds(body), foot: testIds(foot), footHtml: foot };
}

describe("an open rekordbox check comes first", () => {
  it('draws its steps and Done, and offers no Hide', async () => {
    const { item, track } = await picked('library:aiff-check-converted', 'rekordbox_check');
    const d = draw(track, item);
    expect(d.foot).toContain('rekordbox-done');
    expect(d.tests).not.toContain('hide');
    expect(d.tests).not.toContain('aiff-card');
    // a song already hidden can still be unhidden: the engine offers it, and the panel draws what it is offered
    const hidden = { ...track, hidden: true, actions: [...track.actions, offer('hide', 'Unhide')] };
    expect(draw(hidden, item).tests).toContain('hide');
  });
});

describe('the drop zone', () => {
  it("says what adding a file deletes beforehand, in the engine's words, and nothing otherwise", async () => {
    const { item, track } = await picked('normal', 'not_found');
    const zone = { ...track, actions: [offer('add_bought_file', 'Get a lossless file')] };
    const said = draw({ ...zone, bought_deletes_text: 'It goes, says the engine.' }, item);
    expect(said.body).toContain('It goes, says the engine.');
    expect(draw({ ...zone, bought_deletes_text: null }, item).body).not.toContain('says the engine');
  });
});

describe('the drop zone of a blocked action', () => {
  it("says the engine's reason in place of what to drop, and is marked as off", async () => {
    // t17's drive is away: the fake blocks the action as the engine does
    const { item, track } = await picked('todo:offline', 'weak', 't17');
    const action = track.actions.find((a) => a.id === 'add_bought_file');
    expect(action?.blocked_text).toBeTruthy();
    const d = draw(track, item);
    expect(d.body).toContain('data-state="blocked"');
    const zone = d.body.slice(d.body.indexOf('data-test="dropzone"'));
    expect(zone.slice(0, zone.indexOf('</div>'))).toContain(action!.blocked_text!);
    expect(zone).toMatch(/^[^>]*aria-disabled="true"/);
    expect(d.body).not.toContain('Drag the file here');
    expect(d.body).not.toContain('renamed and filed automatically');
    // the card still stands, with where to buy
    expect(d.tests).toContain('get-better');
    expect(d.body).toContain('Beatport');
  });
});

describe('a failed re-read of the song on screen', () => {
  it('says so in a compact card above the details, which stay', async () => {
    const { item, track } = await picked('normal', 'weak');
    const error = { ok: false as const, kind: 'error' as const, message: 'x',
      said: { headline: 'Something went wrong.', detail: null, way: null } } as unknown as Fail;
    const d = draw(track, item, { error });
    const card = d.body.indexOf('data-note="problem"');
    expect(card).toBeGreaterThan(-1);
    expect(card).toBeLessThan(d.body.indexOf('data-test="head-line"'));
    expect(d.tests).toContain('current-file');
    expect(draw(track, item).body).not.toContain('data-note="problem"');
  });
});

describe('a parked upgrade', () => {
  it('Replace with lossless and Discard, and no current file card', async () => {
    const { item, track } = await picked('normal', 'upgrade_ready', 't2');
    const d = draw(track, item);
    expect(d.foot).toEqual(['upgrade-replace', 'upgrade-discard']);
    expect(d.tests).not.toContain('current-file');
    expect(d.tests).not.toContain('get-better');
  });
});

describe('a song whose file waits as missing', () => {
  const ids = () => missingSet((fake('missing_files') as any)._ctx.s)!;

  it('a playlist song: the note, Download again over Don\'t want it, its file put back with nothing to buy', async () => {
    const { item, track } = await picked('missing_files', 'missing_file', ids().parked);
    const d = draw(track, item);
    expect(d.tests).toContain('missing-note');
    expect(d.foot.filter((t) => t.startsWith('missing'))).toEqual(['missing-action', 'missing-also']);
    expect(d.body).toContain('Put its file back');
    expect(d.tests).toContain('bought-file');
    expect(d.body).not.toContain('Beatport');
    expect(d.tests).not.toContain('wrong-song');
    expect(d.body).not.toContain('data-test="upgrade-');
  });
  /** one foot button as drawn: its words, variant, whether it is off and its tooltip; and the line under it */
  const button = (html: string, test: string) => {
    const found = html.match(new RegExp(`<button([^>]*data-test="${test}"[^>]*)>([\\s\\S]*?)</button>`));
    if (!found) return null;
    const [, attrs, inner] = found;
    return { label: inner.replace(/<!--.*?-->|<[^>]*>/g, '').trim(), variant: attrs.match(/class="btn (\w+)/)?.[1],
      off: attrs.includes('aria-disabled="true"'), tip: attrs.match(/ title="([^"]*)"/)?.[1] ?? null };
  };

  it('its buttons are the sent ones: label, tone, off while `why_not` is set, the note under it from `foot_note`', async () => {
    const { item, track } = await picked('missing_files', 'missing_file', ids().plain);
    const m = track.missing!;
    const sent = (over: Partial<typeof m>) => draw({ ...track, missing: { ...m, ...over } }, item).footHtml;
    const free = sent({ label: 'L!', tone: 'filled', why_not: null, foot_note: null, also: { ...m.also!, label: 'A!', why_not: null, foot_note: null } });
    expect(button(free, 'missing-action')).toEqual({ label: 'L!', variant: 'filled', off: false, tip: null });
    expect(button(free, 'missing-also')).toEqual({ label: 'A!', variant: 'danger', off: false, tip: null });
    expect(free).not.toContain('data-test="missing-why"');
    const held = sent({ tone: 'danger', why_not: 'check_open', foot_note: 'N!', also: { ...m.also!, why_not: 'check_open', foot_note: 'ALSO!' } });
    expect(button(held, 'missing-action')).toMatchObject({ variant: 'danger', off: true, tip: 'N!' });
    expect(button(held, 'missing-also')).toMatchObject({ off: true, tip: 'ALSO!' });
    expect(held).toContain('N!');
    expect(held).toContain('data-test="missing-why"');
    expect(held).toContain('data-test="missing-also-why"');
    // found in several places: the note above says why, so the buttons are off with nothing under them
    const said = sent({ why_not: 'found_twice', foot_note: null, also: null });
    expect(button(said, 'missing-action')).toMatchObject({ off: true, tip: null });
    expect(button(said, 'missing-also')).toBeNull();
    expect(said).not.toContain('data-test="missing-why"');
  });

  it('a lossless one takes no bought file; an own one is not downloaded again', async () => {
    const plain = await picked('missing_files', 'missing_file', ids().plain);
    expect(draw(plain.track, plain.item).tests).not.toContain('get-better');
    const own = await picked('missing_files', 'missing_file', ids().ownParked);
    const d = draw(own.track, own.item);
    expect(d.tests).not.toContain('get-better');
    expect(d.footHtml).toContain('data-action="dont_want"');
    expect(d.footHtml).not.toContain('data-action="download_again"');
  });
  it('a hidden one offers Unhide', async () => {
    const { item, track } = await picked('missing_files', 'missing_file', ids().hidden);
    expect(draw(track, item).body).toContain('Unhide');
  });
  it('with an open check, the foot is the check\'s and the note still says the file is missing', async () => {
    const { item, track } = await picked('missing_files', 'rekordbox_check', ids().ownCheck);
    const d = draw(track, item);
    expect(d.foot).toContain('rekordbox-done');
    expect(d.tests).not.toContain('missing-action');
    expect(d.tests).toContain('missing-note');
  });
});

describe("the song's actions, where no decision stands", () => {
  it('a song without a file: Find a version, buy links and the drop zone under the action\'s own words', async () => {
    const { item, track } = await picked('normal', 'not_found');
    const d = draw(track, item);
    expect(d.foot).toEqual(['wrong-song']);
    expect(d.footHtml).toContain('Find a version');
    expect(d.body).toContain('Get a lossless file');
    expect(d.body).toContain('Beatport');
    expect(d.tests).toContain('hide');
    expect(d.tests).not.toContain('current-file');
  });
  it('a lossy file: Wrong song? over the current file, its player, and an empty foot', async () => {
    const { item, track } = await picked('normal', 'weak');
    const d = draw(track, item);
    expect(d.foot).toEqual([]);
    expect(d.tests).toContain('wrong-song');
    expect(d.body).toContain('Wrong song?');
    expect(d.body).toContain('class="mini');
    expect(draw({ ...track, path: null }, item).body).not.toContain('class="mini');
  });
  it('an Other item: Show in Finder, also where a Convert To-do doesn\'t offer is the primary one', async () => {
    const { item, track } = await picked('normal', 'weak');
    const other: TodoItem = { ...item, group: 'other' };
    const actions = [offer('convert', 'Convert to AIFF', true), offer('search_candidates', 'Wrong song?'),
      offer('show_in_finder', 'Show in Finder')];
    const d = draw({ ...track, actions }, other);
    expect(d.foot).toEqual(['show-in-finder']);
    expect(d.tests).not.toContain('aiff-card');
    expect(draw({ ...track, actions: actions.slice(0, 2) }, other).foot).toEqual([]);
  });
  it('None of these is the dialog\'s button: the panel draws it nowhere', async () => {
    const { item, track } = await picked('normal', 'weak');
    expect(track.actions.map((a) => a.id)).toContain('reject_current');
    expect(draw(track, item).body).not.toContain('None of these');
  });
  it('a CDJ item: the AIFF card and Convert while the song offers it', async () => {
    const { item, track } = await picked('todo:cdj', 'cdj', 'own:13');   // one Convert can run on
    expect(track.actions.map((a) => a.id)).toContain('convert');
    const d = draw(track, item);
    expect(d.tests).toContain('aiff-card');
    expect(d.foot).toEqual(['aiff-run']);
    expect(d.tests).toContain('hide');
    const without = draw({ ...track, actions: track.actions.filter((a) => a.id !== 'convert') }, item);
    expect(without.tests).not.toContain('aiff-card');
    expect(without.foot).toEqual([]);
  });
});

describe('the words of a song\'s file, as sent', () => {
  it('a file that is away: why, where its picture would be', async () => {
    const { item, track } = await picked('normal', 'weak');
    const d = draw({ ...track, file_state: 'offline', file_state_text: 'Away, says the engine' }, item);
    expect(d.body).toContain('Away, says the engine');
    expect(draw(track, item).body).not.toContain('Away, says the engine');
  });
  it('a file not checked yet: the neutral badge and the sent line beside it', async () => {
    const { item, track } = await picked('normal', 'weak');
    const d = draw({ ...track, sound_checked: false, quality_text: 'Unchecked, says the engine' }, item);
    expect(d.tests).toContain('not-checked');
    expect(d.body).toContain('Unchecked, says the engine');
    expect(draw(track, item).tests).not.toContain('not-checked');
  });
  it('a song without a file: when Qobuz is tried, and what a free download asks for', async () => {
    const { item, track } = await picked('normal', 'not_found');
    const free = { url: 'https://hypeddit.com/x', host: 'hypeddit.com', direct: false, title: 'T', uploader: 'U',
      line_text: 'Line, says the engine', hint_text: 'Hint, says the engine' };
    const d = draw({ ...track, next_qobuz_check_text: 'Next, says the engine', free_downloads: [free] }, item);
    expect(d.body).toContain('Next, says the engine');
    expect(d.body).toContain('Line, says the engine');
    expect(d.body).toContain('Hint, says the engine');
    // the next try is said once: a NOT FOUND song's `detail` is the same words from the same date
    expect(item.detail).toBeTruthy();
    expect(d.body).not.toContain('Others');
    // no next try to name: no empty card
    expect(draw(track, item).tests).toContain('still-looking');
    expect(draw({ ...track, next_qobuz_check: null, next_qobuz_check_text: null }, item).tests).not.toContain('still-looking');
  });
  it("names the file and how its source was found", async () => {
    const { item, track } = await picked('normal', 'weak');
    const d = draw({ ...track, source_how_text: 'How, says the engine', format_line: 'AIFF' }, item);
    expect(d.body).toContain('How, says the engine');
    const missing = await picked('missing_files', 'missing_file', missingSet((fake('missing_files') as any)._ctx.s)!.plain);
    expect(draw({ ...missing.track, file_name: 'Named by the engine.aiff' }, missing.item).body)
      .toContain('Named by the engine.aiff');
  });
});

describe('a song with a file on Never download', () => {
  const never = async (scenario: string, group: TodoGroupKey, id?: string) => {
    const f = fake(scenario);
    const item = (await itemsOf(f, group)).find((i) => !id || i.track_id === id)!;
    (f as any)._ctx.s.never.push(item.track_id);
    return { item, track: await detailOf(f, item.track_id) };
  };
  it('Allow downloads under whatever else the foot holds', async () => {
    const parked = await never('normal', 'upgrade_ready', 't2');
    expect(draw(parked.track, parked.item).foot).toEqual(['upgrade-replace', 'upgrade-discard', 'allow-downloads']);
    const checked = await never('library:aiff-check-converted', 'rekordbox_check');
    const foot = draw(checked.track, checked.item).foot;
    expect(foot).toContain('rekordbox-done');
    expect(foot.at(-1)).toBe('allow-downloads');
    const plain = await never('normal', 'weak');
    expect(draw(plain.track, plain.item).foot).toEqual(['allow-downloads']);
    // beside the Other items' filled button, under it
    const other = { ...plain.track, actions: [offer('never_download', 'Allow downloads'), offer('show_in_finder', 'Show in Finder')] };
    expect(draw(other, plain.item).foot).toEqual(['show-in-finder', 'allow-downloads']);
  });
  it('no such button for a song that may be downloaded', async () => {
    const { item, track } = await picked('normal', 'weak');
    expect(draw(track, item).foot).not.toContain('allow-downloads');
  });
});
