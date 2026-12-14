// Every entry of every shots.json declares what the bridge did for it (issue 39 phase 5, group H2): `reads`, the bridge
// reads the shot made (written by scripts/shots-reads.mjs, checked against the fake's recording by rules.mjs), or
// `view`, a ViewReason, by hand, for a shot that read nothing. This file is part of `npm run check`: a new shot without
// a declaration fails there, not first at `verify`.
import { describe, expect, it } from 'vitest';
import { CONTRACT_METHODS, WINDOW_ONLY_METHODS, WRITE_METHODS } from '../../src/lib/bridge/contract.ts';
import { VIEW_REASONS } from '../../src/lib/view.ts';
import { loadShots, pageNames } from '../shot-lib.mjs';
import { declarationProblems } from './reads.mjs';

const notReads = new Set([...WRITE_METHODS, ...WINDOW_ONLY_METHODS]);
const lists = { reads: CONTRACT_METHODS.filter((m) => !notReads.has(m)), reasons: VIEW_REASONS };

describe('the declarations of the shots', () => {
  it('every entry of every page declares valid reads or a view reason', () => {
    const found = [];
    for (const page of pageNames()) {
      const shots = loadShots([page]);
      expect(shots.length, `${page} has a shots.json with entries`).toBeGreaterThan(0);
      for (const s of shots) for (const p of declarationProblems(s, lists)) found.push(`${page}/${s.name}: ${p}`);
    }
    expect(found).toEqual([]);
  });

  it('the allowed reads are the contract without its writes and window-only methods', () => {
    expect(lists.reads).toContain('sidebar');
    for (const m of ['refresh', 'quit', 'pick_folder', 'retry_music_folder']) expect(lists.reads).not.toContain(m);
  });

  const problems = (entry) => declarationProblems(entry, lists);

  it('names each failure on inline entries; a good reads and a good view entry have none', () => {
    expect(problems({ name: 'x', reads: ['job_status', 'sidebar'] })).toEqual([]);
    expect(problems({ name: 'x', view: 'layout' })).toEqual([]);
    expect(problems({ name: 'x' })).toEqual(['declares neither reads nor view']);
    expect(problems({ name: 'x', reads: ['sidebar'], view: 'layout' })).toEqual(['declares both reads and view']);
    expect(problems({ name: 'x', reads: [] })).toEqual(['reads is not a non-empty array of strings']);
    expect(problems({ name: 'x', reads: ['no_such_method', 'sidebar'] })).toEqual(['no_such_method is no read method']);
    expect(problems({ name: 'x', reads: ['rescan_library', 'sidebar'] })).toEqual(['rescan_library is no read method']);
    expect(problems({ name: 'x', reads: ['pick_folder', 'sidebar'] })).toEqual(['pick_folder is no read method']);
    expect(problems({ name: 'x', reads: ['sidebar', 'job_status'] })).toEqual(['reads are not sorted']);
    expect(problems({ name: 'x', reads: ['sidebar', 'sidebar'] })).toEqual(['sidebar is listed twice']);
    expect(problems({ name: 'x', view: 'nowhere' })).toEqual(['view "nowhere" is no view reason']);
  });
});
