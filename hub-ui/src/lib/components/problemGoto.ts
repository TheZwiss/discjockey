// Where a problem's button leads: the engine names the place (`ProblemAction.goto`), the window has the address.
// `retry` and `report` are buttons of the card itself and have none.
import type { ProblemAction, ProblemGoto } from '../bridge/types';

const GOTO_HREF: Partial<Record<ProblemGoto, string>> = {
  setup: '#/setup', setup_music: '#/setup/music', playlists: '#/playlists', settings_spotify: '#/settings/spotify',
  settings_qobuz: '#/settings/qobuz', settings_soundcloud: '#/settings/soundcloud',
};

/** A problem's button as a link (label and address), or null when it has none or is no link. */
export function gotoLink(action: ProblemAction | null): { label: string; href: string } | null {
  if (!action) return null;
  const href = GOTO_HREF[action.goto];
  return href ? { label: action.label, href } : null;
}
