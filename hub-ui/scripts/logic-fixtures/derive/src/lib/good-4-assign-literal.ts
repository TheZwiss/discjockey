import type { Row } from './bridge/types';

// presentation per value: a literal assigned in a branch counts nothing
export function label(r: Row): string {
  let label = '';
  if (r.state === 'a') label = 'Alpha';
  else label = 'Beta';
  return label;
}
