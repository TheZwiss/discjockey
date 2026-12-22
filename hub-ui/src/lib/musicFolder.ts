// The music folder, pure (spec public-release §4): what the shell does about the folder's state, and the paths the
// person is choosing. What a checked folder holds is the engine's (`FolderCheck.line_text`). Used by the shell gate
// (and boot), Setup's first step and Settings.
import type { SetupStatus } from './bridge/types';

/** What the shell does: `setup` = no folder chosen yet (only Setup is open), `missing` = the chosen folder isn't
 *  there (the missing screen instead of every page), null = the app as usual (also before the first answer). */
export function musicGate(setup: SetupStatus | null): 'setup' | 'missing' | null {
  const state = setup?.music?.state;
  if (state === 'not_chosen') return 'setup';
  if (state === 'missing') return 'missing';
  return null;
}

/** The folder Discjockey makes inside a chosen parent: `<parent>/Discjockey`. */
export function newFolderPath(parent: string): string {
  const p = parent.replace(/\/+$/, '');
  return `${p}/Discjockey`;
}

/** The folder that holds `path` (`/Users/you/Music/Sets` → `/Users/you/Music`); the root holds itself. */
export function parentOf(path: string): string {
  return path.replace(/\/+$/, '').replace(/\/[^/]+$/, '') || '/';
}
