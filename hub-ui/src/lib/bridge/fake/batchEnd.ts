// Fake mode only: a batch job's result and how it ended, as discjockey/words.py (batch_done_words, batch_note,
// batch_line, one_song_text and the lists' titles), views.batch_end, views.batch_end_lists and actions.batch_next say
// it: the window's own endWords, endNote, madeWords, endRows, endGroups, resumeLabel and canTryAgain, moved here with the engine's rules.
import { count } from '../../format';
import type { Action, AiffBatchResult, BatchEnd, BatchEndList, BatchEndRow, ItemResult } from '../types';
import { resumeButton } from './actions';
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

/** `words.aiff_left_title`: over the `n` files a plan or a batch leaves; null with none */
export const aiffLeftTitle = (n: number): string | null => (n ? `${count(n)} left as ${n === 1 ? 'it is' : 'they are'}` : null);

/** `words.not_done_title`: over the songs a batch skipped or failed; null with none */
function notDoneTitle(results: Row[]): string | null {
  const n = results.filter((r) => r.state === 'skipped' || r.state === 'failed').length;
  if (!n) return null;
  if (ofFiles(results)) return aiffLeftTitle(n);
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

/** The problem kinds whose outcome is a refusal or a Stop (`outcomes.KIND_OUTCOME`): sending the same request again
 *  would only repeat them */
const NO_SECOND_TRY = ['stopped', 'refused', 'changed', 'protected', 'not_set_up', 'no_library', 'setting_off', 'exists'];

/** `actions.batch_next`: Resume goes on with the songs not reached; Try again sends the request once more when nothing
 *  of it was done, what was in the way is outside it and there is nothing to resume */
export function batchNext(result: { batch: number | null; done: number; results: Pick<ItemResult, 'state'>[] },
  problem: Ended | null, again: Action | null): Pick<BatchEnd, 'resume' | 'again'> {
  const left = result.results.filter((r) => r.state === 'planned').length;
  const resume = result.batch !== null && left ? resumeButton(result.batch, left, true) : null;
  const repeats = !!resume || !problem || result.done > 0 || NO_SECOND_TRY.includes(problem.kind);
  return { resume, again: repeats ? null : again };
}

/** `words.one_song_text`: why the one song of a batch of one did not go; null when it went */
function oneSongText(row: Pick<ItemResult, 'state' | 'message'>, note: string | null): string | null {
  return row.state === 'done' || row.state === 'undone' ? null : row.message || note;
}

/** `views.batch_end`, the number, the note and a single song's reason (the buttons are `batchNext`'s, the lists
 *  `batchEndLists`'): `problem` is null for a batch that went through */
export function batchEnd(
  result: { total: number; done: number; results: Pick<ItemResult, 'action' | 'state' | 'message'>[] },
  problem: Ended | null): Omit<BatchEnd, 'resume' | 'again' | 'lists'> {
  const counted = result.results.length > 0
    && (!problem || (result.done > 0 && problem.kind !== 'stopped' && problem.kind !== 'rekordbox_open'));
  const words = counted ? batchDoneWords(result.results) : null;
  const note = problem?.message ?? null;
  return { done_text: words?.text ?? null, unit_text: words?.unit ?? null, note_text: note,
    note_tone: problem ? (problem.kind === 'stopped' ? 'info' : 'warn') : null,
    song_text: result.total === 1 ? oneSongText(result.results[0], note) : null };
}

/** A batch job's result (`AiffBatchResult`): `songOf` is what the records say of a song now, `again` the job's request
 *  (`againButton`), `left` are the songs a plan left out, listed as skipped. With no `items` and no `left` it is the
 *  empty one of a job that failed before its batch began. */
export function batchBody(songOf: (track_id: string) => EndSong | undefined, again: Action | null, id: number | null,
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
  return { ...body, end: { ...batchEnd(body, problem), ...batchNext(body, problem, again),
    lists: batchEndLists(results, songs) } };
}
