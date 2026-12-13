import { api } from './bridge/client';

export async function saveOnce(): Promise<void> {
  await api.save();
}

export async function startOnce(): Promise<void> {
  await api.start();
}
