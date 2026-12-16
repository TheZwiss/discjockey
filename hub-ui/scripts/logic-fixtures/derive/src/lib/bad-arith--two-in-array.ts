import type { Row } from './bridge/types';

export function pair(r: Row) {
  return [r.limit - r.used, r.n * 2, r.name];
}
