import { api } from './bridge/client';

export async function readAndWrite(): Promise<void> {
  await api.peek();
  await api.save();
}
