import type { Row } from './bridge/types';

export function stored(r: Row) {
  const same = r.state === 'a';
  return same;
}
