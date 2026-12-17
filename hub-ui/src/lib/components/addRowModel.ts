// The checks of AddRow (paste a playlist link, check it, name its folder), shared by Playlists and Setup's first
// playlist. Whether a folder name is allowed and whether a link is listed already are the engine's to say: AddRow asks
// `add_playlist(url, lines)` (a listed playlist is refused) and, for the folder, `preview_playlist_change(lines, op)`
// (its refusal is the hint, its `lines` the name as it is written). Playlists' rows ask the same for their rename.
import type { ChangePreview, PlaylistLine, PlaylistOp, PlaylistService, ProblemKind, Res, SettingKey } from '../bridge/types';
import { PREVIEW_DEBOUNCE_MS, previewRequests } from '../../pages/playlists/changeModel';

/** What the engine said of one folder name: its refusal's words (the field's hint), or none and the list's lines after
 *  the change. `name` is the text the field held when it asked: an answer counts only for that text. */
export type FolderAnswer = { name: string; refusal: string | null; lines: PlaylistLine[] };

/** The line an `add` wrote: at the bottom of the answer's lines (the op names no place), as the engine writes its folder
 *  and link; the draft row and Setup's save take both from it. */
export const addedLine = (a: FolderAnswer): PlaylistLine => a.lines[a.lines.length - 1];

/**
 * Asks the engine whether a folder name may be used (`preview_playlist_change(lines, op)`, an add or a rename). `check`
 * is for typing: it asks once the text has rested (`PREVIEW_DEBOUNCE_MS`, as the change panel's preview) and does not
 * ask a text it already asked; `now` is for Enter and Add: it asks at once, or takes the answer already on its way.
 * Request ids drop an answer to older text. Every answer that counts goes to `onanswer`.
 */
export function folderAsker(call: (name: string) => Promise<Res<ChangePreview>>, onanswer: (a: FolderAnswer) => void,
  debounce = PREVIEW_DEBOUNCE_MS) {
  const req = previewRequests();
  let timer: ReturnType<typeof setTimeout> | undefined;
  let asked: { name: string; id: number; answer: Promise<FolderAnswer | null> } | null = null;

  function send(name: string): Promise<FolderAnswer | null> {
    const id = req.next();
    const answer = call(name).then((r): FolderAnswer | null => {
      if (!req.isLatest(id)) return null;
      const a: FolderAnswer = r.ok ? { name, refusal: null, lines: r.lines } : { name, refusal: r.message, lines: [] };
      onanswer(a);
      return a;
    });
    asked = { name, id, answer };
    return answer;
  }
  const inFlight = (name: string) => (asked && asked.name === name && req.isLatest(asked.id) ? asked : null);

  return {
    check(name: string): void {
      clearTimeout(timer);
      if (inFlight(name)) return;
      req.next();   // older text no longer counts
      timer = setTimeout(() => void send(name), debounce);
    },
    now(name: string): Promise<FolderAnswer | null> {
      clearTimeout(timer);
      return inFlight(name)?.answer ?? send(name);
    },
    /** no answer is wanted any more (the card closed, the row stopped editing) */
    cancel(): void { clearTimeout(timer); req.cancel(); asked = null; },
  };
}

/** The `add` op of a found playlist with the folder name the person typed. */
export const addOp = (url: string, folder: string): PlaylistOp => ({ op: 'add', url, folder });
/** The `rename` op of the list's playlist called `folder` to `to`. */
export const renameOp = (folder: string, to: string): PlaylistOp => ({ op: 'rename', playlist: `playlist:${folder}`, folder: to });

/** Whether the shell's banner already says the login problem this answer is about (the same service, shown now): then
 *  the answer is only the bridge's sentence ("Connect Qobuz first."), without a second headline and Connect button
 *  (a state is said once, spec §11). The banner is on unless the page's body took it over (`saidInBody`). */
export function bannerSaysIt(error: { kind: ProblemKind; service: PlaylistService | null },
  block: { service: PlaylistService } | null, saidInBody: { readStatus?: boolean }): boolean {
  return (error.kind === 'not_set_up' || error.kind === 'login_expired') && !!error.service && !!block
    && block.service === error.service && !saidInBody.readStatus;
}

/** The found card's "needs a setting" form (sources round D9): a link the engine reads only once a Settings choice is
 *  on (`add_playlist` answers `setting_off` with the `setting`). No read happened, so the card shows the facts the
 *  setting itself gives: the playlist's fixed name, its service and owner, what is off and why it is a choice.
 *  `later` is the Hint where the caller has no way to Settings (Setup): the same why, then when to do it and what to
 *  do now. The form never turns the setting on itself: Settings' warning is read first (sources round D9, S2). */
export type SettingForm = { name: string; service: PlaylistService; owner: string; line: string; hint: string;
  later: string };

const SETTING_FORMS: Record<SettingKey, SettingForm> = {
  read_liked_music: {
    name: 'Liked music', service: 'youtube_music', owner: 'yours',
    line: 'Reading your Liked music is off',
    hint: "It reads through your YouTube login, so it's a choice in Settings.",
    later: "It reads through your YouTube login, so it's a choice in Settings. Turn it on there after setup; add another playlist for now.",
  },
};

export function settingForm(setting: SettingKey): SettingForm {
  return SETTING_FORMS[setting];
}
