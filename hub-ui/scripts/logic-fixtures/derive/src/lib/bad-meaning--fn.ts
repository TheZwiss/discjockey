import type { Row } from './bridge/types';

function toneStr(r: Row): string {
  const t = r.state === 'a' ? 'good' : 'bad';
  return t;
}
export const shown = (r: Row) => ({ tone: toneStr(r) });
