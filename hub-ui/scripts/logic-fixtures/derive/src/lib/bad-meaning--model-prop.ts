import type { Row } from './bridge/types';

export function line(r: Row) {
  const on = r.on;
  return { tone: on ? ('good' as const) : ('none' as const), text: r.name };
}
