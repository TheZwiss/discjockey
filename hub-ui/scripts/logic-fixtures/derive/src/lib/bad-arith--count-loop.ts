import type { Page } from './bridge/types';

// a count built by control flow: no read stands in `c++`, yet c is a function of the payload (§9.1 b)
export function counter(p: Page) {
  let c = 0;
  for (const x of p.rows) {
    if (x.on) c++;
  }
  return c;
}
