import type { Row } from './bridge/types';

export function keys(r: Row): string[] {
  const out: string[] = [];
  for (const k in r) out.push(k);
  return out;
}
