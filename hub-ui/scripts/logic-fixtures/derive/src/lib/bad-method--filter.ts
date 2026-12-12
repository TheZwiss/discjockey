import type { Page } from './bridge/types';

export function filter(p: Page) {
  return p.rows.filter((x) => x.off);
}
