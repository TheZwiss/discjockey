// "Wrong song?" (WrongSongDialog and the VersionsFlow it draws), rendered on the server over the fake backend: the rows
// draw what the engine sent, "None of these" is the song's own action with the engine's question and its reason, the
// dialog follows its song when the library changes, a running sync and a protected upload take the offers away, and a
// preview nobody waits for never starts.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { render } from 'svelte/server';
import WrongSongDialog from './WrongSongDialog.svelte';
import { VersionsFlow } from './versionsFlow.svelte';
import { _resetBridge, api, installBridge } from '$lib/bridge/client';
import { dispatch } from '$lib/bridge/events';
import { createFakeBridge } from '$lib/bridge/fake/bridge';
import { failed } from '$lib/bridge/fake/problemWords';
import { SEARCH_GAP } from '$lib/bridge/fake/questions';
import type { Candidate, JobStart, PreviewAnswer, RejectPreview, Res, TrackDetail, TrackAnswer } from '$lib/bridge/types';
import { answerConfirm, confirmRequest, type ConfirmOptions } from '$lib/components/confirm';
import { AllowFlow } from '$lib/decisions/flows.svelte';
import { _resetJobs } from '$lib/stores/jobs';
import { toasts } from '$lib/stores/toasts';

beforeEach(() => {
  (globalThis as any).window = new EventTarget();
  _resetBridge();
  _resetJobs();
  toasts.clear();
  installBridge(createFakeBridge('normal', { speed: 1000, emit: dispatch }));
  vi.spyOn(console, 'warn').mockImplementation(() => {});
});
afterEach(() => {
  sync(false);
  answerConfirm(false);
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

/** A sync in the Terminal, as the hub learns of one. */
function sync(running: boolean): void {
  dispatch({ type: 'ConsoleBusy', running, job: 'job:00000042', kind: 'sync', line: null, text: 'Sync running',
    sentence_text: 'Sync running.', where: null });
}

async function song(more: Partial<TrackDetail> = {}, id = 't17'): Promise<TrackDetail> {
  const r = await api.track(id);
  if (!r.ok) throw new Error(r.message);
  return { ...r.track, ...more };
}
/** A dialog's flow for the song, its search answered. */
async function searched(t: TrackDetail): Promise<VersionsFlow> {
  const flow = new VersionsFlow(() => t);
  await flow.search();
  return flow;
}
const draw = (track: TrackDetail, flow: VersionsFlow) =>
  render(WrongSongDialog, { props: { track, flow, onclose: () => {} } }).body;
const words = (html: string) => html.replace(/<!--[\s\S]*?-->/g, '').replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ').trim();
/** A row of the table, from its `data-key` to the next row or the table's end. */
const row = (html: string, key: string) =>
  html.split('data-test="candidate"').find((part) => part.includes(`data-key="${key}"`))!.split('class="link ')[0];
/** The opening tag of the element with `data-test`, or null. */
const tag = (html: string, test: string) => html.match(new RegExp(`<button[^>]*data-test="${test}"[^>]*>`))?.[0] ?? null;
const press = (yes: boolean) => {
  const asked: ConfirmOptions[] = [];
  const stop = confirmRequest.subscribe((p) => {
    if (!p) return;
    asked.push(p);
    queueMicrotask(() => { stop(); answerConfirm(yes); });
  });
  return asked;
};
/** Answers a call of `name` when the test says so, in the order asked. */
function held<A>(name: 'track' | 'reject_preview') {
  const answers: ((r: A) => void)[] = [];
  vi.spyOn(api, name).mockImplementation(() => new Promise<never>((resolve) => answers.push(resolve as never)));
  return answers;
}
/** A song as the engine answers a read of it. */
const read = (t: TrackDetail): Res<TrackAnswer> => ({ ok: true, track: t });
/** The song with "None of these" blocked, and why. */
const blockedBy = (t: TrackDetail, why: string): TrackDetail => ({ ...t, actions: t.actions.map((a) => (
  a.id === 'reject_current' ? { ...a, blocked: true, blocked_text: why } : a)) });

describe('a version draws what the engine sent', () => {
  // facts that no rule of the window's could read these words from
  const sent = (more: Partial<Candidate>): Candidate => ({
    source: 'youtube_music', id: 'x', title: 'Get Naughty', artist: 'Armin Hermann', duration_s: 268, url: null,
    isrc: null, album: null, label: null, image_url: null, key: 'youtube_music:x', cand_id: 'cand:youtube_music:x',
    source_name: 'YT Music', length_diff_s: 0, can_preview: true, score: 10, matches: false, length_ok: true,
    current: true, rejected: true, length_tone: 'warn', match_tone: 'good', can_use: true, no_preview_text: null,
    line_text: 'sent second line', ...more,
  });
  async function drawn(more: Partial<Candidate>): Promise<string> {
    const t = await song();
    const flow = await searched(t);
    flow.res = { ...flow.res!, candidates: [sent(more)] };
    return row(draw(t, flow), 'youtube_music:x');
  }

  it('its line, both tones, the match, ▶ and "Use this"', async () => {
    const html = await drawn({});
    expect(words(html)).toContain('sent second line');
    expect(html).toMatch(/class="[^"]*\btone-warn\b[^"]*"[^>]*>(<!--[^>]*-->)*4:28/);
    expect(html).toMatch(/class="[^"]*\btone-good\b[^"]*"[^>]*>(<!--[^>]*-->)*10/);
    expect(words(html)).toContain('10 %');
    expect(tag(html, 'preview')).not.toBeNull();
    expect(tag(html, 'use-candidate')).not.toBeNull();
  });
  it('without a tone there is no match, and nothing is offered that the engine does not', async () => {
    const html = await drawn({ match_tone: null, length_tone: null, can_preview: false, can_use: false });
    expect(words(html)).toContain('–');
    expect(words(html)).not.toContain('%');
    expect(html).not.toMatch(/tone-(good|warn)/);
    expect(tag(html, 'preview')).toBeNull();
    expect(tag(html, 'use-candidate')).toBeNull();
    expect(html).not.toContain('▶');
  });
  it('a source that cannot preview shows a greyed ▶ with the sent reason', async () => {
    const html = await drawn({ can_preview: false, no_preview_text: 'Sent reason.' });
    expect(html).toContain('title="Sent reason."');
    expect(tag(html, 'preview')).toBeNull();
  });
  it("names the song in the title and its length under it, whatever its service", async () => {
    const t = await song({ artist: 'Some Artist', title: 'Some Song', duration_s: 100 });
    const flow = new VersionsFlow(() => t);
    const before = words(draw(t, flow));
    expect(before).toContain('Pick another version: Some Artist – Some Song');
    expect(before).toContain('This song: 1:40 · sorted by how well they match');
    await flow.search();
    flow.res = { ...flow.res!, track_duration_s: 201 };
    expect(words(draw(t, flow))).toContain('This song: 3:21 ·');
  });
});

describe('a length nobody knows', () => {
  it('is not said under the title, before the search answers and after', async () => {
    const t = await song({ duration_s: null });
    const flow = new VersionsFlow(() => t);
    const before = words(draw(t, flow));
    expect(before).not.toContain('This song');
    expect(before).toContain('Sorted by how well they match · ▶ plays a 20-second preview');
    await flow.search();
    flow.res = { ...flow.res!, track_duration_s: null };
    expect(words(draw(t, flow))).not.toMatch(/This song|0:00/);
  });
});

describe('the list marks the version in the library and the ones turned down as the song does now', () => {
  /** A dialog whose search answered, for a song that is then read with other marks. */
  async function opened() {
    const t = await song();
    const flow = await searched(t);
    const searches = vi.spyOn(api, 'search_candidates');
    const reads = vi.spyOn(api, 'track');
    const changed = async (more: Partial<TrackDetail>) => {
      reads.mockResolvedValue(read({ ...t, ...more }));
      await flow.reread();
    };
    return { t, flow, searches, changed };
  }
  const settled = () => new Promise((resolve) => setTimeout(resolve, 20));

  it('searches again, once, when the marks changed, and not for a change that leaves them', async () => {
    const { flow, searches, changed } = await opened();
    await changed({ hidden: true, rev: 'favourite, or another song’s job' });
    expect(searches).not.toHaveBeenCalled();
    await changed({ marks_rev: 'another version' });
    await settled();
    expect(searches).toHaveBeenCalledTimes(1);
    await changed({ marks_rev: 'another version', hidden: true });   // the same marks again: no second request
    await settled();
    expect(searches).toHaveBeenCalledTimes(1);
  });
  it('keeps the old list on screen while it searches, without "Use this", and leaves the link and a clip alone', async () => {
    const { t, flow, searches, changed } = await opened();
    flow.link = 'https://youtu.be/abc';
    flow.playingKey = flow.shown.find((c) => c.can_preview)!.key;
    const playing = flow.playingKey;
    searches.mockImplementation(() => new Promise<never>(() => {}));
    await changed({ marks_rev: 'another version' });
    const html = draw(t, flow);
    expect(html).toContain('data-test="candidates"');
    expect(html).not.toContain('data-test="searching"');
    expect(tag(html, 'use-candidate')).toContain('aria-disabled="true"');
    expect(flow).toMatchObject({ link: 'https://youtu.be/abc', playingKey: playing, searching: true });
  });
  it('says why a second search failed above the list it has, and tries again only for newer marks', async () => {
    const { t, flow, searches, changed } = await opened();
    searches.mockResolvedValue(failed('failed', 'Qobuz is away.') as never);
    await changed({ marks_rev: 'another version' });
    await settled();
    const html = draw(t, flow);
    expect(html).toContain('data-test="search-problem"');
    expect(html).toContain('data-test="candidates"');
    await changed({ marks_rev: 'another version', hidden: true });
    await settled();
    expect(searches).toHaveBeenCalledTimes(1);
    await changed({ marks_rev: 'a third' });
    await settled();
    expect(searches).toHaveBeenCalledTimes(2);
  });
  it('waits for a sync to end', async () => {
    const { flow, searches, changed } = await opened();
    flow.searchWhen(false);
    await changed({ marks_rev: 'what the sync put in' });
    await settled();
    expect(searches).not.toHaveBeenCalled();
    flow.searchWhen(true);
    await settled();
    expect(searches).toHaveBeenCalledTimes(1);
  });
  it('leaves a download of its own alone: none while it runs, none once it ended well, one when it failed', async () => {
    const { flow, searches, changed } = await opened();
    flow.job = 'use';
    await changed({ marks_rev: 'the job’s own new version' });
    await settled();
    expect(searches).not.toHaveBeenCalled();
    flow.job = null;
    await changed({ marks_rev: 'the job’s own new version' });
    await settled();
    expect(searches).toHaveBeenCalledTimes(1);
  });
  it('searches once a download that failed is over, and not once one ended well', async () => {
    const { flow, searches, changed } = await opened();
    const version = () => flow.shown.find((c) => c.can_use)!;
    let finish!: () => void;
    vi.spyOn(api, 'use_candidate').mockReturnValueOnce(new Promise((resolve) => {
      finish = () => resolve(failed('failed', 'No.') as never);
    }));
    const lost = flow.use(version());
    await changed({ marks_rev: 'moved, then failed' });
    finish();
    expect(await lost).toBe(false);
    await settled();
    expect(searches).toHaveBeenCalledTimes(1);
    const won = flow.use(version());                                // the fake's own download, which ends well
    await changed({ marks_rev: 'its own new version' });
    expect(await won).toBe(true);
    await settled();
    expect(searches).toHaveBeenCalledTimes(1);
  });
  it('drops a clip whose version the new list no longer has', async () => {
    const { flow, searches, changed } = await opened();
    flow.playingKey = flow.shown.find((c) => c.can_preview)!.key;
    searches.mockResolvedValue({ ...flow.res!, candidates: [], marks_rev: 'another version' } as never);
    await changed({ marks_rev: 'another version' });
    await settled();
    expect(flow.playingKey).toBeNull();
  });
});

describe('a screen reader meets the versions', () => {
  /** The opening tags with this role, in order. */
  const withRole = (html: string, role: string) => html.match(new RegExp(`<[a-z]+[^>]*role="${role}"[^>]*>`, 'g')) ?? [];
  it('a table with named column heads and a cell for every column of every row', async () => {
    const t = await song();
    const flow = await searched(t);
    const html = draw(t, flow);
    expect(withRole(html, 'columnheader')).toHaveLength(6);
    expect(withRole(html, 'columnheader')[0]).toContain('aria-label="Preview"');
    expect(withRole(html, 'columnheader')[5]).toContain('aria-label="Use"');
    expect(withRole(html, 'cell')).toHaveLength(6 * flow.shown.length);
  });
  it('▶ and "Use this" name the version and its source, and ▶ says Stop while it plays', async () => {
    const t = await song();
    const flow = await searched(t);
    const c = flow.shown.find((x) => x.can_preview && x.can_use)!;
    const named = `${c.title} from ${c.source_name}`;
    const label = (html: string, test: string) => tag(row(html, c.key), test)!.match(/aria-label="([^"]*)"/)![1];
    expect(label(draw(t, flow), 'preview')).toBe(`Play a 20-second preview of ${named}`);
    expect(label(draw(t, flow), 'use-candidate')).toBe(`Use this: ${named}`);
    flow.playingKey = c.key;
    expect(label(draw(t, flow), 'preview')).toBe(`Stop the preview of ${named}`);
  });
  it('a greyed ▶ is an image with the reason as its name', async () => {
    const t = await song();
    const flow = await searched(t);
    flow.res = { ...flow.res!, candidates: [{ ...flow.shown[0], can_preview: false, no_preview_text: 'Sent reason.' }] };
    expect(draw(t, flow)).toMatch(/<span[^>]*role="img"[^>]*aria-label="Sent reason\."/);
  });
});

describe('"None of these"', () => {
  it('is there for a song with a file before the search answers, while it runs, after it failed and during a sync', async () => {
    const t = await song();
    const flow = new VersionsFlow(() => t);
    const states: [string, () => void][] = [
      ['before', () => {}],
      ['searching', () => { flow.searching = true; }],
      ['failed', () => { flow.searching = false; flow.problem = failed('offline', 'No connection.'); }],
      ['blocked', () => { flow.problem = null; sync(true); }],
    ];
    for (const [state, reach] of states) {
      reach();
      expect(tag(draw(t, flow), 'none-of-these'), state).not.toBeNull();
    }
  });
  it('is not there for a song whose actions lack it', async () => {
    const t = await song();
    const without = { ...t, actions: t.actions.filter((a) => a.id !== 'reject_current') };
    expect(tag(draw(without, await searched(without)), 'none-of-these')).toBeNull();
    const fileless = await song({}, 't3');
    expect(fileless.path).toBeFalsy();
    expect(tag(draw(fileless, new VersionsFlow(() => fileless)), 'none-of-these')).toBeNull();
  });
  it('is off with the sent reason in the dialog while the action is blocked, and says it is why', async () => {
    const blocked = blockedBy(await song(), 'Sent away reason.');
    const html = draw(blocked, new VersionsFlow(() => blocked));
    const button = tag(html, 'none-of-these')!;
    expect(button).toContain('aria-disabled="true"');
    expect(button).toContain('aria-describedby="none-why"');
    expect(html).toMatch(/<p[^>]*id="none-why"[^>]*>(<!--[^>]*-->)*Sent away reason\./);
    expect(words(html)).toContain('Sent away reason.');
    expect(tag(html, 'allow-downloads')).toBeNull();     // nothing to allow: the song is not on Never download
  });
  it('shows no reason while it is free', async () => {
    const t = await song();
    const html = draw(t, new VersionsFlow(() => t));
    expect(html).not.toContain('data-test="none-why"');
    expect(tag(html, 'none-of-these')).not.toContain('aria-describedby');
  });
  it('on Never download it says why with "Allow downloads" beside it, and that turns it on in the open dialog', async () => {
    await api.never_download(['t17'], true);
    await vi.waitFor(async () => expect((await song()).actions.map((a) => a.id)).toContain('never_download'));
    const t = await song();
    const flow = await searched(t);
    const off = draw(t, flow);
    expect(tag(off, 'none-of-these')).toContain('aria-disabled="true"');
    expect(words(off)).toContain(SEARCH_GAP.never);
    const allow = tag(off, 'allow-downloads')!;
    expect(allow).toBeDefined();
    expect(allow).not.toContain('data-stretch');        // the dialog's small form, not a foot's wide one
    expect(off).not.toContain('data-primary');
    await new AllowFlow().run('t17');
    await flow.reread();
    const on = draw(t, flow);
    expect(tag(on, 'none-of-these')).not.toContain('aria-disabled');
    expect(tag(on, 'allow-downloads')).toBeNull();
    expect(on).not.toContain('data-test="none-why"');
  });
  it("asks the engine's question: Cancel runs nothing, yes runs it and the dialog may close", async () => {
    const t = await song();
    const q = await api.reject_preview('t17');
    if (!q.ok) throw new Error(q.message);
    const reject = vi.spyOn(api, 'reject_current');
    const flow = new VersionsFlow(() => t);
    const asked = press(false);
    expect(await flow.none()).toBe(false);
    expect(asked).toMatchObject([q.confirm]);
    expect(reject).not.toHaveBeenCalled();
    expect(flow.asking).toBe(false);
    press(true);
    expect(await flow.none()).toBe(true);
    expect(reject).toHaveBeenCalledWith('t17', q.rev);
  });
  it('a refusal of the dry run is said in the dialog, and nothing is asked', async () => {
    const t = await song();
    const asked = press(true);
    const reject = vi.spyOn(api, 'reject_current');
    vi.spyOn(api, 'reject_preview').mockResolvedValue(failed('refused', 'Sent refusal.'));
    const flow = new VersionsFlow(() => t);
    expect(await flow.none()).toBe(false);
    expect(flow).toMatchObject({ message: 'Sent refusal.', asking: false, job: null });
    expect(asked).toEqual([]);
    expect(reject).not.toHaveBeenCalled();
  });
  it('asks no second question while one is being fetched, and its button is off', async () => {
    const t = await song();
    const q = await api.reject_preview('t17');
    const answers = held<Res<RejectPreview>>('reject_preview');
    const flow = new VersionsFlow(() => t);
    const first = flow.none();
    expect(flow.asking).toBe(true);
    expect(flow.noneOff(t.actions.find((a) => a.id === 'reject_current')!)).toBe(true);
    expect(await flow.none()).toBe(false);
    expect(answers).toHaveLength(1);
    const asked = press(false);
    answers[0](q);
    await first;
    expect(asked).toHaveLength(1);
    expect(flow.asking).toBe(false);
  });
  it('asks nothing once the dialog is gone, or once a download of its own runs', async () => {
    const t = await song();
    const q = await api.reject_preview('t17');
    const reject = vi.spyOn(api, 'reject_current');
    const asked = press(true);
    for (const leave of [(f: VersionsFlow) => f.leave(), (f: VersionsFlow) => { f.job = 'use'; }]) {
      const answers = held<Res<RejectPreview>>('reject_preview');
      const flow = new VersionsFlow(() => t);
      const done = flow.none();
      leave(flow);
      answers[0](q);
      expect(await done).toBe(false);
      expect(flow.message).toBeNull();
    }
    expect(asked).toEqual([]);
    expect(reject).not.toHaveBeenCalled();
  });
});

describe('the song changes while the dialog is open', () => {
  it('its buttons and the rev they send follow it', async () => {
    const t = await song();
    const flow = new VersionsFlow(() => t);
    const changed = { ...blockedBy(t, 'Sent changed reason.'), rev: 'rev-2', title: 'Renamed Song', duration_s: 100 };
    vi.spyOn(api, 'track').mockResolvedValue(read(changed));
    const sent = vi.spyOn(api, 'use_candidate').mockResolvedValue(failed('refused', 'no') as unknown as Res<JobStart>);
    const linked = vi.spyOn(api, 'use_link').mockResolvedValue(failed('refused', 'no') as unknown as Res<JobStart>);
    await flow.reread();
    const html = draw(t, flow);
    expect(tag(html, 'none-of-these')).toContain('aria-disabled="true"');
    expect(words(html)).toContain('Renamed Song');
    expect(words(html)).toContain('This song: 1:40 ·');
    await flow.search();
    const candidate = flow.res!.candidates.find((c) => c.can_use)!;
    await flow.use(candidate);
    expect(sent).toHaveBeenCalledWith('t17', candidate, 'rev-2');
    flow.link = ' https://youtu.be/x ';
    await flow.useLink();
    expect(linked).toHaveBeenCalledWith('t17', 'https://youtu.be/x', 'rev-2');
  });
  it('the library changing reads it again; the version it opened at does not', async () => {
    const t = await song();
    const reads = vi.spyOn(api, 'track');
    const flow = new VersionsFlow(() => t);
    flow.rereadWhenChanged(3);
    flow.rereadWhenChanged(3);
    expect(reads).not.toHaveBeenCalled();
    flow.rereadWhenChanged(4);
    expect(reads).toHaveBeenCalledTimes(1);
    expect(reads).toHaveBeenCalledWith('t17');
  });
  it('a failed read keeps the song as it was', async () => {
    const t = await song();
    const flow = new VersionsFlow(() => t);
    const reads = vi.spyOn(api, 'track').mockResolvedValue(read({ ...t, rev: 'rev-2' }));
    await flow.reread();
    reads.mockResolvedValue(failed('changed', 'Gone.') as unknown as Res<TrackAnswer>);
    await flow.reread();
    expect(flow.song.rev).toBe('rev-2');
  });
  it('only the newest read counts, and none once the dialog is gone', async () => {
    const t = await song();
    const flow = new VersionsFlow(() => t);
    const answers = held<Res<TrackAnswer>>('track');
    const first = flow.reread();
    const second = flow.reread();
    answers[1](read({ ...t, rev: 'newer' }));
    await second;
    answers[0](read({ ...t, rev: 'older' }));
    await first;
    expect(flow.song.rev).toBe('newer');
    const last = flow.reread();
    flow.leave();
    answers[2](read({ ...t, rev: 'after' }));
    await last;
    expect(flow.song.rev).toBe('newer');
  });
  it('a read that changes the rev does not disturb the download the dialog runs', async () => {
    const t = await song();
    const flow = await searched(t);
    const sent = vi.spyOn(api, 'use_candidate');
    const candidate = flow.res!.candidates.find((c) => c.can_use)!;
    const done = flow.use(candidate);
    vi.spyOn(api, 'track').mockResolvedValue(read({ ...t, rev: 'mid-job' }));
    await flow.reread();
    expect(flow).toMatchObject({ job: 'use', usingKey: candidate.key });
    expect(await done).toBe(true);
    expect(sent).toHaveBeenCalledWith('t17', candidate, t.rev);
    expect(flow).toMatchObject({ job: null, usingKey: null, message: null });
  });
});

describe('a sync that starts while the dialog is open', () => {
  it('turns ▶ and "Use this" off, and says why', async () => {
    const t = await song();
    const flow = await searched(t);
    const open = draw(t, flow);
    expect(open).not.toContain('data-test="search-blocked"');
    expect(tag(open, 'use-candidate')).not.toContain('aria-disabled');
    sync(true);
    const html = draw(t, flow);
    expect(html).toContain('data-test="search-blocked"');
    expect(tag(html, 'preview')).toMatch(/\sdisabled\b/);
    expect(tag(html, 'use-candidate')).toContain('aria-disabled="true"');
  });
  it('a clip that plays can still be stopped, and no other can be started', async () => {
    const t = await song();
    const flow = await searched(t);
    const [a, b] = flow.shown.filter((c) => c.can_preview);
    flow.playingKey = a.key;
    sync(true);
    const html = draw(t, flow);
    expect(tag(row(html, a.key), 'preview')).not.toMatch(/\sdisabled\b/);
    expect(tag(row(html, b.key), 'preview')).toMatch(/\sdisabled\b/);
  });
  it('the search runs by itself when it ends, only if none has answered', async () => {
    const t = await song();
    const search = vi.spyOn(api, 'search_candidates');
    const flow = new VersionsFlow(() => t);
    flow.searchWhen(false);
    expect(search).not.toHaveBeenCalled();
    flow.problem = failed('offline', 'No connection.');     // another failure waits for Try again
    flow.searchWhen(true);
    expect(search).not.toHaveBeenCalled();
    flow.problem = failed('sync_running', 'A sync runs.');  // refused a moment before the hub said so
    flow.searchWhen(true);
    expect(search).toHaveBeenCalledTimes(1);
    await vi.waitFor(() => expect(flow.res).not.toBeNull());
    flow.searchWhen(true);
    expect(search).toHaveBeenCalledTimes(1);
  });
  it("shows the engine's words with Try again for a refused search until the hub says so", async () => {
    const t = await song();
    const flow = new VersionsFlow(() => t);
    flow.problem = failed('sync_running', 'A sync runs.');
    const html = draw(t, flow);
    expect(html).toContain('data-test="search-problem"');
    expect(words(html)).toContain('Try again');
    expect(html).not.toContain('data-test="search-blocked"');
  });
});

describe('a protected upload leaves the list', () => {
  const protectedOf = (flow: VersionsFlow) => flow.res!.candidates.find((c) => c.id === 'drm6')!;

  it('after its preview', async () => {
    const t = await song();
    const flow = await searched(t);
    const drm = protectedOf(flow);
    await flow.preview(drm);
    expect(flow.shown.map((c) => c.key)).not.toContain(drm.key);
    expect(flow.shown).toHaveLength(flow.res!.candidates.length - 1);
    expect(flow.message).toContain('DRM-protected');
    expect(flow.previewKey).toBeNull();
  });
  it('after its "Use this", and the dialog stays open', async () => {
    const t = await song();
    const flow = await searched(t);
    const drm = protectedOf(flow);
    vi.spyOn(api, 'use_candidate').mockResolvedValue(failed('protected', 'This upload is protected.'));
    expect(await flow.use(drm)).toBe(false);
    expect(flow.shown.map((c) => c.key)).not.toContain(drm.key);
    expect(flow).toMatchObject({ message: 'This upload is protected.', job: null, usingKey: null });
  });
  it('a list left empty by it says nothing was found', async () => {
    const t = await song();
    const flow = await searched(t);
    flow.res = { ...flow.res!, candidates: [protectedOf(flow)] };
    await flow.preview(protectedOf(flow));
    const html = draw(t, flow);
    expect(html).toContain('data-test="no-candidates"');
    expect(html).not.toContain('data-test="candidates"');
  });
});

describe('a preview that is still being fetched', () => {
  /** A preview whose answer comes when the test says so, and the clip elements made for one. */
  async function pending() {
    const t = await song();
    const flow = await searched(t);
    const answers: ((r: Res<PreviewAnswer>) => void)[] = [];
    vi.spyOn(api, 'preview').mockImplementation(() => new Promise((resolve) => answers.push(resolve)));
    const clips: { src: string }[] = [];
    vi.stubGlobal('Audio', class {
      src = '';
      currentTime = 0;
      constructor() { clips.push(this); }
      addEventListener() {}
      removeAttribute() {}
      load() {}
      pause() {}
      play() { return Promise.resolve(); }
    });
    const [a, b] = flow.res!.candidates.filter((c) => c.can_preview);
    return { flow, a, b, answers, clips };
  }
  const answer = (url: string): Res<PreviewAnswer> => ({ ok: true, url, path: '/x' });

  it('never starts once the dialog is silenced', async () => {
    const { flow, a, answers, clips } = await pending();
    const played = flow.preview(a);
    flow.hush();
    answers[0](answer('one'));
    await played;
    expect(clips).toEqual([]);
    expect(flow).toMatchObject({ previewKey: null, playingKey: null });
  });
  it('gives way to the one asked after it', async () => {
    const { flow, a, b, answers, clips } = await pending();
    const first = flow.preview(a);
    const second = flow.preview(b);
    answers[1](answer('two'));
    await second;
    answers[0](answer('one'));
    await first;
    expect(clips.map((c) => c.src)).toEqual(['two']);
    expect(flow.playingKey).toBe(b.key);
  });
});
