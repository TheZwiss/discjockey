import { describe, expect, it } from 'vitest';
import type { BatchResult, RenameOffer, SavePlaylistsResult, TidyRow, UndoPreview, UndoRow } from '$lib/bridge/types';
import {
  carryOver, confirmLabel, folderRows, groupState, initialQuestion, initialTicks, itemOfRow, movesOf, notMovedText,
  folderParts, offerDetail, problemToTell, saveFileCount, saveFiles, saveHeadline, saveItems, saveMoving, tickedRows,
  resultOfBatch, resultOfSave, toggleGroup, toggleRename, toggleTick, undoItems, undoTarget, visibleRows,
} from './tidyModel';

let n = 0;
function row(from: string, to: string, extra: Partial<TidyRow> = {}): TidyRow {
  n += 1;
  return {
    track_id: `t${n}`, artist: 'A', title: `T${n}`, folder: to, duration_s: 200, status: 'lossless', quality: 'lossless',
    quality_label: 'Lossless', cutoff_hz: null, source: null, source_name: null, in_playlists: true, own: false, hidden: false,
    upgrade_ready: false, path: `Library/${from}/A - T${n}.aiff`, added: null, cover_url: null, rev: null,
    key: `file:${n}`, file_id: n, from, to, from_text: from || 'Library', to_text: to || 'Library', group: 'main', from_path: `Library/${from}/A - T${n}.aiff`, placed_by: 'app', ticked: true, yours: false,
    skip: null, by_rename: null, ...extra,
  };
}
const yours = (from: string, to: string, extra: Partial<TidyRow> = {}) =>
  row(from, to, { placed_by: 'user', ticked: false, yours: true, group: 'yours', ...extra });
const SKIP = { reason: 'offline', text: 'Offline, skipped' } as const;
const skipped = (from: string, to: string) => row(from, to, { ticked: false, group: 'skipped', skip: SKIP });

describe('words', () => {
  it('counts files the I6 way, one and many', () => {
    expect(saveHeadline(1)).toBe('1 file would sit in a different folder');
    expect(saveHeadline(7)).toBe('7 files would sit in a different folder');
    expect(confirmLabel(1)).toBe('Move 1 file');
    expect(confirmLabel(4)).toBe('Move 4 files');
    expect(folderParts('Powertrance_2026/not_lossless')).toEqual(['Powertrance_2026', 'not_lossless']);
    expect(notMovedText(2)).toBe('2 not moved:');
  });
});

describe('groups and ticks', () => {
  const a = row('Powertrance', 'Hard_Bounce');
  const b = row('Bouncy', 'Hard_Bounce', { ticked: false });   // the backend may send an app row unticked
  const y1 = yours('Elsewhere', 'Bouncy');
  const y2 = yours('Elsewhere/not_lossless', 'Hard_Bounce/not_lossless');
  const s = skipped('Bouncy', 'Powertrance');
  const ys = yours('Elsewhere', 'Bouncy', { group: 'skipped', skip: { reason: 'name_taken', text: 'A file with this name is already in Bouncy' } });
  const rows = [a, y1, s, b, y2, ys];
  const yoursGroup = [y1, y2];

  it('starts from the engine\'s ticks and never ticks a skipped row', () => {
    expect([...initialTicks(rows)]).toEqual([a.file_id]);
    const t = initialTicks(rows);
    expect(toggleTick(t, s).has(s.file_id)).toBe(false);
    expect(toggleTick(t, y1).has(y1.file_id)).toBe(true);
    expect(toggleTick(toggleTick(t, a), a).has(a.file_id)).toBe(true);
  });
  it('the group control ticks all, shows "some" when only some are, and unticks all when all are', () => {
    const g = yoursGroup;
    let t: Set<number> = initialTicks(rows);
    expect(groupState(t, g)).toBe('none');
    t = toggleTick(t, y1);
    expect(groupState(t, g)).toBe('some');
    t = toggleGroup(t, g);
    expect(groupState(t, g)).toBe('all');
    expect(t.has(a.file_id)).toBe(true);
    t = toggleGroup(t, g);
    expect(groupState(t, g)).toBe('none');
    expect(t.has(a.file_id)).toBe(true);
  });
  it('sends the ticked rows in list order, defaults first, as [file_id, from_path]', () => {
    const t = toggleTick(toggleTick(initialTicks(rows), y2), b);
    expect(tickedRows(rows, t)).toEqual([a, b, y2]);
    expect(movesOf(rows, t)).toEqual([[a.file_id, a.from_path], [b.file_id, b.from_path], [y2.file_id, y2.from_path]]);
  });
});

describe('the save question', () => {
  const offer = (from: string, to: string, offered = true): RenameOffer => ({ from, to, files: 12, offered,
    why_not: offered ? null : `A folder called ${to} is already in your Library.`, option: 'Rename the folder on disk too',
    detail: 'One folder move instead of 12 file moves.', name_text: `${from}, the whole folder` });
  const p1 = row('Powertrance', 'Powertrance_2026', { by_rename: 'Powertrance' });
  const p2 = row('Powertrance/not_lossless', 'Powertrance_2026/not_lossless', { by_rename: 'Powertrance' });
  const p3 = row('Powertrance', 'Powertrance_2026', { by_rename: 'Powertrance', skip: { reason: 'offline', text: 'Offline, skipped' }, ticked: false });
  const away = row('Elsewhere', 'Powertrance_2026');   // sits elsewhere: the rename doesn't move it
  const rows = [p1, p2, p3, away];

  it('turns an offered rename on by default; one that isn\'t offered can\'t be turned on', () => {
    const q = initialQuestion(rows, [offer('Powertrance', 'Powertrance_2026')]);
    expect([...q.renameOn]).toEqual(['Powertrance']);
    const no = initialQuestion(rows, [offer('Powertrance', 'Powertrance_2026', false)]);
    expect(no.renameOn.size).toBe(0);
    expect(toggleRename(no, 'Powertrance').renameOn.size).toBe(0);
    expect(offerDetail(no.renames[0])).toBe('A folder called Powertrance_2026 is already in your Library.');
  });
  it('the heading, the folder row and the moving count take the folder\'s files from the offer, not the rows', () => {
    // the folder holds 12 files; the preview lists 3 of them (no playlist places the others) and moves them all
    const q = initialQuestion(rows, [offer('Powertrance', 'Powertrance_2026')]);
    expect(saveHeadline(saveFileCount(q))).toBe('13 files would sit in a different folder');
    expect(visibleRows(q)).toEqual([away]);
    expect(folderRows(q)).toEqual([{ from: 'Powertrance', to: 'Powertrance_2026', files: 12 }]);
    expect(offerDetail(q.renames[0])).toBe('One folder move instead of 12 file moves.');
    expect(saveMoving(q)).toBe(13);
  });
  it('on "leave" an offered rename says it doesn\'t apply; one that isn\'t offered keeps its own reason', () => {
    const q = initialQuestion(rows, [offer('Powertrance', 'Powertrance_2026')]);
    expect(offerDetail(q.renames[0], true)).toBe('Not renamed when you leave the files where they are.');
    expect(offerDetail(q.renames[0], false)).toBe('One folder move instead of 12 file moves.');
    const no = initialQuestion(rows, [offer('Powertrance', 'Powertrance_2026', false)]);
    expect(offerDetail(no.renames[0], true)).toBe('A folder called Powertrance_2026 is already in your Library.');
  });
  it('with the rename off the files show again, ticked as the backend says', () => {
    const q = toggleRename(initialQuestion(rows, [offer('Powertrance', 'Powertrance_2026')]), 'Powertrance');
    expect(visibleRows(q)).toEqual(rows);
    expect(folderRows(q)).toEqual([]);
    expect(saveFileCount(q)).toBe(4);
    expect(saveMoving(q)).toBe(3);
  });
  it('save files: leave moves nothing and renames nothing; move sends the renames that are on and the shown ticks', () => {
    const q = initialQuestion(rows, [offer('Powertrance', 'Powertrance_2026')]);
    expect(saveFiles(q, 'leave')).toEqual({ choice: 'leave', renames: [], moves: [] });
    expect(saveFiles(q, 'move')).toEqual({ choice: 'move', renames: [['Powertrance', 'Powertrance_2026']],
      moves: [[away.file_id, away.from_path]] });
    const off = toggleRename(q, 'Powertrance');
    expect(saveFiles(off, 'move').renames).toEqual([]);
    expect(saveFiles(off, 'move').moves!.map((m) => m[0])).toEqual([p1.file_id, p2.file_id, away.file_id]);
  });
  it('the save\'s moves in the order they happen: folders first, then files', () => {
    const q = initialQuestion(rows, [offer('Powertrance', 'Powertrance_2026')]);
    expect(saveItems(q).map((i) => [i.key, i.folder])).toEqual([['dPowertrance', true], [`f${away.file_id}`, false]]);
    expect(itemOfRow(p1)).toMatchObject({ label: `A – ${p1.title}`, from: 'Powertrance', to: 'Powertrance_2026' });
    expect(itemOfRow({ ...p1, from_text: 'Library' }).from).toBe('Library');
  });
  it('a newer preview keeps the user\'s ticks and switches for what both previews have', () => {
    const offers = [offer('Powertrance', 'Powertrance_2026')];
    let q = initialQuestion(rows, offers);
    q = toggleRename({ ...q, ticks: toggleTick(q.ticks, away) }, 'Powertrance');
    const fresh = row('Bouncy', 'Hard_Bounce');
    const next = carryOver(q, [...rows, fresh], offers);
    expect(next.ticks.has(away.file_id)).toBe(false);
    expect(next.ticks.has(p1.file_id)).toBe(true);
    expect(next.ticks.has(fresh.file_id)).toBe(true);
    expect(next.renameOn.size).toBe(0);
    expect(carryOver(null, rows, offers).renameOn.size).toBe(1);
  });
  it('nothing ticked and no rename: nothing moves', () => {
    const q = initialQuestion([{ ...away, ticked: false }], []);
    expect(saveMoving(q)).toBe(0);
  });
});

/** An undo row with the engine's words beside its facts (`UndoRow.from_text`, `to_text`, `name_text`). */
type BareUndoRow = Omit<UndoRow, 'from_text' | 'to_text' | 'name_text'>;
const texts = (r: BareUndoRow): UndoRow => ({ ...r, from_text: r.from || 'Library', to_text: r.to || 'Library',
  name_text: r.kind === 'folder' ? `${r.label}, the whole folder` : r.label });

describe('what the moving step lists', () => {
  it('undo lists the sent rows that go back, in order, with the engine\'s words; a row that can\'t go back is recorded skipped before the run', () => {
    const u: UndoPreview = { batch_id: 1, title: 'Undo of: Tidy-up', moving: 8, warning: [], nothing_left: false, going: 2, skipped: 1, going_text: '2 of 3 go back',
      nothing_left_text: null, confirm_text: 'Move 8 files back',
      rows: ([{ label: 'A - B', kind: 'file', files: null, from: '', to: 'Y', skip: null },
        { label: 'C - D', kind: 'file', files: null, from: 'X', to: 'Z',
          skip: { reason: 'moved_on', text: 'Moved or changed since' } },
        { label: 'Sets_2025', kind: 'folder', files: 7, from: 'Sets_2025', to: 'Old_Sets', skip: null }] as BareUndoRow[]).map(texts) };
    const items = undoItems(u);
    expect(items.map((i) => i.label)).toEqual(['A - B', 'Sets_2025, the whole folder']);
    expect(items.map((i) => [i.from, i.to])).toEqual([['Library', 'Y'], ['Sets_2025', 'Old_Sets']]);
    expect(items.map((i) => [i.folder, i.files])).toEqual([[false, null], [true, 7]]);
  });
});

describe('problemToTell', () => {
  it('tells every failed job, also one that still carries a result', () => {
    expect(problemToTell({ ok: false, kind: 'crashed', message: 'The disk is gone' }))
      .toEqual({ kind: 'crashed', message: 'The disk is gone' });
    expect(problemToTell({ ok: false, kind: 'busy', message: '' })).toEqual({ kind: 'busy', message: '' });
  });
  it('says nothing after a Stop the user pressed, or after a success', () => {
    expect(problemToTell({ ok: false, kind: 'stopped', message: 'Stopped.' })).toBeNull();
    expect(problemToTell({ ok: true })).toBeNull();
  });
});

describe('the result step', () => {
  const skip = { reason: 'changed' as const, tone: 'warn' as const, label: 'A - B', text: 'Changed since' };
  const batch = (extra: Partial<BatchResult> = {}): BatchResult => ({ batch_id: 4, title: 'Tidy-up', moved: 3,
    headline: 'Moved 3 files.', skipped: [skip], stopped: false, undo_blocked_text: null, ...extra } as BatchResult);
  const save = (extra: Partial<SavePlaylistsResult> = {}): SavePlaylistsResult => ({ version: 'v', batches: [], moved: 0,
    moves_skipped: [], undo_batch: null, undo_list: false, undo_blocked_text: 'Nothing left to undo', ...extra } as SavePlaylistsResult);

  it('a tidy-up or an undo keeps its batch for Undo, as the engine sent it', () => {
    expect(resultOfBatch(batch(), false)).toEqual({ moved: 3, skipped: [skip], back: false, undoBatch: 4, undoList: false,
      undoBlockedText: null });
    const none = resultOfBatch(batch({ batch_id: null, moved: 0, undo_blocked_text: 'Nothing left to undo' }), true);
    expect(none).toMatchObject({ back: true, undoBatch: null, undoBlockedText: 'Nothing left to undo' });
  });
  it('a save shows its result when it moved files or ended well, else the panel closes', () => {
    const moved = save({ batches: [batch()], moved: 3, undo_batch: 4, undo_blocked_text: null });
    expect(resultOfSave({ ok: true, result: moved })).toEqual({ moved: 3, skipped: [], back: false, undoBatch: 4,
      undoList: false, undoBlockedText: null });
    expect(resultOfSave({ ok: false, result: moved })).not.toBeNull();         // stopped half way: what moved is shown
    expect(resultOfSave({ ok: true, result: save() })).toMatchObject({ undoBlockedText: 'Nothing left to undo' });
    expect(resultOfSave({ ok: false, result: save() })).toBeNull();            // failed before it moved anything
    expect(resultOfSave({ ok: false, result: null })).toBeNull();
    expect(resultOfSave({ ok: false })).toBeNull();
  });
  it('Undo goes to the one batch, to the Recent moves list when several moved files, and nowhere when none did', () => {
    expect(undoTarget({ undoBatch: 4, undoList: false })).toEqual({ to: 'batch', id: 4 });
    expect(undoTarget({ undoBatch: null, undoList: true })).toEqual({ to: 'list' });
    expect(undoTarget({ undoBatch: null, undoList: false })).toBeNull();
  });
});
