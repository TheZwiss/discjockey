import { api } from './bridge/client';

export async function all(xs: number[]): Promise<void> {
  await Promise.all(xs.map(() => api.save()));
}
