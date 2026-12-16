// The payload stand-in of this fixture app: the shapes the engine would send.
export type Kind = 'a' | 'b';
export type Row = {
  id: string;
  name: string;
  state: Kind;
  status: string;
  tone: 'good' | 'bad';
  off: boolean;
  on: boolean;
  n: number;
  limit: number;
  used: number;
  note: string | null;
  badge: string | null;
  maybe?: Kind;
  q: Kind;
  sizes: number[];
  items: Row[];
};
export type Page = { rows: Row[]; count: number };

/** A payload guard: declared beside the shapes, narrows a row to the state it checked. */
export function isA(r: Row): r is Row & { state: 'a' } {
  return r.state === 'a';
}
