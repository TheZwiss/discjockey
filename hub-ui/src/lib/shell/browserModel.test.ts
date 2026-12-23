import { describe, expect, it } from 'vitest';
import { sidebarRows } from '../bridge/fake/library';
import type { Crate, Sidebar } from '../bridge/types';
import { parseHash } from '../router';
import {
  EDGE_TIP, HANDOFF, browserList, currentTarget, edgeValueText, filterText, fold, highlightOf, matchName, moveHighlight,
  rowByKey, rowId, searchTracksHref, sortTip, toggleClosed,
  LANDING_TEXT, addFavourite, dropFavourite, removeFavourite, stepFavourite, dropIndex, inDropZone, dropSpring, favouriteOf, favouriteRow, favouritesIn, focusAfterMenu, folderHref, menuFor,
  moveKey, nameParts, playCall, watchedFoldKey, type CollectionRow, type FolderRow, noMatch,
} from './browserModel';

type Bare = Parameters<typeof sidebarRows>;
/** A sidebar as the engine sends it: bare rows with what each says and offers (the fake's mirror of
 *  views.sidebar_rows), the pinned keys resolved. */
const sent = (watched: Bare[1] = [], pinned: string[] = [], playlists: Bare[0] = PLAYLISTS): Sidebar => {
  const { targets, ...rows } = sidebarRows(playlists, watched, LIBRARY_FOLDERS, pinned);
  return { todo: 3, all_tracks: 120, not_in_playlist: 4, limits_warning: false, ...rows,
    favourites: pinned.map((key) => ({ key, ...targets.get(key)! })) } as unknown as Sidebar;
};
const PLAYLISTS: Bare[0] = [
  { name: 'Peak_Time', ref: 'a', service: 'spotify', enabled: true, songs: 10 },
  { name: 'Hard_Bounce', ref: 'b', service: 'qobuz', enabled: true, songs: 7 },
  { name: 'acid_Nights', ref: 'c', service: 'spotify', enabled: false, songs: 2 },
  { name: 'Bouncy', ref: 'd', service: null, enabled: true, songs: 0 },
];
const LIBRARY_FOLDERS: Bare[2] = [{ path: 'Library/Old_Sets', name: 'Old_Sets', files: 5 },
  { path: 'Library/Bounce_Dumps', name: 'Bounce_Dumps', files: 3 }];
const side = sent();
const list = (o: Partial<{ query: string; az: boolean; closed: string[] }> = {}) =>
  browserList({ side, query: '', az: false, closed: [], ...o });

describe('browserList with a corrupt stored fold list', () => {
  it('treats a stored object or string as no folded sections', () => {
    for (const bad of [{ playlists: true }, 'playlists', 7, null]) {
      const l = list({ closed: bad as never });
      expect(l.sections.map((s) => s.open)).toEqual([true, true, true]);
    }
  });
});

describe('browserList without a filter', () => {
  it('lists the views, then Favourites, Playlists in playlists.txt order, then Folders', () => {
    const l = list();
    expect(l.views.map((v) => v.name)).toEqual(['All tracks', 'Not in a playlist']);
    expect(l.views.map((v) => v.href)).toEqual(['#/library', '#/library/not-in-playlist']);
    expect(l.sections.map((s) => [s.key, s.label, s.count])).toEqual([['favourites', 'Favourites', null],
      ['playlists', 'Playlists', 4], ['folders', 'Folders', null]]);
    expect(l.sections[0].rows).toEqual([]);   // empty: the column draws its landing row
    expect(l.sections[1].rows.map((r) => r.name)).toEqual(['Peak_Time', 'Hard_Bounce', 'acid_Nights', 'Bouncy']);
    expect(l.sections[2].rows.map((r) => r.name)).toEqual(['Old_Sets', 'Bounce_Dumps']);
    expect(l.handoff).toBeNull();
    expect(l.targets).toEqual([]);
  });

  it('keeps a switched-off playlist in place, dimmed and saying why as the engine sent it', () => {
    const off = list().sections[1].rows[2];
    expect(off).toMatchObject({ kind: 'playlist', enabled: false, dim: true, dim_text: 'switched off', state_text: null,
      tip_text: side.playlists[2].tip_text });
    expect(list().sections[1].rows[0]).toMatchObject({ dim: false, dim_text: null });
  });

  it('gives a playlist never read no count', () => {
    const never = sent([], [], [{ ...PLAYLISTS[0], songs: null }]);
    const r = browserList({ side: never, query: '', az: false, closed: [] }).sections[1].rows[0];
    expect(r.count).toBeNull();
  });

  it('hides Not in a playlist at 0 and sections with no rows', () => {
    const l = browserList({ side: { ...side, not_in_playlist: 0, library_folders: [] }, query: '', az: false, closed: [] });
    expect(l.views.map((v) => v.key)).toEqual(['view:all']);
    expect(l.sections.map((s) => s.key)).toEqual(['favourites', 'playlists']);
  });

  it('orders Playlists A–Z on request, ignoring case', () => {
    expect(list({ az: true }).sections[1].rows.map((r) => r.name)).toEqual(['acid_Nights', 'Bouncy', 'Hard_Bounce', 'Peak_Time']);
  });

  it('folds a section by its key, still with its head', () => {
    const s = list({ closed: ['playlists'] }).sections[1];
    expect(s).toMatchObject({ key: 'playlists', open: false, locked: false, count: 4 });
    expect(toggleClosed(['playlists'], 'playlists')).toEqual([]);
    expect(toggleClosed([], 'folders')).toEqual(['folders']);
  });

  it('gives a repeated ref its own key', () => {
    const twice = { ...side, playlists: [side.playlists[0], { ...side.playlists[0], name: 'Peak_Time_2' }] };
    const keys = browserList({ side: twice, query: '', az: false, closed: [] }).sections[1].rows.map((r) => r.key);
    expect(new Set(keys).size).toBe(2);
  });

  it('lists nothing before the sidebar is there, but the hand-off still works', () => {
    expect(browserList({ side: null, query: '', az: false, closed: [] }).sections).toEqual([]);
    expect(browserList({ side: null, query: 'x', az: false, closed: [] }).handoff?.text).toBe('x');
  });
});

describe('browserList while filtering', () => {
  it('matches a case-folded substring, each match once, views and Favourites aside, folded sections open', () => {
    const l = list({ query: 'BOU', closed: ['playlists', 'folders'] });
    expect(l.views).toEqual([]);
    expect(l.sections.map((s) => [s.key, s.open, s.locked, s.count])).toEqual([['playlists', true, true, null], ['folders', true, true, null]]);
    expect(l.sections[0].rows.map((r) => r.name)).toEqual(['Hard_Bounce', 'Bouncy']);
    expect(l.sections[1].rows.map((r) => r.name)).toEqual(['Bounce_Dumps']);
    expect(l.targets).toEqual(['playlist:b', 'playlist:d', 'folder:Library/Bounce_Dumps', HANDOFF]);
  });

  it('marks the matched letters', () => {
    const rows = list({ query: 'bou' }).sections[0].rows;
    expect(rows.map((r) => r.match)).toEqual([[5, 8], [0, 3]]);
    expect(matchName('Hard_Bounce', 'zzz')).toBe(false);
    expect(matchName('Hard_Bounce', '')).toBeNull();
  });

  it('trims the text and matches composed and decomposed letters alike', () => {
    expect(filterText('  Peak ')).toBe('peak');
    const nfd = 'Cafe\u0301';   // "Café" with a combining accent
    const l = browserList({ side: { ...side, playlists: [{ ...side.playlists[0], name: nfd }] }, query: 'café', az: false, closed: [] });
    expect(l.sections[0].rows).toHaveLength(1);
    expect(l.sections[0].rows[0].match).toEqual([0, 5]);   // the accent after the last letter is marked with it
  });

  it('folds accents as well as case, and marks the name\'s own letters', () => {
    expect(fold('Mötley Crüe')).toBe('motley crue');
    expect(fold('ÜBER')).toBe('uber');
    expect(matchName('Mötley_Edits', 'motley')).toEqual([0, 6]);
    expect(matchName('Das Über-Set', filterText('UBER'))).toEqual([4, 8]);
    expect(matchName('Über', filterText('ü'))).toEqual([0, 1]);
    const names = { ...side, playlists: [{ ...side.playlists[0], name: 'Mötley_Edits' }, { ...side.playlists[1], name: 'Über_Trax' }] };
    const found = (query: string) => browserList({ side: names, query, az: false, closed: [] }).sections[0]?.rows.map((r) => r.name);
    expect(found('motley')).toEqual(['Mötley_Edits']);
    expect(found('uber')).toEqual(['Über_Trax']);
  });

  it('takes text of spaces only as no filter: no hand-off, no targets', () => {
    const l = list({ query: '   ' });
    expect(l.handoff).toBeNull();
    expect(l.targets).toEqual([]);
    expect(l.views).toHaveLength(2);
  });

  it('lists the matches A–Z when Playlists is in A–Z order', () => {
    expect(list({ query: 'a' }).sections[0].rows.map((r) => r.name)).toEqual(['Peak_Time', 'Hard_Bounce', 'acid_Nights']);
    const l = list({ query: 'a', az: true });
    expect(l.sections[0].rows.map((r) => r.name)).toEqual(['acid_Nights', 'Hard_Bounce', 'Peak_Time']);
    expect(l.targets.slice(0, 3)).toEqual(['playlist:c', 'playlist:b', 'playlist:a']);
  });

  it('puts the hand-off last, with the text as typed (trimmed)', () => {
    const l = list({ query: ' Bou ' });
    expect(l.handoff).toMatchObject({ kind: 'handoff', text: 'Bou', href: '#/library?q=Bou',
      tip: "Search every track's title and artist for “Bou” (All tracks)" });
  });

  it('with no match leaves only the hand-off, which carries the highlight', () => {
    const l = list({ query: 'kaltf' });
    expect(l.sections).toEqual([]);
    expect(l.targets).toEqual([HANDOFF]);
    expect(highlightOf(l.targets, null)).toBe(HANDOFF);
  });
});

describe('the highlight', () => {
  const t = ['playlist:b', 'playlist:d', 'folder:x', HANDOFF];
  it('is the first match, or the current one while it still is a target', () => {
    expect(highlightOf(t, null)).toBe('playlist:b');
    expect(highlightOf(t, 'folder:x')).toBe('folder:x');
    expect(highlightOf(t, 'playlist:gone')).toBe('playlist:b');
    expect(highlightOf([], 'playlist:b')).toBeNull();
  });
  it('moves down to the hand-off and up to the first, held at both ends', () => {
    expect(moveHighlight(t, null, 1)).toBe('playlist:d');
    expect(moveHighlight(t, 'folder:x', 1)).toBe(HANDOFF);
    expect(moveHighlight(t, HANDOFF, 1)).toBe(HANDOFF);
    expect(moveHighlight(t, 'playlist:b', -1)).toBe('playlist:b');
    expect(moveHighlight([], null, 1)).toBeNull();
  });
  it('finds the row to open by its key', () => {
    const l = list({ query: 'bou' });
    expect(rowByKey(l, 'playlist:d')?.href).toBe('#/library/playlist/Bouncy');
    expect(rowByKey(l, HANDOFF)?.href).toBe('#/library?q=bou');
    expect(rowByKey(list(), 'view:all')?.href).toBe('#/library');
    expect(rowByKey(l, 'nope')).toBeNull();
  });
});

describe('the current row', () => {
  const pl = (name: string) => ({ kind: 'playlist' as const, name });
  it('follows the library route', () => {
    expect(currentTarget(side, undefined)).toBeNull();
    expect(currentTarget(side, { kind: 'all' })).toBe('view:all');
    expect(currentTarget(side, { kind: 'unlisted' })).toBe('view:unlisted');
    expect(currentTarget(side, pl('Hard_Bounce'))).toBe('playlist:b');
    expect(currentTarget(side, { kind: 'folder', path: 'Library/Old_Sets' })).toBe('folder:Library/Old_Sets');
    // an old link's name is no row: the page respells the address as the folder (router.respellLibrary), which is
    expect(currentTarget(side, pl('Old_Sets'))).toBeNull();
    expect(currentTarget(side, pl('hard_bounce'))).toBeNull(); // likewise a name spelled otherwise
    expect(currentTarget(side, { kind: 'folder', path: '/Volumes/Drive/Sets' })).toBe('folder:/Volumes/Drive/Sets');
    expect(currentTarget(side, pl('Gone'))).toBeNull();
    expect(currentTarget(null, pl('Hard_Bounce'))).toBeNull();
  });
  it('picks the playlist when a Library folder has the same name', () => {
    const both = { ...side, library_folders: [{ path: 'Library/Hard_Bounce', name: 'Hard_Bounce', files: 1 }] } as Sidebar;
    expect(currentTarget(both, pl('Hard_Bounce'))).toBe('playlist:b');
    expect(currentTarget(both, { kind: 'folder', path: 'Library/Hard_Bounce' })).toBe('folder:Library/Hard_Bounce');
  });
  it('puts the pill on the first line of a repeated ref, whose row has the plain key', () => {
    const twice = { ...side, playlists: [side.playlists[0], { ...side.playlists[0], name: 'Peak_Time_2' }] };
    const l = browserList({ side: twice, query: '', az: false, closed: [] }, currentTarget(twice, pl('Peak_Time')));
    const rows = l.sections[1].rows;
    expect(l.on).toBe(rows[0].key);
    expect(rows[1].key).not.toBe(rows[0].key);
  });
  it('puts the pill on the topmost shown row: the favourite, else its own row below', () => {
    const fav = sent([], ['playlist:b']);
    const at = (closed: string[]) => browserList({ side: fav, query: '', az: false, closed }, 'playlist:b').on;
    expect(at([])).toBe('fav:playlist:b');
    expect(at(['favourites'])).toBe('playlist:b');
    expect(at(['favourites', 'playlists'])).toBeNull();
    expect(browserList({ side: fav, query: '', az: false, closed: [] }, 'view:all').on).toBe('view:all');
  });
});

describe('ids and words', () => {
  it('gives each row an id of its own, whatever its key holds', () => {
    expect(rowId('pl:abc')).toBe('bc-pl.3a.abc');
    expect(rowId('fo:Old Sets')).toBe('bc-fo.3a.Old.20.Sets');
    expect(rowId('handoff')).toBe('bc-handoff');
    expect(new Set(['fo:a b', 'fo:a_b', 'fo:a.b', 'fo:a.20.b'].map(rowId)).size).toBe(4);
  });
  it('the edge names no number and says its width', () => {
    expect(EDGE_TIP).toBe('Drag to resize · double-click to reset');
    expect(edgeValueText(312)).toBe('312 px');
  });
  it('the sort toggle names the order and the click', () => {
    expect(sortTip(false)).toBe('Order: download priority (change it on the Playlists page) · click for A–Z');
    expect(sortTip(true)).toBe('Order: A–Z · click for download priority');
  });
  it('the hand-off link round-trips odd text through the route', () => {
    const text = 'a&b ?=#% “x”';
    expect(parseHash(searchTracksHref(text))).toMatchObject({ name: 'library', params: {} });
    expect(parseHash(searchTracksHref(text)).query.get('q')).toBe(text);
  });
});

// ---------- step B: watched folders with crates, Favourites, the menu, the drag ----------
const RB = '/Users/you/Music/Rekordbox Library';
const crate = (path: string, label: string, files: number, o: Partial<Crate> = {}): Crate => ({
  path: `${RB}/${path}`, label, name: path.split('/').pop()!, tip: `Rekordbox Library › ${path.split('/').join(' › ')}`,
  files, hidden: false, has_crates: false, search_words: '', ...o });
const rekordbox: Bare[1][number] = { path: RB, name: 'Rekordbox Library', place: '~/Music/Rekordbox Library', files: 1240,
  state: 'here', too_many: false, crate_count: 4, crates: [
    crate('Old Sets/Bounce', 'Bounce · Old Sets', 4), crate('Edits', 'Edits', 3, { hidden: true }),
    crate('DJ/Hardtechno', 'Hardtechno', 9, { has_crates: true }), crate('DJ/Hardtechno/2019', 'Hardtechno › 2019', 4)] };
const albums: Bare[1][number] = { path: '/Volumes/Example Drive/Albums', name: 'Albums', place: 'Example Drive › Albums',
  files: 312, state: 'here', too_many: true, crate_count: 30, crates: Array.from({ length: 30 }, (_, i) => ({
    path: `/Volumes/Example Drive/Albums/A/Album ${i + 1}`, label: `Album ${i + 1}`, name: `Album ${i + 1}`,
    tip: `Albums › A › Album ${i + 1}`, files: 1, hidden: true, has_crates: false, search_words: 'A' })) };
const VINYL = '/Volumes/Vinyl Drive/Vinyl Rips';
const vinyl: Bare[1][number] = { path: VINYL, name: 'Vinyl Rips', place: 'Vinyl Drive › Vinyl Rips', files: 6,
  state: 'offline', too_many: false, crate_count: 0, crates: [] };
const WATCHED = [albums, rekordbox, vinyl];
const full = sent(WATCHED);
const folders = (o: Partial<{ query: string; closed: string[]; shown: Record<string, boolean> }> = {}) => {
  const l = browserList({ side: full, query: '', az: false, closed: [], ...o });
  return l.sections.find((x) => x.key === 'folders')!.rows as FolderRow[];
};

describe('watched folders and their crates', () => {
  it('lists each watched folder, its shown crates indented under it, then the Library folders', () => {
    expect(folders().map((r) => [r.name, r.indent, r.lead])).toEqual([
      ['Albums', false, 'folder'],
      ['Rekordbox Library', false, 'folder'],
      ['Bounce · Old Sets', true, 'none'], ['Hardtechno', true, 'none'],
      ['Hardtechno › 2019', true, 'none'],
      ['Vinyl Rips', false, 'warn'],
      ['Old_Sets', false, 'folder'], ['Bounce_Dumps', false, 'folder']]);
  });
  it('gives a chevron only to a folder whose crates show; too many is one row without one', () => {
    const rows = folders();
    expect(rows.find((r) => r.name === 'Rekordbox Library')!.fold).toEqual({ key: watchedFoldKey(RB), open: true });
    expect(rows.find((r) => r.name === 'Albums')!.fold).toBeNull();
    expect(rows.find((r) => r.name === 'Vinyl Rips')!.fold).toBeNull();
  });
  it('shows a crate switched on under a folder with too many', () => {
    const on = { ...albums, crates: albums.crates.map((c, i) => (i === 3 ? { ...c, hidden: false } : c)) };
    const l = browserList({ side: sent([on]), query: '', az: false, closed: [] });
    const rows = l.sections.find((x) => x.key === 'folders')!.rows as FolderRow[];
    expect(rows.slice(0, 2).map((r) => r.name)).toEqual(['Albums', 'Album 4']);
    expect(rows[0].fold?.open).toBe(true);
  });
  it('folds a watched folder by its chevron: its crates go, it stays', () => {
    const rows = folders({ closed: [watchedFoldKey(RB)] });
    expect(rows.filter((r) => r.indent)).toEqual([]);
    expect(rows.find((r) => r.name === 'Rekordbox Library')!.fold?.open).toBe(false);
  });
  it('hides a crate at once while its switch is being saved', () => {
    const rows = folders({ shown: { [`${RB}/DJ/Hardtechno`]: false, [`${RB}/Edits`]: true } });
    expect(rows.filter((r) => r.indent).map((r) => r.name)).toEqual(['Bounce · Old Sets', 'Edits', 'Hardtechno › 2019']);
  });
  it('aligns the chevrons: the widest count of a folder with one, in digits', () => {
    expect(browserList({ side: full, query: '', az: false, closed: [] }).countCh).toBe('1,240'.length);
  });
  it('links an import folder and a crate by path, a Library folder by name', () => {
    const rows = folders();
    expect(rows.find((r) => r.name === 'Hardtechno')!.href).toBe(`#/library/folder/${encodeURIComponent(`${RB}/DJ/Hardtechno`)}`);
    expect(rows.find((r) => r.name === 'Old_Sets')!.href).toBe('#/library/folder/Library%2FOld_Sets');
    expect(folderHref('Library/Old_Sets')).toBe('#/library/folder/Library%2FOld_Sets');
    expect(parseHash(folderHref(`${RB}/DJ/Hardtechno`)).params.folder).toBe(`${RB}/DJ/Hardtechno`);
  });
  it('says on each folder row what the engine sent with its collection', () => {
    const rows = folders();
    const row = (n: string) => rows.find((r) => r.name === n)!;
    expect(row('Rekordbox Library')).toMatchObject({ tip_text: full.watched[1].tip_text, state_text: null, dim: false });
    expect(row('Hardtechno')).toMatchObject({ tip_text: full.watched[1].crates[2].tip_text, state_text: null });
    expect(row('Old_Sets').tip_text).toBe(full.library_folders[0].tip_text);
    expect(row('Vinyl Rips')).toMatchObject({ tip_text: full.watched[2].tip_text, state_text: 'Offline: connect the drive' });
  });
  it('says a crate is away with its watched folder, without a lead of its own', () => {
    const gone = sent([{ ...rekordbox, state: 'folder_missing' }]);
    const rows = browserList({ side: gone, query: '', az: false, closed: [] }).sections.find((x) => x.key === 'folders')!.rows;
    expect(rows.slice(0, 2).map((r) => [r.name, r.lead, r.state_text])).toEqual([
      ['Rekordbox Library', 'warn', 'Folder not found'], ['Bounce · Old Sets', 'none', 'Folder not found']]);
  });
});

describe('the filter over crates', () => {
  it('finds hidden crates and those of a folder with too many, under their watched folder as context', () => {
    const rows = folders({ query: 'album 1' });
    expect(rows.slice(0, 3).map((r) => [r.name, r.context])).toEqual([['Albums', true], ['Album 1', false], ['Album 10', false]]);
    expect(rows[1].tip_text).toBe(full.watched[0].crates[0].tip_text);
    const edits = folders({ query: 'edits' });
    expect(edits.map((r) => [r.name, r.context, r.crate?.hidden ?? null])).toEqual([['Rekordbox Library', true, null], ['Edits', false, true]]);
    expect(edits[1].tip_text).toContain('\nHidden from the sidebar: Settings brings it back');
  });
  it('never makes a context row a target; a watched folder whose own name matches is one', () => {
    const l = browserList({ side: full, query: 'edits', az: false, closed: [] });
    expect(l.targets).toEqual([`folder:${RB}/Edits`, HANDOFF]);
    const own = browserList({ side: full, query: 'rekordbox', az: false, closed: [watchedFoldKey(RB)] });
    expect(own.targets).toEqual([`folder:${RB}`, HANDOFF]);
  });
  it('matches the label as shown and marks it there', () => {
    const rows = folders({ query: 'old sets' });
    expect(rows.map((r) => [r.name, r.match])).toEqual([['Rekordbox Library', null], ['Bounce · Old Sets', [9, 17]]]);
  });
});

describe('a name in pieces', () => {
  it('makes only the separators quiet, and the match bold', () => {
    expect(nameParts('Hardtechno › 2019', null)).toEqual([{ text: 'Hardtechno' }, { text: ' › ', sep: true }, { text: '2019' }]);
    expect(nameParts('Bounce · Old Sets', [0, 3])).toEqual([{ text: 'Bou', hl: true }, { text: 'nce' },
      { text: ' · ', sep: true }, { text: 'Old Sets' }]);
    expect(nameParts('Peak_Time', null)).toEqual([{ text: 'Peak_Time' }]);
    expect(nameParts('a › b', [0, 5]).map((p) => [p.text, !!p.sep, !!p.hl])).toEqual([['a', false, true], [' › ', true, true], ['b', false, true]]);
  });
});

describe('Favourites', () => {
  const favs = sent(WATCHED, ['playlist:b', `folder:${RB}/DJ/Hardtechno`, `folder:${VINYL}`]);
  it('lists them in the stored order, a pinned crate with the folder outline, an away one with the "!"', () => {
    const rows = browserList({ side: favs, query: '', az: false, closed: [] }).sections[0].rows;
    expect(rows.map((r) => [r.key, r.target, r.lead, r.indent, r.count])).toEqual([
      ['fav:playlist:b', 'playlist:b', 'service', false, 7],
      [`fav:folder:${RB}/DJ/Hardtechno`, `folder:${RB}/DJ/Hardtechno`, 'folder', false, 9],
      [`fav:folder:${VINYL}`, `folder:${VINYL}`, 'warn', false, 6]]);
    expect(rows.map((r) => [r.tip_text, r.state_text, r.dim_text]))
      .toEqual(favs.favourites.map((f) => [f.tip_text, f.state_text, f.dim_text]));
    expect(rows[0].href).toBe('#/library/playlist/Hard_Bounce');
  });
  it('steps aside while filtering', () => {
    expect(browserList({ side: favs, query: 'hard', az: false, closed: [] }).sections.map((x) => x.key))
      .toEqual(['playlists', 'folders']);
  });
  it('shows a saved order at once, made from the sidebar\'s rows where it has no favourite yet', () => {
    const keys = [`folder:${RB}/DJ/Hardtechno/2019`, 'playlist:b', 'playlist:a', 'folder:Library/Old_Sets', 'folder:/gone'];
    expect(favouritesIn(favs, keys).map((f) => [f.key, f.name, f.count, f.state])).toEqual([
      [`folder:${RB}/DJ/Hardtechno/2019`, 'Hardtechno › 2019', 4, 'here'], ['playlist:b', 'Hard_Bounce', 7, 'here'],
      ['playlist:a', 'Peak_Time', 10, 'here'], ['folder:Library/Old_Sets', 'Old_Sets', 5, 'here']]);
    expect(favouritesIn(favs, null)).toBe(favs.favourites);
    expect(favouriteOf(full, 'view:all')).toBeNull();
  });
  it('makes a pin not read back yet as the engine then sends it, but for a hidden crate\'s "Hidden" line', () => {
    const crates = full.watched.flatMap((w) => w.crates);
    for (const r of [...full.playlists, ...full.library_folders, ...full.watched, ...crates]) {
      const [engine] = sent(WATCHED, [r.target]).favourites;
      const hidden = 'hidden' in r && r.hidden;
      expect(favouriteOf(full, r.target), r.target).toEqual(hidden ? { ...engine, tip_text: r.tip_text } : engine);
    }
  });
  it('lets a hidden crate\'s favourite go with its folder, like its row in the filter', () => {
    const [, filtered] = folders({ query: 'edits' });
    const fav = favouriteRow(favouriteOf(full, `folder:${RB}/Edits`)!) as FolderRow;
    expect([fav.crate, fav.around]).toEqual([filtered.crate, filtered.around]);
    expect(fav.crate).toEqual({ hidden: true });
    expect(menuFor(fav, null).map((m) => m.action)).toEqual(['open', 'play', 'fav-remove', 'finder']);
    const shown = favouriteRow(favouriteOf(full, `folder:${RB}/DJ/Hardtechno`)!) as FolderRow;
    expect(shown.crate).toBeNull();
  });
  it('makes the full sidebar\'s shortcuts from the same rows', () => {
    const r = favouriteRow(favs.favourites[0]);
    expect(r).toMatchObject({ name: 'Hard_Bounce', href: '#/library/playlist/Hard_Bounce', lead: 'service' });
  });
  it('has its landing row\'s words', () => {
    expect(LANDING_TEXT).toBe('Drag a playlist or folder here');
  });
});

describe('the drag', () => {
  it('moves a key to its new place, or puts a new one in, held to the ends', () => {
    expect(moveKey(['a', 'b', 'c', 'd'], 'c', 1)).toEqual(['a', 'c', 'b', 'd']);
    expect(moveKey(['a', 'b', 'c'], 'a', 9)).toEqual(['b', 'c', 'a']);
    expect(moveKey(['a', 'b'], 'x', 1)).toEqual(['a', 'x', 'b']);
    expect(moveKey([], 'x', -3)).toEqual(['x']);
  });
  it('lands below every row whose middle is above the pointer', () => {
    expect(dropIndex([15, 47, 79], 10)).toBe(0);
    expect(dropIndex([15, 47, 79], 50)).toBe(2);
    expect(dropIndex([15, 47, 79], 200)).toBe(3);
  });
  it('counts a drop only inside the zone, a favourite lifted out of it included', () => {
    const zone: [number, number] = [20, 100];
    expect(inDropZone(20, zone) && inDropZone(60, zone) && inDropZone(100, zone)).toBe(true);
    expect(inDropZone(19, zone)).toBe(false);
    expect(inDropZone(101, zone)).toBe(false);
  });
  it('settles on a critically damped spring: no overshoot, about 0.4 s for a row', () => {
    const s = dropSpring(32);
    const pts = s.easing.replace(/^linear\(|\)$/g, '').split(', ').map(Number);
    expect(pts[0]).toBe(0);
    expect(pts.at(-1)).toBe(1);
    expect(pts.every((p, i) => i === 0 || p >= pts[i - 1])).toBe(true);
    expect(pts.every((p) => p <= 1)).toBe(true);
    expect(s.duration).toBeGreaterThan(250);
    expect(s.duration).toBeLessThan(500);
    expect(dropSpring(0).duration).toBeGreaterThanOrEqual(120);
  });
});

describe('a change of the Favourites', () => {
  const keys = ['a', 'b', 'c'];
  it('⌥↑ ⌥↓ move one place, and nothing past an end', () => {
    expect(stepFavourite(keys, 'a', 1)).toEqual({ op: 'move', key: 'a', to: 2, shown: ['b', 'a', 'c'] });
    expect(stepFavourite(['b', 'a', 'c'], 'a', 1)).toEqual({ op: 'move', key: 'a', to: 3, shown: ['b', 'c', 'a'] });
    expect(stepFavourite(keys, 'c', -1)).toEqual({ op: 'move', key: 'c', to: 2, shown: ['a', 'c', 'b'] });
    expect([stepFavourite(keys, 'a', -1), stepFavourite(keys, 'c', 1), stepFavourite(keys, 'x', 1)]).toEqual([null, null, null]);
  });
  it('a drop inside moves to the place counted from 1; where the row already lies it is nothing', () => {
    expect(dropFavourite(keys, 'c', 0, true)).toEqual({ op: 'move', key: 'c', to: 1, shown: ['c', 'a', 'b'] });
    expect(dropFavourite(keys, 'a', 9, true)).toEqual({ op: 'move', key: 'a', to: 3, shown: ['b', 'c', 'a'] });
    expect(dropFavourite(keys, 'b', 1, true)).toBeNull();
    expect(dropFavourite(keys, 'b', 1, false)).toBeNull();
  });
  it('a drop from outside adds at its place, and moves a collection that is a favourite already', () => {
    expect(dropFavourite(keys, 'x', 1, false)).toEqual({ op: 'add', key: 'x', to: 2, shown: ['a', 'x', 'b', 'c'] });
    expect(dropFavourite(keys, 'x', 3, false)).toEqual({ op: 'add', key: 'x', to: 4, shown: ['a', 'b', 'c', 'x'] });
    expect(dropFavourite([], 'x', 0, false)).toEqual({ op: 'add', key: 'x', to: 1, shown: ['x'] });
    expect(dropFavourite(keys, 'c', 0, false)).toEqual({ op: 'add', key: 'c', to: 1, shown: ['c', 'a', 'b'] });
  });
  it('the menu adds at the end without a place, and removes', () => {
    expect(addFavourite(keys, 'x')).toEqual({ op: 'add', key: 'x', shown: ['a', 'b', 'c', 'x'] });
    expect(removeFavourite(keys, 'b')).toEqual({ op: 'remove', key: 'b', shown: ['a', 'c'] });
  });
});

describe('the right-click menu', () => {
  const l = browserList({ side: full, query: '', az: false, closed: [] });
  const fo = l.sections.find((x) => x.key === 'folders')!.rows;
  const byName = (n: string) => fo.find((r) => r.name === n)! as CollectionRow;
  const pl = l.sections.find((x) => x.key === 'playlists')!.rows[1];
  const words = (r: CollectionRow, pending: string[] | null = null) => menuFor(r, pending).map((m) => m.label);
  it('offers Open, Play, the favourite, Hide on a crate and Show in Finder where it can', () => {
    expect(words(pl)).toEqual(['Open', 'Play', 'Add to favourites', 'Show in Finder']);
    expect(words(pl, ['playlist:b'])).toEqual(['Open', 'Play', 'Remove from favourites', 'Show in Finder']);
    expect(words(byName('Hardtechno'))).toEqual(['Open', 'Play', 'Add to favourites', 'Hide from sidebar', 'Show in Finder']);
    expect(menuFor(byName('Hardtechno'), null).find((m) => m.action === 'hide')!.note).toBe('Settings brings it back');
    expect(words(byName('Rekordbox Library'))).toEqual(['Open', 'Play', 'Add to favourites', 'Show in Finder']);
    expect(words(byName('Old_Sets'))).toEqual(['Open', 'Play', 'Add to favourites', 'Show in Finder']);
    expect(menuFor(l.views[0], null).map((m) => m.label)).toEqual(['Open', 'Play']);
  });
  it('offers Show in sidebar on a hidden crate the filter found, and no Hide on a favourite', () => {
    const edits = folders({ query: 'edits' })[1];
    expect(words(edits)).toEqual(['Open', 'Play', 'Add to favourites', 'Show in sidebar', 'Show in Finder']);
    const fav = favouriteRow(favouriteOf(full, `folder:${RB}/DJ/Hardtechno`)!);
    expect(words(fav)).toEqual(['Open', 'Play', 'Remove from favourites', 'Show in Finder']);
    const away = favouriteRow(favouriteOf(full, `folder:${VINYL}`)!);
    expect(words(away)).toEqual(['Open', 'Play', 'Remove from favourites']); // nothing to show while away
  });
  it('takes Add or Remove from the row as sent, and from an order saved a moment ago while there is one', () => {
    const favs = sent(WATCHED, ['playlist:b']);
    const l = browserList({ side: favs, query: '', az: false, closed: [] });
    const below = l.sections.find((x) => x.key === 'playlists')!.rows.find((r) => r.target === 'playlist:b')!;
    expect(words(below)[2]).toBe('Remove from favourites');
    expect(words(below, [])[2]).toBe('Add to favourites');
    expect(words(pl, ['playlist:b'])[2]).toBe('Remove from favourites');
  });
  it('offers no Open in Sync\'s column, where nothing leads to Library, and the rest as in Library', () => {
    for (const r of [pl, byName('Hardtechno'), byName('Old_Sets'), favouriteRow(favouriteOf(full, 'playlist:b')!)]) {
      expect(menuFor(r, null, true)).toEqual(menuFor(r, null).filter((m) => m.action !== 'open'));
      expect(menuFor(r, null, true).map((m) => m.action)).not.toContain('open');
    }
  });
  it('sends the focus to the row the menu acted on, else the collection\'s other row, else the folders around it', () => {
    const fav = favouriteRow(favouriteOf(full, `folder:${RB}/DJ/Hardtechno/2019`)!);
    const [own, parent, watched] = [`folder:${RB}/DJ/Hardtechno/2019`, `folder:${RB}/DJ/Hardtechno`, `folder:${RB}`];
    expect(focusAfterMenu(fav)).toEqual([`fav:${own}`, own, parent, watched]);
    expect(focusAfterMenu(byName('Hardtechno › 2019'))).toEqual([own, own, parent, watched]);
    expect(focusAfterMenu(favouriteRow(favouriteOf(full, 'playlist:b')!))).toEqual(['fav:playlist:b', 'playlist:b']);
    expect(focusAfterMenu(l.views[0])).toEqual(['view:all', 'view:all']);
  });
  it('offers no Show in Finder for a playlist without a folder yet', () => {
    expect(words({ ...pl, reveal_path: null })).toEqual(['Open', 'Play', 'Add to favourites']);
  });
  it('plays a row\'s own view and shows in Finder the folder sent with it', () => {
    expect(playCall(pl)).toEqual({ view: 'playlist', key: 'Hard_Bounce' });
    expect(playCall(byName('Hardtechno'))).toEqual({ view: 'folder', key: `${RB}/DJ/Hardtechno` });
    expect(playCall(l.views[1])).toEqual({ view: 'unlisted', key: null });
    expect([pl, byName('Old_Sets'), byName('Hardtechno'), byName('Rekordbox Library')].map((r) => r.reveal_path))
      .toEqual(['Library/Hard_Bounce', 'Library/Old_Sets', `${RB}/DJ/Hardtechno`, RB]);
  });
});

describe('Sync\'s column: every row a switch, nothing leads to Library (issue 37)', () => {
  const sync = (query = '') => browserList({ side: full, query, az: false, closed: [], switching: true });
  it('leaves out the two views; the sections stay as Library has them', () => {
    const l = sync();
    expect(l.views).toEqual([]);
    expect(l.sections.map((s) => s.key)).toEqual(browserList({ side: full, query: '', az: false, closed: [] })
      .sections.map((s) => s.key));
    expect(l.none).toBeNull();
  });
  it('the filter finds switches: no hand-off, and a line when nothing matches', () => {
    const l = sync('hardtechno');
    expect(l.handoff).toBeNull();
    expect(l.targets).not.toContain(HANDOFF);
    expect(l.targets.length).toBeGreaterThan(0);
    const none = sync('zzz');
    expect([none.sections.length, none.targets.length, none.handoff]).toEqual([0, 0, null]);
    expect(none.none).toBe(noMatch('zzz'));
    expect(noMatch(' zzz ')).toBe('No playlist or folder called “zzz”');
    expect(browserList({ side: full, query: 'zzz', az: false, closed: [] }).none).toBeNull();   // Library: the hand-off
  });
  it('gives a row the folders around it as sent: a crate\'s, and none on a watched or a Library folder', () => {
    const rows = sync().sections.find((x) => x.key === 'folders')!.rows as FolderRow[];
    const around = (name: string) => rows.find((r) => r.name === name)!.around;
    expect(around('Hardtechno › 2019')).toEqual([{ target: `folder:${RB}`, name: 'Rekordbox Library' },
      { target: `folder:${RB}/DJ/Hardtechno`, name: 'Hardtechno' }]);
    expect([around('Rekordbox Library'), around('Old_Sets')]).toEqual([[], []]);
    const pinned = favouriteRow(favouriteOf(full, `folder:${RB}/DJ/Hardtechno/2019`)!) as FolderRow;
    expect(pinned.around).toEqual(around('Hardtechno › 2019'));
  });
});
