import type { Row } from './bridge/types';

export function nested(a: Row, b: Row) {
  return (a.limit + b.used) > 3;
}
