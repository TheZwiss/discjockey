import type { Row } from './bridge/types';

// the members of a literal are expressions of their own: two computations are two findings (the allow file counts them)
export function pair(r: Row) {
  return { left: r.limit - r.used, right: r.n * 2, same: r.name };
}
