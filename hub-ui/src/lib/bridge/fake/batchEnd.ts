// Fake mode only: a batch job's result and how it ended, as discjockey/words.py (batch_done_words, batch_note,
// batch_line and the lists' titles), views.batch_end and views.batch_end_lists say it: the window's own endWords,
// endNote, madeWords, endRows and endGroups, moved here with the engine's rules.
import { count } from '../../format';
import type { AiffBatchResult, BatchEnd, BatchEndList, BatchEndRow, ItemResult } from '../types';
import { BATCH_ACTIONS } from './checks';

/** How a job failed: its problem's kind and message. */
export type Ended = { kind: string; message: string };
/** What a row of an end's list says of its song. */
export type EndSong = Pick<BatchEndRow, 'name' | 'folder' | 'cover_url'>;

/** `words.batch_done_words`: what became of the songs a batch did, said behind their number; `results` are not empty */
export function batchDoneWords(results: Pick<ItemResult, 'action' | 'state'>[]): { unit: string; text: string } {
  const done = results.filter((r) => r.state === 'done').map((r) => r.action);
  const kinds = [...new Set(done.length ? done : results.map((r) => r.action))];
  const units = [...new Set(kinds.map((k) => BATCH_ACTIONS[k].unit ?? 'track'))];
  const unit = `${units.length === 1 ? units[0] : 'track'}${done.length === 1 ? '' : 's'}`;
  const after = (kind: string, n: number) => BATCH_ACTIONS[kind].after?.[n === 1 ? 0 : 1] ?? BATCH_ACTIONS[kind].done;
  if (kinds.length > 1) {
    const each = Object.keys(BATCH_ACTIONS).flatMap((kind) => {
      const n = done.filter((a) => a === kind).length;
      return n ? [`${count(n)} ${after(kind, n)}`] : [];
    });
    return { unit, text: each.join(', ') || 'done' };
  }
  return { unit, text: (done.length && BATCH_ACTIONS[kinds[0]].alone) || after(kinds[0], done.length) };
}

type Row = Pick<ItemResult, 'action' | 'state'>;
const ofFiles = (results: Row[]): boolean => results.every((r) => BATCH_ACTIONS[r.action].unit === 'file');

/** `words.not_done_title`: over the songs a batch skipped or failed; null with none */
function notDoneTitle(results: Row[]): string | null {
  const n = results.filter((r) => r.state === 'skipped' || r.state === 'failed').length;
  if (!n) return null;
  if (ofFiles(results)) return `${count(n)} left as ${n === 1 ? 'it is' : 'they are'}`;
  const kinds = [...new Set(results.map((r) => r.action))];
  const said = BATCH_ACTIONS[kinds.length === 1 ? kinds[0] : 'same_track'];
  return `${count(n)} not ${said.skipped ?? said.done}`;
}

/** `words.left_title`: over the songs a batch did not reach; null with none */
function leftTitle(results: Row[]): string | null {
  const n = results.filter((r) => r.state === 'planned').length;
  return n ? `${count(n)} ${ofFiles(results) ? 'still to do' : 'left'}` : null;
}

/** `words.batch_line`: the Terminal's one line over a finished batch; null for a batch without rows */
export function batchLine({ results }: { results: Row[] }): string | null {
  const done = results.filter((r) => r.state === 'done');
  const said: string[] = [];
  if (done.length) {
    const { unit, text } = batchDoneWords(results);
    const colon = new Set(done.map((r) => r.action)).size > 1 ? ':' : '';
    said.push(`${count(done.length)} ${unit}${colon} ${text}`);
  }
  for (const title of [notDoneTitle(results), leftTitle(results)]) if (title) said.push(title);
  return said.map((part) => `${part}.`).join(' ') || null;
}

/** `views.batch_end_lists`: `songs` by key; a song that isn't there is named by its key */
export function batchEndLists(results: Pick<ItemResult, 'track' | 'action' | 'state' | 'message'>[],
  songs: Record<string, EndSong>): BatchEndList[] {
  const row = (r: Pick<ItemResult, 'track'>, tone: BatchEndRow['tone'], text: string | null): BatchEndRow =>
    ({ track_id: r.track, ...(songs[r.track] ?? { name: r.track, folder: '', cover_url: null }), tone, text });
  const notDone = results.filter((r) => r.state === 'skipped' || r.state === 'failed')
    .map((r) => row(r, r.state === 'skipped' ? 'warn' : 'problem', r.message));
  const left = results.filter((r) => r.state === 'planned').map((r) => row(r, null, null));
  const lists: [string | null, BatchEndRow[]][] = [[notDoneTitle(results), notDone], [leftTitle(results), left]];
  return lists.flatMap(([title_text, rows]) => (title_text ? [{ title_text, rows }] : []));
}

/** `views.batch_end`, the number and the note (the lists are `batchEndLists`'): `problem` is null for a batch that went
 *  through */
export function batchEnd(result: { done: number; results: Pick<ItemResult, 'action' | 'state'>[] },
  problem: Ended | null): Omit<BatchEnd, 'lists'> {
  const counted = result.results.length > 0
    && (!problem || (result.done > 0 && problem.kind !== 'stopped' && problem.kind !== 'rekordbox_open'));
  const words = counted ? batchDoneWords(result.results) : null;
  return { done_text: words?.text ?? null, unit_text: words?.unit ?? null, note_text: problem?.message ?? null,
    note_tone: problem ? (problem.kind === 'stopped' ? 'info' : 'warn') : null };
}

/** A batch job's result (`AiffBatchResult`): `songOf` is what the records say of a song now, `left` are the songs a
 *  plan left out, listed as skipped. With no `items` and no `left` it is the empty one of a job that failed before its
 *  batch began. */
export function batchBody(songOf: (track_id: string) => EndSong | undefined, id: number | null,
  state: AiffBatchResult['state'], stop_reason: AiffBatchResult['stop_reason'], items: ItemResult[],
  left: ItemResult[] = [], problem: Ended | null = null): AiffBatchResult {
  const results = [...items, ...left];
  const n = (s: ItemResult['state']) => results.filter((r) => r.state === s).length;
  const body = { batch: id, state, stop_reason, total: results.length, done: n('done'), skipped: n('skipped'),
    failed: n('failed'), results, backup: id ? '20261108T120000Z' : null, recovered: [] };
  const songs = Object.fromEntries(results.flatMap((r) => {
    const song = songOf(r.track);
    return song ? [[r.track, song]] : [];
  }));
  return { ...body, end: { ...batchEnd(body, problem), lists: batchEndLists(results, songs) } };
}
