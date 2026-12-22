import type { Page } from './bridge/types';
import { heldSome } from './bad-method--map-filter-list';

export function totalSome(p: Page) {
  return heldSome(p).reduce((a, f) => a + f.files, 0);
}
