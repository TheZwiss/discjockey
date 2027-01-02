// Opening something outside the window: Finder, a run's report, a web page. The engine refuses when what was asked for
// has been moved, its drive pulled or it was never written since the page last read, and that answer is said as a
// problem toast: a press never does nothing. Every opening goes through here, except where a control says its own
// refusal right beside itself (Settings' rows, the accounts panel); openers.test.ts pins both.
import { api } from './bridge/client';
import type { Opened, Res } from './bridge/types';
import { toasts } from './stores/toasts';

async function opened(asked: Promise<Res<Opened>>): Promise<void> {
  const r = await asked;
  if (!r.ok) toasts.problem(r);
}

/** "Show in Finder" for a song's current file. */
export const showInFinder = (track_id: string): Promise<void> => opened(api.show_in_finder(track_id, 'current'));
/** A place inside the music folder or a watched folder, as the engine names it. */
export const revealInFinder = (path: string): Promise<void> => opened(api.reveal(path));
/** A run's report in its app (`not-lossless`: the buy list). */
export const openReport = (run_id: string): Promise<void> => opened(api.open_report(run_id));
/** A web page, in the system browser. */
export const openExternal = (url: string): Promise<void> => opened(api.open_external(url));
