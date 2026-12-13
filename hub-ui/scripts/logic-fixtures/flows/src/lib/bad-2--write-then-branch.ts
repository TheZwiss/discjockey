import { api } from './bridge/client';

export async function then(x: boolean): Promise<void> {
  await api.save();
  if (x) await api.start();
}
