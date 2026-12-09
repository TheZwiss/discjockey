// The Missing files words and counts (issue 43, plan §5.4 and §7.4) against the fake bridge's scenario `missing_files`,
// which answers as the engine does: the window shows the engine's words and counts what it is told.
import { describe, expect, it } from 'vitest';
import type { MissingPreview, MissingResult, Todo, TodoItem, TrackDetail } from '../bridge/types';
import { createFakeBridge } from '../bridge/fake/bridge';
import { missingSet, REASON_WORDS } from '../bridge/fake/missingFiles';
import {
  currentPreviews, missingButtons, missingEnd, missingFoot, missingNote, missingRowWords, missingSelectedTitle,
} from './missingModel';

async function scene() {
  const f = createFakeBridge('missing_files');
  const ids = missingSet((f as any)._ctx.s)!;
  const t = (await f.todo('all', true)) as Todo & { ok: true };
  const items = t.groups.find((g) => g.key === 'missing_file')!.items;
  const by = (id: string): TodoItem => items.find((i) => i.track_id === id)!;
  const detail = async (id: string) => ((await f.track(id)) as { ok: true; track: TrackDetail }).track;
  return { f, ids, items, by, detail };
}

describe('the labels (§5.4)', () => {
  it('the selection\'s head (the buttons\' words and the confirm are the engine\'s)', () => {
    expect(missingSelectedTitle(2)).toBe('2 songs selected');
  });
});

describe('one song: the foot and the note', () => {
  it('a playlist song: Download again, filled, enabled, no reason', async () => {
    const { ids, detail } = await scene();
    expect(missingFoot(await detail(ids.plain))).toMatchObject({ action: 'download_again', label: 'Download again', variant: 'filled',
      disabled: false, tip: null, hint: null });
  });
  it('a playlist song has a second button, Don\'t want it…, from the engine\'s `also`; any other song has none', async () => {
    const { ids, detail } = await scene();
    for (const id of [ids.plain, ids.parked]) {
      const d = await detail(id);
      expect(missingFoot(d)!.also).toEqual({ action: 'dont_want', label: d.missing!.also!.label, variant: 'danger', disabled: false,
        tip: null, hint: null });
      expect(missingFoot(d)!.also!.label).toBe('Don\'t want it…');
    }
    // a Never download song and an own song: Don't want it is the main button, nothing second
    expect(missingFoot(await detail(ids.never))).toMatchObject({ action: 'dont_want', also: null });
    expect(missingFoot(await detail(ids.own))).toMatchObject({ action: 'dont_want', also: null });
  });
  it('each button has its own state and tip: a song Download again can\'t take can still be let go, and the other way round', async () => {
    const { ids, detail } = await scene();
    // Download again was asked already: it can't run again, but the song can still be let go
    const asked = missingFoot(await detail(ids.asked))!;
    expect(asked).toMatchObject({ action: 'download_again', disabled: true });
    expect(asked.tip).not.toBeNull();
    expect(asked.also).toMatchObject({ action: 'dont_want', disabled: false, tip: null });
    // found in two places: both are held back, and the note above says why, so neither button repeats it
    expect(missingFoot(await detail(ids.twice))).toMatchObject({ disabled: true, tip: null, also: { disabled: true, tip: null, hint: null } });
    const d = await detail(ids.plain);
    const m = d.missing!;
    const foot = missingFoot({ missing: { ...m, why_not: null, also: { ...m.also!, why_not: 'check_open', foot_note: 'ALSO!' } } })!;
    expect(foot).toMatchObject({ disabled: false, tip: null });
    expect(foot.also).toEqual({ action: 'dont_want', label: m.also!.label, variant: m.also!.tone, disabled: true, tip: 'ALSO!', hint: 'ALSO!' });
  });
  it('an own song: Don\'t want it… in the danger variant', async () => {
    const { ids, detail } = await scene();
    expect(missingFoot(await detail(ids.own))).toMatchObject({ action: 'dont_want', label: 'Don\'t want it…', variant: 'danger',
      disabled: false });
  });
  it('a song the action can not run for: disabled, the engine reason as tip and hint', async () => {
    const { ids, detail } = await scene();
    expect(missingFoot(await detail(ids.ownCheck))).toMatchObject({ action: 'dont_want', disabled: true, tip: REASON_WORDS.check_open,
      hint: REASON_WORDS.check_open });
  });
  it('a state is said once: a song found in several places has its words in the note, the foot keeps neither tip nor hint', async () => {
    const { ids, detail } = await scene();
    const twice = await detail(ids.twice);
    expect(missingFoot(twice)).toMatchObject({ action: 'download_again', disabled: true, tip: null, hint: null });
    expect(missingNote(twice)!.title).toMatch(/^Found in 2 places/);
  });
  it('the foot takes the engine\'s label, tone and foot_note as they come (the window decides none of them)', async () => {
    const { ids, detail } = await scene();
    const d = await detail(ids.own);
    const m = d.missing!;
    expect(missingFoot({ missing: { ...m, label: 'L!', tone: 'filled', why_not: 'check_open', foot_note: 'N!' } }))
      .toMatchObject({ action: m.action, label: 'L!', variant: 'filled', disabled: true, tip: 'N!', hint: 'N!' });
    expect(missingFoot({ missing: { ...m, label: 'L!', tone: 'danger', why_not: 'found_twice', words: 'said above', foot_note: null } }))
      .toMatchObject({ action: m.action, label: 'L!', variant: 'danger', disabled: true, tip: null, hint: null });
  });
  it('the note is the engine\'s line and hint, nothing built here; none for a song that is not missing', async () => {
    const { ids, detail } = await scene();
    const d = await detail(ids.parked);
    expect(missingNote(d)).toEqual({ title: d.missing!.line, text: d.missing!.hint });
    expect(missingNote(d)!.text).toContain('nothing is downloaded');
    // the Library's note carries the library hint (its foot only goes to To-do)
    expect(missingNote(d, 'library')).toEqual({ title: d.missing!.line, text: d.missing!.hint_library });
    expect(missingNote({ missing: null })).toBeNull();
    expect(missingFoot({ missing: null })).toBeNull();
  });
});

describe('several songs: the rows, the counts and the buttons', () => {
  it('a row says what happens (`will`) or, dimmed, why not (the engine\'s words)', async () => {
    const { ids, by } = await scene();
    expect(missingRowWords(by(ids.plain))).toEqual({ text: 'Downloads again at your next sync', dim: false });
    expect(missingRowWords(by(ids.parked))).toEqual({ text: 'Gets the better version already waiting for it at your next sync; nothing is downloaded', dim: false });
    expect(missingRowWords(by(ids.own))).toEqual({ text: 'Forgotten from your library', dim: false });
    expect(missingRowWords(by(ids.twice))).toEqual({ text: REASON_WORDS.found_twice, dim: true });
    expect(missingRowWords({ missing: undefined })).toEqual({ text: '', dim: true });
  });
  // the previews as the flow reads them: the engine's `missing_files_preview` once per action over the selection
  const previews = async (f: any, ids: string[]) => ({
    download_again: ((await f.missing_files_preview(ids, 'download_again')) as MissingPreview),
    dont_want: ((await f.missing_files_preview(ids, 'dont_want')) as MissingPreview) });
  it('the buttons are the engine\'s words, the ids those it says will run; the songs that can\'t run are in neither', async () => {
    const { f, ids } = await scene();
    const b = missingButtons(await previews(f, [ids.plain, ids.parked, ids.twice, ids.own, ids.ownCheck]));
    expect(b.download).toMatchObject({ label: 'Download again · 2', ids: [ids.plain, ids.parked], confirm: null });
    expect(b.dontWant).toMatchObject({ label: 'Don\'t want it · 3…', ids: [ids.plain, ids.parked, ids.own] });
    expect(b.dontWant!.confirm).toMatchObject({ title: 'Don\'t want these 3 songs?', confirm_label: 'Don\'t want it', tone: 'danger' });
    expect(b.none).toBeNull();
  });
  it('playlist songs get both buttons, own songs only Don\'t want it; none can run: the engine\'s line', async () => {
    const { f, ids } = await scene();
    const both = missingButtons(await previews(f, [ids.plain, ids.parked]));
    expect([both.download?.ids, both.dontWant?.ids]).toEqual([[ids.plain, ids.parked], [ids.plain, ids.parked]]);
    const own = missingButtons(await previews(f, [ids.own, ids.ownParked]));
    expect(own.download).toBeNull();
    expect(own.dontWant!.confirm!.title).toBe('Don\'t want these 2 songs?');
    const none = missingButtons(await previews(f, [ids.twice, ids.ownCheck]));
    expect(none).toMatchObject({ download: null, dontWant: null, none: 'Nothing to do: 2 songs are skipped.' });
    expect(missingButtons(null)).toEqual({ download: null, dontWant: null, none: null });
  });
  it('the line for "nothing can run" is the one of the action the selected songs have', async () => {
    const { f, ids, by } = await scene();
    const p = await previews(f, [ids.ownCheck, ids.own].slice(0, 1).concat(ids.ownCheck));
    const two = { download_again: p.download_again, dont_want: p.dont_want };
    expect(p.dont_want.words).not.toBe(p.download_again.words);
    const acts = (...i: string[]) => i.map((x) => by(x).missing!.action);
    expect(missingButtons(two, acts(ids.ownCheck)).none).toBe(p.dont_want.words);
    expect(missingButtons(two, acts(ids.twice)).none).toBe(p.download_again.words);
    expect(missingButtons(two, acts(ids.twice, ids.ownCheck)).none).toBe(p.download_again.words);
    expect(missingButtons(two, []).none).toBe(p.download_again.words);
  });
  it('the answer is current only for the songs selected now; a stale one is dropped so no button acts on other songs', async () => {
    const { f, ids } = await scene();
    const p = { ids: [ids.plain, ids.parked], ...(await previews(f, [ids.plain, ids.parked])), phase: 'ready' as const, message: '' };
    expect(currentPreviews(p, [ids.plain, ids.parked])).toBe(p);
    expect(currentPreviews(p, [ids.plain])).toBeNull();
    expect(currentPreviews(p, [ids.parked, ids.plain])).toBeNull();
    expect(currentPreviews(null, [ids.plain])).toBeNull();
  });
});

describe('what the job said', () => {
  const result = (over: Partial<MissingResult> = {}): MissingResult => ({ action: 'dont_want', done: ['a'], skipped: ['b'], words: 'Forgot 1 song; 1 is skipped.',
    results: [{ track_id: 'a', action: 'dont_want', state: 'done', reason: null, words: 'Forgotten from your library' },
      { track_id: 'b', action: 'dont_want', state: 'skipped', reason: 'check_open', words: REASON_WORDS.check_open }], recovered: [], ...over });
  it('the words, the count and the skipped with their reason words', () => {
    expect(missingEnd(result(), (id) => `N ${id}`)).toEqual({ action: 'dont_want', words: 'Forgot 1 song; 1 is skipped.', done: 1,
      skipped: [{ track_id: 'b', name: 'N b', text: REASON_WORDS.check_open }] });
  });
  it('a skipped song with no words shows an empty line, a missing result is null', () => {
    const r = result();
    r.results[1].words = null;
    expect(missingEnd(r, (id) => id)!.skipped[0].text).toBe('');
    expect(missingEnd(null, (id) => id)).toBeNull();
    expect(missingEnd(undefined, (id) => id)).toBeNull();
  });
});
