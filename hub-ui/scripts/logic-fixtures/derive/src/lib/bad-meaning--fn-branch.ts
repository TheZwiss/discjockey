import type { Row } from './bridge/types';

function badgeOf(r: Row): string | null {
  if (r.note) return 'new';
  return null;
}
export const shown = (r: Row) => ({ badge: badgeOf(r) });
