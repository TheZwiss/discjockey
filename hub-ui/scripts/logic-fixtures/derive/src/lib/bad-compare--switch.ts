import type { Row } from './bridge/types';

export function switched(r: Row): number {
  switch (r.status) {
    case 'x':
      return 1;
    default:
      return 2;
  }
}
