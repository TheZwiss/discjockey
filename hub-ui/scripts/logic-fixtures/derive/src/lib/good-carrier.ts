import type { Page } from './bridge/types';
import { plural } from './format';

export function summary(p: Page): string {
  const n = p.count;
  return plural(n, 'track');
}
