import type { Page } from './bridge/types';

// the window's own shape, filled from payload by a `.map` callback's literal (the `.map` is the one finding here)
export type Held = { id: string; files: number };
export function held(p: Page): Held[] {
  return p.rows.map((r) => ({ id: r.id, files: r.n }));
}
