// Fake mode only (VITE_FAKE=1): the whole backend in the browser, so every screen and state can be built and
// screenshot-checked without Python. Reached only through `if (import.meta.env.VITE_FAKE === '1')` in main.ts.
// Two logs, `window.__fakeCalls` (each call with its answer) and `window.__fakeEvents` (each event sent), are the pool
// of the rendered-strings check: everything the page could show was either answered or sent by the fake. No cap.
import { get } from 'svelte/store';
import { installBridge } from '../client';
import { CONTRACT_METHODS } from '../contract';
import type { HubEvent } from '../events';
import { dropTarget } from '../../stores/drag';
import { consoleEvent, setConsole, type TerminalMode } from './console';
import { freezeLine, type FreezeState } from './replay';
import { SCENARIOS, createFakeBridge, pageScenarios, type FakeContext } from './bridge';

export { SCENARIOS, pageScenarios };
export type FakeCall = { method: string; args: unknown; answer?: unknown };
// credentials never reach the call log, neither sent nor answered
const HIDDEN = new Set(['setup_qobuz_login', 'setup_save_client_id']);
/** `ops.NO_ACCESS`: what a dropped file the engine can't read says */
const NO_ACCESS = "macOS didn't let Discjockey read this file. Move it to Downloads, or allow access in "
  + 'System Settings → Privacy & Security → Files and Folders.';

export type FakeControl = {
  scenario: string; speed: number; ctx: FakeContext;
  dropFile(readable: boolean): void;
  /** another process's `kind` job (`sync` or `tidy`) holds the library (true) or has ended (false): `ConsoleBusy` goes out.
   *  A Terminal sync runs on the fake's clock, or stands still at the moment its `mode` names (`console:sync-*`'s: a
   *  screenshot shows one fixed moment of it). */
  consoleBusy(running: boolean, kind?: string, mode?: TerminalMode): void; readPlaylists(): void;
  /** plugs the ejected drive back in (true) or ejects it again (false): its folders and files change state and
   *  DrivesChanged goes out, as the engine's drives watch sends it */
  drive(plugged: boolean): void;
  /** rekordbox is open (true) or closed (false) on the fake Mac: `rekordbox_status().running`, and what the Same track
   *  batches, Undo and the sync's last phase meet. The window gets a focus event so a page that reads it on focus
   *  (the Sync page's before-start line) reads it again. */
  rekordboxOpen(on: boolean): void;
};
declare global {
  interface Window { __fakeCalls?: FakeCall[]; __fakeEvents?: HubEvent[]; __fake?: FakeControl }
}

const clone = <T>(v: T): T => (v === undefined ? v : JSON.parse(JSON.stringify(v)));

export function installFake(scenario: string): FakeControl {
  const params = new URLSearchParams(location.search);
  const speed = Number(params.get('speed')) || 1;
  const freeze = freezeLine(params.get('freeze'));
  const held = Number(params.get('holdImport'));   // files read when an import stands still (a screenshot), none when absent
  const holdImport = Number.isInteger(held) && held > 0 ? held : null;
  // both logs exist before the fake is built: an event emitted while it is built must find its log
  const calls: FakeCall[] = (window.__fakeCalls = []);
  const events: HubEvent[] = (window.__fakeEvents = []);
  // every event of the fake goes through here: logged first, the page gets its own clone
  const emit = (e: HubEvent) => { events.push(clone(e)); window.dj?.onEvent(clone(e)); };
  // a replay says where it stands on <html data-fake-replay>: "heading" to its freeze line, "frozen" at it, "live" when it
  // has none; the attribute is gone once it has ended. The screenshots wait out "heading" and refuse "live" (shot-lib
  // `settle`), so a picture is the one at a freeze line and not wherever a replay had got on its real timers.
  const onFreeze = (state: FreezeState | null) => {
    if (state) document.documentElement.dataset.fakeReplay = state;
    else delete document.documentElement.dataset.fakeReplay;
  };
  const fake = createFakeBridge(scenario, { speed, freeze, holdImport, emit, onFreeze });
  const api: Record<string, (...a: unknown[]) => Promise<unknown>> = {};
  for (const m of CONTRACT_METHODS) {
    api[m] = async (...args: unknown[]) => {
      const entry: FakeCall = { method: m, args: HIDDEN.has(m) ? '[hidden]' : clone(args) };
      calls.push(entry);
      // JSON in, JSON out, as through pywebview (the page can't change the fake's state by reference)
      const result = await (fake[m] as (...a: unknown[]) => Promise<unknown>)(...clone(args));
      // two clones: the log keeps what was answered even when the page changes its copy; a rejection has no answer
      entry.answer = HIDDEN.has(m) ? '[hidden]' : clone(result);
      return clone(result);
    };
  }
  installBridge(api);
  const ctx = fake._ctx;
  let ejected: { tracks: string[]; folders: number[] } | null = null;  // what drive(true) brought back
  const control: FakeControl = {
    scenario, speed, ctx,
    dropFile(readable: boolean) {
      // the engine knows no selection: the file is named after the track the window has open (a made-up path)
      const t = ctx.s.tracks.find((x) => x.track_id === get(dropTarget));
      const name = t ? `${t.artist} - ${t.title}.wav` : 'Some Artist - Some Track.wav';
      const path = `/Users/you/Downloads/${name}`;
      emit({ type: 'FileDropped', name, path, readable, message: readable ? '' : NO_ACCESS });
    },
    consoleBusy(running: boolean, kind = 'sync', mode?: TerminalMode) {
      setConsole(ctx.s, running, kind);
      if (running && kind === 'sync') ctx.startTerminal(mode);   // the job is in the registry before its ConsoleBusy goes out
      ctx.emit(consoleEvent(ctx.s));   // the bridge's own sender: `BlocksChanged` goes out before it
    },
    readPlaylists() { void api.refresh(); },
    rekordboxOpen(on: boolean) {
      ctx.s.rekordbox_running = on;
      window.dispatchEvent(new Event('focus'));
    },
    drive(plugged: boolean) {
      const s = ctx.s;
      if (plugged && !ejected) {
        ejected = { tracks: s.tracks.filter((t) => t.away === 'offline').map((t) => t.track_id),
          folders: s.imp.folders.filter((f) => f.offline).map((f) => f.id) };
      }
      if (!ejected) return;
      const { tracks, folders } = ejected;
      for (const t of s.tracks) if (tracks.includes(t.track_id)) t.away = plugged ? undefined : 'offline';
      for (const f of s.imp.folders) if (folders.includes(f.id)) f.offline = !plugged;
      emit({ type: 'DrivesChanged', away: s.imp.folders.filter((f) => f.offline || f.missing).length });
    },
  };
  window.__fake = control;
  return control;
}
