import { describe, expect, it } from 'vitest';
import type { AddedPlaylist, PlaylistLine, Playlists } from '$lib/bridge/types';
import { failed } from '$lib/bridge/fake/problemWords';
import {
  addRow, draftFrom, dropIndex, isDirty, lines, loadedFrom, moveBy, priorities,
  remove, rename, reorder, shiftFor, toggle, undo, panelFor, folderChanges, shownFolders, changeText, listSummary,
  readsOff,
  NO_PREVIEW, type PreviewAnswer, type PreviewState,
} from './changeModel';

const info = (name: string, n: number) => ({ name, owner_name: 'DJ One', yours: true, collaborative: false,
  readable: true, image_url: null, track_count: n, hint: 'Make your own copy.' });
// the words the engine adds to a row and a track (the draft keeps them as sent; the engine's parity cases pin them)
const ROW_WORDS = { remove_confirm: { title: '', body: '', confirm_label: '', tone: 'danger' as const }, info_text: '', info_tone: 'muted' as const, setup_text: '', setup_tone: 'muted' as const,
  lossless_text: null, off_text: 'switched off · files stay' };
const MARKS = { badge: false, note_text: null };
// the contract example (playlists())
const EXAMPLE: Playlists = {
  version: '481d45b7d451c816dd949d1a86b559bf9083ef5d02f69831f870dafbccffc36b', problem: null, empty: null,
  tidy: { waiting: 0, blocked: false, blocked_text: null }, overlap_cards: [], rows_text: '2 playlists', overlap_count: 1, overlap_unit: 'track', overlap_text: 'in several playlists, downloaded once',
  rows: [
    { place: 1, folder: 'Hard_Bounce', link: 'https://open.spotify.com/playlist/0DiscjockeyExampleList',
      playlist_id: '0DiscjockeyExampleList', service: 'spotify', service_name: 'Spotify', enabled: true, info: info('Name of 0Dis', 4), tracks: 4,
      quality: { lossless: 1, good_lossy: 0, weak: 1, fake: 0, missing: 2 }, needs_setting: null, ...ROW_WORDS },
    { place: 2, folder: 'Powertrance', link: 'https://open.spotify.com/playlist/3DiscjockeyExampleList',
      playlist_id: '3DiscjockeyExampleList', service: 'spotify', service_name: 'Spotify', enabled: true, info: info('Name of 3Dis', 2), tracks: 2,
      quality: { lossless: 0, good_lossy: 0, weak: 1, fake: 0, missing: 1 }, needs_setting: null, ...ROW_WORDS },
  ],
  overlaps: [{ track_id: 't2', artist: 'Armin Hermann', title: 'Get Naughty', cover_url: 'https://i.scdn.co/image/t2',
    downloaded: true, quality: 'weak', quality_label: '16.0 kHz', sound_checked: true, folders: ['Hard_Bounce', 'Powertrance'],
    lands_in: 'Hard_Bounce', ...MARKS }],
};
const loaded = loadedFrom(EXAMPLE);
const ADDED: AddedPlaylist = { playlist_id: '37i9dQZF1DXcBWIGoYBM5M',
  service: 'spotify', service_name: 'Spotify',
  link: 'https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M', info: info('Name of 37i9', 0), tracks: 0,
  readable: true, suggested_folder: 'Name_of_37i9', hint: null,
  info_text: '', info_tone: 'muted', off_text: '', found_text: '', read_text: '' };
/** the line the engine wrote for an add of ADDED (its answer to preview_playlist_change) */
const at = (folder: string): PlaylistLine => ({ folder, link: ADDED.link, enabled: true });

describe('lines()', () => {
  it('turns the contract example into lines, top first', () => {
    expect(lines(draftFrom(loaded))).toEqual([
      { folder: 'Hard_Bounce', link: 'https://open.spotify.com/playlist/0DiscjockeyExampleList', enabled: true },
      { folder: 'Powertrance', link: 'https://open.spotify.com/playlist/3DiscjockeyExampleList', enabled: true },
    ]);
  });
});

describe('dirty state', () => {
  const d = draftFrom(loaded);
  const [hb, pt] = d;
  it('is clean right after loading', () => expect(isDirty(d, loaded)).toBe(false));
  it('is dirty after reorder, rename, toggle, add and remove', () => {
    expect(isDirty(reorder(d, 1, 0), loaded)).toBe(true);
    expect(isDirty(rename(d, pt.key, 'Power_Trance'), loaded)).toBe(true);
    expect(isDirty(toggle(d, hb.key), loaded)).toBe(true);
    expect(isDirty(addRow(d, ADDED, at('Name_of_37i9')), loaded)).toBe(true);
    expect(isDirty(remove(d, hb.key), loaded)).toBe(true);
  });
  it('is clean after undo', () => {
    const changed = toggle(rename(reorder(d, 1, 0), pt.key, 'X'), hb.key);
    expect(isDirty(undo(loaded), loaded)).toBe(false);
    expect(isDirty(changed, loaded)).toBe(true);
  });
  it('is clean after moving a row back, or toggling twice, or renaming back', () => {
    expect(isDirty(reorder(reorder(d, 1, 0), 0, 1), loaded)).toBe(false);
    expect(isDirty(toggle(toggle(d, hb.key), hb.key), loaded)).toBe(false);
    expect(isDirty(rename(rename(d, hb.key, 'X'), hb.key, 'Hard_Bounce'), loaded)).toBe(false);
    expect(isDirty(moveBy(moveBy(d, hb.key, 1), hb.key, -1), loaded)).toBe(false);
  });
  it('without a loaded file nothing is dirty', () => expect(isDirty(d, null)).toBe(false));
});

describe('reorder', () => {
  const d = draftFrom(loadedFrom({ version: 'v', rows: ['A', 'B', 'C', 'D'].map((f, i) => ({ ...EXAMPLE.rows[0],
    place: i + 1, folder: f, link: `https://open.spotify.com/playlist/${f}id` })) }));
  const names = (x: typeof d) => x.map((r) => r.folder).join('');
  it('moves by from and to index', () => {
    expect(names(reorder(d, 1, 0))).toBe('BACD');
    expect(names(reorder(d, 0, 3))).toBe('BCDA');
    expect(names(reorder(d, 3, 1))).toBe('ADBC');
    expect(names(reorder(d, 2, 2))).toBe('ABCD');
    expect(names(reorder(d, 0, 99))).toBe('BCDA');
  });
  it('⌥↑ / ⌥↓ move one step and stop at the ends', () => {
    expect(names(moveBy(d, d[2].key, -1))).toBe('ACBD');
    expect(names(moveBy(d, d[0].key, -1))).toBe('ABCD');
    expect(names(moveBy(d, d[3].key, 1))).toBe('ABCD');
  });
  it('reorders by pointer positions: from index and the dragged centre give the drop index', () => {
    const mids = [20, 60, 100, 140];               // row centres, 40 px rows
    expect(dropIndex(mids, 1, 15)).toBe(0);        // B dragged above A
    expect(dropIndex(mids, 1, 60)).toBe(1);        // not moved
    expect(dropIndex(mids, 0, 105)).toBe(2);       // A dragged past C
    expect(dropIndex(mids, 0, 500)).toBe(3);
    expect(names(reorder(d, 1, dropIndex(mids, 1, 15)))).toBe('BACD');
  });
  it('other rows make room while dragging', () => {
    expect([0, 1, 2, 3].map((i) => shiftFor(i, 0, 2))).toEqual([0, -1, -1, 0]);
    expect([0, 1, 2, 3].map((i) => shiftFor(i, 3, 1))).toEqual([0, 1, 1, 0]);
  });
});

describe('rename', () => {
  const d = draftFrom(loaded);
  it("takes the name as the engine wrote it", () => expect(rename(d, d[1].key, 'PT')[1].folder).toBe('PT'));
});

describe('add and remove', () => {
  const d = draftFrom(loaded);
  it('adds at the bottom as a new, switched-on row', () => {
    const a = addRow(d, ADDED, at('Name_of_37i9'));
    expect(a).toHaveLength(3);
    expect(a[2]).toMatchObject({ folder: 'Name_of_37i9', link: ADDED.link, enabled: true, isNew: true });
    expect(lines(a)[2]).toEqual({ folder: 'Name_of_37i9', link: ADDED.link, enabled: true });
  });
  it('removes a row', () => expect(lines(remove(d, d[0].key)).map((l) => l.folder)).toEqual(['Powertrance']));
});

describe('row texts', () => {
  const d = draftFrom(loaded);
  it('numbers switched-on rows, "–" for switched-off ones', () => {
    expect(priorities(toggle(addRow(d, ADDED, at('N')), d[0].key))).toEqual(['–', '1', '2']);
  });
  it('a row keeps what the engine sent beside the draft: a new one has no question before it leaves, nothing downloaded', () => {
    expect(d[0]).toMatchObject({ key: 'r1:' + loaded.rows[0].link, isNew: false, service_name: 'Spotify', info_text: '' });
    expect(d[0].remove_confirm).toBe(loaded.rows[0].remove_confirm);
    const a = addRow(d, { ...ADDED, info_text: 'the found words', info_tone: 'problem' }, at('Name_of_37i9'))[2];
    expect(a).toMatchObject({ isNew: true, folder: 'Name_of_37i9', info_text: 'the found words', info_tone: 'problem',
      remove_confirm: null, lossless_text: null, needs_setting: null });
  });
  it('a draft row holds the fields the page reads, not the engine\'s other words (Setup\'s line, the place, the found card)', () => {
    expect(Object.keys(d[0]).sort()).toEqual(['enabled', 'folder', 'info', 'info_text', 'info_tone', 'isNew', 'key', 'link',
      'lossless_text', 'needs_setting', 'off_text', 'playlist_id', 'quality', 'remove_confirm', 'service', 'service_name',
      'tracks']);
    const added = addRow(d, { ...ADDED, off_text: 'off words', found_text: 'f', read_text: 'r' }, at('Name_of_37i9'))[2];
    expect(Object.keys(added).sort()).toEqual(Object.keys(d[0]).sort());
    expect(added.off_text).toBe('off words');
  });
  it('a listed Liked music line while its Settings choice is off reads like a switched-off row', () => {
    const lm = draftFrom({ version: 'v', rows: [{ ...loaded.rows[0], needs_setting: 'read_liked_music' }] })[0];
    expect(lm.needs_setting).toBe('read_liked_music');
    expect(readsOff(lm)).toBe(true);
    expect(readsOff(d[0])).toBe(false);
    expect(readsOff({ ...d[0], enabled: false })).toBe(true);
  });
  it('list head summary: on, off when any, and the switched-on tracks', () => {
    const off = toggle(d, d[1].key);
    expect(listSummary(d)).toBe('2 on · 6 tracks');
    expect(listSummary(off)).toBe('1 on · 1 off · 4 tracks');
    expect(listSummary(addRow(d, ADDED, at('N')))).toBe('3 on · 6 tracks');
    expect(listSummary([])).toBe('0 on · 0 tracks');
  });
  it('a row that needs a Settings choice counts as off: no priority number, not in "on", no tracks', () => {
    const lm = { ...d[1], needs_setting: 'read_liked_music' as const };
    const withLm = [d[0], lm, ...addRow(d, ADDED, at('N')).slice(2)];
    expect(priorities(withLm)).toEqual(['1', '–', '2']);
    expect(listSummary(withLm)).toBe(`2 on · 1 off · ${(d[0].tracks ?? 0) + (ADDED.tracks ?? 0)} tracks`);
  });
});

// ---- part B: the right panel ----
// the contract example (preview_playlist_change), with the nit as the backend sends it
const MOVES: PreviewAnswer = {
  ok: true, kind: 'moves', headline: '1 track change folder',
  folders: [{ folder: 'Powertrance', before: 1, after: 2, delta: 1, shown: true },
    { folder: 'Hard_Bounce', before: 4, after: 3, delta: -1, shown: true }],
  tidy: null, renames: [], routes: [], reroutes_text: null, folders_text: null, unknown_text: null, checklist_text: '', changed: null, new_downloads: 0, days: 0, stopped: 0, unknown: [],
  checklist: ['No downloads, no Qobuz quota used', 'Nothing is deleted'], problem: null,
  lines: [], version: '481d45b7d451c816dd949d1a86b559bf9083ef5d02f69831f870dafbccffc36b', items: [],
};
const ready = (a: PreviewAnswer): PreviewState => ({ loading: false, answer: a });
const as = (kind: 'add' | 'rename' | 'switch_off' | 'unknown' | 'none', extra = {}): PreviewAnswer =>
  ({ ...MOVES, kind, folders: [], headline: `${kind} headline`, ...extra } as PreviewAnswer);

describe('panelFor', () => {
  it('shows the overlaps when nothing is unsaved, whatever the preview says', () => {
    for (const p of [NO_PREVIEW, ready(MOVES), ready({ ...MOVES, problem: 'bad' } as PreviewAnswer)]) {
      const r = panelFor(false, p);
      expect(r).toMatchObject({ view: 'overlaps', saveAllowed: true, dim: false, preview: null });
    }
  });
  it('is loading while the first answer is on its way', () => {
    expect(panelFor(true, NO_PREVIEW)).toMatchObject({ view: 'loading', saveAllowed: true });
    expect(panelFor(true, { loading: true, answer: null }).view).toBe('loading');
  });
  it('keeps the previous answer dimmed while a newer one loads', () => {
    expect(panelFor(true, { loading: true, answer: MOVES })).toMatchObject({ view: 'moves', dim: true });
  });
  it('moves: the headline exactly as the backend sends it', () => {
    const r = panelFor(true, ready(MOVES));
    expect(r).toMatchObject({ view: 'moves', dim: false, saveAllowed: true });
    expect(r.preview?.headline).toBe('1 track change folder');
    expect(r.preview).not.toHaveProperty('ok');
  });
  it.each(['add', 'rename', 'switch_off', 'unknown', 'none'] as const)('%s → its own view', (kind) => {
    const r = panelFor(true, ready(as(kind, kind === 'unknown' ? { unknown: ['line 3: not a playlist link'] } : {})));
    expect(r).toMatchObject({ view: kind, saveAllowed: true });
  });
  it('problem → Save disabled, also while a newer answer loads', () => {
    const bad = { ...as('add'), problem: 'Two playlists use the folder Hard_Bounce.' } as PreviewAnswer;
    expect(panelFor(true, ready(bad))).toMatchObject({ view: 'problem', saveAllowed: false });
    expect(panelFor(true, { loading: true, answer: bad })).toMatchObject({ view: 'problem', dim: true, saveAllowed: false });
  });
  it('sync_running → the "after the sync" view, Save not blocked by the panel', () => {
    const a: PreviewAnswer = failed('sync_running', 'Not while a sync runs.');
    expect(panelFor(true, ready(a))).toMatchObject({ view: 'sync_running', saveAllowed: true });
  });
  it('other failures → failed with the message', () => {
    const a: PreviewAnswer = failed('offline', 'No internet connection.');
    expect(panelFor(true, ready(a))).toMatchObject({ view: 'failed', fail: a, saveAllowed: true });
  });
});

describe('panelFor: what the panel keeps', () => {
  it('holds the view, the dimming, the Save gate, the preview and the failure, no lists of its own', () => {
    expect(Object.keys(panelFor(false, NO_PREVIEW)).sort()).toEqual(['dim', 'fail', 'preview', 'saveAllowed', 'view']);
  });
});

describe('panel texts', () => {
  it('the main list says what the change does to each playlist', () => {
    const p = { ...(MOVES as Extract<PreviewAnswer, { ok: true }>) };
    expect([...folderChanges(p)]).toEqual([['Powertrance', 1], ['Hard_Bounce', -1]]);
    expect(folderChanges(null).size).toBe(0);
    expect(changeText(27)).toBe('gets 27 more');
    expect(changeText(-20)).toBe('gives 20 away');
  });
});

describe('the switch (issue 38)', () => {
  const NONE = { lossless: 0, good_lossy: 0, weak: 0, fake: 0, missing: 0 };
  // as saved: Powertrance switched off and never read (no info, no count, a quality of zeros)
  const saved = loadedFrom({ ...EXAMPLE, rows: [EXAMPLE.rows[0], { ...EXAMPLE.rows[1], enabled: false, info: null,
    tracks: null, quality: NONE }] });
  const f = (folder: string, before: number, after: number) => ({ folder, before, after, delta: after - before, shown: after !== before });

  it('on → off → on before saving is clean, and so is off → on → off', () => {
    const d = draftFrom(loaded);
    const off = toggle(d, d[0].key);
    expect(isDirty(off, loaded)).toBe(true);
    expect(lines(off)[0].enabled).toBe(false);
    expect(isDirty(toggle(off, d[0].key), loaded)).toBe(false);
    const s = draftFrom(saved);
    expect(isDirty(toggle(toggle(s, s[1].key), s[1].key), saved)).toBe(false);
  });
  it('a row saved as off switches on: its line is on, and its quality bar reads "nothing yet" instead of failing', () => {
    const s = draftFrom(saved);
    const on = toggle(s, s[1].key);
    expect(isDirty(on, saved)).toBe(true);
    expect(lines(on)[1]).toMatchObject({ folder: 'Powertrance', enabled: true });
    expect(readsOff(on[1])).toBe(false);
    expect(priorities(on)).toEqual(['1', '2']);
    expect(listSummary(on)).toBe('2 on · 4 tracks');
  });
  it('several rows: each switch is its own, Undo brings the saved file back', () => {
    const s = draftFrom(saved);
    const flipped = toggle(toggle(s, s[0].key), s[1].key);
    expect(lines(flipped).map((l) => l.enabled)).toEqual([false, true]);
    expect(priorities(flipped)).toEqual(['–', '1']);
    expect(listSummary(flipped)).toBe('1 on · 1 off · 0 tracks');
    expect(isDirty(undo(saved), saved)).toBe(false);
    const three = toggle(toggle(addRow(s, ADDED, at('N')), s[0].key), s[1].key);
    expect(lines(three).map((l) => l.enabled)).toEqual([false, true, true]);
  });
  it('shownFolders is the sent `shown` and nothing else', () => {
    const fs = [{ ...f('Hard_Bounce', 4, 0), shown: false }, f('Powertrance', 1, 2), { ...f('Bouncy', 5, 5), shown: true }];
    const p = { ...(MOVES as Extract<PreviewAnswer, { ok: true }>), folders: fs };
    expect(shownFolders(p).map((x) => x.folder)).toEqual(['Powertrance', 'Bouncy']);
  });
  it("a switched-off playlist keeps its files: the engine's `shown` leaves its folder out of what changes", () => {
    const fs = [{ ...f('Hard_Bounce', 4, 0), shown: false }, f('Powertrance', 1, 2), f('Bouncy', 5, 5)];
    const p = { ...(MOVES as Extract<PreviewAnswer, { ok: true }>), folders: fs };
    expect([...folderChanges(p)]).toEqual([['Powertrance', 1]]);
  });
});
