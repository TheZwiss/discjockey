import type { Row } from './bridge/types';

// `next` and `saved` are plain numbers, but they hold payload values: the comparison is the window computing.
function later(next: number, saved: number): boolean {
  return next < saved;
}

export function run(r: Row): boolean {
  return later(r.limit, r.used);
}
