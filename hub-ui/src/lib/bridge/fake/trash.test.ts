// Issue 51 G1b-2: the fake's Move to Trash answers as the engine does (discjockey/trash.py, hub/views.py `removal_of`):
// the words, the dry run's question, the job's result and the Library rows' `removal`.
import { describe, expect, it } from 'vitest';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { createFakeBridge } from './bridge';
import { missingSet } from './missingFiles';
import { FORGETS_MANY, FORGETS_ONE, PUT_BACK, REASON_WORDS, REMOVAL_LABELS, WILL, summary, trashTwelve, whyNot } from './trash';
import type { HubEvent } from '../events';
import type { Fail, Library, LibraryRow, TrashPreview, TrashResult } from '../types';

const read = (file: string) => readFileSync(fileURLToPath(new URL(`../../../../../discjockey/${file}`, import.meta.url)), 'utf8');
const py = read('trash.py');
const views = read('hub/views.py');

const val = <T>(r: T | Fail): T => { if ((r as Fail).ok === false) throw new Error(`refused: ${(r as Fail).message}`); return r as T; };
const strings = (src: string) => [...src.matchAll(/"((?:[^"\\]|\\.)*)"/g)].map((m) => m[1].replace(/\\(.)/g, '$1'));
/** The string literals of a top-level constant of trash.py, joined. */
function constant(name: string): string {
  const m = new RegExp(`^${name} = ([\\s\\S]*?)(?=\\n\\S)`, 'm').exec(py);
  if (!m) throw new Error(`${name} is not in trash.py`);
  return strings(m[1]).join('');
}
/** The `"key": "value"` pairs of a dict constant of trash.py (a value that is not a plain string literal is left out). */
function table(name: string): Record<string, string> {
  const m = new RegExp(`^${name} = \\{([\\s\\S]*?)\\n\\}`, 'm').exec(py);
  if (!m) throw new Error(`${name} is not in trash.py`);
  return Object.fromEntries([...m[1].matchAll(/"(\w+)": \(?\s*"((?:[^"\\]|\\.)*)"\s*\)?[,}]/g)].map((x) => [x[1], x[2]]));
}

async function setup() {
  const evs: HubEvent[] = [];
  const f = createFakeBridge('missing_files', { speed: 100, emit: (e: HubEvent) => evs.push(e) });
  const s = (f as any)._ctx.s;
  const set = missingSet(s)!;
  const finished = async (id: string) => {
    for (let i = 0; i < 400; i++) {
      const e = evs.find((x) => x.type === 'JobFinished' && x.job_id === id);
      if (e) return e as Extract<HubEvent, { type: 'JobFinished' }>;
      await new Promise((r) => setTimeout(r, 5));
    }
    throw new Error('the job did not finish');
  };
  const preview = async (ids: string[]) => val(await f.move_to_trash_preview(ids)) as TrashPreview;
  const run = async (ids: string[]) => finished(((await f.move_to_trash(ids)) as { job_id: string }).job_id);
  const here = s.tracks.find((t: any) => !t.missing && !t.away && !t.own && t.in_playlists && t.status === 'lossless' && !t.rekordbox_check && !t.upgrade && !t.hidden
    && ![...Object.values(set)].includes(t.track_id));
  return { f, s, set, preview, run, here: here.track_id as string };
}

describe('the fake speaks the engine\'s words (trash.py)', () => {
  it('the reasons, the will words and the menu labels', () => {
    const engine = table('REASONS');
    const missingPy = read('missing.py');
    // `check_open` and `no_song` say what Don't want it says: trash.py names missing.py's sentences, no second literal
    expect(py).toContain('"check_open": missing.REASONS["check_open"],');
    expect(missingPy).toContain(`"check_open": "${REASON_WORDS.check_open}"`);
    expect(py).toContain('"no_song": missing.NO_SONG,');
    expect(missingPy).toContain(`NO_SONG = "${REASON_WORDS.no_song}"`);
    for (const [reason, text] of Object.entries(REASON_WORDS)) {
      if (reason !== 'check_open' && reason !== 'no_song') expect(engine[reason], reason).toBe(text);
    }
    expect(strings(/^WILL = \{(.*)\}/m.exec(py)![1])).toEqual([WILL.never, WILL.plain].flatMap((w, i) => [['never', 'plain'][i], w]));
    expect(py).toContain(`MENU_LABEL = "${REMOVAL_LABELS.trash}"`);
    expect(views).toContain(`"never": "${REMOVAL_LABELS.never}"`);
  });
  it('the question and the lines', () => {
    expect(FORGETS_ONE).toBe(constant('FORGETS_ONE'));
    expect(FORGETS_MANY).toBe(constant('FORGETS_MANY'));
    expect(PUT_BACK).toBe(constant('PUT_BACK'));
    expect(summary(0, 2)).toBe('Nothing to move: 2 files are skipped.');
    expect(summary(3, 1)).toBe('Moves 3 files to the Trash; 1 is skipped.');
    expect(summary(1, 0, true)).toBe('Moved 1 file to the Trash.');
    expect(py).toContain('"Move this file to the Trash?" if n == 1 else f"Move {n} files to the Trash?"');
    expect(py).toContain('"confirm_label": "Move to Trash", "tone": "danger"');
  });
});

describe('the dry run', () => {
  it('names the files that go and what rekordbox holds, and says why a song can not', async () => {
    const { preview, s, here, set } = await setup();
    const checked = s.tracks.find((t: any) => t.in_playlists && !t.missing && !t.away && t.track_id !== here && t.status === 'lossless');
    checked.rekordbox_check = { reason: 'renamed', since: '2026-12-01', oldName: 'x' };
    const p = await preview([here, set.plain, set.ownOffline, checked.track_id, 'nope']);
    expect(p.items.map((i) => [i.will, i.reason])).toEqual([[true, null], [false, 'not_here'], [false, 'away'], [false, 'check_open'], [false, 'no_song']]);
    expect(p.items[0].words).toBe(WILL.never);                       // a playlist song also goes on Never download
    expect(p.items[0].never).toBe(true);
    expect(p).toMatchObject({ n: 1, skipped: 4, words: 'Moves 1 file to the Trash; 4 are skipped.' });
    expect(p.confirm!.title).toBe('Move this file to the Trash?');
    expect(p.confirm!.body).toBe(`${FORGETS_ONE} It is in your playlists and is never downloaded again: to get it back, choose Download again for it under Never download on the Sync page. ${PUT_BACK}`);
    expect(p.confirm!.files).toEqual([{ name: p.items[0].file, place: p.items[0].place }]);
    expect(p.confirm!.note!.title).toBe('In your rekordbox collection');
    expect(p.rekordbox).toEqual({ state: 'ready', writing: false, holding: 1 });
  });
  it('asks nothing and reads no rekordbox when no file goes', async () => {
    const { preview, set } = await setup();
    const p = await preview([set.plain]);
    expect(p.confirm).toBeNull();
    expect(p.rekordbox).toEqual({ state: 'none', writing: false, holding: 0 });
  });
  it('says that rekordbox was not checked when it can not be read', async () => {
    const { preview, s, here } = await setup();
    s.rekordbox_state = 'unreadable';
    const p = await preview([here]);
    expect(p.confirm!.note!.title).toBe('rekordbox not checked');
    expect(p.items[0].in_rekordbox).toBeNull();
  });
  it('needs song keys', async () => {
    const { f } = await setup();
    expect((await f.move_to_trash_preview([])).ok).toBe(false);
  });
});

describe('the job', () => {
  it('forgets the songs whose file went and puts a playlist song on Never download', async () => {
    const { run, s, here, set } = await setup();
    const f = await run([here, set.plain]);
    expect(f.ok).toBe(true);
    const result = f.result as TrashResult;
    expect(result.done).toEqual([here]);
    expect(result.skipped).toEqual([set.plain]);
    expect(result.words).toBe('Moved 1 file to the Trash; 1 is skipped.');
    expect(result.results[0].trashed_to).toContain('.Trash');
    expect(result.results[1]).toMatchObject({ state: 'skipped', reason: 'not_here', trashed_to: null });
    expect(s.tracks.some((t: any) => t.track_id === here)).toBe(false);
    expect(s.never).toContain(here);
  });
  it('ends changed with the result kept when every song is skipped', async () => {
    const { run, set } = await setup();
    const f = await run([set.plain]);
    expect(f).toMatchObject({ ok: false, problem: 'changed' });
    expect((f.result as TrashResult).done).toEqual([]);
  });
});

describe('the Library rows\' removal (views.removal_of)', () => {
  it('is Move to Trash for a file that is here, Don\'t want it for one that waits as missing, nothing for an away drive', async () => {
    const { f, here, set } = await setup();
    const lib = val(await f.library('all', null, '', 'all', null)) as Library;
    const of = (id: string): LibraryRow['removal'] => lib.rows.find((r) => r.track_id === id)!.removal;
    expect(of(here)).toEqual({ action: 'trash', label: 'Move to Trash…' });
    expect(of(set.plain)).toEqual({ action: 'dont_want', label: "Don't want it…" });
    expect(of(set.own)).toEqual({ action: 'dont_want', label: "Don't want it…" });
    expect(of(set.ownOffline)).toBeNull();
    expect(of(set.ownCheck)).toEqual({ action: 'dont_want', label: "Don't want it…" });
  });
  it('is Never download for a playlist song without a file, unless its next try is not due', async () => {
    const { f, s } = await setup();
    const line = s.playlists.find((p: any) => p.enabled);
    const lib = val(await f.library('playlist', line.folder, '', 'all', null)) as Library;
    const waiting = lib.rows.filter((r) => r.file_state === 'no_file');
    for (const r of waiting) {
      expect(r.removal, r.track_id).toEqual(r.wait === 'not_found' && r.next_try !== 'next_sync' && (r.next_try ?? '') > s.now.toISOString().slice(0, 10)
        ? null : { action: 'never', label: 'Never download' });
    }
    expect(whyNot(undefined)).toBe('no_song');
  });
});

describe('the scenes for the Library menu and the Move to Trash question', () => {
  const val2 = <T>(r: T | Fail): T => val(r);
  it('trash_not_checked: the question\'s note is "rekordbox not checked"', async () => {
    const f = createFakeBridge('trash_not_checked');
    const s = (f as any)._ctx.s;
    const here = s.tracks.find((t: any) => whyNot(t) === null).track_id;
    const p = val2(await f.move_to_trash_preview([here])) as TrashPreview;
    expect(p.rekordbox).toMatchObject({ state: 'unreadable', holding: 0 });
    expect(p.confirm!.note).toMatchObject({ title: 'rekordbox not checked' });
  });
  it('trash_twelve: twelve files, playlist and own, all in rekordbox; the question lists all twelve', async () => {
    const f = createFakeBridge('trash_twelve');
    const ids = trashTwelve((f as any)._ctx.s)!;
    expect(ids).toHaveLength(12);
    const p = val2(await f.move_to_trash_preview(ids)) as TrashPreview;
    expect(p.n).toBe(12);
    expect(p.confirm!.title).toBe('Move 12 files to the Trash?');
    expect(p.confirm!.files).toHaveLength(12);
    expect(p.confirm!.note!.title).toBe('In your rekordbox collection');
    expect(p.items.some((i) => i.never)).toBe(true);
    expect(p.items.some((i) => !i.never)).toBe(true);
    expect(trashTwelve((createFakeBridge('missing_files') as any)._ctx.s)).toBeUndefined();
  });
  it('missing_files: the question names rekordbox holding the file (the default state)', async () => {
    const { preview, here } = await setup();
    expect((await preview([here])).confirm!.note).toMatchObject({ title: 'In your rekordbox collection' });
  });
  it('removal_not_found: a due Not found song offers Never download; the same song not due (every other scene) offers nothing', async () => {
    const rowOf = async (scenario: string) => {
      const f = createFakeBridge(scenario);
      const s = (f as any)._ctx.s;
      const lib = val2(await f.library('playlist', s.tracks.find((t: any) => t.track_id === 't3').folder, '', 'all', null)) as Library;
      return lib.rows.find((r) => r.track_id === 't3')!;
    };
    const due = await rowOf('removal_not_found');
    expect([due.wait, due.next_try]).toEqual(['not_found', 'next_sync']);
    expect(due.removal).toEqual({ action: 'never', label: 'Never download' });
    const later = await rowOf('missing_files');
    expect(later.wait).toBe('not_found');
    expect(later.removal).toBeNull();
  });
});
