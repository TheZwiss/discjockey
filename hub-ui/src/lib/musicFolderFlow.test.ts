import { afterEach, describe, expect, it, vi } from 'vitest';
import { get } from 'svelte/store';
import { createFakeBridge } from './bridge/fake/bridge';
import { failed } from './bridge/fake/problemWords';
import { _resetBridge, installBridge } from './bridge/client';
import { answerConfirm, confirmRequest } from './components/confirm';
import { dataVersion, refreshHub } from './stores/hub';
import { checkFolder, chooseFolder, useFolder } from './musicFolderFlow';

function fake(scenario: string) {
  (globalThis as any).window = new EventTarget();  // the bridge's window (node has no DOM)
  _resetBridge();
  const f = createFakeBridge(scenario);
  const s = (f as any)._ctx.s;
  s.folders['/Users/you/Other'] = { exists: true, usable: true, problem: null, kind: 'other_files', message: null };
  s.folders['/Users/you'] = { exists: true, usable: false, problem: 'system_folder', kind: null, message: null };
  installBridge(f);
  return { f, s };
}
/** answers the next confirm() with `ok` and hands back what it asked: its words, button and tone */
function answerNext(ok: boolean): Promise<{ title: string; body?: string; confirm_label?: string; tone?: string }> {
  return new Promise((resolve) => {
    const stop = confirmRequest.subscribe((p) => {
      if (!p) return;
      queueMicrotask(() => { stop(); resolve({ title: p.title, body: p.body, confirm_label: p.confirm_label, tone: p.tone }); answerConfirm(ok); });
    });
  });
}

/** the question a check sends, as the dialog shows it */
async function sentQuestion(path: string) {
  const r = await checkFolder(path);
  if (!r.ok || !r.confirm) throw new Error('the check sent no question');
  const c = r.confirm;
  return { title: c.title, body: c.body, confirm_label: c.confirm_label, tone: c.tone };
}

afterEach(() => { vi.restoreAllMocks(); answerConfirm(false); });

describe('musicFolderFlow', () => {
  it('chooses with the dialog and checks what is there', async () => {
    fake('no_music');
    expect(await chooseFolder()).toMatchObject({ ok: true, path: '/Users/you/Music/DJ Sets', path_text: '~/Music/DJ Sets' });
    expect(await checkFolder('/Users/you/Other')).toMatchObject({ ok: true, usable: true, kind: 'other_files' });
  });
  it('binds a new folder without asking', async () => {
    const { s } = fake('no_music');
    expect(await useFolder('/Users/you/Music/Discjockey')).toEqual({ ok: true, result: 'bound' });
    expect(s.setup.music).toMatchObject({ state: 'ok', path: '/Users/you/Music/Discjockey' });
    expect(get(confirmRequest)).toBeNull();
  });
  it('asks before a folder with other files, and keeps it unbound on No', async () => {
    const { s } = fake('no_music');
    const asked = answerNext(false);
    expect(await useFolder('/Users/you/Other')).toEqual({ ok: true, result: 'cancelled' });
    // the question is the one the check sends
    const sent = await sentQuestion('/Users/you/Other');
    expect(await asked).toEqual(sent);
    expect(sent.title).toMatch(/other files/);
    expect(s.setup.music.state).toBe('not_chosen');
  });
  it("asks exactly the sent question, and only when the check says it needs a yes", async () => {
    const { f, s } = fake('no_music');
    const real = f.check_music_folder.bind(f);
    const confirm = { title: 'Sent title', body: 'Sent body', confirm_label: 'Sent label', tone: 'primary' as const };
    vi.spyOn(f, 'check_music_folder').mockImplementation(async (path: string) => {
      const r = await real(path);
      return r.ok ? { ...r, needs_yes: true, confirm } : r;
    });
    const asked = answerNext(false);
    expect(await useFolder('/Users/you/Music/Discjockey')).toEqual({ ok: true, result: 'cancelled' });
    expect(await asked).toEqual({ title: 'Sent title', body: 'Sent body', confirm_label: 'Sent label', tone: 'primary' });
    expect(s.setup.music.state).toBe('not_chosen');
    // the same folder with the check's own answer "no yes needed": nothing is asked
    vi.spyOn(f, 'check_music_folder').mockImplementation(async (path: string) => {
      const r = await real(path);
      return r.ok ? { ...r, needs_yes: false, confirm: null } : r;
    });
    expect(await useFolder('/Users/you/Other')).toEqual({ ok: true, result: 'bound' });
    expect(get(confirmRequest)).toBeNull();
  });
  it("hands on a refused folder with the engine's words", async () => {
    fake('no_music');
    const r = await useFolder('/Users/you');
    expect(!r.ok && r.kind === 'refused' && r.message).toMatch(/belongs to macOS/);
  });
  it('a bound library asks that the app closes, then quits', async () => {
    const { f } = fake('normal');
    await refreshHub();
    const quit = vi.spyOn(f, 'quit');
    const asked = answerNext(true);
    const sent = await sentQuestion('/Volumes/DJ SSD/New');
    expect(await useFolder('/Volumes/DJ SSD/New')).toEqual({ ok: true, result: 'restart' });
    expect(await asked).toEqual(sent);
    expect(quit).toHaveBeenCalledOnce();
  });
  it('a failed folder dialog is a Fail, not a cancel', async () => {
    const { f } = fake('no_music');
    vi.spyOn(f, 'pick_folder').mockResolvedValue(failed('failed', 'The folder dialog could not open.'));
    const r = await chooseFolder();
    expect(!r.ok && r.message).toBe('The folder dialog could not open.');
  });
  it('a cancelled folder dialog is null', async () => {
    const { s } = fake('no_music');
    s.pick = null;
    expect(await chooseFolder()).toEqual({ ok: true, path: null, path_text: null });
  });
  it('reads everything again once a folder is bound', async () => {
    fake('no_music');
    const before = get(dataVersion);
    expect(await useFolder('/Users/you/Music/Discjockey')).toEqual({ ok: true, result: 'bound' });
    expect(get(dataVersion)).toBe(before + 1);
  });
  it('the folder already in use closes nothing and asks nothing', async () => {
    const { f, s } = fake('normal');
    await refreshHub();
    const path = s.setup.music.path as string;
    s.folders[path] = { exists: true, usable: true, problem: null, kind: 'discjockey_library', message: null };
    const quit = vi.spyOn(f, 'quit');
    expect(await useFolder(path)).toEqual({ ok: true, result: 'bound' });
    expect(get(confirmRequest)).toBeNull();
    expect(quit).not.toHaveBeenCalled();
  });
  it('a bound library and a folder with other files ask once, in one body', async () => {
    const { f } = fake('normal');
    await refreshHub();
    const quit = vi.spyOn(f, 'quit');
    const asked = answerNext(true);
    expect(await useFolder('/Users/you/Other')).toEqual({ ok: true, result: 'restart' });
    expect(await asked).toEqual(await sentQuestion('/Users/you/Other'));
    expect(quit).toHaveBeenCalledOnce();
  });
  it('when quit fails after the folder is set, says saved (the choice is kept; nothing is bumped)', async () => {
    const { f } = fake('normal');
    await refreshHub();
    vi.spyOn(f, 'quit').mockResolvedValue(failed('busy', 'Discjockey is still busy with a change.'));
    const before = get(dataVersion);
    answerNext(true);
    const r = await useFolder('/Volumes/DJ SSD/New');
    expect(r).toEqual({ ok: true, result: 'saved' });
    expect(get(dataVersion)).toBe(before);
  });
});
