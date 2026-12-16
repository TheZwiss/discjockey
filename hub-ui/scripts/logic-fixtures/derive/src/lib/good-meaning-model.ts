import type { Row } from './bridge/types';

// a meaning passed on as is, read with a default, or chosen by something that is no payload
export function line(r: Row, busy: boolean) {
  return { tone: r.tone, badge: r.badge ?? null, dim: busy ? true : false, text: r.name };
}
