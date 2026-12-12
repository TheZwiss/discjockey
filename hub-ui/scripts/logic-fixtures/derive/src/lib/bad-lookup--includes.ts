import type { Row } from './bridge/types';

const KINDS = ['a'];

export function includes(r: Row) {
  const known = KINDS.includes(r.state);
  return known;
}
