import type { Row } from './bridge/types';

export function* names(r: Row) {
  yield r.name;
}
