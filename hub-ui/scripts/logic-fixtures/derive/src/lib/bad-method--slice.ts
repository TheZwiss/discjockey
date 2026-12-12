import type { Page } from './bridge/types';

export function slice(p: Page) {
  return p.rows.slice(1);
}
