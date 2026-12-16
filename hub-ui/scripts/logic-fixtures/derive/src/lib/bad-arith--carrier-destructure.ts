import type { Row } from './bridge/types';

export function left(r: Row) {
  const { limit, used } = r;
  return limit - used;
}
