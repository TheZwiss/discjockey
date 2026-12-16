// The payload stand-in of this fixture app: the shapes the engine would send.
export type Kind = 'a' | 'b';
export type Row = {
  id: number;
  name: string;
  state: Kind;
  tone: 'good' | 'warn';
  off: boolean;
  w: number;
  maybe?: Kind;
  items: Row[];
};
export type Page = { title: string; count: number; rows: Row[] };
export type Fail = { ok: false; message: string };
export type Res<T> = ({ ok: true } & T) | Fail;
