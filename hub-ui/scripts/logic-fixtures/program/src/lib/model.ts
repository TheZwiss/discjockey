import type { Kind, Row } from './bridge/types';

export function rowTitle(r: Row): string {
  return `${r.name} (${r.id})`;
}

export const stateOf = (r: Row) => r.state;

export const TABLE: Record<Kind, number> = { a: 1, b: 2 };

export const SAMPLE: Row = { id: 1, name: 'sample', state: 'a', tone: 'good', off: false, w: 3, items: [] };

export const { name: sampleName, id: sampleId } = SAMPLE;

export default rowTitle(SAMPLE);

console.log(SAMPLE.name);

type Local = { id: number; name: string; state: string };
export function localName(l: Local): string {
  return l.name + l.id + l.state;
}

export function wordOf(k: Kind | null): string {
  return k ?? 'none';
}

export function onlyA(k: Kind): string {
  if (k === 'a') {
    return `${k}!`;
  }
  return 'other';
}

// a function of this file's own that is called `view`: not the marker
function view(n: number): number {
  return n;
}
export const notTheMarker = view(3);
