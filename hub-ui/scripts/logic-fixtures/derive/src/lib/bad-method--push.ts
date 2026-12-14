import type { Page } from './bridge/types';

// a list built from payload by a loop is a filter / an order the window decides (§9.1 b): the method kind
export function names(p: Page) {
  const out: string[] = [];
  for (const r of p.rows) out.push(r.name);
  return out;
}
