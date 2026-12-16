import { api } from './bridge/client';

export function later(): void {
  setTimeout(() => void api.save(), 10);
}
