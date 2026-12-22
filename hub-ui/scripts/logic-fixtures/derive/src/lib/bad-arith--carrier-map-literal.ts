import type { Page } from './bridge/types';
import { held } from './bad-method--map-literal-list';

// `files` was copied from payload inside a `.map` callback's literal: the declared `Held.files` is a carrier, so the sum is arith
export function total(p: Page) {
  return held(p).reduce((a, f) => a + f.files, 0);
}
