import type { Kind, Row } from './bridge/types';

const TONE: Record<Kind, number> = { a: 1, b: 2 };

export function table(r: Row) {
  return TONE[r.q];
}
