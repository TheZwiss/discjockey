import { api } from './bridge/client';

export function each(xs: number[]): void {
  xs.forEach(() => void api.save());
}
