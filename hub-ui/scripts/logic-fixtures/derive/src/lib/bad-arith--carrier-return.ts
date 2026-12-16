import type { Row } from './bridge/types';

function limitOf(r: Row): number {
  return r.limit;
}

export function twice(r: Row) {
  return limitOf(r) * 2;
}
