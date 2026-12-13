import { api } from './bridge/client';

export async function twice(): Promise<void> {
  await api.save();
  await api.start();
}
