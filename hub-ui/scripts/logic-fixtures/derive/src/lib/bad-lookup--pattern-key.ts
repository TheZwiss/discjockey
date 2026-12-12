import type { Row } from './bridge/types';

export function drop(table: Record<string, number>, r: Row) {
  const { [r.id]: _, ...rest } = table;
  return rest;
}
