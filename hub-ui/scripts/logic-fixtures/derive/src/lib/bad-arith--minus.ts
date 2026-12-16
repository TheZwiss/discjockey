import type { Row } from './bridge/types';

export function minus(r: Row) {
  return r.limit - r.used;
}
