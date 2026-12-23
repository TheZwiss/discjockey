// Fake mode only: a batch job's result and how it ended, as discjockey/words.py (batch_done_words, batch_note,
// batch_line and the lists' titles) and views.batch_end say it: the window's own endWords, endNote and madeWords,
// moved here with the engine's rules.
import { count } from '../../format';
import type { AiffBatchResult, BatchEnd, ItemResult } from '../types';
import { BATCH_ACTIONS } from './checks';

/** How a job failed: its problem's kind and message. */
export type Ended = { kind: string; message: string };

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

/** `views.batch_end`: `problem` is null for a batch that went through */
export function batchEnd(result: { done: number; results: Pick<ItemResult, 'action' | 'state'>[] },
  problem: Ended | null): BatchEnd {
  const counted = result.results.length > 0
    && (!problem || (result.done > 0 && problem.kind !== 'stopped' && problem.kind !== 'rekordbox_open'));
  const words = counted ? batchDoneWords(result.results) : null;
  return { done_text: words?.text ?? null, unit_text: words?.unit ?? null, note_text: problem?.message ?? null,
    note_tone: problem ? (problem.kind === 'stopped' ? 'info' : 'warn') : null };
}

/** A batch job's result (`AiffBatchResult`): `left` are the songs a plan left out, listed as skipped. With no `items`
 *  and no `left` it is the empty one of a job that failed before its batch began. */
export function batchBody(id: number | null, state: AiffBatchResult['state'], stop_reason: AiffBatchResult['stop_reason'],
  items: ItemResult[], left: ItemResult[] = [], problem: Ended | null = null): AiffBatchResult {
  const results = [...items, ...left];
  const n = (s: ItemResult['state']) => results.filter((r) => r.state === s).length;
  const body = { batch: id, state, stop_reason, total: results.length, done: n('done'), skipped: n('skipped'),
    failed: n('failed'), results, backup: id ? '20261108T120000Z' : null, recovered: [] };
  return { ...body, end: batchEnd(body, problem) };
}
