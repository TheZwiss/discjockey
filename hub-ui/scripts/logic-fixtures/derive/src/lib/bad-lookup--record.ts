import type { Row } from './bridge/types';

export function record(r: Row) {
  const byId: Record<string, Row> = {};
  byId[r.id] = r;
  return byId;
}
