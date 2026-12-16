import { api } from './bridge/client';

export async function again(n: number): Promise<void> {
  await api.save();
  if (n > 0) await again(n - 1);
}
