import type { Row } from './bridge/types';
import { duration } from './format';

export function rowLine(r: Row): string {
  return r.note ?? duration(r.n);
}
export function caller(r: Row): string {
  return rowLine(r);
}
