import type { Page, Row } from './bridge/types';

export function chain(r: Row, p: Page | null): string {
  const a = r.name;
  const b = p?.rows[0]?.name;
  const c = r.note!;
  const d = r as Row;
  const e = `${r.name}`;
  const { name, id } = r;
  void [a, b, c, d, e, name, id];
  return r.name;
}
