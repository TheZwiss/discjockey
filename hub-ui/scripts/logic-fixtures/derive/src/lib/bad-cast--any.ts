import type { Row } from './bridge/types';

export function castAny(r: Row) {
  return (r as any).x;
}
