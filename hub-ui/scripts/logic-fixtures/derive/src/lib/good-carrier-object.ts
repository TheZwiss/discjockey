import type { Row } from './bridge/types';

// a declared object shape takes the payload row through its `row` property: the pointer coordinates beside it are no payload
type Menu = { row: Row; x: number; y: number };
export function place(row: Row, e: { clientX: number; clientY: number }) {
  const menu: Menu = { row, x: e.clientX, y: e.clientY };
  return Math.max(0, menu.x - 4) + menu.y;
}
