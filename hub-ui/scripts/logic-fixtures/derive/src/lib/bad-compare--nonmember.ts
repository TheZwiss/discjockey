import type { Row } from './bridge/types';

export function nonmember(r: Row) {
  return r.status === 'done';
}
