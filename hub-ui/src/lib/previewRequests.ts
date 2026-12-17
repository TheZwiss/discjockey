// Request ids and the rest a preview waits for, shared by the places that ask the engine "what does this list change
// do?" while the person edits (Playlists' change panel, AddRow's and Row's folder checks).

/** How long the list rests before the engine is asked what it does (the change panel's preview, a folder name's check). */
export const PREVIEW_DEBOUNCE_MS = 300;

/** Request ids: only the answer to the newest request counts. `next()` when a request is planned, `cancel()` when
 *  no answer is wanted any more (draft clean again, sync started). */
export function previewRequests() {
  let latest = 0;
  return {
    next: (): number => ++latest,
    cancel: (): void => { latest++; },
    isLatest: (id: number): boolean => id === latest,
  };
}
