// Opening Finder at a song's file or at a folder. The engine refuses when what was asked for has been moved or its drive
// pulled since the page last read, and that answer is said as a problem toast: a press never does nothing.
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
