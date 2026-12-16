import type { Row } from './bridge/types';

export function map(r: Row) {
  const m = new Map<string, number>();
  return m.get(r.id);
}
