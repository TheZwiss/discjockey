import { api } from './bridge/client';

export async function a(n: number): Promise<void> {
  await api.peek();
  if (n > 0) await b(n - 1);
}
export async function b(n: number): Promise<void> {
  if (n > 0) await a(n - 1);
}
