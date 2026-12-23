// What the sidebar's page rows say beyond their names (plan library stage 5, I7 and N11): the rail's tooltips (the name,
// then the row's signal in words; the shortcut is the Tip's key cap) and To-do's count pill on the rail. Pure:
// Sidebar.svelte renders it.
import type { Sidebar } from '../bridge/types';
import { withCount } from '../format';
import type { PageKey } from './keys';

/** The rail's tooltip text of a page (its first line; `keys` is drawn as a cap after it). `side`: the sidebar as read
 *  (its signals in words); `sync`: the sync while it runs, which action of how many (`total` null while the playlists
 *  are read); the run's words are still written here, as the run events carry none yet (V6.7/V6.8). */
export function navTip(page: PageKey, label: string,
  side: Pick<Sidebar, 'todo_text' | 'limits_warning_text'> | null,
  sync: { index: number; total: number | null } | null): string {
  if (page === 'todo') return withCount(label, side?.todo_text);
  if (page === 'sync' && sync) {
    return sync.total ? `${label} · syncing, ${sync.index} of ${sync.total}` : `${label} · reading playlists`;
  }
  if (page === 'limits') return withCount(label, side?.limits_warning_text);
  return label;
}

/** The rail's count pill on To-do's glyph: the count, held to two digits so the pill stays inside the rail (the
 *  tooltip has the whole number). */
export function railPill(todo: number): string | null {
  if (todo <= 0) return null;
  return todo > 99 ? '99+' : String(todo);
}
