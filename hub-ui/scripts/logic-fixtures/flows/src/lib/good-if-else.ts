import { api } from './bridge/client';

export async function either(x: boolean): Promise<void> {
  if (x) await api.save();
  else await api.start();
}
