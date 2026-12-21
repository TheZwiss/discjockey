// The parity cases on the window's own functions, where it still has one (tests/fixtures/parity/*.json): each adapter
// calls the window function with its signature and says its answer in the engine's field names; only the fields the
// window function makes are compared (`subset`). Cases of an engine-only function are listed in ENGINE_ONLY_FNS by
// function. When the window drops a function, its adapter goes and its cases are listed there; the engine's cases stay.
// The finished clusters (Download limits, Playlists) left no adapter; the accounts cluster (V6.11) has one for each
// function its window files still have, until the window reads the engine's fields (W11a). Where the window and the
// engine differ on purpose the case is listed in ENGINE_ONLY_IDS (the engine's rule wins).
import { describe, expect, it } from 'vitest';
import { browserMenu, checkPhase, checkedBefore, chromiumHint, compactLine, firstFound, foundText, gainCaption, gainLine, isWorking,
  noneText, panelLine, pickedPhase, qobuzShare, signInHint, unreadableText, waitingText, SERVICE_TITLES, type AccountService,
  type Offer } from '../../components/accountModel';
import { chipLabel, chipTone, ladderLine, ladderState, limitsHref, premiumWords, qobuzLit, qobuzWords } from '../../components/ladderModel';
import { aboutLine, updateLink } from '../../appUpdate';
import { shortPath } from '../../musicFolder';
import { canContinue, filesText, folderLabel, folderLine, folderMark, importView, phaseLine, phaseShare, removeWords, settingsLine,
  unreadableLabel, unreadableWhere } from '../../components/watchedFoldersModel';
import { OPTIONAL_STEPS, STEPS, TOOL_PURPOSE, continueFilled, mustChooseMusic, nextRule, reachable, stepsDone,
  toolFixes } from '../../../pages/setup/setupModel';
import { likedPanel, needsReopen, reopenNote, rowLine, spotifyState, toolsCard, updateLines, type RowContext } from '../../../pages/settings/settingsModel';
import { countLine, folderName, groups, outcomeOf, pairsOf, resultUndo, skipTone, tickable, tickedRows, undoRowName,
  initialTicks } from '../../../pages/playlists/tidyModel';
import type { AccountCheck, TidyRow, BatchResult, Browser, DownloadsView, DownloadTool, FindLogins, LoginBrowser, Service, SetupStatus,
  SetupTools, JobSnap, WatchedFolders } from '../types';
import { BROWSER_NAMES } from './browsers';
import { withWords, type DownloadsFacts } from './accountWords';
import { CASES, type ParityCase } from './parityCases';

/** The functions the window has no copy of: the engine says them (the Download limits page, V6.9, window W9a; the
 *  Playlists page and AddRow, V6.10, window W9b), the page reads the fields. */
const ENGINE_ONLY_FNS = new Set(['assessment', 'backlog', 'clears_text', 'compare_days', 'compare_run', 'day_label', 'day_tooltip',
  'default_service', 'downloads_count', 'extra_options', 'last_download', 'service_status', 'signal_latest', 'signals_by_kind',
  'suggestion', 'today_line', 'verdict_sub', 'verdict_title', 'zone_index', 'zone_range', 'zone_tone',
  'signal_title', 'limit_suggestion', 'signals_card', 'left_today', 'days_used', 'usage_day', 'zone_rows',
  'change_folders', 'folder_problem', 'listed', 'move_routes', 'overlap_cards', 'playlist_found_line', 'playlist_info',
  'playlist_lossless', 'playlist_read_line', 'playlist_remove_confirm', 'playlist_setup', 'playlist_track_marks', 'tracks_move',
  'undo_counts', 'rows_text', 'overlap_unit', 'overlap_text', 'folders_change', 'undo_going', 'checklist_text', 'unknown_text',
  'sign_out_confirm' /* accountFlow.signOut asks inline */,
  // the window's rowLine builds an account row from a DownloadsView's states, which these cases do not carry (they pin the
  // engine's row facts as sent); settingsModel.test.ts holds the window's own row cases
  'settings_rows',
  // the window's saveCount counts its own ticks and switches; the engine's counts the answer a command line gives
  // (`--no-rename`, `--no-move`), which the window has no state for
  'save_count',
  // Setup's Spotify line is a template of StepSpotify.svelte, not a function
  'setup_spotify']);

/** The cases where the engine's rule differs from the window's on purpose (the Premium rung follows `download_account`,
 *  the window's `downloadState` only turns a YouTube `no_premium` into `off`): a liked-only YouTube login that is not
 *  `no_premium` is `off` in the engine and still itself in the window. */
const ENGINE_ONLY_IDS = new Set(['ladder_lit_liked_music_only_youtube_lights_nothing',
  'ladder_lit_liked_music_only_youtube_beside_soundcloud',
  // the engine's About line needs no release page (an available answer always has one); the window's aboutLine wants it
  'update_words_link_needs_a_page']);

const isEngineOnly = (c: ParityCase) => ENGINE_ONLY_FNS.has(c.fn) || ENGINE_ONLY_IDS.has(c.id);

type Obj = Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any

const OFF: DownloadsFacts['youtube'] = { state: 'off', browser: null, browser_name: null, profile: null, profile_name: null,
  last_check: null, tracks: 0 };
type Downloads = { qobuz: DownloadsFacts['qobuz']; youtube?: DownloadsFacts['youtube']; soundcloud?: DownloadsFacts['youtube'];
  library: DownloadsFacts['library'] };
/** The window's functions read a `DownloadsView`: the case's facts with every other source off. */
const viewOf = (d: Downloads): DownloadsView => withWords({ qobuz: d.qobuz, youtube: d.youtube ?? OFF, soundcloud: d.soundcloud ?? OFF,
  library: d.library }, '2026-10-22');
/** An engine `LoginOffer` as the window says it: its own functions on its `Offer`; `checked` the browsers a saved login was
 *  checked in. */
function offerFields(service: AccountService, o: Offer, defaultName: string | null, checked: Browser[]) {
  const still = (b: Browser | undefined) => (b ? { ...OFF, state: 'on' as const, browser: b, browser_name: BROWSER_NAMES[b],
    last_check: { ok: true, problem: null, kbps: 256, at: '2026-10-20T10:00:00' } } : OFF);
  const view = viewOf({ qobuz: { state: 'on', last_check: null, tracks: 0 }, youtube: still(checked[0]), soundcloud: still(checked[1]),
    library: { lossless: 0, account: 0, free: 0 } });
  return {
    kind: o.kind, browser: o.browser, browser_name: o.browserName, profile: o.profile, profile_name: o.kind === 'unreadable' ? null : o.profileName,
    searched: o.kind === 'none' ? o.searched : [],
    text: o.kind === 'found' ? foundText(service, o) : o.kind === 'none' ? noneText(service, o) : unreadableText(o.browserName).text,
    hint_text: o.kind === 'none' ? signInHint(service, o, defaultName) : o.kind === 'unreadable' ? unreadableText(o.browserName).hint : null,
    keychain_text: chromiumHint(o.browser, checkedBefore(o.browser, view)), checked_before: checkedBefore(o.browser, view),
  };
}
const logins = (browsers: LoginBrowser[]) => ({ browsers }) as FindLogins;
const defaultOf = (browsers: LoginBrowser[]) => browsers.find((b) => b.default)?.name ?? null;
const nowOf = (today: string) => { const [y, m, d] = today.split('-').map(Number); return new Date(y, m - 1, d, 12); };

/** The window's tidy functions on the case's rows: its groups, its places and its count line. */
const tidyOf = (p: { rows: TidyRow[]; items?: unknown }) => {
  const rows = p.rows.map((r, i) => ({ ...r, file_id: i + 1 }));  // the window ticks by file id; the cases name none
  const g = groups(rows);
  const moving = 'items' in p ? tickable(rows) : tickedRows(rows, initialTicks(rows));
  return {
    rows: rows.map((r) => ({ group: g.skipped.includes(r) ? 'skipped' : g.yours.includes(r) ? 'yours' : 'main',
      from_text: folderName(r.from), to_text: folderName(r.to) })),
    tickable: tickable(rows).length, count_text: countLine(pairsOf(moving)),
  };
};

/** fn → the window's function on the case's arguments, in the engine's field names. */
const ADAPTERS: Record<string, (...args: any[]) => unknown> = { // eslint-disable-line @typescript-eslint/no-explicit-any
  account_view(service: Service, rung: DownloadsFacts['youtube'], downloads: Downloads, today: string) {
    const d = viewOf({ ...downloads, [service]: service === 'qobuz' ? { ...rung, tracks: downloads.qobuz.tracks } : rung });
    const now = nowOf(today), line = panelLine(service, d, now);
    return {
      name: SERVICE_TITLES[service], tone: line.tone,
      // AccountPanel's `tone`: the mark's colour for a card frame, else the plain look
      card_tone: line.tone === 'good' || line.tone === 'warn' || line.tone === 'problem' ? line.tone : 'default',
      works: isWorking(service, d), href_kind: limitsHref(service, rung.state) ? 'limits' : null,
      row_text: rowLine(service, { downloads: d, now } as RowContext).text, compact_text: compactLine(service, d, now).text,
      title_text: line.title, sub_text: line.sub, gain_text: gainLine(service, d),
      ...(service === 'qobuz' ? {} : { gain_caption_text: gainCaption(service as AccountService) }),
    };
  },
  qobuz_share(downloads: Downloads) {
    const { share, total } = qobuzShare(viewOf(downloads));
    return { share, total };
  },
  ladder(downloads: { qobuz: { state: string }; youtube: { state: string }; soundcloud: { state: string } }) {
    const d = viewOf({ qobuz: { ...downloads.qobuz, last_check: null, tracks: 0 } as DownloadsFacts['qobuz'],
      youtube: { ...OFF, ...downloads.youtube } as DownloadsFacts['youtube'], soundcloud: { ...OFF, ...downloads.soundcloud } as DownloadsFacts['youtube'],
      library: { lossless: 0, account: 0, free: 0 } });
    const l = ladderState(d);
    const rung = (id: string, lit: boolean, text: string, compact: string, chips: unknown[] = []) =>
      ({ rung: id, lit, text, compact_text: compact, chips });
    return { // SourceLadder's `rungs`: the own-file and free-streams lines are fixed words of the component
      ladder: [
        rung('qobuz', qobuzLit(l.qobuz), qobuzWords(l.qobuz, false), qobuzWords(l.qobuz, true)),
        rung('own', true, 'SoundCloud download button · no login needed', 'no login needed'),
        rung('premium', l.accounts, premiumWords(l, false), premiumWords(l, true), (['youtube', 'soundcloud'] as const).map((service) => ({
          service, state: l[service], tone: chipTone(l[service]), label_text: chipLabel(service, l[service]),
          href_kind: limitsHref(service, l[service]) ? 'limits' : null }))),
        rung('free', true, 'YouTube Music, SoundCloud, YouTube · the last resort', 'the last resort'),
      ],
      ladder_text: ladderLine(l),
    };
  },
  login_offer(service: AccountService, browsers: LoginBrowser[], checked: Browser[]) {
    return offerFields(service, firstFound(logins(browsers)), defaultOf(browsers), checked);
  },
  login_menu(service: AccountService, browsers: LoginBrowser[], checked: Browser[]) {
    return browserMenu(logins(browsers)).map((c) => ({
      key: c.key, label: c.label, note_text: c.note, good: c.good, browser: c.browser, browser_name: c.browserName, profile: c.profile,
      profile_name: c.profileName, signed_in: c.signedIn, no_access: c.noAccess,
      offer: offerFields(service, pickedPhase(c), defaultOf(browsers), checked),
    }));
  },
  sign_in_phase(service: AccountService, phase: 'waiting' | 'checking', browser: Browser, defaultName: string | null, checked: Browser[]) {
    const name = BROWSER_NAMES[browser];  // the window keeps "Checking one song…" as a literal of AccountPanel: only `waiting` has a function
    const retry: Offer = { kind: 'none', browser, browserName: name, profile: null, profileName: null, searched: [name] };
    return { ...(phase === 'waiting' ? { text: waitingText(name) } : {}), offer: offerFields(service, retry, defaultName, checked) };
  },
  update_words(u: { state: 'available' | 'up_to_date' | 'unknown'; latest: string | null; url: string | null }) {
    const notice = { current: '1.0.0', ...u };
    return { about_text: aboutLine(notice), link_text: updateLink(notice)?.text ?? null };
  },
  spotify_panel(app: boolean, login: boolean, user: string | null, skipped: boolean, used: boolean) {
    const status = { spotify_app: app, spotify_login: login, spotify_skipped: skipped, spotify_user: login ? user : null } as SetupStatus;
    const line = rowLine('spotify', { status, spotifyUsed: used } as RowContext);
    return { state: spotifyState(status, used), tone: line.tone, row_text: line.text };
  },
  liked_music_panel(y: SetupStatus['youtube_music']) {
    const p = likedPanel(y, null);
    return { on: p.on, can_add: p.canAdd, sub_text: p.sub };
  },
  tool_rows(tools: Record<'ffmpeg' | 'ffprobe' | 'deno', boolean>, hints: Record<string, string>) {
    const fixes = toolFixes({ tools, hints } as SetupTools);
    return (Object.keys(TOOL_PURPOSE) as (keyof typeof TOOL_PURPOSE)[]).map((name) => ({ name, found: tools[name],
      purpose_text: TOOL_PURPOSE[name], line_text: tools[name] ? TOOL_PURPOSE[name] : `missing · ${TOOL_PURPOSE[name]}`,
      fix: fixes[name] ?? null }));
  },
  // the window's strip, Continue's gate and fill on the case's status; its Programs rule reads the check's answer, which here
  // is the status's own tools
  setup_steps(s: Pick<SetupStatus, 'tools'>) {
    const status = s as SetupStatus;
    const done = stepsDone(status);
    const tools = { tools: s.tools, missing: Object.entries(s.tools).filter(([, ok]) => !ok).map(([n]) => n), hints: {} } as unknown as SetupTools;
    return STEPS.map((id) => {
      const rule = nextRule(id, status, tools);
      return { id, done: done[id], reachable: reachable(id, status), optional: OPTIONAL_STEPS.includes(id), blocked: !rule.allowed,
        blocked_text: rule.why, continue_filled: continueFilled(id, status, rule) };
    });
  },
  tool_value(t: DownloadTool) {
    return toolsCard({ 'yt-dlp': t, streamrip: t }).rows[0].value;
  },
  tools_change_lines: (before: Record<string, string | null>, after: Record<string, string | null>) => updateLines(before, after),
  reopen(tools: Record<string, DownloadTool> | null) {
    const card = toolsOf(tools);
    const note = (quitting: boolean) => (card.waiting ? reopenNote(card.waiting, null, quitting).text : null);
    return { needs_reopen: needsReopen(card, false), reopen_text: note(false), reopen_quit_text: note(true) };
  },
  tidy_rows: tidyOf,
  tidy_count: (items: { from: string; to: string; n?: number }[]) => countLine(pairsOf(items)),
  save_outcome(batches: BatchResult[]) {
    const o = outcomeOf(batches), undo = resultUndo(o);
    return { moved: o.moved, moves_skipped: o.skipped, undo_batch: undo !== null && undo !== 'list' ? undo.batch : null,
      undo_list: undo === 'list' };
  },
  undo_rows: (p: { rows: { label: string; kind: 'file' | 'folder'; from: string; to: string }[] }) => p.rows.map((r) => ({
    from_text: folderName(r.from), to_text: folderName(r.to), name_text: undoRowName(r) })),
  skip_tone: (move: { reason: string }) => skipTone(move.reason),
  // the music folder: the window shortens a path under /Users/<name> (the cases' home is one); its questions are asked in
  // useFolder (musicFolderFlow.test.ts), which no plain function says
  music_check: (check: { path: string }) => ({ path_text: shortPath(check.path) }),
  music_status: (m: { state: 'ok' | 'not_chosen' | 'missing'; path: string | null }) => ({
    ready: !mustChooseMusic({ music: m } as SetupStatus), path_text: m.path === null ? null : shortPath(m.path) }),
  // the import card: the window's `importView` on a job snapshot made of the case's facts; its tone is ImportCard's
  import_status(job: { running: boolean; phase: 'scan' | 'facts' | 'tags' | 'sound' | 'link' | null; done: number; total: number;
    finished: { ok: boolean; problem: string | null; message: string; files: number } | null }, folders: WatchedFolders) {
    const snap = { id: 'job:00000007', kind: 'import', track_id: null, started: '', running: job.running, stopping: false, results: [],
      actions: [], last: job.phase ? { ImportProgress: { type: 'ImportProgress', phase: job.phase, done: job.done, total: job.total,
        unreadable: 0, text: '', share: null } } : {},
      finished: job.finished && { ok: job.finished.ok, problem: job.finished.problem, message: job.finished.message,
        result: { files: job.finished.files } } } as unknown as JobSnap;
    const view = importView(snap, folders);
    return { state: view?.kind ?? 'idle', state_text: view?.line ?? null, share: view?.kind === 'running' ? view.share : null,
      can_continue: canContinue(snap, folders), tone: view?.kind === 'done' ? 'good' : view?.kind === 'failed' ? 'problem' : 'default' };
  },
  import_phase: (phase: 'scan' | 'facts' | 'tags' | 'sound' | 'link', done: number, total: number) => ({
    text: phaseLine({ phase, done, total }), share: phaseShare({ phase, done, total }) }),
  // the watched folders: the window's folder functions on the case's rows. `crate_switches` is WatchedFolderList's `pickable` (it also
  // wants an `onpick`), so no function says it; the window shortens a path under /Users/<name> (the cases' home is one)
  folder_rows: (answer: WatchedFolders) => ({
    rows: answer.folders.map((f) => ({ state_text: folderLine(f), tone: folderMark(f) === 'working' ? null : folderMark(f),
      files_text: filesText(f.files), label_text: folderLabel(f, answer.folders), path_text: shortPath(f.path) })),
    watching: answer.folders.some((f) => f.kind === 'import'),
    unreadable_text: answer.unreadable.length ? unreadableLabel(answer.unreadable.length) : null,
    row: (({ tone, text }) => ({ id: 'folders', tone, line_text: text }))(settingsLine(answer, null)) }),
  // the file's own `name` is UnreadableList's `fileName`, a function of the component
  unreadable_files: (answer: WatchedFolders) => answer.unreadable.map((u) => ({ where_text: unreadableWhere(u, answer.folders) })),
  // the title and body; the button's words and tone are the flow's literals
  removal_confirm: (preview: { name: string; files: number; redownload: number }, where: string | null) => {
    const { title, body } = removeWords(preview, where);
    return { title, body };
  },
  check_tone(service: AccountService, browser: Browser, profile: string | null, check: Pick<AccountCheck, 'ok' | 'problem'>, checked: Browser[]) {
    const retry: Offer = { kind: 'none', browser, browserName: BROWSER_NAMES[browser], profile, profileName: null, searched: [] };
    const next = checkPhase({ ...check, kbps: null, message: '', tone: 'good' }, retry);
    // a refused Safari is no result in the window, so it has no tone there
    return { ...(next === null ? { tone: 'good' } : next.kind === 'result' ? { tone: next.tone } : {}),
      unreadable: next?.kind === 'unreadable' ? offerFields(service, next, null, checked) : null };
  },
};

/** A `DownloadTool` of the case's facts (the window's card reads the tools by name). */
const toolsOf = (t: Record<string, Omit<DownloadTool, 'value_text'>> | null) => (t
  ? toolsCard({ streamrip: { version: '2.1.0', source: 'built_in', waiting: null, previous: null, value_text: '' }, ...t } as never) : toolsCard(null));

/** `actual` has the window's fields only: every one of them must equal the case's (the engine's extra fields are not
 * the window's to say). */
function subset(actual: unknown, expected: unknown): unknown {
  if (Array.isArray(actual) && Array.isArray(expected)) return actual.map((a, i) => subset(a, expected[i]));
  if (actual && expected && typeof actual === 'object' && typeof expected === 'object') {
    return Object.fromEntries(Object.keys(actual).map((k) => [k, subset((actual as Obj)[k], (expected as Obj)[k])]));
  }
  return expected;
}

describe('parity cases on the window functions', () => {
  it('skips only functions that have cases, and every other case has an adapter', () => {
    expect([...ENGINE_ONLY_FNS].filter((fn) => !CASES.some((c) => c.fn === fn))).toEqual([]);
    expect(CASES.filter((c) => !isEngineOnly(c) && !(c.fn in ADAPTERS)).map((c) => c.id)).toEqual([]);
    expect(Object.keys(ADAPTERS).filter((fn) => !CASES.some((c) => c.fn === fn))).toEqual([]);
  });
  const twins = CASES.filter((c) => !isEngineOnly(c));
  it.each(twins.map((c): [string, ParityCase] => [c.id, c]))('%s', (_id, c) => {
    const actual = ADAPTERS[c.fn](...c.args);
    expect(actual).toEqual(subset(actual, c.expect));
  });
});
