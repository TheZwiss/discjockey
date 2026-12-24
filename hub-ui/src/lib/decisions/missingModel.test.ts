// The Missing files words (issue 43, plan §5.4 and §7.4) against the fake bridge's scenario `missing_files`, which answers
// as the engine does: the window shows the engine's words. The buttons and a job's end are rendered in
// missingSelection.test.ts and details.test.ts.
import { describe, expect, it } from 'vitest';
import type { Todo, TodoItem, TrackDetail } from '../bridge/types';
import { createFakeBridge } from '../bridge/fake/bridge';
import { missingSet, REASON_WORDS } from '../bridge/fake/missingFiles';
import { missingNote, missingRowWords, missingSelectedTitle } from './missingModel';

async function scene() {
  const f = createFakeBridge('missing_files');
  const ids = missingSet((f as any)._ctx.s)!;
  const t = (await f.todo('all', true)) as Todo & { ok: true };
  const items = t.groups.find((g) => g.key === 'missing_file')!.items;
  const by = (id: string): TodoItem => items.find((i) => i.track_id === id)!;
  const detail = async (id: string) => ((await f.track(id)) as { ok: true; track: TrackDetail }).track;
  return { ids, by, detail };
}

describe('the labels (§5.4)', () => {
  it('the selection\'s head (the buttons\' words and the confirm are the engine\'s)', () => {
    expect(missingSelectedTitle(2)).toBe('2 songs selected');
  });
});

describe('one song: the note', () => {
  it('a song found in several places has its words in the note', async () => {
    const { ids, detail } = await scene();
    expect(missingNote(await detail(ids.twice))!.title).toMatch(/^Found in 2 places/);
  });
  it('the note is the engine\'s line and hint, nothing built here; none for a song that is not missing', async () => {
    const { ids, detail } = await scene();
    const d = await detail(ids.parked);
    expect(missingNote(d)).toEqual({ title: d.missing!.line, text: d.missing!.hint });
    expect(missingNote(d)!.text).toContain('nothing is downloaded');
    // the Library's note carries the library hint (its foot only goes to To-do)
    expect(missingNote(d, 'library')).toEqual({ title: d.missing!.line, text: d.missing!.hint_library });
    expect(missingNote({ missing: null })).toBeNull();
  });
});

describe('several songs: the rows', () => {
  it('a row says what happens (`will`) or, dimmed, why not (the engine\'s words)', async () => {
    const { ids, by } = await scene();
    expect(missingRowWords(by(ids.plain))).toEqual({ text: 'Downloads again at your next sync', dim: false });
    expect(missingRowWords(by(ids.parked))).toEqual({ text: 'Gets the better version already waiting for it at your next sync; nothing is downloaded', dim: false });
    expect(missingRowWords(by(ids.own))).toEqual({ text: 'Forgotten from your library', dim: false });
    expect(missingRowWords(by(ids.twice))).toEqual({ text: REASON_WORDS.found_twice, dim: true });
    const own = by(ids.own);   // a reason on the main button is the text; whether the row is dimmed is the engine's `dim`
    expect(missingRowWords({ missing: { ...own.missing!, why_not: 'away', words: 'SENT.', dim: false } }))
      .toEqual({ text: 'SENT.', dim: false });
    expect(missingRowWords({ missing: undefined })).toEqual({ text: '', dim: true });
  });
});
