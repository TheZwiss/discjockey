import type { Row } from './bridge/types';

export function condition(r: Row): number {
  if (r.off && r.state !== 'b') return 1;
  if (r.maybe === undefined) return 2;
  switch (r.state) {
    case 'a':
      return 3;
    case 'b':
      return 4;
  }
}
