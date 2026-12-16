import type { Row } from './bridge/types';

export function twice(r: Row) {
  const lim = r.limit;
  return lim * 2;
}
