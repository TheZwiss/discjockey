import type { Row } from './bridge/types';

export function nullish(r: Row, o: Row, local: string | null) {
  return [r.maybe ?? 'a', r.note ?? o.note, r.note ?? local];
}
