// Focus that follows a panel's change (issue 33 stage B): a button that was pressed is gone (Replace → Stop, ✕, Undo this
// one), and the browser drops focus on the page. It goes to the next thing to press, only when it was lost: never out of
// the list, a dialog or a field the user moved to.
import { tick } from 'svelte';

/** Focus is nowhere: on the page, on an element that left the document, or on a dialog itself (where WebKit leaves it
 *  after a press with the mouse, and no key does anything for the control that was pressed). */
export function focusLost(): boolean {
  const a = document.activeElement;
  return !a || a === document.body || !a.isConnected || a.tagName === 'DIALOG';
}
/** After the DOM has caught up: focus `find()`'s element when focus was lost. */
export async function refocus(find: () => HTMLElement | null | undefined): Promise<void> {
  await tick();
  if (typeof document === 'undefined' || !focusLost()) return;
  find()?.focus();
}
