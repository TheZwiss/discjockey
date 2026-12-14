import type { Row } from './bridge/types';

// a member that is a copy keeps the whole holder a carrier (an un-annotated object, passed on whole)
export function left(row: Row) {
  const o = { row, n: row.limit };
  return o.n - 1;
}
