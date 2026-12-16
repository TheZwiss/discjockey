import { api } from './bridge/client';
import { store } from './part-store';

export async function storeThenStart(): Promise<void> {
  await store.save();
  await api.start();
}
