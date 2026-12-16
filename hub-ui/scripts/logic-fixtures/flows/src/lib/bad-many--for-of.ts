import { api } from './bridge/client';

export async function each(xs: number[]): Promise<void> {
  for (const x of xs) {
    if (x > 0) await api.save();
  }
}
