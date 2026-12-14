import type { Row } from './bridge/types';

export function second(r: Row) {
  return (r.id, r.name);
}
