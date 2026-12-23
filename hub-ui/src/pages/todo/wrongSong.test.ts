// "Wrong song?" (WrongSongDialog and the VersionsFlow it draws), rendered on the server over the fake backend: the rows
// draw what the engine sent, "None of these" is the song's own action, a running sync and a protected upload take the
// offers away, and a preview nobody waits for never starts.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { render } from 'svelte/server';
import WrongSongDialog from './WrongSongDialog.svelte';
import { NONE_CONFIRM } from './candidates';
import { VersionsFlow } from './versionsFlow.svelte';
import { _resetBridge, api, installBridge } from '$lib/bridge/client';
import { dispatch } from '$lib/bridge/events';
import { createFakeBridge } from '$lib/bridge/fake/bridge';
import { failed } from '$lib/bridge/fake/problemWords';
import type { Candidate, PreviewAnswer, Res, TrackDetail } from '$lib/bridge/types';
import { answerConfirm, confirmRequest } from '$lib/components/confirm';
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
  const asked: string[] = [];
  const stop = confirmRequest.subscribe((p) => {
    if (!p) return;
    asked.push(p.title);
    queueMicrotask(() => { stop(); answerConfirm(yes); });
  });
  return asked;
};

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
  it('is off with the sent reason while the action is blocked', async () => {
    const t = await song();
    const blocked = { ...t, actions: t.actions.map((a) => (a.id === 'reject_current'
      ? { ...a, blocked: true, blocked_text: 'Sent away reason.' } : a)) };
    const button = tag(draw(blocked, new VersionsFlow(() => blocked)), 'none-of-these')!;
    expect(button).toContain('aria-disabled="true"');
    expect(button).toContain('title="Sent away reason."');
  });
  it('asks first: Cancel runs nothing, yes runs it and the dialog may close', async () => {
    const t = await song();
    const reject = vi.spyOn(api, 'reject_current');
    const flow = new VersionsFlow(() => t);
    const asked = press(false);
    expect(await flow.none()).toBe(false);
    expect(asked).toEqual([NONE_CONFIRM.title]);
    expect(reject).not.toHaveBeenCalled();
    press(true);
    expect(await flow.none()).toBe(true);
    expect(reject).toHaveBeenCalledWith('t17', t.rev);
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
