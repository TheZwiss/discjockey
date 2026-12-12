import type { Row } from './bridge/types';

export function math(r: Row) {
  return Math.max(r.n, 1);
}
