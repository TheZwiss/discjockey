import { api } from './bridge/client';

export async function firstOk(xs: number[]): Promise<void> {
  for (const x of xs) {
    if (x > 0) {
      await api.save();
      return;
    }
  }
}
