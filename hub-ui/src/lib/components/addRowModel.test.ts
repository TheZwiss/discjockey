import { beforeEach, describe, expect, it } from 'vitest';
import type { ChangePreview, PlaylistLine, Res } from '../bridge/types';
import { addOp, bannerSaysIt, folderAsker, folderHint, folderRefused, folderWaiting, keepFolder, renameOp, type FolderAnswer } from './addRowModel';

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
  const taken = (name: string) => `Another playlist already uses the folder ${name}.`;
  /** the list the engine asks about: a test changes it as the person does, the engine answers for it as it is when asked */
  let list: PlaylistLine[] = LINES;
  /** the engine's answer to an add of `name` to `list`: refused for a taken name, else the line it wrote */
  const engine = async (name: string): Promise<Res<ChangePreview>> => {
    const clash = list.find((l) => l.folder.toLowerCase() === name.trim().toLowerCase());
    if (clash) return { ok: false, kind: 'refused', message: taken(clash.folder) } as Res<ChangePreview>;
    const changed = { folder: name.trim(), link: 'c', enabled: true };
    return { ok: true, lines: [...list, changed], changed } as unknown as Res<ChangePreview>;
  };
  const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));
  beforeEach(() => { list = LINES; });

  it('asks once the text has rested, and says the refusal or the line it wrote', async () => {
    const got: FolderAnswer[] = [];
    const asker = folderAsker(engine, (a) => got.push(a), 5);
    asker.check('Hard'); asker.check('Hard_B'); asker.check('hard_bounce');
    await wait(30);
    expect(got).toEqual([{ name: 'hard_bounce', refusal: taken('Hard_Bounce'), failure: null, changed: null }]);
    asker.check(' New_Name ');
    await wait(30);
    expect(got[1]).toEqual({ name: ' New_Name ', refusal: null, failure: null, changed: { folder: 'New_Name', link: 'c', enabled: true } });
  });
  it('takes the answer that is still on its way instead of asking a text twice', async () => {
    let calls = 0;
    const asker = folderAsker((n) => { calls++; return engine(n); }, () => {}, 5);
    const first = asker.now('A');
    asker.check('A');
    expect(await asker.now('A')).toBe(await first);
    await wait(20);
    expect(calls).toBe(1);
  });
  it('asks again once the answer has arrived: now() and check() never serve an answer of an older list', async () => {
    let calls = 0;
    const got: FolderAnswer[] = [];
    const asker = folderAsker((n) => { calls++; return engine(n); }, (a) => got.push(a), 5);
    expect((await asker.now('Peak_Time'))?.refusal).toBe(taken('Peak_Time'));
    list = [LINES[0]];   // the row that used the name left
    expect((await asker.now('Peak_Time'))?.changed?.folder).toBe('Peak_Time');
    expect(calls).toBe(2);
    asker.check('Peak_Time');
    await wait(30);
    expect(calls).toBe(3);
    expect(got.map((a) => a.refusal)).toEqual([taken('Peak_Time'), null, null]);
  });
  it('a failed ask is not a folder answer: it is kept as no refusal, and the next ask goes out again', async () => {
    let calls = 0;
    const flaky = async (n: string): Promise<Res<ChangePreview>> => (++calls === 1
      ? { ok: false, kind: 'crashed', message: 'Something went wrong.' } as Res<ChangePreview> : engine(n));
    const got: FolderAnswer[] = [];
    const asker = folderAsker(flaky, (a) => got.push(a), 5);
    const failed = await asker.now('New_Name');
    expect(failed).toEqual({ name: 'New_Name', refusal: null, failure: 'Something went wrong.', changed: null });
    expect([folderHint(failed, 'New_Name'), folderRefused(failed, 'New_Name'), folderWaiting(failed, 'New_Name')])
      .toEqual(['Something went wrong.', false, false]);
    expect((await asker.now('New_Name'))?.changed?.folder).toBe('New_Name');
    expect(calls).toBe(2);
  });
  it('only a refusal of the name keeps the field refused: `refused` and `exists` say no to it', async () => {
    for (const [kind, refused] of [['refused', true], ['exists', true], ['offline', false], ['sync_running', false], ['bad_args', false]] as const) {
      const asker = folderAsker(async () => ({ ok: false, kind, message: 'm' }) as Res<ChangePreview>, () => {}, 5);
      const a = await asker.now('X');
      expect([kind, !!a?.refusal, !!a?.failure]).toEqual([kind, refused, !refused]);
    }
  });
  it('an answer without the line it wrote is no answer about the name', async () => {
    const asker = folderAsker(async () => ({ ok: true, lines: [], changed: null }) as unknown as Res<ChangePreview>, () => {}, 5);
    const a = await asker.now('X');
    expect(a).toMatchObject({ refusal: null, changed: null });
    expect(a?.failure).toBeTruthy();
    expect(await keepFolder(asker, 'X', () => true)).toBe(false);
  });
  it('a list that changed while a card is open: cancel drops the old answer and check asks the new list', async () => {
    const got: FolderAnswer[] = [];
    const asker = folderAsker(engine, (a) => got.push(a), 5);
    asker.check('Peak_Time');
    await wait(30);
    expect(got[0].refusal).toBe(taken('Peak_Time'));   // path 1: refused while another row uses it
    list = [LINES[0]];   // that row was renamed or removed
    asker.cancel();
    asker.check('Peak_Time');
    await wait(30);
    expect(got[1]).toMatchObject({ refusal: null, changed: { folder: 'Peak_Time' } });   // the refusal is not kept
    // an answer on its way for the old list is dropped, not shown
    list = LINES;
    const old = asker.now('Peak_Time');
    list = [LINES[0]];
    asker.cancel();
    expect(await old).toBeNull();
    expect(got).toHaveLength(2);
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

  describe('Add / Enter: keepFolder', () => {
    it('asks now and hands the line the engine wrote to add, whatever answer the field holds', async () => {
      const asker = folderAsker(engine, () => {}, 5);
      await asker.now('Peak_Time');   // a refusal arrived earlier
      list = [LINES[0]];              // the list moved on
      const added: PlaylistLine[] = [];
      expect(await keepFolder(asker, 'Peak_Time', (l) => { added.push(l); return true; })).toBe(true);
      expect(added).toEqual([{ folder: 'Peak_Time', link: 'c', enabled: true }]);
    });
    it('adds nothing for a name the list refuses now, even after an OK arrived for it', async () => {
      const asker = folderAsker(engine, () => {}, 5);
      expect((await asker.now('Fresh'))?.changed).not.toBeNull();   // an OK arrived
      list = [...LINES, { folder: 'Fresh', link: 'd', enabled: true }];   // another row took the name
      let added = 0;
      expect(await keepFolder(asker, 'Fresh', () => { added++; return true; })).toBe(false);
      expect(added).toBe(0);
    });
    it('adds nothing after a failed ask, and the next Add goes out again', async () => {
      let calls = 0;
      const asker = folderAsker(async (n) => (++calls === 1 ? { ok: false, kind: 'crashed', message: 'm' } as Res<ChangePreview> : engine(n)), () => {}, 5);
      expect(await keepFolder(asker, 'Fresh', () => true)).toBe(false);
      expect(await keepFolder(asker, 'Fresh', () => true)).toBe(true);
    });
    it("gives back add's own answer, so a refused save keeps the card", async () => {
      const asker = folderAsker(engine, () => {}, 5);
      expect(await keepFolder(asker, 'Fresh', () => false)).toBe(false);
    });
  });
});

describe('the folder field shows the answer it holds', () => {
  const ok: FolderAnswer = { name: 'A', refusal: null, failure: null, changed: { folder: 'A', link: 'x', enabled: true } };
  const state = (a: FolderAnswer | null, name: string) => ({
    hint: folderHint(a, name), refused: folderRefused(a, name), waiting: folderWaiting(a, name) });
  it('waits for an answer to exactly this text', () => {
    expect(state(null, 'A')).toEqual({ hint: null, refused: false, waiting: true });
    expect(state(ok, 'AB')).toEqual({ hint: null, refused: false, waiting: true });
    expect(state(ok, 'A')).toEqual({ hint: null, refused: false, waiting: false });
  });
  it('shows a refusal as the hint and keeps Add waiting', () => {
    expect(state({ ...ok, refusal: 'taken', changed: null }, 'A')).toEqual({ hint: 'taken', refused: true, waiting: true });
  });
  it('shows a failure as the hint without refusing the name: Add stays usable and asks again', () => {
    expect(state({ ...ok, failure: 'offline', changed: null }, 'A')).toEqual({ hint: 'offline', refused: false, waiting: false });
  });
});
