// The watched folders' path layout (plan library stage 4, I11/I12), shared by Settings → Watched folders, Setup's
// "Your existing music" and the To-do page: how a path the engine worded (`path_text`: ~ for home) is cut to the
// width a row has. The words, marks and numbers of the folders and the import are the engine's (`watched_folders`,
// `import_status`, the `ImportProgress` event); nothing here makes a fact. Pure.
import { fitMiddle } from '$lib/format';

/** A path as the engine words it (`path_text`) in a row: one line, the end (the folder's own name) always kept, the middle given up with "…" when the
 *  column is narrow (the row lays `head` out shrinking and `tail` fixed). */
export function pathParts(path: string): { head: string; tail: string } {
  const p = path.replace(/\/+$/, '');
  const i = p.lastIndexOf('/');
  return i < 0 ? { head: p, tail: '' } : { head: p.slice(0, i), tail: p.slice(i) };
}
/**
 * The path as a row shows it in the width it has (`fits` says whether a text fits).
 * A folder on another drive ("/Volumes/Example Drive/Music/Sets") reads "Example Drive › Music/Sets": the drive's name
 * is whole and first (it tells which drive to connect), the rest follows. When that is too wide the rest's folders give
 * way whole from the front ("Example Drive › …/Sets"); only when even the last folder alone is too wide is its middle
 * cut ("Example Drive › …/Long Na…ame"), and where not even that fits, the drive's name stands with "…"
 * ("Example Drive › …"). `head` ends in a no-break space so the blank survives the row's layout, and the blank before "›" is one too, so a line never breaks before the "›" (a place that wraps, `filePlace`, makes the one after it breakable).
 * Any other path stays whole while it fits; else the parents give way in whole folders from the front ("~/Music/Old/Crates"
 * → "…/Old/Crates"), and only when even the shortest form doesn't fit is its end cut, measured, so no blank sits before
 * the tail ("…/Archi…/Crates").
 */
export function fitPath(path: string, fits: (text: string) => boolean): { head: string; tail: string } {
  const drive = driveParts(path);
  if (drive) return fitDrivePath(drive, fits);
  const { head, tail } = pathParts(path);
  const segs = head.split('/');
  const heads = [head];
  // "…" for "~" or a single first folder would save nothing: the first form drops two
  for (let i = 2; i < segs.length; i++) heads.push(`…/${segs.slice(i).join('/')}`);
  const whole = heads.find((h) => fits(h + tail));
  if (whole !== undefined) return { head: whole, tail };
  // even the shortest form is too wide: its end gives way character by character, ending in "…" right before the
  // tail, so no blank sits there (the cut is measured, not left to the row's ellipsis)
  const last = heads[heads.length - 1];
  for (let n = last.length - 1; n > 0; n--) {
    const cut = `${last.slice(0, n).trimEnd()}…`;
    if (fits(cut + tail)) return { head: cut, tail };
  }
  return { head: last ? '…' : '', tail };
}
/** A path on another drive: the drive's name and the folders inside it (none for the drive's top). */
function driveParts(path: string): { drive: string; rest: string[] } | null {
  const segs = path.replace(/\/+$/, '').split('/');
  if (segs[0] !== '' || segs[1] !== 'Volumes' || !segs[2]) return null;
  return { drive: segs[2], rest: segs.slice(3).filter(Boolean) };
}
function fitDrivePath({ drive, rest }: { drive: string; rest: string[] }, fits: (text: string) => boolean):
    { head: string; tail: string } {
  if (!rest.length) return { head: drive, tail: '' };
  const head = `${drive}\u00A0›\u00A0`;
  const forms = [rest.join('/')];
  for (let i = 1; i < rest.length; i++) forms.push(`…/${rest.slice(i).join('/')}`);
  const whole = forms.find((f) => fits(head + f));
  if (whole !== undefined) return { head, tail: whole };
  const lead = rest.length > 1 ? '…/' : '';
  const tail = lead + fitMiddle(rest[rest.length - 1], (t) => fits(head + lead + t));
  // not even a few letters of the last folder fit beside the drive: the drive's name, and "…" for what is inside
  return { head, tail: fits(head + tail) ? tail : '…' };
}
