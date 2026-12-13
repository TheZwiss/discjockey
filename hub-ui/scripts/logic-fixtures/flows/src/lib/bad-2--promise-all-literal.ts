import { api } from './bridge/client';

export async function both(): Promise<void> {
  await Promise.all([api.save(), api.start()]);
}
