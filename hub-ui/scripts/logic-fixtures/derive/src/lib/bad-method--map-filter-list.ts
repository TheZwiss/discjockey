import type { Page } from './bridge/types';
import type { Held } from './bad-method--map-literal-list';

// the same list through a `.filter` after the `.map`: the place that declares `Held[]` receives the filtered list
export function heldSome(p: Page): Held[] {
  return p.rows.map((r) => ({ id: r.id, files: r.n })).filter((h) => h.id !== '');
}
