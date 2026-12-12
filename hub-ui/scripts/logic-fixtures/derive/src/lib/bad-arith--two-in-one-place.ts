import type { Row } from './bridge/types';

// two findings in one place: the allow file's count is about this
export function twice(r: Row) {
  const half = r.n / 2;
  const rest = r.limit % 7;
  return [half, rest];
}
