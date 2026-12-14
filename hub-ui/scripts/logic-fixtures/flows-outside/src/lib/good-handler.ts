import { api } from './bridge/client';

export async function inside(): Promise<void> {
  await api.save();
}
