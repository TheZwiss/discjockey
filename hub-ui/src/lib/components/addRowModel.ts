// The checks of AddRow (paste a playlist link, check it, name its folder), shared by Playlists and Setup's first
// playlist. Whether a folder name is allowed and whether a link is listed already are the engine's to say: AddRow asks
// `add_playlist(url, lines)` (a listed playlist is refused) and, for the folder, `preview_playlist_change(lines, op)`
// (its refusal is the hint, its `lines` the name as it is written). Playlists' rows ask the same for their rename.
import type { ChangePreview, PlaylistLine, PlaylistOp, PlaylistService, ProblemKind, Res, SettingKey } from '../bridge/types';
import { PREVIEW_DEBOUNCE_MS, previewRequests } from '../previewRequests';

/** What the engine said of one folder name, for the text the field held when it asked (`name`: an answer counts only
 *  for that text, and only for the list it asked about). Exactly one of three: its refusal's words (the field's hint),
 *  the line the change wrote (`changed`: the folder as it is written and the link; the draft row and Setup's save take
 *  both from it), or a failure (`failure`: the ask itself failed, offline or crashed: it says nothing about the name). */
export type FolderAnswer = { name: string; refusal: string | null; failure: string | null; changed: PlaylistLine | null };

/** Whether a failed ask is the engine saying no to the name (`refused`: a name another playlist uses or one the file
 *  cannot hold; `exists`: the link is listed already). Every other failure says nothing about the name. */
const REFUSES_NAME: ReadonlySet<ProblemKind> = new Set(['refused', 'exists']);
/** An answer without the line the change wrote (the engine always names it for an add and a rename): not a folder answer. */
const NO_LINE = "Discjockey couldn't check that folder name.";

/** The answer the field holds, when it is for exactly this text (an answer counts for the text it was asked about only). */
const heldFor = (answer: FolderAnswer | null, name: string): FolderAnswer | null => (answer && answer.name === name ? answer : null);

/** The hint under the folder field: the engine's refusal of the name, or the words of a failed ask; null before an
 *  answer for exactly this text. */
export function folderHint(answer: FolderAnswer | null, name: string): string | null {
  const a = heldFor(answer, name);
  return a?.refusal ?? a?.failure ?? null;
}

/** Whether the engine refused exactly this text. */
export const folderRefused = (answer: FolderAnswer | null, name: string): boolean => !!heldFor(answer, name)?.refusal;

/** Whether Add waits: no answer for exactly this text yet, or a refusal. A failed ask does not make Add wait: the next
 *  Add asks again. */
export const folderWaiting = (answer: FolderAnswer | null, name: string): boolean => {
  const a = heldFor(answer, name);
  return !a || !!a.refusal;
};

function answerOf(name: string, r: Res<ChangePreview>): FolderAnswer {
  if (!r.ok) {
    const refused = REFUSES_NAME.has(r.kind);
    return { name, refusal: refused ? r.message : null, failure: refused ? null : r.message, changed: null };
  }
  return { name, refusal: null, failure: r.changed ? null : NO_LINE, changed: r.changed };
}

/**
 * Asks the engine whether a folder name may be used (`preview_playlist_change(lines, op)`, an add or a rename). `check`
 * is for typing: it asks once the text has rested (`PREVIEW_DEBOUNCE_MS`, as the change panel's preview); `now` is for
 * Enter and Add: it asks at once. Both take an answer that is still on its way for the same text instead of asking a
 * second time, but never one that has arrived: the answer depends on the list too, so a later ask is a new ask. Request
 * ids drop an answer to older text, and `cancel` one asked about an older list. Every answer that counts goes to
 * `onanswer`, a failed ask among them (`failure`).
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
      if (asked?.id === id) asked = null;   // it is no longer on its way
      const a = answerOf(name, r);
      onanswer(a);
      return a;
    });
    asked = { name, id, answer };
    return answer;
  }
  const onItsWay = (name: string) => (asked && asked.name === name && req.isLatest(asked.id) ? asked : null);

  return {
    check(name: string): void {
      clearTimeout(timer);
      if (onItsWay(name)) return;
      req.next();   // older text no longer counts
      timer = setTimeout(() => void send(name), debounce);
    },
    now(name: string): Promise<FolderAnswer | null> {
      clearTimeout(timer);
      return onItsWay(name)?.answer ?? send(name);
    },
    /** no answer is wanted any more: the card closed, the row stopped editing, or the list changed (what was asked of the
     *  old list no longer counts; `check` asks the open name again) */
    cancel(): void { clearTimeout(timer); req.cancel(); asked = null; },
  };
}

/** Add, or Enter in the folder field: asks the engine now and hands the line it wrote to `add`. False when there is no
 *  such line: the name is refused, the ask failed (the field says so; the next Add asks again) or it was dropped. */
export async function keepFolder(asker: Pick<ReturnType<typeof folderAsker>, 'now'>, name: string,
  add: (line: PlaylistLine) => boolean | Promise<boolean>): Promise<boolean> {
  const a = await asker.now(name);
  return a?.changed ? add(a.changed) : false;
}

/** The `add` op of a found playlist with the folder name the person typed. */
export const addOp = (url: string, folder: string): PlaylistOp => ({ op: 'add', url, folder });
/** The `rename` op of the list's playlist called `folder` to `to`. */
export const renameOp = (folder: string, to: string): PlaylistOp => ({ op: 'rename', playlist: `playlist:${folder}`, folder: to });

/** Whether the shell's banner already says the login problem this answer is about (the same service, shown now): then
 *  the answer is only the bridge's sentence ("Connect Qobuz first."), without a second headline and Connect button
 *  (a state is said once, spec §11). The banner is on unless the page's body took it over (`saidInBody`). */
export function bannerSaysIt(error: { kind: ProblemKind; service?: PlaylistService | null },
  block: { service: PlaylistService } | null, saidInBody: { readStatus?: boolean }): boolean {
  return (error.kind === 'not_set_up' || error.kind === 'login_expired') && !!error.service && !!block
    && block.service === error.service && !saidInBody.readStatus;
}

/** The found card's "needs a setting" form (sources round D9): a link the engine reads only once a Settings choice is
 *  on (`add_playlist` answers `setting_off` with the `setting`). No read happened, so the card shows the facts the
 *  setting itself gives: the playlist's fixed name, its service and owner, what is off and why it is a choice.
 *  `later` is the Hint where the caller has no way to Settings (Setup): the same why, then when to do it and what to
 *  do now. The form never turns the setting on itself: Settings' warning is read first (sources round D9, S2). */
export type SettingForm = { name: string; service: PlaylistService; service_name: string; owner: string; line: string;
  hint: string; later: string };

const SETTING_FORMS: Record<SettingKey, SettingForm> = {
  read_liked_music: {
    name: 'Liked music', service: 'youtube_music', service_name: 'YouTube Music', owner: 'yours',
    line: 'Reading your Liked music is off',
    hint: "It reads through your YouTube login, so it's a choice in Settings.",
    later: "It reads through your YouTube login, so it's a choice in Settings. Turn it on there after setup; add another playlist for now.",
  },
};

export function settingForm(setting: SettingKey): SettingForm {
  return SETTING_FORMS[setting];
}
