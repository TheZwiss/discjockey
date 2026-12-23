// Fake mode only: where a folder is, in words. A leaf module, so any fake module can say it.

/** A folder's path as the watched-folder list words it (views.place): the home folder as "~", a folder on another
 *  drive as "Example Drive › Music/Old" (the drive's name first, a no-break blank before the "›"). */
export function placeWords(path: string): string {
  const home = /^\/Users\/[^/]+(\/.*)?$/.exec(path);
  if (home) return home[1] && home[1] !== '/' ? `~${home[1]}` : '~';
  const segs = path.replace(/\/+$/, '').split('/');
  if (segs.length > 2 && segs[0] === '' && segs[1] === 'Volumes' && segs[2]) {
    const rest = segs.slice(3).filter(Boolean).join('/');
    return rest ? `${segs[2]} › ${rest}` : segs[2];
  }
  return path;
}
