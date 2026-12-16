import type { Row } from './bridge/types';

export function ids(r: Row, taken: Set<string>) {
  const out = new Set(taken);
  out.add(r.id);
  return out;
}
