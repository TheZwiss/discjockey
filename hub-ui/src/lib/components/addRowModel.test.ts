import { describe, expect, it } from 'vitest';
import type { ChangePreview, PlaylistLine, Res } from '../bridge/types';
import { addOp, addedLine, bannerSaysIt, folderAsker, renameOp, type FolderAnswer } from './addRowModel';

describe('bannerSaysIt: the banner already asks for this login', () => {
  const qobuz = { kind: 'not_set_up' as const, service: 'qobuz' as const };
  it('is true for the same service while the banner shows', () => {
    expect(bannerSaysIt(qobuz, { service: 'qobuz' }, {})).toBe(true);
    expect(bannerSaysIt({ kind: 'login_expired', service: 'qobuz' }, { service: 'qobuz' }, {})).toBe(true);
  });
  it('is false for the first link a user pastes (no banner), another service, or a banner the page took over', () => {
    expect(bannerSaysIt(qobuz, null, {})).toBe(false);
    expect(bannerSaysIt(qobuz, { service: 'spotify' }, {})).toBe(false);
    expect(bannerSaysIt(qobuz, { service: 'qobuz' }, { readStatus: true })).toBe(false);
  });
  it('is false for other problems and answers without a service', () => {
    expect(bannerSaysIt({ kind: 'offline', service: 'qobuz' }, { service: 'qobuz' }, {})).toBe(false);
    expect(bannerSaysIt({ kind: 'not_set_up', service: null }, { service: 'qobuz' }, {})).toBe(false);
  });
});

describe('folderAsker: the engine says whether a folder name may be used', () => {
  const LINES: PlaylistLine[] = [{ folder: 'Hard_Bounce', link: 'a', enabled: true }, { folder: 'Peak_Time', link: 'b', enabled: true }];
  const taken = 'Another playlist already uses the folder Hard_Bounce.';
  /** the engine's answer to an add of `name` after LINES: refused for a taken name, else the lines with it written */
  const engine = async (name: string): Promise<Res<ChangePreview>> => (name.trim().toLowerCase() === 'hard_bounce'
    ? { ok: false, kind: 'refused', message: taken } as Res<ChangePreview>
    : { ok: true, lines: [...LINES, { folder: name.trim(), link: 'c', enabled: true }] } as unknown as Res<ChangePreview>);
  const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));

  it('asks once the text has rested, and says the refusal or the lines', async () => {
    const got: FolderAnswer[] = [];
    const asker = folderAsker(engine, (a) => got.push(a), 5);
    asker.check('Hard'); asker.check('Hard_B'); asker.check('hard_bounce');
    await wait(30);
    expect(got).toEqual([{ name: 'hard_bounce', refusal: taken, lines: [] }]);
    asker.check(' New_Name ');
    await wait(30);
    expect(got[1].refusal).toBeNull();
    expect(addedLine(got[1])).toEqual({ folder: 'New_Name', link: 'c', enabled: true });
  });
  it('does not ask a text it asked already, and now() takes the answer on its way', async () => {
    let calls = 0;
    const asker = folderAsker((n) => { calls++; return engine(n); }, () => {}, 5);
    const first = asker.now('A');
    asker.check('A');
    expect(await asker.now('A')).toBe(await first);
    await wait(20);
    expect(calls).toBe(1);
  });
  it('drops an answer to older text, and cancel drops the one in flight', async () => {
    const got: string[] = [];
    const slow = async (n: string) => { await wait(n === 'old' ? 30 : 1); return engine(n); };
    const asker = folderAsker(slow, (a) => got.push(a.name), 0);
    const old = asker.now('old');
    const fresh = asker.now('fresh');
    expect(await old).toBeNull();
    expect((await fresh)?.name).toBe('fresh');
    expect(got).toEqual(['fresh']);
    const gone = asker.now('gone');
    asker.cancel();
    expect(await gone).toBeNull();
    expect(got).toEqual(['fresh']);
  });
  it('words the two changes it asks about', () => {
    expect(addOp('https://x/1', 'Name')).toEqual({ op: 'add', url: 'https://x/1', folder: 'Name' });
    expect(renameOp('Hard_Bounce', 'Hard')).toEqual({ op: 'rename', playlist: 'playlist:Hard_Bounce', folder: 'Hard' });
  });
});
