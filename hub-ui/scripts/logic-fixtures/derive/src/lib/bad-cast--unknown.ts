import type { Row } from './bridge/types';

export function castUnknown(r: Row) {
  return r.n as unknown as string;
}
