// The fake's records, crates, Favourites and views must follow the engine's rules (discjockey/hub/views.py,
// api.py; plan library stage 5, I4, D8–D12, D15). The pure rules first, then the scenarios the browser is built on.
import { describe, expect, it } from 'vitest';
import { createFakeBridge, pageScenarios, SCENARIOS } from './bridge';
import type { Quality } from '../types';
import { fileStateText, qualityOf } from './data';
import { cratesOf, placeWords, trackWords } from './library';

const fake = (scenario: string) => createFakeBridge(scenario, { speed: 200 });
const must = <T extends { ok: boolean }>(r: T): Extract<T, { ok: true }> => {
  if (!r.ok) throw new Error(JSON.stringify(r));
  return r as Extract<T, { ok: true }>;
};
const REKORDBOX = '/Users/you/Music/Rekordbox Library';
const ALBUMS = '/Volumes/Example Drive/Albums';

describe('the words of a song\'s file (views.track_words)', () => {
  const words = (quality: Quality, quality_label: string, sound_checked = true) => trackWords({ path: null, place: null,
    playlists: null, source_url: null, source_how: null, quality, quality_label, sound_checked, file_state: 'here' })
    .quality_text;
  it('say what the quality badge means without repeating it, or that the sound is not checked yet', () => {
    expect(words('good_lossy', '20.1 kHz')).toBe('lossy, hard to hear');
    expect(words('good_lossy', 'LOSSY')).toBe('hard to hear');
    expect(words('lossless', 'LOSSLESS')).toBe('verified lossless');
    expect(words('weak', '16.0 kHz')).toBe('lossy, audible');
    expect(words('fake', 'FAKE')).toBe('fake lossless');
    expect(words('lossless', 'LOSSLESS', false)).toBe('sound not checked yet');
    expect(words('good_lossy', 'LOSSY', false)).toBe('sound not checked yet');
  });
  it('say why a file isn\'t there, and nothing for a file that is or a song without one', () => {
    expect(fileStateText('here')).toBeNull();
    expect(fileStateText('no_file')).toBeNull();
    expect(fileStateText('offline')).toBe('Offline: connect the drive');
    expect(fileStateText('folder_missing')).toBe('Folder not found');
    expect(fileStateText('file_missing')).toBe("This file isn't there any more.");
  });
});

describe('crates (views.crates, D8)', () => {
  const W = '/Volumes/Drive/Sets';
  it('a crate is a folder holding a file; wrapper folders and the watched folder itself get none', () => {
    const r = cratesOf([`${W}/loose.wav`, `${W}/Wrap/Inner/a.wav`, `${W}/Wrap/Inner/b.wav`, `${W}/Hard/c.wav`], [W], {});
    expect(r[W].crates.map((c) => [c.label, c.files, c.tip])).toEqual([
      ['Hard', 1, 'Sets › Hard'], ['Inner', 2, 'Sets › Wrap › Inner']]);
    expect(r[W]).toMatchObject({ too_many: false, crate_count: 2 });
  });
  it('a crate in a crate is labelled "Parent › Child", counts files below it and marks its parent', () => {
    const r = cratesOf([`${W}/Hard/a.wav`, `${W}/Hard/2019/b.wav`, `${W}/Hard/2019/c.wav`], [W], {});
    expect(r[W].crates).toMatchObject([
      { label: 'Hard', files: 3, has_crates: true }, { label: 'Hard › 2019', name: '2019', files: 2, has_crates: false }]);
  });
  it('two crates of one name (case ignored) say where they are, hidden or not', () => {
    const r = cratesOf([`${W}/Bounce/a.wav`, `${W}/Old/bounce/b.wav`], [W], { [`${W}/Old/bounce`]: false });
    expect(r[W].crates.map((c) => [c.label, c.hidden])).toEqual([['bounce · Old', true], ['Bounce · Sets', false]]);
  });
  it('numbers sort as numbers', () => {
    const r = cratesOf([`${W}/Set 10/a.wav`, `${W}/Set 2/a.wav`, `${W}/set 1/a.wav`], [W], {});
    expect(r[W].crates.map((c) => c.label)).toEqual(['set 1', 'Set 2', 'Set 10']);
  });
  it('more than 25 crates start hidden; a switch beats the default either way', () => {
    const files = Array.from({ length: 26 }, (_, i) => `${W}/Album ${i}/a.wav`);
    const many = cratesOf(files, [W], { [`${W}/Album 3`]: true })[W];
    expect(many.too_many).toBe(true);
    expect(many.crates.filter((c) => !c.hidden).map((c) => c.label)).toEqual(['Album 3']);
    const few = cratesOf(files.slice(0, 25), [W], { [`${W}/Album 3`]: false })[W];
    expect(few.too_many).toBe(false);
    expect(few.crates.filter((c) => c.hidden).map((c) => c.label)).toEqual(['Album 3']);
  });
  it('a file under two watched folders belongs to the deeper one', () => {
    const r = cratesOf([`${W}/Deep/Crate/a.wav`], [W, `${W}/Deep`], {});
    expect(r[W].crate_count).toBe(0);
    expect(r[`${W}/Deep`].crates.map((c) => c.label)).toEqual(['Crate']);
  });
  it('a file lying directly in the deeper one makes it no crate of the outer one, which still counts it', () => {
    const r = cratesOf([`${W}/Mix/a.wav`, `${W}/Mix/Deep/b.wav`], [W, `${W}/Mix/Deep`], {});
    expect(r[W].crates.map((c) => [c.label, c.files])).toEqual([['Mix', 2]]);
    expect(r[`${W}/Mix/Deep`].crate_count).toBe(0);
  });
});

describe('placeWords (views.place)', () => {
  it('says the home folder as ~ and a drive by its name first', () => {
    expect(placeWords('/Users/you')).toBe('~');
    expect(placeWords('/Users/you/Music/Old')).toBe('~/Music/Old');
    expect(placeWords('/Volumes/Example Drive/Music/Old')).toBe('Example Drive › Music/Old');
    expect(placeWords('/Volumes/Example Drive')).toBe('Example Drive');
    expect(placeWords('/opt/music')).toBe('/opt/music');
  });
});

describe('library:crates', () => {
  const f = fake('library:crates');
  it('lists the watched folders by name, each with its place, state and crates', async () => {
    const side = must(await f.sidebar());
    expect(side.watched.map((w) => [w.name, w.place, w.state, w.too_many, w.crate_count])).toEqual([
      ['Albums', 'Example Drive › Albums', 'here', true, 312],
      ['Rekordbox Library', '~/Music/Rekordbox Library', 'here', false, 6],
      ['Vinyl Rips', 'Vinyl Drive › Vinyl Rips', 'offline', false, 2]]);
    const rb = side.watched[1];
    expect(rb.files).toBe(31);
    expect(rb.crates.map((c) => [c.label, c.files, c.hidden, c.has_crates])).toEqual([
      ['Bounce · Old Sets', 4, false, false], ['Bounce · Rekordbox Library', 6, false, false], ['Edits', 3, true, false],
      ['Hardtechno', 9, false, true], ['Hardtechno › 2019', 4, false, false], ['Peak Time', 7, false, false]]);
    expect(rb.crates.find((c) => c.name === '2019')!.tip).toBe('Rekordbox Library › Hardtechno › 2019');
  });
  it('Albums has 312 album folders, all hidden because there are too many', async () => {
    const albums = must(await f.sidebar()).watched[0];
    expect(albums.crates).toHaveLength(312);
    expect(albums.crates.every((c) => c.hidden && c.files === 1)).toBe(true);
    expect(new Set(albums.crates.map((c) => c.label)).size).toBe(312);
  });
  it('Settings gets the same crates and too_many in watched_folders()', async () => {
    const rows = must(await f.watched_folders()).folders;
    expect(rows.map((r) => [r.name, r.state, r.crates.length, r.too_many])).toEqual([
      ['Library', 'online', 0, false], ['Rekordbox Library', 'online', 6, false], ['Albums', 'online', 312, true],
      ['Vinyl Rips', 'offline', 2, false]]);
  });
  it('each row says what it offers: the favourite mark, Show in Finder, the folders around a crate', async () => {
    const side = must(await f.sidebar());
    const rows = [...side.playlists, ...side.library_folders, ...side.watched, ...side.watched.flatMap((w) => w.crates)];
    expect(rows.filter((r) => r.favourite).map((r) => r.target).sort()).toEqual(side.favourites.map((x) => x.key).sort());
    const [albums, rb, vinyl] = side.watched;
    const deep = rb.crates.find((c) => c.name === '2019')!;
    expect(deep.around).toEqual([{ target: `folder:${rb.path}`, name: 'Rekordbox Library' },
      { target: `folder:${rb.path}/Hardtechno`, name: 'Hardtechno' }]);
    expect([rb.reveal_path, deep.reveal_path]).toEqual([rb.path, deep.path]);
    expect([vinyl.reveal_path, ...vinyl.crates.map((c) => c.reveal_path)]).toEqual([null, null, null]);
    expect([deep.search_words, albums.crates[0].search_words]).toEqual(['Hardtechno', '']);
  });
  it('a playlist with no file in Library/ has no folder to show yet', async () => {
    // Hard_Techno was never read, Qobuz_Picks' one song sits in another folder
    expect(must(await f.sidebar()).playlists.filter((p) => p.reveal_path === null).map((p) => p.name))
      .toEqual(['Hard_Techno', 'Qobuz_Picks']);
  });
  it('the Library folder no playlist uses is listed beside Old_Sets', async () => {
    expect(must(await f.sidebar()).library_folders).toMatchObject([
      { path: 'Library/Elsewhere', name: 'Elsewhere', files: 3 },   // files moved there by hand: counted where they sit
      { path: 'Library/Old_Hardstyle', name: 'Old_Hardstyle', files: 4 }, { path: 'Library/Old_Sets', name: 'Old_Sets', files: 2 }]);
  });
  it('every count in the browser is the length of the rows of the view it opens', async () => {
    const side = must(await f.sidebar());
    const len = async (view: 'playlist' | 'folder', key: string) => must(await f.library(view, key, '', 'all', null)).rows.length;
    expect(side.all_tracks).toBe(must(await f.library('all', null, '', 'all', null)).rows.length);
    expect(side.not_in_playlist).toBe(must(await f.library('unlisted', null, '', 'all', null)).rows.length);
    for (const p of side.playlists) if (p.songs !== null) expect(p.songs).toBe(await len('playlist', p.name));
    for (const l of side.library_folders) expect(l.files).toBe(await len('folder', l.path));
    for (const w of side.watched) {
      expect(w.files).toBe(await len('folder', w.path));
      for (const c of w.crates) expect(c.files).toBe(await len('folder', c.path));
    }
  }, 20_000);  // one read per view of the browser: 2.5 s alone, past the default 5 s beside the whole suite
  it('has four Favourites in the stored order, resolved', async () => {
    const side = must(await f.sidebar());
    expect(side.favourites.map((x) => [x.kind, x.name, x.state])).toEqual([
      ['playlist', 'Hard_Bounce', 'here'], ['folder', 'Hardtechno', 'here'], ['folder', 'Peak Time', 'here'],
      ['folder', 'Bounce · Old Sets', 'here']]);
    expect(side.favourites[1]).toMatchObject({ path: `${REKORDBOX}/Hardtechno`, count: 9, service: null, enabled: true });
    expect(side.favourites[0]).toMatchObject({ path: null, service: 'spotify', enabled: true });
    expect(side.favourites[0].count).toBe(side.playlists.find((p) => p.name === 'Hard_Bounce')!.songs);
  });
  it('a watched folder view lists its files with their crate; the folder says what it is', async () => {
    const v = must(await f.library('folder', REKORDBOX, '', 'all', 'artist'));
    expect(v).toMatchObject({ title: 'Rekordbox Library', view: 'folder', key: REKORDBOX, folder_kind: 'watched', also: null,
      empty: null, subtitle: ['31 tracks', '6 folders with music', '~/Music/Rekordbox Library'] });
    expect(v.summary.tracks).toBe(31);
    const by = (sub: string) => v.rows.filter((r) => r.subfolder === sub).length;
    expect([by(''), by('Bounce · Rekordbox Library'), by('Bounce · Old Sets'), by('Hardtechno › 2019'), by('Edits')]).toEqual([2, 6, 4, 4, 3]);
    expect(v.rows.every((r) => r.place !== null)).toBe(true);
    expect(v.rows.find((r) => r.subfolder === 'Hardtechno › 2019')!.place).toBe('Rekordbox Library › Hardtechno › 2019');
    expect(v.rows.find((r) => r.subfolder === '')!.place).toBe('Rekordbox Library');
  });
  it('a crate view shows the folders below it as the row subfolder', async () => {
    const v = must(await f.library('folder', `${REKORDBOX}/Hardtechno`, '', 'all', 'artist'));
    expect(v).toMatchObject({ title: 'Hardtechno', folder_kind: 'crate', subtitle: ['9 tracks', 'Rekordbox Library › Hardtechno'] });
    expect(v.rows.map((r) => r.subfolder).sort()).toEqual(['', '', '', '', '', '2019', '2019', '2019', '2019']);
    // a path is a folder at its '/', not by its first letters
    expect(must(await f.library('folder', `${REKORDBOX}/Hard`, '', 'all', 'artist')).empty).toBe('gone');
  });
  it('an away folder says so second; its rows read offline', async () => {
    const v = must(await f.library('folder', '/Volumes/Vinyl Drive/Vinyl Rips', '', 'all', 'artist'));
    expect(v.subtitle).toEqual(['6 tracks', 'Offline: connect the drive', '2 folders with music', 'Vinyl Drive › Vinyl Rips']);
    expect(v.rows.every((r) => r.file_state === 'offline')).toBe(true);
    const crate = must(await f.library('folder', '/Volumes/Vinyl Drive/Vinyl Rips/Side A', '', 'all', 'artist'));
    expect(crate.subtitle).toEqual(['3 tracks', 'Offline: connect the drive', 'Vinyl Rips › Side A']);
  });
  it('the ejected scenario: the two files on the stick read offline, the one on the Mac reads here', async () => {
    const e = fake('library:ejected');
    const all = must(await e.library('all', null, '', 'all', 'artist'));
    const state = (id: string) => all.rows.find((r) => r.track_id === id)!.file_state;
    expect([state('local:1'), state('local:2'), state('local:3')]).toEqual(['offline', 'here', 'offline']);
  });
  it('a row reads its folder\'s state, not its own flag (as the engine does)', async () => {
    const f = fake('library:crates');
    for (const t of f._ctx.s.tracks) t.away = undefined;
    const v = must(await f.library('folder', '/Volumes/Vinyl Drive/Vinyl Rips', '', 'all', 'artist'));
    expect(v.rows.every((r) => r.file_state === 'offline')).toBe(true);
    // a flag on a file in a folder that is there changes nothing in the list
    f._ctx.s.tracks.find((t) => t.folder === 'Hard_Bounce')!.away = 'offline';
    const all = must(await f.library('all', null, '', 'all', 'artist'));
    expect(all.rows.filter((r) => r.file_state === 'offline').length).toBe(v.rows.length);
  });
  it('a Library folder no playlist uses has its own words; a path nothing knows is gone', async () => {
    const v = must(await f.library('folder', 'Library/Old_Hardstyle', '', 'all', 'artist'));
    expect(v).toMatchObject({ folder_kind: 'library', subtitle: ['4 tracks', 'no playlist uses it', 'Library › Old_Hardstyle'] });
    const gone = must(await f.library('folder', '/Nowhere/Else', '', 'all', 'artist'));
    expect(gone).toMatchObject({ empty: 'gone', folder_kind: null, subtitle: [], rows: [] });
  });
  it("track() says where the file sits, in the Folder column's words", async () => {
    const place = async (id: string) => must(await f.track(id)).track.place;
    expect(await place('local:18')).toBe('Rekordbox Library › Hardtechno › 2019');
    expect(await place('local:1')).toBe('Rekordbox Library');
    expect(await place('old-hardstyle-0')).toBe('Old_Hardstyle');
    const t1 = must(await f.track('t1')).track;
    expect(t1.place).toBe(t1.path!.split('/')[1]);   // a playlist's file: its Library folder, as the disk has it
  });
});

describe('Favourites and crate switches are brief saves (D15)', () => {
  it('edit_favourites answers the stored list, a key named twice once; the sidebar follows', async () => {
    const f = fake('library:crates');
    const shown = () => f.sidebar().then((r) => must(r).favourites.map((x) => x.key));
    const keys = await shown();
    must(await f.edit_favourites('remove', keys));
    expect(await shown()).toEqual([]);
    expect(must(await f.edit_favourites('add', [keys[2], keys[0], keys[2]])).favourites).toEqual([keys[2], keys[0]]);
    expect(await shown()).toEqual([keys[2], keys[0]]);
  });
  it('a key whose target is gone is left out of the sidebar, but stays stored in its place', async () => {
    const f = fake('library:crates');
    const [a, b, c, ...rest] = must(await f.sidebar()).favourites.map((x) => x.key);
    const g0 = 'folder:/Volumes/Gone/Zero';
    const g1 = 'playlist:gone-one';
    f._ctx.s.favourites = [g0, a, g1, b, c, ...rest];
    expect(must(await f.sidebar()).favourites.map((x) => x.key)).toEqual([a, b, c, ...rest]);
    expect(must(await f.edit_favourites('move', [c], 1)).favourites).toEqual([g0, c, a, g1, b, ...rest]);
    expect(must(await f.edit_favourites('remove', [a, b, c, ...rest])).favourites).toEqual([g0, g1]);
  });
  it('edit_favourites adds at a place, moves and removes, and a refusal stores nothing', async () => {
    const f = fake('library:crates');
    const keys = () => f.sidebar().then((r) => must(r).favourites.map((x) => x.key));
    const [a, b, c, ...rest] = await keys();
    expect(must(await f.edit_favourites('add', [c], 1))).toMatchObject({ changed: [c], place: 1 });
    expect(await keys()).toEqual([c, a, b, ...rest]);
    expect(must(await f.edit_favourites('add', [c], 1))).toMatchObject({ changed: [], unchanged: [c] });
    must(await f.edit_favourites('move', [c], 99));
    expect(await keys()).toEqual([a, b, ...rest, c]);
    must(await f.edit_favourites('remove', [b]));
    expect(await keys()).toEqual([a, ...rest, c]);
    expect(await f.edit_favourites('add', [a, c], 1)).toMatchObject({ ok: false, kind: 'bad_args', reason: 'usage' });
    expect(await f.edit_favourites('move', [a], 0)).toMatchObject({ ok: false, kind: 'bad_args', reason: 'usage' });
    expect(await f.edit_favourites('move', [b], 1)).toMatchObject({ ok: false, kind: 'bad_args', reason: 'unknown_id' });
    expect(await f.edit_favourites('add', ['folder:Library/Nope'])).toMatchObject({ ok: false, reason: 'unknown_id' });
    expect(await keys()).toEqual([a, ...rest, c]);
    f._ctx.s.briefBusy = true;
    expect(await f.edit_favourites('remove', [a])).toMatchObject({ ok: false, kind: 'busy' });
  });
  it('refuses what is no list of keys', async () => {
    const f = fake('normal');
    expect(await f.edit_favourites('add', ['nonsense'])).toMatchObject({ ok: false, kind: 'refused' });
    expect(await f.edit_favourites('add', 'playlist:x' as never)).toMatchObject({ ok: false, kind: 'refused' });
    expect(await f.set_crate_shown('', true)).toMatchObject({ ok: false, kind: 'refused' });
    expect(await f.set_crate_shown(`${REKORDBOX}/Edits`, 'yes' as never)).toMatchObject({ ok: false, kind: 'refused' });
  });
  it('answers busy and changes nothing when told the file is held', async () => {
    const f = fake('library:crates');
    const before = must(await f.sidebar()).favourites.map((x) => x.key);
    f._ctx.s.briefBusy = true;
    expect(await f.edit_favourites('remove', before)).toMatchObject({ ok: false, kind: 'busy' });
    expect(await f.set_crate_shown(`${REKORDBOX}/Peak Time`, false)).toMatchObject({ ok: false, kind: 'busy' });
    f._ctx.s.briefBusy = false;
    const side = must(await f.sidebar());
    expect(side.favourites.map((x) => x.key)).toEqual(before);
    expect(side.watched[1].crates.find((c) => c.name === 'Peak Time')!.hidden).toBe(false);
  });
  it('the scenario library:crates_busy starts with the file held, for the page that shoots the busy state', async () => {
    const f = fake('library:crates_busy');
    const [first, ...others] = must(await f.sidebar()).favourites;
    expect(others).toHaveLength(3);
    expect(await f.edit_favourites('remove', [first.key])).toMatchObject({ ok: false, kind: 'busy' });
  });
  it('set_crates_shown switches several crates in one save', async () => {
    const f = fake('library:crates');
    const crate = async (name: string) => must(await f.sidebar()).watched[1].crates.find((c) => c.name === name)!;
    const paths = [`${REKORDBOX}/Peak Time`, `${REKORDBOX}/Edits`, `${REKORDBOX}/Peak Time`];
    expect(must(await f.set_crates_shown(paths, false))).toMatchObject({ paths: paths.slice(0, 2), shown: false });
    expect([(await crate('Peak Time')).hidden, (await crate('Edits')).hidden]).toEqual([true, true]);
    must(await f.set_crates_shown(paths, null));
    expect((await crate('Peak Time')).hidden).toBe(false);
    expect(await f.set_crates_shown([], true)).toMatchObject({ ok: false, kind: 'refused' });
    expect(await fake('library:crates_busy').set_crates_shown(paths, true)).toMatchObject({ ok: false, kind: 'busy' });
  });
  it('to-do items carry a file_state like the Library rows', async () => {
    const f = fake('library:crates');
    const todo = must(await f.todo('all', false));
    const items = todo.groups.flatMap((g) => g.items);
    expect(items.length).toBeGreaterThan(0);
    expect(items.every((i) => ['here', 'offline', 'folder_missing', 'no_file'].includes(i.file_state!))).toBe(true);
  });
  it('set_crate_shown switches a crate; null goes back to the default', async () => {
    const f = fake('library:crates');
    const crate = async (root: number, name: string) =>
      must(await f.sidebar()).watched[root].crates.find((c) => c.name === name)!;
    expect(must(await f.set_crate_shown(`${REKORDBOX}/Peak Time`, false))).toMatchObject({ path: `${REKORDBOX}/Peak Time`, shown: false });
    expect((await crate(1, 'Peak Time')).hidden).toBe(true);
    must(await f.set_crate_shown(`${REKORDBOX}/Edits`, true));
    expect((await crate(1, 'Edits')).hidden).toBe(false);
    must(await f.set_crate_shown(`${REKORDBOX}/Edits`, null));
    expect((await crate(1, 'Edits')).hidden).toBe(false);     // the default of a folder with few crates: shown
    must(await f.set_crate_shown(`${ALBUMS}/Neon Nights`, true));
    expect((await crate(0, 'Neon Nights')).hidden).toBe(false);
    expect((await crate(0, 'Harbour Nights')).hidden).toBe(true);
    must(await f.set_crate_shown(`${ALBUMS}/Neon Nights`, null));
    expect((await crate(0, 'Neon Nights')).hidden).toBe(true);
    // Settings reads the same switches
    must(await f.set_crate_shown(`${ALBUMS}/Neon Nights`, true));
    const row = must(await f.watched_folders()).folders.find((r) => r.name === 'Albums')!;
    expect(row.crates.filter((c) => !c.hidden).map((c) => c.name)).toEqual(['Neon Nights']);
  });
  it('stores a crate switch only where it differs from the folder default (api._crate_switch)', async () => {
    const f = fake('library:crates');
    const peak = `${REKORDBOX}/Peak Time`;       // a folder with few crates: shown by default
    const neon = `${ALBUMS}/Neon Nights`;        // a folder with too many: hidden by default
    const stored = (path: string) => f._ctx.s.crateShown[path];
    must(await f.set_crate_shown(peak, true));
    expect(stored(peak)).toBeUndefined();
    must(await f.set_crate_shown(peak, false));
    expect(stored(peak)).toBe(false);
    must(await f.set_crate_shown(peak, true));
    expect(stored(peak)).toBeUndefined();
    must(await f.set_crate_shown(neon, false));
    expect(stored(neon)).toBeUndefined();
    must(await f.set_crates_shown([peak, neon], true));
    expect([stored(peak), stored(neon)]).toEqual([undefined, true]);
    must(await f.set_crate_shown(neon, false));
    expect(stored(neon)).toBeUndefined();
  });
  it('refuses a path that is no crate of a watched folder, and then stores nothing', async () => {
    const f = fake('library:crates');
    const peak = `${REKORDBOX}/Peak Time`, nope = `${REKORDBOX}/Nope`;
    const before = { ...f._ctx.s.crateShown };
    for (const path of [nope, REKORDBOX]) {
      expect(await f.set_crate_shown(path, false)).toMatchObject({ ok: false, kind: 'refused' });
    }
    expect(await f.set_crates_shown([peak, nope], false)).toMatchObject({ ok: false, kind: 'refused' });
    expect(f._ctx.s.crateShown).toEqual(before);
    f._ctx.s.briefBusy = true;   // the engine checks the path before it writes
    expect(await f.set_crate_shown(nope, false)).toMatchObject({ ok: false, kind: 'refused' });
  });
  it('the brief saves answer no_library while no music folder is bound, like every library method', async () => {
    const f = fake('no_music');
    expect(await f.edit_favourites('remove', [])).toMatchObject({ ok: false, kind: 'no_library' });
    expect(await f.set_crate_shown(REKORDBOX, true)).toMatchObject({ ok: false, kind: 'no_library' });
  });
});

describe('library:first_look and library:never_read', () => {
  it('first_look has the folders and crates but no Favourites', async () => {
    const side = must(await fake('library:first_look').sidebar());
    expect(side.favourites).toEqual([]);
    expect(side.watched).toHaveLength(3);
  });
  it('the normal state has no Favourites and no watched folders with music in the sidebar either', async () => {
    const side = must(await fake('normal').sidebar());
    expect(side.favourites).toEqual([]);
    expect(side.watched.map((w) => [w.name, w.crate_count])).toEqual([['Music', 0]]);
  });
  it('never_read: no playlist knows its songs, its view says it was never read', async () => {
    const f = fake('library:never_read');
    const side = must(await f.sidebar());
    expect(side.playlists.every((p) => p.songs === null)).toBe(true);
    const v = must(await f.library('playlist', 'Hard_Bounce', '', 'all', null));
    expect(v).toMatchObject({ read_at: null, enabled: true, service: 'spotify', subtitle: ['Spotify playlist', 'not read yet'] });
    expect(v.rows.every((r) => r.file_state !== 'no_file')).toBe(true);
    expect(v.also!.length).toBeGreaterThan(0);   // the folder's files are all "also": the playlist holds no song
    expect(v.rows).toEqual([]);
  });
});

describe('library views of a playlist (D9)', () => {
  it('says the order its rows are in and, over the files it does not hold, how many they are', async () => {
    const f = fake('library:never_read');
    const list = must(await f.library('playlist', 'Hard_Bounce', '', 'all', null));
    expect([list.sort, list.also_count_text]).toEqual(['order', String(list.also!.length)]);
    const all = must(await f.library('all', null, '', 'all', null));
    expect([all.sort, all.also_count_text]).toEqual(['artist', null]);
    expect(must(await f.library('all', null, '', 'all', '-order')).sort).toBe('-artist');
    expect(must(await f.library('all', null, '', 'all', '-added')).sort).toBe('-added');
  });
  it('lists the read record in its order, the waiting songs among it, and the folder files it does not hold as also', async () => {
    const f = fake('normal');
    const v = must(await f.library('playlist', 'hard_bounce', '', 'all', null));   // any case
    expect(v).toMatchObject({ title: 'Hard_Bounce', folder: 'Hard_Bounce', view: 'playlist', key: 'Hard_Bounce',
      folder_kind: null, enabled: true, service: 'spotify', empty: null });
    expect(v.read_at).not.toBeNull();
    expect(v.rows.map((r) => r.position)).toEqual(v.rows.map((_, i) => i + 1));      // the playlist's own order
    const waiting = v.rows.filter((r) => r.file_state === 'no_file');
    // a song the sync found nothing for is Not found; one it has yet to look at (t4) waits
    expect(waiting.find((r) => r.track_id === 't3')).toMatchObject({ wait: 'not_found', next_try: expect.any(String), path: null, place: null, quality: 'missing' });
    expect(waiting.find((r) => r.track_id === 't4')).toMatchObject({ wait: 'waiting', next_try: null, path: null, place: null, title: 'AEIOU' });
    expect(waiting.every((r) => r.wait === (r.track_id === 't3' ? 'not_found' : 'waiting'))).toBe(true);
    // rows with a file are the only ones counted; one in the playlist's own folder says no place, any other its folder
    expect(v.summary.tracks).toBe(v.rows.length - waiting.length);
    for (const r of v.rows.filter((x) => x.file_state !== 'no_file')) {
      const folder = r.path!.split('/')[1];
      expect(r.place).toBe(folder === 'Hard_Bounce' ? null : folder);
    }
    expect(v.subtitle).toEqual(['Spotify playlist', `${v.summary.tracks} tracks`, 'Library › Hard_Bounce']);
    expect(v.also).toEqual([]);
    // the page words "x of y downloaded" from this one answer (the sidebar's count is the same number)
    expect(v.songs).toEqual({ listed: v.rows.length, with_file: v.summary.tracks });
    expect(must(await f.sidebar()).playlists.find((p) => p.name === 'Hard_Bounce')!.songs).toBe(v.songs!.listed);
    expect(must(await f.library('playlist', 'Hard_Bounce', 'zzz', 'weak', null)).songs).toEqual(v.songs);
    expect(must(await f.library('all', null, '', 'all', null)).songs).toBeNull();
  });
  it('waiting songs of a library with no file at all still list', async () => {
    const f = fake('normal');
    f._ctx.s.tracks = [];
    const v = must(await f.library('playlist', 'Hard_Bounce', '', 'all', null));
    expect(v.rows.length).toBeGreaterThan(0);
    expect(v.rows.every((r) => r.file_state === 'no_file' && r.wait === 'waiting' && r.path === null)).toBe(true);
    expect(v.summary.tracks).toBe(0);
  });
  it('a song held by two playlists names both, in playlists.txt order, and has a place outside its own folder', async () => {
    const f = fake('normal');
    const v = must(await f.library('playlist', 'Powertrance', '', 'all', null));
    const t2 = v.rows.find((r) => r.track_id === 't2')!;
    expect(t2.playlists).toEqual(['Hard_Bounce', 'Powertrance']);
    expect(t2.place).toBe('Hard_Bounce');
  });
  it('search narrows rows and also; chips count rows with a file; the filter applies to both', async () => {
    const f = fake('normal');
    const all = must(await f.library('playlist', 'Hard_Bounce', '', 'all', null));
    const weak = must(await f.library('playlist', 'Hard_Bounce', '', 'weak', null));
    expect(weak.chips).toEqual(all.chips);
    expect(weak.rows.every((r) => r.quality === 'weak' && r.file_state !== 'no_file')).toBe(true);
    const found = must(await f.library('playlist', 'Hard_Bounce', 'zzzz-no-such-song', 'all', null));
    expect(found).toMatchObject({ rows: [], also: [], empty: 'no_match', chips: { all: 0 } });
    expect(found.summary.tracks).toBe(all.summary.tracks);
  });
  it('sorts by the playlist order by default and by a column when asked, either way round', async () => {
    const f = fake('normal');
    const title = must(await f.library('playlist', 'Hard_Bounce', '', 'all', 'title')).rows.map((r) => r.title.toLowerCase());
    expect(title).toEqual([...title].sort());
    const back = must(await f.library('playlist', 'Hard_Bounce', '', 'all', '-title')).rows.map((r) => r.title.toLowerCase());
    expect(back).toEqual([...title].reverse());
    expect(must(await f.library('all', null, '', 'all', 'order')).rows[0].position).toBeNull();   // no order outside a playlist
  });
  it('a playlist that is read and empty is told apart from one never read', async () => {
    const f = fake('normal');
    f._ctx.s.emptyRead = ['Hard_Techno'];
    expect(must(await f.library('playlist', 'Hard_Techno', '', 'all', null))).toMatchObject({
      rows: [], also: [], empty: 'no_match', subtitle: ['Spotify playlist', '0 tracks', 'Library › Hard_Techno'] });
    expect(must(await f.library('playlist', 'Powertrance', '', 'all', null)).read_at).not.toBeNull();
    expect(must(await f.library('playlist', 'Hard_Techno', '', 'all', null)).read_at).not.toBeNull();
    expect(must(await f.sidebar()).playlists.find((p) => p.name === 'Hard_Techno')!.songs).toBe(0);
  });
  it('a playlist that is not in the list is gone, not an error', async () => {
    const v = must(await fake('normal').library('playlist', 'No_Such_List', '', 'all', null));
    expect(v).toMatchObject({ empty: 'gone', title: 'No_Such_List', subtitle: [], rows: [], also: null });
  });
  it('refuses a request the engine would refuse', async () => {
    const f = fake('normal');
    expect(await f.library('shelf' as never, null, '', 'all', null)).toMatchObject({ ok: false, kind: 'refused' });
    expect(await f.library('playlist', null, '', 'all', null)).toMatchObject({ ok: false, kind: 'refused' });
    expect(await f.library('all', null, '', 'best' as never, null)).toMatchObject({ ok: false, kind: 'refused' });
  });
  it('All tracks and Not in a playlist keep their rows and words, with the new row fields', async () => {
    const f = fake('normal');
    const all = must(await f.library('all', null, '', 'all', null));
    expect(all).toMatchObject({ view: 'all', key: null, folder: null, folder_kind: null, also: null, read_at: null, enabled: null });
    expect(all.rows.every((r) => r.wait === null && r.position === null && r.file_state !== 'no_file')).toBe(true);
    const unlisted = must(await f.library('unlisted', null, '', 'all', null));
    expect(unlisted).toMatchObject({ title: 'Not in a playlist', subtitle: ['26 tracks', 'in no playlist'] });
    // the two Library files nobody lists, and the 24 songs of the user's own in Music (named after their folder)
    expect(unlisted.rows.map((r) => r.place).sort()).toEqual([...Array(24).fill('Music'), 'Old_Sets', 'Old_Sets']);
  });
});

describe('when Qobuz is asked again (views.next_due)', () => {
  it('a song never looked for is due at the next sync, in its row and its details; a parked version or no playlist: never', async () => {
    let parked = '';
    let unlisted = '';
    const f = createFakeBridge('normal', { speed: 200, prepare: (s) => {
      s.tracks.find((t) => t.track_id === 't3')!.next_try_days = null;
      parked = s.tracks.find((t) => t.upgrade && t.status !== 'lossless' && !t.fileGone)!.track_id;
      const lossy = s.tracks.find((t) => !t.upgrade && t.status === 'not_lossless' && t.in_playlists && t.track_id !== parked)!;
      lossy.in_playlists = false;
      unlisted = lossy.track_id;
    } });
    const next = async (id: string) => must(await f.track(id)).track.next_qobuz_check;
    const row = must(await f.library('playlist', 'Hard_Bounce', '', 'all', null)).rows.find((r) => r.track_id === 't3');
    expect(row!.next_try).toBe('next_sync');
    expect(await next('t3')).toBe('next_sync');
    expect(await next(parked)).toBeNull();
    expect(await next(unlisted)).toBeNull();
  });
});

describe('the Library search (views.library, names.search_fold)', () => {
  it('ignores case and accents: "cafe" finds "Café Noir"', async () => {
    let id = '';
    const e = createFakeBridge('normal', { speed: 200, prepare: (s) => {
      const t = s.tracks.find((x) => x.status !== 'missing')!;
      t.title = 'Café Noir';
      id = t.track_id;
    } });
    expect(must(await e.library('all', null, 'cafe', 'all', null)).rows.map((r) => r.track_id)).toContain(id);
    expect(must(await e.library('all', null, 'CAFÉ', 'all', null)).rows.map((r) => r.track_id)).toContain(id);
  });
});

describe('the songs without a file of a playlist (views._playlist_songs, wait_of, removal_of; issues 51, 55)', () => {
  type Prepare = (s: import('./data').FakeState) => void;
  const at = (prepare: Prepare = () => {}) => createFakeBridge('normal', { speed: 200, prepare });
  const view = async (f: ReturnType<typeof at>, key = 'Hard_Bounce') => must(await f.library('playlist', key, '', 'all', null));
  const rowOf = async (f: ReturnType<typeof at>, id: string) => (await view(f)).rows.find((r) => r.track_id === id)!;
  const waits = async (f: ReturnType<typeof at>) => (await view(f)).rows.filter((r) => r.file_state === 'no_file');
  const question = createFakeBridge('todo_same_song')._ctx.s.imp.questions[0];
  const ask = (s: import('./data').FakeState, song_key: string) => { s.imp.questions.push({ ...question, song_key }); };
  const offLine: Prepare = (s) => { s.playlists.find((p) => p.folder === 'Hard_Bounce')!.enabled = false; };

  it('leaves a Never download song out of the view and the sidebar, keeping the others places', async () => {
    const before = at(), after = at((s) => { s.never = ['t4']; });
    const [was, is] = [await view(before), await view(after)];
    expect(is.rows.map((r) => r.track_id)).toEqual(was.rows.map((r) => r.track_id).filter((id) => id !== 't4'));
    expect(is.songs!.listed).toBe(was.songs!.listed - 1);
    expect(is.chips.all).toBe(was.chips.all - 1);
    for (const r of is.rows) expect(r.position).toBe(was.rows.find((w) => w.track_id === r.track_id)!.position);
    const songs = async (f: ReturnType<typeof at>) => must(await f.sidebar()).playlists.find((p) => p.name === 'Hard_Bounce')!.songs;
    expect(await songs(after)).toBe((await songs(before))! - 1);
    // the Playlists page counts the read's songs, Never download ones too
    const tracks = async (f: ReturnType<typeof at>) => must(await f.playlists()).rows.map((p) => p.tracks);
    expect(await tracks(after)).toEqual(await tracks(before));
  });

  it('keeps a Never download song that has its file, and leaves it out once the file waits as missing', async () => {
    const before = at();
    const has = (await view(before)).rows.find((r) => r.file_state === 'here')!.track_id;
    const kept = await view(at((s) => { s.never = [has]; }));
    expect(kept.rows.map((r) => r.track_id)).toEqual((await view(before)).rows.map((r) => r.track_id));
    const gone = await view(at((s) => {
      s.never = [has];
      s.tracks.find((t) => t.track_id === has)!.missing = { since: '2026-12-01T09:00:00' } as never;
    }));
    expect(gone.rows.map((r) => r.track_id)).not.toContain(has);
  });

  it('offers Never download only for a song the plan holds: a switched-on playlist, no open question', async () => {
    expect((await waits(at())).some((r) => r.removal?.action === 'never')).toBe(true);
    const off = await waits(at(offLine));
    expect(off.length).toBeGreaterThan(0);
    expect(off.map((r) => r.removal)).toEqual(off.map(() => null));
    const held = at((s) => ask(s, 't4'));
    expect((await rowOf(held, 't4')).removal).toBeNull();
    // another switched-on playlist holding it keeps it in the plan (any on wins)
    const both = at((s) => { offLine(s); s.newTracks.find((n) => n.track_id === 't4')!.folder = 'Bouncy'; });
    expect((await view(both, 'Bouncy')).rows.find((r) => r.track_id === 't4')!.removal?.action).toBe('never');
  });

  it('a song nothing was found for is Not found also with another reason that blocks it', async () => {
    const f = at((s) => { s.tracks.find((t) => t.track_id === 't3')!.other = 'A different file is in the way.'; });
    expect((await rowOf(f, 't3')).wait).toBe('not_found');
  });

  it('heads the details of a song without a file with the wait of its row (issue 55)', async () => {
    const detail = async (f: ReturnType<typeof at>, id: string) => must(await f.track(id)).track;
    for (const [prepare, id, text] of [
      [() => {}, 't3', 'NOT FOUND'],
      [(s) => { s.tracks.find((t) => t.track_id === 't3')!.fileGone = true; }, 't3', 'Waiting'],
      [(s) => { s.tracks.find((t) => t.track_id === 't3')!.fileGone = true; offLine(s); }, 't3', 'Switched off'],
      [(s) => ask(s, 't3'), 't3', 'Waiting'],
    ] as [Prepare, string, string][]) {
      const f = at(prepare);
      const d = await detail(f, id);
      expect(d.wait_mark, text).toEqual((await rowOf(f, id)).wait_mark);
      expect(d.wait_mark!.text).toBe(text);
      if (text === 'NOT FOUND') expect(d.next_qobuz_check).not.toBeNull();
      else expect(d.next_qobuz_check).toBeNull();
    }
    expect((await detail(at(), 't1')).wait_mark).toBeNull();
    expect((await detail(at((s) => { s.never = ['t3']; }), 't3')).wait_mark).toBeNull();
  });

  it('refuses a song that is gone as the engine does, and a file that is not there', async () => {
    const f = at();
    expect(await f.track('nope')).toMatchObject({ ok: false, kind: 'changed', message: 'This track is not in your library any more.' });
    expect(await f.spectrum('t3', 'current')).toMatchObject({ ok: false, kind: 'refused', message: 'That file is not there.' });
    expect(await f.spectrum('t1', 'upgrade')).toMatchObject({ ok: false, kind: 'refused', message: 'That file is not there.' });
  });
});

describe('the order, the search and the share (views.sort_rows, names.search_fold, round(x, 4))', () => {
  const rows = async (query: string, sort: string | null, prepare: (s: import('./data').FakeState) => void) =>
    must(await createFakeBridge('normal', { speed: 200, prepare }).library('playlist', 'Hard_Bounce', query, 'all', sort as never)).rows;

  it('sorts a row with no length last, either way', async () => {
    const none = (s: import('./data').FakeState) => { s.tracks.find((t) => t.track_id === 't1')!.duration_s = 0; };
    for (const sort of ['length', '-length']) {
      const lengths = (await rows('', sort, none)).map((r) => r.duration_s);
      expect(lengths.length, sort).toBeGreaterThan(2);
      expect(lengths.at(-1), sort).toBeNull();
      const known = lengths.slice(0, -1) as number[];
      expect(known, sort).toEqual([...known].sort((a, b) => (sort === 'length' ? a - b : b - a)));
    }
  });

  it('finds a title as casefold reads it', async () => {
    const found = await rows('STRASSE', null, (s) => { s.tracks.find((t) => t.track_id === 't1')!.title = 'Straße'; });
    expect(found.map((r) => r.track_id)).toEqual(['t1']);
  });

  it('rounds an exact tie in the lossless share to the even place, as Python does (21 of 32)', async () => {
    const v = must(await createFakeBridge('big', { speed: 200 }).library('playlist', 'Set_06', '', 'all', null));
    expect(v.summary.lossless_share).toBe(0.6562);
  });
});

it('no scene parks a better version on a lossless file or a song without one: the engine checks lossy files only', () => {
  for (const name of [...SCENARIOS, ...Object.keys(pageScenarios())]) {
    const bad = createFakeBridge(name)._ctx.s.tracks
      .filter((t) => t.upgrade && ['lossless', 'missing'].includes(qualityOf(t))).map((t) => t.track_id);
    expect(bad, name).toEqual([]);
  }
});
