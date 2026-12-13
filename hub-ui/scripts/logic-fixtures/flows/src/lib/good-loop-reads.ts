import { api } from './bridge/client';

export async function reads(xs: number[]): Promise<void> {
  for (const x of xs) await api.peek();
  await api.save();
}
