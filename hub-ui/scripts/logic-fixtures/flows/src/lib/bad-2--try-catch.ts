import { api } from './bridge/client';

export async function guarded(): Promise<void> {
  try {
    await api.save();
  } catch {
    await api.start();
  }
}
