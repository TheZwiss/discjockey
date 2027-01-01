import { afterEach, describe, expect, it, vi } from 'vitest';
import { SEARCH_GAP } from './questions';
import { createFakeBridge } from './bridge';
import { Replay, STREAMS, SYNC_LINES, SYNC_START_LINE, freezeLine } from './replay';
import { minutesByDownloads } from './minutes';
import { checkText, makeState, playlistRef, rankCandidates, sampleCandidates } from './data';
import { LIBRARY_METHODS } from '../contract';
import type { HubEvent } from '../events';
import { SETUP_STEPS, type DownloadsView, type SaveFiles, type SyncPreview } from '../types';

const until = (evs: HubEvent[], pred: (e: HubEvent) => boolean, ms = 3000) => new Promise<HubEvent>((resolve, reject) => {
  const t0 = Date.now();
  const tick = () => {
    const hit = evs.find(pred);
    if (hit) return resolve(hit);
    if (Date.now() - t0 > ms) return reject(new Error('timeout'));
    setTimeout(tick, 5);
  };
  tick();
});

describe('fake "Wrong song?" versions', () => {
  it('come as candidates.search sorts them: the current one, then by match, then by source', async () => {
    const r = await createFakeBridge('normal', { speed: 1000 }).search_candidates('t2');
    if (!r.ok) throw new Error();
    expect(r.candidates.map((c) => [c.id, c.score])).toEqual(
      [['cur1', 62], ['ytm2', 96], ['drm6', 90], ['448812', 88], ['sc3', 71], ['yt5', 40]]);
  });

  it('of two with the same match, the source that ranks first comes first', () => {
    const versions = (['youtube', 'soundcloud', 'youtube_music', 'qobuz'] as const)
      .map((source) => ({ source, score: 80, current: false }));
    expect(rankCandidates(versions).map((c) => c.source)).toEqual(['qobuz', 'youtube_music', 'soundcloud', 'youtube']);
  });

  it('a song of unknown length has no length difference, so no tone for it', () => {
    const t = { ...makeState('normal').tracks.find((x) => x.track_id === 't2')!, duration_s: 0 };
    expect(sampleCandidates(t).map((c) => [c.length_diff_s, c.length_tone])).toEqual(Array(6).fill([null, null]));
  });
});

describe('fake minutes table', () => {
  // the same numbers as tests/test_hub_views.py: the fake mimics views.minutes_by_downloads
  it('follows run_minutes: 70 s a download, rounded to 5 minutes, halves to even, at least 5', () => {
    const t = minutesByDownloads(200);
    expect(t).toHaveLength(201);
    expect([0, 1, 10, 45, 195].map((n) => t[n])).toEqual([0, 5, 10, 50, 230]);
  });
});

describe('fake rekordbox check text', () => {
  // the same words as tests/test_report.py: the fake mimics report.check_text
  const since = '2026-10-16';
  it('words an added file by what the two files measured as', () => {
    expect(checkText({ reason: 'added_as_new', since, match: 'exact', offset_ms: 0, relocate: true }))
      .toBe('This is the same edit. In rekordbox: relocate the old entry to the new file, its cues fit.');
    expect(checkText({ reason: 'added_as_new', since, match: 'shifted', offset_ms: -23, relocate: true }))
      .toBe('This is the same edit, 23 ms apart. In rekordbox: relocate the old entry to the new file, its cues fit to within 23 ms.');
    const different = 'This is a different edit. In rekordbox: analyse it again and set the cues again.';
    for (const match of ['different', 'unknown', undefined]) {
      expect(checkText({ reason: 'added_as_new', since, match })).toBe(different);
    }
    const lined = 'This is the same edit, lined up with your old file to the sample. In rekordbox: relocate your old track to the new file (right-click › Relocate); its cues fit exactly.';
    for (const match of ['exact', 'shifted']) {
      expect(checkText({ reason: 'added_as_new', since, match, offset_ms: 12, aligned: true, relocate: true })).toBe(lined);
    }
    expect(checkText({ reason: 'added_as_new', since, match: 'different', aligned: true })).toBe(different);
    // an old file that isn't an AIFF: the engine's NO_RELOCATE words (tests/test_report.py)
    const noRelocate = "rekordbox can't relocate a track to a file of another type. Add the new file to rekordbox as a new track and set its cues there; your old track keeps playing the old file in Superseded/.";
    expect(checkText({ reason: 'added_as_new', since, match: 'exact', relocate: false })).toBe(`This is the same edit. ${noRelocate}`);
    expect(checkText({ reason: 'added_as_new', since, match: 'exact', aligned: true }))
      .toBe(`This is the same edit, lined up with your old file to the sample, so cues set at the same times land on the same beats. ${noRelocate}`);
    expect(checkText({ reason: 'wrong_song', since, match: 'exact' })).toMatch(/^This track now plays the right song/);
  });
});

describe('fake playlist refs', () => {
  it('lower-cases a SoundCloud user and slug but keeps a private set\'s secret token as it is', () => {
    expect(playlistRef('https://soundcloud.com/Example-Label/sets/Example-Set/s-AbC123xYz'))
      .toBe('soundcloud:example-label/sets/example-set/s-AbC123xYz');
    expect(playlistRef('https://soundcloud.com/Example-Label/sets/Example-Set'))
      .toBe('soundcloud:example-label/sets/example-set');
    expect(playlistRef('https://soundcloud.com/Example-DJ/likes')).toBe('soundcloud:example-dj/likes');
  });
});

describe('fake track details: where a file came from', () => {
  const detail = async (id: string) => {
    const r = await createFakeBridge('normal').track(id);
    if (!r.ok) throw new Error(r.message);
    return r.track;
  };
  it('say the file (format_line) apart from what it was made from (source_format_line) and how it was found', async () => {
    expect(await detail('t1')).toMatchObject({ format_line: 'AIFF · 16-bit', source_format_line: 'FLAC', source_how: 'exact' });
    expect(await detail('t2')).toMatchObject({ format_line: 'AIFF · 16-bit', source_format_line: 'Opus · 135 kbps',
      source_how: 'fallback' });
    expect(await detail('t3')).toMatchObject({ format_line: null, source_format_line: null, source_how: null });
  });
  it('a song with no file says no_file (the engine: not "here"), a song with one says here', async () => {
    expect(await detail('t3')).toMatchObject({ status: 'missing', path: null, file_state: 'no_file' });
    expect(await detail('t1')).toMatchObject({ file_state: 'here' });
  });
  it('a SoundCloud track carries how: upload', async () => {
    expect(await detail('soundcloud:900000101')).toMatchObject({ source: 'soundcloud', source_how: 'upload' });
  });
  it("a YouTube Music playlist's own upload has no source link of its own (it equals the track link)", async () => {
    const d = await detail('youtube_music:EXAMPLEid01');
    expect(d).toMatchObject({ source_how: 'upload', source_url: null });
    expect(d.track_link?.url).toBe('https://music.youtube.com/watch?v=EXAMPLEid01');
    expect((await detail('t2')).source_url).not.toBeNull();
  });
});

describe('fake backend', () => {
  it('library file names are "Artist - Title" without suffixes', async () => {
    const f = createFakeBridge('big');
    const lib = await f.library('all', null, '', 'all', 'artist');
    if (!lib.ok) throw new Error();
    expect(lib.rows.length).toBeGreaterThan(1000);
    for (const r of lib.rows) {
      // a downloaded song sits in the Library as an AIFF; a song of the user's own sits in their watched folder under
      // the name the import read (a WAV), in the same "Artist - Title" form
      expect(r.path).toMatch(r.own ? /^\/[^/]+(\/[^/]+)*\/[^/]+ - [^/]+\.wav$/
        : /^Library\/[^/]+(\/not_lossless)?\/[^/]+ - [^/]+\.aiff$/);
      expect(r.path).not.toMatch(/\((v?\d+|new)\)|\s\d+\.(aiff|wav)$/);
    }
  });
  it('lists an own song of an imported folder under the folder name, never blank', async () => {
    const f = createFakeBridge('normal', { speed: 50, emit: () => {} });
    const p = await f.sync_preview();
    if (!p.ok) throw new Error();
    const all = p.groups.flatMap((g) => g.actions);
    expect(all.every((x) => x.folder.trim() !== '')).toBe(true);
    expect(all.find((x) => x.track_id === 'own-techno-1')).toMatchObject({ kind: 'upgrade', folder: 'Techno' });
  });
  it('names every collection a row belongs to, by the sidebar\'s keys (issue 37)', async () => {
    const f = createFakeBridge('normal', { speed: 50, emit: () => {} });
    const p = await f.sync_preview();
    const side = await f.sidebar();
    if (!p.ok || !side.ok) throw new Error();
    const all = [...p.groups.flatMap((g) => g.actions), ...p.never];
    const keys = new Set([...side.playlists.map((x) => `playlist:${x.ref}`), ...side.watched.flatMap((w) =>
      [`folder:${w.path}`, ...w.crates.map((c) => `folder:${c.path}`)]), ...side.library_folders.map((x) => `folder:${x.path}`)]);
    expect(all.every((a) => a.in.length > 0 && a.in.every((t) => keys.has(t) && t in p.collections))).toBe(true);
    // the own song is in the watched folder its file sits in
    expect(all.find((x) => x.track_id === 'own-techno-1')!.in).toEqual(['folder:/Volumes/Example Drive/Music']);
  });
  it('a library scan answers the whole scan result, as the backend does (issue 43)', async () => {
    const evs: HubEvent[] = [];
    const f = createFakeBridge('normal', { speed: 50, emit: (e) => evs.push(e) });
    const start = await f.rescan_library();
    if (!start.ok) throw new Error();
    const done = await until(evs, (e) => e.type === 'JobFinished' && e.job_id === start.job_id);
    if (done.type !== 'JobFinished' || !done.ok) throw new Error();
    expect(Object.keys(done.result as object).sort()).toEqual(['back', 'changed', 'copies', 'gone', 'missing', 'moved', 'new']);
  });
  it('"never download" moves a planned download out of the plan and back, like the backend', async () => {
    const evs: HubEvent[] = [];
    const f = createFakeBridge('normal', { speed: 50, emit: (e) => evs.push(e) });
    const before = await f.sync_preview();
    if (!before.ok) throw new Error();
    const a = before.groups[0].actions[0];
    expect(before.groups.flatMap((g) => g.actions).map((x) => x.run).sort((x, y) => x! - y!))
      .toEqual(before.groups.flatMap((g) => g.actions).map((_, i) => i));
    const start = await f.never_download([a.track_id], true);
    if (!start.ok) throw new Error();
    await until(evs, (e) => e.type === 'JobFinished' && e.job_id === start.job_id);
    const after = await f.sync_preview();
    if (!after.ok) throw new Error();
    expect(after.never.map((x) => x.track_id)).toEqual([a.track_id]);
    expect(after.groups.flatMap((g) => g.actions).some((x) => x.track_id === a.track_id)).toBe(false);
    expect(after.estimate?.qobuz_needed).toBe((before.estimate?.qobuz_needed ?? 0) - 1);
    expect(await f.never_download(['not-in-plan'], true)).toMatchObject({ ok: false, kind: 'changed' });
  });
  it("an empty To-do list comes with the engine's words for the command line (empty_text)", async () => {
    const f = createFakeBridge('normal');
    const full = await f.todo('all', false);
    expect(full).toMatchObject({ ok: true, empty: null, empty_text: null });
    const cdj = await f.todo('cdj', false);  // no file of the scenario is hard on CDJs
    expect(cdj).toMatchObject({ ok: true, groups: [], empty: 'nothing_here', empty_text: 'No files that CDJs play badly.' });  // one group: its own words
    const two = await f.todo(['cdj', 'missing_file'], false);
    expect(two).toMatchObject({ ok: true, groups: [], empty: 'nothing_here', empty_text: 'Nothing here.' });
    const first = await createFakeBridge('first_run').todo('all', false);  // no file at all: an empty library
    expect(first).toMatchObject({ ok: true, groups: [], empty: 'empty_library',
      empty_text: 'No tracks yet. Run a sync to fill your library.' });
    const unsynced = createFakeBridge('todo:empty-library');  // set up, before the first sync
    expect(await unsynced.todo('all', false)).toMatchObject({ ok: true, groups: [], empty: 'empty_library' });
    expect(await unsynced.sidebar()).toMatchObject({ ok: true });
  });
  it('"Show hidden" raises no count, and a hidden song\'s open check stays in All (views.todo)', async () => {
    const evs: HubEvent[] = [];
    const f = createFakeBridge('normal', { speed: 50, emit: (e) => evs.push(e) });
    const before = await f.todo('all', false);
    if (!before.ok) throw new Error();
    const checked = before.groups.find((g) => g.key === 'rekordbox_check')!.items.find((i) => !i.batch)!.track_id;
    const start = await f.hide([checked], true);
    if (!start.ok) throw new Error();
    await until(evs, (e) => e.type === 'JobFinished' && e.job_id === start.job_id);
    const [off, on] = [await f.todo('all', false), await f.todo('all', true)];
    if (!off.ok || !on.ok) throw new Error();
    expect(on.chips).toEqual(off.chips);
    expect([off.chips.all, off.chips.rekordbox_check]).toEqual([before.chips.all, before.chips.rekordbox_check]);
  });
  it('the normal scenario has every state the pages need', async () => {
    const f = createFakeBridge('normal');
    const todo = await f.todo('all', false);
    if (!todo.ok) throw new Error();
    expect(todo.groups.map((g) => g.key)).toEqual(['rekordbox_check', 'upgrade_ready', 'not_found', 'weak',
      'good_lossy', 'fake', 'other']);
    expect(todo.hidden_count).toBe(1);
    const up = todo.groups.find((g) => g.key === 'upgrade_ready')!.items;
    expect(up.map((i) => i.detail).sort()).toEqual(['Lossless ready · cues can stay', 'Lossless ready · different edit']);
    const side = await f.sidebar();
    if (!side.ok) throw new Error();
    // the two Old_Sets files and the 24 songs of the user's own in Music: none of them is in a playlist
    expect(side.not_in_playlist).toBe(2 + 24);
    // Elsewhere: files moved there by hand (their songs say another folder), counted where they sit
    expect(side.library_folders).toMatchObject([{ path: 'Library/Elsewhere', name: 'Elsewhere', files: 3 },
      { path: 'Library/Old_Sets', name: 'Old_Sets', files: 2 }]);
    expect(side.playlists.map((x) => [x.name, x.service, x.enabled]).slice(3, 7)).toEqual([
      ['03_06_2026', 'spotify', true], ['Tekke_Ecke', 'spotify', false], ['Hard_Techno', 'spotify', true],
      ['Qobuz_Picks', 'qobuz', true]]);
    const pl = await f.playlists();
    if (!pl.ok) throw new Error();
    expect(pl.rows).toHaveLength(10);   // six Spotify lines (one without access), one from Qobuz, two SoundCloud, one YouTube Music
    expect(pl.rows.map((r) => r.service).slice(6)).toEqual(['qobuz', 'soundcloud', 'soundcloud', 'youtube_music']);
    expect(pl.rows.filter((r) => !r.enabled)).toHaveLength(1);
    expect(pl.rows.filter((r) => r.info && !r.info.readable)).toHaveLength(1);
    const runs = await f.runs();
    if (!runs.ok) throw new Error();
    expect(runs.runs.map((r) => r.exit_code)).toEqual([1, 130, 0]);
    expect(runs.runs[1].stopped_after).toBe(61);
    // `since` keeps the runs that started at or after it (the hub's `runs(since)`), `null` and a time nobody can read keep all
    const middle = runs.runs[1].started;
    const from = await f.runs(middle);
    if (!from.ok) throw new Error();
    expect(from.runs.map((r) => r.exit_code)).toEqual([1, 130]);
    for (const none of [null, 'not a time']) {
      const all = await f.runs(none);
      if (!all.ok) throw new Error();
      expect(all.runs).toHaveLength(3);
    }
    const usage = await f.limits('qobuz');
    if (!usage.ok) throw new Error();
    expect(usage.usage!.days).toHaveLength(14);
  });
  it('the openers answer what they opened', async () => {
    const f = createFakeBridge('normal', { speed: 100 });
    expect(await f.open_external('https://example.com')).toEqual({ ok: true, target: 'https://example.com', opened: true, text: 'Opened https://example.com.' });
    expect(await f.open_external('http://example.com/a')).toMatchObject({ ok: true, opened: true });   // the engine takes http too
    expect(await f.open_external('ftp://example.com')).toMatchObject({ ok: false, kind: 'refused' });
    expect(await f.reveal('Library/Hard_Bounce')).toEqual({ ok: true, target: '/Users/you/Music/Discjockey/Library/Hard_Bounce', opened: true,
      text: 'Opened /Users/you/Music/Discjockey/Library/Hard_Bounce.' });
    expect(await f.reveal('../outside')).toMatchObject({ ok: false, kind: 'refused' });
    const finder = await f.show_in_finder('t1', 'current');
    expect(finder).toMatchObject({ ok: true, opened: true });
    if (!finder.ok) throw new Error();
    expect(finder.target.startsWith('/Users/you/Music/Discjockey/')).toBe(true);
    expect(finder.text).toBe(`Opened ${finder.target}.`);
    expect(await f.show_in_finder('t1', 'upgrade')).toMatchObject({ ok: false, kind: 'refused', message: 'That file is not there.' });   // t1 has no parked file
    let parked = '';
    const g = createFakeBridge('normal', { speed: 100, prepare: (st) => { parked = st.tracks.find((t) => t.upgrade)?.track_id ?? ''; } });
    expect(parked).not.toBe('');   // the scene has a song with a parked version
    expect(await g.show_in_finder(parked, 'upgrade')).toMatchObject({ ok: true, opened: true });
    expect(await f.open_report('not-lossless')).toMatchObject({ ok: true, target: '/Users/you/Music/Discjockey/.discjockey/not_lossless.md', opened: true });
    expect(await createFakeBridge('normal', { speed: 100, prepare: (st) => { st.tracks = []; } }).open_report('not-lossless')).toMatchObject({ ok: false, kind: 'refused' });
    expect(await f.open_licenses()).toMatchObject({ ok: true, opened: true });
    expect(await f.open_privacy_settings()).toMatchObject({ ok: true, opened: true, text: expect.stringMatching(/^Opened /) });
  });
  it('todo takes a list of groups: only those, in the page\'s order', async () => {
    const f = createFakeBridge('normal', { speed: 100 });
    const all = await f.todo('all', false);
    if (!all.ok) throw new Error();
    const some = await f.todo(['fake', 'weak'], false);
    if (!some.ok) throw new Error();
    const want = all.groups.map((g) => g.key).filter((k) => k === 'weak' || k === 'fake');
    expect(want.length).toBeGreaterThan(0);
    expect(some.groups.map((g) => g.key)).toEqual(want);
    expect(some.chips).toEqual(all.chips);
    const withAll = await f.todo(['fake', 'all'], false);
    if (!withAll.ok) throw new Error();
    expect(withAll.groups).toHaveLength(all.groups.length);
  });
  it('a write changes what the reads return (hide leaves the to-do list)', async () => {
    const evs: HubEvent[] = [];
    const f = createFakeBridge('normal', { speed: 100, emit: (e) => evs.push(e) });
    const before = await f.todo('weak', false);
    if (!before.ok) throw new Error();
    const id = before.groups[0].items[0].track_id;
    const start = await f.hide([id], true);
    if (!start.ok) throw new Error();
    expect(await f.hide([id], true)).toMatchObject({ ok: false, kind: 'busy' });
    await until(evs, (e) => e.type === 'JobFinished' && e.job_id === start.job_id);
    const after = await f.todo('weak', false);
    if (!after.ok) throw new Error();
    expect(after.groups.flatMap((g) => g.items).some((i) => i.track_id === id)).toBe(false);
  });
  it('account_sign_in: waiting, then checking, then the login is saved with its profile', async () => {
    const evs: HubEvent[] = [];
    const f = createFakeBridge('normal', { speed: 50, emit: (e) => evs.push(e) });
    const found = await f.find_logins('youtube');
    if (!found.ok) throw new Error();
    expect(found.browsers.map((b) => b.id)).toEqual(['chrome', 'safari']);
    const start = await f.account_sign_in('youtube', 'chrome', 'Profile 2');
    if (!start.ok) throw new Error();
    const done = await until(evs, (e) => e.type === 'JobFinished' && e.job_id === start.job_id);
    expect(done).toMatchObject({ ok: true, result: { saved: true, profile: 'Profile 2' } });
    expect(evs.filter((e) => e.type === 'SignInPhase').map((e) => (e as { phase: string }).phase))
      .toEqual(['waiting', 'checking']);
    const st = await f.setup_status();
    if (!st.ok) throw new Error();
    expect(st.accounts.youtube).toMatchObject({ browser: 'chrome', profile: 'Profile 2', profile_name: 'Work' });
    const d = await f.downloads_view();
    if (!d.ok) throw new Error();
    expect(d.downloads.youtube.state).toBe('on');
  });
  it('setup_account records a failed check on the saved login, like the engine; another login stays as it was', async () => {
    const evs: HubEvent[] = [];
    const f = createFakeBridge('normal', { speed: 50, emit: (e) => evs.push(e) });
    const works = { ok: true, problem: null, kbps: 256, message: '✓' };
    f._ctx.accountResult('youtube', 'safari', null, works);  // a Safari login saved earlier
    const start = await f.setup_account('youtube', 'safari');  // "Use this login": Safari can't be read now
    if (!start.ok) throw new Error();
    const done = await until(evs, (e) => e.type === 'JobFinished' && e.job_id === start.job_id);
    expect(done).toMatchObject({ ok: true, result: { saved: false, check: { problem: 'cookies_unreadable' } } });
    const d = await f.downloads_view();
    if (!d.ok) throw new Error();
    expect(d.downloads.youtube).toMatchObject({ state: 'unreadable', browser: 'safari' });
    f._ctx.accountResult('soundcloud', 'chrome', 'Profile 2', works);
    const r = f._ctx.accountResult('soundcloud', 'chrome', null, { ...works, ok: false, problem: 'not_logged_in' });
    expect(r.saved).toBe(false);
    expect(f._ctx.s.accounts.soundcloud).toMatchObject({ profile: 'Profile 2', lastCheck: { ok: true } });
    expect(f._ctx.accountResult('soundcloud', 'firefox', null, { ...works, ok: false, problem: 'no_premium' }).saved)
      .toBe(true);  // SoundCloud without Go+ is saved all the same
    // YouTube without Premium too: kept for Liked music, never a download account (no limit card)
    expect(f._ctx.accountResult('youtube', 'chrome', null, { ...works, ok: false, problem: 'no_premium' }).saved).toBe(true);
    const lim = await f.limits('youtube');
    expect(lim.ok && lim.cards.find((c) => c.service === 'youtube')?.set_up).toBe(false);
  });
  it('account_sign_in: Cancel stops only the sign-in; Safari without access ends at once', async () => {
    const evs: HubEvent[] = [];
    const f = createFakeBridge('normal', { speed: 1, emit: (e) => evs.push(e) });
    const start = await f.account_sign_in('soundcloud', 'chrome');
    if (!start.ok) throw new Error();
    await until(evs, (e) => e.type === 'SignInPhase');
    expect(await f.stop_sign_in()).toMatchObject({ ok: true, stopped: true });
    expect(await until(evs, (e) => e.type === 'JobFinished' && e.job_id === start.job_id)).toMatchObject(
      { ok: false, problem: 'stopped' });
    const evs2: HubEvent[] = [];
    const g = createFakeBridge('normal', { speed: 50, emit: (e) => evs2.push(e) });
    const s2 = await g.account_sign_in('youtube', 'safari');
    if (!s2.ok) throw new Error();
    const d2 = await until(evs2, (e) => e.type === 'JobFinished' && e.job_id === s2.job_id);
    expect(d2).toMatchObject({ ok: false, problem: 'failed' });
  });
  it('account_sign_in: a sign-in that never sees the login gives up with the 10-minute message', async () => {
    const evs: HubEvent[] = [];
    const f = createFakeBridge('normal', { speed: 50, emit: (e) => evs.push(e) });
    f._ctx.s.signInTimesOut = true;
    const start = await f.account_sign_in('youtube', 'chrome');
    if (!start.ok) throw new Error();
    const done = await until(evs, (e) => e.type === 'JobFinished' && e.job_id === start.job_id);
    expect(done).toMatchObject({ ok: false, problem: 'failed', message: "Didn't see a login in 10 minutes. Sign in again." });
    expect(evs.filter((e) => e.type === 'SignInPhase').map((e) => (e as { phase: string }).phase)).toEqual(['waiting']);
    const st = await f.setup_status();
    if (!st.ok) throw new Error();
    expect(st.accounts.youtube).toBeNull();
  });
  it('unanswered methods come back crashed, the rest still answer', async () => {
    const f = createFakeBridge('setup:unreachable', { speed: 50 });
    expect(await f.setup_status()).toMatchObject({ ok: false, kind: 'crashed' });
    expect(await f.downloads_view()).toMatchObject({ ok: true });
  });
  it('downloads_view: Qobuz on, no accounts; the library counted by rung', async () => {
    const f = createFakeBridge('normal', { speed: 50 });
    const r = await f.downloads_view();
    if (!r.ok) throw new Error();
    const d = r.downloads;
    expect(d.qobuz.state).toBe('on');
    expect(d.youtube).toMatchObject({ state: 'off', browser: null, tracks: 0 });
    expect(d.library.lossless + d.library.account + d.library.free).toBeGreaterThan(0);
    expect(d.qobuz.tracks).toBeGreaterThan(0);
    expect(d.library.total).toBe(d.library.lossless + d.library.account + d.library.free);
    expect(d.ladder.map((r) => [r.rung, r.lit])).toEqual([['qobuz', true], ['own', true], ['premium', false], ['free', true]]);
    expect(d.qobuz).toMatchObject({ name: 'Qobuz', tone: 'good', works: true });
  });
  it('downloads_view: a YouTube login kept for Liked music only is no download account, so the ladder leaves it out', async () => {
    const f = createFakeBridge('normal', { speed: 50 });
    f._ctx.accountResult('youtube', 'chrome', null, { ok: true, problem: null, kbps: 256, message: '✓' });
    f._ctx.s.accounts.youtube!.likedOnly = true;
    const r = await f.downloads_view();
    if (!r.ok) throw new Error();
    const premium = r.downloads.ladder[2];
    expect(r.downloads.youtube).toMatchObject({ state: 'on', download_account: false });
    expect(premium.lit).toBe(false);
    expect(premium.chips[0]).toMatchObject({ service: 'youtube', state: 'off', tone: 'none' });
  });
  it('downloads_view: a login kept for Liked music stays no download account through a later failed check (Settings.with_check)', async () => {
    const f = createFakeBridge('normal', { speed: 50 });
    const check = (problem: 'no_premium' | 'cookies_unreadable') => ({ ok: false, problem, kbps: null, message: '' });
    f._ctx.accountResult('youtube', 'chrome', null, check('no_premium'));
    f._ctx.accountResult('youtube', 'chrome', null, check('cookies_unreadable'));  // recorded on the saved login: its no_premium mark is gone
    const r = await f.downloads_view();
    if (!r.ok) throw new Error();
    expect(r.downloads.youtube).toMatchObject({ state: 'unreadable', download_account: false });
    f._ctx.accountResult('youtube', 'chrome', null, { ok: true, problem: null, kbps: 256, message: '' });  // Premium found: a download account
    expect(((await f.downloads_view()) as { downloads: DownloadsView }).downloads.youtube.download_account).toBe(true);
  });
  it('downloads_view: the keychain warning of a Chromium browser leaves with the first saved check in it', async () => {
    const f = createFakeBridge('normal', { speed: 50 });
    const hints = async () => {
      const r = await f.downloads_view();
      if (!r.ok) throw new Error();
      return Object.keys(r.downloads.keychain_text);
    };
    expect(await hints()).toEqual(['chrome', 'brave', 'edge']);
    f._ctx.accountResult('soundcloud', 'chrome', null, { ok: true, problem: null, kbps: 256, message: '' });
    expect(await hints()).toEqual(['brave', 'edge']);
  });
  it('downloads_view carries Spotify as the engine does: connected; left out when skipped and no line uses it; else by the Client ID', async () => {
    const spotify = async (f: ReturnType<typeof createFakeBridge>) => {
      const r = await f.downloads_view();
      if (!r.ok) throw new Error();
      return r.spotify;
    };
    expect(await spotify(createFakeBridge('normal', { speed: 50 }))).toEqual({
      state: 'connected', app: true, user: 'DJ One', text: 'Connected as DJ One.', tone: 'good', card_tone: 'good',
      title_text: 'Connected as DJ One', note_text: 'Discjockey reads your playlists from Spotify; it never changes them.',
      row_text: 'connected as DJ One' });
    const first = createFakeBridge('first_run', { speed: 50 });
    expect(await spotify(first)).toMatchObject({ state: 'not_connected', user: null });
    const start = await first.setup_skip_spotify();
    if (!start.ok) throw new Error();
    await new Promise((r) => setTimeout(r, 200));
    expect(await spotify(first)).toMatchObject({ state: 'left_out', text: expect.stringContaining('Left out:'), tone: 'none',
      card_tone: 'default', title_text: 'Left out', row_text: 'left out',
      note_text: expect.stringContaining("You chose I don't use Spotify") });
  });
  it('setup_account names an unknown browser with the words of the command line', async () => {
    const f = createFakeBridge('normal', { speed: 50 });
    expect(await f.setup_account('youtube', 'netscape' as never)).toMatchObject({ ok: false, kind: 'refused',
      message: 'netscape is not a browser Discjockey knows. Say one of: safari, chrome, firefox, brave, edge.' });
  });
  it('update_tools then rollback_tools change download_tools as the engine does', async () => {
    const evs: HubEvent[] = [];
    const f = createFakeBridge('normal', { speed: 50, emit: (e) => evs.push(e) });
    const tools = async () => {
      const t = await f.setup_check_tools();
      if (!t.ok) throw new Error();
      if (!t.download_tools) throw new Error();
      return t.download_tools.find((x) => x.name === 'yt-dlp');
    };
    expect(await tools()).toEqual({ name: 'yt-dlp', version: '2026.10.21', source: 'built_in', waiting: null, previous: null,
      value_text: '2026.10.21 (built in)' });
    const up = await f.update_tools();
    if (!up.ok) throw new Error();
    expect(await until(evs, (e) => e.type === 'JobFinished' && e.job_id === up.job_id)).toMatchObject(
      { ok: true, result: { before: { 'yt-dlp': '2026.10.21' }, after: { 'yt-dlp': '2026.10.28' }, restart: true,
        lines_text: ['yt-dlp 2026.10.21 → 2026.10.28'] } });
    expect(await tools()).toEqual({ name: 'yt-dlp', version: '2026.10.21', source: 'built_in', waiting: '2026.10.28', previous: '2026.10.21',
      value_text: '2026.10.21 (built in)' });
    const waiting = await f.setup_check_tools();
    expect(waiting).toMatchObject({ needs_reopen: true, reopen_title: 'Open Discjockey again', reopen_text: 'Quit Discjockey and open it again to start using yt-dlp 2026.10.28.',
      reopen_quit_text: 'Open Discjockey again to start using yt-dlp 2026.10.28.',
      back_text: null, back_confirm: null });  // Go back would only cancel the waiting version
    const back = await f.rollback_tools();
    if (!back.ok) throw new Error();
    expect(await until(evs, (e) => e.type === 'JobFinished' && e.job_id === back.job_id)).toMatchObject(
      { ok: true, result: { before: { 'yt-dlp': '2026.10.28' }, after: { 'yt-dlp': '2026.10.21' }, restart: false,
        lines_text: ['yt-dlp 2026.10.28 → 2026.10.21'] } });
    expect(await tools()).toEqual({ name: 'yt-dlp', version: '2026.10.21', source: 'built_in', waiting: null, previous: null,
      value_text: '2026.10.21 (built in)' });
    expect(await f.setup_check_tools()).toMatchObject({ needs_reopen: false, reopen_text: null, reopen_quit_text: null, back_confirm: null });
    const again = await f.rollback_tools();
    if (!again.ok) throw new Error();
    expect(await until(evs, (e) => e.type === 'JobFinished' && e.job_id === again.job_id))
      .toMatchObject({ ok: false, problem: 'refused' });
  });
  it('setup:soundcloud-no-go saves the SoundCloud login although the check is not ok, like the backend', async () => {
    const evs: HubEvent[] = [];
    const f = createFakeBridge('setup:soundcloud-no-go', { speed: 50, emit: (e) => evs.push(e) });
    const start = await f.setup_account('soundcloud', 'chrome');
    if (!start.ok) throw new Error();
    const done = await until(evs, (e) => e.type === 'JobFinished' && e.job_id === start.job_id);
    expect(done).toMatchObject({ ok: true, result: { service: 'soundcloud', browser: 'chrome', saved: true,
      check: { ok: false, problem: 'no_premium', kbps: 128 } } });
    const st = await f.setup_status();
    if (!st.ok) throw new Error();
    expect(st.accounts.soundcloud).toMatchObject({ browser: 'chrome' });
    // other scenarios keep the normal answer
    const evs2: HubEvent[] = [];
    const g = createFakeBridge('setup:playlists', { speed: 50, emit: (e) => evs2.push(e) });
    const s2 = await g.setup_account('soundcloud', 'chrome');
    if (!s2.ok) throw new Error();
    expect(await until(evs2, (e) => e.type === 'JobFinished' && e.job_id === s2.job_id))
      .toMatchObject({ result: { saved: true, check: { ok: true } } });
  });
  it('the console scenario refuses writes; offline refuses network reads', async () => {
    expect(await createFakeBridge('console').hide(['t2'], true)).toMatchObject({ ok: false, kind: 'console' });
    expect(await createFakeBridge('offline').search_candidates('t2')).toMatchObject({ ok: false, kind: 'offline' });
  });
  it('while a sync runs, searches, previews and uses are refused sync_running (the engine\'s use too)', async () => {
    const f = createFakeBridge('syncing');
    expect(await f.search_candidates('t2')).toMatchObject({ ok: false, kind: 'sync_running' });
    expect(await f.use_candidate('t2', { source: 'youtube_music', id: 'x' } as never)).toMatchObject({ ok: false, kind: 'sync_running' });
    expect(await f.use_link('t2', 'https://youtu.be/zzzzzzzzzzz')).toMatchObject({ ok: false, kind: 'sync_running' });
  });
  it('syncing starts with a running job that job_status shows at once', async () => {
    const f = createFakeBridge('syncing');
    const js = await f.job_status();
    if (!js.ok || !js.job) throw new Error();
    expect(js.job).toMatchObject({ kind: 'sync', running: true });
    const planned = STREAMS.sync.find((e) => e.type === 'RunStarted') as Extract<HubEvent, { type: 'RunStarted' }>;
    expect(js.job.actions).toHaveLength(planned.actions.length);
    expect(js.job.last.Progress).toMatchObject({ step: 'download' });   // mid-download, as the scenario says
    expect(await f.search_candidates('t2')).toMatchObject({ ok: false, kind: 'sync_running' });
  });
  it('gives the plan an identity: ids by folder, a plan id, the presets, and a Start that runs only that plan', async () => {
    const evs: HubEvent[] = [];
    const f = createFakeBridge('normal', { speed: 50, emit: (e) => evs.push(e) });
    const p = (await f.sync_preview()) as SyncPreview & { ok: true };
    const rows = p.groups.flatMap((g) => g.actions);
    expect(rows.every((a) => /^act:(acquire|upgrade|adopt_bought):[^:]+:\d+$/.test(a.id))).toBe(true);
    expect(new Set(rows.map((a) => a.id)).size).toBe(rows.length);
    expect(p.plan_id).toMatch(/^plan:[0-9a-f]{12}$/);
    expect(p.presets.length).toBeGreaterThan(0);
    expect(p.presets.some((x) => x.key === p.default_how_many)).toBe(true);
    expect((await f.sync_preview() as SyncPreview & { ok: true }).plan_id).toBe(p.plan_id);   // the same plan twice: the same id
    expect(await f.start_sync(null, [])).toMatchObject({ ok: false, kind: 'bad_args' });   // ids belong to a plan
    expect(await f.start_sync('plan:000000000000', [])).toMatchObject({ ok: false, kind: 'bad_args' });
    expect(await f.start_sync(p.plan_id, ['act:acquire:nope:1'])).toMatchObject({ ok: false, kind: 'refused' });
    expect(((await f.job_status()) as { last_sync: unknown }).last_sync).toBeNull();
    const start = await f.start_sync(p.plan_id, [rows[0].id]);
    if (!start.ok) throw new Error();
    expect(((await f.job_status()) as { last_sync: unknown }).last_sync).toEqual({ job: start.job_id,
      args: { plan_id: p.plan_id, selected: [rows[0].id] }, ended: null });
    await until(evs, (e) => e.type === 'JobFinished');
  });
  it('a scenario that shows a started sync names its ticked rows by id in last_sync, in the plan Start would check', async () => {
    const f = createFakeBridge('sync:own-cover');
    const p = (await f.sync_preview()) as SyncPreview & { ok: true };
    const t5 = p.groups.flatMap((g) => g.actions).find((a) => a.track_id === 't5')!;
    expect(((await f.job_status()) as { last_sync: unknown }).last_sync).toMatchObject({
      args: { plan_id: p.plan_id, selected: [t5.id] }, ended: null });
    expect(((await createFakeBridge('normal').job_status()) as { last_sync: unknown }).last_sync).toBeNull();
  });
  it('stop ends a replayed sync with exit 130', async () => {
    const evs: HubEvent[] = [];
    const f = createFakeBridge('normal', { speed: 50, emit: (e) => evs.push(e) });
    const shown = (await f.sync_preview()) as SyncPreview & { ok: true };
    const start = await f.start_sync(shown.plan_id, []);
    if (!start.ok) throw new Error();
    await until(evs, (e) => e.type === 'JobFinished');
    const s2 = await f.start_sync(shown.plan_id, [shown.groups[0].actions[0].id]);
    if (!s2.ok) throw new Error();
    await until(evs, (e) => e.type === 'ActionStarted' && e.index === 2);
    expect(await f.stop()).toMatchObject({ ok: true, stopped: true });
    const run = await until(evs, (e) => e.type === 'RunFinished', 8000);
    expect(run).toMatchObject({ exit_code: 130 });
  });
  it('reads Spotify by itself once per session; "↻ Read Spotify" still reads; Stop ends the read at once', async () => {
    const evs: HubEvent[] = [];
    const f = createFakeBridge('normal', { speed: 50, emit: (e) => evs.push(e) });
    f._ctx.s.read_status = { ...f._ctx.s.read_status, auto_read: false };  // the hub has not read by itself yet
    const first = await f.refresh(true);
    if (!first.ok) throw new Error();
    const p = await f.sync_preview();
    expect(p.ok && p.read_status.auto_read).toBe(true);
    expect(await f.stop_refresh()).toMatchObject({ ok: true, stopped: true });
    const fin = evs.find((e) => e.type === 'JobFinished' && e.job_id === first.job_id);
    expect(fin).toMatchObject({ problem: 'stopped' });
    expect(await f.refresh(true)).toMatchObject({ ok: false, kind: 'refused' }); // a stopped first read is not redone
    const manual = await f.refresh();
    if (!manual.ok) throw new Error();
    await until(evs, (e) => e.type === 'JobFinished' && e.job_id === manual.job_id);
    const js = await f.job_status();
    expect(js.ok && js.read_status.auto_read).toBe(true);
  });
});

describe('fake "None of these"', () => {
  it('is neither offered nor done for a song in no playlist (`ops.reject_problem`), and asks what else would go', async () => {
    let own = '', waiting = '', parked = '';
    const evs: HubEvent[] = [];
    const f = createFakeBridge('normal', { speed: 50, emit: (e) => evs.push(e), prepare: (s) => {
      own = s.tracks.find((t) => t.own && t.status !== 'missing' && !t.in_playlists)!.track_id;
      const t = s.tracks.find((x) => x.upgrade && x.in_playlists && !x.away && !x.missing)!;
      waiting = t.track_id;
      parked = t.upgrade!.file;
    } });
    const offered = async (id: string) => {
      const r = await f.track(id);
      if (!r.ok) throw new Error(r.message);
      return r.track.actions.map((a) => a.id);
    };
    expect(await offered(own)).not.toContain('reject_current');
    expect(await offered(waiting)).toContain('reject_current');
    expect(await f.reject_preview(own)).toMatchObject({ ok: false, message: expect.stringContaining('in no playlist') });
    expect(await f.reject_preview(waiting)).toMatchObject({ ok: true, parked,
      confirm: { title: 'None of these?', body: expect.stringContaining(parked) } });
    await f.reject_current(own);
    expect(await until(evs, (e) => e.type === 'JobFinished')).toMatchObject({ ok: false, problem: 'refused' });
  });

  it('is blocked, saying why, for a song on Never download or in switched-off playlists only', async () => {
    let never = '', off = '';
    const f = createFakeBridge('normal', { speed: 50, prepare: (s) => {
      const [a, b] = s.tracks.filter((t) => t.upgrade && t.in_playlists && !t.away && !t.missing);
      never = a.track_id;
      off = b.track_id;
      s.never = [never];
      // every playlist that holds `off` is switched off
      s.playlists = s.playlists.map((p) => ({ ...p, enabled: false }));
    } });
    const said = [[never, SEARCH_GAP.never], [off, SEARCH_GAP.switched_off]];
    for (const [id, message] of said) {
      const r = await f.track(id);
      if (!r.ok) throw new Error(r.message);
      expect(r.track.actions.find((a) => a.id === 'reject_current')).toMatchObject({ blocked: true, blocked_text: message });
      expect(await f.reject_preview(id)).toMatchObject({ ok: false, message });
    }
  });

  it('counts the Sync page\'s switches as the sync does, and takes a song with a file off Never download', async () => {
    let id = '';
    const f = createFakeBridge('normal', { speed: 50, prepare: (s) => {
      id = s.tracks.find((t) => t.upgrade && t.in_playlists && !t.away && !t.missing)!.track_id;
      s.never = [id];
      s.scope = { off: s.playlists.map((p) => `playlist:${playlistRef(p.link)}`), weekly_off: [] };
    } });
    const button = async (action: string) => {
      const r = await f.track(id);
      if (!r.ok) throw new Error(r.message);
      return r.track.actions.find((a) => a.id === action);
    };
    expect(await button('never_download')).toMatchObject({ label: 'Allow downloads', command: `track download ${id}` });
    await f.never_download([id], false);
    await vi.waitFor(async () => expect(await button('never_download')).toBeUndefined());
    expect(await button('reject_current')).toMatchObject({ blocked: true, blocked_text: SEARCH_GAP.sync_off });
    await f.set_sync_scope([], ['kind:retry']);
    await vi.waitFor(async () => expect(await button('reject_current')).toMatchObject({ blocked_text: SEARCH_GAP.retry_off }));
    expect(await f.reject_preview(id)).toMatchObject({ ok: false, message: SEARCH_GAP.retry_off });
  });
});

describe('update notice', () => {
  it('app_update: up to date in normal, a newer version in update_available', async () => {
    expect(await createFakeBridge('normal').app_update())
      .toEqual({ ok: true, state: 'up_to_date', current: '1.0.0', latest: null, url: null, about_text: 'up to date', link_text: null,
        panel_text: 'Up to date', ran_check: false, checked_at: expect.any(String), message: null });
    const r = await createFakeBridge('update_available').app_update();
    expect(r).toMatchObject({ ok: true, state: 'available', latest: '1.1.0', about_text: '1.1 is available',
      link_text: 'Discjockey 1.1 is available' });
    expect(await createFakeBridge('offline').app_update())
      .toEqual({ ok: true, state: 'unknown', current: '1.0.0', latest: null, url: null, about_text: null, link_text: null,
        panel_text: null, ran_check: false, checked_at: null, message: null });
    expect(await createFakeBridge('normal').app_update(true)).toMatchObject({ ok: true, ran_check: true, message: null });
    expect(await createFakeBridge('offline').app_update(true)).toMatchObject({ ok: true, ran_check: true, message: 'No answer: GitHub could not be reached.' });
    expect((r as { url: string }).url).toMatch(/^https:\/\/github\.com\/TheZwiss\/discjockey\/releases\/tag\//);
  });
});

describe('music folder', () => {
  it('answers no_library for library methods until a folder is chosen', async () => {
    const f = createFakeBridge('no_music');
    expect(await f.todo('all', false)).toMatchObject({ ok: false, kind: 'no_library' });
    expect((await f.setup_status()) as { next_step: string }).toMatchObject({ next_step: 'music' });
    expect(await f.set_music_folder('/Users/you/Music/Discjockey')).toMatchObject({ ok: true, restart: false });
    expect((await f.todo('all', false)).ok).toBe(true);
  });
  it('asks to restart when a bound folder changes', async () => {
    const f = createFakeBridge('normal');
    expect(await f.set_music_folder('/Users/you/Music/Other')).toMatchObject({
      ok: true, restart: true, music: { state: 'ok', path: '/Users/you/Music/Other' } });  // the folder just saved
  });
  it('names the missing folder, and refuses a path that is not absolute', async () => {
    const f = createFakeBridge('music_missing');
    expect(await f.sidebar()).toMatchObject({ ok: false, kind: 'no_library',
      message: expect.stringContaining('/Volumes/DJ SSD/Discjockey') });
    expect(await f.retry_music_folder()).toMatchObject({ ok: true, music: { state: 'missing' } });
    expect(await f.check_music_folder('Music')).toMatchObject({ usable: false, problem: 'not_absolute' });
    expect(await f.set_music_folder('Music')).toMatchObject({ ok: false, kind: 'refused' });
    expect(await f.check_music_folder('/Users/you/Music/New')).toMatchObject({ usable: true, kind: 'new' });
    expect(await f.reveal('.')).toMatchObject({ ok: false, kind: 'no_library' });
  });
  it('every library method answers no_library in no_music, with the engine message', async () => {
    const f = createFakeBridge('no_music');
    for (const name of LIBRARY_METHODS) {
      const r = await (f as any)[name]();
      expect(r, name).toMatchObject({ ok: false, kind: 'no_library',
        message: 'Choose your music folder first. It is the first step of Setup.' });
    }
  });
  it('binds another folder while the chosen one is missing, and counts nothing until then', async () => {
    const f = createFakeBridge('music_missing');
    // the reports are not counted without a music folder, as the engine does (`runs` still holds the scenario's reports)
    expect(await f.setup_status()).toMatchObject({ playlists: false, complete: false, next_step: 'music', reports_text: 'No reports yet' });
    const d = await f.downloads_view();
    expect(d.ok && d.downloads.library).toEqual({ lossless: 0, account: 0, free: 0, total: 0 });
    expect(await f.set_music_folder('/Users/you/Music/Back')).toMatchObject({ ok: true, restart: false,
      music: { state: 'ok', path: '/Users/you/Music/Back' } });
  });
  it('reports each folder kind and problem, with the engine text unless the entry has its own', async () => {
    const f = createFakeBridge('normal');
    const s = (f as any)._ctx.s;
    s.folders['/Users/you/a'] = { exists: true, usable: true, problem: null, kind: 'empty', message: null };
    s.folders['/Users/you/b'] = { exists: true, usable: true, problem: null, kind: 'discjockey_library', message: null };
    s.folders['/Users/you/c'] = { exists: true, usable: true, problem: null, kind: 'other_files', message: null };
    s.folders['/Users/you/d'] = { exists: true, usable: false, problem: 'system_folder', kind: null, message: null };
    s.folders['/Users/you/e'] = { exists: true, usable: false, problem: 'not_writable', kind: null, message: null };
    for (const [p, kind] of [['a', 'empty'], ['b', 'discjockey_library'], ['c', 'other_files']]) {
      expect(await f.check_music_folder(`/Users/you/${p}`)).toMatchObject({ usable: true, kind });
    }
    expect(await f.check_music_folder('/Users/you/d')).toMatchObject({ usable: false, problem: 'system_folder',
      message: expect.stringContaining('belongs to macOS') });
    expect(await f.set_music_folder('/Users/you/e')).toMatchObject({ ok: false, kind: 'refused',
      message: "Discjockey can't write in that folder. Choose one of your own folders." });
    expect(await f.check_music_folder('~/Music/X')).toMatchObject({ path: '/Users/you/Music/X', kind: 'new' });
    // the engine's question: the open folder (normal has one) closes the window; with other files the sentence leads
    expect(await f.check_music_folder('/Users/you/a')).toMatchObject({ path_text: '~/a', needs_yes: true,
      confirm: { title: 'Discjockey closes to use the new folder', confirm_label: 'Close and use it', tone: 'primary' } });
    expect(await f.check_music_folder('/Users/you/c')).toMatchObject({ needs_yes: true,
      confirm: { body: expect.stringMatching(/^Other files are in it\..* Your music stays where it is\./) } });
    expect(await f.check_music_folder('/Users/you/d')).toMatchObject({ needs_yes: false, confirm: null });
    expect(await f.setup_status()).toMatchObject({ music: { ready: true, path_text: '~/Music/Discjockey' } });
    expect(await createFakeBridge('no_music').setup_status()).toMatchObject({ music: { ready: false, path_text: null } });
    expect(await createFakeBridge('no_music').check_music_folder('/Users/you/Other')).toMatchObject({ needs_yes: false, confirm: null });
  });
  it('shows the music folder itself with reveal(".")', async () => {
    expect(await createFakeBridge('normal').reveal('.')).toMatchObject({ ok: true });
  });
});

describe('fake job ids', () => {
  it('are strings of the form the engine hands out (job:<8 hex>), in the answer, the events and the status', async () => {
    const evs: HubEvent[] = [];
    const f = createFakeBridge('normal', { speed: 100, emit: (e) => evs.push(e) });
    const a = await f.hide(['t1'], true);
    if (!a.ok) throw new Error();
    expect(a.job_id).toMatch(/^job:[0-9a-f]{8}$/);
    await until(evs, (e) => e.type === 'JobFinished' && e.job_id === a.job_id);
    const started = evs.find((e) => e.type === 'JobStarted');
    expect(started && started.type === 'JobStarted' && started.job_id).toBe(a.job_id);
    const b = await f.hide(['t1'], false);
    if (!b.ok) throw new Error();
    expect(b.job_id).toMatch(/^job:[0-9a-f]{8}$/);
    expect(b.job_id).not.toBe(a.job_id);
    const status = await f.job_status();
    expect(status.ok && status.job?.id).toBe(b.job_id);
  });
});

describe('fake tidy-up', () => {
  const finished = (evs: HubEvent[], id: string) => until(evs, (e) => e.type === 'JobFinished' && e.job_id === id)
    .then((e) => e as Extract<HubEvent, { type: 'JobFinished' }>);
  const make = (hooks: (s: ReturnType<typeof createFakeBridge>['_ctx']['s']) => void = () => {}) => {
    const evs: HubEvent[] = [];
    const f = createFakeBridge('normal', { speed: 100, emit: (e) => evs.push(e) });
    hooks(f._ctx.s);
    return { f, evs };
  };
  const preview = async (f: ReturnType<typeof createFakeBridge>) => {
    const p = await f.tidy_preview();
    if (!p.ok) throw new Error();
    return p;
  };

  it('the preview has rows to tick, your own placement, a taken name and an offline file', async () => {
    const { f } = make();
    const p = await preview(f);
    expect(p.rows.filter((r) => r.ticked).length).toBe(p.ticked);
    expect(p.rows.filter((r) => r.yours).length).toBeGreaterThan(0);
    expect(p.rows.map((r) => r.skip?.reason).filter(Boolean).sort()).toEqual(['name_taken', 'offline']);
    expect(p.rows.every((r) => !r.skip || !r.ticked)).toBe(true);
    expect(p.yours).toMatchObject({ header: 'You put these here', control: 'Put these in playlist order too' });
    expect(p.rows[0]).toMatchObject({ from_path: p.rows[0].path, by_rename: null });
    expect([p.empty, p.empty_text]).toEqual([false, null]);
    expect(p.rows.map((r) => r.group)).toEqual(p.rows.map((r) => (r.skip ? 'skipped' : r.yours ? 'yours' : 'main')));
    expect(p.tickable).toBe(p.rows.filter((r) => !r.skip).length);
    expect(p.count_text).toMatch(/^\d+ files? moves?\b/);
    const pl = await f.playlists();
    if (!pl.ok) throw new Error();
    expect(pl.tidy.waiting).toBe(p.ticked);
  });

  it('a selection (the window\'s ticks) lists only those rows and counts only those; an empty one is refused', async () => {
    const { f } = make();
    const all = await preview(f);
    const one = all.rows.find((r) => r.ticked)!;
    const sel = await f.tidy_preview([[one.file_id, one.from_path]]);
    if (!sel.ok) throw new Error();
    expect(sel.rows.map((r) => r.file_id)).toEqual([one.file_id]);
    expect([sel.ticked, sel.tickable, sel.count_text]).toEqual([1, 1, `1 file moves from ${one.from_text} to ${one.to_text}.`]);
    expect(sel.yours?.count).toBe(all.yours?.count);   // `yours` and `empty` stay those of every row
    expect(await f.tidy_preview([])).toMatchObject({ ok: false, message: 'No files were chosen to move.' });
  });

  it('a tidy-up moves the ticked files, logs a batch and the undo puts them back (one file moved on)', async () => {
    const { f, evs } = make();
    const seeded = await f.move_batches();
    if (!seeded.ok) throw new Error();
    expect(seeded.total).toBe(2);
    const old = seeded.batches.find((b) => b.title === 'Tidy-up')!;
    expect(old.undoable).toBe(old.moved - 1);  // one of its files was moved on by hand
    const undo = await f.undo_preview(old.id);
    if (!undo.ok) throw new Error();
    expect(undo.rows.every((r) => r.kind === 'file' && r.files === null)).toBe(true);
    expect(undo.rows.filter((r) => r.skip?.reason === 'moved_on')).toHaveLength(1);
    expect(undo.rows.find((r) => r.skip)?.skip?.text).toBe('Moved or changed since');
    expect(undo.moving).toBe(undo.rows.filter((r) => !r.skip).length);
    expect(undo.nothing_left).toBe(false);
    expect(await f.undo_preview(999)).toMatchObject({ ok: false, kind: 'refused' });
    const rows = (await preview(f)).rows.filter((r) => r.ticked);
    const start = await f.tidy_up(rows.map((r) => [r.file_id, r.from_path]));
    if (!start.ok) throw new Error();
    const done = await finished(evs, start.job_id);
    expect(done.ok).toBe(true);
    expect(done.result).toMatchObject({ title: 'Tidy-up', moved: rows.length, stopped: false, skipped: [],
      headline: `Moved ${rows.length} files.` });
    const progress = evs.filter((e) => e.type === 'MovesProgress');
    expect(progress).toHaveLength(rows.length);  // one batch: the job's numbers are the batch's
    expect(progress.map((e) => [e.job_done, e.job_total])).toEqual(progress.map((e) => [e.done, e.total]));
    expect((await preview(f)).rows.filter((r) => r.ticked)).toHaveLength(0);
    const log = await f.move_batches();
    if (!log.ok) throw new Error();
    expect(log.batches[0]).toMatchObject({ title: 'Tidy-up', moved: rows.length, undone_by: null, undoable: rows.length });
    const mine = log.batches[0].id;
    const u = await f.undo_moves(mine);
    if (!u.ok) throw new Error();
    const back = await finished(evs, u.job_id);
    expect(back.result).toMatchObject({ title: 'Undo of: Tidy-up', moved: rows.length, headline: `Moved ${rows.length} files back.` });
    expect((await preview(f)).rows.filter((r) => r.ticked)).toHaveLength(rows.length);
    const log2 = await f.move_batches();
    if (!log2.ok) throw new Error();
    expect(log2.batches.find((b) => b.id === mine)).toMatchObject({ undone_by: back.result.batch_id, undoable: 0 });
    // the engine refuses a second undo of it, naming the undo that did it, and says so in its preview
    expect(await f.undo_moves(mine)).toMatchObject({ ok: false, kind: 'refused',
      message: `These moves were undone already, by moves:${back.result.batch_id}. Nothing is left to put back.` });
    expect(await f.undo_preview(mine)).toMatchObject({ ok: true, undone_by: back.result.batch_id, nothing_left: true });
    expect((await f.move_batches() as { total: number }).total).toBe(log2.total);  // no batch of the refused undo
  });

  it('a file that changed since the list was shown is skipped, and malformed moves are refused', async () => {
    const { f, evs } = make();
    const row = (await preview(f)).rows.find((r) => r.ticked)!;
    const start = await f.tidy_up([[row.file_id, 'Library/Somewhere/else.aiff']]);
    if (!start.ok) throw new Error();
    const done = await finished(evs, start.job_id);
    expect(done.result).toMatchObject({ moved: 0, headline: 'Moved 0 files. 1 not moved:' });
    expect(done.result.skipped[0].text).toBe('Changed since the list was shown');
    expect(done.result.batch_id).toBeNull();  // nothing moved: no batch is kept, the skip is still listed
    const total = (await f.move_batches() as { total: number }).total;
    const again = await f.tidy_up([[row.file_id, 'Library/Somewhere/else.aiff']]);
    if (!again.ok) throw new Error();
    await finished(evs, again.job_id);
    expect((await f.move_batches() as { total: number }).total).toBe(total);
    for (const bad of [null, [], [[1]], [['1', 'a']], [[1, '']]]) {
      expect(await f.tidy_up(bad as never)).toMatchObject({ ok: false, kind: 'refused' });
    }
  });

  it('the job counts what the engine counts (tests/test_tidy.py, the same numbers): a tidy-up every move it was asked, an undo only the rows that go back', async () => {
    const { f, evs } = make();
    const old = (await f.move_batches() as { batches: { id: number; title: string }[] }).batches.find((x) => x.title === 'Tidy-up')!;
    const steps = () => evs.filter((e) => e.type === 'MovesProgress').map((e) => [e.done, e.total, e.job_done, e.job_total]);
    // a tidy-up of two files, one of which changed since the list: the skipped one is a move of the run, "2 of 2"
    const [a, b] = (await preview(f)).rows.filter((r) => r.ticked);
    const t = await f.tidy_up([[a.file_id, a.from_path], [b.file_id, 'Library/Somewhere/else.aiff']]);
    if (!t.ok) throw new Error();
    expect((await finished(evs, t.job_id)).result).toMatchObject({ moved: 1, skipped: [{ reason: 'changed' }] });
    expect(steps()).toEqual([[1, 2, 1, 2], [2, 2, 2, 2]]);
    expect(evs.filter((e) => e.type === 'MovesProgress').map((e) => e.outcome)).toEqual(['moved', 'skipped']);  // the skipped one shows no tick
    // the undo of the seeded tidy-up (three moves, one file moved on by hand): the page lists the two rows that go back
    evs.length = 0;
    const u = await f.undo_moves(old.id);
    if (!u.ok) throw new Error();
    expect((await finished(evs, u.job_id)).result).toMatchObject({ moved: 2, skipped: [{ reason: 'moved_on' }] });
    expect(steps()).toEqual([[1, 2, 1, 2], [2, 2, 2, 2]]);
  });

  it('the log says when a batch ran and what its Undo can do, and a result says why its Undo is off', async () => {
    const { f, evs } = make();
    const log = await f.move_batches();
    if (!log.ok) throw new Error();
    expect(log.batches.map((b) => [b.title, b.when_text])).toEqual([['Saved playlists', expect.stringMatching(/^(Today|Yesterday) \d\d:\d\d$/)],
      ['Tidy-up', expect.stringMatching(/^[A-Z][a-z]{2} \d+\s[A-Z][a-z]{2}(\s\d{4})?$/)]]);  // an hour ago, two days ago
    expect(log.batches.every((b) => b.blocked === !b.undoable && b.undo_text === (b.undoable ? b.summary : 'Nothing left to undo'))).toBe(true);
    expect(log.batches.map((b) => b.blocked_text)).toEqual(log.batches.map((b) => (b.undoable ? null : 'Nothing left to undo')));
    const moved = await f.tidy_up([[1, 'Library/Somewhere/else.aiff']]);
    if (!moved.ok) throw new Error();
    expect((await finished(evs, moved.job_id)).result).toMatchObject({ batch_id: null, undo_blocked_text: 'Nothing left to undo' });
    const row = (await preview(f)).rows.find((r) => r.ticked)!;
    const ok = await f.tidy_up([[row.file_id, row.from_path]]);
    if (!ok.ok) throw new Error();
    expect((await finished(evs, ok.job_id)).result).toMatchObject({ undo_blocked_text: null });
    const undo = await f.undo_preview(log.batches[1].id);
    if (!undo.ok) throw new Error();
    expect(undo).toMatchObject({ nothing_left_text: null, confirm_text: `Move ${undo.moving} files back` });
  });

  it('hooks: a failing move, a stopped batch and no rows', async () => {
    const failing = make((s) => { s.tidy.failMove = 1; });
    const rows = (await preview(failing.f)).rows.filter((r) => r.ticked);
    const a = await failing.f.tidy_up(rows.map((r) => [r.file_id, r.from_path]));
    if (!a.ok) throw new Error();
    const failed = await finished(failing.evs, a.job_id);
    expect(failed.ok).toBe(true);
    expect(failed.result.skipped.map((x: { text: string }) => x.text)).toEqual(["Couldn't move it: the drive is full"]);
    const stopped = make((s) => { s.tidy.stopAfter = 1; });
    const b = await stopped.f.tidy_up((await preview(stopped.f)).rows.filter((r) => r.ticked).map((r) => [r.file_id, r.from_path]));
    if (!b.ok) throw new Error();
    const cut = await finished(stopped.evs, b.job_id);
    expect(cut).toMatchObject({ ok: false, problem: 'stopped' });
    expect(cut.result).toMatchObject({ stopped: true, moved: 1 });
    expect(cut.result.skipped[0].text).toBe('Not moved: the moves were stopped first');
    const none = make((s) => { s.tidy.noRows = true; });
    expect(await preview(none.f)).toMatchObject({ rows: [], ticked: 0, tickable: 0, count_text: null, empty: true,
      empty_text: 'Every file is where the playlist order puts it.' });
  });

  it('only your own placements left: the preview says so and the button stays usable', async () => {
    const { f } = make();
    const rows = (await preview(f)).rows;
    for (const r of rows) if (!r.yours) f._ctx.s.tidy.placed[r.track_id] = 'user';
    const p = await preview(f);
    expect(p.ticked).toBe(0);
    expect(p.empty).toBe(true);
    expect(p.empty_text).toMatch(/files are where you put them, not where the playlist order puts them\.$/);
  });

  it('the save preview sends tidy rows and rename offers, and the save asks the question', async () => {
    const { f, evs } = make();
    const pl = await f.playlists();
    if (!pl.ok) throw new Error();
    const lines = pl.rows.map((r) => ({ folder: r.folder, link: r.link, enabled: r.enabled }));
    const swapped = [lines[1], lines[0], ...lines.slice(2)];
    const c = await f.preview_playlist_change(swapped);
    if (!c.ok) throw new Error();
    expect('moves' in c).toBe(false);
    expect(c.kind).toBe('moves');
    expect(c.tidy!.headline).toMatch(/^\d+ files? would sit in a different folder$/);
    expect(c.headline).toBe(c.tidy!.headline);
    expect(c.checklist).toEqual(['No downloads, no Qobuz quota used', 'Nothing is deleted', 'Files move only if you choose to',
      'Moves can be undone on this page']);
    const renamed = lines.map((l, i) => (i === 0 ? { ...l, folder: 'Hard_New' } : l));
    const r = await f.preview_playlist_change(renamed);
    if (!r.ok) throw new Error();
    expect(r.kind).toBe('rename');
    expect(r.renames[0]).toMatchObject({ from: 'Hard_Bounce', to: 'Hard_New', offered: true, why_not: null,
      option: 'Rename the folder on disk too' });
    // the rename on disk covers the files that sit in the folder; a file put elsewhere moves on its own
    const inFolder = (x: { from: string }) => x.from.replace(/\/not_lossless$/, '') === 'Hard_Bounce';
    expect(r.tidy!.rows.filter(inFolder).length).toBeGreaterThan(0);
    expect(r.tidy!.rows.every((x) => x.by_rename === (inFolder(x) ? 'Hard_Bounce' : null))).toBe(true);
    // every offer has an id: the offered folder rename first, then each file that can move (the engine's `save_items`)
    expect(r.items.map((i) => i.key)).toEqual(['rename:Hard_Bounce', ...r.tidy!.rows.map((x) => `file:${x.file_id}`)]);
    expect(r.items[0]).toMatchObject({ kind: 'rename', from: 'Hard_Bounce', to: 'Hard_New', file_id: null, ticked: true, by_rename: null });
    expect(r.items[1]).toMatchObject({ kind: 'move', from_path: r.tidy!.rows[0].from_path, by_rename: r.tidy!.rows[0].by_rename, files: null });
    expect(c.items.every((i) => i.kind === 'move')).toBe(true);  // a change with no rename offers only files
    // the count line is the answer's to the save question: the default save, the window's own answer, or none (leave)
    expect(r.tidy!.count_text).toMatch(/^\d+ files? moves?\b/);
    const sentRows = r.tidy!.rows.map((x): [number, string] => [x.file_id, x.from_path]);
    const asked = async (files: SaveFiles) => { const x = await f.preview_playlist_change(renamed, null, false, files); if (!x.ok) throw new Error(); return x.tidy!.count_text; };
    expect(await asked({ choice: 'move' })).toBe(r.tidy!.count_text);
    expect(await asked({ choice: 'leave' })).toBeNull();
    expect(await asked({ choice: 'move', renames: [['Hard_Bounce', 'Hard_New']], moves: sentRows.filter((_, i) => r.tidy!.rows[i].ticked && !r.tidy!.rows[i].by_rename) })).toBe(r.tidy!.count_text);
    expect(await asked({ choice: 'move', renames: [], moves: sentRows.filter((_, i) => r.tidy!.rows[i].ticked) }))
      .toBe(await asked({ choice: 'move', no_rename: true }));
    expect(await asked({ choice: 'move', renames: [], moves: [] })).toBeNull();
    const v = pl.version;
    const save = await f.save_playlists(renamed, v, { choice: 'move', renames: [['Hard_Bounce', 'Hard_New']], moves: [] });
    if (!save.ok) throw new Error();
    const done = await finished(evs, save.job_id);
    expect(done.ok).toBe(true);
    const folders = await f.library('all', null, '', 'all', 'artist');
    if (!folders.ok) throw new Error();
    const carried = folders.rows.filter((x) => x.path?.startsWith('Library/Hard_New/')).length;
    expect(carried).toBeGreaterThan(1);
    // a folder move counts the files it carried, in the result, the log and the undo preview
    expect(done.result.batches[0]).toMatchObject({ title: 'Renamed Hard_Bounce to Hard_New', moved: carried });
    expect(done.result.batches[0].headline).toBe(`Moved ${carried} files.`);
    const log = await f.move_batches();
    if (!log.ok) throw new Error();
    expect(log.batches.find((b) => b.id === done.result.batches[0].batch_id)!.summary).toBe(`${carried} files moved`);
    const undo = await f.undo_preview(done.result.batches[0].batch_id);
    if (!undo.ok) throw new Error();
    expect(undo.rows).toMatchObject([{ kind: 'folder', files: carried, name_text: 'Hard_Bounce, the whole folder', from_text: 'Hard_New', to_text: 'Hard_Bounce' }]);
    // the job's numbers over the batches of the save, and the sums of its result
    const steps = evs.filter((e) => e.type === 'MovesProgress');
    expect(steps.map((e) => [e.job_done, e.job_total])).toEqual([[1, 1]]);  // the one rename is the one move asked
    expect(done.result).toMatchObject({ moved: carried, undo_batch: done.result.batches[0].batch_id, undo_list: false });
    expect(undo.moving).toBe(carried);
  });

  it('the preview carries the lines after the change, the file version and the tidy notes; rows number their place from 1', async () => {
    const { f } = make();
    const pl = await f.playlists();
    if (!pl.ok) throw new Error();
    expect(pl.rows.map((r) => r.place)).toEqual(pl.rows.map((_, i) => i + 1));
    const lines = pl.rows.map((r) => ({ folder: r.folder, link: r.link, enabled: r.enabled }));
    const swapped = [lines[1], lines[0], ...lines.slice(2)];
    const c = await f.preview_playlist_change(swapped, null, true);
    if (!c.ok) throw new Error();
    expect(c.lines).toEqual(swapped);
    expect(c.version).toBe(pl.version);
    expect(c.tidy!.rekordbox).toEqual(['rekordbox may show the moved tracks as missing.',
      'Its Relocate finds them again by file name: Discjockey never renames them.']);
    expect(c.tidy!.undo_note).toBe('You can undo this afterwards.');
    // `lines` null is the file's own lines
    const own = await f.preview_playlist_change(null);
    if (!own.ok) throw new Error();
    expect(own.lines).toEqual(lines);
  });

  it('a save that leaves out the renames and moves takes every one the question offers', async () => {
    const { f, evs } = make();
    const pl = await f.playlists();
    if (!pl.ok) throw new Error();
    const lines = pl.rows.map((r) => ({ folder: r.folder, link: r.link, enabled: r.enabled }));
    const swapped = [lines[1], lines[0], ...lines.slice(2)];
    const c = await f.preview_playlist_change(swapped);
    if (!c.ok) throw new Error();
    const offered = c.tidy!.rows.filter((r) => r.ticked && !r.skip).length;
    expect(offered).toBeGreaterThan(0);
    const save = await f.save_playlists(swapped, pl.version, { choice: 'move' });
    if (!save.ok) throw new Error();
    const done = await finished(evs, save.job_id);
    expect(done.ok).toBe(true);
    expect(done.result.batches[0]).toMatchObject({ moved: offered });
  });

  it('a Stop during the save wait saves the file, runs no batch and ends stopped with the new version', async () => {
    const { f, evs } = make();
    const pl = await f.playlists();
    if (!pl.ok) throw new Error();
    const lines = pl.rows.map((r) => ({ folder: r.folder, link: r.link, enabled: r.enabled }));
    const swapped = [lines[1], lines[0], ...lines.slice(2)];
    const rows = (await preview(f)).rows;
    const save = await f.save_playlists(swapped, pl.version, { choice: 'move', renames: [], moves: rows.map((r) => [r.file_id, r.from_path]) });
    if (!save.ok) throw new Error();
    expect(await f.stop()).toMatchObject({ ok: true, stopped: true });
    const done = await finished(evs, save.job_id);
    expect(done).toMatchObject({ ok: false, problem: 'stopped' });
    const after = await f.playlists();
    if (!after.ok) throw new Error();
    expect(after.version).not.toBe(pl.version);
    expect(done.result).toEqual({ version: after.version, batches: [], moved: 0, moves_skipped: [], undo_batch: null,
      undo_list: false, undo_blocked_text: 'Nothing left to undo' });
  });

  it('save checks folder names by the real rules and undo refuses a batch nobody recorded', async () => {
    const { f } = make();
    const pl = await f.playlists();
    if (!pl.ok) throw new Error();
    const lines = pl.rows.map((r) => ({ folder: r.folder, link: r.link, enabled: r.enabled }));
    const named = (folder: string) => [{ ...lines[0], folder }, ...lines.slice(1)];
    for (const bad of ['a/b', 'a\\b', 'a:b', '.hidden', '..', 'Not_Lossless', 'x'.repeat(101)]) {
      expect(await f.save_playlists(named(bad), pl.version, null), bad).toMatchObject({ ok: false, kind: 'refused' });
    }
    expect(await f.save_playlists(named('Caf\u00e9, 2024 (live)'), pl.version, null)).toMatchObject({ ok: true });
    expect(await f.undo_moves(9999)).toMatchObject({ ok: false, kind: 'refused', message: 'Discjockey has no record of these moves.' });
  });

  it('save with leave makes the retargeted files yours; malformed answers are refused', async () => {
    const { f, evs } = make();
    const pl = await f.playlists();
    if (!pl.ok) throw new Error();
    const lines = pl.rows.map((r) => ({ folder: r.folder, link: r.link, enabled: r.enabled }));
    const swapped = [lines[1], lines[0], ...lines.slice(2)];
    const before = (await preview(f)).rows.length;
    for (const bad of ['move', { choice: 'x' }, { choice: 'move', moves: [[1]] }, { choice: 'move', renames: [['a']] }]) {
      expect(await f.save_playlists(swapped, pl.version, bad as never)).toMatchObject({ ok: false, kind: 'refused' });
    }
    const save = await f.save_playlists(swapped, pl.version, { choice: 'leave', renames: [], moves: [] });
    if (!save.ok) throw new Error();
    const done = await finished(evs, save.job_id);
    expect(done.result.batches).toEqual([]);
    const after = await preview(f);
    expect(after.rows.length).toBeGreaterThan(before);  // the retargeted files sit where they were, as yours
    expect(after.rows.filter((r) => r.yours).length).toBeGreaterThan(0);
  });
});

describe('fake backend: Qobuz playlists (stage 3)', () => {
  it('lists a Qobuz playlist row with its ref, service and hint', async () => {
    const f = createFakeBridge('normal');
    const pl = await f.playlists();
    if (!pl.ok) throw new Error();
    const row = pl.rows.find((r) => r.service === 'qobuz')!;
    expect(row).toMatchObject({ link: 'https://open.qobuz.com/playlist/900000001', playlist_id: 'qobuz:900000001',
      service_name: 'Qobuz' });
    expect(row.info).toMatchObject({ owner_name: 'Example Curator', readable: true });
    expect(row.info!.hint).toMatch(/public/);
    expect(pl.rows.find((r) => r.service === 'spotify')).toMatchObject({ service_name: 'Spotify',
      playlist_id: '0DiscjockeyExampleList' });
  });
  it('a track of the Qobuz playlist links to Qobuz, the others to Spotify', async () => {
    const f = createFakeBridge('normal');
    const q = await f.track('qobuz:112358');
    const sp = await f.track('t1');
    if (!q.ok || !sp.ok) throw new Error();
    expect(q.track.track_link).toEqual({ url: 'https://open.qobuz.com/track/112358', label: 'Open in Qobuz', service: 'qobuz' });
    expect(sp.track.track_link).toEqual({ url: 'https://open.spotify.com/track/t1', label: 'Open in Spotify', service: 'spotify' });
  });
  it("a Library row carries its track_link, the same as the details' (the row menu needs no call)", async () => {
    const f = createFakeBridge('normal');
    const lib = await f.library('all', null, '', 'all', null);
    if (!lib.ok) throw new Error();
    expect(lib.rows.length).toBeGreaterThan(0);
    for (const r of lib.rows) {
      const d = await f.track(r.track_id);
      if (!d.ok) throw new Error();
      expect(r.track_link).toEqual(d.track.track_link);
    }
    expect(lib.rows.find((r) => r.track_id === 'qobuz:112358')?.track_link?.service).toBe('qobuz');
  });
  it('add_playlist reads a Qobuz link; qobuz_unreadable answers the Qobuz words; qobuz_not_connected asks to connect', async () => {
    const link = 'https://open.qobuz.com/playlist/777000123';
    const read = await createFakeBridge('normal', { speed: 50 }).add_playlist(link);
    expect(read).toMatchObject({ ok: true, playlist_id: 'qobuz:777000123', service: 'qobuz', service_name: 'Qobuz',
      readable: true });
    expect(await createFakeBridge('qobuz_unreadable', { speed: 50 }).add_playlist(link)).toEqual({ ok: false,
      kind: 'playlist_unreadable', service: 'qobuz', said: expect.objectContaining({ title_text: "A playlist can't be read." }),
      message: "Qobuz doesn't show this playlist. It must be public or one of yours. Check the link." });
    expect(await createFakeBridge('qobuz_not_connected', { speed: 50 }).add_playlist(link)).toMatchObject({ ok: false,
      kind: 'not_set_up', service: 'qobuz' });
    const sp = await createFakeBridge('normal', { speed: 50 }).add_playlist('https://open.spotify.com/playlist/37i9dQZF1DX');
    expect(sp).toMatchObject({ ok: true, playlist_id: '37i9dQZF1DX', service: 'spotify' });
  });
  it('add_playlist reads SoundCloud and YouTube Music links; the scenarios answer W5 and W18; the engine words for a refusal', async () => {
    const f = createFakeBridge('normal', { speed: 50 });
    expect(await f.add_playlist('https://soundcloud.com/Example-Label/sets/Example-Set')).toMatchObject({ ok: true,
      playlist_id: 'soundcloud:example-label/sets/example-set', service: 'soundcloud', service_name: 'SoundCloud',
      link: 'https://soundcloud.com/example-label/sets/example-set', readable: true });
    expect(await f.add_playlist('https://soundcloud.com/you/likes')).toMatchObject({ ok: true,
      playlist_id: 'soundcloud:example-dj/likes', info: { name: "Example DJ's likes", track_count: null } });
    expect(await f.add_playlist('https://on.soundcloud.com/abc123')).toMatchObject({ ok: true, service: 'soundcloud' });
    expect(await f.add_playlist('https://music.youtube.com/playlist?list=PLEXAMPLE0001&si=x')).toMatchObject({
      ok: true, playlist_id: 'youtube_music:PLEXAMPLE0001', service: 'youtube_music', service_name: 'YouTube Music',
      link: 'https://music.youtube.com/playlist?list=PLEXAMPLE0001' });
    expect(await f.add_playlist('https://www.youtube.com/watch?v=EXAMPLEid01&list=RDEXAMPLEmix')).toMatchObject({
      ok: false, kind: 'playlist_unreadable', service: 'youtube_music' });
    expect(await createFakeBridge('soundcloud_unreadable', { speed: 50 })
      .add_playlist('https://soundcloud.com/example-label/sets/example-set')).toEqual({ ok: false,
      kind: 'playlist_unreadable', service: 'soundcloud', said: expect.any(Object), message: "SoundCloud doesn't show this playlist. It may be "
        + 'private or removed; for a private set, use its private share link.' });
    expect(await createFakeBridge('youtube_mix_refused', { speed: 50 })
      .add_playlist('https://music.youtube.com/playlist?list=PLEXAMPLE0001')).toEqual({ ok: false,
      kind: 'playlist_unreadable', service: 'youtube_music', said: expect.any(Object), message: 'This is a YouTube mix, which changes every '
        + 'time it plays. Save its songs to a playlist and paste that link.' });
    expect(await f.add_playlist('https://example.com/x')).toEqual({ ok: false, kind: 'refused', said: expect.any(Object),
      message: "That isn't a playlist link Discjockey can read. Open the playlist in Spotify, Qobuz, SoundCloud or "
        + 'YouTube Music, choose Share, then Copy link, and paste it here.' });
  });
  it('words every problem it answers, and every job that did not go well, as the engine does', async () => {
    const refused = await createFakeBridge('qobuz_not_connected', { speed: 50 })
      .add_playlist('https://open.qobuz.com/playlist/777000123');
    expect(refused).toMatchObject({ ok: false, said: { title_text: "Qobuz isn't connected.", detail_text: null,
      action: { label: 'Connect Qobuz →', goto: 'settings_qobuz' } } });
    const events: HubEvent[] = [];
    const f = createFakeBridge('normal', { speed: 1, emit: (e) => events.push(e) });
    await f.refresh();
    await f.stop_refresh();
    expect(events.find((e) => e.type === 'JobFinished')).toMatchObject({ problem: 'stopped', said: {
      title_text: 'Stopped. Nothing was left half-done.', detail_text: null, action: null } });
    // the recorded streams predate `said`: replayed, their lines carry it too
    for (const e of [...STREAMS.sync, ...STREAMS.stopped]) if (e.type === 'JobFinished') expect(e).toHaveProperty('said', null);
  });
  it('a track of each new service links to its own page', async () => {
    const f = createFakeBridge('normal');
    for (const [id, label] of [['soundcloud:900000101', 'Open in SoundCloud'], ['soundcloud:900000102', 'Open in SoundCloud'],
      ['youtube_music:EXAMPLEid01', 'Open in YouTube Music']] as const) {
      const r = await f.track(id);
      if (!r.ok) throw new Error();
      expect(r.track.track_link?.label).toBe(label);
    }
  });
  it('the read status names the services; qobuz_not_connected has Qobuz unconnected and the problem about it', async () => {
    const ok = await createFakeBridge('normal').dashboard();
    const bad = await createFakeBridge('qobuz_not_connected').dashboard();
    if (!ok.ok || !bad.ok) throw new Error();
    expect(ok.read_status).toMatchObject({ problem: null, problem_service: null });
    expect(ok.read_status.services.map((x) => [x.service, x.connected])).toEqual([['spotify', true], ['qobuz', true],
      ['soundcloud', true], ['youtube_music', true]]);   // the last two are read without a login
    expect(bad.read_status.services.find((x) => x.service === 'qobuz')).toMatchObject({ name: 'Qobuz', connected: false });
    expect(bad.read_status).toMatchObject({ problem: 'not_set_up', problem_service: 'qobuz' });
  });
  it('setup_skip_spotify counts the Spotify step as done', async () => {
    const evs: HubEvent[] = [];
    const f = createFakeBridge('first_run', { speed: 50, emit: (e) => evs.push(e) });
    const before = await f.setup_status();
    if (!before.ok) throw new Error();
    expect(before).toMatchObject({ spotify_skipped: false, next_step: 'spotify' });
    const start = await f.setup_skip_spotify();
    if (!start.ok) throw new Error();
    const done = await until(evs, (e) => e.type === 'JobFinished' && e.job_id === start.job_id);
    expect(done).toMatchObject({ kind: 'setup_skip_spotify', ok: true });
    const after = await f.setup_status();
    if (!after.ok) throw new Error();
    expect(after.spotify_skipped).toBe(true);
    expect(after.next_step).not.toBe('spotify');
  });
});

describe('fake Playlists draft (issue 39 V6.9): the engine\'s refusals, change words and confirms', () => {
  const make = () => {
    const evs: HubEvent[] = [];
    return { f: createFakeBridge('normal', { speed: 100, emit: (e) => evs.push(e) }), evs };
  };
  const SP = 'https://open.spotify.com/playlist/';
  const FRESH = `${SP}${'4'.repeat(22)}`;

  it('add_playlist refuses a playlist the draft lists, however it is written, and carries its words otherwise', async () => {
    const { f } = make();
    const pl = await f.playlists();
    if (!pl.ok) throw new Error();
    const draft = pl.rows.map((r) => ({ folder: r.folder, link: r.link, enabled: r.enabled }));
    expect(await f.add_playlist(`${draft[0].link}?si=zzz`, draft)).toMatchObject({
      ok: false, kind: 'exists', message: 'This playlist is already in your list.' });
    const spotify = draft.find((l) => l.link.startsWith(SP))!;
    expect(await f.add_playlist(`spotify:playlist:${spotify.link.slice(SP.length)}`, draft)).toMatchObject({ ok: false, kind: 'exists' });
    expect(await f.add_playlist(spotify.link)).toMatchObject({ ok: true });  // `playlist check` names no draft
    const added = await f.add_playlist(FRESH, draft);
    if (!added.ok) throw new Error();
    expect(added).toMatchObject({ info_text: '"Name of 4444" · yours', info_tone: 'muted', found_text: 'Spotify · yours · 24 tracks',
      read_text: 'Discjockey can read this playlist' });
  });

  it('preview_playlist_change applies an add and a rename to the draft, refusing with the list\'s own words', async () => {
    const { f } = make();
    const pl = await f.playlists();
    if (!pl.ok) throw new Error();
    const draft = pl.rows.map((r) => ({ folder: r.folder, link: r.link, enabled: r.enabled }));
    const add = (folder: string, url = FRESH) => f.preview_playlist_change(draft, { op: 'add', url, folder }, true);
    const rename = (folder: string) => f.preview_playlist_change(draft, { op: 'rename', playlist: `playlist:${draft[0].folder}`, folder }, true);
    expect(await add('Fresh', `${draft[0].link}?si=1`)).toMatchObject({ ok: false, kind: 'refused', message: 'This playlist is already in your list.' });
    for (const [folder, words] of [['', 'A folder name is needed.'], ['a/b', 'A folder name can\'t contain "/".'], ['..', 'Pick another folder name.'],
      [draft[1].folder.toUpperCase(), `Another playlist already uses the folder ${draft[1].folder}.`]] as const) {
      expect(await add(folder), folder).toMatchObject({ ok: false, message: words });
      expect(await rename(folder), folder).toMatchObject({ ok: false, message: words });
    }
    const nfd = 'Cafe\u0301';
    const added = await add(`  ${nfd} `);
    if (!added.ok) throw new Error();
    expect(added.lines.at(-1)).toEqual({ folder: 'Caf\u00e9', link: FRESH, enabled: true });
    const renamed = await rename(draft[0].folder.toLowerCase());  // its own name in another case is fine
    if (!renamed.ok) throw new Error();
    expect(renamed.lines[0].folder).toBe(draft[0].folder.toLowerCase());
  });

  it('the change says the words of its heads, the line its op wrote, and works as the engine in the refusals\' order', async () => {
    const { f } = make();
    const pl = await f.playlists();
    if (!pl.ok) throw new Error();
    expect(pl.rows_text).toBe(pl.rows.length === 1 ? '1 playlist' : `${pl.rows.length} playlists`);
    expect(pl.overlap_count).toBe(pl.overlaps.length);
    expect(pl.overlap_unit).toBe(pl.overlap_count === 1 ? 'track' : 'tracks');
    expect(pl.overlap_text).toBe(pl.overlap_count ? 'in several playlists, downloaded once' : 'in several playlists');
    expect(pl.rows.every((r) => r.off_text === 'switched off · files stay')).toBe(true);
    const draft = pl.rows.map((r) => ({ folder: r.folder, link: r.link, enabled: r.enabled }));
    const swapped = await f.preview_playlist_change([draft[1], draft[0], ...draft.slice(2)], null, true);
    if (!swapped.ok) throw new Error();
    const shown = swapped.folders.filter((x) => x.shown).length;
    expect(swapped.folders_text).toBe(shown === 0 ? null : shown === 1 ? '1 folder changes' : `${shown} folders change`);
    expect(swapped.checklist_text).toBe(`${swapped.checklist.join('. ')}.`);
    expect(swapped.changed).toBeNull();
    const renamed = await f.preview_playlist_change(draft, { op: 'rename', playlist: draft[0].link, folder: 'Renamed_By_Link' });
    if (!renamed.ok) throw new Error();  // the engine's `find` takes a link too
    expect(renamed.changed).toEqual({ ...draft[0], folder: 'Renamed_By_Link' });
    expect(await f.preview_playlist_change(draft, { op: 'add', url: FRESH, folder: 'X', at: 99 })).toMatchObject({
      ok: false, message: `A place in your playlists goes from 1 to ${draft.length + 1}.` });
    const syncing = createFakeBridge('syncing');
    const bad = { op: 'rename', playlist: 'nobody', folder: 'Z' } as const;
    // a running sync refuses a reading preview before the change is looked at, and a preview that reads nothing is no refusal
    expect(await syncing.preview_playlist_change(null, bad, true)).toMatchObject({ ok: false, kind: 'sync_running' });
    expect(await syncing.preview_playlist_change(null, bad, false)).toMatchObject({ ok: false, kind: 'refused' });
    expect(await syncing.add_playlist(pl.rows[0].link, draft)).toMatchObject({ ok: false, kind: 'sync_running' });
  });

  it('the change carries each folder\'s delta and whether to show it, its routes and the head of them', async () => {
    const { f } = make();
    const pl = await f.playlists();
    if (!pl.ok) throw new Error();
    const draft = pl.rows.map((r) => ({ folder: r.folder, link: r.link, enabled: r.enabled }));
    const off = await f.preview_playlist_change(draft.map((l, i) => (i === 0 ? { ...l, enabled: false } : l)), null, true);
    if (!off.ok) throw new Error();
    expect(off.folders.every((x) => x.delta === x.after - x.before)).toBe(true);
    expect(off.folders.find((x) => x.folder === draft[0].folder)).toMatchObject({ shown: false });  // a switched-off playlist's folder is no change to show
    const swapped = await f.preview_playlist_change([draft[1], draft[0], ...draft.slice(2)], null, true);
    if (!swapped.ok) throw new Error();
    const n = swapped.routes.flatMap((r) => r.tracks).length;
    expect(swapped.reroutes_text).toBe(n === 0 ? null : n === 1 ? '1 track moves' : `${n} tracks move`);
  });

  it('a saved row carries its remove question with its saved folder; an add op saves without lines or a version', async () => {
    const { f, evs } = make();
    const pl = await f.playlists();
    if (!pl.ok) throw new Error();
    expect(pl.rows.map((r) => r.remove_confirm.body)).toEqual(pl.rows.map((r) => `Its files stay in Library/${r.folder}.`));
    expect(pl.rows[0].remove_confirm).toMatchObject({ title: 'Remove this playlist from Discjockey?', confirm_label: 'Remove', tone: 'danger' });
    expect(await f.save_playlists(null, null, null, { op: 'add', url: `${pl.rows[0].link}?si=1`, folder: 'Other' })).toMatchObject({
      ok: false, message: 'This playlist is already in your list.' });
    const saved = await f.save_playlists(null, null, null, { op: 'add', url: FRESH, folder: 'Setup_Added' });
    if (!saved.ok) throw new Error();
    await until(evs, (e) => e.type === 'JobFinished' && e.job_id === saved.job_id);
    const after = await f.playlists();
    if (!after.ok) throw new Error();
    expect(after.rows.map((r) => r.folder)).toEqual([...pl.rows.map((r) => r.folder), 'Setup_Added']);
  });
});

describe('fake Sync scope (issue 39 V2.5b)', () => {
  it('a switch persists through sync_scope(): off adds in order with names and labels, on takes it back', async () => {
    const evs: HubEvent[] = [];
    const f = createFakeBridge('normal', { speed: 50, emit: (e) => evs.push(e) });
    expect(await f.sync_scope()).toEqual({ ok: true, off: [], weekly_off: [] });
    const first = await f.set_sync_scope([], ['playlist:0DiscjockeyExampleList', 'kind:weekly', 'folder:Library/Hard_Bounce']);
    if (!first.ok) throw new Error();
    const done = await until(evs, (e) => e.type === 'JobFinished' && e.job_id === first.job_id);
    expect(done).toMatchObject({ kind: 'set_sync_scope', ok: true });
    const want = { off: [{ target: 'playlist:0DiscjockeyExampleList', name: expect.any(String) },
      { target: 'folder:Library/Hard_Bounce', name: 'Hard_Bounce' }], weekly_off: [{ kind: 'weekly', label: 'Weekly checks' }] };
    expect(await f.sync_scope()).toMatchObject(want);
    const second = await f.set_sync_scope(['kind:weekly', 'playlist:0DiscjockeyExampleList'], []);
    if (!second.ok) throw new Error();
    await until(evs, (e) => e.type === 'JobFinished' && e.job_id === second.job_id);
    expect(await f.sync_scope()).toEqual({ ok: true, off: [{ target: 'folder:Library/Hard_Bounce', name: 'Hard_Bounce' }], weekly_off: [] });
  });
  it('refuses an item that is neither a target nor a weekly kind, and one in both lists, before a job', async () => {
    const f = createFakeBridge('normal', { speed: 50, emit: () => {} });
    expect(await f.set_sync_scope([], ['bogus'])).toMatchObject({ ok: false, kind: 'refused' });
    expect(await f.set_sync_scope(['kind:new'], [])).toMatchObject({ ok: false, kind: 'refused' });
    expect(await f.set_sync_scope(['kind:weekly'], ['kind:weekly'])).toMatchObject({ ok: false, kind: 'refused' });
  });
});

describe('freezeLine and a frozen replay', () => {
  afterEach(() => vi.useRealTimers());

  it('reads a line number, a name of SYNC_LINES, or nothing', () => {
    expect(freezeLine('62')).toBe(62);
    expect(freezeLine('downloading')).toBe(SYNC_LINES.downloading);
    expect(freezeLine('inPause')).toBe(SYNC_LINES.inPause);
    expect(freezeLine(null)).toBeNull();
    expect(freezeLine('')).toBeNull();
    // not a line: a prototype name, a negative or fractional number (R2-8)
    for (const raw of ['constructor', 'toString', '__proto__', '-3', '1.5', '0']) expect(freezeLine(raw), raw).toBeNull();
    expect(freezeLine('0')).toBeNull();
    expect(freezeLine('nowhere')).toBeNull();
  });

  it('the syncing scenario frozen at "downloading" stays where it started, however long it waits', () => {
    vi.useFakeTimers();
    const emitted: HubEvent[] = [];
    const freeze = freezeLine('downloading');
    new Replay({ events: STREAMS.sync, from: SYNC_LINES.downloading + 1, jobId: 'j1', speed: 1, freeze, reportPath: '/r',
      emit: (e) => emitted.push(e) }).start();
    vi.advanceTimersByTime(60_000);
    expect(emitted).toEqual([]);
    expect(SYNC_START_LINE).toBeLessThan(SYNC_LINES.downloading);
  });

  // a shot waits for the freeze line to be out, not for a state the replay passes on its way (sync-downloading, issue 39 Y)
  it('says "heading" until the freeze line is out, then "frozen", at any speed of the replay', () => {
    vi.useFakeTimers();
    const states: (string | null)[] = [], emitted: HubEvent[] = [];
    const freeze = SYNC_LINES.downloading + 3;
    new Replay({ events: STREAMS.sync, from: SYNC_LINES.downloading + 1, jobId: 'j1', speed: 1, freeze, reportPath: '/r',
      emit: (e) => emitted.push(e), onFreeze: (st) => states.push(st) }).start();
    expect(states).toEqual(['heading']);
    vi.advanceTimersByTime(2100);
    expect(emitted).toHaveLength(2);              // two of its three lines are out
    expect(states).toEqual(['heading']);
    vi.advanceTimersByTime(60_000);
    expect(emitted).toHaveLength(3);
    expect(states).toEqual(['heading', 'frozen']);
  });

  it('is frozen at once when it starts at its freeze line, and says "live" without one, until it ends', () => {
    vi.useFakeTimers();
    const states: (string | null)[] = [];
    new Replay({ events: STREAMS.sync, from: SYNC_LINES.downloading + 1, jobId: 'j1', speed: 1, freeze: SYNC_LINES.downloading,
      reportPath: '/r', emit: () => {}, onFreeze: (st) => states.push(st) }).start();
    expect(states).toEqual(['heading', 'frozen']);
    const running: (string | null)[] = [];
    const free = new Replay({ events: STREAMS.sync, from: SYNC_LINES.downloading + 1, jobId: 'j1', speed: 1, reportPath: '/r',
      emit: () => {}, onFreeze: (st) => running.push(st) });
    free.start();
    vi.advanceTimersByTime(5000);
    expect(running).toEqual(['live']);
    free.cancel();
    expect(running).toEqual(['live', null]);
  });

  it('is no longer heading when it ends before its freeze line (Stop)', () => {
    vi.useFakeTimers();
    const states: (string | null)[] = [];
    const r = new Replay({ events: STREAMS.sync, from: SYNC_LINES.downloading + 1, jobId: 'j1', speed: 1,
      freeze: SYNC_LINES.downloading + 3, reportPath: '/r', emit: () => {}, onFreeze: (st) => states.push(st) });
    r.start();
    r.cancel();
    expect(states).toEqual(['heading', null]);
  });
});

describe('setup_status: the steps and the Spotify line', () => {
  const status = async (scenario: string) => {
    const r = await createFakeBridge(scenario, { speed: 50 }).setup_status();
    if (!r.ok) throw new Error();
    return r;
  };
  it('says the six steps in order while next_step names only the five', async () => {
    const r = await status('setup:new');
    expect(r.steps.map((x) => x.id)).toEqual(SETUP_STEPS);
    expect(r.steps.map((x) => [x.id, x.done, x.reachable, x.blocked])).toEqual([
      ['music', true, true, false], ['existing', true, true, false], ['tools', true, true, false], ['spotify', false, true, true],
      ['downloads', false, false, true], ['playlists', false, false, true]]);
    expect(r.steps[3]).toMatchObject({ blocked_text: "Connect Spotify, or choose I don't use Spotify.", continue_filled: false });
    expect(r.next_step).toBe('spotify');
  });
  it('opens only the music folder while none is chosen, and says what is missing under Programs', async () => {
    expect((await status('setup:music-new')).steps.filter((x) => x.reachable).map((x) => x.id)).toEqual(['music']);
    expect((await status('setup:tools-missing')).steps.find((x) => x.id === 'tools'))
      .toMatchObject({ done: false, blocked: true, blocked_text: 'Install the missing programs, then Check again.' });
  });
  it('says Your existing music done once a folder is watched or the step was skipped', async () => {
    const f = createFakeBridge('setup_existing_empty', { speed: 50 });
    const existing = async () => { const r = await f.setup_status(); if (!r.ok) throw new Error(); return r.steps[1]; };
    expect(await existing()).toMatchObject({ done: false, continue_filled: false });
    await f.setup_skip_import();
    expect(await existing()).toMatchObject({ done: true, optional: true, continue_filled: true });
  });
  it('says the Reports panel headline and each Setup card frame as the engine does', async () => {
    const r = await status('normal');
    expect(r.reports_text).toMatch(/^(No reports yet|1 sync report|[\d,]+ sync reports)$/);
    expect(r.steps.map((x) => [x.id, x.card_tone])).toEqual([['music', 'good'], ['existing', 'good'], ['tools', 'default'],  // normal watches an import folder
      ['spotify', 'good'], ['downloads', 'default'], ['playlists', 'default']]);
  });
  it('refuses a Client ID with the engine\'s sentence', async () => {
    expect(await createFakeBridge('normal', { speed: 50 }).setup_save_client_id('nope')).toMatchObject({ ok: false, kind: 'refused',
      message: 'That does not look like a Client ID (32 letters and digits).' });
  });
  it('says where Spotify stands as downloads_view does, with the line for it', async () => {
    for (const scenario of ['normal', 'setup:new', 'setup:no-qobuz']) {
      const f = createFakeBridge(scenario, { speed: 50 });
      const r = await f.setup_status(), d = await f.downloads_view();
      if (!r.ok || !d.ok) throw new Error();
      expect(r.spotify).toEqual(d.spotify);  // one source for the Spotify panel
    }
    const r = await status('normal');
    expect(r.spotify_parts).toEqual([{ text: 'Connected as DJ One', strong: true }]);
    expect((await status('setup:new')).spotify_parts).toEqual([{ text: 'Not set up. It needs a free Spotify app, once (about 2 minutes).', strong: false }]);
  });
  it('says the line to type under a missing program, once per command', async () => {
    const t = await createFakeBridge('setup:tools-missing', { speed: 50 }).setup_check_tools();
    if (!t.ok) throw new Error();
    expect(t.programs.map((p) => [p.name, p.fix])).toEqual([['ffmpeg', 'brew install ffmpeg'], ['ffprobe', null], ['deno', null]]);
    expect(t.hints).toEqual({ ffmpeg: 'brew install ffmpeg', ffprobe: 'brew install ffmpeg' });
  });
});

describe('setup_status: the Settings list', () => {
  const status = async (scenario: string) => {
    const r = await createFakeBridge(scenario, { speed: 50 }).setup_status();
    if (!r.ok) throw new Error();
    return r;
  };
  it('says every row but the watched folders, with the page opening at Qobuz while nothing needs the user', async () => {
    const r = await status('normal');
    expect(r.rows.map((x) => x.id)).toEqual(['qobuz', 'youtube', 'soundcloud', 'spotify', 'youtube_music', 'music', 'upgrades',
      'programs', 'about', 'reports']);
    expect(r.rows.find((x) => x.id === 'spotify')).toEqual({ id: 'spotify', tone: 'good', line_text: 'connected as DJ One', card_tone: 'good' });
    expect(r.rows.find((x) => x.id === 'music')).toMatchObject({ tone: 'good', line_text: '~/Music/Discjockey', card_tone: 'good' });
    expect(r.rows.find((x) => x.id === 'about')).toMatchObject({ tone: null, line_text: '1.0.0 · up to date' });
    expect(r.attention).toBe('qobuz');
  });
  it('opens at the first row that needs the user', async () => {
    expect((await status('music_missing')).attention).toBe('music');
    expect((await status('update_available')).rows.find((x) => x.id === 'about')?.line_text).toBe('1.0.0 · 1.1 is available');
  });
});
