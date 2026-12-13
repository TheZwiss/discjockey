import { store } from './part-store';

export async function once(): Promise<void> {
  await store.save();
}
