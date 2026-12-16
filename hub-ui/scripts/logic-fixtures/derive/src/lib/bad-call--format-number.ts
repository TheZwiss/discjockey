import type { Row } from './bridge/types';
import { hashOf } from './format';

export function hashed(r: Row) {
  return hashOf(r.name);
}
