import type { Row } from './bridge/types';

export function table(r: Row) {
  const m = new Map<string, number>();
  m.set('n', r.n);
  return m;
}
