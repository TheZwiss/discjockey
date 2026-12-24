// Issue 39 V4.6: the fake's hide and never_download answer as the engine does (discjockey/hub/api.py, words.py): a list of
// songs, one row each, an already-so song `done`, every song skipped `changed` with the words of words.py.
import { describe, expect, it } from 'vitest';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { createFakeBridge } from './bridge';
import type { HubEvent } from '../events';
import type { Fail, SwitchResult } from '../types';
import { CHANGED } from './problemWords';
import { NEVER_KEPT_DONE, NONE_IN_LIBRARY, NONE_IN_PLAN, NOT_IN_PLAN, SWITCH_ALREADY, SWITCH_DONE, SWITCH_GONE,
  switchResult } from './switches';

const words = readFileSync(fileURLToPath(new URL('../../../../../discjockey/words.py', import.meta.url)), 'utf8');
const missing = readFileSync(fileURLToPath(new URL('../../../../../discjockey/missing.py', import.meta.url)), 'utf8');
const ops = readFileSync(fileURLToPath(new URL('../../../../../discjockey/ops.py', import.meta.url)), 'utf8');
const strings = (src: string) => [...src.matchAll(/"((?:[^"\\]|\\.)*)"/g)].map((m) => m[1].replace(/\\(.)/g, '$1'));
/** The string literals of a top-level constant of `src`, joined (a dict's values in order, an implicit concatenation too) */
function constant(src: string, name: string): string[] {
  const m = new RegExp(`^${name} = ([\\s\\S]*?)(?=\\n\\S)`, 'm').exec(src);
  if (!m) throw new Error(`${name} is not there`);
  return strings(m[1]);
}
const one = (src: string, name: string) => constant(src, name).join('');
const until = async (evs: HubEvent[], test: (e: HubEvent) => boolean) => {
  for (let i = 0; i < 400 && !evs.some(test); i++) await new Promise((r) => setTimeout(r, 5));
};
const finish = async (open: () => Promise<{ ok: true; job_id: string } | Fail>, evs: HubEvent[]) => {
  const start = await open();
  if (!start.ok) throw new Error(start.message);
  await until(evs, (e) => e.type === 'JobFinished' && e.job_id === start.job_id);
  const e = evs.find((x) => x.type === 'JobFinished' && x.job_id === start.job_id);
  if (!e || e.type !== 'JobFinished') throw new Error('not finished');
  return e;
};

describe('the switches\' words are the engine\'s', () => {
  it('the done, already-so and skipped words are those of words.py', () => {
    expect(Object.values(SWITCH_DONE)).toEqual(constant(words, 'SWITCH_DONE').filter((_, i) => i % 2 === 1));
    expect(Object.values(SWITCH_ALREADY)).toEqual(constant(words, 'SWITCH_ALREADY').filter((_, i) => i % 2 === 1));
    expect(SWITCH_GONE).toBe(one(words, 'SWITCH_GONE'));
    expect(NONE_IN_LIBRARY).toBe(one(words, 'NONE_IN_LIBRARY'));
    expect(NOT_IN_PLAN).toBe(one(words, 'NOT_IN_PLAN'));
    expect(NONE_IN_PLAN).toBe(one(words, 'NONE_IN_PLAN'));
    expect(NEVER_KEPT_DONE).toBe(one(words, 'NEVER_KEPT_DONE'));
    expect(CHANGED).toBe(one(ops, 'CHANGED').replace('{TRACK_CHANGED}', one(ops, 'TRACK_CHANGED')));
  });
  it('the one line counts the done songs, then the skipped ones', () => {
    const row = (id: string, state: 'done' | 'skipped') => ({ track_id: id, artist: null, title: null, state, words: '' });
    expect(switchResult('hide', [row('a', 'done'), row('b', 'done')]).words).toBe('2 songs are hidden from the to-do list.');
    const back = (word: string) => one(missing, 'NEVER_BACK').replace('{one}', word);
    expect(switchResult('never', [row('a', 'done'), row('b', 'skipped')]).words)
      .toBe(`1 song is left out of every sync: ${back('it')} 1 song is skipped.`);
    expect(switchResult('never', [row('a', 'done'), row('b', 'done')]).words)
      .toBe(`2 songs are left out of every sync: ${back('one')}`);
    const there = new Set(['a', 'b']);
    const kept = (ids: string[]) => switchResult('never', ids.map((id) => row(id, 'done')), there).words;
    expect(kept(['a']) + kept(['a', 'b']).replace(/^2 /, '{n} '))
      .toBe(one(words, 'NEVER_KEPT_COUNT').replaceAll('{ALLOW_DOWNLOADS}', one(words, 'ALLOW_DOWNLOADS')));
    expect(kept(['a', 'c'])).toBe(`1 song is left out of every sync: ${back('it')} ${kept(['a'])}`);
    expect(switchResult('download', [row('a', 'skipped')]).words).toBe('1 song is skipped.');
    expect(switchResult('unhide', [row('a', 'skipped')]).results[0].reason).toBe('changed');
  });
});

describe('the fake switches', () => {
  it('hide takes several songs: a song that is gone is skipped, one already as asked is done', async () => {
    const evs: HubEvent[] = [];
    const f = createFakeBridge('normal', { speed: 100, emit: (e) => evs.push(e) });
    const e = await finish(() => f.hide(['t1', 'nope'], true), evs);
    const r = e.result as SwitchResult;
    expect(e.ok).toBe(true);
    expect(r.results.map((x) => [x.track_id, x.state, x.reason])).toEqual([['t1', 'done', null], ['nope', 'skipped', 'changed']]);
    expect(r.words).toBe('1 song is hidden from the to-do list. 1 song is skipped.');
    const again = await finish(() => f.hide(['t1'], true), evs);
    expect((again.result as SwitchResult).results[0].words).toBe(SWITCH_ALREADY.hide);
  });
  it('no song of these in the library ends the job changed, as HubApi.hide does (the prejob is the command line\'s)', async () => {
    const evs: HubEvent[] = [];
    const f = createFakeBridge('normal', { speed: 100, emit: (e) => evs.push(e) });
    const several = await finish(() => f.hide(['nope', 'gone'], true), evs);
    expect(several).toMatchObject({ ok: false, problem: 'changed', message: NONE_IN_LIBRARY });
    expect((several.result as SwitchResult).skipped).toEqual(['nope', 'gone']);
    const lone = await finish(() => f.hide(['nope'], true), evs);
    expect(lone).toMatchObject({ ok: false, problem: 'changed', message: CHANGED, result: null });
    expect(await f.hide([], true)).toMatchObject({ ok: false, kind: 'refused' });
  });
  it('never_download: a song the plan lacks is skipped, none in the plan is changed before a job, taking it back needs no row', async () => {
    const evs: HubEvent[] = [];
    const f = createFakeBridge('normal', { speed: 100, emit: (e) => evs.push(e) });
    const p = await f.sync_preview();
    if (!p.ok) throw new Error();
    const planned = p.groups.flatMap((g) => g.actions)[0].track_id;
    expect(await f.never_download(['zz'], true)).toMatchObject({ ok: false, kind: 'changed', message: NOT_IN_PLAN });
    expect(await f.never_download(['zz', 'yy'], true)).toMatchObject({ ok: false, kind: 'changed', message: NONE_IN_PLAN });
    const e = await finish(() => f.never_download([planned, 'zz'], true), evs);
    const r = e.result as SwitchResult;
    expect(r.results.map((x) => x.state)).toEqual(['done', 'skipped']);
    expect(r.results[1].words).toBe(NOT_IN_PLAN);
    expect(r.results[0].artist).toBeTruthy();
    const back = await finish(() => f.never_download([planned, 'zz'], false), evs);
    expect((back.result as SwitchResult).switch).toBe('download');
    expect((back.result as SwitchResult).results.map((x) => x.state)).toEqual(['done', 'done']);
  });
  it('never_download takes a playlist song that has its file, row or no row, and words each song by its own case', async () => {
    const evs: HubEvent[] = [];
    let own = '', away = '';
    const f = createFakeBridge('normal', { speed: 100, emit: (e) => evs.push(e), prepare: (s) => {
      const lossless = s.tracks.filter((t) => t.status === 'lossless' && t.in_playlists && !t.missing && !t.upgrade);
      own = lossless[0].track_id;
      away = lossless[1].track_id;
      lossless[0].in_playlists = false;                                    // a file of the user's own: no playlist
      lossless[1].missing = { since: '2026-12-01T09:00:00' } as never;     // waits as missing, with no download planned
    } });
    const p = await f.sync_preview();
    if (!p.ok) throw new Error();
    const rows = new Set([...p.groups.flatMap((g) => g.actions), ...p.never].map((a) => a.track_id));
    const has = f._ctx.s.tracks.find((t) => t.status === 'lossless' && t.in_playlists && !t.missing && !rows.has(t.track_id))!;
    for (const id of [own, away]) expect(await f.never_download([id], true)).toMatchObject({ ok: false, message: NOT_IN_PLAN });
    const planned = p.groups.flatMap((g) => g.actions).find((a) => a.kind === 'acquire')!.track_id;
    const e = await finish(() => f.never_download([planned, has.track_id, own], true), evs);
    const r = e.result as SwitchResult;
    expect(r.results.map((x) => x.words)).toEqual([SWITCH_DONE.never, NEVER_KEPT_DONE, NOT_IN_PLAN]);
    expect(r.results[2].artist).toBeTruthy();                              // a skipped song the library knows is named
    expect(r.words).toBe([switchResult('never', [r.results[0]]).words,
      switchResult('never', [r.results[1]], new Set([has.track_id])).words, '1 song is skipped.'].join(' '));
  });
});
